"""Complete, restorable snapshots of a :class:`~alphalab.runtime.run.RunState`.

The outer of two envelopes
--------------------------
:mod:`alphalab.runtime.snapshot` captures ``ExecutionPipelineState``, which is
the stable core every environment threads and which ADR-0030 freezes. This
module captures the layer around it: how far a run has read, what it declined to
act on, what each record produced, and the stream it read.

**One run envelope, where v2.13 had two.** ``SESSION_SNAPSHOT_SCHEMA`` and
``BACKTEST_SNAPSHOT_SCHEMA`` existed because ``SessionState`` and
``BacktestState`` existed, and ADR-0023 decision 1 split them so that the
reshape it anticipated could move them without versioning the pipeline core.
That reshape is v2.14, and this is what it moves to. The core does not move with
it: :data:`~alphalab.runtime.snapshot.PIPELINE_SNAPSHOT_SCHEMA` stays at 2,
which is exactly the churn confinement the split was bought for.

``RunConfig.pipeline`` and ``state.pipeline.config`` are the *same* object:
:meth:`~alphalab.runtime.run.RunEngine.initialize` builds the pipeline from the
run's own configuration. The envelope therefore carries the pipeline
configuration exactly once, inside the nested pipeline snapshot, and
:func:`restore` rebuilds the run configuration around it. Two copies could
disagree; one cannot.

What is supplied back
---------------------
Everything :class:`~alphalab.runtime.snapshot.RuntimeObjects` covers, plus the
run's :class:`~alphalab.execution.policy.FillPolicy` -- a policy object, not
data. Missing or wrongly typed objects are refused, never substituted.

No cross-version read
---------------------
:data:`RUN_SNAPSHOT_SCHEMA` is new in v2.14 and reads nothing older. A v2.13
``SessionSnapshot`` payload lacks ``years_elapsed``, ``risk_free_rate`` and
``compile_analytics``, and a v2.13 ``BacktestSnapshot`` payload lacks ``mode`` --
which is genuinely unknowable, because a backtest run and a replay run wrote
identical payloads. No honest value exists for either, so both are refused rather
than filled in with a dataclass default, which is ``require``'s stated rule. That
is the portfolio precedent rather than the OMS one, and it is a decision rather
than an omission. Read a v2.13 payload with the v2.13 build that wrote it.

Resuming
--------
:func:`restore` reconstructs state and does nothing else: it installs no
identifier source and processes no record. Continuation is
:meth:`~alphalab.runtime.run.RunEngine.resume`, which opens the scope the
restored stream position implies, and the caller then advances the records the
run has not seen::

    restored = restore(from_primitives(deserialize(payload)), objects)
    with RunEngine.resume(restored):
        for record in remaining:
            restored, _ = RunEngine.advance(restored, record, context_factory)

The boundary is *between* ``advance`` calls. A run that processed N records
resumes at record N+1; nothing is replayed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from operator import attrgetter
from typing import Any, Final

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import holds_whole_nanoseconds
from alphalab.execution.policy import FillPolicy
from alphalab.market.record import MarketRecord
from alphalab.market.source import OrderingGuarantee
from alphalab.oms.order import Order as OMSOrder

# The order decoder belongs to the module that owns the type. Imported rather
# than repeated: a second implementation of one decoding contract is how two
# readers come to disagree about the same payload.
from alphalab.oms.snapshot import _order, order_v1_to_v2
from alphalab.persistence.decode import (
    as_bool,
    as_decimal,
    as_float,
    as_instant,
    as_int,
    as_mapping,
    as_named_enum,
    as_optional_str,
    as_sequence,
    as_str,
    require,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import SchemaHistory, SchemaStep, require_written_version
from alphalab.runtime.assumptions import describe
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState, RunStep, SkippedRecord
from alphalab.runtime.schedule_check import ScheduleBinding, ScheduleRecording

# The market-record, fill and report decoders belong to the pipeline snapshot,
# which owns the state they came from. Imported for the same reason.
from alphalab.runtime.snapshot import (
    PipelineSnapshot,
    RuntimeObjects,
    _bar,
    _depth_order_event,
    _depth_snapshot,
    _depth_update,
    _fill,
    _quote,
    _report,
    _require_object,
    _tick,
)
from alphalab.runtime.snapshot import _decoded as pipeline_decoded
from alphalab.runtime.snapshot import capture as capture_pipeline
from alphalab.runtime.snapshot import restore as restore_pipeline

__all__ = [
    "RUN_SCHEMA_HISTORY",
    "RUN_SNAPSHOT_SCHEMA",
    "RunObjects",
    "RunSnapshot",
    "SkippedRecordRecord",
    "capture",
    "from_primitives",
    "restore",
]

#: Schema version this module reads and writes. See ADR-0030.
#:
#: A module-local literal rather than ``DEFAULT_SCHEMA_VERSION``, for the reason
#: v2.6 gave for the portfolio, v2.9 for the pipeline and v2.13 for the run-state
#: envelope: that constant also versions ``BaseEvent``, so
#: bumping it would version every event in the system as a side effect of one
#: subsystem's change.
#:
#: It is the *only* run-envelope constant. It replaces ``SESSION_SNAPSHOT_SCHEMA``
#: and ``BACKTEST_SNAPSHOT_SCHEMA``, which are removed rather than aliased, and it
#: is new, so it has nothing to be compatible with.
#:
#: Version 2 (v3.10) carries the analytics basis the run declares:
#: ``years_elapsed`` may be ``null`` (derive it from the equity curve) and
#: ``periods_per_year`` is new -- and whether the run stops when a strategy fails
#: (``halt_on_strategy_failure``). Version 3 (v3.11) writes the orders each
#: recorded step carries in the OMS's version-2 form, with their time in force,
#: expiry and stop trigger (ledger EXE-003). Version 4 (v3.12) records how many
#: point-in-time records the run has delivered and the last one's
#: ``(known_at, delivery_id)`` (ledger OFE-009): the cursor that keeps a
#: restored run from delivering one twice -- and how many steps and skipped
#: records a retention policy dropped (``dropped``, ledger PRF-004). Version 5
#: (v4.0) records how the fill policy was configured beside its type
#: (``fill_policy_description``), so that :func:`restore` refuses a fill policy
#: of the right class and other parameters (ledger PER-008). Version 6 (v4.4,
#: ledger FUT-047) records the binding of the schedule the run was given, for a
#: run whose configuration records it in its record
#: (``ScheduleRecording.IN_RECORD``), and may state an instant as a count of whole
#: nanoseconds (ADR-0092). It is written only for a run that needs either: any
#: other is written at version 5, byte for byte as before (:data:`_UNBOUND`).
#: Earlier versions are upgraded by :data:`RUN_SCHEMA_HISTORY`.
RUN_SNAPSHOT_SCHEMA: Final = 6

#: The version a run is written at that records no schedule binding and whose
#: every instant is decimal seconds.
_UNBOUND: Final = 5

_SUBSYSTEM: Final = "run"

#: A market record's payload is a union, so it carries the tag that says which.
_PAYLOAD_TYPES: Mapping[str, Any] = {
    "Quote": _quote,
    "Bar": _bar,
    "Tick": _tick,
    # A run has been fed depth since v4.3 (ADR-0070), and declines a record of it as any
    # other. Until v4.4 it could write one and not read it back (V44-F66).
    "DepthSnapshot": _depth_snapshot,
    "DepthUpdate": _depth_update,
    "DepthOrderEvent": _depth_order_event,
}


@dataclass(frozen=True, slots=True)
class SkippedRecordRecord:
    """One record the run declined to act on, with its payload tagged.

    ``MarketRecord.payload`` is a quote, a bar, a print or one of the depth records;
    without the tag a decoder cannot know which a payload describes.
    """

    payload_type: str
    record: MarketRecord
    reason: str


@dataclass(frozen=True, slots=True)
class RunSnapshot:
    """Complete, JSON-serializable projection of a :class:`RunState`."""

    pipeline: PipelineSnapshot
    mode: ExecutionMode
    seed: int | None
    start_timestamp: float
    ordering: OrderingGuarantee
    max_market_data_age_seconds: float | None
    years_elapsed: float | None
    risk_free_rate: float
    compile_analytics: bool
    fill_policy_type: str
    processed: int
    current_timestamp: float
    last_record_timestamp: float | None
    source_id: str | None
    steps: tuple[RunStep, ...]
    skipped: tuple[SkippedRecordRecord, ...]
    periods_per_year: float | None = None
    halt_on_strategy_failure: bool = False
    #: The instant of the last slice the run closed, or ``None`` (ledger
    #: EXE-004): what stops a restored run closing one instant twice.
    last_slice_at: float | None = None
    #: How many point-in-time records the run delivered, and the last one's
    #: ``(known_at, delivery_id)`` (ledger OFE-009).
    observations_delivered: int = 0
    last_observation: tuple[float, str] | None = None
    #: How many entries the run's own logs dropped before those recorded, by
    #: name -- ``"steps"``, ``"skipped"`` -- when a retention policy trimmed
    #: them. Only non-zero counts are written (ledger PRF-004).
    dropped: Mapping[str, int] = field(default_factory=dict)
    #: How the fill policy was configured, by
    #: :func:`~alphalab.runtime.assumptions.describe` (ledger PER-008); ``None``
    #: only in a payload upgraded from version 4 or earlier, which recorded the
    #: policy's type alone.
    fill_policy_description: str | None = None
    #: The binding of the schedule the run was given, when its configuration
    #: records it (v4.4, FUT-047); ``None`` otherwise, and not written at all at
    #: version 5, which knew none.
    schema_version: int = _UNBOUND
    schedule_binding: ScheduleBinding | None = None

    def __serializable__(self) -> dict[str, Any]:
        """Every field, but ``schedule_binding`` at version 5 (v4.4).

        So a run that needs nothing version 6 records -- every run before v4.4,
        and every run since that does not choose to -- is written at version 5
        without the key, byte for byte as it was. Version 6 always writes it,
        ``null`` for a run that records none, so one lost from it is noticed.
        """

        written = dict(zip(_RUN_SNAPSHOT_FIELDS, _run_snapshot_values(self), strict=True))
        if self.schema_version == _UNBOUND:
            del written["schedule_binding"]
        return written


#: RunSnapshot's fields, read in order by one fixed getter: what its projection writes.
_RUN_SNAPSHOT_FIELDS: Final = tuple(field.name for field in fields(RunSnapshot))
_run_snapshot_values: Final = attrgetter(*_RUN_SNAPSHOT_FIELDS)


@dataclass(frozen=True, slots=True)
class RunObjects:
    """The live objects a run snapshot records but does not carry.

    Attributes:
        pipeline: What :func:`alphalab.runtime.snapshot.restore` requires --
            sizing model, simulator, strategy instances and the optional
            instrument registry.
        fill_policy: How a simulated venue answers each order. A policy object,
            so it is recorded by type and supplied back like the rest.
    """

    pipeline: RuntimeObjects
    fill_policy: FillPolicy


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------


def _counted(snapshot: RunSnapshot) -> bool:
    """Whether an instant of the run's own counts whole nanoseconds (ADR-0092).

    The pipeline is a payload of its own and says so for itself.
    """

    return holds_whole_nanoseconds(
        (
            snapshot.start_timestamp,
            snapshot.current_timestamp,
            snapshot.last_record_timestamp,
            snapshot.last_slice_at,
            snapshot.last_observation,
            snapshot.steps,
            snapshot.skipped,
        )
    )


def capture(state: RunState) -> RunSnapshot:
    """Project ``state`` into its complete serializable snapshot.

    The pipeline configuration is carried once, by the nested pipeline snapshot,
    because the run's copy is the same object.
    """

    snapshot = RunSnapshot(
        pipeline=capture_pipeline(state.pipeline),
        mode=state.config.mode,
        seed=state.config.seed,
        start_timestamp=state.config.start_timestamp,
        ordering=state.config.ordering,
        max_market_data_age_seconds=state.config.max_market_data_age_seconds,
        years_elapsed=state.config.years_elapsed,
        risk_free_rate=state.config.risk_free_rate,
        compile_analytics=state.config.compile_analytics,
        periods_per_year=state.config.periods_per_year,
        halt_on_strategy_failure=state.config.halt_on_strategy_failure,
        fill_policy_type=type(state.config.fill_policy).__name__,
        fill_policy_description=describe(state.config.fill_policy),
        processed=state.processed,
        current_timestamp=state.current_timestamp,
        last_record_timestamp=state.last_record_timestamp,
        last_slice_at=state.last_slice_at,
        observations_delivered=state.observations_delivered,
        last_observation=state.last_observation,
        source_id=state.source_id,
        steps=state.steps.to_tuple(),
        skipped=tuple(
            SkippedRecordRecord(type(entry.record.payload).__name__, entry.record, entry.reason)
            for entry in state.skipped
        ),
        dropped={
            name: count
            for name, count in (("skipped", state.skipped.dropped), ("steps", state.steps.dropped))
            if count
        },
        schedule_binding=state.schedule_binding,
    )
    if state.schedule_binding is None and not _counted(snapshot):
        return snapshot
    return replace(snapshot, schema_version=RUN_SNAPSHOT_SCHEMA)


def _recorded_configuration(snapshot: RunSnapshot) -> dict[str, Any]:
    """The configuration a run's record carries: the text ``configuration_id`` hashes.

    Moved unchanged from :mod:`alphalab.lifecycle.reproducibility` (v4.3,
    ADR-0055), which still derives every identity from it: a captured run's
    trace starts from the same configuration identity, and
    :mod:`alphalab.backtesting` may not import the lifecycle.
    """

    strategies = sorted(snapshot.pipeline.strategy, key=lambda record: record.strategy_id)
    recorded: dict[str, Any] = {
        "pipeline": snapshot.pipeline.config,
        "mode": snapshot.mode,
        "start_timestamp": snapshot.start_timestamp,
        "ordering": snapshot.ordering,
        "max_market_data_age_seconds": snapshot.max_market_data_age_seconds,
        "years_elapsed": snapshot.years_elapsed,
        "risk_free_rate": snapshot.risk_free_rate,
        "compile_analytics": snapshot.compile_analytics,
        "fill_policy_type": snapshot.fill_policy_type,
        # How the fill policy was configured, as the pipeline's record carries
        # the sizing model's and the simulator's (ledger PER-008): two runs that
        # differ only in a cost or fill parameter are two configurations.
        "fill_policy_description": snapshot.fill_policy_description,
        "strategies": [
            {
                "strategy_id": record.strategy_id,
                "instance_type": record.instance_type,
                **record.configured,
                "subscriptions": list(record.subscriptions),
            }
            for record in strategies
        ],
    }
    if snapshot.schedule_binding is not None:
        # A run recording its schedule's binding is configured so (FUT-047):
        # named only then, so every other configuration keeps its identity.
        recorded["schedule_recording"] = ScheduleRecording.IN_RECORD.name
    return recorded


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


def restore(
    snapshot: RunSnapshot, objects: RunObjects, *, instruments_digest: str | None = None
) -> RunState:
    """Rebuild the state a snapshot was captured from.

    The pipeline is rebuilt first, and its configuration becomes the run
    configuration's, so the two cannot disagree. Construction-time validation is
    re-applied by the pipeline's own restore. ``instruments_digest`` (FUT-041)
    holds the supplied registry to the terms it names -- a manifest's
    ``instruments_digest``, say -- since a run snapshot is the run's identity and
    records none of its own.

    Returns:
        The reconstructed run. No identifier source is installed and no record is
        processed: continuing is :meth:`~alphalab.runtime.run.RunEngine.resume`
        plus :meth:`~alphalab.runtime.run.RunEngine.advance`.

    Raises:
        StateDecodeError: If a required live object is missing, of the wrong
            type, or configured otherwise than the snapshot recorded, or the
            record states what no run is configured with.
        RuntimeValidationError: If the restored configuration fails a validation
            ``initialize`` enforces.
    """

    pipeline = restore_pipeline(
        snapshot.pipeline, objects.pipeline, instruments_digest=instruments_digest
    )
    fill_policy = _require_object(
        objects.fill_policy,
        snapshot.fill_policy_type,
        "fill policy",
        snapshot.fill_policy_description,
    )

    try:
        config = RunConfig(
            pipeline=pipeline.config,
            mode=snapshot.mode,
            fill_policy=fill_policy,
            seed=snapshot.seed,
            start_timestamp=snapshot.start_timestamp,
            ordering=snapshot.ordering,
            max_market_data_age_seconds=snapshot.max_market_data_age_seconds,
            years_elapsed=snapshot.years_elapsed,
            risk_free_rate=snapshot.risk_free_rate,
            periods_per_year=snapshot.periods_per_year,
            halt_on_strategy_failure=snapshot.halt_on_strategy_failure,
            compile_analytics=snapshot.compile_analytics,
            schedule_recording=ScheduleRecording.BESIDE
            if snapshot.schedule_binding is None
            else ScheduleRecording.IN_RECORD,
        )
    except AlphaLabValidationError as refused:
        raise StateDecodeError(f"The record's configuration is not a run's: {refused}") from refused
    return RunState(
        config=config,
        pipeline=pipeline,
        processed=snapshot.processed,
        current_timestamp=snapshot.current_timestamp,
        last_record_timestamp=snapshot.last_record_timestamp,
        last_slice_at=snapshot.last_slice_at,
        observations_delivered=snapshot.observations_delivered,
        last_observation=snapshot.last_observation,
        source_id=snapshot.source_id,
        steps=AppendOnlyLog.restored(snapshot.steps, snapshot.dropped.get("steps", 0)),
        skipped=AppendOnlyLog.restored(
            (SkippedRecord(entry.record, entry.reason) for entry in snapshot.skipped),
            snapshot.dropped.get("skipped", 0),
        ),
        schedule_binding=snapshot.schedule_binding,
    )


# ---------------------------------------------------------------------------
# Decoding a JSON payload back into snapshot types
# ---------------------------------------------------------------------------


def _oms_order(value: Any, where: str) -> OMSOrder:
    return _order(as_mapping(value, where))


def _step(value: Any, where: str) -> RunStep:
    payload = as_mapping(value, where)

    def items(key: str, decode: Any) -> tuple[Any, ...]:
        return tuple(
            decode(item, f"{where}.{key}[{index}]")
            for index, item in enumerate(as_sequence(require(payload, key), f"{where}.{key}"))
        )

    return RunStep(
        index=as_int(require(payload, "index"), f"{where}.index"),
        event_id=as_str(require(payload, "event_id"), f"{where}.event_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        orders=items("orders", _oms_order),
        reports=items("reports", _report),
        fills=items("fills", _fill),
        equity=as_decimal(require(payload, "equity"), f"{where}.equity"),
    )


def _skipped(value: Any, where: str) -> SkippedRecordRecord:
    payload = as_mapping(value, where)
    payload_type = as_str(require(payload, "payload_type"), f"{where}.payload_type")
    decode = _PAYLOAD_TYPES.get(payload_type)
    if decode is None:
        known = ", ".join(sorted(_PAYLOAD_TYPES))
        raise StateDecodeError(
            f"{where}.payload_type is not a market payload: {payload_type!r}; "
            f"expected one of {known}"
        )

    record = as_mapping(require(payload, "record"), f"{where}.record")
    return SkippedRecordRecord(
        payload_type=payload_type,
        record=MarketRecord(
            event_id=as_str(require(record, "event_id"), f"{where}.record.event_id"),
            timestamp=as_instant(require(record, "timestamp"), f"{where}.record.timestamp"),
            payload=decode(require(record, "payload"), f"{where}.record.payload"),
        ),
        reason=as_str(require(payload, "reason"), f"{where}.reason"),
    )


def _optional_float(value: Any, where: str) -> float | None:
    return None if value is None else as_float(value, where)


def _optional_instant(value: Any, where: str) -> float | None:
    return None if value is None else as_instant(value, where)


def _optional_int(value: Any, where: str) -> int | None:
    return None if value is None else as_int(value, where)


#: How every run payload a release has written is read by this one. See
#: :mod:`alphalab.persistence.upgrade`.
def _v1_to_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """Add the analytics basis v3.10 records, as a version-1 run meant it.

    A version-1 run declared no ``periods_per_year`` -- v3.9 annualized every
    run with 252 without asking -- so the upgraded run declares none, and a
    report compiled after it resumes observes the figure from the curve and
    says so. Its ``years_elapsed`` is kept exactly as recorded.
    """

    # No run before v3.10 could stop on a strategy failure; each ran on.
    return {**payload, "periods_per_year": None, "halt_on_strategy_failure": False}


def _v2_to_v3(payload: dict[str, Any]) -> dict[str, Any]:
    """Carry each recorded step's orders into the OMS's version-2 form, and record no slice.

    A step keeps copies of the orders its record produced; they are OMS orders,
    and they upgrade by the OMS's own rule
    (:func:`~alphalab.oms.snapshot.order_v1_to_v2`) -- every one of them a day
    order with no expiry and no stop, which is what a version-2 run could place.
    A version-2 run closed no slice: no driver could (ledger EXE-004).
    """

    steps = [
        {**step, "orders": [order_v1_to_v2(order) for order in step["orders"]]}
        if isinstance(step, dict) and isinstance(step.get("orders"), list)
        else step
        for step in payload.get("steps", ())
    ]
    return {**payload, "steps": steps, "last_slice_at": None}


def _v3_to_v4(payload: dict[str, Any]) -> dict[str, Any]:
    """Record that a version-3 run delivered no point-in-time record and dropped no step.

    None could: nothing on the execution path delivered one before v3.12
    (ledger OFE-009), and no run trimmed its steps (PRF-004).
    """

    return {**payload, "observations_delivered": 0, "last_observation": None, "dropped": {}}


def _v5_to_v6(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-5 run recorded no schedule binding: the choice did not exist.

    One that carries a binding is refused, never read with it dropped: a run
    recording its schedule is written at version 6 (v4.4, FUT-047).
    """

    if "schedule_binding" in payload:
        raise StateDecodeError(
            "run snapshot declares schema version 5 and carries a schedule binding, which "
            "only a version-6 run records."
        )
    return {**payload, "schedule_binding": None}


def _v4_to_v5(payload: dict[str, Any]) -> dict[str, Any]:
    """Record that a version-4 run does not say how its fill policy was configured.

    Version 4 wrote the fill policy's type alone (ledger PER-008); ``None`` is
    "not recorded", and :func:`restore` checks such a policy by its type, as the
    release that wrote the payload did.
    """

    return {**payload, "fill_policy_description": None}


def _dropped(value: Any) -> dict[str, int]:
    payload = as_mapping(value, "dropped")
    counts: dict[str, int] = {}
    for name, count in payload.items():
        if name not in ("skipped", "steps"):
            raise StateDecodeError(
                f"dropped names {name!r}; the run's own logs are 'steps' and 'skipped'."
            )
        number = as_int(count, f"dropped.{name}")
        if number < 1:
            raise StateDecodeError(
                f"dropped.{name} is {number}; only a positive count of dropped entries is written."
            )
        counts[name] = number
    return counts


RUN_SCHEMA_HISTORY = SchemaHistory(
    _SUBSYSTEM,
    RUN_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 records the analytics basis the run declares",
            upgrade=_v1_to_v2,
            adds=("periods_per_year", "halt_on_strategy_failure"),
        ),
        SchemaStep(
            2,
            "version 3 writes each step's orders in the OMS's version-2 form, and the "
            "instant of the last slice the run closed",
            upgrade=_v2_to_v3,
            adds=("last_slice_at",),
        ),
        SchemaStep(
            3,
            "version 4 records the point-in-time records the run delivered and the steps it "
            "dropped; no earlier run delivered any or dropped one",
            upgrade=_v3_to_v4,
            adds=("observations_delivered", "last_observation", "dropped"),
        ),
        SchemaStep(
            4,
            "version 5 records how the fill policy was configured; a version-4 run recorded "
            "its type alone, and is checked by type alone",
            upgrade=_v4_to_v5,
            adds=("fill_policy_description",),
        ),
        SchemaStep(
            5,
            "version 6 records the binding of the schedule a run was given, for a run "
            "configured to record it (v4.4, FUT-047), and may state an instant as a count of "
            "whole nanoseconds (ADR-0092); a version-5 run recorded none, and its every instant "
            "is decimal seconds",
            upgrade=_v5_to_v6,
            in_place=False,
        ),
    ),
)


def _binding(value: Any) -> ScheduleBinding | None:
    if value is None:
        return None
    record = as_mapping(value, "schedule_binding")
    try:
        return ScheduleBinding(
            as_str(require(record, "scheme"), "schedule_binding.scheme"),
            as_optional_str(require(record, "digest"), "schedule_binding.digest"),
        )
    except ValueError as error:
        raise StateDecodeError(f"schedule_binding is not a binding: {error}") from error


def _cursor(value: Any, where: str) -> tuple[float, str] | None:
    if value is None:
        return None
    pair = as_sequence(value, where)
    if len(pair) != 2:
        raise StateDecodeError(f"{where} must be [known_at, delivery_id], got {value!r}.")
    return as_instant(pair[0], f"{where}[0]"), as_str(pair[1], f"{where}[1]")


def from_primitives(payload: Mapping[str, Any]) -> RunSnapshot:
    """Decode a JSON-decoded snapshot payload back into :class:`RunSnapshot`.

    The nested pipeline payload is decoded by the module that owns it, so its
    version and its field errors reach the caller as its own rather than being
    normalized here.

    Raises:
        StateDecodeError: If the payload is not an object, declares no schema
            version or one this build does not read, is missing a field, or holds
            a value of the wrong type. The message names the field. A v2.13
            session or backtest payload is one this build does not read; see the
            module docstring for why it is refused rather than filled in.
    """

    return _decoded(payload)


def _decoded(payload: Mapping[str, Any], *, merged: bool = False) -> RunSnapshot:
    """:func:`from_primitives`; ``merged`` for a payload a chain of checkpoints was put into."""

    payload = as_mapping(payload, "run snapshot")
    payload, version = RUN_SCHEMA_HISTORY.read(payload)
    binding = _binding(require(payload, "schedule_binding"))

    def sequence(key: str, decode: Any) -> tuple[Any, ...]:
        return tuple(
            decode(item, f"{key}[{index}]")
            for index, item in enumerate(as_sequence(require(payload, key), key))
        )

    snapshot = RunSnapshot(
        pipeline=pipeline_decoded(
            as_mapping(require(payload, "pipeline"), "pipeline"), merged=merged
        ),
        mode=as_named_enum(ExecutionMode, require(payload, "mode"), "mode"),
        seed=_optional_int(require(payload, "seed"), "seed"),
        start_timestamp=as_instant(require(payload, "start_timestamp"), "start_timestamp"),
        ordering=as_named_enum(OrderingGuarantee, require(payload, "ordering"), "ordering"),
        max_market_data_age_seconds=_optional_float(
            require(payload, "max_market_data_age_seconds"), "max_market_data_age_seconds"
        ),
        years_elapsed=_optional_float(require(payload, "years_elapsed"), "years_elapsed"),
        risk_free_rate=as_float(require(payload, "risk_free_rate"), "risk_free_rate"),
        periods_per_year=_optional_float(require(payload, "periods_per_year"), "periods_per_year"),
        compile_analytics=as_bool(require(payload, "compile_analytics"), "compile_analytics"),
        halt_on_strategy_failure=as_bool(
            require(payload, "halt_on_strategy_failure"), "halt_on_strategy_failure"
        ),
        fill_policy_type=as_str(require(payload, "fill_policy_type"), "fill_policy_type"),
        fill_policy_description=as_optional_str(
            require(payload, "fill_policy_description"), "fill_policy_description"
        ),
        processed=as_int(require(payload, "processed"), "processed"),
        current_timestamp=as_instant(require(payload, "current_timestamp"), "current_timestamp"),
        last_record_timestamp=_optional_instant(
            require(payload, "last_record_timestamp"), "last_record_timestamp"
        ),
        last_slice_at=_optional_instant(require(payload, "last_slice_at"), "last_slice_at"),
        observations_delivered=as_int(
            require(payload, "observations_delivered"), "observations_delivered"
        ),
        last_observation=_cursor(require(payload, "last_observation"), "last_observation"),
        source_id=as_optional_str(require(payload, "source_id"), "source_id"),
        steps=sequence("steps", _step),
        skipped=sequence("skipped", _skipped),
        dropped=_dropped(require(payload, "dropped")),
        schedule_binding=binding,
    )
    counted = _counted(snapshot)
    written = _UNBOUND if binding is None and not counted else RUN_SNAPSHOT_SCHEMA
    # One state has one payload: version 6 is written when, and only when, the run
    # records its schedule's binding (v4.4, FUT-047) or an instant of its own counts
    # nanoseconds (ADR-0092).
    require_written_version(
        _SUBSYSTEM,
        version,
        written,
        current=RUN_SNAPSHOT_SCHEMA,
        earliest=_UNBOUND,
        counted=counted,
        subject=f"a run recording {'a' if binding is not None else 'no'} schedule binding",
        merged=merged,
    )
    return replace(snapshot, schema_version=written)
