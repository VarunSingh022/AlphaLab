"""An instant in whole nanoseconds, wherever an instant is a float (v4.4, ADR-0092, DAT-008).

What the type promises on its own: it is made only by saying what it is made of,
it is ordered, moved, divided and hashed as exactly the moment it is, and it is
written as text no older reader takes for a number of seconds. The arithmetic is
held to :class:`~fractions.Fraction`, which is exact, over a seeded sample.
"""

from __future__ import annotations

import copy
import json
import math
import operator
import pickle
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal, localcontext
from fractions import Fraction
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import (
    NANOSECONDS_PER_SECOND,
    Instant,
    datetime_at,
    decimal_seconds,
    decoded_instant,
    finite_instant,
    holds_whole_nanoseconds,
    instant_key,
    just_after,
    kept_instant,
    read_instant,
    rounded_beside_counted,
    seconds_between,
    stated_instant,
    whole_nanoseconds,
    with_instants_written,
)

#: 14 November 2023, 22:13:20.123456789 UTC: no float is within 40 ns of it.
COUNT = 1_700_000_000_123_456_789
AT = Instant(nanoseconds=COUNT)

COMPARISONS: tuple[Callable[[Any, Any], bool], ...] = (
    operator.eq,
    operator.ne,
    operator.lt,
    operator.le,
    operator.gt,
    operator.ge,
)

BASES = (0, 1, -1, 10**9, COUNT, -COUNT, 1_700_000_000 * 10**9, 2**53, 2**62, 10**27)


def _some(rng: random.Random) -> Instant:
    near = rng.choice((0, 1, -1, 119, 120, 238, 239, 10**6, rng.randrange(-(10**9), 10**9)))
    return Instant(nanoseconds=rng.choice(BASES) + near)


def _beside(rng: random.Random, instant: Instant) -> float:
    """A number that is, or nearly is, the instant, held any way a caller may hold one."""

    count = instant.nanoseconds
    return rng.choice(
        (
            Instant(nanoseconds=count + rng.choice((0, 1, -1))),
            _some(rng),
            float(instant),
            math.nextafter(float(instant), rng.choice((-math.inf, math.inf))),
            count // NANOSECONDS_PER_SECOND,
            rng.choice((True, False, 0.5, 1.5)),
        )
    )


def _exact(value: float) -> Fraction:
    if type(value) is Instant:
        return Fraction(value.nanoseconds, NANOSECONDS_PER_SECOND)
    return Fraction(value)


# --------------------------------------------------------------------------- #
# Compared, hashed, moved and divided as the moment it is
# --------------------------------------------------------------------------- #


def test_every_comparison_is_the_exact_one() -> None:
    rng = random.Random(4_092)
    for _ in range(6_000):
        mine = _some(rng)
        other = _beside(rng, mine)
        for compare in COMPARISONS:
            assert compare(mine, other) is compare(_exact(mine), _exact(other)), (mine, other)
            assert compare(other, mine) is compare(_exact(other), _exact(mine)), (mine, other)
        if mine == other:
            assert hash(mine) == hash(other), (mine, other)


def test_an_instant_is_ordered_beside_the_infinities_and_never_beside_nan() -> None:
    assert -math.inf < AT < math.inf
    assert not math.inf < AT
    assert math.inf != AT
    for compare in COMPARISONS:
        assert compare(AT, math.nan) is (compare is operator.ne)
        assert compare(math.nan, AT) is (compare is operator.ne)


def test_two_moments_a_nanosecond_apart_are_two_where_floats_have_one() -> None:
    later = Instant(nanoseconds=COUNT + 1)
    assert float(AT) == float(later)
    assert later > AT
    assert len({AT, later}) == 2
    assert sorted([later, AT]) == [AT, later]


def test_an_instant_is_the_float_that_is_exactly_it_and_no_other() -> None:
    whole = Instant.of(seconds=1_700_000_000)
    assert whole == 1_700_000_000.0 == 1_700_000_000 == whole
    counted: dict[float, str] = {whole: "found"}
    stated: dict[float, str] = {1_700_000_000.0: "found"}
    assert counted[1_700_000_000.0] == stated[whole] == "found"
    assert float(AT) != AT
    assert AT != "1700000000123456789ns"
    assert Decimal("1700000000.123456789") != AT


def test_it_is_not_ordered_beside_what_is_no_number() -> None:
    for compare in COMPARISONS[2:]:
        with pytest.raises(TypeError):
            compare(AT, "later")


def test_a_duration_moves_it_exactly_and_to_the_nearest_nanosecond() -> None:
    rng = random.Random(8_144)
    for _ in range(3_000):
        mine = _some(rng)
        seconds = rng.choice((0.1, 1e-9, 2.5e-9, 1.5e-9, 1 / 3, 60.0, -0.25, 7, rng.random()))
        moved = mine + seconds
        assert type(moved) is Instant
        assert moved.nanoseconds == round((_exact(mine) + _exact(seconds)) * 10**9)
        assert seconds + mine == moved
        back = mine - seconds
        assert type(back) is Instant
        assert back.nanoseconds == round((_exact(mine) - _exact(seconds)) * 10**9)
    assert AT + math.inf == math.inf
    assert AT - math.inf == -math.inf
    assert math.isnan(AT + math.nan)


def test_the_time_between_two_is_a_float_of_seconds() -> None:
    elapsed = Instant(nanoseconds=COUNT + 1) - AT
    assert type(elapsed) is float
    assert elapsed == 1e-9
    rng = random.Random(12)
    for _ in range(3_000):
        # Under 2**23 seconds, one float for each count: none is lost.
        apart = rng.randrange(1 - 2**23 * 10**9, 2**23 * 10**9)
        between = Instant(nanoseconds=COUNT + apart) - AT
        assert between == apart / NANOSECONDS_PER_SECOND
        assert Instant.recorded(between, resolution=1).nanoseconds == apart
    past = COUNT + 2**23 * 10**9
    assert len({Instant(nanoseconds=past + k) - AT for k in range(100)}) < 100
    assert len({Instant(nanoseconds=past - k) - AT for k in range(100)}) == 100
    # A float beside a count: the moment it is exactly, whichever comes first.
    assert type(5.0 - AT) is float
    assert float(5 - _exact(AT)) == 5.0 - AT
    assert math.inf - AT == math.inf


def test_a_period_is_the_whole_nanoseconds_it_is_written_as() -> None:
    rng = random.Random(1_000)
    for period in (0.001, 1e-6, 1e-9, 60, 60.0, 0.1, 86_400, 2.5, -0.001, 1 / 3):
        stated = whole_nanoseconds(period)
        exact = Fraction(period) if stated is None else Fraction(stated, NANOSECONDS_PER_SECOND)
        for _ in range(300):
            at = Instant(nanoseconds=rng.randrange(10**18, 2 * 10**18))
            times, rest = divmod(_exact(at), exact)
            assert divmod(at, period) == (float(times), float(rest))
            assert at // period == float(times)
            assert at % period == float(rest)
    # A millisecond grid reads each millisecond as itself: a float period is not one.
    at = Instant(nanoseconds=1_700_000_000_000_000_000)
    assert (at // 0.001, at % 0.001) == (1_700_000_000_000.0, 0.0)
    with pytest.raises(ZeroDivisionError):
        divmod(at, 0)


def test_a_duration_states_whole_nanoseconds_or_none() -> None:
    assert whole_nanoseconds(0.001) == 1_000_000
    assert whole_nanoseconds(1e-9) == 1
    assert whole_nanoseconds(5) == 5_000_000_000
    assert whole_nanoseconds(AT) == COUNT
    for none in (1 / 3, 1e-10, math.inf, math.nan):
        assert whole_nanoseconds(none) is None


def test_whole_seconds_are_read_from_the_count_and_not_from_the_nearest_float() -> None:
    last = Instant(nanoseconds=1_700_000_000_999_999_999)
    assert float(last) == 1_700_000_001.0  # the next second, to a float
    assert (int(last), math.floor(last), math.trunc(last)) == (1_700_000_000,) * 3
    assert math.ceil(last) == round(last) == 1_700_000_001
    before = Instant(nanoseconds=-1)
    assert (int(before), math.floor(before), math.ceil(before), round(before)) == (0, -1, 0, 0)
    assert round(last, 3) == Instant.of(seconds=1_700_000_001)
    assert round(AT, 6) == Instant(nanoseconds=1_700_000_000_123_457_000)
    assert round(AT, 9) is AT
    assert Instant.of(seconds=3).is_integer()
    assert not AT.is_integer()


# --------------------------------------------------------------------------- #
# Made only by saying what of
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("count", [1.0, "5", True, None, Decimal(3)])
def test_a_count_is_an_int_and_a_number_of_seconds_is_not_one(count: Any) -> None:
    with pytest.raises(AlphaLabValidationError, match="counts whole nanoseconds"):
        Instant(nanoseconds=count)
    if type(count) is not int:
        with pytest.raises(AlphaLabValidationError):
            Instant.of(seconds=count)


def test_a_count_no_text_states_is_refused() -> None:
    assert Instant.parse(repr(Instant(nanoseconds=10**28 - 1))).nanoseconds == 10**28 - 1
    for far in (10**28, -(10**28)):
        with pytest.raises(AlphaLabValidationError, match="no date"):
            Instant(nanoseconds=far)


def test_exactly_takes_a_float_that_is_a_whole_number_of_nanoseconds() -> None:
    assert Instant.exactly(1_700_000_000.5).nanoseconds == 1_700_000_000_500_000_000
    assert Instant.exactly(2).nanoseconds == 2_000_000_000
    assert Instant.exactly(AT) is AT
    with pytest.raises(AlphaLabValidationError, match="not a whole number of nanoseconds"):
        Instant.exactly(1_700_000_000.1)


def test_nearest_is_the_nanosecond_nearest_the_float_and_a_tie_goes_to_the_even_one() -> None:
    rng = random.Random(5)
    for _ in range(2_000):
        seconds = rng.uniform(-2e9, 2e9)
        assert Instant.nearest(seconds).nanoseconds == round(Fraction(seconds) * 10**9)
    assert Instant.nearest(2.0**-10).nanoseconds == 976_562  # 976562.5
    assert Instant.nearest(AT) is AT


@pytest.mark.parametrize("resolution", [1_000, 250_000, 1_000_000, 1_000_000_000])
def test_recorded_gives_back_every_moment_its_source_stamped(resolution: int) -> None:
    rng = random.Random(resolution)
    for _ in range(2_000):
        count = rng.randrange(10**18, 2 * 10**18) // resolution * resolution
        seconds = count / NANOSECONDS_PER_SECOND  # as a reader rounded it
        assert Instant.recorded(seconds, resolution=resolution).nanoseconds == count


def test_recorded_never_guesses_what_a_float_lost() -> None:
    with pytest.raises(AlphaLabValidationError, match="stands for more than one instant"):
        Instant.recorded(float(AT), resolution=1)
    with pytest.raises(AlphaLabValidationError, match="not stamped at that resolution"):
        Instant.recorded(1_700_000_000.1234567, resolution=1_000_000)
    with pytest.raises(AlphaLabValidationError, match="not a multiple"):
        Instant.recorded(AT, resolution=1_000)
    for bad in (0, -1, 1.0, True):
        with pytest.raises(AlphaLabValidationError, match="whole number of nanoseconds"):
            Instant.recorded(5.0, resolution=bad)  # type: ignore[arg-type]
    # A second from a float whose neighbours are far enough apart is no guess.
    assert Instant.recorded(0.123456789, resolution=1).nanoseconds == 123_456_789


@pytest.mark.parametrize("make", [Instant.exactly, Instant.nearest])
@pytest.mark.parametrize("seconds", [math.nan, math.inf, -math.inf, True, "5"])
def test_what_is_no_moment_makes_none(make: Callable[[Any], Instant], seconds: Any) -> None:
    with pytest.raises(AlphaLabValidationError):
        make(seconds)


def test_a_datetime_with_a_zone_is_a_moment_and_one_without_is_not() -> None:
    moment = datetime(2023, 11, 14, 22, 13, 20, 123_456, tzinfo=UTC)
    assert Instant.from_datetime(moment, nanoseconds=789) == AT
    there = moment.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert Instant.from_datetime(there, nanoseconds=789) == AT
    with pytest.raises(AlphaLabValidationError, match="no zone"):
        Instant.from_datetime(moment.replace(tzinfo=None))


def test_iso_text_is_read_and_written_to_nine_places() -> None:
    assert AT.isoformat() == "2023-11-14T22:13:20.123456789Z"
    for text in (
        AT.isoformat(),
        "2023-11-14 22:13:20.123456789+00:00",
        "20231114T221320,123456789Z",
        "2023-11-15T03:43:20.123456789+05:30",
        "2023-11-14T22:13:20.12345678900Z",
    ):
        assert Instant.fromisoformat(text) == AT
    assert Instant(nanoseconds=-1).isoformat() == "1969-12-31T23:59:59.999999999Z"
    assert Instant(nanoseconds=1_700_000_000 * 10**9 + 5).isoformat() == (
        "2023-11-14T22:13:20.000000005Z"
    )
    assert Instant.fromisoformat("1969-12-31T23:59:59.999999999Z").nanoseconds == -1
    for text, reason in (
        ("2023-11-14T22:13:20.123456789", "no UTC offset"),
        ("2023-11-14T22:13:20.1234567891Z", "finer than a nanosecond"),
        ("2023-02-30T22:13:20Z", "names no moment"),
        ("2023-11-14T22:13.5Z", "not an ISO 8601"),
        ("yesterday", "not an ISO 8601"),
    ):
        with pytest.raises(AlphaLabValidationError, match=reason):
            Instant.fromisoformat(text)
    with pytest.raises(AlphaLabValidationError, match="no year"):
        Instant(nanoseconds=10**27).isoformat()


# --------------------------------------------------------------------------- #
# Written, and read back
# --------------------------------------------------------------------------- #


def test_its_text_is_the_count_and_the_unit() -> None:
    assert repr(AT) == str(AT) == f"{AT}" == "1700000000123456789ns"
    assert Instant.parse(repr(AT)) == AT
    assert f"{AT:.9f}" == "1700000000.123456789"
    assert repr(Instant(nanoseconds=-5)) == "-5ns"
    assert repr(Instant(nanoseconds=0)) == "0ns"
    for text in ("5", "05ns", "-0ns", "+5ns", "5 ns", "5.0ns", "ns", "5NS", "\u0665ns"):
        with pytest.raises(AlphaLabValidationError, match="not an instant in whole"):
            Instant.parse(text)


FORMATS = (
    ".3f", "f", ".0f", ",.3f", "_.3f", ".3e", "g", ".12g", "012.1f", ">20.3f", "+.2f", ".2%",
    "z.1f", "*^30.2f", " .1f", ".3F", "F", "G", "e", ",", "20", "<8.1f", "=+15.2f", "%", "0",
)  # fmt: skip


def test_a_format_writes_it_as_it_writes_the_float_it_is() -> None:
    for count in (0, 3 * 10**9, -(10**9), 1_700_000_000_500_000_000, 976_562_500, 10**18):
        instant = Instant(nanoseconds=count)
        assert float(instant) == instant
        for spec in FORMATS:
            assert format(instant, spec) == format(float(instant), spec), (count, spec)
    # Stated places are the exact moment's, and no float has these nine.
    assert format(float(AT), ".9f") != format(AT, ".9f") == "1700000000.123456789"
    for spec in ("d", "s", ".3x", "nonsense"):
        with pytest.raises(ValueError, match=r"[Ff]ormat|specifier"):
            format(AT, spec)
    # The digits are the moment's whatever decimal context they are asked for in.
    with localcontext(prec=4, rounding=ROUND_CEILING):
        assert f"{AT:.9f}" == "1700000000.123456789"
        assert f"{AT:.3f}" == "1700000000.123" == f"{float(AT):.3f}"


def test_a_decimal_is_the_number_as_it_is_written() -> None:
    assert decimal_seconds(AT) == Decimal("1700000000.123456789")
    assert decimal_seconds(Instant(nanoseconds=-1)) == Decimal("-0.000000001")
    assert str(decimal_seconds(Instant(nanoseconds=10**27 + 1))) == f"{10**18}.000000001"
    for seconds in (0.0, 0.1, 1 / 3, -2.5, 1_700_000_000.1, 3.0):
        assert str(decimal_seconds(seconds)) == repr(seconds)
    assert decimal_seconds(1e-7) == Decimal("0.0000001")
    for seconds in (0.0, 1.0, -2.5, 1_700_000_000.0, 86_400.001953125, 1_700_000_000.25):
        counted = decimal_seconds(Instant.exactly(seconds))
        assert str(counted) == str(decimal_seconds(seconds)) == repr(seconds)
    # The float is this moment exactly, and its shortest text is not all of it.
    whole = Instant.exactly(1_700_000_000.998046875)
    assert str(decimal_seconds(whole)) == "1700000000.998046875"
    assert str(decimal_seconds(float(whole))) == repr(float(whole)) == "1700000000.9980469"
    with localcontext(prec=4):
        assert str(decimal_seconds(AT)) == "1700000000.123456789"


def test_the_time_between_two_is_a_float_however_each_is_held() -> None:
    later, whole = Instant(nanoseconds=COUNT + 1_500), 1_700_000_000.0
    past = 0.123458289
    for earlier, seconds in ((AT, 1.5e-06), (whole, past), (Instant.exactly(whole), past)):
        between = seconds_between(earlier, later)
        assert type(between) is float
        assert between == seconds == -seconds_between(later, earlier)
    # Subtracting alone cannot tell a float instant from a duration.
    assert type(later - whole) is Instant
    assert seconds_between(1.5, 4.0) == 2.5


def test_no_reader_of_decimal_seconds_takes_the_text_for_a_number() -> None:
    with pytest.raises(ValueError, match="could not convert"):
        float(repr(AT))


def test_a_number_is_seconds_and_text_is_a_count() -> None:
    assert read_instant("1700000000123456789ns") == AT
    assert read_instant("1700000000.5") == 1_700_000_000.5
    assert type(read_instant(1_700_000_000)) is float
    assert read_instant(AT) is AT
    assert decoded_instant("5ns") == Instant(nanoseconds=5)
    assert decoded_instant(5) == 5.0
    for neither in ("5", "5.0", True, None, [5]):
        assert decoded_instant(neither) is None
    assert stated_instant("later") == "later"
    assert kept_instant(3) == 3.0
    assert type(kept_instant(3)) is float
    with pytest.raises(AlphaLabValidationError, match="must be finite"):
        finite_instant(math.nan, "timestamp")


def test_a_json_payload_carries_the_text_and_never_the_nearest_float() -> None:
    held = {"at": AT, "of": [AT, 2.5, {"deep": (AT,)}], AT: "key"}
    written = json.loads(json.dumps(with_instants_written(held)))
    text = repr(AT)
    assert written == {"at": text, "of": [text, 2.5, {"deep": [text]}], text: "key"}
    # Bare, an encoder rounds it and says nothing: why every payload goes through this.
    assert json.loads(json.dumps(AT)) == float(AT) != AT
    plain = {"at": 1.5, "of": [1, "x"]}
    assert with_instants_written(plain) is plain


@dataclass(frozen=True)
class _Noted:
    """A record with an instant of its own and a caller's own text beside it."""

    metadata: dict[str, Any]
    at: float = 1.5


def test_a_payload_is_told_apart_by_what_it_holds() -> None:
    assert holds_whole_nanoseconds({"a": [1.0, (2.0, AT)]})
    assert holds_whole_nanoseconds({AT: 1})
    assert not holds_whole_nanoseconds({"a": [1.0, "1700000000123456789ns"]})
    # Metadata is text a payload carries as it was given, in a record or a mapping.
    assert not holds_whole_nanoseconds({"metadata": {"seen": AT}})
    assert not holds_whole_nanoseconds(_Noted({"seen": AT}))
    assert holds_whole_nanoseconds(_Noted({"seen": AT}, at=AT))


def test_one_moment_has_one_key_however_it_is_held() -> None:
    assert instant_key(Instant.of(seconds=5)) == instant_key(5.0) == "5.0"
    assert instant_key(AT) == repr(AT)
    assert instant_key(0.1) == "0.1"
    rng = random.Random(77)
    for _ in range(2_000):
        mine = _some(rng)
        other = _beside(rng, mine)
        if not isinstance(other, int):
            assert (instant_key(mine) == instant_key(other)) is (mine == other)


def test_it_is_copied_pickled_and_kept_as_it_is() -> None:
    assert copy.copy(AT) is AT
    assert copy.deepcopy({"at": AT})["at"] is AT
    again = pickle.loads(pickle.dumps(AT))
    assert type(again) is Instant
    assert again == AT
    with pytest.raises(AttributeError, match="does not change"):
        AT.nanoseconds = 5
    with pytest.raises(AttributeError, match="does not change"):
        del AT.nanoseconds


def test_the_first_moment_after_one_is_a_nanosecond_later_or_the_next_float() -> None:
    assert just_after(AT) == Instant(nanoseconds=COUNT + 1)
    assert just_after(5.0) == math.nextafter(5.0, math.inf)


# --------------------------------------------------------------------------- #
# The calendar, and the two forms side by side
# --------------------------------------------------------------------------- #


def test_the_last_nanoseconds_before_midnight_are_that_day() -> None:
    zone = ZoneInfo("America/New_York")
    midnight = datetime(2025, 7, 2, tzinfo=zone)
    last = Instant(nanoseconds=Instant.from_datetime(midnight).nanoseconds - 1)
    assert datetime.fromtimestamp(last, zone).date() == date(2025, 7, 2)  # its nearest float
    assert datetime_at(last, zone).date() == date(2025, 7, 1)
    assert datetime_at(midnight.timestamp(), zone) == midnight


def test_a_rounded_float_beside_counted_instants_is_found() -> None:
    rounded = 1_700_000_000.1234567
    assert rounded_beside_counted([AT, 1_700_000_001.0, 5]) is None
    assert rounded_beside_counted([rounded, 5.0, rounded]) is None
    assert rounded_beside_counted([5.0, rounded, AT]) == rounded
    assert rounded_beside_counted([AT, math.inf, rounded]) == rounded
    assert rounded_beside_counted([]) is None
