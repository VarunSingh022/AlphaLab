"""Instant deliveries and the feedback a step owes its strategies.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from uuid import UUID

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after
from alphalab.common.instant import instant_key
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.core.order_request import OrderRequest
from alphalab.execution.feedback import OrderNews
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillPolicy, StaticFill
from alphalab.execution.report import ExecutionReport
from alphalab.market.events import MarketEvent
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderStatus
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.alternatives import _GAVE_WAY
from alphalab.runtime._pipeline.amendments import _instructions_requested
from alphalab.runtime._pipeline.capital import _asked_in_turn
from alphalab.runtime._pipeline.common import (
    _ATTRIBUTION_QUANTUM,
    _NO_ROUTING,
    _PACKAGE,
    _UNPAID,
    _limits_passed,
    _Routed,
    _with_untold,
)
from alphalab.runtime._pipeline.context import _populate_context
from alphalab.runtime._pipeline.exercises import _instructed_at_the_end
from alphalab.runtime._pipeline.model import (
    ContextFactory,
    ExecutionPipelineState,
    ExecutionRouting,
)
from alphalab.runtime._pipeline.routing import _allocate, _route_requests
from alphalab.runtime._pipeline.working import _end_unfilled
from alphalab.strategy.engine import StrategyEngine
from alphalab.strategy.events import (
    ChildFillReceived,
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
    to: tuple[str, ...] | None = None,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
    """:func:`_dispatch_instant`, and what became of orders since the last step told after it."""

    current, intents, orders = _dispatch_instant(state, event, last, context_factory, rates, to)
    if not current.execution.untold or last is None:
        return current, intents, orders
    current, answers, placed = _told(current, last, context_factory, rates, event.timestamp)
    return current, (*intents, *answers), (*orders, *placed)


def _dispatch_instant(
    state: ExecutionPipelineState,
    event: TimerEvent | SliceClosed | ObservationReceived,
    last: MarketEvent | None,
    context_factory: ContextFactory,
    rates: FxRates,
    to: tuple[str, ...] | None = None,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
    """Dispatch an instant that is not a market observation, and place what it asks for.

    A timer, a slice and an observation alike: the strategies see the book as it stands at
    ``event``'s instant, their orders rest until each asset's next event, and
    what becomes of the orders is fed back as for any step. With no event
    published there is no price to size or judge an order by; the intents are
    reported and nothing is placed.

    ``to`` names the strategies it is for, and they alone receive it: the timer one asked
    for, a publication's subscribers (v4.5, ADR-0109). ``None`` is whoever subscribes.
    """

    at = event.timestamp
    populated = _populate_context(context_factory, state, rates, at)
    if to is not None:
        addressed = [(strategy_id, event) for strategy_id in to]
        strategy, intents = StrategyEngine.deliver(
            state.strategy, addressed, populated, at, asked=True
        )
        current, pending = evolve(state, strategy=strategy), intents
    elif state.allocation.budget.allocator:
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
    # An amendment or a package placed here is told of as any order is, and until v4.5 was not
    # where nothing else was asked for (V45-F103).
    if last is None or not (ordered or amended.orders or amended.dropped or amended.refused):
        current = _instructed_at_the_end(current, intents, at, rates)
        return (
            evolve(current, id_position=id_position_after(current.id_position)),
            intents,
            amended.orders,
        )

    contributions_before = current.allocation.contributions
    records_before = len(current.trade_records)
    policy = StaticFill(FillStatus.FULL_FILL, None)
    routed = amended
    requests: tuple[OrderRequest, ...] = ()
    if ordered:
        allocation, requests, declined = _allocate(
            current, ordered, current.market_prices, rates, at
        )
        current = evolve(current, allocation=allocation)
        current, placed = _route_requests(
            current, last, ordered, requests, policy, rates, rest=True, at=at
        )
        routed = amended.then(placed).then(_Routed(refused=declined))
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


def _tags_by(contributions: tuple[StrategyContribution, ...]) -> Mapping[str, tuple[str, ...]]:
    """What each strategy called its requests for an order, those that named one (ADR-0125)."""

    return {each.strategy_id: each.tags for each in contributions if each.tags}


def _fill_told(
    order: OMSOrder, report: ExecutionReport, contributions: tuple[StrategyContribution, ...]
) -> list[tuple[str, StrategyInboundEvent]]:
    """``report``, a fill of ``order``, to each strategy that asked for it, with its share."""

    signed = report.fill_quantity if order.side is OMSSide.BUY else -report.fill_quantity
    tags = _tags_by(contributions)
    return [
        (
            strategy_id,
            FillEvent(
                f"fill:{report.execution_id}:{strategy_id}",
                report.timestamp,
                report.order_id,
                report.asset_id,
                report.fill_quantity,
                report.fill_price,
                side=order.side.value,
                attributed_quantity=share,
                execution_id=report.execution_id,
                package_id=order.metadata.get(_PACKAGE, ""),
                tags=tags.get(strategy_id, ()),
            ),
        )
        for strategy_id, share in split_by_contribution(signed, contributions, _ATTRIBUTION_QUANTUM)
    ]


def _crossing_told(
    cross_id: str,
    asset_id: str,
    price: Decimal,
    contributions: tuple[StrategyContribution, ...],
    instant: float,
) -> list[tuple[str, StrategyInboundEvent]]:
    """What each strategy took of another, told to it as a fill of its own (ADR-0133)."""

    return [
        (
            each.strategy_id,
            FillEvent(
                f"fill:{cross_id}:{each.strategy_id}",
                instant,
                cross_id,
                asset_id,
                each.quantity.copy_abs(),
                price,
                side=(OMSSide.BUY if each.quantity > 0 else OMSSide.SELL).value,
                attributed_quantity=each.quantity,
                execution_id=cross_id,
                tags=each.tags,
            ),
        )
        for each in contributions
    ]


def _child_fill_told(
    parent: OMSOrder,
    child_id: str,
    report: ExecutionReport,
    contributions: tuple[StrategyContribution, ...],
) -> list[tuple[str, StrategyInboundEvent]]:
    """``report``, a fill of ``parent``'s child, to each strategy that asked for the parent."""

    signed = report.fill_quantity if parent.side is OMSSide.BUY else -report.fill_quantity
    tags = _tags_by(contributions)
    return [
        (
            strategy_id,
            ChildFillReceived(
                f"child-fill:{report.execution_id}:{strategy_id}",
                report.timestamp,
                child_id=child_id,
                parent_order_id=report.order_id,
                instrument=report.asset_id,
                fill_quantity=report.fill_quantity,
                fill_price=report.fill_price,
                side=parent.side.value,
                attributed_quantity=share,
                execution_id=report.execution_id,
                tags=tags.get(strategy_id, ()),
            ),
        )
        for strategy_id, share in split_by_contribution(signed, contributions, _ATTRIBUTION_QUANTUM)
    ]


def _order_told(
    order: OMSOrder,
    contributions: tuple[StrategyContribution, ...],
    instant: float,
    reason: str = "",
    kind: str = "order",
) -> list[tuple[str, StrategyInboundEvent]]:
    """Where ``order`` stands at ``instant``, to each strategy that asked for it.

    ``kind`` begins the event's identity: what a step did to an order, what came between
    two and what was refused of it may all be told at one instant.
    """

    order_id = str(order.order_id.value)
    return [
        (
            contribution.strategy_id,
            OrderEvent(
                f"{kind}:{order_id}:{instant_key(instant)}:{contribution.strategy_id}",
                instant,
                order_id,
                order.asset_id,
                order.status.value,
                reason,
                quantity=order.quantity,
                filled_quantity=order.filled_quantity,
                package_id=order.metadata.get(_PACKAGE, ""),
                tags=contribution.tags,
            ),
        )
        for contribution in contributions
    ]


def _why_ended(order: OMSOrder) -> str:
    """Why the run itself withdrew ``order``: for its alternative's sake, or for want of cash."""

    if order.is_open:
        return ""
    if _GAVE_WAY in order.metadata:
        return "An alternative to it filled."
    return order.metadata.get(_UNPAID, "")


def _refusal_told(
    order_id: str,
    asset_id: str,
    contributions: tuple[StrategyContribution, ...],
    instant: float,
    reason: str,
    breached: tuple[tuple[str, Decimal, Decimal], ...] = (),
) -> list[tuple[str, StrategyInboundEvent]]:
    """A request that never became an order, to each strategy that made it, and why."""

    return [
        (
            contribution.strategy_id,
            OrderEvent(
                f"order:{order_id}:{instant_key(instant)}:{contribution.strategy_id}",
                instant,
                order_id,
                asset_id,
                OrderStatus.REJECTED.value,
                reason,
                breached=breached,
                tags=contribution.tags,
            ),
        )
        for contribution in contributions
    ]


def _news_events(
    state: ExecutionPipelineState,
    news: tuple[OrderNews, ...],
    instant: float,
    kind: str = "news",
) -> tuple[tuple[str, StrategyInboundEvent], ...]:
    """``news`` of orders and requests, addressed (ADR-0098).

    Per order, in the order each was first heard of: its fills, and then where it
    stands, once -- what :func:`_feedback_events` says of an order a step touched. An
    order worked in children is told by its children's fills, and stands somewhere new
    only when it has ended.
    """

    heard: dict[str, list[OrderNews]] = {}
    for each in news:
        heard.setdefault(each.order_id, []).append(each)
    deliveries: list[tuple[str, StrategyInboundEvent]] = []
    for order_id, told in heard.items():
        if told[0].crossed is not None:
            deliveries.extend(
                _crossing_told(order_id, *told[0].crossed, told[0].contributions, instant)
            )
            continue
        if told[0].refused:
            deliveries.extend(
                _refusal_told(
                    order_id,
                    told[0].refused,
                    told[0].contributions,
                    instant,
                    told[0].reason,
                    told[0].breached,
                )
            )
            continue
        order = state.oms.orders.find(OrderId(UUID(order_id)))
        for each in told:
            if not each.execution_id:
                continue
            report = state.execution.reports[each.execution_id]
            deliveries.extend(
                _child_fill_told(order, each.child_id, report, each.contributions)
                if each.child_id
                else _fill_told(order, report, each.contributions)
            )
        if order.is_closed or not all(each.child_id for each in told):
            reason = next((each.reason for each in reversed(told) if each.reason), "")
            deliveries.extend(_order_told(order, told[-1].contributions, instant, reason, kind))
    return tuple(deliveries)


def _hears(strategies: StrategyRuntimeState) -> bool:
    """Whether any running strategy would be told what became of an order."""

    return _wants_feedback(strategies) or _wants_child_fills(strategies)


def _heard(
    state: ExecutionPipelineState,
    order_id: str,
    contributions: tuple[StrategyContribution, ...],
    *,
    execution_id: str = "",
    child_id: str = "",
    reason: str = "",
    refused: str = "",
    breached: tuple[tuple[str, Decimal, Decimal], ...] = (),
) -> ExecutionPipelineState:
    """``state`` with what became of an order kept for the strategies that asked for it.

    For whatever fills or ends an order outside a step, which tells of its own
    (ADR-0098). Nothing is kept when no running strategy would be told.
    """

    if not contributions or not _hears(state.strategy):
        return state
    news = OrderNews(order_id, contributions, execution_id, child_id, reason, refused, breached)
    return _with_untold(state, (*state.execution.untold, news))


def _passed(routed: _Routed) -> dict[str, tuple[tuple[str, Decimal, Decimal], ...]]:
    """The limits each request risk refused would have passed, by the request."""

    return {each.order_id: _limits_passed(each) for each in routed.decisions if not each.approved}


def _answers_heard(
    state: ExecutionPipelineState, answered: _Routed, requests: tuple[OrderRequest, ...]
) -> ExecutionPipelineState:
    """What became of the orders asked for from feedback, for the next step to tell.

    The step has told its strategies all it had to, and telling them of this now would
    be feedback of feedback. One refused is told why: a stop asked for behind a fill and
    refused left its strategy believing it stood, until v4.4 (V44-F60). One accepted,
    where a run simulates it, is told of at its instrument's next event, whose turn it
    has; an order at a venue has none, so that is told here too.
    """

    current = state
    if answered.refused and _hears(state.strategy):
        current = _with_untold(current, (*current.execution.untold, *answered.refused))
    passed = _passed(answered)
    for request, reason in answered.dropped:
        current = _heard(
            current,
            request.order_id,
            request.contributions,
            reason=reason,
            refused=request.asset_id,
            breached=passed.get(request.order_id, ()),
        )
    if answered.orders and state.config.routing is ExecutionRouting.EXTERNAL:
        asked = {request.order_id: request.contributions for request in requests}
        for order in answered.orders:
            named = str(order.order_id.value)
            current = _heard(current, named, asked.get(named, ()))
    return current


def _ended_between_records(
    state: ExecutionPipelineState, working: Iterable[OrderId], timestamp: float, reason: str
) -> ExecutionPipelineState:
    """Each of ``working`` withdrawn by what befell its instrument, and its strategies to be told.

    Until v4.4 they were not: an order good until cancelled was gone, and nothing said
    so (V44-F60).
    """

    current = state
    for order_id in working:
        named = str(order_id.value)
        asked = AllocationEngine.contributions_for(current.allocation, named)
        current = _end_unfilled(current, current.oms.orders.find(order_id), timestamp)
        current = _heard(current, named, asked, reason=reason)
    return current


def _told(
    state: ExecutionPipelineState,
    last: MarketEvent,
    context_factory: ContextFactory,
    rates: FxRates,
    at: float,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]:
    """What became of their orders told to the strategies at ``at``, and what they answer placed."""

    current, intents, _, answered = _deliver_feedback(
        state,
        last,
        context_factory,
        state.market_prices,
        rates,
        StaticFill(FillStatus.FULL_FILL, None),
        routed=_NO_ROUTING,
        requests=(),
        contributions_before={},
        records_before=len(state.trade_records),
        at=at,
    )
    current = _instructed_at_the_end(current, intents, at, rates)
    return (
        evolve(current, id_position=id_position_after(current.id_position)),
        intents,
        answered.orders,
    )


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
    currency this pipeline does not settle. Last, what was refused before there was
    a request (v4.4, ADR-0098): what allocation declined, and an amendment, a cancel
    or a package that could not be made.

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
            deliveries.extend(
                _fill_told(
                    order, report, fill_contributors.get(report.execution_id) or contributions
                )
            )
        deliveries.extend(_order_told(order, contributions, instant, _why_ended(order)))

    passed = _passed(routed)
    for request, reason in routed.dropped:
        deliveries.extend(
            _refusal_told(
                request.order_id,
                request.asset_id,
                request.contributions,
                instant,
                reason,
                passed.get(request.order_id, ()),
            )
        )
    if routed.refused:
        deliveries.extend(_news_events(state, routed.refused, instant, "refused"))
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

    What became of orders since they were last told, at a venue or between two
    records, comes first and is told once: it happened before anything the step did
    (ADR-0098).
    """

    instant = event.timestamp if at is None else at
    news: tuple[tuple[str, StrategyInboundEvent], ...] = ()
    if untold := state.execution.untold:
        news = _news_events(state, untold, instant) if _hears(state.strategy) else ()
        state = _with_untold(state, ())
    if not (routed.orders or routed.dropped or routed.refused or news):
        return state, (), (), _NO_ROUTING
    if not (news or _wants_feedback(state.strategy)):
        return state, (), (), _NO_ROUTING
    deliveries = (
        *news,
        *_feedback_events(state, instant, routed, requests, contributions_before, records_before),
    )
    if not deliveries:
        return state, (), (), _NO_ROUTING

    populated = _populate_context(context_factory, state, rates, instant)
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
        return _answers_heard(current, amended, ()), intents, (), amended

    current, feedback_requests, answered = _answered(
        current, event, ordered, amended, market_prices, rates, policy, instant
    )
    return current, intents, feedback_requests, answered


def _answered(
    state: ExecutionPipelineState,
    event: MarketEvent,
    ordered: tuple[Intent, ...],
    amended: _Routed,
    market_prices: Mapping[str, Decimal],
    rates: FxRates,
    policy: FillPolicy,
    instant: float,
) -> tuple[ExecutionPipelineState, tuple[OrderRequest, ...], _Routed]:
    """What the strategies asked for from feedback, placed to rest, and what of it was refused kept.

    ``amended`` is what their instructions came to, carried out before.
    """

    allocation, requests, declined = _allocate(state, ordered, market_prices, rates, instant)
    current, placed = _route_requests(
        evolve(state, allocation=allocation),
        event,
        ordered,
        requests,
        policy,
        rates,
        rest=True,
        at=instant,
    )
    answered = amended.then(placed).then(_Routed(refused=declined))
    return _answers_heard(current, answered, requests), requests, answered


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
wants_observation.__module__ = "alphalab.runtime.execution_pipeline"
