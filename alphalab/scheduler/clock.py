"""Immutable clock abstractions for deterministic time handling."""

import time
from dataclasses import dataclass

from alphalab.common.instant import Instant
from alphalab.common.time import ClockProtocol

__all__ = [
    "BacktestClock",
    "ClockProtocol",
    "ClockState",
    "NanosecondClock",
    "SystemClock",
    "VirtualClock",
]


@dataclass(frozen=True, slots=True)
class ClockState:
    """Immutable representation of a clock's current moment in time."""

    current_time: float


@dataclass(frozen=True, slots=True)
class VirtualClock:
    """A deterministic clock driven entirely by external state progression."""

    _current_time: float

    def now(self) -> float:
        return self._current_time


@dataclass(frozen=True, slots=True)
class BacktestClock:
    """A clock specific to backtesting, functionally identical to VirtualClock."""

    _current_time: float

    def now(self) -> float:
        return self._current_time


class SystemClock:
    """A live monotonic system clock. Explicitly excluded from deterministic replays."""

    def now(self) -> float:
        return time.time()


class NanosecondClock:
    """The live system clock counted in whole nanoseconds (v4.4, ADR-0092).

    For a session whose feed is stamped in them. Excluded from deterministic
    replays, as :class:`SystemClock` is.
    """

    def now(self) -> Instant:
        return Instant(nanoseconds=time.time_ns())
