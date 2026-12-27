"""Timestamps read to the nanosecond, when the caller declares how (v4.4, ADR-0092, DAT-008).

A detected format reads instants as it always did: floats of decimal seconds. An
exact one is only ever declared, reads every digit the source wrote, and refuses
what it would have to drop. The same column read both ways names the same
moments, as nearly as a float can.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from alphalab.common.instant import Instant
from alphalab.data import (
    REFUSE_EVERYTHING,
    BarStamp,
    CsvDialect,
    DataAssetClass,
    DataQualityError,
    DataValidationError,
    DateOnlyPolicy,
    IngestionRequest,
    PriceBasis,
    RawTable,
    RecordType,
    SourceKind,
    TimeFrequency,
    TimestampFormat,
    TradeColumns,
    declare_trade_schema,
    detect_schema,
    detect_timestamp_format,
    infer_frequency,
    ingest_table,
    parse_timestamp,
    raw_source_from_bytes,
    read_delimited,
    resample_bars,
)
from alphalab.data.feed import Bar, Quote

T = TimestampFormat
#: 14 November 2023, 22:13:20.123456789 UTC.
COUNT = 1_700_000_000_123_456_789

EXACT = (
    T.EPOCH_SECONDS_EXACT,
    T.EPOCH_MILLISECONDS_EXACT,
    T.EPOCH_MICROSECONDS,
    T.EPOCH_NANOSECONDS,
    T.ISO_8601_AWARE_EXACT,
    T.ISO_8601_NAIVE_EXACT,
    T.DATE_ONLY_EXACT,
)


def _parse(
    text: str,
    timestamp_format: TimestampFormat,
    zone: str | None = None,
    policy: DateOnlyPolicy | None = None,
) -> float:
    return parse_timestamp(text, timestamp_format, zone, policy)


def _table(text: str) -> RawTable:
    return read_delimited(text, CsvDialect(","))


# --------------------------------------------------------------------------- #
# One value
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("text", "timestamp_format", "zone"),
    [
        ("1700000000.123456789", T.EPOCH_SECONDS_EXACT, None),
        ("1700000000123.456789", T.EPOCH_MILLISECONDS_EXACT, None),
        ("1700000000123456.789", T.EPOCH_MICROSECONDS, None),
        ("1700000000123456789", T.EPOCH_NANOSECONDS, None),
        ("1700000000123456789.000", T.EPOCH_NANOSECONDS, None),
        (" +1700000000.1234567890 ", T.EPOCH_SECONDS_EXACT, None),
        ("2023-11-14T22:13:20.123456789Z", T.ISO_8601_AWARE_EXACT, None),
        ("2023-11-15T03:43:20,123456789+05:30", T.ISO_8601_AWARE_EXACT, None),
        ("2023-11-14 17:13:20.123456789", T.ISO_8601_NAIVE_EXACT, "America/New_York"),
    ],
)
def test_an_exact_format_reads_every_digit(
    text: str, timestamp_format: TimestampFormat, zone: str | None
) -> None:
    read = _parse(text, timestamp_format, zone)
    assert type(read) is Instant
    assert read.nanoseconds == COUNT


@pytest.mark.parametrize(
    ("text", "timestamp_format", "count"),
    [
        ("1700000000", T.EPOCH_SECONDS_EXACT, 1_700_000_000_000_000_000),
        ("1700000000.5", T.EPOCH_SECONDS_EXACT, 1_700_000_000_500_000_000),
        ("1700000000123.05", T.EPOCH_MILLISECONDS_EXACT, 1_700_000_000_123_050_000),
        ("1700000000123456.5", T.EPOCH_MICROSECONDS, 1_700_000_000_123_456_500),
        ("2023-11-14T22:13:20Z", T.ISO_8601_AWARE_EXACT, 1_700_000_000_000_000_000),
        ("2023-11-14T22:13:20.5Z", T.ISO_8601_AWARE_EXACT, 1_700_000_000_500_000_000),
        ("0", T.EPOCH_NANOSECONDS, 0),
        ("-1", T.EPOCH_NANOSECONDS, -1),
        ("-1.25", T.EPOCH_MICROSECONDS, -1_250),
        ("-0.5", T.EPOCH_SECONDS_EXACT, -500_000_000),
        ("1969-12-31T23:59:59.5Z", T.ISO_8601_AWARE_EXACT, -500_000_000),
    ],
)
def test_a_short_fraction_and_a_moment_before_the_epoch_are_what_they_say(
    text: str, timestamp_format: TimestampFormat, count: int
) -> None:
    assert _parse(text, timestamp_format) == Instant(nanoseconds=count)


@pytest.mark.parametrize(
    ("text", "timestamp_format", "reason"),
    [
        ("1.7e18", T.EPOCH_NANOSECONDS, "exponent"),
        ("1700000000.5", T.EPOCH_NANOSECONDS, "finer than a nanosecond"),
        ("1700000000.1234567891", T.EPOCH_SECONDS_EXACT, "finer than a nanosecond"),
        ("2023-11-14T22:13:20.1234567891Z", T.ISO_8601_AWARE_EXACT, "finer than a nanosecond"),
        ("2023-11-14T22:13:20.123456789", T.ISO_8601_AWARE_EXACT, "offset"),
        ("2023-11-14T22:13:20.1Z", T.ISO_8601_NAIVE_EXACT, "offset"),
        ("2023-02-30T22:13:20Z", T.ISO_8601_AWARE_EXACT, "names no moment"),
        ("nan", T.EPOCH_SECONDS_EXACT, "not"),
        ("9" * 40, T.EPOCH_NANOSECONDS, "no date"),
        ("9" * 5_000, T.EPOCH_NANOSECONDS, "digits|no date"),
    ],
)
def test_an_exact_format_refuses_what_it_would_have_to_drop_or_guess(
    text: str, timestamp_format: TimestampFormat, reason: str
) -> None:
    zone = "UTC" if timestamp_format.needs_a_zone else None
    with pytest.raises(DataValidationError, match=reason):
        _parse(text, timestamp_format, zone)


def test_the_formats_that_were_read_what_they_always_did() -> None:
    assert _parse("1700000000.1", T.EPOCH_SECONDS) == 1_700_000_000.1
    assert type(_parse("1700000000.1", T.EPOCH_SECONDS)) is float
    assert _parse("1700000000100", T.EPOCH_MILLISECONDS) == 1_700_000_000.1
    iso = _parse("2023-11-14T22:13:20.123456789Z", T.ISO_8601_AWARE)
    assert type(iso) is float
    assert iso == Instant.recorded(iso, resolution=1_000).nanoseconds / 1e9 == 1_700_000_000.123456


@pytest.mark.parametrize("policy", list(DateOnlyPolicy))
@pytest.mark.parametrize("day", ["2025-03-09", "2025-11-02", "1969-12-31"])
def test_a_counted_date_is_the_instant_the_date_always_named(
    day: str, policy: DateOnlyPolicy
) -> None:
    zone = "America/New_York"
    was = _parse(day, T.DATE_ONLY, zone, policy)
    counted = _parse(day, T.DATE_ONLY_EXACT, zone, policy)
    assert type(counted) is Instant
    assert Instant.recorded(was, resolution=1_000) == counted


def test_every_format_says_whether_it_needs_a_zone_and_a_time_of_day() -> None:
    assert {f for f in T if f.names_a_day} == {T.DATE_ONLY, T.DATE_ONLY_EXACT}
    assert {f for f in T if f.needs_a_zone} == {
        T.DATE_ONLY, T.DATE_ONLY_EXACT, T.ISO_8601_NAIVE, T.ISO_8601_NAIVE_EXACT,
    }  # fmt: skip
    for wall in (T.DATE_ONLY_EXACT, T.ISO_8601_NAIVE_EXACT):
        text = "2025-03-09" if wall.names_a_day else "2025-03-09T10:00:00"
        with pytest.raises(DataValidationError, match="zone"):
            _parse(text, wall, None, DateOnlyPolicy.END_OF_DAY)


# --------------------------------------------------------------------------- #
# A column
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "values",
    [
        ["1700000000.123456789", "1700000001.123456789"],
        ["2023-11-14T22:13:20.123456789Z"],
        ["2023-11-14T22:13:20.123456789"],
        ["1700000000123456789"],
        ["2023-11-14"],
    ],
)
def test_no_exact_format_is_ever_inferred(values: list[str]) -> None:
    found, rationale = detect_timestamp_format(values)
    assert found not in EXACT
    assert rationale


def test_a_column_of_counts_is_refused_until_its_unit_is_declared() -> None:
    found, rationale = detect_timestamp_format(["1700000000123456789"])
    assert found is None
    assert "finer unit" in rationale


QUOTES = "timestamp,bid,ask\n{0},10,11\n{1},10,12\n"


def test_a_fraction_a_detected_format_drops_is_said() -> None:
    fine = _table(QUOTES.format("1700000000.123456789", "1700000000.5"))
    said = detect_schema(fine, RecordType.QUOTE)
    assert said.timestamp_format is T.EPOCH_SECONDS
    assert any(
        "1 of 2 timestamps" in line and "EPOCH_SECONDS_EXACT" in line for line in said.assumptions
    )
    # Trailing zeros state nothing more, and an exact format drops nothing.
    padded = _table(QUOTES.format("1700000000.123456000", "1700000000.5"))
    for table, declared in ((padded, None), (fine, T.EPOCH_SECONDS_EXACT)):
        detection = detect_schema(table, RecordType.QUOTE, declared)
        assert not any("finer than a microsecond" in line for line in detection.assumptions)


def test_a_declared_format_is_the_one_used_and_the_rationale_says_so() -> None:
    table = _table(QUOTES.format("1700000000123456789", "1700000000123456790"))
    detection = detect_schema(table, RecordType.QUOTE, T.EPOCH_NANOSECONDS)
    assert detection.timestamp_format is T.EPOCH_NANOSECONDS
    assert detection.timestamp_rationale == "EPOCH_NANOSECONDS was declared by the caller"
    trades = _table("ts,px,qty\n1700000000123456789,10,1\n")
    declared = declare_trade_schema(
        trades, TradeColumns(timestamp="ts", price="px", size="qty"), T.EPOCH_NANOSECONDS
    )
    assert declared.timestamp_format is T.EPOCH_NANOSECONDS


def test_a_frequency_is_inferred_from_counts_as_from_floats() -> None:
    minute = [Instant(nanoseconds=COUNT + k * 60 * 10**9) for k in range(5)]
    assert infer_frequency(minute) == infer_frequency([float(k * 60) for k in range(5)])
    # Told apart to the nanosecond, where a float's intervals are to the microsecond.
    for step, interval in ((1, "1e-09s"), (1_500, "1.5e-06s")):
        found = infer_frequency([Instant(nanoseconds=COUNT + step * k) for k in range(5)])
        assert found[0] is TimeFrequency.CUSTOM
        assert found[1].startswith(f"the most common interval is {interval}, ")


# --------------------------------------------------------------------------- #
# A dataset
# --------------------------------------------------------------------------- #


def _request(body: str, **changes: object) -> IngestionRequest:
    request = IngestionRequest(
        name="FEED",
        source=raw_source_from_bytes(
            SourceKind.IN_MEMORY, "fixture", body.encode(), 1.0, "text/csv"
        ),
        frequency=TimeFrequency.TICK,
        asset_class=DataAssetClass.EQUITY,
        cleaning_policy=REFUSE_EVERYTHING,
        price_basis=PriceBasis.RAW,
        symbol="ACME",
    )
    return replace(request, **changes)  # type: ignore[arg-type]


def test_a_nanosecond_feed_is_ingested_with_every_moment_told_apart() -> None:
    body = QUOTES.format("1700000000123456789", "1700000000123456790")
    table = _table(body)
    exact = ingest_table(
        table,
        _request(
            body,
            timestamp_format=T.EPOCH_NANOSECONDS,
            declared_record_type=RecordType.QUOTE,
        ),
    )
    stamps = [record.timestamp for record in exact.dataset.records]
    assert stamps == [Instant(nanoseconds=COUNT), Instant(nanoseconds=COUNT + 1)]
    assert all(isinstance(record, Quote) for record in exact.dataset.records)
    # As floats of seconds the two are one instant, and one is a duplicate.
    seconds = QUOTES.format("1700000000.123456789", "1700000000.123456790")
    with pytest.raises(DataQualityError, match="occur more than once"):
        ingest_table(_table(seconds), _request(seconds, declared_record_type=RecordType.QUOTE))


BARS = "timestamp,open,high,low,close,volume\n{0},10,12,9,11,100\n{1},11,13,10,12,100\n"


def test_a_bar_stamped_at_its_start_is_moved_by_its_interval_exactly() -> None:
    body = BARS.format(COUNT, COUNT + 60 * 10**9)
    result = ingest_table(
        _table(body),
        _request(
            body,
            timestamp_format=T.EPOCH_NANOSECONDS,
            frequency=TimeFrequency.MINUTE,
            bar_stamp=BarStamp.INTERVAL_START,
        ),
    )
    assert [record.timestamp for record in result.dataset.records] == [
        Instant(nanoseconds=COUNT + 60 * 10**9),
        Instant(nanoseconds=COUNT + 120 * 10**9),
    ]


def _bar(count: int, price: float) -> Bar:
    return Bar("ACME", Instant(nanoseconds=count), price, price, price, price, 1.0)


def test_counted_bars_fall_in_counted_buckets() -> None:
    start = 1_700_000_000_000_000_000
    bars = tuple(_bar(start + k * 250_000, 10.0 + k) for k in range(8))
    halves = resample_bars(bars, 0.001)
    assert [bar.timestamp for bar in halves] == [
        Instant(nanoseconds=start),
        Instant(nanoseconds=start + 1_000_000),
    ]
    assert [(bar.open, bar.close, bar.volume) for bar in halves] == [
        (10.0, 13.0, 4.0),
        (14.0, 17.0, 4.0),
    ]
    with pytest.raises(DataValidationError, match="no whole number of nanoseconds"):
        resample_bars(bars, 1 / 3)
