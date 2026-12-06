"""Time the spine set's four run paths for several trees on this interpreter, in turn.

usage: python spike/measure_trees.py ROUNDS LABEL=ROOT [LABEL=ROOT ...]

Native-compilation spike (not for the development branch). Each tree is timed
by ``benchmark_spine_set.measure()`` in a fresh interpreter whose ``alphalab`` is
that tree's (asserted, and reported as native or pure); the workload code is the
first tree's ``benchmarks`` for every tree, so only the library differs -- the
methodology of ``benchmark_spine_set.side_by_side``. Rounds rotate the order;
each path's fastest is kept. Ratios are printed for every pair, each path on
its own: nothing is averaged.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

rounds = int(sys.argv[1])
trees = [tuple(spec.split("=", 1)) for spec in sys.argv[2:]]
WORKLOAD = trees[0][1] + "/benchmarks"

PROBE = """
import json, sys
sys.path[:0] = [{root!r}, {workload!r}]
import alphalab, alphalab.common.persistent_map as pm, alphalab.oms.engine as oms
assert alphalab.__file__.startswith({root!r}), alphalab.__file__
native = [m.__name__ for m in (pm, oms) if not m.__file__.endswith(".py")]
import benchmark_spine_set as s
print(json.dumps({{"native": native, "figures": s.measure()}}))
"""


def measured(root: str) -> tuple[list[str], dict[str, float]]:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    done = subprocess.run(
        [sys.executable, "-W", "error", "-c", PROBE.format(root=root, workload=WORKLOAD)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise SystemExit(f"{root}: {done.stderr[-3000:]}")
    out = json.loads(done.stdout.strip().splitlines()[-1])
    return out["native"], out["figures"]


best: dict[str, dict[str, float]] = {label: {} for label, _ in trees}
native_of: dict[str, list[str]] = {}
for r in range(rounds):
    order = trees[r % len(trees):] + trees[: r % len(trees)]
    for label, root in order:
        native, figures = measured(root)
        native_of[label] = native
        for name, value in figures.items():
            best[label][name] = min(best[label].get(name, float("inf")), value)

print(f"CPython {sys.version.split()[0]} on {sys.platform}: fastest of {rounds} runs a tree, "
      "microseconds a record")
for label, root in trees:
    kind = "native: " + ", ".join(native_of[label]) if native_of[label] else "pure"
    print(f"  {label:16} {root}  ({kind})")
paths = list(best[trees[0][0]])
print("  " + "path".ljust(10) + "".join(label.rjust(16) for label, _ in trees))
for name in paths:
    print("  " + name.ljust(10) + "".join(f"{best[label][name]:16.1f}" for label, _ in trees))
for i, (first, _) in enumerate(trees):
    for other, _ in trees[i + 1 :]:
        # Speed-up of the first over the other: the other's time over the first's.
        ratios = ", ".join(f"{n} {best[other][n] / best[first][n]:.3f}x" for n in paths)
        print(f"  speed-up of {first} over {other}: {ratios}")
