"""S45-15: sell a cap, buy the floor and the swap, and keep what the dealer got wrong."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.rates_payments import PaymentTime, PublishedFixing, rates_payments
from alphalab.backtesting.schedule import ScheduledExpiry
from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    Tenor,
    add_business_days,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.rates import (
    CapFloorTerms,
    DiscountCurve,
    FixedLeg,
    FloatingLeg,
    Interpolation,
    LegSchedule,
    NormalRate,
    Pillar,
    RateOption,
    SwapTerms,
    leg_periods,
    value_cap_floor,
    value_swap,
    value_swaption,
)
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    hours,
    instance,
    play,
    play_everywhere,
    quote,
)

E = Experiment(
    15,
    "Sell a cap, buy the floor and the swap, and keep what the dealer got wrong",
    hypothesis="A cap less the floor at the same rate is a swap, whatever rates do. Dealers quote "
    "the three from three desks, and now and then they do not add up.",
    rationale="Nothing has to be believed about rates or about how much they move. What is left "
    "over on the first day is kept to the last, if the three are the same to the day and the "
    "hundredth.",
    markets=("United States",),
    instruments="Five caps of a year on a three-month rate, each at the rate a swap of that year "
    "was struck at, the floors at the same, and the swap each pair makes; then the two options on "
    "a swap, and the swap.",
    data="Simulated: a curve of a level and a slope that wander a day at a time; each dealer's "
    "price is the value by Bachelier's model at 95 hundredths of a percent a year, and an error "
    "of his own of about a hundredth of a percent that lasts some weeks.",
    conventions=(),
    construction="Fifty million dollars of each of the three, the first week they are apart by "
    "two hundredths of a percent, held to the last payment.",
    execution="The three traded as one or not at all.",
    risk_and_accounting="Five payments in a year and a quarter from each of the three, on days "
    "and day counts that have to agree. What a swap is worth is not what was paid for it.",
    limitations="The dealers' errors are drawn. A dealer also asks who is on the other side, and "
    "for collateral, which nobody here gave.",
)

NY = partial(at, "America/New_York")
USNY = hours("USNY", "America/New_York", ("08:00", "17:00"))
CALENDARS = {"USNY": USNY}
PAID = PaymentTime("America/New_York", time(17))
FIRST, LAST = date(2024, 12, 2), date(2026, 7, 31)
SIZE, MONEY = D(50_000_000), D(5_000_000)
MODEL = NormalRate(0.0095)


# -- the market -----------------------------------------------------------------


@functools.cache
def states(seed: int = 1515) -> dict[date, tuple[float, float]]:
    """A level and a slope for each weekday, each a walk of its own."""

    draw, level, slope, made, day = Draw(seed), 0.0410, 0.0010, {}, FIRST
    while day <= LAST:
        if USNY.is_trading_day(day):
            made[day] = (level, slope)
            level += draw.normal(0.00055)
            slope += draw.normal(0.00015)
        day += timedelta(days=1)
    return made


@functools.cache
def curve(day: date, seed: int = 1515) -> DiscountCurve:
    level, slope = states(seed)[day]
    pillars = []
    for quarter in range(1, 11):
        ends = add_business_days(day + timedelta(days=91 * quarter), 0, (USNY,))
        years = (ends - day).days / 365
        rate = level + slope * years / (years + 3)
        pillars.append(Pillar(ends, math.exp(-rate * years)))
    return DiscountCurve("USD", "USD", day, DayCount.ACT_365_FIXED, tuple(pillars),
                         Interpolation.LOG_LINEAR_DISCOUNT)  # fmt: skip


def three_months(day: date, seed: int = 1515) -> Decimal:
    """The three-month rate set on a day, for two business days on, to a hundredth of a basis
    point."""

    begins = add_business_days(day, 2, (USNY,))
    ends = begins + timedelta(days=91)
    at_ = curve(day, seed)
    rate = (at_.discount(begins) / at_.discount(ends) - 1) * 360 / 91
    return D(repr(round(rate, 6)))


# -- what is traded ---------------------------------------------------------------

QUARTERLY = LegSchedule(Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USNY",),
                        False)  # fmt: skip
TWICE = LegSchedule(Tenor.parse("6M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USNY",), False)
FLOATS = FloatingLeg(D(1), "USD-3M", D(0), DayCount.ACT_360, QUARTERLY, 2, "simulated")
YEAR = Tenor.parse("1Y")
VALUED = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True)
PREMIUM = InstrumentEconomics(D(1), SettlementModel.OPTION_PREMIUM)
#: What a dealer asks to be kept for a dollar of any of them, sold or bought.
KEPT = MarginTerms(MarginBasis.PER_CONTRACT, D("0.002"), D("0.001"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip


@dataclass(frozen=True)
class Series:
    """A cap, a floor and two swaps of one year at one rate.

    ``swap`` pays its fixed rate on the cap's own days, by the days there are; ``usual`` as most
    swaps do, twice a year and by months of thirty days. Each is worth, to whoever holds it, what
    the fixed rate is above the other.
    """

    starts: date
    cap: InstrumentRecord
    floor: InstrumentRecord
    swap: InstrumentRecord
    usual: InstrumentRecord

    @property
    def weeks(self) -> tuple[date, ...]:
        """The five Mondays before it starts, on which it is quoted."""

        monday = self.starts - timedelta(days=self.starts.weekday())
        return tuple(monday - timedelta(weeks=n) for n in range(5, 0, -1))


def _ends(starts: date) -> date:
    return leg_periods(FLOATS, starts, YEAR, CALENDARS)[-1].pays


def _rate(starts: date) -> Decimal:
    """What a swap of the year was struck at five weeks before, to a twentieth of a percent."""

    seen = curve(starts - timedelta(days=starts.weekday() + 35))
    terms = SwapTerms("USD", starts, YEAR, FixedLeg(D(1), D(0), DayCount.ACT_360, QUARTERLY),
                      FLOATS)  # fmt: skip
    par = value_swap(terms, discount=seen, projection=seen, calendars=CALENDARS,
                     fixings={}).par_rate  # fmt: skip
    assert par is not None
    return D(round(par * 2000)) / 2000


@functools.cache
def series() -> tuple[Series, ...]:
    made = []
    for month in (1, 2, 3, 4, 5):
        starts = date(2025, month, 15)
        while not USNY.is_trading_day(starts):
            starts += timedelta(days=1)
        name, ends, strike = f"{starts:%y%m}", NY(_ends(starts), "17:00"), _rate(starts)
        cap, floor = (
            InstrumentRecord(
                f"{kind.name}-{name}", AssetType.OPTION, "XOTC", "USD", economics=PREMIUM,
                last_trade_at=ends, margin=KEPT,
                terms=CapFloorTerms("USD", starts, YEAR, FLOATS, strike, kind),
            )
            for kind in (RateOption.CAP, RateOption.FLOOR)
        )  # fmt: skip
        swap, usual = (
            InstrumentRecord(
                f"{label}-{name}", AssetType.SWAP, "XOTC", "USD", economics=VALUED,
                last_trade_at=ends, margin=KEPT,
                terms=SwapTerms("USD", starts, YEAR, FixedLeg(D(1), strike, count, dates), FLOATS),
            )
            for label, count, dates in (("SWAP", DayCount.ACT_360, QUARTERLY),
                                        ("USUAL", DayCount.THIRTY_360_US, TWICE))
        )  # fmt: skip
        made.append(Series(starts, cap, floor, swap, usual))
    return tuple(made)


@functools.cache
def fixings(seed: int = 1515) -> tuple[PublishedFixing, ...]:
    """Every rate the five read, set at eleven two business days before each quarter."""

    days = {
        period.fixing
        for each in series()
        for period in leg_periods(FLOATS, each.starts, YEAR, CALENDARS)
        if period.fixing is not None
    }
    return tuple(PublishedFixing("USD-3M", day, three_months(day, seed), NY(day, "11:00"))
                 for day in sorted(days))  # fmt: skip


def worth(record: InstrumentRecord, day: date, seed: int = 1515) -> float:
    """By the model, on the curve there is, with the rates set before that day."""

    at_, terms = curve(day, seed), record.terms
    known = {(f.index, f.fixed_on): f.value for f in fixings(seed) if f.fixed_on < day}
    if isinstance(terms, CapFloorTerms):
        return value_cap_floor(terms, discount=at_, projection=at_, model=MODEL,
                               calendars=CALENDARS, fixings=known).value  # fmt: skip
    assert isinstance(terms, SwapTerms)
    return value_swap(terms, discount=at_, projection=at_, calendars=CALENDARS,
                      fixings=known).value  # fmt: skip


@functools.cache
def quoted(seed: int = 1515, wrong: float = 0.0001) -> dict[tuple[str, date], Decimal]:
    """Each dealer's price on each Monday: the value, and an error that fades by a third a week."""

    draw, made = Draw(seed + 1), {}
    for each in series():
        errors = dict.fromkeys((each.cap.symbol, each.floor.symbol, each.swap.symbol), 0.0)
        for day in each.weeks:
            for record in (each.cap, each.floor, each.swap, each.usual):
                if record.symbol in errors:
                    errors[record.symbol] = errors[record.symbol] * 2 / 3 + draw.normal(wrong)
                # The two swaps are one desk's, and it is wrong about both by the same.
                off = errors[each.swap.symbol if record is each.usual else record.symbol]
                price = round(worth(record, day, seed) + off, 7)
                # Nobody is paid to take an option.
                least = 0.00001 if record.economics is PREMIUM else -math.inf
                made[record.symbol, day] = D(repr(max(price, least)))
    return made


class AddsUp(KeepsState):
    """Holds each cap to its floor and its swap, and trades the three when they do not add up.

    Once all three have been quoted it trades at those quotes; ``late``, a week after, at the ones
    there are then.
    """

    KEEPS = ("done",)

    def __init__(self, *, usual: bool = False, apart: float = 0.0002, late: bool = False) -> None:
        self.usual, self.apart, self.late = usual, apart, late
        #: Of each series traded: which way, and what was left over for a dollar.
        self.done: dict[str, tuple[int, Decimal]] = {}

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        """The last of a series' four quotes is the usual swap's."""

        asked = event.quote.asset_id
        each = next((s for s in series() if s.usual.asset_id == asked), None)
        return () if self.late or each is None else self._held_to(context, each, event.timestamp)

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        day = USNY.local_datetime(event.timestamp).date()
        return [
            intent
            for each in series() if self.late and day in each.weeks[:-1]
            for intent in self._held_to(context, each, event.timestamp)
        ]  # fmt: skip

    def _held_to(self, context: Any, each: Series, now: float) -> Iterable[Intent]:
        three = (each.cap, each.floor, each.usual if self.usual else each.swap)
        cap, floor, paid = (context.market.price(r.asset_id) for r in three)
        left = cap - floor + paid
        if abs(left) < self.apart or each.cap.symbol in self.done:
            return ()
        side = -1 if left > 0 else 1  # sells what is dear: the cap, or the floor beside the swap
        self.done[each.cap.symbol] = (side, abs(left))
        legs = tuple(Leg(r.asset_id, side * sign * SIZE)
                     for r, sign in zip(three, (1, -1, 1), strict=True))  # fmt: skip
        return (Intent(IDEA, each.cap.symbol, D(1), timestamp=now, kind=IntentKind.PACKAGE,
                       legs=legs),)  # fmt: skip


TOPICS = ("quotes", "slices")


def book_of(seed: int = 1515, *, wrong: float = 0.0001) -> Book:
    records = [r for each in series() for r in (each.cap, each.floor, each.swap, each.usual)]
    prices = quoted(seed, wrong)
    data = [quote(r, NY(day, "10:00"), prices[r.symbol, day], prices[r.symbol, day], 10**10)
            for each in series() for day in each.weeks
            for r in (each.cap, each.floor, each.swap, each.usual)]  # fmt: skip
    # And after the last payment of all, so that every payment is booked.
    data.append(quote(CLOCK, NY(LAST, "10:00"), D(1), D(1)))
    start, end = NY(FIRST, "00:00"), NY(LAST, "00:00")
    placed = [
        rates_payments(r, CALENDARS, PAID, start=start, end=end, fixings=fixings(seed))
        for r in records
    ]
    return Book(
        [*records, CLOCK], data, cash=MONEY, timing=FillTiming.SAME_EVENT,
        margin=PerPositionMargin(),
        schedule=RunSchedule.of(
            distributions=[d for each in placed for d in each.distributions],
            settlements=[s for each in placed for s in each.settlements],
        ),
    )  # fmt: skip


#: Something with a price on the last day.
CLOCK = InstrumentRecord("CLOCK", AssetType.EQUITY, "XOTC", "USD")


def told(run: RunState) -> dict[str, Any]:
    left = sum((each for _, each in instance(run, IDEA).done.values()), D(0)) * SIZE
    assert not run.pipeline.portfolio.positions
    return {
        "sets of three traded": len(instance(run, IDEA).done),
        "left over on the day, dollars": float(left),
        "kept at the last payment, dollars": float(cash(run) - MONEY),
    }


@E.iteration(
    why="A cap less a floor is a swap. Everyone quotes a swap; it ought to be quick to see when "
    "the three do not add up.",
    changed="Each Monday's cap, floor and swap of the same year at the same rate, traded as one "
    "when two hundredths of a percent are left over, and held for a year to the last payment.",
    remains="It found five sets in five, every one in its first week. Dealers are not that wrong.",
)
def test_1_the_swap_everyone_quotes() -> Results:
    run = play(book_of(), partial(AddsUp, usual=True), *TOPICS)
    made = told(run)
    assert made["kept at the last payment, dollars"] < made["left over on the day, dollars"] / 2
    return made


@E.iteration(
    why="Three quarters of what iteration 1 found was not there at the end. The swap everyone "
    "quotes pays its fixed rate twice a year by months of thirty days; the cap is paid by the "
    "days there are, and a year of those is a seventy-second part longer.",
    changed="The swap that pays on the cap's own days and by its own count of them.",
    remains="What is left over is kept only if every payment of a year is made as it should be.",
)
def test_2_the_same_days_and_the_same_count() -> Results:
    run = play(book_of(), AddsUp, *TOPICS)
    made = told(run)
    left, kept = (made[k] for k in ("left over on the day, dollars",
                                    "kept at the last payment, dollars"))  # fmt: skip
    assert abs(left - kept) < 1
    day = series()[0].weeks[0]
    three = [worth(r, day) for r in (series()[0].cap, series()[0].floor, series()[0].swap)]
    assert abs(three[0] - three[1] + three[2]) < 1e-12
    usual = worth(series()[0].usual, day) - three[2]
    return {**made, "the usual swap is worth less by, hundredths of a percent": -usual * 10_000}


@E.iteration(
    why="What is left is the sum of thirty-two payments that cancel in fours. One on the wrong "
    "day, or by the wrong count, and a year of holding was for nothing.",
    changed="Each payment of each instrument worked out by hand from the rates as they were set, "
    "and each quarter's sum held to nothing; the account's requirement, and its worst fall by the "
    "prices there were.",
    remains="Everything traded at once, at the price it was found at.",
)
def test_3_every_payment_of_a_year() -> Results:
    run = play(book_of(), AddsUp, *TOPICS)
    names = {r.asset_id: (each, r) for each in series() for r in (each.cap, each.floor, each.swap)}
    booked: dict[tuple[str, date], dict[str, Decimal]] = {}
    for entry in run.pipeline.portfolio.ledger.transactions:
        if entry.type.name == "INTEREST":
            each, record = names[entry.asset_id]
            day = USNY.local_datetime(entry.timestamp).date()
            booked.setdefault((each.cap.symbol, day), {})[record.symbol] = entry.quantity
    rate = {f.fixed_on: f.value for f in fixings()}
    largest, count = D(0), 0
    for (name, day), row in booked.items():
        each = next(s for s in series() if s.cap.symbol == name)
        period = next(p for p in leg_periods(FLOATS, each.starts, YEAR, CALENDARS)
                      if p.pays == day)  # fmt: skip
        assert period.fixing is not None and isinstance(each.cap.terms, CapFloorTerms)
        side = instance(run, IDEA).done[name][0]
        over = (
            (rate[period.fixing] - each.cap.terms.strike) * (period.end - period.start).days / 360
        )
        by_hand = {
            each.cap.symbol: side * max(over, D(0)) * SIZE,
            each.floor.symbol: -side * max(-over, D(0)) * SIZE,
            each.swap.symbol: -side * over * SIZE,
        }
        for symbol, amount in row.items():
            assert abs(amount - by_hand[symbol]) < D("0.01"), (symbol, day, amount)
            largest, count = max(largest, abs(amount)), count + 1
        assert abs(sum(row.values(), D(0))) < D("0.02")
    return {
        "payments": count,
        "largest of them, dollars": float(largest),
        "most any quarter's came to together, dollars": float(
            max(abs(sum(row.values(), D(0))) for row in booked.values())
        ),
        "kept at the last payment, dollars": told(run)["kept at the last payment, dollars"],
    }


# -- two rights to a swap, and the swap ------------------------------------------

BEGINS, DECIDES = date(2025, 6, 17), date(2025, 6, 13)


@functools.cache
def rights() -> tuple[InstrumentRecord, InstrumentRecord, InstrumentRecord]:
    """The right to pay the fixed rate for a year, the right to be paid it, and the swap itself.

    Each right is an option on the swap's own record, struck at nothing: a put gives the swap away,
    so its holder pays the fixed rate, and a call takes it.
    """

    ends, strike = NY(_ends(BEGINS), "17:00"), _rate(BEGINS)
    swap = InstrumentRecord(
        "SWAP-2506", AssetType.SWAP, "XOTC", "USD", economics=VALUED, last_trade_at=ends,
        margin=KEPT, terms=SwapTerms(
            "USD", BEGINS, YEAR, FixedLeg(D(1), strike, DayCount.ACT_360, QUARTERLY), FLOATS
        ),
    )  # fmt: skip
    pays, paid = (
        InstrumentRecord(
            f"RIGHT-TO-{name}-2506", AssetType.OPTION, "XOTC", "USD", economics=PREMIUM,
            margin=KEPT, last_trade_at=NY(DECIDES, "16:00"), terms=OptionTerms(
                option_type=kind, strike=D(0), exercise_style=ExerciseStyle.EUROPEAN,
                settlement=SettlementStyle.PHYSICAL,
                deliverable=Deliverable(swap.asset_id, D(1)), expires_at=NY(DECIDES, "16:00"),
                automatic_exercise=AutomaticExercise(D(0)), allows_negative_prices=True,
            ),
        )
        for name, kind in (("PAY", OptionType.PUT), ("BE-PAID", OptionType.CALL))
    )  # fmt: skip
    return pays, paid, swap


def rights_book(seed: int, moved: float) -> tuple[Book, dict[date, tuple[Decimal, ...]]]:
    """Five Mondays of the three, and the day the rights are used or not. ``moved`` shifts that
    day's curve, so that one right or the other is worth having."""

    pays, paid, swap = rights()
    terms, draw = swap.terms, Draw(seed)
    assert isinstance(terms, SwapTerms)
    monday = DECIDES - timedelta(days=DECIDES.weekday())
    errors, data, prices = [0.0, 0.0, 0.0], [], {}
    for day in (monday - timedelta(weeks=n) for n in range(5, 0, -1)):
        at_ = curve(day)
        each = [
            value_swaption(terms, expiry=DECIDES, receives_fixed=receives, discount=at_,
                           projection=at_, model=MODEL, calendars=CALENDARS, fixings={}).value
            for receives in (False, True)
        ]  # fmt: skip
        each.append(worth(swap, day))
        errors = [error * 2 / 3 + draw.normal(0.0001) for error in errors]
        row = tuple(D(repr(round(v + e, 7))) for v, e in zip(each, errors, strict=True))
        prices[day] = row
        data += [quote(r, NY(day, "10:00"), p, p, 10**10)
                 for r, p in zip(rights(), row, strict=True)]  # fmt: skip
    final = curve(DECIDES).shifted(moved)
    settled = D(repr(round(value_swap(terms, discount=final, projection=final, calendars=CALENDARS,
                                      fixings={}).value, 7)))  # fmt: skip
    data += [quote(swap, NY(DECIDES, "12:00"), settled, settled, 10**10),
             quote(CLOCK, NY(LAST, "10:00"), D(1), D(1))]  # fmt: skip
    book = Book(
        [*rights(), CLOCK], data, cash=MONEY, timing=FillTiming.SAME_EVENT,
        margin=PerPositionMargin(),
        schedule=RunSchedule.of(expiries=[
            ScheduledExpiry(OptionExpiry(r.asset_id, settled), NY(DECIDES, "16:00"))
            for r in (pays, paid)
        ]),
    )  # fmt: skip
    return book, prices


class AddsUpRights(KeepsState):
    """The same of the two rights and their swap, once."""

    KEEPS = ("left",)

    def __init__(self) -> None:
        self.left: Decimal | None = None

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        pays, paid, swap = rights()
        day = USNY.local_datetime(event.quote.timestamp).date()
        if event.quote.asset_id != swap.asset_id or self.left is not None or day >= DECIDES:
            return ()
        one, two, three = (context.market.price(r.asset_id) for r in (pays, paid, swap))
        left = one - two + three
        if abs(left) < D("0.0002"):
            return ()
        self.left, side = abs(left), -1 if left > 0 else 1
        legs = tuple(Leg(r.asset_id, side * sign * SIZE)
                     for r, sign in zip((pays, paid, swap), (1, -1, 1), strict=True))  # fmt: skip
        return (Intent(IDEA, "RIGHTS", D(1), timestamp=event.quote.timestamp,
                       kind=IntentKind.PACKAGE, legs=legs),)  # fmt: skip


@E.iteration(
    why="Two rights to one swap, to pay its rate and to be paid it, add up the same way, and end "
    "with a decision: one of them is used, by whoever holds it. And what if a price found on "
    "Monday is dealt at a week later?",
    changed="The right to pay, sold or bought against the right to be paid and the swap, through "
    "the day they are used, with rates up by a half percent on it and down; and the caps dealt at "
    "the next week's prices.",
    remains="One market, and errors of one size.",
)
def test_4_two_rights_and_a_week_too_late() -> Results:
    used = {}
    for name, moved in (("rates up", 0.005), ("rates down", -0.005)):
        seed = 1531
        book, _ = rights_book(seed, moved)
        run = play(book, AddsUpRights, "quotes")
        strategy, pays = instance(run, IDEA), rights()[0]
        assert strategy.left is not None and not run.pipeline.portfolio.positions
        side = 1 if bought(run, pays)[0][1] > 0 else -1
        # Whichever was worth having was used: by this account, or by whom it had sold it to.
        by_us = (moved > 0) == (side > 0)
        made = float(cash(run) - MONEY)
        assert abs(made - float(strategy.left * SIZE)) < 1
        used[name] = {"kept, dollars": made, "used by": "this account" if by_us else "the other"}
    late, prompt = (play(book_of(), partial(AddsUp, late=late), *TOPICS) for late in (True, False))
    return {
        "two rights and their swap": used,
        "left over on the day and kept, dealt at once, dollars": list(told(prompt).values())[1:],
        "the same, dealt a week later, dollars": list(told(late).values())[1:],
    }


@E.iteration(
    why="How wrong must dealers be, and is the sum still nothing when the run is stopped in the "
    "middle of a year of payments and read back?",
    changed="Errors of half the size and of twice, on three other histories of rates; every "
    "driver, stopped between two payments.",
    remains="Whether dealers are ever wrong by this much is theirs to show, and three desks that "
    "share one screen are not.",
)
def test_5_how_wrong_they_must_be() -> Results:
    swept = {}
    for wrong in (0.00005, 0.0001, 0.0002):
        rows = [told(play(book_of(seed, wrong=wrong), AddsUp, *TOPICS)) for seed in (1521, 1522)]
        swept[f"{wrong * 10_000:g}"] = {
            "sets traded in ten": sum(row["sets of three traded"] for row in rows),
            "kept a history, dollars": math.fsum(
                row["kept at the last payment, dollars"] for row in rows
            )
            / 2,
        }
        for row in rows:
            assert abs(row["left over on the day, dollars"]
                       - row["kept at the last payment, dollars"]) < 1  # fmt: skip
    play_everywhere(book_of(), AddsUp, *TOPICS)
    return {"by a dealer's usual error, hundredths of a percent": swept}
