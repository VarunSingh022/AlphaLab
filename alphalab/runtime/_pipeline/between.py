"""What strategies hold against each other, where the account holds none of it (v4.5, ADR-0134).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

One strategy long ten of an option and another short ten leave the account with none, so its
expiry, a merger of its underlying and the delivery of a future reach no position of the
account's. Each strategy has one all the same, and until v4.5 it stayed: a target was measured
against an option that had expired, and nobody had the shares a merger gave. What the
account would have been given on each side is given to each strategy, and comes to nothing between
them. The account trades nothing and its books do not change.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable, OptionTerms
from alphalab.options.enums import OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import HoldingExchange
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.strategy_results import _with_what_it_paid
from alphalab.runtime._pipeline.values import _in_budget_currency, _settlement_currency_for

_ZERO: Final = Decimal("0")


def _expired_between(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: OptionTerms,
    economics: InstrumentEconomics,
    intrinsic: Decimal,
    exercised: bool,
    at: float,
    rates: FxRates,
) -> ExecutionPipelineState:
    """An option resolved at its expiry between the strategies that hold it against each other.

    Exercised where its rule exercises it, for the strategy that is long by the one that is
    short: in cash at ``intrinsic``, or by delivery against the strike. A package of several
    deliverables is settled at what it is worth.
    """

    asset_id = record.asset_id
    shares = dict(AllocationEngine.shares_of(state.allocation, asset_id))
    if not shares:
        return state
    delivers = exercised and terms.settlement is SettlementStyle.PHYSICAL and terms.is_single
    paid = economics.worth(intrinsic) if exercised and not delivers else _ZERO
    allocation = _with_what_it_paid(
        state.allocation, asset_id, record.currency, paid, shares.items()
    )
    allocation = AllocationEngine.apply_lifecycle(allocation, asset_id, shares)
    current = evolve(state, allocation=allocation)
    if not delivers:
        return current
    way = Decimal("1") if terms.option_type is OptionType.CALL else Decimal("-1")
    takes = {sid: ACCOUNTING_CONTEXT.multiply(way, share) for sid, share in shares.items()}
    return _delivered_between(
        current, record, terms.deliverable, takes, terms.strike, economics.multiplier, at, rates
    )


def _delivered_between(
    state: ExecutionPipelineState,
    contract: InstrumentRecord,
    deliverable: Deliverable,
    takes: Mapping[str, Decimal],
    price: Decimal,
    multiplier: Decimal,
    at: float,
    rates: FxRates,
) -> ExecutionPipelineState:
    """What ``takes`` contracts deliver, moved between their strategies against ``price``.

    ``takes`` is signed: positive takes the deliverable and pays for it.
    """

    ctx = ACCOUNTING_CONTEXT
    asset_id = deliverable.asset_id
    size = _multiplier(_economics_of(state, asset_id))
    unit = ctx.divide(ctx.multiply(price, multiplier), ctx.multiply(deliverable.units, size))
    units = {sid: ctx.multiply(deliverable.units, taken) for sid, taken in takes.items()}
    worth = ctx.multiply(unit, size)
    allocation = _with_what_it_paid(
        state.allocation, asset_id, contract.currency, -worth, units.items()
    )
    value = _in_budget_currency(state, worth, contract.currency, rates, at)
    return evolve(
        state,
        allocation=AllocationEngine.apply_lifecycle(
            allocation, asset_id, {}, asset_id, units, value
        ),
    )


def _exchanged_between(
    state: ExecutionPipelineState, exchange: HoldingExchange, at: float, rates: FxRates
) -> ExecutionPipelineState:
    """An issuer's exchange of what strategies hold against each other.

    Each takes its ratio of what is received, and pays or is paid its cash, a unit at a time.
    """

    shares = dict(AllocationEngine.shares_of(state.allocation, exchange.asset_id))
    if not shares:
        return state
    ctx = ACCOUNTING_CONTEXT
    currency = exchange.cash_currency or _settlement_currency_for(state, exchange.asset_id)
    allocation = _with_what_it_paid(
        state.allocation, exchange.asset_id, currency, exchange.cash_per_unit, shares.items()
    )
    if not exchange.retained:
        allocation = AllocationEngine.apply_lifecycle(allocation, exchange.asset_id, shares)
    for leg in exchange.legs:
        price = state.market_prices.get(leg.asset_id, _ZERO)
        worth = ctx.multiply(price, _multiplier(_economics_of(state, leg.asset_id)))
        value = _in_budget_currency(
            state, worth, _settlement_currency_for(state, leg.asset_id), rates, at
        )
        received = {sid: ctx.multiply(share, leg.ratio) for sid, share in shares.items()}
        allocation = AllocationEngine.apply_lifecycle(
            allocation, leg.asset_id, {}, leg.asset_id, received, value
        )
    return evolve(state, allocation=allocation)
