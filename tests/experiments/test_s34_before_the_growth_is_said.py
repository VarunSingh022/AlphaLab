"""S45-34: what an economy grew by, worked out from what is already out, before it is said."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Final

from alphalab.backtesting import RunSchedule
from alphalab.common.linalg import least_squares
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, Side
from alphalab.econometrics import LinearGaussianModel, kalman_filter
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
)
from alphalab.execution.policy import FillTiming, SharedLiquidityCap
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FutureTerms
from alphalab.options.expiration import SettlementStyle
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bar,
    hours,
    instance,
    known,
    play,
    play_everywhere,
    points,
    to_grid,
)

E = Experiment(
    34,
    "What an economy grew by, worked out before it is said",
    hypothesis="What a quarter's growth was is mostly told by what is out before it: what was "
    "sold abroad in each month's first twenty days, in the whole of it, and what was made. "
    "Forecasters are slow to take it in, and bonds fall when growth is more than they said.",
    rationale="Each figure comes on its own day, for its own month, and some are corrected. Put "
    "together as they come, they say more than the last of them does.",
    markets=("South Korea",),
    instruments="The exchange's future on a bond of ten years, a million won a point, one of each "
    "quarter's.",
    data="Simulated: ten years of months whose growth nobody sees, three figures of each with "
    "errors of their own, one of them corrected a month later, and what forecasters say. The "
    "bond gaps on the day by what was not expected.",
    conventions=("M53", "M54", "M55"),
    construction="A filter of the month's growth, given each figure when it is out and nothing "
    "for one that is not. Short of bonds where it says more than the forecasters, and long where "
    "less.",
    execution="In at the closing auction the day before, and out at the opening one, three "
    "quarters of an hour after the figure.",
    risk_and_accounting="Nothing is held but over the one night.",
    limitations="What growth is and how it shows do not change in the ten years.",
)

SEOUL = "Asia/Seoul"
KRX = hours("XKRX", SEOUL, ("08:45", "15:45"))
FIRST, MONTHS = date(2016, 1, 1), 120
#: What is learned from, and the first quarter that is traded.
LEARNED = 16
MONEY = D(2_000_000_000)


def month_of(n: int) -> date:
    return date(FIRST.year + n // 12, n % 12 + 1, 1)


def weekday(day: date, step: int = 1) -> date:
    """``day``, or the nearest working day after it, or before for a ``step`` of less."""

    while day.weekday() >= 5:
        day += timedelta(days=step)
    return day


def working(day: date, count: int) -> date:
    """The working day ``count`` from ``day``."""

    for _ in range(abs(count)):
        day = weekday(day + timedelta(days=1 if count > 0 else -1), 1 if count > 0 else -1)
    return day


def release(quarter: int) -> date:
    """The day the quarter's growth is said: the fourth Thursday of the month after it."""

    first = month_of(3 * quarter + 3)
    return first + timedelta(days=(3 - first.weekday()) % 7 + 21)


@dataclass(frozen=True, slots=True)
class Economy:
    """What was so, what was said of it and when, and what forecasters made of each quarter."""

    growth: tuple[float, ...]
    figures: Mapping[str, tuple[float, ...]]
    said: tuple[float, ...]
    forecast: tuple[float, ...]


#: Each figure: how it goes with a month's growth, and its error.
FIGURES: Final = {"early": (1.0, 0.45), "exports": (1.0, 0.25), "output": (0.8, 0.12)}
USUAL, GOES_ON, MOVES = 0.6, 0.7, 0.35


@functools.cache
def economy(seed: int = 34) -> Economy:
    draw, growth, now = Draw(seed), [], 0.0
    for _ in range(MONTHS):
        now = GOES_ON * now + draw.normal(MOVES)
        growth.append(now)
    figures = {
        name: tuple(a * month + draw.normal(error) for month in growth)
        for name, (a, error) in FIGURES.items()
    }
    # What is made is counted twice: roughly at first, and a month later again.
    figures["output at first"] = tuple(value + draw.normal(0.4) for value in figures["output"])
    quarters = [sum(growth[3 * q : 3 * q + 3]) / 3 for q in range(MONTHS // 3)]
    said = tuple(round(USUAL + each + draw.normal(0.08), 2) for each in quarters)
    forecast = tuple(round(USUAL + 0.5 * each + draw.normal(0.12), 2) for each in quarters)
    return Economy(tuple(growth), figures, said, forecast)


def out(name: str, month: int) -> date:
    """The day a month's figure is out."""

    first, after = month_of(month), month_of(month + 1)
    if name == "early":
        return weekday(first + timedelta(days=20))
    if name == "exports":
        return weekday(after)
    last = month_of(month + (2 if name == "output at first" else 3)) - timedelta(days=1)
    return weekday(last, -1)


# -- what is learned of them -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Learned:
    """How each figure goes with the month's growth, and the errors of each."""

    goes_on: float
    moves: float
    figures: Mapping[str, tuple[float, float]]
    quarter: tuple[float, float, float]


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _line(said: Sequence[float], of: Sequence[float]) -> tuple[float, float, float]:
    """Where a straight line of ``said`` on ``of`` begins, how it goes, and the variance it
    leaves."""

    fit = least_squares([(1.0, each) for each in of], said, 1e8)
    begins, goes = fit.coefficients
    left = sum((y - begins - goes * x) ** 2 for x, y in zip(of, said, strict=True))
    return begins, goes, left / (len(said) - 2)


def learn(seen: Economy, quarters: int = LEARNED) -> Learned:
    """From the first ``quarters``: a month's growth is what was made in it, counted again.

    Every other figure is a line on that, and so is a quarter's growth on its three months.
    """

    months = 3 * quarters
    made = seen.figures["output"][:months]
    _, goes_on, moves = _line(made[1:], made[:-1])
    figures = {
        name: _line(seen.figures[name][:months], made)[1:]
        for name in ("early", "exports", "output at first")
    }
    mean = [_mean(made[3 * q : 3 * q + 3]) for q in range(quarters)]
    return Learned(
        goes_on, moves, {**figures, "output": (1.0, 1e-4)}, _line(seen.said[:quarters], mean)
    )


NAMES = ("early", "exports", "output at first", "output", "growth")


def nowcast(
    told: Mapping[tuple[str, int], float], learned: Learned, quarter: int
) -> tuple[float, float]:
    """What a quarter's growth will be said to be, and the variance of that.

    The state is a month's growth and the three before it, so that a quarter over is still in it
    a month later. What is not out yet is not observed.
    """

    last = max([3 * quarter + 2, *(month for _, month in told)])
    start = max(0, last - 35)
    usual, slope, error = learned.quarter
    variance = learned.moves / (1 - learned.goes_on**2)
    size = range(4)
    model = LinearGaussianModel(
        transition=((learned.goes_on, 0.0, 0.0, 0.0), *(
            tuple(float(j == i) for j in size) for i in range(3)
        )),
        transition_covariance=tuple(
            tuple(learned.moves if i == j == 0 else 0.0 for j in size) for i in size
        ),
        observation_covariance=tuple(
            tuple(
                0.0 if i != j else error if name == "growth" else learned.figures[name][1]
                for j in range(len(NAMES))
            )
            for i, name in enumerate(NAMES)
        ),
        initial_mean=(0.0,) * 4,
        initial_covariance=tuple(
            tuple(variance * learned.goes_on ** abs(i - j) for j in size) for i in size
        ),
    )  # fmt: skip
    rows = tuple(
        (slope / 3,) * 3 + (0.0,) if name == "growth" else (learned.figures[name][0], 0.0, 0.0, 0.0)
        for name in NAMES
    )
    seen: list[tuple[float | None, ...]] = []
    for month in range(start, last + 1):
        held = {name: told.get((name, month)) for name in NAMES}
        if held["output"] is not None:
            held["output at first"] = None  # it is counted again, and not twice
        if held["growth"] is not None:
            held["growth"] -= usual
        seen.append(tuple(held[name] for name in NAMES))
    done = kalman_filter(model, seen, [rows] * len(seen))
    back = last - (3 * quarter + 2)
    of = tuple(slope / 3 if back <= place < back + 3 else 0.0 for place in size)
    mean, spread = done.filtered_means[-1], done.filtered_covariances[-1]
    told_of = sum(a * b for a, b in zip(of, mean, strict=True))
    unsure = sum(of[i] * spread[i][j] * of[j] for i in size for j in size)
    return usual + told_of, unsure + error


def finals(seen: Economy) -> dict[int, float]:
    """Each later quarter's growth by the figures as they stand today, on a straight line."""

    quarters = MONTHS // 3
    rows = [
        (1.0, *(_mean(seen.figures[name][3 * q : 3 * q + 3]) for name in FIGURES))
        for q in range(quarters)
    ]
    line = least_squares(rows[:LEARNED], seen.said[:LEARNED], 1e8).coefficients
    return {
        q: sum(a * b for a, b in zip(line, rows[q], strict=True)) for q in range(LEARNED, quarters)
    }


def as_of(seen: Economy, day: date) -> dict[tuple[str, int], float]:
    """Every figure out by the end of ``day``."""

    told = {
        (name, month): held[month] for name, held in seen.figures.items()
        for month in range(MONTHS) if out(name, month) <= day
    }  # fmt: skip
    told |= {("growth", 3 * q + 2): value for q, value in enumerate(seen.said) if release(q) <= day}
    return told


# -- trading it --------------------------------------------------------------------

#: What is posted for one contract, and the least it may fall to: taken, and not the exchange's.
POSTED = MarginTerms(MarginBasis.PER_CONTRACT, D(3_000_000), D(2_000_000))


@functools.cache
def contract(quarter: int) -> InstrumentRecord:
    """The future trading when ``quarter``'s growth is said: the next to end, on a third Tuesday."""

    ends = month_of(3 * quarter + 5)
    last = ends + timedelta(days=(1 - ends.weekday()) % 7 + 14)
    return InstrumentRecord(
        f"KTB10F{ends:%y%m}", AssetType.FUTURE, "XKRX", "KRW",
        economics=InstrumentEconomics(D(1_000_000), SettlementModel.FUTURES_VARIATION),
        last_trade_at=at(SEOUL, last, "11:30"), terms=FutureTerms(SettlementStyle.CASH, None),
        margin=POSTED,
    )  # fmt: skip


QUARTERS = range(LEARNED, MONTHS // 3)
OF = {contract(q).asset_id: q for q in QUARTERS}


@dataclass(frozen=True, slots=True)
class Day:
    opens: Decimal
    closes: Decimal


#: The quarters whose growth is said a week late: none.
ON_TIME: Final = frozenset[int]()


def said_day(quarter: int, late: frozenset[int] = ON_TIME) -> date:
    return working(release(quarter), 5 if quarter in late else 0)


@functools.cache
def market(seed: int = 34, late: frozenset[int] = ON_TIME) -> dict[int, dict[date, Day]]:
    """Each contract's days about its release: the bond gaps by what nobody had forecast."""

    seen, draw = economy(seed), Draw(seed + 1000)
    made = {}
    for q in QUARTERS:
        price, days = 110.0 + draw.normal(2.0), {}
        for n in range(-8, 8 if q in late else 3):
            day = working(release(q), n)
            gap = draw.normal(0.10)
            if day == said_day(q, late):
                gap -= 1.5 * (seen.said[q] - seen.forecast[q])
            opens = to_grid(price + gap)
            closes = to_grid(float(opens) + draw.normal(0.25))
            days[day], price = Day(opens, closes), float(closes)
        made[q] = days
    return made


def told(seed: int = 34, late: frozenset[int] = ON_TIME) -> tuple[Any, ...]:
    """Every figure as it was out, the forecasters' five days before, and the day it is said.

    That a figure will be a week late is told the evening before it was due.
    """

    seen, rows = economy(seed), []
    for name, held in seen.figures.items():
        metric = "output" if name.startswith("output") else name
        for month, value in enumerate(held):
            rows.append(("KOREA", metric, D(repr(round(value, 4))), _stamp(month),
                         at(SEOUL, out(name, month), "09:00")))  # fmt: skip
    for q, value in enumerate(seen.said):
        rows.append(("KOREA", "growth", D(repr(value)), _stamp(3 * q + 2),
                     at(SEOUL, said_day(q, late), "08:00")))  # fmt: skip
        rows.append(("KOREA", "forecast", D(repr(seen.forecast[q])), _stamp(3 * q + 2),
                     at(SEOUL, working(release(q), -5), "09:00")))  # fmt: skip
        rows.append(("KOREA", "due", D(release(q).toordinal()), _stamp(3 * q + 2),
                     at(SEOUL, working(release(q), -20), "09:00")))  # fmt: skip
        if q in late:
            rows.append(("KOREA", "due", D(said_day(q, late).toordinal()), _stamp(3 * q + 2),
                         at(SEOUL, working(release(q), -1), "17:00")))  # fmt: skip
    # What is corrected is said again of the same month, later.
    rows.sort(key=lambda row: row[4])
    return known("korea", rows)


def _stamp(month: int) -> float:
    return at(SEOUL, month_of(month), "00:00")


class _Overnight(KeepsState):
    """In at the close the day before growth is said, and out at the next morning's open."""

    def units(self, context: Any, quarter: int) -> Decimal:
        """How many contracts to hold over the night before ``quarter``'s growth is said."""

        raise NotImplementedError

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.bar.asset_id, event.bar.timestamp
        quarter, today = OF[one], KRX.local_datetime(now).date()
        held = context.holdings.quantity(one)
        if held:
            return (Intent(IDEA, one, -held, terms=OrderTerms.at_open(), timestamp=now),)
        if working(today, 2) != self.said_on(quarter):
            return ()
        units = self.units(context, quarter)
        if not units:
            return ()
        return (Intent(IDEA, one, units, terms=OrderTerms.at_close(), timestamp=now),)

    def said_on(self, quarter: int) -> date:
        return release(quarter)


class Plays(_Overnight):
    """Short one contract where what was worked out beforehand is above the forecast, or long."""

    KEEPS = ()

    def __init__(self, above: Mapping[int, float]) -> None:
        self.above = above

    def units(self, context: Any, quarter: int) -> Decimal:
        return D(-1) if self.above[quarter] > 0 else D(1)


class Works(_Overnight):
    """Takes each figure as it is told of it, and works growth out from them the night before.

    Args:
        learned: What was learned of the figures before.
        size_of: How many contracts to sell for so much more than the forecast, and how unsure.
        heeds: Goes by the day it was last told a figure is due, and not by the calendar's.
    """

    KEEPS = ("due", "figures", "forecast", "worked")

    def __init__(
        self, learned: Learned, size_of: Callable[[float, float], int], *, heeds: bool = False
    ) -> None:
        self.learned, self.size_of, self.heeds = learned, size_of, heeds
        self.due: dict[int, int] = {}
        self.figures: dict[tuple[str, int], float] = {}
        self.forecast: dict[int, float] = {}
        #: By quarter: what it worked out, and how unsure it was.
        self.worked: dict[int, tuple[float, float]] = {}

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        record = event.record
        day = KRX.local_datetime(record.stamp.observed_at).date()
        month = (day.year - FIRST.year) * 12 + day.month - 1
        value, name = float(record.value), record.metric
        if name == "forecast":
            self.forecast[month // 3] = value
        elif name == "due":
            self.due[month // 3] = int(value)
        elif name == "output":
            self.figures["output" if record.revision else "output at first", month] = value
        else:
            self.figures[name, month] = value
        return ()

    def said_on(self, quarter: int) -> date:
        return date.fromordinal(self.due[quarter]) if self.heeds else release(quarter)

    def units(self, context: Any, quarter: int) -> Decimal:
        said, variance = nowcast(self.figures, self.learned, quarter)
        self.worked[quarter] = said, math.sqrt(variance)
        return D(-self.size_of(said - self.forecast[quarter], math.sqrt(variance)))


def one_each(above: float, unsure: float) -> int:
    return 1 if above > 0 else -1


def book_of(
    seed: int = 34, *, volume: int = 10**6, late: frozenset[int] = ON_TIME, **more: Any
) -> Book:
    bars = [
        bar(contract(q), at(SEOUL, day, "15:45"), held.closes, opens=held.opens, volume=volume)
        for q, days in market(seed, late).items() for day, held in days.items()
    ]  # fmt: skip
    return Book(
        [contract(q) for q in QUARTERS], bars, cash=MONEY, currency="KRW", whole=True,
        schedule=RunSchedule.of(observations=told(seed, late)), timing=FillTiming.NEXT_OPEN,
        calendars=VenueCalendars({"XKRX": KRX}), margin=PerPositionMargin(), **more,
    )  # fmt: skip


TOPICS = ("bars", "observations")


def _by_hand(units: Mapping[int, int], seed: int = 34) -> int:
    """What so many contracts of each quarter made, close to open, in won."""

    made = D(0)
    for q, held in units.items():
        days = market(seed)[q]
        night = days[release(q)].opens - days[working(release(q), -1)].closes
        made += held * night * 1_000_000
    return round(made)


def _earned(run: RunState) -> int:
    return round(points(run)[-1].total_equity - MONEY)


def _error(seen: Economy, foretold: Mapping[int, float]) -> float:
    return math.sqrt(_mean([(value - seen.said[q]) ** 2 for q, value in foretold.items()]))


def _by_quarter(run: RunState) -> dict[int, Decimal]:
    """What each quarter's contracts made, in won and after what they were charged."""

    made = dict.fromkeys(QUARTERS, D(0))
    for fill in run.pipeline.fills:
        signed = fill.quantity if fill.side is Side.BUY else -fill.quantity
        made[OF[fill.asset_id]] -= signed * fill.price * 1_000_000 + fill.commission
    assert sum(made.values(), D(0)) == points(run)[-1].total_equity - MONEY
    return made


def _for_its_risk(run: RunState) -> float:
    """What a quarter made, on average, for the deviation of what one does."""

    nights = [float(each) for each in _by_quarter(run).values()]
    mean = _mean(nights)
    return mean / math.sqrt(_mean([(night - mean) ** 2 for night in nights]))


@E.iteration(
    why="The table of what was sold, what was made and how the economy grew is there to be read, "
    "and a straight line goes through it.",
    changed="Each quarter's growth foretold by a line on its months' figures as they stand in the "
    "table; one contract over the night before it is said, short where the line is above the "
    "forecasters and long where it is below.",
    remains="The table holds what was made in the quarter's last month as it was counted ten "
    "weeks after growth was said.",
)
def test_1_as_the_table_has_it() -> Results:
    seen = economy()
    line = finals(seen)
    above = {q: line[q] - seen.forecast[q] for q in QUARTERS}
    run = play(book_of(), lambda: Plays(above), *TOPICS)
    assert _earned(run) == _by_hand({q: -1 if above[q] > 0 else 1 for q in QUARTERS})
    return {
        "off by, hundredths": {
            "the line": 100 * _error(seen, line),
            "the forecasters": 100 * _error(seen, {q: seen.forecast[q] for q in QUARTERS}),
        },
        "made in six years, won": _earned(run),
        "for its risk, a quarter": _for_its_risk(run),
    }  # fmt: skip


@E.iteration(
    why="Two days before growth is said, a month's figures are two, three or none, and one of them "
    "is a first count that will be corrected.",
    changed="A filter of the month's growth, told each figure on the day it is out and nothing "
    "of one that is not; what was made, as first counted until it is counted again. Learned from "
    "the first four years alone.",
    remains="One contract is held however near the forecast is, and however unsure the filter.",
    found=("V45-F86",),
)
def test_2_as_it_was_out() -> Results:
    seen = economy()
    learned = learn(seen)
    run = play(book_of(), lambda: Works(learned, one_each), *TOPICS)
    worked = instance(run, IDEA).worked
    assert _earned(run) == _by_hand(
        {q: -1 if worked[q][0] > seen.forecast[q] else 1 for q in QUARTERS}
    )
    earlier = {}
    for days in (60, 40, 20, 2):
        then = {
            q: nowcast(as_of(seen, working(release(q), -days)), learned, q)[0] for q in QUARTERS
        }
        earlier[f"{days} working days before"] = 100 * _error(seen, then)
        if days == 2:  # what it was told of is what was out
            assert all(abs(then[q] - worked[q][0]) < 1e-3 for q in QUARTERS)
    return {
        "off by, hundredths": earlier,
        "and says it will be": 100 * _mean([unsure for _, unsure in worked.values()]),
        "made in six years, won": _earned(run),
        "for its risk, a quarter": _for_its_risk(run),
    }


def by_how_sure(above: float, unsure: float) -> int:
    """Ten contracts for each deviation the filter is above the forecast by, thirty at most."""

    return max(-30, min(30, round(10 * above / unsure)))


@E.iteration(
    why="To be a hundredth above the forecasters and to be thirty are not one bet.",
    changed="Ten contracts for each deviation of its own error that the filter is above the "
    "forecast by, and thirty at most; three million won posted for each.",
    remains="Growth is always said on the day it is due, and any number of contracts trades at "
    "the opening.",
)
def test_3_by_how_sure_it_is() -> Results:
    seen = economy()
    learned, table = learn(seen), {}
    for what, size_of in (("one each time", one_each), ("by how sure", by_how_sure)):
        run = play(book_of(), functools.partial(Works, learned, size_of), *TOPICS)
        units = {
            q: -size_of(said - seen.forecast[q], unsure)
            for q, (said, unsure) in instance(run, IDEA).worked.items()
        }
        assert _earned(run) == _by_hand(units)
        table[what] = {
            "made in six years, won": _earned(run),
            "for its risk, a quarter": _for_its_risk(run),
            "nights it held nothing": sum(each == 0 for each in units.values()),
            "most it posted, won": 3_000_000 * max(map(abs, units.values())),
        }  # fmt: skip
    return table


#: Two quarters of the twenty-four whose growth is said a week after it was due.
LATE: Final = frozenset({22, 31})


@E.iteration(
    why="A statistics office may be a week late, and say so the evening before. And everyone who "
    "waited for the figure sells at the same opening.",
    changed="Two releases put off; whoever holds over the night is out all the same, and back a "
    "week later if it was listening. And an opening that takes ten contracts, at three thousand "
    "won each.",
    remains="Ten is all either auction takes, in a quiet quarter as in a loud one.",
)
def test_4_a_week_late() -> Results:
    learned, table = learn(economy()), {}
    fee = ExecutionCostModel(NoSpread(), NoSlippage(), NoImpact(), PerShareCommission(D(3000)),
                             NoFee(), NoTax())  # fmt: skip
    for what, heeds, volume in (
        ("goes by the calendar", False, 10**6), ("heeds what it is told", True, 10**6),
        ("and the opening takes ten", True, 1000),
    ):  # fmt: skip
        book = book_of(late=LATE, costs=fee, volume=volume,
                       policy=SharedLiquidityCap(D("0.01"), sizes_required=False))  # fmt: skip
        make = functools.partial(Works, learned, by_how_sure, heeds=heeds)
        run = play(book, make, *TOPICS)
        held = {OF[fill.asset_id] for fill in run.pipeline.fills}
        nights = {
            q: sum(fill.quantity for fill in run.pipeline.fills if OF[fill.asset_id] == q)
            for q in LATE
        }
        table[what] = {
            "made in six years, won": _earned(run),
            "for its risk, a quarter": _for_its_risk(run),
            "charged, won": round(sum((f.commission for f in run.pipeline.fills), D(0))),
            "quarters it traded": len(held),
            "contracts in and out about the two": [round(nights[q]) for q in sorted(LATE)],
            "most contracts at once": round(max(f.quantity for f in run.pipeline.fills)),
        }  # fmt: skip
    return table


@E.iteration(
    why="The six years are one history, and what was learned in the first four is only nearly so.",
    changed="Four more histories; the filter told the figures are half as good, or twice, as they "
    "are; learned from two years instead of four; and two years of it through every driver, "
    "stopped with the month half told.",
    remains="An economy that changes how it shows, and forecasters who read the same filter.",
)
def test_5_what_it_rests_on() -> Results:
    table: dict[str, object] = {}
    for seed in (35, 36, 37, 38):
        learned = learn(economy(seed))
        run = play(book_of(seed), functools.partial(Works, learned, by_how_sure), *TOPICS)
        table[f"history {seed}: made, won, and for its risk"] = [
            _earned(run), _for_its_risk(run)
        ]  # fmt: skip
    learned = learn(economy())
    for what, held in (
        ("figures thought twice as rough", _rougher(learned, 4.0)),
        ("figures thought twice as good", _rougher(learned, 0.25)),
        ("learned from two years", learn(economy(), 8)),
    ):
        run = play(book_of(), functools.partial(Works, held, by_how_sure), *TOPICS)
        table[what] = [_earned(run), _for_its_risk(run)]
    run = play_everywhere(
        book_of(late=LATE), functools.partial(Works, learned, by_how_sure, heeds=True), *TOPICS
    )
    return {**table, "through every driver, won": _earned(run)}


def _rougher(learned: Learned, times: float) -> Learned:
    figures = {name: (goes, error * times) for name, (goes, error) in learned.figures.items()}
    return replace(learned, figures=figures)
