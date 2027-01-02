"""S45-11: buy the middle of the Treasury curve when it is cheap, against its two ends."""

from __future__ import annotations

import functools
import math
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any, ClassVar

from alphalab.backtesting import DailyInterest, RunSchedule
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.conventions import Compounding
from alphalab.conventions.daycount import DayCount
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
from alphalab.macro import Bond, modified_duration, yield_from_clean_price
from alphalab.macro.bond import accrued_interest
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import fixed_bond_flows, value_flows
from alphalab.research.selection import (
    SelectionMeasure,
    TrialMatrix,
    Trim,
    probability_of_backtest_overfitting,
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
    cash,
    held,
    hours,
    instance,
    known,
    overnight_interest,
    play,
    play_everywhere,
    policy_steps,
    quote,
    recorded_yields,
    treasury_curve,
)

E = Experiment(
    11,
    "Buy the middle of the Treasury curve when it is cheap, against its two ends",
    hypothesis="The five-year yield stands now above and now below the average of the two-year "
    "and the ten-year, and comes back. Whoever owns the middle while it is cheap, short of both "
    "ends, earns the way back whatever rates do.",
    rationale="Whoever hedges mortgages trades the middle, whoever follows the central bank the "
    "short end, and pension funds the long end. Nobody has to trade all three but for this.",
    markets=("United States",),
    instruments="Treasury notes of two, five and ten years, four sets of them, each the newest "
    "for half a year.",
    data="Recorded: the Treasury's par yields, the last published in each week of 2024 and 2025, "
    "and the middle of the Federal Reserve's target range. The notes' prices are worked out from "
    "them, each note's flows on that week's curve.",
    conventions=("M29",),
    construction="Two thousand dollars a basis point in the middle and a thousand in each end, "
    "when the middle is a deviation from its mean of the last half year, until it is back.",
    execution="Yields are published in the evening. The notes are traded at the prices of the "
    "next week there is, with a dealer's spread from iteration 4.",
    risk_and_accounting="A book of fifteen million dollars on two: it lives on borrowed money, "
    "whose rate moves with the thing it bets on. Coupons are paid and owed.",
    limitations="One reading a week, and two years of them: a handful of trades. A note's own "
    "price differs from the curve's by what makes it special, which no public page gives.",
)

NY = partial(at, "America/New_York")
NEW_YORK = hours("XOTC", "America/New_York", ("08:00", "17:00"))
WEEKS = recorded_yields("nominal")
DAYS = tuple(day for day, _ in WEEKS)
TENORS = (("2Y", 2), ("5Y", 5), ("10Y", 10))
#: What the account has, and what its middle moves by for a basis point.
MONEY, RISK = D(2_000_000), 2000.0
COUNT = DayCount.ACT_ACT_ICMA
#: A new set of notes each half year: the week it is first traded in.
SETS = (0, 26, 52, 78)
AVERAGE = 26


def _later(day: date, years: int) -> date:
    return day.replace(year=day.year + years, day=min(day.day, 28))


@dataclass(frozen=True, eq=False)
class Note:
    """One note: what it is to a run and to bond arithmetic, and the weeks it is quoted in."""

    record: InstrumentRecord
    bond: Bond
    tenor: str
    first: int

    @property
    def weeks(self) -> range:
        """From its first week until the one after the next set's, in which it may be sold."""

        return range(self.first, min(self.first + 29, len(WEEKS)))


#: What a lender keeps back of each note's worth, and of a short's: one, two and four percent.
HAIRCUTS = {
    tenor: MarginTerms(
        MarginBasis.VALUE_RATE, D(rate), D(rate) / 2, purchase_on_margin=True, sale_on_margin=True
    )
    for tenor, rate in (("2Y", "0.01"), ("5Y", "0.02"), ("10Y", "0.04"))
}


@functools.cache
def notes() -> tuple[Note, ...]:
    """Each set at the par yields of its first week, its coupons to an eighth of a percent."""

    made = []
    for first in SETS:
        day, yields = WEEKS[first]
        for tenor, years in TENORS:
            coupon = round(float(yields[tenor]) * 8) / 800
            bond = Bond(D(100), coupon, Compounding.SEMI_ANNUAL, day, _later(day, years), COUNT,
                        "USD")  # fmt: skip
            # Quoted per hundred of face with its interest in it; a unit is a dollar of face.
            record = InstrumentRecord(
                f"T{tenor}-{day:%y%m}", AssetType.BOND, "XOTC", "USD",
                economics=InstrumentEconomics(D("0.01"), SettlementModel.CASH_EQUITY),
                margin=HAIRCUTS[tenor],
            )  # fmt: skip
            made.append(Note(record, bond, tenor, first))
    return tuple(made)


@functools.cache
def price(note: Note, week: int) -> Decimal:
    """A note's flows on a week's curve, to a millionth of a hundredth."""

    day = DAYS[week]
    flows = fixed_bond_flows(day, note.bond.maturity, note.bond.coupon_rate, 2, COUNT)
    return D(repr(round(value_flows(flows, discount=treasury_curve("nominal", week)).value, 6)))


#: Half of what a dealer stands between his two prices, in hundredths of face.
HALF = {"2Y": D("0.004"), "5Y": D("0.008"), "10Y": D("0.016")}


def prices() -> list[Any]:
    return [
        quote(note.record, NY(DAYS[week], "15:30"), price(note, week) - HALF[note.tenor],
              price(note, week) + HALF[note.tenor], 10**9)
        for note in notes()
        for week in note.weeks
    ]  # fmt: skip


def coupons() -> list[ScheduledDistribution]:
    """Every coupon of every note while it is quoted, half the year's on each half-year day."""

    made = []
    for note in notes():
        last = DAYS[note.weeks[-1]]
        for day, amount in fixed_bond_flows(
            note.bond.issue_date, note.bond.maturity, note.bond.coupon_rate, 2, COUNT
        ):
            if day <= last:
                made.append(ScheduledDistribution(
                    note.record.asset_id, D(repr(round(amount / 100, 12))), "USD",
                    NY(day, "09:00"), CashFlowKind.INTEREST, f"{note.record.symbol} {day}",
                ))  # fmt: skip
    return made


def published() -> tuple[Any, ...]:
    """Each week's yields, known at six in the evening of the day they are of."""

    return known("treasury", [
        (tenor, "par_yield", yields[tenor] * 100, NY(day, "15:30"), NY(day, "18:00"))
        for day, yields in WEEKS for tenor, _ in TENORS
    ])  # fmt: skip


def middle(yields: dict[str, float]) -> float:
    """How far twice the middle stands above the two ends, in basis points."""

    return 2 * yields["5Y"] - yields["2Y"] - yields["10Y"]


class Fly(KeepsState):
    """Owns the middle when it is cheap by its own last half year, and sells it when it is dear."""

    KEEPS: ClassVar[tuple[str, ...]] = ("yields", "past", "side", "changes")

    def __init__(self, *, far: float = 1.0, weeks: int = AVERAGE) -> None:
        self.far, self.weeks = far, weeks
        self.yields: dict[str, float] = {}
        self.past: deque[float] = deque(maxlen=weeks)
        self.side, self.changes = 0, 0

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.yields[event.record.subject] = float(event.record.value)
        if len(self.yields) < len(TENORS):
            return ()
        now = middle(self.yields)
        self.yields = {}
        if len(self.past) == self.weeks:
            mean = math.fsum(self.past) / self.weeks
            spread = math.sqrt(math.fsum((x - mean) ** 2 for x in self.past) / (self.weeks - 1))
            away = (now - mean) / spread
            side = self.side
            if abs(away) > self.far:
                side = 1 if away > 0 else -1
            elif side * away < 0:
                side = 0
            self.changes += side != self.side
            self.side = side
        self.past.append(now)
        return ()


#: Twice the middle less the two ends, as if it were a thing with a price: a thousand dollars a
#: basis point, and of the sign of what it costs to own.
SPREAD = InstrumentRecord(
    "TWICE-THE-MIDDLE", AssetType.FUTURE, "XOTC", "USD",
    economics=InstrumentEconomics(
        D(1000), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    ),
)  # fmt: skip


class OnPaper(Fly):
    """The idea as a study has it: the yields themselves, bought and sold as they are read."""

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        return (Intent(IDEA, SPREAD.asset_id, D(self.side), timestamp=event.quote.timestamp,
                       kind=IntentKind.TARGET_QUANTITY),)  # fmt: skip


class InNotes(Fly):
    """The same in the newest notes, each end weighing half of the middle by what it moves.

    What changes is asked for as one: every note of it trades at one instant, or none does.
    """

    KEEPS = (*Fly.KEEPS, "stands", "refused")

    def __init__(self, *, far: float = 1.0, weeks: int = AVERAGE) -> None:
        super().__init__(far=far, weeks=weeks)
        #: Which side it took, in which set; nothing while it holds none.
        self.stands: tuple[int, int] | None = None
        self.refused = 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        day = NEW_YORK.local_datetime(now).date()
        newest = max(first for first in SETS if DAYS[first] <= day)
        sought = (self.side, newest) if self.side else None
        if sought == self.stands or day == DAYS[-1]:
            return ()
        self.stands, legs = sought, []
        for note in notes():
            asset, wanted = note.record.asset_id, D(0)
            if self.side and note.first == newest:
                seen = context.market.price(asset)
                rate = yield_from_clean_price(
                    note.bond, seen - accrued_interest(note.bond, day), day
                )
                moves = modified_duration(note.bond, rate, day) * float(seen) / 100 / 10_000
                share = RISK if note.tenor == "5Y" else -RISK / 2
                wanted = D(round(self.side * share / moves / 1000) * 1000)
            change = wanted - context.holdings.quantity(asset)
            if change:
                legs.append(Leg(asset, change))
        return (Intent(IDEA, "FLY", D(1), timestamp=now, kind=IntentKind.PACKAGE,
                       legs=tuple(legs)),)  # fmt: skip

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        """A change that was refused is asked for again the week after."""

        if event.status == "rejected":
            self.stands, self.refused = (0, 0), self.refused + 1
        return ()


def paper_book() -> Book:
    data = []
    for day, yields in WEEKS:
        level = -middle({tenor: float(yields[tenor] * 100) for tenor, _ in TENORS})
        stamp, exact = NY(day, "15:30"), D(repr(round(level, 4)))
        data.append(quote(SPREAD, stamp, exact, exact, 10**9))
    early = known("treasury", [
        (tenor, "par_yield", yields[tenor] * 100, NY(day, "15:30"), NY(day, "15:30"))
        for day, yields in WEEKS for tenor, _ in TENORS
    ])  # fmt: skip
    return Book([SPREAD], data, cash=MONEY, timing=FillTiming.SAME_EVENT,
                schedule=RunSchedule.of(observations=early))  # fmt: skip


def interest() -> list[DailyInterest]:
    """What is owed costs the middle of the Federal Reserve's range, and what is held earns it."""

    return overnight_interest("USD", [(DAYS[0], DAYS[-1])], NIGHT, partial(NY, clock="09:00"))


def book_of(*, financed: bool = False, costs: ExecutionCostModel = FREE) -> Book:
    return Book(
        [note.record for note in notes()], prices(), cash=MONEY, timing=FillTiming.NEXT_EVENT,
        costs=costs, margin=PerPositionMargin(),
        schedule=RunSchedule.of(
            observations=published(), distributions=coupons(),
            interest=interest() if financed else (),
        ),
    )  # fmt: skip


TOPICS = ("slices", "observations", "orders")


def worths(run: RunState) -> list[float]:
    """The account at each week's prices, from its fills and the coupons by hand, no interest."""

    made, units, money_ = [], dict.fromkeys((n.record.asset_id for n in notes()), D(0)), MONEY
    fills = sorted((f.filled_at, f.asset_id, f.quantity if f.side.name == "BUY" else -f.quantity,
                    f.price) for f in run.pipeline.fills)  # fmt: skip
    paid = sorted((c.at, c.asset_id, c.per_unit) for c in coupons())
    for week, day in enumerate(DAYS):
        now = NY(day, "15:30")
        while paid and paid[0][0] <= now:
            _, asset, each = paid.pop(0)
            money_ += units[asset] * each
        while fills and fills[0][0] <= now:
            _, asset, quantity, at_price = fills.pop(0)
            units[asset] += quantity
            money_ -= quantity * at_price / 100
        made.append(float(money_ + sum(
            (units[n.record.asset_id] * price(n, week) / 100 for n in notes() if week in n.weeks),
            D(0),
        )))  # fmt: skip
    return made


def summary(values: Sequence[float]) -> dict[str, float]:
    weeks = [b - a for a, b in pairwise(values)]
    top, worst = values[0], 0.0
    for value in values:
        top = max(top, value)
        worst = min(worst, value - top)
    mean = math.fsum(weeks) / len(weeks)
    spread = math.sqrt(math.fsum((w - mean) ** 2 for w in weeks) / (len(weeks) - 1))
    return {
        "earned, dollars": values[-1] - values[0],
        "a week's give or take, dollars": spread,
        "worst fall, dollars": worst,
        "yearly Sharpe ratio": mean / spread * 52**0.5,
    }


@E.iteration(
    why="Three yields a week and one number made of them is all the idea needs. What does it earn "
    "on the yields themselves?",
    changed="Twice the middle less the two ends, bought and sold as if it had a price, at the "
    "yields it was decided on.",
    remains="Nobody sells a yield, and these were published three hours after they were traded at.",
)
def test_1_as_if_a_yield_could_be_bought() -> Results:
    run = play(paper_book(), OnPaper, "quotes", "observations")
    # By hand: a thousand dollars for each basis point between one change and the next.
    levels = [middle({n: float(y[n] * 100) for n, _ in TENORS}) for _, y in WEEKS]
    earned, side, fills = 0.0, 0.0, {f.filled_at: f for f in run.pipeline.fills}
    for place, day in enumerate(DAYS[:-1]):
        fill = fills.get(NY(day, "15:30"))
        if fill is not None:
            side += float(fill.quantity) * (1 if fill.side.name == "BUY" else -1)
        earned += side * 1000 * (levels[place] - levels[place + 1])
    assert abs(float(cash(run) - MONEY) - earned) < 0.01
    return {
        "weeks": len(WEEKS),
        "lowest and highest it was, basis points": [min(levels), max(levels)],
        "changes of side": instance(run, IDEA).changes,
        "earned, dollars": cash(run) - MONEY,
    }


@E.iteration(
    why="What can be bought is three notes, each with a coupon and fewer years left every week, "
    "and only after the yields have been published.",
    changed="The newest two-, five- and ten-year notes, weighted by what a basis point moves "
    "each, traded as one at the next week's prices and rolled into new ones each half year.",
    remains="Fifteen million dollars of notes on two million, and nobody has been paid for the "
    "rest.",
    found=("V45-F59",),
)
def test_2_three_notes_at_next_weeks_prices() -> Results:
    run = play(book_of(), InNotes, *TOPICS)
    values, strategy = worths(run), instance(run, IDEA)
    assert abs(values[-1] - float(run.pipeline.risk.current_nav)) < 0.02 and not strategy.refused
    # The three trade together or not at all, and a basis point on every yield moves nothing much.
    by_time: dict[float, set[str]] = {}
    for fill in run.pipeline.fills:
        by_time.setdefault(fill.filled_at, set()).add(fill.asset_id)
    assert all(len(assets) in (3, 6) for assets in by_time.values())
    return {
        "changes of side": strategy.changes,
        "times traded": len(by_time),
        **summary(values),
    }


@E.iteration(
    why="A long note is paid for with borrowed money, and what a short one brings is lent. Both "
    "are at a rate the central bank moved six times in these two years.",
    changed="Interest each night on what the account owes or holds, at the middle of the Federal "
    "Reserve's range as it was that day; and what an account that did nothing would have earned.",
    remains="It trades at the middle of the dealer's two prices.",
)
def test_3_the_rate_it_lives_on() -> Results:
    idle, run = (play(book_of(financed=True), partial(InNotes, far=far), *TOPICS)
                 for far in (1e9, 1.0))  # fmt: skip
    free = play(book_of(), InNotes, *TOPICS)
    own = idle.pipeline.risk.current_nav - MONEY
    # An idle account's interest by hand: each night's rate on what there was, over 360 days.
    steps, expected = policy_steps("USD"), D(0)
    for n in range((DAYS[-1] - DAYS[0]).days):
        night = DAYS[0] + timedelta(days=n)
        expected += MONEY * [rate for on, rate in steps if on <= night][-1] / 360
    assert abs(own - expected) < D("0.01"), (own, expected)
    carried = run.pipeline.risk.current_nav - free.pipeline.risk.current_nav - own
    return {
        "interest on the account's own two million, dollars": own.quantize(D("0.01")),
        "interest the notes cost, dollars": float(-carried),
        "earned beyond the interest on its own money, dollars": float(
            run.pipeline.risk.current_nav - MONEY - own
        ),
    }


#: Across half of what stands between a dealer's two prices, and no commission.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), FixedCommission(D(0)), NoFee(), NoTax()
)


@E.iteration(
    why="Every change of side trades fifteen million dollars of notes, and a roll thirty.",
    changed="A dealer's spread on each note: 0.4, 0.8 and 1.6 hundredths of a percent of face "
    "either side of the middle.",
    remains="One distance and one average, chosen before anything was looked at and never "
    "questioned.",
)
def test_4_what_a_dealer_takes() -> Results:
    dealt, free = (play(book_of(financed=True, costs=costs), InNotes, *TOPICS)
                   for costs in (DEALT, FREE))  # fmt: skip
    lost = free.pipeline.risk.current_nav - dealt.pipeline.risk.current_nav
    half = {n.record.asset_id: HALF[n.tenor] for n in notes()}
    by_hand = sum((f.quantity * half[f.asset_id] / 100 for f in dealt.pipeline.fills), D(0))
    # The same sides, and here and there a thousand of face more or fewer: interest differs too.
    assert abs(lost - by_hand) < by_hand / 20, (lost, by_hand)
    return {
        "paid to dealers, dollars": float(by_hand),
        "traded, millions of face": float(
            sum((f.quantity for f in dealt.pipeline.fills), D(0))
        ) / 1e6,
        "worth at the end, dollars": float(dealt.pipeline.risk.current_nav),
        "left at the end": {n.record.symbol: held(dealt, n.record) for n in notes()
                            if held(dealt, n.record)},
    }  # fmt: skip


@E.iteration(
    why="It lost. Would another distance or a shorter average have earned, and would anyone have "
    "known to choose it?",
    changed="Six settings. The best of 2024 is read on 2025, and every way of choosing on half of "
    "the two years is judged on the other half; and the run goes through every driver.",
    remains="Two years have a handful of trades in them. Twenty would say more, and the Treasury "
    "publishes them.",
)
def test_5_would_anyone_have_known() -> Results:
    first = next(place for place, day in enumerate(DAYS) if day.year == 2025)
    columns, years = {}, {}
    for far in (0.5, 1.0, 1.5):
        for weeks in (13, 26):
            values = worths(play(book_of(costs=DEALT), partial(InNotes, far=far, weeks=weeks),
                                 *TOPICS))  # fmt: skip
            name = f"{far} deviations of {weeks} weeks"
            columns[name] = tuple((b - a) / float(MONEY) for a, b in pairwise(values))
            years[name] = (values[first] - values[0], values[-1] - values[first])
    matrix = TrialMatrix(
        tuple(columns),
        tuple(NY(day, "15:30") for day in DAYS[1:]),
        tuple(columns.values()),
        "weekly return",
    )
    overfit = probability_of_backtest_overfitting(
        matrix, blocks=8, measure=SelectionMeasure.MEAN, trim=Trim.OLDEST
    )
    chosen = max(years, key=lambda name: years[name][0])
    play_everywhere(book_of(financed=True, costs=DEALT), InNotes, *TOPICS)
    return {
        "earned in 2024 and in 2025 by each setting, dollars": {
            name: list(both) for name, both in years.items()
        },
        "the best of 2024": chosen,
        "its 2025, dollars": years[chosen][1],
        "chance that the best of one half is below the middle of the other": float(
            overfit.probability
        ),
    }
