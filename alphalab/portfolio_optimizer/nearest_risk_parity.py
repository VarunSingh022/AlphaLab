"""The portfolio nearest stated risk budgets, within any constraints (v4.4, ADR-0088).

What is solved
--------------

:mod:`~alphalab.portfolio_optimizer.risk_parity` finds the one portfolio, on stated
sides, whose risk contributions are exactly the budgets. A constraint that portfolio
breaks leaves none with those budgets; this module finds the nearest that keeps it:

.. code-block:: text

    minimize   ln sqrt(w' C w)  -  sum_i b_i ln |w_i|       over the constraints,
                                                            each w_i on its stated side

with ``b_i > 0`` the budgets, summing to one.

Why this criterion
------------------

* **Its unconstrained minimum is the budgets' own portfolio.** Its gradient times
  ``w_i`` is ``w_i (C w)_i / w' C w - b_i``: the asset's share of risk less its budget.
  So wherever that portfolio keeps the constraints it is the answer, and elsewhere the
  first-order conditions say by how much each constraint moves each share.
* **It does not change with leverage.** Scaling ``w`` changes neither term's balance,
  since the budgets sum to one: it judges proportions, and the constraints set the size.
* **It measures distance from the budgets.** For uncorrelated assets its excess over the
  least value is ``1/2 sum_i b_i ln(b_i / s_i)`` for the risk shares ``s_i``, half the
  Kullback-Leibler divergence between the two; in general it is how much more volatility,
  in logarithms, the portfolio has than the budgets' own at the same budget-weighted
  geometric mean of its positions.
* **It has one minimum.** Its exponential is a volatility over a weighted geometric
  mean, a convex function over a concave one, hence quasi-convex: every point meeting
  the first-order conditions is the minimum over the constraints. Two minima would be
  proportional, and an exact net or gross exposure leaves one of those.
* **It is reached when the book's size is bounded.** Longs and shorts held to a net
  exposure alone can always be levered further, and where the budgets' own portfolio is
  net the other way the criterion falls all the while. The caller sees that something
  bounds it: a long-only sum, a gross exposure, or a cap.

The method
----------

Sequential quadratic programming. With ``p = C w``, ``V = w' p``, ``g = p / V`` and
``h_i = b_i / w_i``, the gradient is ``g - h`` and the program solved at ``w`` has the
curvature

.. code-block:: text

    C / V - g g'  +  diag(b_i / w_i^2) - h h'  +  e e' / E^2

where ``e' w = E`` is the exposure held exactly. The first two terms are positive
semidefinite by the Cauchy-Schwarz inequality and the next two by Jensen's; together
they vanish only along ``w`` itself, which the exposure's term covers. The criterion's
true second derivative differs from it by ``h h' - g g'``, which is zero along every
direction that leaves the criterion unchanged to first order, and by the exposure's
term, zero along every direction that keeps the exposure. Those are the directions the
constraints in force leave open at the answer, so the steps converge quadratically.

A step that moves some weight by more than a tenth of itself is shortened until the
criterion is still falling where it ends; being quasi-convex, it then fell all the way.
From a portfolio within the constraints the criterion falls along a step ``d`` at least as
fast as ``d' H d`` for the curvature ``H``. Where it does not, the portfolio left was
better only for missing a constraint by less than the tolerance, and the step is taken
whole. No logarithm is evaluated: only additions, multiplications, divisions and square
roots, so the result is the same bits on every platform.

What is certified
-----------------

``stationarity`` is how far the answer is from the first-order conditions, as a share of
risk: the largest ``|w_i|`` times what the constraints' multipliers leave of the
gradient. An answer's is at most the convergence tolerance, and its program was
certified by its own method. Every program holds each weight on its side by twice the
feasibility tolerance, so that one held to it within the tolerance is still there. The
first, taken from the budgets' own portfolio, asks for half of each of that portfolio's
positions; where nothing admits that, for the least alone, and then for the largest of a
few smaller shares something admits, since a start with a weight near zero has a curvature
too steep to solve. When nothing admits even the least, the quadratic method's proof is the
answer.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from alphalab.portfolio_optimizer.quadratic import QuadraticSolution, SolveStatus

__all__ = ["NearestRiskParityIterate", "solve_nearest_risk_budgets"]

type _Matrix = tuple[tuple[float, ...], ...]

#: The shares of the budgets' own positions a first portfolio is asked to hold, the most
#: first, each after the second a sixteenth of the last: a constraint may leave an asset
#: very little.
_FIRST_HOLDINGS = (0.5, *(0.0625**power for power in range(1, 8)))

#: A step that moves no weight by more than this share of itself is taken whole.
_WHOLE = 0.1

#: The most a step is halved: past this it moves nothing double precision can tell.
_HALVINGS = 52


class _StepsSpentError(Exception):
    """The step budget ran out between two programs."""


@dataclass(frozen=True, slots=True)
class NearestRiskParityIterate:
    """Where the method stopped.

    Attributes:
        status: ``OPTIMAL`` with a certified portfolio, ``INFEASIBLE`` when none holds
            every asset on its side within the constraints, or why it did not finish.
        solution: The last program solved, whose binding constraints or conflict are the
            answer's.
        weights: The portfolio when ``OPTIMAL``.
        iterations: Solver steps over every program.
        stationarity: The largest departure from the first-order conditions, as a share
            of risk.
    """

    status: SolveStatus
    solution: QuadraticSolution
    weights: tuple[float, ...] | None
    iterations: int
    stationarity: float


@dataclass(frozen=True, slots=True)
class _Model:
    """The criterion at ``w``: its gradient, and the curvature the next program takes."""

    weights: tuple[float, ...]
    share: tuple[float, ...]  # g = C w / w' C w
    pull: tuple[float, ...]  # h_i = b_i / w_i
    variance: float

    @classmethod
    def at(
        cls, rows: Sequence[Sequence[float]], budgets: Sequence[float], weights: Sequence[float]
    ) -> _Model:
        product = [math.fsum(c * w for c, w in zip(row, weights, strict=True)) for row in rows]
        variance = math.fsum(w * p for w, p in zip(weights, product, strict=True))
        return cls(
            tuple(weights),
            tuple(p / variance for p in product),
            tuple(b / w for b, w in zip(budgets, weights, strict=True)),
            variance,
        )

    @property
    def gradient(self) -> tuple[float, ...]:
        return tuple(g - h for g, h in zip(self.share, self.pull, strict=True))

    def curvature(
        self, rows: Sequence[Sequence[float]], exposure: Sequence[float], total: float
    ) -> _Matrix:
        size = len(self.weights)
        g, h = self.share, self.pull
        held = [value / total for value in exposure]
        return tuple(
            tuple(
                math.fsum(
                    (
                        rows[i][j] / self.variance,
                        -(g[i] * g[j]),
                        h[i] / self.weights[i] if i == j else 0.0,
                        -(h[i] * h[j]),
                        held[i] * held[j],
                    )
                )
                for j in range(size)
            )
            for i in range(size)
        )

    def slope(self, step: Sequence[float]) -> float:
        """How fast the criterion rises along ``step`` here."""

        return math.fsum(g * d for g, d in zip(self.gradient, step, strict=True))

    def bend(self, rows: Sequence[Sequence[float]], step: Sequence[float]) -> float:
        """``d' H d`` along a step that keeps the exposure."""

        return math.fsum(
            (
                math.fsum(
                    d * math.fsum(c * e for c, e in zip(row, step, strict=True))
                    for d, row in zip(step, rows, strict=True)
                )
                / self.variance,
                -(math.fsum(a * d for a, d in zip(self.share, step, strict=True)) ** 2),
                *(h / w * d * d for h, w, d in zip(self.pull, self.weights, step, strict=True)),
                -(math.fsum(a * d for a, d in zip(self.pull, step, strict=True)) ** 2),
            )
        )

    def predicted(self, rows: Sequence[Sequence[float]], x: Sequence[float]) -> list[float]:
        """The program's gradient at ``x``, but for the exposure's term."""

        along = math.fsum(a * v for a, v in zip(self.share, x, strict=True))
        drawn = math.fsum(a * v for a, v in zip(self.pull, x, strict=True))
        gradient = self.gradient
        return [
            math.fsum(
                (
                    gradient[i],
                    math.fsum(c * v for c, v in zip(rows[i], x, strict=True)) / self.variance,
                    -self.share[i] * along,
                    self.pull[i] / self.weights[i] * x[i],
                    -self.pull[i] * drawn,
                )
            )
            for i in range(len(x))
        ]


def solve_nearest_risk_budgets(
    solve: Callable[[_Matrix, tuple[float, ...], tuple[float, ...], int], QuadraticSolution],
    rows: Sequence[Sequence[float]],
    budgets: Sequence[float],
    own: Sequence[float],
    exposure: Sequence[float],
    total: float,
    *,
    feasibility_tolerance: float,
    convergence_tolerance: float,
    max_iterations: int,
) -> NearestRiskParityIterate:
    """The portfolio nearest the budgets, by the module's method.

    ``solve(curvature, linear, floors, used)`` answers a quadratic program over the
    constraints with every asset held on its side by at least ``floors``, ``used`` steps
    already taken. ``rows`` is the covariance and ``own`` the budgets' own portfolio, each
    weight on its stated side; ``exposure`` and ``total`` are the exposure the constraints
    hold exactly, ``e' w = E``.
    """

    used = 0
    size = len(budgets)
    stationarity = math.inf
    model = _Model.at(rows, budgets, own)
    least = tuple(2.0 * feasibility_tolerance for _ in own)

    def ended(status: SolveStatus, solution: QuadraticSolution) -> NearestRiskParityIterate:
        weights = solution.x if status is SolveStatus.OPTIMAL else None
        return NearestRiskParityIterate(status, solution, weights, used, stationarity)

    def program(floors: tuple[float, ...]) -> QuadraticSolution:
        nonlocal used
        if used >= max_iterations:
            raise _StepsSpentError
        solution = solve(model.curvature(rows, exposure, total), model.gradient, floors, used)
        used += solution.iterations
        return solution

    def holding(part: float) -> tuple[float, ...]:
        return tuple(max(part * abs(w), t) for w, t in zip(own, least, strict=True))

    # A first portfolio within the constraints, every asset well on its side if any is.
    most, *smaller = _FIRST_HOLDINGS
    solution = program(holding(most))
    try:
        if solution.status is SolveStatus.INFEASIBLE:
            solution = program(least)
            if solution.status is SolveStatus.OPTIMAL:
                for part in smaller:
                    nearer = program(holding(part))
                    if nearer.status is not SolveStatus.INFEASIBLE:
                        solution = nearer
                        break
        # The budgets' own portfolio may break the constraints, so a step from it is not
        # shortened. Every later point keeps them.
        within = False
        while True:
            found = solution.x
            if solution.status is not SolveStatus.OPTIMAL or found is None:
                return ended(solution.status, solution)
            following = _Model.at(rows, budgets, found)
            predicted = model.predicted(rows, found)
            stationarity = max(
                abs(found[i] * (following.gradient[i] - predicted[i])) for i in range(size)
            )
            if stationarity <= convergence_tolerance:
                return ended(SolveStatus.OPTIMAL, solution)
            model = _shortened(rows, budgets, model, following) if within else following
            within = True
            solution = program(least)
    except _StepsSpentError:
        return ended(SolveStatus.ITERATION_LIMIT, solution)


def _shortened(
    rows: Sequence[Sequence[float]], budgets: Sequence[float], start: _Model, end: _Model
) -> _Model:
    """``end``, or a point on the way to it where the criterion is still falling."""

    step = [b - a for a, b in zip(start.weights, end.weights, strict=True)]
    if max(abs(d / w) for d, w in zip(step, start.weights, strict=True)) <= _WHOLE:
        return end
    if start.slope(step) > -0.5 * start.bend(rows, step):
        return end
    part = 1.0
    point = end
    for _ in range(_HALVINGS):
        if point.slope(step) <= 0.0:
            break
        part *= 0.5
        point = _Model.at(
            rows, budgets, [w + part * d for w, d in zip(start.weights, step, strict=True)]
        )
    return point
