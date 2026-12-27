"""Orders that are alternatives to each other: which they are, and what they count for.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

A strategy's orders in one instrument whose terms name the same ``one_of`` are one set
(v4.4, ADR-0099): what one of them fills is taken from the others. So of a set at most the
largest purchase and the largest sale ever trade, and that is all it counts for wherever
what is working is added up: the position long-only and the budget judge, the risk gate's,
a margin model's, a borrow's, a fund's units to redeem. Cash is the one thing two
purchases of one size may need different amounts of, and there the dearest counts.

An order asked for is judged in place of the others of its set, which are set
:func:`_aside` for it.
"""

from __future__ import annotations

from collections.abc import Collection, Hashable, Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Final

from alphalab.allocation.alternatives import _ONE_OF, Alternative, SetOfAlternatives
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.strategy.events import Intent

#: Beside what an order is one of (``_ONE_OF``), the strategy whose set it is, in the
#: order's metadata, which every snapshot carries; and, of one that made way for another of
#: its set, the order that filled.
_ONE_OF_BY: Final = "one_of_by"
_GAVE_WAY: Final = "gave_way_to"

#: Of one at a venue, the whole quantity its venue was last asked to make it. The next
#: fill of an alternative is taken from that, whatever the venue has confirmed.
_ASKED_FOR: Final = "asked_quantity"

#: And how far fills of its alternatives have moved the position, signed, since what it
#: holds was last judged: it is judged again when its venue makes it smaller.
_SET_FILLED: Final = "set_filled"

#: And how much smaller the venue has made it than it was asked to. One that links the
#: orders itself may say so before it tells of the fill, which is then taken already.
_TAKEN_THERE: Final = "taken_there"

_ALL: Final[frozenset[OrderId]] = frozenset()


def _set_of(order: OMSOrder) -> SetOfAlternatives | None:
    """The set ``order`` is one of, or ``None`` for one that is no alternative to another."""

    name = order.metadata.get(_ONE_OF)
    return None if name is None else (order.metadata[_ONE_OF_BY], order.asset_id, name)


def _set_asked(request: OrderRequest) -> SetOfAlternatives | None:
    """The set ``request`` would be one of: its strategy's alone, since it nets with no other's."""

    name = request.terms.one_of
    return None if name is None else (request.contributions[0].strategy_id, request.asset_id, name)


def _working_in(state: ExecutionPipelineState, asset_id: str) -> list[OMSOrder]:
    """The orders working in ``asset_id``, in the order they were placed."""

    orders = state.oms.orders
    return [orders.find(each) for each in state.oms.working_orders_for(asset_id)]


def _any_set(orders: Iterable[OMSOrder]) -> bool:
    """Whether any of ``orders`` is an alternative to another: asked before anything else is."""

    return any(_ONE_OF in order.metadata for order in orders)


def _counted(orders: Sequence[OMSOrder]) -> Sequence[OMSOrder]:
    """``orders`` with each set of alternatives counted once: its largest on each side.

    Of two as large, the one placed first. Without a set among them, ``orders`` itself.
    """

    if not _any_set(orders):
        return orders
    largest: dict[tuple[SetOfAlternatives, OMSSide], OMSOrder] = {}
    kept: list[OMSOrder] = []
    for order in orders:
        of = _set_of(order)
        if of is None:
            kept.append(order)
            continue
        before = largest.get((of, order.side))
        if before is None or order.remaining_quantity > before.remaining_quantity:
            largest[of, order.side] = order
    chosen = {order.order_id for order in (*kept, *largest.values())}
    return [order for order in orders if order.order_id in chosen]


def _first_of_each_set(orders: Iterable[OMSOrder]) -> list[OMSOrder]:
    """``orders`` with only the first of each set of alternatives."""

    seen: set[SetOfAlternatives] = set()
    kept: list[OMSOrder] = []
    for order in orders:
        of = _set_of(order)
        if of is not None:
            if of in seen:
                continue
            seen.add(of)
        kept.append(order)
    return kept


def _counting(
    state: ExecutionPipelineState, asset_id: str, aside: Collection[OrderId] = _ALL
) -> Sequence[OMSOrder]:
    """The orders in ``asset_id`` that count toward what is working there, ``aside`` left out."""

    orders = _working_in(state, asset_id)
    if aside:
        orders = [order for order in orders if order.order_id not in aside]
    return _counted(orders)


def _aside(state: ExecutionPipelineState, request: OrderRequest) -> frozenset[OrderId]:
    """The orders ``request`` is judged in place of: every other of its set."""

    of = _set_asked(request)
    return _ALL if of is None else _of_the_set(state, of)


def _of_the_set(state: ExecutionPipelineState, of: SetOfAlternatives) -> frozenset[OrderId]:
    """The orders of the set ``of`` that are working."""

    return frozenset(order.order_id for order in _working_in(state, of[1]) if _set_of(order) == of)


def _most_of_each(paid: Iterable[tuple[OMSOrder, Decimal]]) -> Iterable[Decimal]:
    """The amounts orders pay, and of a set of alternatives the most any one of it does.

    ``paid`` is what each pays of one thing: cash in one currency. A set may pay another
    in another, as a purchase and a sale of a currency pair do.
    """

    most: dict[Hashable, Decimal] = {}
    for order, amount in paid:
        of = _set_of(order) or order.order_id
        before = most.get(of)
        if before is None or amount > before:
            most[of] = amount
    return most.values()


def _alternatives_working(
    state: ExecutionPipelineState, intents: Iterable[Intent]
) -> dict[SetOfAlternatives, tuple[Alternative, ...]]:
    """What works already of each set ``intents`` add to, as allocation reads it."""

    found: dict[SetOfAlternatives, tuple[Alternative, ...]] = {}
    for intent in intents:
        name = intent.terms.one_of
        if name is None or (intent.strategy_id, intent.instrument, name) in found:
            continue
        of = (intent.strategy_id, intent.instrument, name)
        found[of] = tuple(
            Alternative(
                replace(order.terms, one_of=name),
                order.remaining_quantity
                if order.side is CoreSide.BUY
                else -order.remaining_quantity,
            )
            for order in _working_in(state, intent.instrument)
            if _set_of(order) == of
        )
    return found
