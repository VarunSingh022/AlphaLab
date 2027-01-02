"""Write the v4.5.0 golden snapshot payloads every later build must read (ADR-0101).

The payloads it writes are frozen in ``tests/fixtures/snapshots/v4.5.0``, and every later
build must keep reading them (or refuse them for the documented reason). It runs against this
repository at the commit being frozen, as v4.4.0's did: 4.5.0 was developed under its own
version, so the source is the release candidate and not a tag::

    PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py "${OUT}"

Run twice, into two empty directories, it writes the same bytes: every identifier comes from a
seeded stream.

It writes what 4.5.0 writes and no release before it did. What 4.4.0 froze is not written a
second time: ``test_schema_upgrades_v4_4_0.py`` runs that set's own generator on this build and
finds every byte as it was. Every file is the exact text ``alphalab.persistence`` wrote:

* ``replay_*.json``: the nineteen paused replays of ``v4_5_0_workloads.FROZEN_REPLAYS``, each
  with the registry it held, ``instrument_*.json``;
* ``instrument_every_contract.json``: a registry of one instrument of each kind of contract,
  and of each convention an instrument may state only since v4.5;
* ``live_told.json``: a live session stopped with its line down, whose venue was told when an
  order ends and where it goes;
* ``expected/identities.json``: the ``result_id`` each workload reaches when nothing stops it,
  each registry's digest, and the SHA-256 of every other file written.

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

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


def main(root: Path, release: str) -> None:
    import alphalab
    from alphalab.common.ids import id_scope
    from alphalab.instrument.snapshot import capture, from_primitives, registry_digest, restore
    from alphalab.lifecycle import digest_run
    from alphalab.persistence import deserialize, serialize

    source = Path(alphalab.__file__).resolve().parents[1]
    assert alphalab.__version__ == release, (
        f"run against {release}'s source, not alphalab {alphalab.__version__} at {source}"
    )
    print(f"alphalab {alphalab.__version__} from {source}")
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"{root} is not empty: write a fresh set, never over an old one")
    root.mkdir(parents=True, exist_ok=True)

    first = _load(HERE / "generate_v4_3_0_snapshot_fixtures.py")
    workloads = _load(REPO / "tests" / "regression" / "v4_5_0_workloads.py")
    with id_scope(first.SEED):
        replays, registries = first._replays(root, workloads)
        every = workloads.every_contract()
        written = serialize(capture(every))
        assert restore(from_primitives(deserialize(written))) == every
        first._write(root, "instrument_every_contract.json", written)
        registries["instrument_every_contract.json"] = registry_digest(every)
    payload, whole = workloads.live_session()
    reached = digest_run(whole).result_id
    again = digest_run(workloads.live_continued(payload)).result_id
    assert again == reached, f"live_told.json: continued to {again}, not {reached}"
    first._write(root, "live_told.json", payload)
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    identities = {
        "written_by": "docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py",
        "replays": replays,
        "registries": registries,
        "sessions": {"live_told.json": reached},
        "files": files,
    }
    first._write(
        root, "expected/identities.json", json.dumps(identities, indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("root", type=Path, help="an empty directory to write the payloads into")
    parser.add_argument("--release", default="4.5.0", help="the release being frozen (4.5.0)")
    arguments = parser.parse_args()
    main(arguments.root, arguments.release)
