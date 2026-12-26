"""The risk refresh's per-call work, done once where it can be, answering as before (v4.3, TD-127).

Every market event and every fill refreshes the risk state from the marked
book. Measured statement by statement, a refresh with a daily loss limit spent
more on finding the trading day -- a zone conversion, a ``timedelta``, a date --
than on anything it records; and the book's currencies were sorted three times
a record to learn that a one-currency book holds one currency. In a UTC zone,
clear of a day's boundary, the trading day is now arithmetic on the timestamp;
a one-currency book answers without sorting. These tests hold each to what the
general computation answers, at and around every edge it has -- the arithmetic
only where every supported platform's conversion answers, which ends with the
year 3000 on Windows.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common import instant as instant_module
from alphalab.common.instant import Instant
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import resolve_zone
from alphalab.portfolio.book import PositionBook
from alphalab.portfolio.cash import CashLedger
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.portfolio.position import Position
from alphalab.portfolio.valuation import foreign_currencies
from alphalab.risk.exceptions import RiskValidationError
from alphalab.risk.limits import DailyLossLimit

UTC_NAMES = ("UTC", "Etc/UTC", "Etc/UCT", "UCT", "Universal", "Etc/Universal", "Zulu", "Etc/Zulu")
DAY_STARTS = (time(0), time(17), time(9, 30), time(0, 0, 0, 1), time(23, 59, 59, 999999))
#: 3001-01-01T00:00:00Z: Windows converts no instant from here on, nor any before 1970.
WINDOWS_END = 32_535_216_000.0


def _host_knows(zone: str) -> bool:
    try:
        resolve_zone(zone)
    except DataValidationError:
        return False
    return True


def _converted(limit: DailyLossLimit, timestamp: float) -> object:
    """The trading day by conversion, as ``trading_day`` computed it before v4.3."""

    local = datetime.fromtimestamp(timestamp, tz=UTC).astimezone(resolve_zone(limit.zone))
    start = limit.day_start
    offset = timedelta(
        hours=start.hour,
        minutes=start.minute,
        seconds=start.second,
        microseconds=start.microsecond,
    )
    return (local.replace(tzinfo=None) - offset).date()


def _seconds(start: time) -> float:
    return start.hour * 3600 + start.minute * 60 + start.second + start.microsecond / 1_000_000


@pytest.mark.parametrize("zone", UTC_NAMES)
@pytest.mark.parametrize("start", DAY_STARTS)
def test_a_utc_trading_day_is_the_converted_one_at_and_around_every_boundary(
    zone: str, start: time
) -> None:
    if not _host_knows(zone):
        # A host may lack tzdata's legacy links (Ubuntu 24.04 ships them apart, in
        # tzdata-legacy). A limit in a zone the host does not know is refused when
        # it is built, so the arithmetic never reads one.
        with pytest.raises(RiskValidationError, match="not an IANA time zone"):
            DailyLossLimit(Decimal("1"), zone, start)
        return
    limit = DailyLossLimit(Decimal("1"), zone, start)
    rng = random.Random(f"{zone}{start}")
    nudges = (0.0, 1e-7, -1e-7, 4.9e-7, -4.9e-7, 5e-7, -5e-7, 1e-6, -1e-6, 0.001, -0.001)
    last_day = int(WINDOWS_END // 86_400) - 1
    days = [rng.randrange(0, last_day) for _ in range(400)] + [0, 1, last_day - 1, last_day]
    for day in days:
        boundary = day * 86_400 + _seconds(start)
        for timestamp in (boundary + nudge for nudge in nudges):
            if 0 <= timestamp < WINDOWS_END:
                assert limit.trading_day(timestamp) == _converted(limit, timestamp), timestamp
        inside = boundary + rng.uniform(0, 86_400)
        if inside < WINDOWS_END:
            assert limit.trading_day(inside) == _converted(limit, inside), inside


@pytest.mark.parametrize("start", DAY_STARTS)
def test_an_instants_trading_day_is_the_one_its_count_falls_in(start: time) -> None:
    """At every nanosecond about a boundary, where the nearest float is the next day's."""

    limit = DailyLossLimit(Decimal("1"), "UTC", start)
    begins = (start.hour * 3600 + start.minute * 60 + start.second) * 1_000_000 + start.microsecond
    rng = random.Random(f"counted{start}")
    nudges = (0, 1, -1, 119, -119, 120, -120, 499, -500, 999_999, -999_999, 1_000_001, -1_000_001)
    last_day = int(WINDOWS_END // 86_400) - 1
    for day in [rng.randrange(1, last_day) for _ in range(400)] + [1, last_day]:
        boundary = (day * 86_400_000_000 + begins) * 1_000
        for count in [boundary + nudge for nudge in nudges] + [boundary + rng.randrange(10**14)]:
            named = date(1970, 1, 1) + timedelta(days=(count - begins * 1_000) // (86_400 * 10**9))
            assert limit.trading_day(Instant(nanoseconds=count)) == named, count


@pytest.mark.parametrize("timestamp", [0.0, 1e-7, 2.0, 4001.0, 86_399.999, 86_400.0, 86_400.0001])
def test_the_first_day_since_1970_is_the_converted_one(timestamp: float) -> None:
    for start in DAY_STARTS:
        limit = DailyLossLimit(Decimal("1"), "UTC", start)
        assert limit.trading_day(timestamp) == _converted(limit, timestamp)


@pytest.mark.parametrize(
    "timestamp",
    [
        -1.0,
        -86_400.5,
        WINDOWS_END,
        WINDOWS_END + 43_200.0,
        253_402_214_400.0,
        math.inf,
        -math.inf,
        math.nan,
    ],
)
def test_outside_the_arithmetic_a_timestamp_is_converted_and_fails_alike(timestamp: float) -> None:
    limit = DailyLossLimit(Decimal("1"), "UTC")
    try:
        expected = _converted(limit, timestamp)
    except Exception as error:  # whatever the conversion raises, so must this
        with pytest.raises(type(error)):
            limit.trading_day(timestamp)
    else:
        assert limit.trading_day(timestamp) == expected


class _WindowsClock(datetime):
    """``datetime`` as Windows has it: no instant converted before 1970 or after 3000."""

    @classmethod
    def fromtimestamp(cls, timestamp: float, tz: Any = None) -> datetime:  # type: ignore[override]
        if not 0 <= timestamp < WINDOWS_END:
            raise OSError(22, "Invalid argument")
        return datetime.fromtimestamp(timestamp, tz)


@pytest.mark.parametrize("start", DAY_STARTS)
def test_the_arithmetic_answers_only_where_windows_converts(
    start: time, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Under Windows' clock a trading day answers, or refuses, as the conversion does."""

    limit = DailyLossLimit(Decimal("1"), "UTC", start)
    monkeypatch.setattr(instant_module, "datetime", _WindowsClock)
    instants = [
        WINDOWS_END + offset
        for offset in (-3 * 86_400.0, -86_400.0, -43_200.0, -1.0, -0.002, 0.0, 0.5, 1.0, 43_200.0)
    ] + [12_345.0 * 86_400 + 43_200.0, -43_200.0, -0.5]
    for instant in instants:
        try:
            expected = _converted(limit, instant) if 0 <= instant < WINDOWS_END else None
        except OSError:  # pragma: no cover -- a conversion this host refuses inside the span
            expected = None
        if expected is None:
            with pytest.raises(OSError):
                limit.trading_day(instant)
        else:
            assert limit.trading_day(instant) == expected, instant


@pytest.mark.parametrize("zone", ["America/New_York", "Asia/Tokyo", "Europe/London"])
def test_a_zone_with_its_own_clock_is_converted_across_its_transitions(zone: str) -> None:
    rng = random.Random(zone)
    for start in DAY_STARTS:
        limit = DailyLossLimit(Decimal("1"), zone, start)
        # March and November 2024, where New York and London change their clocks.
        for base in (1_710_000_000.0, 1_730_600_000.0):
            for _ in range(300):
                timestamp = base + rng.uniform(0, 4 * 86_400)
                assert limit.trading_day(timestamp) == _converted(limit, timestamp)


def _position(asset_id: str, currency: str, quantity: str = "10") -> Position:
    return Position(
        asset_id=asset_id,
        quantity=Decimal(quantity),
        average_cost=Decimal("100"),
        market_price=Decimal("101"),
        realized_pnl=ZERO_MONEY,
        currency=currency,
        last_updated=1.0,
    )


BOOKS = [
    {},
    {"A": _position("A", "USD")},
    {"A": _position("A", "USD"), "B": _position("B", "USD", "-3")},
    {"A": _position("A", "USD", "0")},
    {"A": _position("A", "EUR")},
    {"A": _position("A", "USD"), "B": _position("B", "JPY")},
]


@pytest.mark.parametrize("positions", BOOKS)
@pytest.mark.parametrize("currency", ["USD", "EUR"])
def test_holds_only_is_currencies_asked_of_one_currency(
    positions: dict[str, Position], currency: str
) -> None:
    book = PositionBook(positions)
    assert book.holds_only(currency) == (book.currencies in ((), (currency,)))


def _general(cash: CashLedger, positions: PositionBook, base: str) -> tuple[object, object]:
    """``foreign_currencies`` as it was computed before v4.3: sorted, every time."""

    held = positions.currencies
    return (
        tuple(sorted(set(held) - {base})),
        tuple(
            sorted(
                currency
                for currency, amount in cash.balances.items()
                if currency != base and amount != ZERO_MONEY
            )
        ),
    )


CASH = [
    CashLedger(),
    CashLedger({"USD": Decimal("100.00")}),
    CashLedger({"USD": ZERO_MONEY}),
    CashLedger({"USD": Decimal("1.00"), "EUR": ZERO_MONEY}),
    CashLedger({"USD": Decimal("1.00"), "EUR": Decimal("2.00")}),
    CashLedger({"EUR": Decimal("2.00")}),
]


@pytest.mark.parametrize("positions", BOOKS)
@pytest.mark.parametrize("cash", CASH)
def test_a_books_foreign_currencies_are_what_the_general_pass_finds(
    positions: dict[str, Position], cash: CashLedger
) -> None:
    book = PositionBook(positions)
    for base in ("USD", "EUR"):
        assert foreign_currencies(cash, book, base) == _general(cash, book, base)
