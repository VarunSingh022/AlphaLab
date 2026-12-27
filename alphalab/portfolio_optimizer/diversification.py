"""The most diversified portfolio within a turnover limit or a volatility cap (v4.4, ADR-0088).

Maximum diversification maximizes ``sigma' w / sqrt(w' C w)``. Construction solves
it through ``y = w / (sigma' w)``, under which it is one quadratic program and
every constraint that is indifferent to the scale of ``w`` stays linear. A turnover
limit and a volatility cap are not indifferent to it, so under either this method
solves the problem in ``w`` itself.

The frontier
------------

Over the portfolios the other constraints admit, a turnover limit among them, let

.. code-block:: text

    w(g)   minimize   1/2 w' C w - g * sigma' w          for a trade-off g >= 0

``w(g)`` has the least variance of any portfolio holding as much ``S = sigma' w``.
Write ``V = w' C w``. As ``g`` rises neither ``S`` nor ``V`` falls, and

* **the ratio rises while** ``V > g S`` **and falls after.** It is quasi-concave, a
  linear function over a convex one, so it has one maximum over the constraints; the
  portfolio there lies on the frontier, since one of less variance and the same ``S``
  would be more diversified; and its first-order condition is ``V = g S``.
* **A volatility cap stops the frontier early.** At the cap the ratio is still
  rising, so the frontier's portfolio there is the most diversified under it.

The search
----------

``w(g)`` is a quadratic program of the kind construction solves for every other
objective, certified by the same method, dense or factor-structured, and with the
turnover limit held exactly as it is there. While the same constraints bind,
``w(g)`` is linear in ``g``; ``V - g S`` is then linear in ``g`` too, and ``V`` in
``g^2``. The search brackets the condition and takes the secant through its two ends
in those variables, which is exact once both ends share a binding set, halving the
bracket instead whenever two solves have not.

What is certified
-----------------

The program at the final ``g`` is certified by its own method. ``gap`` measures the
rest: ``|V - g S| / V``, or the relative distance under the cap. It is at most the
convergence tolerance, or the bracket around ``g`` is relatively that narrow.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from alphalab.portfolio_optimizer.quadratic import QuadraticSolution, SolveStatus

__all__ = ["DiversificationIterate", "solve_most_diversified"]


@dataclass(frozen=True, slots=True)
class DiversificationIterate:
    """Where the search along the frontier stopped.

    Attributes:
        status: ``OPTIMAL`` with a certified portfolio. ``INFEASIBLE`` when the
            constraints conflict, or when even the least variance they admit is above
            the cap. Otherwise the reason a program or the search did not finish.
        solution: The last program solved: the answer when ``OPTIMAL``, and the
            least-variance portfolio when the cap is what cannot hold.
        iterations: Solver steps over every program.
        trade: The trade-off ``g`` of that program.
        capped: Whether the volatility cap decides the answer.
        gap: How far the deciding condition is from holding, relatively.
    """

    status: SolveStatus
    solution: QuadraticSolution
    iterations: int
    trade: float
    capped: bool
    gap: float


@dataclass(frozen=True, slots=True)
class _Point:
    """A portfolio of the frontier: its trade-off, its volatility, and its ``sigma' w``."""

    trade: float
    solution: QuadraticSolution
    volatility: float
    held: float

    @property
    def variance(self) -> float:
        return self.volatility * self.volatility

    @property
    def rise(self) -> float:
        """``V - g S``: positive while the ratio still rises with the trade-off."""

        return self.variance - self.trade * self.held


def solve_most_diversified(
    solve: Callable[[float, int], QuadraticSolution],
    volatility: Callable[[Sequence[float]], float],
    sigma: Sequence[float],
    *,
    max_volatility: float | None,
    feasibility_tolerance: float,
    convergence_tolerance: float,
    max_iterations: int,
) -> DiversificationIterate:
    """The most diversified portfolio, by the module's method.

    ``solve(g, used)`` answers the frontier's program at the trade-off ``g``, ``used``
    steps already taken; ``volatility(w)`` is ``sqrt(w' C w)``; ``sigma`` the assets'
    volatilities. The caller has checked that every weight is non-negative with an
    exact, positive sum, so ``sigma' w`` is positive.
    """

    used = 0

    def at(trade: float) -> _Point | QuadraticSolution:
        nonlocal used
        solution = solve(trade, used)
        used += solution.iterations
        if solution.status is not SolveStatus.OPTIMAL or solution.x is None:
            return solution
        held = math.fsum(s * w for s, w in zip(sigma, solution.x, strict=True))
        return _Point(trade, solution, volatility(solution.x), held)

    cap = math.inf if max_volatility is None else max_volatility

    def short(point: _Point) -> float:
        """How far below the cap ``point`` is, as a share of it."""

        return max(0.0, 1.0 - point.volatility / cap)

    def ended(
        point: _Point, capped: bool, gap: float, status: SolveStatus = SolveStatus.OPTIMAL
    ) -> DiversificationIterate:
        return DiversificationIterate(status, point.solution, used, point.trade, capped, gap)

    def unsolved(solution: QuadraticSolution, trade: float) -> DiversificationIterate:
        return DiversificationIterate(solution.status, solution, used, trade, False, math.inf)

    def settled(point: _Point) -> DiversificationIterate | None:
        """The answer, when ``point`` meets the condition that decides it."""

        if point.volatility > cap + feasibility_tolerance:
            return None
        gap = abs(point.rise) / point.variance
        if gap <= convergence_tolerance:
            return ended(point, False, gap)
        if point.rise > 0.0 and short(point) <= convergence_tolerance:
            return ended(point, True, short(point))
        return None

    least = at(0.0)
    if isinstance(least, QuadraticSolution):
        return unsolved(least, 0.0)
    if cap <= 0.0 or least.volatility > cap + feasibility_tolerance:
        # Some holding is certain, and a positive definite covariance gives it volatility.
        return ended(least, True, math.inf, SolveStatus.INFEASIBLE)
    only = settled(least)
    if only is not None:
        # The cap is the least volatility itself, which leaves this portfolio alone.
        return only

    # The bracket: `low` still rises under the cap, `high` does not or is over it.
    low, high = least, None
    trade = least.variance / least.held
    widths: list[float] = []
    while used < max_iterations:
        found = at(trade)
        if isinstance(found, QuadraticSolution):
            return unsolved(found, trade)
        answer = settled(found)
        if answer is not None:
            return answer
        if found.rise > 0.0 and found.volatility <= cap:
            low = found
        else:
            high = found
        if high is None:
            trade = max(2.0 * trade, found.variance / found.held)
            continue
        width = high.trade - low.trade
        if width <= convergence_tolerance * high.trade and low.trade > 0.0:
            # The trade-off is as exact as was asked, and `low` meets every constraint.
            gap, below = abs(low.rise) / low.variance, short(low)
            return ended(low, below < gap, min(below, gap))
        widths.append(width)
        if len(widths) > 2 and widths[-1] > 0.5 * widths[-3]:
            trade = 0.5 * (low.trade + high.trade)
            continue
        trade = _secant(low, high, cap)
    return ended(low, False, math.inf, SolveStatus.ITERATION_LIMIT)


def _secant(low: _Point, high: _Point, cap: float) -> float:
    """The trade-off at which the secant through the bracket's ends meets the condition first."""

    met: list[float] = []
    if high.rise <= 0.0:
        share = low.rise / (low.rise - high.rise)
        met.append(low.trade + share * (high.trade - low.trade))
    if high.volatility > cap:
        share = (cap * cap - low.variance) / (high.variance - low.variance)
        square = low.trade * low.trade
        met.append(math.sqrt(square + share * (high.trade * high.trade - square)))
    return min(met)
