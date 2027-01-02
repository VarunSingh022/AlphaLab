"""Cancels, instructions and amendments a strategy requests, and their refusals.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Final
from uuid import UUID

from alphalab.allocation.alternatives import _ONE_OF
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import AllocationEvent, AllocationRejected, BudgetExceeded
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.execution.feedback import OrderNews, VenueAsk
from alphalab.execution.policy import FillPolicy
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.alternatives import (
    _ASKED_FOR,
    _SET_FILLED,
    _TAKEN_THERE,
    _set_of,
    _working_in,
)
from alphalab.runtime._pipeline.capital import _capital_requested
from alphalab.runtime._pipeline.common import (
    _NO_ROUTING,
    _NOT_ORDERS,
    _PACKAGE,
    _is_parent,
    _Routed,
    _whose,
    _with_unsent,
)
from alphalab.runtime._pipeline.margin import _forced_target
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.packages import (
    _for_orders,
    _packages_labelled,
    _packages_requested,
)
from alphalab.runtime._pipeline.resized import _resized, _signed
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.events import AmendRefused, CancelRefused, Intent, IntentKind

#: Where a cancel or an amend names the one order it is for, in its metadata (ADR-0099).
_NAMED: Final = "order"
_NO_SUCH_ORDER: Final = "The strategy has no order of that name working in the instrument."
_THEIRS_TOO: Final = (
    "The order is netted with another strategy's, and withdrawing it would withdraw theirs."
)


def _cancels_requested(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], timestamp: float
) -> tuple[ExecutionPipelineState, _Routed]:
    """Withdraw what each cancel instruction names, before the batch's orders are placed.

    A cancel withdraws every order working in its instrument that the asking
    strategy alone contributed to -- read off the OMS's working orders and the
    allocation's contributions -- or the one it names (ADR-0099), and frees what each
    held. An order netted
    with another strategy's, and one an execution plan works, are left working,
    each recorded as a :class:`~alphalab.strategy.events.CancelRefused` and told to
    the strategy that asked. One held at a venue is asked for (v4.4, ADR-0098): the
    session sends the cancel, and the order works on, and holds what it holds, until
    the venue says it is withdrawn. One that names a package's label withdraws the package,
    every leg of it (v4.5, ADR-0138). A run whose strategies ask for no cancel takes one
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
        asked = _asked_for(current, intent)
        packages = () if asked else _packages_named(current, intent)
        for legs, alone in packages:
            if not alone:
                current, kept = _refuse_cancel(
                    current, intent, order_text(legs[0].order_id), timestamp, _THEIRS_TOO
                )
                refused.append(kept)
                continue
            for leg in legs:
                if current.config.routing is ExecutionRouting.EXTERNAL:
                    ask = VenueAsk(order_text(leg.order_id), intent.strategy_id, timestamp)
                    current = _asked(current, ask)
                else:
                    current = _end_unfilled(current, leg, timestamp)
        if not asked and not packages and _NAMED in intent.metadata:
            current, said = _refuse_cancel(
                current, intent, intent.metadata[_NAMED], timestamp, _NO_SUCH_ORDER, works=False
            )
            refused.append(said)
        for order_id, alone in asked:
            why, order = "", current.oms.orders.find(order_id)
            if not alone:
                why = _THEIRS_TOO
            elif _PACKAGE in order.metadata:
                why = (
                    "The order is a leg of a package, whose legs are worked and withdrawn only "
                    "together (ADR-0062)."
                )
            elif current.config.routing is ExecutionRouting.EXTERNAL:
                ask = VenueAsk(order_text(order_id), intent.strategy_id, timestamp)
                current = _asked(current, ask)
                continue
            elif _is_parent(current.config, order):
                why = (
                    "The order is a parent an execution plan works; withdrawing it is not modelled."
                )
            if why:
                current, kept = _refuse_cancel(
                    current, intent, order_text(order_id), timestamp, why
                )
                refused.append(kept)
                continue
            current = _end_unfilled(current, order, timestamp)
    return current, _Routed(refused=tuple(refused)) if refused else _NO_ROUTING


def _asked_for(state: ExecutionPipelineState, intent: Intent) -> list[tuple[OrderId, bool]]:
    """The orders working in ``intent``'s instrument that its strategy asked for, and if alone.

    Only the one it names, when it names one: a strategy may have several there, a
    ladder of bids or one pair of alternatives beside another (ADR-0099).
    """

    sid, named = intent.strategy_id, intent.metadata.get(_NAMED)
    found: list[tuple[OrderId, bool]] = []
    for order_id in state.oms.working_orders_for(intent.instrument):
        if named is not None and order_text(order_id) != named:
            continue
        contributions = AllocationEngine.contributions_for(state.allocation, order_text(order_id))
        if any(c.strategy_id == sid for c in contributions):
            found.append((order_id, all(c.strategy_id == sid for c in contributions)))
    return found


def _packages_named(
    state: ExecutionPipelineState, intent: Intent
) -> list[tuple[tuple[OMSOrder, ...], bool]]:
    """The packages working under the label ``intent`` names that its strategy asked for.

    Each as its open legs, and whether the strategy asked for it alone. Of several of one label
    only the one whose id it names, when it names one (ADR-0138).
    """

    sid, named = intent.strategy_id, intent.metadata.get(_NAMED)
    return [
        (
            legs,
            all(
                part.strategy_id == sid
                for leg in legs
                for part in AllocationEngine.contributions_for(
                    state.allocation, order_text(leg.order_id)
                )
            ),
        )
        for legs in _packages_labelled(state, intent.instrument, sid, named)
    ]


def _asked(state: ExecutionPipelineState, ask: VenueAsk) -> ExecutionPipelineState:
    """``state`` with ``ask`` to be sent to its order's venue, in place of any before it.

    A strategy that has asked for an order to be withdrawn has nothing left to change
    in it, so a cancel stands whatever is asked after.
    """

    unsent = state.execution.unsent
    waiting = next((each for each in unsent if each.order_id == ask.order_id), None)
    if waiting is not None and waiting.cancels:
        return state
    order_id = OrderId(UUID(ask.order_id))
    if ask.quantity is not None and _ONE_OF in state.oms.orders.find(order_id).metadata:
        entry = {_ASKED_FOR: str(ask.quantity)}
        state = evolve(state, oms=OMSEngine.annotate(state.oms, order_id, entry))
    return _with_unsent(state, (*(each for each in unsent if each is not waiting), ask))


def _alternatives_asked(
    state: ExecutionPipelineState, order: OMSOrder, filled: Decimal, timestamp: float
) -> ExecutionPipelineState:
    """What a venue filled of ``order`` to be taken from its alternatives there (ADR-0099).

    Each is asked to be made that much smaller, or withdrawn when that leaves nothing of it:
    of what its venue was last asked for, since two fills may come before one answer, and
    less what the venue has taken of its own accord. The book moves when the venue says that
    it did it, and either may fill before then.
    """

    of = _set_of(order)
    if of is None:
        return state
    ctx = ACCOUNTING_CONTEXT
    current = state
    for other in _working_in(state, order.asset_id):
        if other.order_id == order.order_id or _set_of(other) != of:
            continue
        named, notes = order_text(other.order_id), other.metadata
        moved = ctx.add(Decimal(notes.get(_SET_FILLED, "0")), _signed(order, filled))
        entries = {_SET_FILLED: str(moved)}
        there = Decimal(notes.get(_TAKEN_THERE, "0"))
        due = max(Decimal("0"), ctx.subtract(filled, there))
        if there:
            entries[_TAKEN_THERE] = str(max(Decimal("0"), ctx.subtract(there, filled)))
        current = evolve(current, oms=OMSEngine.annotate(current.oms, other.order_id, entries))
        if not due:
            continue
        whole = Decimal(notes[_ASKED_FOR]) if _ASKED_FOR in notes else other.quantity
        left = ctx.subtract(whole, due)
        if left <= other.filled_quantity:
            ask = VenueAsk(named, of[0], timestamp)
        else:
            waiting = [each for each in current.execution.unsent if each.order_id == named]
            limit = waiting[0].limit_price if waiting else None
            ask = VenueAsk(named, of[0], timestamp, left, limit)
        current = _asked(current, ask)
    return current


def _made_there(
    state: ExecutionPipelineState, order: OMSOrder, total: Decimal
) -> ExecutionPipelineState:
    """Note how much smaller than it was asked to be its venue has made one of a set (ADR-0099)."""

    if _ONE_OF not in order.metadata:
        return state
    ctx, notes = ACCOUNTING_CONTEXT, order.metadata
    asked = Decimal(notes[_ASKED_FOR]) if _ASKED_FOR in notes else order.quantity
    less = ctx.subtract(min(asked, order.quantity), total)
    if less <= 0:
        return state
    there = ctx.add(Decimal(notes.get(_TAKEN_THERE, "0")), less)
    entries = {_TAKEN_THERE: str(there), _ASKED_FOR: str(total)}
    return evolve(state, oms=OMSEngine.annotate(state.oms, order.order_id, entries))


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
    strategy alone contributed to, under simulated routing, or, of several, to the one of
    its own type and time in force (v4.4, ADR-0099): a stop is moved while the target
    beside it stands. It keeps the order's type and time in force, and what it is an
    alternative to. A reduction at the same prices is made in place --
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
        # A day's end its strategy does not state is the one the order has (ADR-0140).
        same_end = terms.expire_at is None or terms.expire_at == order.expire_at
        if same_prices and same_end and intent.target == order.remaining_quantity:
            continue  # nothing to change
        held_there = current.config.routing is ExecutionRouting.EXTERNAL
        if held_there and (terms.stop_price != order.stop_price or not same_end):
            current, said = _refuse_amend(
                current, intent, timestamp,
                "The order is held at the venue, which is asked for a quantity and a limit and "
                "not for another stop or another end; cancel it and place one.",
            )  # fmt: skip
            routed = routed.then(said)
            continue
        if same_prices and same_end and reduced:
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
    terms = replace(intent.terms, one_of=order.metadata.get(_ONE_OF))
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
            terms,
        ),
        timestamp=timestamp,
        kind=IntentKind.TARGET_QUANTITY,
        terms=terms,
        metadata={"amends": str(order.order_id.value)},
    )
    allocation, requests, _ = _allocate(
        trial, (replacement,), trial.market_prices, rates, timestamp, divides=False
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

    worked = "The order is a parent an execution plan works; amending it is not modelled."
    if state.config.routing is ExecutionRouting.ALGORITHMIC:
        return worked, None
    own: list[OMSOrder] = []
    for order_id, alone in _asked_for(state, intent):
        if not alone:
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
        if _is_parent(state.config, state.oms.orders.find(order_id)):
            return worked, None
        own.append(state.oms.orders.find(order_id))
    if not own and _NAMED in intent.metadata:
        return _NO_SUCH_ORDER, None
    terms = intent.terms
    found = own
    if terms.one_of is not None:
        found = [order for order in own if order.metadata.get(_ONE_OF) == terms.one_of]
    if len(found) > 1:
        # Of several, the one it can be: a stop is moved while the target beside it stands.
        found = [
            order
            for order in found
            if order.order_type is terms.order_type and order.time_in_force is terms.time_in_force
        ]
    if len(found) != 1:
        kind = f"{terms.order_type.name}, {terms.time_in_force.name}"
        named = "" if terms.one_of is None else f" one of {terms.one_of!r}"
        among = f": {len(found)} of them {kind}{named}" if own else ""
        return (
            f"An amend names the one order the strategy has working in the instrument, and it "
            f"has {len(own)}{among}.",
            None,
        )
    (order,) = found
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


def _ask_refused(
    state: ExecutionPipelineState, ask: VenueAsk, reason: str, timestamp: float
) -> tuple[ExecutionPipelineState, tuple[OrderNews, ...]]:
    """Record that ``ask`` was not sent, as a refusal of what the strategy asked."""

    order = state.oms.orders.find(OrderId(UUID(ask.order_id)))
    intent = Intent(ask.strategy_id, order.asset_id, Decimal("0"), timestamp=timestamp)
    if ask.cancels:
        refused, kept = _refuse_cancel(state, intent, ask.order_id, timestamp, reason)
        return refused, (kept,)
    refused, said = _refuse_amend(state, intent, timestamp, reason)
    return refused, said.refused


def _refuse_amend(
    state: ExecutionPipelineState, intent: Intent, timestamp: float, reason: str
) -> tuple[ExecutionPipelineState, _Routed]:
    """Record that ``intent`` could not be made, in the strategy runtime's log, and tell it."""

    refused = AmendRefused(str(new_id()), timestamp, intent.strategy_id, intent.instrument, reason)
    strategy = state.strategy
    said = OrderNews(refused.event_id, _whose(intent), reason=reason, refused=intent.instrument)
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    ), _Routed(refused=(said,))


def _refuse_cancel(
    state: ExecutionPipelineState,
    intent: Intent,
    named: str,
    timestamp: float,
    reason: str,
    *,
    works: bool = True,
) -> tuple[ExecutionPipelineState, OrderNews]:
    """Record that ``intent`` did not withdraw the order ``named``, and tell its strategy.

    What it is told is where the order stands, as when a venue will not withdraw one. Of
    one that no longer ``works`` it has been told already, so that goes by the refusal's
    own name, as an amend that could not be made does.
    """

    sid, asset_id = intent.strategy_id, intent.instrument
    refused = CancelRefused(str(new_id()), timestamp, sid, asset_id, named, reason)
    strategy = state.strategy
    said = (
        OrderNews(named, _whose(intent), reason=reason)
        if works
        else OrderNews(refused.event_id, _whose(intent), reason=reason, refused=asset_id)
    )
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    ), said
