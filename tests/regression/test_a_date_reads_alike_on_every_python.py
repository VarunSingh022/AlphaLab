"""A date and a time are read alike on every Python AlphaLab supports (V44-F68).

``datetime.fromisoformat`` is not one function. CPython 3.14 reads the hour ``24`` as the
midnight that ends the day, which 3.12 and 3.13 refuse: a file stamped so was read on one host
and refused on another, and a session closing at ``24:00`` closed at ``00:00``. 3.12 and 3.13
read ``T10.5`` as half a second past ten, where ISO 8601 has half past, and 3.14 refuses it.
All three read ``T20060`` as six minutes past eight and say nothing of the last digit.

Every expected value here is written out, so the hosted cells hold each version to one answer.
Before it was written, 190,000 texts made from these parts were read by all three: AlphaLab's
reader gave one answer to each, and refused nothing all three agreed on but the last kind.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant
from alphalab.common.iso import read_datetime, read_time
from alphalab.common.typed_form import typed_form, typed_value
from alphalab.data.calendar import MarketCalendar
from alphalab.data.exceptions import DataValidationError
from alphalab.data.packs import (
    VENUE_SESSION,
    PackSource,
    ReferencePack,
    calendar_from_pack,
    reference_pack_digest,
)
from alphalab.data.time import (
    DateOnlyPolicy,
    TimestampFormat,
    detect_timestamp_format,
    parse_timestamp,
)
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.calendars import VenueCalendars, venue_calendars_from_primitives

MIDNIGHT = 1_704_153_600.0  # 2 January 2024, in UTC

READ = {
    "2024-01-01T24:00:00": "2024-01-02T00:00:00",
    "2024-01-01T24:00": "2024-01-02T00:00:00",
    "2024-01-01 24": "2024-01-02T00:00:00",
    "20240101T240000Z": "2024-01-02T00:00:00+00:00",
    "2024-02-28T24:00:00.000-05:00": "2024-02-29T00:00:00-05:00",
    "2024-W01-1T24:00": "2024-01-02T00:00:00",
    "2024-12-31T24:00:00,00Z": "2025-01-01T00:00:00+00:00",
    "2024-01-24": "2024-01-24T00:00:00",
    "2024-01-01T10:24:00": "2024-01-01T10:24:00",
    "2024-01-01T10:30:00.123456789": "2024-01-01T10:30:00.123456",
    "2024-01-01T10": "2024-01-01T10:00:00",
    "20240101T103000+0530": "2024-01-01T10:30:00+05:30",
    "2024-W01": "2024-01-01T00:00:00",
}
REFUSED = [
    "2024-01-01T24:00:01", "2024-01-01T24:30", "2024-01-01T24:00:00.5", "9999-12-31T24:00",
    "2024-01-01T10.5", "2024-01-01T10:30.5", "2024-01-01T10:30:00.", "2024-01-01T240",
    "20240101T20060", "2024-01-01T10:30:00z", "2024-01-01T25:00", "2024-01-01T23:59:60",
    "2024-13-01", "2024-001", "24:00", "",
]  # fmt: skip


@pytest.mark.parametrize(("text", "read"), READ.items())
def test_a_moment_reads_as_one_value(text: str, read: str) -> None:
    assert read_datetime(text).isoformat() == read


@pytest.mark.parametrize("text", REFUSED)
def test_what_names_no_moment_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        read_datetime(text)


@pytest.mark.parametrize("text", ["24:00", "T24:00", "2400", "24", "10.5", "10:30.5", "100", ""])
def test_the_end_of_a_day_is_no_time_of_one(text: str) -> None:
    with pytest.raises(ValueError, match="no time of day"):
        read_time(text)


def test_a_time_of_day_reads_as_it_did() -> None:
    given = {"09:30": time(9, 30), "T16:00:00": time(16), "2359": time(23, 59), "00:00": time(0),
             "10:30:00.25": time(10, 30, 0, 250_000)}  # fmt: skip
    assert {text: read_time(text) for text in given} == given


# --------------------------------------------------------------------------- #
# Where they are read
# --------------------------------------------------------------------------- #


def _stamped(text: str, form: TimestampFormat, zone: str | None = None) -> float:
    return parse_timestamp(text, form, zone, None)


def test_a_record_stamped_at_the_end_of_a_day_is_at_the_start_of_the_next() -> None:
    aware, naive = TimestampFormat.ISO_8601_AWARE, TimestampFormat.ISO_8601_NAIVE
    assert _stamped("2024-01-01T24:00:00Z", aware) == MIDNIGHT
    assert _stamped("2024-01-01T24:00:00", naive, "UTC") == MIDNIGHT
    assert _stamped("2024-01-01T24:00:00", naive, "America/New_York") == MIDNIGHT + 5 * 3600
    for text in ("2024-01-01T24:00:01Z", "2024-01-01T10.5Z", "2024-01-01T20060Z"):
        with pytest.raises(DataValidationError):
            _stamped(text, aware)


def test_an_instant_reads_it_too_and_nothing_past_it() -> None:
    assert Instant.fromisoformat("2024-01-01T24:00:00Z") == Instant.of(seconds=int(MIDNIGHT))
    assert Instant.fromisoformat("2024-01-01T24:00:00.000000000Z") == MIDNIGHT
    with pytest.raises(AlphaLabValidationError, match="past the end of its day"):
        Instant.fromisoformat("2024-01-01T24:00:00.000000001Z")


def test_a_columns_dates_are_known_by_the_forms_that_are_read() -> None:
    form, why = detect_timestamp_format(["2024-01-01T24:00:00Z", "2024-01-01T23:00:00Z"])
    assert (form, "unreadable" in why) == (TimestampFormat.ISO_8601_AWARE, False)
    form, why = detect_timestamp_format(["2024-01-01T10:00:00", "2024-01-01T10.5"])
    assert form is TimestampFormat.ISO_8601_NAIVE
    assert "1 of 2 values are unreadable" in why


def test_a_kept_setting_is_read_back_as_it_was_and_no_other_way() -> None:
    kept: list[Any] = [time(9, 30), datetime(2024, 1, 1, 10, 30), date(2024, 1, 1)]
    for value in kept:
        assert typed_value(typed_form(value)[0], ()) == value
    for value, was, others in (
        (time(0), "00:00:00", ("24:00:00", "10.5")),
        (datetime(2024, 1, 1), "2024-01-01T00:00:00", ("2024-01-01T10.5", "2024-01-01T24:01:00")),
    ):
        form, _ = typed_form(value)
        assert was in str(form)
        for now in others:
            with pytest.raises(AlphaLabValidationError):
                typed_value(_with(form, was, now), ())


@pytest.mark.parametrize("close", ["24:00", "10.5"])
def test_a_calendars_hours_are_read_as_they_are_everywhere(close: str) -> None:
    """From a pack, and from the run that kept them."""

    window = {
        "type": VENUE_SESSION, "calendar_id": "XTST", "timezone": "UTC", "weekday": "0",
        "opens": "09:00", "closes": "17:00", "effective_at": MIDNIGHT, "announced_at": MIDNIGHT,
    }  # fmt: skip

    def calendar(closes: str) -> MarketCalendar:
        entries = ({**window, "closes": closes},)
        pack = ReferencePack(
            "test/venues", "1", PackSource("a test", "this file"), MIDNIGHT, MIDNIGHT,
            MIDNIGHT + 30 * 86_400, "test only", entries, reference_pack_digest(entries),
        )  # fmt: skip
        return calendar_from_pack(pack, "XTST")

    with pytest.raises(DataValidationError, match="closes is not an ISO time"):
        calendar(close)
    kept = deserialize(serialize(VenueCalendars({"XTST": calendar("17:00")})))
    assert venue_calendars_from_primitives(kept, "calendars")
    with pytest.raises(StateDecodeError, match="is not an ISO time"):
        venue_calendars_from_primitives(_with(kept, "17:00:00", close), "calendars")


def _with(form: Any, was: str, now: str) -> Any:
    if isinstance(form, dict):
        return {key: _with(value, was, now) for key, value in form.items()}
    if isinstance(form, list):
        return [_with(value, was, now) for value in form]
    return now if form == was else form


def test_a_date_alone_still_takes_a_policy() -> None:
    day = parse_timestamp(
        "2024-01-02", TimestampFormat.DATE_ONLY, "UTC", DateOnlyPolicy.START_OF_DAY
    )
    assert day == MIDNIGHT
