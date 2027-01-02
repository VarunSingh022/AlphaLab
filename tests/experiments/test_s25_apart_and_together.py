"""S45-25: sell how much an index moves, and buy how much its members do."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledDelivery
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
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
from alphalab.instrument.terms import ForwardContractTerms
from alphalab.options import (
    FairVariance,
    SettlementStyle,
    VarianceConvention,
    capped_variance_value,
    fair_variance,
    realized_variance,
    variance_swap_value,
)
from alphalab.options.models import SviParameters
from alphalab.portfolio.corporate_actions import ForwardDelivery
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    cash,
    play,
    play_everywhere,
    points,
    quote,
    to_grid,
)

E = Experiment(
    25,
    "Sell how much an index moves, and buy how much its members do",
    hypothesis="An index moves less than its members because they do not move together, and its "
    "options are priced as if they will move together more than they then do. So sell the index's "
    "variance, buy each member's, and keep the difference.",
    rationale="Everybody who owns shares buys insurance on the index, and nobody in particular "
    "buys it on one company. Whoever takes the other side is paid for the day they all fall at "
    "once.",
    markets=("United States",),
    instruments="Three-month variance swaps, over the counter: one on an index of eight shares, "
    "equally weighted, and one on each of the eight, each settled in cash at the variance it had.",
    data="Simulated: eight shares' daily returns, part of them one market's; what each one's "
    "options imply, as a smile; and an index whose smile implies the shares together more than "
    "they are. In one quarter of eight they all fall at once.",
    conventions=(),
    construction="One unit of the index's variance sold for each eighth bought of every member's.",
    execution="Struck at what each smile implies on the quarter's first day, and held to its last.",
    risk_and_accounting="A swap is a promise and costs nothing at the start. It is marked each "
    "week at what is realized of it and what is implied of the rest, and margined in between.",
    limitations="Every dealer deals at the middle from the first iteration to the third. The "
    "smiles do not move in the quarter but for what the shares do.",
)

NAMES = tuple(f"CO{n}" for n in range(1, 9))
#: What each share moves by in a year by itself, and how much of its returns is the market's.
ALONE = dict(zip(NAMES, (0.24, 0.28, 0.22, 0.34, 0.30, 0.26, 0.38, 0.25), strict=True))
#: How much together they are, and how much their index's options say they will be.
TOGETHER, SAID = 0.30, 0.45
DAYS = 63
DAILY = VarianceConvention(periods_per_year=252, expected=DAYS)
MONEY = D(50_000_000)
#: Dollars for each hundredth of variance, as 20% squared is four of them: what one unit pays.
UNIT = D(1_000)


@dataclass(frozen=True, slots=True)
class Quarter:
    """A quarter's closes for each share and the index, and what was implied on its first day."""

    first: date
    days: tuple[date, ...]
    closes: Mapping[str, tuple[float, ...]]
    dividends: Mapping[str, int]
    smiles: Mapping[str, SviParameters]


def _smile(volatility: float, skew: float) -> SviParameters:
    """A quarter's smile, ``volatility`` at the money and rising to the left by its ``skew``."""

    total = volatility * volatility * 0.25
    b = 0.35 * volatility * 0.5 * skew
    return SviParameters(
        a=total - b * 0.1 * math.sqrt(1 - 0.6 * 0.6), b=b, rho=-0.6, m=0.0, sigma=0.1
    )


@functools.cache
def quarter(n: int, *, said: float = SAID, together: float = TOGETHER) -> Quarter:
    """The ``n``-th quarter. In the sixth, one day takes every share down by a quarter, and they
    move twice as far each day after."""

    draw = Draw(25_000 + n)
    first = date(2024, 1, 2) + timedelta(days=91 * n)
    days, on = [first], first
    while len(days) < DAYS + 1:
        on += timedelta(days=1)
        if on.weekday() < 5:
            days.append(on)
    closes: dict[str, list[float]] = {name: [100.0] for name in NAMES}
    # A dividend of a dollar and a half, on a day of its own, for the first four.
    pays = {name: 20 + 8 * place for place, name in enumerate(NAMES[:4])}
    crash = 40 if n % 8 == 5 else None
    index = [1000.0]
    for day in range(1, DAYS + 1):
        market = draw.normal(1 / math.sqrt(252))
        moved = []
        for name in NAMES:
            own = draw.normal(1 / math.sqrt(252))
            move = ALONE[name] * (math.sqrt(together) * market + math.sqrt(1 - together) * own)
            if day == crash:
                move -= 0.25
            elif crash is not None and day > crash:
                move *= 2.0
            moved.append(move)
            last = closes[name][-1]
            closes[name].append(last * (1 + move) - (1.5 if pays.get(name) == day else 0.0))
        index.append(index[-1] * (1 + sum(moved) / len(NAMES)))
    smiles = {name: _smile(volatility * 1.03, 0.5) for name, volatility in ALONE.items()}
    implied = [volatility * 1.03 / len(NAMES) for volatility in ALONE.values()]
    square = sum(
        a * b * (1.0 if i == j else said)
        for i, a in enumerate(implied) for j, b in enumerate(implied)
    )  # fmt: skip
    smiles["INDEX"] = _smile(math.sqrt(square), 0.8)
    return Quarter(
        first, tuple(days), {**{k: tuple(v) for k, v in closes.items()}, "INDEX": tuple(index)},
        pays, smiles,
    )  # fmt: skip


# -- the swaps ---------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Swap:
    """One quarter's swap on one underlying: its contract, its strike and what it settles at."""

    name: str
    record: InstrumentRecord
    counted: InstrumentRecord
    strike: Decimal
    realized: Decimal
    marks: tuple[tuple[date, Decimal], ...]


def _closes(at_: date) -> float:
    return at("America/New_York", at_, "16:00")


def _adjusted(seen: Quarter, name: str) -> tuple[float, ...]:
    """A share's closes as its swap counts them: a dividend is given back to the day it went."""

    closes = seen.closes[name]
    gone = seen.dividends.get(name)
    if gone is None:
        return closes
    held = closes[gone - 1] / (closes[gone] + 1.5) * closes[gone]
    return tuple(close * held / closes[gone - 1] for close in closes[:gone]) + closes[gone:]


CAP = 2.5
QUOTED = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D(0)), NoFee(), NoTax()
)


def swaps_of(
    n: int, *, at_the_money: bool = False, adjusts: bool = True, capped: bool = False,
    said: float = SAID, together: float = TOGETHER,
) -> dict[str, Swap]:  # fmt: skip
    """The quarter's nine swaps.

    ``at_the_money`` strikes and marks each at its volatility at the money. ``adjusts`` gives a
    share's dividend back before its variance is counted. ``capped`` pays no more on a share than
    two and a half times its strike as a volatility, struck for that.
    """

    seen, made = quarter(n, said=said, together=together), {}
    ends = _closes(seen.days[-1]) + 3600
    for name, smile in seen.smiles.items():
        fair = fair_variance(smile, 0.25, wings=(-2.0, 2.0), steps=400)
        if at_the_money:
            fair = FairVariance(smile.total_variance(0.0), 0.25, fair.wings)
        rate = fair.rate
        closes = _adjusted(seen, name) if adjusts else seen.closes[name]
        most = CAP * CAP * rate if capped and name != "INDEX" else None
        if most is not None:
            # Struck so that it is worth nothing with its cap: for less than one without.
            rate += _marked(closes[:1], fair, rate, most)
        strike = to_grid(100 * rate, "0.0001")
        realized = 100 * realized_variance(closes, DAILY)
        if most is not None:
            realized = min(realized, 100 * most)
        counted = InstrumentRecord(f"RV-{name}-{n}", AssetType.INDEX, "XOTC", "USD")
        record = InstrumentRecord(
            f"VAR-{name}-{n}", AssetType.FORWARD, "XOTC", "USD", last_trade_at=ends,
            economics=InstrumentEconomics(
                UNIT, SettlementModel.CASH_EQUITY, allows_negative_prices=True
            ),
            margin=MarginTerms(MarginBasis.PER_CONTRACT, D(1500), D(1200), purchase_on_margin=True,
                               sale_on_margin=True),
            terms=ForwardContractTerms(
                underlying=counted.asset_id, delivers_at=ends, delivery_price=strike,
                settlement=SettlementStyle.CASH,
            ),
        )  # fmt: skip
        marks = []
        for day in range(0, DAYS, 5):
            left = (DAYS - day) / 252
            rest = FairVariance(fair.rate * left, left, fair.wings)
            marks.append((seen.days[day], to_grid(
                100 * _marked(closes[: day + 1], rest, float(strike) / 100, most), "0.0001"
            )))  # fmt: skip
        made[name] = Swap(name, record, counted, strike, to_grid(realized, "0.0001"), tuple(marks))
    return made


#: The deviation of the logarithm of a quarter's variance: what a dealer in caps would say.
UNSURE = 0.6


def _marked(
    closes: Iterable[float], rest: FairVariance, strike: float, most: float | None
) -> float:
    given: dict[str, Any] = {
        "strike": strike, "observed": tuple(closes), "remaining": rest, "convention": DAILY,
        "discount": 1.0,
    }  # fmt: skip
    if most is None:
        return variance_swap_value(**given)
    left = math.sqrt(rest.years / 0.25)
    return capped_variance_value(cap=most, uncertainty=UNSURE * left, **given)


@dataclass(frozen=True, slots=True)
class Dealer:
    """What a dealer asks beyond the middle, in hundredths of variance: on the index and a share."""

    index: Decimal
    share: Decimal


#: A dealer who deals at the middle.
FREELY = Dealer(D(0), D(0))


def book_of(swaps: Mapping[str, Swap], *, dealer: Dealer = FREELY, money: Decimal = MONEY) -> Book:
    """Each swap quoted at its marks, every one of them at the week's close."""

    data, deliveries = [], []
    for name in ("INDEX", *NAMES):
        swap = swaps[name]
        half = dealer.index if name == "INDEX" else dealer.share
        for day, mark in swap.marks:
            data.append(quote(swap.record, _closes(day), mark - half, mark + half, 10**6))
        ends = swap.record.last_trade_at
        assert ends is not None
        deliveries.append(ScheduledDelivery(
            ForwardDelivery(swap.record.asset_id, swap.realized), ends
        ))  # fmt: skip
        data.append(quote(swap.counted, ends + 60, swap.realized, swap.realized, 1))
    return Book(
        [each for swap in swaps.values() for each in (swap.record, swap.counted)], data,
        cash=money, schedule=RunSchedule.of(deliveries=deliveries), timing=FillTiming.SAME_EVENT,
        costs=QUOTED, margin=PerPositionMargin(),
    )  # fmt: skip


class Apart(KeepsState):
    """Sells ``units`` of the first swap and buys ``each`` of the others, all at once, and waits."""

    KEEPS = ("done",)

    def __init__(self, records: tuple[str, ...], units: int, each: int) -> None:
        self.records, self.units, self.each = records, units, each
        self.done = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done or event.quote.asset_id != self.records[-1]:
            return ()
        self.done = True
        legs = (Leg(self.records[0], D(-self.units)),
                *(Leg(name, D(self.each)) for name in self.records[1:]))  # fmt: skip
        return (Intent(IDEA, "APART", D(1), kind=IntentKind.PACKAGE, legs=legs,
                       timestamp=event.quote.timestamp),)  # fmt: skip


def traded(
    swaps: Mapping[str, Swap], *, units: int = 400, each: int = 50, everywhere: bool = False,
    **book: Any,
) -> RunState:  # fmt: skip
    names = tuple(swaps[name].record.asset_id for name in ("INDEX", *NAMES))
    go = play_everywhere if everywhere else play
    return go(book_of(swaps, **book), partial(Apart, names, units, each), "quotes")


def by_hand(swaps: Mapping[str, Swap], *, units: int = 400, each: int = 50,
            dealer: Dealer = FREELY) -> Decimal:  # fmt: skip
    """What is realized less what was struck, for each, in dollars."""

    index = swaps["INDEX"]
    made = units * (index.strike - index.realized - dealer.index)
    for name in NAMES:
        swap = swaps[name]
        made += each * (swap.realized - swap.strike - dealer.share)
    return made * UNIT


QUARTERS = range(8)
#: The quarter in which they all fell.
CRASH = 5


def _squared(variance: Decimal | float) -> float:
    """A variance, in hundredths, as the volatility it is the square of, per cent."""

    return round(10 * math.sqrt(float(variance)), 2)


@E.iteration(
    why="Eight shares' variance less their index's is how far apart they move, and is never less "
    "than nothing. What it costs is the difference of what their options imply.",
    changed="Four hundred units of the index sold at its volatility at the money, squared, and "
    "fifty of each share bought at its own; held for the quarter, and settled at the squares of "
    "the closes' returns.",
    remains="Nobody sells a variance swap at the volatility at the money. And some of the shares "
    "fell by a dividend on one of the days.",
)
def test_1_the_squares_of_what_is_quoted() -> Results:
    made = {}
    for n in QUARTERS:
        swaps = swaps_of(n, at_the_money=True, adjusts=False)
        run = traded(swaps)
        made[n] = cash(run) - MONEY
        assert made[n] == by_hand(swaps)
    first = swaps_of(0, at_the_money=True, adjusts=False)
    return {
        "struck at, per cent a year": {"the index": _squared(first["INDEX"].strike),
                                       "the share it is least": _squared(first["CO3"].strike)},
        "earned, quarter by quarter, dollars": list(made.values()),
    }  # fmt: skip


@E.iteration(
    why="What a dealer pays for variance is what every strike of the smile is worth together, and "
    "an index's smile is steep. And a share that goes without its dividend has not moved.",
    changed="Each swap struck at the whole of its smile; and a dividend given back to the day it "
    "went, as a contract on one share says.",
    remains="One unit of the index against one of the shares is not one risk against another.",
)
def test_2_the_whole_of_the_smile() -> Results:
    earned = []
    for n in QUARTERS:
        swaps = swaps_of(n)
        run = traded(swaps)
        earned.append(cash(run) - MONEY)
        assert earned[-1] == by_hand(swaps)
    first, before = swaps_of(0), swaps_of(0, at_the_money=True, adjusts=False)
    paying = [name for name in NAMES if name in quarter(0).dividends]
    return {
        "struck at, per cent a year": {"the index": _squared(first["INDEX"].strike),
                                       "the share it is least": _squared(first["CO3"].strike)},
        "counted as variance of a dividend of 1.5%, hundredths": [
            before[name].realized - first[name].realized for name in paying
        ],
        "earned, quarter by quarter, dollars": earned,
    }  # fmt: skip


def _weights(swaps: Mapping[str, Swap]) -> dict[str, int]:
    """How many of each share against four hundred of the index, by what they are to offset."""

    shares = [float(swaps[name].strike) for name in NAMES]
    index = float(swaps["INDEX"].strike)
    roots = sum(math.sqrt(each) for each in shares) / len(NAMES)
    return {
        "as much variance": 50,
        "as much for a point of volatility": round(50 * math.sqrt(index) / roots),
        "as much while nothing moves": round(50 * index / (sum(shares) / len(shares))),
    }


@E.iteration(
    why="The shares' variance is nearly twice the index's. As much of each is a bet that "
    "everything will move, whatever moves together.",
    changed="Three sizes of the shares' side: as much variance as the index's, as much for a "
    "point of volatility, and as much as the index's pays while nothing moves. Each marked and "
    "margined week by week.",
    remains="No dealer deals at the middle, and a dealer in one share's variance will not owe "
    "more than so much.",
)
def test_3_how_much_of_each() -> Results:
    table = {}
    for name in _weights(swaps_of(0)):
        quiet, lowest = [], []
        for n in QUARTERS:
            swaps = swaps_of(n)
            each = _weights(swaps)[name]
            run = traded(swaps, each=each)
            earned = cash(run) - MONEY
            assert earned == by_hand(swaps, each=each)
            if n == CRASH:
                crashed = earned
            else:
                quiet.append(earned)
            lowest.append(min(point.total_equity for point in points(run)) - MONEY)
        table[name] = {
            "each share": each, "earned in seven quarters, dollars": sum(quiet, D(0)),
            "and in the one they all fell in": crashed,
            "the account's lowest on the way": round(min(lowest)),
        }  # fmt: skip
    return table


#: A tenth of a hundredth on the index, and a quarter of one on a share.
DEALER = Dealer(D("0.10"), D("0.25"))
LITTLE = D(1_500_000)


@E.iteration(
    why="A swap on one share's variance pays no more than two and a half times its strike, and "
    "one on an index pays all of it. On the one day it matters, they are not the same promise.",
    changed="Each side dealt at what a dealer asks; the shares' swaps capped, and struck for that "
    "with the variance left taken as uncertain; in an account of a million and a half.",
    remains="One number for how much together the shares were, and one for how much was said.",
    found=("V45-F74",),
)
def test_4_no_more_than_so_much() -> Results:
    told = {}
    for name, capped in (("without a cap", False), ("with one", True)):
        earned, called, at_first = [], 0, D(0)
        for n in QUARTERS:
            swaps = swaps_of(n, capped=capped)
            each = _weights(swaps)["as much for a point of volatility"]
            run = traded(swaps, each=each, dealer=DEALER, money=LITTLE)
            earned.append(cash(run) - LITTLE)
            calls = [e for e in run.pipeline.risk.events if isinstance(e, MarginCall)]
            if not calls:
                assert earned[-1] == by_hand(swaps, each=each, dealer=DEALER)
            called += len(calls)
            at_first += sum((swaps[share].strike for share in NAMES), D(0)) / 64
        told[name] = {
            "the shares struck at, hundredths": at_first,
            "earned, quarter by quarter, dollars": earned,
            "called for margin": called,
        }
    return told


@E.iteration(
    why="What is earned is how much less together they moved than was said, so it can be said for "
    "any of either, and eight quarters can be drawn of each.",
    changed="Shares that move together by four measures against options that say three, eight "
    "quarters of each; and the quarter they fell in through every driver, with its margin calls.",
    remains="Whether what options say of an index is more than what comes of it is not something "
    "a drawn market can answer.",
)
def test_5_what_was_said_and_what_came() -> Results:
    table = {}
    for together in (0.15, 0.30, 0.45, 0.60):
        for said in (0.30, 0.45, 0.60):
            made = D(0)
            for n in QUARTERS:
                if n != CRASH:
                    swaps = swaps_of(n, said=said, together=together)
                    each = _weights(swaps)["as much for a point of volatility"]
                    made += cash(traded(swaps, each=each, dealer=DEALER)) - MONEY
            table[f"moved {together}, said {said}"] = round(made)
    swaps = swaps_of(CRASH, capped=True)
    each = _weights(swaps)["as much for a point of volatility"]
    run = traded(swaps, each=each, dealer=DEALER, money=LITTLE, everywhere=True)
    return {
        "earned in seven quarters, dollars": table,
        "through every driver, the quarter they fell in, dollars": cash(run) - LITTLE,
    }
