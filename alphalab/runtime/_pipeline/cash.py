"""Cash an order spends: currency balances, FX lines and margin, pending entries, owed cash.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import CurrencyUnits
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.agreements import FxMarginAgreement
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import NettedPair, collateral_transfer, fx_margin_position
from alphalab.portfolio.money import to_money
from alphalab.portfolio.settlement import PendingSettlement, _Unsettled
from alphalab.runtime._pipeline.alternatives import _ALL, _aside
from alphalab.runtime._pipeline.calendars import _fx_value_date
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.fx_margin import (
    _exposure_of,
    _held_back,
    _initial_with,
    _margined_forward,
    _working_under,
)
from alphalab.runtime._pipeline.instruments import _fx_record, _fx_record_in
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.payments import (
    _fx_line,
    _purchased_on_margin,
    _working_payments,
)
from alphalab.runtime._pipeline.values import _EXACT_SUM, _settlement_currency_for
from alphalab.runtime.exceptions import RuntimeValidationError

_ZERO: Final = Decimal("0")


def _currency_cash_refusal(
    state: ExecutionPipelineState, request: OrderRequest, rates: FxRates, at: float
) -> str | None:
    """Why a purchase's own settlement currency cannot pay for it, or ``None`` (ACC-017).

    Read only in a book settling more than one currency -- in one, buying power
    is that currency's cash and the risk gate holds it -- or margining its FX
    forwards, which take cash no order spends (v4.4, ADR-0085); and only for a
    purchase paying its notional in full: not one that only covers a short, which
    is owed whatever the cash (FUT-017), nor one bought on margin (FUT-018). One
    that goes past the short pays for all it buys (v4.4, V44-F23), at its limit
    where that is below the market. A purchase's cost at
    the request's price must be within the currency's cash less what is
    reserved, less what pending entries take of it (:func:`_pending_path`:
    proceeds not yet received pay nothing now, and a pending debit holds back
    only what credits arriving by its date leave unpaid), less every order
    already working that pays in it now, less what margin agreements may still
    call for; cash in another currency is not converted to pay it (ADR-0035). An
    FX deal pays a currency on either side, and is read by
    :func:`_fx_cash_refusal` (ADR-0067), or, on margin, by
    :func:`_fx_margin_refusal`.
    """

    if not state.config.is_multi_currency and not state.portfolio.account.agreements:
        return None
    fx = _fx_record(state, request.asset_id)
    if fx is not None:
        return _fx_deal_refusal(state, request, fx, (), rates, at)
    if request.side is not CoreSide.BUY:
        return None
    asset_id = request.asset_id
    economics = _economics_of(state, asset_id)
    if economics is not None and not economics.settlement.pays_notional:
        return None
    position = state.portfolio.positions.get(asset_id)
    if position is not None and position.quantity <= -request.quantity:
        return None  # a cover, owed whatever the cash
    if _purchased_on_margin(state, asset_id, request.quantity):
        return None
    currency = _settlement_currency_for(state, asset_id)
    ctx = ACCOUNTING_CONTEXT
    multiplier = _multiplier(economics)
    price = request.price
    limit = request.terms.limit_price
    if position is not None and position.quantity < 0 and limit is not None:
        price = min(price, limit)
    cost = ctx.multiply(ctx.multiply(request.quantity, price), multiplier)
    held = _held_back(state, currency, rates, at)
    if isinstance(held, str):
        return held
    available = _payable(state.portfolio, state.config.instruments, currency, at, at)
    others = _working_payments(
        state, currency, owed=False, asset_id=asset_id, aside=_aside(state, request)
    )
    available = ctx.subtract(available, others)
    available = ctx.subtract(available, held)
    if cost <= available:
        return None
    return (
        f"The purchase costs {cost} {currency} and the book can pay {max(available, Decimal(0))} "
        f"{currency}: a fill settles in its own currency, and cash in another is not converted "
        "to pay it. Fund the currency first (Funding, RunEngine.fund)."
    )


def _payable(
    portfolio: PortfolioState,
    registry: InstrumentRegistry | None,
    currency: str,
    at: float,
    paid_at: float,
) -> Decimal:
    """What ``currency``'s cash at ``at`` can pay at ``paid_at``.

    The cash less what is reserved, and less what the pending entries take of it
    from ``paid_at`` on (:func:`_pending_path`). Below nothing, when what is
    owed is more.
    """

    ctx = ACCOUNTING_CONTEXT
    cash = portfolio.cash
    available = ctx.subtract(cash.balance(currency), cash.reserved.get(currency, Decimal("0")))
    if portfolio.unsettled:
        lowest, pending, _ = _pending_path(portfolio.unsettled, registry, currency, at, paid_at)
        available = ctx.add(available, ctx.subtract(lowest, pending))
    return available


def _fx_deal_refusal(
    state: ExecutionPipelineState,
    request: OrderRequest,
    record: InstrumentRecord,
    siblings: Sequence[OrderRequest],
    rates: FxRates,
    at: float,
) -> str | None:
    """Why the account cannot take on an FX deal, or ``None``: its margin's, or its cash's to say.

    ``siblings`` are the other legs of the deal's package.
    """

    if _margined_forward(state, request.asset_id) is not None:
        return _fx_margin_refusal(state, (request, *siblings), rates, at)
    return _fx_cash_refusal(state, request, record, rates, at, siblings)


def _fx_margin_refusal(
    state: ExecutionPipelineState, deals: Sequence[OrderRequest], rates: FxRates, at: float
) -> str | None:
    """Why the account cannot margin ``deals``, or ``None`` (v4.4, ADR-0085).

    ``deals`` are one order, or a package's legs, read together as they are
    dealt together. For each agreement one is under, the initial requirement is
    read with every working order dealt, first without these and then with
    them. When they do not raise it nothing is asked, so a book short of
    collateral can always deal its way out. When they do, what the agreement
    would call for must be within the cash free in its currency now: less what
    the working orders pay, what the package's own funded legs pay, and what the
    other agreements may still call for. A deal is worth nothing when struck, so
    its commission is called for at the step's end.
    """

    ctx = ACCOUNTING_CONTEXT
    adding: dict[str, dict[NettedPair, Decimal]] = {}
    under: dict[str, FxMarginAgreement] = {}
    paid: dict[str, Decimal] = {}
    # A package's legs are alternatives to nothing: only an order alone is judged in
    # place of others (ADR-0099).
    aside = _aside(state, deals[0]) if len(deals) == 1 else _ALL
    for deal in deals:
        covered = _margined_forward(state, deal.asset_id)
        if covered is None:
            flows = _fx_flows(state, deal, at)
            if flows is not None:
                pays, amount = flows[0]
                paid[pays] = ctx.add(paid.get(pays, Decimal("0")), amount)
            continue
        agreement = covered[2]
        pair = _exposure_of(state, covered, at)
        if pair is None:
            return None  # it has no value date, which _terms_refusal says why
        under[agreement.dealer] = agreement
        nets = adding.setdefault(agreement.dealer, {})
        signed = deal.quantity if deal.side is CoreSide.BUY else -deal.quantity
        nets[pair] = ctx.add(nets.get(pair, Decimal("0")), signed)
    needed: dict[str, Decimal] = {}
    for dealer, agreement in under.items():
        try:
            position = fx_margin_position(state.portfolio, agreement, rates, at)
            working = _working_under(state, agreement, at, aside)
            before = _initial_with(state, position, working, rates, at)
            after = _initial_with(state, position, working, rates, at, adding[dealer])
        except PortfolioError as missing:
            return (
                f"The deal is under {dealer}'s margin agreement, and what it would require "
                f"cannot be known: {missing}"
            )
        if after <= before:
            continue
        call = collateral_transfer(agreement, ctx.subtract(after, position.posted))
        if call > 0:
            currency = agreement.currency
            needed[currency] = ctx.add(needed.get(currency, Decimal("0")), call)
    for currency, call in needed.items():
        held = _held_back(state, currency, rates, at, under.values())
        if isinstance(held, str):
            return held
        free = _payable(state.portfolio, state.config.instruments, currency, at, at)
        for taken in (
            _working_payments(state, currency, owed=False, whole=True),
            paid.get(currency, Decimal("0")),
            held,
        ):
            free = ctx.subtract(free, taken)
        if call > free:
            dealers = " and ".join(d for d, a in under.items() if a.currency == currency)
            return (
                f"The deal would raise the margin {dealers} requires, for a call of {call} "
                f"{currency}, and the book can post {max(free, Decimal(0))} {currency}: it is "
                "posted from that currency's own cash, and cash in another is not converted to "
                "pay it. Fund the currency first (Funding, RunEngine.fund)."
            )
    return None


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
    rates: FxRates,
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
    by its own date leave unpaid (ADR-0077). What the account's margin
    agreements may still call for is left them (v4.4, ADR-0085). Cash in another
    currency is not converted to pay it (ADR-0035). A deal whose value date
    cannot be found is left to :func:`_terms_refusal`, which says why.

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
    held = _held_back(state, currency, rates, at)
    if isinstance(held, str):
        return held
    # Paid at its value date: what the pending entries take of the cash from then on.
    available = _payable(state.portfolio, state.config.instruments, currency, at, settles_at)
    others = _working_payments(
        state, currency, owed=True, asset_id=request.asset_id, aside=_aside(state, request)
    )
    available = ctx.subtract(available, others)
    available = ctx.subtract(available, held)
    for sibling in siblings:
        moved = _fx_flows(state, sibling, at)
        if moved is None:
            continue
        (pays, paid), (gets, received), arrives = moved
        if pays == currency and _margined_forward(state, sibling.asset_id) is None:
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


def _owed_on_line(
    state: ExecutionPipelineState, asset_id: str, currency: str, at: float
) -> Decimal:
    """What the pair ``asset_id``'s deals owe in ``currency``, pending at ``at`` (ADR-0077)."""

    return _moved_by(state.portfolio.unsettled, asset_id, currency, at)[1]


def _financed_debits(
    state: ExecutionPipelineState, currency: str, at: float, paid_at: float
) -> Decimal:
    """The legs owed in ``currency`` that a payment at ``paid_at`` may spend first.

    A leg dealt on a line or on margin is booked out of trade-date cash at its
    deal, as every leg is, but nothing was paid: it is owed until its value
    date. So the currency's cash counts it back for anything else the book
    pays before then (ADR-0077, ADR-0085). A funded deal's debit is not counted
    back: its cash is what pays it.
    """

    total = Decimal("0")
    unsettled, registry = state.portfolio.unsettled, state.config.instruments
    dated = _pending_moves(unsettled, registry)
    if dated is not None:
        for (settles, unfixed), each in dated.get(currency, _NOTHING_PENDING).moves.items():
            # What settles by the payment is gone by the time it is made.
            if settles > paid_at and (unfixed or settles > at):
                total = ACCOUNTING_CONTEXT.add(total, each.owed)
        return total
    for entry in unsettled:
        if entry.currency != currency or entry.cash >= 0 or not entry.pending_at(at):
            continue
        if entry.settles_at > paid_at and _is_owed(registry, entry):
            total = ACCOUNTING_CONTEXT.subtract(total, entry.cash)
    return total


def _spendable(state: ExecutionPipelineState, currency: str, at: float) -> Decimal:
    """``currency``'s cash, not reserved, with what is owed only later counted back (ADR-0077).

    What a delivery or a conversion may spend at ``at``. Where it is more than
    the cash alone, the payment is booked as the obligation it leaves.
    """

    return ACCOUNTING_CONTEXT.add(
        state.portfolio.cash.available_cash(currency), _financed_debits(state, currency, at, at)
    )


def _is_owed(registry: InstrumentRegistry | None, entry: PendingSettlement) -> bool:
    """Whether ``entry`` is owed until its value date, not paid for: on margin, or on a line."""

    return entry.agreement is not None or _on_a_line(registry, entry.asset_id, entry.currency)


def _on_a_line(registry: InstrumentRegistry | None, asset_id: str, currency: str) -> bool:
    """Whether ``asset_id`` is a pair whose line carries its legs in ``currency`` (ADR-0077)."""

    record = _fx_record_in(registry, asset_id)  # the registry's FX index, keyed
    return record is not None and _fx_line(record, currency) is not None


@dataclass(frozen=True, slots=True)
class _Moves:
    """What the pending entries settling at one instant move of one currency, unsigned.

    Attributes:
        received: What the credits bring.
        paid: What the debits paid from cash take.
        owed: What the debits owed until their value date take (:func:`_is_owed`).
        nothing: The sum of the entries that move no cash, which is no amount but
            is written as finely as they are.
    """

    received: Decimal = _ZERO
    paid: Decimal = _ZERO
    owed: Decimal = _ZERO
    nothing: Decimal = _ZERO

    def and_entry(self, cash: Decimal, owed: bool) -> _Moves:
        """These, and one entry's ``cash``."""

        add, subtract = ACCOUNTING_CONTEXT.add, ACCOUNTING_CONTEXT.subtract
        if cash > 0:
            return _Moves(add(self.received, cash), self.paid, self.owed, self.nothing)
        if cash == 0:
            return _Moves(self.received, self.paid, self.owed, add(self.nothing, cash))
        if owed:
            return _Moves(self.received, self.paid, subtract(self.owed, cash), self.nothing)
        return _Moves(self.received, subtract(self.paid, cash), self.owed, self.nothing)


@dataclass(frozen=True, slots=True)
class _Dated:
    """What the pending entries move of one currency, by when.

    Attributes:
        moves: By the instant they settle at, and whether they are pending
            whatever the clock says, as an unfixed NDF is.
        gross: Every entry's amount, unsigned, summed. While this holds every
            digit, so does the sum of any of them, signed and in any order.
    """

    moves: Mapping[tuple[float, bool], _Moves]
    gross: Decimal = _ZERO


def _pending_moves(
    unsettled: tuple[PendingSettlement, ...], registry: InstrumentRegistry | None
) -> Mapping[str, _Dated] | None:
    """What ``unsettled`` moves, summed by currency and by when (v4.4).

    A market's trades settle on a few dates at a time, so a reader of thousands of
    pending trades reads a handful of sums. They are kept with the entries for the
    registry they were read by, which says what is owed rather than paid
    (:func:`_is_owed`), and the next trade's are these and that trade.

    ``None`` when a sum could drop a digit, and so depend on the order it is
    taken in: the entries are then read one by one, as they always were.
    """

    def more(
        found: tuple[Mapping[str, _Dated] | None] | None, entries: Iterable[PendingSettlement]
    ) -> tuple[Mapping[str, _Dated] | None]:
        dated = {} if found is None else found[0]
        return (None if dated is None else _summed(dated, entries, registry),)

    if not isinstance(unsettled, _Unsettled):
        return more(None, unsettled)[0]
    return unsettled.read("moves", _WorkedOutBy(registry), more)[0]


class _WorkedOutBy:
    """What a kept answer holds for: one registry and, where it converts, a rate and its units."""

    __slots__ = ("rate", "registry", "units")

    def __init__(
        self,
        registry: InstrumentRegistry | None,
        rate: Decimal | None = None,
        units: CurrencyUnits | None = None,
    ) -> None:
        self.registry, self.rate, self.units = registry, rate, units

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, _WorkedOutBy)
            and self.registry is other.registry
            and self.units is other.units
            and self.rate == other.rate
        )

    __hash__ = None  # type: ignore[assignment]  # compared, and never a key


def _summed(
    dated: Mapping[str, _Dated],
    entries: Iterable[PendingSettlement],
    registry: InstrumentRegistry | None,
) -> Mapping[str, _Dated] | None:
    """``dated`` and what ``entries`` move, or ``None`` when a sum could be rounded."""

    moves = {currency: dict(each.moves) for currency, each in dated.items()}
    gross = {currency: each.gross for currency, each in dated.items()}
    try:
        for entry in entries:
            currency, cash = entry.currency, entry.cash
            gross[currency] = _EXACT_SUM.add(gross.get(currency, _ZERO), cash.copy_abs())
            by_date = moves.setdefault(currency, {})
            when = (entry.settles_at, entry.fixes_on is not None)
            by_date[when] = by_date.get(when, _NO_MOVES).and_entry(
                cash, cash < 0 and _is_owed(registry, entry)
            )
    except decimal.Inexact:
        return None
    return {currency: _Dated(by_date, gross[currency]) for currency, by_date in moves.items()}


_NO_MOVES: Final = _Moves()
_NOTHING_PENDING: Final = _Dated({})


def _kept_sums[Key: Hashable](
    unsettled: tuple[PendingSettlement, ...],
    name: str,
    by: object,
    amounts: Callable[[PendingSettlement], Iterable[tuple[Key, Decimal]]],
) -> Mapping[Key, Decimal]:
    """The sums of ``amounts`` of every pending entry, by key, kept with the entries (V45-F66).

    A reader that adds up all of them at every order, or on every record, costs a run with
    thousands of trades to settle the square of them.
    """

    def more(
        found: Mapping[Key, Decimal] | None, entries: Iterable[PendingSettlement]
    ) -> Mapping[Key, Decimal]:
        total = dict(found or {})
        for entry in entries:
            for key, amount in amounts(entry):
                total[key] = ACCOUNTING_CONTEXT.add(total.get(key, _ZERO), amount)
        return total

    if not isinstance(unsettled, _Unsettled):
        return more(None, unsettled)
    return unsettled.read(name, by, more)


#: An instrument, a currency, when it settles and whether it waits for a fixing instead.
type _Moved = tuple[str, str, float, bool]


def _received_by_asset(entry: PendingSettlement) -> Iterable[tuple[_Moved, Decimal]]:
    if entry.cash > 0:
        yield _moved(entry), entry.cash


def _paid_by_asset(entry: PendingSettlement) -> Iterable[tuple[_Moved, Decimal]]:
    if entry.cash < 0:
        yield _moved(entry), -entry.cash


def _moved(entry: PendingSettlement) -> _Moved:
    return entry.asset_id, entry.currency, entry.settles_at, entry.fixes_on is not None


def _moved_by(
    unsettled: tuple[PendingSettlement, ...], asset_id: str, currency: str, at: float
) -> tuple[Decimal, Decimal]:
    """What an instrument's entries pending at ``at`` bring of ``currency``, and what they take."""

    found = []
    for name, amounts in (("received", _received_by_asset), ("paid", _paid_by_asset)):
        total = _ZERO
        for (moved, in_, settles, unfixed), amount in _kept_sums(
            unsettled, f"{name} by asset", None, amounts
        ).items():
            if moved == asset_id and in_ == currency and (unfixed or settles > at):
                total = ACCOUNTING_CONTEXT.add(total, amount)
        found.append(total)
    return found[0], found[1]


def _pending_in(
    unsettled: tuple[PendingSettlement, ...],
    registry: InstrumentRegistry | None,
    currency: str,
    base: str,
    rates: FxRates,
    as_of: float,
    units: CurrencyUnits,
) -> tuple[Decimal, Decimal]:
    """What the entries pending at ``as_of`` bring of ``currency``, and owe of it, in ``base``.

    Each is converted, and rounded, on its own: what two trades bring is two amounts. The sums
    are kept while the rate stands (v4.5, V45-F66).
    """

    rate = rates.rate_at(currency, base, as_of)

    def turned(entry: PendingSettlement) -> Iterable[tuple[tuple[bool, float, bool], Decimal]]:
        owed = entry.cash < 0
        if entry.currency != currency or not entry.cash or (owed and not _is_owed(registry, entry)):
            return
        amount = ACCOUNTING_CONTEXT.multiply(abs(entry.cash), rate.rate)
        yield (owed, entry.settles_at, entry.fixes_on is not None), to_money(amount, base, units)

    received = owes = _ZERO
    by = _WorkedOutBy(registry, rate.rate, units)
    for (owed, settles, unfixed), amount in _kept_sums(
        unsettled, f"{currency} in {base}", by, turned
    ).items():
        if not unfixed and settles <= as_of:
            continue
        if owed:
            owes = ACCOUNTING_CONTEXT.add(owes, amount)
        else:
            received = ACCOUNTING_CONTEXT.add(received, amount)
    return received, owes


def _pending_path(
    unsettled: tuple[PendingSettlement, ...],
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
    (settled point 6), and one dealt on margin is owed to its dealer (v4.4,
    ADR-0085), so it holds nothing back from a payment made before then. From
    that date on it is gone (v4.4, V44-F20). A payment made at or after it is
    made from what the leg left. And what has arrived since a payment pays the
    leg before it pays a later debit, so the payment leaves that debit its own
    cash.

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
    carried: dict[float, Decimal] = {}  # what is owed at each instant, unsigned
    dated = _pending_moves(unsettled, registry)
    if dated is not None:
        for (settles, unfixed), each in dated.get(currency, _NOTHING_PENDING).moves.items():
            if not unfixed and settles <= at:
                continue
            net = ctx.subtract(ctx.add(each.received, each.nothing), each.paid)
            pending = ctx.subtract(ctx.add(pending, net), each.owed)
            funded = ctx.add(funded, each.paid)
            moves[settles] = ctx.add(moves.get(settles, zero), net)
            carried[settles] = ctx.add(carried.get(settles, zero), each.owed)
    else:
        for entry in unsettled:
            if entry.currency != currency or not entry.pending_at(at):
                continue
            pending = ctx.add(pending, entry.cash)
            settles = entry.settles_at
            if entry.cash < 0:
                if _is_owed(registry, entry):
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
            # An owed leg takes what has arrived since, never what the payment spends.
            running = ctx.subtract(running, min(carried.get(instant, zero), arrived))
        lowest = min(lowest, running)
    return lowest, pending, funded


def _spends_owed_cash(
    state: ExecutionPipelineState, report: ExecutionReport, quantity: Decimal
) -> bool:
    """Whether a purchase spends cash a pair's line or margin has not yet taken (ADR-0077).

    A forward dealt on a line or on margin is out of trade-date cash from its
    deal and owed only at its value date, so a purchase may spend that cash
    meanwhile. Such a fill is booked as the obligation it leaves, as a financed
    debit is. Only when the cash alone falls short and the owed debits make it
    up: a purchase the cash covers is booked as it always was.
    """

    if quantity <= 0 or not (state.config.is_multi_currency or state.portfolio.account.agreements):
        return False
    economics = _economics_of(state, report.asset_id)
    if economics is not None and not economics.settlement.pays_notional:
        return False
    cost = _purchase_cost(report, quantity, economics)
    return _spends_what_is_owed(state, report.currency, cost, report.timestamp, report.timestamp)


def _purchase_cost(
    report: ExecutionReport, quantity: Decimal, economics: InstrumentEconomics | None
) -> Decimal:
    """What a purchase's fill pays, its commission included, in the currency it settles in."""

    ctx = ACCOUNTING_CONTEXT
    paid = ctx.multiply(ctx.multiply(quantity, report.fill_price), _multiplier(economics))
    return ctx.add(paid, report.commission)


def _spends_what_is_owed(
    state: ExecutionPipelineState, currency: str, cost: Decimal, at: float, paid_at: float
) -> bool:
    """Whether ``currency``'s cash covers ``cost`` only with what is owed later (ADR-0077).

    The one test a payment is booked by: the cash alone falls short, and the
    legs on a line or on margin still owed after ``paid_at``, the instant the
    payment is made, make it up.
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

    The currency one of the pair's own lines is in, or the one the deal pays when that
    currency's cash covers it only with what is still owed at the deal's value
    date, on another line or on margin. Such a deal is booked as the obligation
    it leaves, as a purchase is (v4.4, V44-F21).
    """

    pays, cost = _fx_cost(terms, report, quantity)
    if terms.line_in(pays) is not None:
        return pays
    short = _spends_what_is_owed(state, pays, cost, report.timestamp, settles_at)
    return pays if short else None if terms.line is None else terms.line.currency


def _fx_cost(terms: FxTerms, report: ExecutionReport, quantity: Decimal) -> tuple[str, Decimal]:
    """What an FX fill pays, and the currency it pays it in."""

    if quantity <= 0:
        return terms.base, quantity.copy_abs()
    paid = ACCOUNTING_CONTEXT.multiply(quantity, report.fill_price)
    return terms.quote, ACCOUNTING_CONTEXT.add(paid, report.commission)
