"""A live session restarted from what it saved: what its orders are called (ADR-0094).

An order's name reaches the venue. Its handle is derived from it, so that sending
the order again addresses the same one -- which is only safe while no other order
is ever given that name. Two ways a restart broke that until v4.4:

* **V44-F48.** An adapter that names its events from the run's stream does so
  after the run's step has recorded where the stream stood. A session saved then
  gave those names out again.
* **V44-F49.** A session restored from an envelope older than its last sent order
  names its next order as it named the lost one. The venue fills the order it
  holds; the session booked that on the other.

The venue here fills nothing by itself except where a test says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal

import pytest

from alphalab.allocation.sizing import FixedQuantitySizing
from alphalab.broker import BrokerEngine, PaperBroker
from alphalab.broker.events import BrokerEvent, Heartbeat
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.reconciliation import ExecutionOutcome
from alphalab.broker.requests import CancelRequest, ModifyRequest
from alphalab.broker.state import BrokerState
from alphalab.common.ids import IdStreamPosition, current_id_position, id_scope, use_id_source
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import TimeInForce
from alphalab.execution.algorithms import ChildOrder
from alphalab.execution.costs import FREE
from alphalab.execution.policy import ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.market.events import QuoteReceived
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import BaseStrategy, Intent
from alphalab.strategy.context import StrategyContext
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    running_strategy_state,
    sized_quote,
)

D = Decimal
SID = "LIVE-RESTART"
A, B = "5d41402a-bc4b-4a76-b971-9d911017c592", "7d793037-a076-4186-8e20-d4a2f0e6b1c9"
ROUTING = RoutingConfig(venue="VENUE-X", currency="USD")
SEED = 4242
TIMES = range(2, 14)
SCRIPT = {float(at): D("10") if at % 4 else D("-5") for at in TIMES}


class _BuysWhatIsQuoted(BaseStrategy):
    """Ten of whatever is quoted, resting below the market."""

    def on_quote(self, context: StrategyContext, event: QuoteReceived) -> Iterable[Intent]:
        terms = OrderTerms.limit(event.quote.bid - 1, TimeInForce.GTC)
        asset, at = event.quote.asset_id, event.quote.timestamp
        return (Intent(SID, asset, D("10"), terms=terms, timestamp=at),)


class _Names(PaperBroker):
    """The paper venue, naming one thing from the run's stream for a replacement too."""

    def replace_order(
        self,
        state: BrokerState,
        broker_order_id: str,
        new_quantity: Decimal,
        new_price: Decimal,
        timestamp: float,
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        state, _ = super().replace_order(state, broker_order_id, new_quantity, new_price, timestamp)
        event = Heartbeat(self._generate_id(), timestamp, state.broker_name)
        return replace(state, events=state.events.append(event)), (event,)


def _config(seed: int | None = SEED) -> RunConfig:
    return RunConfig(
        pipeline=replace(pipeline_config(SID), routing=ExecutionRouting.EXTERNAL),
        mode=ExecutionMode.LIVE,
        seed=seed,
        start_timestamp=1.0,
        compile_analytics=False,
    )


type Strategy = Callable[[], BaseStrategy]


def _scripted() -> BaseStrategy:
    return ScriptedStrategy(SID, A, dict(SCRIPT))


def _begun(strategy: Strategy, seed: int | None = SEED) -> LiveRunState:
    return LiveSession.initialize(
        _config(seed),
        running_strategy_state(SID, strategy()),
        BrokerEngine.initialize("VENUE-X", D("1000000"), "USD"),
        ROUTING,
    )


def _record(asset: str, at: float, price: Decimal) -> MarketRecord:
    return MarketRecord(f"R{at}", at, sized_quote(asset, at, price, D("1000")))


def _saved(state: LiveRunState) -> str:
    return serialize(capture(state))


def _restored(saved: str, strategy: Strategy) -> LiveRunState:
    objects = RuntimeObjects(FixedQuantitySizing(), ExecutionSimulator(), {SID: strategy()})
    return restore(from_primitives(deserialize(saved)), RunObjects(objects, ImmediateFill()))


def _stepped(state: LiveRunState, venue: PaperBroker, at: int) -> LiveRunState:
    """One record, and the fills the paper venue made of what the last one sent."""

    booked = {str(report.execution_id) for report in state.run.pipeline.execution.history}
    fills = tuple(e for e in state.broker.executions.values() if e.execution_id not in booked)
    record = _record(A, float(at), D(100 + at))
    state, _ = LiveSession.advance(state, record, context_factory, venue, executions=fills)
    return state


def _names(state: LiveRunState) -> Counter[str]:
    """How many facts of the session and of its venue's mirror each identifier names."""

    run = state.run.pipeline
    counted: Counter[str] = Counter()
    counted.update(str(order.order_id.value) for order in run.oms.orders.orders())
    counted.update(str(event.event_id) for event in run.oms.events)
    counted.update(str(event.event_id) for event in run.market.events)
    counted.update(str(entry.transaction_id) for entry in run.portfolio.ledger.transactions)
    counted.update(str(fill.fill_id) for fill in run.fills)
    counted.update(event.event_id for event in state.broker.events)
    counted.update(key.removeprefix("EXEC-") for key in state.broker.executions)
    return counted


def _apart(left: str, right: str) -> str:
    """Where two payloads first differ; empty when they do not."""

    if left == right:
        return ""
    at = next((n for n, (a, b) in enumerate(zip(left, right, strict=False)) if a != b), -1)
    return f"at {at}: {left[at - 60 : at + 60]!r} / {right[at - 60 : at + 60]!r}"


# --------------------------------------------------------------------------- #
# V44-F48: what the adapter drew is in what the session saved
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("before", [0, 1, 5, 11])
def test_a_session_saved_between_any_two_records_continues_as_it_would_have(before: int) -> None:
    venue = PaperBroker(FREE)
    with id_scope(SEED):
        whole, _ = LiveSession.connect(_begun(_scripted), venue, 1.5)
        for taken, at in enumerate(TIMES):
            if taken == before:
                saved = _saved(whole)
            whole = _stepped(whole, venue, at)
            assert whole.run.pipeline.id_position == current_id_position()

    continued = _restored(saved, _scripted)
    with LiveSession.resume(continued):
        for at in list(TIMES)[before:]:
            continued = _stepped(continued, venue, at)

    assert _apart(_saved(continued), _saved(whole)) == ""
    names = _names(continued)
    assert len(names) > 100
    assert max(names.values()) == 1


def _child(parent: OMSOrder, quantity: str) -> ChildOrder:
    order_id = str(parent.order_id.value)
    return ChildOrder(
        child_id=f"{order_id}/1",
        parent_order_id=order_id,
        sequence=1,
        asset_id=parent.asset_id,
        side=parent.side,
        quantity=D(quantity),
        order_type=parent.order_type,
        limit_price=parent.limit_price,
        released_at=2.1,
        expires_at=None,
        strategy_id=SID,
        contributions=(),
        algorithm_id="by-hand",
    )


def _bid(state: LiveRunState, venue: PaperBroker, asset: str = A) -> tuple[LiveRunState, OMSOrder]:
    """``state`` a record later, with the order that record placed not yet sent."""

    record = _record(asset, 2.0, D("100"))
    state, _ = LiveSession.advance(state, record, context_factory, venue, route=False)
    (order,) = state.run.working_orders
    return state, order


def test_every_call_that_reaches_the_venue_leaves_the_run_where_its_stream_stands() -> None:
    venue = _Names(FREE)
    with id_scope(SEED):
        state = _begun(_BuysWhatIsQuoted)
        stood = [state.run.pipeline.id_position.draws]

        def followed(state: LiveRunState) -> LiveRunState:
            assert state.run.pipeline.id_position == current_id_position()
            stood.append(state.run.pipeline.id_position.draws)
            return state

        connected = followed(LiveSession.connect(state, venue, 1.5)[0])
        whole, order = _bid(connected, venue)
        whole, routed, _ = LiveSession.route_working_orders(whole, venue, 2.1)
        followed(whole)
        handle = routed[0].broker_order_id
        assert handle is not None

        in_pieces, order = _bid(connected, venue)
        in_pieces = LiveSession.hold(in_pieces, [str(order.order_id.value)])
        in_pieces, sent = LiveSession.route_child(
            in_pieces, venue, order, _child(order, "4"), 2.1, capability=None
        )
        assert sent.decision.routed
        followed(in_pieces)

        amend = ModifyRequest(handle, 1, D("3"), D("90"), 2.2)
        whole = followed(LiveSession.amend(whole, venue, amend)[0])
        whole = followed(LiveSession.cancel(whole, venue, CancelRequest(handle, 1, 2.3))[0])
        followed(LiveSession.disconnect(whole, venue, "close", 2.5)[0])

    assert stood == sorted(set(stood)), "every one of them drew a name"


def test_a_call_outside_the_sessions_scope_leaves_the_run_where_it_was() -> None:
    venue = PaperBroker(FREE)
    with id_scope(SEED):
        state = _begun(_scripted)
    position = state.run.pipeline.id_position

    outside, _ = LiveSession.connect(state, venue, 1.5)
    assert outside.run.pipeline.id_position == position
    with id_scope(99):
        elsewhere, _ = LiveSession.connect(state, venue, 1.5)
    assert elsewhere.run.pipeline.id_position == position
    # A scope opened again from the seed is behind the run, and moves it nowhere.
    with id_scope(SEED):
        again, _ = LiveSession.connect(state, venue, 1.5)
    assert again.run.pipeline.id_position == position


def test_a_session_begun_outside_its_scope_is_where_its_stream_stands_once_inside() -> None:
    venue = PaperBroker(FREE)
    state = _begun(_scripted)
    assert state.run.pipeline.id_position == IdStreamPosition()
    with id_scope(SEED):
        state, _ = LiveSession.connect(state, venue, 1.5)
        assert state.run.pipeline.id_position == current_id_position() == IdStreamPosition(SEED, 1)


# --------------------------------------------------------------------------- #
# V44-F49: a save older than the last order sent
# --------------------------------------------------------------------------- #


class _NamesNothing(PaperBroker):
    """An adapter whose events carry the venue's names, as a real one's do."""

    @staticmethod
    def _generate_id() -> str:
        with use_id_source(None):
            return PaperBroker._generate_id()


def _lost_an_order(seed: int | None) -> tuple[str, str]:
    """A session's last save, and the handle of the order for ten of A it sent after it."""

    venue = _NamesNothing(FREE)
    with id_scope(seed):
        state, _ = LiveSession.connect(_begun(_BuysWhatIsQuoted, seed), venue, 1.5)
        saved = _saved(state)
        state, step = LiveSession.advance(state, _record(A, 2.0, D("100")), context_factory, venue)
    (routed,) = step.routed
    assert routed.broker_order_id is not None
    return saved, routed.broker_order_id


def _restarted(saved: str, branch: str | None) -> tuple[LiveRunState, str]:
    """The session taken up from ``saved``, quoted B, and the handle its order for it went under."""

    state = _restored(saved, _BuysWhatIsQuoted)
    with LiveSession.resume(state, branch=branch):
        state, step = LiveSession.advance(
            state, _record(B, 2.5, D("7")), context_factory, _NamesNothing(FREE)
        )
    (routed,) = step.routed
    assert routed.broker_order_id is not None
    return state, routed.broker_order_id


def _fill(handle: str, asset: str, price: str) -> BrokerExecution:
    return BrokerExecution("VENUE-1", handle, asset, D("10"), D(price), D("0"), 2.6)


def test_the_fill_of_a_lost_order_is_not_booked_on_the_order_that_took_its_name() -> None:
    saved, lost = _lost_an_order(SEED)
    state, handle = _restarted(saved, None)
    assert handle == lost, "the stream continues from the save, so it names B's as it named A's"

    state, (settled,) = LiveSession.settle(state, (_fill(lost, A, "100"),))

    assert settled.decision.outcome is ExecutionOutcome.INVALID
    assert f"a fill of {A}, and order {lost} is for {B}" in settled.decision.reason
    assert settled.is_break and not settled.booked
    assert not state.run.pipeline.portfolio.positions
    assert state.open_breaks == (settled.decision,)


@pytest.mark.parametrize(
    ("seed", "branch"), [(SEED, "2026-12-26T09:14"), (None, None), (None, "2026-12-26T09:14")]
)
def test_a_restart_on_a_branch_or_without_a_seed_takes_nobodys_name(
    seed: int | None, branch: str | None
) -> None:
    saved, lost = _lost_an_order(seed)
    state, handle = _restarted(saved, branch)
    assert handle != lost

    state, settled = LiveSession.settle(
        state, (_fill(lost, A, "100"), replace(_fill(handle, B, "7"), execution_id="VENUE-2"))
    )

    # The venue's fill of an order this session does not know of is a break; its own is booked.
    outcomes = [each.decision.outcome for each in settled]
    assert outcomes == [ExecutionOutcome.UNKNOWN_ORDER, ExecutionOutcome.APPLIED]
    assert [each.booked for each in settled] == [False, True]
    assert set(state.run.pipeline.portfolio.positions) == {B}


def test_two_restarts_of_one_save_are_told_apart_by_their_names() -> None:
    saved, _ = _lost_an_order(SEED)
    handles = [_restarted(saved, name)[1] for name in ("first", "second", "first")]

    assert handles[0] == handles[2] != handles[1]


def test_a_session_restarted_on_a_branch_is_saved_and_taken_up_on_it() -> None:
    saved, _ = _lost_an_order(SEED)
    state, handle = _restarted(saved, "2026-12-26T09:14")
    position = state.run.pipeline.id_position
    assert [(branch.name, branch.draws > 0) for branch in position.branches] == [
        ("2026-12-26T09:14", True)
    ]

    again = _restored(_saved(state), _BuysWhatIsQuoted)
    assert again.run.pipeline.id_position == position
    assert _apart(_saved(again), _saved(state)) == ""
    with LiveSession.resume(again):
        assert current_id_position() == position
    with LiveSession.resume(again, branch="2026-12-27T08:00"):
        assert current_id_position() == position.branched("2026-12-27T08:00")
    assert again.mapping.oms_id_for(handle) is not None


def test_a_session_saved_before_it_sends_has_no_order_to_lose() -> None:
    """Saved between the decision and the venue, a restart sends the same order, not another."""

    venue = _NamesNothing(FREE)
    with id_scope(SEED):
        state, _ = LiveSession.connect(_begun(_BuysWhatIsQuoted), venue, 1.5)
        state, order = _bid(state, venue)
        saved = _saved(state)
        state, (sent,), _ = LiveSession.route_working_orders(state, venue, 2.0)

    again = _restored(saved, _BuysWhatIsQuoted)
    with LiveSession.resume(again):
        again, (resent,), _ = LiveSession.route_working_orders(again, venue, 2.1)
        # What the venue made of the first submission is the order's own.
        again, (settled,) = LiveSession.settle(again, (_fill(str(sent.broker_order_id), A, "99"),))

    assert resent.broker_order_id == sent.broker_order_id == f"ALB-{order.order_id.value}"
    assert settled.booked
    assert again.run.pipeline.portfolio.positions[A].quantity == D("10")
