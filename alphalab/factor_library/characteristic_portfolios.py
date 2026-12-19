"""Characteristic-sorted portfolios: what each quantile of a characteristic returned (v4.3, WS-25).

At each instant the assets are sorted by a characteristic into ``buckets``
quantile portfolios, bucket 0 the lowest, by
:func:`~alphalab.common.statistics.bucket_index` -- the sort
:func:`~alphalab.factor_library.ranking.bucket_panel` makes. A portfolio's
return at the instant is its members' forward returns, averaged with equal
weights or with the weights a stated panel holds there -- a market
capitalisation, say. The spread is the top portfolio's return less the
bottom's; with equal weights it is the return of the long/short book
:func:`~alphalab.factor_library.turnover.weights_from_buckets` forms from the
same buckets. Over the instants, each series' mean with Newey and West's
standard error at a stated lag: the table a sort is reported as (Fama and
French, 1992 and 1993).

Everything is read point in time. The characteristic and the weights are
panels, each value computed from what was known at its instant. The forward
returns are the one quantity that looks ahead, and they are a
:class:`~alphalab.factor_library.forward_returns.ForwardReturnPanel`: each
starts ``lag`` observations after the sort and realizes a declared delisting's
terminal return. A mean is of returns ``horizon`` periods long. When the
horizon is longer than the spacing of the sorts, consecutive returns overlap,
and ``horizon - 1`` is the lag that matches the overlap, as it is for
Fama-MacBeth and the information coefficient.

The other characteristic portfolio
----------------------------------
A cross-sectional regression's slope at an instant is also the return of a
portfolio: the one with a unit exposure to the characteristic and the least sum
of squared weights (Fama, 1976).
:func:`~alphalab.factor_library.fama_macbeth.fama_macbeth` reports those slopes
at each instant. A sort asks less of the characteristic -- only its order
counts, so a monotone transform of it forms the same portfolios -- and shows
where in the cross-section the return is earned, which a slope averages away.

What is sorted, measured and skipped
------------------------------------
An instant is read where the characteristic and the returns both hold a
cross-section, and the weights too when there are weights. The assets sorted
there are those holding a characteristic and a realized forward return, and a
weight. An asset with a characteristic and no forward return is not sorted, and
is counted in ``unreturned``: the forward-return panel says why it has none --
the sample's end, or an entry after a delisting -- and the count shows the
selection the returns make. An asset with a return and no weight is counted in
``unweighted``. The instant is measured when at least ``minimum_assets`` are
sorted and every bucket receives one. Otherwise it is skipped and counted by
its reason. Ties sorted with :attr:`~alphalab.common.statistics.TieBreak.LOW`
or ``HIGH`` stay together and can leave a bucket empty, and such an instant is
skipped, never padded. The standard errors take the measured instants as
consecutive.

Classes
-------
An equal-weighted return is an ``fsum`` and one division; a weighted one the
``fsum`` of the products over the ``fsum`` of the weights; a mean an ``fsum``
and one division; a standard error Newey and West's sums and square root. Every
value is class 2, so the estimate's identity covers its values (ADR-0058). Its
data identity is derived from every value the measured instants read, never
typed.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from alphalab.common.estimate import Estimate, NumericalClass, Setting
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.statistics import TieBreak, bucket_index, newey_west_standard_error
from alphalab.factor_library.exceptions import FactorInputError
from alphalab.factor_library.forward_returns import ForwardReturnPanel
from alphalab.factor_library.panel import FactorTransform, FeaturePanel

__all__ = [
    "CHARACTERISTIC_PORTFOLIOS_DATA_SCHEME",
    "CHARACTERISTIC_PORTFOLIOS_METHOD",
    "CharacteristicPortfolios",
    "characteristic_portfolios",
]

#: The method scheme: a quantile sort at each instant, then each series' mean.
CHARACTERISTIC_PORTFOLIOS_METHOD: Final = (
    "alphalab.factor_library.characteristic_portfolios.characteristic_portfolios/quantile-sort.v1"
)

#: The scheme of the data identity: every value the measured instants read, in order.
CHARACTERISTIC_PORTFOLIOS_DATA_SCHEME: Final = (
    "alphalab.factor_library.characteristic_portfolios.data.v1"
)


@dataclass(frozen=True, slots=True)
class CharacteristicPortfolios:
    """Each quantile portfolio's returns over time, and the spread between the extremes.

    Attributes:
        estimate: Each portfolio's mean return -- ``"bucket 0"``, the lowest
            characteristic, to ``"bucket {buckets - 1}"`` -- and the
            ``"spread"``'s, top less bottom, with their Newey-West standard
            errors; class 2. Means of returns ``horizon`` periods long.
        t_statistics: Each mean over its standard error.
        portfolios: The series' names in the order :attr:`per_instant` holds
            them: the buckets, lowest first, then the spread.
        per_instant: Every measured instant's returns, in :attr:`portfolios`'
            order, so a caller can read the series rather than its mean.
        bucketed: The bucket each sorted asset was put in at each measured
            instant: a panel :func:`~alphalab.factor_library.turnover.weights_from_buckets`
            and :func:`~alphalab.factor_library.turnover.factor_turnover` read.
        instants_measured: Instants sorted and measured.
        instants_too_small: Instants read with fewer than ``minimum_assets``
            assets to sort.
        instants_with_an_empty_bucket: Instants read whose ties left a bucket
            empty.
        observations: Asset-instant pairs sorted at the measured instants.
        unreturned: Asset-instant pairs, at the instants read, with a
            characteristic and no forward return.
        unweighted: Pairs, at the instants read, with a characteristic and a
            forward return but no weight; ``0`` with equal weights.
        buckets: How many portfolios the sort forms.
        tie_break: Where a run of equal characteristics went.
        horizon: The forward returns' horizon, in periods.
        lag: Their implementation lag, in observations.
        newey_west_lag: The standard errors' lag, as stated.
        characteristic_lineage: The characteristic's version and transforms.
        weight_lineage: The weights' version and transforms; ``None`` for
            equal weights.
    """

    estimate: Estimate
    t_statistics: Mapping[str, float]
    portfolios: tuple[str, ...]
    per_instant: tuple[tuple[float, tuple[float, ...]], ...]
    bucketed: FeaturePanel
    instants_measured: int
    instants_too_small: int
    instants_with_an_empty_bucket: int
    observations: int
    unreturned: int
    unweighted: int
    buckets: int
    tie_break: TieBreak
    horizon: int
    lag: int
    newey_west_lag: int
    characteristic_lineage: str
    weight_lineage: str | None


def _require_count(value: object, name: str, least: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise FactorInputError(f"{name} is an integer of {least} at least, got {value!r}.")
    return value


def _require_finite(value: float, what: str, asset: str, instant: float) -> None:
    if not math.isfinite(value):
        raise FactorInputError(f"{asset}'s {what} at {instant!r} is {value!r}; it must be finite.")


def characteristic_portfolios(
    characteristic: FeaturePanel,
    returns: ForwardReturnPanel,
    *,
    buckets: int,
    tie_break: TieBreak,
    weights: FeaturePanel | None,
    minimum_assets: int,
    newey_west_lag: int,
) -> CharacteristicPortfolios:
    """Sort the assets into quantile portfolios at each instant, and report what each returned.

    Args:
        characteristic: What the assets are sorted by, at each instant.
        returns: What each portfolio's members returned after the sort.
        buckets: How many portfolios: 2 at least.
        tie_break: Where a run of equal characteristics goes, as
            :func:`~alphalab.common.statistics.bucket_index` reads it.
        weights: Positive weights read at the sort's instant -- a market
            capitalisation, for value-weighted portfolios -- or ``None`` for
            equal weights. Stated either way.
        minimum_assets: The fewest assets an instant is sorted over;
            ``buckets`` at least.
        newey_west_lag: The standard errors' lag: ``horizon - 1`` for
            overlapping forward returns, ``0`` for none.

    Raises:
        FactorInputError: If an argument is not of its type or a choice is
            malformed, a value read is not finite or a weight is not positive,
            fewer than ``newey_west_lag + 2`` instants are measured, or a
            series has no variation to give a standard error.
    """

    if not isinstance(characteristic, FeaturePanel):
        raise FactorInputError(f"characteristic must be a FeaturePanel, got {characteristic!r}.")
    if not isinstance(returns, ForwardReturnPanel):
        raise FactorInputError(f"returns must be a ForwardReturnPanel, got {returns!r}.")
    if weights is not None and not isinstance(weights, FeaturePanel):
        raise FactorInputError(f"weights must be a FeaturePanel or None, got {weights!r}.")
    if not isinstance(tie_break, TieBreak):
        raise FactorInputError(f"tie_break must be a TieBreak, got {tie_break!r}.")
    count = _require_count(buckets, "buckets", 2)
    minimum = _require_count(minimum_assets, "minimum_assets", count)
    lag = _require_count(newey_west_lag, "newey_west_lag", 0)

    names = (*(f"bucket {index}" for index in range(count)), "spread")
    held = set(characteristic.rows).intersection(returns.rows)
    if weights is not None:
        held.intersection_update(weights.rows)
    lines = [
        CHARACTERISTIC_PORTFOLIOS_DATA_SCHEME,
        f"characteristic={characteristic.lineage}",
        f"weights={'equal' if weights is None else weights.lineage}",
        f"returns=horizon {returns.horizon}, lag {returns.lag}",
    ]
    measured: list[tuple[float, tuple[float, ...]]] = []
    assigned: dict[float, dict[str, float]] = {}
    too_small = empty = observations = unreturned = unweighted = 0
    for instant in sorted(held):
        scores = characteristic.rows[instant]
        realized = returns.rows[instant]
        sizes = None if weights is None else weights.rows[instant]
        assets: list[str] = []
        for asset in sorted(scores):
            if asset not in realized:
                unreturned += 1
            elif sizes is not None and asset not in sizes:
                unweighted += 1
            else:
                assets.append(asset)
        if len(assets) < minimum:
            too_small += 1
            continue
        values = [scores[asset] for asset in assets]
        outcomes = [realized[asset] for asset in assets]
        masses = [1.0] * len(assets) if sizes is None else [sizes[asset] for asset in assets]
        for asset, value, outcome, mass in zip(assets, values, outcomes, masses, strict=True):
            _require_finite(value, "characteristic", asset, instant)
            _require_finite(outcome, "forward return", asset, instant)
            if not (math.isfinite(mass) and mass > 0.0):
                raise FactorInputError(
                    f"{asset}'s weight at {instant!r} is {mass!r}; a weight is finite and positive."
                )
        placed = bucket_index(values, count, tie_break)
        members: list[list[int]] = [[] for _ in range(count)]
        for position, bucket in enumerate(placed):
            members[bucket].append(position)
        if not all(members):
            empty += 1
            continue
        if sizes is None:
            series = [math.fsum(outcomes[p] for p in group) / len(group) for group in members]
        else:
            series = [
                math.fsum(masses[p] * outcomes[p] for p in group)
                / math.fsum(masses[p] for p in group)
                for group in members
            ]
        measured.append((instant, (*series, series[-1] - series[0])))
        assigned[instant] = {
            asset: float(bucket) for asset, bucket in zip(assets, placed, strict=True)
        }
        observations += len(assets)
        lines.append(f"instant={instant!r}")
        if sizes is None:
            lines.extend(
                f"{asset},{value!r},{outcome!r}"
                for asset, value, outcome in zip(assets, values, outcomes, strict=True)
            )
        else:
            lines.extend(
                f"{asset},{value!r},{outcome!r},{mass!r}"
                for asset, value, outcome, mass in zip(
                    assets, values, outcomes, masses, strict=True
                )
            )

    if len(measured) < lag + 2:
        raise FactorInputError(
            f"{len(measured)} instants were measured ({too_small} too small, {empty} with an "
            f"empty bucket); a standard error at lag {lag} needs {lag + 2} at least."
        )
    measured_count = len(measured)
    means: dict[str, float] = {}
    errors: dict[str, float] = {}
    for position, name in enumerate(names):
        history = [row[position] for _, row in measured]
        means[name] = math.fsum(history) / measured_count
        try:
            errors[name] = newey_west_standard_error(history, lag)
        except AlphaLabValidationError as error:
            raise FactorInputError(f"{name}'s returns have no standard error: {error}") from error
    settings: dict[str, Setting] = {
        "buckets": count,
        "horizon": returns.horizon,
        "lag": returns.lag,
        "minimum_assets": minimum,
        "newey_west_lag": lag,
        "tie_break": tie_break.name,
        "weighted": weights is not None,
    }
    estimate = Estimate(
        method=CHARACTERISTIC_PORTFOLIOS_METHOD,
        data_id=hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest(),
        parameters=means,
        standard_errors=errors,
        settings=settings,
        numerical_class=NumericalClass.CORRECTLY_ROUNDED,
    )
    sort = FactorTransform(
        "characteristic_sort",
        f"buckets={count},tie_break={tie_break.name},horizon={returns.horizon},"
        f"lag={returns.lag},weighted={weights is not None}",
    )
    return CharacteristicPortfolios(
        estimate=estimate,
        t_statistics=MappingProxyType({name: means[name] / errors[name] for name in names}),
        portfolios=names,
        per_instant=tuple(measured),
        bucketed=characteristic.derive(assigned, sort),
        instants_measured=measured_count,
        instants_too_small=too_small,
        instants_with_an_empty_bucket=empty,
        observations=observations,
        unreturned=unreturned,
        unweighted=unweighted,
        buckets=count,
        tie_break=tie_break,
        horizon=returns.horizon,
        lag=returns.lag,
        newey_west_lag=lag,
        characteristic_lineage=characteristic.lineage,
        weight_lineage=None if weights is None else weights.lineage,
    )
