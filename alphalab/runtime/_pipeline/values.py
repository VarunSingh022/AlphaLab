"""Values in the budget's currency, whole units, and the quote and quantity a fill
may take.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from collections.abc import Mapping
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillDecision, FillPolicy, LiquidityContext
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.risk.projection import WorkingExposure
from alphalab.runtime._pipeline.instruments import _currency_of
from alphalab.runtime._pipeline.model import ExecutionPipelineState

#: Sums kept exactly or not at all: a bucket's gross read from the book is used
#: only when it is the exact figure the sum over its members gives.
_EXACT_SUM = ACCOUNTING_CONTEXT.copy()
_EXACT_SUM.traps[decimal.Inexact] = True


def _committed_value(
    values: Mapping[str, Decimal], working: Mapping[str, WorkingExposure], asset_id: str
) -> Decimal:
    """An asset's filled value plus what its working orders commit, in the base currency."""

    filled = values.get(asset_id, Decimal("0"))
    pending = working.get(asset_id)
    if pending is None:
        return filled
    return ACCOUNTING_CONTEXT.add(
        filled, ACCOUNTING_CONTEXT.multiply(pending.quantity, pending.price)
    )


def _price_in_base(
    state: ExecutionPipelineState, asset_id: str, price: Decimal, rates: FxRates, as_of: float
) -> Decimal:
    """``price`` -- in the currency ``asset_id`` settles in -- in the base currency."""

    currency = _settlement_currency_for(state, asset_id)
    base = state.portfolio.account.base_currency
    if currency == base:
        return price
    return ACCOUNTING_CONTEXT.multiply(price, rates.rate_at(currency, base, as_of).rate)


def _whole_units(state: ExecutionPipelineState) -> bool:
    """Whether this run trades whole units: its allocation sizes every order in them."""

    return state.config.allocation_constraints.enforce_integer_quantities


def _decide_fill(
    policy: FillPolicy,
    order: OMSOrder,
    event: MarketEvent,
    price: Decimal,
    whole_units: bool,
    available: Decimal | None = None,
    taken: Decimal = Decimal("0"),
) -> FillDecision:
    """Ask the policy what the venue does with this order at this event.

    In a run that trades whole units (``enforce_integer_quantities``), a partial
    fill is floored to whole units, and one that floors to nothing is no fill
    (v4.0, ledger EXE-011). A fill policy sizes a partial fill from the
    liquidity an event showed -- ``LiquidityCappedFill`` takes a share of it --
    and until v4.0 that share reached the book as it was: a 2.5-share fill of a
    whole-share order, a book holding half a share of an equity, and a target
    strategy that then could not reach its target in whole units. The order's
    remainder stays whole and works on as before.

    ``available`` is the liquidity the policy is given where it is not what the
    event showed: what recorded orders met this one with (ADR-0087). ``taken`` is what
    the run has taken already of what the event showed (v4.5, V45-F10).
    """

    shown = _available_quantity(event, order.side) if available is None else available
    decision = policy.decide(
        LiquidityContext(
            order.asset_id,
            order.side,
            order.remaining_quantity,  # requested_quantity
            price,
            shown,  # available_quantity
            event.timestamp,
            taken,
        )
    )
    if not whole_units or decision.status is not FillStatus.PARTIAL_FILL:
        return decision
    if decision.quantity is None:
        return decision
    whole = decision.quantity.to_integral_value(rounding=decimal.ROUND_DOWN)
    if whole <= Decimal("0"):
        return FillDecision(FillStatus.NO_FILL, None)
    return FillDecision(FillStatus.PARTIAL_FILL, whole)


def _available_quote(event: MarketEvent) -> tuple[Decimal | None, Decimal | None]:
    """The two sides of the quote the event carried, or ``(None, None)``.

    Only a :class:`~alphalab.market.events.QuoteReceived` carries both. A bar, a
    tick and a trade each print a price without a spread around it, so no spread
    was observed and none is supplied -- ``QuotedHalfSpread`` refuses on those
    feeds rather than inventing one, which is the correct outcome and the reason
    this returns a pair of ``None`` instead of deriving something from the last
    trade.
    """

    if isinstance(event, QuoteReceived):
        return event.quote.bid, event.quote.ask
    return None, None


def _available_quantity(event: MarketEvent, side: OMSSide) -> Decimal | None:
    """Size the market event showed, on the side the order has to cross."""

    if isinstance(event, QuoteReceived):
        quote = event.quote
        return quote.ask_size if side is OMSSide.BUY else quote.bid_size
    if isinstance(event, BarClosed):
        return event.bar.volume
    if isinstance(event, TickReceived | TradeReceived):
        return event.tick.quantity
    return None


def _settlement_currency_for(state: ExecutionPipelineState, asset_id: str) -> str:
    """What a fill in ``asset_id`` settles in.

    The instrument's own currency when this pipeline has a registry that names
    one *and* is configured to settle it; otherwise the pipeline's reporting
    currency.

    That ordering is what makes settlement-level multi-currency real rather than
    nominal. Before v2.17 every instruction was stamped ``config.currency``
    regardless of what the instrument traded in, and :func:`_settlement_refusal`
    dropped anything that disagreed -- so the stamp was always right because
    nothing else could reach it. Now that a foreign instrument *can* reach it,
    stamping the pipeline's currency would book a EUR trade as USD at the EUR
    price: a silent relabelling, which is the exact failure ADR-0019 exists to
    prevent.

    A single-currency pipeline is unaffected. Its
    :attr:`~ExecutionPipelineConfig.settlement_currencies` holds one member, so
    the only currency this can return is the one it always returned.
    """

    registry = state.config.instruments
    if registry is None:
        return state.config.currency

    currency = _currency_of(registry, asset_id)
    if currency is None or currency not in state.config.settlement_currencies:
        # Unregistered, or registered and not settled here -- the second of
        # which _settlement_refusal already dropped before an order existed.
        return state.config.currency
    return currency


def _traded_currency(state: ExecutionPipelineState, asset_id: str) -> str | None:
    """What this run's registry says a fill in ``asset_id`` is in, or ``None`` if it says nothing.

    :func:`_settlement_currency_for` without its fallback, for a fill that did
    not come from the simulator and arrives naming a currency of its own
    (V44-F44).
    """

    registry = state.config.instruments
    currency = None if registry is None else _currency_of(registry, asset_id)
    return currency if currency in state.config.settlement_currencies else None


def _in_budget_currency(
    state: ExecutionPipelineState,
    amount: Decimal,
    currency: str,
    rates: FxRates,
    as_of: float,
) -> Decimal:
    """``amount``, settled in ``currency``, expressed in the budget's currency.

    The counterpart to :func:`_budget_prices` on the fill path. Nothing is
    converted when the budget states no currency (a single-currency pipeline,
    where there is only one currency for the amount to be in) or when it is
    already the same one.
    """

    budget_currency = state.config.budget.currency
    if not budget_currency or currency == budget_currency:
        return amount
    return rates.convert(amount, currency, budget_currency, as_of).converted
