"""SciPyBackend proposes, the core certifies, and its answers mint no identity (ADR-0057).

Each answer here is held to the core's own: on generated linear programs, and
on minimum-CVaR and maximum-return constructions small enough for the core's
method to solve, the backend's certified optimum agrees with the core's within
a stated tolerance. A program the backend finds infeasible gets no answer
through it, and the core's own method proves the infeasibility.
"""

from __future__ import annotations

import random

import pytest
from alphalab_compute import SciPyBackend, __version__

from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.portfolio_optimizer import (
    BackendConstructionResult,
    ConstraintSet,
    ConstructionProblem,
    ConstructionStatus,
    ExpectedReturns,
    ExposureRange,
    MaximumReturn,
    MinimumCVaR,
    OptimizationError,
    ScenarioSet,
    SolverSettings,
    WeightBounds,
    construct,
    construct_cross_checked,
)
from alphalab.portfolio_optimizer.linear import (
    LinearCertificate,
    LinearProgram,
    solve_linear_program,
)
from alphalab.portfolio_optimizer.quadratic import LinearConstraint, SolveStatus

TOLERANCE = 1e-9


def _random_program(seed: int, width: int, height: int) -> LinearProgram:
    """A feasible program: rows a random point meets, some as equalities, every bound finite."""

    rng = random.Random(seed)
    lower = tuple(-rng.uniform(0.0, 2.0) for _ in range(width))
    upper = tuple(rng.uniform(0.5, 3.0) for _ in range(width))
    inside = [rng.uniform(low, high) for low, high in zip(lower, upper, strict=True)]
    rows = []
    for index in range(height):
        chosen = sorted(rng.sample(range(width), rng.randint(1, width)))
        terms = tuple((k, rng.choice((-1.0, 1.0)) * rng.uniform(0.1, 2.0)) for k in chosen)
        value = sum(a * inside[k] for k, a in terms)
        equality = index % 4 == 0
        bound = value if equality else value - rng.uniform(0.0, 1.0)
        rows.append(LinearConstraint(f"row {index}", terms, bound, equality))
    costs = tuple(rng.uniform(-1.0, 1.0) for _ in range(width))
    return LinearProgram(costs, tuple(rows), lower, upper)


def _solve(program: LinearProgram, backend: SciPyBackend | None = None):  # type: ignore[no-untyped-def]
    return solve_linear_program(
        program,
        feasibility_tolerance=TOLERANCE,
        convergence_tolerance=TOLERANCE,
        max_iterations=500,
        backend=backend,
    )


def test_the_name_says_whose_arithmetic_an_answer_is() -> None:
    name = SciPyBackend().name

    assert name.startswith(f"alphalab-compute {__version__} (SciPy ")
    assert "HiGHS" in name and "NumPy" in name


@pytest.mark.parametrize("seed", range(20))
def test_a_generated_program_s_optimum_is_certified_and_agrees_with_the_core(seed: int) -> None:
    program = _random_program(seed, width=4 + seed % 7, height=2 + seed % 5)
    core = _solve(program)

    through = _solve(program, SciPyBackend())

    assert core.status is SolveStatus.OPTIMAL
    assert through.status is SolveStatus.OPTIMAL, through.detail
    assert through.certificate is LinearCertificate.BACKEND
    assert through.max_violation <= TOLERANCE
    assert through.gap <= TOLERANCE
    assert through.objective == pytest.approx(core.objective, abs=1e-8)
    assert "alphalab-compute" in through.detail


def test_a_binding_at_least_row_carries_a_non_negative_multiplier() -> None:
    # minimize x + y subject to x + 2y >= 2 and x - y = 0, over [0, 5]^2: x = y = 2/3.
    program = LinearProgram(
        (1.0, 1.0),
        (
            LinearConstraint("floor", ((0, 1.0), (1, 2.0)), 2.0, False),
            LinearConstraint("tie", ((0, 1.0), (1, -1.0)), 0.0, True),
        ),
        (0.0, 0.0),
        (5.0, 5.0),
    )

    through = _solve(program, SciPyBackend())

    assert through.status is SolveStatus.OPTIMAL, through.detail
    assert through.x == pytest.approx((2.0 / 3.0, 2.0 / 3.0), abs=1e-12)
    floor, tie = through.multipliers
    assert floor == pytest.approx(2.0 / 3.0, abs=1e-12)
    assert tie == pytest.approx(1.0 / 3.0, abs=1e-12)


def test_an_infeasible_program_gets_no_answer_through_the_backend() -> None:
    program = LinearProgram(
        (1.0,),
        (
            LinearConstraint("at least two", ((0, 1.0),), 2.0, False),
            LinearConstraint("at most one", ((0, -1.0),), -1.0, False),
        ),
        (0.0,),
        (5.0,),
    )

    through = _solve(program, SciPyBackend())
    core = _solve(program)

    assert through.status is SolveStatus.NUMERICAL_FAILURE
    assert "proposed no optimum" in through.detail
    assert core.status is SolveStatus.INFEASIBLE
    assert core.certificate is LinearCertificate.FARKAS


def _cvar(count: int, seed: int) -> ConstructionProblem:
    scenarios = round(2.52 * count)
    rng = random.Random(seed)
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
    covariance = CovarianceMatrix.from_rows(
        assets,
        [[(vol[i] * vol[i] if i == j else 0.0) for j in range(count)] for i in range(count)],
        currency="USD",
        period="1D",
        source="alphalab-compute's suite",
        observations=scenarios,
    )
    return ConstructionProblem(
        covariance,
        MinimumCVaR(ScenarioSet(assets, tuple(rows), "USD", "1D", "suite scenarios"), 0.95),
        ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, max(0.05, 2.0 / count))),
        SolverSettings(1e-9, 1e-9, 500),
    )


@pytest.mark.parametrize(("count", "seed"), [(10, 1), (20, 2), (40, 3)])
def test_a_minimum_cvar_construction_agrees_with_the_core(count: int, seed: int) -> None:
    problem = _cvar(count, seed)

    through = construct(problem, backend=SciPyBackend())
    checked = construct_cross_checked(problem, backend=SciPyBackend(), tolerance=1e-7)

    assert isinstance(through, BackendConstructionResult)
    assert through.status is ConstructionStatus.OPTIMAL, through.diagnostics.detail
    assert through.backend.startswith("alphalab-compute")
    with pytest.raises(OptimizationError, match="mints no identity"):
        _ = through.result_id
    assert not isinstance(checked, BackendConstructionResult)
    assert checked.result_id == construct(problem).result_id


def test_a_maximum_return_construction_agrees_with_the_core() -> None:
    problem = _cvar(15, 9)
    assets = problem.universe
    rng = random.Random(15)
    expected = ExpectedReturns(
        {asset: rng.uniform(-0.001, 0.002) for asset in assets}, "USD", "1D", "suite"
    )
    maximum = ConstructionProblem(
        problem.covariance,
        MaximumReturn(expected),
        ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, 0.2)),
        SolverSettings(1e-9, 1e-9, 500),
    )

    checked = construct_cross_checked(maximum, backend=SciPyBackend(), tolerance=1e-7)

    assert checked.status is ConstructionStatus.OPTIMAL
