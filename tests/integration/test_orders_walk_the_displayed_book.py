"""An order fills price by price against the book its instrument displays (ADR-0086, W25).

On the historical path, with every expected figure worked out by hand from the
book in the test. The book most of them meet::

    bids  99.9 x 50   99.8 x 70   99.5 x 300
    asks 100.1 x 40  100.2 x 60  100.4 x 200
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    ExecutionPlan,
    MarketDataset,
    RunSchedule,
)
from alphalab.backtesting.schedule import ScheduledSplit
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import OrderType
from alphalab.data.feed import TradeAggressor
from alphalab.execution.commission import FixedCommission, PerShareCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    FixedHalfSpread,
    LinearImpact,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
    PerTradeFee,
    ProportionalTax,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.fill import FillStatus
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import (
    BookWalkFill,
    DisplayedLevel,
    FillDecision,
    FillPolicy,
    FillTiming,
    ImmediateFill,
    LatencyPricing,
    LevelFill,
    LiquidityContext,
    RestRemainder,
    StrictLiquidityCappedFill,
)
from alphalab.execution.queue import QueueModel
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.slippage import FixedSlippage
from alphalab.instrument.controls import BandAction, PriceBand, TradingControls
from alphalab.instrument.registry import declare_trading_controls
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.oms.order import Order
from alphalab.oms.status import OrderStatus, Side
from alphalab.portfolio.corporate_actions import Split
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import (
    START_CASH,
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
)

D = Decimal
SID = "walker"
A, B = equity("AAA"), equity("BBB")
BIDS = (("99.9", 50), ("99.8", 70), ("99.5", 300))
ASKS = (("100.1", 40), ("100.2", 60), ("100.4", 200))

Levels = Sequence[tuple[str, int]]


def book(
    at: float, bids: Levels = BIDS, asks: Levels = ASKS, asset_id: str = A.asset_id
) -> DepthSnapshot:
    """The whole book at ``at``; its sequence is its instant, so a later one is always newer."""

    return DepthSnapshot(
        asset_id,
        at,
        int(at),
        tuple(OrderBookLevel(D(price), D(size), 1) for price, size in bids),
        tuple(OrderBookLevel(D(price), D(size), 1) for price, size in asks),
        "XNAS",
        "USD",
    )


def quote(
    at: float, bid: str, bid_size: int, ask: str, ask_size: int, asset_id: str = A.asset_id
) -> Quote:
    return Quote(asset_id, at, D(bid), D(ask), D(bid_size), D(ask_size), "XNAS", "USD")


def trade(at: float, price: str, quantity: int, asset_id: str = A.asset_id) -> Tick:
    return Tick(asset_id, at, D(price), D(quantity), f"T{at}", "XNAS", "USD", TradeAggressor.BUYER)


def feed(*events: str, asset_id: str = A.asset_id) -> list[DepthOrderEvent]:
    """Each event as ``instant action id side price size``, numbered as they come."""

    found = []
    for sequence, event in enumerate(events, 1):
        at, action, name, side, price, size = event.split()
        found.append(
            DepthOrderEvent(
                asset_id,
                float(at),
                sequence,
                DepthAction(action),
                name,
                BookSide(side),
                D(price),
                D(size),
                "XNAS",
                "USD",
            )
        )
    return found


def bar(
    at: float,
    prices: str,
    volume: int = 1_000,
    asset_id: str = A.asset_id,
    frame: TimeFrame = TimeFrame.M1,
) -> Bar:
    """A bar of ``prices``: its open, high, low and close."""

    opened, high, low, close = (D(price) for price in prices.split())
    return Bar(asset_id, at, opened, high, low, close, D(volume), None, None, frame)


class Script(BaseStrategy):
    """Asks for what it was given for each instant, at the first event of it that it hears."""

    def __init__(self, plan: Mapping[float, Sequence[Intent]]) -> None:
        self.plan = dict(plan)

    def _now(self, event: Any) -> Iterable[Intent]:
        return self.plan.pop(event.timestamp, ())

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._now(event)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._now(event)

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._now(event)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._now(event)

    def on_timer(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._now(event)


def buy(quantity: int, terms: OrderTerms = MARKET, asset_id: str = A.asset_id) -> Intent:
    return Intent(SID, asset_id, D(quantity), terms=terms)


def sell(quantity: int, terms: OrderTerms = MARKET, asset_id: str = A.asset_id) -> Intent:
    return Intent(SID, asset_id, D(-quantity), terms=terms)


def limit(price: str, time_in_force: TimeInForce = TimeInForce.GTC) -> OrderTerms:
    return OrderTerms(OrderType.LIMIT, limit_price=D(price), time_in_force=time_in_force)


def stop(price: str) -> OrderTerms:
    return OrderTerms(OrderType.STOP, stop_price=D(price), time_in_force=TimeInForce.GTC)


@dataclass(frozen=True)
class Ran:
    """A run, and what a test reads of it."""

    result: BacktestResult
    strategy: Script

    @property
    def executions(self) -> list[str]:
        """Each execution, as ``instant price quantity`` and an ``m`` when it provided liquidity."""

        return [
            f"{r.timestamp:g} {r.fill_price.normalize():f} {r.fill_quantity.normalize():f}"
            f"{' m' if r.liquidity_flag == 'MAKER' else ''}"
            for r in self.result.state.execution.history
        ]

    @property
    def orders(self) -> list[Order]:
        return list(self.result.state.oms.orders.orders())

    @property
    def cash(self) -> Decimal:
        return self.result.state.portfolio.cash.balance("USD") - START_CASH

    def held(self, asset_id: str = A.asset_id) -> Decimal:
        position = self.result.state.portfolio.positions.get(asset_id)
        return D(0) if position is None else position.quantity


def configured(
    policy: FillPolicy | None = None,
    *,
    costs: ExecutionCostModel | None = None,
    whole_units: bool = False,
    latency: float | None = None,
    **pipeline: Any,
) -> RunConfig:
    """A run of A and B that walks the book, unless ``policy`` says otherwise; frictionless."""

    simulator = ExecutionSimulator(
        cost_model=costs, latency_model=ConstantLatency(0.0 if latency is None else latency)
    )
    config = backtest_config(
        SID,
        fill_policy=BookWalkFill() if policy is None else policy,
        simulator=simulator,
        compile_analytics=False,
    )
    if latency is not None:
        pipeline["latency_pricing"] = LatencyPricing.POST_LATENCY_EVENT
    pipeline.setdefault("instruments", registry_of(A, B))
    constraints = replace(
        config.pipeline.allocation_constraints, enforce_integer_quantities=whole_units
    )
    return replace(
        config, pipeline=replace(config.pipeline, allocation_constraints=constraints, **pipeline)
    )


def strategies(strategy: Script) -> RuntimeState:
    return running_strategy_state(SID, strategy, subscriptions=frozenset({"*"}))


def run(
    records: Iterable[Any],
    plan: Mapping[float, Sequence[Intent]],
    policy: FillPolicy | None = None,
    *,
    schedule: RunSchedule | None = None,
    queue: QueueModel | None = None,
    execution: ExecutionPlan | None = None,
    **settings: Any,
) -> Ran:
    strategy = Script(plan)
    result = BacktestEngine.run(
        configured(policy, **settings),
        MarketDataset.of("WALK", tuple(records)),
        strategies(strategy),
        context_factory,
        schedule=RunSchedule() if schedule is None else schedule,
        queue=queue,
        execution=execution,
    )
    return Ran(result, strategy)


# --------------------------------------------------------------------------- #
# One order, several prices
# --------------------------------------------------------------------------- #


def test_a_market_order_takes_each_displayed_price_until_it_is_filled() -> None:
    ran = run([book(1.0)], {1.0: [buy(150)]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "1 100.4 50"]
    reports = ran.result.state.execution.history
    assert [r.status.name for r in reports] == ["PARTIAL_FILL", "PARTIAL_FILL", "FULL_FILL"]
    assert len({r.execution_id for r in reports}) == 3
    [order] = ran.orders
    assert (order.status, order.filled_quantity, order.remaining_quantity) == (
        OrderStatus.FILLED,
        D(150),
        D(0),
    )
    assert order.average_fill_price == D("100.24")  # 15,036 over 150
    assert (ran.held(), ran.cash) == (D(150), D(-15_036))


def test_a_sale_takes_the_bids_from_the_highest_down() -> None:
    ran = run([book(1.0)], {1.0: [sell(130)]})

    assert ran.executions == ["1 99.9 50", "1 99.8 70", "1 99.5 10"]
    assert (ran.held(), ran.cash) == (D(-130), D(12_976))  # 4,995 + 6,986 + 995


def test_each_execution_says_what_remained_after_it() -> None:
    events = run([book(1.0)], {1.0: [buy(150)]}).result.state.execution.events

    assert [type(event).__name__ for event in events] == [
        "ExecutionSubmitted",
        "ExecutionPartiallyFilled",
        "ExecutionPartiallyFilled",
        "ExecutionCompleted",
    ]
    assert [event.remaining_quantity for event in events[1:3]] == [D(110), D(50)]  # type: ignore[attr-defined]


def test_more_than_the_book_displays_is_not_filled_and_the_rest_is_withdrawn() -> None:
    ran = run([book(1.0)], {1.0: [buy(500)]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "1 100.4 200"]
    [order] = ran.orders
    assert (order.status, order.filled_quantity) == (OrderStatus.CANCELLED, D(300))


def test_a_remainder_the_run_rests_takes_what_the_next_book_adds() -> None:
    fuller = (("100.1", 40), ("100.2", 60), ("100.4", 200), ("100.5", 150))
    ran = run(
        [book(1.0), book(2.0), book(3.0, asks=fuller)],
        {1.0: [buy(400)]},
        remainder=RestRemainder(events=5),
    )

    # The second book displays only what the order took of the first.
    assert ran.executions == ["1 100.1 40", "1 100.2 60", "1 100.4 200", "3 100.5 100"]
    assert ran.orders[0].status is OrderStatus.FILLED


def test_a_turn_that_finds_nothing_left_is_a_turn_of_the_remainders_rest() -> None:
    fuller = (*ASKS, ("100.5", 150))
    ran = run(
        [book(1.0), book(2.0), book(3.0), book(4.0, asks=fuller)],
        {1.0: [buy(400)]},
        remainder=RestRemainder(events=2),
    )

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "1 100.4 200"]
    assert ran.orders[0].status is OrderStatus.CANCELLED


def test_a_quote_is_a_book_of_one_price_a_side() -> None:
    ran = run([quote(1.0, "99.9", 50, "100.1", 40)], {1.0: [buy(100)]})

    assert ran.executions == ["1 100.1 40"]
    assert ran.orders[0].filled_quantity == D(40)


def test_the_share_taken_is_of_every_price() -> None:
    ran = run([book(1.0)], {1.0: [buy(100)]}, BookWalkFill(D("0.25")))

    assert ran.executions == ["1 100.1 10", "1 100.2 15", "1 100.4 50"]


def test_a_run_of_whole_units_takes_whole_units_at_each_price() -> None:
    asks = (("100.1", 5), ("100.2", 7), ("100.4", 90))
    ran = run([book(1.0, asks=asks)], {1.0: [buy(20)]}, BookWalkFill(D("0.3")), whole_units=True)

    # 1.5 and 2.1 of the first two prices are 1 and 2; 17 of the 27 allowed at the third.
    assert ran.executions == ["1 100.1 1", "1 100.2 2", "1 100.4 17"]


# --------------------------------------------------------------------------- #
# What it costs
# --------------------------------------------------------------------------- #


def costed(**roles: Any) -> ExecutionCostModel:
    free: dict[str, Any] = {
        "spread_model": NoSpread(),
        "slippage_model": NoSlippage(),
        "impact_model": NoImpact(),
        "commission_model": FixedCommission(D(0)),
        "fee_model": NoFee(),
        "tax_model": NoTax(),
    }
    return ExecutionCostModel(**{**free, **roles})


def test_the_configured_spread_and_impact_are_not_paid_on_top_of_the_books() -> None:
    modelled = costed(spread_model=FixedHalfSpread(D("0.5")), impact_model=LinearImpact(D("0.01")))

    assert run([book(1.0)], {1.0: [buy(150)]}, costs=modelled).executions == [
        "1 100.1 40",
        "1 100.2 60",
        "1 100.4 50",
    ]


def test_the_configured_slippage_is_paid_on_every_price() -> None:
    ran = run([book(1.0)], {1.0: [buy(150)]}, costs=costed(slippage_model=FixedSlippage(D("0.03"))))

    assert ran.executions == ["1 100.13 40", "1 100.23 60", "1 100.43 50"]


def test_commission_fees_and_tax_are_charged_on_each_execution() -> None:
    charged = costed(
        commission_model=PerShareCommission(D("0.01")),
        fee_model=PerTradeFee(D("0.25")),
        tax_model=ProportionalTax(D("0.001"), frozenset({Side.BUY})),
    )
    ran = run([book(1.0)], {1.0: [buy(150)]}, costs=charged)

    # 0.40 + 0.25 + 4.00; 0.60 + 0.25 + 6.01; 0.50 + 0.25 + 5.02, each to the cent.
    assert [r.commission for r in ran.result.state.execution.history] == [
        D("4.65"),
        D("6.86"),
        D("5.77"),
    ]
    assert ran.cash == D(-15_036) - D("17.28")


def test_what_a_walk_cost_is_a_loss_the_moment_it_is_paid() -> None:
    """150 bought for 15,036 are worth 15,000 at the middle, not 15,060 at the last price paid."""

    ran = run([book(1.0), book(2.0)], {1.0: [buy(150)]})

    assert [step.equity - START_CASH for step in ran.result.steps] == [D(-36), D(-36)]
    assert ran.result.state.risk.peak_nav == START_CASH


def test_a_report_carries_what_the_walk_cost_against_the_books_middle() -> None:
    reports = run([book(1.0)], {1.0: [buy(150)]}).result.state.execution.history

    assert [r.slippage for r in reports] == [D("0.1"), D("0.2"), D("0.4")]


# --------------------------------------------------------------------------- #
# Limit orders
# --------------------------------------------------------------------------- #


def test_a_limit_order_takes_the_prices_within_its_limit_and_rests_with_what_is_left() -> None:
    ran = run([book(1.0)], {1.0: [buy(150, limit("100.2"))]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60"]
    [order] = ran.orders
    assert (order.status, order.remaining_quantity) == (OrderStatus.PARTIALLY_FILLED, D(50))


def test_what_is_left_fills_at_its_limit_when_more_is_displayed_there() -> None:
    ran = run(
        [
            book(1.0),
            book(2.0),  # the same book: what the order took of it, and nothing new
            book(3.0, asks=(("100.2", 90), ("100.4", 200))),  # 30 more at 100.2
            book(4.0, asks=(("100.0", 500),)),
        ],
        {1.0: [buy(150, limit("100.2"))]},
    )

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "3 100.2 30 m", "4 100.2 20 m"]
    assert ran.orders[0].status is OrderStatus.FILLED


def test_an_immediate_order_takes_what_it_can_and_the_rest_is_cancelled() -> None:
    ran = run([book(1.0), book(2.0)], {1.0: [buy(150, limit("100.2", TimeInForce.IOC))]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60"]
    assert (ran.orders[0].status, ran.orders[0].filled_quantity) == (
        OrderStatus.CANCELLED,
        D(100),
    )


@pytest.mark.parametrize(("quantity", "filled"), [(100, 100), (101, 0)])
def test_a_fill_or_kill_order_walks_for_all_it_asks_or_takes_nothing(
    quantity: int, filled: int
) -> None:
    ran = run(
        [book(1.0), book(2.0)],
        {1.0: [buy(quantity, limit("100.2", TimeInForce.FOK))], 2.0: [buy(40)]},
    )

    assert ran.orders[0].filled_quantity == filled
    # What a killed order would have taken is there for the next one.
    after = "2 100.4 40" if filled else "2 100.1 40"
    assert ran.executions[-1] == after


def test_a_price_is_within_the_limit_only_with_its_slippage_on_it() -> None:
    ran = run(
        [book(1.0)],
        {1.0: [buy(150, limit("100.2"))]},
        costs=costed(slippage_model=FixedSlippage(D("0.05"))),
    )

    assert ran.executions == ["1 100.15 40"]  # 100.2 costs 100.25


def test_an_order_takes_no_price_beyond_its_venues_band() -> None:
    band = PriceBand(A.asset_id, 0.0, None, D("99"), D("100.2"), BandAction.REFUSE)
    declared = declare_trading_controls(registry_of(A, B), TradingControls(bands=(band,)))
    ran = run([book(1.0)], {1.0: [buy(150)]}, instruments=declared)

    assert ran.executions == ["1 100.1 40", "1 100.2 60"]


def test_a_resting_order_fills_for_all_the_prices_that_reach_it_at_its_own() -> None:
    low, asks = (("99.6", 5),), (("99.7", 20), ("99.8", 30), ("99.9", 25))
    ran = run(
        [book(1.0), book(2.0, low, asks), book(3.0, low, asks)],
        {1.0: [buy(60, limit("99.8"))], 3.0: [buy(100)]},
    )

    # 50 displayed at or through 99.8, at the resting order's price; the next
    # order finds what is left of the book, and the resting one's 10 stay unfilled.
    assert ran.executions == ["2 99.8 50 m", "3 99.9 25"]


# --------------------------------------------------------------------------- #
# The orders of one run share one book
# --------------------------------------------------------------------------- #


def test_an_order_finds_what_the_one_before_it_left() -> None:
    ran = run([book(1.0)], {1.0: [buy(70), buy(70, limit("100.4"))]})

    assert ran.executions == ["1 100.1 40", "1 100.2 30", "1 100.2 30", "1 100.4 40"]


def test_a_displayed_price_is_taken_once_however_often_it_is_displayed() -> None:
    ran = run([book(1.0), book(2.0), book(3.0)], {1.0: [buy(100)], 2.0: [buy(50)], 3.0: [buy(200)]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "2 100.4 50", "3 100.4 150"]


def test_a_price_displaying_more_offers_what_it_added() -> None:
    more = (("100.1", 55), ("100.2", 60), ("100.4", 200))
    ran = run([book(1.0), book(2.0, asks=more)], {1.0: [buy(100)], 2.0: [buy(20)]})

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "2 100.1 15", "2 100.4 5"]


def test_what_comes_back_at_a_price_others_took_too_is_new() -> None:
    fewer = (("100.1", 10), ("100.2", 60))
    ran = run([book(1.0), book(2.0, asks=fewer), book(3.0)], {1.0: [buy(40)], 3.0: [buy(50)]})

    # Of the 40 at 100.1 again, 10 were there all along: the ones the first order took.
    assert ran.executions == ["1 100.1 40", "3 100.1 30", "3 100.2 20"]


def test_a_price_that_went_and_came_back_is_new() -> None:
    gone = (("100.2", 60), ("100.4", 200))
    ran = run([book(1.0), book(2.0, asks=gone), book(3.0)], {1.0: [buy(40)], 3.0: [buy(50)]})

    assert ran.executions == ["1 100.1 40", "3 100.1 40", "3 100.2 10"]


def test_a_quote_says_nothing_of_the_prices_behind_it() -> None:
    """100.4 was taken whole; a better quote does not show whether it is there again."""

    quotes = [
        quote(1.0, "99.9", 50, "100.4", 60),
        quote(2.0, "99.9", 50, "100.1", 10),
        quote(3.0, "99.9", 50, "100.4", 60),
        quote(4.0, "99.9", 50, "100.6", 30),
        quote(5.0, "99.9", 50, "100.4", 60),
    ]
    ran = run(quotes, {1.0: [buy(60)], 3.0: [buy(5)], 5.0: [buy(5)]})

    # Not at 3; at 5 it was seen to go, when 100.6 was the best.
    assert ran.executions == ["1 100.4 60", "5 100.4 5"]


def _then(side: Side, *events: str) -> list[DepthOrderEvent]:
    """An order-by-order feed of 50 at 100.1 and 30 at 100.2, or 50 and 30 bid for a sell."""

    if side is Side.BUY:
        return feed(
            "1 add b1 bid 99.9 10", "2 add s1 ask 100.1 50", "3 add s2 ask 100.2 30", *events
        )
    turned = [
        event.replace("ask 100.1", "bid 99.9").replace("ask 100.2", "bid 99.8") for event in events
    ]
    return feed("1 add s1 ask 100.1 10", "2 add b1 bid 99.9 50", "3 add b2 bid 99.8 30", *turned)


@pytest.mark.parametrize("side", [Side.BUY, Side.SELL])
def test_a_price_an_order_by_order_feed_shows_no_order_at_is_gone_however_deep(side: Side) -> None:
    """20 of the last price are taken, every order there leaves, and another comes."""

    ask = {Side.BUY: buy, Side.SELL: sell}[side]
    second = "s2" if side is Side.BUY else "b2"
    recorded = _then(side, f"4 cancel {second} ask 100.2 30", "5 add x3 ask 100.2 40")
    ran = run(recorded, {3.0: [ask(70)], 5.0: [ask(40)]})

    last = "100.2" if side is Side.BUY else "99.8"
    assert ran.executions[1:] == [f"3 {last} 20", f"5 {last} 40"]


def test_a_level_an_l2_update_removes_may_be_deeper_than_the_feed_goes() -> None:
    """Its book is so many levels: what left it is not seen to be gone, and is not sold again."""

    first = DepthSnapshot(
        A.asset_id,
        1.0,
        1,
        (OrderBookLevel(D("99.9"), D(10), 0),),
        (OrderBookLevel(D("100.1"), D(50), 0), OrderBookLevel(D("100.2"), D(30), 0)),
        "XNAS",
        "USD",
    )
    at = {"asset_id": A.asset_id, "venue": "XNAS", "currency": "USD"}
    changes = [(2.0, D(0)), (3.0, D(30))]
    updates = [
        DepthUpdate(
            timestamp=instant,
            sequence=int(instant),
            changes=(LevelChange(BookSide.ASK, D("100.2"), size),),
            **at,
        )
        for instant, size in changes
    ]
    ran = run([first, *updates], {1.0: [buy(70)], 3.0: [buy(40)]})

    assert ran.executions == ["1 100.1 50", "1 100.2 20", "3 100.2 10"]


def test_a_quote_beside_an_order_by_order_feed_says_nothing_of_the_prices_behind_it() -> None:
    recorded = _then(Side.BUY, "5 add b2 bid 99.8 5")
    records = [*recorded[:3], quote(4.0, "99.9", 10, "100.1", 45), recorded[3]]
    ran = run(records, {3.0: [buy(70)], 5.0: [buy(40)]})

    # At 4 the quote's 45 are of the 50 taken; at 5 the feed's own book is displayed again.
    assert ran.executions == ["3 100.1 50", "3 100.2 20", "5 100.1 5", "5 100.2 10"]


def test_a_quote_of_another_top_is_what_is_displayed_now() -> None:
    ran = run([book(1.0), quote(2.0, "100.4", 10, "100.6", 30)], {2.0: [buy(50)]})

    assert ran.executions == ["2 100.6 30"]


def test_buying_leaves_the_bids_as_they_were() -> None:
    ran = run([book(1.0), book(2.0)], {1.0: [buy(40)], 2.0: [sell(50), buy(5, limit("100.2"))]})

    assert sorted(ran.executions) == ["1 100.1 40", "2 100.2 5", "2 99.9 50"]


def test_an_order_placed_on_another_instruments_event_takes_its_own_book() -> None:
    other = book(1.0, bids=(("49.9", 10),), asks=(("50.1", 10), ("50.3", 10)), asset_id=B.asset_id)
    ran = run([other, book(2.0)], {2.0: [buy(15, asset_id=B.asset_id)]})

    assert ran.executions == ["2 50.1 10", "2 50.3 5"]
    assert ran.held(B.asset_id) == D(15)


# --------------------------------------------------------------------------- #
# A book stands until the instrument trades away from it
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("price", ["100.1", "100.3", "99.9", "99.0"])
def test_a_trade_at_the_best_prices_or_beyond_them_ends_the_book(price: str) -> None:
    """What is left there is not known: the order waits for the next book displayed."""

    after = book(4.0, asks=(("100.6", 500),))
    ran = run([book(1.0), trade(2.0, price, 5), trade(3.0, price, 5), after], {2.0: [buy(30)]})

    assert ran.executions == ["4 100.6 30"]


def test_a_trade_inside_the_spread_leaves_the_book_standing() -> None:
    ran = run([book(1.0), trade(2.0, "100.0", 5)], {2.0: [buy(50)]})

    assert ran.executions == ["2 100.1 40", "2 100.2 10"]


@pytest.mark.parametrize(
    ("closed", "executions"),
    [
        ("100.0", ["60 100.1 30"]),
        ("100.1", ["60 100.1 30"]),
        ("100.2", ["61 100.1 30"]),
        ("99.8", ["61 100.1 30"]),
    ],
)
def test_a_bar_that_closed_beyond_the_best_prices_ends_the_book(
    closed: str, executions: list[str]
) -> None:
    minute = bar(60.0, f"100 101 99 {closed}")
    ran = run([book(1.0), minute, book(61.0)], {60.0: [buy(30)]})

    assert ran.executions == executions


def test_a_price_that_comes_back_does_not_bring_the_book_back() -> None:
    ran = run(
        [book(1.0), trade(2.0, "100.8", 5), trade(3.0, "100.0", 5), book(4.0)],
        {3.0: [buy(30)]},
    )

    assert ran.executions == ["4 100.1 30"]


def test_an_order_waiting_for_a_book_at_the_end_is_still_working() -> None:
    ran = run([book(1.0), trade(2.0, "100.8", 5)], {2.0: [buy(30)]})

    assert ran.executions == []
    assert ran.orders[0].status is OrderStatus.ACCEPTED


def test_a_limit_order_priced_to_take_waits_and_takes_the_displayed_prices() -> None:
    later = book(3.0, asks=(("100.3", 20), ("100.5", 50)))
    ran = run(
        [book(1.0), trade(2.0, "100.6", 5), later, book(4.0, asks=(("100.5", 90),))],
        {2.0: [buy(40, limit("100.6"))]},
    )

    assert ran.executions == ["3 100.3 20", "3 100.5 20"]


def test_a_limit_order_priced_to_rest_is_filled_at_its_limit() -> None:
    """The mark is 100.6 when it is placed, so a bid at 100.4 rests, and is reached there."""

    later = book(3.0, asks=(("100.3", 20), ("100.5", 50)))
    ran = run([book(1.0), trade(2.0, "100.6", 5), later], {2.0: [buy(40, limit("100.4"))]})

    assert ran.executions == ["3 100.4 20 m"]


def test_an_immediate_order_has_its_one_turn_at_the_next_book() -> None:
    later = book(3.0, asks=(("100.3", 20), ("100.5", 50)))
    ran = run(
        [book(1.0), trade(2.0, "100.6", 5), later, book(4.0)],
        {2.0: [buy(40, limit("100.4", TimeInForce.IOC))]},
    )

    assert ran.executions == ["3 100.3 20"]
    assert ran.orders[0].status is OrderStatus.CANCELLED


def test_an_order_whose_life_ends_while_it_waits_expires() -> None:
    dated = OrderTerms(
        OrderType.LIMIT,
        limit_price=D("100.9"),
        time_in_force=TimeInForce.GTD,
        expire_at=2.5,
    )
    ran = run([book(1.0), trade(2.0, "100.6", 5), book(3.0)], {2.0: [buy(40, dated)]})

    assert ran.executions == []
    assert ran.orders[0].status is OrderStatus.EXPIRED


# --------------------------------------------------------------------------- #
# Stops
# --------------------------------------------------------------------------- #


def test_a_stop_the_book_reaches_takes_that_book() -> None:
    higher = book(2.0, bids=(("100.2", 9),), asks=(("100.5", 40), ("100.7", 60)))
    ran = run([book(1.0), higher], {1.0: [buy(50, stop("100.5"))]})

    assert ran.executions == ["2 100.5 40", "2 100.7 10"]


def test_a_stop_a_trade_reaches_takes_the_next_book() -> None:
    higher = book(3.0, bids=(("100.6", 9),), asks=(("100.8", 40), ("100.9", 60)))
    ran = run([book(1.0), trade(2.0, "100.6", 5), higher], {1.0: [buy(50, stop("100.5"))]})

    assert ran.executions == ["3 100.8 40", "3 100.9 10"]
    assert ran.orders[0].triggered_at == 2.0


def test_a_stop_reached_inside_a_bar_fills_at_the_price_that_reached_it() -> None:
    minute = bar(61.0, "100.0 100.9 99.9 100.8")
    ran = run([book(1.0), minute, book(62.0)], {1.0: [buy(50, stop("100.5"))]})

    assert ran.executions == ["61 100.5 50"]


def test_a_stop_limit_a_trade_reaches_meets_the_next_book_within_its_limit() -> None:
    terms = OrderTerms(
        OrderType.STOP_LIMIT,
        limit_price=D("100.8"),
        stop_price=D("100.5"),
        time_in_force=TimeInForce.GTC,
    )
    higher = book(3.0, bids=(("100.6", 9),), asks=(("100.8", 40), ("100.9", 60)))
    ran = run([book(1.0), trade(2.0, "100.6", 5), higher], {1.0: [buy(50, terms)]})

    assert ran.executions == ["3 100.8 40"]
    assert ran.orders[0].remaining_quantity == D(10)


# --------------------------------------------------------------------------- #
# Orders held to a later event
# --------------------------------------------------------------------------- #


def test_a_held_market_order_takes_the_book_of_the_next_event() -> None:
    later = book(2.0, asks=(("100.3", 10), ("100.6", 90)))
    ran = run([book(1.0), later], {1.0: [buy(30)]}, fill_timing=FillTiming.NEXT_EVENT)

    assert ran.executions == ["2 100.3 10", "2 100.6 20"]


@pytest.mark.parametrize("held", ["next event", "latency"])
def test_a_held_limit_order_takes_or_rests_as_it_was_priced_when_placed(held: str) -> None:
    """The best ask was 100.1: a bid there takes, at 99.6 then; one at 99.8 was resting."""

    later = book(3.0, bids=(("99.4", 5),), asks=(("99.6", 10), ("99.7", 90)))
    options: dict[str, Any] = (
        {"fill_timing": FillTiming.NEXT_EVENT} if held == "next event" else {"latency": 1.5}
    )
    ran = run(
        [book(1.0), later],
        {1.0: [buy(30, limit("100.1")), buy(30, limit("99.8"))]},
        **options,
    )

    assert ran.executions == ["3 99.6 10", "3 99.7 20", "3 99.8 30 m"]


def test_an_order_is_priced_by_the_book_it_finds_when_its_latency_ends() -> None:
    """Sent at 1.0 and there at 2.5, with 100.1 offered when it left."""

    def at(offered: str, price: str) -> list[str]:
        passed = book(2.0, bids=(("99.3", 5),), asks=((offered, 90),))
        met = book(3.0, bids=(("99.4", 5),), asks=(("99.6", 10), ("99.7", 90)))
        return run([book(1.0), passed, met], {1.0: [buy(30, limit(price))]}, latency=1.5).executions

    # Offered at 99.8 by the time it gets there, a bid at 99.8 takes ...
    assert at("99.8", "99.8") == ["3 99.6 10", "3 99.7 20"]
    # ... and offered at 100.4, one at 100.1 rests, and is reached there.
    assert at("100.4", "100.1") == ["3 100.1 30 m"]


@pytest.mark.parametrize(("closed", "executions"), [("100.0", ["70 100.1 30"]), ("100.6", [])])
def test_an_order_that_gets_there_within_a_bar_is_priced_by_its_close(
    closed: str, executions: list[str]
) -> None:
    """It left when 100.1 was offered. A close at 100.6 ends the book, and is beyond its limit."""

    later = book(71.0, asks=(("100.0", 9), ("100.1", 90)))
    ran = run(
        [book(1.0), bar(70.0, f"100 101 99 {closed}"), later],
        {1.0: [buy(30, limit("100.1"))]},
        latency=30.0,
    )

    assert ran.executions == (executions or ["71 100.1 30 m"])


def test_a_limit_order_for_an_auction_is_in_it_whatever_the_book_displayed() -> None:
    on_close = OrderTerms(OrderType.LIMIT, limit_price=D("104"), time_in_force=TimeInForce.CLS)
    days = [bar(86_400.0 * n, "100 101 99 100.5", frame=TimeFrame.D1) for n in (1, 2)]
    ran = run(
        [days[0], book(86_401.0), days[1]],
        {86_401.0: [buy(10, on_close)]},
        fill_timing=FillTiming.NEXT_EVENT,
    )

    assert ran.executions == ["172800 100.5 10 m"]


def test_the_next_open_is_one_price() -> None:
    minute = bar(61.0, "100.4 100.9 99.9 100.8")
    ran = run([book(1.0), minute], {1.0: [buy(150)]}, fill_timing=FillTiming.NEXT_OPEN)

    assert ran.executions == ["61 100.4 150"]


# --------------------------------------------------------------------------- #
# Instruments that display no book
# --------------------------------------------------------------------------- #


def test_an_order_in_an_instrument_that_never_displayed_a_book_is_refused() -> None:
    with pytest.raises(ExecutionValidationError, match=r"has shown none by 60\.0, nor a quote"):
        run([bar(60.0, "100 101 99 100")], {60.0: [buy(10)]})


def test_what_fills_it_otherwise_is_the_callers_to_name() -> None:
    capped = BookWalkFill(otherwise=StrictLiquidityCappedFill(D("0.01")))
    minutes = [bar(60.0, "100 101 99 100"), bar(61.0, "100 100 95 98"), book(62.0)]
    ran = run(minutes, {60.0: [buy(30), buy(8, limit("97"))], 62.0: [buy(50)]}, capped)

    # 1% of 1,000 at the bar's close; its limit reached inside the next; then the book.
    assert ran.executions == ["60 100 10", "61 97 8 m", "62 100.1 40", "62 100.2 10"]


# --------------------------------------------------------------------------- #
# A split
# --------------------------------------------------------------------------- #


def test_a_split_ends_a_book_nothing_was_taken_from() -> None:
    other = book(3.0, asset_id=B.asset_id)
    ran = run(
        [book(1.0), other, book(4.0, bids=(("49.9", 9),), asks=(("50.1", 90),))],
        {3.0: [buy(50)]},
        schedule=RunSchedule.of(splits=[ScheduledSplit(Split(A.asset_id, D(2)), 2.0)]),
    )

    assert ran.executions == ["4 50.1 50"]


def test_after_a_split_an_order_waits_for_a_book_in_the_new_units() -> None:
    halved = [(f"{D(p) / 2}", s * 2) for p, s in ASKS]
    bids = [(f"{D(p) / 2}", s * 2) for p, s in BIDS]
    other = book(3.0, asset_id=B.asset_id)
    ran = run(
        [book(1.0), other, book(4.0, bids=bids, asks=halved)],
        {1.0: [buy(50)], 3.0: [buy(100)]},
        schedule=RunSchedule.of(splits=[ScheduledSplit(Split(A.asset_id, D(2)), 2.0)]),
    )

    # The first order took 40 at 100.1 and 10 at 100.2: 80 at 50.05 and 20 at 50.1.
    assert ran.executions == ["1 100.1 40", "1 100.2 10", "4 50.1 100"]
    assert ran.held() == D(200)


# --------------------------------------------------------------------------- #
# What a policy may answer
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Answers:
    """A policy that walks, and gives one answer whatever it is offered."""

    decision: FillDecision

    def decide(self, context: LiquidityContext) -> FillDecision:
        return self.decision

    def walk(
        self,
        context: LiquidityContext,
        levels: tuple[DisplayedLevel, ...] | None,
        *,
        whole_units: bool,
    ) -> FillDecision:
        return self.decision


class Told:
    """The walk, keeping the price and the best size each order's context states."""

    def __init__(self) -> None:
        self.told: list[tuple[Decimal, Decimal | None]] = []

    def decide(self, context: LiquidityContext) -> FillDecision:
        return BookWalkFill().decide(context)

    def walk(
        self,
        context: LiquidityContext,
        levels: tuple[DisplayedLevel, ...] | None,
        *,
        whole_units: bool,
    ) -> FillDecision:
        self.told.append((context.price, context.available_quantity))
        return BookWalkFill().walk(context, levels, whole_units=whole_units)


def test_a_policy_is_told_the_middle_of_the_book_and_the_size_at_its_best_price() -> None:
    """The mark is the trade's, 100.05, inside a book that still stands."""

    policy = Told()
    run([book(1.0), trade(2.0, "100.05", 5)], {2.0: [buy(10)]}, policy)

    assert policy.told == [(D("100"), D(40))]


def answered(status: FillStatus, *fills: tuple[str, str], quantity: str | None = None) -> Answers:
    taken = tuple(LevelFill(D(price), D(size)) for price, size in fills)
    return Answers(FillDecision(status, None if quantity is None else D(quantity), taken))


@pytest.mark.parametrize(
    ("answer", "whole_units", "why"),
    [
        (answered(FillStatus.FULL_FILL), False, "named 0 displayed prices"),
        (answered(FillStatus.NO_FILL, ("100.1", "5")), False, "NO_FILL and named 1"),
        (answered(FillStatus.PARTIAL_FILL, ("100.15", "5")), False, "100.15 is not offered"),
        (
            answered(FillStatus.PARTIAL_FILL, ("100.2", "5"), ("100.1", "5")),
            False,
            "not after the price named before",
        ),
        (
            answered(FillStatus.PARTIAL_FILL, ("100.1", "5"), ("100.1", "5")),
            False,
            "not after the price named before",
        ),
        (answered(FillStatus.PARTIAL_FILL, ("100.1", "41")), False, "40 is left at 100.1"),
        (answered(FillStatus.PARTIAL_FILL, ("100.1", "0")), False, "it takes 0"),
        (answered(FillStatus.PARTIAL_FILL, ("100.1", "-5")), False, "it takes -5"),
        (
            answered(FillStatus.FULL_FILL, ("100.1", "40"), ("100.2", "11")),
            False,
            "come to 51, against 50",
        ),
        (answered(FillStatus.PARTIAL_FILL, ("100.1", "5"), quantity="6"), False, "and 6 stated"),
        (answered(FillStatus.PARTIAL_FILL, ("100.1", "2.5")), True, "whole units"),
    ],
)
def test_an_answer_the_book_or_the_order_cannot_give_is_refused(
    answer: Answers, whole_units: bool, why: str
) -> None:
    with pytest.raises(ExecutionValidationError, match=why):
        run([book(1.0)], {1.0: [buy(50)]}, answer, whole_units=whole_units)


def test_a_policy_that_rejects_an_order_ends_it() -> None:
    ran = run([book(1.0)], {1.0: [buy(50)]}, answered(FillStatus.REJECTED))

    assert (ran.executions, ran.orders[0].status) == ([], OrderStatus.REJECTED)


def test_an_answer_for_an_instrument_without_a_book_names_no_displayed_price() -> None:
    answer = answered(FillStatus.FULL_FILL, ("100", "10"))
    with pytest.raises(ExecutionValidationError, match="was given no displayed price"):
        run([bar(60.0, "100 101 99 100")], {60.0: [buy(10)]}, answer)


# --------------------------------------------------------------------------- #
# What a run that does not walk keeps
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("policy", [ImmediateFill(), StrictLiquidityCappedFill()])
def test_a_run_whose_policy_does_not_walk_fills_at_one_price(policy: FillPolicy) -> None:
    ran = run([book(1.0)], {1.0: [buy(150)]}, policy)

    # The midpoint, for all of it or for the 40 the best ask displays.
    size = 150 if isinstance(policy, ImmediateFill) else 40
    assert ran.executions == [f"1 100 {size}"]
    assert ran.result.state.execution.walked is None


def test_the_assumptions_say_that_a_run_walked_the_book() -> None:
    walked = run([book(1.0)], {1.0: [buy(150)]}).result.config
    plain = replace(walked, fill_policy=ImmediateFill())

    said = execution_assumptions(walked.pipeline, walked.fill_policy)
    assert said.fill_policy == "BookWalkFill(participation_rate=1, otherwise=None)"
    assert not said.frictionless and not said.unlimited_liquidity
    assert any("traded at the prices" in each for each in said.venue_conditions)
    before = execution_assumptions(plain.pipeline, plain.fill_policy)
    assert before.frictionless and before.venue_conditions == ()
