"""Whatever a run does between two records, the names it drew are recorded (ADR-0094, V44-F48).

A state says how many identifiers its run has minted, so that one restored from
it mints the next. Until v4.4 four transitions minted and did not say: a deposit,
a conversion of cash, a day's accrual, and the close of an accrual that rounds to
nothing. A run saved right after one, and restored, gave its next facts the names
the deposit already had.
"""

import ast
import inspect
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

import alphalab.runtime._pipeline as pipeline_modules
from alphalab.common.ids import current_id_position, id_scope
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind, Split
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.runtime import execution_pipeline
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
from alphalab.runtime.snapshot import RuntimeObjects
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)

D = Decimal
ASSET = "00000000-0000-4000-8000-000000000033"
RECORDS = tuple(dataset_of_quotes(ASSET, [Decimal(100 + step) for step in range(8)]).records)
PLAN = {2.0: D(10), 3.0: D(-4), 5.0: D(3), 6.0: D(2)}
RATES = FxRates.of((FxRate("EUR", "USD", D("1.1"), 0.0, "test"),)).with_inverses()
_BASE = backtest_config("S", seed=7)
CONFIG: RunConfig = replace(
    _BASE,
    pipeline=replace(
        _BASE.pipeline,
        also_settles=frozenset({"EUR"}),
        budget=_BASE.pipeline.budget.in_currency("USD"),
    ),
)


def _strategy() -> ScriptedStrategy:
    return ScriptedStrategy("S", ASSET, dict(PLAN))


def _converted(state: RunState, at: float) -> RunState:
    pipeline, _ = ExecutionPipeline.convert_cash(state.pipeline, D("1000"), "USD", "EUR", RATES, at)
    return replace(state, pipeline=pipeline)


def _accrued_too_little_to_post(state: RunState, at: float) -> RunState:
    state = RunEngine.record_accrual(state, "k", D("0.001"), "USD", at)
    return RunEngine.post_accrual(state, "k", CashFlowKind.INTEREST, "USD", "", "k", at, RATES)


BETWEEN: dict[str, Callable[[RunState, float], RunState]] = {
    "a deposit": lambda state, at: RunEngine.fund(state, D("1000"), "EUR", at, RATES),
    "a conversion": _converted,
    "a day's accrual": lambda state, at: RunEngine.record_accrual(
        state, "k", D("1.234"), "USD", at
    ),
    "an accrual that rounds to nothing": _accrued_too_little_to_post,
    "a cash flow": lambda state, at: RunEngine.apply_cash_flow(
        state, CashFlow(CashFlowKind.INTEREST, D("5"), "USD"), at, RATES
    ),
    "a split": lambda state, at: RunEngine.apply_split(state, Split(ASSET, D(2)), at, RATES),
}


def _names(state: RunState) -> list[str]:
    held = state.pipeline
    return [
        *(str(order.order_id.value) for order in held.oms.orders.orders()),
        *(str(fill.fill_id) for fill in held.fills),
        *(str(trade.trade_id) for trade in held.trades),
        *(str(report.execution_id) for report in held.execution.history),
        *(str(entry.transaction_id) for entry in held.portfolio.ledger.transactions),
        *(str(event.event_id) for event in held.oms.events),
        *(str(event.event_id) for event in held.market.events),
    ]


@pytest.mark.parametrize("between", BETWEEN)
@pytest.mark.parametrize("after", [1, 4])
def test_a_run_saved_right_after_it_continues_as_it_would_have(between: str, after: int) -> None:
    with id_scope(12345):
        strategies = running_strategy_state("S", _strategy())
    with id_scope(CONFIG.seed):
        whole = RunEngine.initialize(CONFIG, strategies)
        for taken, record in enumerate(RECORDS, start=1):
            whole, _ = RunEngine.advance(whole, record, context_factory, rates=RATES)
            if taken == after:
                whole = BETWEEN[between](whole, record.timestamp)
                assert whole.pipeline.id_position == current_id_position()
                saved = serialize(capture(whole))

    pipeline = CONFIG.pipeline
    objects = RunObjects(
        RuntimeObjects(pipeline.sizing_model, pipeline.simulator, {"S": _strategy()}),
        CONFIG.fill_policy,
    )
    continued = restore(from_primitives(deserialize(saved)), objects)
    with RunEngine.resume(continued):
        for record in RECORDS[after:]:
            continued, _ = RunEngine.advance(continued, record, context_factory, rates=RATES)

    assert serialize(capture(continued)) == serialize(capture(whole))
    names = _names(continued)
    assert len(set(names)) == len(names) > 40


def _named_in(function: ast.AST) -> set[str]:
    """Every function or attribute ``function`` names: one may be called through another."""

    return {
        node.attr if isinstance(node, ast.Attribute) else node.id
        for node in ast.walk(function)
        if isinstance(node, ast.Attribute | ast.Name)
    }


def test_no_transition_of_the_pipeline_forgets_to() -> None:
    """Each public step of ``ExecutionPipeline`` reaches the one place a position is read.

    Read off the source, so that a transition added later is held to it before
    anybody saves a run after one: directly, or through a function that does.
    """

    package = Path(inspect.getfile(pipeline_modules)).parent
    sources = [*package.glob("*.py"), Path(inspect.getfile(execution_pipeline))]
    named: dict[str, set[str]] = {}
    for source in sources:
        module = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(module):
            if isinstance(node, ast.FunctionDef):
                named[node.name] = _named_in(node)
        for node in module.body:  # a step under another name
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                named[node.targets[0].id] = _named_in(node.value)
    reads = {"id_position_after", "current_id_position"}
    while grown := {name for name, others in named.items() if others & reads} - reads:
        reads |= grown

    transitions = {
        name
        for name, member in vars(ExecutionPipeline).items()
        if isinstance(member, staticmethod) and not name.startswith("_")
    }
    assert {"fund", "convert_cash", "record_accrual", "process_record"} <= transitions
    # Publishing puts a record in the market's state, which a step then records.
    assert transitions - reads == {"publish_record"}
