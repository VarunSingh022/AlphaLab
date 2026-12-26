"""A strategy of each family that no other test trades (v4.4, W34).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` lists the repository's fifty-two families and
what holds each of them. These are the price and statistical ones that had parts and no
evidence. Each trades through the backtest, a replay stopped and finished from its file,
and a paper session, and is held to arithmetic done here, from the raw prices, without
the engine or the library's own estimators.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any, Self

import pytest

from alphalab.analytics.risk_model import CovarianceMatrix, FactorStructure
from alphalab.analytics.statistical_factors import principal_component_factors
from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import MARKET
from alphalab.common.statistics import linear_regression, rank_correlation
from alphalab.common.types import ParamValue
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.econometrics import (
    Intercept,
    LinearGaussianModel,
    fit_time_varying_beta,
    kalman_filter,
)
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind, IncrementalFeature
from alphalab.market.bar import TimeFrame
from alphalab.ml import (
    BoostingLoss,
    FeatureMatrix,
    GradientBoostedTrees,
    ModelSignal,
    RidgeRegression,
    TrainingSet,
    TreeLeaf,
    TreeSplit,
    canonical_capture,
    read_capture,
    restored,
)
from alphalab.research.multiple_testing import Correction, correct_p_values
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.run import RunConfig
from alphalab.strategy.compose import Staged, TargetWeightIntents
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, SliceClosed, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import (
    CAPITAL,
    DAY,
    SID,
    T0,
    bars,
    closes_of,
    equity_of,
    family,
    held_after,
    through_every_driver,
)
from tests.integration.harness import equity

D = Decimal


def _weight(asset: str, weight: float, at: float) -> Intent:
    """Hold ``weight`` of the strategy's capital in ``asset``."""

    target = Decimal(f"{weight:.6f}")
    return Intent(SID, asset, target, timestamp=at, kind=IntentKind.TARGET_WEIGHT)


def _walk(seed: int, steps: int, drift: float = 0.0, vol: float = 0.01) -> list[float]:
    """Prices from a seeded normal walk, to the cent."""

    draws, price, out = random.Random(seed), 100.0, []
    for _ in range(steps):
        price *= math.exp(drift + vol * draws.gauss(0.0, 1.0))
        out.append(round(price, 2))
    return out


class _OnCloses(BaseStrategy):
    """Keeps its assets' closes, and decides at each slice once it holds ``needed`` of each."""

    def __init__(self, assets: Sequence[str], needed: int) -> None:
        self._needed = needed
        self._closes: dict[str, list[float]] = {asset: [] for asset in assets}

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._closes[event.bar.asset_id].append(float(event.bar.close))
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if any(len(closes) < self._needed for closes in self._closes.values()):
            return ()
        return self.decide(event.timestamp)

    def decide(self, at: float) -> Iterable[Intent]:
        raise NotImplementedError

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {asset: list(closes) for asset, closes in self._closes.items()}

    def restore_state(self, payload: Any, version: int) -> None:
        self._closes = {asset: list(payload[asset]) for asset in self._closes}


# --------------------------------------------------------------------------- #
# Calendar and seasonal effects
# --------------------------------------------------------------------------- #

NYSE = MarketCalendar(
    "XNAS-2024",
    "America/New_York",
    {day: (SessionWindow(time(9, 30), time(16, 0)),) for day in range(5)},
    holidays=frozenset({date(2024, 1, 15), date(2024, 2, 19), date(2024, 3, 29)}),
)
INDEX = equity("IDX")


class _TurnOfTheMonth(BaseStrategy):
    """Holds the index from a month's last session to the next one's third."""

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        held = event.timer_id == "last-session"
        return (_weight(INDEX.asset_id, 0.9 if held else 0.0, event.timestamp),)


def test_a_seasonal_rule_trades_the_calendar_its_market_declares() -> None:
    sessions = NYSE.sessions_between(date(2024, 1, 2), date(2024, 5, 10))
    closes = {day: NYSE.session_bounds(day)[1] for day in sessions}  # type: ignore[index]
    by_month: dict[int, list[date]] = {}
    for day in sessions:
        by_month.setdefault(day.month, []).append(day)
    timers = [
        TimerEvent(f"{name}-{month}", closes[days[at]], name, "session")
        for month, days in by_month.items()
        for name, at in (("last-session", -1), ("third-session", 2))
        if month < 5 or name == "third-session"
    ]
    prices = _walk(4, len(sessions), drift=0.0005)
    data = [
        replace(bar, timestamp=closes[day])
        for bar, day in zip(bars(INDEX.asset_id, prices), sessions, strict=True)
    ]

    def calendars(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, calendars=VenueCalendars({"XNAS": NYSE}))
        return replace(config, pipeline=pipeline)

    run = through_every_driver(
        family(
            [INDEX], data, _TurnOfTheMonth, subscriptions=("timers",),
            schedule=RunSchedule.of(timers=timers), configure=calendars,
        )
    )  # fmt: skip

    # The window worked out from the civil calendar alone: weekdays that are no holiday.
    closed = {date(2024, 1, 15), date(2024, 2, 19), date(2024, 3, 29)}
    every = [date(2024, 1, 2) + timedelta(days=n) for n in range(130)]
    open_days = [day for day in every if day.weekday() < 5 and day not in closed]
    expected = []
    for day in open_days:
        month = [d for d in open_days if (d.year, d.month) == (day.year, day.month)]
        # Decided at a close and filled at the next open: held after the first day of a
        # month until the open after its third.
        expected.append(month.index(day) < 3 and day.month > 1)
    held = held_after(run, INDEX.asset_id, [closes[day] for day in open_days])
    assert [quantity > 0 for quantity in held] == expected
    assert sum(expected) == 12


# --------------------------------------------------------------------------- #
# Volatility-scaled strategies
# --------------------------------------------------------------------------- #

SPY = equity("SPY")
#: Of a day: annualized to a year of one.
VOLATILITY = FeatureDefinition(
    "vol_20",
    FeatureKind.REALIZED_VOLATILITY,
    FeatureField.CLOSE,
    window=20,
    parameters={"periods_per_year": 1.0},
)


class _VolatilityTarget(BaseStrategy):
    """Holds what puts the position's daily volatility at a quarter percent of capital."""

    def __init__(self) -> None:
        self._feature = IncrementalFeature(VOLATILITY, "UTC")
        self._latest: float | None = None

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._latest = self._feature.update(event.bar.timestamp, float(event.bar.close))
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if self._latest is None or self._latest <= 0:
            return ()
        return (_weight(SPY.asset_id, min(0.9, 0.0025 / self._latest), event.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {"feature": self._feature.capture(), "latest": self._latest}

    def restore_state(self, payload: Any, version: int) -> None:
        self._feature = IncrementalFeature.restore(VOLATILITY, "UTC", payload["feature"])
        self._latest = payload["latest"]


def test_a_position_is_scaled_to_the_volatility_its_prices_have_had() -> None:
    quiet, loud = _walk(6, 60, vol=0.004), _walk(7, 60, vol=0.02)
    prices = quiet + [round(quiet[-1] * p / 100.0, 2) for p in loud]
    inputs = family([SPY], bars(SPY.asset_id, prices), _VolatilityTarget)
    run = through_every_driver(inputs)

    series = closes_of(inputs)[SPY.asset_id]
    instants = [at for at, _ in series]
    held = held_after(run, SPY.asset_id, instants)
    for index in range(21, len(series)):
        # Decided on the closes up to the day before, filled at the day's open.
        known = [close for _, close in series[:index]]
        returns = [b / a - 1.0 for a, b in zip(known[-21:], known[-20:], strict=False)]
        weight = min(0.9, 0.0025 / statistics.stdev(returns))
        assert float(held[index]) * known[-1] / CAPITAL == pytest.approx(weight, abs=1e-5)
    calm = statistics.fmean(float(q) for q in held[40:60])
    wild = statistics.fmean(float(q) for q in held[90:])
    assert calm > 3 * wild


# --------------------------------------------------------------------------- #
# Momentum: across names, and against each one's own past
# --------------------------------------------------------------------------- #

LEADERS = [equity(symbol) for symbol in ("MOM1", "MOM2", "MOM3", "MOM4", "MOM5", "MOM6")]


class _Momentum(_OnCloses):
    """Each tenth close, buys the two strongest of fifty days and sells the two weakest.

    The last five days are left out, and a name is bought only if it rose and sold only if
    it fell: strong beside the others, and by its own past.
    """

    def __init__(self) -> None:
        super().__init__([record.asset_id for record in LEADERS], 56)

    def decide(self, at: float) -> Iterable[Intent]:
        if len(next(iter(self._closes.values()))) % 10:
            return ()
        rose = {asset: c[-6] / c[-56] - 1.0 for asset, c in self._closes.items()}
        ranked = sorted(rose, key=lambda asset: (rose[asset], asset))
        sides = dict.fromkeys(ranked, 0.0)
        sides |= {asset: -0.2 for asset in ranked[:2] if rose[asset] < 0}
        sides |= {asset: 0.2 for asset in ranked[-2:] if rose[asset] > 0}
        return tuple(_weight(asset, side, at) for asset, side in sides.items())


def test_momentum_is_ranked_across_names_and_held_to_each_ones_own_past() -> None:
    days = 160
    prices = {
        record.asset_id: _walk(70 + n, days, drift=0.0012 * (n - 1))
        for n, record in enumerate(LEADERS)
    }
    data = [bar for asset, closes in prices.items() for bar in bars(asset, closes)]
    run = through_every_driver(family(LEADERS, data, _Momentum))

    held = {a: held_after(run, a, [T0 + day * DAY for day in range(days)]) for a in prices}
    units, sizes = dict.fromkeys(prices, 0.0), set()
    for day in range(days - 1):
        # Decided on the tenth, twentieth ... close, and held as it was between them.
        if day >= 55 and (day + 1) % 10 == 0:
            rose = {a: p[day - 5] / p[day - 55] for a, p in prices.items()}
            order = sorted(prices, key=rose.__getitem__)
            for place, asset in enumerate(order):
                long, short = place > 3 and rose[asset] > 1.0, place < 2 and rose[asset] < 1.0
                side = 0.2 if long else -0.2 if short else 0.0
                units[asset] = side * CAPITAL / prices[asset][day]
            sizes.add(sum(1 for value in units.values() if value))
        now = {asset: float(quantities[day + 1]) for asset, quantities in held.items()}
        assert now == pytest.approx(units, abs=1e-5)
    # Not always two of each: a weak name that rose all the same is not sold.
    assert max(sizes) == 4 > min(sizes)


# --------------------------------------------------------------------------- #
# Residual and basket relative value
# --------------------------------------------------------------------------- #

#: The basket's names, and what each is of it.
BASKET = {
    equity(symbol).asset_id: share for symbol, share in (("AAA", 0.5), ("BBB", 0.3), ("CCC", 0.2))
}
ETF = equity("ETF")
WINDOW = 40


def _basket_prices() -> dict[str, list[float]]:
    """A fund tracking a basket that wanders from it and comes back."""

    draws = random.Random(9)
    members = {asset: _walk(90 + n, 160) for n, asset in enumerate(BASKET)}
    gap, fund = 0.0, []
    for day in range(160):
        basket = sum(
            share * members[asset][day] / members[asset][0] for asset, share in BASKET.items()
        )
        gap = 0.85 * gap + 0.004 * draws.gauss(0.0, 1.0)
        fund.append(round(100.0 * basket * math.exp(gap), 2))
    return {ETF.asset_id: fund, **members}


class _BasketResidual(_OnCloses):
    """Sells the fund against its basket when it is dear beyond 1.5 deviations, and back."""

    def __init__(self) -> None:
        super().__init__([ETF.asset_id, *BASKET], WINDOW)

    def decide(self, at: float) -> Iterable[Intent]:
        fund = [math.log(close) for close in self._closes[ETF.asset_id][-WINDOW:]]
        baskets = [
            math.log(
                sum(
                    share * self._closes[asset][day] / self._closes[asset][0]
                    for asset, share in BASKET.items()
                )
            )
            for day in range(-WINDOW, 0)
        ]
        fit = linear_regression(fund, baskets)
        residuals = [y - fit.intercept - fit.slope * x for x, y in zip(baskets, fund, strict=True)]
        score = residuals[-1] / statistics.pstdev(residuals)
        side = 0.0 if abs(score) < 1.5 else -math.copysign(0.4, score)
        return (
            _weight(ETF.asset_id, side, at),
            *(_weight(asset, -side * share, at) for asset, share in BASKET.items()),
        )


def test_a_fund_is_traded_against_the_basket_its_residual_is_measured_from() -> None:
    prices = _basket_prices()
    data = [bar for asset, closes in prices.items() for bar in bars(asset, closes)]
    records = [ETF, *(equity(symbol) for symbol in ("AAA", "BBB", "CCC"))]
    run = through_every_driver(family(records, data, _BasketResidual))

    # The same rule from the raw prices: least squares by its normal equations.
    instants = [T0 + day * DAY for day in range(160)]
    held = {asset: held_after(run, asset, instants) for asset in prices}
    sides = []
    for day in range(WINDOW - 1, 159):
        ys = [math.log(p) for p in prices[ETF.asset_id][day - WINDOW + 1 : day + 1]]
        xs = [
            math.log(sum(w * prices[a][d] / prices[a][0] for a, w in BASKET.items()))
            for d in range(day - WINDOW + 1, day + 1)
        ]
        slope, intercept = statistics.linear_regression(xs, ys)
        left = [y - intercept - slope * x for x, y in zip(xs, ys, strict=True)]
        score = left[-1] / math.sqrt(statistics.fmean(r * r for r in left))
        side = 0.0 if abs(score) < 1.5 else (-0.4 if score > 0 else 0.4)
        sides.append(side)
        for asset, weight in (
            (ETF.asset_id, side),
            *((a, -side * w) for a, w in BASKET.items()),
        ):
            worth = float(held[asset][day + 1]) * prices[asset][day]
            assert worth == pytest.approx(weight * CAPITAL, abs=0.01)
    assert {-0.4, 0.0, 0.4} == set(sides)


# --------------------------------------------------------------------------- #
# Lead-lag
# --------------------------------------------------------------------------- #

LEADER, FOLLOWER = equity("LEAD"), equity("LAG")
HOUR = 3_600.0


class _LeadLag(BaseStrategy):
    """Holds the follower the way the leader's session just went."""

    def __init__(self) -> None:
        self._last: float | None = None

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != LEADER.asset_id:
            return ()
        before, self._last = self._last, float(event.bar.close)
        if before is None:
            return ()
        side = 0.5 if self._last > before else -0.5
        return (_weight(FOLLOWER.asset_id, side, event.bar.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._last

    def restore_state(self, payload: Any, version: int) -> None:
        self._last = payload


def test_a_leaders_session_is_traded_in_the_followers_next_one() -> None:
    draws, days = random.Random(10), 60
    leader = _walk(11, days)
    # The leader's session is 01:00 to 05:00 UTC, the follower's 14:00 to 18:00 the same day.
    data = bars(LEADER.asset_id, leader, start=T0 + 8 * HOUR, timeframe=TimeFrame.H4)
    follower, opens, last = [], [], 50.0
    for day in range(days):
        moved = 0.0 if day == 0 else math.log(leader[day] / leader[day - 1])
        opens.append(round(last * math.exp(0.002 * draws.gauss(0.0, 1.0)), 2))
        last = round(opens[-1] * math.exp(0.6 * moved + 0.003 * draws.gauss(0.0, 1.0)), 2)
        follower.append(last)
    data += bars(
        FOLLOWER.asset_id, follower, opens=opens, start=T0 + 21 * HOUR, timeframe=TimeFrame.H4
    )
    run = through_every_driver(family([LEADER, FOLLOWER], data, _LeadLag, subscriptions=("bars",)))

    # Sized at the follower's last close, filled at its next open, marked to its last close.
    closes = [T0 + 21 * HOUR + day * DAY for day in range(days)]
    held = [float(quantity) for quantity in held_after(run, FOLLOWER.asset_id, closes)]
    earned, before = 0.0, 0.0
    for day in range(1, days):
        up = leader[day] > leader[day - 1]
        size = (0.5 if up else -0.5) * CAPITAL / follower[day - 1]
        assert held[day] == pytest.approx(size, abs=1e-6)
        earned += before * (opens[day] - follower[day - 1]) + size * (follower[day] - opens[day])
        before = size
    worth = equity_of(run, {FOLLOWER.asset_id: follower[-1]})
    assert worth - CAPITAL == pytest.approx(earned, abs=1.0)
    assert held[0] == 0


# --------------------------------------------------------------------------- #
# Classical statistical models: a hedge ratio that drifts
# --------------------------------------------------------------------------- #

NEAR, FAR = equity("NEAR"), equity("FAR")
TRAINED = 120


class _DriftingHedge(_OnCloses):
    """Trades a pair's innovation, with the ratio a fitted Kalman filter holds that day."""

    def __init__(self, model: LinearGaussianModel) -> None:
        super().__init__([NEAR.asset_id, FAR.asset_id], TRAINED + 1)
        self._model = model

    def decide(self, at: float) -> Iterable[Intent]:
        y, x = (self._closes[record.asset_id][-1] for record in (NEAR, FAR))
        step = kalman_filter(self._model, [[y]], [((x,),)])
        self._model = replace(
            self._model,
            initial_mean=step.filtered_means[-1],
            initial_covariance=step.filtered_covariances[-1],
        )
        score = step.innovations[0][0] / math.sqrt(step.innovation_covariances[0][0][0])
        units = 0.0 if abs(score) < 0.8 else -math.copysign(1000.0, score)
        ratio = step.filtered_means[-1][0]
        return tuple(
            Intent(
                SID,
                record.asset_id,
                Decimal(f"{quantity:.4f}"),
                timestamp=at,
                kind=IntentKind.TARGET_QUANTITY,
            )
            for record, quantity in ((NEAR, units), (FAR, -units * ratio))
        )

    def capture_state(self) -> Any:
        held = (self._model.initial_mean[0], self._model.initial_covariance[0][0])
        return {"closes": super().capture_state(), "ratio": list(held)}

    def restore_state(self, payload: Any, version: int) -> None:
        super().restore_state(payload["closes"], version)
        mean, variance = payload["ratio"]
        self._model = replace(self._model, initial_mean=(mean,), initial_covariance=((variance,),))


def test_a_pair_is_hedged_at_the_ratio_a_kalman_filter_holds() -> None:
    draws, xs = random.Random(12), _walk(13, 180)
    ratio, ys = 1.5, []
    for x in xs:
        ratio += 0.004 * draws.gauss(0.0, 1.0)
        ys.append(round(ratio * x + 0.5 * draws.gauss(0.0, 1.0), 2))
    fit = fit_time_varying_beta(
        ys[:TRAINED],
        [xs[:TRAINED]],
        intercept=Intercept.NONE,
        start={"beta_1_drift_variance": 1e-5, "observation_variance": 0.5},
        tolerance=1e-6,
        max_iterations=200,
        step=1e-4,
        maximum_condition=1e6,
    )
    trained = replace(
        fit.model,
        initial_mean=fit.filtered.filtered_means[-1],
        initial_covariance=fit.filtered.filtered_covariances[-1],
    )
    data = [*bars(NEAR.asset_id, ys), *bars(FAR.asset_id, xs)]
    run = through_every_driver(family([NEAR, FAR], data, lambda: _DriftingHedge(trained)))

    # The scalar filter of any textbook, from the fitted variances.
    drift, noise = trained.transition_covariance[0][0], trained.observation_covariance[0][0]
    mean, variance = trained.initial_mean[0], trained.initial_covariance[0][0]
    instants = [T0 + day * DAY for day in range(180)]
    held = [held_after(run, record.asset_id, instants) for record in (NEAR, FAR)]
    earned, sides = 0.0, set()
    for day in range(TRAINED, 179):
        variance += drift
        spread = xs[day] * variance * xs[day] + noise
        gain, surprise = variance * xs[day] / spread, ys[day] - mean * xs[day]
        mean, variance = mean + gain * surprise, (1.0 - gain * xs[day]) * variance
        score = surprise / math.sqrt(spread)
        units = 0.0 if abs(score) < 0.8 else (-1000.0 if score > 0 else 1000.0)
        assert float(held[0][day + 1]) == units
        assert float(held[1][day + 1]) == pytest.approx(-units * mean, abs=1e-4)
        # A bar opens where the last closed, so a decision is filled at the close it read.
        earned += units * (ys[day + 1] - ys[day] - mean * (xs[day + 1] - xs[day]))
        sides.add(units)
    worth = equity_of(run, {NEAR.asset_id: ys[-1], FAR.asset_id: xs[-1]})
    assert worth - CAPITAL == pytest.approx(earned, abs=0.1)
    assert sides == {-1000.0, 0.0, 1000.0}


# --------------------------------------------------------------------------- #
# Unsupervised learning: what a principal component leaves
# --------------------------------------------------------------------------- #

UNIVERSE = [equity(symbol) for symbol in ("PCA1", "PCA2", "PCA3", "PCA4", "PCA5", "PCA6")]


class _ComponentResidual(_OnCloses):
    """Buys the two that fell most, and sells the two that rose most, beside their component."""

    def __init__(self, structure: FactorStructure) -> None:
        super().__init__([record.asset_id for record in UNIVERSE], TRAINED + 1)
        self._loadings = {
            asset: structure.loadings.loading(asset, "pc_1") for asset in structure.assets
        }

    def decide(self, at: float) -> Iterable[Intent]:
        moved = {asset: math.log(closes[-1] / closes[-6]) for asset, closes in self._closes.items()}
        common = math.fsum(self._loadings[asset] * move for asset, move in moved.items())
        left = {asset: move - self._loadings[asset] * common for asset, move in moved.items()}
        ordered = sorted(left, key=lambda asset: (left[asset], asset))
        sides = dict(zip(ordered, (0.2, 0.2, 0.0, 0.0, -0.2, -0.2), strict=True))
        return tuple(_weight(asset, sides[asset], at) for asset in self._closes)


def test_a_book_trades_what_the_first_principal_component_leaves() -> None:
    draws, days = random.Random(14), 170
    betas, gaps = (0.7, 0.9, 1.0, 1.1, 1.2, 1.4), [0.0] * 6
    level, prices = 0.0, {record.asset_id: [100.0] for record in UNIVERSE}
    for _ in range(days - 1):
        level += 0.01 * draws.gauss(0.0, 1.0)
        for n, record in enumerate(UNIVERSE):
            gaps[n] = 0.8 * gaps[n] + 0.006 * draws.gauss(0.0, 1.0)
            prices[record.asset_id].append(round(100.0 * math.exp(betas[n] * level + gaps[n]), 2))
    returns = {
        asset: [math.log(b / a) for a, b in pairwise(p[:TRAINED])] for asset, p in prices.items()
    }
    covariance = CovarianceMatrix.sample(returns, currency="USD", period="1D", source="closes")
    component = principal_component_factors(
        covariance, factors=1, tolerance=1e-15, max_iterations=60
    )
    data = [bar for asset, closes in prices.items() for bar in bars(asset, closes)]
    run = through_every_driver(
        family(UNIVERSE, data, lambda: _ComponentResidual(component.structure))
    )

    # The leading eigenvector again, by repeated multiplication.
    names = sorted(returns)
    centred = [[r - statistics.fmean(returns[a]) for r in returns[a]] for a in names]
    matrix = [[math.fsum(map(float.__mul__, u, v)) for v in centred] for u in centred]
    vector = [1.0] * 6
    for _ in range(500):
        product = [math.fsum(m * v for m, v in zip(row, vector, strict=True)) for row in matrix]
        size = math.sqrt(math.fsum(p * p for p in product))
        vector = [p / size for p in product]
    for asset, entry in zip(names, vector, strict=True):
        assert component.structure.loadings.loading(asset, "pc_1") == pytest.approx(entry, rel=1e-9)
    instants = [T0 + day * DAY for day in range(days)]
    held = {asset: held_after(run, asset, instants) for asset in names}
    chosen = set()
    for day in range(TRAINED, days - 1):
        moved = [math.log(prices[a][day] / prices[a][day - 5]) for a in names]
        common = math.fsum(v * m for v, m in zip(vector, moved, strict=True))
        left = {a: m - v * common for a, m, v in zip(names, moved, vector, strict=True)}
        order = sorted(names, key=left.__getitem__)
        for place, asset in enumerate(order):
            side = 0.2 if place < 2 else (-0.2 if place > 3 else 0.0)
            worth = float(held[asset][day + 1]) * prices[asset][day]
            assert worth == pytest.approx(side * CAPITAL, abs=0.01)
        chosen.add(frozenset(order[:2]))
    assert len(chosen) > 5


# --------------------------------------------------------------------------- #
# Feature selection and an ensemble of models
# --------------------------------------------------------------------------- #

RANKED = [equity(symbol) for symbol in ("ENS1", "ENS2", "ENS3", "ENS4")]
CANDIDATES = {
    definition.feature_id: definition
    for definition in (
        FeatureDefinition("return_1", FeatureKind.RETURN, FeatureField.CLOSE, window=1),
        FeatureDefinition("momentum_5", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=5),
        FeatureDefinition("momentum_20", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=20),
        FeatureDefinition(
            "reversion_10", FeatureKind.MEAN_REVERSION, FeatureField.CLOSE, window=10
        ),
        FeatureDefinition("day", FeatureKind.DAY_OF_WEEK, FeatureField.CLOSE),
    )
}


@dataclass(frozen=True, slots=True)
class _Average:
    """A researcher's own model: the mean of a ridge regression and boosted trees."""

    members: tuple[RidgeRegression, GradientBoostedTrees]

    @property
    def model_kind(self) -> str:
        return "research:average"

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        return {"members": len(self.members)}

    def fit(self, training: TrainingSet, *, seed: int) -> Self:
        ridge, trees = self.members
        return type(self)((ridge.fit(training, seed=seed), trees.fit(training, seed=seed)))

    def predict(self, features: FeatureMatrix) -> tuple[float, ...]:
        first, second = (member.predict(features) for member in self.members)
        return tuple((a + b) / 2.0 for a, b in zip(first, second, strict=True))

    def capture(self) -> bytes:
        ridge, trees = self.members
        assert ridge.fitted is not None
        names = ridge.fitted.features
        kept = {
            "ridge": ridge.capture().decode("ascii"),
            "trees": trees.capture().decode("ascii"),
        }
        return canonical_capture(self.model_kind, self.hyperparameters(), names, kept)

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        kept = read_capture(artifact, "research:average").state
        ridge = RidgeRegression.restore(kept["ridge"].encode("ascii"))
        trees = GradientBoostedTrees.restore(kept["trees"].encode("ascii"))
        return restored(cls((ridge, trees)), artifact)


class _BestTwo:
    """A fifth of capital in each of the two highest scores: a book its cash can rotate whole."""

    def weights(self, scores: Mapping[str, float]) -> Mapping[str, Decimal]:
        best = sorted(scores, key=lambda asset: (-scores[asset], asset))[:2]
        return {asset: Decimal("0.2" if asset in best else "0") for asset in scores}


def _descend(node: TreeLeaf | TreeSplit, row: Sequence[float]) -> float:
    while isinstance(node, TreeSplit):
        node = node.left if row[node.feature] <= node.threshold else node.right
    return node.value


def test_an_ensemble_of_models_trades_the_features_a_corrected_test_kept() -> None:
    draws, days, cut = random.Random(15), 260, 200
    prices = {}
    for record in RANKED:
        path = [100.0]
        for day in range(1, days):
            back = path[-1] / path[-2] - 1.0 if day > 1 else 0.0
            path.append(round(path[-1] * math.exp(-0.45 * back + 0.012 * draws.gauss(0, 1)), 2))
        prices[record.asset_id] = path
    instants = [T0 + day * DAY for day in range(days)]

    def by_hand(asset: str, day: int) -> dict[str, float]:
        p = prices[asset]
        window = p[day - 9 : day + 1]
        return {
            "return_1": p[day] / p[day - 1] - 1.0,
            "momentum_5": p[day] / p[day - 5] - 1.0,
            "momentum_20": p[day] / p[day - 20] - 1.0,
            "reversion_10": (statistics.fmean(window) - p[day]) / statistics.stdev(window),
            "day": float((date(2024, 1, 2) + timedelta(days=day)).weekday()),
        }

    # The study: each candidate against the next day's return, before the cut alone.
    rows: dict[str, list[float]] = {name: [] for name in CANDIDATES}
    ahead: list[float] = []
    for asset in prices:
        features = {n: IncrementalFeature(d, "UTC") for n, d in CANDIDATES.items()}
        for day in range(cut - 1):
            values = {n: f.update(instants[day], prices[asset][day]) for n, f in features.items()}
            if day >= 20:
                for name, value in values.items():
                    assert value is not None
                    rows[name].append(value)
                ahead.append(prices[asset][day + 1] / prices[asset][day] - 1.0)
    p_values = {
        name: math.erfc(abs(rank_correlation(column, ahead)) * math.sqrt(len(ahead) / 2.0))
        for name, column in rows.items()
    }
    kept = tuple(sorted(correct_p_values(p_values, Correction.HOLM, 0.001).rejected))
    assert "return_1" in kept and "day" not in kept and "momentum_20" not in kept

    training = TrainingSet(
        FeatureMatrix(kept, tuple(zip(*(rows[name] for name in kept), strict=True))),
        tuple(ahead),
    )
    untrained = _Average(
        (
            RidgeRegression(penalty=1e-4, intercept=True, maximum_condition=1e8),
            GradientBoostedTrees(
                loss=BoostingLoss.SQUARED,
                trees=8,
                learning_rate=0.3,
                depth=2,
                minimum_leaf=20,
                subsample=1.0,
            ),
        )
    )
    artifact = untrained.fit(training, seed=1).capture()

    def make() -> Staged:
        signal = ModelSignal(
            _Average.restore(artifact),
            tuple(CANDIDATES[name] for name in kept),
            tuple(prices),
            "UTC",
        )
        return Staged(
            SID,
            signal=signal,
            construction=_BestTwo(),
            expression=TargetWeightIntents(MARKET),
            trade_from=instants[cut],
        )

    data = [bar for asset, closes in prices.items() for bar in bars(asset, closes)]
    run = through_every_driver(family(RANKED, data, make))

    # Each prediction again: a dot product, and a walk down every tree.
    ridge, trees = _Average.restore(artifact).members
    assert ridge.fitted is not None and trees.fitted is not None
    held = {asset: held_after(run, asset, instants) for asset in prices}
    assert all(held[asset][cut] == 0 for asset in prices)
    for day in range(cut, days - 1):
        scores = {}
        for asset in prices:
            named = by_hand(asset, day)
            row = [named[name] for name in kept]
            linear = ridge.fitted.intercept + math.fsum(
                c * v for c, v in zip(ridge.fitted.coefficients, row, strict=True)
            )
            boosted = trees.fitted.base + math.fsum(
                _descend(tree, row) for tree in trees.fitted.trees
            )
            scores[asset] = (linear + boosted) / 2.0
        best = sorted(scores, key=scores.__getitem__)[2:]
        for asset in prices:
            worth = float(held[asset][day + 1]) * prices[asset][day]
            target = 0.2 * CAPITAL if asset in best else 0.0
            assert worth == pytest.approx(target, abs=0.01)
