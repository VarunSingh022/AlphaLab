"""NumPy behind AlphaLab's screening evaluator (ADR-0057, GAP-32).

:class:`NumPyScreening` implements
:class:`alphalab.research.screening.ScreeningEvaluator` with arrays: every
candidate and asset of a period in one operation, the periods in turn, since
each period's book is the last one's drifted by its returns. It applies the
accounting the core's :class:`~alphalab.research.screening.ReferenceScreening`
states, so its scores are the reference's to rounding:
:func:`~alphalab.research.screening.cross_check_screening` holds it there. It
reads the panel's and the candidates' row-major buffers in place, so no value
is converted from Python: on the reference screening workload it is about 22
times the reference's speed (``benchmarks/benchmark_screening.py``).

Its scores mint no identity, as every screening score's: a shortlist, never
evidence.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from alphalab.research.screening import (
    ScreeningCandidate,
    ScreeningPanel,
    ScreeningScore,
    validate_screening,
)
from alphalab_compute._version import __version__

__all__ = ["NumPyScreening"]


class NumPyScreening:
    """A :class:`~alphalab.research.screening.ScreeningEvaluator` computing with NumPy."""

    @property
    def name(self) -> str:
        """``alphalab-compute``'s version and NumPy's: whose arithmetic a score is."""

        return f"alphalab-compute {__version__} screening (NumPy {np.__version__})"

    def evaluate(
        self,
        panel: ScreeningPanel,
        candidates: Sequence[ScreeningCandidate],
        cost_rate: float,
        *,
        keep_returns: bool = False,
    ) -> tuple[ScreeningScore, ...]:
        """See :meth:`alphalab.research.screening.ScreeningEvaluator.evaluate`."""

        rate = validate_screening(panel, candidates, cost_rate)
        if not candidates:
            return ()
        periods, width = len(panel.returns), len(panel.assets)
        # The panel's and each candidate's buffer, read in place: no value is converted.
        period_returns = np.frombuffer(panel.buffer, dtype=np.float64).reshape(periods, width)
        weights = np.stack(
            [
                np.frombuffer(candidate.buffer, dtype=np.float64).reshape(periods, width)
                for candidate in candidates
            ]
        )
        count = len(candidates)
        drifted = np.zeros((count, width))
        returns = np.empty((count, periods))
        turnover = np.zeros(count)
        for t in range(periods):
            held = weights[:, t, :]
            traded = np.abs(held - drifted).sum(axis=1)
            r = held @ period_returns[t] - rate * traded
            returns[:, t] = r
            turnover += traded
            grown = 1.0 + r
            safe = np.where(grown != 0.0, grown, 1.0)
            drifted = np.where(
                (grown != 0.0)[:, None], held * (1.0 + period_returns[t]) / safe[:, None], 0.0
            )
        wealth = np.cumprod(1.0 + returns, axis=1)
        peak = np.maximum(np.maximum.accumulate(wealth, axis=1), 1.0)
        drawdown = np.maximum((1.0 - wealth / peak).max(axis=1), 0.0)
        mean = returns.mean(axis=1)
        volatility = returns.std(axis=1, ddof=1) if periods > 1 else None
        root = math.sqrt(panel.periods_per_year)
        scores = []
        for index, candidate in enumerate(candidates):
            vol = None if volatility is None else float(volatility[index])
            scores.append(
                ScreeningScore(
                    label=candidate.label,
                    growth=float(wealth[index, -1]),
                    mean=float(mean[index]),
                    volatility=vol,
                    sharpe=(float(mean[index]) / vol * root)
                    if vol is not None and vol > 0.0
                    else None,
                    max_drawdown=float(drawdown[index]),
                    turnover=float(turnover[index]),
                    costs=rate * float(turnover[index]),
                    returns=tuple(float(value) for value in returns[index])
                    if keep_returns
                    else None,
                )
            )
        return tuple(scores)
