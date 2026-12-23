"""Working orders: simulated fills, resting orders, stops and each order's turn.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import Decimal

from alphalab.common.evolve import evolve
from alphalab.common.order_terms import TimeInForce
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillPolicy
from alphalab.execution.queue import QueueTurn
from alphalab.execution.report import ExecutionReport
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderStatus, OrderType
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.common import _REST_TURNS, _REST_UNTIL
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
from alphalab.runtime._pipeline.values import (
    _available_quantity,
    _available_quote,
    _decide_fill,
    _whole_units,
)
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
) -> tuple[
    ExecutionPipelineState,
    tuple[ExecutionReport, ...],
    tuple[CoreFill, ...],
    tuple[CoreTrade, ...],
]:
    """Give a simulated order its one attempt at ``event``, and settle what it did.

    ``price`` is the price it executes against when that is not the event's
    market price -- a stop order triggered by a bar that gapped through it.
    """

    base = state.market_prices[order.asset_id] if price is None else price
    if _venue_blocks(state, order.asset_id, event.timestamp, base):
        # A stop reached at a price beyond the band trades nothing there (FUT-020).
        return state, (), (), ()
    decision = _decide_fill(policy, order, event, base, _whole_units(state))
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
        current = evolve(
            current,
            oms=_close_unfilled_order(current.oms, order, decision.status, event.timestamp),
        )
        current = _release_if_terminal(current, order.order_id, event.timestamp)

    current, fills, trades = _apply_reports(current, order, reports, rates)
    current = _after_turn(current, order, event.timestamp)
    return current, reports, fills, trades


def _after_turn(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """What a market turn leaves: withdrawn, unless the run rests remainders (ADR-0060).

    Under ``RestRemainder`` the first partial fill starts the remainder's rest,
    recorded on the order, and every later turn spends it. An immediate order
    is withdrawn after its first turn whatever the policy.
    """

    rest = state.config.remainder
    if rest is None or order.time_in_force in _IMMEDIATE:
        return _withdraw_partial_remainder(state, order, timestamp)
    current = state.oms.orders.find(order.order_id)
    if current.status is not OrderStatus.PARTIALLY_FILLED:
        return state
    if _resting(current):
        return _spend_turn(state, current, timestamp)
    if rest.events is not None:
        entry = {_REST_TURNS: str(rest.events)}
    else:
        assert rest.seconds is not None  # a RestRemainder states exactly one
        entry = {_REST_UNTIL: repr(timestamp + rest.seconds)}
    return evolve(state, oms=OMSEngine.annotate(state.oms, order.order_id, entry))


def _spend_turn(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> ExecutionPipelineState:
    """Spend one of a resting remainder's turns; withdraw it when its rest is over."""

    current = state.oms.orders.find(order.order_id)
    turns = current.metadata.get(_REST_TURNS)
    if turns is not None:
        left = int(turns) - 1
        if left <= 0:
            return _withdraw_partial_remainder(state, current, timestamp)
        return evolve(
            state, oms=OMSEngine.annotate(state.oms, current.order_id, {_REST_TURNS: str(left)})
        )
    return state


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
    allows to fill, when less than the queue cleared (FUT-011).
    """

    if _venue_blocks(state, order.asset_id, event.timestamp, price):
        # The price it would fill at is outside the band in force (FUT-020).
        current = _end_unfilled(state, order, event.timestamp) if one_shot else state
        return current, (), (), ()
    decision = _decide_fill(policy, order, event, price, _whole_units(state))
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
    )
    if not reports and decision.status in _NON_TRADING_STATUSES:
        current = evolve(
            current,
            oms=_close_unfilled_order(current.oms, order, decision.status, event.timestamp),
        )
        current = _release_if_terminal(current, order.order_id, event.timestamp)
    current, fills, trades = _apply_reports(current, order, reports, rates)
    if one_shot:
        current = _withdraw_partial_remainder(current, order, event.timestamp)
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
      has reached the front of the order's price level.
    """

    timestamp = event.timestamp
    terms = order.terms
    if order.expire_at is not None and timestamp >= order.expire_at:
        return _expire(state, order, timestamp), (), (), ()
    if state.config.remainder is not None and _rest_over(order, timestamp):
        # A remainder resting by seconds whose rest ended before this event:
        # withdrawn without a turn (ADR-0060).
        return _withdraw_partial_remainder(state, order, timestamp), (), (), ()
    market_price = state.market_prices[order.asset_id]
    one_shot = terms.is_immediate
    if _venue_blocks(state, order.asset_id, timestamp, market_price):
        # Halted, or the market outside the venue's band (FUT-020): nothing
        # trades at this event. The order rests -- a market order too, to its
        # next turn after -- unless it was to trade now or never.
        return (_end_unfilled(state, order, timestamp) if one_shot else state), (), (), ()

    if terms.is_auction:
        opening = order.time_in_force is TimeInForce.OPG
        over = arriving or (late and (opening or _arrived_at(order) >= timestamp))
        bar = None if over else _session_bar(event, order.asset_id)
        if bar is None:
            return state, (), (), ()
        price = bar.open if opening else bar.close
        if order.order_type is OrderType.LIMIT and not _within_limit(order, price):
            return _expire(state, order, timestamp), (), (), ()
        return _work_resting(
            state, order, event, policy, rates, price=price, passive=True, one_shot=True
        )

    if order.order_type is OrderType.MARKET:
        return _simulate_fill(
            state,
            order,
            event,
            policy,
            rates,
            price=None if arriving or late else _opening(state, order, event),
        )

    current = state
    execution_price: Decimal | None = None
    if order.order_type in (OrderType.STOP, OrderType.STOP_LIMIT) and order.triggered_at is None:
        reached = _stop_price_reached(order, event, market_price, price_alone=arriving or late)
        if reached is None:
            current = _end_unfilled(current, order, timestamp) if one_shot else current
            return current, (), (), ()
        if order.order_type is OrderType.STOP:
            return _simulate_fill(current, order, event, policy, rates, price=reached)
        current = evolve(current, oms=OMSEngine.trigger(current.oms, order.order_id, timestamp))
        order = current.oms.orders.find(order.order_id)
        # Triggered in this event: it meets the market as a limit order now.
        arriving, execution_price = True, reached

    if arriving:
        base = market_price if execution_price is None else execution_price
        if _within_limit(order, _taker_price(current, order, event, base)):
            return _work_resting(
                current, order, event, policy, rates, price=base, passive=False, one_shot=one_shot
            )
        current = _end_unfilled(current, order, timestamp) if one_shot else current
        return current, (), (), ()

    resting_price = _resting_fill_price(order, event, late=late)
    if queue_turn is not None and not queue_turn.may_fill:
        resting_price = None
    if resting_price is None:
        current = _end_unfilled(current, order, timestamp) if one_shot else current
        return current, (), (), ()
    return _work_resting(
        current,
        order,
        event,
        policy,
        rates,
        price=resting_price,
        passive=True,
        one_shot=one_shot,
        cap=None if queue_turn is None else queue_turn.eligible,
    )
