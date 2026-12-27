"""Books: capital moved between strategies, and constructions traded (v4.4, W34, ADR-0096).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` lists the families and what holds each. The first
two here are meta-strategies: one divides capital between its members by the risk each has
been running, the other by a published regime. The rest are constructions that had been
worked out and never traded: risk parity, maximum diversification, and the market's book
tilted by a view. Each trades through every driver, and what it holds is worked out here
from the prices alone.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable, Iterable
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest

from alphalab.allocation import StrategyCapitalSet
from alphalab.alt_data import (
    ExternalObservation,
    ObservationSource,
    build_observation_set,
    delivery_schedule,
)
from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import MARKET
from alphalab.common.point_in_time import AvailabilityBasis, PointInTimeStamp, VisibilityRule
from alphalab.portfolio_optimizer import (
    BlackLittermanModel,
    ConstraintSet,
    ConstructionProblem,
    EquilibriumPrior,
    ExposureRange,
    InvestorView,
    MaximumDiversification,
    MeanVariance,
    MinimumVariance,
    RiskParity,
    SolverSettings,
    WeightBounds,
    black_litterman,
)
from alphalab.rebalancing import (
    CalendarTrigger,
    FixedCapital,
    Period,
    RebalanceExecution,
    RebalanceView,
    RebalancingStrategy,
)
from alphalab.strategy import ObservationReceived
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, SliceClosed
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import (
    CAPITAL,
    DAY,
    T0,
    bars,
    book,
    equity_of,
    held_after,
    through_every_driver,
)
from tests.integration.harness import START_CASH, equity

D = Decimal
HOUR = 3_600.0


def _walk(seed: int, days: int, vol: float) -> list[float]:
    draws, price, out = random.Random(seed), 100.0, []
    for _ in range(days):
        price *= 1.0 + vol * draws.gauss(0.0, 1.0)
        out.append(round(price, 2))
    return out


def _capital(asker: str, member: str, amount: Decimal, at: float) -> Intent:
    return Intent(asker, member, amount, timestamp=at, kind=IntentKind.CAPITAL)


# --------------------------------------------------------------------------- #
# Dynamic capital allocation: each member's risk, read from its own book
# --------------------------------------------------------------------------- #

TREND, REVERT, RISK = "TREND", "REVERT", "RISK"
TRADED = {TREND: equity("TRND"), REVERT: equity("RVRT")}
DIVIDED = D(900_000)
WATCHED = 20


class _Member(BaseStrategy):
    """Follows, or fades, its asset's last five days with six tenths of its capital."""

    def __init__(self, sid: str, sign: int) -> None:
        self._sid = sid
        self._sign = sign
        self._closes: list[float] = []

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id == TRADED[self._sid].asset_id:
            self._closes = [*self._closes, float(event.bar.close)][-6:]
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if len(self._closes) < 6:
            return ()
        rose = self._closes[-1] >= self._closes[0]
        side = D("0.6") * self._sign * (1 if rose else -1)
        asset, at, kind = TRADED[self._sid].asset_id, event.timestamp, IntentKind.TARGET_WEIGHT
        return (Intent(self._sid, asset, side, timestamp=at, kind=kind),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return list(self._closes)

    def restore_state(self, payload: Any, version: int) -> None:
        self._closes = list(payload)


class _InverseVolatility(BaseStrategy):
    """Each tenth close, gives each member capital in inverse proportion to its own risk.

    A member's return of a day is what it held at the last close, at the day's change of
    price, over the capital it had: read from its book, never from its asset.
    """

    def __init__(self) -> None:
        self._closes: dict[str, float] = {}
        self._last: dict[str, tuple[float, float, float]] = {}
        self._returns: dict[str, list[float]] = {sid: [] for sid in TRADED}
        self._seen = 0

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._closes[event.bar.asset_id] = float(event.bar.close)
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        self._seen += 1
        assert context.capital.members == (REVERT, TREND)
        for sid, record in TRADED.items():
            close = self._closes[record.asset_id]
            if sid in self._last:
                quantity, before, had = self._last[sid]
                earned = quantity * (close - before) / had
                self._returns[sid] = [*self._returns[sid], earned][-WATCHED:]
            given = context.capital.of(sid)
            assert given is not None
            units = context.capital.holdings(sid).quantity(record.asset_id)
            self._last[sid] = (float(units), close, float(given))
        if self._seen <= WATCHED + 5 or self._seen % 10:
            return ()
        calm = {sid: 1.0 / statistics.stdev(self._returns[sid]) for sid in TRADED}
        whole = sum(calm.values())
        return tuple(
            _capital(
                RISK,
                sid,
                (DIVIDED * D(repr(calm[sid] / whole))).quantize(D("0.01")),
                event.timestamp,
            )
            for sid in TRADED
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        last = {sid: list(row) for sid, row in self._last.items()}
        return {
            "closes": dict(self._closes),
            "last": last,
            "returns": {sid: list(row) for sid, row in self._returns.items()},
            "seen": self._seen,
        }

    def restore_state(self, payload: Any, version: int) -> None:
        self._closes = dict(payload["closes"])
        self._last = {sid: (row[0], row[1], row[2]) for sid, row in payload["last"].items()}
        self._returns = {sid: list(row) for sid, row in payload["returns"].items()}
        self._seen = payload["seen"]


def test_capital_is_divided_by_the_risk_each_member_has_been_running() -> None:
    days = 90
    closes = {
        TREND: _walk(41, days, 0.02),
        # Calm for half the run, and then four times as wild.
        REVERT: [*_walk(42, 45, 0.006)],
    }
    wild = _walk(43, 45, 0.025)
    closes[REVERT] += [round(closes[REVERT][-1] * price / 100.0, 2) for price in wild]
    start = {TREND: D(450_000), REVERT: D(450_000)}
    data = [bar for sid, record in TRADED.items() for bar in bars(record.asset_id, closes[sid])]
    run = through_every_driver(
        book(
            TRADED.values(),
            data,
            lambda: {
                RISK: _InverseVolatility(),
                TREND: _Member(TREND, 1),
                REVERT: _Member(REVERT, -1),
            },
            capital=start,
            allocator=RISK,
        )
    )

    given = dict(start)
    held = dict.fromkeys(TRADED, 0.0)
    returns: dict[str, list[float]] = {sid: [] for sid in TRADED}
    path, earned = [], 0.0
    stood: dict[str, tuple[float, float]] = {}
    for day in range(days):
        if day:
            for sid in TRADED:
                move = closes[sid][day] - closes[sid][day - 1]
                # A bar opens where the last one closed: the day's trades were at that close.
                earned += held[sid] * move
        after = {sid: float(q) for sid, q in _held(run, day).items()}
        assert after == pytest.approx(held, abs=1e-5)
        if day:
            for sid in TRADED:
                quantity, had = stood[sid]
                returns[sid].append(quantity * (closes[sid][day] - closes[sid][day - 1]) / had)
        stood = {sid: (held[sid], float(given[sid])) for sid in TRADED}
        if day + 1 > WATCHED + 5 and (day + 1) % 10 == 0:
            calm = {sid: 1.0 / statistics.stdev(returns[sid][-WATCHED:]) for sid in TRADED}
            given = {sid: D(f"{900_000 * calm[sid] / sum(calm.values()):.2f}") for sid in TRADED}
            path.append((day, given))
        if day >= 5:
            for sid, sign in ((TREND, 1), (REVERT, -1)):
                side = sign if closes[sid][day] >= closes[sid][day - 5] else -sign
                held[sid] = 0.6 * side * float(given[sid]) / closes[sid][day]
    set_ = [e for e in run.pipeline.allocation.events if isinstance(e, StrategyCapitalSet)]
    assert [(round((e.timestamp - T0) / DAY), e.strategy_id) for e in set_] == [
        (day, sid) for day, _ in path for sid in TRADED
    ]
    for event, (_, amounts) in zip(set_, (row for row in path for _ in TRADED), strict=True):
        assert float(event.capital) == pytest.approx(float(amounts[event.strategy_id]), abs=0.02)
    # What was calm had the larger share, until it was not.
    assert path[0][1][REVERT] > 2 * path[0][1][TREND]
    assert path[-1][1][REVERT] < path[-1][1][TREND]
    worth = equity_of(run, {record.asset_id: closes[sid][-1] for sid, record in TRADED.items()})
    assert worth - CAPITAL == pytest.approx(earned, abs=1.0)


def _held(run: Any, day: int) -> dict[str, Decimal]:
    return {
        sid: held_after(run, record.asset_id, [T0 + day * DAY])[0] for sid, record in TRADED.items()
    }


# --------------------------------------------------------------------------- #
# Regime-conditioned allocation: capital follows a published figure
# --------------------------------------------------------------------------- #

GROWTH, SAFETY, REGIME = "GROWTH", "SAFETY", "REGIME"
OWNED = {GROWTH: equity("STOX"), SAFETY: equity("BNDS")}
#: Less than half the account in all, so its cash can pay for a move before the sales do.
EVEN = {GROWTH: D(225_000), SAFETY: D(225_000)}
SPLITS = {1: {GROWTH: D(350_000), SAFETY: D(100_000)}, 0: {GROWTH: D(50_000), SAFETY: D(400_000)}}
SOURCE = ObservationSource("synthetic", None, None, None)
#: Day the figure is for, the evening it was published, and what it said.
FIGURES = ((0, 4, 1), (10, 14, 0), (20, 24, 0), (30, 34, 1))


class _Owner(BaseStrategy):
    """Holds nine tenths of its capital in its asset, whatever that capital is."""

    def __init__(self, sid: str) -> None:
        self._sid = sid

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        asset, at, kind = OWNED[self._sid].asset_id, event.timestamp, IntentKind.TARGET_WEIGHT
        return (Intent(self._sid, asset, D("0.9"), timestamp=at, kind=kind),)


class _Regime(BaseStrategy):
    """Moves the capital to growth when the published figure says so, and away when not."""

    def on_observation(
        self, context: StrategyContext, event: ObservationReceived
    ) -> Iterable[Intent]:
        assert isinstance(event.record, ExternalObservation)
        split = SPLITS[int(event.record.value)]
        return tuple(_capital(REGIME, sid, split[sid], event.timestamp) for sid in split)


def test_capital_follows_a_published_regime_and_never_the_day_it_is_for() -> None:
    days = 45
    closes = {GROWTH: _walk(44, days, 0.01), SAFETY: _walk(45, days, 0.003)}
    figures = [
        ExternalObservation(
            "macro",
            "US",
            "growth_regime",
            D(value),
            "flag",
            PointInTimeStamp(T0 + of * DAY, T0 + known * DAY + HOUR, AvailabilityBasis.DECLARED),
            SOURCE,
            None,
            1,
        )
        for of, known, value in FIGURES
    ]
    schedule = RunSchedule.of(
        observations=delivery_schedule(
            build_observation_set("regime", figures, SOURCE), VisibilityRule.PUBLICATION
        )
    )
    data = [bar for sid, record in OWNED.items() for bar in bars(record.asset_id, closes[sid])]
    run = through_every_driver(
        book(
            OWNED.values(),
            data,
            lambda: {
                GROWTH: _Owner(GROWTH),
                SAFETY: _Owner(SAFETY),
                REGIME: _Regime(),
            },
            capital=EVEN,
            allocator=REGIME,
            subscriptions=("slices", "observations"),
            schedule=schedule,
        )
    )

    # Known an hour after day ``known``'s close, so first acted on at the next day's, and
    # filled at the open after it.
    for day in range(1, days):
        split = EVEN
        for _, known, value in FIGURES:
            if known < day - 1:
                split = SPLITS[value]
        for sid, record in OWNED.items():
            worth = float(held_after(run, record.asset_id, [T0 + day * DAY])[0])
            assert worth * closes[sid][day - 1] == pytest.approx(
                0.9 * float(split[sid]), abs=0.01
            ), (day, sid)


# --------------------------------------------------------------------------- #
# Constructions: risk parity, minimum variance, maximum diversification
# --------------------------------------------------------------------------- #

BUILT = "BUILT"
SETTINGS = SolverSettings(1e-10, 1e-10, 500)
LOOKBACK = 60


def _rebalancer(
    assets: Iterable[str], model: Any, trigger: Any, capital: Decimal
) -> RebalancingStrategy:
    return RebalancingStrategy(
        BUILT,
        assets=tuple(sorted(assets)),
        model=model,
        triggers=(trigger,),
        capital=FixedCapital(capital),
        quantum=D(1),
        terms=MARKET,
        execution=RebalanceExecution.SIMULTANEOUS,
    )


class _OnTheSample:
    """A stated objective on the sample covariance of the closes the slice can see."""

    def __init__(self, objective: Any) -> None:
        self._objective = objective

    def problem(self, view: RebalanceView) -> ConstructionProblem | None:
        closes = {
            asset: [float(bar.close) for bar in view.context.history.bars(asset, LOOKBACK + 1)]
            for asset in view.assets
        }
        if min(map(len, closes.values())) <= LOOKBACK:
            return None
        returns = {a: [y / x - 1.0 for x, y in pairwise(series)] for a, series in closes.items()}
        covariance = CovarianceMatrix.sample(returns, currency="USD", period="1D", source="closes")
        constraints = ConstraintSet(ExposureRange.exactly(1.0), WeightBounds.long_only(1.0))
        return ConstructionProblem(covariance, self._objective, constraints, SETTINGS)


#: What is the same for every name an optimal book holds, from its weight, its covariance
#: with the book and its own volatility: the condition that makes the book the best one.
SAME: dict[str, tuple[Any, Callable[[float, float, float], float]]] = {
    "risk parity": (RiskParity(None), lambda weight, shared, vol: weight * shared),
    "minimum variance": (MinimumVariance(), lambda weight, shared, vol: shared),
    "maximum diversification": (MaximumDiversification(), lambda weight, shared, vol: shared / vol),
}


@pytest.mark.parametrize("named", SAME)
def test_a_constructed_book_holds_the_condition_that_makes_it_the_best_one(named: str) -> None:
    objective, condition = SAME[named]
    days = 155
    names = [equity(symbol) for symbol in ("RPA", "RPB", "RPC", "RPD")]
    draws, closes = random.Random(46), {record.asset_id: [100.0] for record in names}
    vols = dict(zip(closes, (0.004, 0.009, 0.014, 0.022), strict=True))
    for _ in range(days - 1):
        shared = draws.gauss(0.0, 1.0)
        for asset, vol in vols.items():
            move = vol * (0.5 * shared + 0.87 * draws.gauss(0.0, 1.0))
            closes[asset].append(round(closes[asset][-1] * (1.0 + move), 2))
    data = [bar for asset, series in closes.items() for bar in bars(asset, series)]
    run = through_every_driver(
        book(
            names,
            data,
            lambda: {
                BUILT: _rebalancer(
                    closes,
                    _OnTheSample(objective),
                    CalendarTrigger(Period.MONTH, zone="UTC"),
                    D(400_000),
                )
            },
            capital={BUILT: START_CASH},
            subscriptions=("slices", "fills"),
        )
    )
    strategy = run.pipeline.strategy.strategies[BUILT].instance
    assert isinstance(strategy, RebalancingStrategy) and len(strategy.records) == 3
    for record in strategy.records:
        day = round((record.instant - T0) / DAY)
        # What it holds once the orders have filled, valued where they were decided.
        weights = {
            asset: float(held_after(run, asset, [T0 + (day + 1) * DAY])[0])
            * series[day]
            / 400_000.0
            for asset, series in closes.items()
        }
        moves = {
            asset: [series[d] / series[d - 1] - 1.0 for d in range(day - LOOKBACK + 1, day + 1)]
            for asset, series in closes.items()
        }
        reached = {}
        for asset in moves:
            with_book = sum(
                weights[other] * statistics.covariance(moves[asset], moves[other])
                for other in moves
            )
            reached[asset] = condition(weights[asset], with_book, statistics.stdev(moves[asset]))
        held = [value for asset, value in reached.items() if weights[asset] > 0.01]
        assert sum(weights.values()) == pytest.approx(1.0, abs=0.003)
        assert held == pytest.approx([statistics.fmean(held)] * len(held), rel=0.01)
        assert len(held) >= 2
        # A name left out would only have made the book worse.
        left_out = [value for asset, value in reached.items() if weights[asset] <= 0.01]
        assert all(value > statistics.fmean(held) for value in left_out)


# --------------------------------------------------------------------------- #
# Black-Litterman: the market's book, tilted by a view
# --------------------------------------------------------------------------- #

SIGMA = [[0.040, 0.012, 0.008], [0.012, 0.090, 0.015], [0.008, 0.015, 0.0625]]
AVERSION, TAU, DOUBT, OUTPERFORMS = 2.5, 0.05, 0.0004, 0.04
MARKET_WORTH = (500, 300, 200)


class _TiltsTheMarket:
    """The equilibrium book, and from ``stated`` on the same with one relative view in it."""

    def __init__(self, stated: float) -> None:
        self._stated = stated

    def problem(self, view: RebalanceView) -> ConstructionProblem:
        assets = view.assets
        covariance = CovarianceMatrix.from_rows(
            assets, SIGMA, currency="USD", period="1Y", source="stated", observations=None
        )
        worth = {a: D(w) for a, w in zip(assets, MARKET_WORTH, strict=True)}
        legs = {assets[1]: 1.0, assets[0]: -1.0}
        views = (InvestorView("second over first", legs, OUTPERFORMS, DOUBT),)
        posterior = black_litterman(
            BlackLittermanModel(
                covariance,
                EquilibriumPrior(worth, "USD", AVERSION),
                TAU,
                views if view.instant >= self._stated else (),
            )
        )
        return ConstructionProblem(
            covariance,
            MeanVariance(posterior.posterior_returns, AVERSION),
            ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(-1.0, 1.0)),
            SETTINGS,
        )


def test_a_view_tilts_the_markets_book_along_the_view_and_nowhere_else() -> None:
    days, stated = 12, T0 + 6 * DAY
    names = [equity(symbol) for symbol in ("BLA", "BLB", "BLC")]
    ordered = sorted(record.asset_id for record in names)
    prices = dict(zip(ordered, (40.0, 25.0, 80.0), strict=True))
    data = [bar for asset, price in prices.items() for bar in bars(asset, [price] * days)]
    run = through_every_driver(
        book(
            names,
            data,
            lambda: {
                BUILT: _rebalancer(ordered, _TiltsTheMarket(stated), EverySlice(), D(500_000))
            },
            capital={BUILT: START_CASH},
            subscriptions=("slices", "fills"),
        )
    )
    # With no view the equilibrium's own answer is the market. One relative view moves the
    # book along itself by (tau / aversion) (q - p'pi) / (tau p'Sp + omega), and nothing else:
    # its legs sum to nothing, so the book stays fully invested by itself.
    market = [worth / sum(MARKET_WORTH) for worth in MARKET_WORTH]
    along = [-1.0, 1.0, 0.0]
    implied = [AVERSION * sum(s * w for s, w in zip(row, market, strict=True)) for row in SIGMA]
    spread = sum(p * r for p, r in zip(along, implied, strict=True))
    variance = sum(along[i] * SIGMA[i][j] * along[j] for i in range(3) for j in range(3))
    tilt = TAU / AVERSION * (OUTPERFORMS - spread) / (TAU * variance + DOUBT)
    assert abs(tilt) > 0.02
    for day in range(1, days):
        for n, asset in enumerate(ordered):
            weight = market[n] + (tilt * along[n] if day > 6 else 0.0)
            units = float(held_after(run, asset, [T0 + day * DAY])[0])
            assert units == pytest.approx(weight * 500_000.0 / prices[asset], abs=1.0), (day, n)


class EverySlice:
    """A trigger that fires at every slice."""

    def rendering(self) -> list[str]:
        return ["trigger=every_slice"]

    def fires(self, moment: Any, memory: str | None) -> tuple[bool, str | None]:
        return True, memory
