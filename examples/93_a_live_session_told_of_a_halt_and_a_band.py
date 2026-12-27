"""
AlphaLab Examples
=================

Example 93 : A Live Session Told of a Halt and a Band

Difficulty : Intermediate

Estimated Time : 10 minutes

Topics
------

• Venue controls announced during a live session, delivered as they arrive
  (ledger FUT-044)
• The order gate applying each from the instant it was known, never before
• A strategy shown them at the same instants, and reacting
• What the session heard, replayed to the same decisions

What this shows
---------------

S-10's live leg (plan WS-22). A live session against a paper venue runs a
strategy on one equity's quotes. Between quotes the venue announces, in turn:

1. **A halt**, stated as starting before it was heard. The session records it
   as known when it arrived, so it stops trading from then, never before.
2. **The halt's end**, a later version of the same notice.
3. **A new price band.**

The strategy reads ``context.universe``. It stands aside while the venue says
the equity is halted, and once a band is announced it bids at the limit up
rather than at the market. Each decision is what it was shown when it decided.

Then a backtest replays the same quotes with what the session heard as a
schedule -- each control at the instant the session recorded it -- and the
strategy decides exactly as it did live.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule
from alphalab.broker import BrokerEngine, PaperBroker
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument import BandAction, DeliveredControl, PriceBand, TradingHalt
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveSession
from alphalab.runtime.run import ExecutionMode
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (ACME,))
CASH = Decimal("100000.00")
T0 = 1_700_000_000.0
MIDS = ("100.00", "100.40", "100.20", "100.60", "100.80", "101.00")
QUOTES = MarketDataset.of(
    "s10-live-acme",
    [
        Quote(ACME.asset_id, T0 + 60.0 * i, Decimal(mid) - Decimal("0.05"),
              Decimal(mid) + Decimal("0.05"), Decimal(500), Decimal(500), "XSYN", "USD")
        for i, mid in enumerate(MIDS)
    ],
)  # fmt: skip
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())


class Reacts(BaseStrategy):
    """Bids 10 each quote: at the market, at the limit up once a band is out, never halted."""

    def __init__(self) -> None:
        self.decisions: list[tuple[float, str]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        at, asset = event.quote.timestamp, event.quote.asset_id
        if context.universe.halted(asset):
            self.decisions.append((at, "halted: stands aside"))
            return ()
        band = context.universe.price_band(asset)
        terms = MARKET if band is None else OrderTerms.limit(band[1])
        self.decisions.append((at, "bids at the market" if band is None else f"bids at {band[1]}"))
        return (Intent(strategy_id="S10", instrument=asset, target=Decimal(10), timestamp=at,
                       terms=terms),)  # fmt: skip


def configuration(mode: ExecutionMode) -> Any:
    backtest = run_config(
        account="ACC-S10", currency="USD", cash=CASH, strategies={"S10": CASH},
        cash_buffer=Decimal(0), limits=cash_account_limits(CASH, units=Decimal(10000), zone="UTC"),
        shorting=False, whole_units=True, commission=PerShareCommission(Decimal(0)),
        instruments=REGISTRY, fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(),
        seed=10, start=T0 - 1.0,
    )  # fmt: skip
    if mode is ExecutionMode.BACKTEST:
        return backtest
    # A session's orders are named at random: a seed's names are not its own (ADR-0094).
    pipeline = replace(backtest.pipeline, routing=ExecutionRouting.EXTERNAL)
    return replace(backtest, pipeline=pipeline, mode=mode, seed=None, compile_analytics=False)


def strategy_state(strategy: Reacts) -> Any:
    return start_strategy(create_runtime(), "S10", strategy, config={},
                          subscriptions={"quotes"}, at=T0 - 1.0)  # fmt: skip


def announced(control: Any, version: str, notice: str, known_at: float) -> DeliveredControl:
    """What the venue's feed hands the host: the control, stamped as the venue saw it."""

    return DeliveredControl(control, known_at, "xsyn-feed", notice, version)


#: Between which quotes each announcement arrives, and what the host delivers.
HALT = TradingHalt(T0 + 30.0, None, asset_id=ACME.asset_id, reason="pending news")
ARRIVALS = {
    T0 + 60.0: (LiveSession.deliver_halt, announced(HALT, "1", "H-7", T0 + 61.0), T0 + 90.0),
    T0 + 120.0: (
        LiveSession.deliver_halt,
        announced(replace(HALT, end=T0 + 200.0), "2", "H-7", T0 + 130.0),
        T0 + 150.0,
    ),
    T0 + 180.0: (
        LiveSession.deliver_band,
        announced(PriceBand(ACME.asset_id, T0 + 180.0, None, Decimal("99"), Decimal("101.50"),
                            BandAction.REFUSE), "1", "B-2", T0 + 190.0),
        T0 + 210.0,
    ),
}  # fmt: skip


def live() -> tuple[Reacts, tuple[DeliveredControl, ...]]:
    strategy = Reacts()
    venue = PaperBroker(FREE)
    state = LiveSession.initialize(
        configuration(ExecutionMode.LIVE),
        strategy_state(strategy),
        BrokerEngine.initialize("VENUE-S10", CASH, "USD"),
        RoutingConfig(venue="VENUE-S10", currency="USD"),
    )
    state, _ = LiveSession.connect(state, venue, T0 - 0.5)
    for record in QUOTES.records:
        state, _ = LiveSession.advance(state, record, CONTEXTS, venue)
        arrival = ARRIVALS.get(record.timestamp)
        if arrival is not None:
            deliver, control, now = arrival
            state = deliver(state, control, now)
    return strategy, state.run.pipeline.market.controls


def replayed(heard: tuple[DeliveredControl, ...]) -> Reacts:
    strategy = Reacts()
    BacktestEngine.run(
        configuration(ExecutionMode.BACKTEST), QUOTES, strategy_state(strategy), CONTEXTS,
        schedule=RunSchedule.of(controls=heard),
    )  # fmt: skip
    return strategy


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 93 : A Live Session Told of a Halt and a Band")
    print("=" * 72)
    session, heard = live()
    print("\n  live, each decision as the strategy was shown the venue:")
    for at, decision in session.decisions:
        print(f"    t+{at - T0:5.0f}s  {decision}")
    print("\n  what the session heard, as it recorded it:")
    for item in heard:
        kind = type(item.control).__name__
        print(f"    {item.notice} v{item.version} {kind:11} known at t+{item.known_at - T0:.0f}s")
    again = replayed(heard)
    same = again.decisions == session.decisions
    print(f"\n  replayed as a schedule: {'the same decisions' if same else 'DIFFERENT DECISIONS'}")
    if not same:
        raise SystemExit("the replay decided otherwise")


if __name__ == "__main__":
    main()
