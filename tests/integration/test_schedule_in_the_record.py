"""A run whose own record names the schedule it was given (v4.4, ledger FUT-047).

ADR-0053 held a run to its schedule from beside its record -- its provenance, a
checkpoint chain's envelope, a paused replay's payload -- and recorded option B,
the binding inside the record, for 5.0, since it moves a scheduled run's
identity. FUT-047's completion criterion: a run's record names the binding of
the schedule it was given under a stated record version, with the identity
reset stated once; records of earlier versions read and verify unchanged.

v4.4 delivers it as a stated choice (D-01): ``RunConfig.schedule_recording =
ScheduleRecording.IN_RECORD``. Such a run's snapshot is version 6 and carries
the binding; its ``result_id`` and ``configuration_id`` are its own; every
continuation -- a hand loop, a checkpoint chain, a paused replay -- and its
provenance are held to that schedule by the record itself. A run that does not
choose it is written at version 5, byte for byte as before.

The run is the two-currency backtest of ``test_scheduled_inputs.py``, whose
schedule funds and converts the book at the rate in force, so another schedule
makes another run.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestResult,
    ProvenanceError,
    RunSchedule,
    ScheduleCursor,
    ScheduleValidationError,
    run_provenance,
)
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.replay import PausedReplay, ReplayBacktest
from alphalab.backtesting.state import ReplayResult
from alphalab.common.ids import id_scope
from alphalab.lifecycle import digest_run
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.runtime.checkpoint import checkpoint, restore_checkpoints
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RUN_SNAPSHOT_SCHEMA, from_primitives, restore
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.runtime.schedule_check import ScheduleRecording
from tests.integration.harness import context_factory
from tests.integration.test_run_provenance import OTHER, _objects, _records
from tests.integration.test_scheduled_inputs import (
    EUR_PLAN,
    EUR_SCHEDULE,
    SAP,
    SAP_MIDS,
    Planner,
    _config,
    _quotes,
    _strategies,
)


def _recording_config(recording: ScheduleRecording = ScheduleRecording.IN_RECORD) -> RunConfig:
    return replace(_config(SAP, two_currencies=True), schedule_recording=recording)


def _run(recording: ScheduleRecording, schedule: RunSchedule = EUR_SCHEDULE) -> BacktestResult:
    result: BacktestResult = BacktestEngine.run(
        _recording_config(recording),
        MarketDataset.of("EUR", _quotes(SAP.asset_id, SAP_MIDS)),
        _strategies(Planner(dict(EUR_PLAN))),
        context_factory,
        schedule=schedule,
    )
    return result


def _by_hand(stop: int) -> RunState:
    """A recording run driven by hand to ``stop`` records, as a host's loop drives it.

    A hand loop sets the binding the drivers set: the run's record is the
    caller's to name when the caller is the driver.
    """

    config = _recording_config()
    assert config.seed is not None
    cursor = ScheduleCursor.start(EUR_SCHEDULE)
    initial = _strategies(Planner(dict(EUR_PLAN)))
    with id_scope(config.seed):
        state = replace(
            RunEngine.initialize(config, initial),
            source_id="EUR",
            schedule_binding=EUR_SCHEDULE.binding,
        )
        for record in _records()[:stop]:
            cursor, state = cursor.before(state, record.timestamp, context_factory)
            state = RunEngine.close_slice(
                state, context_factory, cursor.rates, before=record.timestamp
            )
            state, _ = RunEngine.advance(state, record, context_factory, rates=cursor.rates)
    return state


def _restored(state: RunState) -> RunState:
    return restore(from_primitives(deserialize(serialize(capture_run(state)))), _objects())


def test_a_recording_run_names_its_schedule_in_its_record_under_version_6() -> None:
    recorded = _run(ScheduleRecording.IN_RECORD)
    beside = _run(ScheduleRecording.BESIDE)

    assert recorded.run.schedule_binding == EUR_SCHEDULE.binding
    assert beside.run.schedule_binding is None
    snapshot = capture_run(recorded.run)
    assert snapshot.schema_version == RUN_SNAPSHOT_SCHEMA == 6
    written: dict[str, Any] = deserialize(serialize(snapshot))
    assert written["schedule_binding"] == {
        "digest": EUR_SCHEDULE.binding.digest,
        "scheme": EUR_SCHEDULE.binding.scheme,
    }
    # The economics are the same run's; the identity reset is the record's.
    assert recorded.fills == beside.fills
    assert recorded.state.portfolio.cash == beside.state.portfolio.cash
    recorded_digest, beside_digest = digest_run(recorded), digest_run(beside)
    assert recorded_digest.result_id != beside_digest.result_id
    assert recorded_digest.configuration_id != beside_digest.configuration_id
    assert '"schedule_recording":"IN_RECORD"' in recorded_digest.configuration


def test_a_run_recording_nothing_is_written_as_before() -> None:
    beside = capture_run(_run(ScheduleRecording.BESIDE).run)
    written: dict[str, Any] = deserialize(serialize(beside))

    assert beside.schema_version == 5 == written["schema_version"]
    assert "schedule_binding" not in written
    assert "schedule_recording" not in serialize(written)


def test_the_record_round_trips_and_the_configuration_comes_back() -> None:
    state = _by_hand(2)
    restored = _restored(state)

    assert restored.schedule_binding == EUR_SCHEDULE.binding
    assert restored.config.schedule_recording is ScheduleRecording.IN_RECORD
    assert capture_run(restored) == capture_run(state)


def test_a_hand_continuation_is_held_to_the_schedule_its_record_names() -> None:
    restored = _restored(_by_hand(2))

    with pytest.raises(ScheduleValidationError):
        ScheduleCursor.continuing(restored, OTHER)
    with pytest.raises(ScheduleValidationError):
        ScheduleCursor.continuing(restored, RunSchedule())
    cursor = ScheduleCursor.continuing(restored, EUR_SCHEDULE)
    assert cursor.binding == EUR_SCHEDULE.binding
    # A run recording no binding continues unchecked, as before.
    beside = replace(restored, schedule_binding=None)
    assert ScheduleCursor.continuing(beside, OTHER).binding == OTHER.binding


def test_a_chain_of_a_recording_run_is_held_by_its_record_without_an_envelope_binding() -> None:
    state = _by_hand(2)
    payload, _ = checkpoint(state)  # no envelope binding: the record carries it

    with pytest.raises(StateDecodeError, match="no schedule binding was supplied"):
        restore_checkpoints([payload], _objects())
    with pytest.raises(StateDecodeError):
        restore_checkpoints([payload], _objects(), schedule_binding=OTHER.binding)
    continued = restore_checkpoints([payload], _objects(), schedule_binding=EUR_SCHEDULE.binding)
    assert continued.schedule_binding == EUR_SCHEDULE.binding
    # An envelope binding that disagrees with the record is refused as well.
    contradicted, _ = checkpoint(state, schedule=OTHER.binding)
    with pytest.raises(StateDecodeError):
        restore_checkpoints([contradicted], _objects(), schedule_binding=OTHER.binding)


def test_provenance_never_records_a_schedule_the_record_refutes() -> None:
    recorded = _run(ScheduleRecording.IN_RECORD)

    # OTHER differs from the run's schedule only in a rate, which leaves no
    # record of its own: before v4.4 nothing in the run could refute it.
    with pytest.raises(ProvenanceError, match="record names schedule"):
        run_provenance(recorded, schedule=OTHER, produced_at=9.0)
    provenance = run_provenance(recorded, schedule=EUR_SCHEDULE, produced_at=9.0)
    assert provenance.schedule == EUR_SCHEDULE.binding


def test_a_recording_replay_is_held_by_its_record_and_resumes_to_the_same_run() -> None:
    records = MarketDataset.of("EUR", _quotes(SAP.asset_id, SAP_MIDS))
    config = _recording_config()

    whole = ReplayBacktest.run(
        config,
        records,
        _strategies(Planner(dict(EUR_PLAN))),
        context_factory,
        schedule=EUR_SCHEDULE,
    )
    paused = ReplayBacktest.run(
        config,
        records,
        _strategies(Planner(dict(EUR_PLAN))),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == 2,
        schedule=EUR_SCHEDULE,
    )
    assert isinstance(whole, ReplayResult) and isinstance(paused, PausedReplay)
    assert paused.run.schedule_binding == EUR_SCHEDULE.binding
    # A paused replay whose run record names one schedule, handed another
    # beside it, is refused by the record itself.
    with pytest.raises(StateDecodeError):
        ReplayBacktest.resume(replace(paused, schedule=OTHER), context_factory)
    resumed = ReplayBacktest.resume(paused, context_factory)
    assert isinstance(resumed, ReplayResult)
    assert resumed.backtest.fills == whole.backtest.fills
    assert digest_run(resumed.backtest).result_id == digest_run(whole.backtest).result_id


@pytest.mark.parametrize(
    ("version", "binding"),
    [(6, None), (5, {"scheme": "alphalab.run_schedule.v1", "digest": None})],
    ids=["six-without-a-binding", "five-with-one"],
)
def test_a_payload_whose_version_contradicts_its_content_is_refused(
    version: int, binding: dict[str, Any] | None
) -> None:
    payload: dict[str, Any] = deserialize(serialize(capture_run(_by_hand(1))))
    payload["schema_version"] = version
    payload["schedule_binding"] = binding

    with pytest.raises(StateDecodeError, match=r"schedule binding"):
        from_primitives(payload)
