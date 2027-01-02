"""S45-22: run a cavern of gas as a book of monthly contracts, each of them delivered."""

from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from itertools import accumulate
from types import MappingProxyType
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledDistribution, ScheduledSettlement
from alphalab.conventions import subtract_business_days
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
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
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable, FutureTerms
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import CashFlowKind, ContractSettlement
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    Convexity,
    ExposureRange,
    LinearForm,
    LinearRow,
    LinearVariable,
    SolverSettings,
    WeightBounds,
    construct,
)
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    ask,
    at,
    bought,
    cash,
    held,
    hours,
    play,
    play_everywhere,
    points,
    quote,
    to_grid,
)

E = Experiment(
    22,
    "Run a cavern of gas as a book of monthly contracts, each of them delivered",
    hypothesis="Gas is cheaper in summer than in winter by more than it costs to keep. Whoever "
    "has somewhere to keep it can sell the winter and buy the summer on one day, and be paid the "
    "difference whatever gas does after; and is paid again each time the months change places.",
    rationale="There are fewer caverns than there is cold weather. What one earns is the rent of "
    "a thing that is scarce, and the right to change one's mind about the month.",
    markets=("Netherlands",),
    instruments="Futures on gas at the Dutch hub for each month from April 2025 to March 2026, a "
    "megawatt through every hour of the month; the gas they deliver; and a cavern of 200,000 "
    "megawatt-hours it can be put in.",
    data="Simulated: a curve of twelve months that moves together most, by season less, and each "
    "month a little by itself, seen once a week. Each contract's size, its last day and its "
    "delivery are the exchange's.",
    conventions=("M45",),
    construction="The dearest way to fill the cavern and empty it that its pumps allow, as a "
    "linear programme over the twelve months, in whole contracts.",
    execution="At the curve's prices on the day, and a part of a euro away from them from the "
    "fourth iteration.",
    risk_and_accounting="What is delivered is paid for and put away, and is no security for what "
    "the contracts that hedge it have lost.",
    limitations="A month's gas comes and goes in one day at its beginning, and not hour by hour. "
    "The prices are drawn, so what was earned says nothing of what a cavern earns.",
)

HUB = InstrumentRecord("TTF", AssetType.COMMODITY, "XTTF", "EUR")
#: The cavern holds this many megawatt-hours, and its pumps put in and take out this many an hour.
SPACE, INTO, OUT = 200_000, 60, 100
#: Full, it takes gas at this much less of the rate it takes it at when empty.
SLOWER = 0.4
#: What a megawatt-hour costs to put in or to take out, and to keep for a month, in euros.
PUMPED, KEPT = D("0.25"), D("0.05")
STORED = InstrumentRecord(
    "CAVERN", AssetType.COMMODITY, "XTTF", "EUR",
    conversion=ConversionTerms(
        (ConversionComponent(HUB.asset_id, D(1)),), fee_per_unit=PUMPED, both_ways=True
    ),
)  # fmt: skip
ZONE = ZoneInfo("Europe/Amsterdam")
DAYS = hours("XTTF", "Europe/Amsterdam", ("08:00", "18:30"))
MONEY = D(9_000_000)


def _next(first: date) -> date:
    return date(first.year + first.month // 12, first.month % 12 + 1, 1)


MONTHS = [date(2025 + (m > 12), (m - 1) % 12 + 1, 1) for m in range(4, 16)]


def hours_of(first: date) -> int:
    """The hours gas flows through a month: from six in the morning of its first day, by the
    clock on the wall, to six of the next month's."""

    def six(day: date) -> float:
        return datetime(day.year, day.month, day.day, 6, tzinfo=ZONE).timestamp()

    return round((six(_next(first)) - six(first)) / 3600)


@dataclass(frozen=True, eq=False)
class Month:
    """A month of gas: its contract, the hours in it and the last day it trades."""

    first: date
    record: InstrumentRecord
    hours: int
    last: date


def _month(first: date) -> Month:
    many, last = hours_of(first), subtract_business_days(first, 2, (DAYS,))
    return Month(first, InstrumentRecord(
        f"TTF{first:%y%m}", AssetType.FUTURE, "XTTF", "EUR",
        economics=InstrumentEconomics(D(many), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(6_000), D(5_000)),
        last_trade_at=at("Europe/Amsterdam", last, "18:00"),
        terms=FutureTerms(SettlementStyle.PHYSICAL, Deliverable(HUB.asset_id, D(many))),
    ), many, last)  # fmt: skip


ALL = tuple(_month(first) for first in MONTHS)
#: What each month is worth on the first day, the third of January, in euros a megawatt-hour.
FIRST = (31.0, 30.5, 30.0, 30.0, 30.2, 30.8, 32.5, 34.5, 36.0, 36.8, 36.5, 35.0)


@functools.cache
def curve(seed: int, *, rises: bool = False) -> Mapping[date, tuple[Decimal, ...]]:
    """Each month's price on each Friday, and on the last day each trades.

    Every shock is of nothing on average, so no month is worth buying for itself. ``rises`` adds
    a tenth a week to every month from June to August.
    """

    weekly = {date(2025, 1, 3) + timedelta(weeks=week) for week in range(65)}
    days = sorted(weekly | {month.last for month in ALL})
    draw, prices = Draw(seed), list(FIRST)
    made = {days[0]: tuple(D(repr(price)) for price in FIRST)}
    for day in days[1:]:
        every, season = draw.normal(), draw.normal()
        for n, month in enumerate(ALL):
            years = max(0, (month.last - day).days) / 365
            cold = 1.0 if month.first.month in (11, 12, 1, 2, 3) else -1.0
            move = every * (0.02 + 0.04 / (1 + 4 * years)) + 0.012 * cold * season
            move += 0.006 * draw.normal()
            prices[n] *= 1 + move
            if rises and date(2025, 6, 1) <= day < date(2025, 9, 1):
                prices[n] *= 1.10
        made[day] = tuple(to_grid(price, "0.005") for price in prices)
    return made


# -- what to do with a cavern ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Keeping:
    """The cheapest way to fill and empty a store, by the month, as a researcher's objective.

    A weight is what a month puts in, or takes out, of the whole of the space.

    Attributes:
        months: Each month's name, in turn.
        prices: What a full store is worth at each month's price, in millions of euros.
        into, out: The most of the space a month's hours put in and take out.
        slower: How much of ``into`` is lost when it is full.
        pumped: What moving a full store costs, and ``kept``, keeping it a month.
        level: How much of it is full.
        now: What is bought and sold already, by month, and ``apart``, what changing it costs.
    """

    months: tuple[str, ...]
    prices: tuple[float, ...]
    into: tuple[float, ...]
    out: tuple[float, ...]
    slower: float
    pumped: float
    kept: float
    level: float
    now: tuple[float, ...]
    apart: tuple[float, ...]

    @property
    def convexity(self) -> Convexity:
        return Convexity.LINEAR

    def rendering(self) -> list[str]:
        return [f"{name}={getattr(self, name)!r}" for name in self.__slots__]

    def linear_form(self, problem: ConstructionProblem) -> LinearForm:
        variables, rows = [], []
        for n, name in enumerate(self.months):
            before = dict.fromkeys(self.months[:n], 1.0)
            variables += [
                LinearVariable(f"in {name}", 0.0, self.into[n], self.pumped),
                LinearVariable(f"out {name}", 0.0, self.out[n], self.pumped),
                LinearVariable(f"more {name}", 0.0, 2.0, self.apart[n]),
                LinearVariable(f"less {name}", 0.0, 2.0, self.apart[n]),
            ]
            rows += [
                LinearRow(f"moved {name}", {name: 1.0},
                          {f"in {name}": -1.0, f"out {name}": 1.0}, 0.0, 0.0),
                LinearRow(f"traded {name}", {name: 1.0},
                          {f"more {name}": -1.0, f"less {name}": 1.0}, self.now[n], self.now[n]),
                LinearRow(f"level {name}", before | {name: 1.0}, {}, -self.level, 1 - self.level),
                # It fills more slowly the fuller it was when the month began.
                LinearRow(f"pace {name}", dict.fromkeys(before, self.slower * self.into[n]),
                          {f"in {name}": 1.0}, None,
                          self.into[n] * (1 - self.slower * self.level)),
            ]  # fmt: skip
        # Kept a month, from each month's beginning to the end.
        after = len(self.months)
        costs = {
            name: price + self.kept * (after - n)
            for n, (name, price) in enumerate(zip(self.months, self.prices, strict=True))
        }
        return LinearForm(costs, tuple(variables), tuple(rows))


#: The months are told apart by name alone: the programme reads no risk.
def _universe(names: tuple[str, ...]) -> CovarianceMatrix:
    return CovarianceMatrix.of(
        {a: {b: float(a == b) for b in names} for a in names},
        currency="EUR", period="1M", source="none is read", observations=2,
    )  # fmt: skip


@functools.cache
def plan(
    months: tuple[Month, ...], prices: tuple[Decimal, ...], *, level: float = 0.0,
    now: tuple[Decimal, ...] = (), apart: float = 0.0, slower: float = SLOWER,
    pumped: float = float(PUMPED), kept: float = float(KEPT),
) -> tuple[Mapping[str, float], float]:  # fmt: skip
    """What each month puts in, in megawatt-hours, and what the whole is worth, in euros.

    ``now`` is the contracts held on each. What no whole contract takes out may be left at the
    end, and is worth nothing here.
    """

    names, unit = tuple(month.record.symbol for month in months), SPACE / 1e6
    held_now = now or (D(0),) * len(months)
    objective = Keeping(
        names, tuple(float(price) * unit for price in prices),
        tuple(INTO * m.hours / SPACE for m in months), tuple(OUT * m.hours / SPACE for m in months),
        slower, pumped * unit, kept * unit, level,
        tuple(float(n) * m.hours / SPACE for n, m in zip(held_now, months, strict=True)),
        (apart * unit,) * len(months),
    )  # fmt: skip
    answer = construct(ConstructionProblem(
        _universe(names), objective,
        ConstraintSet(
            ExposureRange.between(-level, 0.05 - level), WeightBounds.uniform(-1.0, 1.0)
        ),
        SolverSettings(1e-10, 1e-10, 5000),
    ))  # fmt: skip
    weights = answer.require_weights()
    worth = -sum(
        (price + objective.kept * (len(names) - n)) * weights[name]
        + objective.pumped * abs(weights[name])
        for n, (name, price) in enumerate(zip(names, objective.prices, strict=True))
    )
    return MappingProxyType({name: weights[name] * SPACE for name in names}), worth * 1e6


def in_whole_contracts(
    volumes: Mapping[str, float], months: tuple[Month, ...], level: int = 0
) -> dict[str, int]:
    """The plan in whole contracts, never more in the cavern than it holds nor less than none."""

    made = {}
    for month in months:
        wanted = volumes[month.record.symbol] / month.hours
        room = SPACE - level if wanted > 0 else level
        many = min(int(abs(wanted) + 1e-6), room // month.hours)
        made[month.record.symbol] = many if wanted > 0 else -many
        level += made[month.record.symbol] * month.hours
    return made


class Operator(KeepsState):
    """Plans the cavern's year, and carries the gas in and out as its contracts are delivered.

    Args:
        every: Plans again each so many weeks, or ``None``: once.
        apart: What a megawatt-hour costs to buy or sell, which a change of plan has to earn.
    """

    KEEPS = ("weeks", "plans")

    def __init__(self, *, every: int | None = None, apart: float = 0.0) -> None:
        self.every, self.apart = every, apart
        self.weeks = 0
        #: What each plan was worth when it was made, in euros.
        self.plans: list[float] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        # The hub's is the last price of each day.
        if event.quote.asset_id != HUB.asset_id:
            return ()
        now = event.quote.timestamp
        today = datetime.fromtimestamp(now, ZONE).date()
        contracts = {month.record.symbol: context.holdings.quantity(month.record.asset_id)
                     for month in ALL}  # fmt: skip
        level = context.holdings.quantity(STORED.asset_id)
        asked = []
        for month in ALL:
            due = contracts[month.record.symbol] * month.hours
            if month.last == today and due:
                # What was sold leaves the cavern before it is taken; what was bought goes in once
                # it has come.
                if due < 0:
                    asked.append(self._move(-due, now))
                asked.append(Intent(IDEA, "come", D(3900), timestamp=now, kind=IntentKind.WAKE))
                level += due
        ahead = tuple(month for month in ALL if month.last > today)
        if not ahead:
            left = context.holdings.quantity(HUB.asset_id)
            if left > 0:
                asked.append(ask(HUB, -left, now))
            elif level:
                asked.append(self._move(level, now))
            return asked
        if today.weekday() == 4:
            self.weeks += 1
        first = not self.plans
        if first or (self.every and today.weekday() == 4 and self.weeks % self.every == 0):
            prices = tuple(context.market.price(month.record.asset_id) for month in ahead)
            volumes, worth = plan(ahead, prices, level=float(level) / SPACE,
                                  now=tuple(contracts[m.record.symbol] for m in ahead),
                                  apart=0.0 if first else self.apart)  # fmt: skip
            self.plans.append(worth)
            sought = in_whole_contracts(volumes, ahead, int(level))
            asked += [
                ask(month.record, sought[name] - contracts[name], now)
                for month in ahead
                if sought[name := month.record.symbol] != contracts[name]
            ]
        return asked

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        come = context.holdings.quantity(HUB.asset_id)
        return [self._move(-come, event.timestamp)] if come > 0 else []

    def _move(self, units: Decimal, now: float) -> Intent:
        """Takes gas out of the cavern to the hub, or, below nothing, puts it in."""

        return Intent(IDEA, STORED.asset_id, units, timestamp=now, kind=IntentKind.CONVERT)


class Columns(KeepsState):
    """Buys and sells what it is told to on the first day, and waits."""

    KEEPS = ("done",)

    def __init__(self, sought: Mapping[str, int]) -> None:
        self.sought, self.done = sought, False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done or event.quote.asset_id != HUB.asset_id:
            return ()
        self.done = True
        now = event.quote.timestamp
        return [ask(m.record, many, now) for m in ALL if (many := self.sought[m.record.symbol])]


def book_of(
    prices: Mapping[date, tuple[Decimal, ...]], *, paper: bool = False, money: Decimal = MONEY,
    costs: ExecutionCostModel = FREE, apart: str = "0", gas: MarginTerms | None = None,
) -> Book:  # fmt: skip
    """``paper`` is of contracts paid in cash, that deliver nothing. ``apart`` is from the middle
    to the bid. ``gas`` is what gas answers for of what the contracts owe: all of it, unless it
    says."""

    half, data, settlements = D(apart), [], []
    for day, row in prices.items():
        stamp = at("Europe/Amsterdam", day, "17:00")
        for month, price in zip(ALL, row, strict=True):
            if day <= month.last:
                data.append(quote(month.record, stamp, price - half, price + half, 10**6))
            if day == month.last:
                ends = ContractSettlement(month.record.asset_id, price)
                settlements.append(ScheduledSettlement(ends, stamp + 3600))
        nearest = next((n for n, month in enumerate(ALL) if month.last >= day), len(ALL) - 1)
        for place in (STORED, HUB):
            data.append(quote(place, stamp, row[nearest], row[nearest], 10**6))
    months = [month.record for month in ALL]
    if paper:
        months = [replace(m, terms=FutureTerms(SettlementStyle.CASH, None)) for m in months]
    rent = [
        ScheduledDistribution(
            STORED.asset_id, -KEPT, "EUR", at("Europe/Amsterdam", month.first, "06:00"),
            CashFlowKind.FEE, "kept",
        )
        for month in ALL
    ]  # fmt: skip
    return Book(
        [*months, replace(HUB, margin=gas), replace(STORED, margin=gas)], data, cash=money,
        currency="EUR",
        schedule=RunSchedule.of(settlements=settlements, distributions=rent),
        timing=FillTiming.SAME_EVENT, costs=costs, margin=PerPositionMargin(),
        # Nobody deals in gas that is under the ground.
        controls=TradingControls(halts=(TradingHalt(0.0, None, asset_id=STORED.asset_id),)),
    )  # fmt: skip


TOPICS = ("quotes", "timers")


def by_hand(run: RunState, prices: Mapping[date, tuple[Decimal, ...]], *, paper: bool) -> Decimal:
    """What the year's trades come to in euros, each at its price, and on ``paper`` at the last."""

    earned = D(0)
    for month, final in zip(ALL, (prices[m.last][n] for n, m in enumerate(ALL)), strict=True):
        for _, units, price, _ in bought(run, month.record):
            earned += units * month.hours * ((final if paper else D(0)) - price)
    return earned


CURVES = (1, 2, 3, 4, 5, 6)


@functools.cache
def _simply() -> tuple[Mapping[str, float], float]:
    """Twelve equal months, pumps that never slow down, and nothing to pay for them."""

    alike = tuple(Month(m.first, m.record, 730, m.last) for m in ALL)
    return plan(alike, next(iter(curve(1).values())), slower=0.0, pumped=0.0, kept=0.0)


@E.iteration(
    why="What a cavern is worth is the dearest way to fill it and empty it, at prices that can "
    "all be dealt at today. So buy those months and sell those, and wait.",
    changed="A linear programme over twelve equal months, for pumps that always go as fast; and "
    "its contracts, held to the last day of each and paid in cash.",
    remains="A month of gas is not 730 hours, nor is a cavern as quick to fill when it is nearly "
    "full. And the contracts alone have no gas.",
)
def test_1_the_dearest_way_to_fill_it() -> Results:
    volumes, worth = _simply()
    sought = {m.record.symbol: round(volumes[m.record.symbol] / 730) for m in ALL}
    earned = {}
    for seed in CURVES:
        prices = curve(seed)
        run = play(book_of(prices, paper=True), partial(Columns, sought), "quotes")
        earned[seed] = cash(run, "EUR") - MONEY
        assert earned[seed] == by_hand(run, prices, paper=True)
    return {
        "worth on the first day, euros": round(worth),
        "contracts": {name: many for name, many in sought.items() if many},
        "earned by the contracts alone, curve by curve, euros": [round(e) for e in earned.values()],
    }


def by_every_way(prices: Iterable[Decimal], step: int = 1000) -> float:
    """What the cavern is worth by trying every level at every month's end, ``step`` by ``step``."""

    worth = {0: 0.0}
    for n, (month, price) in enumerate(zip(ALL, prices, strict=True)):
        then: dict[int, float] = {}
        keeping = float(KEPT) * (len(ALL) - n)
        for level, so_far in worth.items():
            most = INTO * month.hours * (1 - SLOWER * level / SPACE)
            up = min(int(most // step), (SPACE - level) // step)
            down = min(OUT * month.hours // step, level // step)
            for moved in range(-down * step, up * step + 1, step):
                left = so_far - moved * (float(price) + keeping) - abs(moved) * float(PUMPED)
                if left > then.get(level + moved, -1e18):
                    then[level + moved] = left
        worth = then
    return worth[0]


@E.iteration(
    why="A plan is worth what can be done of it. The hours of a month are the clock's, 745 in "
    "October and 743 in March; a cavern fills more slowly the fuller it is; and its pumps burn.",
    changed="Each month's own hours, a pace that falls with the level, and what it costs to move "
    "gas and to keep it, in the same programme; held to a search of every level at every month's "
    "end; and whole contracts.",
    remains="There is still no gas.",
)
def test_2_what_its_pumps_can_do() -> Results:
    simply, hoped = _simply()
    prices = next(iter(curve(1).values()))
    volumes, worth = plan(ALL, prices)
    searched = by_every_way(prices)
    # The search moves a thousand megawatt-hours at a time, so it finds a little less, never more.
    assert 0 <= worth - searched < 0.01 * worth
    level, left_out = 0.0, 0.0
    for month in ALL:
        wanted = simply[month.record.symbol] / 730 * month.hours
        goes = min(wanted, INTO * month.hours * (1 - SLOWER * level / SPACE), SPACE - level)
        left_out += max(0.0, wanted) - max(0.0, goes)
        level += max(goes, -level)
    sought = in_whole_contracts(volumes, ALL)
    contracts = [
        cash(play(book_of(curve(seed), paper=True), partial(Columns, sought), "quotes"), "EUR")
        for seed in CURVES
    ]
    return {
        "worth on the first day, euros": {"as first planned": round(hoped), "by what it can do":
                                          round(worth), "by trying every level": round(searched)},
        "of the first plan's gas, what would not have gone in, MWh": round(left_out),
        "contracts": {name: many for name, many in sought.items() if many},
        "earned by the contracts alone, curve by curve, euros": [
            round(each - MONEY) for each in contracts
        ],
    }  # fmt: skip


def _levels(run: RunState) -> list[int]:
    """What was in the cavern after each month came and went, in megawatt-hours."""

    moved = [
        sum((units for _, units, _, _ in bought(run, month.record)), D(0)) * month.hours
        for month in ALL
    ]
    return [int(level) for level in accumulate(moved)]


@E.iteration(
    why="The contracts alone earned whatever gas did. What makes the difference between winter "
    "and summer certain is the gas: bought in June, put away, and there to be delivered in "
    "January.",
    changed="Each contract delivers. What was bought is pumped in on the day it comes, what was "
    "sold is pumped out on the day it goes, each at its cost, and the cavern charges rent for "
    "what is in it. What no whole contract fits is sold at the hub at the end.",
    remains="Every price is dealt at, and no one has asked where the money for the contracts is.",
    found=("V45-F70",),
)
def test_3_the_gas_itself() -> Results:
    earned, lowest = [], []
    for seed in CURVES:
        prices = curve(seed)
        run = play(book_of(prices), Operator, *TOPICS)
        levels = _levels(run)
        assert all(0 <= level <= SPACE for level in levels)
        assert held(run, STORED) == held(run, HUB) == 0
        # By hand: each trade at its price, each unit pumped twice, rent at each month's beginning
        # on what is in, and what is left over sold at the hub before the last of them.
        moved = [abs(b - a) for a, b in zip([0, *levels], [*levels, 0], strict=True)]
        ((_, left, last, _),) = bought(run, HUB) or [(0.0, D(0), D(0), D(0))]
        assert -left == levels[-1]
        by_trades = by_hand(run, prices, paper=False) - left * last
        by_trades -= sum(moved) * PUMPED + sum(levels[:-1]) * KEPT
        earned.append(cash(run, "EUR") - MONEY)
        assert earned[-1] == by_trades
        lowest.append(min(point.total_equity for point in points(run)) - MONEY)
    return {
        "earned, curve by curve, euros": [round(each) for each in earned],
        "the account's lowest on the way, against where it began, euros": [
            round(each) for each in lowest
        ],
        "in the cavern at each month's beginning, MWh": levels,
    }


@functools.cache
def crisis() -> Mapping[date, tuple[Decimal, ...]]:
    """The first curve, and every month of it a tenth dearer each week from June to August, and as
    much cheaper each week of the three months after."""

    made = {}
    for day, row in curve(1, rises=True).items():
        fallen = D(1)
        for week in range(13):
            if date(2025, 9, 5) + timedelta(weeks=week) <= day:
                fallen /= D("1.10")
        made[day] = tuple(to_grid(price * fallen, "0.005") for price in row)
    return made


#: From the middle to the bid, and what the exchange and the clearing house take of a contract.
APART = D("0.05")
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("3.60")), NoFee(), NoTax()
)


#: Gas a bank lends nine tenths of the price of, and gas that answers for nothing.
LENT = MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.05"), purchase_on_margin=True)
NOTHING = MarginTerms(MarginBasis.VALUE_RATE, D(0), D(0), haircut=D(1), priority=9)


def _called(run: RunState) -> list[MarginCall]:
    return [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]


@E.iteration(
    why="A cavern of gas sold for the winter cannot lose by gas going up. What it has sold is "
    "charged for every evening all the same, in cash; and the gas is under the ground.",
    changed="A summer in which every month gets a tenth dearer each week, and as much cheaper "
    "each week of the autumn: with a bank that lends on the gas, with none, and with none and "
    "more money to begin with. Each contract is dealt five cents from the middle, and is paid for.",
    remains="The plan of the first day is kept, whatever the curve does after it.",
    found=("V45-F69",),
)
def test_4_hedged_and_out_of_money() -> Results:
    prices = crisis()
    told = {}
    for name, gas, money in (
        ("a bank lends nine tenths on the gas", LENT, MONEY),
        ("nobody lends on it", NOTHING, MONEY),
        ("nobody lends, and two and a half times the money", NOTHING, MONEY * 5 / 2),
    ):
        book = book_of(prices, costs=DEALT, apart=str(APART), gas=gas, money=money)
        run = play(book, partial(Operator, apart=float(APART)), *TOPICS)
        calls = _called(run)
        told[name] = {
            "earned, euros": round(cash(run, "EUR") - money),
            "called for margin": len(calls),
            "first called": str(datetime.fromtimestamp(calls[0].timestamp, ZONE).date())
                            if calls else "never",
            "least cash on the way, euros": round(min(point.cash for point in points(run))),
        }  # fmt: skip
    return {"highest price of a month, euros": float(max(max(r) for r in prices.values())), **told}


@E.iteration(
    why="The cheapest month to buy in January is not the cheapest in March. Whoever holds a "
    "contract on each can change them, and cannot be worse off for having looked.",
    changed="The programme is solved again every four weeks, of what is in the cavern and what is "
    "bought and sold already, and the plan is changed where that pays for the dealing. Held to "
    "the first day's plan over four curves, and one of them through every driver.",
    remains="What the next change will be worth is not counted before it is made.",
    found=("V45-F71",),
)
def test_5_changing_ones_mind() -> Results:
    kept: list[Decimal] = []
    changed: list[Decimal] = []
    often = []
    for seed in CURVES[:4]:
        book = book_of(curve(seed), costs=DEALT, apart=str(APART), gas=LENT)
        for every, into in ((None, kept), (4, changed)):
            go = play_everywhere if every and seed == CURVES[0] else play
            run = go(book, partial(Operator, every=every, apart=float(APART) + 0.005), *TOPICS)
            into.append(cash(run, "EUR") - MONEY)
        often.append(len(run.pipeline.fills))
    gained = [float(b - a) for a, b in zip(kept, changed, strict=True)]
    assert min(gained) > 0
    return {
        "the first day's plan, curve by curve, euros": [round(each) for each in kept],
        "planned again every four weeks, euros": [round(each) for each in changed],
        "gained by it on average, euros": round(sum(gained) / len(gained)),
        "trades": often,
    }
