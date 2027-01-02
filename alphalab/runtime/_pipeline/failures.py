"""What becomes of what a failed strategy has in a run several strategies share (v4.5, ADR-0132).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.common import _NO_ROUTING, _Routed
from alphalab.runtime._pipeline.forced import (
    _at_once,
    _Forced,
    _forced_size,
    _place,
    _with_its_legs,
)
from alphalab.runtime._pipeline.model import ExecutionPipelineState, OnFailure
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.state import StrategyStatus

#: The mark of an order placed to close what a failed strategy holds, by its strategy.
_CLOSES: Final = "closes"

_ZERO = Decimal("0")


def _closing_what_failed(
    state: ExecutionPipelineState, event: MarketEvent, rates: FxRates
) -> tuple[ExecutionPipelineState, _Routed]:
    """Withdraw what each failed strategy alone has working, and close what it holds.

    Nothing in a run that leaves it, as every run did before v4.5. Its holdings are its own share
    of the account's, closed as its own target through allocation, risk and the OMS: market
    orders resting to their instruments' next events, of sizes each trades in, and no larger
    than one order may be. What they leave is closed at the steps after. One that is not priced,
    or is smaller than any order, stays. An order it shares with another strategy works on, and
    so does one a venue holds, which its host withdraws: what either brings is closed then.
    """

    if state.config.on_failure is OnFailure.LEAVE:
        return state, _NO_ROUTING
    failed = [
        name
        for name, each in state.strategy.strategies.items()
        if each.status is StrategyStatus.FAILED
    ]
    if not failed:
        return state, _NO_ROUTING
    at, current = event.timestamp, state
    ours = state.config.routing.simulates(None)
    withdrawn: list[OMSOrder] = []
    trades: dict[str, list[_Forced]] = {name: [] for name in failed}
    for name in failed:
        closing: set[str] = set()
        for order in tuple(_its_own(current, name)):
            if order.metadata.get(_CLOSES) == name:
                closing.add(order.asset_id)
            elif ours and current.oms.orders.find(order.order_id).is_open:
                for leg in _with_its_legs(current, order):
                    current = _end_unfilled(current, leg, at)
                    withdrawn.append(current.oms.orders.find(leg.order_id))
        for asset_id, share in _held_by(current, name):
            if not share or asset_id in closing or asset_id not in current.market_prices:
                continue
            size = _forced_size(current, asset_id, share.copy_abs(), share, at)
            size = _at_once(current, asset_id, size, rates, at)
            if size:
                part = -size if share > 0 else size
                trades[name].append(_Forced(asset_id, {name: part}))
    routed = _Routed(withdrawn=tuple(withdrawn)) if withdrawn else _NO_ROUTING
    # One strategy at a time: two that failed holding one instrument are two closings of it.
    for name, its in trades.items():
        if not its:
            continue
        current, placed = _place(current, event, its, rates, "strategy_failed")
        oms = current.oms
        for order in placed.orders:
            oms = OMSEngine.annotate(oms, order.order_id, {_CLOSES: name})
        current = evolve(current, oms=oms)
        routed = routed.then(placed)
    return current, routed


def _its_own(state: ExecutionPipelineState, name: str) -> Iterable[OMSOrder]:
    """The orders working that ``name`` alone asked for."""

    orders, asked = state.oms.orders, state.allocation.contributions
    for order_id in state.oms.active_orders:
        contributions = asked.get(str(order_id.value), ())
        if len(contributions) == 1 and contributions[0].strategy_id == name:
            yield orders.find(order_id)


def _held_by(state: ExecutionPipelineState, name: str) -> Iterable[tuple[str, Decimal]]:
    """What ``name`` holds of each instrument, signed, in an order a saved run keeps."""

    positions = state.allocation.strategy_positions
    held = None if positions is None else positions.get(name)
    if held is None:
        return ()
    ctx = ACCOUNTING_CONTEXT
    return tuple((asset_id, ctx.plus(share)) for asset_id, share in sorted(held.items()))
