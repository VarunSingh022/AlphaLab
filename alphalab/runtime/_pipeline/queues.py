"""Queue places: what an event shows a queue model, and the orders that rest in one.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from alphalab.common.order_terms import TimeInForce
from alphalab.common.persistent_map import PersistentSet
from alphalab.core.enums import Side as CoreSide
from alphalab.data.feed import TradeAggressor
from alphalab.execution.queue import (
    QueueBook,
    QueueObservation,
    QueuePosition,
    QueueTurn,
    advance_order,
    join_order,
)
from alphalab.market.events import (
    BarClosed,
    DepthReceived,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.runtime._pipeline.displayed import _to_arrive
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.venues import _ready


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


def _queue_observation(event: MarketEvent) -> QueueObservation:
    """What ``event`` showed that a queue model reads -- see :class:`QueueObservation`."""

    if isinstance(event, DepthReceived):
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


def _close_alone(event: MarketEvent) -> QueueObservation:
    """What a bar that opened before an order was there shows that order's queue: its close."""

    assert isinstance(event, BarClosed)  # only a bar opens before an order is there
    return QueueObservation(event.timestamp, low=event.bar.close, high=event.bar.close)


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
        position = QueuePosition(limit, None)
    turn = advance_order(
        queue.model, key, position, order.side, order.remaining_quantity, observation
    )
    if turn.position != held:
        queue = queue.placed(key, turn.position)
    return queue, turn


def _queue_joined(queue: QueueBook, order: OMSOrder, observation: QueueObservation) -> QueueBook:
    """``queue`` with ``order``, which rests from this event, in its place."""

    key, limit = str(order.order_id.value), order.limit_price
    assert limit is not None  # a queued order is a limit order
    return queue.placed(
        key, join_order(queue.model, key, order.side, limit, order.remaining_quantity, observation)
    )


def _queue_after_step(
    queue: QueueBook,
    state: ExecutionPipelineState,
    event: MarketEvent,
    update: tuple[str, Decimal] | None,
    resting: PersistentSet[OrderId] | None,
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
    it arrives. One still to meet a displayed book it is priced to take from
    rests nowhere yet: it joins where it meets one, with what it leaves
    (ADR-0086).

    Orders that end at their turn leave the book there
    (:func:`~alphalab.runtime._pipeline.auctions._continuous_turn`); one ended
    otherwise -- a cancel, a settlement, a split, an outcome a caller reports --
    is never worked again, and leaves it when the driver next keeps only working
    orders (at a pause, and at the end).
    """

    if state.config.routing is not ExecutionRouting.SIMULATED or update is None:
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
        if not _queued(order) or not _ready(order, event.timestamp) or _to_arrive(order):
            continue
        if observation is None:
            observation = _queue_observation(event)
        queue = _queue_joined(queue, order, observation)
    return queue
