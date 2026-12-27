"""
AlphaLab Examples
=================

Example 103 : Restart a Live Session

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 93 (a live session at a venue)

Topics
------

• What an order is called at its venue, and why a retry is safe
• Saving a session before it sends, so a restart sends the same order
• Restarting from a save that is behind, on a branch of its identifiers (ADR-0094)
• What the venue's fill of a lost order is, to a session that never knew of it

What this shows
---------------

An order goes to its venue under a handle derived from its identifier, so that
sending it again addresses the same order. A process that dies is where that
matters.

1. **Saved between deciding and sending.** The restarted session finds the order
   in its own book and sends it again. The venue already has it, under that handle,
   and holds one order.
2. **Saved before deciding.** The venue holds an order the save knows nothing of.
   A seeded session taken up as if nothing had happened gives its next order, for
   another share, the lost one's handle. Taken up on a branch it gives a handle no
   order ever had, and the venue's fill of the lost order is a break for a person to
   look at, booked nowhere.
3. **With no seed**, which is the default, every handle is random and the question
   does not arise.

The venue is a stand-in written here. The quotes are **synthetic**, written out by
hand; nothing here is a claim about returns or about how a real venue behaves.

Run

    python examples/103_restart_a_live_session.py
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.broker import BrokerEngine, BrokerExecution, PaperBroker
from alphalab.broker.reconciliation import VenueSnapshot, reconcile_snapshot
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession, live_health
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
BOLT = InstrumentRecord("BOLT", AssetType.EQUITY, "XSYN", "USD")
SYMBOLS = {ACME.asset_id: "ACME", BOLT.asset_id: "BOLT"}
REGISTRY = register_instruments(InstrumentRegistry(), (ACME, BOLT))
CASH = Decimal("100000.00")
T0 = 1_700_000_000.0
SEED = 103
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())
ROUTING = RoutingConfig(venue="XSYN", currency="USD")


class BidsWhatIsQuoted(BaseStrategy):
    """Bids ten of each share it sees quoted, a dollar under the bid."""

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        terms = OrderTerms.limit(event.quote.bid - 1, TimeInForce.GTC)
        asset, at = event.quote.asset_id, event.quote.timestamp
        return (Intent("S103", asset, Decimal(10), terms=terms, timestamp=at),)


class Venue(PaperBroker):
    """The other side: it outlives the session's process, and keeps one order a handle."""

    def __init__(self) -> None:
        super().__init__(FREE)
        self.holds: dict[str, Any] = {}

    def submit_order(self, state: Any, order: Any, timestamp: float) -> Any:
        self.holds.setdefault(order.broker_order_id, order)
        return super().submit_order(state, order, timestamp)

    def fills(self, handle: str) -> BrokerExecution:
        """The venue's report of filling the order it holds under ``handle``."""

        order = self.holds[handle]
        return BrokerExecution(
            f"XSYN-{handle}", handle, order.symbol, order.quantity, order.price,
            Decimal(0), T0 + 300.0, external_id="1",
        )  # fmt: skip


def configuration(seed: int | None) -> RunConfig:
    base = run_config(
        account="ACC-103", currency="USD", cash=CASH, strategies={"S103": CASH},
        cash_buffer=Decimal(0), limits=cash_account_limits(CASH, units=Decimal(10000), zone="UTC"),
        shorting=False, whole_units=True, commission=PerShareCommission(Decimal(0)),
        instruments=REGISTRY, fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(),
        seed=SEED, start=T0 - 1.0,
    )  # fmt: skip
    pipeline = replace(base.pipeline, routing=ExecutionRouting.EXTERNAL)
    return replace(
        base, pipeline=pipeline, mode=ExecutionMode.LIVE, seed=seed, compile_analytics=False
    )


def begun(venue: Venue, seed: int | None) -> LiveRunState:
    """A session, connected."""

    strategies = start_strategy(create_runtime(), "S103", BidsWhatIsQuoted(), config={},
                                subscriptions={"quotes"}, at=T0 - 1.0)  # fmt: skip
    account = BrokerEngine.initialize("XSYN", CASH, "USD")
    state = LiveSession.initialize(configuration(seed), strategies, account, ROUTING)
    return LiveSession.connect(state, venue, T0)[0]


def quoted(share: InstrumentRecord, at: float) -> MarketRecord:
    size = Decimal(500)
    quote = Quote(share.asset_id, at, Decimal("99.95"), Decimal("100.05"), size, size,
                  "XSYN", "USD")  # fmt: skip
    return MarketRecord(f"{share.symbol}@{at}", at, quote)


def restarted(text: str) -> LiveRunState:
    """What a new process makes of the saved text and the objects it builds itself."""

    pipeline = configuration(None).pipeline
    objects = RuntimeObjects(pipeline.sizing_model, pipeline.simulator,
                             {"S103": BidsWhatIsQuoted()}, REGISTRY)  # fmt: skip
    return restore(from_primitives(deserialize(text)), RunObjects(objects, ImmediateFill()))


def short(handle: str | None) -> str:
    return f"{handle}"[:12] + "..."


def saved_before_it_sends() -> None:
    venue = Venue()
    with id_scope(SEED):
        state, _ = LiveSession.advance(
            begun(venue, SEED), quoted(ACME, T0 + 60.0), CONTEXTS, venue, route=False
        )
        text = serialize(capture(state))
        state, (sent,), _ = LiveSession.route_working_orders(state, venue, T0 + 60.0)
    print(f"   decided, saved, sent as {short(sent.broker_order_id)}; the process dies")

    state = restarted(text)
    with LiveSession.resume(state):
        state, (again,), _ = LiveSession.route_working_orders(state, venue, T0 + 90.0)
        print(f"   the restart sends it as {short(again.broker_order_id)}")
        assert again.broker_order_id == sent.broker_order_id
        print(f"   orders the venue holds: {len(venue.holds)}")
        assert len(venue.holds) == 1
        report = venue.fills(str(sent.broker_order_id))
        state, (settled,) = LiveSession.settle(state, (report,))
    held = state.run.pipeline.portfolio.positions[ACME.asset_id].quantity
    print(f"   filled, booked: {held} ACME")
    assert settled.booked and live_health(state) == ()


def saved_before_it_decided(seed: int | None, branch: str | None) -> tuple[str, str]:
    """The lost order's handle and the next one's, the session restarted as told."""

    venue = Venue()
    with id_scope(seed):
        state = begun(venue, seed)
        text = serialize(capture(state))
        _, step = LiveSession.advance(state, quoted(ACME, T0 + 60.0), CONTEXTS, venue)
    lost = str(step.routed[0].broker_order_id)

    state = restarted(text)
    known = replace(venue.holds[lost], updated_at=T0 + 60.0)
    asked = VenueSnapshot(T0 + 90.0, (known,), None, None, None)
    compared = reconcile_snapshot(state.broker, asked, evaluated_at=T0 + 90.0, max_age_seconds=60.0)
    assert [str(each.kind) for each in compared.divergences] == ["unknown_order"]
    with LiveSession.resume(state, branch=branch):
        state, step = LiveSession.advance(state, quoted(BOLT, T0 + 120.0), CONTEXTS, venue)
        handle = str(step.routed[0].broker_order_id)
        state, (settled,) = LiveSession.settle(state, (venue.fills(lost),))

    if seed is not None:  # with none, both are random
        print(f"   lost {short(lost)} for ACME; the next, for BOLT, is {short(handle)}")
    print(f"   the venue fills ACME: {settled.decision.outcome.name}, booked {settled.booked}")
    print(f"     {live_health(state)[0]}")
    assert not settled.booked and not state.run.pipeline.portfolio.positions
    position = deserialize(serialize(capture(state)))["run"]["pipeline"]["id_position"]
    print(f"   its identifiers now: {serialize(position)}")
    return lost, handle


def main() -> None:
    print("Example 103: a live session restarted")
    print("A stand-in venue and synthetic quotes; no claim about either.\n")
    print("1. Saved between deciding and sending")
    saved_before_it_sends()
    print("\n2. Saved before deciding: the venue holds an order the save does not know of")
    print(" - taken up as if nothing had happened")
    lost, handle = saved_before_it_decided(SEED, None)
    assert handle == lost
    print("   two orders, one handle")
    print(" - taken up on a branch")
    lost, handle = saved_before_it_decided(SEED, "2023-11-14T22:15 restart")
    assert handle != lost
    print("\n3. The same, with no seed")
    lost, handle = saved_before_it_decided(None, None)
    print("   two orders, two random handles")
    assert handle != lost


if __name__ == "__main__":
    main()
