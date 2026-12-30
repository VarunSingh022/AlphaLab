"""Domain exceptions for the Execution Engine."""

from alphalab.common.exceptions import AlphaLabError


class ExecutionError(AlphaLabError):
    """Base exception for all Execution Engine errors."""

    pass


class ExecutionValidationError(ExecutionError):
    """Raised when an execution fails validation rules."""

    pass


class InvalidExecutionStateError(ExecutionError):
    """An execution moved where it could not go.

    Exported, and raised nowhere (V45-F15). Execution state is an append-only record and has no
    transition to refuse; a malformed execution is an :class:`ExecutionValidationError`.
    The name is kept by the 4.x contract.
    """

    pass
