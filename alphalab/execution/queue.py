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
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from decimal import ROUND_DOWN, Decimal
from typing import Protocol

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.persistent_map import PersistentMap
from alphalab.core.enums import Side

__all__ = [
    "FillProbability",
    "HiddenLiquidity",
    "OrderAwareQueueModel",
    "PriceTimeQueue",
    "ProRataQueue",
    "QueueBook",
    "QueueModel",
    "QueueObservation",
    "QueuePosition",
    "QueueTurn",
]

_ZERO = Decimal("0")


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
            book (ADR-0070); ``None`` otherwise.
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
    """

    limit_price: Decimal
    ahead: Decimal | None


@dataclass(frozen=True, slots=True)
class QueueTurn:
    """A model's answer for one resting order at one event.

    Attributes:
        position: The order's position after the event.
        eligible: How much of the order may fill at this event: ``None`` when
            nothing is ahead of it and the event reached its limit, so the fill
            policy alone decides; a quantity when only that much traded beyond
            the queue ahead of it; zero when it may not fill.
    """

    position: QueuePosition
    eligible: Decimal | None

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
        ValueError: If ``ratio`` is not a finite decimal at least zero.
    """

    inner: QueueModel
    ratio: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, Decimal) or not self.ratio.is_finite() or self.ratio < 0:
            raise ValueError(
                f"A hidden-liquidity ratio is a finite decimal >= 0, not {self.ratio!r}."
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

    digest = hashlib.sha256(f"{seed}\x1f{key}\x1f{timestamp!r}".encode()).digest()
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
    price = observation.trade_price
    if price is not None and _better(side, limit, price):
        through = True
    extreme = observation.low if side is Side.BUY else observation.high
    if extreme is not None:
        through = through or _better(side, limit, extreme)
        touched = touched or extreme == limit
    return through, touched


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
