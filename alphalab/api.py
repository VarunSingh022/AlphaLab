"""The application-facing data and research API.

This is the module an application imports. It exists so that an external
platform can go from a file on disk to a backtest result with recorded lineage
without importing anything from deep inside AlphaLab. Every function here is
typed, explicit and stateless.

It is a **Python** API. There is no server, no CLI and no daemon here; AlphaLab
remains a library with no composition root, and a test asserts it.

Why it lives here and not in ``alphalab.data``
-----------------------------------------------

This module joins the data layer to the execution path, so it depends on both.
Putting it inside ``alphalab.data`` would give that package an edge to
``alphalab.market`` -- which already imports ``alphalab.data.feed`` for the wire
records -- and close a **package-level import cycle**. Zero package-level cycles
is a frozen invariant (``nowandfuture.md`` section 14, item 10), and a joining
layer belongs *above* the things it joins rather than inside one of them.

So ``alphalab.data`` keeps exactly two outward edges, to ``alphalab.common`` and
``alphalab.options`` (one leaf enum), and nothing in the package imports this
module. ``import alphalab.data`` therefore pulls in no part of the execution
path. Import this by name::

    from alphalab.api import ingest_csv, to_market_dataset

The join that makes lineage exact
----------------------------------

:func:`to_market_dataset` hands a dataset's derived version to
:meth:`~alphalab.backtesting.dataset.MarketDataset.of` as its ``dataset_id``.
That identifier is carried by the run as ``RunState.source_id``, read back as
``BacktestResult.dataset_id``, and hashed into ``ValidationEvidence`` by
``evidence_from_backtest``. So a promotion's evidence names the exact bytes,
schema, policy and transformations the measurement was taken on -- and none of
that required a change to the evidence digest, which stays frozen.

What is *not* wrapped, and why
-------------------------------

``research()`` and ``analyze()`` are re-exported rather than wrapped.
:class:`~alphalab.research.engine.ResearchEngine` and
:class:`~alphalab.analytics.engine.AnalyticsEngine` consume a *run's output* --
trades, returns, portfolio snapshots -- not market data. A ``research(dataset)``
wrapper would have to fabricate a payload from a dataset it cannot produce one
from, which would be a plausible-looking function that does not mean anything.
They are named here so an application imports one module; they are not
re-implemented here, so there is exactly one research engine.

The v3.2 study path
-------------------

:func:`run_study` *is* the ``research(dataset)`` that could not be written
before, because v3.2 supplies the missing pieces: a dataset produces an
:class:`~alphalab.factor_library.observations.ObservationFrame`, a
:class:`~alphalab.factor_library.definition.FeatureDefinition` produces a
panel, and a panel measured against forward returns produces diagnostics with
their sample sizes attached. It joins ``alphalab.data``,
``alphalab.factor_library`` and ``alphalab.research``, which is exactly the
kind of join that belongs here and nowhere lower -- the v3.1 lesson that put
this module at the top of the graph rather than inside ``alphalab.data``.

It takes the dataset as an argument and **checks** it against the study's
recorded ``dataset_version`` rather than trusting either. A study that could
fetch its own data could fetch different data than the study beside it; one
that accepted any dataset handed to it would let a result name bytes it was
never measured on.

Point-in-time external information (v3.7)
-----------------------------------------

:func:`ingest_observations`, :func:`ingest_events` and
:func:`ingest_fundamentals` read rows of alternative data, information events
and statement figures into versioned :mod:`alphalab.alt_data` sets, with the
bytes they came from named through :func:`observation_source`. Each takes an
explicit :data:`AvailabilityRule` -- a declared column, a declared lag, the next
session open after a stated publication, or nothing declared -- because when a
row became knowable is the one fact a point-in-time study cannot recover later.
A row whose availability the source does not state is ingested as ``UNKNOWN``
and never read by research; a row that cannot be read is returned with its
reason, as a price row is. :func:`lift_wire_records` lifts the single-timestamp
wire records ``alphalab.data.feed`` defines, with the caller declaring what
that timestamp meant. These live here for the reason the rest of this module
does: they join :mod:`alphalab.data`, whose outward edges are pinned, to a
package that may not import it.

Classifications from the instrument registry (v3.8)
----------------------------------------------------

:func:`sector_classification` and :func:`currency_classification` read the
canonical :class:`~alphalab.instrument.registry.InstrumentRegistry` into the
:class:`~alphalab.analytics.risk_model.Classification` that construction's group
constraints, risk budgets and cross-strategy breakdowns take. They live here
because ``alphalab.analytics`` does not import ``alphalab.instrument``: the
analytics layer is handed a classification, the rule
:mod:`alphalab.factor_library.exposure` states for the same reason. An
instrument with no sector is refused, never bucketed.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from pathlib import Path
from typing import Any, overload

from alphalab.alt_data.exceptions import AltDataInputError
from alphalab.alt_data.fundamentals import FiscalPeriod, FundamentalObservation, StatementType
from alphalab.alt_data.information import InformationEvent
from alphalab.alt_data.observation import ExternalObservation, ReferencePeriod
from alphalab.alt_data.observation_set import ObservationSet, SetRecord, build_observation_set
from alphalab.alt_data.provenance import DataProvenance
from alphalab.alt_data.sessions import SessionCalendar, place_in_session
from alphalab.alt_data.source import ObservationSource
from alphalab.alt_data.streaming import ObservationDelivery
from alphalab.analytics.engine import AnalyticsEngine
from alphalab.analytics.risk_model import Classification
from alphalab.backtesting.algorithmic import ExecutionPlan
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.replay import PausedReplay, ReplayBacktest, ReplayProgress
from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    RunSchedule,
    ScheduledDistribution,
    ScheduledSettlement,
)
from alphalab.backtesting.state import (
    AlgorithmicQueuedResult,
    AlgorithmicResult,
    BacktestResult,
    QueuedResult,
    ReplayResult,
)
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.point_in_time import PointInTimeStamp
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.market import MarketConvention
from alphalab.conventions.settlement import SettlementRule
from alphalab.conventions.tick import TickSchedule
from alphalab.core.enums import AssetType
from alphalab.data.assets import EquitySpec, FutureSpec, OptionSpec
from alphalab.data.cleaning import CleaningPolicy, clean_records
from alphalab.data.columnar import ColumnarSource
from alphalab.data.corporate_actions import PriceBasis
from alphalab.data.csv_source import CsvDialect, RawTable, decode_text, read_delimited
from alphalab.data.dataset import Dataset
from alphalab.data.exceptions import DataValidationError
from alphalab.data.feed import (
    AlternativeDataRecord,
    Bar,
    CanonicalRecord,
    EconomicEvent,
    FundamentalRecord,
    Quote,
    Trade,
)
from alphalab.data.ingestion import (
    IngestionRequest,
    IngestionResult,
    ingest_table,
    rows_content_hash,
)
from alphalab.data.quality import DataQualityReport, evaluate_quality
from alphalab.data.schema import SchemaDetection, detect_schema
from alphalab.data.source import RawSource, raw_source_from_path
from alphalab.data.time import DateOnlyPolicy, TimestampFormat, parse_timestamp
from alphalab.data.validation import (
    FindingKind,
    RowRejection,
    Severity,
    ValidationFinding,
    validate_records,
)
from alphalab.execution.queue import QueueModel
from alphalab.factor_library.compute import compute_panel
from alphalab.factor_library.definition import FeatureField
from alphalab.factor_library.forward_returns import (
    DelistingReturn,
    delisting_set_id,
    forward_returns,
)
from alphalab.factor_library.observations import ObservationFrame, observations_from_dataset
from alphalab.factor_library.panel import FeaturePanel
from alphalab.futures.contract import FutureContract
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    classification_history,
    get_instrument,
    sector_as_of,
)
from alphalab.macro.bond import Bond
from alphalab.macro.bond import cash_flows as macro_cash_flows
from alphalab.macro.indicator import IndicatorMetadata, IndicatorObservation
from alphalab.market.normalization import (
    NormalizationPolicy,
    normalize_wire_bar,
    normalize_wire_quote,
    normalize_wire_trade,
)
from alphalab.market.record import MarketInput
from alphalab.options.contract import OptionContract
from alphalab.portfolio.corporate_actions import CashFlowKind, ContractSettlement
from alphalab.research.engine import ResearchEngine
from alphalab.research.exceptions import ResearchValidationError
from alphalab.research.signals import SignalDiagnostics, signal_diagnostics
from alphalab.research.study import ResearchStudy, StudyResult, build_result
from alphalab.runtime.execution_pipeline import ContextFactory
from alphalab.runtime.run import RunConfig
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState

__all__ = [
    "AnalyticsEngine",
    "AvailabilityAfterLag",
    "AvailabilityAtNextOpen",
    "AvailabilityFromColumn",
    "AvailabilityNotDeclared",
    "AvailabilityRule",
    "CombinedDataset",
    "CombinedProvenance",
    "CombinedSourceBytes",
    "DataRequest",
    "DataSelection",
    "EventColumns",
    "FundamentalColumns",
    "ObservationColumns",
    "PointInTimeIngestion",
    "ResearchEngine",
    "ResearchStudy",
    "StudyResult",
    "TimestampReading",
    "WireTimestamp",
    "backtest",
    "bond_schedule",
    "clean_dataset",
    "combine_datasets",
    "combined_market_dataset",
    "convention_from_spec",
    "currency_classification",
    "future_contract_from_spec",
    "ingest_columns",
    "ingest_csv",
    "ingest_events",
    "ingest_fundamentals",
    "ingest_observations",
    "ingest_rows",
    "inspect_csv",
    "lift_wire_records",
    "normalize_records",
    "observation_source",
    "observations_from_indicator",
    "observe",
    "option_contract_from_spec",
    "replay",
    "resume_replay",
    "run_study",
    "sector_classification",
    "select",
    "study_panels",
    "to_market_dataset",
    "validate_dataset",
]


# --------------------------------------------------------------------------- #
# Ingestion
# --------------------------------------------------------------------------- #


def inspect_csv(
    path: str | Path,
    retrieved_at: float,
    encoding: str = "utf-8",
    dialect: CsvDialect | None = None,
) -> tuple[RawSource, RawTable, SchemaDetection]:
    """Read a CSV and report what it contains, committing to nothing.

    The dry run. Nothing is coerced, validated, cleaned or versioned -- this
    answers "what would AlphaLab make of this file?" so that a caller can
    resolve an ambiguity before ingesting rather than after. The returned
    detection carries the bindings, the ambiguities, the unresolved roles and
    every assumption; see :class:`~alphalab.data.schema.SchemaDetection`. The
    source is returned alongside so the content hash is known before anything
    commits to it.
    """

    source, payload = raw_source_from_path(path, retrieved_at, "text/csv", encoding)
    table = read_delimited(decode_text(payload, encoding), dialect)
    return source, table, detect_schema(table)


def ingest_csv(
    path: str | Path,
    request: IngestionRequest,
    encoding: str = "utf-8",
    dialect: CsvDialect | None = None,
) -> IngestionResult:
    """Read a CSV from disk into a canonical, versioned dataset.

    ``request.source`` is replaced with provenance describing the file that was
    actually read, so a caller cannot accidentally record a source that does not
    match the bytes ingested.

    Args:
        path: The file to read.
        request: Every decision the ingestion may not make on its own.
        encoding: Character encoding. Undecodable bytes are refused rather
            than replaced.
        dialect: How to read the file. ``None`` detects the delimiter, and
            refuses when detection is ambiguous.
    """

    source, payload = raw_source_from_path(path, request.source.retrieved_at, "text/csv", encoding)
    table = read_delimited(decode_text(payload, encoding), dialect)
    from dataclasses import replace as _replace

    return ingest_table(table, _replace(request, source=source))


def ingest_rows(
    rows: Sequence[Mapping[str, object]],
    request: IngestionRequest,
) -> IngestionResult:
    """Ingest rows already in memory, through the same pipeline as a file.

    The rows become a :class:`~alphalab.data.csv_source.RawTable` through
    :meth:`~alphalab.data.csv_source.RawTable.from_rows` and take the same path
    a file's rows take from there -- the same detection, the same coercion, the
    same findings, the same transformations and the same identity. Two paths
    that agreed only approximately would make a dataset's identity depend on
    how it was delivered.

    This is also how JSON is ingested: parse it with the standard library and
    hand the rows here. AlphaLab ships no JSON reader because it needs none.

    ``request.source`` is used as given -- the caller performed whatever
    retrieval produced these rows and is the only thing that knows what it was.
    Use :func:`~alphalab.data.source.raw_source_from_bytes` with
    :attr:`~alphalab.data.source.SourceKind.IN_MEMORY` for rows with no
    external origin.

    Unlike :func:`~alphalab.data.parser.parse_raw_rows`, this **reports** rather
    than refuses: a row that cannot be translated is returned in the result's
    :class:`~alphalab.data.quality.DataQualityReport` with its reason, and the
    rows that could be are ingested.
    """

    table = RawTable.from_rows(rows)
    # Rows have no bytes behind them, so their identity is their own content
    # alongside the declared source (ledger KD-004).
    return ingest_table(
        table, request, content_hash=rows_content_hash(table, request.source.content_hash)
    )


def ingest_columns(source: ColumnarSource, request: IngestionRequest) -> IngestionResult:
    """Ingest a table read column by column, through the same pipeline as its rows (v4.3).

    ``source`` is a :class:`~alphalab.data.columnar.ColumnarSource` --
    ``alphalab-columnar`` reads Parquet and Arrow into one (ADR-0057). Its
    columns become the very table :func:`ingest_rows` builds from the same
    values row by row (:meth:`~alphalab.data.csv_source.RawTable.from_columns`),
    and are ingested as those rows are: the same detection, coercion,
    findings, transformations and dataset version. ``request.source`` is used
    as given, as :func:`ingest_rows` uses it: say where the table came from with
    :func:`~alphalab.data.source.raw_source_from_path` or
    :func:`~alphalab.data.source.raw_source_from_bytes`.
    """

    names = source.columns
    table = RawTable.from_columns(names, [source.values(name) for name in names])
    return ingest_table(
        table, request, content_hash=rows_content_hash(table, request.source.content_hash)
    )


# --------------------------------------------------------------------------- #
# The stages, individually
# --------------------------------------------------------------------------- #


def validate_dataset(dataset: Dataset) -> tuple[ValidationFinding, ...]:
    """Re-check a dataset's records, returning every finding.

    Useful on a dataset built by a path that recorded no quality report, and as
    a way to confirm that a cleaned version is in fact clean.
    """

    return validate_records(dataset.records, dataset.metadata.frequency)


def clean_dataset(
    dataset: Dataset, policy: CleaningPolicy
) -> tuple[tuple[CanonicalRecord, ...], DataQualityReport]:
    """Clean a dataset's records under ``policy`` and report what was found.

    Returns the cleaned records and the quality report of the data **as it was
    found**, before cleaning. Use
    :meth:`~alphalab.data.engine.UniversalDataEngine.clean` to derive a new
    dataset version in engine state instead.
    """

    findings = validate_records(dataset.records, dataset.metadata.frequency)
    report = evaluate_quality(
        dataset_id=dataset.dataset_id,
        records=dataset.records,
        row_count=len(dataset.records),
        rejected=(),
        findings=findings,
    )
    return clean_records(dataset.records, policy, findings).records, report


def normalize_records(
    records: Sequence[CanonicalRecord], policy: NormalizationPolicy
) -> tuple[MarketInput, ...]:
    """Lift wire records into canonical domain records.

    Delegates to :mod:`alphalab.market.normalization`, which is the one wire ->
    domain boundary in AlphaLab: ``float`` becomes ``Decimal`` through ``str``,
    a provider ``symbol`` becomes an ``asset_id``, and venue, currency and
    timeframe are supplied by the policy because the wire shape has no room for
    them. Nothing here re-implements any of that.

    ``policy`` is required, as it is on every ``normalize_wire_*`` function
    since v3.10: a policy says what the wire cannot -- currency, timeframe,
    where a bar is stamped, whose symbols these are -- and a default one would
    have said it on the caller's behalf.

    Raises:
        DataValidationError: If a record is not a wire bar, quote or trade.
    """

    lifted: list[MarketInput] = []
    for record in records:
        if isinstance(record, Bar):
            lifted.append(normalize_wire_bar(record, policy))
        elif isinstance(record, Quote):
            lifted.append(normalize_wire_quote(record, policy))
        elif isinstance(record, Trade):
            lifted.append(normalize_wire_trade(record, policy))
        else:
            raise DataValidationError(
                f"{type(record).__name__} has no canonical domain form on the execution "
                "path; only wire bars, quotes and trades can be normalized into market inputs."
            )
    return tuple(lifted)


# --------------------------------------------------------------------------- #
# Research data access
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class DataRequest:
    """What a research run is asking for, stated rather than implied.

    Every field narrows a dataset the caller already holds. There is no field
    naming a dataset to go and fetch, which is deliberate: a research function
    that could fetch its own data could fetch *different* data than the one
    beside it, and no result would be comparable. The dataset is passed in.

    Attributes:
        symbols: Instruments to keep. Empty means every instrument present.
        start: Inclusive lower bound on timestamps, or ``None`` for unbounded.
        end: Exclusive upper bound on timestamps, or ``None`` for unbounded.
        price_basis: The basis the caller requires. When the dataset is on a
            different one, :func:`select` refuses rather than converting --
            converting would need corporate actions nobody supplied.
        as_of: Point-in-time cut-off. Records timestamped after it are
            excluded, which is the look-ahead guard for a study that must only
            see what was knowable at that instant.
    """

    symbols: tuple[str, ...] = ()
    start: float | None = None
    end: float | None = None
    price_basis: PriceBasis | None = None
    as_of: float | None = None


@dataclass(frozen=True, slots=True)
class DataSelection:
    """Records matching a request, and the exact dataset they came from."""

    records: tuple[CanonicalRecord, ...]
    dataset_version: str | None
    request: DataRequest

    def __len__(self) -> int:
        return len(self.records)


def select(dataset: Dataset, request: DataRequest) -> DataSelection:
    """Narrow a dataset to what a research run asked for.

    The selection names the dataset version it came from, so a result can
    always be traced back to the exact data behind it.

    Raises:
        DataValidationError: If the request asks for a price basis the dataset
            is not on.
    """

    if request.price_basis is not None:
        provenance = dataset.require_provenance()
        if provenance.price_basis is not request.price_basis:
            raise DataValidationError(
                f"{dataset.dataset_id} is on PriceBasis.{provenance.price_basis.name} and the "
                f"request asks for PriceBasis.{request.price_basis.name}. Converting between "
                "them needs the corporate actions for this instrument, which a selection does "
                "not have; ingest the dataset on the basis you need."
            )

    wanted = set(request.symbols)
    records = tuple(
        record
        for record in dataset.records
        if (not wanted or record.symbol in wanted)
        and (request.start is None or record.timestamp >= request.start)
        and (request.end is None or record.timestamp < request.end)
        and (request.as_of is None or record.timestamp <= request.as_of)
    )
    return DataSelection(records=records, dataset_version=dataset.dataset_version, request=request)


# --------------------------------------------------------------------------- #
# The join to the execution path
# --------------------------------------------------------------------------- #


def to_market_dataset(dataset: Dataset, policy: NormalizationPolicy) -> MarketDataset:
    """Turn a canonical dataset into the ordered stream a run consumes.

    The dataset's **derived version** becomes the ``MarketDataset.dataset_id``,
    which is what makes a run's lineage exact rather than a label somebody
    typed. A dataset with no provenance is refused: it has no version to carry,
    and a name invented here would make an unverifiable dataset indistinguishable
    from a verified one in the evidence that later cites it.

    Raises:
        DataValidationError: If the dataset records no provenance.
        DatasetValidationError: If the records are not ordered, not unique, or
            empty -- ``MarketDataset`` validates on construction.
    """

    version = dataset.require_provenance().dataset_version
    inputs = normalize_records(dataset.records, policy)
    return MarketDataset.of(version, sorted(inputs, key=lambda item: item.timestamp))


# --------------------------------------------------------------------------- #
# Several datasets, one run (v4.1.1)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class CombinedSourceBytes:
    """How many source bytes the parts of a combined dataset recorded, in all.

    What a reproducibility manifest checks is not zero: a combined dataset of
    parts that each recorded their bytes records them all.
    """

    byte_count: int


@dataclass(frozen=True, slots=True)
class CombinedProvenance:
    """The identity of several canonical datasets read by one run (v4.1.1).

    Derived, never chosen, exactly as a single dataset's version is: from the
    parts' own derived versions and content hashes, **in the order given**,
    because that order is the order records sharing an instant are read in.

    Attributes:
        dataset_version: ``"combined-"`` and the SHA-256 of every part's
            version, one per line, in order.
        content_hash: The SHA-256 of every part's content hash, in order.
        source: Every part's recorded source bytes, counted together.
        parts: Each part's ``(dataset_version, content_hash)``, in order -- the
            exact datasets a rerun must be given back.
    """

    dataset_version: str
    content_hash: str
    source: CombinedSourceBytes
    parts: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class CombinedDataset:
    """Several canonical datasets, each with the policy that normalizes it, as one input.

    A strategy that trades an equity and a futures contract, or reads two
    providers, reads datasets that are each one series kind from one source --
    :class:`~alphalab.data.ingestion.IngestionRequest` declares one asset class
    and one source per dataset -- and until v4.1.1 a run could name only one of
    them: :func:`to_market_dataset` takes one, and a hand-merged
    :class:`~alphalab.backtesting.dataset.MarketDataset` carried whatever id its
    author typed. This keeps every part's provenance and derives the run's
    dataset identity from them (:class:`CombinedProvenance`), so
    :func:`~alphalab.lifecycle.reproducibility.manifest_for_run` can check a
    run against it as it checks a single dataset.

    Build one with :func:`combine_datasets`; read its records with
    :func:`combined_market_dataset`.

    Attributes:
        parts: ``(dataset, policy)`` pairs, in the order records sharing an
            instant are read.
    """

    parts: tuple[tuple[Dataset, NormalizationPolicy], ...]

    def require_provenance(self) -> CombinedProvenance:
        """The combined identity, derived from every part's provenance.

        Raises:
            DataValidationError: If a part records no provenance.
        """

        identities = tuple(
            (provenance.dataset_version, provenance.content_hash)
            for provenance in (dataset.require_provenance() for dataset, _ in self.parts)
        )
        versions = "\n".join(version for version, _ in identities)
        hashes = "\n".join(content for _, content in identities)
        return CombinedProvenance(
            dataset_version="combined-" + hashlib.sha256(versions.encode("utf-8")).hexdigest(),
            content_hash=hashlib.sha256(hashes.encode("utf-8")).hexdigest(),
            source=CombinedSourceBytes(
                sum(dataset.require_provenance().source.byte_count for dataset, _ in self.parts)
            ),
            parts=identities,
        )

    @property
    def dataset_version(self) -> str:
        """The combined dataset's derived version, the id a run over it records."""

        return self.require_provenance().dataset_version


def combine_datasets(
    parts: Sequence[tuple[Dataset, NormalizationPolicy]],
) -> CombinedDataset:
    """Read several canonical datasets as one run's input, keeping each one's identity.

    Raises:
        DataValidationError: If fewer than two parts are given -- one dataset is
            :func:`to_market_dataset`'s, with its own version -- if a part
            records no provenance, or if one dataset is given twice.
    """

    if len(parts) < 2:
        raise DataValidationError(
            f"A combined dataset joins two or more datasets; {len(parts)} given. A single "
            "dataset is read by to_market_dataset, under its own version."
        )
    seen: set[str] = set()
    for dataset, _ in parts:
        version = dataset.require_provenance().dataset_version
        if version in seen:
            raise DataValidationError(
                f"Dataset {version} is given twice. Reading it twice would publish every "
                "one of its records twice."
            )
        seen.add(version)
    return CombinedDataset(tuple(parts))


def combined_market_dataset(combined: CombinedDataset) -> MarketDataset:
    """Every part's records as one ordered stream, under the combined version.

    Records are ordered by timestamp, then by part in the order given, then by
    their order within the part -- so the stream is the same on every host and
    asynchronous series keep their own instants: nothing is filled, aligned or
    carried forward to a common clock.

    Raises:
        DataValidationError: If two parts carry the same kind of record for the
            same asset at the same instant. Two providers' prices for one
            instrument at one instant are two answers to one question, and the
            market engine would take whichever came second as current; choose
            one source, or clean the overlap out of a part.
    """

    version = combined.require_provenance().dataset_version
    keyed: list[tuple[float, int, int, MarketInput]] = []
    owner: dict[tuple[str, str, float], str] = {}
    for part, (dataset, policy) in enumerate(combined.parts):
        name = dataset.require_provenance().dataset_version
        for index, item in enumerate(normalize_records(dataset.records, policy)):
            key = (type(item).__name__, item.asset_id, item.timestamp)
            if key in owner and owner[key] != name:
                raise DataValidationError(
                    f"Datasets {owner[key]} and {name} both carry a {key[0]} for asset "
                    f"{item.asset_id} at {item.timestamp!r}. A run reads one price per "
                    "instrument per instant; choose one source for it."
                )
            owner[key] = name
            keyed.append((item.timestamp, part, index, item))
    keyed.sort(key=lambda entry: entry[:3])
    return MarketDataset.of(version, [item for *_, item in keyed])


@overload
def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: None = None,
    queue: None = None,
) -> BacktestResult: ...


@overload
def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan,
    queue: None = None,
) -> AlgorithmicResult: ...


@overload
def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: None = None,
    queue: QueueModel,
) -> QueuedResult: ...


@overload
def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan,
    queue: QueueModel,
) -> AlgorithmicQueuedResult: ...


@overload
def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None,
    queue: QueueModel | None = None,
) -> BacktestResult: ...


def backtest(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> BacktestResult:
    """Run a backtest over a canonical dataset, carrying its identity into the result.

    ``result.dataset_id`` is the dataset's derived version, so the run names the
    exact data it consumed.

    ``observations`` (v4.1.1) -- a
    :class:`~alphalab.alt_data.streaming.DeliverySchedule` from
    :func:`~alphalab.alt_data.streaming.delivery_schedule`, several chained, or
    any deliveries -- reach strategies defining ``on_observation`` at each
    record's knowledge instant, as :meth:`BacktestEngine.run
    <alphalab.backtesting.engine.BacktestEngine.run>` delivers them. Until
    v4.1.1 this function took none, so an application could not hand external
    information to a run without leaving this module. ``schedule`` (v4.1.1)
    carries every other timed input -- rates, funding, cash flows, splits,
    timers, contract settlements; see :mod:`alphalab.backtesting.schedule`.
    ``execution`` (v4.1.1, ledger FUT-009) works every order in children by an
    execution algorithm, and the result is then an
    :class:`~alphalab.backtesting.AlgorithmicResult` carrying the book; see
    :mod:`alphalab.backtesting.algorithmic`. ``queue`` (v4.1.1, ledger
    FUT-011) governs resting limit orders by a queue model, and the result is
    then a :class:`~alphalab.backtesting.QueuedResult` naming it; see
    :mod:`alphalab.backtesting.queueing`. Both together (v4.3, ADR-0061) queue
    the plan's resting limit children, and the result is an
    :class:`~alphalab.backtesting.AlgorithmicQueuedResult` holding both books.
    """

    return BacktestEngine.run(
        config,
        to_market_dataset(dataset, policy),
        strategy_state,
        context_factory,
        observations,
        schedule=schedule,
        execution=execution,
        queue=queue,
    )


@overload
def replay(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> ReplayResult: ...


@overload
def replay(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    pause_when: Callable[[ReplayProgress], bool],
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> ReplayResult | PausedReplay: ...


def replay(
    config: RunConfig,
    dataset: Dataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    policy: NormalizationPolicy,
    *,
    pause_when: Callable[[ReplayProgress], bool] | None = None,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> ReplayResult | PausedReplay:
    """Replay a canonical dataset through the execution path, with the same identity.

    With ``pause_when`` (v4.1, ledger FUT-001) the replay may pause between two
    records and return a :class:`~alphalab.backtesting.replay.PausedReplay`,
    which :mod:`alphalab.backtesting.replay_snapshot` captures and restores --
    restoring takes back ``to_market_dataset(dataset, policy)`` -- and
    :func:`resume_replay` continues. See
    :meth:`~alphalab.backtesting.replay.ReplayBacktest.run`.

    ``observations`` and ``schedule`` (v4.1.1) are applied as :func:`backtest`
    applies them, so the replay equals the backtest; a paused replay's payload
    records the schedule's digest, and restoring it takes the schedule back
    (ledger FUT-003). ``execution`` (v4.1.1, ledger FUT-009) works every order
    in children, as :func:`backtest` does; restoring a paused replay takes the
    plan back. ``queue`` (v4.1.1, ledger FUT-011) governs resting limit orders
    by a queue model, as :func:`backtest` does; restoring a paused replay takes
    the model back.
    """

    market = to_market_dataset(dataset, policy)
    if pause_when is None:
        return ReplayBacktest.run(
            config,
            market,
            strategy_state,
            context_factory,
            observations=observations,
            schedule=schedule,
            execution=execution,
            queue=queue,
        )
    return ReplayBacktest.run(
        config,
        market,
        strategy_state,
        context_factory,
        pause_when=pause_when,
        observations=observations,
        schedule=schedule,
        execution=execution,
        queue=queue,
    )


@overload
def resume_replay(paused: PausedReplay, context_factory: ContextFactory) -> ReplayResult: ...


@overload
def resume_replay(
    paused: PausedReplay,
    context_factory: ContextFactory,
    *,
    pause_when: Callable[[ReplayProgress], bool],
) -> ReplayResult | PausedReplay: ...


def resume_replay(
    paused: PausedReplay,
    context_factory: ContextFactory,
    *,
    pause_when: Callable[[ReplayProgress], bool] | None = None,
) -> ReplayResult | PausedReplay:
    """Continue a paused replay; its result equals the uninterrupted replay's (FUT-001).

    See :meth:`~alphalab.backtesting.replay.ReplayBacktest.resume`.
    """

    if pause_when is None:
        return ReplayBacktest.resume(paused, context_factory)
    return ReplayBacktest.resume(paused, context_factory, pause_when=pause_when)


# --------------------------------------------------------------------------- #
# The v3.2 study path
# --------------------------------------------------------------------------- #


def observe(dataset: Dataset, source_field: FeatureField) -> ObservationFrame:
    """Read one field out of a dataset into the shape features compute over.

    A thin re-export of
    :func:`~alphalab.factor_library.observations.observations_from_dataset`,
    named here so an application importing this module has the whole study path
    in front of it. The frame carries the dataset's derived version, which is
    what every feature computed from it inherits.
    """

    return observations_from_dataset(dataset, source_field)


def _require_matching_dataset(study: ResearchStudy, dataset: Dataset) -> str:
    """The study and the dataset must name the same bytes, and are compared.

    Raises:
        ResearchValidationError: If the study names no dataset version, or if
            the dataset's version is not the one the study was written for.
    """

    declared = study.require_dataset()
    actual = dataset.dataset_version
    if actual is None:
        raise ResearchValidationError(
            f"Study {study.study_name!r} names dataset {declared!r} and the dataset supplied "
            "carries no provenance, so the two cannot be compared. Ingest through "
            "ingest_csv or ingest_rows with a RawSource."
        )
    if actual != declared:
        raise ResearchValidationError(
            f"Study {study.study_name!r} was written for dataset {declared!r} and was handed "
            f"{actual!r}. Running it anyway would produce a result whose recorded lineage "
            "names data it was not measured on -- the substitution ADR-0017 closed for "
            "evidence, closed here for studies."
        )
    return declared


def study_panels(study: ResearchStudy, dataset: Dataset) -> dict[str, FeaturePanel]:
    """Compute every feature the study declares, as panels keyed by feature version.

    Each field the study's features read is extracted from the dataset exactly
    once however many features read it, so ten features on one dataset's closes
    cost one pass over the records rather than ten.

    Raises:
        ResearchValidationError: If the dataset is not the one the study names.
        FactorInputError: For any reason
            :func:`~alphalab.factor_library.compute.compute_panel` raises --
            a symbol with too little history, a cross-section too small to
            measure, a field a record type does not carry.
    """

    _require_matching_dataset(study, dataset)

    frames: dict[FeatureField, ObservationFrame] = {}
    panels: dict[str, FeaturePanel] = {}
    for definition in study.features:
        field = definition.source_field
        if field not in frames:
            frames[field] = observations_from_dataset(dataset, field)
        panels[definition.feature_version] = compute_panel(definition, frames[field])
    return panels


def run_study(
    study: ResearchStudy,
    dataset: Dataset,
    price_field: FeatureField = FeatureField.CLOSE,
    buckets: int = 5,
    minimum_assets: int = 5,
    produced_at: float = 0.0,
    *,
    delistings: Sequence[DelistingReturn],
) -> StudyResult:
    """Run a study end to end and record its result with full lineage.

    Every feature the study declares is computed into a panel, forward returns
    are measured at every horizon it declares, and each feature/horizon pair
    produces a :class:`~alphalab.research.signals.SignalDiagnostics`. The
    metrics are flattened as ``"<feature_id>.h<horizon>.<quantity>"`` so that a
    result mapping can be read, compared and hashed without a nested structure
    to walk.

    A diagnostic that could not be measured contributes a **finding** naming
    the feature, the horizon and the sample it had, and contributes no metric.
    That is the rule the whole release follows: an absent measurement is not a
    zero, and a study that measured nothing reports findings rather than an
    empty pass.

    ``produced_at`` is recorded on the result and is deliberately not hashed
    into its identity, so re-running the same study tomorrow reproduces the
    same ``result_id``.

    Forward returns are measured at the study's declared
    :attr:`~alphalab.research.study.ResearchStudy.implementation_lag`, and
    realize the terminal return of every symbol in ``delistings`` (v3.11,
    ledger DAT-002/DAT-003). A non-empty delisting set is an input like any
    other versioned one: the study must name it as
    ``inputs["delistings"] = delisting_set_id(delistings)``, so its identity
    says which terminal returns it was measured with. ``()`` states that none
    applies, and a study that names a delisting set cannot be run without it.

    Raises:
        ResearchValidationError: If the dataset is not the one the study names,
            if the study declares no horizons -- there would be nothing to
            measure against -- or no implementation lag, if the delisting set
            is not the one the study names, or if no feature/horizon pair
            produced a single metric.
    """

    if not study.horizons:
        raise ResearchValidationError(
            f"Study {study.study_name!r} declares no forward horizons, so its features have "
            "nothing to be measured against. A study that only computes features is a "
            "feature computation; state at least one horizon to make it a study."
        )

    if study.implementation_lag is None:
        raise ResearchValidationError(
            f"Study {study.study_name!r} declares no implementation_lag, so its forward "
            "returns would silently assume entry at the observation each feature was computed "
            "from. State the lag on the study -- 0 is allowed, and says exactly that."
        )
    named = study.inputs.get("delistings")
    supplied = delisting_set_id(delistings) if delistings else None
    if named != supplied:
        raise ResearchValidationError(
            f"Study {study.study_name!r} names the delisting set {named!r} and was given "
            f"{supplied!r}. A study measured with terminal returns must say which, as "
            "inputs['delistings'] = delisting_set_id(delistings), and one that names a set "
            "must be given it."
        )

    _require_matching_dataset(study, dataset)
    panels = study_panels(study, dataset)
    prices = observations_from_dataset(dataset, price_field)

    metrics: dict[str, float] = {}
    findings: list[str] = []
    lineage: dict[str, str] = {}

    for definition in study.features:
        panel = panels[definition.feature_version]
        lineage[definition.feature_version] = panel.lineage

        for horizon in study.horizons:
            prefix = f"{definition.feature_id}.h{horizon}"
            realized = forward_returns(
                prices, horizon, lag=study.implementation_lag, delistings=delistings
            )
            measured: SignalDiagnostics = signal_diagnostics(
                panel, realized, buckets, minimum_assets
            )

            if measured.rank_ic.mean_rank is None:
                findings.append(
                    f"{prefix}: no cross-section held the {minimum_assets} assets an "
                    f"information coefficient needs; {measured.rank_ic.instants_skipped} "
                    "instant(s) were skipped."
                )
            else:
                metrics[f"{prefix}.rank_ic"] = measured.rank_ic.mean_rank
                metrics[f"{prefix}.instants"] = float(measured.rank_ic.instants_measured)
                metrics[f"{prefix}.observations"] = float(measured.observations)
                if measured.rank_ic.mean_pearson is not None:
                    metrics[f"{prefix}.pearson_ic"] = measured.rank_ic.mean_pearson
                if measured.rank_ic.hit_rate is not None:
                    metrics[f"{prefix}.ic_hit_rate"] = measured.rank_ic.hit_rate
                if measured.rank_ic.rank_t_statistic is not None:
                    metrics[f"{prefix}.rank_ic_nw_t"] = measured.rank_ic.rank_t_statistic

            if measured.spread is None:
                findings.append(
                    f"{prefix}: no cross-section held the {buckets} assets a quantile "
                    "profile needs, so no spread was measured."
                )
            else:
                metrics[f"{prefix}.spread"] = measured.spread
            if measured.monotonicity is not None:
                metrics[f"{prefix}.monotonicity"] = measured.monotonicity

    if not metrics:
        raise ResearchValidationError(
            f"Study {study.study_name!r} produced no measurable diagnostic over "
            f"{len(study.features)} feature(s) and {len(study.horizons)} horizon(s). The "
            f"findings were:\n  " + "\n  ".join(findings)
        )

    warnings = []
    if study.seed is None:
        warnings.append(
            "The study records no seed. Nothing in this run drew a random number, so the "
            "result reproduces; a robustness study built on it will need one."
        )

    return build_result(
        study=study,
        metrics=metrics,
        produced_at=produced_at,
        feature_lineage=lineage,
        findings=findings,
        warnings=warnings,
    )


# --------------------------------------------------------------------------- #
# The wire/domain contract join (v3.4)
# --------------------------------------------------------------------------- #
#
# ``alphalab.data.assets`` has said since v3.1 that a ``FutureSpec`` "says what a
# price series is about" while a ``FutureContract`` "opens a position in it", and
# that joining them "is v3.4's work". This is that join, and it lives here for
# the reason this module exists at all: ``alphalab.data`` must not import
# ``alphalab.futures`` or ``alphalab.portfolio``, because that would put a
# standalone engine on the ingestion path and close a package cycle. A joining
# layer belongs *above* the things it joins.
#
# The conversion is ``float`` -> ``Decimal`` through ``str``, which is the only
# rendering that does not carry a binary-float artefact into an exact decimal.
# ``Decimal(0.1)`` is 0.1000000000000000055511151231257827, and a tick size
# holding that value would put every price off its own grid.


def _exact(value: float, field: str, symbol: str) -> Decimal:
    """A wire ``float`` as the exact ``Decimal`` its printed form names."""

    converted = Decimal(str(value))
    if converted <= Decimal("0"):
        raise DataValidationError(f"{symbol}: {field} is {value!r}, which is not positive.")
    return converted


def _multiple(value: float, symbol: str) -> int | Decimal:
    """A contract's multiplier exactly: a whole number where it is one, else its decimal.

    A tenth of a bitcoin is a contract's size. Until v4.5 it was cut to a whole number,
    which refused that contract and took one of 1.5 for one of 1 (V45-F31).
    """

    exact = _exact(value, "multiplier", symbol)
    whole = int(exact)
    return whole if whole == exact else exact


def future_contract_from_spec(
    spec: FutureSpec, currency: str | None = None, *, series: str = ""
) -> FutureContract:
    """Lift a wire :class:`~alphalab.data.assets.FutureSpec` into the domain.

    Args:
        spec: The provider's description of one contract month.
        currency: Settlement currency, when it differs from the one the spec
            carries. ``None`` uses ``spec.currency``, which is the ordinary
            case -- this is not a default currency but a way to say "the
            contract settles somewhere other than where its price series is
            labelled", which is a real and separate fact (ADR-0019's four
            currency roles).
        series: What tells the contract from another of its month
            (:attr:`~alphalab.futures.contract.FutureContract.series`), which a
            spec does not carry.

    Raises:
        DataValidationError: If the spec names no ``contract_month``.
            :class:`~alphalab.futures.contract.FutureContract` requires one
            because ``futures_symbol`` is derived from it, and inventing one
            from the expiry would mint an identifier for a month the provider
            never stated.
    """

    if spec.contract_month is None:
        raise DataValidationError(
            f"{spec.symbol}: the spec states no contract_month, which a FutureContract needs "
            "to derive its symbol. Deriving one from the expiry would mint an identifier for "
            "a month the provider never named."
        )
    return FutureContract(
        underlying_asset_id=spec.root,
        contract_month=spec.contract_month,
        expiry=spec.expiry,
        multiplier=_multiple(spec.multiplier, spec.symbol),
        tick_size=_exact(spec.tick_size, "tick_size", spec.symbol),
        currency=spec.currency if currency is None else currency,
        series=series,
    )


def option_contract_from_spec(spec: OptionSpec) -> OptionContract:
    """Lift a wire :class:`~alphalab.data.assets.OptionSpec` into the domain.

    The premium currency does not travel: ``OptionContract`` carries none, and
    :func:`~alphalab.options.contract.open_option_position` takes it as a
    required argument (v2.17). ``spec.currency`` is what to pass it.
    """

    return OptionContract(
        underlying_asset_id=spec.underlying_symbol,
        strike=_exact(spec.strike, "strike", spec.symbol),
        expiry=spec.expiry,
        option_type=spec.option_type,
        style=spec.style,
        multiplier=_multiple(spec.multiplier, spec.symbol),
    )


def convention_from_spec(
    spec: EquitySpec | FutureSpec | OptionSpec,
    calendar_id: str,
    tick: TickSchedule,
    lot: LotSpecification,
    settlement: SettlementRule,
    settlement_currency: str | None = None,
) -> MarketConvention:
    """Build a :class:`~alphalab.conventions.market.MarketConvention` from a spec.

    A spec carries the conventions a data provider knows -- the exchange, the
    currency, and a multiplier for the two specs that have one. It does **not**
    carry the venue's calendar, its tick grid or its lot grid, because no price
    series states them: a tick schedule is the venue's and is tiered on most of
    them, and a lot size is revised by the exchange. Those are arguments, and a
    default for any of them would be one market's convention presented as a
    universal (ADR-0039).

    ``FutureSpec`` is the one spec carrying a ``tick_size`` of its own, and
    ``TickSchedule.flat(Decimal(str(spec.tick_size)))`` is how to turn it into
    the argument. It is not read here, because doing so would make this function
    silently produce a flat grid for a venue that publishes a tiered one.

    An :class:`~alphalab.data.assets.EquitySpec` has no multiplier: one unit is
    one share, so it takes ``Decimal("1")``, which is stated rather than
    assumed.

    Args:
        spec: The provider's description.
        calendar_id: The venue's calendar, by name. The calendar itself is
            :class:`alphalab.data.calendar.MarketCalendar` and is supplied
            separately; AlphaLab ships no holiday data.
        tick: The venue's price grid.
        lot: The venue's quantity grid.
        settlement: How a trade date becomes a settlement date.
        settlement_currency: Where cash moves, when it differs from where the
            price is quoted. ``None`` means the two are the same, which is the
            ordinary case and is a statement rather than a default.

    Raises:
        DataValidationError: If a numeric field is not positive.
    """

    multiplier = (
        Decimal("1")
        if isinstance(spec, EquitySpec)
        else _exact(spec.multiplier, "multiplier", spec.symbol)
    )
    return MarketConvention(
        venue=spec.exchange,
        calendar_id=calendar_id,
        quote_currency=spec.currency,
        settlement_currency=spec.currency if settlement_currency is None else settlement_currency,
        multiplier=multiplier,
        tick=tick,
        lot=lot,
        settlement=settlement,
    )


# --------------------------------------------------------------------------- #
# Point-in-time external information (v3.7)
# --------------------------------------------------------------------------- #


def observation_source(
    raw: RawSource,
    source_id: str,
    version: str | None,
    quality: DataProvenance | None = None,
) -> ObservationSource:
    """The identity of an observation source, lifted from the bytes it was read from.

    :class:`~alphalab.alt_data.source.ObservationSource` lives in a package that
    may not import :mod:`alphalab.data`, so the join is here: the digest of the
    exact bytes and the instant they were retrieved are carried across from the
    :class:`~alphalab.data.source.RawSource` the caller recorded, so a set read
    from them names the same bytes a dataset would.
    """

    return ObservationSource(
        source_id=source_id,
        version=version,
        content_hash=raw.content_hash,
        retrieved_at=raw.retrieved_at,
        quality=quality,
    )


@dataclass(frozen=True, slots=True)
class TimestampReading:
    """How every timestamp column of a row set is read.

    The three decisions :func:`~alphalab.data.time.parse_timestamp` requires,
    stated once for the row set. None is defaulted, for the reason none is
    defaulted there: each wrong answer produces a number rather than an error.
    """

    timestamp_format: TimestampFormat
    timezone_name: str | None
    date_policy: DateOnlyPolicy | None

    def read(self, text: str) -> float:
        """One timestamp, as canonical Unix seconds."""

        return parse_timestamp(text, self.timestamp_format, self.timezone_name, self.date_policy)


@dataclass(frozen=True, slots=True)
class AvailabilityFromColumn:
    """Each row states the instant it became available, in ``column``.

    A row whose cell is empty has no stated availability. It is ingested with
    an ``UNKNOWN`` basis -- recorded, counted, and never visible to research --
    rather than rejected, because its existence is a fact about the source and
    its missing timestamp is the limitation the record should carry.
    """

    column: str


@dataclass(frozen=True, slots=True)
class AvailabilityAfterLag:
    """Every row became available a declared lag after it was observed.

    A documented processing delay -- satellite imagery delivered two days
    after capture. The instant is *derived*, and the rule is recorded on
    every stamp.
    """

    lag_seconds: float


@dataclass(frozen=True, slots=True)
class AvailabilityAtNextOpen:
    """Every row became available at the first session open at or after ``column``.

    How a date-only publication is read without look-ahead: a filing dated
    2024-05-07, read at the end of that day and placed at the next open, is
    never visible before anyone could have traded on it. The instant is
    *derived*, and the rule names the calendar.
    """

    column: str
    calendar: SessionCalendar


@dataclass(frozen=True, slots=True)
class AvailabilityNotDeclared:
    """The source says nothing about when its rows became available.

    Every row is ingested with an ``UNKNOWN`` basis and is never visible to
    research. Declaring this is how a caller records a source's limitation
    instead of guessing past it.
    """


#: How a row set establishes when each row became knowable.
type AvailabilityRule = (
    AvailabilityFromColumn | AvailabilityAfterLag | AvailabilityAtNextOpen | AvailabilityNotDeclared
)


@dataclass(frozen=True, slots=True)
class ObservationColumns:
    """How rows of generic external observations are read.

    Attributes:
        category: The observations' category, for the whole row set.
        unit: Their unit, for the whole row set.
        subject: The column naming each row's subject.
        metric: The column naming what each row measured.
        value: The column holding the value.
        observed_at: The column holding the observation instant.
        availability: How each row's availability is established.
        effective_at: The column holding an effective instant, or ``None``.
        revision: The column holding a revision number, or ``None`` when every
            row is an original (revision 0).
        period: ``(start, end, label)`` columns of the period each row
            describes, or ``None``.
        ingested_at_retrieval: Whether each row's ingestion instant is the
            source's retrieval instant -- what the ``INGESTION`` visibility
            rule reads. ``False`` records no ingestion instant.
    """

    category: str
    unit: str
    subject: str
    metric: str
    value: str
    observed_at: str
    availability: AvailabilityRule
    effective_at: str | None
    revision: str | None
    period: tuple[str, str, str] | None
    ingested_at_retrieval: bool


@dataclass(frozen=True, slots=True)
class EventColumns:
    """How rows of information events are read.

    Attributes:
        subject: The column naming each row's subject.
        event_type: The column naming what happened.
        observed_at: The column holding the occurrence instant.
        availability: How each row's availability is established.
        measurements: Columns read as measurements, each named for its column.
            An empty cell means the event carries no such measurement.
        attributes: Columns read as text attributes. An empty cell means none.
        effective_at: The column holding an effective instant, or ``None``.
        revision: The column holding a revision number, or ``None``.
        ingested_at_retrieval: As :attr:`ObservationColumns.ingested_at_retrieval`.
    """

    subject: str
    event_type: str
    observed_at: str
    availability: AvailabilityRule
    measurements: tuple[str, ...]
    attributes: tuple[str, ...]
    effective_at: str | None
    revision: str | None
    ingested_at_retrieval: bool


@dataclass(frozen=True, slots=True)
class FundamentalColumns:
    """How rows of financial-statement figures are read.

    Attributes:
        subject: The column naming the issuer.
        statement: The column naming the statement, as a
            :class:`~alphalab.alt_data.fundamentals.StatementType` member name.
        line_item: The column naming the line item.
        fiscal_year: The column holding the fiscal year.
        fiscal_quarter: The column holding the quarter, empty for a full year.
        period_start: The column holding the period's first instant.
        period_end: The column holding the period's last instant.
        value: The column holding the figure.
        unit: The column holding the figure's unit.
        published_at: The column holding the publication instant.
        availability: How each row's availability is established.
        revision: The column holding the restatement number, or ``None``.
        ingested_at_retrieval: As :attr:`ObservationColumns.ingested_at_retrieval`.
    """

    subject: str
    statement: str
    line_item: str
    fiscal_year: str
    fiscal_quarter: str
    period_start: str
    period_end: str
    value: str
    unit: str
    published_at: str
    availability: AvailabilityRule
    revision: str | None
    ingested_at_retrieval: bool


@dataclass(frozen=True, slots=True)
class PointInTimeIngestion[T: SetRecord]:
    """A versioned set read from rows, and every row that did not become a record.

    Attributes:
        observations: The set, with its derived version.
        rejected: Every rejected row, with its line number, its values and the
            findings that rejected it -- the same
            :class:`~alphalab.data.validation.RowRejection` a price ingestion
            returns, so an application reports both the same way.
    """

    observations: ObservationSet[T]
    rejected: tuple[RowRejection, ...]


class _RowRefused(Exception):
    """One row's refusal, carried to the loop that records it."""

    def __init__(self, kind: FindingKind, column: str | None, detail: str) -> None:
        super().__init__(detail)
        self.kind = kind
        self.column = column
        self.detail = detail


def _cell(row: Mapping[str, object], column: str) -> str | None:
    value = row.get(column)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required(row: Mapping[str, object], column: str) -> str:
    text = _cell(row, column)
    if text is None:
        raise _RowRefused(FindingKind.MISSING_VALUE, column, f"{column!r} is empty")
    return text


def _instant(row: Mapping[str, object], column: str, reading: TimestampReading) -> float:
    text = _required(row, column)
    try:
        return reading.read(text)
    except DataValidationError as error:
        raise _RowRefused(FindingKind.UNPARSEABLE_TIMESTAMP, column, str(error)) from error


def _optional_instant(
    row: Mapping[str, object], column: str | None, reading: TimestampReading
) -> float | None:
    if column is None or _cell(row, column) is None:
        return None
    return _instant(row, column, reading)


def _decimal(text: str, column: str) -> Decimal:
    try:
        value = Decimal(text)
    except (ValueError, ArithmeticError) as error:
        raise _RowRefused(FindingKind.NON_NUMERIC, column, f"{text!r} is not a number") from error
    if not value.is_finite():
        raise _RowRefused(FindingKind.NON_FINITE, column, f"{text!r} is not finite")
    return value


def _integer(row: Mapping[str, object], column: str | None) -> int:
    if column is None:
        return 0
    text = _required(row, column)
    try:
        return int(text)
    except ValueError as error:
        raise _RowRefused(
            FindingKind.NON_NUMERIC, column, f"{text!r} is not a whole number"
        ) from error


def _stamp(
    row: Mapping[str, object],
    observed_at: float,
    availability: AvailabilityRule,
    reading: TimestampReading,
    effective_at: float | None,
    ingested_at: float | None,
) -> PointInTimeStamp:
    if isinstance(availability, AvailabilityFromColumn):
        declared = _optional_instant(row, availability.column, reading)
        if declared is None:
            return PointInTimeStamp.unknown(
                observed_at, effective_at=effective_at, ingested_at=ingested_at
            )
        return PointInTimeStamp.declared(
            observed_at, declared, effective_at=effective_at, ingested_at=ingested_at
        )
    if isinstance(availability, AvailabilityAfterLag):
        return PointInTimeStamp.derived(
            observed_at,
            observed_at + availability.lag_seconds,
            f"observed_at + {availability.lag_seconds!r}s, the source's declared lag",
            effective_at=effective_at,
            ingested_at=ingested_at,
        )
    if isinstance(availability, AvailabilityAtNextOpen):
        published = _instant(row, availability.column, reading)
        placement = place_in_session(published, availability.calendar)
        return PointInTimeStamp.derived(
            observed_at,
            placement.tradable_at,
            f"first open of {availability.calendar.calendar_id} at or after the stated "
            f"publication {published!r}",
            effective_at=effective_at,
            ingested_at=ingested_at,
        )
    return PointInTimeStamp.unknown(observed_at, effective_at=effective_at, ingested_at=ingested_at)


def _check_availability(availability: AvailabilityRule) -> None:
    if isinstance(availability, AvailabilityAfterLag) and (
        isinstance(availability.lag_seconds, bool)
        or not isinstance(availability.lag_seconds, int | float)
        or not math.isfinite(availability.lag_seconds)
        or availability.lag_seconds < 0.0
    ):
        raise DataValidationError(
            f"A declared lag of {availability.lag_seconds!r} seconds is not a finite, "
            "non-negative duration."
        )


def _ingest[T: SetRecord](
    rows: Sequence[Mapping[str, object]],
    name: str,
    source: ObservationSource,
    build: Callable[[Mapping[str, object]], T],
) -> PointInTimeIngestion[T]:
    records: list[T] = []
    seen: set[str] = set()
    rejected: list[RowRejection] = []
    for line, row in enumerate(rows, start=1):
        values = tuple("" if value is None else str(value) for value in row.values())
        try:
            try:
                record = build(row)
            except (AltDataInputError, AlphaLabValidationError) as error:
                raise _RowRefused(FindingKind.INCONSISTENT_RECORD, None, str(error)) from error
            if record.record_id in seen:
                raise _RowRefused(
                    FindingKind.DUPLICATE_TIMESTAMP,
                    None,
                    f"the row repeats record {record.record_id} exactly",
                )
        except _RowRefused as refusal:
            finding = ValidationFinding(
                refusal.kind, Severity.ERROR, line, refusal.column, refusal.detail
            )
            rejected.append(RowRejection(line, values, (finding,)))
            continue
        seen.add(record.record_id)
        records.append(record)
    if not records:
        reasons = sorted({rejection.findings[0].detail for rejection in rejected})
        raise DataValidationError(
            f"No row of {name!r} became a record; {len(rejected)} were rejected, for reasons "
            f"including {reasons[:3]}."
        )
    return PointInTimeIngestion(build_observation_set(name, records, source), tuple(rejected))


def observations_from_indicator(
    metadata: IndicatorMetadata,
    releases: Sequence[IndicatorObservation],
    source: ObservationSource,
    *,
    name: str | None = None,
) -> ObservationSet[ExternalObservation]:
    """The macro engine's releases of one indicator as a point-in-time set (v4.1.1, FUT-008).

    :mod:`alphalab.macro` keeps a release's reference period and release date
    apart, and marks a revision; a strategy reads external information as
    :class:`~alphalab.alt_data.observation.ExternalObservation`. This lifts one
    into the other without re-ingesting: each release becomes an observation
    of ``metadata.indicator_id`` -- lowercased, the observation vocabulary's
    spelling -- about ``metadata.country``, in
    ``metadata.units``, observed at its reference period and available at its
    release date, with the period named by its reference instant and the vintage
    numbered by release order -- the first release of a period is revision 0, the
    next 1, and so on. The consensus estimate does not travel: a surprise is a
    second series, which the caller derives with :func:`alphalab.macro.surprise`.

    Raises:
        DataValidationError: If a release belongs to another indicator, if two
            releases of one period share a release date, or if the
            ``is_revision`` flags contradict the release order -- a period's
            first release marked a revision, or a later one not.
        AltDataInputError: If the indicator id, lowercased, or the country is
            not a label the observation vocabulary accepts.
    """

    by_period: dict[float, list[IndicatorObservation]] = {}
    for release in releases:
        if release.indicator_id != metadata.indicator_id:
            raise DataValidationError(
                f"A release of {release.indicator_id!r} is not one of {metadata.indicator_id!r}."
            )
        by_period.setdefault(release.reference_period, []).append(release)
    records: list[ExternalObservation] = []
    for period, vintages in sorted(by_period.items()):
        ordered = sorted(vintages, key=lambda release: release.release_date)
        for revision, release in enumerate(ordered):
            if revision and release.release_date == ordered[revision - 1].release_date:
                raise DataValidationError(
                    f"{metadata.indicator_id} for {period!r} has two releases at "
                    f"{release.release_date!r}; which one revises the other is undefined."
                )
            if release.is_revision != (revision > 0):
                raise DataValidationError(
                    f"{metadata.indicator_id} for {period!r}: the release at "
                    f"{release.release_date!r} is release {revision} of its period and is "
                    f"marked is_revision={release.is_revision}."
                )
            records.append(
                ExternalObservation(
                    category="economic",
                    subject=metadata.country,
                    metric=metadata.indicator_id.lower(),
                    value=release.value,
                    unit=metadata.units,
                    stamp=PointInTimeStamp.declared(period, release.release_date),
                    source=source,
                    period=ReferencePeriod(period, period, f"{metadata.indicator_id}@{period!r}"),
                    revision=revision,
                )
            )
    if not records:
        raise DataValidationError(f"No release of {metadata.indicator_id} was given.")
    return build_observation_set(name or metadata.indicator_id, records, source)


def bond_schedule(
    bond: Bond,
    instrument: InstrumentRecord,
    at: Callable[[date], float],
    *,
    redemption_price: Decimal,
) -> RunSchedule:
    """A bond's coupons and its redemption, as the inputs a run applies (v4.1.1, FUT-010).

    Each coupon of :func:`alphalab.macro.bond.cash_flows` becomes a
    :class:`~alphalab.backtesting.schedule.ScheduledDistribution` of
    ``bond.coupon_amount`` per unit held -- the bond's face is one unit's face --
    entitling whoever holds at ``at(payment_date)``; the principal is repaid by
    a :class:`~alphalab.backtesting.schedule.ScheduledSettlement` at
    ``at(maturity)``, closing every position at ``redemption_price`` -- the price
    par is quoted at under the instrument's multiplier (``100`` for a bond quoted
    per hundred of face whose multiplier is ``face / 100``). ``at`` says what
    instant a date's flow is fixed at; nothing here assumes a time of day.

    Accrued interest is not booked separately: a run trading the bond at full
    (dirty) prices carries the accrual in the price, and the coupon is then the
    cash the accrual became. Trading clean prices would leave the accrual out.

    Raises:
        DataValidationError: If ``instrument`` is not a bond, declares no last
            trading instant, or stops trading after maturity, or if its currency
            is not the bond's.
    """

    if instrument.asset_type is not AssetType.BOND:
        raise DataValidationError(f"{instrument.symbol} is a {instrument.asset_type.value}.")
    maturity = at(bond.maturity)
    if instrument.last_trade_at is None or instrument.last_trade_at > maturity:
        raise DataValidationError(
            f"{instrument.symbol} must stop trading by its maturity, {maturity!r}; it declares "
            f"{instrument.last_trade_at!r}."
        )
    if instrument.currency != bond.currency:
        raise DataValidationError(
            f"{instrument.symbol} trades in {instrument.currency} and the bond pays in "
            f"{bond.currency}."
        )
    coupons = tuple(
        ScheduledDistribution(
            instrument.asset_id,
            bond.coupon_amount,
            bond.currency,
            at(flow.payment_date),
            kind=CashFlowKind.INTEREST,
            reference=f"coupon {flow.payment_date.isoformat()}",
        )
        for flow in macro_cash_flows(bond)
        if bond.coupon_amount > 0
    )
    redemption = ScheduledSettlement(
        ContractSettlement(instrument.asset_id, redemption_price, "redemption"), maturity
    )
    return RunSchedule.of(distributions=coupons, settlements=(redemption,))


def ingest_observations(
    rows: Sequence[Mapping[str, object]],
    name: str,
    source: ObservationSource,
    columns: ObservationColumns,
    reading: TimestampReading,
) -> PointInTimeIngestion[ExternalObservation]:
    """Read rows of external observations into a versioned, point-in-time set.

    Every row either becomes an
    :class:`~alphalab.alt_data.observation.ExternalObservation` or is returned
    as a :class:`~alphalab.data.validation.RowRejection` with its line and its
    reason. Nothing is filled: a missing value is a rejection, and a missing
    availability instant under :class:`AvailabilityFromColumn` is an ``UNKNOWN``
    stamp.

    Raises:
        DataValidationError: If the availability rule is malformed, or no row
            became a record.
        AltDataInputError: If two rows claim different values for one revision
            of one figure -- a contradiction in the source that dropping either
            row would resolve arbitrarily.
    """

    _check_availability(columns.availability)
    ingested = source.retrieved_at if columns.ingested_at_retrieval else None

    def build(row: Mapping[str, object]) -> ExternalObservation:
        observed = _instant(row, columns.observed_at, reading)
        period = None
        if columns.period is not None:
            start_column, end_column, label_column = columns.period
            period = ReferencePeriod(
                _instant(row, start_column, reading),
                _instant(row, end_column, reading),
                _required(row, label_column),
            )
        return ExternalObservation(
            category=columns.category,
            subject=_required(row, columns.subject),
            metric=_required(row, columns.metric),
            value=_decimal(_required(row, columns.value), columns.value),
            unit=columns.unit,
            stamp=_stamp(
                row,
                observed,
                columns.availability,
                reading,
                _optional_instant(row, columns.effective_at, reading),
                ingested,
            ),
            source=source,
            period=period,
            revision=_integer(row, columns.revision),
        )

    return _ingest(rows, name, source, build)


def ingest_events(
    rows: Sequence[Mapping[str, object]],
    name: str,
    source: ObservationSource,
    columns: EventColumns,
    reading: TimestampReading,
) -> PointInTimeIngestion[InformationEvent]:
    """Read rows of information events into a versioned, point-in-time set.

    Raises:
        DataValidationError: If the availability rule is malformed, or no row
            became a record.
    """

    _check_availability(columns.availability)
    ingested = source.retrieved_at if columns.ingested_at_retrieval else None

    def build(row: Mapping[str, object]) -> InformationEvent:
        observed = _instant(row, columns.observed_at, reading)
        measurements = {
            column: _decimal(text, column)
            for column in columns.measurements
            if (text := _cell(row, column)) is not None
        }
        attributes = {
            column: text
            for column in columns.attributes
            if (text := _cell(row, column)) is not None
        }
        return InformationEvent(
            event_type=_required(row, columns.event_type),
            subject=_required(row, columns.subject),
            stamp=_stamp(
                row,
                observed,
                columns.availability,
                reading,
                _optional_instant(row, columns.effective_at, reading),
                ingested,
            ),
            source=source,
            measurements=measurements,
            attributes=attributes,
            revision=_integer(row, columns.revision),
        )

    return _ingest(rows, name, source, build)


def ingest_fundamentals(
    rows: Sequence[Mapping[str, object]],
    name: str,
    source: ObservationSource,
    columns: FundamentalColumns,
    reading: TimestampReading,
) -> PointInTimeIngestion[FundamentalObservation]:
    """Read rows of statement figures into a versioned, point-in-time set.

    Each row's observation instant is its period's end, and its availability
    is never before its publication -- a row claiming otherwise is rejected as
    an inconsistent record rather than trusted.

    Raises:
        DataValidationError: If the availability rule is malformed, or no row
            became a record.
    """

    _check_availability(columns.availability)
    ingested = source.retrieved_at if columns.ingested_at_retrieval else None

    def build(row: Mapping[str, object]) -> FundamentalObservation:
        statement_name = _required(row, columns.statement)
        try:
            statement = StatementType[statement_name]
        except KeyError as error:
            raise _RowRefused(
                FindingKind.INCONSISTENT_RECORD,
                columns.statement,
                f"{statement_name!r} is not one of {[member.name for member in StatementType]}",
            ) from error
        quarter_text = _cell(row, columns.fiscal_quarter)
        period = FiscalPeriod(
            fiscal_year=_integer(row, columns.fiscal_year),
            fiscal_quarter=None if quarter_text is None else _integer(row, columns.fiscal_quarter),
            start=_instant(row, columns.period_start, reading),
            end=_instant(row, columns.period_end, reading),
        )
        return FundamentalObservation(
            subject=_required(row, columns.subject),
            statement=statement,
            line_item=_required(row, columns.line_item),
            fiscal_period=period,
            value=_decimal(_required(row, columns.value), columns.value),
            unit=_required(row, columns.unit),
            published_at=_instant(row, columns.published_at, reading),
            stamp=_stamp(row, period.end, columns.availability, reading, None, ingested),
            source=source,
            revision=_integer(row, columns.revision),
        )

    return _ingest(rows, name, source, build)


class WireTimestamp(Enum):
    """What the single timestamp of a wire record means.

    A :class:`~alphalab.data.feed.FundamentalRecord`,
    :class:`~alphalab.data.feed.EconomicEvent` or
    :class:`~alphalab.data.feed.AlternativeDataRecord` carries one timestamp,
    and nothing in the record says whether it is when the figure was
    *published* or the period it *describes*. The caller declares which; it is
    not guessed.
    """

    #: The timestamp is when the record became available. It is also taken as
    #: the observation instant, since the record states no earlier one.
    AVAILABILITY = auto()

    #: The timestamp is the observation instant only -- a period end, a
    #: reference date. Availability is ``UNKNOWN`` and the lifted record is never
    #: visible to research: the limitation stated, not assumed away.
    OBSERVATION = auto()


def lift_wire_records(
    records: Sequence[CanonicalRecord],
    name: str,
    source: ObservationSource,
    meaning: WireTimestamp,
    unit: str,
) -> ObservationSet[ExternalObservation]:
    """Lift single-timestamp wire records into a point-in-time observation set.

    Fundamental records become ``fundamental`` observations of their metric,
    economic events ``economic`` observations of their actual print, and
    alternative-data records ``sentiment`` observations of their score. Under
    :attr:`WireTimestamp.OBSERVATION` every lifted record is ``UNKNOWN`` -- the
    honest reading of a record that says what period it describes and not when
    anyone knew it. A metric or event name is used as given: one that is not a
    dotted lowercase identifier is refused rather than rewritten, because a
    rewritten name is a silent change to the data.

    Raises:
        DataValidationError: If ``records`` is empty or holds a record type that
            carries no external observation -- a bar, a quote, a split.
        AltDataInputError: If a name is not an identifier or a value is not
            finite.
    """

    if not records:
        raise DataValidationError("There are no wire records to lift.")
    lifted: list[ExternalObservation] = []
    for record in records:
        if isinstance(record, FundamentalRecord):
            category, metric, value = "fundamental", record.metric_name, record.metric_value
        elif isinstance(record, EconomicEvent):
            category, metric, value = "economic", record.event_name, record.actual
        elif isinstance(record, AlternativeDataRecord):
            category, metric, value = "sentiment", "sentiment_score", record.sentiment_score
        else:
            raise DataValidationError(
                f"A {type(record).__name__} carries no external observation to lift."
            )
        stamp = (
            PointInTimeStamp.declared(record.timestamp, record.timestamp)
            if meaning is WireTimestamp.AVAILABILITY
            else PointInTimeStamp.unknown(record.timestamp)
        )
        lifted.append(
            ExternalObservation(
                category=category,
                subject=record.symbol,
                metric=metric,
                value=Decimal(repr(value)),
                unit=unit,
                stamp=stamp,
                source=source,
                period=None,
                revision=0,
            )
        )
    return build_observation_set(name, lifted, source)


# --------------------------------------------------------------------------- #
# Classifications from the instrument registry (v3.8)
# --------------------------------------------------------------------------- #


def sector_classification(
    registry: InstrumentRegistry, asset_ids: Sequence[str], as_of: float | None
) -> Classification:
    """The registry's sector for every one of ``asset_ids``, as a classification.

    Args:
        registry: The canonical instrument registry.
        asset_ids: The instruments to classify.
        as_of: The instant the classification is read at, through
            :func:`~alphalab.instrument.registry.sector_as_of` -- a historical
            question answered from the append-only classification history; or
            ``None`` to read the label currently on each record.

    The classification's source names the registry and every distinct source
    recorded in the histories read, so a sector a vendor supplied and one an
    operator corrected are both traceable from the result.

    Raises:
        AlphaLabValidationError: If ``asset_ids`` is empty, or an instrument has
            no sector at that instant -- it is refused by name, never put in a
            default bucket.
        InstrumentInputError: If an asset id is not registered.
    """

    if not asset_ids:
        raise AlphaLabValidationError(
            "A sector classification of no instrument classifies nothing."
        )
    labels: dict[str, str] = {}
    unclassified: list[str] = []
    sources: set[str] = set()
    for asset_id in sorted(set(asset_ids)):
        record = get_instrument(registry, asset_id)
        sector = record.sector if as_of is None else sector_as_of(registry, asset_id, as_of)
        if sector is None:
            unclassified.append(asset_id)
            continue
        labels[asset_id] = sector
        history = classification_history(registry, asset_id)
        sources.update(history.sources if history else ("declared on the instrument record",))
    if unclassified:
        instant = "now" if as_of is None else f"at {as_of!r}"
        raise AlphaLabValidationError(
            f"{unclassified} have no sector {instant} in the instrument registry. Classify them "
            "(alphalab.instrument.registry.classify_instrument, with a source); an unclassified "
            "instrument is not assigned a default sector."
        )
    return Classification(
        dimension="sector",
        labels=labels,
        source=f"instrument registry (sources: {', '.join(sorted(sources))})",
        as_of=as_of,
    )


def currency_classification(
    registry: InstrumentRegistry, asset_ids: Sequence[str]
) -> Classification:
    """Each instrument's trading currency, from its registered record, as a classification.

    ``InstrumentRecord.currency`` is part of the instrument's identity, so it
    has no history and no instant.

    Raises:
        AlphaLabValidationError: If ``asset_ids`` is empty.
        InstrumentInputError: If an asset id is not registered.
    """

    if not asset_ids:
        raise AlphaLabValidationError(
            "A currency classification of no instrument classifies nothing."
        )
    return Classification(
        dimension="currency",
        labels={
            asset_id: get_instrument(registry, asset_id).currency
            for asset_id in sorted(set(asset_ids))
        },
        source="instrument registry: InstrumentRecord.currency",
        as_of=None,
    )
