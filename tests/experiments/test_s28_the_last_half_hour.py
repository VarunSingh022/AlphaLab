"""S45-28: sell Tuesday's options on the afternoon they end."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule, ScheduledExpiry
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.rounding import Ties
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import AssetType, Side
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeRounding,
    ChargeSchedule,
)
from alphalab.execution.costs import FREE, NoImpact, NoSlippage, QuotedHalfSpread
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.options import ExerciseStyle, OptionType, SettlementStyle
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    instance,
    play,
    play_everywhere,
    quote,
    to_grid,
)

E = Experiment(
    28,
    "Sell Tuesday's options on the afternoon they end",
    hypothesis="On the afternoon India's weekly index options end, a call and a put each a little "
    "out of the money are bought by people who hope, for more than the index moves by the close. "
    "So sell both at one o'clock.",
    rationale="Two and a half hours of an option cost a few rupees, and a few rupees can become a "
    "hundred. Nothing else that is sold on an exchange looks so much like a lottery ticket.",
    markets=("India",),
    instruments="Weekly options on the Nifty 50, a call and a put four thousandths from the index "
    "at one o'clock on the day they end, settled in cash at the index's close.",
    data="Simulated: the index minute by minute on twenty-four Tuesdays, and options priced for a "
    "quarter more volatility than it has. Each contract's lot, the largest order, the tax and the "
    "margin on the day are the exchange's.",
    conventions=("M12", "M50", "M51"),
    construction="As many of the call as of the put, in whole lots, sold at one and held to the "
    "end.",
    execution="At the bid, in orders no larger than the exchange takes.",
    risk_and_accounting="What is sold is margined at a seventh of the index, two parts in a "
    "hundred of it because it is the last day. What it ends at is an average of half an hour.",
    limitations="The index has no news in an afternoon but what it is drawn with. A bid is there "
    "for every lot, and on a bad afternoon it is not.",
)

MUMBAI = functools.partial(at, "Asia/Kolkata")
MONEY = D(50_000_000)
NIFTY = InstrumentRecord("NIFTY", AssetType.INDEX, "XNSE", "INR")
#: The index moves by this much of itself in a minute, and its options are priced for this much
#: more. There are 375 minutes in the exchange's day.
MINUTE, ASKED = 0.008 / math.sqrt(375), 1.25
#: The largest order the exchange takes, in units of the index, and no fraction of a lot.
MOST = D(1_755)
#: One o'clock to half past three, and the last thirty of those minutes, by whose average it ends.
MINUTES, LAST = 150, 30


def lot_of(ends: date) -> int:
    """Seventy-five to the end of 2025, and sixty-five for what ends after."""

    return 75 if ends < date(2026, 1, 1) else 65


@dataclass(frozen=True, slots=True)
class Tuesday:
    """One afternoon: the index at each minute from one o'clock."""

    on: date
    index: tuple[float, ...]

    @property
    def close(self) -> Decimal:
        """The average of its last half hour, to the paisa."""

        return to_grid(sum(self.index[-LAST:]) / LAST)

    @property
    def last(self) -> Decimal:
        return to_grid(self.index[-1])

    def strikes(self) -> tuple[Decimal, Decimal]:
        """The call's and the put's, four thousandths away, to the nearest fifty."""

        return (to_grid(self.index[0] * 1.004, "50"), to_grid(self.index[0] * 0.996, "50"))


@functools.cache
def tuesdays(seed: int = 28, *, loud: float = 1.0) -> tuple[Tuesday, ...]:
    """Twelve to Christmas of 2025 and twelve after. One in twelve has a minute that moves it by
    half a day's worth."""

    draw, made = Draw(seed), []
    for first in (date(2025, 10, 7), date(2026, 1, 6)):
        for week in range(12):
            level = 25_000 * (1 + draw.normal(0.02))
            jump = int(draw.unit() * MINUTES) if draw.chance(1 / 12) else None
            path = [level]
            for minute in range(MINUTES):
                move = draw.normal(MINUTE * loud)
                if minute == jump:
                    move += 0.006 * (1 if draw.chance(0.5) else -1)
                path.append(path[-1] * (1 + move))
            made.append(Tuesday(first + timedelta(weeks=week), tuple(path)))
    return tuple(made)


def _normal(value: float) -> tuple[float, float]:
    return (0.5 * math.erfc(-value / math.sqrt(2)),
            math.exp(-0.5 * value * value) / math.sqrt(2 * math.pi))  # fmt: skip


def option_value(day: Tuesday, minute: int, strike: float, *, call: bool, averaged: bool) -> float:
    """What an option is worth at ``minute``, of an index that wanders by even steps.

    ``averaged`` is of one that ends at the average of its last thirty minutes, part of which may
    be in. Each minute to come moves that by as much of itself as there are minutes after it.
    """

    spot, left = day.index[minute], MINUTES - minute
    if averaged:
        known = day.index[max(MINUTES - LAST + 1, 0) : minute + 1]
        ahead = LAST - len(known)
        mean = (sum(known) + ahead * spot) / LAST
        spread = (left - ahead) + sum((n / LAST) ** 2 for n in range(1, ahead + 1))
    else:
        mean, spread = spot, float(left)
    deviation = spot * MINUTE * ASKED * math.sqrt(spread)
    gain = mean - strike if call else strike - mean
    if deviation <= 0:
        return max(gain, 0.0)
    below, height = _normal(gain / deviation)
    return gain * below + deviation * height


def records_of(
    day: Tuesday, *, lot: int | None = None
) -> tuple[InstrumentRecord, InstrumentRecord]:
    ends, size = MUMBAI(day.on, "15:30"), D(lot or lot_of(day.on))
    call, put = day.strikes()
    made = [
        InstrumentRecord(
            f"NIFTY{day.on:%y%m%d}{kind.name[0]}{strike}", AssetType.OPTION, "XNSE", "INR",
            economics=InstrumentEconomics(
                D(1), SettlementModel.OPTION_PREMIUM,
                lot=LotSpecification(size, size, maximum_quantity=MOST // size * size),
            ),
            margin=MarginTerms(MarginBasis.PER_CONTRACT, D(3_500), D(3_000), sale_on_margin=True),
            last_trade_at=ends,
            terms=OptionTerms(
                kind, strike, ExerciseStyle.EUROPEAN, SettlementStyle.CASH,
                Deliverable(NIFTY.asset_id, D(1)), ends, AutomaticExercise(D(0)),
            ),
        )
        for kind, strike in ((OptionType.CALL, call), (OptionType.PUT, put))
    ]  # fmt: skip
    return made[0], made[1]


def charges_of(day: Tuesday, calls: tuple[InstrumentRecord, InstrumentRecord]) -> ChargeSchedule:
    """A broker's twenty rupees an order with the tax on it, and the state's tax on what is sold."""

    del day
    options = frozenset(call.asset_id for call in calls)
    rupee = ChargeRounding(D(1), RoundingDirection.NEAREST, Ties.UP)
    return ChargeSchedule((
        Charge("brokerage", ChargeBasis.ORDER, (ChargeRate(D(20)),), BOTH_SIDES,
               role=ChargeRole.COMMISSION, assets=options),
        Charge("goods and services tax", ChargeBasis.CHARGES, (ChargeRate(D("0.18")),), BOTH_SIDES,
               role=ChargeRole.TAX, of=("brokerage",)),
        Charge("securities transaction tax", ChargeBasis.VALUE, (ChargeRate(D("0.001")),),
               frozenset({Side.SELL}), role=ChargeRole.TAX, rounding=rupee, assets=options),
    ))  # fmt: skip


def book_of(
    day: Tuesday, *, lot: int | None = None, averaged: bool = True, charged: bool = False,
    apart: str = "0", money: Decimal = MONEY, every: int = 5,
) -> Book:  # fmt: skip
    """``averaged`` ends the contracts at the average of the last half hour, and not at the last
    of it. ``apart`` is from the middle to the bid, of the price, and never less than a tick."""

    options = records_of(day, lot=lot)
    data = []
    for minute in range(0, MINUTES, every):
        stamp = MUMBAI(day.on, "13:00") + 60 * minute
        level = to_grid(day.index[minute])
        data.append(quote(NIFTY, stamp, level, level, 1))
        for option, strike, call in zip(options, day.strikes(), (True, False), strict=True):
            middle = option_value(day, minute, float(strike), call=call, averaged=True)
            half = max(to_grid(float(apart) * middle, "0.05"), D("0.05")) if D(apart) else D(0)
            shown = max(to_grid(middle, "0.05"), D("0.05") + half)
            data.append(quote(option, stamp, shown - half, shown + half, 10**6))
    ends = day.close if averaged else day.last
    after = MUMBAI(day.on, "15:30") + 60
    data.append(quote(NIFTY, after, ends, ends, 1))
    costs = charges_of(day, options).costs(
        spread=QuotedHalfSpread(), slippage=NoSlippage(), impact=NoImpact()
    )
    return Book(
        [NIFTY, *options], data, cash=money, currency="INR", timing=FillTiming.SAME_EVENT,
        costs=costs if charged else FREE, margin=PerPositionMargin(),
        schedule=RunSchedule.of(expiries=[
            ScheduledExpiry(OptionExpiry(option.asset_id, ends), after - 30) for option in options
        ]),
    )  # fmt: skip


class SellsBoth(KeepsState):
    """Sells the call and the put at the first price of each, and lets them end.

    Args:
        options: Their identifiers.
        units: How many of the index each is for.
        stop: Buys one back once it costs this many times what it was sold for, or ``None``.
    """

    KEEPS = ("sold", "stopped")

    def __init__(self, options: tuple[str, str], units: int, *, stop: float | None = None) -> None:
        self.options, self.units, self.stop = options, units, stop
        #: What each was sold at, and which it has bought back.
        self.sold: dict[str, Decimal] = {}
        self.stopped: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != self.options[1]:
            return ()
        now, asked = event.quote.timestamp, []
        for option in self.options:
            price = context.market.price(option)
            if option not in self.sold:
                self.sold[option] = price
                asked.append(ask_of(option, -self.units, now))
            elif (
                self.stop is not None
                and option not in self.stopped
                and price > self.sold[option] * D(repr(self.stop))
            ):
                self.stopped.append(option)
                asked.append(ask_of(option, self.units, now))
        return asked


def ask_of(option: str, units: int, now: float) -> Intent:
    return Intent(IDEA, option, D(units), timestamp=now)


def sold(
    day: Tuesday, units: int, *, stop: float | None = None, everywhere: bool = False, **book: Any
) -> RunState:
    call, put = records_of(day, lot=book.get("lot"))
    go = play_everywhere if everywhere else play
    make = partial(SellsBoth, (call.asset_id, put.asset_id), units, stop=stop)
    return go(book_of(day, **book), make, "quotes")


def by_hand(run: RunState, day: Tuesday, ends: Decimal) -> Decimal:
    """What each was sold for and bought back at, what was charged, and what it ended at."""

    made = D(0)
    for option, strike, call in zip(records_of(day), day.strikes(), (True, False), strict=True):
        pays = max(ends - strike if call else strike - ends, D(0))
        for _, units, price, cost in bought(run, option):
            made += units * (pays - price) - cost
    return made


def _told(made: list[Decimal]) -> dict[str, object]:
    return {
        "earned on twenty-four Tuesdays, rupees": sum(made, D(0)),
        "Tuesdays that lost": sum(each < 0 for each in made),
        "the worst": min(made),
    }


@E.iteration(
    why="The index moves by half a hundredth in an afternoon, more or less, and a call and a put "
    "four thousandths away are bought for fifty rupees together.",
    changed="Twenty lots of seventy-five of each sold at one o'clock, and each held to what the "
    "index was at half past three.",
    remains="That is not what the exchange says it was.",
)
def test_1_what_it_was_at_half_past_three() -> Results:
    made = []
    for day in tuesdays():
        run = sold(day, 1500, lot=75, averaged=False)
        made.append(cash(run, "INR") - MONEY)
    first = tuesdays()[0]
    call, _ = first.strikes()
    return {
        "a call is worth at one o'clock, on the first": {
            "ending at the last price": round(
                option_value(first, 0, float(call), call=True, averaged=False), 2
            ),
            "ending at an average of half an hour": round(
                option_value(first, 0, float(call), call=True, averaged=True), 2
            ),
        },
        **_told(made),
    }


@E.iteration(
    why="A contract on the index ends at the index's close, and the close is worked out from what "
    "each share averaged over the last half hour. And since January a lot is sixty-five.",
    changed="Each contract ended at the average of the last thirty minutes, and sold in its own "
    "lots.",
    remains="Nobody has been paid for any of it.",
)
def test_2_an_average_of_half_an_hour() -> Results:
    made, apart = [], []
    for day in tuesdays():
        units = 20 * lot_of(day.on)
        run = sold(day, units)
        made.append(cash(run, "INR") - MONEY)
        assert made[-1] == by_hand(run, day, day.close)
        # The same contracts, as the iteration before would have ended them.
        apart.append(by_hand(run, day, day.last) - made[-1])
    return {
        **_told(made),
        "misjudged by the last price, rupees": {
            "on average, either way": round(sum(map(abs, apart)) / len(apart)),
            "at most": max(map(abs, apart)),
        },
        "lots": {"to Christmas": lot_of(date(2025, 12, 23)), "after": lot_of(date(2026, 1, 6))},
    }


@E.iteration(
    why="Twenty lots of a cheap option are a small sum, and the state takes its thousandth of it, "
    "the broker his twenty rupees and the state its share of those. And on its last day what is "
    "sold is margined for two hundredths of the index more.",
    changed="Each charge by its own rule, the state's tax to the rupee; the bid taken and not the "
    "middle; and what a lot of each ties up, with the day's margin and without.",
    remains="Twenty lots are one order. Ninety are not.",
)
def test_3_what_is_taken_out_of_it() -> Results:
    made, charged, premium = [], D(0), D(0)
    for day in tuesdays():
        run = sold(day, 20 * lot_of(day.on), charged=True, apart="0.02")
        made.append(cash(run, "INR") - MONEY)
        assert made[-1] == by_hand(run, day, day.close)
        for option in records_of(day):
            for _, units, price, cost in bought(run, option):
                charged, premium = charged + cost, premium - units * price
    return {
        **_told(made),
        "charged, of every hundred rupees sold for": round(float(100 * charged / premium), 2),
        "margin for a lot of sixty-five of each, rupees": {
            "on its last day": 2 * 65 * 3500, "the day before": 2 * 65 * 3000
        },
    }  # fmt: skip


#: Ninety lots of sixty-five, and seventy-eight of seventy-five.
LARGE = 5_850


@E.iteration(
    why="The exchange takes no order of more than 1,755 units. And a seller who waits to be right "
    "can be wrong by more than he was paid in a month.",
    changed="Ninety lots asked for at once, which go as the orders the exchange takes, each with "
    "the broker's twenty rupees; and bought back once one costs three times what it was sold for, "
    "or not.",
    remains="Every Tuesday has the volatility it was drawn with.",
    found=("V45-F75",),
)
def test_4_no_order_larger_than_that() -> Results:
    told: dict[str, object] = {}
    for stop in (None, 3.0):
        made, backs, orders, largest = [], 0, 0, D(0)
        for day in tuesdays():
            run = sold(day, LARGE, stop=stop, charged=True, apart="0.02")
            made.append(cash(run, "INR") - MONEY)
            assert abs(made[-1] - by_hand(run, day, day.close)) <= D("0.01") * len(
                run.pipeline.fills
            )
            backs += len(instance(run, IDEA).stopped)
            orders += len(run.pipeline.fills)
            largest = max(largest, *(fill.quantity for fill in run.pipeline.fills))
        told["held to the end" if stop is None else "bought back at three times"] = {
            **_told(made), "orders": orders, "the largest, in units": largest,
            "bought back": backs,
        }  # fmt: skip
    return told


@E.iteration(
    why="What is sold is the difference between the volatility paid for and the one that comes, "
    "and twenty-four Tuesdays have one of each.",
    changed="Afternoons a fifth quieter, as loud as they are priced, and louder; two sets of "
    "twenty-four of each, with the stop and without; and the worst Tuesday through every driver, "
    "ended at its average.",
    remains="How much more is paid than comes is the whole of it, and this cannot say.",
)
def test_5_as_loud_as_it_was_sold() -> Results:
    table = {}
    for loud in (0.8, 1.0, 1.25, 1.5):
        for stop in (None, 3.0):
            made = [
                cash(sold(day, 20 * lot_of(day.on), stop=stop, charged=True, apart="0.02"), "INR")
                - MONEY
                for seed in (28, 29) for day in tuesdays(seed, loud=loud)
            ]  # fmt: skip
            named = f"{loud} of its volatility" + ("" if stop is None else ", with the stop")
            table[named] = {"earned on forty-eight, rupees": round(sum(made, D(0))),
                            "the worst": round(min(made))}  # fmt: skip
    worst = min(tuesdays(), key=lambda day: cash(sold(day, 20 * lot_of(day.on)), "INR"))
    run = sold(worst, 20 * lot_of(worst.on), charged=True, apart="0.02", everywhere=True)
    return {**table, "the worst Tuesday through every driver, rupees": cash(run, "INR") - MONEY}
