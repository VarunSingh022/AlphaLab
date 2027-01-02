"""S45-20: sell dollars an hour before every hedged fund must."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from statistics import median
from typing import Any

from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan, RunSchedule
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoTax,
    QuotedHalfSpread,
    SquareRootImpact,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxLine, FxTerms, FxValueDateRule
from alphalab.portfolio.fx import FxRate
from alphalab.research.sharpe_inference import probabilistic_sharpe_ratio
from alphalab.risk import CurrencyLimit, MarginLimit
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    WIDE,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    instance,
    known,
    money,
    play,
    play_everywhere,
    quote,
    recorded_rates,
    to_grid,
)

E = Experiment(
    20,
    "Sell dollars an hour before every hedged fund must",
    hypothesis="After a month in which American shares did better than a country's own, its "
    "hedged funds hold more dollars than they have sold forward. They all sell the difference at "
    "four o'clock in London on the month's last day. The dollar falls in the hour before, and "
    "half of it comes back in the hour after.",
    rationale="A fund is measured at the rate fixed then, so it deals at that rate whatever it "
    "costs. Who deals before it is paid for not having to.",
    markets=("United Kingdom", "United States", "Euro area", "Japan", "Australia"),
    instruments="The euro and the Australian dollar in American ones, and the dollar in yen, each "
    "for two business days on.",
    data="Recorded: the Federal Reserve's noon rates of the week each month of 2023 to 2025 ends "
    "in, for the level of each. Simulated: the month's return of each country's shares, and the "
    "quotes of its last afternoon, in which the dollar falls before the fix by two hundredths of "
    "a percent for each percent American shares did better, and half of that comes back.",
    conventions=("M41", "M42"),
    construction="Dollars sold for a currency, or bought, as far as its shares were behind or "
    "ahead: five million for each percent, and twenty at the most.",
    execution="In at three in London and out in the five minutes the rate is fixed in, by order, "
    "in pieces.",
    risk_and_accounting="A dealer's credit in both currencies of each pair, and no currency left "
    "over when the day ends.",
    limitations="The size of the drift is this simulation's. Everyone has heard of it, and it may "
    "be gone.",
)

LONDON = partial(at, "Europe/London")
MONEY, MILLION = D(3_000_000), D(1_000_000)
HOMES = {"EUR": "Europe", "JPY": "Japan", "AUD": "Australia"}
CREDIT = {"EUR": D(200_000_000), "USD": D(200_000_000), "AUD": D(300_000_000),
          "JPY": D(30_000_000_000)}  # fmt: skip


def pair(base: str, in_: str) -> InstrumentRecord:
    """A pair for two business days on, in a dealer's credit both ways."""

    dates = FxValueDateRule(2, (base, in_), (base, in_))
    lines = [FxLine(currency, CREDIT[currency]) for currency in (base, in_)]
    return InstrumentRecord(
        base + in_, AssetType.FOREX, "XFXV", in_,
        terms=FxTerms(base, in_, FxKind.SPOT, dates, None, *lines),
    )  # fmt: skip


PAIRS = {"EUR": pair("EUR", "USD"), "JPY": pair("USD", "JPY"), "AUD": pair("AUD", "USD")}
NAMES = {record.asset_id: home for home, record in PAIRS.items()}
STEP = {"EUR": "0.00001", "JPY": "0.001", "AUD": "0.00001"}
#: Half of a dealer's spread, a fraction of the price.
HALF = {"EUR": 0.00001, "JPY": 0.000012, "AUD": 0.00002}
#: What a week of each moves, a fraction: a tenth of a percent in an hour, and a little more.
HOURLY = {"EUR": 0.0008, "JPY": 0.0010, "AUD": 0.0011}


def _last_days() -> tuple[date, ...]:
    """The last weekday of each month of the three years; Good Friday of 2024 is not one."""

    found = []
    for n in range(36):
        day = date(2023 + (n + 1) // 12, (n + 1) % 12 + 1, 1) - timedelta(days=1)
        while day.weekday() > 4 or day == date(2024, 3, 29):
            day -= timedelta(days=1)
        found.append(day)
    return tuple(found)


LAST_DAYS = _last_days()
#: Seconds from four o'clock: each five minutes from two to six, and each half minute while the
#: rate is fixed, from two and a half minutes before to two and a half after.
CLOCK = (*range(-7200, -299, 300), *range(-150, 151, 30), *range(300, 7201, 300))


@dataclass(frozen=True)
class Month:
    """A month's last afternoon.

    Attributes:
        on: The day.
        so_far: Each country's shares' return, America's among them, as far as three o'clock.
        whole: The same when New York has closed.
        middles: Each pair's price at each of ``CLOCK``.
    """

    on: date
    so_far: Mapping[str, float]
    whole: Mapping[str, float]
    middles: Mapping[str, tuple[float, ...]]

    def fixed(self, home: str) -> float:
        """The rate of the day: the middle one of those of the five minutes."""

        return median(p for t, p in zip(CLOCK, self.middles[home], strict=True) if abs(t) <= 150)


@functools.cache
def months(seed: int = 2020, drift: float = 0.0002, back: float = 0.5) -> tuple[Month, ...]:
    """``drift`` is what the dollar falls by for each percent America's shares were ahead."""

    draw, made = Draw(seed), []
    levels = {home: dict(recorded_rates(home)) for home in HOMES}
    for day in LAST_DAYS:
        so_far = {place: round(draw.normal(0.035) + 0.01, 4) for place in ("America", *HOMES)}
        whole = {p: round(r + (draw.normal(0.008) if p == "America" else 0), 4)
                 for p, r in so_far.items()}  # fmt: skip
        middles = {}
        for home in HOMES:
            start = float([v for on, v in sorted(levels[home].items()) if on <= day][-1])
            falls = drift * (so_far["America"] - so_far[home]) * 100
            # What is bought is the currency: a dollar that falls buys less yen and dearer euros.
            way = -1 if home == "JPY" else 1
            price, walk, before = [], 0.0, CLOCK[0]
            for t in CLOCK:
                walk += draw.normal(HOURLY[home] * math.sqrt((t - before) / 3600))
                before = t
                gone = min(max((t + 3600) / 3600, 0.0), 1.0)
                given = back * min(max(t / 3600, 0.0), 1.0)
                price.append(start * (1 + walk + way * falls * (gone - given)))
            middles[home] = tuple(price)
        made.append(Month(day, so_far, whole, middles))
    return tuple(made)


#: How an order out is worked through the five minutes: a piece every half minute.
OUT = AlgorithmAssignment(TWAP(10, Urgency.neutral()), 300.0, D(1000))
PLAN = ExecutionPlan(by_name=(("the fix", OUT),))


def book_of(
    seen: Sequence[Month], *, stamped: bool = False, spread: bool = True, brokerage: str = "0",
    impact: bool = False, plan: ExecutionPlan | None = None,
) -> Book:  # fmt: skip
    """``stamped`` gives each month's returns the date they are of, as a file does: the whole
    month's are then there at midnight of its last day. Otherwise each is known when it could be."""

    data, rates, returns = [], [], []
    for month in seen:
        begun, fix = LONDON(month.on, "00:00"), LONDON(month.on, "16:00")
        for home, record in PAIRS.items():
            for t, middle in zip(CLOCK, month.middles[home], strict=True):
                off = middle * HALF[home] if spread else 0.0
                data.append(quote(record, fix + t, to_grid(middle - off, STEP[home]),
                                  to_grid(middle + off, STEP[home]), 20_000_000))  # fmt: skip
            first = D(repr(round(month.middles[home][0], 6)))
            terms = record.terms
            assert isinstance(terms, FxTerms)
            for base, in_, rate in ((terms.base, terms.quote, first),
                                    (terms.quote, terms.base, 1 / first)):  # fmt: skip
                rates.append(FxRate(base, in_, rate, fix + CLOCK[0] - 60, "the dealers"))
        for place, far in month.so_far.items():
            if stamped:
                returns.append((place, "month", month.whole[place], begun, begun))
            else:
                returns.append((place, "month", far, fix - 3900, fix - 3900))
    costs = ExecutionCostModel(
        QuotedHalfSpread(), NoSlippage(),
        SquareRootImpact(D("0.0004")) if impact else NoImpact(),
        PercentageCommission(D(brokerage)), NoFee(), NoTax(),
    )  # fmt: skip
    # Of no currency but its own may more than sixty million dollars' worth be had, or owed.
    limits = replace(WIDE, margin=MarginLimit(D(100)),
                     currencies=(CurrencyLimit(None, max_net=D(60_000_000)),))  # fmt: skip
    return Book(
        tuple(PAIRS.values()), data, cash=MONEY, settles=frozenset(HOMES),
        timing=FillTiming.SAME_EVENT, costs=costs, execution=plan, limits=limits,
        schedule=RunSchedule.of(rates=rates, observations=known("share markets", returns)),
        calendars=VenueCalendars({"XFXV": FX_VENUE, "USD": money("USD"),
                                  **{c: money(c) for c in HOMES}}),
    )  # fmt: skip


class BeforeTheFix(KeepsState):
    """Wakes at three, deals each pair by how far its shares were behind, and is out by the fix.

    ``zone`` is whose three o'clock. ``sliced`` has each order out worked through the five minutes
    the rate is fixed in, by the run's plan; without it each is sent whole at four. ``home`` turns
    the yen that are left into dollars half an hour later.
    """

    KEEPS = ("returns", "day", "held", "bets")

    def __init__(self, *, zone: str = "Europe/London", sliced: bool = False,
                 each: int = 5_000_000, most: int = 20_000_000) -> None:  # fmt: skip
        self.zone, self.sliced, self.each, self.most = zone, sliced, each, most
        self.returns: dict[str, float] = {}
        self.day = date.min
        #: What each pair's order in was for, in its base, signed.
        self.held: dict[str, Decimal] = {}
        #: Of each order in: the day, the pair's home and its units.
        self.bets: list[tuple[date, str, Decimal]] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.returns[event.record.subject] = float(event.record.value)
        return ()

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.quote.timestamp
        day = FIXES.local_datetime(now).date()
        if day == self.day:
            return ()
        self.day = day
        return (self._wake("in", "15:00", now),)

    def _wake(self, why: str, clock: str, now: float) -> Intent:
        """Asks to be woken at a wall clock's time today."""

        seconds = at(self.zone, self.day, clock) - now
        return Intent(IDEA, why, D(repr(seconds)), timestamp=now, kind=IntentKind.WAKE)

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        if event.timer_id == "in":
            self.held = {home: units for home in HOMES if (units := self._units(context, home))}
            self.bets += [(self.day, home, units) for home, units in self.held.items()]
            out = self._wake("out", "15:57:30" if self.sliced else "16:00", now)
            return [out, *(self._order(home, units, now) for home, units in self.held.items())]
        if event.timer_id == "out":
            terms = OrderTerms(algorithm="the fix") if self.sliced else OrderTerms()
            leaves = (self._order(home, -units, now, terms) for home, units in self.held.items())
            return [self._wake("home", "16:30", now), *leaves]
        yen = context.portfolio.cash("JPY")
        dollars = to_grid(yen / context.market.price(PAIRS["JPY"].asset_id), "1000")
        return [self._order("JPY", dollars, now)] if dollars else []

    def _order(
        self, home: str, units: Decimal, now: float, terms: OrderTerms | None = None
    ) -> Intent:
        return Intent(IDEA, PAIRS[home].asset_id, units, terms=terms or OrderTerms(), timestamp=now)

    def _units(self, context: Any, home: str) -> Decimal:
        """What to buy of the pair's base: euros, and dollars less than none for yen."""

        ahead = (self.returns["America"] - self.returns[home]) * 100
        dollars = max(-self.most, min(self.most, ahead * self.each))
        if home == "JPY":
            return to_grid(-dollars, "10000")
        return to_grid(dollars / float(context.market.price(PAIRS[home].asset_id)), "10000")


FIXES = money("LONDON")
TOPICS = ("quotes", "observations", "timers")


def dollars(run: RunState, seen: Sequence[Month]) -> float:
    """What the account gained, yen at their last price."""

    yen = float(cash(run, "JPY")) / seen[-1].middles["JPY"][-1]
    assert all(abs(cash(run, c)) < 1 for c in ("EUR", "AUD"))
    return float(cash(run) - MONEY) + yen


def bets(
    run: RunState, seen: Sequence[Month]
) -> dict[tuple[date, str], tuple[float, float, float]]:
    """Each bet: its units, what it was dealt at on average, and what it came out at."""

    wanted = {(day, home): units for day, home, units in instance(run, IDEA).bets}
    found = {}
    for home, record in PAIRS.items():
        by_day: dict[date, list[tuple[Decimal, Decimal]]] = {}
        for stamp, units, price, _ in bought(run, record):
            by_day.setdefault(FIXES.local_datetime(stamp).date(), []).append((units, price))
        for day, fills in by_day.items():
            if (day, home) not in wanted:
                continue
            units, (first, *rest) = wanted[day, home], fills
            # What came after the whole of it had gone out is yen turned into dollars.
            left, paid = -units, 0.0
            for got, price in rest:
                took = got if abs(got) <= abs(left) else left
                paid += float(took * price)
                left -= took
            assert first[0] == units and left == 0
            found[day, home] = float(units), float(first[1]), paid / float(-units)
    return found


def judged(run: RunState, seen: Sequence[Month]) -> dict[str, Any]:
    """What the bets made, each in hundredths of a percent of what was dealt."""

    made = [
        (out / in_ - 1) * (1 if units > 0 else -1) for units, in_, out in bets(run, seen).values()
    ]
    return {
        "bets": len(made),
        "won, a part of them": sum(1 for m in made if m > 0) / len(made),
        "made on each, hundredths of a percent": 1e4 * math.fsum(made) / len(made),
        "earned, dollars": dollars(run, seen),
    }


def by_month(run: RunState, seen: Sequence[Month]) -> list[float]:
    """What each month's bets made, a part of the account's money, yen at the day's rate."""

    found = dict.fromkeys((month.on for month in seen), 0.0)
    for (day, home), (units, in_, out) in bets(run, seen).items():
        gained = units * (out - in_)
        found[day] += (gained / out if home == "JPY" else gained) / float(MONEY)
    return list(found.values())


#: What a venue asks of who takes its prices: two and a half dollars a million.
BROKERAGE = "0.0000025"


@E.iteration(
    why="Everyone's hedge is set right at one rate, on one day, and which way is known from the "
    "month's share prices.",
    changed="Each pair dealt at the middle at three o'clock by the month's returns from a file, "
    "and out at four.",
    remains="Three o'clock in Greenwich is four in London from April to October. And the file "
    "holds the whole month's returns, under its last day's date.",
)
def test_1_by_greenwich_and_a_file() -> Results:
    seen = months()
    run = play(
        book_of(seen, stamped=True, spread=False), partial(BeforeTheFix, zone="UTC"), *TOPICS
    )
    summer = [
        month.on for month in seen if LONDON(month.on, "12:00") != at("UTC", month.on, "12:00")
    ]
    made = bets(run, seen)
    earned = {
        name: math.fsum(1e4 * (out / in_ - 1) * (1 if units > 0 else -1)
                        for (day, _), (units, in_, out) in made.items()
                        if (day in summer) is which)
        / sum(1 for day, _ in made if (day in summer) is which)
        for name, which in (("winter", False), ("summer", True))
    }  # fmt: skip
    return {**judged(run, seen), "made on each by season, hundredths of a percent": earned}


@E.iteration(
    why="London keeps summer time, and its four o'clock with it. What a fund will do at four it "
    "works out from what is known at three.",
    changed="Woken by London's clock, and told of each month's returns as far as New York's first "
    "half hour has taken them.",
    remains="At the middle of a dealer's price, which is nobody's.",
)
def test_2_by_londons_clock() -> Results:
    seen = months()
    run = play(book_of(seen, spread=False), BeforeTheFix, *TOPICS)
    return judged(run, seen)


@E.iteration(
    why="Two spreads and two fees on every bet, and what the yen bets make is yen.",
    changed="Each dealer's bid and ask, a venue's fee, and the yen left each month turned into "
    "dollars half an hour after. Every balance worked out by hand.",
    remains="Twenty million at one price, in the minute when every fund is dealing.",
)
def test_3_two_spreads_and_two_fees() -> Results:
    seen = months()
    run = play(book_of(seen, brokerage=BROKERAGE), BeforeTheFix, *TOPICS)
    by_hand = {c: D(0) for c in ("USD", *HOMES)}
    fees = {c: D(0) for c in ("USD", *HOMES)}
    for record in PAIRS.values():
        terms = record.terms
        assert isinstance(terms, FxTerms)
        cent = D(1) if terms.quote == "JPY" else D("0.01")
        for _, units, price, _ in bought(run, record):
            fee = (abs(units) * price * D(BROKERAGE)).quantize(cent)
            by_hand[terms.base] += units
            by_hand[terms.quote] -= (units * price).quantize(cent) + fee
            fees[terms.quote] += fee
    for currency, amount in by_hand.items():
        assert cash(run, currency) == amount + (MONEY if currency == "USD" else 0)
    return {**judged(run, seen), "fees": {c: fee for c, fee in fees.items() if fee}}


@E.iteration(
    why="An order as large as all a dealer shows moves him. The rate the funds deal at is the "
    "middle of five minutes, and an order can be dealt over the same five.",
    changed="A price for size, by the square root of it. In by one order at three, which cannot "
    "wait; out by one at four, or worked by the plan in ten pieces through the five minutes.",
    remains="A drift of a size nobody has measured here.",
    found=("V45-F67",),
)
def test_4_out_in_ten_pieces() -> Results:
    seen, found = months(), {}
    fixed = {(month.on, home): month.fixed(home) for month in seen for home in HOMES}
    for name, plan in (("out by one order", None), ("out in ten pieces", PLAN)):
        run = play(
            book_of(seen, brokerage=BROKERAGE, impact=True, plan=plan),
            partial(BeforeTheFix, sliced=plan is not None), *TOPICS,
        )  # fmt: skip
        # Against the rate of the day: what was paid for getting out when everyone does.
        behind = [1e4 * (1 if units > 0 else -1) * (fixed[key] / out - 1)
                  for key, (units, _, out) in bets(run, seen).items()]  # fmt: skip
        mean = math.fsum(behind) / len(behind)
        found[name] = {
            **judged(run, seen),
            "orders in the market": len(run.pipeline.fills),
            "behind the fix, hundredths of a percent": mean,
            "give or take": math.sqrt(math.fsum((b - mean) ** 2 for b in behind) / len(behind)),
        }
    return found


@E.iteration(
    why="If the funds have learned to deal at other times, or all of this has been read by "
    "others, how small may the drift be before nothing is left?",
    changed="No drift, half of it, and all of it; each year and each pair by itself; the chance "
    "that what it made was no luck; and every driver, stopped with half an order dealt.",
    remains="Thirty-six afternoons. A drift half as large would need the afternoons of a decade "
    "to be told from luck.",
)
def test_5_how_small_a_drift_will_do() -> Results:
    swept = {}
    for name, drift in (("none", 0.0), ("half", 0.0001), ("all of it", 0.0002)):
        seen = months(drift=drift)
        run = play(book_of(seen, brokerage=BROKERAGE, impact=True, plan=PLAN),
                   partial(BeforeTheFix, sliced=True), *TOPICS)  # fmt: skip
        made = by_month(run, seen)
        swept[name] = {
            "earned, dollars": dollars(run, seen),
            "by year, a part of the money": [math.fsum(made[n : n + 12]) for n in (0, 12, 24)],
            "the chance that it earns anything": probabilistic_sharpe_ratio(
                made, 0.0
            ).probabilistic_sharpe,
        }
    some = months()[:8]
    play_everywhere(book_of(some, brokerage=BROKERAGE, impact=True, plan=PLAN),
                    partial(BeforeTheFix, sliced=True), *TOPICS)  # fmt: skip
    play_everywhere(book_of(some, brokerage=BROKERAGE, impact=True), BeforeTheFix, *TOPICS)
    return {"by how much of the drift there is": swept}
