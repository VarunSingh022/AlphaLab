"""A CDS, a TRS, a securities loan and a structured note booked on a run (v4.4, ADR-0079).

FUT-055's completion criterion: each class books by its declared terms, its
cash flows tested against hand calculations. By hand, on a weekday calendar,
every payment booked at 17:00 in New York, each contract bought at its first
quote on Friday 17 January 2025:

* **A credit default swap** on XYZ Corp, one dollar of notional a unit, 1%
  quarterly ACT/360, bought at 0.01 a unit. Its premium is paid on 17 April
  (90 days) and 17 July (91 days); a credit event determined on 5 August, 19
  days into the third period, stops it: the buyer pays those 19 days' premium
  and receives 65 cents a dollar at the auction's settlement on 20 August.
* **A total return swap** on ten units of REF a unit, against 4% fixed ACT/360
  on 1,000: REF at 100, 105 and 102 on its resets, a dividend of one ex in the
  first period. It pays 60 less 10 of funding, then -30 less 91 days' funding.
* **A securities loan** of a 100,000 value at 0.5% ACT/360, billed monthly
  on business days: 31, 28 and 31 days' fee, booked as fees, entered at
  nothing.
* **A structured note** of 1,000 a unit, quoted per hundred, on UND struck at
  50: its April coupon's barrier (80%) is missed at 38, its July coupon is
  paid at 52 and the note is called at par the same day.

Each one's cash is reconciled to the minor unit by hand. Building a schedule
refuses an auction result published after the settlement that reads it, and a
record still trading after the contract ends early.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.backtesting.contract_payments import (
    CreditEvent,
    PublishedPrice,
    ReferenceDividend,
    credit_default_payments,
    securities_loan_payments,
    structured_note_payments,
    total_return_payments,
)
from alphalab.backtesting.rates_payments import PaymentTime, RatesPayments
from alphalab.backtesting.schedule import RunSchedule, ScheduleValidationError
from alphalab.common.arithmetic import accounting_context
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import (
    CreditDefaultSwapTerms,
    FixedLeg,
    LegSchedule,
    NoteAutocall,
    NoteCoupon,
    PayoffSegment,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnSwapTerms,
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
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING
QUARTERLY = LegSchedule(Tenor.parse("3M"), MODIFIED, ("USNY",), False)
SIGNED = InstrumentEconomics(D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True)


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS = {"USNY": Weekdays()}


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


START = date(2025, 1, 17)
FIRST, LAST = ny(START, 10), ny(date(2026, 1, 20), 10)


class Buyer(BaseStrategy):
    """Buys its one order at the first quote."""

    def __init__(self, asset: str, size: Decimal) -> None:
        self._order: dict[str, Decimal] = {asset: size}

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        asset = event.quote.asset_id
        if event.quote.timestamp != FIRST or asset not in self._order:
            return ()
        return (Intent("S", asset, self._order.pop(asset), terms=OrderTerms(), timestamp=FIRST),)


def run(record: InstrumentRecord, price: str, size: Decimal, payments: RatesPayments) -> Any:
    # Quoted at its purchase, mid-year and after the last payment: the run's
    # records carry it through the schedule, and a quote after the contract
    # stops trading is refused as a record, not traded on (FUT-012).
    base = backtest_config("S")
    config = replace(base, pipeline=replace(base.pipeline, instruments=registry_of(record)))
    quotes = [
        quote(record.asset_id, at, D(price)) for at in (FIRST, ny(date(2025, 6, 2), 10), LAST)
    ]
    return BacktestEngine.run(
        config,
        MarketDataset.of("CONTRACTS", quotes),
        running_strategy_state("S", Buyer(record.asset_id, size)),
        context_factory,
        schedule=RunSchedule.of(
            distributions=payments.distributions, settlements=payments.settlements
        ),
    )


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


def closed(result: Any, record: InstrumentRecord) -> bool:
    position = result.state.portfolio.positions.get(record.asset_id)
    return position is None or position.quantity == 0


# --- a credit default swap ------------------------------------------------------

DETERMINED, SETTLED = date(2025, 8, 5), date(2025, 8, 20)
EVENT = CreditEvent("XYZ Corp", DETERMINED, D("0.35"), SETTLED, ny(date(2025, 8, 19), 12))


def cds(last_trade_at: float | None = None) -> InstrumentRecord:
    return InstrumentRecord(
        "XYZ-CDS-1Y",
        AssetType.CREDIT_DEFAULT_SWAP,
        "XOTC",
        "USD",
        economics=SIGNED,
        last_trade_at=ny(SETTLED, 17) if last_trade_at is None else last_trade_at,
        terms=CreditDefaultSwapTerms(
            "USD",
            START,
            Tenor.parse("1Y"),
            "XYZ Corp",
            FixedLeg(D("1"), D("0.01"), DayCount.ACT_360, QUARTERLY),
        ),
    )


def test_a_protection_buyer_pays_its_premium_and_is_paid_at_the_credit_event() -> None:
    size = D("50000")
    payments = credit_default_payments(
        cds(), CALENDARS, PAID, start=FIRST, end=LAST, events=[EVENT]
    )
    with accounting_context():
        premium = [-D("0.01") * D(repr(90 / 360)), -D("0.01") * D(repr(91 / 360))]
        # 19 of the third period's 92 days, 17 July to 17 October.
        accrued = -(D("0.01") * D(repr(92 / 360)) * D(19) / D(92))
    assert [d.per_unit for d in payments.distributions] == [*premium, accrued]
    assert [d.at for d in payments.distributions] == [
        ny(date(2025, 4, 17), 17),
        ny(date(2025, 7, 17), 17),
        ny(SETTLED, 17),
    ]
    (settlement,) = payments.settlements
    assert settlement.settlement.price == D("0.65")
    assert settlement.at == ny(SETTLED, 17)

    result = run(cds(), "0.01", size, payments)
    (fill,) = result.fills
    booked = sum((cents(size * amount) for amount in [*premium, accrued]), D(0))
    expected = (
        START_CASH - cents(size * D("0.01")) - fill.commission + booked + cents(size * D("0.65"))
    )
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, cds())


@pytest.mark.parametrize(("determined", "days"), [(date(2025, 7, 17), 0), (date(2025, 7, 18), 1)])
def test_an_event_on_a_coupon_day_owes_no_premium_past_that_coupon(
    determined: date, days: int
) -> None:
    # The coupon of 17 July pays for every day to it, and the third period has 92.
    event = replace(EVENT, determined_on=determined)
    payments = credit_default_payments(
        cds(), CALENDARS, PAID, start=FIRST, end=LAST, events=[event]
    )
    coupons, owed = payments.distributions[:2], payments.distributions[2:]
    assert [d.at for d in coupons] == [ny(date(2025, 4, 17), 17), ny(date(2025, 7, 17), 17)]
    with accounting_context():
        accrued = [-(D("0.01") * D(repr(92 / 360)) * D(days) / D(92))] if days else []
    assert [d.per_unit for d in owed] == accrued
    assert payments.settlements[0].settlement.price == D("0.65")


def test_without_an_event_the_protection_expires_at_nothing() -> None:
    # Its year ends on Saturday 17 January 2026, Monday the 19th, modified following.
    record = cds(last_trade_at=ny(date(2026, 1, 19), 17))
    payments = credit_default_payments(record, CALENDARS, PAID, start=FIRST, end=LAST)

    assert len(payments.distributions) == 4
    assert all(d.per_unit < 0 for d in payments.distributions)
    (settlement,) = payments.settlements
    assert settlement.settlement.price == D("0")
    # Another entity's event is not this swap's.
    other = CreditEvent("ABC Inc", DETERMINED, D("0.2"), SETTLED, ny(SETTLED, 9))
    assert (
        credit_default_payments(record, CALENDARS, PAID, start=FIRST, end=LAST, events=[other])
        == payments
    )


def test_an_auction_read_before_it_was_published_is_refused() -> None:
    late = replace(EVENT, at=ny(SETTLED, 18))
    with pytest.raises(ScheduleValidationError, match="published at"):
        credit_default_payments(cds(), CALENDARS, PAID, start=FIRST, end=LAST, events=[late])


def test_a_swap_still_trading_after_its_credit_event_is_refused() -> None:
    with pytest.raises(ScheduleValidationError, match="credit event or an early redemption"):
        credit_default_payments(
            cds(last_trade_at=ny(date(2026, 1, 20), 17)),
            CALENDARS,
            PAID,
            start=FIRST,
            end=LAST,
            events=[EVENT],
        )


def test_two_different_events_of_one_reference_are_refused() -> None:
    second = replace(EVENT, determined_on=date(2025, 9, 1), settled_on=date(2025, 9, 15))
    with pytest.raises(ScheduleValidationError, match="triggered once"):
        credit_default_payments(
            cds(), CALENDARS, PAID, start=FIRST, end=LAST, events=[EVENT, second]
        )


# --- a total return swap ---------------------------------------------------------

PRICES = [
    PublishedPrice("REF", START, D("100"), ny(START, 16)),
    PublishedPrice("REF", date(2025, 4, 17), D("105"), ny(date(2025, 4, 17), 16)),
    PublishedPrice("REF", date(2025, 7, 17), D("102"), ny(date(2025, 7, 17), 16)),
]


def trs() -> InstrumentRecord:
    return InstrumentRecord(
        "REF-TRS-6M",
        AssetType.TOTAL_RETURN_SWAP,
        "XOTC",
        "USD",
        economics=SIGNED,
        last_trade_at=ny(date(2025, 7, 17), 17),
        terms=TotalReturnSwapTerms(
            "USD",
            START,
            Tenor.parse("6M"),
            "REF",
            D("10"),
            FixedLeg(D("1000"), D("0.04"), DayCount.ACT_360, QUARTERLY),
        ),
    )


def test_a_total_return_receiver_is_paid_the_reference_s_return_less_its_funding() -> None:
    size = D("100")
    dividend = ReferenceDividend("REF", date(2025, 3, 3), D("1"), ny(date(2025, 2, 14), 9))
    payments = total_return_payments(
        trs(), CALENDARS, PAID, start=FIRST, end=LAST, prices=PRICES, dividends=[dividend]
    )
    with accounting_context():
        first = D("10") * (D("105") - D("100") + D("1")) - D("1000") * D("0.04") * D(repr(90 / 360))
        second = D("10") * (D("102") - D("105")) - D("1000") * D("0.04") * D(repr(91 / 360))
    assert [d.per_unit for d in payments.distributions] == [first, second]
    assert first == D("50") and second < 0

    result = run(trs(), "0", size, payments)
    (fill,) = result.fills
    expected = START_CASH - fill.commission + cents(size * first) + cents(size * second)
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, trs())


def test_a_dividend_ex_on_a_reset_belongs_to_the_period_it_ends() -> None:
    # Ex on 17 April, the first period's end and the second's start: the 17th's
    # price is already ex, so the first period, whose return the drop is in,
    # is paid the dividend, and the second, which starts from the ex price,
    # is not (W15, VF16).
    dividend = ReferenceDividend("REF", date(2025, 4, 17), D("2"), ny(date(2025, 4, 1), 9))
    payments = total_return_payments(
        trs(), CALENDARS, PAID, start=FIRST, end=LAST, prices=PRICES, dividends=[dividend]
    )
    with accounting_context():
        first = D("10") * (D("105") - D("100") + D("2")) - D("1000") * D("0.04") * D(repr(90 / 360))
        second = D("10") * (D("102") - D("105")) - D("1000") * D("0.04") * D(repr(91 / 360))
    assert [d.per_unit for d in payments.distributions] == [first, second]


def test_a_reset_price_not_yet_published_is_refused() -> None:
    late = [replace(PRICES[1], at=ny(date(2025, 4, 18), 9)), PRICES[0], PRICES[2]]
    with pytest.raises(ScheduleValidationError, match="after it"):
        total_return_payments(trs(), CALENDARS, PAID, start=FIRST, end=LAST, prices=late)


# --- a securities loan --------------------------------------------------------------


def test_a_lender_is_billed_its_fee_monthly_and_the_loan_returns_at_nothing() -> None:
    size = D("2")
    record = InstrumentRecord(
        "SHARE-LOAN",
        AssetType.SECURITIES_LOAN,
        "XOTC",
        "USD",
        economics=SIGNED,
        last_trade_at=ny(date(2025, 4, 17), 17),
        terms=SecuritiesLoanTerms(
            "USD",
            "SHARE",
            D("1000"),
            D("100000"),
            D("0.005"),
            DayCount.ACT_360,
            START,
            date(2025, 4, 17),
            LegSchedule(Tenor.parse("1M"), BusinessDayConvention.FOLLOWING, ("USNY",), False),
            "US treasuries",
        ),
    )
    payments = securities_loan_payments(record, CALENDARS, PAID, start=FIRST, end=LAST)
    with accounting_context():
        fees = [D("0.005") * D("100000") * D(repr(days / 360)) for days in (31, 28, 31)]
    assert [d.per_unit for d in payments.distributions] == fees
    assert {d.kind for d in payments.distributions} == {CashFlowKind.FEE}

    result = run(record, "0", size, payments)
    (fill,) = result.fills
    expected = START_CASH - fill.commission + sum((cents(size * fee) for fee in fees), D(0))
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, record)


# --- a structured note -----------------------------------------------------------------

STRIKE_DAY, MATURITY = START, date(2026, 1, 16)
NOTE_PRICES = [
    PublishedPrice("UND", STRIKE_DAY, D("50"), ny(STRIKE_DAY, 16)),
    PublishedPrice("UND", date(2025, 4, 15), D("38"), ny(date(2025, 4, 15), 16)),
    PublishedPrice("UND", date(2025, 7, 15), D("52"), ny(date(2025, 7, 15), 16)),
    PublishedPrice("UND", date(2026, 1, 15), D("30"), ny(date(2026, 1, 15), 16)),
]


def note(last_trade_at: float, autocall: bool = True) -> InstrumentRecord:
    barrier = D("0.7")
    return InstrumentRecord(
        "UND-NOTE",
        AssetType.STRUCTURED_NOTE,
        "XOTC",
        "USD",
        # Quoted per hundred of a 1,000 notional: a multiplier of 10.
        economics=InstrumentEconomics(D("10"), SettlementModel.CASH_EQUITY),
        last_trade_at=last_trade_at,
        terms=StructuredNoteTerms(
            "USD",
            STRIKE_DAY,
            MATURITY,
            D("1000"),
            "UND",
            None,
            (
                NoteCoupon(date(2025, 4, 15), date(2025, 4, 17), D("0.02"), D("0.8")),
                NoteCoupon(date(2025, 7, 15), date(2025, 7, 17), D("0.02"), D("0.8")),
            ),
            (NoteAutocall(date(2025, 7, 15), date(2025, 7, 17), D("1"), D("1")),)
            if autocall
            else (),
            date(2026, 1, 15),
            (PayoffSegment(D(0), barrier, D(0), D(1)), PayoffSegment(barrier, None, D(1), D(0))),
        ),
    )


def test_a_note_pays_the_coupon_whose_barrier_holds_and_is_called_at_par() -> None:
    size = D("10")
    record = note(ny(date(2025, 7, 17), 17))
    payments = structured_note_payments(
        record, CALENDARS, PAID, start=FIRST, end=LAST, prices=NOTE_PRICES
    )

    (coupon,) = payments.distributions  # April's at 76% is below its 80% barrier
    assert (coupon.per_unit, coupon.at) == (D("20"), ny(date(2025, 7, 17), 17))
    (called,) = payments.settlements
    assert called.settlement.price == D("100")  # par of 1,000, quoted per hundred
    result = run(record, "99", size, payments)
    (fill,) = result.fills
    expected = (
        START_CASH - size * D("99") * D("10") - fill.commission + size * D("20") + size * D("1000")
    )
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, record)


def test_a_note_never_called_redeems_its_performance_below_the_barrier() -> None:
    size = D("10")
    record = note(ny(MATURITY, 17), autocall=False)
    payments = structured_note_payments(
        record, CALENDARS, PAID, start=FIRST, end=LAST, prices=NOTE_PRICES
    )

    (coupon,) = payments.distributions
    assert coupon.per_unit == D("20")
    (settlement,) = payments.settlements
    # 30 over 50 is 60%, below the 70% barrier: it redeems 600 of 1,000.
    assert settlement.settlement.price == D("60")
    assert settlement.at == ny(MATURITY, 17)
    result = run(record, "99", size, payments)
    (fill,) = result.fills
    expected = (
        START_CASH - size * D("99") * D("10") - fill.commission + size * D("20") + size * D("600")
    )
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, record)


def test_two_coupons_paid_on_one_day_are_booked_as_one_payment() -> None:
    # A note that saves its coupons for maturity: a run applies one payment of a kind to an
    # asset at an instant, and refused these as two before v4.4.0's release (W22).
    base = note(ny(MATURITY, 17), autocall=False)
    assert isinstance(base.terms, StructuredNoteTerms)
    saved = tuple(replace(c, paid=MATURITY, barrier=None) for c in base.terms.coupons)
    record = replace(base, terms=replace(base.terms, coupons=saved))
    payments = structured_note_payments(
        record, CALENDARS, PAID, start=FIRST, end=LAST, prices=NOTE_PRICES
    )

    (both,) = payments.distributions
    assert (both.per_unit, both.at) == (D("40"), ny(MATURITY, 17))
    result = run(record, "99", D("10"), payments)
    (fill,) = result.fills
    expected = START_CASH - D("9900") - fill.commission + D("400") + D("6000")
    assert result.state.portfolio.cash.balance("USD") == expected


def test_an_initial_level_is_read_as_published_by_the_payment_that_needs_it() -> None:
    # Nothing is paid on the issue day, so the level it sets is needed by the first payment that
    # reads it: 17 April's coupon, whose observation is then below its barrier at 76%.
    record = note(ny(MATURITY, 17), autocall=False)
    observed = NOTE_PRICES[1:]

    def redeemed(*struck: PublishedPrice) -> Decimal:
        payments = structured_note_payments(
            record, CALENDARS, PAID, start=FIRST, end=LAST, prices=[*struck, *observed]
        )
        assert [d.at for d in payments.distributions] == [ny(date(2025, 7, 17), 17)]
        return payments.settlements[0].settlement.price

    def struck(level: str, at: float) -> PublishedPrice:
        return PublishedPrice("UND", STRIKE_DAY, D(level), at)

    evening = struck("50", ny(STRIKE_DAY, 20))  # after the hour that day's payments are made at
    assert redeemed(evening) == D("60")
    # Corrected to 40 in June: the payments after it read 30 at the end as 75%, above the barrier.
    assert redeemed(evening, struck("40", ny(date(2025, 6, 2), 9))) == D("100")
    assert redeemed(evening, struck("40", ny(MATURITY, 18))) == D("60")
    with pytest.raises(ScheduleValidationError, match=f"price on {STRIKE_DAY}, published only"):
        redeemed(struck("50", ny(date(2025, 4, 17), 18)))


def test_a_note_called_early_but_still_trading_is_refused() -> None:
    with pytest.raises(ScheduleValidationError, match="early redemption"):
        structured_note_payments(
            note(ny(MATURITY, 17)), CALENDARS, PAID, start=FIRST, end=LAST, prices=NOTE_PRICES
        )
