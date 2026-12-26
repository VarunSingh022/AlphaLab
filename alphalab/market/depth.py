"""Depth records, and the book a run replays from them (v4.3, ADR-0070, WS-17).

A run kept only the top of the book: quotes, bars, ticks and trade prints. A
depth record carries what a feed showed below it, in one of three forms:

* :class:`DepthSnapshot` -- an L2 snapshot: every displayed level of each side,
  best first. It replaces the asset's book.
* :class:`DepthUpdate` -- an L2 update: a batch of :class:`LevelChange`\\ s, each
  the size now displayed at one price of one side (zero removes the level),
  applied together under one sequence number, as a feed sends a packet.
* :class:`DepthOrderEvent` -- an L3 (market-by-order) event: one order added,
  modified, cancelled or executed, by its id.

:func:`replay_depth` applies one to the asset's book and returns the book it
leaves -- an :class:`~alphalab.market.snapshot.OrderBookSnapshot`, the market
engine's existing model -- with an L3 feed's resting orders beside it. It
refuses, with the reason, whatever would leave the book other than the feed's:

* a sequence at or before the book's last;
* a price that is not finite, a size or an order count below zero;
* a snapshot whose levels are not strictly best first on each side, or that
  displays a level of no size;
* an update that removes a level the book does not hold;
* an addition of an order the book holds, or any other event for one it does
  not; an execution, a cancellation or a reduction larger than the order;
* a book left crossed -- its best ask below its best bid -- after the whole
  snapshot, update or event. A locked book, best ask at best bid, is data.

An asset's book is fed by L2 records or by L3 events, not both: once an asset's
book is built from orders it keeps them, and an L2 record for it is refused, as
an L3 event for a book an L2 record built. A book starts empty.

:func:`top_of_book` is the quote a book shows -- its best bid and ask and their
sizes -- or ``None`` for a book with an empty side, which shows no spread.

A record states its instant as a feed stamped it: a float of Unix seconds, or an
:class:`~alphalab.common.instant.Instant` counting whole nanoseconds, for a feed
stamped more finely than floats tell apart (v4.4, ADR-0092). A feed's events at
one instant are ordered by their sequence and by the order of the records, and
nothing here reorders them.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum, unique
from operator import attrgetter
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import slot_init
from alphalab.common.persistent_map import PersistentMap
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.timestamp import is_valid_timestamp

__all__ = [
    "DEPTH_INPUTS",
    "BookSide",
    "DepthAction",
    "DepthInput",
    "DepthOrderEvent",
    "DepthSnapshot",
    "DepthUpdate",
    "LevelChange",
    "RestingOrder",
    "replay_depth",
    "top_of_book",
]

_ZERO: Final = Decimal(0)

#: Sizes are summed and differenced in the pinned context: a book replayed
#: under a caller's decimal precision must not round what the feed showed.
_ADD: Final = ACCOUNTING_CONTEXT.add
_SUBTRACT: Final = ACCOUNTING_CONTEXT.subtract

_PRICE: Final = attrgetter("price")


@unique
class BookSide(StrEnum):
    """The side of the book a level or an order is on."""

    BID = "bid"
    ASK = "ask"


@unique
class DepthAction(StrEnum):
    """What an L3 event does to one order.

    * ``ADD`` -- a new order rests at its price with its size.
    * ``MODIFY`` -- the order's size becomes the event's; a new price or side
      moves it there, as a cancellation and an addition.
    * ``CANCEL`` -- the event's size leaves the order; all of it removes it.
    * ``EXECUTE`` -- the event's size of the order traded; all of it removes it.
    """

    ADD = "add"
    MODIFY = "modify"
    CANCEL = "cancel"
    EXECUTE = "execute"


@slot_init
@dataclass(frozen=True, slots=True)
class LevelChange:
    """One level of an L2 update: the size now displayed at ``price`` on ``side``.

    Attributes:
        side: The book's side.
        price: The level's price.
        size: What is displayed there now; zero removes the level.
        orders: How many orders the feed reported resting there; zero when it
            reported none.
    """

    side: BookSide
    price: Decimal
    size: Decimal
    orders: int = 0


@slot_init
@dataclass(frozen=True, slots=True)
class DepthSnapshot:
    """An L2 snapshot of one asset's book: every displayed level, best first.

    Attributes:
        asset_id: The asset.
        timestamp: The instant the feed showed it: Unix seconds, or an ``Instant``.
        sequence: The feed's sequence for the asset; each record's is later.
        bids: The bid levels, highest price first.
        asks: The ask levels, lowest price first.
        venue: The venue whose book it is.
        currency: The currency its prices are in.
    """

    asset_id: str
    timestamp: float
    sequence: int
    bids: tuple[OrderBookLevel, ...]
    asks: tuple[OrderBookLevel, ...]
    venue: str
    currency: str


@slot_init
@dataclass(frozen=True, slots=True)
class DepthUpdate:
    """An L2 update: level changes applied together under one sequence number.

    Attributes:
        asset_id: The asset.
        timestamp: The instant the feed showed it: Unix seconds, or an ``Instant``.
        sequence: The feed's sequence for the asset; each record's is later.
        changes: The levels changed, applied in order; the book is held to be
            uncrossed after the last, not between two.
        venue: The venue whose book it is.
        currency: The currency its prices are in.
    """

    asset_id: str
    timestamp: float
    sequence: int
    changes: tuple[LevelChange, ...]
    venue: str
    currency: str


@slot_init
@dataclass(frozen=True, slots=True)
class DepthOrderEvent:
    """An L3 (market-by-order) event: one order added, modified, cancelled or executed.

    Attributes:
        asset_id: The asset.
        timestamp: The instant the feed showed it: Unix seconds, or an ``Instant``.
        sequence: The feed's sequence for the asset; each record's is later.
        action: What happened to the order -- see :class:`DepthAction`.
        order_id: The feed's id for the order.
        side: The order's side.
        price: The order's price.
        size: The order's size for ``ADD`` and ``MODIFY``; the size cancelled or
            executed for ``CANCEL`` and ``EXECUTE``.
        venue: The venue whose book it is.
        currency: The currency its prices are in.
    """

    asset_id: str
    timestamp: float
    sequence: int
    action: DepthAction
    order_id: str
    side: BookSide
    price: Decimal
    size: Decimal
    venue: str
    currency: str


#: The depth payloads a market record may carry.
DepthInput = DepthSnapshot | DepthUpdate | DepthOrderEvent

#: The same, for an ``isinstance`` test.
DEPTH_INPUTS: Final = (DepthSnapshot, DepthUpdate, DepthOrderEvent)


@slot_init
@dataclass(frozen=True, slots=True)
class RestingOrder:
    """An order an L3 feed showed resting: its side, its price and what remains of it."""

    side: BookSide
    price: Decimal
    size: Decimal


def replay_depth(
    book: OrderBookSnapshot | None,
    orders: PersistentMap[str, RestingOrder] | None,
    payload: DepthInput,
) -> tuple[OrderBookSnapshot, PersistentMap[str, RestingOrder] | None]:
    """The book ``payload`` leaves ``book`` as, and an L3 feed's resting orders.

    ``orders`` is ``None`` for a book built from L2 records, or none built yet;
    the returned orders are ``None`` unless ``payload`` is an L3 event.

    Raises:
        MarketValidationError: If the payload would leave the book other than the
            feed's -- see the module docstring for each refusal.
    """

    asset_id = payload.asset_id
    if not is_valid_timestamp(payload.timestamp):
        raise MarketValidationError(f"A depth record of {asset_id} has an invalid timestamp.")
    if book is not None and payload.sequence <= book.sequence:
        raise MarketValidationError(
            f"{asset_id}'s depth sequence went from {book.sequence} to {payload.sequence}: a "
            "duplicate, or a feed gone back, would leave a book the feed never showed."
        )
    if isinstance(payload, DepthOrderEvent):
        if book is not None and orders is None and (book.bids or book.asks):
            raise MarketValidationError(
                f"{asset_id}'s book was built from L2 records, and an L3 event names orders it "
                "never held: an asset's book is fed by L2 records or by L3 events, not both."
            )
        return _order_event(book, orders, payload)
    if orders is not None:
        raise MarketValidationError(
            f"{asset_id}'s book is built from L3 orders, and an L2 record would replace levels "
            "without them: an asset's book is fed by L2 records or by L3 events, not both."
        )
    if isinstance(payload, DepthSnapshot):
        _check_side(payload.bids, BookSide.BID, asset_id)
        _check_side(payload.asks, BookSide.ASK, asset_id)
        built = OrderBookSnapshot(
            asset_id, payload.timestamp, payload.bids, payload.asks, payload.sequence
        )
        _uncrossed(built)
        return built, None
    bids = list(book.bids) if book is not None else []
    asks = list(book.asks) if book is not None else []
    touched_bids = touched_asks = False
    for change in payload.changes:
        _check_change(change, asset_id)
        if change.side is BookSide.BID:
            _set_level(bids, True, change, asset_id)
            touched_bids = True
        else:
            _set_level(asks, False, change, asset_id)
            touched_asks = True
    built = OrderBookSnapshot(
        asset_id,
        payload.timestamp,
        tuple(bids) if touched_bids or book is None else book.bids,
        tuple(asks) if touched_asks or book is None else book.asks,
        payload.sequence,
    )
    _uncrossed(built)
    return built, None


def top_of_book(book: OrderBookSnapshot, venue: str, currency: str) -> Quote | None:
    """The quote ``book`` shows, or ``None`` when a side is empty: no spread was shown."""

    if not book.bids or not book.asks:
        return None
    bid, ask = book.bids[0], book.asks[0]
    return Quote(
        book.asset_id, book.timestamp, bid.price, ask.price, bid.size, ask.size, venue, currency
    )


# --- L2 -----------------------------------------------------------------------------


def _check_side(levels: tuple[OrderBookLevel, ...], side: BookSide, asset_id: str) -> None:
    previous: Decimal | None = None
    for level in levels:
        price = level.price
        if not price.is_finite():
            raise MarketValidationError(f"{asset_id}'s {side} level at {price} is not finite.")
        if not level.size.is_finite() or not level.size > _ZERO:
            raise MarketValidationError(
                f"{asset_id}'s {side} level at {price} displays {level.size}: a snapshot shows "
                "the levels that hold something."
            )
        if level.orders < 0:
            raise MarketValidationError(
                f"{asset_id}'s {side} level at {price} counts orders below zero."
            )
        if previous is not None and not (
            price < previous if side is BookSide.BID else price > previous
        ):
            raise MarketValidationError(
                f"{asset_id}'s {side} levels are not best first and distinct: {price} follows "
                f"{previous}."
            )
        previous = price


def _check_change(change: LevelChange, asset_id: str) -> None:
    if not change.price.is_finite():
        raise MarketValidationError(
            f"{asset_id}'s {change.side} change at {change.price} is not finite."
        )
    if not change.size.is_finite() or change.size < _ZERO:
        raise MarketValidationError(
            f"{asset_id}'s {change.side} change at {change.price} displays {change.size}: a size "
            "is finite and never below zero."
        )
    if change.orders < 0:
        raise MarketValidationError(
            f"{asset_id}'s {change.side} change at {change.price} counts orders below zero."
        )


def _position(levels: Sequence[OrderBookLevel], price: Decimal, bid: bool) -> int:
    """Where ``price`` is in ``levels``, best first, or where it would go: one bisection.

    Bids run highest first, so they are searched by their negated prices --
    ``copy_negate``, exact in every context.
    """

    if bid:
        return bisect_left(levels, price.copy_negate(), key=_negated_price)
    return bisect_left(levels, price, key=_PRICE)


def _negated_price(level: OrderBookLevel) -> Decimal:
    return level.price.copy_negate()


def _set_level(levels: list[OrderBookLevel], bid: bool, change: LevelChange, asset_id: str) -> None:
    """Set the level at ``change.price`` to its size, keeping ``levels`` best first."""

    price, size = change.price, change.size
    index = _position(levels, price, bid)
    if index < len(levels) and levels[index].price == price:
        if size == _ZERO:
            del levels[index]
        else:
            levels[index] = OrderBookLevel(price, size, change.orders)
        return
    if size != _ZERO:
        levels.insert(index, OrderBookLevel(price, size, change.orders))
        return
    raise MarketValidationError(
        f"{asset_id}'s update removes its {change.side} level at {price}, which the book does "
        "not hold: the book and the feed have parted, and a snapshot is needed to rejoin them."
    )


def _uncrossed(book: OrderBookSnapshot) -> None:
    if book.bids and book.asks and book.asks[0].price < book.bids[0].price:
        raise MarketValidationError(
            f"{book.asset_id}'s book would be crossed at sequence {book.sequence}: best ask "
            f"{book.asks[0].price} below best bid {book.bids[0].price}."
        )


# --- L3 -----------------------------------------------------------------------------


def _order_event(
    book: OrderBookSnapshot | None,
    orders: PersistentMap[str, RestingOrder] | None,
    event: DepthOrderEvent,
) -> tuple[OrderBookSnapshot, PersistentMap[str, RestingOrder]]:
    asset_id, order_id = event.asset_id, event.order_id
    if not event.price.is_finite():
        raise MarketValidationError(f"{asset_id}'s order {order_id!r} is priced at {event.price}.")
    if not event.size.is_finite() or event.size < _ZERO:
        raise MarketValidationError(f"{asset_id}'s order {order_id!r} has size {event.size}.")
    held = PersistentMap[str, RestingOrder]() if orders is None else orders
    touched: dict[BookSide, list[OrderBookLevel]] = {}
    current = held.get(order_id)
    action = event.action
    if action is DepthAction.ADD:
        if current is not None:
            raise MarketValidationError(f"{asset_id}'s order {order_id!r} was added already.")
        if not event.size > _ZERO:
            raise MarketValidationError(f"{asset_id}'s order {order_id!r} is added with no size.")
        _adjust(_touch(touched, book, event.side), event.side, event.price, event.size, 1)
        held = held.set(order_id, RestingOrder(event.side, event.price, event.size))
    else:
        if current is None:
            raise MarketValidationError(
                f"{asset_id}'s order {order_id!r} is not resting: a {action} names an order the "
                "book never held, or one it no longer holds."
            )
        if action is DepthAction.MODIFY:
            if not event.size > _ZERO:
                raise MarketValidationError(
                    f"{asset_id}'s order {order_id!r} is modified to no size: a cancellation "
                    "removes an order."
                )
            if event.side is current.side and event.price == current.price:
                change = _SUBTRACT(event.size, current.size)
                _adjust(_touch(touched, book, current.side), current.side, current.price, change, 0)
            else:
                gone = current.size.copy_negate()
                _adjust(_touch(touched, book, current.side), current.side, current.price, gone, -1)
                _adjust(_touch(touched, book, event.side), event.side, event.price, event.size, 1)
            held = held.set(order_id, RestingOrder(event.side, event.price, event.size))
        else:
            if event.size > current.size:
                raise MarketValidationError(
                    f"{asset_id}'s order {order_id!r} has {current.size} resting, and the feed "
                    f"{'cancels' if action is DepthAction.CANCEL else 'executes'} {event.size}."
                )
            remaining = _SUBTRACT(current.size, event.size)
            levels = _touch(touched, book, current.side)
            if remaining == _ZERO:
                _adjust(levels, current.side, current.price, current.size.copy_negate(), -1)
                held = held.delete(order_id)
            else:
                _adjust(levels, current.side, current.price, event.size.copy_negate(), 0)
                held = held.set(order_id, RestingOrder(current.side, current.price, remaining))
    built = OrderBookSnapshot(
        asset_id,
        event.timestamp,
        _side(touched, book, BookSide.BID),
        _side(touched, book, BookSide.ASK),
        event.sequence,
    )
    _uncrossed(built)
    return built, held


def _touch(
    touched: dict[BookSide, list[OrderBookLevel]], book: OrderBookSnapshot | None, side: BookSide
) -> list[OrderBookLevel]:
    """The side's levels as a list to change, copied from ``book`` the first time it is touched."""

    levels = touched.get(side)
    if levels is None:
        held = () if book is None else book.bids if side is BookSide.BID else book.asks
        levels = touched[side] = list(held)
    return levels


def _side(
    touched: dict[BookSide, list[OrderBookLevel]], book: OrderBookSnapshot | None, side: BookSide
) -> tuple[OrderBookLevel, ...]:
    """The side's levels after the event: the changed list, or the book's own tuple untouched."""

    levels = touched.get(side)
    if levels is not None:
        return tuple(levels)
    if book is None:
        return ()
    return book.bids if side is BookSide.BID else book.asks


def _adjust(
    levels: list[OrderBookLevel], side: BookSide, price: Decimal, size: Decimal, count: int
) -> None:
    """Add ``size`` and ``count`` orders to the level at ``price``; a level left empty goes."""

    index = _position(levels, price, side is BookSide.BID)
    if index < len(levels) and levels[index].price == price:
        level = levels[index]
        total = _ADD(level.size, size)
        if total == _ZERO:
            del levels[index]
        else:
            levels[index] = OrderBookLevel(price, total, level.orders + count)
        return
    levels.insert(index, OrderBookLevel(price, size, count))
