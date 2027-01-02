"""S45-06: buy the right to a share for less than it is worth, and sell the share it becomes."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledExchange
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.rounding import Ties
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import Side
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeRounding,
    ChargeSchedule,
)
from alphalab.execution.costs import NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.membership import (
    HistoricalUniverse,
    MembershipChange,
    MembershipKind,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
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
    play,
    play_everywhere,
    sessions,
    share,
    to_grid,
)

E = Experiment(
    6,
    "Buy the right to a share for less than it is worth, and sell the share it becomes",
    hypothesis="A company that sells new shares below the market gives its holders the right to "
    "them. Holders who will not pay sell the right in the two weeks it trades, all at once, and it "
    "goes for less than the share is worth less what it costs to take up.",
    rationale="A right is worth nothing on the day after its last. Whoever holds one has to pay, "
    "sell or lose it, and many of them did not ask for it.",
    markets=("United Kingdom",),
    instruments="A share and the nil-paid rights to it, both quoted in pence.",
    data="Simulated: a share at about 200 pence, two new ones for five at 120, and rights that "
    "trade below what they are worth by a part that closes as their last day nears.",
    conventions=("M17", "M18"),
    construction="As many shares short as rights bought: each pair is worth what it was bought at.",
    execution="Next opens; from iteration 3 the rights are taken up, and the shares they become "
    "delivered against the short.",
    risk_and_accounting="A price in pence and an account in pounds, a tax on what is bought, a "
    "holding that turns into a fifth more rights than it had shares, and a loan of shares.",
    limitations="How far rights trade below their worth is the simulation's statement.",
)

XLON = hours("XLON", "Europe/London", ("08:00", "16:30"))
POUNDS = D(1_000_000)
PENCE = InstrumentEconomics(D("0.01"), SettlementModel.CASH_EQUITY)
#: Two new shares for each five held, at 120 pence.
NEW, HELD, PRICE = D(2), D(5), D(120)
RATIO = NEW / HELD
FIRST, LAST = 10, 20


def share_of(**terms: Any) -> InstrumentRecord:
    return share("THAMES", "XLON", "GBP", economics=PENCE, **terms)


SHARE = share_of()


def rights(until: float | None = None) -> InstrumentRecord:
    """The rights, each turned into a share for 120 pence by its last day."""

    terms = ConversionTerms(
        (ConversionComponent(SHARE.asset_id, D(1)),), paid_per_unit=PRICE / 100, closes=until
    )
    return share("THAMES-NP", "XLON", "GBP", economics=PENCE, conversion=terms)


RIGHT = rights()


def listed(seen: Issue) -> HistoricalUniverse:
    """The rights on the list from the ex-day until the day after their last, and then nothing."""

    changes = (
        (MembershipKind.ADDITION, seen.ex, seen.ex, None, None),
        (MembershipKind.DELISTING, seen.last + 86_400, seen.ex, D(0), "GBP"),
    )
    return HistoricalUniverse(
        "NIL-PAID",
        tuple(MembershipChange("NIL-PAID", RIGHT.asset_id, *change) for change in changes),
    )


@dataclass(frozen=True)
class Issue:
    """The days about an issue: bars of the share and of the rights, and the days that matter."""

    bars: tuple[Any, ...]
    days: tuple[date, ...]

    @property
    def ex(self) -> float:
        return at("Europe/London", self.days[FIRST], "07:00")

    @property
    def last(self) -> float:
        return at("Europe/London", self.days[LAST], "11:00")


def issue(seed: int, *, below: float = 0.12, vol: float = 0.012) -> Issue:
    """A share that falls to what it is worth with its rights gone, and rights priced below theirs.

    With the right a share is worth ``C``; without it, five of them and two new ones at 120 are
    seven at (5C + 2 x 120) / 7. A right is worth that less 120, and trades ``below`` it by a part
    that closes over the ten days it trades.
    """

    draw, days = Draw(seed), sessions(XLON, "2026-03-02", 26)
    price, bars = 200.0, []
    before = price
    for n, day in enumerate(days):
        opened = before
        if n == FIRST:
            opened = float((HELD * D(repr(before)) + NEW * PRICE) / (HELD + NEW))
        price = opened * (1 + draw.normal(vol))
        stamp = at("Europe/London", day, "16:30")
        bars.append(bar(SHARE, stamp, to_grid(price), opens=to_grid(opened), volume=5_000_000))
        if FIRST <= n <= LAST - 1:
            open_, close_ = (
                (x - float(PRICE)) * (1 - below * (LAST - n) / (LAST - FIRST))
                for x in (opened, price)
            )
            bars.append(bar(RIGHT, stamp, to_grid(close_), opens=to_grid(open_)))
        before = price
    return Issue(tuple(bars), tuple(days))


SEEN = issue(606)


def takes_up(units: Decimal, now: float) -> Intent:
    """So many rights turned into shares, each paid for."""

    return Intent(IDEA, RIGHT.asset_id, units, timestamp=now, kind=IntentKind.CONVERT)


class BuysTheRight(KeepsState):
    """Buys rights on the first day they trade, and is short a share for each.

    ``takes_up`` pays for the shares on the last day and delivers them against the short; without
    it both are closed at the market.
    """

    KEEPS = ("asked",)

    def __init__(self, seen: Issue, *, units: int = 100_000, takes_up: bool = False) -> None:
        self.days, self.units, self.takes_up = seen.days, units, takes_up
        self.asked = False

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now, day = event.timestamp, XLON.local_datetime(event.timestamp).date()
        if day == self.days[FIRST]:
            return (ask(RIGHT, self.units, now), ask(SHARE, -self.units, now))
        if day == self.days[LAST - 2] and not self.takes_up:
            units = context.holdings.quantity(RIGHT.asset_id)
            return (ask(RIGHT, -units, now), ask(SHARE, units, now))
        if day == self.days[LAST - 1] and self.takes_up and not self.asked:
            self.asked = True
            return (takes_up(context.holdings.quantity(RIGHT.asset_id), now),)
        return ()


def book_of(seen: Issue, *records: InstrumentRecord, **more: Any) -> Book:
    return Book(
        records or (SHARE, RIGHT), seen.bars, cash=POUNDS, currency="GBP",
        timing=FillTiming.NEXT_OPEN, **more,
    )  # fmt: skip


@E.iteration(
    why="To see whether rights that trade below their worth can be had, and what the gap is worth "
    "when it closes by itself.",
    changed="Rights bought at the first open after they trade, a share sold short for each, and "
    "both closed the day before the last.",
    remains="It has traded a gap and has not used a right. And the prices are pence.",
)
def test_1_a_right_and_a_share_short() -> Results:
    run = play(book_of(SEEN), partial(BuysTheRight, SEEN))
    (_, units, right, _), (_, back, right_out, _) = bought(run, RIGHT)
    (_, _, sold, _), (_, _, bought_back, _) = bought(run, SHARE)
    assert back == -units
    # A penny is a hundredth of what the account is in.
    gain = units * ((right_out - right) + (sold - bought_back)) / 100
    assert cash(run, "GBP") == POUNDS + gain
    return {
        "right bought at, pence": right,
        "worth then, pence": sold - PRICE,
        "earned a right, pence": gain * 100 / units,
        "earned, pounds": gain,
    }


class Trend(KeepsState):
    """Holds the share while it is above its mean of eight days, read as ``adjusted`` or raw."""

    KEEPS = ("closes",)

    def __init__(self, seen: Issue, *, adjusted: bool) -> None:
        self.ex, self.adjusted = seen.ex, adjusted
        self.closes: list[Decimal] = []

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != SHARE.asset_id:
            return ()
        now, close = event.bar.timestamp, event.bar.close
        first = now > self.ex and now - self.ex < 86_400
        if first and self.adjusted:
            # What a share was worth with its right, as the same thing without it.
            before = self.closes[-1]
            factor = (HELD * before + NEW * PRICE) / (HELD + NEW) / before
            self.closes = [each * factor for each in self.closes]
        self.closes = [*self.closes, close][-8:]
        units = context.holdings.quantity(SHARE.asset_id)
        above = close > sum(self.closes, D(0)) / len(self.closes) * D("0.97")
        if len(self.closes) < 8 or above == (units > 0):
            return ()
        return (ask(SHARE, 100_000 if above else -units, now),)


def entitled(seen: Issue) -> ScheduledExchange:
    """Each share keeps itself and brings two fifths of a right, at the open of the ex-day.

    What a holding cost is shared between the two by what each was worth that morning.
    """

    opened = next(
        b.open for b in seen.bars if b.timestamp > seen.ex and b.asset_id == SHARE.asset_id
    )
    right = opened - PRICE
    part = RATIO * right / (opened + RATIO * right)
    leg = ExchangeLeg(RIGHT.asset_id, RATIO, part, in_lieu_price=right)
    return ScheduledExchange(
        HoldingExchange(
            SHARE.asset_id, legs=(leg,), retained_basis_share=1 - part, reference="rights"
        ),
        seen.ex,
    )


@E.iteration(
    why="On the day the right leaves it the share falls by a ninth, and nobody has lost anything. "
    "Whatever reads the price as it was printed says sell.",
    changed="A holder of the share, who keeps it and is given two rights for five; a trend read "
    "from raw closes beside one read from closes adjusted on the day, by what was known then.",
    remains="Taking up the rights.",
)
def test_2_the_fall_that_is_no_loss() -> Results:
    calm = issue(607, vol=0.004)
    book = book_of(calm, schedule=RunSchedule.of(exchanges=[entitled(calm)]))
    raw, adjusted = (
        play(book, partial(Trend, calm, adjusted=each), "bars") for each in (False, True)
    )
    stamps = [stamp for stamp, quantity, _, _ in bought(raw, SHARE) if quantity < 0]
    assert XLON.local_datetime(stamps[0]).date() == calm.days[FIRST + 1]
    assert not [1 for _, quantity, _, _ in bought(adjusted, SHARE) if quantity < 0]
    # Both were given the same rights that morning: two for five of a hundred thousand.
    assert held(raw, RIGHT) == held(adjusted, RIGHT) == 40_000
    units = bought(adjusted, SHARE)[0][1]
    before = next(
        b.close
        for b in reversed(calm.bars)
        if b.timestamp < calm.ex and b.asset_id == SHARE.asset_id
    )
    opened = next(
        b.open for b in calm.bars if b.timestamp > calm.ex and b.asset_id == SHARE.asset_id
    )
    with_right = units * before
    without = units * opened + units * RATIO * (opened - PRICE)
    assert abs(with_right - without) / 100 < 200
    return {
        "fall on the ex-day": float(opened / before) - 1,
        "worth the evening before, pounds": with_right / 100,
        "worth the morning after, share and rights, pounds": (without / 100).quantize(D("0.01")),
        "sales by the raw trend": len(stamps),
        "sales by the adjusted trend": 0,
    }


@E.iteration(
    why="A right is worth more used than sold: on its last day it is 120 pence and a share. The "
    "shares it becomes are what the short owes.",
    changed="The rights are taken up on the last day, each paid for, and the new shares cover the "
    "short. Nothing is traded at the end.",
    remains="A tax on what is bought, and a lender of the shares sold.",
    found=("V45-F55",),
)
def test_3_taken_up_and_delivered() -> Results:
    taken = play(book_of(SEEN), partial(BuysTheRight, SEEN, takes_up=True))
    sold = play(book_of(SEEN), partial(BuysTheRight, SEEN))
    ((_, units, right, _),) = bought(taken, RIGHT)
    ((_, short, price, _),) = bought(taken, SHARE)
    assert short == -units and held(taken, SHARE) == held(taken, RIGHT) == 0
    # Whatever the share has done since: what was sold, less the right and the price of using it.
    gain = units * (price - right - PRICE) / 100
    assert cash(taken, "GBP") == POUNDS + gain
    record = taken.pipeline.trade_records[-1]
    assert record.asset_id == SHARE.asset_id and record.realized_pnl == gain
    return {
        "earned a right taken up, pence": gain * 100 / units,
        "earned taken up, pounds": gain,
        "earned sold at the market, pounds": cash(sold, "GBP") - POUNDS,
    }


#: Half a percent of what is bought, to the nearest penny, a half up; and a broker both ways.
DUTY = ChargeSchedule(
    (
        Charge(
            "stamp duty reserve tax", ChargeBasis.VALUE, (ChargeRate(D("0.005")),),
            frozenset({Side.BUY}), role=ChargeRole.TAX,
            rounding=ChargeRounding(D("0.01"), RoundingDirection.NEAREST, Ties.UP),
        ),
        Charge("commission", ChargeBasis.VALUE, (ChargeRate(D("0.0003")),), BOTH_SIDES),
    )
).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip


@E.iteration(
    why="Rights are bought with half a percent of tax on them, and shares are sold only as far as "
    "someone lends them. And the last day is the last: a right not used by eleven is gone.",
    changed="The tax and a commission; forty thousand shares to be borrowed and no more; and a "
    "right that is taken up too late.",
    remains="One issue, one gap.",
)
def test_4_what_is_lent_and_a_right_too_late() -> Results:
    lent = BorrowTerms((BorrowAvailability(1.0, D(40_000), D("0.05")),), DayCount.ACT_365_FIXED)
    book = book_of(SEEN, share_of(borrow=lent), rights(SEEN.last), costs=DUTY)

    class Follows(BuysTheRight):
        """Asks for as many rights as the shares it has been lent."""

        def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
            day = XLON.local_datetime(event.timestamp).date()
            if day == self.days[FIRST]:
                free, _ = context.universe.borrow(SHARE.asset_id)
                self.units = min(self.units, int(free))
            return super().on_slice(context, event)

    run = play(book, partial(Follows, SEEN, takes_up=True))
    ((_, units, right, right_fee),) = bought(run, RIGHT)
    ((_, short, price, share_fee),) = bought(run, SHARE)
    assert units == -short == 40_000
    value = units * right / 100
    tax = (value * D("0.005")).quantize(D("0.01"))
    assert abs(right_fee - tax - value * D("0.0003")) < D("0.01")
    gain = units * (price - right - PRICE) / 100 - right_fee - share_fee
    assert cash(run, "GBP") == POUNDS + gain

    class Late(BuysTheRight):
        """Remembers on the afternoon of the last day."""

        def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
            day = XLON.local_datetime(event.timestamp).date()
            if day == self.days[LAST - 1]:
                return ()
            units = context.holdings.quantity(RIGHT.asset_id)
            if day == self.days[LAST] and units:
                return (takes_up(units, event.timestamp),)
            return super().on_slice(context, event)

    # A right not used is worth nothing the day after, and leaves the list for nothing.
    late = play_everywhere(
        book_of(SEEN, SHARE, rights(SEEN.last), universes=[listed(SEEN)]),
        partial(Late, SEEN, units=40_000, takes_up=True),
    )
    assert held(late, RIGHT) == 0 and held(late, SHARE) == -40_000
    ((_, _, sold, _),) = bought(late, SHARE)
    assert cash(late, "GBP") == POUNDS + 40_000 * (sold - right) / 100
    return {
        "rights bought": units,
        "tax and commissions, pounds": right_fee + share_fee,
        "earned, pounds": gain,
        "lost with the rights not used, pounds": units * right / 100,
    }


@E.iteration(
    why="The gap was a tenth because the simulation said so. How small may it be before the tax "
    "takes it, and does a run saved while the rights are held go on?",
    changed="The gap is swept over issues not seen before, set against the gap that pays the tax "
    "and nothing else, and the run goes through every driver.",
    remains="What rights really trade at below their worth is in the tape of each issue.",
)
def test_5_how_small_the_gap_may_be() -> Results:
    def earned(below: float) -> float:
        total = D(0)
        for seed in range(611, 623):
            seen = issue(seed, below=below)
            run = play(book_of(seen, costs=DUTY), partial(BuysTheRight, seen, takes_up=True))
            total += cash(run, "GBP") - POUNDS
        return float(total / 12)

    swept = {below: earned(below) for below in (0.0, 0.02, 0.12)}
    (low, a), (_, _), (high, b) = swept.items()
    even = low + (high - low) * -a / (b - a)
    # A right worth 57 and bought for that less the gap pays 0.53% of itself, and the share of 177
    # sold beside it 0.03%; on the second day it trades nine tenths of the gap is there.
    worth = 200 * 5 / 7 + 240 / 7 - 120
    fair = (worth * 0.0053 + (worth + 120) * 0.0003) / worth / 0.9
    assert abs(even - fair) < 0.002, (even, fair)
    play_everywhere(book_of(SEEN, costs=DUTY), partial(BuysTheRight, SEEN, takes_up=True))
    return {
        "earned by how far below their worth they trade, pounds": {
            str(key): value for key, value in swept.items()
        },
        "gap at which nothing is earned": even,
        "the same by hand": fair,
    }
