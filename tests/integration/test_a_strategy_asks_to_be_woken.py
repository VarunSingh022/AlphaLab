"""A strategy asks for a timer of its own when something happens (V45-F14, ADR-0109).

Every timer was stated before the run, so a strategy that acts five minutes after a fill could
act only when a record it subscribed to happened to arrive. ``IntentKind.WAKE`` asks for one: it
is given to the strategy that asked, at the instant it named, on every driver and after a restart.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.common.instant import Instant
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.tick import Tick
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.run import RunEngine, RunState
from alphalab.strategy.events import Intent, IntentKind, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID as SID
from tests.integration.families import book, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
QUIET = InstrumentRecord("QUIET", AssetType.EQUITY, "XNAS", "USD")
BUSY = InstrumentRecord("BUSY", AssetType.EQUITY, "XNAS", "USD")
A, B = QUIET.asset_id, BUSY.asset_id


def _wake(name: str, seconds: str) -> Intent:
    return Intent(SID, name, D(seconds), kind=IntentKind.WAKE)


def _buy(quantity: str) -> Intent:
    return Intent(SID, A, D(quantity))


type Answer = Callable[[Any], Iterable[Intent]]


class _Sleeper(BaseStrategy):
    """Answers a tick, by its number, and a timer, by its name; keeps when each came."""

    def __init__(self, ticks: Mapping[int, Iterable[Intent]], timers: Mapping[str, Answer]) -> None:
        self._ticks, self._timers, self._seen = ticks, timers, 0
        self.heard: list[str] = []

    def _dated(self, intents: Iterable[Intent], at: float) -> tuple[Intent, ...]:
        return tuple(replace(each, timestamp=at) for each in intents)

    def on_tick(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        self.heard.append(f"tick {event.timestamp:g}")
        return self._dated(self._ticks.get(self._seen, ()), event.timestamp)

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        self.heard.append(f"{event.timer_id} {event.timestamp:g}")
        answer = self._timers.get(event.timer_id)
        return () if answer is None else self._dated(answer(event), event.timestamp)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._seen, self.heard]

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen, self.heard = payload[0], list(payload[1])


def _tick(at: float, asset: str = A, price: str = "10") -> Tick:
    return Tick(asset, at, D(price), D(1000), f"T-{at!r}", "XNAS", "USD")


def _inputs(
    ticks: Mapping[int, Iterable[Intent]],
    timers: Mapping[str, Answer] | None = None,
    *,
    at: Iterable[float] = (100.0, 200.0, 300.0, 400.0),
    schedule: RunSchedule | None = None,
    subscriptions: Iterable[str] = ("ticks",),
) -> Inputs:
    return family(
        [QUIET, BUSY], [_tick(each) for each in at], lambda: _Sleeper(ticks, timers or {}),
        subscriptions=subscriptions, schedule=schedule or RunSchedule(),
        timing=FillTiming.NEXT_EVENT,
    )  # fmt: skip


def _ran(inputs: Inputs) -> RunState:
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip
    return through_every_driver(inputs) if run.pipeline.fills else run


def _heard(run: RunState, name: str = SID) -> list[str]:
    held = run.pipeline.strategy.strategies[name].instance
    assert isinstance(held, _Sleeper)
    return held.heard


def test_it_wakes_at_its_instant_with_no_record_there_and_trades_at_the_next_price() -> None:
    """Asked for at 100, five-and-a-half seconds on: 105.5, when nothing trades. It buys at 200."""

    run = _ran(_inputs({1: [_wake("look", "5.5")]}, {"look": lambda event: [_buy("10")]}))
    assert _heard(run) == ["tick 100", "look 105.5", "tick 200", "tick 300", "tick 400"]
    assert [(fill.filled_at, int(fill.quantity)) for fill in run.pipeline.fills] == [(200.0, 10)]
    assert run.pipeline.execution.wakes == ()


def test_it_need_not_subscribe_to_timers_and_hears_no_other_strategys() -> None:
    inputs = book(
        [QUIET, BUSY], [_tick(each) for each in (100.0, 200.0)],
        lambda: {"A": _Sleeper({1: [replace(_wake("mine", "5"), strategy_id="A")]}, {}),
                 "B": _Sleeper({}, {})},
        capital={"A": D(1000), "B": D(1000)}, subscriptions=("ticks", "timers"),
    )  # fmt: skip
    run = _ran(inputs)
    assert _heard(run, "A") == ["tick 100", "mine 105", "tick 200"]
    assert _heard(run, "B") == ["tick 100", "tick 200"]
    assert _heard(_ran(_inputs({1: [_wake("w", "5")]})))[1] == "w 105"


def test_one_of_a_name_replaces_another_and_none_withdraws_it() -> None:
    moved = _ran(_inputs({1: [_wake("w", "150")], 2: [_wake("w", "150")]}))
    assert _heard(moved) == ["tick 100", "tick 200", "tick 300", "w 350", "tick 400"]
    gone = _ran(_inputs({1: [_wake("w", "150"), _wake("x", "160")], 2: [_wake("w", "0")]}))
    assert _heard(gone) == ["tick 100", "tick 200", "x 260", "tick 300", "tick 400"]


def test_it_may_ask_again_as_it_wakes() -> None:
    """Every thirty seconds between two prices a hundred apart: at 130, 160 and 190."""

    again: Mapping[str, Answer] = {
        "beat": lambda event: [_wake("beat", "30")] if event.timestamp < 190 else []
    }
    run = _ran(_inputs({1: [_wake("beat", "30")]}, again, at=(100.0, 200.0)))
    assert _heard(run) == ["tick 100", "beat 130", "beat 160", "beat 190", "tick 200"]


def test_what_is_due_with_a_record_comes_after_it_and_after_a_timer_of_the_schedule() -> None:
    schedule = RunSchedule.of(timers=[TimerEvent("t", 200.0, "stated", "once")])
    subscribed = ("ticks", "timers")
    run = _ran(_inputs({1: [_wake("asked", "100")]}, schedule=schedule, subscriptions=subscribed))
    assert _heard(run) == [
        "tick 100",
        "tick 200",
        "stated 200",
        "asked 200",
        "tick 300",
        "tick 400",
    ]


def test_it_sees_what_the_schedule_did_before_it_and_not_after() -> None:
    """A dividend at 150: the cash is not there at 149, and is at 151."""

    paid = ScheduledDistribution(A, D("1"), "USD", 150.0)
    cash: list[str] = []

    class Reads(_Sleeper):
        def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
            cash.append(str(context.portfolio.cash("USD")))
            return super().on_timer(context, event)

    asked = [_wake("before", "49"), _wake("after", "51")]
    base = _inputs({1: [_buy("10")]}, at=(50.0, 100.0, 200.0),
                   schedule=RunSchedule.of(distributions=[paid]))  # fmt: skip
    inputs = family(
        [QUIET, BUSY], [_tick(each) for each in (50.0, 100.0, 200.0)],
        lambda: Reads({1: [_buy("10")], 2: asked}, {}), subscriptions=("ticks",),
        schedule=base.schedule, timing=FillTiming.NEXT_EVENT,
    )  # fmt: skip
    BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    )  # fmt: skip
    before, after = map(D, cash)
    assert after - before == 10


def test_what_is_due_after_the_data_is_never_given() -> None:
    run = _ran(_inputs({4: [_wake("late", "5")], 3: [_wake("last", "100")]}))
    assert _heard(run)[-2:] == ["tick 400", "last 400"]
    assert [(each.name, each.at) for each in run.pipeline.execution.wakes] == [("late", 405.0)]


def test_a_run_saved_while_one_waits_gives_it_after_it_is_restored() -> None:
    timers: Mapping[str, Answer] = {
        "look": lambda event: [_buy("10")], "far": lambda event: [_buy("-5")]
    }  # fmt: skip
    inputs = _inputs({1: [_wake("look", "150"), _wake("far", "290")]}, timers)
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, 4):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


def test_one_waiting_is_written_and_what_no_run_could_hold_is_refused() -> None:
    def payload(inputs: Inputs) -> dict[str, Any]:
        run = inputs.uninterrupted().run
        text = serialize(pipeline_snapshot.capture(run.pipeline))
        held: dict[str, Any] = json.loads(text)
        return held

    waiting = payload(_inputs({4: [_wake("late", "5"), _wake("later", "6")]}))
    assert waiting["schema_version"] == 11
    assert [each["name"] for each in waiting["execution"]["wakes"]] == ["late", "later"]
    pipeline_snapshot.from_primitives(waiting)
    none = payload(_inputs({}))
    assert none["schema_version"] == 8
    assert "wakes" not in none["execution"]

    first, second = waiting["execution"]["wakes"]
    for wakes, why in (
        ([second, first], "before the one ahead"),
        ([{**first, "strategy_id": "nobody"}], "does not hold"),
    ):
        broken = {**waiting, "execution": {**waiting["execution"], "wakes": wakes}}
        with pytest.raises(StateDecodeError, match=why):
            pipeline_snapshot.from_primitives(broken)


def test_a_run_that_counts_nanoseconds_is_woken_to_one() -> None:
    start = Instant(nanoseconds=1_700_000_000_000_000_000)
    stamps = [Instant(nanoseconds=start.nanoseconds + k * 1_000_000) for k in range(3)]
    run = _ran(_inputs({1: [_wake("w", "0.000000001")], 2: [_wake("late", "1")]}, at=stamps))
    assert _heard(run)[1].startswith("w ")
    (waiting,) = run.pipeline.execution.wakes
    assert isinstance(waiting.at, Instant)
    assert waiting.at.nanoseconds == stamps[1].nanoseconds + 1_000_000_000


def test_a_quiet_market_is_woken_by_its_host() -> None:
    """No record after 200: a host that asks at 260 is given the one due at 250."""

    inputs = _inputs({2: [_wake("w", "50")]}, at=(100.0, 200.0))
    state = inputs.uninterrupted().run
    assert _heard(state) == ["tick 100", "tick 200"]
    early = RunEngine.wake_due(state, inputs.contexts, 249.9)
    assert _heard(early) == ["tick 100", "tick 200"]
    due = RunEngine.wake_due(state, inputs.contexts, 260.0)
    assert _heard(due)[-1] == "w 250"
    assert due.current_timestamp == 250.0


@pytest.mark.parametrize(
    "asked",
    [
        _wake("w", "-1"),
        replace(_wake("w", "1"), strength=D("0.5")),
        replace(_wake("w", "1"), metadata={"n": 1}),  # type: ignore[dict-item]
    ],
)
def test_what_is_no_wake_fails_the_strategy_that_asked(asked: Intent) -> None:
    run = _inputs({1: [asked]}).uninterrupted().run
    (failure,) = run.strategy_failures
    assert "wake" in failure.error
