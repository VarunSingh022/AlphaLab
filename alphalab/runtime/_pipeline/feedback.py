"""Instant deliveries and the feedback a step owes its strategies.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after
from alphalab.common.instant import instant_key
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.core.order_request import OrderRequest
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillPolicy, StaticFill
from alphalab.execution.report import ExecutionReport
from alphalab.market.events import MarketEvent
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderStatus
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.amendments import _instructions_requested
from alphalab.runtime._pipeline.capital import _asked_in_turn
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM, _NO_ROUTING, _PACKAGE, _Routed
from alphalab.runtime._pipeline.context import _populate_context
from alphalab.runtime._pipeline.exercises import _instructed_at_the_end
from alphalab.runtime._pipeline.model import ContextFactory, ExecutionPipelineState
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.strategy.engine import StrategyEngine
from alphalab.strategy.events import (
    FillEvent,
    Intent,
    ObservationReceived,
    OrderEvent,
    SliceClosed,
    StrategyInboundEvent,
    TimerEvent,
)
from alphalab.strategy.protocol import defines_on_child_fill, defines_on_observation
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from alphalab.strategy.state import StrategyStatus
from alphalab.strategy.subscription import Topic, market_topic


def _deliver_instant(
    state: ExecutionPipelineState,
    event: TimerEvent | SliceClosed | ObservationReceived,
    last: MarketEvent | None,
    context_factory: ContextFactory,
    rates: FxRates,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
    """Dispatch an instant that is not a market observation, and place what it asks for.

    A timer, a slice and an observation alike: the strategies see the book as it stands at
    ``event``'s instant, their orders rest until each asset's next event, and
    what becomes of the orders is fed back as for any step. With no event
    published there is no price to size or judge an order by; the intents are
    reported and nothing is placed.
    """

    at = event.timestamp
    populated = _populate_context(
        context_factory,
        portfolio=state.portfolio,
        risk=state.risk,
        market=state.market,
        market_prices=state.market_prices,
        oms=state.oms,
        allocation=state.allocation,
        instruments=state.config.instruments,
        reopened=state.execution.reopened,
        window=state.config.retention.market_history,
        as_of=at,
    )
    if state.allocation.budget.allocator:
        current, intents, pending = _asked_in_turn(state, event, populated, at)
    else:
        strategy, intents = StrategyEngine.process_event(state.strategy, event, populated, at)
        current, pending = evolve(state, strategy=strategy), intents
    current, ordered, amended = _instructions_requested(
        current,
        pending,
        at,
        event=last,
        policy=StaticFill(FillStatus.FULL_FILL, None),
        rates=rates,
        rest=True,
    )
    if not ordered or last is None:
        current = _instructed_at_the_end(current, intents, at, rates)
        return evolve(current, id_position=id_position_after(current.id_position)), intents, ()

    contributions_before = current.allocation.contributions
    records_before = len(current.trade_records)
    allocation, requests = _allocate(current, ordered, current.market_prices, rates, at)
    current = evolve(current, allocation=allocation)
    policy = StaticFill(FillStatus.FULL_FILL, None)
    current, routed = _route_requests(
        current, last, ordered, requests, policy, rates, rest=True, at=at
    )
    routed = amended.then(routed)
    current, feedback_intents, _, feedback = _deliver_feedback(
        current,
        last,
        context_factory,
        current.market_prices,
        rates,
        policy,
        routed=routed,
        requests=requests,
        contributions_before=contributions_before,
        records_before=records_before,
        at=at,
    )
    current = _instructed_at_the_end(current, (*intents, *feedback_intents), at, rates)
    return (
        evolve(current, id_position=id_position_after(current.id_position)),
        (*intents, *feedback_intents),
        routed.then(feedback).orders,
    )


def wants_observation(strategies: StrategyRuntimeState, subject: str) -> bool:
    """Whether any running strategy accepts an observation about ``subject`` and defines
    ``on_observation`` (ledger OFE-009).

    What decides whether delivering one does anything at all: a run none of
    whose strategies would act on it builds no context and dispatches nothing.
    """

    held = strategies.strategies
    return any(
        held[strategy_id].status is StrategyStatus.RUNNING
        and defines_on_observation(held[strategy_id].instance)
        for strategy_id in strategies.reach.reaching(Topic.OBSERVATIONS, subject)
    )


def _instant_assets(events: AppendOnlyLog[MarketEvent], at: float) -> tuple[str, ...]:
    """The assets the events at instant ``at`` were about, sorted.

    Read backwards from the newest event by index, so the cost is the
    instant's own events and never the run's history -- iterating the log in
    reverse would copy all of it.
    """

    assets: set[str] = set()
    index = len(events) - 1
    while index >= 0 and events[index].timestamp == at:
        topic = market_topic(events[index])
        if topic is not None:
            assets.add(topic[1])
        index -= 1
    return tuple(sorted(assets))


def _wants_child_fills(strategies: StrategyRuntimeState) -> bool:
    """Whether a running strategy subscribed to child fills defines ``on_child_fill`` (ADR-0061)."""

    held = strategies.strategies
    # any() over the reach, in its order, without the generator (v4.3, WS-15, TD-144).
    for strategy_id in strategies.reach.reaching(Topic.CHILD_FILLS):
        if held[strategy_id].status is StrategyStatus.RUNNING and defines_on_child_fill(
            held[strategy_id].instance
        ):
            return True
    return False


def _wants_feedback(strategies: StrategyRuntimeState) -> bool:
    """Whether any running strategy subscribed to fills or to orders."""

    held = strategies.strategies
    reach = strategies.reach
    # any() over both topics' reach, in order, without the generator (v4.3, WS-15,
    # TD-144): asked of every record.
    for topic in (Topic.FILLS, Topic.ORDERS):
        for strategy_id in reach.reaching(topic):
            if held[strategy_id].status is StrategyStatus.RUNNING:
                return True
    return False


def _contributors(
    order_id: str,
    before: Mapping[str, tuple[StrategyContribution, ...]],
    state: ExecutionPipelineState,
    requests: Mapping[str, OrderRequest],
) -> tuple[StrategyContribution, ...]:
    """Who asked for ``order_id``: the ledger as the step found it, as it left it, or the request.

    An order the step took terminal has had its ledger entry retired, so the
    ledger *before* the step answers for an order placed earlier, and the
    request itself for one placed and finished within the step.
    """

    found = before.get(order_id)
    if found:
        return found
    found = state.allocation.contributions.get(order_id)
    if found:
        return found
    request = requests.get(order_id)
    return request.contributions if request is not None else ()


def _feedback_events(
    state: ExecutionPipelineState,
    instant: float,
    routed: _Routed,
    requests: tuple[OrderRequest, ...],
    contributions_before: Mapping[str, tuple[StrategyContribution, ...]],
    records_before: int,
) -> tuple[tuple[str, StrategyInboundEvent], ...]:
    """Every fill and order event the step owes, addressed, in a fixed order.

    Per order the step touched, in the order it touched them: each of its fills
    -- to every strategy that asked for the order, with that strategy's share --
    and then one :class:`~alphalab.strategy.events.OrderEvent` with the status
    the order ended the step in. Then one ``"rejected"`` order event for each
    request that never became an order: refused by risk, unpriced, or in a
    currency this pipeline does not settle.

    Identities are derived from what they describe, never drawn from the run's
    identifier stream, so delivering feedback moves no other identifier.
    """

    by_request = {request.order_id: request for request in requests}
    fill_contributors = {
        record.trade_id: record.contributions for record in state.trade_records[records_before:]
    }
    reports_by_order: dict[str, list[ExecutionReport]] = {}
    for report in routed.reports:
        reports_by_order.setdefault(report.order_id, []).append(report)

    deliveries: list[tuple[str, StrategyInboundEvent]] = []
    seen: set[str] = set()
    for touched in routed.orders:
        order_id = str(touched.order_id.value)
        if order_id in seen:
            continue
        seen.add(order_id)
        order = state.oms.orders.find(touched.order_id)
        contributions = _contributors(order_id, contributions_before, state, by_request)
        for report in reports_by_order.get(order_id, ()):
            signed = report.fill_quantity if order.side is OMSSide.BUY else -report.fill_quantity
            shares = split_by_contribution(
                signed,
                fill_contributors.get(report.execution_id) or contributions,
                _ATTRIBUTION_QUANTUM,
            )
            for strategy_id, share in shares:
                deliveries.append(
                    (
                        strategy_id,
                        FillEvent(
                            f"fill:{report.execution_id}:{strategy_id}",
                            report.timestamp,
                            order_id,
                            report.asset_id,
                            report.fill_quantity,
                            report.fill_price,
                            side=order.side.value,
                            attributed_quantity=share,
                            execution_id=report.execution_id,
                            package_id=order.metadata.get(_PACKAGE, ""),
                        ),
                    )
                )
        for contribution in contributions:
            deliveries.append(
                (
                    contribution.strategy_id,
                    OrderEvent(
                        f"order:{order_id}:{instant_key(instant)}:{contribution.strategy_id}",
                        instant,
                        order_id,
                        order.asset_id,
                        order.status.value,
                        quantity=order.quantity,
                        filled_quantity=order.filled_quantity,
                        package_id=order.metadata.get(_PACKAGE, ""),
                    ),
                )
            )

    for request, reason in routed.dropped:
        for contribution in request.contributions:
            deliveries.append(
                (
                    contribution.strategy_id,
                    OrderEvent(
                        f"order:{request.order_id}:{instant_key(instant)}:{contribution.strategy_id}",
                        instant,
                        request.order_id,
                        request.asset_id,
                        OrderStatus.REJECTED.value,
                        reason,
                    ),
                )
            )
    return tuple(deliveries)


def _deliver_feedback(
    state: ExecutionPipelineState,
    event: MarketEvent,
    context_factory: ContextFactory,
    market_prices: Mapping[str, Decimal],
    rates: FxRates,
    policy: FillPolicy,
    *,
    routed: _Routed,
    requests: tuple[OrderRequest, ...],
    contributions_before: Mapping[str, tuple[StrategyContribution, ...]],
    records_before: int,
    at: float | None = None,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OrderRequest, ...], _Routed]:
    """Deliver the step's fills and order events, and route what the strategies answer.

    The strategies see the book as the step leaves it -- after every fill -- and
    what they ask for goes through allocation, risk and the OMS like any intent,
    as orders that rest until their asset's next event (see
    :func:`_route_requests`). Nothing is built when no running strategy
    subscribed to fills or orders, or the step touched no order.
    """

    instant = event.timestamp if at is None else at
    if not (routed.orders or routed.dropped):
        return state, (), (), _NO_ROUTING
    if not _wants_feedback(state.strategy):
        return state, (), (), _NO_ROUTING
    deliveries = _feedback_events(
        state, instant, routed, requests, contributions_before, records_before
    )
    if not deliveries:
        return state, (), (), _NO_ROUTING

    populated = _populate_context(
        context_factory,
        portfolio=state.portfolio,
        risk=state.risk,
        market=state.market,
        market_prices=market_prices,
        oms=state.oms,
        allocation=state.allocation,
        instruments=state.config.instruments,
        reopened=state.execution.reopened,
        window=state.config.retention.market_history,
        as_of=instant,
    )
    strategy, intents = StrategyEngine.deliver(state.strategy, deliveries, populated, instant)
    current, ordered, amended = _instructions_requested(
        evolve(state, strategy=strategy),
        intents,
        instant,
        event=event,
        policy=policy,
        rates=rates,
        rest=True,
    )
    if not ordered:
        # Exercise instructions, if any, are the caller's to apply (FUT-014).
        return current, intents, (), amended

    allocation, feedback_requests = _allocate(current, ordered, market_prices, rates, instant)
    current = evolve(current, allocation=allocation)
    current, feedback = _route_requests(
        current, event, ordered, feedback_requests, policy, rates, rest=True, at=instant
    )
    return current, intents, feedback_requests, amended.then(feedback)


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
wants_observation.__module__ = "alphalab.runtime.execution_pipeline"
