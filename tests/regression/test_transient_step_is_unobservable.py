"""The transient step is unobservable (FUT-054, D-14, ADR-0081).

The step keeps a private working copy of the pipeline state and changes it in
place, so the states between its transitions are never built. What anyone
outside the step sees must be exactly what the immutable step gave:

* the state a caller passes in is never changed;
* the working copy never escapes: every state that leaves a step is an
  ``ExecutionPipelineState``, and once a run is over no working copy is alive;
* every published record-boundary state, and every identity, is the one the
  immutable step publishes -- held here by running the same records through
  the step as written and through the same code with its in-place changes
  turned off, and comparing each record's state as a checkpoint serializes it,
  the run's ``result_id``, and a paused replay's checkpoint, restore and resume.
"""

from __future__ import annotations

import gc
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

import alphalab.runtime.execution_pipeline as pipeline_module
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay import PausedReplay, ReplayBacktest
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.execution.policy import LiquidityCappedFill
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.runtime._pipeline.model import ExecutionPipelineState, _published, _WorkingState
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.runtime.snapshot import capture as capture_pipeline
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)

STRATEGY = "5c1e7a2b-3d4f-4a5b-8c6d-7e8f9a0b1c20"
ASSET = "6d2f8b3c-4e5a-4b6c-9d7e-8f9a0b1c2d30"
RECORDS = 60
#: Buys and sells of several sizes, some larger than a quote's size so a
#: liquidity-capped fill leaves a remainder working into later records.
PLAN = {
    2.0 + index: Decimal(size)
    for index, size in enumerate(
        ["30", "0", "-10", "250", "0", "-40", "0", "120", "-300", "5"] * (RECORDS // 10)
    )
    if size != "0"
}
MIDS = [Decimal("100") + Decimal(index % 7) - Decimal(index % 3) for index in range(RECORDS)]


def _immutable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The step as it was before ADR-0081: every transition builds a new state."""

    def copied(state: ExecutionPipelineState, /, **changes: Any) -> ExecutionPipelineState:
        return evolve(state, **changes)

    monkeypatch.setattr(pipeline_module, "_working", copied)


def _strategy_state() -> Any:
    return running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, PLAN))


def _record_by_record() -> list[str]:
    """Each record's published state, serialized as a checkpoint writes it.

    Driven through the pipeline directly, so the identifiers come from a seeded
    source of the test's own: a run's seed is what a run installs.
    """

    with use_id_source(DeterministicIdSource(41)):
        return _published_records()


def _published_records() -> list[str]:
    config = backtest_config(STRATEGY, seed=41).pipeline
    state = ExecutionPipeline.initialize(config, _strategy_state(), 1.0)
    policy = LiquidityCappedFill(Decimal("0.5"))
    published = []
    for index, mid in enumerate(MIDS):
        quote = Quote(
            asset_id=ASSET,
            timestamp=2.0 + index,
            bid=mid - Decimal("0.05"),
            ask=mid + Decimal("0.05"),
            bid_size=Decimal("100"),
            ask_size=Decimal("100"),
            venue="SIM",
            currency="USD",
        )
        state = ExecutionPipeline.process_quote(
            state, quote, context_factory, fill_policy=policy
        ).state
        published.append(serialize(capture_pipeline(state)))
    return published


def test_every_record_publishes_the_immutable_steps_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Each record's step published a working copy: the comparison below is
    # between the transient step and the immutable one, never one with itself.
    publish = _published
    worked: list[bool] = []

    def counted(state: ExecutionPipelineState) -> ExecutionPipelineState:
        worked.append(type(state) is _WorkingState)
        return publish(state)

    monkeypatch.setattr(pipeline_module, "_published", counted)
    transient = _record_by_record()
    assert worked == [True] * RECORDS
    _immutable(monkeypatch)
    immutable = _record_by_record()

    assert len(transient) == len(immutable) == RECORDS
    for index, (seen, expected) in enumerate(zip(transient, immutable, strict=True)):
        assert seen == expected, f"record {index} published another state"


def _backtest() -> Any:
    config = backtest_config(STRATEGY, seed=41, fill_policy=LiquidityCappedFill(Decimal("0.5")))
    return BacktestEngine.run(
        config, dataset_of_quotes(ASSET, MIDS), _strategy_state(), context_factory
    )


def test_a_backtest_keeps_its_identity_and_its_final_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transient = _backtest()
    _immutable(monkeypatch)
    immutable = _backtest()

    assert digest_run(transient).result_id == digest_run(immutable).result_id
    assert serialize(capture_pipeline(transient.state)) == serialize(
        capture_pipeline(immutable.state)
    )


def _paused_and_resumed() -> tuple[str, str]:
    """A replay paused before its last record, checkpointed, restored fresh and resumed."""

    config = backtest_config(STRATEGY, seed=41, fill_policy=LiquidityCappedFill(Decimal("0.5")))
    dataset = dataset_of_quotes(ASSET, MIDS)
    paused = ReplayBacktest.run(
        config,
        dataset,
        _strategy_state(),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == RECORDS - 1,
    )
    assert isinstance(paused, PausedReplay)
    payload = serialize(capture_replay(paused))
    objects = RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={STRATEGY: ScriptedStrategy(STRATEGY, ASSET, PLAN)},
            instruments=config.pipeline.instruments,
        ),
        fill_policy=config.fill_policy,
    )
    restored = restore_replay(replay_from_primitives(deserialize(payload)), objects, dataset)
    resumed = ReplayBacktest.resume(restored, context_factory)
    return payload, digest_run(resumed.backtest).result_id


def test_a_paused_replay_checkpoints_restores_and_resumes_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transient = _paused_and_resumed()
    _immutable(monkeypatch)
    immutable = _paused_and_resumed()

    assert transient == immutable


def test_the_state_a_caller_passes_in_is_never_changed() -> None:
    config = backtest_config(STRATEGY, seed=41).pipeline
    state = ExecutionPipeline.initialize(config, _strategy_state(), 1.0)
    for index, mid in enumerate(MIDS[:12]):
        before = dict(state.__dict__)
        written = serialize(capture_pipeline(state))
        quote = Quote(
            asset_id=ASSET,
            timestamp=2.0 + index,
            bid=mid,
            ask=mid,
            bid_size=Decimal("100"),
            ask_size=Decimal("100"),
            venue="SIM",
            currency="USD",
        )
        after = ExecutionPipeline.process_quote(state, quote, context_factory).state

        assert type(state) is ExecutionPipelineState
        assert state.__dict__ == before and all(
            state.__dict__[name] is value for name, value in before.items()
        ), f"record {index} changed its input"
        assert serialize(capture_pipeline(state)) == written
        state = after


def _working_copies() -> list[object]:
    gc.collect()
    return [item for item in gc.get_objects() if type(item) is _WorkingState]


@pytest.mark.parametrize(
    "run",
    [_record_by_record, _backtest, _paused_and_resumed],
    ids=["records", "backtest", "replay"],
)
def test_no_working_copy_escapes_a_step(run: Callable[[], object]) -> None:
    outcome = run()

    assert _working_copies() == []
    if not isinstance(outcome, (list, tuple)):
        assert type(outcome.state) is ExecutionPipelineState  # type: ignore[attr-defined]


def test_a_step_that_raises_leaves_its_input_and_no_working_copy() -> None:
    config = backtest_config(STRATEGY, seed=41).pipeline
    state = ExecutionPipeline.initialize(config, _strategy_state(), 1.0)
    written = serialize(capture_pipeline(state))

    def failing(strategy_id: str) -> Any:
        raise RuntimeError("the context factory fails mid-step")

    quote = Quote(
        asset_id=ASSET,
        timestamp=2.0,
        bid=Decimal("100"),
        ask=Decimal("100"),
        bid_size=Decimal("100"),
        ask_size=Decimal("100"),
        venue="SIM",
        currency="USD",
    )
    with pytest.raises(RuntimeError, match="fails mid-step"):
        ExecutionPipeline.process_quote(state, quote, failing)

    assert serialize(capture_pipeline(state)) == written
    assert _working_copies() == []
