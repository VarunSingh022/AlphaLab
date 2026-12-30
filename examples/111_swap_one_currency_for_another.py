"""
AlphaLab Examples
=================

Example 111 : Swap One Currency for Another

Difficulty : Advanced

Estimated Time : 15 minutes

Prerequisites
-------------

✓ Example 85 (a curve book held by declared terms)

Topics
------

• ``TwoLegSwapTerms``: a leg received, a leg paid, and what of their notionals changes hands
• ``FxReset``: a notional set again each period at the day's exchange rate
• ``StubPlacement``: a first period shorter than the rest
• ``rates_payments``: interest and principal, each in its own currency
• A swaption in a run: an option on the swap's record, struck at nothing

What this shows
---------------

1. **Two loans at the spot rate are worth nothing** on the day, and drift apart with the exchange
   rate: 15 dollars on every 100 euros when the euro goes from 1.10 to 1.25. With its dollar side
   set again each quarter the same swap is worth a few cents, as the difference has been paid.
2. **Held through a backtest** for six months: a million euros lent, 1,100,000 dollars borrowed,
   both returned, and the interest on each in its own currency.
3. **A right to a swap**, bought for its premium and exercised into it when rates have fallen. The
   swap begins in the middle of a quarter, so its first period is a short one.

Rates, fixings and prices are **synthetic**. Nothing here is a claim about returns.

Run

    python examples/111_swap_one_currency_for_another.py
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule, ScheduledExpiry
from alphalab.backtesting.rates_payments import PaymentTime, PublishedFixing, rates_payments
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options import ExerciseStyle, OptionType, SettlementStyle
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.portfolio.fx import FxRate
from alphalab.portfolio.types import TransactionType
from alphalab.rates import (
    DiscountCurve,
    FixedLeg,
    FloatingLeg,
    FxReset,
    Interpolation,
    LegSchedule,
    Pillar,
    PrincipalExchange,
    StubPlacement,
    StubRate,
    SwapSide,
    SwapTerms,
    TwoLegSwapTerms,
    value_two_leg_swap,
)
from alphalab.strategy import (
    BaseStrategy,
    DiscardingLogger,
    FixedClock,
    Intent,
    StrategyContext,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S111"
CASH = D(20_000_000)
NY = ZoneInfo("America/New_York")
PAID = PaymentTime("America/New_York", time(17))
START, QUARTER = date(2025, 1, 17), Tenor.parse("3M")


class Weekdays:
    """Open Monday to Friday: what a real calendar would say but for its holidays."""

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"NY": Weekdays(), "TARGET": Weekdays()}


def at(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


def floats(index: str, calendar: str, notional: str = "1") -> FloatingLeg:
    schedule = LegSchedule(QUARTER, BusinessDayConvention.MODIFIED_FOLLOWING, (calendar,), False)
    return FloatingLeg(D(notional), index, D(0), DayCount.ACT_360, schedule, 2, "EX111")


def cross_currency(length: str, *, reset: bool) -> TwoLegSwapTerms:
    """Receives euros and pays 1.10 dollars for each."""

    return TwoLegSwapTerms(
        "USD", START, Tenor.parse(length),
        SwapSide("EUR", floats("EUR-3M", "TARGET")),
        SwapSide("USD", floats("USD-3M", "NY", "1.10")),
        PrincipalExchange.INITIAL_AND_FINAL,
        reset=FxReset("USD", "EUR/USD", 2, ("NY", "TARGET"), "EX111") if reset else None,
    )  # fmt: skip


def curve(currency: str, rate: float, today: date) -> DiscountCurve:
    far = date(today.year + 7, today.month, today.day)
    return DiscountCurve(
        currency, currency, today, DayCount.ACT_365_FIXED, (Pillar(far, math.exp(-7 * rate)),),
        Interpolation.LOG_LINEAR_DISCOUNT,
    )  # fmt: skip


def worth(terms: TwoLegSwapTerms, today: date, spot: str) -> float:
    euros, dollars = curve("EUR", 0.022, today), curve("USD", 0.040, today)
    fixed = date(2025, 4, 15)
    fixings = {
        ("EUR-3M", fixed): D("0.0225"), ("USD-3M", fixed): D("0.041"), ("EUR/USD", fixed): D("1.25")
    }  # fmt: skip
    return value_two_leg_swap(
        terms, discounts={"EUR": euros, "USD": dollars},
        projections={"EUR-3M": euros, "USD-3M": dollars}, calendars=CALENDARS, fixings=fixings,
        spot=D(spot),
    ).value  # fmt: skip


def two_loans() -> None:
    print("1. Five years of euros received against dollars paid, on 100 euros")
    alone, again = cross_currency("5Y", reset=False), cross_currency("5Y", reset=True)
    before, later = date(2025, 1, 14), date(2025, 4, 22)
    print(f"      the day it is agreed, at 1.10: {100 * worth(alone, before, '1.10'):.2f}")
    left, paid = (100 * worth(terms, later, "1.25") for terms in (alone, again))
    print(f"      after a quarter, at 1.25: {left:.2f} left alone, {paid:.2f} set again")
    assert abs(worth(alone, before, "1.10")) < 1e-9 and left > 14.5 and abs(paid) < 0.3


def published(index: str, *values: str) -> list[PublishedFixing]:
    days = (date(2025, 1, 15), date(2025, 4, 15), date(2025, 7, 15))
    return [
        PublishedFixing(index, day, D(value), at(day, 11))
        for day, value in zip(days, values, strict=False)
    ]


FIXINGS = [
    *published("USD-3M", "0.043", "0.042", "0.041"), *published("EUR-3M", "0.028", "0.025"),
    *published("EUR/USD", "1.10", "1.05"),
]  # fmt: skip


class BuysOnce(BaseStrategy):
    def __init__(self, asset_id: str, units: int) -> None:
        self.asset_id, self.units, self.asked = asset_id, units, False

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.asked or event.bar.asset_id != self.asset_id:
            return ()
        self.asked = True
        return (Intent(SID, self.asset_id, D(self.units), timestamp=event.bar.timestamp),)


def held(
    records: Sequence[InstrumentRecord], prices: dict[str, dict[date, str]], units: int,
    schedule: RunSchedule,
) -> Any:  # fmt: skip
    """The first of ``records`` bought at the first close, over a day's bar at each price."""

    bars = [
        Bar(asset, at(day, 10), *(D(price),) * 4, D(10**9), None, None, TimeFrame.D1)
        for asset, given in prices.items()
        for day, price in given.items()
    ]
    first = min(bar.timestamp for bar in bars)
    config = run_config(
        account="ACC-111", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(10**9), zone="UTC"), shorting=True,
        whole_units=True, commission=PerShareCommission(D(0)),
        instruments=register_instruments(InstrumentRegistry(), records),
        fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(), seed=111, start=first - 1,
    )  # fmt: skip
    pipeline = replace(
        config.pipeline, also_settles=frozenset({"EUR"}),
        budget=config.pipeline.budget.in_currency("USD"),
    )  # fmt: skip
    running = start_strategy(
        create_runtime(), SID, BuysOnce(records[0].asset_id, units), config={},
        subscriptions={"bars"}, at=first - 1,
    )  # fmt: skip
    return BacktestEngine.run(
        replace(config, pipeline=pipeline, compile_analytics=False),
        MarketDataset.of("EX111", sorted(bars, key=lambda bar: bar.timestamp)), running,
        context_factory(FixedClock(first), DiscardingLogger()), schedule=schedule,
    ).state  # fmt: skip


VALUED = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True)


def through_a_backtest() -> None:
    print("\n2. Six months of it held, a million euros")
    ends = date(2025, 7, 17)
    swap = InstrumentRecord(
        "EURUSD-6M", AssetType.SWAP, "XOTC", "USD", economics=VALUED, last_trade_at=at(ends, 17),
        terms=cross_currency("6M", reset=True),
    )  # fmt: skip
    first, last = date(2025, 1, 16), date(2025, 7, 18)
    paid = rates_payments(swap, CALENDARS, PAID, start=at(first, 9), end=at(last, 9),
                          fixings=FIXINGS)  # fmt: skip
    schedule = RunSchedule.of(
        distributions=paid.distributions, settlements=paid.settlements,
        rates=[FxRate("EUR", "USD", D("1.10"), at(first, 9), "EX111")],
    )  # fmt: skip
    state = held([swap], {swap.asset_id: {first: "0", last: "0"}}, 1_000_000, schedule)
    for kind in (TransactionType.PRINCIPAL, TransactionType.INTEREST):
        for tx in state.portfolio.ledger.transactions:
            if tx.type is kind:
                day = datetime.fromtimestamp(tx.timestamp, NY).date()
                print(f"      {day}  {kind.name.lower():<9} {tx.quantity:>15,.2f} {tx.currency}")
    lent = sum(tx.quantity for tx in state.portfolio.ledger.transactions
               if tx.type is TransactionType.PRINCIPAL and tx.currency == "EUR")  # fmt: skip
    assert lent == 0


def a_right_to_a_swap() -> None:
    print("\n3. A right to receive 4.10% for five months from 17 April, bought for 0.10%")
    begins, ends, decided = date(2025, 4, 17), date(2025, 9, 17), date(2025, 4, 15)
    leg = floats("USD-3M", "NY")
    broken = replace(leg.schedule, stub=StubPlacement.SHORT_FIRST)
    stub = StubRate(between=(("USD-1M", Tenor.parse("1M")), ("USD-3M", QUARTER)))
    swap = InstrumentRecord(
        "RECEIVES-410", AssetType.SWAP, "XOTC", "USD", economics=VALUED,
        last_trade_at=at(ends, 17),
        terms=SwapTerms(
            "USD", begins, Tenor.parse("5M"),
            FixedLeg(D(1), D("0.041"), DayCount.ACT_360, broken),
            replace(leg, schedule=broken, stub_rate=stub),
        ),
    )  # fmt: skip
    right = InstrumentRecord(
        "SWAPTION-410", AssetType.OPTION, "XOTC", "USD", last_trade_at=at(decided, 16),
        economics=InstrumentEconomics(D(1), SettlementModel.OPTION_PREMIUM),
        terms=OptionTerms(
            option_type=OptionType.CALL, strike=D(0), exercise_style=ExerciseStyle.EUROPEAN,
            settlement=SettlementStyle.PHYSICAL, deliverable=Deliverable(swap.asset_id, D(1)),
            expires_at=at(decided, 16), automatic_exercise=AutomaticExercise(D(0)),
            allows_negative_prices=True,
        ),
    )  # fmt: skip
    first, last = date(2025, 1, 16), date(2025, 9, 18)
    fixings = [
        PublishedFixing("USD-1M", decided, D("0.0365"), at(decided, 11)),
        PublishedFixing("USD-3M", decided, D("0.0355"), at(decided, 11)),
        PublishedFixing("USD-3M", date(2025, 6, 13), D("0.0340"), at(date(2025, 6, 13), 11)),
    ]
    paid = rates_payments(swap, CALENDARS, PAID, start=at(first, 9), end=at(last, 9),
                          fixings=fixings)  # fmt: skip
    # Worth 0.0026 on the day it is decided: 61 days at 0.0050 and 92 at about 0.0070.
    schedule = RunSchedule.of(
        distributions=paid.distributions, settlements=paid.settlements,
        expiries=[ScheduledExpiry(OptionExpiry(right.asset_id, D("0.0026")), at(decided, 16))],
        rates=[FxRate("EUR", "USD", D("1.10"), at(first, 9), "EX111")],
    )  # fmt: skip
    state = held(
        [right, swap],
        {right.asset_id: {first: "0.0010"}, swap.asset_id: {first: "0.0002", last: "0"}},
        10_000_000, schedule,
    )  # fmt: skip
    received = [
        (datetime.fromtimestamp(tx.timestamp, NY).date(), tx.quantity)
        for tx in state.portfolio.ledger.transactions
        if tx.type is TransactionType.INTEREST
    ]
    for day, amount in received:
        print(f"      {day}  {amount:>10,.2f} received on the swap it became")
    made = state.portfolio.cash.available_cash("USD") - CASH
    print(f"      {made:,.2f} made, the 10,000 it cost included")
    assert [day for day, _ in received] == [date(2025, 6, 17), ends]
    assert made == sum(amount for _, amount in received) - 10_000


def main() -> None:
    print("Example 111 -- swap one currency for another\n")
    two_loans()
    through_a_backtest()
    a_right_to_a_swap()


if __name__ == "__main__":
    main()
