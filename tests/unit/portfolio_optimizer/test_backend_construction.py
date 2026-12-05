"""A construction through an array backend: proposed by it, certified by the core (v4.3, ADR-0057).

The core's suite installs no array library, so the backends here are written
in Python: one proposes the core's own answer, the others propose a moved
point, nothing, or something malformed. ``alphalab-compute``'s suite holds its
NumPy and SciPy backend to the same rules.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.common.backend import LinearProposal
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.portfolio_optimizer import (
    BackendConstructionResult,
    BackendDisagreementError,
    ConstraintSet,
    ConstructionInputError,
    ConstructionProblem,
    ConstructionStatus,
    ExposureRange,
    MinimumCVaR,
    MinimumVariance,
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


def _cvar(count: int, seed: int) -> ConstructionProblem:
    """Minimum CVaR at 0.95 over ``round(2.52 * count)`` scenarios, fully invested, capped."""

    scenarios = round(2.52 * count)
    rng = random.Random(seed)
    assets = tuple(f"S{index:03d}" for index in range(count))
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
        source="test",
        observations=scenarios,
    )
    return ConstructionProblem(
        covariance,
        MinimumCVaR(ScenarioSet(assets, tuple(rows), "USD", "1D", "test scenarios"), 0.95),
        ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, max(0.05, 2.0 / count))),
        SolverSettings(1e-9, 1e-9, 500),
    )


def _program(
    costs: Sequence[float],
    rows: Sequence[Sequence[tuple[int, float]]],
    bounds: Sequence[float],
    equalities: Sequence[bool],
    lower: Sequence[float],
    upper: Sequence[float],
) -> LinearProgram:
    return LinearProgram(
        tuple(costs),
        tuple(
            LinearConstraint(f"row {index}", tuple(row), bound, equality)
            for index, (row, bound, equality) in enumerate(
                zip(rows, bounds, equalities, strict=True)
            )
        ),
        tuple(lower),
        tuple(upper),
    )


@dataclass
class _Core:
    """Proposes the core's own optimum: a backend that agrees with the core exactly."""

    calls: int = 0

    @property
    def name(self) -> str:
        return "the core, as a backend"

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        self.calls += 1
        solution = solve_linear_program(
            _program(costs, rows, bounds, equalities, lower, upper),
            feasibility_tolerance=1e-9,
            convergence_tolerance=1e-9,
            max_iterations=500,
        )
        if solution.x is None:
            return None
        return LinearProposal(solution.x, solution.multipliers)


@dataclass
class _Moved(_Core):
    """Proposes the core's optimum with one variable moved: no longer optimal, or feasible."""

    by: float = 0.01

    @property
    def name(self) -> str:
        return "a backend that moves a variable"

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        proposal = super().linear_program(costs, rows, bounds, equalities, lower, upper)
        assert proposal is not None
        x = list(proposal.x)
        x[0] += self.by
        return LinearProposal(tuple(x), proposal.multipliers)


class _Nothing:
    @property
    def name(self) -> str:
        return "a backend with no answer"

    def linear_program(self, *arguments: object) -> LinearProposal | None:
        return None


class _Short(_Core):
    @property
    def name(self) -> str:
        return "a backend that drops a multiplier"

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        proposal = super().linear_program(costs, rows, bounds, equalities, lower, upper)
        assert proposal is not None
        return LinearProposal(proposal.x, proposal.multipliers[:-1])


# --------------------------------------------------------------------------- #
# The linear program
# --------------------------------------------------------------------------- #


def _small_program() -> LinearProgram:
    # minimize -x0 - 2 x1 over x0 + x1 <= 4 (as -x0 - x1 >= -4), x0 - x1 >= -1, a fixed
    # third variable in a row of its own, and the box.
    return LinearProgram(
        (-1.0, -2.0, 0.5),
        (
            LinearConstraint("capacity", ((0, -1.0), (1, -1.0)), -4.0, False),
            LinearConstraint("tilt", ((0, 1.0), (1, -1.0)), -1.0, False),
            LinearConstraint("pinned", ((1, 1.0), (2, 1.0)), 3.0, True),
        ),
        (0.0, 0.0, 0.5),
        (3.0, 3.0, 0.5),
    )


def test_a_backend_s_answer_is_certified_as_the_core_s_own_is() -> None:
    program = _small_program()
    core = solve_linear_program(
        program, feasibility_tolerance=1e-9, convergence_tolerance=1e-9, max_iterations=100
    )
    backend = _Core()

    through = solve_linear_program(
        program,
        feasibility_tolerance=1e-9,
        convergence_tolerance=1e-9,
        max_iterations=100,
        backend=backend,
    )

    assert backend.calls == 1
    assert through.status is SolveStatus.OPTIMAL
    assert through.certificate is LinearCertificate.BACKEND
    assert through.iterations == 0
    assert through.x == core.x
    assert through.objective == pytest.approx(core.objective, abs=1e-12)
    assert "the core, as a backend" in through.detail


def test_a_point_the_certificate_does_not_verify_is_not_an_answer() -> None:
    through = solve_linear_program(
        _small_program(),
        feasibility_tolerance=1e-9,
        convergence_tolerance=1e-9,
        max_iterations=100,
        backend=_Moved(),
    )

    assert through.status is SolveStatus.NUMERICAL_FAILURE
    assert through.x is None and through.certificate is None
    assert "does not verify" in through.detail
    assert "a backend that moves a variable" in through.detail


def test_a_backend_with_no_answer_proves_nothing() -> None:
    through = solve_linear_program(
        _small_program(),
        feasibility_tolerance=1e-9,
        convergence_tolerance=1e-9,
        max_iterations=100,
        backend=_Nothing(),
    )

    assert through.status is SolveStatus.NUMERICAL_FAILURE
    assert "proposed no optimum" in through.detail
    assert "proves nothing" in through.detail


def test_a_malformed_proposal_is_refused_as_the_backend_s_defect() -> None:
    with pytest.raises(OptimizationError, match="multipliers for a program of"):
        solve_linear_program(
            _small_program(),
            feasibility_tolerance=1e-9,
            convergence_tolerance=1e-9,
            max_iterations=100,
            backend=_Short(),
        )


@pytest.mark.parametrize(
    ("x", "multipliers"),
    [((float("nan"),), ()), ((1.0,), (float("inf"),)), ((True,), ()), (("1.0",), ())],
)
def test_a_proposal_holds_finite_real_numbers(
    x: tuple[object, ...], multipliers: tuple[object, ...]
) -> None:
    with pytest.raises(AlphaLabValidationError):
        LinearProposal(x, multipliers)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Construction
# --------------------------------------------------------------------------- #


def test_a_backend_s_construction_is_certified_and_mints_no_identity() -> None:
    problem = _cvar(12, 7)
    core = construct(problem)

    through = construct(problem, backend=_Core())

    assert isinstance(through, BackendConstructionResult)
    assert through.backend == "the core, as a backend"
    assert through.status is ConstructionStatus.OPTIMAL
    assert through.problem_id == core.problem_id
    assert through.weights == core.weights
    assert "the core, as a backend" in through.diagnostics.detail
    with pytest.raises(OptimizationError, match="mints no identity"):
        _ = through.result_id
    assert core.result_id  # the core's answer keeps its identity


def test_a_backend_that_fails_the_certificate_gives_no_weights() -> None:
    through = construct(_cvar(12, 7), backend=_Moved(by=0.2))

    assert isinstance(through, BackendConstructionResult)
    assert through.status is ConstructionStatus.NUMERICAL_FAILURE
    assert through.weights is None


def test_only_the_linear_method_takes_a_backend() -> None:
    problem = _cvar(8, 3)
    quadratic = ConstructionProblem(
        problem.covariance,
        MinimumVariance(),
        ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, 0.5)),
        SolverSettings(1e-9, 1e-9, 500),
    )

    with pytest.raises(ConstructionInputError, match="linear method's program only"):
        construct(quadratic, backend=_Core())


def test_a_cross_check_returns_the_core_s_answer_when_the_backend_agrees() -> None:
    problem = _cvar(12, 11)

    checked = construct_cross_checked(problem, backend=_Core(), tolerance=1e-9)

    assert not isinstance(checked, BackendConstructionResult)
    assert checked.result_id == construct(problem).result_id


def test_a_cross_check_refuses_a_backend_that_disagrees() -> None:
    with pytest.raises(BackendDisagreementError, match="ended NUMERICAL_FAILURE"):
        construct_cross_checked(_cvar(12, 11), backend=_Moved(by=0.2), tolerance=1e-6)


@dataclass
class _Elsewhere(_Core):
    """A certified answer, but another one: the weights within tolerance of optimal, moved."""

    @property
    def name(self) -> str:
        return "a backend at another point"

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        proposal = super().linear_program(costs, rows, bounds, equalities, lower, upper)
        assert proposal is not None
        return LinearProposal(
            tuple(value * (1.0 + 1e-13) for value in proposal.x), proposal.multipliers
        )


def test_a_cross_check_compares_weights_at_the_tolerance_stated() -> None:
    problem = _cvar(12, 11)

    assert construct_cross_checked(problem, backend=_Elsewhere(), tolerance=1e-6).succeeded
    with pytest.raises(BackendDisagreementError, match="weights differ"):
        construct_cross_checked(problem, backend=_Elsewhere(), tolerance=1e-16)


@pytest.mark.parametrize("tolerance", [0.0, -1.0, float("nan"), float("inf"), True])
def test_a_cross_check_states_a_positive_tolerance(tolerance: float) -> None:
    with pytest.raises(ConstructionInputError, match="positive finite"):
        construct_cross_checked(_cvar(6, 1), backend=_Core(), tolerance=tolerance)
