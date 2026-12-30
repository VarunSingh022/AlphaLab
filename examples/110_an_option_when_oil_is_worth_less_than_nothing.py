"""
AlphaLab Examples
=================

Example 110 : An Option When Oil Is Worth Less Than Nothing

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 70 (your first strategy)
✓ Example 35 (option prices and Greeks)

Topics
------

• ``normal_price`` and ``implied_normal_volatility``: Bachelier's model
• ``allows_negative_prices``: a contract that may be struck, and settled, below zero
• Holding one through a backtest to its expiry
• ``PathPayoff``: an average, and a payoff of your own, by simulation

What this shows
---------------

On 20 April 2020 the May crude oil contract fell from 17.73 to settle at -37.63 (CFTC release
8315-20). A model whose underlying is lognormal has no such price, and no option struck there.

1. **Two models that agree at the money, and nowhere else.** The normal one takes its volatility in
   dollars. With oil at 6 it says a put at 3 is worth a dollar, where the lognormal one says
   nothing, and it goes on to a strike of -10 that the other cannot state.
2. **A put struck at 5** bought for 0.80 and held to expiry at -37.63 pays 42.63 a barrel.
3. **Any payoff of a path** has a price: the average of a month's prices, and one written here in
   nine lines.

The prices of the run are **synthetic** but for the last, and nothing here is a claim about returns.

Run

    python examples/110_an_option_when_oil_is_worth_less_than_nothing.py
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule, ScheduledExpiry
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options import (
    FUTURES_CARRY,
    ExerciseStyle,
    OptionContract,
    OptionInputError,
    OptionType,
    SettlementStyle,
    black_scholes_price,
    implied_normal_volatility,
    normal_price,
)
from alphalab.options.models import AverageOf, AveragePayoff, GbmDynamics, monte_carlo_price
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.strategy import (
    BaseStrategy,
    DiscardingLogger,
    FixedClock,
    Intent,
    SliceClosed,
    StrategyContext,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S110"
CASH = D(100_000)
DAY = 86_400.0
T0 = 1_586_800_800.0
EXPIRES = T0 + 4 * DAY + 3600.0
RATE = 0.002
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())

CRUDE = InstrumentRecord(
    "CL", AssetType.FUTURE, "XNYM", "USD",
    economics=InstrumentEconomics(
        D(1000), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    ),
)  # fmt: skip
PUT = InstrumentRecord(
    "LOK0-P5", AssetType.OPTION, "XNYM", "USD",
    economics=InstrumentEconomics(D(1000), SettlementModel.OPTION_PREMIUM),
    last_trade_at=EXPIRES,
    terms=OptionTerms(
        option_type=OptionType.PUT, strike=D(5), exercise_style=ExerciseStyle.EUROPEAN,
        settlement=SettlementStyle.CASH, deliverable=Deliverable(CRUDE.asset_id, D(1)),
        expires_at=EXPIRES, automatic_exercise=AutomaticExercise(D(0)),
    ),
)  # fmt: skip
REGISTRY = register_instruments(InstrumentRegistry(), (CRUDE, PUT))


def option(kind: OptionType, strike: str, days: float) -> OptionContract:
    return OptionContract(
        CRUDE.asset_id, D(strike), T0 + days * DAY, kind, ExerciseStyle.EUROPEAN, 1000,
        allows_negative_prices=True,
    )  # fmt: skip


def two_models() -> None:
    print("1. A 30-day put, by a lognormal model at 35% and a normal one that agrees at the money")
    at_the_money = option(OptionType.PUT, "60", 30)
    paid = black_scholes_price(at_the_money, D(60), 0.35, RATE, T0, carry=FUTURES_CARRY)
    normal = implied_normal_volatility(at_the_money, paid, D(60), RATE, T0, carry=FUTURES_CARRY)
    print(f"      struck at 60 with oil at 60: {paid}, which is {normal.value:.2f} dollars a year")
    for oil, strike in (("60", "50"), ("6", "3"), ("6", "-10")):
        contract = option(OptionType.PUT, strike, 30)
        try:
            lognormal = str(
                black_scholes_price(contract, D(oil), 0.35, RATE, T0, carry=FUTURES_CARRY)
            )
        except OptionInputError:
            lognormal = "no such price"
        value = normal_price(contract, D(oil), normal.value, RATE, T0, carry=FUTURES_CARRY)
        print(
            f"      oil at {oil:>2}, struck at {strike:>3}: lognormal {lognormal}, normal {value}"
        )
        if strike == "-10":
            assert lognormal == "no such price" and value > 0


class BuysOne(BaseStrategy):
    """One put, at the first day's close."""

    def __init__(self) -> None:
        self.asked = False

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if self.asked:
            return ()
        self.asked = True
        return (Intent(SID, PUT.asset_id, D(1), timestamp=event.timestamp),)


def held_to_expiry() -> None:
    print("\n2. A put struck at 5, bought for 0.80 and held")
    settled = D("-37.63")
    oil, premium = ("19.87", "19.87", "18.27", "17.73", str(settled), str(settled)), ("0.80",) * 3
    bars = [
        Bar(asset, T0 + DAY * n, *(D(price),) * 4, D(10**5), None, None, TimeFrame.D1)
        for n in range(len(oil))
        for asset, prices in ((CRUDE.asset_id, oil), (PUT.asset_id, premium))
        for price in prices[n : n + 1]
    ]
    config = run_config(
        account="ACC-110", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(1000), zone="UTC"), shorting=False,
        whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=110, start=T0 - 1.0,
    )  # fmt: skip
    running = start_strategy(create_runtime(), SID, BuysOne(), config={},
                             subscriptions={"slices"}, at=T0 - 1.0)  # fmt: skip
    expiry = ScheduledExpiry(OptionExpiry(PUT.asset_id, settled), EXPIRES)
    result = BacktestEngine.run(
        replace(config, compile_analytics=False), MarketDataset.of("EX110", bars), running,
        CONTEXTS, schedule=RunSchedule.of(expiries=[expiry]),
    )  # fmt: skip
    cash = result.state.portfolio.cash.available_cash("USD")
    print(f"      1,000 barrels: 800 paid, {cash - CASH + 800:,.0f} received at {settled}")
    assert cash == CASH - 800 + 1000 * (5 - settled)


@dataclass(frozen=True)
class DaysBelow:
    """Pays an amount for every day that ends below a level."""

    level: float
    amount: float

    def pays(self, path: Sequence[float]) -> float:
        return self.amount * sum(price < self.level for price in path[1:])

    def canonical(self) -> str:
        return f"days-below {self.level!r} {self.amount!r}"


def payoffs_of_a_path() -> None:
    print("\n3. Payoffs of a path, over 21 days from 60 at 35%")
    market = GbmDynamics(RATE, RATE, 0.35)
    average = AveragePayoff(OptionType.PUT, 60.0, AverageOf.ARITHMETIC)
    for named, payoff in (
        ("a put on the month's average", average),
        ("1.00 for each day that ends below 55", DaysBelow(55.0, 1.0)),
    ):
        price = monte_carlo_price(
            payoff, market, spot=60.0, maturity=21 / 252, steps=21, paths=4_000, seed=110
        )
        print(f"      {named}: {price.value:.2f}, give or take {price.standard_error:.2f}")
        assert price.value > 0


def main() -> None:
    print("Example 110 -- an option when oil is worth less than nothing\n")
    two_models()
    held_to_expiry()
    payoffs_of_a_path()


if __name__ == "__main__":
    main()
