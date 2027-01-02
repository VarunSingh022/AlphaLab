"""S45-03: hold one company in Shanghai or in Hong Kong, whichever is the cheaper."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import Side
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRounding,
    ChargeSchedule,
)
from alphalab.execution.costs import FREE, ExecutionCostModel, NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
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
    money,
    order,
    quote,
    sessions,
    share,
    spot,
    to_grid,
)

E = Experiment(
    3,
    "Hold one company in Shanghai or in Hong Kong, whichever is the cheaper",
    hypothesis="A company listed in both cities has two prices that cannot be turned into each "
    "other, and the gap between them wanders about a level. Whoever moves from the dear line to "
    "the cheap one, and back, ends with more shares of the same company.",
    rationale="The two lines have the same dividends and different holders. Nothing forces them "
    "together, and a holder of the company needs nothing to: it is counted in shares.",
    markets=("Mainland China", "Hong Kong"),
    instruments="Two lines of one company, one in yuan and one in Hong Kong dollars, and the "
    "exchange rate between them.",
    data="Simulated: the company's worth, a premium that returns to 30% by an eighth of the gap "
    "each day, a drifting exchange rate, and two weeks in which Shanghai is shut.",
    conventions=("M01", "M02", "M05", "M06", "M07", "M37"),
    construction="All of the account in one line. The premium against its last twenty days says "
    "which.",
    execution="Next opens; from iteration 3 a sale, a currency deal and a purchase, each waiting "
    "for the money of the one before.",
    risk_and_accounting="Two currencies, three settlement cycles, and days between a sale and the "
    "purchase it pays for, when the account holds neither line.",
    limitations="That the premium returns to a level is what the simulation was given. In 2014 it "
    "went from nothing to a third and stayed.",
)

SID = "TWO-LINES"
XSHG = hours("XSHG", "Asia/Shanghai", ("09:30", "11:30"), ("13:00", "15:00"))
XHKG = hours("XHKG", "Asia/Hong_Kong", ("09:30", "12:00"), ("13:00", "16:00"))
CNY = D(1_000_000)
CENT = D("0.01")
#: Both lines as a study would first hold them: in one currency, by the share.
ONE_A, ONE_H = share("LINE-A", "XSHG", "CNY"), share("LINE-H", "XSHG", "CNY")


@dataclass(frozen=True)
class Day:
    """A day: the premium's two sides, and the rate. Shanghai's are none where it is shut."""

    on: date
    a: tuple[Decimal, Decimal] | None
    h: tuple[Decimal, Decimal]
    rate: Decimal


def lines(seed: int, days: int, *, level: float = 0.30, later: float | None = None) -> list[Day]:
    """Opens and closes of both lines, the Hong Kong one in its own dollars."""

    draw, worth, gap, rate, seen = Draw(seed), 10.0, level, 1.09, list[Day]()
    before = 10.0 * (1 + level), 10.0 * rate
    for n, day in enumerate(sessions(XHKG, "2026-03-02", days)):
        towards = later if later is not None and n > days // 2 else level
        worth *= 1 + draw.normal(0.012)
        gap += (towards - gap) / 8 + draw.normal(0.03)
        rate *= 1 + draw.normal(0.0008)
        shut = 40 <= n < 45 or 150 <= n < 156
        a, h = worth * (1 + gap), worth * rate
        # Each opens a third of the way from its last close to the next.
        first = [x + (y - x) / 3 for x, y in zip(before, (a, h), strict=True)]
        seen.append(
            Day(
                day,
                None if shut else (to_grid(first[0]), to_grid(a)),
                (to_grid(first[1]), to_grid(h)),
                to_grid(rate, "0.0001"),
            )
        )
        before = (before[0] if shut else a), h
    return seen


DAYS = lines(303, 250)
#: Twelve more, for what one tape cannot say.
TAPES = tuple(lines(seed, 250) for seed in range(321, 333))


class Switches(KeepsState):
    """Moves to the cheaper line when the premium is far from its last twenty days' mean.

    ``careful`` reads the premium only on a day both cities traded, and never against itself.
    """

    KEEPS = ("premiums", "line", "stale")

    def __init__(self, *, enter: float = 1.0, careful: bool = True) -> None:
        self.enter, self.careful = enter, careful
        self.stale = 0
        self.premiums: deque[float] = deque(maxlen=20)
        self.line = "A"

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != ONE_H.asset_id:
            return ()
        now = event.bar.timestamp
        other = context.market.bar(ONE_A.asset_id)
        old = other is None or now - other.timestamp > 6 * 3600
        if other is None or (self.careful and old):
            return ()
        self.stale += old
        chosen = self.choose(float(other.close / event.bar.close) - 1)
        if chosen == self.line and any(context.holdings.items()):
            return ()
        self.line = chosen
        out, into = (ONE_H, ONE_A) if chosen == "A" else (ONE_A, ONE_H)
        units = context.holdings.quantity(out.asset_id)
        price = context.market.price
        worth = units * price(out.asset_id) if units else context.portfolio.cash("CNY")
        asked = [order(SID, out, -units, now)] if units else []
        return [*asked, order(SID, into, (worth / price(into.asset_id)).quantize(D(1)), now)]

    def choose(self, premium: float) -> str:
        """The line to be in, by where ``premium`` stands among the twenty before it."""

        past = self.premiums
        chosen = self.line
        if len(past) == 20:
            mean = sum(past) / 20
            spread = (sum((x - mean) ** 2 for x in past) / 19) ** 0.5
            if premium > mean + self.enter * spread:
                chosen = "H"
            elif premium < mean - self.enter * spread:
                chosen = "A"
        past.append(premium)
        return chosen


def in_yuan(seen: Sequence[Day], *, shut: bool) -> list[Any]:
    """Both lines in yuan. Without ``shut``, Shanghai's week away is not in the data at all."""

    bars = []
    for day in seen:
        if day.a is not None:
            bars.append(bar(ONE_A, at("Asia/Shanghai", day.on, "15:00"), day.a[1], opens=day.a[0]))
        if day.a is not None or shut:
            opened, closed = (to_grid(each / day.rate, "0.001") for each in day.h)
            stamp = at("Asia/Hong_Kong", day.on, "16:00")
            bars.append(bar(ONE_H, stamp, closed, opens=opened))
    return bars


def in_lines(run: RunState, last: Day) -> Decimal:
    """The account at the end, in yuan, each line at its last close."""

    assert last.a is not None
    hong_kong = to_grid(last.h[1] / last.rate, "0.001")
    return cash(run, "CNY") + held(run, ONE_A) * last.a[1] + held(run, ONE_H) * hong_kong


def yuan_book(seen: Sequence[Day], *, shut: bool) -> Book:
    return Book(
        (ONE_A, ONE_H), in_yuan(seen, shut=shut), cash=CNY, currency="CNY",
        timing=FillTiming.NEXT_OPEN,
    )  # fmt: skip


@E.iteration(
    why="To see whether moving between the lines gathers shares at all, on a table that has both "
    "in yuan and no day on which only one traded.",
    changed="The idea alone, on both lines as if they were one market.",
    remains="A table that leaves out Shanghai's holidays has already looked: on those days Hong "
    "Kong traded, and the other price was old.",
    found=("V45-F49",),
)
def test_1_moving_between_the_lines_gathers_shares() -> Results:
    book = yuan_book(DAYS, shut=False)
    run = backtest(book.inputs(lambda: {SID: Switches()}, topics=("bars",)))
    stay = backtest(book.inputs(lambda: {SID: Switches(enter=1e9)}, topics=("bars",)))
    # Each switch turns so many shares of one line into others, at two opens: the count by hand.
    trail = sorted([*bought(run, ONE_A), *bought(run, ONE_H)])
    assert held(run, ONE_A) + held(run, ONE_H) == sum(quantity for _, quantity, _, _ in trail)
    assert cash(run, "CNY") == CNY - sum((q * p).quantize(CENT) for _, q, p, _ in trail)
    return {
        "switches": (len(trail) - 1) // 2,
        "worth at the end, yuan": in_lines(run, DAYS[-1]),
        "worth of one who stayed in Shanghai's line, yuan": in_lines(stay, DAYS[-1]),
        "gathered": float(in_lines(run, DAYS[-1]) / in_lines(stay, DAYS[-1])) - 1,
    }


@E.iteration(
    why="Shanghai was shut for two weeks and Hong Kong was not. A premium of an old price is no "
    "premium, and nobody can move out of a line that does not trade.",
    changed="Those weeks are in the data. A careful strategy reads the premium only when both have "
    "traded that day; a careless one takes the last price it has. Twelve tapes, not one.",
    remains="Both lines are still in yuan, and a sale pays for a purchase the moment it is made.",
)
def test_2_an_old_price_is_no_premium() -> Results:
    def ended(seen: Sequence[Day], *, careful: bool) -> tuple[float, int]:
        """What was gathered, and how many choices were made on a price of another day."""

        run, stay = (
            backtest(
                yuan_book(seen, shut=True).inputs(
                    lambda at_=enter: {SID: Switches(enter=at_, careful=careful)},  # type: ignore[misc]
                    topics=("bars",),
                )
            )
            for enter in (1.0, 1e9)
        )
        ratio = in_lines(run, seen[-1]) / in_lines(stay, seen[-1])
        return float(ratio) - 1, instance(run, SID).stale

    # The careful one does over the whole tape what it does over the days both traded.
    whole = backtest(yuan_book(DAYS, shut=True).inputs(
        lambda: {SID: Switches()}, topics=("bars",)))  # fmt: skip
    both = backtest(yuan_book(DAYS, shut=False).inputs(
        lambda: {SID: Switches()}, topics=("bars",)))  # fmt: skip
    assert [each[1:3] for each in bought(whole, ONE_A)] == [
        each[1:3] for each in bought(both, ONE_A)
    ]
    careful = [ended(seen, careful=True) for seen in TAPES]
    careless = [ended(seen, careful=False) for seen in TAPES]
    assert not any(stale for _, stale in careful)
    return {
        "gathered on average, careful": sum(each for each, _ in careful) / 12,
        "gathered on average, careless": sum(each for each, _ in careless) / 12,
        "choices the careless one made on an old price": sum(stale for _, stale in careless),
    }


LINE_A = replace(
    ONE_A,
    economics=InstrumentEconomics(
        D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(100), D(100), True)
    ),
    settlement=SettlementRule(SettlementBasis.TRADING_DAYS, 1),
    resale=SettlementRule(SettlementBasis.TRADING_DAYS, 1),
)
LINE_H = share(
    "LINE-H", "XHKG", "HKD",
    economics=InstrumentEconomics(
        D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(500), D(500))
    ),
    settlement=SettlementRule(SettlementBasis.TRADING_DAYS, 2),
)  # fmt: skip
PAIR = spot("CNY", "HKD")
CALENDARS = VenueCalendars(
    {"XSHG": XSHG, "XHKG": XHKG, "XFXV": FX_VENUE, "CNY": money("CNY"), "HKD": money("HKD")}
)


class SwitchesForReal(Switches):
    """The same choice, carried out: sell one line, change the money, buy the other.

    Each step is asked for when the one before has filled, for what is free to spend then: what a
    sale brings can be changed at once, for the same days on, and buys a share when its own
    settlement is no sooner. What is refused for want of settled money is asked for again.
    """

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.bar.timestamp
        if event.bar.asset_id == LINE_H.asset_id:
            other = context.market.bar(LINE_A.asset_id)
            if other is not None and now - other.timestamp < 6 * 3600:
                rate = context.market.price(PAIR.asset_id)
                self.line = self.choose(float(other.close * rate / event.bar.close) - 1)
        elif event.bar.asset_id != LINE_A.asset_id:
            return ()
        return self.steps(context, now)

    def steps(self, context: Any, now: float) -> Iterable[Intent]:
        """Whatever the account can do now toward being in the line chosen."""

        into, out = (LINE_A, LINE_H) if self.line == "A" else (LINE_H, LINE_A)
        price, units = context.market.price, context.holdings.quantity
        if any(context.orders.net_quantity(each.asset_id) for each in (LINE_A, LINE_H, PAIR)):
            return ()
        if units(out.asset_id) > 0:
            return (order(SID, out, -units(out.asset_id), now),)
        rate = price(PAIR.asset_id)
        yuan, dollars = (context.portfolio.cash(each) for each in ("CNY", "HKD"))
        if self.line == "H" and yuan > 20_000:
            return (order(SID, PAIR, -yuan.quantize(D(1)) + 1, now),)
        if self.line == "A" and dollars > 20_000:
            return (order(SID, PAIR, (dollars / rate).quantize(D(1)) - 200, now),)
        money_, lot = (yuan, 100) if self.line == "A" else (dollars, 500)
        # Two percent is kept back: the next open is not this close.
        size = money_ * D("0.98") / price(into.asset_id) // lot * lot
        return (order(SID, into, size, now),) if size > 0 else ()


def real(seen: Sequence[Day], costs: ExecutionCostModel = FREE) -> Book:
    data: list[Any] = []
    rates: list[FxRate] = []
    for day in seen:
        morning = at("Asia/Hong_Kong", day.on, "09:00")
        for stamp in (morning, at("Asia/Hong_Kong", day.on, "16:30")):
            data.append(quote(PAIR, stamp, day.rate, day.rate, 10**9))
        rates += [
            FxRate("CNY", "HKD", day.rate, morning, "simulated"),
            FxRate("HKD", "CNY", 1 / day.rate, morning, "simulated"),
        ]
        if day.a is not None:
            data.append(bar(LINE_A, at("Asia/Shanghai", day.on, "15:00"), day.a[1], opens=day.a[0]))
        data.append(bar(LINE_H, at("Asia/Hong_Kong", day.on, "16:00"), day.h[1], opens=day.h[0]))
    return Book(
        (LINE_A, LINE_H, PAIR), data, cash=CNY, currency="CNY", settles=frozenset({"HKD"}),
        schedule=RunSchedule.of(rates=rates), calendars=CALENDARS, timing=FillTiming.NEXT_OPEN,
        costs=costs, shorts=False,
    )  # fmt: skip


def equivalent(run: RunState, last: Day) -> Decimal:
    """The account at the end, as shares of the line it could be in: what it holds and its cash."""

    dollars = cash(run, "HKD") + held(run, LINE_H) * last.h[1]
    yuan = cash(run, "CNY") + held(run, LINE_A) * last.a[1] if last.a else D(0)
    return (yuan + dollars / last.rate) / (last.h[1] / last.rate)


def gathered(seen: Sequence[Day], enter: float = 1.0, costs: ExecutionCostModel = FREE) -> float:
    """What moving between the lines left, against holding Shanghai's throughout, in shares."""

    def ends(at_: float) -> Decimal:
        inputs = real(seen, costs).inputs(
            lambda: {SID: SwitchesForReal(enter=at_)}, topics=("bars",)
        )
        return equivalent(backtest(inputs), seen[-1])

    return float(ends(enter) / ends(1e9)) - 1


@E.iteration(
    why="Between the lines are an exchange rate, two board lots and three settlement cycles: "
    "Shanghai's cash in a day, a currency deal in two, Hong Kong's in two.",
    changed="Each line in its own money and lots, the conversion a deal of its own, and no "
    "purchase the account cannot pay for on the day it falls due.",
    remains="It is all free, and a stamp duty is taken on every one of these trades.",
    found=("V45-F50",),
)
def test_3_the_money_takes_days_to_arrive() -> Results:
    run = backtest(real(DAYS).inputs(lambda: {SID: SwitchesForReal()}, topics=("bars",)))
    fills = {record.symbol: bought(run, record) for record in (LINE_A, LINE_H, PAIR)}
    # The ledger by hand: yuan from Shanghai and the deals, dollars from Hong Kong and the deals.
    yuan = CNY - sum(((q * p).quantize(CENT) for _, q, p, _ in fills["LINE-A"]), D(0))
    yuan += sum((q for _, q, _, _ in fills["CNYHKD"]), D(0))
    paid = (*fills["LINE-H"], *fills["CNYHKD"])
    dollars = -sum(((q * p).quantize(CENT) for _, q, p, _ in paid), D(0))
    assert (cash(run, "CNY"), cash(run, "HKD")) == (yuan, dollars)
    assert all(q % 100 == 0 for _, q, _, _ in fills["LINE-A"])
    assert all(q % 500 == 0 for _, q, _, _ in fills["LINE-H"])
    # How long the company was not held at all: from each sale to the purchase it paid for.
    moves = sorted((t, q) for name in ("LINE-A", "LINE-H") for t, q, _, _ in fills[name])
    waits = [
        (XHKG.local_datetime(b).date() - XHKG.local_datetime(a).date()).days
        for (a, sold), (b, bought_) in pairwise(moves)
        if sold < 0 < bought_
    ]
    return {
        "switches": len(waits),
        "longest wait between a sale and its purchase, days": max(waits),
        "gathered on average over the twelve tapes": sum(map(gathered, TAPES)) / 12,
    }


UP = ChargeRounding(D(1), RoundingDirection.UP)


def duties() -> ExecutionCostModel:
    """What each city takes, by the instrument it is taken on."""

    a, h = frozenset({LINE_A.asset_id}), frozenset({LINE_H.asset_id})
    sale = frozenset({Side.SELL})
    return ChargeSchedule(
        (
            Charge("stamp duty, Hong Kong", ChargeBasis.VALUE, (ChargeRate(D("0.001")),),
                   BOTH_SIDES, rounding=UP, assets=h),
            Charge("trading fee", ChargeBasis.VALUE, (ChargeRate(D("0.0000565")),), BOTH_SIDES,
                   assets=h),
            Charge("levies", ChargeBasis.VALUE, (ChargeRate(D("0.0000285")),), BOTH_SIDES,
                   assets=h),
            Charge("stamp duty, Shanghai", ChargeBasis.VALUE, (ChargeRate(D("0.0005")),), sale,
                   assets=a),
            Charge("commission", ChargeBasis.VALUE, (ChargeRate(D("0.0003")),), BOTH_SIDES,
                   assets=a | h),
            Charge("currency", ChargeBasis.VALUE, (ChargeRate(D("0.0001")),), BOTH_SIDES,
                   assets=frozenset({PAIR.asset_id})),
        )
    ).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip


@E.iteration(
    why="Hong Kong takes a tenth of a percent of every purchase and every sale and rounds it up to "
    "the dollar; Shanghai takes half as much of a sale. How far must the premium go to pay?",
    changed="Each city's duties and fees, a commission in both, and a basis point of the currency. "
    "The distance at which it moves is swept.",
    remains="The premium goes back to where it was, because the simulation says so.",
)
def test_4_how_far_is_far_enough() -> Results:
    ended = {}
    for enter in (0.5, 1.0, 1.5, 2.0):
        run = backtest(
            real(DAYS, duties()).inputs(
                lambda e=enter: {SID: SwitchesForReal(enter=e)},  # type: ignore[misc]
                topics=("bars",),
            )
        )
        for _, quantity, price, fee in bought(run, LINE_H):
            value = abs(quantity) * price
            stamp = (value * D("0.001")).to_integral_value(rounding="ROUND_CEILING")
            rest = [value * D(rate) for rate in ("0.0000565", "0.0000285", "0.0003")]
            assert abs(fee - stamp - sum(rest)) <= D("0.02")
        trades = [q for record in (LINE_A, LINE_H) for _, q, _, _ in bought(run, record)]
        ended[str(enter)] = {
            "sales and purchases": len(trades),
            "paid in Hong Kong, dollars": sum((fee for *_, fee in bought(run, LINE_H)), D(0)),
            "gathered on average over four tapes": sum(
                gathered(seen, enter, duties()) for seen in TAPES[:4]
            ) / 4,
        }  # fmt: skip
    return ended


@E.iteration(
    why="A premium has moved to another level and stayed there, and a rule that waits for it to "
    "come back waits in the line that lost.",
    changed="Tapes not used before, one of them with a level that moves from 30% to 60% half way; "
    "and the run goes through every driver.",
    remains="Which of these a year will be is not something the tape says while it happens.",
)
def test_5_when_the_level_itself_moves() -> Results:
    seeds = (341, 342, 343, 344, 345, 346)
    same = [gathered(lines(seed, 250), 1.0, duties()) for seed in seeds]
    moved = [gathered(lines(seed, 250, later=0.60), 1.0, duties()) for seed in seeds]
    assert sum(moved) < sum(same)
    every_driver(real(lines(311, 120), duties()).inputs(
        lambda: {SID: SwitchesForReal()}, topics=("bars",)))  # fmt: skip
    return {
        "gathered where the level holds": same,
        "gathered where it moves up": moved,
        "on average, where it holds and where it moves": [sum(same) / 6, sum(moved) / 6],
    }
