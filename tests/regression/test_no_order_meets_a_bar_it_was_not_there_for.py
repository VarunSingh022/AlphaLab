"""A bar shows its open and range only to orders that were in the market for all of it (V44-F27).

A bar is published when it closes, so its open, high and low are from before it
arrives. An order is given them only when it was already in the market as the bar
opened. Until v4.4 any order working when a bar arrived was given all of it: one
decided at another instrument's close of the same instant filled at an open from
that morning, a price from before it was decided.

By hand, two daily shares, A and B, whose bars close at the same instants, A's
first. The strategy decides on A's bar of day 1 and trades B, whose bars are:

=====  ====  ====  =====  =====
day    open  high  low    close
=====  ====  ====  =====  =====
0      50    51    49     50
1      40    60    39     58
2      59    61    58.50  60
3      62    64    44     63
=====  ====  ====  =====  =====

* **A market order** under ``NEXT_OPEN`` fills at day 2's open, 59: the next one
  after the decision. It filled at 40, day 1's. Under ``NEXT_EVENT`` it fills at
  B's next event, whose close is 58, as it always has.
* **A limit order** to buy at 45 is not filled by day 1's low of 39, which came
  before it, and fills at 45 on day 3.
* **A stop** to buy at 59 was passed by day 1's high of 60 before it was placed.
  Day 1 closed below it, so it is reached at day 2's open, 59.
* **An opening-auction order** takes part in day 2's opening, and a closing one in
  day 2's close, never in day 1's.

The same holds inside a bar: for an order decided at a quote, by a timer or at a
finer bar, the close alone is from after it. A bar shorter than its interval
still opened when the one before it closed, and a day's open is its session's
when the venue's calendar is declared.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    BacktestResult,
    ExecutionPlan,
    MarketDataset,
    PausedReplay,
    ReplayBacktest,
    ReplayResult,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import AssetType, OrderType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.auction import AuctionReopening
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, LatencyPricing
from alphalab.execution.queue import PriceTimeQueue
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.controls import (
    AuctionInterest,
    AuctionTieBreak,
    AuctionUncross,
    TradingControls,
    TradingHalt,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_trading_controls
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
    sized_quote,
)

D = Decimal
A, B, FUND = equity("AAA"), equity("BBB"), InstrumentRecord("GLOBAL", AssetType.FUND, "XFND", "USD")
NAMES = {A.asset_id: "A", B.asset_id: "B", FUND.asset_id: "FUND"}
DAY, MINUTE = 86_400.0, 60.0
T0 = 1_767_657_600.0
SAME, NEXT, OPEN = FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT, FillTiming.NEXT_OPEN
HELD = pytest.mark.parametrize("timing", [NEXT, OPEN], ids=lambda t: t.value)
EVERY = pytest.mark.parametrize("timing", list(FillTiming), ids=lambda t: t.value)


def bar(
    record: InstrumentRecord, at: float, prices: str, frame: TimeFrame, volume: str = "10000"
) -> Bar:
    """A bar from its open, high, low and close."""

    opened, high, low, close = map(Decimal, prices.split())
    return Bar(record.asset_id, at, opened, high, low, close, D(volume), None, None, frame)


def mark(record: InstrumentRecord, at: float, price: str) -> Quote:
    return sized_quote(record.asset_id, at, D(price), D("10000"))


def limit(price: str, force: TimeInForce = TimeInForce.GTC) -> OrderTerms:
    return OrderTerms(OrderType.LIMIT, limit_price=D(price), time_in_force=force)


def stop(price: str, then: str | None = None) -> OrderTerms:
    kind = OrderType.STOP if then is None else OrderType.STOP_LIMIT
    return OrderTerms(
        kind,
        limit_price=None if then is None else D(then),
        stop_price=D(price),
        time_in_force=TimeInForce.GTC,
    )


class Decides(BaseStrategy):
    """Buys ten of one instrument at the events, timers or fills it is told to."""

    def __init__(self, plan: Mapping[tuple[str, float], Intent]) -> None:
        self._plan = dict(plan)

    def _at(self, name: str, at: float) -> Iterable[Intent]:
        intent = self._plan.get((name, at))
        return () if intent is None else (replace(intent, timestamp=at),)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at(f"{NAMES[event.bar.asset_id]} {event.bar.timeframe.code}", event.timestamp)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at(f"{NAMES[event.quote.asset_id]} quote", event.timestamp)

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        return self._at("timer", event.timestamp)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("slice", event.timestamp)


def buy(terms: OrderTerms = MARKET, record: InstrumentRecord = B, quantity: str = "10") -> Intent:
    return Intent("S", record.asset_id, D(quantity), terms=terms, timestamp=0.0)


def configured(
    timing: FillTiming,
    calendars: VenueCalendars | None = None,
    latency: float | None = None,
    controls: TradingControls | None = None,
) -> Any:
    model = None if latency is None else ExecutionSimulator(latency_model=ConstantLatency(latency))
    base = backtest_config("S", simulator=model)
    listed = registry_of(A, B, FUND)
    return replace(
        base,
        pipeline=replace(
            base.pipeline,
            fill_timing=timing,
            instruments=listed if controls is None else declare_trading_controls(listed, controls),
            calendars=VenueCalendars() if calendars is None else calendars,
            latency_pricing=LatencyPricing.STAMP
            if latency is None
            else LatencyPricing.POST_LATENCY_EVENT,
        ),
    )


def run(
    records: Iterable[Bar | Quote],
    plan: Mapping[tuple[str, float], Intent],
    timing: FillTiming,
    *,
    schedule: RunSchedule | None = None,
    calendars: VenueCalendars | None = None,
    latency: float | None = None,
    controls: TradingControls | None = None,
    **driver: Any,
) -> BacktestResult:
    result: BacktestResult = BacktestEngine.run(
        configured(timing, calendars, latency, controls),
        MarketDataset.of("BARS", tuple(records)),
        running_strategy_state("S", Decides(plan)),
        context_factory,
        schedule=RunSchedule() if schedule is None else schedule,
        **driver,
    )
    return result


def fills(result: BacktestResult, unit: float = DAY) -> list[tuple[float, Decimal]]:
    """Each fill's day (or minute) after the first and its price."""

    return [((r.timestamp - T0) / unit, r.fill_price) for r in result.state.execution.history]


# --------------------------------------------------------------------------- #
# Two daily shares whose bars close at the same instants
# --------------------------------------------------------------------------- #

FLAT = "10 10 10 10"
DAYS = ("50 51 49 50", "40 60 39 58", "59 61 58.50 60", "62 64 44 63")
DAILY = [bar(B, T0, DAYS[0], TimeFrame.D1)] + [
    each
    for day, prices in enumerate(DAYS[1:], start=1)
    for each in (
        bar(A, T0 + day * DAY, FLAT, TimeFrame.D1),
        bar(B, T0 + day * DAY, prices, TimeFrame.D1),
    )
]
AT_A = ("A 1d", T0 + DAY)
OPG, CLS = TimeInForce.OPG, TimeInForce.CLS


@pytest.mark.parametrize(
    ("terms", "timing", "expected"),
    [
        (MARKET, OPEN, [(2.0, D("59"))]),
        (MARKET, NEXT, [(1.0, D("58"))]),
        # A same-event order in another instrument meets that one's last price (V44-F24).
        (MARKET, SAME, [(1.0, D("50"))]),
        (limit("45"), OPEN, [(3.0, D("45"))]),
        (limit("45"), NEXT, [(3.0, D("45"))]),
        (limit("45"), SAME, [(3.0, D("45"))]),
        # Its limit is above day 1's close, which it is there for from the close on.
        (limit("58"), NEXT, [(1.0, D("58"))]),
        # Under NEXT_OPEN the close it was decided at is not the next bar: day 3 reaches it.
        (limit("58"), OPEN, [(3.0, D("58"))]),
        (stop("59"), OPEN, [(2.0, D("59"))]),
        (stop("59"), NEXT, [(2.0, D("59"))]),
        (stop("59"), SAME, [(2.0, D("59"))]),
        # Triggered by day 2's open of 59, it buys at 59 or better: day 2's open.
        (stop("59", then="59.50"), NEXT, [(2.0, D("59"))]),
        (OrderTerms(OrderType.MARKET, time_in_force=OPG), NEXT, [(2.0, D("59"))]),
        (OrderTerms(OrderType.MARKET, time_in_force=CLS), NEXT, [(2.0, D("60"))]),
        (OrderTerms(OrderType.MARKET, time_in_force=OPG), SAME, [(2.0, D("59"))]),
        (OrderTerms(OrderType.MARKET, time_in_force=CLS), OPEN, [(2.0, D("60"))]),
    ],
)
def test_an_order_decided_at_a_close_is_not_filled_from_the_day_it_closed(
    terms: OrderTerms, timing: FillTiming, expected: list[tuple[float, Decimal]]
) -> None:
    assert fills(run(DAILY, {AT_A: buy(terms)}, timing)) == expected


@HELD
def test_a_sale_is_held_to_the_same_rule(timing: FillTiming) -> None:
    """Sold at 60.50: day 1's high of 60 is short of it and day 2's 61 is not."""

    held = {("B 1d", T0): buy(), AT_A: buy(limit("60.50"), quantity="-10")}
    result = run(DAILY, held, timing)
    assert fills(result)[-1] == (2.0, D("60.50"))
    short = {("B 1d", T0): buy(), AT_A: buy(limit("59.50"), quantity="-10")}
    # Day 1's high passed 59.50 before it was placed; day 2 opens at 59 and passes it.
    assert fills(run(DAILY, short, timing))[-1] == (2.0, D("59.50"))


@EVERY
def test_an_order_decided_at_its_own_assets_bar_meets_the_next_one_whole(
    timing: FillTiming,
) -> None:
    """Day 1 is all after day 0's close: its low of 39 fills a bid of 45, at the open."""

    result = run(DAILY, {("B 1d", T0): buy(limit("45"))}, timing)
    assert fills(result) == [(1.0, D("40"))]


# --------------------------------------------------------------------------- #
# Inside a bar: a quote, a timer, a finer bar
# --------------------------------------------------------------------------- #


def minutes(*rows: tuple[float, str, str]) -> list[Bar | Quote]:
    """B's records, each its minute, a bar's interval or ``quote``, and its prices."""

    made: list[Bar | Quote] = []
    for at, kind, prices in rows:
        instant = T0 + at * MINUTE
        made.append(
            mark(B, instant, prices)
            if kind == "quote"
            else bar(B, instant, prices, TimeFrame.parse(kind))
        )
    return made


@pytest.mark.parametrize(
    ("terms", "timing", "expected"),
    [
        # The minute opened at 101 before the order at its fiftieth second.
        (MARKET, OPEN, [(1.0, D("100.60"))]),
        (MARKET, NEXT, [(1.0, D("100.60"))]),
        # Its low of 99 came before it too; the next minute's comes after.
        (limit("100"), OPEN, [(2.0, D("100"))]),
        (limit("100"), NEXT, [(2.0, D("100"))]),
        (limit("100"), SAME, [(2.0, D("100"))]),
        # The high of 101.50 was before the stop at 101 was placed; the next is 102.
        (stop("101"), NEXT, [(2.0, D("101"))]),
        (stop("101"), SAME, [(2.0, D("101"))]),
    ],
)
def test_an_order_decided_at_a_quote_meets_the_close_of_the_bar_it_is_inside(
    terms: OrderTerms, timing: FillTiming, expected: list[tuple[float, Decimal]]
) -> None:
    records = minutes(
        (50 / 60, "quote", "100.50"),
        (1, "1m", "101 101.50 99 100.60"),
        (2, "1m", "100.60 102 99.50 101"),
    )
    decided = {("B quote", T0 + 50.0): buy(terms)}
    assert fills(run(records, decided, timing), MINUTE) == expected


def test_a_resting_order_fills_at_its_limit_when_the_close_is_through_it() -> None:
    """There from the fiftieth second, the market closed below it: it was the bid that traded."""

    records = minutes((50 / 60, "quote", "100.50"), (1, "1m", "101 101 99 99.75"))
    decided = {("B quote", T0 + 50.0): buy(limit("100"))}
    for timing in FillTiming:
        assert fills(run(records, decided, timing), MINUTE) == [(1.0, D("100"))]


@HELD
def test_a_timer_inside_a_bar_never_trades_at_the_bars_open(timing: FillTiming) -> None:
    records = minutes((0, "1m", "100 100 100 100"), (1, "1m", "101 101 99 100.60"))
    timed = RunSchedule.of(timers=[TimerEvent("event", T0 + 30.0, "rebalance", "once")])
    result = run(records, {("timer", T0 + 30.0): buy()}, timing, schedule=timed)
    assert fills(result, MINUTE) == [(1.0, D("100.60"))]


@EVERY
def test_a_coarser_bar_shows_an_order_from_a_finer_one_its_close_alone(timing: FillTiming) -> None:
    """Placed at the third minute, bidding 98: the five minutes' low of 97 was in the second."""

    steady = "100 100 100 100"
    records = minutes(
        (0, "5m", steady),
        (1, "1m", steady),
        (2, "1m", "100 100 97 100"),
        (3, "1m", steady),
        (4, "1m", steady),
        (5, "1m", steady),
        (5, "5m", "100 100 97 100"),
        (6, "1m", "100 100 98 99"),
        (10, "5m", "100 100 96 97"),
    )
    decided = {("B 1m", T0 + 3 * MINUTE): buy(limit("98"))}
    assert fills(run(records, decided, timing), MINUTE) == [(6.0, D("98"))]
    # One placed before the five minutes began was there for all of them.
    earlier = {("B 5m", T0): buy(limit("96.50"))}
    assert fills(run(records, earlier, timing), MINUTE) == [(10.0, D("96.50"))]


def test_a_stop_limit_is_a_limit_order_only_from_its_trigger() -> None:
    """Triggered at 102 in the fourth minute, it bids 98: the five minutes' low of 97 was before."""

    steady = "100 100 100 100"
    records = minutes(
        (0, "5m", steady),
        (2, "1m", "100 100 97 100"),
        (4, "1m", "100 102 100 102"),
        (5, "5m", "100 102 97 101"),
        (6, "1m", "101 101 97.50 99"),
    )
    decided = {("B 5m", T0): buy(stop("102", then="98"))}
    for timing in FillTiming:
        assert fills(run(records, decided, timing), MINUTE) == [(6.0, D("98"))]


# --------------------------------------------------------------------------- #
# When a bar opened
# --------------------------------------------------------------------------- #


HALF_AN_HOUR = (
    bar(B, T0, "100 100 100 100", TimeFrame.H1),
    bar(B, T0 + 1800.0, "101 103 99 102", TimeFrame.H1),
)


def test_a_bar_shorter_than_its_interval_opened_when_the_one_before_closed() -> None:
    """A session's last hour is half of one: an order from the bar before is there for all of it."""

    decided = {("B 1h", T0): buy()}
    assert fills(run(HALF_AN_HOUR, decided, OPEN), MINUTE) == [(30.0, D("101"))]
    bid = {("B 1h", T0): buy(limit("99.50"))}
    for timing in FillTiming:
        assert fills(run(HALF_AN_HOUR, bid, timing), MINUTE) == [(30.0, D("99.50"))]


NEW_YORK = ZoneInfo("America/New_York")
WEEKDAYS = {day: (SessionWindow(time(9, 30), time(16, 0)),) for day in range(5)}
XNAS = MarketCalendar("XNAS", "America/New_York", WEEKDAYS)
STATED = VenueCalendars({"XNAS": XNAS})


def ny(day: int, hour: int, minute: int = 0) -> float:
    return datetime(2026, 1, day, hour, minute, tzinfo=NEW_YORK).timestamp()


#: Monday 5 and Tuesday 6 January 2026: B's days, and A's quotes at three instants of Tuesday.
SESSIONS: list[Bar | Quote] = [
    bar(B, ny(5, 16), "100 100 100 100", TimeFrame.D1),
    mark(A, ny(6, 8), "10"),
    mark(A, ny(6, 9, 30), "10"),
    mark(A, ny(6, 12), "10"),
    bar(B, ny(6, 16), "103 106 102 105", TimeFrame.D1),
]


@pytest.mark.parametrize(
    ("decided_at", "calendars", "expected"),
    [
        (ny(6, 8), STATED, "103"),  # before the open
        (ny(6, 9, 30), STATED, "103"),  # as it opened
        (ny(6, 12), STATED, "105"),  # hours after it
        # With no calendar nothing says the session had not opened by then.
        (ny(6, 8), None, "105"),
        (ny(6, 12), None, "105"),
        # A calendar that does not state the day says as much.
        (
            ny(6, 8),
            VenueCalendars({"XNAS": replace(XNAS, coverage=(date(2027, 1, 1), date(2028, 1, 1)))}),
            "105",
        ),
        # Nor does one with no session in the bar.
        (
            ny(6, 8),
            VenueCalendars({"XNAS": replace(XNAS, holidays=frozenset({date(2026, 1, 6)}))}),
            "105",
        ),
        # A venue open round the clock opened its day as the last one closed.
        (ny(6, 8), VenueCalendars({"XNAS": MarketCalendar.continuous("XNAS", "UTC")}), "105"),
    ],
    ids=["pre-open", "at-open", "midday", "none-8", "none-12", "unstated", "holiday", "24h"],
)
def test_a_days_open_is_its_sessions(
    decided_at: float, calendars: VenueCalendars | None, expected: str
) -> None:
    result = run(SESSIONS, {("A quote", decided_at): buy()}, OPEN, calendars=calendars)
    assert [r.fill_price for r in result.state.execution.history] == [D(expected)]


@EVERY
@pytest.mark.parametrize("calendars", [STATED, None], ids=["calendar", "none"])
def test_an_auction_order_placed_at_midday_is_late_for_the_opening_and_not_the_close(
    timing: FillTiming, calendars: VenueCalendars | None
) -> None:
    days = [*SESSIONS, bar(B, ny(7, 16), "107 109 106 108", TimeFrame.D1)]
    for force, expected in ((OPG, (ny(7, 16), D("107"))), (CLS, (ny(6, 16), D("105")))):
        placed = buy(OrderTerms(OrderType.MARKET, time_in_force=force))
        result = run(days, {("A quote", ny(6, 12)): placed}, timing, calendars=calendars)
        (filled,) = result.state.execution.history
        assert (filled.timestamp, filled.fill_price) == expected


def test_a_month_is_met_whole_only_by_an_order_from_before_it() -> None:
    """A month's bar has no fixed length: it opened when the last one closed."""

    month = TimeFrame.MN1
    records: list[Bar | Quote] = [
        bar(B, T0, "100 100 100 100", month),
        mark(A, T0 + 10 * DAY, "10"),
        bar(B, T0 + 30 * DAY, "103 106 102 105", month),
    ]
    assert fills(run(records, {("B 1M", T0): buy()}, OPEN)) == [(30.0, D("103"))]
    inside = {("A quote", T0 + 10 * DAY): buy()}
    assert fills(run(records, inside, OPEN)) == [(30.0, D("105"))]
    # With no month before it a bar can be thirty-one days long: a decision on its second is inside.
    first: list[Bar | Quote] = [
        mark(B, T0, "100"),
        mark(A, T0 + DAY, "10"),
        bar(B, T0 + 31 * DAY, "103 106 102 105", month),
    ]
    second_day = {("A quote", T0 + DAY): buy()}
    assert fills(run(first, second_day, OPEN)) == [(31.0, D("105"))]


# --------------------------------------------------------------------------- #
# A halt that lies inside one bar
# --------------------------------------------------------------------------- #

FIVES = (
    (0, "5m", "100 100 100 100"),
    (5, "5m", "100 100 100 100"),
    (10, "5m", "101 106 101 105"),
    (15, "5m", "105 107 104 106"),
)


def halted(
    halt: tuple[float, float],
    decided: float,
    terms: OrderTerms,
    timing: FillTiming,
    **auction: Any,
) -> tuple[list[tuple[float, Decimal]], AuctionReopening]:
    """Fills of ten bought by a timer in the minute ``decided``, and B's reopening on the record."""

    at = T0 + decided * MINUTE
    start, end = (T0 + minute * MINUTE for minute in halt)
    books = auction.pop("books", ())
    result = run(
        minutes(*FIVES),
        {("timer", at): buy(terms)},
        timing,
        schedule=RunSchedule.of(timers=[TimerEvent("event", at, "ask", "once")]),
        controls=TradingControls(
            halts=(TradingHalt(start, end, asset_id=B.asset_id, auction=True, **auction),),
            auction_books=books,
        ),
    )
    return fills(result, MINUTE), result.state.execution.reopened[B.asset_id]


@EVERY
def test_a_bar_that_opened_before_a_halt_shows_no_reopening_print(timing: FillTiming) -> None:
    """Halted from 6:00 to 7:00 inside the bar that opened at 101 at 5:00, asked for at 6:30."""

    traded, reopened = halted((6, 7), 6.5, MARKET, timing)
    assert traded == [(10.0, D("105"))]
    assert reopened.price is None and "opened before it" in reopened.reason
    # A bid the open and range were within, before the halt: the close is not, and it rests.
    assert halted((6, 7), 6.5, limit("104.50"), timing)[0] == [(15.0, D("104.50"))]


@EVERY
def test_a_bar_that_opened_in_a_halt_opens_at_its_reopening_print(timing: FillTiming) -> None:
    """Halted from 4:00 to 6:00: nothing traded from 5:00 until the auction, at 101."""

    traded, reopened = halted((4, 6), 5.5, MARKET, timing)
    assert traded == [(10.0, D("101"))]
    assert reopened == AuctionReopening(T0 + 6 * MINUTE, T0 + 10 * MINUTE, D("101"))


def test_an_order_placed_after_the_halt_meets_neither_its_auction_nor_the_bars_open() -> None:
    """Asked for at 8:00, two minutes after the auction at 101: the close alone."""

    for timing in FillTiming:
        assert halted((4, 6), 8.0, MARKET, timing)[0] == [(10.0, D("105"))]


def test_a_computed_uncross_reads_the_venues_book_whenever_the_bar_opened() -> None:
    """Fifty offered at 103 in the halt: the auction's price, though the bar opened before it."""

    book = AuctionInterest(B.asset_id, T0 + 6 * MINUTE, (), ((D("103"), D("50")),))
    uncross = AuctionUncross(AuctionTieBreak.LOWEST)
    traded, reopened = halted((6, 7), 6.5, MARKET, OPEN, uncross=uncross, books=(book,))
    assert traded == [(10.0, D("103"))]
    assert reopened.price == D("103") and reopened.matched == D("10")


def test_an_order_from_before_that_bar_traded_at_its_open_before_the_halt() -> None:
    """There as the bar opened, it met the open in continuous trading, not in the auction."""

    traded, reopened = halted((6, 7), 5.0, MARKET, OPEN)
    assert traded == [(10.0, D("101"))] and reopened.price is None


# --------------------------------------------------------------------------- #
# With latency, a queue, a package, a plan and a fund
# --------------------------------------------------------------------------- #


def test_a_day_is_met_from_its_open_however_long_the_latency_within_the_break() -> None:
    """ADR-0060's rule: a day is judged by the decision, but for one the latency missed whole."""

    decided = {("B 1d", T0): buy()}
    assert fills(run(DAILY, decided, OPEN, latency=0.5)) == [(1.0, D("40"))]
    # In the market only as day 1 closed, it was there for none of it.
    assert fills(run(DAILY, decided, OPEN, latency=DAY)) == [(1.0, D("58"))]


@EVERY
def test_an_order_kept_by_its_latency_arrives_once_and_rests_from_then(timing: FillTiming) -> None:
    """There from 2:30, bidding 98 below the third minute: it rests, and is the bid that trades.

    The five minutes opened before it and closed at 97.50, through its bid: it
    fills at 98, not at the close as an order arriving there would.
    """

    steady = "100 100 100 100"
    records = minutes(
        (0, "5m", steady), (2, "1m", steady), (3, "1m", steady), (5, "5m", "100 100 97 97.50")
    )
    decided = {("B 1m", T0 + 2 * MINUTE): buy(limit("98"))}
    assert fills(run(records, decided, timing, latency=30.0), MINUTE) == [(5.0, D("98"))]


#: Behind the best bid of 100. The first minute traded down to 99 before the order
#: and closed at its limit: touched, not traded through. The second trades through.
TOUCHED = (
    (50 / 60, "quote", "100"),
    (1, "1m", "101 101 99 99.75"),
    (2, "1m", "99.75 101 99.50 100.50"),
)
ONE_CHILD = ExecutionPlan(AlgorithmAssignment(TWAP(1, Urgency.neutral()), 60 * MINUTE, D("1")))


@EVERY
def test_a_queue_is_not_cleared_by_a_range_from_before_the_order(timing: FillTiming) -> None:
    decided = {("B quote", T0 + 50.0): buy(limit("99.75"))}
    for plan in (None, ONE_CHILD):
        behind = run(minutes(*TOUCHED), decided, timing, queue=PriceTimeQueue(), execution=plan)
        assert fills(behind, MINUTE) == [(2.0, D("99.75"))]
        first = run(minutes(*TOUCHED), decided, timing, execution=plan)
        assert fills(first, MINUTE) == [(1.0, D("99.75"))]


PAIR = (Leg(A.asset_id, D("1")), Leg(B.asset_id, D("1")))


def _package() -> Intent:
    return Intent("S", "PAIR", D("10"), timestamp=0.0, kind=IntentKind.PACKAGE, legs=PAIR)


def test_a_packages_leg_is_not_priced_at_an_open_from_before_the_package() -> None:
    """At the fifth minute A's one-minute bar opened after the package, B's five-minute one before.

    So A fills at its open of 11 and B at its close of 104. A package from before
    both bars opened fills at both opens.
    """

    rows: list[Bar | Quote] = [
        bar(A, T0, "10 10 10 10", TimeFrame.M1),
        bar(B, T0, "100 100 100 100", TimeFrame.M5),
        bar(A, T0 + 4 * MINUTE, "10 10 10 10", TimeFrame.M1),
        bar(A, T0 + 5 * MINUTE, "11 12 11 12", TimeFrame.M1),
        bar(B, T0 + 5 * MINUTE, "101 104 101 104", TimeFrame.M5),
    ]
    late = run(rows, {("A 1m", T0 + 4 * MINUTE): _package()}, OPEN)
    assert [r.fill_price for r in late.state.execution.history] == [D("11"), D("104")]
    whole = run(rows, {("B 5m", T0): _package()}, OPEN)
    assert [r.fill_price for r in whole.state.execution.history] == [D("11"), D("101")]
    # With no bar of A at the fifth it waits, and B's next bar opened after it.
    later = [
        *(row for row in rows if (row.asset_id, row.timestamp) != (A.asset_id, T0 + 5 * MINUTE)),
        bar(A, T0 + 10 * MINUTE, "13 14 13 14", TimeFrame.M1),
        bar(B, T0 + 10 * MINUTE, "105 107 105 107", TimeFrame.M5),
    ]
    waited = run(later, {("A 1m", T0 + 4 * MINUTE): _package()}, OPEN)
    assert [r.fill_price for r in waited.state.execution.history] == [D("13"), D("105")]


def test_a_package_waits_out_a_pre_market_bar_as_an_order_does() -> None:
    """V44-F28: at 9:00 neither share's venue is open, so the package trades at the first open."""

    def pair(at: float, price: str) -> list[Bar | Quote]:
        flat = " ".join([price] * 4)
        return [bar(A, at, flat, TimeFrame.M1), bar(B, at, flat, TimeFrame.M1)]

    rows = [*pair(ny(5, 16), "100"), *pair(ny(6, 9), "97"), *pair(ny(6, 9, 31), "101")]
    result = run(rows, {("B 1m", ny(5, 16)): _package()}, OPEN, calendars=STATED)
    traded = [(r.timestamp, r.fill_price) for r in result.state.execution.history]
    assert traded == [(ny(6, 9, 31), D("101"))] * 2


@EVERY
def test_a_plans_child_meets_the_close_of_a_bar_that_opened_before_its_release(
    timing: FillTiming,
) -> None:
    """One child bidding 98 from the third minute: the five minutes' low was in the second."""

    steady = "100 100 100 100"
    records = minutes(
        (0, "5m", steady),
        (2, "1m", "100 100 97 100"),
        (3, "1m", steady),
        (5, "5m", "100 100 97 100"),
        (6, "1m", "100 100 98 99"),
    )
    decided = {("B 1m", T0 + 3 * MINUTE): buy(limit("98"))}
    assert fills(run(records, decided, timing, execution=ONE_CHILD), MINUTE) == [(6.0, D("98"))]


@EVERY
def test_a_plans_child_is_there_for_all_of_a_bar_shorter_than_its_interval(
    timing: FillTiming,
) -> None:
    """Released as one hour's bar closed, the next, half an hour long, opened after it."""

    data = MarketDataset.of("HOURS", HALF_AN_HOUR)
    decided = {("B 1h", T0): buy(limit("99.50"))}
    config, started = configured(timing), running_strategy_state("S", Decides(decided))
    backtest = BacktestEngine.run(config, data, started, context_factory, execution=ONE_CHILD)
    replayed = ReplayBacktest.run(config, data, started, context_factory, execution=ONE_CHILD)
    assert isinstance(replayed, ReplayResult)
    assert fills(backtest, MINUTE) == fills(replayed.backtest, MINUTE) == [(30.0, D("99.50"))]


def test_a_fund_deals_at_the_nav_published_not_at_its_bars_open() -> None:
    """Decided in Monday's dealing session, dealt at Monday's NAV of 10.20 under every timing."""

    window = (SessionWindow(time(9), time(16)),)
    dealing = VenueCalendars(
        {"XFND": MarketCalendar("XFND", "America/New_York", dict.fromkeys(range(5), window))}
    )
    rows: list[Bar | Quote] = [
        bar(FUND, ny(2, 18), "10 10 10 10", TimeFrame.D1),
        mark(A, ny(5, 10), "10"),
        bar(FUND, ny(5, 18), "10 10.20 10 10.20", TimeFrame.D1),
    ]
    asked = buy(OrderTerms(time_in_force=TimeInForce.GTC), FUND)
    for timing in FillTiming:
        result = run(rows, {("A quote", ny(5, 10)): asked}, timing, calendars=dealing)
        assert [r.fill_price for r in result.state.execution.history] == [D("10.20")]


# --------------------------------------------------------------------------- #
# The same run by every driver, and from every pause
# --------------------------------------------------------------------------- #


def _replayed(
    records: list[Bar | Quote], plan: Mapping[tuple[str, float], Intent], pause: int | None
) -> list[Any]:
    config = configured(OPEN)
    data = MarketDataset.of("BARS", tuple(records))
    if pause is None:
        whole = ReplayBacktest.run(
            config, data, running_strategy_state("S", Decides(plan)), context_factory
        )
        assert isinstance(whole, ReplayResult)
        return fills(whole.backtest, MINUTE)
    paused = ReplayBacktest.run(
        config,
        data,
        running_strategy_state("S", Decides(plan)),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == pause,
    )
    assert isinstance(paused, PausedReplay)
    payload = deserialize(serialize(capture_replay(paused)))
    objects = RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={"S": Decides(plan)},
            instruments=config.pipeline.instruments,
        ),
        fill_policy=config.fill_policy,
    )
    resumed = ReplayBacktest.resume(
        restore_replay(replay_from_primitives(payload), objects, data), context_factory
    )
    assert isinstance(resumed, ReplayResult)
    return fills(resumed.backtest, MINUTE)


def test_a_replay_paused_anywhere_fills_as_the_backtest_does() -> None:
    """A package whose B leg's bar opened before it, and an order in B beside it."""

    rows: list[Bar | Quote] = [
        bar(A, T0, "10 10 10 10", TimeFrame.M1),
        bar(B, T0, "100 100 100 100", TimeFrame.M5),
        bar(A, T0 + 3 * MINUTE, "10 10 10 10", TimeFrame.M1),
        bar(A, T0 + 4 * MINUTE, "10 10 10 10", TimeFrame.M1),
        bar(B, T0 + 5 * MINUTE, "101 104 96 104", TimeFrame.M5),
        bar(A, T0 + 5 * MINUTE, "11 12 11 12", TimeFrame.M1),
        bar(B, T0 + 10 * MINUTE, "104 105 97 103", TimeFrame.M5),
    ]
    plan = {
        ("A 1m", T0 + 4 * MINUTE): _package(),
        ("A 1m", T0 + 3 * MINUTE): buy(limit("98")),
    }
    expected = [(5.0, D("11")), (5.0, D("104")), (10.0, D("98"))]
    assert fills(run(rows, plan, OPEN), MINUTE) == expected
    assert _replayed(rows, plan, None) == expected
    for pause in range(1, len(rows)):
        assert _replayed(rows, plan, pause) == expected, pause
