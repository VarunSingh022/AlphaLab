"""Cancels, instructions and amendments a strategy requests, and their refusals.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal

from alphalab.allocation.ceilings import adding_exposure
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import AllocationRejected, BudgetExceeded
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.execution.policy import FillPolicy
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.capital import _capital_requested
from alphalab.runtime._pipeline.common import _NO_ROUTING, _NOT_ORDERS, _PACKAGE, _Routed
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
) -> ExecutionPipelineState:
    """Withdraw what each cancel instruction names, before the batch's orders are placed.

    A cancel withdraws every order working in its instrument that the asking
    strategy alone contributed to -- read off the OMS's working orders and the
    allocation's contributions -- and frees what each held. An order netted
    with another strategy's, one an execution plan works, and one held at a
    venue are left working, each recorded as a
    :class:`~alphalab.strategy.events.CancelRefused`. A run whose strategies
    ask for no cancel takes one test per intent.
    """

    # any() over the intents, in order, without a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.kind is IntentKind.CANCEL:
            break
    else:
        return state
    current = state
    for intent in intents:
        if intent.kind is not IntentKind.CANCEL:
            continue
        sid, asset_id = intent.strategy_id, intent.instrument
        for order_id in tuple(current.oms.working_orders_for(asset_id)):
            contributions = AllocationEngine.contributions_for(
                current.allocation, str(order_id.value)
            )
            ours = bool(contributions) and all(c.strategy_id == sid for c in contributions)
            if not ours:
                if any(c.strategy_id == sid for c in contributions):
                    current = _refuse_cancel(
                        current, intent, order_id, timestamp,
                        "The order is netted with another strategy's, and withdrawing it "
                        "would withdraw theirs.",
                    )  # fmt: skip
                continue
            if _PACKAGE in current.oms.orders.find(order_id).metadata:
                current = _refuse_cancel(
                    current, intent, order_id, timestamp,
                    "The order is a leg of a package, whose legs are worked and withdrawn only "
                    "together (ADR-0062).",
                )  # fmt: skip
                continue
            routing = current.config.routing
            if routing is ExecutionRouting.EXTERNAL:
                current = _refuse_cancel(
                    current, intent, order_id, timestamp,
                    "The order is held at the venue; a cancel there is a venue request "
                    "(LiveSession.cancel).",
                )  # fmt: skip
                continue
            if routing is ExecutionRouting.ALGORITHMIC:
                current = _refuse_cancel(
                    current, intent, order_id, timestamp,
                    "The order is a parent an execution plan works; withdrawing it is not "
                    "modelled.",
                )  # fmt: skip
                continue
            current = _end_unfilled(current, current.oms.orders.find(order_id), timestamp)
    return current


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
    current = _cancels_requested(current, intents, timestamp)
    current, routed = _amends_requested(
        current, intents, timestamp, event=event, policy=policy, rates=rates, rest=rest
    )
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
    an :class:`~alphalab.strategy.events.AmendRefused` naming why. With no market
    event yet to route at, a replacement is refused the same way.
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
            current = _refuse_amend(current, intent, timestamp, refusal or "")
            continue
        terms = intent.terms
        reduced = intent.target < order.remaining_quantity
        same_prices = (
            terms.limit_price == order.limit_price and terms.stop_price == order.stop_price
        )
        if same_prices and intent.target == order.remaining_quantity:
            continue  # nothing to change
        if same_prices and reduced:
            current = _reduce_in_place(current, order, intent.target, timestamp)
            continue
        if event is None:
            current = _refuse_amend(
                current, intent, timestamp,
                "No market event has priced the instrument yet, so the replacement cannot be "
                "judged; the order is kept working.",
            )  # fmt: skip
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
    allocation, requests = _allocate(trial, (replacement,), trial.market_prices, rates, timestamp)
    trial = evolve(trial, allocation=allocation)
    trial, placed = _route_requests(
        trial, event, (replacement,), requests, policy, rates, rest=rest,
        at=timestamp if rest else None,
    )  # fmt: skip
    if placed.orders:
        return trial, placed
    judged = allocation.events[mark:]
    why = "; ".join(
        (
            *(e.reason for e in judged if isinstance(e, (AllocationRejected, BudgetExceeded))),
            *(reason for _, reason in placed.dropped),
        )
    )
    # The book is as it was. What judged the replacement stays on the record --
    # allocation's and risk's decisions, an unpriced asset -- and the strategy
    # hears of a refused request as of any.
    kept = evolve(
        state,
        allocation=evolve(state.allocation, events=state.allocation.events.extend(judged)),
        risk=trial.risk,
        unpriced_assets=trial.unpriced_assets,
    )
    refused = _Routed(
        decisions=placed.decisions,
        unpriced=placed.unpriced,
        refusals=placed.refusals,
        dropped=placed.dropped,
    )
    return (
        _refuse_amend(
            kept, intent, timestamp,
            f"The replacement was refused ({why or 'allocation sized no order from it'}); "
            "the order is kept working as it was.",
        ),
        refused,
    )  # fmt: skip


def _amendable(state: ExecutionPipelineState, intent: Intent) -> tuple[str | None, OMSOrder | None]:
    """The one order ``intent`` amends, or why it cannot be amended."""

    if state.config.routing is ExecutionRouting.EXTERNAL:
        return (
            "The order is held at the venue; an amend there is a venue request "
            "(LiveSession.amend).",
            None,
        )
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
    """``order`` with ``remaining`` left working, its id and its queue place kept (FUT-029).

    What it holds shrinks with what it may still add (FUT-036): the account's
    reservation by the exposure the order adds to the account's committed
    position, and a ceilinged strategy's by what it adds to the strategy's --
    each the share of what it held that the smaller order still adds, so one
    that only reduces a position holds nothing, and the reservations are the
    ones its allocation would have made for the smaller order. Nothing is
    reserved anew, and nothing is released twice: what is released is freed
    now, and what is kept is released at the order's end as before.
    """

    ctx = ACCOUNTING_CONTEXT
    order_id = str(order.order_id.value)
    total = ctx.add(order.filled_quantity, remaining)
    oms = OMSEngine.replace(state.oms, order.order_id, total, timestamp)
    allocation = state.allocation
    (contribution,) = AllocationEngine.contributions_for(allocation, order_id)
    sign = Decimal("1") if contribution.quantity > 0 else Decimal("-1")
    contributions = allocation.contributions.set(
        order_id, (replace(contribution, quantity=ctx.multiply(sign, total)),)
    )
    was = ctx.multiply(sign, order.remaining_quantity)
    now = ctx.multiply(sign, remaining)
    reserved = allocation.reservations.get(order_id)
    if reserved is not None and order.remaining_quantity:
        # The account's committed position without this order, as allocation
        # judged it: filled, and every other order working.
        committed = _committed_positions(state, (_probe(order),)).get(order.asset_id, Decimal("0"))
        kept = _still_added(reserved, ctx.subtract(committed, was), was, now, _adds_to_account)
        allocation = evolve(
            allocation,
            reservations=allocation.reservations.set(order_id, kept),
            notional_allocated=ctx.subtract(
                allocation.notional_allocated, ctx.subtract(reserved, kept)
            ),
        )
    strategy_id = contribution.strategy_id
    capital = allocation.strategy_capital.get(strategy_id)
    held_back = None if capital is None else capital.reserved.get(order_id)
    if capital is not None and held_back is not None:
        # The strategy's position and its share of its other working orders.
        own = AllocationEngine.strategy_position(allocation, strategy_id, order.asset_id)
        working = _working_shares(state, (_probe(order, strategy_id),)).get(
            (strategy_id, order.asset_id), Decimal("0")
        )
        before = ctx.subtract(ctx.add(own, working), was)
        kept = _still_added(held_back, before, was, now, adding_exposure)
        allocation = evolve(
            allocation,
            strategy_capital=allocation.strategy_capital.set(
                strategy_id, capital.reduce(order_id, kept)
            ),
        )
    return evolve(state, oms=oms, allocation=evolve(allocation, contributions=contributions))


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
) -> Decimal:
    """The share of ``reserved`` an order cut from ``was`` to ``now`` still adds to ``before``."""

    ctx = ACCOUNTING_CONTEXT
    added = adds(before, was)
    if added == 0:
        # It adds nothing to the book as it stands, though it held something
        # when allocated: the book may yet change back, so it keeps the same
        # share of it as of its quantity -- never less than it may need.
        return ctx.divide(ctx.multiply(reserved, abs(now)), abs(was))
    return ctx.divide(ctx.multiply(reserved, adds(before, now)), added)


def _refuse_amend(
    state: ExecutionPipelineState, intent: Intent, timestamp: float, reason: str
) -> ExecutionPipelineState:
    """Record that ``intent`` could not be made, in the strategy runtime's log."""

    refused = AmendRefused(str(new_id()), timestamp, intent.strategy_id, intent.instrument, reason)
    strategy = state.strategy
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    )


def _refuse_cancel(
    state: ExecutionPipelineState,
    intent: Intent,
    order_id: OrderId,
    timestamp: float,
    reason: str,
) -> ExecutionPipelineState:
    """Record that ``intent`` left ``order_id`` working, in the strategy runtime's log."""

    refused = CancelRefused(
        str(new_id()), timestamp, intent.strategy_id, intent.instrument, str(order_id.value), reason
    )
    strategy = state.strategy
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    )
