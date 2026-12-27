"""FX forwards dealt on margin: the agreement a deal is under, and what one may yet call.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

What an agreement requires of the deals booked is the portfolio's to say
(:mod:`alphalab.portfolio.fx_margin`). This adds the orders still working, which
only the run sees (v4.4, ADR-0085).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.oms.ids import OrderId
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.agreements import FxCloseOut, FxMarginAgreement, FxNetting
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import (
    FxMarginPosition,
    NettedPair,
    claims,
    collateral_transfer,
    fx_margin_position,
    netted_notionals,
    required,
)
from alphalab.runtime._pipeline.alternatives import _ALL, _counting
from alphalab.runtime._pipeline.calendars import _fx_value_date
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.model import ExecutionPipelineConfig, ExecutionPipelineState
from alphalab.runtime.exceptions import RuntimeValidationError

_ZERO: Final = Decimal("0")

#: What the orders working under an agreement would buy, and sell, of each exposure.
type _Working = Mapping[NettedPair, tuple[Decimal, Decimal]]


def _margined_forward(
    state: ExecutionPipelineState, asset_id: str
) -> tuple[InstrumentRecord, FxTerms, FxMarginAgreement] | None:
    """``asset_id``'s record, terms and margin agreement, when a deal in it is under one (ADR-0085).

    A forward's, deliverable or not: a spot deal is paid for. An account that
    states no agreement costs one emptiness check.
    """

    account = state.portfolio.account
    if not account.agreements:
        return None
    record = _fx_record(state, asset_id)
    if record is None:
        return None
    terms = record.terms
    assert isinstance(terms, FxTerms)  # the registry's fx_pairs says so
    if terms.kind is FxKind.SPOT:
        return None
    agreement = account.agreement_for(terms.base, terms.quote)
    return None if agreement is None else (record, terms, agreement)


def _exposure_of(
    state: ExecutionPipelineState,
    covered: tuple[InstrumentRecord, FxTerms, FxMarginAgreement],
    at: float,
) -> NettedPair | None:
    """The exposure a deal struck at ``at`` would count towards; ``None``: it has no value date."""

    record, terms, agreement = covered
    if agreement.netting is FxNetting.PAIR:
        return (terms.base, terms.quote, None)
    try:
        value_date, _ = _fx_value_date(state, record, terms, at)
    except RuntimeValidationError:
        return None  # an order that cannot deal at all
    return (terms.base, terms.quote, value_date)


def _working_under(
    state: ExecutionPipelineState,
    agreement: FxMarginAgreement,
    at: float,
    aside: Collection[OrderId] = _ALL,
) -> dict[NettedPair, tuple[Decimal, Decimal]]:
    """What the orders working under ``agreement`` would buy and sell, dealt now, by exposure.

    Those ``aside`` are left out, for a deal judged in their place (ADR-0099).
    Found by the pairs the registry declares, not by every order the book has working:
    a deal cost the more the more shares waited beside it (v4.4, V44-F38).
    """

    working: dict[NettedPair, tuple[Decimal, Decimal]] = {}
    registry, by_asset = state.config.instruments, state.oms.working_by_asset
    if registry is None or not by_asset:
        return working
    for asset_id in registry.fx_pairs or ():
        if asset_id not in by_asset:
            continue
        covered = _margined_forward(state, asset_id)
        if covered is None or covered[2] is not agreement:
            continue
        pair = _exposure_of(state, covered, at)
        if pair is None:
            continue
        bought, sold = working.get(pair, (_ZERO, _ZERO))
        for order in _counting(state, asset_id, aside):
            if order.side is OMSSide.BUY:
                bought = ACCOUNTING_CONTEXT.add(bought, order.remaining_quantity)
            else:
                sold = ACCOUNTING_CONTEXT.add(sold, order.remaining_quantity)
        working[pair] = (bought, sold)
    return working


def _initial_with(
    state: ExecutionPipelineState,
    position: FxMarginPosition,
    working: _Working,
    rates: FxRates,
    at: float,
    adding: Mapping[NettedPair, Decimal] | None = None,
) -> Decimal:
    """The initial requirement were the working orders, and ``adding``, dealt at the market.

    Any of the working orders may deal and any may not, so each exposure is read
    at the larger of what every purchase and what every sale would leave it.
    ``adding``, signed, is one deal, or a package's legs together. Dealt at the
    market, each is worth nothing when struck.
    """

    ctx = ACCOUNTING_CONTEXT
    more = adding or {}
    held = {(e.base, e.quote, e.value_date): e.notional for e in position.exposures}
    worst: dict[NettedPair, Decimal] = {}
    for pair in {**held, **working, **more}:
        net, signed = held.get(pair, _ZERO), more.get(pair, _ZERO)
        bought, sold = working.get(pair, (_ZERO, _ZERO))
        long = ctx.add(ctx.add(net, bought), max(signed, _ZERO))
        short = ctx.add(ctx.subtract(net, sold), min(signed, _ZERO))
        worst[pair] = max(long, short, key=Decimal.copy_abs)
    initial, _ = claims(position.agreement, worst, position.value, rates, at)
    return required(position.agreement, initial, state.portfolio.account.currency_units)


def _may_call(
    state: ExecutionPipelineState, agreement: FxMarginAgreement, rates: FxRates, at: float
) -> Decimal:
    """What ``agreement`` may still take of the account's cash at ``at``: at least nothing.

    What restores the initial requirement were every working order that raises it
    dealt, or, when none does, what the agreement calls for now.
    """

    position = fx_margin_position(state.portfolio, agreement, rates, at)
    working = _working_under(state, agreement, at)
    due = position.due
    if working:
        initial = _initial_with(state, position, working, rates, at)
        if initial > position.initial:
            due = collateral_transfer(
                agreement, ACCOUNTING_CONTEXT.subtract(initial, position.posted)
            )
    return max(_ZERO, due)


def _held_back(
    state: ExecutionPipelineState,
    currency: str,
    rates: FxRates,
    at: float,
    but: Iterable[FxMarginAgreement] = (),
) -> Decimal | str:
    """What the account's margin agreements may still take of ``currency``'s cash (ADR-0085).

    What any other payment in it leaves them, beside what is already posted.
    ``but`` are agreements the caller counts itself. The reason, when what one
    requires cannot be known.
    """

    held = _ZERO
    left_out = tuple(but)
    for agreement in state.portfolio.account.agreements:
        if agreement.currency != currency or agreement in left_out:
            continue
        try:
            held = ACCOUNTING_CONTEXT.add(held, _may_call(state, agreement, rates, at))
        except PortfolioError as missing:
            return (
                f"{agreement.dealer} may call for {currency} against the account's forwards, and "
                f"how much cannot be known: {missing}"
            )
    return held


def _raises_exposure(
    state: ExecutionPipelineState,
    covered: tuple[InstrumentRecord, FxTerms, FxMarginAgreement],
    signed: Decimal,
    at: float,
) -> bool:
    """Whether dealing ``signed`` more would take what its deals net to further from nothing."""

    pair = _exposure_of(state, covered, at)
    if pair is None:
        return True
    net = netted_notionals(state.portfolio, covered[2], at).get(pair, _ZERO)
    return ACCOUNTING_CONTEXT.add(net, signed).copy_abs() > net.copy_abs()


def _require_marginable(config: ExecutionPipelineConfig) -> None:
    """Refuse a configuration whose margin agreements cannot be kept (v4.4, ADR-0085).

    Read once, before the portfolio exists, and again on a restore. An account
    that states no agreement is not read.

    Raises:
        RuntimeValidationError: If an agreement is stated with no instrument
            registry to say what a forward is; its collateral currency is not
            one the run settles; it closes deals out in a run that refuses to
            sell short; or a forward it covers is also dealt on a line, is
            quoted the other way round, or is non-deliverable in an account that
            states no way of valuing one before its fixing.
    """

    account = config.account
    if not account.agreements:
        return
    registry = config.instruments
    if registry is None:
        raise RuntimeValidationError(
            "The account margins its FX forwards, and the run declares no instrument registry "
            "to say which instruments are forwards. Set ExecutionPipelineConfig.instruments."
        )
    for agreement in account.agreements:
        named = f"{agreement.dealer}'s margin agreement"
        if agreement.currency not in config.settlement_currencies:
            settles = ", ".join(sorted(config.settlement_currencies))
            raise RuntimeValidationError(
                f"{named} is collateralized in {agreement.currency}, and this pipeline settles "
                f"in {settles}: the account could hold no {agreement.currency} to post."
            )
        if agreement.close_out is not FxCloseOut.NONE and not (
            config.allocation_constraints.allow_shorting
        ):
            raise RuntimeValidationError(
                f"{named} closes deals out by dealing against them, and this run refuses to "
                "sell what it does not hold: an FX deal leaves no position to sell. Set "
                "AllocationConstraints.allow_shorting, or state FxCloseOut.NONE."
            )
    for asset_id in registry.fx_pairs or ():
        record = registry.record_for(asset_id)
        assert record is not None and isinstance(record.terms, FxTerms)  # the index says so
        terms = record.terms
        if terms.kind is FxKind.SPOT:
            continue
        pair = f"{record.symbol} on {record.exchange}"
        reversed_by = account.agreement_for(terms.quote, terms.base)
        if reversed_by is not None:
            raise RuntimeValidationError(
                f"{pair} is quoted {terms.base}/{terms.quote}, and {reversed_by.dealer}'s margin "
                f"agreement states {terms.quote}/{terms.base}: a notional is not turned round. "
                "State the pair as it is quoted."
            )
        covering = account.agreement_for(terms.base, terms.quote)
        if covering is None:
            continue
        if terms.line is not None:
            raise RuntimeValidationError(
                f"{pair} is dealt on a line and under {covering.dealer}'s margin agreement: what "
                "holds a deal is one or the other."
            )
        if terms.kind is FxKind.NDF and account.forwards is None:
            raise RuntimeValidationError(
                f"{pair} is non-deliverable and under {covering.dealer}'s margin agreement, and "
                "the account states no ForwardValuationPolicy: what it has lost would not be "
                "known, or called for, before it is fixed. State Account.forwards."
            )
