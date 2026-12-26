"""Queue places: what an event shows a queue model, and the orders that rest in one.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import slot_init
from alphalab.common.order_terms import TimeInForce
from alphalab.common.persistent_map import PersistentSet
from alphalab.core.enums import Side as CoreSide
from alphalab.data.feed import TradeAggressor
from alphalab.execution.policy import FillTiming
from alphalab.execution.queue import (
    OrderChange,
    QueueBook,
    QueueObservation,
    QueueTurn,
    RecordedBook,
    RecordedOrder,
    RecordedOrders,
    advance_order,
    join_order,
    reads_orders,
    unplaced,
)
from alphalab.market.depth import BookSide, DepthAction, DepthOrderEvent, RestingOrder
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    DepthReceived,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.state import MarketState
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.runtime._pipeline.common import _READY_AT
from alphalab.runtime._pipeline.displayed import _still_to_take, _to_arrive
from alphalab.runtime._pipeline.margin import _venue_blocks
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.records import _about
from alphalab.runtime._pipeline.venues import _arrived_at, _ready
from alphalab.runtime.exceptions import RuntimeValidationError

_ZERO: Final = Decimal("0")


def _queued(order: OMSOrder) -> bool:
    """Whether a queue model governs ``order``: a limit order resting in continuous trading.

    A limit order, or a stop-limit once triggered, that is neither immediate --
    it never rests -- nor an auction order, which an auction fills at one price
    rather than a queue (FUT-011).
    """

    if order.time_in_force in _NOT_QUEUED:
        return False
    if order.order_type is OrderType.LIMIT:
        return True
    return order.order_type is OrderType.STOP_LIMIT and order.triggered_at is not None


#: Times in force whose orders never rest in a queue: they end at their first
#: attempt (``IOC``, ``FOK``) or are filled by an auction (``OPG``, ``CLS``) --
#: what :attr:`OrderTerms.is_immediate` and :attr:`OrderTerms.is_auction` name,
#: read off the order without building its terms on every turn.
_NOT_QUEUED: Final = frozenset({TimeInForce.IOC, TimeInForce.FOK, TimeInForce.OPG, TimeInForce.CLS})

_AGGRESSOR: Final = {TradeAggressor.BUYER: CoreSide.BUY, TradeAggressor.SELLER: CoreSide.SELL}


@slot_init
@dataclass(frozen=True, slots=True)
class _Sight:
    """What an event shows a run's queue model of an instrument.

    ``turns`` holds every resting order's turn at an event of a feed whose orders
    the model reads one by one (ADR-0087): they are decided together, since what
    the event offers is met once. ``None`` at any other event, where each order's
    is asked of the model as its turn comes.
    """

    observation: QueueObservation
    turns: Mapping[OrderId, QueueTurn] | None = None


def _queue_observation(event: MarketEvent, *, levels: bool = True) -> QueueObservation:
    """What ``event`` showed that a queue model reads -- see :class:`QueueObservation`.

    Without ``levels``, a book's own are left out: a model that reads its orders
    one by one is given them instead.
    """

    if isinstance(event, DepthReceived) and levels:
        # A depth record's publication: its top, and every level it displays (ADR-0070).
        quote, book = event.quote, event.book
        return QueueObservation(
            event.timestamp,
            bid=quote.bid,
            bid_size=quote.bid_size,
            ask=quote.ask,
            ask_size=quote.ask_size,
            bid_levels=tuple([(level.price, level.size) for level in book.bids]),
            ask_levels=tuple([(level.price, level.size) for level in book.asks]),
        )
    if isinstance(event, QuoteReceived):
        quote = event.quote
        return QueueObservation(
            event.timestamp,
            bid=quote.bid,
            bid_size=quote.bid_size,
            ask=quote.ask,
            ask_size=quote.ask_size,
        )
    if isinstance(event, TickReceived | TradeReceived):
        tick = event.tick
        return QueueObservation(
            event.timestamp,
            trade_price=tick.price,
            trade_quantity=tick.quantity,
            aggressor=None if tick.aggressor is None else _AGGRESSOR[tick.aggressor],
        )
    if isinstance(event, BarClosed):
        return QueueObservation(event.timestamp, low=event.bar.low, high=event.bar.high)
    return QueueObservation(event.timestamp)


def _close_alone(event: MarketEvent, orders: RecordedOrders | None = None) -> QueueObservation:
    """What a bar that opened before an order was there shows that order's queue: its close.

    And the instrument's recorded ``orders``, where the model reads them: a bar
    changes none.
    """

    assert isinstance(event, BarClosed)  # only a bar opens before an order is there
    close = event.bar.close
    return QueueObservation(event.timestamp, low=close, high=close, orders=orders)


def _queue_turn(
    queue: QueueBook, order: OMSOrder, observation: QueueObservation
) -> tuple[QueueBook, QueueTurn]:
    """``order``'s place after an event, and what of it the model lets fill there (FUT-011).

    From where it stood -- or, for an order that has not joined, or whose limit
    is another, from an unknown queue.
    """

    key, limit = str(order.order_id.value), order.limit_price
    assert limit is not None  # a queued order is a limit order
    held = queue.position_of(key)
    position = held
    if position is None or position.limit_price != limit:
        position = unplaced(queue.model, limit)
    turn = advance_order(
        queue.model, key, position, order.side, order.remaining_quantity, observation
    )
    if turn.position is not held and turn.position != held:
        queue = queue.placed(key, turn.position)
    return queue, turn


def _queue_joined(
    queue: QueueBook, state: ExecutionPipelineState, order: OMSOrder, observation: QueueObservation
) -> QueueBook:
    """``queue`` with ``order``, which rests from this event, in its place."""

    key, limit = str(order.order_id.value), order.limit_price
    assert limit is not None  # a queued order is a limit order
    seen = _as_met(state, order.asset_id, limit, observation)
    return queue.placed(
        key, join_order(queue.model, key, order.side, limit, order.remaining_quantity, seen)
    )


# --------------------------------------------------------------------------- #
# A feed's own orders, one by one (ADR-0087)
# --------------------------------------------------------------------------- #


def _queue_sight(
    queue: QueueBook,
    state: ExecutionPipelineState,
    event: MarketEvent,
    asset_id: str,
    before: MarketState,
    change: DepthOrderEvent | None,
    auctioned: float | None = None,
) -> tuple[QueueBook, _Sight]:
    """What ``event`` shows ``queue``'s model of ``asset_id``, and the places it leaves.

    To a model that reads a feed's orders, those the instrument has, at whatever
    event; and at one of the feed's own -- ``change``, ``before`` being the market
    before it -- every resting order's turn is decided here, in one pass.
    ``auctioned`` is when a reopening auction held at the event began to wait for
    no more orders: one there before then trades in it, not beside it.
    """

    if not reads_orders(queue.model):
        return queue, _Sight(_queue_observation(event))
    orders = _recorded_orders(state.market, asset_id, before, change)
    if orders is None:
        return queue, _Sight(_queue_observation(event))
    working = state.oms.working_orders_for(asset_id)
    keys = (str(order_id.value) for order_id in working)
    observation = _orders_shown(queue, event, orders, keys)
    if orders.change is None:
        return queue, _Sight(observation)
    turns: dict[OrderId, QueueTurn] = {}
    reached: list[_Reached[OrderId]] = []
    for order_id in working:
        order = state.oms.orders.find(order_id)
        if not _queued(order) or not _ready(order, event.timestamp) or _to_arrive(order):
            continue
        limit = order.limit_price
        assert limit is not None  # a queued order is a limit order
        arrived = _arrived_at(order)
        waits = auctioned is not None and arrived < auctioned
        seen = _as_met(state, asset_id, limit, observation, waits=waits)
        queue, turn = _queue_turn(queue, order, seen)
        if order.expire_at is not None and event.timestamp >= order.expire_at:
            turns[order_id] = QueueTurn(turn.position, _ZERO)  # it is over: nothing meets it
            continue
        turns[order_id] = turn
        reached.append(_Reached(order_id, order.side, limit, arrived, order.remaining_quantity))
    _share_out(turns, reached)
    return queue, _Sight(observation, turns)


def _orders_shown(
    queue: QueueBook, event: MarketEvent, orders: RecordedOrders, keys: Iterable[str]
) -> QueueObservation:
    """What ``event`` shows a model that reads ``orders``, of the run's own named by ``keys``.

    The displayed levels only where the model would read them: before the feed has
    a book of its own, or for a place kept some other way than by its orders.
    """

    levels = orders.before is None
    if not levels and isinstance(event, DepthReceived):
        places = (queue.position_of(key) for key in keys)
        levels = any(place is not None and place.behind is None for place in places)
    return replace(_queue_observation(event, levels=levels), orders=orders)


def _recorded_orders(
    market: MarketState,
    asset_id: str,
    before: MarketState | None = None,
    change: DepthOrderEvent | None = None,
) -> RecordedOrders | None:
    """``asset_id``'s order-by-order book, and what ``change`` did to it from ``before``.

    ``None`` for an instrument whose feed has shown no order: its book, if it has
    one, is of sizes alone.
    """

    resting = market.depth_orders.get(asset_id)
    if resting is None:
        return None
    after = _recorded_book(market, asset_id)
    if change is None:
        return RecordedOrders(after, after)
    assert before is not None  # given with the change
    held = before.depth_orders.get(asset_id)
    was = None if held is None else held.get(change.order_id)
    executed = change.size if change.action is DepthAction.EXECUTE else _ZERO
    return RecordedOrders(
        None if held is None else _recorded_book(before, asset_id),
        after,
        OrderChange(
            change.order_id, _recorded(was), _recorded(resting.get(change.order_id)), executed
        ),
    )


def _recorded_book(market: MarketState, asset_id: str) -> RecordedBook:
    book = market.latest_books[asset_id]
    return RecordedBook(book.bids, book.asks)


_ON_SIDE: Final = {BookSide.BID: CoreSide.BUY, BookSide.ASK: CoreSide.SELL}


def _recorded(order: RestingOrder | None) -> RecordedOrder | None:
    if order is None:
        return None
    return RecordedOrder(_ON_SIDE[order.side], order.price, order.size)


def _as_met(
    state: ExecutionPipelineState,
    asset_id: str,
    limit: Decimal,
    observation: QueueObservation,
    *,
    waits: bool = False,
) -> QueueObservation:
    """``observation`` as an order at ``limit`` has it: whether it could trade there and then.

    Not while its venue stops a trade at the market's price or at its own limit,
    nor while it ``waits`` for an auction. Said only of recorded orders: any other
    observation is the event's alone.
    """

    orders = observation.orders
    if orders is None:
        return observation
    at = observation.timestamp
    if not (
        waits
        or _venue_blocks(state, asset_id, at, state.market_prices[asset_id])
        or _venue_blocks(state, asset_id, at, limit)
    ):
        return observation
    return replace(observation, orders=replace(orders, trading=False))


@slot_init
@dataclass(frozen=True, slots=True)
class _Reached[K: Hashable]:
    """A resting order an event may have reached, and what tells its priority among the run's."""

    key: K
    side: CoreSide
    limit: Decimal
    arrived: float
    wanted: Decimal

    @property
    def priority(self) -> tuple[Decimal, float]:
        """Best price first, then the first to arrive."""

        better = self.limit.copy_negate() if self.side is CoreSide.BUY else self.limit
        return better, self.arrived


def _share_out[K: Hashable](turns: dict[K, QueueTurn], resting: Iterable[_Reached[K]]) -> None:
    """Have what an event offers met once among the run's own orders it reached (ADR-0087).

    Each was asked about alone. Who trades meets the best price first, and at one
    price the order that got there first: what an order before another may take of
    the event is not offered to the one after it.
    """

    reached = [each for each in resting if turns[each.key].reach is not None]
    if len(reached) < 2:
        return
    ctx = ACCOUNTING_CONTEXT
    spoken = {CoreSide.BUY: _ZERO, CoreSide.SELL: _ZERO}
    for each in sorted(reached, key=lambda one: one.priority):  # stable: placed first, first
        turn, taken = turns[each.key], spoken[each.side]
        assert turn.eligible is not None  # a quantity, for an order that was met
        left = ctx.subtract(turn.eligible, taken)
        if left <= _ZERO:
            turns[each.key] = QueueTurn(turn.position, _ZERO)
            continue
        if taken > _ZERO:
            turns[each.key] = replace(turn, eligible=left)
        spoken[each.side] = ctx.add(taken, min(left, each.wanted))


def _require_change(queue: QueueBook, state: ExecutionPipelineState, event: MarketEvent) -> None:
    """Refuse an event of an order-by-order feed that came without the record that made it.

    Raises:
        RuntimeValidationError: As said, under a model that reads the feed's
            orders: it would leave every place where it was, and say nothing.
    """

    if not reads_orders(queue.model) or not isinstance(event, DepthReceived | BookUpdated):
        return
    asset_id = _about(event)
    if asset_id in state.market.depth_orders:
        raise RuntimeValidationError(
            f"The run's queue model reads {asset_id}'s orders one by one, and the event at "
            f"{event.timestamp} was given without the record that changed them. Give the record to "
            "process_record, or the record's payload and the market before it to "
            "process_market_event as change and before."
        )


def _joined_where_placed(
    queue: QueueBook,
    state: ExecutionPipelineState,
    event: MarketEvent,
    placed: Iterable[OMSOrder],
) -> QueueBook:
    """``queue`` with each order a step ``placed`` that had its turn there, in its own instrument.

    Under a model that reads a feed's orders (ADR-0087). It stands behind every
    order resting at its price as it arrived, and has met what was displayed. One
    given no turn where it was placed has met nothing yet, so it joins at its
    first, behind what was resting before that event -- which is what it found.
    """

    if state.config.fill_timing is not FillTiming.SAME_EVENT:
        return queue
    for each in placed:
        order = state.oms.orders.find(each.order_id)
        if not order.is_open or not _queued(order) or _to_arrive(order):
            continue
        if _READY_AT in order.metadata:
            continue  # its latency kept it from the event
        orders = _recorded_orders(state.market, order.asset_id)
        if orders is not None:
            observation = QueueObservation(event.timestamp, orders=orders)
            queue = _queue_joined(queue, state, order, observation)
    return queue


def _queue_after_step(
    queue: QueueBook,
    state: ExecutionPipelineState,
    event: MarketEvent,
    update: tuple[str, Decimal] | None,
    resting: PersistentSet[OrderId] | None,
    placed: Iterable[OMSOrder] = (),
) -> QueueBook:
    """``queue`` after a step: the orders it left resting in the event's asset joined.

    Each joins at this event -- the one it was placed at -- from what the
    event showed, which the strategy had seen before placing it. They are the
    asset's working orders that are not among ``resting``, those working when the
    step began placing: told by which they are and not by how many, since a step
    that places an order may end another (V44-F30). An order placed outside a
    market event of its asset -- by a timer, a slice or an observation -- has no
    event of its own to join at, and starts its first turn from an unknown queue
    instead. So does one still on its way to the market (``POST_LATENCY_EVENT``,
    ADR-0060), which joins at the bar its latency ended within when that is where
    it arrives. One still to meet a displayed book it is priced to take from --
    or, where none is displayed, the first price it is to take at (V44-F58) --
    rests nowhere yet: it joins where it meets one, with what it leaves
    (ADR-0086). In an instrument whose orders the model reads one by one, those
    of ``placed`` that had their turn join, and no other
    (:func:`_joined_where_placed`).

    Orders that end at their turn leave the book there
    (:func:`~alphalab.runtime._pipeline.auctions._continuous_turn`); one ended
    otherwise -- a cancel, a settlement, a split, an outcome a caller reports --
    is never worked again, and leaves it when the driver next keeps only working
    orders (at a pause, and at the end).
    """

    if state.config.routing is not ExecutionRouting.SIMULATED:
        return queue
    reads = reads_orders(queue.model)
    if reads:
        queue = _joined_where_placed(queue, state, event, placed)
    if update is None or (reads and update[0] in state.market.depth_orders):
        return queue
    working = state.oms.working_by_asset.get(update[0])
    if working is None or working is resting:
        return queue  # the step placed nothing that rests in this asset
    observation: QueueObservation | None = None
    for order_id in working:
        if (resting is not None and order_id in resting) or queue.position_of(
            str(order_id.value)
        ) is not None:
            continue
        order = state.oms.orders.find(order_id)
        if (
            not _queued(order)
            or not _ready(order, event.timestamp)
            or _to_arrive(order)
            or _still_to_take(order)
        ):
            continue
        if observation is None:
            observation = _queue_observation(event)
        queue = _queue_joined(queue, state, order, observation)
    return queue
