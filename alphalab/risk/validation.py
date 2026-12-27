"""Validation rules ensuring structural integrity of risk evaluations."""

from decimal import Decimal
from typing import Final

from alphalab.core.order_request import OrderRequest
from alphalab.risk.exceptions import RiskValidationError

#: Zero, one value rather than a literal parsed on every request (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


def validate_order_request(request: OrderRequest) -> None:
    """Validates structural integrity of an incoming order request."""
    if request.quantity <= _ZERO:
        raise RiskValidationError(f"Order quantity must be positive, got {request.quantity}")

    # Whether a non-positive price is one the instrument takes is its declared
    # economics' question, which the pipeline's price gate asks before any
    # request exists (ACC-007); here it need only be a price.
    if not request.price.is_finite():
        raise RiskValidationError(f"Order price must be a finite number, got {request.price}")

    if not request.asset_id:
        raise RiskValidationError("Asset ID cannot be empty.")
