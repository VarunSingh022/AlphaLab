"""
AlphaLab Examples
=================

Example 100 : Read Rates as Their Documents Write Them

Difficulty : Advanced

Estimated Time : 15 minutes

Topics
------

• A curve solved from par swaps on their own terms: an overnight index paid two
  business days late, one averaged as federal funds are, and a term index read
  over its own deposit's dates (``ParSwapQuote``, ``IndexConventions``;
  ADR-0090, ledger LIM-015 and LIM-016)
• An overnight note booked by its document: compounded on the index's own days,
  rounded, paid late, and its last coupon cut off and paid with its principal
• An inflation-linked bond's deflation floor, valued by a model you state
  (``LognormalIndexRatio``; ADR-0091), and its index ratio rounded as the US
  Treasury rounds it

What this shows
---------------

**A quote is an instrument.** Three sets of par swaps carry the same four rates and
differ in their terms. Each is solved into a curve twice: as a plain quote, a rate
and two schedules, and on its own terms. A swap booked on the terms it was quoted on
should be worth nothing. On the plain quotes' curve it is worth something, which is
what the plain reading leaves out.

**A coupon is what its document says.** Ten million of a one-year note is bought at
par and held to maturity. Its four coupons are booked from the overnight rates as
they were published, one business day after each. Every coupon is worked out again
here, one calendar day at a time, from the words of the note, and the run's cash
agrees to the cent. Leaving out one convention at a time shows what each is worth,
or that the note cannot be booked without it.

**A floor needs a model, and says which.** The same linker is valued new and
seasoned at three volatilities. With no volatility stated the floor is left out, and
nothing is assumed in its place.

Every rate is synthetic, drawn from a fixed seed.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.backtesting import (
    BacktestEngine,
    MarketDataset,
    PaymentTime,
    PublishedFixing,
    RatesPayments,
    RunSchedule,
    ScheduleValidationError,
    rates_payments,
)
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    DecimalRounding,
    Tenor,
    Ties,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.rates import (
    AveragedInArrears,
    CompoundedInArrears,
    DiscountCurve,
    Extrapolation,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    Indexation,
    IndexConventions,
    Interpolation,
    LegSchedule,
    LinkerTerms,
    LognormalIndexRatio,
    ParSwapQuote,
    Pillar,
    SwapQuote,
    SwapTerms,
    bootstrap_curve,
    index_ratio,
    value_linker,
    value_swap,
)
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

D = Decimal
NY = ZoneInfo("America/New_York")
MODIFIED, FOLLOWING = BusinessDayConvention.MODIFIED_FOLLOWING, BusinessDayConvention.FOLLOWING


@dataclass(frozen=True)
class Weekdays:
    """A calendar for the example: Monday to Friday, less the holidays given."""

    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


#: The bond market shuts on Good Friday; the banks, which make payments, do not.
BANKS = Weekdays(frozenset({date(2026, 1, 1), date(2026, 1, 19), date(2026, 5, 25),
                            date(2026, 7, 3), date(2026, 11, 26), date(2026, 12, 25),
                            date(2027, 1, 1)}))  # fmt: skip
BONDS = Weekdays(BANKS.holidays | {date(2026, 4, 3)})
LONDON = Weekdays(frozenset({date(2026, 1, 1), date(2026, 4, 3), date(2026, 4, 6),
                             date(2026, 5, 4), date(2026, 5, 25), date(2026, 8, 31),
                             date(2026, 12, 25), date(2027, 1, 1)}))  # fmt: skip
CALENDARS = {"BANKS": BANKS, "BONDS": BONDS, "LONDON": LONDON}


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


# --- one: a curve from swaps as they are quoted ---------------------------------------------

ANCHOR, SPOT = date(2026, 1, 2), date(2026, 1, 6)
PAR = {"1Y": "0.0421", "2Y": "0.0402", "3Y": "0.0391", "5Y": "0.0385"}
YEARLY, QUARTERLY = Tenor.parse("1Y"), Tenor.parse("3M")


def swap(length: str, rate: str, floating: dict[str, Any], **paid: Any) -> SwapTerms:
    """A swap of a yearly fixed leg against a quarterly floating one."""

    schedule = LegSchedule(YEARLY, MODIFIED, ("BANKS",), False, **paid)
    return SwapTerms(
        "USD",
        SPOT,
        Tenor.parse(length),
        FixedLeg(D(1), D(rate), DayCount.ACT_360, schedule),
        FloatingLeg(
            D(1),
            "RATE",
            D(0),
            DayCount.ACT_360,
            replace(schedule, step=QUARTERLY),
            floating.pop("reset_lag", 0),
            "EXAMPLE",
            **floating,
        ),
    )


def quoted_on(kind: str) -> list[SwapTerms]:
    """The four par swaps, on one kind's terms."""

    found = []
    for length, rate in PAR.items():
        if kind == "overnight, paid two days late":
            terms = {"compounding": CompoundedInArrears(calendars=("BONDS",))}
            found.append(swap(length, rate, terms, payment_lag=2))
        elif kind == "overnight, averaged":
            averaged = {"compounding": AveragedInArrears(calendars=("BONDS",))}
            found.append(swap(length, rate, averaged))
        else:
            own = IndexConventions(QUARTERLY, 2, DayCount.ACT_360, MODIFIED, ("LONDON",), False)
            term: dict[str, Any] = {"index_conventions": own, "reset_lag": 2}
            found.append(swap(length, rate, term))
    return found


def curves(terms: list[SwapTerms]) -> tuple[DiscountCurve, DiscountCurve]:
    """The curve of the plain quotes, and the curve of the swaps themselves.

    A swap paid late reads a day or two past the plain quotes' last pillar, so each
    curve states that its last forward continues.
    """

    plain = [
        SwapQuote(SPOT, t.length, float(t.fixed.rate), YEARLY, DayCount.ACT_360, QUARTERLY,
                  MODIFIED, (BANKS,), False)
        for t in terms
    ]  # fmt: skip
    own = [ParSwapQuote(t, CALENDARS, {}) for t in terms]
    solved = [
        bootstrap_curve("USD", "USD", ANCHOR, DayCount.ACT_365_FIXED,
                        Interpolation.LOG_LINEAR_DISCOUNT, quotes, tolerance=1e-14,
                        max_iterations=100, extrapolation=Extrapolation.FLAT_FORWARD).curve
        for quotes in (plain, own)
    ]  # fmt: skip
    return solved[0], solved[1]


def at_inception(terms: SwapTerms, curve: DiscountCurve) -> float:
    """What ten million of the swap is worth on the day it is struck."""

    valued = value_swap(terms, discount=curve, projection=curve, calendars=CALENDARS, fixings={})
    return 10_000_000 * valued.value


# --- two: a note booked by its document -----------------------------------------------------

UNITS = D("10000000")
START, MATURITY = date(2026, 1, 5), date(2027, 1, 5)
PAID = PaymentTime("America/New_York", time(12))
#: "To the nearest one hundred-thousandth of a percentage point, with 0.000005 being
#: rounded upwards."
ROUNDED = DecimalRounding(7, Ties.UP)
NOTE_LEG = FloatingLeg(
    D(1),
    "OVERNIGHT",
    D("0.0035"),
    DayCount.ACT_360,
    LegSchedule(QUARTERLY, MODIFIED, ("BANKS",), False, 2, last_payment_lag=0),
    0,
    "EXAMPLE",
    CompoundedInArrears(calendars=("BONDS",), rounding=ROUNDED, last_lockout=1),
)


def note(leg: FloatingLeg = NOTE_LEG) -> InstrumentRecord:
    """The note, quoted per hundred of face."""

    return InstrumentRecord(
        "OVERNIGHT-2027",
        AssetType.BOND,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(D("0.01"), SettlementModel.CASH_EQUITY),
        last_trade_at=ny(MATURITY, 12),
        terms=FloaterTerms("USD", START, YEARLY, leg, D(1)),
    )


def next_open(day: date) -> date:
    day += timedelta(days=1)
    while not BONDS.is_trading_day(day):
        day += timedelta(days=1)
    return day


def published() -> dict[date, Decimal]:
    """An overnight rate for each day the bond market is open, higher at a month's end."""

    drawn, level, found = random.Random(100), D("0.0430"), {}
    day = date(2025, 12, 31)
    while day < MATURITY:
        level += D(drawn.choice((-1, 0, 0, 0))) / 10_000 * D("0.5")
        month_end = next_open(day).month != day.month
        found[day] = level + (D("0.0009") if month_end else D(drawn.randrange(-2, 3)) / 10_000)
        day = next_open(day)
    return found


RATES = published()
#: Each rate is published at eight the next morning the market is open.
FIXINGS = [PublishedFixing("OVERNIGHT", day, rate, ny(next_open(day), 8))
           for day, rate in RATES.items()]  # fmt: skip


def coupons_by_hand() -> list[tuple[date, Decimal]]:
    """Each coupon a unit, from the note's own words, one calendar day at a time."""

    periods = [(date(2026, 1, 5), date(2026, 4, 6), date(2026, 4, 8)),
               (date(2026, 4, 6), date(2026, 7, 6), date(2026, 7, 8)),
               (date(2026, 7, 6), date(2026, 10, 5), date(2026, 10, 7)),
               (date(2026, 10, 5), date(2027, 1, 5), date(2027, 1, 5))]  # fmt: skip
    paid = []
    with localcontext() as ctx:
        ctx.prec = 34
        for first, last, pays in periods:
            # The last period reads the rate of the second business day before maturity to its end.
            cut = date(2026, 12, 31) if last == MATURITY else last
            growth, day = D(1), first
            while day < last:
                held = min(day, cut)
                while held not in RATES:
                    held -= timedelta(days=1)
                following = next_open(day)
                days = (min(following, last) - day).days
                growth *= 1 + RATES[held] * days / 360
                day = following
            length = (last - first).days
            rate = ((growth - 1) * 360 / length).quantize(D("1e-7"), rounding=ROUND_HALF_UP)
            paid.append((pays, (rate + D("0.0035")) * D(repr(length / 360))))
    return paid


class BuyAndHold(BaseStrategy):
    """Buys the note at its first quote, and holds it."""

    def __init__(self, asset: str) -> None:
        self._asset, self._held = asset, False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self._held:
            return ()
        self._held = True
        at = event.quote.timestamp
        return (Intent("HOLD", self._asset, UNITS, timestamp=at, terms=OrderTerms()),)


def booked(record: InstrumentRecord) -> RatesPayments:
    """What the note pays, from its terms and the rates as they were published."""

    return rates_payments(record, CALENDARS, PAID, start=ny(START, 9),
                          end=ny(date(2027, 1, 8), 17), fixings=FIXINGS)  # fmt: skip


def run(record: InstrumentRecord, payments: RatesPayments) -> Any:
    """Ten million bought at par and held to maturity."""

    cash = D("20000000.00")
    quotes = [
        Quote(record.asset_id, ny(day, 16), D(100), D(100), D(10**9), D(10**9), "XOTC", "USD")
        for day in (START, date(2026, 7, 1), date(2026, 12, 31), date(2027, 1, 8))
    ]
    config = run_config(
        account="ACC-100", currency="USD", cash=cash, strategies={"HOLD": cash},
        cash_buffer=D(0), limits=cash_account_limits(cash, units=UNITS, zone="America/New_York"),
        shorting=False, whole_units=True, commission=PerShareCommission(D(0)),
        instruments=register_instruments(InstrumentRegistry(), (record,)),
        fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(), seed=100,
        start=ny(START, 9),
    )  # fmt: skip
    state = start_strategy(create_runtime(), "HOLD", BuyAndHold(record.asset_id), config={},
                           subscriptions={"quotes"}, at=ny(START, 9))  # fmt: skip
    return BacktestEngine.run(
        config,
        MarketDataset.of("note-100", quotes),
        state,
        context_factory(FixedClock(ny(START, 9)), DiscardingLogger()),
        schedule=RunSchedule.of(
            distributions=payments.distributions, settlements=payments.settlements
        ),
    )


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


def left_out() -> dict[str, FloatingLeg]:
    """The note with one of its conventions left out at a time."""

    terms, schedule = NOTE_LEG.compounding, NOTE_LEG.schedule
    assert isinstance(terms, CompoundedInArrears)
    averaged = AveragedInArrears(calendars=("BONDS",), rounding=ROUNDED, last_lockout=1)
    return {
        "not rounded": replace(NOTE_LEG, compounding=replace(terms, rounding=None)),
        "averaged, not compounded": replace(NOTE_LEG, compounding=averaged),
        "not cut off, its last paid late": replace(
            NOTE_LEG,
            compounding=replace(terms, last_lockout=None),
            schedule=replace(schedule, last_payment_lag=None),
        ),
        "on the banks' days": replace(NOTE_LEG, compounding=replace(terms, calendars=())),
    }


# --- three: a floor on inflation -------------------------------------------------------------

ISSUED = date(2026, 1, 15)
PRINTS = {("CPI", date(2025, 10, 1)): D("324.800"), ("CPI", date(2025, 11, 1)): D("324.122")}


def linker(base: str) -> LinkerTerms:
    """Five years to run, 1.25% real, an index three months lagged, floored at par."""

    schedule = LegSchedule(
        Tenor.parse("6M"),
        BusinessDayConvention.UNADJUSTED,
        ("BANKS",),
        False,
        payment_convention=FOLLOWING,
    )
    return LinkerTerms(
        "USD",
        ISSUED,
        Tenor.parse("5Y"),
        FixedLeg(D(100), D("0.0125"), DayCount.ACT_ACT_ICMA, schedule),
        "CPI",
        3,
        Indexation.DAILY_INTERPOLATED,
        D(base),
        True,
        DecimalRounding(5, Ties.UP),
    )


def flat(name: str, rate: float) -> DiscountCurve:
    days = [date(2026 + k, 1, 20) for k in range(1, 7)]
    pillars = tuple(Pillar(d, math.exp(-rate * (d - ISSUED).days / 365)) for d in days)
    return DiscountCurve(name, "USD", ISSUED, DayCount.ACT_365_FIXED, pillars,
                         Interpolation.LOG_LINEAR_DISCOUNT)  # fmt: skip


def floors(terms: LinkerTerms) -> list[float | None]:
    """The floor's worth per hundred at no volatility stated, and at three."""

    inputs: dict[str, Any] = {
        "real": flat("REAL", 0.017),
        "nominal": flat("NOMINAL", 0.0395),
        "calendars": CALENDARS,
        "prints": PRINTS,
    }
    last_print = date(2030, 12, 11)
    models = [None, *(LognormalIndexRatio(v, last_print, DayCount.ACT_365_FIXED)
                      for v in (0.01, 0.02, 0.04))]  # fmt: skip
    return [dict(value_linker(terms, floor=model, **inputs).legs).get("floor") for model in models]


def main() -> None:
    print("=" * 78)
    print("AlphaLab Example 100 : Read Rates as Their Documents Write Them")
    print("=" * 78)

    print("\n  Ten million of each par swap, on the day it is struck, is worth")
    print(f"  {'':32}{'read as':>9}" + "".join(f"{length:>10}" for length in PAR))
    for kind in ("overnight, paid two days late", "overnight, averaged", "term, on its own dates"):
        terms = quoted_on(kind)
        plain, own = curves(terms)
        for name, curve in (("a rate", plain), ("itself", own)):
            worth = [at_inception(t, curve) for t in terms]
            cells = "".join(f"{0.0 if abs(w) < 1e-4 else w:>10,.2f}" for w in worth)
            print(f"  {kind if name == 'a rate' else '':32}{name:>9}{cells}")
            if name == "itself":
                assert max(map(abs, worth)) < 1e-4

    record = note()
    payments, by_hand = booked(record), coupons_by_hand()
    result = run(record, payments)
    print("\n  Ten million of the note, bought at par on 5 January 2026")
    print(f"  {'paid':12}{'coupon':>14}{'by hand':>14}")
    for paid, (pays, unit) in zip(payments.distributions, by_hand, strict=True):
        assert paid.at == ny(pays, 12) and paid.per_unit == unit
        print(f"  {pays}{cents(paid.per_unit * UNITS):>14,}{cents(unit * UNITS):>14,}")
    cash = result.state.portfolio.cash.balance("USD")
    assert cash == D("20000000.00") + sum(cents(unit * UNITS) for _, unit in by_hand)
    print(f"  Cash of {cash:,} at the end: par back, and the four coupons to the cent.")

    print("\n  Its coupons with one convention left out, against the document's")
    for what, leg in left_out().items():
        try:
            others = booked(note(leg)).distributions
        except ScheduleValidationError:
            # Good Friday: the banks are open, and the bond market publishes no rate.
            print(f"  {what:34}refused: no rate is published on 3 April")
            continue
        moved = [cents((p.per_unit - unit) * UNITS)
                 for p, (_, unit) in zip(others, by_hand, strict=True)]  # fmt: skip
        print(f"  {what:34}" + "".join(f"{m:>10,}" for m in moved))

    new, old = linker("324.47194"), linker("259.10100")
    print("\n  A five-year linker's floor, per hundred of face")
    print(f"  {'ratio today':>14}{'no model':>12}{'1%':>9}{'2%':>9}{'4%':>9}")
    for bond in (new, old):
        ratio = index_ratio(bond, ISSUED, PRINTS)
        found = floors(bond)
        assert found[0] is None
        cells = "".join(f"{worth:>9.4f}" for worth in found[1:] if worth is not None)
        print(f"  {ratio:>14}{'left out':>12}{cells}")
    exact = replace(old, index_rounding=None)
    drift = (index_ratio(old, ISSUED, PRINTS) - index_ratio(exact, ISSUED, PRINTS)) * UNITS
    print(f"\n  The seasoned bond's ratio, rounded to five places, moves ten million by "
          f"{cents(drift):,}.")  # fmt: skip
    print("  Every rate is synthetic: nothing here says a swap, a note or a linker pays.")


if __name__ == "__main__":
    main()
