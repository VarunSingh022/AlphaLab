"""Domain exceptions for the Strategy Runtime."""

from alphalab.common.exceptions import AlphaLabError


class StrategyRuntimeError(AlphaLabError):
    """Base exception for all Strategy Runtime errors."""


class InvalidTransitionError(StrategyRuntimeError):
    """Raised when an invalid lifecycle transition is attempted."""


class InvalidIntentError(StrategyRuntimeError):
    """Raised when a strategy emits a malformed Intent."""


class StrategyValidationError(StrategyRuntimeError):
    """Raised when a strategy's declared definition is malformed.

    A blank identity, a parameter that is not a string, integer, float or
    boolean, or metadata that is not text: each would make a definition that
    cannot be serialized exactly or matched reliably.
    """


class HookExecutionError(StrategyRuntimeError):
    """A strategy's hook that failed.

    Exported, and raised nowhere (V45-F15): a hook that throws fails its strategy and not the
    run. Its name begins the text of the failure the run records
    (:attr:`~alphalab.runtime.run.RunState.strategy_failures`), which is where to look.

    A hook has no time limit: a run is single-threaded, so nothing outside a hook
    could stop it, and a host that needs one runs the run in a process it can end.
    The name is kept by the 4.x contract.
    """


class AdaptiveStateError(StrategyRuntimeError):
    """Raised when adaptive state, configuration or a rule's output is not usable.

    A configuration that does not match the state it is applied to, a rule whose
    identity differs from the configuration's, a payload the deterministic
    encoder cannot carry, a checkpoint whose identity does not recompute: each
    would let an adaptive strategy's behaviour stop being reconstructable, so
    each is refused rather than worked around.
    """


class AdaptiveOrderingError(AdaptiveStateError):
    """Raised when an observation arrives out of order or late.

    Adaptive state only moves forwards. An observation at or before the last one
    a state consumed cannot be folded in without rewriting history; the
    deterministic way to include it is to replay from a checkpoint taken before
    its position.
    """
