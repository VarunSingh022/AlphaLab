"""Write the v4.3.0 golden snapshot payloads every later build must read (plan WS-01, M13).

The payloads it writes are frozen in ``tests/fixtures/snapshots/v4.3.0``, and
every later build must keep reading them (or refuse them for the documented
reason). It runs against this repository at the commit being frozen -- 4.3.0
was developed under its own version, so the source is the release candidate,
not a tag::

    PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py "${OUT}"

Run twice, into two empty directories, it writes the same bytes: every
identifier comes from a seeded stream -- each run seeds its own, and one outer
stream covers the rest.

What it writes, every file the exact text ``alphalab.persistence`` wrote:

* what ``generate_v3_11_0_snapshot_fixtures.py`` writes -- run unchanged, as it
  was for v3.12.0, v3.13.0 and v4.2.1 -- at 4.3.0's schemas: portfolio, OMS,
  allocation (twice), the instrument registry, lifecycle, the FX feed, a
  backtest run and one with trade prints, a live session and its broker, and
  the run-state store;
* ``replay_*.json``: v4.2.1's eleven paused replays, written as 4.3.0 writes
  them, and nine of 4.3.0's own (``v4_3_0_workloads.V4_3_REPLAYS``): the
  pipeline's version 9 under next-open fills, a resting remainder, priced
  latency and declared venues; a retention policy keeping the equity curve;
  delivered controls; an FX forward and an NDF; a historical universe. Each
  ``instrument_*.json`` is the registry its replay held;
* ``checkpoints/``: v4.2.1's chain (checkpoint schema 2, a run given no
  schedule binding), the full capture its last link reaches, and a checkpoint
  bound to its schedule (schema 3);
* ``evidence_store/``: a reproducibility manifest, a strategy fingerprint and a
  run's provenance (run provenance schema 1) in a file evidence store;
* ``expected/identities.json``: the ``result_id`` of each workload run
  uninterrupted, each registry's digest, each piece of evidence's reference,
  and the SHA-256 of every other file written.

Before writing a replay, the script holds the build to its own contract: the
payload, read back and resumed with freshly built objects, finishes as the
uninterrupted run does, and it carries what it was chosen to freeze.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[3]

#: The identifier stream every payload not seeded by its own run is written under:
#: v4.2.1's, so a payload of a workload both releases froze can be compared byte
#: for byte with what v4.2.1 wrote.
SEED = 4_210


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _import_with_seeded_uuid4(name: str) -> None:
    """Import the test helper ``name`` while ``uuid.uuid4`` draws from a seeded stream.

    ``tests/regression/test_allocation_snapshot.py``, which the earlier
    generator imports, draws its identifiers from ``uuid4`` as it is imported;
    imported first, here, it holds the same ones on every run.
    """

    import uuid
    from unittest import mock

    from alphalab.common.ids import DeterministicIdSource

    source = DeterministicIdSource(SEED)
    with mock.patch("uuid.uuid4", lambda: uuid.UUID(source())):
        importlib.import_module(name)


def _write(root: Path, name: str, payload: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8", newline="\n")
    print("wrote", name, len(payload), "bytes")


def _replays(root: Path, workloads: ModuleType) -> tuple[dict[str, Any], dict[str, str]]:
    from alphalab.backtesting.replay_snapshot import capture, from_primitives
    from alphalab.instrument.snapshot import capture as capture_registry
    from alphalab.instrument.snapshot import registry_digest
    from alphalab.lifecycle import digest_run
    from alphalab.persistence import deserialize, serialize

    replays: dict[str, Any] = {}
    registries: dict[str, str] = {}
    for frozen in workloads.FROZEN_REPLAYS:
        inputs = frozen.inputs()
        paused = inputs.paused(frozen.paused_after)
        payload = serialize(capture(paused))
        whole = digest_run(inputs.uninterrupted()).result_id
        resumed = digest_run(inputs.resumed(from_primitives(deserialize(payload)))).result_id
        assert resumed == whole, f"{frozen.fixture}: resumed to {resumed}, not {whole}"
        registry = inputs.config.pipeline.instruments
        assert (registry is None) == (frozen.registry is None), frozen.fixture
        registry_text = "" if registry is None else serialize(capture_registry(registry))
        holds = workloads.HOLDS.get(frozen.fixture)
        if holds is not None:
            version = deserialize(payload)["run"]["pipeline"]["schema_version"]
            assert version == holds.pipeline_version, (frozen.fixture, version)
            for text in holds.replay:
                assert text in payload, f"{frozen.fixture} does not carry {text}"
            for text in holds.registry:
                assert text in registry_text, f"{frozen.registry} does not carry {text}"
        _write(root, frozen.fixture, payload)
        replays[frozen.fixture] = {
            "workload": frozen.origin,
            "paused_after": frozen.paused_after,
            "records": len(inputs.dataset.records),
            "uninterrupted_result_id": whole,
        }
        if registry is not None:
            assert frozen.registry is not None
            _write(root, frozen.registry, registry_text)
            registries[frozen.registry] = registry_digest(registry)
    return replays, registries


def _checkpoint_chains(root: Path, workloads: ModuleType) -> dict[str, Any]:
    from alphalab.lifecycle import digest_run
    from alphalab.persistence import deserialize
    from alphalab.runtime.checkpoint import restore_checkpoints

    links, full, finished = workloads.chain()
    whole = digest_run(finished).result_id
    for index, payload in enumerate(links):
        _write(root, f"checkpoints/chain_{index}.json", payload)
    _write(root, f"checkpoints/full_{workloads.CHAIN_TAKEN[-1]}.json", full)
    restored = restore_checkpoints(links, workloads.chain_objects())
    resumed = digest_run(workloads.chain_continued(restored)).result_id
    assert resumed == whole, f"the chain resumed to {resumed}, not {whole}"

    bound, uninterrupted = workloads.bound_chain()
    assert deserialize(bound)["schema_version"] == 3, "the bound checkpoint is not schema 3"
    bound_whole = digest_run(uninterrupted).result_id
    continued = digest_run(workloads.bound_continued(bound)).result_id
    assert continued == bound_whole, f"the bound checkpoint continued to {continued}"
    _write(root, f"checkpoints/bound_{workloads.BOUND_TAKEN}.json", bound)
    return {
        "chain": {
            "workload": "tests/integration/replay_workload.py, run as a session",
            "taken": list(workloads.CHAIN_TAKEN),
            "records": finished.run.processed,
            "uninterrupted_result_id": whole,
        },
        "bound": {
            "workload": "tests/integration/test_run_provenance.py, driven by hand",
            "taken": workloads.BOUND_TAKEN,
            "uninterrupted_result_id": bound_whole,
        },
    }


def _evidence(root: Path, workloads: ModuleType) -> list[dict[str, str]]:
    from alphalab.model_registry.evidence import file_evidence_store

    folder = root / "evidence_store"
    folder.mkdir()
    store = file_evidence_store(folder)
    refs = [store.put(value) for value in workloads.evidence()]
    print("wrote evidence_store/:", ", ".join(ref.kind for ref in refs))
    return [{"kind": ref.kind, "identity": ref.identity, "digest": ref.digest} for ref in refs]


def main(root: Path, release: str) -> None:
    import alphalab
    from alphalab.common.ids import id_scope

    source = Path(alphalab.__file__).resolve().parents[1]
    assert alphalab.__version__ == release, (
        f"run against {release}'s source, not alphalab {alphalab.__version__} at {source}"
    )
    print(f"alphalab {alphalab.__version__} from {source}")
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"{root} is not empty: write a fresh set, never over an old one")
    root.mkdir(parents=True, exist_ok=True)

    earlier = _load(
        Path(__file__).with_name("generate_v3_11_0_snapshot_fixtures.py"),
        "generate_v3_11_0_snapshot_fixtures",
    )
    workloads = _load(REPO / "tests" / "regression" / "v4_3_0_workloads.py", "v4_3_0_workloads")
    _import_with_seeded_uuid4("tests.regression.test_allocation_snapshot")
    with id_scope(SEED):
        earlier.main(root)
        replays, registries = _replays(root, workloads)
        chains = _checkpoint_chains(root, workloads)
        evidence = _evidence(root, workloads)
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    identities = {
        "written_by": "docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py",
        "replays": replays,
        "checkpoints": chains,
        "registries": registries,
        "evidence": evidence,
        "files": files,
    }
    _write(root, "expected/identities.json", json.dumps(identities, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("root", type=Path, help="an empty directory to write the payloads into")
    parser.add_argument("--release", default="4.3.0", help="the release being frozen (4.3.0)")
    arguments = parser.parse_args()
    main(arguments.root, arguments.release)
