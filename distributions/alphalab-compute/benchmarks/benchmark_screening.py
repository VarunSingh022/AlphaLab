"""The reference screening workload: NumPy against the core's reference (WS-09's 10x, GAP-32).

WS-09 asks the array backend for at least ten times the core's speed on the
reference screening workload, cross-checked. The workload, stated here as the
plan leaves it to implementation: a time-series momentum screen of 100
lookbacks -- 1 to 100 periods -- over 50 assets and 1,260 daily periods, five
years. Each candidate holds every asset long or short by the sign of its
trailing return over its lookback, at equal gross weight summing to one, and
pays a fee of 5 basis points of what it trades.

Each evaluator scores the whole space, its CPU time the fastest of three with
the collector paused; NumPy's scores are cross-checked against the
reference's to 1e-9 before its time counts. The ratio is judged in every cell:
both are measured on the same host, so the ratio is the host's to report.

``python benchmarks/benchmark_screening.py`` -- about a minute.
"""

from __future__ import annotations

import gc
import random
import sys
import time
from collections.abc import Callable

from alphalab_compute import NumPyScreening

from alphalab.research.screening import (
    REFERENCE_SCREENING,
    ScreeningCandidate,
    ScreeningPanel,
    cross_check_screening,
)

ASSETS = 50
PERIODS = 1260
LOOKBACKS = range(1, 101)
FEE = 0.0005
#: The least speed-up accepted.
REQUIRED = 10.0
SAMPLES = 3


def workload() -> tuple[ScreeningPanel, list[ScreeningCandidate]]:
    """The panel and the 100 candidates: momentum by the sign of a trailing return."""

    rng = random.Random(20261205)
    assets = tuple(f"S{index:02d}" for index in range(ASSETS))
    drift = [rng.uniform(-0.0003, 0.0006) for _ in assets]
    vol = [rng.uniform(0.008, 0.03) for _ in assets]
    returns = tuple(
        tuple(rng.gauss(drift[j], vol[j]) for j in range(ASSETS)) for _ in range(PERIODS)
    )
    # Each asset's wealth index, to read trailing returns from.
    index = [[1.0] * ASSETS]
    for row in returns:
        index.append([level * (1.0 + r) for level, r in zip(index[-1], row, strict=True)])
    candidates = []
    for lookback in LOOKBACKS:
        rows = []
        for t in range(PERIODS):
            # At the start of period t the trailing return over the lookback is known.
            then = index[max(t - lookback, 0)]
            now = index[t]
            signs = [
                1.0 if a > b else -1.0 if a < b else 0.0 for a, b in zip(now, then, strict=True)
            ]
            gross = sum(abs(sign) for sign in signs)
            rows.append(tuple(sign / gross if gross else 0.0 for sign in signs))
        candidates.append(ScreeningCandidate(f"lookback={lookback}", tuple(rows)))
    return ScreeningPanel(assets, returns, 252.0), candidates


def _fastest(work: Callable[[], object]) -> float:
    times = []
    for _ in range(SAMPLES):
        gc.collect()
        gc.disable()
        try:
            start = time.process_time()
            work()
            times.append(time.process_time() - start)
        finally:
            gc.enable()
    return min(times)


def main() -> int:
    panel, candidates = workload()
    evaluator = NumPyScreening()
    print(
        f"The reference screening workload: {len(candidates)} candidates, {ASSETS} assets, "
        f"{PERIODS} periods, a fee of {FEE}"
    )
    cross_check_screening(evaluator, panel, candidates, FEE, tolerance=1e-9)
    reference = _fastest(lambda: REFERENCE_SCREENING.evaluate(panel, candidates, FEE))
    numpy_time = _fastest(lambda: evaluator.evaluate(panel, candidates, FEE))
    ratio = reference / numpy_time
    verdict = "met" if ratio >= REQUIRED else "NOT MET"
    print(
        f"  cross-checked to 1e-9; reference {reference:.2f} CPU s, {evaluator.name} "
        f"{numpy_time:.3f} CPU s: {ratio:.0f}x against {REQUIRED:.0f}x, {verdict}"
    )
    return 0 if ratio >= REQUIRED else 1


if __name__ == "__main__":
    sys.exit(main())
