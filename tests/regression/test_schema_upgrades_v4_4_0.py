"""Every payload 4.4.0 writes is read, continued and written again.

The fixtures, in ``tests/fixtures/snapshots/v4.4.0``, were produced by
``docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py`` against the release's own source
(see the README there). They hold v4.3.0's workloads as 4.4.0 writes them, and the first frozen
payload of each format 4.4.0 added or moved.

The oracles are the ones the sets before it are held to -- a payload is written back byte for
byte, and a paused replay finishes with the ``result_id`` of the run that never stopped -- and
four more. This build writes the whole set again, so a change to what any part of a run records
is seen here first. Every format's newest version is in the set. A payload that says it is of an
earlier version than it is, or of one nobody has written, is refused. And what v4.3.0 wrote of
its own workloads is what 4.4.0 writes, but for two payloads, each named with the correction that
moved it.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import textwrap
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import alphalab
from alphalab.lifecycle import digest_run
from alphalab.persistence import FileRunStateStore, RunStateRef, deserialize, serialize
from alphalab.persistence.exceptions import PersistenceError, StateDecodeError
from alphalab.persistence.upgrade import SchemaUpgradeRefused, SchemaUpgradeWarning
from tests.regression import v4_4_0_workloads as workloads
from tests.regression.test_corrupt_payloads_are_refused import DECLARED
from tests.regression.test_schema_upgrades_v4_3_0 import DECODERS

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "docs" / "audit" / "scripts" / "generate_v4_4_0_snapshot_fixtures.py"
FIXTURES = ROOT / "tests" / "fixtures" / "snapshots" / "v4.4.0"
EARLIER = ROOT / "tests" / "fixtures" / "snapshots" / "v4.3.0"
IDENTITIES: dict[str, Any] = json.loads(
    (FIXTURES / "expected" / "identities.json").read_text(encoding="utf-8")
)
BEFORE: dict[str, Any] = json.loads(
    (EARLIER / "expected" / "identities.json").read_text(encoding="utf-8")
)
PAYLOADS = sorted(path.name for path in FIXTURES.glob("*.json"))
REPLAYS = dict(workloads.BY_FIXTURE)

#: Where each format says its version, by the constant that names its newest.
NEWEST = {
    "portfolio": "alphalab.portfolio.snapshot:PORTFOLIO_SNAPSHOT_SCHEMA",
    "oms": "alphalab.oms.snapshot:OMS_SNAPSHOT_SCHEMA",
    "allocation": "alphalab.allocation.snapshot:ALLOCATION_SNAPSHOT_SCHEMA",
    "instrument": "alphalab.instrument.snapshot:INSTRUMENT_SNAPSHOT_SCHEMA",
    "lifecycle": "alphalab.lifecycle.snapshot:LIFECYCLE_SNAPSHOT_SCHEMA",
    "fx_feed": "alphalab.portfolio.fx_feed:FX_FEED_SNAPSHOT_SCHEMA",
    "broker": "alphalab.broker.snapshot:BROKER_SNAPSHOT_SCHEMA",
    "pipeline": "alphalab.runtime.snapshot:PIPELINE_SNAPSHOT_SCHEMA",
    "run": "alphalab.runtime.run_snapshot:RUN_SNAPSHOT_SCHEMA",
    "live": "alphalab.runtime.live_snapshot:LIVE_SNAPSHOT_SCHEMA",
    "replay": "alphalab.backtesting.replay_snapshot:REPLAY_SNAPSHOT_SCHEMA",
    "algorithms": "alphalab.backtesting.algorithmic:ALGORITHM_BOOK_SCHEMA",
    "queue": "alphalab.backtesting.queueing:QUEUE_BOOK_SCHEMA",
    "checkpoint": "alphalab.runtime.checkpoint:CHECKPOINT_SCHEMA",
    "run_provenance": "alphalab.backtesting.provenance:RUN_PROVENANCE_SCHEMA",
}


#: The formats v4.5 has moved on from the ones frozen here, and to which version.
SINCE = {"allocation": 5, "broker": 4, "instrument": 6, "pipeline": 11, "portfolio": 7}


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _kind(name: str) -> str:
    stem = Path(name).stem
    (kind,) = [each for each in DECODERS if stem == each or stem.startswith(each + "_")]
    return kind


def _read(name: str, payload: Any) -> Any:
    return importlib.import_module(DECODERS[_kind(name)]).from_primitives(payload)


def _versions(kind: str, payload: Any) -> Iterator[tuple[str, tuple[str, ...]]]:
    """Each format a payload holds, outermost first, and where it says its version."""

    yield kind, ()
    run: tuple[str, ...] = () if kind == "run" else ("run",)
    if kind not in ("run", "live", "replay"):
        return
    if kind != "run":
        yield "run", run
    yield "pipeline", (*run, "pipeline")
    for part in ("portfolio", "oms", "allocation"):
        yield part, (*run, "pipeline", part)
    if kind == "live":
        yield "broker", ("broker",)
    for book in ("algorithms", "queue"):
        if payload.get(book) is not None:
            yield book, (book,)


def _at(payload: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        payload = payload[key]
    return payload


# --------------------------------------------------------------------------- #
# What is frozen
# --------------------------------------------------------------------------- #


def test_the_newest_version_of_every_format_is_frozen() -> None:
    seen: dict[str, set[int]] = {}
    for name in PAYLOADS:
        payload = deserialize(_text(name))
        for kind, path in _versions(_kind(name), payload):
            seen.setdefault(kind, set()).add(_at(payload, path)["schema_version"])
    for link in (FIXTURES / "checkpoints").glob("*.json"):
        if not link.name.startswith("full_"):
            payload = deserialize(link.read_text(encoding="utf-8"))
            seen.setdefault("checkpoint", set()).add(payload["schema_version"])
    seen["run_provenance"] = {
        value.schema_version for value in workloads.evidence() if hasattr(value, "schema_version")
        and value.evidence_kind == "run_provenance"
    }  # fmt: skip

    newest = {}
    for kind, where in NEWEST.items():
        module, constant = where.split(":")
        newest[kind] = getattr(importlib.import_module(module), constant)
    frozen = {kind: max(versions) for kind, versions in seen.items()}
    assert all(frozen[kind] < version for kind, version in SINCE.items())
    assert frozen | SINCE == newest
    # And STATE_MODEL's table of what is durable names no format this does not.
    text = (ROOT / "docs" / "STATE_MODEL.md").read_text(encoding="utf-8")
    table = re.findall(r"^\| `\w+` \| `[\w.]+` \| `(\w+)` \| (\d+) \|$", text, re.MULTILINE)
    named = {where.split(":")[1]: newest[kind] for kind, where in NEWEST.items()}
    assert table and all(named[constant] == int(version) for constant, version in table)


def test_no_frozen_file_was_edited_after_4_4_0_wrote_it() -> None:
    assert _files(FIXTURES) == IDENTITIES["files"]


def _files(folder: Path) -> dict[str, str]:
    on_disk = {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.name != "README.md"
    }
    on_disk.pop("expected/identities.json")
    return on_disk


def test_this_build_writes_the_set_again_byte_for_byte(tmp_path: Path) -> None:
    """Every workload, run by this build: what it records, where it stops and where it ends.

    A correction that moves one is stated here, as the two of v4.3.0's are below. v4.5 has
    moved none.
    """

    assert _written_again(tmp_path, [str(GENERATOR)]) == IDENTITIES["files"]


#: Runs the script it is given on a host whose maths library is another: half of what each
#: function returns is the next float up, which is as far as two good libraries differ.
ANOTHER_HOST = """
import math, runpy, struct, sys

moved = []

def other(function):
    def answered(*given):
        here = function(*given)
        exact = not isinstance(here, float) or not math.isfinite(here) or here == int(here)
        if exact or struct.pack("<d", here)[0] % 2:
            return here
        moved.append(function)
        return math.nextafter(here, math.inf)
    return answered

for name in (
    "exp expm1 log log1p log2 log10 pow sin cos tan asin acos atan atan2 sinh cosh tanh erf erfc "
    "gamma lgamma"
).split():
    setattr(math, name, other(getattr(math, name)))
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
assert len(moved) > 100, "nothing was any different"
"""


def test_another_hosts_maths_library_writes_the_same_set(tmp_path: Path) -> None:
    assert _written_again(tmp_path, ["-c", ANOTHER_HOST, str(GENERATOR)]) == IDENTITIES["files"]


def _written_again(where: Path, command: list[str]) -> dict[str, str]:
    done = subprocess.run(
        [sys.executable, *command, str(where / "again"), "--release", alphalab.__version__],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONHASHSEED": "35"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    expected = (where / "again" / "expected" / "identities.json").read_text("utf-8")
    assert json.loads(expected) == IDENTITIES
    return _files(where / "again")


@pytest.mark.parametrize("name", PAYLOADS)
def test_every_payload_is_read_and_written_back_byte_for_byte(name: str) -> None:
    assert serialize(_read(name, json.loads(_text(name)))) == _text(name).rstrip("\n")


@pytest.mark.parametrize("fixture", sorted(workloads.V4_4_HOLDS))
def test_each_of_v4_4_s_payloads_carries_what_it_was_chosen_to_freeze(fixture: str) -> None:
    holds, frozen = workloads.V4_4_HOLDS[fixture], REPLAYS[fixture]
    text = _text(fixture)
    assert deserialize(text)["run"]["pipeline"]["schema_version"] == holds.pipeline_version
    assert all(part in text for part in holds.replay), holds.replay
    if holds.registry:
        assert frozen.registry is not None
        assert all(part in _text(frozen.registry) for part in holds.registry), holds.registry


# --------------------------------------------------------------------------- #
# Taken on to the end
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("fixture", sorted(REPLAYS))
def test_a_paused_replay_resumes_to_the_result_4_4_0_computed(fixture: str) -> None:
    from alphalab.backtesting.replay_snapshot import from_primitives

    frozen, recorded = REPLAYS[fixture], IDENTITIES["replays"][fixture]
    assert (recorded["workload"], recorded["paused_after"]) == (frozen.origin, frozen.paused_after)
    snapshot = from_primitives(json.loads(_text(fixture)))
    resumed = frozen.inputs().resumed(snapshot)
    assert digest_run(resumed).result_id == recorded["uninterrupted_result_id"]


def test_a_capture_taken_on_is_the_series_and_the_trace_of_the_whole() -> None:
    from alphalab.backtesting.replay_snapshot import from_primitives

    ((fixture, recorded),) = IDENTITIES["captures"].items()
    inputs = REPLAYS[fixture].inputs()
    assert isinstance(inputs, workloads.CapturedInputs)
    record = inputs.gone_on(from_primitives(json.loads(_text(fixture)))).record
    assert (record.series_id, record.trace_id) == (recorded["series_id"], recorded["trace_id"])
    assert len(record.returns) == recorded["returns"]


@pytest.mark.parametrize(
    ("name", "go_on"),
    [
        ("live_bracket.json", workloads.live_continued),
        ("run_branch.json", workloads.branch_continued),
    ],
)
def test_a_session_and_a_branched_run_go_on_to_their_ends(
    name: str, go_on: Callable[[str], Any]
) -> None:
    assert digest_run(go_on(_text(name))).result_id == IDENTITIES["sessions"][name]


def test_the_session_was_stopped_with_all_it_had_to_say() -> None:
    payload = deserialize(_text("live_bracket.json"))
    execution = payload["run"]["pipeline"]["execution"]
    assert (len(execution["untold"]), len(execution["unsent"])) == (1, 1)
    assert payload["inputs_reached"] == {"at": 3.0, "through": False}
    named = {order.get("one_of", "").split("/")[-1] for order in payload["broker"]["orders"]}
    assert named == {"", "exit"}


@pytest.mark.parametrize("folder", [EARLIER, FIXTURES], ids=["v4.3.0's chain", "v4.4.0's"])
def test_a_chain_begun_by_either_release_is_gone_on_with_after_a_restart(folder: Path) -> None:
    """A host keeps three facts of a chain's last link, and any 4.x adds the next one."""

    from alphalab.common.serialization import to_serializable
    from alphalab.runtime.checkpoint import (
        CheckpointMark,
        checkpoint,
        read_checkpoints,
        restore_checkpoints,
    )
    from alphalab.runtime.run_snapshot import capture
    from alphalab.runtime.session import TradingSession
    from tests.integration import replay_workload
    from tests.integration.harness import context_factory

    links = [
        (folder / "checkpoints" / f"chain_{n}.json").read_text(encoding="utf-8").rstrip("\n")
        for n in range(len(workloads.CHAIN_TAKEN))
    ]
    last = deserialize(links[-1])
    mark = CheckpointMark(
        last["sequence"],
        hashlib.sha256(links[-1].encode()).hexdigest(),
        {name: log["end"] for name, log in last["logs"].items()},
    )
    state = restore_checkpoints(links, workloads.chain_objects())
    with TradingSession.resume(state):
        for record in replay_workload.dataset().records[workloads.CHAIN_TAKEN[-1] :][:2]:
            state, _ = TradingSession.advance(state, record, context_factory)
    added, _ = checkpoint(state, mark)

    assert deserialize(added)["sequence"] == len(links)
    read = read_checkpoints([*links, added])
    assert to_serializable(read) == to_serializable(capture(state))


def test_the_checkpoints_continue_to_their_results() -> None:
    from alphalab.runtime.checkpoint import restore_checkpoints

    recorded = IDENTITIES["checkpoints"]
    links = [
        _text(f"checkpoints/chain_{index}.json").rstrip("\n")
        for index in range(len(workloads.CHAIN_TAKEN))
    ]
    whole = workloads.chain_continued(restore_checkpoints(links, workloads.chain_objects()))
    assert digest_run(whole).result_id == recorded["chain"]["uninterrupted_result_id"]
    bound = _text(f"checkpoints/bound_{workloads.BOUND_TAKEN}.json").rstrip("\n")
    continued = workloads.bound_continued(bound)
    assert digest_run(continued).result_id == recorded["bound"]["uninterrupted_result_id"]


_ELSEWHERE = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path
    from alphalab.backtesting.replay_snapshot import from_primitives
    from alphalab.lifecycle import digest_run
    from tests.regression import v4_4_0_workloads as workloads
    text = Path(sys.argv[2]).read_text(encoding="utf-8")
    if sys.argv[1] == "live_bracket.json":
        print(digest_run(workloads.live_continued(text)).result_id)
    else:
        snapshot = from_primitives(json.loads(text))
        print(digest_run(workloads.BY_FIXTURE[sys.argv[1]].inputs().resumed(snapshot)).result_id)
    """
)


@pytest.mark.parametrize("fixture", ["replay_nanoseconds.json", "live_bracket.json"])
def test_it_goes_on_in_a_fresh_process_to_the_same_result(fixture: str) -> None:
    """Another interpreter, another hash seed: the payload and the workload are all it is given."""

    finished = subprocess.run(
        [sys.executable, "-c", _ELSEWHERE, fixture, str(FIXTURES / fixture)],
        cwd=ROOT,
        env={**os.environ, "PYTHONHASHSEED": "20261227", "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    replay = IDENTITIES["replays"].get(fixture)
    expected = replay["uninterrupted_result_id"] if replay else IDENTITIES["sessions"][fixture]
    assert finished.stdout.strip() == expected


# --------------------------------------------------------------------------- #
# What is filed
# --------------------------------------------------------------------------- #


def test_the_stores_read_back_verified_and_this_build_computes_the_same() -> None:
    from alphalab.backtesting.provenance import provenance_from_primitives
    from alphalab.model_registry.evidence import EvidenceRef, file_evidence_store

    run = FileRunStateStore(FIXTURES / "run_store").get(RunStateRef("golden-run", 1))
    assert run == _text("run_backtest.json").rstrip("\n")
    store = file_evidence_store(FIXTURES / "evidence_store")
    values = workloads.evidence()
    for recorded, value in zip(IDENTITIES["evidence"], values, strict=True):
        ref = store.find(recorded["kind"], recorded["identity"])
        assert ref == EvidenceRef(recorded["kind"], recorded["identity"], recorded["digest"])
        assert store.get(ref).value == deserialize(serialize(value))
    manifest, provenance = values[-2:]
    assert manifest.provenance_id == provenance.provenance_id
    assert manifest.instruments_digest == provenance.instruments_digest is not None
    filed = store.find("run_provenance", provenance.evidence_identity)
    assert filed is not None
    assert provenance_from_primitives(store.get(filed).value) == provenance


def test_each_registry_is_the_one_its_replay_held() -> None:
    from alphalab.instrument.snapshot import from_primitives, registry_digest, restore

    for fixture, frozen in REPLAYS.items():
        if frozen.registry is None:
            continue
        digest = registry_digest(restore(from_primitives(json.loads(_text(frozen.registry)))))
        assert digest == IDENTITIES["registries"][frozen.registry]
        assert deserialize(_text(fixture))["instruments_digest"] == digest


# --------------------------------------------------------------------------- #
# What moved since v4.3.0
# --------------------------------------------------------------------------- #

#: The two of v4.3.0's own workloads 4.4.0 writes otherwise, and all that is other in each.
MOVED = {
    # An order held to a later event says that it is to take the market there (V44-F58).
    "replay_latency.json": {"run.pipeline.oms.orders[1].metadata.to_take"},
    # A price in rupees is converted, and not rounded to cents, before it reserves (V44-F39).
    "replay_ndf.json": {
        "run.pipeline.allocation.events[2].event.total_notional",
        "run.pipeline.allocation.notional_allocated",
    },
}


def test_v4_3_0s_workloads_are_written_as_v4_3_0_wrote_them_but_for_two_corrections() -> None:
    differ = [name for name, digest in BEFORE["files"].items()
              if IDENTITIES["files"].get(name) != digest]  # fmt: skip
    assert differ == sorted(MOVED)
    for name, where in MOVED.items():
        earlier, now = (
            json.loads((folder / name).read_text("utf-8")) for folder in (EARLIER, FIXTURES)
        )
        assert set(_differences(earlier, now)) == where, name
    # Run from its start, one of them ends elsewhere: its events hold the notional it reserved.
    ends = {
        name for name, run in BEFORE["replays"].items()
        if IDENTITIES["replays"][name]["uninterrupted_result_id"] != run["uninterrupted_result_id"]
    }  # fmt: skip
    assert ends == {"replay_ndf.json"}
    for part in ("checkpoints", "registries"):
        assert BEFORE[part].items() <= IDENTITIES[part].items()
    assert IDENTITIES["evidence"][: len(BEFORE["evidence"])] == BEFORE["evidence"]


def _differences(left: Any, right: Any, at: str = "") -> Iterator[str]:
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            yield from _differences(left.get(key), right.get(key), f"{at}.{key}".lstrip("."))
    elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        for n, (one, other) in enumerate(zip(left, right, strict=True)):
            yield from _differences(one, other, f"{at}[{n}]")
    elif left != right:
        yield at


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #

#: Each format's older version, and a payload that says something it had no word for.
OLDER = [
    ("replay_captured.json", "replay", 3),
    ("replay_recorded_schedule.json", "run", 5),
    ("replay_valued_forward.json", "pipeline", 9),
    ("replay_valued_forward.json", "portfolio", 5),
    ("replay_margined_forward.json", "pipeline", 8),
    ("replay_margined_forward.json", "portfolio", 5),
    ("replay_walked_book.json", "pipeline", 9),
    ("replay_walked_plan.json", "algorithms", 1),
    ("replay_recorded_queue.json", "queue", 1),
    ("replay_typed_settings.json", "pipeline", 8),
    ("replay_divided_capital.json", "pipeline", 8),
    ("replay_divided_capital.json", "allocation", 3),
    ("replay_bracket.json", "pipeline", 8),
    ("replay_nanoseconds.json", "oms", 2),
    ("replay_nanoseconds.json", "portfolio", 5),
    ("replay_nanoseconds.json", "allocation", 3),
    ("replay_nanoseconds.json", "pipeline", 9),
    ("replay_nanoseconds.json", "run", 5),
    ("replay_nanoseconds.json", "replay", 3),
    ("run_branch.json", "pipeline", 8),
    ("live_bracket.json", "live", 3),
    ("live_bracket.json", "broker", 2),
    ("live_bracket.json", "pipeline", 9),
    ("instrument_contracts.json", "instrument", 4),
    ("fx_feed_curves.json", "fx_feed", 1),
    ("lifecycle_counted.json", "lifecycle", 2),
]


@pytest.mark.parametrize(("name", "kind", "older"), OLDER)
def test_a_payload_that_says_it_is_older_than_what_it_holds_is_refused(
    name: str, kind: str, older: int
) -> None:
    payload = json.loads(_text(name))
    where = dict(_versions(_kind(name), payload))[kind]
    damaged = copy.deepcopy(payload)
    _at(damaged, where)["schema_version"] = older
    with pytest.raises((*DECLARED, PersistenceError)):
        _taken_up(name, damaged)


@pytest.mark.parametrize("kind", sorted({kind for _, kind, _ in OLDER}))
def test_a_payload_of_a_version_nobody_has_written_is_refused(kind: str) -> None:
    name = next(name for name, each, _ in OLDER if each == kind)
    payload = json.loads(_text(name))
    at = _at(payload, dict(_versions(_kind(name), payload))[kind])
    at["schema_version"] += 1
    with pytest.raises((*DECLARED, PersistenceError)):
        _taken_up(name, payload)


def _taken_up(name: str, payload: Any) -> None:
    """Read, and where a replay's books are read by its restore, restored."""

    snapshot = _read(name, payload)
    if name in REPLAYS:
        REPLAYS[name].inputs().restore(snapshot)


def test_every_format_this_release_moved_is_refused_under_its_older_name() -> None:
    assert {kind for _, kind, _ in OLDER} == NEWEST.keys() - {"checkpoint", "run_provenance"}


@pytest.mark.parametrize(
    "folder", sorted(each.name for each in FIXTURES.parent.iterdir() if each.is_dir())
)
def test_no_payload_is_misread_under_any_older_version(folder: str) -> None:
    """Every frozen payload of every release, said to be of each version before its own (V44-F75).

    Refused, or read as what it is. Until v4.4 a step wrote what an older state had of the field
    it added over the one that was there: a contract's terms, a queue, what a run had dropped.
    """

    read, refused = 0, 0
    for path in sorted((FIXTURES.parent / folder).glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        try:
            whole = serialize(_quietly(path.name, payload))
        except SchemaUpgradeRefused:
            continue  # v3.9's book of fractional yen, which no later release can hold
        for kind, where in _versions(_kind(path.name), payload):
            if kind in ("algorithms", "queue"):
                continue  # read by a restore, and held to their versions above
            for older in range(1, _at(payload, where)["schema_version"]):
                damaged = copy.deepcopy(payload)
                _at(damaged, where)["schema_version"] = older
                try:
                    found = serialize(_quietly(path.name, damaged))
                except (*DECLARED, PersistenceError):
                    refused += 1
                    continue
                assert found == whole, (path.name, kind, older)
                read += 1
    assert refused > read


def _set(payload: Any, path: str, value: Any) -> None:
    *way, last = [int(key) if key.isdigit() else key for key in path.split(".")]
    for key in way:
        payload = payload[key]
    payload[last] = value


@pytest.mark.parametrize(
    ("name", "at", "older", "changed", "field"),
    [
        # A country is a classification v3.12 brought, and a registry before it had none.
        (
            "v3.12.0/instrument.json", "", 2,
            {"instruments.0.dimensions": {"country": "US"}}, r"instruments\[\]\.dimensions",
        ),
        # Until v3.12 a run kept all of its history, so none of it had been let go of.
        (
            "v3.12.0/run_backtest.json", "pipeline", 5,
            {"pipeline.dropped": {"fills": 3}}, "dropped",
        ),
        # Until v3.11 what a strategy subscribed to was recorded and not kept to.
        (
            "v3.11.0/run_backtest.json", "pipeline", 4,
            {"pipeline.strategy.0.subscriptions": ["bars"]}, r"strategy\[\]\.started",
        ),
        # Until v3.10 a daily loss limit stated no day, and bound nothing.
        (
            "v3.11.0/run_backtest.json", "pipeline", 3,
            {"pipeline.strategy": []}, r"config\.fill_timing",
        ),
    ],
)  # fmt: skip
def test_a_field_is_not_given_to_the_version_before_it(
    name: str, at: str, older: int, changed: dict[str, Any], field: str
) -> None:
    payload = json.loads((FIXTURES.parent / name).read_text(encoding="utf-8"))
    for path, value in changed.items():
        _set(payload, path, value)
    _at(payload, tuple(at.split(".")) if at else ())["schema_version"] = older
    with pytest.raises(StateDecodeError, match=f"version {older} and holds {field}, which no"):
        _quietly(Path(name).name, payload)


def _quietly(name: str, payload: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SchemaUpgradeWarning)
        return _read(name, payload)
