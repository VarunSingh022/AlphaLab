"""A linear programme is solved until the certificate verifies it (V45-F71).

The interior point stopped once its complementarity was within the tolerance of its own objective.
Its own is the programme's with every variable shifted to begin at nothing. The certificate then
measured the same gap against the programme's. Where a variable may be far below nothing the first
is many times the second; and at a degenerate vertex, whose basis proves nothing by itself, the
iterate's multipliers were not yet close enough to prove it. A programme with an answer ended in
``NUMERICAL_FAILURE``: 53 of 3,000 of the small ones below under v4.4, and 21 of 628 plans for a
gas cavern in experiment S45-22.
"""

from __future__ import annotations

import itertools
import random

import pytest

from alphalab.portfolio_optimizer.linear import LinearProgram, LinearSolution, solve_linear_program
from alphalab.portfolio_optimizer.quadratic import LinearConstraint, SolveStatus


def _rebalancing(seed: int) -> tuple[LinearProgram, list[float], list[float]]:
    """Weights that add to nothing, each within one of it, and each change from now paid for.

    Every number is a binary fraction, and each variable's box reaches far past what the rows let
    it be.
    """

    draw = random.Random(seed)
    many, reach = draw.randint(2, 4), 2.0 ** draw.randint(4, 12)
    costs = [draw.randint(-8, 8) / 8 for _ in range(many)]
    now = [draw.randint(-4, 4) / 4 for _ in range(many)]
    rows = [LinearConstraint("net", tuple((k, 1.0) for k in range(many)), 0.0, True)]
    for k in range(many):
        more, less = many + 2 * k, many + 2 * k + 1
        rows.append(
            LinearConstraint(f"moved {k}", ((k, 1.0), (more, -1.0), (less, 1.0)), now[k], True)
        )
    for k in range(many):
        rows.append(LinearConstraint(f"most {k}", ((k, -1.0),), -1.0, False))
        rows.append(LinearConstraint(f"least {k}", ((k, 1.0),), -1.0, False))
    program = LinearProgram(
        (*costs, *([1.0] * (2 * many))),
        tuple(rows),
        (*([-reach] * many), *([0.0] * (2 * many))),
        (*([reach] * many), *([2 * reach] * (2 * many))),
    )
    return program, costs, now


def _exactly(costs: list[float], now: list[float]) -> float:
    """The least cost, by every vertex: each weight but one at an end or where it is now."""

    best = float("inf")
    for balancing in range(len(costs)):
        others = [k for k in range(len(costs)) if k != balancing]
        for chosen in itertools.product(*((-1.0, now[k], 1.0) for k in others)):
            weights = dict(zip(others, chosen, strict=True))
            weights[balancing] = -sum(chosen)
            if abs(weights[balancing]) <= 1.0:
                best = min(
                    best, sum(costs[k] * w + abs(w - now[k]) for k, w in sorted(weights.items()))
                )
    return best


def _solved(program: LinearProgram, most: int = 500) -> LinearSolution:
    return solve_linear_program(
        program, feasibility_tolerance=1e-9, convergence_tolerance=1e-9, max_iterations=most
    )


#: Some v4.4 gave up on, of each size of box.
GIVEN_UP_ON = (2790, 373, 117, 1095, 906, 1524)


@pytest.mark.parametrize("seed", [*GIVEN_UP_ON, *range(120)])
def test_each_is_solved_to_its_exact_least_cost(seed: int) -> None:
    program, costs, now = _rebalancing(seed)
    found = _solved(program)
    assert found.status is SolveStatus.OPTIMAL, found.detail
    assert found.objective == pytest.approx(_exactly(costs, now), abs=1e-8)
    assert found.gap <= 1e-9 and found.max_violation <= 1e-9


@pytest.mark.parametrize("seed", GIVEN_UP_ON)
def test_it_goes_on_within_the_iterations_it_is_given(seed: int) -> None:
    """One short of what it takes is a limit met, and no failure of the numbers."""

    program, _, _ = _rebalancing(seed)
    took = _solved(program).iterations
    assert _solved(program, took).status is SolveStatus.OPTIMAL
    short = _solved(program, took - 1)
    assert short.status is SolveStatus.ITERATION_LIMIT and short.x is None
