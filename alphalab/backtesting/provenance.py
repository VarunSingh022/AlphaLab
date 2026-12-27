"""Run provenance: what a run was given that its record does not name (ADR-0053, v4.3).

A run's ``result_id`` is the digest of its complete record (ADR-0049), and the
record keeps the effects of the inputs a driver applied, not the inputs: a
:class:`~alphalab.backtesting.schedule.RunSchedule`'s rates leave no event of
their own, and the instrument registry is recorded by type (ADR-0023). Putting
either into the record would move every identity, so neither is put there. A
:class:`RunProvenance` records them beside the run instead: a content-addressed
record naming its subject -- a finished run by its ``result_id``, or a snapshot
or checkpoint payload by the digest of its own text -- and what the subject was
given, the effective schedule by its
:class:`~alphalab.runtime.schedule_check.ScheduleBinding` and the registry by
its digest. It is evidence, filed in an
:class:`~alphalab.model_registry.evidence.EvidenceStore` like a manifest, and
:func:`verify_provenance` re-derives every digest it states before saying what
it shows.

Provenance comes from plain functions -- :func:`run_provenance`,
:func:`payload_provenance` -- never from a driver flag: no driver's signature
or return type changes. They draw no identifier, read no clock, and never
serialize a run a second time: a result's id is taken from the caller where it
was already computed (``digest_run(result).result_id``), and a payload's digest
is of the payload's own text.

What it proves, and what it does not (answering ADR-0017)
---------------------------------------------------------
Provenance is tamper-evident, not substitution-proof. Attaching it to another
run or payload, supplying another schedule or another registry, or editing it
is detected, because each digest is recomputed and the record's own identity
covers its fields. Anyone who can run code can produce a consistent set of run,
schedule and provenance; only a rerun detects that, and a matching digest is
not a statement that the schedule is authentic or was independently verified.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Final

from alphalab.alt_data.streaming import ObservationDelivery
from alphalab.backtesting.exceptions import BacktestError
from alphalab.backtesting.schedule import RunSchedule, ScheduleKind
from alphalab.backtesting.state import BacktestResult
from alphalab.common.constants import DEFAULT_ENCODING
from alphalab.common.instant import Instant
from alphalab.common.serialization import to_serializable
from alphalab.data.packs import PackCitation
from alphalab.data.transforms import TransformCitation
from alphalab.persistence.decode import (
    as_instant,
    as_mapping,
    as_optional_str,
    as_sequence,
    as_str,
    require,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import serialize
from alphalab.persistence.upgrade import (
    SchemaHistory,
    require_written_version,
    whole_nanoseconds_step,
)
from alphalab.runtime.run import RunState
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.runtime.schedule_check import ScheduleBinding, ScheduleVerification

__all__ = [
    "RUN_PROVENANCE_HISTORY",
    "RUN_PROVENANCE_SCHEMA",
    "RUN_PROVENANCE_SCHEME",
    "ProvenanceError",
    "RunProvenance",
    "SubjectKind",
    "delivery_disagreement",
    "payload_provenance",
    "provenance_from_primitives",
    "run_provenance",
    "verify_provenance",
]

#: The identity scheme of a :class:`RunProvenance`, rendered first in its canonical key.
RUN_PROVENANCE_SCHEME: Final = "alphalab.run_provenance.v1"

#: Version of a stored provenance record's fields: 1 in v4.3, and 2 for a record
#: whose ``produced_at`` counts whole nanoseconds, written only for one (v4.4, ADR-0092).
RUN_PROVENANCE_SCHEMA: Final = 2

#: What a record made at a decimal second is written at, as v4.3 wrote it.
_DECIMAL_SECONDS: Final = 1

#: Every provenance version a release wrote, each read by this one.
RUN_PROVENANCE_HISTORY: Final = SchemaHistory(
    "run provenance", RUN_PROVENANCE_SCHEMA, (whole_nanoseconds_step(1),)
)


class SubjectKind:
    """What a :class:`RunProvenance` is about. Plain strings, so the record stays JSON."""

    #: A finished run, by its ``result_id``.
    RESULT: Final = "result"
    #: A run snapshot's or a checkpoint's payload, by the SHA-256 of its exact text.
    PAYLOAD: Final = "payload"


_SUBJECT_KINDS: Final = frozenset({SubjectKind.RESULT, SubjectKind.PAYLOAD})


class ProvenanceError(BacktestError):
    """Provenance that does not describe the run, payload or schedule it is checked against.

    Nothing is changed by the refusal; supplying the right subject, schedule or
    provenance and checking again is always possible.
    """


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode(DEFAULT_ENCODING)).hexdigest()


@dataclass(frozen=True, slots=True)
class RunProvenance:
    """What a run or a payload was given that its record does not name (ADR-0053).

    Attributes:
        subject_kind: ``"result"`` or ``"payload"`` (:class:`SubjectKind`).
        subject_digest: For a result, its ``result_id``; for a payload, the
            SHA-256 of its exact text -- for a finished run's snapshot the two
            are the same digest.
        schedule: The binding of the effective schedule the run was given --
            the one its drivers merge observations into -- or of none.
        instruments_digest: The digest of the instrument registry the run held
            (:func:`~alphalab.instrument.snapshot.registry_digest`), or ``None``
            for one that held none or a payload read without its registry.
        packs: The reference packs the run's inputs were read from, by their
            citation -- id, version and digest (v4.3, plan G.1.3, ADR-0059).
            Recorded and hashed only when there are any, so a record that
            cites none is the record it always was.
        transforms: The dataset transforms the run's data was derived by --
            a continuous futures series' splice -- each by its scheme and
            identity (v4.3, ADR-0066 section 5). Recorded and hashed only when
            there are any, as packs are.
        produced_at: When the record was made, as the caller says; kept and
            never part of the identity, which describes the run and not the
            moment it was described.
        scheme: The identity scheme, :data:`RUN_PROVENANCE_SCHEME`.
        schema_version: The stored record's version: the one its
            ``produced_at`` is written at, whatever is given here, and as
            little a part of the identity.
    """

    subject_kind: str
    subject_digest: str
    schedule: ScheduleBinding
    instruments_digest: str | None = None
    produced_at: float | None = field(default=None, compare=False)
    scheme: str = RUN_PROVENANCE_SCHEME
    schema_version: int = field(default=_DECIMAL_SECONDS, compare=False)
    packs: tuple[PackCitation, ...] = ()
    transforms: tuple[TransformCitation, ...] = ()

    def __post_init__(self) -> None:
        if self.subject_kind not in _SUBJECT_KINDS:
            raise ValueError(
                f"A provenance subject is one of {sorted(_SUBJECT_KINDS)}, not "
                f"{self.subject_kind!r}."
            )
        for name in ("subject_digest", "instruments_digest"):
            value = getattr(self, name)
            if value is not None and (len(value) != 64 or value.strip("0123456789abcdef")):
                raise ValueError(f"{name} is a SHA-256 digest in lowercase hex, not {value!r}.")
        counted = type(self.produced_at) is Instant
        object.__setattr__(
            self, "schema_version", RUN_PROVENANCE_SCHEMA if counted else _DECIMAL_SECONDS
        )
        packs = tuple(self.packs)
        if not all(isinstance(pack, PackCitation) for pack in packs):
            raise ValueError(f"packs are PackCitations, not {packs!r}.")
        if len({(pack.pack_id, pack.version) for pack in packs}) != len(packs):
            raise ValueError("A pack is cited once: two citations name one pack and version.")
        object.__setattr__(
            self, "packs", tuple(sorted(packs, key=lambda p: (p.pack_id, p.version)))
        )
        transforms = tuple(self.transforms)
        if not all(isinstance(t, TransformCitation) for t in transforms):
            raise ValueError(f"transforms are TransformCitations, not {transforms!r}.")
        if len(set(transforms)) != len(transforms):
            raise ValueError("A transform is cited once.")
        object.__setattr__(
            self,
            "transforms",
            tuple(sorted(transforms, key=lambda t: (t.scheme, t.transform_id))),
        )

    def __serializable__(self) -> dict[str, Any]:
        """The stored record: ``packs`` and ``transforms`` written only when there are any."""

        # Field by field, as the serializer converts a dataclass: converting
        # ``self`` would ask this projection again.
        return {
            f.name: to_serializable(getattr(self, f.name))
            for f in fields(self)
            if f.name not in ("packs", "transforms") or getattr(self, f.name)
        }

    @property
    def canonical_key(self) -> str:
        """What :attr:`provenance_id` hashes: one ``label=value`` line per field, in order.

        ``produced_at`` is not in it; ``instruments`` appears only when a
        registry digest is recorded, a ``pack`` line for each pack cited, in
        order, only when one is, and a ``transform`` line for each transform
        cited, likewise.
        """

        lines = [
            self.scheme,
            f"subject.kind={self.subject_kind}",
            f"subject.digest={self.subject_digest}",
            f"schedule.scheme={self.schedule.scheme}",
            f"schedule.digest={self.schedule.digest}",
        ]
        if self.instruments_digest is not None:
            lines.append(f"instruments={self.instruments_digest}")
        lines.extend(f"pack={p.pack_id}|{p.version}|{p.digest}" for p in self.packs)
        lines.extend(f"transform={t.scheme}|{t.transform_id}" for t in self.transforms)
        return "\n".join(lines)

    @property
    def provenance_id(self) -> str:
        """SHA-256 of :attr:`canonical_key`: the record's identity."""

        return _sha256(self.canonical_key)

    @property
    def evidence_kind(self) -> str:
        """What kind of evidence this is, for an evidence store."""

        return "run_provenance"

    @property
    def evidence_identity(self) -> str:
        """What identifies it there: its :attr:`provenance_id`."""

        return self.provenance_id


def _citations(value: Any) -> tuple[PackCitation, ...]:
    out = []
    for index, item in enumerate(as_sequence(value, "packs")):
        where = f"packs[{index}]"
        cited = as_mapping(item, where)
        out.append(
            PackCitation(
                as_str(require(cited, "pack_id"), f"{where}.pack_id"),
                as_str(require(cited, "version"), f"{where}.version"),
                as_str(require(cited, "digest"), f"{where}.digest"),
            )
        )
    return tuple(out)


def _transform_citations(value: Any) -> tuple[TransformCitation, ...]:
    out = []
    for index, item in enumerate(as_sequence(value, "transforms")):
        where = f"transforms[{index}]"
        cited = as_mapping(item, where)
        out.append(
            TransformCitation(
                as_str(require(cited, "scheme"), f"{where}.scheme"),
                as_str(require(cited, "transform_id"), f"{where}.transform_id"),
            )
        )
    return tuple(out)


def provenance_from_primitives(payload: Mapping[str, Any]) -> RunProvenance:
    """The provenance record ``serialize`` wrote, read back and checked field by field.

    Raises:
        StateDecodeError: If a field is missing or of the wrong type, the
            version is one this build does not read, or a value is not one a
            :class:`RunProvenance` can hold.
    """

    payload, declared = RUN_PROVENANCE_HISTORY.read(as_mapping(payload, "run provenance"))
    schedule = as_mapping(require(payload, "schedule"), "schedule")
    produced = require(payload, "produced_at")
    try:
        provenance = RunProvenance(
            subject_kind=as_str(require(payload, "subject_kind"), "subject_kind"),
            subject_digest=as_str(require(payload, "subject_digest"), "subject_digest"),
            schedule=ScheduleBinding(
                as_str(require(schedule, "scheme"), "schedule.scheme"),
                as_optional_str(require(schedule, "digest"), "schedule.digest"),
            ),
            instruments_digest=as_optional_str(
                require(payload, "instruments_digest"), "instruments_digest"
            ),
            produced_at=None if produced is None else as_instant(produced, "produced_at"),
            scheme=as_str(require(payload, "scheme"), "scheme"),
            packs=_citations(payload.get("packs", ())),
            transforms=_transform_citations(payload.get("transforms", ())),
        )
    except ValueError as refused:
        raise StateDecodeError(f"run provenance: {refused}") from None
    require_written_version(
        "run provenance",
        declared,
        provenance.schema_version,
        current=RUN_PROVENANCE_SCHEMA,
        earliest=_DECIMAL_SECONDS,
        counted=provenance.schema_version == RUN_PROVENANCE_SCHEMA,
    )
    return provenance


def _effective(
    schedule: RunSchedule | None, observations: Iterable[ObservationDelivery[Any]]
) -> RunSchedule | None:
    """The schedule a driver applies: ``schedule`` with ``observations`` merged in."""

    added = tuple(observations)
    if schedule is None:
        return RunSchedule.of(observations=added) if added else None
    return schedule.with_observations(added)


def _binding(schedule: RunSchedule | None) -> ScheduleBinding:
    return (schedule if schedule is not None else RunSchedule()).binding


def delivery_disagreement(run: RunState, schedule: RunSchedule | None) -> str | None:
    """Why ``schedule`` cannot be the one ``run`` was given, read from the run's own record.

    A run records how many observations it delivered and the last one's
    delivery id, and keeps every volatility surface and auction publication it
    was delivered, each by source and version (REP-009). A schedule claimed for
    it must hold every one of them. Nothing in a record says whether a run was
    given rates or settlements, so those are taken as given. ``None`` when the
    record and the schedule agree.
    """

    pipeline = run.pipeline
    kept = [
        (ScheduleKind.SURFACE, f"{o.source}|{o.version}|{underlying}")
        for underlying, items in pipeline.risk.surfaces.items()
        for o in items
    ] + [
        (ScheduleKind.AUCTION, f"{d.source}|{d.version}|{asset}")
        for asset, items in pipeline.market.auctions.items()
        for d in items
    ]
    if kept:
        if schedule is None:
            return (
                f"The run was delivered {len(kept)} surfaces or auction publications and no "
                "schedule was given: a manifest naming none would claim the run read no input "
                "beyond its dataset."
            )
        held = {(entry.kind, entry.identity) for entry in schedule.entries}
        missing = [identity for identity in kept if identity not in held]
        if missing:
            kind, identity = missing[0]
            return (
                f"The run was delivered {kind.value} {identity!r}, which the schedule does not "
                "hold; it is not the schedule this run was given."
            )
    if schedule is None:
        return None
    delivered = {
        entry.identity for entry in schedule.entries if entry.kind is ScheduleKind.OBSERVATION
    }
    if run.observations_delivered > len(delivered):
        return (
            f"The run delivered {run.observations_delivered} observations and the schedule "
            f"holds {len(delivered)}: a manifest naming it would claim inputs the run did "
            "not read."
        )
    last = run.last_observation
    if last is not None and last[1] not in delivered:
        return (
            f"The run's last delivery was {last[1]!r}, which the schedule does not hold; "
            "it is not the schedule this run was given."
        )
    return None


def _provenance_disagreement(run: RunState, schedule: RunSchedule | None) -> str | None:
    """Why ``schedule`` cannot be ``run``'s, as provenance reads it: stricter than a manifest.

    :func:`delivery_disagreement`, and one rule more. A run that delivered
    observations was given a schedule holding them, so a binding of none for it
    is refused. A manifest naming no schedule for such a run is not refused, as
    it never was in 4.x: refusing it would change what an existing call
    computes. Provenance is new, and claims no more than the run's record allows.
    """

    if (schedule is None or not schedule) and run.observations_delivered:
        return (
            f"The run delivered {run.observations_delivered} observations, and the provenance "
            "binds no schedule: they came from a schedule the run was given."
        )
    return delivery_disagreement(run, schedule)


def _registry_digest(run: RunState) -> str | None:
    from alphalab.instrument.snapshot import registry_digest

    registry = run.config.pipeline.instruments
    return None if registry is None else registry_digest(registry)


def run_provenance(
    result: BacktestResult,
    *,
    schedule: RunSchedule | None,
    observations: Iterable[ObservationDelivery[Any]] = (),
    result_id: str | None = None,
    produced_at: float | None = None,
    packs: Iterable[PackCitation] = (),
    transforms: Iterable[TransformCitation] = (),
) -> RunProvenance:
    """The provenance of a finished run: its schedule and registry, bound to its ``result_id``.

    Args:
        result: The finished run.
        schedule: The schedule the run was given, or ``None``. Bound as the
            drivers apply it, with ``observations`` merged in (ADR-0053 D-53-4).
        observations: The observations passed to the driver beside the
            schedule, if any.
        result_id: The run's id where it was already computed --
            ``digest_run(result).result_id`` -- so the run is serialized once
            (R53-7). Computed here when not given. Not checked here:
            :func:`verify_provenance` recomputes it.
        produced_at: When the record is made, kept and never hashed.
        packs: The reference packs the run's calendars, records or universes
            were read from, cited (plan G.1.3): each pack's ``citation``.
        transforms: The dataset transforms its data was derived by, cited
            (ADR-0066 section 5): a continuous series' ``citation``.

    Raises:
        ProvenanceError: If the run's own record contradicts the schedule --
            observations, a last delivery, a surface or an auction publication
            it does not hold. Provenance never records a schedule its run
            refutes.
    """

    effective = _effective(schedule, observations)
    disagreement = _provenance_disagreement(result.run, effective)
    if disagreement is not None:
        raise ProvenanceError(disagreement)
    recorded = result.run.schedule_binding
    supplied = _binding(effective)
    if recorded is not None and recorded != supplied:
        # The run's own record names the schedule it was given (v4.4, FUT-047).
        raise ProvenanceError(
            f"The run's record names schedule {recorded.digest} under {recorded.scheme!r}, "
            f"and the schedule supplied is {supplied.digest}: provenance never records a "
            "schedule its run refutes."
        )
    subject = result_id if result_id is not None else _sha256(serialize(capture_run(result.run)))
    return RunProvenance(
        subject_kind=SubjectKind.RESULT,
        subject_digest=subject,
        schedule=_binding(effective),
        instruments_digest=_registry_digest(result.run),
        produced_at=produced_at,
        packs=tuple(packs),
        transforms=tuple(transforms),
    )


def payload_provenance(
    payload: str,
    *,
    schedule: RunSchedule | None,
    observations: Iterable[ObservationDelivery[Any]] = (),
    instruments_digest: str | None = None,
    produced_at: float | None = None,
    packs: Iterable[PackCitation] = (),
    transforms: Iterable[TransformCitation] = (),
) -> RunProvenance:
    """The provenance of a run snapshot's or a checkpoint's payload, bound to its own text.

    For a payload stored beside its provenance -- a bare run snapshot, which
    records no schedule, or a checkpoint written without one. The subject
    digest is the SHA-256 of ``payload`` exactly as stored, so nothing is
    serialized again. ``instruments_digest`` is the held registry's digest, if
    the caller recorded it (FUT-041). The binding is given to
    :meth:`~alphalab.backtesting.schedule.ScheduleCursor.start` as ``expected``
    when the run is continued.
    """

    return RunProvenance(
        subject_kind=SubjectKind.PAYLOAD,
        subject_digest=_sha256(payload),
        schedule=_binding(_effective(schedule, observations)),
        instruments_digest=instruments_digest,
        produced_at=produced_at,
        packs=tuple(packs),
        transforms=tuple(transforms),
    )


def verify_provenance(
    subject: BacktestResult | str,
    provenance: RunProvenance | None,
    schedule: RunSchedule | None,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    result_id: str | None = None,
) -> ScheduleVerification:
    """Check ``provenance`` against its subject and the schedule supplied, and say what it shows.

    Args:
        subject: A finished run, or a payload's exact text.
        provenance: The record to check, or ``None`` for a subject that has
            none -- which is reported, never treated as checked.
        schedule: The schedule claimed for the subject, with ``observations``
            merged as the drivers merge them.
        observations: As for :func:`run_provenance`.
        result_id: A result's id where it was already computed; recomputed
            here when not given.

    Returns:
        ``UNRECORDED`` for no provenance. Otherwise, once the subject's digest
        and the schedule's binding are found to be the recorded ones:
        ``VERIFIED`` for a result whose own delivery record agrees with the
        schedule, ``DECLARED`` for a payload, whose record is not read here,
        and ``NONE_GIVEN`` for a subject bound to no schedule and given none.

    Raises:
        ProvenanceError: If the provenance is of another subject -- another
            kind, another run, another payload -- or binds another schedule, or
            none where one is supplied, or one where none is; or if a result's
            registry is not the one recorded, or its own record contradicts the
            schedule.
    """

    if provenance is None:
        return ScheduleVerification.UNRECORDED
    effective = _effective(schedule, observations)
    if isinstance(subject, str):
        kind, digest = SubjectKind.PAYLOAD, _sha256(subject)
    else:
        kind = SubjectKind.RESULT
        digest = (
            result_id if result_id is not None else _sha256(serialize(capture_run(subject.run)))
        )
    if provenance.subject_kind != kind or provenance.subject_digest != digest:
        raise ProvenanceError(
            f"The provenance is of {provenance.subject_kind} {provenance.subject_digest}, and "
            f"it was checked against {kind} {digest}: it describes another subject."
        )
    supplied = _binding(effective)
    if supplied != provenance.schedule:
        raise ProvenanceError(
            f"The provenance binds schedule {provenance.schedule.digest} under "
            f"{provenance.schedule.scheme!r}, and the schedule supplied is "
            f"{supplied.digest} under {supplied.scheme!r}: it is not the schedule the subject "
            "was given."
        )
    if isinstance(subject, str):
        return (
            ScheduleVerification.NONE_GIVEN
            if supplied.digest is None
            else ScheduleVerification.DECLARED
        )
    held = _registry_digest(subject.run)
    if held != provenance.instruments_digest:
        raise ProvenanceError(
            f"The provenance records registry {provenance.instruments_digest}, and the run "
            f"held {held}: it describes a run under other terms."
        )
    disagreement = _provenance_disagreement(subject.run, effective)
    if disagreement is not None:
        raise ProvenanceError(disagreement)
    return (
        ScheduleVerification.NONE_GIVEN
        if supplied.digest is None
        else ScheduleVerification.VERIFIED
    )
