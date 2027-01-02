"""S45-12: lend dollars through the euro when a quarter's end makes them dear."""

from __future__ import annotations

import functools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import DailyAccrual, DailyInterest, RunSchedule
from alphalab.conventions import (
    BusinessDayConvention,
    Tenor,
    TenorUnit,
    ValueDateRule,
    forward_value_date,
    spot_value_date,
)
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule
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
from alphalab.portfolio.events import CollateralMoved
from alphalab.portfolio.fx import FxRate
from alphalab.risk import FxMarginCall
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    TARGET,
    USNY,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    instance,
    known,
    months_of,
    overnight_interest,
    play,
    play_everywhere,
    policy_steps,
    quote,
    recorded_rates,
    to_grid,
)

E = Experiment(
    12,
    "Lend dollars through the euro when a quarter's end makes them dear",
    hypothesis="Euros bought now and sold a month forward are dollars lent for a month. The rate "
    "they come to is above the dollar's own by a few hundredths of a percent, and by half a "
    "percent over the end of a year, when banks will not lend.",
    rationale="A bank's balance sheet is measured on four days a year. On those it does not want "
    "another asset, however safe, and whoever has dollars and no such days is paid for them.",
    markets=("United States", "Euro area"),
    instruments="The euro in dollars, for delivery in two days and in a month, and cash in both.",
    data="Recorded: the Federal Reserve's noon rates of each week of 2023 to 2025, and the policy "
    "rates of both central banks by the day. Simulated: what a month's forward adds to what the "
    "two rates say, eight hundredths of a percent a year and the cost of a day or three at each "
    "quarter's end.",
    conventions=(),
    construction="Nine million euros bought for two days on and sold for a month on, as one deal, "
    "when the month is worth fifteen hundredths of a percent a year more than dollars at home.",
    execution="Once a week, and one deal at a time. Value dates are counted on the calendars of "
    "New York and of the euro's payment system.",
    risk_and_accounting="Nothing is lost by whoever can wait a month. The deal is worth more or "
    "less on every day before, and a dealer may ask for the difference.",
    limitations="A month's rate is taken to be what the overnight rate turned out to be: a market "
    "knows less. The basis is drawn; no public page read gives it by the week.",
)

UTC = partial(at, "UTC")
WEEKS = recorded_rates("EUR")
MONEY, EUROS = D(12_000_000), D(9_000_000)
MONTH = Tenor(1, TenorUnit.MONTHS)
#: No month is begun after it: what is held then is seen to its end.
LAST_DEALT = date(2025, 11, 28)
FOLLOWING = BusinessDayConvention.MODIFIED_FOLLOWING


COUNTED, SETTLES = ("TARGET",), ("TARGET", "USNY")
SPOT = InstrumentRecord(
    "EURUSD", AssetType.FOREX, "XFXV", "USD",
    terms=FxTerms("EUR", "USD", FxKind.SPOT, FxValueDateRule(2, COUNTED, SETTLES)),
)  # fmt: skip
FORWARD = InstrumentRecord(
    "EURUSD1M", AssetType.FOREX, "XFXV", "USD",
    terms=FxTerms("EUR", "USD", FxKind.FORWARD, FxValueDateRule(
        2, COUNTED, SETTLES, tenor=MONTH, convention=FOLLOWING, end_of_month=True
    )),
)  # fmt: skip
RULE = ValueDateRule(2, (TARGET,), (TARGET, USNY))


def value_dates(day: date) -> tuple[date, date]:
    """When euros bought on a day are delivered, and euros sold a month forward."""

    return spot_value_date(day, RULE), forward_value_date(
        day, RULE, MONTH, FOLLOWING, end_of_month=True
    )


@functools.cache
def overnight(currency: str, day: date) -> float:
    return float([rate for on, rate in policy_steps(currency) if on <= day][-1])


def over(currency: str, start: date, end: date) -> float:
    """The simple yearly rate that what each night paid came to from one day to another."""

    grown, days = 1.0, (end - start).days
    for n in range(days):
        grown *= 1 + overnight(currency, start + timedelta(days=n)) / 360
    return (grown - 1) * 360 / days


@dataclass(frozen=True)
class Week:
    """A week's prices, and what the month's forward was made of."""

    on: date
    spot: Decimal
    forward: Decimal
    near: date
    far: date
    #: What a month of dollars lent through the euro pays beyond a month of dollars, a year.
    extra: float


def turns(near: date, far: date) -> float:
    """What the quarter's ends between two days cost a borrower of dollars: percents a year times
    days, three for a quarter's and twelve for a year's."""

    ends = (date(year, month, last) for year in range(near.year, far.year + 1)
            for month, last in ((3, 31), (6, 30), (9, 30), (12, 31)))  # fmt: skip
    return sum((12.0 if end.month == 12 else 3.0 for end in ends if near <= end < far), 0.0)


@functools.cache
def weeks(seed: int = 1212) -> tuple[Week, ...]:
    draw, wandering, made = Draw(seed), 0.0, []
    for day, rate in WEEKS:
        near, far = value_dates(day)
        days = (far - near).days
        wandering = 0.8 * wandering + draw.normal(0.00015)
        extra = 0.0008 + turns(near, far) / 100 / days + wandering
        dollars, euros = (over(c, near, far) for c in ("USD", "EUR"))
        fair = float(rate) * (1 + (dollars + extra) * days / 360) / (1 + euros * days / 360)
        made.append(Week(day, rate, to_grid(fair, "0.00001"), near, far, extra))
    return tuple(made)


NOON = partial(at, "America/New_York")


def interest(currency: str, less: str = "0") -> list[DailyInterest]:
    """What a currency's settled balance earns or owes each night, paid on the first of a month."""

    return overnight_interest(
        currency, months_of(WEEKS[0][0], WEEKS[-1][0]), DailyAccrual("UTC", time(17, 0)),
        partial(UTC, clock="00:00"), over=f"-{less}", under=less, basis=BalanceBasis.SETTLED,
    )  # fmt: skip


def book_of(seen: Sequence[Week], *, money: Decimal = MONEY, less: str = "0",
            agreements: tuple[FxMarginAgreement, ...] = ()) -> Book:  # fmt: skip
    """Cash in both currencies, and the euro for two days on and for a month."""

    data, rates, curves, terms = [], [], [], []
    for week in seen:
        now = NOON(week.on, "12:00")
        data.append(quote(SPOT, now, week.spot, week.spot, 10**8))
        if week.on <= LAST_DEALT:
            data.append(quote(FORWARD, now, week.forward, week.forward, 10**8))
        rates += [FxRate("EUR", "USD", week.spot, now - 60, "Federal Reserve, H.10"),
                  FxRate("USD", "EUR", 1 / week.spot, now - 60, "Federal Reserve, H.10"),
                  ]  # fmt: skip
        curves.append(FxForwardCurve.of(
            "EUR", "USD",
            {week.on + timedelta(days=1): week.spot, week.near: week.spot, week.far: week.forward},
            now - 60, "the forwards",
        ))  # fmt: skip
        for currency in ("USD", "EUR"):
            month = D(repr(round(over(currency, week.near, week.far), 8)))
            terms.append((currency, "month_rate", month, now - 60, now - 60))
    policy = ForwardValuationPolicy(
        interpolation=ForwardInterpolation.LINEAR, discounted=False, deliverable=True,
        max_age_seconds=10 * 86_400.0,
    )  # fmt: skip
    return Book(
        (SPOT, FORWARD), data, cash=money, settles=frozenset({"EUR"}),
        timing=FillTiming.SAME_EVENT, account={"forwards": policy, "agreements": agreements},
        schedule=RunSchedule.of(
            rates=rates, observations=known("month rates", terms),
            forwards=curves,
            interest=[*interest("USD"), *interest("EUR", less)],
        ),
        calendars=VenueCalendars({"XFXV": FX_VENUE, "USNY": USNY, "TARGET": TARGET}),
    )  # fmt: skip


class LendsDollars(KeepsState):
    """Buys euros and sells them a month on, where that pays enough more than dollars do.

    ``careful`` counts the days there are between the two deliveries and takes each currency's rate
    for that month; without it a month is thirty days, and a rate is today's.
    """

    KEEPS = ("month", "until", "deals")

    def __init__(self, *, careful: bool = True, least: float = 0.0015, ever: bool = True,
                 less: float = 0.0) -> None:  # fmt: skip
        self.careful, self.least, self.ever, self.less = careful, least, ever, less
        self.month: dict[str, float] = {}
        self.until = date.min
        #: Of each deal: when, how many days, and what it was taken to pay beyond dollars.
        self.deals: list[tuple[date, int, float]] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.month[event.record.subject] = float(event.record.value)
        return ()

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != FORWARD.asset_id or not self.ever:
            return ()
        now = event.quote.timestamp
        day = USNY.local_datetime(now).date()
        near, far = value_dates(day)
        rates = self.month if self.careful else {c: overnight(c, day) for c in ("USD", "EUR")}
        days = (far - near).days if self.careful else 30
        turn = float(context.market.price(FORWARD.asset_id) / context.market.price(SPOT.asset_id))
        lent = (turn * (1 + (rates["EUR"] - self.less) * days / 360) - 1) * 360 / days
        extra = lent - rates["USD"]
        if extra < self.least or near < self.until:
            return ()
        self.until = far
        self.deals.append((day, (far - near).days, extra))
        legs = (Leg(SPOT.asset_id, EUROS), Leg(FORWARD.asset_id, -EUROS))
        return (Intent(IDEA, "A MONTH OF DOLLARS", D(1), timestamp=now, kind=IntentKind.PACKAGE,
                       legs=legs),)  # fmt: skip


TOPICS = ("quotes", "observations")


def ended(run: RunState) -> Decimal:
    """Both balances at the end, in dollars at the last rate there is."""

    return cash(run) + cash(run, "EUR") * WEEKS[-1][1]


def by_hand(run: RunState, less: str = "0") -> Decimal:
    """Both balances worked out a night at a time: what was delivered, and what each night paid."""

    moves: dict[date, dict[str, Decimal]] = {}
    for record, which in ((SPOT, 0), (FORWARD, 1)):
        for stamp, units, price, _ in bought(run, record):
            day = value_dates(USNY.local_datetime(stamp).date())[which]
            held = moves.setdefault(day, {"USD": D(0), "EUR": D(0)})
            held["EUR"] += units
            held["USD"] -= (units * price).quantize(D("0.01"))
    money_ = run.config.pipeline.starting_cash
    balance, owed = {"USD": money_, "EUR": D(0)}, {"USD": D(0), "EUR": D(0)}
    day, last = WEEKS[0][0], WEEKS[-1][0]
    while day <= last:
        if day.day == 1 or day == last:
            for currency in balance:
                balance[currency] += owed[currency].quantize(D("0.01"))
                owed[currency] = D(0)
        for currency, amount in moves.pop(day, {}).items():
            balance[currency] += amount
        for currency, amount in balance.items():
            rate = [r for on, r in policy_steps(currency) if on <= day][-1]
            owed[currency] += amount * (rate - (D(less) if currency == "EUR" else 0)) / 360
        day += timedelta(days=1)
    for later in moves.values():  # dealt, and delivered after the last day there is
        balance = {currency: balance[currency] + later[currency] for currency in balance}
    return balance["USD"] + balance["EUR"] * WEEKS[-1][1]


def told(run: RunState, less: str = "0") -> dict[str, Any]:
    """What the deals were taken to pay beyond dollars, and what each did by the rates of it."""

    assert abs(ended(run) - by_hand(run, less)) < D("0.50"), (ended(run), by_hand(run, less))
    deals = instance(run, IDEA).deals
    prices = {record.symbol: {USNY.local_datetime(stamp).date(): float(price)
                              for stamp, _, price, _ in bought(run, record)}
              for record in (SPOT, FORWARD)}  # fmt: skip
    taken = paid = 0.0
    for day, days, extra in deals:
        near, far = value_dates(day)
        spot, forward = (prices[name][day] for name in ("EURUSD", "EURUSD1M"))
        euros = 1 + (over("EUR", near, far) - float(less)) * days / 360
        dollars = 1 + over("USD", near, far) * days / 360
        taken += float(EUROS) * spot * extra * days / 360
        paid += float(EUROS) * (forward * euros - spot * dollars)
    return {
        "deals": len(deals),
        "taken to pay beyond dollars, dollars": taken,
        "paid beyond dollars, dollars": paid,
    }


@E.iteration(
    why="A month's forward, two interest rates and a division say what a month of dollars lent "
    "through the euro pays. Is it more than dollars do?",
    changed="Nine million euros bought and sold a month on whenever that came to fifteen "
    "hundredths of a percent a year more than the two central banks' rates that day, over thirty "
    "days.",
    remains="It took today's rates for next month's. The European Central Bank cut eight times in "
    "these years, and a forward knows it before the rate does.",
)
def test_1_todays_rates_and_thirty_days() -> Results:
    run = play(book_of(weeks()), partial(LendsDollars, careful=False), *TOPICS)
    return told(run)


@E.iteration(
    why="Iteration 1 was paid a small part of what it took its deals to be worth. A month that "
    "holds a cut looks like one that pays.",
    changed="Each currency's own rate for the month, known with the forward, and the days there "
    "are between the two deliveries by both calendars.",
    remains="Its euros earned what only a bank is paid on them.",
)
def test_2_a_months_rate_and_the_days_there_are() -> Results:
    careless = told(play(book_of(weeks()), partial(LendsDollars, careful=False), *TOPICS))
    run = play(book_of(weeks()), LendsDollars, *TOPICS)
    made, deals = told(run), instance(run, IDEA).deals
    paid, taken = "paid beyond dollars, dollars", "taken to pay beyond dollars, dollars"
    share = {name: each[paid] / each[taken]
             for name, each in (("careful", made), ("careless", careless))}  # fmt: skip
    assert share["careful"] > 0.85 > share["careless"]
    assert all(any(week.on == day and turns(week.near, week.far) for week in weeks())
               for day, _, _ in deals)  # fmt: skip
    return {
        **made,
        "days between deliveries": sorted({days for _, days, _ in deals}),
        "of what it was taken to pay, it paid": share["careful"],
        "the same of iteration 1": share["careless"],
    }


def worst_fall(run: RunState) -> float:
    """The worst fall of the account, by its own marks."""

    values = [float(point.total_equity) for point in run.pipeline.portfolio_snapshots]
    top, worst = values[0], 0.0
    for value in values:
        top = max(top, value)
        worst = min(worst, value - top)
    return worst


#: What a month of euros earns whoever is no bank: eight hundredths of a percent less than the
#: central bank pays one.
OUTSIDE = "0.0008"


@E.iteration(
    why="The central bank takes deposits from banks. Everyone else lends euros to a bank, for a "
    "little less.",
    changed="Euros that earn eight hundredths of a percent less than the central bank's rate, in "
    "the measure and in the account; and each forward valued every week at the market's own, "
    "until it is delivered.",
    remains="A dealer who sees a loss on the forward is not shown the euros that gained as much.",
)
def test_3_what_euros_earn_outside_a_bank() -> Results:
    run = play(book_of(weeks(), less=OUTSIDE), partial(LendsDollars, less=float(OUTSIDE)),
               *TOPICS)  # fmt: skip
    return {
        **told(run, OUTSIDE),
        "worst fall of the account by its marks, dollars": worst_fall(run),
    }


#: The dealer holds two percent of what is owed him from the start, and whatever the euro's rise
#: has cost the forward; he pays nothing on it. One who cannot post is closed out.
DEALER = FxMarginAgreement(
    dealer="Dealer", currency="USD",
    rates=(FxMarginRate("EUR", "USD", initial=D("0.02"), maintenance=D("0.01")),),
    netting=FxNetting.PAIR, threshold=D(0), dealer_threshold=None, minimum_transfer=D(10_000),
    rounding=D(1_000), close_out=FxCloseOut.REDUCE,
)  # fmt: skip


@E.iteration(
    why="The euros are in one bank and the forward is with another. When the euro rises the "
    "dealer asks for dollars, and the euros that gained as much are not what he asks for.",
    changed="A margin agreement with the dealer: two percent at the start, and every rise of the "
    "euro paid in dollars, for one account that kept two million back and one that kept little.",
    remains="What was idle has to be idle again next year, and earns what dollars earn.",
)
def test_4_a_dealer_who_asks_for_dollars() -> Results:
    found = {}
    for name, money_ in (("two million kept back", MONEY), ("little kept back", D(9_550_000))):
        run, plain = (
            play(book_of(weeks(), money=money_, less=OUTSIDE, agreements=terms),
                 partial(LendsDollars, less=float(OUTSIDE)), *TOPICS)
            for terms in ((DEALER,), ())
        )  # fmt: skip
        calls = [e for e in run.pipeline.risk.events if isinstance(e, FxMarginCall)]
        posted = [e for e in run.pipeline.portfolio.events if isinstance(e, CollateralMoved)]
        closed = sum((q for _, q, _, _ in bought(run, FORWARD) if q > 0), D(0))
        found[name] = {
            "calls": len(calls),
            "most the dealer held, dollars": max(e.posted for e in posted),
            "euros the dealer closed": closed.quantize(D(1)),
        }
        if name == "little kept back":
            # What he closed was bought back where the euro stood, and sold where it had been.
            sold = bought(run, FORWARD)[0][2]
            lost = sum((q * (p - sold) for _, q, p, _ in bought(run, FORWARD) if q > 0), D(0))
            assert closed > 0 and lost > 0
            found[name]["lost on what he closed, dollars"] = float(lost)
            found[name]["euros left with nobody to buy them"] = cash(run, "EUR").quantize(D(1))
            continue
        # By hand: what the dealer held each night would have earned the overnight rate.
        nights, lost_interest = sorted((e.timestamp, e.posted) for e in posted), 0.0
        day = WEEKS[0][0]
        while day < WEEKS[-1][0]:
            standing = [amount for stamp, amount in nights if stamp <= UTC(day, "17:00")]
            lost_interest += float(standing[-1] if standing else 0) * overnight("USD", day) / 360
            day += timedelta(days=1)
        cost = float(ended(plain) - ended(run))
        assert closed == 0 and abs(cost - lost_interest) < lost_interest * 0.2
        found[name]["interest lost on what he held, dollars"] = cost
    return found


@E.iteration(
    why="Three deals in three years. How much would a year's end have to pay, and is a run "
    "stopped between a deal and its delivery the same one when it goes on?",
    changed="The least it asks for is swept over three other histories of what a month pays; the "
    "run goes through every driver with the dealer's calls in it.",
    remains="What a year's end pays is the dealers' to say in December, and was drawn here.",
)
def test_5_how_much_a_years_end_must_pay() -> Results:
    swept = {}
    for least in (0.0005, 0.0015, 0.0035):
        total, deals = 0.0, 0
        for seed in (1221, 1222, 1223):
            run = play(book_of(weeks(seed), less=OUTSIDE),
                       partial(LendsDollars, least=least, less=float(OUTSIDE)),
                       *TOPICS)  # fmt: skip
            made = told(run, OUTSIDE)
            total, deals = total + made["paid beyond dollars, dollars"], deals + made["deals"]
        swept[str(least)] = {"deals a history": deals / 3, "paid a history, dollars": total / 3}
    play_everywhere(book_of(weeks(), less=OUTSIDE, agreements=(DEALER,)),
                    partial(LendsDollars, less=float(OUTSIDE)), *TOPICS)  # fmt: skip
    return {"by the least it asks for, a year": swept}
