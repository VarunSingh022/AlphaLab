"""S45-04: buy what is being bought, and choose what to be paid in."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any

from alphalab.backtesting import (
    DailyAccrual,
    DailyBorrowFee,
    ElectiveExchange,
    RunSchedule,
    ScheduledBorrowFee,
    ScheduledExchange,
)
from alphalab.conventions.daycount import DayCount
from alphalab.core.enums import Side
from alphalab.execution.charges import BOTH_SIDES, Charge, ChargeBasis, ChargeRate, ChargeSchedule
from alphalab.execution.costs import NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    Book,
    D,
    Draw,
    at,
    backtest,
    bar,
    bought,
    cash,
    every_driver,
    held,
    hours,
    known,
    order,
    sessions,
    share,
    to_grid,
)

E = Experiment(
    4,
    "Buy what is being bought, and choose what to be paid in",
    hypothesis="A company under offer trades below what is offered, by more than the deals that "
    "fail cost. Where the holder may choose cash or shares, the choice is worth something the "
    "price does not show.",
    rationale="Holders who will not wait for a regulator sell to whoever will. The offer's two "
    "forms are fixed on one day and chosen between on a later one.",
    markets=("United States", "United Kingdom"),
    instruments="Shares of companies under offer, and of the company that offers its own.",
    data="Simulated: thirty offers over a year, one in six of which fails; then one offer of cash "
    "or shares, the shares limited to three fifths of what is asked for.",
    conventions=("M13",),
    construction="The same sum in every offer. Against shares to come, a short of the bidder's.",
    execution="Next opens after each announcement; an election before the deadline.",
    risk_and_accounting="A failed offer loses in a day what twenty others earned in months. A "
    "short is borrowed for a fee until the shares arrive that it is of.",
    limitations="How often offers fail, and how far the price falls, are the simulation's; the "
    "strategy says what they would have to be.",
)

SID = "MERGERS"
XNYS = hours("XNYS", "America/New_York", ("09:30", "16:00"))
MONEY = D(1_000_000)
STAKE = D(20_000)
MARKET = share("MARKET")


@dataclass(frozen=True)
class Offer:
    """One offer of 50 in cash for a company at 40: when it was made, and how it ended."""

    record: InstrumentRecord
    announced: date
    ends: date
    completes: bool


@dataclass(frozen=True)
class Year:
    offers: tuple[Offer, ...]
    bars: tuple[Any, ...]


def year(seed: int, count: int = 30, *, fails: float = 1 / 6) -> Year:
    """Offers through a year. Each target trades at what the offer is worth less its chance to fail.

    The price jumps on the announcement and creeps up to 50 as the day nears. One that fails falls
    to 41 on the day it does.
    """

    draw, days = Draw(seed), sessions(XNYS, "2025-01-06", 250)
    offers, bars = [], []
    for n in range(count):
        record = share(f"T{n:02d}")
        first = 10 + int(draw.unit() * 150)
        length = 40 + int(draw.unit() * 40)
        completes = not draw.chance(fails)
        offers.append(Offer(record, days[first], days[first + length], completes))
        for k, day in enumerate(days[first - 5 : first + length + 3]):
            since = k - 5
            if since < 0:
                price = 40.0
            elif since < length:
                price = 50.0 - (2.4 - 1.6 * since / length) + draw.normal(0.15)
            elif completes:
                break
            else:
                price = 41.0 + draw.normal(0.3)
            stamp = at("America/New_York", day, "16:00")
            bars.append(bar(record, stamp, to_grid(price), opens=to_grid(price)))
    # The market goes on after the last offer has ended.
    bars += [bar(MARKET, at("America/New_York", day, "16:00"), D(100)) for day in days]
    return Year(tuple(offers), tuple(bars))


SEEN = year(404)


def told(seen: Year) -> tuple[Any, ...]:
    """Each offer after the close of the day before it, and each end on the morning it came."""

    rows = []
    for offer in seen.offers:
        one = offer.record.asset_id
        eve = at("America/New_York", offer.announced, "07:00")
        rows.append((one, "offer", 50, eve, eve))
        if not offer.completes:
            end = at("America/New_York", offer.ends, "07:00")
            rows.append((one, "failed", 1, end, end))
    return known("offers", rows)


def completions(seen: Year) -> list[ScheduledExchange]:
    return [
        ScheduledExchange(
            HoldingExchange(
                offer.record.asset_id, cash_per_unit=D(50), cash_currency="USD",
                reference=offer.record.symbol,
            ),
            at("America/New_York", offer.ends, "08:00"),
        )
        for offer in seen.offers
        if offer.completes
    ]  # fmt: skip


class BuysTheOffer(KeepsState):
    """Buys the same sum of each target it hears of, and sells one whose offer fails.

    ``only`` is the list a study made of completed mergers would hand it.
    """

    KEEPS = ("wanted",)

    def __init__(self, records: Sequence[InstrumentRecord], only: frozenset[str] | None = None):
        self.records = {record.asset_id: record for record in records}
        self.only = only
        self.wanted: dict[str, bool] = {}

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        one = event.record.subject
        if self.only is None or one in self.only:
            self.wanted[one] = event.record.metric == "offer"
        return ()

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.bar.asset_id, event.bar.timestamp
        wanted = self.wanted.pop(one, None)
        if wanted is None:
            return ()
        units = (
            (STAKE / event.bar.close).quantize(D(1)) if wanted else -context.holdings.quantity(one)
        )
        return (order(SID, self.records[one], units, now),) if units else ()


TOPICS = ("bars", "observations")


def book_of(seen: Year, **more: Any) -> Book:
    return Book(
        [MARKET, *(offer.record for offer in seen.offers)], seen.bars, cash=MONEY,
        timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(observations=told(seen), exchanges=completions(seen)), **more,
    )  # fmt: skip


def deals(run: RunState, seen: Year) -> dict[str, Decimal]:
    """What each offer earned, worked out from its fills and how it ended."""

    earned = {}
    for offer in seen.offers:
        fills = bought(run, offer.record)
        if fills:
            spent = sum((q * p + fee for _, q, p, fee in fills), D(0))
            paid = sum((q for _, q, _, _ in fills), D(0)) * 50 if offer.completes else D(0)
            earned[offer.record.symbol] = paid - spent
    return earned


@E.iteration(
    why="Every study of mergers starts from a list of mergers. To see what one says of buying "
    "whatever is under offer.",
    changed="The same sum of each target whose offer went through, from the day after it was "
    "announced until the cash arrived.",
    remains="Nobody has that list on the day an offer is made: the ones that failed are missing.",
)
def test_1_a_list_of_mergers_that_happened() -> Results:
    done = frozenset(offer.record.asset_id for offer in SEEN.offers if offer.completes)
    records = [offer.record for offer in SEEN.offers]
    run = backtest(book_of(SEEN).inputs(lambda: {SID: BuysTheOffer(records, done)}, topics=TOPICS))
    earned = deals(run, SEEN)
    assert cash(run) == MONEY + sum(earned.values()) and len(earned) == len(done)
    return {
        "offers": len(earned),
        "that earned": sum(each > 0 for each in earned.values()),
        "earned, dollars": sum(earned.values()),
        "earned an offer, basis points": float(sum(earned.values(), D(0)) / len(earned) / STAKE)
        * 1e4,
    }


@E.iteration(
    why="An offer is bought before anyone knows whether it will go through. Iteration 1 bought "
    "only the ones that did.",
    changed="Every offer is bought as it is announced, and sold when it fails.",
    remains="All of them are for cash. The interesting ones give a choice.",
)
def test_2_the_offers_that_failed() -> Results:
    records = [offer.record for offer in SEEN.offers]
    run = backtest(book_of(SEEN).inputs(lambda: {SID: BuysTheOffer(records)}, topics=TOPICS))
    earned = deals(run, SEEN)
    assert cash(run) == MONEY + sum(earned.values()) and len(earned) == len(SEEN.offers)
    assert all(held(run, record) == 0 for record in records)
    failed = [offer.record.symbol for offer in SEEN.offers if not offer.completes]
    good = [value for name, value in earned.items() if name not in failed]
    bad = [earned[name] for name in failed]
    gain, loss = sum(good, D(0)) / len(good), -sum(bad, D(0)) / len(bad)
    return {
        "offers": len(earned),
        "that failed": len(failed),
        "earned, dollars": sum(earned.values()),
        "earned by one that goes through, dollars": gain.quantize(D("0.01")),
        "lost by one that fails, dollars": loss.quantize(D("0.01")),
        "that may fail before nothing is earned": float(gain / (gain + loss)),
    }


# -- one offer of cash or shares ----------------------------------------------

BIDDER = share("BIDDER", borrow=BorrowTerms(
    (BorrowAvailability(1.0, None, D("0.02")),), DayCount.ACT_360
))  # fmt: skip
TARGET = share("TARGET")
ANNOUNCED, DEADLINE, EFFECTIVE = date(2026, 2, 2), date(2026, 4, 24), date(2026, 5, 1)
RATIO, ACCEPTED = D("0.625"), D("0.6")
NAMED = "offer for TARGET"


def choice(bid: Sequence[float]) -> tuple[list[Any], ElectiveExchange]:
    """The bidder's price through the offer, the target's beside it, and the offer itself.

    A target's holder has 50 in cash or five eighths of a share, and of those who ask for shares
    three fifths of what they ask for is given; the rest is cash. The target trades two percent
    below the better of the two.
    """

    days = sessions(XNYS, "2026-01-26", len(bid))
    bars = []
    for day, price in zip(days, bid, strict=True):
        stamp = at("America/New_York", day, "16:00")
        close = to_grid(price)
        bars.append(bar(BIDDER, stamp, close, opens=close))
        if day <= EFFECTIVE:
            worth = max(50.0, float(RATIO) * price) * 0.98 if day >= ANNOUNCED else 40.0
            bars.append(bar(TARGET, stamp, to_grid(worth), opens=to_grid(worth)))
    one = TARGET.asset_id
    offer = ElectiveExchange(
        (
            HoldingExchange(one, cash_per_unit=D(50), cash_currency="USD", reference=NAMED),
            HoldingExchange(
                one, legs=(ExchangeLeg(BIDDER.asset_id, RATIO, D(1), in_lieu_price=D(80)),),
                reference=NAMED,
            ),
        ),
        default=0, announced_at=at("America/New_York", ANNOUNCED, "07:00"),
        deadline=at("America/New_York", DEADLINE, "17:00"),
        at=at("America/New_York", EFFECTIVE, "18:00"), reference=NAMED, proration=((1, ACCEPTED),),
    )  # fmt: skip
    return bars, offer


def path(seed: int, end: float, days: int = 78) -> list[float]:
    """The bidder's share from 80 to about ``end``."""

    draw, price, seen = Draw(seed), 80.0, []
    drift = (end / 80.0) ** (1 / days) - 1
    for _ in range(days):
        price *= 1 + drift + draw.normal(0.008)
        seen.append(price)
    return seen


class Chooses(KeepsState):
    """Buys the target, and on the last day asks for whichever is worth more.

    While shares are the better it is short of the bidder's, by as many as it expects to be given;
    what the count comes to it learns from what arrives. ``never`` takes the cash whatever it is.
    """

    KEEPS = ("asked",)

    def __init__(self, *, units: int = 2000, never: bool = False, hedged: bool = True) -> None:
        self.units, self.never, self.hedged = units, never, hedged
        self.asked = False

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        day = XNYS.local_datetime(now).date()
        units = context.holdings.quantity(TARGET.asset_id)
        if day == ANNOUNCED:
            return (order(SID, TARGET, self.units, now),)
        price = context.market.price(BIDDER.asset_id)
        better = not self.never and RATIO * price > 50
        asked = []
        if units > 0 and self.hedged:
            due = -(units * RATIO * ACCEPTED).quantize(D(1)) if better else D(0)
            short = context.holdings.quantity(BIDDER.asset_id)
            if not self.asked and due != short:
                asked.append(order(SID, BIDDER, due - short, now))
        if day == DEADLINE and units > 0:
            self.asked = better
            asked.append(
                Intent(SID, TARGET.asset_id, D(int(better)), timestamp=now, kind=IntentKind.ELECT,
                       metadata={"action": NAMED})
            )  # fmt: skip
        left = context.holdings.quantity(BIDDER.asset_id)
        if day > EFFECTIVE and left:
            asked.append(order(SID, BIDDER, -left, now))
        return asked


def one_offer(bid: Sequence[float], **more: Any) -> Book:
    bars, offer = choice(bid)
    extra = more.pop("schedule", {})
    return Book(
        (TARGET, BIDDER), bars, cash=MONEY, timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(exchanges=[offer], **extra), **more,
    )  # fmt: skip


UP, DOWN = path(41, 96.0), path(42, 74.0)


@E.iteration(
    why="An offer that lets its holder choose is worth the better of two things on the last day. "
    "Shares are asked for by everyone when they are the better, and rationed.",
    changed="One offer of cash or five eighths of a share, three fifths of what is asked for "
    "given; a short of the bidder's shares, as many as should arrive.",
    remains="The short is free, and so is everything else.",
    found=("V45-F52",),
)
def test_3_the_better_of_two_and_a_ration_of_it() -> Results:
    found = {}
    for name, bid in (("bidder's share up", UP), ("bidder's share down", DOWN)):
        chooses, takes = (
            backtest(one_offer(bid).inputs(lambda n=never: {SID: Chooses(never=n)}))  # type: ignore[misc]
            for never in (False, True)
        )
        fills = {record.symbol: bought(chooses, record) for record in (TARGET, BIDDER)}
        units = fills["TARGET"][0][1]
        better = RATIO * to_grid(bid[sessions(XNYS, "2026-01-26", 78).index(DEADLINE)]) > 50
        # Three fifths of two thousand become shares, and the rest cash.
        given = units * ACCEPTED if better else D(0)
        got = given * RATIO
        spent = sum((q * p for each in fills.values() for _, q, p, _ in each), D(0))
        assert cash(chooses) == MONEY - spent + (units - given) * 50
        assert sum(q for _, q, _, _ in fills["BIDDER"]) == -got and held(chooses, BIDDER) == 0
        found[name] = {
            "shares arrived": got,
            "earned by choosing, dollars": cash(chooses) - MONEY,
            "earned by taking the cash, dollars": cash(takes) - MONEY,
        }
    return found


BROKER = ChargeSchedule(
    (
        Charge("commission", ChargeBasis.UNIT, (ChargeRate(D("0.005")),), BOTH_SIDES,
               minimum=D(1)),
        Charge("sales fee", ChargeBasis.VALUE, (ChargeRate(D("0.0000278")),),
               frozenset({Side.SELL})),
    )
).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip


def fees(first: date, last: date) -> DailyBorrowFee:
    """The lender's fee, worked out at half past six each evening and taken at the end."""

    return DailyBorrowFee(
        ScheduledBorrowFee(first, last, at("America/New_York", last, "18:30"), "borrow"),
        DailyAccrual("America/New_York", time(18, 30)),
    )


@E.iteration(
    why="The short is held for months, and the bidder's shares are lent by someone. And what if "
    "the offer that looked certain is withdrawn the week before?",
    changed="A lender's fee of two percent a year for each day, commissions, and the same offer "
    "withdrawn.",
    remains="One path of one offer.",
)
def test_4_what_the_short_costs_and_an_offer_withdrawn() -> Results:
    first, last = date(2026, 2, 3), date(2026, 5, 8)
    book = one_offer(
        UP, costs=BROKER, schedule={"borrow_fees": [fees(first, last)]},
        calendars=VenueCalendars({"XNYS": XNYS}),
    )  # fmt: skip
    run = backtest(book.inputs(lambda: {SID: Chooses()}))
    # The fee by hand: each night's short at the last close, for as many days as the night is long.
    closes = {b.timestamp: b.close for b in book.data if b.asset_id == BIDDER.asset_id}
    trail, owed = bought(run, BIDDER), D(0)
    arrived = at("America/New_York", EFFECTIVE, "18:00")
    given = bought(run, TARGET)[0][1] * ACCEPTED * RATIO
    for n in range((last - first).days):
        night = at("America/New_York", first + timedelta(days=n), "18:30")
        short = -sum((q for t, q, _, _ in trail if t <= night), D(0))
        short -= given if night >= arrived else 0
        price = [close for stamp, close in closes.items() if stamp <= night][-1]
        owed += max(short, D(0)) * price * D("0.02") / 360
    spent = sum((q * p + fee for r in (TARGET, BIDDER) for _, q, p, fee in bought(run, r)), D(0))
    kept = MONEY - spent + bought(run, TARGET)[0][1] * (1 - ACCEPTED) * 50
    charged = kept - cash(run)
    assert abs(charged - owed) < D("0.30"), (charged, owed)

    # Withdrawn on 20 April: the target falls to 41, and the short of the bidder's is bought back.
    gone = at("America/New_York", "2026-04-20", "00:00")
    data = [
        bar(TARGET, b.timestamp, D(41))
        if b.asset_id == TARGET.asset_id and b.timestamp > gone
        else b
        for b in book.data
    ]
    broken = backtest(
        Book((TARGET, BIDDER), data, cash=MONEY, timing=FillTiming.NEXT_OPEN, costs=BROKER).inputs(
            lambda: {SID: Chooses()}
        )
    )
    left = held(broken, TARGET) * 41 + held(broken, BIDDER) * closes[max(closes)]
    return {
        "lender's fee, dollars": charged,
        "commissions, dollars": sum(
            (fee for r in (TARGET, BIDDER) for *_, fee in bought(run, r)), D(0)
        ),
        "earned, dollars": cash(run) - MONEY,
        "earned where the offer is withdrawn, dollars": cash(broken) + left - MONEY,
    }


@E.iteration(
    why="Thirty offers one of which failed too many is not a finding. How many may fail, and does "
    "a run stopped between the choice and the day it takes effect go on as it would have?",
    changed="The chance of failure is swept over offers not seen before, and set against the one "
    "that iteration 2's arithmetic says earns nothing; and both runs go through every driver.",
    remains="How often offers fail in a market is a number to be counted there.",
)
def test_5_how_many_may_fail() -> Results:
    def earned(fails: float) -> float:
        total, count = D(0), 0
        for seed in (411, 412, 413):
            seen = year(seed, 60, fails=fails)
            records = [offer.record for offer in seen.offers]
            run = backtest(book_of(seen).inputs(
                lambda r=records: {SID: BuysTheOffer(r)}, topics=TOPICS))  # type: ignore[misc]  # fmt: skip
            total, count = total + cash(run) - MONEY, count + len(records)
        return float(total / count / STAKE) * 1e4

    swept = {fails: earned(fails) for fails in (0.0, 0.1, 0.3)}
    slope = (swept[0.3] - swept[0.0]) / 0.3
    even = -swept[0.0] / slope
    # Bought at the open after an announcement, near 47.6: 50 if it goes through and 41 if not.
    fair = (50 - 47.6) / (50 - 41)
    assert abs(even - fair) < 0.05, (even, fair)
    records = [offer.record for offer in SEEN.offers]
    every_driver(book_of(SEEN).inputs(lambda: {SID: BuysTheOffer(records)}, topics=TOPICS))
    every_driver(one_offer(UP).inputs(lambda: {SID: Chooses()}))
    return {
        "earned an offer by the share that fails, basis points": {
            str(key): value for key, value in swept.items()
        },
        "that may fail before nothing is earned": even,
        "the same by hand": fair,
    }
