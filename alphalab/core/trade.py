"""Trade domain model."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from alphalab.common.evolve import slot_init
from alphalab.core.enums import Side
from alphalab.core.exceptions import DomainValidationError
from alphalab.core.ids import AssetId, FillId, OrderId, TradeId, validate_uuid_id

#: Zero, one value rather than a literal parsed on every trade (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


@slot_init
@dataclass(frozen=True, slots=True)
class Trade:
    """Immutable executed trade record.

    Attributes:
        trade_id: Unique trade identifier.
        asset_id: Asset executed by the trade.
        side: Executed direction.
        quantity: Positive trade quantity.
        average_price: Average execution price; positive unless the
            instrument's economics allow negative prices (ACC-007).
        fill_ids: One or more fills that compose the trade.
        executed_at: Unix timestamp (seconds) the trade was recorded.
        order_id: Optional order identifier linked to the trade.
    """

    trade_id: TradeId
    asset_id: AssetId
    side: Side
    quantity: Decimal
    average_price: Decimal
    fill_ids: tuple[FillId, ...]
    executed_at: float
    order_id: OrderId | None = None

    def __post_init__(self) -> None:
        validate_uuid_id(self.trade_id, "trade_id")
        validate_uuid_id(self.asset_id, "asset_id")
        if self.order_id is not None:
            validate_uuid_id(self.order_id, "order_id")
        if not isinstance(self.side, Side):
            raise DomainValidationError("side must be a Side")
        if self.quantity <= _ZERO:
            raise DomainValidationError("quantity must be positive")
        if not self.average_price.is_finite():
            raise DomainValidationError("average_price must be a finite number")
        if not self.fill_ids:
            raise DomainValidationError("fill_ids must contain at least one fill identifier")
        if len(set(self.fill_ids)) != len(self.fill_ids):
            raise DomainValidationError("fill_ids must be unique")
        for fill_id in self.fill_ids:
            validate_uuid_id(fill_id, "fill_ids")
