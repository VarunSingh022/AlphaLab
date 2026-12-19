"""Every payload 4.3.0 writes is read by this build: ``tests/fixtures/snapshots/v4.3.0``.

The fixtures were produced by ``docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py``
against the release's own source (see the README there). They are the first
frozen payloads of the formats v4.3 moved or added -- the pipeline's version 9,
checkpoint 3, run provenance 1 -- and of the terms a run writes only when it
uses them: a package's legs, a resting remainder, priced latency, declared
venues and a router, a retention policy keeping the equity curve, delivered
controls, an FX forward, an NDF, a historical universe.

The oracles are v4.2.1's, and two more. A paused replay or a checkpoint, given
back to the workload that wrote it with freshly built objects, finishes with
the ``result_id`` 4.3.0 computed for the run that never stopped. Each payload
carries what it was chosen to freeze. And every workload v4.2.1 froze, written
again by 4.3.0, is the bytes v4.2.1 wrote -- but for the tracker's run
identifiers, which v4.3 derives from what a run is (DET-007).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import textwrap
import warnings
from pathlib import Path
from typing import Any

import pytest

from alphalab.lifecycle import digest_run
from alphalab.persistence import FileRunStateStore, RunStateRef, deserialize, serialize
from tests.regression import v4_3_0_workloads as workloads

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "snapshots" / "v4.3.0"
EARLIER = ROOT / "tests" / "fixtures" / "snapshots" / "v4.2.1"
IDENTITIES: dict[str, Any] = json.loads(
    (FIXTURES / "expected" / "identities.json").read_text(encoding="utf-8")
)

#: Which decoder reads each top-level payload, by file name -- the certificate's REP-3 map.
DECODERS = {
    "portfolio": "alphalab.portfolio.snapshot",
    "oms": "alphalab.oms.snapshot",
    "allocation": "alphalab.allocation.snapshot",
    "instrument": "alphalab.instrument.snapshot",
    "lifecycle": "alphalab.lifecycle.snapshot",
    "fx_feed": "alphalab.portfolio.fx_feed",
    "broker": "alphalab.broker.snapshot",
    "run": "alphalab.runtime.run_snapshot",
    "live": "alphalab.runtime.live_snapshot",
    "replay": "alphalab.backtesting.replay_snapshot",
}
PAYLOADS = sorted(path.name for path in FIXTURES.glob("*.json"))
REPLAYS = dict(workloads.BY_FIXTURE)


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _decoder(name: str) -> str:
    stem = Path(name).stem
    (module,) = [
        module
        for prefix, module in DECODERS.items()
        if stem == prefix or stem.startswith(prefix + "_")
    ]
    return module


def test_every_durable_kind_and_envelope_state_model_lists_is_frozen() -> None:
    """Every row of STATE_MODEL's durability table has a payload, and v4.3's new formats too."""

    text = (ROOT / "docs" / "STATE_MODEL.md").read_text(encoding="utf-8")
    table = re.findall(r"^\| `\w+` \| `([\w.]+)` \| `\w+` \| \d+ \|$", text, re.MULTILINE)
    decoded = {_decoder(name).removeprefix("alphalab.") for name in PAYLOADS}

    assert len(table) == 11
    # The pipeline is the run's: every run, live and replay payload nests one.
    assert set(table) - decoded == {"runtime.snapshot"}
    pipelines = {
        name: deserialize(_text(name))["run"]["pipeline"]["schema_version"]
        for name in PAYLOADS
        if name.startswith("replay_")
    }
    assert set(pipelines.values()) == {8, 9}, pipelines
    assert list((FIXTURES / "run_store").rglob("*.runstate"))
    assert len(list((FIXTURES / "checkpoints").glob("chain_*.json"))) == 3
    assert deserialize(_text(f"checkpoints/bound_{workloads.BOUND_TAKEN}.json"))[
        "schema_version"
    ] == (3)
    assert len(list((FIXTURES / "evidence_store" / "artifacts").rglob("*.artifact"))) == 3
    assert set(REPLAYS) == {name for name in PAYLOADS if name.startswith("replay_")}


def test_no_frozen_file_was_edited_after_4_3_0_wrote_it() -> None:
    on_disk = {
        path.relative_to(FIXTURES).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(FIXTURES.rglob("*"))
        if path.is_file() and path.name != "README.md"
    }
    on_disk.pop("expected/identities.json")

    assert on_disk == IDENTITIES["files"]


@pytest.mark.parametrize("name", PAYLOADS)
def test_every_payload_is_read_and_written_back_byte_for_byte(name: str) -> None:
    text = _text(name)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        snapshot = importlib.import_module(_decoder(name)).from_primitives(json.loads(text))

    assert [str(item.message) for item in caught] == []
    assert serialize(snapshot) == text.rstrip("\n")


@pytest.mark.parametrize("fixture", sorted(REPLAYS))
def test_a_paused_replay_resumes_to_the_result_4_3_0_computed(fixture: str) -> None:
    from alphalab.backtesting.replay_snapshot import from_primitives

    frozen, recorded = REPLAYS[fixture], IDENTITIES["replays"][fixture]
    assert (recorded["workload"], recorded["paused_after"]) == (frozen.origin, frozen.paused_after)
    snapshot = from_primitives(json.loads(_text(fixture)))

    resumed = frozen.inputs().resumed(snapshot)

    assert digest_run(resumed).result_id == recorded["uninterrupted_result_id"]


@pytest.mark.parametrize("fixture", sorted(workloads.HOLDS))
def test_each_of_v4_3_s_payloads_carries_what_it_was_chosen_to_freeze(fixture: str) -> None:
    holds, frozen = workloads.HOLDS[fixture], REPLAYS[fixture]
    text = _text(fixture)

    assert deserialize(text)["run"]["pipeline"]["schema_version"] == holds.pipeline_version
    assert all(part in text for part in holds.replay), holds.replay
    if holds.registry:
        assert frozen.registry is not None
        assert all(part in _text(frozen.registry) for part in holds.registry), holds.registry


@pytest.mark.parametrize(
    "fixture", sorted(name for name, frozen in REPLAYS.items() if frozen.registry is not None)
)
def test_each_registry_is_the_one_its_replay_held(fixture: str) -> None:
    from alphalab.instrument.snapshot import from_primitives, registry_digest, restore

    frozen = REPLAYS[fixture]
    assert frozen.registry is not None
    registry = restore(from_primitives(json.loads(_text(frozen.registry))))
    digest = registry_digest(registry)

    assert digest == IDENTITIES["registries"][frozen.registry]
    assert deserialize(_text(fixture))["instruments_digest"] == digest
    held = frozen.inputs().config.pipeline.instruments
    assert held is not None and registry_digest(held) == digest


def test_the_checkpoint_chain_reads_as_its_full_capture_and_continues_to_its_result() -> None:
    from alphalab.common.serialization import to_serializable
    from alphalab.runtime.checkpoint import read_checkpoints, restore_checkpoints
    from alphalab.runtime.run_snapshot import from_primitives

    recorded = IDENTITIES["checkpoints"]["chain"]
    assert tuple(recorded["taken"]) == workloads.CHAIN_TAKEN
    folder = FIXTURES / "checkpoints"
    chain = [
        (folder / f"chain_{index}.json").read_text(encoding="utf-8").rstrip("\n")
        for index in range(len(workloads.CHAIN_TAKEN))
    ]
    # Given no schedule binding, a checkpoint is still written as version 2 (ADR-0053).
    assert {deserialize(payload)["schema_version"] for payload in chain} == {2}
    full = (folder / f"full_{workloads.CHAIN_TAKEN[-1]}.json").read_text(encoding="utf-8")

    assert to_serializable(read_checkpoints(chain)) == to_serializable(
        from_primitives(deserialize(full))
    )
    restored = restore_checkpoints(chain, workloads.chain_objects())
    continued = workloads.chain_continued(restored)
    assert digest_run(continued).result_id == recorded["uninterrupted_result_id"]


def test_a_checkpoint_bound_to_its_schedule_continues_to_its_result() -> None:
    recorded = IDENTITIES["checkpoints"]["bound"]
    assert recorded["taken"] == workloads.BOUND_TAKEN
    payload = _text(f"checkpoints/bound_{workloads.BOUND_TAKEN}.json").rstrip("\n")
    assert deserialize(payload)["schedule"]["scheme"] == "alphalab.run_schedule.v1"

    continued = workloads.bound_continued(payload)

    assert digest_run(continued).result_id == recorded["uninterrupted_result_id"]


def test_the_run_store_file_holds_the_backtest_payload() -> None:
    store = FileRunStateStore(FIXTURES / "run_store")

    assert store.get(RunStateRef("golden-run", 1)) == _text("run_backtest.json").rstrip("\n")


def test_the_evidence_store_reads_back_verified_and_this_build_computes_the_same() -> None:
    from alphalab.backtesting.provenance import provenance_from_primitives
    from alphalab.model_registry.evidence import EvidenceRef, file_evidence_store

    store = file_evidence_store(FIXTURES / "evidence_store")
    values = workloads.evidence()
    for recorded, value in zip(IDENTITIES["evidence"], values, strict=True):
        ref = store.find(recorded["kind"], recorded["identity"])
        assert ref == EvidenceRef(recorded["kind"], recorded["identity"], recorded["digest"])
        assert (value.evidence_kind, value.evidence_identity) == (ref.kind, ref.identity)
        assert store.get(ref).value == deserialize(serialize(value))
    filed = store.find("run_provenance", IDENTITIES["evidence"][-1]["identity"])
    assert filed is not None
    provenance = provenance_from_primitives(store.get(filed).value)
    assert provenance.schema_version == 1 and provenance == values[-1]


#: Fields a tracker run's identifier reaches, which v4.3 derives (DET-007).
_DERIVED_FROM_THE_RUN = frozenset({"run_id", "experiment_run", "checksum"})


def _without_run_identifiers(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _without_run_identifiers(item)
            for key, item in value.items()
            if key not in _DERIVED_FROM_THE_RUN
        }
    if isinstance(value, list):
        return [_without_run_identifiers(item) for item in value]
    return value


def test_every_workload_v4_2_1_froze_is_written_by_4_3_0_as_v4_2_1_wrote_it() -> None:
    """A run declaring none of v4.3's options writes what v4.2.1 wrote, byte for byte.

    One file differs: the lifecycle's tracker run, whose identifier v4.3
    derives from what the run is (DET-007, ``test_registries_derive_their_ids``)
    -- and the release packages' checksums over it. With those set aside, the
    lifecycle payloads are equal too.
    """

    shared = sorted(
        path.relative_to(EARLIER).as_posix()
        for path in EARLIER.rglob("*")
        if path.is_file() and path.name != "README.md" and "expected" not in path.parts
    )
    differ = [
        name for name in shared if (EARLIER / name).read_bytes() != (FIXTURES / name).read_bytes()
    ]

    assert len(shared) == 41
    assert differ == ["lifecycle.json"]
    earlier, now = (
        json.loads((folder / "lifecycle.json").read_text(encoding="utf-8"))
        for folder in (EARLIER, FIXTURES)
    )
    assert _without_run_identifiers(earlier) == _without_run_identifiers(now)
    assert {run["run_id"][14] for run in now["runs"]} == {"5"}, "a uuid5, derived"


_RESUME_ELSEWHERE = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path
    from alphalab.backtesting.replay_snapshot import from_primitives
    from alphalab.lifecycle import digest_run
    from tests.regression import v4_3_0_workloads as workloads
    frozen = workloads.BY_FIXTURE[sys.argv[1]]
    payload = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(digest_run(frozen.inputs().resumed(from_primitives(payload))).result_id)
    """
)


@pytest.mark.parametrize("fixture", ["replay_venues.json", "replay_delivered_controls.json"])
def test_a_paused_replay_resumes_in_a_fresh_process_to_the_same_result(fixture: str) -> None:
    """Another interpreter, another hash seed: the payload and the workload are all it is given."""

    finished = subprocess.run(
        [sys.executable, "-c", _RESUME_ELSEWHERE, fixture, str(FIXTURES / fixture)],
        cwd=ROOT,
        env={**os.environ, "PYTHONHASHSEED": "20261213", "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == IDENTITIES["replays"][fixture]["uninterrupted_result_id"]
