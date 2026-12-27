"""The book an instrument displays, and what the orders of a run that walks it take (ADR-0086).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

A run *walks the book* when its fill policy defines
:meth:`~alphalab.execution.policy.BookFillPolicy.walk`. Its state then keeps, in
:attr:`~alphalab.execution.state.ExecutionState.walked`, what the feed cannot
say: what the run's own orders took of each displayed price, and whether the book
last displayed still stands. Every other run keeps ``None`` there and meets none
of this.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve, slot_init
from alphalab.common.persistent_map import PersistentMap
from alphalab.execution.algorithms import ChildOrder
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.policy import (
    BookFillPolicy,
    DisplayedLevel,
    FillDecision,
    FillPolicy,
    LevelFill,
    LiquidityContext,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import WalkedBook
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    DepthReceived,
    MarketEvent,
    QuoteReceived,
    SnapshotCreated,
    TickReceived,
    TradeReceived,
)
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.common import _BOOK_ARRIVAL, _DUE, _TO_TAKE
from alphalab.runtime._pipeline.margin import _venue_blocks
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.records import _about, _own_market
from alphalab.runtime._pipeline.values import _whole_units
from alphalab.runtime._pipeline.venues import _IMMEDIATE, _latency_spent, _ready, _within_limit

_ZERO: Final = Decimal("0")
_TWO: Final = Decimal("2")

#: What an order takes of a book: each displayed price, and how much there.
_Taken = tuple[tuple[DisplayedLevel, Decimal], ...]


@slot_init
@dataclass(frozen=True, slots=True)
class _Book:
    """The book an instrument last displayed, as one order's turn finds it.

    ``now`` says that the turn's own event displays the book; ``stands``, that it
    is still the one an order would meet
    (:attr:`~alphalab.execution.state.WalkedBook.stands`).
    """

    bids: Sequence[OrderBookLevel]
    asks: Sequence[OrderBookLevel]
    now: bool
    stands: bool

    def against(self, side: OMSSide) -> Sequence[OrderBookLevel]:
        """The displayed prices an order of ``side`` crosses to, best first."""

        return self.asks if side is OMSSide.BUY else self.bids

    @property
    def best(self) -> tuple[Decimal | None, Decimal | None]:
        """The best bid and ask displayed, ``None`` for a side displaying nothing."""

        return (
            self.bids[0].price if self.bids else None,
            self.asks[0].price if self.asks else None,
        )

    @property
    def reference(self) -> Decimal | None:
        """What a taken price's spread is measured from: the midpoint, or a lone side's best."""

        bid, ask = self.best
        if bid is None or ask is None:
            return ask if bid is None else bid
        return ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.add(bid, ask), _TWO)


@slot_init
@dataclass(frozen=True, slots=True)
class _Unshown:
    """The run's policy, asked of an instrument that has displayed no book: ``walk`` with none."""

    policy: BookFillPolicy
    whole_units: bool

    def decide(self, context: LiquidityContext) -> FillDecision:
        decision = self.policy.walk(context, None, whole_units=self.whole_units)
        if decision.fills:
            raise ExecutionValidationError(
                f"{type(self.policy).__name__}.walk was given no displayed price for "
                f"{context.asset_id} and answered with fills at {len(decision.fills)}: an order in "
                "an instrument that has displayed no book fills at the event's price, or not."
            )
        return decision


def _book_for(
    state: ExecutionPipelineState, event: MarketEvent | None, asset_id: str, policy: FillPolicy
) -> tuple[FillPolicy, _Book | None]:
    """What decides a fill in ``asset_id`` at ``event``: the policy to ask, and the book.

    The book is ``None``, and the policy ``policy`` itself, in a run that does not
    walk and for a policy that does not. In one that does, an instrument that has
    displayed neither a book nor a quote has no book either, and the policy is
    asked so (:class:`_Unshown`). ``event`` is ``None`` for the book as an instant
    left it, whichever of its events displayed it last.
    """

    if state.execution.walked is None or getattr(policy, "walk", None) is None:
        return policy, None
    book = _shown_book(state, event, asset_id)
    if book is None:
        return _Unshown(cast(BookFillPolicy, policy), _whole_units(state)), None
    return policy, book


def _shown_book(
    state: ExecutionPipelineState, event: MarketEvent | None, asset_id: str
) -> _Book | None:
    """The book ``asset_id`` displays in a run that walks; ``None`` when it never has one."""

    walked = state.execution.walked
    shown = None if walked is None else _displayed(state, event, asset_id)
    if walked is None or shown is None:
        return None
    held = walked.get(asset_id)
    bids, asks, now = shown
    return _Book(bids, asks, now, held is None or held.stands)


def _displayed(
    state: ExecutionPipelineState, event: MarketEvent | None, asset_id: str
) -> tuple[Sequence[OrderBookLevel], Sequence[OrderBookLevel], bool] | None:
    """The bids and asks ``asset_id`` last displayed, best first, and whether ``event`` shows them.

    The event's own book or quote, when it carries one of the instrument's.
    Otherwise what the market engine keeps: its book, while that is the latest
    news of it, and its latest quote -- one price a side -- once a quote has shown
    another top. ``None`` when it has displayed neither.
    """

    own = _own_book(event, asset_id)
    if own is not None:
        return own.bids, own.asks, True
    market = state.market
    quote, book = market.latest_quotes.get(asset_id), market.latest_books.get(asset_id)
    now = False
    if isinstance(event, QuoteReceived) and event.quote.asset_id == asset_id:
        now = True
        if event.quote is not quote:
            # A quote the market engine was not given: no book of its stands beside it.
            quote, book = event.quote, None
    if quote is None:
        return None if book is None else (book.bids, book.asks, now)
    if book is not None and _beside(book, quote):
        return book.bids, book.asks, now
    return (
        (OrderBookLevel(quote.bid, quote.bid_size, 0),),
        (OrderBookLevel(quote.ask, quote.ask_size, 0),),
        now,
    )


def _own_book(event: MarketEvent | None, asset_id: str) -> OrderBookSnapshot | None:
    """The book ``event`` itself carries for ``asset_id``, or ``None``."""

    if isinstance(event, DepthReceived):
        book = event.book
    elif isinstance(event, BookUpdated | SnapshotCreated):
        book = event.snapshot
    else:
        return None
    return book if book.asset_id == asset_id else None


def _beside(book: OrderBookSnapshot, quote: Quote) -> bool:
    """Whether ``book`` is what its instrument displays, ``quote`` being its latest quote.

    It is while the quote is its own top, or older: a book with an empty side
    shows no quote, and leaves the latest one where it was.
    """

    if not book.bids or not book.asks:
        return book.timestamp >= quote.timestamp
    bid, ask = book.bids[0], book.asks[0]
    top = (bid.price, ask.price, bid.size, ask.size)
    return (
        top == (quote.bid, quote.ask, quote.bid_size, quote.ask_size)
        or book.timestamp > quote.timestamp
    )


# --------------------------------------------------------------------------- #
# What an event tells of a book
# --------------------------------------------------------------------------- #


def _book_met(state: ExecutionPipelineState, event: MarketEvent) -> ExecutionPipelineState:
    """What a run that walks knows of ``event``'s instrument's book, once it has the event.

    An event that displays the book says what is there now: what the run took of a
    price is kept as far as the price still displays it, and the book stands. An
    order-by-order feed's book has every order resting, so it reaches every price. A
    trade at the best prices displayed or beyond them took from the book, and a
    bar that closed beyond them left it behind: what is there now is not known
    until it is displayed again, so it no longer stands. A trade inside the spread
    met neither side, and says nothing of it.

    The first event met this way makes the state one that walks the book.
    """

    execution = state.execution
    if execution.walked is None:
        if state.config.routing is ExecutionRouting.EXTERNAL:
            return state  # a venue fills this run's orders, and no policy is asked
        execution = evolve(execution, walked=PersistentMap())
        state = evolve(state, execution=execution)
    walked = execution.walked
    assert walked is not None  # set just above when it was not
    asset_id = _about(event)
    if asset_id is None:
        return state
    held = walked.get(asset_id)
    if isinstance(event, QuoteReceived | BookUpdated | SnapshotCreated):
        if held is None:
            return state
        shown = _displayed(state, event, asset_id)
        assert shown is not None  # the event displays it
        bids, asks, _ = shown
        whole = asset_id in state.market.depth_orders and _own_book(event, asset_id) is not None
        kept = WalkedBook(
            _still_taken(held.bids, bids, OMSSide.SELL, whole),
            _still_taken(held.asks, asks, OMSSide.BUY, whole),
        )
        if not kept.bids and not kept.asks:
            return evolve(state, execution=evolve(execution, walked=walked.delete(asset_id)))
    else:
        if held is not None and not held.stands:
            return state
        shown = _displayed(state, event, asset_id)
        if shown is None or not _left(event, shown[0], shown[1]):
            return state
        kept = WalkedBook(stands=False) if held is None else evolve(held, stands=False)
    if kept == held:
        return state
    return evolve(state, execution=evolve(execution, walked=walked.set(asset_id, kept)))


def _left(
    event: MarketEvent, bids: Sequence[OrderBookLevel], asks: Sequence[OrderBookLevel]
) -> bool:
    """Whether ``event`` is a trade that took from the book displayed, or a bar that left it."""

    if isinstance(event, TickReceived | TradeReceived):
        price = event.tick.price
        return bool(bids and price <= bids[0].price) or bool(asks and price >= asks[0].price)
    if isinstance(event, BarClosed):
        close = event.bar.close
        return bool(bids and close < bids[0].price) or bool(asks and close > asks[0].price)
    return False


def _still_taken(
    taken: tuple[LevelFill, ...], shown: Sequence[OrderBookLevel], side: OMSSide, whole: bool
) -> tuple[LevelFill, ...]:
    """What orders of ``side`` took, as far as ``shown`` still displays it, best first.

    At a price displayed, no more than is displayed there. A price better than the
    deepest one shown and not shown is gone, and so is every one of an empty side.
    One deeper than the book reaches is kept: a quote, or a feed of so many levels,
    says nothing of it. ``shown`` reaches every price when it is ``whole``, and what
    it does not display is then gone however deep (V44-F32).
    """

    if not taken or not shown:
        return ()
    deepest = shown[-1].price
    kept: list[LevelFill] = []
    for index, fill in enumerate(taken):
        if not whole and (fill.price > deepest if side is OMSSide.BUY else fill.price < deepest):
            kept.extend(taken[index:])  # best first, so every later one is deeper still
            break
        size = _size_at(shown, fill.price, side)
        if size >= fill.quantity:
            kept.append(fill)
        elif size > _ZERO:
            kept.append(LevelFill(fill.price, size))
    return tuple(kept)


def _size_at(shown: Sequence[OrderBookLevel], price: Decimal, side: OMSSide) -> Decimal:
    """What ``shown`` displays at ``price`` against an order of ``side``: one bisection."""

    if side is OMSSide.BUY:
        index = bisect_left(shown, price, key=lambda level: level.price)
    else:
        index = bisect_left(shown, price.copy_negate(), key=lambda level: level.price.copy_negate())
    if index < len(shown) and shown[index].price == price:
        return shown[index].size
    return _ZERO


def _split_books(
    state: ExecutionPipelineState, asset_id: str, ratio: Decimal
) -> ExecutionPipelineState:
    """What the run knows of ``asset_id``'s book after a split of ``ratio`` new units for one old.

    The book last displayed is in the old units, so it no longer stands: an order
    meets the first one displayed after. What the run took is restated, a price
    over the ratio and a size times it.
    """

    execution = state.execution
    walked = execution.walked
    market = state.market
    if walked is None or not (
        asset_id in market.latest_quotes or asset_id in market.latest_books or asset_id in walked
    ):
        return state
    held = walked.get(asset_id)
    ctx = ACCOUNTING_CONTEXT

    def restated(fills: tuple[LevelFill, ...]) -> tuple[LevelFill, ...]:
        return tuple(
            LevelFill(ctx.divide(fill.price, ratio), ctx.multiply(fill.quantity, ratio))
            for fill in fills
        )

    after = (
        WalkedBook(stands=False)
        if held is None
        else WalkedBook(restated(held.bids), restated(held.asks), False)  # stands
    )
    return evolve(state, execution=evolve(execution, walked=walked.set(asset_id, after)))


# --------------------------------------------------------------------------- #
# What an order takes
# --------------------------------------------------------------------------- #


def _walked(
    state: ExecutionPipelineState,
    order: OMSOrder,
    at: float,
    policy: FillPolicy,
    book: _Book,
    price: Decimal | None = None,
) -> tuple[FillDecision, _Taken]:
    """What ``policy`` has ``order`` take of ``book`` at ``at``, held to what both allow.

    ``price`` is the one price a resting order trades at, its limit; ``None`` for
    an order that takes, which trades at the prices it takes. A limit order that
    finds no price within its limit is not asked for: it rests.
    """

    levels = _takeable(state, order, book, at)
    if not levels and order.limit_price is not None:
        return FillDecision(FillStatus.NO_FILL, None), ()
    shown = book.against(order.side)
    if price is None:
        reference = book.reference
        price = state.market_prices[order.asset_id] if reference is None else reference
    whole_units = _whole_units(state)
    walking = cast(BookFillPolicy, policy)  # a run has a displayed book only for one that walks
    decision = walking.walk(
        LiquidityContext(
            order.asset_id,
            order.side,
            order.remaining_quantity,  # requested_quantity
            price,
            shown[0].size if shown else None,  # available_quantity
            at,  # timestamp
        ),
        levels,
        whole_units=whole_units,
    )
    return decision, _held_to(decision, levels, order, walking, whole_units)


def _takeable(
    state: ExecutionPipelineState, order: OMSOrder, book: _Book, at: float
) -> tuple[DisplayedLevel, ...]:
    """The displayed prices ``order`` may take at ``at``, best first, and what the run took of each.

    Up to its limit, and to the first the venue's band in force does not admit. A
    price the run has taken whole is left out.
    """

    side = order.side
    buy = side is OMSSide.BUY
    walked = state.execution.walked
    held = None if walked is None else walked.get(order.asset_id)
    used = () if held is None else held.asks if buy else held.bids
    limited = order.limit_price is not None
    found: list[DisplayedLevel] = []
    index = 0
    for level in book.against(side):
        price = level.price
        if limited and not _within_limit(order, price):
            break
        if _venue_blocks(state, order.asset_id, at, price):
            break
        taken = _ZERO
        while index < len(used):  # both best first, so a better price is passed by for good
            at_price = used[index].price
            if at_price == price:
                taken = used[index].quantity
            elif at_price < price if buy else at_price > price:
                index += 1
                continue
            break
        if taken < level.size:
            found.append(DisplayedLevel(price, level.size, taken))
    return tuple(found)


def _held_to(
    decision: FillDecision,
    levels: tuple[DisplayedLevel, ...],
    order: OMSOrder,
    policy: BookFillPolicy,
    whole_units: bool,
) -> _Taken:
    """``decision``'s fills with the level each takes, refused unless the book can give them.

    Raises:
        ExecutionValidationError: If the policy answers a fill without naming a
            price, or names fills in an answer that fills nothing; names a price
            that is not offered, names one twice or out of order, takes more than
            is left there, more in all than the order asks for, or -- where the run
            trades whole units -- part of one that does not complete the order; or
            states another total than its fills'.
    """

    fills = decision.fills
    trades = decision.status in (FillStatus.FULL_FILL, FillStatus.PARTIAL_FILL)
    if not trades or not fills:
        if trades or fills:
            raise _refused(
                policy,
                order,
                f"it answered {decision.status.name} and named {len(fills)} displayed prices",
            )
        return ()
    ctx = ACCOUNTING_CONTEXT
    wanted = order.remaining_quantity
    taken: list[tuple[DisplayedLevel, Decimal]] = []
    offered = iter(levels)
    total = _ZERO
    for fill in fills:
        level = next((each for each in offered if each.price == fill.price), None)
        if level is None:
            raise _refused(
                policy,
                order,
                f"{fill.price} is not offered to it, or not after the price named before",
            )
        if not fill.quantity > _ZERO or fill.quantity > level.left:
            raise _refused(
                policy,
                order,
                f"{level.left} is left at {level.price}, and it takes {fill.quantity}",
            )
        total = ctx.add(total, fill.quantity)
        if whole_units and total != wanted and fill.quantity != fill.quantity.to_integral_value():
            raise _refused(
                policy, order, f"the run trades whole units, and it takes {fill.quantity}"
            )
        taken.append((level, fill.quantity))
    if total > wanted or (decision.quantity is not None and decision.quantity != total):
        raise _refused(
            policy,
            order,
            f"its fills come to {total}, against {wanted} asked for and {decision.quantity} stated",
        )
    return tuple(taken)


def _refused(policy: BookFillPolicy, order: OMSOrder, why: str) -> ExecutionValidationError:
    return ExecutionValidationError(
        f"{type(policy).__name__}.walk cannot fill an order for {order.remaining_quantity} of "
        f"{order.asset_id} as it answered: {why}."
    )


def _decision_of(taken: _Taken, order: OMSOrder) -> FillDecision:
    """The decision to take exactly ``taken``: in full when that is all ``order`` asks for."""

    if not taken:
        return FillDecision(FillStatus.NO_FILL, None)
    ctx = ACCOUNTING_CONTEXT
    total = _ZERO
    for _, quantity in taken:
        total = ctx.add(total, quantity)
    status = FillStatus.FULL_FILL if total >= order.remaining_quantity else FillStatus.PARTIAL_FILL
    fills = tuple(LevelFill(level.price, quantity) for level, quantity in taken)
    return FillDecision(status, total, fills)


def _first(taken: _Taken, quantity: Decimal) -> _Taken:
    """The first ``quantity`` of ``taken``, best price first."""

    ctx = ACCOUNTING_CONTEXT
    kept: list[tuple[DisplayedLevel, Decimal]] = []
    left = quantity
    for level, size in taken:
        if left <= _ZERO:
            break
        part = min(size, left)
        kept.append((level, part))
        left = ctx.subtract(left, part)
    return tuple(kept)


def _taken_off(
    state: ExecutionPipelineState, asset_id: str, side: OMSSide, taken: _Taken
) -> ExecutionPipelineState:
    """``state`` with what an order of ``side`` took kept from the orders after it."""

    execution = state.execution
    walked = execution.walked
    if walked is None or not taken:
        return state
    held = walked.get(asset_id, WalkedBook())
    buy = side is OMSSide.BUY
    ctx = ACCOUNTING_CONTEXT
    at = {fill.price: fill.quantity for fill in (held.asks if buy else held.bids)}
    for level, quantity in taken:
        at[level.price] = ctx.add(at.get(level.price, _ZERO), quantity)
    fills = tuple(LevelFill(price, at[price]) for price in sorted(at, reverse=not buy))
    after = evolve(held, asks=fills) if buy else evolve(held, bids=fills)
    return evolve(state, execution=evolve(execution, walked=walked.set(asset_id, after)))


# --------------------------------------------------------------------------- #
# Reaching the book
# --------------------------------------------------------------------------- #


def _to_arrive(order: OMSOrder) -> bool:
    """Whether ``order`` is a limit order still to meet a book as one that takes from it."""

    return _BOOK_ARRIVAL in order.metadata


def _arrival(
    state: ExecutionPipelineState, order: OMSOrder, due: bool
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` recorded as still to meet a book (``due``), or as having met one."""

    return _noted(state, order, _BOOK_ARRIVAL, due)


def _noted(
    state: ExecutionPipelineState, order: OMSOrder, key: str, due: bool
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` saying that what ``key`` names is due, or saying nothing of it.

    Said only while it is due: an order it is over for is written as one it never was
    due for, so a run whose orders fill as they always did keeps its identity.
    """

    if (key in order.metadata) is due:
        return state, order
    oms = OMSEngine.annotate(state.oms, order.order_id, {key: _DUE if due else None})
    return evolve(state, oms=oms), oms.orders.find(order.order_id)


def _still_to_take(order: OMSOrder) -> bool:
    """Whether ``order``, whose instrument displays no book, is to take at its first turn."""

    return _TO_TAKE in order.metadata


def _has_taken(
    state: ExecutionPipelineState, order: OMSOrder
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` at the turn it was to take at: from here on it rests with what it leaves."""

    return _noted(state, order, _TO_TAKE, False)


def _has_met(
    state: ExecutionPipelineState, order: OMSOrder
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` once it has been in the market, whichever way it was to meet it: it rests now."""

    return _has_taken(*_arrival(state, order, False))


def _held_from(
    state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order``, held to a later event, recorded as one that is to take there when it is.

    A limit order kept from the event it was placed at has its first turn at a
    later one. Priced to take as it reaches the market -- :func:`_takes` -- it
    takes from the book it meets there; priced to rest, it was resting when the
    market reached it, and fills at its own limit.

    Where no book is displayed -- the run walks none, or its instrument has shown
    neither a book nor a quote -- it takes at the one price its first turn shows,
    and is priced by what its instrument last showed; one that must trade at once
    never rests, so it always takes. Until v4.4 each was taken to have rested there:
    at a quote or a print it paid its own limit, however much better the market was,
    and nowhere was it charged for taking (V44-F58).
    """

    limit = order.limit_price
    if order.order_type is not OrderType.LIMIT or limit is None or order.terms.is_auction:
        return state, order
    book = _shown_book(state, event, order.asset_id)
    if book is None:
        takes = order.time_in_force in _IMMEDIATE or _within_the_market(
            state, order.asset_id, order.side, limit, event
        )
        return _noted(state, order, _TO_TAKE, takes)
    state, order = _has_taken(state, order)  # its book, once it displays one, says instead
    return _arrival(state, order, _takes(state, order, book))


def _on_their_way(state: ExecutionPipelineState, event: MarketEvent) -> ExecutionPipelineState:
    """Each limit order its latency still keeps from the market, priced by the book as it is now.

    An order takes or rests as it finds the market when it gets there, and that is
    as the last event before then left it, not as the event it was placed at did.
    """

    asset_id = _about(event)
    if asset_id is None or not _latency_spent(state):
        return state
    current = state
    for order_id in state.oms.working_orders_for(asset_id):
        order = current.oms.orders.find(order_id)
        if not _ready(order, event.timestamp):
            current, _ = _held_from(current, order, event)
    return current


def _takes(state: ExecutionPipelineState, order: OMSOrder, book: _Book) -> bool:
    """Whether a limit order reaching the market now is to take from it, not to rest in it.

    One that must trade at once is; any other as it is priced
    (:func:`_priced_to_take`).
    """

    limit = order.limit_price
    assert limit is not None  # a limit order names its limit
    return order.time_in_force in _IMMEDIATE or _priced_to_take(
        state, order.asset_id, order.side, limit, book
    )


def _priced_to_take(
    state: ExecutionPipelineState, asset_id: str, side: OMSSide, limit: Decimal, book: _Book
) -> bool:
    """Whether ``limit`` is at or through the best price displayed against ``side``.

    Or, while no displayed book stands to say so, at or through the instrument's
    mark.
    """

    if book.stands:
        against = book.against(side)
        if not against:
            return False
        price = against[0].price
    else:
        price = state.market_prices[asset_id]
    return price <= limit if side is OMSSide.BUY else price >= limit


def _within_the_market(
    state: ExecutionPipelineState, asset_id: str, side: OMSSide, limit: Decimal, event: MarketEvent
) -> bool:
    """Whether what ``asset_id`` last showed is within ``limit``, where no book is displayed.

    The other side of a quote, at the limit or better. A print or a bar shows no other
    side, and has to be better: at the very price it joined the orders already there.
    """

    shown = _own_market(state, event, asset_id)
    buying = side is OMSSide.BUY
    if isinstance(shown, QuoteReceived):
        return shown.quote.ask <= limit if buying else shown.quote.bid >= limit
    mark = state.market_prices[asset_id]
    return mark < limit if buying else mark > limit


def _child_to_take(state: ExecutionPipelineState, child: ChildOrder, event: MarketEvent) -> bool:
    """Whether a plan's limit child, released to trade from a later event, is to take there.

    What :func:`_held_from` records of an order (ADR-0086), for a child, whose
    plan's book keeps it.
    """

    limit = child.limit_price
    if limit is None:
        return False
    book = _shown_book(state, event, child.asset_id)
    if book is None:
        return _within_the_market(state, child.asset_id, child.side, limit, event)
    return _priced_to_take(state, child.asset_id, child.side, limit, book)


def _priced_within(
    simulator: ExecutionSimulator,
    instruction: OrderInstruction,
    order: OMSOrder,
    at: float,
    book: _Book,
    taken: _Taken,
) -> _Taken:
    """``taken`` up to the first price that costs a limit order more than its limit.

    A displayed price within the limit may not be once the slippage the run
    charges is on it: the order takes the prices before it, and no more.
    """

    if order.limit_price is None or not taken:
        return taken
    bid, ask = book.best
    reference = book.reference
    assert reference is not None  # the book displays the prices taken
    model = simulator.book_costs
    for index, (level, quantity) in enumerate(taken):
        context = simulator.context(
            instruction, quantity, reference, at, bid, ask, level.size, level.price
        )
        if not _within_limit(order, model.fill_price(context, model.quote(context))):
            return taken[:index]
    return taken
