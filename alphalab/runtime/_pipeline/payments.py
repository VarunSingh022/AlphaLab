"""What the orders working pay when they fill, by the currency whose cash they pay it from.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

A book settling several currencies pays each fill from the cash of its own, so a
purchase has to leave what the orders already working will pay in that currency
(ACC-017). Until v4.4 each purchase went through all of them: beside two thousand
that wait it took twenty times as long to place as beside none (V44-F38). What each
asset's orders pay is now kept, as :mod:`~alphalab.runtime._pipeline.kept` says.
"""

from __future__ import annotations

from collections.abc import Collection, Hashable
from decimal import Decimal
from functools import partial
from typing import Final, NamedTuple

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.instrument.margin import MarginBasis
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.alternatives import _ALL, _most_of_each, _working_in
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.fx_margin import _margined_forward
from alphalab.runtime._pipeline.instruments import _declared, _fx_record
from alphalab.runtime._pipeline.kept import (
    _KEPT_FROM,
    _NOT_KEPT,
    _in_place_of,
    _of_the_orders,
    _Terms,
)
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.values import _settlement_currency_for

_ZERO: Final = Decimal("0")

#: What is kept beside the prices, by name.
_PAYMENTS: Final = "what the working orders pay"


class _Payment(NamedTuple):
    """What an order pays when it fills."""

    currency: str
    amount: Decimal
    #: Whether its pair's line carries it: owed at the deal's value date, not paid from cash.
    on_line: bool
    #: What of it is not lent again on what it buys: all of it, but for a purchase on margin.
    taken: Decimal


def _fx_line(record: InstrumentRecord, currency: str) -> Decimal | None:
    """The line ``record``'s pair declares in ``currency``, or ``None`` (ADR-0077)."""

    terms = record.terms
    line = terms.line if isinstance(terms, FxTerms) else None
    return line.amount if line is not None and line.currency == currency else None


def _purchased_on_margin(state: ExecutionPipelineState, asset_id: str, quantity: Decimal) -> bool:
    """Whether a fill buying ``quantity`` is booked as a financed debit (FUT-018)."""

    if quantity <= 0:
        return False
    registry = state.config.instruments
    if registry is None or not registry.margined or asset_id not in registry.margined:
        return False
    record = _declared(state, asset_id)
    return record is not None and record.margin is not None and record.margin.purchase_on_margin


def _payment_of(state: ExecutionPipelineState, order: OMSOrder) -> _Payment | None:
    """What is left of ``order`` pays when it fills, at its limit or the market; ``None``: nothing.

    A purchase pays its value in the currency it settles in, and a sale of a currency
    pair the base it delivers (ADR-0067). Any other sale pays nothing. Nor does a deal
    that exchanges nothing when it is struck, whose value was held back from its
    currency's cash until v4.4 (V44-F40): a contract settled by variation, a
    non-deliverable forward, whose difference is owed at its fixing. What the agreement
    of a forward dealt on margin may call for is
    :func:`~alphalab.runtime._pipeline.fx_margin._held_back`'s.
    """

    asset_id = order.asset_id
    pair = _fx_record(state, asset_id)
    if pair is not None:
        terms = pair.terms
        assert isinstance(terms, FxTerms)  # the registry's fx_pairs says so
        if terms.kind is FxKind.NDF or _margined_forward(state, asset_id) is not None:
            return None
        if order.side is not OMSSide.BUY:
            base, delivered = terms.base, order.remaining_quantity
            return _Payment(base, delivered, _fx_line(pair, base) is not None, delivered)
    economics = _economics_of(state, asset_id)
    if order.side is not OMSSide.BUY or not (
        economics is None or economics.settlement.pays_notional
    ):
        return None
    currency = _settlement_currency_for(state, asset_id)
    price = order.limit_price or state.market_prices.get(asset_id, _ZERO)
    multiply = ACCOUNTING_CONTEXT.multiply
    amount = multiply(multiply(order.remaining_quantity, price), _multiplier(economics))
    on_line = pair is not None and _fx_line(pair, currency) is not None
    return _Payment(currency, amount, on_line, _not_lent_again(state, order, currency, amount))


def _not_lent_again(
    state: ExecutionPipelineState, order: OMSOrder, currency: str, amount: Decimal
) -> Decimal:
    """What of ``amount``, a purchase's, the account cannot pay with again (v4.4, ADR-0097).

    What a purchase on margin requires, with its haircut: the rest is lent on the long it
    opens. What covers a short lends nothing. A requirement stated for each contract in
    another currency than the purchase is paid in is not converted here, and the whole
    amount is counted.
    """

    units = order.remaining_quantity
    if not _purchased_on_margin(state, order.asset_id, units):
        return amount
    record = _declared(state, order.asset_id)
    assert record is not None and record.margin is not None  # it is bought on them
    terms, ctx = record.margin, ACCOUNTING_CONTEXT
    held = state.portfolio.positions.get(order.asset_id)
    covered = _ZERO if held is None else min(units, max(_ZERO, -held.quantity))
    opened = ctx.subtract(units, covered)
    value = ctx.divide(ctx.multiply(amount, opened), units)
    if terms.basis is MarginBasis.VALUE_RATE:
        kept = ctx.multiply(value, ctx.add(terms.initial, terms.haircut))
    elif record.currency == currency:
        required = ctx.multiply(opened, terms.initial)
        kept = ctx.add(required, ctx.multiply(value, terms.haircut))
    else:
        return amount
    return ctx.add(ctx.subtract(amount, value), min(value, kept))


def _working_payments(
    state: ExecutionPipelineState,
    currency: str,
    *,
    owed: bool,
    whole: bool = False,
    asset_id: str = "",
    aside: Collection[OrderId] = _ALL,
) -> Decimal:
    """What the orders working would take of ``currency``, each at its limit or the market.

    ``owed`` counts what a deal on its pair's line would owe at its value date:
    a payment made at another deal's value date may follow it, and one made now
    does not (ADR-0077). ``whole`` counts a purchase on margin at all it pays: what
    leaves the cash, for what may be paid from nothing else, as a dealer's margin is.
    Of a set of alternatives the dearest counts, and ``aside``, orders in ``asset_id``
    that a request is judged in place of, do not (ADR-0099).
    """

    if len(state.oms.active_orders) >= _KEPT_FROM:
        try:
            kept = _of_the_orders(
                state,
                _PAYMENTS,
                (state.config, state.portfolio.account),
                partial(_payments_in, state),
                _at_no_rate,
            )
            if kept is not None and aside:
                kept = _in_place_of(
                    kept, asset_id, partial(_payments_in, state, aside=aside), _at_no_rate
                )
        except _NOT_KEPT:
            kept = None
        summed = None if kept is None else kept.total((currency, owed, whole))
        if summed is not None:
            return summed
    paid: list[tuple[OMSOrder, Decimal]] = []
    for order_id in state.oms.active_orders:
        if order_id in aside:
            continue
        order = state.oms.orders.find(order_id)
        pays = _payment_of(state, order)
        if pays is not None and pays.currency == currency and (owed or not pays.on_line):
            paid.append((order, pays.amount if whole else pays.taken))
    total = _ZERO
    for amount in _most_of_each(paid):
        total = ACCOUNTING_CONTEXT.add(total, amount)
    return total


def _payments_in(
    state: ExecutionPipelineState, asset_id: str, aside: Collection[OrderId] = _ALL
) -> _Terms | None:
    """What the orders working in ``asset_id`` pay; ``None`` when there are none."""

    orders = _working_in(state, asset_id)
    if not orders:
        return None
    paid: dict[Hashable, list[tuple[OMSOrder, Decimal]]] = {}
    for order in orders:
        pays = None if order.order_id in aside else _payment_of(state, order)
        if pays is not None:
            for owed in (True,) if pays.on_line else (True, False):
                paid.setdefault((pays.currency, owed, True), []).append((order, pays.amount))
                paid.setdefault((pays.currency, owed, False), []).append((order, pays.taken))
    return _Terms(
        len(orders), tuple((name, tuple(_most_of_each(each))) for name, each in paid.items())
    )


def _at_no_rate(currency: str) -> Hashable:
    """What a payment is read at: it is in the currency it is paid in."""

    raise AssertionError(f"no payment is converted, and one named {currency}")
