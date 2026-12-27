"""A credit index, a resetting swap, a marked loan and a barrier note booked on a run (v4.4).

ADR-0083 (ledger LIM-014). Each contract's cash, by hand or against contracts
already proven, on a weekday calendar, paid at 17:00 in New York, bought at its
first quote on Friday 17 January 2025:

* **A credit index** of four names, one of which defaults in its third quarter
  and another in its last days, its auction settled after the last coupon: it
  is booked, payment for payment, what four single-name swaps at its weights
  are, and stands until the last auction.
* **A total return swap** on REF at 100, 125 and 100, reset two ways: its
  second quarter funded on the units' new worth, or on as many units as its
  notional buys.
* **A securities loan** at 102% of a share's price, marked on each business
  day's close before it: a week's fee, a day at a time.
* **A note** on the worse of two shares: neither closes at its 70% barrier, and
  one trades through it on one day, so watched continuously it redeems the
  worse performance and watched on closes it redeems par.

A price, a range or a result not published by the payment that reads it is
refused, never assumed, and a record is refused if it trades on after its end.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.backtesting.contract_payments import (
    CreditEvent,
    PublishedPrice,
    PublishedRange,
    barrier_touched,
    credit_default_payments,
    credit_index_payments,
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
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import (
    BarrierDirection,
    BarrierObservation,
    BasketMember,
    BasketPerformance,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FixedLeg,
    IndexConstituent,
    LegSchedule,
    LoanRevaluation,
    NoteBarrier,
    NoteBasket,
    PayoffSegment,
    RatesTerms,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnReset,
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
FIRST, LAST = ny(START, 10), ny(date(2026, 3, 2), 10)


class Trader(BaseStrategy):
    """Trades its one order at the first quote."""

    def __init__(self, asset: str, size: Decimal) -> None:
        self._order: dict[str, Decimal] = {asset: size}

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        asset = event.quote.asset_id
        if event.quote.timestamp != FIRST or asset not in self._order:
            return ()
        return (Intent("S", asset, self._order.pop(asset), terms=OrderTerms(), timestamp=FIRST),)


def run(record: InstrumentRecord, price: str, size: Decimal, payments: RatesPayments) -> Any:
    base = backtest_config("S")
    config = replace(base, pipeline=replace(base.pipeline, instruments=registry_of(record)))
    quotes = [
        quote(record.asset_id, at, D(price)) for at in (FIRST, ny(date(2025, 1, 21), 10), LAST)
    ]
    return BacktestEngine.run(
        config,
        MarketDataset.of("CONTRACTS", quotes),
        running_strategy_state("S", Trader(record.asset_id, size)),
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


def record(
    symbol: str, kind: AssetType, terms: RatesTerms, stops: date, *, signed: bool = True
) -> InstrumentRecord:
    economics = SIGNED if signed else InstrumentEconomics(D("10"), SettlementModel.CASH_EQUITY)
    return InstrumentRecord(
        symbol, kind, "XOTC", "USD", economics=economics, last_trade_at=ny(stops, 17), terms=terms
    )


# --- a credit index --------------------------------------------------------------------

WEIGHTS = {"A Corp": D("0.4"), "B Corp": D("0.3"), "C Corp": D("0.2"), "D Corp": D("0.1")}
PREMIUM = FixedLeg(D("1"), D("0.05"), DayCount.ACT_360, QUARTERLY)
#: A year from Friday 17 January 2025 is a Saturday: the last period ends on Monday the 19th.
ENDS = date(2026, 1, 19)
IN_THE_THIRD_QUARTER = CreditEvent(
    "B Corp", date(2025, 8, 5), D("0.35"), date(2025, 8, 20), ny(date(2025, 8, 19), 12)
)
AT_THE_END = CreditEvent(
    "D Corp", date(2026, 1, 14), D("0.1"), date(2026, 2, 11), ny(date(2026, 2, 10), 12)
)
EVENTS = [IN_THE_THIRD_QUARTER, AT_THE_END]


def index(stops: date) -> InstrumentRecord:
    members = tuple(IndexConstituent(name, weight) for name, weight in WEIGHTS.items())
    return record(
        "CDX-TEST-1Y",
        AssetType.CREDIT_DEFAULT_SWAP,
        CreditIndexTerms("USD", START, Tenor.parse("1Y"), "CDX.TEST", members, PREMIUM),
        stops,
    )


def singles(events: Sequence[CreditEvent]) -> list[RatesPayments]:
    """Four single-name swaps at the index's weights, each settled at its own event."""

    found = []
    for name, weight in WEIGHTS.items():
        event = next((e for e in events if e.reference == name), None)
        terms = CreditDefaultSwapTerms(
            "USD", START, Tenor.parse("1Y"), name, replace(PREMIUM, notional=weight)
        )
        stops = ENDS if event is None else event.settled_on
        single = record(f"{name[0]}-CDS", AssetType.CREDIT_DEFAULT_SWAP, terms, stops)
        found.append(
            credit_default_payments(single, CALENDARS, PAID, start=FIRST, end=LAST, events=events)
        )
    return found


def by_instant(payments: Iterable[RatesPayments]) -> dict[float, Decimal]:
    """Every payment a unit held is due, distribution or settlement, by when."""

    due: dict[float, Decimal] = defaultdict(Decimal)
    with accounting_context():
        for item in payments:
            for paid in item.distributions:
                due[paid.at] += paid.per_unit
            for closing in item.settlements:
                due[closing.at] += closing.settlement.price
    return {at: amount for at, amount in due.items() if amount}


@pytest.mark.parametrize("events", [[], [IN_THE_THIRD_QUARTER], EVENTS], ids=["none", "one", "two"])
def test_an_index_is_booked_what_its_constituents_are(events: list[CreditEvent]) -> None:
    stops = max([ENDS, *(e.settled_on for e in events)])
    payments = credit_index_payments(
        index(stops), CALENDARS, PAID, start=FIRST, end=LAST, events=events
    )

    with accounting_context():
        quantum = D("1e-30")
        mine = {at: +amount.quantize(quantum) for at, amount in by_instant([payments]).items()}
        theirs = {
            at: +amount.quantize(quantum) for at, amount in by_instant(singles(events)).items()
        }
    assert mine == theirs
    (settlement,) = payments.settlements
    assert (settlement.settlement.price, settlement.at) == (D(0), ny(stops, 17))


def test_an_index_pays_each_event_and_goes_on_with_the_rest() -> None:
    size, traded = D("100000"), index(AT_THE_END.settled_on)
    payments = credit_index_payments(traded, CALENDARS, PAID, start=FIRST, end=LAST, events=EVENTS)
    with accounting_context():

        def premium(weight: str, days: int, over: int = 360) -> Decimal:
            return -(D("0.05") * D(weight) * D(repr(days / over)))

        # Four quarters of 90, 91, 92 and 94 days; B Corp gone for the last two, D Corp for the
        # last. Each event owes the premium its weight accrued to it and is paid its loss.
        third = -(D("0.05") * D("0.3") * D(repr(92 / 360)) * D(19) / D(92))
        fourth = -(D("0.05") * D("0.1") * D(repr(94 / 360)) * D(89) / D(94))
        expected = [
            (date(2025, 4, 17), premium("1", 90)),
            (date(2025, 7, 17), premium("1", 91)),
            (date(2025, 8, 20), third + D("0.3") * D("0.65")),
            (date(2025, 10, 17), premium("0.7", 92)),
            (date(2026, 1, 19), premium("0.6", 94)),
            (date(2026, 2, 11), fourth + D("0.1") * D("0.9")),
        ]
    placed = payments.distributions
    assert [d.at for d in placed] == [ny(day, 17) for day, _ in expected]
    for booked, (_, amount) in zip(placed, expected, strict=True):
        assert abs(booked.per_unit - amount) < D("1e-30")
    # What an event pays and what it owes fall due together, and are one payment.
    assert placed[2].reference.endswith(
        "B Corp:2025-08-05:accrued premium+B Corp:2025-08-05:protection"
    )

    result = run(traded, "0.02", size, payments)
    (fill,) = result.fills
    cash = START_CASH - cents(size * D("0.02")) - fill.commission
    cash += sum((cents(size * amount) for _, amount in expected), D(0))
    assert result.state.portfolio.cash.balance("USD") == cash
    assert closed(result, traded)


def test_an_index_whose_every_name_defaults_ends_at_the_last_auction() -> None:
    first = IN_THE_THIRD_QUARTER
    all_four = [
        replace(first, reference=name, settled_on=first.settled_on + timedelta(days=7 * k))
        for k, name in enumerate(WEIGHTS)
    ]
    stops = all_four[-1].settled_on
    payments = credit_index_payments(
        index(stops), CALENDARS, PAID, start=FIRST, end=LAST, events=all_four
    )

    (settlement,) = payments.settlements
    assert settlement.at == ny(stops, 17) and settlement.settlement.price == 0
    assert "every constituent defaulted" in settlement.settlement.reference
    # Two coupons, and each name's loss less its accrued premium: nothing after them.
    assert len(payments.distributions) == 2 + len(WEIGHTS)
    with accounting_context():
        accrued = D("0.05") * D(repr(92 / 360)) * D(19) / D(92)
        paid = sum((d.per_unit for d in payments.distributions[2:]), D(0))
    assert abs(paid - (D("0.65") - accrued)) < D("1e-25")


def test_an_index_reads_only_its_own_events_each_once_and_as_published() -> None:
    def book(*events: CreditEvent, stops: date = ENDS) -> RatesPayments:
        return credit_index_payments(
            index(stops), CALENDARS, PAID, start=FIRST, end=LAST, events=events
        )

    another = replace(IN_THE_THIRD_QUARTER, reference="E Corp")
    before = replace(IN_THE_THIRD_QUARTER, determined_on=date(2025, 1, 16))
    assert book(another, before) == book()
    # The same result, supplied twice, is one event.
    assert book(IN_THE_THIRD_QUARTER, IN_THE_THIRD_QUARTER) == book(IN_THE_THIRD_QUARTER)
    again = replace(
        IN_THE_THIRD_QUARTER, determined_on=date(2025, 9, 1), settled_on=date(2025, 9, 15)
    )
    with pytest.raises(ScheduleValidationError, match="B Corp has 2 different credit events"):
        book(IN_THE_THIRD_QUARTER, again)
    late = replace(IN_THE_THIRD_QUARTER, at=ny(date(2025, 8, 20), 18))
    with pytest.raises(ScheduleValidationError, match="published at"):
        book(late)
    # It stands until its last auction is paid, and trades no longer than that.
    with pytest.raises(ScheduleValidationError, match="stops trading by then"):
        book(stops=date(2026, 1, 20))
    with pytest.raises(ScheduleValidationError, match="declares no credit index terms"):
        credit_index_payments(
            record("S", AssetType.CREDIT_DEFAULT_SWAP, single_terms(), ENDS),
            CALENDARS, PAID, start=FIRST, end=LAST,
        )  # fmt: skip


def single_terms() -> CreditDefaultSwapTerms:
    return CreditDefaultSwapTerms("USD", START, Tenor.parse("1Y"), "A Corp", PREMIUM)


# --- a total return swap, reset ----------------------------------------------------------

RESETS = (date(2025, 4, 17), date(2025, 7, 17))
REF = [
    PublishedPrice("REF", day, D(price), ny(day, 16))
    for day, price in ((START, "100"), (RESETS[0], "125"), (RESETS[1], "100"))
]


def trs(reset: TotalReturnReset) -> InstrumentRecord:
    funding = FixedLeg(D("1000"), D("0.04"), DayCount.ACT_360, QUARTERLY)
    return record(
        "REF-TRS-6M",
        AssetType.TOTAL_RETURN_SWAP,
        TotalReturnSwapTerms("USD", START, Tenor.parse("6M"), "REF", D("10"), funding, reset),
        RESETS[1],
    )


@pytest.mark.parametrize(
    ("reset", "units", "notional"),
    [
        (TotalReturnReset.NONE, "10", "1000"),
        (TotalReturnReset.FUNDING, "10", "1250"),
        (TotalReturnReset.UNITS, "8", "1000"),
    ],
)
def test_a_resets_second_period_is_on_the_exposure_it_sets(
    reset: TotalReturnReset, units: str, notional: str
) -> None:
    size = D("100")
    payments = total_return_payments(trs(reset), CALENDARS, PAID, start=FIRST, end=LAST, prices=REF)
    with accounting_context():
        # The first period is as stated whichever it is: ten units and a thousand.
        first = D("10") * D("25") - D("1000") * D("0.04") * D(repr(90 / 360))
        second = D(units) * D("-25") - D(notional) * D("0.04") * D(repr(91 / 360))
    assert [d.per_unit for d in payments.distributions] == [first, second]

    result = run(trs(reset), "0", size, payments)
    (fill,) = result.fills
    expected = START_CASH - fill.commission + cents(size * first) + cents(size * second)
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, trs(reset))


# --- a securities loan, marked each day ----------------------------------------------------

#: A fortnight's loan over Presidents' Day, Monday 17 February.
HOLIDAY = {"USNY": Weekdays(frozenset({date(2025, 2, 17)}))}
LENT, RETURNED = date(2025, 2, 11), date(2025, 2, 19)
SHARE = [
    PublishedPrice("SHARE", day, D(price), ny(day, 16))
    for day, price in (
        (date(2025, 2, 10), "50"),
        (date(2025, 2, 11), "51"),
        (date(2025, 2, 12), "52"),
        (date(2025, 2, 13), "53"),
        (date(2025, 2, 14), "54"),
        (date(2025, 2, 18), "60"),
    )
]


def loan(marking: LoanRevaluation | None = None) -> InstrumentRecord:
    marking = marking or LoanRevaluation(D("1.02"), 1, ("USNY",))
    return record(
        "SHARE-LOAN",
        AssetType.SECURITIES_LOAN,
        SecuritiesLoanTerms(
            "USD", "SHARE", D("1000"), None, D("0.05"), DayCount.ACT_360, LENT, RETURNED, None,
            "cash at 102%", marking,
        ),
        RETURNED,
    )  # fmt: skip


def test_a_marked_loan_earns_its_fee_on_each_days_price() -> None:
    size = D("-3")  # borrowed: a negative quantity pays the fee
    payments = securities_loan_payments(loan(), HOLIDAY, PAID, start=FIRST, end=LAST, prices=SHARE)
    # Tuesday 11 to Tuesday 18, eight nights: Tuesday to Friday on the close before each, the
    # weekend and the holiday with Friday, Tuesday the 18th on Friday's own close.
    with accounting_context():
        weighed = D("50") + D("51") + D("52") + D("53") * 4 + D("54")
        fee = D("0.05") * (D("1000") * D("1.02") * weighed / D(360))
    (bill,) = payments.distributions
    assert (bill.per_unit, bill.kind, bill.at) == (fee, CashFlowKind.FEE, ny(RETURNED, 17))

    result = run(loan(), "0", size, payments)
    (fill,) = result.fills
    assert result.state.portfolio.cash.balance("USD") == (
        START_CASH - fill.commission + cents(size * fee)
    )
    assert closed(result, loan())


def test_a_marked_loan_needs_each_mark_published_by_its_bill() -> None:
    def bill(prices: list[PublishedPrice], calendars: Any = HOLIDAY) -> RatesPayments:
        return securities_loan_payments(
            loan(), calendars, PAID, start=FIRST, end=LAST, prices=prices
        )

    with pytest.raises(ScheduleValidationError, match="SHARE's price on 2025-02-13, and none"):
        bill([p for p in SHARE if p.on != date(2025, 2, 13)])
    late = [replace(p, at=ny(date(2025, 2, 20), 9)) if p.value == D(54) else p for p in SHARE]
    with pytest.raises(ScheduleValidationError, match="after it"):
        bill(late)
    # A correction published by the bill is what the bill reads.
    corrected = PublishedPrice("SHARE", date(2025, 2, 10), D("40"), ny(date(2025, 2, 12), 9))
    with accounting_context():
        moved = bill([*SHARE, corrected]).distributions[0].per_unit
        less = D("0.05") * (D("1000") * D("1.02") * D(-10) / D(360))
        assert abs(moved - bill(SHARE).distributions[0].per_unit - less) < D("1e-30")
    with pytest.raises(ScheduleValidationError, match="no calendar"):
        bill(SHARE, calendars={})


# --- a note on the worse of two, with a barrier ----------------------------------------------

MATURES, FINAL = date(2025, 2, 21), date(2025, 2, 19)
WINDOW = [START + timedelta(days=k) for k in range(1, (FINAL - START).days + 1)]
TRADED = [day for day in WINDOW if day.weekday() < 5]
#: The day BBB trades at 34 on 50, 68%, and closes at 41.
THROUGH = date(2025, 2, 6)


def note(observation: BarrierObservation, stops: date = MATURES) -> InstrumentRecord:
    worse = (PayoffSegment(D(0), D(1), D(0), D(1)), PayoffSegment(D(1), None, D(1), D(0)))
    par = (PayoffSegment(D(0), None, D(1), D(0)),)
    basket = NoteBasket(
        (BasketMember("AAA", D("100")), BasketMember("BBB", None)), BasketPerformance.WORST_OF
    )
    barrier = NoteBarrier(
        D("0.7"), BarrierDirection.DOWN, observation, WINDOW[0], FINAL, ("USNY",), worse
    )
    return record(
        "WORST-NOTE",
        AssetType.STRUCTURED_NOTE,
        StructuredNoteTerms(
            "USD", START, MATURES, D("1000"), basket, None, (), (), FINAL, par, barrier
        ),
        stops,
        signed=False,
    )


PRICES = [
    PublishedPrice("BBB", START, D("50"), ny(START, 16)),
    *(PublishedPrice("AAA", day, D("95"), ny(day, 16)) for day in TRADED),
    *(PublishedPrice("BBB", day, D("41"), ny(day, 16)) for day in TRADED),
]
RANGES = [
    *(PublishedRange("AAA", day, D("94"), D("96"), ny(day, 18)) for day in TRADED),
    *(
        PublishedRange("BBB", day, D("34") if day == THROUGH else D("40"), D("42"), ny(day, 18))
        for day in TRADED
    ),
]


def book(
    observation: BarrierObservation,
    prices: Sequence[PublishedPrice] = PRICES,
    ranges: Sequence[PublishedRange] = RANGES,
) -> RatesPayments:
    return structured_note_payments(
        note(observation), CALENDARS, PAID, start=FIRST, end=LAST, prices=prices, ranges=ranges
    )


@pytest.mark.parametrize(
    ("observation", "redeemed"),
    [(BarrierObservation.CONTINUOUS, "820"), (BarrierObservation.DAILY_CLOSE, "1000")],
)
def test_a_barrier_traded_through_is_touched_only_if_it_is_watched_continuously(
    observation: BarrierObservation, redeemed: str
) -> None:
    size = D("10")
    payments = book(observation)

    # Both end where they closed: AAA at 95% and BBB at 82%, the worse.
    (settlement,) = payments.settlements
    assert settlement.settlement.price == D(redeemed) / 10  # quoted per hundred
    assert settlement.at == ny(MATURES, 17)
    result = run(note(observation), "98", size, payments)
    (fill,) = result.fills
    expected = START_CASH - size * D("98") * D("10") - fill.commission + size * D(redeemed)
    assert result.state.portfolio.cash.balance("USD") == expected
    assert closed(result, note(observation))


def test_every_day_before_the_touch_is_read_and_none_after_it() -> None:
    kept = [r for r in RANGES if r.on <= THROUGH]
    assert book(BarrierObservation.CONTINUOUS, ranges=kept) == book(BarrierObservation.CONTINUOUS)
    missing = [r for r in RANGES if r.on != TRADED[3]]
    with pytest.raises(ScheduleValidationError, match=f"range on {TRADED[3]}, and none"):
        book(BarrierObservation.CONTINUOUS, ranges=missing)
    late = [replace(r, at=ny(MATURES, 18)) if r.on == TRADED[2] else r for r in RANGES]
    with pytest.raises(ScheduleValidationError, match="after it"):
        book(BarrierObservation.CONTINUOUS, ranges=late)
    twice = [*RANGES, replace(RANGES[0], low=D("50"))]
    with pytest.raises(ScheduleValidationError, match="published twice"):
        book(BarrierObservation.CONTINUOUS, ranges=twice)
    # Watched on closes, it reads none of them.
    assert book(BarrierObservation.DAILY_CLOSE, ranges=()) == book(BarrierObservation.DAILY_CLOSE)
    with pytest.raises(ScheduleValidationError, match="two positive prices"):
        PublishedRange("AAA", START, D(0), D(1), 0.0)
    with pytest.raises(ScheduleValidationError, match="runs from 2 to 1"):
        PublishedRange("AAA", START, D(2), D(1), 0.0)


def test_a_valuation_is_told_of_a_touch_as_the_booking_reads_it() -> None:
    terms = note(BarrierObservation.CONTINUOUS).terms
    assert isinstance(terms, StructuredNoteTerms)

    def touched(through: date, at: float) -> bool:
        return barrier_touched(
            terms, CALENDARS, through=through, at=at, prices=PRICES, ranges=RANGES
        )

    before = THROUGH - timedelta(days=1)
    assert not touched(START, ny(START, 18))
    assert not touched(before, ny(before, 19))
    assert touched(THROUGH, ny(THROUGH, 19))
    # That evening's range is not known that afternoon.
    with pytest.raises(ScheduleValidationError, match="after it"):
        touched(THROUGH, ny(THROUGH, 15))
    plain = replace(terms, barrier=None)
    with pytest.raises(ScheduleValidationError, match="has one to touch"):
        barrier_touched(plain, CALENDARS, through=FINAL, at=LAST)


# --- records --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "stated",
    [
        index(ENDS),
        trs(TotalReturnReset.FUNDING),
        trs(TotalReturnReset.UNITS),
        loan(),
        note(BarrierObservation.CONTINUOUS),
        note(BarrierObservation.DAILY_CLOSE),
    ],
    ids=["index", "funding", "units", "loan", "continuous", "closes"],
)
def test_each_record_persists_with_its_terms(stated: InstrumentRecord) -> None:
    registry = registry_of(stated)
    assert restore(from_primitives(deserialize(serialize(capture(registry))))) == registry


def test_an_index_is_a_credit_default_swaps_record() -> None:
    terms = index(ENDS).terms
    assert isinstance(terms, CreditIndexTerms)
    with pytest.raises(InstrumentInputError, match="CreditIndexTerms are a"):
        record("X", AssetType.SWAP, terms, ENDS)
