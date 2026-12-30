"""What a strategy tells the others, and when it asks to be woken (v4.5, ADR-0109).

A strategy publishes a value under a topic, and the strategies of its run that are subscribed to
observations of it are told in the same step, once everything else the step did is done. What
they answer rests until each asset's next event, as what any observation is answered with does.
And a strategy asks for a timer of its own, which its driver fires at the instant it named.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections import deque
from types import MappingProxyType

from alphalab.common.evolve import evolve
from alphalab.common.ids import id_position_after, new_id
from alphalab.market.events import MarketEvent
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.feedback import _deliver_instant
from alphalab.runtime._pipeline.model import ContextFactory, ExecutionPipelineState
from alphalab.strategy.events import (
    Intent,
    IntentKind,
    ObservationReceived,
    Publication,
    PublishRefused,
    TimerEvent,
)
from alphalab.strategy.protocol import defines_on_observation
from alphalab.strategy.state import StrategyStatus
from alphalab.strategy.subscription import Topic

type _Answered = tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[OMSOrder, ...]]


def _woken(
    state: ExecutionPipelineState, context_factory: ContextFactory, rates: FxRates
) -> _Answered:
    """Fire the first timer a strategy asked for: to it alone, whatever it is subscribed to."""

    wake, *left = state.execution.wakes
    current = evolve(state, execution=evolve(state.execution, wakes=tuple(left)))
    timer = TimerEvent(str(new_id()), wake.at, wake.name, "wake")
    last = current.market.events[-1] if len(current.market.events) else None
    return _deliver_instant(current, timer, last, context_factory, rates, to=(wake.strategy_id,))


def _published(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    last: MarketEvent | None,
    context_factory: ContextFactory,
    rates: FxRates,
    at: float,
) -> _Answered:
    """Tell what a step's strategies published, and what is published in answer; what they ask.

    In the order it was published, each to every other running strategy subscribed to it, in the
    run's order. An answer may be published and answered again, as far as there are strategies
    to pass it on: a chain longer than that goes round in a circle, and what would lengthen it
    is told to nobody and recorded as a :class:`~alphalab.strategy.events.PublishRefused`.
    """

    waiting = deque((intent, 1) for intent in intents if intent.kind is IntentKind.PUBLISH)
    if not waiting:
        return state, (), ()
    current = state
    answers: list[Intent] = []
    orders: list[OMSOrder] = []
    longest = len(state.strategy.strategies)
    while waiting:
        intent, links = waiting.popleft()
        if links > longest:
            current = _refused(
                current, intent, at,
                f"It answers {links - 1} publications made one for another in this step, as many "
                f"as the {longest} strategies of the run can pass on: they answer each other.",
            )  # fmt: skip
            continue
        said = Publication(
            intent.strategy_id,
            intent.instrument,
            intent.target,
            MappingProxyType(dict(intent.metadata)),
            at,
        )
        told = _told_of(current, said)
        if not told:
            continue
        event = ObservationReceived(str(new_id()), at, said.record_id, said.topic, said)
        current, asked, placed = _deliver_instant(
            current, event, last, context_factory, rates, to=told
        )
        answers.extend(asked)
        orders.extend(placed)
        waiting.extend((each, links + 1) for each in asked if each.kind is IntentKind.PUBLISH)
    return (
        evolve(current, id_position=id_position_after(current.id_position)),
        tuple(answers),
        tuple(orders),
    )


def _with_what_is_published(
    answered: _Answered,
    last: MarketEvent | None,
    context_factory: ContextFactory,
    rates: FxRates,
    at: float,
) -> _Answered:
    """A step's answer, with what its strategies published told and what that is answered with."""

    state, intents, orders = answered
    current, answers, rested = _published(state, intents, last, context_factory, rates, at)
    return current, (*intents, *answers), (*orders, *rested)


def _refused(
    state: ExecutionPipelineState, intent: Intent, at: float, reason: str
) -> ExecutionPipelineState:
    refused = PublishRefused(str(new_id()), at, intent.strategy_id, intent.instrument, reason)
    strategy = state.strategy
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    )


def _told_of(state: ExecutionPipelineState, said: Publication) -> tuple[str, ...]:
    """Who is told ``said``: every running strategy subscribed to it but the one that said it."""

    held = state.strategy.strategies
    return tuple(
        strategy_id
        for strategy_id in state.strategy.reach.reaching(Topic.OBSERVATIONS, said.topic)
        if strategy_id != said.strategy_id
        and held[strategy_id].status is StrategyStatus.RUNNING
        and defines_on_observation(held[strategy_id].instance)
    )
