"""
AlphaLab Examples
=================

Example 107 : A Target and a Stop That Are One Decision

Difficulty : Beginner

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 70 (your first strategy)

Topics
------

• ``OrderTerms.one_of``: orders of which one trades
• What a daily bar that reaches both prices does, with the name and without it
• A long-only account, which takes both exits of a bracket only when they are one
• Scaling out: a set for each half
• Raising the stop while the target stands

What this shows
---------------

A position has a target above it and a stop below it, and one of the two will trade.

1. **Two orders that say nothing of each other** both fill over a bar wide enough. The
   strategy that sold its shares has sold them twice.
2. **Two orders ``one_of`` the same thing** cannot (v4.4, ADR-0099). Of the two prices a
   bar goes through, the stop is taken to have come first, since the bar does not say. One
   it opens beyond was there first, and trades at the open.
3. **In a long-only account** the pair is taken, because one of it trades. Two orders that
   say nothing are not: the second might sell what is no longer held.
4. **Half at a time**: each half has a target and a stop of its own, and the stop of what is
   left is raised once the first target has traded.

Every bar is **synthetic**, written out by hand. Nothing here is a claim about returns.
``tests/integration/test_orders_that_are_alternatives.py`` holds the rule to one kept
outside the engine, over random bars.

Run

    python examples/107_a_target_and_a_stop_that_are_one_order.py
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy import (
    BaseStrategy,
    DiscardingLogger,
    FillEvent,
    FixedClock,
    Intent,
    IntentKind,
    OrderEvent,
    StrategyContext,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S107"
SHARE = InstrumentRecord("WIDGET", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (SHARE,))
CASH = D(100_000)
DAY = 86_400.0
T0 = 1_717_419_600.0
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())
GTC = TimeInForce.GTC

#: A day's open, high, low and close: two quiet days, and the one that matters.
QUIET = ("100", "101", "99", "100")
WIDE = ("100", "105", "95", "101")
GAP = ("104", "105", "95", "101")


def bars(*days: tuple[str, str, str, str]) -> MarketDataset:
    made = []
    for n, day in enumerate(days):
        opened, high, low, close = map(D, day)
        made.append(
            Bar(SHARE.asset_id, T0 + DAY * n, opened, high, low, close, D(10_000), None, None,
                TimeFrame.D1)
        )  # fmt: skip
    return MarketDataset.of("EX107", made)


class Bracket(BaseStrategy):
    """A hundred shares; when they are bought, a target three above and a stop three below."""

    def __init__(self, one_of: str | None) -> None:
        self.one_of = one_of
        self.entered = False
        self.said: list[str] = []

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.entered:
            return ()
        self.entered = True
        return (self.asks(100, event.bar.timestamp, OrderTerms.market()),)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.said.append(f"{event.side} {event.fill_quantity:.0f} at {event.fill_price:.0f}")
        if event.side == "sell":
            return ()
        above, below = event.fill_price + 3, event.fill_price - 3
        return (
            self.asks(-100, event.timestamp, OrderTerms.limit(above, GTC, one_of=self.one_of)),
            self.asks(-100, event.timestamp, OrderTerms.stop(below, GTC, one_of=self.one_of)),
        )

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        if event.status in ("cancelled", "rejected"):
            self.said.append(f"{event.status}: {event.reason.split(':')[0]}")
        return ()

    @staticmethod
    def asks(
        units: int, at: float, terms: OrderTerms, kind: IntentKind = IntentKind.DELTA
    ) -> Intent:
        return Intent(SID, SHARE.asset_id, D(units), timestamp=at, terms=terms, kind=kind)


class Halves(Bracket):
    """Half at three above and half at six; when the first has gone, the other's stop is raised."""

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.said.append(f"{event.side} {event.fill_quantity:.0f} at {event.fill_price:.0f}")
        at, price = event.timestamp, event.fill_price
        if event.side == "buy":
            self.entry = price
            return tuple(
                self.asks(-50, at, terms)
                for name, ahead in (("near", 3), ("far", 6))
                for terms in (
                    OrderTerms.limit(price + ahead, GTC, one_of=name),
                    OrderTerms.stop(price - 3, GTC, one_of=name),
                )
            )
        if context.portfolio.quantity(SHARE.asset_id):
            # To what was paid: the half that is left can lose nothing now.
            paid = OrderTerms.stop(self.entry, GTC, one_of="far")
            return (self.asks(50, at, paid, IntentKind.AMEND),)
        return ()


def played(strategy: Bracket, data: MarketDataset, *, shorting: bool) -> tuple[list[str], Decimal]:
    config = run_config(
        account="ACC-107", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(10_000), zone="UTC"), shorting=shorting,
        whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=107, start=T0 - 1.0,
    )  # fmt: skip
    running = start_strategy(create_runtime(), SID, strategy, config={},
                             subscriptions={"bars", "fills", "orders"}, at=T0 - 1.0)  # fmt: skip
    result = BacktestEngine.run(replace(config, compile_analytics=False), data, running, CONTEXTS)
    position = result.state.portfolio.positions.get(SHARE.asset_id)
    return strategy.said, D(0) if position is None else position.quantity


def shown(title: str, said: list[str], left: Decimal) -> None:
    print(f"   {title}")
    for line in said:
        print(f"      {line}")
    print(f"      and holds {left:.0f}")


def main() -> None:
    print("Example 107 -- a target and a stop that are one decision\n")

    print("1. A day that reaches both, and two orders that say nothing of each other")
    said, left = played(Bracket(None), bars(QUIET, QUIET, WIDE, QUIET), shorting=True)
    shown("bought at 100, a target at 103, a stop at 97", said, left)
    assert left == -100

    print("\n2. The same day, and one of the two")
    said, left = played(Bracket("exit"), bars(QUIET, QUIET, WIDE, QUIET), shorting=True)
    shown("the bar does not say which came first: the stop", said, left)
    assert left == 0 and "sell 100 at 97" in said
    said, left = played(Bracket("exit"), bars(QUIET, QUIET, GAP, QUIET), shorting=True)
    shown("a day that opens above the target", said, left)
    assert left == 0 and "sell 100 at 104" in said

    print("\n3. In a long-only account")
    said, left = played(Bracket(None), bars(QUIET, QUIET, QUIET, WIDE), shorting=False)
    shown("two orders: no stop", said, left)
    assert "rejected: Long-only" in said
    said, left = played(Bracket("exit"), bars(QUIET, QUIET, QUIET, WIDE), shorting=False)
    shown("one of two: both work, and one trades", said, left)
    assert left == 0 and "sell 100 at 97" in said

    print("\n4. Half at a time, and the stop raised")
    up, back = ("100", "104", "99", "103"), ("103", "104", "98", "99")
    said, left = played(Halves("exit"), bars(QUIET, QUIET, up, back), shorting=False)
    shown("the first target, and then out at what was paid", said, left)
    assert left == 0 and said[-2] == "sell 50 at 100"


if __name__ == "__main__":
    main()
