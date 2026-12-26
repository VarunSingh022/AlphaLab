"""Closed orders kept as bytes (v4.4, ADR-0089).

A run keeps every order it ever placed: a report may arrive for any of them, late
or twice, and is judged against the order. A closed order does not change again,
so what it says is kept as bytes (:mod:`alphalab.common.packed`) and read back
when it is asked for: the same order, in the same place, at about a tenth of the
room. A working order is kept as it is.

Nothing here is public API, and nothing a state says depends on it: a state with
its closed orders packed equals the one it was made from.
"""

from __future__ import annotations

from typing import Final

from alphalab.common.evolve import evolve
from alphalab.common.packed import Form, packed_map, packed_set, packing_due
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.oms.book import OrderBook
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order
from alphalab.oms.state import OMSState

_ORDERS: Final = Form((Order, OrderId), frozenset({"asset_id", "strategy_id"}), "order_id")
_IDS: Final = Form((OrderId,))

#: How many identifiers one instrument's or one strategy's index holds before
#: they are packed. Each packed index has a table and a buffer of its own, which
#: a few dozen identifiers are not worth.
_INDEXED: Final = 64


def packed_orders(state: OMSState, after: int) -> OMSState:
    """``state`` with its closed orders kept as bytes, once ``after`` more have closed."""

    completed = state.completed_orders
    if not packing_due(completed, after):
        return state
    return evolve(
        state,
        orders=_packed_book(state.orders, after),
        completed_orders=packed_set(completed, _IDS),
    )


def _packed_book(book: OrderBook, after: int) -> OrderBook:
    if not packing_due(book._orders, after):
        return book
    # Whose index has an identifier more to pack: those of the orders packed now.
    assets: dict[str, None] = {}
    strategies: dict[str, None] = {}

    def closed(_: OrderId, order: Order) -> bool:
        if order.is_open:
            return False
        assets[order.asset_id] = None
        if order.strategy_id:
            strategies[order.strategy_id] = None
        return True

    orders = packed_map(book._orders, _ORDERS, closed)
    return OrderBook(
        orders,
        _packed_index(book._by_asset, assets),
        _packed_index(book._by_strategy, strategies),
    )


def _packed_index(
    index: PersistentMap[str, PersistentSet[OrderId]], names: dict[str, None]
) -> PersistentMap[str, PersistentSet[OrderId]]:
    for name in names:
        held = index[name]
        if packing_due(held, _INDEXED):
            index = index.set(name, packed_set(held, _IDS))
    return index
