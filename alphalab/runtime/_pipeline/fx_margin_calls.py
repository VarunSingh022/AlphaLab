"""Margin called and returned on FX forwards at a step's end, and the deals closed out.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import StaticFill
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.market.events import MarketEvent
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.agreements import FxCloseOut, FxMarginAgreement
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.forwards import UnsettledForward
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import (
    FxMarginExposure,
    FxMarginPosition,
    converted,
    fx_margin_position,
)
from alphalab.portfolio.money import ZERO_MONEY, to_money
from alphalab.portfolio.settlement import PendingSettlement
from alphalab.risk.events import FxMarginCall
from alphalab.runtime._pipeline.calendars import _fx_value_date
from alphalab.runtime._pipeline.cash import _payable
from alphalab.runtime._pipeline.common import _NO_ROUTING, _Routed
from alphalab.runtime._pipeline.fx_margin import _exposure_of, _margined_forward
from alphalab.runtime._pipeline.instruments import _fx_record, _strategy_parts
from alphalab.runtime._pipeline.margin import _forced_target, _trading_step
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.events import Intent, IntentKind

_ZERO: Final = Decimal("0")


def _fx_margin_calls(
    state: ExecutionPipelineState, event: MarketEvent, rates: FxRates
) -> tuple[ExecutionPipelineState, _Routed]:
    """Mark each of the account's margin agreements at ``event`` (v4.4, ADR-0085).

    What is posted beyond the initial requirement is returned, by every dealer
    before any is paid: what one returns may pay another. Below the maintenance
    requirement, the dealer calls for what restores the initial one, and it is
    paid from the cash free in the collateral currency: what an order may not
    spend, but not reduced by the orders still working, which a call comes
    before. What the cash cannot pay stands, and the agreement's close-out
    decides what follows (:func:`_closed_out`). Each call is an
    :class:`~alphalab.risk.events.FxMarginCall` on the risk log; one that finds
    an offset already working, and no cash to pay any of it, is the same call
    and is not written again.

    An account that states no agreement costs one emptiness check.
    """

    agreements = state.portfolio.account.agreements
    if not agreements:
        return state, _NO_ROUTING
    at = event.timestamp
    current, routed = state, _NO_ROUTING
    units = state.portfolio.account.currency_units
    calls: list[tuple[FxMarginPosition, Decimal]] = []
    for agreement in agreements:
        # What another agreement returns moves nothing this one reads.
        position = fx_margin_position(state.portfolio, agreement, rates, at)
        due = to_money(position.due, agreement.currency, units)
        if due < 0:
            current = _transferred(current, agreement, due, rates, at)
        elif due:
            calls.append((position, due))
    for position, called in calls:
        agreement = position.agreement
        free = _payable(current.portfolio, current.config.instruments, agreement.currency, at, at)
        paid = min(called, max(ZERO_MONEY, free))
        if paid:
            current = _transferred(current, agreement, paid, rates, at)
        placed = _NO_ROUTING
        if paid < called:
            if _offset_working(current, position, at):
                if not paid:
                    continue
            elif agreement.close_out is not FxCloseOut.NONE:
                current, placed = _closed_out(current, event, position, paid, rates)
                routed = routed.then(placed)
        call = FxMarginCall(
            str(new_id()),
            at,
            dealer=agreement.dealer,
            currency=agreement.currency,
            initial_requirement=position.initial,
            maintenance_requirement=position.maintenance,
            posted=position.posted,
            called=called,
            paid=paid,
            orders=tuple(str(order.order_id.value) for order in placed.orders),
        )
        risk = current.risk
        current = evolve(current, risk=evolve(risk, events=risk.events.append(call)))
    return current, routed


def _transferred(
    state: ExecutionPipelineState,
    agreement: FxMarginAgreement,
    amount: Decimal,
    rates: FxRates,
    at: float,
) -> ExecutionPipelineState:
    """``state`` with ``amount`` posted under ``agreement``, or returned, and buying power read."""

    portfolio = PortfolioEngine.move_collateral(state.portfolio, agreement, amount, at)
    risk = _sync_risk_from_portfolio(
        state.risk, portfolio, state.config.instruments, rates, as_of=at
    )
    return evolve(state, portfolio=portfolio, risk=risk)


def _offset_working(state: ExecutionPipelineState, position: FxMarginPosition, at: float) -> bool:
    """Whether a market order offsetting an exposure of ``position`` is working (ACC-016's rule).

    A close-out in progress, or a strategy's own order trading at its next turn.
    Not a resting limit or stop, which is a price the strategy waits for.
    """

    nets = {(e.base, e.quote, e.value_date): e.notional for e in position.exposures}
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        if order.order_type is not OrderType.MARKET:
            continue
        covered = _margined_forward(state, order.asset_id)
        if covered is None or covered[2] is not position.agreement:
            continue
        pair = _exposure_of(state, covered, at)
        net = _ZERO if pair is None else nets.get(pair, _ZERO)
        if net and (order.side is OMSSide.SELL) == (net > 0):
            return True
    return False


def _closed_out(
    state: ExecutionPipelineState,
    event: MarketEvent,
    position: FxMarginPosition,
    paid: Decimal,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Offset the deals under ``position``'s agreement, by as much as it states (ADR-0085).

    Each strategy whose deals make up an exposure offsets its own part, by its
    own target through allocation, risk and the OMS: a market order resting to
    its instrument's next event, as a liquidation's is (FUT-017). An exposure no
    declared instrument can offset, or whose deals no strategy placed, is left.
    """

    at = event.timestamp
    intents: list[Intent] = []
    for exposure, asset_id, offset in _offsets(state, position, paid, rates, at):
        shares = _exposed_strategies(state, position.agreement, exposure, at)
        if not shares:
            continue
        booked = dict(AllocationEngine.shares_of(state.allocation, asset_id))
        for strategy_id, part in _strategy_parts(shares, -offset).items():
            if not part:
                continue
            share = booked.get(strategy_id, _ZERO)
            intents.append(
                Intent(
                    strategy_id,
                    asset_id,
                    _forced_target(state, strategy_id, asset_id, share, -part),
                    timestamp=at,
                    kind=IntentKind.TARGET_QUANTITY,
                    metadata={"fx_margin_call": repr(at)},
                )
            )
    if not intents:
        return state, _NO_ROUTING
    batch = tuple(intents)
    allocation, requests = _allocate(state, batch, state.market_prices, rates, at)
    return _route_requests(
        evolve(state, allocation=allocation),
        event,
        batch,
        requests,
        StaticFill(FillStatus.FULL_FILL, None),
        rates,
        rest=True,
        at=at,
    )


def _offsets(
    state: ExecutionPipelineState,
    position: FxMarginPosition,
    paid: Decimal,
    rates: FxRates,
    at: float,
) -> list[tuple[FxMarginExposure, str, Decimal]]:
    """What closing out deals: each exposure offset, the instrument, and the signed quantity.

    ``REDUCE`` offsets the exposures in the agreement's order until the claim is
    what the collateral posted, ``paid`` included, covers. A unit offset frees
    its initial requirement and is worth nothing when struck, so the least that
    does is the claim's excess over that, rounded up to what the run trades the
    instrument in and never beyond the exposure. ``ALL`` offsets each whole.
    """

    ctx = ACCOUNTING_CONTEXT
    agreement = position.agreement
    whole = agreement.close_out is FxCloseOut.ALL
    excess = ctx.subtract(position.claim, agreement.covered_by(ctx.add(position.posted, paid)))
    offsets: list[tuple[FxMarginExposure, str, Decimal]] = []
    for exposure in position.exposures:
        if excess <= 0 and not whole:
            break
        size = exposure.notional.copy_abs()
        rate = agreement.rate_for(exposure.base, exposure.quote)
        assert rate is not None  # an exposure is of a pair the agreement covers
        freed = converted(rate.initial, exposure.base, agreement.currency, rates, at)
        if not size or (not freed and not whole):
            continue
        asset_id = _offsetting_instrument(state, agreement, exposure, at)
        if asset_id is None:
            continue
        if not whole:
            needed = ctx.divide(excess, freed)
            step = _trading_step(state, asset_id, size)
            if step is not None:
                needed = ctx.multiply(
                    ctx.divide(needed, step).to_integral_value(rounding=decimal.ROUND_CEILING),
                    step,
                )
            size = min(needed, size)
            excess = ctx.subtract(excess, ctx.multiply(size, freed))
        offsets.append((exposure, asset_id, -size if exposure.notional > 0 else size))
    return offsets


def _deals_in(
    state: ExecutionPipelineState,
    agreement: FxMarginAgreement,
    exposure: FxMarginExposure,
    at: float,
) -> list[tuple[PendingSettlement, UnsettledForward]]:
    """The unsettled deals that net to ``exposure``, on either side."""

    return [
        (entry, deal)
        for entry in state.portfolio.unsettled
        if (deal := entry.forward) is not None
        and entry.agreement == agreement.dealer
        and entry.pending_at(at)
        and (deal.base, deal.quote) == (exposure.base, exposure.quote)
        and exposure.value_date in (None, deal.value_date)
    ]


def _offsetting_instrument(
    state: ExecutionPipelineState,
    agreement: FxMarginAgreement,
    exposure: FxMarginExposure,
    at: float,
) -> str | None:
    """The instrument ``exposure`` is offset in, or ``None``: no declared one can (ADR-0085).

    A priced forward of the pair with a value date to deal to now, the
    exposure's own when the agreement nets each date apart. Of several, the one
    most of the side was dealt in, then the first by asset id.
    """

    registry = state.config.instruments
    assert registry is not None  # _require_marginable: an agreement needs one
    dealt: dict[str, Decimal] = {}
    for entry, deal in _deals_in(state, agreement, exposure, at):
        if (deal.notional > 0) == (exposure.notional > 0):
            dealt[entry.asset_id] = ACCOUNTING_CONTEXT.add(
                dealt.get(entry.asset_id, _ZERO), deal.notional.copy_abs()
            )
    able: list[tuple[Decimal, str]] = []
    for asset_id in registry.fx_pairs or ():
        record = _fx_record(state, asset_id)
        assert record is not None and isinstance(record.terms, FxTerms)  # the index says so
        terms = record.terms
        if (
            terms.kind is FxKind.SPOT
            or (terms.base, terms.quote) != (exposure.base, exposure.quote)
            or asset_id not in state.market_prices
        ):
            continue
        try:
            value_date, _ = _fx_value_date(state, record, terms, at)
        except RuntimeValidationError:
            continue
        if exposure.value_date in (None, value_date):
            able.append((-dealt.get(asset_id, _ZERO), asset_id))
    return min(able)[1] if able else None


def _exposed_strategies(
    state: ExecutionPipelineState,
    agreement: FxMarginAgreement,
    exposure: FxMarginExposure,
    at: float,
) -> tuple[tuple[str, Decimal], ...]:
    """The strategies whose own deals net to ``exposure``'s side, and by how much: who offsets it.

    Read off every deal under the agreement, those on the other side too: a
    strategy that has offset its own deals already has nothing left to reduce.
    """

    held: dict[str, Decimal] = {}
    for entry, _ in _deals_in(state, agreement, exposure, at):
        for strategy_id, part in entry.parts:
            held[strategy_id] = ACCOUNTING_CONTEXT.add(held.get(strategy_id, _ZERO), part)
    return tuple(
        (strategy_id, share)
        for strategy_id, share in sorted(held.items())
        if share and (share > 0) == (exposure.notional > 0)
    )
