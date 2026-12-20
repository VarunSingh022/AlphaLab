"""Overnight-rate swaps and notes booked on a run (v4.4, ADR-0080).

By hand, on a weekday calendar with Monday 19 January 2026 a holiday, every
payment booked at 17:00 in New York and each day's SOFR published at 08:00 on
the next business day:

* **A SOFR OIS**: 50,000 notional of a six-month swap from Monday 5 January
  2026, receiving 3.50% quarterly ACT/360 and paying SOFR compounded in
  arrears, both legs paid two business days after each period ends. Each
  coupon is compounded here by its own loop over the business days -- not by
  the library -- and the booked cash reconciled to the cent.
* **A SOFR FRN**: quoted per hundred, its coupon SOFR plus 0.40% compounded
  with a five-day lookback and an observation shift, redeemed at par with its
  last coupon.
* **A swap whose legs end on different days**: a fixed leg modified following
  and a floating leg following, from Friday 31 January 2025, whose year ends
  on a Saturday -- Friday the 30th for one, Monday 2 February for the other.
  It is closed after both legs' last coupons.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.backtesting.rates_payments import PaymentTime, PublishedFixing, rates_payments
from alphalab.backtesting.schedule import RunSchedule, ScheduleValidationError
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.rates import (
    CompoundedInArrears,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    LegSchedule,
    SwapTerms,
)
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    START_CASH,
    backtest_config,
    context_factory,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
NY = ZoneInfo("America/New_York")
PAID = PaymentTime("America/New_York", time(17))
SIZE = D("50000")
HOLIDAY = date(2026, 1, 19)


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=lambda: frozenset({HOLIDAY}))

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDAR = Weekdays()
CALENDARS = {"USGS": CALENDAR}
SIGNED = InstrumentEconomics(D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True)


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


def business_days(first: date, last: date) -> list[date]:
    """Every business day from ``first`` to ``last``, inclusive -- written out here."""

    days, day = [], first
    while day <= last:
        if CALENDAR.is_trading_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def next_business_day(day: date) -> date:
    day += timedelta(days=1)
    while not CALENDAR.is_trading_day(day):
        day += timedelta(days=1)
    return day


def sofr_on(day: date) -> Decimal:
    """A deterministic path: 3.60% plus a basis point for each weekday past Monday."""

    return D("0.0360") + D("0.0001") * day.weekday()


SOFR_DAYS = business_days(date(2025, 12, 1), date(2026, 8, 31))
FIXINGS = [
    PublishedFixing("USD-SOFR", day, sofr_on(day), ny(next_business_day(day), 8))
    for day in SOFR_DAYS
]


def compounded(start: date, end: date, *, lookback: int = 0, shift: bool = False) -> Decimal:
    """A period's compounded SOFR, by hand: every business day, its rate and its days."""

    def back(day: date, count: int) -> date:
        for _ in range(count):
            day -= timedelta(days=1)
            while not CALENDAR.is_trading_day(day):
                day -= timedelta(days=1)
        return day

    accrual = [d for d in business_days(start, end) if d < end]
    bounds = [*accrual, end]
    with localcontext() as ctx:
        ctx.prec = 34
        growth, weighed = D(1), 0
        for i, day in enumerate(accrual):
            if shift:
                rate_on = back(day, lookback)
                days = (back(bounds[i + 1], lookback) - rate_on).days
            else:
                rate_on = back(day, lookback)
                days = (bounds[i + 1] - day).days
            growth *= 1 + sofr_on(rate_on) * days / 360
            weighed += days
        return (growth - 1) * 360 / weighed


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


class Buyer(BaseStrategy):
    def __init__(self, asset: str, size: Decimal, at: float) -> None:
        self._order: dict[str, Decimal] = {asset: size}
        self._at = at

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        asset = event.quote.asset_id
        if event.quote.timestamp != self._at or asset not in self._order:
            return ()
        return (Intent("S", asset, self._order.pop(asset), terms=OrderTerms(), timestamp=self._at),)


def run(record: InstrumentRecord, price: str, first: float, last: float, payments: Any) -> Any:
    base = backtest_config("S")
    config = replace(base, pipeline=replace(base.pipeline, instruments=registry_of(record)))
    middle = (first + last) / 2
    quotes = [quote(record.asset_id, at, D(price)) for at in (first, middle, last)]
    return BacktestEngine.run(
        config,
        MarketDataset.of("OVERNIGHT", quotes),
        running_strategy_state("S", Buyer(record.asset_id, SIZE, first)),
        context_factory,
        schedule=RunSchedule.of(
            distributions=payments.distributions, settlements=payments.settlements
        ),
    )


# --- a SOFR OIS ---------------------------------------------------------------------------

START = date(2026, 1, 5)
QUARTERLY_LATE = LegSchedule(
    Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False, 2
)
OIS = InstrumentRecord(
    "USD-SOFR-OIS-6M",
    AssetType.SWAP,
    "XOTC",
    "USD",
    economics=SIGNED,
    last_trade_at=ny(date(2026, 7, 8), 17),
    terms=SwapTerms(
        "USD",
        START,
        Tenor.parse("6M"),
        FixedLeg(D("1"), D("0.035"), DayCount.ACT_360, QUARTERLY_LATE),
        FloatingLeg(
            D("1"),
            "USD-SOFR",
            D("0"),
            DayCount.ACT_360,
            QUARTERLY_LATE,
            0,
            "FRBNY",
            CompoundedInArrears(),
        ),
    ),
)
FIRST, LAST = ny(START, 10), ny(date(2026, 7, 10), 10)


def test_an_ois_pays_its_compounded_coupons_two_business_days_late() -> None:
    payments = rates_payments(OIS, CALENDARS, PAID, start=FIRST, end=LAST, fixings=FIXINGS)

    # Periods: 5 January to Monday 6 April (the 5th is a Sunday) and on to
    # Monday 6 July (the 5th is a Sunday); each paid on the Wednesday after.
    periods = [(START, date(2026, 4, 6)), (date(2026, 4, 6), date(2026, 7, 6))]
    with localcontext() as ctx:
        ctx.prec = 34
        per_unit = [
            D("0.035") * D(repr((end - start).days / 360))
            - compounded(start, end) * D(repr((end - start).days / 360))
            for start, end in periods
        ]
    assert [d.at for d in payments.distributions] == [
        ny(date(2026, 4, 8), 17),
        ny(date(2026, 7, 8), 17),
    ]
    # The library computes under the accounting context; by hand at 34 digits.
    assert all(
        abs(d.per_unit - by_hand) < D("1e-25")
        for d, by_hand in zip(payments.distributions, per_unit, strict=True)
    )
    (closed,) = payments.settlements
    assert closed.at == ny(date(2026, 7, 8), 17)

    result = run(OIS, "0", FIRST, LAST, payments)
    (fill,) = result.fills
    booked = sum((cents(SIZE * amount) for amount in per_unit), D(0))
    assert result.state.portfolio.cash.balance("USD") == START_CASH - fill.commission + booked
    position = result.state.portfolio.positions.get(OIS.asset_id)
    assert position is None or position.quantity == 0


def test_a_daily_rate_missing_or_published_after_its_payment_is_refused() -> None:
    missing = [f for f in FIXINGS if f.fixed_on != date(2026, 2, 17)]
    with pytest.raises(ScheduleValidationError, match="fixing on 2026-02-17"):
        rates_payments(OIS, CALENDARS, PAID, start=FIRST, end=LAST, fixings=missing)
    late = [
        replace(f, at=ny(date(2026, 4, 9), 8)) if f.fixed_on == date(2026, 4, 2) else f
        for f in FIXINGS
    ]
    with pytest.raises(ScheduleValidationError, match="after it"):
        rates_payments(OIS, CALENDARS, PAID, start=FIRST, end=LAST, fixings=late)


# --- a SOFR FRN with a lookback and an observation shift ----------------------------


def test_an_frn_compounds_its_shifted_observation_period_and_is_redeemed_with_its_last() -> None:
    leg = FloatingLeg(
        D("1"),
        "USD-SOFR",
        D("0.004"),
        DayCount.ACT_360,
        LegSchedule(Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False),
        0,
        "FRBNY",
        CompoundedInArrears(lookback=5, observation_shift=True),
    )
    note = InstrumentRecord(
        "SOFR-FRN-2026",
        AssetType.BOND,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(D("0.01"), SettlementModel.CASH_EQUITY),
        last_trade_at=ny(date(2026, 7, 6), 17),
        terms=FloaterTerms("USD", START, Tenor.parse("6M"), leg, D("1")),
    )
    payments = rates_payments(note, CALENDARS, PAID, start=FIRST, end=LAST, fixings=FIXINGS)

    periods = [(START, date(2026, 4, 6)), (date(2026, 4, 6), date(2026, 7, 6))]
    with localcontext() as ctx:
        ctx.prec = 34
        coupons = [
            (compounded(start, end, lookback=5, shift=True) + D("0.004"))
            * D(repr((end - start).days / 360))
            for start, end in periods
        ]
    assert all(
        abs(d.per_unit - by_hand) < D("1e-25")
        for d, by_hand in zip(payments.distributions, coupons, strict=True)
    )
    (redeemed,) = payments.settlements
    assert (redeemed.settlement.price, redeemed.at) == (D("100"), ny(date(2026, 7, 6), 17))

    result = run(note, "100", FIRST, LAST, payments)
    (fill,) = result.fills
    paid = START_CASH - cents(SIZE * D("100") * D("0.01")) - fill.commission
    expected = paid + sum((cents(SIZE * c) for c in coupons), D(0)) + cents(SIZE * D("1"))
    assert result.state.portfolio.cash.balance("USD") == expected


# --- a swap whose legs end on different days -----------------------------------------


def test_a_swap_is_closed_after_both_legs_last_coupons() -> None:
    start = date(2025, 1, 31)
    fixings = [
        PublishedFixing("USD-TERM-6M", day, D("0.04"), ny(day, 11))
        for day in (date(2025, 1, 29), date(2025, 7, 29))
    ]
    swap = InstrumentRecord(
        "USD-1Y-MIXED",
        AssetType.SWAP,
        "XOTC",
        "USD",
        economics=SIGNED,
        last_trade_at=ny(date(2026, 2, 2), 17),
        terms=SwapTerms(
            "USD",
            start,
            Tenor.parse("1Y"),
            FixedLeg(
                D("1"),
                D("0.04"),
                DayCount.ACT_360,
                LegSchedule(
                    Tenor.parse("6M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), True
                ),
            ),
            FloatingLeg(
                D("1"),
                "USD-TERM-6M",
                D("0"),
                DayCount.ACT_360,
                LegSchedule(Tenor.parse("6M"), BusinessDayConvention.FOLLOWING, ("USGS",), False),
                2,
                "TEST",
            ),
        ),
    )
    first, last = ny(start, 10), ny(date(2026, 2, 3), 10)

    payments = rates_payments(swap, CALENDARS, PAID, start=first, end=last, fixings=fixings)

    # The fixed leg's year ends Friday 30 January, the floating leg's Monday 2
    # February: the swap is closed after the later, so its holder pays it.
    assert payments.distributions[-1].at == ny(date(2026, 2, 2), 17)
    assert payments.distributions[-1].per_unit < 0
    (closed,) = payments.settlements
    assert closed.at == ny(date(2026, 2, 2), 17)
    result = run(swap, "0", first, last, payments)
    (fill,) = result.fills
    booked = sum((cents(SIZE * d.per_unit) for d in payments.distributions), D(0))
    assert result.state.portfolio.cash.balance("USD") == START_CASH - fill.commission + booked
