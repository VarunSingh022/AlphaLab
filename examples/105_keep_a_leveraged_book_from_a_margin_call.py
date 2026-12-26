"""
AlphaLab Examples
=================

Example 105 : Keep a Leveraged Book From a Margin Call

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 34 (building strategies)
✓ Example 76 (a financed long-short book)

Topics
------

• Buying on margin in steps, each on what the last one lends
• What a margin call sells, when, and what it withdraws to do so
• Reading what the account's margin requires, at the hook that decides (ADR-0097)
• Two strategies that differ only in whether they read it

What this shows
---------------

A share may be bought on half its value and must keep three tenths of it. Two strategies
buy the same position with ten thousand dollars, in four steps, and leave an order to
take their profit. Then the share falls by half and recovers some.

1. **The first waits.** When its equity is under three tenths of what it holds, the run
   sells for it: the least that restores a half, at the next day's open. The order that was
   to take its profit is in the way, and is withdrawn.
2. **The second reads the same figures the run does**, and sells the same way before it has
   to. It is never called, and has more left.

Selling earlier into a fall is not free: had the share turned at once, the first would
have kept more of the recovery. What the second buys is that it decides.

The prices are **synthetic**, made to fall so that there is a call to see. No interest is
charged on what is borrowed; example 76 charges it. Nothing here says that either rule makes
money.

Run

    python examples/105_keep_a_leveraged_book_from_a_margin_call.py
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_CEILING, Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.strategy import BaseStrategy, Intent, IntentKind, context_factory, create_runtime
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import start_strategy

TERMS = MarginTerms(
    MarginBasis.VALUE_RATE,
    initial=Decimal("0.5"),
    maintenance=Decimal("0.3"),
    purchase_on_margin=True,
)
SHARE = InstrumentRecord("LEVD", AssetType.EQUITY, "XSYN", "USD", margin=TERMS)
REGISTRY = register_instruments(InstrumentRegistry(), (SHARE,))
CASH = Decimal("10000.00")
DAY = 86_400.0
#: 4 March 2024, 21:00 UTC.
START = 1_709_586_000.0
CONTEXTS = context_factory(FixedClock(START), DiscardingLogger())

#: Each day's close. A bar opens where the last one closed.
CLOSES = (100, 100, 100, 100, 101, 98, 92, 86, 79, 72, 66, 60, 55, 51, 50, 53, 58, 62, 60, 63)


def limits() -> RiskLimits:
    """Room for the leverage the share's own terms allow, which is what holds the account."""

    most = Decimal(1_000_000)
    return RiskLimits(
        order_size=OrderSizeLimit(most, most),
        position=PositionLimit(most, most),
        exposure=ExposureLimit(most, most),
        leverage=LeverageLimit(Decimal(1_000)),
        margin=MarginLimit(Decimal(1_000)),
        daily_loss=DailyLossLimit(most, "UTC"),
        drawdown=DrawdownLimit(Decimal(1)),
    )


class BuysAndWaits(BaseStrategy):
    """Buys 45 at each of the first four closes, and asks 130 for all of it."""

    def __init__(self) -> None:
        self.days = 0
        self.told: list[tuple[int, str]] = []

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self.days += 1
        at, asset = event.bar.timestamp, SHARE.asset_id
        if self.days <= 4:
            return (Intent("LEVER", asset, Decimal(45), timestamp=at),)
        if self.days == 5:
            profit = OrderTerms.limit(Decimal(130), TimeInForce.GTC)
            held = context.holdings.quantity(asset)
            return (Intent("LEVER", asset, -held, timestamp=at, terms=profit),)
        return self.trimmed(context, at)

    def trimmed(self, context: Any, at: float) -> Iterable[Intent]:
        return ()

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "cancelled":
            self.told.append((self.days, f"its order for {event.quantity:.0f} was withdrawn"))
        return ()


class WatchesItsMargin(BuysAndWaits):
    """The same, but sells once its equity is within half as much again of what it must keep."""

    def trimmed(self, context: Any, at: float) -> Iterable[Intent]:
        margin = context.risk_view.account_margin
        if margin is None or margin.equity >= margin.maintenance * Decimal("1.5"):
            return ()
        (held,) = margin.holdings
        # What restores the initial requirement: what a call would sell, but sooner.
        fewer = (margin.deficit / held.unit_initial).to_integral_value(ROUND_CEILING)
        cancelled = Intent("LEVER", held.asset_id, Decimal(0), timestamp=at, kind=IntentKind.CANCEL)
        return (cancelled, Intent("LEVER", held.asset_id, -fewer, timestamp=at))


def bars() -> MarketDataset:
    made, opened = [], CLOSES[0]
    for day, close in enumerate(CLOSES):
        high, low = max(opened, close), min(opened, close)
        made.append(
            Bar(SHARE.asset_id, START + day * DAY, Decimal(opened), Decimal(high), Decimal(low),
                Decimal(close), Decimal(1_000_000), None, None, TimeFrame.D1)
        )  # fmt: skip
        opened = close
    return MarketDataset.of("a-fall", made)


def run(strategy: BaseStrategy) -> BacktestResult:
    config = run_config(
        account="ACC-105", currency="USD", cash=CASH, strategies={"LEVER": Decimal(100_000)},
        cash_buffer=Decimal(0), limits=limits(), shorting=False, whole_units=True,
        commission=PerShareCommission(Decimal("0.01")), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_OPEN, fill_policy=ImmediateFill(), seed=105,
        start=START - 1.0,
    )  # fmt: skip
    state = start_strategy(
        create_runtime(), "LEVER", strategy, config={},
        subscriptions=frozenset({"bars", "orders"}), at=START - 1.0,
    )  # fmt: skip
    return BacktestEngine.run(config, bars(), state, CONTEXTS)


def day_of(timestamp: float) -> int:
    return round((timestamp - START) / DAY)


def main() -> None:
    left = {}
    for title, strategy in (
        ("It waits", BuysAndWaits()),
        ("It watches its margin", WatchesItsMargin()),
    ):
        result = run(strategy)
        print(f"\n{title}")
        print("-" * 72)
        calls = [e for e in result.state.risk.events if isinstance(e, MarginCall)]
        held, equity = 0, {day_of(p.timestamp): p.total_equity for p in result.equity_curve}
        for fill in result.state.fills:
            units = int(fill.quantity) * (1 if fill.side.value == "buy" else -1)
            held, day = held + units, day_of(fill.filled_at)
            called = any(day_of(call.timestamp) == day - 1 for call in calls)
            print(
                f"  day {day:2d}  {units:+5d} at {fill.price:>3}  holds {held:3d}  "
                f"equity {equity[day]:>9,.2f}" + ("   sold for it: a margin call" if called else "")
            )
        for day, what in strategy.told:
            print(f"  day {day - 1:2d}  {what}")
        left[title] = result.equity_curve[-1].total_equity
        print(f"  called {len(calls)} times, and ends with {left[title]:,.2f}")
        assert bool(calls) == (title == "It waits")
        assert min(equity.values()) > 0

    bought = [int(f.quantity) for f in run(BuysAndWaits()).state.fills][:4]
    assert bought == [45, 45, 45, 45]
    print("\nThe four purchases cost about 18,000. Ten thousand was there, and the first")
    print("two of them lent what the last two were bought with.")
    assert left["It watches its margin"] > left["It waits"]


if __name__ == "__main__":
    main()
