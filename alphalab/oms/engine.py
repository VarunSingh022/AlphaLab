"""Pure functional Order Management System."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from alphalab.common.evolve import evolve
from alphalab.common.ids import _new_id_text, new_id
from alphalab.common.persistent_map import PersistentSet
from alphalab.oms.events import (
    OMSEvent,
    OrderAccepted,
    OrderCancelled,
    OrderExpired,
    OrderFilled,
    OrderPartiallyFilled,
    OrderRejected,
    OrderReplaced,
    OrderSubmitted,
)
from alphalab.oms.exceptions import DuplicateOrderError
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order
from alphalab.oms.state import OMSState
from alphalab.oms.validation import validate_order


class OMSEngine:
    """Pure immutable Order Management Engine."""

    # =====================================================
    # Internal Helpers
    # =====================================================

    @staticmethod
    def _store(
        state: OMSState,
        order: Order,
        event: OMSEvent | None = None,
        then: OMSEvent | None = None,
        *,
        new: bool = False,
    ) -> OMSState:
        """Store an updated order -- and append ``event``, when given -- in one new state.

        The book, the active and completed sets, the per-asset working index and
        the logs change together, so they are written together: one state per
        transition rather than one per structure (ledger PRF-006). An index
        entry that does not change is not rewritten, and an asset with no
        working order costs no empty set.
        """

        orders = state.orders
        # ``new``: the caller refused a duplicate just now, so the order is added
        # without asking again (v4.3, WS-15, TD-140).
        book = (
            orders.add(order)
            if new or not orders.contains(order.order_id)
            else orders.replace(order)
        )
        order_id = order.order_id
        asset_id = order.asset_id
        index = state.working_by_asset
        held = index.get(asset_id)
        working: PersistentSet[OrderId] | None
        if order.is_open:
            active = state.active_orders.add(order_id)
            completed = state.completed_orders.discard(order_id)
            working = PersistentSet._single(order_id) if held is None else held.add(order_id)
        else:
            active = state.active_orders.discard(order_id)
            completed = state.completed_orders.add(order_id)
            working = None if held is None else held.discard(order_id)
        if working is not held:
            index = index.set(asset_id, working) if working else index.delete(asset_id)
        if event is not None and then is not None:
            # A second transition's event, after the first's (v4.3, WS-15): the
            # pair appended to each log as one extension (TD-140).
            pair = (event, then)
            history = state.history.extend(pair)
            events = state.events.extend(pair)
        else:
            history = state.history if event is None else state.history.append(event)
            events = state.events if event is None else state.events.append(event)
            if then is not None:
                history = history.append(then)
                events = events.append(then)
        # Field by field rather than through ``dataclasses.replace``, which
        # introspects the class on every call: this runs on every transition.
        return OMSState(book, active, completed, history, events, index)

    @staticmethod
    def _record(
        state: OMSState,
        order: Order,
        event: OMSEvent,
    ) -> OMSState:
        """Store order and append event."""

        return OMSEngine._store(state, order, event)

    @staticmethod
    def _get(
        state: OMSState,
        order_id: OrderId,
    ) -> Order:
        """Lookup an order."""

        return state.orders.find(order_id)
        # =====================================================

    # Submit
    # =====================================================

    @staticmethod
    def submit(
        state: OMSState,
        order: Order,
        current_timestamp: float,
    ) -> OMSState:
        """
        Submit a new order into the OMS.
        """

        if state.orders.contains(order.order_id):
            raise DuplicateOrderError(f"Order already exists: {order.order_id}")

        validate_order(
            order,
            current_timestamp,
        )

        event = OrderSubmitted(
            event_id=str(new_id()),
            timestamp=current_timestamp,
            order_id=order.order_id,
            order=order,
        )

        # Stored and recorded in one state, as every other transition is: what
        # storing the order and then appending its event built in two (v4.3,
        # TD-116). Storing mints nothing and refuses nothing, so the event's
        # identifier is the one it always drew.
        return OMSEngine._store(state, order, event)

    @staticmethod
    def submit_and_accept(
        state: OMSState,
        order: Order,
        timestamp: float,
    ) -> tuple[OMSState, Order]:
        """Submit ``order`` and accept it in one state, as :meth:`submit` then :meth:`accept` do.

        The same checks in the same order -- a duplicate refused, the order
        validated, its acceptance a legal transition -- and the same two events,
        their identifiers minted in the same order; the book holds the accepted
        order where the two steps added the submitted one and replaced it, and
        the sets, the index and the logs are what the two steps leave (v4.3,
        WS-15). Returns the state and the accepted order.
        """

        if state.orders.contains(order.order_id):
            raise DuplicateOrderError(f"Order already exists: {order.order_id}")
        validate_order(order, timestamp)
        submitted = OrderSubmitted(
            _new_id_text(),  # event_id
            timestamp,
            order.order_id,
            order,
        )
        accepted = order.accept(timestamp)
        event = OrderAccepted(_new_id_text(), timestamp, order.order_id)
        return OMSEngine._store(state, accepted, submitted, event, new=True), accepted

    # =====================================================
    # Accept
    # =====================================================

    @staticmethod
    def accept(
        state: OMSState,
        order_id: OrderId,
        timestamp: float,
    ) -> OMSState:
        """
        Accept an order.
        """

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.accept(
            timestamp,
        )

        event = OrderAccepted(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )

    # =====================================================
    # Reject
    # =====================================================

    @staticmethod
    def reject(
        state: OMSState,
        order_id: OrderId,
        reason: str,
        timestamp: float,
    ) -> OMSState:
        """
        Reject an order.
        """

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.reject(
            timestamp,
        )

        event = OrderRejected(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
            reason=reason,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )
        # =====================================================

    # Cancel
    # =====================================================

    @staticmethod
    def cancel(
        state: OMSState,
        order_id: OrderId,
        timestamp: float,
    ) -> OMSState:
        """Cancel an active order."""

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.cancel(
            timestamp,
        )

        event = OrderCancelled(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )

    # =====================================================
    # Expire
    # =====================================================

    @staticmethod
    def expire(
        state: OMSState,
        order_id: OrderId,
        timestamp: float,
    ) -> OMSState:
        """Expire an order."""

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.expire(
            timestamp,
        )

        event = OrderExpired(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )

    # =====================================================
    # Partial Fill
    # =====================================================

    @staticmethod
    def partial_fill(
        state: OMSState,
        order_id: OrderId,
        quantity: Decimal,
        price: Decimal,
        timestamp: float,
    ) -> OMSState:
        """Apply a partial execution."""

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.partial_fill(
            quantity,
            price,
            timestamp,
        )

        event = OrderPartiallyFilled(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
            fill_quantity=quantity,
            fill_price=price,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )
        # =====================================================

    # Fill
    # =====================================================

    @staticmethod
    def fill(
        state: OMSState,
        order_id: OrderId,
        quantity: Decimal,
        price: Decimal,
        timestamp: float,
    ) -> OMSState:
        """Fully execute an order."""

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.fill(
            quantity,
            price,
            timestamp,
        )

        event = OrderFilled(
            _new_id_text(),  # event_id
            timestamp,
            order_id,
            quantity,  # fill_quantity
            price,  # fill_price
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )

    # =====================================================
    # Replace
    # =====================================================

    @staticmethod
    def annotate(state: OMSState, order_id: OrderId, entries: Mapping[str, str | None]) -> OMSState:
        """Record ``entries`` in a working order's metadata, replacing what they name.

        One given as ``None`` is removed (v4.4): what it noted is over, and the order
        reads as one that never had it.

        Not a lifecycle transition -- the order's status does not move -- so no
        event is logged; the fact lives on the order, which a snapshot carries,
        as :meth:`trigger`'s does. The pipeline records here how long a resting
        remainder may still work (ADR-0060).
        """

        order = OMSEngine._get(state, order_id)
        kept = {**order.metadata, **{k: v for k, v in entries.items() if v is not None}}
        for name in [k for k, v in entries.items() if v is None]:
            kept.pop(name, None)
        return OMSEngine._store(state, evolve(order, metadata=kept))

    @staticmethod
    def trigger(state: OMSState, order_id: OrderId, timestamp: float) -> OMSState:
        """Record that a working stop or stop-limit order's stop was reached at ``timestamp``.

        Not a lifecycle transition -- the order's status does not move, and it
        goes on working as the market or limit order it became -- so no event is
        logged; the fact lives on the order, which a snapshot carries. A stop is
        reached once: an order already triggered is returned unchanged.
        """

        order = OMSEngine._get(state, order_id)
        if order.triggered_at is not None:
            return state
        return OMSEngine._store(state, evolve(order, triggered_at=timestamp))

    @staticmethod
    def replace(
        state: OMSState,
        order_id: OrderId,
        quantity: Decimal,
        timestamp: float,
        limit_price: Decimal | None = None,
    ) -> OMSState:
        """Replace an existing open order."""

        order = OMSEngine._get(
            state,
            order_id,
        )

        updated = order.replace(
            new_qty=quantity,
            timestamp=timestamp,
            new_limit=limit_price,
        )

        event = OrderReplaced(
            event_id=str(new_id()),
            timestamp=timestamp,
            order_id=order_id,
            new_quantity=quantity,
            new_limit_price=limit_price,
        )

        return OMSEngine._record(
            state,
            updated,
            event,
        )
