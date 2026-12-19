"""Immutable depth-of-book snapshot model."""

from dataclasses import dataclass

from alphalab.common.evolve import slot_init
from alphalab.market.level import OrderBookLevel


@slot_init
@dataclass(frozen=True, slots=True)
class OrderBookSnapshot:
    """Immutable representation of a full L2/L3 order book snapshot."""

    asset_id: str
    timestamp: float
    bids: tuple[OrderBookLevel, ...]
    asks: tuple[OrderBookLevel, ...]
    sequence: int
