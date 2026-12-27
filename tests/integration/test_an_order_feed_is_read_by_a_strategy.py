"""A strategy reads each order of an order-by-order feed (ADR-0100, V44-F64).

Such a feed names every order: which was added, changed, cancelled or traded, and how
large. The run replayed it into a book and showed a strategy the book, a total at each
price. So a queue model could tell a cancel from a trade, and the strategy trading beside
it could not. It is now handed the record with the book it left, and may read every order
resting there by its id.

What a strategy made of it is held to a book of orders kept outside the engine.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.market import MarketEngine
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.events import BookUpdated, DepthReceived
from alphalab.market.level import OrderBookLevel
from alphalab.market.state import MarketState
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.snapshot import capture
from alphalab.strategy.context import NoMarket, OrderFeedViewProtocol, StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
SHARE, OTHER = equity("SHRE"), equity("OTHR")
BID, ASK = BookSide.BID, BookSide.ASK
ADD, MODIFY, CANCEL, EXECUTE = (
    DepthAction.ADD, DepthAction.MODIFY, DepthAction.CANCEL, DepthAction.EXECUTE,
)  # fmt: skip


def told(at: float, action: DepthAction, name: str, side: BookSide, price: Any, size: int,
         record: InstrumentRecord = SHARE) -> DepthOrderEvent:  # fmt: skip
    return DepthOrderEvent(
        record.asset_id, at, int(at * 10), action, name, side, D(str(price)), D(size), "X", "USD"
    )


Book = dict[str, tuple[BookSide, Decimal, int]]


def feed(
    seed: int, events: int = 160, most: float = math.inf
) -> tuple[list[DepthOrderEvent], list[Book]]:
    """A feed at random, never of more than ``most`` orders, and what rests after each event."""

    draw = random.Random(seed)
    resting: Book = {}
    made: list[DepthOrderEvent] = []
    after: list[Book] = []
    for n in range(events):
        at = 2.0 + n
        sides = [side for side, *_ in resting.values()]
        few = min(sides.count(BID), sides.count(ASK)) < 4
        if few or (draw.random() < 0.4 and len(resting) < most):
            side = BID if sides.count(BID) <= sides.count(ASK) else ASK
            away = D(draw.randint(1, 4)) / 10
            price = 100 - away if side is BID else 100 + away
            # Named so that the order they come in is not the order of their names.
            name, size = f"{draw.randrange(10**6)}", draw.randint(1, 9) * 10
            while name in resting:
                name = f"{draw.randrange(10**6)}"
            resting[name] = (side, price, size)
            made.append(told(at, ADD, name, side, price, size))
        else:
            name = draw.choice(sorted(resting))
            side, price, size = resting[name]
            action = draw.choice([MODIFY, CANCEL, EXECUTE])
            units = draw.randint(1, 9) * 10 if action is MODIFY else draw.choice([size, size // 2])
            left = units if action is MODIFY else size - units
            made.append(told(at, action, name, side, price, units))
            resting.pop(name)
            if left:
                resting[name] = (side, price, left)
        after.append(dict(resting))
    return made, after


class PulledOrTaken(BaseStrategy):
    """Sells when more is withdrawn from the bid than traded there, and buys the other way.

    ``LAST`` records count. A book of totals shows both as a smaller bid.
    """

    LAST = 12

    def __init__(self) -> None:
        self.flow: list[int] = []
        self.read: list[tuple[str, list[tuple[str, Any]]]] = []

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        record, market = event.record, context.market
        assert isinstance(market, OrderFeedViewProtocol)
        resting = market.feed_orders(SHARE.asset_id)
        assert resting is not None
        self.read.append(
            (
                record.order_id,
                [(name, (o.side, o.price, int(o.size))) for name, o in resting.items()],
            )
        )
        self.flow.append(pressure(record))
        wanted = target(self.flow[-self.LAST :])
        held = context.portfolio.quantity(SHARE.asset_id)
        if wanted == held:
            return ()
        return (Intent(SID, SHARE.asset_id, wanted - held, timestamp=event.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return list(self.flow)

    def restore_state(self, payload: Any, version: int) -> None:
        self.flow = list(payload)


def pressure(record: DepthOrderEvent) -> int:
    """What a record says of the price: down for a bid withdrawn, up for a bid traded with."""

    sign = {CANCEL: -1, EXECUTE: 1}.get(record.action, 0)
    return sign * int(record.size) * (1 if record.side is BID else -1)


def target(flow: list[int]) -> Decimal:
    total = sum(flow)
    return D(0) if abs(total) < 60 else D(1 if total > 0 else -1)


@pytest.mark.parametrize("seed", range(3))
def test_order_flow_is_told_apart_order_by_order(seed: int) -> None:
    data, books = feed(seed)
    kept: list[PulledOrTaken] = []

    def make() -> PulledOrTaken:
        kept.append(PulledOrTaken())
        return kept[-1]

    inputs = family([SHARE], data, make, subscriptions=("depth",), timing=FillTiming.SAME_EVENT)
    run = inputs.uninterrupted().run
    # What it read: every record, and every order as a book kept outside has them, by name.
    assert [name for name, _ in kept[-1].read] == [record.order_id for record in data]
    assert [orders for _, orders in kept[-1].read] == [sorted(each.items()) for each in books]
    # And what it traded, from the feed itself.
    flow, held, trades = [], D(0), []
    for record in data:
        flow.append(pressure(record))
        wanted = target(flow[-PulledOrTaken.LAST :])
        if wanted != held:
            trades.append((record.timestamp, wanted - held))
            held = wanted
    done = [
        (fill.filled_at, fill.quantity if fill.side.value == "buy" else -fill.quantity)
        for fill in run.pipeline.fills
    ]
    assert done == trades and len(trades) > 10
    through_every_driver(inputs)


def test_its_orders_are_read_in_one_order_before_a_run_is_saved_and_after() -> None:
    data, _ = feed(7, 40)
    seen: list[list[str]] = []

    class Lists(BaseStrategy):
        def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            seen.append(list(context.market.feed_orders(SHARE.asset_id)))  # type: ignore[attr-defined]
            return ()

    inputs = family([SHARE], data, Lists, subscriptions=("depth",))
    inputs.uninterrupted()
    whole, came = list(seen), [record.order_id for record in data if record.action is ADD]
    seen.clear()
    inputs.resumed(from_primitives(deserialize(serialize(capture_replay(inputs.paused(20))))))
    assert seen == whole
    # Which is not the order they came in.
    assert whole[-1] == sorted(whole[-1]) != [name for name in came if name in whole[-1]]


class Hears(BaseStrategy):
    def __init__(self) -> None:
        self.events: list[Any] = []
        self.orders: list[Any] = []

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.events.append(event)
        market: Any = context.market
        self.orders.append((market.feed_orders(event_asset(event)), market.feed_orders("nothing")))
        return ()


def event_asset(event: Any) -> str:
    return str((event.book if isinstance(event, DepthReceived) else event.snapshot).asset_id)


def test_each_depth_record_comes_with_the_book_it_left_whatever_its_kind() -> None:
    """A snapshot, a level's change and an order's; and where a side of the book is empty."""

    bids, asks = ((OrderBookLevel(D(price), D(5), 1),) for price in (99, 101))
    whole = DepthSnapshot(OTHER.asset_id, 2.0, 1, bids, asks, "X", "USD")
    change = DepthUpdate(OTHER.asset_id, 3.0, 2, (LevelChange(BID, D(99), D(0)),), "X", "USD")
    first = told(4.0, ADD, "b", BID, 99, 5)
    second = told(5.0, ADD, "a", ASK, 101, 5)
    strategy = Hears()
    family([SHARE, OTHER], [whole, change, first, second], lambda: strategy,
           subscriptions=("depth",)).uninterrupted()  # fmt: skip
    assert [event.record for event in strategy.events] == [whole, change, first, second]
    assert [type(event) for event in strategy.events] == [
        DepthReceived, BookUpdated, BookUpdated, DepthReceived,
    ]  # fmt: skip
    # Totals say nothing of the orders in them, and an instrument unheard of has none.
    assert [orders for orders, _ in strategy.orders[:2]] == [None, None]
    orders = strategy.orders[3][0]
    assert list(orders) == ["a", "b"] and all(unheard is None for _, unheard in strategy.orders)
    assert orders["b"].size == 5 and len(orders) == 2 and "c" not in orders


def test_the_record_is_the_strategys_to_read_and_not_the_runs_to_keep() -> None:
    """A run is written as it was, and one read back has events equal to those it wrote."""

    data, _ = feed(3, 30)
    inputs = family([SHARE], data, Hears, subscriptions=("depth",))
    state = inputs.uninterrupted().run.pipeline
    kept: list[Any] = list(state.market.events)
    assert [event.record for event in kept] == data
    written = deserialize(serialize(capture(state)))["market"]["events"]
    assert written and not [each for each in written if "record" in each["event"]]
    (event, *_) = [each for each in kept if isinstance(each, DepthReceived)]
    assert event == DepthReceived(event.event_id, event.timestamp, event.quote, event.book)
    assert "record" not in repr(event)


def test_a_book_no_depth_record_made_has_none() -> None:
    made = [told(2.0, ADD, "b", BID, 99, 5), told(3.0, ADD, "a", ASK, 101, 5)]
    state = MarketState()
    for record in made:
        state = MarketEngine.publish_depth(state, record)
    events: list[Any] = list(state.events)
    assert [event.record for event in events] == made
    whole = MarketEngine.publish_book(MarketState(), state.latest_books[SHARE.asset_id])
    (event,) = whole.events
    assert isinstance(event, BookUpdated) and event.record is None
    assert isinstance(NoMarket(), OrderFeedViewProtocol) and NoMarket().feed_orders("x") is None
