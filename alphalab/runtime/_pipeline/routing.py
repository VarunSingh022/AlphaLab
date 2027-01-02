"""Routing a step's requests: allocation, the checks before the OMS, and the step's
result.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from functools import partial
from types import MappingProxyType
from typing import Final, NamedTuple

from alphalab.allocation.alternatives import Alternative, SetOfAlternatives
from alphalab.allocation.engine import AllocationEngine, DeclinedIntent
from alphalab.allocation.events import StrategiesCrossed
from alphalab.allocation.sizing import SizingModel
from alphalab.allocation.state import AllocationState
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, unpinned
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after
from alphalab.common.order_terms import OrderTerms
from alphalab.common.persistent_map import PersistentMap, keep, kept_since
from alphalab.conventions.lot import LotSpecification
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.feedback import OrderNews
from alphalab.execution.policy import FillPolicy, LatencyPricing
from alphalab.execution.queue import QueueBook
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.market.events import MarketEvent
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.portfolio.valuation import PortfolioValuation
from alphalab.risk.decision import RiskDecision
from alphalab.runtime._pipeline.alternatives import _alternatives_working, _set_asked
from alphalab.runtime._pipeline.cash import _currency_cash_refusal
from alphalab.runtime._pipeline.common import (
    _HELD_TIMINGS,
    _NO_LOTS,
    _NO_MINIMUMS,
    _NO_MULTIPLIERS,
    _asked_by,
    _Routed,
)
from alphalab.runtime._pipeline.displayed import _book_for, _held_from
from alphalab.runtime._pipeline.economics import _economics_of, _working_shares
from alphalab.runtime._pipeline.instruments import _currency_of, _fund_record, _fx_record
from alphalab.runtime._pipeline.lifecycle import _await_dealing
from alphalab.runtime._pipeline.margin import (
    _band_terms,
    _borrow_refusal,
    _increases,
    _initial_margin_refusal,
    _margin_standing,
    _Standing,
    _tick_refusal,
)
from alphalab.runtime._pipeline.model import (
    ExecutionPipelineConfig,
    ExecutionPipelineResult,
    ExecutionPipelineState,
    ExecutionRouting,
    MarginPosition,
    SettlementRefusal,
)
from alphalab.runtime._pipeline.records import (
    _about,
    _analytics_snapshot,
    _own_market,
    _settlement_refusal,
    _undelivered_refusal,
)
from alphalab.runtime._pipeline.reports import _accepted, _record_venue, _venue_for
from alphalab.runtime._pipeline.resale import _most_saleable, _resale_refusal
from alphalab.runtime._pipeline.resized import _filled_by, _gave_way, _signed, _yielded
from alphalab.runtime._pipeline.risk_checks import (
    _committed_positions,
    _record_unpriced,
    _retire_dropped_request,
    _risk_decision,
)
from alphalab.runtime._pipeline.settlement import _forward_refusal, _terms_refusal
from alphalab.runtime._pipeline.strategy_results import _with_what_changed_hands
from alphalab.runtime._pipeline.venue_rules import _short_sale_refusal
from alphalab.runtime._pipeline.venues import _await_latency
from alphalab.runtime._pipeline.working import _work_order
from alphalab.strategy.events import Intent

#: The empty budget-price map a single-currency pipeline passes. A module-level
#: constant so the per-event path allocates nothing for it.
_NO_BUDGET_PRICES: Mapping[str, Decimal] = MappingProxyType({})

#: :meth:`~alphalab.allocation.engine.AllocationEngine.allocate` for an empty batch,
#: without the accounting context's switch: it records that it started and does no
#: arithmetic (v4.4, FUT-054).
_allocate_nothing = unpinned(AllocationEngine.allocate)


#: What :func:`_currencies_priced` keeps beside the prices, by name.
_PRICED: Final = "the currencies the prices are in"

#: What works of the sets a batch adds to, when none of its intents names one.
_NO_SETS: Final[Mapping[SetOfAlternatives, tuple[Alternative, ...]]] = MappingProxyType({})


class _Priced(NamedTuple):
    """The currencies the prices of a run configured this way are in."""

    config: ExecutionPipelineConfig
    currencies: tuple[str, ...]


def _currencies_priced(
    config: ExecutionPipelineConfig,
    registry: InstrumentRegistry,
    market_prices: Mapping[str, Decimal],
) -> tuple[str, ...]:
    """The currencies ``market_prices`` are in, other than the budget's, that the run settles.

    In the order they were first priced in. Kept beside the prices, so an event looks
    up the assets priced since the last one asked and not every one the run has priced.

    An instrument in a currency this pipeline cannot settle is not counted. Its
    request is dropped by _settlement_refusal before an order exists, so pricing it
    against the budget is work nobody uses -- and would demand a rate for a pair the
    run has no reason to hold, turning a settlement refusal into a MissingRateError
    that names the wrong problem.
    """

    found: tuple[str, ...] = ()
    priced: Iterable[str] = market_prices
    kept = market_prices if isinstance(market_prices, PersistentMap) else None
    before = None if kept is None else kept_since(kept, _PRICED)
    if before is not None and before[0].config is config:
        found, priced = before[0].currencies, before[1]
    settled = config.settlement_currencies - {config.budget.currency}
    for asset_id in priced:
        currency = _currency_of(registry, asset_id)
        if currency in settled and currency not in found:
            found += (currency,)
    if kept is not None:
        keep(kept, _PRICED, _Priced(config, found))
    return found


def _budget_prices(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    market_prices: Mapping[str, Decimal],
    rates: FxRates,
    as_of: float,
) -> Mapping[str, Decimal]:
    """The price of each asset ``intents`` name, expressed in the capital budget's currency.

    The seam that keeps ``alphalab.allocation`` free of exchange rates. That
    package sizes and nets in arithmetic and has never imported
    ``alphalab.portfolio``; giving it an ``FxRates`` would have ended that --
    measured, it pulled all eighteen portfolio modules into a package that
    previously imported none of them. So the conversion happens here, where the
    registry that names an instrument's currency and the rates that price it
    both already are, and allocation receives numbers.

    **A single-currency pipeline pays nothing.** It returns the empty mapping
    without reading a price, and ``AllocationEngine.allocate`` then falls back to
    ``market_prices`` exactly as it always has -- so the per-event allocation
    path is byte-for-byte what it was.

    A pair no rate covers raises rather than being summed anyway: an order whose
    cost against the budget nobody can state is not an order this pipeline will
    size. That is asked of every currency something has been priced in, whatever
    the batch is for.

    The figure is a price, so it is not rounded to the budget currency's minor unit
    the way money is. Until v4.4 it was, and a target weight in an instrument worth
    two yen was sized a third too large, one worth a third of a cent stopped the
    run, and what an order committed was counted at the rounded price (V44-F39).

    Raises:
        MissingRateError: If an asset trades in a currency the table cannot
            convert into the budget's.
        StaleRateError: If the only rate for such a pair is too old.
    """

    budget_currency = state.config.budget.currency
    registry = state.config.instruments
    if not state.config.is_multi_currency or registry is None or not budget_currency:
        return _NO_BUDGET_PRICES

    in_force = {
        currency: rates.rate_at(currency, budget_currency, as_of).rate
        for currency in _currencies_priced(state.config, registry, market_prices)
    }
    converted: dict[str, Decimal] = {}
    for intent in intents:
        price = market_prices.get(intent.instrument)
        rate = in_force.get(_currency_of(registry, intent.instrument) or "")
        if price is not None and rate is not None:
            converted[intent.instrument] = ACCOUNTING_CONTEXT.multiply(price, rate)
    return converted


def _route_requests(
    state: ExecutionPipelineState,
    event: MarketEvent,
    intents: tuple[Intent, ...],
    requests: tuple[OrderRequest, ...],
    policy: FillPolicy,
    rates: FxRates = NO_RATES,
    *,
    rest: bool = False,
    at: float | None = None,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Take each request through price, settlement and risk checks to the OMS, and execute it.

    ``rest`` leaves every accepted simulated order working until its asset's next
    event, whatever the run's fill timing: the rule for an order placed from
    feedback, which must not fill in the step that reported the fill it reacts
    to -- a strategy answering each fill with an order would otherwise never
    let a step end. ``at`` is the instant the requests are judged and placed at,
    when it is not ``event``'s own -- a strategy stopped after the last event.
    """

    instant = event.timestamp if at is None else at

    decisions: list[RiskDecision] = []
    orders: list[OMSOrder] = []
    reports: list[ExecutionReport] = []
    fills: list[CoreFill] = []
    trades: list[CoreTrade] = []
    unpriced: list[OrderRequest] = []
    refusals: list[SettlementRefusal] = []
    dropped: list[tuple[OrderRequest, str]] = []
    # What has filled, in this batch, of each set of alternatives, where it moved the
    # position, and by which order: an alternative asked for with it is placed with that
    # much less (ADR-0099).
    spent: dict[SetOfAlternatives, tuple[Decimal, Decimal, OrderId]] = {}
    current = state
    # An intent for an asset the run never priced can end before it is a
    # request: a sizing model that needs a price refuses it (ledger ALC-003), so
    # the loop below never sees it. Its asset is recorded here, once per event
    # as a netted request would be, so the run can still say why it did not
    # trade. Until v3.10 such an intent was sized to zero and left no trace.
    # any() over the intents, in order, stopping at the first unpriced one, without
    # building a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.instrument not in current.market_prices:
            unpriced_intents = True
            break
    else:
        unpriced_intents = False
    if unpriced_intents:
        requested = {request.asset_id for request in requests}
        for asset_id in dict.fromkeys(
            intent.instrument
            for intent in intents
            if intent.instrument not in current.market_prices and intent.instrument not in requested
        ):
            current = _record_unpriced(current, asset_id, instant)

    breached: MarginPosition | _Standing | bool | None = False  # not yet asked
    shown_in = _about(event) if requests else None
    routing = state.config.routing
    simulated = routing is ExecutionRouting.SIMULATED
    for request in requests:
        if routing is ExecutionRouting.NAMED:
            simulated = request.terms.algorithm is None
        # An order that would increase a position while the account is below
        # its maintenance margin is refused: only reductions trade while a
        # margin call is open (FUT-017). Asked once, and only when one would.
        # Margin, an initial margin and a borrow are an instrument's declarations:
        # a run that declares no instruments refuses no growth, and is not asked
        # whether this order grows a position (v4.3, WS-15, TD-142).
        if current.config.instruments is not None and _increases(current, request, instant):
            if breached is False:
                standing = _margin_standing(current, rates, instant)
                below = standing is not None and standing.equity < standing.maintenance
                breached = standing if below else None
            if isinstance(breached, MarginPosition | _Standing):
                dropped.append(
                    (
                        request,
                        f"The account is below its maintenance margin -- equity "
                        f"{breached.equity} against {breached.maintenance} -- and only an "
                        "order reducing a position trades until the call is met.",
                    )
                )
                current = _retire_dropped_request(current, request.order_id, instant)
                continue
            # An order growing a margined position must leave the account's
            # equity at or above its initial requirement, counting what is
            # already working (FUT-017).
            short_of_margin = _initial_margin_refusal(current, request, rates, instant)
            if short_of_margin is not None:
                dropped.append((request, short_of_margin))
                current = _retire_dropped_request(current, request.order_id, instant)
                continue
            # A short is sold only against borrow a lender offers (FUT-018).
            unborrowable = _borrow_refusal(current, request, instant)
            if unborrowable is not None:
                dropped.append((request, unborrowable))
                current = _retire_dropped_request(current, request.order_id, instant)
                continue
        # A venue's band, at placement (FUT-020): a limit priced beyond it is
        # refused or capped, as the band declares.
        beyond, request = _band_terms(current, request, instant)
        if beyond is not None:
            dropped.append((request, beyond))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # The venue's price grid: a limit or stop between its ticks is refused,
        # as the venue would refuse it.
        off_grid = _tick_refusal(current, request)
        if off_grid is not None:
            dropped.append((request, off_grid))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # An order cannot be priced, executed or valued without a market price
        # for its asset -- allocation prices unknown assets at 0.00. Drop the
        # request here, deterministically and before it reaches the OMS, rather
        # than submitting an order the execution leg cannot price.
        if request.asset_id not in current.market_prices:
            unpriced.append(request)
            dropped.append(
                (request, f"No market price for {request.asset_id}; the order was not placed.")
            )
            current = _record_unpriced(current, request.asset_id, instant)
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # Seam 1 of ADR-0028, and deliberately *after* the price check: an
        # instrument that is both foreign and unpriced is still reported as
        # unpriced, because the run genuinely never priced it and the
        # classification that was already there is not reinterpreted.
        #
        # Dropped rather than raised. The pipeline is about to create this
        # order and may equally decline to, and this is the point where
        # _retire_dropped_request already frees both allocation ledgers -- so
        # no reservation leaks and no contribution is orphaned. Raising would
        # kill a live session over one misconfigured instrument. The venue
        # side, where the fill has already happened and cannot be declined,
        # raises instead: see _require_settlement_currency.
        refusal = _settlement_refusal(current, request.asset_id, instant)
        if refusal is not None:
            refusals.append(refusal)
            dropped.append((request, refusal.detail))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # A book settling several currencies pays each fill from the cash of its
        # own: a purchase that cash cannot pay is refused here, not at the fill
        # (ACC-017; buying power is the base currency's sum of them all).
        unpayable = _currency_cash_refusal(current, request, rates, instant)
        if unpayable is not None:
            dropped.append((request, unpayable))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # Units an exchange has not yet delivered are not sold (FUT-037).
        undelivered = _undelivered_refusal(current, request, instant)
        if undelivered is not None:
            dropped.append((request, undelivered))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # A short sale is offered where its venue's price test lets it be (ADR-0105).
        underpriced = _short_sale_refusal(current, event, request, instant)
        if underpriced is not None:
            dropped.append((request, underpriced))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # Units bought too recently are not sold, where the venue says so (ADR-0105).
        too_soon = _resale_refusal(current, request, instant)
        if too_soon is not None:
            dropped.append((request, too_soon))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        unworkable = _terms_refusal(current, request, instant)
        if unworkable is None and current.config.account.forwards is not None:
            # A forward this account must value before it settles, and could not (ADR-0084).
            unworkable = _forward_refusal(current, request.asset_id, instant, rates)
        if unworkable is not None:
            dropped.append((request, unworkable))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        venue = _venue_for(current, request, event, instant) if current.config.venues else None
        if isinstance(venue, str):
            # No declared venue routes it: refused, never filled by a model
            # nobody chose (ADR-0061).
            dropped.append((request, venue))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        risk, decision = _risk_decision(current, request, instant, rates)
        decisions.append(decision)
        if not decision.approved:
            # Allocation reserved this request's notional when it sized it.
            # Risk refused it, so it will never reach the OMS and never
            # execute: the capital it holds is freed here, at the point its
            # lifecycle ends, and exactly once.
            current = evolve(current, risk=risk)
            dropped.append((request, decision.reason))
            current = _retire_dropped_request(current, request.order_id, instant)
            continue
        # The judgement's risk state and the accepted order's OMS in one state:
        # acceptance reads the configuration and the OMS, never the risk state
        # (v4.3, WS-15, TD-145).
        oms, order = _accepted(current, request, instant)
        current = evolve(current, risk=risk, oms=oms)
        if venue is not None:
            current, order = _record_venue(current, order, venue, instant)
        of = None if request.terms.one_of is None else _set_asked(request)
        if of is not None and of in spent:
            current, order = _yielded(current, order, *spent[of], instant)
            if order.is_closed:
                orders.append(order)
                continue
        if simulated and _fund_record(current, order.asset_id) is not None:
            # An open-ended fund deals at its NAV: held until its dealing day's
            # close, it fills at the fund's first price after (ADR-0076).
            current, dealt = _await_dealing(current, order, instant)
            orders.append(dealt)
            continue
        if simulated and current.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT:
            current, held = _await_latency(current, order, instant, event.timestamp)
            if held is not None:
                # Kept from the market until its latency has passed: its first
                # turn is its asset's first event at or after then (ADR-0060). The
                # step records the order as it was sent, and the state what it is to
                # do where it arrives (V44-F58).
                orders.append(held)
                current, _ = _held_from(current, held, event)
                continue
        if not simulated:
            # The order is now working and belongs to whoever routes it -- the
            # venue, or the execution algorithm working it in children. No fill
            # is invented, the order is not closed out, and its reservation
            # stays held -- the capital is still committed.
            orders.append(order)
            continue
        if rest or current.config.fill_timing in _HELD_TIMINGS:
            # Working until its asset's next event, which fills it there -- not
            # at the price the strategy decided on (EXE-001), and not in the step
            # whose feedback placed it (EXE-005). Its reservation stays held
            # until then.
            orders.append(order)
            current, _ = _held_from(current, order, event)
            continue
        asked, book = policy, None
        if current.execution.walked is not None:
            # Its own instrument's book, as the orders before it left it (ADR-0086).
            asked, book = _book_for(current, event, order.asset_id, policy)
        current, new_reports, new_fills, new_trades = _work_order(
            current,
            order,
            # Most orders are placed on their own instrument's event, which is its market.
            event if shown_in == order.asset_id else _own_market(current, event, order.asset_id),
            asked,
            rates,
            arriving=True,
            book=book,
        )
        orders.append(order)
        reports.extend(new_reports)
        fills.extend(new_fills)
        trades.extend(new_trades)
        if of is not None and new_reports:
            current, gave = _gave_way(current, order, new_reports, instant)
            orders.extend(gave)
            nothing, filled = Decimal("0"), _filled_by(new_reports)
            taken, moved, _ = spent.get(of, (nothing, nothing, order.order_id))
            taken = ACCOUNTING_CONTEXT.add(taken, filled)
            moved = ACCOUNTING_CONTEXT.add(moved, _signed(order, filled))
            spent[of] = taken, moved, order.order_id

    return current, _Routed(
        tuple(decisions),
        tuple(orders),
        tuple(reports),
        tuple(fills),
        tuple(trades),
        tuple(unpriced),
        tuple(refusals),
        tuple(dropped),
    )


def _step_result(
    state: ExecutionPipelineState,
    event: MarketEvent,
    intents: tuple[Intent, ...],
    requests: tuple[OrderRequest, ...],
    routed: _Routed,
    rates: FxRates,
    queue: QueueBook | None = None,
) -> ExecutionPipelineResult:
    """Close the step: value the book once, record the snapshot, and report."""

    # Valued once: the analytics snapshot and the result's valuation are the
    # same figures of the same book. Until v3.10 each was computed separately.
    current = state
    valuation = PortfolioValuation.snapshot(
        current.portfolio, event.timestamp, current.config.currency, rates
    )
    # The step boundary, and the only place the position is refreshed for an
    # event: every environment reaches here through process_record,
    # process_market_event or process_quote, and none of them refreshes it
    # earlier -- a position read halfway through a step would describe neither
    # the state before it nor the state after.
    current = evolve(
        current,
        portfolio_snapshots=current.portfolio_snapshots.append(
            _analytics_snapshot(valuation, event.timestamp)
        ),
        id_position=id_position_after(current.id_position),
    )

    return ExecutionPipelineResult(
        current,
        event,
        intents,
        requests,
        routed.decisions,
        routed.orders,
        routed.reports,
        routed.fills,
        routed.trades,
        routed.unpriced,
        valuation,
        routed.refusals,
        queue,
    )


def _allocate(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    market_prices: Mapping[str, Decimal],
    rates: FxRates,
    timestamp: float,
    sizing_model: SizingModel | None = None,
    *,
    loose: Collection[str] = (),
    divides: bool = True,
) -> tuple[AllocationState, tuple[OrderRequest, ...], tuple[OrderNews, ...]]:
    """Allocate intents with everything allocation reads and cannot see for itself.

    The one call every allocation on the path makes -- a market event's, a
    timer's, a stop's and the feedback round's -- so each hands allocation the
    same facts: prices in the budget's currency, the committed positions long-only
    judges, each target strategy's working share (FEA-001), and each asset's lot
    grid and minimum notional from its declared economics (ACC-005).

    ``loose`` names the assets whose intents are several strategies' parts of one trade
    the account is made to make, where a part is no order by itself. Together they are
    one: whole lots, whole units and no less than the smallest order. So none of those is
    asked of each, which would round every part to nothing (V44-F54).

    An order for more than its venue takes in one is divided, unless it has to be one:
    ``divides`` is ``False`` for a package's legs and for what replaces a working order
    (v4.5, ADR-0130).

    With the requests comes what was declined, for whoever asked to be told (ADR-0098), and
    what strategies took of each other, where that is all there was to do (ADR-0133).
    """

    constraints = state.config.allocation_constraints
    if not intents:
        # An empty batch is sized and netted against nothing: allocation records
        # that it started and returns before reading positions, working shares
        # or any asset's grid, each of which an empty batch leaves empty (v4.3,
        # WS-15). The budget's prices are still read: converting them is what
        # can refuse, in a multi-currency run, and a refusal is not skipped.
        # It computes nothing either, so it needs no context of its own.
        allocation, requests = _allocate_nothing(
            state.allocation,
            intents,
            market_prices,
            state.config.sizing_model if sizing_model is None else sizing_model,
            constraints,
            timestamp,
            _budget_prices(state, intents, market_prices, rates, timestamp),
        )
        return allocation, requests, ()
    lots, minimums, multipliers = _instrument_grid(state, intents)
    if loose:
        lots = {asset_id: lot for asset_id, lot in lots.items() if asset_id not in loose}
        minimums = {asset_id: each for asset_id, each in minimums.items() if asset_id not in loose}
        constraints = replace(constraints, enforce_integer_quantities=False)
    declined: list[DeclinedIntent] = []
    crossed: list[StrategiesCrossed] = []
    for intent in intents:
        if intent.terms.one_of is not None:
            names_a_set = True
            break
    else:
        names_a_set = False
    allocation, requests = AllocationEngine.allocate(
        state.allocation,
        intents,
        market_prices,
        state.config.sizing_model if sizing_model is None else sizing_model,
        constraints,
        timestamp,
        _budget_prices(state, intents, market_prices, rates, timestamp),
        positions=_committed_positions(state, intents),
        working=_working_shares(state, intents),
        lots=lots,
        minimum_notionals=minimums,
        multipliers=multipliers,
        declined=declined,
        alternatives=_alternatives_working(state, intents) if names_a_set else _NO_SETS,
        saleable=_most_saleable(state, {intent.instrument for intent in intents}, timestamp),
        unplaceable=partial(_settled_elsewhere, state),
        exchanged=partial(_pays_a_currency, state),
        worked=partial(_worked_by_a_plan, state),
        divides=divides,
        crossed=crossed,
    )
    if not declined and not crossed:
        return allocation, requests, ()
    allocation = _with_what_changed_hands(state, allocation, crossed)
    told = (
        *_crossings(crossed),
        *(
            OrderNews(
                each.refusal_id, _asked_by(*each.strategy_ids, tags=each.tags),
                reason=each.reason, refused=each.asset_id,
            )
            for each in declined
        ),
    )  # fmt: skip
    return allocation, requests, told


def _crossings(crossed: Iterable[StrategiesCrossed]) -> tuple[OrderNews, ...]:
    """What strategies took of each other, for each to be told (ADR-0133)."""

    return tuple(
        OrderNews(each.event_id, each.contributions, crossed=(each.asset_id, each.price))
        for each in crossed
    )


def _worked_by_a_plan(state: ExecutionPipelineState, terms: OrderTerms) -> bool:
    """Whether an order of ``terms`` is a parent the run's execution plan divides itself."""

    return state.config.routing.works(terms.algorithm)


def _settled_elsewhere(state: ExecutionPipelineState, asset_id: str) -> bool:
    """Whether ``asset_id`` trades in a currency this run does not settle.

    :func:`_settlement_refusal` drops its order for that, with the reason. Until v4.5 its
    price was counted against the budget first, as if it were the budget's currency.
    """

    registry = state.config.instruments
    currency = None if registry is None else _currency_of(registry, asset_id)
    return currency is not None and currency not in state.config.settlement_currencies


def _pays_a_currency(state: ExecutionPipelineState, asset_id: str) -> bool:
    """Whether a sale of ``asset_id`` is a currency paid out of the account's own cash.

    A deal for both currencies, spot or forward, is: :func:`_currency_cash_refusal` refuses one
    the account has not the money for by its value date. One whose line lets the base be owed,
    and a non-deliverable, pay nothing they sell, and a sale of one is a short like any other.
    """

    record = _fx_record(state, asset_id)
    if record is None:
        return False
    assert isinstance(record.terms, FxTerms)  # the registry's fx_pairs says so
    terms = record.terms
    return terms.kind is not FxKind.NDF and terms.line_in(terms.base) is None


def _instrument_grid(
    state: ExecutionPipelineState, intents: tuple[Intent, ...]
) -> tuple[Mapping[str, LotSpecification], Mapping[str, Decimal], Mapping[str, Decimal]]:
    """The lot grid, minimum notional and multiplier each intent's asset declares.

    Only what is declared, and only for multipliers other than one: a run that
    declares nothing gets three empty mappings and allocation does exactly what
    it did before v3.11.
    """

    if state.config.instruments is None or not intents:
        return _NO_LOTS, _NO_MINIMUMS, _NO_MULTIPLIERS
    lots: dict[str, LotSpecification] = {}
    minimums: dict[str, Decimal] = {}
    multipliers: dict[str, Decimal] = {}
    for asset_id in {intent.instrument for intent in intents}:
        economics = _economics_of(state, asset_id)
        if economics is None:
            continue
        if economics.lot is not None:
            lots[asset_id] = economics.lot
        if economics.minimum_notional is not None:
            minimums[asset_id] = economics.minimum_notional
        if economics.value is not None:
            # A contract whose value is no multiple of its price: what the price is
            # multiplied by here to give its size (v4.5).
            price = state.market_prices.get(asset_id)
            if price:
                multipliers[asset_id] = economics.multiple_at(price)
        elif economics.multiplier != 1:
            multipliers[asset_id] = economics.multiplier
    return lots, minimums, multipliers
