"""An instrument's life on the run's path: funds' dealing, and contracts' delivery
and settlement.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from alphalab.allocation.engine import AllocationEngine
from alphalab.analytics.attribution import TradeRecord
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.instant import seconds_between
from alphalab.common.order_terms import TimeInForce
from alphalab.conventions.economics import CASH_EQUITY, InstrumentEconomics
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.policy import LatencyPricing
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.corporate_actions import ExchangedHolding
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.events import PositionClosed, PositionReduced
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.alternatives import _aside, _counting
from alphalab.runtime._pipeline.calendars import _settles_at
from alphalab.runtime._pipeline.cash import _spendable
from alphalab.runtime._pipeline.common import _READY_AT
from alphalab.runtime._pipeline.economics import _multiplier, _recorded_notional
from alphalab.runtime._pipeline.exchange import _whole_part
from alphalab.runtime._pipeline.instruments import (
    _contributions,
    _declared,
    _deliverable_multiplier,
    _fund_record,
    _held,
    _opened_at,
    _sector_for,
)
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.strategy_results import _with_what_it_traded
from alphalab.runtime._pipeline.values import _in_budget_currency
from alphalab.runtime._pipeline.venues import _simulator_for
from alphalab.runtime.exceptions import RuntimeValidationError


def _fund_refusal(
    state: ExecutionPipelineState, request: OrderRequest, instant: float
) -> str | None:
    """Why an order in an open-ended fund cannot be dealt at its NAV, or ``None`` (ADR-0076).

    A fund deals once, at the NAV after its dealing day's close: by a market
    order, good till cancelled -- a day order would expire at the very close it
    is dealt after -- never by an execution algorithm, and never sold short.
    """

    fund = _fund_record(state, request.asset_id)
    if fund is None:
        return None
    named = f"{fund.symbol} on {fund.exchange}"
    terms = request.terms
    if (
        terms.order_type is not OrderType.MARKET
        or terms.is_auction
        or terms.time_in_force is not TimeInForce.GTC
    ):
        return (
            f"{named} is an open-ended fund, dealt at its NAV: its order is a market order, good "
            f"till cancelled, not {terms.order_type.name} {terms.time_in_force.name}. A day order "
            "would expire at the close it is dealt after."
        )
    if state.config.routing.works(terms.algorithm):
        return f"{named} is an open-ended fund, dealt once at its NAV: no algorithm works it."
    calendar = state.config.calendars.calendar_for(fund.exchange)
    if calendar is None:
        return (
            f"{named} is dealt at the NAV after its dealing day's close, by its venue's calendar, "
            f"and no calendar is declared for {fund.exchange}: declare it on "
            "ExecutionPipelineConfig.calendars."
        )
    if calendar.day_order_expiry(instant) is None:
        return f"{named} has no dealing session after {instant!r} in {calendar.calendar_id}."
    if request.side is CoreSide.SELL:
        position = state.portfolio.positions.get(request.asset_id)
        held = Decimal("0") if position is None else position.quantity
        redeeming = sum(
            (
                order.remaining_quantity
                for order in _counting(state, request.asset_id, _aside(state, request))
                if order.side is OMSSide.SELL
            ),
            Decimal("0"),
        )
        if request.quantity > held - redeeming:
            return (
                f"{named} is redeemed from units held: {request.quantity} asked, "
                f"{held - redeeming} held and not already being redeemed. A fund is never sold "
                "short."
            )
    return None


def _await_dealing(
    state: ExecutionPipelineState, order: OMSOrder, decided: float
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """Hold a fund's order until its dealing day's close, to deal at the price after (ADR-0076).

    That price is the fund's NAV. A latency the run also models holds it no
    less long.
    """

    fund = _fund_record(state, order.asset_id)
    assert fund is not None  # the caller asked
    calendar = state.config.calendars.calendar_for(fund.exchange)
    assert calendar is not None  # _fund_refusal requires it
    cutoff = calendar.day_order_expiry(decided)
    assert cutoff is not None  # _fund_refusal requires it
    ready = cutoff
    if state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT:
        model = _simulator_for(state, order).latency_model
        ready = max(ready, decided + model.calculate(str(order.order_id.value), decided))
    held = evolve(
        state, oms=OMSEngine.annotate(state.oms, order.order_id, {_READY_AT: repr(ready)})
    )
    return held, held.oms.orders.find(order.order_id)


def _lifecycle_fill(
    state: ExecutionPipelineState,
    asset_id: str,
    quantity: Decimal,
    price: Decimal,
    timestamp: float,
    currency: str,
    economics: InstrumentEconomics,
    parts: Mapping[str, Decimal],
    trade_id: str,
    financed: bool = False,
) -> ExecutionPipelineState:
    """Book ``quantity`` of ``asset_id`` at ``price`` through the portfolio's fill authority.

    No commission: a lifecycle event is not a trade the venue charges for as one.
    The trade record carries the realized P&L and the strategies it belongs to,
    and its identifier is derived, never drawn from the run's stream.
    """

    portfolio = PortfolioEngine.apply_fill(
        state.portfolio,
        asset_id,
        quantity,
        price,
        Decimal("0"),
        timestamp,
        currency,
        economics=economics,
        final_settlement=True,
        settles_at=_settles_at(state, asset_id, timestamp),
        financed=financed,
    )
    traded = _with_what_it_traded(
        state, asset_id, quantity, price, currency, economics, _contributions(parts)
    )
    return _recorded(
        evolve(state, allocation=traded), portfolio, asset_id, quantity, price, timestamp,
        economics, parts, trade_id,
    )  # fmt: skip


def _recorded(
    state: ExecutionPipelineState,
    portfolio: PortfolioState,
    asset_id: str,
    quantity: Decimal,
    price: Decimal,
    timestamp: float,
    economics: InstrumentEconomics,
    parts: Mapping[str, Decimal],
    trade_id: str,
) -> ExecutionPipelineState:
    """``state`` with ``portfolio`` booked, and the trade record of what moved it."""

    opened_at = _opened_at(state.portfolio, asset_id)
    realized = Decimal("0.00")
    for event in portfolio.events[len(state.portfolio.events) :]:
        if isinstance(event, PositionReduced | PositionClosed) and event.asset_id == asset_id:
            realized = event.realized_pnl
            break
    record = TradeRecord(
        trade_id=trade_id,
        asset_id=asset_id,
        sector_id=_sector_for(state, asset_id),
        realized_pnl=realized,
        notional_value=_recorded_notional(economics, quantity.copy_abs(), price),
        holding_period_seconds=(
            None if opened_at is None else seconds_between(opened_at, timestamp)
        ),
        contributions=_contributions(parts),
    )
    return evolve(state, portfolio=portfolio, trade_records=state.trade_records.append(record))


def _covered(
    state: ExecutionPipelineState,
    before: PortfolioState,
    holding: ExchangedHolding,
    parts: Mapping[str, Decimal],
    at: float,
    trade_id: str,
) -> ExecutionPipelineState:
    """``state``, with the trade that ``holding`` was where it met the other side of itself.

    ``before`` is the book before it arrived. Units received at a cost close as many of a holding
    the other way as if they had been traded at it (ADR-0111, ADR-0119).
    """

    held = before.positions.get(holding.asset_id)
    if held is None or held.quantity == 0 or (held.quantity > 0) == (holding.quantity > 0):
        return state
    ctx = ACCOUNTING_CONTEXT
    size = ctx.multiply(holding.quantity.copy_abs(), _multiplier(holding.economics))
    return _recorded(
        evolve(state, portfolio=before), state.portfolio, holding.asset_id, holding.quantity,
        ctx.divide(holding.basis, size), at, holding.economics or CASH_EQUITY, parts, trade_id,
    )  # fmt: skip


def _require_deliverable(
    state: ExecutionPipelineState,
    contract: InstrumentRecord,
    deliverable: Deliverable,
    units: Decimal,
    price: Decimal,
    multiplier: Decimal,
    at: float,
) -> tuple[InstrumentRecord, InstrumentEconomics, Decimal, bool, bool]:
    """The deliverable's record, its economics, the price per unit it moves at,
    whether it is financed and whether it is booked as owing -- or a refusal.

    ``units`` is signed: positive is taken in, negative delivered away. ``price``
    is per unit of the contract's price, so ``price x multiplier`` is one
    contract's consideration, and the unit price is that over the deliverable
    units and the deliverable's own multiplier.

    A delivery taken in for more than the cash it is paid in is financed --
    booked as a debit -- only when the deliverable declares
    :class:`~alphalab.instrument.margin.MarginTerms`: it is then held on margin,
    and the account's margin, not its cash, decides what follows (FUT-017). A
    deliverable declaring none is refused, as it always was. Cash a pair's line,
    or margin, owes only later is there to pay with: such a delivery is not
    financed, and is booked as the obligation it leaves (v4.4, V44-F22).
    """

    named = f"{contract.symbol} on {contract.exchange}"
    underlying = _declared(state, deliverable.asset_id)
    if underlying is None:
        raise RuntimeValidationError(
            f"{named} delivers {deliverable.asset_id}, which the run's registry does not "
            "declare; nothing can be delivered that the book cannot name."
        )
    if underlying.currency != contract.currency:
        raise RuntimeValidationError(
            f"{named} is paid for in {contract.currency} and delivers {underlying.symbol}, "
            f"priced in {underlying.currency}; a delivery whose consideration and deliverable "
            "are in two currencies is not modelled."
        )
    economics = economics_for(
        underlying.asset_type, underlying.economics, f"{underlying.symbol} on {underlying.exchange}"
    )
    ctx = ACCOUNTING_CONTEXT
    whole = _whole_part(state, economics, units.copy_abs())
    if whole != units.copy_abs():
        # Delivering it would leave the book holding a fraction of a unit it
        # cannot hold (FUT-016): that is the contract's cash in lieu to settle.
        raise RuntimeValidationError(
            f"{named} delivers {units.copy_abs()} {underlying.symbol}, of which "
            f"{ctx.subtract(units.copy_abs(), whole)} is less than a unit the book can hold, "
            "and declares no cash in lieu for it (OptionTerms.fractions)."
        )
    per_contract_units = deliverable.units
    unit_price = ctx.divide(
        ctx.multiply(price, multiplier),
        ctx.multiply(per_contract_units, _deliverable_multiplier(state, contract, deliverable)),
    )
    if not economics.admits_price(unit_price):
        raise RuntimeValidationError(
            f"{named} would deliver {underlying.symbol} at {unit_price}, which its economics do "
            "not admit."
        )
    held = _held(state, deliverable.asset_id)
    if (
        units < 0
        and ctx.add(held, units) < 0
        and not state.config.allocation_constraints.allow_shorting
    ):
        raise RuntimeValidationError(
            f"{named} must deliver {-units} {underlying.symbol} and the book holds {held}; the "
            "run does not allow a short position, and none is created to make the delivery."
        )
    financed = owing = False
    if units > 0 and economics.settlement.pays_notional:
        cost = ctx.multiply(ctx.multiply(units, unit_price), economics.multiplier)
        cash = _spendable(state, underlying.currency, at)
        if cash < cost and underlying.margin is None:
            raise RuntimeValidationError(
                f"{named} takes delivery of {units} {underlying.symbol} for {cost} "
                f"{underlying.currency}, and the book holds {cash}; a delivery is financed only "
                "when its deliverable declares margin terms (InstrumentRecord.margin), and "
                f"{underlying.symbol} declares none."
            )
        financed = cash < cost
        owing = state.portfolio.cash.available_cash(underlying.currency) < cost
    return underlying, economics, unit_price, financed, owing


def _deliver(
    state: ExecutionPipelineState,
    contract: InstrumentRecord,
    deliverable: Deliverable,
    parts: Mapping[str, Decimal],
    units: Decimal,
    price: Decimal,
    multiplier: Decimal,
    timestamp: float,
    rates: FxRates,
    trade_id: str,
) -> ExecutionPipelineState:
    """Move ``units`` of the deliverable against ``price`` per unit of the contract's price."""

    underlying, economics, unit_price, _, owing = _require_deliverable(
        state, contract, deliverable, units, price, multiplier, timestamp
    )
    current = _lifecycle_fill(
        state,
        deliverable.asset_id,
        units,
        unit_price,
        timestamp,
        underlying.currency,
        economics,
        parts,
        trade_id,
        financed=owing,
    )
    budget_value = _in_budget_currency(
        current,
        economics.size(unit_price),
        underlying.currency,
        rates,
        timestamp,
    )
    current = evolve(
        current,
        allocation=AllocationEngine.apply_lifecycle(
            current.allocation, deliverable.asset_id, {}, deliverable.asset_id, parts, budget_value
        ),
    )
    # The delivered position is worth the market's price for it, when the run has
    # one, not the price it was delivered at.
    if deliverable.asset_id in current.market_prices:
        current = evolve(
            current,
            portfolio=PortfolioEngine.mark_changed(
                current.portfolio, current.market_prices, timestamp, deliverable.asset_id
            ),
        )
    return current
