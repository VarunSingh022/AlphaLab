"""Cash an order spends: currency balances, FX lines, pending entries and owed cash.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.settlement import PendingSettlement
from alphalab.runtime._pipeline.calendars import _fx_value_date
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.instruments import _declared, _fx_record, _fx_record_in
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.values import _settlement_currency_for
from alphalab.runtime.exceptions import RuntimeValidationError


def _currency_cash_refusal(
    state: ExecutionPipelineState, request: OrderRequest, at: float
) -> str | None:
    """Why a purchase's own settlement currency cannot pay for it, or ``None`` (ACC-017).

    Read only in a book settling more than one currency -- in one, buying power
    is that currency's cash and the risk gate holds it -- and only for a purchase
    paying its notional in full: not one covering a short, which is financed past
    the cash (FUT-017), nor one bought on margin (FUT-018). Its cost at the
    request's price must be within the currency's cash less what is reserved,
    less what pending entries take of it (:func:`_pending_path`: proceeds not yet
    received pay nothing now, and a pending debit holds back only what credits
    arriving by its date leave unpaid), less every buy already working in it;
    cash in another currency is not converted to pay it (ADR-0035). An FX deal
    pays a currency on either side, and is read by :func:`_fx_cash_refusal`
    (ADR-0067).
    """

    if not state.config.is_multi_currency:
        return None
    fx = _fx_record(state, request.asset_id)
    if fx is not None:
        assert isinstance(fx.terms, FxTerms)  # the registry's fx_pairs says so
        return _fx_cash_refusal(state, request, fx, at)
    if request.side is not CoreSide.BUY:
        return None
    asset_id = request.asset_id
    economics = _economics_of(state, asset_id)
    if economics is not None and not economics.settlement.pays_notional:
        return None
    position = state.portfolio.positions.get(asset_id)
    if position is not None and position.quantity < 0:
        return None  # a cover, financed past the cash
    if _purchased_on_margin(state, asset_id, request.quantity):
        return None
    currency = _settlement_currency_for(state, asset_id)
    ctx = ACCOUNTING_CONTEXT
    multiplier = _multiplier(economics)
    cost = ctx.multiply(ctx.multiply(request.quantity, request.price), multiplier)
    cash = state.portfolio.cash
    available = ctx.subtract(cash.balance(currency), cash.reserved.get(currency, Decimal("0")))
    if state.portfolio.unsettled:
        # Paid now: what the pending entries take of the cash from this instant on.
        lowest, pending, _ = _pending_path(
            state.portfolio.unsettled, state.config.instruments, currency, at, at
        )
        available = ctx.add(available, ctx.subtract(lowest, pending))
    for order in _working_buys(state):
        if _settlement_currency_for(state, order.asset_id) != currency:
            continue
        unit = _multiplier(_economics_of(state, order.asset_id))
        price = order.limit_price or state.market_prices.get(order.asset_id, Decimal("0"))
        available = ctx.subtract(
            available, ctx.multiply(ctx.multiply(order.remaining_quantity, price), unit)
        )
    if cost <= available:
        return None
    return (
        f"The purchase costs {cost} {currency} and the book can pay {max(available, Decimal(0))} "
        f"{currency}: a fill settles in its own currency, and cash in another is not converted "
        "to pay it. Fund the currency first (Funding, RunEngine.fund)."
    )


def _fx_flows(
    state: ExecutionPipelineState, request: OrderRequest, at: float
) -> tuple[tuple[str, Decimal], tuple[str, Decimal], float] | None:
    """What an FX order pays and receives, and when: ``(paid, received, value instant)``.

    ``None`` for an order that is not an FX deal, or whose value date cannot be
    found. A purchase pays the quote, ``quantity x price``, and receives the
    base; a sale pays the base and receives the quote (ADR-0067).
    """

    fx = _fx_record(state, request.asset_id)
    if fx is None:
        return None
    terms = fx.terms
    assert isinstance(terms, FxTerms)  # the registry's fx_pairs says so
    if terms.kind is FxKind.NDF:
        return None  # an NDF exchanges nothing at its trade: its difference is owed at its fixing
    try:
        _, arrives = _fx_value_date(state, fx, terms, at)
    except RuntimeValidationError:
        return None
    value = ACCOUNTING_CONTEXT.multiply(request.quantity, request.price)
    if request.side is CoreSide.BUY:
        return (terms.quote, value), (terms.base, request.quantity), arrives
    return (terms.base, request.quantity), (terms.quote, value), arrives


def _fx_cash_refusal(
    state: ExecutionPipelineState,
    request: OrderRequest,
    record: InstrumentRecord,
    at: float,
    siblings: Sequence[OrderRequest] = (),
) -> str | None:
    """Why the currency an FX deal pays cannot pay it by its value date, or ``None`` (ADR-0067).

    A purchase pays the quote, ``quantity x price``; a sale pays the base,
    ``quantity``. Either is paid from that currency's cash, less what is
    reserved, less every working order that pays in it -- a buy of what is
    priced in it, a sale of a pair whose base it is -- and less what pending
    entries take of it from the deal's value date on (:func:`_pending_path`). A
    credit that arrives by the deal's own value date is counted: a forward
    maturing that day delivers what the deal pays, which is how a rollover's
    near leg is paid. A later debit holds back only what the credits arriving
    by its own date leave unpaid (ADR-0077). Cash in another currency is not
    converted to pay it (ADR-0035). A deal whose value date cannot be found is
    left to :func:`_terms_refusal`, which says why.

    ``siblings`` are the other legs of the deal's package (ADR-0062): what they
    pay in the currency is committed with it, and what they receive in it by
    the deal's value date pays it -- a swap's near leg pays its far leg.

    A pair declaring an :class:`~alphalab.instrument.terms.FxLine` in the
    currency (v4.3, ADR-0077) deals on credit: the leg is owed on the line,
    not paid from cash, and is refused only if what the pair already owes in
    the currency, outstanding, and the leg together exceed the line. A
    currency's own cash counts a leg a line carries as not yet spent until its
    value date. A deal paying at or after that date is paid from what the leg
    has left (v4.4, V44-F20).
    """

    flows = _fx_flows(state, request, at)
    if flows is None:
        return None
    (currency, need), _, settles_at = flows
    ctx = ACCOUNTING_CONTEXT
    line = _fx_line(record, currency)
    if line is not None:
        owed = _owed_on_line(state, record.asset_id, currency, at)
        if ctx.add(owed, need) <= line:
            return None
        return (
            f"{record.symbol} on {record.exchange} owes {owed} {currency} on its line of {line} "
            f"{currency}, and this deal would owe {need} more: a line bounds what the pair's "
            "deals owe, outstanding."
        )
    cash = state.portfolio.cash
    available = ctx.subtract(cash.balance(currency), cash.reserved.get(currency, Decimal("0")))
    if state.portfolio.unsettled:
        # Paid at its value date: what the pending entries take of the cash from then on.
        lowest, pending, _ = _pending_path(
            state.portfolio.unsettled, state.config.instruments, currency, at, settles_at
        )
        available = ctx.add(available, ctx.subtract(lowest, pending))
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        if order.side is OMSSide.BUY:
            if _settlement_currency_for(state, order.asset_id) != currency:
                continue
            unit = _multiplier(_economics_of(state, order.asset_id))
            price = order.limit_price or state.market_prices.get(order.asset_id, Decimal("0"))
            available = ctx.subtract(
                available, ctx.multiply(ctx.multiply(order.remaining_quantity, price), unit)
            )
            continue
        other = _fx_record(state, order.asset_id)
        if other is not None and isinstance(other.terms, FxTerms) and other.terms.base == currency:
            available = ctx.subtract(available, order.remaining_quantity)
    for sibling in siblings:
        moved = _fx_flows(state, sibling, at)
        if moved is None:
            continue
        (pays, paid), (gets, received), arrives = moved
        if pays == currency:
            available = ctx.subtract(available, paid)
        if gets == currency and arrives <= settles_at:
            available = ctx.add(available, received)
    if need <= available:
        return None
    return (
        f"{record.symbol} on {record.exchange} pays {need} {currency}, and the book can pay "
        f"{max(available, Decimal(0))} {currency} by the deal's value date: an FX deal is paid "
        "from the currency's own cash, and cash in another is not converted to pay it. Fund "
        "the currency first (Funding, RunEngine.fund), or declare the pair's line (FxLine)."
    )


def _fx_line(record: InstrumentRecord, currency: str) -> Decimal | None:
    """The line ``record``'s pair declares in ``currency``, or ``None`` (ADR-0077)."""

    terms = record.terms
    line = terms.line if isinstance(terms, FxTerms) else None
    return line.amount if line is not None and line.currency == currency else None


def _owed_on_line(
    state: ExecutionPipelineState, asset_id: str, currency: str, at: float
) -> Decimal:
    """What the pair ``asset_id``'s deals owe in ``currency``, pending at ``at`` (ADR-0077)."""

    owed = Decimal("0")
    for entry in state.portfolio.unsettled:
        if (
            entry.asset_id == asset_id
            and entry.currency == currency
            and entry.cash < 0
            and entry.pending_at(at)
        ):
            owed = ACCOUNTING_CONTEXT.subtract(owed, entry.cash)
    return owed


def _financed_debits(
    state: ExecutionPipelineState, currency: str, at: float, paid_at: float
) -> Decimal:
    """The legs a pair's line carries in ``currency`` that a payment at ``paid_at`` may spend.

    A leg dealt on a line is booked out of trade-date cash at its deal, as
    every leg is, but nothing was paid: it is owed on the line until its value
    date. So the currency's cash counts it back for anything else the book
    pays before then (ADR-0077). A funded deal's debit is not counted back: its
    cash is what pays it.
    """

    total = Decimal("0")
    for entry in state.portfolio.unsettled:
        if entry.currency != currency or entry.cash >= 0 or not entry.pending_at(at):
            continue
        if entry.settles_at <= paid_at:
            continue  # gone by the time the payment is made
        if _on_a_line(state.config.instruments, entry.asset_id, currency):
            total = ACCOUNTING_CONTEXT.subtract(total, entry.cash)
    return total


def _on_a_line(registry: InstrumentRegistry | None, asset_id: str, currency: str) -> bool:
    """Whether ``asset_id`` is a pair whose line carries its legs in ``currency`` (ADR-0077)."""

    record = _fx_record_in(registry, asset_id)  # the registry's FX index, keyed
    return record is not None and _fx_line(record, currency) is not None


def _pending_path(
    unsettled: Iterable[PendingSettlement],
    registry: InstrumentRegistry | None,
    currency: str,
    at: float,
    start: float,
) -> tuple[Decimal, Decimal, Decimal]:
    """``currency``'s pending entries at ``at``, read along their dates (ADR-0077, settled point 8).

    Each pending entry moves the currency's cash at its settlement instant, a
    credit up and a debit down. So a debit is paid at its date by the cash
    settled then, which every credit arrived by that date is part of. Added at
    their instants, the entries' running sum falls lowest somewhere at or
    after ``start``, the instant a payment is made: that lowest is what they
    leave the payment of the cash settled now. A credit arriving after
    ``start`` pays nothing at ``start``; a debit that credits arriving by its
    own date pay takes nothing.

    A leg a pair's line carries is owed on the line until its value date
    (settled point 6), so it holds nothing back from a payment made before
    then. From that date on it is gone (v4.4, V44-F20). A payment made at or
    after it is made from what the leg left. And what has arrived since a
    payment pays the leg before it pays a later debit, so the payment leaves
    that debit its own cash.

    Returns:
        ``(lowest, pending, funded)``: the running sum's lowest from ``start`` on,
        never above what it is at ``start``; what every pending entry adds to
        trade-date cash, signed, a line's legs included; and what the debits
        paid from cash sum to, unsigned. A payment at ``start`` may spend
        trade-date cash less what is reserved, plus ``lowest - pending``.
    """

    ctx = ACCOUNTING_CONTEXT
    zero = Decimal("0")
    pending = funded = zero
    moves: dict[float, Decimal] = {}
    carried: dict[float, Decimal] = {}  # what lines owe at each instant, unsigned
    for entry in unsettled:
        if entry.currency != currency or not entry.pending_at(at):
            continue
        pending = ctx.add(pending, entry.cash)
        settles = entry.settles_at
        if entry.cash < 0:
            if _on_a_line(registry, entry.asset_id, currency):
                carried[settles] = ctx.subtract(carried.get(settles, zero), entry.cash)
                continue
            funded = ctx.subtract(funded, entry.cash)
        moves[settles] = ctx.add(moves.get(settles, zero), entry.cash)
    running = zero
    later: list[float] = []
    for instant in sorted({*moves, *carried}):
        if instant <= start:
            moved = ctx.subtract(moves.get(instant, zero), carried.get(instant, zero))
            running = ctx.add(running, moved)
        else:
            later.append(instant)
    lowest = paid_from = running
    for instant in later:
        running = ctx.add(running, moves.get(instant, zero))
        arrived = ctx.subtract(running, paid_from)
        if arrived > 0:
            # A line's leg takes what has arrived since, never what the payment spends.
            running = ctx.subtract(running, min(carried.get(instant, zero), arrived))
        lowest = min(lowest, running)
    return lowest, pending, funded


def _working_buys(state: ExecutionPipelineState) -> tuple[OMSOrder, ...]:
    """Every buy order working, in the order the OMS keeps them."""

    out: list[OMSOrder] = []
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        if order.side is OMSSide.BUY:
            out.append(order)
    return tuple(out)


def _spends_owed_cash(
    state: ExecutionPipelineState, report: ExecutionReport, quantity: Decimal
) -> bool:
    """Whether a purchase spends cash a pair's line has not yet taken (ADR-0077).

    A forward dealt on a line is out of trade-date cash from its deal and owed
    only at its value date, so a purchase may spend that cash meanwhile. Such a
    fill is booked as the obligation it leaves, as a financed debit is. Only
    when the cash alone falls short and the line's pending debits make it up:
    a purchase the cash covers is booked as it always was.
    """

    if quantity <= 0 or not state.config.is_multi_currency:
        return False
    economics = _economics_of(state, report.asset_id)
    if economics is not None and not economics.settlement.pays_notional:
        return False
    ctx = ACCOUNTING_CONTEXT
    cost = ctx.add(
        ctx.multiply(ctx.multiply(quantity, report.fill_price), _multiplier(economics)),
        report.commission,
    )
    return _short_until_a_line_settles(
        state, report.currency, cost, report.timestamp, report.timestamp
    )


def _short_until_a_line_settles(
    state: ExecutionPipelineState, currency: str, cost: Decimal, at: float, paid_at: float
) -> bool:
    """Whether ``currency``'s cash covers ``cost`` only with what lines have not yet taken.

    The one test a purchase and a funded FX deal are booked by (ADR-0077): the
    cash alone falls short, and the legs lines still owe after ``paid_at``, the
    instant the payment is made, make it up.
    """

    available = state.portfolio.cash.available_cash(currency)
    if cost <= available:
        return False
    owed = _financed_debits(state, currency, at, paid_at)
    return bool(owed) and cost <= ACCOUNTING_CONTEXT.add(available, owed)


def _fx_financed(
    state: ExecutionPipelineState,
    terms: FxTerms,
    report: ExecutionReport,
    quantity: Decimal,
    settles_at: float,
) -> str | None:
    """The currency an FX fill may leave owing, or ``None``: every leg paid from cash (ADR-0077).

    The currency the pair's own line is in, or the one the deal pays when that
    currency's cash covers it only with what other lines have not taken by the
    deal's value date. Such a deal is booked as the obligation it leaves, as a
    purchase is (v4.4, V44-F21).
    """

    buying = quantity > 0
    pays = terms.quote if buying else terms.base
    line = None if terms.line is None else terms.line.currency
    if line == pays:
        return line
    ctx = ACCOUNTING_CONTEXT
    cost = (
        ctx.add(ctx.multiply(quantity, report.fill_price), report.commission)
        if buying
        else quantity.copy_abs()
    )
    short = _short_until_a_line_settles(state, pays, cost, report.timestamp, settles_at)
    return pays if short else line


def _purchased_on_margin(state: ExecutionPipelineState, asset_id: str, quantity: Decimal) -> bool:
    """Whether a fill buying ``quantity`` is booked as a financed debit (FUT-018)."""

    if quantity <= 0:
        return False
    registry = state.config.instruments
    if registry is None or not registry.margined or asset_id not in registry.margined:
        return False
    record = _declared(state, asset_id)
    return record is not None and record.margin is not None and record.margin.purchase_on_margin
