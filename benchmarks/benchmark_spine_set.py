"""The spine set: what a record costs on each path WS-15's target is judged on (v4.3, M11).

M11 requires each of the four run paths -- the pipeline, a backtest, its replay
and marks -- at least 1.50 times as fast as M11's start, with identical
identities, in every authoritative hosted Linux cell: the owner's revision of
2026-12-06 (PC-09). WS-15's original objective, twice, was v4.4.0's (FUT-054)
until the owner retired it, not achieved, on 2026-12-22 (D-17); the revised
minimum there is 1.70 times (D-16), read from the same figures. The digest is
reported on its own and compensates for no run path. This is the set: five
per-record costs, each the fastest of several untraced samples with the
collector paused (``_stable_timing``):

* the pipeline, a fill on every quote (``benchmark_execution_pipeline``'s);
* a backtest with a fill on every record, and its replay
  (``benchmark_backtesting``'s);
* marks: a 400-asset book bought and held (``benchmark_universe_scaling``'s);
* the digest of that run, its ``result_id``.

``BASELINE`` holds each figure at M11's start, ``892470b``'s tree, by host and
Python: the reference machine (arm64, CPython 3.12.4, alone), and hosted Linux
under 3.12, 3.13 and 3.14, the authoritative cells, from their first run. The
run reports each figure's speed-up against them and fails on none. A hosted
runner is another machine from run to run, so those ratios are the two
machines' as much as the code's: in one run at ``fed07e5`` the same code read
1.81 times its baseline under CPython 3.12 and 0.86 times under 3.13. So the run
also checks M11's start out beside its own tree and times both, in turn, on the
one host (:func:`side_by_side`): the speed-up WS-15's target is judged by (TD-125).
Each path's two figures and their ratio are printed unrounded enough to judge
against ``REQUIRED`` -- a ratio printed to two places can round up to it -- and
the run reports, never fails, on the requirement: a shared runner is too noisy
to gate on, so the requirement is read from the authoritative cells (TD-136).
Every identity is held by the suite's pins and ``benchmark_spine_scale``'s.
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import benchmark_backtesting as backtesting
import benchmark_execution_pipeline as pipeline
import benchmark_universe_scaling as universe
from _stable_timing import SAMPLES, fastest

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.lifecycle import digest_run

QUOTES = 4000
RECORDS = 4000
HELD = 400
#: Microseconds a record at M11's start, by host and Python: the reference
#: machine's measured on 892470b, hosted Linux's in benchmarks run 46294561329 on
#: 70d3ca3, whose library is 892470b's.
BASELINE: dict[str, dict[str, float]] = {
    "reference-3.12": {
        "pipeline": 308.3,
        "backtest": 298.9,
        "replay": 305.6,
        "marks": 86.6,
        "digest": 82.1,
    },
    "hosted-3.12": {
        "pipeline": 815.2,
        "backtest": 837.6,
        "replay": 866.4,
        "marks": 250.1,
        "digest": 170.9,
    },
    "hosted-3.13": {
        "pipeline": 654.6,
        "backtest": 689.3,
        "replay": 710.2,
        "marks": 198.9,
        "digest": 144.6,
    },
    "hosted-3.14": {
        "pipeline": 544.7,
        "backtest": 563.8,
        "replay": 584.6,
        "marks": 152.4,
        "digest": 152.2,
    },
}


def _host() -> str:
    machine = (
        "reference" if sys.platform == "darwin" and platform.machine() == "arm64" else "hosted"
    )
    return f"{machine}-{sys.version_info.major}.{sys.version_info.minor}"


def measure() -> dict[str, float]:
    """Each path's microseconds a record: CPU, collector paused, fastest of the samples."""

    out: dict[str, float] = {}
    (cpu,) = fastest([lambda: pipeline._run(QUOTES)])
    out["pipeline"] = cpu / QUOTES * 1e6
    run_backtest, run_replay = backtesting._workloads(RECORDS)
    cpu_backtest, cpu_replay = fastest([run_backtest, run_replay])
    out["backtest"] = cpu_backtest / RECORDS * 1e6
    out["replay"] = cpu_replay / RECORDS * 1e6
    universe.BARS = 20
    book = MarketDataset.of(f"UNIVERSE-{HELD}", universe._bars(HELD))
    marks = HELD * universe.BARS

    def held() -> BacktestResult:
        return BacktestEngine.run(universe._config(), book, universe._strategy(), universe._context)

    run_held: Callable[[], object] = held
    (cpu,) = fastest([run_held])
    out["marks"] = cpu / marks * 1e6
    result = held()
    (cpu,) = fastest([lambda: digest_run(result)])
    out["digest"] = cpu / marks * 1e6
    return out


#: M11's start, the tree WS-15's speed-up is measured against (TD-109): its library
#: is the one ``BASELINE`` was measured on.
START_COMMIT = "892470bb661c9aa10366d4e10085a46aedca967c"
#: Rounds of the side-by-side measurement, each timing both trees once, alternating.
ROUNDS = 3
#: M11's requirement on each run path, side by side with M11's start (PC-09).
REQUIRED = 1.50
#: The paths the requirement holds; the digest is reported on its own.
RUN_PATHS = ("pipeline", "backtest", "replay", "marks")


def _measured_in(root: Path) -> dict[str, float]:
    """``measure()`` in a fresh interpreter whose ``alphalab`` is the tree at ``root``.

    The workload code is this checkout's either way -- only the library differs --
    so the two trees are timed on the same work.
    """

    here = Path(__file__).resolve().parent
    code = "\n".join(
        [
            "import json, sys",
            f"sys.path[:0] = [{str(root)!r}, {str(here)!r}]",
            "import alphalab",
            f"assert alphalab.__file__.startswith({str(root)!r}), alphalab.__file__",
            "import benchmark_spine_set as spine",
            "print(json.dumps(spine.measure()))",
        ]
    )
    done = subprocess.run(
        [sys.executable, "-W", "error", "-c", code], check=True, capture_output=True, text=True
    )
    figures: dict[str, float] = json.loads(done.stdout.strip().splitlines()[-1])
    return figures


def _start_tree(scratch: Path) -> Path | None:
    """M11's start checked out in ``scratch``, or ``None`` when git cannot reach it."""

    repo = Path(__file__).resolve().parents[1]
    git = ["git", "-C", str(repo)]
    try:
        present = subprocess.run(
            [*git, "cat-file", "-e", f"{START_COMMIT}^{{commit}}"], capture_output=True
        )
        if present.returncode != 0:
            subprocess.run(
                [*git, "fetch", "--quiet", "--depth=1", "origin", START_COMMIT],
                check=True,
                capture_output=True,
            )
        tree = scratch / "m11-start"
        subprocess.run(
            [*git, "worktree", "add", "--detach", str(tree), START_COMMIT],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return tree


def side_by_side() -> dict[str, tuple[float, float]] | None:
    """Each path's microseconds a record at M11's start and now, both trees timed here.

    A figure measured on another day is another machine's on a hosted runner: in
    one run at fed07e5 the same code read 1.81 times M11's start under CPython
    3.12 and 0.86 times under 3.13. So the start is checked out beside this tree
    and the two are timed in turn, ``ROUNDS`` times each, each path's fastest
    kept: ``(start, now)``, whose ratio is the speed-up. ``None`` when the start
    cannot be checked out.
    """

    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="alphalab-spine-") as scratch:
        start = _start_tree(Path(scratch))
        if start is None:
            return None
        try:
            best_now: dict[str, float] = {}
            best_start: dict[str, float] = {}
            for _ in range(ROUNDS):
                for best, root in ((best_now, repo), (best_start, start)):
                    for name, value in _measured_in(root).items():
                        best[name] = min(best.get(name, value), value)
        finally:
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "remove", "--force", str(start)],
                capture_output=True,
            )
    return {name: (best_start[name], best_now[name]) for name in best_now}


def run_benchmark() -> None:
    host = _host()
    print(f"The spine set, microseconds a record (CPU, collector paused, fastest of {SAMPLES})")
    measured = measure()
    baseline = BASELINE.get(host)
    for name, value in measured.items():
        if baseline is None:
            print(f"  {name:10} {value:8.1f}")
            continue
        print(
            f"  {name:10} {value:8.1f}  (M11's start {baseline[name]:.1f}: "
            f"{baseline[name] / value:.2f}x)"
        )
    if baseline is None:
        print(f"  no baseline is recorded for {host}: its figures are reported alone")
    print(
        f"Side by side with M11's start ({START_COMMIT[:7]}) on this host: each tree timed "
        f"{ROUNDS} times in turn, each path's fastest"
    )
    pairs = side_by_side()
    if pairs is None:
        print("  M11's start could not be checked out here: no side-by-side figure")
        return
    print(f"  {'path':10} {'start':>8} {'now':>8} {'speed-up':>9}")
    for name, (then, now) in pairs.items():
        ratio = then / now
        if name in RUN_PATHS:
            verdict = "met" if ratio >= REQUIRED else "short"
            note = f"at least {REQUIRED:.2f}x: {verdict}"
        else:
            note = "reported on its own"
        print(f"  {name:10} {then:8.1f} {now:8.1f} {ratio:8.3f}x  {note}")
    print(
        f"M11 requires each run path at least {REQUIRED:.2f}x in every authoritative "
        "hosted Linux cell (PC-09); reported here, not gated"
    )


if __name__ == "__main__":
    run_benchmark()
