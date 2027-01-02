"""S45-26: be paid the dividends that holders of calls forget to take."""

from __future__ import annotations

import functools
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_FLOOR, Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledAssignment, ScheduledDistribution
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeSchedule,
)
from alphalab.execution.costs import FREE, NoImpact, NoSlippage, QuotedHalfSpread
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable, OptionTerms
from alphalab.options import (
    BinomialLattice,
    CashDividend,
    ExerciseStyle,
    OptionContract,
    OptionType,
    SettlementStyle,
    binomial_value,
    dividend_yield,
)
from alphalab.portfolio.corporate_actions import Assignment
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import ExerciseRefused, Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    USNY,
    Book,
    D,
    Draw,
    at,
    cash,
    play,
    play_everywhere,
    points,
    quote,
    share,
    to_grid,
)

E = Experiment(
    26,
    "Be paid the dividends that holders of calls forget to take",
    hypothesis="The day before a share goes without its dividend, whoever holds a call far in the "
    "money should exercise it, and some forget. What they forgo is kept by whoever is short the "
    "call and owns the share, and a clearing house hands the notices out by lot among the short.",
    rationale="Most of who hold a call hold it in an account nobody looks at on a Tuesday. The "
    "writers are told only the next morning which of them were exercised on.",
    markets=("United States",),
    instruments="A share that pays a dividend, and its American calls struck at seven tenths and "
    "three quarters of its price, a hundred shares each, settled by delivery.",
    data="Simulated: twelve dividends of twelve shares, the calls' prices by a lattice that knows "
    "the dividend, how many calls others hold and how many of them forget.",
    conventions=("M48",),
    construction="As many of the lower calls bought as of the higher sold, the afternoon before; "
    "the lower exercised at once; and both what was not assigned and its shares closed the day "
    "after.",
    execution="Both calls as one package; each quoted with two sides from the fourth iteration.",
    risk_and_accounting="Exercised calls are millions of dollars of shares, paid for the next "
    "day. A share that is delivered before the dividend does not earn it.",
    limitations="How many forget is drawn and not observed, and a broker who exercises for those "
    "who would forget leaves nothing. An exchange may forbid trading for this purpose.",
)

CLOSES = functools.partial(at, "America/New_York")
T_PLUS_ONE = SettlementRule(SettlementBasis.TRADING_DAYS, 1)
MONEY = D(30_000_000)
RATE = 0.045


@dataclass(frozen=True, slots=True)
class Event:
    """One dividend: its share, its two calls, who else holds the higher and how many forget."""

    n: int
    before: date
    ex: date
    share: Decimal
    after: Decimal
    dividend: Decimal
    volatility: float
    others: int
    forget: float
    expires: date
    #: The two strikes, as parts of the share's price.
    parts: tuple[str, str] = ("0.70", "0.75")


def _next(day: date, days: int = 1) -> date:
    while days:
        day += timedelta(days=1)
        days -= USNY.is_trading_day(day)
    return day


@functools.cache
def events(seed: int = 26) -> tuple[Event, ...]:
    draw, made = Draw(seed), []
    for n in range(12):
        before = _next(date(2025, 1, 6) + timedelta(days=28 * n))
        price = to_grid(80 + 60 * draw.unit())
        dividend = to_grid(float(price) * (0.002 + 0.012 * draw.unit()))
        volatility = 0.15 + 0.25 * draw.unit()
        moved = float(price - dividend) * (1 + draw.normal(volatility / 16))
        made.append(Event(
            n, before, _next(before), price, to_grid(moved), dividend, volatility,
            1000 + int(8000 * draw.unit()), 0.05 + 0.35 * draw.unit(), _next(before, 12),
        ))  # fmt: skip
    return tuple(made)


def strikes(event: Event) -> tuple[Decimal, Decimal]:
    """The two strikes, to the dollar below."""

    low, high = (
        (event.share * D(part)).to_integral_value(rounding=ROUND_FLOOR) for part in event.parts
    )
    return low, high


def records(event: Event) -> tuple[InstrumentRecord, InstrumentRecord, InstrumentRecord]:
    stock = share(f"DIV{event.n}", settlement=T_PLUS_ONE)
    expires = CLOSES(event.expires, "16:00")
    calls = [
        InstrumentRecord(
            f"DIV{event.n}C{strike}", AssetType.OPTION, "XCBO", "USD", settlement=T_PLUS_ONE,
            economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM),
            last_trade_at=expires,
            margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.08"), sale_on_margin=True),
            terms=OptionTerms(
                OptionType.CALL, strike, ExerciseStyle.AMERICAN, SettlementStyle.PHYSICAL,
                Deliverable(stock.asset_id, D(100)), expires, None,
            ),
        )
        for strike in strikes(event)
    ]  # fmt: skip
    return stock, calls[0], calls[1]


STEPS = 201


def call_value(event: Event, strike: Decimal, *, paid: bool, held: bool = False) -> float:
    """What a call is worth: before the dividend, or after it is ``paid``.

    ``held`` is what it is worth to whoever does not exercise before the dividend.
    """

    now = CLOSES(event.ex if paid else event.before, "15:40")
    goes = CLOSES(event.ex, "09:30")
    contract = OptionContract(
        "DIV", strike, CLOSES(event.expires, "16:00"), OptionType.CALL,
        ExerciseStyle.EUROPEAN if held else ExerciseStyle.AMERICAN, 100,
    )  # fmt: skip
    spot = float(event.after if paid else event.share)
    dividends = () if paid else (CashDividend(goes, event.dividend),)
    return binomial_value(
        contract, spot, event.volatility, RATE, now,
        carry=dividend_yield(0.0), lattice=BinomialLattice(STEPS, dividends),
    )  # fmt: skip


@functools.cache
def _priced(event: Event, *, paid: bool) -> tuple[Decimal, Decimal]:
    """The two calls, the afternoon before the dividend or, once it is ``paid``, the one after."""

    low, high = strikes(event)
    return (
        to_grid(call_value(event, low, paid=paid)),
        to_grid(call_value(event, high, paid=paid)),
    )


def worth_exercising(event: Event) -> bool:
    """Whether the higher call is worth less to whoever waits than what it is in the money by."""

    _, high = strikes(event)
    return call_value(event, high, paid=False, held=True) < float(event.share - high)


def not_assigned(event: Event, many: int) -> int:
    """How many of ``many`` calls written yesterday nobody exercised on, by lot among the short.

    Whoever bought the ``many`` has exercised them all. Of the others' calls some were forgotten,
    and those are spread over everybody who is short.
    """

    forgotten = int(event.others * event.forget) if worth_exercising(event) else event.others
    return many * forgotten // (event.others + many)


def book_of(
    event: Event, *, many: int, left: int | None = None, apart: bool = False,
    withheld: str = "0", money: Decimal = MONEY,
) -> Book:  # fmt: skip
    """``left`` is how many are not assigned: by lot unless it is said. ``apart`` quotes two
    sides and charges for dealing. ``withheld`` is the tax kept from the dividend."""

    stock, low, high = records(event)
    left = not_assigned(event, many) if left is None else left
    data = []
    for day, clock in ((event.before, "15:40"), (event.before, "15:45"), (event.ex, "15:40")):
        paid = day == event.ex
        calls = _priced(event, paid=paid)
        for record, price, half in (
            (stock, event.after if paid else event.share, D("0.01")),
            (low, calls[0], D("0.05")),
            (high, calls[1], D("0.05")),
        ):
            side = half if apart else D(0)
            data.append(quote(record, CLOSES(day, clock), price - side, price + side, 10**7))
    # The clearing house hands the notices out in the evening, for the day they were given on. The
    # strategy hears nothing until the market opens.
    given = Assignment(high.asset_id, D(many - left)) if many > left else None
    notices = [] if given is None else [ScheduledAssignment(given, CLOSES(event.before, "20:00"))]
    charged = ChargeSchedule((
        Charge("a contract", ChargeBasis.UNIT, (ChargeRate(D("0.40")),), BOTH_SIDES,
               assets=frozenset({low.asset_id, high.asset_id})),
        Charge("a share", ChargeBasis.UNIT, (ChargeRate(D("0.003")),), BOTH_SIDES,
               assets=frozenset({stock.asset_id})),
    ))  # fmt: skip
    costs = charged.costs(spread=QuotedHalfSpread(), slippage=NoSlippage(), impact=NoImpact())
    return Book(
        [stock, low, high], data, cash=money, timing=FillTiming.SAME_EVENT,
        costs=costs if apart else FREE, margin=PerPositionMargin(),
        schedule=RunSchedule.of(
            assignments=notices,
            distributions=[ScheduledDistribution(
                stock.asset_id, event.dividend, "USD", CLOSES(event.ex, "09:30"),
                paid_at=CLOSES(_next(event.ex, 6), "09:30"), withholding=D(withheld),
            )],
        ),
        calendars=VenueCalendars({"XNYS": USNY, "XCBO": USNY}),
    )  # fmt: skip


class Collector(KeepsState):
    """Buys the lower call and sells the higher, exercises what it bought, and closes what is left.

    Args:
        calls: The lower call, the higher and the share, by their identifiers.
        many: How many of each.
    """

    KEEPS = ("seen", "told")

    def __init__(self, calls: tuple[str, str, str], many: int) -> None:
        self.low, self.high, self.stock = calls
        self.many, self.seen = many, 0
        #: What was refused, and why.
        self.told: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != self.high:
            return ()
        self.seen += 1
        now = event.quote.timestamp
        if self.seen == 1:
            legs = (Leg(self.low, D(self.many)), Leg(self.high, D(-self.many)))
            return (Intent(IDEA, "CALLS", D(1), kind=IntentKind.PACKAGE, legs=legs, timestamp=now),)
        if self.seen == 2:
            held = context.holdings.quantity(self.low)
            if not held:
                return ()
            return (Intent(IDEA, self.low, held, kind=IntentKind.EXERCISE, timestamp=now),)
        held = {name: context.holdings.quantity(name) for name in (self.stock, self.low, self.high)}
        rest = tuple(Leg(name, -units) for name, units in held.items() if units)
        if not rest:
            return ()
        return (Intent(IDEA, "REST", D(1), kind=IntentKind.PACKAGE, legs=rest, timestamp=now),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            self.told.append(event.reason)
        return ()


def collected(event: Event, many: int, *, everywhere: bool = False, **book: Any) -> RunState:
    stock, low, high = records(event)
    calls = (low.asset_id, high.asset_id, stock.asset_id)
    go = play_everywhere if everywhere else play
    return go(
        book_of(event, many=many, **book), partial(Collector, calls, many), "quotes", "orders"
    )


def by_hand(
    event: Event, many: int, left: int, *, apart: bool = False, withheld: str = "0"
) -> Decimal:
    """Every dollar of it: the calls, the strikes paid and received, the dividend and the rest."""

    low, high = strikes(event)
    call_low, call_high = _priced(event, paid=False)
    _, after = _priced(event, paid=True)
    side, tick = (D("0.05"), D("0.01")) if apart else (D(0), D(0))
    many_, left_ = D(many) * 100, D(left) * 100
    made = many_ * (call_high - side) - many_ * (call_low + side)  # Bought one and sold the other.
    made += (many_ - left_) * high - many_ * low  # Exercised, and assigned.
    made += left_ * event.dividend * (1 - D(withheld))
    made += left_ * (event.after - tick) - left_ * (after + side)  # And closed what was left.
    if apart:
        made -= D("0.40") * (2 * many + left) + D("0.003") * left_
    return made


MANY = 2000


@E.iteration(
    why="If a fifth of the holders of a call forget, a fifth of what is written on it is not "
    "exercised, and its writer keeps a fifth of the dividend.",
    changed="Two thousand of each call, for each of twelve dividends, and the share of holders "
    "who forget taken to be the share of ours that is left.",
    remains="Whoever bought our two thousand has not forgotten.",
)
def test_1_a_fifth_of_a_dividend() -> Results:
    hoped, earned = D(0), []
    for event in events():
        run = collected(event, MANY)
        hoped += int(MANY * event.forget) * 100 * event.dividend
        earned.append(cash(run) - MONEY)
        assert earned[-1] == by_hand(event, MANY, not_assigned(event, MANY))
    return {
        "expected, dollars": round(hoped),
        "earned, dollars": round(sum(earned, D(0))),
        "dividend by dividend, dollars": [round(each) for each in earned],
    }


@E.iteration(
    why="Notices go by lot among everyone who is short, and our two thousand are exercised whole. "
    "And nobody forgets to exercise a call that is not worth exercising.",
    changed="What is left counted by lot, of those that were forgotten and of all that are short. "
    "The same with calls nearer the money, which a lattice says are mostly worth more alive; and "
    "only where it says they are not.",
    remains="It is done with whatever money it takes.",
)
def test_2_whether_to_exercise() -> Results:
    told = {}
    for parts in (("0.70", "0.75"), ("0.90", "0.95")):
        every, chosen, right, given = D(0), D(0), 0, D(0)
        for event in (replace(each, parts=parts) for each in events()):
            left = not_assigned(event, MANY)
            run = collected(event, MANY)
            made = cash(run) - MONEY
            assert made == by_hand(event, MANY, left)
            every += made
            if worth_exercising(event):
                right, chosen = right + 1, chosen + made
            else:
                alive = _priced(event, paid=False)[0] - (event.share - strikes(event)[0])
                given += alive * MANY * 100
        told[f"struck at {parts[0]} and {parts[1]} of the share"] = {
            "dividends worth exercising for": right,
            "earned on those, dollars": round(chosen),
            "earned on the others, a share held for a day against a call": round(every - chosen),
            "given away by exercising for the others": round(given),
        }
    return told


@E.iteration(
    why="Two thousand calls exercised are twenty million dollars of shares for a night. And a "
    "fund from abroad is not paid the whole of a dividend.",
    changed="The most it had to find, and what an account with half of that does; three tenths of "
    "each dividend kept back as tax; and the dividend itself paid a week after it is earned.",
    remains="Every call is dealt at what the lattice says.",
)
def test_3_twenty_million_for_a_night() -> Results:
    needed, taxed, untaxed = D(0), D(0), D(0)
    for event in events():
        run = collected(event, MANY, withheld="0.30")
        taxed += cash(run) - MONEY
        assert cash(run) - MONEY == by_hand(event, MANY, not_assigned(event, MANY), withheld="0.30")
        untaxed += by_hand(event, MANY, not_assigned(event, MANY))
        needed = max(needed, MONEY - min(point.cash for point in points(run)))
    largest = max(events(), key=lambda event: strikes(event)[0])
    short = collected(largest, MANY, money=D(10_000_000))
    refused = [e for e in short.pipeline.strategy.events if isinstance(e, ExerciseRefused)]
    return {
        "the most it had to find, dollars": round(needed),
        "earned, dollars": {"untaxed": round(untaxed), "taxed at three tenths": round(taxed)},
        "with ten million": {
            "exercises refused": len(refused),
            "earned on the dearest share, dollars": round(cash(short) - 10_000_000),
            "and with enough": round(by_hand(largest, MANY, not_assigned(largest, MANY))),
        },
    }


@E.iteration(
    why="Everybody who knows of it does it. Each new writer takes a share of the same forgotten "
    "calls, and pays two sides and a broker for all of his own.",
    changed="Five cents either side of each call, a cent of the share, and forty cents a "
    "contract; the same trade by nobody else, and by four others as large; and by how many it is "
    "best done.",
    remains="What others hold, and how many of them forget, is what it was thought to be.",
)
def test_4_everybody_who_knows() -> Results:
    told = {}
    for rivals in (0, 4):
        by_size = {}
        for many in (250, 1000, 2000):
            made = D(0)
            for event in events():
                forgotten = int(event.others * event.forget)
                left = many * forgotten // (event.others + many * (1 + rivals))
                run = collected(event, many, left=left, apart=True, withheld="0.30")
                assert cash(run) - MONEY == by_hand(event, many, left, apart=True, withheld="0.30")
                made += cash(run) - MONEY
            by_size[str(many)] = round(made)
        told[f"{rivals} others" if rivals else "alone"] = by_size
    return {"earned on twelve dividends by how many of each call, dollars": told}


@E.iteration(
    why="It is worth doing when enough is forgotten and the dividend is large, and both are "
    "guesses the night before.",
    changed="Done only for a dividend the lattice and a guess of one in five forgotten say pays "
    "for the dealing; over four histories of twelve, with the tax and without; and the best of "
    "them through every driver, notices and delivery in the night.",
    remains="An exchange that caps the fee for it, or forbids it, decides more than any of this.",
)
def test_5_only_when_it_pays() -> Results:
    table = {}
    for withheld in ("0", "0.30"):
        for rule in ("always", "when it should pay"):
            made, done = D(0), 0
            for seed in (26, 27, 28, 29):
                for event in events(seed):
                    guess = replace(event, forget=0.20)
                    hoped = by_hand(guess, 1000, not_assigned(guess, 1000), apart=True,
                                    withheld=withheld)  # fmt: skip
                    if rule == "always" or hoped > 0:
                        run = collected(event, 1000, apart=True, withheld=withheld)
                        made, done = made + cash(run) - MONEY, done + 1
            table[f"{rule}, taxed at {withheld}"] = {
                "dividends": done,
                "earned, dollars": round(made),
            }
    best = max(
        events(), key=lambda event: by_hand(event, 1000, not_assigned(event, 1000), apart=True)
    )
    run = collected(best, 1000, apart=True, everywhere=True)
    return {**table, "the best of them through every driver, dollars": cash(run) - MONEY}
