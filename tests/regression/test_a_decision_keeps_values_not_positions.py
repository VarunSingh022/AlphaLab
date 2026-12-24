"""A risk decision keeps the values it was judged on, and not the book they were read from.

LIM-006. ``RiskDecision.exposure.asset_exposure`` reads the market values of the book the
order was judged against, without a copy. Until v4.4 it read them through the book itself,
so a run held every position its book had been through for as long as it held a decision:
a run marking fifty names and trading one record in fifty held 36,000 replaced positions
for the last 500 decisions, and every full garbage collection went through them.
"""

from __future__ import annotations

import gc
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from types import ModuleType
from uuid import UUID

import pytest

from alphalab.core.enums import AssetType
from alphalab.instrument import InstrumentRecord
from alphalab.portfolio.position import Position
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
ONE, OTHER = (str(UUID(int=number, version=4)) for number in (41, 42))


def reached(root: object) -> Iterator[object]:
    """Everything ``root`` holds, through whatever holds it: classes and modules aside."""

    seen, left = {id(root)}, [root]
    while left:
        each = left.pop()
        yield each
        for held in gc.get_referents(each):
            if id(held) not in seen and not isinstance(held, type | ModuleType):
                seen.add(id(held))
                left.append(held)


def _marked_between_orders(
    *, sectors: bool
) -> tuple[ExecutionPipelineState, list[dict[str, Decimal]]]:
    """Two names bought and marked, a decision every tenth record; and what each then read."""

    config = pipeline_config("S")
    if sectors:
        records = [
            InstrumentRecord(name, AssetType.EQUITY, "XNYS", "USD", sector="Energy")
            for name in (ONE, OTHER)
        ]
        config = replace(config, instruments=registry_of(*records))
    script = {1_000.0 + step: D(1) for step in range(0, 60, 10)}
    state = ExecutionPipeline.initialize(
        config, running_strategy_state("S", ScriptedStrategy("S", ONE, script)), 0.0
    )
    judged = []
    for step in range(60):
        at, name = 1_000.0 + step, ONE if step % 2 == 0 else OTHER
        before = {name: p.market_value for name, p in state.portfolio.positions.items()}
        state = ExecutionPipeline.process_quote(
            state, quote(name, at, D(100 + step)), context_factory
        ).state
        if at in script:
            judged.append(before)
    return state, judged


@pytest.mark.parametrize("sectors", [False, True])
def test_the_decisions_a_run_keeps_reach_no_position(sectors: bool) -> None:
    state, judged = _marked_between_orders(sectors=sectors)
    decisions = list(state.risk.history)

    assert len(decisions) == len(judged) == 6
    assert not [each for each in reached(decisions) if isinstance(each, Position)]
    assert [each for each in reached(state) if isinstance(each, Position)], "and the book does"
    for decision, held in zip(decisions, judged, strict=True):
        assert decision.exposure.asset_exposure.keys() == held.keys()
