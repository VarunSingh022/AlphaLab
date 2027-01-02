"""S45-23: trade the margin of crushing soybeans, when one of the three cannot be dealt in."""

from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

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
from alphalab.instrument.controls import BandAction, BandReference, ReferenceBand, TradingControls
from alphalab.instrument.margin import (
    MarginBasis,
    MarginExposure,
    MarginModel,
    MarginRequirement,
    MarginTerms,
    PerPositionMargin,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    USNY,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    instance,
    play,
    play_everywhere,
    points,
    quote,
    to_grid,
)

E = Experiment(
    23,
    "Trade the margin of crushing soybeans, when one of the three cannot be dealt in",
    hypothesis="What a mill earns by crushing a bushel of soybeans into meal and oil returns to "
    "what crushing costs: when it is wide mills run day and night, and when it is thin they stop. "
    "So sell it wide and buy it thin, in futures on the three.",
    rationale="No mill decides in a day. It has contracts to fill and people to pay, and a margin "
    "can stay wide for weeks before there is more meal.",
    markets=("United States",),
    instruments="Chicago futures on soybeans, soybean meal and soybean oil: 5,000 bushels in "
    "cents, 100 short tons in dollars and 60,000 pounds in cents.",
    data="Simulated: a price of beans with a jump on a report day each month, a margin that "
    "returns to its mean in about five weeks, and how it is divided between meal and oil. Each "
    "settlement moves from the last by no more than that day's limit, and catches up after. The "
    "contracts, and what a bushel yields, are the exchange's.",
    conventions=("M46",),
    construction="Ten contracts of beans against eleven of meal and nine of oil, which is what "
    "the beans become.",
    execution="At the settlement, half a tick from it; and never by a buyer at a locked limit up, "
    "nor by a seller at a locked limit down.",
    risk_and_accounting="Paid and charged each day on ninety contracts of three kinds, whose "
    "margin is small only if the clearing house is told that they are one trade.",
    limitations="The limits are fixed for the year and do not widen the day after one is met. The "
    "margin returns because it was drawn to.",
)


def _future(symbol: str, units: str, asks: int) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, AssetType.FUTURE, "XCBT", "USD",
        economics=InstrumentEconomics(D(units), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(asks), D(asks) * 9 // 10),
    )  # fmt: skip


#: A cent on 5,000 bushels is fifty dollars, and one on 60,000 pounds six hundred.
BEANS, MEAL, OIL = (
    _future("ZSN5", "50", 2200),
    _future("ZMN5", "100", 2000),
    _future("ZLN5", "600", 2400),
)
ALL = (BEANS, MEAL, OIL)
#: How far each may settle from the day before, in what it is quoted in.
LIMITS = {BEANS.asset_id: D("70"), MEAL.asset_id: D("20"), OIL.asset_id: D("3.5")}
TICKS = {BEANS.asset_id: D("0.25"), MEAL.asset_id: D("0.10"), OIL.asset_id: D("0.01")}
MONEY = D(3_000_000)
#: What a mill that buys ten contracts of beans sells.
RATIO = {BEANS.asset_id: 10, MEAL.asset_id: -11, OIL.asset_id: -9}


def margin_of(beans: float, meal: float, oil: float) -> float:
    """Dollars a bushel: 0.022 short tons of meal and 11 pounds of oil, less the bushel."""

    return meal * 0.022 + oil * 0.11 - beans / 100


@dataclass(frozen=True, slots=True)
class Day:
    """A day's three settlements, and which of them stood at a limit: up, down or neither."""

    on: date
    settled: Mapping[str, Decimal]
    stuck: Mapping[str, int]


@functools.cache
def season(seed: int = 23, days: int = 260) -> tuple[Day, ...]:
    """A year of settlements, each held to its limit from the one before."""

    draw, on = Draw(seed), date(2024, 7, 1)
    beans, margin, share = 1100.0, 1.40, 0.60
    shown: dict[str, Decimal] = {}
    made: list[Day] = []
    while len(made) < days:
        on += timedelta(days=1)
        if not USNY.is_trading_day(on):
            continue
        report = len(made) % 21 == 10
        beans *= 1 + draw.normal(0.011) + (draw.normal(0.07) if report else 0.0)
        margin += 0.03 * (1.40 - margin) + draw.normal(0.045)
        share += 0.05 * (0.60 - share) + draw.normal(0.006)
        products = beans / 100 + margin
        truly = {BEANS.asset_id: beans, MEAL.asset_id: share * products / 0.022,
                 OIL.asset_id: (1 - share) * products / 0.11}  # fmt: skip
        settled, stuck = {}, {}
        for name, price in truly.items():
            there = to_grid(price, str(TICKS[name]))
            if name in shown:
                low, high = shown[name] - LIMITS[name], shown[name] + LIMITS[name]
                stuck[name] = (there > high) - (there < low)
                there = min(max(there, low), high)
            else:
                stuck[name] = 0
            settled[name] = there
        shown = settled
        made.append(Day(on, settled, stuck))
    return tuple(made)


def _settles(on: date) -> float:
    return at("America/Chicago", on, "13:15")


def book_of(
    days: tuple[Day, ...], *, costs: ExecutionCostModel = FREE, apart: bool = False,
    limited: bool = False, margin: MarginModel | None = None,
) -> Book:  # fmt: skip
    """``apart`` quotes half a tick either side. ``limited`` is a market in which nobody sells to
    a buyer at a limit up, nor buys from a seller at a limit down."""

    data, references = [], []
    for day, after in zip(days, [*days[1:], None], strict=True):
        for record in ALL:
            settled = day.settled[record.asset_id]
            # At a limit up there are buyers at it and nobody else, and at a limit down sellers.
            held = day.stuck[record.asset_id]
            half = TICKS[record.asset_id] / 2 if apart and not held else D(0)
            data.append(quote(record, _settles(day.on), settled - half, settled + half, 10**5))
            if after is not None:
                references.append(BandReference(record.asset_id, _settles(day.on) + 1, settled))
    bands = [
        ReferenceBand(name, 0.0, None, BandAction.REFUSE, lower_offset=limit, upper_offset=limit,
                      locks=True)
        for name, limit in LIMITS.items()
    ]  # fmt: skip
    first = days[0]
    references += [
        BandReference(record.asset_id, _settles(first.on) - 1, first.settled[record.asset_id])
        for record in ALL
    ]
    controls = TradingControls(references=tuple(references), reference_bands=tuple(bands))
    return Book(
        ALL, data, cash=MONEY, timing=FillTiming.SAME_EVENT, costs=costs,
        margin=margin or PerPositionMargin(), controls=controls if limited else None,
    )  # fmt: skip


class Mill(KeepsState):
    """Sells the margin when it is wide and buys it when it is thin.

    Args:
        sets: How many times ten, eleven and nine.
        ratio: The contracts of a set, if not those.
        wide: How many deviations from its mean is wide.
        waits: Whether it decides nothing on a day one of the three stood at a limit.
        how: ``"legs"`` asks for each contract by itself, and ``"package"`` for the three at once.
        after: Whether it trades at the settlement after the one it decided by.
        looks: How many days its mean and its deviations are of.
    """

    KEEPS = ("margins", "side", "asked", "trades", "last")

    def __init__(
        self, *, sets: int = 3, ratio: Mapping[str, int] = RATIO, wide: float = 1.0,
        waits: bool = False, how: str = "legs", after: bool = False, looks: int = 60,
    ) -> None:  # fmt: skip
        self.sets, self.ratio, self.wide = sets, ratio, wide
        self.waits, self.how, self.after, self.looks = waits, how, after, looks
        self.margins: list[float] = []
        #: Long the margin, short of it or neither, and what was decided and is not yet asked for.
        self.side = 0
        self.asked: int | None = None
        self.last: dict[str, float] = {}
        #: The days it asked for a change on.
        self.trades: list[float] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != OIL.asset_id:
            return ()
        now = event.quote.timestamp
        prices = {name: float(context.market.price(name)) for name in RATIO}
        # Within a tick of its limit from the day before: no more can be seen of it than that.
        stuck = any(
            abs(prices[n] - self.last.get(n, prices[n])) > float(LIMITS[n] - TICKS[n])
            for n in RATIO
        )
        self.last = prices
        change = self.asked
        self.asked = None
        self.margins.append(margin_of(*(prices[r.asset_id] for r in ALL)))
        seen = self.margins[-self.looks - 1 : -1]
        side = self.side if change is None else change
        if len(seen) == self.looks and not (self.waits and stuck):
            mean = sum(seen) / len(seen)
            apart = (sum((m - mean) ** 2 for m in seen) / len(seen)) ** 0.5
            far = (self.margins[-1] - mean) / apart
            wanted = -1 if far > self.wide else 1 if far < -self.wide else side
            if side * far > 0:  # It has come back.
                wanted = 0
            if self.after:
                self.asked = wanted if wanted != side else None
            elif change is None and wanted != side:
                change = wanted
        if change is None or change == self.side:
            return ()
        # A mill that has bought its beans and sold what it will make of them is short the margin.
        sets, self.side = (self.side - change) * self.sets, change
        self.trades.append(now)
        legs = {name: D(many * sets) for name, many in self.ratio.items()}
        if self.how == "package":
            whole = tuple(Leg(name, units) for name, units in legs.items())
            return (
                Intent(IDEA, "CRUSH", D(1), kind=IntentKind.PACKAGE, legs=whole, timestamp=now),
            )
        return [Intent(IDEA, name, units, timestamp=now) for name, units in legs.items()]


YEARS = (1, 2, 3, 4, 5, 6)
#: As many of each, as if a bushel became as much of one as of the other.
ALIKE = {BEANS.asset_id: 10, MEAL.asset_id: -10, OIL.asset_id: -10}


def _units(record: InstrumentRecord) -> Decimal:
    assert record.economics is not None
    return record.economics.multiplier


def _stood(days: tuple[Day, ...]) -> dict[float, int]:
    """The settlements at which one of the three stood at a limit, each by its place."""

    return {_settles(day.on): n for n, day in enumerate(days) if any(day.stuck.values())}


def _by_hand(run: RunState, days: tuple[Day, ...]) -> Decimal:
    """Each trade at its price, to the last settlement."""

    return sum(
        (units * _units(record) * (days[-1].settled[record.asset_id] - price)
         for record in ALL for _, units, price, _ in bought(run, record)),
        D(0),
    )  # fmt: skip


@E.iteration(
    why="A bushel gives 44 pounds of meal and 11 of oil, so what a mill earns is a number that "
    "can be worked out from three prices each day. Sell it above its mean and buy it below.",
    changed="The margin from the three settlements, dealt in at them, ten contracts of each.",
    remains="On some days one of the three could not move as far as it would have, and the number "
    "is of a price nobody could deal at.",
)
def test_1_a_number_from_three_prices() -> Results:
    earned, trades, stood, by_morning = [], 0, 0, D(0)
    for year in YEARS:
        days = season(year)
        run = play(book_of(days), partial(Mill, ratio=ALIKE), "quotes")
        assert cash(run) - MONEY == _by_hand(run, days)
        earned.append(cash(run) - MONEY)
        locked = _stood(days)
        asked = instance(run, IDEA).trades
        trades += len(asked)
        stood += sum(stamp in locked for stamp in asked)
        # What the trades made at a limit had made by the next settlement, when it caught up.
        for record in ALL:
            for stamp, units, price, _ in bought(run, record):
                if stamp in locked and locked[stamp] + 1 < len(days):
                    then = days[locked[stamp] + 1].settled[record.asset_id]
                    by_morning += units * _units(record) * (then - price)
    return {
        "earned, year by year, dollars": earned,
        "trades": trades,
        "of them with one of the three at a limit": stood,
        "made by those by the next settlement, dollars": by_morning,
    }


@E.iteration(
    why="A trade decided by a settlement is made at the next. And on a day one of the three is "
    "held at its limit the margin is wide or thin because of that, and is not a margin.",
    changed="Ten, eleven and nine, which is what a bushel becomes; nothing decided on a day one "
    "of them stood at its limit; and each trade made at the settlement after.",
    remains="Ninety contracts are margined as three positions that have nothing to do with each "
    "other.",
)
def test_2_what_could_have_been_known() -> Results:
    earned, trades = [], 0
    for year in YEARS:
        days = season(year)
        run = play(book_of(days), partial(Mill, waits=True, after=True), "quotes")
        assert cash(run) - MONEY == _by_hand(run, days)
        earned.append(cash(run) - MONEY)
        trades += len(instance(run, IDEA).trades)

    def left_over(ratio: Mapping[str, int]) -> dict[str, Decimal]:
        """Of what the beans of ten contracts become, 0.022 short tons and 11 pounds a bushel."""

        bushels = D(ratio[BEANS.asset_id]) * 5000
        return {
            "meal, short tons": bushels * D("0.022") + ratio[MEAL.asset_id] * 100,
            "oil, pounds": bushels * 11 + ratio[OIL.asset_id] * 60_000,
        }

    return {
        "earned, year by year, dollars": earned,
        "trades": trades,
        "not sold of what the beans become": {
            "ten of each": left_over(ALIKE), "ten, eleven and nine": left_over(RATIO)
        },
    }  # fmt: skip


@dataclass(frozen=True, slots=True)
class OneTrade:
    """A clearing house that knows a crush: so much a set, and what is left over by itself.

    Attributes:
        each: What ten of beans against eleven of meal and nine of oil ask together.
        alone: What a contract of each asks by itself.
    """

    each: Decimal
    alone: Mapping[str, Decimal]

    def requirement(self, exposures: tuple[MarginExposure, ...]) -> MarginRequirement:
        held = {
            e.asset_id: (1 if e.value > 0 else -1) * e.initial / self.alone[e.asset_id]
            for e in exposures
        }
        sets = [held.get(name, D(0)) / many for name, many in RATIO.items()]
        whole = (
            min(map(abs, sets)) if all(n > 0 for n in sets) or all(n < 0 for n in sets) else D(0)
        )
        side = 1 if sets[0] > 0 else -1
        left = sum(
            (abs(held.get(name, D(0)) - side * whole * many) * self.alone[name]
             for name, many in RATIO.items()),
            D(0),
        )  # fmt: skip
        initial = whole * self.each + left
        return MarginRequirement(initial, initial * D("0.9"))


CRUSH = OneTrade(D(9_000), {r.asset_id: r.margin.initial for r in ALL if r.margin is not None})


@E.iteration(
    why="What ties up a mill's money is not what the trade can lose. Beans, meal and oil rise and "
    "fall together, and a clearing house that is told they are one trade asks for a seventh.",
    changed="A margin model of the researcher's own, which knows ten, eleven and nine for a crush "
    "and asks for what is left over by itself; held to each contract's own margin, in an account "
    "with room for eight sets by the one and for fifty by the other.",
    remains="It trades at every settlement, whatever the limits.",
    found=("V45-F72",),
)
def test_3_three_margins_or_one() -> Results:
    told: dict[str, dict[str, object]] = {}
    for name, model in (("each by itself", PerPositionMargin()), ("as one trade", CRUSH)):
        earned, called, least = [], 0, []
        for year in YEARS:
            book = book_of(season(year), costs=DEALT, apart=True, margin=model)
            run = play(replace(book, cash=D(560_000)),
                       partial(Mill, sets=8, waits=True, after=True), "quotes")  # fmt: skip
            earned.append(cash(run) - 560_000)
            called += sum(isinstance(e, MarginCall) for e in run.pipeline.risk.events)
            least.append(min(point.cash for point in points(run)))
        told[name] = {
            "earned, year by year, dollars": [round(each) for each in earned],
            "called for margin": called,
            "least the account held, dollars": round(min(least)),
        }
    return {
        "asked for eight sets, dollars": {
            "each by itself": 8
            * sum(abs(many) * CRUSH.alone[name] for name, many in RATIO.items()),
            "as one trade": 8 * CRUSH.each,
        },
        **told,
    }


#: The bid or the ask as it was quoted, and what the exchange and the broker take of a contract.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("2.50")), NoFee(), NoTax()
)


def _apart(run: RunState, days: tuple[Day, ...]) -> tuple[int, Decimal]:
    """The nights it held one of the three without the others, and the worst of them, in dollars."""

    fills = {record.asset_id: bought(run, record) for record in ALL}
    nights, worst = 0, D(0)
    for day, after in pairwise(days):
        stamp = _settles(day.on)
        held = {
            name: sum((units for when, units, _, _ in made if when <= stamp), D(0))
            for name, made in fills.items()
        }
        if len({held[name] / many for name, many in RATIO.items()}) > 1:
            nights += 1
            made = D(0)
            for record in ALL:
                name = record.asset_id
                made += held[name] * _units(record) * (after.settled[name] - day.settled[name])
            worst = min(worst, made)
    return nights, worst


@E.iteration(
    why="On the day beans are held at their limit up everybody wants to buy them. Whoever asks "
    "for all three gets the two that nobody wants, and has the third tomorrow.",
    changed="The limits are the market's: nobody sells to a buyer at a locked limit up. The trade "
    "asked for as three orders and as a package, at the settlement it was decided by, and held to "
    "one with no limits.",
    remains="One mean, one width and six years.",
)
def test_4_two_of_the_three() -> Results:
    told = {}
    for name, how, limited in (
        ("as if it could always be dealt", "legs", False),
        ("as three orders", "legs", True),
        ("as a package", "package", True),
    ):
        earned, nights, worst = D(0), 0, D(0)
        for year in YEARS:
            days = season(year)
            book = book_of(days, costs=DEALT, apart=True, limited=limited)
            run = play(book, partial(Mill, how=how), "quotes")
            earned += cash(run) - MONEY
            lone, lost = _apart(run, days)
            nights, worst = nights + lone, min(worst, lost)
        told[name] = {
            "earned in six years, dollars": earned,
            "nights with two of the three": nights,
            "the worst of them, dollars": worst,
        }
    return told


@E.iteration(
    why="Six years of one rule are one draw of it.",
    changed="Three widths and three lengths of memory, over the six years, as a package within "
    "the limits; and one of them through every driver under the clearing house's own margin.",
    remains="The margin was drawn to return, and how fast is what the rule is a guess at.",
)
def test_5_any_width_and_memory() -> Results:
    table = {}
    for wide in (0.75, 1.0, 1.5):
        for looks in (40, 60, 90):
            each = [
                cash(play(
                    book_of(season(year), costs=DEALT, apart=True, limited=True),
                    partial(Mill, how="package", waits=True, wide=wide, looks=looks), "quotes",
                )) - MONEY
                for year in YEARS
            ]  # fmt: skip
            table[f"beyond {wide}, of {looks} days"] = {
                "earned in six years, dollars": round(sum(each, D(0))),
                "years that lost": sum(made < 0 for made in each),
            }
    book = book_of(season(3), costs=DEALT, apart=True, limited=True, margin=CRUSH)
    run = play_everywhere(book, partial(Mill, how="package", waits=True), "quotes")
    return {**table, "through every driver, the third year, dollars": cash(run) - MONEY}
