"""What exact inputs produced this result -- and can it be produced again?

Two questions every research result has to be able to answer, and AlphaLab
answered each only in part:

* A :class:`~alphalab.backtesting.state.BacktestResult` knows its dataset
  (``RunState.source_id``), its seed and its configuration -- and nothing about
  the code that ran, what that code depended on, or which engine executed it.
* A :class:`~alphalab.research.study.StudyResult` knows its study, its dataset
  version and its seed -- and, again, not the engine.
* :class:`~alphalab.lifecycle.evidence.ValidationEvidence` knows a dataset, a
  seed and fifteen numbers. It was never meant to know more: its digest is
  frozen (ADR-0017), and every field added to it would either enter that digest
  and break every recorded promotion, or sit outside it untamper-evidently.

A :class:`ReproducibilityManifest` is the record that joins them. It stores no
result -- there is no result store here and this module does not start one --
and it re-derives nothing a producer already identified. Every identity in it is
*read* from the authority that owns it:

=========================== ===================================================
The dataset                 ``Dataset.require_provenance()`` -- the derived
                            version and the content digest of the exact bytes,
                            checked against the version the result names.
The strategy                a :class:`~alphalab.lifecycle.fingerprint.StrategyFingerprint`
                            -- code, dependencies, parameters, research
                            configuration and the engine it was researched on.
The configuration           a run's own record of it, from
                            :func:`alphalab.runtime.run_snapshot.capture`; a
                            study's canonical key, from
                            :func:`alphalab.research.study.canonical_study_key`.
The seed                    ``RunConfig.seed`` or ``ResearchStudy.seed``, with
                            what the seed *does* stated by :class:`SeedRole`.
The result                  a run's complete canonical record; a study's
                            ``result_id``.
The engine                  supplied by the producer, as an
                            :class:`~alphalab.lifecycle.fingerprint.EngineIdentity`.
=========================== ===================================================

A run's identity is its record, not a summary of it
---------------------------------------------------

:func:`digest_run` hashes the run's complete snapshot, serialized by
:func:`alphalab.persistence.serialize` -- the payload ADR-0029 proves
byte-identical across a real process boundary. Every order, fill, cash movement
and equity point is in it, so a rerun that differs anywhere at all produces a
different digest. The cost is one canonical serialization, linear in the run.

That makes the seed load-bearing. An unseeded run mints its identifiers from
``uuid4`` and **no** rerun can reproduce its record, however deterministic its
economics are; :func:`manifest_for_run` therefore refuses one rather than
recording a reproducibility the result cannot have.

So it does a run that declares a seed and was not named by it (v4.4, V44-F50).
A driver's ``run`` opens the scope a run mints in; a caller who steps one by hand
opens it, and one who did not, or opened it after the run was funded, has a record
with ``uuid4``'s identifiers in it beside a configuration that names a seed. The
manifest is therefore held to the record itself: every order, fill, trade, report
and transaction in it is named by the seed's own stream, once.

Four questions, kept apart
--------------------------

:func:`assess_reproducibility` answers them separately, because collapsing them
into one boolean is how a result comes to be called reproducible because a
digest exists:

1. **Identity** -- does the manifest recompute from its own content?
2. **Metadata completeness** -- is anything it rests on approximate: code
   identified by name rather than content, dependencies short of an exact
   closure?
3. **Rerun** -- did somebody produce the result again from the declared inputs,
   and did it come out the same? :class:`RerunOutcome` distinguishes a rerun
   that diverged from one that was not a rerun of the same inputs at all.
4. **External dependencies** -- what a rerun needs that AlphaLab does not hold.
   Always non-empty: AlphaLab stores no dataset bytes and no strategy code, so
   it never claims self-contained reproduction. A live run's venue executions
   are listed as not recreatable at all.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields
from enum import Enum, auto
from typing import Any, Final, Protocol

from alphalab.backtesting.algorithmic import ExecutionPlan
from alphalab.backtesting.provenance import RunProvenance, SubjectKind, delivery_disagreement
from alphalab.backtesting.schedule import RunSchedule
from alphalab.backtesting.state import AlgorithmicResult, BacktestResult
from alphalab.common.ids import minted_before
from alphalab.lifecycle.exceptions import LifecycleInputError
from alphalab.lifecycle.fingerprint import (
    EngineBuild,
    EngineIdentity,
    StrategyFingerprint,
    verify_fingerprint,
)
from alphalab.persistence.exceptions import PersistenceError
from alphalab.persistence.serializer import serialize
from alphalab.research.study import StudyResult, canonical_study_key
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.run import ExecutionMode
from alphalab.runtime.run_snapshot import _recorded_configuration
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.strategy.adaptive import AdaptiveReplay

__all__ = [
    "MANIFEST_IDENTITY_VERSIONS",
    "REPRODUCIBILITY_MANIFEST_SCHEME",
    "AdaptiveReplayAssessment",
    "DatasetProvenanceView",
    "ExternalInput",
    "ExternalRequirement",
    "ManifestMigration",
    "ReproducibilityAssessment",
    "ReproducibilityManifest",
    "RerunOutcome",
    "ResultKind",
    "RunDigest",
    "SeedRole",
    "SourceBytesView",
    "VersionedDataset",
    "assess_adaptive_replay",
    "assess_reproducibility",
    "canonical_manifest_key",
    "derive_manifest_id",
    "digest_run",
    "external_requirements",
    "manifest_for_run",
    "manifest_for_study",
    "manifest_gaps",
    "migrate_manifest",
    "verify_manifest",
]

#: Scheme tag, and the first line of every canonical manifest key. Frozen for
#: the life of the scheme; changing it is an ADR.
REPRODUCIBILITY_MANIFEST_SCHEME: Final = "alphalab.reproducibility_manifest.v1"

#: The manifest identity contracts this build makes and reads (ADR-0052 option C,
#: ADR-0053). Version 1 is every manifest made before v4.3 and the default; version 2,
#: opt-in, records the instrument registry a run held and cites the run's provenance.
MANIFEST_IDENTITY_VERSIONS: Final = (1, 2)


#: Characters of a record hashed at a time: its UTF-8 bytes are never all held
#: beside it (v4.3, TD-115).
_HASHED_AT_A_TIME: Final = 1 << 24


def _sha256(text: str) -> str:
    """SHA-256 of ``text``'s UTF-8 bytes, fed in slices of :data:`_HASHED_AT_A_TIME`.

    The digest of the whole bytes: UTF-8 encodes each character alone, so the
    slices' encodings are the whole encoding cut at character boundaries. A
    run's record is as large as the run, and encoding it in one piece held a
    second copy of it.
    """

    digest = hashlib.sha256()
    for start in range(0, len(text), _HASHED_AT_A_TIME):
        digest.update(text[start : start + _HASHED_AT_A_TIME].encode("utf-8"))
    return digest.hexdigest()


class SourceBytesView(Protocol):
    """How many bytes a dataset's recorded source held."""

    @property
    def byte_count(self) -> int:
        """The length of the recorded source payload."""
        ...


class DatasetProvenanceView(Protocol):
    """The facts a manifest reads from a dataset's provenance."""

    @property
    def dataset_version(self) -> str:
        """The derived dataset version."""
        ...

    @property
    def content_hash(self) -> str:
        """The digest of the source bytes the version was derived from."""
        ...

    @property
    def source(self) -> SourceBytesView:
        """The recorded source, for the size of what it held."""
        ...


class VersionedDataset(Protocol):
    """A dataset that can state its provenance, or refuse to.

    Structural, so this module reaches a dataset without importing
    :mod:`alphalab.data`: :class:`~alphalab.data.dataset.Dataset` satisfies it
    as it stands, and its ``require_provenance`` is the refusal a dataset with
    no lineage meets here. ``alphalab.api`` is the one module that imports both
    the data layer and the research layer, and a manifest over a study needs
    the second (``test_one_research_authority_per_concept.py``).
    """

    def require_provenance(self) -> DatasetProvenanceView:
        """The dataset's provenance; raises when none was recorded."""
        ...


class ResultKind(Enum):
    """What produced the result a manifest identifies."""

    #: A run through the execution path -- a backtest, a replay, a paper run or
    #: a live run. Which one is recorded in its configuration's ``mode``.
    RUN = auto()

    #: A v3.2 research study.
    STUDY = auto()


class SeedRole(Enum):
    """What a manifest's seed does, so absence and presence each mean one thing."""

    #: ``RunConfig.seed``: the identifier stream a run draws from (ADR-0022).
    #: Required for a run, because without it no rerun reproduces the record.
    IDENTIFIER_STREAM = auto()

    #: ``ResearchStudy.seed``: what every stochastic step of a study draws from.
    STOCHASTIC_STEPS = auto()

    #: The result declares no seed -- a study with no stochastic step. Recorded
    #: as absent, never replaced by a seed nobody chose.
    ABSENT = auto()


class ExternalInput(Enum):
    """What a rerun needs that AlphaLab does not hold."""

    #: The dataset's bytes. AlphaLab records their digest, not the bytes.
    DATASET_BYTES = auto()

    #: The strategy's code, as its fingerprint identifies it.
    STRATEGY_CODE = auto()

    #: The declared dependency set.
    DEPENDENCIES = auto()

    #: The engine version that produced the result.
    ENGINE = auto()

    #: The objects a run records by type only (ADR-0023): its sizing model,
    #: simulator, fill policy, instrument registry and strategy instances.
    LIVE_OBJECTS = auto()

    #: The ``NormalizationPolicy`` that turned the dataset into market records.
    #: A run records the records it read, not the policy that produced them.
    NORMALIZATION_POLICY = auto()

    #: The strategy context factory a run was driven with.
    CONTEXT_FACTORY = auto()

    #: A live run's fills, which a venue decided. No rerun recreates them.
    VENUE_EXECUTIONS = auto()

    #: A versioned input a study named beside its dataset (v3.7) -- an event
    #: set, an observation set, fundamentals, a regime definition -- identified
    #: in the study's configuration and held, like the dataset, by the caller.
    AUXILIARY_DATA = auto()


@dataclass(frozen=True, slots=True)
class ExternalRequirement:
    """One input a rerun must be given from outside AlphaLab.

    Attributes:
        input: Which kind of input.
        detail: Exactly what, identified as precisely as the manifest can.
        recreatable: Whether any rerun could supply it at all. ``False`` only
            for a live run's venue executions.
    """

    input: ExternalInput
    detail: str
    recreatable: bool


# --------------------------------------------------------------------------- #
# A run's record
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class RunDigest:
    """What one run's own canonical record says it was, and what it produced.

    Attributes:
        result_id: SHA-256 of the run's complete record: its
            :class:`~alphalab.runtime.run_snapshot.RunSnapshot`, serialized by
            :func:`alphalab.persistence.serialize`.
        configuration: The recorded configuration as canonical JSON -- the
            pipeline configuration record, the run-level configuration, and
            each strategy's identity, type, runtime configuration and
            subscriptions. Everything the run records about *how* it was
            configured, and nothing about what it did. The seed and the dataset
            are separate fields, so a change to either is attributable.
        configuration_id: SHA-256 of :attr:`configuration`.
        mode: Which environment the run was in.
        seed: The identifier seed, or ``None`` for an unseeded run.
        dataset_id: The stream the run read -- ``RunState.source_id``.
        strategy_ids: Every strategy the run executed, sorted.
        live_objects: ``role=Type`` for every object the run records by type
            only, sorted. Their parameters are not in the record (ADR-0023).
    """

    result_id: str
    configuration: str
    configuration_id: str
    mode: ExecutionMode
    seed: int | None
    dataset_id: str | None
    strategy_ids: tuple[str, ...]
    live_objects: tuple[str, ...]


def digest_run(result: BacktestResult) -> RunDigest:
    """Read a finished run's identities off its own canonical record.

    One capture and one serialization of the whole run: linear in what the run
    did, and the price of an identity that covers all of it.

    Raises:
        LifecycleInputError: If the run's record has no deterministic JSON form
            -- a strategy configured with a value the encoder cannot write --
            in which case it has no canonical identity either.
    """

    try:
        snapshot = capture_run(result.run)
        record = serialize(snapshot)
        configuration = serialize(_recorded_configuration(snapshot))
    except PersistenceError as error:
        raise LifecycleInputError(
            "The run's record cannot be serialized deterministically, so it has no "
            f"canonical identity: {error}"
        ) from error

    config = snapshot.pipeline.config
    objects = [
        f"sizing_model={config.sizing_model_type}",
        f"simulator={config.simulator_type}",
        f"fill_policy={snapshot.fill_policy_type}",
    ]
    if config.instruments_type is not None:
        objects.append(f"instruments={config.instruments_type}")
    objects.extend(
        f"strategy:{record.strategy_id}={record.instance_type}"
        for record in snapshot.pipeline.strategy
    )
    return RunDigest(
        result_id=_sha256(record),
        configuration=configuration,
        configuration_id=_sha256(configuration),
        mode=snapshot.mode,
        seed=snapshot.seed,
        dataset_id=snapshot.source_id,
        strategy_ids=tuple(sorted(record.strategy_id for record in snapshot.pipeline.strategy)),
        live_objects=tuple(sorted(objects)),
    )


# --------------------------------------------------------------------------- #
# The manifest
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ReproducibilityManifest:
    """Everything one result was produced from, and the result's own identity.

    Built by :func:`manifest_for_run` or :func:`manifest_for_study`, which read
    every field from the authority that owns it. Constructing one by hand is
    possible and :func:`verify_manifest` will say whether it holds together.

    Attributes:
        manifest_id: SHA-256 of :func:`canonical_manifest_key`.
        kind: What produced the result.
        result_id: The result's identity -- a run's record digest, or a study's
            ``result_id``.
        dataset_version: The derived dataset version the result was measured
            on.
        dataset_content_hash: The digest of that dataset's source bytes, so a
            rerun knows exactly which bytes to supply.
        configuration: The configuration as its owner renders it: a run's
            recorded configuration as canonical JSON, or a study's canonical
            key.
        configuration_id: SHA-256 of :attr:`configuration`. For a study this is
            the digest half of its ``study_id``.
        seed: The seed, or ``None``.
        seed_role: What the seed does -- and, for ``None``, why there is none.
        engine: The engine that produced the result. Supplied by the producer;
            it may legitimately differ from the engine the strategy was
            fingerprinted under, and :func:`assess_reproducibility` says so when
            it does.
        fingerprint: The strategy, or ``None`` for a study that measured
            features rather than a strategy.
        build: The engine's source digest and time-zone database (v3.11,
            ledger REP-002/DAT-007), or ``None`` where the producer did not
            record one -- which :func:`manifest_gaps` reports. Rendered into the
            identity only when recorded, so a manifest derived before v3.11
            still verifies.
        schedule_digest: The digest of the run's
            :class:`~alphalab.backtesting.schedule.RunSchedule` -- every
            observation, rate, funding, cash flow, split, timer and settlement
            it was given (v4.1.1, ledger FUT-005) -- or ``None`` where the run
            was given none, or the producer recorded none. Rendered into the
            identity only when recorded, as ``build`` is, so every earlier
            manifest keeps its id.
        dataset_parts: For a run over a combined dataset
            (:class:`~alphalab.api.CombinedDataset`), each part's
            ``(dataset_version, content_hash)`` in the order the run read them
            (v4.1.1, ledger FUT-005) -- the exact datasets a rerun is given
            back; empty for a single dataset. Rendered into the identity only
            when present, and checked by :func:`verify_manifest` to derive the
            combined version and content hash.
        execution_plan_id: :attr:`~alphalab.backtesting.algorithmic.ExecutionPlan.plan_id`
            of the plan whose algorithms worked the run's orders in children
            (v4.1.1, ledger FUT-009), or ``None`` for a run that filled them
            whole. Rendered into the identity only when present.
        queue_model: The queue model that governed the run's resting limit
            orders, described (v4.1.1, ledger FUT-011), or ``None`` for a run
            that declared none. Rendered into the identity only when present:
            the run's configuration does not carry it, so without it two runs
            whose passive fills were decided differently would share one.
        instruments_digest: SHA-256 of the instrument registry the run held, as
            its snapshot writes it -- every record, its terms, controls,
            borrow, margin model and surfaces -- when the producer asked for it
            (phase 4), or ``None``. The run's record names the registry by type
            only (ADR-0023); rendered into the identity only when present.
        provenance_id: The :attr:`~alphalab.backtesting.provenance.RunProvenance.provenance_id`
            of the run's provenance (v4.3, ADR-0053), cited by an identity-version-2
            manifest made with it, or ``None``. Rendered into the identity only
            when present.
        identity_version: The identity contract the manifest was made under
            (ADR-0052 option C): ``1``, every manifest made before v4.3 and the
            default, or ``2``, which records the instrument registry a run held
            and cites its provenance when given. Rendered into the identity only
            when it is not ``1``, so every version-1 manifest keeps its id.
    """

    manifest_id: str
    kind: ResultKind
    result_id: str
    dataset_version: str
    dataset_content_hash: str
    configuration: str
    configuration_id: str
    seed: int | None
    seed_role: SeedRole
    engine: EngineIdentity
    fingerprint: StrategyFingerprint | None
    build: EngineBuild | None = None
    schedule_digest: str | None = None
    dataset_parts: tuple[tuple[str, str], ...] = ()
    execution_plan_id: str | None = None
    queue_model: str | None = None
    instruments_digest: str | None = None
    provenance_id: str | None = None
    identity_version: int = 1

    def __serializable__(self) -> dict[str, Any]:
        """Every field, less the two v4.3 added while they hold their defaults (ADR-0053).

        A version-1 manifest made by this build is then the value v4.2.1 made,
        stored as well as identified: an evidence store refuses a different value
        under an identity it already holds, so a manifest filed under 4.2.1 and
        filed again under 4.3 must serialize to the same bytes
        (``tests/regression/test_schema_upgrades_v4_2_1.py``). A field still at
        its default reads back as that default.
        """

        projected = {field.name: getattr(self, field.name) for field in fields(self)}
        if self.provenance_id is None:
            del projected["provenance_id"]
        if self.identity_version == 1:
            del projected["identity_version"]
        return projected

    @property
    def evidence_kind(self) -> str:
        """What kind of evidence this is, for an evidence store (ledger OFE-016)."""

        return "reproducibility_manifest"

    @property
    def evidence_identity(self) -> str:
        """What identifies it there: its ``manifest_id``."""

        return self.manifest_id

    @property
    def mode(self) -> ExecutionMode | None:
        """The environment a run was in, read from its configuration.

        ``None`` for a study, and for a run whose configuration does not name a
        mode this build knows -- which :func:`verify_manifest` would also
        refuse, because only an altered configuration can say that.
        """

        recorded = _recorded_run(self)
        if recorded is None:
            return None
        for mode in ExecutionMode:
            if str(mode) == recorded.get("mode"):
                return mode
        return None


def _recorded_run(manifest: ReproducibilityManifest) -> dict[str, Any] | None:
    """A run manifest's recorded configuration, parsed; ``None`` when unreadable."""

    if manifest.kind is not ResultKind.RUN:
        return None
    try:
        recorded = json.loads(manifest.configuration)
    except json.JSONDecodeError:
        return None
    return recorded if isinstance(recorded, dict) else None


def canonical_manifest_key(
    kind: ResultKind,
    result_id: str,
    dataset_version: str,
    dataset_content_hash: str,
    configuration_id: str,
    seed: int | None,
    seed_role: SeedRole,
    engine: EngineIdentity,
    fingerprint: str | None,
    build: EngineBuild | None = None,
    schedule_digest: str | None = None,
    dataset_parts: tuple[tuple[str, str], ...] = (),
    execution_plan_id: str | None = None,
    queue_model: str | None = None,
    instruments_digest: str | None = None,
    provenance_id: str | None = None,
    identity_version: int = 1,
) -> str:
    """Render the canonical key a manifest's identity is derived from.

    Public so the rendering can be pinned by a test and read by anyone auditing
    a manifest. The configuration enters through its digest; the fingerprint
    through its own derived identity, which already commits to the code,
    dependencies, parameters, research configuration and engine it names. The
    engine build's two lines are appended only when a build was recorded, and
    the schedule's line and a combined dataset's part lines only when there are
    any (v4.1.1).
    """

    lines = [
        REPRODUCIBILITY_MANIFEST_SCHEME,
        f"kind={kind.name}",
        f"result={result_id!r}",
        f"dataset={dataset_version!r}",
        f"content={dataset_content_hash!r}",
        f"configuration={configuration_id!r}",
        f"seed_role={seed_role.name}",
        f"seed={seed!r}",
        f"strategy={fingerprint!r}",
        f"engine.name={engine.name!r}",
        f"engine.version={engine.version!r}",
    ]
    if build is not None:
        lines.append(f"engine.source={build.source_digest!r}")
        lines.append(f"engine.tz_database={build.tz_database!r}")
    if schedule_digest is not None:
        lines.append(f"inputs.schedule={schedule_digest!r}")
    lines.extend(
        f"dataset.part.{index}={version!r},{content!r}"
        for index, (version, content) in enumerate(dataset_parts)
    )
    if execution_plan_id is not None:
        lines.append(f"inputs.execution_plan={execution_plan_id!r}")
    if queue_model is not None:
        lines.append(f"inputs.queue_model={queue_model!r}")
    if instruments_digest is not None:
        lines.append(f"inputs.instruments={instruments_digest!r}")
    if provenance_id is not None:
        lines.append(f"inputs.provenance={provenance_id!r}")
    if identity_version != 1:
        lines.append(f"identity.version={identity_version}")
    return "\n".join(lines)


def derive_manifest_id(
    kind: ResultKind,
    result_id: str,
    dataset_version: str,
    dataset_content_hash: str,
    configuration_id: str,
    seed: int | None,
    seed_role: SeedRole,
    engine: EngineIdentity,
    fingerprint: str | None,
    build: EngineBuild | None = None,
    schedule_digest: str | None = None,
    dataset_parts: tuple[tuple[str, str], ...] = (),
    execution_plan_id: str | None = None,
    queue_model: str | None = None,
    instruments_digest: str | None = None,
    provenance_id: str | None = None,
    identity_version: int = 1,
) -> str:
    """SHA-256 over :func:`canonical_manifest_key`. Derived, never minted."""

    return _sha256(
        canonical_manifest_key(
            kind,
            result_id,
            dataset_version,
            dataset_content_hash,
            configuration_id,
            seed,
            seed_role,
            engine,
            fingerprint,
            build,
            schedule_digest,
            dataset_parts,
            execution_plan_id,
            queue_model,
            instruments_digest,
            provenance_id,
            identity_version,
        )
    )


def _manifest(
    kind: ResultKind,
    result_id: str,
    dataset_version: str,
    dataset_content_hash: str,
    configuration: str,
    seed: int | None,
    seed_role: SeedRole,
    engine: EngineIdentity,
    fingerprint: StrategyFingerprint | None,
    build: EngineBuild | None,
    schedule_digest: str | None = None,
    dataset_parts: tuple[tuple[str, str], ...] = (),
    execution_plan_id: str | None = None,
    queue_model: str | None = None,
    instruments_digest: str | None = None,
    provenance_id: str | None = None,
    identity_version: int = 1,
) -> ReproducibilityManifest:
    configuration_id = _sha256(configuration)
    return ReproducibilityManifest(
        manifest_id=derive_manifest_id(
            kind,
            result_id,
            dataset_version,
            dataset_content_hash,
            configuration_id,
            seed,
            seed_role,
            engine,
            None if fingerprint is None else fingerprint.fingerprint,
            build,
            schedule_digest,
            dataset_parts,
            execution_plan_id,
            queue_model,
            instruments_digest,
            provenance_id,
            identity_version,
        ),
        kind=kind,
        result_id=result_id,
        dataset_version=dataset_version,
        dataset_content_hash=dataset_content_hash,
        configuration=configuration,
        configuration_id=configuration_id,
        seed=seed,
        seed_role=seed_role,
        engine=engine,
        fingerprint=fingerprint,
        build=build,
        schedule_digest=schedule_digest,
        dataset_parts=dataset_parts,
        execution_plan_id=execution_plan_id,
        queue_model=queue_model,
        instruments_digest=instruments_digest,
        provenance_id=provenance_id,
        identity_version=identity_version,
    )


def _combined_identity(parts: tuple[tuple[str, str], ...]) -> tuple[str, str]:
    """The version and content hash a combined dataset derives from its parts.

    The derivation :class:`~alphalab.api.CombinedProvenance` states, restated
    here because the lifecycle does not import the facade; a test holds the two
    equal.
    """

    versions = "\n".join(version for version, _ in parts)
    hashes = "\n".join(content for _, content in parts)
    return "combined-" + _sha256(versions), _sha256(hashes)


def _parts_of(provenance: DatasetProvenanceView) -> tuple[tuple[str, str], ...]:
    """A combined dataset's parts, read from its provenance; empty for one dataset."""

    parts = getattr(provenance, "parts", ())
    if not (
        isinstance(parts, tuple)
        and all(
            isinstance(part, tuple) and len(part) == 2 and all(isinstance(x, str) for x in part)
            for part in parts
        )
    ):
        raise LifecycleInputError(
            f"Dataset {provenance.dataset_version} states parts that are not "
            "(dataset_version, content_hash) pairs, so a manifest could not name them."
        )
    if parts and _combined_identity(parts) != (
        provenance.dataset_version,
        provenance.content_hash,
    ):
        raise LifecycleInputError(
            f"Dataset {provenance.dataset_version} states parts its version and content "
            "hash were not derived from. A manifest naming them would send a rerun to "
            "other datasets."
        )
    return parts


def _identifying(dataset: VersionedDataset) -> DatasetProvenanceView:
    """A dataset's provenance, refused when it records no bytes to reproduce from.

    A manifest identifies a dataset by the content hash of the source bytes its
    provenance records, and :func:`alphalab.api.ingest_rows` records the source
    a caller supplies, as given (ADR-0036). Since v3.10 a row-ingested dataset's
    *version* is derived from the rows themselves (ledger KD-004), so two row
    sets no longer share one -- but a source recorded with an empty payload
    still gives the manifest nothing to reproduce the rows from.
    """

    provenance = dataset.require_provenance()
    if provenance.source.byte_count == 0:
        raise LifecycleInputError(
            f"Dataset {provenance.dataset_version} records an empty source payload. Its "
            "version identifies the rows, but a manifest identifies a dataset by its "
            "source's bytes, and these record none to reproduce the rows from. Record the "
            "bytes the rows came from -- raw_source_from_bytes with the rows' own payload -- "
            "or ingest the file with ingest_csv, which records them itself."
        )
    return provenance


def _require_named_by_its_seed(result: BacktestResult, seed: int) -> None:
    """Refuse a run whose record holds an identifier a rerun from ``seed`` would not mint (V44-F50).

    Its position first, which says whether it ended on its seed's own stream; then
    every name it kept, against what that stream minted on the way there. A live
    run's reports are named by its venue, and are not its seed's to name.
    """

    pipeline = result.run.pipeline
    position = pipeline.id_position
    if position.seed != seed:
        minted = (
            "from uuid4, or from a source of the caller's own"
            if position.seed is None
            else f"from a stream seeded {position.seed}"
        )
        raise LifecycleInputError(
            f"The run declares seed {seed} and ended minting its identifiers {minted}, so no "
            "rerun from its seed reproduces its record. BacktestEngine.run opens the scope a "
            "run mints in; a run stepped by hand is initialized, advanced and finalized inside "
            "id_scope(config.seed), or RunEngine.resume(state)."
        )
    if position.branches:
        left = ", then ".join(f"{each.name!r} after {each.draws}" for each in position.branches)
        raise LifecycleInputError(
            f"The run was continued on a branch of its identifier stream ({left}), so its seed "
            "alone does not reproduce its record: a rerun mints from the seed's own stream."
        )
    named = [
        *(str(order.order_id.value) for order in pipeline.oms.orders.orders()),
        *(str(fill.fill_id) for fill in pipeline.fills),
        *(str(trade.trade_id) for trade in pipeline.trades),
        *(str(entry.transaction_id) for entry in pipeline.portfolio.ledger.transactions),
    ]
    if result.run.config.mode is not ExecutionMode.LIVE:
        named.extend(str(report.execution_id) for report in pipeline.execution.history)
    others = set(named)
    if len(others) != len(named):
        raise LifecycleInputError(
            f"{len(named) - len(others)} identifiers of the run name more than one fact: its "
            "steps were not all taken on one stream, and a rerun from its seed would mint each "
            "once. Continue a run with RunEngine.resume(state), not a scope opened again."
        )
    for name in minted_before(position):
        others.discard(name)
    if others:
        raise LifecycleInputError(
            f"{len(others)} of the run's {len(named)} orders, fills, trades, reports and "
            f"transactions are named by something other than its seed {seed} -- "
            f"{min(others)!r}, for one -- so no rerun from that seed reproduces its record. A run "
            "stepped by hand is initialized, advanced and finalized inside id_scope(config.seed)."
        )


def _require_verified(fingerprint: StrategyFingerprint) -> None:
    if not verify_fingerprint(fingerprint):
        raise LifecycleInputError(
            f"Fingerprint {fingerprint.fingerprint} does not match its own content; it was "
            "altered after it was derived, and a manifest resting on it would name a strategy "
            "that does not exist."
        )


def manifest_for_run(
    result: BacktestResult,
    dataset: VersionedDataset,
    fingerprint: StrategyFingerprint,
    engine: EngineIdentity,
    *,
    build: EngineBuild | None,
    schedule: RunSchedule | None = None,
    execution: ExecutionPlan | None = None,
    instruments: bool = False,
    provenance: RunProvenance | None = None,
    identity_version: int = 1,
) -> ReproducibilityManifest:
    """The manifest of a finished run, with every identity read from its owner.

    Args:
        result: The finished run. Its dataset, seed and configuration are read
            from its own record.
        dataset: The dataset it read, so the manifest can name the exact bytes.
            Checked, not trusted: its derived version must be the one the run
            recorded.
        fingerprint: The strategy that ran. Checked: it must verify, and its
            ``strategy_id`` must be one the run actually executed.
        engine: The engine that executed the run -- typically
            :func:`~alphalab.lifecycle.fingerprint.running_engine` in the
            process that ran it.
        build: Its source digest and time-zone database -- typically
            :func:`~alphalab.lifecycle.fingerprint.running_build` in the same
            process -- or ``None`` to record none, which is reported as a gap.
            Required, so that not recording one is a statement.
        schedule: The :class:`~alphalab.backtesting.schedule.RunSchedule` the
            run was given (v4.1.1, ledger FUT-005), or ``None``. Checked, not
            trusted: a run that delivered observations is held to a schedule
            holding them, its last delivery among them; recorded by its digest,
            which a rerun must be given back.
        execution: The :class:`~alphalab.backtesting.algorithmic.ExecutionPlan`
            whose algorithms worked the run's orders in children (v4.1.1, ledger
            FUT-009), or ``None``. Checked: given exactly when the run routed
            ``ALGORITHMIC``, and the plan of the book the result carries; recorded
            by its ``plan_id``.
        instruments: Whether to record the digest of the instrument registry
            the run held (phase 4) -- its records, controls, borrow, margin
            model and surfaces, as the registry snapshot writes them -- read off
            the run itself, never supplied. ``False`` by default, so a manifest
            asked for nothing new keeps its identity.
        provenance: The run's
            :class:`~alphalab.backtesting.provenance.RunProvenance` (v4.3,
            ADR-0053), or ``None``. Checked, not trusted: it must be of this
            run, bind the schedule named -- or none, where none is named -- and
            record the registry the run held. Under identity version 1 it is
            checked and not recorded, so the manifest's identity is the one it
            would have without it.
        identity_version: The identity contract (ADR-0052 option C): ``1``,
            the default, as every manifest before v4.3; or ``2``, which records
            the instrument registry the run held whatever ``instruments`` says,
            and cites ``provenance`` by its id when given.

    Raises:
        DataValidationError: If ``dataset`` carries no provenance.
        LifecycleInputError: If the dataset's provenance records an empty source
            payload -- its version then identifies no content -- or if the run
            names no dataset or a different one, is
            unseeded, holds an identifier its seed did not mint (v4.4), executed
            no strategy the fingerprint names, or the
            fingerprint does not verify; if ``schedule`` holds fewer
            observations than the run delivered, or not its last delivery; or
            if ``execution`` is given for a run that filled its orders whole, is
            missing for one that worked them in children, or is not the plan
            its book was produced under; if ``provenance`` is of another run,
            binds another schedule or registry, binds one where none is named
            or none where one is; or if ``identity_version`` is not one this
            build makes.
    """

    if identity_version not in MANIFEST_IDENTITY_VERSIONS:
        raise LifecycleInputError(
            f"A manifest is made under identity version 1 or 2, not {identity_version!r}."
        )
    digest = digest_run(result)
    source = _identifying(dataset)
    if digest.dataset_id is None:
        raise LifecycleInputError(
            "The run names no dataset, so a manifest could not say what it was measured on. "
            "A run driven through BacktestEngine.run carries its dataset's identity."
        )
    if source.dataset_version != digest.dataset_id:
        raise LifecycleInputError(
            f"The run read {digest.dataset_id!r} and the dataset supplied is "
            f"{source.dataset_version!r}. A manifest naming the second would send every "
            "rerun to data the result was never measured on."
        )
    if digest.seed is None:
        raise LifecycleInputError(
            "The run is unseeded, so its identifiers came from uuid4 and no rerun can "
            "reproduce its record, however deterministic its economics are. Seed the run "
            "(RunConfig.seed) to make its result reproducible; recording one as reproducible "
            "without a seed would be a claim it cannot keep."
        )
    _require_named_by_its_seed(result, digest.seed)
    _require_verified(fingerprint)
    _require_schedule_of(result, schedule)
    _require_plan_of(result, execution)
    if provenance is not None:
        _require_provenance_of(result, digest.result_id, provenance, schedule)
    if fingerprint.strategy_id not in digest.strategy_ids:
        raise LifecycleInputError(
            f"The fingerprint is of strategy {fingerprint.strategy_id!r} and the run "
            f"executed {list(digest.strategy_ids)}. A manifest joining them would say one "
            "strategy produced another's result."
        )
    return _manifest(
        kind=ResultKind.RUN,
        result_id=digest.result_id,
        dataset_version=source.dataset_version,
        dataset_content_hash=source.content_hash,
        configuration=digest.configuration,
        seed=digest.seed,
        seed_role=SeedRole.IDENTIFIER_STREAM,
        engine=engine,
        fingerprint=fingerprint,
        build=build,
        schedule_digest=None if schedule is None or not schedule else schedule.digest,
        dataset_parts=_parts_of(source),
        execution_plan_id=None if execution is None else execution.plan_id,
        # Read off the result, which names the model it ran under (FUT-011).
        queue_model=result.execution_assumptions.queue_model,
        instruments_digest=(
            _registry_digest(result) if instruments or identity_version >= 2 else None
        ),
        provenance_id=(
            provenance.provenance_id if provenance is not None and identity_version >= 2 else None
        ),
        identity_version=identity_version,
    )


@dataclass(frozen=True, slots=True)
class ManifestMigration:
    """One run's manifest under identity version 1, and the same run's under version 2 (v4.4).

    What a store keyed by manifest identity re-keys by, when it moves to version 2
    (ledger FUT-042): the entry filed under ``old_id`` is the run ``migrated`` names
    under ``new_id``.

    Attributes:
        old_id: The version-1 manifest's ``manifest_id``.
        new_id: The version-2 manifest's.
        migrated: The version-2 manifest, every field the version-1 one carried,
            and the registry the run held -- read off the run, never supplied --
            and its provenance when given.
    """

    old_id: str
    new_id: str
    migrated: ReproducibilityManifest


def migrate_manifest(
    manifest: ReproducibilityManifest,
    result: BacktestResult,
    *,
    schedule: RunSchedule | None = None,
    provenance: RunProvenance | None = None,
) -> ManifestMigration:
    """The version-2 manifest of the run a version-1 manifest names (v4.4, ledger FUT-042).

    ADR-0052 option C made identity version 2 a choice in v4.3, and it stays one:
    :func:`manifest_for_run` files a run under the ``manifest_id`` it always has
    (D-20). This is for a store keyed by manifest identity that takes version 2,
    as :func:`~alphalab.lifecycle.filing.manifest_with_provenance` does for a new
    run, for those it already holds. For each version-1 manifest, given the
    finished run (the result it names, as :func:`digest_run` identifies it) --
    and its schedule and provenance where the original named them -- it derives
    the version-2 manifest and the pair of identities to re-key by. Nothing is
    re-run: every field but the registry and the provenance is the original's,
    and those two are read off the run and checked as :func:`manifest_for_run`
    checks them.

    Raises:
        LifecycleInputError: If ``manifest`` does not verify, is not a run's,
            is already of identity version 2, or names another result than
            ``result``; if the run holds an identifier its seed did not mint, so
            that the manifest vouched for what no rerun gives (V44-F50); if
            ``schedule`` is not the one the manifest named; or if
            ``provenance`` is of another run or binds another schedule or
            registry.
    """

    if not verify_manifest(manifest):
        raise LifecycleInputError(
            f"Manifest {manifest.manifest_id} does not verify: an altered record is not "
            "migrated, it is refused."
        )
    if manifest.kind is not ResultKind.RUN:
        raise LifecycleInputError(
            f"Manifest {manifest.manifest_id} is a {manifest.kind.name.lower()}'s: identity "
            "version 2 records a run's registry and provenance, which a study has neither of."
        )
    if manifest.identity_version != 1:
        raise LifecycleInputError(
            f"Manifest {manifest.manifest_id} is already of identity version "
            f"{manifest.identity_version}."
        )
    result_id = digest_run(result).result_id
    if result_id != manifest.result_id:
        raise LifecycleInputError(
            f"Manifest {manifest.manifest_id} names result {manifest.result_id} and the run "
            f"supplied is {result_id}: the migration reads the registry off the run it names."
        )
    if manifest.seed is not None:
        _require_named_by_its_seed(result, manifest.seed)
    named = None if schedule is None or not schedule else schedule.digest
    if named != manifest.schedule_digest:
        raise LifecycleInputError(
            f"Manifest {manifest.manifest_id} names schedule {manifest.schedule_digest} and the "
            f"schedule supplied is {named}."
        )
    if provenance is not None:
        _require_provenance_of(result, result_id, provenance, schedule)
    migrated = _manifest(
        kind=manifest.kind,
        result_id=manifest.result_id,
        dataset_version=manifest.dataset_version,
        dataset_content_hash=manifest.dataset_content_hash,
        configuration=manifest.configuration,
        seed=manifest.seed,
        seed_role=manifest.seed_role,
        engine=manifest.engine,
        fingerprint=manifest.fingerprint,
        build=manifest.build,
        schedule_digest=manifest.schedule_digest,
        dataset_parts=manifest.dataset_parts,
        execution_plan_id=manifest.execution_plan_id,
        queue_model=manifest.queue_model,
        instruments_digest=_registry_digest(result),
        provenance_id=None if provenance is None else provenance.provenance_id,
        identity_version=2,
    )
    return ManifestMigration(manifest.manifest_id, migrated.manifest_id, migrated)


def _require_provenance_of(
    result: BacktestResult,
    result_id: str,
    provenance: RunProvenance,
    schedule: RunSchedule | None,
) -> None:
    """The run's provenance must be of this run, and agree with what the manifest names.

    Each refusal is a manifest the caller's own evidence contradicts (ADR-0053
    D-53-3): provenance of another run, another schedule, none named where the
    run was given one, one named where it was given none, or another registry.
    """

    if provenance.subject_kind != SubjectKind.RESULT or provenance.subject_digest != result_id:
        raise LifecycleInputError(
            f"The provenance is of {provenance.subject_kind} {provenance.subject_digest}, and "
            f"the run is {result_id}: provenance of another run says nothing about this one."
        )
    named = (schedule if schedule is not None else RunSchedule()).binding
    bound = provenance.schedule
    if named != bound:
        if named.digest is None:
            reason = (
                f"no schedule is named, and the run's provenance binds schedule {bound.digest}: "
                "a manifest naming none would leave out inputs the run was given."
            )
        elif bound.digest is None:
            reason = (
                f"schedule {named.digest} is named, and the run's provenance says it was given "
                "none."
            )
        else:
            reason = (
                f"schedule {named.digest} is named, and the run's provenance binds "
                f"{bound.digest} under {bound.scheme!r}: it is not the schedule this run was "
                "given."
            )
        raise LifecycleInputError(f"The manifest cannot be made: {reason}")
    held = _registry_digest(result)
    if provenance.instruments_digest != held:
        raise LifecycleInputError(
            f"The run's provenance records registry {provenance.instruments_digest}, and the run "
            f"held {held}: it describes a run under other terms."
        )


def _registry_digest(result: BacktestResult) -> str | None:
    """SHA-256 of the instrument registry ``result``'s run held, as its snapshot writes it."""

    from alphalab.instrument.snapshot import registry_digest

    registry = result.run.config.pipeline.instruments
    return None if registry is None else registry_digest(registry)


def _require_plan_of(result: BacktestResult, execution: ExecutionPlan | None) -> None:
    """The plan a manifest names must be the one the run's orders were worked by."""

    planned = (ExecutionRouting.ALGORITHMIC, ExecutionRouting.NAMED)
    algorithmic = result.config.pipeline.routing in planned
    if execution is None:
        if algorithmic:
            raise LifecycleInputError(
                "The run worked its orders in children and no execution plan was given, so a "
                "rerun could not be told which algorithms to work them by."
            )
        return
    if not algorithmic:
        raise LifecycleInputError(
            "An execution plan was given for a run that filled its orders whole; a manifest "
            "naming it would describe a run that did not happen."
        )
    book = result.algorithms if isinstance(result, AlgorithmicResult) else None
    if book is None or book.plan.plan_id != execution.plan_id:
        raise LifecycleInputError(
            f"The run's orders were worked by plan "
            f"{'(none recorded)' if book is None else book.plan.plan_id}, not "
            f"{execution.plan_id}."
        )


def _require_schedule_of(result: BacktestResult, schedule: RunSchedule | None) -> None:
    """The schedule a manifest names must be one the run can have been given.

    A run records how many observations it delivered and the last one's
    delivery id; a schedule claimed for it must hold that delivery, and hold
    observations at all if any were delivered. It also keeps every volatility
    surface (FUT-039) and auction publication (FUT-043) it was delivered, each
    by source and version: a manifest of such a run must name a schedule, and
    that schedule must hold each one (phase 6, REP-009). Nothing about a run
    says whether it was given rates or settlements, so those are taken as given.
    The rule is :func:`~alphalab.backtesting.provenance.delivery_disagreement`,
    which run provenance applies too (v4.3).
    """

    disagreement = delivery_disagreement(result.run, schedule)
    if disagreement is not None:
        raise LifecycleInputError(disagreement)


def manifest_for_study(
    result: StudyResult,
    dataset: VersionedDataset,
    engine: EngineIdentity,
    fingerprint: StrategyFingerprint | None = None,
    *,
    build: EngineBuild | None,
) -> ReproducibilityManifest:
    """The manifest of a v3.2 research study's result.

    The configuration is the study's canonical key, so the manifest's
    configuration digest is exactly the digest half of ``study_id`` -- the
    study's own identity, not a second rendering of it. A study with no seed is
    recorded as :attr:`SeedRole.ABSENT`, never given one.

    Args:
        result: The study's result. It must still match its own metrics.
        dataset: The dataset it ran on, checked against the study's version.
        engine: The engine that ran the study.
        fingerprint: The strategy the study was of, if it was of one. When its
            research configuration names a study, it must be this one.
        build: As :func:`manifest_for_run`'s.

    Raises:
        DataValidationError: If ``dataset`` carries no provenance.
        LifecycleInputError: If the dataset's provenance records an empty source
            payload, or if the result was altered, names no dataset or a
            different one, or the fingerprint does not verify or names a
            different study.
    """

    if not result.verify():
        raise LifecycleInputError(
            f"Study result {result.result_id} does not match its own metrics; it was altered "
            "after it was recorded, and a manifest for it would identify numbers nobody "
            "produced."
        )
    if result.dataset_version is None:
        raise LifecycleInputError(
            f"Study {result.study.study_name!r} names no dataset version, so a manifest could "
            "not say what it was measured on."
        )
    provenance = _identifying(dataset)
    if provenance.dataset_version != result.dataset_version:
        raise LifecycleInputError(
            f"The study ran on {result.dataset_version!r} and the dataset supplied is "
            f"{provenance.dataset_version!r}."
        )
    if fingerprint is not None:
        _require_verified(fingerprint)
        claimed = fingerprint.research.study_id
        if claimed is not None and claimed != result.study_id:
            raise LifecycleInputError(
                f"The fingerprint was researched under study {claimed!r} and this result is "
                f"from {result.study_id!r}."
            )
    seed = result.study.seed
    return _manifest(
        kind=ResultKind.STUDY,
        result_id=result.result_id,
        dataset_version=provenance.dataset_version,
        dataset_content_hash=provenance.content_hash,
        configuration=canonical_study_key(result.study),
        seed=seed,
        seed_role=SeedRole.ABSENT if seed is None else SeedRole.STOCHASTIC_STEPS,
        engine=engine,
        fingerprint=fingerprint,
        build=build,
    )


def verify_manifest(manifest: ReproducibilityManifest) -> bool:
    """Whether the manifest's identity recomputes from its own declared content.

    Checks the manifest digest, the configuration digest, the embedded
    fingerprint, and that the seed and its role agree with each other and with
    the kind of result.
    """

    if manifest.configuration_id != _sha256(manifest.configuration):
        return False
    if manifest.fingerprint is not None and not verify_fingerprint(manifest.fingerprint):
        return False
    if (manifest.seed is None) != (manifest.seed_role is SeedRole.ABSENT):
        return False
    expected_role = (
        SeedRole.IDENTIFIER_STREAM
        if manifest.kind is ResultKind.RUN
        else (SeedRole.ABSENT if manifest.seed is None else SeedRole.STOCHASTIC_STEPS)
    )
    if manifest.seed_role is not expected_role:
        return False
    if manifest.dataset_parts and _combined_identity(manifest.dataset_parts) != (
        manifest.dataset_version,
        manifest.dataset_content_hash,
    ):
        return False
    if manifest.identity_version not in MANIFEST_IDENTITY_VERSIONS:
        return False
    return manifest.manifest_id == derive_manifest_id(
        manifest.kind,
        manifest.result_id,
        manifest.dataset_version,
        manifest.dataset_content_hash,
        manifest.configuration_id,
        manifest.seed,
        manifest.seed_role,
        manifest.engine,
        None if manifest.fingerprint is None else manifest.fingerprint.fingerprint,
        manifest.build,
        manifest.schedule_digest,
        manifest.dataset_parts,
        manifest.execution_plan_id,
        manifest.queue_model,
        manifest.instruments_digest,
        manifest.provenance_id,
        manifest.identity_version,
    )


def manifest_gaps(manifest: ReproducibilityManifest) -> tuple[str, ...]:
    """What the manifest rests on that is approximate or missing.

    Empty means complete *for what a manifest can record*. Each entry is a
    reason a rerun elsewhere could come out differently even though every
    recorded identity matched.
    """

    gaps: list[str] = []
    if (
        manifest.identity_version >= 2
        and manifest.instruments_digest is None
        and _held_a_registry(manifest)
    ):
        gaps.append(
            "identity version 2 records the instrument registry a run held, and this manifest "
            "of a run that held one does not: its terms, controls, borrow, margin model and "
            "surfaces are not identified."
        )
    if manifest.build is None:
        gaps.append(
            "no engine build recorded: the engine is identified by its version alone, so "
            "two builds of that version -- and two time-zone databases -- would not be told "
            "apart."
        )
    elif manifest.build.tz_database is None:
        gaps.append(
            "the time-zone database version was not discoverable, so a rerun on a host with "
            "another database could compute different local-time session bounds unseen."
        )
    fingerprint = manifest.fingerprint
    if fingerprint is None:
        if manifest.kind is ResultKind.RUN:
            gaps.append("no strategy fingerprint: the code that ran is not identified.")
        return tuple(gaps)
    code = fingerprint.code
    if not code.content_addressed:
        what = "package and version" if code.version is not None else "package name alone"
        gaps.append(
            f"the strategy code is identified by its {what}; its source was not hashed, so "
            "different code under the same declaration would not be told apart."
        )
    if not fingerprint.dependencies.exact:
        gaps.append(
            f"dependencies are {fingerprint.dependencies.completeness.name}: the exact "
            "dependency closure is not recorded, so a rerun can resolve different versions."
        )
    return tuple(gaps)


def _held_a_registry(manifest: ReproducibilityManifest) -> bool:
    """Whether a run manifest's recorded configuration names an instrument registry."""

    recorded = _recorded_run(manifest)
    try:
        return recorded is not None and recorded["pipeline"]["instruments_type"] is not None
    except (KeyError, TypeError):
        return False


def _live_objects(manifest: ReproducibilityManifest) -> list[str]:
    """``role=Type`` for every object the recorded configuration names by type."""

    unreadable = ["(the recorded configuration is unreadable)"]
    recorded = _recorded_run(manifest)
    if recorded is None:
        return unreadable
    try:
        pipeline = recorded["pipeline"]
        objects = [
            f"sizing_model={pipeline['sizing_model_type']}",
            f"simulator={pipeline['simulator_type']}",
            f"fill_policy={recorded['fill_policy_type']}",
        ]
        if pipeline["instruments_type"] is not None:
            objects.append(f"instruments={pipeline['instruments_type']}")
        objects.extend(
            f"strategy:{entry['strategy_id']}={entry['instance_type']}"
            for entry in recorded["strategies"]
        )
    except (KeyError, TypeError):
        return unreadable
    return sorted(objects)


def external_requirements(manifest: ReproducibilityManifest) -> tuple[ExternalRequirement, ...]:
    """Every input a rerun needs that AlphaLab does not hold, in a fixed order.

    Never empty: AlphaLab holds neither dataset bytes nor strategy code, so no
    manifest describes a self-contained reproduction.
    """

    requirements = [
        ExternalRequirement(
            ExternalInput.DATASET_BYTES,
            f"the bytes of {manifest.dataset_version} (content digest "
            f"{manifest.dataset_content_hash}), ingested under the same schema, zone, "
            "calendar, cleaning policy and transformations, so that the derived version is "
            "the same",
            recreatable=True,
        )
    ]
    requirements.extend(
        ExternalRequirement(
            ExternalInput.DATASET_BYTES,
            f"part {index + 1} of {len(manifest.dataset_parts)} of {manifest.dataset_version}: "
            f"the bytes of {version} (content digest {content}), with the normalization "
            "policy it was read under, given back in this order",
            recreatable=True,
        )
        for index, (version, content) in enumerate(manifest.dataset_parts)
    )
    fingerprint = manifest.fingerprint
    if fingerprint is not None:
        code = fingerprint.code
        requirements.append(
            ExternalRequirement(
                ExternalInput.STRATEGY_CODE,
                f"{code.package} {code.version or '(unversioned)'} at {code.entry_point}, "
                + (
                    f"source digest {code.source_digest}"
                    if code.source_digest is not None
                    else "source not hashed"
                ),
                recreatable=True,
            )
        )
        requirements.append(
            ExternalRequirement(
                ExternalInput.DEPENDENCIES,
                f"{fingerprint.dependencies.completeness.name} with "
                f"{len(fingerprint.dependencies.pins)} pinned distribution(s)",
                recreatable=True,
            )
        )
    requirements.append(
        ExternalRequirement(ExternalInput.ENGINE, str(manifest.engine), recreatable=True)
    )
    if manifest.kind is ResultKind.STUDY:
        requirements.extend(
            ExternalRequirement(
                ExternalInput.AUXILIARY_DATA,
                f"{role}: {identity}, supplied exactly as the study named it",
                recreatable=True,
            )
            for role, identity in _study_inputs(manifest.configuration)
        )
    if manifest.kind is ResultKind.RUN:
        requirements.extend(
            (
                ExternalRequirement(
                    ExternalInput.LIVE_OBJECTS,
                    "supplied back by type -- "
                    + ", ".join(_live_objects(manifest))
                    + " -- with the parameters they ran with, which a run records only by type",
                    recreatable=True,
                ),
                ExternalRequirement(
                    ExternalInput.NORMALIZATION_POLICY,
                    "the normalization policy that turned the dataset into market records",
                    recreatable=True,
                ),
                ExternalRequirement(
                    ExternalInput.CONTEXT_FACTORY,
                    "the strategy context factory the run was driven with",
                    recreatable=True,
                ),
            )
        )
        if manifest.schedule_digest is not None:
            requirements.append(
                ExternalRequirement(
                    ExternalInput.AUXILIARY_DATA,
                    f"the run's schedule with digest {manifest.schedule_digest} -- every "
                    "observation set, rate, funding, cash flow, split, timer and settlement "
                    "it was given -- supplied exactly as it was",
                    recreatable=True,
                )
            )
        if manifest.execution_plan_id is not None:
            requirements.append(
                ExternalRequirement(
                    ExternalInput.AUXILIARY_DATA,
                    f"the execution plan {manifest.execution_plan_id} whose algorithms worked "
                    "the run's orders in children -- each algorithm, window, increment and "
                    "capability check -- supplied exactly as it was",
                    recreatable=True,
                )
            )
        if manifest.queue_model is not None:
            requirements.append(
                ExternalRequirement(
                    ExternalInput.AUXILIARY_DATA,
                    f"the queue model {manifest.queue_model} that decided which resting "
                    "limit orders reached the front of their price level, supplied exactly "
                    "as it was",
                    recreatable=True,
                )
            )
        if manifest.mode is ExecutionMode.LIVE:
            requirements.append(
                ExternalRequirement(
                    ExternalInput.VENUE_EXECUTIONS,
                    "the fills a venue reported; a venue's decisions are not in the run's "
                    "record and no rerun can make them again",
                    recreatable=False,
                )
            )
    return tuple(requirements)


def _study_inputs(configuration: str) -> tuple[tuple[str, str], ...]:
    """The ``inputs`` section of a study's canonical key, as ``(role, identity)``.

    The section is appended last, after ``parameters``, and only when present
    (:func:`~alphalab.research.study.canonical_study_key`), so it is read
    backwards from the end: every line after the last section header, if that
    header is ``inputs``. Neither header can be a parameter or input line, both
    of which contain ``=``.
    """

    collected: list[str] = []
    lines = configuration.split("\n")
    if lines and lines[-1].startswith("implementation_lag:"):
        # v3.11 appends the declared lag after every section; it holds no ``=``.
        lines = lines[:-1]
    for line in reversed(lines):
        if line == "inputs":
            return tuple(
                (role, identity)
                for role, _, identity in (entry.partition("=") for entry in reversed(collected))
            )
        if line == "parameters":
            return ()
        collected.append(line)
    return ()


# --------------------------------------------------------------------------- #
# Assessment
# --------------------------------------------------------------------------- #


class RerunOutcome(Enum):
    """What a rerun established. Four values, because "not the same" is two things."""

    #: No rerun was supplied. Nothing is established about reproduction.
    NOT_ATTEMPTED = auto()

    #: The same declared inputs produced the same result: identical manifests.
    REPRODUCED = auto()

    #: The same declared inputs produced a different result. Reproduction failed.
    DIVERGED = auto()

    #: The rerun was not of the same declared inputs -- another engine, another
    #: seed, another configuration -- so it establishes nothing either way.
    INPUTS_DIFFER = auto()


@dataclass(frozen=True, slots=True)
class ReproducibilityAssessment:
    """Four separate answers about one manifest.

    Attributes:
        manifest_id: The manifest assessed.
        identity_verified: Whether the manifest recomputes from its content.
        gaps: What it rests on that is approximate; see :func:`manifest_gaps`.
        rerun: What a rerun established.
        rerun_detail: Why, in sentences: the differing inputs, or the two
            result identities.
        external_requirements: What a rerun needs from outside AlphaLab.
        findings: Facts worth a reader's attention that change none of the
            above -- an engine that differs from the one the strategy was
            fingerprinted under, a study that records no seed, a live run.
    """

    manifest_id: str
    identity_verified: bool
    gaps: tuple[str, ...]
    rerun: RerunOutcome
    rerun_detail: tuple[str, ...]
    external_requirements: tuple[ExternalRequirement, ...]
    findings: tuple[str, ...]

    @property
    def metadata_complete(self) -> bool:
        """Whether nothing the manifest rests on is approximate."""

        return not self.gaps

    @property
    def recreatable(self) -> bool:
        """Whether every external input could, in principle, be supplied again."""

        return all(requirement.recreatable for requirement in self.external_requirements)


def _input_differences(
    original: ReproducibilityManifest, rerun: ReproducibilityManifest
) -> list[str]:
    differences: list[str] = []
    for label, before, after in (
        ("kind", original.kind.name, rerun.kind.name),
        ("dataset", original.dataset_version, rerun.dataset_version),
        ("dataset content", original.dataset_content_hash, rerun.dataset_content_hash),
        ("configuration", original.configuration_id, rerun.configuration_id),
        ("seed", repr(original.seed), repr(rerun.seed)),
        ("seed role", original.seed_role.name, rerun.seed_role.name),
        ("engine", str(original.engine), str(rerun.engine)),
        (
            "engine source",
            repr(None if original.build is None else original.build.source_digest),
            repr(None if rerun.build is None else rerun.build.source_digest),
        ),
        (
            "time-zone database",
            repr(None if original.build is None else original.build.tz_database),
            repr(None if rerun.build is None else rerun.build.tz_database),
        ),
        (
            "strategy",
            repr(None if original.fingerprint is None else original.fingerprint.fingerprint),
            repr(None if rerun.fingerprint is None else rerun.fingerprint.fingerprint),
        ),
        ("schedule", repr(original.schedule_digest), repr(rerun.schedule_digest)),
        ("dataset parts", repr(original.dataset_parts), repr(rerun.dataset_parts)),
        ("execution plan", repr(original.execution_plan_id), repr(rerun.execution_plan_id)),
        ("queue model", repr(original.queue_model), repr(rerun.queue_model)),
        ("instruments", repr(original.instruments_digest), repr(rerun.instruments_digest)),
    ):
        # A version-1 original recorded no registry; a version-2 rerun's is not a
        # difference of inputs but of what was recorded (ADR-0052 option C).
        if label == "instruments" and _by_version_1(original, rerun):
            continue
        if before != after:
            differences.append(f"{label}: {before} -> {after}")
    return differences


def _by_version_1(original: ReproducibilityManifest, rerun: ReproducibilityManifest) -> bool:
    """Whether a version-2 rerun of a version-1 original is compared by version 1's rules."""

    return (
        original.identity_version == 1
        and rerun.identity_version >= 2
        and original.instruments_digest is None
    )


def assess_reproducibility(
    manifest: ReproducibilityManifest,
    rerun: ReproducibilityManifest | None = None,
) -> ReproducibilityAssessment:
    """Assess one manifest, and a rerun of it if one was produced.

    A rerun is supplied as *its own* manifest: the caller produces the result
    again from the declared inputs and builds a manifest for the new result
    with :func:`manifest_for_run` or :func:`manifest_for_study`. The two are
    compared input by input before their results are, so a rerun of different
    inputs is reported as :attr:`RerunOutcome.INPUTS_DIFFER` rather than as a
    failure -- or a success -- of reproduction.

    Pure and deterministic; nothing is executed here.

    Raises:
        LifecycleInputError: If a rerun is supplied and either manifest does
            not verify. A record that was altered after it was derived is not
            evidence of reproduction, whichever side of the comparison it is
            on. Without a rerun, an unverifiable manifest is assessed and
            reported as :attr:`ReproducibilityAssessment.identity_verified`
            ``False``.
    """

    findings: list[str] = []
    fingerprint = manifest.fingerprint
    if fingerprint is not None and fingerprint.engine != manifest.engine:
        findings.append(
            f"the result was produced by {manifest.engine} and the strategy was fingerprinted "
            f"under {fingerprint.engine}."
        )
    if manifest.seed_role is SeedRole.ABSENT:
        findings.append(
            "the study records no seed; its result reproduces only if it ran no stochastic "
            "step, which is the study's declaration rather than something AlphaLab observed."
        )
    if manifest.kind is ResultKind.RUN and manifest.mode is ExecutionMode.LIVE:
        findings.append(
            "a live run: its fills came from a venue, so the manifest identifies the result "
            "and cannot reproduce it."
        )
    if (
        manifest.identity_version == 1
        and manifest.instruments_digest is None
        and _held_a_registry(manifest)
    ):
        # A finding, not a gap (phase 5): a gap would turn every manifest asked
        # for nothing new incomplete; whether to is the maintainer's decision.
        findings.append(
            "the run held an instrument registry the manifest names by type alone: its terms, "
            "controls, borrow, margin model and surfaces are not identified, so a rerun given "
            "different terms whose record agreed would reproduce it. "
            "manifest_for_run(instruments=True) records them."
        )

    if (
        manifest.identity_version >= 2
        and manifest.kind is ResultKind.RUN
        and manifest.provenance_id is None
    ):
        findings.append(
            "an identity-version-2 manifest made without the run's provenance: the schedule "
            "it names is its producer's statement, held only to what the run's record kept "
            "(ADR-0053)."
        )

    identity_verified = verify_manifest(manifest)
    outcome = RerunOutcome.NOT_ATTEMPTED
    detail: list[str] = []
    if rerun is not None:
        if not identity_verified:
            raise LifecycleInputError(
                f"Manifest {manifest.manifest_id} does not verify, so there is no record to "
                "compare a rerun against; a rerun matching an altered record is not evidence "
                "of reproduction."
            )
        if not verify_manifest(rerun):
            raise LifecycleInputError(
                f"The rerun's manifest {rerun.manifest_id} does not verify; a rerun whose "
                "record was altered is not evidence of reproduction."
            )
        differences = _input_differences(manifest, rerun)
        if _by_version_1(manifest, rerun):
            detail.append(
                "the rerun's manifest is identity version 2 and the original's version 1: "
                "compared by version 1's rules, under which no registry was recorded."
            )
        if differences:
            outcome = RerunOutcome.INPUTS_DIFFER
            detail.extend(differences)
            detail.append(
                "the result "
                + ("nevertheless matched" if rerun.result_id == manifest.result_id else "differed")
                + ", which establishes nothing about reproduction from the declared inputs."
            )
        elif rerun.result_id == manifest.result_id:
            outcome = RerunOutcome.REPRODUCED
            detail.append(f"the rerun produced result {rerun.result_id} again.")
        else:
            outcome = RerunOutcome.DIVERGED
            detail.append(
                f"the same declared inputs produced {rerun.result_id} where the manifest "
                f"records {manifest.result_id}."
            )

    return ReproducibilityAssessment(
        manifest_id=manifest.manifest_id,
        identity_verified=identity_verified,
        gaps=manifest_gaps(manifest),
        rerun=outcome,
        rerun_detail=tuple(detail),
        external_requirements=external_requirements(manifest),
        findings=tuple(findings),
    )


# --------------------------------------------------------------------------- #
# Adaptive replays (v3.7)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class AdaptiveReplayAssessment:
    """What a rerun of an adaptive replay established.

    Attributes:
        replay_id: The replay assessed.
        record_verified: Whether its record holds together -- transitions that
            chain, decisions that belong to them, a stream identity that
            recomputes.
        rerun: What the rerun established; :class:`RerunOutcome`, the same four
            answers a run or a study gets.
        detail: Why, in sentences.
        first_divergence: For ``DIVERGED``, the position of the first
            observation whose resulting state or decision differs; otherwise
            ``None``.
    """

    replay_id: str
    record_verified: bool
    rerun: RerunOutcome
    detail: tuple[str, ...]
    first_divergence: int | None


def assess_adaptive_replay(
    original: AdaptiveReplay, rerun: AdaptiveReplay | None = None
) -> AdaptiveReplayAssessment:
    """Assess an adaptive replay, and a rerun of it if one was produced.

    The adaptive counterpart of :func:`assess_reproducibility`: a rerun of the
    same configuration, mode, starting state and observation stream either
    produced the same decisions and the same final state (``REPRODUCED``) or did
    not (``DIVERGED``, with the first observation at which it did not); a rerun
    of different inputs establishes nothing (``INPUTS_DIFFER``). A divergence
    with identical inputs is how a rule that read a clock, drew a random number
    or kept state of its own shows itself.

    Pure; nothing is re-run here.

    Raises:
        LifecycleInputError: If a rerun is supplied and either record does not
            hold together. An altered record is not evidence of reproduction.
    """

    verified = original.verify()
    if rerun is None:
        return AdaptiveReplayAssessment(
            original.replay_id, verified, RerunOutcome.NOT_ATTEMPTED, (), None
        )
    if not verified or not rerun.verify():
        which = "original" if not verified else "rerun"
        raise LifecycleInputError(
            f"The {which} adaptive replay's record does not hold together, so it is not "
            "evidence of reproduction either way."
        )
    differences = [
        f"{label}: {before} -> {after}"
        for label, before, after in (
            (
                "configuration",
                original.configuration.configuration_id,
                rerun.configuration.configuration_id,
            ),
            ("mode", original.mode.name, rerun.mode.name),
            ("initial state", original.initial.state_id, rerun.initial.state_id),
            ("stream", original.stream_id, rerun.stream_id),
        )
        if before != after
    ]
    if differences:
        return AdaptiveReplayAssessment(
            original.replay_id,
            verified,
            RerunOutcome.INPUTS_DIFFER,
            (*differences, "a rerun of other inputs establishes nothing about reproduction."),
            None,
        )
    if rerun.replay_id == original.replay_id:
        return AdaptiveReplayAssessment(
            original.replay_id,
            verified,
            RerunOutcome.REPRODUCED,
            (f"the rerun reached state {rerun.final.state_id} again.",),
            None,
        )
    position = next(
        index
        for index, (left, right) in enumerate(
            zip(
                zip(original.transitions, original.decisions, strict=True),
                zip(rerun.transitions, rerun.decisions, strict=True),
                strict=True,
            )
        )
        if left != right
    )
    return AdaptiveReplayAssessment(
        original.replay_id,
        verified,
        RerunOutcome.DIVERGED,
        (
            f"the same inputs diverged at observation {position}: the rule is not "
            "deterministic in something it read.",
        ),
        position,
    )
