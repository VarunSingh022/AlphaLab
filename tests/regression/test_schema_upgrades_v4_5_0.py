"""Every payload 4.5.0 writes that no release before it did is read, continued and written again.

The fixtures, in ``tests/fixtures/snapshots/v4.5.0``, were produced by
``docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py`` against the release's own source
(see the README there). They are the first frozen payloads of the five formats 4.5.0 moved, one
for each reason a run has to write the newer version, a live session whose venue was told more
than it had been, and a registry of every kind of contract.

The oracles are the ones the sets before it are held to: a payload is written back byte for
byte, a paused replay finishes with the ``result_id`` of the run that never stopped, this build
writes the whole set again, and a payload that says it is of an earlier version than it is, or
of one nobody has written, is refused. Two are its own. Each reason the code gives for writing
a newer version has a payload that has it. And what only v4.5 can hold is never read by an
earlier version's rules: a field it added, taken out of a payload, is missed or made no
difference to what was read.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
import re
import subprocess
import sys
import textwrap
import warnings
from collections.abc import Iterable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import alphalab
from alphalab.instrument.snapshot import capture as capture_registry
from alphalab.instrument.snapshot import from_primitives as read_registry
from alphalab.instrument.snapshot import registry_digest, restore
from alphalab.lifecycle import digest_run
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import PersistenceError
from alphalab.persistence.upgrade import SchemaUpgradeWarning
from alphalab.rates import RATES_TERMS_KINDS
from tests.regression import v4_5_0_workloads as workloads
from tests.regression.test_corrupt_payloads_are_refused import DECLARED
from tests.regression.test_schema_upgrades_v4_3_0 import DECODERS
from tests.regression.test_schema_upgrades_v4_4_0 import (
    ANOTHER_HOST,
    NEWEST,
    SINCE,
    _at,
    _files,
    _kind,
    _versions,
)

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "docs" / "audit" / "scripts" / "generate_v4_5_0_snapshot_fixtures.py"
FIXTURES = ROOT / "tests" / "fixtures" / "snapshots" / "v4.5.0"
IDENTITIES: dict[str, Any] = json.loads(
    (FIXTURES / "expected" / "identities.json").read_text(encoding="utf-8")
)
PAYLOADS = sorted(path.name for path in FIXTURES.glob("*.json"))
REPLAYS = dict(workloads.BY_FIXTURE)
EVERY = "instrument_every_contract.json"


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _read(name: str, payload: Any) -> Any:
    return importlib.import_module(DECODERS[_kind(name)]).from_primitives(payload)


# --------------------------------------------------------------------------- #
# What is frozen
# --------------------------------------------------------------------------- #


def test_the_five_formats_it_moved_are_frozen_at_their_newest_version() -> None:
    frozen: dict[str, int] = {}
    for name in PAYLOADS:
        payload = deserialize(_text(name))
        for kind, path in _versions(_kind(name), payload):
            frozen[kind] = max(frozen.get(kind, 0), _at(payload, path)["schema_version"])
    newest = {}
    for kind in SINCE:
        module, constant = NEWEST[kind].split(":")
        newest[kind] = getattr(importlib.import_module(module), constant)
    assert newest == SINCE == {kind: frozen[kind] for kind in SINCE}


def test_no_frozen_file_was_edited_after_4_5_0_wrote_it() -> None:
    assert _files(FIXTURES) == IDENTITIES["files"]
    assert set(REPLAYS) == {name for name in PAYLOADS if name.startswith("replay_")}


#: A host whose maths library is another. Little of this set asks one for anything.
ELSEWHERE = ANOTHER_HOST[: ANOTHER_HOST.index("assert len(moved)")]


@pytest.mark.parametrize("command", [[], ["-c", ELSEWHERE]], ids=["here", "another library"])
def test_this_build_writes_the_set_again_byte_for_byte(tmp_path: Path, command: list[str]) -> None:
    """On this host, and as on one whose maths library differs in the last digit."""

    done = subprocess.run(
        [sys.executable, *command, str(GENERATOR), str(tmp_path / "again"), "--release",
         alphalab.__version__],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONHASHSEED": "45"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    expected = (tmp_path / "again" / "expected" / "identities.json").read_text("utf-8")
    assert json.loads(expected) == IDENTITIES
    assert _files(tmp_path / "again") == IDENTITIES["files"]


@pytest.mark.parametrize("name", PAYLOADS)
def test_every_payload_is_read_and_written_back_byte_for_byte(name: str) -> None:
    assert serialize(_read(name, json.loads(_text(name)))) == _text(name).rstrip("\n")


@pytest.mark.parametrize("fixture", sorted(workloads.HOLDS))
def test_each_payload_carries_what_it_was_chosen_to_freeze(fixture: str) -> None:
    holds, frozen = workloads.HOLDS[fixture], REPLAYS[fixture]
    text = _text(fixture)
    assert deserialize(text)["run"]["pipeline"]["schema_version"] == holds.pipeline_version
    assert all(part in text for part in holds.replay), holds.replay
    if holds.registry:
        assert frozen.registry is not None
        assert all(part in _text(frozen.registry) for part in holds.registry), holds.registry


def _keys(payload: Any) -> Iterable[str]:
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            yield key
            yield from _keys(value)
    elif isinstance(payload, list):
        for value in payload:
            yield from _keys(value)


def test_the_registry_holds_every_kind_of_contract_and_every_convention() -> None:
    payload = json.loads(_text(EVERY))
    kinds = {record["terms"]["kind"] for record in payload["instruments"] if record["terms"]}
    assert kinds >= {*RATES_TERMS_KINDS, "fx", "option"}
    stated = set(_keys(payload))
    assert stated >= {
        "allows_negative_prices", "closes_remainder", "conversion", "haircut", "last_trade_at",
        "locks", "maximum_quantity", "notionals", "other_line", "resale", "reset", "revisions",
        "sale_on_margin", "short_sale_tests", "stub", "value",
    }  # fmt: skip
    values = {
        record["economics"]["value"]["kind"] for record in payload["instruments"]
        if record["economics"] and "value" in record["economics"]
    }  # fmt: skip
    assert values == {"inverse", "yield_quoted_bond", "yield_quoted_bill"}
    assert "commodity" in {record["asset_type"] for record in payload["instruments"]}


def test_each_reason_to_write_the_newest_pipeline_has_a_payload() -> None:
    """``snapshot._written_version`` lists them, and the docstring beside it says so."""

    reasons = {
        "taken": "share_taken", "wakes": "timers", "limits.currencies": "currency_limits",
        "limits.instruments": "named_limit", "calendars.changes": "changing_terms",
        "controls": "delivered_rules", "judged_at": "whole_instant",
        "on_failure": "failed_strategy", "keep_results": "crossed", "haircuts": "haircut",
        "ExecutionRouting.NAMED": "named_plan", "_names_a_request": "named_requests",
        "_works_as_v45_works_one": "priced_package", "breached": "named_limit",
        "retention.refusals": "refusals", "packages_at_venue": "priced_package",
        "host_algorithms": "priced_package",
    }  # fmt: skip
    from alphalab.runtime import snapshot

    source = Path(snapshot.__file__).read_text(encoding="utf-8")
    (condition,) = re.findall(
        r"    if \(\n((?:        .*\n)+)    \):\n        return PIPELINE_SNAPSHOT_SCHEMA\n", source
    )
    for part, name in reasons.items():
        assert part in condition, part
        found = json.loads(_text(f"replay_{name}.json"))["run"]["pipeline"]["schema_version"]
        assert found == snapshot.PIPELINE_SNAPSHOT_SCHEMA, name
    clauses = [line for line in condition.splitlines() if line.strip()]
    unnamed = [line for line in clauses if not any(part in line for part in reasons)]
    assert unnamed == [], "a reason no frozen payload has"


# --------------------------------------------------------------------------- #
# Taken on to the end
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("fixture", sorted(REPLAYS))
def test_a_paused_replay_resumes_to_the_result_4_5_0_computed(fixture: str) -> None:
    from alphalab.backtesting.replay_snapshot import from_primitives

    frozen, recorded = REPLAYS[fixture], IDENTITIES["replays"][fixture]
    assert (recorded["workload"], recorded["paused_after"]) == (frozen.origin, frozen.paused_after)
    resumed = frozen.inputs().resumed(from_primitives(json.loads(_text(fixture))))
    assert digest_run(resumed).result_id == recorded["uninterrupted_result_id"]


def test_a_session_goes_on_to_its_end_and_keeps_what_its_venue_was_told() -> None:
    payload = _text("live_told.json")
    reached = digest_run(workloads.live_continued(payload)).result_id
    assert reached == IDENTITIES["sessions"]["live_told.json"]
    (bid,) = deserialize(payload)["broker"]["orders"]
    assert (bid["expire_at"], bid["venue"]) == (9.0, "XNYS")
    assert deserialize(payload)["run"]["pipeline"]["config"]["host_algorithms"] == ["patient"]


_ELSEWHERE = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path
    from alphalab.backtesting.replay_snapshot import from_primitives
    from alphalab.lifecycle import digest_run
    from tests.regression import v4_5_0_workloads as workloads
    for name in workloads.BY_FIXTURE:
        text = (Path(sys.argv[1]) / name).read_text(encoding="utf-8")
        resumed = workloads.BY_FIXTURE[name].inputs().resumed(from_primitives(json.loads(text)))
        print(name, digest_run(resumed).result_id)
    """
)


def test_each_goes_on_in_a_fresh_process_to_the_same_result() -> None:
    """Another interpreter, another hash seed: the payload and the workload are all it is given."""

    finished = subprocess.run(
        [sys.executable, "-c", _ELSEWHERE, str(FIXTURES)],
        cwd=ROOT, env={**os.environ, "PYTHONHASHSEED": "20270102", "PYTHONPATH": str(ROOT)},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert finished.returncode == 0, finished.stderr
    reached = dict(line.split() for line in finished.stdout.splitlines())
    recorded = IDENTITIES["replays"]
    assert reached == {name: each["uninterrupted_result_id"] for name, each in recorded.items()}


def test_each_registry_is_the_one_its_replay_held() -> None:
    from tests.integration.test_a_researchers_own_terms_are_saved import Spread, Squared

    own = [Spread(Decimal("0.2")), Squared(Decimal("0.01"))]
    for fixture, frozen in REPLAYS.items():
        assert frozen.registry is not None
        snapshot = read_registry(json.loads(_text(frozen.registry)))
        digest = registry_digest(restore(snapshot, supplied=own))
        assert digest == IDENTITIES["registries"][frozen.registry]
        assert deserialize(_text(fixture))["instruments_digest"] == digest
    every = restore(read_registry(json.loads(_text(EVERY))))
    assert registry_digest(every) == IDENTITIES["registries"][EVERY]
    assert every == workloads.every_contract()
    assert serialize(capture_registry(every)) == _text(EVERY).rstrip("\n")


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #

#: Each payload that holds something a format's older version had no word for.
OLDER = [
    *((f"replay_{name}.json", "pipeline", 10) for name in (
        "changing_terms", "crossed", "currency_limits", "delivered_rules", "failed_strategy",
        "haircut", "named_limit", "named_plan", "named_requests", "priced_package", "refusals",
        "share_taken", "timers", "whole_instant",
    )),
    *((f"replay_{name}.json", "portfolio", 6) for name in (
        "haircut", "own_terms", "named_plan", "payable_dividend", "quoted_in_yield",
    )),
    *((f"replay_{name}.json", "allocation", 4) for name in ("crossed", "named_requests")),
    ("live_told.json", "pipeline", 10), ("live_told.json", "broker", 3),
    *((f"instrument_{name}.json", "instrument", 5) for name in (
        "changing_terms", "conversion", "every_contract", "named_plan", "own_terms",
        "quoted_in_yield",
    )),
]  # fmt: skip


@pytest.mark.parametrize(("name", "kind", "older"), OLDER)
def test_a_payload_that_says_it_is_older_than_what_it_holds_is_refused(
    name: str, kind: str, older: int
) -> None:
    payload = json.loads(_text(name))
    path = dict(_versions(_kind(name), payload))[kind]
    for version in range(1, older + 1):
        damaged = copy.deepcopy(payload)
        _at(damaged, path)["schema_version"] = version
        with (
            warnings.catch_warnings(), pytest.raises((*DECLARED, PersistenceError))
        ):  # fmt: skip
            warnings.simplefilter("ignore", SchemaUpgradeWarning)
            _read(name, damaged)


@pytest.mark.parametrize("kind", sorted(SINCE))
def test_a_payload_of_a_version_nobody_has_written_is_refused(kind: str) -> None:
    name = next(name for name, each, _ in OLDER if each == kind)
    payload = json.loads(_text(name))
    _at(payload, dict(_versions(_kind(name), payload))[kind])["schema_version"] += 1
    with pytest.raises((*DECLARED, PersistenceError)):
        _read(name, payload)


def test_the_list_above_is_of_every_payload_written_at_a_newest_version() -> None:
    newest = {
        (name, kind)
        for name in PAYLOADS
        for payload in (json.loads(_text(name)),)
        for kind, path in _versions(_kind(name), payload)
        if SINCE.get(kind) == _at(payload, path)["schema_version"]
    }
    assert newest == {(name, kind) for name, kind, _ in OLDER}
