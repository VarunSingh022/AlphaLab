"""Complete, restorable snapshots of an :class:`~alphalab.instrument.registry.InstrumentRegistry`.

ADR-0027 listed "persisting the ``InstrumentRegistry``" as an explicit non-goal,
and the reasoning was sound for what the registry then held: it was
*configuration*, every field of it re-derivable from the operator's own
declarations, so a snapshot would have been a second copy of a file they
already had. ``ConfigRecord.instruments_type`` records the type and
``restore`` asks the caller for the object back, exactly as it does for
``sizing_model`` and ``simulator``.

**v2.15 changes the premise, and only the premise.** The registry now also
holds :class:`~alphalab.instrument.classification.ClassificationHistory` -- who
classified each instrument, from what source, and as of when. That is *not*
re-derivable from a declaration file: it is the record of a sequence of acts,
and re-running the declarations would produce a history with one entry where the
real one has four. A registry that cannot be written down loses it on exit, and
an audit trail that does not survive the process is not an audit trail.

So this module exists for the history, and carries the identity and metadata
along because a history keyed by ``asset_id`` is unreadable without the
instruments it refers to.

What has *not* changed
----------------------
* The registry is still configuration, and ``restore`` of a **run** still asks
  the caller to supply one rather than rebuilding it from run state. ADR-0027
  decision 5's "``restore`` does not check that a supplied registry classifies
  instruments the way the captured run did, and must not" is untouched.
* A run's own attribution is still frozen onto
  :class:`~alphalab.analytics.attribution.TradeRecord` at fill time. Nothing
  here is read to resolve a historical sector for a finished run, and a
  reclassification still cannot rewrite one.
* ``asset_id`` is still derived, never stored as an input: :func:`restore`
  rebuilds each record from its declaration and the identifier falls out of it.
  A snapshot that carried an ``asset_id`` and set it would let an edited file
  assert an identity the fields do not support.

Every alias survives (v3.11)
----------------------------
Until v3.10 the snapshot carried each record's *declared* aliases and rebuilt
the provider index from them, so an alias added afterwards with
:func:`~alphalab.instrument.registry.register_alias` was silently dropped by a
round trip: the restored registry no longer resolved it, and
``restore(capture(registry)) == registry`` was false for any registry that had
used the function. Schema 2 carries those too -- ``later_aliases`` and
``later_dated_aliases`` beside the declaration -- and the dated aliases of
v3.11 (ledger DAT-004). A schema-1 payload is read with none of either: it
recorded none, and an alias it lost cannot be recovered from it.

Round trip
----------
``restore(capture(registry)) == registry``, the one contract every snapshot
module in AlphaLab holds. Across JSON, decode with
:func:`~alphalab.persistence.serializer.deserialize` and pass the result through
:func:`from_primitives`::

    payload = serialize(capture(registry))
    assert restore(from_primitives(deserialize(payload))) == registry
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any, Final

from alphalab.common.description import describe, type_named
from alphalab.common.instant import holds_whole_nanoseconds, restated
from alphalab.common.persistent_map import PersistentMap
from alphalab.conventions.contract_value import SuppliedContractValue
from alphalab.conventions.economics import economics_from_primitives, states_v45_economics
from alphalab.conventions.exceptions import ConventionError, ConventionInputError
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.conventions.tick import TickSchedule, tick_from_primitives, tick_to_primitives
from alphalab.core.enums import AssetType
from alphalab.instrument.borrow import BorrowTerms, borrow_from_primitives, borrow_to_primitives
from alphalab.instrument.classification import (
    SECTOR,
    ClassificationHistory,
    DimensionClassification,
    DimensionHistory,
    SectorClassification,
    normalize_dimension,
)
from alphalab.instrument.controls import (
    TradingControls,
    controls_from_primitives,
    controls_to_primitives,
    states_v45_controls,
)
from alphalab.instrument.conversion import (
    ConversionTerms,
    conversion_from_primitives,
    conversion_to_primitives,
)
from alphalab.instrument.economics import InstrumentEconomics
from alphalab.instrument.exceptions import InstrumentInputError, InstrumentRegistrationError
from alphalab.instrument.margin import (
    MarginModel,
    MarginTerms,
    SuppliedMarginModel,
    margin_from_primitives,
    margin_model_from_primitives,
    margin_model_to_primitives,
    margin_to_primitives,
    states_own_margin,
    states_v45_margin,
)
from alphalab.instrument.membership import (
    HistoricalUniverse,
    universe_from_primitives,
    universe_to_primitives,
)
from alphalab.instrument.record import DatedAlias, InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    register_alias,
    register_dated_alias,
    register_instrument,
)
from alphalab.instrument.revision import (
    TermsRevision,
    revisions_from_primitives,
    revisions_to_primitives,
)
from alphalab.instrument.terms import (
    ContractTerms,
    states_v45_terms,
    terms_from_primitives,
    terms_to_primitives,
)
from alphalab.persistence.decode import (
    as_instant,
    as_int,
    as_mapping,
    as_optional_str,
    as_sequence,
    as_str,
    as_str_mapping,
    as_value_enum,
    require,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import serialize
from alphalab.persistence.upgrade import SchemaHistory, SchemaStep, require_written_version
from alphalab.rates.terms import states_v44_terms

__all__ = [
    "INSTRUMENT_SCHEMA_HISTORY",
    "INSTRUMENT_SNAPSHOT_SCHEMA",
    "ClassificationRecord",
    "DatedAliasRecord",
    "InstrumentRegistryRecord",
    "InstrumentRegistrySnapshot",
    "capture",
    "from_primitives",
    "registry_digest",
    "restore",
]

#: Schema version this module reads and writes. See ADR-0023.
#:
#: A module-local literal rather than ``DEFAULT_SCHEMA_VERSION``, for the reason
#: v2.6 gave for the portfolio and v2.9 for the pipeline: that constant also
#: versions ``BaseEvent``, so bumping it would version every
#: event in the system as a side effect of one subsystem's change.
#:
#: New in v2.15 at version 1. Version 2 (v3.11) carries dated aliases, the
#: aliases registered after a record's declaration, and each instrument's
#: economics (ledger ACC-005); see the module docstring. Version 3 (v3.12)
#: carries each instrument's classifications along every dimension but sector
#: (ledger OFE-001); the index of each dimension's buckets is rebuilt, not
#: carried. Version 4 (v4.1.1) carries each instrument's last trading instant
#: (ledger FUT-012) and its contract terms (FUT-013); every earlier record
#: declared neither. Version 5 (v4.4, ADR-0080, ADR-0090) carries terms whose
#: legs pay on another day than their periods' ends, compound or average an
#: overnight rate, or state a term index's own dates, and a linker's rounded
#: index (ADR-0091). It is written only for a registry that holds such terms:
#: every other is written at version 4, byte for byte as v4.3 wrote it
#: (:data:`_BEFORE_OVERNIGHT`), so a reader that knows none of these
#: conventions refuses the terms it would misread. Version 5 may also state an
#: instant as a count of whole nanoseconds (ADR-0092), and is written for a
#: registry that holds one. Version 6 (v4.5) carries what v4.5 lets a record or
#: its venue's controls state -- a contract's value that is no multiple of its
#: price, and what :func:`_states_v45` lists -- and is written only for a registry
#: that states some of it: an earlier build would read the rest and trade by it.
INSTRUMENT_SNAPSHOT_SCHEMA: Final = 6

#: The version a registry is written at that needs nothing version 6 carries and
#: something version 5 does.
_OVERNIGHT: Final = 5

#: The version a registry is written at that needs nothing version 5 carries:
#: one state, one payload.
_BEFORE_OVERNIGHT: Final = 4

_SUBSYSTEM: Final = "instrument"


@dataclass(frozen=True, slots=True)
class ClassificationRecord:
    """One classification act, as a snapshot carries it.

    A separate type from
    :class:`~alphalab.instrument.classification.SectorClassification` for the
    reason every snapshot module keeps one: the domain value validates on
    construction, and a decoder needs to report *which field of which entry* was
    wrong before that validation runs.
    """

    sector: str | None
    source: str
    as_of: float | None


@dataclass(frozen=True, slots=True)
class DimensionRecord:
    """One classification act along a named dimension, as a snapshot carries it."""

    label: str | None
    source: str
    as_of: float | None


@dataclass(frozen=True, slots=True)
class DatedAliasRecord:
    """One dated alias, as a snapshot carries it."""

    provider: str
    symbol: str
    valid_from: float | None
    valid_to: float | None


@dataclass(frozen=True, slots=True)
class InstrumentRegistryRecord:
    """One declared instrument, as a snapshot carries it.

    ``asset_id`` is deliberately **absent**. It is derived from the four
    identity fields, and storing it would let an edited snapshot claim an
    identity its own declaration does not produce -- the thing
    :class:`~alphalab.instrument.record.InstrumentRecord` refuses by making
    ``asset_id`` non-constructible.
    """

    symbol: str
    asset_type: AssetType
    exchange: str
    currency: str
    sector: str | None
    aliases: Mapping[str, str]
    classifications: tuple[ClassificationRecord, ...]
    dated_aliases: tuple[DatedAliasRecord, ...] = ()
    later_aliases: tuple[tuple[str, str], ...] = ()
    later_dated_aliases: tuple[DatedAliasRecord, ...] = ()
    economics: InstrumentEconomics | None = None
    #: Dimension -> every classification along it, oldest first; sorted by
    #: dimension so a payload does not depend on the order they were declared in.
    dimensions: Mapping[str, tuple[DimensionRecord, ...]] = field(default_factory=dict)
    last_trade_at: float | None = None
    #: The contract's terms as :func:`~alphalab.instrument.terms.terms_to_primitives`
    #: writes them, or ``None``.
    terms: Mapping[str, Any] | None = None
    #: The instrument's settlement rule -- its basis by name and its offset -- or
    #: ``None`` (v4.2.0, ledger FUT-015).
    settlement: Mapping[str, Any] | None = None
    #: The instrument's margin terms, as
    #: :func:`~alphalab.instrument.margin.margin_to_primitives` writes them, or
    #: ``None`` (v4.2.0, ledger FUT-017).
    margin: Mapping[str, Any] | None = None
    #: The instrument's borrow terms, as
    #: :func:`~alphalab.instrument.borrow.borrow_to_primitives` writes them, or
    #: ``None`` (v4.2.0, ledger FUT-018).
    borrow: Mapping[str, Any] | None = None
    #: The venue's price grid, as
    #: :func:`~alphalab.conventions.tick.tick_to_primitives` writes it, or
    #: ``None`` (v4.2.0).
    tick: Mapping[str, Any] | None = None
    #: When what was bought may be sold, as ``settlement`` is written, or ``None`` (v4.5,
    #: ADR-0105). Written only when stated.
    resale: Mapping[str, Any] | None = None
    #: What its terms became and when, as
    #: :func:`~alphalab.instrument.revision.revisions_to_primitives` writes them (v4.5,
    #: ADR-0107). Written only when there are any.
    revisions: tuple[Mapping[str, Any], ...] = ()
    #: What a holder may convert it into, as
    #: :func:`~alphalab.instrument.conversion.conversion_to_primitives` writes it (v4.5,
    #: ADR-0111). Written only when stated.
    conversion: Mapping[str, Any] | None = None

    def __serializable__(self) -> dict[str, Any]:
        """Every field, and what v4.5 added only where it is stated."""

        stored = {item.name: getattr(self, item.name) for item in fields(self)}
        if self.resale is None:
            del stored["resale"]
        if not self.revisions:
            del stored["revisions"]
        if self.conversion is None:
            del stored["conversion"]
        return stored


@dataclass(frozen=True, slots=True)
class InstrumentRegistrySnapshot:
    """Complete, JSON-serializable projection of an :class:`InstrumentRegistry`.

    ``by_provider`` is **not** carried: it is an index over the aliases each
    record declares, and :func:`restore` rebuilds it by re-registering them --
    the same choice :mod:`alphalab.oms.snapshot` makes for the order book's
    asset and strategy indices. One fact, one home; an index written alongside
    the thing it indexes is a second copy to keep true.
    """

    instruments: tuple[InstrumentRegistryRecord, ...]
    schema_version: int = _BEFORE_OVERNIGHT
    #: The account's margin model, as
    #: :func:`~alphalab.instrument.margin.margin_model_to_primitives` writes it,
    #: or ``None`` (v4.2.0, ledger FUT-019).
    margin_model: Mapping[str, Any] | None = None
    #: The venues' price bands and halts, as
    #: :func:`~alphalab.instrument.controls.controls_to_primitives` writes them,
    #: or ``None`` (v4.2.0, ledger FUT-020).
    controls: Mapping[str, Any] | None = None
    #: Each historical universe, by name, as
    #: :func:`~alphalab.instrument.membership.universe_to_primitives` writes it
    #: (v4.3, ADR-0059). Written only when there is one.
    universes: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def __serializable__(self) -> dict[str, Any]:
        """Every field, and ``universes`` only when a universe is carried.

        A registry without one is written, and so digested, exactly as v4.2.1
        wrote it (ADR-0059).
        """

        stored = {item.name: getattr(self, item.name) for item in fields(self)}
        if not self.universes:
            del stored["universes"]
        return stored


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------


def _dated_record(alias: DatedAlias) -> DatedAliasRecord:
    return DatedAliasRecord(alias.provider, alias.symbol, alias.valid_from, alias.valid_to)


def _rule_written(rule: SettlementRule | None) -> dict[str, Any] | None:
    if rule is None:
        return None
    return {"basis": rule.basis.name, "offset_days": rule.offset_days}


def _states_v45(record: InstrumentRecord | InstrumentRegistryRecord) -> bool:
    """Whether ``record`` states something v4.5 added, which only version 6 carries."""

    return (
        record.asset_type is AssetType.COMMODITY
        or states_v45_economics(record.economics)
        or record.resale is not None
        or bool(record.revisions)
        or record.conversion is not None
        or states_v45_terms(record.terms)
        or states_v45_margin(record.margin)
    )


def _written_at(*, extended: bool, late: bool, counted: bool) -> int:
    """The version a registry is written at: the oldest that carries all it states."""

    if extended:
        return INSTRUMENT_SNAPSHOT_SCHEMA
    return _OVERNIGHT if late or counted else _BEFORE_OVERNIGHT


def capture(registry: InstrumentRegistry) -> InstrumentRegistrySnapshot:
    """Project ``registry`` onto a snapshot that serializes deterministically.

    Instruments are captured in registration order, which
    :class:`~alphalab.common.persistent_map.PersistentMap` preserves, so two
    captures of one registry produce identical payloads. An alias the provider
    index holds that the record did not declare is captured as a later alias,
    sorted, so the order in which later aliases were added does not change the
    payload. A registry whose terms are those of an instant is captured as it was
    declared, with all of them (ADR-0107).
    """

    registry = registry.declared
    static: dict[str, list[tuple[str, str]]] = {}
    for provider, symbols in registry.by_provider.items():
        for symbol, asset_id in symbols.items():
            static.setdefault(asset_id, []).append((provider, symbol))
    dated: dict[str, list[DatedAlias]] = {}
    for symbols_by_provider in registry.dated.values():
        for windows in symbols_by_provider.values():
            for alias, asset_id in windows:
                dated.setdefault(asset_id, []).append(alias)

    entries = []
    for asset_id, record in registry.instruments.items():
        declared = set(record.aliases.items())
        later = sorted(pair for pair in static.get(asset_id, ()) if pair not in declared)
        later_dated = sorted(
            (alias for alias in dated.get(asset_id, ()) if alias not in record.dated_aliases),
            key=lambda alias: (
                alias.provider,
                alias.symbol,
                -math.inf if alias.valid_from is None else alias.valid_from,
            ),
        )
        entries.append(
            InstrumentRegistryRecord(
                symbol=record.symbol,
                asset_type=record.asset_type,
                exchange=record.exchange,
                currency=record.currency,
                sector=record.sector,
                aliases=dict(record.aliases),
                classifications=tuple(
                    ClassificationRecord(entry.sector, entry.source, entry.as_of)
                    for entry in registry.classifications.get(asset_id, ClassificationHistory())
                ),
                dated_aliases=tuple(_dated_record(alias) for alias in record.dated_aliases),
                later_aliases=tuple(later),
                later_dated_aliases=tuple(_dated_record(alias) for alias in later_dated),
                economics=record.economics,
                dimensions={
                    dimension: tuple(
                        DimensionRecord(entry.label, entry.source, entry.as_of)
                        for entry in histories[asset_id]
                    )
                    for dimension, histories in sorted(registry.dimensions.items())
                    if asset_id in histories
                },
                last_trade_at=record.last_trade_at,
                terms=terms_to_primitives(record.terms),
                margin=margin_to_primitives(record.margin),
                borrow=borrow_to_primitives(record.borrow),
                tick=tick_to_primitives(record.tick),
                settlement=_rule_written(record.settlement),
                resale=_rule_written(record.resale),
                revisions=tuple(revisions_to_primitives(record.revisions)),
                conversion=conversion_to_primitives(record.conversion),
            )
        )
    late = any(states_v44_terms(record.terms) for record in registry.instruments.values())
    # Asked of the registry's own values: a snapshot holds them as they are written.
    counted = holds_whole_nanoseconds(
        (
            registry.instruments,
            registry.classifications,
            registry.dated,
            registry.dimensions,
            registry.margin_model,
            registry.controls,
            registry.universes,
        )
    )
    return InstrumentRegistrySnapshot(
        instruments=tuple(entries),
        schema_version=_written_at(
            extended=any(map(_states_v45, registry.instruments.values()))
            or states_v45_controls(registry.controls)
            or states_own_margin(registry.margin_model),
            late=late,
            counted=counted,
        ),
        margin_model=margin_model_to_primitives(registry.margin_model),
        controls=controls_to_primitives(registry.controls),
        universes={
            name: universe_to_primitives(universe)
            for name, universe in sorted(registry.universes.items())
        },
    )


def registry_digest(registry: InstrumentRegistry) -> str:
    """SHA-256 of ``registry`` as its snapshot writes it: the identity of its terms (FUT-041).

    Every term a run's results can turn on is in the snapshot -- records and
    their economics, contract, settlement, margin, borrow and tick terms,
    classifications and aliases, the margin model and its surfaces, the venues'
    controls -- and nothing that is not: two registries holding the same terms
    have one digest however they were built. It is what
    ``manifest_for_run(instruments=True)`` records (REP-006) and what a paused
    replay or a live run's payload records, so a registry supplied back is held
    to its terms, not its type. Apart from any run's ``result_id``, which it
    never enters.
    """

    return hashlib.sha256(serialize(capture(registry)).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


def _dated(record: DatedAliasRecord) -> DatedAlias:
    return DatedAlias(record.provider, record.symbol, record.valid_from, record.valid_to)


def _again[T](
    stood_for: SuppliedContractValue | SuppliedMarginModel, supplied: Sequence[T], where: str
) -> T:
    """The object ``stood_for`` stands for, among those ``supplied`` again.

    Raises:
        StateDecodeError: If none is of its type and says the same of itself.
    """

    for each in supplied:
        if stood_for.is_of(each):  # type: ignore[arg-type]
            return each
    alike = [describe(each) for each in supplied if type_named(each) == stood_for.type]
    given = f"{alike[0]} was supplied" if alike else "none was supplied"
    raise StateDecodeError(
        f"{where} was written as the caller's own {stood_for.type}, "
        f"{stood_for.description}, and {given}: supply the object it was."
    )


def _model_again(model: MarginModel | None, supplied: Sequence[object]) -> MarginModel | None:
    """``model``, or the one of the caller's own it stands for, as it was supplied again."""

    if not isinstance(model, SuppliedMarginModel):
        return model
    found: MarginModel = _again(model, supplied, "margin_model")  # type: ignore[assignment]
    return found


def _economics_again(
    economics: InstrumentEconomics | None, supplied: Sequence[object], where: str
) -> InstrumentEconomics | None:
    """``economics``, with a contract value of the caller's own as it was supplied again."""

    if economics is None or not isinstance(economics.value, SuppliedContractValue):
        return economics
    value = _again(economics.value, supplied, f"{where}.economics.value")
    return replace(economics, value=value)  # type: ignore[arg-type]


def restore(
    snapshot: InstrumentRegistrySnapshot, *, supplied: Iterable[object] = ()
) -> InstrumentRegistry:
    """Rebuild the registry a snapshot describes.

    ``supplied`` are the objects of the caller's own the registry held, a margin model or a
    contract value, which a payload names and cannot carry (v4.5, ADR-0129). Each is held to
    its type and to what it said of itself. A run's own restore is supplied with its registry
    whole, and needs none of this.

    Each record is reconstructed from its declaration and registered, so every
    ``asset_id`` is re-derived rather than read -- a snapshot cannot assert an
    identity -- and every refusal registration applies is applied again. The
    later aliases are then registered, and the classification histories
    restored entry for entry.

    Raises:
        StateDecodeError: If two records in the snapshot derive the same
            ``asset_id``, or the aliases would point a provider symbol at two
            instruments at one instant. Both mean the payload describes a
            registry that could not have been built, and it is refused rather
            than half-applied. Or if an object of the caller's own is not supplied.
    """

    own = tuple(supplied)

    registry = InstrumentRegistry()
    classifications: dict[str, ClassificationHistory] = {}
    dimensions: dict[str, dict[str, DimensionHistory]] = {}
    records: list[tuple[InstrumentRegistryRecord, InstrumentRecord]] = []

    try:
        for entry in snapshot.instruments:
            record = InstrumentRecord(
                symbol=entry.symbol,
                asset_type=entry.asset_type,
                exchange=entry.exchange,
                currency=entry.currency,
                sector=entry.sector,
                aliases=dict(entry.aliases),
                dated_aliases=tuple(_dated(item) for item in entry.dated_aliases),
                economics=_economics_again(entry.economics, own, entry.symbol),
                last_trade_at=entry.last_trade_at,
                terms=_terms(entry.terms, f"{entry.symbol}.terms"),
                settlement=_settlement(entry.settlement, f"{entry.symbol}.settlement"),
                margin=_margin(entry.margin, f"{entry.symbol}.margin"),
                borrow=_borrow(entry.borrow, f"{entry.symbol}.borrow"),
                tick=_tick(entry.tick, f"{entry.symbol}.tick"),
                resale=_settlement(entry.resale, f"{entry.symbol}.resale"),
                revisions=_revisions(entry.revisions, f"{entry.symbol}.revisions"),
                conversion=_conversion(entry.conversion, f"{entry.symbol}.conversion"),
            )
            if record.asset_id in registry.instruments:
                raise StateDecodeError(
                    f"The instrument snapshot declares {entry.symbol} on {entry.exchange} "
                    f"in {entry.currency} twice: both derive asset_id "
                    f"'{record.asset_id}'. A registry cannot hold one identifier twice."
                )
            registry = register_instrument(registry, record)
            records.append((entry, record))
            if entry.classifications:
                classifications[record.asset_id] = ClassificationHistory(
                    tuple(
                        SectorClassification(item.sector, item.source, item.as_of)
                        for item in entry.classifications
                    )
                )
            for dimension, items in entry.dimensions.items():
                dimensions.setdefault(dimension, {})[record.asset_id] = DimensionHistory(
                    tuple(
                        DimensionClassification(item.label, item.source, item.as_of)
                        for item in items
                    )
                )
        for entry, record in records:
            for provider, symbol in entry.later_aliases:
                registry = register_alias(registry, record.asset_id, provider, symbol)
            for item in entry.later_dated_aliases:
                registry = register_dated_alias(registry, record.asset_id, _dated(item))
    except (InstrumentRegistrationError, InstrumentInputError) as error:
        raise StateDecodeError(
            f"The instrument snapshot describes a registry that could not have been built: {error}"
        ) from None

    # The members index is derived from the records and the histories, so it is
    # rebuilt here rather than read: one fact, one home.
    return InstrumentRegistry(
        instruments=registry.instruments,
        by_provider=registry.by_provider,
        classifications=PersistentMap(classifications),
        dated=registry.dated,
        dimensions=PersistentMap(
            {name: PersistentMap(histories) for name, histories in sorted(dimensions.items())}
        ),
        margin_model=_model_again(_margin_model(snapshot.margin_model), own),
        controls=_controls(snapshot.controls),
        universes=_universes(snapshot.universes, registry.instruments),
    )


def _universe(name: str, changes: Mapping[str, Any]) -> HistoricalUniverse:
    try:
        return universe_from_primitives(name, changes)
    except InstrumentInputError as error:
        raise StateDecodeError(f"universes.{name}: {error}") from None


def _universes(
    value: Mapping[str, Mapping[str, Any]], instruments: Mapping[str, Any]
) -> PersistentMap[str, HistoricalUniverse]:
    """The historical universes a snapshot carries, each held to the registry's instruments."""

    universes: dict[str, HistoricalUniverse] = {}
    for name, changes in sorted(value.items()):
        universe = _universe(name, changes)
        unknown = sorted(universe.assets - set(instruments))
        if unknown:
            raise StateDecodeError(
                f"universes.{name} names {', '.join(unknown)}, which the snapshot's registry "
                "does not hold."
            )
        universes[name] = universe
    return PersistentMap(universes)


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------


def _classification(value: Any, where: str) -> ClassificationRecord:
    """One classification entry from a JSON-decoded payload."""

    payload = as_mapping(value, where)
    raw_as_of = payload.get("as_of")
    return ClassificationRecord(
        sector=as_optional_str(payload.get("sector"), f"{where}.sector"),
        source=as_str(require(payload, "source"), f"{where}.source"),
        as_of=None if raw_as_of is None else as_instant(raw_as_of, f"{where}.as_of"),
    )


def _dimension(value: Any, where: str) -> DimensionRecord:
    payload = as_mapping(value, where)
    raw_as_of = require(payload, "as_of")
    return DimensionRecord(
        label=as_optional_str(require(payload, "label"), f"{where}.label"),
        source=as_str(require(payload, "source"), f"{where}.source"),
        as_of=None if raw_as_of is None else as_instant(raw_as_of, f"{where}.as_of"),
    )


def _dimensions(value: Any, where: str) -> dict[str, tuple[DimensionRecord, ...]]:
    declared: dict[str, tuple[DimensionRecord, ...]] = {}
    for name, items in as_mapping(value, where).items():
        try:
            dimension = normalize_dimension(name)
        except InstrumentInputError as exc:
            raise StateDecodeError(f"{where} names no dimension: {exc}") from exc
        if dimension != name or dimension == SECTOR:
            raise StateDecodeError(
                f"{where} holds {name!r}, which is not a dimension written as one is "
                "(the sector is carried as classifications)."
            )
        declared[name] = tuple(
            _dimension(item, f"{where}.{name}[{position}]")
            for position, item in enumerate(as_sequence(items, f"{where}.{name}"))
        )
    return declared


def _dated_alias(value: Any, where: str) -> DatedAliasRecord:
    payload = as_mapping(value, where)
    start = require(payload, "valid_from")
    end = require(payload, "valid_to")
    return DatedAliasRecord(
        provider=as_str(require(payload, "provider"), f"{where}.provider"),
        symbol=as_str(require(payload, "symbol"), f"{where}.symbol"),
        valid_from=None if start is None else as_instant(start, f"{where}.valid_from"),
        valid_to=None if end is None else as_instant(end, f"{where}.valid_to"),
    )


def _pair(value: Any, where: str) -> tuple[str, str]:
    items = as_sequence(value, where)
    if len(items) != 2:
        raise StateDecodeError(f"{where} is not a [provider, symbol] pair: {value!r}")
    return as_str(items[0], f"{where}[0]"), as_str(items[1], f"{where}[1]")


def _record(value: Any, index: int) -> InstrumentRegistryRecord:
    """One instrument entry from a JSON-decoded payload."""

    where = f"instruments[{index}]"
    payload = as_mapping(value, where)
    return InstrumentRegistryRecord(
        symbol=as_str(require(payload, "symbol"), f"{where}.symbol"),
        asset_type=as_value_enum(AssetType, require(payload, "asset_type"), f"{where}.asset_type"),
        exchange=as_str(require(payload, "exchange"), f"{where}.exchange"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        sector=as_optional_str(payload.get("sector"), f"{where}.sector"),
        aliases=as_str_mapping(payload.get("aliases", {}), f"{where}.aliases"),
        classifications=tuple(
            _classification(item, f"{where}.classifications[{position}]")
            for position, item in enumerate(
                as_sequence(payload.get("classifications", ()), f"{where}.classifications")
            )
        ),
        dated_aliases=tuple(
            _dated_alias(item, f"{where}.dated_aliases[{position}]")
            for position, item in enumerate(
                as_sequence(require(payload, "dated_aliases"), f"{where}.dated_aliases")
            )
        ),
        later_aliases=tuple(
            _pair(item, f"{where}.later_aliases[{position}]")
            for position, item in enumerate(
                as_sequence(require(payload, "later_aliases"), f"{where}.later_aliases")
            )
        ),
        later_dated_aliases=tuple(
            _dated_alias(item, f"{where}.later_dated_aliases[{position}]")
            for position, item in enumerate(
                as_sequence(require(payload, "later_dated_aliases"), f"{where}.later_dated_aliases")
            )
        ),
        economics=_economics(require(payload, "economics"), f"{where}.economics"),
        dimensions=_dimensions(require(payload, "dimensions"), f"{where}.dimensions"),
        last_trade_at=_optional_instant(
            require(payload, "last_trade_at"), f"{where}.last_trade_at"
        ),
        terms=_optional_mapping(require(payload, "terms"), f"{where}.terms"),
        # Written since v4.2.0; absent from the unreleased schema-4 payloads of
        # the candidate before it, which declared no settlement rule.
        settlement=_optional_mapping(payload.get("settlement"), f"{where}.settlement"),
        margin=_optional_mapping(payload.get("margin"), f"{where}.margin"),
        borrow=_optional_mapping(payload.get("borrow"), f"{where}.borrow"),
        tick=_optional_mapping(payload.get("tick"), f"{where}.tick"),
        resale=_optional_mapping(payload.get("resale"), f"{where}.resale"),
        revisions=tuple(
            as_mapping(entry, f"{where}.revisions[{number}]")
            for number, entry in enumerate(
                as_sequence(payload.get("revisions", ()), f"{where}.revisions")
            )
        ),
        conversion=_optional_mapping(payload.get("conversion"), f"{where}.conversion"),
    )


def _optional_mapping(value: Any, where: str) -> Mapping[str, Any] | None:
    return None if value is None else as_mapping(value, where)


def _revisions(value: Sequence[Mapping[str, Any]], where: str) -> tuple[TermsRevision, ...]:
    try:
        return revisions_from_primitives(value, where)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _conversion(value: Mapping[str, Any] | None, where: str) -> ConversionTerms | None:
    try:
        return conversion_from_primitives(value, where)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _controls(value: Mapping[str, Any] | None) -> TradingControls | None:
    try:
        return controls_from_primitives(value)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _margin_model(value: Mapping[str, Any] | None) -> MarginModel | None:
    try:
        return margin_model_from_primitives(value)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _tick(value: Mapping[str, Any] | None, where: str) -> TickSchedule | None:
    try:
        return tick_from_primitives(value, where)
    except ConventionInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _borrow(value: Mapping[str, Any] | None, where: str) -> BorrowTerms | None:
    try:
        return borrow_from_primitives(value, where)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _margin(value: Mapping[str, Any] | None, where: str) -> MarginTerms | None:
    try:
        return margin_from_primitives(value, where)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _settlement(value: Mapping[str, Any] | None, where: str) -> SettlementRule | None:
    if value is None:
        return None
    try:
        return SettlementRule(
            SettlementBasis[as_str(require(value, "basis"), f"{where}.basis")],
            as_int(require(value, "offset_days"), f"{where}.offset_days"),
        )
    except (KeyError, ConventionInputError) as exc:
        raise StateDecodeError(f"{where} is not a settlement rule: {exc}") from exc


def _terms(value: Mapping[str, Any] | None, where: str) -> ContractTerms | None:
    try:
        return terms_from_primitives(value, where)
    except InstrumentInputError as exc:
        raise StateDecodeError(str(exc)) from exc


def _optional_instant(value: Any, where: str) -> float | None:
    return None if value is None else as_instant(value, where)


def _economics(value: Any, where: str) -> InstrumentEconomics | None:
    if value is None:
        return None
    try:
        return economics_from_primitives(value, where)
    except ConventionError as exc:
        # An input refusal or a violation -- a lot that is not one, say -- both
        # say the payload holds no instrument's economics (V44-F09).
        raise StateDecodeError(f"{where} are not an instrument's economics: {exc}") from exc


#: How every instrument payload a release has written is read by this one. See
#: :mod:`alphalab.persistence.upgrade`.
def _v1_to_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-1 record declared no dated alias, no later alias and no economics.

    Each is what the payload says: v2.15 to v3.10 had no dated aliases, their
    writer did not record aliases registered after a declaration -- a registry
    that had used ``register_alias`` lost them when it was written, and no
    reading of the payload can bring them back -- and nothing declared an
    instrument's economics, so none is recorded rather than one assumed.
    """

    return {
        **payload,
        "instruments": [
            {
                **entry,
                "dated_aliases": [],
                "later_aliases": [],
                "later_dated_aliases": [],
                "economics": None,
            }
            for entry in payload["instruments"]
        ],
    }


def _v2_to_v3(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-2 instrument was classified along no dimension but sector.

    Nothing before v3.12 could classify along another (ledger OFE-001), so
    each record's dimensions are empty -- what the payload says.
    """

    return {
        **payload,
        "instruments": [{**entry, "dimensions": {}} for entry in payload["instruments"]],
    }


def _v3_to_v4(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-3 instrument declared no last trading instant and no contract terms.

    Nothing before v4.1.1 could declare either (ledgers FUT-012, FUT-013), so
    every record reads as one that does not expire -- what the payload says.
    """

    return {
        **payload,
        "instruments": [
            {
                **entry,
                "last_trade_at": None,
                "terms": None,
                "settlement": None,
                "margin": None,
                "borrow": None,
                "tick": None,
            }
            for entry in payload["instruments"]
        ],
    }


def _v4_to_v5(payload: dict[str, Any]) -> dict[str, Any]:
    """A registry of version 4 or 5 states nothing a later one added: none of it existed."""

    return dict(payload)


INSTRUMENT_SCHEMA_HISTORY = SchemaHistory(
    _SUBSYSTEM,
    INSTRUMENT_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 carries dated aliases, aliases registered after a declaration, and each "
            "instrument's economics",
            upgrade=_v1_to_v2,
            adds=(
                "instruments[].dated_aliases",
                "instruments[].later_aliases",
                "instruments[].later_dated_aliases",
                "instruments[].economics",
            ),
        ),
        SchemaStep(
            2,
            "version 3 carries each instrument's classifications along dimensions other "
            "than sector; no earlier registry had any",
            upgrade=_v2_to_v3,
            adds=("instruments[].dimensions",),
        ),
        SchemaStep(
            3,
            "version 4 carries each instrument's last trading instant and contract terms; "
            "no earlier registry declared either",
            upgrade=_v3_to_v4,
            adds=(
                "instruments[].last_trade_at",
                "instruments[].terms",
                "instruments[].settlement",
                "instruments[].margin",
                "instruments[].borrow",
                "instruments[].tick",
            ),
        ),
        SchemaStep(
            4,
            "version 5 carries terms whose legs pay late or on other calendars, compound or "
            "average an overnight rate, or state a term index's dates, a linker's rounded "
            "index, and an instant counted in whole nanoseconds; no earlier registry declared "
            "any, and version 4 is still written for one that declares none",
            upgrade=_v4_to_v5,
            in_place=False,
        ),
        SchemaStep(
            5,
            "version 6 carries what v4.5 lets an instrument and its venue state, such as a "
            "contract's value that is no multiple of its price; no earlier registry stated any, "
            "and an earlier version is still written for one that states none",
            upgrade=_v4_to_v5,
            in_place=False,
        ),
    ),
)


def from_primitives(payload: Mapping[str, Any]) -> InstrumentRegistrySnapshot:
    """Decode a JSON-decoded snapshot payload back into a typed snapshot.

    Raises:
        StateDecodeError: If the payload is not an object, declares no schema
            version or one this build does not read, is missing a field, or
            holds a value of the wrong type. The message names the field.
    """

    payload = as_mapping(payload, "instrument registry snapshot")
    payload, version = INSTRUMENT_SCHEMA_HISTORY.read(payload)

    records: Sequence[Any] = as_sequence(require(payload, "instruments"), "instruments")
    snapshot = InstrumentRegistrySnapshot(
        instruments=tuple(_record(item, index) for index, item in enumerate(records)),
        # Written since v4.2.0 (FUT-019); absent from every earlier payload.
        margin_model=_optional_mapping(payload.get("margin_model"), "margin_model"),
        # Written since v4.2.0 (FUT-020); absent from every earlier payload.
        controls=_optional_mapping(payload.get("controls"), "controls"),
        # Written since v4.3.0 (ADR-0059), and only when a universe is carried.
        universes=_universe_payloads(payload.get("universes")),
    )
    terms = [
        _terms(record.terms, f"instruments[{index}].terms")
        for index, record in enumerate(snapshot.instruments)
    ]
    late = any(map(states_v44_terms, terms))
    counted = holds_whole_nanoseconds((snapshot.instruments, terms, _instants_of(snapshot)))
    extended = any(map(_states_v45, snapshot.instruments)) or any(map(states_v45_terms, terms))
    extended = extended or states_v45_controls(_controls(snapshot.controls))
    written = _written_at(extended=extended, late=late, counted=counted)
    # One state has one payload: version 5 is written when, and only when, a
    # record's terms state a convention it carries (v4.4, ADR-0080) or an instant
    # the registry holds counts nanoseconds (ADR-0092), and version 6 when, and
    # only when, something v4.5 added is stated.
    require_written_version(
        "instrument registry",
        version,
        written,
        current=INSTRUMENT_SNAPSHOT_SCHEMA,
        earliest=_BEFORE_OVERNIGHT,
        counted=counted,
        subject=(
            "a registry stating something v4.5 added"
            if extended
            else f"a registry {'with' if late else 'without'} terms stating a convention v4.4 added"
        ),
        counts_from=_OVERNIGHT,
    )
    if restated():
        # Terms, controls and universes are held here as they were written, and
        # restated only as they are read: of a registry being migrated, the
        # snapshot is the one of what they read as.
        return capture(restore(snapshot))
    return replace(snapshot, schema_version=written)


def _instants_of(snapshot: InstrumentRegistrySnapshot) -> list[object]:
    """What a registry's payload holds as its own type writes it, and can hold an instant.

    Read back as what each is: text there is an instant only where its type has one.
    """

    return [
        *(
            _borrow(record.borrow, f"instruments[{index}].borrow")
            for index, record in enumerate(snapshot.instruments)
        ),
        *(
            _revisions(record.revisions, f"instruments[{index}].revisions")
            for index, record in enumerate(snapshot.instruments)
        ),
        *(
            _conversion(record.conversion, f"instruments[{index}].conversion")
            for index, record in enumerate(snapshot.instruments)
        ),
        _margin_model(snapshot.margin_model),
        _controls(snapshot.controls),
        *(_universe(name, record) for name, record in snapshot.universes.items()),
    ]


def _universe_payloads(value: Any) -> dict[str, Mapping[str, Any]]:
    if value is None:
        return {}
    universes = as_mapping(value, "universes")
    return {
        as_str(name, "universes"): as_mapping(record, f"universes.{name}")
        for name, record in universes.items()
    }
