"""S45-02: buy what is about to lock at its limit in Shanghai, and sell it tomorrow."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledSplit
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import Side
from alphalab.execution.charges import BOTH_SIDES, Charge, ChargeBasis, ChargeRate, ChargeSchedule
from alphalab.execution.costs import NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming, RestRemainder, SharedLiquidityCap
from alphalab.instrument.controls import BandAction, PriceBand, TradingControls
from alphalab.market.bar import TimeFrame
from alphalab.portfolio.corporate_actions import Split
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
    instance,
    order,
    sessions,
    share,
    to_grid,
)

E = Experiment(
    2,
    "Buy what is about to lock at its limit in Shanghai, and sell it tomorrow",
    hypothesis="A share that locks at its upper limit leaves buyers who could not buy. They come "
    "back the next morning, so whoever got in before the lock sells to them.",
    rationale="A limit stops the price and not the demand. The rule that shares bought today are "
    "sold from tomorrow at the earliest keeps out whoever would sell into it the same day.",
    markets=("Mainland China",),
    instruments="Six shares in yuan, in lots of a hundred, with a limit of a tenth either side of "
    "the last close.",
    data="Simulated in half hours: one day in eight a share runs up. Six times in ten it locks and "
    "opens three percent higher the next day; otherwise it falls back.",
    conventions=("M01", "M02", "M03", "M05", "M37"),
    construction="A sixth of the account in each share that runs.",
    execution="Bought as it passes eight percent, sold at the next open.",
    risk_and_accounting="What is bought cannot be sold the same day, so a run that fails is held "
    "overnight. A bonus issue leaves fewer shares than a lot.",
    limitations="Whether locked shares do open higher, and how often a run fails, is the "
    "simulation's own statement; the engine shows only what such a market would pay.",
)

SID = "SHANGHAI"
XSHG = hours("XSHG", "Asia/Shanghai", ("09:30", "11:30"), ("13:00", "15:00"))
#: The end of each half hour that trades.
CLOCKS = ("10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00")
NAMES = ("BAO", "CHENG", "DA", "FENG", "GUO", "HUA")
PLAIN = tuple(share(name, "XSHG", "CNY") for name in NAMES)
RULED = tuple(
    replace(
        each,
        economics=InstrumentEconomics(
            D(1), SettlementModel.CASH_EQUITY,
            lot=LotSpecification(D(100), D(100), closes_remainder=True),
        ),
        resale=SettlementRule(SettlementBasis.TRADING_DAYS, 1),
    )
    for each in PLAIN
)  # fmt: skip
IDS = tuple(each.asset_id for each in PLAIN)
YUAN = D(1_000_000)
HALF_HOUR = TimeFrame.parse("30m")


@dataclass(frozen=True)
class Tape:
    """Half hours of each share, its limits each day, and the days it ran."""

    bars: tuple[Any, ...]
    bands: tuple[PriceBand, ...]
    #: Each (share, day) that ran, and whether it locked.
    ran: Mapping[tuple[str, date], bool]
    days: tuple[date, ...]


def tape(seed: int, days: int, *, locks_: float = 0.6, after: float = 0.03) -> Tape:
    draw = Draw(seed)
    dates = sessions(XSHG, "2026-03-02", days)
    price = {one: 10.0 + 4.0 * n for n, one in enumerate(IDS)}
    ran: dict[tuple[str, date], bool] = {}
    gap = dict.fromkeys(IDS, 0.0)
    bars, bands = [], []
    for day in dates:
        midnight = at("Asia/Shanghai", day, "00:00")
        for one in IDS:
            last = to_grid(price[one])
            top, floor = to_grid(last * D("1.1")), to_grid(last * D("0.9"))
            bands.append(
                PriceBand(one, midnight, midnight + 86_400.0, floor, top, BandAction.REFUSE,
                          locks=True)
            )  # fmt: skip
            first = float(last) * (1 + gap[one] + draw.normal(0.002))
            runs = draw.chance(1 / 8) and gap[one] == 0.0
            stays = runs and draw.chance(locks_)
            gap[one] = after if stays else -0.01 if runs else 0.0
            if runs:
                ran[one, day] = stays
            now, opened = first, to_grid(min(max(first, float(floor)), float(top)))
            path = _run(float(last), stays) if runs else None
            for n, clock in enumerate(CLOCKS):
                now = path[n] if path else now * (1 + draw.normal(0.002))
                close = to_grid(min(max(now, float(floor)), float(top)))
                bars.append(
                    bar(one, at("Asia/Shanghai", day, clock), close, opens=opened, volume=300_000,
                        timeframe=HALF_HOUR)
                )  # fmt: skip
                opened = close
            price[one] = float(opened)
    return Tape(tuple(bars), tuple(bands), ran, tuple(dates))


def _run(last: float, stays: bool) -> list[float]:
    """A day that runs: past eight percent by mid-morning, then the limit, or back to four."""

    up = [1.02, 1.055, 1.085]
    then = [1.12] * 5 if stays else [1.095, 1.08, 1.06, 1.05, 1.04]
    return [last * each for each in (*up, *then)]


SEEN = tape(202, 60)


class BuysTheRun(KeepsState):
    """Buys a share as it runs, and sells it the next morning.

    What was bought today may not even be offered today, so it asks to be woken before the next
    morning's auction and places its sales then. ``at_the_close`` buys at the day's last price what
    closed at its limit: what a study of daily closes does without noticing. ``panics`` tries to
    sell the same day what falls back.
    """

    KEEPS = ("closes", "entered", "refused")

    def __init__(
        self,
        *,
        trigger: str = "1.08",
        at_the_close: bool = False,
        panics: bool = False,
        of: int = 1,
    ) -> None:
        self.trigger, self.at_the_close, self.panics = D(trigger), at_the_close, panics
        self.stake = YUAN * of / 6
        #: Each share's last close of an earlier day, and the day each was bought.
        self.closes: dict[str, Decimal] = {}
        self.entered: dict[str, str] = {}
        self.refused = 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        one, now = event.bar.asset_id, event.bar.timestamp
        clock = XSHG.local_datetime(now)
        today, last = clock.date(), clock.strftime("%H:%M") == CLOCKS[-1]
        record, price = PLAIN[IDS.index(one)], event.bar.close
        before = self.closes.get(one)
        if before is not None and one not in self.entered and self.wants(price / before, last):
            self.entered[one] = today.isoformat()
            yield order(SID, record, self.stake / price // 100 * 100, now)
        elif before is not None and self.panics and price < before * D("1.07"):
            units = context.holdings.quantity(one)
            if units > 0:
                yield order(SID, record, -units, now)
        if last:
            self.closes[one] = price
            if one == IDS[0]:
                yield Intent(SID, "auction", D(str(self.auction(today) - now)), timestamp=now,
                             kind=IntentKind.WAKE)  # fmt: skip

    def auction(self, today: date) -> float:
        """Twenty past nine on the next day that trades."""

        return at("Asia/Shanghai", sessions(XSHG, str(today + timedelta(days=1)), 1)[0], "09:20")

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        self.entered.clear()
        return [
            order(SID, record, -context.holdings.quantity(record.asset_id), event.timestamp)
            for record in PLAIN
            if context.holdings.quantity(record.asset_id) > 0
        ]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        self.refused += "bought too recently" in event.reason
        return ()

    def wants(self, rise: Decimal, last: bool) -> bool:
        if self.at_the_close:
            return last and rise >= D("1.0995")
        return self.trigger <= rise < D("1.0995") and not last


TOPICS = ("bars", "timers")
PLAIN_BOOK = Book(
    PLAIN, SEEN.bars, cash=YUAN, currency="CNY", shorts=False, timing=FillTiming.NEXT_OPEN,
    calendars=VenueCalendars({"XSHG": XSHG}),
)  # fmt: skip


def closing(seen: Tape) -> dict[str, Decimal]:
    return {each.asset_id: each.close for each in seen.bars}


def worth(run: RunState, seen: Tape = SEEN) -> Decimal:
    """The account at the last close: its cash, and what it still holds."""

    last = closing(seen)
    shares = sum((held(run, record) * last[record.asset_id] for record in PLAIN), D(0))
    spent = sum((q * p + fee for r in PLAIN for _, q, p, fee in bought(run, r)), D(0))
    start = run.pipeline.config.starting_cash
    assert cash(run, "CNY") == start - spent
    return start - spent + shares


def purchases(run: RunState) -> int:
    return sum(q > 0 for record in PLAIN for _, q, _, _ in bought(run, record))


def each_one(run: RunState, seen: Tape = SEEN) -> float:
    """What a purchase earned, in basis points of what it cost."""

    earned = worth(run, seen) - run.pipeline.config.starting_cash
    return float(earned / purchases(run) / (YUAN / 6)) * 1e4


@E.iteration(
    why="To see what a study of daily closes says: buy whatever closed at its limit, and sell it "
    "at the next open.",
    changed="The idea as a table of closes shows it.",
    remains="It buys at a price at which, by the idea itself, nobody would sell.",
)
def test_1_what_a_table_of_closes_says() -> Results:
    run = backtest(
        replace(PLAIN_BOOK, timing=FillTiming.SAME_EVENT).inputs(
            lambda: {SID: BuysTheRun(at_the_close=True)}, topics=TOPICS
        )
    )
    locked = [key for key, stays in SEEN.ran.items() if stays]
    return {
        "days that locked": len(locked),
        "purchases at the limit": purchases(run),
        "earned, yuan": worth(run) - YUAN,
        "earned a purchase, basis points": each_one(run),
    }


@E.iteration(
    why="A share locked at its limit has buyers and no sellers. Iteration 1 bought from nobody.",
    changed="The limits are declared, and lock: a purchase at the upper one waits until someone "
    "sells below it.",
    remains="Buying before the lock is the only way in, and nobody knows before it which run will "
    "fail.",
)
def test_2_nobody_sells_at_a_locked_limit() -> Results:
    book = replace(PLAIN_BOOK, controls=TradingControls(bands=SEEN.bands))
    naive = backtest(
        replace(book, timing=FillTiming.SAME_EVENT).inputs(
            lambda: {SID: BuysTheRun(at_the_close=True)}, topics=TOPICS
        )
    )
    limits = {(b.asset_id, b.start): b.upper for b in SEEN.bands}
    for record in PLAIN:
        for stamp, quantity, price, _ in bought(naive, record):
            midnight = at("Asia/Shanghai", XSHG.local_datetime(stamp).date(), "00:00")
            assert quantity < 0 or price < limits[record.asset_id, midnight]
    early = backtest(book.inputs(lambda: {SID: BuysTheRun()}, topics=TOPICS))
    failed = [key for key, stays in SEEN.ran.items() if not stays]
    return {
        "purchases asked for at a locked limit, and made": purchases(naive),
        "earned by them, basis points each": each_one(naive),
        "purchases before the lock": purchases(early),
        "of them runs that failed": sum(
            any(q > 0 and XSHG.local_datetime(t).date() == day for t, q, _, _ in bought(early, r))
            for r in PLAIN for one, day in failed if one == r.asset_id
        ),
        "earned, yuan": worth(early) - YUAN,
        "earned a purchase, basis points": each_one(early),
    }  # fmt: skip


#: Three new shares for ten, of a share that ran the day before and is held.
def bonus() -> tuple[ScheduledSplit, date]:
    one, day = next(key for key in SEEN.ran if key[1] > SEEN.days[5])
    after = SEEN.days[SEEN.days.index(day) + 1]
    return ScheduledSplit(Split(one, D("1.3")), at("Asia/Shanghai", after, "09:00")), after


@E.iteration(
    why="What is bought today is sold from tomorrow, so a run that fails is a night's loss and not "
    "a few minutes'. And a bonus issue leaves a holder with part of a lot.",
    changed="The ban on selling what was bought today, lots of a hundred, a remainder sold in one "
    "order, and a bonus of three shares for ten while one is held.",
    remains="Every order fills whole, and trading is free.",
)
def test_3_what_was_bought_today_stays_until_tomorrow() -> Results:
    split, day = bonus()
    index = SEEN.days.index(day)
    one = split.split.asset_id
    stamps = {at("Asia/Shanghai", d, c) for d in SEEN.days[index:] for c in CLOCKS}

    def cheaper(each: Any) -> Any:
        if each.asset_id != one or each.timestamp not in stamps:
            return each
        cut = [to_grid(p / D("1.3")) for p in (each.open, each.high, each.low, each.close)]
        return replace(each, open=cut[0], high=cut[1], low=cut[2], close=cut[3])

    after = replace(SEEN, bars=tuple(cheaper(each) for each in SEEN.bars))
    book = Book(
        RULED, after.bars, cash=YUAN, currency="CNY", shorts=False,
        timing=FillTiming.NEXT_OPEN, calendars=VenueCalendars({"XSHG": XSHG}),
        schedule=RunSchedule.of(splits=[split]),
    )  # fmt: skip
    patient = backtest(book.inputs(lambda: {SID: BuysTheRun()}, topics=TOPICS))
    anxious = backtest(
        book.inputs(lambda: {SID: BuysTheRun(panics=True)}, topics=(*TOPICS, "orders"))
    )
    for record in RULED:
        for run in (patient, anxious):
            for day_ in {XSHG.local_datetime(t).date() for t, *_ in bought(run, record)}:
                fills = [(XSHG.local_datetime(t).date(), q) for t, q, *_ in bought(run, record)]
                grown = D("1.3") if record.asset_id == one and day_ >= day else D(1)
                before = sum((q * (grown if d < day else 1) for d, q in fills if d < day_), D(0))
                sold = sum((-q for d, q in fills if d == day_ and q < 0), D(0))
                assert sold <= before, "sold what was bought the same day"
    odd = [q for r in RULED for _, q, _, _ in bought(patient, r) if q % 100]
    assert odd and all(q < 0 for q in odd)
    assert all(held(patient, record) % 100 == 0 for record in RULED)
    return {
        "earned, yuan": worth(patient, after) - YUAN,
        "orders refused to one who would sell what falls the same day": instance(
            anxious, SID
        ).refused,
        "earned by that one, yuan": worth(anxious, after) - YUAN,
        "sold in a remainder": [str(-q) for q in odd],
    }


BROKER = ChargeSchedule(
    (
        Charge("commission", ChargeBasis.VALUE, (ChargeRate(D("0.00025")),), BOTH_SIDES,
               minimum=D(5)),
        Charge("stamp duty", ChargeBasis.VALUE, (ChargeRate(D("0.0005")),), frozenset({Side.SELL})),
    )
).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip


@E.iteration(
    why="A run is when everyone wants the same share. One account is a small part of each half "
    "hour, and pays stamp duty when it sells.",
    changed="A twentieth of each half hour's volume, what is left waiting until the day ends, a "
    "commission of no less than five yuan an order and stamp duty on sales.",
    remains="One path of one market.",
    found=("V45-F51",),
)
def test_4_a_small_part_of_each_half_hour() -> Results:
    book = Book(
        RULED, SEEN.bars, cash=YUAN * 10, currency="CNY", shorts=False, costs=BROKER,
        timing=FillTiming.NEXT_OPEN,
        calendars=VenueCalendars({"XSHG": XSHG}), controls=TradingControls(bands=SEEN.bands),
        policy=SharedLiquidityCap(D("0.05"), sizes_required=False),
        remainder=RestRemainder(events=4),
    )  # fmt: skip

    run = backtest(book.inputs(lambda: {SID: BuysTheRun(of=10)}, topics=TOPICS))
    fills = [(record, *each) for record in RULED for each in bought(run, record)]
    assert all(abs(q) <= 15_000 for _, _, q, _, _ in fills)
    duty = sum((-q * p * D("0.0005") for _, _, q, p, _ in fills if q < 0), D(0))
    paid = sum((fee for *_, fee in fills), D(0))
    assert cash(run, "CNY") == YUAN * 10 - sum((q * p + f for _, _, q, p, f in fills), D(0))
    # What was bought of each run, against what was wanted: least of all where it was worth most.
    got: dict[tuple[str, date], Decimal] = {}
    for record, stamp, quantity, price, _ in fills:
        day = XSHG.local_datetime(stamp).date()
        if quantity > 0 and (record.asset_id, day) in SEEN.ran:
            got[record.asset_id, day] = got.get((record.asset_id, day), D(0)) + quantity * price
    wanted = YUAN * 10 / 6

    def filled(stays: bool) -> float:
        parts = [value / wanted for key, value in got.items() if SEEN.ran[key] is stays]
        return float(sum(parts) / len(parts))

    assert filled(True) < filled(False)
    return {
        "fills": len(fills),
        "bought of what was wanted, of runs that locked": filled(True),
        "bought of what was wanted, of runs that failed": filled(False),
        "charges, yuan": paid,
        "of them stamp duty, to the cent": duty.quantize(D("0.01")),
        "earned, yuan": worth(run) - YUAN * 10,
    }


@E.iteration(
    why="It earns what the simulation gives it when six runs in ten lock. What matters is how many "
    "must, and whether a saved run goes on over a night in which it cannot sell.",
    changed="The share of runs that lock is swept on markets not seen before, and compared with "
    "the share at which arithmetic says nothing is earned; and the run goes through every driver.",
    remains="How many runs lock in Shanghai, and what follows, needs the exchange's own tape.",
    found=("V45-F48",),
)
def test_5_how_many_runs_must_lock() -> Results:
    def each_purchase(locks_: float) -> float:
        total, count = D(0), 0
        for seed in (211, 212, 213):
            seen = tape(seed, 60, locks_=locks_)
            run = backtest(
                Book(RULED, seen.bars, cash=YUAN, currency="CNY", shorts=False,
                     timing=FillTiming.NEXT_OPEN,
                     calendars=VenueCalendars({"XSHG": XSHG}),
                     controls=TradingControls(bands=seen.bands)).inputs(
                    lambda: {SID: BuysTheRun()}, topics=TOPICS)
            )  # fmt: skip
            total, count = total + worth(run, seen) - YUAN, count + purchases(run)
        return float(total / count / (YUAN / 6)) * 1e4

    swept = {share_: each_purchase(share_) for share_ in (0.3, 0.6, 0.9)}
    # Bought at the open after 1.085, which is where the last half hour closed. A run that locks
    # is sold at 1.1 x 1.03, one that fails at 1.04 x 0.99.
    wins, loses = 1.1 * 1.03 / 1.085 - 1, 1.04 * 0.99 / 1.085 - 1
    even = -loses / (wins - loses)
    low, high = swept[0.3], swept[0.9]
    measured = 0.3 + 0.6 * -low / (high - low)
    assert abs(measured - even) < 0.1, (measured, even)
    book = Book(
        RULED, tape(202, 24).bars, cash=YUAN, currency="CNY", shorts=False,
        timing=FillTiming.NEXT_OPEN,
        calendars=VenueCalendars({"XSHG": XSHG}),
        controls=TradingControls(bands=tape(202, 24).bands),
    )  # fmt: skip
    every_driver(book.inputs(lambda: {SID: BuysTheRun()}, topics=TOPICS))
    return {
        "earned a purchase by the share that locks, basis points": {
            str(key): value for key, value in swept.items()
        },
        "share that must lock": measured,
        "share that must lock, by hand": even,
    }
