"""Shared time helpers, and the precision of an instant.

What an instant is, and how finely it can be told apart
--------------------------------------------------------
Every instant on the execution path -- a record's timestamp, an order's, a fill's
-- is a number of Unix seconds, held as its source stated it, in one of two ways
(ledger DAT-008):

* a plain ``float``, which is what every state, snapshot and identity since v1
  carries. Its resolution is the spacing of IEEE 754 doubles at the instant,
  which :func:`instant_resolution` reports: about 0.24 microseconds at current
  epochs (``2**-22`` seconds from ``2**30`` to ``2**31`` Unix seconds, 10 January
  2004 to 19 January 2038), fine enough for a microsecond feed and far too coarse
  for a nanosecond one;
* an :class:`~alphalab.common.instant.Instant` (v4.4, ADR-0092): a whole count of
  nanoseconds, exactly, which is still a ``float`` to whatever asks no more of it.

So two events a nanosecond feed tells apart can carry the same float, and carry
two instants when they are read as counts. The library orders records by neither
alone: market records are processed in the order the dataset or source delivers
them -- that order is the sequence, and their instants must not go back along it
-- and a venue's reports are ordered by the venue's own sequence numbers where it
numbers them (:class:`~alphalab.broker.lifecycle.VenueEvent`, v3.11). Data quality
reports two rows that land on one instant as a duplicate instant rather than
guessing which came first.
"""

import math
from datetime import UTC, datetime
from typing import Protocol

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant


class ClockProtocol(Protocol):
    """Anything that says what the time is now, as an instant in Unix seconds.

    One protocol, which the scheduler's clocks implement and a strategy's
    context reads. Until v3.13 the scheduler and the strategy runtime each
    defined their own under this name, structurally identical (ledger API-001).
    """

    def now(self) -> float: ...


def instant_resolution(instant: float) -> float:
    """The smallest step an instant can take at ``instant``, in seconds.

    A float's is the spacing of doubles there (:func:`math.ulp`): ``2**-22``
    seconds, about 0.24 microseconds, for any instant from 10 January 2004 to 19
    January 2038. An :class:`~alphalab.common.instant.Instant`'s is a nanosecond,
    whenever it is. Two moments closer than this are the same instant. See the
    module docstring.
    """

    return 1e-9 if type(instant) is Instant else math.ulp(instant)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""

    return datetime.now(UTC)


def ensure_timezone_aware(value: datetime, field_name: str = "timestamp") -> datetime:
    """Validate and return a timezone-aware datetime."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise AlphaLabValidationError(f"{field_name} must be timezone-aware")
    return value


def to_utc(value: datetime) -> datetime:
    """Convert a timezone-aware datetime to UTC."""

    return ensure_timezone_aware(value).astimezone(UTC)
