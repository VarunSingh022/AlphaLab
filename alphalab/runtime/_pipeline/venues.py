"""A venue's sessions, latency and simulator, and how a resting order is treated.

The turns an order waits, the session a day order closes with, a stop's
trigger, a resting fill's price and limit, and when an order is killed.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from decimal import Decimal
from typing import Final

from alphalab.common.evolve import evolve
from alphalab.common.instant import read_instant
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.data.calendar import MAX_SESSION_SEARCH_DAYS
from alphalab.data.exceptions import DataValidationError
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillDecision, FillTiming, LatencyPricing
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.state import MarketState
from alphalab.oms.engine import OMSEngine
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.common import _READY_AT, _REST_TURNS, _REST_UNTIL, _SESSION_UNITS
from alphalab.runtime._pipeline.model import ExecutionPipelineState

#: Execution outcomes that produce no report: the order never trades, so its
#: reservation is released and its OMS order is closed out.
_NON_TRADING_STATUSES = (FillStatus.REJECTED, FillStatus.EXPIRED, FillStatus.NO_FILL)


def _resting(order: OMSOrder) -> bool:
    """Whether ``order`` is a remainder resting under a declared ``RestRemainder``."""

    return _REST_TURNS in order.metadata or _REST_UNTIL in order.metadata


def _rest_over(order: OMSOrder, timestamp: float) -> bool:
    """Whether a remainder resting by seconds reached its end before this turn."""

    until = order.metadata.get(_REST_UNTIL)
    return until is not None and timestamp >= read_instant(until)


#: Times in force whose orders end at their first attempt, whatever a
#: ``RestRemainder`` says (ADR-0060).
_IMMEDIATE: Final = frozenset({TimeInForce.IOC, TimeInForce.FOK})

#: Where an order kept from the market by its latency records the instant of
#: its first turn after it: the one turn that can be an arriving one (ADR-0060).
_FIRST_TURN: Final = "latency_first_turn_at"


def _await_latency(
    state: ExecutionPipelineState, order: OMSOrder, decided: float, now: float
) -> tuple[ExecutionPipelineState, OMSOrder | None]:
    """Hold ``order`` until its latency has passed, under ``POST_LATENCY_EVENT``.

    ``(state, None)`` -- the order goes on as it would -- under ``STAMP``, or
    when the latency model's draw puts it in the market by ``now``: a
    same-event order with no latency trades at its event, as it always has.
    """

    if state.config.latency_pricing is not LatencyPricing.POST_LATENCY_EVENT:
        return state, None
    model = _simulator_for(state, order).latency_model
    ready = decided + model.calculate(str(order.order_id.value), decided)
    if ready <= now:
        return state, None
    annotated = evolve(
        state, oms=OMSEngine.annotate(state.oms, order.order_id, {_READY_AT: repr(ready)})
    )
    return annotated, annotated.oms.orders.find(order.order_id)


def _ready(order: OMSOrder, timestamp: float) -> bool:
    """Whether ``order`` may meet the market at ``timestamp``: its latency has passed."""

    ready = order.metadata.get(_READY_AT)
    return ready is None or timestamp >= read_instant(ready)


#: The longest a month can be, in seconds: how early a monthly bar can have opened.
_LONGEST_MONTH: Final = 31 * 86_400.0


def _missed_open(
    state: ExecutionPipelineState, bar: Bar, before: MarketState, decided: float, since: float
) -> bool:
    """Whether ``bar`` opened before an order ``decided`` and in the market ``since`` was there.

    A bar shows its open and range for the whole of its interval, and an order
    is given them only when it was in the market for all of it. One that got
    there later -- placed at another instrument's event, at a quote or a finer
    bar, by a timer, or kept by its latency -- meets the bar's close alone
    (V44-F27, ADR-0060 section 1: a price from before the order was decided is
    none it could trade at). One placed as the bar closed was there for none of
    it.

    A bar opens when its interval starts, or at its asset's last bar of the same
    interval when that is later: a session's last bar can be shorter than the
    others. ``before`` is the market as it stood before the bar, which holds
    that one. A daily-or-longer bar opens with its session, by the calendar
    declared for the asset's listing venue; without one that states the day, an
    order decided inside the bar's interval is taken to have missed the open,
    since nothing says it had not passed. A latency is taken to be shorter than the break between
    sessions, so such a bar is judged by the decision (ADR-0060).
    """

    at, frame = bar.timestamp, bar.timeframe
    seconds = frame.seconds
    start = at - (frame.count * _LONGEST_MONTH if seconds is None else seconds)
    if since <= start:
        return False
    if since >= at:
        return True
    earlier = before.latest_bars.get(f"{bar.asset_id}_{frame.code}")
    if earlier is not None and start < earlier.timestamp < at:
        start = earlier.timestamp
    if frame.unit not in _SESSION_UNITS:
        return since > start
    if decided <= start:
        return False
    calendar = state.config.calendars.calendar_for(_listing_exchange(state, bar.asset_id))
    if calendar is None:
        return True
    try:
        opened = calendar.next_open(start)
    except DataValidationError:
        return True  # a day the calendar does not state: as without one
    return opened is None or opened >= at or decided > opened


def _arrives_late(
    state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent, before: MarketState
) -> bool:
    """Whether ``event`` is a bar of ``order``'s asset that opened before the order was there.

    There since it was placed; since its latency ended, when it has one; and, for
    a stop-limit, as the limit order it became, since it was triggered.
    """

    if not isinstance(event, BarClosed) or event.bar.asset_id != order.asset_id:
        return False
    decided = order.created_at
    if order.triggered_at is not None:
        decided = max(decided, order.triggered_at)
    ready = order.metadata.get(_READY_AT)
    since = decided if ready is None else max(decided, read_instant(ready))
    return _missed_open(state, event.bar, before, decided, since)


def _decided_at_close(state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent) -> bool:
    """Whether ``event`` is a bar that closed as ``order`` was decided, under ``NEXT_OPEN``.

    That bar's open is not the next one, and its close is the price the order
    was decided at: the order waits, and meets the bar that opens after it
    (V44-F27). Another instrument's bar of the same close, or a finer bar of its
    own, can place an order before this one arrives.
    """

    return (
        state.config.fill_timing is FillTiming.NEXT_OPEN
        and order.created_at >= event.timestamp
        and isinstance(event, BarClosed)
        and event.bar.asset_id == order.asset_id
    )


def _on_first_turn(order: OMSOrder) -> bool:
    """Whether ``order``'s latency kept it from the market, and it has had no turn since."""

    return _READY_AT in order.metadata and _FIRST_TURN not in order.metadata


def _first_turn(
    state: ExecutionPipelineState, order: OMSOrder, timestamp: float
) -> tuple[ExecutionPipelineState, OMSOrder]:
    """``order`` at its first turn after its latency, recorded as having had it (ADR-0060).

    Unchanged for an order its latency never kept, and for one already recorded:
    only the first turn can be an arriving one, whatever a later event's
    interval holds -- a coarser bar's, say.
    """

    if not _on_first_turn(order):
        return state, order
    oms = OMSEngine.annotate(state.oms, order.order_id, {_FIRST_TURN: repr(timestamp)})
    return evolve(state, oms=oms), oms.orders.find(order.order_id)


def _arrived_at(order: OMSOrder) -> float:
    """When ``order`` reached the market: when placed, or when its latency ended (ADR-0060)."""

    ready = order.metadata.get(_READY_AT)
    return order.created_at if ready is None else read_instant(ready)


def _latency_spent(state: ExecutionPipelineState) -> bool:
    """Whether a simulated fill is stamped at its event: its latency was spent waiting."""

    return state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT


def _session_bar(event: MarketEvent, asset_id: str) -> Bar | None:
    """The event's bar, when it is a daily-or-longer bar for ``asset_id``."""

    if (
        isinstance(event, BarClosed)
        and event.bar.asset_id == asset_id
        and event.bar.timeframe.unit in _SESSION_UNITS
    ):
        return event.bar
    return None


def _outside_session(state: ExecutionPipelineState, event: MarketEvent, asset_id: str) -> bool:
    """Whether ``event`` is an intraday bar outside its venue's sessions, under ``NEXT_OPEN``.

    Only with a calendar declared for ``asset_id``'s listing venue, or a default
    one: without it every bar is in session, as every run before ADR-0060
    assumed. A daily, weekly or monthly bar is a session, and always in one. An
    intraday bar is in session when one window of the trading day its interval
    starts in holds the whole interval, from its start to its stamp
    (ADR-0060 section 2).
    """

    if state.config.fill_timing is not FillTiming.NEXT_OPEN or not isinstance(event, BarClosed):
        return False
    bar = event.bar
    seconds = bar.timeframe.seconds
    if bar.timeframe.unit in _SESSION_UNITS or seconds is None:
        return False
    calendar = state.config.calendars.calendar_for(_listing_exchange(state, asset_id))
    if calendar is None:
        return False
    start = bar.timestamp - seconds
    day = calendar.trading_day_of(start)
    if day is None:
        return True
    return not any(
        opened <= start and bar.timestamp <= closed
        for opened, closed in calendar.session_windows_on(day)
    )


def _has_session_bars(market: MarketState, asset_id: str) -> bool:
    """Whether the run has published a daily-or-longer bar for ``asset_id``."""

    return any(
        f"{asset_id}_{interval.code}" in market.latest_bars
        for interval in (TimeFrame.D1, TimeFrame.W1, TimeFrame.MN1)
    )


def _needs_session_close(terms: OrderTerms) -> bool:
    """Whether a simulated order on these terms expires at a session close nobody stated."""

    return terms.rests and terms.time_in_force is TimeInForce.DAY and terms.expire_at is None


def _listing_exchange(state: ExecutionPipelineState, asset_id: str) -> str | None:
    """The venue ``asset_id`` is listed on, when the run's registry holds it."""

    instruments = state.config.instruments
    record = None if instruments is None else instruments.record_for(asset_id)
    return None if record is None else record.exchange


def _day_order_close(
    state: ExecutionPipelineState, asset_id: str, instant: float
) -> tuple[float | None, str | None]:
    """When a simulated day order in ``asset_id`` placed at ``instant`` expires, or why
    it cannot be said: ``(close, None)`` or ``(None, refusal)`` (EXE-010).

    The close is the last of the trading day the order is good for, by the
    declared calendar of the asset's listing venue
    (:meth:`~alphalab.data.calendar.MarketCalendar.day_order_expiry`).
    """

    exchange = _listing_exchange(state, asset_id)
    calendar = state.config.calendars.calendar_for(exchange)
    if calendar is None:
        venue = (
            "its listing venue is not known"
            if exchange is None
            else f"its listing venue {exchange} has no calendar declared"
        )
        return None, (
            f"A day order rests until its trading day ends, and {venue}: declare the "
            "calendar on ExecutionPipelineConfig.calendars, state the close as expire_at, "
            "or use GTC or GTD."
        )
    close = calendar.day_order_expiry(instant)
    if close is None:
        return None, (
            f"A day order rests until its trading day ends, and calendar "
            f"{calendar.calendar_id} declares no session within "
            f"{MAX_SESSION_SEARCH_DAYS} days of {instant!r}."
        )
    return close, None


def _kills(order: OMSOrder, decision: FillDecision) -> bool:
    """Whether a fill-or-kill order must be killed rather than filled as decided."""

    if order.time_in_force is not TimeInForce.FOK:
        return False
    if decision.status not in (FillStatus.FULL_FILL, FillStatus.PARTIAL_FILL):
        return True
    quantity = decision.quantity if decision.quantity is not None else order.remaining_quantity
    return quantity < order.remaining_quantity


def _stop_price_reached(
    order: OMSOrder, event: MarketEvent, market_price: Decimal, *, price_alone: bool
) -> Decimal | None:
    """The price a stop order executes against at ``event``, or ``None`` if not reached.

    A buy stop is reached when the market trades at or above its stop, a sell
    stop at or below. An order meeting the market at the event it was placed
    on, or at a bar that opened before it was there, sees that event's price
    alone (``price_alone``); a resting order sees everything the event shows --
    a bar's whole range -- and a bar that opened beyond the stop fills the stop
    at the open, where the market actually was.
    """

    stop = order.stop_price
    assert stop is not None  # a stop order names its stop
    buy = order.side is OMSSide.BUY
    if not price_alone and isinstance(event, BarClosed):
        bar = event.bar
        if buy and bar.high >= stop:
            return max(bar.open, stop)
        if not buy and bar.low <= stop:
            return min(bar.open, stop)
        return None
    if isinstance(event, QuoteReceived):
        # The side a stop order would take once triggered.
        observed = event.quote.ask if buy else event.quote.bid
    else:
        observed = market_price
    reached = observed >= stop if buy else observed <= stop
    return market_price if reached else None


def _resting_fill_price(
    order: OMSOrder, event: MarketEvent, *, late: bool = False
) -> Decimal | None:
    """The price a resting limit order fills at, at ``event``, or ``None`` if not reached.

    It fills at its own limit when the market trades through it -- the resting
    order was the liquidity there -- and at a bar's open when the bar opened
    beyond it, which is a better price the market genuinely offered. At a bar
    that opened before the order was there (``late``) only the bar's close is
    one the order was in the market for, and a close at or through the limit
    fills it there.
    """

    limit = order.limit_price
    assert limit is not None  # a limit order names its limit
    buy = order.side is OMSSide.BUY
    if isinstance(event, QuoteReceived):
        quote = event.quote
        crossed = quote.ask <= limit if buy else quote.bid >= limit
        return limit if crossed else None
    if isinstance(event, BarClosed):
        bar = event.bar
        if late:
            crossed = bar.close <= limit if buy else bar.close >= limit
            return limit if crossed else None
        if buy:
            return min(bar.open, limit) if bar.low <= limit else None
        return max(bar.open, limit) if bar.high >= limit else None
    if isinstance(event, TickReceived | TradeReceived):
        price = event.tick.price
        crossed = price <= limit if buy else price >= limit
        return limit if crossed else None
    return None


def _within_limit(order: OMSOrder, price: Decimal) -> bool:
    limit = order.limit_price
    assert limit is not None
    return price <= limit if order.side is OMSSide.BUY else price >= limit


def _opening(state: ExecutionPipelineState, order: OMSOrder, event: MarketEvent) -> Decimal | None:
    """The open a market order's turn at a bar takes under ``NEXT_OPEN``, or ``None``.

    ``None`` -- the event's own price -- under any other timing, and at any
    event other than a bar of the order's asset: a quote, trade or tick has no
    open (ADR-0060 section 1).
    """

    if (
        state.config.fill_timing is FillTiming.NEXT_OPEN
        and isinstance(event, BarClosed)
        and event.bar.asset_id == order.asset_id
    ):
        return event.bar.open
    return None


def _within_queue(
    decision: FillDecision, order: OMSOrder, cap: Decimal, whole_units: bool
) -> FillDecision:
    """``decision`` held to what a queue model allows, in whole units when the run trades them."""

    if decision.status not in (FillStatus.FULL_FILL, FillStatus.PARTIAL_FILL):
        return decision
    quantity = order.remaining_quantity if decision.quantity is None else decision.quantity
    if quantity <= cap:
        return decision
    allowed = cap.to_integral_value(rounding=decimal.ROUND_DOWN) if whole_units else cap
    if allowed <= Decimal("0"):
        return FillDecision(FillStatus.NO_FILL, None)
    return FillDecision(FillStatus.PARTIAL_FILL, allowed)


#: Where an order records the venue it was routed to, how that venue was chosen
#: -- by its terms, the run's router or its listing venue -- and when, in its
#: metadata: the routing record, which every snapshot carries (ADR-0061).
_VENUE: Final = "venue"

_VENUE_BY: Final = "venue_by"

_VENUE_AT: Final = "venue_at"


def _simulator_for(state: ExecutionPipelineState, order: OMSOrder) -> ExecutionSimulator:
    """The simulator ``order``'s fills are priced and stamped by: its venue's, or the run's."""

    venue = order.metadata.get(_VENUE)
    return state.config.simulator if venue is None else state.config.venues[venue].simulator
