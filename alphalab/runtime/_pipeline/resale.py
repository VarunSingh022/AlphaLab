"""When what was bought may be sold (v4.5, ADR-0105).

A venue without turnaround trading lets shares bought today be sold from a later trading day:
mainland China's from the next. An instrument that says so (``InstrumentRecord.resale``) has
what it bought too recently held back from every sale, whichever strategy bought it, and what
was held before stays saleable.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping
from datetime import date
from decimal import Decimal
from typing import Final, NamedTuple

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.settlement import SettlementRule
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.data.calendar import MarketCalendar
from alphalab.instrument.record import InstrumentRecord
from alphalab.oms.ids import OrderId
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.events import PositionSplit
from alphalab.portfolio.settlement import _indexed
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType
from alphalab.runtime._pipeline.alternatives import _aside, _counting
from alphalab.runtime._pipeline.instruments import _declared
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime.calendars import settles_at
from alphalab.runtime.exceptions import RuntimeValidationError

_ZERO: Final = Decimal("0")


class _HeldBack(NamedTuple):
    """Units bought and not yet to be sold, and when the first of them may be."""

    units: Decimal
    until: float


def _resale_rule(
    state: ExecutionPipelineState, asset_id: str
) -> tuple[InstrumentRecord, SettlementRule] | None:
    record = _declared(state, asset_id)
    if record is None or record.resale is None:
        return None
    return record, record.resale


def _calendar_of(state: ExecutionPipelineState, record: InstrumentRecord) -> MarketCalendar:
    calendar = state.config.calendars.calendar_for(record.exchange)
    if calendar is None:
        raise RuntimeValidationError(
            f"{record.symbol} on {record.exchange} says that what was bought is sold from a later "
            f"trading day, and no calendar is declared for {record.exchange} to count it by: "
            "declare it on ExecutionPipelineConfig.calendars."
        )
    return calendar


def _trade_day(calendar: MarketCalendar, at: float) -> date:
    return calendar.trading_day_of(at) or calendar.local_datetime(at).date()


def _kept_since(calendar: MarketCalendar, rule: SettlementRule, at: float) -> float | None:
    """The instant from which what was bought may not yet be sold at ``at``; ``None``: none.

    The first open of the earliest trading day whose purchases are still held back.
    """

    day, since = _trade_day(calendar, at), None
    if not calendar.is_trading_day(day):
        day = calendar.add_trading_days(day, -1)
    while settles_at(calendar, rule, day) > at:
        bounds = calendar.session_bounds(day)
        assert bounds is not None  # a trading day has a session
        since = bounds[0]
        day = calendar.add_trading_days(day, -1)
    return since


def _purchases(state: ExecutionPipelineState, asset_id: str, since: float) -> Iterator[Transaction]:
    """The purchases of ``asset_id`` since ``since``, the newest first."""

    for entry in reversed(state.portfolio.ledger.transactions):
        if entry.timestamp < since:
            return
        if entry.asset_id == asset_id and entry.type is TransactionType.BUY:
            yield entry


def _held_back(state: ExecutionPipelineState, asset_id: str, at: float) -> _HeldBack | None:
    """What of ``asset_id`` was bought too recently to be sold at ``at``, or ``None``.

    Raises:
        RuntimeValidationError: If its venue's calendar is not declared, or does not reach the
            day a purchase may be sold from.
    """

    found = _resale_rule(state, asset_id)
    if found is None:
        return None
    record, rule = found
    calendar = _calendar_of(state, record)
    since = _kept_since(calendar, rule, at)
    if since is None:
        return None
    units, oldest = _ZERO, None
    for entry in _purchases(state, asset_id, since):
        units = ACCOUNTING_CONTEXT.add(units, _in_units_now(state, entry))
        oldest = entry
    if oldest is None:
        return None
    return _HeldBack(units, settles_at(calendar, rule, _trade_day(calendar, oldest.timestamp)))


def _undelivered(state: ExecutionPipelineState, asset_id: str, at: float, use: str) -> Decimal:
    """Units of ``asset_id`` an exchange owes, undelivered at ``at`` and not usable for ``use``.

    The pending deliveries whose convention does not allow ``use`` -- "sellable"
    or "collateral" (FUT-037).
    """

    total = _ZERO
    for entry in state.portfolio.unsettled:
        if (
            entry.delivery is not None
            and entry.asset_id == asset_id
            and entry.pending_at(at)
            and use not in entry.delivery.split(",")
        ):
            total = ACCOUNTING_CONTEXT.add(total, entry.quantity)
    return total


def _awaits_delivery(state: ExecutionPipelineState) -> bool:
    """Whether an exchange owes the account units of anything."""

    unsettled = state.portfolio.unsettled
    return bool(unsettled) and bool(_indexed(unsettled).delivers)


def _units_held_back(state: ExecutionPipelineState, at: float, asset_id: str) -> Decimal:
    """What of a holding may not be sold: bought too recently, or owed and not delivered."""

    held = _held_back(state, asset_id, at)
    owed = _undelivered(state, asset_id, at, "sellable") if _awaits_delivery(state) else _ZERO
    return owed if held is None else ACCOUNTING_CONTEXT.add(owed, held.units)


def _in_units_now(state: ExecutionPipelineState, entry: Transaction) -> Decimal:
    """What a purchase is, in the units its asset has been split into since."""

    units = entry.quantity
    for event in reversed(state.portfolio.events):
        if event.timestamp < entry.timestamp:
            break
        if isinstance(event, PositionSplit) and event.asset_id == entry.asset_id:
            units = ACCOUNTING_CONTEXT.multiply(units, event.ratio)
    return units


def _sellable(
    state: ExecutionPipelineState, asset_id: str, at: float, aside: Collection[OrderId] = ()
) -> Decimal:
    """How many units of ``asset_id`` may be sold at ``at`` beyond what is working to be.

    The account's long holding, less what was bought too recently and what an exchange owes
    and has not delivered. ``aside`` are orders not counted as working, for one judged in
    their place.
    """

    position = state.portfolio.positions.get(asset_id)
    if position is None or position.quantity <= 0:
        return _ZERO
    ctx = ACCOUNTING_CONTEXT
    left = position.quantity
    for order in _counting(state, asset_id, aside):
        if order.side is OMSSide.SELL:
            left = ctx.subtract(left, order.remaining_quantity)
    return max(_ZERO, ctx.subtract(left, _units_held_back(state, at, asset_id)))


def _resale_refusal(state: ExecutionPipelineState, request: OrderRequest, at: float) -> str | None:
    """Why ``request`` would sell what was bought too recently, or ``None`` (ADR-0105)."""

    if request.side is not CoreSide.SELL or _resale_rule(state, request.asset_id) is None:
        return None
    try:
        held = _held_back(state, request.asset_id, at)
        if held is None:
            return None
        most = _sellable(state, request.asset_id, at, _aside(state, request))
    except RuntimeValidationError as unresolved:
        return str(unresolved)
    if request.quantity <= most:
        return None
    record = _declared(state, request.asset_id)
    assert record is not None  # it states the rule
    return (
        f"Selling {request.quantity} {record.symbol} would sell units bought too recently: "
        f"{record.exchange} does not let them be sold before {held.until!r}, and {held.units} "
        f"were, so {most} may be sold now."
    )


def _most_saleable(
    state: ExecutionPipelineState, asset_ids: Collection[str], at: float
) -> Mapping[str, Decimal]:
    """What may be sold of each asset whose record holds back what was just bought, or of which
    an exchange has still to deliver some."""

    awaits = _awaits_delivery(state)
    registry = state.config.instruments
    if not awaits and (registry is None or not registry.resold):
        return {}
    return {
        asset_id: _sellable(state, asset_id, at)
        for asset_id in asset_ids
        if _resale_rule(state, asset_id) is not None
        or (awaits and _undelivered(state, asset_id, at, "sellable") > 0)
    }


def _still_held_back(state: ExecutionPipelineState) -> int:
    """How many of the ledger's newest entries reach back to the oldest purchase held back.

    What a bounded ledger keeps, so that a purchase is not forgotten while it may not be sold.
    As of the run's last event.
    """

    registry = state.config.instruments
    if registry is None or not registry.resold or not state.market.events:
        return 0
    at = state.market.events[-1].timestamp
    transactions = state.portfolio.ledger.transactions
    since: float | None = None
    for asset_id in registry.resold:
        found = _resale_rule(state, asset_id)
        if found is None or asset_id not in state.portfolio.positions:
            continue
        kept = _kept_since(_calendar_of(state, found[0]), found[1], at)
        if kept is not None and (since is None or kept < since):
            since = kept
    if since is None:
        return 0
    depth = 0
    for entry in reversed(transactions):
        if entry.timestamp < since:
            break
        depth += 1
    return depth
