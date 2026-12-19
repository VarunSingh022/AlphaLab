"""WS-12's budget through the backend: minimum CVaR, 1,000 assets, 2,520 scenarios (ADR-0063).

The budget is a construction at 1,000 assets with CVaR over 2,520 scenarios
within 60 seconds, in pure Python or through the compute backend's
cross-check. The core's own linear program took 10,265 seconds at that size at
M9's close (ADR-0063, known limitations). This builds the very problem the
core's ``benchmarks/benchmark_construction_cvar.py --budget`` builds -- the
same seed, scenarios, covariance, constraints and settings -- and constructs it
through :class:`~alphalab_compute.SciPyBackend`: HiGHS proposes, the core
certifies. The figure judged is the whole construction's CPU time: the core's
checks of the problem, the lifting, the backend's solve and the certificate.

The answer is certified and mints no identity (ADR-0057). Agreement with the
core's own method is held in the suite at the sizes the core can solve.

The budget is judged on the reference machine (arm64, CPython 3.12, run alone),
as ADR-0063's measurements were: ``python benchmarks/benchmark_cvar_budget.py``
fails over it. CI's shared runners run it with ``--report``, which prints the
figure against the budget and fails only on an answer the core did not
certify: their timings are not the budget's.
"""

from __future__ import annotations

import random
import sys
import time

from alphalab_compute import SciPyBackend

from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ConstructionStatus,
    ExposureRange,
    MinimumCVaR,
    ScenarioSet,
    SolverSettings,
    WeightBounds,
    construct,
)

#: The budget's size, and its ceiling in seconds.
ASSETS = 1000
BUDGET_SECONDS = 60.0


def problem(count: int) -> ConstructionProblem:
    """The core benchmark's problem: minimum CVaR at 0.95, fully invested, capped at 5%."""

    scenarios = round(2.52 * count)
    rng = random.Random(20261122 + count)
    assets = tuple(f"S{index:04d}" for index in range(count))
    vol = [0.01 + 0.02 * rng.random() for _ in assets]
    beta = [0.5 + rng.random() for _ in assets]
    rows = []
    for _ in range(scenarios):
        market = 0.02 * (rng.random() - 0.5)
        rows.append(
            tuple(
                0.0002 + beta[i] * market + vol[i] * 2.0 * (rng.random() - 0.5)
                for i in range(count)
            )
        )
    scenario_set = ScenarioSet(assets, tuple(rows), "USD", "1D", "benchmark scenarios")
    covariance = CovarianceMatrix.from_rows(
        assets,
        [[(vol[i] * vol[i] if i == j else 0.0) for j in range(count)] for i in range(count)],
        currency="USD",
        period="1D",
        source="benchmark",
        observations=scenarios,
    )
    cap = max(0.05, 2.0 / count)
    constraints = ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, cap))
    return ConstructionProblem(
        covariance, MinimumCVaR(scenario_set, 0.95), constraints, SolverSettings(1e-9, 1e-9, 500)
    )


def main(arguments: list[str]) -> int:
    report = "--report" in arguments
    stated = problem(ASSETS)
    backend = SciPyBackend()
    print(f"WS-12's budget: {ASSETS} assets, {round(2.52 * ASSETS)} scenarios, via {backend.name}")
    cpu, wall = time.process_time(), time.perf_counter()
    result = construct(stated, backend=backend)
    cpu, wall = time.process_time() - cpu, time.perf_counter() - wall
    if result.status is not ConstructionStatus.OPTIMAL or result.weights is None:
        print(f"  {result.status.name}: {result.diagnostics.detail}")
        return 1
    held = sum(1 for weight in result.weights.values() if weight > 1e-9)
    diagnostics = result.diagnostics
    print(
        f"  {result.status.name}, certified: max violation {diagnostics.max_violation:.3g}, "
        f"gap {diagnostics.stationarity:.3g}, CVaR {diagnostics.objective_value:.10g}, "
        f"{held} names held"
    )
    verdict = "within" if cpu <= BUDGET_SECONDS else "OVER"
    print(
        f"  {cpu:.1f} CPU s ({wall:.1f} s wall) against {BUDGET_SECONDS:.0f} s: {verdict} the "
        f"budget{' (reported, not judged, on this host)' if report else ''}"
    )
    return 0 if report or cpu <= BUDGET_SECONDS else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
