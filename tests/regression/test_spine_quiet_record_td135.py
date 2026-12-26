"""A record that asks nothing skips the calls an empty batch leaves undone (v4.3, TD-135).

Most records of a long run ask nothing: no strategy returns an intent. The
step still called every intent-driven stage with the empty batch -- the
cancels, amends and packages, routing, exercises and elections -- and each
returned what it was given; allocation's glue computed positions, working
shares and each asset's grid for a batch that reads none of them. The step now
skips those calls when the batch is empty and uses what each returns for one.
These tests hold every skipped call to that answer, so that a stage which one
day acts on an empty batch fails here rather than going quietly unrun.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.sizing import FixedDollarSizing
from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming, StaticFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.engine import MarketEngine
from alphalab.market.events import MarketEvent
from alphalab.portfolio.fx import NO_RATES, MissingRateError
from alphalab.runtime._pipeline.amendments import _instructions_requested
from alphalab.runtime._pipeline.common import _NO_ROUTING
from alphalab.runtime._pipeline.economics import _working_shares
from alphalab.runtime._pipeline.exercises import _elections_requested, _exercises_requested
from alphalab.runtime._pipeline.risk_checks import _committed_positions
from alphalab.runtime._pipeline.routing import (
    _allocate,
    _budget_prices,
    _instrument_grid,
    _route_requests,
)
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import ElectionMade, Intent, IntentKind
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    equity,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

STRATEGY = "00000000-0000-4000-8000-000000000135"
ASSET = "00000000-0000-4000-8000-000000000136"
POLICY = StaticFill()


def _stepped() -> tuple[ExecutionPipelineState, MarketEvent]:
    """A pipeline that has bought, holding a working-free book, and its next event."""

    strategy = ScriptedStrategy(STRATEGY, ASSET, {2.0: Decimal("10")})
    state = ExecutionPipeline.initialize(
        pipeline_config(STRATEGY), running_strategy_state(STRATEGY, strategy), 1.0
    )
    with use_id_source(DeterministicIdSource(135)):
        for index in range(3):
            state = ExecutionPipeline.process_quote(
                state, quote(ASSET, 2.0 + index, Decimal("100") + index), context_factory
            ).state
    market = MarketEngine.publish_quote(state.market, quote(ASSET, 6.0, Decimal("104")))
    return evolve(state, market=market), market.events[-1]


def test_an_empty_batch_is_cancelled_amended_and_packaged_into_nothing() -> None:
    state, event = _stepped()
    current, ordered, amended = _instructions_requested(
        state, (), 6.0, event=event, policy=POLICY, rates=NO_RATES
    )
    assert current is state
    assert ordered == ()
    assert amended is _NO_ROUTING


def test_an_empty_batch_routes_nothing_and_records_no_unpriced_asset() -> None:
    state, event = _stepped()
    current, routed = _route_requests(state, event, (), (), POLICY, NO_RATES)
    assert current is state
    assert routed == _NO_ROUTING


def test_nothing_asked_is_neither_exercised_nor_elected() -> None:
    state, _ = _stepped()
    assert _exercises_requested(state, (), 6.0, NO_RATES) is state
    assert _elections_requested(state, (), 6.0) is state


def test_an_empty_batch_is_allocated_as_with_every_fact_allocation_reads() -> None:
    state, _ = _stepped()
    prices = dict(state.market_prices)

    with use_id_source(DeterministicIdSource(136)):
        quick = _allocate(state, (), prices, NO_RATES, 6.0)
    lots, minimums, multipliers = _instrument_grid(state, ())
    with use_id_source(DeterministicIdSource(136)):
        full = AllocationEngine.allocate(
            state.allocation,
            (),
            prices,
            state.config.sizing_model,
            state.config.allocation_constraints,
            6.0,
            _budget_prices(state, (), prices, NO_RATES, 6.0),
            positions=_committed_positions(state, ()),
            working=_working_shares(state, ()),
            lots=lots,
            minimum_notionals=minimums,
            multipliers=multipliers,
        )

    assert quick == (*full, ()), "and nothing of it was declined"
    assert quick[1] == ()
    assert len(quick[0].events) == len(state.allocation.events) + 1, "its start is recorded"


def test_a_quiet_record_steps_as_one_that_asked_and_was_refused_nothing() -> None:
    """A run of mostly quiet records keeps every count a record leaves."""

    state, _ = _stepped()
    with use_id_source(DeterministicIdSource(137)):
        for index in range(5):
            result = ExecutionPipeline.process_quote(
                state, quote(ASSET, 6.0 + index, Decimal("104") + index), context_factory
            )
            assert result.intents == () and result.order_requests == ()
            assert result.oms_orders == () and result.execution_reports == ()
            before, state = state, result.state
            assert len(state.allocation.events) == len(before.allocation.events) + 1
            assert len(state.portfolio_snapshots) == len(before.portfolio_snapshots) + 1


UNQUOTED = "00000000-0000-4000-8000-000000000137"


def test_a_batch_whose_every_intent_was_refused_is_still_routed() -> None:
    """Routing records an asset nobody priced although no request reached it (SP72)."""

    strategy = ScriptedStrategy(STRATEGY, ASSET, {2.0: Decimal("1000")}, asset_for={2.0: UNQUOTED})
    config = replace(pipeline_config(STRATEGY), sizing_model=FixedDollarSizing())
    state = ExecutionPipeline.initialize(config, running_strategy_state(STRATEGY, strategy), 1.0)
    with use_id_source(DeterministicIdSource(138)):
        result = ExecutionPipeline.process_quote(
            state, quote(ASSET, 2.0, Decimal("100")), context_factory
        )

    assert [intent.instrument for intent in result.intents] == [UNQUOTED]
    assert result.order_requests == ()
    assert UNQUOTED in result.state.unpriced_assets


class _ElectsOnFill(ScriptedStrategy):
    """Asks nothing of its own on a quote; elects whenever one of its orders fills."""

    def on_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return (
            Intent(
                STRATEGY,
                ASSET,
                Decimal("1"),
                timestamp=event.timestamp,
                kind=IntentKind.ELECT,
                metadata={"action": "TD-135"},
            ),
        )


def test_what_only_a_fills_feedback_asks_is_elected() -> None:
    """A record whose strategies ask nothing still carries out what feedback asked (SP73)."""

    strategy = _ElectsOnFill(STRATEGY, ASSET, {2.0: Decimal("10")})
    config = replace(pipeline_config(STRATEGY), fill_timing=FillTiming.NEXT_EVENT)
    state = ExecutionPipeline.initialize(config, running_strategy_state(STRATEGY, strategy), 1.0)
    with use_id_source(DeterministicIdSource(139)):
        placed = ExecutionPipeline.process_quote(
            state, quote(ASSET, 2.0, Decimal("100")), context_factory
        )
        filled = ExecutionPipeline.process_quote(
            placed.state, quote(ASSET, 3.0, Decimal("101")), context_factory
        )

    assert placed.fills == ()
    assert [fill.quantity for fill in filled.fills] == [Decimal("10")]
    assert [intent.kind for intent in filled.intents] == [IntentKind.ELECT]
    elected = [event for event in filled.state.strategy.events if isinstance(event, ElectionMade)]
    assert [(event.asset_id, event.action) for event in elected] == [(ASSET, "TD-135")]


def test_a_quiet_record_still_refuses_a_budget_price_it_cannot_convert() -> None:
    """An empty batch's budget prices are still read: converting them is what refuses (SP74).

    The run settles USD and EUR, holds nothing in euros, and has no EUR/USD rate:
    the first figure a record must convert is the EUR instrument's price into the
    budget's dollars, which allocation reads whether or not anything was asked.
    """

    sap = InstrumentRecord("SAP", AssetType.EQUITY, "XETR", "EUR")
    apple = equity("AAPL")
    base = pipeline_config(STRATEGY)
    config = replace(
        base,
        currency="USD",
        also_settles=frozenset({"EUR"}),
        budget=base.budget.in_currency("USD"),
        instruments=registry_of(apple, sap),
    )
    quiet = ScriptedStrategy(STRATEGY, apple.asset_id, {})
    state = ExecutionPipeline.initialize(config, running_strategy_state(STRATEGY, quiet), 1.0)

    with pytest.raises(MissingRateError, match="No rate for EUR/USD"):
        ExecutionPipeline.process_quote(
            state, quote(sap.asset_id, 2.0, Decimal("100")), context_factory
        )
