"""An indexed note's coupons are placed for any part of its life (V45-F60).

``rates_payments`` takes a window. For a linker it worked out what the note is repaid at whatever
the window, and that is read from price indices published at its maturity: the payments of 2024 of a
note of 2029 asked for the index of October 2028. So none could be held for less than its whole
life, which is how nearly all are held. Found by experiment S45-14.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest

from alphalab.backtesting.rates_payments import PaymentTime, PublishedPrint, rates_payments
from alphalab.backtesting.schedule import RunSchedule, ScheduleValidationError
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.rates import FixedLeg, Indexation, LegSchedule, LinkerTerms
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver

D = Decimal


class _Weekdays:
    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"W": _Weekdays()}
NOON = PaymentTime("UTC", time(12))
TERMS = LinkerTerms(
    "USD", date(2024, 1, 15), Tenor.parse("5Y"),
    FixedLeg(D(1), D("0.02"), DayCount.ACT_ACT_ICMA, LegSchedule(
        Tenor.parse("6M"), BusinessDayConvention.FOLLOWING, ("W",), False
    )),
    "CPI", 3, Indexation.MONTHLY, D(310), True,
)  # fmt: skip
ENDS = datetime(2029, 1, 15, 12, tzinfo=UTC).timestamp()
NOTE = InstrumentRecord(
    "LINKER", AssetType.BOND, "XOTC", "USD", terms=TERMS, last_trade_at=ENDS,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip


def at(year: int, month: int, day: int) -> float:
    return datetime(year, month, day, 12, tzinfo=UTC).timestamp()


def _index(month: date) -> Decimal:
    """Three hundred in January 2023, and one more every month."""

    return D(300 + (month.year - 2023) * 12 + month.month - 1)


def _published(last: int) -> list[PublishedPrint]:
    """Each month's index, on the fourteenth of the month after, for the years until ``last``."""

    months = [date(year, month, 1) for year in range(2023, last + 1) for month in range(1, 13)]
    return [
        PublishedPrint("CPI", m, _index(m), at(m.year + m.month // 12, m.month % 12 + 1, 14))
        for m in months
    ]


def _paid(start: float, end: float, prints: Sequence[PublishedPrint]) -> list[tuple[str, Decimal]]:
    placed = rates_payments(NOTE, CALENDARS, NOON, start=start, end=end, prints=prints)
    return [(each.reference, each.per_unit) for each in placed.distributions]


def test_two_years_of_a_five_year_note_need_two_years_of_prices() -> None:
    """Paid on the index three months before each day: a hundredth of the note, and its growth."""

    placed = rates_payments(
        NOTE, CALENDARS, NOON, start=at(2024, 1, 16), end=at(2025, 12, 31), prints=_published(2025)
    )
    # April 2024, October 2024, April 2025: 315, 321 and 327 over 310.
    expected = [D("0.01") * D(index) / D(310) for index in (315, 321, 327)]
    paid = [each.per_unit for each in placed.distributions]
    assert [each.quantize(D("1E-20")) for each in paid] == [
        each.quantize(D("1E-20")) for each in expected
    ]
    assert placed.settlements == ()


def test_the_parts_of_its_life_are_the_whole_of_it() -> None:
    every = _published(2028)
    whole = _paid(at(2024, 1, 16), ENDS, every)
    halves = [*_paid(at(2024, 1, 16), at(2026, 7, 1), every), *_paid(at(2026, 7, 2), ENDS, every)]
    assert whole == halves and len(whole) == 10
    last = rates_payments(NOTE, CALENDARS, NOON, start=at(2028, 12, 1), end=ENDS, prints=every)
    (repaid,) = last.settlements
    # Repaid at the index of October 2028: 369 over 310.
    assert abs(repaid.settlement.price - D(369) / D(310)) < D("1E-9")


def test_a_price_the_window_needs_is_still_asked_for() -> None:
    all_but_the_last = [each for each in _published(2028) if each.month != date(2028, 10, 1)]
    with pytest.raises(ScheduleValidationError, match="print for October 2028 is not supplied"):
        _paid(at(2028, 12, 1), ENDS, all_but_the_last)
    with pytest.raises(ScheduleValidationError, match="print for April 2026 is not supplied"):
        _paid(at(2024, 1, 16), at(2026, 12, 31), _published(2025))


class _Holds(BaseStrategy):
    def on_quote(self, context: object, event: object) -> tuple[Intent, ...]:
        quoted: Quote = event.quote  # type: ignore[attr-defined]
        if quoted.timestamp != at(2024, 3, 1):
            return ()
        return (Intent(SID, NOTE.asset_id, D(100_000), timestamp=quoted.timestamp),)


def test_a_run_that_holds_one_for_a_year_is_paid_its_coupons() -> None:
    days = [at(2024, 3, 1), at(2024, 3, 4), at(2024, 9, 2), at(2025, 3, 3)]
    quotes = [Quote(NOTE.asset_id, day, D(1), D(1), D(10**6), D(10**6), "XOTC", "USD")
              for day in days]  # fmt: skip
    placed = rates_payments(
        NOTE, CALENDARS, NOON, start=days[0], end=days[-1], prints=_published(2025)
    )
    run = through_every_driver(family(
        [NOTE], quotes, _Holds, subscriptions=("quotes",),
        schedule=RunSchedule.of(distributions=placed.distributions),
    ))  # fmt: skip
    # July on April's 315 and January on October's 321, a hundredth of a hundred thousand each.
    earned = run.pipeline.portfolio.cash.balance("USD") - (1_000_000 - 100_000)
    assert earned == D("1016.13") + D("1035.48")
