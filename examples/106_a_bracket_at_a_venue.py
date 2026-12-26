"""
AlphaLab Examples
=================

Example 106 : A Bracket at a Venue

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 93 (a live session at a venue)

Topics
------

• One strategy in a backtest and in a live session, hearing the same of its orders
• What a venue reports, given to the session in order: `advance(reports=)`
• A strategy's own cancel, sent to the venue and confirmed by it
• A restart between a fill and its telling
• A stop the venue refuses, and a strategy that acts on it

What this shows
---------------

A bracket is three orders. An entry is followed, once it fills, by a target above and
a stop below; whichever trades first, the strategy withdraws the other. All of it is
decided in ``on_fill`` and ``on_order``.

1. **In a backtest** the strategy trades three brackets over a day of quotes.
2. **At a venue** the same class trades the same brackets. The session hears what the
   venue did, books it, and tells the strategy at the end of the next record's step,
   as the backtest does (v4.4, ADR-0098). The cancels it asks for go to the venue.
3. **Restarted** with a fill booked and not yet told, the session tells it once.
4. **Refused** by the venue, the stop is not there, and the strategy knows: it closes
   the position at the market rather than hold it with nothing behind it.

The venue is a stand-in written here, and it fills by the backtest's own rules so that
the two can be laid side by side. The quotes are **synthetic**, written out by hand;
nothing here is a claim about returns or about how a real venue behaves.
``tests/integration/test_a_session_hears_its_venue.py`` holds the general case.

Run

    python examples/106_a_bracket_at_a_venue.py
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.broker import BrokerEngine, BrokerExecution, BrokerOrder, PaperBroker, VenueEvent
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType, Side
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.oms.status import OrderType
from alphalab.persistence import deserialize, serialize
from alphalab.runtime import (
    ExecutionMode,
    ExecutionRouting,
    LiveRunState,
    LiveSession,
    RoutingConfig,
    RunConfig,
)
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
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
SID = "S106"
SHARE = InstrumentRecord("WIDGET", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (SHARE,))
CASH = D(100_000)
T0 = 1_717_419_600.0
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())
GTC = TimeInForce.GTC

#: The day's quotes, by their middle: up to a target, down to a stop, and up again.
MIDS = ("100", "100", "101", "102.1", "101", "101", "100", "98.9", "99", "99", "100.2", "101.1")


def quoted() -> list[Quote]:
    half = D("0.05")
    return [
        Quote(SHARE.asset_id, T0 + 60.0 * n, D(mid) - half, D(mid) + half, D(500), D(500),
              "XSYN", "USD")
        for n, mid in enumerate(MIDS)
    ]  # fmt: skip


class Bracket(BaseStrategy):
    """Ten shares, a target two above them and a stop two below; one ends the other."""

    def __init__(self) -> None:
        self.waiting = False
        self.said: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.waiting or context.portfolio.quantity(SHARE.asset_id):
            return ()
        self.waiting = True
        return (self.asks(10, event.quote.timestamp),)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.said.append(f"{event.side} {event.fill_quantity:.0f} at {event.fill_price:.2f}")
        if event.side == "buy":
            above, below = event.fill_price + 2, event.fill_price - 2
            return (
                self.asks(-10, event.timestamp, OrderTerms.limit(above, GTC)),
                self.asks(-10, event.timestamp, OrderTerms.stop(below, GTC)),
            )
        # Out, by the target or by the stop: the other is withdrawn.
        self.waiting = False
        return (Intent(SID, SHARE.asset_id, D(0), timestamp=event.timestamp,
                       kind=IntentKind.CANCEL),)  # fmt: skip

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        if event.status != "rejected":
            return ()
        self.said.append(f"refused: {event.reason}")
        if not context.portfolio.quantity(SHARE.asset_id):
            return ()
        # Nothing behind the position: withdraw what is left of the bracket, and leave.
        return (
            Intent(SID, SHARE.asset_id, D(0), timestamp=event.timestamp, kind=IntentKind.CANCEL),
            self.asks(-10, event.timestamp),
        )

    @staticmethod
    def asks(units: int, at: float, terms: OrderTerms | None = None) -> Intent:
        return Intent(SID, SHARE.asset_id, D(units), timestamp=at, terms=terms or OrderTerms())

    # What a restarted session's strategy goes on from.
    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {"waiting": self.waiting, "said": self.said}

    def restore_state(self, payload: Any, version: int) -> None:
        self.waiting, self.said = payload["waiting"], list(payload["said"])


# --------------------------------------------------------------------------- #
# The other side
# --------------------------------------------------------------------------- #


class Venue(PaperBroker):
    """Holds what it is sent, trades it at the quotes, and says what it did."""

    def __init__(self, *, takes_stops: bool = True) -> None:
        super().__init__(FREE)
        self.holds: dict[str, BrokerOrder] = {}
        self.said: list[VenueEvent] = []
        self.takes_stops = takes_stops
        self.trades = 0

    def submit_order(self, state: Any, order: BrokerOrder, timestamp: float) -> Any:
        handle = order.broker_order_id
        if order.order_type is OrderType.STOP and not self.takes_stops:
            self.said.append(
                VenueEvent(Kind.ORDER_REJECTED, timestamp, handle, reason="no stops here")
            )
        else:
            self.holds[handle] = order
            self.said.append(VenueEvent(Kind.ORDER_ACCEPTED, timestamp, handle))
        return replace(state, orders=state.orders.set(handle, order)), ()

    def cancel_order(self, state: Any, broker_order_id: str, timestamp: float) -> Any:
        self.holds.pop(broker_order_id, None)
        self.said.append(VenueEvent(Kind.ORDER_CANCELLED, timestamp, broker_order_id))
        return state, ()

    def reports(self, quote: Quote) -> list[VenueEvent]:
        """What it has done since it was last asked, ``quote`` having traded what it reaches."""

        for handle, order in list(self.holds.items()):
            price = self._price(order, quote)
            if price is None:
                continue
            del self.holds[handle]
            self.trades += 1
            fill = BrokerExecution(f"T-{self.trades}", handle, order.symbol, order.quantity, price,
                                   D(0), quote.timestamp)  # fmt: skip
            self.said.append(VenueEvent(Kind.ORDER_FILLED, quote.timestamp, handle, execution=fill))
        told, self.said = self.said, []
        return told

    @staticmethod
    def _price(order: BrokerOrder, quote: Quote) -> Decimal | None:
        middle = (quote.bid + quote.ask) / 2
        if order.order_type is OrderType.LIMIT:
            reached = (
                quote.ask <= order.price if order.side is Side.BUY else quote.bid >= order.price
            )
            return order.price if reached else None
        if order.order_type is OrderType.STOP:
            return middle if middle <= order.stop_price else None
        return middle


# --------------------------------------------------------------------------- #
# The two runs
# --------------------------------------------------------------------------- #


def configuration(routing: ExecutionRouting) -> RunConfig:
    """One run in both. It may be short: a target and a stop working together could sell
    twice what is held, and a long-only book refuses the second, and says so."""

    live = routing is ExecutionRouting.EXTERNAL
    base = run_config(
        account="ACC-106", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(10_000), zone="UTC"), shorting=True,
        whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT if live else FillTiming.NEXT_EVENT,
        fill_policy=ImmediateFill(), seed=106, start=T0 - 1.0,
    )  # fmt: skip
    return replace(
        base, pipeline=replace(base.pipeline, routing=routing), compile_analytics=False,
        mode=ExecutionMode.LIVE if live else ExecutionMode.BACKTEST,
    )  # fmt: skip


def running(strategy: Bracket) -> Any:
    return start_strategy(create_runtime(), SID, strategy, config={},
                          subscriptions={"quotes", "fills", "orders"}, at=T0 - 1.0)  # fmt: skip


def backtested() -> list[str]:
    strategy = Bracket()
    BacktestEngine.run(
        configuration(ExecutionRouting.SIMULATED), MarketDataset.of("EX106", quoted()),
        running(strategy), CONTEXTS,
    )  # fmt: skip
    return strategy.said


def restarted(state: LiveRunState) -> tuple[LiveRunState, Bracket]:
    """The session as another process has it: from its saved text."""

    strategy, config = Bracket(), state.run.config
    objects = RunObjects(
        RuntimeObjects(config.pipeline.sizing_model, config.pipeline.simulator, {SID: strategy},
                       REGISTRY),
        config.fill_policy,
    )  # fmt: skip
    return restore(from_primitives(deserialize(serialize(capture(state)))), objects), strategy


def at_the_venue(venue: Venue, *, restart_at: int | None = None) -> tuple[LiveRunState, list[str]]:
    strategy = Bracket()
    with id_scope(106):
        account = BrokerEngine.initialize("XSYN", CASH, "USD")
        state = LiveSession.initialize(
            configuration(ExecutionRouting.EXTERNAL), running(strategy), account,
            RoutingConfig(venue="XSYN", currency="USD"),
        )  # fmt: skip
        state, _ = LiveSession.connect(state, venue, T0 - 0.5)
        for n, quote in enumerate(quoted()):
            reports: Sequence[VenueEvent] = venue.reports(quote)
            if n == restart_at:
                state, heard = LiveSession.apply_venue_events(state, reports)
                booked = sum(each.settled is not None for each in heard)
                state, strategy = restarted(state)
                print(f"   restarted with {booked} fill booked, and {len(strategy.said)} told")
                reports = ()
            record = MarketRecord("EX106", quote.timestamp, quote)
            state, _ = LiveSession.advance(state, record, CONTEXTS, venue, reports=reports)
    return state, strategy.said


def main() -> None:
    print("Example 106 -- a bracket at a venue\n")

    tested = backtested()
    state, traded = at_the_venue(Venue())
    print("1. What the strategy heard")
    print(f"   {'in the backtest':<22} at the venue")
    for one, other in zip(tested, traded, strict=True):
        print(f"   {one:<22} {other}")
    assert tested == traded

    asked = len(state.requests.latest_cancel)
    (last,) = state.run.working_orders
    print(f"\n2. {asked} cancels it asked for were sent to the venue")
    print(f"   the last, of a {last.order_type.value} order, is not confirmed yet: it still works")

    print("\n3. Restarted between a fill and its telling")
    _, again = at_the_venue(Venue(), restart_at=3)
    assert again == traded
    print(f"   and in the end told the same {len(again)} fills, each once")

    print("\n4. At a venue that takes no stops")
    state, said = at_the_venue(Venue(takes_stops=False))
    for line in said[:3]:
        print(f"   {line}")
    held = state.run.pipeline.portfolio.positions.get(SHARE.asset_id)
    assert held is None or held.quantity in (0, 10)


if __name__ == "__main__":
    main()
