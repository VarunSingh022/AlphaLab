"""Array backends: numerical work the core hands an optional distribution (v4.3, ADR-0057).

The core computes every result itself, in pure Python, with arithmetic chosen
so the same input gives the same bits on every host. Its methods are the
reference. At some sizes that is not fast enough: a minimum-CVaR construction
over 1,000 assets and 2,520 scenarios takes the core's linear program hours
(ADR-0063). An optional distribution -- ``alphalab-compute``, with NumPy and
SciPy -- implements :class:`ArrayBackend`, and a researcher who wants it
constructs one and passes it in, as any other object. Nothing is discovered:
no entry point is scanned and no name becomes code (AC-10). The core never
imports a backend (AC-38).

What a backend may do, and what it may not
------------------------------------------

* **It proposes; the core certifies.** A backend's answer is checked by the
  same certificate the core's own method must pass -- for a linear program,
  every row and bound met within the feasibility tolerance and the objective
  within the convergence tolerance of a bound the backend's multipliers prove
  by weak duality (``alphalab.portfolio_optimizer.linear``). A proposal the
  certificate does not verify is not an answer, whoever computed it.
* **Its result mints no identity.** A backend computes with its own libraries'
  arithmetic, which is neither the core's nor the same on every host, so the
  bits of its answer are not the core's. A result computed through a backend
  carries the backend's name and refuses an identity; the identity of a
  problem's answer stays the one the core's method gives (ADR-0057 section 4).
  To hold a backend to the core on a problem of one's own, cross-check it:
  solve both ways and require them to agree within a stated tolerance
  (``alphalab.portfolio_optimizer.construct_cross_checked``).
* **It is optional.** Every call that takes a backend takes ``None`` -- the
  default -- and then computes as it always did.

The kernels
-----------

A backend implements the kernels the core's certified methods spend their time
in, stated with plain sequences so the protocol holds no third-party type:

* :meth:`ArrayBackend.linear_program` -- a linear program's optimum, proposed
  as a point and one multiplier per row (v4.3, M11).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from alphalab.common.exceptions import AlphaLabValidationError

__all__ = ["ArrayBackend", "LinearProposal"]


@dataclass(frozen=True, slots=True)
class LinearProposal:
    """A backend's proposed optimum of a linear program: a point, and a multiplier per row.

    Attributes:
        x: One value per variable, in the program's order.
        multipliers: One per row, in the program's order: how much the optimal
            objective rises per unit the row's bound rises -- non-negative for a
            ``>=`` row at an optimum, of either sign for an equality. They prove
            the bound the certificate checks the objective against; any values
            prove *a* bound, so a wrong sign only fails the certificate.

    Raises:
        AlphaLabValidationError: If a value is not a finite real number.
    """

    x: tuple[float, ...]
    multipliers: tuple[float, ...]

    def __post_init__(self) -> None:
        for name in ("x", "multipliers"):
            values = getattr(self, name)
            checked = []
            for index, value in enumerate(values):
                if isinstance(value, bool) or not isinstance(value, int | float):
                    raise AlphaLabValidationError(
                        f"LinearProposal.{name}[{index}] must be a real number, got {value!r}."
                    )
                number = float(value)
                if not math.isfinite(number):
                    raise AlphaLabValidationError(
                        f"LinearProposal.{name}[{index}] is {number!r}; it must be finite."
                    )
                checked.append(number)
            object.__setattr__(self, name, tuple(checked))


class ArrayBackend(Protocol):
    """The numerical kernels an optional distribution computes with array libraries.

    See the module docstring: a backend proposes, the core certifies, and its
    result mints no identity.
    """

    @property
    def name(self) -> str:
        """Who computes: the distribution and the libraries it uses, with their versions.

        Recorded on every result computed through the backend, so a reader can
        say which arithmetic produced it.
        """
        ...

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        """A proposed optimum of a linear program, or ``None`` when the backend has none.

        The program: minimize ``sum_j costs[j] x_j`` subject to, for each row
        ``i``, ``sum_(j, a) in rows[i] a x_j`` equal to ``bounds[i]`` when
        ``equalities[i]``, and at least ``bounds[i]`` otherwise; and
        ``lower[j] <= x_j <= upper[j]``, every bound finite. ``rows[i]`` lists
        ``(variable, coefficient)`` pairs, variables strictly increasing.

        ``None`` says the backend found no optimum -- it judged the program
        infeasible, or could not solve it. The core does not take that as
        proof of anything: only its own certificates prove infeasibility.
        """
        ...
