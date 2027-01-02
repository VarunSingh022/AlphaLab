"""Core domain enumerations.

:class:`OrderType` and :class:`TimeInForce` are defined in
:mod:`alphalab.common.order_terms` since v3.11 and re-exported here: a strategy
states an order's terms on its intent, and the strategy package imports nothing
but ``alphalab.common``. They are the same classes.
"""

from enum import StrEnum, unique

from alphalab.common.order_terms import OrderType, TimeInForce

__all__ = [
    "AssetType",
    "EventType",
    "OrderStatus",
    "OrderType",
    "Side",
    "TimeInForce",
]


@unique
class Side(StrEnum):
    """Order and execution direction."""

    BUY = "buy"
    SELL = "sell"


@unique
class OrderStatus(StrEnum):
    """Canonical lifecycle status values for orders."""

    NEW = "new"
    PENDING = "pending"
    ACCEPTED = "accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCEL_PENDING = "cancel_pending"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


@unique
class AssetType(StrEnum):
    """Supported financial instrument categories."""

    EQUITY = "equity"
    FUTURE = "future"
    OPTION = "option"
    FOREX = "forex"
    CRYPTO = "crypto"
    CASH = "cash"
    #: v4.1.1 (ledger FUT-010): a fixed-income instrument. Declares its
    #: economics -- a unit's multiplier on the quoted price -- and its maturity
    #: as its last trading instant; redeemed by a contract settlement. Since
    #: v4.3.0 (ADR-0065) a floater or a linker is a bond declaring its coupon
    #: terms (:class:`~alphalab.rates.terms.FloaterTerms`,
    #: :class:`~alphalab.rates.terms.LinkerTerms`).
    BOND = "bond"
    #: v4.1.1 (ledger FUT-013): a reference value -- a benchmark index level a
    #: cash-settled contract settles against. Valued one unit of price per
    #: point unless it declares otherwise, and never traded: a request in it is
    #: refused before an order exists.
    INDEX = "index"
    #: v4.3.0 (ADR-0076): an exchange-traded fund -- a share in every rule it
    #: trades by, classified apart.
    ETF = "etf"
    #: v4.3.0 (ADR-0076): an open-ended fund, dealt at its NAV by forward
    #: pricing: at the fund's first price after its dealing day's close.
    FUND = "fund"
    #: v4.3.0 (ADR-0065): a single-currency interest rate swap, booked by its
    #: declared :class:`~alphalab.rates.terms.SwapTerms`.
    SWAP = "swap"
    #: v4.3.0 (ADR-0065): a forward rate agreement, booked by its declared
    #: :class:`~alphalab.rates.terms.FraTerms`.
    FRA = "fra"
    #: v4.3.0 (ADR-0065): a repurchase agreement -- cash lent or borrowed
    #: against collateral -- booked by its declared
    #: :class:`~alphalab.rates.terms.RepoTerms`.
    REPO = "repo"
    #: v4.3.0 (ADR-0066 section 6): a forward on anything but a currency,
    #: booked by its declared
    #: :class:`~alphalab.instrument.terms.ForwardContractTerms` and settled at
    #: its delivery by them.
    FORWARD = "forward"
    #: v4.4.0 (ADR-0079): a credit default swap, booked by its declared
    #: :class:`~alphalab.rates.terms.CreditDefaultSwapTerms`: its premium paid,
    #: and its protection settled at a credit event's auction or at nothing at
    #: its end.
    CREDIT_DEFAULT_SWAP = "credit_default_swap"
    #: v4.4.0 (ADR-0079): a total return swap, booked by its declared
    #: :class:`~alphalab.rates.terms.TotalReturnSwapTerms`.
    TOTAL_RETURN_SWAP = "total_return_swap"
    #: v4.4.0 (ADR-0079): a securities loan as an instrument, booked by its
    #: declared :class:`~alphalab.rates.terms.SecuritiesLoanTerms`.
    SECURITIES_LOAN = "securities_loan"
    #: v4.4.0 (ADR-0079): a structured note, booked by its declared
    #: :class:`~alphalab.rates.terms.StructuredNoteTerms`.
    STRUCTURED_NOTE = "structured_note"
    #: v4.5.0 (ADR-0128): a commodity owned outright, by the unit it is counted in -- gas in a
    #: cavern, metal in a vault, grain in a silo. Paid for in full, as a share is, by every
    #: rule a share trades by; what it costs to keep is the schedule's to charge. A contract
    #: on one is a future, a forward or an option, and may deliver it.
    COMMODITY = "commodity"


@unique
class EventType(StrEnum):
    """Categories of event.

    Exported, and read nowhere (V45-F15): an event is told by its own class
    (``docs/EVENT_MODEL.md``). The name is kept by the 4.x contract.
    """

    SIGNAL = "signal"
    ORDER = "order"
    FILL = "fill"
    TRADE = "trade"
    POSITION = "position"
    PORTFOLIO = "portfolio"
