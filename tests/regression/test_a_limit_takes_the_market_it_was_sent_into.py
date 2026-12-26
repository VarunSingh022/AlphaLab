"""A limit order takes or rests as it found the market when it got there (V44-F58).

One that trades at the event that places it always has: priced through the market it takes
it, within its limit, and pays for taking. One *held* to a later event -- by the fill
timing, by its latency, or because a slice, a timer or a fill placed it -- was filled there
as if it had been resting, whatever it was priced to do. At a quote or a print it paid its
own limit: a buyer willing to pay 110 paid 110 in a market offering 100. At a bar it had
the open and no spread, slippage or taker's commission, so a backtest that sent generous
limits in place of market orders paid nothing to trade. v3.11 to v4.3.0 did both.

The oracle for an order priced through the market is a **market order** sent beside it: held
to the same turn it meets the same first price, and a limit wide enough to hold it costs
what it costs. For one priced to rest it is the rule it always had.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    ExecutionPlan,
    MarketDataset,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.execution.algorithms import TWAP, Slicing, Urgency
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    FixedHalfSpread,
    NoFee,
    NoImpact,
    NoTax,
)
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import (
    BookWalkFill,
    FillTiming,
    ImmediateFill,
    LatencyPricing,
    LiquidityCappedFill,
)
from alphalab.execution.queue import PriceTimeQueue
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.slippage import FixedSlippage
from alphalab.instrument.controls import (
    AuctionInterest,
    AuctionTieBreak,
    AuctionUncross,
    TradingControls,
    TradingHalt,
)
from alphalab.instrument.registry import declare_trading_controls
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
)

D = Decimal
ASSET = equity("HELD")
OTHER = equity("ELSE")
DAY = 86_400.0
GTC = TimeInForce.GTC

#: Two cents of half spread and three of slippage a unit, a dollar for the side that takes
#: and a tenth of one for the side that waits.
COSTLY = ExecutionSimulator(
    cost_model=ExecutionCostModel(
        spread_model=FixedHalfSpread(D("0.02")),
        slippage_model=FixedSlippage(D("0.03")),
        impact_model=NoImpact(),
        commission_model=FixedCommission(D("1.00")),
        fee_model=NoFee(),
        tax_model=NoTax(),
    ),
    maker_commission_model=FixedCommission(D("0.10")),
)


#: What each instrument displays, taken whole; one price where it displays nothing.
WALKS = BookWalkFill(D(1), ImmediateFill())


def quotes(*marks: tuple[float, str], half: str = "0.05", asset: Any = ASSET) -> list[Any]:
    return [
        Quote(asset.asset_id, at, D(mid) - D(half), D(mid) + D(half), D(100), D(100), "X", "USD")
        for at, mid in marks
    ]


def prints(*marks: tuple[float, str]) -> list[Any]:
    return [
        Tick(ASSET.asset_id, at, D(price), D(100), f"T{at}", "XNAS", "USD") for at, price in marks
    ]


def bars(*days: tuple[int, str, str, str, str]) -> list[Any]:
    """A bar a day: its open, high, low and close."""

    made = []
    for day, *prices in days:
        opened, high, low, close = map(D, prices)
        made.append(
            Bar(ASSET.asset_id, day * DAY, opened, high, low, close, D(1_000), None, None,
                TimeFrame.D1)
        )  # fmt: skip
    return made


class Sends(BaseStrategy):
    """One order of each of its ``terms``, from one hook, at the first chance from ``since``."""

    def __init__(self, terms: Sequence[OrderTerms], units: str, hook: str, since: float) -> None:
        self._terms = tuple(terms)
        self._units = D(units)
        self._hook = hook
        self._since = since
        self.sent = False

    def _at(self, hook: str, at: float) -> Iterable[Intent]:
        if hook != self._hook or self.sent or at < self._since:
            return ()
        self.sent = True
        return tuple(
            Intent(SID, ASSET.asset_id, self._units, timestamp=at, terms=terms)
            for terms in self._terms
        )

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("record", event.quote.timestamp)

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("record", event.tick.timestamp)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("record", event.bar.timestamp)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("slice", event.timestamp)

    def on_timer(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._at("timer", event.timestamp)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self.sent

    def restore_state(self, payload: Any, version: int) -> None:
        self.sent = bool(payload)


def sent(
    data: list[Any],
    *terms: OrderTerms,
    units: str = "10",
    hook: str = "record",
    since: float = 3.0,
    timing: FillTiming = FillTiming.NEXT_EVENT,
    simulator: ExecutionSimulator = COSTLY,
    timers: Sequence[float] = (),
    drivers: dict[str, Any] | None = None,
    halts: tuple[TradingHalt, ...] = (),
    auction_books: tuple[AuctionInterest, ...] = (),
    **stated: Any,
) -> Any:
    """A run that sends an order of each of ``terms`` and does nothing else."""

    def configure(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, simulator=simulator, **stated)
        if halts:
            assert pipeline.instruments is not None
            registry = declare_trading_controls(
                pipeline.instruments, TradingControls(halts=halts, auction_books=auction_books)
            )
            pipeline = replace(pipeline, instruments=registry)
        return replace(config, compile_analytics=False, pipeline=pipeline)

    return family(
        [ASSET, OTHER],
        data,
        lambda: Sends(terms, units, hook, since),
        subscriptions=("quotes", "ticks", "bars", "slices", "timers"),
        timing=timing,
        schedule=RunSchedule.of(timers=[TimerEvent(f"T{at}", at, "t", "once") for at in timers]),
        configure=configure,
        **(drivers or {}),
    )


def filled(run: RunState) -> list[tuple[float, str, str, str, str]]:
    """Each execution: when, for how many, at what, as which side, and its commission."""

    orders = {str(o.order_id.value): i for i, o in enumerate(run.pipeline.oms.orders.orders())}
    reports = sorted(run.pipeline.execution.history, key=lambda r: orders[r.order_id])
    return [
        (r.timestamp, f"{r.fill_quantity.normalize():f}", f"{r.fill_price.normalize():f}",
         r.liquidity_flag, str(r.commission))
        for r in reports
    ]  # fmt: skip


HOOKS = {"record": 3.0, "slice": 3.0, "timer": 3.5}


@pytest.mark.parametrize("units", ["10", "-10"])
@pytest.mark.parametrize("hook", sorted(HOOKS))
@pytest.mark.parametrize("timing", list(FillTiming), ids=lambda each: each.value)
@pytest.mark.parametrize("shows", [quotes, prints], ids=["quotes", "prints"])
def test_priced_through_a_quote_or_a_print_it_gets_what_a_market_order_gets(
    shows: Any, timing: FillTiming, hook: str, units: str
) -> None:
    """The market moves by thirty cents before their turn, against or for them alike.

    So it does in a run that walks books, over an instrument that only ever prints.
    """

    data = shows((2.0, "100"), (3.0, "100"), (4.0, "100.3"), (5.0, "101"))
    wide = OrderTerms.limit(D("110" if units == "10" else "90"), GTC)
    inputs = sent(data, MARKET, wide, hook=hook, units=units, timing=timing, timers=(3.5,))
    run = through_every_driver(inputs)
    if shows is prints:
        walking = replace(inputs, config=replace(inputs.config, fill_policy=WALKS))
        assert filled(through_every_driver(walking)) == filled(run)
    market, limit = filled(run)
    assert limit == market
    assert market[3:] == ("TAKER", "1.00")
    at_once = timing is FillTiming.SAME_EVENT and hook == "record"
    assert market[0] == (3.0 if at_once else 4.0)
    base, cost = D("100") if at_once else D("100.3"), D("0.05")
    assert D(market[2]) == (base + cost if units == "10" else base - cost)


@pytest.mark.parametrize("units", ["10", "-10"])
@pytest.mark.parametrize("hook", ["record", "slice"])
@pytest.mark.parametrize("timing", [FillTiming.NEXT_EVENT, FillTiming.NEXT_OPEN])
def test_priced_through_a_bars_close_it_takes_at_the_next_bars_open_and_pays_for_it(
    timing: FillTiming, hook: str, units: str
) -> None:
    data = bars(
        (2, "100", "101", "99", "100"),
        (3, "100", "101", "99", "100"),
        (4, "100.5", "103", "98", "102"),
    )
    wide = OrderTerms.limit(D("110" if units == "10" else "90"), GTC)
    terms = (wide, MARKET) if timing is FillTiming.NEXT_OPEN else (wide,)
    inputs = sent(data, *terms, hook=hook, units=units, timing=timing, since=3 * DAY)
    price = "100.55" if units == "10" else "100.45"
    for policy in (ImmediateFill(), WALKS):  # and in a run that walks books: a bar shows none
        inputs = replace(inputs, config=replace(inputs.config, fill_policy=policy))
        run = through_every_driver(inputs)
        assert filled(run) == [(4 * DAY, "10", price, "TAKER", "1.00")] * len(terms)


FALLS = (3.0, "100"), (4.0, "99.9")
RISES = (3.0, "100"), (4.0, "100.1")


@pytest.mark.parametrize(
    ("data", "units", "limit", "price", "side"),
    [
        # At the bid, inside the spread, and at the very price printed: it waits its turn.
        (quotes(*FALLS), "10", "99.95", "99.95", "MAKER"),
        (quotes(*FALLS), "10", "100.04", "100.04", "MAKER"),
        (prints(*FALLS), "10", "100", "100", "MAKER"),
        # At the offer, or a cent better than the print: it takes.
        (quotes(*FALLS), "10", "100.05", "99.95", "TAKER"),
        (prints(*FALLS), "10", "100.01", "99.95", "TAKER"),
        # And the same of a sale.
        (quotes(*RISES), "-10", "100.05", "100.05", "MAKER"),
        (quotes(*RISES), "-10", "99.96", "99.96", "MAKER"),
        (prints(*RISES), "-10", "100", "100", "MAKER"),
        (quotes(*RISES), "-10", "99.95", "100.05", "TAKER"),
        (prints(*RISES), "-10", "99.99", "100.05", "TAKER"),
    ],
    ids=[
        "at-the-bid", "inside", "at-the-print", "at-the-offer", "through-the-print",
        "sold-at-the-offer", "sold-inside", "sold-at-the-print", "sold-at-the-bid",
        "sold-through-the-print",
    ],
)  # fmt: skip
def test_what_it_is_to_do_is_settled_as_it_reaches_the_market(
    data: list[Any], units: str, limit: str, price: str, side: str
) -> None:
    run = through_every_driver(sent(data, OrderTerms.limit(D(limit), GTC), units=units))
    paid = {"MAKER": "0.10", "TAKER": "1.00"}[side]
    assert filled(run) == [(4.0, "10", price, side, paid)]


@pytest.mark.parametrize(
    ("limit", "price", "side"), [("100.04", "100.04", "MAKER"), ("100.05", "99.95", "TAKER")]
)
def test_the_market_it_is_sent_into_is_its_own_instruments(
    limit: str, price: str, side: str
) -> None:
    """Sent as another instrument is quoted, at 50."""

    data = [
        *quotes((3.0, "100")),
        *quotes((3.5, "50"), asset=OTHER),
        *quotes((4.0, "99.9")),
    ]
    run = through_every_driver(sent(data, OrderTerms.limit(D(limit), GTC), since=3.5))
    ((at, _, paid, flag, _),) = filled(run)
    assert (at, paid, flag) == (4.0, price, side)


@pytest.mark.parametrize("planned", [False, True], ids=["an-order", "a-plans-child"])
def test_a_bar_that_opened_before_it_was_sent_is_met_at_its_close(planned: bool) -> None:
    """Sent an hour before the close of a day that opened at 95."""

    sent_at = 4 * DAY - 3_600.0
    data = [
        *quotes((sent_at, "100")),
        *bars((4, "95", "103", "94", "102"), (5, "101", "103", "94", "102")),
    ]
    plan = ExecutionPlan(AlgorithmAssignment(Slicing(D(10), None), 2 * DAY, D(1)))
    inputs = sent(
        data,
        OrderTerms.limit(D(110), GTC),
        since=sent_at,
        drivers={"execution": plan} if planned else None,
    )
    assert filled(through_every_driver(inputs)) == [(4 * DAY, "10", "102.05", "TAKER", "1.00")]


@pytest.mark.parametrize("policy", [ImmediateFill(), WALKS], ids=["one-price", "walked"])
@pytest.mark.parametrize("planned", [False, True], ids=["an-order", "a-plans-child"])
@pytest.mark.parametrize("timing", [FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT])
@pytest.mark.parametrize("shows", ["quotes", "bars"])
def test_sent_into_a_halt_it_gets_what_a_market_order_gets_when_trading_resumes(
    shows: str, timing: FillTiming, planned: bool, policy: Any
) -> None:
    """Halted from before it is sent until after the next event; at 101, not 100, from then on."""

    if shows == "quotes":
        unit = 1.0
        data = quotes((3.0, "100"), (4.0, "100"), (5.0, "101"), (6.0, "101"), (7.0, "101"))
    else:
        unit = DAY
        was, now = ("100", "101", "99", "100"), ("101", "102", "100", "101")
        data = bars((3, *was), (4, *was), (5, *now), (6, *now), (7, *now))
    plan = ExecutionPlan(AlgorithmAssignment(Slicing(D(10), None), 4 * unit, D(1)))
    got = []
    for terms in (MARKET, OrderTerms.limit(D(110), GTC)):
        inputs = sent(
            data,
            terms,
            since=3 * unit,
            timing=timing,
            halts=(TradingHalt(2.5 * unit, 4.5 * unit, asset_id=ASSET.asset_id),),
            drivers={"execution": plan} if planned else None,
        )
        inputs = replace(inputs, config=replace(inputs.config, fill_policy=policy))
        got.append(filled(through_every_driver(inputs)))
    market, limit = got
    assert limit == market
    ((at, units, _, side, _),) = limit
    assert (at, units, side) == (5 * unit, "10", "TAKER")


def test_a_market_that_left_it_behind_in_the_halt_leaves_it_resting() -> None:
    halt = TradingHalt(2.5, 4.5, asset_id=ASSET.asset_id)
    data = quotes((3.0, "100"), (4.0, "103"), (5.0, "101"), (6.0, "101"))
    limit = OrderTerms.limit(D(102), GTC)
    for timing in (FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT):
        run = through_every_driver(sent(data, limit, timing=timing, halts=(halt,)))
        assert filled(run) == [(5.0, "10", "102", "MAKER", "0.10")]
    # By bars: the day halted closes past it, and the one after opens better.
    days = bars((3, *FLAT), (4, "100", "104", "99", "103"), (5, "101", "102", "100", "101"))
    halt = TradingHalt(2.5 * DAY, 4.5 * DAY, asset_id=ASSET.asset_id)
    run = through_every_driver(sent(days, limit, since=3 * DAY, halts=(halt,)))
    assert filled(run) == [(5 * DAY, "10", "101", "MAKER", "0.10")]


@pytest.mark.parametrize("planned", [False, True], ids=["an-order", "a-plans-child"])
def test_one_that_was_resting_before_a_halt_rests_through_it(planned: bool) -> None:
    """The market comes within its limit while nothing trades: it was there first."""

    data = quotes((3.0, "100"), (4.0, "98"), (5.0, "98"), (6.0, "98"))
    plan = ExecutionPlan(AlgorithmAssignment(Slicing(D(10), None), 4.0, D(1)))
    inputs = sent(
        data,
        OrderTerms.limit(D(99), GTC),
        halts=(TradingHalt(3.5, 4.5, asset_id=ASSET.asset_id),),
        drivers={"execution": plan} if planned else None,
    )
    assert filled(through_every_driver(inputs)) == [(5.0, "10", "99", "MAKER", "0.10")]


GONE: list[Any] = []


@pytest.mark.parametrize(
    ("lifetime", "limit", "units", "expected"),
    [
        # The auction is held at 101, and gives two fifths of the hundred shown.
        (GTC, "110", "60", [(5.0, "40", "101"), (6.0, "20", "110")]),
        (GTC, "100.5", "10", [(6.0, "10", "100.5")]),
        (TimeInForce.IOC, "110", "10", [(5.0, "10", "101")]),
        (TimeInForce.IOC, "110", "60", [(5.0, "40", "101")]),
        (TimeInForce.IOC, "100.5", "10", GONE),
        (TimeInForce.FOK, "110", "60", GONE),
        (TimeInForce.FOK, "100.5", "10", GONE),
    ],
)
def test_a_reopening_auction_is_the_first_turn_of_an_order_that_waited_for_it(
    lifetime: TimeInForce, limit: str, units: str, expected: list[Any]
) -> None:
    """Sent during the halt, as another instrument is quoted, into a market last at 100.

    What the auction leaves of it rests, or goes, though trading resumes within its limit.
    """

    data = [
        *quotes((3.0, "100")),
        *quotes((3.5, "50"), asset=OTHER),
        *quotes((5.0, "101"), (6.0, "100"), (7.0, "103")),
    ]
    halt = TradingHalt(3.2, 4.5, asset_id=ASSET.asset_id, auction=True)
    terms = OrderTerms.limit(D(limit), lifetime)
    for policy in (LiquidityCappedFill(D("0.4")), BookWalkFill(D("0.4"), ImmediateFill())):
        inputs = sent(data, terms, units=units, since=3.5, halts=(halt,))
        inputs = replace(inputs, config=replace(inputs.config, fill_policy=policy))
        run = through_every_driver(inputs) if expected else inputs.uninterrupted().run
        assert filled(run) == [(*each, "MAKER", "0.10") for each in expected]
        (order,) = run.pipeline.oms.orders.orders()
        assert order.is_open is False


def test_an_immediate_order_the_auction_gives_nothing_is_withdrawn() -> None:
    """Computed from the venue's book, whose bids at the price stand before the run's."""

    rule = AuctionUncross(AuctionTieBreak.HIGHEST)
    halt = TradingHalt(3.2, 4.5, asset_id=ASSET.asset_id, auction=True, uncross=rule)
    ahead = AuctionInterest(ASSET.asset_id, 4.0, ((D(102), D(30)),), ((D(100), D(25)),))
    data = [
        *quotes((3.0, "100")),
        *quotes((3.5, "50"), asset=OTHER),
        *quotes((5.0, "101"), (6.0, "100")),
    ]
    ends = {}
    for lifetime in (GTC, TimeInForce.IOC):
        terms = OrderTerms.limit(D(102), lifetime)
        inputs = sent(data, terms, units="20", since=3.5, halts=(halt,), auction_books=(ahead,))
        run = inputs.uninterrupted().run
        (order,) = run.pipeline.oms.orders.orders()
        ends[lifetime] = (order.status.value, [each[0] for each in filled(run)])
    assert ends == {GTC: ("filled", [6.0]), TimeInForce.IOC: ("cancelled", [])}


def test_a_market_gone_past_its_limit_leaves_it_resting_there() -> None:
    """Sent through 100, held until 103, and met at 101.5: it is the one that waited."""

    data = quotes((3.0, "100"), (4.0, "103"), (5.0, "102.2"), (6.0, "101.5"))
    run = through_every_driver(sent(data, OrderTerms.limit(D(102), GTC)))
    assert filled(run) == [(6.0, "10", "102", "MAKER", "0.10")]


def test_taking_never_costs_more_than_the_limit() -> None:
    """At 100 it would cost 100.05. A limit of 100.04 rests, at a quote and through a bar."""

    limit = OrderTerms.limit(D("100.04"), GTC)
    tight = quotes((3.0, "99.9"), (4.0, "100"), (5.0, "99"), half="0.01")
    assert filled(through_every_driver(sent(tight, limit))) == [
        (5.0, "10", "100.04", "MAKER", "0.10")
    ]
    data = bars(
        (3, "99.9", "100", "99", "99.9"),
        (4, "100", "101", "99.5", "100.5"),
    )
    run = through_every_driver(sent(data, limit, since=3 * DAY, timing=FillTiming.NEXT_OPEN))
    # The open is within the limit, as it always had it; to take there would not have been.
    assert filled(run) == [(4 * DAY, "10", "100", "MAKER", "0.10")]


FLAT = ("100", "101", "99.5", "100")


@pytest.mark.parametrize("lifetime", [TimeInForce.IOC, TimeInForce.FOK])
@pytest.mark.parametrize(
    ("data", "limit", "price"),
    [
        # The market was within its limit as it was sent, and is there or gone when it is met.
        (quotes((3.0, "100"), (4.0, "101"), (5.0, "101")), "102", "101.05"),
        (quotes((3.0, "100"), (4.0, "103"), (5.0, "101")), "102", None),
        # It was not, and has come to it, or comes to it only later.
        (quotes((3.0, "100"), (4.0, "98"), (5.0, "98")), "99", "98.05"),
        (prints((3.0, "100"), (4.0, "98"), (5.0, "98")), "99", "98.05"),
        (quotes((3.0, "100"), (4.0, "100"), (5.0, "98")), "99", None),
        # A bar opens within it, or trades down to it once it has gone.
        (bars((3, *FLAT), (4, "98", "101", "97", "100"), (5, *FLAT)), "99", "98.05"),
        (bars((3, *FLAT), (4, "100", "101", "98", "100"), (5, *FLAT)), "99", None),
    ],
    ids=["met", "missed", "come", "come-in-print", "late", "opens-within", "dips-to-it"],
)
def test_one_that_must_trade_at_once_takes_or_goes(
    lifetime: TimeInForce, data: list[Any], limit: str, price: str | None
) -> None:
    """It never waits, so it is never the side that waited, wherever its limit was."""

    since, met = data[0].timestamp, data[1].timestamp
    inputs = sent(data, OrderTerms.limit(D(limit), lifetime), since=since)
    run = inputs.uninterrupted().run if price is None else through_every_driver(inputs)
    assert filled(run) == ([] if price is None else [(met, "10", price, "TAKER", "1.00")])
    (order,) = run.pipeline.oms.orders.orders()
    assert order.status.value == ("cancelled" if price is None else "filled")


def test_what_it_leaves_rests_at_its_limit() -> None:
    """Forty of the hundred shown can be had. The sixty left are the side that waits."""

    data = quotes((3.0, "100"), (4.0, "100"), (5.0, "100"))
    inputs = sent(data, OrderTerms.limit(D(101), GTC), units="60")
    inputs = replace(
        inputs, config=replace(inputs.config, fill_policy=LiquidityCappedFill(D("0.4")))
    )
    assert filled(through_every_driver(inputs)) == [
        (4.0, "40", "100.05", "TAKER", "1.00"),
        (5.0, "20", "101", "MAKER", "0.10"),
    ]


def test_what_it_leaves_at_an_open_rests_through_the_bars_after() -> None:
    """Four hundred of a thousand traded can be had a day, and the second bar opens better."""

    flat = ("100", "101", "99", "100")
    data = bars((3, *flat), (4, *flat), (5, "99.5", "101", "99", "100"))
    inputs = sent(data, OrderTerms.limit(D(105), GTC), units="600", since=3 * DAY)
    inputs = replace(
        inputs, config=replace(inputs.config, fill_policy=LiquidityCappedFill(D("0.4")))
    )
    assert filled(through_every_driver(inputs)) == [
        (4 * DAY, "400", "100.05", "TAKER", "1.00"),
        (5 * DAY, "200", "99.5", "MAKER", "0.10"),
    ]


def test_a_run_that_walks_a_book_pays_at_a_bars_open_as_any_other() -> None:
    """Priced through the quote displayed, and met by a bar it was there for (ADR-0086)."""

    data = [
        *quotes((3 * DAY - 3_600.0, "100")),
        *bars((3, "100", "101", "99", "100"), (4, "100.5", "103", "98", "102")),
    ]
    inputs = sent(data, OrderTerms.limit(D(110), GTC), since=3 * DAY, timing=FillTiming.NEXT_OPEN)
    inputs = replace(inputs, config=replace(inputs.config, fill_policy=WALKS))
    assert filled(through_every_driver(inputs)) == [(4 * DAY, "10", "100.55", "TAKER", "1.00")]


@pytest.mark.parametrize(
    ("reaches_at", "expected"),
    [
        # At 4.5 the last quote was 100, and the limit was through it.
        ("100", (5.0, "10", "100.25", "TAKER", "1.00")),
        # At 4.5 the last quote was 101, and it joined those waiting.
        ("101", (5.0, "10", "100.5", "MAKER", "0.10")),
    ],
)
def test_an_order_its_latency_keeps_is_priced_by_the_market_it_reaches(
    reaches_at: str, expected: tuple[Any, ...]
) -> None:
    data = quotes((3.0, "100"), (4.0, reaches_at), (5.0, "100.2"), (6.0, "100.2"))
    slow = replace(COSTLY, latency_model=ConstantLatency(1.5))
    run = through_every_driver(
        sent(
            data,
            OrderTerms.limit(D("100.5"), GTC),
            timing=FillTiming.SAME_EVENT,
            simulator=slow,
            latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
        )
    )
    assert filled(run) == [expected]


def test_one_that_takes_waits_in_no_queue_and_one_that_rests_does() -> None:
    """A hundred are bid at 99.95 ahead of the one at it, and nothing trades there."""

    data = quotes((2.0, "100"), (3.0, "100"), (4.0, "100"), (5.0, "100"))
    inputs = sent(
        data,
        OrderTerms.limit(D(101), GTC),
        OrderTerms.limit(D("99.95"), GTC),
        drivers={"queue": PriceTimeQueue()},
    )
    run = through_every_driver(inputs)
    assert filled(run) == [(4.0, "10", "100.05", "TAKER", "1.00")]
    # While both wait for the event after the one they were placed at, one stands in a queue.
    placed = inputs.paused(2)
    taking, resting = placed.run.pipeline.oms.orders.orders()
    assert placed.queue is not None and taking.limit_price == D(101)
    assert list(placed.queue.positions) == [str(resting.order_id.value)]


def test_what_a_taker_leaves_joins_the_queue_where_it_took() -> None:
    """Forty of the hundred offered can be had, and the sixty left have nobody ahead of them."""

    data = quotes((2.0, "100"), (3.0, "100"), (4.0, "100"), (5.0, "100"))
    inputs = sent(
        data, OrderTerms.limit(D(101), GTC), units="100", drivers={"queue": PriceTimeQueue()}
    )
    inputs = replace(
        inputs, config=replace(inputs.config, fill_policy=LiquidityCappedFill(D("0.4")))
    )
    before, after = inputs.paused(2), inputs.paused(3)
    assert before.queue is not None and not before.queue.positions
    assert after.queue is not None
    (place,) = after.queue.positions.values()
    assert place.limit_price == D(101) and place.ahead == 0
    assert [each[1:4:2] for each in filled(after.run)] == [("40", "TAKER")]


def test_a_plans_children_take_as_their_parent_would() -> None:
    """Ten in two children, a slice apart: of a limit through the market, and of a market order."""

    data = quotes(*((float(at), "100") for at in range(2, 10)))
    plan = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D(1)))
    market, limit = (
        filled(through_every_driver(sent(data, terms, drivers={"execution": plan})))
        for terms in (MARKET, OrderTerms.limit(D(110), GTC))
    )
    assert market == limit and [each[2:] for each in limit] == [("100.05", "TAKER", "1.00")] * 2


def test_a_plans_child_meets_a_displayed_book_as_an_order_does() -> None:
    """Quoted at 100, and next heard of by a day's bar: what is displayed is still the quote."""

    data = [
        *quotes((4 * DAY - 60.0, "100")),
        *bars((5, "103", "104", "102", "103")),
        *quotes((5 * DAY + 60.0, "101"), (5 * DAY + 120.0, "101")),
    ]
    plan = ExecutionPlan(AlgorithmAssignment(Slicing(D(10), None), 2 * DAY, D(1)))
    got = []
    for drivers in (None, {"execution": plan}):
        inputs = sent(data, OrderTerms.limit(D(110), GTC), since=3 * DAY, drivers=drivers)
        inputs = replace(inputs, config=replace(inputs.config, fill_policy=WALKS))
        got.append(filled(through_every_driver(inputs)))
    # At the next quote, 101.05 and three cents of slippage, and at nothing of the bar's.
    assert got[0] == got[1] == [(5 * DAY + 60.0, "10", "101.08", "TAKER", "1.00")]


def test_a_plans_child_takes_at_the_open_of_the_bar_after_it() -> None:
    """Released at a close of 100, and capped at two fifths of a thousand a bar."""

    data = bars(*((day, "100.5", "103", "98", "100") for day in range(2, 10)))
    plan = ExecutionPlan(AlgorithmAssignment(Slicing(D(600), None), 4 * DAY, D(1)))
    inputs = sent(
        data,
        OrderTerms.limit(D(110), GTC),
        units="600",
        since=3 * DAY,
        drivers={"execution": plan},
    )
    capped = LiquidityCappedFill(D("0.4"))
    inputs = replace(inputs, config=replace(inputs.config, fill_policy=capped))
    run = through_every_driver(inputs)
    first, second = filled(run)
    assert first[1:] == ("400", "100.55", "TAKER", "1.00")
    # What it left rested, and the next bar opened better than its limit.
    assert second[1:] == ("200", "100.5", "MAKER", "0.10")
    # One whose limit the costs of taking are past rests, and is filled as it always was.
    near = sent(
        data,
        OrderTerms.limit(D("100.52"), GTC),
        since=3 * DAY,
        drivers={"execution": plan},
    )
    assert {each[2:4] for each in filled(through_every_driver(near))} == {("100.5", "MAKER")}


def test_a_run_stopped_before_its_turn_takes_when_it_goes_on() -> None:
    """The order says it is to take until it has, and nothing of it after."""

    inputs = sent(quotes((3.0, "100"), (4.0, "100"), (5.0, "100")), OrderTerms.limit(D(101), GTC))
    paused = inputs.paused(1)
    (order,) = paused.run.pipeline.oms.orders.orders()
    assert order.metadata["to_take"] == "1"
    text = serialize(capture_replay(paused))
    resumed = inputs.resumed(replay_from_primitives(deserialize(text))).run
    assert filled(resumed) == [(4.0, "10", "100.05", "TAKER", "1.00")]
    (done,) = resumed.pipeline.oms.orders.orders()
    assert set(done.metadata) == {"reference_price"}
    corrupt = text.replace('"to_take":"1"', '"to_take":"perhaps"')
    assert corrupt != text
    with pytest.raises(StateDecodeError, match="to_take is neither due nor over"):
        inputs.resumed(replay_from_primitives(deserialize(corrupt)))


class SendsOne(BaseStrategy):
    """Ten at one limit, at the first quote."""

    def __init__(self, limit: str) -> None:
        self._limit = D(limit)
        self._sent = False

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self._sent:
            return ()
        self._sent = True
        terms = OrderTerms.limit(self._limit, GTC)
        return (Intent("S", ASSET.asset_id, D(10), timestamp=event.quote.timestamp, terms=terms),)


@pytest.mark.parametrize(
    ("limit", "marks", "price", "identity"),
    [
        # Within the market as it was sent, and left behind before its turn: it rests.
        ("102", ((3.0, "100"), (4.0, "103"), (5.0, "101")), "102",
         "eb3f04b4c07632f6635d022b701eb025f3b207d8523b86ea81f34b67fa3b1cb0"),
        # Never within it.
        ("99.95", ((3.0, "100"), (4.0, "99.9")), "99.95",
         "cec599b946bffffa50f2154d45f3025e9a9b6f3117cb3390bc6ba7cb2a275799"),
    ],
    ids=["left-behind", "waits"],
)  # fmt: skip
def test_a_run_whose_orders_fill_as_they_did_keeps_the_identity_it_had(
    limit: str, marks: tuple[tuple[float, str], ...], price: str, identity: str
) -> None:
    """The result identities v4.2.1 and v4.3.0 give these runs, computed on their own trees."""

    config = backtest_config("S", simulator=COSTLY)
    pipeline = replace(
        config.pipeline, fill_timing=FillTiming.NEXT_EVENT, instruments=registry_of(ASSET)
    )
    result = BacktestEngine.run(
        replace(config, pipeline=pipeline),
        MarketDataset.of("LEFT", quotes(*marks)),
        running_strategy_state("S", SendsOne(limit)),
        context_factory,
    )
    assert [each[2:4] for each in filled(result.run)] == [(price, "MAKER")]
    assert digest_run(result).result_id == identity


def test_an_order_priced_to_rest_says_nothing() -> None:
    """Every order of a run that sends none through the market is written as it always was."""

    data = quotes((3.0, "100"), (4.0, "99.9"))
    for terms in (OrderTerms.limit(D("99.95"), GTC), MARKET):
        for records in (1, 2):
            inputs = sent([*data, *quotes((5.0, "99.9"))], terms)
            (order,) = inputs.paused(records).run.pipeline.oms.orders.orders()
            assert set(order.metadata) == {"reference_price"}
