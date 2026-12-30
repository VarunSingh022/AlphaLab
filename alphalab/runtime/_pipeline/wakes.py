"""The timers strategies ask for, kept until they are due (v4.5, ADR-0109).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.instant import NANOSECONDS_PER_SECOND, Instant, just_after
from alphalab.execution.feedback import Wake
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.strategy.events import Intent, IntentKind


def _wakes_asked(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], at: float
) -> ExecutionPipelineState:
    """Keep the timer each :attr:`~alphalab.strategy.events.IntentKind.WAKE` asks for.

    One to a name: another of a strategy's own replaces it, and one of zero seconds withdraws
    it. In the order they are due, and of two at one instant in the order they were asked.
    """

    for intent in intents:
        if intent.kind is IntentKind.WAKE:
            break
    else:
        return state
    held = state.execution.wakes
    for intent in intents:
        if intent.kind is not IntentKind.WAKE:
            continue
        named = (intent.strategy_id, intent.instrument)
        held = tuple(each for each in held if (each.strategy_id, each.name) != named)
        if intent.target:
            held = (*held, Wake(*named, _after(at, intent.target)))
    held = tuple(sorted(held, key=lambda each: each.at))
    return evolve(state, execution=evolve(state.execution, wakes=held))


def _after(at: float, seconds: Decimal) -> float:
    """``seconds`` after ``at``, counted as ``at`` is, and always later than it."""

    if type(at) is Instant:
        counted = ACCOUNTING_CONTEXT.multiply(seconds, Decimal(NANOSECONDS_PER_SECOND))
        whole = int(counted.to_integral_value(rounding=ROUND_CEILING))
        return Instant(nanoseconds=at.nanoseconds + whole)
    return max(at + float(seconds), just_after(at))
