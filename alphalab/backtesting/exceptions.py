"""Domain exceptions for the Backtesting Engine."""

from alphalab.common.exceptions import AlphaLabError
from alphalab.market.exceptions import UnsupportedRecordError


class BacktestError(AlphaLabError):
    """Base exception for all Backtesting Engine errors."""


class DatasetValidationError(BacktestError):
    """Raised when a market dataset is empty, unordered, or ambiguous."""


class EpisodeError(BacktestError):
    """Raised when an episode is refused: its spec, its seed, or a step (ADR-0069)."""


__all__ = ["BacktestError", "DatasetValidationError", "EpisodeError", "UnsupportedRecordError"]
