"""Crypto instrument identity and the bridge into AlphaLab's existing Position model.

Same principle as `alphalab.options.contract` and `alphalab.futures.contract`: no new
Position type. `crypto_symbol` generates a stable synthetic asset_id so spot,
dated-future, and perpetual instruments can all be tracked as ordinary Positions
without any change to the portfolio package.
"""

from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal

from alphalab.common.instant import datetime_at
from alphalab.crypto.enums import InstrumentType
from alphalab.crypto.exceptions import CryptoInputError
from alphalab.portfolio.position import Position


@dataclass(frozen=True, slots=True)
class CryptoInstrument:
    """Immutable identity and terms of a single crypto instrument.

    Attributes:
        base_asset: The asset being bought/sold, e.g. "BTC".
        quote_asset: The asset it's priced in, e.g. "USDT".
        instrument_type: Spot, dated future, or perpetual.
        exchange: Venue this instrument trades on, e.g. "binance".
        contract_size: Units of base_asset per contract. **Required** as of
            v3.4, having defaulted to ``1``. One is correct for spot, where
            quantity is denominated directly in ``base_asset``, and is
            exchange-defined for futures and perpetuals -- so the default was
            right for one of the three instrument types and quietly wrong for
            the other two, in a field that scales every funding payment and
            notional computed from the instrument.
        expiry: Unix timestamp of contract expiration. Required for FUTURE, and
            must be None for SPOT and PERPETUAL, which never expire.
    """

    base_asset: str
    quote_asset: str
    instrument_type: InstrumentType
    exchange: str
    contract_size: Decimal
    expiry: float | None = None

    def __post_init__(self) -> None:
        if self.contract_size <= Decimal("0"):
            raise CryptoInputError(f"contract_size must be positive, got {self.contract_size}.")
        if self.instrument_type is InstrumentType.FUTURE and self.expiry is None:
            raise CryptoInputError("FUTURE instruments require an expiry.")
        if self.instrument_type is not InstrumentType.FUTURE and self.expiry is not None:
            raise CryptoInputError(
                f"{self.instrument_type.name} instruments must not have an expiry."
            )


def crypto_symbol(instrument: CryptoInstrument) -> str:
    """Builds a stable, human-readable synthetic asset_id for an instrument.

    Format: "{EXCHANGE}_{base}_{quote}_{TYPE}[_{expiry:%Y%m}]", e.g.
    "BINANCE_BTC_USDT_PERPETUAL" or "BINANCE_BTC_USDT_FUTURE_202612". Used directly
    as `Position.asset_id`.
    """
    parts = [
        instrument.exchange.upper(),
        instrument.base_asset,
        instrument.quote_asset,
        instrument.instrument_type.name,
    ]
    if instrument.expiry is not None:
        parts.append(datetime_at(instrument.expiry, UTC).strftime("%Y%m"))
    return "_".join(parts)


def open_crypto_position(
    instrument: CryptoInstrument,
    quantity: Decimal,
    price: Decimal,
    timestamp: float,
    *,
    minor_units: int | None = None,
) -> Position:
    """Opens a new crypto position using the unmodified portfolio Position model.

    `quantity` follows the same sign convention as every other Position in AlphaLab:
    positive to go long, negative to go short. For PERPETUAL instruments, `price`
    should be the entry mark price -- see `alphalab.crypto.perpetual` for ongoing
    mark-to-market, which must continue to use mark price, not last trade price.

    ``minor_units`` is the number of decimals of the position's currency's minor
    unit, passed to :class:`~alphalab.portfolio.position.Position`. ``None`` means
    ISO 4217's figure; a currency outside ISO 4217 (a stablecoin, a crypto asset)
    must state it, or reading the position's market value or P&L is refused --
    AlphaLab does not know how many decimals a venue carries it at.
    """
    return Position(
        asset_id=crypto_symbol(instrument),
        quantity=quantity,
        average_cost=price,
        market_price=price,
        realized_pnl=Decimal("0"),
        currency=instrument.quote_asset,
        last_updated=timestamp,
        minor_units=minor_units,
    )
