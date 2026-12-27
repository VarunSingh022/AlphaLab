"""Capturing a replay that pauses and resumes (v4.4, ledger FUT-049).

FUT-049's completion criterion: a capture's state carried in a paused replay's
snapshot, and a resumed replay ending with the ``trace_id`` and series of the
run that never paused. The replay workload (``tests/integration/replay_workload.py``)
trades, fills partly across boundaries, closes slices and remembers, so a
capture that lost or doubled anything at a boundary would differ.

Every pause below goes through the checkpoint -- captured, serialized to text,
decoded and restored with freshly built objects -- unless a test says it stays
in process.
"""

from __future__ import annotations

import functools
from typing import Any

import pytest

from alphalab.backtesting.capture import (
    CAPTURE_STATE_SCHEME,
    EVERY_INSTANT,
    CapturedReplay,
    CaptureError,
    CaptureSpec,
    CashFlows,
    Costs,
    FixedInterval,
    Insolvency,
    ReturnExtractor,
    resume_captured_replay,
    run_captured,
    run_captured_replay,
)
from alphalab.backtesting.replay import PausedReplay, ReplayBacktest
from alphalab.backtesting.replay_snapshot import REPLAY_SNAPSHOT_SCHEMA, capture, from_primitives
from alphalab.persistence import deserialize, serialize
from alphalab.replay.exceptions import InvalidReplayStateError
from tests.integration import replay_workload as workload
from tests.integration.harness import context_factory

#: Each extractor choice that carries state across a pause: the grid's next
#: instant, the commissions added back at the pending point's rates, the flows.
SPECS = {
    "every-instant-net": CaptureSpec(
        ReturnExtractor(
            grid=EVERY_INSTANT,
            costs=Costs.NET,
            cash_flows=CashFlows.INCLUDED,
            currency="USD",
            insolvency=Insolvency.REFUSE,
        ),
        trace=True,
    ),
    "fixed-gross-excluded": CaptureSpec(
        ReturnExtractor(
            grid=FixedInterval(seconds=1.5, origin=0.25),
            costs=Costs.GROSS,
            cash_flows=CashFlows.EXCLUDED,
            currency="USD",
            insolvency=Insolvency.TRUNCATE,
        ),
        trace=True,
    ),
    "series-only": CaptureSpec(
        ReturnExtractor(
            grid=EVERY_INSTANT,
            costs=Costs.GROSS,
            cash_flows=CashFlows.INCLUDED,
            currency="USD",
            insolvency=Insolvency.REFUSE,
        ),
        trace=False,
    ),
}


def _captured(spec: CaptureSpec, pause_at: tuple[int, ...] = ()) -> CapturedReplay | PausedReplay:
    return run_captured_replay(
        workload.config(),
        workload.dataset(),
        workload.strategy_state(),
        context_factory,
        capture=spec,
        pause_when=workload.pause_at(*pause_at) if pause_at else None,
    )


@functools.cache
def _reference(name: str) -> CapturedReplay:
    result = _captured(SPECS[name])
    assert isinstance(result, CapturedReplay)
    return result


@pytest.mark.parametrize("boundary", range(workload.TOTAL))
@pytest.mark.parametrize("name", list(SPECS))
def test_every_boundary_resumes_to_the_capture_that_never_paused(name: str, boundary: int) -> None:
    reference = _reference(name)

    paused = _captured(SPECS[name], (boundary,))
    assert isinstance(paused, PausedReplay)
    assert paused.capture is not None and paused.capture["scheme"] == CAPTURE_STATE_SCHEME
    resumed = resume_captured_replay(workload.round_trip(paused), context_factory)

    assert isinstance(resumed, CapturedReplay)
    assert resumed.record == reference.record
    assert workload.outcome(resumed.result) == workload.outcome(reference.result)


@pytest.mark.parametrize("name", list(SPECS))
def test_several_pauses_in_and_out_of_process_resume_to_the_same_capture(name: str) -> None:
    reference = _reference(name)
    pauses = (1, 6, 7, 15, 22)
    outcome = _captured(SPECS[name], pauses)
    hops = 0
    while isinstance(outcome, PausedReplay):
        hops += 1
        # Alternate: through the checkpoint, then in process.
        continued = workload.round_trip(outcome) if hops % 2 else outcome
        outcome = resume_captured_replay(
            continued, context_factory, pause_when=workload.pause_at(*pauses)
        )

    assert hops == len(pauses)
    assert outcome.record == reference.record


def test_the_capture_is_the_backtests_series_and_changes_nothing_the_replay_returns() -> None:
    reference = _reference("every-instant-net")
    uncaptured = workload.uninterrupted()
    backtest = run_captured(
        workload.config(),
        workload.dataset(),
        workload.strategy_state(),
        context_factory,
        capture=SPECS["every-instant-net"],
    )

    assert workload.outcome(reference.result) == workload.outcome(uncaptured)
    # A replay of a dataset is its backtest, record for record (ADR-0030): the
    # series it captures is the backtest's, value for value.
    assert reference.record.returns == backtest.record.returns
    assert reference.record.instants == backtest.record.instants
    assert reference.record.steps == backtest.record.steps == workload.TOTAL + 2


def test_the_checkpoint_carries_the_capture_under_schema_4() -> None:
    """A captured replay's checkpoint is version 4; an uncaptured one stays version 3."""

    paused = _captured(SPECS["fixed-gross-excluded"], (9,))
    assert isinstance(paused, PausedReplay)

    payload = deserialize(serialize(capture(paused)))
    assert isinstance(payload, dict)
    assert payload["schema_version"] == REPLAY_SNAPSHOT_SCHEMA == 4
    state: dict[str, Any] = payload["capture"]
    assert state["scheme"] == CAPTURE_STATE_SCHEME
    assert state["steps"] == 10, "the initialization and nine records"
    assert state["series"]["latest"] is not None, "the point still to be placed on the grid"
    assert from_primitives(payload) == from_primitives(deserialize(serialize(capture(paused))))
    # An uncaptured pause writes no capture.
    plain = workload.run(workload.pause_at(9))
    assert isinstance(plain, PausedReplay)
    written = deserialize(serialize(capture(plain)))
    assert "capture" not in written and written["schema_version"] == 3, "as v4.3 wrote it"


def test_a_captured_pause_resumed_without_its_capture_is_refused() -> None:
    paused = _captured(SPECS["every-instant-net"], (5,))
    assert isinstance(paused, PausedReplay)

    with pytest.raises(InvalidReplayStateError, match="resume_captured_replay"):
        ReplayBacktest.resume(paused, context_factory)
    with pytest.raises(InvalidReplayStateError, match="resume_captured_replay"):
        ReplayBacktest.resume(workload.round_trip(paused), context_factory)


def test_an_uncaptured_pause_cannot_begin_a_capture() -> None:
    paused = workload.run(workload.pause_at(5))
    assert isinstance(paused, PausedReplay)

    with pytest.raises(CaptureError, match="was not captured"):
        resume_captured_replay(paused, context_factory)


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda state: {**state, "scheme": "alphalab.capture.state.v0"},
        lambda state: {**state, "steps": -1},
        lambda state: {**state, "trace": "yes"},
        lambda state: {key: value for key, value in state.items() if key != "series"},
    ],
    ids=["scheme", "steps", "trace-flag", "no-series"],
)
def test_a_capture_state_that_cannot_be_read_is_refused(corrupt: Any) -> None:
    paused = _captured(SPECS["every-instant-net"], (5,))
    assert isinstance(paused, PausedReplay) and paused.capture is not None
    broken = PausedReplay(
        run=paused.run,
        cursor=paused.cursor,
        cursor_position=paused.cursor_position,
        schedule=paused.schedule,
        algorithms=paused.algorithms,
        queue=paused.queue,
        capture=corrupt(dict(paused.capture)),
    )

    with pytest.raises(CaptureError):
        resume_captured_replay(broken, context_factory)


def test_a_paused_replays_capture_is_a_mapping_or_nothing() -> None:
    paused = _captured(SPECS["every-instant-net"], (5,))
    assert isinstance(paused, PausedReplay)

    with pytest.raises(InvalidReplayStateError, match="capture's state or None"):
        PausedReplay(
            run=paused.run,
            cursor=paused.cursor,
            cursor_position=paused.cursor_position,
            capture="state",  # type: ignore[arg-type]
        )
