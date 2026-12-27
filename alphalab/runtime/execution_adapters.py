"""Small adapters converting execution reports to canonical core models.

Keep conversion logic separate from the runtime orchestrator so the
execution pipeline remains a thin coordinator and the canonical core
constructors live in a dedicated adapter boundary.
"""

from alphalab.core.enums import Side as CoreSide
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.ids import AssetId, OrderId, new_fill_id, new_trade_id
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.report import ExecutionReport


def canonical_execution_from_report(
    report: ExecutionReport, side: CoreSide
) -> tuple[CoreFill, CoreTrade]:
    fill_id = new_fill_id()
    order_id = OrderId(report.order_id)
    asset_id = AssetId(report.asset_id)
    fill = CoreFill(
        fill_id,
        order_id,
        asset_id,
        side,
        report.fill_quantity,  # quantity
        report.fill_price,  # price
        report.timestamp,  # filled_at
        report.commission,
    )
    trade = CoreTrade(
        new_trade_id(),  # trade_id
        asset_id,
        side,
        report.fill_quantity,  # quantity
        report.fill_price,  # average_price
        (fill_id,),  # fill_ids
        report.timestamp,  # executed_at
        order_id,
    )
    return fill, trade
