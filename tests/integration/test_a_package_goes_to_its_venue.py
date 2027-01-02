"""A package goes to its venue as one order, or as its legs where the run says (ADR-0138).

Until v4.5 a run whose orders a venue fills refused every package, so a strategy that trades
spreads, backtested, stopped trading the day it was run live (V45-F100).

The oracle is the backtest: the same strategy over the same market, in a session whose venue
reports the fills the backtest made, ends with the same book and has heard the same of it.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.broker.broker import BrokerEngine
from alphalab.broker.events import BrokerEvent, OrderSubmitted
from alphalab.broker.exceptions import BrokerValidationError
from alphalab.broker.lifecycle import VenueEvent
from alphalab.broker.order import BrokerOrder, BrokerOrderStatus
from alphalab.broker.package import BrokerPackage
from alphalab.broker.paper import PaperBroker, PaperPackageBroker
from alphalab.broker.protocol import PackageBroker
from alphalab.broker.state import BrokerState
from alphalab.broker.validation import validate_order_submission
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, OrderStatus, OrderType, Side
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.execution.costs import FREE
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.risk.limits import MarginLimit
from alphalab.runtime.broker_routing import (
    RoutingConfig,
    RoutingRefusal,
    route_order,
    route_package,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionRouting,
    PackagesAtVenue,
)
from alphalab.runtime.live import LiveRunState, LiveSession, LiveStep
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import FillEvent, Intent, IntentKind, Leg, OrderEvent, PackageRefused
from tests.integration.harness import context_factory, permissive_risk_limits, registry_of
from tests.integration.test_a_session_hears_its_venue import (
    CASH,
    OTHER,
    SHARE,
    Street,
    Tells,
    config,
    opened,
    plain,
    runtime,
    saved,
    shown,
    trade,
)

D = Decimal
GTC = TimeInForce.GTC
A, B = SHARE.asset_id, OTHER.asset_id
WHOLE, AS_LEGS = PackagesAtVenue.WHOLE, PackagesAtVenue.AS_LEGS
#: What a strategy does at each instant: so many packages, at a limit, or withdraw them.
type Plan = Mapping[float, Sequence[tuple[int, str | None] | str]]


class Spreads(Tells):
    """Two of A against one of B, as its plan says, under one label."""

    def __init__(self, plan: Plan, sid: str = "S", label: str = "TWO FOR ONE") -> None:
        super().__init__(sid)
        self.plan, self.label = plan, label
        self.packages: list[str] = []

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.timestamp
        for asked in self.plan.get(at, ()):
            if isinstance(asked, str):
                named = {} if asked == "all" else {"order": self.packages[int(asked)]}
                yield Intent(
                    self.sid, self.label, D(0), timestamp=at, kind=IntentKind.CANCEL, metadata=named
                )
                continue
            units, limit = asked
            terms = MARKET if limit is None else OrderTerms.limit(D(limit), GTC)
            yield Intent(
                self.sid, self.label, D(units), timestamp=at, kind=IntentKind.PACKAGE,
                legs=(Leg(A, D(2)), Leg(B, D(-1))), terms=terms,
            )  # fmt: skip

    def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        if event.package_id and event.package_id not in self.packages:
            self.packages.append(event.package_id)
        return ()

    def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        assert event.package_id or self.label == "APART"
        return ()

    def capture_state(self) -> Any:
        return {**super().capture_state(), "packages": list(self.packages)}

    def restore_state(self, payload: Any, version: int) -> None:
        super().restore_state(payload, version)
        self.packages = list(payload["packages"])


class Floor(Street):
    """A venue that trades packages: what it was asked for, and every leg in its mirror."""

    def __init__(self) -> None:
        super().__init__()
        self.packages: list[BrokerPackage] = []

    def submit_package(
        self, state: BrokerState, package: BrokerPackage, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        self.packages.append(package)
        events: list[BrokerEvent] = []
        for leg in package.legs:
            validate_order_submission(state, leg)
            taken = replace(leg, status=BrokerOrderStatus.SUBMITTED, updated_at=timestamp)
            state = replace(state, orders=state.orders.set(leg.broker_order_id, taken))
            events.append(
                OrderSubmitted(f"PK-{leg.broker_order_id}", timestamp, leg.broker_order_id, "")
            )
        return state, tuple(events)


def settings(
    ids: Sequence[str],
    sends: PackagesAtVenue,
    routing: ExecutionRouting = ExecutionRouting.EXTERNAL,
    **pipeline: Any,
) -> RunConfig:
    base = config(ids, routing)
    return replace(base, pipeline=replace(base.pipeline, packages_at_venue=sends, **pipeline))


def session(
    strategy: Tells, venue: Any, sends: PackagesAtVenue = WHOLE, **pipeline: Any
) -> LiveRunState:
    return opened((strategy,), venue, settings=settings([strategy.sid], sends, **pipeline))


def instant(
    state: LiveRunState, venue: Any, at: float, a: str = "100", b: str = "150",
    reports: Iterable[VenueEvent] = (), **given: Any,
) -> tuple[LiveRunState, tuple[LiveStep, ...]]:  # fmt: skip
    """Both prices of one instant, its slice closed, and what it asked for sent."""

    steps: list[LiveStep] = []
    for record, mid in ((SHARE, a), (OTHER, b)):
        state, step = LiveSession.advance(
            state, MarketRecord("DS", at, shown(record, at, mid)), context_factory, venue,
            reports=reports, **given,
        )  # fmt: skip
        reports = ()
        steps.append(step)
    state, routed, events = LiveSession.close_slice(state, venue, context_factory, at)
    return state, (*steps, LiveStep(routed=routed, events=events))


def legs(state: LiveRunState) -> tuple[OMSOrder, OMSOrder]:
    a, b = state.run.working_orders
    return a, b


def book(run: RunState) -> dict[str, str]:
    held = {k: plain(p.quantity) for k, p in run.pipeline.portfolio.positions.items() if p.quantity}
    return {**held, "cash": plain(run.pipeline.portfolio.cash.balances["USD"])}


# --------------------------------------------------------------------------- #
# Whole
# --------------------------------------------------------------------------- #


def test_a_venue_is_sent_one_order_for_all_its_legs_and_each_fills_on_its_own() -> None:
    venue, strategy = Floor(), Spreads({2.0: [(10, None)]})
    state, _ = instant(session(strategy, venue), venue, 2.0)

    (package,) = venue.packages
    a, b = legs(state)
    assert not venue.sent, "no leg went as an order of its own"
    assert (package.label, package.units, package.limit) == ("TWO FOR ONE", D(10), None)
    assert package.package_id == str(a.order_id.value) == a.metadata["package_id"]
    assert [(leg.symbol, leg.side.name, plain(leg.quantity)) for leg in package.legs] == [
        (A, "BUY", "20"), (B, "SELL", "10"),
    ]  # fmt: skip
    assert package.ratios == (D(2), D(-1))
    assert not state.unrouted_orders and state.orders_at_venue == (a, b)

    state, _ = LiveSession.apply_venue_events(
        state, [trade(a, "X1", "8", "100", 2.5), trade(b, "X2", "4", "150", 2.5)]
    )  # four of the ten
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 2.5)
    assert book(state.run) == {A: "8", B: "-4", "cash": "999800"}
    assert [each[2:] for each in strategy.heard if each[2] == "fill"] == [
        ("fill", "8", "100", "8"), ("fill", "-4", "150", "-4"),
    ]  # fmt: skip
    assert [o.remaining_quantity for o in state.run.working_orders] == [12, 6]


def test_its_limit_is_the_packages_and_its_legs_have_none() -> None:
    venue = Floor()
    strategy = Spreads({2.0: [(3, "49.5")], 3.0: [(-2, "-10.25")]})
    state, _ = instant(session(strategy, venue), venue, 2.0)
    state, _ = instant(state, venue, 3.0)

    assert [(p.units, p.limit, p.ratios) for p in venue.packages] == [
        (D(3), D("49.5"), (D(2), D(-1))), (D(-2), D("-10.25"), (D(2), D(-1))),
    ]  # fmt: skip
    assert {leg.order_type.name for p in venue.packages for leg in p.legs} == {"MARKET"}
    assert {leg.tif for p in venue.packages for leg in p.legs} == {GTC}


def test_one_good_for_the_day_is_its_venues_day() -> None:
    """A backtest needs the venue's calendar to end it; a session leaves that to the venue."""

    class Daily(Spreads):
        def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            for intent in super().on_slice(context, event):
                yield replace(intent, terms=OrderTerms.limit(D("49.5"), TimeInForce.DAY))

    venue = Floor()
    state, _ = instant(session(Daily({2.0: [(3, None)]}), venue), venue, 2.0)
    (package,) = venue.packages
    assert {leg.tif for leg in package.legs} == {TimeInForce.DAY} and package.limit == D("49.5")
    assert {o.expire_at for o in state.run.working_orders} == {None}


def test_the_simulator_fills_none_a_venue_works() -> None:
    """A run with no session over it leaves the orders to whoever routes them."""

    venue, strategy = Floor(), Spreads({2.0: [(10, None)]})
    state, _ = instant(session(strategy, venue), venue, 2.0)
    for at in (3.0, 4.0, 5.0):
        state, steps = instant(state, venue, at)
        assert not any(step.result is not None and step.result.fills for step in steps)
    assert len(venue.packages) == 1 and len(state.run.working_orders) == 2


def test_it_is_withdrawn_by_its_label_and_works_until_its_venue_says_so() -> None:
    venue = Floor()
    strategy = Spreads({2.0: [(3, "49")], 3.0: [(4, "48")], 4.0: ["0"], 5.0: ["all"]})
    state = session(strategy, venue)
    for at in (2.0, 3.0, 4.0):
        state, _ = instant(state, venue, at)
    first, second = venue.packages
    # The first alone, by the id it was told: each leg is asked for.
    assert venue.sent == [("cancel", leg.broker_order_id) for leg in first.legs]
    assert len(state.run.working_orders) == 4, "asked for is not withdrawn"
    state, _ = instant(state, venue, 5.0, reports=venue.since())
    assert [o.quantity for o in state.run.working_orders] == [8, 4]
    assert venue.sent[2:] == [("cancel", leg.broker_order_id) for leg in second.legs]
    state, _ = instant(state, venue, 6.0, reports=venue.since())
    assert not state.run.working_orders
    assert [each[3] for each in strategy.heard if each[2] == "order"].count("cancelled") == 4


def test_while_the_connection_is_down_it_waits_and_then_goes_once() -> None:
    venue, strategy = Floor(), Spreads({2.0: [(10, None)]})
    state = session(strategy, venue)
    state, _ = LiveSession.disconnect(state, venue, "line", 1.9)
    state, steps = instant(state, venue, 2.0)
    refused = [sent for step in steps for sent in step.routed]
    assert {sent.decision.refusal for sent in refused} == {RoutingRefusal.DISCONNECTED}
    assert len(refused) == 2 and not venue.packages and len(state.unrouted_orders) == 2

    state, _ = LiveSession.connect(state, venue, 2.5)
    state, routed, _ = LiveSession.route_working_orders(state, venue, 2.6)
    assert [sent.routed for sent in routed] == [True, True]
    state, routed, _ = LiveSession.route_working_orders(state, venue, 2.7)
    assert not routed and len(venue.packages) == 1


def test_a_session_saved_before_it_is_sent_sends_it_once_and_whole() -> None:
    plan: Plan = {2.0: [(10, "49.5")]}
    venue = Floor()
    state = session(Spreads(plan), venue)
    state, _ = instant(state, venue, 2.0, route=False)
    assert venue.packages  # closing the slice sends; so save one that could not

    venue = Floor()
    state, _ = LiveSession.disconnect(session(Spreads(plan), venue), venue, "line", 1.9)
    state, _ = instant(state, venue, 2.0)
    restored, _ = saved(state, lambda: (Spreads(plan),))
    assert restored.run.config.pipeline.packages_at_venue is WHOLE
    restored, _ = LiveSession.connect(restored, venue, 2.5)
    restored, routed, _ = LiveSession.route_working_orders(restored, venue, 2.6)
    ((package,),) = (venue.packages,)
    assert (package.units, package.limit) == (D(10), D("49.5")) and len(routed) == 2
    again, _ = saved(restored, lambda: (Spreads(plan),))
    _, routed, _ = LiveSession.route_working_orders(again, venue, 2.8)
    assert not routed and len(venue.packages) == 1


def test_one_that_lost_a_leg_before_it_was_sent_is_not_sent_without_it() -> None:
    venue, strategy = Floor(), Spreads({2.0: [(10, None)]})
    state, _ = LiveSession.disconnect(session(strategy, venue), venue, "line", 1.9)
    state, _ = instant(state, venue, 2.0)
    a, b = legs(state)
    # Its host ends one leg, as it may any order of its own book.
    pipeline = ExecutionPipeline.apply_terminal_outcome(
        state.run.pipeline, a, OrderStatus.CANCELLED, 2.1, "by hand"
    )
    state = replace(state, run=replace(state.run, pipeline=pipeline))
    assert state.run.working_orders == (b,)
    state, _ = LiveSession.connect(state, venue, 2.5)
    state, routed, _ = LiveSession.route_working_orders(state, venue, 2.6)
    assert not routed and not venue.packages and not venue.sent and not state.run.working_orders
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 2.7)
    assert [each[3] for each in strategy.heard if each[2] == "order"][-2:] == ["cancelled"] * 2


def test_an_adapter_that_takes_one_order_at_a_time_is_refused_before_anything_is_sent() -> None:
    strategy = Spreads({2.0: [(10, None)]})
    with pytest.raises(RuntimeValidationError, match=r"Street takes one order at a time"):
        session(strategy, Street())
    # One that says nothing of packages is connected as it always was.
    state = session(strategy, Street(), PackagesAtVenue.REFUSED)
    state, _ = instant(state, venue := Street(), 2.0)
    assert not venue.sent and not state.run.working_orders
    (refusal,) = [
        e for e in state.run.pipeline.strategy.events if isinstance(e, PackageRefused)
    ]  # fmt: skip
    assert refusal.reason == (
        "A package's legs are worked together by the simulator, and this run routes EXTERNAL."
    )


def test_a_leg_of_one_goes_nowhere_alone() -> None:
    venue, strategy = Floor(), Spreads({2.0: [(10, None)]})
    state, _ = LiveSession.disconnect(session(strategy, venue), venue, "line", 1.9)
    state, _ = instant(state, venue, 2.0)
    state, _ = LiveSession.connect(state, venue, 2.1)
    a, b = legs(state)
    here = RoutingConfig(venue="STREET", currency="USD")
    alone = route_order(state.broker, venue, a, 2.2, config=here)
    assert alone.decision.refusal is RoutingRefusal.LEG_OF_A_PACKAGE and not venue.sent
    with pytest.raises(RuntimeValidationError, match="a leg of a package its venue trades as one"):
        LiveSession.hold(state, [str(b.order_id.value)])
    # And what trades one order at a time is not sent the package either.
    told = route_package(state.broker, Street(), (a, b), 2.2, config=here)
    assert told.decision.refusal is RoutingRefusal.CAPABILITY_MISMATCH
    assert "has no submit_package" in told.decision.reason and told.package is None
    sent = route_package(state.broker, venue, (a, b), 2.2, config=here)
    twice = route_package(sent.broker_state, venue, (a, b), 2.3, sent.mapping, config=here)
    assert twice.decision.refusal is RoutingRefusal.DUPLICATE_SUBMISSION
    with pytest.raises(BrokerValidationError, match="not the legs of one package"):
        route_package(state.broker, venue, (), 2.2, config=here)


# --------------------------------------------------------------------------- #
# The same as the backtest
# --------------------------------------------------------------------------- #


def drawn(seed: int) -> tuple[list[Quote], Plan]:
    """Forty instants of both prices, and what a strategy asks for at a third of them."""

    rng = random.Random(seed)
    a, b = D("100"), D("150")
    data: list[Quote] = []
    plan: dict[float, list[tuple[int, str | None] | str]] = {}
    for n in range(40):
        at = 2.0 + n
        a += D(rng.randint(-10, 10)) / 20
        b += D(rng.randint(-10, 10)) / 20
        data += [shown(SHARE, at, a), shown(OTHER, at, b)]
        if rng.random() < 0.35:
            around = 2 * a - b + D(rng.randint(-8, 8)) / 10
            units = rng.choice([-3, -2, -1, 1, 2, 3])
            plan[at] = [(units, None if rng.random() < 0.3 else str(around))]
            if rng.random() < 0.3:
                plan[at].insert(0, "all")
    return data, plan


@pytest.mark.parametrize("seed", range(12))
def test_a_session_ends_with_the_book_its_backtest_made(seed: int) -> None:
    data, plan = drawn(seed)
    tested = Spreads(plan)
    made = BacktestEngine.run(
        settings(["S"], WHOLE, ExecutionRouting.SIMULATED),
        MarketDataset.of("DS", data), runtime((tested,)), context_factory,
    ).run  # fmt: skip
    assert not made.strategy_failures and len(made.pipeline.fills) > 8

    venue, lived = Floor(), Spreads(plan)
    with id_scope(60):
        state = session(lived, venue)
        orders = {o.order_id: o for o in made.pipeline.oms.orders.orders()}
        filled: dict[float, list[tuple[Any, ...]]] = {}
        for fill in made.pipeline.fills:
            order = next(o for o in orders.values() if str(o.order_id.value) == fill.order_id)
            filled.setdefault(fill.filled_at, []).append((order, fill.quantity, fill.price))
        for n in range(0, len(data), 2):
            at = data[n].timestamp
            for record in data[n : n + 2]:
                state, _ = LiveSession.advance(
                    state, MarketRecord("DS", at, record), context_factory, venue,
                    reports=venue.since(),
                )  # fmt: skip
            # What the backtest filled at the close of this instant, the venue does now.
            # One package at most is asked for at an instant, so its legs are known by theirs.
            placed = {(o.created_at, o.asset_id): o for o in state.run.working_orders}
            reports = [
                trade(placed[order.created_at, order.asset_id], f"X-{at}-{k}", units, price, at)
                for k, (order, units, price) in enumerate(filled.get(at, ()))
            ]
            state, _ = LiveSession.apply_venue_events(state, reports)
            state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, at)
            state, _, _ = LiveSession.close_slice(state, venue, context_factory, at)
    assert book(state.run) == book(made)
    assert [e[3:] for e in lived.heard if e[2] == "fill"] == [
        e[3:] for e in tested.heard if e[2] == "fill"
    ]


# --------------------------------------------------------------------------- #
# As its legs
# --------------------------------------------------------------------------- #


def test_its_legs_go_as_orders_of_their_own_which_nothing_holds_together() -> None:
    venue, strategy = Street(), Spreads({2.0: [(10, None)]}, label="APART")
    state, _ = instant(session(strategy, venue, AS_LEGS), venue, 2.0)
    a, b = legs(state)
    assert [what for what, _ in venue.sent] == ["submit", "submit"]
    assert all("package_id" not in o.metadata for o in (a, b))
    assert {o.metadata["package_label"] for o in (a, b)} == {"APART"}

    handle = state.mapping.broker_id_for(str(b.order_id.value))
    assert handle is not None
    state, _ = LiveSession.apply_venue_events(
        state,
        [
            trade(a, "X1", "20", "100", 2.5),
            VenueEvent(Kind.ORDER_REJECTED, 2.5, handle, reason="no borrow"),
        ],
    )
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 2.5)
    assert book(state.run) == {A: "20", "cash": "998000"}  # it holds one leg, and was told why
    assert [each[3] for each in strategy.heard if each[2] == "order"][-2:] == ["filled", "rejected"]


def test_a_leg_of_its_own_is_withdrawn_alone() -> None:
    class Withdraws(Spreads):
        def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            yield from super().on_slice(context, event)
            if event.timestamp == 3.0:
                yield Intent(self.sid, B, D(0), timestamp=3.0, kind=IntentKind.CANCEL)

    venue, strategy = Street(), Withdraws({2.0: [(10, None)]}, label="APART")
    state = session(strategy, venue, AS_LEGS)
    for at in (2.0, 3.0):
        state, _ = instant(state, venue, at)
    _, b = legs(state)
    assert venue.sent[2:] == [("cancel", state.mapping.broker_id_for(str(b.order_id.value)))]


def test_a_price_for_all_of_it_is_refused_where_nothing_would_hold_them_to_it() -> None:
    venue, strategy = Street(), Spreads({2.0: [(10, "49.5")]}, label="APART")
    state, _ = instant(session(strategy, venue, AS_LEGS), venue, 2.0)
    (refusal,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, PackageRefused)]
    assert refusal.reason.startswith("A package's limit is a price for all of it")
    assert not venue.sent and not state.run.working_orders


NEAR, FAR = (
    InstrumentRecord(
        symbol, AssetType.FUTURE, "XCME", "USD",
        economics=InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(10), D(8)),
    )
    for symbol in ("NEAR", "FAR")
)  # fmt: skip


class Rolls(Tells):
    """Buys the near contract, and moves what it holds to the far one as a package."""

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.timestamp
        if at == 2.0:
            yield Intent(self.sid, NEAR.asset_id, D(60), timestamp=at)
        elif at == 4.0:
            yield Intent(
                self.sid, "ROLL", D(60), timestamp=at, kind=IntentKind.PACKAGE,
                legs=(Leg(NEAR.asset_id, D(-1)), Leg(FAR.asset_id, D(1))),
            )  # fmt: skip


@pytest.mark.parametrize(
    ("sends", "cash", "goes"),
    [(WHOLE, 1_000, True), (AS_LEGS, 1_000, False), (AS_LEGS, 1_300, True)],
)
def test_an_account_has_to_carry_each_leg_alone_where_it_may_be_all_there_is(
    sends: PackagesAtVenue, cash: int, goes: bool
) -> None:
    """Sixty contracts at 10 each, rolled: together they ask 600 as before, and apart 1,200."""

    wide = replace(permissive_risk_limits(), margin=MarginLimit(D(100)))
    settled = settings(
        ["S"], sends, instruments=registry_of(NEAR, FAR), starting_cash=D(cash), risk_limits=wide
    )
    venue, strategy = Floor(), Rolls("S")
    state = opened((strategy,), venue, settings=settled)
    for at in (2.0, 3.0, 4.0):
        for record in (NEAR, FAR):
            state, _ = LiveSession.advance(
                state, MarketRecord("DS", at, shown(record, at, "100")), context_factory, venue
            )
        state, _, _ = LiveSession.close_slice(state, venue, context_factory, at)
        if at == 2.0:
            (bought,) = state.run.working_orders
            filled = [trade(bought, "X", "60", "100", 2.5)]
            state, _ = LiveSession.apply_venue_events(state, filled)
    told = state.run.pipeline.strategy.events
    refused = [each.reason for each in told if isinstance(each, PackageRefused)]
    assert bool(state.run.working_orders) is goes is not bool(refused)
    assert goes or "below its initial margin" in refused[0]


@pytest.mark.parametrize(("sends", "goes"), [(WHOLE, True), (AS_LEGS, False)])
def test_a_limit_that_only_the_legs_together_keep_to_refuses_them_apart(
    sends: PackagesAtVenue, goes: bool
) -> None:
    """Two hundred of A bought against a hundred of B sold: net 5,000, and 20,000 for a time."""

    limits = permissive_risk_limits()
    narrow = replace(limits, exposure=replace(limits.exposure, max_net_exposure=D(10_000)))
    venue, strategy = Floor(), Spreads({2.0: [(100, None)]}, label="APART")
    state, _ = instant(session(strategy, venue, sends, risk_limits=narrow), venue, 2.0)
    refused = [e for e in state.run.pipeline.strategy.events if isinstance(e, PackageRefused)]
    assert bool(state.run.working_orders) is goes is not bool(refused)
    assert goes or "as an order of its own, which this run sends it as" in refused[0].reason


def test_what_a_venue_does_with_a_package_is_one_of_three() -> None:
    with pytest.raises(RuntimeValidationError, match="packages_at_venue is a PackagesAtVenue"):
        replace(settings(["S"], WHOLE).pipeline, packages_at_venue="whole")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# What an adapter is given, and the reference one
# --------------------------------------------------------------------------- #


def order(handle: str, side: Side, units: int, symbol: str = "X") -> BrokerOrder:
    return BrokerOrder(
        handle, f"OMS-{handle}", symbol, side, OrderType.MARKET, D(units), D(10), D(0), D(0),
        BrokerOrderStatus.PENDING_SUBMIT, 1.0, 1.0,
    )  # fmt: skip


BOUGHT, SOLD = order("1", Side.BUY, 4), order("2", Side.SELL, 2, "Y")


def test_a_package_that_is_none_is_refused() -> None:
    two = (BOUGHT, SOLD)
    assert BrokerPackage("P", "L", D(-2), two).ratios == (D(-2), D(1))
    one, nothing = D(2), D(0)
    made: list[tuple[str, Callable[[], BrokerPackage]]] = [
        ("has an identifier", lambda: BrokerPackage("", "L", one, two)),
        ("traded a number of times", lambda: BrokerPackage("P", "L", nothing, two)),
        ("traded a number of times", lambda: BrokerPackage("P", "L", D("NaN"), two)),
        ("two legs or more", lambda: BrokerPackage("P", "L", one, two[:1])),
        ("share a handle", lambda: BrokerPackage("P", "L", one, (two[0], two[0]))),
        ("a finite price", lambda: BrokerPackage("P", "L", one, two, D("Infinity"))),
    ]
    for said, wrong in made:
        with pytest.raises(BrokerValidationError, match=said):
            wrong()


def test_the_reference_fills_one_at_the_market_and_keeps_one_with_a_limit() -> None:
    venue = PaperPackageBroker(FREE)
    assert isinstance(venue, PackageBroker) and not isinstance(PaperBroker(FREE), PackageBroker)
    state, _ = venue.connect(BrokerEngine.initialize("PAPER", CASH, "USD"), 1.0)
    two = (BOUGHT, SOLD)
    state, events = venue.submit_package(state, BrokerPackage("P", "L", D(2), two), 2.0)
    assert [type(e).__name__ for e in events] == [
        "OrderSubmitted", "OrderAccepted", "ExecutionReceived",
    ] * 2  # fmt: skip
    assert {s: p.quantity for s, p in state.positions.items()} == {"X": 4, "Y": -2}
    later = (order("3", Side.BUY, 4), order("4", Side.SELL, 2, "Y"))
    rests, events = venue.submit_package(state, BrokerPackage("Q", "L", D(2), later, D(10)), 3.0)
    assert len(events) == 4 and rests.positions == state.positions
    assert {rests.orders[h].status.name for h in ("3", "4")} == {"ACCEPTED"}
    # One leg it cannot take, and it takes neither.
    unfit = BrokerPackage("R", "L", D(2), (order("5", Side.BUY, 1), BOUGHT))
    with pytest.raises(BrokerValidationError, match="Duplicate"):
        venue.submit_package(rests, unfit, 4.0)
