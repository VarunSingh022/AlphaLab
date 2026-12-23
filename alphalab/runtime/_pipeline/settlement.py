"""FX deals booked, and the refusals of an order's terms and of a forward no rate values.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import Decimal

from alphalab.common.order_terms import OrderTerms
from alphalab.core.order_request import OrderRequest
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.oms.status import OrderType
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.calendars import (
    _fx_value_date,
    _ndf_fixes_on,
    _settlement_calendar_refusal,
)
from alphalab.runtime._pipeline.cash import _fx_financed
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.lifecycle import _fund_refusal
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
) -> PortfolioState:
    """An FX fill, booked as the two currencies it exchanges (ADR-0067).

    Seam 2's counterpart for the base currency, beside
    :func:`_require_settlement_currency`'s for the quote: a venue's fill is
    refused rather than booked in a currency this pipeline does not settle.
    """

    refusal = _fx_refusal(state, record)
    if refusal is not None:
        raise RuntimeValidationError(
            f"Execution report {report.execution_id} is not booked: {refusal}"
        )
    value_date, instant = _fx_value_date(state, record, terms, report.timestamp)
    if terms.kind is FxKind.NDF:
        assert terms.fixing is not None  # FxTerms requires an NDF's
        return PortfolioEngine.apply_ndf_deal(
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
        )
    return PortfolioEngine.apply_fx_deal(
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
        financed=_fx_financed(state, terms, report, signed_quantity, instant),
        forward=terms.kind is FxKind.FORWARD,
    )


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
    if state.config.routing is ExecutionRouting.EXTERNAL:
        return None
    if state.config.routing is ExecutionRouting.ALGORITHMIC:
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
    whole in its place.
    """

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
