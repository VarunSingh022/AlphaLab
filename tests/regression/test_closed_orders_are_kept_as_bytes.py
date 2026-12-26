"""A bounded run that keeps its closed orders as bytes is the run it was (HIS-037.243, ADR-0089).

A run keeps every order it ever placed and every report it ever booked, whatever
its retention: a report may arrive for any of them, late or twice, and is judged
against what the run holds. Since v4.4 a run that bounds its histories keeps the
closed ones as bytes. What that may change is how much room they take, and
nothing else, so every test here drives one scenario twice -- packing whenever it
can, and never -- and holds the two to one another: each state, each answer a
venue gets, each saved text, each refusal.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import fields, replace
from decimal import Decimal
from functools import cache
from typing import Any
from uuid import UUID

import pytest

from alphalab.broker.broker import BrokerEngine
from alphalab.broker.events import BrokerEvent
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import VenueEvent, apply_venue_event
from alphalab.broker.order import BrokerOrder
from alphalab.broker.reconciliation import ExecutionOutcome
from alphalab.broker.requests import CancelRequest, ModifyRequest, RequestOutcome
from alphalab.broker.state import BrokerState
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.common.packed import packed_count
from alphalab.common.persistent_map import PersistentMap
from alphalab.core.enums import OrderStatus, OrderType
from alphalab.core.lifecycle import ExecutionEventKind
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import LiquidityCappedFill
from alphalab.execution.report import ExecutionReport
from alphalab.market.record import MarketRecord
from alphalab.oms import packing as oms_packing
from alphalab.oms.exceptions import InvalidTransitionError
from alphalab.oms.order import Order
from alphalab.persistence import deserialize, serialize
from alphalab.runtime import live, live_snapshot, run_snapshot
from alphalab.runtime._pipeline import packing
from alphalab.runtime.checkpoint import (
    CheckpointMark,
    checkpoint,
    read_checkpoints,
    restore_checkpoints,
)
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineState,
)
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from tests.integration.harness import (
    backtest_config,
    context_factory,
    running_strategy_state,
    sized_quote,
)
from tests.integration.test_live_requests_and_children import (
    _ASSET,
    _ROUTING,
    _STRATEGY,
    _child,
    _Venue,
)
from tests.integration.test_live_requests_and_children import _config as _live_config

NEVER = 10**9
SEED = 20261224
ASSETS = tuple(str(UUID(int=0xA0 + index, version=4)) for index in range(3))
STRATEGIES = ("BUSY-1", "BUSY-2")
RECORDS = 260
BOUNDED = RetentionPolicy(market_history=8, steps=8, audit_events=8, results=8)


@contextmanager
def _packing(after: int) -> Iterator[None]:
    """Runs here pack their closed orders once ``after`` wait, however few."""

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(packing, "_PACK_AFTER", after)
        patch.setattr(oms_packing, "_INDEXED", 0)
        patch.setattr(live, "_PACK_PART", 0)
        yield


# ---------------------------------------------------------------------------
# A simulated run
# ---------------------------------------------------------------------------


class _Busy(BaseStrategy):
    """Orders of every kind in every asset, some resting, some withdrawn: a rule of the instant."""

    def __init__(self, strategy_id: str) -> None:
        self.strategy_id = strategy_id

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        quote = event.quote
        at, asset, price = quote.timestamp, quote.asset_id, (quote.bid + quote.ask) / 2
        rng = random.Random(f"{self.strategy_id} at {at}")
        if rng.random() < 0.12:
            return (
                Intent(self.strategy_id, asset, Decimal(0), timestamp=at, kind=IntentKind.CANCEL),
            )
        terms = rng.choice(
            (
                MARKET,
                OrderTerms(OrderType.LIMIT, limit_price=price),
                OrderTerms(
                    OrderType.LIMIT,
                    limit_price=price - 2,
                    time_in_force=TimeInForce.GTD,
                    expire_at=at + 25,
                ),
                OrderTerms(OrderType.LIMIT, limit_price=price - 1, time_in_force=TimeInForce.GTC),
                OrderTerms(OrderType.STOP, stop_price=price + 3, time_in_force=TimeInForce.GTC),
                OrderTerms(OrderType.LIMIT, limit_price=price, time_in_force=TimeInForce.IOC),
            )
        )
        size = Decimal(rng.choice((-7, -3, 2, 5, 11)))
        return (Intent(self.strategy_id, asset, size, terms=terms, timestamp=at),)


def _runtime() -> StrategyRuntimeState:
    running = {
        name: running_strategy_state(name, _Busy(name)).strategies[name] for name in STRATEGIES
    }
    state = create_runtime()
    for name in STRATEGIES:
        state = register_strategy(state, name, _Busy(name))
    return replace(state, strategies=running)


def _config(retention: RetentionPolicy = BOUNDED) -> RunConfig:
    config = backtest_config(
        STRATEGIES[0],
        seed=SEED,
        fill_policy=LiquidityCappedFill(Decimal("0.5")),
        compile_analytics=False,
    )
    pipeline = config.pipeline
    budgets = dict.fromkeys(STRATEGIES, pipeline.starting_cash / 2)
    return replace(
        config,
        pipeline=replace(
            pipeline,
            retention=retention,
            budget=replace(pipeline.budget, strategy_budgets=budgets),
        ),
    )


def _objects() -> RunObjects:
    pipeline = _config().pipeline
    return RunObjects(
        RuntimeObjects(
            sizing_model=pipeline.sizing_model,
            simulator=pipeline.simulator,
            strategies={name: _Busy(name) for name in STRATEGIES},
        ),
        _config().fill_policy,
    )


def _record(index: int) -> MarketRecord:
    at = 2.0 + index
    price = Decimal(100 + index * 5 % 13)
    quote = sized_quote(ASSETS[index % 3], at, price, Decimal(12))
    return MarketRecord(f"REC-{index}", at, quote)


def _continued(state: RunState, first: int, last: int) -> tuple[RunState, ...]:
    states = []
    for index in range(first, last):
        state, _ = RunEngine.advance(state, _record(index), context_factory)
        states.append(state)
    return tuple(states)


@cache
def _states(after: int, retention: RetentionPolicy = BOUNDED) -> tuple[RunState, ...]:
    """The run after every record, packing once ``after`` closed orders wait."""

    with _packing(after), id_scope(SEED):
        return _continued(RunEngine.initialize(_config(retention), _runtime()), 0, RECORDS)


def _bytes_in(state: ExecutionPipelineState) -> tuple[int, int, int]:
    return (
        packed_count(state.oms.orders._orders),
        packed_count(state.oms.completed_orders),
        packed_count(state.execution.reports),
    )


def _text(state: RunState) -> str:
    return serialize(run_snapshot.capture(state))


def _said(state: RunState) -> dict[str, Any]:
    """Everything of a run's state that a step computes from or a caller reads."""

    pipeline = state.pipeline
    return {
        item.name: getattr(pipeline, item.name)
        for item in fields(pipeline)
        # The strategies are live objects, each run's own.
        if item.name not in {"config", "strategy"}
    } | {"steps": state.steps, "skipped": state.skipped, "processed": state.processed}


def test_the_scenario_closes_orders_in_every_way_and_leaves_some_open() -> None:
    orders = _states(NEVER)[-1].pipeline.oms.orders.orders()
    ends = Counter(order.status for order in orders)

    assert {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.EXPIRED} <= set(ends)
    assert any(
        order.is_open and order.filled_quantity
        for state in _states(NEVER)[::20]
        for order in state.pipeline.oms.orders.open_orders()
    )
    assert any(
        order.status is OrderStatus.CANCELLED and order.filled_quantity > 0 for order in orders
    )
    assert sum(not order.is_open for order in orders) > 120
    # A working order stands before closed ones, whose place it keeps.
    first_open = next(place for place, order in enumerate(orders) if order.is_open)
    assert any(not order.is_open for order in orders[first_open:])


@pytest.mark.parametrize("after", [0, 9])
def test_every_state_of_a_run_is_what_it_is_without_packing(after: int) -> None:
    kept, packed = _states(NEVER), _states(after)

    for index, (plain, state) in enumerate(zip(kept, packed, strict=True)):
        assert _said(state) == _said(plain), f"record {index}"
    assert _bytes_in(kept[-1].pipeline) == (0, 0, 0)
    assert min(_bytes_in(packed[-1].pipeline)) > 300
    for index in (60, 170, RECORDS - 1):
        assert _text(packed[index]) == _text(kept[index]), f"record {index}"


@pytest.mark.parametrize("after", [0, 9])
def test_a_packed_order_book_answers_what_a_plain_one_does(after: int) -> None:
    plain, book = (_states(choice)[-1].pipeline.oms.orders for choice in (NEVER, after))

    assert list(book.orders()) == list(plain.orders())
    assert list(book.open_orders()) == list(plain.open_orders())
    assert book.open_orders()
    for asset in ASSETS:
        assert list(book.orders_for_asset(asset)) == list(plain.orders_for_asset(asset))
    for strategy in STRATEGIES:
        assert list(book.orders_for_strategy(strategy)) == list(plain.orders_for_strategy(strategy))
    for order in plain.orders():
        found = book.find(order.order_id)
        assert found == order
        assert repr(found) == repr(order)
        assert book.contains(order.order_id)
    assert repr(book) == repr(plain)


def test_a_run_that_keeps_its_histories_is_left_as_it_is() -> None:
    """Its orders are in its events too: packing them would hold them twice."""

    everything = _states(0, RetentionPolicy())[-1]
    assert _bytes_in(everything.pipeline) == (0, 0, 0)
    assert _said(everything)["oms"].orders == _said(_states(0)[-1])["oms"].orders


def test_a_run_holds_a_bounded_number_of_closed_orders_as_objects() -> None:
    """And a closed one, with its places in the indexes and its reports, in a few hundred bytes."""

    open_at_once = max(len(state.working_orders) for state in _states(9))
    a_record = 4  # the most orders one record places or closes
    for state in _states(9)[20:]:
        oms, held = state.pipeline.oms, state.pipeline.execution.reports
        closed = len(oms.completed_orders)
        assert closed - packed_count(oms.completed_orders) <= 9 + a_record
        assert len(held) - packed_count(held) <= 9 + a_record
        # As many wait again as were open when the book was packed last: what an
        # order that stays open costs to look at, over and over, is bounded so.
        assert closed - packed_count(oms.orders._orders) <= 9 + 2 * open_at_once + a_record
        # And no more identifiers wait in an index than orders do in the book.
        for index in (oms.orders._by_asset, oms.orders._by_strategy):
            for members in index.values():
                waiting = len(members) - packed_count(members)
                assert waiting <= 9 + 2 * open_at_once + a_record

    pipeline = _states(9)[-1].pipeline
    orders: Any = pipeline.oms.orders._orders
    reports: Any = pipeline.execution.reports
    completed: Any = pipeline.oms.completed_orders._members
    for entries, bound in ((orders, 130), (reports, 100), (completed, 24)):
        records = entries._share.records
        assert len(records.data) < bound * records.count


# -- a report that comes late, or again --------------------------------------


def _late_report(order: Order, number: int) -> ExecutionReport:
    return ExecutionReport(
        execution_id=str(UUID(int=0xFEED + number, version=4)),
        order_id=str(order.order_id.value),
        asset_id=order.asset_id,
        strategy_id=order.strategy_id,
        timestamp=999.0,
        fill_price=Decimal(101),
        fill_quantity=Decimal(1),
        commission=Decimal(0),
        slippage=Decimal(0),
        liquidity_flag="TAKER",
        venue="SIM",
        currency="USD",
        status=FillStatus.PARTIAL_FILL,
    )


def _answer(state: ExecutionPipelineState, order: Order, report: ExecutionReport) -> Any:
    """What applying ``report`` comes to: the state it leaves and what it booked, or the refusal."""

    held = state.oms.orders.find(order.order_id)
    with id_scope(1):
        try:
            after, fills, trades = ExecutionPipeline.apply_execution_report(state, held, report)
        except Exception as refused:
            return type(refused), str(refused)
    if after is state:
        return "unchanged", fills, trades
    return serialize((after.oms, after.execution, after.portfolio)), fills, trades


def test_a_report_for_a_closed_order_is_answered_as_it_was() -> None:
    """A repeat books nothing, and a new fill is refused by how the order ended: none is lost."""

    kept, packed = (_states(after)[-1].pipeline for after in (NEVER, 0))
    by_id = {str(order.order_id.value): order for order in kept.oms.orders.orders()}

    for report in kept.execution.reports.values():
        order = by_id[report.order_id]
        assert _answer(packed, order, report) == ("unchanged", (), ())

    refused: Counter[OrderStatus] = Counter()
    for number, order in enumerate(by_id.values()):
        if order.is_open:
            continue
        late = _late_report(order, number)
        answer = _answer(packed, order, late)
        assert answer == _answer(kept, order, late)
        assert answer == (
            InvalidTransitionError,
            f"Cannot partially fill order in status: {order.status.value}",
        )
        refused[order.status] += 1
    assert set(refused) == {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.EXPIRED}


# -- stopped, saved and continued --------------------------------------------


@pytest.mark.parametrize("stopped_at", [75, 180])
def test_a_run_restored_from_a_packed_one_continues_the_same(stopped_at: int) -> None:
    saved = _text(_states(0)[stopped_at - 1])
    for after in (0, NEVER):
        snapshot = run_snapshot.from_primitives(deserialize(saved))
        restored = run_snapshot.restore(snapshot, _objects())
        with _packing(after), RunEngine.resume(restored):
            last = _continued(restored, stopped_at, RECORDS)[-1]
        assert _text(last) == _text(_states(NEVER)[-1])


def test_a_chain_of_checkpoints_is_the_same_text_and_holds_the_same_run() -> None:
    places = (40, 41, 90, 160, 161, 230, RECORDS)
    chains = []
    for after in (NEVER, 9, 0):
        mark: CheckpointMark | None = None
        payloads = []
        for place in places:
            payload, mark = checkpoint(_states(after)[place - 1], mark)
            payloads.append(payload)
        chains.append(payloads)
    assert chains[0] == chains[1] == chains[2]

    # What a segment writes of the orders is what the run did since the last.
    for before, place, payload in zip(places, places[1:], chains[2][1:], strict=False):
        written = deserialize(payload)
        maps = written["maps"]
        assert not any(maps[name]["whole"] for name in maps)
        assert len(written["run"]["pipeline"]["oms"]["orders"]) <= 2 * (place - before) + 25

    assert serialize(read_checkpoints(chains[2])) == serialize(
        run_snapshot.capture(_states(NEVER)[-1])
    )
    restored = restore_checkpoints(chains[2], _objects())
    assert _text(restored) == _text(_states(NEVER)[-1])


def test_a_mark_lists_its_entries_and_one_built_from_them_serves() -> None:
    """What :class:`CheckpointMark` said it held in v3.13, it says."""

    state, later = _states(0)[99], _states(0)[139]
    plain, _ = _states(NEVER)[99], _states(NEVER)[139]
    _, mark = checkpoint(state)
    oms = plain.pipeline.oms
    assert mark.entries == {
        "oms.orders": tuple((order.order_id, order) for order in oms.orders.orders()),
        "oms.completed_orders": tuple((held, held) for held in oms.completed_orders),
        "execution.reports": tuple(plain.pipeline.execution.reports.items()),
    }
    assert mark.entries is mark.entries

    rebuilt = CheckpointMark(mark.sequence, mark.digest, mark.ends, mark.entries)
    assert rebuilt == mark
    assert checkpoint(later, rebuilt)[0] == checkpoint(later, mark)[0]
    # One that records none has the next segment write each map whole.
    bare = checkpoint(later, CheckpointMark(mark.sequence, mark.digest, mark.ends))[0]
    assert all(held["whole"] for held in deserialize(bare)["maps"].values())
    with pytest.raises(AttributeError, match="no attribute 'entry'"):
        _ = mark.entry  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# A live session with a venue that reports late, twice, in pieces and of others
# ---------------------------------------------------------------------------


class _Trades(BaseStrategy):
    """A market order at most instants, by the instant alone."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        size = Decimal(random.Random(f"live at {at}").choice((-6, -2, 0, 4, 8)))
        return (Intent(_STRATEGY, _ASSET, size, timestamp=at),) if size else ()


def _live_objects() -> RunObjects:
    config = _live_config()
    return RunObjects(
        RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={_STRATEGY: _Trades()},
        ),
        config.fill_policy,
    )


def _connected(venue: _Venue) -> LiveRunState:
    config = _live_config()
    state = LiveSession.initialize(
        replace(config, pipeline=replace(config.pipeline, retention=BOUNDED)),
        running_strategy_state(_STRATEGY, _Trades()),
        BrokerEngine.initialize("VENUE-X", Decimal(1_000_000), "USD"),
        _ROUTING,
    )
    return LiveSession.connect(state, venue, 1.5)[0]


def _live_record(index: int) -> MarketRecord:
    quote = sized_quote(_ASSET, 2.0 + index, Decimal(100 + index * 5 % 13), Decimal(1000))
    return MarketRecord(f"REC-{index}", quote.timestamp, quote)


def _tried(state: LiveRunState, action: Any) -> tuple[LiveRunState, Any]:
    """``action``'s state and what it said, or the state it was asked of and its refusal."""

    try:
        after, *said = action(state)
    except Exception as refused:
        return state, (type(refused).__name__, str(refused))
    return after, said


def _confirmed(state: LiveRunState, handle: str, at: float) -> tuple[LiveRunState, Any]:
    """The venue has cancelled ``handle``: the mirror hears of it, and then the run does."""

    event = VenueEvent(ExecutionEventKind.ORDER_CANCELLED, at, handle)
    mirror, decision = apply_venue_event(state.broker, event)
    state = replace(state, broker=mirror)
    order_id = state.mapping.oms_id_for(handle)
    for order in state.run.working_orders:
        if str(order.order_id.value) == order_id:
            pipeline = ExecutionPipeline.apply_terminal_outcome(
                state.run.pipeline, order, OrderStatus.CANCELLED, at
            )
            state = replace(state, run=replace(state.run, pipeline=pipeline))
    return state, decision


@cache
def _session(after: int, restarted_at: int | None = None) -> tuple[LiveRunState, tuple[Any, ...]]:
    """The session's last state, and everything it answered on the way."""

    rng = random.Random(SEED)
    said: list[Any] = []
    coming: list[BrokerExecution] = []
    delivered: list[BrokerExecution] = []
    attempts: Counter[str] = Counter()
    venue = _Venue()
    with _packing(after), id_scope(SEED):
        state = _connected(venue)
        for index in range(220):
            if index == restarted_at:
                saved = serialize(live_snapshot.capture(state))
                snapshot = live_snapshot.from_primitives(deserialize(saved))
                state = live_snapshot.restore(snapshot, _live_objects())
            at = 2.0 + index
            arriving = [item for item in coming if rng.random() < 0.6]
            coming = [item for item in coming if item not in arriving]
            if delivered and rng.random() < 0.5:
                again = rng.choice(delivered)
                arriving.append(again)
                if rng.random() < 0.5:
                    # Of an order that may be long over: another fill of it.
                    arriving.append(replace(again, execution_id=f"MORE-{index}"))
            if rng.random() < 0.1:
                arriving.append(
                    BrokerExecution(
                        f"OTHER-{index}", "not-ours", _ASSET, Decimal(1), Decimal(1), Decimal(0), at
                    )
                )
            record = _live_record(index)
            held = index % 9 == 4
            state, step = LiveSession.advance(
                state,
                record,
                context_factory,
                venue,
                executions=arriving,
                route=not held,
            )
            said.append((step.settled, step.routed, step.events))
            delivered += arriving
            sent = [routed.broker_order_id for routed in step.routed if routed.broker_order_id]
            if held:
                # An algorithm works this step's order, in two children.
                for parent in state.unrouted_orders:
                    state = LiveSession.hold(state, [str(parent.order_id.value)])
                    for part in (1, 2):
                        child = _child(parent, part, str(abs(parent.quantity) / 2))
                        state, routed = LiveSession.route_child(
                            state, venue, parent, child, at, capability=None
                        )
                        said.append(routed.decision)
                        if routed.order is not None:
                            sent.append(routed.order.broker_order_id)
            for handle in sent:
                quantity = state.broker.orders[handle].quantity
                price = record.payload.bid  # type: ignore[union-attr]
                coming += [
                    BrokerExecution(
                        f"{handle}/{part}", handle, _ASSET, quantity / 2, price, Decimal("0.01"), at
                    )
                    for part in (1, 2)
                ]
            handles = list(state.broker.orders)
            if handles and rng.random() < 0.5:
                handle = rng.choice(handles[-4:] if rng.random() < 0.5 else handles)
                attempts[handle] += rng.random() < 0.7
                number = max(attempts[handle], 1)
                request: CancelRequest | ModifyRequest
                if rng.random() < 0.6:
                    request = CancelRequest(handle, number, at)
                    state, answer = _tried(
                        state, lambda s, r=request: LiveSession.cancel(s, venue, r)
                    )
                    if rng.random() < 0.7:
                        state, confirmed = _tried(
                            state, lambda s, h=handle, t=at: _confirmed(s, h, t)
                        )
                        said.append(confirmed)
                else:
                    request = ModifyRequest(handle, number, Decimal(9), Decimal(101), at)
                    state, answer = _tried(
                        state, lambda s, r=request: LiveSession.amend(s, venue, r)
                    )
                said.append(answer)
    said.append(tuple(venue.sent))
    return state, tuple(said)


def _session_bytes(state: LiveRunState) -> dict[str, int]:
    return {
        "orders": packed_count(state.broker.orders),
        "executions": packed_count(state.broker.executions),
        "events": packed_count(state.broker.events),
        "to_broker": packed_count(state.mapping.to_broker),
        "to_oms": packed_count(state.mapping.to_oms),
        "breaks": packed_count(state.reconciliation.breaks),
        "duplicates": packed_count(state.reconciliation.duplicates),
        "routed": packed_count(state.routed),
        "settled": packed_count(state.settled),
        "to_parent": packed_count(state.children.to_parent),
        "by_parent": packed_count(state.children.by_parent),
        "issued": packed_count(state.requests.issued),
        "latest_cancel": packed_count(state.requests.latest_cancel),
        "latest_revision": packed_count(state.requests.latest_revision),
    }


def test_the_venue_of_the_scenario_is_as_unreliable_as_it_says() -> None:
    state, said = _session(NEVER)
    outcomes = Counter(item.decision.outcome for item in state.settled)

    assert {
        ExecutionOutcome.APPLIED,
        ExecutionOutcome.DUPLICATE,
        ExecutionOutcome.TERMINAL_ORDER,
        ExecutionOutcome.UNKNOWN_ORDER,
    } <= set(outcomes)
    asked = Counter(
        answer[0].outcome
        for answer in said
        if isinstance(answer, list) and answer and hasattr(answer[0], "send")
    )
    assert asked[RequestOutcome.NEW] > 10
    assert asked[RequestOutcome.DUPLICATE] > 3
    ends = Counter(order.status for order in state.broker.orders.values())
    assert ends[OrderStatus.FILLED] > 40
    assert ends[OrderStatus.CANCELLED] > 3
    assert len(state.children.by_parent) > 10


@pytest.mark.parametrize("after", [0, 9])
def test_a_live_session_answers_the_same_with_its_closed_orders_packed(after: int) -> None:
    (plain, expected), (state, said) = _session(NEVER), _session(after)

    for number, (heard, wanted) in enumerate(zip(said, expected, strict=True)):
        assert heard == wanted, f"answer {number}"
    for item in fields(LiveRunState):
        if item.name != "run":
            assert getattr(state, item.name) == getattr(plain, item.name), item.name
    assert _said(state.run) == _said(plain.run)
    assert serialize(live_snapshot.capture(state)) == serialize(live_snapshot.capture(plain))

    assert not any(_session_bytes(plain).values())
    held = _session_bytes(state)
    assert all(held.values()), held
    # Few of the venue's orders wait, and none was packed while it was still working:
    # one written over since would be kept as it is for good.
    assert held["orders"] > 150
    assert len(state.broker.orders) - held["orders"] < 15


def test_a_live_session_restarted_from_a_packed_one_answers_the_same() -> None:
    (plain, expected), (state, said) = _session(NEVER), _session(0, restarted_at=130)

    assert said == expected
    assert serialize(live_snapshot.capture(state)) == serialize(live_snapshot.capture(plain))


class _OwnContainers(_Venue):
    """An adapter that keeps its mirror in a dictionary and a list, rebuilt at every order."""

    def submit_order(
        self, state: BrokerState, order: BrokerOrder, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        usual = replace(
            state, orders=PersistentMap(state.orders), events=AppendOnlyLog(state.events)
        )
        after, events = super().submit_order(usual, order, timestamp)
        own: dict[str, Any] = {"orders": dict(after.orders), "events": list(after.events)}
        return replace(after, **own), events


def test_a_mirror_kept_in_containers_of_the_adapters_own_is_left_as_it_is() -> None:
    venue = _OwnContainers()
    with _packing(0), id_scope(SEED):
        state = _connected(venue)
        for index in range(30):
            state, _ = LiveSession.advance(state, _live_record(index), context_factory, venue)
            for order in state.run.working_orders:
                pipeline = ExecutionPipeline.apply_terminal_outcome(
                    state.run.pipeline, order, OrderStatus.REJECTED, 2.0 + index
                )
                state = replace(state, run=replace(state.run, pipeline=pipeline))
    kinds: tuple[type, type] = (type(state.broker.orders), type(state.broker.events))
    assert kinds == (dict, list)
    assert packed_count(state.routed) > 10
    assert packed_count(state.mapping.to_oms) > 10
