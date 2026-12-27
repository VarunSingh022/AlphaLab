"""A strategy is shown its working orders as they were placed, restored or not (V44-F35).

``context.orders`` was built from allocation's contribution ledger, in the
ledger's order. A run keeps that order; a capture did not: the ledger is written
as a JSON object, whose keys are sorted, so a run restored from one showed a
strategy its orders sorted by identifier. A strategy that takes the first to be
its oldest -- withdraws it, say, to make room for the next -- then acted
differently from the run it was captured from. The order is the OMS's now, which
a capture writes as a list.

Since v4.4 the view is read when a strategy asks it something, too: every record
of a run with orders resting rebuilt all of them, for every strategy, whether or
not anybody looked. These tests hold the view to what one built from the same
shares says, and count what a record reads.

And a run's :attr:`~alphalab.runtime.run.RunState.working_orders`, which a live
session reads on every step, is read from the OMS's working orders rather than
from every order the run ever placed (V44-F34).
"""

from __future__ import annotations

import copy
import pickle
from collections.abc import Callable, Iterable
from dataclasses import fields, replace
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from alphalab.backtesting import MarketDataset, PausedReplay, ReplayBacktest, ReplayResult
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.broker import BrokerEngine
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import OrderStatus
from alphalab.execution.policy import ImmediateFill
from alphalab.lifecycle import digest_run
from alphalab.market.record import MarketRecord
from alphalab.oms.book import OrderBook
from alphalab.persistence import deserialize, serialize
from alphalab.runtime import context_views
from alphalab.runtime.context_views import OrderShare, OrderView, order_shares_by_strategy
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.runtime.live import LiveSession
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects, capture, from_primitives, restore
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    quote,
    running_strategy_state,
    sized_quote,
)

D = Decimal
SID = "RESTS"
SEED = 20261224
BID = OrderTerms.limit(D("50"))


def asset(index: int) -> str:
    return str(UUID(int=0xA55E7_000 + index, version=4))


class Rests(BaseStrategy):
    """Bids far below the market in whatever it is shown a quote of, and keeps its contexts."""

    def __init__(self) -> None:
        self.seen: list[StrategyContext] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.seen.append(context)
        return (
            Intent(SID, event.quote.asset_id, D(1), timestamp=event.quote.timestamp, terms=BID),
        )


class MakesRoom(BaseStrategy):
    """Bids in whatever it is quoted, and withdraws its oldest order when three are working."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        orders = context.orders
        if len(orders) >= 3:
            oldest: OrderShare = next(iter(orders))
            yield Intent(SID, oldest.asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL)
        yield Intent(SID, event.quote.asset_id, D(1), timestamp=at, terms=BID)


def view_of(context: StrategyContext) -> OrderView:
    assert isinstance(context.orders, OrderView)
    return context.orders


def resting(count: int, strategy: Rests, assets: int | None = None) -> ExecutionPipelineState:
    """A run with an order resting in each of ``assets`` in turn, ``count`` in all."""

    with id_scope(SEED):
        state = ExecutionPipeline.initialize(
            backtest_config(SID).pipeline, running_strategy_state(SID, strategy), 1.0
        )
        for index in range(count):
            record = sized_quote(asset(index % (assets or count)), 2.0 + index, D(100), D(1000))
            state = ExecutionPipeline.process_record(
                state, MarketRecord(f"R-{index}", record.timestamp, record), context_factory
            ).state
    return state


def through_json(state: ExecutionPipelineState, strategy: BaseStrategy) -> ExecutionPipelineState:
    objects = RuntimeObjects(
        sizing_model=state.config.sizing_model,
        simulator=state.config.simulator,
        strategies={SID: strategy},
        instruments=state.config.instruments,
    )
    return restore(from_primitives(deserialize(serialize(capture(state)))), objects)


# --------------------------------------------------------------------------- #
# As placed, restored or not
# --------------------------------------------------------------------------- #


def test_a_restored_run_shows_the_orders_as_they_were_placed() -> None:
    strategy = Rests()
    state = resting(8, strategy)
    placed = [order.order_id for order in state.oms.orders.orders()]
    # The order the test is about: not the one a sorted ledger gives.
    assert placed != sorted(placed, key=lambda order_id: str(order_id.value))

    restored = through_json(state, strategy)

    for each in (state, restored):
        shares = order_shares_by_strategy(each.oms, each.allocation)[SID]
        assert [share.order.order_id for share in shares] == placed


def test_a_strategy_that_withdraws_its_oldest_order_does_so_after_any_pause() -> None:
    # Assets shown out of the order of their identifiers, so no sorted reading passes.
    shown = (4, 1, 6, 3, 0, 5, 2, 7, 4, 6, 1, 3)
    dataset = MarketDataset.of(
        "ROOM", [quote(asset(a), 2.0 + i, D(100)) for i, a in enumerate(shown)]
    )

    def replay(**kwargs: Any) -> Any:
        return ReplayBacktest.run(
            backtest_config(SID),
            dataset,
            running_strategy_state(SID, MakesRoom()),
            context_factory,
            **kwargs,
        )

    whole = replay()
    assert isinstance(whole, ReplayResult)
    expected = digest_run(whole.backtest).result_id
    cancelled = [
        shown.index(next(a for a in range(8) if asset(a) == order.asset_id))
        for order in whole.backtest.state.oms.orders.orders()
        if order.status.value == "cancelled"
    ]
    assert len(cancelled) >= 8, "the strategy made room"

    for pause in range(1, len(shown)):
        paused = replay(pause_when=lambda run, at=pause: run.records_replayed >= at)
        assert isinstance(paused, PausedReplay)
        payload = dict(deserialize(serialize(capture_replay(paused))))
        config = backtest_config(SID).pipeline
        objects = RuntimeObjects(
            config.sizing_model, config.simulator, {SID: MakesRoom()}, config.instruments
        )
        restored = restore_replay(
            replay_from_primitives(payload), RunObjects(objects, ImmediateFill()), dataset
        )
        result = ReplayBacktest.resume(restored, context_factory)
        assert isinstance(result, ReplayResult)
        assert digest_run(result.backtest).result_id == expected, f"paused after {pause}"


# --------------------------------------------------------------------------- #
# Read when asked, and the same as one built from the same shares
# --------------------------------------------------------------------------- #


def test_the_view_says_what_one_built_from_the_same_shares_says() -> None:
    strategy = Rests()
    resting(9, strategy, assets=4)
    view = view_of(strategy.seen[-1])
    built = OrderView(tuple(view_of(strategy.seen[-1])))

    assert len(built) == 8
    for index in range(5):
        assert view.for_asset(asset(index)) == built.for_asset(asset(index))
        assert view.net_quantity(asset(index)) == built.net_quantity(asset(index))
    assert view.for_asset(asset(0)) == tuple(s for s in built if s.asset_id == asset(0))
    assert len(view.for_asset(asset(0))) == 2 and view.net_quantity(asset(0)) == D(2)
    assert view.for_asset(asset(4)) == () and view.net_quantity(asset(4)) == D(0)
    assert view == built and built == view
    assert repr(view) == repr(built)
    assert (len(view), bool(view), list(view), view.shares) == (8, True, list(built), built.shares)
    assert [field.name for field in fields(view)] == ["shares"]
    assert type(view) is OrderView
    assert replace(view, shares=()) == OrderView()


def pickled(view: OrderView) -> OrderView:
    made: OrderView = pickle.loads(pickle.dumps(view))
    return made


@pytest.mark.parametrize("make", [copy.copy, copy.deepcopy, pickled])
def test_a_view_is_copied_and_pickled_as_the_shares_it_shows(
    make: Callable[[OrderView], OrderView],
) -> None:
    strategy = Rests()
    resting(4, strategy)
    for asked_before in (False, True):
        view = view_of(strategy.seen[-1])
        if asked_before:
            assert len(view) == 3
        made = make(view)
        assert type(made) is OrderView
        assert made == view and len(made) == 3


def test_a_view_kept_after_its_event_still_shows_that_event() -> None:
    strategy = Rests()
    resting(6, strategy)
    # Asked only now, after the run went on: one more order had been placed at each.
    assert [len(view_of(context)) for context in strategy.seen] == [0, 1, 2, 3, 4, 5]
    assert [view_of(c).net_quantity(asset(1)) for c in strategy.seen] == [0, 0, 1, 1, 1, 1]


def test_a_view_has_no_attribute_it_does_not_name() -> None:
    strategy = Rests()
    resting(2, strategy)
    for view in (OrderView(), view_of(strategy.seen[-1])):
        with pytest.raises(AttributeError, match="'OrderView' object has no attribute 'submit'"):
            _ = view.submit  # type: ignore[attr-defined]


def test_a_record_reads_no_order_nobody_asks_about(monkeypatch: pytest.MonkeyPatch) -> None:
    read: list[int] = []
    shares_of = context_views._shares_of

    def counted(oms: Any, allocation: Any, orders: Iterable[Any]) -> Any:
        chosen = tuple(orders)
        read.append(len(chosen))
        return shares_of(oms, allocation, chosen)

    monkeypatch.setattr(context_views, "_shares_of", counted)
    strategy = Rests()
    resting(40, strategy)
    assert read == [], "forty records, up to thirty-nine orders resting, and nobody asked"

    last = view_of(strategy.seen[-1])
    assert last.net_quantity(asset(3)) == D(1)
    assert read == [1], "one asset's orders, for a question about one asset"
    assert len(last) == 39 and bool(last) and len(tuple(last)) == 39
    assert read == [1, 39], "all of them once, however often it is asked"


class Bids(BaseStrategy):
    """Bids ``units`` in whatever it is quoted, at a price that tells its orders from others'."""

    def __init__(self, name: str, units: int) -> None:
        self.name, self.units = name, units

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at, shown = event.quote.timestamp, event.quote.asset_id
        # Unlike terms, so each rests an order of its own beside the other's.
        terms = OrderTerms.limit(D(50 + self.units))
        return (Intent(self.name, shown, D(self.units), timestamp=at, terms=terms),)


def test_a_strategy_sees_its_own_share_of_an_assets_orders_and_no_others() -> None:
    names = (SID, "ANOTHER")
    runtime = create_runtime()
    running = {}
    for units, name in enumerate(names, 1):
        strategy = Bids(name, units)
        runtime = register_strategy(runtime, name, strategy)
        running[name] = running_strategy_state(name, strategy).strategies[name]
    state = ExecutionPipeline.initialize(
        backtest_config(SID).pipeline, replace(runtime, strategies=running), 1.0
    )
    for index in range(4):
        record = sized_quote(asset(index % 2), 2.0 + index, D(100), D(1000))
        state = ExecutionPipeline.process_record(
            state, MarketRecord(f"R-{index}", record.timestamp, record), context_factory
        ).state
    assert len(state.oms.active_orders) == 8

    working = context_views._WorkingOrders(state.oms, state.allocation)
    for units, name in enumerate(names, 1):
        view = OrderView._over(working, name)
        for index in range(2):
            assert [share.quantity for share in view.for_asset(asset(index))] == [D(units)] * 2
            assert view.net_quantity(asset(index)) == D(2 * units)
        assert [share.quantity for share in view] == [D(units)] * 4


@pytest.mark.parametrize("gone", ["closed", "removed"])
def test_a_view_does_not_outlive_the_order_it_describes(gone: str) -> None:
    """A contribution that survives its order shows nothing, whatever still names the order."""

    state = resting(3, Rests())
    first, *others = state.oms.active_orders
    book = state.oms.orders
    without = (
        book.replace(replace(book.find(first), status=OrderStatus.CANCELLED))
        if gone == "closed"
        else book.remove(first)
    )
    oms = replace(state.oms, orders=without)
    assert first in oms.active_orders and str(first.value) in state.allocation.contributions

    shares = order_shares_by_strategy(oms, state.allocation)[SID]
    assert [share.order.order_id for share in shares] == others
    view = OrderView._over(context_views._WorkingOrders(oms, state.allocation), SID)
    assert view.for_asset(asset(0)) == () and view.net_quantity(asset(0)) == D(0)
    assert [share.order.order_id for share in view] == others


def test_the_strategies_of_one_event_index_the_orders_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    shares = context_views.order_shares_by_strategy

    def counted(oms: Any, allocation: Any) -> Any:
        calls.append(1)
        return shares(oms, allocation)

    monkeypatch.setattr(context_views, "order_shares_by_strategy", counted)
    strategy = Rests()
    state = resting(3, strategy)
    working = context_views._WorkingOrders(state.oms, state.allocation)
    views = [OrderView._over(working, name) for name in (SID, "ANOTHER", "A THIRD")]
    assert [len(view) for view in views] == [3, 0, 0]
    assert calls == [1]


# --------------------------------------------------------------------------- #
# A run's working orders (V44-F34)
# --------------------------------------------------------------------------- #


def test_a_live_session_steps_without_walking_the_order_book(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(self: OrderBook) -> Any:
        raise AssertionError("every order the run ever placed was read")

    plan = {2.0 + index: D(2) for index in range(6)}
    venue = live._Venue()
    state = LiveSession.initialize(
        live._config(),
        running_strategy_state(live._STRATEGY, ScriptedStrategy(live._STRATEGY, live._ASSET, plan)),
        BrokerEngine.initialize("VENUE-X", D("1000000"), "USD"),
        live._ROUTING,
    )
    state, _ = LiveSession.connect(state, venue, 1.5)
    with monkeypatch.context() as patched:
        for name in ("open_orders", "orders"):
            patched.setattr(OrderBook, name, refuse)
        for index in range(6):
            at = 2.0 + index
            payload = sized_quote(live._ASSET, at, D(100), D(1000))
            state, _ = LiveSession.advance(
                state, MarketRecord(f"R-{index}", at, payload), context_factory, venue
            )
        working = state.run.working_orders
        assert len(state.unrouted_orders) + len(state.orders_at_venue) == 6
    # The same orders, in the same order, as the book's own reading of itself.
    assert working == tuple(state.run.pipeline.oms.orders.open_orders())
    assert len(working) == 6
