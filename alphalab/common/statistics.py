"""Deterministic statistics, and the tie and sample rules they follow.

Every number v3.2's research layer reports -- an information coefficient, a
z-score, a quantile bucket, a neutralization residual -- rests on one of the
functions here. They live in :mod:`alphalab.common` for the reason
:mod:`alphalab.common.point_in_time` does: the arithmetic has no domain in it,
and two packages need it. ``alphalab.factor_library`` computes cross-sectional
statistics over a panel, ``alphalab.research`` computes them over a signal and
its forward returns, and a correlation that meant two slightly different things
in those two places would make a diagnostic incomparable with the factor it was
measured on.

This module was also the occasion to stop spelling sample variance four times.
Before v3.2 :func:`~alphalab.analytics.returns.annualized_volatility`,
:func:`~alphalab.analytics.rolling.rolling_volatility` and
:func:`~alphalab.research.metrics.calculate_volatility` each carried their own
copy of ``sum((x - mean) ** 2) / (n - 1)``. They now call :func:`sample_variance`,
which is the same expression in the same order and therefore the same float --
the three functions' published numbers are unchanged, and there is one place
left where the estimator could be got wrong.

An undefined statistic raises
-----------------------------

A correlation over one observation, a variance over one observation and a
z-score over a constant series are not zero; they are undefined. Every function
here refuses rather than returning a placeholder, because a placeholder is
indistinguishable from a real measurement once it has been rounded and put in a
table. Callers that must *report* insufficiency rather than fail -- which is
most of the research layer -- check the sample first and say so in their own
result. That is the division :mod:`alphalab.research.signals` and
:mod:`alphalab.factor_library.ic` both follow: the mathematics refuses, the
diagnostic explains.

A number that is not a number is refused
----------------------------------------

Every function here refuses ``nan`` and ``inf`` in its input, naming the
position. Until v3.10 they were accepted, and the result was worse than an
error: ``ranks([1, nan, 0.5, 2])`` returned ``(1, 2, 3, 4)`` -- a ranking that is
wrong and that changes with the input order, because ``nan`` compares false with
everything and a sort over it is not a sort. A mean, a variance or a correlation
propagated ``nan`` silently into whatever table it reached. A research series
with a missing value has to say what the missing value means before it is
measured; the statistics authority will not decide that for it.

Ties are a decision, not a detail
---------------------------------

Ranking is where a "deterministic" implementation usually is not. Two equal
values have no natural order, and a library that leaves the outcome to the
sort's stability makes a factor's ranks depend on the order its assets happened
to arrive in. :class:`RankMethod` names the four standard conventions and
:func:`ranks` implements each exactly, so a caller states which one they meant
and gets the same answer in any input order -- ``AVERAGE`` and ``ORDINAL`` are
both deterministic, and they are deterministically *different*.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from statistics import NormalDist

from alphalab.common.exceptions import AlphaLabValidationError

#: The smallest deviation whose square is still a *normal* float. Below it a
#: squared deviation is subnormal and carries a few significant bits at most,
#: so a correlation computed from it is wrong in its leading digits.
_SMALLEST_SQUARABLE = math.sqrt(sys.float_info.min)

_STANDARD_NORMAL = NormalDist()
_SQRT2 = math.sqrt(2.0)

__all__ = [
    "LinearFit",
    "RankMethod",
    "StandardizedMoments",
    "TieBreak",
    "bucket_index",
    "compounded_max_drawdown",
    "linear_regression",
    "mean",
    "median",
    "newey_west_standard_error",
    "normal_cdf",
    "normal_quantile",
    "pearson_correlation",
    "percentile",
    "rank_correlation",
    "ranks",
    "sample_covariance",
    "sample_variance",
    "standard_deviation",
    "standardize",
    "standardized_moments",
    "winsorize",
]


class RankMethod(Enum):
    """How :func:`ranks` resolves a tie.

    ``AVERAGE`` is the convention Spearman's rank correlation is defined
    against and the default anywhere this repository ranks for a statistic.
    ``MIN`` ("competition ranking") and ``MAX`` are the two standard
    alternatives. ``ORDINAL`` breaks ties by the value's position in the input,
    which is deterministic but *order-dependent* by construction -- it is
    offered because a quantile bucketing sometimes needs every rank distinct,
    and it is never used for a correlation.
    """

    AVERAGE = auto()
    MIN = auto()
    MAX = auto()
    ORDINAL = auto()


class TieBreak(Enum):
    """Which end of a tie a bucketing sends the tied values to.

    Quantile bucketing over a series with repeated values cannot give every
    bucket an equal count, and which bucket a run of equal values lands in is a
    choice rather than a fact. Stating it is what makes two runs of the same
    study agree.
    """

    #: Tied values all take the lowest bucket their run spans.
    LOW = auto()
    #: Tied values all take the highest bucket their run spans.
    HIGH = auto()
    #: Tied values are split across the buckets their run spans, in input order.
    SPREAD = auto()


@dataclass(frozen=True, slots=True)
class LinearFit:
    """One ordinary least squares fit of ``y`` on a single ``x``.

    Attributes:
        slope: The fitted coefficient on ``x``.
        intercept: The fitted constant.
        r_squared: Share of ``y``'s variance the fit explains, in ``[0, 1]``;
            ``None`` when ``y`` is constant, which leaves it 0/0. Until v3.12 that
            case read ``0.0`` -- "explains none of it" -- when there was nothing
            to explain (ledger NUM-003).
        observations: How many pairs the fit was computed from.
        residuals: ``y - (intercept + slope * x)``, in input order. What
            beta neutralization keeps.
    """

    slope: float
    intercept: float
    r_squared: float | None
    observations: int
    residuals: tuple[float, ...]


def _require_finite(values: Sequence[float], what: str, name: str = "value") -> None:
    """Refuse ``nan`` and ``inf``, naming the first position that holds one."""

    if all(map(math.isfinite, values)):
        return
    for index, value in enumerate(values):
        if not math.isfinite(value):
            raise AlphaLabValidationError(
                f"{what} is undefined over a series holding {value!r} at {name}[{index}]. "
                "A missing or unbounded observation has to be resolved -- dropped, filled "
                "or refused -- by the caller, who knows what it means."
            )


def _require_pairs(xs: Sequence[float], ys: Sequence[float], what: str) -> int:
    if len(xs) != len(ys):
        raise AlphaLabValidationError(
            f"{what} needs one x for every y, got {len(xs)} and {len(ys)}. A pairing "
            "that has to be guessed is not a pairing."
        )
    if len(xs) < 2:
        raise AlphaLabValidationError(
            f"{what} is undefined over {len(xs)} observation(s); at least 2 are needed."
        )
    _require_finite(xs, what, "x")
    _require_finite(ys, what, "y")
    return len(xs)


def _average(values: Sequence[float]) -> float:
    """``sum(values) / len(values)``, and the same mean when the sum overflows.

    Every ordinary input takes the plain expression and gets the float it always
    got. When the running sum leaves the float range although every value is
    finite -- ``[1e308, 1e308]`` summed to infinity until v3.10 -- each term is
    divided first, which keeps every partial sum in range: ``k`` terms of at most
    ``max / n`` sum to at most ``max``.
    """

    count = len(values)
    result = sum(values) / count
    if math.isfinite(result):
        return result
    return sum(value / count for value in values)


def compounded_max_drawdown(returns: Sequence[float]) -> float:
    """The largest fall of the compounded path of ``returns`` from its running peak.

    As a fraction of that peak, from a path that starts at 1: ``0.0`` for an
    empty path or one that never falls. Until v3.13 the research metrics and the
    portfolio optimizer's metrics each held a copy of this loop under one public
    name (ledger API-001); both now export this one.

    Raises:
        AlphaLabValidationError: If a return is ``nan`` or infinite.
    """

    _require_finite(returns, "A drawdown")
    deepest = 0.0
    peak = 1.0
    current = 1.0
    for value in returns:
        current *= 1.0 + value
        if current > peak:
            peak = current
        fall = (peak - current) / peak
        if fall > deepest:
            deepest = fall
    return deepest


def mean(values: Sequence[float]) -> float:
    """The arithmetic mean.

    Raises:
        AlphaLabValidationError: If ``values`` is empty. The mean of nothing is
            not zero.
    """

    if not values:
        raise AlphaLabValidationError("The mean of an empty sequence is undefined.")
    _require_finite(values, "A mean")
    return _average(values)


def sample_variance(values: Sequence[float]) -> float:
    """The unbiased (``n - 1``) sample variance.

    The estimator this repository uses everywhere. The population form is not
    offered: mixing the two across a codebase produces numbers that differ by a
    factor of ``n / (n - 1)`` and agree closely enough to look like rounding.

    Raises:
        AlphaLabValidationError: If fewer than two values are given.
    """

    if len(values) < 2:
        raise AlphaLabValidationError(
            f"Sample variance is undefined over {len(values)} observation(s); "
            "at least 2 are needed."
        )
    _require_finite(values, "A sample variance")
    average = _average(values)
    try:
        variance = sum([d * d for d in [value - average for value in values]]) / (len(values) - 1)
    except OverflowError:
        variance = math.inf
    if not math.isfinite(variance):
        raise AlphaLabValidationError(
            f"The sample variance of these {len(values)} values exceeds the float range; "
            "rescale the series before measuring its dispersion."
        )
    return variance


def sample_covariance(xs: Sequence[float], ys: Sequence[float]) -> float:
    """The unbiased (``n - 1``) sample covariance of two equal-length series.

    The same estimator as :func:`sample_variance`, and deliberately built from
    the same expression in the same order, so that ``sample_covariance(x, x)``
    is exactly ``sample_variance(x)`` -- float-for-float, not merely close. A
    covariance matrix whose diagonal disagreed with the variances the rest of
    the repository reports would give a portfolio volatility that no position's
    own volatility could be reconciled against.

    Raises:
        AlphaLabValidationError: If the lengths differ or fewer than two pairs
            are given. A covariance over one observation is undefined, not zero.
    """

    count = _require_pairs(xs, ys, "A sample covariance")
    mean_x = _average(xs)
    mean_y = _average(ys)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / (count - 1)
    if not math.isfinite(covariance):
        raise AlphaLabValidationError(
            f"The sample covariance of these {count} pairs exceeds the float range; "
            "rescale the series before measuring how they move together."
        )
    return covariance


def standard_deviation(values: Sequence[float]) -> float:
    """The square root of :func:`sample_variance`.

    Raises:
        AlphaLabValidationError: If fewer than two values are given.
    """

    return math.sqrt(sample_variance(values))


@dataclass(frozen=True, slots=True)
class StandardizedMoments:
    """The third and fourth standardized moments of a sample.

    Attributes:
        skewness: ``sum(z**3) / n``, with ``z`` each value's deviation from the
            mean divided by the **sample** (``n - 1``) standard deviation.
        kurtosis: ``sum(z**4) / n`` on the same ``z``. *Not* excess kurtosis: a
            normal distribution has ``3``. Subtract three for the excess figure;
            the two are never mixed under one name here.
        observations: ``n``.
    """

    skewness: float
    kurtosis: float
    observations: int


def standardized_moments(values: Sequence[float]) -> StandardizedMoments:
    """Skewness and kurtosis, standardized by the repository's one dispersion.

    The moments are averaged over ``n`` and standardized by
    :func:`sample_variance`'s ``n - 1`` deviation, so they are consistent with
    every other dispersion figure AlphaLab reports. It is the estimator the
    Cornish-Fisher VaR in :mod:`alphalab.analytics.decomposition` has used since
    v3.5 -- moved here in v3.11 so that it and the probabilistic Sharpe ratio in
    :mod:`alphalab.research.sharpe_inference` are the same arithmetic rather
    than two estimators sharing a name.

    Raises:
        AlphaLabValidationError: If fewer than two values are given, any is not
            finite, or the series is constant -- a constant has no shape to
            measure, and a zero would read as "measured, and symmetric".
    """

    if len(values) < 2:
        raise AlphaLabValidationError(
            f"Standardized moments are undefined over {len(values)} observation(s); "
            "at least 2 are needed."
        )
    deviation = math.sqrt(sample_variance(values))
    if deviation == 0.0:
        raise AlphaLabValidationError(
            f"Standardized moments are undefined for a constant series of {len(values)} "
            "values: they divide by a dispersion of zero."
        )
    average = _average(values)
    count = len(values)
    standardized = [(value - average) / deviation for value in values]
    return StandardizedMoments(
        skewness=sum([z * z * z for z in standardized]) / count,
        kurtosis=sum([(z * z) * (z * z) for z in standardized]) / count,
        observations=count,
    )


def normal_cdf(x: float) -> float:
    """The standard normal cumulative distribution function.

    At and above 0 it is :meth:`statistics.NormalDist.cdf` from the standard
    library, ``(1 + erf(x / √2)) / 2``. Below 0 it is ``erfc(-x / √2) / 2``
    (v4.3, ledger NUM-017). One plus an ``erf`` near minus one keeps only the
    digits the difference leaves, so the standard library's form lost them in
    the lower tail. Its relative error was ``4e-11`` at ``-5``, two percent at
    ``-8``, and it returned 0 below about ``-8.3``, where ``Φ(-10)`` is
    ``7.6e-24``. ``erfc`` computes the small value directly. The upper half is
    unchanged, value for value.

    Raises:
        AlphaLabValidationError: If ``x`` is ``nan``.
    """

    if math.isnan(x):
        raise AlphaLabValidationError("The normal CDF of nan is undefined.")
    if x < 0.0:
        return 0.5 * math.erfc(-x / _SQRT2)
    return _STANDARD_NORMAL.cdf(x)


def normal_quantile(probability: float) -> float:
    """The inverse standard normal CDF, strictly inside ``(0, 1)``.

    :meth:`statistics.NormalDist.inv_cdf`, Wichura's AS241 to full double
    precision.

    Raises:
        AlphaLabValidationError: If ``probability`` is not strictly inside
            ``(0, 1)``, where the quantile is infinite rather than large.
    """

    if not 0.0 < probability < 1.0:
        raise AlphaLabValidationError(
            f"A normal quantile is defined strictly inside (0, 1); got {probability!r}."
        )
    return _STANDARD_NORMAL.inv_cdf(probability)


def newey_west_standard_error(values: Sequence[float], lag: int) -> float:
    """The standard error of the mean of an autocorrelated series (Newey-West 1987).

    The long-run variance is the Bartlett-weighted sum of autocovariances::

        S = g0 + 2 * sum_{j=1..L} (1 - j / (L + 1)) * gj,
        gj = (1/T) * sum_{t=j..T-1} (x_t - mean) (x_{t-j} - mean)

    and the standard error is ``sqrt(S / T)``. The Bartlett weights make ``S``
    non-negative by construction. ``lag=0`` is the ordinary standard error with
    the *population* (``1/T``) variance -- Newey and West's estimator, not the
    ``n - 1`` sample variance used everywhere else here; the two differ by
    ``sqrt((T - 1) / T)`` and the difference is stated rather than hidden by
    mixing them.

    The series is taken as regularly spaced: observation ``t - j`` is ``j``
    steps before ``t``. A series with gaps has a different lag structure, and
    this cannot see the gaps.

    Raises:
        AlphaLabValidationError: If ``lag`` is negative, the series has at most
            ``lag + 1`` values (the highest autocovariance would rest on one
            product), any value is not finite, the long-run variance leaves the
            float range, as the sample variance's would, or it is zero -- a
            series with no variation has no standard error to report.
    """

    if isinstance(lag, bool) or not isinstance(lag, int) or lag < 0:
        raise AlphaLabValidationError(f"A Newey-West lag is a non-negative integer, got {lag!r}.")
    count = len(values)
    if count <= lag + 1:
        raise AlphaLabValidationError(
            f"A Newey-West standard error at lag {lag} needs more than {lag + 1} observations; "
            f"{count} were given."
        )
    _require_finite(values, "A Newey-West standard error")
    average = _average(values)
    deviations = [value - average for value in values]
    try:
        long_run = math.fsum(d * d for d in deviations) / count
        for step in range(1, lag + 1):
            weight = 1.0 - step / (lag + 1)
            autocovariance = (
                math.fsum(deviations[t] * deviations[t - step] for t in range(step, count)) / count
            )
            long_run += 2.0 * weight * autocovariance
    except ValueError:
        # fsum met an overflowed product of each sign: -inf + inf (v4.4, W14).
        long_run = math.inf
    if not math.isfinite(long_run):
        raise AlphaLabValidationError(
            f"The long-run variance of these {count} values exceeds the float range; rescale "
            "the series before computing its standard error."
        )
    if not long_run > 0.0:
        raise AlphaLabValidationError(
            f"The long-run variance of these {count} values is {long_run!r}: a series with no "
            "variation has no standard error, and zero would read as infinite precision."
        )
    return math.sqrt(long_run / count)


def median(values: Sequence[float]) -> float:
    """The middle value, averaging the two middles for an even count.

    Raises:
        AlphaLabValidationError: If ``values`` is empty.
    """

    if not values:
        raise AlphaLabValidationError("The median of an empty sequence is undefined.")
    _require_finite(values, "A median")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    low, high = ordered[middle - 1], ordered[middle]
    halfway = (low + high) / 2.0
    # Two finite middles whose sum overflows still have a finite midpoint.
    return halfway if math.isfinite(halfway) else low / 2.0 + high / 2.0


def percentile(values: Sequence[float], fraction: float) -> float:
    """The linearly interpolated percentile at ``fraction`` in ``[0, 1]``.

    Interpolation is stated rather than assumed: ``fraction`` selects the
    position ``(n - 1) * fraction`` in the sorted values and the two
    neighbouring order statistics are blended. This is the ``numpy`` "linear"
    convention and the one a reader is most likely to expect, and naming it
    here is what stops a later change from silently moving every published
    quantile.

    Raises:
        AlphaLabValidationError: If ``values`` is empty or ``fraction`` is
            outside ``[0, 1]``.
    """

    if not values:
        raise AlphaLabValidationError("A percentile of an empty sequence is undefined.")
    if not 0.0 <= fraction <= 1.0:
        raise AlphaLabValidationError(f"fraction must lie in [0, 1], got {fraction!r}.")
    _require_finite(values, "A percentile")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    low, high = ordered[lower], ordered[upper]
    spread = high - low
    if math.isfinite(spread):
        return low + spread * weight
    # Neighbours of opposite sign near the float limit: their difference
    # overflows, and the blend of the two does not.
    return low * (1.0 - weight) + high * weight


def ranks(values: Sequence[float], method: RankMethod = RankMethod.AVERAGE) -> tuple[float, ...]:
    """Rank ``values`` from 1 (smallest) upward, resolving ties by ``method``.

    Returned in *input* order, so a rank can be read against the asset it
    belongs to without a second lookup.

    Raises:
        AlphaLabValidationError: If ``values`` is empty.
    """

    if not values:
        raise AlphaLabValidationError("Ranking an empty sequence is undefined.")
    _require_finite(values, "A ranking")

    order = sorted(range(len(values)), key=lambda index: (values[index], index))
    result = [0.0] * len(values)

    if method is RankMethod.ORDINAL:
        for position, index in enumerate(order):
            result[index] = float(position + 1)
        return tuple(result)

    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[stop]] == values[order[start]]:
            stop += 1
        if method is RankMethod.AVERAGE:
            assigned = (start + stop + 1) / 2.0
        elif method is RankMethod.MIN:
            assigned = float(start + 1)
        else:
            assigned = float(stop)
        for index in order[start:stop]:
            result[index] = assigned
        start = stop

    return tuple(result)


def pearson_correlation(xs: Sequence[float], ys: Sequence[float]) -> float:
    """The Pearson product-moment correlation of two equal-length series.

    The result lies in ``[-1, 1]``: it is clamped there, because a float
    rounding can put a perfect correlation a unit in the last place outside it,
    and a value outside the range is not a correlation.

    Series of extreme magnitude are handled rather than refused. Until v3.10 a
    series near ``1e-160`` raised ``ZeroDivisionError`` and one near ``1e160``
    ``OverflowError``, because the product of the two variances under- or
    overflowed. Correlation is scale-free, so such a series is correlated at
    its own scale instead; every ordinary input takes the unchanged expression
    and gets the unchanged float. "Extreme" includes a spread so small that its
    squared deviations are subnormal: they carry a few significant bits, and
    the correlation of ``1e-160 * [1, 2, 3, 4]`` against its partner came out
    ``0.71809`` instead of ``0.71818``.

    Raises:
        AlphaLabValidationError: If the lengths differ, if fewer than two pairs
            are given, if either holds ``nan`` or ``inf``, or if either series
            is constant -- a correlation with a constant is undefined, not zero,
            and reporting zero would read as "measured, and unrelated".
    """

    count = _require_pairs(xs, ys, "A Pearson correlation")
    result = _pearson(xs, ys, count)
    if result is None:
        # Extreme magnitude: correlate at the series' own scale.
        scale_x = max(abs(x) for x in xs)
        scale_y = max(abs(y) for y in ys)
        result = _pearson([x / scale_x for x in xs], [y / scale_y for y in ys], count)
    if result is None:
        raise AlphaLabValidationError(
            f"A Pearson correlation over these {count} observations is not representable "
            "in floating point even at the series' own scale."
        )
    return max(-1.0, min(1.0, result))


def _pearson(xs: Sequence[float], ys: Sequence[float], count: int) -> float | None:
    """The correlation, or ``None`` when the magnitudes defeat the plain expression."""

    try:
        mean_x = sum(xs) / count
        mean_y = sum(ys) / count
        covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
        variance_x = sum([d * d for d in [x - mean_x for x in xs]])
        variance_y = sum([d * d for d in [y - mean_y for y in ys]])
    except OverflowError:
        return None

    for figure in (mean_x, mean_y, covariance, variance_x, variance_y):
        if not math.isfinite(figure):
            return None

    for series, centre in ((xs, mean_x), (ys, mean_y)):
        spread = max(abs(value - centre) for value in series)
        if 0.0 < spread < _SMALLEST_SQUARABLE:
            return None  # the squared deviations are subnormal: rescale first

    if variance_x == 0.0 or variance_y == 0.0:
        series, name = (xs, "x") if variance_x == 0.0 else (ys, "y")
        if all(value == series[0] for value in series):
            raise AlphaLabValidationError(
                f"A Pearson correlation is undefined because {name} is constant over all "
                f"{count} observations. Zero would read as a measured absence of relationship."
            )
        return None  # the squared deviations underflowed; not a constant

    product = variance_x * variance_y
    if product == 0.0 or not math.isfinite(product):
        denominator = math.sqrt(variance_x) * math.sqrt(variance_y)
    else:
        denominator = math.sqrt(product)
    if denominator == 0.0 or not math.isfinite(denominator):
        return None
    return covariance / denominator


def rank_correlation(xs: Sequence[float], ys: Sequence[float]) -> float:
    """Spearman's rank correlation: :func:`pearson_correlation` of the ranks.

    Ties take :attr:`RankMethod.AVERAGE`, which is what makes this Spearman's
    coefficient rather than an approximation of it.

    Raises:
        AlphaLabValidationError: If the lengths differ, if fewer than two pairs
            are given, or if either series is constant *in rank* -- which
            happens exactly when all of its values are equal.
    """

    _require_pairs(xs, ys, "A rank correlation")
    return pearson_correlation(ranks(xs), ranks(ys))


def linear_regression(ys: Sequence[float], xs: Sequence[float]) -> LinearFit:
    """Fit ``y = intercept + slope * x`` by ordinary least squares.

    One regressor and an intercept, which is what beta neutralization and a
    market-exposure residualization need. Several regressors are
    :func:`alphalab.common.linalg.least_squares` (v3.11), which solves by QR
    and refuses an ill-conditioned design; this closed form stays because it is
    exact for the one-regressor case and every published beta was computed by
    it.

    Raises:
        AlphaLabValidationError: If the lengths differ, if fewer than two pairs
            are given, or if ``xs`` is constant, which leaves the slope
            undetermined.
    """

    count = _require_pairs(xs, ys, "A linear regression")
    beyond_range = AlphaLabValidationError(
        f"A linear regression over these {count} observations leaves the float range; "
        "rescale the series before fitting. Until v3.10 the fit raised a bare "
        "OverflowError or came back holding infinities and nan."
    )
    try:
        mean_x = _average(xs)
        mean_y = _average(ys)

        variance_x = sum([d * d for d in [x - mean_x for x in xs]])
        if variance_x == 0.0:
            raise AlphaLabValidationError(
                f"A linear regression is undetermined because x is constant over all {count} "
                "observations; every slope fits equally well."
            )

        covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
        slope = covariance / variance_x
        intercept = mean_y - slope * mean_x
        residuals = tuple(y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True))

        total = sum([d * d for d in [y - mean_y for y in ys]])
        explained = None if total == 0.0 else 1.0 - sum([r * r for r in residuals]) / total
    except OverflowError:
        raise beyond_range from None

    checked = (
        (slope, intercept, *residuals)
        if explained is None
        else (slope, intercept, explained, *residuals)
    )
    if not all(map(math.isfinite, checked)):
        raise beyond_range

    return LinearFit(
        slope=slope,
        intercept=intercept,
        r_squared=explained,
        observations=count,
        residuals=residuals,
    )


def standardize(values: Sequence[float]) -> tuple[float, ...]:
    """Z-score ``values`` against their own mean and sample standard deviation.

    Raises:
        AlphaLabValidationError: If fewer than two values are given, or if they
            are all equal -- a constant series has no scale to standardize
            against, and returning zeros would claim every observation sat
            exactly at a mean that means nothing.
    """

    deviation = standard_deviation(values)  # refuses nan and inf
    if deviation == 0.0:
        raise AlphaLabValidationError(
            f"Cannot standardize {len(values)} identical values: the series has no "
            "dispersion, so a z-score has no scale."
        )
    average = _average(values)
    return tuple((value - average) / deviation for value in values)


def winsorize(values: Sequence[float], lower: float, upper: float) -> tuple[float, ...]:
    """Clip ``values`` to the ``lower`` and ``upper`` percentiles of themselves.

    Clipping, never dropping: the returned tuple is the same length and in the
    same order, so a winsorized factor still lines up with its assets.

    Raises:
        AlphaLabValidationError: If ``values`` is empty, if either fraction is
            outside ``[0, 1]``, or if ``lower`` exceeds ``upper``.
    """

    if lower > upper:
        raise AlphaLabValidationError(
            f"winsorize lower={lower!r} is above upper={upper!r}; the bounds are crossed."
        )
    low = percentile(values, lower)
    high = percentile(values, upper)
    return tuple(min(max(value, low), high) for value in values)


def bucket_index(
    values: Sequence[float], buckets: int, tie_break: TieBreak = TieBreak.LOW
) -> tuple[int, ...]:
    """Assign each value to one of ``buckets`` quantile buckets, 0 being lowest.

    Returned in input order. Bucketing is done on :func:`ranks` rather than on
    the values, so it is invariant to any monotone transform of the factor --
    which is the property a quantile study is asking for.

    ``tie_break`` decides where a run of equal values goes; see
    :class:`TieBreak`. With :attr:`TieBreak.SPREAD` the tied run is split in
    input order, so the bucket counts stay even and the assignment still
    reproduces exactly.

    Raises:
        AlphaLabValidationError: If ``values`` is empty, if ``buckets`` is below
            1, or if there are fewer values than buckets -- a bucketing that
            leaves buckets empty reports quantiles nothing was measured in.
    """

    if buckets < 1:
        raise AlphaLabValidationError(f"buckets must be at least 1, got {buckets}.")
    if not values:
        raise AlphaLabValidationError("Bucketing an empty sequence is undefined.")
    if len(values) < buckets:
        raise AlphaLabValidationError(
            f"Cannot sort {len(values)} value(s) into {buckets} buckets: at least "
            f"{buckets} are needed for every bucket to hold something."
        )

    count = len(values)

    if tie_break is TieBreak.SPREAD:
        ordinal = ranks(values, RankMethod.ORDINAL)
        return tuple(min(buckets - 1, int((rank - 1) * buckets // count)) for rank in ordinal)

    method = RankMethod.MIN if tie_break is TieBreak.LOW else RankMethod.MAX
    tied = ranks(values, method)
    return tuple(min(buckets - 1, int((rank - 1) * buckets // count)) for rank in tied)
