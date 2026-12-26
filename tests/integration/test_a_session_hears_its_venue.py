"""A strategy hears of its orders at a venue as it hears of them in a backtest (ADR-0098, V44-F60).

Until v4.4 a strategy in a live session was told that its order had been accepted, and
nothing after: not a fill, not a rejection, not a cancel. What a backtest had shown to work
through ``on_fill`` -- a stop behind each entry, one order cancelling the other, a new quote
after each trade -- never happened at a venue, and nothing said so.

The oracle is the backtest. The same strategies run under ``NEXT_EVENT`` and then in a live
session whose venue reports the fills the backtest made, each with the record it was made
at. They must hear the same, in the same order, send the same, and end with the same book.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule
from alphalab.broker.broker import BrokerEngine
from alphalab.broker.events import BrokerEvent
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import LifecycleOutcome, VenueEvent, apply_venue_event
from alphalab.broker.order import BrokerOrder
from alphalab.broker.paper import PaperBroker
from alphalab.broker.requests import CancelRequest, ModifyRequest
from alphalab.broker.state import BrokerState
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import MARKET, OrderTerms, OrderType, TimeInForce
from alphalab.core.enums import AssetType, OrderStatus
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.execution.algorithms import ChildOrder
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.broker_routing import (
    RoutingConfig,
    broker_order_id_for,
    child_broker_order_id,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession, LiveStep
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import (
    AmendRefused,
    CancelRefused,
    FillEvent,
    Intent,
    IntentKind,
    OrderEvent,
    TimerEvent,
)
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.supervisor import RuntimeSupervisor
from tests.integration import test_live_currencies as currencies
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import context_factory, pipeline_config, registry_of
from tests.regression import test_heterogeneous_inputs_on_every_driver as informed

D = Decimal
GTC = TimeInForce.GTC
SHARE = InstrumentRecord("SHRE", AssetType.EQUITY, "XNAS", "USD")
OTHER = InstrumentRecord("OTHR", AssetType.EQUITY, "XNAS", "USD")
ABROAD = InstrumentRecord("ABRD", AssetType.EQUITY, "XETR", "EUR")
CASH = D(1_000_000)


def plain(amount: Decimal) -> str:
    return f"{amount.normalize():f}"


def shown(record: InstrumentRecord, at: float, mid: str | Decimal) -> Quote:
    half = D("0.05")
    return Quote(
        record.asset_id, at, D(mid) - half, D(mid) + half, D(10_000), D(10_000), "X", "USD"
    )


# --------------------------------------------------------------------------- #
# Strategies that live on what they are told
# --------------------------------------------------------------------------- #


class Tells(BaseStrategy):
    """Keeps what it hears: when, of which order, and what."""

    def __init__(self, sid: str) -> None:
        self.sid = sid
        self.heard: list[tuple[Any, ...]] = []

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        held = context.portfolio.quantity(event.instrument)
        assert event.attributed_quantity is not None
        said = [event.attributed_quantity, event.fill_price, held]
        self.heard.append((event.timestamp, event.order_id, "fill", *map(plain, said)))
        return tuple(self.filled(context, event))

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        done = "" if event.filled_quantity is None else plain(event.filled_quantity)
        self.heard.append((event.timestamp, event.order_id, "order", event.status, done))
        return tuple(self.told(context, event))

    def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        return ()

    def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        return ()

    def asks(self, units: int, at: float, terms: OrderTerms = MARKET) -> Intent:
        return Intent(self.sid, SHARE.asset_id, D(units), timestamp=at, terms=terms)

    def withdraws(self, at: float) -> Intent:
        return Intent(self.sid, SHARE.asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {"heard": [list(each) for each in self.heard]}

    def restore_state(self, payload: Any, version: int) -> None:
        self.heard = [tuple(each) for each in payload["heard"]]


class Bracket(Tells):
    """Buys, puts a target above and a stop below, and withdraws the one the other beat."""

    def __init__(self, sid: str = "S", *, every: int = 12) -> None:
        super().__init__(sid)
        self.every = every
        self.seen = 0
        self.entered = False

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SHARE.asset_id:
            return ()
        self.seen += 1
        if self.entered or self.seen % self.every != 1:
            return ()
        self.entered = True
        return (self.asks(10, event.quote.timestamp),)

    def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        at, held = event.timestamp, context.portfolio.quantity(event.instrument)
        if event.side == "buy" and held == 10:
            entry = event.fill_price
            yield self.asks(-10, at, OrderTerms.limit(entry + 2, GTC))
            yield self.asks(-10, at, OrderTerms.stop(entry - 2, GTC))
        elif event.side == "sell" and held == 0:
            self.entered = False
            yield self.withdraws(at)

    def capture_state(self) -> Any:
        return {**super().capture_state(), "seen": self.seen, "entered": self.entered}

    def restore_state(self, payload: Any, version: int) -> None:
        super().restore_state(payload, version)
        self.seen, self.entered = payload["seen"], payload["entered"]


class Quoter(Tells):
    """A bid and an offer either side of the market, both moved after every trade."""

    def __init__(self, sid: str = "S") -> None:
        super().__init__(sid)
        self.quoting = False

    def around(self, mid: Decimal, at: float) -> tuple[Intent, ...]:
        return (
            self.asks(5, at, OrderTerms.limit(mid - D("0.5"), GTC)),
            self.asks(-5, at, OrderTerms.limit(mid + D("0.5"), GTC)),
        )

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.quoting or event.quote.asset_id != SHARE.asset_id:
            return ()
        self.quoting = True
        return self.around((event.quote.bid + event.quote.ask) / 2, event.quote.timestamp)

    def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        quote = context.market.quote(event.instrument)
        assert quote is not None
        yield self.withdraws(event.timestamp)
        yield from self.around((quote.bid + quote.ask) / 2, event.timestamp)

    def capture_state(self) -> Any:
        return {**super().capture_state(), "quoting": self.quoting}

    def restore_state(self, payload: Any, version: int) -> None:
        super().restore_state(payload, version)
        self.quoting = payload["quoting"]


class Joins(Tells):
    """Buys ``units`` at each instant of ``when``, netted with whoever else does."""

    def __init__(self, sid: str, units: int, when: Sequence[float]) -> None:
        super().__init__(sid)
        self.units, self.when = units, tuple(when)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if event.quote.asset_id != SHARE.asset_id or at not in self.when:
            return ()
        return (self.asks(self.units, at),)


# --------------------------------------------------------------------------- #
# The two runs
# --------------------------------------------------------------------------- #


HEARS = frozenset({"quotes", "fills", "orders", "timers", "slices", "observations", "child_fills"})


def runtime(strategies: Sequence[Tells], hears: frozenset[str] = HEARS) -> Any:
    state = create_runtime()
    for strategy in strategies:
        state = register_strategy(state, strategy.sid, strategy)
        held = state.strategies[strategy.sid]
        held, _ = RuntimeSupervisor.configure(held, {}, 1.0)
        held, _ = RuntimeSupervisor.initialize(held, 1.1)
        held, _ = RuntimeSupervisor.subscribe(held, hears, 1.2)
        held, _ = RuntimeSupervisor.start(held, 1.3)
        state = replace(state, strategies={**state.strategies, strategy.sid: held})
    return state


def config(
    ids: Sequence[str],
    routing: ExecutionRouting,
    cash: Decimal = CASH,
    constraints: AllocationConstraints | None = None,
) -> RunConfig:
    base = pipeline_config(ids[0], starting_cash=cash)
    if constraints is not None:
        base = replace(base, allocation_constraints=constraints)
    budget = replace(
        base.budget,
        global_capital=CASH * 10,
        maximum_exposure=CASH * 10,
        strategy_budgets=dict.fromkeys(ids, CASH),
    )
    held = ExecutionRouting.EXTERNAL
    return RunConfig(
        pipeline=replace(
            base,
            instruments=registry_of(SHARE, OTHER),
            routing=routing,
            budget=budget,
            fill_timing=FillTiming.SAME_EVENT if routing is held else FillTiming.NEXT_EVENT,
        ),
        mode=ExecutionMode.LIVE if routing is held else ExecutionMode.BACKTEST,
        seed=60,
        start_timestamp=1.0,
        compile_analytics=False,
        fill_policy=ImmediateFill(),
    )


@dataclass
class Street(live._Venue):
    """A venue that answers later, with what it did since it was last asked."""

    waiting: list[VenueEvent] = field(default_factory=list)

    def __init__(self) -> None:
        super().__init__()
        self.waiting = []

    def cancel_order(
        self, state: BrokerState, broker_order_id: str, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        self.waiting.append(VenueEvent(Kind.ORDER_CANCELLED, timestamp, broker_order_id))
        return super().cancel_order(state, broker_order_id, timestamp)

    def replace_order(
        self,
        state: BrokerState,
        broker_order_id: str,
        new_quantity: Decimal,
        new_price: Decimal,
        timestamp: float,
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        self.waiting.append(
            VenueEvent(
                Kind.ORDER_REPLACED, timestamp, broker_order_id, quantity=new_quantity,
                price=new_price,
            )
        )  # fmt: skip
        return super().replace_order(state, broker_order_id, new_quantity, new_price, timestamp)

    def since(self) -> list[VenueEvent]:
        told, self.waiting = self.waiting, []
        return told


def trade(
    order: OMSOrder | BrokerOrder, name: str, units: Decimal | str, price: Decimal | str,
    at: float, fee: str = "0",
) -> VenueEvent:  # fmt: skip
    """A fill as an adapter normalizes it."""

    handle = order.broker_order_id if isinstance(order, BrokerOrder) else broker_order_id_for(order)
    asset = order.symbol if isinstance(order, BrokerOrder) else order.asset_id
    fill = BrokerExecution(name, handle, asset, D(units), D(price), D(fee), at)
    done = order.filled_quantity + D(units) == order.quantity
    kind = Kind.ORDER_FILLED if done else Kind.ORDER_PARTIALLY_FILLED
    return VenueEvent(kind, at, handle, execution=fill)


def opened(
    strategies: Sequence[Tells],
    venue: Any,
    cash: Decimal = CASH,
    settings: RunConfig | None = None,
    hears: frozenset[str] = HEARS,
) -> LiveRunState:
    ids = [each.sid for each in strategies]
    state = LiveSession.initialize(
        settings or config(ids, ExecutionRouting.EXTERNAL, cash),
        runtime(strategies, hears),
        BrokerEngine.initialize("STREET", cash, "USD"),
        RoutingConfig(venue="STREET", currency="USD"),
    )
    state, _ = LiveSession.connect(state, venue, 1.5)
    return state


def saved(state: LiveRunState, make: Callable[[], Sequence[Tells]]) -> tuple[Any, Sequence[Tells]]:
    """The session through text and back, its strategies built afresh."""

    strategies = make()
    objects = RunObjects(
        RuntimeObjects(
            state.run.pipeline.config.sizing_model,
            state.run.pipeline.config.simulator,
            {each.sid: each for each in strategies},
            state.run.pipeline.config.instruments,
        ),
        state.run.config.fill_policy,
    )
    payload = deserialize(serialize(capture(state)))
    restored = restore(from_primitives(payload), objects)
    assert serialize(capture(restored)) == serialize(capture(state))
    return restored, strategies


def named(run: RunState) -> dict[str, tuple[Any, ...]]:
    """Each order of the run by what it is: when it was sent, which way, and its terms."""

    return {
        str(o.order_id.value): (
            o.created_at, o.side.value, o.order_type.value, plain(o.quantity),
            *(None if p is None else plain(p) for p in (o.limit_price, o.stop_price)),
        )
        for o in run.pipeline.oms.orders.orders()
    }  # fmt: skip


#: What a run's fills were: of which order, for how much and at what, by their instant.
type Fills = dict[float, list[tuple[tuple[Any, ...], Decimal, Decimal]]]


def lived(
    make: Callable[[], Sequence[Tells]],
    data: Sequence[Quote],
    fills: Fills,
    *,
    restarts: bool = False,
    constraints: AllocationConstraints | None = None,
) -> tuple[LiveRunState, Sequence[Tells]]:
    """The session: each record, with what the venue did just before it."""

    strategies = make()
    settings = config(
        [each.sid for each in strategies], ExecutionRouting.EXTERNAL, constraints=constraints
    )
    with id_scope(60):
        venue = Street()
        state = opened(strategies, venue, settings=settings)
        for n, record in enumerate(data):
            orders = {what: name for name, what in named(state.run).items()}
            held = {str(o.order_id.value): o for o in state.run.pipeline.oms.orders.orders()}
            reports = [
                *venue.since(),
                *(
                    trade(held[orders[what]], f"X-{n}-{k}", units, price, record.timestamp)
                    for k, (what, units, price) in enumerate(fills.get(record.timestamp, ()))
                ),
            ]
            if restarts:
                state, _ = LiveSession.apply_venue_events(state, reports)
                state, strategies = saved(state, make)  # with news still to be told
                reports = []
            state, step = LiveSession.advance(
                state, MarketRecord("DS", record.timestamp, record), context_factory, venue,
                route=not restarts, reports=reports,
            )  # fmt: skip
            assert not step.breaks and not [each for each in step.heard if each.is_break]
            if restarts:
                state, strategies = saved(state, make)  # with orders and asks still to be sent
                state, _, _ = LiveSession.route_working_orders(state, venue, record.timestamp)
    return state, strategies


def backtested(
    make: Callable[[], Sequence[Tells]],
    data: Sequence[Quote],
    constraints: AllocationConstraints | None = None,
) -> tuple[RunState, Any]:
    strategies = make()
    settings = config(
        [each.sid for each in strategies], ExecutionRouting.SIMULATED, constraints=constraints
    )
    result = BacktestEngine.run(
        settings, MarketDataset.of("DS", list(data)), runtime(strategies), context_factory
    )
    assert result.run.strategy_failures == ()
    return result.run, strategies


def by_record(run: RunState) -> Fills:
    order = named(run)
    made: Fills = {}
    for report in run.pipeline.execution.history:
        made.setdefault(report.timestamp, []).append(
            (order[report.order_id], report.fill_quantity, report.fill_price)
        )
    return made


def news(strategy: Tells, run: RunState) -> list[tuple[Any, ...]]:
    """What it heard: every fill, and each new place an order came to, its own cancels aside.

    A simulated order still resting is spoken of at every record, and one the strategy
    withdrew is not; at a venue neither is so. Orders sent together are told of in the
    order they were sent, which reads what still stands: at a venue, the ones withdrawn.
    """

    order, kept = named(run), []
    stood: dict[str, Any] = {}
    for at, order_id, *said in strategy.heard:
        if said[0] == "order":
            if said[1] == "cancelled" or stood.get(order_id) == said:
                continue
            stood[order_id] = said
        # A request refused before it was an order has none to be known by.
        kept.append((at, order.get(order_id, (0.0, "refused")), *said))
    return sorted(kept, key=lambda each: each[:2])


def walk(seed: int, length: int = 160) -> list[Quote]:
    draw, mid, made = random.Random(seed), D(100), []
    for n in range(length):
        mid += D(draw.choice(("-0.6", "-0.3", "0", "0.3", "0.6")))
        made.append(shown(SHARE, 2.0 + n, mid))
    return made


FAMILIES: dict[str, Callable[[], Sequence[Tells]]] = {
    "bracket": lambda: (Bracket(),),
    "quoter": lambda: (Quoter(),),
    "netted": lambda: (
        Joins("A", 3, (4.0, 9.0)),
        Joins("B", 5, (4.0,)),
        Joins("C", -2, (4.0, 7.0)),
    ),
}


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_a_strategy_hears_at_a_venue_what_it_heard_in_the_backtest(family: str, seed: int) -> None:
    make, data = FAMILIES[family], walk(seed)
    run, tested = backtested(make, data)
    fills = by_record(run)
    assert sum(map(len, fills.values())) > (1 if family == "netted" else 8)

    state, live_ones = lived(make, data, fills)

    for was, now in zip(tested, live_ones, strict=True):
        assert news(now, state.run) == news(was, run) and news(now, state.run)
    book, held = state.run.pipeline.portfolio, run.pipeline.portfolio
    assert book.cash.balances == held.cash.balances
    assert {k: v.quantity for k, v in book.positions.items()} == {
        k: v.quantity for k, v in held.positions.items()
    }
    assert sorted(named(state.run).values()) == sorted(named(run).values())


@pytest.mark.parametrize("seed", range(4))
def test_what_allocation_declines_is_heard_of_at_a_venue_as_in_the_backtest(seed: int) -> None:
    """A long-only book takes one exit of a bracket and declines the other, which could leave
    it short; the strategy that believes it has both is the one that must know."""

    make, data = FAMILIES["bracket"], walk(seed)
    long_only = AllocationConstraints(allow_shorting=False)
    run, (tested,) = backtested(make, data, long_only)
    state, (live_one,) = lived(make, data, by_record(run), constraints=long_only)

    heard = news(tested, run)
    assert news(live_one, state.run) == heard
    entries = [each for each in heard if each[2] == "fill" and each[5] == "10"]
    refused = [each for each in heard if each[1] == (0.0, "refused")]
    assert entries and len(refused) in (len(entries), len(entries) - 1)


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_a_session_restarted_at_every_turn_tells_everything_once(family: str) -> None:
    """Saved with news still to tell, and again with orders and cancels still to send."""

    make, data = FAMILIES[family], walk(1, 60)
    run, _ = backtested(make, data)
    whole, heard = lived(make, data, by_record(run))
    parts, again = lived(make, data, by_record(run), restarts=True)

    assert [each.heard for each in again] == [each.heard for each in heard]
    assert parts.run.pipeline.portfolio.cash == whole.run.pipeline.portfolio.cash
    assert parts.run.pipeline.execution.untold == whole.run.pipeline.execution.untold
    assert parts.run.pipeline.execution.unsent == whole.run.pipeline.execution.unsent == ()


# --------------------------------------------------------------------------- #
# When it is told
# --------------------------------------------------------------------------- #


def at_work(
    strategy: Tells, *mids: str, cash: Decimal = CASH, settings: RunConfig | None = None
) -> tuple[LiveRunState, Street]:
    """A session a record in for each of ``mids``, from 2.0 on."""

    venue = Street()
    state = opened((strategy,), venue, cash, settings)
    for n, mid in enumerate(mids or ("100",)):
        state, _ = seen(state, venue, 2.0 + n, mid)
    return state, venue


def seen(
    state: LiveRunState, venue: Any, at: float, mid: str, reports: Iterable[VenueEvent] = (),
    **given: Any,
) -> tuple[LiveRunState, LiveStep]:  # fmt: skip
    record = MarketRecord("DS", at, shown(SHARE, at, mid))
    return LiveSession.advance(state, record, context_factory, venue, reports=reports, **given)


def only(state: LiveRunState) -> OMSOrder:
    (order,) = state.run.working_orders
    return order


def test_in_a_quiet_market_a_fill_is_acted_on_when_it_comes() -> None:
    """The stop behind an entry is at the venue with no price since, and is told once."""

    strategy = Bracket()
    state, venue = at_work(strategy)
    entry = only(state)
    state, (heard,) = LiveSession.apply_venue_events(state, [trade(entry, "X", "10", "100", 2.4)])
    assert heard.decision.outcome is LifecycleOutcome.APPLIED and heard.settled is not None
    assert heard.settled.booked and [each[2] for each in strategy.heard] == ["order"]

    state, routed, _ = LiveSession.deliver_order_news(state, venue, context_factory, 2.5)

    assert [each.routed for each in routed] == [True, True]
    assert [each[2:] for each in strategy.heard[1:]] == [
        ("fill", "10", "100", "10"),
        ("order", "filled", "10"),
    ]
    assert {o.order_type.value for o in state.run.working_orders} == {"limit", "stop"}
    assert state.run.current_timestamp == 2.5
    # What it asked for there is told of next; the fill is not told again.
    state, _ = seen(state, venue, 3.0, "100")
    assert [each[2:] for each in strategy.heard[3:]] == [("order", "accepted", "0")] * 2
    same, routed, _ = LiveSession.deliver_order_news(state, venue, context_factory, 3.5)
    assert same == state and routed == ()
    # And nothing is told at an instant the market has already moved past.
    (stop, _) = state.run.working_orders
    state, _ = LiveSession.apply_venue_events(state, [trade(stop, "Y", "10", "102", 3.4)])
    with pytest.raises(RuntimeValidationError, match="News of an order"):
        LiveSession.deliver_order_news(state, venue, context_factory, 2.9)


def test_news_is_told_after_the_record_it_came_with() -> None:
    """As in a backtest, whose strategy has seen the book its fill left before it hears of it."""

    held: list[tuple[str, Decimal]] = []

    class Watches(Joins):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            held.append(("record", context.portfolio.quantity(SHARE.asset_id)))
            return super().on_quote(context, event)

        def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
            held.append(("fill", context.portfolio.quantity(SHARE.asset_id)))
            return ()

    state, venue = at_work(Watches("S", 10, (2.0,)))
    report = trade(only(state), "X", "10", "100", 2.4)
    seen(state, venue, 3.0, "100", [report])
    assert held == [("record", D(0)), ("record", D(10)), ("fill", D(10))]


def test_news_is_told_before_what_the_step_did() -> None:
    """The fill came first: it was made before the record on which another was asked for."""

    strategy = Joins("S", 10, (2.0, 3.0))
    state, venue = at_work(strategy)
    seen(state, venue, 3.0, "100", [trade(only(state), "X", "10", "100", 2.4)])
    assert [each[2:4] for each in strategy.heard] == [
        ("order", "accepted"),
        ("fill", "10"),
        ("order", "filled"),
        ("order", "accepted"),
    ]


def test_nothing_is_kept_for_a_run_whose_strategies_would_not_hear_it() -> None:
    """And so the session is written as it was before there was anything to keep."""

    strategy, venue = Joins("S", 10, (2.0,)), Street()
    state = opened((strategy,), venue, hears=frozenset({"quotes"}))
    state, _ = seen(state, venue, 2.0, "100")
    state, _ = LiveSession.apply_venue_events(state, [trade(only(state), "X", "10", "100", 2.4)])
    assert state.run.pipeline.portfolio.positions[SHARE.asset_id].quantity == 10
    assert state.run.pipeline.execution.untold == () and strategy.heard == []


def test_a_childs_fill_is_told_as_one_and_its_parent_when_it_is_done() -> None:
    """Under the name its algorithm gives it, as a plan's children are told of in a backtest."""

    class Worked(Joins):
        def on_child_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            said = (event.child_id, event.parent_order_id, plain(event.attributed_quantity))
            self.heard.append((event.timestamp, *said))
            return ()

    strategy, venue = Worked("S", 10, (2.0,)), Street()
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100", route=False)
    parent, name = only(state), str(only(state).order_id.value)
    state = LiveSession.hold(state, [name])
    for n, units in enumerate(("4", "6"), start=1):
        child = ChildOrder(
            f"{name}/{n}", name, n, SHARE.asset_id, parent.side, D(units), OrderType.LIMIT, D(100),
            2.0 + n, None, "S", (), "TWAP",
        )  # fmt: skip
        state, sent = LiveSession.route_child(
            state, venue, only(state), child, 2.1 + n, capability=None
        )
        assert sent.decision.routed, sent.decision.reason
        handle = child_broker_order_id(parent, n)
        fill = BrokerExecution(f"X-{n}", handle, SHARE.asset_id, D(units), D(100), D(0), 2.2 + n)
        kind = Kind.ORDER_FILLED
        state, step = seen(
            state, venue, 2.5 + n, "100", [VenueEvent(kind, 2.2 + n, handle, execution=fill)]
        )
        assert not step.breaks and not [each for each in step.heard if each.is_break]
    assert strategy.heard[1:] == [
        (3.2, f"{name}/1", name, "4"),
        (4.2, f"{name}/2", name, "6"),
        (4.5, name, "order", "filled", "10"),
    ]


def test_a_timer_and_a_slice_tell_it_too() -> None:
    class Slices(Joins):
        def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            return ()

    strategy = Slices("S", 10, (2.0,))
    state, _ = at_work(strategy)
    state, _ = LiveSession.apply_venue_events(state, [trade(only(state), "X", "10", "100", 2.4)])
    RunEngine.fire_timer(state.run, TimerEvent("T", 2.6, "t", "once"), context_factory)
    assert strategy.heard[-2:] == [
        (2.4, strategy.heard[0][1], "fill", "10", "100", "10"),
        (2.6, strategy.heard[0][1], "order", "filled", "10"),
    ]
    strategy.heard.clear()
    RunEngine.close_slice(state.run, context_factory)
    assert [each[2] for each in strategy.heard] == ["fill", "order"]


# --------------------------------------------------------------------------- #
# What a venue ends
# --------------------------------------------------------------------------- #

ENDS = {
    Kind.ORDER_REJECTED: OrderStatus.REJECTED,
    Kind.ORDER_CANCELLED: OrderStatus.CANCELLED,
    Kind.ORDER_EXPIRED: OrderStatus.EXPIRED,
}


def committed(state: LiveRunState) -> Decimal:
    return sum(state.run.pipeline.allocation.reservations.values(), D(0))


@pytest.mark.parametrize("kind", sorted(ENDS), ids=str)
def test_an_order_its_venue_ends_is_over_and_its_capital_free(kind: Kind) -> None:
    told: list[OrderEvent] = []

    class Listens(Joins):
        def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
            told.append(event)
            return ()

    state, venue = at_work(Listens("S", 10, (2.0,)))
    order = only(state)
    assert committed(state) == 1000
    event = VenueEvent(kind, 2.4, broker_order_id_for(order), reason="outside the collar")

    state, step = seen(state, venue, 3.0, "100", [event])

    assert [each.decision.outcome for each in step.heard] == [LifecycleOutcome.APPLIED]
    ended = state.run.pipeline.oms.orders.find(order.order_id)
    assert (ended.status, ended.updated_at, committed(state)) == (ENDS[kind], 2.4, D(0))
    assert (told[-1].status, told[-1].reason) == (ENDS[kind].value, "outside the collar")
    # Said again, it is a repeat, and is told to nobody.
    count = len(told)
    state, step = seen(state, venue, 4.0, "100", [event])
    assert [each.decision.outcome for each in step.heard] == [LifecycleOutcome.DUPLICATE]
    assert len(told) == count


def test_an_order_ended_before_its_last_fill_is_heard_of_waits_for_it() -> None:
    """The cancel's message overtook the fill's. The mirror says there is a fill to come."""

    strategy = Joins("S", 10, (2.0,))
    state, venue = at_work(strategy)
    order = only(state)
    handle = broker_order_id_for(order)
    part = trade(order, "X", "4", "100", 2.3)
    # The adapter's own poll puts the fill in the mirror, and the session has not had it.
    mirror, _ = apply_venue_event(state.broker, part)
    state = replace(state, broker=mirror)
    state, _ = seen(state, venue, 3.0, "100", [VenueEvent(Kind.ORDER_CANCELLED, 2.4, handle)])
    assert only(state).filled_quantity == 0  # still open, with six hundred of its capital held

    assert part.execution is not None
    state, step = seen(state, venue, 4.0, "100", executions=[part.execution])

    assert [each.booked for each in step.settled] == [True]
    ended = state.run.pipeline.oms.orders.find(order.order_id)
    assert (ended.status, ended.filled_quantity) == (OrderStatus.CANCELLED, D(4))
    assert committed(state) == 0
    assert [each[2:4] for each in strategy.heard[-2:]] == [("fill", "4"), ("order", "cancelled")]


def test_a_cancel_an_adapter_answers_in_its_mirror_reaches_the_book_with_the_next_record() -> None:
    """And not inside the call: a host that ends the order there itself still may."""

    class Rests(PaperBroker):
        def submit_order(self, state: BrokerState, order: BrokerOrder, timestamp: float) -> Any:
            held = replace(order, status=OrderStatus.ACCEPTED)
            return replace(state, orders=state.orders.set(order.broker_order_id, held)), ()

    strategy, venue = Joins("S", 10, (2.0,)), Rests(FREE)
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100")
    order = only(state)
    request = CancelRequest(broker_order_id_for(order), 1, 2.2)
    state, _, _ = LiveSession.cancel(state, venue, request)
    assert only(state).is_open
    by_hand = ExecutionPipeline.apply_terminal_outcome(
        state.run.pipeline, order, OrderStatus.CANCELLED, 2.2
    )
    assert not by_hand.oms.orders.find(order.order_id).is_open

    state, _ = seen(state, venue, 3.0, "100")
    assert state.run.working_orders == () and committed(state) == 0
    assert strategy.heard[-1][2:] == ("order", "cancelled", "0")
    ended_by_hand = replace(state, run=replace(state.run, pipeline=by_hand))
    seen(ended_by_hand, venue, 3.0, "100")  # and is left as it is


def test_a_break_does_not_bring_the_book_up_to_its_mirror() -> None:
    """The adapter has answered the cancel in its mirror, and the venue now says otherwise."""

    state, _ = at_work(Joins("S", 10, (2.0,)))
    handle = broker_order_id_for(only(state))
    held = replace(state.broker.orders[handle], status=OrderStatus.CANCELLED)
    state = replace(
        state, broker=replace(state.broker, orders=state.broker.orders.set(handle, held))
    )
    state, (heard,) = LiveSession.apply_venue_events(
        state, [VenueEvent(Kind.ORDER_EXPIRED, 2.6, handle)]
    )
    assert heard.is_break and only(state).is_open


def test_an_order_its_mirror_holds_rejected_after_it_traded_is_over() -> None:
    """The book's own rule is that what has traded is not rejected: the rest is withdrawn."""

    strategy = Joins("S", 10, (2.0,))
    state, venue = at_work(strategy)
    order = only(state)
    state, _ = LiveSession.apply_venue_events(state, [trade(order, "X", "4", "100", 2.3)])
    handle = broker_order_id_for(order)
    held = replace(state.broker.orders[handle], status=OrderStatus.REJECTED)
    state = replace(
        state, broker=replace(state.broker, orders=state.broker.orders.set(handle, held))
    )
    state, _ = seen(state, venue, 3.0, "100")
    ended = state.run.pipeline.oms.orders.find(order.order_id)
    assert (ended.status, ended.filled_quantity) == (OrderStatus.CANCELLED, D(4))
    assert strategy.heard[-1][2:] == ("order", "cancelled", "4") and committed(state) == 0


def test_a_fill_of_an_order_the_run_had_ended_is_a_break_among_what_was_heard() -> None:
    """The mirror takes it, and the book, whose host had ended the order, does not."""

    state, venue = at_work(Joins("S", 10, (2.0,)))
    order = only(state)
    ended = ExecutionPipeline.apply_terminal_outcome(
        state.run.pipeline, order, OrderStatus.CANCELLED, 2.2
    )
    state = replace(state, run=replace(state.run, pipeline=ended))
    state, step = seen(state, venue, 3.0, "100", [trade(order, "X", "10", "100", 2.4)])
    (heard,) = step.heard
    assert heard.decision.applied and heard.is_break and step.settled == ()
    assert step.breaks == (heard.settled,) and state.open_breaks


def test_a_market_order_the_venue_made_larger_has_no_limit_still() -> None:
    state, venue = at_work(Joins("S", 10, (2.0,)))
    order = only(state)
    larger = VenueEvent(
        Kind.ORDER_REPLACED, 2.4, broker_order_id_for(order), quantity=D(12), price=D(101)
    )
    state, _ = seen(state, venue, 3.0, "100", [larger])
    assert (only(state).quantity, only(state).limit_price) == (D(12), None)


def test_a_fill_that_comes_before_the_news_of_its_amendment_is_booked_whole() -> None:
    """The adapter's mirror has the order larger, and nothing has told the book yet."""

    state, _ = at_work(Rests({}))
    order = only(state)
    made = VenueEvent(
        Kind.ORDER_REPLACED, 2.2, broker_order_id_for(order), quantity=D(16), price=D(95)
    )
    mirror, _ = apply_venue_event(state.broker, made)
    state = replace(state, broker=mirror)
    assert only(state).quantity == 10
    larger = trade(replace(order, quantity=D(16)), "X", "16", "95", 2.4).execution
    assert larger is not None
    state, (settled,) = LiveSession.settle(state, [larger])
    assert settled.booked and state.run.working_orders == ()
    assert state.run.pipeline.portfolio.positions[SHARE.asset_id].quantity == 16


@pytest.mark.parametrize(
    ("event", "outcome"),
    [
        (lambda o: VenueEvent(Kind.ORDER_CANCELLED, 2.4, "ALB-nobody"), "unknown_order"),
        (lambda o: VenueEvent(Kind.ORDER_CANCELLED, 2.4, broker_order_id_for(o)), "conflict"),
        (lambda o: trade(o, "Y", "3", "100", 2.4), "conflict"),
        (lambda o: VenueEvent(Kind.ORDER_ACCEPTED, 2.4, broker_order_id_for(o)), "stale"),
    ],
    ids=["unknown", "cancel-of-a-filled", "fill-of-a-filled", "late-acknowledgement"],
)
def test_what_contradicts_the_mirror_is_handed_back_and_changes_no_book(
    event: Callable[[OMSOrder], VenueEvent], outcome: str
) -> None:
    state, venue = at_work(Joins("S", 10, (2.0,)))
    order = only(state)
    state, _ = seen(state, venue, 3.0, "100", [trade(order, "X", "10", "100", 2.3)])
    before = state.run.pipeline

    state, (heard,) = LiveSession.apply_venue_events(state, [event(order)])

    assert (heard.decision.outcome.value, heard.is_break) == (outcome, outcome != "stale")
    assert state.run.pipeline == before


def test_an_account_event_moves_the_mirror_alone() -> None:
    state, _ = at_work(Joins("S", 10, (2.0,)))
    account = replace(state.broker.account, cash=D(5))
    after, (heard,) = LiveSession.apply_venue_events(
        state, [VenueEvent(Kind.BALANCE_CHANGED, 2.4, account=account)]
    )
    assert heard.decision.applied and after.broker.account.cash == 5
    assert after.run == state.run


# --------------------------------------------------------------------------- #
# What a strategy asks of an order there
# --------------------------------------------------------------------------- #


class Rests(Tells):
    """A bid at 95 for ten, and then what ``script`` says, by instant."""

    def __init__(self, script: dict[float, Callable[[Rests, float], Iterable[Intent]]]) -> None:
        super().__init__("S")
        self.script = script

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at == 2.0:
            return (self.asks(10, at, OrderTerms.limit(D(95), GTC)),)
        return tuple(self.script[at](self, at)) if at in self.script else ()

    def amends(self, remaining: str, at: float, limit: str, **terms: Any) -> Intent:
        return Intent(
            "S", SHARE.asset_id, D(remaining), timestamp=at, kind=IntentKind.AMEND,
            terms=OrderTerms.limit(D(limit), GTC, **terms),
        )  # fmt: skip


def withdraws(strategy: Rests, at: float) -> Iterable[Intent]:
    return (strategy.withdraws(at),)


def test_a_cancel_is_sent_and_the_order_stands_until_the_venue_says_it_does_not() -> None:
    strategy = Rests({3.0: withdraws, 4.0: withdraws})
    state, venue = at_work(strategy, "100", "100", "100")
    order = only(state)
    handle = broker_order_id_for(order)
    # Asked twice, sent once: the first one's answer is due.
    assert venue.sent == [("submit", handle), ("cancel", handle)]
    assert order.is_open and committed(state) == 1000 and state.run.pipeline.execution.unsent == ()

    state, _ = seen(state, venue, 5.0, "100", venue.since())
    assert state.run.working_orders == () and committed(state) == 0
    assert strategy.heard[-1][2:] == ("order", "cancelled", "0")
    assert not [e for e in state.run.pipeline.strategy.events if isinstance(e, CancelRefused)]


def test_a_cancel_the_venue_refuses_is_told_in_its_words_and_may_be_asked_again() -> None:
    told: list[tuple[str, str]] = []

    class Hears(Rests):
        def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
            told.append((event.status, event.reason))
            return ()

    state, venue = at_work(Hears({3.0: withdraws, 5.0: withdraws}), "100", "100")
    handle = broker_order_id_for(only(state))
    venue.since()
    refused = VenueEvent(Kind.ORDER_CANCEL_REJECTED, 3.4, handle, reason="too late in the auction")
    state, _ = seen(state, venue, 4.0, "100", [refused])
    assert told[-1] == ("accepted", "The venue did not cancel it: too late in the auction")
    assert only(state).is_open
    # Delivered again, as a network may, it is no news.
    heard = len(told)
    state, (again,) = LiveSession.apply_venue_events(state, [refused])
    assert again.decision.outcome is LifecycleOutcome.DUPLICATE
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 4.1)
    assert len(told) == heard and state.run.pipeline.execution.untold == ()

    state, _ = seen(state, venue, 5.0, "100")
    assert venue.sent.count(("cancel", handle)) == 2
    assert state.requests.latest_cancel[handle][0] == 2


def test_of_what_a_venue_said_of_an_order_the_last_is_told() -> None:
    """It would not withdraw it, and then the day ended: one event, where the order stands."""

    told: list[tuple[str, str]] = []

    class Hears(Rests):
        def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
            told.append((event.status, event.reason))
            return ()

    state, venue = at_work(Hears({3.0: withdraws}), "100", "100")
    handle = broker_order_id_for(only(state))
    told.clear()
    said = [
        VenueEvent(Kind.ORDER_CANCEL_REJECTED, 3.4, handle, reason="too late in the auction"),
        VenueEvent(Kind.ORDER_EXPIRED, 3.6, handle, reason="the session is over"),
    ]
    seen(state, venue, 4.0, "100", said)
    assert told == [("expired", "the session is over")]


def test_a_fill_that_crosses_a_cancel_is_booked_and_the_cancel_is_over() -> None:
    state, venue = at_work(Rests({3.0: withdraws}), "100", "100")
    order = only(state)
    state, step = seen(state, venue, 4.0, "95", [trade(order, "X", "10", "95", 3.4)])
    assert not [each for each in step.heard if each.is_break]
    assert state.run.pipeline.portfolio.positions[SHARE.asset_id].quantity == 10
    # The venue's answer to the cancel, that there is nothing to cancel, changes nothing.
    late = VenueEvent(Kind.ORDER_CANCEL_REJECTED, 3.5, broker_order_id_for(order))
    after, (heard,) = LiveSession.apply_venue_events(state, [late])
    assert heard.decision.outcome is LifecycleOutcome.STALE and after.run == state.run


def test_while_the_connection_is_down_what_was_asked_waits() -> None:
    strategy = Rests({3.0: withdraws})
    venue = Street()
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100")
    state, _ = LiveSession.disconnect(state, venue, "line dropped", 2.5)
    state, _ = seen(state, venue, 3.0, "100")
    assert len(state.run.pipeline.execution.unsent) == 1 and ("cancel" not in dict(venue.sent))
    restored, (strategy,) = saved(state, lambda: (Rests({3.0: withdraws}),))  # type: ignore[assignment]

    restored, _ = LiveSession.connect(restored, venue, 3.5)
    restored, _, _ = LiveSession.route_working_orders(restored, venue, 3.6)
    assert venue.sent[-1][0] == "cancel" and restored.run.pipeline.execution.unsent == ()


def test_what_was_never_sent_is_withdrawn_or_changed_here_and_nothing_is_sent() -> None:
    def changes(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends("4", at, "96"),)

    for step, expected in ((withdraws, "cancelled"), (changes, "accepted")):
        strategy = Rests({3.0: step})
        venue = Street()
        state = opened((strategy,), venue)
        state, _ = LiveSession.disconnect(state, venue, "not yet", 1.8)
        for at in (2.0, 3.0, 4.0):
            state, _ = seen(state, venue, at, "100")
        (order,) = state.run.pipeline.oms.orders.orders()
        assert order.status.value == expected and venue.sent == []
        assert strategy.heard[-1][3] == expected
        if expected == "accepted":
            assert (order.quantity, order.limit_price, committed(state)) == (D(4), D(96), D(400))
            state, _ = LiveSession.connect(state, venue, 4.5)
            state, routed, _ = LiveSession.route_working_orders(state, venue, 4.6)
            assert [each.routed for each in routed] == [True]
            assert state.broker.orders[broker_order_id_for(order)].quantity == 4


class Enlarges(Rests):
    """Asks for the bid to be sixteen, from the one hook ``hook`` names."""

    def __init__(self, hook: str) -> None:
        super().__init__({})
        self.hook = hook

    def _from(self, hook: str, at: float) -> Iterable[Intent]:
        if hook != self.hook or at < 3.0:
            return ()
        bid = OrderTerms.limit(D(95), GTC)
        return (
            Intent("S", ABROAD.asset_id, D(16), timestamp=at, kind=IntentKind.AMEND, terms=bid),
        )

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at != 2.0:
            return self._from("quote", at)
        bid = OrderTerms.limit(D(95), GTC)
        return (Intent("S", ABROAD.asset_id, D(10), timestamp=at, terms=bid),)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._from("slice", event.timestamp)

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        return self._from("timer", event.timestamp)

    def on_observation(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._from("observation", event.timestamp)

    def on_shutdown(self, context: StrategyContext) -> Iterable[Intent]:
        return self._from("shutdown", 4.0)


@pytest.mark.parametrize("hook", ["quote", "slice", "timer", "observation", "shutdown"])
def test_an_unsent_order_abroad_is_enlarged_whichever_call_sends(hook: str) -> None:
    """What it now commits is valued in dollars at the rates the call was given."""

    strategy, venue = Enlarges(hook), Street()
    held = currencies.config(records=(ABROAD,), strategy_id="S")
    state = LiveSession.initialize(
        held, runtime((strategy,)), BrokerEngine.initialize("XETR", CASH, "USD"),
        RoutingConfig(venue="XETR", currency="EUR"),
    )  # fmt: skip
    state, _ = LiveSession.connect(state, venue, 1.5)
    rates, given = currencies.RATES, (venue, context_factory)
    euros = ExecutionPipeline.fund(state.run.pipeline, D(100_000), "EUR", 1.6, rates)
    state = replace(state, run=replace(state.run, pipeline=euros))

    def quoted(state: LiveRunState, at: float) -> LiveRunState:
        price = Quote(ABROAD.asset_id, at, D("99.9"), D("100.1"), D(100), D(100), "XETR", "EUR")
        record = MarketRecord("DS", at, price)
        state, _ = LiveSession.advance(
            state, record, context_factory, venue, rates=rates, route=False
        )
        return state

    state = quoted(quoted(state, 2.0), 3.0)
    before = committed(state)
    if hook == "quote":
        state, _, _ = LiveSession.route_working_orders(state, venue, 4.0, rates=rates)
    elif hook == "slice":
        state, _, _ = LiveSession.close_slice(state, *given, 4.0, rates)
    elif hook == "timer":
        timer = TimerEvent("T", 3.5, "T", "once")
        schedule = RunSchedule.of(rates=rates.rates.values(), timers=[timer])
        cursor = LiveSession.inputs_for(state, schedule)
        state, _, _, _ = LiveSession.deliver_due(state, cursor, *given, 4.0)
    elif hook == "observation":
        said = replace(informed.schedule().deliveries[0], known_at=3.5)
        state, _, _ = LiveSession.deliver_observation(state, said, *given, 4.0, rates)
    else:
        state, _, _ = LiveSession.stop(state, *given, 4.0, rates)

    (order,) = state.run.pipeline.oms.orders.orders()
    assert order.quantity == 16 and [each for each, _ in venue.sent] == ["submit"]
    assert before == 1100 and committed(state) == 1760
    assert not [e for e in state.run.pipeline.strategy.events if isinstance(e, AmendRefused)]


def test_an_order_held_for_an_algorithm_is_the_algorithms_to_withdraw() -> None:
    strategy, venue = Rests({3.0: withdraws}), Street()
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100", route=False)
    parent = only(state)
    state = LiveSession.hold(state, [str(parent.order_id.value)])
    state, _ = seen(state, venue, 3.0, "100")
    (refusal,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, CancelRefused)]
    assert "worked in children" in refusal.reason and only(state).is_open


@pytest.mark.parametrize(
    ("remaining", "limit", "quantity", "holds"),
    [("4", "95", 4, 400), ("10", "96", 10, 1000), ("16", "95", 16, 1600), ("7", "94.5", 7, 700)],
    ids=["fewer", "dearer", "more", "fewer-and-lower"],
)
def test_an_amendment_is_sent_and_the_book_follows_what_the_venue_did(
    remaining: str, limit: str, quantity: int, holds: int
) -> None:
    def changes(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends(remaining, at, limit),)

    strategy = Rests({3.0: changes})
    state, venue = at_work(strategy, "100", "100")
    order = only(state)
    handle = broker_order_id_for(order)
    assert venue.sent[-1] == ("replace", handle) and (order.quantity, order.limit_price) == (
        D(10),
        D(95),
    )
    assert committed(state) == 1000

    state, _ = seen(state, venue, 4.0, "100", venue.since())
    changed = only(state)
    assert changed.order_id == order.order_id
    assert (changed.quantity, changed.limit_price) == (D(quantity), D(limit))
    assert committed(state) == holds
    assert strategy.heard[-1][2:] == ("order", "accepted", "0")
    # Filled for its new size, it is done and holds nothing.
    state, step = seen(state, venue, 5.0, "95", [trade(changed, "X", remaining, limit, 4.4)])
    assert not step.breaks and state.run.working_orders == () and committed(state) == 0
    assert state.run.pipeline.portfolio.positions[SHARE.asset_id].quantity == quantity


def test_a_sale_the_venue_made_larger_than_the_position_holds_what_it_now_adds() -> None:
    """It held no capital while it only closed. Twenty-six from a long of ten leaves a short of
    sixteen, six more than was held; sixteen leaves one of six, and adds nothing."""

    class Exits(Joins):
        def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
            return (self.asks(-10, event.timestamp, OrderTerms.limit(D(105), GTC)),)

    state, venue = at_work(Exits("S", 10, (2.0,)))
    state, _ = seen(state, venue, 3.0, "100", [trade(only(state), "X", "10", "100", 2.4)])
    order = only(state)
    assert order.side.value == "sell" and committed(state) == 0
    handle = broker_order_id_for(order)
    for at, units, held in ((3.4, 16, 0), (4.4, 26, 600)):
        larger = VenueEvent(Kind.ORDER_REPLACED, at, handle, quantity=D(units), price=D(105))
        state, _ = seen(state, venue, at + 0.6, "100", [larger])
        assert only(state).quantity == units and committed(state) == held


def test_an_amendment_of_an_order_half_filled_counts_what_it_filled() -> None:
    """A strategy says what is to work, and a venue is asked for the order's whole size."""

    def changes(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends("3", at, "95"),)

    state, venue = at_work(Rests({3.0: changes}))
    order = only(state)
    state, _ = seen(state, venue, 3.0, "95", [trade(order, "X", "4", "95", 2.4)])
    answered = venue.since()
    assert [each.quantity for each in answered] == [7]
    state, _ = seen(state, venue, 4.0, "95", answered)
    assert (only(state).quantity, only(state).remaining_quantity) == (D(7), D(3))
    # A thousand held at the market's hundred, less the four that cost 95, and half of that.
    assert committed(state) == (1000 - 380) / 2


def test_an_amendment_risk_would_refuse_is_not_sent() -> None:
    def changes(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends("500", at, "95"),)

    settings = config(("S",), ExecutionRouting.EXTERNAL)
    limits = settings.pipeline.risk_limits
    small = replace(limits, order_size=replace(limits.order_size, max_quantity=D(100)))
    settings = replace(settings, pipeline=replace(settings.pipeline, risk_limits=small))
    state, venue = at_work(Rests({3.0: changes}), "100", "100", settings=settings)
    assert [kind for kind, _ in venue.sent] == ["submit"] and only(state).quantity == 10
    (refusal,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, AmendRefused)]
    assert "refused" in refusal.reason and state.run.pipeline.execution.unsent == ()


def test_a_cancel_stands_whatever_is_asked_after_it() -> None:
    def both(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.withdraws(at), strategy.amends("4", at, "95"))

    def twice(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends("4", at, "95"), strategy.amends("6", at, "95"))

    _, venue = at_work(Rests({3.0: both}), "100", "100")
    assert [kind for kind, _ in venue.sent] == ["submit", "cancel"]
    _, venue = at_work(Rests({3.0: twice}), "100", "100")
    assert [kind for kind, _ in venue.sent] == ["submit", "replace"]
    (told,) = venue.since()
    assert told.quantity == 6


def test_another_stop_is_not_asked_of_a_venue() -> None:
    class Stops(Tells):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            at = event.quote.timestamp
            if at == 2.0:
                return (self.asks(10, at, OrderTerms.stop(D(105), GTC)),)
            moved = Intent(
                "S", SHARE.asset_id, D(10), timestamp=at, kind=IntentKind.AMEND,
                terms=OrderTerms.stop(D(104), GTC),
            )  # fmt: skip
            return (moved,) if at == 3.0 else ()

    state, venue = at_work(Stops("S"), "100", "100")
    (refusal,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, AmendRefused)]
    assert "cancel it and place one" in refusal.reason and len(venue.sent) == 1


def test_a_hosts_own_amendment_of_an_order_two_strategies_share_is_divided_as_it_was() -> None:
    """Three and five of eight, for sixteen: six and ten, and what each fill is worth to each."""

    first, second = Joins("A", 3, (2.0,)), Joins("B", 5, (2.0,))
    venue = Street()
    state = opened((first, second), venue)
    state, _ = seen(state, venue, 2.0, "100")
    order = only(state)
    assert order.quantity == 8 and committed(state) == 800
    request = ModifyRequest(broker_order_id_for(order), 1, D(16), D(100), 2.2)
    state, _, _ = LiveSession.amend(state, venue, request)
    grown, _ = LiveSession.apply_venue_events(state, list(venue.waiting))
    parts = grown.run.pipeline.allocation.contributions[str(order.order_id.value)]
    assert [(each.strategy_id, each.quantity) for each in parts] == [("A", D(6)), ("B", D(10))]
    # Its fill comes with the news that it was made larger.
    larger = trade(replace(order, quantity=D(16)), "X", "16", "100", 2.4)
    state, step = seen(state, venue, 3.0, "100", [*venue.since(), larger])
    assert not step.breaks and state.run.working_orders == () and committed(state) == 0
    shares = {each.sid: [h[3] for h in each.heard if h[2] == "fill"] for each in (first, second)}
    assert shares == {"A": ["6"], "B": ["10"]}


# --------------------------------------------------------------------------- #
# What is still to be sent, saved
# --------------------------------------------------------------------------- #


def _waiting() -> tuple[LiveRunState, dict[str, Any]]:
    """A session with an amendment it cannot send, and its payload."""

    def changes(strategy: Rests, at: float) -> Iterable[Intent]:
        return (strategy.amends("16", at, "96"),)

    venue = Street()
    state = opened((Rests({3.0: changes}),), venue)
    state, _ = seen(state, venue, 2.0, "100")
    state, _ = LiveSession.disconnect(state, venue, "line dropped", 2.5)
    state, _ = seen(state, venue, 3.0, "100")
    # Told of all it had to be: what is still to be sent is all that is kept.
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 3.1)
    assert state.run.pipeline.execution.untold == ()
    return state, deserialize(serialize(capture(state)))


def test_what_is_still_to_be_sent_is_saved_at_the_version_that_holds_it() -> None:
    state, payload = _waiting()
    pipeline = payload["run"]["pipeline"]
    (ask,) = pipeline["execution"]["unsent"]
    assert pipeline["schema_version"] == 10 and "untold" not in pipeline["execution"]
    assert (D(ask["quantity"]), D(ask["limit_price"])) == (D(16), D(96))
    restored, _ = saved(state, lambda: (Rests({}),))
    assert restored.run.pipeline.execution.unsent == state.run.pipeline.execution.unsent


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"order_id": "nobody's"}, "does not hold"),
        ({"quantity": None}, "to be withdrawn, and for a limit"),
        ({"quantity": "0"}, "not one an order can have"),
        ({"quantity": "NaN"}, "not one an order can have|finite"),
        (None, "written only when there is any"),
    ],
    ids=["no-such-order", "cancel-with-a-limit", "for-nothing", "for-no-number", "empty"],
)
def test_what_could_never_be_sent_is_refused_when_it_is_read(
    change: dict[str, Any] | None, why: str
) -> None:
    _, payload = _waiting()
    execution = payload["run"]["pipeline"]["execution"]
    if change is None:
        execution["unsent"] = []
    else:
        execution["unsent"][0].update(change)
    with pytest.raises(StateDecodeError, match=why):
        from_primitives(payload)


# --------------------------------------------------------------------------- #
# Any venue, against an account and an order book kept outside the engine
# --------------------------------------------------------------------------- #


class Restless(Tells):
    """Asks for whatever ``plan`` holds at each record: orders, cancels and amendments."""

    def __init__(self, sid: str) -> None:
        super().__init__(sid)
        self.plan: list[Intent] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        asked, self.plan = self.plan, []
        return tuple(asked)


class Exchange(Street):
    """A venue with a mind of its own: it refuses, ends, amends late and fills in parts.

    It keeps its own orders, by handle, and tells of each thing it does once. ``told``
    is in the order it did them; what carries them to the session may repeat them.
    """

    def __init__(self, draw: random.Random) -> None:
        super().__init__()
        self.draw = draw
        self.open: dict[str, list[Any]] = {}
        self.cash, self.held, self.fills = CASH, D(0), 0

    def submit_order(self, state: BrokerState, order: BrokerOrder, timestamp: float) -> Any:
        if self.draw.random() < 0.12:
            said = VenueEvent(
                Kind.ORDER_REJECTED, timestamp, order.broker_order_id, reason="no borrow"
            )
            self.waiting.append(said)
        else:
            self.open[order.broker_order_id] = [order.side.name, order.quantity, D(0), order.price]
            self.waiting.append(VenueEvent(Kind.ORDER_ACCEPTED, timestamp, order.broker_order_id))
        return super().submit_order(state, order, timestamp)

    def cancel_order(self, state: BrokerState, broker_order_id: str, timestamp: float) -> Any:
        if broker_order_id in self.open and self.draw.random() < 0.7:
            del self.open[broker_order_id]
            self.waiting.append(VenueEvent(Kind.ORDER_CANCELLED, timestamp, broker_order_id))
        else:
            said = VenueEvent(
                Kind.ORDER_CANCEL_REJECTED, timestamp, broker_order_id, reason="too late"
            )
            self.waiting.append(said)
        return state, ()

    def replace_order(
        self, state: BrokerState, broker_order_id: str, new_quantity: Decimal, new_price: Decimal,
        timestamp: float,
    ) -> Any:  # fmt: skip
        mine = self.open.get(broker_order_id)
        if mine is not None and new_quantity > mine[2] and self.draw.random() < 0.8:
            mine[1], mine[3] = new_quantity, new_price
            self.waiting.append(
                VenueEvent(
                    Kind.ORDER_REPLACED, timestamp, broker_order_id, quantity=new_quantity,
                    price=new_price,
                )
            )  # fmt: skip
        return state, ()

    def trades(self, at: float) -> None:
        for handle in list(self.open):
            side, quantity, done, price = self.open[handle]
            if self.draw.random() < 0.06:
                del self.open[handle]
                self.waiting.append(VenueEvent(Kind.ORDER_EXPIRED, at, handle, reason="closed"))
                continue
            if self.draw.random() < 0.5:
                continue
            left = quantity - done
            units = left if self.draw.random() < 0.5 else max(D(1), (left / 2).to_integral_value())
            paid, fee = price + D(self.draw.choice(("0", "0.01"))), D("0.25")
            self.fills += 1
            fill = BrokerExecution(f"F-{self.fills}", handle, SHARE.asset_id, units, paid, fee, at)
            kind = Kind.ORDER_FILLED if units == left else Kind.ORDER_PARTIALLY_FILLED
            self.waiting.append(VenueEvent(kind, at, handle, execution=fill))
            sign = 1 if side == "BUY" else -1
            self.cash -= sign * units * paid + fee
            self.held += sign * units
            self.open[handle][2] = done + units
            if units == left:
                del self.open[handle]


def _driven(seed: int) -> set[str]:
    """Ninety records of it, the book held to the venue's own after each; the kinds of report."""

    draw = random.Random(seed)
    strategy, venue = Restless("S"), Exchange(random.Random(1000 + seed))
    with id_scope(60):
        state = opened((strategy,), venue)
        kinds: set[str] = set()
        for n in range(90):
            at = 2.0 + n
            price = D(draw.choice(("99", "100", "101")))
            asked = draw.random()
            open_orders = state.run.working_orders
            if asked < 0.45:
                units = draw.choice((3, 8, -4, -9))
                strategy.plan = [strategy.asks(units, at, OrderTerms.limit(price, GTC))]
            elif asked < 0.6:
                strategy.plan = [strategy.withdraws(at)]
            elif asked < 0.8 and len(open_orders) == 1:
                strategy.plan = [
                    Intent(
                        "S", SHARE.asset_id, D(draw.choice((2, 5, 12))), timestamp=at,
                        kind=IntentKind.AMEND, terms=OrderTerms.limit(price, GTC),
                    )
                ]  # fmt: skip
            venue.trades(at - 0.5)
            reports = venue.since()
            if reports and draw.random() < 0.4:
                reports.append(draw.choice(reports))  # a line that repeats itself
            kinds |= {each.kind.value for each in reports}
            state, step = seen(state, venue, at, "100", reports)
            assert not [each for each in step.heard if each.is_break]

            told = venue.since()  # what it did with what was just sent
            state, heard = LiveSession.apply_venue_events(state, told)
            assert not [each for each in heard if each.is_break]
            kinds |= {each.kind.value for each in told}
            book = {
                broker_order_id_for(o): [o.side.name, o.quantity, o.filled_quantity, o.limit_price]
                for o in state.run.working_orders
            }
            assert book == venue.open
            portfolio = state.run.pipeline.portfolio
            held = portfolio.positions.get(SHARE.asset_id)
            assert portfolio.cash.balance("USD") == venue.cash
            assert (D(0) if held is None else held.quantity) == venue.held
            allocation = state.run.pipeline.allocation
            live_ids = {str(o.order_id.value) for o in state.run.working_orders}
            assert set(allocation.reservations) <= live_ids | {
                k for k, v in allocation.reservations.items() if v == 0
            }
            assert allocation.notional_allocated == committed(state)
            assert state.run.pipeline.execution.unsent == ()
            if not n % 15:
                state, (strategy,) = saved(state, lambda: (Restless("S"),))  # type: ignore[assignment]
    # Each fill was told once, and each ending.
    fills = [each for each in strategy.heard if each[2] == "fill"]
    untold = [x for x in state.run.pipeline.execution.untold if x.execution_id]
    assert len(fills) == venue.fills - len(untold)
    return kinds


def test_the_book_is_its_venues_whatever_the_venue_does() -> None:
    """Every order as the venue has it, the cash and the holding, and nothing held for no order."""

    assert set().union(*(_driven(seed) for seed in range(10))) == {
        "order_accepted", "order_rejected", "order_cancelled", "order_expired", "order_replaced",
        "order_filled", "order_partially_filled", "order_cancel_rejected",
    }  # fmt: skip
