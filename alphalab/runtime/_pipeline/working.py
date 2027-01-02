"""Working orders: simulated fills, resting orders, stops and each order's turn.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from alphalab.common.evolve import evolve
from alphalab.common.order_terms import TimeInForce
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.engine import ExecutionEngine
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillDecision, FillPolicy, StaticFill
from alphalab.execution.queue import QueueReach, QueueTurn
from alphalab.execution.report import ExecutionReport
from alphalab.market.events import BarClosed, MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderStatus, OrderType
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.common import _NO_LATENCY, _REST_TURNS, _REST_UNTIL, _UNPAID
from alphalab.runtime._pipeline.displayed import (
    _arrival,
    _Book,
    _decision_of,
    _first,
    _has_taken,
    _held_from,
    _priced_within,
    _Taken,
    _taken_off,
    _takes,
    _walked,
)
from alphalab.runtime._pipeline.margin import _venue_blocks
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.reports import (
    _apply_reports,
    _close_unfilled_order,
    _execute_order,
    _instruction,
    _withdraw_partial_remainder,
)
from alphalab.runtime._pipeline.risk_checks import _release_if_terminal
from alphalab.runtime._pipeline.shared import _taken_already
from alphalab.runtime._pipeline.values import (
    _available_quantity,
    _available_quote,
    _decide_fill,
    _whole_units,
)
from alphalab.runtime._pipeline.venue_rules import _locked, _short_waits
from alphalab.runtime._pipeline.venues import (
    _IMMEDIATE,
    _NON_TRADING_STATUSES,
    _arrived_at,
    _kills,
    _latency_spent,
    _opening,
    _rest_over,
    _resting,
    _resting_fill_price,
    _session_bar,
    _simulator_for,
    _stop_price_reached,
    _within_limit,
    _within_queue,
)


def _simulate_fill(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    rates: FxRates,
    price: Decimal | None = None,
    *,
    there: MarketEvent | None = None,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """Give a simulated order its one attempt at ``event``, and settle what it did.

    ``price`` is the price it executes against when that is not the event's
    market price -- a stop order triggered by a bar that gapped through it. ``there`` is
    ``event`` for an order in the market from its start, and what a locked limit is judged
    by (ADR-0105).
    """

    base = state.market_prices[order.asset_id] if price is None else price
    if _venue_blocks(state, order.asset_id, event.timestamp, base):
        # A stop reached at a price beyond the band trades nothing there (FUT-020), and an
        # order that must trade at once has had its turn (v4.5, ADR-0105).
        if order.terms.is_immediate:
            state = _end_unfilled(state, order, event.timestamp)
        return state, (), (), ()
    if _locked(state, order.asset_id, order.side, event.timestamp, base, there) or _short_waits(
        state, order, event.timestamp
    ):
        return _waits(state, order, event.timestamp), (), (), ()
    taken = _taken_already(state, order.asset_id, order.side, event)
    decision = _decide_fill(policy, order, event, base, _whole_units(state), taken=taken)
    if _kills(order, decision):
        return _end_unfilled(state, order, event.timestamp), (), (), ()
    current, reports = _execute_order(
        state, order, decision, event, price=base, stamped_at_event=_latency_spent(state)
    )
    # A rejected, expired or unfilled execution produces no report. The order
    # never trades, so close it out of the OMS instead of leaving it open
    # forever awaiting a fill, and retire both ledgers it holds. The order is
    # terminal by the time _release_if_terminal is asked, which is what lets
    # that one function serve every terminal transition.
    if not reports and decision.status in _NON_TRADING_STATUSES:
        if decision.status is FillStatus.NO_FILL and _resting(order):
            # A resting remainder's turn that filled nothing: it counts against
            # the rest, and the remainder works on until its rest ends (ADR-0060).
            return _spend_turn(current, order, event.timestamp), (), (), ()
        if (
            decision.status is FillStatus.NO_FILL
            and taken > 0
            and state.config.remainder is not None
            and order.time_in_force not in _IMMEDIATE
        ):
            # There was something, and the run's other orders had it: all of this one is
            # left, and works on as what a partial fill leaves does (V45-F10).
            return _begin_rest(current, order, event.timestamp), (), (), ()
        current = evolve(
            current,
            oms=_close_unfilled_order(current.oms, order, decision.status, event.timestamp),
        )
        current = _release_if_terminal(current, order.order_id, event.timestamp)

    try:
        current, fills, trades = _apply_reports(current, order, reports, rates)
    except InsufficientFundsError as short:
        return _unpaid(state, order, event.timestamp, short), (), (), ()
    current = _after_turn(current, order, event.timestamp)
    return current, reports, fills, trades


def _waits(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """``order``, to take the market, at a turn its venue's rules give it nothing (ADR-0105).

    It waits, as through a halt, and spends no turn: at a locked limit until someone trades
    there, a short sale until its venue's price test lets it. A stop that was reached waits as
    the market order it became. One that must trade at once goes.
    """

    if order.terms.is_immediate:
        return _end_unfilled(state, order, timestamp)
    if order.order_type is OrderType.STOP and order.triggered_at is None:
        return evolve(state, oms=OMSEngine.trigger(state.oms, order.order_id, timestamp))
    return state


def _after_turn(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """What a market turn leaves: withdrawn, unless the run rests remainders (ADR-0060).

    Under ``RestRemainder`` the first partial fill starts the remainder's rest,
    recorded on the order, and every later turn spends it. A stop's was reached,
    so what is left of it is a market order's, with a turn at every event that
    follows wherever its price goes (V44-F29). An immediate order is withdrawn
    after its first turn whatever the policy.
    """

    rest = state.config.remainder
    if rest is None or order.time_in_force in _IMMEDIATE:
        return _withdraw_partial_remainder(state, order, timestamp)
    current = state.oms.orders.find(order.order_id)
    if current.status is not OrderStatus.PARTIALLY_FILLED:
        return state
    if _resting(current):
        return _spend_turn(state, current, timestamp)
    return _begin_rest(state, order, timestamp)


def _begin_rest(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """``order`` working on from here, for as long as the run rests a remainder (ADR-0060)."""

    rest = state.config.remainder
    assert rest is not None  # the caller asked
    if rest.events is not None:
        entry = {_REST_TURNS: str(rest.events)}
    else:
        assert rest.seconds is not None  # a RestRemainder states exactly one
        entry = {_REST_UNTIL: repr(timestamp + rest.seconds)}
    oms = OMSEngine.annotate(state.oms, order.order_id, entry)
    if order.order_type is OrderType.STOP:
        oms = OMSEngine.trigger(oms, order.order_id, timestamp)
    return evolve(state, oms=oms)


def _spend_turn(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """Spend one of a resting remainder's turns; withdraw it when its rest is over."""

    current = state.oms.orders.find(order.order_id)
    turns = current.metadata.get(_REST_TURNS)
    if turns is not None:
        left = int(turns) - 1
        if left <= 0:
            return _rest_ended(state, current, timestamp)
        return evolve(
            state, oms=OMSEngine.annotate(state.oms, current.order_id, {_REST_TURNS: str(left)})
        )
    return state


def _rest_ended(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """A remainder withdrawn, its rest over: what a partial fill left, or all of an order."""

    if state.oms.orders.find(order.order_id).filled_quantity == 0:
        return _end_unfilled(state, order, timestamp)
    return _withdraw_partial_remainder(state, order, timestamp)


def _unpaid(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float, short: Exception
) -> ExecutionPipelineState:
    """``order`` ended because the account has not the cash to pay for it (ADR-0118).

    ``state`` is the run before the fill, which did not happen: it was a model's of this
    run's, and nobody has bought anything. Until v4.5 the run stopped there. What a venue
    reports did happen, and is owed whatever the cash.
    """

    why = f"It came to more than the account can pay when it would have filled. {short}"
    noted = evolve(state, oms=OMSEngine.annotate(state.oms, order.order_id, {_UNPAID: why}))
    return _end_unfilled(noted, order, timestamp)


def _end_unfilled(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """Cancel an order that will not fill, and free what it held."""

    cancelled = evolve(state, oms=OMSEngine.cancel(state.oms, order.order_id, timestamp))
    return _release_if_terminal(cancelled, order.order_id, timestamp)


def _expire(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """Expire an order whose lifetime ended, and free what it held."""

    expired = evolve(state, oms=OMSEngine.expire(state.oms, order.order_id, timestamp))
    return _release_if_terminal(expired, order.order_id, timestamp)


def _taker_price(
    state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent, base: Decimal
) -> Decimal:
    """What taking the market at ``event`` would cost per unit, by its venue's cost model."""

    simulator = _simulator_for(state, order)
    bid, ask = _available_quote(event)
    context = simulator.context(
        _instruction(order, state),
        order.remaining_quantity,
        base,
        event.timestamp,
        bid,
        ask,
        _available_quantity(event, order.side),
    )
    return simulator.costs.fill_price(context, simulator.costs.quote(context))


def _auction_price(
    state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent, price: Decimal
) -> Decimal:
    """An auction's ``price`` as ``order`` has it: moved by its size, where the run says so."""

    simulator = _simulator_for(state, order)
    there = simulator.in_auctions
    if there is simulator:
        return price
    context = there.context(
        _instruction(order, state), order.remaining_quantity, price, event.timestamp,
        available_liquidity=_available_quantity(event, order.side), passive=True,
    )  # fmt: skip
    costs = there.passive_costs
    return costs.fill_price(context, costs.quote(context))


def _work_resting(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    rates: FxRates,
    *,
    price: Decimal,
    passive: bool,
    one_shot: bool,
    cap: Decimal | None = None,
    available: Decimal | None = None,
    there: MarketEvent | None = None,
    met: bool = False,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """Fill what the event offers a limit or auction order at ``price``.

    What does not fill goes on resting, unless the order is ``one_shot`` -- an
    immediate-or-cancel, fill-or-kill or auction order -- when it is cancelled.
    A decision to fill nothing is not a refusal of the order: a resting order
    that found no liquidity this event rests. ``cap`` is what a queue model
    allows to fill, when less than the queue cleared (FUT-011), and ``available``
    what recorded orders met the order with, where a model read them (ADR-0087).
    ``there`` is as in :func:`_simulate_fill`, and ``met`` says that who trades with the order
    is known -- displayed, allotted by an auction, or reckoned by a queue model -- so that a
    locked limit is not the answer (ADR-0105).
    """

    if _venue_blocks(state, order.asset_id, event.timestamp, price) or (
        not met and _locked(state, order.asset_id, order.side, event.timestamp, price, there)
    ):
        # The price it would fill at is outside the band in force (FUT-020), or at a limit
        # nobody trades at with its side: it rests there.
        current = _end_unfilled(state, order, event.timestamp) if one_shot else state
        return current, (), (), ()
    # What recorded orders met this one with is its own, and shared with no other.
    taken = (
        _taken_already(state, order.asset_id, order.side, event)
        if available is None
        else Decimal("0")
    )
    decision = _decide_fill(policy, order, event, price, _whole_units(state), available, taken)
    if cap is not None:
        decision = _within_queue(decision, order, cap, _whole_units(state))
    if _kills(order, decision):
        return _end_unfilled(state, order, event.timestamp), (), (), ()
    if decision.status is FillStatus.NO_FILL:
        current = _end_unfilled(state, order, event.timestamp) if one_shot else state
        return current, (), (), ()
    current, reports = _execute_order(
        state,
        order,
        decision,
        event,
        price=price,
        passive=passive,
        stamped_at_event=_latency_spent(state),
        available=available,
    )
    if not reports and decision.status in _NON_TRADING_STATUSES:
        current = evolve(
            current,
            oms=_close_unfilled_order(current.oms, order, decision.status, event.timestamp),
        )
        current = _release_if_terminal(current, order.order_id, event.timestamp)
    try:
        current, fills, trades = _apply_reports(current, order, reports, rates)
    except InsufficientFundsError as short:
        return _unpaid(state, order, event.timestamp, short), (), (), ()
    if one_shot:
        current = _withdraw_partial_remainder(current, order, event.timestamp)
    return current, reports, fills, trades


def _fill_taken(
    state: ExecutionPipelineState,
    order: OMSOrder,
    at: float,
    book: _Book,
    taken: _Taken,
    rates: FxRates,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """``order`` executed at each price it takes of ``book``, and what it took kept (ADR-0086)."""

    current, reports = _levels_executed(state, order, at, book, taken)
    current, fills, trades = _apply_reports(current, order, reports, rates)
    return current, reports, fills, trades


def _levels_executed(
    state: ExecutionPipelineState, order: OMSOrder, at: float, book: _Book, taken: _Taken
) -> tuple[ExecutionPipelineState, tuple[ExecutionReport, ...]]:
    """An execution at each price ``order`` takes of ``book``, not yet booked."""

    simulator = _simulator_for(state, order)
    if _latency_spent(state):
        simulator = replace(simulator, latency_model=_NO_LATENCY)
    reference = book.reference
    assert reference is not None  # the book displays the prices taken
    bid, ask = book.best
    before = len(state.execution.history)
    execution = ExecutionEngine.simulate_levels(
        state.execution, simulator, _instruction(order, state), taken, reference, at, bid, ask
    )
    current = _taken_off(evolve(state, execution=execution), order.asset_id, order.side, taken)
    return current, execution.history[before:]


def _offered(
    state: ExecutionPipelineState, order: OMSOrder, at: float, policy: FillPolicy, book: _Book
) -> tuple[FillDecision, _Taken]:
    """What an order taking from ``book`` gets of it, each price within its limit costs included."""

    decision, taken = _walked(state, order, at, policy, book)
    if not taken:
        return decision, taken
    if order.limit_price is not None:
        simulator, instruction = _simulator_for(state, order), _instruction(order, state)
        taken = _priced_within(simulator, instruction, order, at, book, taken)
    return _decision_of(taken, order), taken


def _take(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    book: _Book,
    rates: FxRates,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """Have ``order`` take from the standing ``book``, an execution at each price (ADR-0086).

    What a market order leaves is withdrawn or rests as the run's remainder
    policy says, as at any attempt; what a limit order leaves goes on resting,
    unless it was to trade now or never.
    """

    timestamp = event.timestamp
    limited = order.limit_price is not None
    decision, taken = _offered(state, order, timestamp, policy, book)
    if _kills(order, decision):
        return _end_unfilled(state, order, timestamp), (), (), ()
    if not taken:
        if decision.status is FillStatus.NO_FILL:
            if limited:
                one_shot = order.time_in_force in _IMMEDIATE
                rested = _end_unfilled(state, order, timestamp) if one_shot else state
                return rested, (), (), ()
            if _resting(order):
                return _spend_turn(state, order, timestamp), (), (), ()
        closed = evolve(
            state, oms=_close_unfilled_order(state.oms, order, decision.status, timestamp)
        )
        return _release_if_terminal(closed, order.order_id, timestamp), (), (), ()
    try:
        current, reports, fills, trades = _fill_taken(state, order, timestamp, book, taken, rates)
    except InsufficientFundsError as short:
        return _unpaid(state, order, timestamp, short), (), (), ()
    if not limited:
        current = _after_turn(current, order, timestamp)
    elif order.time_in_force in _IMMEDIATE:
        current = _withdraw_partial_remainder(current, order, timestamp)
    return current, reports, fills, trades


def _reach_book(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    book: _Book,
    rates: FxRates,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """A limit order's arrival at a book it may take from (ADR-0086).

    It takes what the book offers within its limit, and rests with what is left.
    While no displayed book stands, one priced to take waits for the next, and
    is recorded as still to meet it.
    """

    if book.stands:
        current, arrived = _arrival(state, order, False)
        return _take(current, arrived, event, policy, book, rates)
    if _takes(state, order, book):
        state, _ = _arrival(state, order, True)
    return state, (), (), ()


def _shown_to(
    state: ExecutionPipelineState,
    order: OMSOrder,
    at: float,
    policy: FillPolicy,
    book: _Book,
    limit: Decimal,
) -> tuple[StaticFill, _Taken]:
    """The policy's answer for a resting order the prices displayed reach, and those prices."""

    decision, taken = _walked(state, order, at, policy, book, limit)
    if taken:
        decision = _decision_of(taken, order)
    return StaticFill(decision.status, decision.quantity), taken


def _reached_by_book(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    book: _Book,
    rates: FxRates,
    *,
    one_shot: bool,
    cap: Decimal | None,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """A resting limit order's fill by the prices ``event`` displays at or through its limit.

    One fill at its own limit, as a maker, for as much as those prices display
    and the run has not taken of them (ADR-0086): who shows them would have met
    this order first. ``cap`` is what a queue model allows, as in
    :func:`_work_resting`.
    """

    limit = order.limit_price
    assert limit is not None  # a limit order names its limit
    given, taken = _shown_to(state, order, event.timestamp, policy, book, limit)
    current, reports, fills, trades = _work_resting(
        state,
        order,
        event,
        given,
        rates,
        price=limit,
        passive=True,
        one_shot=one_shot,
        cap=cap,
        met=True,
    )
    if reports:
        filled = reports[0].fill_quantity  # one fill, at one price
        current = _taken_off(current, order.asset_id, order.side, _first(taken, filled))
    return current, reports, fills, trades


def _work_order(
    state: ExecutionPipelineState,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    rates: FxRates,
    *,
    arriving: bool,
    late: bool = False,
    queue_turn: QueueTurn | None = None,
    book: _Book | None = None,
    opening: bool = False,
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """One simulated order's turn at ``event`` (ledger EXE-003).

    ``arriving`` is the order's first turn, at the event it was placed on -- or,
    kept from the market by its latency, at the intraday bar it reached the
    market within (ADR-0060); it sees only that event's price, since everything
    else the event shows -- a bar's open and range -- happened before the order
    was there. ``late`` is a turn at a bar that opened before the order was
    there: it too meets that bar's close alone, and rests as it did (V44-F27).
    The rules:

    * **Expired** -- a good-til-date or day order at or past ``expire_at`` --
      expires before anything else is considered.
    * **Market** orders have their one attempt, as every order did before v3.11;
      what does not fill is withdrawn, and fill-or-kill fills all or nothing.
    * **Auction** orders wait for their asset's next daily bar and fill at its
      open (``OPG``) or close (``CLS``) -- a limit-on-open or -close only within
      its limit -- or expire unfilled. Not at the bar they were placed on, nor
      at the open of one that opened before them: those auctions are over.
    * **Stop** orders wait until the market reaches the stop, then have one
      market attempt at the price that reached it. A **stop-limit** order is
      marked triggered and works from then as a limit order.
    * **Limit** orders meeting the market take it if the run's cost model
      prices taking it within the limit; otherwise, and afterwards, they rest,
      and fill at their limit -- or at a bar's better open -- when the market
      trades through it, as a maker: no spread, slippage or impact. What does
      not fill rests on; an immediate-or-cancel or fill-or-kill order is
      cancelled after its first turn instead. Under a queue model
      (``queue_turn``, FUT-011) a resting turn fills only what the model says
      has reached the front of the order's price level -- at the limit, whatever
      prices the event shows, when the model says that recorded orders met it
      (:attr:`~alphalab.execution.queue.QueueTurn.reach`, ADR-0087).

    ``book`` is the one the order's instrument displays, in a run whose fill
    policy walks it (ADR-0086). An order that takes liquidity at the event's own
    instant then takes the prices it displays rather than the event's one, and
    waits while it does not stand; a resting order it reaches is filled for what
    it displays there. What an order gets from inside a bar it was there for is
    the bar's one price, book or none.

    ``opening`` is the first turn of a limit order that was to take, at a bar it was in
    the market for: it takes at the open when that is within its limit, costs included,
    and rests through the bar when it is not -- or goes, if it must trade at once
    (V44-F58).
    """

    timestamp = event.timestamp
    terms = order.terms
    if order.expire_at is not None and timestamp >= order.expire_at:
        return _expire(state, order, timestamp), (), (), ()
    if state.config.remainder is not None and _rest_over(order, timestamp):
        # A remainder resting by seconds whose rest ended before this event:
        # withdrawn without a turn (ADR-0060).
        return _rest_ended(state, order, timestamp), (), (), ()
    market_price = state.market_prices[order.asset_id]
    one_shot = terms.is_immediate
    if _venue_blocks(state, order.asset_id, timestamp, market_price):
        # Halted, or the market outside the venue's band (FUT-020): nothing
        # trades at this event. The order rests -- a market order too, to its
        # next turn after -- unless it was to trade now or never. A limit order
        # still to meet a market that trades takes or rests there as this one
        # leaves it (V44-F58).
        if one_shot:
            state = _end_unfilled(state, order, timestamp)
        elif arriving or opening:
            state, _ = _held_from(state, order, event)
        return state, (), (), ()

    if terms.is_auction:
        at_open = order.time_in_force is TimeInForce.OPG
        over = arriving or (late and (at_open or _arrived_at(order) >= timestamp))
        bar = None if over else _session_bar(event, order.asset_id)
        if bar is None:
            return state, (), (), ()
        price = bar.open if at_open else bar.close
        if order.order_type is OrderType.LIMIT and not _within_limit(
            order, _auction_price(state, order, event, price)
        ):
            return _expire(state, order, timestamp), (), (), ()
        return _work_resting(
            state, order, event, policy, rates, price=price, passive=True, one_shot=True
        )

    kind = order.order_type
    if kind is OrderType.MARKET or (kind is OrderType.STOP and order.triggered_at is not None):
        # A stop once triggered is a market order: one whose remainder rests, or
        # one that found no displayed book standing when it was reached.
        opened = None if arriving or late else _opening(state, order, event)
        if book is None or opened is not None:
            there = None if arriving or late else event
            return _simulate_fill(state, order, event, policy, rates, price=opened, there=there)
        if not book.stands:
            return state, (), (), ()
        if _short_waits(state, order, timestamp):
            return _waits(state, order, timestamp), (), (), ()
        return _take(state, order, event, policy, book, rates)

    current = state
    execution_price: Decimal | None = None
    if kind in (OrderType.STOP, OrderType.STOP_LIMIT) and order.triggered_at is None:
        reached = _stop_price_reached(order, event, market_price, price_alone=arriving or late)
        if reached is None:
            current = _end_unfilled(current, order, timestamp) if one_shot else current
            return current, (), (), ()
        if not (arriving or late) and isinstance(event, BarClosed):
            book = None  # reached inside a bar: at the price that reached it, not the book's
        if kind is OrderType.STOP:
            if book is None:
                there = None if arriving or late else event
                return _simulate_fill(
                    current, order, event, policy, rates, price=reached, there=there
                )
            if book.stands:
                if _short_waits(current, order, timestamp):
                    return _waits(current, order, timestamp), (), (), ()
                return _take(current, order, event, policy, book, rates)
        current = evolve(current, oms=OMSEngine.trigger(current.oms, order.order_id, timestamp))
        if kind is OrderType.STOP:
            return current, (), (), ()
        order = current.oms.orders.find(order.order_id)
        # Triggered in this event: it meets the market as a limit order now.
        arriving, execution_price = True, reached

    if arriving:
        if _short_waits(current, order, timestamp):
            return _held_short(current, order, event), (), (), ()
        current, order = _has_taken(current, order)
        if book is not None:
            return _reach_book(current, order, event, policy, book, rates)
        base = market_price if execution_price is None else execution_price
        if _within_limit(order, _taker_price(current, order, event, base)):
            return _work_resting(
                current, order, event, policy, rates, price=base, passive=False, one_shot=one_shot
            )
        current = _end_unfilled(current, order, timestamp) if one_shot else current
        return current, (), (), ()

    if opening:
        assert isinstance(event, BarClosed)  # only a bar opens
        current, order = _has_taken(current, order)
        opened = event.bar.open
        if _within_limit(order, _taker_price(current, order, event, opened)):
            if _short_waits(current, order, timestamp):
                return _held_short(current, order, event), (), (), ()
            return _work_resting(
                current, order, event, policy, rates, price=opened, passive=False,
                one_shot=one_shot, there=event,
            )  # fmt: skip
        if one_shot:
            return _end_unfilled(current, order, timestamp), (), (), ()

    reach = None if queue_turn is None else queue_turn.reach
    if queue_turn is not None and not queue_turn.may_fill:
        resting_price = None
    elif reach is not None:
        resting_price = order.limit_price
    else:
        resting_price = _resting_fill_price(order, event, late=late)
    if resting_price is None:
        current = _end_unfilled(current, order, timestamp) if one_shot else current
        return current, (), (), ()
    cap = None if queue_turn is None else queue_turn.eligible
    if book is not None and book.now and reach is not QueueReach.TRADED:
        # What traded with a recorded order is not displayed: it is not the book's.
        return _reached_by_book(
            current, order, event, policy, book, rates, one_shot=one_shot, cap=cap
        )
    return _work_resting(
        current,
        order,
        event,
        policy,
        rates,
        price=resting_price,
        passive=True,
        one_shot=one_shot,
        cap=cap,
        available=None if reach is None else cap,
        there=None if late else event,
        met=queue_turn is not None,
    )


def _held_short(
    state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent
) -> ExecutionPipelineState:
    """A short sale's limit order at a turn its venue lets it take nothing (ADR-0105).

    Priced to take, it is still to, at its next turn; priced to rest, it rests from here. One
    that must trade at once goes.
    """

    if order.terms.is_immediate:
        return _end_unfilled(state, order, event.timestamp)
    return _held_from(state, order, event)[0]
