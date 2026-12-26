"""Queue models: whether a resting limit order has reached the front of its price level.

Without one, a simulated resting limit order fills when the market reaches its
limit -- a bar whose low touches a buy limit fills it -- as if nothing had been
resting at that price before it. On a venue it would have joined a queue, and
traded only once what was ahead of it had traded or left. A backtest that
ignores the queue is optimistic about every passive fill, and most of all about
a market maker's (ledger FUT-011).

A :class:`QueueModel` is that question, and nothing else. It is given what one
market event showed, projected into a :class:`QueueObservation` -- the quote,
the trade print, the bar's range, each when the event carried it -- and keeps,
per resting order, a :class:`QueuePosition`: how much is ahead of it at its
limit. It answers with a :class:`QueueTurn`: the order's new position, and how
much of it may fill at this event. How much *does* fill is still the run's fill
policy, and the price and costs are still the simulator's -- the queue model
only bounds which passive fills may happen, so a run that declares one fills
through exactly the path a run that does not fills through.

Like a fill policy it depends on nothing but :mod:`alphalab.core` and never
touches state: the per-order positions are a :class:`QueueBook`, a value the
driver threads through the run (see
:class:`~alphalab.backtesting.state.QueuedResult`).

What :class:`PriceTimeQueue` assumes, and what it does not
-------------------------------------------------------------
It models one venue's **price-time (FIFO) priority over displayed liquidity**,
which is a common rule and not a universal one: a pro-rata or size-priority
book allocates differently and is another model implementing the protocol, not
a parameter of this one. Hidden and iceberg liquidity, self-trade prevention,
and orders that keep their priority when amended are not modelled -- the
simulated path has no amend; a replacement is a new order and joins at the
back. It reads only the event at hand, so it never knows more than the venue's
public feed had shown by that instant.

Depth (v4.3, ADR-0070)
----------------------
An event a depth record published carries the book's displayed levels
(:attr:`QueueObservation.bid_levels` and :attr:`~QueueObservation.ask_levels`).
:class:`PriceTimeQueue` then bounds the queue ahead at any displayed level as it
does at the best price, and an order joining behind the best price joins behind
what is displayed at its price, where it joined an unknown queue. Every event
without depth is read as before. Three further models are declared
configurations of their own:

* :class:`ProRataQueue` -- a print at the order's level is allocated pro rata to
  the size displayed there and the order's own.
* :class:`HiddenLiquidity` -- a declared fraction of hidden liquidity assumed
  ahead of the order, around any model.
* :class:`FillProbability` -- a declared probability that an order a model lets
  fill at a touch or a print at its level does fill, around any model.

The last two, and pro rata, need the order's identity or size, which
:class:`QueueModel` does not pass: a model may implement the optional
:class:`OrderAwareQueueModel` methods, which the pipeline calls when present.

Order by order (v4.4, ADR-0087)
-------------------------------
Displayed sizes bound a queue; they do not say who left it. An order-by-order
(L3) feed does, and :class:`MarketByOrderQueue` reads it: which recorded orders
are ahead of the run's, one by one, and which trade or arrival would have met it.
A model that reads orders says so (:class:`OrderReadingQueueModel`), and its
observations then carry the instrument's book around the event and what the event
did to one order of it (:attr:`QueueObservation.orders`).
"""

from __future__ import annotations

import hashlib
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum, unique
from typing import ClassVar, Final, Protocol

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.instant import instant_key
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.core.enums import Side
from alphalab.execution.exceptions import ExecutionValidationError

__all__ = [
    "BookLevel",
    "FillProbability",
    "HiddenLiquidity",
    "MarketByOrderQueue",
    "OrderAwareQueueModel",
    "OrderChange",
    "OrderReadingQueueModel",
    "PriceTimeQueue",
    "ProRataQueue",
    "QueueBook",
    "QueueModel",
    "QueueObservation",
    "QueuePosition",
    "QueueReach",
    "QueueTurn",
    "RecordedBook",
    "RecordedOrder",
    "RecordedOrders",
]

_ZERO: Final = Decimal("0")


class BookLevel(Protocol):
    """One displayed price of a book, as a queue model reads it."""

    @property
    def price(self) -> Decimal:
        """The price."""
        ...

    @property
    def size(self) -> Decimal:
        """What is displayed there."""
        ...


@dataclass(frozen=True, slots=True)
class RecordedOrder:
    """An order an order-by-order feed shows resting (ADR-0087).

    Attributes:
        side: The side it is on: ``BUY`` for a bid.
        price: Its price.
        size: What remains of it.
    """

    side: Side
    price: Decimal
    size: Decimal


@dataclass(frozen=True, slots=True)
class OrderChange:
    """What one event of an order-by-order feed did to the order it names (ADR-0087).

    Attributes:
        order_id: The feed's id for the order.
        before: The order before the event; ``None`` for one the event added.
        after: The order after it; ``None`` for one it left nothing of.
        executed: How much of the order traded; zero for any other change.
    """

    order_id: str
    before: RecordedOrder | None
    after: RecordedOrder | None
    executed: Decimal = _ZERO


@dataclass(frozen=True, slots=True)
class RecordedBook:
    """The levels a feed's recorded orders make, best price first on each side."""

    bids: Sequence[BookLevel]
    asks: Sequence[BookLevel]

    def size_at(self, side: Side, price: Decimal) -> Decimal:
        """What the orders of ``side`` resting at ``price`` come to; zero when none does."""

        levels = self.bids if side is Side.BUY else self.asks
        if side is Side.BUY:  # highest first, so searched by the negated price
            index = bisect_left(levels, price.copy_negate(), key=_negated)
        else:
            index = bisect_left(levels, price, key=_price)
        if index < len(levels) and levels[index].price == price:
            return levels[index].size
        return _ZERO

    def within(self, side: Side, limit: Decimal) -> Decimal:
        """What the other side displays that an order of ``side`` at ``limit`` would trade with.

        Everything priced better than the limit. At the limit itself only where
        no order of ``side`` rests: where both do, the book is locked, and the
        recorded orders there did not trade with each other.
        """

        found = _ZERO
        for level in self.asks if side is Side.BUY else self.bids:
            if not _meets(side, limit, level.price, self):
                break
            found = ACCOUNTING_CONTEXT.add(found, level.size)
        return found


@dataclass(frozen=True, slots=True)
class RecordedOrders:
    """An instrument's order-by-order book around one event (ADR-0087).

    Attributes:
        before: The book the event found; ``None`` when the instrument had none,
            its feed beginning at this event.
        after: The book the event left.
        change: What it did to one order; ``None`` for an event of another kind
            -- a print, a bar, a quote -- which changes none.
        trading: Whether the order asked about could trade at the event: not
            while its venue halts the instrument or holds its price outside a
            band, nor as the instrument reopens by auction.
    """

    before: RecordedBook | None
    after: RecordedBook
    change: OrderChange | None = None
    trading: bool = True


@dataclass(frozen=True, slots=True)
class QueueObservation:
    """What one market event showed that bears on a resting order's queue.

    Each group is ``None`` when the event did not carry it -- a bar carries a
    range and no quote, a trade print a price and no quote -- and a model reads
    an absent group as "not observed", never as zero.

    Attributes:
        timestamp: The event's instant.
        bid, bid_size, ask, ask_size: The top of the book a quote showed.
        trade_price, trade_quantity: The print a trade or tick reported.
        aggressor: Which side crossed the spread to make the print, when the
            venue reported it -- ``BUY`` for a buyer taking the offer. A print's
            side is never inferred.
        low, high: The range a bar traded through.
        bid_levels, ask_levels: The displayed levels of each side as
            ``(price, size)`` pairs, best first, when the event published a
            book (ADR-0070); ``None`` otherwise. A model that reads the book's
            orders is given them where one of the run's has a place not kept
            order by order, and otherwise has them in ``orders`` alone.
        orders: The instrument's order-by-order book around the event, given to
            a model that reads one (:class:`OrderReadingQueueModel`), whatever
            the event was; ``None`` for an instrument that has none.
    """

    timestamp: float
    bid: Decimal | None = None
    bid_size: Decimal | None = None
    ask: Decimal | None = None
    ask_size: Decimal | None = None
    trade_price: Decimal | None = None
    trade_quantity: Decimal | None = None
    aggressor: Side | None = None
    low: Decimal | None = None
    high: Decimal | None = None
    bid_levels: tuple[tuple[Decimal, Decimal], ...] | None = None
    ask_levels: tuple[tuple[Decimal, Decimal], ...] | None = None
    orders: RecordedOrders | None = None


@dataclass(frozen=True, slots=True)
class QueuePosition:
    """Where one resting order stands at its limit.

    Attributes:
        limit_price: The price level the order rests at.
        ahead: The quantity ahead of it at that level, or ``None`` when no
            event has shown it -- the order joined a level the feed did not
            size, a bar's or one behind the best price. An unknown queue is
            treated as long: the order fills only when the market trades
            through its limit.
        behind: The recorded orders that came to that price after it, by the
            feed's ids; every other order there is ahead. ``None`` for a place
            not kept order by order (ADR-0087).
        unmet: For a model that reads orders, whether it has still to meet what
            the other side displays within its limit. An order with no place yet
            is given so, and as nothing else but its limit.
    """

    limit_price: Decimal
    ahead: Decimal | None
    behind: PersistentSet[str] | None = None
    unmet: bool = False


@unique
class QueueReach(StrEnum):
    """How recorded orders met one resting in their queue (ADR-0087).

    * ``TRADED`` -- orders it stood before traded at the event: what traded
      would have come to it first.
    * ``DISPLAYED`` -- orders the other side displays are within its limit.
    """

    TRADED = "traded"
    DISPLAYED = "displayed"


@dataclass(frozen=True, slots=True)
class QueueTurn:
    """A model's answer for one resting order at one event.

    Attributes:
        position: The order's position after the event.
        eligible: How much of the order may fill at this event: ``None`` when
            nothing is ahead of it and the event reached its limit, so the fill
            policy alone decides; a quantity when only that much traded beyond
            the queue ahead of it; zero when it may not fill.
        reach: For a model that reads orders, how they met this one (ADR-0087).
            It then fills at its limit whatever prices the event shows, and
            ``eligible`` -- a quantity, never ``None`` -- is the liquidity the
            fill policy is given, shared among the run's orders the event
            reached. ``None`` leaves both to the event, as every other model does.
    """

    position: QueuePosition
    eligible: Decimal | None
    reach: QueueReach | None = None

    @property
    def may_fill(self) -> bool:
        """Whether any of the order may fill at this event."""

        return self.eligible is None or self.eligible > _ZERO


class QueueModel(Protocol):
    """Keeps a resting limit order's place in its price level's queue."""

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        """Where an order resting at ``limit_price`` stands, from the event it joined at."""
        ...

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        """The order's position after ``observation``, and what of it may fill there."""
        ...


class OrderAwareQueueModel(QueueModel, Protocol):
    """A queue model that reads the order's key and remaining size too (v4.3, ADR-0070).

    Optional: the pipeline calls :meth:`join_order` and :meth:`advance_order`
    when a model defines them, and :meth:`QueueModel.join` and
    :meth:`QueueModel.advance` otherwise, so every model written against
    :class:`QueueModel` keeps working. ``key`` is the order's identifier, stable
    for a run; ``quantity`` what remains of the order.
    """

    def join_order(
        self,
        key: str,
        side: Side,
        limit_price: Decimal,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueuePosition:
        """Where the order stands, from the event it joined at."""
        ...

    def advance_order(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueueTurn:
        """The order's position after ``observation``, and what of it may fill there."""
        ...


class OrderReadingQueueModel(QueueModel, Protocol):
    """A queue model that reads an order-by-order feed's own orders (v4.4, ADR-0087).

    Optional, as :class:`OrderAwareQueueModel` is, and a model may be both. One
    whose ``reads_orders`` is true is given the instrument's recorded orders with
    every event of it (:attr:`QueueObservation.orders`), the ones that show no
    price included. An order that had its turn at the event it was placed at joins
    there; any other joins at its first turn, given as a :class:`QueuePosition`
    that holds nothing but its limit and is ``unmet``, behind what rested before
    the event.
    """

    @property
    def reads_orders(self) -> bool:
        """Whether the model reads recorded orders."""
        ...


@dataclass(frozen=True, slots=True)
class PriceTimeQueue:
    """Price-time priority over displayed liquidity, read from the top of the book and prints.

    **Joining.** An order at a price better than the best on its side has
    nothing ahead of it. At the best price, everything the quote showed there
    is ahead. Behind the best price, everything a book displayed at its price is
    ahead -- nothing, at a price within the displayed levels that holds none
    (ADR-0070); without depth there, or on an event with no quote, the queue is
    unknown (:attr:`QueuePosition.ahead` is ``None``).

    **Advancing**, at each later event of the order's asset:

    * a quote showing the order's level as the best on its side bounds the
      queue by the size shown there -- what is shown includes everyone still
      ahead, and may include orders that arrived behind, so the bound is
      conservative; a best price *worse* than the level means nothing is
      displayed there any more, and the queue ahead has left, by trading or
      cancelling; a book displaying the level behind the best price bounds it
      alike, and one displaying no level at a price within its levels means
      the queue there has left (ADR-0070);
    * a print **at** the limit, by a seller hitting a buy level (a buyer
      lifting a sell level), consumes the queue first, and what trades beyond
      it may fill the order. A print whose side the venue did not report counts
      only with ``count_unsigned_trades``, since it may have traded on the
      other side of the book;
    * the market trading **through** the limit -- a print, a quote or a bar's
      range strictly beyond it -- cleared the level, and the order may fill;
    * the market **touching** the limit without trading through it fills the
      order only when nothing is ahead of it.

    A quote never adds to the queue ahead and nothing here is drawn at random,
    so a run is reproducible and every assumption is on the conservative side
    of what the feed showed.

    Attributes:
        count_unsigned_trades: Whether a print at the limit with no reported
            aggressor consumes the queue. Off by default: a feed that does not
            sign its prints then fills a resting order only on a trade-through
            or once its queue is displayed as gone.
    """

    count_unsigned_trades: bool = False

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        best, size = _same_side(side, observation)
        if best is None:
            return QueuePosition(limit_price, None)
        if _better(side, limit_price, best):
            return QueuePosition(limit_price, _ZERO)
        if limit_price == best:
            return QueuePosition(limit_price, size)
        return QueuePosition(limit_price, _displayed(side, limit_price, observation))

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        limit = position.limit_price
        ahead = position.ahead

        best, size = _same_side(side, observation)
        if best is not None:
            if _better(side, limit, best):
                ahead = _ZERO
            elif best == limit and size is not None:
                ahead = size if ahead is None else min(ahead, size)
            else:
                shown = _displayed(side, limit, observation)
                if shown is not None:
                    ahead = shown if ahead is None else min(ahead, shown)

        through = False
        touched = False
        beyond: Decimal | None = None

        opposite = observation.ask if side is Side.BUY else observation.bid
        if opposite is not None:
            through = through or _better(side, limit, opposite)
            touched = touched or opposite == limit

        price = observation.trade_price
        if price is not None:
            if _better(side, limit, price):
                through = True
            elif price == limit and self._consumes(side, observation.aggressor):
                printed = observation.trade_quantity
                if ahead is not None and printed is not None:
                    if printed > ahead:
                        beyond = printed - ahead
                        ahead = _ZERO
                    else:
                        ahead = ahead - printed
                        beyond = _ZERO

        extreme = observation.low if side is Side.BUY else observation.high
        if extreme is not None:
            through = through or _better(side, limit, extreme)
            touched = touched or extreme == limit

        if through:
            return QueueTurn(QueuePosition(limit, _ZERO), None)
        if beyond is not None and beyond > _ZERO:
            return QueueTurn(QueuePosition(limit, ahead), beyond)
        if touched and ahead == _ZERO:
            return QueueTurn(QueuePosition(limit, ahead), None)
        return QueueTurn(QueuePosition(limit, ahead), _ZERO)

    def _consumes(self, side: Side, aggressor: Side | None) -> bool:
        """Whether a print at the limit traded against the order's side of the book."""

        if aggressor is None:
            return self.count_unsigned_trades
        return aggressor is not side


@dataclass(frozen=True, slots=True)
class ProRataQueue:
    """Pro-rata allocation at a price level, read from displayed depth and prints (ADR-0070).

    A venue allocating by size, not time: a print at the order's level, by a
    seller hitting a buy level (a buyer lifting a sell level), is shared among
    everything resting there in proportion to size. The order's share is the
    print times its remaining size over that plus the size displayed at the
    level, rounded down to the order's own quantity precision; a print whose
    side the venue did not report counts only with ``count_unsigned_trades``.
    The market trading through the limit cleared the level, and the order may
    fill; touching it fills the order only when nothing else is displayed there.
    :attr:`QueuePosition.ahead` holds the size displayed at the level when an
    event last showed it -- the competition, not a queue ahead.

    It needs the order's size, so the pipeline calls :meth:`join_order` and
    :meth:`advance_order` (:class:`OrderAwareQueueModel`). Through the plain
    protocol, without a size, nothing is allocated pro rata.
    """

    count_unsigned_trades: bool = False

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        return QueuePosition(limit_price, _at_level(side, limit_price, observation))

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        return self._turn(position, side, None, observation)

    def join_order(
        self,
        key: str,
        side: Side,
        limit_price: Decimal,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueuePosition:
        return self.join(side, limit_price, observation)

    def advance_order(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueueTurn:
        return self._turn(position, side, quantity, observation)

    def _turn(
        self,
        position: QueuePosition,
        side: Side,
        quantity: Decimal | None,
        observation: QueueObservation,
    ) -> QueueTurn:
        limit = position.limit_price
        resting = _at_level(side, limit, observation)
        if resting is None:
            resting = position.ahead
        after = QueuePosition(limit, resting)
        through, touched = _reach(side, limit, observation)
        if through:
            return QueueTurn(after, None)
        price, printed = observation.trade_price, observation.trade_quantity
        if (
            price == limit
            and printed is not None
            and quantity is not None
            and resting is not None
            and _consumes(side, observation.aggressor, self.count_unsigned_trades)
        ):
            whole = ACCOUNTING_CONTEXT.add(resting, quantity)
            share = ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.multiply(printed, quantity), whole)
            exponent = quantity.as_tuple().exponent
            step = Decimal(1).scaleb(exponent) if isinstance(exponent, int) else Decimal(1)
            return QueueTurn(after, min(share.quantize(step, rounding=ROUND_DOWN), quantity))
        if touched and resting == _ZERO:
            return QueueTurn(after, None)
        return QueueTurn(after, _ZERO)


@dataclass(frozen=True, slots=True)
class MarketByOrderQueue:
    """Price-time priority among the orders an order-by-order (L3) feed records (ADR-0087).

    The order's place is exact as far as the feed is: it is known which recorded
    orders are ahead of it, and each one that leaves is seen to.

    **Joining.** Behind every order recorded at its price when it gets there, and
    before every one that comes after.

    **Its place**, at each event of the feed:

    * an order ahead that is cancelled, executed or made smaller leaves that much
      less ahead; one behind changes nothing;
    * an order made larger, or moved to the price from another, goes to the back,
      behind the run's; one moved away leaves.

    **What fills it**, at its own limit and once nothing is ahead of it:

    * a recorded order trading behind it, or at a worse price: who traded with
      that one would have met this one first, for as much as traded
      (:attr:`QueueReach.TRADED`);
    * an order coming to the other side within its limit, for its size, and met
      once (:attr:`QueueReach.DISPLAYED`). At its first turn, and at the first
      after a time when nothing could trade, everything displayed there within
      it. An order at the limit itself that rests beside recorded ones of this
      order's side did not trade with them, and would not with this one.

    Prints, bars and quotes move nothing and meet nothing: a feed of every order
    reports its trades as executions of them.

    An execution behind an order that still has others ahead of it is not
    price-time priority's, and fills nothing; a venue that allocates otherwise
    needs a model of its own.

    Attributes:
        otherwise: What governs an instrument with no recorded orders, and an
            order that was there before the instrument's feed began, for as long
            as it rests. ``None`` refuses either: no exact place is claimed
            without the data for one.

    Raises:
        ValueError: If ``otherwise`` reads recorded orders itself.
    """

    otherwise: QueueModel | None = None

    #: It reads an instrument's recorded orders (:class:`OrderReadingQueueModel`).
    reads_orders: ClassVar[bool] = True

    def __post_init__(self) -> None:
        if self.otherwise is not None and reads_orders(self.otherwise):
            raise ValueError(
                f"{type(self.otherwise).__name__} reads recorded orders, and 'otherwise' governs "
                "the instruments that have none."
            )

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        return self.join_order("", side, limit_price, _ZERO, observation)

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        return self.advance_order("", position, side, _ZERO, observation)

    def join_order(
        self,
        key: str,
        side: Side,
        limit_price: Decimal,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueuePosition:
        """Behind what the event left resting at its price, having had its turn there."""

        orders = observation.orders
        if orders is None:
            other = self._other(key, observation)
            return join_order(other, key, side, limit_price, quantity, observation)
        unmet = not orders.trading and orders.after.within(side, limit_price) > _ZERO
        rested = orders.after.size_at(side, limit_price)
        return QueuePosition(limit_price, rested, PersistentSet(), unmet)

    def advance_order(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueueTurn:
        """The order's place after the event, and what of the event would have met it."""

        orders, limit = observation.orders, position.limit_price
        joined = position.behind is not None
        if orders is None or (not joined and (orders.before is None or not position.unmet)):
            # What was resting when the order got here is not the feed's to say.
            other = self._other(key, observation)
            known = replace(position, unmet=False) if position.unmet else position
            return advance_order(other, key, known, side, quantity, observation)
        change = orders.change
        if change is None:
            return QueueTurn(position, _ZERO)  # not the feed's: nothing moved, nothing met
        if not joined:
            assert orders.before is not None  # else answered above
            rested = orders.before.size_at(side, limit)
            position = QueuePosition(limit, rested, PersistentSet(), True)  # still unmet
        position, traded = _moved(position, side, change)
        came, unmet = _came(side, limit, orders, change), position.unmet
        eligible: Decimal = _ZERO
        reach: QueueReach | None = None
        if not orders.trading:
            unmet = unmet or came > _ZERO
        elif traded > _ZERO and position.ahead == _ZERO:
            eligible, reach = traded, QueueReach.TRADED
        else:
            if unmet:
                came, unmet = orders.after.within(side, limit), False
            if came > _ZERO:
                # Nothing is ahead: a recorded order at the limit would have met it.
                eligible, reach = came, QueueReach.DISPLAYED
        if unmet is not position.unmet:
            position = replace(position, unmet=unmet)
        return QueueTurn(position, eligible, reach)

    def _other(self, key: str, observation: QueueObservation) -> QueueModel:
        if self.otherwise is None:
            raise ExecutionValidationError(
                f"Order {key or '(unnamed)'} would rest at {observation.timestamp} in an "
                "instrument with no order-by-order book, so its place in the queue is not known. "
                "Give the instrument's L3 records from before the order, or name the model that "
                "governs one without them: MarketByOrderQueue(otherwise=...)."
            )
        return self.otherwise


@dataclass(frozen=True, slots=True)
class HiddenLiquidity:
    """Declared hidden liquidity assumed ahead of the order, around another model (ADR-0070).

    A feed shows what is displayed; reserves and hidden orders that keep their
    priority are not shown. This assumes, at every level on the order's side,
    ``ratio`` times what is displayed there hidden ahead of the order: every
    displayed size ``inner`` reads on that side -- the best's and each level's
    -- is scaled by ``1 + ratio``. Prints are what they were. Zero is ``inner``.

    Attributes:
        inner: The model the scaled observation is given to.
        ratio: Hidden liquidity as a fraction of what is displayed; finite, at
            least zero.

    Raises:
        ValueError: If ``ratio`` is not a finite decimal at least zero, or
            ``inner`` reads recorded orders (ADR-0087), which no ratio scales.
    """

    inner: QueueModel
    ratio: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, Decimal) or not self.ratio.is_finite() or self.ratio < 0:
            raise ValueError(
                f"A hidden-liquidity ratio is a finite decimal >= 0, not {self.ratio!r}."
            )
        if reads_orders(self.inner):
            raise ValueError(
                f"HiddenLiquidity scales the sizes a model reads, and {type(self.inner).__name__} "
                "reads recorded orders one by one: it would change nothing."
            )

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        return self.inner.join(side, limit_price, self._scaled(side, observation))

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        return self.inner.advance(position, side, self._scaled(side, observation))

    def join_order(
        self,
        key: str,
        side: Side,
        limit_price: Decimal,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueuePosition:
        return join_order(
            self.inner, key, side, limit_price, quantity, self._scaled(side, observation)
        )

    def advance_order(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueueTurn:
        return advance_order(
            self.inner, key, position, side, quantity, self._scaled(side, observation)
        )

    def _scaled(self, side: Side, observation: QueueObservation) -> QueueObservation:
        if not self.ratio:
            return observation
        factor = ACCOUNTING_CONTEXT.add(Decimal(1), self.ratio)

        def scale(size: Decimal | None) -> Decimal | None:
            return None if size is None else ACCOUNTING_CONTEXT.multiply(size, factor)

        def levels(
            shown: tuple[tuple[Decimal, Decimal], ...] | None,
        ) -> tuple[tuple[Decimal, Decimal], ...] | None:
            if shown is None:
                return None
            return tuple(
                [(price, ACCOUNTING_CONTEXT.multiply(size, factor)) for price, size in shown]
            )

        if side is Side.BUY:
            return replace(
                observation,
                bid_size=scale(observation.bid_size),
                bid_levels=levels(observation.bid_levels),
            )
        return replace(
            observation,
            ask_size=scale(observation.ask_size),
            ask_levels=levels(observation.ask_levels),
        )


@dataclass(frozen=True, slots=True)
class FillProbability:
    """A declared probability that a fill a model allows at its level happens (ADR-0070).

    ``inner`` decides where the order stands and when it may fill. When it lets
    the order fill at a touch of its limit, or at a print at its level, the
    order fills with ``probability``: a draw in ``[0, 1)`` keyed by ``seed``, the
    order and the event's instant -- a function of its key, so a paused and
    resumed run draws alike and nothing is drawn from a stream. An order the
    market traded through fills as ``inner`` says: the level was cleared.

    Attributes:
        inner: The model that decides the queue.
        probability: The chance of a fill at the level; a decimal in ``[0, 1]``.
        seed: Keys the draws; part of the run's configuration and identity.

    Raises:
        ValueError: If ``probability`` is not a decimal in ``[0, 1]`` or ``seed``
            is not an integer.
    """

    inner: QueueModel
    probability: Decimal
    seed: int

    def __post_init__(self) -> None:
        probability = self.probability
        if (
            not isinstance(probability, Decimal)
            or not probability.is_finite()
            or not Decimal(0) <= probability <= Decimal(1)
        ):
            raise ValueError(f"A fill probability is a decimal in [0, 1], not {probability!r}.")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError(f"A fill probability's seed is an integer, not {self.seed!r}.")

    @property
    def reads_orders(self) -> bool:
        """Whether ``inner`` reads recorded orders, which it is then given (ADR-0087)."""

        return reads_orders(self.inner)

    def join(
        self, side: Side, limit_price: Decimal, observation: QueueObservation
    ) -> QueuePosition:
        return self.inner.join(side, limit_price, observation)

    def advance(
        self, position: QueuePosition, side: Side, observation: QueueObservation
    ) -> QueueTurn:
        return self._drawn(
            "", position, side, self.inner.advance(position, side, observation), observation
        )

    def join_order(
        self,
        key: str,
        side: Side,
        limit_price: Decimal,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueuePosition:
        return join_order(self.inner, key, side, limit_price, quantity, observation)

    def advance_order(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        quantity: Decimal,
        observation: QueueObservation,
    ) -> QueueTurn:
        turn = advance_order(self.inner, key, position, side, quantity, observation)
        return self._drawn(key, position, side, turn, observation)

    def _drawn(
        self,
        key: str,
        position: QueuePosition,
        side: Side,
        turn: QueueTurn,
        observation: QueueObservation,
    ) -> QueueTurn:
        if not turn.may_fill:
            return turn
        through, _ = _reach(side, position.limit_price, observation)
        if through or fill_draw(self.seed, key, observation.timestamp) < self.probability:
            return turn
        return QueueTurn(turn.position, _ZERO)


def fill_draw(seed: int, key: str, timestamp: float) -> Decimal:
    """The draw in ``[0, 1)`` :class:`FillProbability` keys by ``seed``, an order and an instant.

    SHA-256 of the three, its first eight bytes as an integer over ``2**64``:
    the same on every host and interpreter, and drawn from no stream.
    """

    digest = hashlib.sha256(f"{seed}\x1f{key}\x1f{instant_key(timestamp)}".encode()).digest()
    return Decimal(int.from_bytes(digest[:8], "big")) / Decimal(2**64)


def join_order(
    model: QueueModel,
    key: str,
    side: Side,
    limit_price: Decimal,
    quantity: Decimal,
    observation: QueueObservation,
) -> QueuePosition:
    """``model``'s :meth:`~OrderAwareQueueModel.join_order` when it has one, else its ``join``."""

    aware = getattr(model, "join_order", None)
    if aware is None:
        return model.join(side, limit_price, observation)
    position: QueuePosition = aware(key, side, limit_price, quantity, observation)
    return position


def advance_order(
    model: QueueModel,
    key: str,
    position: QueuePosition,
    side: Side,
    quantity: Decimal,
    observation: QueueObservation,
) -> QueueTurn:
    """``model``'s :meth:`~OrderAwareQueueModel.advance_order` if it has one, else ``advance``."""

    aware = getattr(model, "advance_order", None)
    if aware is None:
        return model.advance(position, side, observation)
    turn: QueueTurn = aware(key, position, side, quantity, observation)
    return turn


def unplaced(model: QueueModel, limit_price: Decimal) -> QueuePosition:
    """What ``model`` is given of an order that has no place yet: its limit, and nothing else.

    To one that reads orders, as an order that has met none of them (ADR-0087).
    """

    return QueuePosition(limit_price, None, unmet=reads_orders(model))


def reads_orders(model: QueueModel) -> bool:
    """Whether ``model`` reads an instrument's recorded orders (:class:`OrderReadingQueueModel`)."""

    return bool(getattr(model, "reads_orders", False))


def _moved(
    position: QueuePosition, side: Side, change: OrderChange
) -> tuple[QueuePosition, Decimal]:
    """An order's place once one recorded order changed, and what of that one traded behind it.

    The recorded order is ahead when it rests at the order's price and is not
    among those that came after. One that trades behind the order, or at a price
    worse than its limit, trades with who would have met the order first.
    """

    limit, ahead, behind = position.limit_price, position.ahead, position.behind
    assert ahead is not None and behind is not None  # a place kept order by order
    was, now, order_id = change.before, change.after, change.order_id
    came_after = order_id in behind
    here = was is not None and was.side is side and was.price == limit
    stays = now is not None and now.side is side and now.price == limit
    worse = was is not None and was.side is side and _better(side, limit, was.price)
    traded = change.executed if worse or (here and came_after) else _ZERO
    if here and came_after:
        if not stays:
            behind = behind.discard(order_id)
    elif here:
        assert was is not None  # it rested here
        if stays and now is not None and now.size <= was.size:
            left = ACCOUNTING_CONTEXT.subtract(was.size, now.size)
        else:  # it left the price, or was made larger and went to the back
            left = was.size
            behind = behind.add(order_id) if stays else behind
        ahead = ACCOUNTING_CONTEXT.subtract(ahead, left)
    elif stays:
        behind = behind.add(order_id)
    if behind is position.behind and ahead == position.ahead:
        return position, traded
    return QueuePosition(limit, ahead, behind, position.unmet), traded


def _came(side: Side, limit: Decimal, orders: RecordedOrders, change: OrderChange) -> Decimal:
    """The size of an order the event brought within ``limit`` on the other side; zero if none.

    One that was within it before the event is not brought there by it, whatever
    became of its price or its size.
    """

    now = change.after
    if now is None or now.side is side:
        return _ZERO
    if not _meets(side, limit, now.price, orders.after):
        return _ZERO
    was = change.before
    if was is not None and was.side is not side:
        assert orders.before is not None  # it held the order
        if _meets(side, limit, was.price, orders.before):
            return _ZERO
    return now.size


def _meets(side: Side, limit: Decimal, price: Decimal, book: RecordedBook) -> bool:
    """Whether an order of the other side at ``price`` would trade with one at ``limit``.

    Priced better than the limit, it would. At the limit itself, only where
    ``book`` has no order of ``side`` resting: one that has is locked there, and
    those orders did not trade with each other.
    """

    if price == limit:
        return book.size_at(side, limit) == _ZERO
    return _better(side, limit, price)


def _price(level: BookLevel) -> Decimal:
    return level.price


def _negated(level: BookLevel) -> Decimal:
    return level.price.copy_negate()


def _displayed(side: Side, limit: Decimal, observation: QueueObservation) -> Decimal | None:
    """What depth displayed at ``limit`` on the order's side (ADR-0070).

    The level's size; zero for a price within the displayed levels that holds
    none; ``None`` beyond the deepest level displayed, or with no depth.
    """

    levels = observation.bid_levels if side is Side.BUY else observation.ask_levels
    if not levels:
        return None
    for price, size in levels:
        if price == limit:
            return size
        if _better(side, limit, price):
            return _ZERO
    return None


def _at_level(side: Side, limit: Decimal, observation: QueueObservation) -> Decimal | None:
    """What the event displayed resting at ``limit``: the best's size, a level's, or nothing."""

    best, size = _same_side(side, observation)
    if best is None:
        return _displayed(side, limit, observation)
    if _better(side, limit, best):
        return _ZERO
    if best == limit:
        return size
    return _displayed(side, limit, observation)


def _reach(side: Side, limit: Decimal, observation: QueueObservation) -> tuple[bool, bool]:
    """Whether the market traded through ``limit``, and whether it touched it, at this event."""

    through = touched = False
    opposite = observation.ask if side is Side.BUY else observation.bid
    if opposite is not None:
        through = _better(side, limit, opposite)
        touched = opposite == limit
    if observation.orders is not None:
        through = through or _traded_through(side, limit, observation.orders)
    price = observation.trade_price
    if price is not None and _better(side, limit, price):
        through = True
    extreme = observation.low if side is Side.BUY else observation.high
    if extreme is not None:
        through = through or _better(side, limit, extreme)
        touched = touched or extreme == limit
    return through, touched


def _traded_through(side: Side, limit: Decimal, orders: RecordedOrders) -> bool:
    """Whether the event's recorded orders took the market through ``limit`` (ADR-0087).

    One of the order's own side trading at a worse price, or the other side
    displaying a better one -- which a book with an empty side shows no quote of.
    """

    change = orders.change
    if change is not None and change.executed > _ZERO:
        was = change.before
        if was is not None and was.side is side and _better(side, limit, was.price):
            return True
    other = orders.after.asks if side is Side.BUY else orders.after.bids
    return bool(other) and _better(side, limit, other[0].price)


def _consumes(side: Side, aggressor: Side | None, count_unsigned: bool) -> bool:
    """Whether a print at the limit traded against the order's side of the book."""

    if aggressor is None:
        return count_unsigned
    return aggressor is not side


def _same_side(side: Side, observation: QueueObservation) -> tuple[Decimal | None, Decimal | None]:
    if side is Side.BUY:
        return observation.bid, observation.bid_size
    return observation.ask, observation.ask_size


def _better(side: Side, limit: Decimal, price: Decimal) -> bool:
    """Whether ``limit`` is strictly better for its order than ``price`` -- the market beyond it."""

    return limit > price if side is Side.BUY else limit < price


@dataclass(frozen=True, slots=True)
class QueueBook:
    """A run's queue model and the position of each resting order it governs.

    A value: every method returns a new book. Keyed by the order's identifier;
    an order is in the book from the event it joined at until it is no longer
    working.

    Attributes:
        model: The queue model the run declared.
        positions: Each governed order's position, by order id.
    """

    model: QueueModel
    positions: PersistentMap[str, QueuePosition] = field(default_factory=PersistentMap)

    def position_of(self, order_id: str) -> QueuePosition | None:
        """The order's position, or ``None`` if it has not joined."""

        return self.positions.get(order_id)

    def placed(self, order_id: str, position: QueuePosition) -> QueueBook:
        """This book with ``order_id`` at ``position``."""

        return QueueBook(self.model, self.positions.set(order_id, position))

    def without(self, order_id: str) -> QueueBook:
        """This book without ``order_id`` -- an order that is no longer working."""

        if order_id not in self.positions:
            return self
        return QueueBook(self.model, self.positions.delete(order_id))

    def keeping(self, order_ids: Iterable[str]) -> QueueBook:
        """This book holding only the orders named -- the ones still working."""

        keep = set(order_ids)
        stale = [order_id for order_id in self.positions if order_id not in keep]
        if not stale:
            return self
        positions = self.positions
        for order_id in stale:
            positions = positions.delete(order_id)
        return QueueBook(self.model, positions)
