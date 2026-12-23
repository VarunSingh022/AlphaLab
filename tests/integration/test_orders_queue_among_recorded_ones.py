"""A run's orders in the queue of an order-by-order feed, on every path (ADR-0087, W26).

What the model does with one event is ``tests/unit/execution/test_recorded_order_queue.py``'s,
and every fill and place of random feeds is held to a book matched by hand in
``tests/regression/test_every_place_in_a_recorded_queue_is_exact.py``. Here an
order rests through a halt, an auction or its latency, is made smaller, is placed
by a timer or at another instrument's event, takes from the book before it rests,
is a plan's child, shares what an event offers with the run's others, meets a feed
that began after it; and the run is paused, saved and resumed.

Every expected figure is worked out by hand from the feed in the test. The one
most of them begin with, and the run's bid for 100 at 99.9 placed at its last event::

    offers  100.1 x 50 (s1)
    bids     99.9 x 30 (b1), then x 20 (b2)
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    AlgorithmAssignment,
    AlgorithmicQueuedResult,
    ExecutionPlan,
    MarketDataset,
    PausedReplay,
    QueuedResult,
    QueueModelError,
    ReplayBacktest,
    ReplayResult,
    RunSchedule,
    ScheduledSplit,
)
from alphalab.backtesting.engine import initialize
from alphalab.backtesting.queueing import capture_queue, queue_from_primitives
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.common.persistent_map import PersistentSet
from alphalab.core.enums import OrderType, Side
from alphalab.data.feed import TradeAggressor
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.policy import (
    BookWalkFill,
    FillPolicy,
    FillTiming,
    ImmediateFill,
    LatencyPricing,
    LiquidityCappedFill,
)
from alphalab.execution.queue import (
    FillProbability,
    MarketByOrderQueue,
    PriceTimeQueue,
    QueueBook,
    QueueModel,
    QueuePosition,
    QueueReach,
    QueueTurn,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.controls import BandAction, PriceBand, TradingControls, TradingHalt
from alphalab.instrument.registry import declare_trading_controls
from alphalab.lifecycle import digest_run
from alphalab.market.depth import BookSide, DepthAction, DepthOrderEvent
from alphalab.market.tick import Tick
from alphalab.oms.status import OrderStatus
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import Split
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineResult,
    ExecutionRouting,
    _Reached,
    _share_out,
)
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.events import Intent, IntentKind, TimerEvent
from tests.integration.harness import context_factory, registry_of
from tests.integration.test_orders_walk_the_displayed_book import (
    SID,
    A,
    B,
    Ran,
    Script,
    bar,
    book,
    buy,
    configured,
    limit,
    quote,
    sell,
    strategies,
    trade,
)
from tests.integration.test_orders_walk_the_displayed_book import run as walked

D = Decimal
QUEUE = MarketByOrderQueue()
#: One child of the whole parent, worked for ten minutes.
WHOLE = ExecutionPlan(AlgorithmAssignment(TWAP(1, Urgency.neutral()), 600.0, D("1")))
NEXT: dict[str, Any] = {"fill_timing": FillTiming.NEXT_EVENT}

BEGINS = ("1 add s1 ask 100.1 50", "2 add b1 bid 99.9 30", "3 add b2 bid 99.9 20")
BID = {3.0: [buy(100, limit("99.9"))]}
#: b1 trades, b2 is cancelled in part and then trades; b3, behind the run's bid,
#: trades twice; and an offer comes down to it once no recorded bid is left there.
AFTER = (
    "4 add b3 bid 99.9 40",
    "5 execute b1 bid 99.9 30",
    "6 cancel b2 bid 99.9 5",
    "7 execute b2 bid 99.9 15",
    "8 execute b3 bid 99.9 6",
    "9 execute b3 bid 99.9 34",
    "10 add s2 ask 99.9 7",
)
FILLED = ["8 99.9 6 m", "9 99.9 34 m", "10 99.9 7 m"]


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


def run(
    records: Sequence[Any],
    plan: Mapping[float, Sequence[Intent]],
    policy: FillPolicy | None = None,
    *,
    queue: QueueModel = QUEUE,
    **settings: Any,
) -> Ran:
    """A run that fills what it is offered at one price, unless ``policy`` says otherwise."""

    return walked(records, plan, policy or ImmediateFill(), queue=queue, **settings)


def places(ran: Ran | Any) -> list[QueuePosition]:
    result = ran.result if isinstance(ran, Ran) else ran
    assert isinstance(result, QueuedResult | AlgorithmicQueuedResult)
    return list(result.queue.positions.values())


def at(ahead: str, *behind: str, price: str = "99.9", unmet: bool = False) -> QueuePosition:
    return QueuePosition(D(price), D(ahead), PersistentSet(behind), unmet)


# --------------------------------------------------------------------------- #
# A resting order
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("settings", [{}, NEXT], ids=["same event", "next event"])
@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_an_order_fills_as_those_behind_it_trade_and_as_offers_come_to_it(
    settings: dict[str, Any], execution: ExecutionPlan | None
) -> None:
    ran = run(feed(*BEGINS, *AFTER), BID, execution=execution, **settings)

    assert ran.executions == FILLED
    assert places(ran) == [at("0")]


def test_an_order_keeps_its_place_through_events_that_fill_nothing() -> None:
    ran = run(feed(*BEGINS, *AFTER[:3]), BID)

    assert ran.executions == []
    assert places(ran) == [at("15", "b3")]


def test_an_offer_is_met_by_those_who_trade_above_it_or_come_up_to_it() -> None:
    begins = ("1 add b1 bid 99.9 50", "2 add s1 ask 100.1 30")
    ran = run(
        feed(
            *begins,
            "3 add s2 ask 100.1 40",
            "4 execute s1 ask 100.1 30",
            "5 execute s2 ask 100.1 12",
            "6 add s3 ask 100.3 9",
            "7 cancel s2 ask 100.1 28",
            "8 execute s3 ask 100.3 4",
            "9 add b2 bid 100.1 5",
        ),
        {2.0: [sell(100, limit("100.1"))]},
    )

    assert ran.executions == ["5 100.1 12 m", "8 100.1 4 m", "9 100.1 5 m"]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
@pytest.mark.parametrize("policy", [ImmediateFill(), BookWalkFill()], ids=["one price", "walked"])
def test_an_event_that_empties_a_side_of_the_book_fills_what_it_met(
    execution: ExecutionPlan | None, policy: FillPolicy
) -> None:
    """Such an event prices nothing, and gives no order a turn but for what traded there."""

    ran = run(
        feed(
            *BEGINS[:2],
            "3 add b2 bid 99.9 5",
            "4 execute b1 bid 99.9 30",
            "5 execute b2 bid 99.9 5",  # the last bid: an offer alone is left
            "6 add b3 bid 99.8 40",
            "7 execute b3 bid 99.8 2",
            "8 cancel b3 bid 99.8 38",
            "9 add s2 ask 99.9 8",  # offers alone, and one at the run's bid
            "10 execute s2 ask 99.9 8",
        ),
        {2.0: [buy(100, limit("99.9"))]},
        policy,
        execution=execution,
    )

    assert ran.executions == ["5 99.9 5 m", "7 99.9 2 m", "9 99.9 8 m"]
    assert ran.held() == 15


def test_a_parent_completed_where_a_side_is_empty_ends_there() -> None:
    ran = run(
        feed(*BEGINS[:2], "3 cancel b1 bid 99.9 30", "4 add s2 ask 99.9 8", "5 add b2 bid 99.1 1"),
        {2.0: [buy(8, limit("99.9"))]},
        execution=WHOLE,
    )

    assert ran.executions == ["4 99.9 8 m"]
    [parent] = ran.result.algorithms.finished.values()  # type: ignore[attr-defined]
    assert (parent.status.name, parent.at) == ("FILLED", 4.0)
    assert ran.orders[0].status.name == "FILLED"


def test_an_event_that_empties_a_side_prices_no_other_order() -> None:
    """A stop and a market order wait there for a price, and no other queue model has a turn."""

    records = feed(*BEGINS[:2], "3 execute b1 bid 99.9 30")
    plan = {2.0: [buy(100, limit("99.9"))]}
    assert run(records, plan).executions == []
    assert places(run(records, plan)) == [at("0")]
    assert run(records, plan, queue=PriceTimeQueue()).executions == []
    placed = run(records, {2.0: [buy(5)]}, **NEXT)
    assert placed.executions == [] and placed.orders[0].is_open


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
@pytest.mark.parametrize(
    "through",
    [trade(4.5, "99.0", 900), bar(4.5, "100 100 98 99"), bar(60.0, "100 100 98 99")],
    ids=["a print", "a bar", "a later bar"],
)
def test_a_print_or_a_bar_through_its_limit_fills_nothing(
    through: Any, execution: ExecutionPlan | None
) -> None:
    """A feed of every order says what traded: a print repeats it, or is of another market."""

    recorded = feed(*BEGINS, *AFTER)
    records = sorted([*recorded, through], key=lambda each: each.timestamp)
    ran = run(records, BID, execution=execution)

    assert ran.executions == FILLED
    assert places(ran) == [at("0")]


# --------------------------------------------------------------------------- #
# Its first turn
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_an_order_held_to_the_next_event_meets_what_is_displayed_there(
    execution: ExecutionPlan | None,
) -> None:
    ran = run(
        feed(*BEGINS, "4 add s2 ask 100.2 60", "5 add s3 ask 100.3 5", "6 add s4 ask 100.2 9"),
        {3.0: [buy(200, limit("100.2"))]},
        execution=execution,
        **NEXT,
    )

    # The 110 offered within its limit, and the 9 that came: each once, at its limit.
    assert ran.executions == ["4 100.2 110 m", "6 100.2 9 m"]


def test_an_order_kept_by_its_latency_joins_where_it_gets_there() -> None:
    ran = run(
        feed(
            *BEGINS,
            "4 cancel b1 bid 99.9 30",  # gone before the order got there, at 4.5
            "5 add b3 bid 99.9 7",
            "6 execute b2 bid 99.9 20",
            "7 execute b3 bid 99.9 4",
        ),
        {2.0: [buy(100, limit("99.9"))]},
        latency=2.5,
    )

    assert ran.executions == ["7 99.9 4 m"]
    assert places(ran) == [at("0", "b3")]
    # Still on its way, it stands nowhere.
    early = run(feed(*BEGINS, "4 cancel b1 bid 99.9 30"), {2.0: BID[3.0]}, latency=2.5)
    assert places(early) == []


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_an_order_still_to_meet_a_displayed_book_is_in_no_queue_until_it_does(
    execution: ExecutionPlan | None,
) -> None:
    """A trade ended the book it was priced to take from: it waits for the next one shown."""

    recorded = feed(*BEGINS, "5 add s2 ask 100.3 9", "6 add s3 ask 100.7 2")
    records = [*recorded[:3], trade(3.5, "100.6", 5), *recorded[3:]]
    plan = {3.5: [buy(90, limit("100.6"))]}
    waiting = run(records[:4], plan, BookWalkFill(), execution=execution)
    arrived = run(records, plan, BookWalkFill(), execution=execution)

    assert (waiting.executions, places(waiting)) == ([], [])
    assert arrived.executions == ["5 100.1 50", "5 100.3 9"]
    assert places(arrived) == [at("0", price="100.6")]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_an_order_still_to_meet_a_displayed_book_meets_no_order_before_it(
    execution: ExecutionPlan | None,
) -> None:
    """With no bid the book shows no spread: it is not one to take from, nor to rest in."""

    first, second, third, fourth = feed(
        "1 add s1 ask 100.1 50",
        "2 add b1 bid 99.9 30",
        "3 cancel b1 bid 99.9 30",
        "4 add b2 bid 99.8 5",
    )
    ran = run(
        [first, second, trade(2.5, "100.6", 5), third, fourth],
        {2.5: [buy(90, limit("100.6"))]},
        BookWalkFill(),
        execution=execution,
    )

    assert ran.executions == ["4 100.1 50"]
    assert places(ran) == [at("0", price="100.6")]


def test_an_order_that_got_there_where_a_side_is_empty_is_not_new_at_the_next_price() -> None:
    """It got there at 4.5 and rests from 5: a middle below its limit at 6 is not its to take."""

    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add b1 bid 99.9 10",
            "4 execute b1 bid 99.9 10",
            "5 add s2 ask 100 4",
            "6 add low bid 99.0 1",
            "7 execute low bid 99.0 1",
        ),
        {2.0: [buy(20, limit("99.9"))]},
        latency=2.5,
    )

    assert ran.executions == ["7 99.9 1 m"]


def test_an_order_that_got_there_where_a_side_is_empty_is_not_new_at_a_bar_either() -> None:
    """It rests from 5, so a bar that opened before it got there and closes below it is not its."""

    recorded = feed("1 add s1 ask 100.1 50", "2 add b1 bid 99.9 10", "5 execute b1 bid 99.9 10")
    plan = {2.0: [buy(20, limit("99.9"))]}
    closes = bar(6.0, "99.9 100.1 99.5 99.5")
    rested = run([*recorded, closes], plan, latency=2.5)
    # Had the feed shown nothing after the order got there, the bar's close is the first it meets.
    new = run([*recorded[:2], closes], plan, latency=2.5)

    assert (rested.executions, places(rested)) == ([], [at("0")])
    assert new.executions == ["6 99.5 20"]


def test_an_order_placed_between_events_joins_behind_what_rested_there() -> None:
    asks = RunSchedule.of(timers=[TimerEvent("ASK", 2.5, "ask", "INTERVAL")])
    ran = run(feed(*BEGINS), {2.5: [buy(100, limit("99.9"))]}, schedule=asks)

    assert places(ran) == [at("30", "b2")]


def test_an_order_placed_at_another_instruments_event_joins_its_own_queue() -> None:
    first, second, third = feed(*BEGINS)
    records = [first, second, quote(2.5, "49.9", 9, "50.1", 9, B.asset_id), third]
    ran = run(records, {2.5: [buy(100, limit("99.9"))]})

    assert places(ran) == [at("30", "b2")]


def test_a_stop_limit_joins_the_queue_where_it_is_triggered() -> None:
    terms = OrderTerms(
        OrderType.STOP_LIMIT,
        limit_price=D("99.9"),
        stop_price=D("100.4"),
        time_in_force=TimeInForce.GTC,
    )
    ran = run(
        feed(
            *BEGINS[:2],
            "3 cancel s1 ask 100.1 50",
            "4 add s2 ask 101.5 5",  # marked at 100.7: the stop is reached
            "5 add b2 bid 99.9 20",
            "6 execute b1 bid 99.9 30",
            "7 execute b2 bid 99.9 6",
        ),
        {2.0: [buy(100, terms)]},
    )

    assert ran.executions == ["7 99.9 6 m"]
    assert places(ran) == [at("0", "b2")]


# --------------------------------------------------------------------------- #
# While nothing trades
# --------------------------------------------------------------------------- #

RESTS = (
    *BEGINS,
    "4 cancel b1 bid 99.9 30",
    "5 execute b2 bid 99.9 5",
    "6 cancel b2 bid 99.9 15",
    "6.2 add s2 ask 99.9 8",
    "7 add low bid 99.0 1",
    "8 execute low bid 99.0 1",
)


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
@pytest.mark.parametrize(
    "controls",
    [
        TradingControls(halts=(TradingHalt(3.5, 6.5, asset_id=A.asset_id),)),
        TradingControls(
            bands=(PriceBand(A.asset_id, 3.5, 6.5, D("99.95"), D("101"), BandAction.REFUSE),)
        ),
    ],
    ids=["halted", "its price refused"],
)
def test_a_place_moves_while_nothing_trades_and_what_came_is_met_after(
    controls: TradingControls, execution: ExecutionPlan | None
) -> None:
    ran = run(
        feed(*RESTS),
        BID,
        execution=execution,
        instruments=declare_trading_controls(registry_of(A, B), controls),
    )
    free = run(feed(*RESTS), BID, execution=execution)

    assert ran.executions == ["7 99.9 8 m", "8 99.9 1 m"]
    assert free.executions == ["6.2 99.9 8 m", "8 99.9 1 m"]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_what_comes_while_the_markets_price_is_refused_is_met_after(
    execution: ExecutionPlan | None,
) -> None:
    """The bid's own price is within the band: the market's, 99.55 and then 99.45, is not."""

    band = PriceBand(A.asset_id, 3.5, 6.5, D("99.85"), D("101"), BandAction.REFUSE)
    ran = run(
        feed(
            *BEGINS,
            "3.6 add low bid 99.0 1",
            "4 cancel b1 bid 99.9 30",
            "5 execute b2 bid 99.9 5",
            "6 cancel b2 bid 99.9 15",
            "6.2 add s2 ask 99.9 8",
            "7 add low2 bid 99.0 1",
        ),
        BID,
        execution=execution,
        instruments=declare_trading_controls(registry_of(A, B), TradingControls(bands=(band,))),
    )

    assert ran.executions == ["7 99.9 8 m"]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_an_order_placed_in_a_halt_meets_after_it_what_was_displayed_then(
    execution: ExecutionPlan | None,
) -> None:
    halted = TradingControls(halts=(TradingHalt(3.5, 6.5, asset_id=A.asset_id),))
    ran = run(
        feed(
            "1 add s1 ask 99.9 8",
            "2 add low bid 99.0 1",
            "4 add low2 bid 99.0 1",
            "7 add low3 bid 99.0 1",
            "8 add low4 bid 99.0 1",
        ),
        {4.0: [buy(20, limit("99.9"))]},
        execution=execution,
        instruments=declare_trading_controls(registry_of(A, B), halted),
    )

    assert ran.executions == ["7 99.9 8 m"]


def test_an_order_that_waits_for_an_auction_is_met_by_no_order_before_it() -> None:
    """The halt is over at 5, and with no bid there is no price to reopen at until 6."""

    halted = TradingControls(halts=(TradingHalt(3.5, 4.5, asset_id=A.asset_id, auction=True),))
    ran = run(
        feed(
            *BEGINS,
            "4 cancel b1 bid 99.9 30",
            "4.2 cancel b2 bid 99.9 20",
            "5 add s2 ask 99.9 8",
            "6 add low bid 99.0 1",
        ),
        BID,
        instruments=declare_trading_controls(registry_of(A, B), halted),
    )

    assert ran.executions == ["6 99.45 100 m"]


@pytest.mark.parametrize("empties", [False, True], ids=["two sides", "one side"])
def test_an_order_that_waits_for_an_auction_keeps_its_place_and_trades_after_it(
    empties: bool,
) -> None:
    """The market reopens at 100: not the bid's price, so it crosses nothing there."""

    halted = TradingControls(halts=(TradingHalt(3.5, 4.5, asset_id=A.asset_id, auction=True),))
    reopens = ("5 cancel s1 ask 100.1 50", "5.5 add s2 ask 100.1 5") if empties else ()
    ran = run(
        feed(
            *BEGINS,
            "4 cancel b1 bid 99.9 30",
            *reopens,
            "6 execute b2 bid 99.9 5",
            "7 add b3 bid 99.9 40",
            "8 execute b2 bid 99.9 15",
            "9 execute b3 bid 99.9 6",
        ),
        BID,
        instruments=declare_trading_controls(registry_of(A, B), halted),
    )

    assert ran.executions == ["9 99.9 6 m"]
    [held] = ran.result.state.execution.reopened.values()
    assert held.at == (5.5 if empties else 6.0)


def test_what_trades_at_a_reopening_is_the_auctions_and_not_a_waiting_orders() -> None:
    """At the front when b2 trades behind it, but the order's trade there is the auction's."""

    halted = TradingControls(halts=(TradingHalt(3.5, 4.5, asset_id=A.asset_id, auction=True),))
    records = feed(
        *BEGINS[:2],
        "3 add b2 bid 99.8 20",
        "4 cancel b1 bid 99.9 30",
        "5 execute b2 bid 99.8 5",
        "6 execute b2 bid 99.8 5",
    )
    controls = declare_trading_controls(registry_of(A, B), halted)
    placed = {2.0: [buy(100, limit("99.9"))]}
    assert run(records, placed, instruments=controls).executions == ["6 99.9 5 m"]
    # An order that got there after the halt ended trades beside the auction.
    asks = RunSchedule.of(timers=[TimerEvent("ASK", 4.7, "ask", "INTERVAL")])
    late = {4.7: [buy(100, limit("99.9"))]}
    assert run(records, late, instruments=controls, schedule=asks).executions == [
        "5 99.9 5 m",
        "6 99.9 5 m",
    ]
    # With both there, what trades at 5 is the later one's: the first is in the auction.
    both = run(
        records, {**placed, 4.7: [buy(3, limit("99.9"))]}, instruments=controls, schedule=asks
    )
    assert both.executions == ["5 99.9 3 m", "6 99.9 5 m"]


# --------------------------------------------------------------------------- #
# Several of the run's own
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["orders", "plans' children"])
def test_what_trades_goes_to_the_best_price_and_then_to_the_first_there(
    execution: ExecutionPlan | None,
) -> None:
    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add low bid 99.5 100",
            "3 add far ask 100.5 1",
            "4 add far2 ask 100.6 1",
            "5 execute low bid 99.5 12",
            "6 execute low bid 99.5 25",
        ),
        {
            2.0: [buy(10, limit("99.6"))],
            3.0: [buy(10, limit("99.7"))],
            4.0: [buy(10, limit("99.6"))],
        },
        execution=execution,
    )

    # Of the 12, the bid at 99.7 has its 10, the first at 99.6 the other 2, the second none.
    assert ran.executions == ["5 99.6 2 m", "5 99.7 10 m", "6 99.6 8 m", "6 99.6 10 m"]


def test_at_one_price_the_first_there_is_not_the_first_placed() -> None:
    """The first bid is two seconds and a half on its way, and the second half of one."""

    class ByInstant:
        def calculate(self, order_id: str, current_timestamp: float) -> float:
            return {2.0: 2.5, 3.0: 0.5}[current_timestamp]

    records = feed(
        "1 add s1 ask 100.1 50",
        "2 add low bid 99.5 100",
        "3 add far ask 100.5 1",
        "4.7 add far2 ask 100.6 1",
        "5 execute low bid 99.5 12",
    )
    plan = {2.0: [buy(10, limit("99.6"))], 3.0: [buy(11, limit("99.6"))]}
    ran = run(
        records,
        plan,
        simulator=ExecutionSimulator(latency_model=ByInstant()),
        latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
    )
    assert ran.executions == ["5 99.6 1 m", "5 99.6 11 m"]

    # So with two parents' children: the first's second came after the second's first.
    records = feed(
        "1 add s1 ask 100.1 50",
        "2 add low bid 99.5 100",
        "3 add far ask 100.5 1",
        "4 add far2 ask 100.6 1",
        "4.5 execute low bid 99.5 12",
    )
    plan = {2.0: [buy(20, limit("99.6"))], 3.0: [buy(22, limit("99.6"))]}
    assert run(records, plan, execution=HALVES).executions == ["4.5 99.6 1 m", "4.5 99.6 11 m"]


def test_an_order_offered_less_than_was_taken_gives_nothing_back() -> None:
    """Of four at one price, the third was met by less than the first two had of the event."""

    offered = {"a": 8, "b": 13, "c": 8, "d": 13}
    turns = {
        key: QueueTurn(at("0"), D(size), QueueReach.DISPLAYED) for key, size in offered.items()
    }
    _share_out(
        turns,
        [
            _Reached(key, Side.BUY, D("99.9"), float(n), D(8 if key == "a" else 100))
            for n, key in enumerate(offered)
        ],
    )

    assert [turn.eligible for turn in turns.values()] == [D(8), D(5), D(0), D(0)]


def test_the_two_sides_of_the_run_do_not_share() -> None:
    """Six trade below the run's bid, and 24 are bid to its offer: each side has its own."""

    ran = run(
        feed("1 add s1 ask 100.1 50", "2 add b1 bid 99.9 30", "3 execute b1 bid 99.9 6"),
        {2.0: [buy(10, limit("99.95")), sell(20, limit("99.9"))]},
        **NEXT,
    )

    assert sorted(ran.executions) == ["3 99.9 20 m", "3 99.95 6 m"]


def test_an_order_that_expires_at_an_event_takes_no_share_of_it() -> None:
    ends = OrderTerms(
        OrderType.LIMIT, limit_price=D("99.7"), time_in_force=TimeInForce.GTD, expire_at=4.0
    )
    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add low bid 99.5 100",
            "3 add far ask 100.5 1",
            "4 execute low bid 99.5 7",
        ),
        {2.0: [buy(10, ends)], 3.0: [buy(10, limit("99.6"))]},
    )

    assert ran.executions == ["4 99.6 7 m"]


def test_an_order_past_its_expiry_meets_nothing_and_ends_at_the_next_price() -> None:
    ends = OrderTerms.limit(D("99.9"), time_in_force=TimeInForce.GTD, expire_at=4.0)
    recorded = feed(
        "1 add s1 ask 100.1 50",
        "2 add b1 bid 99.9 10",
        "3 execute b1 bid 99.9 10",
        "4 add s2 ask 99.9 7",  # it comes to the bid's limit as the bid ends, to one side alone
        "5 add low bid 99.0 1",
    )
    until, after = (run(recorded[:n], {2.0: [buy(20, ends)]}) for n in (4, 5))

    assert (until.executions, after.executions) == ([], [])
    assert [order.status for order in until.orders] == [OrderStatus.ACCEPTED]
    assert [(order.status, order.updated_at) for order in after.orders] == [
        (OrderStatus.EXPIRED, 5.0)
    ]


@pytest.mark.parametrize(
    ("quantity", "place"), [(40, at("30", "b2")), (150, at("50"))], ids=["smaller", "larger"]
)
def test_an_order_made_smaller_keeps_its_place_and_one_made_larger_does_not(
    quantity: int, place: QueuePosition
) -> None:
    changed = Intent(
        SID, A.asset_id, D(quantity), terms=limit("99.9"), kind=IntentKind.AMEND, timestamp=3.0
    )
    ran = run(feed(*BEGINS), {2.0: [buy(100, limit("99.9"))], 3.0: [changed]})

    assert places(ran) == [place]


# --------------------------------------------------------------------------- #
# A plan's children, as its parents come and go
# --------------------------------------------------------------------------- #

#: Two children of half the parent, each with two seconds to fill.
HALVES = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D("1")))


def test_a_child_whose_slice_is_over_leaves_its_place_and_the_next_one_joins() -> None:
    ran = run(
        feed(
            *BEGINS,
            "3.5 add low bid 99.8 1",  # so that what follows leaves the book two sides
            "4 execute b1 bid 99.9 30",
            "5 execute b2 bid 99.9 20",
            "5.5 add b3 bid 99.9 9",
            "6 execute b3 bid 99.9 4",
            "7 execute b3 bid 99.9 5",  # the window is over: nothing is worked in it
        ),
        BID,
        execution=HALVES,
    )

    assert ran.executions == ["6 99.9 4 m"]
    assert places(ran) == []


def test_a_child_that_expires_at_an_event_takes_no_share_of_it() -> None:
    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add low bid 99.5 100",
            "3 add far ask 100.5 1",
            "4 execute low bid 99.5 7",
        ),
        {2.0: [buy(20, limit("99.7"))], 3.0: [buy(20, limit("99.6"))]},
        execution=HALVES,
    )

    assert ran.executions == ["4 99.6 7 m"]


def test_a_child_held_to_the_next_instant_is_behind_all_that_came_in_its_own() -> None:
    ran = run(
        feed(*BEGINS, "3 add b3 bid 99.9 4", "4 add b4 bid 99.9 5"), BID, execution=WHOLE, **NEXT
    )

    assert places(ran) == [at("54", "b4")]


def test_the_child_of_a_parent_the_run_ended_is_met_by_nothing() -> None:
    """Its instrument splits, and the next event leaves no bid: nothing yet ended the child."""

    ran = run(
        feed("1 add s1 ask 100.1 50", "2 add low bid 99.5 9", "4 execute low bid 99.5 9"),
        {2.0: [buy(20, limit("99.7"))]},
        execution=WHOLE,
        schedule=RunSchedule.of(splits=[ScheduledSplit(Split(A.asset_id, D(2)), 3.0)]),
    )

    assert ran.executions == []


def test_the_child_of_a_parent_the_run_ended_is_in_no_queue_and_takes_no_share() -> None:
    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add low bid 99.5 100",
            "4 add far ask 100.5 1",
            "5 execute low bid 99.5 7",
        ),
        {2.0: [buy(20, limit("99.7"))], 4.0: [buy(20, limit("99.6"))]},
        execution=WHOLE,
        schedule=RunSchedule.of(splits=[ScheduledSplit(Split(A.asset_id, D(2)), 3.0)]),
    )

    assert ran.executions == ["5 99.6 7 m"]
    assert places(ran) == [at("0", price="99.6")]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["orders", "plans' children"])
def test_each_instruments_feed_moves_its_own_orders(execution: ExecutionPlan | None) -> None:
    other = feed(
        "1.5 add x1 ask 100.1 50",
        "2.5 add y1 bid 99.9 7",
        "4.5 execute y1 bid 99.9 3",
        "6.5 cancel y1 bid 99.9 4",
        "6.7 add x2 ask 99.9 2",
        asset_id=B.asset_id,
    )
    records = sorted([*feed(*BEGINS, *AFTER), *other], key=lambda each: each.timestamp)
    plan = {2.5: [buy(100, limit("99.9"), B.asset_id)], **BID}
    ran = run(records, plan, execution=execution)

    assert ran.executions == ["6.7 99.9 2 m", *FILLED]
    assert (ran.held(B.asset_id), ran.held()) == (D(2), D(47))


# --------------------------------------------------------------------------- #
# What fills it, and how much
# --------------------------------------------------------------------------- #


def test_a_fill_policy_reads_what_met_the_order() -> None:
    half = run(feed(*BEGINS, *AFTER), BID, LiquidityCappedFill(D("0.5")))
    assert half.executions == ["8 99.9 3 m", "9 99.9 17 m", "10 99.9 3.5 m"]
    whole = run(feed(*BEGINS, *AFTER), BID, LiquidityCappedFill(D("0.5")), whole_units=True)
    assert whole.executions == ["8 99.9 3 m", "9 99.9 17 m", "10 99.9 3 m"]


def test_an_order_that_took_from_the_book_rests_behind_it_and_is_sold_nothing_twice() -> None:
    ran = run(
        feed(
            "1 add b1 bid 99.9 30",
            "2 add s1 ask 100.1 50",
            "3 add s2 ask 100.2 60",
            "4 cancel b1 bid 99.9 10",  # what it took still stands in the feed's book
            "5 add s3 ask 100.2 5",
            "6 execute b1 bid 99.9 12",  # it would have come to the run's bid first
            "7 add s4 ask 100.1 3",
        ),
        {3.0: [buy(200, limit("100.2"))]},
        BookWalkFill(),
    )

    assert ran.executions == [
        "3 100.1 50",
        "3 100.2 60",
        "5 100.2 5 m",
        "6 100.2 12 m",
        "7 100.2 3 m",
    ]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["orders", "plans' children"])
def test_what_an_order_took_of_a_book_with_one_side_is_not_sold_again(
    execution: ExecutionPlan | None,
) -> None:
    ran = run(
        feed(
            "1 add s1 ask 100.1 50",
            "2 add b1 bid 99.9 10",
            "3 execute b1 bid 99.9 10",
            "4 add s2 ask 99.9 7",  # the resting bid takes it, with no bid to make a spread
            "5 add low bid 99.0 1",
        ),
        {2.0: [buy(20, limit("99.9"))], 5.0: [buy(10)]},
        BookWalkFill(),
        execution=execution,
    )

    assert ran.executions == ["4 99.9 7 m", "5 100.1 10"]


def test_a_chance_of_a_fill_goes_with_the_exact_place() -> None:
    certain, none = (FillProbability(QUEUE, D(p), 7) for p in ("1", "0"))
    assert run(feed(*BEGINS, *AFTER), BID, queue=certain).executions == FILLED
    # Only the market trading through its limit fills it then: b2 trades at 99.7.
    records = feed(*BEGINS, *AFTER, "11 add b4 bid 99.7 9", "12 execute b4 bid 99.7 9")
    assert run(records, BID, queue=none).executions == ["12 99.9 9 m"]


# --------------------------------------------------------------------------- #
# Without recorded orders
# --------------------------------------------------------------------------- #


def sold(at: float) -> Tick:
    return Tick(A.asset_id, at, D("99.9"), D(33), "T", "XNAS", "USD", TradeAggressor.SELLER)


def test_an_order_with_no_recorded_queue_is_refused_unless_a_model_is_named_for_it() -> None:
    quotes = [quote(1.0, "99.9", 30, "100.1", 5), sold(2.0)]
    plan = {1.0: [buy(100, limit("99.9"))]}
    with pytest.raises(ExecutionValidationError, match="its place in the queue is not known"):
        run(quotes, plan)
    named = run(quotes, plan, queue=MarketByOrderQueue(PriceTimeQueue()))
    assert named.executions == run(quotes, plan, queue=PriceTimeQueue()).executions
    assert named.executions == ["2 99.9 3 m"]
    # An order that takes the market is in no queue, and needs no model.
    assert run(quotes, {1.0: [buy(5)]}).executions == ["1 100 5"]


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_a_feed_of_sizes_is_the_other_models(execution: ExecutionPlan | None) -> None:
    """Levels displayed with no order behind them (L2), as that model reads them alone."""

    bids = (("99.9", 50), ("99.8", 70))
    shown = [
        book(1.0, bids=bids),
        book(2.0, bids=(("99.9", 20), ("99.8", 70))),
        replace(sold(3.0), quantity=D(25)),
        book(4.0, bids=(("99.7", 5),), asks=(("99.8", 9),)),
    ]
    plan = {1.0: [buy(100, limit("99.9"))]}
    named = run(shown, plan, queue=MarketByOrderQueue(PriceTimeQueue()), execution=execution)
    alone = run(shown, plan, queue=PriceTimeQueue(), execution=execution)

    assert named.executions == alone.executions == ["3 99.9 5 m", "4 99.9 95 m"]
    with pytest.raises(ExecutionValidationError, match="its place in the queue is not known"):
        run(shown, plan, execution=execution)


@pytest.mark.parametrize("settings", [{}, NEXT], ids=["same event", "next event"])
def test_an_order_from_before_the_feed_began_keeps_the_other_models_place(
    settings: dict[str, Any],
) -> None:
    """The feed cannot say which of its first orders were there before it."""

    quoted = quote(0.5, "99.9", 30, "100.1", 50)
    recorded = feed(
        *BEGINS, "3.5 add deep bid 99.8 12", "4 add b3 bid 99.9 40", "5 execute b3 bid 99.9 9"
    )
    records = [quoted, *recorded, sold(5.5)]
    model = MarketByOrderQueue(PriceTimeQueue())
    plan = {
        0.5: [buy(100, limit("99.9")), buy(10, limit("99.8"))],
        3.0: [buy(50, limit("99.9"))],
    }
    ran = run(records, plan, queue=model, **settings)

    # Behind the 30 first shown at its price, the first bid takes 3 of the 33 sold, by a
    # print; the third is placed exactly, and is moved by the feed's own orders alone.
    assert ran.executions == ["5.5 99.9 3 m"]
    # The second, below the best price, is behind what the book shows there once it does.
    assert places(ran) == [
        QueuePosition(D("99.9"), D(0)),
        QueuePosition(D("99.8"), D(12)),
        at("50", "b3"),
    ]


def test_an_event_of_the_feed_is_refused_without_the_record_that_made_it() -> None:
    records = MarketDataset.of("RECORDED", feed(*BEGINS)).records
    change = records[2].payload
    assert isinstance(change, DepthOrderEvent)

    def third_event(model: QueueModel | None = QUEUE, *told: str) -> ExecutionPipelineResult:
        """The run at the event it places its bid at, given of the record what ``told`` names."""

        with id_scope(7):
            state = initialize(configured(ImmediateFill()), strategies(Script(BID))).pipeline
            queue = None if model is None else QueueBook(model)
            for record in records[:2]:
                step = ExecutionPipeline.process_record(state, record, context_factory, queue=queue)
                state, queue = step.state, step.queue
            if told == ("record",):
                return ExecutionPipeline.process_record(
                    state, records[2], context_factory, queue=queue
                )
            market = ExecutionPipeline.publish_record(state.market, records[2])
            return ExecutionPipeline.process_market_event(
                evolve(state, market=market),
                market.events[-1],
                context_factory,
                queue=queue,
                before=state.market if "before" in told else None,
                change=change if "change" in told else None,
            )

    for told in ((), ("change",), ("before",)):
        with pytest.raises(RuntimeValidationError, match="without the record that changed them"):
            third_event(QUEUE, *told)
    whole, both = third_event(QUEUE, "record"), third_event(QUEUE, "before", "change")
    assert whole.queue is not None and [*whole.queue.positions.values()] == [at("50")]
    assert (both.queue, both.state.oms) == (whole.queue, whole.state.oms)
    # A model that reads no orders needs neither, nor does a run without one.
    for model in (PriceTimeQueue(), None):
        assert len(third_event(model).state.oms.active_orders) == 1


def test_an_order_held_at_a_venue_is_filled_by_no_recorded_order() -> None:
    external = replace(configured(ImmediateFill()).pipeline, routing=ExecutionRouting.EXTERNAL)
    bids = strategies(Script({2.0: [buy(20, limit("99.9"))]}))
    state = ExecutionPipeline.initialize(external, bids, 0.0)
    queue: QueueBook | None = QueueBook(QUEUE)
    for record in MarketDataset.of(
        "venue",
        feed(
            "1 add s1 ask 100.1 50",
            "2 add b1 bid 99.9 10",
            "3 execute b1 bid 99.9 10",
            "4 add s2 ask 99.9 7",
        ),
    ).records:
        step = ExecutionPipeline.process_record(state, record, context_factory, queue=queue)
        state, queue = step.state, step.queue

    assert len(state.oms.active_orders) == 1  # the venue says what became of it
    assert (len(state.execution.history), len(state.fills)) == (0, 0)


# --------------------------------------------------------------------------- #
# Replayed, paused, saved and resumed
# --------------------------------------------------------------------------- #

HALTED = declare_trading_controls(
    registry_of(A, B), TradingControls(halts=(TradingHalt(3.5, 6.5, asset_id=A.asset_id),))
)
RECORDS = feed(
    *RESTS,
    "9 add b4 bid 99.9 3",
    "10 add low2 bid 99.0 4",
    "11 execute low2 bid 99.0 4",
    "12 cancel b4 bid 99.9 3",
    "13 add s3 ask 99.8 200",
    "14 add low3 bid 99.0 4",
)


def replay(
    pause: int | None = None, execution: ExecutionPlan | None = None
) -> ReplayResult | PausedReplay:
    return ReplayBacktest.run(
        configured(ImmediateFill(), instruments=HALTED),
        MarketDataset.of("WALK", RECORDS),
        strategies(Script(BID)),
        context_factory,
        execution=execution,
        queue=QUEUE,
        pause_when=lambda progress: pause is not None and progress.records_replayed == pause,
    )


def resumed(payload: Mapping[str, Any], execution: ExecutionPlan | None = None) -> PausedReplay:
    config = configured(ImmediateFill(), instruments=HALTED)
    pipeline = config.pipeline
    held = RuntimeObjects(
        pipeline.sizing_model, pipeline.simulator, {SID: Script(BID)}, pipeline.instruments
    )
    return restore_replay(
        replay_from_primitives(payload),
        RunObjects(held, config.fill_policy),
        MarketDataset.of("WALK", RECORDS),
        execution=execution,
        queue=QUEUE,
    )


def saved(paused: ReplayResult | PausedReplay) -> dict[str, Any]:
    assert isinstance(paused, PausedReplay)
    return dict(deserialize(serialize(capture_replay(paused))))


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["an order", "a plan's child"])
def test_a_replay_paused_anywhere_resumes_to_the_same_places_and_result(
    execution: ExecutionPlan | None,
) -> None:
    whole = replay(execution=execution)
    assert isinstance(whole, ReplayResult)
    backtest = run(RECORDS, BID, execution=execution, instruments=HALTED)
    executions = ["7 99.9 8 m", "8 99.9 1 m", "11 99.9 4 m", "13 99.9 87 m"]
    assert Ran(whole.backtest, Script({})).executions == backtest.executions == executions
    versions, unmet = [], 0
    for pause in range(1, len(RECORDS)):
        paused = replay(pause, execution)
        assert isinstance(paused, PausedReplay) and paused.queue is not None
        payload = saved(paused)
        versions.append(payload["queue"]["schema_version"])
        unmet += sum(place.unmet for place in paused.queue.positions.values())
        restored = resumed(payload, execution)
        assert restored.queue == paused.queue
        result = ReplayBacktest.resume(restored, context_factory)
        assert isinstance(result, ReplayResult)
        assert digest_run(result.backtest).result_id == digest_run(whole.backtest).result_id
        assert places(result.backtest) == places(whole.backtest)
    # Version 2 while the bid rests, and only then; it had an offer still to meet once.
    assert versions == [1, 1, *[2] * 11, 1]
    assert unmet == 1


def test_a_place_among_recorded_orders_is_written_with_those_behind_it() -> None:
    queue = (
        QueueBook(QUEUE)
        .placed("one", at("15", "z", "b3"))
        .placed("two", QueuePosition(D("101"), None))
        .placed("three", at("0", price="98", unmet=True))
        .placed("four", QueuePosition(D("97"), D("5"), None, True))  # a caller's own model's
    )
    payload = deserialize(serialize(capture_queue(queue)))

    assert payload == {
        "schema_version": 2,
        "model_type": "MarketByOrderQueue",
        "model": "MarketByOrderQueue(otherwise=None)",
        "positions": [
            ["one", "99.9", "15", ["b3", "z"], False],
            ["two", "101", None],
            ["three", "98", "0", [], True],
            ["four", "97", "5", None, True],
        ],
    }
    assert queue_from_primitives(payload, QUEUE) == queue
    assert capture_queue(queue.keeping(["four"]))["schema_version"] == 2
    # Without a place kept so, a book is written as every one was before.
    plain = capture_queue(queue.keeping(["two"]))
    assert (plain["schema_version"], plain["positions"]) == (1, [["two", "101", None]])
    assert queue_from_primitives(plain, QUEUE) == queue.keeping(["two"])


@pytest.mark.parametrize(
    ("version", "place", "error", "said"),
    [
        (1, ["o", "99.9", "15", ["b3"], False], QueueModelError, "schema 1 whose places .* at 2"),
        (2, ["o", "99.9", "15"], QueueModelError, "schema 2 whose places are written at 1"),
        (3, ["o", "99.9", "15"], QueueModelError, "schema 3; this build reads 1 and 2"),
        (2, ["o", "99.9", "15", ["b3"]], StateDecodeError, "has 3 or 5 values, got 4"),
        (2, ["o", "99.9", "15", ["b3", "b3"], False], StateDecodeError, "names an order twice"),
        (2, ["o", "99.9", "15", "b3", False], StateDecodeError, "behind is not an array"),
        (2, ["o", "99.9", "15", [3], False], StateDecodeError, "behind is not a string"),
        (2, ["o", "99.9", "15", ["b3"], 0], StateDecodeError, "unmet is not a boolean"),
        (2, ["o", "99.9", "15", None, False], StateDecodeError, "and this is not"),
        (2, ["o", "99.9", "-1", ["b3"], False], StateDecodeError, "ahead is a quantity"),
        (2, ["o", "99.9", "NaN", ["b3"], False], StateDecodeError, "ahead is not a finite"),
        (2, ["o", None, "15", ["b3"], False], StateDecodeError, "limit_price is not a decimal"),
        (2, [7, "99.9", "15", ["b3"], False], StateDecodeError, "order_id is not a string"),
        (2, "o", StateDecodeError, "is not an array"),
    ],
)
def test_a_damaged_place_is_refused(
    version: int, place: object, error: type[Exception], said: str
) -> None:
    payload = {**capture_queue(QueueBook(QUEUE)), "schema_version": version, "positions": [place]}
    with pytest.raises(error, match=said):
        queue_from_primitives(payload, QUEUE)


def test_a_replay_whose_places_are_damaged_is_refused_and_says_why() -> None:
    payload = saved(replay(4))
    damaged = copy.deepcopy(payload)
    damaged["queue"]["positions"][0][2] = "many"
    with pytest.raises(StateDecodeError, match="ahead is not a decimal: 'many'"):
        resumed(damaged)
    mislabelled = {**payload, "queue": {**payload["queue"], "schema_version": 1}}
    with pytest.raises(StateDecodeError, match="cannot be continued: A queue book of schema 1"):
        resumed(mislabelled)
