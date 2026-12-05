"""The spine at scale: a 500-asset, ten-year daily backtest and its identity (v4.3, WS-15 item 14).

WS-15's end-to-end target is a 500-asset, ten-year daily backtest completed in
five minutes or less with an identical ``result_id``. The plan states that it
took about ten minutes (audit section M). That figure was extrapolated from 465
to 505 microseconds a record, which ``benchmark_universe_scaling``'s table
reported with ``tracemalloc`` on: tracing an allocation-heavy loop slows it
several times over. Measured untraced at M11's start on the reference machine
(arm64, CPython 3.12.4, alone), the run is:

* 1,260,000 records in 111.2 CPU seconds, 88 microseconds a record;
* its ``result_id`` in 88.1 seconds more;
* a peak resident set of 7,117 MB, the digest's included: 2,890 MB before it.

The workload is ``benchmark_universe_scaling``'s, at the target's size: every
asset bought on the first bar and held, so each bar is a mark through the
canonical path, ``BacktestEngine`` to the run's digest.

What this guards, in CI: a year of the same book, 126,000 records, runs with its
digest within ``YEAR_BUDGET`` CPU seconds, judged by the stabilized method, its
peak resident memory within ``MEMORY_BUDGET_MB``, and every run gives its pinned
``result_id``.
``python benchmarks/benchmark_spine_scale.py --budget`` runs the full ten years:
the run and its digest within ``TARGET_SECONDS`` and its memory within its
budget, its ``result_id`` pinned. It
takes minutes and gigabytes; run it alone.
"""

from __future__ import annotations

import gc
import sys
import time
from pathlib import Path

if sys.platform != "win32":
    # Windows keeps no resource usage; the benchmarks run on Linux and macOS.
    import resource

sys.path.insert(0, str(Path(__file__).resolve().parent))

import benchmark_universe_scaling as book
from _stable_timing import SAMPLES, fastest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.lifecycle import digest_run

ASSETS = 500
YEAR, DECADE = 252, 2520
#: WS-15's target for the ten years: the run and its digest, in CPU seconds.
TARGET_SECONDS = 300.0
#: The year's ceiling in CI: about 20 CPU seconds on the reference machine.
YEAR_BUDGET = 90.0
#: Peak resident memory in megabytes, judged where it is printed: after one run and
#: its digest. The year's peak was 986 MB at M11's start and is about 610 on hosted
#: Linux and 624 on the reference machine since TD-115; the ten years' was 7,117 and
#: is 5,083. Each budget fails a return to the start, with room for a host's own
#: allocator (WS-15 item 5).
MEMORY_BUDGET_MB = {YEAR: 800.0, DECADE: 6144.0}
#: Each run's identity, pinned: an optimisation that changes it fails here.
RESULT_IDS = {
    YEAR: "f7184bccfe88a85008d4586bc4512dc33feabeee90486dc06892abfe2de69ee0",
    DECADE: "fa0f807f8e89213eb0c106bfce44b392f9268f8c35eeae86a13fc0dbb899555d",
}


def _peak_mb() -> float:
    if sys.platform != "win32":
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
    raise RuntimeError(
        "Windows keeps no resource usage for a process; the benchmarks run on Linux and macOS."
    )


def run_benchmark(bars: int, ceiling: float) -> None:
    records = ASSETS * bars
    print(f"The spine at scale: {ASSETS} assets bought and held over {bars} daily bars")
    book.BARS = bars
    dataset = MarketDataset.of(f"SPINE-{ASSETS}x{bars}", book._bars(ASSETS))
    # The figures it reports: one run as a run pays it, the collector on.
    gc.collect()
    start = time.process_time()
    result = BacktestEngine.run(book._config(), dataset, book._strategy(), book._context)
    ran = time.process_time() - start
    start = time.process_time()
    result_id = digest_run(result).result_id
    digested = time.process_time() - start
    del result
    peak = _peak_mb()
    print(
        f"  {records:,} records: run {ran:.1f} CPU s ({ran / records * 1e6:.0f} us/record), "
        f"digest {digested:.1f} CPU s, peak resident {peak:,.0f} MB"
    )
    print(f"  result_id {result_id}")
    # The ceiling, judged by the stabilized method; every sample's identity held to its pin.
    ids = [result_id]

    def run_and_digest() -> None:
        sample = BacktestEngine.run(book._config(), dataset, book._strategy(), book._context)
        ids.append(digest_run(sample).result_id)

    (judged,) = fastest([run_and_digest])
    if set(ids) != {RESULT_IDS[bars]}:
        raise SystemExit(f"result_ids {sorted(set(ids))} are not the pinned {RESULT_IDS[bars]}")
    verdict = "ok" if judged <= ceiling else "OVER BUDGET"
    print(
        f"  judged (CPU time, collector paused, fastest of {SAMPLES}): run and digest "
        f"{judged:.1f} CPU s against {ceiling:.0f} s: {verdict}"
    )
    if judged > ceiling:
        raise SystemExit(f"{records:,} records took {judged:.1f} CPU s, over {ceiling:.0f} s")
    memory = MEMORY_BUDGET_MB[bars]
    verdict = "ok" if peak <= memory else "OVER BUDGET"
    print(f"  peak resident {peak:,.0f} MB against {memory:,.0f} MB: {verdict}")
    if peak > memory:
        raise SystemExit(f"{records:,} records peaked at {peak:,.0f} MB, over {memory:,.0f} MB")


if __name__ == "__main__":
    if "--budget" in sys.argv[1:]:
        run_benchmark(DECADE, TARGET_SECONDS)
    else:
        run_benchmark(YEAR, YEAR_BUDGET)
