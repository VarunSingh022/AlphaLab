"""Generators taken out of what a run asks of every record (v4.3, WS-15, TD-144).

A record asked a dozen questions of the form ``any(... for ...)`` or
``tuple(... for ...)``: whether a strategy wants slices, fills, orders or child
fills; whether an intent is unpriced, a cancel, an amend, an exercise or an
election; which strategies a topic reaches; whether pending marks are in
order; which limits the account breaches. Each built a generator to answer,
which costs more than the question on CPython 3.12 to 3.14. Each now answers
with a loop, a list or a ``map`` -- the same question, asked of the same
values, in the same order, stopping where it stopped. Each is held here to the
form it replaced.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest

from alphalab.core.contribution import StrategyContribution, _ordered
from alphalab.portfolio.account import Account
from alphalab.portfolio.engine import PortfolioState
from alphalab.risk import engine as risk_engine
from alphalab.risk.engine import RiskEngine
from alphalab.risk.models import RiskSeverity, RiskViolation
from alphalab.risk.state import RiskState
from alphalab.runtime._pipeline.feedback import _wants_child_fills, _wants_feedback
from alphalab.runtime.execution_pipeline import wants_slices
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import ChildFillReceived, Intent, SliceClosed
from alphalab.strategy.protocol import BaseStrategy, defines_on_child_fill, defines_on_slice
from alphalab.strategy.state import RuntimeState, StrategyState, StrategyStatus
from alphalab.strategy.subscription import RoutingIndex, Subscriptions, Topic
from tests.integration.harness import permissive_risk_limits


def _violation(rule: str) -> RiskViolation:
    return RiskViolation(rule, f"{rule} breached", RiskSeverity.HIGH, Decimal(1), Decimal(0))


@pytest.mark.parametrize(
    ("drawdown", "daily"),
    [(None, None), ("drawdown", None), (None, "daily"), ("drawdown", "daily")],
)
def test_the_breaches_are_both_limits_asked_in_order_and_the_present_ones_kept(
    drawdown: str | None, daily: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    found = {
        "drawdown": None if drawdown is None else _violation(drawdown),
        "daily": None if daily is None else _violation(daily),
    }

    def breach(name: str) -> Any:
        def ask(state: RiskState) -> RiskViolation | None:
            asked.append(name)
            return found[name]

        return ask

    monkeypatch.setattr(risk_engine, "drawdown_breach", breach("drawdown"))
    monkeypatch.setattr(risk_engine, "daily_loss_breach", breach("daily"))
    breaches = RiskEngine.breaches(RiskState(active_limits=permissive_risk_limits()))
    pair = (found["drawdown"], found["daily"])
    assert breaches == tuple(breach for breach in pair if breach is not None)
    assert asked == ["drawdown", "daily"]


class _Plain(BaseStrategy):
    """Defines no hook of its own."""


class _Hooked(BaseStrategy):
    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        return ()

    def on_child_fill(self, context: StrategyContext, event: ChildFillReceived) -> Iterable[Intent]:
        return ()


STATUSES = (StrategyStatus.RUNNING, StrategyStatus.STOPPED)
TOPICS = ("slices", "fills", "orders", "child_fills", "ticks")


def _runtimes() -> Iterable[RuntimeState]:
    """Every runtime of up to three strategies over a few statuses, hooks and topics."""

    kinds = list(itertools.product(STATUSES, (_Plain, _Hooked), TOPICS))
    for size in range(4):
        for chosen in itertools.product(kinds, repeat=size):
            strategies = {
                f"s{index}": StrategyState(
                    f"s{index}", status, hook(), subscriptions=frozenset({topic})
                )
                for index, (status, hook, topic) in enumerate(chosen)
            }
            yield RuntimeState(strategies=strategies)


def _wants(runtime: RuntimeState, topics: tuple[Topic, ...], hook: Any) -> bool:
    held = runtime.strategies
    return any(
        held[strategy_id].status is StrategyStatus.RUNNING
        and (hook is None or hook(held[strategy_id].instance))
        for topic in topics
        for strategy_id in runtime.reach.reaching(topic)
    )


def test_what_a_run_wants_is_what_the_generators_answered() -> None:
    runtimes = 0
    for runtime in itertools.islice(_runtimes(), 0, None, 7):
        runtimes += 1
        assert wants_slices(runtime) is _wants(runtime, (Topic.SLICES,), defines_on_slice)
        assert _wants_child_fills(runtime) is _wants(
            runtime, (Topic.CHILD_FILLS,), defines_on_child_fill
        )
        assert _wants_feedback(runtime) is _wants(runtime, (Topic.FILLS, Topic.ORDERS), None)
    assert runtimes > 1000


def test_a_stopped_strategy_first_does_not_hide_a_running_one_after_it() -> None:
    runtime = RuntimeState(
        strategies={
            name: StrategyState(name, status, _Hooked(), subscriptions=frozenset(topics))
            for name, status, topics in (
                ("first", StrategyStatus.STOPPED, {"slices", "fills", "child_fills"}),
                ("second", StrategyStatus.RUNNING, {"slices", "orders", "child_fills"}),
            )
        }
    )
    assert wants_slices(runtime) and _wants_child_fills(runtime) and _wants_feedback(runtime)


@pytest.mark.parametrize(
    "routes",
    [
        [],
        [("a", "*")],
        [("a", "fills"), ("b", "*"), ("c", "quotes:X"), ("d", "quotes")],
        [("a", "quotes:X"), ("b", "quotes:Y"), ("c", "*"), ("d", "quotes:X")],
    ],
)
def test_a_topic_reaches_its_strategies_in_registration_order(
    routes: list[tuple[str, str]],
) -> None:
    index = RoutingIndex.of(
        (name, Subscriptions.parse(frozenset({entry}))) for name, entry in routes
    )
    for topic, asset in ((Topic.QUOTES, "X"), (Topic.QUOTES, None), (Topic.FILLS, None)):
        accepts = [
            name
            for name, entry in routes
            if Subscriptions.parse(frozenset({entry})).accepts(topic, asset)
        ]
        assert index.reaching(topic, asset) == tuple(accepts)


def _account() -> Account:
    return Account(account_id="ACC-G", base_currency="USD", name="generators", created_at=1.0)


@pytest.mark.parametrize(
    "pending",
    [(), ("a",), ("a", "b"), ("b", "a"), ("a", "a"), ("a", "c", "b"), ("a", "b", "c")],
)
def test_pending_marks_are_kept_sorted_and_unique_and_a_sorted_tuple_kept_as_given(
    pending: tuple[str, ...],
) -> None:
    state = PortfolioState(account=_account(), pending_marks=pending)
    assert state.pending_marks == tuple(sorted(set(pending)))
    if not any(b <= a for a, b in pairwise(pending)):
        assert state.pending_marks is pending
    listed = PortfolioState(account=_account(), pending_marks=list(pending))  # type: ignore[arg-type]
    assert listed.pending_marks == tuple(sorted(set(pending)))


def test_contributions_are_ordered_by_strategy() -> None:
    totals = {"b": Decimal(2), "a": Decimal(1), "c": Decimal(-3)}
    assert _ordered(totals) == (
        StrategyContribution("a", Decimal(1)),
        StrategyContribution("b", Decimal(2)),
        StrategyContribution("c", Decimal(-3)),
    )
    assert _ordered({}) == ()
