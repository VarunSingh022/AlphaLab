"""A live session books what its venue reports, whatever its cash (V44-F59).

A venue is the authority on what traded. An order sent for all the cash fills a cent
higher, or its commission is the one thing the cash was not kept for, and the trade has
happened. Until v4.4 settling it raised ``InsufficientFundsError``: the book could never
hold the trade, and :meth:`~alphalab.runtime.live.LiveSession.advance`, given the fill, went
no further. A fill of an order the run had ended -- a cancel and a fill that crossed --
raised ``InvalidTransitionError`` and took every fill reported with it.

What a trade cost is now booked, and what the cash does not cover is a debit: nothing more
may be bought until it is made good. The crossed fill is the break the broker layer has
always called it. The oracle is an account kept outside the engine, from the venue's own
reports.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.broker.broker import BrokerEngine
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.reconciliation import ExecutionOutcome
from alphalab.common.ids import id_scope
from alphalab.core.enums import AssetType, OrderStatus, Side
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.runtime.broker_routing import RoutingConfig, broker_order_id_for
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_fx_booking as fx
from tests.integration import test_live_currencies as currencies
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import (
    context_factory,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
STRATEGY = "BELIEVES"
SHARE = InstrumentRecord("SHRE", AssetType.EQUITY, "XNAS", "USD")
OTHER = InstrumentRecord("OTHR", AssetType.EQUITY, "XNAS", "USD")


class Orders(BaseStrategy):
    """What ``plan`` says to buy or sell, in units, at each quote's instant."""

    def __init__(self, plan: dict[float, Sequence[tuple[InstrumentRecord, str]]]) -> None:
        self.plan = plan

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        return tuple(
            Intent(STRATEGY, record.asset_id, D(units), timestamp=at, kind=IntentKind.DELTA)
            for record, units in self.plan.get(at, ())
        )


def session(cash: str, strategy: BaseStrategy) -> tuple[LiveRunState, live._Venue]:
    """A session with ``cash`` and a venue that takes orders and reports their fills later."""

    base = pipeline_config(STRATEGY, starting_cash=D(cash))
    config = RunConfig(
        pipeline=replace(
            base,
            instruments=registry_of(SHARE, OTHER),
            routing=ExecutionRouting.EXTERNAL,
            budget=replace(
                base.budget,
                global_capital=D(1_000_000),
                maximum_exposure=D(1_000_000),
                strategy_budgets={STRATEGY: D(1_000_000)},
            ),
        ),
        mode=ExecutionMode.LIVE,
        seed=59,
        start_timestamp=1.0,
        compile_analytics=False,
    )
    venue = live._Venue()
    state = LiveSession.initialize(
        config,
        running_strategy_state(STRATEGY, strategy),
        BrokerEngine.initialize("VENUE-X", D(cash), "USD"),
        RoutingConfig(venue="VENUE-X", currency="USD"),
    )
    state, _ = LiveSession.connect(state, venue, 1.5)
    return state, venue


def shown(state: LiveRunState, venue: Any, at: float, record: InstrumentRecord, price: str) -> Any:
    market = MarketRecord("DS", at, quote(record.asset_id, at, D(price)))
    return LiveSession.advance(state, market, context_factory, venue)


def fill(
    order: OMSOrder, name: str, units: str, price: str, fee: str = "0", at: float = 2.5
) -> BrokerExecution:
    return BrokerExecution(
        name, broker_order_id_for(order), order.asset_id, D(units), D(price), D(fee), at
    )


def cash(state: LiveRunState, currency: str = "USD") -> Decimal:
    return state.run.pipeline.portfolio.cash.balance(currency)


# --------------------------------------------------------------------------- #
# What the cash does not cover
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("price", "fee", "left"),
    [
        ("100", "0", "0"),  # sent for all of it, and filled so
        ("100", "1", "-1"),  # the commission is the one thing nothing was kept for
        ("100.01", "0", "-0.1"),
        ("104", "5", "-45"),
        ("99", "0.5", "9.5"),
    ],
)
def test_a_purchase_is_booked_at_what_the_venue_charged(price: str, fee: str, left: str) -> None:
    strategy = Orders({2.0: ((SHARE, "10"),), 4.0: ((OTHER, "1"),), 6.0: ((SHARE, "-10"),)})
    state, venue = session("1000", strategy)
    state, _ = shown(state, venue, 2.0, SHARE, "100")
    (order,) = state.run.working_orders

    # Delivered with the next record, as a session delivers it, and the session goes on.
    market = MarketRecord("DS", 3.0, quote(SHARE.asset_id, 3.0, D("100")))
    state, step = LiveSession.advance(
        state, market, context_factory, venue, executions=[fill(order, "X-1", "10", price, fee)]
    )
    assert [each.booked for each in step.settled] == [True]
    held = state.run.pipeline.portfolio.positions[SHARE.asset_id]
    assert (held.quantity, held.average_cost, cash(state)) == (D(10), D(price), D(left))
    # A debit is no money to buy with: five dollars of it are refused.
    state, _ = shown(state, venue, 4.0, OTHER, "5")
    assert state.run.pipeline.risk.history[-1].approved is (D(left) >= 5)
    # It is the account's to make good, by what it sells as by anything else.
    state, _ = shown(state, venue, 6.0, SHARE, "100")
    sale = next(o for o in state.run.working_orders if o.side is Side.SELL)
    state, (sold,) = LiveSession.settle(state, [fill(sale, "X-2", "10", "100", at=6.5)])
    assert sold.booked and cash(state) == D(left) + 1000


def test_a_child_of_a_plan_is_booked_so_too() -> None:
    venue = live._Venue()
    state, parent = live._parent_worked_in_children(venue)
    dear = replace(live._child_fill(parent, 1, "4", 3.5), fill_price=D(500_000))

    state, (settled,) = LiveSession.settle(state, [dear])

    assert settled.booked
    before = state.run.config.pipeline.starting_cash
    assert cash(state) == before - 4 * D(500_000) - D("0.01") < 0


@pytest.mark.parametrize("quantity", ["100000", "-100000"])
def test_both_ways_round_a_currency_deal_owes_the_leg_it_pays(quantity: str) -> None:
    """Euros bought for more dollars than the account has; and sold when half have gone."""

    trader = fx.Trader({(fx.WED, fx.SPOT.asset_id): D(quantity)})
    base = currencies.config(records=(fx.SPOT,), strategy_id="S")
    run = replace(
        base,
        pipeline=replace(base.pipeline, calendars=fx.CALENDARS, starting_cash=D(109_200)),
    )
    venue = live._Venue()
    with id_scope(7):
        state = LiveSession.initialize(
            run,
            running_strategy_state("S", trader),
            BrokerEngine.initialize("XFXV-SIM", D(109_200), "USD"),
            RoutingConfig(venue="XFXV-SIM", currency="USD"),
        )
        selling = quantity.startswith("-")
        if selling:
            funded = ExecutionPipeline.fund(state.run.pipeline, D(100_000), "EUR", fx.WED, fx.RATES)
            state = replace(state, run=replace(state.run, pipeline=funded))
        state, _ = LiveSession.connect(state, venue, fx.WED - 1)
        priced = MarketRecord("DS", fx.WED, quote(fx.SPOT.asset_id, fx.WED, D("1.0912")))
        state, _ = LiveSession.advance(state, priced, context_factory, venue, rates=fx.RATES)
        (order,) = state.run.working_orders
        if selling:
            spent, _ = ExecutionPipeline.convert_cash(
                state.run.pipeline, D(50_000), "EUR", "USD", fx.RATES, fx.WED + 0.5
            )
            state = replace(state, run=replace(state.run, pipeline=spent))
        had = {each: cash(state, each) for each in ("USD", "EUR")}
        size, sign = D(quantity).copy_abs(), 1 if D(quantity) > 0 else -1
        deal = fill(order, "X-1", str(size), "1.0950", "25", at=fx.WED + 1)
        state, (settled,) = LiveSession.settle(state, [deal], fx.RATES)

    assert settled.booked
    assert cash(state, "EUR") == had["EUR"] + sign * size
    assert cash(state, "USD") == had["USD"] - sign * size * D("1.0950") - 25
    assert min(cash(state, "EUR"), cash(state, "USD")) < 0


def test_a_purchase_in_a_currency_the_account_holds_none_of_is_owed_in_it() -> None:
    """No conversion is made for it: it is the account's to make (ADR-0035)."""

    state = currencies.filled("EUR", currencies.config())
    pipeline, order = currencies.at_the_venue(currencies.config())
    (report,) = state.run.pipeline.execution.history
    emptied, _ = ExecutionPipeline.convert_cash(
        pipeline, pipeline.portfolio.cash.balance("EUR"), "EUR", "USD", currencies.RATES, 2.1
    )
    booked, fills, _ = ExecutionPipeline.apply_execution_report(
        emptied, order, replace(report, order_id=str(order.order_id.value)), currencies.RATES
    )
    assert len(fills) == 1 and emptied.portfolio.cash.balance("EUR") == 0
    assert booked.portfolio.cash.balance("EUR") == D(-1_002)


def test_a_session_in_debit_is_saved_and_goes_on() -> None:
    venue = live._Venue()
    state, parent = live._parent_worked_in_children(venue)
    dear = replace(live._child_fill(parent, 1, "4", 3.5), fill_price=D(500_000))
    state, _ = LiveSession.settle(state, [dear])

    restored = live._round_trip(state)
    assert cash(restored) == cash(state) < 0
    last = live._child_fill(parent, 2, "6", 4.5)
    assert live._round_trip(restored).run.pipeline.portfolio == restored.run.pipeline.portfolio
    again, settled = LiveSession.settle(restored, [last])
    # The second child was never sent: a break, and nothing raised.
    assert [each.decision.outcome for each in settled] == [ExecutionOutcome.UNKNOWN_ORDER]
    assert cash(again) == cash(state)


# --------------------------------------------------------------------------- #
# A fill of what the run had ended
# --------------------------------------------------------------------------- #


def test_a_fill_of_an_order_the_run_had_ended_is_a_break_and_holds_up_no_other() -> None:
    state, venue = session("100000", Orders({2.0: ((SHARE, "10"), (OTHER, "20"))}))
    state, _ = shown(state, venue, 1.8, OTHER, "50")
    state, _ = shown(state, venue, 2.0, SHARE, "100")
    ended, kept = state.run.working_orders
    pipeline = ExecutionPipeline.apply_terminal_outcome(
        state.run.pipeline, ended, OrderStatus.CANCELLED, 2.2
    )
    state = replace(state, run=replace(state.run, pipeline=pipeline))
    crossed, other = fill(ended, "X-1", "10", "100"), fill(kept, "X-2", "20", "50")

    state, (refused, booked) = LiveSession.settle(state, [crossed, other])

    assert refused.decision.outcome is ExecutionOutcome.TERMINAL_ORDER
    assert f"ended order {ended.order_id.value} (cancelled)" in refused.decision.reason
    assert (refused.booked, booked.booked) == (False, True)
    assert [each.execution for each in state.reconciliation.breaks] == [crossed]
    positions = state.run.pipeline.portfolio.positions
    assert set(positions) == {OTHER.asset_id} and cash(state) == D(99_000)
    # The venue-side ledger holds what the venue did, which is what a reconcile compares.
    assert crossed.execution_id in state.broker.executions


def test_a_fill_delivered_again_of_an_order_it_completed_is_still_a_repeat() -> None:
    state, venue = session("100000", Orders({2.0: ((SHARE, "10"),)}))
    state, _ = shown(state, venue, 2.0, SHARE, "100")
    (order,) = state.run.working_orders
    once = fill(order, "X-1", "10", "100")
    state, _ = LiveSession.settle(state, [once])
    after, (again,) = LiveSession.settle(state, [once])

    assert again.decision.outcome is ExecutionOutcome.DUPLICATE and not again.booked
    assert not after.reconciliation.breaks and cash(after) == cash(state) == D(99_000)


# --------------------------------------------------------------------------- #
# A long session, against an account kept outside the engine
# --------------------------------------------------------------------------- #


SLIPS = ("0.99", "1", "1.02")


def _long_session(seed: int) -> Decimal:
    """Orders for all the account has, filled in parts at prices that moved, fees on each.

    Held to the outside account after every record; the least cash it came to is returned.
    """

    draw = random.Random(seed)
    strategy = Orders({})
    state, venue = session("5000", strategy)
    outside = {"cash": D(5_000), SHARE.asset_id: D(0), OTHER.asset_id: D(0)}
    prices = {SHARE.asset_id: D(100), OTHER.asset_id: D(40)}
    waiting: dict[str, tuple[OMSOrder, Decimal]] = {}
    numbered = 0
    lowest = D(5_000)
    for n in range(60):
        at = 2.0 + n
        record = draw.choice((SHARE, OTHER))
        moved = prices[record.asset_id] * D(draw.choice(("0.97", "1", "1.03")))
        prices[record.asset_id] = moved.quantize(D("0.01"))
        price = prices[record.asset_id]
        held = outside[record.asset_id]
        if draw.random() < 0.6:
            able = int(max(outside["cash"], D(0)) / price)
            size = able if draw.random() < 0.7 else -int(held)
            if size:
                strategy.plan[at] = ((record, str(size)),)
        arrived = []
        for name, (order, left) in list(waiting.items()):
            part = left if draw.random() < 0.6 else (left / 2).to_integral_value()
            if draw.random() < 0.5 or not part:
                continue
            numbered += 1
            paid = (prices[order.asset_id] * D(draw.choice(SLIPS))).quantize(D("0.01"))
            fee = D(draw.choice(("0", "1.25")))
            arrived.append(fill(order, f"X-{numbered}", str(part), str(paid), str(fee), at - 0.5))
            sign = 1 if order.side is Side.BUY else -1
            outside["cash"] -= sign * part * paid + fee
            outside[order.asset_id] += sign * part
            waiting[name] = (order, left - part)
            if left == part:
                del waiting[name]
        draw.shuffle(arrived)
        market = MarketRecord("DS", at, quote(record.asset_id, at, price))
        state, step = LiveSession.advance(state, market, context_factory, venue, executions=arrived)
        assert all(each.booked for each in step.settled)
        for order in state.run.working_orders:
            name = str(order.order_id.value)
            waiting.setdefault(name, (order, order.remaining_quantity))
        book = state.run.pipeline.portfolio
        assert book.cash.balance("USD") == outside["cash"]
        for each in (SHARE, OTHER):
            position = book.positions.get(each.asset_id)
            assert (D(0) if position is None else position.quantity) == outside[each.asset_id]
        lowest = min(lowest, outside["cash"])
    assert numbered > 5 and not state.reconciliation.breaks
    return lowest


def test_a_session_agrees_with_its_venue_whatever_it_is_charged() -> None:
    lowest = [_long_session(seed) for seed in range(12)]
    assert sum(each < 0 for each in lowest) >= 9
