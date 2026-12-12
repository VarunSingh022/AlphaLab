"""Validation rules for Order creation and mutation."""

from decimal import Decimal
from typing import Final

from alphalab.core.enums import OrderType
from alphalab.oms.exceptions import OrderValidationError
from alphalab.oms.order import Order

#: Zero, and the stop order types: one value each rather than a literal and a set
#: built on every order validated (v4.3, WS-15, TD-140).
_ZERO: Final = Decimal("0")
_STOPS: Final = frozenset({OrderType.STOP, OrderType.STOP_LIMIT})


def validate_order(order: Order, current_timestamp: float) -> None:
    """
    Validates structural and business invariants of an Order.
    Raises OrderValidationError if constraints are violated.
    """
    if order.quantity <= _ZERO:
        raise OrderValidationError("Order quantity must be strictly greater than 0.")

    if order.order_type == OrderType.LIMIT and order.limit_price is None:
        raise OrderValidationError("Limit orders require a valid limit price.")

    if order.order_type == OrderType.MARKET and order.limit_price is not None:
        raise OrderValidationError("Market orders must not have a limit price.")

    if order.order_type in _STOPS and order.stop_price is None:
        raise OrderValidationError("Stop orders require a valid stop price.")

    if order.remaining_quantity < _ZERO:
        raise OrderValidationError("Remaining quantity cannot be negative.")

    if order.filled_quantity > order.quantity:
        raise OrderValidationError("Filled quantity cannot exceed total quantity.")

    # Its sign is the instrument's question since v3.11 (ACC-007): a contract
    # that trades below zero fills below zero.
    if not order.average_fill_price.is_finite():
        raise OrderValidationError("Average fill price must be a finite number.")

    if order.updated_at < order.created_at:
        raise OrderValidationError("Timestamps cannot move backwards (updated_at < created_at).")

    if order.updated_at < current_timestamp:
        raise OrderValidationError("Order timestamp cannot be earlier than system time.")
