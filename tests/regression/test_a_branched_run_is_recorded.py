"""A run continued on a branch of its stream says so, and is read back on it (ADR-0094).

The branch is what the run's next identifiers are a function of, so it is part of
where the run stands: written with the position, only by a run that took one, and
at the schema version a release that knows of none refuses. What a position states
is read whole: a key this build does not know would say how the next identifiers
are minted, and passing it over would continue the run on other ones.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.ids import IdStreamBranch, IdStreamPosition, current_id_position, id_scope
from alphalab.market.record import MarketRecord
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.checkpoint import checkpoint, restore_checkpoints
from alphalab.runtime.run import RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
from alphalab.runtime.session import TradingSession
from alphalab.runtime.snapshot import RuntimeObjects, _id_position
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)

SEED = 7
ASSET = "00000000-0000-4000-8000-000000000033"
RECORDS = tuple(dataset_of_quotes(ASSET, [Decimal(100 + step) for step in range(8)]).records)
CONFIG = backtest_config("S", seed=SEED)
CUT = 4


def _strategy() -> ScriptedStrategy:
    plan = {2.0: Decimal(10), 3.0: Decimal(-4), 5.0: Decimal(3), 6.0: Decimal(2)}
    return ScriptedStrategy("S", ASSET, plan)


def _objects() -> RunObjects:
    pipeline = CONFIG.pipeline
    live = RuntimeObjects(pipeline.sizing_model, pipeline.simulator, {"S": _strategy()})
    return RunObjects(live, CONFIG.fill_policy)


def _advanced(state: RunState, records: Iterable[MarketRecord]) -> RunState:
    for record in records:
        state, _ = RunEngine.advance(state, record, context_factory)
    return state


def _half() -> RunState:
    with id_scope(12345):
        strategies = running_strategy_state("S", _strategy())
    with id_scope(SEED):
        return _advanced(RunEngine.initialize(CONFIG, strategies), RECORDS[:CUT])


def _on_a_branch(state: RunState, records: Iterable[MarketRecord]) -> RunState:
    with RunEngine.resume(state, branch="restart 1"):
        return _advanced(state, records)


def _payload(state: RunState) -> dict[str, Any]:
    decoded: dict[str, Any] = deserialize(serialize(capture(state)))
    return decoded


def test_a_run_continued_on_a_branch_says_where_it_left_and_under_what_name() -> None:
    half = _half()
    branched = _on_a_branch(half, RECORDS[CUT:])
    left = half.pipeline.id_position.draws

    written = _payload(branched)["pipeline"]
    assert written["schema_version"] == 10
    assert written["id_position"] == {
        "seed": SEED,
        "draws": branched.pipeline.id_position.draws,
        "branches": [{"draws": left, "name": "restart 1"}],
    }

    unbranched = _payload(half)["pipeline"]
    assert unbranched["schema_version"] == 8
    assert unbranched["id_position"] == {"seed": SEED, "draws": left}


@pytest.mark.parametrize("after", [CUT + 1, len(RECORDS) - 1])
def test_a_run_saved_on_a_branch_continues_on_it(after: int) -> None:
    half = _half()
    whole = _on_a_branch(half, RECORDS[CUT:])
    saved = serialize(capture(_on_a_branch(half, RECORDS[CUT:after])))

    restored = restore(from_primitives(deserialize(saved)), _objects())
    assert serialize(capture(restored)) == saved
    with RunEngine.resume(restored):
        continued = _advanced(restored, RECORDS[after:])

    assert serialize(capture(continued)) == serialize(capture(whole))


@pytest.mark.parametrize("driver", [RunEngine, BacktestEngine, TradingSession])
def test_every_driver_takes_a_run_up_on_a_branch(
    driver: type[RunEngine | BacktestEngine | TradingSession],
) -> None:
    half = _half()
    with driver.resume(half, branch="restart 1"):
        assert current_id_position() == half.pipeline.id_position.branched("restart 1")
    with driver.resume(half):
        assert current_id_position() == half.pipeline.id_position
    with pytest.raises(AlphaLabValidationError, match="told apart by its name"):
        driver.resume(half, branch="")


def test_a_branch_differs_from_the_run_it_left_in_its_names_alone() -> None:
    half = _half()
    with RunEngine.resume(half):
        straight = _advanced(half, RECORDS[CUT:])
    branched = _on_a_branch(half, RECORDS[CUT:])

    one, other = straight.pipeline, branched.pipeline
    assert [fill.quantity for fill in one.fills] == [fill.quantity for fill in other.fills]
    assert one.portfolio.cash == other.portfolio.cash
    assert [step.equity for step in straight.steps] == [step.equity for step in branched.steps]
    before = len(half.pipeline.fills)
    names = [[str(fill.fill_id) for fill in each.fills] for each in (one, other)]
    assert names[0][:before] == names[1][:before]
    assert not set(names[0][before:]) & set(names[1][before:])


def test_a_chain_of_checkpoints_takes_a_branch_where_the_run_did() -> None:
    half = _half()
    base, mark = checkpoint(half)
    branched = _on_a_branch(half, RECORDS[CUT:])
    segment, _ = checkpoint(branched, mark)

    declared = [deserialize(each)["run"]["pipeline"]["schema_version"] for each in (base, segment)]
    assert declared == [8, 10]
    restored = restore_checkpoints([base, segment], _objects())
    assert serialize(capture(restored)) == serialize(capture(branched))
    assert restored.pipeline.id_position == branched.pipeline.id_position


@pytest.mark.parametrize("declared", [8, 9])
def test_a_branch_in_a_payload_of_a_version_that_knew_none_is_refused(declared: int) -> None:
    payload = _payload(_on_a_branch(_half(), RECORDS[CUT:]))
    payload["pipeline"]["schema_version"] = declared
    with pytest.raises(StateDecodeError, match=f"declares schema version {declared}"):
        from_primitives(payload)


def test_a_branch_taken_out_of_its_payload_is_refused() -> None:
    payload = _payload(_on_a_branch(_half(), RECORDS[CUT:]))
    del payload["pipeline"]["id_position"]["branches"]
    with pytest.raises(StateDecodeError, match="declares schema version 10"):
        from_primitives(payload)


def _with(**changes: Any) -> Callable[[dict[str, Any]], None]:
    return lambda position: position.update(changes)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (_with(algorithm=2), "id_position states 'algorithm', which this build does not know"),
        (_with(draws=-1), r"id_position\.draws is below zero: -1"),
        (_with(seed=-7), r"id_position\.seed is below zero: -7"),
        (_with(seed=None), "names no seed and a place in a stream"),
        (_with(branches=[]), r"id_position\.branches is empty"),
        (_with(branches={}), "id_position.branches"),
        (_with(branches=[{"draws": 1, "name": ""}]), r"branches\[0\]\.name is empty"),
        (_with(branches=[{"draws": -1, "name": "a"}]), r"branches\[0\]\.draws is below zero"),
        (_with(branches=[{"draws": 1}]), "name"),
        (_with(branches=[{"name": "a"}]), "draws"),
        (_with(branches=["a"]), r"branches\[0\]"),
        (_with(seed=None, draws=0, branches=[{"draws": 1, "name": "a"}]), "names no seed"),
        (_with(seed=True), "seed"),
        (_with(draws="12"), "draws"),
    ],
)
def test_a_position_is_read_whole_or_refused(
    change: Callable[[dict[str, Any]], None], said: str
) -> None:
    payload = _payload(_half())
    change(payload["pipeline"]["id_position"])
    with pytest.raises(StateDecodeError, match=said):
        from_primitives(payload)


def test_each_position_a_run_can_record_is_read_as_it_was() -> None:
    for position in (
        IdStreamPosition(),
        IdStreamPosition(0, 0),
        IdStreamPosition(SEED, 12),
        IdStreamPosition(SEED, 3, (IdStreamBranch(0, "a"), IdStreamBranch(9, "b\n\u00e9"))),
    ):
        assert _id_position(deserialize(serialize(position))) == position
