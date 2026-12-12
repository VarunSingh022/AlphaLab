"""A record's pipeline states fused where nothing reads between them (v4.3, WS-15, TD-145).

A record with a fill built twelve pipeline states. Three pairs of them had
nothing between them that read what the first changed:

* a batch of orders took the strategies into one state and the allocation into
  the next, with the instructions step -- cancels, amends, packages, exercises,
  elections, none of them in the batch -- between them doing nothing;
* an approved order took the risk judgement into one state and its acceptance
  into the next, and acceptance reads the configuration and the OMS alone;
* a report took its order's fill into one state, the portfolio it books into
  the next -- which reads nothing of the OMS -- and, the last report of an
  order, its allocation into a third before the fills and trades.

Each pair is one state now. The runs are the runs they were: a run through
the report path as it was, step by step, has the same result_id.
"""

from __future__ import annotations

import itertools
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from alphalab.backtesting.engine import BacktestEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, accounting_context
from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.fill import FillStatus
from alphalab.execution.report import ExecutionReport
from alphalab.lifecycle.reproducibility import digest_run
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.risk.events import RiskApproved
from alphalab.runtime import execution_pipeline
from alphalab.runtime._pipeline import amendments, packages, reports, working
from alphalab.runtime._pipeline.common import _NOT_ORDERS, BUY_IN
from alphalab.runtime._pipeline.economics import _unit_value
from alphalab.runtime._pipeline.margin import _buy_in_charges
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.risk_checks import _released_allocation
from alphalab.runtime._pipeline.values import _in_budget_currency
from alphalab.strategy.events import IntentKind
from tests.integration.harness import context_factory, scripted_run

STRATEGY_ID = "6c1e3b5a-2d4f-4e8a-9b70-1f3a5c7e9d02"
ASSET_ID = "b2d4f6a8-0c1e-4a3b-8d5f-7e9a1c3b5d04"


@pytest.mark.parametrize("size", range(4))
def test_a_batch_instructs_when_any_intent_is_not_an_order(size: int) -> None:
    for kinds in itertools.product(list(IntentKind), repeat=size):
        batch: Any = tuple(SimpleNamespace(kind=kind) for kind in kinds)
        assert amendments._instructs(batch) is any(kind in _NOT_ORDERS for kind in kinds)


def _scripted() -> Any:
    mids = [Decimal("100") + Decimal(i % 5) for i in range(16)]
    plan = {4.0: Decimal(3), 7.0: Decimal(-2), 11.0: Decimal(1), 14.0: Decimal(0)}
    return scripted_run(plan, mids, STRATEGY_ID, ASSET_ID)


def test_every_order_routed_keeps_its_risk_judgement() -> None:
    """An approved order's risk state is taken in with its OMS, in one state.

    Each order the run filled was judged once and approved: its decision is in the
    risk history, and its approval among the risk events under the decision's id.
    """

    config, dataset, strategies = _scripted()
    result = BacktestEngine.run(config, dataset, strategies, context_factory)
    filled = {str(fill.order_id) for fill in result.state.fills}
    decisions = {decision.order_id: decision for decision in result.state.risk.history}
    approvals = {
        event.order_id: event.decision_id
        for event in result.state.risk.events
        if isinstance(event, RiskApproved)
    }
    assert len(filled) == 3, "the plan's three trades"
    assert len(decisions) == len(result.state.risk.history), "each order judged once"
    for order_id in filled:
        decision = decisions.get(order_id)
        assert decision is not None and decision.approved, "its judgement is in the history"
        assert approvals.get(order_id) == decision.decision_id


def test_a_batch_of_orders_is_allocated_without_the_instructions_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[Any, ...]] = []
    real = amendments._instructions_requested

    def spy(state: ExecutionPipelineState, intents: Any, *args: Any, **kwargs: Any) -> Any:
        asked.append(tuple(intents))
        return real(state, intents, *args, **kwargs)

    monkeypatch.setattr(execution_pipeline, "_instructions_requested", spy)
    config, dataset, strategies = _scripted()
    result = BacktestEngine.run(config, dataset, strategies, context_factory)
    assert len(result.fills) >= 3, "the strategy's orders were placed and filled"
    # Before TD-145 every record whose strategy asked for an order passed its batch here.
    assert not [batch for batch in asked if batch and not amendments._instructs(batch)]


def _reference_apply_reports(
    state: ExecutionPipelineState,
    order: OMSOrder,
    reports_: tuple[ExecutionReport, ...],
    rates: FxRates = NO_RATES,
) -> tuple[ExecutionPipelineState, tuple[CoreFill, ...], tuple[CoreTrade, ...]]:
    """The report path as it was before TD-145: each step its own state."""

    current = state
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    for report in reports_:
        before = current.oms.orders.find(order.order_id)
        oms = reports._oms_after(current.oms, order.order_id, report)
        if oms is not None:
            current = evolve(current, oms=oms)
        fill, trade = reports._canonical_execution(report, order.side)
        current = reports._apply_report_to_portfolio(current, report, order.side, rates)
        if BUY_IN in before.metadata:
            current = _buy_in_charges(current, before, report)
        executed_notional = _in_budget_currency(
            current,
            _unit_value(
                current,
                report.asset_id,
                ACCOUNTING_CONTEXT.multiply(report.fill_quantity, report.fill_price),
            ).copy_abs(),
            report.currency,
            rates,
            report.timestamp,
        )
        signed = report.fill_quantity if order.side is OMSSide.BUY else -report.fill_quantity
        allocation = reports._fill_allocated(
            current.allocation,
            report.order_id,
            report.asset_id,
            signed,
            executed_notional,
            report.timestamp,
        )
        released = _released_allocation(current.oms, allocation, order.order_id, report.timestamp)
        current = evolve(current, allocation=allocation if released is None else released)
        fills.append(fill)
        trades.append(trade)
    applied = evolve(
        current, fills=current.fills.extend(fills), trades=current.trades.extend(trades)
    )
    return applied, tuple(fills), tuple(trades)


def _with_the_reference(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    reports_seen: list[int] = []

    def counted(*args: Any) -> Any:
        reports_seen.append(len(args[2]))
        return _reference_apply_reports(*args)

    for module in (execution_pipeline, working, packages):
        monkeypatch.setattr(module, "_apply_reports", counted)
    return reports_seen


def test_a_run_through_the_report_path_as_it_was_has_the_same_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, dataset, strategies = _scripted()
    fused = digest_run(BacktestEngine.run(config, dataset, strategies, context_factory))
    seen = _with_the_reference(monkeypatch)
    stepped = digest_run(BacktestEngine.run(config, dataset, strategies, context_factory))
    assert seen, "the reference path was taken"
    assert stepped.result_id == fused.result_id


def test_an_order_filled_by_several_reports_takes_the_states_it_took(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No run applies two reports of one order at once; one is built from a run that applies one.

    The order's single full fill is split into a partial fill and the fill of
    what remained, applied in one call: the second report's booking reads the
    allocation the first left, which the fused path takes into the state first.
    """

    held: list[tuple[Any, ...]] = []
    real = reports._apply_reports

    def capture(*args: Any) -> Any:
        if not held and len(args[2]) == 1 and args[2][0].status is FillStatus.FULL_FILL:
            held.append(args)
        return real(*args)

    monkeypatch.setattr(working, "_apply_reports", capture)
    config, dataset, strategies = _scripted()
    BacktestEngine.run(config, dataset, strategies, context_factory)
    state, order, (report,), rates = held[0]
    half = (report.fill_quantity / 2).quantize(Decimal("0.000001"))
    split = (
        replace(report, status=FillStatus.PARTIAL_FILL, fill_quantity=half),
        replace(
            report,
            execution_id=report.execution_id + "-2",
            fill_quantity=report.fill_quantity - half,
            commission=Decimal("0.00"),
        ),
    )
    with accounting_context(), use_id_source(DeterministicIdSource(11)):
        fused = reports._apply_reports(state, order, split, rates)
    with accounting_context(), use_id_source(DeterministicIdSource(11)):
        stepped = _reference_apply_reports(state, order, split, rates)
    assert fused == stepped
    assert len(fused[1]) == 2 and fused[0].oms != state.oms
