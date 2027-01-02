"""AlphaLab instrument identity: what a provider symbol actually means.

This package owns one concept -- the canonical identity of a tradable
instrument -- and it exists because nothing did. Until v2.7 a provider symbol
became an ``asset_id`` verbatim, travelled the entire execution path, and was
refused by :class:`alphalab.core.Fill` at the last stage, so the documented
default configuration could not reach a fill at all. See ADR-0016.

A canonical ``asset_id`` is opaque, UUID-shaped, and *derived* rather than
minted::

    InstrumentRecord("AAPL", AssetType.EQUITY, "XNAS", "USD").asset_id
    # '2b670078-27a6-57c2-b359-4e64d8809ea2'

Deriving it with ``uuid5`` over a canonical key, instead of minting a ``uuid4``
at registration, is what lets two independently configured environments agree on
the identity of one instrument with no shared database. Registration is still
required: derivation alone would turn every typo into a new instrument.

Layering
--------
This package depends only on :mod:`alphalab.common` and
:mod:`alphalab.core.enums` / :mod:`alphalab.core.ids`. It imports no market,
strategy, execution, OMS or lifecycle module, and nothing in those layers is
imported in reverse -- :mod:`alphalab.market` depends on this package, not the
other way round.

One module is outside that statement and is deliberately not imported here:
:mod:`alphalab.instrument.snapshot` depends on the codec spine in
:mod:`alphalab.persistence`, exactly as every other subsystem's snapshot module
does. Keeping it out of this ``__init__`` means importing
``alphalab.instrument`` -- which :mod:`alphalab.market` does, on the hot
normalization path -- still pulls in nothing but ``common`` and ``core``. Import
it directly when you need it, the way ``alphalab.portfolio.snapshot`` and
``alphalab.allocation.snapshot`` are imported.

Classification
--------------
:func:`classify_instrument` declares what sector a registered instrument belongs
to, and is the only way ``InstrumentRecord.sector`` is written. It cannot change
an identity: ``sector`` is outside the canonical key by ADR-0016 N5, and the
signature exposes no identity field. Reclassifying is allowed and is O(1); what
a *run* recorded is frozen onto each ``TradeRecord.sector_id`` at fill time and
is never rewritten by a later classification. See ADR-0027.
:func:`classify_dimension` does the same along any other dimension the caller
names -- country, issuer, industry, rating -- with the same provenance, and the
registry indexes every dimension's buckets so a risk limit can bound one (v3.12,
ledger OFE-001).

Resolution is a pure lookup here. Refusing an unregistered ``(provider,
symbol)`` belongs to the wire boundary, which is why
:meth:`InstrumentRegistry.resolve` answers ``None`` and
:mod:`alphalab.market.normalization` raises
:class:`~alphalab.market.exceptions.InstrumentResolutionError`.

Strategies
----------
:mod:`alphalab.strategy` does not import this package, and
:class:`~alphalab.strategy.events.Intent` is unchanged and unvalidated. The
resolver is public so a strategy author *can* name the same instrument the
market data does; nothing intercepts an ``Intent`` that does not. A strategy
naming an instrument the run never priced produces no orders -- which is the
v2.6 behaviour, and detecting it is not v2.7 work.
"""

from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.classification import (
    OPERATOR,
    SECTOR,
    ClassificationHistory,
    DimensionClassification,
    DimensionHistory,
    SectorClassification,
    normalize_dimension,
)
from alphalab.instrument.controls import (
    AuctionIndication,
    AuctionInterest,
    AuctionPriority,
    AuctionTieBreak,
    AuctionUncross,
    BandAction,
    BandReference,
    DeliveredAuction,
    DeliveredControl,
    KnownControls,
    PriceBand,
    PublishedAuction,
    ReferenceBand,
    ShortSalePrice,
    ShortSaleTest,
    TradingControls,
    TradingHalt,
)
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.economics import (
    CASH_EQUITY,
    InstrumentEconomics,
    SettlementModel,
    economics_for,
)
from alphalab.instrument.exceptions import (
    InstrumentError,
    InstrumentInputError,
    InstrumentRegistrationError,
)
from alphalab.instrument.identity import (
    ALPHALAB_INSTRUMENT_NAMESPACE,
    INSTRUMENT_KEY_SCHEME,
    canonical_instrument_key,
    derive_asset_id,
)
from alphalab.instrument.margin import (
    MarginBasis,
    MarginExposure,
    MarginModel,
    MarginRequirement,
    MarginScenario,
    MarginTerms,
    OptionPricing,
    OptionRisk,
    PerPositionMargin,
    ScenarioMargin,
    SuppliedMarginModel,
)
from alphalab.instrument.membership import (
    HistoricalUniverse,
    MembershipChange,
    MembershipKind,
    universe_from_pack,
    universe_from_primitives,
    universe_to_primitives,
)
from alphalab.instrument.record import (
    DatedAlias,
    InstrumentRecord,
    normalize_key_field,
    normalize_sector_label,
)
from alphalab.instrument.reference import settlement_from_pack, settlement_terms_from_pack
from alphalab.instrument.registry import (
    InstrumentRegistry,
    classification_history,
    classification_of,
    classify_dimension,
    classify_dimensions,
    classify_instrument,
    classify_instruments,
    declare_margin_model,
    declare_trading_controls,
    dimension_history,
    get_instrument,
    label_as_of,
    register_alias,
    register_dated_alias,
    register_instrument,
    register_instruments,
    register_universe,
    sector_as_of,
)
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.terms import (
    AutomaticExercise,
    CashInLieu,
    ContractTerms,
    Deliverable,
    ForwardContractTerms,
    FutureTerms,
    FxKind,
    FxLine,
    FxTerms,
    FxValueDateRule,
    NdfFixing,
    OptionTerms,
    TermsAdjustment,
)

__all__ = [
    "ALPHALAB_INSTRUMENT_NAMESPACE",
    "CASH_EQUITY",
    "INSTRUMENT_KEY_SCHEME",
    "OPERATOR",
    "SECTOR",
    "AuctionIndication",
    "AuctionInterest",
    "AuctionPriority",
    "AuctionTieBreak",
    "AuctionUncross",
    "AutomaticExercise",
    "BandAction",
    "BandReference",
    "BorrowAvailability",
    "BorrowTerms",
    "CashInLieu",
    "ClassificationHistory",
    "ContractTerms",
    "ConversionComponent",
    "ConversionTerms",
    "DatedAlias",
    "Deliverable",
    "DeliveredAuction",
    "DeliveredControl",
    "DimensionClassification",
    "DimensionHistory",
    "ForwardContractTerms",
    "FutureTerms",
    "FxKind",
    "FxLine",
    "FxTerms",
    "FxValueDateRule",
    "HistoricalUniverse",
    "InstrumentEconomics",
    "InstrumentError",
    "InstrumentInputError",
    "InstrumentRecord",
    "InstrumentRegistrationError",
    "InstrumentRegistry",
    "KnownControls",
    "MarginBasis",
    "MarginExposure",
    "MarginModel",
    "MarginRequirement",
    "MarginScenario",
    "MarginTerms",
    "MembershipChange",
    "MembershipKind",
    "NdfFixing",
    "OptionPricing",
    "OptionRisk",
    "OptionTerms",
    "PerPositionMargin",
    "PriceBand",
    "PublishedAuction",
    "ReferenceBand",
    "ScenarioMargin",
    "SectorClassification",
    "SettlementModel",
    "ShortSalePrice",
    "ShortSaleTest",
    "SuppliedMarginModel",
    "TermsAdjustment",
    "TermsRevision",
    "TradingControls",
    "TradingHalt",
    "canonical_instrument_key",
    "classification_history",
    "classification_of",
    "classify_dimension",
    "classify_dimensions",
    "classify_instrument",
    "classify_instruments",
    "declare_margin_model",
    "declare_trading_controls",
    "derive_asset_id",
    "dimension_history",
    "economics_for",
    "get_instrument",
    "label_as_of",
    "normalize_dimension",
    "normalize_key_field",
    "normalize_sector_label",
    "register_alias",
    "register_dated_alias",
    "register_instrument",
    "register_instruments",
    "register_universe",
    "sector_as_of",
    "settlement_from_pack",
    "settlement_terms_from_pack",
    "universe_from_pack",
    "universe_from_primitives",
    "universe_to_primitives",
]
