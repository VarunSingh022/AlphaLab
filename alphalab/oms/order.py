"""Canonical lifecycle Order model.

This is the order representation used across AlphaLab's execution path -- OMS,
the runtime execution pipeline, and everything downstream. It carries mutable
lifecycle state (status, fills) alongside the original instruction and exposes
the deterministic state transitions that move an order through its lifecycle.

Which transitions exist is not decided here. Since v3.9 every method below asks
:data:`alphalab.core.lifecycle.ORDER_TRANSITIONS` -- the one declared table the
venue boundary also reads -- whether its move is legal, so the OMS and a broker
mirror cannot come to disagree about what an event may do to an order. What this
module adds is the arithmetic a status cannot express: a partial fill must leave
quantity working, a complete fill must complete the order exactly, and an
amendment must leave something to work.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, plain
from alphalab.common.evolve import evolve, slot_init
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import OrderStatus, OrderType, Side
from alphalab.core.lifecycle import (
    WORKING_ORDER_STATUSES,
    ExecutionEventKind,
    next_order_status,
)
from alphalab.oms.exceptions import InvalidTransitionError
from alphalab.oms.ids import OrderId

#: Zero, one value rather than a literal parsed on every fill (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


#: On an order that names one: which of its run's execution algorithms works it (v4.5,
#: ADR-0126), as its terms named it.
_ALGORITHM: Final = "algorithm"


@slot_init
@dataclass(frozen=True, slots=True)
class Order:
    """Immutable snapshot of an order and its lifecycle state.

    ``order_type``, ``limit_price`` and ``stop_price`` were fields from the start
    and were always ``MARKET``, ``None`` and ``None`` on the canonical path until
    v3.11, when an order began carrying the
    :class:`~alphalab.common.order_terms.OrderTerms` it was asked with (ledger
    EXE-003). The three fields after ``metadata`` are v3.11's.

    Attributes:
        time_in_force: How long it works. See
            :class:`~alphalab.common.order_terms.TimeInForce`.
        expire_at: When a good-til-date order -- or a day order whose session
            close was supplied -- stops working.
        triggered_at: When a stop-limit order's stop was reached; ``None`` until
            it is. A triggered stop-limit order works as a limit order.
    """

    order_id: OrderId
    strategy_id: str
    asset_id: str
    side: Side
    order_type: OrderType
    status: OrderStatus

    quantity: Decimal
    filled_quantity: Decimal
    remaining_quantity: Decimal

    limit_price: Decimal | None
    stop_price: Decimal | None
    average_fill_price: Decimal

    created_at: float
    updated_at: float

    metadata: Mapping[str, str] = field(default_factory=dict)
    time_in_force: TimeInForce = TimeInForce.DAY
    expire_at: float | None = None
    triggered_at: float | None = None

    @property
    def terms(self) -> OrderTerms:
        """The terms the order was asked with."""

        return OrderTerms(
            self.order_type,
            self.limit_price,
            self.stop_price,
            self.time_in_force,
            self.expire_at,
        )

    @property
    def is_open(self) -> bool:
        """Determines if the order is currently active and open in the market."""
        return self.status in WORKING_ORDER_STATUSES

    @property
    def is_closed(self) -> bool:
        """Determines if the order has reached a terminal state."""
        return not self.is_open

    @property
    def fill_ratio(self) -> Decimal:
        """Calculates the ratio of filled quantity to total requested quantity."""
        if self.quantity == _ZERO:
            return _ZERO
        return self.filled_quantity / self.quantity

    def _next(self, event: ExecutionEventKind, refusal: str) -> OrderStatus:
        """The status ``event`` moves this order to, or the refusal the method states.

        ``refusal`` is written with ``{}`` where the order's status goes, and is
        formatted only when the transition is refused: as an f-string it was
        formatted on every transition (v4.3, WS-15, TD-140).
        """
        target = next_order_status(self.status, event, self.filled_quantity)
        if target is None:
            raise InvalidTransitionError(refusal.format(self.status))
        return target

    def accept(self, timestamp: float) -> Order:
        """Transitions order to ACCEPTED state."""
        status = self._next(ExecutionEventKind.ORDER_ACCEPTED, "Cannot accept order in status: {}")
        return _moved(
            self,
            status,
            self.filled_quantity,
            self.remaining_quantity,
            self.average_fill_price,
            timestamp,
        )

    def reject(self, timestamp: float) -> Order:
        """Transitions order to REJECTED state.

        An order can be rejected before it is working (NEW / PENDING) and also
        after acceptance, which is what a venue rejection looks like: the OMS
        accepted the order, the execution venue then refused it. Without the
        ACCEPTED case such an order would stay open forever with no fills.
        An order that has already traded cannot be rejected.
        """
        status = self._next(ExecutionEventKind.ORDER_REJECTED, "Cannot reject order in status: {}")
        return _moved(
            self,
            status,
            self.filled_quantity,
            self.remaining_quantity,
            self.average_fill_price,
            timestamp,
        )

    def cancel(self, timestamp: float) -> Order:
        """Transitions order to CANCELLED state."""
        status = self._next(
            ExecutionEventKind.ORDER_CANCELLED,
            "Cannot cancel a closed order. Status: {}",
        )
        return _moved(
            self,
            status,
            self.filled_quantity,
            self.remaining_quantity,
            self.average_fill_price,
            timestamp,
        )

    def expire(self, timestamp: float) -> Order:
        """Transitions order to EXPIRED state."""
        status = self._next(
            ExecutionEventKind.ORDER_EXPIRED,
            "Cannot expire a closed order. Status: {}",
        )
        return _moved(
            self,
            status,
            self.filled_quantity,
            self.remaining_quantity,
            self.average_fill_price,
            timestamp,
        )

    def _filled_by(self, fill_qty: Decimal, fill_price: Decimal) -> tuple[Decimal, Decimal]:
        """The filled quantity and average price after a fill, refusing a non-fill."""

        if fill_qty <= _ZERO:
            raise InvalidTransitionError(
                f"A fill of {fill_qty} is not a fill; a fill moves a positive quantity."
            )
        return self.averaged(self.filled_quantity, self.average_fill_price, fill_qty, fill_price)

    @staticmethod
    def averaged(
        filled: Decimal, average: Decimal, fill_qty: Decimal, fill_price: Decimal
    ) -> tuple[Decimal, Decimal]:
        """What ``filled`` units at ``average`` are with ``fill_qty`` more at ``fill_price``."""

        # In the pinned accounting context: a volume-weighted average must not
        # depend on the caller's decimal precision or rounding (ACC-004).
        ctx = ACCOUNTING_CONTEXT
        new_filled = ctx.add(filled, fill_qty)
        new_avg = plain(
            ctx.divide(
                ctx.add(ctx.multiply(filled, average), ctx.multiply(fill_qty, fill_price)),
                new_filled,
            )
        )
        return new_filled, new_avg

    def partial_fill(self, fill_qty: Decimal, fill_price: Decimal, timestamp: float) -> Order:
        """Applies a partial fill to the order, returning a newly updated instance.

        A partial fill leaves quantity working; one that would not is a complete
        fill or an overfill, and neither is recorded under this name.
        """
        status = self._next(
            ExecutionEventKind.ORDER_PARTIALLY_FILLED,
            "Cannot partially fill order in status: {}",
        )
        new_filled, new_avg = self._filled_by(fill_qty, fill_price)
        if new_filled >= self.quantity:
            raise InvalidTransitionError(
                f"A partial fill of {fill_qty} takes order {self.order_id.value} to {new_filled} "
                f"of {self.quantity}, which leaves nothing working; record it as a fill."
            )

        remaining = ACCOUNTING_CONTEXT.subtract(self.quantity, new_filled)
        return _moved(self, status, new_filled, remaining, new_avg, timestamp)

    def fill(self, fill_qty: Decimal, fill_price: Decimal, timestamp: float) -> Order:
        """Applies a terminal complete fill to the order.

        The fill must complete the order exactly. Short of that it is a partial
        fill; beyond it, it is an overfill -- more executed than was ordered --
        and a ``FILLED`` order with a negative remainder is a state no venue can
        report.
        """
        status = self._next(ExecutionEventKind.ORDER_FILLED, "Cannot fill order in status: {}")
        new_filled, new_avg = self._filled_by(fill_qty, fill_price)
        if new_filled != self.quantity:
            raise InvalidTransitionError(
                f"A complete fill of {fill_qty} takes order {self.order_id.value} to {new_filled} "
                f"of {self.quantity}; a complete fill executes exactly what is working."
            )

        remaining = ACCOUNTING_CONTEXT.subtract(self.quantity, new_filled)
        return _moved(self, status, new_filled, remaining, new_avg, timestamp)

    def replace(
        self, new_qty: Decimal, timestamp: float, new_limit: Decimal | None = None
    ) -> Order:
        """Replaces quantity and optionally limit price of an open order.

        The new quantity must exceed what has already filled. An amendment that
        leaves nothing working is a cancel, and one below the filled quantity
        would describe an order that executed more than it was ever for.
        """
        status = self._next(ExecutionEventKind.ORDER_REPLACED, "Cannot replace closed order.")
        if new_qty <= self.filled_quantity:
            raise InvalidTransitionError(
                f"Cannot replace order {self.order_id.value} to a quantity of {new_qty}: "
                f"{self.filled_quantity} has already filled, so nothing would be left "
                "working. Cancel it instead."
            )

        limit = new_limit if new_limit is not None else self.limit_price

        return _evolved(
            self,
            status=status,
            quantity=new_qty,
            remaining_quantity=ACCOUNTING_CONTEXT.subtract(new_qty, self.filled_quantity),
            limit_price=limit,
            updated_at=timestamp,
        )


#: Every field of an order, in declaration order -- read once, so a transition
#: builds its successor without ``dataclasses.replace`` re-reading the class
#: on every call (ledger PRF-006).


def _moved(
    order: Order,
    status: OrderStatus,
    filled: Decimal,
    remaining: Decimal,
    average: Decimal,
    timestamp: float,
) -> Order:
    """``order`` after one transition: what a transition changes given, every other field kept.

    :func:`_evolved` with those five fields changed, written field by field: every
    order is accepted and most are filled, and reading the eighteen into a list to
    change five of them cost twice what building the next one does (v4.4, FUT-054).
    """

    if type(order) is not Order:
        return _evolved(
            order,
            status=status,
            filled_quantity=filled,
            remaining_quantity=remaining,
            average_fill_price=average,
            updated_at=timestamp,
        )
    return Order(
        order.order_id,
        order.strategy_id,
        order.asset_id,
        order.side,
        order.order_type,
        status,
        order.quantity,
        filled,  # filled_quantity
        remaining,  # remaining_quantity
        order.limit_price,
        order.stop_price,
        average,  # average_fill_price
        order.created_at,
        timestamp,  # updated_at
        order.metadata,
        order.time_in_force,
        order.expire_at,
        order.triggered_at,
    )


def _evolved(order: Order, **changes: Any) -> Order:
    """``dataclasses.replace(order, **changes)``: :func:`~alphalab.common.evolve.evolve`.

    Its fields read in one call and only the changed ones overwritten, rather
    than asked of each of the eighteen whether it changed (v4.3, WS-15).
    """

    return evolve(order, **changes)
