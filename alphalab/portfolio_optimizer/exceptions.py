"""Domain exceptions for the Portfolio Engine."""

from alphalab.common.exceptions import AlphaLabError


class PortfolioEngineError(AlphaLabError):
    """Base exception for all Portfolio Engine errors."""


class PortfolioValidationError(PortfolioEngineError):
    """Raised when portfolio data or constraints fail structural validation."""


class OptimizationError(PortfolioEngineError):
    """Raised when an analytical optimization routine fails (e.g., singular matrix)."""


class ConstraintViolationError(PortfolioEngineError):
    """Raised when a portfolio's weights violate strict constraints."""


class InvalidPortfolioStateError(PortfolioEngineError):
    """A portfolio moved where it could not go.

    Exported, and raised nowhere (V45-F15). A portfolio here has no lifecycle to move through, and a
    malformed one is a :class:`PortfolioValidationError`.
    The name is kept by the 4.x contract.
    """


class BackendDisagreementError(OptimizationError):
    """Raised when an array backend's answer and the core's disagree beyond a stated tolerance.

    v4.3 (ADR-0057): the cross-check that holds a backend to the core's
    reference on a researcher's own problem -- see
    :func:`~alphalab.portfolio_optimizer.construction.construct_cross_checked`.
    """


class ConstructionInputError(PortfolioValidationError):
    """Raised when a construction problem is malformed (v3.8).

    Missing, non-finite, mis-sized, currency- or period-inconsistent inputs,
    a covariance that is not positive definite, or a constraint an objective
    cannot express. A well-formed problem whose constraints cannot all hold is
    *not* this error: it is an ordinary ``INFEASIBLE`` result, because a
    refused allocation is an outcome a caller plans for, not a mistake in the
    request.
    """
