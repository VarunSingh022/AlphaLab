"""S45-07: be short what is dear to borrow, and leave before the lender calls."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import DailyAccrual, DailyBorrowFee, RunSchedule, ScheduledBorrowFee
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.daycount import DayCount
from alphalab.execution.policy import FillTiming
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.controls import ShortSalePrice, ShortSaleTest, TradingControls
from alphalab.instrument.record import InstrumentRecord
from alphalab.risk.events import BuyIn
from alphalab.runtime import VenueCalendars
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
    bar,
    bought,
    cash,
    held,
    hours,
    instance,
    known,
    play,
    play_everywhere,
    sessions,
    share,
    to_grid,
    worth,
)

E = Experiment(
    7,
    "Be short what is dear to borrow, and leave before the lender calls",
    hypothesis="Shares that are dear to borrow fall by more than their fee. What the fee does not "
    "say is that the lender may ask for them back, and does so as the price runs.",
    rationale="Whoever lends a share at a third of its value a year does so because many think it "
    "will fall. They are right on most days and all leave by one door on the others.",
    markets=("United States",),
    instruments="Twenty-four shares, each with what may be borrowed of it, for how much, and when "
    "the lender wants it back.",
    data="Simulated: 170 sessions. A share falls by one and a half times its fee on average. Of "
    "the dearest, some are called back while the price climbs by a tenth a day for five days.",
    conventions=("M14", "M32"),
    construction="The same sum short of each of the five dearest to borrow, chosen anew on the "
    "first session of each month.",
    execution="Next opens. A lender's deadline is met by the engine, at the market's price and "
    "with the lender's premium.",
    risk_and_accounting="The fee accrues each night on the night's price, weekends included. What "
    "is bought in is paid for by the strategy whose short it was.",
    limitations="How often lenders call, and how far prices run when they do, are the "
    "simulation's. No lender's book was read.",
)

XNYS = hours("XNYS", "America/New_York", ("09:30", "16:00"))
NY = partial(at, "America/New_York")
STAKE, MOST = D(40_000), 5
#: What borrowing costs a year, by how dear it is; of the dearest, nothing is to be had.
FEES = ("0.005", "0.03", "0.12", "0.30", "0.45", "0.90")
DAYS = sessions(XNYS, "2026-01-05", 170)


@dataclass(frozen=True)
class Market:
    """What the shares did, what lending them cost, and when they were called back."""

    records: tuple[InstrumentRecord, ...]
    bars: tuple[Any, ...]
    called: Mapping[str, int]

    @property
    def told(self) -> tuple[Any, ...]:
        """Each share's fee, the evening it is set, and a lender's notice the same way."""

        rows = []
        for record in self.records:
            assert record.borrow is not None
            for entry in record.borrow.entries:
                what, value = ("notice", 1) if entry.buy_in_at else ("fee", entry.annual_rate)
                rows.append((record.asset_id, what, value, entry.effective_at, entry.effective_at))
        return known("lenders", rows)


def market(seed: int, *, calls: float = 0.35, count: int = 24) -> Market:
    """Shares that fall with their fee, and some of the dear ones called back on the way."""

    draw, records, bars, called = Draw(seed), [], [], {}
    for n in range(count):
        fee = D(FEES[n % len(FEES)])
        none = fee == D(FEES[-1])
        entries = [BorrowAvailability(NY(DAYS[0], "07:00"), D(0 if none else 10**6), fee)]
        call = 15 + int(draw.unit() * 130) if fee >= D("0.30") and draw.chance(calls) else None
        if call is not None and not none:
            # Told one evening that a tenth of it may stay; two sessions later the rest is bought.
            entries.append(BorrowAvailability(
                NY(DAYS[call], "18:00"), D(100), fee * 2,
                buy_in_at=NY(DAYS[call + 2], "15:00"), buy_in_premium=D("0.01"),
            ))  # fmt: skip
            entries.append(BorrowAvailability(NY(DAYS[call + 15], "18:00"), D(10**6), fee))
        record = share(f"S{n:02d}", borrow=BorrowTerms(tuple(entries), DayCount.ACT_360))
        if call is not None:
            called[record.symbol] = call
        records.append(record)
        price, drift = 30.0 + 40.0 * draw.unit(), -1.5 * float(fee) / 252
        for k, day in enumerate(DAYS):
            opened = price * (1 + draw.normal(0.004))
            if call is not None and call < k <= call + 5:
                price *= 1.10
            elif call is not None and call + 5 < k <= call + 15:
                price *= 0.955
            else:
                price = opened * (1 + drift + draw.normal(0.012))
            bars.append(bar(record, NY(day, "16:00"), to_grid(price), opens=to_grid(opened)))
    return Market(tuple(records), tuple(bars), called)


SEEN = market(700)


class Dearest(KeepsState):
    """Short the dearest to borrow, chosen on the first session of each month.

    ``asks`` are the shares it takes to be dear. One it is refused, for there is nothing to
    borrow, it replaces by the next. ``leaves`` covers a share on the evening its lender calls.
    """

    KEEPS = ("fees", "month", "refused", "called")

    def __init__(self, records: Iterable[InstrumentRecord], *, leaves: bool = False) -> None:
        self.records = {record.asset_id: record for record in records}
        self.leaves = leaves
        self.fees: dict[str, Decimal] = {}
        self.month = 0
        self.refused: set[str] = set()
        self.called: set[str] = set()

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        one = event.record.subject
        if event.record.metric == "notice":
            self.called.add(one)
        else:
            self.fees[one] = D(event.record.value)
            self.called.discard(one)
        return ()

    def _short(self, context: Any, one: str, now: float) -> Intent:
        units = (STAKE / context.market.price(one)).quantize(D(1))
        return ask(self.records[one], -units, now)

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        short = {one for one in self.records if context.holdings.quantity(one) < 0}
        month = XNYS.local_datetime(now).month
        if month != self.month:
            self.month = month
            dear = [one for one in sorted(self.fees, key=lambda o: (-self.fees[o], o))
                    if one not in self.refused and one not in self.called]  # fmt: skip
            wanted = set(dear[:MOST])
            leave, enter = short - wanted, wanted - short
        else:
            leave, enter = (short & self.called if self.leaves else set()), set()
        out = [ask(self.records[o], -context.holdings.quantity(o), now) for o in sorted(leave)]
        return [*out, *(self._short(context, one, now) for one in sorted(enter))]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        """What cannot be borrowed is struck off, and the next dearest asked for."""

        if event.status != "rejected" or "borrow" not in event.reason.lower():
            return ()
        self.refused.add(event.instrument)
        rest = [one for one in sorted(self.fees, key=lambda o: (-self.fees[o], o))
                if one not in self.refused and context.holdings.quantity(one) == 0
                and one not in self.called]  # fmt: skip
        taken = MOST - sum(context.holdings.quantity(one) < 0 for one in self.records)
        place = len(self.refused) - 1
        return (self._short(context, rest[place], event.timestamp),) if taken > 0 else ()


TOPICS = ("slices", "orders", "observations")
#: The lender's charge is worked out each evening and paid on the first of the month.
EVENING = DailyAccrual("America/New_York", time(18, 30))


def months() -> list[tuple[date, date]]:
    firsts = [DAYS[0], *(b for a, b in pairwise(DAYS) if a.month != b.month)]
    return [(a, b) for a, b in zip(firsts, [*firsts[1:], DAYS[-1]], strict=True) if a < b]


def fees() -> list[DailyBorrowFee]:
    return [
        DailyBorrowFee(ScheduledBorrowFee(a, b, NY(b, "08:00"), "borrow"), EVENING)
        for a, b in months()
    ]


def book_of(seen: Market, *, lent: bool = True, charged: bool = False, **more: Any) -> Book:
    """``lent`` says whether shares are borrowed from anyone, or are simply sold."""

    records = seen.records if lent else [replace(r, borrow=None) for r in seen.records]
    return Book(
        records, seen.bars, timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(observations=seen.told, borrow_fees=fees() if charged else ()),
        calendars=VenueCalendars({"XNYS": XNYS}), **more,
    )  # fmt: skip


def shorts(run: RunState, seen: Market) -> dict[str, Decimal]:
    """What each share earned, from its fills and its last price: what it took in, less its cost."""

    last = {b.asset_id: b.close for b in seen.bars}
    return {
        r.symbol: -sum((q * p + c for _, q, p, c in bought(run, r)), D(0))
        + held(run, r) * last[r.asset_id]
        for r in seen.records
        if bought(run, r)
    }


@E.iteration(
    why="A table of prices and of borrowing fees is all a study of this needs, it is said.",
    changed="The five dearest to borrow, forty thousand dollars of each sold short every month.",
    remains="It sold what nobody would lend it: the dearest are dear because there are none.",
)
def test_1_the_dearest_on_paper() -> Results:
    run = play(book_of(SEEN, lent=False), partial(Dearest, SEEN.records), *TOPICS)
    earned = shorts(run, SEEN)
    assert worth(run, SEEN.bars, *SEEN.records) == 1_000_000 + sum(earned.values())
    nowhere = [r.symbol for n, r in enumerate(SEEN.records) if n % 6 == 5]
    return {
        "shares sold short": len(earned),
        "earned, dollars": sum(earned.values()),
        "earned in shares nobody would lend, dollars": sum(earned.get(s, D(0)) for s in nowhere),
    }


@E.iteration(
    why="Most of what iteration 1 earned came from shares of which there were none to borrow.",
    changed="Each share has what its lender offers, by the evening it was offered. An order for "
    "what cannot be borrowed is refused, and the next dearest is asked for in its place.",
    remains="What is borrowed is paid for, each night, and nothing here pays.",
)
def test_2_only_what_somebody_lends() -> Results:
    run = play(book_of(SEEN), partial(Dearest, SEEN.records), *TOPICS)
    earned, said = shorts(run, SEEN), instance(run, IDEA)
    refused = sorted(r.symbol for r in SEEN.records if r.asset_id in said.refused)
    assert refused == sorted(r.symbol for n, r in enumerate(SEEN.records) if n % 6 == 5)
    assert not set(refused) & set(earned)
    return {
        "shares nobody lends": refused,
        "shares sold short": len(earned),
        "earned, dollars": sum(earned.values()),
    }


def owed(run: RunState, seen: Market) -> Decimal:
    """Every night's fee by hand: what was short at half past six, at the day's close and rate."""

    closes = {(b.asset_id, XNYS.local_datetime(b.timestamp).date()): b.close for b in seen.bars}
    total = D(0)
    for record in seen.records:
        trail = bought(run, record)
        assert record.borrow is not None
        price, night = D(0), DAYS[0]
        while trail and night < DAYS[-1]:
            price = closes.get((record.asset_id, night), price)
            now = NY(night, "18:30")
            short = max(-sum((q for stamp, q, _, _ in trail if stamp <= now), D(0)), D(0))
            entry = record.borrow.in_effect(now)
            assert entry is not None
            total += short * price * entry.annual_rate / 360
            night += timedelta(days=1)
    return total


@E.iteration(
    why="A share that costs a third of its value a year to be short of has to fall by more than "
    "that. Iteration 2 paid nothing.",
    changed="The lender's fee is taken on every night's price, weekends among them, and paid on "
    "the first of the month; the strategy learns no more than it did.",
    remains="The lender has never asked for anything back at a price.",
)
def test_3_every_night_is_paid_for() -> Results:
    free = play(book_of(SEEN), partial(Dearest, SEEN.records), *TOPICS)
    run = play(book_of(SEEN, charged=True), partial(Dearest, SEEN.records), *TOPICS)
    assert [f.quantity for f in run.pipeline.fills] == [f.quantity for f in free.pipeline.fills]
    charged, by_hand = cash(free) - cash(run), owed(run, SEEN)
    assert abs(charged - by_hand) < D("0.50"), (charged, by_hand)
    before = sum(shorts(run, SEEN).values())
    return {
        "earned before the fee, dollars": before,
        "the lenders' fee, dollars": charged,
        "earned, dollars": before - charged,
        "of what was earned, the lenders had": float(charged / before),
    }


@E.iteration(
    why="A lender who wants shares back gives notice, and buys them in two sessions later at "
    "whatever they cost by then. Is it better to go when the letter comes?",
    changed="The same book covers a share on the evening its lender calls. And one share that fell "
    "by a tenth the day before it is wanted may be sold short only above the bid.",
    remains="One history, with its five calls.",
)
def test_4_when_the_lender_calls() -> Results:
    stays, goes = (
        play(book_of(SEEN, charged=True), partial(Dearest, SEEN.records, leaves=leaves), *TOPICS)
        for leaves in (False, True)
    )
    made = [e for e in stays.pipeline.risk.events if isinstance(e, BuyIn)]
    assert made and not [e for e in goes.pipeline.risk.events if isinstance(e, BuyIn)]
    by_id = {r.asset_id: r for r in SEEN.records}
    premium = D(0)
    for event in made:
        # Bought at the next open beyond the hundred that may stay, and a hundredth of it charged.
        (when, units, price, _) = next(
            f for f in bought(stays, by_id[event.asset_id]) if f[0] > event.timestamp
        )
        assert units == event.short - event.available
        premium += units * price / 100
    assert premium > 0

    # The price test, on one share: a fall of an eighth in a day, and the two days after it.
    fell = share("FELL", borrow=BorrowTerms(
        (BorrowAvailability(1.0, None, D("0.30")),), DayCount.ACT_360
    ))  # fmt: skip
    closes = [D(40), D(35), D("34.50"), D("35.20"), D(33), D(33)]
    data = [bar(fell, NY(day, "16:00"), c, opens=c) for day, c in zip(DAYS, closes, strict=False)]
    test = ShortSaleTest(
        fell.asset_id, NY(DAYS[1], "15:00"), NY(DAYS[3], "09:30"), ShortSalePrice.ABOVE_BID
    )
    tested = play(
        Book([fell], data, timing=FillTiming.NEXT_OPEN,
             controls=TradingControls(short_sale_tests=(test,))),
        partial(Insists, fell), "slices", "orders",
    )  # fmt: skip
    ((when, units, price, _),) = bought(tested, fell)
    assert (when, units, price) == (data[3].timestamp, D(-1000), D("35.20"))
    why = instance(tested, IDEA).told
    return {
        "called back": len(SEEN.called),
        "bought in": len(made),
        "the lenders' premium on it, dollars": premium.quantize(D("0.01")),
        "earned by staying, dollars": worth(stays, SEEN.bars, *SEEN.records) - 1_000_000,
        "earned by leaving at the notice, dollars": worth(goes, SEEN.bars, *SEEN.records)
        - 1_000_000,
        "orders refused by the price test": len(why),
        "sold above the bid at": price,
    }


class Insists(KeepsState):
    """Sells short at the market, and where it may not, above the last price it was shown."""

    KEEPS = ("told", "done")

    def __init__(self, record: InstrumentRecord) -> None:
        self.record, self.done = record, False
        self.told: list[str] = []

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        day = XNYS.local_datetime(event.timestamp).date()
        if day != DAYS[1]:
            return ()
        return (ask(self.record, -1000, event.timestamp),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status != "rejected":
            return ()
        self.told.append(event.reason)
        above = context.market.price(self.record.asset_id) + D("0.01")
        return (ask(self.record, -1000, event.timestamp, terms=OrderTerms.limit(above)),)


@E.iteration(
    why="Five calls in one history say little. How often may lenders call before the whole idea "
    "earns nothing, and does a run stopped between a notice and its deadline go on the same?",
    changed="The chance that a dear share is called back is swept over markets not seen before, "
    "for a book that stays and one that leaves; and the run goes through every driver.",
    remains="The chance itself is a number to be had from a lender, and none was asked.",
)
def test_5_how_often_they_may_call() -> Results:
    swept: dict[str, dict[str, Decimal]] = {"stays": {}, "leaves": {}}
    for calls in (0.0, 0.9):
        for name, leaves in (("stays", False), ("leaves", True)):
            total = D(0)
            for seed in (711, 712):
                seen = market(seed, calls=calls)
                run = play(book_of(seen, charged=True),
                           partial(Dearest, seen.records, leaves=leaves), *TOPICS)  # fmt: skip
                total += worth(run, seen.bars, *seen.records) - 1_000_000
            swept[name][str(calls)] = (total / 2).quantize(D(1))
    never = swept["stays"]["0.0"]
    assert never == swept["leaves"]["0.0"] and swept["leaves"]["0.9"] > swept["stays"]["0.9"]
    play_everywhere(book_of(SEEN, charged=True), partial(Dearest, SEEN.records), *TOPICS)
    return {
        **{f"earned by one that {name}, by the chance of a call, dollars": each
           for name, each in swept.items()},
        "chance at which one that stays earns nothing": float(
            never / (never - swept["stays"]["0.9"]) * D("0.9")
        ),
    }  # fmt: skip
