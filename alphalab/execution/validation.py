"""Execution validation rules."""

from decimal import Decimal
from typing import Final

from alphalab.execution.exceptions import ExecutionValidationError

#: Zero, one value rather than a literal parsed on every execution (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


def validate_execution_parameters(
    quantity: Decimal, price: Decimal, commission: Decimal, timestamp: float
) -> None:
    """Validates parameters for deterministic executions."""
    if quantity < _ZERO:
        raise ExecutionValidationError("Execution quantity cannot be negative.")
    if quantity == _ZERO:
        raise ExecutionValidationError("Execution quantity cannot be zero.")
    # A price's sign is the instrument's question and a commission is signed --
    # a negative one is a rebate -- since v3.11 (ACC-007).
    if not price.is_finite():
        raise ExecutionValidationError("Execution price must be a finite number.")
    if not commission.is_finite():
        raise ExecutionValidationError("Commission must be a finite number.")
    if timestamp < 0:
        raise ExecutionValidationError("Invalid timestamp.")
