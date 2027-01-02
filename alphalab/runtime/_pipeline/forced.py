"""What an account has to trade: how much of it, whose it is, and what makes way for it.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

A margin call's liquidation (FUT-017), a lender's buy-in (FUT-022) and an FX dealer's
close-out (ADR-0085) go through allocation, risk and the OMS as every order does, so
each is recorded, attributed and filled like one. Each of those also refuses what a
strategy's own order may not be, and what the account must trade is not the strategy's
to have refused. Until v4.4 any of five things kept a forced trade from being placed,
at every step, for as long as it was required (V44-F54):

* **a market order that would do its work and could not trade**: one the venue held, or a
  package's leg waiting for the others (:func:`_puts_off`);
* **what its strategies had resting** on the same side, which every check counts as
  filled before an order that comes after it (:func:`_made_way`);
* **the run's own limit on one order**, where more than that had to be traded
  (:func:`_at_once`);
* **the instrument's smallest order**, where less than that had (:func:`_forced_size`);
* **its lots and whole units, asked of each strategy's part** of the trade rather than of
  the trade, where several held the position between them (:func:`_forced_parts`).
"""

from __future__ import annotations

import decimal
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Final, NamedTuple
from uuid import UUID

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.sizing import QUANTITY_QUANTUM, quantity_quantum
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.instant import read_instant
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import StaticFill
from alphalab.market.events import MarketEvent
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.alternatives import _counted, _working_in
from alphalab.runtime._pipeline.common import (
    _NO_ROUTING,
    _PACKAGE,
    _PACKAGE_LEGS,
    _Routed,
    _works_slowly,
)
from alphalab.runtime._pipeline.economics import _economics_of
from alphalab.runtime._pipeline.instruments import _strategy_parts
from alphalab.runtime._pipeline.margin import (
    _forced_target,
    _trading_step,
    _value_of_one,
)
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.resale import _most_saleable
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.runtime._pipeline.values import _whole_units
from alphalab.runtime._pipeline.venue_rules import _stopped
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.events import Intent, IntentKind

_ZERO: Final = Decimal("0")


# -- how much of it ----------------------------------------------------------


def _in_steps(quantity: Decimal, step: Decimal | None, rounding: str) -> Decimal:
    """``quantity`` in whole ``step`` s, or as it is where the instrument has none."""

    if step is None:
        return quantity
    steps = ACCOUNTING_CONTEXT.divide(quantity, step).to_integral_value(rounding=rounding)
    return ACCOUNTING_CONTEXT.multiply(steps, step)


def _least_traded(state: ExecutionPipelineState, asset_id: str, step: Decimal | None) -> Decimal:
    """The smallest order ``asset_id`` trades in, by its units and by its value; zero where any.

    As its economics declare them (ACC-005), its value read at the market now.
    """

    economics = _economics_of(state, asset_id)
    if economics is None:
        return _ZERO
    least = _ZERO if economics.lot is None else economics.lot.minimum_quantity
    price = state.market_prices.get(asset_id)
    if economics.minimum_notional and price:
        unit = economics.size(price).copy_abs()
        by_value = ACCOUNTING_CONTEXT.divide(economics.minimum_notional, unit)
        least = max(least, _in_steps(by_value, step or QUANTITY_QUANTUM, decimal.ROUND_CEILING))
    return least


def _forced_size(
    state: ExecutionPipelineState, asset_id: str, required: Decimal, held: Decimal, at: float
) -> Decimal:
    """What is traded where ``required`` units of a position of ``held``, signed, have to be.

    Rounded up to what the run trades the instrument in and to its smallest order, and
    never past the position, nor past what of a long may be sold at ``at``: what the venue
    lets be, and what has been delivered (ADR-0105). Zero when no order the instrument takes
    is within it.
    """

    most = _most_saleable(state, (asset_id,), at).get(asset_id) if held > 0 else None
    if most is not None:
        required, held = min(required, most), min(held, most)
        if held == 0:
            return _ZERO
    economics = _economics_of(state, asset_id)
    lot = None if economics is None else economics.lot
    if lot is not None and lot.closes_remainder and held > 0:
        # The venue takes the odd part of a holding, so all of it can go (V45-F04).
        least = max(required, _least_traded(state, asset_id, None))
        return lot.least_sale(min(least, held), held)
    held = held.copy_abs()
    step = _trading_step(state, asset_id, held)
    least = _least_traded(state, asset_id, step)
    size = min(
        max(_in_steps(required, step, decimal.ROUND_CEILING), least),
        _in_steps(held, step, decimal.ROUND_FLOOR),
    )
    return size if size >= least else _ZERO


def _at_once(
    state: ExecutionPipelineState, asset_id: str, size: Decimal, rates: FxRates, at: float
) -> Decimal:
    """How much of a forced trade of ``size`` one order may be: by the run's own limit on one,
    and by what its venue takes (v4.5, ADR-0130).

    ``RiskLimits.order_size``, and the instrument's own beside it, bound an order, and not
    what a lender, a dealer or the account's margin requires. What is over it is traded at
    the steps after, each order as large as one may be. Zero where the limit admits no order
    the instrument takes.
    """

    ctx = ACCOUNTING_CONTEXT
    limits = state.risk.active_limits
    own = limits.limit_of(asset_id) if limits.instruments else None
    most, notional = min(size, limits.order_size.max_quantity), limits.order_size.max_notional
    economics = _economics_of(state, asset_id)
    if economics is not None and economics.lot is not None:
        most = min(most, economics.lot.maximum_quantity or most)
    if own is not None:
        if own.max_order_quantity is not None:
            most = min(most, own.max_order_quantity)
        if own.max_order_notional is not None:
            notional = min(notional, own.max_order_notional)
    value = _value_of_one(state, asset_id, rates, at)
    if value and ctx.multiply(most, value) > notional:
        most = ctx.divide(notional, value)
    if most >= size:
        return size
    step = _trading_step(state, asset_id, size)
    most = _in_steps(most, step or QUANTITY_QUANTUM, decimal.ROUND_FLOOR)
    return most if most >= _least_traded(state, asset_id, step) else _ZERO


# -- whose it is -------------------------------------------------------------


class _Forced(NamedTuple):
    """One instrument's part of a forced trade: what each strategy trades of it, signed."""

    asset_id: str
    parts: Mapping[str, Decimal]


def _forced_parts(
    state: ExecutionPipelineState,
    asset_id: str,
    shares: tuple[tuple[str, Decimal], ...],
    closing: Decimal,
) -> dict[str, Decimal]:
    """Each strategy's part of ``closing`` units of what ``shares`` are, signed as they are.

    :func:`~alphalab.runtime._pipeline.instruments._strategy_parts`, whose parts may be
    no whole number of anything. Where the trade is, they add up to it: every part but the
    last is written as finely as an order is, and the last is what they leave.
    """

    parts = _strategy_parts(shares, closing)
    if _trading_step(state, asset_id, closing) is None or all(
        part == part.to_integral_value() for part in parts.values()
    ):
        return parts
    *others, last = [sid for sid, part in parts.items() if part]
    left = closing
    economics = _economics_of(state, asset_id)
    quantum = quantity_quantum(None if economics is None else economics.lot)
    for sid in others:
        parts[sid] = parts[sid].quantize(quantum, decimal.ROUND_DOWN, ACCOUNTING_CONTEXT)
        left = ACCOUNTING_CONTEXT.subtract(left, parts[sid])
    parts[last] = left
    return parts


def _an_order_alone(state: ExecutionPipelineState, asset_id: str, part: Decimal) -> bool:
    """Whether one strategy's ``part`` of a forced trade is an order its instrument takes."""

    if _whole_units(state) and part != part.to_integral_value():
        return False
    economics = _economics_of(state, asset_id)
    if economics is None:
        return True
    if economics.lot is not None and not economics.lot.admits(part):
        return False
    price = state.market_prices.get(asset_id)
    if economics.minimum_notional is None or price is None:
        return True
    size = ACCOUNTING_CONTEXT.multiply(part.copy_abs(), economics.size(price).copy_abs())
    return size >= economics.minimum_notional


# -- what may stand in for it ------------------------------------------------

#: The metadata key of a package's leg that has put a forced trade off, by the instant.
_PUT_OFF: Final = "put_off"


def _puts_off(
    state: ExecutionPipelineState, order: OMSOrder, at: float
) -> tuple[ExecutionPipelineState, bool]:
    """Whether ``order``, a market order doing a forced trade's work, is about to at ``at``.

    One about to trade is waited for: a liquidation already placed, or a strategy's own
    sale. It trades at its instrument's next turn, and what it leaves is called for then.
    A resting limit or stop is never asked of: it is a price the strategy waits for (ACC-016).

    Not one the venue holds, by a halt, a band its price is outside or a locked limit
    (ADR-0105): until v4.4 a
    halted position's order kept every other from being reduced. And a package trades
    only at an instant that prices every leg and fills each whole, which need not come.
    So its leg puts a trade off for one instant, the first it might have traded at, and is
    marked as having. After that the package is in the way. Nor one a plan works over a
    window, which it takes its time to (ADR-0126).
    """

    price = state.market_prices.get(order.asset_id)
    if price is None or _stopped(state, order.asset_id, order.side, at, price):
        return state, False
    if _works_slowly(state.config, order):
        return state, False
    if _PACKAGE not in order.metadata:
        return state, True
    put_off = order.metadata.get(_PUT_OFF)
    if put_off is not None:
        return state, read_instant(put_off) == at
    marked = OMSEngine.annotate(state.oms, order.order_id, {_PUT_OFF: repr(at)})
    return evolve(state, oms=marked), True


# -- what makes way for it ---------------------------------------------------


def _made_way(
    state: ExecutionPipelineState, asset_id: str, held: Decimal, trade: Decimal, at: float
) -> tuple[ExecutionPipelineState, tuple[OMSOrder, ...]]:
    """Withdraw the resting orders a forced ``trade`` of a position of ``held`` cannot stand beside.

    A forced trade reduces what the account holds, and so did the orders resting on its
    side: a take-profit on a long, a bid under a short. Beside a take-profit for the whole
    of a long, a liquidation read as a new short and was refused while the account ran on
    to less than nothing; a recalled short whose strategy had a bid resting was never
    bought in where the cash could not pay for both. A broker withdraws what is in the way,
    and so does the run: the newest first, until what is left and the forced trade are no
    more than the position. An order the position has room for keeps its place, whichever
    strategy it is of. A leg of a package is withdrawn with every other (ADR-0062). None
    of them is a market order about to trade, which a forced trade waits for
    (:func:`_puts_off`).

    Only an order the run works is the run's to withdraw, and the orders a plan works beside
    it, whose algorithms end with them (ADR-0126). One held at a venue is its
    host's (:meth:`~alphalab.runtime.live.LiveSession.cancel`), and where a plan works every
    order each is the plan's: until it is gone, a call records that it placed nothing.
    """

    if not state.config.routing.simulates(None):
        return state, ()
    ctx = ACCOUNTING_CONTEXT
    side = OMSSide.SELL if trade < 0 else OMSSide.BUY
    resting = [order for order in _working_in(state, asset_id) if order.side is side]
    room = ctx.subtract(held.copy_abs(), trade.copy_abs())
    current = state
    withdrawn: list[OMSOrder] = []
    # Of a set of alternatives one trades at most, so it is in the way once (ADR-0099).
    while resting and sum((each.remaining_quantity for each in _counted(resting)), _ZERO) > room:
        for leg in _with_its_legs(current, resting.pop()):
            current = _end_unfilled(current, leg, at)
            withdrawn.append(current.oms.orders.find(leg.order_id))
    return current, tuple(withdrawn)


def _with_its_legs(state: ExecutionPipelineState, order: OMSOrder) -> tuple[OMSOrder, ...]:
    """``order``, or every leg still open of the package it is one of, in the package's order."""

    legs = order.metadata.get(_PACKAGE_LEGS)
    if legs is None:
        return (order,)
    named = (state.oms.orders.find(OrderId(UUID(leg))) for leg in legs.split(","))
    return tuple(leg for leg in named if leg.is_open)


# -- placing it --------------------------------------------------------------


def _place(
    state: ExecutionPipelineState,
    event: MarketEvent,
    trades: Iterable[_Forced],
    rates: FxRates,
    why: str,
) -> tuple[ExecutionPipelineState, _Routed]:
    """Place ``trades`` at ``event``'s instant, each strategy's part as its own target.

    Through allocation, risk and the OMS in one batch, as market orders resting to their
    instruments' next events: they fill by the run's fill policy at a price the market
    then shows, in part or not at all, as the market allows. ``why`` is what the
    intents' metadata says placed them. Nothing to trade is nothing asked.
    """

    at = event.timestamp
    intents: list[Intent] = []
    loose: set[str] = set()
    for asset_id, parts in trades:
        shares = dict(AllocationEngine.shares_of(state.allocation, asset_id))
        for strategy_id, part in parts.items():
            if not part:
                continue
            if not _an_order_alone(state, asset_id, part):
                loose.add(asset_id)
            share = shares.get(strategy_id, _ZERO)
            intents.append(
                Intent(
                    strategy_id,
                    asset_id,
                    _forced_target(state, strategy_id, asset_id, share, part),
                    timestamp=at,
                    kind=IntentKind.TARGET_QUANTITY,
                    metadata={why: repr(at)},
                )
            )
    if not intents:
        return state, _NO_ROUTING
    batch = tuple(intents)
    # A trade the account is made to make is no strategy's request, so there is nobody
    # to tell of one declined.
    allocation, requests, _ = _allocate(state, batch, state.market_prices, rates, at, loose=loose)
    return _route_requests(
        evolve(state, allocation=allocation),
        event,
        batch,
        requests,
        StaticFill(FillStatus.FULL_FILL, None),
        rates,
        rest=True,
        at=at,
    )
