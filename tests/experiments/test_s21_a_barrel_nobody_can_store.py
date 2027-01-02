"""S45-21: be short the barrel nobody can store, against the next one, in April 2020."""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

from alphalab.common.order_terms import OrderTerms
from alphalab.conventions import subtract_business_days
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
from alphalab.risk.events import MarginCall
from alphalab.runtime import JudgedAt
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    at,
    bought,
    cash,
    hours,
    instance,
    play,
    play_everywhere,
    quote,
)

E = Experiment(
    21,
    "Be short the barrel nobody can store, against the next one",
    hypothesis="Each month whoever owns oil by its nearest future and has no tank sells it and "
    "buys the next, in the last days it trades. When the tanks are full nobody takes the other "
    "side, and the nearest falls against the next until they have done.",
    rationale="A future of oil is a promise of a thousand barrels in Oklahoma in May. Who cannot "
    "take them has to be out by a day he knows and everybody else does.",
    markets=("United States",),
    instruments="Crude oil futures of New York, April to October 2020, a thousand barrels each.",
    data="Recorded: the settlements of the three nearest contracts, each day from 24 February to "
    "26 June 2020, from the Energy Information Administration. Simulated: the margin, ten "
    "thousand dollars a contract, and a tick between the bid and the ask.",
    conventions=("M30", "M34", "M44"),
    construction="As many contracts short in the nearest as long in the next, from ten trading "
    "days before its last one until two.",
    execution="At the settlement, as the exchange lets an order be.",
    risk_and_accounting="Paid and charged each day by what each contract settled at, which was "
    "less than nothing on the twentieth of April.",
    limitations="Four months, one of them the one everybody knows of. They are no sample, and are "
    "not read as one.",
)

#: The days New York's exchange did not trade, of those months.
NEW_YORK = hours(
    "XNYM", "America/New_York", ("00:00", "17:00"),
    holidays=frozenset({date(2020, 4, 10), date(2020, 5, 25)}),
)  # fmt: skip
SETTLES = partial(at, "America/New_York", clock="14:30")
MONEY, BARRELS = D(2_000_000), D(1_000)
TICK = D("0.01")


@functools.cache
def recorded() -> dict[date, tuple[Decimal, ...]]:
    """The settlements of the first, second and third nearest contracts, by day."""

    file = json.loads((Path(__file__).parent / "data/crude_futures_2020.json").read_text())
    days = [datetime.strptime(day, "%y%m%d").date() for day in file["dates"].split()]
    columns = [[D(v) for v in file[name].split()] for name in ("first", "second", "third")]
    return dict(zip(days, zip(*columns, strict=True), strict=True))


DAYS = tuple(recorded())


def last_day(month: int) -> date:
    """The last day a month's contract trades: three business days before the twenty-fifth of the
    month before, or before the last business day until then where that is none."""

    day = date(2020, month - 1, 25)
    while not NEW_YORK.is_trading_day(day):
        day -= timedelta(days=1)
    return subtract_business_days(day, 3, (NEW_YORK,))


@dataclass(frozen=True, eq=False)
class Contract:
    """One month's contract: its settlements, from the day it is the third nearest to its last."""

    record: InstrumentRecord
    last: date
    settled: Mapping[date, Decimal]


def future(symbol: str) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, AssetType.FUTURE, "XNYM", "USD",
        economics=InstrumentEconomics(BARRELS, SettlementModel.FUTURES_VARIATION,
                                      allows_negative_prices=True),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(10_000), D(9_000)),
    )  # fmt: skip


@functools.cache
def contracts() -> tuple[Contract, ...]:
    """April's to October's, each put together from the three columns it passed through."""

    made = []
    for month, letter in zip(range(4, 11), "JKMNQUV", strict=True):
        settled = {}
        for day, prices in recorded().items():
            # The nearest is the first month whose last day has not gone by.
            nearest = next(m for m in range(4, 12) if last_day(m) >= day)
            if 0 <= month - nearest < 3:
                settled[day] = prices[month - nearest]
        made.append(Contract(future(f"CL{letter}0"), last_day(month), settled))
    return tuple(made)


#: The two columns as if each were something that could be held: what a chart of "the" price is.
FIRST, SECOND = future("CL1"), future("CL2")


def book_of(*, series: bool = False, costs: ExecutionCostModel = FREE, money: Decimal = MONEY,
            spread: bool = False, at_least_nothing: bool = False,
            judged_at: JudgedAt = JudgedAt.WHOLE_INSTANT) -> Book:  # fmt: skip
    """``series`` quotes the two columns in the place of the contracts. ``at_least_nothing`` is of
    a contract that does not say it may be worth less."""

    half = TICK / 2 if spread else D(0)
    data = []
    for day, prices in recorded().items():
        shown = (
            [(FIRST, prices[0]), (SECOND, prices[1])] if series
            else [(c.record, c.settled[day]) for c in contracts() if day in c.settled]
        )  # fmt: skip
        for record, settled in shown:
            data.append(quote(record, SETTLES(day), settled - half, settled + half, 10**5))
    records = [FIRST, SECOND] if series else [c.record for c in contracts()]
    if at_least_nothing:
        records = [
            replace(r, economics=InstrumentEconomics(BARRELS, SettlementModel.FUTURES_VARIATION))
            for r in records
        ]
    return Book(
        records, data, cash=money,
        timing=FillTiming.SAME_EVENT, costs=costs, margin=PerPositionMargin(),
        judged_at=judged_at,
    )  # fmt: skip


class AlwaysRolled(KeepsState):
    """Short the first column and long the second, all the while, as if each were a contract."""

    KEEPS = ("in_",)

    def __init__(self) -> None:
        self.in_ = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        day = NEW_YORK.local_datetime(event.timestamp).date()
        if event.quote.asset_id != SECOND.asset_id or (self.in_ and day != DAYS[-1]):
            return ()
        way, self.in_ = D(-1 if self.in_ else 1), True
        legs = (Leg(FIRST.asset_id, D(-1)), Leg(SECOND.asset_id, D(1)))
        return (Intent(IDEA, "COLUMNS", way, timestamp=event.timestamp, kind=IntentKind.PACKAGE,
                       legs=legs),)  # fmt: skip


def left(day: date, last: date) -> int:
    """How many trading days there are from one to another: none on the last."""

    return sum(1 for each in DAYS if day < each <= last)


class Squeezed(KeepsState):
    """Short the nearest contract and long the next from ``begin`` trading days before its last
    one until ``end``; ``way`` of minus one is whoever deals with it.

    Ten of each, or, with ``risk``, as many as would have moved that many dollars on a day like
    the last twenty. ``stop`` leaves an order to buy back, or to sell, at that price.
    """

    KEEPS = ("held", "books", "moves", "seen")

    def __init__(self, *, begin: int = 10, end: int = 2, way: int = 1, risk: float = 0.0,
                 stop: Decimal | None = None) -> None:  # fmt: skip
        self.begin, self.end, self.way, self.risk, self.stop = begin, end, way, risk, stop
        #: The place of the nearest contract it is in, and how many it is short.
        self.held: tuple[int, int] | None = None
        #: Each time it was in: the nearest contract's symbol and how many.
        self.books: list[tuple[str, int]] = []
        self.moves: list[float] = []
        self.seen: tuple[int, float] | None = None

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        day = NEW_YORK.local_datetime(now).date()
        place = next(n for n, c in enumerate(contracts()) if c.last >= day)
        near, far, last = contracts()[place : place + 3]
        if event.quote.asset_id != last.record.asset_id:
            return ()  # a day's three are shown one after another, and this is not the last
        between = float(context.market.price(far.record.asset_id)
                        - context.market.price(near.record.asset_id))  # fmt: skip
        if self.seen is not None and self.seen[0] == place:
            self.moves.append(between - self.seen[1])
        self.seen = (place, between)
        days = left(day, near.last)
        if self.held is None and self.end < days <= self.begin and near.last <= DAYS[-1]:
            units = self._size() * self.way
            self.held = (place, units)
            self.books.append((near.record.symbol, units))
            found = [self._spread(near, far, units, now)]
            if self.stop is not None:
                # A long is sold, and a short bought, once the price has gone through it.
                terms = OrderTerms.stop(self.stop)
                found.append(
                    Intent(IDEA, near.record.asset_id, D(units), terms=terms, timestamp=now)
                )
            return found
        if self.held is not None and (self.held[0] != place or days <= self.end):
            (was, units), self.held = self.held, None
            near, far = contracts()[was], contracts()[was + 1]
            have = context.holdings.quantity(near.record.asset_id)
            return () if not have else (self._spread(near, far, -units, now),)
        return ()

    def _size(self) -> int:
        """How many, by what one has been worth on a day; ten where nothing is asked for."""

        past = self.moves[-20:]
        if not self.risk or len(past) < 5:
            return 10
        usual = math.sqrt(math.fsum(m * m for m in past) / len(past))
        return max(1, min(100, round(self.risk / (usual * float(BARRELS)))))

    def _spread(self, near: Contract, far: Contract, units: int, now: float) -> Intent:
        legs = (Leg(near.record.asset_id, D(-1)), Leg(far.record.asset_id, D(1)))
        return Intent(IDEA, f"{near.record.symbol} SPREAD", D(units), timestamp=now,
                      kind=IntentKind.PACKAGE, legs=legs)  # fmt: skip


def a_barrel(begin: int, end: int) -> dict[str, float]:
    """What a barrel short in each contract against the next gained between two days of it."""

    made = {}
    for near, far in pairwise(contracts()[:5]):
        first, out = (subtract_business_days(near.last, n, (NEW_YORK,)) for n in (begin, end))
        wide = [float(far.settled[day] - near.settled[day]) for day in (first, out)]
        made[near.record.symbol] = wide[1] - wide[0]
    return made


@E.iteration(
    why="Take the price of oil and the price of the one after, as every chart shows them, and be "
    "short the one and long the other.",
    changed="One of each from February to June, in the two columns as if each were something to "
    "hold; then the same in the contracts themselves, each pair given up on the last day its "
    "nearer one traded.",
    remains="A column goes from one month's oil to another's overnight, and nobody is paid the "
    "difference. This one hides eight dollars a barrel.",
)
def test_1_two_columns_of_a_chart() -> Results:
    columns = play(book_of(series=True), AlwaysRolled, "quotes")
    contract = sum(a_barrel_held().values())
    return {
        "by the columns, dollars a barrel": float((cash(columns) - MONEY) / BARRELS),
        "by the contracts, dollars a barrel": contract,
        "the same, pair by pair": a_barrel_held(),
    }


def a_barrel_held() -> dict[str, float]:
    """What a barrel short in each against the next gained, from one's last day to the other's."""

    made, begun = {}, DAYS[0]
    for near, far in pairwise(contracts()[:6]):
        out = min(near.last, DAYS[-1])
        wide = [float(far.settled[day] - near.settled[day]) for day in (begun, out)]
        made[near.record.symbol] = wide[1] - wide[0]
        begun = out
    return made


@E.iteration(
    why="Who has no tank sells in the last days, not before. The idea is about ten days of each "
    "month.",
    changed="The contracts, each until its own last day by the exchange's rule: in ten trading "
    "days before it, and out two before.",
    remains="Ten contracts in March, when the pair moved ten cents a day, and ten in April, when "
    "it moved a dollar.",
)
def test_2_ten_days_of_each_month() -> Results:
    run = play(book_of(), Squeezed, "quotes")
    a_month = a_barrel(10, 2)
    by_hand = sum((D(str(round(m, 2))) * 10 * BARRELS for m in a_month.values()), D(0))
    assert cash(run) - MONEY == by_hand
    return {
        "last days": [str(c.last) for c in contracts()[:5]],
        "gained by each, dollars a barrel": a_month,
        "earned, dollars": cash(run) - MONEY,
    }


#: Half a tick's spread, and what a broker and the exchange take for a contract.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("2.50")), NoFee(), NoTax()
)
RISK = 20_000.0


def equity(run: RunState) -> dict[date, float]:
    """What the account was worth at each settlement."""

    return {NEW_YORK.local_datetime(s.timestamp).date(): float(s.total_equity)
            for s in run.pipeline.portfolio_snapshots}  # fmt: skip


@E.iteration(
    why="Who held one day longer than we did was paid on a price of minus thirty-seven dollars. A "
    "contract has to say that it may be worth less than nothing, or that day is no price at all.",
    changed="Contracts that say so. As many of them as would have moved twenty thousand dollars "
    "on a day like the last twenty, since a percent of such a price says nothing; a tick and a "
    "fee for each; every day's payment worked out from the settlements.",
    remains="Out two days before the last. Why two?",
    found=("V45-F68",),
)
def test_3_as_many_as_move_twenty_thousand() -> Results:
    run = play(book_of(costs=DEALT, spread=True), partial(Squeezed, risk=RISK), "quotes")
    paid, worth = float(MONEY), equity(run)
    held: dict[str, Decimal] = {}
    fills = [(NEW_YORK.local_datetime(stamp).date(), c, units, price)
             for c in contracts() for stamp, units, price, _ in bought(run, c.record)]  # fmt: skip
    largest = 0.0
    for before, day in zip((None, *DAYS), DAYS, strict=False):
        moved = math.fsum(
            float(units * (c.settled[day] - c.settled[before]) * BARRELS)
            for c in contracts()
            if before is not None and (units := held.get(c.record.symbol, D(0)))
        )  # fmt: skip
        paid, largest = paid + moved, max(largest, abs(moved))
        # What the account was worth as the day settled, before what was dealt at it.
        assert abs(worth[day] - paid) < 0.01, (day, worth[day], paid)
        for on, c, units, price in fills:
            if on == day:
                paid -= float(units * (price - c.settled[day]) * BARRELS + abs(units) * D("2.50"))
                held[c.record.symbol] = held.get(c.record.symbol, D(0)) + units
    assert abs(float(cash(run)) - paid) < 0.01 and not any(held.values())
    # The same held a day longer, in contracts that say nothing and in ones that say it.
    unsaid, said = (
        play(book_of(at_least_nothing=silent), partial(Squeezed, end=1), "quotes")
        for silent in (True, False)
    )
    assert (len(unsaid.skipped), len(said.skipped)) == (1, 0)
    return {
        "ten a day longer, in contracts worth at least nothing, dollars": cash(unsaid) - MONEY,
        "the same in contracts that may be worth less, dollars": cash(said) - MONEY,
        "of each": dict(instance(run, IDEA).books),
        "earned, dollars": cash(run) - MONEY,
        "most paid or charged in a day, dollars": largest,
    }


@E.iteration(
    why="Whoever held one day longer in April had fifty dollars a barrel that evening, and "
    "nothing the next. And somebody was on the other side of it.",
    changed="Out on the last day, one before, two and three, in the same ten contracts; the one "
    "who bought the nearest from us, with an order to sell should it ever be worth a cent; and a "
    "book of both legs whose margin is read between one settlement of the day and the next.",
    remains="The day to be out is known to be good after it.",
    found=("V45-F68",),
)
def test_4_who_was_on_the_other_side() -> Results:
    by_day = {}
    for end in (3, 2, 1, 0):
        run = play(book_of(), partial(Squeezed, end=end), "quotes")
        by_day[f"out {end} days before"] = float(cash(run) - MONEY)
    other = play(book_of(money=D(400_000)), partial(Squeezed, way=-1, end=0, stop=TICK), "quotes")
    calls = [e for e in other.pipeline.risk.events if isinstance(e, MarginCall)]
    sold = [
        (str(NEW_YORK.local_datetime(stamp).date()), float(price))
        for stamp, units, price, _ in bought(other, contracts()[1].record)
        if units < 0
    ]
    # The book of the iteration before, a hundred contracts a side in March, judged both ways.
    called = {}
    for name, when in (("read between settlements", JudgedAt.EACH_RECORD),
                       ("read once all are in", JudgedAt.WHOLE_INSTANT)):  # fmt: skip
        book = book_of(costs=DEALT, spread=True, judged_at=when)
        run = play(book, partial(Squeezed, risk=RISK), "quotes")
        called[name] = {
            "called for margin": sum(isinstance(e, MarginCall) for e in run.pipeline.risk.events),
            "earned, dollars": cash(run) - MONEY,
        }
    return {
        "both legs on margin": called,
        "ten contracts, by the day it was out, dollars": by_day,
        "the one who bought April's from us": {
            "called for margin": len(calls),
            "sold at": sold,
            "left of 400,000 dollars": min(equity(other).values()),
        },
    }


@E.iteration(
    why="Is there anything here but one evening in April?",
    changed="In from five to twelve days before and out from three to none, each month by itself "
    "and all without May's contract; every driver, stopped on the evening of the twentieth.",
    remains="Without one month nothing is left. That month is the idea's best evidence and the "
    "worst reason to trade it.",
)
def test_5_without_one_evening() -> Results:
    swept: dict[str, dict[str, dict[str, float]]] = {}
    for begin in (5, 8, 12):
        row = swept[f"in {begin} days before"] = {}
        for end in (3, 2, 1, 0):
            made = a_barrel(begin, end)
            row[f"out {end} before"] = {
                "all": math.fsum(made.values()),
                "without May's": math.fsum(v for k, v in made.items() if k != "CLK0"),
            }
    play_everywhere(
        book_of(costs=DEALT, spread=True), partial(Squeezed, risk=RISK, end=0), "quotes"
    )
    return {"dollars a barrel, four months together": swept}
