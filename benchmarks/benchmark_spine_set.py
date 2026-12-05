"""The spine set: what a record costs on each path WS-15's target is judged on (v4.3, M11).

WS-15 asks for twice the speed on the spine's benchmark set with identical
identities. This is the set: five per-record costs, each the fastest of several
untraced samples with the collector paused (``_stable_timing``):

* the pipeline, a fill on every quote (``benchmark_execution_pipeline``'s);
* a backtest with a fill on every record, and its replay
  (``benchmark_backtesting``'s);
* marks: a 400-asset book bought and held (``benchmark_universe_scaling``'s);
* the digest of that run, its ``result_id``.

``BASELINE`` holds each figure at M11's start, ``892470b``'s tree, by host and
Python: the reference machine (arm64, CPython 3.12.4, alone), and hosted Linux
under 3.12, 3.13 and 3.14, the authoritative cells, from their first run. The
run reports each figure's speed-up against them and fails on none: the target
is judged at M11's close, on hosted Linux. Every identity is held by the
suite's pins and ``benchmark_spine_scale``'s.
"""

from __future__ import annotations

import platform
import sys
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


if __name__ == "__main__":
    run_benchmark()
