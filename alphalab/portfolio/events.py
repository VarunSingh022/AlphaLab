from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from alphalab.common.evolve import slot_init


@slot_init
@dataclass(frozen=True, slots=True)
class PortfolioEvent:
    timestamp: float
    account_id: str


@slot_init
@dataclass(frozen=True, slots=True)
class CashDeposited(PortfolioEvent):
    amount: Decimal
    currency: str


@slot_init
@dataclass(frozen=True, slots=True)
class CashWithdrawn(PortfolioEvent):
    amount: Decimal
    currency: str


@slot_init
@dataclass(frozen=True, slots=True)
class PositionOpened(PortfolioEvent):
    asset_id: str
    quantity: Decimal
    price: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class PositionIncreased(PortfolioEvent):
    asset_id: str
    added_quantity: Decimal
    price: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class PositionReduced(PortfolioEvent):
    asset_id: str
    reduced_quantity: Decimal
    price: Decimal
    realized_pnl: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class PositionClosed(PortfolioEvent):
    asset_id: str
    price: Decimal
    realized_pnl: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class MarketValueUpdated(PortfolioEvent):
    prices: Mapping[str, Decimal]


@slot_init
@dataclass(frozen=True, slots=True)
class PortfolioValuationUpdated(PortfolioEvent):
    nav: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class CashConverted(PortfolioEvent):
    """Cash moved from one settlement currency to another at a stated rate.

    New in v2.17. A multi-currency run must be able to fund a currency it settles
    in out of one it holds, and doing that as a bare withdrawal plus a bare
    deposit would record two unrelated movements of unexplained size -- the
    reader could see that 1,000 USD left and 909.09 EUR arrived, and nothing
    would say those were the same act or what rate joined them.

    Every field a conversion needs to stay attributable is therefore on the
    event: both currencies, both amounts, the rate, when that rate was true, and
    where it came from. That is ADR-0020's requirement applied to settlement
    rather than to valuation.

    Attributes:
        amount: What left ``from_currency``.
        from_currency: The currency debited.
        converted: What arrived in ``to_currency``, rounded to its minor unit.
        to_currency: The currency credited.
        rate: How much ``to_currency`` one unit of ``from_currency`` bought.
        rate_as_of: When that rate was true, in Unix seconds.
        rate_source: Where the rate came from. Never empty -- an
            :class:`~alphalab.portfolio.fx.FxRate` refuses to exist without one.
        rate_derived: Whether the rate was computed rather than quoted.
    """

    amount: Decimal
    from_currency: str
    converted: Decimal
    to_currency: str
    rate: Decimal
    rate_as_of: float
    rate_source: str
    rate_derived: bool = False


@slot_init
@dataclass(frozen=True, slots=True)
class VariationSettled(PortfolioEvent):
    """A position whose gains settle as cash was settled at a price (ledger ACC-005).

    Attributes:
        asset_id: The position.
        price: The price it was settled at, and is carried at from now on.
        amount: The cash the settlement moved, signed: a gain received is
            positive, a loss paid negative. Realized P&L.
        currency: What ``amount`` is in -- the position's currency.
    """

    asset_id: str
    price: Decimal
    amount: Decimal
    currency: str


@slot_init
@dataclass(frozen=True, slots=True)
class CashFlowBooked(PortfolioEvent):
    """Cash a holding earned or cost without a trade (ledger ACC-006).

    Attributes:
        kind: A :class:`~alphalab.portfolio.corporate_actions.CashFlowKind` value.
        asset_id: The holding it arose from, or ``""`` for the account itself.
        amount: Signed: received is positive, paid negative.
        currency: What ``amount`` is in.
        reference: The caller's reference for it -- a dividend's declaration,
            a funding interval. Free text, not interpreted.
    """

    kind: str
    asset_id: str
    amount: Decimal
    currency: str
    reference: str


@slot_init
@dataclass(frozen=True, slots=True)
class PositionExchanged(PortfolioEvent):
    """A holding exchanged by its issuer for other instruments and cash (ledger FUT-021).

    What a reader needs to see why a holding became another: what was held, what
    it became, what cash moved and what of it was realized.

    Attributes:
        asset_id: The holding exchanged.
        quantity: Its signed quantity before.
        received: ``asset_id`` -> the signed quantity received of each leg.
        consideration: Currency -> the signed cash it moved: the cash part and
            any cash in lieu; received positive, paid negative.
        realized_pnl: The P&L the cash realized, in the holding's currency.
        retained: Whether the holding stays: a spin-off or a rights issue.
        reference: The issuer's reference.
    """

    asset_id: str
    quantity: Decimal
    received: Mapping[str, Decimal]
    consideration: Mapping[str, Decimal]
    realized_pnl: Decimal
    retained: bool
    reference: str


@slot_init
@dataclass(frozen=True, slots=True)
class PaymentAmended(PortfolioEvent):
    """A corporate action's payment amended by the issuer's later word (FUT-034, phase 4).

    Attributes:
        asset_id: The holding the action exchanged.
        effective_at: The action's effective instant.
        currency: The payment's currency.
        change: What changed, by :class:`~alphalab.portfolio.settlement.PaymentChange` name.
        owed_before: What was owed in ``currency`` before, signed.
        owed_after: What is owed in it after.
        settles_at: When what is owed now is paid, or ``None`` if not pending.
        replacement_currency: The currency a replacement pays in, or ``""``.
        replacement: What the replacement pays in it.
        reference: The issuer's reference.
    """

    asset_id: str
    effective_at: float
    currency: str
    change: str
    owed_before: Decimal
    owed_after: Decimal
    settles_at: float | None
    replacement_currency: str
    replacement: Decimal
    reference: str


@slot_init
@dataclass(frozen=True, slots=True)
class DeliveryAmended(PortfolioEvent):
    """Units an exchange delivers later, amended by a later word (FUT-037, phase 5).

    Attributes:
        asset_id: The holding the action exchanged.
        effective_at: The action's effective instant.
        delivered_asset: The leg delivered.
        change: What changed, by :class:`~alphalab.portfolio.settlement.PaymentChange` name.
        owed_before: The units owed before, signed.
        owed_after: The units owed after.
        settles_at: When what is owed now is delivered, or ``None``.
        reference: The issuer's reference.
    """

    asset_id: str
    effective_at: float
    delivered_asset: str
    change: str
    owed_before: Decimal
    owed_after: Decimal
    settles_at: float | None
    reference: str


@slot_init
@dataclass(frozen=True, slots=True)
class PositionSplit(PortfolioEvent):
    """A split or stock dividend changed a position's quantity, not its value (ACC-006).

    Attributes:
        asset_id: The position.
        ratio: Units after for each unit before: ``2`` for a two-for-one split,
            ``0.1`` for a one-for-ten reverse split, ``1.05`` for a 5% stock
            dividend.
        quantity: The position's quantity after.
    """

    asset_id: str
    ratio: Decimal
    quantity: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class FxDealBooked(PortfolioEvent):
    """An FX deal booked as the two currencies it exchanges (v4.3.0, ADR-0067).

    The account holds currencies, not pairs: the deal moved two cash balances,
    each pending until the value date, and opened, changed or closed no
    position.

    Attributes:
        asset_id: The pair's record.
        base: The currency one unit of the pair is.
        base_amount: What the deal moved in ``base``, signed: received positive.
        quote: The currency the price is in.
        quote_amount: What the exchange moved in ``quote``, signed, before the
            commission.
        price: The deal's rate: ``quote`` per unit of ``base``.
        commission: In ``quote``, debited with its leg; a negative one is a
            rebate.
        value_date: The value date, ISO 8601, by the pair's declared rule.
        settles_at: The value date's instant. Both amounts are pending until
            then.
    """

    asset_id: str
    base: str
    base_amount: Decimal
    quote: str
    quote_amount: Decimal
    price: Decimal
    commission: Decimal
    value_date: str
    settles_at: float


@slot_init
@dataclass(frozen=True, slots=True)
class CollateralMoved(PortfolioEvent):
    """Cash posted as margin with an FX dealer, or returned (v4.4, ADR-0085).

    It moved no balance, no profit and no equity: only what may be spent.

    Attributes:
        dealer: Whose margin agreement it moved under.
        amount: What the account posted; negative when the dealer returned it.
        currency: The agreement's collateral currency.
        posted: What the dealer holds after it; negative for the dealer's cash
            the account holds.
    """

    dealer: str
    amount: Decimal
    currency: str
    posted: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class NdfDealt(PortfolioEvent):
    """A non-deliverable forward dealt: no currency moves but its commission (v4.3.0, ADR-0067).

    Attributes:
        asset_id: The pair's record.
        deal: The deal's ledger transaction, which its fixing names.
        base: The currency one unit of the pair is.
        quote: The currency the rate is in; the commission is paid in it.
        notional: Units of the base, signed: a purchase positive.
        rate: The contract rate, ``quote`` per unit of ``base``.
        commission: In ``quote``; a negative one is a rebate.
        settlement_currency: The one currency its difference is paid in.
        fixes_on: The fixing date, ISO 8601.
        value_date: The value date, ISO 8601.
        settles_at: The value date's instant.
    """

    asset_id: str
    deal: str
    base: str
    quote: str
    notional: Decimal
    rate: Decimal
    commission: Decimal
    settlement_currency: str
    fixes_on: str
    value_date: str
    settles_at: float


@slot_init
@dataclass(frozen=True, slots=True)
class NdfFixed(PortfolioEvent):
    """A non-deliverable forward fixed at a supplied rate, its difference owed (v4.3.0, ADR-0067).

    Attributes:
        asset_id: The pair's record.
        deal: The deal fixed.
        fixing: The rate it was fixed at, ``quote`` per unit of ``base``.
        source: The rate's named source -- the deal's own.
        fixing_as_of: When the rate was true, in Unix seconds.
        amount: The difference, signed: received positive. Realized.
        currency: The settlement currency it is paid in.
        value_date: When it is paid, ISO 8601.
        settles_at: The value date's instant.
    """

    asset_id: str
    deal: str
    fixing: Decimal
    source: str
    fixing_as_of: float
    amount: Decimal
    currency: str
    value_date: str
    settles_at: float
