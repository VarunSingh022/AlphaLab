"""Swaps of two legs, caps and swaptions, held through every driver (V45-F19, V45-F33, ADR-0113).

Every cash flow is worked out by hand, on a weekday calendar and booked at 17:00 in New York:

* **A cross-currency swap** of a million euros against 1.10 dollars each for six months, its dollar
  side set again after three at 1.05. A million euros go out and 1,100,000 dollars come in; three
  months later 50,000 dollars go back; and at the end the rest is returned.
* **A cap** at 4.05% on fixings of 4.30%, 4.20%, 4.10% and 4.00%: it pays for three of the four.
* **A receiver's right to a swap**: an option on the swap's own record, struck at nothing, and
  exercised into it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.rates_payments import PaymentTime, PublishedFixing, rates_payments
from alphalab.backtesting.schedule import ScheduledExpiry, ScheduleValidationError
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.portfolio.fx import FxRate
from alphalab.portfolio.types import TransactionType
from alphalab.rates import (
    CapFloorTerms,
    FixedLeg,
    FloatingLeg,
    FxReset,
    LegSchedule,
    PrincipalExchange,
    RateOption,
    StubPlacement,
    StubRate,
    SwapSide,
    SwapTerms,
    TwoLegSwapTerms,
)
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, through_every_driver
from tests.integration.harness import START_CASH, permissive_risk_limits, quote, registry_of

D = Decimal
NY = ZoneInfo("America/New_York")
PAID = PaymentTime("America/New_York", time(17))
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS = {"USNY": Weekdays(), "TARGET": Weekdays()}


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


START = date(2025, 1, 17)
DAYS = [date(2025, 1, 15), date(2025, 4, 15), date(2025, 7, 15), date(2025, 10, 15)]
QUARTERS = [date(2025, 4, 17), date(2025, 7, 17), date(2025, 10, 17), date(2026, 1, 19)]
SOFR, EURIBOR = ("0.043", "0.042", "0.041", "0.040"), ("0.028", "0.025", "0.024", "0.023")


def _published(index: str, values: Sequence[str]) -> list[PublishedFixing]:
    return [
        PublishedFixing(index, day, D(value), ny(day, 11))
        for day, value in zip(DAYS, values, strict=False)
    ]


FIXINGS = [
    *_published("USD-3M", SOFR), *_published("EUR-3M", EURIBOR),
    *_published("EUR/USD", ("1.10", "1.05", "1.08")),
]  # fmt: skip
VALUED = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True)


def _floats(index: str, calendar: str, notional: str = "1") -> FloatingLeg:
    schedule = LegSchedule(Tenor.parse("3M"), MODIFIED, (calendar,), False)
    return FloatingLeg(D(notional), index, D(0), DayCount.ACT_360, schedule, 2, "T")


def _record(symbol: str, terms: Any, ends: date, **stated: Any) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, stated.pop("kind", AssetType.SWAP), "XOTC", "USD",
        **{"economics": VALUED, "last_trade_at": ny(ends, 17), "terms": terms, **stated},
    )  # fmt: skip


class _Holds(BaseStrategy):
    """Buys at the first quote and does nothing more."""

    def __init__(self, asset: str, units: Decimal) -> None:
        self._asset, self._units, self._done = asset, units, False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self._done or event.quote.asset_id != self._asset:
            return ()
        self._done = True
        return (Intent(SID, self._asset, self._units, timestamp=event.quote.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._done

    def restore_state(self, payload: Any, version: int) -> None:
        self._done = payload


FIRST = ny(date(2025, 1, 16), 10)  # the day before it begins


def _held(
    record: InstrumentRecord, units: str, marks: Mapping[date, str], *,
    others: Sequence[InstrumentRecord] = (), quoted: Mapping[str, Mapping[date, str]] | None = None,
    pays: InstrumentRecord | None = None, expiries: Sequence[ScheduledExpiry] = (),
) -> RunState:  # fmt: skip
    last = ny(date(2026, 1, 20), 10)
    paying = pays or record
    payments = rates_payments(paying, CALENDARS, PAID, start=FIRST, end=last, fixings=FIXINGS)
    prices = {record.asset_id: marks, **(quoted or {})}
    data = [
        quote(asset, ny(day, 10), D(price), spread=D(0))
        for asset, of in prices.items()
        for day, price in of.items()
    ]

    def both(config: RunConfig) -> RunConfig:
        held = config.pipeline
        budget = held.budget.in_currency("USD")
        settles = frozenset({"EUR"})
        limits = permissive_risk_limits(D(10**9))
        pipeline = replace(held, also_settles=settles, budget=budget, risk_limits=limits)
        return replace(config, pipeline=pipeline)

    schedule = RunSchedule.of(
        distributions=payments.distributions, settlements=payments.settlements, expiries=expiries,
        rates=[FxRate("EUR", "USD", D(rate), ny(day, 9), "T")
               for day, rate in ((date(2025, 1, 16), "1.10"), (date(2025, 4, 17), "1.05"))],
    )  # fmt: skip
    inputs = book(
        [record, *others], data, lambda: {SID: _Holds(record.asset_id, D(units))},
        capital={SID: START_CASH}, subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=schedule, configure=both,
    )  # fmt: skip
    return through_every_driver(inputs)


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


CROSS = _record(
    "EURUSD-6M",
    TwoLegSwapTerms(
        "USD", START, Tenor.parse("6M"),
        SwapSide("EUR", _floats("EUR-3M", "TARGET")),
        SwapSide("USD", _floats("USD-3M", "USNY", "1.10")),
        PrincipalExchange.INITIAL_AND_FINAL,
        reset=FxReset("USD", "EUR/USD", 2, ("USNY", "TARGET"), "T"),
    ),
    QUARTERS[1],
)  # fmt: skip


def test_a_cross_currency_swap_lends_each_currency_and_has_it_back() -> None:
    marks = {date(2025, 1, 16): "0", date(2025, 4, 22): "0", date(2025, 7, 18): "0"}
    run = _held(CROSS, "1000000", marks)
    (fill,) = run.pipeline.fills
    cash, million = run.pipeline.portfolio.cash, D(10**6)
    euros = cents(million * D("0.028") * 90 / 360) + cents(million * D("0.025") * 91 / 360)
    assert cash.balance("EUR") == euros == D("13319.44")  # the million went out and came back
    dollars = cents(D(1_100_000) * D("0.043") * 90 / 360) + cents(
        D(1_050_000) * D("0.042") * 91 / 360
    )
    assert cash.balance("USD") == START_CASH - fill.commission - dollars
    booked = [
        (tx.type, tx.currency, tx.quantity)
        for tx in run.pipeline.portfolio.ledger.transactions
        if tx.type in (TransactionType.PRINCIPAL, TransactionType.INTEREST)
    ]
    assert [(currency, amount) for kind, currency, amount in booked
            if kind is TransactionType.PRINCIPAL] == [
        ("EUR", -million), ("USD", D(1_100_000)), ("USD", D(-50_000)),
        ("EUR", million), ("USD", D(-1_050_000)),
    ]  # fmt: skip
    assert len(booked) == 9
    position = run.pipeline.portfolio.positions.get(CROSS.asset_id)
    assert position is None or position.quantity == 0  # closed at nothing, at its last payment


def test_what_the_other_side_of_it_holds_is_the_mirror() -> None:
    marks = {date(2025, 1, 16): "0", date(2025, 7, 18): "0"}
    long, short = (_held(CROSS, units, marks) for units in ("1000000", "-1000000"))
    for currency in ("EUR", "USD"):
        paid = [
            sum(
                (tx.quantity for tx in run.pipeline.portfolio.ledger.transactions
                 if tx.currency == currency
                 and tx.type in (TransactionType.PRINCIPAL, TransactionType.INTEREST)),
                D(0),
            )
            for run in (long, short)
        ]  # fmt: skip
        assert paid[0] == -paid[1] != 0


def test_a_cap_pays_what_each_fixing_is_above_it() -> None:
    terms = CapFloorTerms(
        "USD", START, Tenor.parse("1Y"), _floats("USD-3M", "USNY"), D("0.0405"), RateOption.CAP
    )
    cap = _record(
        "CAP-405", terms, QUARTERS[3], kind=AssetType.OPTION,
        economics=InstrumentEconomics(D(1), SettlementModel.OPTION_PREMIUM),
    )  # fmt: skip
    marks = {date(2025, 1, 16): "0.002", date(2025, 6, 2): "0.0015", date(2026, 1, 20): "0.001"}
    run = _held(cap, "50000000", marks)
    (fill,) = run.pipeline.fills
    size = D(50_000_000)
    paid = [
        cents(size * D(over) * days / 360)
        for over, days in (("0.0025", 90), ("0.0015", 91), ("0.0005", 92))
    ]
    assert paid == [D("31250.00"), D("18958.33"), D("6388.89")]
    premium = cents(size * D("0.002"))
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert cash == START_CASH - premium - fill.commission + sum(paid)
    floor = replace(cap, symbol="FLOOR-405", terms=replace(terms, kind=RateOption.FLOOR))
    below = rates_payments(floor, CALENDARS, PAID, start=FIRST, end=ny(QUARTERS[3], 23),
                           fixings=FIXINGS)  # fmt: skip
    (only,) = below.distributions
    assert only.at == ny(QUARTERS[3], 17)
    assert cents(only.per_unit * size) == cents(size * D("0.0005") * 94 / 360)


SCHEDULE = LegSchedule(Tenor.parse("3M"), MODIFIED, ("USNY",), False)
SWAP = _record(
    "RECEIVES-41",
    SwapTerms(
        "USD", date(2025, 4, 17), Tenor.parse("6M"),
        FixedLeg(D(1), D("0.041"), DayCount.ACT_360, SCHEDULE), _floats("USD-3M", "USNY"),
    ),
    QUARTERS[2],
)  # fmt: skip


@pytest.mark.parametrize(("kind", "sign"), [(OptionType.CALL, 1), (OptionType.PUT, -1)])
def test_a_right_to_a_swap_is_an_option_struck_at_nothing(kind: OptionType, sign: int) -> None:
    """A call gives the swap and receives 4.10%; a put takes it, and pays. Neither costs more."""

    ends = ny(date(2025, 4, 15), 16)
    right = _record(
        f"SWAPTION-{kind.name}",
        OptionTerms(
            option_type=kind, strike=D(0), exercise_style=ExerciseStyle.EUROPEAN,
            settlement=SettlementStyle.PHYSICAL, deliverable=Deliverable(SWAP.asset_id, D(1)),
            expires_at=ends, automatic_exercise=AutomaticExercise(D(0)),
            allows_negative_prices=True,
        ),
        date(2025, 4, 15), kind=AssetType.OPTION, last_trade_at=ends,
        economics=InstrumentEconomics(D(1), SettlementModel.OPTION_PREMIUM),
    )  # fmt: skip
    worth = D("0.0004") * sign
    run = _held(
        right, "10000000", {date(2025, 1, 16): "0.001", date(2025, 3, 3): "0.001"},
        others=[SWAP], pays=SWAP,
        quoted={SWAP.asset_id: {date(2025, 1, 16): str(worth), date(2025, 6, 2): str(worth),
                                date(2025, 10, 20): "0"}},
        expiries=[ScheduledExpiry(OptionExpiry(right.asset_id, worth), ends)],
    )  # fmt: skip
    size = D(10_000_000)
    (fill,) = run.pipeline.fills
    paid = [
        cents(sign * size * ((D("0.041") - D(fixed)) * days / 360))
        for fixed, days in (("0.042", 91), ("0.041", 92))
    ]
    assert paid == [cents(sign * D("-2527.78")), D("0.00")]
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert cash == START_CASH - 10_000 - fill.commission + sum(paid)
    assert all(p.quantity == 0 for p in run.pipeline.portfolio.positions.values())


def test_a_broken_period_is_paid_at_what_it_reads() -> None:
    """Five months from 17 January, a short one first: to 17 March at a rate between two others."""

    stub = replace(SCHEDULE, stub=StubPlacement.SHORT_FIRST)
    leg = replace(
        _floats("USD-3M", "USNY"), schedule=stub,
        stub_rate=StubRate(between=(("USD-1M", Tenor.parse("1M")), ("USD-3M", Tenor.parse("3M")))),
    )  # fmt: skip
    fixed = FixedLeg(D(1), D("0.041"), DayCount.ACT_360, stub)
    swap = _record("BROKEN", SwapTerms("USD", START, Tenor.parse("5M"), fixed, leg),
                   date(2025, 6, 17))  # fmt: skip
    fixings = [
        *FIXINGS, PublishedFixing("USD-1M", DAYS[0], D("0.044"), ny(DAYS[0], 11)),
        PublishedFixing("USD-3M", date(2025, 3, 13), D("0.0415"), ny(date(2025, 3, 13), 11)),
    ]  # fmt: skip
    payments = rates_payments(swap, CALENDARS, PAID, start=FIRST, end=ny(date(2025, 6, 18), 1),
                              fixings=fixings)  # fmt: skip
    first, second = payments.distributions
    assert (first.at, second.at) == (ny(date(2025, 3, 17), 17), ny(date(2025, 6, 17), 17))
    # 59 days, between the 31 to 17 February and the 90 to 17 April.
    rate = D("0.044") + (D("0.043") - D("0.044")) * 28 / 59
    assert float(first.per_unit) == pytest.approx(float((D("0.041") - rate) * 59 / 360), rel=1e-12)
    assert float(second.per_unit) == pytest.approx(-0.0005 * 92 / 360, rel=1e-12)
    with pytest.raises(ScheduleValidationError, match="USD-1M's fixing on 2025-01-15"):
        rates_payments(swap, CALENDARS, PAID, start=FIRST, end=ny(date(2025, 6, 18), 1),
                       fixings=FIXINGS)  # fmt: skip


def test_what_a_registry_states_of_them_is_written_and_read_back() -> None:
    registry = registry_of(CROSS, SWAP)
    payload = deserialize(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    assert restore(from_primitives(payload)).instruments == registry.instruments
    plain = deserialize(serialize(capture(registry_of(SWAP))))
    assert plain["schema_version"] < 6
    with pytest.raises(InstrumentInputError, match="SwapTerms or TwoLegSwapTerms"):
        replace(SWAP, terms=None)
    with pytest.raises(InstrumentInputError, match="CapFloorTerms are a option's"):
        _record("X", CapFloorTerms("USD", START, Tenor.parse("1Y"), _floats("USD-3M", "USNY"),
                                   D("0.04"), RateOption.CAP), QUARTERS[3])  # fmt: skip
