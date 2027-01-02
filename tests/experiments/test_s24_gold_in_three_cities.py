"""S45-24: an ounce of gold in New York, in London and in Shanghai."""

from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledFundingRate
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
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.fx import FxRate
from alphalab.risk.events import MarginCall
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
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
    instance,
    play,
    play_everywhere,
    quote,
    spot,
    to_grid,
)
from tests.experiments.lab import money as money_of

E = Experiment(
    24,
    "An ounce of gold in New York, in London and in Shanghai",
    hypothesis="Gold is the same metal in three cities, and its price in each strays from the "
    "others by more than it costs to carry it between them: when Shanghai cannot import enough, "
    "and when New York cannot be delivered to. It comes back when it can.",
    rationale="Who carries metal across a border needs a licence, an aeroplane and a week. Who "
    "trades the gap needs only money in each of the three.",
    markets=("United States", "United Kingdom", "Mainland China"),
    instruments="The hundred-ounce future in New York, in dollars an ounce; metal in London, in "
    "dollars an ounce; and Shanghai's deferred contract of a kilogram, in yuan a gram.",
    data="Simulated: London's price and the yuan as they wander, each of the other cities' gap to "
    "London as it strays and returns, and weeks in which Shanghai's widens by itself. Three looks "
    "a day, at ten and three in Shanghai and at three in London. The contract's size and what it "
    "is quoted in are the exchange's.",
    conventions=("M47",),
    construction="Short the dearest of the three and long the cheapest, as many ounces of each, "
    "when they are further apart than it costs to deal and to wait.",
    execution="At the quotes of one instant, when both cities are open.",
    risk_and_accounting="One leg is charged and paid in yuan and the other in dollars, every day; "
    "the yuan are turned into dollars, and the deferred contract charges for being held.",
    limitations="The yuan is dealt as if there were one market in it. Quotas on importing gold "
    "are in the gap's own behaviour, and not modelled.",
)

#: A troy ounce is this many grams.
OUNCE = D("31.1034768")
#: Ounces in a contract of each city.
NEW_YORK, LONDON, SHANGHAI = (
    InstrumentRecord(
        "GC", AssetType.FUTURE, "XCEC", "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(12_000), D(11_000)),
    ),
    InstrumentRecord(
        "XAU", AssetType.COMMODITY, "LOCO", "USD",
        margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.05"), D("0.04"),
                           purchase_on_margin=True, sale_on_margin=True),
    ),
    InstrumentRecord(
        "AUTD", AssetType.FUTURE, "XSGE", "CNY",
        economics=InstrumentEconomics(D(1000), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(60_000), D(50_000)),
    ),
)  # fmt: skip
CITIES = (NEW_YORK, LONDON, SHANGHAI)
KILO = 1000 / OUNCE
OUNCES = {NEW_YORK.asset_id: D(100), LONDON.asset_id: D(1), SHANGHAI.asset_id: KILO}
YUAN = spot("USD", "CNY")
MONEY = D(5_000_000)

#: Shanghai's new year and its golden week, and two American holidays.
NEW_YEAR = frozenset(date(2025, 1, 28) + timedelta(days=n) for n in range(8))
GOLDEN_WEEK = frozenset(date(2025, 10, 1) + timedelta(days=n) for n in range(8))
CHINA = hours("XSGE", "Asia/Shanghai", ("09:00", "15:30"), ("20:00", "02:30"),
              holidays=NEW_YEAR | GOLDEN_WEEK)  # fmt: skip
AMERICA = hours("XCEC", "America/New_York", ("18:00", "17:00"), days=(6, 0, 1, 2, 3),
                holidays=frozenset({date(2025, 4, 17), date(2025, 12, 24)}))  # fmt: skip
ANYWHERE = hours("LOCO", "Europe/London", ("00:00", "23:59"))


@dataclass(frozen=True, slots=True)
class Look:
    """What gold was worth at one instant: an ounce in dollars, in each city, and the yuan."""

    at: float
    ounce: Mapping[str, float]
    yuan: float


def _scarce(day: date) -> bool:
    """Whether Shanghai cannot have as much metal as it wants: for a few weeks, twice a year."""

    return day.month in (2, 3, 9) and day.day < 22


@functools.cache
def year(seed: int = 24, *, strays: float = 1.0) -> tuple[Look, ...]:
    """Three looks a day through 2025."""

    draw, looks, day = Draw(seed), [], date(2025, 1, 2)
    gold, yuan, york, shanghai = 2650.0, 7.25, 3.0, 5.0
    while day <= date(2025, 12, 30):
        if day.weekday() < 5:
            for zone, clock in (("Asia/Shanghai", "10:00"), ("Asia/Shanghai", "15:00"),
                                ("Europe/London", "15:00")):  # fmt: skip
                gold *= 1 + draw.normal(0.0055)
                yuan *= 1 + draw.normal(0.0009)
                york += 0.05 * (3.0 - york) + draw.normal(1.6) * strays
                shanghai += 0.04 * ((34.0 if _scarce(day) else 5.0) - shanghai)
                shanghai += draw.normal(2.6) * strays
                looks.append(Look(
                    at(zone, day, clock),
                    {NEW_YORK.asset_id: gold + york, LONDON.asset_id: gold,
                     SHANGHAI.asset_id: gold + shanghai},
                    yuan,
                ))  # fmt: skip
        day += timedelta(days=1)
    return tuple(looks)


TICKS = {NEW_YORK.asset_id: "0.10", LONDON.asset_id: "0.05", SHANGHAI.asset_id: "0.01"}
#: Half of what is between the bid and the ask, in what each is quoted in.
APART = {NEW_YORK.asset_id: D("0.10"), LONDON.asset_id: D("0.25"), SHANGHAI.asset_id: D("0.02")}


def quoted(name: str, look: Look) -> Decimal:
    """A city's price of an ounce as it is quoted there."""

    ounce = look.ounce[name]
    if name == SHANGHAI.asset_id:
        ounce = ounce * look.yuan / float(OUNCE)
    return to_grid(ounce, TICKS[name])


def book_of(
    looks: tuple[Look, ...], *, costs: ExecutionCostModel = FREE, apart: bool = False,
    waits: str = "0", money: Decimal = MONEY,
) -> Book:  # fmt: skip
    """``waits`` is what Shanghai charges for a day's putting delivery off: its longs pay its
    shorts, and the other way when more would take the metal than bring it."""

    data, deferred, rates = [], [], []
    for look in looks:
        for city, calendar in ((NEW_YORK, AMERICA), (SHANGHAI, CHINA), (LONDON, ANYWHERE)):
            if calendar.is_open(look.at):
                name = city.asset_id
                price, half = quoted(name, look), APART[name] if apart else D(0)
                data.append(quote(city, look.at, price - half, price + half, 10**6))
        rate = to_grid(look.yuan, "0.0001")
        half = D("0.0005") if apart else D(0)
        data.append(quote(YUAN, look.at, rate - half, rate + half, 10**9))
        rates += [FxRate("USD", "CNY", rate, look.at - 1, "simulated"),
                  FxRate("CNY", "USD", 1 / rate, look.at - 1, "simulated")]  # fmt: skip
        local = CHINA.local_datetime(look.at)
        if D(waits) and CHINA.is_open(look.at) and local.hour == 15:
            # Settled at half past three, for the day.
            paid = -D(waits) if _scarce(local.date()) else D(waits)
            deferred.append(ScheduledFundingRate(SHANGHAI.asset_id, paid, look.at + 1900))
    return Book(
        [*CITIES, YUAN], data, cash=money, settles=frozenset({"CNY"}), timing=FillTiming.SAME_EVENT,
        costs=costs, margin=PerPositionMargin(),
        schedule=RunSchedule.of(funding_rates=deferred, rates=rates),
        calendars=VenueCalendars({
            "XSGE": CHINA, "XCEC": AMERICA, "LOCO": ANYWHERE, "XFXV": FX_VENUE,
            "USD": money_of("USD"), "CNY": money_of("CNY"),
        }),
    )  # fmt: skip


def _side(held: Decimal) -> int:
    return (held > 0) - (held < 0)


class Ounces(KeepsState):
    """Short the dearer city and long the cheaper, each against London, until they meet again.

    Args:
        ounces: How many of each.
        beyond: How many dollars an ounce from its mean a city's gap is worth dealing on.
        looks: How many looks the mean is of.
        naive: Shanghai's price as it was at three in the afternoon there, held to London's of
            eight hours later; the yuan of the first day; and one contract for one contract.
        sweeps: Turns Shanghai's yuan into dollars once there are this many, either way.
        shut: Holds nothing in Shanghai over its holidays.
    """

    KEEPS = ("gaps", "seen", "trades")

    def __init__(
        self, *, ounces: int = 6000, beyond: float = 8.0, looks: int = 90, naive: bool = False,
        sweeps: Decimal | None = None, shut: bool = False,
    ) -> None:  # fmt: skip
        self.ounces, self.beyond, self.looks = ounces, beyond, looks
        self.naive, self.sweeps, self.shut = naive, sweeps, shut
        self.gaps: dict[str, list[float]] = {NEW_YORK.asset_id: [], SHANGHAI.asset_id: []}
        #: What the naive one remembers: Shanghai's afternoon, and the first day's yuan.
        self.seen: dict[str, float] = {}
        #: Each change of a side: when, in which city, and the gap it was decided by.
        self.trades: list[tuple[float, str, float]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != YUAN.asset_id:
            return ()
        now = event.quote.timestamp
        local = CHINA.local_datetime(now)
        open_to = {NEW_YORK.asset_id: AMERICA.is_open(now), SHANGHAI.asset_id: CHINA.is_open(now)}
        yuan = float(context.market.price(YUAN.asset_id))
        london = float(context.market.price(LONDON.asset_id))
        shown = {name: float(context.market.price(name)) for name in self.gaps if open_to[name]}
        if self.naive:
            yuan = self.seen.setdefault("yuan", yuan)
            if local.hour == 15 and SHANGHAI.asset_id in shown:
                self.seen["shanghai"] = shown[SHANGHAI.asset_id]
            if local.hour in (10, 15) or "shanghai" not in self.seen:
                return ()
            shown[SHANGHAI.asset_id] = self.seen["shanghai"]
        sides = {name: _side(context.holdings.quantity(name)) for name in self.gaps}
        wanted = dict(sides)
        for name, price in shown.items():
            ounce = price * float(OUNCE) / yuan if name == SHANGHAI.asset_id else price
            gaps = self.gaps[name]
            gaps.append(ounce - london)
            before = gaps[-self.looks - 1 : -1]
            if len(before) < self.looks:
                continue
            far = gaps[-1] - sum(before) / len(before)
            side = sides[name]
            if side * far > 0:
                side = 0
            if abs(far) > self.beyond:
                side = -1 if far > 0 else 1
            wanted[name] = side
            if side != sides[name]:
                self.trades.append((now, name, far))
        if self.shut and self._shuts_next(now):
            wanted[SHANGHAI.asset_id] = 0
        return [*self._move(context, wanted, open_to, now), *self._sweep(context, now)]

    def _shuts_next(self, now: float) -> bool:
        """Whether this is Shanghai's last look before a week it is shut."""

        today = CHINA.local_datetime(now).date()
        return any(not CHINA.is_trading_day(today + timedelta(days=n)) for n in (1, 2, 3)
                   if (today + timedelta(days=n)).weekday() < 5)  # fmt: skip

    def _move(
        self, context: Any, wanted: Mapping[str, int], open_to: Mapping[str, bool], now: float
    ) -> Iterable[Intent]:
        """What it takes to hold ``wanted`` of each city, and as many ounces the other way in
        London: all of it or none."""

        london, legs = D(0), []
        for name, side in wanted.items():
            lots = held = context.holdings.quantity(name)
            if open_to[name] and side != _side(held):
                each = D(60) if self.naive else (self.ounces / OUNCES[name]).to_integral_value()
                lots = side * each
                legs.append(Leg(name, lots - held))
            london -= lots * (D(100) if self.naive else OUNCES[name])
        if not legs:
            return ()
        change = london.quantize(D("0.001")) - context.holdings.quantity(LONDON.asset_id)
        legs += [Leg(LONDON.asset_id, change)] if change else []
        return (Intent(IDEA, "GAPS", D(1), kind=IntentKind.PACKAGE, legs=tuple(legs),
                       timestamp=now),)  # fmt: skip

    def _sweep(self, context: Any, now: float) -> Iterable[Intent]:
        if self.sweeps is None:
            return ()
        yuan = context.portfolio.cash("CNY")
        if abs(yuan) < self.sweeps:
            return ()
        dollars = to_grid(yuan / context.market.price(YUAN.asset_id), "1000")
        return (ask(YUAN, dollars, now),) if dollars else ()


def _worth(run: RunState, looks: tuple[Look, ...]) -> Decimal:
    """Both currencies' cash and the metal it has in London, in dollars at the last look."""

    metal = held(run, LONDON) * quoted(LONDON.asset_id, looks[-1])
    return cash(run) + cash(run, "CNY") / to_grid(looks[-1].yuan, "0.0001") + metal


def _true_gap(looks: tuple[Look, ...], when: float, name: str) -> float:
    look = next(each for each in looks if each.at == when)
    return look.ounce[name] - look.ounce[LONDON.asset_id]


def _net_ounces(run: RunState) -> list[Decimal]:
    """What it held of gold, all three cities together, after each instant it dealt at."""

    total, after = D(0), dict[float, Decimal]()
    fills = sorted(
        (when, units * OUNCES[city.asset_id])
        for city in CITIES for when, units, _, _ in bought(run, city)
    )  # fmt: skip
    for when, ounces in fills:
        total += ounces
        after[when] = total
    return list(after.values())


@E.iteration(
    why="Shanghai's price at three in the afternoon and London's at three in its own, each day, "
    "and a yuan is about seven to the dollar. When they are further apart than usual, deal.",
    changed="Each city's own close, one yuan for the year, and sixty contracts of each.",
    remains="Three in the afternoon comes eight hours later in London. And a contract is a "
    "hundred ounces in New York and a kilogram in Shanghai.",
)
def test_1_each_citys_own_close() -> Results:
    looks = year()
    run = play(book_of(looks), partial(Ounces, naive=True), "quotes")
    trades = [each for each in instance(run, IDEA).trades if each[1] == SHANGHAI.asset_id]
    opened = [(far, _true_gap(looks, when, name)) for when, name, far in trades if abs(far) > 8]
    net = _net_ounces(run)
    return {
        "earned, all of it in dollars": round(_worth(run, looks) - MONEY),
        "times it opened in Shanghai": len(opened),
        "how far from its mean it saw the gap then, dollars an ounce": round(
            sum(abs(far) for far, _ in opened) / len(opened), 1
        ),
        "the gap there was then, dollars an ounce": round(
            sum(abs(gap) for _, gap in opened) / len(opened), 1
        ),
        "most it held of gold itself, ounces": int(max(map(abs, net))),
    }


def _by_hand(run: RunState, looks: tuple[Look, ...], waits: str = "0") -> dict[str, Decimal]:
    """Each currency's own cash: every trade at its price, held to the last quote of its city."""

    last = {
        NEW_YORK.asset_id: next(look for look in reversed(looks) if AMERICA.is_open(look.at)),
        SHANGHAI.asset_id: next(look for look in reversed(looks) if CHINA.is_open(look.at)),
    }
    made = {"USD": D(0), "CNY": D(0)}
    for city in (NEW_YORK, SHANGHAI):
        name = city.asset_id
        unit = 100 if city is NEW_YORK else 1000
        final = quoted(name, last[name])
        for _, units, price, cost in bought(run, city):
            made[city.currency] += units * unit * (final - price) - cost
    for _, units, price, cost in bought(run, LONDON):
        made["USD"] -= to_grid(units * price) + cost
    for _, units, price, _ in bought(run, YUAN):
        made["USD"] += units
        made["CNY"] -= units * price
    if D(waits):
        lots = bought(run, SHANGHAI)
        for look in looks:
            local = CHINA.local_datetime(look.at)
            if CHINA.is_open(look.at) and local.hour == 15:
                held = sum((units for when, units, _, _ in lots if when <= look.at), D(0))
                paid = -D(waits) if _scarce(local.date()) else D(waits)
                made["CNY"] -= to_grid(held * 1000 * quoted(SHANGHAI.asset_id, look) * paid)
    return made


@E.iteration(
    why="A gap is between two prices at one instant, and a hedge is as many ounces.",
    changed="The quotes of one instant, when both cities are open; the yuan of that instant; and "
    "six thousand ounces of each, a contract of a kilogram being a little over thirty-two.",
    remains="What it earns in Shanghai is in yuan, and nobody has asked what they are for.",
)
def test_2_the_same_instant_and_the_same_weight() -> Results:
    looks = year()
    run = play(book_of(looks), Ounces, "quotes")
    made = _by_hand(run, looks)
    assert (cash(run) - MONEY, cash(run, "CNY")) == (made["USD"], made["CNY"])
    return {
        "earned": {"dollars": cash(run) - MONEY, "yuan": cash(run, "CNY"),
                   "all of it in dollars": round(_worth(run, looks) - MONEY)},
        "times it changed a side": len(instance(run, IDEA).trades),
        "most it held of gold itself, ounces": float(max(map(abs, _net_ounces(run)))),
    }  # fmt: skip


#: What Shanghai charges a day for putting delivery off: a part in seven thousand or so.
WAITS = "0.00015"
SWEEP = D(2_000_000)


@E.iteration(
    why="Gold rose, so Shanghai's short lost yuan all year and London's long won dollars. The "
    "yuan were owed to nobody in particular, at no interest; and they too have a price.",
    changed="Yuan are bought, or sold, whenever two million of them are owed or had; and "
    "Shanghai's own charge for putting delivery off is paid, by whichever side the metal is short "
    "of. Each currency's cash is held to the trades, by hand.",
    remains="Every quote is dealt at, and Shanghai is assumed to be open when it is wanted.",
)
def test_3_whose_yuan() -> Results:
    looks = year()
    told: dict[str, object] = {}
    for name, sweeps, waits in (
        ("its yuan left as they are", None, "0"),
        ("turned into dollars", SWEEP, "0"),
        ("and Shanghai's charge paid", SWEEP, WAITS),
    ):
        run = play(book_of(looks, waits=waits), partial(Ounces, sweeps=sweeps), "quotes")
        made = _by_hand(run, looks, waits)
        assert (cash(run) - MONEY, cash(run, "CNY")) == (made["USD"], made["CNY"])
        told[name] = {
            "earned in both, dollars": round(_worth(run, looks) - MONEY),
            "yuan at the end": round(cash(run, "CNY")),
            "times yuan were dealt": len(bought(run, YUAN)),
        }
    return told


#: Each city's own quotes, and what a broker takes of a contract, or of an ounce.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("0.02")), NoFee(), NoTax()
)


def _while_shut(run: RunState, looks: tuple[Look, ...]) -> tuple[int, Decimal]:
    """The looks it held Shanghai through while it was shut for a holiday, and the most its
    account fell from its last look before to any of them, in dollars."""

    lots = bought(run, SHANGHAI)
    points = {point.timestamp: point.total_equity for point in run.pipeline.portfolio_snapshots}
    worst, looked, before = D(0), 0, None
    for look in looks:
        held = sum((units for when, units, _, _ in lots if when <= look.at), D(0))
        if CHINA.local_datetime(look.at).date() in NEW_YEAR | GOLDEN_WEEK:
            if held and before is not None:
                looked += 1
                worst = min(worst, points[look.at] - before)
        else:
            before = points[look.at]
    return looked, worst


@E.iteration(
    why="In the last days of January Shanghai shuts for a week, and London does not. Half of a "
    "hedge is then marked and charged for every day, and the other half stands where it was.",
    changed="The quotes' two sides and the brokers paid, in an account with little to spare: over "
    "Shanghai's holidays with its contracts, and out of them before each.",
    remains="One year's gold.",
    found=("V45-F73",),
)
def test_4_one_city_is_shut() -> Results:
    told = {}
    for name, shut in (("through Shanghai's holidays", False), ("out before each", True)):
        earned, looked, worst, called, alone = D(0), 0, D(0), 0, D(0)
        for seed in SEEDS[:3]:
            looks = year(seed)
            money = D(2_100_000)
            book = book_of(looks, costs=DEALT, apart=True, waits=WAITS, money=money)
            run = play(book, partial(Ounces, ounces=5000, sweeps=SWEEP, shut=shut), "quotes")
            earned += _worth(run, looks) - money
            held, fell = _while_shut(run, looks)
            looked, worst = looked + held, min(worst, fell)
            called += sum(isinstance(e, MarginCall) for e in run.pipeline.risk.events)
            alone = max(alone, *map(abs, _net_ounces(run)))
        told[name] = {
            "earned in three years, dollars": round(earned),
            "looks with its contracts while it was shut": looked,
            "furthest the account fell over one, dollars": round(worst),
            "called for margin": called,
            "most it held of gold itself, ounces": round(alone),
        }
    return told


SEEDS = (24, 25, 26)


@E.iteration(
    why="A gap that returns was drawn, and six years of it. What is the engine's is that three "
    "venues, two currencies and a week's silence come out the same whoever runs them.",
    changed="Two widths and two half years' gold, each gap straying half as far or half again; "
    "and one year through every driver, stopped in the middle and gone on with.",
    remains="A gap in Shanghai that closes only when a quota is given is not one that returns.",
)
def test_5_gaps_of_other_widths() -> Results:
    table = {}
    for strays in (0.5, 1.0, 1.5):
        for beyond in (6.0, 12.0):
            made = D(0)
            for seed in SEEDS[:2]:
                looks = year(seed, strays=strays)[:390]
                book = book_of(looks, costs=DEALT, apart=True, waits=WAITS)
                run = play(book, partial(Ounces, beyond=beyond, sweeps=SWEEP, shut=True), "quotes")
                made += _worth(run, looks) - MONEY
            table[f"gaps of {strays}, dealt beyond {beyond:g}"] = round(made)
    looks = year()[:200]
    book = book_of(looks, costs=DEALT, apart=True, waits=WAITS)
    run = play_everywhere(book, partial(Ounces, sweeps=SWEEP), "quotes")
    return {"earned in two half years, dollars": table,
            "through every driver, to April, dollars": round(_worth(run, looks) - MONEY),
            }  # fmt: skip
