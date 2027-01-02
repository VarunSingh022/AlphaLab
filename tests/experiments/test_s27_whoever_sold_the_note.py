"""S45-27: sell notes that end when shares recover, and hedge what was promised."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.contract_payments import PublishedPrice, structured_note_payments
from alphalab.backtesting.rates_payments import PaymentTime
from alphalab.backtesting.schedule import ScheduledInterest
from alphalab.common.currency_units import CurrencyUnits
from alphalab.conventions.daycount import DayCount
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
from alphalab.instrument.revision import TermsRevision
from alphalab.portfolio import FinancingTier
from alphalab.rates import (
    DiscountCurve,
    Interpolation,
    NoteAutocall,
    PayoffSegment,
    Pillar,
    StructuredNoteTerms,
    UnderlyingModel,
    value_structured_note,
)
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    ask,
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
    27,
    "Sell notes that end when shares recover, and hedge what was promised",
    hypothesis="A note that pays six per cent a year unless shares fall by a quarter is sold for "
    "more than it is worth. Whoever sells it keeps the difference if he can make the rest of the "
    "promise himself, by dealing in the index each week.",
    rationale="Who buys it wants six per cent where a deposit pays three, and does not ask what "
    "the put he has sold is worth.",
    markets=("South Korea",),
    instruments="A one-year note on an index of Seoul, a million won each, that ends at the first "
    "quarter the index stands at nineteen twentieths of where it began or nine tenths; and the "
    "small future on the index, fifty thousand won a point.",
    data="Simulated: the index day by day, at a volatility a little under the one it is priced "
    "at, and a year in which it falls by a tenth in a morning. The future's size and tick are the "
    "exchange's.",
    conventions=("M49",),
    construction="Ten thousand notes sold at a hundred; as many futures as the notes would gain "
    "or lose for a point of the index.",
    execution="Once a week at the close, in whole contracts.",
    risk_and_accounting="The notes' money is the issuer's until it is paid back, and what they "
    "are worth is owed all the while. The won has no smaller unit.",
    limitations="One note on one index, at one volatility for every strike. An issuer has "
    "hundreds of them, whose promises meet at the same levels as every other issuer's.",
)

SEOUL = functools.partial(at, "Asia/Seoul")
START = date(2024, 9, 4)
ASKED = [START + timedelta(days=91 * n) for n in (1, 2, 3, 4)]
#: Each quarter's level. What is paid if the index stands there is three parts in two hundred
#: more than the whole for each quarter gone by.
LEVELS = ("0.95", "0.95", "0.90", "0.85")
EACH, FLOOR = D("0.015"), D("0.75")
NOTES, FACE = 10_000, D(1_000_000)
RATE, YIELD, PRICED = 0.03, 0.018, 0.22
MONEY = D(4_000_000_000)
WON = CurrencyUnits({"KRW": 0})

INDEX = InstrumentRecord("K2I", AssetType.INDEX, "XKRX", "KRW")
FUTURE = InstrumentRecord(
    "K2M", AssetType.FUTURE, "XKRX", "KRW",
    economics=InstrumentEconomics(D(50_000), SettlementModel.FUTURES_VARIATION),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(1_500_000), D(1_000_000)),
)  # fmt: skip
NOTE = InstrumentRecord(
    "ELS-SEP25", AssetType.STRUCTURED_NOTE, "XOTC", "KRW",
    economics=InstrumentEconomics(FACE / 100, SettlementModel.CASH_EQUITY),
    margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.02"), D("0.01"), sale_on_margin=True),
    last_trade_at=SEOUL(ASKED[-1] + timedelta(days=2), "09:00"),
    terms=StructuredNoteTerms(
        currency="KRW", issue=START, maturity=ASKED[-1] + timedelta(days=2), notional=FACE,
        underlying=INDEX.asset_id, initial=D(350), coupons=(),
        autocalls=tuple(
            NoteAutocall(day, day + timedelta(days=2), D(level), 1 + EACH * n)
            for n, (day, level) in enumerate(zip(ASKED[:-1], LEVELS, strict=False), 1)
        ),
        final_observed=ASKED[-1],
        payoff=(
            # Under three quarters it pays what the index has left, and above, the whole or more.
            PayoffSegment(D(0), FLOOR, D(0), D(1)),
            PayoffSegment(FLOOR, D(LEVELS[-1]), D(1), D(0)),
            PayoffSegment(D(LEVELS[-1]), None, 1 + EACH * 4, D(0)),
        ),
    ),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Year:
    """The index's closes from the day the note is sold, each weekday."""

    closes: Mapping[date, Decimal]

    @property
    def weeks(self) -> list[date]:
        """The days it deals on: every Wednesday, which each quarter's day is one of."""

        return [day for day in self.closes if day.weekday() == START.weekday()]

    def ends(self) -> tuple[date, int]:
        """The day whose close ends the note, and which quarter's it is."""

        for n, (day, level) in enumerate(zip(ASKED, LEVELS, strict=True), 1):
            if self.closes[day] >= 350 * D(level) or n == len(ASKED):
                return day, n
        raise AssertionError

    def redeemed(self) -> Decimal:
        """What the note pays, a part of its face, by its words."""

        day, n = self.ends()
        left = self.closes[day] / 350
        if left >= D(LEVELS[n - 1]):
            return 1 + EACH * n
        return left if left < FLOOR else D(1)


@functools.cache
def year(seed: int, *, volatility: float = 0.19, falls: bool = False, drift: float = 0.0) -> Year:
    """A year of closes. ``falls`` takes a tenth of it on one morning of its twentieth week."""

    draw, price, closes, day = Draw(27_000 + seed), 350.0, {START: D(350)}, START
    while day < ASKED[-1]:
        day += timedelta(days=1)
        if day.weekday() > 4:
            continue
        move = draw.normal(volatility / math.sqrt(252)) + drift / 252
        if falls and day == START + timedelta(days=138):
            move -= 0.10
        price *= 1 + move
        closes[day] = to_grid(price)
    return Year(closes)


@functools.cache
def _curve(day: date) -> DiscountCurve:
    pillars = [day + timedelta(days=365 * k) for k in (1, 3)]
    return DiscountCurve(
        "KRW-FLAT", "KRW", day, DayCount.ACT_365_FIXED,
        tuple(Pillar(p, math.exp(-RATE * (p - day).days / 365)) for p in pillars),
        Interpolation.LOG_LINEAR_DISCOUNT, None,
    )  # fmt: skip


PATHS = 800


@functools.cache
def worth(day: date, spot: Decimal, fixed: tuple[Decimal, ...], volatility: float) -> float:
    """What a hundred of the note is worth, by the same draws whatever the day and the price.

    ``fixed`` is the index at each quarter's day so far.
    """

    terms = NOTE.terms
    assert isinstance(terms, StructuredNoteTerms)
    model = UnderlyingModel(
        INDEX.asset_id, spot, volatility, YIELD, dict(zip(ASKED, fixed, strict=False))
    )
    valued = value_structured_note(
        terms, underlyings=[model], discount=_curve(day), paths=PATHS, seed=27
    )
    return valued.valuation.value / float(FACE) * 100


def _fixed(closes: Mapping[date, Decimal], day: date) -> tuple[Decimal, ...]:
    return tuple(closes[asked] for asked in ASKED if asked <= day)


def slope(day: date, spot: Decimal, fixed: tuple[Decimal, ...], volatility: float) -> float:
    """What a note's hundred gains for a point of the index: a hundredth either side of it."""

    step = to_grid(spot / 100)
    up, down = (worth(day, spot + side * step, fixed, volatility) for side in (1, -1))
    return (up - down) / (2 * float(step))


def _forward(day: date, spot: Decimal) -> Decimal:
    """The future that ends with the note's last quarter."""

    return to_grid(float(spot) * math.exp((RATE - YIELD) * (ASKED[-1] - day).days / 365), "0.02")


def note_of(seen: Year) -> InstrumentRecord:
    """The note, which stops being dealt in on the day that ends it, as is known on that day."""

    over, _ = seen.ends()
    if over == ASKED[-1]:
        return NOTE
    closes = SEOUL(over, "15:45")
    return replace(NOTE, revisions=(TermsRevision(closes, last_trade_at=closes + 900),))


def book_of(
    seen: Year, *, costs: ExecutionCostModel = FREE, apart: str = "0", sold_at: str = "100",
    priced: float = PRICED, interest: bool = False, days: bool = False,
) -> Book:  # fmt: skip
    """The note and the future each week, or each day where ``days``: the note first at what it is
    sold at, and after at what it is worth at a volatility of ``priced``."""

    data, half, (over, _) = [], D(apart), seen.ends()
    for day in seen.closes if days else seen.weeks:
        if day > over:
            break
        spot, stamp = seen.closes[day], SEOUL(day, "15:45")
        # Marked once a week. Once the day that ends it is read, it is worth what it will pay.
        mark = None
        if day == over:
            mark = seen.redeemed() * 100
        elif day.weekday() == START.weekday():
            mark = to_grid(worth(day, spot, _fixed(seen.closes, day), priced), "0.0001")
        if day == START:
            first = stamp - 900
            data.append(quote(INDEX, first, spot, spot, 1))
            data.append(quote(NOTE, first, D(sold_at), D(sold_at), 10**6))
            future = _forward(day, spot)
            data.append(quote(FUTURE, first, future - half, future + half, 10**5))
        data.append(quote(INDEX, stamp, spot, spot, 1))
        if mark is not None:
            data.append(quote(NOTE, stamp, mark, mark, 10**6))
        future = _forward(day, spot)
        data.append(quote(FUTURE, stamp, future - half, future + half, 10**5))
    last = SEOUL(over + timedelta(days=2), "12:00")
    data.append(quote(INDEX, last, seen.closes[over], seen.closes[over], 1))
    paid = structured_note_payments(
        note_of(seen), {}, PaymentTime("Asia/Seoul", time(9)), start=data[0].timestamp, end=last,
        prices=[PublishedPrice(INDEX.asset_id, asked, seen.closes[asked], SEOUL(asked, "15:45"))
                for asked in ASKED if asked <= over],
    )  # fmt: skip
    earned = [ScheduledInterest(
        "KRW", START, over, SEOUL(over, "23:00"), DayCount.ACT_365_FIXED,
        (FinancingTier(None, D(repr(RATE))),), D(repr(RATE)), reference="deposit",
    )] if interest else []  # fmt: skip
    return Book(
        [INDEX, note_of(seen), FUTURE], data, cash=MONEY, currency="KRW",
        timing=FillTiming.SAME_EVENT, costs=costs, margin=PerPositionMargin(),
        account={"currency_units": WON},
        schedule=RunSchedule.of(
            settlements=paid.settlements, distributions=paid.distributions, interest=earned
        ),
    )  # fmt: skip


class Issuer(KeepsState):
    """Sells the notes, and holds as many futures as they move by.

    Args:
        how: ``"none"`` holds no futures; ``"whole"`` the notes' whole face while the index is
            under the level that loses money; ``"priced"`` what a hundredth either way moves them.
        priced: The volatility it values them at.
        loose: How many futures it may be short of that, or over it, before it deals.
    """

    KEEPS = ("fixed", "over", "held")

    def __init__(self, how: str = "priced", *, priced: float = PRICED, loose: int = 0) -> None:
        self.how, self.priced, self.loose = how, priced, loose
        self.fixed: list[Decimal] = []
        self.over = False
        #: How many futures it wanted, each time it looked.
        self.held: list[int] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != FUTURE.asset_id or self.over:
            return ()
        now = event.quote.timestamp
        day = datetime.fromtimestamp(now, ZoneInfo("Asia/Seoul")).date()
        spot = context.market.price(INDEX.asset_id)
        asked = []
        if not self.held:
            asked.append(ask(NOTE, -NOTES, now))
        if day in ASKED:
            self.fixed.append(spot)
            level = D(LEVELS[len(self.fixed) - 1])
            self.over = spot >= 350 * level or len(self.fixed) == len(ASKED)
        wanted = 0 if self.over else self._futures(day, spot)
        self.held.append(wanted)
        change = D(wanted) - context.holdings.quantity(FUTURE.asset_id)
        if change and (self.over or abs(change) > self.loose):
            asked.append(ask(FUTURE, change, now))
        return asked

    def _futures(self, day: date, spot: Decimal) -> int:
        if self.how == "none":
            return 0
        if self.how == "whole":
            return round(NOTES * FACE / 350 / 50_000) if spot < 350 * FLOOR else 0
        # A note's hundred moves by this for a point; a future by what the forward does.
        each = slope(day, spot, tuple(self.fixed), self.priced) * float(FACE) / 100
        ahead = math.exp((RATE - YIELD) * (ASKED[-1] - day).days / 365)
        return round(NOTES * each / (50_000 * ahead))


def by_hand(run: RunState, seen: Year) -> Decimal:
    """What the notes brought and cost, and each future to the last price it was marked at."""

    over, _ = seen.ends()
    last = _forward(over, seen.closes[over])
    made = NOTES * FACE * (1 - seen.redeemed())
    for _, units, price, cost in bought(run, FUTURE):
        made += units * 50_000 * (last - price) - cost
    return made


YEARS = (1, 2, 3, 4, 5, 6, 7, 8)
MILLION = 1_000_000


def _spread(made: Sequence[Decimal]) -> dict[str, object]:
    """A year's result on average, how far apart they are, and the worst: in millions of won."""

    each = [float(one) / MILLION for one in made]
    mean = sum(each) / len(each)
    apart = math.sqrt(sum((one - mean) ** 2 for one in each) / (len(each) - 1))
    return {
        "on average": round(mean, 1),
        "deviation": round(apart, 1),
        "worst": round(min(each), 1),
    }


@E.iteration(
    why="The buyer loses if the index ends the year under three quarters of where it began. So "
    "the seller gains then, and has only to give that back.",
    changed="Ten thousand notes sold at a hundred, and futures on the whole of their face held "
    "while the index is under three quarters, and none while it is not.",
    remains="What is promised when the index does well is not hedged by anything.",
)
def test_1_only_when_it_has_fallen() -> Results:
    told = {}
    for how in ("none", "whole"):
        made = []
        for n in YEARS:
            seen = year(n)
            run = play(book_of(seen), partial(Issuer, how), "quotes")
            made.append(cash(run, "KRW") - MONEY)
            # Each note is paid in whole won, and so is each day's gain on the futures.
            assert abs(made[-1] - by_hand(run, seen)) <= len(points(run))
        told["hedged only under three quarters" if how == "whole" else "not hedged"] = _spread(made)
    return {
        "a hundred of the note is worth, on the day it is sold": round(
            worth(START, D(350), (), PRICED), 2
        ),
        "quarters the note lasted, year by year": [year(n).ends()[1] for n in YEARS],
        "made in a year, millions of won": told,
    }


@E.iteration(
    why="A promise moves with the index long before it is broken. What it moves by can be worked "
    "out each week, and that is how much of the index to own.",
    changed="The note valued each week from eight hundred drawn years, the same ones each time, "
    "with the index a hundredth up and down; and as many futures as the difference.",
    remains="The ten billion won it was paid are earning nothing.",
)
def test_2_what_it_moves_by() -> Results:
    made, most = [], 0
    for n in YEARS:
        seen = year(n)
        run = play(book_of(seen), Issuer, "quotes")
        made.append(cash(run, "KRW") - MONEY)
        assert abs(made[-1] - by_hand(run, seen)) <= len(points(run))
        most = max(most, *instance(run, IDEA).held)
    return {
        "made in a year, millions of won": _spread(made),
        "year by year": [round(float(one) / MILLION, 1) for one in made],
        "most futures held": most,
        "the whole of the notes' face is, in futures": round(NOTES * FACE / 350 / 50_000),
    }


@E.iteration(
    why="The notes' money is lent to the issuer until they end, and lends at three per cent. What "
    "the issuer keeps, on average, is what it was sold for less what it was worth.",
    changed="Interest on what the account holds; the notes owed at what they are worth each week, "
    "and the futures charged for each day; every payment a whole number of won.",
    remains="A future is dealt in at one price, however many.",
)
def test_3_the_money_is_lent() -> Results:
    made, lowest, lent = [], [], []
    for n in YEARS:
        seen = year(n)
        run = play(book_of(seen, interest=True), Issuer, "quotes")
        made.append(cash(run, "KRW") - MONEY)
        assert cash(run, "KRW") == cash(run, "KRW").to_integral_value()
        lent.append(made[-1] - by_hand(run, seen))
        # From the second look on: at the first the notes are still marked at what they sold for.
        lowest.append(min(point.total_equity for point in points(run)) - MONEY)
    return {
        "sold for more than it was worth by, millions of won": round(
            (100 - worth(START, D(350), (), PRICED)) * float(NOTES * FACE) / 100 / MILLION, 1
        ),
        "made in a year, millions of won": _spread(made),
        "of it interest, on average": round(float(sum(lent, D(0))) / len(lent) / MILLION, 1),
        "the account's lowest in any year": round(float(min(lowest)) / MILLION, 1),
    }


#: A tick of the small future, half of it either side, and what a broker takes.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D(1_000)), NoFee(), NoTax()
)


@E.iteration(
    why="A hedge dealt once a week is a week old, and one morning in the twentieth week the index "
    "opens a tenth down. And every change is paid for.",
    changed="Two sides and a broker; dealt every week, every day, and every day but only when it "
    "is twenty futures out; in a year of one quarter and one of four, and in each with the fall.",
    remains="It is hedged at the volatility it was sold at, which the index need not have.",
)
def test_4_a_week_old() -> Results:
    table = {}
    for name, days, loose in (("weekly", False, 0), ("daily", True, 0),
                              ("daily, when twenty out", True, 20)):  # fmt: skip
        for falls in (False, True):
            made, dealt = [], 0
            for n in (1, 4):
                book = book_of(year(n, falls=falls), costs=DEALT, apart="0.01", days=days,
                               interest=True)  # fmt: skip
                run = play(book, partial(Issuer, loose=loose), "quotes")
                made.append(cash(run, "KRW") - MONEY)
                dealt += sum(int(abs(units)) for _, units, _, _ in bought(run, FUTURE))
            told = _spread(made) | {"futures dealt a year": round(dealt / 2)}
            table[f"{name}{', with the fall' if falls else ''}"] = told
    return table


@E.iteration(
    why="Nobody knows the volatility of a year that has not been. Whoever sold the note has "
    "bought a put from everyone who holds one, and a quiet year costs it what the put cost.",
    changed="Years of three volatilities, hedged at the one it was sold at and at each year's "
    "own; and one year through every driver, with its note ended and its won whole.",
    remains="A smile would value the two levels at two volatilities, and this does not.",
)
def test_5_the_volatility_it_had() -> Results:
    table = {}
    for had in (0.14, 0.22, 0.30):
        for known in (False, True):
            made = []
            for n in YEARS[:4]:
                book = book_of(year(n, volatility=had), costs=DEALT, apart="0.01", interest=True)
                strategy = partial(Issuer, priced=had if known else PRICED)
                made.append(cash(play(book, strategy, "quotes"), "KRW") - MONEY)
            table[f"had {had}, hedged at {'it' if known else PRICED}"] = _spread(made)
    book = book_of(year(4, falls=True), costs=DEALT, apart="0.01", interest=True)
    run = play_everywhere(book, Issuer, "quotes")
    return {
        "made in a year, millions of won": table,
        "through every driver, the fourth year with its fall, won": cash(run, "KRW") - MONEY,
    }
