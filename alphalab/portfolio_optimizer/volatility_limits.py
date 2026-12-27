"""Quadratic programs under volatility limits on parts of the portfolio (v4.4, ADR-0088).

What is solved
--------------

.. code-block:: text

    minimize    1/2 x' G x + a' x
    subject to  the linear constraints and absolute-sum limits of a quadratic program
                sqrt(x_S' C_S x_S) <= s_S          for each limited sleeve S

A **sleeve** is some of the assets, ``x_S`` their weights and ``C_S`` their
covariance: the limit is on the volatility the sleeve would have held by itself.
That is a convex constraint. A cap on what the sleeve *contributes* to the
portfolio's volatility is not, but this one implies it: the contribution is the
sleeve's covariance with the portfolio over the portfolio's volatility, which is
never more than the sleeve's own volatility (Cauchy-Schwarz).

The method
----------

A volatility is convex, so it is never below its tangent at any point ``y``; and it
grows in proportion to the holding, so that tangent is ``(C_S y_S)' x_S / vol(y)``
with no constant. Every tangent held at ``s`` is therefore a linear constraint the
true limit implies. The method solves the quadratic program without the limits,
adds the tangent of each limit its answer breaks, and solves again.

Tangents alone converge slowly where a limit's own curvature matters, so each
program also carries it: the second derivative of each limit in force, weighed by
its last multiplier, which is what Newton's method on the first-order conditions
adds to ``G``. Being proportional, a volatility has no curvature along its own
holding, so the term needs no linear part, and at the answer it changes nothing:
the certificate below is the original program's.

A limit set at the least volatility its sleeve can have leaves a single portfolio and
no finite price for the limit, so no program settles. When the answers go on keeping
every limit within the feasibility tolerance without settling, the search is made again
with half that tolerance added to the limits: the caller allowed it, and a limit with
that much room has a price. An answer found so says so.

What is certified
-----------------

An answer is returned when no constraint and no limit is broken beyond the
feasibility tolerance, and the original program's first-order conditions hold at it
within the convergence tolerance, measured as the quadratic method measures them:
the gradient ``G x + a``, the multipliers' tangents *at the answer*, and the linear
constraints' multipliers, relative to the size of the terms they balance. For a
convex program those conditions are sufficient.

Because every tangent is implied by its limit, a program the quadratic method
proves infeasible with them is infeasible with the limits, and its conflict names
the limits involved.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from types import MappingProxyType
from typing import Final

from alphalab.portfolio_optimizer.exceptions import OptimizationError
from alphalab.portfolio_optimizer.quadratic import (
    LinearConstraint,
    QuadraticProgram,
    QuadraticSolution,
    SolveStatus,
    constraint_residuals,
    solve_quadratic_program,
)

__all__ = ["VolatilityLimit", "solve_volatility_limited_program"]


@dataclass(frozen=True, slots=True)
class VolatilityLimit:
    """``sqrt(x_S' C_S x_S) <= maximum`` for the sleeve ``S``.

    Attributes:
        label: How a result names it, among what binds and what conflicts.
        indices: The sleeve's variables, strictly increasing.
        rows: ``C_S``, the covariance over them, in their order.
        maximum: The largest volatility allowed. Positive.
    """

    label: str
    indices: tuple[int, ...]
    rows: tuple[tuple[float, ...], ...]
    maximum: float

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise OptimizationError("A volatility limit must be labelled.")
        if not self.indices or any(b <= a for a, b in pairwise(self.indices)):
            raise OptimizationError(
                f"Volatility limit {self.label!r} must list strictly increasing indices."
            )
        size = len(self.indices)
        if len(self.rows) != size or any(len(row) != size for row in self.rows):
            raise OptimizationError(
                f"Volatility limit {self.label!r} needs a {size} x {size} covariance."
            )
        if not math.isfinite(self.maximum) or self.maximum <= 0.0:
            raise OptimizationError(
                f"Volatility limit {self.label!r} is {self.maximum!r}; it must be positive."
            )

    def exposures(self, x: Sequence[float]) -> list[float]:
        """``C_S x_S``: each asset's covariance with the sleeve."""

        held = [x[index] for index in self.indices]
        return [math.fsum(c * h for c, h in zip(row, held, strict=True)) for row in self.rows]

    def volatility(self, x: Sequence[float]) -> float:
        """The sleeve's own volatility at ``x``."""

        products = zip(self.indices, self.exposures(x), strict=True)
        return math.sqrt(max(0.0, math.fsum(x[index] * value for index, value in products)))

    def gradient(self, x: Sequence[float]) -> tuple[float, ...]:
        """How the volatility rises with each of the sleeve's weights, where it is not zero."""

        volatility = self.volatility(x)
        return tuple(value / volatility for value in self.exposures(x))


#: A tangent replaces an earlier one of its limit when no coefficient differs by more
#: than this share of the largest: the two are one constraint to double precision long
#: before that, and an active set holding both would be singular.
_REPEATED: Final = 1e-3

#: How far a tangent may be missed, in its limit's own units, whatever tolerance the answer
#: is held to: little more than rounding.
_HELD: Final = 1e-13

#: How many answers may keep every limit without settling before some of the tolerance is
#: used. Of 6,000 random problems at seven pairs of tolerances, none that settled took
#: more than seven.
_PATIENCE: Final = 12

_UNSETTLED: Final = "The volatility limits were not settled within the step budget."

#: What an answer found with some of the tolerance added to the limits says of it.
SETTLED_WITH_ROOM: Final = (
    "The volatility limits settled only with half the feasibility tolerance added to them, "
    "as when one is at the least volatility the other constraints allow."
)


@dataclass(frozen=True, slots=True)
class _Tangent:
    """A limit's tangent at a point it was broken at, or bound at: ``gradient' x_S <= maximum``.

    ``constraint`` states it ``scale`` times over, and its multiplier is that much smaller.
    The quadratic method leaves alone what is missed by less than the tolerance; a tangent
    left so would keep its limit's price on an older one, and the search where it was.
    """

    limit: int
    gradient: tuple[float, ...]
    scale: float
    constraint: LinearConstraint

    @classmethod
    def at(
        cls,
        position: int,
        limit: VolatilityLimit,
        maximum: float,
        x: Sequence[float],
        number: int,
        scale: float,
    ) -> _Tangent:
        gradient = limit.gradient(x)
        terms = tuple(
            (index, -scale * value)
            for index, value in zip(limit.indices, gradient, strict=True)
            if value
        )
        label = f"{limit.label} (tangent {number})"
        held = LinearConstraint(label, terms, -scale * maximum, False)
        return cls(position, gradient, scale, held)

    def price(self, solution: QuadraticSolution) -> float:
        """What ``solution`` charges a unit of the limit through this tangent."""

        return self.scale * solution.multipliers.get(self.constraint.label, 0.0)

    def repeats(self, other: _Tangent) -> bool:
        """Whether both are one limit's, and nearly the same constraint."""

        if self.limit != other.limit:
            return False
        largest = max(abs(value) for value in self.gradient)
        apart = max(abs(a - b) for a, b in zip(self.gradient, other.gradient, strict=True))
        return apart <= _REPEATED * largest


def _curved(
    hessian: Sequence[Sequence[float]],
    limits: Sequence[VolatilityLimit],
    multipliers: Sequence[float],
    x: Sequence[float],
) -> tuple[tuple[float, ...], ...]:
    """``G`` and each limit's second derivative at ``x``, weighed by its multiplier.

    That derivative is ``(C_S - q q') / vol`` with ``q = C_S x_S / vol``: positive
    semidefinite, and zero along ``x_S`` itself.
    """

    rows = [list(row) for row in hessian]
    for limit, multiplier in zip(limits, multipliers, strict=True):
        if multiplier <= 0.0:
            continue
        q = limit.gradient(x)
        weight = multiplier / limit.volatility(x)
        for i, row in enumerate(limit.indices):
            for j, column in enumerate(limit.indices):
                rows[row][column] += weight * (limit.rows[i][j] - q[i] * q[j])
    return tuple(tuple(row) for row in rows)


def _stationarity(
    program: QuadraticProgram,
    curved: Sequence[Sequence[float]],
    limits: Sequence[VolatilityLimit],
    tangents: Sequence[_Tangent],
    solution: QuadraticSolution,
    prices: Sequence[float],
) -> float:
    """How far the answer is from the original program's first-order conditions, relatively.

    The program solved was balanced by the tangents where they were taken and by the
    limits' curvature; the original is balanced by the tangents at the answer. What
    those two leave between them is measured against the terms balanced.
    """

    x = solution.x
    assert x is not None  # only an optimal program is asked about
    size = len(x)
    gradient = [math.fsum(g * v for g, v in zip(row, x, strict=True)) for row in program.hessian]
    residual = [
        gradient[row] - math.fsum(g * v for g, v in zip(curved[row], x, strict=True))
        for row in range(size)
    ]
    scale = max(1.0, *(abs(v) for v in gradient), *(abs(v) for v in program.linear))
    for tangent in tangents:
        price = tangent.price(solution)
        for index, value in zip(limits[tangent.limit].indices, tangent.gradient, strict=True):
            residual[index] -= price * value
    for limit, price in zip(limits, prices, strict=True):
        if price > 0.0:
            for index, value in zip(limit.indices, limit.gradient(x), strict=True):
                residual[index] += price * value
                scale = max(scale, abs(price * value))
    return max(abs(value) for value in residual) / scale


def solve_volatility_limited_program(
    program: QuadraticProgram,
    limits: Sequence[VolatilityLimit],
    *,
    feasibility_tolerance: float,
    convergence_tolerance: float,
    max_iterations: int,
) -> QuadraticSolution:
    """Solve ``program`` within ``limits`` and certify the answer. See the module docstring.

    The solution is the original program's: its objective is ``program``'s own, a limit
    that binds is active under its label with its multiplier, and a conflict names the
    limits it rests on. ``iterations`` counts the quadratic method's steps over every
    program solved, which ``max_iterations`` bounds. ``max_violation`` is the answer's or,
    when there is none, that of the last point found.

    Raises:
        OptimizationError: If a limit reaches past the program's variables, two limits
            share a label, or a tolerance or the step budget is malformed.
    """

    size = len(program.linear)
    if any(limit.indices[-1] >= size for limit in limits):
        raise OptimizationError(f"A volatility limit reaches past a {size}-variable program.")
    if len({limit.label for limit in limits}) != len(limits):
        raise OptimizationError("Two volatility limits share a label.")

    def search(room: float, used: int) -> tuple[QuadraticSolution, bool]:
        return _search(
            program,
            limits,
            room,
            used,
            feasibility_tolerance=feasibility_tolerance,
            convergence_tolerance=convergence_tolerance,
            max_iterations=max_iterations,
        )

    solution, kept = search(0.0, 0)
    if kept and solution.iterations < max_iterations:
        solution, _ = search(0.5 * feasibility_tolerance, solution.iterations)
        if solution.status is SolveStatus.OPTIMAL:
            solution = replace(solution, detail=f"{solution.detail} {SETTLED_WITH_ROOM}")
    return solution


def _search(
    program: QuadraticProgram,
    limits: Sequence[VolatilityLimit],
    room: float,
    used: int,
    *,
    feasibility_tolerance: float,
    convergence_tolerance: float,
    max_iterations: int,
) -> tuple[QuadraticSolution, bool]:
    """The method with ``room`` added to every limit, ``used`` steps already taken.

    With the solution comes whether answers that kept every limit were found and none
    settled, which is when some room is worth trying.
    """

    scale = max(1.0, feasibility_tolerance / _HELD)
    tangents: list[_Tangent] = []
    curved = program.hessian
    taken = 0
    kept = 0
    broken: float | None = None  # by how much the last answer broke a constraint or a limit
    while True:
        solution = solve_quadratic_program(
            replace(
                program,
                hessian=curved,
                constraints=(*program.constraints, *(t.constraint for t in tangents)),
            ),
            feasibility_tolerance=feasibility_tolerance,
            convergence_tolerance=convergence_tolerance,
            max_iterations=max(1, max_iterations - used),
        )
        used += solution.iterations
        x = solution.x
        if solution.status is not SolveStatus.OPTIMAL or x is None:
            unsolved = _stated(solution, limits, tangents, used)
            if broken is not None:
                unsolved = replace(unsolved, max_violation=broken)
            if solution.status is SolveStatus.ITERATION_LIMIT:
                unsolved = replace(unsolved, detail=_UNSETTLED)
            return unsolved, kept > 0
        prices = [0.0] * len(limits)
        for tangent in tangents:
            prices[tangent.limit] += tangent.price(solution)
        excess = [limit.volatility(x) - limit.maximum for limit in limits]
        stationarity = _stationarity(program, curved, limits, tangents, solution, prices)
        settled = stationarity <= convergence_tolerance
        within = all(over <= feasibility_tolerance for over in excess)
        broken = max([*constraint_residuals(program, x).values(), *excess, 0.0])
        stated = replace(
            _stated(solution, limits, tangents, used),
            max_violation=broken,
            stationarity=max(solution.stationarity, stationarity),
        )
        if settled and within:
            return replace(stated, objective=_objective(program, x)), False
        kept += within
        if used >= max_iterations or (kept >= _PATIENCE and room == 0.0):
            unsettled = replace(
                stated,
                status=SolveStatus.ITERATION_LIMIT,
                x=None,
                objective=None,
                multipliers=MappingProxyType({}),
                detail=_UNSETTLED,
            )
            return unsettled, kept > 0
        for position, limit in enumerate(limits):
            if excess[position] > feasibility_tolerance or (prices[position] > 0.0 and not settled):
                taken += 1
                tangent = _Tangent.at(position, limit, limit.maximum + room, x, taken, scale)
                tangents = [*(old for old in tangents if not tangent.repeats(old)), tangent]
        curved = _curved(program.hessian, limits, prices, x)


def _objective(program: QuadraticProgram, x: Sequence[float]) -> float:
    """``1/2 x' G x + a' x``."""

    size = len(x)
    return 0.5 * math.fsum(
        x[row] * program.hessian[row][column] * x[column]
        for row in range(size)
        for column in range(size)
    ) + math.fsum(a * value for a, value in zip(program.linear, x, strict=True))


def _stated(
    solution: QuadraticSolution,
    limits: Sequence[VolatilityLimit],
    tangents: Sequence[_Tangent],
    used: int,
) -> QuadraticSolution:
    """``solution`` with its tangents named as the limits they stand for."""

    names = {t.constraint.label: limits[t.limit].label for t in tangents}
    scales = {t.constraint.label: t.scale for t in tangents}
    multipliers: dict[str, float] = {}
    for label, value in solution.multipliers.items():
        name = names.get(label, label)
        multipliers[name] = multipliers.get(name, 0.0) + scales.get(label, 1.0) * value
    return replace(
        solution,
        iterations=used,
        active=tuple(dict.fromkeys(names.get(label, label) for label in solution.active)),
        multipliers=MappingProxyType(dict(sorted(multipliers.items()))),
        conflict=tuple(dict.fromkeys(names.get(label, label) for label in solution.conflict)),
    )
