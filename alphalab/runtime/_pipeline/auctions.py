"""Halts and auctions, the uncross, and queues after a step.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_FLOOR, Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.order_terms import TimeInForce
from alphalab.core.enums import Side as CoreSide
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.data.feed import TradeAggressor
from alphalab.execution.auction import AuctionReopening
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillPolicy, FillTiming, StaticFill
from alphalab.execution.queue import (
    QueueBook,
    QueueObservation,
    QueuePosition,
    advance_order,
    join_order,
)
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.controls import (
    AuctionInterest,
    AuctionPriority,
    AuctionTieBreak,
    TradingControls,
    TradingHalt,
    published,
)
from alphalab.market.events import (
    BarClosed,
    DepthReceived,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.state import MarketState
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.common import (
    _DEALT_IN_FULL,
    _MISSED_OPEN,
    _NO_ROUTING,
    _PACKAGE,
    _Routed,
)
from alphalab.runtime._pipeline.displayed import _arrival, _book_for, _to_arrive
from alphalab.runtime._pipeline.instruments import _declared, _fund_record
from alphalab.runtime._pipeline.margin import _trading_step, _venue_blocks
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.records import _market_price
from alphalab.runtime._pipeline.venues import (
    _arrived_at,
    _arrives_late,
    _decided_at_close,
    _first_turn,
    _missed_open,
    _on_first_turn,
    _opening,
    _outside_session,
    _ready,
    _within_limit,
)
from alphalab.runtime._pipeline.working import _end_unfilled, _expire, _work_order, _work_resting


def _expire_due(
    state: ExecutionPipelineState, asset_id: str, timestamp: float, queue: QueueBook | None
) -> tuple[ExecutionPipelineState, _Routed, QueueBook | None]:
    """Expire the orders in ``asset_id`` due by ``timestamp``, and give no other a turn."""

    current = state
    expired: list[OMSOrder] = []
    for order_id in state.oms.working_orders_for(asset_id):
        order = current.oms.orders.find(order_id)
        if order.expire_at is not None and timestamp >= order.expire_at:
            current = _expire(current, order, timestamp)
            expired.append(current.oms.orders.find(order_id))
            if queue is not None:
                queue = queue.without(str(order_id.value))
    return current, _Routed(orders=tuple(expired)), queue


def _auctions_declared(state: ExecutionPipelineState) -> bool:
    """Whether any of the run's venues reopens a halt by auction (FUT-027)."""

    controls = _controls(state)
    return controls is not None and controls.auctions


def _controls(state: ExecutionPipelineState) -> TradingControls | None:
    """The trading controls the run's venues declare, or ``None``: one read of the registry."""

    registry = state.config.instruments
    return None if registry is None else registry.controls


def _auction_due(
    state: ExecutionPipelineState, event: MarketEvent, asset_id: str
) -> TradingHalt | None:
    """The halt whose reopening auction is held at ``event``, or ``None``.

    A halt declaring an auction reopening (FUT-027) has ended by ``event``, and
    the run has not yet held its auction -- or held it and extended it to an
    instant ``event`` has reached (FUT-033). Read from the reopening the run
    records for the instrument, never from the market history it keeps, so
    however short that history is, a later event is never taken for the first.
    """

    controls = _controls(state)
    if controls is None:
        return None
    record = _declared(state, asset_id)
    venue = "" if record is None else record.exchange
    halt = controls.reopened_by_auction(asset_id, venue, event.timestamp)
    if halt is None or halt.end is None:
        return None
    held = state.execution.reopened.get(asset_id)
    if held is None or held.halt_end < halt.end:
        return halt
    if held.extended_to is not None and event.timestamp >= held.extended_to:
        return halt
    return None


def _shows_no_reopening(
    state: ExecutionPipelineState, event: MarketEvent, halt: TradingHalt, before: MarketState
) -> bool:
    """Whether ``event`` is a bar that opened before ``halt`` did, so its open is no auction's.

    Nothing trades in a halt, so a bar that opened within one opens at the
    reopening's print. One that opened earlier -- the halt lies inside it --
    printed its open before the halt, and before any order placed in it
    (V44-F27). A computed uncross reads the venue's book, never the bar.
    """

    return (
        halt.uncross is None
        and isinstance(event, BarClosed)
        and _missed_open(state, event.bar, before, halt.start, halt.start)
    )


def _reopen(
    state: ExecutionPipelineState,
    event: MarketEvent,
    asset_id: str,
    halt: TradingHalt,
    policy: FillPolicy,
    rates: FxRates,
    queue: QueueBook | None,
    before: MarketState,
) -> tuple[ExecutionPipelineState, _Routed, QueueBook | None]:
    """Hold ``halt``'s reopening auction at ``event``, and record it (FUT-027, FUT-033)."""

    assert halt.end is not None  # only an ended halt reopens
    earlier = state.execution.reopened.get(asset_id)
    extended = (
        earlier is not None and earlier.halt_end == halt.end and earlier.extended_to is not None
    )
    # The orders that waited for this auction: placed before the halt ended, or
    # before the extension it was held over to.
    ended = earlier.extended_to if extended and earlier is not None else halt.end
    assert ended is not None
    if halt.uncross is None:
        price = event.bar.open if isinstance(event, BarClosed) else None
        if price is None:
            priced = _market_price(event)
            price = None if priced is None else priced[1]
        held = AuctionReopening(halt.end, event.timestamp, price)
        current = _held_auction(state, asset_id, held)
        if price is None:
            return current, _NO_ROUTING, queue
        return _uncross(current, event, asset_id, price, ended, None, policy, rates, queue, before)
    outcome = _computed_uncross(state, event, asset_id, halt, ended)
    price, matched, imbalance, allotted, reason = outcome
    if price is not None and _venue_blocks(state, asset_id, event.timestamp, price):
        extension = halt.uncross.extension
        if extension is not None and not extended:
            # Outside the band: the venue extends the auction once, and nothing
            # trades in the instrument until it is held again.
            held = AuctionReopening(
                halt.end,
                event.timestamp,
                None,
                matched,
                imbalance,
                event.timestamp + extension,
                f"The uncross, {price}, was outside the band in force; extended.",
            )
            return (
                _held_auction(state, asset_id, held),
                _NO_ROUTING,
                queue,
            )
        price, reason = None, f"The uncross, {price}, was outside the band in force."
    held = AuctionReopening(halt.end, event.timestamp, price, matched, imbalance, None, reason)
    current = _held_auction(state, asset_id, held)
    if price is None:
        # Nothing crossed: every order rests on into continuous trading, from
        # the next event, as it would after a halt with no auction.
        return current, _NO_ROUTING, queue
    return _uncross(current, event, asset_id, price, ended, allotted, policy, rates, queue, before)


def _held_auction(
    state: ExecutionPipelineState, asset_id: str, held: AuctionReopening
) -> ExecutionPipelineState:
    """``state`` recording ``held`` as ``asset_id``'s last reopening auction."""

    execution = state.execution
    return evolve(
        state, execution=evolve(execution, reopened=execution.reopened.set(asset_id, held))
    )


def _computed_uncross(
    state: ExecutionPipelineState,
    event: MarketEvent,
    asset_id: str,
    halt: TradingHalt,
    ended: float,
) -> tuple[Decimal | None, Decimal | None, Decimal | None, dict[str, Decimal], str]:
    """The auction's price, matched volume, imbalance and the run's allotments (FUT-033).

    From the book the venue published for this halt -- its interest at each
    price and at market -- and the run's own orders that waited for the
    auction: each market order, and each limit order. The price is the one, of
    every price stated, that matches the most volume; then the smallest
    imbalance; then the declared tie-break. Nothing crosses with no book
    published, with no volume matched, or with a tie the declared rule cannot
    break. Only the run's own orders are allotted fills: by price, then -- at
    the marginal price on the side with more interest -- by the declared
    priority against the published interest there, in the instrument's trading
    step, the remainder unfilled.
    """

    ctx = ACCOUNTING_CONTEXT
    controls = _controls(state)
    assert controls is not None and halt.uncross is not None
    # Declared before the run (FUT-033) or delivered during it (FUT-043): one rule.
    book = published(
        controls.auction_book(asset_id, halt.start, event.timestamp),
        state.market.auctions.get(asset_id, ()),
        AuctionInterest,
        halt.start,
        event.timestamp,
    )
    if book is None:
        return None, None, None, {}, "The venue published no auction book for the halt."
    own = [
        order
        for order in (state.oms.orders.find(i) for i in state.oms.working_orders_for(asset_id))
        if _arrived_at(order) < ended
        and order.order_type in (OrderType.MARKET, OrderType.LIMIT)
        and _PACKAGE not in order.metadata
    ]
    zero = Decimal("0")

    def interest(price: Decimal) -> tuple[Decimal, Decimal]:
        demand = book.market_buy + sum((q for p, q in book.bids if p >= price), zero)
        supply = book.market_sell + sum((q for p, q in book.offers if p <= price), zero)
        for order in own:
            reaches = order.order_type is OrderType.MARKET or _within_limit(order, price)
            if not reaches:
                continue
            if order.side is OMSSide.BUY:
                demand += order.remaining_quantity
            else:
                supply += order.remaining_quantity
        return demand, supply

    prices = sorted({*book.prices, *(o.limit_price for o in own if o.limit_price is not None)})
    if not prices:
        return None, None, None, {}, "No price is stated in the auction, so it has none."
    ranked = []
    for price in prices:
        demand, supply = interest(price)
        ranked.append((min(demand, supply), abs(demand - supply), price, demand - supply))
    most = max(matched for matched, *_ in ranked)
    if most <= 0:
        return None, zero, None, {}, "The auction's interest does not cross."
    least = min(gap for matched, gap, *_ in ranked if matched == most)
    tied = [
        (price, signed) for matched, gap, price, signed in ranked if (matched, gap) == (most, least)
    ]
    rule = halt.uncross.tie_break
    if rule is AuctionTieBreak.HIGHEST:
        price, signed = tied[-1]
    elif rule is AuctionTieBreak.LOWEST:
        price, signed = tied[0]
    else:
        reference = controls.reference(asset_id, event.timestamp)
        if reference is None:
            return None, most, None, {}, "No reference price is in effect to break the tie by."
        price, signed = min(tied, key=lambda t: (abs(t[0] - reference.price), t[0]))
    allotted: dict[str, Decimal] = {}
    for side in (OMSSide.BUY, OMSSide.SELL):
        buying = side is OMSSide.BUY
        levels = sorted(book.bids if buying else book.offers, reverse=buying)
        mine = [o for o in own if o.side is side]
        # Tiers by price priority: at market first, then each limit from the
        # best, down to the clearing price.
        tiers: list[tuple[Decimal, list[OMSOrder]]] = [
            (book.market_buy if buying else book.market_sell,
             [o for o in mine if o.order_type is OrderType.MARKET]),
        ]  # fmt: skip
        limits = sorted(
            {o.limit_price for o in mine if o.limit_price is not None and _within_limit(o, price)}
            | {p for p, _ in levels if (p >= price if buying else p <= price)},
            reverse=buying,
        )
        for level in limits:
            tiers.append(
                (
                    sum((q for p, q in levels if p == level), zero),
                    [o for o in mine if o.order_type is OrderType.LIMIT and o.limit_price == level],
                )
            )
        left = most
        for published_quantity, orders in tiers:
            wanted = sum((o.remaining_quantity for o in orders), zero)
            standing = published_quantity + wanted
            if left >= standing:
                allotted.update((str(o.order_id.value), o.remaining_quantity) for o in orders)
                left -= standing
                continue
            if halt.uncross.priority is AuctionPriority.PUBLISHED_FIRST:
                share = max(zero, left - published_quantity)
                for order in orders:  # by time: the OMS keeps them in placement order
                    take = min(order.remaining_quantity, share)
                    take = _in_steps(state, asset_id, take)
                    allotted[str(order.order_id.value)] = take
                    share -= take
            else:
                for order in orders:
                    take = ctx.divide(ctx.multiply(order.remaining_quantity, left), standing)
                    allotted[str(order.order_id.value)] = _in_steps(state, asset_id, take)
            left = zero
            break
    return price, most, signed, allotted, ""


def _in_steps(state: ExecutionPipelineState, asset_id: str, quantity: Decimal) -> Decimal:
    """``quantity`` rounded down to what the instrument trades in: whole lots, or whole units."""

    step = _trading_step(state, asset_id, quantity)
    if step is None or quantity <= 0:
        return max(Decimal("0"), quantity)
    return ACCOUNTING_CONTEXT.multiply((quantity / step).to_integral_value(ROUND_FLOOR), step)


def _uncross(
    state: ExecutionPipelineState,
    event: MarketEvent,
    asset_id: str,
    price: Decimal,
    ended: float,
    allotted: Mapping[str, Decimal] | None,
    policy: FillPolicy,
    rates: FxRates,
    queue: QueueBook | None,
    before: MarketState,
) -> tuple[ExecutionPipelineState, _Routed, QueueBook | None]:
    """The reopening auction: every order that waited for it crosses at ``price``.

    In the order they were placed, each market order, and each limit order whose
    limit the price reaches, fills at the one price as a maker: under a computed
    uncross (FUT-033) exactly what it was ``allotted``; read from the print
    (FUT-027), as far as the run's fill policy gives it at this event. A market
    order's remainder is withdrawn, a limit order's rests on into continuous
    trading, and an order the price does not reach -- a limit beyond it, a stop
    not reached -- takes no part. Outside a band in force the auction does not
    cross at this event: every order rests, as through the halt (FUT-020,
    FUT-028). A queue model does not order an auction: it crosses by time
    (FUT-011).
    """

    if _venue_blocks(state, asset_id, event.timestamp, price):
        return state, _NO_ROUTING, queue
    current = state
    policy, book = _book_for(state, event, asset_id, policy)
    orders: list[OMSOrder] = []
    reports: list[ExecutionReport] = []
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    for order_id in state.oms.working_orders_for(asset_id):
        order = current.oms.orders.find(order_id)
        if _PACKAGE in order.metadata:
            continue  # a leg trades with its package, never in an auction alone (ADR-0062)
        if not _ready(order, event.timestamp) or _decided_at_close(state, order, event):
            # Still on its way to the market (ADR-0060), or decided as this bar
            # closed (V44-F27): it takes no part -- but one whose life ends
            # meanwhile expires, as at any event.
            if order.expire_at is not None and event.timestamp >= order.expire_at:
                current = _expire(current, order, event.timestamp)
                orders.append(current.oms.orders.find(order_id))
            continue
        late = _arrives_late(state, order, event, before)
        arriving = late and _on_first_turn(order)
        current, order = _first_turn(current, order, event.timestamp)
        if _arrived_at(order) >= ended:
            # Placed -- or, kept by its latency, arrived -- after the halt ended,
            # so it did not rest through it: its turn is continuous trading's, as
            # at any other event.
            if book is not None and _to_arrive(order):
                current, order, arriving = _reaching(current, order, event, late, arriving)
            current, new_reports, new_fills, new_trades = _work_order(
                current, order, event, policy, rates, arriving=arriving, late=late, book=book
            )
            orders.append(current.oms.orders.find(order_id))
            reports.extend(new_reports)
            fills.extend(new_fills)
            trades.extend(new_trades)
            continue
        market = order.order_type is OrderType.MARKET
        if not market and not (order.order_type is OrderType.LIMIT and _within_limit(order, price)):
            continue
        given = policy
        if allotted is not None:
            allot = min(allotted.get(str(order_id.value), Decimal("0")), order.remaining_quantity)
            if allot <= 0:
                if market:
                    current = _end_unfilled(current, order, event.timestamp)
                    orders.append(current.oms.orders.find(order_id))
                continue
            whole = allot == order.remaining_quantity
            given = StaticFill(FillStatus.FULL_FILL if whole else FillStatus.PARTIAL_FILL, allot)
        current, new_reports, new_fills, new_trades = _work_resting(
            current, order, event, given, rates, price=price, passive=True, one_shot=market
        )
        after = current.oms.orders.find(order_id)
        if queue is not None and not after.is_open:
            queue = queue.without(str(order_id.value))
        orders.append(after)
        reports.extend(new_reports)
        fills.extend(new_fills)
        trades.extend(new_trades)
    routed = _Routed(
        orders=tuple(orders),
        reports=tuple(reports),
        fills=tuple(fills),
        trades=tuple(trades),
    )
    return current, routed, queue


def _fill_working_orders(
    state: ExecutionPipelineState,
    event: MarketEvent,
    asset_id: str,
    policy: FillPolicy,
    rates: FxRates,
    queue: QueueBook | None,
    before: MarketState,
) -> tuple[ExecutionPipelineState, _Routed, QueueBook | None]:
    """Work the simulated orders left working in ``asset_id``, at ``event``.

    In the order they were placed, each gets its turn at what this event showed
    -- see :func:`_work_order`: a market order its one attempt, a resting order
    the fill the event's prices give it, or nothing. Under a queue model each
    resting limit order's position is advanced by the event first, from where
    it stood -- or, for an order that has not joined, from an unknown queue --
    and its turn fills only what that allows (FUT-011).

    ``before`` is the market as it stood before the event. At a bar that opened
    before an order was in the market, the order meets the bar's close alone
    (V44-F27, :func:`_missed_open`).

    In a run that walks the book (ADR-0086) each order meets the one its
    instrument displays, less what the orders before it took.
    """

    if state.config.fill_timing is FillTiming.NEXT_OPEN:
        # A package's leg has its turn at the slice's close, when the market
        # before this bar is no longer known (ADR-0062).
        state = _note_late_legs(state, event, asset_id, before)
    halt = _auction_due(state, event, asset_id) if _auctions_declared(state) else None
    if halt is not None and _shows_no_reopening(state, event, halt, before):
        # Its orders have continuous trading's turn at this bar, as at any other.
        assert halt.end is not None  # only an ended halt reopens
        unseen = "The first bar after the halt opened before it, so it shows no reopening print."
        reopening = AuctionReopening(halt.end, event.timestamp, reason=unseen)
        state, halt = _held_auction(state, asset_id, reopening), None
    if halt is not None:
        return _reopen(state, event, asset_id, halt, policy, rates, queue, before)
    if _outside_session(state, event, asset_id):
        # A pre- or post-market bar under NEXT_OPEN: the venue's orders are not in
        # its market, so none has a turn and no queue moves -- but what is due to
        # expire expires, as it would at any event (ADR-0060 section 2).
        return _expire_due(state, asset_id, event.timestamp, queue)
    current = state
    book = None
    if state.execution.walked is not None:
        policy, book = _book_for(state, event, asset_id, policy)
    observation = None if queue is None else _queue_observation(event)
    is_bar = isinstance(event, BarClosed)
    orders: list[OMSOrder] = []
    reports: list[ExecutionReport] = []
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    for order_id in state.oms.working_orders_for(asset_id):
        order = current.oms.orders.find(order_id)
        if _PACKAGE in order.metadata:
            # A leg is worked with its package, at a slice close (ADR-0062).
            continue
        if not _ready(order, event.timestamp) or _decided_at_close(state, order, event):
            # Still on its way to the market (ADR-0060), or decided as this bar
            # closed (V44-F27): no turn, no queue place -- but an order whose
            # life ends meanwhile expires, as at any event.
            if order.expire_at is not None and event.timestamp >= order.expire_at:
                current = _expire(current, order, event.timestamp)
                orders.append(current.oms.orders.find(order_id))
                if queue is not None:
                    queue = queue.without(str(order_id.value))
            continue
        # An order that got to the market within this bar meets its close alone:
        # at the first turn after its latency as an arriving order (ADR-0060), and
        # otherwise as the resting one it is (V44-F27).
        late = is_bar and _arrives_late(state, order, event, before)
        arriving = late and _on_first_turn(order)
        current, order = _first_turn(current, order, event.timestamp)
        if book is not None and _to_arrive(order):
            current, order, arriving = _reaching(current, order, event, late, arriving)
        if _fund_record(current, asset_id) is not None:
            # A fund's order deals in full at its NAV, whatever size it shows, and
            # its NAV is the price it published: no open is one (ADR-0076).
            current, new_reports, new_fills, new_trades = _work_order(
                current, order, event, _DEALT_IN_FULL, rates, arriving=True
            )
            orders.append(current.oms.orders.find(order_id))
            reports.extend(new_reports)
            fills.extend(new_fills)
            trades.extend(new_trades)
            continue
        turn = None
        key = ""
        if queue is not None and observation is not None:
            key = str(order_id.value)
            if _queued(order) and not arriving:
                held = queue.position_of(key)
                limit = order.limit_price
                assert limit is not None  # a queued order is a limit order
                position = held
                if position is None or position.limit_price != limit:
                    position = QueuePosition(limit, None)
                turn = advance_order(
                    queue.model,
                    key,
                    position,
                    order.side,
                    order.remaining_quantity,
                    _close_alone(event) if late else observation,
                )
                if turn.position != held:
                    queue = queue.placed(key, turn.position)
        current, new_reports, new_fills, new_trades = _work_order(
            current,
            order,
            event,
            policy,
            rates,
            arriving=arriving,
            late=late,
            queue_turn=turn,
            book=book,
        )
        after = current.oms.orders.find(order_id)
        if queue is not None and observation is not None:
            if not after.is_open:
                # Filled, expired or withdrawn: it leaves the queue with the book.
                queue = queue.without(key)
            elif turn is None and _queued(after) and not _to_arrive(after):
                # A stop-limit triggered at this event rests from here: it joins now.
                # So does an order that reached the market within this bar (ADR-0060),
                # or a displayed book (ADR-0086); one still to reach it does not rest.
                limit = after.limit_price
                assert limit is not None
                queue = queue.placed(
                    key,
                    join_order(
                        queue.model, key, after.side, limit, after.remaining_quantity, observation
                    ),
                )
        orders.append(after)
        reports.extend(new_reports)
        fills.extend(new_fills)
        trades.extend(new_trades)
    routed = _Routed(
        orders=tuple(orders), reports=tuple(reports), fills=tuple(fills), trades=tuple(trades)
    )
    return current, routed, queue


def _reaching(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    late: bool,
    arriving: bool,
) -> tuple[ExecutionPipelineState, OMSOrder, bool]:
    """``order``, still to meet a displayed book, at ``event``; and whether it arrives there.

    It does at every event but the bar whose open is its turn's price, under
    ``NEXT_OPEN``: it was in the market for the whole of that one, and what it
    does not fill there it rests with, having arrived (ADR-0086). One already
    ``arriving``, its latency having ended within the event's bar, is priced by
    that bar's close, whatever the book before it said.
    """

    if arriving or (not late and _opening(state, order, event) is not None):
        state, order = _arrival(state, order, False)
        return state, order, arriving
    return state, order, True


def _note_late_legs(
    state: ExecutionPipelineState, event: MarketEvent, asset_id: str, before: MarketState
) -> ExecutionPipelineState:
    """Record on each package leg working in ``asset_id`` that ``event``'s bar opened before it.

    Its package's turn at the slice's close then prices it at the bar's close,
    not at an open from before the package was decided (V44-F27).
    """

    if not isinstance(event, BarClosed):
        return state
    current = state
    for order_id in state.oms.working_orders_for(asset_id):
        order = current.oms.orders.find(order_id)
        if _PACKAGE in order.metadata and _arrives_late(state, order, event, before):
            missed = {_MISSED_OPEN: event.event_id}
            current = evolve(current, oms=OMSEngine.annotate(current.oms, order_id, missed))
    return current


def _close_alone(event: MarketEvent) -> QueueObservation:
    """What a bar that opened before an order was there shows that order's queue: its close."""

    assert isinstance(event, BarClosed)  # only a bar opens before an order is there
    return QueueObservation(event.timestamp, low=event.bar.close, high=event.bar.close)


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


def _queue_after_step(
    queue: QueueBook,
    state: ExecutionPipelineState,
    event: MarketEvent,
    update: tuple[str, Decimal] | None,
    resting_before: int,
) -> QueueBook:
    """``queue`` after a step: the orders it left resting in the event's asset joined.

    Each joins at this event -- the one it was placed at -- from what the
    event showed, which the strategy had seen before placing it. They are the
    asset's working orders after the ``resting_before`` that were working when
    the step began placing orders: the working orders of an asset are kept in
    the order they were placed. An order placed outside a market event of its
    asset -- by a timer, a slice or an observation -- has no event of its own
    to join at, and starts its first turn from an unknown queue instead. So does
    one still on its way to the market (``POST_LATENCY_EVENT``, ADR-0060), which
    joins at the bar its latency ended within when that is where it arrives. One
    still to meet a displayed book it is priced to take from rests nowhere yet: it
    joins where it meets one, with what it leaves (ADR-0086).

    Orders that end at their turn leave the book there
    (:func:`_fill_working_orders`); one ended otherwise -- a settlement, a
    split, an outcome a caller reports -- is never worked again, and leaves it
    when the driver next keeps only working orders (at a pause, and at the end).
    """

    if state.config.routing is not ExecutionRouting.SIMULATED or update is None:
        return queue
    if _working_count(state, update[0]) == resting_before:
        return queue  # the step placed nothing that rests in this asset
    placed = state.oms.working_orders_for(update[0])[resting_before:]
    observation: QueueObservation | None = None
    for order_id in placed:
        key = str(order_id.value)
        if queue.position_of(key) is not None:
            continue
        order = state.oms.orders.find(order_id)
        if not _queued(order) or not _ready(order, event.timestamp) or _to_arrive(order):
            continue
        limit = order.limit_price
        assert limit is not None  # a queued order is a limit order
        if observation is None:
            observation = _queue_observation(event)
        queue = queue.placed(
            key,
            join_order(queue.model, key, order.side, limit, order.remaining_quantity, observation),
        )
    return queue


def _working_count(state: ExecutionPipelineState, asset_id: str) -> int:
    """How many orders are working in ``asset_id``, without listing them."""

    working = state.oms.working_by_asset.get(asset_id)
    return 0 if working is None else len(working)
