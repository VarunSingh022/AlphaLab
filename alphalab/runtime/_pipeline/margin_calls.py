"""Margin calls, buy-ins and forced liquidation.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.common.persistent_map import keep, kept_since
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import StaticFill
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.market.events import MarketEvent
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.risk.events import BuyIn, MarginCall
from alphalab.runtime._pipeline.common import _NO_ROUTING, BUY_IN, _Routed
from alphalab.runtime._pipeline.instruments import _declared, _strategy_parts
from alphalab.runtime._pipeline.kept import _KEPT_FROM
from alphalab.runtime._pipeline.margin import (
    _drawn,
    _forced_target,
    _margin_standing,
    _strategy_shorts,
    _trading_step,
    margin_position,
)
from alphalab.runtime._pipeline.model import ExecutionPipelineState, MarginHolding, MarginPosition
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.strategy.events import Intent, IntentKind

#: The name what :func:`_recalled` reads is kept under, beside the positions.
_RECALLS: Final = "the shorts a lender may recall"


def _reducing_order_working(state: ExecutionPipelineState, margin: MarginPosition) -> bool:
    """Whether a market order reducing a margined position is working -- a liquidation in progress.

    Read off the OMS's working orders, which a snapshot keeps whatever retention
    trims, so a liquidation is never placed twice for one call: a strategy's own
    market order reducing the position, trading at its next turn, defers it the
    same way. A resting limit or stop is a price the strategy waits for and does
    not (ACC-016: until the phase 3 gap audit any reducing order deferred it).
    """

    for holding in margin.holdings:
        for order_id in state.oms.working_orders_for(holding.asset_id):
            order = state.oms.orders.find(order_id)
            if order.order_type is OrderType.MARKET and (order.side is OMSSide.SELL) == (
                holding.quantity > 0
            ):
                return True
    return False


def _margin_call(
    state: ExecutionPipelineState, event: MarketEvent, rates: FxRates
) -> tuple[ExecutionPipelineState, _Routed]:
    """Call margin and liquidate, when the account is below maintenance at ``event`` (FUT-017).

    A liquidation reduces the margined positions in their declared order --
    lowest priority first, then the largest requirement, then the asset -- by
    the least that restores equity to the initial requirement, whole lots of
    each where the run trades them, each holding strategy reducing its own share.
    It is placed as each strategy's own target through allocation, risk and the
    OMS, as a market order resting to its asset's next event, so it fills by the
    run's fill policy at a price the market then shows -- in part, or not at
    all, as the market allows. A call that finds a liquidation already working
    places nothing; one whose positions cannot be sold -- unpriced -- is
    recorded with no orders. Each round is a
    :class:`~alphalab.risk.events.MarginCall` on the risk log.
    """

    at = event.timestamp
    standing = _margin_standing(state, rates, at)
    if standing is None or standing.equity >= standing.maintenance:
        return state, _NO_ROUTING
    # Called: which positions to reduce is read of every one of them.
    margin = standing if isinstance(standing, MarginPosition) else margin_position(state, rates, at)
    if margin is None or _reducing_order_working(state, margin):
        return state, _NO_ROUTING
    ctx = ACCOUNTING_CONTEXT
    reductions = (
        _per_position_reductions(state, margin)
        if margin.model is None
        else _model_reductions(state, margin)
    )
    intents: list[Intent] = []
    for holding, quantity in reductions:
        shares = _holding_shares(state, holding)
        sign = Decimal("1") if holding.quantity > 0 else Decimal("-1")
        parts = _strategy_parts(shares, ctx.multiply(sign, quantity))
        for sid, share in shares:
            part = parts.get(sid, Decimal("0"))
            if part:
                intents.append(
                    Intent(
                        sid,
                        holding.asset_id,
                        _forced_target(state, sid, holding.asset_id, share, -part),
                        timestamp=at,
                        kind=IntentKind.TARGET_QUANTITY,
                        metadata={"margin_call": repr(at)},
                    )
                )
    current = state
    routed = _NO_ROUTING
    if intents:
        batch = tuple(intents)
        allocation, requests = _allocate(current, batch, current.market_prices, rates, at)
        current = evolve(current, allocation=allocation)
        current, routed = _route_requests(
            current,
            event,
            batch,
            requests,
            StaticFill(FillStatus.FULL_FILL, None),
            rates,
            rest=True,
            at=at,
        )
    called = MarginCall(
        str(new_id()),
        at,
        equity=margin.equity,
        initial_requirement=margin.initial,
        maintenance_requirement=margin.maintenance,
        deficit=margin.deficit,
        orders=tuple(str(order.order_id.value) for order in routed.orders),
    )
    risk = current.risk
    return evolve(current, risk=evolve(risk, events=risk.events.append(called))), routed


@dataclass(slots=True)
class _Recalls:
    """The shorts a book holds on borrow that may be recalled, as last read."""

    registry: InstrumentRegistry
    #: Each recallable instrument's place in the registry: the order they are read in.
    places: Mapping[str, int]
    #: By the asset held short, the first instant its borrow declares for a buy-in.
    deadlines: dict[str, float] = field(default_factory=dict)
    #: No later than any of :attr:`deadlines`.
    soonest: float = math.inf


def _recalled(
    state: ExecutionPipelineState, registry: InstrumentRegistry, at: float
) -> Iterable[str]:
    """The instruments a buy-in may be due in at ``at``, in the registry's order.

    Every short whose borrow has had a deadline pass is among them. One lent again since
    is too, and where only a few instruments may be recalled they all are. Until v4.4
    every record looked for a position in every one of them. The shorts are kept beside
    the positions instead, a deadline being looked for only when one is written (V44-F38).
    """

    recallable = registry.recallable or ()
    if len(recallable) < _KEPT_FROM:
        return recallable
    positions = state.portfolio.book._positions
    before = kept_since(positions, _RECALLS)
    if before is None or before[0].registry is not registry:
        kept = _Recalls(registry, {each: place for place, each in enumerate(recallable)})
        written: Iterable[str] = recallable
    else:
        kept, written = before
    for asset_id in dict.fromkeys(written):  # a fill writes its position more than once
        if asset_id not in kept.places:
            continue
        kept.deadlines.pop(asset_id, None)
        position = positions.get(asset_id)
        if position is not None and position.quantity < 0:
            record = _declared(state, asset_id)
            assert record is not None and record.borrow is not None
            # A deadline is never before its entry takes effect, so none is due sooner.
            first = min(
                entry.buy_in_at for entry in record.borrow.entries if entry.buy_in_at is not None
            )
            kept.deadlines[asset_id] = first
            kept.soonest = min(kept.soonest, first)
    keep(positions, _RECALLS, kept)
    if at < kept.soonest:
        return ()
    kept.soonest = min(kept.deadlines.values(), default=math.inf)
    due = (asset_id for asset_id, first in kept.deadlines.items() if first <= at)
    return sorted(due, key=kept.places.__getitem__)


def _buy_ins(
    state: ExecutionPipelineState, event: MarketEvent, rates: FxRates
) -> tuple[ExecutionPipelineState, _Routed]:
    """Cover each recalled short beyond what its lender makes available (FUT-022).

    Read only for the instruments whose borrow terms declare a recall, so a run
    declaring none costs one emptiness test. Once the entry in effect has passed
    its buy-in deadline, a short beyond its availability is covered -- the
    excess, rounded up to whole lots where declared or whole units where the
    run trades them, never more than is short -- each short strategy covering
    its own share, as its own target through allocation, risk and the OMS, a
    market order resting to the asset's next event. It fills as the market
    allows: in a halt or outside a band it rests, with too little liquidity it
    fills in part and what it leaves is bought in at the next step. A buy-in
    already working places nothing, so a recall is never covered twice. Each
    round is a :class:`~alphalab.risk.events.BuyIn` on the risk log.
    """

    registry = state.config.instruments
    if registry is None or not registry.recallable:
        return state, _NO_ROUTING
    at = event.timestamp
    ctx = ACCOUNTING_CONTEXT
    current, routed = state, _NO_ROUTING
    for asset_id in _recalled(state, registry, at):
        position = current.portfolio.positions.get(asset_id)
        if position is None or position.quantity >= 0:
            continue
        record = _declared(current, asset_id)
        assert record is not None and record.borrow is not None
        entry = record.borrow.in_effect(at)
        if entry is None or entry.buy_in_at is None or entry.buy_in_at > at:
            continue
        assert entry.available is not None
        short = position.quantity.copy_abs()
        held = _strategy_shorts(current, asset_id) if entry.allocations else {}
        if entry.allocations:
            # Located per strategy (FUT-035): what the strategies short beyond
            # their own draw on the shared borrow beyond what it holds.
            shared = entry.shared
            assert shared is not None
            account_excess = max(Decimal("0"), ctx.subtract(_drawn(held, entry), shared))
        else:
            account_excess = ctx.subtract(short, entry.available)
        if account_excess <= 0 or _covering_order_working(current, asset_id):
            continue
        excess = account_excess
        step = _trading_step(current, asset_id, position.quantity)
        if step is not None:
            excess = ctx.multiply(
                ctx.divide(excess, step).to_integral_value(rounding=decimal.ROUND_CEILING), step
            )
        excess = min(excess, short)
        shares = tuple(
            (sid, share)
            for sid, share in AllocationEngine.shares_of(current.allocation, asset_id)
            if share < 0
        )
        placed: tuple[str, ...] = ()
        if shares and asset_id in current.market_prices:
            if entry.allocations:
                # Each strategy covers its own need beyond its allocation, in
                # proportion, never one within its own.
                needs = tuple(
                    (sid, -max(Decimal("0"), -h - entry.allocated(sid)))
                    for sid, h in sorted(held.items())
                    if h < 0 and -h > entry.allocated(sid)
                )
                parts = _strategy_parts(needs, -excess)
            else:
                parts = _strategy_parts(shares, -excess)
            batch = tuple(
                Intent(
                    sid,
                    asset_id,
                    _forced_target(current, sid, asset_id, share, -parts[sid]),
                    timestamp=at,
                    kind=IntentKind.TARGET_QUANTITY,
                    metadata={"buy_in": repr(at)},
                )
                for sid, share in shares
                if parts.get(sid)
            )
            allocation, requests = _allocate(current, batch, current.market_prices, rates, at)
            current = evolve(current, allocation=allocation)
            current, step_routed = _route_requests(
                current,
                event,
                batch,
                requests,
                StaticFill(FillStatus.FULL_FILL, None),
                rates,
                rest=True,
                at=at,
            )
            routed = routed.then(step_routed)
            placed = tuple(str(order.order_id.value) for order in step_routed.orders)
            if entry.buy_in_premium is not None or entry.buy_in_fee is not None:
                # The lender's charge is booked with each fill of the cover
                # (FUT-035): the order carries the buy-in it is.
                current = _marked_buy_ins(current, step_routed.orders, at)
        bought = BuyIn(
            str(new_id()),
            at,
            asset_id=asset_id,
            short=short,
            available=entry.available,
            excess=excess,
            orders=placed,
        )
        risk = current.risk
        current = evolve(current, risk=evolve(risk, events=risk.events.append(bought)))
    return current, routed


def _marked_buy_ins(
    state: ExecutionPipelineState, orders: tuple[OMSOrder, ...], at: float
) -> ExecutionPipelineState:
    """``state`` with each of ``orders`` marked as the buy-in at ``at`` it is."""

    oms = state.oms
    for placed in orders:
        order = oms.orders.find(placed.order_id)
        marked = replace(order, metadata={**order.metadata, BUY_IN: repr(at)})
        oms = evolve(oms, orders=oms.orders.replace(marked))
    return evolve(state, oms=oms)


def _covering_order_working(state: ExecutionPipelineState, asset_id: str) -> bool:
    """Whether a market buy is working in ``asset_id``: a buy-in, or a cover trading now.

    A market order only: a resting limit or stop buy is a price the strategy
    waits for, and does not stand in for a buy-in its lender requires now.
    """

    for order_id in state.oms.working_orders_for(asset_id):
        order = state.oms.orders.find(order_id)
        if order.side is OMSSide.BUY and order.order_type is OrderType.MARKET:
            return True
    return False


def _holding_shares(
    state: ExecutionPipelineState, holding: MarginHolding
) -> tuple[tuple[str, Decimal], ...]:
    """The strategies holding ``holding``'s side, and their shares: who a liquidation reduces."""

    return tuple(
        (sid, share)
        for sid, share in AllocationEngine.shares_of(state.allocation, holding.asset_id)
        if share and (share > 0) == (holding.quantity > 0)
    )


def _liquidation_step(state: ExecutionPipelineState, holding: MarginHolding) -> Decimal | None:
    """What a liquidation sells in: whole lots where declared, whole units where the book is."""

    return _trading_step(state, holding.asset_id, holding.quantity)


def _per_position_reductions(
    state: ExecutionPipelineState, margin: MarginPosition
) -> list[tuple[MarginHolding, Decimal]]:
    """How much of each position a liquidation sells when each is margined on its own (FUT-017).

    Each unit sold frees its initial requirement and the haircut it held back,
    so the least that restores the initial requirement is the deficit over
    that, rounded up to what the book trades in -- whole lots where the
    instrument declares them, whole units where the run trades them or the
    position is held in them.
    """

    ctx = ACCOUNTING_CONTEXT
    remaining = margin.deficit
    reductions: list[tuple[MarginHolding, Decimal]] = []
    for holding in margin.holdings:
        if remaining <= 0:
            break
        if holding.asset_id not in state.market_prices:
            continue
        improvement = ctx.add(holding.unit_initial, holding.unit_collateral)
        if improvement <= 0:
            continue
        needed = ctx.divide(remaining, improvement)
        step = _liquidation_step(state, holding)
        if step is not None:
            needed = ctx.multiply(
                ctx.divide(needed, step).to_integral_value(rounding=decimal.ROUND_CEILING), step
            )
        quantity = min(needed, holding.quantity.copy_abs())
        if quantity <= 0 or not _holding_shares(state, holding):
            continue
        reductions.append((holding, quantity))
        remaining = ctx.subtract(remaining, ctx.multiply(quantity, improvement))
    return reductions


#: The finest a liquidation divides a position held in fractions of a unit.
_FRACTIONAL_STEP: Final = Decimal("0.000001")

#: How many passes over the positions a liquidation under a model takes at most:
#: each pass only lowers the deficit, so it ends; a call still short calls again.
_LIQUIDATION_PASSES: Final = 4


def _model_reductions(
    state: ExecutionPipelineState, margin: MarginPosition
) -> list[tuple[MarginHolding, Decimal]]:
    """How much of each position a liquidation sells under the declared margin model (FUT-019).

    Coordinate descent over the positions in their liquidation order: each is
    reduced by the quantity that lowers the deficit most -- or, when some
    quantity restores the initial requirement, by the least that does -- in the
    units the book trades in, and left alone when no reduction lowers it, as a
    hedge leg whose sale alone would raise the requirement is. Under a scenario
    model the deficit is convex in one position's size, so the best quantity is
    found by ternary search and the least restoring one by bisection below it. A
    pass that lowers nothing ends the search; what it leaves short, the next
    step's call takes up from the book as it then is.
    """

    ctx = ACCOUNTING_CONTEXT
    quantities: dict[str, Decimal] = {}
    sold: dict[str, Decimal] = {}

    def deficit() -> Decimal:
        equity, initial, _ = margin.figures(quantities)
        return ctx.subtract(initial, equity)

    candidates = [
        holding
        for holding in margin.holdings
        if holding.asset_id in state.market_prices and _holding_shares(state, holding)
    ]
    for _ in range(_LIQUIDATION_PASSES):
        improved = False
        for holding in candidates:
            current = deficit()
            if current <= 0:
                break
            sign = Decimal("1") if holding.quantity > 0 else Decimal("-1")
            done = sold.get(holding.asset_id, Decimal("0"))
            left = ctx.subtract(holding.quantity.copy_abs(), done)
            if left <= 0:
                continue
            step = _liquidation_step(state, holding) or _FRACTIONAL_STEP
            steps = int(ctx.divide(left, step).to_integral_value(rounding=decimal.ROUND_CEILING))

            def at(
                n: int,
                holding: MarginHolding = holding,
                sign: Decimal = sign,
                done: Decimal = done,
                left: Decimal = left,
                step: Decimal = step,
            ) -> Decimal:
                more = min(ctx.multiply(Decimal(n), step), left)
                quantities[holding.asset_id] = ctx.subtract(
                    holding.quantity, ctx.multiply(sign, ctx.add(done, more))
                )
                return deficit()  # fmt: skip

            low, high = 0, steps
            while high - low > 2:
                first, second = low + (high - low) // 3, high - (high - low) // 3
                if at(first) <= at(second):
                    high = second
                else:
                    low = first
            best = min(range(low, high + 1), key=lambda n: (at(n), n))
            if at(best) >= current:
                at(0)  # no reduction of this position helps: leave it as it was
                continue
            if at(best) <= 0:
                bottom, top = 0, best
                while top - bottom > 1:
                    middle = (bottom + top) // 2
                    if at(middle) <= 0:
                        top = middle
                    else:
                        bottom = middle
                best = top
            at(best)
            sold[holding.asset_id] = ctx.add(done, min(ctx.multiply(Decimal(best), step), left))
            improved = True
        if not improved or deficit() <= 0:
            break
    by_asset = {holding.asset_id: holding for holding in candidates}
    return [(by_asset[asset_id], quantity) for asset_id, quantity in sold.items() if quantity > 0]
