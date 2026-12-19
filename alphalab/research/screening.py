"""Screening: many weightings of one panel, scored quickly and non-canonically (v4.3, GAP-32).

A backtest through the canonical engine is the evidence a strategy is judged
on, and it is built to be exact rather than fast: every order, fill, cost and
event of a run is recorded and covered by its identity. Screening asks the
cheaper question first. Over a panel of asset returns, how would each of many
candidate weightings have done? A researcher screens a large space -- every
lookback of a signal, every rebalancing band -- and backtests the few worth it.

Screening is non-canonical (ADR-0057; ADR-0032's B9, extended outside the
core): a score mints no identity, records nothing and enters no run. It is a
shortlist, never evidence.

The accounting
--------------
A panel holds each asset's simple return over each period. A candidate holds,
for each period, the weights it is set to at the period's start, as fractions
of the wealth before that start's trades; what the weights leave is cash, which
earns nothing. At the start of period ``t`` the book holds the last period's
weights drifted by its returns -- nothing, before the first period::

    drifted[t][j] = w[t - 1][j] * (1 + R[t - 1][j]) / (1 + r[t - 1])

Trading to ``w[t]`` costs ``cost_rate`` times the turnover
``sum_j |w[t][j] - drifted[t][j]|``, paid from cash, and the period returns::

    r[t] = sum_j w[t][j] * R[t][j] - cost_rate * turnover[t]

That is the canonical engine's accounting of a book trading to those weights
at each period's opening prices and paying a fee proportional to what it
trades: given the holdings a run held, screening reproduces the run's wealth
(``tests/integration/test_screening_agrees_with_the_event_path.py``).

Evaluators
----------
A panel's returns and a candidate's weights are also held as one row-major
``array('d')`` each (:attr:`ScreeningPanel.buffer`,
:attr:`ScreeningCandidate.buffer`), built as they are checked: an evaluator
computing with arrays reads them there, without converting each value.

:class:`ScreeningEvaluator` is the protocol. :class:`ReferenceScreening` is the
core's own, in pure Python, and it is the reference. ``alphalab-compute``
implements one with NumPy for spaces too large for it; :func:`cross_check_screening`
holds any evaluator to the reference, within a stated tolerance.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain
from typing import Final, Protocol

from alphalab.common.statistics import sample_variance
from alphalab.research.exceptions import ResearchError, ResearchValidationError

__all__ = [
    "REFERENCE_SCREENING",
    "ReferenceScreening",
    "ScreeningCandidate",
    "ScreeningDisagreementError",
    "ScreeningEvaluator",
    "ScreeningPanel",
    "ScreeningScore",
    "cross_check_screening",
    "validate_screening",
]


class ScreeningDisagreementError(ResearchError):
    """Raised when an evaluator's scores and the reference's disagree beyond the tolerance."""


def _real(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ResearchValidationError(f"{what} must be a real number, got {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise ResearchValidationError(f"{what} is {number!r}; it must be finite.")
    return number


def _table(rows: Sequence[Sequence[float]], width: int, what: str) -> tuple[tuple[float, ...], ...]:
    checked: list[tuple[float, ...]] = []
    for index, row in enumerate(rows):
        if len(row) != width:
            raise ResearchValidationError(
                f"{what}'s period {index} has {len(row)} values for {width} assets."
            )
        checked.append(tuple(_real(value, f"{what}[{index}][{k}]") for k, value in enumerate(row)))
    return tuple(checked)


@dataclass(frozen=True)
class ScreeningPanel:
    """Each asset's simple return over each period: what candidates are scored on.

    Attributes:
        assets: The assets, in the order every row lists them. Unique.
        returns: One row per period, one simple return per asset: the asset's
            price at the period's end over its price at its start, less one.
            Above ``-1``.
        periods_per_year: How many periods a year holds, to annualise the
            Sharpe ratio. Stated, never assumed: 252 for trading days is a
            convention, not a fact of the data.

    Raises:
        ResearchValidationError: If an asset is repeated or blank, the panel
            has no period, a row is the wrong length, a return is not finite or
            not above ``-1``, or ``periods_per_year`` is not positive.
    """

    assets: tuple[str, ...]
    returns: tuple[tuple[float, ...], ...]
    periods_per_year: float

    def __post_init__(self) -> None:
        assets = tuple(self.assets)
        if not assets or any(not isinstance(a, str) or not a.strip() for a in assets):
            raise ResearchValidationError("A panel names at least one asset, none blank.")
        if len(set(assets)) != len(assets):
            raise ResearchValidationError("A panel names each asset once.")
        if not self.returns:
            raise ResearchValidationError("A panel holds at least one period.")
        returns = _table(self.returns, len(assets), "ScreeningPanel.returns")
        for index, row in enumerate(returns):
            for k, value in enumerate(row):
                if value <= -1.0:
                    raise ResearchValidationError(
                        f"ScreeningPanel.returns[{index}][{k}] is {value!r}: a price cannot "
                        "fall by all of itself or more."
                    )
        periods = _real(self.periods_per_year, "ScreeningPanel.periods_per_year")
        if periods <= 0.0:
            raise ResearchValidationError(
                f"ScreeningPanel.periods_per_year is {periods!r}; it must be positive."
            )
        object.__setattr__(self, "assets", assets)
        object.__setattr__(self, "returns", returns)
        object.__setattr__(self, "periods_per_year", periods)
        object.__setattr__(self, "_buffer", array("d", chain.from_iterable(returns)))

    @property
    def buffer(self) -> array[float]:
        """The returns as one row-major array of doubles, periods by assets (v4.3).

        Not a field: it is :attr:`returns` again, laid out for an evaluator
        that reads memory rather than Python objects.
        """

        buffer: array[float] = self.__dict__["_buffer"]
        return buffer


@dataclass(frozen=True)
class ScreeningCandidate:
    """One weighting to score: its label, and its weights in each period of a panel.

    Attributes:
        label: What the candidate is, to its researcher: ``"lookback=20"``.
        weights: One row per period, one weight per asset in the panel's order:
            the fraction of the wealth before the period's trades held in the
            asset over the period. Negative is short; what the weights leave is
            cash.

    Raises:
        ResearchValidationError: If the label is blank or a weight not finite.
    """

    label: str
    weights: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ResearchValidationError("A screening candidate is labelled.")
        width = len(self.weights[0]) if self.weights else 0
        weights = _table(self.weights, width, f"candidate {self.label!r}'s weights")
        object.__setattr__(self, "weights", weights)
        object.__setattr__(self, "_buffer", array("d", chain.from_iterable(weights)))

    @property
    def buffer(self) -> array[float]:
        """The weights as one row-major array of doubles, periods by assets (v4.3).

        Not a field: it is :attr:`weights` again, laid out for an evaluator
        that reads memory rather than Python objects.
        """

        buffer: array[float] = self.__dict__["_buffer"]
        return buffer


@dataclass(frozen=True, slots=True)
class ScreeningScore:
    """How one candidate did over a panel.

    Attributes:
        label: The candidate's label.
        growth: The wealth one unit grows to: the product of ``1 + r`` over the
            periods.
        mean: The period returns' arithmetic mean.
        volatility: Their sample standard deviation (``n - 1``), or ``None``
            over a single period.
        sharpe: ``mean / volatility`` times the square root of the panel's
            periods per year, or ``None`` without a positive volatility.
        max_drawdown: The largest fall of wealth from a peak before it, as a
            fraction of that peak, the starting wealth of one a peak.
        turnover: The total traded: the sum over periods of
            ``sum_j |w[t][j] - drifted[t][j]|``.
        costs: The total charged: ``cost_rate`` times the turnover.
        returns: Each period's return, when asked for; ``None`` otherwise.
    """

    label: str
    growth: float
    mean: float
    volatility: float | None
    sharpe: float | None
    max_drawdown: float
    turnover: float
    costs: float
    returns: tuple[float, ...] | None = None


class ScreeningEvaluator(Protocol):
    """Scores candidates over a panel: the core's reference, or an optional distribution's.

    Its scores mint no identity (ADR-0057). An evaluator other than the
    reference is held to it by :func:`cross_check_screening`.
    """

    @property
    def name(self) -> str:
        """Who computes: the evaluator and what it computes with, with versions."""
        ...

    def evaluate(
        self,
        panel: ScreeningPanel,
        candidates: Sequence[ScreeningCandidate],
        cost_rate: float,
        *,
        keep_returns: bool = False,
    ) -> tuple[ScreeningScore, ...]:
        """One score per candidate, in order. ``keep_returns`` keeps each period's return.

        Raises:
            ResearchValidationError: If a candidate's weights do not match the
                panel -- a period or an asset missing -- or ``cost_rate`` is not
                a finite non-negative number.
        """
        ...


def validate_screening(
    panel: ScreeningPanel, candidates: Sequence[ScreeningCandidate], cost_rate: float
) -> float:
    """``cost_rate``, once every candidate is shown to fit ``panel``; a refusal otherwise.

    The check every evaluator makes before scoring, so each refuses the same
    inputs alike.

    Raises:
        ResearchValidationError: As :meth:`ScreeningEvaluator.evaluate` says.
    """

    rate = _real(cost_rate, "cost_rate")
    if rate < 0.0:
        raise ResearchValidationError(f"cost_rate is {rate!r}; a cost is not negative.")
    periods, width = len(panel.returns), len(panel.assets)
    for candidate in candidates:
        if not isinstance(candidate, ScreeningCandidate):
            raise ResearchValidationError(f"{candidate!r} is not a ScreeningCandidate.")
        if len(candidate.weights) != periods or any(len(row) != width for row in candidate.weights):
            raise ResearchValidationError(
                f"Candidate {candidate.label!r} holds {len(candidate.weights)} periods of "
                f"weights for a panel of {periods} periods and {width} assets."
            )
    return rate


class ReferenceScreening:
    """The core's screening evaluator, in pure Python: the reference every other is held to."""

    @property
    def name(self) -> str:
        """``alphalab``'s reference screening."""

        return "alphalab reference screening"

    def evaluate(
        self,
        panel: ScreeningPanel,
        candidates: Sequence[ScreeningCandidate],
        cost_rate: float,
        *,
        keep_returns: bool = False,
    ) -> tuple[ScreeningScore, ...]:
        """See :meth:`ScreeningEvaluator.evaluate` and the module's accounting."""

        rate = validate_screening(panel, candidates, cost_rate)
        return tuple(
            _score(panel, candidate, rate, keep_returns=keep_returns) for candidate in candidates
        )


#: The core's reference evaluator.
REFERENCE_SCREENING: Final = ReferenceScreening()


def _score(
    panel: ScreeningPanel, candidate: ScreeningCandidate, rate: float, *, keep_returns: bool
) -> ScreeningScore:
    width = len(panel.assets)
    drifted = [0.0] * width
    returns: list[float] = []
    total_turnover: list[float] = []
    wealth = peak = 1.0
    deepest = 0.0
    for weights, period in zip(candidate.weights, panel.returns, strict=True):
        turnover = math.fsum(abs(w - d) for w, d in zip(weights, drifted, strict=True))
        gross = math.fsum(w * r for w, r in zip(weights, period, strict=True))
        r = gross - rate * turnover
        returns.append(r)
        total_turnover.append(turnover)
        grown = 1.0 + r
        # The weights drifted by the period's returns: next period's book before it trades.
        drifted = (
            [w * (1.0 + ret) / grown for w, ret in zip(weights, period, strict=True)]
            if grown != 0.0
            else [0.0] * width
        )
        wealth *= grown
        peak = max(peak, wealth)
        deepest = max(deepest, 1.0 - wealth / peak) if peak > 0.0 else deepest
    count = len(returns)
    mean = math.fsum(returns) / count
    volatility: float | None = None
    sharpe: float | None = None
    if count > 1:
        volatility = math.sqrt(sample_variance(returns))
        if volatility > 0.0:
            sharpe = mean / volatility * math.sqrt(panel.periods_per_year)
    turnover = math.fsum(total_turnover)
    return ScreeningScore(
        label=candidate.label,
        growth=wealth,
        mean=mean,
        volatility=volatility,
        sharpe=sharpe,
        max_drawdown=deepest,
        turnover=turnover,
        costs=rate * turnover,
        returns=tuple(returns) if keep_returns else None,
    )


_COMPARED: Final = ("growth", "mean", "volatility", "sharpe", "max_drawdown", "turnover", "costs")


def cross_check_screening(
    evaluator: ScreeningEvaluator,
    panel: ScreeningPanel,
    candidates: Sequence[ScreeningCandidate],
    cost_rate: float,
    *,
    tolerance: float,
) -> tuple[ScreeningScore, ...]:
    """The reference's scores, once ``evaluator``'s agree with them within ``tolerance``.

    Each figure of each score is compared: two agree when they differ by at most
    ``tolerance * (1 + |reference|)``, and an absent figure agrees only with an
    absent one. The reference scores the whole space too, so this costs what the
    reference costs: it holds an evaluator to the core on a space the researcher
    chooses, before trusting it on the large one.

    Raises:
        ResearchValidationError: If ``tolerance`` is not a positive finite number,
            or the inputs are refused as :meth:`ScreeningEvaluator.evaluate` refuses them.
        ScreeningDisagreementError: Naming the candidate and the figure where they
            first disagree, or a different number of scores or labels.
    """

    limit = _real(tolerance, "tolerance")
    if limit <= 0.0:
        raise ResearchValidationError(f"tolerance is {limit!r}; it must be positive.")
    reference = REFERENCE_SCREENING.evaluate(panel, candidates, cost_rate)
    theirs = evaluator.evaluate(panel, candidates, cost_rate)
    if len(theirs) != len(reference):
        raise ScreeningDisagreementError(
            f"{evaluator.name} gave {len(theirs)} scores for {len(reference)} candidates."
        )
    for ours, other in zip(reference, theirs, strict=True):
        if other.label != ours.label:
            raise ScreeningDisagreementError(
                f"{evaluator.name} scored {other.label!r} where the reference scored "
                f"{ours.label!r}."
            )
        for figure in _COMPARED:
            mine, yours = getattr(ours, figure), getattr(other, figure)
            if mine is None or yours is None:
                if mine is not yours:
                    raise ScreeningDisagreementError(
                        f"{evaluator.name}'s {figure} of {ours.label!r} is {yours!r}; the "
                        f"reference's is {mine!r}."
                    )
                continue
            if abs(yours - mine) > limit * (1.0 + abs(mine)):
                raise ScreeningDisagreementError(
                    f"{evaluator.name}'s {figure} of {ours.label!r} is {yours!r}; the "
                    f"reference's is {mine!r}, beyond the tolerance {limit!r}."
                )
    return reference
