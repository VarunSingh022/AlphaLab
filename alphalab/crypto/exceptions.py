"""Domain exceptions for the Crypto Engine."""

from alphalab.common.exceptions import AlphaLabError


class CryptoError(AlphaLabError):
    """Base exception for all Crypto Engine errors."""


class CryptoInputError(CryptoError):
    """Raised when instrument, funding, or symbol inputs are invalid."""


class CryptoComputationError(CryptoError):
    """A computation with no defined result.

    Exported, and raised nowhere (V45-F15). What cannot be computed is refused by its inputs, as a
    :class:`CryptoInputError`.
    The name is kept by the 4.x contract.
    """
