"""Transitions that ran back to back share one switch; a fill builds one execution state (TD-138).

After a fill the step recorded it in the allocation ledger and applied its
execution, and resynced the risk state's net asset value and refresh -- four
transitions, each switching to a fresh copy of the accounting context. The
first of each pair changes no context, so the second computes the same in the
first's copy, and one switch serves each pair. Cash and exposure are still
summed in the caller's context, as before: a strategy that changes the context
changes them exactly as it did (``test_spine_context_switches_td137``'s pinned
run). ``ExecutionEngine.simulate`` built a state holding the submission alone
and then the full fill's on top of it; it now builds the second directly.
Allocation reads its budget once and parses no literal on each call.
"""

from __future__ import annotations

import decimal
from decimal import Decimal, localcontext

import pytest

from alphalab.allocation import AllocationConstraints, CapitalBudget, FixedQuantitySizing
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import BudgetExceeded
from alphalab.allocation.state import AllocationState
from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.enums import Side
from alphalab.execution.engine import ExecutionEngine
from alphalab.execution.events import ExecutionSubmitted
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import ExecutionState
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.fx import NO_RATES
from alphalab.portfolio.nav import NAVCalculator
from alphalab.risk.engine import RiskEngine
from alphalab.risk.margin import MarginStatus
from alphalab.runtime._pipeline import reports, risk_sync
from alphalab.runtime._pipeline.risk_sync import _risk_exposure
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.strategy.events import Intent
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    running_strategy_state,
)

STRATEGY = "00000000-0000-4000-8000-000000000138"
ASSET = "00000000-0000-4000-8000-000000000139"
PLAN = {2.0: Decimal("10"), 3.0: Decimal("-4"), 4.0: Decimal("1.5")}


def _traded() -> ExecutionPipelineState:
    """A pipeline that bought ten, sold four and bought one and a half."""

    with use_id_source(DeterministicIdSource(138)):
        state = ExecutionPipeline.initialize(
            pipeline_config(STRATEGY),
            running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, PLAN)),
            1.0,
        )
        for index, mid in enumerate((Decimal("101.37"), Decimal("99.11"), Decimal("100.03"))):
            state = ExecutionPipeline.process_quote(
                state, quote(ASSET, 2.0 + index, mid), context_factory
            ).state
    return state


def _reserved() -> tuple[AllocationState, str]:
    """The traded pipeline's allocation with one more order reserved, and the order's id."""

    state = _traded()
    intent = Intent(strategy_id=STRATEGY, instrument=ASSET, target=Decimal("2.5"), timestamp=5.0)
    with use_id_source(DeterministicIdSource(1)):
        allocation, requests = AllocationEngine.allocate(
            state.allocation,
            (intent,),
            state.market_prices,
            state.config.sizing_model,
            state.config.allocation_constraints,
            5.0,
        )
    assert len(requests) == 1 and requests[0].order_id in allocation.reservations
    return allocation, requests[0].order_id


@pytest.mark.parametrize("hostile", [False, True])
@pytest.mark.parametrize("filled", [Decimal("2.5"), Decimal("1.25")])
def test_a_fill_allocated_in_one_switch_is_the_two_transitions(
    hostile: bool, filled: Decimal
) -> None:
    allocation, order_id = _reserved()
    notional = filled * Decimal("100.0371")
    with localcontext() as caller:
        if hostile:
            caller.prec = 3
            caller.rounding = decimal.ROUND_DOWN
        with use_id_source(DeterministicIdSource(5)):
            merged = reports._fill_allocated(allocation, order_id, ASSET, filled, notional, 5.0)
        with use_id_source(DeterministicIdSource(5)):
            separate = AllocationEngine.apply_execution(
                AllocationEngine.record_fill(allocation, order_id, ASSET, filled, notional),
                order_id,
                notional,
                5.0,
            )
    assert merged == separate
    assert merged != allocation, "the fill moved the ledger"


@pytest.mark.parametrize("hostile", [False, True])
def test_net_asset_value_and_the_refresh_in_one_switch_are_the_two_transitions(
    hostile: bool,
) -> None:
    state = _traded()
    portfolio = PortfolioEngine.apply_fill(
        state.portfolio, ASSET, Decimal("3.333"), Decimal("101.37"), Decimal("1.17"), 6.0, "USD"
    )
    exposure = _risk_exposure(portfolio, state.config.instruments)
    cash = Decimal("123456.78")
    with localcontext() as caller:
        if hostile:
            caller.prec = 3
            caller.rounding = decimal.ROUND_DOWN
        with use_id_source(DeterministicIdSource(2)):
            merged = risk_sync._valued_and_refreshed(
                state.risk, portfolio, "USD", NO_RATES, 6.0, exposure, cash
            )
        with use_id_source(DeterministicIdSource(2)):
            nav = NAVCalculator.calculate(portfolio.cash, portfolio.positions, "USD", NO_RATES, 6.0)
            margin = MarginStatus(available_margin=nav, margin_used=exposure.gross_exposure)
            separate = RiskEngine.refresh(
                state.risk, exposure=exposure, margin=margin, nav=nav, cash=cash, timestamp=6.0
            )
    assert merged == separate
    assert merged.current_nav == nav and len(str(nav).replace(".", "")) > 3


def _instruction() -> OrderInstruction:
    return OrderInstruction(
        "00000000-0000-4000-8000-00000000013b",
        STRATEGY,
        ASSET,
        Decimal("7"),
        Decimal("101.37"),
        Side.BUY,
        "SIM",
        "USD",
        minor_units=2,
    )


def test_a_simulated_full_fill_is_the_two_states_it_was() -> None:
    simulator = ExecutionSimulator()
    instruction = _instruction()
    start = ExecutionState()
    with use_id_source(DeterministicIdSource(3)):
        direct = ExecutionEngine.simulate(
            start,
            simulator,
            instruction,
            Decimal("7"),
            Decimal("101.37"),
            7.0,
            FillStatus.FULL_FILL,
        )
    with use_id_source(DeterministicIdSource(3)):
        submission = ExecutionSubmitted(
            event_id=ExecutionEngine._create_event_id(),
            timestamp=7.0,
            order_id=instruction.order_id,
            asset_id=instruction.asset_id,
            quantity=instruction.quantity,
            price=instruction.price,
        )
        submitted = evolve(start, events=start.events.append(submission))
        report = simulator.simulate_fill(
            instruction, Decimal("7"), Decimal("101.37"), 7.0, FillStatus.FULL_FILL
        )
        stepwise = ExecutionEngine.execute(submitted, report)
    assert direct == stepwise
    assert [type(event).__name__ for event in direct.events] == [
        "ExecutionSubmitted",
        "ExecutionCompleted",
    ]


@pytest.mark.parametrize(
    "status", [FillStatus.PARTIAL_FILL, FillStatus.REJECTED, FillStatus.EXPIRED]
)
def test_every_other_outcome_still_records_its_submission_first(status: FillStatus) -> None:
    with use_id_source(DeterministicIdSource(4)):
        state = ExecutionEngine.simulate(
            ExecutionState(),
            ExecutionSimulator(),
            _instruction(),
            Decimal("3"),
            Decimal("101.37"),
            7.0,
            status,
        )
    assert type(state.events[0]).__name__ == "ExecutionSubmitted"
    assert len(state.events) == 2


def test_the_budget_read_once_still_holds_back_its_cash_buffer() -> None:
    """Allocation reads ``available_global_capital`` once now: what is left after the buffer."""

    budget = CapitalBudget(
        global_capital=Decimal("1000000.00"),
        maximum_exposure=Decimal("2000000.00"),
        cash_buffer=Decimal("50000.00"),
        strategy_budgets={"S": Decimal("1000000.00")},
    )
    constraints = AllocationConstraints(allow_shorting=True, enforce_integer_quantities=False)
    prices = {"AAPL": Decimal("100.00")}

    def batch(quantity: str) -> tuple[AllocationState, tuple[object, ...]]:
        with use_id_source(DeterministicIdSource(6)):
            return AllocationEngine.allocate(
                AllocationEngine.initialize(budget),
                (Intent("S", "AAPL", Decimal(quantity)),),
                prices,
                FixedQuantitySizing(),
                constraints,
                1.0,
            )

    # 9,600 at 100: inside the global capital, beyond what the buffer leaves.
    refused, orders = batch("9600")
    assert orders == ()
    exceeded = [event for event in refused.events if isinstance(event, BudgetExceeded)]
    assert len(exceeded) == 1 and exceeded[0].available_budget == Decimal("950000.00")
    # 9,500 at 100 commits exactly what the buffer leaves, and is placed.
    placed, orders = batch("9500")
    assert len(orders) == 1 and placed.notional_allocated == Decimal("950000.00")
