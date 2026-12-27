"""An instant in whole nanoseconds (v4.4, ADR-0092, ledger DAT-008).

Every instant of a run is a ``float`` of Unix seconds, which today tells two
moments apart when they are about a quarter of a microsecond from each other
(:func:`~alphalab.common.time.instant_resolution`). A feed stamped to the
nanosecond has a thousand moments in each microsecond, and to a float most of
them are one.

:class:`Instant` is a moment counted in whole nanoseconds since the Unix epoch
that stands wherever such a float does: on a quote, a bar, an order-book event,
an order, a fill, a schedule's entry. It *is* a number of seconds -- a ``float``,
the nearest one, to anything that asks no more of it -- and it carries the count
exactly beside it. A run keeps whichever it is given: **a decimal-second instant
is never turned into one of these, nor one of these into a decimal second,
except where a caller says so by name.** A run given floats is the run it always
was, to the byte.

What it is compared, added and written as
-----------------------------------------
* **Compared exactly**, with another instant or with any ``int`` or ``float``:
  two moments a nanosecond apart are two, in order; an instant equals a float
  when the float is exactly that number of seconds, as ``1_700_000_000.0`` is,
  and then hashes as it does.
* **Moved by a duration, it stays an instant**: ``instant + seconds`` and
  ``instant - seconds`` are the exact sum, to the nearest nanosecond (a tie to
  the even one). A duration that is not finite gives the float a float would.
* **The time between two is a float of seconds**, the nearest to the exact
  difference. One under ninety-seven days (``2**23`` seconds) is one nanosecond
  count and no other.
* **Divided into periods exactly**: ``//``, ``%``, ``divmod``, ``int``,
  ``round`` to a whole second and :func:`math.floor`, :func:`~math.ceil` and
  :func:`~math.trunc` read the count and not the nearest float, which for the
  last tenth of a microsecond of a second is the next one. A period is the whole
  number of nanoseconds it is written as, where it is written as one
  (:func:`whole_nanoseconds`): ``instant // 0.001`` counts milliseconds, though no
  float is a thousandth.
* **Written** as its count and its unit -- ``1700000000123456789ns`` -- by
  ``repr``, by ``str`` and in every payload. No number in a payload is one: a
  number is decimal seconds, as it always was, and a reader that knows no such
  text refuses it rather than reading a count of nanoseconds as seconds.
* Anything else -- a product, a quotient, ``float(instant)`` -- is a ``float``
  and is what the nearest float gives.
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from operator import is_ as _is
from typing import Any, Final, SupportsIndex, final, overload
from uuid import UUID

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.iso import read_datetime

__all__ = [
    "NANOSECONDS_PER_SECOND",
    "Instant",
    "datetime_at",
    "decimal_seconds",
    "decoded_instant",
    "finite_instant",
    "fraction_nanoseconds",
    "holds_whole_nanoseconds",
    "instant_key",
    "iso_moment",
    "just_after",
    "kept_instant",
    "read_instant",
    "restated",
    "restating",
    "rounded_beside_counted",
    "seconds_between",
    "stated_instant",
    "unplaced",
    "whole_nanoseconds",
    "with_instants_written",
]

#: Nanoseconds in a second.
NANOSECONDS_PER_SECOND: Final = 1_000_000_000

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)

#: How an instant is written: a count that no other text states, and its unit.
_TEXT: Final = re.compile(r"(-?[1-9][0-9]{0,27}|0)ns", re.ASCII)
#: The first count too long for it, three hundred billion years from the epoch.
_FARTHEST: Final = 10**28

#: An ISO 8601 date and time, taken apart: date and hour, minute, second, the
#: second's fraction to any number of places, and a UTC offset.
_ISO: Final = re.compile(
    r"(\d{4}-?(?:\d{2}-?\d{2}|W\d{2}-?\d)[Tt ]\d{2})(?:(:?\d{2})(?:(:?\d{2})(?:[.,](\d+))?)?)?"
    r"([Zz]|[+-]\d{2}(?::?\d{2}(?::?\d{2})?)?)?",
    re.ASCII,
)

#: A format that states how many decimal places to write, which a ``Decimal``
#: writes as a ``float`` is written.
_PLACES: Final = re.compile(r"(?:.?[<>=^])?[-+ ]?z?0?\d*,?\.\d+[fF%]", re.ASCII | re.DOTALL)

#: A ``Decimal`` is written by the rounding of whoever asks; a float by this one.
_ROUNDED_AS_A_FLOAT: Final = Context(rounding=ROUND_HALF_EVEN)

#: What a rational ``n / 10**9`` hashes by, so that an instant hashes as the
#: number it is (the numeric hash of the standard library's own numbers).
_MODULUS: Final = sys.hash_info.modulus
_INVERSE: Final = pow(NANOSECONDS_PER_SECOND, -1, _MODULUS)

#: What restates the seconds an older payload recorded, while its owner migrates
#: it (:mod:`alphalab.persistence.migrate`); nothing does at any other time.
_restate: Final[ContextVar[Callable[[float], Instant] | None]] = ContextVar(
    "alphalab_restate", default=None
)

#: Whether this process has made one. Until it has, no value can hold one, and
#: what looks for them -- a payload about to be written -- need not.
_made = False


def _half_even(numerator: int, denominator: int) -> int:
    """``numerator / denominator`` to the nearest integer, a tie to the even one."""

    quotient, remainder = divmod(numerator, denominator)
    twice = 2 * remainder
    return quotient + (twice > denominator or (twice == denominator and quotient % 2 == 1))


def _ratio(seconds: float) -> tuple[int, int]:
    """A finite number of seconds as nanoseconds, exactly: a numerator and a denominator."""

    numerator, denominator = seconds.as_integer_ratio()
    return numerator * NANOSECONDS_PER_SECOND, denominator


@final
class Instant(float):
    """A moment in whole nanoseconds since the Unix epoch, wherever an instant is a float.

    Made from a count, ``Instant(nanoseconds=1_700_000_000_123_456_789)``; from
    whole seconds and a count within them, :meth:`of`; from ISO 8601 text,
    :meth:`fromisoformat`; or from a float of decimal seconds, by one of the
    three names that say what becomes of its fraction: :meth:`exactly`,
    :meth:`nearest` and :meth:`recorded`.

    Attributes:
        nanoseconds: The count.

    Raises:
        AlphaLabValidationError: If ``nanoseconds`` is not an ``int``. A float is
            a number of decimal seconds, and is never read as a count.
    """

    __slots__ = ("nanoseconds",)

    nanoseconds: int

    def __new__(cls, *, nanoseconds: int) -> Instant:
        if type(nanoseconds) is not int:
            raise AlphaLabValidationError(
                f"An Instant counts whole nanoseconds, as an int; got {nanoseconds!r}. A number of "
                "decimal seconds becomes one by Instant.exactly, Instant.nearest or "
                "Instant.recorded, each of which says what becomes of its fraction."
            )
        if not -_FARTHEST < nanoseconds < _FARTHEST:
            raise AlphaLabValidationError("An Instant that far from the epoch is no date.")
        instant = float.__new__(cls, nanoseconds / NANOSECONDS_PER_SECOND)
        object.__setattr__(instant, "nanoseconds", nanoseconds)
        global _made
        _made = True
        return instant

    # -- made from something else -------------------------------------------

    @classmethod
    def of(cls, *, seconds: int, nanoseconds: int = 0) -> Instant:
        """``seconds`` whole seconds after the epoch, and ``nanoseconds`` more."""

        if type(seconds) is not int:
            raise AlphaLabValidationError(
                f"Instant.of takes whole seconds, as an int; got {seconds!r}. Decimal seconds "
                "become an Instant by Instant.exactly, Instant.nearest or Instant.recorded."
            )
        return cls(nanoseconds=seconds * NANOSECONDS_PER_SECOND + nanoseconds)

    @classmethod
    def exactly(cls, seconds: float) -> Instant:
        """The moment ``seconds`` names, when that is a whole number of nanoseconds.

        Every whole second is, and every multiple of ``1/512`` of one. Few other
        fractions are: ``1_700_000_000.1`` is a float 95 nanoseconds from the
        tenth of a second it was written as.

        Raises:
            AlphaLabValidationError: If it is not, or is no finite number.
                Nothing is rounded.
        """

        if type(seconds) is cls:
            return seconds
        numerator, denominator = _ratio(_finite(seconds))
        count, remainder = divmod(numerator, denominator)
        if remainder:
            raise AlphaLabValidationError(
                f"{seconds!r} seconds is not a whole number of nanoseconds. Say which moment is "
                "meant: Instant.nearest(...) for the nanosecond nearest the float, or "
                "Instant.recorded(..., resolution=...) for the one its source recorded."
            )
        return cls(nanoseconds=count)

    @classmethod
    def nearest(cls, seconds: float) -> Instant:
        """The whole nanosecond nearest the float ``seconds``, a tie to the even one.

        Nearest *the float*, which is not the moment its source stamped: a float
        at today's epoch is within about 0.12 microseconds of what was rounded
        to it, and which nanosecond that was is gone. :meth:`recorded` gives
        that moment back where the source's own resolution is known.
        """

        if type(seconds) is cls:
            return seconds
        return cls(nanoseconds=_half_even(*_ratio(_finite(seconds))))

    @classmethod
    def recorded(cls, seconds: float, *, resolution: int) -> Instant:
        """The moment a source stamped every ``resolution`` nanoseconds rounded to ``seconds``.

        A source stamping microseconds (``resolution=1_000``) had its instants
        rounded to the nearest float when they were read; each float then stands
        for one microsecond and no other, and this is it, exactly.

        Raises:
            AlphaLabValidationError: If no multiple of ``resolution`` rounds to
                ``seconds`` -- the source was not stamped at it -- or more than
                one does, because floats there are too far apart to tell them
                apart: at today's epoch, a resolution finer than about 0.24
                microseconds. What a float lost is never guessed.
        """

        if type(resolution) is not int or resolution < 1:
            raise AlphaLabValidationError(
                f"A resolution is a whole number of nanoseconds, at least one; got {resolution!r}."
            )
        held = _finite(seconds)
        if type(seconds) is cls:
            if seconds.nanoseconds % resolution:
                raise AlphaLabValidationError(
                    f"{seconds!r} is not a multiple of {resolution} nanoseconds."
                )
            return seconds
        numerator, denominator = _ratio(held)
        nearest = _half_even(numerator, denominator * resolution)
        found = [
            count * resolution
            for count in (nearest - 1, nearest, nearest + 1)
            if count * resolution / NANOSECONDS_PER_SECOND == held
        ]
        if len(found) == 1:
            return cls(nanoseconds=found[0])
        spacing = math.ulp(held) * NANOSECONDS_PER_SECOND
        if not found:
            raise AlphaLabValidationError(
                f"{seconds!r} is the float of no instant stamped every {resolution} nanoseconds: "
                "its source was not stamped at that resolution."
            )
        raise AlphaLabValidationError(
            f"{seconds!r} stands for more than one instant stamped every {resolution} "
            f"nanoseconds: floats there are {spacing:.0f} nanoseconds apart. Which one it was "
            "was lost when it was rounded, and is not guessed."
        )

    @classmethod
    def from_datetime(cls, moment: datetime, *, nanoseconds: int = 0) -> Instant:
        """The moment a timezone-aware ``moment`` names, and ``nanoseconds`` more.

        A :class:`~datetime.datetime` carries microseconds; ``nanoseconds`` is
        what it could not.
        """

        if moment.utcoffset() is None:
            raise AlphaLabValidationError(
                f"{moment!r} names no moment: it is a wall clock with no zone."
            )
        elapsed = moment.astimezone(UTC) - _EPOCH
        microseconds = (elapsed.days * 86_400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
        return cls(nanoseconds=microseconds * 1_000 + nanoseconds)

    @classmethod
    def fromisoformat(cls, text: str) -> Instant:
        """The moment an ISO 8601 ``text`` with a UTC offset names, to nine places.

        Raises:
            AlphaLabValidationError: If it is no such text, names no offset, or
                states a fraction finer than a nanosecond.
        """

        moment, nanoseconds = iso_moment(text)
        if moment.utcoffset() is None:
            raise AlphaLabValidationError(f"{text!r} states no UTC offset, so it names no moment.")
        return cls.from_datetime(moment, nanoseconds=nanoseconds)

    @classmethod
    def parse(cls, text: str) -> Instant:
        """What ``repr`` of an instant writes, ``1700000000123456789ns``, read back.

        Raises:
            AlphaLabValidationError: If ``text`` is anything else.
        """

        found = _TEXT.fullmatch(text)
        if found is None:
            raise AlphaLabValidationError(
                f"{text!r} is not an instant in whole nanoseconds, written as a count and 'ns'."
            )
        return cls(nanoseconds=int(found.group(1)))

    # -- read ----------------------------------------------------------------

    def isoformat(self) -> str:
        """The moment in UTC as ISO 8601 with nine places: ``2023-11-14T22:13:20.123456789Z``.

        Raises:
            AlphaLabValidationError: If it is in no year from 1 to 9999.
        """

        seconds, fraction = divmod(self.nanoseconds, NANOSECONDS_PER_SECOND)
        try:
            whole = _EPOCH + timedelta(seconds=seconds)
        except OverflowError:
            raise AlphaLabValidationError(f"{self!r} is in no year a date is written in.") from None
        return f"{whole.replace(tzinfo=None).isoformat()}.{fraction:09d}Z"

    def as_integer_ratio(self) -> tuple[int, int]:
        """The exact number of seconds as two integers in lowest terms."""

        shared = math.gcd(self.nanoseconds, NANOSECONDS_PER_SECOND)
        return self.nanoseconds // shared, NANOSECONDS_PER_SECOND // shared

    def __repr__(self) -> str:
        return f"{self.nanoseconds}ns"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        """As a float of seconds is written by ``spec``, and :meth:`__repr__`'s text with none.

        To a stated number of decimal places the digits are the exact moment's:
        ``f"{instant:.9f}"`` is every one it has. By any other ``spec`` it is
        written as its nearest float is.
        """

        if not spec:
            return repr(self)
        if _PLACES.fullmatch(spec) is None:
            return format(float(self), spec)
        with localcontext(_ROUNDED_AS_A_FLOAT):
            return format(decimal_seconds(self), spec)

    def __hash__(self) -> int:
        held = abs(self.nanoseconds) * _INVERSE % _MODULUS
        return held if self.nanoseconds >= 0 else -held

    # -- compared --------------------------------------------------------------

    def _against(self, other: float) -> int | None:
        """Minus one, zero or one: this instant beside a number. ``None`` beside NaN."""

        if isinstance(other, int):
            mine, theirs = self.nanoseconds, other * NANOSECONDS_PER_SECOND
        else:
            held = float(self)
            if held != other:
                # Rounding to the nearest float keeps order: two floats that
                # differ say which of the exact numbers is the greater.
                return None if other != other else -1 if held < other else 1
            theirs, scale = _ratio(other)
            mine = self.nanoseconds * scale
        return (mine > theirs) - (mine < theirs)

    def __eq__(self, other: object) -> bool:
        if type(other) is Instant:
            return self.nanoseconds == other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) == 0

    def __ne__(self, other: object) -> bool:
        if type(other) is Instant:
            return self.nanoseconds != other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) != 0

    def __lt__(self, other: float) -> bool:
        if type(other) is Instant:
            return self.nanoseconds < other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) == -1

    def __le__(self, other: float) -> bool:
        if type(other) is Instant:
            return self.nanoseconds <= other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) in (-1, 0)

    def __gt__(self, other: float) -> bool:
        if type(other) is Instant:
            return self.nanoseconds > other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) == 1

    def __ge__(self, other: float) -> bool:
        if type(other) is Instant:
            return self.nanoseconds >= other.nanoseconds
        if not isinstance(other, int | float):
            return NotImplemented
        return self._against(other) in (0, 1)

    # -- moved ---------------------------------------------------------------

    def __add__(self, seconds: float) -> float:
        if type(seconds) is int:
            return Instant(nanoseconds=self.nanoseconds + seconds * NANOSECONDS_PER_SECOND)
        if not isinstance(seconds, int | float):
            return NotImplemented
        if not math.isfinite(seconds):
            return float(self) + seconds
        numerator, denominator = _ratio(seconds)
        return Instant(
            nanoseconds=_half_even(self.nanoseconds * denominator + numerator, denominator)
        )

    __radd__ = __add__

    def __sub__(self, other: float) -> float:
        if type(other) is Instant:
            return (self.nanoseconds - other.nanoseconds) / NANOSECONDS_PER_SECOND
        if not isinstance(other, int | float):
            return NotImplemented
        return self + -other

    def __rsub__(self, other: float) -> float:
        if not isinstance(other, int | float):
            return NotImplemented
        if not math.isfinite(other):
            return other - float(self)
        numerator, denominator = _ratio(other)
        return (numerator - self.nanoseconds * denominator) / (denominator * NANOSECONDS_PER_SECOND)

    def __neg__(self) -> Instant:
        return Instant(nanoseconds=-self.nanoseconds)

    def __pos__(self) -> Instant:
        return self

    def __abs__(self) -> Instant:
        return self if self.nanoseconds >= 0 else -self

    # -- divided into periods ----------------------------------------------------

    def __divmod__(self, period: float) -> tuple[float, float]:
        if not isinstance(period, int | float):
            return NotImplemented
        if not math.isfinite(period):
            return divmod(float(self), period)
        step = whole_nanoseconds(period)
        if step is not None:
            whole, left = divmod(self.nanoseconds, step)
            return float(whole), left / NANOSECONDS_PER_SECOND
        times, rest = divmod(Fraction(*self.as_integer_ratio()), Fraction(period))
        return float(times), float(rest)

    def __floordiv__(self, period: float) -> float:
        if not isinstance(period, int | float):
            return NotImplemented
        return divmod(self, period)[0]

    def __mod__(self, period: float) -> float:
        if not isinstance(period, int | float):
            return NotImplemented
        return divmod(self, period)[1]

    def __floor__(self) -> int:
        return self.nanoseconds // NANOSECONDS_PER_SECOND

    def __ceil__(self) -> int:
        return -(-self.nanoseconds // NANOSECONDS_PER_SECOND)

    def __trunc__(self) -> int:
        return self.__floor__() if self.nanoseconds >= 0 else self.__ceil__()

    __int__ = __trunc__

    @overload
    def __round__(self, ndigits: None = None, /) -> int: ...
    @overload
    def __round__(self, ndigits: SupportsIndex, /) -> float: ...
    def __round__(self, ndigits: SupportsIndex | None = None, /) -> float:
        if ndigits is None:
            return _half_even(self.nanoseconds, NANOSECONDS_PER_SECOND)
        places = ndigits.__index__()
        if places >= 9:
            return self
        step: int = 10 ** (9 - places)
        return Instant(nanoseconds=_half_even(self.nanoseconds, step) * step)

    def is_integer(self) -> bool:
        return self.nanoseconds % NANOSECONDS_PER_SECOND == 0

    # -- kept as it is ---------------------------------------------------------

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"An Instant does not change: {name!r} cannot be set.")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"An Instant does not change: {name!r} cannot be deleted.")

    def __copy__(self) -> Instant:
        return self

    def __deepcopy__(self, memo: object) -> Instant:
        return self

    def __reduce__(self) -> tuple[Any, ...]:
        return _rebuilt, (self.nanoseconds,)


def _rebuilt(nanoseconds: int) -> Instant:
    return Instant(nanoseconds=nanoseconds)


def _finite(seconds: float) -> float:
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        raise AlphaLabValidationError(f"An instant is a number of seconds, got {seconds!r}.")
    if not math.isfinite(seconds):
        raise AlphaLabValidationError(f"{seconds!r} seconds is no moment.")
    return float(seconds) if type(seconds) is Instant else seconds


def fraction_nanoseconds(digits: str, text: str, *, places: int = 9) -> int:
    """The nanoseconds a decimal fraction's ``digits`` state, of a unit of ``10**places``.

    Raises:
        AlphaLabValidationError: If a digit past ``places`` is not zero, naming
            ``text``: nothing finer than a nanosecond is dropped unsaid.
    """

    if digits[places:].strip("0"):
        raise AlphaLabValidationError(f"{text!r} states a moment finer than a nanosecond.")
    return int(digits[:places].ljust(places, "0") or "0")


def iso_moment(text: str) -> tuple[datetime, int]:
    """An ISO 8601 date and time to its whole second, and the nanoseconds past it.

    A ``datetime`` keeps the first six digits of a fraction and drops the rest;
    this reads them all. The ``datetime`` has a zone when ``text`` states an
    offset, and is a wall clock when it does not.

    Raises:
        AlphaLabValidationError: If it is no such text, or states a fraction
            finer than a nanosecond.
    """

    found = _ISO.fullmatch(text.strip())
    if found is None:
        raise AlphaLabValidationError(f"{text!r} is not an ISO 8601 date and time.")
    hour, minute, second, fraction, offset = (part or "" for part in found.groups())
    if hour.endswith("24") and fraction.strip("0"):
        raise AlphaLabValidationError(f"{text!r} names no moment: it is past the end of its day.")
    try:
        moment = read_datetime(
            f"{hour}{minute}{second}{'+00:00' if offset in ('Z', 'z') else offset}"
        )
    except ValueError as error:
        raise AlphaLabValidationError(f"{text!r} names no moment: {error}.") from None
    return moment, fraction_nanoseconds(fraction, text)


def whole_nanoseconds(seconds: float) -> int | None:
    """The whole number of nanoseconds a duration is written as, or ``None`` if it is none.

    ``0.001`` is a million of them: what the number says as it is written, and not
    what the float nearest it is, which is a little more. ``1 / 3`` is none, and
    neither is a duration that is not finite.
    """

    if type(seconds) is Instant:
        return seconds.nanoseconds
    if not math.isfinite(seconds):
        return None
    stated = Fraction(repr(seconds)) * NANOSECONDS_PER_SECOND
    return stated.numerator if stated.denominator == 1 else None


def decimal_seconds(seconds: float) -> Decimal:
    """``seconds`` as the decimal it is written as, the same on every platform.

    A float is the decimal its ``repr`` states: the shortest that is no other
    float, which is what its source meant by it. An :class:`Instant` is its
    count, every digit of it. Of one moment held both ways the two agree to as
    many places as the float's text has -- seven, today -- and it is the count
    that has the rest. For arithmetic that is decimal throughout: a decimal made
    of ``float(instant)`` is the nearest float's, and ``Decimal(repr(instant))``
    is refused.
    """

    if type(seconds) is not Instant:
        return Decimal(repr(seconds))
    whole, fraction = divmod(abs(seconds.nanoseconds), NANOSECONDS_PER_SECOND)
    places = f"{fraction:09d}".rstrip("0") or "0"
    return Decimal(f"{'-' if seconds.nanoseconds < 0 else ''}{whole}.{places}")


def seconds_between(earlier: float, later: float) -> float:
    """The time from ``earlier`` to ``later``, as a ``float`` of seconds however each is held.

    ``later - earlier``, where both count nanoseconds or neither does. Where one
    does and the other is a float -- a book continued from a state older than its
    records' counts -- subtracting cannot know that the float is an instant and
    not a duration, and gives an :class:`Instant`. What a record keeps, or a
    message states, as a time is made by this.
    """

    return float(later - earlier)


def instant_key(instant: float) -> str:
    """The one text of a moment, however it is held: what a key or an identifier names it by.

    The float's own text where a float is that moment exactly, as every whole
    second is, and the count where none is. Two instants that compare equal have
    one key; ``repr`` says which of the two forms it is as well.
    """

    if type(instant) is Instant and float(instant) == instant:
        return repr(float(instant))
    return repr(instant)


def kept_instant(value: float) -> float:
    """``value`` as an instant: itself when it counts nanoseconds, else a ``float`` of seconds."""

    return value if type(value) is Instant else float(value)


def stated_instant(value: Any) -> Any:
    """``value`` read back where it is the text of a count, and as it is where it is not.

    For a reader that hands what it finds to the type that checks it: an instant
    of decimal seconds, ``None``, or anything the type will refuse. Every reader
    of a recorded instant reads it through this, so it is also where a migration
    restates one.
    """

    if type(value) is str:
        found = _TEXT.fullmatch(value)
        return value if found is None else Instant(nanoseconds=int(found.group(1)))
    restate = _restate.get()
    if restate is None or isinstance(value, bool) or not isinstance(value, int | float):
        return value
    return restate(float(value)) if math.isfinite(value) and type(value) is not Instant else value


@contextmanager
def restating(restate: Callable[[float], Instant]) -> Generator[None]:
    """Every number of seconds read as a recorded instant within is what ``restate`` makes it."""

    token = _restate.set(restate)
    try:
        yield
    finally:
        _restate.reset(token)


def restated() -> bool:
    """Whether what is being read is being migrated: its instants are not as it states them."""

    return _restate.get() is not None


def rounded_beside_counted(instants: Iterable[float]) -> float | None:
    """The first of ``instants`` that no order places among the others, or ``None``.

    A float is compared as exactly the number it is. Where that is a whole number
    of nanoseconds it is that moment; where it is not, it was rounded from the
    moment its source stamped, and beside one that is counted which of the two
    comes first is an accident of the rounding. Floats alone, and counts alone,
    are in order.
    """

    if not _made:
        return None
    counted, rounded = False, None
    for instant in instants:
        if type(instant) is Instant:
            counted = True
        elif rounded is None and math.isfinite(instant):
            numerator, denominator = _ratio(instant)
            if numerator % denominator:
                rounded = instant
        if counted and rounded is not None:
            return rounded
    return None


def unplaced(what: str, rounded: float) -> str:
    """Why ``what``, at a float :func:`rounded_beside_counted` found, is refused."""

    return (
        f"{what} is at {rounded!r}, a number of decimal seconds that is no whole number of "
        "nanoseconds, beside instants that count them. It was rounded from the moment it names, "
        "so which of two it comes before would be an accident of the rounding. State it as an "
        "Instant: read from its source by an exact TimestampFormat, or made of the float by "
        "Instant.recorded(..., resolution=...) or Instant.nearest."
    )


def read_instant(value: Any) -> float:
    """``float(value)`` for a recorded instant: a count of nanoseconds is read as one.

    Of the text ``repr`` writes -- a count, or a float of decimal seconds -- or
    of a number, as :func:`kept_instant`.

    Raises:
        ValueError, TypeError: If ``value`` is neither.
    """

    return kept_instant(stated_instant(value))


def finite_instant(value: Any, field_name: str) -> float:
    """:func:`read_instant`, refused unless it is finite: no state persisted holds one that is not.

    Raises:
        AlphaLabValidationError: If ``value`` is not finite.
        ValueError, TypeError: If ``value`` is no instant at all.
    """

    instant = read_instant(value)
    if not math.isfinite(instant):
        raise AlphaLabValidationError(f"{field_name} must be finite, got {value!r}")
    return instant


def just_after(instant: float) -> float:
    """The first moment after ``instant`` that can be told from it: the end of a span that holds it.

    A nanosecond later, for one that counts them; the next float, for one that
    does not.
    """

    if type(instant) is Instant:
        return Instant(nanoseconds=instant.nanoseconds + 1)
    return math.nextafter(instant, math.inf)


def decoded_instant(value: object) -> float | None:
    """The instant a payload's ``value`` states, or ``None`` if it states none.

    A number is decimal seconds; text is a count of nanoseconds, exactly as
    ``repr`` writes one. Nothing else is an instant, and no number is a count.
    """

    stated = stated_instant(value)
    if isinstance(stated, bool) or not isinstance(stated, int | float):
        return None
    return kept_instant(stated)


def datetime_at(instant: float, zone: tzinfo) -> datetime:
    """The wall clock in ``zone`` at ``instant``.

    What :meth:`datetime.datetime.fromtimestamp` gives for a float. For an
    :class:`Instant`, the microsecond the moment falls in: the nearest float to
    the last nanoseconds before midnight is midnight, and the date the next.
    """

    if type(instant) is not Instant:
        return datetime.fromtimestamp(instant, zone)
    return (_EPOCH + timedelta(microseconds=instant.nanoseconds // 1_000)).astimezone(zone)


def with_instants_written(value: Any) -> Any:
    """``value`` with each :class:`Instant` a JSON encoder would meet in it as its text.

    An encoder writes a ``float`` of any class as the nearest decimal, and asks
    nobody: an instant it met bare would lose its last three digits unseen. This
    is what every payload passes on its way there. A container holding none is
    given back as it is, and a process that has made none is not looked through.
    """

    return _written(value) if _made else value


def _written(value: Any) -> Any:
    if type(value) is Instant:
        return repr(value)
    if isinstance(value, dict):
        entries = [(_written(key), _written(item)) for key, item in value.items()]
        same = all(
            key is k and item is i
            for (key, item), (k, i) in zip(entries, value.items(), strict=True)
        )
        return value if same else dict(entries)
    if isinstance(value, list | tuple):
        items = [_written(item) for item in value]
        return value if all(map(_is, items, value)) else items
    return value


def holds_whole_nanoseconds(value: Any) -> bool:
    """Whether an :class:`Instant` is anywhere in ``value``: what decides a payload's version.

    Looks through dataclasses, mappings, sequences, sets and what a value
    declares as its serializable projection, as the serializer does -- but not
    through ``metadata``, which is text a payload carries as it was given: a
    reader gets the text back, and could not say what the writer had held. A
    process that has made no :class:`Instant` is answered at once.
    """

    if not _made:
        return False
    pending = [value]
    while pending:
        held = pending.pop()
        kind = type(held)
        if kind is Instant:
            return True
        if kind in _HOLDS_NONE or isinstance(held, type):
            continue
        projection = getattr(kind, "__serializable__", None)
        if projection is not None:
            pending.append(projection(held))
        elif is_dataclass(held):
            pending.extend(
                getattr(held, item.name) for item in fields(held) if item.name != _AS_GIVEN
            )
        elif isinstance(held, Mapping):
            pending.extend(item for key, item in held.items() if key != _AS_GIVEN)
            pending.extend(held)
        elif isinstance(held, AppendOnlyLog | Sequence | frozenset | set) and not isinstance(
            held, str | bytes
        ):
            pending.extend(held)
    return False


#: The one field a payload carries as whoever wrote it gave it, never decoded.
_AS_GIVEN: Final = "metadata"

#: The types that hold nothing: passed over by one lookup.
_HOLDS_NONE: Final = frozenset(
    {str, int, float, bool, type(None), bytes, Decimal, UUID, date, datetime}
)
