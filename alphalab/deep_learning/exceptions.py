"""Domain exceptions for the Deep Learning Engine."""

from alphalab.common.exceptions import AlphaLabError


class DeepLearningError(AlphaLabError):
    """Base exception for all Deep Learning Engine errors."""


class DLInputError(DeepLearningError):
    """Raised when layer, network, or training inputs are invalid."""


class DLComputationError(DeepLearningError):
    """A pass through a network with no defined result.

    Exported, and raised nowhere (V45-F15). Inputs that would give one are refused as a
    :class:`DLInputError`, and a network model that diverges as an
    :class:`~alphalab.ml.exceptions.MLInputError`.
    The name is kept by the 4.x contract.
    """
