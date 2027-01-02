"""What a book has dealt in a currency pair and not settled, and what it has of a currency net.

An FX deal leaves no position: it moves cash in two currencies, and a non-deliverable one moves
none until it is fixed (ADR-0067). So a limit read from positions sees nothing of a forward once it
is dealt. What a limit on a pair, or on a currency, counts is worked out here (v4.5, ADR-0123).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.settlement import NDF_NOTIONAL, NDF_RATE
from alphalab.risk.projection import CurrencyExposure, WorkingExposure
from alphalab.runtime._pipeline.cash import _moved_by
from alphalab.runtime._pipeline.economics import _unit_in_base
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.model import ExecutionPipelineState

_ZERO: Final = Decimal("0")


def _fx_terms(record: InstrumentRecord) -> FxTerms:
    assert isinstance(record.terms, FxTerms)  # the registry's fx_pairs says so
    return record.terms


def _unfixed(state: ExecutionPipelineState, asset_id: str) -> Iterator[tuple[Decimal, Decimal]]:
    """Each of a pair's non-deliverable deals not yet fixed: its notional, and its rate."""

    portfolio = state.portfolio
    waiting = {
        entry.transaction_id
        for entry in portfolio.unsettled
        if entry.asset_id == asset_id and entry.fixes_on is not None
    }
    if not waiting:
        return
    for deal in portfolio.ledger.by_asset(asset_id):
        if deal.transaction_id in waiting:
            recorded = deal.metadata
            yield Decimal(str(recorded[NDF_NOTIONAL])), Decimal(str(recorded[NDF_RATE]))


def _dealt(state: ExecutionPipelineState, record: InstrumentRecord, at: float) -> Decimal:
    """What a pair's deals still open net to, in units of its base, bought positive.

    A deliverable deal is open until its value date, and a non-deliverable one until it is
    fixed. What has settled is a balance, and is no longer held in the pair.
    """

    terms, add = _fx_terms(record), ACCOUNTING_CONTEXT.add
    total = _ZERO
    if terms.kind is FxKind.NDF:
        for notional, _ in _unfixed(state, record.asset_id):
            total = add(total, notional)
        return total
    # The base leg's cash is the notional.
    bought, sold = _moved_by(state.portfolio.unsettled, record.asset_id, terms.base, at)
    return ACCOUNTING_CONTEXT.subtract(bought, sold)


def _net_of(state: ExecutionPipelineState, currency: str) -> Decimal:
    """What the account has of ``currency`` less what it owes in it, whenever either is due.

    Its balance, which holds both legs of every deliverable deal from its trade; what its
    holdings in the currency add to equity; and each currency a non-deliverable deal would have
    moved, until it is fixed.
    """

    ctx, portfolio = ACCOUNTING_CONTEXT, state.portfolio
    totals = portfolio.book.totals(currency)
    net = ctx.add(portfolio.cash.balance(currency), ctx.add(totals.long_value, totals.short_value))
    net = ctx.subtract(net, totals.uncarried_value)
    registry = state.config.instruments
    for asset_id in () if registry is None else registry.fx_pairs or ():
        record = _fx_record(state, asset_id)
        assert record is not None  # the index names only what the registry holds
        terms = _fx_terms(record)
        if terms.kind is not FxKind.NDF or currency not in (terms.base, terms.quote):
            continue
        for notional, rate in _unfixed(state, asset_id):
            moved = notional if currency == terms.base else -ctx.multiply(notional, rate)
            net = ctx.add(net, moved)
    return net


def _currency_exposures(
    state: ExecutionPipelineState,
    request: OrderRequest,
    price: Decimal,
    working: Mapping[str, WorkingExposure],
    beside: Sequence[OrderRequest],
    rates: FxRates,
    at: float,
) -> tuple[CurrencyExposure, ...]:
    """What the account has net of each limited currency the order deals in, before and after it.

    Asked of an order in a currency pair: nothing else changes what an account has of a currency
    but by what it costs. ``price`` is a unit of the pair's base in the account's currency. Every
    pair's working orders count, and after it so do the legs ``beside`` it in its package, which
    fill with it: a swap leaves as much of each currency as it found (ADR-0106).
    """

    limits = state.risk.active_limits
    record = _fx_record(state, request.asset_id) if limits.currencies else None
    if record is None:
        return ()
    ctx, terms = ACCOUNTING_CONTEXT, _fx_terms(record)
    own = state.portfolio.account.base_currency
    # Each deal beside the book: its pair, its signed units, and a unit in the account's currency.
    works = [(asset_id, pending.quantity, pending.price) for asset_id, pending in working.items()]
    fills = [(request.asset_id, _signed(request), price)]
    for leg in beside:
        unit = _unit_in_base(state, leg.asset_id, leg.price, rates, at)
        fills.append((leg.asset_id, _signed(leg), unit))
    found = []
    for currency in (terms.base, terms.quote):
        if currency == own or not limits.currency_limits(currency):
            continue
        rate = rates.rate_at(currency, own, at).rate
        net = ctx.multiply(_net_of(state, currency), rate)
        nets = []
        for deals in (works, fills):
            for asset_id, quantity, unit in deals:
                pair = _fx_record(state, asset_id)
                if pair is None:
                    continue
                if _fx_terms(pair).base == currency:
                    net = ctx.add(net, ctx.multiply(quantity, rate))
                elif _fx_terms(pair).quote == currency:
                    net = ctx.subtract(net, ctx.multiply(quantity, unit))
            nets.append(net)
        found.append(CurrencyExposure(currency, *nets))
    return tuple(found)


def _signed(request: OrderRequest) -> Decimal:
    return request.quantity if request.side is CoreSide.BUY else -request.quantity
