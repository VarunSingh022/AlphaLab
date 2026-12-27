"""An order placed on another instrument's event meets its own instrument's market (V44-F24).

A strategy that trades one instrument on another's event -- the second leg of a pair,
a hedge -- has its order filled from its own instrument's mark under ``SAME_EVENT``.
Until v4.4 everything around that mark was read from the event: the other instrument's
spread was added to it, the other's size capped it and was its participation, and the
other's price decided whether its stop was reached. Every figure below is worked by
hand from two instruments whose markets differ in all three:

* ``OWN``, quoted 10.00 / 10.10 with 500 a side, is what the order is in;
* ``OTHER``, quoted 100 / 104 with 30 a side, is what it is placed on.

The order meets what its instrument last showed -- the quote, print or bar its mark
came from -- and an event about its own instrument is met as it always was.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.backtesting.schedule import EMPTY_SCHEDULE, RunSchedule, ScheduledSplit
from alphalab.common.evolve import evolve
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.execution import CheapestVenue, VenueExecution
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    FixedHalfSpread,
    ImpactModel,
    LinearImpact,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
    QuotedHalfSpread,
    SpreadModel,
)
from alphalab.execution.policy import (
    FillPolicy,
    FillTiming,
    ImmediateFill,
    LiquidityCappedFill,
    StrictLiquidityCappedFill,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.tick import Tick
from alphalab.oms.status import OrderStatus
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import Split
from alphalab.runtime._pipeline.records import _own_market
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.snapshot import RuntimeObjects, capture, from_primitives, restore
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    pipeline_config,
    running_strategy_state,
)

D = Decimal
SID = str(UUID(int=0x4F24))
OWN = str(UUID(int=0x4F25))
OTHER = str(UUID(int=0x4F26))


def _quote(asset: str, at: float, bid: str, ask: str, size: str) -> Quote:
    return Quote(asset, at, D(bid), D(ask), D(size), D(size), "SIM", "USD")


def _bar(asset: str, at: float, close: str, volume: str, interval: TimeFrame = TimeFrame.D1) -> Bar:
    price = D(close)
    return Bar(asset, at, price, price, price, price, D(volume), None, None, interval)


def _tick(asset: str, at: float, price: str, size: str) -> Tick:
    return Tick(asset, at, D(price), D(size), f"T-{at}", "SIM", "USD")


class OrdersOwn(BaseStrategy):
    """Asks for ``target`` of ``OWN``, on ``terms``, at the event stamped ``at``."""

    def __init__(self, target: str, at: float, terms: OrderTerms = MARKET) -> None:
        self._target, self._at, self._terms = D(target), at, terms

    def _ask(self, at: float) -> tuple[Intent, ...]:
        if at != self._at:
            return ()
        return (Intent(SID, OWN, self._target, timestamp=at, terms=self._terms),)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.quote.timestamp)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.bar.timestamp)

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.tick.timestamp)


def _costs(
    spread: SpreadModel | None = None, impact: ImpactModel | None = None
) -> ExecutionSimulator:
    return ExecutionSimulator(
        cost_model=ExecutionCostModel(
            QuotedHalfSpread() if spread is None else spread,
            NoSlippage(),
            NoImpact() if impact is None else impact,
            FixedCommission(D("0")),
            NoFee(),
            NoTax(),
        )
    )


def _run(
    records: Sequence[Quote | Bar | Tick],
    strategy: OrdersOwn,
    *,
    policy: FillPolicy | None = None,
    simulator: ExecutionSimulator | None = None,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    retention: RetentionPolicy | None = None,
    timing: FillTiming = FillTiming.SAME_EVENT,
) -> list[tuple[float, Decimal, Decimal]]:
    """Each fill's instant, price and quantity."""

    config = backtest_config(
        SID, fill_policy=policy, simulator=_costs() if simulator is None else simulator
    )
    pipeline = replace(config.pipeline, fill_timing=timing)
    if retention is not None:
        pipeline = replace(pipeline, retention=retention)
    result = BacktestEngine.run(
        replace(config, pipeline=pipeline),
        MarketDataset.of("OWN-AND-OTHER", records),
        running_strategy_state(SID, strategy),
        context_factory,
        schedule=schedule,
    )
    return [(f.filled_at, f.price, f.quantity) for f in result.run.pipeline.fills]


OWN_QUOTE = _quote(OWN, 1.0, "10.00", "10.10", "500")
OTHER_QUOTE = _quote(OTHER, 2.0, "100", "104", "30")
LATER_OWN_QUOTE = _quote(OWN, 3.0, "10.00", "10.10", "500")


# --------------------------------------------------------------------------- #
# The spread, the size, the participation, the stop and the limit
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("target", "price"), [("100", "10.10"), ("-100", "10.00")])
def test_it_pays_its_own_instruments_spread(target: str, price: str) -> None:
    """Half of 0.10 around 10.05: the ask to buy, the bid to sell. OTHER's half is 2."""

    fills = _run([OWN_QUOTE, OTHER_QUOTE], OrdersOwn(target, 2.0))
    assert fills == [(2.0, D(price), D("100"))]


@pytest.mark.parametrize("policy", [LiquidityCappedFill(D("1")), StrictLiquidityCappedFill(D("1"))])
def test_it_takes_its_own_instruments_size(policy: FillPolicy) -> None:
    """800 asked for and 500 displayed fills 500. OTHER displays 30."""

    fills = _run([OWN_QUOTE, OTHER_QUOTE], OrdersOwn("800", 2.0), policy=policy)
    assert fills == [(2.0, D("10.10"), D("500"))]


def test_its_participation_is_of_its_own_instruments_volume() -> None:
    """100 of 1,000 is a tenth: a hundredth of it, of 10, is 0.01. Of OTHER's 40 it is 2.5."""

    bars = [_bar(OWN, 1.0, "10", "1000"), _bar(OTHER, 2.0, "100", "40")]
    impact = _costs(NoSpread(), LinearImpact(D("0.01")))
    assert _run(bars, OrdersOwn("100", 2.0), simulator=impact) == [(2.0, D("10.01"), D("100"))]
    capped = _run(
        bars,
        OrdersOwn("200", 2.0),
        simulator=_costs(NoSpread()),
        policy=LiquidityCappedFill(D("0.1")),
    )
    assert capped == [(2.0, D("10"), D("100"))]


@pytest.mark.parametrize(
    ("target", "stop", "other", "reaching"),
    [
        # OTHER's 104 is over a buy stop at 11, and OWN's 10.10 is not.
        ("100", "11", OTHER_QUOTE, _quote(OWN, 3.0, "11.00", "11.10", "500")),
        # OTHER's 1.00 is under a sell stop at 9, and OWN's 10.00 is not.
        ("-100", "9", _quote(OTHER, 2.0, "1.00", "1.02", "30"), _quote(OWN, 3.0, "8.9", "9", "9")),
    ],
)
def test_its_stop_is_reached_by_its_own_instruments_price(
    target: str, stop: str, other: Quote, reaching: Quote
) -> None:
    order = OrdersOwn(target, 2.0, OrderTerms.stop(D(stop)))
    assert _run([OWN_QUOTE, other], order) == []
    ((at, price, _),) = _run([OWN_QUOTE, other, reaching], order)
    assert (at, price) == (3.0, reaching.ask if D(target) > 0 else reaching.bid)


def test_its_limit_is_judged_by_what_its_own_instrument_would_charge() -> None:
    """10.10 is within a limit of 10.20 and 12.05 -- OTHER's spread on OWN's mark -- is not."""

    now = OrderTerms.limit(D("10.20"), TimeInForce.FOK)
    assert _run([OWN_QUOTE, OTHER_QUOTE], OrdersOwn("100", 2.0, now)) == [
        (2.0, D("10.10"), D("100"))
    ]
    narrow = _quote(OTHER, 2.0, "100.00", "100.02", "30")
    tight = OrderTerms.limit(D("10.07"), TimeInForce.FOK)
    assert _run([OWN_QUOTE, narrow], OrdersOwn("100", 2.0, tight)) == []


def test_a_quoted_spread_is_still_refused_for_an_instrument_that_only_prints_bars() -> None:
    """The order meets OWN's bar, which carries no quote; OTHER's is not lent to it."""

    with pytest.raises(Exception, match=f"QuotedHalfSpread needs both sides.*{OWN}"):
        _run([_bar(OWN, 1.0, "10", "1000"), OTHER_QUOTE], OrdersOwn("100", 2.0))


# --------------------------------------------------------------------------- #
# What it leaves alone
# --------------------------------------------------------------------------- #


def test_an_order_kept_for_its_own_event_is_filled_there_as_it_was() -> None:
    fills = _run([OWN_QUOTE, OTHER_QUOTE, LATER_OWN_QUOTE], OrdersOwn("100", 2.0),
                 timing=FillTiming.NEXT_EVENT)  # fmt: skip
    assert fills == [(3.0, D("10.10"), D("100"))]


def test_a_model_that_reads_neither_quote_nor_size_charges_what_it_did() -> None:
    fills = _run(
        [OWN_QUOTE, OTHER_QUOTE],
        OrdersOwn("100", 2.0),
        simulator=_costs(FixedHalfSpread(D("0.03"))),
        policy=ImmediateFill(),
    )
    assert fills == [(2.0, D("10.08"), D("100"))]


def test_bounding_the_history_a_run_keeps_changes_nothing() -> None:
    """What the instrument last showed is not looked for in the events a run may drop."""

    records = [OWN_QUOTE, *(_quote(OTHER, 1.5 + i / 100, "9", "9.5", "7") for i in range(40)),
               OTHER_QUOTE]  # fmt: skip
    policy = LiquidityCappedFill(D("1"))
    whole = _run(records, OrdersOwn("800", 2.0), policy=policy)
    bounded = _run(records, OrdersOwn("800", 2.0), policy=policy,
                   retention=RetentionPolicy(market_history=2, steps=2))  # fmt: skip
    assert whole == bounded == [(2.0, D("10.10"), D("500"))]


# --------------------------------------------------------------------------- #
# The venue router reads the same market
# --------------------------------------------------------------------------- #


def test_a_router_prices_the_order_by_the_market_it_will_meet() -> None:
    """WIDE charges the quoted half spread, 0.05 a share; FLAT a fixed 0.08.

    OWN's quote makes WIDE the cheaper. Until v4.4 the router was shown no quote for
    an order placed on another instrument's event, so a venue priced by one was refused
    and the run stopped.
    """

    venues: Mapping[str, VenueExecution] = {
        "FLAT": VenueExecution(_costs(FixedHalfSpread(D("0.08")))),
        "WIDE": VenueExecution(_costs()),
    }
    config = replace(
        pipeline_config(SID), venues=venues, router=CheapestVenue(), simulator=_costs(NoSpread())
    )
    state = ExecutionPipeline.initialize(
        config, running_strategy_state(SID, OrdersOwn("100", 2.0)), 0.5
    )
    state = ExecutionPipeline.process_quote(state, OWN_QUOTE, context_factory).state
    result = ExecutionPipeline.process_quote(state, OTHER_QUOTE, context_factory)
    ((order,), (fill,)) = (result.oms_orders, result.fills)
    assert (order.metadata["venue"], fill.price) == ("WIDE", D("10.10"))


# --------------------------------------------------------------------------- #
# A split between what the instrument last showed and the order
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("ratio", "price", "size"), [("2", "5.05", "1000"), ("0.5", "20.20", "250")]
)
def test_a_split_restates_what_was_last_shown_as_it_restates_the_mark(
    ratio: str, price: str, size: str
) -> None:
    """Two for one, OWN's 10.00 / 10.10 x 500 stands for 5.00 / 5.05 x 1,000."""

    schedule = RunSchedule.of(splits=[ScheduledSplit(Split(OWN, D(ratio)), 1.5)])
    fills = _run(
        [OWN_QUOTE, OTHER_QUOTE],
        OrdersOwn("5000", 2.0),
        policy=LiquidityCappedFill(D("1")),
        schedule=schedule,
    )
    assert fills == [(2.0, D(price), D(size))]


def test_a_split_restates_a_print_and_a_bar_too() -> None:
    split = RunSchedule.of(splits=[ScheduledSplit(Split(OWN, D("4")), 1.5)])
    for shown in (_tick(OWN, 1.0, "10", "50"), _bar(OWN, 1.0, "10", "50")):
        fills = _run(
            [shown, OTHER_QUOTE],
            OrdersOwn("5000", 2.0),
            simulator=_costs(NoSpread()),
            policy=LiquidityCappedFill(D("1")),
            schedule=split,
        )
        assert fills == [(2.0, D("2.5"), D("200"))]


# --------------------------------------------------------------------------- #
# Which of the things an instrument has shown is the last
# --------------------------------------------------------------------------- #


class _Idle(BaseStrategy):
    pass


def _shown(*records: Quote | Bar | Tick) -> ExecutionPipelineState:
    state = ExecutionPipeline.initialize(
        pipeline_config(SID), running_strategy_state(SID, _Idle()), 0.5
    )
    for record in MarketDataset.of("SHOWN", records):
        state = ExecutionPipeline.process_record(state, record, context_factory).state
    return state


def _met(state: ExecutionPipelineState, event: MarketEvent) -> object:
    met = _own_market(state, event, OWN)
    assert (met.event_id, met.timestamp) == (event.event_id, event.timestamp)
    if isinstance(met, QuoteReceived):
        return met.quote
    if isinstance(met, BarClosed):
        return met.bar
    return met.tick if isinstance(met, TickReceived) else met


ON_A_QUOTE = QuoteReceived("E", 9.0, _quote(OTHER, 9.0, "100", "104", "30"))
ON_A_BAR = BarClosed("E", 9.0, _bar(OTHER, 9.0, "100", "40"))


def test_the_last_of_a_quote_a_print_and_a_bar_is_the_one_shown_last() -> None:
    quote = _quote(OWN, 1.0, "10.00", "10.10", "500")
    tick = _tick(OWN, 2.0, "10.02", "7")
    bar = _bar(OWN, 3.0, "10.03", "900")
    assert _met(_shown(quote), ON_A_QUOTE) == quote
    assert _met(_shown(quote, tick), ON_A_QUOTE) == tick
    assert _met(_shown(quote, tick, bar), ON_A_QUOTE) == bar
    late = replace(quote, timestamp=4.0)
    assert _met(_shown(tick, bar, late), ON_A_QUOTE) == late
    # Nor does an earlier one at the same price stand in for the last.
    repeated = replace(tick, price=D("10.05"))
    assert _met(_shown(quote, repeated), ON_A_QUOTE) == repeated


def test_of_two_at_one_instant_the_mark_came_from_the_last() -> None:
    quote = _quote(OWN, 1.0, "10.00", "10.10", "500")
    tick = _tick(OWN, 1.0, "10.02", "7")
    assert _met(_shown(quote, tick), ON_A_QUOTE) == tick
    assert _met(_shown(tick, quote), ON_A_QUOTE) == quote


def test_a_bar_of_the_events_interval_is_met_unless_another_showed_the_mark() -> None:
    daily = _bar(OWN, 1.0, "10", "1000")
    minute = _bar(OWN, 2.0, "11", "3", TimeFrame.M1)
    assert _met(_shown(daily), ON_A_BAR) == daily
    assert _met(_shown(daily, minute), ON_A_BAR) == minute
    # Both closing at one price, the event's own interval is taken: like for like.
    alike = replace(minute, timestamp=1.0, close=D("10"))
    assert _met(_shown(alike, daily), ON_A_BAR) == daily
    assert _met(_shown(daily, replace(alike, timestamp=2.0)), ON_A_BAR) == daily
    assert _met(_shown(daily, replace(alike, timestamp=2.0)), ON_A_QUOTE) == replace(
        alike, timestamp=2.0
    )
    # Another instrument's bars are never taken for it.
    assert _met(_shown(daily, _bar(OTHER, 3.0, "10", "5")), ON_A_QUOTE) == daily


def test_an_event_about_the_instrument_is_met_as_it_is() -> None:
    state = _shown(_quote(OWN, 1.0, "10.00", "10.10", "500"))
    book = OrderBookSnapshot(OWN, 9.0, (), (), 1)
    for event in (
        QuoteReceived("E", 9.0, _quote(OWN, 9.0, "9", "9.5", "1")),
        BarClosed("E", 9.0, _bar(OWN, 9.0, "9", "1")),
        TickReceived("E", 9.0, _tick(OWN, 9.0, "9", "1")),
        TradeReceived("E", 9.0, _tick(OWN, 9.0, "9", "1")),
        BookUpdated("E", 9.0, book),
    ):
        assert _own_market(state, event, OWN) is event


def test_an_instrument_that_showed_nothing_is_met_at_its_mark_alone() -> None:
    """A mark stated for it, not observed: no quote and no size, so a model needing one refuses."""

    state = _shown(_quote(OTHER, 1.0, "100", "104", "30"))
    stated = evolve(state, market_prices={**state.market_prices, OWN: D("7")})
    assert _met(stated, ON_A_QUOTE) == MarketEvent("E", 9.0)
    # Nor does a price of nothing say by what it was restated.
    free = _shown(replace(_tick(OWN, 1.0, "1", "3"), price=D("1")))
    unscaled = evolve(
        free,
        market=evolve(
            free.market,
            latest_ticks=free.market.latest_ticks.set(OWN, _tick(OWN, 1.0, "0", "3")),
        ),
    )
    assert _met(unscaled, ON_A_QUOTE) == _tick(OWN, 1.0, "0", "3")


def test_a_restored_run_meets_the_same_market() -> None:
    """Captured between OWN's quote and OTHER's: what a snapshot carries says which it was."""

    config = replace(pipeline_config(SID), simulator=_costs())
    strategy = OrdersOwn("800", 2.0)
    state = ExecutionPipeline.initialize(config, running_strategy_state(SID, strategy), 0.5)
    state = ExecutionPipeline.process_quote(state, OWN_QUOTE, context_factory).state
    restored = restore(
        from_primitives(deserialize(serialize(capture(state)))),
        RuntimeObjects(
            sizing_model=config.sizing_model, simulator=config.simulator, strategies={SID: strategy}
        ),
    )
    policy = LiquidityCappedFill(D("1"))
    for each in (state, restored):
        (fill,) = ExecutionPipeline.process_quote(
            each, OTHER_QUOTE, context_factory, fill_policy=policy
        ).fills
        assert (fill.filled_at, fill.price, fill.quantity) == (2.0, D("10.10"), D("500"))


def test_a_filled_order_is_closed_as_any_same_event_order_is() -> None:
    config = replace(pipeline_config(SID), simulator=_costs())
    state = ExecutionPipeline.initialize(
        config, running_strategy_state(SID, OrdersOwn("100", 2.0)), 0.5
    )
    state = ExecutionPipeline.process_quote(state, OWN_QUOTE, context_factory).state
    result = ExecutionPipeline.process_quote(state, OTHER_QUOTE, context_factory)
    ((order,), (fill,)) = (result.oms_orders, result.fills)
    done = result.state.oms.orders.find(order.order_id)
    assert (done.status, done.updated_at, fill.filled_at) == (OrderStatus.FILLED, 2.0, 2.0)
