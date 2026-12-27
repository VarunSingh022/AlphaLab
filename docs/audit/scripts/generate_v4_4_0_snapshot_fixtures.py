"""Write the v4.4.0 golden snapshot payloads every later build must read (W35, ADR-0101).

The payloads it writes are frozen in ``tests/fixtures/snapshots/v4.4.0``, and every later
build must keep reading them (or refuse them for the documented reason). It runs against this
repository at the commit being frozen, as v4.3.0's did: 4.4.0 was developed under its own
version, so the source is the release candidate and not a tag::

    PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py "${OUT}"

Run twice, into two empty directories, it writes the same bytes: every identifier comes from a
seeded stream.

What it writes, every file the exact text ``alphalab.persistence`` wrote:

* everything ``generate_v4_3_0_snapshot_fixtures.py`` writes, by its own functions, so a
  payload of a workload both releases froze can be compared byte for byte with v4.3.0's;
* ``replay_*.json``: v4.3.0's twenty paused replays, and thirteen of 4.4.0's own
  (``v4_4_0_workloads.V4_4_REPLAYS``), each with the registry it held;
* ``live_bracket.json``, a live session stopped with news to tell and a request to send;
  ``run_branch.json``, a run taken up on a branch of its identifier stream;
  ``fx_feed_curves.json``, a rate feed holding forward curves and discount factors; and
  ``lifecycle_counted.json``, registries approved at a counted instant;
* ``evidence_store/``: v4.3.0's three, and a run's manifest and provenance made together;
* ``expected/identities.json``: the ``result_id`` each workload reaches when nothing stops it,
  the capture a captured one makes, each registry's digest, each piece of evidence's reference,
  and the SHA-256 of every other file written.

Before writing a payload, the script holds the build to its own contract: read back and taken
on with freshly built objects, it finishes as the run nothing stopped does, and it carries what
it was chosen to freeze.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


def _sessions(root: Path, workloads: ModuleType, write: Any) -> dict[str, str]:
    """The live session and the branched run: each one's payload, and the result it reaches."""

    from alphalab.lifecycle import digest_run

    reached = {}
    for name, make, go_on in (
        ("live_bracket.json", workloads.live_session, workloads.live_continued),
        ("run_branch.json", workloads.branched_run, workloads.branch_continued),
    ):
        payload, whole = make()
        result = digest_run(whole).result_id
        again = digest_run(go_on(payload)).result_id
        assert again == result, f"{name}: continued to {again}, not {result}"
        write(root, name, payload)
        reached[name] = result
    return reached


def _captures(workloads: ModuleType) -> dict[str, dict[str, Any]]:
    """What each captured replay captures, whole and taken on from where it was paused."""

    from alphalab.backtesting.replay_snapshot import capture, from_primitives
    from alphalab.persistence import deserialize, serialize

    found = {}
    for frozen in workloads.V4_4_REPLAYS:
        inputs = frozen.inputs()
        if not isinstance(inputs, workloads.CapturedInputs):
            continue
        whole = inputs.whole().record
        payload = deserialize(serialize(capture(inputs.paused(frozen.paused_after))))
        assert inputs.gone_on(from_primitives(payload)).record == whole, frozen.fixture
        found[frozen.fixture] = {
            "series_id": whole.series_id,
            "trace_id": whole.trace_id,
            "returns": len(whole.returns),
        }
    return found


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

    before = _load(HERE / "generate_v4_3_0_snapshot_fixtures.py")
    first = _load(HERE / "generate_v3_11_0_snapshot_fixtures.py")
    workloads = _load(REPO / "tests" / "regression" / "v4_4_0_workloads.py")
    before._import_with_seeded_uuid4("tests.regression.test_allocation_snapshot")
    with id_scope(before.SEED):
        first.main(root)
        replays, registries = before._replays(root, workloads)
        chains = before._checkpoint_chains(root, workloads)
        sessions = _sessions(root, workloads, before._write)
        before._write(root, "fx_feed_curves.json", workloads.rate_feed())
        before._write(root, "lifecycle_counted.json", workloads.counted_lifecycle())
        evidence = before._evidence(root, workloads)
        captures = _captures(workloads)
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    identities = {
        "written_by": "docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py",
        "replays": replays,
        "captures": captures,
        "checkpoints": chains,
        "sessions": sessions,
        "registries": registries,
        "evidence": evidence,
        "files": files,
    }
    before._write(
        root, "expected/identities.json", json.dumps(identities, indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("root", type=Path, help="an empty directory to write the payloads into")
    parser.add_argument("--release", default="4.4.0", help="the release being frozen (4.4.0)")
    arguments = parser.parse_args()
    main(arguments.root, arguments.release)
