"""Cancels, instructions and amendments a strategy requests, and their refusals.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from uuid import UUID

from alphalab.allocation.ceilings import adding_exposure
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import AllocationEvent, AllocationRejected, BudgetExceeded
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.execution.feedback import OrderNews, VenueAsk
from alphalab.execution.policy import FillPolicy
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.capital import _capital_requested
from alphalab.runtime._pipeline.common import (
    _ATTRIBUTION_QUANTUM,
    _NO_ROUTING,
    _NOT_ORDERS,
    _PACKAGE,
    _asked_by,
    _Routed,
    _with_unsent,
)
from alphalab.runtime._pipeline.economics import _working_shares
from alphalab.runtime._pipeline.margin import _forced_target
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.packages import _for_orders, _packages_requested
from alphalab.runtime._pipeline.risk_checks import _committed_positions
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.events import AmendRefused, CancelRefused, Intent, IntentKind


def _cancels_requested(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], timestamp: float
) -> tuple[ExecutionPipelineState, _Routed]:
    """Withdraw what each cancel instruction names, before the batch's orders are placed.

    A cancel withdraws every order working in its instrument that the asking
    strategy alone contributed to -- read off the OMS's working orders and the
    allocation's contributions -- and frees what each held. An order netted
    with another strategy's, and one an execution plan works, are left working,
    each recorded as a :class:`~alphalab.strategy.events.CancelRefused` and told to
    the strategy that asked. One held at a venue is asked for (v4.4, ADR-0098): the
    session sends the cancel, and the order works on, and holds what it holds, until
    the venue says it is withdrawn. A run whose strategies ask for no cancel takes one
    test per intent.
    """

    # any() over the intents, in order, without a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.kind is IntentKind.CANCEL:
            break
    else:
        return state, _NO_ROUTING
    current = state
    refused: list[OrderNews] = []
    for intent in intents:
        if intent.kind is not IntentKind.CANCEL:
            continue
        sid, asset_id = intent.strategy_id, intent.instrument
        for order_id in tuple(current.oms.working_orders_for(asset_id)):
            contributions = AllocationEngine.contributions_for(
                current.allocation, str(order_id.value)
            )
            ours = bool(contributions) and all(c.strategy_id == sid for c in contributions)
            why = ""
            if not ours:
                if not any(c.strategy_id == sid for c in contributions):
                    continue
                why = (
                    "The order is netted with another strategy's, and withdrawing it would "
                    "withdraw theirs."
                )
            elif _PACKAGE in current.oms.orders.find(order_id).metadata:
                why = (
                    "The order is a leg of a package, whose legs are worked and withdrawn only "
                    "together (ADR-0062)."
                )
            elif current.config.routing is ExecutionRouting.EXTERNAL:
                current = _asked(current, VenueAsk(str(order_id.value), sid, timestamp))
                continue
            elif current.config.routing is ExecutionRouting.ALGORITHMIC:
                why = (
                    "The order is a parent an execution plan works; withdrawing it is not modelled."
                )
            if why:
                current, kept = _refuse_cancel(current, intent, order_id, timestamp, why)
                refused.append(kept)
                continue
            current = _end_unfilled(current, current.oms.orders.find(order_id), timestamp)
    return current, _Routed(refused=tuple(refused)) if refused else _NO_ROUTING


def _asked(state: ExecutionPipelineState, ask: VenueAsk) -> ExecutionPipelineState:
    """``state`` with ``ask`` to be sent to its order's venue, in place of any before it.

    A strategy that has asked for an order to be withdrawn has nothing left to change
    in it, so a cancel stands whatever is asked after.
    """

    unsent = state.execution.unsent
    waiting = next((each for each in unsent if each.order_id == ask.order_id), None)
    if waiting is not None and waiting.cancels:
        return state
    return _with_unsent(state, (*(each for each in unsent if each is not waiting), ask))


def _instructs(intents: tuple[Intent, ...]) -> bool:
    """Whether any of ``intents`` is an instruction rather than an order.

    A cancel, an amend, a package, a member's capital, an exercise or an election:
    what :func:`_instructions_requested` carries out or sets aside. For a batch with
    none it cancels, amends and packages nothing and passes the batch on, so a
    caller may skip it (v4.3, WS-15, TD-145). Asked with a loop that stops at
    the first, in order.
    """

    for intent in intents:
        if intent.kind in _NOT_ORDERS:
            break
    else:
        return False
    return True


def _instructions_requested(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    timestamp: float,
    *,
    event: MarketEvent | None,
    policy: FillPolicy,
    rates: FxRates,
    rest: bool = False,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], _Routed]:
    """Carry out the batch's instructions before its orders: the intents left to size, and routing.

    Capital first, so everything after is sized at what it sets (ADR-0096); then
    cancels, then amends -- each replacement placed atomically, before the
    batch's own orders (FUT-031) -- then packages, each placed whole or refused
    whole (ADR-0062).
    """

    current = _capital_requested(state, intents, timestamp)
    current, kept = _cancels_requested(current, intents, timestamp)
    current, routed = _amends_requested(
        current, intents, timestamp, event=event, policy=policy, rates=rates, rest=rest
    )
    routed = kept.then(routed)
    for intent in intents:
        if intent.kind is IntentKind.PACKAGE:
            # Only a batch holding a package pays for the packages' intake.
            current, packaged = _packages_requested(
                current, intents, timestamp, event=event, rest=rest, rates=rates
            )
            routed = routed.then(packaged)
            break
    return current, _for_orders(intents), routed


def _amends_requested(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    timestamp: float,
    *,
    event: MarketEvent | None,
    policy: FillPolicy,
    rates: FxRates,
    rest: bool,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Amend what each amend instruction names (FUT-029), each atomically (FUT-031).

    An amend applies to the one order working in its instrument that the asking
    strategy alone contributed to, under simulated routing; it keeps the order's
    type and time in force. A reduction at the same prices is made in place --
    the OMS replaces the order's quantity, its contribution and its reservations
    shrink, and it keeps its id and so its queue priority. Any other amend --
    more quantity, another limit or stop -- is prepared and committed: its
    replacement is allocated and routed against the book with the order
    withdrawn, through allocation, risk and the OMS like any order, at the back
    of its queue, and only if the replacement is placed is that book kept. If
    allocation, risk or routing refuses the replacement, the book is as it was
    -- the order working, its reservations held -- and the amend is recorded as
    an :class:`~alphalab.strategy.events.AmendRefused` naming why, which the strategy is
    told. With no market event yet to route at, a replacement is refused the same way.

    An order held at a venue is asked for (v4.4, ADR-0098). What would be placed anew
    here is judged here just so, and then the venue is asked to change the order it
    has: the book changes when it has. A venue is asked for a quantity and a limit, so
    a stop is not amended there.
    """

    # any() over the intents, in order, without a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.kind is IntentKind.AMEND:
            break
    else:
        return state, _NO_ROUTING
    current, routed = state, _NO_ROUTING
    for intent in intents:
        if intent.kind is not IntentKind.AMEND:
            continue
        refusal, order = _amendable(current, intent)
        if refusal is not None or order is None:
            current, said = _refuse_amend(current, intent, timestamp, refusal or "")
            routed = routed.then(said)
            continue
        terms = intent.terms
        reduced = intent.target < order.remaining_quantity
        same_prices = (
            terms.limit_price == order.limit_price and terms.stop_price == order.stop_price
        )
        if same_prices and intent.target == order.remaining_quantity:
            continue  # nothing to change
        held_there = current.config.routing is ExecutionRouting.EXTERNAL
        if held_there and terms.stop_price != order.stop_price:
            current, said = _refuse_amend(
                current, intent, timestamp,
                "The order is held at the venue, which is asked for a quantity and a limit and "
                "not for another stop; cancel it and place one.",
            )  # fmt: skip
            routed = routed.then(said)
            continue
        if same_prices and reduced:
            if held_there:
                current = _asked(current, _amendment(order, intent, intent.target, timestamp))
            else:
                current = _reduce_in_place(current, order, intent.target, timestamp)
            continue
        if event is None:
            current, said = _refuse_amend(
                current, intent, timestamp,
                "No market event has priced the instrument yet, so the replacement cannot be "
                "judged; the order is kept working.",
            )  # fmt: skip
            routed = routed.then(said)
            continue
        current, placed = _replace_atomically(
            current, intent, order, event, policy, rates, timestamp, rest=rest
        )
        routed = routed.then(placed)
    return current, routed


def _replace_atomically(
    state: ExecutionPipelineState,
    intent: Intent,
    order: OMSOrder,
    event: MarketEvent,
    policy: FillPolicy,
    rates: FxRates,
    timestamp: float,
    *,
    rest: bool,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Prepare ``order``'s replacement against the book without it; commit only if placed."""

    trial = _end_unfilled(state, order, timestamp)
    mark = len(trial.allocation.events)
    sign = Decimal("1") if order.side is OMSSide.BUY else Decimal("-1")
    share = AllocationEngine.strategy_position(trial.allocation, intent.strategy_id, order.asset_id)
    replacement = Intent(
        intent.strategy_id,
        intent.instrument,
        # A target naming the position and the strategy's other working orders,
        # so the order is exactly the quantity asked, never read through the
        # run's sizing model (as ACC-016's forced trades).
        _forced_target(
            trial,
            intent.strategy_id,
            order.asset_id,
            share,
            ACCOUNTING_CONTEXT.multiply(sign, intent.target),
        ),
        timestamp=timestamp,
        kind=IntentKind.TARGET_QUANTITY,
        terms=intent.terms,
        metadata={"amends": str(order.order_id.value)},
    )
    allocation, requests, _ = _allocate(
        trial, (replacement,), trial.market_prices, rates, timestamp
    )
    trial = evolve(trial, allocation=allocation)
    trial, placed = _route_requests(
        trial, event, (replacement,), requests, policy, rates, rest=rest,
        at=timestamp if rest else None,
    )  # fmt: skip
    judged = allocation.events[mark:]
    if placed.orders and trial.config.routing is ExecutionRouting.EXTERNAL:
        # What it would be is acceptable; the order the venue has is asked to become it.
        (accepted,) = placed.orders
        kept = _judged(state, trial, judged)
        ask = _amendment(order, intent, accepted.quantity, timestamp)
        return _asked(kept, ask), _Routed(decisions=placed.decisions)
    if placed.orders:
        return trial, placed
    why = "; ".join(
        (
            *(e.reason for e in judged if isinstance(e, (AllocationRejected, BudgetExceeded))),
            *(reason for _, reason in placed.dropped),
        )
    )
    # The book is as it was. What judged the replacement stays on the record --
    # allocation's and risk's decisions, an unpriced asset -- and the strategy is told
    # once: of the replacement, where that was a request and was refused as one, and of
    # its amendment where there was never a request (ADR-0098).
    kept, said = _refuse_amend(
        _judged(state, trial, judged),
        intent,
        timestamp,
        f"The replacement was refused ({why or 'allocation sized no order from it'}); "
        "the order is kept working as it was.",
    )
    refused = _Routed(
        decisions=placed.decisions,
        unpriced=placed.unpriced,
        refusals=placed.refusals,
        dropped=placed.dropped,
    )
    return kept, refused if placed.dropped else refused.then(said)


def _judged(
    state: ExecutionPipelineState, trial: ExecutionPipelineState, judged: Sequence[AllocationEvent]
) -> ExecutionPipelineState:
    """``state`` with nothing of ``trial`` but what judged it: the book is as it was."""

    return evolve(
        state,
        allocation=evolve(state.allocation, events=state.allocation.events.extend(judged)),
        risk=trial.risk,
        unpriced_assets=trial.unpriced_assets,
    )


def _amendment(order: OMSOrder, intent: Intent, remaining: Decimal, timestamp: float) -> VenueAsk:
    """What a venue is asked for so that ``remaining`` of ``order`` works at ``intent``'s limit."""

    return VenueAsk(
        str(order.order_id.value),
        intent.strategy_id,
        timestamp,
        ACCOUNTING_CONTEXT.add(order.filled_quantity, remaining),
        intent.terms.limit_price,
    )


def _amendable(state: ExecutionPipelineState, intent: Intent) -> tuple[str | None, OMSOrder | None]:
    """The one order ``intent`` amends, or why it cannot be amended."""

    if state.config.routing is ExecutionRouting.ALGORITHMIC:
        return "The order is a parent an execution plan works; amending it is not modelled.", None
    own: list[OMSOrder] = []
    for order_id in state.oms.working_orders_for(intent.instrument):
        contributions = AllocationEngine.contributions_for(state.allocation, str(order_id.value))
        if not any(c.strategy_id == intent.strategy_id for c in contributions):
            continue
        if not all(c.strategy_id == intent.strategy_id for c in contributions):
            return (
                "The order is netted with another strategy's, and amending it would amend theirs.",
                None,
            )
        if _PACKAGE in state.oms.orders.find(order_id).metadata:
            return (
                "The order is a leg of a package, whose legs are worked and amended only "
                "together (ADR-0062).",
                None,
            )
        own.append(state.oms.orders.find(order_id))
    if len(own) != 1:
        return (
            f"An amend names the one order the strategy has working in the instrument, and it "
            f"has {len(own)}.",
            None,
        )
    (order,) = own
    terms = intent.terms
    if terms.order_type is not order.order_type or terms.time_in_force is not order.time_in_force:
        return (
            f"An amend keeps the order's type and time in force ({order.order_type.name}, "
            f"{order.time_in_force.name}); place a new order for other terms.",
            None,
        )
    if order.order_type is OrderType.MARKET:
        return "A market order has no price to amend; it trades at its next turn.", None
    return None, order


def _reduce_in_place(
    state: ExecutionPipelineState, order: OMSOrder, remaining: Decimal, timestamp: float
) -> ExecutionPipelineState:
    """``order`` with ``remaining`` left working, its id and its queue place kept (FUT-029)."""

    total = ACCOUNTING_CONTEXT.add(order.filled_quantity, remaining)
    return _resized(state, order, total, timestamp)


def _resized(
    state: ExecutionPipelineState,
    order: OMSOrder,
    total: Decimal,
    timestamp: float,
    limit_price: Decimal | None = None,
    unit: Decimal | None = None,
) -> ExecutionPipelineState:
    """``order`` for ``total`` in all, what has filled included, its id and its place kept.

    What it holds moves with what it may still add (FUT-036): the account's
    reservation by the exposure the order adds to the account's committed
    position, and a ceilinged strategy's by what it adds to the strategy's --
    each the share of what it held that the order still adds, so one that only
    reduces a position holds nothing, and the reservations are the ones its
    allocation would have made for the order it now is. A smaller order reserves
    nothing anew, and nothing is released twice: what is released is freed now,
    and what is kept is released at the order's end as before.

    A larger one is only ever its venue's doing (ADR-0098), and holds the same share
    of more: at ``unit``, what one is worth in the budget's currency, where it held
    nothing and now adds.
    """

    ctx = ACCOUNTING_CONTEXT
    order_id = str(order.order_id.value)
    oms = OMSEngine.replace(state.oms, order.order_id, total, timestamp, limit_price)
    allocation = state.allocation
    asked = AllocationEngine.contributions_for(allocation, order_id)
    sign = Decimal("1") if order.side is OMSSide.BUY else Decimal("-1")
    was = ctx.multiply(sign, order.remaining_quantity)
    now = ctx.multiply(sign, ctx.subtract(total, order.filled_quantity))
    whole = ctx.multiply(sign, total)
    parts = _shares(whole, asked)
    contributions = allocation.contributions
    if asked:
        contributions = contributions.set(
            order_id, tuple(replace(c, quantity=parts[c.strategy_id]) for c in asked)
        )
    reserved = allocation.reservations.get(order_id)
    if reserved is not None and order.remaining_quantity:
        # The account's committed position without this order, as allocation
        # judged it: filled, and every other order working.
        committed = _committed_positions(state, (_probe(order),)).get(order.asset_id, Decimal("0"))
        kept = _still_added(
            reserved, ctx.subtract(committed, was), was, now, _adds_to_account, unit
        )
        allocation = evolve(
            allocation,
            reservations=allocation.reservations.set(order_id, kept),
            notional_allocated=ctx.subtract(
                allocation.notional_allocated, ctx.subtract(reserved, kept)
            ),
        )
    had, has = _shares(was, asked), _shares(now, asked)
    for contribution in asked:
        strategy_id = contribution.strategy_id
        capital = allocation.strategy_capital.get(strategy_id)
        held_back = None if capital is None else capital.reserved.get(order_id)
        if capital is None or held_back is None:
            continue
        # The strategy's position and its share of its other working orders.
        own = AllocationEngine.strategy_position(allocation, strategy_id, order.asset_id)
        working = _working_shares(state, (_probe(order, strategy_id),)).get(
            (strategy_id, order.asset_id), Decimal("0")
        )
        before = ctx.subtract(ctx.add(own, working), had[strategy_id])
        kept = _still_added(
            held_back, before, had[strategy_id], has[strategy_id], adding_exposure, unit
        )
        allocation = evolve(
            allocation,
            strategy_capital=allocation.strategy_capital.set(
                strategy_id, capital.reduce(order_id, kept)
            ),
        )
    return evolve(state, oms=oms, allocation=evolve(allocation, contributions=contributions))


def _shares(amount: Decimal, asked: tuple[StrategyContribution, ...]) -> dict[str, Decimal]:
    """``amount`` divided among the strategies that asked for an order, as its fills are."""

    if len(asked) == 1:
        return {asked[0].strategy_id: amount}
    return dict(split_by_contribution(amount, asked, _ATTRIBUTION_QUANTUM))


def _probe(order: OMSOrder, strategy_id: str = "") -> Intent:
    """A target intent naming ``order``'s asset: what the position readers are asked by."""

    return Intent(strategy_id, order.asset_id, Decimal("0"), kind=IntentKind.TARGET_QUANTITY)


def _adds_to_account(held: Decimal, delta: Decimal) -> Decimal:
    """What ``delta`` adds to the account's committed position ``held``, as allocation reads it."""

    after = ACCOUNTING_CONTEXT.add(held, delta)
    return max(Decimal("0"), ACCOUNTING_CONTEXT.subtract(abs(after), abs(held)))


def _still_added(
    reserved: Decimal,
    before: Decimal,
    was: Decimal,
    now: Decimal,
    adds: Callable[[Decimal, Decimal], Decimal],
    unit: Decimal | None = None,
) -> Decimal:
    """The share of ``reserved`` an order moved from ``was`` to ``now`` adds to ``before``.

    One that held nothing, adding nothing, and now adds holds what it adds at ``unit``.
    """

    ctx = ACCOUNTING_CONTEXT
    added = adds(before, was)
    if unit is not None and reserved == 0 and added == 0:
        return ctx.multiply(adds(before, now), unit)
    if added == 0:
        # It adds nothing to the book as it stands, though it held something
        # when allocated: the book may yet change back, so it keeps the same
        # share of it as of its quantity -- never less than it may need.
        return ctx.divide(ctx.multiply(reserved, abs(now)), abs(was))
    return ctx.divide(ctx.multiply(reserved, adds(before, now)), added)


def _ask_refused(
    state: ExecutionPipelineState, ask: VenueAsk, reason: str, timestamp: float
) -> tuple[ExecutionPipelineState, tuple[OrderNews, ...]]:
    """Record that ``ask`` was not sent, as a refusal of what the strategy asked."""

    order = state.oms.orders.find(OrderId(UUID(ask.order_id)))
    intent = Intent(ask.strategy_id, order.asset_id, Decimal("0"), timestamp=timestamp)
    if ask.cancels:
        refused, kept = _refuse_cancel(state, intent, order.order_id, timestamp, reason)
        return refused, (kept,)
    refused, said = _refuse_amend(state, intent, timestamp, reason)
    return refused, said.refused


def _refuse_amend(
    state: ExecutionPipelineState, intent: Intent, timestamp: float, reason: str
) -> tuple[ExecutionPipelineState, _Routed]:
    """Record that ``intent`` could not be made, in the strategy runtime's log, and tell it."""

    refused = AmendRefused(str(new_id()), timestamp, intent.strategy_id, intent.instrument, reason)
    strategy = state.strategy
    said = OrderNews(
        refused.event_id, _asked_by(intent.strategy_id), reason=reason, refused=intent.instrument
    )
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    ), _Routed(refused=(said,))


def _refuse_cancel(
    state: ExecutionPipelineState,
    intent: Intent,
    order_id: OrderId,
    timestamp: float,
    reason: str,
) -> tuple[ExecutionPipelineState, OrderNews]:
    """Record that ``intent`` left ``order_id`` working, in the strategy runtime's log, and tell it.

    What it is told is where the order stands, as when a venue will not withdraw one.
    """

    named = str(order_id.value)
    refused = CancelRefused(
        str(new_id()), timestamp, intent.strategy_id, intent.instrument, named, reason
    )
    strategy = state.strategy
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    ), OrderNews(named, _asked_by(intent.strategy_id), reason=reason)
