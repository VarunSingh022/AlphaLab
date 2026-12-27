from collections.abc import Mapping
from decimal import Decimal

from alphalab.portfolio.position import Position


class PnLEngine:
    """P&L summed over positions in one currency.

    A component of a valuation, not one: it names no currency and refuses no mixed book,
    as :meth:`~alphalab.portfolio.valuation.PortfolioValuation.long_value` says of itself.
    """

    @staticmethod
    def realized_pnl(positions: Mapping[str, Position]) -> Decimal:
        return sum((p.realized_pnl for p in positions.values()), Decimal("0.00"))

    @staticmethod
    def unrealized_pnl(positions: Mapping[str, Position]) -> Decimal:
        return sum((p.unrealized_pnl for p in positions.values()), Decimal("0.00"))

    @staticmethod
    def portfolio_pnl(positions: Mapping[str, Position]) -> Decimal:
        return PnLEngine.realized_pnl(positions) + PnLEngine.unrealized_pnl(positions)
