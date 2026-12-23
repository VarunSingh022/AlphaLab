"""Quadratic programs under volatility limits, against bounds worked out in exact arithmetic.

Every answer is held to weak duality. For any multipliers ``y >= 0``, the least of
``q(x) + 1/2 sum_S y_S (x_S' C_S x_S - s_S^2)`` over the linear constraints alone is at most
the limited program's optimum, and it is a plain quadratic program: the exhaustive exact
enumerator in :mod:`tests.unit.portfolio_optimizer.qp_reference`, which shares no code with
the solver, gives it in fractions. An answer that meets it is the optimum.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from fractions import Fraction

import pytest

from alphalab.portfolio_optimizer.exceptions import OptimizationError
from alphalab.portfolio_optimizer.quadratic import (
    AbsoluteSumLimit,
    LinearConstraint,
    QuadraticProgram,
    QuadraticSolution,
    SolveStatus,
    solve_quadratic_program,
)
from alphalab.portfolio_optimizer.volatility_limits import (
    SETTLED_WITH_ROOM,
    VolatilityLimit,
    solve_volatility_limited_program,
)
from tests.unit.portfolio_optimizer.qp_reference import Row, exact_optimum

type Matrix = tuple[tuple[float, ...], ...]

ROWS: Matrix = ((0.04, 0.01, 0.0), (0.01, 0.09, 0.02), (0.0, 0.02, 0.16))
NET = LinearConstraint("net", ((0, 1.0), (1, 1.0), (2, 1.0)), 1.0, True)


def solve(
    program: QuadraticProgram,
    *limits: VolatilityLimit,
    steps: int = 2000,
    tolerances: tuple[float, float] = (1e-10, 1e-10),
) -> QuadraticSolution:
    feasibility, convergence = tolerances
    return solve_volatility_limited_program(
        program,
        limits,
        feasibility_tolerance=feasibility,
        convergence_tolerance=convergence,
        max_iterations=steps,
    )


def limit(label: str, indices: tuple[int, ...], maximum: float, rows: Matrix) -> VolatilityLimit:
    within = tuple(tuple(rows[i][j] for j in indices) for i in indices)
    return VolatilityLimit(label, indices, within, maximum)


def program(rows: Matrix, linear: Sequence[float], *rest: LinearConstraint) -> QuadraticProgram:
    return QuadraticProgram(rows, tuple(linear), rest)


def least_possible(
    asked: QuadraticProgram, limits: Sequence[VolatilityLimit], answer: QuadraticSolution
) -> float:
    """A value no point within the constraints and the limits goes below, in fractions."""

    assert answer.x is not None
    size = len(asked.linear)
    curvature = [[Fraction(value) for value in row] for row in asked.hessian]
    allowed = Fraction(0)
    for held in limits:
        price = answer.multipliers.get(held.label, 0.0)
        if price <= 0.0:
            continue
        weight = Fraction(price / held.volatility(answer.x))
        allowed += weight * Fraction(held.maximum) ** 2 / 2
        for i, row in enumerate(held.indices):
            for j, column in enumerate(held.indices):
                curvature[row][column] += weight * Fraction(held.rows[i][j])
    rows: list[Row] = [
        ([dict(item.terms).get(index, 0.0) for index in range(size)], item.bound, item.equality)
        for item in asked.constraints
    ]
    # The enumerator reads fractions as readily as floats: every step of it is exact.
    point = exact_optimum(curvature, asked.linear, rows)  # type: ignore[arg-type]
    assert point is not None
    z = [Fraction(value) for value in point]
    quadratic = sum(
        (z[i] * curvature[i][j] * z[j] for i in range(size) for j in range(size)), Fraction(0)
    )
    linear = sum((Fraction(a) * v for a, v in zip(asked.linear, z, strict=True)), Fraction(0))
    return float(quadratic / 2 + linear - allowed)


def imbalance(
    asked: QuadraticProgram, limits: Sequence[VolatilityLimit], answer: QuadraticSolution
) -> float:
    """What the multipliers as stated leave of the gradient at the answer, at its largest."""

    assert answer.x is not None
    x = answer.x
    left = [
        math.fsum((*(c * v for c, v in zip(row, x, strict=True)), a))
        for row, a in zip(asked.hessian, asked.linear, strict=True)
    ]
    for item in asked.constraints:
        for index, coefficient in item.terms:
            left[index] -= answer.multipliers.get(item.label, 0.0) * coefficient
    for held in limits:
        price = answer.multipliers.get(held.label, 0.0)
        for index, slope in zip(held.indices, held.gradient(x), strict=True):
            left[index] += price * slope
    return max(abs(value) for value in left)


def random_covariance(rng: random.Random, size: int) -> Matrix:
    loads = [[rng.gauss(0.0, 0.15) for _ in range(2)] for _ in range(size)]
    own = [rng.uniform(0.05, 0.3) ** 2 for _ in range(size)]
    return tuple(
        tuple(
            math.fsum(a * b for a, b in zip(loads[i], loads[j], strict=True))
            + (own[i] if i == j else 0.0)
            for j in range(size)
        )
        for i in range(size)
    )


def random_case(seed: int) -> tuple[QuadraticProgram, list[VolatilityLimit]]:
    """Two to four assets fully invested, long or not, and a limit on each of two sleeves."""

    rng = random.Random(seed)
    size = rng.randint(2, 4)
    rows = random_covariance(rng, size)
    everyone = tuple((index, 1.0) for index in range(size))
    rest = [LinearConstraint("net", everyone, 1.0, True)]
    if rng.random() < 0.5:
        rest += [LinearConstraint(f"long[{i}]", ((i, 1.0),), 0.0, False) for i in range(size)]
    linear = [-rng.gauss(0.05, 0.05) for _ in range(size)] if rng.random() < 0.6 else [0.0] * size
    asked = program(rows, linear, *rest)
    free = solve(asked)
    assert free.x is not None
    split = rng.randint(1, size - 1)
    limits = []
    for name, indices in (("first", range(split)), ("second", range(split, size))):
        sleeve = limit(name, tuple(indices), 1.0, rows)
        reached = sleeve.volatility(free.x)
        if reached > 1e-3:
            limits.append(limit(name, sleeve.indices, reached * rng.uniform(0.75, 1.1), rows))
    return asked, limits


@pytest.mark.parametrize("seeds", [range(60 * part, 60 * part + 60) for part in range(4)])
def test_no_point_within_the_limits_does_better(seeds: range) -> None:
    held = 0
    for seed in seeds:
        asked, limits = random_case(seed)
        answer = solve(asked, *limits)
        if answer.status is SolveStatus.INFEASIBLE:
            continue
        assert answer.status is SolveStatus.OPTIMAL, answer.detail
        assert answer.x is not None and answer.objective is not None
        assert all(item.volatility(answer.x) <= item.maximum + 1e-10 for item in limits)
        assert answer.objective - least_possible(asked, limits, answer) <= 1e-9
        held += any(item.label in answer.active for item in limits)
    assert held >= 15  # the cases that matter: some limit decides the answer


@pytest.mark.parametrize(
    "tolerances",
    [(1e-3, 1e-3), (1e-4, 1e-4), (1e-4, 1e-10)],
    ids=["1e-3", "1e-4", "1e-4 and 1e-10"],
)
def test_loose_tolerances_settle_and_each_is_kept(tolerances: tuple[float, float]) -> None:
    """A tangent missed by less than the tolerance still decides, or the search would stay put."""

    feasibility, convergence = tolerances
    solved = 0
    for seed in range(240):
        asked, limits = random_case(seed)
        answer = solve(asked, *limits, tolerances=tolerances)
        if answer.status is SolveStatus.INFEASIBLE:
            continue
        assert answer.status is SolveStatus.OPTIMAL, (seed, answer.detail)
        assert answer.x is not None
        assert all(item.volatility(answer.x) <= item.maximum + feasibility for item in limits)
        # However loosely the limits are held, the multipliers stated balance the program.
        assert imbalance(asked, limits, answer) <= convergence, seed
        solved += 1
    assert solved >= 130


def test_a_whole_portfolio_limit_is_the_frontier_at_that_volatility() -> None:
    """One limit on everything held: the mean-variance answer at the aversion that meets it."""

    linear = (-0.01, -0.06, -0.05)
    everything = limit("volatility", (0, 1, 2), 0.18, ROWS)
    answer = solve(program(ROWS, linear, NET), everything)

    assert answer.x is not None
    assert everything.volatility(answer.x) == pytest.approx(0.18, abs=1e-12)
    # Its price raises the curvature by price / volatility: the exact optimum there is the same.
    raised = 1.0 + answer.multipliers["volatility"] / 0.18
    scaled = [[raised * value for value in row] for row in ROWS]
    exact = exact_optimum(scaled, linear, [([1.0, 1.0, 1.0], 1.0, True)])
    assert answer.x == pytest.approx(exact, abs=1e-10)
    assert answer.active == ("net", "volatility")
    assert SETTLED_WITH_ROOM not in answer.detail


def test_two_sleeves_alike_are_limited_alike() -> None:
    """Their tangents have the same coefficients, and stay two constraints."""

    alike: Matrix = (
        (0.04, 0.01, 0.0, 0.0),
        (0.01, 0.09, 0.0, 0.0),
        (0.0, 0.0, 0.04, 0.01),
        (0.0, 0.0, 0.01, 0.09),
    )
    everyone = LinearConstraint("net", tuple((index, 1.0) for index in range(4)), 1.0, True)
    sleeves = [limit("first", (0, 1), 0.095, alike), limit("second", (2, 3), 0.095, alike)]
    answer = solve(program(alike, (-0.02, -0.06, -0.02, -0.06), everyone), *sleeves)

    assert answer.x is not None, answer.detail
    assert answer.x[:2] == pytest.approx(answer.x[2:], abs=1e-9)
    assert [item.volatility(answer.x) for item in sleeves] == pytest.approx([0.095] * 2, abs=1e-10)
    assert {"first", "second"} <= set(answer.active)
    assert answer.multipliers["first"] == pytest.approx(answer.multipliers["second"], rel=1e-6)


def test_a_limit_that_does_not_bind_leaves_the_answer_as_it_was() -> None:
    asked = program(ROWS, (0.0, 0.0, 0.0), NET)
    free = solve_quadratic_program(
        asked, feasibility_tolerance=1e-10, convergence_tolerance=1e-10, max_iterations=100
    )
    slack = solve(asked, limit("first two", (0, 1), 0.2, ROWS))

    assert slack.x == free.x
    assert slack.objective == free.objective
    assert (slack.active, slack.iterations) == (free.active, free.iterations)


def test_a_limit_below_what_any_portfolio_can_have_is_infeasible_and_named() -> None:
    everything = (0, 1, 2)
    exact = exact_optimum(ROWS, (0.0, 0.0, 0.0), [([1.0, 1.0, 1.0], 1.0, True)])
    assert exact is not None
    least = limit("volatility", everything, 1.0, ROWS).volatility(exact)
    asked = program(ROWS, (-0.01, -0.02, -0.015), NET)

    below = solve(asked, limit("volatility", everything, least * 0.999, ROWS))
    above = solve(asked, limit("volatility", everything, least * 1.001, ROWS))

    assert below.status is SolveStatus.INFEASIBLE
    assert below.x is None
    assert set(below.conflict) == {"net", "volatility"}
    assert above.status is SolveStatus.OPTIMAL


#: The least-variance portfolio of ``ROWS`` with ``net`` alone, and its volatility.
LEAST = (0.6461538461538462, 0.20512820512820512, 0.14871794871794872)
LEAST_VOLATILITY = limit("volatility", (0, 1, 2), 1.0, ROWS).volatility(LEAST)


@pytest.mark.parametrize("feasibility", [1e-10, 1e-6, 1e-4])
@pytest.mark.parametrize("short", [0.0, 0.4], ids=["at it", "just under it"])
def test_a_limit_at_the_least_volatility_there_is(feasibility: float, short: float) -> None:
    """One portfolio meets it, and no price of the limit leads there: the tolerance does."""

    asked = program(ROWS, (-0.01, -0.06, -0.05), NET)
    held = limit("volatility", (0, 1, 2), LEAST_VOLATILITY - short * feasibility, ROWS)
    answer = solve(asked, held, tolerances=(feasibility, 1e-10))

    assert answer.x is not None, answer.detail
    over = held.volatility(answer.x) - held.maximum
    assert 0.0 < over <= feasibility
    assert answer.max_violation == pytest.approx(over, rel=1e-3)  # so the answer says by how much
    assert answer.detail.endswith(SETTLED_WITH_ROOM)  # and why
    # A portfolio this near the least volatility is this near the one that has it.
    assert answer.x == pytest.approx(LEAST, abs=2.0 * math.sqrt(feasibility))


@pytest.mark.parametrize("feasibility", [1e-10, 1e-6, 1e-4])
def test_what_an_unmet_limit_is_missed_by_is_in_its_own_units(feasibility: float) -> None:
    asked = program(ROWS, (-0.01, -0.06, -0.05), NET)
    held = limit("volatility", (0, 1, 2), LEAST_VOLATILITY * 0.99, ROWS)
    answer = solve(asked, held, tolerances=(feasibility, 1e-10))
    first = solve(asked)

    assert answer.status is SolveStatus.INFEASIBLE
    assert first.x is not None
    # Every point the method reached is over by at least what the least volatility is, and
    # the first of them, found without the limit, by the most.
    assert answer.max_violation + 1e-12 >= LEAST_VOLATILITY * 0.01
    assert answer.max_violation <= held.volatility(first.x) - held.maximum


def test_two_sleeves_limited_together_can_leave_nothing() -> None:
    """Each limit alone can be met by moving to the other sleeve; both cannot."""

    asked = program(ROWS, (0.0, 0.0, 0.0), NET)
    first = limit("first", (0,), 0.05, ROWS)  # at most a quarter in the first asset
    rest = limit("rest", (1, 2), 0.10, ROWS)

    assert solve(asked, first).status is SolveStatus.OPTIMAL
    assert solve(asked, rest).status is SolveStatus.OPTIMAL
    both = solve(asked, first, rest)
    assert both.status is SolveStatus.INFEASIBLE
    assert set(both.conflict) == {"net", "first", "rest"}


def test_a_limited_sleeve_contributes_no_more_than_its_limit() -> None:
    asked = program(ROWS, (-0.01, -0.05, -0.03), NET)
    sleeve = limit("sleeve", (1, 2), 0.12, ROWS)
    answer = solve(asked, sleeve)

    assert answer.x is not None
    x = answer.x
    exposures = [math.fsum(c * v for c, v in zip(row, x, strict=True)) for row in ROWS]
    volatility = math.sqrt(math.fsum(v * e for v, e in zip(x, exposures, strict=True)))
    contribution = (x[1] * exposures[1] + x[2] * exposures[2]) / volatility
    assert sleeve.volatility(x) == pytest.approx(0.12, abs=1e-10)
    assert contribution <= 0.12


def test_limits_hold_beside_a_turnover_limit() -> None:
    turnover = AbsoluteSumLimit("turnover", (0, 1, 2), (0.2, 0.3, 0.5), 0.3)
    asked = QuadraticProgram(ROWS, (0.0, 0.0, 0.0), (NET,), (turnover,))
    sleeve = limit("last", (2,), 0.15, ROWS)
    answer = solve(asked, sleeve)

    assert answer.x is not None
    assert math.fsum(abs(v - c) for v, c in zip(answer.x, (0.2, 0.3, 0.5), strict=True)) <= (
        0.3 + 1e-10
    )
    assert sleeve.volatility(answer.x) <= 0.15 + 1e-10
    assert {"turnover", "net"} <= set(answer.active)


@pytest.mark.parametrize("maximum", [0.18, LEAST_VOLATILITY], ids=["ordinary", "the least"])
def test_every_step_budget_short_of_the_answer_is_kept_and_reported(maximum: float) -> None:
    asked = program(ROWS, (-0.01, -0.06, -0.05), NET)
    held = limit("volatility", (0, 1, 2), maximum, ROWS)
    needed = solve(asked, held).iterations

    assert solve(asked, held, steps=needed).status is SolveStatus.OPTIMAL
    for steps in range(1, needed):
        ended = solve(asked, held, steps=steps)
        assert ended.status is SolveStatus.ITERATION_LIMIT
        assert ended.iterations <= steps
        assert ended.x is None
        assert dict(ended.multipliers) == {}
        assert "step budget" in ended.detail


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ((" ", (0,), ((0.04,),), 0.1), "labelled"),
        (("a", (), (), 0.1), "strictly increasing"),
        (("a", (1, 0), ((0.04, 0.0), (0.0, 0.04)), 0.1), "strictly increasing"),
        (("a", (0, 1), ((0.04,), (0.0,)), 0.1), "2 x 2 covariance"),
        (("a", (0, 1), ((0.04, 0.0),), 0.1), "2 x 2 covariance"),
        (("a", (0,), ((0.04,),), 0.0), "positive"),
        (("a", (0,), ((0.04,),), math.inf), "positive"),
    ],
)
def test_a_malformed_limit_is_refused(
    arguments: tuple[str, tuple[int, ...], Matrix, float], message: str
) -> None:
    with pytest.raises(OptimizationError, match=message):
        VolatilityLimit(*arguments)


def test_limits_the_program_cannot_read_are_refused() -> None:
    asked = program(ROWS, (0.0, 0.0, 0.0), NET)
    with pytest.raises(OptimizationError, match="past a 3-variable program"):
        solve(asked, VolatilityLimit("far", (3,), ((0.04,),), 0.1))
    with pytest.raises(OptimizationError, match="share a label"):
        solve(asked, limit("one", (0,), 0.1, ROWS), limit("one", (1,), 0.1, ROWS))
