"""An order made smaller or larger where it works, and one that makes way for its alternative.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

A strategy reduces its own order in place (FUT-029), a venue may change one it holds
(ADR-0098), and what one of a set of alternatives fills is taken from the others
(ADR-0099). Whichever it is, the order keeps its identifier and its place in its queue,
and what it holds moves with it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Final

from alphalab.allocation.alternatives import _ONE_OF
from alphalab.allocation.ceilings import adding_exposure
from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.execution.report import ExecutionReport
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.alternatives import (
    _ASKED_FOR,
    _GAVE_WAY,
    _SET_FILLED,
    _counting,
    _of_the_set,
    _set_of,
    _working_in,
)
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM
from alphalab.runtime._pipeline.economics import _working_shares
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.risk_checks import _committed_positions
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.events import Intent, IntentKind

_ZERO: Final = Decimal("0")


def _resized(
    state: ExecutionPipelineState,
    order: OMSOrder,
    total: Decimal,
    timestamp: float,
    limit_price: Decimal | None = None,
    unit: Decimal | None = None,
    moved: Decimal = _ZERO,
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

    ``moved`` is how far fills of its alternatives have moved the position since what it
    holds was last judged, signed. Eight to buy from three short would open five. Once an
    alternative has bought one of them the seven left would open five still, so it goes on
    holding what it did (ADR-0099). For one at a venue it is noted on the order, and a fill
    the venue has yet to take from it is judged when it has.
    """

    ctx = ACCOUNTING_CONTEXT
    order_id = str(order.order_id.value)
    oms = OMSEngine.replace(state.oms, order.order_id, total, timestamp, limit_price)
    later = _ZERO
    if _SET_FILLED in order.metadata:
        moved = Decimal(order.metadata[_SET_FILLED])
        due = ctx.subtract(total, Decimal(order.metadata.get(_ASKED_FOR, total)))
        later = min(abs(moved), max(_ZERO, due)).copy_sign(moved)
        oms = OMSEngine.annotate(oms, order.order_id, {_SET_FILLED: str(later)})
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
    # An alternative is judged in place of the others of its set, as when it was
    # allocated; any other order beside every one that works (ADR-0099).
    beside = _beside_its_set(state, order)
    if reserved is not None and order.remaining_quantity:
        # The account's committed position without this order, as allocation
        # judged it: filled, and every other order working.
        if beside is None:
            probe = (_probe(order),)
            committed = _committed_positions(state, probe).get(order.asset_id, Decimal("0"))
            before = ctx.subtract(committed, was)
        else:
            position = state.portfolio.positions.get(order.asset_id)
            before = ctx.add(_ZERO if position is None else position.quantity, beside)
        judged, stands = ctx.subtract(before, moved), ctx.subtract(before, later)
        kept = _still_added(reserved, judged, was, stands, now, _adds_to_account, unit)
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
        if beside is None:
            working = _working_shares(state, (_probe(order, strategy_id),)).get(
                (strategy_id, order.asset_id), Decimal("0")
            )
            before = ctx.subtract(ctx.add(own, working), had[strategy_id])
        else:
            before = ctx.add(own, _beside_its_set(state, order, strategy_id) or Decimal("0"))
        kept = _still_added(
            held_back,
            ctx.subtract(before, moved),
            had[strategy_id],
            ctx.subtract(before, later),
            has[strategy_id],
            adding_exposure,
            unit,
        )
        allocation = evolve(
            allocation,
            strategy_capital=allocation.strategy_capital.set(
                strategy_id, capital.reduce(order_id, kept)
            ),
        )
    return evolve(state, oms=oms, allocation=evolve(allocation, contributions=contributions))


def _beside_its_set(
    state: ExecutionPipelineState, order: OMSOrder, strategy_id: str = ""
) -> Decimal | None:
    """What works in ``order``'s instrument beside its set, signed.

    Every strategy's, or ``strategy_id``'s share of it. ``None`` for an order that is no
    alternative to another.
    """

    of = _set_of(order)
    if of is None:
        return None
    ctx = ACCOUNTING_CONTEXT
    total = Decimal("0")
    for each in _counting(state, order.asset_id, _of_the_set(state, of)):
        left = each.remaining_quantity
        signed = left if each.side is OMSSide.BUY else -left
        if strategy_id:
            asked = AllocationEngine.contributions_for(state.allocation, order_text(each.order_id))
            signed = _shares(signed, asked).get(strategy_id, Decimal("0"))
        total = ctx.add(total, signed)
    return total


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
    judged: Decimal,
    was: Decimal,
    stands: Decimal,
    now: Decimal,
    adds: Callable[[Decimal, Decimal], Decimal],
    unit: Decimal | None = None,
) -> Decimal:
    """The share of ``reserved`` an order moved from ``was`` to ``now`` still adds.

    ``was`` was judged with the position at ``judged``, and ``now`` is judged with it where
    it ``stands``. A smaller order never holds more for it. One that held nothing, adding
    nothing, and now adds holds what it adds at ``unit``.
    """

    ctx = ACCOUNTING_CONTEXT
    added = adds(judged, was)
    if unit is not None and reserved == 0 and added == 0:
        return ctx.multiply(adds(stands, now), unit)
    if added == 0:
        # It adds nothing to the book as it stands, though it held something
        # when allocated: the book may yet change back, so it keeps the same
        # share of it as of its quantity -- never less than it may need.
        return ctx.divide(ctx.multiply(reserved, abs(now)), abs(was))
    kept = ctx.divide(ctx.multiply(reserved, adds(stands, now)), added)
    return kept if abs(now) > abs(was) else min(reserved, kept)


def _gave_way(
    state: ExecutionPipelineState,
    order: OMSOrder,
    reports: Iterable[ExecutionReport],
    timestamp: float,
) -> tuple[ExecutionPipelineState, tuple[OMSOrder, ...]]:
    """What ``reports`` filled of ``order`` taken from its alternatives: the ones it moved.

    Nothing happens for an order that is no alternative to another, or that filled
    nothing (ADR-0099).
    """

    if _ONE_OF not in order.metadata:
        return state, ()
    filled = _filled_by(reports)
    if not filled:
        return state, ()
    of = _set_of(order)
    current = state
    moved: list[OMSOrder] = []
    for other in _working_in(state, order.asset_id):
        if other.order_id != order.order_id and _set_of(other) == of:
            current, after = _yielded(
                current, other, filled, _signed(order, filled), order.order_id, timestamp
            )
            moved.append(after)
    return current, tuple(moved)


def _signed(order: OMSOrder, filled: Decimal) -> Decimal:
    """``filled`` of ``order`` as it moved the position: up for a purchase."""

    return filled if order.side is OMSSide.BUY else -filled


def _filled_by(reports: Iterable[ExecutionReport]) -> Decimal:
    """How much ``reports`` filled, together."""

    filled = Decimal("0")
    for report in reports:
        filled = ACCOUNTING_CONTEXT.add(filled, report.fill_quantity)
    return filled


def _yielded(
    state: ExecutionPipelineState,
    order: OMSOrder,
    filled: Decimal,
    moved: Decimal,
    to: OrderId,
    timestamp: float,
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` with ``filled`` less to work, that much having gone to its alternative ``to``.

    ``moved`` is where that took the position. In place, so it keeps its place in its
    queue. One left with nothing is withdrawn, with a note of the order it made way for.
    """

    if filled < order.remaining_quantity:
        left = ACCOUNTING_CONTEXT.subtract(order.quantity, filled)
        current = _resized(state, order, left, timestamp, moved=moved)
    else:
        noted = OMSEngine.annotate(state.oms, order.order_id, {_GAVE_WAY: order_text(to)})
        current = _end_unfilled(evolve(state, oms=noted), order, timestamp)
    return current, current.oms.orders.find(order.order_id)
