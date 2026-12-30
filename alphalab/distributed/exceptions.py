"""Domain exceptions for the Distributed Research Framework."""

from alphalab.common.exceptions import AlphaLabError


class DistributedError(AlphaLabError):
    """Base exception for all Distributed execution errors."""


class DistributedValidationError(DistributedError):
    """Raised when jobs or workers fail structural/logical validation."""


class InvalidJobStateError(DistributedError):
    """Raised when an illegal lifecycle transition is attempted on a Job."""


class InvalidNodeStateError(DistributedError):
    """An operation a worker's state does not allow.

    Exported, and raised nowhere (V45-F15). A worker that cannot take a job is refused as a
    :class:`DistributedValidationError`.
    The name is kept by the 4.x contract.
    """
