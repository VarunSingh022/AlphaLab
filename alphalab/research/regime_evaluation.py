"""A backtest's returns read regime by regime, declared or estimated (v4.3, ADR-0078).

:func:`regime_conditioned_evaluation` conditions a return series -- a captured
backtest's, say, ``returns[i]`` the period ``(instants[i], instants[i + 1]]`` --
on regime labels by instant. Each period is read in the regime its start instant
carries: the state the period began in. A period whose start has no label is
counted apart and enters no regime, as
:func:`~alphalab.research.signals.conditional_diagnostics` excludes an unnamed
instant: a category nobody defined is not a finding about it.

Per regime the report holds its periods and share, its compounded return, its
annualised mean, volatility and Sharpe ratio (:mod:`alphalab.research.metrics`,
with the year and the risk-free rate declared), the maximum drawdown of its own
compounded returns in order, and its hit rate. A ``report_id`` digests the series,
the labels and the choices.

Labels
------
Declared regimes give their labels through
:meth:`~alphalab.research.regimes.RegimeSeries.labels_by_instant`. An estimated
fit (:mod:`alphalab.econometrics.regimes`, ADR-0075) gives them through
:func:`labels_from_fit`, whose decoding is named, never assumed:

* :attr:`Decoding.FILTERED` -- each instant's most probable state given what was
  known by then: point in time.
* :attr:`Decoding.VITERBI` -- the single most likely path given the whole sample:
  ex post, the better description and the worse signal.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

from alphalab.common.instant import kept_instant, with_instants_written
from alphalab.econometrics.regimes import RegimeFit
from alphalab.research.exceptions import ResearchValidationError
from alphalab.research.metrics import (
    calculate_max_drawdown,
    calculate_sharpe,
    calculate_volatility,
)

__all__ = [
    "REGIME_REPORT_SCHEME",
    "Decoding",
    "RegimeConditionedReport",
    "RegimeEvaluation",
    "labels_from_fit",
    "regime_conditioned_evaluation",
]

#: The scheme a regime-conditioned report's identity is a digest under.
REGIME_REPORT_SCHEME: Final = "alphalab-regime-report-v1"


class Decoding(Enum):
    """How an estimated fit's states become one label per instant."""

    #: The most probable state given the past: ``argmax_k P(S_t = k | y_1 .. y_t)``.
    FILTERED = "filtered"
    #: The most likely path given the whole sample, by Viterbi's algorithm.
    VITERBI = "viterbi"


def _most_probable(row: Sequence[float]) -> int:
    """The index of the largest probability, the lowest index on a tie."""

    best = 0
    for state, probability in enumerate(row):
        if probability > row[best]:
            best = state
    return best


def labels_from_fit(
    fit: RegimeFit, instants: Sequence[float], names: Sequence[str], decoding: Decoding
) -> dict[float, str]:
    """Each instant's regime from ``fit``: the fit's state ``k`` is named ``names[k - 1]``.

    A tie between filtered probabilities goes to the lower state.

    Raises:
        ResearchValidationError: If ``instants`` are not one ascending finite
            instant per observation the fit holds, ``names`` are not one unique
            name per state, or ``decoding`` is not a :class:`Decoding`.
    """

    if not isinstance(fit, RegimeFit):
        raise ResearchValidationError(f"Labels come from a RegimeFit, got {fit!r}.")
    if not isinstance(decoding, Decoding):
        raise ResearchValidationError(f"A decoding is a Decoding, got {decoding!r}.")
    stamps = [kept_instant(instant) for instant in instants]
    if len(stamps) != len(fit.filtered):
        raise ResearchValidationError(
            f"The fit holds {len(fit.filtered)} observations; {len(stamps)} instants were given."
        )
    if any(not math.isfinite(t) for t in stamps) or any(
        b <= a for a, b in itertools.pairwise(stamps)
    ):
        raise ResearchValidationError("A fit's instants are finite and strictly ascending.")
    labels = list(names)
    if (
        len(labels) != fit.states
        or len(set(labels)) != len(labels)
        or not all(isinstance(name, str) and name for name in labels)
    ):
        raise ResearchValidationError(
            f"A fit of {fit.states} states names each once; got {labels!r}."
        )
    if decoding is Decoding.FILTERED:
        states = [_most_probable(row) for row in fit.filtered]
    else:
        states = [state - 1 for state in fit.path]
    return {stamp: labels[state] for stamp, state in zip(stamps, states, strict=True)}


@dataclass(frozen=True, slots=True)
class RegimeEvaluation:
    """What one regime held of a return series.

    Attributes:
        label: The regime.
        periods: Periods that began in it.
        share: Its share of the labelled periods.
        compounded: Its returns compounded: ``prod(1 + r) - 1``.
        mean: Its mean return, annualised.
        volatility: Its returns' annualised standard deviation, ``None`` with
            fewer than two.
        sharpe: Its annualised Sharpe ratio, ``None`` with fewer than two.
        max_drawdown: The largest fall of its own compounded returns, in
            order, from their running peak.
        hit_rate: The share of its returns above zero.
    """

    label: str
    periods: int
    share: float
    compounded: float
    mean: float
    volatility: float | None
    sharpe: float | None
    max_drawdown: float
    hit_rate: float


@dataclass(frozen=True, slots=True)
class RegimeConditionedReport:
    """A return series read regime by regime.

    Attributes:
        periods: Periods conditioned on a regime.
        unlabelled: Periods whose start carried no label, in no regime.
        periods_per_year: The year the annualised figures use.
        risk_free_rate: The annual rate the Sharpe ratios are excess over.
        regimes: One entry per regime, sorted by label.
        report_id: SHA-256 of the series, the labels and the choices.
    """

    periods: int
    unlabelled: int
    periods_per_year: int
    risk_free_rate: float
    regimes: tuple[RegimeEvaluation, ...]
    report_id: str


def regime_conditioned_evaluation(
    instants: Sequence[float],
    returns: Sequence[float],
    labels: Mapping[float, str],
    *,
    periods_per_year: int,
    risk_free_rate: float,
) -> RegimeConditionedReport:
    """Read ``returns`` regime by regime: each period in the regime its start instant carries.

    Raises:
        ResearchValidationError: If there is not one return per period between
            consecutive instants, an instant or a return is not finite, the
            instants do not ascend, a label is not text, the year or the rate is
            not valid, or no period begins at a labelled instant.
    """

    stamps = [kept_instant(instant) for instant in instants]
    series = [float(value) for value in returns]
    if len(series) != len(stamps) - 1:
        raise ResearchValidationError(
            f"{len(stamps)} instants hold {len(stamps) - 1} returns, got {len(series)}."
        )
    if any(not math.isfinite(v) for v in (*stamps, *series)):
        raise ResearchValidationError("Instants and returns are finite.")
    if any(b <= a for a, b in itertools.pairwise(stamps)):
        raise ResearchValidationError("A series' instants ascend strictly.")
    if not all(isinstance(label, str) and label for label in labels.values()):
        raise ResearchValidationError("A regime's label is text.")
    if (
        isinstance(periods_per_year, bool)
        or not isinstance(periods_per_year, int)
        or periods_per_year < 1
    ):
        raise ResearchValidationError(
            f"periods_per_year is a positive integer, got {periods_per_year!r}."
        )
    if not math.isfinite(risk_free_rate):
        raise ResearchValidationError(f"risk_free_rate is finite, got {risk_free_rate!r}.")
    by_label: dict[str, list[float]] = {}
    unlabelled = 0
    for start, value in zip(stamps, series, strict=False):
        label = labels.get(start)
        if label is None:
            unlabelled += 1
        else:
            by_label.setdefault(label, []).append(value)
    if not by_label:
        raise ResearchValidationError(
            f"None of the {len(series)} periods begins at a labelled instant."
        )
    total = sum(len(sample) for sample in by_label.values())
    regimes = []
    for label in sorted(by_label):
        sample = by_label[label]
        several = len(sample) >= 2
        regimes.append(
            RegimeEvaluation(
                label=label,
                periods=len(sample),
                share=len(sample) / total,
                compounded=math.prod(1.0 + value for value in sample) - 1.0,
                mean=math.fsum(sample) / len(sample) * periods_per_year,
                volatility=calculate_volatility(sample, periods_per_year) if several else None,
                sharpe=calculate_sharpe(sample, periods_per_year, risk_free_rate)
                if several
                else None,
                max_drawdown=calculate_max_drawdown(sample),
                hit_rate=sum(1 for value in sample if value > 0.0) / len(sample),
            )
        )
    present = set(stamps)
    identity = json.dumps(
        {
            "instants": with_instants_written(stamps),
            "labels": with_instants_written(
                sorted([stamp, label] for stamp, label in labels.items() if stamp in present)
            ),
            "periods_per_year": periods_per_year,
            "returns": series,
            "risk_free_rate": float(risk_free_rate),
            "scheme": REGIME_REPORT_SCHEME,
        },
        separators=(",", ":"),
        allow_nan=False,
    )
    return RegimeConditionedReport(
        periods=total,
        unlabelled=unlabelled,
        periods_per_year=periods_per_year,
        risk_free_rate=float(risk_free_rate),
        regimes=tuple(regimes),
        report_id=hashlib.sha256(identity.encode("utf-8")).hexdigest(),
    )
