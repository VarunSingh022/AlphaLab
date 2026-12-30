"""
AlphaLab Examples
=================

Example 112 : Sell Variance and Settle at What Was Realized

Difficulty : Advanced

Estimated Time : 15 minutes

Prerequisites
-------------

✓ Example 70 (your first strategy)
✓ Example 36 (an implied volatility surface)

Topics
------

• ``fair_variance``: what a whole smile implies, and what its skew adds
• ``strip_variance``: the same from the strikes a venue lists
• ``variance_swap_value``: what is realized so far, and what is implied of the rest
• A variance swap in a run: a forward on what is realized

What this shows
---------------

1. **The strike of a variance swap is not the at-the-money volatility squared.** A smile that rises
   to the left is worth more, and the difference is what the skew costs.
2. **Sold for a quarter**: marked each week at the two parts of its value, and settled at the
   variance the index had. A quiet quarter pays the seller, and one day of it down 12% would have
   cost more than the quarter paid.

The index is **synthetic**, drawn from a seed at a volatility the smile overstates. Nothing here is
a claim about returns: a seller of variance is paid to be hurt on the days this one left out.

Run

    python examples/112_sell_variance_and_settle_at_what_was_realized.py
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import (
    BacktestEngine,
    MarketDataset,
    RunSchedule,
    ScheduledDelivery,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.terms import ForwardContractTerms
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options import (
    FairVariance,
    SettlementStyle,
    VarianceConvention,
    fair_variance,
    realized_variance,
    variance_swap_value,
)
from alphalab.options.models import SviParameters
from alphalab.portfolio.corporate_actions import ForwardDelivery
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
SID = "S112"
CASH = D(1_000_000)
DAY = 86_400.0
T0 = 1_750_000_000.0
DAYS = 63
DAILY = VarianceConvention(periods_per_year=252, expected=DAYS)
#: A quarter's smile, in total variance: 19% at the money, and more to the left.
SMILE = SviParameters(a=0.0035, b=0.05, rho=-0.65, m=0.01, sigma=0.10)
ENDS = T0 + DAYS * DAY


def the_strike() -> FairVariance:
    print("1. What a quarter's smile says")
    fair = fair_variance(SMILE, 0.25, wings=(-3.0, 3.0), steps=1_000)
    middle = SMILE.total_variance(0.0) / 0.25
    print(f"      at the money, {100 * math.sqrt(middle):.2f}%")
    print(f"      the whole of it, {100 * math.sqrt(fair.rate):.2f}%")
    assert fair.rate > middle
    return fair


def an_index(volatility: float) -> list[float]:
    """Daily closes from 4,000, each a normal return of the volatility given."""

    draw, price, closes = random.Random(112), 4_000.0, [4_000.0]
    for _ in range(DAYS):
        price *= math.exp(draw.gauss(0.0, volatility / math.sqrt(252)))
        closes.append(price)
    return closes


class SellsOnce(BaseStrategy):
    def __init__(self, asset_id: str, units: int) -> None:
        self.asset_id, self.units, self.asked = asset_id, units, False

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.asked or event.bar.asset_id != self.asset_id:
            return ()
        self.asked = True
        return (Intent(SID, self.asset_id, D(-self.units), timestamp=event.bar.timestamp),)


def sold(fair: FairVariance, closes: list[float], named: str) -> Decimal:
    """Sell 100,000 of variance at its strike and hold it, marked every week."""

    realized = InstrumentRecord("IDX-RV", AssetType.INDEX, "XSYN", "USD")
    strike = D(f"{fair.rate:.6f}")
    swap = InstrumentRecord(
        "IDX-VAR-3M", AssetType.FORWARD, "XOTC", "USD", last_trade_at=ENDS,
        economics=InstrumentEconomics(
            D(1000), SettlementModel.CASH_EQUITY, allows_negative_prices=True
        ),
        terms=ForwardContractTerms(
            underlying=realized.asset_id, delivers_at=ENDS, delivery_price=strike,
            settlement=SettlementStyle.CASH,
        ),
    )  # fmt: skip
    marks = []
    for day in range(0, DAYS, 7):
        left = (DAYS - day) / 252
        rest = FairVariance(fair.rate * left, left, fair.wings)  # the smile as it was
        marks.append((day, variance_swap_value(
            strike=float(strike), observed=closes[: day + 1], remaining=rest, convention=DAILY,
            discount=1.0,
        )))  # fmt: skip
    bars = [
        Bar(swap.asset_id, T0 + day * DAY, *(D(f"{mark:.8f}"),) * 4, D(10**6), None, None,
            TimeFrame.D1)
        for day, mark in marks
    ]  # fmt: skip
    counted = D(f"{realized_variance(closes, DAILY):.8f}")
    bars.append(Bar(realized.asset_id, ENDS + 60, *(counted,) * 4, D(1), None, None, TimeFrame.D1))
    config = run_config(
        account="ACC-112", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(10**6), zone="UTC"), shorting=True,
        whole_units=True, commission=PerShareCommission(D(0)),
        instruments=register_instruments(InstrumentRegistry(), (swap, realized)),
        fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(), seed=112, start=T0 - 1.0,
    )  # fmt: skip
    running = start_strategy(
        create_runtime(), SID, SellsOnce(swap.asset_id, 100), config={}, subscriptions={"bars"},
        at=T0 - 1.0,
    )  # fmt: skip
    state = BacktestEngine.run(
        replace(config, compile_analytics=False), MarketDataset.of("EX112", bars), running,
        context_factory(FixedClock(T0), DiscardingLogger()),
        schedule=RunSchedule.of(
            deliveries=[ScheduledDelivery(ForwardDelivery(swap.asset_id, counted), ENDS)]
        ),
    ).state  # fmt: skip
    made = state.portfolio.cash.available_cash("USD") - CASH
    print(f"      {named}: realized {100 * math.sqrt(counted):.2f}%, made {made:,.2f}")
    assert abs(made - 100_000 * (strike - counted)) < 1
    return made


def main() -> None:
    print("Example 112 -- sell variance and settle at what was realized\n")
    fair = the_strike()
    print("\n2. A hundred thousand of it sold for a quarter")
    closes = an_index(0.13)
    quiet = sold(fair, closes, "a quarter at 13%")
    fallen = [*closes[:40], *(price * 0.88 for price in closes[40:])]
    hurt = sold(fair, fallen, "the same with one day down 12%")
    assert quiet > 0 > hurt


if __name__ == "__main__":
    main()
