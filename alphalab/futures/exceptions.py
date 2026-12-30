"""Domain exceptions for the Futures Engine."""

from alphalab.common.exceptions import AlphaLabError


class FuturesError(AlphaLabError):
    """Base exception for all Futures Engine errors."""


class FuturesInputError(FuturesError):
    """Raised when contract, roll, or curve inputs are invalid or incomplete."""


class FuturesComputationError(FuturesError):
    """A computation with no defined result.

    Exported, and raised nowhere (V45-F15). What cannot be computed is refused by its inputs, as a
    :class:`FuturesInputError`.
    The name is kept by the 4.x contract.
    """
