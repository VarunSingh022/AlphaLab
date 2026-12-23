"""Pre-trade risk: unpriced assets, committed exposure, bucket limits and
reservations.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.state import AllocationState
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.core.enums import Side as CoreSide
from alphalab.core.order_request import OrderRequest
from alphalab.execution.policy import LatencyPricing
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.state import OMSState
from alphalab.portfolio.book import BookGroups, BookMarketValues
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.risk.decision import RiskDecision
from alphalab.risk.engine import RiskEngine
from alphalab.risk.projection import NO_WORKING_ORDERS, BucketExposure, WorkingExposure
from alphalab.risk.state import RiskState
from alphalab.runtime._pipeline.cash import _purchased_on_margin
from alphalab.runtime._pipeline.common import _HELD_TIMINGS
from alphalab.runtime._pipeline.economics import _economics_of, _unit_value
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.margin import _buying_power_charge, _projected_margin
from alphalab.runtime._pipeline.model import (
    ExecutionPipelineConfig,
    ExecutionPipelineState,
    ExecutionRouting,
    UnpricedAsset,
    UnpricedReason,
)
from alphalab.runtime._pipeline.values import _EXACT_SUM, _committed_value, _price_in_base
from alphalab.strategy.events import Intent

#: The position of an asset not held, one value rather than a literal parsed on every
#: request (v4.4, FUT-054).
_ZERO: Final = Decimal("0")


def _classify_unpriced(state: ExecutionPipelineState, asset_id: str) -> tuple[UnpricedReason, str]:
    """What this run can honestly say about an asset it never priced.

    Without a registry the run knows one thing: it saw no price. It says that
    and stops, rather than reporting an absence it did not check.

    With one it can separate the two cases that matter, because they call for
    opposite fixes: an identifier naming nothing is a registry or strategy
    problem, while a registered instrument the run never priced is a data-window
    one. The registry is consulted through
    :meth:`~alphalab.instrument.registry.InstrumentRegistry.record_for` and
    nothing else -- one keyed lookup, on a path a healthy run never takes.
    """

    registry = state.config.instruments
    if registry is None:
        return (
            UnpricedReason.NO_PRICE_OBSERVED,
            f"No market price was observed for asset_id {asset_id!r} in this run. "
            "No InstrumentRegistry is configured on the pipeline, so this run cannot "
            "say whether that identifier names a registered instrument.",
        )

    record = registry.record_for(asset_id)
    if record is None:
        return (
            UnpricedReason.NOT_REGISTERED,
            f"asset_id {asset_id!r} is not a registered instrument. A strategy named "
            "an instrument the registry does not hold, so nothing could ever price "
            "it and no order for it can reach a fill. Register the instrument, or "
            "resolve the identifier through the same registry the run's "
            "NormalizationPolicy uses.",
        )
    return (
        UnpricedReason.REGISTERED_BUT_UNPRICED,
        f"asset_id {asset_id!r} is registered as {record.symbol} on {record.exchange} "
        f"in {record.currency}, and this run observed no price for it. The instrument "
        "exists; the market data did not cover it.",
    )


def _committed_positions(
    state: ExecutionPipelineState, intents: tuple[Intent, ...]
) -> Mapping[str, Decimal]:
    """Each intended asset's filled position plus its working orders, signed, in units.

    What long-only allocation is judged against (ledger ALC-001): a sale that
    closes a long passes, and one that would leave a short -- counting sales
    already working -- does not. And, since v3.11, what the budget is judged
    against: an order commits only the exposure it adds to this position, so a
    sale that reduces it commits nothing (ledger ALC-007). Plain numbers, so
    ``alphalab.allocation`` goes on knowing nothing of the portfolio or the
    OMS. Read only for the assets the strategies named, through the OMS's
    per-asset working index rather than every working order (PRF-001).
    """

    committed: dict[str, Decimal] = {}
    if not intents:
        return committed
    oms = state.oms
    for asset_id in {intent.instrument for intent in intents}:
        held = state.portfolio.positions.get(asset_id)
        total = _ZERO if held is None else held.quantity
        for order_id in oms.working_orders_for(asset_id):
            order = oms.orders.find(order_id)
            remaining = order.remaining_quantity
            total = ACCOUNTING_CONTEXT.add(
                total, remaining if order.side is CoreSide.BUY else -remaining
            )
        if held is not None or total != 0:
            committed[asset_id] = total
    return committed


def _record_unpriced(
    state: ExecutionPipelineState, asset_id: str, timestamp: float
) -> ExecutionPipelineState:
    """Record that a request for ``asset_id`` was dropped, or that it happened again.

    The reason is settled once, on the first drop, and never recomputed: the
    registry is immutable configuration, so its answer cannot change during a
    run, and re-deriving it would put work on a path that a misconfigured run
    takes on every event.
    """

    existing = state.unpriced_assets.get(asset_id)
    if existing is None:
        reason, detail = _classify_unpriced(state, asset_id)
        entry = UnpricedAsset(asset_id, reason, detail, timestamp, timestamp, 1)
    else:
        entry = evolve(existing, last_timestamp=timestamp, occurrences=existing.occurrences + 1)
    return evolve(state, unpriced_assets=state.unpriced_assets.set(asset_id, entry))


def _evaluate_risk(
    state: ExecutionPipelineState,
    request: OrderRequest,
    timestamp: float,
    rates: FxRates = NO_RATES,
) -> tuple[ExecutionPipelineState, RiskDecision]:
    """Judge ``request`` on the book it would leave: :func:`_risk_decision`, in the state."""

    risk, decision = _risk_decision(state, request, timestamp, rates)
    return evolve(state, risk=risk), decision


def _risk_decision(
    state: ExecutionPipelineState,
    request: OrderRequest,
    timestamp: float,
    rates: FxRates = NO_RATES,
) -> tuple[RiskState, RiskDecision]:
    """Judge ``request`` on the book it would leave, counting working orders.

    The risk state the judgement leaves and the decision, for a caller that
    takes the state in with another change (v4.3, WS-15, TD-145).

    The gate is given what it needs to project the order (see
    :mod:`alphalab.risk.projection`): the asset's filled position, the order's
    price in the account's base currency -- converted with the rate in force at
    ``timestamp`` and *not* rounded to a minor unit, because it is a price --
    and every asset's working orders, read from the OMS's active orders.
    """

    position = state.portfolio.positions.get(request.asset_id)
    held = position.quantity if position is not None else _ZERO
    # One unit's value, not its price: a notional limit reads a contract on
    # fifty units of an index as fifty times its quote (ACC-005).
    price = _unit_value(
        state,
        request.asset_id,
        _price_in_base(state, request.asset_id, request.price, rates, timestamp),
    ).copy_abs()
    working = _working_exposure(state, rates, timestamp)
    return RiskEngine.evaluate(
        state.risk,
        request,
        timestamp,
        position=held,
        price=price,
        working=working,
        buckets=_bucket_exposures(state, request, price, working),
        charge=_buying_power_charge(
            state, request.asset_id, price, rates, timestamp, request.side is CoreSide.BUY
        ),
        margin=_gate_margin(state, request, rates, timestamp),
        payment=_payment(state, request, price, held, working, rates, timestamp),
    )


def _payment(
    state: ExecutionPipelineState,
    request: OrderRequest,
    unit: Decimal,
    held: Decimal,
    working: Mapping[str, WorkingExposure],
    rates: FxRates,
    at: float,
) -> tuple[Decimal, Decimal] | None:
    """What ``request`` pays in cash when it fills and the cash there is for it (V44-F23).

    Asked of a purchase that needs the cash to be there, and only where it can
    pay more than it is charged: its asset is held short, or an order is working.
    ``None`` otherwise, and of a purchase within the short: a buy-in goes through.

    The cash is buying power less what the purchases already working pay. An
    order that fills at once is ahead of them, so only those that need the cash
    themselves are counted against it.
    """

    active = state.oms.active_orders
    asset_id, quantity = request.asset_id, request.quantity
    if request.side is not CoreSide.BUY or (held >= 0 and not active):
        return None
    if not _pays_cash(state, asset_id) or _financed(state, asset_id, quantity, held):
        return None
    ctx = ACCOUNTING_CONTEXT
    first = _fills_at_once(state, request)
    payable = state.risk.buying_power
    for order_id in active:
        order = state.oms.orders.find(order_id)
        bought = order.asset_id
        if order.side is not CoreSide.BUY or bought not in working or not _pays_cash(state, bought):
            continue
        left, pending = order.remaining_quantity, working[bought]
        if first and _financed(state, bought, left, pending.position):
            continue
        paid = _paid_at(state, bought, pending.price, order.limit_price, rates, at)
        payable = ctx.subtract(payable, ctx.multiply(left, paid))
    paid = _paid_at(state, asset_id, unit, request.terms.limit_price, rates, at)
    return ctx.multiply(quantity, paid), payable


def _pays_cash(state: ExecutionPipelineState, asset_id: str) -> bool:
    """Whether a purchase of ``asset_id`` pays its value in cash when it fills.

    Not one whose gains settle as cash (ACC-005), nor an FX deal, whose own
    currency's cash is read by its own rule (ADR-0067).
    """

    if _fx_record(state, asset_id) is not None:
        return False
    economics = _economics_of(state, asset_id)
    return economics is None or economics.settlement.pays_notional


def _financed(
    state: ExecutionPipelineState, asset_id: str, quantity: Decimal, held: Decimal
) -> bool:
    """Whether buying ``quantity`` is booked whatever the cash: a cover, or on margin.

    A purchase within the short is owed (FUT-017), and one on margin borrowed
    (FUT-018). Any other needs the cash to be there when it fills.
    """

    return quantity <= -held or _purchased_on_margin(state, asset_id, quantity)


def _fills_at_once(state: ExecutionPipelineState, request: OrderRequest) -> bool:
    """Whether ``request`` trades in the step that places it, before any order working."""

    config = state.config
    return (
        config.routing is ExecutionRouting.SIMULATED
        and config.fill_timing not in _HELD_TIMINGS
        and config.latency_pricing is not LatencyPricing.POST_LATENCY_EVENT
        and not request.terms.rests
    )


def _paid_at(
    state: ExecutionPipelineState,
    asset_id: str,
    unit: Decimal,
    limit_price: Decimal | None,
    rates: FxRates,
    at: float,
) -> Decimal:
    """What one unit bought pays: ``unit``, the market's value, or a limit below it.

    A limit above the market is judged at the market, as what an order adds always
    was: the gate does not know whether the order will meet the market or rest.
    """

    if limit_price is None:
        return unit
    limit = _price_in_base(state, asset_id, limit_price, rates, at)
    return min(unit, _unit_value(state, asset_id, limit).copy_abs())


def _gate_margin(
    state: ExecutionPipelineState, request: OrderRequest, rates: FxRates, at: float
) -> tuple[Decimal, Decimal] | None:
    """The risk gate's margin figure, when the account declares a margin model (FUT-019).

    The model's initial requirement and margin equity were the order to fill,
    for an order in an instrument declaring margin terms; ``None`` -- the gate
    reads gross exposure over net asset value, as always -- otherwise, at one
    test for a registry declaring no model.
    """

    registry = state.config.instruments
    if registry is None or registry.margin_model is None:
        return None
    projected = _projected_margin(state, request, rates, at)
    if projected is None:
        return None
    equity, initial = projected
    return initial, equity


def _bucket_exposures(
    state: ExecutionPipelineState,
    request: OrderRequest,
    price: Decimal,
    working: Mapping[str, WorkingExposure],
) -> tuple[BucketExposure, ...]:
    """The bucket the order's instrument is in along each limited dimension (OFE-001).

    A bucket's gross exposure is the sum over its members -- the registry's
    index of every instrument carrying the label -- each at its filled value
    plus what its working orders commit, as the projection values the book. It
    is paid only when a classification limit is declared; a run that declares
    none takes one empty-tuple test.

    v3.12 reads the filled part from the gross the book keeps per bucket (see
    :func:`_grouped_book`) and adds what the assets with working orders commit,
    so an order costs the working orders rather than the bucket: summing the
    bucket made a 10,000-name rebalance under sector limits cost the square of
    the book over the number of sectors. Where the book keeps no such total --
    a mixed-currency book, a restored state not yet re-marked -- the members are
    summed as before, and both give the same figure, written the same way.
    """

    limits = state.risk.active_limits.classification
    if not limits:
        return ()
    instruments = state.config.instruments
    values = state.risk.exposure.asset_exposure
    base = state.portfolio.account.base_currency
    ctx = ACCOUNTING_CONTEXT
    signed = request.quantity if request.side is CoreSide.BUY else -request.quantity
    order_value = ctx.multiply(signed, price)
    buckets: list[BucketExposure] = []
    for dimension in sorted({limit.dimension for limit in limits}):
        label = None if instruments is None else instruments.label_of(request.asset_id, dimension)
        if label is None or instruments is None:
            buckets.append(BucketExposure(dimension, None, Decimal("0"), Decimal("0")))
            continue
        committed = _kept_bucket_gross(values, working, instruments, dimension, label, base)
        if committed is None:
            committed = Decimal("0")
            for member in instruments.bucket_members(dimension, label):
                committed = ctx.add(committed, abs(_committed_value(values, working, member)))
        here = _committed_value(values, working, request.asset_id)
        projected = ctx.add(ctx.subtract(committed, abs(here)), abs(ctx.add(here, order_value)))
        buckets.append(BucketExposure(dimension, label, committed, projected))
    return tuple(buckets)


def _book_groups(config: ExecutionPipelineConfig) -> BookGroups | None:
    """The buckets the run's classification limits bound, as groups for the book to total.

    ``None`` -- the book keeps nothing -- when no limit bounds a bucket.
    """

    instruments = config.instruments
    dimensions = frozenset(limit.dimension for limit in config.risk_limits.classification)
    index = None if instruments is None else instruments.members
    if not dimensions or instruments is None or index is None:
        return None
    keys: dict[str, list[tuple[str, str]]] = {}
    for dimension in sorted(dimensions):
        labels = index.get(dimension)
        if labels is None:
            continue
        for label, members in labels.items():
            for asset_id in members:
                keys.setdefault(asset_id, []).append((dimension, label))
    return BookGroups(
        dimensions, {asset_id: tuple(found) for asset_id, found in keys.items()}, instruments
    )


def _grouped_book(portfolio: PortfolioState, config: ExecutionPipelineConfig) -> PortfolioState:
    """``portfolio`` keeping the gross of every bucket the run's classification limits bound.

    Installed where a pipeline state comes into being -- :meth:`ExecutionPipeline.initialize`
    and a snapshot's restore -- and carried through every change the portfolio
    engine makes. The grouping is not part of the portfolio's value: equality,
    snapshots and digests never see it. A run with no classification limit
    keeps no groups and pays nothing.
    """

    groups = _book_groups(config)
    if groups is None:
        return portfolio
    return evolve(portfolio, positions=portfolio.book.grouped(groups))


def _kept_bucket_gross(
    values: Mapping[str, Decimal],
    working: Mapping[str, WorkingExposure],
    instruments: InstrumentRegistry,
    dimension: str,
    label: str,
    base: str,
) -> Decimal | None:
    """The bucket's committed gross from the book's kept total, or ``None`` to sum its members.

    The book's gross is the sum of the members' absolute filled values; each
    member with working orders is then counted at its filled value plus what
    they commit instead. Read only from the book the exposure was computed from,
    grouped by this registry, every figure in the base currency; every step
    exact, so the result is the figure the member sum gives -- and ``None``
    whenever it could differ.
    """

    if not isinstance(values, BookMarketValues):
        return None
    groups = values.groups
    if groups is None or groups.source is not instruments:
        return None
    kept = values.group_gross(dimension, label)
    if kept is None or any(currency != base for currency in kept):
        return None
    total = kept.get(base, Decimal("0"))
    try:
        for asset_id in working:
            if instruments.label_of(asset_id, dimension) != label:
                continue
            filled = abs(values.get(asset_id, Decimal("0")))
            total = _EXACT_SUM.add(
                _EXACT_SUM.subtract(total, filled),
                abs(_committed_value(values, working, asset_id)),
            )
    except decimal.Inexact:
        return None
    return total


def _working_exposure(
    state: ExecutionPipelineState, rates: FxRates, as_of: float
) -> Mapping[str, WorkingExposure]:
    """What the OMS's working orders commit, per asset, in the base currency.

    Read from the active-order set, so the cost follows the orders that are
    working rather than every order ever placed. An order that has not filled
    commits its remaining quantity; each asset's is valued at its current market
    price, or at the order's reference price when the asset has not been priced
    since.
    """

    oms = state.oms
    if not oms.active_orders:
        return NO_WORKING_ORDERS
    prices = state.market_prices
    quantities: dict[str, Decimal] = {}
    reference: dict[str, Decimal] = {}  # of the assets the market has not priced
    for order_id in oms.active_orders:
        order = oms.orders.find(order_id)
        remaining = order.remaining_quantity
        signed = remaining if order.side is CoreSide.BUY else -remaining
        quantities[order.asset_id] = ACCOUNTING_CONTEXT.add(
            quantities.get(order.asset_id, Decimal("0")), signed
        )
        if order.asset_id not in prices and order.asset_id not in reference:
            quoted = order.metadata.get("reference_price")
            if quoted is not None:
                reference[order.asset_id] = Decimal(str(quoted))
    working: dict[str, WorkingExposure] = {}
    for asset_id, quantity in quantities.items():
        mark = prices.get(asset_id, reference.get(asset_id))
        if mark is None:
            continue
        held = state.portfolio.positions.get(asset_id)
        unit = _unit_value(
            state, asset_id, _price_in_base(state, asset_id, mark, rates, as_of)
        ).copy_abs()
        working[asset_id] = WorkingExposure(
            quantity=quantity,
            price=unit,
            position=held.quantity if held is not None else Decimal("0"),
            charge=_buying_power_charge(state, asset_id, unit, rates, as_of, quantity > 0),
        )
    return working


def _release_reservation(
    state: ExecutionPipelineState, order_id: str, timestamp: float
) -> ExecutionPipelineState:
    """Free the allocation capital an order holds, once its lifecycle ends.

    The allocation engine owns the amount; the pipeline owns the moment. The
    membership check is what makes this idempotent, and every release point
    depends on that: an order whose capital was already freed -- or which never
    produced a request-level reservation, as a batch dropped by the budget check
    does not -- has nothing to release, and asking the engine a second time
    would raise :class:`~alphalab.allocation.exceptions.UnknownReservationError`.
    """

    if order_id not in state.allocation.reservations:
        return state
    return evolve(
        state,
        allocation=AllocationEngine.release_reservation(state.allocation, order_id, timestamp),
    )


def _retire_dropped_request(
    state: ExecutionPipelineState, order_id: str, timestamp: float
) -> ExecutionPipelineState:
    """End the life of a request that will never become an order.

    Allocation opens two ledger entries per emitted request: a reservation for
    the capital it holds, and a contribution entry recording which strategies
    asked for it. They have the same lifetime -- from the moment allocation
    emits the request until that request's life ends -- and both must be retired
    at that point.

    Only one of them was. :func:`_release_if_terminal` retires both, but it
    returns early unless the order is in the OMS book, and a request dropped for
    want of a price or refused by risk never reaches the OMS. So the reservation
    was freed and the contribution entry was immortal: forty such requests left
    forty entries that nothing could ever delete, growing for as long as a
    misconfigured run continued.

    ``AllocationState.contributions`` documented its own lifetime as ending when
    "that request's order reaches a terminal state", which quietly assumed every
    request becomes an order. A request whose life ends before the OMS ends here
    instead; one that ends *as* a terminal order ends in
    :func:`_release_if_terminal`. Between them the invariant holds without a
    gap: a contribution exists exactly as long as the request does.

    Both retirements are idempotent -- ``_release_reservation`` checks
    membership and ``retire_contributions`` returns unchanged for an absent key
    -- so this is safe wherever a request's lifecycle ends, exactly once.
    """

    released = _release_reservation(state, order_id, timestamp)
    return evolve(
        released,
        allocation=AllocationEngine.retire_contributions(released.allocation, order_id),
    )


def _release_if_terminal(
    state: ExecutionPipelineState, order_id: OrderId, timestamp: float
) -> ExecutionPipelineState:
    """Free whatever a *terminal* order still holds.

    A reservation is denominated at the request's **reference** price, while
    :meth:`~alphalab.allocation.engine.AllocationEngine.apply_execution` consumes
    at the **execution** price. Those are different units of account, so a fill
    priced away from the reference leaves a residual: ``min(reserved, executed)``
    strands it when the fill was cheaper and silently discards the excess when it
    was dearer.

    Before v2.6 nothing freed that residual. A *partially* filled order is
    withdrawn by :func:`_withdraw_partial_remainder`, but an order the venue
    filled in full reaches ``FILLED`` -- terminal -- holding capital committed to
    nothing, and every later event added more. It is released here, at the
    terminal transition, which is the moment shared by both routings: a
    simulated fill arrives through :func:`_route_requests` and a venue fill
    through :meth:`ExecutionPipeline.apply_execution_report`, and both go through
    :func:`_apply_reports`.

    This is not slippage handling. Slippage is the most common *source* of a
    price divergence; the condition is the divergence itself, whatever caused it.
    An order that is still working keeps its reservation, because that capital is
    still committed. See ADR-0015.

    It retires the contribution ledger too, and until v2.8 it was the only thing
    that did -- which meant an order reaching a terminal state by any route
    other than a report left its contributions behind forever. A ``NO_FILL``,
    ``REJECTED`` or ``EXPIRED`` execution produces no report at all, so
    :func:`_apply_reports`'s per-report loop never ran and never called this; a
    partially filled order was cancelled by :func:`_withdraw_partial_remainder`,
    which freed the reservation and nothing else. Measured on v2.7.0, twenty
    events on each of those four paths left twenty entries apiece. Every
    terminal transition now comes through here, so "terminal" has one meaning
    and one consequence. The pre-OMS paths, where there is no order to be
    terminal, are :func:`_retire_dropped_request`.

    Both retirements are idempotent -- the reservation release checks
    membership, ``retire_contributions`` returns unchanged for an absent key --
    so calling this at more than one point in an order's life is safe and
    retires exactly once.
    """

    allocation = _released_allocation(state.oms, state.allocation, order_id, timestamp)
    return state if allocation is None else evolve(state, allocation=allocation)


def _released_allocation(
    oms: OMSState, allocation: AllocationState, order_id: OrderId, timestamp: float
) -> AllocationState | None:
    """The allocation :func:`_release_if_terminal` leaves, or ``None`` when it leaves the state.

    The reservation released, when one is held, and the contributions retired,
    for an order the book holds terminal: the two ledgers' changes in one
    allocation state, which the caller takes into the pipeline's in one (v4.3,
    WS-15, TD-142).
    """

    if not oms.orders.contains(order_id):
        return None
    if oms.orders.find(order_id).is_open:
        return None
    text = order_text(order_id)
    if text in allocation.reservations:
        allocation = AllocationEngine.release_reservation(allocation, text, timestamp)
    return AllocationEngine.retire_contributions(allocation, text)
