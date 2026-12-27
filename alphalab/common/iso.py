"""ISO 8601 dates and times read alike on every Python AlphaLab supports (v4.4, V44-F68).

What ``datetime.fromisoformat`` reads is not one thing. CPython 3.14 reads the hour ``24`` as
the midnight that ends the day, and 3.12 and 3.13 refuse it: a file stamped
``2024-01-01T24:00:00`` was read on one host and refused on another, and a session closing at
``24:00`` closed at ``00:00``, the other end of its day. 3.12 and 3.13 read ``T10.5`` as half a
second past ten, where the standard has half past, and 3.14 refuses it.

So the forms that are read are stated here. A date, and with it a time to the hour, the minute
or the second, a fraction of a second, and an offset; the hour 24 with nothing past it is the
next midnight, as the standard has it. Everything else is refused, everywhere. A time of day
alone is never hour 24: which midnight that is takes a date to say.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Final

__all__ = ["read_datetime", "read_time"]

_CLOCK: Final = (
    r"\d\d(?::\d\d(?::\d\d(?:[.,]\d+)?)?)?",
    r"\d\d\d\d(?:\d\d(?:[.,]\d+)?)?",
)
_OFFSET: Final = rf"Z|[+-](?:{'|'.join(_CLOCK)})"
_TIME: Final = re.compile(rf"T?(?:{'|'.join(_CLOCK)})(?:{_OFFSET})?", re.ASCII)
#: A calendar or a week date; then, if any, what separates it from its time, the time, and an
#: offset.
_MOMENT: Final = re.compile(
    r"(?P<day>\d{4}-\d\d-\d\d|\d{8}|\d{4}-W\d\d(?:-\d)?|\d{4}W\d\d\d?)"
    rf"(?:(?P<between>\D)(?P<clock>{'|'.join(_CLOCK)})(?P<offset>{_OFFSET})?)?",
    re.ASCII,
)
_NOTHING_PAST_24: Final = re.compile(r"24[0:.,]*", re.ASCII)


def read_datetime(text: str) -> datetime:
    """The date and time ``text`` states, in the forms this module's docstring gives.

    Raises:
        ValueError: If it is in none of them, names no day or no time, or is hour 24 with
            anything past it.
    """

    found = _MOMENT.fullmatch(text)
    if found is None:
        raise ValueError(f"Invalid isoformat string: {text!r}")
    clock = found["clock"]
    if clock is None or not _NOTHING_PAST_24.fullmatch(clock):
        if clock is not None and clock.startswith("24"):
            raise ValueError(f"{text!r} is past the end of its day.")
        return datetime.fromisoformat(text)
    began = f"{found['day']}{found['between']}00{clock[2:]}{found['offset'] or ''}"
    try:
        return datetime.fromisoformat(began) + timedelta(days=1)
    except OverflowError as error:
        raise ValueError(f"{text!r} ends the last day there is.") from error


def read_time(text: str) -> time:
    """The time of day ``text`` states, in the forms this module's docstring gives.

    Raises:
        ValueError: If it is in none of them, or is hour 24.
    """

    if _TIME.fullmatch(text) is None or text.removeprefix("T").startswith("24"):
        raise ValueError(f"{text!r} is no time of day.")
    return time.fromisoformat(text)
