"""S45-35: what a company's two prices, in Lagos and in London, say of the naira."""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal
from functools import partial
from itertools import pairwise
from typing import Any, ClassVar, Final

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledFixing
from alphalab.conventions import (
    BusinessDayConvention,
    Tenor,
    add_business_days,
    subtract_business_days,
)
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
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
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule, NdfFixing
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    Book,
    D,
    Draw,
    ask,
    bought,
    cash,
    held,
    hours,
    instance,
    known,
    play,
    play_everywhere,
    points,
    quote,
    share,
    spot,
    to_grid,
)

E = Experiment(
    35,
    "What a company's two prices, in Lagos and in London, say of the naira",
    hypothesis="A company's share in Lagos and its receipt in London are one thing, so the two "
    "prices are an exchange rate. Where the central bank holds its own rate elsewhere, the two "
    "say what a dollar is worth to those who cannot buy one, and where it will have to let it go.",
    rationale="Whoever in Lagos wants dollars and is given none buys what is worth dollars.",
    markets=("Nigeria", "Saudi Arabia", "United Kingdom"),
    instruments="One company's shares in Lagos, in naira, and another's in Riyadh, in riyals; the "
    "receipts for each in London, in dollars; and dollars in naira and in riyals four weeks on, "
    "settled in dollars.",
    data="Simulated: eighteen months of every day, each city open on its own. The riyal is held "
    "and holds. The naira is held, and is let go now and then, sooner the further it is from "
    "what the shares say.",
    conventions=("M21", "M26", "M56", "M57"),
    construction="Dollars bought four weeks on where the two prices say they are dear, by a "
    "company in Lagos; and the same asked of one in Riyadh.",
    execution="At the dealers' rate every fourth week. The receipts by turning them into shares.",
    risk_and_accounting="What a forward pays is a difference, in dollars, at the rate of the day "
    "it is fixed. Naira can be had for shares any day, and dollars for naira once in two months.",
    limitations="Both companies' two prices differ by nothing but the currency and the hour.",
)

DAYS: Final = tuple(date(2023, 1, 1) + timedelta(days=n) for n in range(546))


def _stamp(day: date, clock: str) -> float:
    hour, minute = map(int, clock.split(":"))
    return (day - date(1970, 1, 1)).days * 86_400.0 + hour * 3600 + minute * 60


@dataclass(frozen=True, slots=True)
class City:
    """Where a company's shares are, on what days, and the hour they close, in UTC."""

    currency: str
    days: tuple[int, ...]
    closes: str


#: Riyadh's week is from Sunday to Thursday. Each closes at its own hour.
LAGOS, RIYADH = City("NGN", (0, 1, 2, 3, 4), "13:30"), City("SAR", (6, 0, 1, 2, 3), "12:00")
CITIES = {"LAGOS": LAGOS, "RIYADH": RIYADH}
LONDON_CLOSES, TOGETHER, DEALT_AT = "16:00", "11:00", "13:00"
#: How many shares a receipt is for.
SHARES = {"LAGOS": 50, "RIYADH": 4}


@dataclass(frozen=True, slots=True)
class World:
    """The rates a day, and what each company's share was worth in dollars, by the hour."""

    official: tuple[float, ...]
    #: What a dollar is to those who cannot have one, over the official rate.
    beyond: tuple[float, ...]
    worth: Mapping[str, Mapping[tuple[date, str], float]]
    off: Mapping[tuple[str, date, str], float]


PEG: Final = 3.75
NOTHING: Final = D(0)


@functools.cache
def world(seed: int = 35, *, lets_go: bool = True) -> World:
    draw = Draw(seed)
    rate, beyond, official, over = 460.0, 0.05, [], []
    for day in DAYS:
        if day.weekday() < 5:
            rate *= 1.0002
            beyond = max(0.0, beyond + 0.0022 + draw.normal(0.006))
            if lets_go and draw.chance(max(0.0, beyond - 0.15) * 0.06):
                rate, beyond = rate * (1 + 0.95 * beyond), 0.05 * beyond
        official.append(rate)
        over.append(beyond)
    worth: dict[str, dict[tuple[date, str], float]] = {}
    off = {}
    clocks = ("11:00", "12:00", "13:30", "16:00")
    for name, price in (("LAGOS", 0.9), ("RIYADH", 9.0)):
        worth[name] = {}
        for day in DAYS:
            for clock in clocks:
                price *= 1 + draw.normal(0.008)  # news comes at every hour, and on every day
                worth[name][day, clock] = price
                off[name, day, clock] = 1 + draw.normal(0.005)
    return World(tuple(official), tuple(over), worth, off)


def local(seen: World, name: str, day: date, clock: str) -> float:
    """What a share is at home, in its money."""

    n = (day - DAYS[0]).days
    rate = seen.official[n] * (1 + seen.beyond[n]) if name == "LAGOS" else PEG
    return seen.worth[name][day, clock] * rate * seen.off[name, day, clock]


# -- what is dealt ---------------------------------------------------------------

SOURCE = "the central bank"
#: The days each currency's banks are open: the riyal's from Sunday to Thursday.
BANKS = {
    "USD": hours("USD", "UTC", ("00:00", "23:59")),
    "NGN": hours("NGN", "UTC", ("00:00", "23:59")),
    "SAR": hours("SAR", "UTC", ("00:00", "23:59"), days=RIYADH.days),
}


def outright(currency: str) -> InstrumentRecord:
    """Dollars for a currency four weeks on, fixed two business days before, paid in dollars."""

    both = (currency, "USD")
    return InstrumentRecord(
        f"USD{currency}4W", AssetType.FOREX, "XFXV", currency,
        terms=FxTerms("USD", currency, FxKind.NDF, FxValueDateRule(
            2, both, both, tenor=Tenor.parse("4W"), convention=BusinessDayConvention.FOLLOWING,
            end_of_month=False,
        ), NdfFixing("USD", 2, SOURCE)),
    )  # fmt: skip


FORWARDS = {currency: outright(currency) for currency in ("NGN", "SAR")}
NAIRA = spot("USD", "NGN")
VENUES = {"LAGOS": "XNSA", "RIYADH": "XSAU"}
SHARE = {name: share(name, VENUES[name], city.currency) for name, city in CITIES.items()}
#: A receipt is turned into its shares for five cents, and they are there in three days.
RECEIPT = {
    name: share(f"{name}-DR", "XLON", "USD", conversion=ConversionTerms(
        (ConversionComponent(SHARE[name].asset_id, D(SHARES[name])),), cash_currency="USD",
        fee_per_unit=D("0.05"), settles=SettlementRule(SettlementBasis.TRADING_DAYS, 3),
    )) for name in CITIES
}  # fmt: skip
ZONES = {
    "XNSA": hours("XNSA", "Africa/Lagos", ("09:30", "14:30")),
    "XSAU": hours("XSAU", "Asia/Riyadh", ("10:00", "15:00"), days=RIYADH.days),
    "XLON": hours("XLON", "Europe/London", ("08:00", "16:30")),
}


@functools.cache
def fixed_on(currency: str, day: date) -> date:
    """The day a deal made on ``day`` is fixed: two business days before it is paid."""

    both = (BANKS[currency], BANKS["USD"])
    far = add_business_days(day, 2, both) + timedelta(weeks=4)
    while not all(each.is_trading_day(far) for each in both):
        far += timedelta(days=1)
    return subtract_business_days(far, 2, both)


def rate_on(seen: World, currency: str, day: date) -> Decimal:
    """What the central bank says a dollar is on a day."""

    if currency == "SAR":
        return D("3.7500")
    return to_grid(seen.official[(day - DAYS[0]).days], "0.01")


def outright_rate(seen: World, currency: str, day: date) -> Decimal:
    """What dealers ask for a dollar four weeks on: interest, and a tenth of what they fear."""

    n = (day - DAYS[0]).days
    if currency == "SAR":
        return to_grid(PEG * 1.0005, "0.0001")
    return to_grid(seen.official[n] * 1.0092 * (1 + 0.10 * seen.beyond[n]), "0.01")


def _open(day: date, days: tuple[int, ...]) -> bool:
    return day.weekday() in days


@functools.cache
def shown(seed: int = 35, *, lets_go: bool = True, half: float = 0.0) -> tuple[Any, ...]:
    """Each day, what is open at eleven, each city's close, and the dealers' rates.

    ``half`` is half of what dealers keep between buying dollars forward and selling them.
    """

    seen, made = world(seed, lets_go=lets_go), []

    def at_(
        record: InstrumentRecord, day: date, clock: str, price: Decimal, off: Decimal = NOTHING
    ) -> None:
        made.append(quote(record, _stamp(day, clock), price - off, price + off, 10**9))

    for day in DAYS:
        for name, city in CITIES.items():
            for clock in (TOGETHER, city.closes):
                if _open(day, city.days):
                    at_(SHARE[name], day, clock, to_grid(local(seen, name, day, clock)))
            for clock in (TOGETHER, LONDON_CLOSES):
                if _open(day, LAGOS.days):
                    dollars = seen.worth[name][day, clock] * SHARES[name]
                    at_(RECEIPT[name], day, clock, to_grid(dollars))
        if _open(day, LAGOS.days):
            for currency, forward in FORWARDS.items():
                rate = outright_rate(seen, currency, day)
                at_(forward, day, DEALT_AT, rate, to_grid(float(rate) * half, "0.0001"))
    return tuple(made)


#: The days forwards are dealt on: every fourth Monday, once there is a quarter to look back on.
DEALS: Final = tuple(
    day for n, day in enumerate(each for each in DAYS if each.weekday() == 0)
    if n >= 8 and n % 4 == 0
)[:-2]  # fmt: skip
MONEY, EACH = D(5_000_000), D(1_000_000)


class Compares(KeepsState):
    """Every fourth Monday, buys dollars forward where a company's two prices say they are dear.

    Args:
        since: How far beyond the official rate the two prices are before it deals.
        together: Reads both prices at one hour, on days both cities are open; or the last close
            of each, whenever it was.
        days: How many such readings it takes the average of.
        size_of: How many dollars to buy, by how far beyond the official rate the two prices are
            and how far the dealers' rate is.
    """

    KEEPS: ClassVar[tuple[str, ...]] = ("closes", "eleven", "gaps", "official", "said")

    def __init__(
        self, since: float, *, together: bool = True, days: int = 5,
        size_of: Callable[[float, float], Decimal] = lambda beyond, asked: EACH,
    ) -> None:  # fmt: skip
        self.since, self.together, self.days, self.size_of = since, together, days, size_of
        self.official: dict[str, float] = {}
        #: The last price of each at its own close, and the last at eleven with its day.
        self.closes: dict[str, float] = {}
        self.eleven: dict[str, tuple[int, float]] = {}
        #: How far beyond the official rate each company's two prices were, each day it was read.
        self.gaps: dict[str, list[float]] = {name: [] for name in CITIES}
        #: What it went by when it dealt: the day, the currency and how far beyond.
        self.said: list[tuple[date, str, float]] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.official[event.record.subject] = float(event.record.value)
        return ()

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.quote.asset_id, event.quote.timestamp
        price, today = float(event.quote.bid + event.quote.ask) / 2, int(now // 86_400)
        if now % 86_400 == 11 * 3600:
            self.eleven[one] = today, price
            return ()
        if one not in DOLLARS:
            self.closes[one] = price
            return ()
        currency, name = DOLLARS[one]
        self._read(name, currency, today)
        day = date(1970, 1, 1) + timedelta(days=today)
        recent = self.gaps[name][-self.days :]
        if day not in DEALS or len(recent) < self.days:
            return ()
        beyond = sum(recent) / len(recent)
        if abs(beyond) < self.since:
            return ()
        self.said.append((day, currency, beyond))
        size = self.size_of(beyond, price / self.official[currency] - 1)
        return (ask(FORWARDS[currency], size if beyond > 0 else -size, now),) if size else ()

    def _read(self, name: str, currency: str, today: int) -> None:
        home, there = SHARE[name].asset_id, RECEIPT[name].asset_id
        if self.together:
            pair = self.eleven.get(home, (0, 0.0)), self.eleven.get(there, (0, 0.0))
            if any(when != today for when, _ in pair):
                return
            shares, receipt = pair[0][1], pair[1][1]
        elif home in self.closes and there in self.closes:
            shares, receipt = self.closes[home], self.closes[there]
        else:
            return
        self.gaps[name].append(shares * SHARES[name] / receipt / self.official[currency] - 1)


DOLLARS = {FORWARDS["NGN"].asset_id: ("NGN", "LAGOS"), FORWARDS["SAR"].asset_id: ("SAR", "RIYADH")}


#: What dealers keep each way of a forward in naira or riyals.
KEPT = 0.003
DEALERS = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), FixedCommission(D(0)), NoFee(), NoTax()
)


def book_of(
    seed: int = 35, *, lets_go: bool = True, half: float = 0.0, **more: Any
) -> Book:  # fmt: skip
    seen = world(seed, lets_go=lets_go)
    rates, fixings, said = [], [], []
    for day in DAYS:
        for currency, city in (("NGN", LAGOS), ("SAR", RIYADH)):
            if not _open(day, city.days):
                continue
            rate, when = rate_on(seen, currency, day), _stamp(day, "09:00")
            one = FxRate("USD", currency, rate, when, SOURCE)
            back = FxRate(currency, "USD", (1 / rate).quantize(D("1E-12")), when, SOURCE)
            rates += [one, back]
            fixings.append(ScheduledFixing(FORWARDS[currency].asset_id, one, when))
            said.append((currency, "official", rate, _stamp(day, "00:00"), when))
    schedule = RunSchedule.of(rates=rates, fixings=fixings, observations=known("rates", said))
    return Book(
        [*SHARE.values(), *RECEIPT.values(), *FORWARDS.values(), *more.pop("records", ())],
        [*shown(seed, lets_go=lets_go, half=half), *more.pop("data", ())], cash=MONEY,
        costs=DEALERS if half else FREE,
        settles=frozenset({"NGN", "SAR"}), schedule=schedule, timing=FillTiming.SAME_EVENT,
        calendars=VenueCalendars({"XFXV": FX_VENUE, **BANKS, **ZONES}), **more,
    )  # fmt: skip


class Turns(Compares):
    """Buys the company in London and sells it in Lagos, for naira it has to wait to change.

    While the two prices are ``since`` apart it buys a receipt for each dollar it has to spend,
    turns them into shares, sells those as Lagos will take them, and waits for the central bank.

    Args:
        hedged: Buys dollars four weeks on for the naira it takes, each day it takes some, and
            again for what it still has when they are fixed.
    """

    KEEPS = (*Compares.KEEPS, "covered", "spent")
    #: What it spends each time, and the most shares it sells a day.
    SPENDS, A_DAY = D(1_000_000), D(250_000)

    def __init__(self, since: float, *, hedged: bool) -> None:
        super().__init__(since)
        self.hedged = hedged
        #: The last day it bought receipts on.
        self.spent = 0
        #: The naira it has dollars forward for, and the day each lot is fixed.
        self.covered: list[tuple[date, Decimal]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.quote.asset_id, event.quote.timestamp
        super().on_quote(context, event)  # which reads the two prices; what it asks is not asked
        if one == NAIRA.asset_id:
            dollars = (context.portfolio.cash("NGN") / event.quote.ask).quantize(D(1), ROUND_DOWN)
            return (ask(NAIRA, dollars, now),) if dollars > 0 else ()
        if now % 86_400 == 11 * 3600:
            return self._trade(context, one, now)
        if one == FORWARDS["NGN"].asset_id and self.hedged:
            day = date(1970, 1, 1) + timedelta(days=int(now // 86_400))
            self.covered = [each for each in self.covered if each[0] > day]
            bare = context.portfolio.cash("NGN") - sum((each[1] for each in self.covered), D(0))
            dollars = (bare / event.quote.ask / 1000).quantize(D(1), ROUND_DOWN) * 1000
            if dollars >= 50_000:
                self.covered = [*self.covered, (fixed_on("NGN", day), dollars * event.quote.ask)]
                return (ask(FORWARDS["NGN"], dollars, now),)
        return ()

    def _trade(self, context: Any, one: str, now: float) -> Iterable[Intent]:
        receipt, shares = RECEIPT["LAGOS"], SHARE["LAGOS"]
        today = int(now // 86_400)
        if one == shares.asset_id:
            most = min(self.A_DAY, context.portfolio.sellable(one))
            return (ask(shares, -most, now),) if most else ()
        recent = self.gaps["LAGOS"][-self.days :]
        if one != receipt.asset_id:
            return ()
        owned = context.holdings.quantity(one)
        if owned:
            return (Intent(IDEA, one, owned, kind=IntentKind.CONVERT, timestamp=now),)
        if (
            len(recent) < self.days or sum(recent) / len(recent) < self.since
            or today - self.spent < 60 or context.portfolio.cash("USD") < self.SPENDS
        ):  # fmt: skip
            return ()
        self.spent = today
        price = context.market.price(one)
        return (ask(receipt, (self.SPENDS / price).quantize(D(1), ROUND_DOWN), now),)


def allotted(seed: int = 35, *, lets_go: bool = True) -> tuple[Any, ...]:
    """The days the central bank sells dollars for naira: one in every sixty, at its own rate."""

    seen, made = world(seed, lets_go=lets_go), []
    for n in range(60, len(DAYS), 60):
        day = DAYS[n]
        while day.weekday() >= 5:
            day += timedelta(days=1)
        rate = rate_on(seen, "NGN", day)
        made.append(quote(NAIRA, _stamp(day, "12:30"), rate, rate, 10**9))
    return tuple(made)


TOPICS = ("quotes", "observations")


def by_hand(run: RunState, seen: World) -> dict[str, float]:
    """What each currency's deals paid: dollars bought at a rate, and sold at the one fixed."""

    made = {}
    for currency, forward in FORWARDS.items():
        total = D(0)
        for stamp, units, rate, _ in bought(run, forward):
            day = date(1970, 1, 1) + timedelta(days=int(stamp // 86_400))
            fixed = rate_on(seen, currency, fixed_on(currency, day))
            total += (units * (fixed - rate) / fixed).quantize(D("0.01"))
        made[currency] = round(float(total), 2)
    assert abs(sum(made.values()) - float(points(run)[-1].total_equity - MONEY)) < 0.05
    return made


def _dearer(beyond: float, asked: float) -> Decimal:
    """Dollars enough that what the dealers ask over the official rate comes to 15,000 of them,
    a million at most, and none where they ask a third of what the prices say."""

    if asked > beyond / 3:
        return D(0)
    return min(EACH, to_grid(15_000 / max(asked, 0.01), "1000"))


def _read(seed: int, make: Callable[[], Compares], **more: Any) -> tuple[dict[str, Any], RunState]:
    """A run, what its deals paid by hand and when they were made."""

    run = play(book_of(seed, **more), make, *TOPICS)
    paid = by_hand(run, world(seed, lets_go=more.get("lets_go", True)))
    said = instance(run, IDEA).said
    return {
        "made, dollars": paid,
        "deals": {currency: sum(each[1] == currency for each in said) for currency in FORWARDS},
    }, run


@E.iteration(
    why="A company's price in Lagos over its price in London is naira for a dollar; in Riyadh, "
    "riyals.",
    changed="The last close of each city, whenever it was; and a million dollars bought four weeks "
    "on, or sold, wherever the two are three hundredths from the official rate.",
    remains="Riyadh is shut on a Friday and London on a Sunday, and by a Monday one of the two "
    "prices is three days older than the other.",
)
def test_1_the_last_close_of_each() -> Results:
    read, run = _read(35, partial(Compares, 0.03, together=False, days=1))
    gaps = instance(run, IDEA).gaps
    return {
        **read,
        "of Mondays dealt on": len(DEALS),
        "days the riyal looked three hundredths off": sum(abs(g) > 0.03 for g in gaps["RIYADH"]),
        "of days": len(gaps["RIYADH"]),
    }


@E.iteration(
    why="A price at four on a Friday and one at noon on a Monday are not two prices of one thing.",
    changed="Both read at eleven, on the days both cities are open, and five such readings "
    "together; and the naira's nearness to what it was let go to, for how far the two said.",
    remains="Three hundredths is always so of the naira, and the dealers are paid every month.",
)
def test_2_both_at_eleven() -> Results:
    read, run = _read(35, partial(Compares, 0.03))
    seen, gaps = world(35), instance(run, IDEA).gaps
    both = [day for day in DAYS if _open(day, LAGOS.days)]
    far = [
        abs(gap - seen.beyond[(day - DAYS[0]).days])
        for day, gap in zip(both, gaps["LAGOS"], strict=True)
    ]
    let_go = [
        n for n, (a, b) in enumerate(pairwise(seen.official), 1) if b / a > 1.05
    ]  # fmt: skip
    return {
        **read,
        "days the riyal looked three hundredths off": sum(abs(g) > 0.03 for g in gaps["RIYADH"]),
        "of days": len(gaps["RIYADH"]),
        "the naira is beyond, read within": max(far),
        "let go by, and read the day before": [
            [round(seen.official[n] / seen.official[n - 1] - 1, 3),
             round(gaps["LAGOS"][both.index(DAYS[n]) - 1], 3)]
            for n in let_go
        ],
    }  # fmt: skip


@E.iteration(
    why="A held currency is let go when it is far from where it should be, and dealers ask more "
    "the further it is. What they ask is gone if the month is quiet.",
    changed="Dollars bought only where the two prices are fifteen hundredths beyond and the "
    "dealers ask less than a third of that; so many that a quiet month costs fifteen thousand; "
    "and three thousandths kept by the dealers each way.",
    remains="Whoever buys dollars forward only waits. Whoever owns the company could act.",
)
def test_3_what_waiting_costs() -> Results:
    table = {}
    for what, since, size_of in (
        ("a million, from three hundredths", 0.03, lambda beyond, asked: EACH),
        ("a million, from fifteen", 0.15, lambda beyond, asked: EACH),
        ("by what a quiet month costs", 0.15, _dearer),
    ):
        made = []
        for seed in (35, 36, 37):
            read, _ = _read(seed, partial(Compares, since, size_of=size_of), half=KEPT)
            made.append(
                {"made": round(read["made, dollars"]["NGN"]), "deals": read["deals"]["NGN"]}
            )
        table[what] = made
    return table


@E.iteration(
    why="The company is a quarter dearer in Lagos than in London. Buy it in one and sell it in the "
    "other, and what is made is naira, which the central bank changes one day in sixty.",
    changed="A million dollars of receipts bought when the two are fifteen hundredths apart, "
    "turned into shares for five cents each, there in three days, and sold a quarter of a million "
    "a day; the naira kept until the next day the bank sells dollars; and the same with dollars "
    "bought four weeks on for what is kept.",
    remains="The bank has as many dollars as it is asked for, on the day it has any.",
    found=("V45-F87",),
)
def test_4_naira_that_must_wait() -> Results:
    table = {}
    for what, hedged in (("the naira kept", False), ("and covered", True)):
        made = []
        for seed in (35, 36, 37):
            run = play(
                book_of(seed, half=KEPT, records=(NAIRA,), data=allotted(seed)),
                partial(Turns, 0.15, hedged=hedged),
                *TOPICS,
            )
            seen, there = world(seed), bought(run, RECEIPT["LAGOS"])
            made.append({
                "made": round(_turned(run, seen)),
                "times it bought": len(there),
                "of it, on dollars forward": round(_forwards(run, seen)),
            })  # fmt: skip
        table[what] = made
    return table


def _forwards(run: RunState, seen: World) -> float:
    """What the dollars bought forward paid."""

    paid = 0.0
    for stamp, units, rate, _ in bought(run, FORWARDS["NGN"]):
        day = date(1970, 1, 1) + timedelta(days=int(stamp // 86_400))
        if fixed_on("NGN", day) <= DAYS[-1]:
            fixed = rate_on(seen, "NGN", fixed_on("NGN", day))
            paid += float((units * (fixed - rate) / fixed).quantize(D("0.01")))
    return paid


def _turned(run: RunState, seen: World) -> float:
    """What it made, from what it paid and was paid in each money, and by the account's books."""

    receipt = RECEIPT["LAGOS"]
    spent = sum((units * price for _, units, price, _ in bought(run, receipt)), D(0))
    turned = sum((units for _, units, _, _ in bought(run, receipt)), D(0)) - held(run, receipt)
    taken = -sum((units * price for _, units, price, _ in bought(run, SHARE["LAGOS"])), D(0))
    changed = bought(run, NAIRA)
    naira = taken - sum((units * rate for _, units, rate, _ in changed), D(0))
    dollars = sum((units for _, units, _, _ in changed), D(0)) - spent - turned * D("0.05")
    # What it has still to turn or to sell is worth its last price.
    prices = run.pipeline.market_prices
    dollars += held(run, receipt) * prices[receipt.asset_id]
    naira_left = naira + held(run, SHARE["LAGOS"]) * prices[SHARE["LAGOS"].asset_id]
    made = float(dollars + naira_left / rate_on(seen, "NGN", DAYS[-1])) + _forwards(run, seen)
    assert cash(run, "NGN") == naira.quantize(D("0.01"))
    assert abs(made - float(points(run)[-1].total_equity - MONEY)) < 1
    return made


@E.iteration(
    why="Three histories are three, and in all of them the naira is let go. A bank may hold, for "
    "eighteen months and longer, what it says it will.",
    changed="Three more histories; two of the first with a naira that is never let go, however "
    "far it is; and all of it through every driver, stopped with shares on their way to Lagos.",
    remains="A bank that lets the naira go and shuts the door on whoever holds it.",
)
def test_5_if_it_never_lets_go() -> Results:
    table: dict[str, object] = {}
    for what, seeds, lets_go in (("three more", (38, 39, 40), True),
                                 ("never let go", (35, 36), False)):  # fmt: skip
        buys, turns = [], []
        for seed in seeds:
            read, _ = _read(seed, partial(Compares, 0.15, size_of=_dearer), half=KEPT,
                            lets_go=lets_go)  # fmt: skip
            buys.append(round(read["made, dollars"]["NGN"]))
            run = play(
                book_of(seed, half=KEPT, lets_go=lets_go, records=(NAIRA,),
                        data=allotted(seed, lets_go=lets_go)),
                partial(Turns, 0.15, hedged=True), *TOPICS,
            )  # fmt: skip
            turns.append(round(_turned(run, world(seed, lets_go=lets_go))))
        table[what] = {"dollars bought forward": buys, "the company turned, and covered": turns}
    run = play_everywhere(
        book_of(36, half=KEPT, records=(NAIRA,), data=allotted(36)),
        partial(Turns, 0.15, hedged=True),
        *TOPICS,
    )
    return {**table, "through every driver": round(points(run)[-1].total_equity - MONEY)}
