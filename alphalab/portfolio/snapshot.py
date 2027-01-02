"""Complete, restorable snapshots of a :class:`~alphalab.portfolio.engine.PortfolioState`.

The books are the thing a run most needs to be able to reload: cash by currency,
open positions with their exact cost basis, the transaction ledger and the event
history that explains how they got that way. Until v2.5 a ``PortfolioState``
could be *written* -- ``alphalab.persistence.serialize`` has encoded it since
v2.1 -- and could not be read back into anything but nested dictionaries.

What restore guarantees
-----------------------
``restore(capture(state)) == state``. The restored value compares equal to the
original; it does not reproduce its internal container lineage, and nothing in
AlphaLab can observe the difference -- every persistent container defines value
equality (see ADR-0014). This is the same contract
:mod:`alphalab.oms.snapshot` has held since v2.2, where the order book's asset
and strategy indices are rebuilt rather than restored.

Currency, and what version 3 carries
------------------------------------

``realized_pnl`` and ``commission_paid`` are **mappings from currency to
amount** as of v2.17, matching the per-currency accumulation the state now
holds (ADR-0035). A book that settled only in USD writes ``{"USD": "40.00"}``
where it used to write ``"40.00"``; a book that settled in two writes both, and
neither is summed into the other by a payload that cannot say what it is in.

Minor units, and what version 4 carries
---------------------------------------

v3.10 books each currency at its own minor unit (see
:mod:`alphalab.common.currency_units`), so version 4 records the units in force:
``account.currency_units`` holds the currencies the account declared outside
ISO 4217, and each position its ``minor_units``. Version 3 is **upgraded**, not
refused -- see :data:`PORTFOLIO_SCHEMA_HISTORY` for the step and the one case
it refuses.

Forwards, and what version 6 carries
------------------------------------

An account that states how its forwards are valued before they settle (v4.4,
ADR-0084), or the margin agreements they are dealt under (ADR-0085), is written
at version 6, with ``account.forwards``, ``account.agreements`` and what each
dealer holds, ``posted``. Any other is written at version 5, byte for byte as
before, so one state has one payload.

Round trip
----------
:func:`capture` and :func:`restore` are inverses in memory. Across JSON, decode
with :func:`~alphalab.persistence.serializer.deserialize` and pass the result
through :func:`from_primitives`::

    payload = serialize(capture(state))
    assert restore(from_primitives(deserialize(payload))) == state

Note that it is the *snapshot* that is serialized, not the state. A snapshot
tags every event with its type, without which a heterogenous event log cannot be
read back into typed events, and carries the schema version the payload was
written at.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from decimal import Decimal
from typing import Any, Final

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.currency_units import (
    ISO_4217_MINOR_UNITS,
    CurrencyUnits,
    UnknownCurrencyUnitsError,
)
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import (
    Instant,
    holds_whole_nanoseconds,
    read_instant,
    restated,
    stated_instant,
)
from alphalab.conventions.economics import (
    InstrumentEconomics,
    economics_from_primitives,
    states_v45_economics,
)
from alphalab.conventions.exceptions import ConventionError
from alphalab.persistence.decode import (
    as_bool,
    as_date,
    as_decimal,
    as_decimal_mapping,
    as_float,
    as_instant,
    as_int,
    as_mapping,
    as_named_enum,
    as_optional_decimal,
    as_sequence,
    as_str,
    as_value_enum,
    require,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import (
    SchemaHistory,
    SchemaStep,
    SchemaUpgradeRefused,
    require_written_version,
)
from alphalab.portfolio.account import Account
from alphalab.portfolio.agreements import (
    FxCloseOut,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
    posted_in,
)
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.cash import CashLedger
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.events import (
    CashConverted,
    CashDeposited,
    CashFlowBooked,
    CashWithdrawn,
    CollateralMoved,
    DeliveryAmended,
    FxDealBooked,
    MarketValueUpdated,
    NdfDealt,
    NdfFixed,
    PaymentAmended,
    PortfolioEvent,
    PortfolioValuationUpdated,
    PositionClosed,
    PositionExchanged,
    PositionIncreased,
    PositionOpened,
    PositionReduced,
    PositionSplit,
    VariationSettled,
)
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.forwards import ForwardInterpolation, ForwardValuationPolicy
from alphalab.portfolio.ledger import TransactionLedger
from alphalab.portfolio.position import Position
from alphalab.portfolio.settlement import (
    DELIVERS,
    DELIVERY_OF,
    ENTITLEMENT,
    FORWARD_QUOTE_CASH,
    FX_PARTS,
    NDF_FIXED_AS_OF,
    NDF_FIXES_ON,
    NDF_NOTIONAL,
    NDF_RATE,
    SETTLEMENT_CASH,
    SETTLES_AT,
    VALUE_DATE,
    entitlement_key,
    paid_later,
    pending_from,
)
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType

__all__ = [
    "PORTFOLIO_SCHEMA_HISTORY",
    "PORTFOLIO_SNAPSHOT_SCHEMA",
    "PortfolioEventRecord",
    "PortfolioSnapshot",
    "account_from",
    "capture",
    "from_primitives",
    "restore",
]

#: Schema version this module reads and writes. See ADR-0014, ADR-0015, ADR-0035.
#:
#: Version 2 added ``Position.opened_at``. Version 3 carries ``realized_pnl`` and
#: ``commission_paid`` as **per-currency mappings** rather than scalars. This is
#: deliberately a portfolio-local constant rather than ``DEFAULT_SCHEMA_VERSION``,
#: which it aliased until v2.6: that constant is also the version of the
#: lifecycle snapshot and of ``BaseEvent``, so bumping it would have versioned
#: every event in the system as a side effect of one field on a position.
#:
#: **Versions 1 and 2 are refused rather than migrated**, and the reason is the
#: same in both cases: no honest value can be invented for what the payload does
#: not record.
#:
#: A v1 payload does not record when a position opened, and ``last_updated`` is
#: the last mark-to-market time -- for a position marked on every event that
#: would report a holding period of roughly zero for a position held for a year.
#:
#: A v2 payload records ``realized_pnl`` as a bare number in **no currency**.
#: Reading it as ``{account.base_currency: amount}`` looks like a migration and
#: is a guess: a v2 run that settled in one currency while its account declared
#: another -- which nothing before v2.8 refused -- would have its whole P&L
#: history relabelled into a currency it was never in, silently, and every
#: figure derived from it would be confidently wrong. ADR-0014 said the version
#: field exists "so that the first schema change is a decision rather than a
#: silent misread"; refusing is the decision that cannot misread. A v2 payload
#: is still readable by a v2.16 build, which is where a caller who needs those
#: numbers converts them deliberately.
#:
#: Version 4 (v3.10) records the minor units money is booked at:
#: ``account.currency_units`` and each position's ``minor_units`` -- and which
#: positions a fill priced since the market last did (``pending_marks``), so a
#: resumed run marks exactly what an uninterrupted one would. Version 3 is
#: upgraded by :data:`PORTFOLIO_SCHEMA_HISTORY`; versions 1 and 2 are still
#: refused, for the reasons above, which that history states as its refusals.
#:
#: Version 5 (v3.11) records the economics each position is booked by -- its
#: multiplier and how it settles (ledger ACC-005) -- and reads the events a
#: variation settlement, a cash flow and a split write (ACC-005, ACC-006). A
#: version-4 position was booked as a fully paid unit of one, which is what
#: ``economics: null`` says, so version 4 is upgraded with exactly that.
#:
#: Version 6 (v4.4) records how the account values its forwards before they
#: settle (ADR-0084) and the margin agreements it deals them under, with what is
#: posted under each (ADR-0085), and may state an instant as a count of whole
#: nanoseconds (ADR-0092). It is written **only by an account that states either,
#: or a book that holds such an instant**: any other is written at version 5,
#: byte for byte. A release that knows no version 6 refuses one, rather than
#: reading the account and valuing its forwards at nothing, or spending what it
#: has posted.
#:
#: Version 7 (v4.5) records a position in a contract whose value is no multiple of
#: its price, what a holding earned that is paid on a later day (ADR-0108), and what part of
#: another currency's cash answers for no margin (ADR-0128). It is written only by a book that
#: holds one: an earlier release would settle the first by the multiplier it does read, spend
#: the second before it is paid, and lend on the whole of the third.
PORTFOLIO_SNAPSHOT_SCHEMA = 7

#: The version of a book that needs nothing version 7 records and something version 6 does.
_FORWARDS: Final = 6

#: The version of a book that needs nothing version 6 records.
_WITHOUT_FORWARDS: Final = 5

_SUBSYSTEM = "portfolio"

#: Every portfolio event type, by the tag written into a snapshot.
_EVENT_TYPES: Mapping[str, type[PortfolioEvent]] = {
    cls.__name__: cls
    for cls in (
        CashConverted,
        CashDeposited,
        CashWithdrawn,
        PositionOpened,
        PositionIncreased,
        PositionReduced,
        PositionClosed,
        MarketValueUpdated,
        PortfolioValuationUpdated,
        # v3.11 (ACC-005, ACC-006).
        VariationSettled,
        CashFlowBooked,
        PositionSplit,
        # v4.2.0 (FUT-021): written only by a run whose holding was exchanged.
        PositionExchanged,
        # Phase 4 (FUT-034): written only by a run whose payment was amended.
        PaymentAmended,
        # Phase 5 (FUT-037): written only by a run whose delivery was amended.
        DeliveryAmended,
        # v4.3.0 (ADR-0067): written only by a run that books an FX deal, or an NDF.
        FxDealBooked,
        NdfDealt,
        NdfFixed,
        # v4.4 (ADR-0085): written only by an account that margins its forwards.
        CollateralMoved,
    )
}

#: How to decode each event field that is not already a JSON primitive. Every
#: other field is a string and is checked as one.
_EVENT_FIELD_DECODERS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "amount": as_decimal,
    "quantity": as_decimal,
    "added_quantity": as_decimal,
    "reduced_quantity": as_decimal,
    "price": as_decimal,
    "realized_pnl": as_decimal,
    "nav": as_decimal,
    "prices": as_decimal_mapping,
    # CashConverted (v2.17): the rate that joined two settlement currencies.
    "converted": as_decimal,
    "rate": as_decimal,
    "rate_as_of": as_instant,
    "rate_derived": as_bool,
    # PositionSplit (v3.11): units after for each unit before.
    "ratio": as_decimal,
    # PositionExchanged (v4.2.0, FUT-021): what the holding became.
    "received": as_decimal_mapping,
    "consideration": as_decimal_mapping,
    "retained": as_bool,
    # PaymentAmended (phase 4, FUT-034): a payment's amounts and instants.
    "effective_at": as_instant,
    "owed_before": as_decimal,
    "owed_after": as_decimal,
    "replacement": as_decimal,
    "settles_at": lambda value, where: None if value is None else as_instant(value, where),
    # FxDealBooked (v4.3.0, ADR-0067): the two amounts a deal moved, and its cost.
    "base_amount": as_decimal,
    "quote_amount": as_decimal,
    "commission": as_decimal,
    # NdfDealt and NdfFixed (v4.3.0, ADR-0067): a deal's notional and its fixing.
    "notional": as_decimal,
    "fixing": as_decimal,
    "fixing_as_of": as_instant,
    # CollateralMoved (v4.4, ADR-0085): what a dealer holds after a transfer.
    "posted": as_decimal,
}


@dataclass(frozen=True, slots=True)
class PortfolioEventRecord:
    """One portfolio event plus the tag needed to read it back as its own type."""

    event_type: str
    event: PortfolioEvent


@dataclass(frozen=True, slots=True)
class PortfolioSnapshot:
    """Complete, JSON-serializable projection of a :class:`PortfolioState`."""

    account: Account
    balances: Mapping[str, Decimal]
    reserved: Mapping[str, Decimal]
    positions: tuple[Position, ...]
    transactions: tuple[Transaction, ...]
    events: tuple[PortfolioEventRecord, ...]
    realized_pnl: Mapping[str, Decimal]
    commission_paid: Mapping[str, Decimal]
    #: Sorted; see :attr:`~alphalab.portfolio.engine.PortfolioState.pending_marks`.
    pending_marks: tuple[str, ...]
    schema_version: int = _WITHOUT_FORWARDS
    #: What each dealer holds as margin; see
    #: :attr:`~alphalab.portfolio.cash.CashLedger.posted`.
    posted: Mapping[str, Decimal] = field(default_factory=dict)

    def __serializable__(self) -> dict[str, Any]:
        """Every field, but ``posted`` when nothing is (v4.4), as :class:`Account`'s is written."""

        written = {each.name: getattr(self, each.name) for each in fields(self)}
        if not self.posted:
            del written["posted"]
        return written


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------


#: What a ledger entry's metadata records as an instant, and the ledger reads as one.
_RECORDED_INSTANTS: Final = (SETTLES_AT, NDF_FIXED_AS_OF)

#: What a pending payment is rebuilt from, each as :mod:`alphalab.portfolio.settlement`
#: reads it: an amount, a date, or an amount for each strategy.
_READ_AS: Final[Mapping[str, Callable[[Any, str], Any]]] = {
    **dict.fromkeys(
        (SETTLEMENT_CASH, DELIVERS, NDF_NOTIONAL, NDF_RATE, FORWARD_QUOTE_CASH), as_decimal
    ),
    **dict.fromkeys((NDF_FIXES_ON, VALUE_DATE), as_date),
    FX_PARTS: as_decimal_mapping,
}


def _counted(snapshot: PortfolioSnapshot) -> bool:
    """Whether an instant of the book counts whole nanoseconds (ADR-0092)."""

    return holds_whole_nanoseconds(
        (snapshot.account, snapshot.positions, snapshot.transactions, snapshot.events)
    ) or any(
        type(entry.metadata.get(name)) is Instant
        for entry in snapshot.transactions
        for name in _RECORDED_INSTANTS
    )


def _written_version(
    account: Account,
    positions: Sequence[Position],
    counted: bool,
    transactions: Iterable[Transaction],
) -> int:
    """The version a book of ``account`` is written at: one state, one payload (ADR-0084)."""

    if (
        account.haircuts
        or any(states_v45_economics(position.economics) for position in positions)
        or any(map(paid_later, transactions))
    ):
        return PORTFOLIO_SNAPSHOT_SCHEMA
    if account.forwards is None and not account.agreements and not counted:
        return _WITHOUT_FORWARDS
    return _FORWARDS


def capture(state: PortfolioState) -> PortfolioSnapshot:
    """Project ``state`` into its complete serializable snapshot.

    Positions serialize as an array rather than a mapping: the key is the
    position's own ``asset_id``, so storing it twice would let a payload
    disagree with itself.
    """

    snapshot = PortfolioSnapshot(
        account=state.account,
        balances=dict(state.cash.balances),
        reserved=dict(state.cash.reserved),
        positions=tuple(state.positions.values()),
        transactions=state.ledger.transactions.to_tuple(),
        events=tuple(PortfolioEventRecord(type(e).__name__, e) for e in state.events),
        realized_pnl=dict(state.realized_pnl),
        commission_paid=dict(state.commission_paid),
        pending_marks=state.pending_marks,
        posted=dict(state.cash.posted),
    )
    written = _written_version(
        state.account, snapshot.positions, _counted(snapshot), snapshot.transactions
    )
    return replace(snapshot, schema_version=written)


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


def restore(snapshot: PortfolioSnapshot) -> PortfolioState:
    """Rebuild the state a snapshot was captured from.

    The positions mapping is rebuilt from the position array, keyed by each
    position's own ``asset_id``, so the restored state indexes exactly as the
    captured one did.

    Raises:
        StateDecodeError: If the record holds a position or a payment no book can: a
            quantity too large to be valued, say (V44-F67), or a price at which its contract is
            worth nothing it can state (V45-F94).
    """

    try:
        return _rebuilt(snapshot)
    except (
        ArithmeticError, LookupError, TypeError, ValueError, ConventionError, PortfolioError
    ) as refused:  # fmt: skip
        raise StateDecodeError(
            f"The portfolio cannot be rebuilt from its record: {refused or repr(refused)}"
        ) from refused


def _rebuilt(snapshot: PortfolioSnapshot) -> PortfolioState:
    return PortfolioState(
        account=snapshot.account,
        cash=CashLedger(
            balances=dict(snapshot.balances),
            reserved=dict(snapshot.reserved),
            posted=dict(snapshot.posted),
        ),
        positions={position.asset_id: position for position in snapshot.positions},
        ledger=TransactionLedger(transactions=AppendOnlyLog(snapshot.transactions)),
        events=AppendOnlyLog(record.event for record in snapshot.events),
        realized_pnl=CurrencyAmounts(dict(snapshot.realized_pnl)),
        commission_paid=CurrencyAmounts(dict(snapshot.commission_paid)),
        pending_marks=snapshot.pending_marks,
        # Derived from the ledger it travels in (FUT-015), never stored apart.
        unsettled=pending_from(snapshot.transactions),
    )


# ---------------------------------------------------------------------------
# Decoding a JSON payload back into snapshot types
# ---------------------------------------------------------------------------


def _forward_valuation(value: Any, where: str) -> ForwardValuationPolicy | None:
    """An account's ``forwards`` as a payload holds it; ``None`` where it holds none (ADR-0084).

    Raises:
        StateDecodeError: If it is not a valuation policy. The field is named.
    """

    if value is None:
        return None
    payload = as_mapping(value, where)
    age = require(payload, "max_age_seconds")
    try:
        return ForwardValuationPolicy(
            interpolation=as_value_enum(
                ForwardInterpolation, require(payload, "interpolation"), f"{where}.interpolation"
            ),
            discounted=as_bool(require(payload, "discounted"), f"{where}.discounted"),
            deliverable=as_bool(require(payload, "deliverable"), f"{where}.deliverable"),
            max_age_seconds=None if age is None else as_float(age, f"{where}.max_age_seconds"),
        )
    except PortfolioError as exc:
        raise StateDecodeError(f"{where} is not a valuation of forwards: {exc}") from exc


def _margin_agreements(value: Any, where: str) -> tuple[FxMarginAgreement, ...]:
    """An account's ``agreements`` as a payload holds them; none where it holds none (ADR-0085).

    Raises:
        StateDecodeError: If one is not a margin agreement. The field is named.
    """

    if value is None:
        return ()
    found: list[FxMarginAgreement] = []
    for index, item in enumerate(as_sequence(value, where)):
        at = f"{where}[{index}]"
        payload = as_mapping(item, at)
        rates = [
            (as_mapping(rate, f"{at}.rates[{n}]"), f"{at}.rates[{n}]")
            for n, rate in enumerate(as_sequence(require(payload, "rates"), f"{at}.rates"))
        ]
        try:
            found.append(
                FxMarginAgreement(
                    dealer=as_str(require(payload, "dealer"), f"{at}.dealer"),
                    currency=as_str(require(payload, "currency"), f"{at}.currency"),
                    rates=tuple(
                        FxMarginRate(
                            as_str(require(rate, "base"), f"{named}.base"),
                            as_str(require(rate, "quote"), f"{named}.quote"),
                            as_decimal(require(rate, "initial"), f"{named}.initial"),
                            as_decimal(require(rate, "maintenance"), f"{named}.maintenance"),
                        )
                        for rate, named in rates
                    ),
                    netting=as_value_enum(FxNetting, require(payload, "netting"), f"{at}.netting"),
                    threshold=as_decimal(require(payload, "threshold"), f"{at}.threshold"),
                    dealer_threshold=as_optional_decimal(
                        require(payload, "dealer_threshold"), f"{at}.dealer_threshold"
                    ),
                    minimum_transfer=as_decimal(
                        require(payload, "minimum_transfer"), f"{at}.minimum_transfer"
                    ),
                    rounding=as_decimal(require(payload, "rounding"), f"{at}.rounding"),
                    close_out=as_value_enum(
                        FxCloseOut, require(payload, "close_out"), f"{at}.close_out"
                    ),
                )
            )
        except PortfolioError as exc:
            raise StateDecodeError(f"{at} is not a margin agreement: {exc}") from exc
    return tuple(found)


def _posted(payload: Mapping[str, Any], account: Account) -> Mapping[str, Decimal]:
    """What each dealer holds, by the account's own agreements and within what is reserved."""

    posted = as_decimal_mapping(payload.get("posted", {}), "posted")
    dealers = {agreement.dealer: agreement.currency for agreement in account.agreements}
    if not dealers.keys() >= posted.keys():
        raise StateDecodeError(
            f"posted names {sorted(posted.keys() - dealers.keys())}, and the account has no margin "
            "agreement with them."
        )
    reserved = as_decimal_mapping(require(payload, "reserved"), "reserved")
    for currency in sorted({dealers[dealer] for dealer in posted}):
        held = posted_in(account.agreements, posted, currency)
        if reserved.get(currency, Decimal("0")) < held:
            raise StateDecodeError(
                f"reserved[{currency}] does not count the {held} {currency} posted as margin."
            )
    return posted


def _haircuts(value: Any, where: str) -> tuple[tuple[str, Decimal], ...]:
    """An account's ``haircuts`` as a payload holds them; none where it holds none (ADR-0128)."""

    if value is None:
        return ()
    stated = []
    for index, item in enumerate(as_sequence(value, where)):
        pair = as_sequence(item, f"{where}[{index}]")
        if len(pair) != 2:
            raise StateDecodeError(f"{where}[{index}] is a currency and a fraction, got {pair!r}.")
        stated.append((as_str(pair[0], f"{where}[{index}]"),
                       as_decimal(pair[1], f"{where}[{index}]")))  # fmt: skip
    return tuple(stated)


def account_from(value: Any, where: str) -> Account:
    """The account a payload holds at ``where``: a portfolio's own, or a run configuration's.

    Raises:
        StateDecodeError: If it is not an account, or states margin agreements no
            one account can. The field is named.
    """

    payload = as_mapping(value, where)
    units = _currency_units(require(payload, "currency_units"), f"{where}.currency_units")
    # Each written only when stated (ADR-0084, ADR-0085): absent states none.
    forwards = _forward_valuation(payload.get("forwards"), f"{where}.forwards")
    agreements = _margin_agreements(payload.get("agreements"), f"{where}.agreements")
    try:
        return Account(
            account_id=as_str(require(payload, "account_id"), f"{where}.account_id"),
            base_currency=as_str(require(payload, "base_currency"), f"{where}.base_currency"),
            name=as_str(require(payload, "name"), f"{where}.name"),
            created_at=as_instant(require(payload, "created_at"), f"{where}.created_at"),
            status=as_str(require(payload, "status"), f"{where}.status"),
            metadata=dict(as_mapping(require(payload, "metadata"), f"{where}.metadata")),
            currency_units=units,
            forwards=forwards,
            agreements=agreements,
            haircuts=_haircuts(payload.get("haircuts"), f"{where}.haircuts"),
        )
    except (ArithmeticError, PortfolioError, UnknownCurrencyUnitsError) as exc:
        # Arithmetic's is a rounding too large for any amount here, and the last a dealer's
        # currency whose minor unit nobody stated (V44-F67).
        raise StateDecodeError(f"{where} is not an account: {exc or repr(exc)}") from exc


def _position(value: Any, index: int) -> Position:
    where = f"positions[{index}]"
    payload = as_mapping(value, where)
    try:
        return Position(
            asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
            quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
            average_cost=as_decimal(require(payload, "average_cost"), f"{where}.average_cost"),
            market_price=as_decimal(require(payload, "market_price"), f"{where}.market_price"),
            realized_pnl=as_decimal(require(payload, "realized_pnl"), f"{where}.realized_pnl"),
            currency=as_str(require(payload, "currency"), f"{where}.currency"),
            last_updated=as_instant(require(payload, "last_updated"), f"{where}.last_updated"),
            cost_basis=as_optional_decimal(require(payload, "cost_basis"), f"{where}.cost_basis"),
            opened_at=_optional_instant(require(payload, "opened_at"), f"{where}.opened_at"),
            minor_units=_optional_int(require(payload, "minor_units"), f"{where}.minor_units"),
            economics=_economics(require(payload, "economics"), f"{where}.economics"),
        )
    except PortfolioError as exc:
        # Well-formed fields no position can have: the position's refusal, as
        # this decoder's (v4.4, V44-F09).
        raise StateDecodeError(f"{where} is not a position: {exc}") from exc


def _economics(value: Any, where: str) -> InstrumentEconomics | None:
    """The economics a position is booked by, or ``None`` for a fully paid unit of one."""

    if value is None:
        return None
    try:
        return economics_from_primitives(value, where)
    except ConventionError as exc:
        # An input refusal or a violation -- a lot that is not one, say -- both
        # say the payload holds no economics (v4.4, V44-F09).
        raise StateDecodeError(f"{where} are not an instrument's economics: {exc}") from exc


def _optional_int(value: Any, field_name: str) -> int | None:
    """An integer, or ``None`` for a hand-built position that left it to ISO 4217."""

    if value is None:
        return None
    return as_int(value, field_name)


def _optional_instant(value: Any, field_name: str) -> float | None:
    """An instant, or ``None`` for a position whose open time was never recorded."""

    return None if value is None else as_instant(value, field_name)


def _metadata(value: Any, where: str) -> dict[str, Any]:
    """A ledger entry's metadata, as it was recorded: free text, but for its instants.

    What a pending payment is rebuilt from -- its cash, its dates, its parts -- is held to
    being that (V44-F67).

    A migration restates those, and the instant in each key an amendment is
    matched by, so a payment is named after it as its entry is (ADR-0092).
    """

    metadata = dict(as_mapping(value, where))
    for name in _RECORDED_INSTANTS:
        if name in metadata:
            metadata[name] = as_instant(metadata[name], f"{where}.{name}")
    for name in metadata.keys() & _READ_AS.keys():
        # Kept as it was written, and held to what the pending cash is rebuilt from it as.
        _READ_AS[name](metadata[name], f"{where}.{name}")
    if restated():
        for name in (ENTITLEMENT, DELIVERY_OF):
            if name in metadata:
                holding, _, instant = str(metadata[name]).rpartition("|")
                try:
                    at = stated_instant(read_instant(instant))
                except ValueError:
                    raise StateDecodeError(
                        f"{where}.{name} names no instant: {metadata[name]!r}"
                    ) from None
                metadata[name] = entitlement_key(holding, at)
    return metadata


def _transaction(value: Any, index: int) -> Transaction:
    where = f"transactions[{index}]"
    payload = as_mapping(value, where)
    return Transaction(
        transaction_id=as_str(require(payload, "transaction_id"), f"{where}.transaction_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        account_id=as_str(require(payload, "account_id"), f"{where}.account_id"),
        type=as_named_enum(TransactionType, require(payload, "type"), f"{where}.type"),
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        commission=as_decimal(require(payload, "commission"), f"{where}.commission"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        metadata=_metadata(require(payload, "metadata"), f"{where}.metadata"),
    )


def _event(value: Any, index: int) -> PortfolioEventRecord:
    where = f"events[{index}]"
    record = as_mapping(value, where)
    event_type = as_str(require(record, "event_type"), f"{where}.event_type")
    cls = _EVENT_TYPES.get(event_type)
    if cls is None:
        known = ", ".join(sorted(_EVENT_TYPES))
        raise StateDecodeError(
            f"{where}.event_type is not a portfolio event: {event_type!r}; expected one of {known}"
        )

    payload = as_mapping(require(record, "event"), f"{where}.event")
    kwargs: dict[str, Any] = {}
    for member in fields(cls):
        raw = require(payload, member.name)
        decoder = _EVENT_FIELD_DECODERS.get(member.name)
        kwargs[member.name] = (
            decoder(raw, f"{where}.{member.name}")
            if decoder is not None
            else as_str(raw, f"{where}.{member.name}")
        )
    return PortfolioEventRecord(event_type, cls(**kwargs))


def _indexed(payload: Mapping[str, Any], key: str) -> Sequence[Any]:
    return as_sequence(require(payload, key), key)


def _whole_minor_units(amount: Any, units: int) -> bool:
    try:
        value = Decimal(str(amount))
    except ArithmeticError:
        return False
    return value.is_finite() and value == value.quantize(Decimal(1).scaleb(-units))


def _v3_to_v4(payload: dict[str, Any]) -> dict[str, Any]:
    """Record the minor units a version-3 book was kept at.

    Version 3 rounded every currency to ``0.01``. That is exact for every ISO
    currency with two or more decimals, so their amounts carry over unchanged
    and each position records ISO's figure. A currency outside ISO 4217 was
    booked at a cent by the v3 writer, so the upgraded account **declares** it
    with two decimals -- what the payload already meant, not a guess. A
    currency ISO gives fewer than two decimals (JPY, KRW, CLP, ...) is exact at
    its own unit only if every amount the book holds in it is a whole number of
    that unit; a book that holds fractional yen is refused, because no v3.10
    book can represent it and rounding it here would change recorded money.
    """

    account = as_mapping(payload.get("account"), "account")
    declared = declared_units_of_v3_book(payload)

    def at_unit(currency: str, amount: Any) -> Any:
        # Whole amounts in a currency with fewer than two decimals are restated
        # at that currency's own exponent ("150.00" JPY becomes "150"): the
        # same number, without the two decimals the currency does not have.
        standard = ISO_4217_MINOR_UNITS.get(currency)
        if amount is None or standard is None or standard >= 2:
            return amount
        return str(Decimal(str(amount)).quantize(Decimal(1).scaleb(-standard)))

    upgraded = dict(payload)
    upgraded["account"] = {**account, "currency_units": declared}
    for key in ("balances", "reserved", "realized_pnl", "commission_paid"):
        upgraded[key] = {
            currency: at_unit(currency, amount) for currency, amount in payload[key].items()
        }
    upgraded["positions"] = [
        {
            **position,
            "cost_basis": at_unit(position["currency"], position["cost_basis"]),
            "realized_pnl": at_unit(position["currency"], position["realized_pnl"]),
            "minor_units": declared.get(
                position["currency"], ISO_4217_MINOR_UNITS.get(position["currency"])
            ),
        }
        for position in payload.get("positions", [])
    ]
    # v3.9 re-marked every held position on every market event, so every one is
    # pending: the resumed run's next event re-marks them all, as v3.9's would.
    upgraded["pending_marks"] = sorted(
        {str(position["asset_id"]) for position in payload.get("positions", [])}
    )
    return upgraded


def declared_units_of_v3_book(payload: Mapping[str, Any]) -> dict[str, int]:
    """The currency units a version-3 portfolio payload was kept at, or refuse.

    Shared with the pipeline snapshot's upgrade, whose configuration names the
    same account and must declare the same units. See :func:`_v3_to_v4`.

    Raises:
        SchemaUpgradeRefused: If the book holds amounts no v3.10 book can
            represent, or a currency code this build cannot name.
    """

    currencies: dict[str, list[tuple[str, Any]]] = {}

    def note(currency: Any, where: str, amount: Any) -> None:
        currencies.setdefault(as_str(currency, where), []).append((where, amount))

    for key in ("balances", "reserved", "realized_pnl", "commission_paid"):
        for currency, amount in as_mapping(payload.get(key, {}), key).items():
            note(currency, f"{key}[{currency}]", amount)
    for index, position in enumerate(as_sequence(payload.get("positions", []), "positions")):
        entry = as_mapping(position, f"positions[{index}]")
        held_in = entry.get("currency")
        note(held_in, f"positions[{index}].cost_basis", entry.get("cost_basis"))
        note(held_in, f"positions[{index}].realized_pnl", entry.get("realized_pnl"))

    declared: dict[str, int] = {}
    for currency, amounts in sorted(currencies.items()):
        standard = ISO_4217_MINOR_UNITS.get(currency)
        if standard is None:
            declared[currency] = 2
            continue
        if standard >= 2:
            continue
        inexact = [
            where
            for where, amount in amounts
            if amount is not None and not _whole_minor_units(amount, standard)
        ]
        if inexact:
            raise SchemaUpgradeRefused(
                f"This version-3 portfolio holds {currency} amounts that are not whole "
                f"{currency} minor units ({', '.join(inexact)}). ISO 4217 gives {currency} "
                f"{standard} decimal places; a v3.10 book is kept at that unit, and rounding "
                "these here would change recorded money. Read the payload with v3.9, or "
                "re-run from the source data."
            )
    try:
        CurrencyUnits(declared)
    except AlphaLabValidationError as exc:
        raise SchemaUpgradeRefused(
            f"This version-3 portfolio settles a currency this build cannot name: {exc}"
        ) from exc
    return declared


def _v4_to_v5(payload: dict[str, Any]) -> dict[str, Any]:
    """A version-4 position was booked as a fully paid unit of one: ``economics: null``."""

    positions = [
        {**position, "economics": None} if isinstance(position, dict) else position
        for position in payload.get("positions", ())
    ]
    return {**payload, "positions": positions}


#: How every portfolio payload a release has written is read by this one.
PORTFOLIO_SCHEMA_HISTORY = SchemaHistory(
    subsystem=_SUBSYSTEM,
    current=PORTFOLIO_SNAPSHOT_SCHEMA,
    steps=(
        SchemaStep(
            1,
            "version 2 recorded each position's opened_at",
            refusal=(
                "a version-1 payload does not record when a position opened, and its "
                "last_updated is the last mark -- no honest holding period can be derived. "
                "Read it with v2.5."
            ),
        ),
        SchemaStep(
            2,
            "version 3 recorded realized P&L and commission per currency",
            refusal=(
                "a version-2 payload records realized P&L as a bare number in no currency, "
                "and choosing one for it would be a guess about money. Read it with v2.16."
            ),
        ),
        SchemaStep(
            3,
            "version 4 records the minor units money is booked at, and the pending marks",
            upgrade=_v3_to_v4,
            adds=("pending_marks", "account.currency_units", "positions[].minor_units"),
        ),
        SchemaStep(
            4,
            "version 5 records the economics each position is booked by",
            upgrade=_v4_to_v5,
            adds=("positions[].economics",),
        ),
        SchemaStep(
            5,
            "version 6 records how the account values its forwards before they settle, and the "
            "margin agreements it deals them under, and may state an instant as a count of whole "
            "nanoseconds, written only when it needs to; a version-5 account states neither, "
            "which is what it already meant, and its every instant is decimal seconds",
            upgrade=lambda payload: payload,
            in_place=False,
        ),
        SchemaStep(
            6,
            "version 7 records positions in contracts whose value is no multiple of their price, "
            "written only when it holds one, or what a holding earned that is paid on a later "
            "day; no earlier book held either",
            upgrade=lambda payload: payload,
            in_place=False,
        ),
    ),
)


def _currency_units(value: Any, where: str) -> CurrencyUnits:
    payload = as_mapping(value, where)
    try:
        return CurrencyUnits(
            {
                as_str(currency, f"{where} key"): as_int(units, f"{where}[{currency}]")
                for currency, units in payload.items()
            }
        )
    except AlphaLabValidationError as exc:
        raise StateDecodeError(f"{where} is not a valid set of currency units: {exc}") from exc


def from_primitives(payload: Mapping[str, Any]) -> PortfolioSnapshot:
    """Decode a JSON-decoded snapshot payload back into :class:`PortfolioSnapshot`.

    A payload written by an earlier release is first brought to the current
    version by :data:`PORTFOLIO_SCHEMA_HISTORY`.

    Raises:
        StateDecodeError: If the payload is not an object, declares a schema
            version this build does not read, is missing a field, or holds a
            value of the wrong type. The message names the field.
        SchemaUpgradeRefused: If it declares an earlier version no honest
            upgrade exists from.
    """

    return _decoded(payload)


def _decoded(payload: Mapping[str, Any], *, merged: bool = False) -> PortfolioSnapshot:
    """:func:`from_primitives`; ``merged`` for a payload a chain of checkpoints was put into."""

    payload = as_mapping(payload, "portfolio snapshot")
    payload, version = PORTFOLIO_SCHEMA_HISTORY.read(payload)
    account = account_from(require(payload, "account"), "account")
    positions = tuple(
        _position(item, index) for index, item in enumerate(_indexed(payload, "positions"))
    )

    snapshot = PortfolioSnapshot(
        account=account,
        balances=as_decimal_mapping(require(payload, "balances"), "balances"),
        reserved=as_decimal_mapping(require(payload, "reserved"), "reserved"),
        positions=positions,
        transactions=tuple(
            _transaction(item, index)
            for index, item in enumerate(_indexed(payload, "transactions"))
        ),
        events=tuple(_event(item, index) for index, item in enumerate(_indexed(payload, "events"))),
        realized_pnl=as_decimal_mapping(require(payload, "realized_pnl"), "realized_pnl"),
        commission_paid=as_decimal_mapping(require(payload, "commission_paid"), "commission_paid"),
        pending_marks=_pending_marks(payload, positions),
        posted=_posted(payload, account),
    )
    counted = _counted(snapshot)
    written = _written_version(account, positions, counted, snapshot.transactions)
    require_written_version(
        _SUBSYSTEM,
        version,
        written,
        current=PORTFOLIO_SNAPSHOT_SCHEMA,
        earliest=_WITHOUT_FORWARDS,
        counted=counted,
        subject="its account",
        merged=merged,
        counts_from=_FORWARDS,
    )
    return replace(snapshot, schema_version=written)


def _pending_marks(payload: Mapping[str, Any], positions: tuple[Position, ...]) -> tuple[str, ...]:
    """The fill-priced positions awaiting a market mark: held ones, each once, sorted.

    Until v4.5 the name of a holding an exchange had taken away stayed among them, and the book
    was then written and could not be read (V45-F58). There is nothing of it to mark: it is let go.
    """

    marks = tuple(
        as_str(item, f"pending_marks[{index}]")
        for index, item in enumerate(
            as_sequence(require(payload, "pending_marks"), "pending_marks")
        )
    )
    held = {position.asset_id for position in positions}
    if list(marks) != sorted(set(marks)):
        raise StateDecodeError(
            f"pending_marks must list positions, each once and sorted; got {list(marks)}."
        )
    return tuple(asset for asset in marks if asset in held)
