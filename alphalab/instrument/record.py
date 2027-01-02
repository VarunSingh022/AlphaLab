"""What an instrument is, and the rules that keep its identity reproducible.

An :class:`InstrumentRecord` is the declaration a canonical ``asset_id`` is
derived from. Four of its fields form the identity; the rest describe the
instrument without changing what it *is*.

Why the field rules are strict
------------------------------

Every rule in :func:`normalize_key_field` exists so that two processes handed
the same instrument render the same key byte for byte. Non-ASCII is refused
outright, which removes Unicode normalization (NFC versus NFD) as a source of
divergence rather than picking a form and hoping every caller agrees; tickers,
MICs and ISO 4217 codes are ASCII, so this costs nothing real. Internal
whitespace is refused because ``"AAPL US"`` and ``"AAPL  US"`` would otherwise be
two instruments. Control characters -- the line separator especially -- are
refused rather than escaped, following
:func:`alphalab.lifecycle.identity.parse_ref`'s treatment of ``"@"``: an escaping
scheme is a second thing to get right and a second thing to keep compatible
forever.

There is no ``"UNKNOWN"`` sentinel for a missing exchange or currency. A
sentinel would derive one identity for two genuinely different instruments,
which is v2.6's "absent, not fabricated" rule violated at the layer where it
does the most damage. An instrument whose exchange or currency is not known is
not registerable.

What is *not* in the key
------------------------

``sector`` is descriptive and mutable: a reclassification would silently
re-identify the instrument and orphan every fill ever recorded against it.
Keeping it out of the key is what lets sector classification arrive later
without being a breaking change. That later arrived in v2.11:
:func:`~alphalab.instrument.registry.classify_instrument` writes this field, and
:func:`normalize_sector_label` says what may be written. The exclusion is
unchanged and is what makes reclassification safe -- see ADR-0016 N5 and
ADR-0027.

``aliases`` are lookup keys into the registry, not identity inputs -- adding a
second provider's spelling of an instrument must not change what that instrument
is. They are exempt from the key-field rules for the same reason: an alias has
to reproduce the provider's own spelling verbatim, whatever that spelling is.

Symbols change, and are reused (v3.11)
--------------------------------------
A static alias says a provider's symbol names this instrument for all time.
Tickers do not behave that way: ``FB`` became ``META`` on 2022-06-09, and a
ticker freed by a delisting is later issued to an unrelated company, so one
provider symbol names different instruments at different dates (ledger
DAT-004). A :class:`DatedAlias` says which, over a half-open interval
``[valid_from, valid_to)``, and the registry resolves a record's symbol *at the
record's own instant*.

The guidance that makes this work: make the **canonical** ``symbol`` a
permanent identifier -- a FIGI, a CUSIP, a vendor's permanent number -- so the
instrument's ``asset_id`` survives a ticker change, and let the tickers be dated
aliases of it. A canonical symbol that is itself a ticker gives the renamed
company a new identity, which is a different instrument to every fill recorded
before the rename.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Any, Final

from alphalab.common.instant import kept_instant
from alphalab.conventions.economics import SettlementModel
from alphalab.conventions.settlement import SettlementRule
from alphalab.conventions.tick import TickSchedule
from alphalab.core.enums import AssetType
from alphalab.instrument.borrow import BorrowTerms
from alphalab.instrument.conversion import ConversionTerms
from alphalab.instrument.economics import InstrumentEconomics
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.identity import canonical_instrument_key, derive_asset_id
from alphalab.instrument.margin import MarginTerms
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.terms import (
    ContractTerms,
    ForwardContractTerms,
    FutureTerms,
    FxTerms,
    OptionTerms,
)
from alphalab.rates.terms import (
    CapFloorTerms,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FraTerms,
    RatesTerms,
    RepoTerms,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    SwapTerms,
    TotalReturnSwapTerms,
    TwoLegSwapTerms,
)

__all__ = ["DatedAlias", "InstrumentRecord", "normalize_key_field", "normalize_sector_label"]


def normalize_key_field(value: str, field_name: str) -> str:
    """Normalize and validate one identity-key field. See ADR-0016 N3.

    Leading and trailing whitespace is stripped, and the result is uppercased.
    Everything else is refused rather than repaired.

    Args:
        value: Raw field value as declared by the caller.
        field_name: Name used in error messages.

    Returns:
        The normalized value: stripped, uppercase, printable ASCII.

    Raises:
        InstrumentInputError: If the value is empty, is not printable ASCII,
            or contains internal whitespace or control characters.
    """

    if not isinstance(value, str):
        raise InstrumentInputError(f"{field_name} must be a string, got {type(value).__name__}.")

    stripped = value.strip()
    if not stripped:
        raise InstrumentInputError(
            f"{field_name} cannot be empty. There is no 'unknown' sentinel: one "
            "would give two different instruments the same identity."
        )

    if not stripped.isascii():
        raise InstrumentInputError(
            f"{field_name} {value!r} contains non-ASCII characters. Identity keys "
            "are printable ASCII so that derivation cannot depend on Unicode "
            "normalization form."
        )

    if any(character.isspace() for character in stripped):
        raise InstrumentInputError(
            f"{field_name} {value!r} contains internal whitespace, which would make "
            "two spellings of one instrument into two instruments. A provider "
            "symbol that legitimately contains a space belongs in 'aliases'."
        )

    if not stripped.isprintable():
        raise InstrumentInputError(
            f"{field_name} {value!r} contains a control character. These are refused "
            "rather than escaped, so the canonical key needs no escaping scheme."
        )

    return stripped.upper()


def normalize_sector_label(value: str, field_name: str = "sector") -> str:
    """Normalize and validate one sector label. See ADR-0027 decision 3.

    Deliberately **not** :func:`normalize_key_field`. That function refuses
    internal whitespace and non-ASCII so that identity derivation cannot depend
    on a caller's spacing or on Unicode normalization form. A sector derives no
    identifier, so neither rule buys anything here -- and both would refuse
    ``"Consumer Discretionary"``, which is a real sector name.

    What is refused, and why:

    * **Empty or whitespace-only.** ``None`` already means unclassified, and a
      ``""`` bucket in a report is indistinguishable from an absent one. Pass
      ``None`` to :func:`~alphalab.instrument.registry.classify_instrument`
      instead; it never reaches this function.
    * **Control characters that survive the strip.** Refused rather than
      escaped, following :func:`normalize_key_field`: a newline inside a report
      heading or a JSON key is corruption, and an escaping scheme is a second
      thing to keep compatible forever. A *trailing* newline or tab is
      surrounding whitespace and is stripped, exactly as ``normalize_key_field``
      strips it; an internal one, or any non-whitespace control character, is
      refused.
    * **A non-string.** Same rule, same reason, as ``normalize_key_field``.

    Case is preserved and never folded. AlphaLab owns no sector taxonomy, so it
    has no canonical form to fold into, and upper-casing would hand the operator
    a label they did not write. The precedent is ADR-0019's currency rule, which
    compares exactly because :class:`~alphalab.portfolio.cash.CashLedger` keys
    balances by the string it is given: normalizing at one site while the map it
    keys still splits at another is worse than not normalizing. ``"tech"`` and
    ``"TECH"`` are therefore two buckets, which is the operator's own registry
    being inconsistent and is visible there.

    Args:
        value: Raw sector label as declared by the caller.
        field_name: Name used in error messages.

    Returns:
        The label, stripped of surrounding whitespace and otherwise verbatim.

    Raises:
        InstrumentInputError: If the value is not a string, is empty or
            whitespace-only, or contains a control character.
    """

    if not isinstance(value, str):
        raise InstrumentInputError(f"{field_name} must be a string, got {type(value).__name__}.")

    stripped = value.strip()
    if not stripped:
        raise InstrumentInputError(
            f"{field_name} cannot be empty. An unclassified instrument is declared "
            "with None, not with an empty label: an empty bucket in a breakdown "
            "cannot be told apart from an absent one."
        )

    if not stripped.isprintable():
        raise InstrumentInputError(
            f"{field_name} {value!r} contains a control character. These are refused "
            "rather than escaped, so a sector can be used as a report heading and a "
            "JSON key without an escaping scheme."
        )

    return stripped


def _bound(value: float | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise InstrumentInputError(f"{name} must be a finite timestamp or None, got {value!r}.")
    return kept_instant(value)


@dataclass(frozen=True, slots=True)
class DatedAlias:
    """A provider's symbol for an instrument over ``[valid_from, valid_to)``.

    Attributes:
        provider: Whose symbol space this is.
        symbol: The provider's spelling, verbatim.
        valid_from: The first instant the symbol means this instrument, or
            ``None`` for "since before the data begins".
        valid_to: The first instant it no longer does, or ``None`` for "still".
            Half-open, so a rename at ``t`` is ``valid_to=t`` on the old symbol
            and ``valid_from=t`` on the new one, with no instant claimed twice.

    Raises:
        InstrumentInputError: If the provider or symbol is blank, a bound is not
            a finite number, or the interval is empty.
    """

    provider: str
    symbol: str
    valid_from: float | None
    valid_to: float | None

    def __post_init__(self) -> None:
        for name in ("provider", "symbol"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise InstrumentInputError(f"A dated alias's {name} cannot be empty.")
        start = _bound(self.valid_from, "valid_from")
        end = _bound(self.valid_to, "valid_to")
        if start is not None and end is not None and not start < end:
            raise InstrumentInputError(
                f"The dated alias {self.provider}:{self.symbol} is valid from {start!r} to "
                f"{end!r}, which is empty; an alias that names nothing at any instant is a "
                "declaration of nothing."
            )
        object.__setattr__(self, "valid_from", start)
        object.__setattr__(self, "valid_to", end)

    def covers(self, timestamp: float) -> bool:
        """Whether the alias is in effect at ``timestamp``."""

        return (self.valid_from is None or self.valid_from <= timestamp) and (
            self.valid_to is None or timestamp < self.valid_to
        )

    def overlaps(self, other: DatedAlias) -> bool:
        """Whether two intervals share any instant."""

        starts_before_other_ends = (
            self.valid_from is None or other.valid_to is None or self.valid_from < other.valid_to
        )
        other_starts_before_this_ends = (
            other.valid_from is None or self.valid_to is None or other.valid_from < self.valid_to
        )
        return starts_before_other_ends and other_starts_before_this_ends

    def describe(self) -> str:
        """``provider:symbol [from, to)`` for a message."""

        start = "-inf" if self.valid_from is None else repr(self.valid_from)
        end = "+inf" if self.valid_to is None else repr(self.valid_to)
        return f"{self.provider}:{self.symbol} [{start}, {end})"


def _sorted_dated(aliases: Sequence[DatedAlias]) -> tuple[DatedAlias, ...]:
    for alias in aliases:
        if not isinstance(alias, DatedAlias):
            raise InstrumentInputError(f"dated_aliases must hold DatedAlias values, got {alias!r}.")
    return tuple(
        sorted(
            aliases,
            key=lambda alias: (
                alias.provider,
                alias.symbol,
                -math.inf if alias.valid_from is None else alias.valid_from,
            ),
        )
    )


@dataclass(frozen=True, slots=True)
class InstrumentRecord:
    """One declared instrument, and the canonical identity derived from it.

    ``symbol``, ``exchange`` and ``currency`` are normalized on construction, so
    a record always holds the canonical spelling rather than whatever the caller
    typed. ``asset_id`` is derived from those three plus ``asset_type`` and is
    not a constructor argument: it is a function of the declaration, and
    accepting one would let a caller assert an identity the fields do not
    support.

    Attributes:
        symbol: AlphaLab's canonical symbol, uppercase ASCII.
        asset_type: What kind of instrument this is.
        exchange: Listing venue, conventionally a MIC such as ``"XNAS"``.
        currency: Currency the instrument trades in, ISO 4217.
        sector: Sector the instrument belongs to, or ``None`` when unclassified.
            AlphaLab ships no classification data, so the operator declares this
            the way they declare the instrument itself -- here, or afterwards
            through :func:`~alphalab.instrument.registry.classify_instrument`.
            Validated by :func:`normalize_sector_label` only on that path; a
            record constructed directly carries whatever it is given, exactly as
            it did before v2.11. It is deliberately not part of the identity key
            -- see the module docstring.
        aliases: Provider name -> that provider's symbol for this instrument,
            for all time. Verbatim, not normalized, and not part of the
            identity key.
        dated_aliases: Provider symbols that name this instrument only over an
            interval of time -- a ticker before or after a rename, a ticker
            later reused. Not part of the identity key; sorted on construction.
            See the module docstring.
        economics: What a unit of it is worth, costs and settles as -- its
            multiplier, settlement style, quantity grid and minimum notional
            (ledger ACC-005) -- or ``None`` when not declared, which
            :func:`~alphalab.instrument.economics.economics_for` reads as a cash
            equity for the asset types that are one and refuses for a future or
            an option. Not part of the identity key: an exchange revising a lot
            size re-identifies nothing.
        last_trade_at: The last instant, in Unix seconds, at which the
            instrument trades -- a future's or an option's expiry -- or ``None``
            for one that does not expire (v4.1.1, ledger FUT-012). After it, the
            execution path skips the instrument's records and refuses its orders,
            and a position still held must be closed by a
            :class:`~alphalab.portfolio.corporate_actions.ContractSettlement`
            before the run finishes. Not part of the identity key, like
            ``economics``.
        terms: What the contract does at exercise, assignment, expiry and
            delivery -- :class:`~alphalab.instrument.terms.OptionTerms` for an
            option, :class:`~alphalab.instrument.terms.FutureTerms` for a future
            -- or ``None``, when a contract is settled at a price the caller
            states, as every contract was before v4.1.1 (ledger FUT-013).
            Declared only with the contract's economics and last trading
            instant; not part of the identity key. A currency pair's
            :class:`~alphalab.instrument.terms.FxTerms` (v4.3, ADR-0067) make
            its fills exchanges of two currencies; they need neither, and the
            record is priced in their quote currency. A forward's
            :class:`~alphalab.instrument.terms.ForwardContractTerms` (v4.3,
            ADR-0066) are required of it, and settle it at its delivery.
        settlement: How a trade in the instrument settles -- its market's T+n,
            counted by the listing venue's declared calendar -- or ``None``: it
            settles at the trade, as every trade did before v4.2.0 (ledger
            FUT-015). A run then books each fill's settlement instant and keeps
            its proceeds out of buying power until it; see
            :mod:`alphalab.portfolio.settlement`. Not part of the identity key.
        margin: What holding it requires as collateral -- initial and maintenance
            requirements, a haircut, a liquidation priority -- or ``None``: it
            carries no margin requirement (v4.2.0, ledger FUT-017; see
            :mod:`alphalab.instrument.margin`). Not part of the identity key.
        borrow: What borrowing it to sell short costs and how much a lender
            offers, as a dated series, or ``None``: it is shorted as before
            v4.2.0, at no fee (ledger FUT-018; see :mod:`alphalab.instrument.borrow`).
            Not part of the identity key.
        tick: The price grid its venue quotes on, band by band, or ``None``: any
            price is accepted, as before v4.2.0. An order whose limit or stop is
            off the grid is refused at placement, as the venue would (see
            :mod:`alphalab.conventions.tick`). Not part of the identity key.
        resale: When what was bought may be sold, counted from the day it was bought by
            the listing venue's declared calendar, or ``None``: at once, as every
            purchase was before v4.5. ``SettlementRule(SettlementBasis.TRADING_DAYS, 1)``
            is a market where shares bought today are sold from the next trading day. It
            is not how a trade settles, which ``settlement`` says: Shanghai's B shares are
            sold from the next day and settle on the third. Not part of the identity key.
        revisions: What its tick, its lot, its least order, its settlement, its margin and its
            resale became during the time the record is read over, each from an instant
            (v4.5, ADR-0107; see :mod:`alphalab.instrument.revision`). In the order they take
            effect, one to an instant. The fields above say what it was before the first.
            Not part of the identity key.
        conversion: What a holder may turn a unit of it into when it chooses -- a convertible
            bond's shares, a receipt's share, a fund unit's basket -- and whether back (v4.5,
            ADR-0111; see :mod:`alphalab.instrument.conversion`), or ``None``: nothing. Not
            part of the identity key.
        asset_id: The derived canonical identifier. UUIDv5, and therefore
            accepted by :func:`~alphalab.core.ids.validate_uuid_id`.
    """

    symbol: str
    asset_type: AssetType
    exchange: str
    currency: str
    sector: str | None = None
    aliases: Mapping[str, str] = field(default_factory=dict)
    dated_aliases: tuple[DatedAlias, ...] = ()
    economics: InstrumentEconomics | None = None
    last_trade_at: float | None = None
    terms: ContractTerms | None = None
    settlement: SettlementRule | None = None
    margin: MarginTerms | None = None
    borrow: BorrowTerms | None = None
    tick: TickSchedule | None = None
    resale: SettlementRule | None = None
    revisions: tuple[TermsRevision, ...] = ()
    conversion: ConversionTerms | None = None
    asset_id: str = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.asset_type, AssetType):
            raise InstrumentInputError(
                f"asset_type must be an AssetType, got {type(self.asset_type).__name__}."
            )
        if self.economics is not None and not isinstance(self.economics, InstrumentEconomics):
            raise InstrumentInputError(
                f"economics must be InstrumentEconomics, got {type(self.economics).__name__}."
            )
        if self.last_trade_at is not None and (
            isinstance(self.last_trade_at, bool)
            or not isinstance(self.last_trade_at, int | float)
            or not math.isfinite(self.last_trade_at)
        ):
            raise InstrumentInputError(
                f"last_trade_at is an instant in Unix seconds, got {self.last_trade_at!r}."
            )

        symbol = normalize_key_field(self.symbol, "symbol")
        exchange = normalize_key_field(self.exchange, "exchange")
        currency = normalize_key_field(self.currency, "currency")

        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "exchange", exchange)
        object.__setattr__(self, "currency", currency)
        object.__setattr__(self, "aliases", dict(self.aliases))
        object.__setattr__(self, "dated_aliases", _sorted_dated(tuple(self.dated_aliases)))
        object.__setattr__(
            self,
            "asset_id",
            derive_asset_id(self.asset_type, exchange, symbol, currency),
        )
        if self.terms is not None:
            _require_consistent_terms(self)
        elif self.asset_type in _RATES_TERMS:
            books_by = " or ".join(kind.__name__ for kind in _RATES_TERMS[self.asset_type])
            raise InstrumentInputError(
                f"{self.symbol} on {self.exchange} is a {self.asset_type.value}, which books by "
                f"its declared {books_by} (ADR-0065 section 4), and declares none."
            )
        elif self.asset_type is AssetType.FORWARD:
            raise InstrumentInputError(
                f"{self.symbol} on {self.exchange} is a forward, which settles at its delivery by "
                "its declared ForwardContractTerms (ADR-0066 section 6), and declares none."
            )
        if self.margin is not None and not isinstance(self.margin, MarginTerms):
            raise InstrumentInputError(f"margin is MarginTerms or None, got {self.margin!r}.")
        if self.borrow is not None and not isinstance(self.borrow, BorrowTerms):
            raise InstrumentInputError(f"borrow is BorrowTerms or None, got {self.borrow!r}.")
        if self.tick is not None and not isinstance(self.tick, TickSchedule):
            raise InstrumentInputError(f"tick is a TickSchedule or None, got {self.tick!r}.")
        if self.settlement is not None and not isinstance(self.settlement, SettlementRule):
            raise InstrumentInputError(
                f"settlement is a SettlementRule or None, got {self.settlement!r}."
            )
        if self.resale is not None and not isinstance(self.resale, SettlementRule):
            raise InstrumentInputError(f"resale is a SettlementRule or None, got {self.resale!r}.")
        if self.conversion is not None and (
            not isinstance(self.conversion, ConversionTerms)
            or self.asset_id in {each.asset_id for each in self.conversion.components}
        ):
            raise InstrumentInputError(
                f"conversion is ConversionTerms into other instruments, or None, got "
                f"{self.conversion!r}."
            )
        if self.revisions or not isinstance(self.revisions, tuple):
            _require_revisions(self)

    def as_of(self, at: float) -> InstrumentRecord:
        """This record as its terms stood at ``at``, with no revision before or to come.

        The record itself, when it states no revision.
        """

        if not self.revisions:
            return self
        economics = self.economics
        changed: dict[str, Any] = {}
        for revision in self.revisions:
            if revision.effective_at > at:
                break
            changed.update(
                (name, value)
                for name in (
                    "tick",
                    "settlement",
                    "margin",
                    "resale",
                    "conversion",
                    "last_trade_at",
                )
                if (value := getattr(revision, name)) is not None
            )
            if revision.of_economics:
                assert economics is not None  # _require_revisions asked
                economics = revision.economics(economics)
        return replace(self, revisions=(), economics=economics, **changed)

    @property
    def canonical_key(self) -> str:
        """The canonical key this record's ``asset_id`` was derived from.

        Exposed so that an identifier can be audited back to the declaration
        that produced it without re-deriving it by hand.
        """

        return canonical_instrument_key(self.asset_type, self.exchange, self.symbol, self.currency)


def _require_revisions(record: InstrumentRecord) -> None:
    """Hold a record's revisions in the order they take effect, and to what it can change."""

    named = f"{record.symbol} on {record.exchange}"
    revisions = tuple(record.revisions)
    if not all(isinstance(each, TermsRevision) for each in revisions):
        raise InstrumentInputError(f"{named}'s revisions are TermsRevisions, got {revisions!r}.")
    revisions = tuple(sorted(revisions, key=lambda each: each.effective_at))
    for before, after in pairwise(revisions):
        if before.effective_at == after.effective_at:
            raise InstrumentInputError(
                f"{named} states two revisions at {after.effective_at!r}: one instant is one "
                "revision, holding all that changed then."
            )
    for each in revisions:
        if each.last_trade_at is not None:
            # Whatever a record asks of its last trading instant it asks of this one, now.
            replace(record, revisions=(), last_trade_at=each.last_trade_at)
        if each.of_economics and record.economics is None:
            raise InstrumentInputError(
                f"{named} revises its lot or its least order at {each.effective_at!r} and "
                "declares no economics for either to be part of."
            )
    if isinstance(record.terms, FxTerms) and any(
        each.settlement is not None or each.margin is not None for each in revisions
    ):
        raise InstrumentInputError(
            f"{named} is a currency pair, which settles at its value date and is not margined by "
            "its own terms: neither can be revised."
        )
    object.__setattr__(record, "revisions", revisions)


def _require_consistent_fx_terms(record: InstrumentRecord, terms: FxTerms, named: str) -> None:
    """An FX deal's terms belong to a currency pair priced in its quote currency (ADR-0067)."""

    if record.asset_type is not AssetType.FOREX:
        raise InstrumentInputError(
            f"{named} is a {record.asset_type.value}; FxTerms are a currency pair's terms."
        )
    if record.currency != terms.quote:
        raise InstrumentInputError(
            f"{named} is priced in {record.currency} and its terms quote {terms.base}/"
            f"{terms.quote}: a pair is priced in its quote currency."
        )
    economics = record.economics
    if economics is not None and (
        economics.multiplier != 1
        or economics.settlement is not SettlementModel.CASH_EQUITY
        or economics.allows_negative_prices
    ):
        raise InstrumentInputError(
            f"{named} declares FX terms and economics settled as {economics.settlement.value} "
            f"with a multiplier of {economics.multiplier}: a deal's unit is one unit of its base "
            "currency, exchanged in full at a positive rate. Its economics may state a lot or a "
            "minimum notional, and nothing else."
        )
    if record.settlement is not None:
        raise InstrumentInputError(
            f"{named} declares FX terms and a settlement rule: a deal settles at its value date, "
            "by its terms' rule, and a second rule would state a second date."
        )
    if record.margin is not None or record.borrow is not None:
        raise InstrumentInputError(
            f"{named} declares FX terms and {'margin' if record.margin is not None else 'borrow'} "
            "terms: an FX deal holds no position for a margin model or a borrow to read. It is "
            "paid from cash the account holds, or margined by the agreement its account states "
            "(Account.agreements)."
        )


#: v4.3.0 (ADR-0065): the rates types, each booked by the terms it must declare: a
#: swap's one of two kinds since v4.5 (ADR-0113).
_RATES_TERMS: Final[dict[AssetType, tuple[type, ...]]] = {
    AssetType.SWAP: (SwapTerms, TwoLegSwapTerms),
    AssetType.FRA: (FraTerms,),
    AssetType.REPO: (RepoTerms,),
}

#: How each rates instrument's price may settle, and whether it must allow a
#: negative price. A swap's or an FRA's price is its value per unit of
#: notional -- paid at the trade, or as variation margin at every mark, as a
#: cleared swap's is -- and negative whenever rates move against the holder. A
#: bond's and a repo's are paid in full at the trade.
_RATES_ECONOMICS: Final[dict[AssetType, tuple[frozenset[SettlementModel], bool]]] = {
    AssetType.SWAP: (
        frozenset({SettlementModel.CASH_EQUITY, SettlementModel.FUTURES_VARIATION}),
        True,
    ),
    AssetType.FRA: (
        frozenset({SettlementModel.CASH_EQUITY, SettlementModel.FUTURES_VARIATION}),
        True,
    ),
    AssetType.BOND: (frozenset({SettlementModel.CASH_EQUITY}), False),
    AssetType.REPO: (frozenset({SettlementModel.CASH_EQUITY}), False),
    # v4.4 (ADR-0079): a CDS's and a TRS's price is its value per unit of
    # notional, negative whenever the reference moves against the holder. A
    # securities loan is entered at nothing and marked against the market's fee,
    # negative when that fee rises above its own; a note is paid in full.
    AssetType.CREDIT_DEFAULT_SWAP: (
        frozenset({SettlementModel.CASH_EQUITY, SettlementModel.FUTURES_VARIATION}),
        True,
    ),
    AssetType.TOTAL_RETURN_SWAP: (
        frozenset({SettlementModel.CASH_EQUITY, SettlementModel.FUTURES_VARIATION}),
        True,
    ),
    AssetType.SECURITIES_LOAN: (frozenset({SettlementModel.CASH_EQUITY}), True),
    AssetType.STRUCTURED_NOTE: (frozenset({SettlementModel.CASH_EQUITY}), False),
    # v4.5 (ADR-0113): a cap or a floor is bought for its premium, as an option is.
    AssetType.OPTION: (frozenset({SettlementModel.OPTION_PREMIUM}), False),
}

type _RatesTerms = RatesTerms


def _rates_type(terms: _RatesTerms) -> AssetType:
    if isinstance(terms, SwapTerms | TwoLegSwapTerms):
        return AssetType.SWAP
    if isinstance(terms, CapFloorTerms):
        return AssetType.OPTION
    if isinstance(terms, FraTerms):
        return AssetType.FRA
    if isinstance(terms, RepoTerms):
        return AssetType.REPO
    if isinstance(terms, CreditDefaultSwapTerms | CreditIndexTerms):
        return AssetType.CREDIT_DEFAULT_SWAP  # an index swap is one on every constituent
    if isinstance(terms, TotalReturnSwapTerms):
        return AssetType.TOTAL_RETURN_SWAP
    if isinstance(terms, SecuritiesLoanTerms):
        return AssetType.SECURITIES_LOAN
    if isinstance(terms, StructuredNoteTerms):
        return AssetType.STRUCTURED_NOTE
    return AssetType.BOND  # a floater or a linker is a bond with declared coupon terms


def _require_consistent_rates_terms(
    record: InstrumentRecord, terms: _RatesTerms, named: str
) -> None:
    """A rates instrument's terms belong to its own type, priced in their currency (ADR-0065)."""

    expected = _rates_type(terms)
    if record.asset_type is not expected:
        raise InstrumentInputError(
            f"{named} is a {record.asset_type.value}; {type(terms).__name__} are a "
            f"{expected.value}'s terms."
        )
    if record.currency != terms.currency:
        raise InstrumentInputError(
            f"{named} is priced in {record.currency} and its terms are in {terms.currency}: a "
            "single-currency instrument is priced in its own currency."
        )
    settlements, negative = _RATES_ECONOMICS[expected]
    economics = record.economics
    if economics is None or economics.settlement not in settlements:
        allowed = " or ".join(sorted(model.value for model in settlements))
        raise InstrumentInputError(
            f"{named} declares {type(terms).__name__} and "
            + (
                "no economics"
                if economics is None
                else f"economics settled as {economics.settlement.value}"
            )
            + f": a {expected.value}'s price settles as {allowed}, and its multiplier is "
            "stated, never assumed."
        )
    if negative and not economics.allows_negative_prices:
        raise InstrumentInputError(
            f"{named} declares {type(terms).__name__} and economics that refuse a negative "
            "price: its price is its value per unit of notional, which is negative whenever "
            "rates move against the holder. Declare allows_negative_prices."
        )


#: How a forward's price may settle: its value, paid at the trade or as variation
#: margin at every mark, as a collateralized forward's is.
_FORWARD_SETTLEMENTS: Final = frozenset(
    {SettlementModel.CASH_EQUITY, SettlementModel.FUTURES_VARIATION}
)


def _require_consistent_forward_terms(
    record: InstrumentRecord, terms: ForwardContractTerms, named: str
) -> None:
    """A forward's terms are a forward's, value-priced, and delivered after trading ends."""

    if record.asset_type is not AssetType.FORWARD:
        raise InstrumentInputError(
            f"{named} is a {record.asset_type.value}; ForwardContractTerms are a forward's terms."
        )
    economics = record.economics
    if economics is None or economics.settlement not in _FORWARD_SETTLEMENTS:
        raise InstrumentInputError(
            f"{named} declares ForwardContractTerms and "
            + (
                "no economics"
                if economics is None
                else f"economics settled as {economics.settlement.value}"
            )
            + ": a forward's price is its value, which settles as cash_equity or "
            "futures_variation, and its multiplier is stated, never assumed."
        )
    if not economics.allows_negative_prices:
        raise InstrumentInputError(
            f"{named} declares ForwardContractTerms and economics that refuse a negative price: "
            "its price is its value per unit, negative whenever the underlying is below the "
            "delivery price. Declare allows_negative_prices."
        )
    if record.last_trade_at is None:
        raise InstrumentInputError(
            f"{named} declares ForwardContractTerms and no last trading instant; a forward stops "
            "trading at a stated instant, at or before its delivery."
        )
    if terms.delivers_at < record.last_trade_at:
        raise InstrumentInputError(
            f"{named} stops trading at {record.last_trade_at!r} and delivers at "
            f"{terms.delivers_at!r}: delivery cannot come before trading ends."
        )
    if terms.underlying == record.asset_id:
        raise InstrumentInputError(f"{named} cannot be its own underlying.")


def _require_consistent_terms(record: InstrumentRecord) -> None:
    """Terms that cannot belong to this record are refused at declaration (FUT-013)."""

    terms = record.terms
    named = f"{record.symbol} on {record.exchange}"
    if isinstance(terms, FxTerms):
        _require_consistent_fx_terms(record, terms, named)
        return
    if isinstance(terms, ForwardContractTerms):
        _require_consistent_forward_terms(record, terms, named)
        return
    if isinstance(terms, RatesTerms):
        _require_consistent_rates_terms(record, terms, named)
        return
    if isinstance(terms, OptionTerms):
        expected, settles = AssetType.OPTION, SettlementModel.OPTION_PREMIUM
    elif isinstance(terms, FutureTerms):
        expected, settles = AssetType.FUTURE, SettlementModel.FUTURES_VARIATION
    else:
        raise InstrumentInputError(
            "terms are an option's, a future's, a forward's, an FX deal's or a rates "
            f"instrument's, got {type(terms).__name__}."
        )
    if record.asset_type is not expected:
        raise InstrumentInputError(
            f"{named} is a {record.asset_type.value}; {type(terms).__name__} are a "
            f"{expected.value}'s terms."
        )
    if record.economics is None or record.economics.settlement is not settles:
        raise InstrumentInputError(
            f"{named} declares terms and not economics settled as {settles.value}: the "
            "terms read the contract's multiplier, which only its economics state."
        )
    if record.last_trade_at is None:
        raise InstrumentInputError(
            f"{named} declares terms and no last trading instant; a contract with a lifecycle "
            "stops trading at a stated instant."
        )
    if isinstance(terms, OptionTerms) and terms.expires_at < record.last_trade_at:
        raise InstrumentInputError(
            f"{named} stops trading at {record.last_trade_at!r} and expires at "
            f"{terms.expires_at!r}: exercise cannot end before trading does."
        )
    deliverable = terms.deliverable
    if deliverable is not None and deliverable.asset_id == record.asset_id:
        raise InstrumentInputError(f"{named} cannot deliver itself.")
