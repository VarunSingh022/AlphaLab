"""Records stamped in whole nanoseconds: in order, merged, and restated (v4.4, ADR-0092)."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from functools import partial
from typing import Any

import pytest

from alphalab.backtesting.dataset import MarketDataset, validate_dataset
from alphalab.backtesting.exceptions import DatasetValidationError
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant
from alphalab.market import MarketRecord, Quote, merge_records, restamp_records, validate_ordering
from alphalab.market.exceptions import MarketValidationError

#: A moment no float is: 0.123456789 seconds after a second of today's epoch.
EPOCH = 1_766_710_000
AT = Instant.of(seconds=EPOCH, nanoseconds=123_456_789)


def _after(nanoseconds: int) -> Instant:
    return Instant(nanoseconds=AT.nanoseconds + nanoseconds)


def _record(name: str, at: float, asset_id: str = "AAPL") -> MarketRecord:
    price, size = Decimal("10"), Decimal("100")
    quote = Quote(asset_id, at, price, price + 1, size, size, "SIM", "USD")
    return MarketRecord(name, at, quote)


def _names(records: Iterable[MarketRecord]) -> list[str]:
    return [record.event_id for record in records]


# --------------------------------------------------------------------------- #
# In order
# --------------------------------------------------------------------------- #


def test_records_a_nanosecond_apart_are_held_to_the_order_they_are_in() -> None:
    first, second = _record("a", _after(0)), _record("b", _after(1))
    assert float(first.timestamp) == float(second.timestamp), "one float: no float tells them apart"

    validate_ordering([first, second])
    validate_dataset(MarketDataset("D", (first, second)))
    with pytest.raises(MarketValidationError):
        validate_ordering([second, first])
    with pytest.raises(DatasetValidationError):
        validate_dataset(MarketDataset("D", (second, first)))


def test_a_rounded_float_has_no_place_among_records_that_are_counted() -> None:
    rounded = float(AT)
    with pytest.raises(AlphaLabValidationError, match="not a whole number of nanoseconds"):
        Instant.exactly(rounded)
    mixed = [_record("a", _after(-5_000)), _record("stray", rounded), _record("b", _after(5_000))]

    with pytest.raises(MarketValidationError, match=r"Record stray is at .* Instant\.recorded"):
        validate_ordering(mixed)
    with pytest.raises(DatasetValidationError, match="Record stray is at"):
        validate_dataset(MarketDataset("D", tuple(mixed)))
    # A float that is a whole number of nanoseconds names its moment as a count does.
    exact = [_record("a", float(EPOCH)), _record("b", _after(0)), _record("c", EPOCH + 0.5)]
    validate_ordering(exact)
    validate_dataset(MarketDataset("D", tuple(exact)))


# --------------------------------------------------------------------------- #
# Merged
# --------------------------------------------------------------------------- #


def test_feeds_are_merged_by_instant_then_by_feed_then_as_delivered() -> None:
    quotes = [_record("q0", _after(0)), _record("q1", _after(2)), _record("q2", _after(2))]
    # The names, assets and prices of these would sort first: none of them is asked.
    trades = [_record("a0", _after(0), "AAA"), _record("a1", _after(1), "AAA")]
    trades.append(_record("a2", _after(2), "AAA"))

    merged = merge_records([quotes, trades])
    assert _names(merged) == ["q0", "a0", "a1", "q1", "q2", "a2"]
    assert _names(merge_records([trades, quotes])) == ["a0", "q0", "a1", "a2", "q1", "q2"]
    assert merge_records([iter(quotes), iter(trades)]) == merged
    held = {id(record) for record in (*quotes, *trades)}
    assert {id(record) for record in merged} == held, "each is given back as it is"
    validate_ordering(merged)


def test_merging_nothing_and_one_feed() -> None:
    feed = [_record("a", 1.0), _record("b", 1.0)]
    assert merge_records([]) == () == merge_records([[], ()])
    assert merge_records([feed]) == tuple(feed)


def test_floats_are_merged_as_floats_are_ordered() -> None:
    one = [_record("a", 1.0), _record("b", 3.0)]
    two = [_record("c", 2.0), _record("d", 3.0)]
    assert _names(merge_records([one, two])) == ["a", "c", "b", "d"]


def test_a_feed_out_of_order_or_on_another_clock_is_not_merged() -> None:
    late = [_record("a", _after(1)), _record("b", _after(0))]
    with pytest.raises(MarketValidationError, match="Feed 1 is not in order: b at"):
        merge_records([[_record("z", _after(5))], late])
    counted, stated = [_record("a", _after(0))], [_record("stray", float(AT))]
    with pytest.raises(MarketValidationError, match="Record stray is at"):
        merge_records([counted, stated])


# --------------------------------------------------------------------------- #
# Restated
# --------------------------------------------------------------------------- #


def test_records_held_as_floats_are_restated_as_what_their_source_stamped() -> None:
    stamped = [Instant.of(seconds=EPOCH, nanoseconds=1_000 * n) for n in (1, 7, 7, 999_999)]
    held = [_record(f"r{n}", float(at)) for n, at in enumerate(stamped)]

    restated = restamp_records(held, partial(Instant.recorded, resolution=1_000))
    assert [record.timestamp for record in restated] == stamped
    assert all(type(record.timestamp) is Instant for record in restated)
    assert all(record.payload.timestamp is record.timestamp for record in restated)
    assert _names(restated) == _names(held)
    assert [record.timestamp for record in held] == [float(at) for at in stamped], "untouched"
    # And they stand beside a feed that counts.
    validate_ordering(merge_records([restated, [_record("x", _after(0))]]))


def test_a_record_that_counts_is_given_back_as_it_is() -> None:
    asked: list[float] = []

    def moment(seconds: float) -> Instant:
        asked.append(seconds)
        return Instant.nearest(seconds)

    counted = _record("a", _after(0))
    given, restated = restamp_records([counted, _record("b", EPOCH + 1.0)], moment)
    assert given is counted
    assert asked == [EPOCH + 1.0]
    assert restated.timestamp == EPOCH + 1.0


def test_what_a_float_lost_is_not_restated() -> None:
    held = [_record("a", float(AT))]
    with pytest.raises(AlphaLabValidationError, match="more than one instant"):
        restamp_records(held, partial(Instant.recorded, resolution=1))
    not_one: Any = float
    with pytest.raises(MarketValidationError, match="Record a is restamped at an Instant"):
        restamp_records(held, not_one)
