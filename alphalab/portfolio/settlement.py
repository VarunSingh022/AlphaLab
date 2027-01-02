"""Settlement-date accounting: what a trade owes or is owed, and when it settles (ledger FUT-015).

The portfolio books trade-date: a fill moves the position and the cash at its
instant, as every fill always has. A market whose trades settle after the trade
-- T+1, T+2, a delivery days later -- moves the money on its settlement date,
and until then a sale's proceeds are a receivable, not cash a run may spend.

An instrument declares that by its record's
:attr:`~alphalab.instrument.record.InstrumentRecord.settlement` rule; the
execution path computes each of its fills' settlement instant from the rule and
the listing venue's declared calendar -- holidays and weekends included, in the
venue's own time zone -- and books it on the fill's
:class:`~alphalab.portfolio.transaction.Transaction` as metadata
(:data:`SETTLES_AT`, :data:`SETTLEMENT_CASH`). The ledger is persisted with the
run, so what is unsettled at any instant follows from it exactly, in a backtest,
a replay and a restored run alike; the :class:`PendingSettlement` index on the
portfolio state is derived from it and rebuilt on restore.

Nothing settles twice and nothing is processed: an obligation is settled once
its instant has passed, a fact of the clock rather than an event that could be
applied twice. A trade in an instrument that declares no rule settles at its
trade, as every trade did before v4.2.0, and writes no metadata -- so a run of
such instruments records exactly what it did.

* **Trade-date cash** is the cash ledger's balance.
* **Unsettled credits** are sale proceeds not yet received; **unsettled debits**
  purchase costs not yet paid -- already out of trade-date cash.
* **Settled cash** is trade-date cash less unsettled credits plus unsettled
  debits: what the account's bank balance holds.
* **Available cash** -- what buying power is -- is trade-date cash less unsettled
  credits: a purchase's cost is committed the moment it trades, a sale's
  proceeds are spendable only once they arrive.

A corporate action's payment can be amended after it is booked (FUT-034, phase
4): delayed, failed, corrected, reversed or replaced by the issuer's later word.
Each amendment is a ledger transaction of its own, naming the entitlement it
amends and the pending entries it re-dates or closes, so the original stays as
booked, the index a restore rebuilds equals the one a run kept, and
:func:`entitlements` reconciles each payment from the ledger alone.

An exchange's legs may be delivered after its effective instant (FUT-037,
phase 5): each undelivered leg is a ledger transaction of its own (:data:`DELIVERS`)
whose units are pending until their delivery instant, under a declared
:class:`DeliveryConvention` -- by default neither sellable nor collateral
until they arrive.

An FX deal (v4.3.0, ADR-0067) moves two currencies and no position: each
currency's leg is a ledger transaction of its own (``FX_LEG``), its cash
pending until the deal's value date, and both legs name the deal
(:data:`FX_DEAL`) and its value date (:data:`VALUE_DATE`).

A non-deliverable forward moves no currency at its trade but its commission.
Its deal is one ``FX_LEG`` recording what its fixing needs -- the notional,
the rate, the fixing date and the settlement currency -- and it stays pending,
whatever the clock says, until its fixing is booked: a second ``FX_LEG``, the
difference in the settlement currency, pending to the value date
(:func:`fixed_pending`). So a deal that reaches its value date unfixed is still
on the index, for the run to refuse.

An account that values its forwards before they settle (v4.4, ADR-0084) records
at each such deal what valuing it needs (:data:`FORWARD_BASE`,
:data:`FORWARD_QUOTE`, :data:`FORWARD_QUOTE_CASH`), and its pending entry carries
it (:func:`valued_forward`), so a restored run values what the run it was taken
from did. An account that states no policy records none of them.

A forward dealt under a margin agreement (v4.4, ADR-0085) names it on each of
its ledger entries (:data:`FX_AGREEMENT`) and records each strategy's part of it
(:data:`FX_PARTS`). Until its value date it is owed, not paid for: what holds it
is the margin posted against it, which :attr:`CashPosition.posted` counts.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from typing import Any, Final

from alphalab.common.instant import instant_key, read_instant
from alphalab.portfolio.forwards import UnsettledForward
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType

__all__ = [
    "AFFECTS",
    "DELIVERS",
    "DELIVERY_BASIS",
    "DELIVERY_OF",
    "DELIVERY_PARTS",
    "DELIVERY_TERMS",
    "ENTITLEMENT",
    "FORWARD_BASE",
    "FORWARD_QUOTE",
    "FORWARD_QUOTE_CASH",
    "FX_AGREEMENT",
    "FX_DEAL",
    "FX_PARTS",
    "NDF_FIXED_AS_OF",
    "NDF_FIXES_ON",
    "NDF_FIXING",
    "NDF_NOTIONAL",
    "NDF_RATE",
    "NDF_SETTLES_IN",
    "NDF_SOURCE",
    "PAYMENT_CHANGE",
    "SETTLEMENT_CASH",
    "SETTLES_AT",
    "VALUE_DATE",
    "CashPosition",
    "DeliveryConvention",
    "Entitlement",
    "EntitlementStatus",
    "PaymentChange",
    "PendingSettlement",
    "amend_pending",
    "entitlement_key",
    "entitlements",
    "fixed_pending",
    "payment_chain",
    "pending_from",
    "settle_pending",
    "valued_forward",
]

#: The transaction metadata key a fill's settlement instant is booked under.
SETTLES_AT: Final = "settles_at"
#: The metadata key of the cash the fill moves, signed: positive received.
SETTLEMENT_CASH: Final = "settlement_cash"
#: The metadata key naming the entitlement an amendment amends (FUT-034):
#: :func:`entitlement_key` of the holding and the action's effective instant.
ENTITLEMENT: Final = "entitlement"
#: The metadata key naming the amendment's :class:`PaymentChange`, by name.
PAYMENT_CHANGE: Final = "payment_change"
#: The metadata key of the ledger transactions whose pending cash an amendment
#: re-dates or closes, comma-separated.
AFFECTS: Final = "affects"
#: The metadata key of an exchange leg's units delivered after its effective
#: instant (FUT-037): the units, signed; a correction books its own difference.
DELIVERS: Final = "delivers"
#: The metadata key naming the exchange a delivery or its amendment is of:
#: :func:`entitlement_key` of the holding and the effective instant.
DELIVERY_OF: Final = "delivery_of"
#: The metadata key of each strategy's part of a delivery, "sid=units;...".
DELIVERY_PARTS: Final = "delivery_parts"
#: The metadata key of the basis a delivery's units carry.
DELIVERY_BASIS: Final = "delivery_basis"
#: The metadata key of a delivery's convention: "sellable", "collateral", both or neither.
DELIVERY_TERMS: Final = "delivery_terms"
#: The metadata key naming the FX deal a leg belongs to: its base leg's
#: transaction id, on both legs (v4.3.0, ADR-0067).
FX_DEAL: Final = "fx_deal"
#: The metadata key of an FX deal's value date, ISO 8601, on both legs.
VALUE_DATE: Final = "value_date"
#: An NDF's deal: its notional, signed, a purchase of the base positive.
NDF_NOTIONAL: Final = "ndf_notional"
#: An NDF's deal: its contract rate, quote per unit of base.
NDF_RATE: Final = "ndf_rate"
#: An NDF's deal: its fixing date, ISO 8601.
NDF_FIXES_ON: Final = "ndf_fixes_on"
#: An NDF's deal: the one currency its difference is paid in.
NDF_SETTLES_IN: Final = "ndf_settles_in"
#: An NDF's fixing: the supplied rate it was fixed at.
NDF_FIXING: Final = "ndf_fixing"
#: An NDF's fixing: the named source of that rate.
NDF_SOURCE: Final = "ndf_source"
#: An NDF's fixing: when the rate was true, in Unix seconds.
NDF_FIXED_AS_OF: Final = "ndf_fixed_as_of"
#: A forward its account values before it settles (v4.4, ADR-0084), or deals on
#: margin (ADR-0085): the currency bought or sold forward. On an NDF's deal, or a
#: deliverable's base leg.
FORWARD_BASE: Final = "forward_base"
#: The same forward: the currency its rate is in.
FORWARD_QUOTE: Final = "forward_quote"
#: The same forward, when deliverable: the quote currency its other leg moves,
#: signed as cash is and without its commission.
FORWARD_QUOTE_CASH: Final = "forward_quote_cash"
#: The metadata key naming the margin agreement a forward was dealt under, by its
#: dealer (v4.4, ADR-0085): on both its legs, an NDF's deal and its fixing.
FX_AGREEMENT: Final = "fx_agreement"
#: The metadata key of each strategy's part of a forward dealt on margin, in units
#: of its base, signed: ``{strategy_id: units}``. On its base leg, or an NDF's deal.
FX_PARTS: Final = "fx_parts"


@dataclass(frozen=True, slots=True)
class DeliveryConvention:
    """What undelivered units may do before they arrive (FUT-037, phase 5).

    A market's or a custodian's convention, declared: nothing is assumed. By
    default an entitlement to units is held -- valued, and the holder's -- but
    neither sold nor counted as collateral until delivered.

    Attributes:
        sellable: Whether the units may be sold before delivery, as on a market
            trading them when issued.
        collateral: Whether margin equity counts them before delivery.
    """

    sellable: bool = False
    collateral: bool = False

    @property
    def terms(self) -> str:
        """The convention as the ledger records it."""

        return ",".join(
            name
            for name, on in (("sellable", self.sellable), ("collateral", self.collateral))
            if on
        )


def _is_delivery(transaction: Transaction) -> bool:
    return DELIVERS in transaction.metadata or DELIVERY_OF in transaction.metadata


class PaymentChange(Enum):
    """What an issuer's later word does to a corporate action's payment (FUT-034, phase 4)."""

    #: Not paid when declared: the payment is expected at a later instant.
    DELAYED = auto()
    #: Will not be paid: the entitlement is written off, never settled cash.
    FAILED = auto()
    #: Paid at another amount per unit held: the difference is booked.
    CORRECTED = auto()
    #: Paid, then clawed back.
    REVERSED = auto()
    #: Paid instead in another currency, at its own amount and instant.
    REPLACED = auto()


#: The changes after which nothing more may amend a payment.
_TERMINAL: Final = frozenset({PaymentChange.FAILED.name, PaymentChange.REVERSED.name})
#: The changes that close the pending cash they affect.
_CLOSING: Final = frozenset(
    {PaymentChange.FAILED.name, PaymentChange.REVERSED.name, PaymentChange.REPLACED.name}
)


def entitlement_key(holding: str, effective_at: float) -> str:
    """The key amendments name a corporate action's entitlement by: holding and instant."""

    return f"{holding}|{instant_key(effective_at)}"


class EntitlementStatus(Enum):
    """Where one currency's payment of a corporate action stands."""

    PENDING = auto()
    PAID = auto()
    FAILED = auto()
    REVERSED = auto()
    #: Moved to another currency's payment.
    REPLACED = auto()


@dataclass(frozen=True, slots=True)
class Entitlement:
    """One currency's payment of a corporate action, reconciled from the ledger (FUT-034).

    Attributes:
        holding: The holding the action exchanged.
        effective_at: The action's effective instant.
        currency: The payment's currency.
        declared: What the action booked in it at its effective instant (zero for
            a payment a replacement opened in it).
        owed: What is owed in it now, after every amendment: signed, received
            positive.
        pending: What of it is unsettled at the instant reconciled at.
        settles_at: When the unsettled part is paid, or ``None``.
        status: Where it stands.
        changes: The amendments made to it, in order.
        transaction_ids: Every ledger transaction that booked or amended it.
    """

    holding: str
    effective_at: float
    currency: str
    declared: Decimal
    owed: Decimal
    pending: Decimal
    settles_at: float | None
    status: EntitlementStatus
    changes: tuple[PaymentChange, ...]
    transaction_ids: tuple[str, ...]


_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class PendingSettlement:
    """One fill whose cash and units have not settled yet.

    Attributes:
        transaction_id: The fill's ledger transaction.
        asset_id: What it traded.
        currency: What its cash is in.
        cash: The cash it moves, signed: positive received (a sale's proceeds),
            negative paid (a purchase's cost), commission included.
        quantity: The units it moves, signed: positive received.
        traded_at: The trade instant.
        settles_at: The settlement instant, by its instrument's declared rule and
            its venue's calendar.
        delivery: For an exchange's units delivered later (FUT-037), its
            convention's terms -- "" for neither sellable nor collateral; ``None``
            for a fill's or a payment's settlement.
        fixes_on: For a non-deliverable forward not yet fixed, its fixing date
            (v4.3.0, ADR-0067). It stays pending until its fixing is booked,
            whatever the clock says. ``None`` for anything else.
        forward: The deal, for a forward its account values before it settles
            (v4.4, ADR-0084) or deals on margin (ADR-0085): an unfixed NDF, or a
            deliverable's base leg. ``None`` for anything else, and for every
            forward of an account that states neither.
        agreement: The dealer whose margin agreement the deal is under (v4.4,
            ADR-0085), on each of its entries, or ``None``.
        parts: Each strategy's part of that deal's notional, signed, in strategy
            order, on the entry that carries :attr:`forward`.
    """

    transaction_id: str
    asset_id: str
    currency: str
    cash: Decimal
    quantity: Decimal
    traded_at: float
    settles_at: float
    delivery: str | None = None
    fixes_on: date | None = None
    forward: UnsettledForward | None = None
    agreement: str | None = None
    parts: tuple[tuple[str, Decimal], ...] = ()

    def pending_at(self, at: float) -> bool:
        """Whether it is still unsettled at ``at``: an unfixed NDF always is."""

        return self.fixes_on is not None or self.settles_at > at


@dataclass(frozen=True, slots=True)
class CashPosition:
    """One currency's cash, trade-date and settled, at one instant.

    Attributes:
        currency: The currency.
        trade_date: The cash ledger's balance -- every fill booked at its trade.
        unsettled_credits: Proceeds traded and not yet received.
        unsettled_debits: Costs traded and not yet paid, as a positive figure.
        posted: What FX dealers hold of it as margin (v4.4, ADR-0085); negative
            for dealers' cash the account holds.
    """

    currency: str
    trade_date: Decimal
    unsettled_credits: Decimal
    unsettled_debits: Decimal
    posted: Decimal = _ZERO

    @property
    def settled(self) -> Decimal:
        """What the account's bank holds: trade-date cash undone by what has not moved.

        Less what is posted as margin, which a dealer holds.
        """

        return self.trade_date - self.unsettled_credits + self.unsettled_debits - self.posted

    @property
    def available(self) -> Decimal:
        """What may be spent: trade-date cash less what has not arrived and what is posted."""

        return self.trade_date - self.unsettled_credits - self.posted


class _Unsettled(tuple[PendingSettlement, ...]):
    """The pending entries, and what was last read from all of them (v4.4).

    A tuple of them, equal to any other and used as one. A run asks the same few
    questions of every entry on every record -- whether one has settled, what they
    move and when -- and a book with thousands of trades to settle answered each by
    reading them all again. The answers stay with the entries instead, and a longer
    index is answered from the shorter one's answer and the entries since
    (:meth:`read`).

    Attributes:
        settles: The first instant one of them settles at; infinity for none.
        oldest: The first one traded, or ``None`` for none.
        delivers: Whether one is an exchange's units, delivered later (FUT-037).
        fixes_by: The first value date of an NDF not yet fixed (ADR-0067); infinity for none.
        answers: What a reader elsewhere worked out from the first of them, by its name: from
            how many, by what, and the answer.
    """

    settles: float
    oldest: PendingSettlement | None
    delivers: bool
    fixes_by: float
    answers: dict[str, tuple[int, object, Any]]

    @classmethod
    def of(cls, entries: Iterable[PendingSettlement]) -> _Unsettled:
        """The index of ``entries``, each of them read once."""

        index = cls(entries)
        index.settles = min(map(_settles, index), default=math.inf)
        index.oldest = min(index, key=_traded, default=None)
        index.delivers = any(entry.delivery is not None for entry in index)
        index.fixes_by = min(map(_fixes_by, index), default=math.inf)
        index.answers = {}
        return index

    def grown(self, new: PendingSettlement) -> _Unsettled:
        """The index with ``new`` after its entries."""

        # One tuple added to another copies the entries once; ``(*self, new)`` copies them
        # to a list and from there to a tuple. This class then copies them for itself.
        index = _Unsettled(tuple.__add__(self, (new,)))
        index.settles = min(self.settles, _settles(new))
        index.oldest = new if self.oldest is None else min(self.oldest, new, key=_traded)
        index.delivers = self.delivers or new.delivery is not None
        index.fixes_by = min(self.fixes_by, _fixes_by(new))
        # Each says how many entries it is of, so what is added since is what it lacks. A deal in
        # two currencies adds two, and no reader asks between them (v4.5, V45-F66).
        index.answers = self.answers.copy()
        return index

    def read[Answer](
        self,
        name: str,
        by: object,
        more: Callable[[Answer | None, Iterable[PendingSettlement]], Answer],
    ) -> Answer:
        """What ``more`` makes of all the entries, kept under ``name`` while ``by`` is the same.

        ``more`` takes what it made of the first of them, or ``None`` for none yet, and the
        entries since.
        """

        kept = self.answers.get(name)
        if kept is None or kept[1] != by:
            found = more(None, self)
        elif kept[0] == len(self):
            answer: Answer = kept[2]
            return answer
        else:
            found = more(kept[2], self[kept[0] :])
        self.answers[name] = (len(self), by, found)
        return found

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled as its entries, which are all it says."""

        return _Unsettled.of, (tuple(self),)


def _settles(entry: PendingSettlement) -> float:
    """When the clock settles ``entry``: never, for an NDF until its fixing is booked."""

    return math.inf if entry.fixes_on is not None else entry.settles_at


def _fixes_by(entry: PendingSettlement) -> float:
    """The value date an NDF has to be fixed by: never, for an entry that is not one unfixed."""

    return math.inf if entry.fixes_on is None else entry.settles_at


def _traded(entry: PendingSettlement) -> float:
    return entry.traded_at


def _indexed(pending: tuple[PendingSettlement, ...]) -> _Unsettled:
    """``pending`` as the index a run keeps: itself, when it is one."""

    return pending if isinstance(pending, _Unsettled) else _Unsettled.of(pending)


def settle_pending(
    pending: tuple[PendingSettlement, ...], at: float, new: PendingSettlement | None = None
) -> tuple[PendingSettlement, ...]:
    """``pending`` without what has settled by ``at``, and with ``new``, if it is pending.

    The one rule the index is kept by, at every fill and on every rebuild, so a
    restored index equals the one a run kept.
    """

    kept = _indexed(pending)
    if kept.settles <= at:
        kept = _Unsettled.of(entry for entry in kept if entry.pending_at(at))
    return kept.grown(new) if new is not None and new.pending_at(at) else kept


def fixed_pending(
    pending: tuple[PendingSettlement, ...], deal: str
) -> tuple[PendingSettlement, ...]:
    """``pending`` with the NDF ``deal`` fixed: from now on it settles at its value date.

    What it is worth is what its fixing booked, so nothing values it at a
    forward any more (ADR-0084), and nothing of it is left to margin or offset
    (ADR-0085). The one rule an NDF's fixing keeps the index by, live and on a
    rebuild, so a restored index equals the one a run kept (ADR-0067).
    """

    return _Unsettled.of(
        replace(entry, fixes_on=None, forward=None, parts=())
        if entry.transaction_id == deal
        else entry
        for entry in pending
    )


def valued_forward(transaction: Transaction) -> UnsettledForward | None:
    """The forward ``transaction`` deals, when its account values or margins it, or ``None``.

    Read from what the deal recorded, live and on a rebuild alike (ADR-0084,
    ADR-0085).
    """

    recorded = transaction.metadata
    base = recorded.get(FORWARD_BASE)
    if base is None:
        return None
    quote, value_date = str(recorded[FORWARD_QUOTE]), date.fromisoformat(str(recorded[VALUE_DATE]))
    if NDF_NOTIONAL in recorded:
        return UnsettledForward(
            str(base),
            quote,
            Decimal(str(recorded[NDF_NOTIONAL])),
            Decimal(str(recorded[NDF_RATE])),
            value_date,
            str(recorded[NDF_SETTLES_IN]),
            Decimal("0"),
        )
    return UnsettledForward(
        str(base),
        quote,
        transaction.quantity,  # the base leg's cash is the notional
        transaction.price,
        value_date,
        None,
        Decimal(str(recorded[FORWARD_QUOTE_CASH])),
    )


#: The ledger entries a pending settlement is booked by: a fill, an
#: exchange's cash paid after its instant (FUT-025), and an FX deal's legs.
_PENDING_TYPES: Final = frozenset(
    {
        TransactionType.BUY,
        TransactionType.SELL,
        TransactionType.EXCHANGE,
        TransactionType.FX_LEG,
    }
)
#: The ledger entries of what a holding earned or cost, which a statement may pay on a later day
#: (v4.5, ADR-0108): pending only where one says when.
_CASH_FLOWS: Final = frozenset(
    {
        TransactionType.DIVIDEND,
        TransactionType.INTEREST,
        TransactionType.FEE,
        TransactionType.FUNDING,
        TransactionType.PRINCIPAL,
    }
)
#: The ledger entries whose quantity is cash and which move no units.
_CASH_ONLY: Final = frozenset({TransactionType.EXCHANGE, TransactionType.FX_LEG}) | _CASH_FLOWS


def paid_later(transaction: Transaction) -> bool:
    """Whether ``transaction`` is cash a holding earned that is paid on another day (v4.5)."""

    return transaction.type in _CASH_FLOWS and SETTLES_AT in transaction.metadata


def settlement_entry(transaction: Transaction, settles_at: float) -> PendingSettlement:
    """``transaction``'s cash, pending until ``settles_at``: an FX leg's, live and rebuilt."""

    exchange = transaction.type in _CASH_ONLY
    cash = transaction.metadata.get(SETTLEMENT_CASH)
    fixes_on = transaction.metadata.get(NDF_FIXES_ON)
    delivered = transaction.metadata.get(DELIVERS)
    if delivered is not None:
        # Units an exchange delivers later (FUT-037): no cash, the units owed.
        return PendingSettlement(
            transaction.transaction_id,
            transaction.asset_id,
            transaction.currency,
            Decimal("0"),
            Decimal(str(delivered)),
            transaction.timestamp,
            settles_at,
            str(transaction.metadata.get(DELIVERY_TERMS, "")),
        )
    return PendingSettlement(
        transaction.transaction_id,
        transaction.asset_id,
        transaction.currency,
        # An exchange's cash, and an FX deal's leg, move no units: the
        # quantity is the cash.
        transaction.quantity if cash is None else Decimal(str(cash)),
        Decimal("0") if exchange else transaction.quantity,
        transaction.timestamp,
        settles_at,
        fixes_on=None if fixes_on is None else date.fromisoformat(str(fixes_on)),
        forward=valued_forward(transaction),
        agreement=transaction.metadata.get(FX_AGREEMENT),
        # In strategy order: a payload's keys come back sorted, whatever order
        # the deal recorded them in.
        parts=tuple(
            sorted((sid, Decimal(u)) for sid, u in transaction.metadata.get(FX_PARTS, {}).items())
        ),
    )


def amend_pending(
    pending: tuple[PendingSettlement, ...],
    amendment: Transaction,
    booked: Mapping[str, Transaction],
) -> tuple[PendingSettlement, ...]:
    """``pending`` as a payment amendment leaves it (FUT-034): re-dated, or closed.

    A delay re-dates each transaction it affects to its own settlement instant
    -- one already paid by the clock is pending again, since it was not paid --
    and a failure, a reversal or a replacement closes them: their cash never
    settles. ``booked`` holds the affected transactions, by id. The one rule a
    run and a restore keep the index by.
    """

    change = amendment.metadata.get(PAYMENT_CHANGE)
    affected = [i for i in str(amendment.metadata.get(AFFECTS, "")).split(",") if i]
    if change == PaymentChange.DELAYED.name:
        settles = read_instant(amendment.metadata[SETTLES_AT])
        kept = tuple(entry for entry in pending if entry.transaction_id not in affected)
        moved = (settlement_entry(booked[i], settles) for i in affected if i in booked)
        return _Unsettled.of((*kept, *moved))
    if change in _CLOSING:
        return _Unsettled.of(e for e in pending if e.transaction_id not in affected)
    return pending


def pending_from(transactions: Iterable[Transaction]) -> tuple[PendingSettlement, ...]:
    """The index a ledger implies: its fills replayed through :func:`settle_pending`, in order.

    A fill, an exchange's cash paid after its instant (FUT-025), an amendment
    of it (FUT-034), an FX deal's legs (ADR-0067), and a distribution paid after it was
    earned (ADR-0108) keep it.
    """

    pending: tuple[PendingSettlement, ...] = ()
    booked: dict[str, Transaction] = {}
    for transaction in transactions:
        if transaction.type not in _PENDING_TYPES and not paid_later(transaction):
            continue  # only what moves cash later keeps the index, live or rebuilt
        if transaction.type is TransactionType.EXCHANGE:
            booked[transaction.transaction_id] = transaction
            if PAYMENT_CHANGE in transaction.metadata:
                pending = amend_pending(
                    settle_pending(pending, transaction.timestamp), transaction, booked
                )
                if transaction.metadata[PAYMENT_CHANGE] == PaymentChange.DELAYED.name:
                    continue  # a delay moves no cash of its own
        if NDF_FIXING in transaction.metadata:
            # An NDF's fixing: its deal settles at its value date from now on.
            pending = fixed_pending(pending, str(transaction.metadata[FX_DEAL]))
        settles = transaction.metadata.get(SETTLES_AT)
        entry = None if settles is None else settlement_entry(transaction, read_instant(settles))
        pending = settle_pending(pending, transaction.timestamp, entry)
    return pending


def payment_chain(
    transactions: Iterable[Transaction], holding: str, effective_at: float, currency: str
) -> tuple[Transaction, ...]:
    """Every ledger transaction that booked or amended one currency's payment, in order."""

    key = entitlement_key(holding, effective_at)
    chain = []
    for transaction in transactions:
        if transaction.type is not TransactionType.EXCHANGE or transaction.currency != currency:
            continue
        named = transaction.metadata.get(ENTITLEMENT)
        if named == key or (
            named is None
            and transaction.asset_id == holding
            and transaction.timestamp == effective_at
        ):
            chain.append(transaction)
    return tuple(chain)


def entitlements(transactions: Iterable[Transaction], at: float) -> tuple[Entitlement, ...]:
    """Each corporate action's payment in each currency, reconciled at ``at`` (FUT-034).

    Read from the ledger alone, as it stood at ``at`` -- every action that moved
    cash, every amendment of it, and the pending index those imply -- so a
    payment is reconciled as of any instant, however far the run has gone
    since. Ordered by holding, effective instant and currency.
    """

    ledger = tuple(t for t in transactions if t.timestamp <= at)
    pending = pending_from(ledger)
    keys: dict[tuple[str, float, str], None] = {}
    for transaction in ledger:
        if transaction.type is not TransactionType.EXCHANGE or _is_delivery(transaction):
            continue
        named = transaction.metadata.get(ENTITLEMENT)
        if named is None:
            keys[(transaction.asset_id, transaction.timestamp, transaction.currency)] = None
        else:
            holding, _, instant = str(named).rpartition("|")
            keys[(holding, read_instant(instant), transaction.currency)] = None
    unsettled = {entry.transaction_id: entry for entry in pending if entry.pending_at(at)}
    found = []
    for holding, effective_at, currency in sorted(keys):
        chain = payment_chain(ledger, holding, effective_at, currency)
        changes = tuple(
            PaymentChange[t.metadata[PAYMENT_CHANGE]]
            for t in chain
            if PAYMENT_CHANGE in t.metadata and t.timestamp <= at
        )
        declared = sum((t.quantity for t in chain if ENTITLEMENT not in t.metadata), Decimal("0"))
        owed = sum((t.quantity for t in chain if t.timestamp <= at), Decimal("0"))
        waiting = [unsettled[t.transaction_id] for t in chain if t.transaction_id in unsettled]
        pending_cash = sum((entry.cash for entry in waiting), Decimal("0"))
        if PaymentChange.FAILED in changes:
            status = EntitlementStatus.FAILED
        elif PaymentChange.REVERSED in changes:
            status = EntitlementStatus.REVERSED
        elif waiting:
            status = EntitlementStatus.PENDING
        elif PaymentChange.REPLACED in changes and owed == 0:
            status = EntitlementStatus.REPLACED
        else:
            status = EntitlementStatus.PAID
        found.append(
            Entitlement(
                holding,
                effective_at,
                currency,
                declared,
                owed,
                pending_cash,
                max((entry.settles_at for entry in waiting), default=None),
                status,
                changes,
                tuple(t.transaction_id for t in chain),
            )
        )
    return tuple(found)
