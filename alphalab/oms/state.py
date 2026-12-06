"""Global immutable state container for OMS."""

from dataclasses import dataclass, field
from typing import Any

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.oms.book import OrderBook
from alphalab.oms.events import OMSEvent
from alphalab.oms.ids import OrderId


@dataclass(frozen=True)
class OMSState:
    """Deterministic snapshot of the OMS.

    ``active_orders`` and ``completed_orders`` partition the book's orders by
    whether they are still working. They are
    :class:`~alphalab.common.persistent_map.PersistentSet` rather than
    ``frozenset`` so that moving one order between them costs O(1) instead of
    rebuilding both sets, and so that they iterate in insertion order -- which
    is what makes a serialized snapshot of this state deterministic.
    """

    orders: OrderBook = field(default_factory=OrderBook)
    active_orders: PersistentSet[OrderId] = field(default_factory=PersistentSet)
    completed_orders: PersistentSet[OrderId] = field(default_factory=PersistentSet)
    history: AppendOnlyLog[OMSEvent] = field(default_factory=AppendOnlyLog)
    events: AppendOnlyLog[OMSEvent] = field(default_factory=AppendOnlyLog)
    #: ``active_orders`` indexed by asset, kept with it by the engine and rebuilt
    #: on restore -- derived, so never persisted. What lets a run find the orders
    #: working in one asset without walking every working order (PRF-001).
    working_by_asset: PersistentMap[str, PersistentSet[OrderId]] = field(
        default_factory=PersistentMap, compare=False, repr=False
    )

    def __reduce__(self) -> tuple[object, ...]:
        # Native classes are rebuilt through __init__ (spike: native compilation).
        return (OMSState, (self.orders, self.active_orders, self.completed_orders, self.history, self.events, self.working_by_asset,))

    def working_orders_for(self, asset_id: str) -> tuple[OrderId, ...]:
        """The orders still working in ``asset_id``, in the order they were placed."""

        working = self.working_by_asset.get(asset_id)
        return tuple(working) if working is not None else ()

    def __serializable__(self) -> Any:
        """Serialize through the explicit :mod:`alphalab.oms.snapshot` projection.

        The order book keys orders by ``OrderId``, so the state has no direct
        JSON form; :func:`alphalab.oms.snapshot.capture` builds one that is
        complete and restorable. Imported here rather than at module scope
        because the snapshot module needs this class to rebuild a state.
        """

        from alphalab.oms.snapshot import capture

        return capture(self)
