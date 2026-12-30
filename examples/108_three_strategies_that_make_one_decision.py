"""
AlphaLab Examples
=================

Example 108 : Three Strategies That Make One Decision

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 70 (your first strategy)

Topics
------

• ``IntentKind.PUBLISH``: what one strategy tells the others of its run
• ``Publication``, heard in ``on_observation``
• ``IntentKind.WAKE``: a timer a strategy asks for, and withdraws
• Giving an order ten minutes and then taking the market

What this shows
---------------

A decision with stages is often written as one large strategy. Here it is three, and one run:

1. **Weather** reads prices and says whether the market is calm. It never trades.
2. **Budget** hears that, and says how many shares may be held. It never reads a price.
3. **Desk** hears the number and asks for it, a cent better than the market. If ten minutes
   pass and it has not been filled, it takes what is offered.

All three act in the instant the price is known, each after the one it waits for. The run holds
what passes between them, so one saved half way goes on as it would have (v4.5, ADR-0109).

Every price is **synthetic**, written out by hand. Nothing here is a claim about returns.

Run

    python examples/108_three_strategies_that_make_one_decision.py
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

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
    Member,
    ObservationReceived,
    Publication,
    SliceClosed,
    StrategyContext,
    TimerEvent,
    context_factory,
    create_runtime,
    start_ensemble,
)

D = Decimal
SHARE = InstrumentRecord("WIDGET", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (SHARE,))
CASH = D(100_000)
MINUTE = 60.0
T0 = 1_717_419_600.0
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())


def says(who: str, topic: str, value: Decimal, at: float) -> Intent:
    return Intent(who, topic, value, timestamp=at, kind=IntentKind.PUBLISH)


class Weather(BaseStrategy):
    """Says 1 when a minute's price moved by less than a hundredth, and 0 when by more."""

    def __init__(self) -> None:
        self.last: Decimal | None = None

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        price = context.market.price(SHARE.asset_id)
        assert price is not None
        moved = D(0) if self.last is None else abs(price / self.last - 1)
        self.last = price
        return (says("WEATHER", "calm", D(1) if moved < D("0.01") else D(0), event.timestamp),)


class Budget(BaseStrategy):
    """Three hundred shares in the calm, and none out of it."""

    def on_observation(
        self, context: StrategyContext, event: ObservationReceived
    ) -> Iterable[Intent]:
        said = event.record
        assert isinstance(said, Publication)
        return (says("BUDGET", "shares", 300 * said.value, event.timestamp),)


class Desk(BaseStrategy):
    """Holds what the budget says: a cent better than the market for ten minutes, and then at it."""

    def __init__(self) -> None:
        self.wanted = D(0)
        self.said: list[str] = []

    def on_observation(
        self, context: StrategyContext, event: ObservationReceived
    ) -> Iterable[Intent]:
        said = event.record
        assert isinstance(said, Publication)
        if said.value == self.wanted:
            return ()
        self.wanted = said.value
        price = context.market.price(SHARE.asset_id)
        assert price is not None
        buying = self.wanted > context.holdings.quantity(SHARE.asset_id)
        limit = price - D("0.01") if buying else price + D("0.01")
        self.note(event.timestamp, f"wants {self.wanted:.0f}, at {limit} or better")
        terms = OrderTerms.limit(limit, TimeInForce.GTC)
        return (self.asks(event.timestamp, terms), self.timer(event.timestamp, 600))

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        self.note(event.timestamp, "ten minutes and nothing: takes what is offered")
        withdrawn = Intent("DESK", SHARE.asset_id, D(0), timestamp=event.timestamp,
                           kind=IntentKind.CANCEL)  # fmt: skip
        return (withdrawn, self.asks(event.timestamp, OrderTerms.market()))

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.note(event.timestamp, f"{event.side} {event.fill_quantity:.0f} at {event.fill_price}")
        return (self.timer(event.timestamp, 0),)  # filled: no need to wake

    def asks(self, at: float, terms: OrderTerms) -> Intent:
        return Intent("DESK", SHARE.asset_id, self.wanted, timestamp=at, terms=terms,
                      kind=IntentKind.TARGET_QUANTITY)  # fmt: skip

    @staticmethod
    def timer(at: float, seconds: int) -> Intent:
        return Intent("DESK", "give up", D(seconds), timestamp=at, kind=IntentKind.WAKE)

    def note(self, at: float, words: str) -> None:
        self.said.append(f"minute {(at - T0) / MINUTE:4.1f}: {words}")


def played(prices: dict[int, str]) -> list[str]:
    """What the desk said over a minute's bar at each of ``prices``."""

    data = MarketDataset.of(
        "EX108",
        [
            Bar(SHARE.asset_id, T0 + MINUTE * n, *(D(p),) * 4, D(10_000), None, None, TimeFrame.M1)
            for n, p in prices.items()
        ],
    )
    names = ("BUDGET", "DESK", "WEATHER")
    config = run_config(
        account="ACC-108", currency="USD", cash=CASH, strategies=dict.fromkeys(names, CASH / 3),
        cash_buffer=D(0), limits=cash_account_limits(CASH, units=D(10_000), zone="UTC"),
        shorting=False, whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=108, start=T0 - 1.0,
    )  # fmt: skip
    desk = Desk()
    members = [
        Member("BUDGET", Budget(), {}, frozenset({"observations:calm"})),
        Member("DESK", desk, {}, frozenset({"observations:shares", "fills"})),
        Member("WEATHER", Weather(), {}, frozenset({"slices"})),
    ]
    running = start_ensemble(create_runtime(), members, at=T0 - 1.0)
    result = BacktestEngine.run(config, data, running, CONTEXTS)
    assert result.strategy_failures == ()
    return desk.said


def main() -> None:
    print("Example 108 -- three strategies that make one decision\n")

    print("1. A quiet market that comes a cent down to the order")
    said = played({0: "100.00", 1: "100.01", 2: "99.98", 3: "100.00"})
    print("\n".join(f"   {line}" for line in said))
    assert said[-1] == "minute  2.0: buy 300 at 99.98"

    print("\n2. One that drifts away from it, with nothing traded when the ten minutes are up")
    said = played({0: "100.00", 1: "100.05", 9: "100.10", 14: "100.12", 15: "100.15"})
    print("\n".join(f"   {line}" for line in said))
    assert said[1].startswith("minute 10.0") and said[-1] == "minute 14.0: buy 300 at 100.12"

    print("\n3. A fall of two hundredths: the weather turns, and so does the desk")
    said = played({0: "100.00", 1: "99.98", 2: "97.90", 3: "97.95"})
    print("\n".join(f"   {line}" for line in said))
    assert "minute  3.0: sell 300 at 97.95" in said


if __name__ == "__main__":
    main()
