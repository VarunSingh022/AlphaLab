"""What a venue's rules leave of a trade: a locked limit, and a short sale's price (v4.5, ADR-0105).

At a price limit that locks, the side that wants past it finds nobody: a purchase at the limit
up and a sale at the limit down wait while the market shows no better price. Under a short-sale
price test a sale that would leave the account short is refused unless it is offered where the
rule lets it be, and one already working takes nothing: it waits to be reached.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.order_request import OrderRequest
from alphalab.instrument.controls import ShortSalePrice
from alphalab.market.events import BarClosed, MarketEvent
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.displayed import _displayed
from alphalab.runtime._pipeline.instruments import _declared
from alphalab.runtime._pipeline.margin import _known_controls, _short_after, _venue_blocks
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.records import _about, _last_market


def _locked(
    state: ExecutionPipelineState,
    asset_id: str,
    side: OMSSide,
    at: float,
    price: Decimal,
    event: MarketEvent | None = None,
) -> bool:
    """Whether nobody trades with ``side`` at ``price``: the limit of a band that locks.

    ``event`` is one the order was in the market for from its start. A bar that traded
    inside the limit had someone there to trade with, who is met at the limit at worst.
    Without it, what the order meets is the price alone.
    """

    controls = _known_controls(state)
    if controls is None:
        return False
    record = _declared(state, asset_id)
    band = controls.band(asset_id, at, None if record is None else record.tick)
    if band is None or not band.locks:
        return False
    buys = side is OMSSide.BUY
    limit = band.upper if buys else band.lower
    if price < limit if buys else price > limit:
        return False
    if isinstance(event, BarClosed) and event.bar.asset_id == asset_id:
        return event.bar.low >= limit if buys else event.bar.high <= limit
    return True


def _stopped(
    state: ExecutionPipelineState, asset_id: str, side: OMSSide, at: float, price: Decimal
) -> bool:
    """Whether an order on ``side`` would trade nothing at ``price`` now, by its venue's rules."""

    return _venue_blocks(state, asset_id, at, price) or _locked(state, asset_id, side, at, price)


def _best_shown(
    state: ExecutionPipelineState, event: MarketEvent | None, asset_id: str
) -> tuple[Decimal, Decimal]:
    """The best bid and ask ``asset_id`` last displayed, as they are at ``event``.

    Its quote's or its book's, whichever is the later news. For a side it shows nobody on,
    and for an instrument that has displayed neither, the price it was last marked at. What
    was displayed before a split is in the units after it, as its mark is.
    """

    mark = state.market_prices[asset_id]
    shown = _displayed(state, event, asset_id)
    if shown is None:
        return mark, mark
    ratio = None if _about(event) == asset_id else _last_market(state, event, asset_id)[1]
    best = [mark if not side else side[0].price for side in shown[:2]]
    if ratio is not None:
        best = [
            ACCOUNTING_CONTEXT.divide(price, ratio) if side else price
            for price, side in zip(best, shown[:2], strict=True)
        ]
    return best[0], best[1]


def _short_sale_refusal(
    state: ExecutionPipelineState, event: MarketEvent | None, request: OrderRequest, at: float
) -> str | None:
    """Why ``request`` is a short sale its venue does not let be offered so, or ``None``.

    Read only while a test is in force, for an order that would leave the account short, or
    shorter, with every order working in the instrument filled.
    """

    controls = _known_controls(state)
    if controls is None:
        return None
    test = controls.short_sale_test(request.asset_id, at)
    if test is None or _short_after(state, request) is None:
        return None
    terms = request.terms
    limit = terms.limit_price if terms.order_type is OrderType.LIMIT else None
    bid, ask = _best_shown(state, event, request.asset_id)
    if limit is not None and test.admits(limit, bid, ask):
        return None
    record = _declared(state, request.asset_id)
    asked = "a market order" if limit is None else f"a limit of {limit}"
    where = (
        f"above the best bid, {bid}"
        if test.price is ShortSalePrice.ABOVE_BID
        else f"no lower than the best ask, {ask}"
    )
    return (
        f"{request.asset_id if record is None else record.symbol} is sold short at {at!r} only "
        f"by a limit {where}, and this is {asked}."
    )


def _short_waits(state: ExecutionPipelineState, order: OMSOrder, at: float) -> bool:
    """Whether ``order`` may not take the market now: a short sale under its venue's price test.

    What it does not fill it waits for, and trades when it is reached or when the test
    lapses. A sale the account's holding covers is no short sale.
    """

    if order.side is not OMSSide.SELL:
        return False
    controls = _known_controls(state)
    if controls is None or controls.short_sale_test(order.asset_id, at) is None:
        return False
    position = state.portfolio.positions.get(order.asset_id)
    held = Decimal("0") if position is None else position.quantity
    return ACCOUNTING_CONTEXT.subtract(held, order.remaining_quantity) < 0
