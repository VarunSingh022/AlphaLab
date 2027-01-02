"""Submission, execution and the reports applied to the OMS and the book.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Final
from uuid import UUID

from alphalab.allocation.alternatives import _ONE_OF
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.state import AllocationState
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context, unpinned
from alphalab.common.evolve import evolve
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.enums import Side as CoreSide
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.engine import ExecutionEngine
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.policy import FillDecision
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.terms import FxTerms
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import _ALGORITHM
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.state import OMSState
from alphalab.oms.status import OrderStatus
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.runtime._pipeline.alternatives import _ONE_OF_BY, _set_asked
from alphalab.runtime._pipeline.calendars import _settles_at
from alphalab.runtime._pipeline.cash import _purchase_cost, _spends_owed_cash
from alphalab.runtime._pipeline.common import _NO_LATENCY, _VENUE_ASKED, BUY_IN
from alphalab.runtime._pipeline.displayed import _shown_book
from alphalab.runtime._pipeline.economics import _economics_of, _sized
from alphalab.runtime._pipeline.instruments import _fx_record, _opened_at, _sector_for
from alphalab.runtime._pipeline.margin import _borrows_for, _buy_in_charges
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.payments import _purchased_on_margin
from alphalab.runtime._pipeline.records import _own_market, _trade_record
from alphalab.runtime._pipeline.risk_checks import _release_if_terminal, _released_allocation
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime._pipeline.settlement import _book_fx_deal
from alphalab.runtime._pipeline.shared import _and_taken
from alphalab.runtime._pipeline.strategy_results import _with_what_it_traded
from alphalab.runtime._pipeline.values import (
    _available_quantity,
    _available_quote,
    _in_budget_currency,
    _settlement_currency_for,
    _traded_currency,
)
from alphalab.runtime._pipeline.venues import (
    _VENUE,
    _VENUE_AT,
    _VENUE_BY,
    _day_order_close,
    _listing_exchange,
    _needs_session_close,
    _simulator_for,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_adapters import canonical_execution_from_report

#: Zero, one value rather than a literal parsed on every order (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


def _submit_and_accept_order(
    state: ExecutionPipelineState, request: OrderRequest, timestamp: float
) -> tuple[ExecutionPipelineState, OMSOrder]:
    oms, accepted = _accepted(state, request, timestamp)
    return evolve(state, oms=oms), accepted


def _accepted(
    state: ExecutionPipelineState, request: OrderRequest, timestamp: float
) -> tuple[OMSState, OMSOrder]:
    """The OMS with ``request`` submitted and accepted, and the accepted order.

    What :func:`_submit_and_accept_order` takes into the pipeline's state, for a
    caller that takes it in with another change (v4.3, WS-15, TD-145). Reads
    the configuration and the OMS, and nothing else of the state.
    """

    expire_at, asked = request.terms.expire_at, None
    if state.config.routing is ExecutionRouting.EXTERNAL:
        asked = request.terms.venue  # for whoever it is sent to, who is told (ADR-0140)
    elif _needs_session_close(request.terms):
        # _terms_refusal already refused the order when this has no answer.
        expire_at, _ = _day_order_close(state, request.asset_id, timestamp)
    return OMSEngine.submit_and_accept(state.oms, _oms_order(request, expire_at, asked), timestamp)


def _execute_order(
    state: ExecutionPipelineState,
    order: OMSOrder,
    decision: FillDecision,
    event: MarketEvent | None = None,
    *,
    price: Decimal | None = None,
    passive: bool = False,
    stamped_at_event: bool = False,
    available: Decimal | None = None,
) -> tuple[ExecutionPipelineState, tuple[ExecutionReport, ...]]:
    """Simulate the decided fill, priced against what the event actually showed.

    ``event`` is what :func:`_decide_fill` read to size the fill, handed on so
    the cost model prices it against the same observation. ``None`` means the
    caller has no event -- the cost model then sees no quote and no depth, and
    any role needing one refuses rather than inventing it. ``price`` is the
    price the fill starts from when it is not the market's; ``passive`` a
    resting order filled at it (see
    :meth:`~alphalab.execution.simulator.ExecutionSimulator.simulate_fill`).
    ``stamped_at_event`` stamps the fill at the event itself, the latency having
    been spent waiting for it (``POST_LATENCY_EVENT``, ADR-0060). ``available`` is
    the liquidity it met when that is not what the event showed (ADR-0087).
    """

    before = len(state.execution.history)
    simulator = _simulator_for(state, order)
    if passive and order.terms.is_auction:
        simulator = simulator.in_auctions
    if stamped_at_event:
        simulator = replace(simulator, latency_model=_NO_LATENCY)
    instruction = _instruction(order, state)
    quantity = decision.quantity if decision.quantity is not None else order.remaining_quantity
    bid, ask = _available_quote(event) if event is not None else (None, None)
    of_the_event = available is None and event is not None
    if available is None and event is not None:
        available = _available_quantity(event, order.side)
    execution = ExecutionEngine.simulate(
        state.execution,
        simulator,
        instruction,
        quantity,
        instruction.price if price is None else price,
        # The instant it executes: the event's own. For a same-event order that
        # is the instant it was accepted; a next-event order was accepted at the
        # event before.
        event.timestamp if event is not None else order.updated_at,
        decision.status,
        bid=bid,
        ask=ask,
        available_liquidity=available,
        passive=passive,
    )
    reports = execution.history[before:]
    if of_the_event and execution.taken is not None:
        execution = _and_taken(execution, order.asset_id, order.side, reports)
    return evolve(state, execution=execution), reports


def _apply_reports(
    state: ExecutionPipelineState,
    order: OMSOrder,
    reports: tuple[ExecutionReport, ...],
    rates: FxRates = NO_RATES,
    *,
    reported: bool = False,
) -> tuple[ExecutionPipelineState, tuple[CoreFill, ...], tuple[CoreTrade, ...]]:
    """``order``'s ``reports`` booked: in the OMS, the portfolio, the allocation and the record.

    ``reported`` says a venue reported them, and no model of this run's filled them: they
    happened, so what they cost is owed whatever the cash (V44-F59).
    """

    current = state
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    # The allocation the last report left, taken into the state with the next
    # report -- whose booking reads it -- or with the fills and trades at the
    # end (v4.3, WS-15, TD-145).
    allocation: AllocationState | None = None

    for report in reports:
        if allocation is not None:
            current = evolve(current, allocation=allocation)
        before = current.oms.orders.find(order.order_id)
        # The OMS the report leaves, taken in with the portfolio it books: the
        # booking reads nothing of the OMS (TD-145).
        oms = _oms_after(current.oms, order.order_id, report)
        fill, trade = _canonical_execution(report, order.side)
        current = _apply_report_to_portfolio(
            current, report, order.side, rates, oms=oms, reported=reported
        )
        if BUY_IN in before.metadata:
            current = _buy_in_charges(current, before, report)
        # Reconcile allocation budgets with executed notional, expressed in the
        # budget's currency like the reservation it consumes. Converting here
        # rather than inside AllocationEngine is what keeps that package free of
        # exchange rates -- see _budget_prices.
        executed_notional = _in_budget_currency(
            current,
            _sized(
                _economics_of(current, report.asset_id), report.fill_quantity, report.fill_price
            ).copy_abs(),
            report.currency,
            rates,
            report.timestamp,
        )
        # Each contributing strategy's own position (FEA-001), read while the
        # order's contributions are still on the ledger -- and, for a ceilinged
        # strategy, what its share deployed (OFE-003).
        signed = report.fill_quantity if order.side is OMSSide.BUY else -report.fill_quantity
        # The fill recorded, then the execution applied to what that recorded: one
        # state built rather than two (v4.3, WS-15).
        allocation = _fill_allocated(
            current.allocation,
            report.order_id,
            report.asset_id,
            signed,
            executed_notional,
            report.timestamp,
        )
        # If this report took the order terminal, whatever the reference price
        # reserved but the execution price did not consume is capital committed
        # to nothing. Free it here -- see _release_if_terminal -- in the same
        # pipeline state as the fill's allocation (v4.3, WS-15, TD-142).
        released = _released_allocation(current.oms, allocation, order.order_id, report.timestamp)
        if released is not None:
            allocation = released
        fills.append(fill)
        trades.append(trade)

    if allocation is None:
        applied = evolve(
            current, fills=current.fills.extend(fills), trades=current.trades.extend(trades)
        )
    else:
        applied = evolve(
            current,
            allocation=allocation,
            fills=current.fills.extend(fills),
            trades=current.trades.extend(trades),
        )
    return applied, tuple(fills), tuple(trades)


_record_fill = unpinned(AllocationEngine.record_fill)
_apply_execution = unpinned(AllocationEngine.apply_execution)


@in_accounting_context
def _fill_allocated(
    allocation: AllocationState,
    order_id: str,
    asset_id: str,
    signed: Decimal,
    executed_notional: Decimal,
    timestamp: float,
) -> AllocationState:
    """A fill recorded in the allocation ledger and its execution applied, in one context.

    :meth:`~alphalab.allocation.engine.AllocationEngine.record_fill` and then
    :meth:`~alphalab.allocation.engine.AllocationEngine.apply_execution`, each
    in a fresh copy of the accounting context until v4.3: the first changes no
    context, so the second computes the same in the copy the first ran in, and
    one switch serves both (WS-15, TD-138).
    """

    recorded = _record_fill(allocation, order_id, asset_id, signed, executed_notional)
    return _apply_execution(recorded, order_id, executed_notional, timestamp)


def _record_venue_execution(
    state: ExecutionPipelineState, order: OMSOrder, report: ExecutionReport
) -> ExecutionPipelineState:
    """Record a report that did not come from the simulator in the execution state.

    The simulated path records through
    :meth:`~alphalab.execution.engine.ExecutionEngine.execute` and
    :meth:`~alphalab.execution.engine.ExecutionEngine.partial_fill`, which store
    the report by execution id, append it to the history and emit the matching
    lifecycle event. A venue fill goes through the same two functions, so the
    ledger, the history and the event are identical whichever way the fill
    arrived -- the property this seam exists to guarantee, and the one place it
    was not being kept.

    ``remaining_quantity`` on a partial fill is what is left of the instruction
    after it, which is what the simulated path passes: there the instruction is
    sized at ``order.remaining_quantity``, so the venue equivalent is that
    quantity less the fill. This seam takes fills --
    :func:`~alphalab.runtime.broker_routing.execution_report_from_broker`
    produces only ``FULL_FILL`` and ``PARTIAL_FILL`` -- and a partial fill is the
    only one of those that leaves a remainder.
    """

    if report.status is FillStatus.PARTIAL_FILL:
        execution = ExecutionEngine.partial_fill(
            state.execution, report, order.remaining_quantity - report.fill_quantity
        )
    else:
        execution = ExecutionEngine.execute(state.execution, report)
    return evolve(state, execution=execution)


def _oms_after(oms: OMSState, order_id: OrderId, report: ExecutionReport) -> OMSState | None:
    """The OMS ``report`` leaves: its order filled in full or in part; ``None`` if it fills nothing.

    Taken into the pipeline's state as a step of its own until v4.3; now taken
    in with the portfolio the report books (WS-15, TD-145).
    """

    if report.status is FillStatus.FULL_FILL:
        return OMSEngine.fill(
            oms, order_id, report.fill_quantity, report.fill_price, report.timestamp
        )
    if report.status is FillStatus.PARTIAL_FILL:
        return OMSEngine.partial_fill(
            oms, order_id, report.fill_quantity, report.fill_price, report.timestamp
        )
    return None


def _require_settlement_currency(state: ExecutionPipelineState, report: ExecutionReport) -> None:
    """Refuse a report denominated in something this pipeline does not settle.

    Seam 2 of ADR-0028, and the counterpart to :func:`_settlement_refusal`. They
    answer different questions: Seam 1 asks whether this run may *trade* an
    instrument, and needs the registry to answer; this asks whether a report is
    denominated in what the pipeline *settles*, and needs nothing but the
    configuration. Neither subsumes the other -- with only this check a foreign
    instrument would still slip through, because its report carries the
    settlement currency; with only Seam 1 a venue fill would still slip through,
    because it never passes through :func:`_route_requests`. Whether a report
    from outside is in *its instrument's* currency, among several this run
    settles, is :func:`_require_traded_currency`'s question.

    **This raises where Seam 1 drops**, and the asymmetry is the one
    :func:`_close_unfilled_order` and :func:`_terminate_order` already draw. The
    pipeline decides what the simulator does and may decline to create an order;
    a venue *reports* what already happened, and a fill that has occurred cannot
    be declined. Its only honest answers are to book it -- making the book mixed,
    which the next valuation refuses anyway -- or to refuse and say so. Every
    state here is immutable, so a caller that is refused still holds exactly the
    state it passed in.

    The simulated path cannot reach this refusal. :func:`_instruction` builds
    every ``OrderInstruction`` with ``state.config.currency`` and
    :meth:`~alphalab.execution.simulator.ExecutionSimulator.simulate_fill` copies
    it onto the report, so the two are the same string by construction. Here it
    costs one comparison per fill and functions as a structural invariant. The
    live path is where it does work: ``RoutingConfig.currency`` is a fifth
    currency site that ADR-0019 did not name and nothing checked, and a venue
    fill stamped with a mismatched one used to be booked silently.

    Raises:
        RuntimeValidationError: If the report is denominated in a currency this
            pipeline does not settle in. Deliberately the same class
            :func:`_require_one_account_currency` raises: one category of fault
            -- a call into the pipeline naming two currencies where it settles
            one -- gets one name.
    """

    config = state.config
    if report.currency == config.currency or report.currency in config.also_settles:
        # One of config.settlement_currencies, asked without building the set (v4.4, FUT-054).
        return

    settles = ", ".join(repr(each) for each in sorted(config.settlement_currencies))
    raise RuntimeValidationError(
        f"Execution report {report.execution_id} for asset {report.asset_id} is "
        f"denominated in {report.currency!r}, and this pipeline settles in "
        f"{settles}. Applying it would book a position and move cash in "
        f"{report.currency!r}, leaving a book holding a currency no valuation of it "
        "could express -- the next portfolio snapshot would raise. Nothing has been "
        "applied and the state you passed in is unchanged. A venue fill reaches this "
        "path through RoutingConfig.currency, which is the pipeline's settlement "
        "currency only if it is set to it. Add "
        f"{report.currency!r} to ExecutionPipelineConfig.also_settles if this "
        "pipeline is meant to settle it."
    )


def _require_traded_currency(state: ExecutionPipelineState, report: ExecutionReport) -> None:
    """Refuse a report from outside in another currency than its instrument trades in (V44-F44).

    Asked of a run that settles several currencies, where
    :func:`_require_settlement_currency` lets any of them through: a price in
    euros under a report in dollars would be held, and paid for, as dollars. The
    simulator's reports are in the instrument's own by construction
    (:func:`_settlement_currency_for`), and
    :func:`~alphalab.runtime.broker_routing.apply_broker_execution` puts a
    venue's fill in it; this is the refusal for a report a caller builds.

    Raises:
        RuntimeValidationError: If the run's registry says the asset trades in
            another currency this run settles than the report is denominated in.
    """

    if not state.config.also_settles:
        return
    traded_in = _traded_currency(state, report.asset_id)
    if traded_in is None or traded_in == report.currency:
        return
    raise RuntimeValidationError(
        f"Execution report {report.execution_id} for asset {report.asset_id} is "
        f"denominated in {report.currency!r}, and the run's registry says the instrument "
        f"trades in {traded_in!r}. Applying it would hold the position, and pay for it, in "
        f"{report.currency!r} at a price stated in {traded_in!r}. Nothing has been applied and "
        f"the state you passed in is unchanged. Denominate the report in {traded_in!r}, as "
        "apply_broker_execution does with a venue's fill."
    )


def _apply_report_to_portfolio(
    state: ExecutionPipelineState,
    report: ExecutionReport,
    side: OMSSide,
    rates: FxRates = NO_RATES,
    *,
    oms: OMSState | None = None,
    reported: bool = False,
) -> ExecutionPipelineState:
    # Seam 2 of ADR-0028, before anything is read or applied, on the one path a
    # simulated fill and a venue fill both take -- the site ADR-0027 decision 6
    # chose for sector, and for the same parity reason.
    _require_settlement_currency(state, report)
    signed_quantity = report.fill_quantity if side is OMSSide.BUY else -report.fill_quantity
    before = len(state.portfolio.events)
    # Read both *before* the fill is applied. A closing fill removes the
    # position, taking its ``opened_at`` with it, and the contribution ledger is
    # retired once the order goes terminal -- so neither can be recovered after.
    opened_at = _opened_at(state.portfolio, report.asset_id)
    contributions = AllocationEngine.contributions_for(state.allocation, report.order_id)
    # Read here, on the one path both a simulated and a venue fill take, so
    # sector parity across the four environments is structural rather than a
    # convention two call sites have to keep. See ADR-0027 decision 6.
    sector = _sector_for(state, report.asset_id)
    economics = _economics_of(state, report.asset_id)
    fx = _fx_record(state, report.asset_id)
    if fx is not None:
        # ADR-0067: an FX deal books the two currencies it exchanges, and no position.
        assert isinstance(fx.terms, FxTerms)  # the registry's fx_pairs says so
        portfolio = _book_fx_deal(
            state, report, fx, fx.terms, signed_quantity, contributions, rates, reported=reported
        )
    else:
        portfolio = PortfolioEngine.apply_fill(
            state.portfolio,
            report.asset_id,
            signed_quantity,
            report.fill_price,
            report.commission,
            report.timestamp,
            report.currency,
            economics=economics,
            settles_at=_settles_at(state, report.asset_id, report.timestamp),
            financed=reported or (signed_quantity > 0 and _is_financed(state, report, rates)),
        )
    record = _trade_record(
        report, portfolio.events[before:], opened_at, contributions, sector, economics
    )
    if fx is None and state.execution.walked is not None:
        # An order that walks a book pays the worst price last, and a position a fill
        # priced is worth that price until its next mark: what the walk cost would
        # read as profit, in the equity recorded here and in the peak a drawdown is
        # measured from. A run that walks values it at its mark at once (ADR-0086).
        portfolio = PortfolioEngine.mark_changed(
            portfolio, state.market_prices, report.timestamp, report.asset_id
        )
    risk = _sync_risk_from_portfolio(
        state.risk, portfolio, state.config.instruments, rates, as_of=report.timestamp
    )
    trade_records = state.trade_records.append(record)
    if state.allocation.budget.keep_results:
        # What each strategy paid or was paid for its part (ADR-0134).
        state = evolve(
            state,
            allocation=_with_what_it_traded(
                state, report.asset_id, signed_quantity, report.fill_price, report.currency,
                economics, contributions, report.commission,
            ),
        )  # fmt: skip
    if oms is None:
        return evolve(state, portfolio=portfolio, risk=risk, trade_records=trade_records)
    # The OMS the report left, which nothing above read (TD-145).
    return evolve(state, oms=oms, portfolio=portfolio, risk=risk, trade_records=trade_records)


def _is_financed(state: ExecutionPipelineState, report: ExecutionReport, rates: FxRates) -> bool:
    """Whether a purchase is booked as a debit: on margin, on cash owed later, or on what is lent.

    Margin and what it lends are an instrument's declarations, so a run that declares
    none is asked only about cash.
    """

    declared = state.config.instruments is not None
    quantity = report.fill_quantity
    return (
        (declared and _purchased_on_margin(state, report.asset_id, quantity))
        or _spends_owed_cash(state, report, quantity)
        or (declared and _spends_what_is_lent(state, report, quantity, rates))
    )


def _spends_what_is_lent(
    state: ExecutionPipelineState, report: ExecutionReport, quantity: Decimal, rates: FxRates
) -> bool:
    """Whether a purchase is paid with what the account's margined holdings lend (ADR-0097).

    One the gate let through on cash a purchase on margin has spent since. It is booked
    as the debit it leaves, as that one was. A run that declares no margin costs one test.
    """

    registry = state.config.instruments
    if registry is None or not registry.margined or quantity <= 0:
        return False
    economics = _economics_of(state, report.asset_id)
    if economics is not None and not economics.settlement.pays_notional:
        return False
    cost = _purchase_cost(report, quantity, economics)
    return _borrows_for(state, report.currency, cost, rates, report.timestamp)


def _withdraw_partial_remainder(
    state: ExecutionPipelineState,
    order: OMSOrder,
    timestamp: float,
) -> ExecutionPipelineState:
    """Retire what a partial fill left behind, and free the capital it held.

    A partially filled order keeps a positive ``remaining_quantity``, and under
    this pipeline's own rule -- stated in :func:`_close_unfilled_order`, and true
    since the pipeline was written -- that remainder will never be worked again:
    a fresh order is minted per market event and no existing one is revisited.
    Before v2.5 the order simply stayed ``PARTIALLY_FILLED`` forever, holding the
    reservation for a quantity nothing would ever execute.
    ``LiquidityCappedFill`` makes partial fills routine, so that was a slowly
    growing set of orders in a state nothing could leave, and capital held
    against them indefinitely.

    The remainder is therefore cancelled, exactly as a never-filled order is, and
    the ledgers the now-terminal order still holds are retired. Nothing else
    changes: no fill is created or destroyed, so cash, positions, realized and
    unrealized P&L, the equity curve and every analytics figure are the same as
    before. ``Order.cancel``
    preserves ``filled_quantity`` and ``average_fill_price``, so the fill that
    did happen is untouched. See ADR-0014.
    """

    current = state.oms.orders.find(order.order_id)
    if current.status is not OrderStatus.PARTIALLY_FILLED:
        return state

    withdrawn = evolve(state, oms=OMSEngine.cancel(state.oms, order.order_id, timestamp))
    return _release_if_terminal(withdrawn, order.order_id, timestamp)


def _close_unfilled_order(
    oms: OMSState, order: OMSOrder, fill_status: FillStatus, timestamp: float
) -> OMSState:
    """Move an accepted order the venue never filled into a terminal state.

    Each non-trading outcome maps to the lifecycle state that describes it:
    the venue refused the order (REJECTED), it timed out (EXPIRED), or it was
    simply never filled (NO_FILL). The pipeline mints a fresh order per market
    event and never re-works an existing one, so an unfilled order will not be
    worked again and is withdrawn rather than left open.
    """

    if fill_status is FillStatus.EXPIRED:
        return OMSEngine.expire(oms, order.order_id, timestamp)
    if fill_status is FillStatus.NO_FILL:
        return OMSEngine.cancel(oms, order.order_id, timestamp)
    return OMSEngine.reject(oms, order.order_id, "Rejected by execution venue", timestamp)


def _terminate_order(
    oms: OMSState, order: OMSOrder, outcome: OrderStatus, reason: str, timestamp: float
) -> OMSState:
    """Make one working order terminal through the OMS's own transitions.

    The sibling of :func:`_close_unfilled_order`, which answers the same
    question for the simulated path. The two differ only in the vocabulary they
    are asked in -- a ``FillStatus`` there, because the simulator reports what a
    fill did, and an ``OrderStatus`` here, because a venue reports what the order
    became -- and they dispatch to the same three engine calls.
    """

    if outcome is OrderStatus.CANCELLED:
        return OMSEngine.cancel(oms, order.order_id, timestamp)
    if outcome is OrderStatus.EXPIRED:
        return OMSEngine.expire(oms, order.order_id, timestamp)
    return OMSEngine.reject(oms, order.order_id, reason, timestamp)


def _oms_order(
    request: OrderRequest, expire_at: float | None, asked: str | None = None
) -> OMSOrder:
    """The OMS order a request becomes, on the terms it was asked with (EXE-003).

    Until v3.11 every order was built ``MARKET`` here whatever was asked; the
    request had nowhere to say anything else. ``expire_at`` is the terms' own,
    or -- for a simulated day order that stated none -- its session close by the
    declared calendar (EXE-010), so the order records when it will expire. ``asked`` is the
    venue its terms name, of an order a session sends (ADR-0140).
    """

    terms = request.terms
    metadata = {"reference_price": str(request.price)}
    if terms.one_of is not None and (of := _set_asked(request)) is not None:
        # One of a set of alternatives: the set is its strategy's (ADR-0099).
        metadata[_ONE_OF_BY], _, metadata[_ONE_OF] = of
    if terms.algorithm is not None:
        metadata[_ALGORITHM] = terms.algorithm
    if asked is not None:
        metadata[_VENUE_ASKED] = asked
    return OMSOrder(
        OrderId(UUID(request.order_id)),
        request.strategy_id,
        request.asset_id,
        request.side,
        terms.order_type,
        OrderStatus.NEW,
        request.quantity,
        _ZERO,
        request.quantity,
        terms.limit_price,
        terms.stop_price,
        _ZERO,
        request.timestamp,
        request.timestamp,
        metadata,
        terms.time_in_force,
        expire_at,
    )


def _instruction(order: OMSOrder, state: ExecutionPipelineState) -> OrderInstruction:
    currency = _settlement_currency_for(state, order.asset_id)
    economics = _economics_of(state, order.asset_id)
    return OrderInstruction(
        order_text(order.order_id),
        order.strategy_id,
        order.asset_id,
        order.remaining_quantity,
        state.market_prices[order.asset_id],
        order.side,
        # The venue the order was routed to (ADR-0061), or the run's label.
        order.metadata.get(_VENUE, state.config.venue),
        currency,
        # The account's unit for the settlement currency, so a simulated fill's
        # cash costs are rounded where the portfolio will book them.
        state.config.account.currency_units.minor_units(currency),
        # What a unit is worth, and what the order has come to already: what its
        # charges are fractions of, and are taken once on (v4.5).
        economics,
        order.filled_quantity,
        _consideration(order, economics),
    )


def _consideration(order: OMSOrder, economics: InstrumentEconomics | None) -> Decimal:
    """What ``order``'s fills have come to, by their average price; a magnitude (v4.5)."""

    if order.filled_quantity == 0:
        return _ZERO
    average = order.average_fill_price
    unit = average if economics is None else economics.size(average)
    return ACCOUNTING_CONTEXT.abs(ACCOUNTING_CONTEXT.multiply(unit, order.filled_quantity))


def _venue_for(
    state: ExecutionPipelineState, request: OrderRequest, event: MarketEvent | None, instant: float
) -> tuple[str, str] | str | None:
    """Where ``request`` is routed among the declared venues, and how (ADR-0061).

    ``(code, how)``; a sentence when no declared venue routes it; ``None`` when
    the run declares no venues, or routes to a real venue, and nothing is
    routed. The first of: the venue its terms name; the run's router; its
    instrument's listing venue, when declared.
    """

    venues = state.config.venues
    if not venues or state.config.routing is ExecutionRouting.EXTERNAL:
        return None
    named = request.terms.venue
    if named is not None:
        if named in venues:
            return named, "terms"
        return f"The order names venue {named}, and the run declares only {', '.join(venues)}."
    router = state.config.router
    if router is not None:
        price = state.market_prices[request.asset_id]
        # What it will be filled against: its own instrument's market (V44-F24).
        met = None if event is None else _own_market(state, event, request.asset_id)
        bid, ask = (None, None) if met is None else _available_quote(met)
        available = None if met is None else _available_quantity(met, request.side)
        level_price: Decimal | None = None
        book = _shown_book(state, event, request.asset_id)
        if book is not None:
            # What is walked is the same at each venue: they are told apart by what
            # each charges on the best price displayed. While no book stands there is
            # none, and the mark is asked of: the order waits for a book, and pays no
            # configured spread (ADR-0086).
            against = book.against(request.side) if book.stands else ()
            reference = book.reference
            if against and reference is not None:
                price, (bid, ask) = reference, book.best
                level_price, available = against[0].price, against[0].size
            else:
                bid = ask = level_price = price

        def cost_at(code: str) -> Decimal:
            simulator = venues[code].simulator
            context = simulator.context(
                _request_instruction(state, request, code),
                request.quantity,
                price,
                instant,
                bid,
                ask,
                available,
                level_price,
            )
            model = simulator.costs if level_price is None else simulator.book_costs
            return model.in_money(context, model.quote(context))

        return router.choose(tuple(venues), cost_at), "router"
    listing = _listing_exchange(state, request.asset_id)
    if listing is not None and listing in venues:
        return listing, "listing"
    return (
        f"No declared venue routes the order: it names none, the run declares no router, and "
        f"its instrument's listing venue, {listing or 'unregistered'}, is not among "
        f"{', '.join(venues)}."
    )


def _record_venue(
    state: ExecutionPipelineState, order: OMSOrder, venue: tuple[str, str], instant: float
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` with its routing record -- the venue, how it was chosen, when (ADR-0061)."""

    code, how = venue
    entries = {_VENUE: code, _VENUE_BY: how, _VENUE_AT: repr(instant)}
    oms = OMSEngine.annotate(state.oms, order.order_id, entries)
    return evolve(state, oms=oms), oms.orders.find(order.order_id)


def _request_instruction(
    state: ExecutionPipelineState, request: OrderRequest, venue: str
) -> OrderInstruction:
    """``request`` as an instruction to ``venue``, for a router to price (ADR-0061)."""

    currency = _settlement_currency_for(state, request.asset_id)
    return OrderInstruction(
        request.order_id,
        request.strategy_id,
        request.asset_id,
        request.quantity,
        state.market_prices[request.asset_id],
        request.side,
        venue,
        currency,
        minor_units=state.config.account.currency_units.minor_units(currency),
        economics=_economics_of(state, request.asset_id),
    )


def _canonical_execution(report: ExecutionReport, side: CoreSide) -> tuple[CoreFill, CoreTrade]:
    return canonical_execution_from_report(report, side)
