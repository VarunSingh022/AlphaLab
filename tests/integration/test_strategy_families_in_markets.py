"""A strategy of each derivative and microstructure family that no other test trades (v4.4, W34).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` lists the families and what holds each. Here:
index volatility sold against its members', a calendar spread rolled, a perpetual carried
against its coin, one coin on two venues, order flow read from a book, and two share
classes held to what a lender lends and charges. Each trades through every driver and is
held to arithmetic done here from the prices, the terms and nothing the engine computed.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import combinations, pairwise
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import (
    ScheduledBorrowFee,
    ScheduledExpiry,
    ScheduledFundingRate,
)
from alphalab.common.instant import Instant
from alphalab.conventions import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType, Side
from alphalab.execution import FillTiming, ProportionalFee, VenueExecution
from alphalab.execution.costs import FREE, QuotedHalfSpread
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import LatencyPricing
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.market.bar import IntervalUnit, TimeFrame
from alphalab.market.depth import BookSide, DepthSnapshot, DepthUpdate, LevelChange
from alphalab.market.events import DepthReceived
from alphalab.market.level import OrderBookLevel
from alphalab.options import OptionContract, dividend_yield, implied_volatility
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, SliceClosed
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import (
    CAPITAL,
    DAY,
    SID,
    T0,
    bars,
    equity_of,
    family,
    held_after,
    through_every_driver,
)
from tests.integration.harness import equity, quote

D = Decimal
ONE = LotSpecification(D(1), D(1))
EIGHT_HOURS = TimeFrame(8, IntervalUnit.HOUR)


def _order(asset: str, quantity: Decimal, at: float) -> Intent:
    """Trade ``quantity`` of ``asset`` now, signed."""

    return Intent(SID, asset, quantity, timestamp=at)


class _Closes(BaseStrategy):
    """Keeps every close it hears, and decides at each slice."""

    def __init__(self) -> None:
        self._closes: dict[str, list[float]] = {}

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._closes.setdefault(event.bar.asset_id, []).append(float(event.bar.close))
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {asset: list(closes) for asset, closes in self._closes.items()}

    def restore_state(self, payload: Any, version: int) -> None:
        self._closes = {asset: list(closes) for asset, closes in payload.items()}


# --------------------------------------------------------------------------- #
# Options: dispersion
# --------------------------------------------------------------------------- #

SPOTS = {symbol: equity(symbol) for symbol in ("XIDX", "MEM1", "MEM2", "MEM3")}
SHARES = {"MEM1": 0.5, "MEM2": 0.3, "MEM3": 0.2}
#: Two months: the vols each month's options are quoted at, the index's first.
MONTHS = (
    {"XIDX": 0.27, "MEM1": 0.30, "MEM2": 0.25, "MEM3": 0.35},
    {"XIDX": 0.20, "MEM1": 0.30, "MEM2": 0.25, "MEM3": 0.35},
)
MONTH = 20


def _bs(spot: float, strike: float, vol: float, days: int, call: bool) -> float:
    """Black and Scholes at a rate of nothing."""

    if days == 0:
        return max(0.0, spot - strike if call else strike - spot)
    sigma = vol * math.sqrt(days / 365.0)
    d1 = math.log(spot / strike) / sigma + sigma / 2.0
    first, second = (0.5 * math.erfc(-d / math.sqrt(2.0)) for d in (d1, d1 - sigma))
    return spot * first - strike * second if call else strike * (1 - second) - spot * (1 - first)


def _implied_correlation(vols: dict[str, float]) -> float:
    own = sum((SHARES[m] * vols[m]) ** 2 for m in SHARES)
    cross = sum(2 * SHARES[a] * SHARES[b] * vols[a] * vols[b] for a, b in combinations(SHARES, 2))
    return (vols["XIDX"] ** 2 - own) / cross


class _Dispersion(_Closes):
    """Sells the index's straddle for its members' when they imply a correlation over a half."""

    def __init__(self, options: dict[tuple[int, str, OptionType], InstrumentRecord]) -> None:
        super().__init__()
        self._options = options

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        for month in range(len(MONTHS)):
            if event.timestamp != T0 + month * MONTH * DAY:
                continue
            vols = {symbol: self._vol(month, symbol, event.timestamp) for symbol in SPOTS}
            if _implied_correlation(vols) <= 0.5:
                return ()
            index = self._closes[SPOTS["XIDX"].asset_id][-1]
            sizes = {"XIDX": D(-10)}
            for member, share in SHARES.items():
                spot = self._closes[SPOTS[member].asset_id][-1]
                sizes[member] = D(round(10 * share * index / spot))
            return tuple(
                _order(self._options[month, symbol, kind].asset_id, size, event.timestamp)
                for symbol, size in sizes.items()
                for kind in OptionType
            )
        return ()

    def _vol(self, month: int, symbol: str, at: float) -> float:
        found = []
        for kind in OptionType:
            record = self._options[month, symbol, kind]
            assert isinstance(record.terms, OptionTerms)
            contract = OptionContract(
                SPOTS[symbol].asset_id,
                record.terms.strike,
                record.terms.expires_at,
                kind,
                ExerciseStyle.EUROPEAN,
                100,
            )
            price, spot = (
                Decimal(str(self._closes[asset][-1]))
                for asset in (record.asset_id, SPOTS[symbol].asset_id)
            )
            found.append(
                implied_volatility(contract, price, spot, 0.0, at, carry=dividend_yield(0.0)).value
            )
        return statistics.fmean(found)


def test_index_volatility_is_sold_against_its_members_when_correlation_is_dear() -> None:
    draws, days = random.Random(20), len(MONTHS) * MONTH + 1
    common = [0.011 * draws.gauss(0.0, 1.0) for _ in range(days)]
    spots: dict[str, list[float]] = {}
    for member in SHARES:
        spots[member] = [100.0]
        for day in range(1, days):
            move = common[day] + 0.012 * draws.gauss(0.0, 1.0)
            spots[member].append(round(spots[member][-1] * math.exp(move), 2))
    spots["XIDX"] = [
        round(10.0 * sum(SHARES[m] * spots[m][day] for m in SHARES), 2) for day in range(days)
    ]

    options, strikes, data, expiries = {}, {}, [], []
    for symbol, closes in spots.items():
        data += bars(SPOTS[symbol].asset_id, closes)
        for month, vols in enumerate(MONTHS):
            listed, expiry = month * MONTH, (month + 1) * MONTH
            strike = strikes[month, symbol] = float(round(closes[listed]))
            for kind in OptionType:
                record = options[month, symbol, kind] = InstrumentRecord(
                    f"{symbol}-{month}-{kind.name}",
                    AssetType.OPTION,
                    "XCBO",
                    "USD",
                    economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM, lot=ONE),
                    last_trade_at=T0 + (expiry - 1) * DAY,
                    terms=OptionTerms(
                        option_type=kind,
                        strike=D(str(strike)),
                        exercise_style=ExerciseStyle.EUROPEAN,
                        settlement=SettlementStyle.CASH,
                        deliverable=Deliverable(SPOTS[symbol].asset_id, D(100)),
                        expires_at=T0 + expiry * DAY,
                        automatic_exercise=AutomaticExercise(D(0)),
                    ),
                )
                quoted = [
                    round(_bs(closes[d], strike, vols[symbol], expiry - d, kind.name == "CALL"), 2)
                    for d in range(listed, expiry)
                ]
                data += bars(record.asset_id, quoted, start=T0 + listed * DAY)
                expiries.append(
                    ScheduledExpiry(
                        OptionExpiry(record.asset_id, D(str(closes[expiry]))), T0 + expiry * DAY
                    )
                )
    run = through_every_driver(
        family(
            [*SPOTS.values(), *options.values()],
            data,
            lambda: _Dispersion(options),
            schedule=RunSchedule.of(expiries=expiries),
        )
    )

    # The vols are this test's own, so is the correlation they imply: dear, then cheap.
    assert [_implied_correlation(vols) > 0.5 for vols in MONTHS] == [True, False]
    earned, traded = 0.0, set()
    for symbol in spots:
        size = -10 if symbol == "XIDX" else round(10 * SHARES[symbol] * spots["XIDX"][0] / 100.0)
        for kind in OptionType:
            asset, call = options[0, symbol, kind].asset_id, kind.name == "CALL"
            traded.add(asset)
            assert held_after(run, asset, [T0 + DAY]) == [size]
            paid = round(
                _bs(spots[symbol][0], strikes[0, symbol], MONTHS[0][symbol], MONTH, call), 2
            )
            final = _bs(spots[symbol][MONTH], strikes[0, symbol], 0.0, 0, call)
            earned += size * 100 * (final - paid)
    assert {fill.asset_id for fill in run.pipeline.fills} == traded, "the cheap month is not traded"
    assert equity_of(run, {}) - CAPITAL == pytest.approx(earned, abs=0.01)


# --------------------------------------------------------------------------- #
# Futures: a calendar spread, rolled
# --------------------------------------------------------------------------- #

TONNES = InstrumentEconomics(D(10), SettlementModel.FUTURES_VARIATION, lot=ONE)
#: Each month's last day of trading.
LAST_DAYS = (30, 60, 90)
DELIVERIES = tuple(
    InstrumentRecord(
        f"CU{n}", AssetType.FUTURE, "XLME", "USD", economics=TONNES, last_trade_at=T0 + last * DAY
    )
    for n, last in enumerate(LAST_DAYS)
)
LOOKBACK = 12


class _CalendarSpread(_Closes):
    """Buys or sells the nearest pair of months, as one order, when its spread is stretched."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        day = round((event.timestamp - T0) / DAY)
        pair = 0 if day < LAST_DAYS[0] - 3 else 1
        # The first pair alone holds the first month, and the second alone the third.
        held = (
            context.holdings.quantity(DELIVERIES[0].asset_id),
            -context.holdings.quantity(DELIVERIES[2].asset_id),
        )
        wanted = [D(0), D(0)]
        near, far = (self._closes.get(leg.asset_id, []) for leg in DELIVERIES[pair : pair + 2])
        if min(len(near), len(far)) >= LOOKBACK:
            recent = zip(near[-LOOKBACK:], far[-LOOKBACK:], strict=True)
            spreads = [first - second for first, second in recent]
            score = (spreads[-1] - statistics.fmean(spreads)) / statistics.stdev(spreads)
            wanted[pair] = D(0) if abs(score) < 1.0 else D(-4) if score > 0 else D(4)
        return [
            Intent(
                SID,
                f"CAL-{n}",
                wanted[n] - held[n],
                timestamp=event.timestamp,
                kind=IntentKind.PACKAGE,
                legs=(
                    Leg(DELIVERIES[n].asset_id, D(1)),
                    Leg(DELIVERIES[n + 1].asset_id, D(-1)),
                ),
            )
            for n in (0, 1)
            if wanted[n] != held[n]
        ]


def _curve(days: int) -> list[list[float]]:
    """Three months of one metal: a level they share, and spreads that wander and return."""

    draws, level, gaps = random.Random(21), 9_000.0, [0.0, 0.0]
    curve: list[list[float]] = [[], [], []]
    for _ in range(days):
        level *= math.exp(0.01 * draws.gauss(0.0, 1.0))
        gaps = [0.8 * gap + 6.0 * draws.gauss(0.0, 1.0) for gap in gaps]
        prices = (level, level + 40.0 + gaps[0], level + 80.0 + gaps[0] + gaps[1])
        for month, price in zip(curve, prices, strict=True):
            month.append(round(price, 2))
    return curve


def test_a_calendar_spread_is_traded_whole_and_rolled_before_its_near_month_ends() -> None:
    days = LAST_DAYS[1] - 1
    curve = _curve(days)
    data = [
        bar
        for n, record in enumerate(DELIVERIES)
        for bar in bars(record.asset_id, curve[n][: LAST_DAYS[n]])
    ]
    run = through_every_driver(family(DELIVERIES, data, _CalendarSpread))

    # Each pair's spreads held after each day, from its own prices alone.
    spreads = [[a - b for a, b in zip(curve[n], curve[n + 1], strict=True)] for n in (0, 1)]
    held = [[0] * days, [0] * days]
    for day in range(days - 1):
        pair = 0 if day < LAST_DAYS[0] - 3 else 1
        recent = spreads[pair][: day + 1][-LOOKBACK:]
        if len(recent) == LOOKBACK:
            score = (recent[-1] - statistics.fmean(recent)) / statistics.stdev(recent)
            held[pair][day + 1] = 0 if abs(score) < 1.0 else (-4 if score > 0 else 4)
    instants = [T0 + day * DAY for day in range(days)]
    legs = [held_after(run, record.asset_id, instants) for record in DELIVERIES]
    assert legs[0] == held[0]
    assert legs[1] == [second - first for first, second in zip(*held, strict=True)]
    assert legs[2] == [-second for second in held[1]]
    # A bar opens where the last one closed, so each spread is traded where it was decided.
    earned = sum(
        10 * held[n][day] * (spreads[n][day] - spreads[n][day - 1])
        for n in (0, 1)
        for day in range(1, days)
    )
    assert equity_of(run, {}) - CAPITAL == pytest.approx(earned, abs=0.01)
    assert {-4, 0, 4} == set(held[0]) == set(held[1])
    last = [
        fill.filled_at for fill in run.pipeline.fills if fill.asset_id == DELIVERIES[0].asset_id
    ]
    assert max(last) < T0 + LAST_DAYS[0] * DAY


# --------------------------------------------------------------------------- #
# Crypto: a perpetual carried against its coin
# --------------------------------------------------------------------------- #

COIN = InstrumentRecord("COIN", AssetType.CRYPTO, "VENA", "USD")
PERPETUAL = InstrumentRecord(
    "COIN-PERP",
    AssetType.CRYPTO,
    "VENA",
    "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.PERPETUAL),
)


class _Carry(_Closes):
    """Holds the coin and sells its perpetual while the perpetual's premium pays for it."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        coin, perpetual = (self._closes[r.asset_id][-1] for r in (COIN, PERPETUAL))
        premium = perpetual / coin - 1.0
        held = context.holdings.quantity(COIN.asset_id)
        if held == 0 and premium > 0.004:
            units = Decimal(f"{0.4 * CAPITAL / coin:.3f}")
        elif held > 0 and premium < 0.0005:
            units = -held
        else:
            return ()
        return (
            _order(COIN.asset_id, units, event.timestamp),
            _order(PERPETUAL.asset_id, -units, event.timestamp),
        )


def test_a_perpetual_is_carried_against_its_coin_and_paid_its_funding() -> None:
    draws, steps, eight = random.Random(39), 150, DAY / 3
    coin, perpetual, premium, level = [], [], 0.0, 40_000.0
    for _ in range(steps):
        level *= math.exp(0.012 * draws.gauss(0.0, 1.0))
        premium = 0.93 * premium + 0.0011 * draws.gauss(0.0, 1.0)
        coin.append(round(level, 2))
        perpetual.append(round(level * (1.0 + premium), 2))
    # What is paid at each instant was set by the premium eight hours before it.
    rates = [D(0)] + [
        Decimal(f"{(perpetual[n] / coin[n] - 1.0) / 3.0:.6f}") for n in range(steps - 1)
    ]
    fundings = [
        ScheduledFundingRate(PERPETUAL.asset_id, rate, T0 + n * eight)
        for n, rate in enumerate(rates)
        if n
    ]
    data = [
        replace(bar, timestamp=T0 + n * eight, timeframe=EIGHT_HOURS)
        for record, prices in ((COIN, coin), (PERPETUAL, perpetual))
        for n, bar in enumerate(bars(record.asset_id, prices))
    ]
    run = through_every_driver(
        family([COIN, PERPETUAL], data, _Carry, schedule=RunSchedule.of(funding_rates=fundings))
    )

    held, earned, funded, entries = 0.0, 0.0, 0.0, 0
    for n in range(steps):
        # Funding falls due before the instant's trades, on what was held, at the last mark.
        if n:
            received = held * perpetual[n - 1] * float(rates[n])
            funded += round(received, 2)
            gap = perpetual[n - 1] / coin[n - 1] - 1.0
            if held == 0 and gap > 0.004:
                held, entries = round(0.4 * CAPITAL / coin[n - 1], 3), entries + 1
            elif held > 0 and gap < 0.0005:
                held = 0.0
            earned += held * ((coin[n] - coin[n - 1]) - (perpetual[n] - perpetual[n - 1]))
        assert held_after(run, COIN.asset_id, [T0 + n * eight]) == [D(str(held))]
        assert held_after(run, PERPETUAL.asset_id, [T0 + n * eight]) == [D(str(-held))]
    worth = equity_of(run, {COIN.asset_id: coin[-1]})
    assert worth - CAPITAL == pytest.approx(earned + funded, abs=0.05)
    assert entries == 4 and funded > 0


# --------------------------------------------------------------------------- #
# Crypto: one coin on two venues
# --------------------------------------------------------------------------- #

ELSEWHERE = InstrumentRecord("COIN", AssetType.CRYPTO, "VENB", "USD")
#: What each venue takes of a trade's value.
TAKEN = {"VENA": D("0.0010"), "VENB": D("0.0004")}


class _TwoVenues(_Closes):
    """Buys five coins where they are cheap and sells them where dear, past both venues' fees."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        here, there = (self._closes[r.asset_id][-1] for r in (COIN, ELSEWHERE))
        gap, held = there / here - 1.0, context.holdings.quantity(COIN.asset_id)
        if held == 0 and abs(gap) > 0.005:
            wanted = D(5) if gap > 0 else D(-5)
        elif held != 0 and gap * float(held) < 0.0005 * 5:
            wanted = D(0)
        else:
            return ()
        return (
            _order(COIN.asset_id, wanted - held, event.timestamp),
            _order(ELSEWHERE.asset_id, held - wanted, event.timestamp),
        )


def test_one_coin_on_two_venues_is_traded_past_what_each_venue_takes() -> None:
    draws, days = random.Random(23), 120
    here, there, level, gap = [], [], 40_000.0, 0.0
    for _ in range(days):
        level *= math.exp(0.01 * draws.gauss(0.0, 1.0))
        gap = 0.8 * gap + 0.0035 * draws.gauss(0.0, 1.0)
        here.append(round(level, 2))
        there.append(round(level * (1.0 + gap), 2))

    def fees(config: RunConfig) -> RunConfig:
        venues = {
            code: VenueExecution(
                ExecutionSimulator(cost_model=replace(FREE, fee_model=ProportionalFee(taken)))
            )
            for code, taken in TAKEN.items()
        }
        return replace(config, pipeline=replace(config.pipeline, venues=venues))

    data = [*bars(COIN.asset_id, here), *bars(ELSEWHERE.asset_id, there)]
    run = through_every_driver(family([COIN, ELSEWHERE], data, _TwoVenues, configure=fees))

    held, earned, sides = 0, 0.0, set()
    for day in range(1, days):
        gap, before = there[day - 1] / here[day - 1] - 1.0, held
        if held == 0 and abs(gap) > 0.005:
            held = 5 if gap > 0 else -5
        elif held and gap * held < 0.0005 * 5:
            held = 0
        if held != before:
            sides.add(held)
            # Filled where it was decided, less what each venue takes of its own trade.
            for price, code in ((here[day - 1], "VENA"), (there[day - 1], "VENB")):
                earned -= round(5 * price * float(TAKEN[code]), 2)
        earned += held * ((here[day] - here[day - 1]) - (there[day] - there[day - 1]))
        instant = [T0 + day * DAY]
        assert held_after(run, COIN.asset_id, instant) == [held]
        assert held_after(run, ELSEWHERE.asset_id, instant) == [-held]
    worth = equity_of(run, {COIN.asset_id: here[-1], ELSEWHERE.asset_id: there[-1]})
    assert worth - CAPITAL == pytest.approx(earned, abs=0.1)
    assert sides == {-5, 0, 5}


# --------------------------------------------------------------------------- #
# Microstructure: order-flow imbalance, read from a book
# --------------------------------------------------------------------------- #

FLOW = equity("FLOW")
READINGS = 20


class _OrderFlow(BaseStrategy):
    """Holds the side the last twenty changes of the best prices pushed toward."""

    def __init__(self) -> None:
        self._best: tuple[Decimal, ...] = ()
        self._flows: list[Decimal] = []

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        assert isinstance(event, DepthReceived)
        bid, ask = event.book.bids[0], event.book.asks[0]
        best = (bid.price, bid.size, ask.price, ask.size)
        if self._best:
            old_bid, old_bids, old_ask, old_asks = self._best
            bought = (bid.size if bid.price >= old_bid else D(0)) - (
                old_bids if bid.price <= old_bid else D(0)
            )
            sold = (ask.size if ask.price <= old_ask else D(0)) - (
                old_asks if ask.price >= old_ask else D(0)
            )
            self._flows = [*self._flows, bought - sold][-READINGS:]
        self._best = best
        if len(self._flows) < READINGS:
            return ()
        flow = sum(self._flows, D(0))
        side = D(0) if abs(flow) < 300 else D(100) if flow > 0 else D(-100)
        kind = IntentKind.TARGET_QUANTITY
        return (Intent(SID, FLOW.asset_id, side, timestamp=event.timestamp, kind=kind),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {"best": [str(v) for v in self._best], "flows": [str(v) for v in self._flows]}

    def restore_state(self, payload: Any, version: int) -> None:
        self._best = tuple(D(value) for value in payload["best"])
        self._flows = [D(value) for value in payload["flows"]]


def test_order_flow_is_read_from_the_book_and_pays_the_side_it_takes() -> None:
    draws, steps = random.Random(24), 400
    mid, books = 5_000, []
    records: list[DepthSnapshot | DepthUpdate] = []
    book: dict[BookSide, dict[int, int]] = {BookSide.BID: {}, BookSide.ASK: {}}
    for step in range(steps):
        # A move of a cent one step in four; the sizes near the touch change at every one.
        mid += draws.choice((-1, 0, 0, 0, 0, 0, 0, 1))
        wanted = {
            BookSide.BID: {mid - n: draws.randint(100, 400) for n in (1, 2, 3)},
            BookSide.ASK: {mid + n: draws.randint(100, 400) for n in (1, 2, 3)},
        }
        changes = [
            LevelChange(side, D(price) / 100, D(wanted[side].get(price, 0)))
            for side in BookSide
            for price in sorted(set(book[side]) | set(wanted[side]))
            if book[side].get(price) != wanted[side].get(price)
        ]
        at = T0 + step * 0.25
        if step:
            records.append(DepthUpdate(FLOW.asset_id, at, step + 1, tuple(changes), "XNAS", "USD"))
        else:
            bids, asks = (
                tuple(
                    OrderBookLevel(D(price) / 100, D(size), 1)
                    for price, size in sorted(wanted[side].items(), reverse=side is BookSide.BID)
                )
                for side in (BookSide.BID, BookSide.ASK)
            )
            records.append(DepthSnapshot(FLOW.asset_id, at, 1, bids, asks, "XNAS", "USD"))
        book = wanted
        books.append(
            (mid - 1, wanted[BookSide.BID][mid - 1], mid + 1, wanted[BookSide.ASK][mid + 1])
        )

    def touch(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(cost_model=replace(FREE, spread_model=QuotedHalfSpread()))
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    run = through_every_driver(
        family(
            [FLOW],
            records,
            _OrderFlow,
            subscriptions=("depth",),
            timing=FillTiming.NEXT_EVENT,
            configure=touch,
        )
    )

    # Each change's push, by the sizes and prices of the two books it is between.
    pushes = []
    for (b0, bs0, a0, as0), (b1, bs1, a1, as1) in pairwise(books):
        up = bs1 if b1 > b0 else bs1 - bs0 if b1 == b0 else -bs0
        down = as1 if a1 < a0 else as1 - as0 if a1 == a0 else -as0
        pushes.append(up - down)
    held, cash, trades = 0, 0.0, 0
    for step in range(1, steps):
        flow = sum(pushes[step - 1 - READINGS : step - 1]) if step > READINGS else 0
        side = held if step <= READINGS else 0 if abs(flow) < 300 else 100 if flow > 0 else -100
        if side != held:
            bid, _, ask, _ = books[step]
            cash -= (side - held) * (ask if side > held else bid) / 100.0
            held, trades = side, trades + 1
        assert held_after(run, FLOW.asset_id, [T0 + step * 0.25]) == [held]
    assert equity_of(run, {}) - CAPITAL == pytest.approx(cash, abs=0.01)
    assert trades > 20


# --------------------------------------------------------------------------- #
# Latency: a race against another venue's own repricing
# --------------------------------------------------------------------------- #

SIGNAL, STALE = equity("FAST"), equity("SLOW")
#: How long an order takes to arrive, in nanoseconds.
ON_ITS_WAY = 900


class _Races(BaseStrategy):
    """Trades the slower venue the way the faster one has just moved, a hundred at a time."""

    def __init__(self) -> None:
        self._last: Decimal | None = None

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SIGNAL.asset_id:
            return ()
        before, self._last = self._last, event.quote.bid
        if before is None:
            return ()
        side = D(100) if self._last > before else D(-100)
        return (_order(STALE.asset_id, side, event.quote.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return None if self._last is None else str(self._last)

    def restore_state(self, payload: Any, version: int) -> None:
        self._last = None if payload is None else D(payload)


def test_a_race_is_won_or_lost_by_the_nanosecond_the_order_arrives_in() -> None:
    draws, base = random.Random(37), int(T0) * 1_000_000_000
    fast, slow = 10_000, 10_000
    data = [
        quote(SIGNAL.asset_id, Instant(nanoseconds=base), D(fast) / 100, D("0.02")),
        quote(STALE.asset_id, Instant(nanoseconds=base + 1), D(slow) / 100, D("0.02")),
    ]
    expected = []
    for race in range(1, 61):
        moved = base + race * 1_000_000
        step = draws.choice((-5, 5))
        fast += step
        data.append(quote(SIGNAL.asset_id, Instant(nanoseconds=moved), D(fast) / 100, D("0.02")))
        # The slower venue shows its price again every ninety nanoseconds or so, and moves it
        # somewhere from half a microsecond to a microsecond and a half after the faster one.
        follows, met, at = moved + draws.randrange(500, 1_500), None, moved
        while at < moved + 2_000:
            at += draws.randrange(60, 120)
            shown = slow + (step if at >= follows else 0)
            data.append(quote(STALE.asset_id, Instant(nanoseconds=at), D(shown) / 100, D("0.02")))
            if met is None and at >= moved + ON_ITS_WAY:
                met = shown + (1 if step > 0 else -1)
        slow += step
        assert met is not None
        expected.append((step > 0, D(met) / 100))

    def late(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(
            cost_model=replace(FREE, spread_model=QuotedHalfSpread()),
            latency_model=ConstantLatency(ON_ITS_WAY / 1e9),
        )
        pipeline = replace(
            config.pipeline,
            simulator=simulator,
            latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
        )
        return replace(config, pipeline=pipeline)

    run = through_every_driver(
        family(
            [SIGNAL, STALE],
            data,
            _Races,
            subscriptions=("quotes",),
            timing=FillTiming.SAME_EVENT,
            configure=late,
        )
    )
    paid = [(fill.side is Side.BUY, fill.price) for fill in run.pipeline.fills]
    assert paid == expected
    # Won where the stale price was still shown, lost where the venue had moved: some of each.
    level, won = 10_000, 0
    for bought, price in paid:
        won += price == D(level + (1 if bought else -1)) / 100
        level += 5 if bought else -5
    assert 10 < won < 50


# --------------------------------------------------------------------------- #
# Arbitrage within its limits: two classes of one company's shares
# --------------------------------------------------------------------------- #

VOTING = equity("VOT")
#: Lent at two percent, and from day 30 at twenty-five and in smaller size.
LENT = ((-1, D(3000), D("0.02")), (30, D(1200), D("0.25")))
PLAIN = InstrumentRecord(
    "NVT",
    AssetType.EQUITY,
    "XNAS",
    "USD",
    borrow=BorrowTerms(
        tuple(BorrowAvailability(T0 + day * DAY, units, rate) for day, units, rate in LENT),
        DayCount.ACT_360,
    ),
)
TICKET = D("0.0005")


class _ShareClasses(_Closes):
    """Sells the dear class for the other while the gap pays the fees and fifteen days' borrow."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        cheap, dear = (self._closes[r.asset_id][-1] for r in (VOTING, PLAIN))
        borrow = context.universe.borrow(PLAIN.asset_id)
        assert borrow is not None
        available, rate = borrow
        assert available is not None
        gap, held = dear / cheap - 1.0, -context.holdings.quantity(PLAIN.asset_id)
        cost = 4 * float(TICKET) + float(rate) * 15.0 / 360.0
        if held == 0 and gap > cost + 0.01:
            wanted = min(available, D(math.floor(0.3 * CAPITAL / dear)))
        elif held > 0 and gap > 0.002:
            wanted = min(held, available)
        else:
            wanted = D(0)
        if wanted == held:
            return ()
        return (
            _order(VOTING.asset_id, wanted - held, event.timestamp),
            _order(PLAIN.asset_id, held - wanted, event.timestamp),
        )


def test_share_classes_are_arbitraged_within_what_is_lent_and_what_it_costs() -> None:
    draws, days = random.Random(29), 75
    cheap, dear, level, gap = [], [], 80.0, 0.0
    for _ in range(days):
        level *= math.exp(0.01 * draws.gauss(0.0, 1.0))
        gap = 0.88 * gap + 0.007 * draws.gauss(0.0, 1.0)
        cheap.append(round(level, 2))
        dear.append(round(level * (1.0 + gap), 2))

    def costs(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(cost_model=replace(FREE, fee_model=ProportionalFee(TICKET)))
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    first = datetime.fromtimestamp(T0, UTC).date()
    charged = [
        ScheduledBorrowFee(
            first + timedelta(days=day), first + timedelta(days=day + 1), T0 + day * DAY + 3_600.0
        )
        for day in range(days - 1)
    ]
    data = [*bars(VOTING.asset_id, cheap), *bars(PLAIN.asset_id, dear)]
    run = through_every_driver(
        family(
            [VOTING, PLAIN],
            data,
            _ShareClasses,
            schedule=RunSchedule.of(borrow_fees=charged),
            configure=costs,
        )
    )

    held, earned, entries, cut = 0, 0.0, 0, False
    cent = D("0.01")
    for day in range(1, days):
        _, units, rate = LENT[1] if day - 1 >= LENT[1][0] else LENT[0]
        gap, before = dear[day - 1] / cheap[day - 1] - 1.0, held
        if held == 0 and gap > 4 * 0.0005 + float(rate) * 15.0 / 360.0 + 0.01:
            held, entries = min(int(units), math.floor(0.3 * CAPITAL / dear[day - 1])), entries + 1
        elif held and gap > 0.002:
            held = min(held, int(units))
            cut = cut or held < before
        elif held:
            held = 0
        # The day before's fee, an hour after its close, on what was then short.
        due = D(before) * D(str(dear[day - 1])) * rate / 360
        earned -= float(due.quantize(cent, ROUND_HALF_EVEN))
        for price in (cheap[day - 1], dear[day - 1]):
            fee = D(abs(held - before)) * D(str(price)) * TICKET
            earned -= float(fee.quantize(cent, ROUND_HALF_EVEN))
        earned += held * ((cheap[day] - cheap[day - 1]) - (dear[day] - dear[day - 1]))
        instant = [T0 + day * DAY]
        assert held_after(run, PLAIN.asset_id, instant) == [-held]
        assert held_after(run, VOTING.asset_id, instant) == [held]
    worth = equity_of(run, {VOTING.asset_id: cheap[-1], PLAIN.asset_id: dear[-1]})
    assert worth - CAPITAL == pytest.approx(earned, abs=0.02)
    assert entries == 3 and cut
