"""Characteristic-sorted portfolios (v4.3, WS-25).

* **A portfolio's return is its members' mean**, equally weighted or by the
  stated weights, held by hand on values whose sums are exact; the spread is
  the top's less the bottom's, and with equal weights it is the return of the
  long/short book ``weights_from_buckets`` forms from the same buckets.
* **The sort is ``bucket_panel``'s**, over the assets holding a forward return.
* **A planted premium is recovered** from a simulated factor model, and orders
  the portfolios; with no premium, the intervals cover zero as often as they
  claim; with overlapping returns, only the lag that matches the overlap does.
* **The standard error is Newey and West's at the stated lag.**
* **What is skipped is counted**: too few assets, a bucket left empty by ties,
  an asset with no return or no weight.
* **The identity is the data's**, and the estimate, class 2, covers its values.
* **What it cannot take is refused.**
"""

from __future__ import annotations

import math
import random
from statistics import NormalDist, fmean
from typing import Any

import pytest

from alphalab.common.estimate import NumericalClass, canonical_estimate_key
from alphalab.common.statistics import TieBreak, newey_west_standard_error
from alphalab.factor_library import (
    FactorInputError,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeaturePanel,
    ForwardReturnPanel,
    bucket_panel,
    weights_from_buckets,
)
from alphalab.factor_library.characteristic_portfolios import (
    CHARACTERISTIC_PORTFOLIOS_METHOD,
    CharacteristicPortfolios,
    characteristic_portfolios,
)

DAY = 86400.0
START = 1_735_689_600.0
T0, T1, T2 = START, START + DAY, START + 2 * DAY
NAMES = ("A", "B", "C", "D", "E", "F")

#: Three instants of six assets: each sort puts two in each of three buckets.
SCORES = {
    T0: {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0, "E": 5.0, "F": 6.0},
    T1: {"A": 6.0, "B": 5.0, "C": 4.0, "D": 3.0, "E": 2.0, "F": 1.0},
    T2: {"A": 3.0, "B": 1.0, "C": 2.0, "D": 6.0, "E": 5.0, "F": 4.0},
}
#: Dyadic returns, so every mean below is exact.
RETURNS = {
    T0: {"A": 0.25, "B": -0.25, "C": 0.5, "D": 0.25, "E": 0.75, "F": 0.5},
    T1: {"A": 0.125, "B": 0.375, "C": 0.0, "D": 0.5, "E": -0.5, "F": 0.0},
    T2: {"A": 0.0625, "B": 0.125, "C": 0.375, "D": -0.125, "E": 0.25, "F": 0.1875},
}
#: Weights of one or three.
SIZES = {stamp: {"A": 1.0, "B": 3.0, "C": 1.0, "D": 1.0, "E": 3.0, "F": 1.0} for stamp in SCORES}


def _panel(rows: dict[float, dict[str, float]], name: str = "value") -> FeaturePanel:
    definition = FeatureDefinition(name, FeatureKind.ROLLING_MEAN, FeatureField.CLOSE, window=1)
    return FeaturePanel(
        definition=definition,
        dataset_version="ds@v1",
        timezone_name="UTC",
        rows={stamp: dict(row) for stamp, row in sorted(rows.items())},
        symbols=tuple(sorted({asset for row in rows.values() for asset in row})),
    )


def _returns(rows: dict[float, dict[str, float]], horizon: int = 1) -> ForwardReturnPanel:
    return ForwardReturnPanel(
        horizon=horizon,
        rows={stamp: dict(row) for stamp, row in sorted(rows.items())},
        dataset_version="ds@v1",
        timezone_name="UTC",
        symbols=tuple(sorted({asset for row in rows.values() for asset in row})),
        unrealized_instants=0,
        lag=1,
        delisted_instants=0,
        unenterable_instants=0,
        delistings=(),
    )


def _sort(
    characteristic: FeaturePanel, returns: ForwardReturnPanel, **choices: Any
) -> CharacteristicPortfolios:
    arguments: dict[str, Any] = {
        "buckets": 3,
        "tie_break": TieBreak.LOW,
        "weights": None,
        "minimum_assets": 3,
        "newey_west_lag": 0,
    }
    arguments.update(choices)
    return characteristic_portfolios(characteristic, returns, **arguments)


def test_each_portfolio_returns_its_members_mean_and_the_spread_is_top_less_bottom() -> None:
    result = _sort(_panel(SCORES), _returns(RETURNS))

    assert result.portfolios == ("bucket 0", "bucket 1", "bucket 2", "spread")
    assert result.per_instant == (
        (T0, (0.0, 0.375, 0.625, 0.625)),
        (T1, (-0.25, 0.25, 0.25, 0.5)),
        (T2, (0.25, 0.125, 0.0625, -0.1875)),
    )
    assert dict(result.estimate.parameters) == {
        "bucket 0": 0.0,
        "bucket 1": 0.25,
        "bucket 2": 0.3125,
        "spread": 0.3125,
    }
    assert (result.instants_measured, result.observations) == (3, 18)
    assert (result.unreturned, result.unweighted) == (0, 0)
    assert (result.buckets, result.tie_break, result.horizon, result.lag) == (
        3,
        TieBreak.LOW,
        1,
        1,
    )
    assert result.estimate.method == CHARACTERISTIC_PORTFOLIOS_METHOD
    assert result.estimate.numerical_class is NumericalClass.CORRECTLY_ROUNDED
    assert result.characteristic_lineage == _panel(SCORES).lineage
    assert result.weight_lineage is None


def test_weighted_portfolios_weigh_each_members_return_by_its_weight() -> None:
    sizes = _panel(SIZES, "size")
    weighted = _sort(_panel(SCORES), _returns(RETURNS), weights=sizes)

    assert weighted.per_instant == (
        (T0, (-0.125, 0.375, 0.6875, 0.8125)),
        (T1, (-0.375, 0.25, 0.3125, 0.6875)),
        (T2, (0.1875, 0.125, 0.15625, -0.03125)),
    )
    assert weighted.weight_lineage == sizes.lineage
    assert weighted.estimate.settings["weighted"] is True
    equal = _sort(_panel(SCORES), _returns(RETURNS))
    assert equal.estimate.settings["weighted"] is False
    assert weighted.estimate.data_id != equal.estimate.data_id


def test_the_sort_is_bucket_panels_and_the_spread_the_long_short_books_return() -> None:
    characteristic = _panel(SCORES)
    result = _sort(characteristic, _returns(RETURNS))

    assert result.bucketed.rows == bucket_panel(characteristic, 3, TieBreak.LOW).rows
    assert result.bucketed.transforms[-1].operation == "characteristic_sort"
    book = weights_from_buckets(result.bucketed, 3)
    for instant, row in result.per_instant:
        held = book[instant]
        book_return = math.fsum(weight * RETURNS[instant][a] for a, weight in held.items())
        assert book_return == row[-1]


def test_only_the_order_of_the_characteristic_counts() -> None:
    first = _sort(_panel(SCORES), _returns(RETURNS))
    cubed = {stamp: {a: v**3 - 7.0 for a, v in row.items()} for stamp, row in SCORES.items()}
    again = _sort(_panel(cubed), _returns(RETURNS))

    assert again.per_instant == first.per_instant
    assert again.estimate.parameters == first.estimate.parameters
    # The values read are not the same, so neither is the data.
    assert again.estimate.data_id != first.estimate.data_id


@pytest.mark.parametrize("lag", [0, 1])
def test_each_standard_error_is_newey_and_wests_at_the_stated_lag(lag: int) -> None:
    result = _sort(_panel(SCORES), _returns(RETURNS), newey_west_lag=lag)

    for position, name in enumerate(result.portfolios):
        series = [row[position] for _, row in result.per_instant]
        error = result.estimate.standard_errors[name]
        assert error == newey_west_standard_error(series, lag)
        assert result.t_statistics[name] == result.estimate.parameters[name] / error
    assert result.newey_west_lag == lag
    assert result.estimate.settings["newey_west_lag"] == lag


def _simulated(
    seed: int, *, premium: float, assets: int, instants: int, noise: float
) -> tuple[FeaturePanel, ForwardReturnPanel]:
    """A characteristic drawn at each instant, and returns of ``premium`` times it plus noise."""

    rng = random.Random(seed)
    names = [f"S{index:03d}" for index in range(assets)]
    scores: dict[float, dict[str, float]] = {}
    realized: dict[float, dict[str, float]] = {}
    for t in range(instants):
        stamp = START + t * DAY
        scores[stamp] = {name: rng.gauss(0.0, 1.0) for name in names}
        realized[stamp] = {
            name: premium * value + noise * rng.gauss(0.0, 1.0)
            for name, value in scores[stamp].items()
        }
    return _panel(scores), _returns(realized)


@pytest.mark.parametrize("premium", [0.005, -0.005])
def test_a_planted_premium_is_recovered_and_orders_the_portfolios(premium: float) -> None:
    characteristic, returns = _simulated(
        20261205, premium=premium, assets=60, instants=150, noise=0.02
    )
    result = _sort(characteristic, returns, buckets=5, minimum_assets=5)
    means = result.estimate.parameters
    errors = result.estimate.standard_errors

    # Six checks, each within four standard errors: a family-wise 0.1%.
    # Given the characteristics drawn, a portfolio's expected return is the
    # premium times its members' mean characteristic.
    bucketed = result.bucketed.rows
    for index in range(5):
        expected = premium * fmean(
            fmean(characteristic.rows[t][a] for a, b in row.items() if b == index)
            for t, row in bucketed.items()
        )
        assert abs(means[f"bucket {index}"] - expected) < 4 * errors[f"bucket {index}"]
    # Unconditionally, a standard normal's top and bottom quintiles average
    # +/- phi(z_0.8) / 0.2.
    normal = NormalDist()
    edge = normal.pdf(normal.inv_cdf(0.8)) / 0.2
    assert abs(means["spread"] - 2.0 * premium * edge) < 4 * errors["spread"]

    ordered = [means[f"bucket {index}"] for index in range(5)]
    assert ordered == sorted(ordered, reverse=premium < 0)
    assert abs(result.t_statistics["spread"]) > 10
    assert math.copysign(1.0, means["spread"]) == math.copysign(1.0, premium)


def test_with_no_premium_the_intervals_cover_zero_as_often_as_they_claim() -> None:
    """A 95% interval from 40 instants covers zero 94.0% of the time here.

    With no premium each instant's spread is a difference of two means of
    independent noise, so the t-statistic is Student's with 39 degrees of
    freedom, scaled by ``sqrt(40 / 39)``: Newey and West's error at lag 0
    divides by ``T``, not ``T - 1``. The bounds are four binomial deviations
    of 1,000 samples either side of 0.940.
    """

    samples = 1_000
    covered = 0
    for seed in range(samples):
        characteristic, returns = _simulated(seed, premium=0.0, assets=15, instants=40, noise=0.02)
        result = _sort(characteristic, returns)
        covered += abs(result.t_statistics["spread"]) <= 1.96
    assert 0.91 <= covered / samples <= 0.97


def test_overlapping_returns_need_the_lag_that_matches_their_overlap() -> None:
    """Returns three periods long, formed each period: consecutive ones share two periods.

    The characteristic does not move, so each portfolio holds the same assets
    throughout, and its returns are sums of three consecutive shocks. Their
    long-run variance is three times their variance: an error with no lag
    covers zero about 74% of the time, Bartlett's at lag ``horizon - 1`` about
    89% (its weights see two thirds and one third of the two overlaps).
    """

    horizon, instants, samples = 3, 120, 300
    names = [f"S{index:02d}" for index in range(12)]
    lagged = unlagged = 0
    for seed in range(samples):
        rng = random.Random(seed)
        fixed = {name: rng.gauss(0.0, 1.0) for name in names}
        shocks = [{name: rng.gauss(0.0, 0.01) for name in names} for _ in range(instants + 3)]
        scores = {START + t * DAY: dict(fixed) for t in range(instants)}
        realized = {
            START + t * DAY: {
                name: math.fsum(shocks[t + k][name] for k in range(1, horizon + 1))
                for name in names
            }
            for t in range(instants)
        }
        result = _sort(_panel(scores), _returns(realized, horizon), newey_west_lag=horizon - 1)
        lagged += abs(result.t_statistics["spread"]) <= 1.96
        spread = [row[-1] for _, row in result.per_instant]
        unlagged += abs(fmean(spread) / newey_west_standard_error(spread, 0)) <= 1.96
    assert lagged / samples >= 0.82
    assert (lagged - unlagged) / samples >= 0.07


def test_what_is_not_sorted_or_not_measured_is_counted() -> None:
    t3, t4, t5 = START + 3 * DAY, START + 4 * DAY, START + 5 * DAY
    scores = {stamp: dict(row) for stamp, row in SCORES.items()}
    returns = {stamp: dict(row) for stamp, row in RETURNS.items()}
    # Two assets have no forward return: four are left, fewer than five.
    scores[t3] = {name: float(index) for index, name in enumerate(NAMES)}
    returns[t3] = {"A": 0.25, "B": 0.5, "C": 0.75, "D": 1.0}
    # Every characteristic equal: sorted LOW, all six go to bucket 0.
    scores[t4] = dict.fromkeys(NAMES, 1.0)
    returns[t4] = dict.fromkeys(NAMES, 0.25)
    # No forward return at all, as at the sample's end: not read.
    scores[t5] = {name: float(index) for index, name in enumerate(NAMES)}

    low = _sort(_panel(scores), _returns(returns), minimum_assets=5)
    assert low.instants_measured == 3
    assert low.instants_too_small == 1
    assert low.instants_with_an_empty_bucket == 1
    assert low.unreturned == 2
    assert low.observations == 18
    assert sorted(low.bucketed.rows) == [T0, T1, T2]

    # Split in input order, the tied run fills every bucket.
    spread = _sort(_panel(scores), _returns(returns), minimum_assets=5, tie_break=TieBreak.SPREAD)
    assert spread.instants_measured == 4
    assert spread.instants_with_an_empty_bucket == 0
    assert spread.per_instant[-1] == (t4, (0.25, 0.25, 0.25, 0.0))

    # An asset with a return and no weight is not sorted either.
    sizes = {stamp: {n: 1.0 for n in NAMES if n != "F"} for stamp in SCORES}
    unweighted = _sort(_panel(SCORES), _returns(RETURNS), weights=_panel(sizes, "size"))
    assert (unweighted.unweighted, unweighted.observations) == (3, 15)
    assert all("F" not in row for row in unweighted.bucketed.rows.values())


def test_an_instant_holding_exactly_the_minimum_is_measured() -> None:
    assert _sort(_panel(SCORES), _returns(RETURNS), minimum_assets=6).instants_measured == 3
    with pytest.raises(FactorInputError, match=r"0 instants were measured \(3 too small"):
        _sort(_panel(SCORES), _returns(RETURNS), minimum_assets=7)


def test_the_data_identity_covers_every_value_read_and_the_estimate_its_values() -> None:
    first = _sort(_panel(SCORES), _returns(RETURNS))
    again = _sort(_panel(SCORES), _returns(RETURNS))
    assert first.estimate.estimate_id == again.estimate.estimate_id

    moved = {stamp: dict(row) for stamp, row in RETURNS.items()}
    moved[T2]["D"] = -0.0625
    assert _sort(_panel(SCORES), _returns(moved)).estimate.data_id != first.estimate.data_id
    sizes = {stamp: dict(row) for stamp, row in SIZES.items()}
    weighted = _sort(_panel(SCORES), _returns(RETURNS), weights=_panel(sizes, "size"))
    sizes[T1]["A"] = 2.0
    reweighted = _sort(_panel(SCORES), _returns(RETURNS), weights=_panel(sizes, "size"))
    assert reweighted.estimate.data_id != weighted.estimate.data_id

    # With no ties the tie rule moves nothing but the settings, which the
    # identity holds.
    split = _sort(_panel(SCORES), _returns(RETURNS), tie_break=TieBreak.SPREAD)
    assert split.per_instant == first.per_instant
    assert split.estimate.data_id == first.estimate.data_id
    assert split.estimate.settings["tie_break"] == "SPREAD"
    assert split.estimate.estimate_id != first.estimate.estimate_id
    assert "spread=0.3125" in canonical_estimate_key(first.estimate)


_CASES: list[tuple[dict[str, Any], str]] = [
    ({"characteristic": SCORES}, "characteristic must be a FeaturePanel"),
    ({"returns": "returns"}, "returns must be a ForwardReturnPanel"),
    ({"weights": SIZES}, "weights must be a FeaturePanel or None"),
    ({"tie_break": "LOW"}, "tie_break must be a TieBreak"),
    ({"buckets": 1}, "buckets is an integer of 2 at least"),
    ({"buckets": True}, "buckets is an integer of 2 at least"),
    ({"minimum_assets": 2}, "minimum_assets is an integer of 3 at least"),
    ({"newey_west_lag": -1}, "newey_west_lag is an integer of 0 at least"),
    ({"newey_west_lag": 2}, r"3 instants were measured .*at lag 2 needs 4 at least"),
    (
        {"weights": {T0: {**SIZES[T0], "A": 0.0}, T1: SIZES[T1], T2: SIZES[T2]}},
        "a weight is finite and positive",
    ),
    (
        {"characteristic": {**SCORES, T1: {**SCORES[T1], "C": math.nan}}},
        "characteristic at .* must be finite",
    ),
    (
        {"returns": {**RETURNS, T2: {**RETURNS[T2], "E": math.inf}}},
        "forward return at .* must be finite",
    ),
    (
        {"returns": {stamp: dict.fromkeys(NAMES, 0.25) for stamp in RETURNS}},
        "bucket 0's returns have no standard error",
    ),
]


@pytest.mark.parametrize(("change", "match"), _CASES)
def test_what_the_sort_cannot_take_is_refused(change: dict[str, Any], match: str) -> None:
    arguments: dict[str, Any] = {
        "characteristic": _panel(SCORES),
        "returns": _returns(RETURNS),
        "buckets": 3,
        "tie_break": TieBreak.LOW,
        "weights": None,
        "minimum_assets": 3,
        "newey_west_lag": 0,
    }
    for key, value in change.items():
        if key == "characteristic" and isinstance(value, dict) and value is not SCORES:
            value = _panel(value)
        elif key == "returns" and isinstance(value, dict):
            value = _returns(value)
        elif key == "weights" and isinstance(value, dict) and value is not SIZES:
            value = _panel(value, "size")
        arguments[key] = value

    with pytest.raises(FactorInputError, match=match):
        characteristic_portfolios(**arguments)
