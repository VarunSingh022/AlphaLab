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
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.market.events import MarketEvent
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.risk.events import BuyIn, MarginCall
from alphalab.runtime._pipeline.calendars import _shut
from alphalab.runtime._pipeline.common import (
    _NO_ROUTING,
    _PACKAGE,
    BUY_IN,
    _Routed,
    _works_slowly,
)
from alphalab.runtime._pipeline.forced import (
    _at_once,
    _Forced,
    _forced_parts,
    _forced_size,
    _least_traded,
    _made_way,
    _place,
    _puts_off,
)
from alphalab.runtime._pipeline.instruments import _declared
from alphalab.runtime._pipeline.kept import _KEPT_FROM
from alphalab.runtime._pipeline.margin import (
    _drawn,
    _margin_standing,
    _strategy_shorts,
    _trading_step,
    margin_position,
)
from alphalab.runtime._pipeline.model import (
    ExecutionPipelineState,
    MarginHolding,
    MarginPosition,
)
from alphalab.runtime._pipeline.venue_rules import _stopped

#: The name what :func:`_recalled` reads is kept under, beside the positions.
_RECALLS: Final = "the shorts a lender may recall"


def _to_reduce(
    state: ExecutionPipelineState, margin: MarginPosition, rates: FxRates, at: float
) -> tuple[ExecutionPipelineState, tuple[MarginHolding, ...] | None]:
    """The positions a call at ``at`` can reduce, in turn; ``None`` while it is being met.

    In the liquidation's own order, but what the venue holds now comes after everything
    that can trade, and what is listed where the market is shut after what is listed where
    one is open (v4.5, V45-F73). Left out are one that is not priced, one no strategy holds, one
    smaller than any order its instrument or the run takes, and one a halted order already
    waits in: until v4.4 that order kept every other position from being sold (V44-F54).
    Until v4.5 one waiting for a market to open did, through a holiday of a week.

    ``None`` when a market order reducing a margined position is about to trade
    (:func:`~alphalab.runtime._pipeline.forced._puts_off`) -- the liquidation itself, or a
    strategy's own -- or when there is nothing to reduce but what waits. Read off the OMS's
    working orders, which a snapshot keeps whatever retention trims, so a liquidation is
    never placed twice for one call.
    """

    current = state
    shut = {h.asset_id for h in margin.holdings if _shut(state, h.asset_id, at)}
    if len(shut) == len(margin.holdings):
        shut = set()  # None is open: each has its turn at its next price, as ever.
    opens_later, waiting = False, set[str]()
    for holding in margin.holdings:
        for order_id in current.oms.working_orders_for(holding.asset_id):
            order = current.oms.orders.find(order_id)
            if order.order_type is OrderType.MARKET and (order.side is OMSSide.SELL) == (
                holding.quantity > 0
            ):
                current, stands = _puts_off(current, order, at)
                if stands and holding.asset_id not in shut:
                    return current, None
                if stands:
                    opens_later = True
                    waiting.add(holding.asset_id)
                elif _PACKAGE not in order.metadata and not _works_slowly(current.config, order):
                    waiting.add(holding.asset_id)
    prices = current.market_prices
    trading: list[MarginHolding] = []
    closed: list[MarginHolding] = []
    stopped: list[MarginHolding] = []
    for holding in margin.holdings:
        asset_id, held = holding.asset_id, holding.quantity.copy_abs()
        if asset_id in waiting or asset_id not in prices or not _holding_shares(current, holding):
            continue
        most = _forced_size(current, asset_id, held, holding.quantity, at)
        if not _at_once(current, asset_id, most, rates, at):
            continue
        side = OMSSide.SELL if holding.quantity > 0 else OMSSide.BUY
        blocked = _stopped(current, asset_id, side, at, prices[asset_id])
        (stopped if blocked else closed if asset_id in shut else trading).append(holding)
    if opens_later and not trading:
        return current, None
    if waiting and not trading and not closed and not stopped:
        return current, None
    return current, (*trading, *closed, *stopped)


def _margin_call(
    state: ExecutionPipelineState, event: MarketEvent, rates: FxRates
) -> tuple[ExecutionPipelineState, _Routed]:
    """Call margin and liquidate, when the account is below maintenance at ``event`` (FUT-017).

    A liquidation reduces the margined positions in their declared order --
    lowest priority first, then the largest requirement, then the asset, and any the
    venue holds after those that can trade (:func:`_to_reduce`) -- by
    the least that restores equity to the initial requirement, whole lots of
    each where the run trades them and no less than its smallest order, each
    holding strategy reducing its own share. What rests in its way is withdrawn,
    and more than one order may be is traded at the calls after
    (:mod:`~alphalab.runtime._pipeline.forced`). It is placed as each strategy's
    own target through allocation, risk and the OMS, as a market order resting to
    its asset's next event, so it fills by the run's fill policy at a price the
    market then shows -- in part, or not at all, as the market allows. A call
    that finds a liquidation already working places nothing; one whose positions
    cannot be sold -- unpriced, or smaller than an order may be -- is recorded
    with no orders. Each round is a :class:`~alphalab.risk.events.MarginCall` on
    the risk log.
    """

    at = event.timestamp
    standing = _margin_standing(state, rates, at)
    if standing is None or standing.equity >= standing.maintenance:
        return state, _NO_ROUTING
    # Called: which positions to reduce is read of every one of them.
    margin = standing if isinstance(standing, MarginPosition) else margin_position(state, rates, at)
    if margin is None:
        return state, _NO_ROUTING
    current, holdings = _to_reduce(state, margin, rates, at)
    if holdings is None:
        return current, _NO_ROUTING
    reductions = (
        _per_position_reductions(current, margin, holdings, at)
        if margin.model is None
        else _model_reductions(current, margin, holdings, at)
    )
    trades: list[_Forced] = []
    withdrawn: tuple[OMSOrder, ...] = ()
    for holding, required in reductions:
        quantity = _at_once(current, holding.asset_id, required, rates, at)
        closing = quantity if holding.quantity > 0 else -quantity
        shares = _holding_shares(current, holding)
        parts = _forced_parts(current, holding.asset_id, shares, closing)
        current, cleared = _made_way(current, holding.asset_id, holding.quantity, -closing, at)
        withdrawn = (*withdrawn, *cleared)
        trades.append(_Forced(holding.asset_id, {sid: -part for sid, part in parts.items()}))
    current, routed = _place(current, event, trades, rates, "margin_call")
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
    if withdrawn:
        routed = _Routed(withdrawn=withdrawn).then(routed)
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
    market order resting to the asset's next event. It is no less than the
    instrument's smallest order; what rests in its way is withdrawn, and more than
    one order may be is covered at the steps after
    (:mod:`~alphalab.runtime._pipeline.forced`). It fills as the market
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
        if account_excess <= 0:
            continue
        current, covering = _covering_order_working(current, asset_id, at)
        if covering:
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
        covered = _at_once(
            current,
            asset_id,
            _forced_size(current, asset_id, excess, position.quantity, at),
            rates,
            at,
        )
        if shares and covered and asset_id in current.market_prices:
            current, cleared = _made_way(current, asset_id, position.quantity, covered, at)
            if cleared:
                routed = routed.then(_Routed(withdrawn=cleared))
            if entry.allocations:
                # Each strategy covers its own need beyond its allocation, in
                # proportion, never one within its own.
                needs = tuple(
                    (sid, -max(Decimal("0"), -h - entry.allocated(sid)))
                    for sid, h in sorted(held.items())
                    if h < 0 and -h > entry.allocated(sid)
                )
                parts = _forced_parts(current, asset_id, needs, -covered)
            else:
                parts = _forced_parts(current, asset_id, shares, -covered)
            bought = {sid: -parts[sid] for sid, _ in shares if parts.get(sid)}
            current, step_routed = _place(
                current, event, (_Forced(asset_id, bought),), rates, "buy_in"
            )
            routed = routed.then(step_routed)
            placed = tuple(str(order.order_id.value) for order in step_routed.orders)
            if entry.buy_in_premium is not None or entry.buy_in_fee is not None:
                # The lender's charge is booked with each fill of the cover
                # (FUT-035): the order carries the buy-in it is.
                current = _marked_buy_ins(current, step_routed.orders, at)
        round_ = BuyIn(
            str(new_id()),
            at,
            asset_id=asset_id,
            short=short,
            available=entry.available,
            excess=excess,
            orders=placed,
        )
        risk = current.risk
        current = evolve(current, risk=evolve(risk, events=risk.events.append(round_)))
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


def _covering_order_working(
    state: ExecutionPipelineState, asset_id: str, at: float
) -> tuple[ExecutionPipelineState, bool]:
    """Whether a market buy is working in ``asset_id``: a buy-in, or a cover trading now.

    A market order only: a resting limit or stop buy is a price the strategy
    waits for, and does not stand in for a buy-in its lender requires now. One a halt
    holds stands: there is nothing else to cover the short in. A package's leg stands
    for one instant (:func:`~alphalab.runtime._pipeline.forced._puts_off`).
    """

    for order_id in state.oms.working_orders_for(asset_id):
        order = state.oms.orders.find(order_id)
        if order.side is OMSSide.BUY and order.order_type is OrderType.MARKET:
            if _works_slowly(state.config, order):
                continue
            if _PACKAGE not in order.metadata:
                return state, True
            state, stands = _puts_off(state, order, at)
            if stands:
                return state, True
    return state, False


def _holding_shares(
    state: ExecutionPipelineState, holding: MarginHolding
) -> tuple[tuple[str, Decimal], ...]:
    """The strategies holding ``holding``'s side, and their shares: who a liquidation reduces."""

    return tuple(
        (sid, share)
        for sid, share in AllocationEngine.shares_of(state.allocation, holding.asset_id)
        if share and (share > 0) == (holding.quantity > 0)
    )


def _per_position_reductions(
    state: ExecutionPipelineState,
    margin: MarginPosition,
    holdings: tuple[MarginHolding, ...],
    at: float,
) -> list[tuple[MarginHolding, Decimal]]:
    """How much of each position a liquidation sells when each is margined on its own (FUT-017).

    Each unit sold frees its initial requirement and the haircut it held back,
    so the least that restores the initial requirement is the deficit over
    that, rounded up to what the book trades in -- whole lots where the
    instrument declares them, whole units where the run trades them or the
    position is held in them -- and to the instrument's smallest order.
    """

    ctx = ACCOUNTING_CONTEXT
    remaining = margin.deficit
    reductions: list[tuple[MarginHolding, Decimal]] = []
    for holding in holdings:
        if remaining <= 0:
            break
        improvement = ctx.add(holding.unit_initial, holding.unit_collateral)
        if improvement <= 0:
            continue
        needed = ctx.divide(remaining, improvement)
        quantity = _forced_size(state, holding.asset_id, needed, holding.quantity, at)
        reductions.append((holding, quantity))
        remaining = ctx.subtract(remaining, ctx.multiply(quantity, improvement))
    return reductions


#: The finest a liquidation divides a position held in fractions of a unit.
_FRACTIONAL_STEP: Final = Decimal("0.000001")

#: How many passes over the positions a liquidation under a model takes at most:
#: each pass only lowers the deficit, so it ends; a call still short calls again.
_LIQUIDATION_PASSES: Final = 4


def _model_reductions(
    state: ExecutionPipelineState,
    margin: MarginPosition,
    holdings: tuple[MarginHolding, ...],
    when: float,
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
    step's call takes up from the book as it then is. No quantity below the
    instrument's smallest order is tried (V44-F54).
    """

    ctx = ACCOUNTING_CONTEXT
    quantities: dict[str, Decimal] = {}
    sold: dict[str, Decimal] = {}

    def deficit() -> Decimal:
        equity, initial, _ = margin.figures(quantities)
        return ctx.subtract(initial, equity)

    for _ in range(_LIQUIDATION_PASSES):
        improved = False
        for holding in holdings:
            current = deficit()
            if current <= 0:
                break
            sign = Decimal("1") if holding.quantity > 0 else Decimal("-1")
            done = sold.get(holding.asset_id, Decimal("0"))
            left = ctx.subtract(holding.quantity.copy_abs(), done)
            if left <= 0:
                continue
            traded_in = _trading_step(state, holding.asset_id, holding.quantity)
            step = traded_in or _FRACTIONAL_STEP
            steps = int(ctx.divide(left, step).to_integral_value(rounding=decimal.ROUND_CEILING))
            # The fewest steps an order may be of: none asked of what adds to one, nor
            # of an instrument whose smallest order is a step.
            least = Decimal("0") if done else _least_traded(state, holding.asset_id, traded_in)
            fewest = 0
            if least > step:
                fewest = int(ctx.divide(least, step).to_integral_value(decimal.ROUND_CEILING))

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

            low, high = fewest, steps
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
    by_asset = {holding.asset_id: holding for holding in holdings}
    return [
        (
            by_asset[asset_id],
            _forced_size(state, asset_id, found, by_asset[asset_id].quantity, when),
        )
        for asset_id, found in sold.items()
        if found > 0
    ]
