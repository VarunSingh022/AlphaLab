"""The risk refresh's per-call work, done once where it can be, answering as before (v4.3, TD-127).

Every market event and every fill refreshes the risk state from the marked
book. Measured statement by statement, a refresh with a daily loss limit spent
more on finding the trading day -- a zone conversion, a ``timedelta``, a date --
than on anything it records; and the book's currencies were sorted three times
a record to learn that a one-currency book holds one currency. In a UTC zone,
clear of a day's boundary, the trading day is now arithmetic on the timestamp;
a one-currency book answers without sorting. These tests hold each to what the
general computation answers, at and around every edge it has.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest

from alphalab.data.time import resolve_zone
from alphalab.portfolio.book import PositionBook
from alphalab.portfolio.cash import CashLedger
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.portfolio.position import Position
from alphalab.portfolio.valuation import foreign_currencies
from alphalab.risk.limits import DailyLossLimit

UTC_NAMES = ("UTC", "Etc/UTC", "Etc/UCT", "UCT", "Universal", "Etc/Universal", "Zulu", "Etc/Zulu")
DAY_STARTS = (time(0), time(17), time(9, 30), time(0, 0, 0, 1), time(23, 59, 59, 999999))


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
    limit = DailyLossLimit(Decimal("1"), zone, start)
    rng = random.Random(f"{zone}{start}")
    nudges = (0.0, 1e-7, -1e-7, 4.9e-7, -4.9e-7, 5e-7, -5e-7, 1e-6, -1e-6, 0.001, -0.001)
    for _ in range(400):
        boundary = rng.randrange(0, 2_900_000) * 86_400 + _seconds(start)
        for timestamp in (boundary + nudge for nudge in nudges):
            if timestamp >= 0:
                assert limit.trading_day(timestamp) == _converted(limit, timestamp), timestamp
        inside = boundary + rng.uniform(0, 86_400)
        assert limit.trading_day(inside) == _converted(limit, inside), inside


@pytest.mark.parametrize("timestamp", [0.0, 1e-7, 2.0, 4001.0, 86_399.999, 86_400.0, 86_400.0001])
def test_the_first_day_since_1970_is_the_converted_one(timestamp: float) -> None:
    for start in DAY_STARTS:
        limit = DailyLossLimit(Decimal("1"), "UTC", start)
        assert limit.trading_day(timestamp) == _converted(limit, timestamp)


@pytest.mark.parametrize(
    "timestamp", [-1.0, -86_400.5, 253_402_214_400.0, math.inf, -math.inf, math.nan]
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
