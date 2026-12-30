"""One strategy tells the others something, and they act on it at once (V45-F13, ADR-0109).

A run held several strategies and nothing passed between them but capital. A regime, a forecast
or a risk budget one worked out was read by another only through a shared Python object, which is
gone when the run is saved. ``IntentKind.PUBLISH`` states it, and whoever subscribes hears it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.common.order_terms import OrderTerms
from alphalab.common.point_in_time import AvailabilityBasis
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.run import RunEngine, RunState
from alphalab.strategy.events import (
    Intent,
    IntentKind,
    Publication,
    PublishRefused,
    TimerEvent,
)
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.families import book, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SHARE = InstrumentRecord("SHARE", AssetType.EQUITY, "XNAS", "USD")
ASSET = SHARE.asset_id


def _say(topic: str, value: str, **details: str) -> Intent:
    return Intent("", topic, D(value), kind=IntentKind.PUBLISH, metadata=details)


type Answers = Mapping[str, Callable[[Any], Iterable[Intent]]]


class _Speaks(BaseStrategy):
    """Answers each kind of event by its name, and keeps what it was told and when."""

    def __init__(self, name: str, answers: Answers) -> None:
        self._name, self._answers, self._bars = name, answers, 0
        self.heard: list[str] = []

    def _answer(self, to: str, event: Any) -> tuple[Intent, ...]:
        said = self._answers.get(to)
        if said is None:
            return ()
        return tuple(
            replace(each, strategy_id=self._name, timestamp=event.timestamp) for each in said(event)
        )

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._bars += 1
        return self._answer(f"bar {self._bars}", event) + self._answer("bar", event)

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        said = event.record
        assert isinstance(said, Publication)
        assert said.stamp.available_at == event.timestamp == said.published_at
        assert said.stamp.basis is AvailabilityBasis.DECLARED
        extra = "".join(f" {k}={v}" for k, v in sorted(said.details.items()))
        self.heard.append(
            f"{event.timestamp:g} {said.strategy_id}:{said.topic}={said.value}{extra}"
        )
        return self._answer(said.topic, event)

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._answer("timer", event)

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._answer("fill", event)

    def on_shutdown(self, context: Any) -> Iterable[Intent]:
        said = self._answers.get("shutdown")
        return () if said is None else tuple(replace(e, strategy_id=self._name) for e in said(None))

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._bars, self.heard]

    def restore_state(self, payload: Any, version: int) -> None:
        self._bars, self.heard = payload[0], list(payload[1])


def _inputs(
    strategies: Mapping[str, tuple[Iterable[str], Answers]],
    *,
    bars: int = 4,
    schedule: RunSchedule | None = None,
) -> Inputs:
    """Each strategy by its name: what it subscribes to, and what it answers."""

    data = [
        Bar(ASSET, 60.0 * n, *(D(10),) * 4, D(10**6), None, None, TimeFrame.parse("1m"))
        for n in range(1, bars + 1)
    ]
    inputs = book(
        [SHARE], data, lambda: {n: _Speaks(n, held) for n, (_, held) in strategies.items()},
        capital=dict.fromkeys(strategies, D(10_000)), timing=FillTiming.NEXT_EVENT,
        schedule=schedule or RunSchedule(),
    )  # fmt: skip

    def running() -> RuntimeState:
        state = create_runtime()
        for name, (topics, held) in strategies.items():
            state = start_strategy(
                state, name, _Speaks(name, held), config={}, subscriptions=frozenset(topics),
                at=1.0,
            )  # fmt: skip
        return state

    return replace(inputs, strategies=running)


def _ran(inputs: Inputs) -> RunState:
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip
    return through_every_driver(inputs) if run.pipeline.fills else run


def _heard(run: RunState, name: str) -> list[str]:
    held = run.pipeline.strategy.strategies[name].instance
    assert isinstance(held, _Speaks)
    return held.heard


BARS, REGIME = ("bars",), "observations:regime"


def test_a_regime_one_works_out_is_what_another_trades_by() -> None:
    """Said at the second bar, 60 seconds in; bought by it there, and filled at the third."""

    run = _ran(
        _inputs({
            "model": (BARS, {"bar 2": lambda e: [_say("regime", "0.8", label="calm")]}),
            "trader": ((REGIME,), {
                "regime": lambda e: [Intent("", ASSET, D(100) * e.record.value)]
            }),
        })
    )  # fmt: skip
    assert _heard(run, "trader") == ["120 model:regime=0.8 label=calm"]
    assert [(f.filled_at, int(f.quantity)) for f in run.pipeline.fills] == [(180.0, 80)]
    assert _heard(run, "model") == []


def test_a_forecast_becomes_a_budget_and_the_budget_an_order_in_one_instant() -> None:
    def budget(event: Any) -> Iterable[Intent]:
        return [_say("budget", str(D(1000) * event.record.value))]

    run = _ran(
        _inputs({
            "trader": (("observations:budget",), {
                "budget": lambda e: [Intent("", ASSET, e.record.value / 10)]
            }),
            "risk": (("observations:forecast",), {"forecast": budget}),
            "forecaster": (BARS, {"bar 1": lambda e: [_say("forecast", "0.5")]}),
        })
    )  # fmt: skip
    assert _heard(run, "trader") == ["60 risk:budget=500.0"]
    assert [(f.filled_at, int(f.quantity)) for f in run.pipeline.fills] == [(120.0, 50)]


def test_what_is_said_is_heard_in_the_order_it_was_said_and_answers_after_it() -> None:
    both = ("observations:x", "observations:y", "observations:z")
    run = _ran(
        _inputs({
            "a": (BARS, {"bar 1": lambda e: [_say("x", "1"), _say("y", "2")]}),
            "b": (("bars", "observations:x"), {
                "bar 1": lambda e: [_say("y", "3")], "x": lambda e: [_say("z", "9")]
            }),
            "listener": (both, {}),
        })
    )  # fmt: skip
    assert _heard(run, "listener") == ["60 a:x=1", "60 a:y=2", "60 b:y=3", "60 b:z=9"]


def test_nobody_hears_itself_or_what_it_did_not_ask_for() -> None:
    run = _ran(
        _inputs({
            "a": (("bars", "observations"), {"bar 1": lambda e: [_say("x", "1")]}),
            "b": (("observations:y",), {}),
            "c": (("observations",), {}),
        })
    )  # fmt: skip
    assert (_heard(run, "a"), _heard(run, "b"), _heard(run, "c")) == ([], [], ["60 a:x=1"])


def test_two_that_answer_each_other_come_to_an_end_and_the_run_goes_on() -> None:
    """One link for each strategy, and the next is told to nobody, and recorded."""

    more = {"ping": lambda e: [_say("pong", "1")], "pong": lambda e: [_say("ping", "1")]}
    run = _ran(
        _inputs({
            "a": (("bars", "observations:pong"), {"bar 1": lambda e: [_say("ping", "1")], **more}),
            "b": (("observations:ping",), more),
        })
    )  # fmt: skip
    assert _heard(run, "b") == ["60 a:ping=1"]
    assert _heard(run, "a") == ["60 b:pong=1"]
    (refused,) = [e for e in run.pipeline.strategy.events if isinstance(e, PublishRefused)]
    assert (refused.strategy_id, refused.topic) == ("a", "ping")
    assert "answer each other" in refused.reason
    assert run.processed == 4
    payload = deserialize(serialize(pipeline_snapshot.capture(run.pipeline)))
    back = pipeline_snapshot.from_primitives(payload)
    assert refused in [record.event for record in back.strategy_events]


@pytest.mark.parametrize("hook", ["timer", "fill"])
def test_it_is_told_from_whatever_hook_said_it(hook: str) -> None:
    schedule = RunSchedule.of(timers=[TimerEvent("t", 130.0, "t", "once")])
    said: Answers = {
        "bar 1": lambda e: [Intent("", ASSET, D(10))], hook: lambda e: [_say("x", "1")]
    }  # fmt: skip
    run = _ran(
        _inputs(
            {"a": (("bars", "timers", "fills"), said), "b": (("observations:x",), {})},
            schedule=schedule,
        )
    )
    assert _heard(run, "b") == [f"{130 if hook == 'timer' else 120} a:x=1"]


def test_a_strategy_says_its_last_word_as_it_stops() -> None:
    inputs = _inputs(
        {"a": (BARS, {"shutdown": lambda e: [_say("x", "1")]}), "b": (("observations:x",), {})}
    )
    state = inputs.uninterrupted().run
    stopped = RunEngine.stop(state, inputs.contexts, 300.0, strategy_ids=["a"])
    assert _heard(stopped, "b") == ["300 a:x=1"]


def test_a_run_saved_between_goes_on_as_it_would_have() -> None:
    inputs = _inputs({
        "model": (BARS, {"bar": lambda e: [_say("regime", str(e.bar.timestamp / 600))]}),
        "trader": ((REGIME,), {"regime": lambda e: [
            Intent("", ASSET, 100 * e.record.value, kind=IntentKind.TARGET_QUANTITY)
        ]}),
    })  # fmt: skip
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, 4):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


@pytest.mark.parametrize(
    "said",
    [
        replace(_say("x", "1"), strength=D("0.5")),
        replace(_say("x", "1"), terms=OrderTerms.limit(D(1))),
        replace(_say("x", "1"), metadata={"n": 1}),  # type: ignore[dict-item]
    ],
)
def test_what_is_no_publication_fails_the_strategy_that_said_it(said: Intent) -> None:
    run = _inputs({"a": (BARS, {"bar 1": lambda e: [said]})}).uninterrupted().run
    (failure,) = run.strategy_failures
    assert "publication" in failure.error
