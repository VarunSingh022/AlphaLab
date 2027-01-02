"""S45-05: own what an index will have to buy, and sell it to the index in the closing auction."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import Side
from alphalab.execution import (
    AssetLiquidity,
    AuctionImpact,
    CapacityModel,
    SquareRootImpact,
    capacity_curve,
)
from alphalab.execution.charges import (
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeSchedule,
)
from alphalab.execution.costs import FREE, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming, SharedLiquidityCap
from alphalab.instrument import HistoricalUniverse, MembershipChange, MembershipKind
from alphalab.runtime import VenueCalendars, charges_paid
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    Book,
    D,
    Draw,
    ask,
    at,
    bar,
    bought,
    cash,
    held,
    hours,
    known,
    play,
    play_everywhere,
    sessions,
    share,
    to_grid,
)

E = Experiment(
    5,
    "Own what an index will have to buy, and sell it to the index in the closing auction",
    hypothesis="A fund that copies an index buys what joins it at one price: the close of the day "
    "it joins. Who the newcomers are is announced two weeks before, and the close of that day is "
    "dearer than the days either side of it.",
    rationale="A copy is judged by how closely it follows, not by what it pays. Its orders are "
    "known in size, in side and in time, and nobody else has to trade then.",
    markets=("South Korea",),
    instruments="Shares in won, in single units.",
    data="Simulated: four reviews, two of them after a tax on sales rose. What joins has been "
    "rising, which is why it joins; it goes on rising once it is named, is bid up in the closing "
    "auction of the day it joins, and gives that back.",
    conventions=("M11",),
    construction="The same sum in each newcomer; from iteration 3 no more than a part of what it "
    "trades in a day.",
    execution="Next opens after the announcement, and an order for the closing auction of the day.",
    risk_and_accounting="A tax on every sale whose rate changed on 1 January 2026, and a sale that "
    "is itself a part of the auction it is made in.",
    limitations="The size of the drift and of the auction's premium are the simulation's.",
)

XKRX = hours("XKRX", "Asia/Seoul", ("09:00", "15:30"))
WON = D(10_000_000_000)
UNIVERSE = "INDEX-200"
DAILY = 400_000


@dataclass(frozen=True)
class Review:
    announced: date
    effective: date
    joins: tuple[Any, ...]


@dataclass(frozen=True)
class Tape:
    reviews: tuple[Review, ...]
    bars: tuple[Any, ...]
    history: HistoricalUniverse
    #: The day a reader of the index's web page finds against each name.
    listed: Mapping[str, date]


def tape(seed: int, *, premium: float = 0.03, drift: float = 0.004) -> Tape:
    """Four reviews of three newcomers each, sixty days apart."""

    draw, days = Draw(seed), sessions(XKRX, "2025-09-01", 200)
    reviews, bars, changes, listed = [], [], [], {}
    for r, first in enumerate((20, 65, 110, 155)):
        announced, effective = days[first], days[first + 10]
        joins = tuple(share(f"K{r}{n}", "XKRX", "KRW") for n in range(3))
        reviews.append(Review(announced, effective, joins))
        for record in joins:
            changes.append(
                MembershipChange(
                    UNIVERSE,
                    record.asset_id,
                    MembershipKind.ADDITION,
                    at("Asia/Seoul", effective, "15:30"),
                    at("Asia/Seoul", announced, "16:00"),
                )
            )
            listed[record.asset_id] = effective
            price = 50_000.0 * (1 + draw.unit())
            for k in range(-10, 21):
                day = days[first + k]
                opened = price
                price *= 1 + draw.normal(0.01) + (drift if -10 < k <= 10 else 0.0)
                volume, close = DAILY, price
                if k == 10:
                    # Bid up in the auction, in which three days' shares change hands.
                    close, volume = price * (1 + premium), 4 * DAILY
                bars.append(
                    bar(
                        record,
                        at("Asia/Seoul", day, "15:30"),
                        to_grid(close, "50"),
                        opens=to_grid(opened, "50"),
                        volume=volume,
                    )
                )
    history = HistoricalUniverse(UNIVERSE, tuple(changes))
    return Tape(tuple(reviews), tuple(bars), history, listed)


SEEN = tape(505)


def told(seen: Tape) -> tuple[Any, ...]:
    """Each review as the exchange published it, after the close."""

    return known(
        "reviews",
        [
            (
                record.asset_id,
                "joins",
                (review.effective - review.announced).days,
                at("Asia/Seoul", review.announced, "16:00"),
                at("Asia/Seoul", review.announced, "16:00"),
            )
            for review in seen.reviews
            for record in review.joins
        ],
    )


class OwnsTheNewcomers(KeepsState):
    """Buys what it is told will join, and sells on the day it does.

    ``auction`` sends the sale to that day's closing auction the evening before; without it the sale
    is made at the next open. ``listed`` is a table of joining dates read today, bought from three
    weeks before each: what a study made from the index's own page does without noticing.
    """

    KEEPS = ("due",)

    def __init__(
        self,
        seen: Tape,
        *,
        auction: bool = True,
        listed: bool = False,
        stake: Decimal = WON / 12,
        part: Decimal | None = None,
    ) -> None:
        self.records = {r.asset_id: r for review in seen.reviews for r in review.joins}
        self.table = dict(seen.listed) if listed else None
        self.auction, self.stake, self.part = auction, stake, part
        #: The day each joins, once it is known.
        self.due: dict[str, date] = {}

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.table is None:
            told_on = XKRX.local_datetime(event.timestamp).date()
            days = int(event.record.value)
            self.due[event.record.subject] = date.fromordinal(told_on.toordinal() + days)
        return ()

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.bar.asset_id, event.bar.timestamp
        today = XKRX.local_datetime(now).date()
        joins = self.due.get(one) if self.table is None else self.table[one]
        if joins is None:
            return ()
        units = context.holdings.quantity(one) + context.orders.net_quantity(one)
        tomorrow = sessions(XKRX, str(today), 2)[1]
        sells = tomorrow == joins if self.auction else today == joins
        if sells and units > 0:
            terms = OrderTerms.at_close() if self.auction else OrderTerms.market()
            return (ask(self.records[one], -units, now, terms=terms),)
        early = 0 < (joins - today).days <= 21
        if early and units == 0 and not sells and (joins - today).days > 1:
            size = self.stake / event.bar.close
            if self.part is not None:
                size = min(size, event.bar.volume * self.part)
            return (ask(self.records[one], size.quantize(D(1)), now),)
        return ()


TOPICS = ("bars", "observations")


def book_of(seen: Tape, **more: Any) -> Book:
    records = [record for review in seen.reviews for record in review.joins]
    return Book(
        records,
        seen.bars,
        cash=WON,
        currency="KRW",
        timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(observations=told(seen)),
        calendars=VenueCalendars({"XKRX": XKRX}),
        whole=True,
        **more,
    )


def earned(run: RunState) -> Decimal:
    return cash(run, "KRW") - WON


@E.iteration(
    why="To see whether what joins an index is worth owning while it waits, the simplest way: "
    "bought when it is named, sold once it is in.",
    changed="Each newcomer bought at the open after it is announced, and sold at the open after it "
    "has joined.",
    remains="The one price everyone has to pay is the close of that day, and this sells after it.",
    found=("V45-F53",),
)
def test_1_bought_when_named_sold_when_in() -> Results:
    run = play(book_of(SEEN), partial(OwnsTheNewcomers, SEEN, auction=False), *TOPICS)
    trips = [bought(run, record) for review in SEEN.reviews for record in review.joins]
    assert all(len(fills) == 2 and fills[0][1] == -fills[1][1] for fills in trips)
    assert earned(run) == -sum((q * p for fills in trips for _, q, p, _ in fills), D(0))
    return {
        "newcomers": len(trips),
        "earned, won": earned(run),
        "earned a newcomer, basis points": float(earned(run) / 12 / (WON / 12)) * 1e4,
    }


@E.iteration(
    why="A table of when each share joined holds only the day it did. A strategy built on it buys "
    "before anyone was told.",
    changed="The history of the index says when each change was announced as well as when it took "
    "effect, and the strategy is told on the evening it was. The careless one reads the table.",
    remains="It still sells a day late.",
)
def test_2_who_joins_is_known_two_weeks_before() -> Results:
    book = book_of(SEEN)
    honest, careless = (
        play(book, partial(OwnsTheNewcomers, SEEN, auction=False, listed=listed), *TOPICS)
        for listed in (False, True)
    )
    # The universe itself answers as of what was known: on the evening of the announcement, and not
    # the afternoon before it, who will be in on the day could be asked.
    review = SEEN.reviews[0]
    joins, there = {record.asset_id for record in review.joins}, SEEN.history.members
    day = at("Asia/Seoul", review.effective, "16:00")
    assert not joins & there(day, as_of=at("Asia/Seoul", review.announced, "15:59"))
    assert joins <= there(day, as_of=at("Asia/Seoul", review.announced, "16:00"))
    assert not joins & there(at("Asia/Seoul", review.effective, "15:00"), as_of=day)
    before = 0
    for each in SEEN.reviews:
        for record in each.joins:
            first = XKRX.local_datetime(bought(careless, record)[0][0]).date()
            before += first <= each.announced
            assert XKRX.local_datetime(bought(honest, record)[0][0]).date() > each.announced
    return {
        "earned with what was announced, won": earned(honest),
        "earned with the table, won": earned(careless),
        "newcomers the table bought before anyone was told": before,
    }


@E.iteration(
    why="A sum that is right for a large company is a week's trading of a small one, and Korea "
    "takes a tax of every sale, whose rate rose on 1 January 2026 between two of these reviews.",
    changed="No more than a twentieth of a day's volume, and the tax by the date of the sale: "
    "fifteen hundredths of a percent until the year ended and twenty after.",
    remains="Selling a day after the auction.",
)
def test_3_a_part_of_what_trades_and_a_tax_that_rose() -> Results:
    run = play(
        book_of(SEEN, costs=taxes()),
        partial(OwnsTheNewcomers, SEEN, auction=False, part=D("0.05")),
        *TOPICS,
    )
    by_rate: dict[str, Decimal] = {}
    for review in SEEN.reviews:
        for record in review.joins:
            _, (stamp, quantity, price, paid) = bought(run, record)
            rate = D("0.0015") if XKRX.local_datetime(stamp).year < 2026 else D("0.002")
            assert paid == (-quantity * price * rate).quantize(D(1))
            assert -quantity <= DAILY // 20
            by_rate[str(rate)] = by_rate.get(str(rate), D(0)) + paid
    # The same, itemized by the run itself.
    assert sum(fill.tax for fill in charges_paid(run.pipeline)) == sum(by_rate.values())
    return {
        "earned, won": earned(run),
        "tax paid by its rate, won": by_rate,
    }


ROOT = SquareRootImpact(D("0.01"))
#: The same for a part of a day's trading and for a part of the auction at its end.
BOTH = AuctionImpact(trading=ROOT, auction=ROOT)


def taxes(impact: Any = None) -> Any:
    """The tax on a sale from each day it was in force, as the securities tax act has it."""

    rates = (
        ChargeRate(D("0.0015")),
        ChargeRate(D("0.002"), effective_at=at("Asia/Seoul", "2026-01-01", "00:00")),
    )
    sales = frozenset({Side.SELL})
    charge = Charge("transaction tax", ChargeBasis.VALUE, rates, sales, role=ChargeRole.TAX)
    return ChargeSchedule((charge,)).costs(
        spread=NoSpread(), slippage=NoSlippage(), impact=impact or FREE.impact_model
    )


@E.iteration(
    why="The funds buy at one price. Selling to them means being in the auction they are in, with "
    "an order placed before anyone knows the price, and being a part of it.",
    changed="The sale goes to the closing auction of the day, as a market order on the close, at "
    "most a tenth of what the auction trades, and pays an impact that grows with the root of its "
    "part.",
    remains="One premium, and one size.",
    found=("V45-F54",),
)
def test_4_sold_to_the_funds_at_their_own_price() -> Results:
    book = book_of(SEEN, costs=taxes(BOTH), policy=SharedLiquidityCap(D("0.1"), False))
    late, auction = (
        play(book, partial(OwnsTheNewcomers, SEEN, auction=there, part=D("0.05")), *TOPICS)
        for there in (False, True)
    )
    closes = {(b.asset_id, b.timestamp): b for b in SEEN.bars}
    for review in SEEN.reviews:
        for record in review.joins:
            _, (stamp, quantity, price, _) = bought(auction, record)
            day = closes[record.asset_id, stamp]
            assert XKRX.local_datetime(stamp).date() == review.effective
            # A hundredth of the price for each root of the part of the auction taken.
            part = float(-quantity / day.volume)
            expected = float(day.close) * (1 - 0.01 * part**0.5)
            assert abs(float(price) - expected) < 0.01 * expected**0.5
    assert all(held(auction, record) == 0 for review in SEEN.reviews for record in review.joins)
    return {
        "earned selling the morning after, won": earned(late),
        "earned selling in the auction, won": earned(auction),
    }


@E.iteration(
    why="Everyone else has read the same announcement. What is left when more of the premium has "
    "gone, and how much money can the idea hold?",
    changed="The auction's premium is swept on reviews not seen before; the capital at which its "
    "own impact takes half a percent is worked out; and the run goes through every driver.",
    remains="What an auction pays in Seoul now is known to whoever has its tape.",
)
def test_5_what_is_left_when_others_know() -> Results:
    def average(premium: float) -> float:
        total = D(0)
        for seed in (511, 512, 513, 514):
            seen = tape(seed, premium=premium, drift=0.004 * premium / 0.03)
            run = play(
                book_of(seen, costs=taxes(BOTH)),
                partial(OwnsTheNewcomers, seen, part=D("0.05")),
                *TOPICS,
            )
            total += earned(run)
        return float(total / 4 / 1_000_000)

    swept = {premium: average(premium) for premium in (0.0, 0.015, 0.03)}
    assert swept[0.0] < swept[0.015] < swept[0.03]
    names = [
        AssetLiquidity(r.asset_id, D(75_000), D(4 * DAILY), D(1) / 3, "KRW", "XKRX")
        for r in SEEN.reviews[0].joins
    ]
    model = CapacityModel(D("0.1"), D(1), ROOT, D("0.002"), D(10) ** 13)
    levels = [D(10) ** 9 * n for n in (1, 10, 100)]
    curve = capacity_curve(model, names, levels, 1.0)
    play_everywhere(
        book_of(SEEN, costs=taxes(BOTH)), partial(OwnsTheNewcomers, SEEN, part=D("0.05")), *TOPICS
    )
    return {
        "earned over four reviews by the premium, million won": {
            str(key): value for key, value in swept.items()
        },
        "part of the auction and impact at 1, 10 and 100 billion won": [
            [each.quantize(D("0.0001")) for each in level[1:]] for level in curve
        ],
    }
