"""A session's venue is told what an order says, and acts on it as a backtest does (ADR-0140).

What a strategy may say of an order is its kind, its prices, how long it lasts and until when,
where it goes, what it is an alternative to, and how it is worked. Until v4.5 a session sent the
first two, and how long; of the rest, what it was an alternative to. So a bid good until three
o'clock reached its venue with no time on it, and worked all night (V45-F108). One that named a
venue went with no name (V45-F110). One that named its algorithm was refused (V45-F111). And an
amendment that moved nothing but an order's end was passed over, in a backtest too (V45-F109).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.broker.broker import BrokerEngine
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import VenueEvent
from alphalab.broker.snapshot import capture as capture_broker
from alphalab.broker.snapshot import from_primitives as broker_from_primitives
from alphalab.broker.snapshot import restore as restore_broker
from alphalab.common.order_terms import OrderTerms, OrderType, TimeInForce
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.core.order_request import OrderRequest
from alphalab.execution.algorithms import (
    AlgorithmState,
    AlgorithmTerms,
    record_child_execution,
    release_children,
    start_algorithm,
)
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.broker_routing import RoutingConfig, broker_order_id_for
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives
from alphalab.runtime.live_snapshot import restore as restore_session
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import AmendRefused, Intent, IntentKind
from tests.integration import test_an_order_says_how_it_is_worked as named
from tests.integration.families import SID
from tests.integration.harness import context_factory
from tests.integration.test_a_session_hears_its_venue import (
    SHARE,
    Street,
    Tells,
    config,
    opened,
    runtime,
    saved,
    seen,
    shown,
    trade,
)
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
DAY, GTC, GTD = TimeInForce.DAY, TimeInForce.GTC, TimeInForce.GTD
type Said = Mapping[float, tuple[Intent, ...]]


def bid(units: int = 5, limit: str = "99", until: float | None = 5.0, **more: Any) -> Intent:
    """A bid for the share, good until an instant, or until it is withdrawn."""

    lasts = GTC if until is None else GTD
    terms = replace(OrderTerms.limit(D(limit), lasts, expire_at=until), **more)
    return Intent("S", SHARE.asset_id, D(units), terms=terms)


class Says(Tells):
    """Asks for what is written beside each quote's instant, and keeps why it was refused."""

    def __init__(self, said: Said) -> None:
        super().__init__("S")
        self.said, self.why = said, list[str]()

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SHARE.asset_id:
            return ()
        at = event.quote.timestamp
        return tuple(replace(each, timestamp=at) for each in self.said.get(at, ()))

    def told(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.why.append(event.reason)
        return ()


class Keeps(Street):
    """A venue that keeps to what it is told: an order's end, when it has one."""

    def expired(self, state: LiveRunState, at: float) -> list[VenueEvent]:
        return [
            VenueEvent(Kind.ORDER_EXPIRED, at, handle)
            for handle, order in state.broker.orders.items()
            if not order.is_terminal and order.expire_at is not None and at >= order.expire_at
        ]


def lived(said: Said, until: float = 8.0, mid: str = "100") -> tuple[LiveRunState, Keeps, Says]:
    strategy, venue = Says(said), Keeps()
    state = opened((strategy,), venue)
    at = 2.0
    while at < until:
        reports = [*venue.since(), *venue.expired(state, at)]
        state, _ = seen(state, venue, at, mid, reports)
        at += 1.0
    return state, venue, strategy


def backtested(said: Said, mids: Iterable[str] = ("100",) * 6) -> tuple[RunState, Says]:
    strategy = Says(said)
    data = [shown(SHARE, 2.0 + n, mid) for n, mid in enumerate(mids)]
    run = BacktestEngine.run(
        config(["S"], ExecutionRouting.SIMULATED), MarketDataset.of("DS", data),
        runtime((strategy,)), context_factory,
    ).run  # fmt: skip
    return run, strategy


# --------------------------------------------------------------------------- #
# What a venue is told
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("terms", "lasts", "until", "where"),
    [
        (OrderTerms.limit(D(99), GTD, expire_at=5.0), GTD, 5.0, ""),
        (OrderTerms.limit(D(99), DAY, expire_at=6.5), DAY, 6.5, ""),
        (replace(OrderTerms.limit(D(99), GTC), venue="XNYS"), GTC, None, "XNYS"),
        (OrderTerms.limit(D(99), DAY), DAY, None, ""),
    ],
    ids=["until an instant", "a day that closes early", "at a venue", "neither"],
)
def test_it_is_told_when_an_order_ends_and_where_it_goes(
    terms: OrderTerms, lasts: TimeInForce, until: float | None, where: str
) -> None:
    state, _, _ = lived({2.0: (Intent("S", SHARE.asset_id, D(5), terms=terms),)}, until=3.0)
    (sent,) = state.broker.orders.values()
    assert (sent.tif, sent.expire_at, sent.venue) == (lasts, until, where)


def test_an_order_ends_at_its_venue_when_its_backtest_ended_it() -> None:
    """It worked on until the venue's own day was over, whatever its strategy had said."""

    state, _, strategy = lived({2.0: (bid(until=5.0),)})
    run, tester = backtested({2.0: (bid(until=5.0),)})
    for book in (state.run, run):
        (order,) = book.pipeline.oms.orders.orders()
        assert (order.status.name, order.updated_at) == ("EXPIRED", 5.0)
    assert [h[0] for h in strategy.heard if h[3] == "expired"] == [5.0]
    assert [h[0] for h in tester.heard if h[3] == "expired"] == [5.0]


def test_a_session_saved_with_one_keeps_what_its_venue_was_told() -> None:
    state, _, _ = lived({2.0: (bid(venue="XNYS"),)}, until=3.0)
    mirror = deserialize(serialize(capture_broker(state.broker, state.mapping)))
    assert mirror["schema_version"] == 4
    (order,) = mirror["orders"]
    assert (order["expire_at"], order["venue"]) == (5.0, "XNYS")
    back, _, _ = restore_broker(broker_from_primitives(mirror))
    assert dict(back.orders) == dict(state.broker.orders)

    for version in (1, 2, 3):
        with pytest.raises(StateDecodeError):
            broker_from_primitives({**mirror, "schema_version": version})
    for field, wrong in (("venue", ""), ("venue", 7), ("expire_at", "soon")):
        damaged = {**mirror, "orders": [{**order, field: wrong}]}
        with pytest.raises(Exception, match=field):
            broker_from_primitives(damaged)
    # And one that says neither is written as it always was.
    plain, _, _ = lived({2.0: (bid(until=None),)}, until=3.0)
    written = deserialize(serialize(capture_broker(plain.broker)))
    assert written["schema_version"] == 2
    assert not {"expire_at", "venue"} & set(written["orders"][0])


def test_an_order_named_for_a_venue_is_sent_by_name_after_a_restart() -> None:
    """Saved with the line down and the order unsent: what it is to be told is in the run."""

    said: Said = {2.0: (bid(venue="XNYS"),)}
    strategy, venue = Says(said), Keeps()
    state = opened((strategy,), venue)
    state, _ = LiveSession.disconnect(state, venue, "line", 1.9)
    state, _ = seen(state, venue, 2.0, "100")
    assert not venue.sent
    back, _ = saved(state, lambda: (Says(said),))
    back, _ = LiveSession.connect(back, venue, 2.5)
    back, _, _ = LiveSession.route_working_orders(back, venue, 2.6)
    (sent,) = back.broker.orders.values()
    assert (sent.venue, sent.expire_at) == ("XNYS", 5.0)


# --------------------------------------------------------------------------- #
# An amendment reads every term
# --------------------------------------------------------------------------- #


def moved(units: int, until: float | None, limit: str = "99") -> Intent:
    return replace(bid(units, limit, until), kind=IntentKind.AMEND)


@pytest.mark.parametrize(
    ("amended", "left"),
    [
        (moved(5, 7.0), [("CANCELLED", 5, 5.0), ("EXPIRED", 5, 7.0)]),
        (moved(3, 7.0), [("CANCELLED", 5, 5.0), ("EXPIRED", 3, 7.0)]),
        (moved(5, 4.0), [("CANCELLED", 5, 5.0), ("EXPIRED", 5, 4.0)]),
        # What moves no end is what it was: nothing to change, or made less in its place.
        (moved(5, 5.0), [("EXPIRED", 5, 5.0)]),
        (moved(3, 5.0), [("EXPIRED", 3, 5.0)]),
    ],
)
def test_an_amendment_moves_an_orders_end(amended: Intent, left: list[tuple[Any, ...]]) -> None:
    run, strategy = backtested({2.0: (bid(until=5.0),), 3.0: (amended,)}, ("100",) * 8)
    orders = run.pipeline.oms.orders.orders()
    assert [(o.status.name, int(o.quantity), o.expire_at) for o in orders] == left
    assert not strategy.why


def test_a_day_order_amended_without_a_word_of_its_end_keeps_it() -> None:
    first = Intent("S", SHARE.asset_id, D(5), terms=OrderTerms.limit(D(99), DAY, expire_at=6.0))
    less = replace(first, target=D(3), terms=OrderTerms.limit(D(99), DAY), kind=IntentKind.AMEND)
    run, _ = backtested({2.0: (first,), 3.0: (less,)}, ("100",) * 8)
    (order,) = run.pipeline.oms.orders.orders()
    assert (order.status.name, int(order.quantity), order.expire_at) == ("EXPIRED", 3, 6.0)


@pytest.mark.parametrize("limit", ["99", "98"])
def test_a_venue_is_not_asked_for_another_end_and_the_strategy_is_told(limit: str) -> None:
    state, venue, strategy = lived({2.0: (bid(until=9.0),), 3.0: (moved(5, 7.0, limit),)}, 5.0)
    assert [what for what, _ in venue.sent] == ["submit"]
    (refused,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, AmendRefused)]
    assert "not for another stop or another end; cancel it and place one" in refused.reason
    assert any("another end" in why for why in strategy.why)


# --------------------------------------------------------------------------- #
# An order that says how it is worked
# --------------------------------------------------------------------------- #

WORKED = {SID: {2.0: (named.asks(12, named.worked("patient")),),
                3.0: (named.asks(5),),
                6.0: (named.asks(6, named.worked("brisk")),)}}  # fmt: skip
ASSIGNED = dict(named.NAMED.by_name)


def _session_of(inputs: Inputs, works: Iterable[str]) -> RunConfig:
    made = inputs.config
    pipeline = replace(
        made.pipeline, routing=ExecutionRouting.EXTERNAL, host_algorithms=frozenset(works)
    )
    return replace(made, mode=ExecutionMode.LIVE, seed=None, pipeline=pipeline)


class Desk:
    """Whoever runs the session: works what names an algorithm, by AlphaLab's own."""

    def __init__(self) -> None:
        self.working: dict[str, AlgorithmState] = {}

    def turn(self, state: LiveRunState, venue: Any, at: float) -> LiveRunState:
        for parent in state.held_orders:
            name = str(parent.order_id.value)
            if name not in self.working:
                self.working[name] = self.begun(parent)
            self.working[name], children = release_children(self.working[name], at)
            for child in children:
                state, sent = LiveSession.route_child(
                    state, venue, parent, child, at, capability=None
                )
                assert sent.decision.routed, sent.decision.reason
        return state

    def begun(self, parent: OMSOrder) -> AlgorithmState:
        by = ASSIGNED[parent.metadata["algorithm"]]
        start = parent.created_at
        request = OrderRequest(
            str(parent.order_id.value), parent.strategy_id, parent.asset_id, parent.side,
            parent.quantity, D(parent.metadata["reference_price"]), start,
        )  # fmt: skip
        terms = AlgorithmTerms(
            start, start + by.window_seconds, by.quantity_increment, OrderType.MARKET, None
        )
        return start_algorithm(request, by.algorithm, terms)


def worked_live(restarts: bool = False) -> tuple[LiveRunState, Street]:
    """The session: its venue fills what it holds of an asset at the asset's next quote."""

    inputs = named.inputs(WORKED)
    config = _session_of(inputs, ASSIGNED)
    venue, desk = Street(), Desk()
    state = LiveSession.initialize(
        config, inputs.strategies(), BrokerEngine.initialize("STREET", D(10**7), "USD"),
        RoutingConfig(venue="STREET", currency="USD"),
    )  # fmt: skip
    state, _ = LiveSession.connect(state, venue, 1.5)
    for n, record in enumerate(inputs.dataset.records):
        quote, at = record.payload, record.timestamp
        assert isinstance(quote, Quote)
        reports = []
        for handle, order in state.broker.orders.items():
            if order.symbol == quote.asset_id and not order.is_terminal:
                fill = BrokerExecution(
                    f"X{n}-{handle}", handle, order.symbol, order.remaining_quantity,
                    (quote.bid + quote.ask) / 2, D(0), at,
                )  # fmt: skip
                reports.append(VenueEvent(Kind.ORDER_FILLED, at, handle, execution=fill))
                parent = state.children.parent_of(handle)
                if parent is not None:
                    child = f"{parent}/{handle.rpartition('.')[2]}"
                    desk.working[parent] = record_child_execution(
                        desk.working[parent], child, fill.execution_id, fill.fill_quantity, at
                    )
        state, step = LiveSession.advance(
            state, MarketRecord("DS", at, quote), inputs.contexts, venue, reports=reports
        )
        assert not step.breaks and not any(each.is_break for each in step.heard)
        if restarts:  # the desk's own book of its algorithms is the desk's to keep
            state = restore_session(
                from_primitives(deserialize(serialize(capture(state)))), inputs.objects()
            )
        state = desk.turn(state, venue, at)
    return state, venue


def _traded(run: RunState) -> dict[tuple[float, int], tuple[str, int]]:
    """Each order of the run, by when it was asked for and its size: what became of it."""

    return {
        (o.created_at, int(o.quantity)): (o.status.name, int(o.filled_quantity))
        for o in run.pipeline.oms.orders.orders()
    }


@pytest.mark.parametrize("restarts", [False, True], ids=["in one go", "restarted at every quote"])
def test_a_session_works_an_order_by_the_algorithm_it_names_as_its_backtest_did(
    restarts: bool,
) -> None:
    state, venue = worked_live(restarts)
    backtest = named.inputs(WORKED).uninterrupted().run
    assert _traded(state.run) == _traded(backtest)
    assert all(status == "FILLED" for status, _ in _traded(backtest).values())
    ours, theirs = state.run.pipeline.portfolio, backtest.pipeline.portfolio
    assert ours.positions[named.SHARE.asset_id].quantity == 23
    assert ours.cash.balances == theirs.cash.balances
    # One order went whole, and the other two in four children and in two.
    handles = [handle for what, handle in venue.sent if what == "submit"]
    assert sum("." not in handle for handle in handles) == 1
    children = sorted(handle.rpartition(".")[2] for handle in handles if "." in handle)
    assert children == ["1", "1", "2", "2", "3", "4"]


def test_one_that_names_an_algorithm_is_never_sent_whole() -> None:
    inputs = named.inputs(WORKED)
    state, venue = _begun(inputs, ASSIGNED)
    state, _ = LiveSession.advance(state, inputs.dataset.records[1], inputs.contexts, venue)
    (parent,) = state.held_orders
    assert parent.metadata["algorithm"] == "patient" and not venue.sent
    assert state.unrouted_orders == () and not state.held, "nobody had to hold it"
    state, routed, _ = LiveSession.route_working_orders(state, venue, 2.5)
    assert not routed and not venue.sent


def _begun(inputs: Any, works: Iterable[str]) -> tuple[LiveRunState, Street]:
    venue = Street()
    state = LiveSession.initialize(
        _session_of(inputs, works), inputs.strategies(),
        BrokerEngine.initialize("STREET", D(10**7), "USD"),
        RoutingConfig(venue="STREET", currency="USD"),
    )  # fmt: skip
    return LiveSession.connect(state, venue, 1.5)[0], venue


@pytest.mark.parametrize(
    ("terms", "works", "why"),
    [
        (named.worked("patient"), (), "has not said that they work orders by"),
        (named.worked("patient"), ("brisk",), "has not said that they work orders by"),
        (named.worked("patient", OrderTerms.stop(D(99), GTC)), ("patient",), "MARKET or LIMIT"),
        (named.worked("patient", replace(OrderTerms(), time_in_force=TimeInForce.IOC)),
         ("patient",), "one attempt"),
    ],
)  # fmt: skip
def test_one_its_host_does_not_work_is_refused_and_told(
    terms: OrderTerms, works: tuple[str, ...], why: str
) -> None:
    inputs = named.inputs({SID: {2.0: (named.asks(12, terms),)}})
    state, venue = _begun(inputs, works)
    for record in inputs.dataset.records[:3]:
        state, _ = LiveSession.advance(state, record, inputs.contexts, venue)
    (strategy,) = [each.instance for each in state.run.pipeline.strategy.strategies.values()]
    ((status, reason),) = strategy.refused  # type: ignore[attr-defined]
    assert status == "rejected" and why in reason
    assert not venue.sent and not state.run.working_orders


def test_what_its_host_works_orders_by_is_a_set_of_names() -> None:
    made = config(["S"], ExecutionRouting.EXTERNAL).pipeline
    for wrong in ({"patient"}, frozenset({""}), frozenset({7}), ("patient",)):
        with pytest.raises(RuntimeValidationError, match="host_algorithms is a frozenset of names"):
            replace(made, host_algorithms=wrong)  # type: ignore[arg-type]


def test_the_handle_of_an_order_is_what_it_was() -> None:
    state, _, _ = lived({2.0: (bid(),)}, until=3.0)
    (order,) = state.run.working_orders
    assert set(state.broker.orders) == {broker_order_id_for(order)}
    state, _ = LiveSession.apply_venue_events(state, [trade(order, "X", "5", "99", 3.0)])
    assert not state.run.working_orders
