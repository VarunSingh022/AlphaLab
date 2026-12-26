"""What a strategy instructs is carried out whichever hook it answers from (v4.4, V44-F52).

A strategy answers in a market event, a slice, a timer, an observation, the fills and
orders it is told of, and its own shutdown. An instruction -- a cancel, an amend, a
package, an exercise, an election, a member's capital -- is not an order, and each step
that asks a strategy anything has to carry it out. Until v4.4.0 three of them did not
carry out an election: one returned from ``on_slice``, ``on_timer`` or ``on_observation``
left no record, and the holder was given the action's default; nor did a strategy's
shutdown.

Every instruction is made here from every hook, and each must leave what it did.
"""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal
from types import ModuleType
from typing import Any

import pytest

from alphalab.allocation import AllocationRejected
from alphalab.alt_data import (
    ExternalObservation,
    ObservationSource,
    build_observation_set,
    delivery_schedule,
)
from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.common.point_in_time import AvailabilityBasis, PointInTimeStamp, VisibilityRule
from alphalab.execution import FillTiming
from alphalab.oms.status import OrderStatus
from alphalab.runtime import execution_pipeline
from alphalab.runtime._pipeline import capital, feedback
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import (
    ElectionMade,
    ExerciseRefused,
    Intent,
    IntentKind,
    Leg,
    TimerEvent,
)
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family
from tests.integration.harness import context_factory, equity, quote

D = Decimal
HELD, OTHER = equity("HELD"), equity("OTHER")
#: What the strategy leaves resting from its first quote: a bid no price here reaches.
BID = OrderTerms.limit(D("50"), TimeInForce.GTC)

INSTRUCTIONS: dict[str, Callable[[float], Intent]] = {
    "cancel": lambda at: Intent(SID, HELD.asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL),
    "amend": lambda at: Intent(
        SID, HELD.asset_id, D(4), timestamp=at, kind=IntentKind.AMEND, terms=BID
    ),
    "package": lambda at: Intent(
        SID,
        "PAIR",
        D(3),
        timestamp=at,
        kind=IntentKind.PACKAGE,
        legs=(Leg(HELD.asset_id, D(1)), Leg(OTHER.asset_id, D(-1))),
    ),
    "exercise": lambda at: Intent(SID, HELD.asset_id, D(1), timestamp=at, kind=IntentKind.EXERCISE),
    "elect": lambda at: Intent(
        SID,
        HELD.asset_id,
        D(1),
        timestamp=at,
        kind=IntentKind.ELECT,
        metadata={"action": "tender"},
    ),
    "capital": lambda at: Intent(SID, SID, D(7), timestamp=at, kind=IntentKind.CAPITAL),
}


def _resting(state: ExecutionPipelineState) -> Any:
    (order,) = [o for o in state.oms.orders.orders() if o.limit_price == D("50")]
    return order


#: What each leaves behind it: the bid withdrawn, or cut; both legs' orders; its refusal,
#: there being no option to exercise; its record; the amount set.
LEFT: dict[str, Callable[[ExecutionPipelineState], bool]] = {
    "cancel": lambda s: _resting(s).status is OrderStatus.CANCELLED,
    "amend": lambda s: _resting(s).quantity == 4,
    "package": lambda s: sum("package_id" in o.metadata for o in s.oms.orders.orders()) == 2,
    "exercise": lambda s: any(isinstance(e, ExerciseRefused) for e in s.strategy.events),
    "elect": lambda s: any(isinstance(e, ElectionMade) for e in s.strategy.events),
    "capital": lambda s: s.allocation.budget.strategy_budgets[SID] == 7,
}

HOOKS = (
    "on_quote",
    "on_slice",
    "on_timer",
    "on_observation",
    "on_fill",
    "on_order",
    "on_shutdown",
)


class _Instructs(BaseStrategy):
    """Rests a bid at once, trades at 4.0 to be told of it, and instructs once from ``hook``."""

    def __init__(self, hook: str, make: Callable[[float], Intent]) -> None:
        self._hook = hook
        self._make = make
        self._made = False

    def _answer(self, hook: str, at: float) -> tuple[Intent, ...]:
        if hook != self._hook or self._made or at < 4.0:
            return ()
        self._made = True
        return (self._make(at),)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if event.quote.asset_id != HELD.asset_id:
            return self._answer("on_quote", at)
        if at == 2.0:
            return (Intent(SID, HELD.asset_id, D(10), timestamp=at, terms=BID),)
        # A second order, so there is a fill and an order to be told of.
        return (Intent(SID, HELD.asset_id, D(1), timestamp=at),) if at == 4.0 else ()

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._answer("on_slice", event.timestamp)

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        return self._answer("on_timer", event.timestamp)

    def on_observation(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._answer("on_observation", event.timestamp)

    def on_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._answer("on_fill", event.timestamp)

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._answer("on_order", event.timestamp)

    def on_shutdown(self, context: StrategyContext) -> Iterable[Intent]:
        return self._answer("on_shutdown", 9.0)


SOURCE = ObservationSource("synthetic", None, None, None)


def _schedule() -> RunSchedule:
    stamp = PointInTimeStamp(2.0, 4.5, AvailabilityBasis.DECLARED)
    reading = ExternalObservation("weather", "X", "rain", D(1), "mm", stamp, SOURCE, None, 1)
    return RunSchedule.of(
        timers=[TimerEvent("T-1", 4.5, "midday", "daily")],
        observations=delivery_schedule(
            build_observation_set("readings", [reading], SOURCE), VisibilityRule.PUBLICATION
        ),
    )


def _dividing(config: RunConfig) -> RunConfig:
    """The strategy may divide the capital, which is its own alone."""

    budget = replace(config.pipeline.budget, allocator=SID)
    return replace(config, pipeline=replace(config.pipeline, budget=budget))


@pytest.mark.parametrize("hook", HOOKS)
@pytest.mark.parametrize("instruction", INSTRUCTIONS)
def test_an_instruction_leaves_what_it_did_from_every_hook(instruction: str, hook: str) -> None:
    data = [
        quote(record.asset_id, 2.0 + step, D(100) + step)
        for step in range(6)
        for record in (HELD, OTHER)
    ]
    inputs = family(
        [HELD, OTHER],
        data,
        lambda: _Instructs(hook, INSTRUCTIONS[instruction]),
        subscriptions=("*",),
        schedule=_schedule(),
        timing=FillTiming.SAME_EVENT,
        configure=_dividing,
    )
    state = inputs.uninterrupted().run.pipeline
    if hook == "on_shutdown":
        assert not LEFT[instruction](state)
        state, _, _ = ExecutionPipeline.stop_strategies(state, context_factory, 9.0)
    assert LEFT[instruction](state)
    # Carried out where it was asked, so allocation is never handed it to size.
    assert not any(isinstance(event, AllocationRejected) for event in state.allocation.events)


# --------------------------------------------------------------------------- #
# And no step added later can leave one out
# --------------------------------------------------------------------------- #


def _calls(function: ast.AST) -> set[str]:
    named = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Call):
            target = node.func
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                named.add(f"{target.value.id}.{target.attr}")
            elif isinstance(target, ast.Name):
                named.add(target.id)
    return named


def _functions(module: ModuleType) -> dict[str, set[str]]:
    tree = ast.parse(inspect.getsource(module))
    return {node.name: _calls(node) for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def test_every_step_that_asks_a_strategy_carries_out_what_it_instructs() -> None:
    """Whatever dispatches carries out the instructions before the orders and those after.

    ``_deliver_feedback`` leaves the latter to its caller, which has the step's other
    intents to carry out with them, and ``_asked_in_turn``, which asks the strategy that
    divides the capital before the others, leaves both to the step it asks for.
    """

    asks = {"StrategyEngine.process_event", "StrategyEngine.deliver", "StrategyEngine.stop"}
    found = {
        **_functions(execution_pipeline),
        **_functions(feedback),
        **_functions(capital),
    }
    asking = {name for name, calls in found.items() if calls & asks}
    assert asking == {
        "_asked_in_turn",
        "_deliver_feedback",
        "_dispatch_instant",
        "deliver_child_fills",
        "process_market_event",
        "stop_strategies",
    }
    steps = (asking - {"_asked_in_turn"}) | {
        name for name, calls in found.items() if "_asked_in_turn" in calls
    }
    for name in steps:
        assert "_instructions_requested" in found[name], name
    after = (steps - {"_deliver_feedback"}) | {
        name for name, calls in found.items() if "_deliver_feedback" in calls
    }
    for name in after:
        assert "_instructed_at_the_end" in found[name], name
