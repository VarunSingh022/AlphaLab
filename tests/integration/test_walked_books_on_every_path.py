"""The displayed book on every path an order takes, and through a saved run (ADR-0086, W25).

What a market or a limit order does with the book it meets is
``tests/integration/test_orders_walk_the_displayed_book.py``'s, whose book and
helpers these use::

    bids  99.9 x 50   99.8 x 70   99.5 x 300
    asks 100.1 x 40  100.2 x 60  100.4 x 200

Here the order is an execution plan's child, a leg of a package, one queued by a
model, routed among venues, placed by a timer, crossed in an auction, or in a
contract priced below zero; and the run is paused, saved and resumed.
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
    AlgorithmicResult,
    ExecutionPlan,
    ExecutionPlanError,
    MarketDataset,
    PausedReplay,
    QueuedResult,
    ReplayBacktest,
    ReplayResult,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType, OrderType, Side
from alphalab.data.feed import TradeAggressor
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.commission import CommissionModel, PercentageCommission, PerShareCommission
from alphalab.execution.costs import FixedHalfSpread
from alphalab.execution.policy import (
    BookWalkFill,
    FillPolicy,
    FillTiming,
    ImmediateFill,
    StrictLiquidityCappedFill,
)
from alphalab.execution.queue import (
    PriceTimeQueue,
    QueueObservation,
    QueuePosition,
    QueueTurn,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.venue_models import CheapestVenue, VenueExecution
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.economics import InstrumentEconomics, SettlementModel
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_trading_controls
from alphalab.lifecycle import digest_run
from alphalab.market.tick import Tick
from alphalab.oms.status import OrderStatus
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionRouting
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.runtime.snapshot import capture as capture_pipeline
from alphalab.runtime.snapshot import from_primitives as pipeline_from_primitives
from alphalab.strategy.events import Intent, IntentKind, Leg, TimerEvent
from tests.integration.harness import context_factory, registry_of
from tests.integration.test_orders_walk_the_displayed_book import (
    ASKS,
    SID,
    A,
    B,
    Script,
    bar,
    book,
    buy,
    configured,
    costed,
    limit,
    run,
    sell,
    strategies,
    trade,
)

D = Decimal
#: One child of the whole parent, worked for ten minutes; and two of half of it, over four seconds.
WHOLE = ExecutionPlan(AlgorithmAssignment(TWAP(1, Urgency.neutral()), 600.0, D("1")))
HALVES = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D("1")))
#: A trade that ends the book, and the next one displayed.
MOVED = (book(1.0), trade(2.0, "100.6", 5))
LATER = book(3.0, asks=(("100.3", 20), ("100.5", 50)))


# --------------------------------------------------------------------------- #
# An execution plan's children
# --------------------------------------------------------------------------- #


def child_fills(result: Any) -> list[tuple[str, str, str]]:
    assert isinstance(result, AlgorithmicResult)
    return [
        (f.child_id.rpartition("/")[2], f"{f.price.normalize():f}", f"{f.quantity.normalize():f}")
        for f in result.algorithms.fills
    ]


def test_a_market_child_takes_each_displayed_price() -> None:
    ran = run([book(1.0)], {1.0: [buy(150)]}, execution=WHOLE)

    assert ran.executions == ["1 100.1 40", "1 100.2 60", "1 100.4 50"]
    assert child_fills(ran.result) == [
        ("1", "100.1", "40"),
        ("1", "100.2", "60"),
        ("1", "100.4", "50"),
    ]
    [parent] = ran.orders
    assert (parent.status, parent.average_fill_price) == (OrderStatus.FILLED, D("100.24"))
    [ended] = ran.result.algorithms.finished.values()  # type: ignore[attr-defined]
    [child] = ended.algorithm.children.values()
    assert (child.filled, child.outcome) == (D(150), OrderStatus.FILLED)


def test_a_child_finds_what_the_one_before_it_left() -> None:
    records = [book(1.0), trade(2.0, "100.6", 5), book(3.0), book(4.0), book(6.0)]
    ran = run(records, {1.0: [buy(150)]}, execution=HALVES)

    assert ran.executions == ["1 100.1 40", "1 100.2 35", "3 100.2 25", "3 100.4 50"]


def test_a_market_child_waits_while_no_book_stands() -> None:
    ran = run([*MOVED, LATER], {2.0: [buy(30)]}, execution=WHOLE)

    assert ran.executions == ["3 100.3 20", "3 100.5 10"]


@pytest.mark.parametrize(
    ("price", "executions"),
    [("100.6", ["3 100.3 20", "3 100.5 20"]), ("100.4", ["3 100.4 20 m"])],
)
def test_a_limit_child_takes_or_rests_as_it_was_priced(price: str, executions: list[str]) -> None:
    """The mark is 100.6 when it is released, and no displayed book stands."""

    ran = run([*MOVED, LATER], {2.0: [buy(40, limit(price))]}, execution=WHOLE)

    assert ran.executions == executions


def test_a_limit_child_held_to_the_next_event_takes_or_rests_as_it_was_priced() -> None:
    fallen = book(2.0, bids=(("99.4", 5),), asks=(("99.6", 10), ("99.7", 90)))

    def at(price: str) -> list[str]:
        return run(
            [book(1.0), fallen],
            {1.0: [buy(30, limit(price))]},
            execution=WHOLE,
            fill_timing=FillTiming.NEXT_EVENT,
        ).executions

    assert at("100.1") == ["2 99.6 10", "2 99.7 20"]
    assert at("99.8") == ["2 99.8 30 m"]


def test_what_a_resting_child_was_filled_by_is_not_there_for_the_next() -> None:
    crossed = book(2.0, bids=(("99.6", 5),), asks=(("99.8", 8), ("99.9", 9), ("100.2", 50)))
    plan = {1.0: [buy(17, limit("99.9"))], 2.0: [buy(10)]}
    ran = run([book(1.0), crossed], plan, execution=WHOLE)

    assert ran.executions == ["2 99.9 17 m", "2 100.2 10"]


def test_a_child_whose_order_expires_while_it_waits_is_no_longer_waiting() -> None:
    dated = OrderTerms(
        OrderType.LIMIT, limit_price=D("100.6"), time_in_force=TimeInForce.GTD, expire_at=2.5
    )
    plan = {2.0: [buy(40, dated)]}
    waiting = run(MOVED, plan, execution=WHOLE)
    expired = run([*MOVED, trade(2.7, "100.6", 5)], plan, execution=WHOLE)

    assert len(waiting.result.algorithms.arriving) == 1  # type: ignore[attr-defined]
    assert expired.orders[0].status is OrderStatus.EXPIRED
    assert expired.result.algorithms.arriving == frozenset()  # type: ignore[attr-defined]


def test_a_child_in_an_instrument_that_never_displayed_a_book_is_filled_as_named() -> None:
    capped = BookWalkFill(otherwise=StrictLiquidityCappedFill(D("0.01")))
    ran = run([bar(60.0, "100 101 99 100")], {60.0: [buy(30)]}, capped, execution=WHOLE)

    assert ran.executions == ["60 100 10"]


# --------------------------------------------------------------------------- #
# A queue model
# --------------------------------------------------------------------------- #


def queued(result: Any) -> list[tuple[str, str | None]]:
    assert isinstance(result, QueuedResult)
    return [
        (f"{p.limit_price}", None if p.ahead is None else f"{p.ahead.normalize():f}")
        for p in result.queue.positions.values()
    ]


def test_a_resting_order_gets_no_more_than_its_queue_and_the_display_both_allow() -> None:
    sold = Tick(A.asset_id, 2.0, D("99.9"), D(60), "T", "XNAS", "USD", TradeAggressor.SELLER)
    crossed = book(3.0, bids=(("99.6", 5),), asks=(("99.8", 5), ("99.9", 9)))
    ran = run([book(1.0), sold, crossed], {1.0: [buy(30, limit("99.9"))]}, queue=PriceTimeQueue())

    # 60 sold, 50 of it to those ahead; then at the front, for the 14 displayed.
    assert ran.executions == ["2 99.9 10 m", "3 99.9 14 m"]


class FiveAtATime:
    """A queue that lets five of an order through at each event."""

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        return QueuePosition(limit_price, D(0))

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        return QueueTurn(position, D(5))


def test_what_a_queue_held_back_of_a_resting_order_is_left_for_the_next() -> None:
    crossed = book(2.0, bids=(("99.6", 5),), asks=(("99.8", 8), ("99.9", 9)))
    plan = {1.0: [buy(30, limit("99.9"))], 2.0: [buy(20)]}
    ran = run([book(1.0), crossed], plan, queue=FiveAtATime())

    assert ran.executions == ["2 99.9 5 m", "2 99.8 3", "2 99.9 9"]


def test_an_order_that_took_joins_the_queue_with_what_it_left() -> None:
    more = book(2.0, bids=(("100.1", 25),), asks=(("100.2", 60),))
    ran = run([book(1.0), more], {1.0: [buy(100, limit("100.1"))]}, queue=PriceTimeQueue())

    assert ran.executions == ["1 100.1 40"]
    assert queued(ran.result) == [("100.1", "0")]  # better than every bid when it joined


def test_an_order_waiting_for_a_book_is_in_no_queue_until_it_meets_one() -> None:
    plan = {2.0: [buy(90, limit("100.6"))]}
    waiting = run(MOVED, plan, queue=PriceTimeQueue())
    longer = run([*MOVED, trade(2.5, "100.6", 5)], plan, queue=PriceTimeQueue())
    arrived = run([*MOVED, LATER], plan, queue=PriceTimeQueue())

    assert queued(waiting.result) == queued(longer.result) == []
    assert arrived.executions == ["3 100.3 20", "3 100.5 50"]
    assert queued(arrived.result) == [("100.6", "0")]


def test_a_child_waiting_for_a_book_is_in_no_queue_until_it_meets_one() -> None:
    plan = {2.0: [buy(90, limit("100.6"))]}
    waiting = run(MOVED, plan, queue=PriceTimeQueue(), execution=WHOLE)
    arrived = run([*MOVED, LATER], plan, queue=PriceTimeQueue(), execution=WHOLE)

    assert waiting.result.queue.positions == {}  # type: ignore[attr-defined]
    assert arrived.executions == ["3 100.3 20", "3 100.5 50"]
    [place] = arrived.result.queue.positions.values()  # type: ignore[attr-defined]
    assert (place.limit_price, place.ahead) == (D("100.6"), D(0))


# --------------------------------------------------------------------------- #
# A package
# --------------------------------------------------------------------------- #

#: Ten of one A bought for one B sold.
PAIR = Intent(
    SID,
    "PAIR",
    D(10),
    kind=IntentKind.PACKAGE,
    legs=(Leg(A.asset_id, D(1)), Leg(B.asset_id, D(-1))),
)


def both(at: float, sold: Sequence[tuple[str, int]] = (("49.9", 3), ("49.8", 20))) -> list[Any]:
    """A's book, offered at 100.1 x 4 and 100.2 x 10, and B's, bid at ``sold``."""

    return [
        book(at, asks=(("100.1", 4), ("100.2", 10))),
        book(at, bids=sold, asks=(("50.1", 9),), asset_id=B.asset_id),
    ]


def test_each_leg_of_a_package_takes_its_own_book() -> None:
    ran = run([*both(1.0), *both(2.0)], {2.0: [PAIR]})

    assert ran.executions == ["2 100.1 4", "2 100.2 6", "2 49.9 3", "2 49.8 7"]


def test_a_leg_its_book_cannot_fill_leaves_the_other_ones_as_it_was() -> None:
    thin = both(2.0, sold=(("49.9", 3), ("49.8", 2)))
    ran = run([*both(1.0), *thin, *both(3.0)], {2.0: [PAIR], 3.0: [buy(5)]})

    assert ran.executions == ["3 100.1 4", "3 100.2 1"]
    assert [o.status for o in ran.orders[:2]] == [OrderStatus.CANCELLED] * 2


def test_a_package_waits_until_every_legs_book_stands() -> None:
    unsettled = [trade(2.0, "100.6", 5), both(2.0)[1]]
    ran = run([*both(1.0), *unsettled, *both(3.0)], {2.0: [PAIR]})

    assert ran.executions == ["3 100.1 4", "3 100.2 6", "3 49.9 3", "3 49.8 7"]


def test_a_package_at_the_next_open_trades_at_it_and_not_the_book() -> None:
    minute = [
        bar(70.0, "100.05 100.05 100 100"),
        bar(70.0, "50.02 50.05 50 50", asset_id=B.asset_id),
    ]
    ran = run([*both(1.0), *both(2.0), *minute], {2.0: [PAIR]}, fill_timing=FillTiming.NEXT_OPEN)

    assert ran.executions == ["70 100.05 10", "70 50.02 10"]


# --------------------------------------------------------------------------- #
# Venues, timers, auctions
# --------------------------------------------------------------------------- #


def charging(commission: CommissionModel, half_spread: str = "0") -> VenueExecution:
    costs = costed(spread_model=FixedHalfSpread(D(half_spread)), commission_model=commission)
    return VenueExecution(ExecutionSimulator(cost_model=costs))


def venue(half_spread: str, per_share: str) -> VenueExecution:
    return charging(PerShareCommission(D(per_share)), half_spread)


@pytest.mark.parametrize(
    ("policy", "chosen"), [(BookWalkFill(), "BETA"), (StrictLiquidityCappedFill(), "ALPHA")]
)
def test_venues_are_compared_by_what_an_order_pays_there(policy: FillPolicy, chosen: str) -> None:
    """BETA charges less commission and is modelled at a wider spread, which a walk does not pay."""

    venues = {"ALPHA": venue("0.01", "0.02"), "BETA": venue("0.05", "0.01")}
    ran = run([book(1.0)], {1.0: [buy(100)]}, policy, venues=venues, router=CheapestVenue())

    assert {r.venue for r in ran.result.state.execution.history} == {chosen}


@pytest.mark.parametrize(
    ("venues", "chosen"),
    [
        # The wider spread is not one its order will pay, book or none.
        ({"ALPHA": venue("0.01", "0.02"), "BETA": venue("0.05", "0.01")}, "BETA"),
        # Ten basis points are 0.1006 a share at the mark, and were 0.1001 at the last best ask.
        (
            {
                "SHARE": charging(PerShareCommission(D("0.1003"))),
                "VALUE": charging(PercentageCommission(D("0.001"))),
            },
            "SHARE",
        ),
    ],
    ids=["by what they charge", "at the mark"],
)
def test_while_no_book_stands_venues_are_compared_on_the_mark(
    venues: dict[str, VenueExecution], chosen: str
) -> None:
    ran = run([*MOVED, LATER], {2.0: [buy(30)]}, venues=venues, router=CheapestVenue())

    assert ran.executions == ["3 100.3 20", "3 100.5 10"]
    assert {r.venue for r in ran.result.state.execution.history} == {chosen}


def test_an_order_a_timer_places_takes_or_rests_as_it_was_priced() -> None:
    """Placed between events, it meets its instrument's next one."""

    fallen = book(2.0, bids=(("99.4", 5),), asks=(("99.6", 10), ("99.7", 90)))
    ran = run(
        [book(1.0), fallen],
        {1.5: [buy(15), buy(15, limit("100.1")), buy(15, limit("99.8"))]},
        schedule=RunSchedule.of(timers=[TimerEvent("ASK", 1.5, "ask", "INTERVAL")]),
    )

    assert ran.executions == ["2 99.6 10", "2 99.7 5", "2 99.7 15", "2 99.8 15 m"]


def test_an_auction_is_one_price_whatever_the_book_displayed() -> None:
    halted = TradingControls(halts=(TradingHalt(2.5, 4.5, asset_id=A.asset_id, auction=True),))
    ran = run(
        [book(1.0), trade(3.0, "100.0", 5), trade(5.0, "103", 500), book(6.0)],
        {3.0: [buy(10), buy(20, limit("104"))]},
        instruments=declare_trading_controls(registry_of(A, B), halted),
    )

    assert ran.executions == ["5 103 10 m", "5 103 20 m"]


def test_an_order_placed_after_a_halt_takes_the_book_that_reopens_the_market() -> None:
    halted = TradingControls(halts=(TradingHalt(1.5, 2.5, asset_id=A.asset_id, auction=True),))
    ran = run(
        [book(1.0), book(4.0)],
        {3.0: [buy(50, limit("100.4"))]},
        schedule=RunSchedule.of(timers=[TimerEvent("ASK", 3.0, "ask", "INTERVAL")]),
        instruments=declare_trading_controls(registry_of(A, B), halted),
    )

    assert ran.executions == ["4 100.1 40", "4 100.2 10"]


# --------------------------------------------------------------------------- #
# Below zero
# --------------------------------------------------------------------------- #

OIL = InstrumentRecord(
    "CLX",
    AssetType.FUTURE,
    "XNYM",
    "USD",
    economics=InstrumentEconomics(
        D(10), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    ),
)


@pytest.mark.parametrize(
    ("bids", "asks", "order", "executions", "cash"),
    [
        # Marked at 0.4: 10 sold 0.1 below it and 5 sold 0.6 below, ten units each.
        (
            (("0.3", 10), ("-0.2", 20)),
            (("0.5", 5),),
            sell(15, asset_id=OIL.asset_id),
            ["1 0.3 10", "1 -0.2 5"],
            "-40",
        ),
        # Marked at 4.25, between a bid below zero and an ask above it.
        (
            (("-0.5", 10), ("-0.7", 20)),
            (("9.0", 5),),
            sell(15, asset_id=OIL.asset_id),
            ["1 -0.5 10", "1 -0.7 5"],
            "-722.5",
        ),
        # Marked at -0.65: 10 bought 0.25 above it and 5 bought 0.85 above.
        (
            (("-0.9", 5),),
            (("-0.4", 10), ("0.2", 9)),
            buy(15, asset_id=OIL.asset_id),
            ["1 -0.4 10", "1 0.2 5"],
            "-67.5",
        ),
    ],
)
def test_prices_below_zero_are_taken_as_displayed(
    bids: Any, asks: Any, order: Intent, executions: list[str], cash: str
) -> None:
    ran = run([book(1.0, bids, asks, OIL.asset_id)], {1.0: [order]}, instruments=registry_of(OIL))

    assert (ran.executions, ran.cash) == (executions, D(cash))


# --------------------------------------------------------------------------- #
# A run saved and resumed
# --------------------------------------------------------------------------- #

#: Every kind of thing a walked run holds between two events: prices taken, a
#: book that no longer stands, and orders waiting for the next.
RECORDS = (
    book(1.0),
    book(2.0),
    trade(3.0, "100.6", 5),
    book(4.0, asset_id=B.asset_id),
    book(5.0, asks=(("100.3", 20), ("100.5", 50))),
    book(6.0, asks=(("100.3", 20), ("100.5", 90))),
    book(7.0, asks=ASKS),
)
PLAN: Mapping[float, Sequence[Intent]] = {
    1.0: [buy(70), sell(60, limit("99.8"))],
    3.0: [buy(25), buy(60, limit("100.6")), buy(30, limit("100.2"))],
    4.0: [sell(20, asset_id=B.asset_id)],
    6.0: [buy(30)],
}


def replay(
    pause: int | None = None, execution: ExecutionPlan | None = None
) -> ReplayResult | PausedReplay:
    return ReplayBacktest.run(
        configured(),
        MarketDataset.of("WALK", RECORDS),
        strategies(Script(PLAN)),
        context_factory,
        execution=execution,
        queue=PriceTimeQueue(),
        pause_when=lambda progress: pause is not None and progress.records_replayed == pause,
    )


def resumed(payload: Mapping[str, Any], execution: ExecutionPlan | None) -> PausedReplay:
    config = configured()
    pipeline = config.pipeline
    objects = RunObjects(
        RuntimeObjects(
            pipeline.sizing_model, pipeline.simulator, {SID: Script(PLAN)}, pipeline.instruments
        ),
        config.fill_policy,
    )
    return restore_replay(
        replay_from_primitives(payload),
        objects,
        MarketDataset.of("WALK", RECORDS),
        execution=execution,
        queue=PriceTimeQueue(),
    )


@pytest.mark.parametrize("execution", [None, WHOLE], ids=["orders", "a plan"])
def test_a_run_paused_anywhere_resumes_to_the_same_result(execution: ExecutionPlan | None) -> None:
    whole = replay(execution=execution)
    assert isinstance(whole, ReplayResult)
    waited = 0
    for pause in range(1, len(RECORDS)):
        paused = replay(pause, execution)
        assert isinstance(paused, PausedReplay)
        walked = paused.run.pipeline.execution.walked
        assert walked is not None
        waited += any(not each.stands for each in walked.values())
        payload = dict(deserialize(serialize(capture_replay(paused))))
        restored = resumed(payload, execution)
        assert restored.run.pipeline.execution.walked == walked
        assert restored.algorithms == paused.algorithms

        result = ReplayBacktest.resume(restored, context_factory)
        assert isinstance(result, ReplayResult)
        assert digest_run(result.backtest).result_id == digest_run(whole.backtest).result_id
        ended, expected = result.backtest.state, whole.backtest.state
        assert ended.execution.walked == expected.execution.walked
    assert waited == 2  # paused after the trade at 3.0, and after the event that followed


def test_a_plans_book_is_written_at_its_second_version_only_while_a_child_waits() -> None:
    versions = []
    for pause in range(1, len(RECORDS)):
        paused = replay(pause, WHOLE)
        assert isinstance(paused, PausedReplay)
        written = deserialize(serialize(capture_replay(paused)))["algorithms"]
        versions.append(written["schema_version"])
        assert ("arriving" in written) == (written["schema_version"] == 2)
        assert len(written.get("arriving", ())) == (written["schema_version"] == 2)
    assert versions == [1, 1, 2, 2, 1, 1]


def test_only_a_run_that_walks_is_written_at_the_version_that_says_so() -> None:
    walked = run(RECORDS, PLAN).result.state
    plain = run(RECORDS, PLAN, ImmediateFill()).result.state

    written = deserialize(serialize(capture_pipeline(walked)))
    assert written["schema_version"] == 10
    assert set(written["execution"]["walked"]) == {A.asset_id, B.asset_id}
    before = deserialize(serialize(capture_pipeline(plain)))
    assert before["schema_version"] == 8
    assert "walked" not in before["execution"]


def test_a_run_that_walks_and_has_taken_nothing_says_so() -> None:
    state = run([book(1.0)], {}).result.state
    written = deserialize(serialize(capture_pipeline(state)))

    assert (written["schema_version"], written["execution"]["walked"]) == (10, {})
    assert pipeline_from_primitives(written).execution.walked == {}


def test_a_run_whose_orders_a_venue_fills_keeps_no_book() -> None:
    config = replace(configured().pipeline, routing=ExecutionRouting.EXTERNAL)
    state = ExecutionPipeline.initialize(config, strategies(Script({})), 0.5)
    [record] = MarketDataset.of("ONE", [book(1.0)])
    result = ExecutionPipeline.process_record(
        state, record, context_factory, fill_policy=BookWalkFill()
    )

    assert result.state.execution.walked is None


# --------------------------------------------------------------------------- #
# A payload that cannot be what a run wrote
# --------------------------------------------------------------------------- #


def saved(pause: int, execution: ExecutionPlan | None = None) -> dict[str, Any]:
    paused = replay(pause, execution)
    assert isinstance(paused, PausedReplay)
    return dict(deserialize(serialize(capture_replay(paused))))


@pytest.mark.parametrize(
    ("path", "value", "why"),
    [
        (("asks", 0, "quantity"), "0", "not above zero"),
        (("asks", 0, "quantity"), "-5", "not above zero"),
        (("asks", 0, "quantity"), "NaN", "finite"),
        (("asks", 0, "price"), "100.9", "best first"),
        (("asks", 1, "price"), "100.1", "best first"),
        (("asks", 0), "100.1", "not an object"),
        (("asks",), None, "not an array"),
        (("stands",), "yes", "not a boolean"),
        (("stands",), None, "not a boolean"),
    ],
)
def test_what_a_run_took_of_a_book_is_checked_when_it_is_read(
    path: tuple[Any, ...], value: Any, why: str
) -> None:
    payload = copy.deepcopy(
        deserialize(serialize(capture_pipeline(run(RECORDS, PLAN).result.state)))
    )
    kept = payload["execution"]["walked"][A.asset_id]
    kept["asks"] = [{"price": "100.1", "quantity": "4"}, {"price": "100.2", "quantity": "7"}]
    pipeline_from_primitives(payload)  # what the cases below each spoil
    at = kept
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = value

    with pytest.raises(StateDecodeError, match=why):
        pipeline_from_primitives(payload)


@pytest.mark.parametrize("missing", ["bids", "asks", "stands"])
def test_a_field_of_a_walked_book_that_is_missing_is_refused(missing: str) -> None:
    payload = deserialize(serialize(capture_pipeline(run(RECORDS, PLAN).result.state)))
    del payload["execution"]["walked"][A.asset_id][missing]

    with pytest.raises(StateDecodeError, match=missing):
        pipeline_from_primitives(payload)


def test_a_version_that_contradicts_whether_the_run_walked_is_refused() -> None:
    walked = deserialize(serialize(capture_pipeline(run(RECORDS, PLAN).result.state)))
    plain = deserialize(
        serialize(capture_pipeline(run(RECORDS, PLAN, ImmediateFill()).result.state))
    )
    with pytest.raises(StateDecodeError, match="written at version 8"):
        pipeline_from_primitives({**plain, "schema_version": 10})
    with pytest.raises(StateDecodeError, match="written at version 10"):
        pipeline_from_primitives({**walked, "schema_version": 8})


@pytest.mark.parametrize("entry", ["", "yes", "0", "2", "True"])
def test_that_an_order_has_still_to_meet_a_book_is_said_or_not_at_all(entry: str) -> None:
    waiting = run(MOVED, {2.0: [buy(40, limit("100.6"))]}).result.state
    payload = deserialize(serialize(capture_pipeline(waiting)))
    [order] = [o for o in payload["oms"]["orders"] if "book_arrival" in o["metadata"]]
    assert order["metadata"]["book_arrival"] == "1"
    order["metadata"]["book_arrival"] = entry

    with pytest.raises(StateDecodeError, match="book_arrival is neither due nor over"):
        pipeline_from_primitives(payload)


@pytest.mark.parametrize("arriving", [[], ["not-a-child"], None])
def test_the_children_still_to_meet_a_book_are_ones_the_plan_is_working(arriving: Any) -> None:
    payload = saved(3, WHOLE)
    book_payload = dict(payload["algorithms"])
    assert book_payload["schema_version"] == 2
    if arriving is None:
        del book_payload["arriving"]
    else:
        book_payload["arriving"] = arriving

    with pytest.raises((ExecutionPlanError, StateDecodeError)):
        resumed({**payload, "algorithms": book_payload}, WHOLE)
