"""S45-18: be paid for reais, rupees and won without ever holding any."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledFixing
from alphalab.conventions import (
    BusinessDayConvention,
    Tenor,
    add_business_days,
    subtract_business_days,
)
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
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule, NdfFixing
from alphalab.portfolio import (
    BalanceBasis,
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxCloseOut,
    FxForwardCurve,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
)
from alphalab.portfolio.fx import FxRate
from alphalab.research.sharpe_inference import probabilistic_sharpe_ratio
from alphalab.risk import CurrencyLimit, FxMarginCall, MarginLimit, RiskLimits
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    NIGHT,
    WIDE,
    Book,
    D,
    ask,
    at,
    bought,
    cash,
    hours,
    instance,
    money,
    months_of,
    overnight_interest,
    play,
    play_everywhere,
    policy_steps,
    quote,
    recorded_rates,
    spot,
    to_grid,
)

E = Experiment(
    18,
    "Be paid for reais, rupees and won without ever holding any",
    hypothesis="A currency whose interest is above the dollar's does not fall by as much as the "
    "difference, on average. Who is owed it by forward earns the difference and holds nothing.",
    rationale="Whoever lends in Brazil asks to be paid for the day the real falls by a tenth. The "
    "day comes, and the other days pay for it, with something left for whoever can bear both.",
    markets=("Brazil", "India", "South Korea", "United States"),
    instruments="The dollar in reais, in rupees and in won, for four weeks on, settled in dollars "
    "by the rate of the day.",
    data="Recorded: the Federal Reserve's noon rates, the last of each week of 2023 to 2025, and "
    "the policy rates of the four central banks by the day. The forwards are made of them.",
    conventions=(),
    construction="Every four weeks, dollars sold forward against each currency that pays more "
    "than they do, and bought against each that pays less.",
    execution="At the week's rate; fixed four weeks later at the rate of that day, and paid in "
    "dollars two business days after.",
    risk_and_accounting="A forward that is never delivered: what it pays is a difference divided "
    "by the rate it is fixed at. Nothing is exchanged, and nothing is owed but the difference.",
    limitations="Forwards offshore are not made of policy rates: controls on a currency keep the "
    "two apart, by whole percents in a bad month, and no public page gives them by the week.",
)

NOON = partial(at, "America/New_York")
DEALERS = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), FixedCommission(D(0)), NoFee(), NoTax()
)
CURRENCIES = ("BRL", "INR", "KRW")
RATES = {c: recorded_rates(c) for c in CURRENCIES}
DAYS = tuple(day for day, _ in RATES["BRL"])
MONEY, EACH = D(5_000_000), D(2_000_000)
#: The weeks a deal is made in, every fourth, from the first in which all four policy rates are
#: recorded, as far as there is a rate to fix the last one at.
DEALT = tuple(range(next(n for n, d in enumerate(DAYS) if d >= date(2023, 2, 8)), len(DAYS) - 4, 4))
PLACES = {"BRL": "0.0001", "INR": "0.0001", "KRW": "0.01"}
SOURCE = "Federal Reserve, H.10"


def weekdays(name: str) -> Any:
    return hours(name, "UTC", ("00:00", "23:59"))


CALENDARS = {name: weekdays(name) for name in ("USNY", *CURRENCIES)}


def outright(currency: str) -> InstrumentRecord:
    """Dollars for a currency four weeks on, fixed two business days before, settled in dollars."""

    both = (currency, "USNY")
    return InstrumentRecord(
        f"USD{currency}4W", AssetType.FOREX, "XFXV", currency,
        terms=FxTerms("USD", currency, FxKind.NDF, FxValueDateRule(
            2, both, both, tenor=Tenor.parse("4W"), convention=BusinessDayConvention.FOLLOWING,
            end_of_month=False,
        ), NdfFixing("USD", 2, SOURCE)),
    )  # fmt: skip


FORWARDS = {c: outright(c) for c in CURRENCIES}
SPOTS = {c: spot("USD", c) for c in CURRENCIES}


@functools.cache
def dates(day: date) -> tuple[date, date, date]:
    """When a deal made on a day is fixed, when it is paid, and when dollars bought now arrive."""

    near = add_business_days(day, 2, (CALENDARS["USNY"],))
    far = near + timedelta(weeks=4)
    return subtract_business_days(far, 2, (CALENDARS["USNY"],)), far, near


def rate_on(currency: str, day: date) -> Decimal:
    """The last rate published by a day."""

    return [rate for on, rate in RATES[currency] if on <= day][-1]


def paid(currency: str, day: date) -> float:
    return float([rate for on, rate in policy_steps(currency) if on <= day][-1])


def forward(currency: str, week: int) -> Decimal:
    """What a dollar is, four weeks on, by what both currencies pay."""

    day = DAYS[week]
    days = (dates(day)[1] - dates(day)[2]).days
    ratio = (1 + paid(currency, day) * days / 365) / (1 + paid("USD", day) * days / 360)
    return to_grid(float(RATES[currency][week][1]) * ratio, PLACES[currency])


class Carries(KeepsState):
    """Every fourth week, sells dollars forward against what pays more than they do.

    ``even`` deals the same sum in each; without it each by how much it has moved of late, so
    that each is as much of a risk. ``most`` is the largest such deal, in even ones. Nothing is
    dealt before there are ``since`` weeks to see how much a currency moves.
    """

    KEEPS = ("seen", "deals", "asked")

    def __init__(self, *, even: bool = True, most: float = 2.0, since: int = 27) -> None:
        self.even, self.most, self.since = even, most, since
        self.seen: dict[str, list[float]] = {c: [] for c in CURRENCIES}
        #: Of each deal: the day, the currency, and the dollars sold, below nothing if bought.
        self.deals: list[tuple[date, str, Decimal]] = []
        #: What was last asked of each, in dollars.
        self.asked: dict[str, Decimal] = {}

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        asset, now = event.quote.asset_id, event.quote.timestamp
        day = CALENDARS["USNY"].local_datetime(now).date()
        for currency in CURRENCIES:
            if asset == SPOTS[currency].asset_id:
                self.seen[currency].append(float(event.quote.bid))
            if asset == FORWARDS[currency].asset_id:
                return self._deal(currency, day, now)
        return ()

    def _deal(self, currency: str, day: date, now: float) -> Iterable[Intent]:
        past = self.seen[currency][-27:]
        if len(past) < self.since:
            return ()
        size = float(EACH)
        if not self.even:
            steps = [b / a - 1 for a, b in pairwise(past)]
            moved = math.sqrt(math.fsum(s * s for s in steps) / len(steps))
            size *= min(0.01 / moved, self.most)  # a percent a week is a whole deal
        more = paid(currency, day) - paid("USD", day)
        sold = D(round(size / 10_000) * 10_000) * (1 if more > 0 else -1)
        self.deals.append((day, currency, sold))
        self.asked[FORWARDS[currency].asset_id] = sold
        return (ask(FORWARDS[currency], -sold, now),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        """Told that a deal would leave too much of a currency, asks for as much as it may have."""

        for rule, reached, most in event.breached:
            if rule != "CurrencyShareLimit":
                continue
            sold = self.asked[event.instrument]
            less = D(int(sold * most / reached / 10_000)) * 10_000
            if less and abs(less) < abs(sold):
                self.asked[event.instrument] = less
                return (Intent(IDEA, event.instrument, -less, timestamp=event.timestamp),)
        return ()


#: Half of a dealer's spread offshore, a fraction of the rate: two hundredths of a percent.
HALF = 0.0002


def book_of(
    *, half: float = 0.0, money_: Decimal = MONEY, valued: bool = False,
    dealer: FxMarginAgreement | None = None, limits: RiskLimits | None = None,
) -> Book:  # fmt: skip
    """The forwards every fourth week, and the spot rates every week.

    ``valued`` counts an open deal at the forward rates of the week, and pays overnight interest
    on cash: with a ``dealer`` who asks for margin both are needed.
    """

    data, rates, curves = [], [], []
    for week, day in enumerate(DAYS):
        told, now = NOON(day, "11:59"), NOON(day, "12:05")  # a deal is made once the last is fixed
        for currency in CURRENCIES:
            rate = RATES[currency][week][1]
            rates += [FxRate("USD", currency, rate, told, SOURCE),
                      FxRate(currency, "USD", 1 / rate, told, SOURCE)]  # fmt: skip
            data.append(quote(SPOTS[currency], now, rate, rate, 10**9))
            if day < DAYS[DEALT[0]]:
                continue
            middle = forward(currency, week)
            near, far = dates(day)[2], dates(day)[1]
            curves.append(FxForwardCurve.of(
                "USD", currency, {day + timedelta(days=1): rate, near: rate, far: middle}, told,
                "the forwards",
            ))  # fmt: skip
            if week in DEALT:
                off = to_grid(float(middle) * half, PLACES[currency])
                data.append(quote(FORWARDS[currency], now, middle - off, middle + off, 10**9))
    fixings = [
        ScheduledFixing(FORWARDS[currency].asset_id,
                        FxRate("USD", currency, rate, NOON(day, "12:00"), SOURCE),
                        NOON(day, "12:00"))
        for currency in CURRENCIES for day, rate in RATES[currency]
    ]  # fmt: skip
    account: dict[str, Any] = {}
    if valued:
        account["forwards"] = ForwardValuationPolicy(
            interpolation=ForwardInterpolation.LINEAR, discounted=False, deliverable=True,
            max_age_seconds=12 * 86_400.0,
        )  # fmt: skip
    if dealer is not None:
        account["agreements"] = (dealer,)
    first, last = DAYS[DEALT[0]], DAYS[-1]
    interest = overnight_interest(
        "USD", months_of(first, last), NIGHT, partial(NOON, clock="08:00"),
        basis=BalanceBasis.SETTLED,
    )  # fmt: skip
    return Book(
        [*FORWARDS.values(), *SPOTS.values()], data, cash=money_, settles=frozenset(CURRENCIES),
        timing=FillTiming.SAME_EVENT, costs=DEALERS if half else FREE, limits=limits,
        account=account,
        schedule=RunSchedule.of(
            fixings=fixings, rates=rates, forwards=curves if valued else (),
            interest=interest if valued else (),
        ),
        calendars=VenueCalendars({"XFXV": FX_VENUE, "USD": money("USD"), **CALENDARS,
                                  **{c: money(c) for c in CURRENCIES}}),
    )  # fmt: skip


def by_hand(run: RunState) -> dict[str, list[float]]:
    """What each deal paid: dollars sold at a rate, and bought back at the one it was fixed at."""

    made: dict[str, list[float]] = {c: [] for c in CURRENCIES}
    for currency in CURRENCIES:
        for stamp, bought_, rate, _ in bought(run, FORWARDS[currency]):
            fixed = rate_on(currency, dates(CALENDARS["USNY"].local_datetime(stamp).date())[0])
            made[currency].append(float((-bought_ * (rate - fixed) / fixed).quantize(D("0.01"))))
    return made


def judged(made: Mapping[str, Sequence[float]], money_: Decimal = MONEY) -> dict[str, Any]:
    """What the deals paid, by currency and by month of four weeks."""

    months = [math.fsum(each) for each in zip(*made.values(), strict=True)]
    each_month = [m / float(money_) for m in months]
    mean = math.fsum(each_month) / len(months)
    spread = math.sqrt(math.fsum((m - mean) ** 2 for m in each_month) / (len(months) - 1))
    return {
        "earned by currency, dollars": {c: math.fsum(v) for c, v in made.items()},
        "earned, dollars": math.fsum(months),
        "worst four weeks, dollars": min(months),
        "earned a year, a part of the money": mean * 13,
        "moved a year, the same": spread * math.sqrt(13),
    }


def equity(run: RunState) -> list[float]:
    """What the account was worth after each week's prices, and no later ones."""

    by_day = {CALENDARS["USNY"].local_datetime(s.timestamp).date(): float(s.total_equity)
              for s in run.pipeline.portfolio_snapshots}  # fmt: skip
    return [by_day[day] for day in DAYS]


def fall(worths: Sequence[float]) -> float:
    """The worst fall from a height, a part of it."""

    top, worst = worths[0], 0.0
    for worth in worths:
        top = max(top, worth)
        worst = min(worst, worth / top - 1)
    return worst


@E.iteration(
    why="Selic at eleven to fifteen, repo at six, dollars at five. Three currencies, and who owns "
    "them is paid the difference to hold them.",
    changed="Two million dollars against each, every four weeks for three years, at the forward "
    "two policy rates make, and fixed at the recorded rate of the day.",
    remains="Two million dollars of won is not the risk that two million of rupees is.",
    found=("V45-F62",),
)
def test_1_two_million_of_each() -> Results:
    run = play(book_of(), partial(Carries, since=0), "quotes")
    made = by_hand(run)
    assert cash(run) - MONEY == D(str(round(math.fsum(math.fsum(v) for v in made.values()), 2)))
    return {"deals": len(run.pipeline.fills), **judged(made)}


@E.iteration(
    why="The real moves two percent in a week, and the rupee a third of one. A deal should be as "
    "large as a currency is calm.",
    changed="Each deal as large as half a year of weeks says, a percent a week being two million "
    "dollars and twice that the most, beside even ones over the same months.",
    remains="It is the rupee that is calm, and it is calm because its central bank holds it "
    "still. Until it does not.",
)
def test_2_as_large_as_it_is_calm() -> Results:
    found = {}
    for name, even in (("even deals", True), ("as large as it is calm", False)):
        run = play(book_of(), partial(Carries, even=even), "quotes")
        found[name] = judged(by_hand(run))
    sold = {c: [float(s) for _, each, s in instance(run, IDEA).deals if each == c]
            for c in CURRENCIES}  # fmt: skip
    found["dollars sold for each on average"] = {c: math.fsum(v) / len(v) for c, v in sold.items()}
    return found


@E.iteration(
    why="Two hundredths of a percent is what it costs to deal offshore, and it is paid thirteen "
    "times a year. And five million dollars did not lie idle under this.",
    changed="A dealer's spread, an open deal counted each week at that week's forwards, and "
    "overnight interest on the money. Every deal worked out by hand.",
    remains="Most of what was earned was earned by the cash. Who has cash does not need the rest.",
)
def test_3_what_the_cash_earned() -> Results:
    run = play(book_of(half=HALF, valued=True), partial(Carries, even=False), "quotes")
    made = by_hand(run)
    deals = D(str(round(math.fsum(math.fsum(v) for v in made.values()), 2)))
    paid_ = sum((t.quantity for t in run.pipeline.portfolio.ledger.transactions
                 if t.type.name == "INTEREST"), D(0))  # fmt: skip
    assert cash(run) == MONEY + deals + paid_
    worths = equity(run)
    at_fixings = [float(MONEY)]
    for each in zip(*made.values(), strict=True):
        at_fixings.append(at_fixings[-1] + math.fsum(each))
    return {
        "earned by the deals, dollars": deals,
        "earned by the cash, dollars": paid_,
        "paid to dealers, dollars": spread_paid(run),
        "worst fall, seen at fixings without interest": fall(at_fixings),
        "worst fall, seen each week": fall(worths),
    }


def spread_paid(run: RunState) -> float:
    """Half a spread on every deal, in dollars at the rate it was made at."""

    total = 0.0
    for currency in CURRENCIES:
        for stamp, units, rate, _ in bought(run, FORWARDS[currency]):
            week = DAYS.index(CALENDARS["USNY"].local_datetime(stamp).date())
            total += abs(float(units * (rate - forward(currency, week)) / rate))
    return total


#: A dealer holds five percent of what he is owed and whatever it has lost, and closes what is not
#: paid for. Simulated: no dealer's terms are public.
DEALER = FxMarginAgreement(
    dealer="Dealer", currency="USD",
    rates=tuple(FxMarginRate("USD", c, initial=D("0.05"), maintenance=D("0.04"))
                for c in CURRENCIES),
    netting=FxNetting.PAIR, threshold=D(0), dealer_threshold=None, minimum_transfer=D(10_000),
    rounding=D(1_000), close_out=FxCloseOut.REDUCE,
)  # fmt: skip
LITTLE = D(600_000)
#: What is dealt may be many times the account's own money; of one currency, three times.
LENT = replace(WIDE, margin=MarginLimit(D(20)))
THRICE = replace(LENT, currencies=(CurrencyLimit(None, max_share=D(3)),))


@E.iteration(
    why="Nobody keeps five million dollars for this. A dealer asks for five percent, and six "
    "hundred thousand deals as much.",
    changed="A dealer who holds margin and calls for more, on an account of six hundred thousand "
    "dollars; then the same account forbidden more than three times its worth of one currency, "
    "and a strategy that asks again for what it may have.",
    remains="One history, of three years in which the dollar mostly rose.",
    found=("V45-F63",),
)
def test_4_six_hundred_thousand_dollars() -> Results:
    found = {}
    for name, limits in (("as it likes", LENT), ("three times its worth of each", THRICE)):
        run = play(book_of(half=HALF, valued=True, money_=LITTLE, dealer=DEALER, limits=limits),
                   partial(Carries, even=False), "quotes", "orders")  # fmt: skip
        made = by_hand(run)
        calls = [e for e in run.pipeline.risk.events if isinstance(e, FxMarginCall)]
        worths = equity(run)
        found[name] = {
            "deals made": len(run.pipeline.fills),
            "calls": len(calls),
            "earned by currency, dollars": {c: math.fsum(v) for c, v in made.items()},
            "worth at the end, dollars": worths[-1],
            "worst fall, seen each week": fall(worths),
        }
    return found


@E.iteration(
    why="The won fell for two of three years, and that is most of it. What would be left without "
    "it, or without any one year?",
    changed="Each currency and each year left out in turn, the chance that it earned anything by "
    "more than luck, and every driver, stopped with three deals open and margin posted.",
    remains="Three years cannot tell a premium from a trend. Ten would say more, and the forwards "
    "of those years are not public either.",
)
def test_5_without_the_won() -> Results:
    run = play(book_of(half=HALF), Carries, "quotes")
    made = by_hand(run)
    days = [day for day, currency, _ in instance(run, IDEA).deals if currency == "BRL"]
    without = {
        f"without {out}": math.fsum(math.fsum(v) for c, v in made.items() if c != out)
        for out in CURRENCIES
    }
    for year in (2023, 2024, 2025):
        without[f"without {year}"] = math.fsum(
            v[n] for v in made.values() for n, day in enumerate(days) if day.year != year
        )
    months = [math.fsum(each) / float(MONEY) for each in zip(*made.values(), strict=True)]
    luck = probabilistic_sharpe_ratio(months, 0.0)
    play_everywhere(
        book_of(half=HALF, valued=True, money_=LITTLE, dealer=DEALER, limits=THRICE),
        partial(Carries, even=False), "quotes", "orders",
    )  # fmt: skip
    return {
        "earned with all of them, dollars": math.fsum(math.fsum(v) for v in made.values()),
        "earned, dollars": without,
        "the chance that it earns anything": luck.probabilistic_sharpe,
    }
