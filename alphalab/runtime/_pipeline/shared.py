"""What a run has taken of what each instrument last showed (v4.5, V45-F10).

A fill policy that caps a participant at a share of what traded caps the participant, not
each of its orders: a remainder still working and a new order that meet one bar share the
one tenth of it. Such a policy says so (``shares_an_event``), and its run keeps here, for each
instrument, what its orders took of the last quote, print or bar the instrument showed. The
instrument's next one is new.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final
from uuid import UUID

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.persistent_map import PersistentMap
from alphalab.execution.policy import FillPolicy
from alphalab.execution.report import ExecutionReport
from alphalab.execution.state import ExecutionState, TakenOfEvent
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.state import MarketState
from alphalab.oms.ids import OrderId
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.records import _about

_ZERO: Final = Decimal("0")
_NOTHING: Final = TakenOfEvent(_ZERO, _ZERO)

#: What shows an instrument's market, and a size in it: a book is walked, not shared.
_SHOWING: Final = (QuoteReceived, BarClosed, TickReceived, TradeReceived)


def _taken_already(
    state: ExecutionPipelineState, asset_id: str, side: OMSSide, event: MarketEvent
) -> Decimal:
    """What the run has taken of what ``event`` shows an order of ``side``.

    A quote shows each side its own size. A bar's volume and a print's size are one, whoever
    took what of it.
    """

    taken = state.execution.taken
    found = None if not taken else taken.get(asset_id)
    if found is None:
        return _ZERO
    if isinstance(event, QuoteReceived):
        return found.bought if side is OMSSide.BUY else found.sold
    return ACCOUNTING_CONTEXT.add(found.bought, found.sold)


def _and_taken(
    execution: ExecutionState, asset_id: str, side: OMSSide, reports: tuple[ExecutionReport, ...]
) -> ExecutionState:
    """``execution`` with what ``reports`` took of what ``asset_id`` last showed."""

    if execution.taken is None or not reports:
        return execution
    return evolve(execution, taken=_with(execution.taken, asset_id, side, reports))


def _with(
    taken: PersistentMap[str, TakenOfEvent],
    asset_id: str,
    side: OMSSide,
    reports: tuple[ExecutionReport, ...],
) -> PersistentMap[str, TakenOfEvent]:
    held = taken.get(asset_id, _NOTHING)
    bought, sold = held.bought, held.sold
    for report in reports:
        if side is OMSSide.BUY:
            bought = ACCOUNTING_CONTEXT.add(bought, report.fill_quantity)
        else:
            sold = ACCOUNTING_CONTEXT.add(sold, report.fill_quantity)
    return taken.set(asset_id, TakenOfEvent(bought, sold))


def _sharing(state: ExecutionPipelineState, policy: FillPolicy) -> ExecutionPipelineState:
    """``state``, keeping what the run takes where ``policy`` caps the run and not an order.

    What a run read back from a payload had taken is worked out from its reports.
    """

    if state.execution.taken is not None or not getattr(policy, "shares_an_event", False):
        return state
    return evolve(state, execution=evolve(state.execution, taken=_taken_by_reports(state)))


def _shown_anew(state: ExecutionPipelineState, event: MarketEvent) -> ExecutionPipelineState:
    """``state`` with nothing taken of ``event``, where it shows its instrument anew."""

    taken = state.execution.taken
    if not taken or not isinstance(event, _SHOWING):
        return state
    asset_id = _about(event)
    if asset_id is None or asset_id not in taken:
        return state
    return evolve(state, execution=evolve(state.execution, taken=taken.delete(asset_id)))


def _split_taken(
    state: ExecutionPipelineState, asset_id: str, ratio: Decimal
) -> ExecutionPipelineState:
    """``state`` with what the run took of ``asset_id`` in the units a split leaves it in."""

    taken = state.execution.taken
    found = None if not taken else taken.get(asset_id)
    if taken is None or found is None:
        return state
    ctx = ACCOUNTING_CONTEXT
    restated = TakenOfEvent(ctx.multiply(found.bought, ratio), ctx.multiply(found.sold, ratio))
    return evolve(state, execution=evolve(state.execution, taken=taken.set(asset_id, restated)))


def _taken_by_reports(state: ExecutionPipelineState) -> PersistentMap[str, TakenOfEvent]:
    """What the run's reports say it took of what each instrument last showed.

    Those since the instrument showed it. It is what was taken but where a fill is stamped
    later than the event it met, or two events have one instant; a payload then states what
    was (:func:`_stated_taken`).
    """

    taken: PersistentMap[str, TakenOfEvent] = PersistentMap()
    history = state.execution.history
    if not history:
        return taken
    shown = _last_shown(state.market)
    orders = state.oms.orders
    for report in history:
        since = shown.get(report.asset_id)
        if since is not None and report.timestamp >= since:
            side = orders.find(OrderId(UUID(report.order_id))).side
            taken = _with(taken, report.asset_id, side, (report,))
    return taken


def _stated_taken(state: ExecutionPipelineState) -> Mapping[str, TakenOfEvent] | None:
    """What a payload must say the run took: ``None`` where its reports say it."""

    taken = state.execution.taken
    if taken is None or taken == _taken_by_reports(state):
        return None
    return dict(taken)


def _last_shown(market: MarketState) -> dict[str, float]:
    """When each instrument last showed a quote, a print or a bar."""

    shown: dict[str, float] = {}
    for asset_id, quote in market.latest_quotes.items():
        shown[asset_id] = quote.timestamp
    for asset_id, tick in market.latest_ticks.items():
        shown[asset_id] = max(tick.timestamp, shown.get(asset_id, tick.timestamp))
    for bar in market.latest_bars.values():
        shown[bar.asset_id] = max(bar.timestamp, shown.get(bar.asset_id, bar.timestamp))
    return shown
