"""S45-32: one strategy says what kind of market it is, one divides the money, and three trade."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from typing import Any

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import BacktestEngine
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    FixedHalfSpread,
    NoFee,
    NoImpact,
    NoSlippage,
    NoTax,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.runtime import OnFailure
from alphalab.runtime.run import RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import StrategyProtocol
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    Book,
    D,
    Draw,
    at,
    backtest,
    bar,
    every_driver,
    held,
    hours,
    instance,
    points,
    sessions,
    share,
)
from tests.regression.v4_2_1_workloads import Inputs

E = Experiment(
    32,
    "One strategy says what kind of market it is, one divides the money, and three trade",
    hypothesis="Shares go on as they were while the market is quiet, and turn back when it is not. "
    "A strategy that follows them and one that goes against them are each right in a different "
    "market. So give the money to the one whose market it is.",
    rationale="In a quiet market news is taken in slowly. In a loud one people sell what they have "
    "to, and buy it back.",
    markets=("South Africa", "New Zealand", "Brazil"),
    instruments="Three funds, one on each market's shares, dealt in dollars, and one of bonds.",
    data="Simulated: two years of closes. The market is quiet for months and loud for weeks; "
    "quiet, each fund goes on for a fifth of what it did the day before, and loud, turns back by a "
    "third, at nearly three times the size.",
    conventions=(),
    construction="What kind it is, from the size of what the funds did, by a filter of two states. "
    "The money between the three by how likely each is. Each as its own rule says, with what it "
    "was given.",
    execution="At the next day's open, in one account, in which what one sells another may buy.",
    risk_and_accounting="What each strategy holds is its own, though the account holds the "
    "difference. None may commit more than it was given that day. Seven tenths of a "
    "holding is lent on.",
    limitations="There are two kinds of market because two were drawn.",
)

CLOSE = hours("XSYN", "America/New_York", ("09:30", "16:00"))
#: A holding is lent on, so what is bought need not wait for what is sold to be paid for.
LENT = MarginTerms(MarginBasis.VALUE_RATE, D("0.3"), D("0.2"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip
FUNDS = tuple(share(name, venue="XSYN", margin=LENT) for name in ("JOBURG", "AUCKLAND", "SAOPAULO"))
BONDS = share("BONDS", venue="XSYN", margin=LENT)
MONEY = D(3_000_000)
DAYS, FIRST = 504, 120
#: The states' daily deviations, and what of yesterday goes on into today.
QUIET, LOUD = (0.008, 0.20), (0.022, -0.35)


@dataclass(frozen=True, slots=True)
class World:
    bars: tuple[Any, ...]
    loud: tuple[bool, ...]


@functools.cache
def world(seed: int = 32) -> World:
    draw, loud, bars, kinds = Draw(seed), False, [], []
    price = {record.symbol: 100.0 for record in (*FUNDS, BONDS)}
    last = dict.fromkeys(price, 0.0)
    for day in sessions(CLOSE, "2024-01-02", DAYS):
        if draw.chance(0.04 if loud else 0.012):
            loud = not loud
        kinds.append(loud)
        size, goes_on = LOUD if loud else QUIET
        together = draw.normal(0.5 * size)
        for record in (*FUNDS, BONDS):
            name, before = record.symbol, price[record.symbol]
            if record is BONDS:
                move = (0.0004 if loud else 0.0001) + draw.normal(0.003)
            else:
                drift = -0.0008 if loud else 0.0005
                move = drift + goes_on * last[name] + together + draw.normal(0.85 * size)
            last[name], price[name] = move, before * (1 + move)
            bars.append(bar(record, at("America/New_York", day, "16:00"), round(price[name], 2),
                            opens=round(before, 2)))  # fmt: skip
    return World(tuple(bars), tuple(kinds))


# -- what kind of market it is --------------------------------------------------------


def _likely(size: float, seen: Sequence[float]) -> float:
    """How likely the funds' moves are of a market of this ``size``, but for what is the same of
    any."""

    return math.exp(-0.5 * sum((x / size) ** 2 for x in seen)) / size ** len(seen)


#: How often a quiet market turns loud in a day, and a loud one quiet: what the strategy takes them
#: to be, and not quite what they are.
TURNS, CALMS = 0.02, 0.05


def told_by(chance: float, seen: Sequence[float]) -> float:
    """The chance that it is loud today, of what it was thought yesterday and what was seen."""

    before = chance * (1 - CALMS) + (1 - chance) * TURNS
    loud, quiet = before * _likely(0.022, seen), (1 - before) * _likely(0.009, seen)
    return loud / (loud + quiet)


class Says(KeepsState):
    """Publishes how likely it is that the market is loud, each day.

    ``knows`` is what it is told by somebody who has read the whole of the two years, day by day.
    """

    KEEPS = ("chance", "closes", "day", "said")

    def __init__(self, knows: tuple[float, ...] | None = None) -> None:
        self.knows = knows
        self.chance, self.day = 0.2, 0
        self.closes: dict[str, Decimal] = {}
        self.said: list[float] = []

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        closes = {fund.asset_id: context.market.price(fund.asset_id) for fund in FUNDS}
        if self.closes:
            moves = [float(closes[name] / self.closes[name]) - 1 for name in closes]
            self.chance = told_by(self.chance, moves)
        self.closes = closes
        chance = self.chance if self.knows is None else self.knows[self.day]
        self.day += 1
        self.said.append(round(chance, 4))
        return (Intent("SAYS", "loud", D(repr(round(chance, 4))), timestamp=event.timestamp,
                       kind=IntentKind.PUBLISH),)  # fmt: skip


class Divides(KeepsState):
    """Gives each strategy its part of the money, by how likely the market is loud.

    Args:
        moves: The least change of a strategy's part worth moving money for.
    """

    KEEPS = ("given",)

    def __init__(self, moves: float = 0.0) -> None:
        self.moves = moves
        self.given: dict[str, float] = {}

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        loud = float(event.record.value)
        parts = {"FOLLOWS": 1 - loud, "TURNS": 0.5 * loud, "WAITS": 0.5 * loud}
        now, asked = event.record.published_at, []
        for name, part in parts.items():
            if name not in self.given or abs(part - self.given[name]) > self.moves:
                self.given[name] = part
                amount = D(repr(round(part, 4))) * MONEY
                asked.append(Intent("DIVIDES", name, amount, timestamp=now,
                                    kind=IntentKind.CAPITAL))  # fmt: skip
        return asked


class Sleeve(KeepsState):
    """Holds each fund by what it did yesterday: with it, or against it; or bonds alone."""

    KEEPS = ("closes", "days")

    def __init__(self, name: str) -> None:
        self.name, self.days = name, 0
        self.closes: dict[str, Decimal] = {}

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self.days += 1
        now = event.timestamp
        if self.name == "WAITS":
            return (self._weight(BONDS.asset_id, 0.95, now),) if self.days >= FIRST else ()
        closes = {fund.asset_id: context.market.price(fund.asset_id) for fund in FUNDS}
        before, self.closes = self.closes, closes
        if self.days < FIRST:
            return ()
        moves = {name: float(closes[name] / before[name]) - 1 for name in closes}
        whole = sum(map(abs, moves.values())) or 1.0
        sign = 0.95 if self.name == "FOLLOWS" else -0.95
        return [self._weight(name, sign * move / whole, now) for name, move in moves.items()]

    def _weight(self, asset: str, weight: float, now: float) -> Intent:
        return Intent(self.name, asset, D(repr(round(weight, 4))), timestamp=now,
                      kind=IntentKind.TARGET_WEIGHT)  # fmt: skip


SLEEVES = ("FOLLOWS", "TURNS", "WAITS")
TOPICS = ("slices", "observations:loud")
COSTS = ExecutionCostModel(
    FixedHalfSpread(D("0.02")), NoSlippage(), NoImpact(), PercentageCommission(D("0.0002")),
    NoFee(), NoTax(),
)  # fmt: skip


#: Who divides the money, and that each is held to what it was given.
HELD_TO_IT: Mapping[str, Any] = {"allocator": "DIVIDES", "enforce_strategy_budgets": True}


def book_of(seen: World, *, costs: ExecutionCostModel = FREE, capital: Mapping[str, Decimal],
            divided: bool = False, on_failure: OnFailure = OnFailure.LEAVE,
            reports: bool = False) -> Book:  # fmt: skip
    """``divided`` holds each strategy to what the one that divides the money gave it."""

    return Book(
        [*FUNDS, BONDS], seen.bars, cash=MONEY, costs=costs, capital=capital,
        timing=FillTiming.NEXT_OPEN, margin=PerPositionMargin(),
        pipeline={"on_failure": on_failure, "keep_results": True,
                  **(HELD_TO_IT if divided else {})},
        run={"compile_analytics": reports},
    )  # fmt: skip


def alone(name: str, seen: World, **book: Any) -> RunState:
    """One of the three with all of the money."""

    made = book_of(seen, capital={name: MONEY}, **book)
    return backtest(made.inputs(lambda: {name: Sleeve(name)}, topics=("slices",)))


def together(
    seen: World, *, knows: tuple[float, ...] | None = None, moves: float = 0.0,
    divides: Callable[[], StrategyProtocol] | None = None, sleeve: type[Sleeve] = Sleeve,
    go: Callable[[Any], RunState] = backtest, **book: Any,
) -> RunState:  # fmt: skip
    def make() -> Mapping[str, StrategyProtocol]:
        first = Divides(moves) if divides is None else divides()
        return {"SAYS": Says(knows), "DIVIDES": first, **{n: sleeve(n) for n in SLEEVES}}

    capital = {"SAYS": D(0), "DIVIDES": D(0), "FOLLOWS": MONEY, "TURNS": D(0), "WAITS": D(0)}
    return go(book_of(seen, capital=capital, divided=True, **book).inputs(make, topics=TOPICS))


def _told(run: RunState) -> dict[str, float]:
    """What it earned in a year, its deviation and the furthest it fell, in hundredths."""

    worth = [float(point.total_equity) for point in points(run)][FIRST:]
    moves = [b / a - 1 for a, b in pairwise(worth)]
    mean = sum(moves) / len(moves)
    wide = math.sqrt(sum((move - mean) ** 2 for move in moves) / len(moves))
    top, fell = worth[0], 0.0
    for value in worth:
        top = max(top, value)
        fell = min(fell, value / top - 1)
    return {"a year": round(25_200 * mean, 1), "deviation": round(100 * wide * math.sqrt(252), 1),
            "fell": round(100 * fell, 1)}  # fmt: skip


SEEDS = (32, 33, 34)


def _by_hand(name: str, seen: World) -> float:
    """What one of the three makes with all of the money, worked out from the bars."""

    records = (*FUNDS, BONDS)
    days = [seen.bars[n : n + len(records)] for n in range(0, len(seen.bars), len(records))]
    opens = [{bar.asset_id: float(bar.open) for bar in day} for day in days]
    closes = [{bar.asset_id: float(bar.close) for bar in day} for day in days]
    held: dict[str, float] = {}
    made = 0.0
    for day in range(FIRST - 1, DAYS):
        # From its own open to the next, or to the last close.
        until = opens[day + 1] if day + 1 < DAYS else closes[day]
        made += sum(units * (until[each] - opens[day][each]) for each, units in held.items())
        if name == "WAITS":
            weights = {BONDS.asset_id: 0.95}
        else:
            moves = {
                fund.asset_id: closes[day][fund.asset_id] / closes[day - 1][fund.asset_id] - 1
                for fund in FUNDS
            }
            sign = (0.95 if name == "FOLLOWS" else -0.95) / sum(map(abs, moves.values()))
            weights = {each: round(sign * move, 4) for each, move in moves.items()}
        held = {each: weight * float(MONEY) / closes[day][each] for each, weight in weights.items()}
    return made


@E.iteration(
    why="Each of the two years' days was quiet or loud, and which it was is plain when the two "
    "years are over. Give the money each day to the strategy whose day it is.",
    changed="Three strategies that trade, each alone with all the money; and the five together, "
    "told each day what kind of day the next would be.",
    remains="On the day, nobody knows what kind the next one is.",
    found=("V45-F84",),
)
def test_1_whose_day_it_was() -> Results:
    table = {}
    for name in SLEEVES:
        runs = [alone(name, world(seed)) for seed in SEEDS]
        table[name.lower()] = [_told(run) for run in runs]
        gained = points(runs[0])[-1].total_equity - MONEY
        assert abs(float(gained) - _by_hand(name, world(SEEDS[0]))) < 1
    after = [tuple(float(loud) for loud in (*world(seed).loud[1:], False)) for seed in SEEDS]
    table["divided by the next day's kind"] = [
        _told(together(world(seed), knows=knows)) for seed, knows in zip(SEEDS, after, strict=True)
    ]
    return {"in three histories, hundredths": table,
            "loud days": [sum(world(seed).loud) for seed in SEEDS]}  # fmt: skip


@E.iteration(
    why="What is known on a day is how far the funds have gone by then, and a loud day looks "
    "like a quiet one now and then.",
    changed="The chance that it is loud, by a filter that reads each day once and never looks "
    "back; published to the others, and the money divided by it, for the next day.",
    remains="Each was dealt with as if dealing were free.",
)
def test_2_what_is_known_on_the_day() -> Results:
    told, right, late = [], [], []
    for seed in SEEDS:
        seen = world(seed)
        run = together(seen)
        told.append(_told(run))
        said = instance(run, "SAYS").said
        agreed = sum((c > 0.5) == loud for c, loud in zip(said, seen.loud, strict=True))
        right.append(round(agreed / DAYS, 3))
        # The days it took to say a loud spell had begun, on average.
        waits = []
        for n, loud in enumerate(seen.loud):
            if loud and not seen.loud[n - 1]:
                waits.append(next((k for k, c in enumerate(said[n:]) if c > 0.5), 0))
        late.append(round(sum(waits) / len(waits), 1))
    return {"in three histories, hundredths": told, "of days it was right": right,
            "days late to a loud spell": late}  # fmt: skip


def _by_strategy(run: RunState) -> dict[str, int]:
    """What each has made, in dollars, which comes to what the account has."""

    results = RunEngine.strategy_results(run)
    assert results is not None
    made = {each.strategy_id: each.made or D(0) for each in results if each.strategy_id in SLEEVES}
    assert abs(sum(made.values(), D(0)) - (points(run)[-1].total_equity - MONEY)) < 1
    return {name: round(made[name]) for name in SLEEVES}


@E.iteration(
    why="One follows what another goes against, so they sell each other the same fund. Only the "
    "difference has to be dealt, and only that is charged for. But then the account's books say "
    "nothing of either of them.",
    changed="Two cents and a fiftieth of a per cent on what is dealt; each strategy held to what "
    "it was given; what each has made kept beside the account's own books; and what the five "
    "ask for set against what is dealt.",
    remains="The money moves every day, by however little.",
    found=("V45-F80", "V45-F81", "V45-F82", "V45-F83"),
)
def test_3_only_the_difference_is_dealt() -> Results:
    told, asked, dealt, made, said = [], 0.0, 0.0, [], []
    for seed in SEEDS:
        run = together(world(seed), costs=COSTS, reports=True)
        told.append(_told(run))
        made.append(_by_strategy(run))
        for order in run.pipeline.allocation.history:
            dealt += float(order.quantity * order.price)
            asked += float(sum(abs(each.quantity) for each in order.contributions) * order.price)
        # What the five hold of each fund adds up to what the account holds of it.
        for record in (*FUNDS, BONDS):
            shares = AllocationEngine.shares_of(run.pipeline.allocation, record.asset_id)
            assert sum((part for _, part in shares), D(0)) == held(run, record)
        report = RunEngine.report(run)
        assert report is not None
        whose = report.attribution.pnl_by_strategy
        said.append({name: round(whose.get(name, D(0))) for name in SLEEVES})
    return {
        "in three histories, hundredths": told,
        "asked for by the strategies, millions of dollars": round(asked / 1e6, 1),
        "dealt, millions of dollars": round(dealt / 1e6, 1),
        "what each has made, dollars": made,
        "what the account realized on each one's orders": said,
    }


class Fails(Sleeve):
    """As the other, and stops working on a day in the second year."""

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.name == "FOLLOWS" and self.days == 380:
            raise ZeroDivisionError("the two of them were the same")
        return super().on_slice(context, event)


@E.iteration(
    why="Moving the money each day for a hundredth of a chance is dealing for nothing. And one of "
    "five programs will stop one day, with whatever it holds, and nobody else may sell it.",
    changed="Money moved only for a tenth of the whole or more; and, in the same account, the one "
    "that follows failing in the middle of the second year, its holdings left and closed.",
    remains="What was given to the one that failed stays its own, until the money is divided "
    "again.",
    found=("V45-F79",),
)
def test_4_one_of_them_stops() -> Results:
    table: dict[str, object] = {}
    for moves in (0.10, 0.30):
        runs = [together(world(seed), costs=COSTS, moves=moves) for seed in SEEDS]
        table[f"moved for {moves:.0%}"] = {
            "a year, in three histories": [_told(run)["a year"] for run in runs],
            "fills": sum(len(run.pipeline.fills) for run in runs),
        }
    for policy in OnFailure:
        stopped = []
        for seed in SEEDS[:2]:
            run = together(world(seed), costs=COSTS, moves=0.10, sleeve=Fails, on_failure=policy,
                           go=_going_on)  # fmt: skip
            (failure,) = run.strategy_failures
            assert failure.strategy_id == "FOLLOWS"
            left = [
                dict(AllocationEngine.shares_of(run.pipeline.allocation, fund.asset_id))
                .get("FOLLOWS", D(0)) for fund in FUNDS
            ]  # fmt: skip
            assert policy is OnFailure.LEAVE or not any(left)
            stopped.append({"deviation": _told(run)["deviation"],
                            "it made, dollars": _by_strategy(run)["FOLLOWS"],
                            "it holds at the end": [round(part) for part in left]})  # fmt: skip
        table[f"one fails, and what it holds is {policy.value}"] = stopped
    return table


def _going_on(inputs: Inputs) -> RunState:
    """The backtest of a book one of whose strategies is meant to fail."""

    return BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip


class DividesByResults(KeepsState):
    """Gives half the money to whichever has made most in three months, and the rest to the rest."""

    KEEPS = ("days", "made")

    def __init__(self) -> None:
        self.days = 0
        self.made: list[dict[str, float]] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.days += 1
        now = {name: float(context.results.of(name)) for name in SLEEVES}
        self.made = [*self.made[-63:], now]
        if self.days != 1 and (self.days < FIRST or self.days % 21):
            return ()
        best = max(SLEEVES, key=lambda name: now[name] - self.made[0][name])
        return [
            Intent("DIVIDES", name, MONEY * (D("0.5") if name == best else D("0.25")),
                   timestamp=event.record.published_at, kind=IntentKind.CAPITAL)
            for name in sorted(SLEEVES, key=lambda name: name == best)
        ]  # fmt: skip


@E.iteration(
    why="Three histories are three. Money is as often divided by what each has made lately. And "
    "five strategies that wait on each other's word have to say it in the same order whoever "
    "runs them, and after a stop.",
    changed="Three more histories, the money divided by what is known, by a part fixed for the two "
    "years, and by what each has made; and one of them through every driver, paused between what "
    "one says and another hears.",
    remains="A market with three moods, or whose moods have no names.",
)
def test_5_whoever_runs_them() -> Results:
    seeds = (35, 36, 37)
    always = tuple(0.3 for _ in range(DAYS))
    table = {
        "by what is known": [together(world(n), costs=COSTS, moves=0.10) for n in seeds],
        "three tenths for loud days, always": [
            together(world(n), knows=always, costs=COSTS, moves=0.10) for n in seeds
        ],
        "by what each has made": [
            together(world(n), divides=DividesByResults, costs=COSTS) for n in seeds
        ],
    }
    seen = world(39)
    short = World(seen.bars[: 4 * 180], seen.loud[:180])
    run = together(short, costs=COSTS, moves=0.10, go=every_driver)
    return {
        "a year, in three histories": {
            how: [_told(each)["a year"] for each in runs] for how, runs in table.items()
        },
        "through every driver, sixty days, dollars": _by_strategy(run),
    }
