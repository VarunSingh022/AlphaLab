"""Option contract identity and the bridge into AlphaLab's existing Position model.

Deliberately does not define a new Position type. `alphalab.portfolio.position.Position`
already models signed quantity, average cost, market price, and realized P&L for any
`asset_id: str` -- an option contract's economics (long/short, average premium paid,
mark-to-market, realized gains) are structurally identical. `occ_symbol` generates a
stable synthetic asset_id so an option contract can be tracked as a Position without
any change to the portfolio package.
"""

from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal

from alphalab.common.instant import datetime_at
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.exceptions import OptionInputError
from alphalab.portfolio.position import Position


@dataclass(frozen=True, slots=True)
class OptionContract:
    """Immutable identity and terms of a single option contract.

    Attributes:
        underlying_asset_id: Identifier of the underlying asset.
        strike: Strike price per share.
        expiry: Unix timestamp of contract expiration.
        option_type: Call or put.
        style: When the contract may be exercised. **Required** as of v3.4,
            having defaulted to :attr:`~alphalab.options.enums.ExerciseStyle.AMERICAN`.
            That is the US single-stock convention and it is not a universal:
            index options on the same exchange are European, and so is most of
            what trades in Europe and India. The default answered a question
            about the contract that nobody had asked.
        multiplier: Units of the underlying per contract. **Required** as of
            v3.4, having defaulted to ``100``. A US equity option controls 100
            shares, a Nifty option 50 units of the index and a Eurostoxx option
            10 -- and the multiplier scales every payoff, premium and Greek this
            package computes, so a wrong one is wrong by that factor with
            nothing refusing it. A tenth of a coin is ``Decimal("0.1")``.
        allows_negative_prices: Whether the underlying may be worth nothing or
            less, and so be struck and settled there (v4.5, ADR-0112), as crude
            oil and spreads have been. A strike there on a contract that does not
            say so is refused as the mistake it usually is; only the normal model
            prices one (:mod:`alphalab.options.normal`).
    """

    underlying_asset_id: str
    strike: Decimal
    expiry: float
    option_type: OptionType
    style: ExerciseStyle
    multiplier: int | Decimal
    allows_negative_prices: bool = False

    def __post_init__(self) -> None:
        if self.style is ExerciseStyle.BERMUDAN:
            raise OptionInputError(
                "The pricers model American and European exercise; a Bermudan contract's "
                "exercise dates are lifecycle terms (alphalab.instrument.terms.OptionTerms), "
                "and pricing it as either style would misstate it."
            )
        if self.strike <= Decimal("0") and not self.allows_negative_prices:
            raise OptionInputError(f"strike must be positive, got {self.strike}.")
        if not self.strike.is_finite():
            raise OptionInputError(f"strike must be finite, got {self.strike}.")
        if self.multiplier <= 0:
            raise OptionInputError(f"multiplier must be positive, got {self.multiplier}.")


def occ_symbol(contract: OptionContract) -> str:
    """Builds a stable, human-readable synthetic asset_id for a contract.

    Format: "{underlying}_{expiry:%Y%m%d}_{C|P}_{strike*1000:08d}", e.g.
    "AAPL_20261218_C_00150000" for a $150 strike call expiring 2026-12-18. This value
    is used directly as `Position.asset_id` -- it is not a real OCC symbol, but it is
    unique per (underlying, expiry, type, strike) and stable across calls. A strike
    finer than a thousandth keeps the rest of its digits after a point: 1.0805 is
    "00001080.5", which until v4.5 was 1.0800's symbol too (V45-F36).
    """
    expiry_date = datetime_at(contract.expiry, UTC).strftime("%Y%m%d")
    type_code = "C" if contract.option_type is OptionType.CALL else "P"
    thousandths = contract.strike * 1000
    whole = int(thousandths)
    finer = abs(thousandths - whole)
    rest = f".{format(finer, 'f')[2:].rstrip('0')}" if finer else ""
    return f"{contract.underlying_asset_id}_{expiry_date}_{type_code}_{whole:08d}{rest}"


def open_option_position(
    contract: OptionContract,
    quantity: Decimal,
    price: Decimal,
    timestamp: float,
    currency: str,
    *,
    minor_units: int | None = None,
) -> Position:
    """Opens a new options position using the unmodified portfolio Position model.

    `currency` is **required** as of v2.17, having defaulted to `"USD"`. It becomes
    `Position.currency`, which decides what a valuation of the book must convert and
    which settlement bucket the position's P&L accrues to -- and an option on a
    foreign underlying is exactly the case where a default is wrong. ADR-0019's
    rule: a currency is named, never assumed.

    `quantity` follows the same sign convention as every other Position in AlphaLab:
    positive to go long the contract (buy to open), negative to go short (sell to
    open/write). `price` is the per-share option premium.

    The position states no ``economics`` (ledger ACC-005), so its ``market_value``
    is `quantity * price`, a multiplier of one: economic exposure is
    `quantity * price * contract.multiplier`, which
    :func:`~alphalab.portfolio.contracts.contract_exposures` computes from a declared
    convention. A run that trades a registered option books its positions with the
    contract's economics, and its figures are already scaled.

    ``minor_units`` is the number of decimals of the position's currency's minor
    unit, passed to :class:`~alphalab.portfolio.position.Position`. ``None`` means
    ISO 4217's figure; a currency outside ISO 4217 (a stablecoin, a crypto asset)
    must state it, or reading the position's market value or P&L is refused --
    AlphaLab does not know how many decimals a venue carries it at.
    """
    return Position(
        asset_id=occ_symbol(contract),
        quantity=quantity,
        average_cost=price,
        market_price=price,
        realized_pnl=Decimal("0"),
        currency=currency,
        last_updated=timestamp,
        minor_units=minor_units,
    )
