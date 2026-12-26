"""Capital divided among a run's strategies by the one its budget names (v4.4, ADR-0096).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.exceptions import AllocationValidationError
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.runtime._pipeline.model import ContextFactory, ExecutionPipelineState
from alphalab.runtime.context_views import CapitalView
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.engine import StrategyEngine
from alphalab.strategy.events import CapitalRefused, Intent, IntentKind, StrategyInboundEvent


def _capital_requested(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], timestamp: float
) -> ExecutionPipelineState:
    """Give each member what the capital instructions among ``intents`` state, in their order.

    Each that changes an amount is recorded in the allocation's log, and each the
    budget does not allow in the strategies', as a
    :class:`~alphalab.strategy.events.CapitalRefused`.
    """

    # any() over the intents, in order, without a generator (v4.3, WS-15, TD-144).
    for intent in intents:
        if intent.kind is IntentKind.CAPITAL:
            break
    else:
        return state
    current = state
    for intent in intents:
        if intent.kind is not IntentKind.CAPITAL:
            continue
        try:
            allocation = AllocationEngine.set_strategy_capital(
                current.allocation,
                intent.instrument,
                intent.target,
                timestamp,
                allocator=intent.strategy_id,
            )
        except AllocationValidationError as refusal:
            strategy = current.strategy
            refused = CapitalRefused(
                str(new_id()),
                timestamp,
                intent.strategy_id,
                intent.instrument,
                intent.target,
                str(refusal),
            )
            current = evolve(
                current,
                strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ()),
            )
            continue
        current = evolve(current, allocation=allocation)
    return current


def _asked_in_turn(
    state: ExecutionPipelineState,
    event: StrategyInboundEvent,
    contexts: ContextFactory,
    timestamp: float,
) -> tuple[ExecutionPipelineState, tuple[Intent, ...], tuple[Intent, ...]]:
    """Dispatch ``event`` to the strategy that divides the capital, then to the others.

    What the first sets is in force before any other is asked, so each reads in
    its context the amount its answer is sized against, wherever either stands in
    the run's order. Returns the state, everything the strategies asked for, and
    what of it is still to carry out: all but the capital the allocator set.
    """

    allocator = state.allocation.budget.allocator
    strategy, first = StrategyEngine.process_event(
        state.strategy, event, contexts, timestamp, only=allocator
    )
    current = _capital_requested(evolve(state, strategy=strategy), first, timestamp)
    divided = current.allocation

    def after(strategy_id: str) -> StrategyContext:
        return evolve(contexts(strategy_id), capital=CapitalView(divided, strategy_id))

    strategy, rest = StrategyEngine.process_event(
        current.strategy, event, after, timestamp, skip=allocator
    )
    still = tuple(intent for intent in first if intent.kind is not IntentKind.CAPITAL)
    return evolve(current, strategy=strategy), (*first, *rest), (*still, *rest)
