"""SciPy behind AlphaLab's array backend (ADR-0057): it proposes, the core certifies.

:class:`SciPyBackend` implements :class:`alphalab.common.backend.ArrayBackend`.
Its one kernel, :meth:`SciPyBackend.linear_program`, hands a linear program to
HiGHS through :func:`scipy.optimize.linprog` and returns the optimum HiGHS
reaches, with a multiplier per row, as a
:class:`~alphalab.common.backend.LinearProposal`. The core then checks the
proposal with the certificate its own method must pass, and only a verified one
is an answer. An answer computed here mints no identity: it is HiGHS's
arithmetic on this host, not the core's.

The multipliers. SciPy reports, for each row it was given, how much the optimal
objective changes per unit of the row's right-hand side: ``eqlin`` for the
equalities, ``ineqlin`` for the ``<=`` rows. AlphaLab's rows are ``=`` or
``>=``; a ``>=`` row is handed over negated, as ``-a'x <= -b``, so its
multiplier is the negation of what SciPy reports for it. Signs only decide
whether the bound the multipliers prove is tight: a wrong one fails the
certificate rather than passing it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import scipy
from scipy.optimize import linprog
from scipy.sparse import csr_array

from alphalab.common.backend import LinearProposal
from alphalab_compute._version import __version__

__all__ = ["SciPyBackend"]


def _sparse(
    rows: Sequence[Sequence[tuple[int, float]]], sign: float, width: int
) -> csr_array | None:
    """``rows`` as a compressed sparse matrix of ``width`` columns, each entry times ``sign``."""

    if not rows:
        return None
    indptr = [0]
    indices: list[int] = []
    data: list[float] = []
    for row in rows:
        for column, value in row:
            indices.append(column)
            data.append(sign * value)
        indptr.append(len(indices))
    return csr_array(
        (np.asarray(data, dtype=np.float64), np.asarray(indices), np.asarray(indptr)),
        shape=(len(rows), width),
    )


class SciPyBackend:
    """An :class:`~alphalab.common.backend.ArrayBackend` computing with SciPy and NumPy.

    Pass one where a call takes ``backend``:
    ``construct(problem, backend=SciPyBackend())``. Its answers are certified
    by the core and mint no identity (ADR-0057).
    """

    @property
    def name(self) -> str:
        """``alphalab-compute``'s version and SciPy's and NumPy's: whose arithmetic an answer is."""

        return (
            f"alphalab-compute {__version__} "
            f"(SciPy {scipy.__version__} HiGHS, NumPy {np.__version__})"
        )

    def linear_program(
        self,
        costs: Sequence[float],
        rows: Sequence[Sequence[tuple[int, float]]],
        bounds: Sequence[float],
        equalities: Sequence[bool],
        lower: Sequence[float],
        upper: Sequence[float],
    ) -> LinearProposal | None:
        """HiGHS's optimum of the program, with a multiplier per row; ``None`` without one.

        See :meth:`alphalab.common.backend.ArrayBackend.linear_program`.
        """

        width = len(costs)
        equal_rows: list[Sequence[tuple[int, float]]] = []
        equal_bounds: list[float] = []
        equal_at: list[int] = []
        upper_rows: list[Sequence[tuple[int, float]]] = []
        upper_bounds: list[float] = []
        upper_at: list[int] = []
        for index, (row, bound, equality) in enumerate(zip(rows, bounds, equalities, strict=True)):
            if equality:
                equal_rows.append(row)
                equal_bounds.append(bound)
                equal_at.append(index)
            else:
                # a'x >= b, handed over as -a'x <= -b.
                upper_rows.append(row)
                upper_bounds.append(-bound)
                upper_at.append(index)
        result: Any = linprog(
            np.asarray(costs, dtype=np.float64),
            A_ub=_sparse(upper_rows, -1.0, width),
            b_ub=np.asarray(upper_bounds, dtype=np.float64) if upper_rows else None,
            A_eq=_sparse(equal_rows, 1.0, width),
            b_eq=np.asarray(equal_bounds, dtype=np.float64) if equal_rows else None,
            bounds=np.column_stack(
                [np.asarray(lower, dtype=np.float64), np.asarray(upper, dtype=np.float64)]
            ),
            method="highs",
        )
        if result.status != 0 or result.x is None:
            return None
        multipliers = [0.0] * len(rows)
        for position, index in enumerate(equal_at):
            multipliers[index] = float(result.eqlin.marginals[position])
        for position, index in enumerate(upper_at):
            multipliers[index] = -float(result.ineqlin.marginals[position])
        return LinearProposal(tuple(float(value) for value in result.x), tuple(multipliers))
