"""FX deals booked, and the refusals of an order's terms and of a forward no rate values.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.order_terms import OrderTerms
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.oms.status import OrderType
from alphalab.portfolio.agreements import FxMarginAgreement
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import collateral_transfer, fx_margin_position
from alphalab.runtime._pipeline.calendars import (
    _fx_value_date,
    _ndf_fixes_on,
    _settlement_calendar_refusal,
)
from alphalab.runtime._pipeline.cash import _fx_cost, _fx_financed, _payable
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM
from alphalab.runtime._pipeline.fx_margin import _margined_forward
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.lifecycle import _fund_refusal
from alphalab.runtime._pipeline.margin import _borrows_for
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.venues import (
    _day_order_close,
    _has_session_bars,
    _needs_session_close,
)
from alphalab.runtime.exceptions import RuntimeValidationError


def _fx_refusal(state: ExecutionPipelineState, record: InstrumentRecord) -> str | None:
    """Why a declared FX pair cannot be traded by this run at all, or ``None`` (ADR-0067)."""

    terms = record.terms
    assert isinstance(terms, FxTerms)
    named = f"{record.symbol} on {record.exchange}"
    if terms.kind is FxKind.NDF:
        assert terms.fixing is not None  # FxTerms requires an NDF's
        settles = terms.fixing.settlement_currency
        if settles in state.config.settlement_currencies:
            return None
        return (
            f"{named} settles the difference from its fixing in {settles}, and this pipeline "
            f"does not settle {settles}. Add {settles!r} to "
            "ExecutionPipelineConfig.also_settles to trade it here."
        )
    if terms.base not in state.config.settlement_currencies:
        return (
            f"{named} exchanges {terms.base} for {terms.quote}, and this pipeline does not "
            f"settle {terms.base}: an FX deal moves both currencies. Add {terms.base!r} to "
            "ExecutionPipelineConfig.also_settles to trade it here."
        )
    return None


def _book_fx_deal(
    state: ExecutionPipelineState,
    report: ExecutionReport,
    record: InstrumentRecord,
    terms: FxTerms,
    signed_quantity: Decimal,
    contributions: tuple[StrategyContribution, ...],
    rates: FxRates,
    *,
    reported: bool = False,
) -> PortfolioState:
    """An FX fill, booked as the two currencies it exchanges (ADR-0067).

    Seam 2's counterpart for the base currency, beside
    :func:`_require_settlement_currency`'s for the quote: a venue's fill is
    refused rather than booked in a currency this pipeline does not settle.

    A forward under one of the account's margin agreements (v4.4, ADR-0085) is
    booked as owed, with each contributing strategy's part of it, and what it
    raises the initial requirement by is posted with it. One a venue ``reported``
    happened, so the leg it pays is owed whatever the cash (V44-F59).
    """

    refusal = _fx_refusal(state, record)
    if refusal is not None:
        raise RuntimeValidationError(
            f"Execution report {report.execution_id} is not booked: {refusal}"
        )
    value_date, instant = _fx_value_date(state, record, terms, report.timestamp)
    covered = _margined_forward(state, report.asset_id)
    agreement = None if covered is None else covered[2]
    dealer = None if agreement is None else agreement.dealer
    parts = (
        ()
        if agreement is None
        else split_by_contribution(signed_quantity, contributions, _ATTRIBUTION_QUANTUM)
    )
    if terms.kind is FxKind.NDF:
        assert terms.fixing is not None  # FxTerms requires an NDF's
        booked = PortfolioEngine.apply_ndf_deal(
            state.portfolio,
            report.asset_id,
            signed_quantity,
            report.fill_price,
            report.commission,
            report.timestamp,
            terms.base,
            terms.quote,
            terms.fixing.settlement_currency,
            value_date=value_date,
            settles_at=instant,
            fixes_on=_ndf_fixes_on(state, terms, value_date),
            agreement=dealer,
            parts=parts,
        )
    else:
        booked = PortfolioEngine.apply_fx_deal(
            state.portfolio,
            report.asset_id,
            signed_quantity,
            report.fill_price,
            report.commission,
            report.timestamp,
            terms.base,
            terms.quote,
            value_date=value_date,
            settles_at=instant,
            financed=(
                None
                if agreement is not None
                else _fx_cost(terms, report, signed_quantity)[0]
                if reported
                else _left_owing(state, terms, report, signed_quantity, instant, rates)
            ),
            forward=terms.kind is FxKind.FORWARD,
            agreement=dealer,
            parts=parts,
        )
    if agreement is None:
        return booked
    return _margined(state, booked, agreement, rates, report.timestamp)


def _left_owing(
    state: ExecutionPipelineState,
    terms: FxTerms,
    report: ExecutionReport,
    quantity: Decimal,
    settles_at: float,
    rates: FxRates,
) -> str | None:
    """The currency an FX fill may leave owing, or ``None``: every leg paid from cash.

    What the pair's line and the cash owed only later pay for (ADR-0077), and what the
    account's margined holdings lend, where a purchase on margin has spent the cash the
    deal was let through on (v4.4, ADR-0097).
    """

    owing = _fx_financed(state, terms, report, quantity, settles_at)
    pays, cost = _fx_cost(terms, report, quantity)
    if owing != pays and _borrows_for(state, pays, cost, rates, report.timestamp):
        return pays
    return owing


def _margined(
    state: ExecutionPipelineState,
    booked: PortfolioState,
    agreement: FxMarginAgreement,
    rates: FxRates,
    at: float,
) -> PortfolioState:
    """``booked``, a deal under ``agreement``, with what it raised the requirement by posted.

    Up to the initial requirement, from the cash then free: a deal is margined
    at the initial rate however far above the maintenance one the collateral
    already is. What the cash falls short by is left to the step's end, which
    calls for it (v4.4, ADR-0085).
    """

    before = fx_margin_position(state.portfolio, agreement, rates, at)
    after = fx_margin_position(booked, agreement, rates, at)
    if after.initial <= before.initial:
        return booked
    due = collateral_transfer(agreement, ACCOUNTING_CONTEXT.subtract(after.initial, after.posted))
    paid = min(due, _payable(booked, state.config.instruments, agreement.currency, at, at))
    return booked if paid <= 0 else PortfolioEngine.move_collateral(booked, agreement, paid, at)


def _forward_refusal(
    state: ExecutionPipelineState, asset_id: str, at: float, rates: FxRates
) -> str | None:
    """Why a deal in ``asset_id`` could not be valued before it settles, or ``None`` (ADR-0084).

    Read for an account that states how it values its forwards, and a pair whose
    deals it so values: a deal struck at ``at`` needs its value date's forward
    rate, the discount factor when the policy discounts, and a rate into the
    account's currency for a difference paid in another. Without one, the
    account's equity could not be stated from the fill on, so the order is
    refused before it exists.
    """

    portfolio = state.portfolio
    policy = portfolio.account.forwards
    if policy is None:
        return None
    record = _fx_record(state, asset_id)
    if record is None:
        return None
    terms = record.terms
    assert isinstance(terms, FxTerms)  # the registry's fx_pairs says so
    if terms.kind is FxKind.SPOT or (terms.kind is FxKind.FORWARD and not policy.deliverable):
        return None
    value_date, _ = _fx_value_date(state, record, terms, at)
    paid_in = terms.quote if terms.fixing is None else terms.fixing.settlement_currency
    base = portfolio.account.base_currency
    try:
        rates.forward_at(terms.base, terms.quote, value_date, at, policy)
        if policy.discounted:
            rates.discount_at(paid_in, value_date, at, policy)
        if terms.fixing is not None and paid_in != base:
            rates.rate_at(paid_in, base, at)
    except PortfolioError as missing:
        return (
            f"{record.symbol} on {record.exchange} is valued before it settles, and a deal struck "
            f"now for {value_date.isoformat()} could not be: {missing}"
        )
    return None


def _terms_refusal(
    state: ExecutionPipelineState, request: OrderRequest, instant: float
) -> str | None:
    """Why an order on these terms cannot be placed here, or ``None`` when it can.

    An order already past its expiry is refused on either routing. Two more are
    refused only in simulation, where the pipeline itself must work the order:
    a resting day order that states no close when no calendar is declared for
    its venue -- the pipeline will not guess a session (EXE-010) -- and an
    auction order for an asset the run has no daily bars for, since an auction
    price is a daily bar's open or close.
    """

    terms = request.terms
    if terms.expire_at is not None and instant >= terms.expire_at:
        return (
            f"The order would be placed at {instant!r}, and its terms expire it at "
            f"{terms.expire_at!r}."
        )
    unsettleable = _settlement_calendar_refusal(state, request.asset_id, instant)
    if unsettleable is not None:
        return unsettleable
    undealt = _fund_refusal(state, request, instant)
    if undealt is not None:
        return undealt
    routing = state.config.routing
    if routing is ExecutionRouting.EXTERNAL:
        if terms.algorithm is None:
            return None
        if terms.algorithm in state.config.host_algorithms:
            return _algorithmic_terms_refusal(terms)
        return (
            f"The order asks to be worked by {terms.algorithm!r}, which whoever runs this session "
            "has not said that they work orders by (ExecutionPipelineConfig.host_algorithms)."
        )
    if terms.algorithm is not None and not routing.works(terms.algorithm):
        return (
            f"The order asks to be worked by {terms.algorithm!r}, and the run has no execution "
            "plan to say how: give its driver one (ExecutionPlan)."
        )
    if routing.works(terms.algorithm):
        unworkable = _algorithmic_terms_refusal(terms)
        if unworkable is not None:
            return unworkable
    if _needs_session_close(terms):
        _, refusal = _day_order_close(state, request.asset_id, instant)
        if refusal is not None:
            return refusal
    if terms.is_auction and not _has_session_bars(state.market, request.asset_id):
        return (
            f"An auction order fills at a daily bar's open or close, and this run has published "
            f"no daily bar for {request.asset_id}."
        )
    return None


def _algorithmic_terms_refusal(terms: OrderTerms) -> str | None:
    """Why an execution algorithm cannot work a parent on these terms, or ``None``.

    An algorithm's children are market or limit orders
    (:class:`~alphalab.execution.algorithms.AlgorithmTerms`), sent over a window:
    a stop has no trigger to slice, an auction is one price at one instant, and an
    immediate order ends at its first attempt, which a window contradicts.
    Refused before an order exists, so nothing is held and nothing is filled
    whole in its place. Nor can it work one of a set of alternatives: each would be
    sliced over its own window, and what one's children filled not taken from what the
    other's had released (ADR-0099).
    """

    if terms.one_of is not None:
        return (
            f"An execution plan works each order in children of its own, and an alternative "
            f"gives way whole: {terms.one_of!r} names a set of orders the run itself must work."
        )

    if terms.order_type not in (OrderType.MARKET, OrderType.LIMIT):
        return (
            f"An execution algorithm works MARKET or LIMIT parents in children, not "
            f"{terms.order_type}; the order was not placed."
        )
    if terms.is_auction or terms.is_immediate:
        return (
            f"An execution algorithm works a parent over a window, and a "
            f"{terms.time_in_force} order is one attempt; the order was not placed."
        )
    return None
