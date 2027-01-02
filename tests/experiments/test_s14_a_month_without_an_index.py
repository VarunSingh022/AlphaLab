"""S45-14: own inflation where the market sells it for less than it has been."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping
from datetime import date, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import DailyInterest, RunSchedule
from alphalab.backtesting.rates_payments import PaymentTime, PublishedPrint, rates_payments
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    DecimalRounding,
    Tenor,
    Ties,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoTax,
    QuotedHalfSpread,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import (
    FixedLeg,
    Indexation,
    LegSchedule,
    LinkerTerms,
    RatesInputError,
    fixed_bond_flows,
    index_ratio,
    value_flows,
    value_linker,
)
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    NIGHT,
    Book,
    D,
    at,
    bought,
    cash,
    hours,
    instance,
    known,
    overnight_interest,
    play,
    play_everywhere,
    quote,
    recorded_prices_index,
    recorded_yields,
    treasury_curve,
)

E = Experiment(
    14,
    "Own inflation where the market sells it for less than it has been",
    hypothesis="The yield of a five-year note less that of an indexed one is what the market "
    "takes inflation to be. Where prices have risen by more than that over the last year, the "
    "indexed note is the better of the two.",
    rationale="Most holders of government bonds count in dollars and not in what they buy. Few "
    "are paid to hold the other kind, and those who sell it in a fright sell it cheaply.",
    markets=("United States",),
    instruments="A five-year inflation-indexed note and a five-year note, both issued on 12 "
    "January 2024.",
    data="Recorded: the Treasury's par yields, nominal and real, the last published in each week "
    "of 2024 and 2025; the consumer price index, each month on the day it was released; the "
    "figure the Treasury set for October 2025, which was never released; the Federal Reserve's "
    "range. The two notes' prices are worked out from them.",
    conventions=("M39", "M40"),
    construction="Three thousand dollars a basis point in the indexed note and the same against "
    "it in the other, while last year's inflation is above the market's by a quarter of a percent.",
    execution="Yields of one week are traded on at the next week's prices.",
    risk_and_accounting="The indexed note's principal grows with an index two and three months "
    "old. Its coupon is paid on that principal, and a month without an index has to be given one.",
    limitations="One pair of notes over two years. What an indexed note earns beyond the other is "
    "also pay for being harder to sell, which yields alone do not show.",
)

NY = partial(at, "America/New_York")
NEW_YORK = hours("USNY", "America/New_York", ("08:00", "17:00"))
CALENDARS = {"USNY": NEW_YORK}
#: The week the two notes are issued in, and the days that follow.
ISSUED = 1
DAYS = tuple(day for day, _ in recorded_yields("nominal"))
NOMINAL, REAL = (tuple(y for _, y in recorded_yields(kind)) for kind in ("nominal", "real"))
MONEY, RISK = D(2_000_000), 3000.0
COUNT = DayCount.ACT_ACT_ICMA
PAID = PaymentTime("America/New_York", time(9, 0))


# -- the index ------------------------------------------------------------------


def month(text: str) -> date:
    return date.fromisoformat(f"{text}-01")


@functools.cache
def prints(*, official: bool = True) -> tuple[PublishedPrint, ...]:
    """Each month's index on the day it was released; October 2025's when the Treasury set it.

    Without ``official`` that month is left out, as the Bureau left it.
    """

    file = recorded_prices_index()
    days = dict(file["released"])
    made = [
        PublishedPrint("CPI", month(name), D(value),
                       NY(days.get(name) or month(name) + timedelta(days=43), "08:30"))
        for name, value in file["index"].items()
    ]  # fmt: skip
    if official:
        ((name, (value, day)),) = file["substitute"].items()
        made.append(PublishedPrint("CPI", month(name), D(value), NY(day, "09:00")))
    return tuple(sorted(made, key=lambda each: each.at))


def seen_by(now: float, *, official: bool = True) -> dict[tuple[str, date], Decimal]:
    return {("CPI", p.month): p.value for p in prints(official=official) if p.at <= now}


# -- the two notes ----------------------------------------------------------------

START = DAYS[ISSUED]
_TO_FIVE = DecimalRounding(5, Ties.UP)


def reference(day: date, index: Mapping[tuple[str, date], Decimal]) -> Decimal:
    """The index a day is counted at, by hand: between those of three and of two months before."""

    def back(months: int) -> date:
        whole = day.year * 12 + day.month - 1 - months
        return date(whole // 12, whole % 12 + 1, 1)

    first, second = index["CPI", back(3)], index["CPI", back(2)]
    after = date(day.year + day.month // 12, day.month % 12 + 1, 1)
    part = D(day.day - 1) / D((after - day.replace(day=1)).days)
    return (first + part * (second - first)).quantize(D("0.00001"), rounding=ROUND_HALF_UP)


TWICE = LegSchedule(Tenor.parse("6M"), BusinessDayConvention.FOLLOWING, ("USNY",), False)
TERMS = LinkerTerms(
    "USD", START, Tenor.parse("5Y"),
    FixedLeg(D(1), D(round(float(REAL[ISSUED]["5Y"]) * 8)) / 800, COUNT, TWICE),
    "CPI", 3, Indexation.DAILY_INTERPOLATED, reference(START, seen_by(NY(START, "12:00"))), True,
    _TO_FIVE,
)  # fmt: skip
HAIRCUT = MarginTerms(MarginBasis.VALUE_RATE, D("0.03"), D("0.02"), purchase_on_margin=True,
                      sale_on_margin=True)  # fmt: skip
#: Quoted per dollar of face as it was issued, its interest and its inflation in the price.
INDEXED = InstrumentRecord(
    "TII-5Y-2401", AssetType.BOND, "XOTC", "USD", terms=TERMS, margin=HAIRCUT,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip
PLAIN = InstrumentRecord(
    "T-5Y-2401", AssetType.BOND, "XOTC", "USD", margin=HAIRCUT,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip
ENDS = START.replace(year=START.year + 5)
COUPON = round(float(NOMINAL[ISSUED]["5Y"]) * 8) / 800


def indexed_price(week: int, *, shift: float = 0.0, official: bool = True) -> float:
    curve = treasury_curve("real", week)
    return value_linker(
        TERMS, real=curve.shifted(shift) if shift else curve, calendars=CALENDARS,
        prints=seen_by(NY(DAYS[week], "15:30"), official=official),
    ).value  # fmt: skip


def plain_price(week: int, *, shift: float = 0.0) -> float:
    curve = treasury_curve("nominal", week)
    flows = fixed_bond_flows(DAYS[week], ENDS, COUPON, 2, COUNT)
    return value_flows(flows, discount=curve.shifted(shift) if shift else curve).value / 100


@functools.cache
def prices() -> tuple[tuple[Decimal, Decimal], ...]:
    """Both notes' prices each week from their issue on, to a millionth of a dollar."""

    return tuple(
        (D(repr(round(indexed_price(week), 6))), D(repr(round(plain_price(week), 6))))
        for week in range(ISSUED, len(DAYS))
    )


@functools.cache
def moves() -> tuple[tuple[float, float], ...]:
    """What a basis point moves a dollar of face of each by, each week."""

    return tuple(
        (indexed_price(week, shift=-0.0001) - indexed_price(week),
         plain_price(week, shift=-0.0001) - plain_price(week))
        for week in range(ISSUED, len(DAYS))
    )  # fmt: skip


def breakeven(week: int) -> float:
    """What the market takes five years of inflation to be, in percent a year."""

    return float(NOMINAL[week]["5Y"] - REAL[week]["5Y"])


def last_year(index: Mapping[tuple[str, date], Decimal], latest: date) -> float:
    """How much higher the index is than twelve months before, in percent."""

    before = latest.replace(year=latest.year - 1)
    return float(index["CPI", latest] / index["CPI", before] - 1) * 100


def readings(*, early: bool = False) -> tuple[Any, ...]:
    """Each week's two yields that evening, and last year's inflation on the day each index came.

    ``early`` dates both by what they are of: the yields at the hour of the prices, and an index on
    the last day of its month, weeks before anyone had counted it.
    """

    rows = []
    for week in range(ISSUED, len(DAYS)):
        day = DAYS[week]
        when = NY(day, "15:30" if early else "18:00")
        rows.append(("5Y", "breakeven", D(repr(round(breakeven(week), 4))), NY(day, "15:30"), when))
    index = {("CPI", p.month): p.value for p in prints()}
    for each in prints():
        if each.month < date(2023, 10, 1) or each.month > date(2025, 11, 1):
            continue
        over = (each.month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        when = NY(over, "12:00") if early else each.at
        rows.append(("CPI", "last_year", D(repr(round(last_year(index, each.month), 4))),
                     NY(over, "12:00"), when))  # fmt: skip
    return known("inflation", rows)


class OwnsInflation(KeepsState):
    """Long the indexed note and short the other while inflation has been above the market's."""

    KEEPS = ("market", "past", "on", "stands", "turns")

    def __init__(self, *, above: float = 0.25) -> None:
        self.above = above
        self.market, self.past = math.nan, math.nan
        self.on = False
        self.stands = False
        self.turns = 0

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.record.metric == "breakeven":
            self.market = float(event.record.value)
        else:
            self.past = float(event.record.value)
        on = self.past - self.market > self.above  # never, while either is unknown
        self.turns += on != self.on
        self.on = on
        return ()

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        day = NEW_YORK.local_datetime(now).date()
        if self.on == self.stands or day == DAYS[-1]:
            return ()
        self.stands = self.on
        return self.change(context, DAYS.index(day), now)

    def change(self, context: Any, week: int, now: float) -> Iterable[Intent]:
        held = [context.holdings.quantity(r.asset_id) for r in (INDEXED, PLAIN)]
        each = moves()[week - ISSUED]
        wanted = [D(round(RISK / each[0] / 1000) * 1000), -D(round(RISK / each[1] / 1000) * 1000)]
        if not self.on:
            wanted = [D(0), D(0)]
        legs = tuple(Leg(r.asset_id, w - h)
                     for r, w, h in zip((INDEXED, PLAIN), wanted, held, strict=True))  # fmt: skip
        return (Intent(IDEA, "INFLATION", D(1), timestamp=now, kind=IntentKind.PACKAGE,
                       legs=legs),)  # fmt: skip


#: The difference of the two yields as if it were sold: three hundred thousand dollars a percent.
SPREAD = InstrumentRecord(
    "BREAKEVEN", AssetType.FUTURE, "XOTC", "USD",
    economics=InstrumentEconomics(
        D(300_000), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    ),
)  # fmt: skip


class OnPaper(OwnsInflation):
    """The idea as a study has it: the difference of two yields, bought and sold."""

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        return (Intent(IDEA, SPREAD.asset_id, D(int(self.on)), timestamp=event.timestamp,
                       kind=IntentKind.TARGET_QUANTITY),)  # fmt: skip


def paper_book(*, early: bool) -> Book:
    data = []
    for week in range(ISSUED, len(DAYS)):
        level = D(repr(round(breakeven(week), 4)))
        data.append(quote(SPREAD, NY(DAYS[week], "15:30"), level, level, 10**9))
    return Book([SPREAD], data, cash=MONEY, timing=FillTiming.NEXT_EVENT,
                schedule=RunSchedule.of(observations=readings(early=early)))  # fmt: skip


#: Half of what a dealer stands between his two prices: three hundredths of a percent of face on
#: the indexed note, under one on the other.
HALF = {INDEXED.symbol: D("0.0003"), PLAIN.symbol: D("0.00008")}
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), FixedCommission(D(0)), NoFee(), NoTax()
)


def interest() -> list[DailyInterest]:
    return overnight_interest("USD", [(START, DAYS[-1])], NIGHT, partial(NY, clock="09:00"))


def coupons() -> list[ScheduledDistribution]:
    """The plain note's half-yearly interest; the indexed one's is worked out from its terms."""

    made = [
        ScheduledDistribution(PLAIN.asset_id, D(repr(round(amount / 100, 12))), "USD",
                              NY(day, "09:00"), CashFlowKind.INTEREST, f"{PLAIN.symbol} {day}")
        for day, amount in fixed_bond_flows(START, ENDS, COUPON, 2, COUNT)
        if day <= DAYS[-1]
    ]  # fmt: skip
    indexed = rates_payments(
        INDEXED, CALENDARS, PAID, start=NY(START, "00:00"), end=NY(DAYS[-1], "23:00"),
        prints=prints(),
    )  # fmt: skip
    return [*made, *indexed.distributions]


def book_of(*, costs: ExecutionCostModel = FREE, financed: bool = False) -> Book:
    data = []
    for week in range(ISSUED, len(DAYS)):
        for record, middle in zip((INDEXED, PLAIN), prices()[week - ISSUED], strict=True):
            half = HALF[record.symbol]
            data.append(quote(record, NY(DAYS[week], "15:30"), middle - half, middle + half, 10**9))
    return Book(
        [INDEXED, PLAIN], data, cash=MONEY, timing=FillTiming.NEXT_EVENT, costs=costs,
        margin=PerPositionMargin(),
        schedule=RunSchedule.of(observations=readings(), distributions=coupons(),
                                interest=interest() if financed else ()),
    )  # fmt: skip


TOPICS = ("slices", "observations")


@E.iteration(
    why="Two yields and a price index are all it reads. To see what the difference of the two "
    "yields earns when it is below last year's inflation.",
    changed="The difference of the two five-year yields bought as if it were sold, three thousand "
    "dollars a basis point, and each month's index read on the last day of its month.",
    remains="A month's index is counted after the month is over. Nobody had January's on 31 "
    "January.",
)
def test_1_an_index_on_the_last_day_of_its_month() -> Results:
    run = play(paper_book(early=True), OnPaper, *TOPICS)
    strategy = instance(run, IDEA)
    levels = [breakeven(week) for week in range(ISSUED, len(DAYS))]
    return {
        "weeks": len(levels),
        "what the market took inflation to be, lowest and highest, percent": [
            min(levels), max(levels)
        ],
        "times in or out": strategy.turns,
        "earned, dollars": cash(run) - MONEY,
    }  # fmt: skip


@E.iteration(
    why="An index is released in the second week of the next month. In the autumn of 2025 one "
    "came in the fourth, and one not at all.",
    changed="Each index on the day it was released, each yield on the evening it was published, "
    "and for October 2025 the figure the Treasury set on 26 November.",
    remains="The difference of two yields is not a thing anyone sells.",
)
def test_2_an_index_on_the_day_it_was_released() -> Results:
    run = play(paper_book(early=False), OnPaper, *TOPICS)
    waits = {}
    for each in prints():
        if each.month >= date(2024, 1, 1) and each.month <= date(2025, 11, 1):
            over = (each.month.replace(day=28) + timedelta(days=4)).replace(day=1)
            waits[each.month] = (NEW_YORK.local_datetime(each.at).date() - over).days
    assert waits[date(2024, 1, 1)] == 12 and waits[date(2025, 9, 1)] == 23
    fills = {NEW_YORK.local_datetime(f.filled_at).date(): f for f in run.pipeline.fills}
    earned, units = 0.0, 0.0
    for before, after in pairwise(range(ISSUED, len(DAYS))):
        fill = fills.get(DAYS[before])
        units += (
            0 if fill is None else float(fill.quantity) * (1 if fill.side.name == "BUY" else -1)
        )
        earned += units * 300_000 * (round(breakeven(after), 4) - round(breakeven(before), 4))
    assert abs(float(cash(run) - MONEY) - earned) < 0.01
    return {
        "days from a month's end to its index, fewest and most": [
            min(waits.values()), max(waits.values())
        ],
        "times in or out": instance(run, IDEA).turns,
        "earned, dollars": cash(run) - MONEY,
    }  # fmt: skip


def legs(run: RunState) -> dict[str, float]:
    """What each note earned, from its fills, the coupons it was held through and its last price."""

    made = {}
    for which, record in enumerate((INDEXED, PLAIN)):
        fills = bought(run, record)
        units = sum((q for _, q, _, _ in fills), D(0))
        money_ = units * prices()[-1][which] - sum((q * p for _, q, p, _ in fills), D(0))
        for paid in coupons():
            if paid.asset_id == record.asset_id:
                held = sum((q for stamp, q, _, _ in fills if stamp <= paid.at), D(0))
                money_ += held * paid.per_unit
        made[record.symbol] = float(money_)
    return made


@E.iteration(
    why="What can be bought is two notes. One pays less interest on a principal that grows, and "
    "the other more on one that does not.",
    changed="Both notes as they were issued on 12 January 2024, weighted by what a basis point "
    "moves each: the indexed one's principal follows the index of two and three months before, "
    "and its coupon is paid on that.",
    remains="Eighteen million dollars of notes cost nothing to hold, and nothing to trade.",
    found=("V45-F60",),
)
def test_3_a_principal_that_grows() -> Results:
    run = play(book_of(), OwnsInflation, *TOPICS)
    made = legs(run)
    assert abs(float(run.pipeline.risk.current_nav - MONEY) - sum(made.values())) < 0.05
    last = DAYS[-1]
    index = seen_by(NY(last, "15:30"))
    by_hand = (reference(last, index) / TERMS.base).quantize(D("0.00001"), rounding=ROUND_HALF_UP)
    assert by_hand == index_ratio(TERMS, last, index)
    return {
        "a hundred dollars of 12 January 2024 are, on 31 December 2025": 100 * by_hand,
        "earned by the indexed note, dollars": made[INDEXED.symbol],
        "earned by the other, dollars": made[PLAIN.symbol],
        "earned, dollars": sum(made.values()),
    }


@E.iteration(
    why="On 31 December 2025 the indexed note is counted at an index that is October's but for a "
    "thirty-first part, and there is none. What is the note worth?",
    changed="Interest on what is owed, a dealer's spread, and the note priced with the Treasury's "
    "figure for that month, with the September figure carried on, and with nothing.",
    remains="The Treasury said what it would do four weeks after the month was over. Whoever "
    "priced the note before then had to say what they took it to be.",
)
def test_4_the_month_that_never_was() -> Results:
    plain, dealt = (play(book_of(costs=costs, financed=financed), OwnsInflation, *TOPICS)
                    for costs, financed in ((FREE, True), (DEALT, True)))  # fmt: skip
    idle = play(book_of(financed=True), partial(OwnsInflation, above=99.0), *TOPICS)
    last, week = DAYS[-1], len(DAYS) - 1
    with_it = seen_by(NY(last, "15:30"))
    october = ("CPI", month("2025-10"))
    carried = {**with_it, october: with_it["CPI", month("2025-09")]}
    try:
        indexed_price(week, official=False)
    except RatesInputError as refused:
        assert "October 2025 is not supplied" in str(refused)
    else:
        raise AssertionError("a month nobody published was made up")
    held = sum((q for _, q, _, _ in bought(dealt, INDEXED)), D(0))
    apart = float(index_ratio(TERMS, last, with_it) - index_ratio(TERMS, last, carried))
    return {
        "earned beyond the interest on its own money, dollars": float(
            dealt.pipeline.risk.current_nav - idle.pipeline.risk.current_nav
        ),
        "paid to dealers, dollars": float(
            plain.pipeline.risk.current_nav - dealt.pipeline.risk.current_nav
        ),
        "index used for October 2025, and September's": [with_it[october], carried[october]],
        "held on 31 December, dollars of face": held,
        "worth more with the Treasury's figure than with September's, dollars": apart * float(held),
        "priced with neither": "refused",
    }


@E.iteration(
    why="It lost, on paper and in notes. Would another margin have, in one year or in both?",
    changed="None, a quarter and a half of a percent above the market, each year by itself; and "
    "the run through every driver, its index arriving on the days it did.",
    remains="Inflation was above the market's figure for most of two years, and owning it paid "
    "nothing for the difference: the yields had moved first.",
)
def test_5_with_another_margin() -> Results:
    swept = {}
    first = next(week for week, day in enumerate(DAYS) if day.year == 2025)
    for above in (0.0, 0.25, 0.5):
        run = play(book_of(costs=DEALT), partial(OwnsInflation, above=above), *TOPICS)
        points = {NEW_YORK.local_datetime(p.timestamp).date(): float(p.total_equity)
                  for p in run.pipeline.portfolio_snapshots}  # fmt: skip
        middle = points[DAYS[first - 1]]
        swept[str(above)] = [middle - float(MONEY), points[DAYS[-1]] - middle]
    play_everywhere(book_of(costs=DEALT, financed=True), OwnsInflation, *TOPICS)
    return {"earned in 2024 and in 2025 by the margin asked for, dollars": swept}
