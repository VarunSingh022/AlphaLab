"""
AlphaLab Examples
=================

Example 95 : Hold an Index Through a Default, and a Note Through Its Barrier

Difficulty : Advanced

Estimated Time : 20 minutes

Topics
------

• A credit index as one record: five names, one coupon, one position
  (ADR-0083, ledger LIM-014)
• What each name's default would cost, read before one happens and compared
  with what happened (``jump_to_default``)
• A note on the worse of two shares, its barrier watched on every price they
  trade at (``NoteBarrier``, ``PublishedRange``)
• Contracts marked every week at a value whose model and inputs are stated, and
  their cash booked from what was published, whatever the model said

What this shows
---------------

A book buys two contracts in January 2026 and holds them to the end of July.

**Protection on an index of five names**, 20% each, for five years at a 1%
coupon. Every week it is marked at its intrinsic value: each name on its own
hazard curve. One of them, Ember, sickens through the spring, and a credit event
is determined in May. Its auction settles three weeks later at a 30% recovery:
the index pays its share, less the premium owed on it, and goes on with four
names, its next coupon a fifth smaller.

**A six-month note on the worse of Alder and Birch.** It pays 7% and redeems
par, unless either share trades 30% below where it started on any day: then it
redeems the worse one's performance. The barrier is watched on each day's lowest
price, not its close. In the March sell-off Birch trades through it on one day
and closes above it, and the note loses a fifth of its principal; the same note
watched on closes redeems par. Every week it is marked by Monte Carlo on one
seed, so that what moves its mark is the week and not the draw.

The run knows none of the models. It holds two positions at their marks and
applies the payments the contracts' terms and the published events state, and
its cash is reconciled to them to the cent. Every price is synthetic, drawn from
a fixed seed as whole basis points, and the seed is one on which the two ways of
watching the barrier disagree.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.backtesting import (
    BacktestEngine,
    CreditEvent,
    MarketDataset,
    PaymentTime,
    PublishedPrice,
    PublishedRange,
    RatesPayments,
    RunSchedule,
    barrier_touched,
    credit_index_payments,
    structured_note_payments,
)
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.rates import (
    BarrierDirection,
    BarrierObservation,
    BasketMember,
    BasketPerformance,
    CreditCurve,
    CreditIndexTerms,
    DiscountCurve,
    FixedLeg,
    IndexConstituent,
    Interpolation,
    LegSchedule,
    NoteBarrier,
    NoteBasket,
    NoteCoupon,
    PayoffSegment,
    Pillar,
    StructuredNoteTerms,
    UnderlyingModel,
    hazard_curve,
    jump_to_default,
    value_credit_index,
    value_structured_note,
)
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

D = Decimal
NY = ZoneInfo("America/New_York")
STRATEGY = "HOLD"
CASH = D("20000000.00")
RATE, DIVIDENDS = 0.04, 0.01


class Weekdays:
    """A calendar for the example: Monday to Friday, no holidays."""

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"WEEKDAYS": Weekdays()}


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


START, END = date(2026, 1, 5), date(2026, 7, 31)
#: Payments are booked at noon; the week's marks are quoted at 16:00.
PAID = PaymentTime("America/New_York", time(12))
FRIDAYS = [
    day for k in range((END - START).days + 1) if (day := START + timedelta(k)).weekday() == 4
]
MARKS = [START, *FRIDAYS]

# --- the index --------------------------------------------------------------------------

NAMES = ("Aster", "Briar", "Cedar", "Dogwood", "Ember")
RECOVERY = 0.4
INDEX = InstrumentRecord(
    "HEDGEROW-5Y",
    AssetType.CREDIT_DEFAULT_SWAP,
    "XOTC",
    "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True),
    last_trade_at=ny(date(2031, 1, 6), 12),
    terms=CreditIndexTerms(
        currency="USD",
        start=START,
        length=Tenor.parse("5Y"),
        index="HEDGEROW",
        constituents=tuple(IndexConstituent(name, D("0.2")) for name in NAMES),
        premium=FixedLeg(
            notional=D(100),  # one unit is protection on 100, and is quoted as a percentage
            rate=D("0.01"),
            day_count=DayCount.ACT_360,
            schedule=LegSchedule(
                Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("WEEKDAYS",), False
            ),
        ),
    ),
)
EVENT = CreditEvent(
    reference="Ember",
    determined_on=date(2026, 5, 13),
    recovery=D("0.30"),
    settled_on=date(2026, 6, 3),
    at=ny(date(2026, 6, 2), 14),
)
UNITS = D(100_000)  # protection on ten million

# --- the note ---------------------------------------------------------------------------

ISSUE, FINAL, MATURITY = START, date(2026, 7, 6), date(2026, 7, 8)
SHARES = {"ALDR": (D("80.00"), 0.24), "BRCH": (D("45.00"), 0.34)}
CORRELATION = ((1.0, 0.45), (0.45, 1.0))
NOTE = InstrumentRecord(
    "WORST-OF-JUL26",
    AssetType.STRUCTURED_NOTE,
    "XOTC",
    "USD",
    economics=InstrumentEconomics(D(10), SettlementModel.CASH_EQUITY),  # quoted per hundred
    last_trade_at=ny(MATURITY, 12),
    terms=StructuredNoteTerms(
        currency="USD",
        issue=ISSUE,
        maturity=MATURITY,
        notional=D(1000),
        underlying=NoteBasket(
            tuple(BasketMember(asset, None) for asset in SHARES), BasketPerformance.WORST_OF
        ),
        initial=None,
        coupons=(NoteCoupon(FINAL, MATURITY, D("0.07"), None),),
        autocalls=(),
        final_observed=FINAL,
        payoff=(PayoffSegment(D(0), None, D(1), D(0)),),
        barrier=NoteBarrier(
            level=D("0.70"),
            direction=BarrierDirection.DOWN,
            observation=BarrierObservation.CONTINUOUS,
            first=ISSUE + timedelta(days=1),
            last=FINAL,
            calendars=("WEEKDAYS",),
            payoff=(PayoffSegment(D(0), D(1), D(0), D(1)), PayoffSegment(D(1), None, D(1), D(0))),
        ),
    ),
)
NOTES = D(1000)  # a million of notional

REGISTRY = register_instruments(InstrumentRegistry(), (INDEX, NOTE))
HELD = {INDEX.asset_id: UNITS, NOTE.asset_id: NOTES}
#: What a point of each contract's quoted price is worth a unit.
MULTIPLIER = {INDEX.asset_id: D(1), NOTE.asset_id: D(10)}


# --- the world: synthetic, from one seed, in whole basis points -------------------------


@dataclass(frozen=True)
class World:
    """What is published: each share's close and range by day, and each name's hazard rate."""

    closes: tuple[PublishedPrice, ...]
    ranges: tuple[PublishedRange, ...]

    def close(self, asset: str, day: date) -> Decimal:
        return next(p.value for p in self.closes if p.asset_id == asset and p.on == day)


def world(seed: int = 81) -> World:
    draw = random.Random(seed)
    days = [START + timedelta(k) for k in range((FINAL - START).days + 1)]
    closes, ranges = [], []
    for asset, (price, volatility) in SHARES.items():
        daily = round(volatility * 10_000 / math.sqrt(252))
        for day in days:
            if day.weekday() >= 5:
                continue
            opened = price
            if day > START:
                # A sell-off in March; Birch's is deeper, and it recovers.
                drift = -110 if date(2026, 3, 2) <= day <= date(2026, 3, 20) else 14
                drift = round(drift * volatility / 0.24)
                price *= 1 + D(drift + draw.randint(-2 * daily, 2 * daily)) / 10_000
                price = price.quantize(D("0.01"))
            wide = 1 + D(draw.randint(20, 2 * daily)) / 10_000
            low, high = min(opened, price) / wide, max(opened, price) * wide
            closes.append(PublishedPrice(asset, day, price, ny(day, 16)))
            ranges.append(
                PublishedRange(
                    asset, day, low.quantize(D("0.01")), high.quantize(D("0.01")), ny(day, 16)
                )
            )
    return World(tuple(closes), tuple(ranges))


def discount(day: date) -> DiscountCurve:
    pillars = [day + timedelta(days=365 * k) for k in (1, 6)]
    return DiscountCurve(
        "USD-FLAT",
        "USD",
        day,
        DayCount.ACT_365_FIXED,
        tuple(Pillar(p, math.exp(-RATE * (p - day).days / 365)) for p in pillars),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def curves(day: date) -> dict[str, CreditCurve]:
    """Each name on its own flat hazard: four steady, and Ember's doubling every five weeks."""

    weeks = (day - START).days / 7
    hazards = {name: 0.012 + 0.002 * k for k, name in enumerate(NAMES)}
    hazards["Ember"] = min(0.02 * 2 ** (weeks / 5), 1.5)
    return {
        name: hazard_curve(
            name, "USD", day, DayCount.ACT_365_FIXED, [(day + timedelta(days=2200), h)], RECOVERY
        )
        for name, h in hazards.items()
    }


# --- the marks --------------------------------------------------------------------------


@dataclass(frozen=True)
class IndexMark:
    """The index's value a unit, its par spread, and what each name's default would add."""

    price: Decimal
    spread: float
    jumps: dict[str, float]


@dataclass(frozen=True)
class NoteMark:
    """The note's value per hundred, and whether its barrier had been touched."""

    price: Decimal
    touched: bool


def index_mark(day: date) -> IndexMark:
    """The index on its members' curves.

    Between an event's determination and its auction the name is out of the
    index's premium and curves, and what the auction is expected to pay -- par
    less the recovery the curves assume -- is still in its value.
    """

    terms = INDEX.terms
    assert isinstance(terms, CreditIndexTerms)
    inputs: dict[str, Any] = {
        "discount": discount(day),
        "credit": curves(day),
        "calendars": CALENDARS,
        "defaulted": (EVENT.reference,) if day >= EVENT.determined_on else (),
    }
    valued = value_credit_index(terms, **inputs)
    waiting = EVENT.determined_on <= day < EVENT.settled_on
    pending = 100 * 0.2 * (1 - RECOVERY) if waiting else 0.0
    return IndexMark(
        D(repr(round(valued.value + pending, 4))),
        valued.par_rate or 0.0,
        jump_to_default(terms, **inputs),
    )


def note_mark(day: date, known: World) -> NoteMark:
    """The note under each share's stated volatility and the two's correlation."""

    terms = NOTE.terms
    assert isinstance(terms, StructuredNoteTerms)
    touched = barrier_touched(
        terms, CALENDARS, through=day, at=ny(day, 16), prices=known.closes, ranges=known.ranges
    )
    valued = value_structured_note(
        terms,
        underlyings=[
            UnderlyingModel(
                asset,
                known.close(asset, day),
                volatility,
                DIVIDENDS,
                {ISSUE: known.close(asset, ISSUE)},
            )
            for asset, (_, volatility) in SHARES.items()
        ],
        discount=discount(day),
        correlation=CORRELATION,
        touched=touched,
        step_days=7,
        paths=2000,
        seed=95,
    )
    return NoteMark(D(repr(round(valued.valuation.value / 10, 4))), touched)


# --- the run ----------------------------------------------------------------------------


class BuyAndHold(BaseStrategy):
    """Buys each contract at its first mark, and holds it."""

    def __init__(self) -> None:
        self._orders = dict(HELD)

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        quoted = event.quote
        size = self._orders.pop(quoted.asset_id, None)
        if size is None:
            return ()
        return (
            Intent(STRATEGY, quoted.asset_id, size, timestamp=quoted.timestamp, terms=OrderTerms()),
        )


def payments(known: World, note: InstrumentRecord = NOTE) -> tuple[RatesPayments, RatesPayments]:
    """What each contract pays, from its terms and what was published."""

    window: dict[str, float] = {"start": ny(START, 9), "end": ny(END, 17)}
    return (
        credit_index_payments(INDEX, CALENDARS, PAID, events=[EVENT], **window),
        structured_note_payments(
            note, CALENDARS, PAID, prices=known.closes, ranges=known.ranges, **window
        ),
    )


@dataclass(frozen=True)
class Book:
    """The run, what it was marked at and what it was paid."""

    result: Any
    index: dict[date, IndexMark]
    note: dict[date, NoteMark]
    booked: tuple[RatesPayments, RatesPayments]


def run(known: World) -> Book:
    index = {day: index_mark(day) for day in MARKS}
    note = {day: note_mark(day, known) for day in MARKS if day <= FINAL}
    quotes = [
        Quote(record.asset_id, ny(day, 16), mark.price, mark.price, D(10**9), D(10**9), "XOTC",
              "USD")
        for record, marks in ((INDEX, index), (NOTE, note))
        for day, mark in marks.items()
    ]  # fmt: skip
    booked = payments(known)
    config = run_config(
        account="ACC-95", currency="USD", cash=CASH, strategies={STRATEGY: CASH},
        cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=UNITS, zone="America/New_York"),
        shorting=False, whole_units=True, commission=PerShareCommission(D(0)),
        instruments=REGISTRY, fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(),
        seed=95, start=ny(START, 9),
    )  # fmt: skip
    state = start_strategy(create_runtime(), STRATEGY, BuyAndHold(), config={},
                           subscriptions={"quotes"}, at=ny(START, 9))  # fmt: skip
    result = BacktestEngine.run(
        config,
        MarketDataset.of("contracts-95", sorted(quotes, key=lambda q: q.timestamp)),
        state,
        context_factory(FixedClock(ny(START, 9)), DiscardingLogger()),
        schedule=RunSchedule.of(
            distributions=[d for item in booked for d in item.distributions],
            settlements=[s for item in booked for s in item.settlements],
        ),
    )
    return Book(result, index, note, booked)


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


def ledger(booked: Iterable[RatesPayments]) -> list[tuple[date, str, Decimal]]:
    """Every payment on what is held: its day, what it is, and the amount."""

    rows = []
    for item in booked:
        for paid in item.distributions:
            rows.append((paid.at, paid.reference, paid.per_unit * HELD[paid.asset_id]))
        for closing in item.settlements:
            settled = closing.settlement
            amount = settled.price * HELD[settled.asset_id] * MULTIPLIER[settled.asset_id]
            rows.append((closing.at, settled.reference, amount))
    return [
        (datetime.fromtimestamp(at, tz=NY).date(), what, cents(amount))
        for at, what, amount in sorted(rows)
    ]


def cash_by_hand(book: Book) -> Decimal:
    """The starting cash, less each purchase, and every payment."""

    bought = sum(
        cents(f.price * f.quantity * MULTIPLIER[f.asset_id]) + f.commission
        for f in book.result.fills
    )
    return CASH - bought + sum(amount for *_, amount in ledger(book.booked))


def main() -> None:
    print("=" * 78)
    print("AlphaLab Example 95 : Hold an Index Through a Default, a Note Through Its Barrier")
    print("=" * 78)
    known = world()
    book = run(known)
    lots = float(UNITS)

    print("\n  Protection on ten million of HEDGEROW, each name on its own curve")
    print(f"  {'week':12}{'par spread':>12}{'value':>14}   Ember's default would add")
    before = max(day for day in MARKS if day < EVENT.determined_on)
    after = min(day for day in MARKS if day > before)
    settled = min(day for day in MARKS if day >= EVENT.settled_on)
    for day in sorted({*MARKS[::4], before, after, settled}):
        mark = book.index[day]
        jump = mark.jumps.get("Ember")
        adds = "out of the index" if jump is None else f"{jump * lots:,.0f}"
        print(f"  {day}{mark.spread * 1e4:>10.0f}bp{mark.price * UNITS:>14,.0f}   {adds:>25}")
    moved = (book.index[after].price - book.index[before].price) * UNITS
    print(f"\n  Its default moved the week's mark by {moved:,.0f}, where the week before said")
    print(f"  {book.index[before].jumps['Ember'] * lots:,.0f}. Its auction then recovered 30% where"
          " the curves assumed 40%:")  # fmt: skip
    print(f"  {100 * 0.2 * (RECOVERY - float(EVENT.recovery)) * lots:,.0f} more.")

    print("\n  A million of notes on the worse of Alder and Birch, on 2,000 paths")
    print(f"  {'week':12}{'ALDR':>8}{'BRCH':>8}{'note':>10}   barrier")
    for day, valued in list(book.note.items())[::3]:
        levels = [known.close(asset, day) / initial for asset, (initial, _) in SHARES.items()]
        print(f"  {day}{levels[0]:>8.1%}{levels[1]:>8.1%}{valued.price:>10.2f}   "
              f"{'touched' if valued.touched else 'intact'}")  # fmt: skip

    terms = NOTE.terms
    assert isinstance(terms, StructuredNoteTerms) and terms.barrier is not None
    day, asset, low = min(
        (r.on, r.asset_id, r.low / SHARES[r.asset_id][0])
        for r in known.ranges
        if r.on > ISSUE and r.low / SHARES[r.asset_id][0] <= terms.barrier.level
    )
    closed = known.close(asset, day) / SHARES[asset][0]
    on_closes = replace(terms.barrier, observation=BarrierObservation.DAILY_CLOSE)
    other = replace(NOTE, terms=replace(terms, barrier=on_closes))
    paid, unpaid = (
        item[1].settlements[0].settlement.price for item in (book.booked, payments(known, other))
    )
    print(f"\n  {asset} traded at {low:.1%} on {day} and closed at {closed:.1%}: the note redeems")
    print(f"  {paid:.2f}% of its principal. Watched on closes, it would redeem {unpaid:.0f}%.")

    print("\n  What the run booked, from the terms and what was published")
    for paid_on, what, amount in ledger(book.booked):
        print(f"  {paid_on}  {amount:>14,}   {what}")
    cash = book.result.state.portfolio.cash.balance("USD")
    assert cash == cash_by_hand(book)
    print(f"\n  Cash of {cash:,}, equal to the cent to the purchases and the payments.")
    print("  Every price is synthetic: nothing here says protection or notes pay.")


if __name__ == "__main__":
    main()
