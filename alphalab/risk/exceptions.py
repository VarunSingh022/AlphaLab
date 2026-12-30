"""Domain exceptions for the Risk Engine."""

from alphalab.common.exceptions import AlphaLabError


class RiskError(AlphaLabError):
    """Base exception for all Risk Engine errors."""


class RiskValidationError(RiskError):
    """Raised when an order request fails structural validation."""


class RiskConfigurationError(RiskError):
    """Limits that are no limits.

    Exported, and raised nowhere (V45-F15). A malformed limit is refused as it is made, as a
    :class:`RiskValidationError`.
    The name is kept by the 4.x contract.
    """
