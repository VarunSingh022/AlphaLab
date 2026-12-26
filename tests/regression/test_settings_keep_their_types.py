"""A strategy's settings keep their types when whoever configures it says so (v4.4, LIM-004).

A strategy that declares ``configuration_type`` reads its configuration back typed
(``test_typed_strategy_configuration.py``), and one that declares nothing reads back
what JSON makes of it (``test_strategy_configuration_contract.py``). This holds the
third way (ADR-0093): configured with a ``TypedConfiguration``, a strategy that
declares nothing reads back every value as what it was, those a declaration refuses
among them, whichever way the run was stopped.

It is a choice, so it is the only thing that moves: a run given none is written byte
for byte as it was, under the version it was, and keeps its identities. The frozen
payloads of v4.2.1 and v4.3.0 hold that for every release before; here it is held
beside a run that makes the choice.

The last section holds two defects v4.4 found in the declared way, both in every
release that has it (v4.2.0 to v4.3.0): a snapshot never written out was refused its
own configuration (V44-F46), and a dataclass that changes what it is given read back
as another value without a word (V44-F47).
"""

from __future__ import annotations

import copy
import enum
import json
import math
import os
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import InitVar, dataclass, field, fields, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    PausedReplay,
    ReplayBacktest,
    replay_snapshot,
)
from alphalab.broker import BrokerEngine
from alphalab.common.ids import id_scope
from alphalab.common.instant import Instant
from alphalab.lifecycle import digest_run
from alphalab.persistence import deserialize, serialize, to_whole_nanoseconds
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime import live_snapshot
from alphalab.runtime.checkpoint import CheckpointMark, checkpoint, restore_checkpoints
from alphalab.runtime.live import LiveSession
from alphalab.runtime.run import RunEngine, RunState
from alphalab.runtime.run_snapshot import (
    RunObjects,
    capture,
    from_primitives,
    restore,
)
from alphalab.runtime.snapshot import RuntimeObjects, StrategyRecord
from alphalab.strategy import (
    Member,
    StrategyConfigurationError,
    TypedConfiguration,
    create_runtime,
    decode_configuration,
    start_ensemble,
    start_strategy,
)
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
)

ROOT = Path(__file__).resolve().parents[2]
STRATEGY = "ADR0093-STRATEGY"
ASSET = "00000000-0000-4000-8000-000000000093"


class Side(enum.StrEnum):
    BUY = "buy"
    SELL = "sell"


class Mode(enum.Enum):
    FAST = 1


class Point(NamedTuple):
    x: int
    y: Decimal


@dataclass(frozen=True)
class Window:
    fast: int
    slow: int


CLASSES = (Window, Side, Mode, Point)

#: What a user composes and nobody declared, each value of a type JSON has none of.
SETTINGS: dict[Any, Any] = {
    "width": Decimal("2.50"),
    "windows": (Window(5, 20), Window(10, 50)),
    "sides": {Side.SELL, Side.BUY},
    "mode": Mode.FAST,
    "levels": {1: Decimal("1E+3"), -2: Decimal("-0")},
    "cap": math.inf,
    "roll": date(2026, 3, 20),
    "cutoff": time(16, 0, tzinfo=ZoneInfo("America/New_York")),
    "since": datetime(2026, 1, 5, 9, 30, tzinfo=UTC),
    "hold": timedelta(minutes=5),
    "at": Instant(nanoseconds=1_700_000_000_000_000_100),
    "run_id": UUID(int=42),
    "origin": Point(1, Decimal("0.10")),
    7: MappingProxyType({"note": None}),
}


def _same(left: Any, right: Any) -> None:
    """Equal, and of one type and in one order at every depth."""

    assert type(left) is type(right), (left, right)
    if isinstance(left, Mapping):
        for one, other in zip(left.items(), right.items(), strict=True):
            _same(one[0], other[0])
            _same(one[1], other[1])
    elif isinstance(left, list | tuple):
        for one, other in zip(left, right, strict=True):
            _same(one, other)
    elif isinstance(left, Decimal):
        assert left.as_tuple() == right.as_tuple()
    elif isinstance(left, float):
        assert left == right and math.copysign(1.0, left) == math.copysign(1.0, right)
    else:
        assert left == right


def _strategy(
    trades: Mapping[float, Decimal] | None = None, cls: type[ScriptedStrategy] = ScriptedStrategy
) -> ScriptedStrategy:
    return cls(STRATEGY, ASSET, dict(trades or {}))


def _started(configured: Any, strategy: ScriptedStrategy | None = None) -> Any:
    """A runtime holding one running strategy, configured with ``configured``."""

    return start_strategy(
        create_runtime(),
        STRATEGY,
        strategy or _strategy(),
        config=configured,
        subscriptions=frozenset({"quotes"}),
        at=1.0,
    )


def _objects(
    classes: tuple[type, ...] = CLASSES, strategy: ScriptedStrategy | None = None
) -> RunObjects:
    config = backtest_config(STRATEGY)
    return RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={STRATEGY: strategy or _strategy()},
            instruments=config.pipeline.instruments,
            configuration_types={STRATEGY: classes},
        ),
        fill_policy=config.fill_policy,
    )


def _state(configured: Any, strategy: ScriptedStrategy | None = None) -> RunState:
    with id_scope(93):
        return BacktestEngine.initialize(backtest_config(STRATEGY), _started(configured, strategy))


def _written(state: RunState) -> Any:
    """What a file of ``state`` holds, read as JSON reads it."""

    return deserialize(serialize(capture(state)))


def _config(state: RunState) -> Any:
    return state.pipeline.strategy.strategies[STRATEGY].config


def _record(payload: Any) -> Any:
    (record,) = payload["pipeline"]["strategy"]
    return record


# --------------------------------------------------------------------------- #
# Every value, whatever its type
# --------------------------------------------------------------------------- #


def test_every_setting_reads_back_as_what_it_was() -> None:
    state = _state(TypedConfiguration.of(SETTINGS))
    restored = restore(from_primitives(_written(state)), _objects())

    assert _config(restored) == _config(state)
    _same(_config(restored).value, SETTINGS)


@pytest.mark.parametrize(
    "value",
    [
        *(None, True, -(2**70), "", 1.5, -0.0, [], {}, [1, [2, {"deep": [None, False]}]]),
        *(Decimal("10.00"), Decimal("1E+3"), Decimal("-0")),
        *((2, 4), (), {1: "one", 2: "two"}, {True: "yes"}, Side.BUY, Mode.FAST, UUID(int=7)),
        *(Instant(nanoseconds=1_700_000_000_000_000_100), date(2026, 1, 5), time(9, 30)),
        *(Window(2, 4), {"A", "B"}, frozenset({"A"}), math.inf, datetime(2026, 1, 5, tzinfo=UTC)),
    ],
    ids=repr,
)
def test_every_row_of_the_untyped_contract_reads_back_exactly(value: Any) -> None:
    """The values a plain configuration converts, and those it is refused for holding."""

    restored = restore(from_primitives(_written(_state(TypedConfiguration.of(value)))), _objects())
    _same(_config(restored).value, value)


def test_a_restored_state_is_the_state_that_was_captured() -> None:
    """ADR-0023's first invariant, from memory and from text, for settings of any type."""

    state = _state(TypedConfiguration.of(SETTINGS))
    entries = state.pipeline.strategy.strategies
    in_memory = restore(capture(state), _objects(classes=()))
    from_text = restore(from_primitives(_written(state)), _objects())

    for restored in (in_memory, from_text):
        (entry,) = restored.pipeline.strategy.strategies.values()
        assert replace(entry, instance=entries[STRATEGY].instance) == entries[STRATEGY]
        assert serialize(capture(restored)) == serialize(capture(state))


# --------------------------------------------------------------------------- #
# What is recorded, and what does not move
# --------------------------------------------------------------------------- #


def test_the_record_is_the_typed_form_under_a_key_of_its_own() -> None:
    settings = {"width": Decimal("2.50"), "window": Window(5, 20), 3: ("a", None)}
    payload = _written(_state(TypedConfiguration.of(settings)))

    assert payload["pipeline"]["schema_version"] == 10
    assert "config" not in _record(payload)
    assert _record(payload)["typed_config"] == {
        "version": 1,
        "value": {
            "dict": [
                ["width", {"decimal": "2.50"}],
                ["window", {"dataclass": ["Window", {"fast": 5, "slow": 20}]}],
                [3, {"tuple": ["a", None]}],
            ]
        },
    }


@pytest.mark.parametrize(
    ("settings", "key"), [({"a": 1}, "config"), (TypedConfiguration.of({"a": 1}), "typed_config")]
)
def test_a_record_writes_every_field_it_has(settings: Any, key: str) -> None:
    """The record says its own form, so a field added to it must be added there too."""

    (record,) = capture(_state(settings)).pipeline.strategy
    others = {item.name for item in fields(StrategyRecord)} - {"config"}
    written = record.__serializable__()

    assert written.keys() == others | {key}
    assert {name: written[name] for name in others} == {n: getattr(record, n) for n in others}


def test_a_run_given_no_types_is_written_as_it_was() -> None:
    settings = {"width": Decimal("2.50"), "windows": (5, 20)}
    plain = _written(_state(settings))
    typed = _written(_state(TypedConfiguration.of(settings)))

    assert _record(plain)["config"] == {"width": "2.50", "windows": [5, 20]}
    assert "typed_config" not in _record(plain)
    assert plain["pipeline"]["schema_version"] == 8
    del _record(typed)["typed_config"]
    _record(typed)["config"] = _record(plain)["config"]
    typed["pipeline"]["schema_version"] = 8
    assert typed == plain, "the choice changes the configuration's record, and nothing else"


def _digest(configured: Any) -> Any:
    data = dataset_of_quotes(ASSET, [Decimal("100"), Decimal("101"), Decimal("102")])
    config = backtest_config(STRATEGY)
    return digest_run(
        BacktestEngine.run(
            config, data, _started(configured, _strategy({2.0: Decimal("5")})), context_factory
        )
    )


def test_settings_of_other_types_are_another_configuration() -> None:
    """A plain record cannot tell a ``Decimal`` from its text, and a typed one does."""

    number, text = {"width": Decimal("2.50")}, {"width": "2.50"}
    assert _digest(number).configuration_id == _digest(text).configuration_id

    typed = [_digest(TypedConfiguration.of(settings)) for settings in (number, text, dict(number))]
    assert typed[0] == typed[2]
    assert len({digest.configuration_id for digest in (*typed, _digest(number))}) == 3
    assert len({digest.result_id for digest in (*typed, _digest(number))}) == 3

    spelled = _digest(json.loads(TypedConfiguration.of(number).text))
    assert spelled.configuration_id != typed[0].configuration_id, "a plain mapping is never one"


_ELSEWHERE = """
import sys
from tests.regression.test_settings_keep_their_types import SETTINGS
from alphalab.strategy import TypedConfiguration
sys.stdout.write(TypedConfiguration.of(SETTINGS).text)
"""


@pytest.mark.parametrize("seed", ["1", "2"])
def test_the_text_is_the_same_in_every_process(seed: str) -> None:
    """A set of texts iterates in another order under another hash seed, and is written in one."""

    done = subprocess.run(
        [sys.executable, "-c", _ELSEWHERE],
        cwd=ROOT,
        env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout == TypedConfiguration.of(SETTINGS).text


# --------------------------------------------------------------------------- #
# However the run was stopped
# --------------------------------------------------------------------------- #

PRICES = [Decimal(price) for price in ("100", "101", "103", "102", "104", "105")]
TRADES = {2.0: Decimal("5"), 3.0: Decimal("-2"), 5.0: Decimal("7")}


def _whole() -> tuple[Any, Any]:
    """The dataset, and the digest of the replay nothing stopped."""

    data = dataset_of_quotes(ASSET, PRICES)
    result = ReplayBacktest.run(
        backtest_config(STRATEGY),
        data,
        _started(TypedConfiguration.of(SETTINGS), _strategy(TRADES)),
        context_factory,
    )
    assert len(result.backtest.fills) == 3
    return data, digest_run(result.backtest)


@pytest.mark.parametrize("taken", range(len(PRICES)))
def test_a_replay_paused_anywhere_resumes_to_the_whole_ones_identity(taken: int) -> None:
    data, digest = _whole()
    paused = ReplayBacktest.run(
        backtest_config(STRATEGY),
        data,
        _started(TypedConfiguration.of(SETTINGS), _strategy(TRADES)),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == taken,
    )
    assert isinstance(paused, PausedReplay)
    payload = deserialize(serialize(replay_snapshot.capture(paused)))
    restored = replay_snapshot.restore(
        replay_snapshot.from_primitives(payload), _objects(strategy=_strategy(TRADES)), data
    )
    _same(_config(restored.run).value, SETTINGS)
    resumed = ReplayBacktest.resume(restored, context_factory)
    assert digest_run(resumed.backtest) == digest


def test_a_chain_of_checkpoints_keeps_them() -> None:
    """Each link holds the strategies whole, and is written at the version the types need."""

    config = backtest_config(STRATEGY)
    records = dataset_of_quotes(ASSET, PRICES).records
    started = _started(TypedConfiguration.of(SETTINGS), _strategy(TRADES))
    links: list[str] = []
    mark: CheckpointMark | None = None
    with id_scope(config.seed):
        state = RunEngine.initialize(config, started)
        for record in records[:3]:
            state, _ = RunEngine.advance(state, record, context_factory)
            payload, mark = checkpoint(state, mark)
            links.append(payload)

    restored = restore_checkpoints(links, _objects(strategy=_strategy(TRADES)))
    assert len(links) == 3 and all('"typed_config"' in link for link in links)
    _same(_config(restored).value, SETTINGS)

    def finished(state: RunState) -> Any:
        for record in records[3:]:
            state, _ = RunEngine.advance(state, record, context_factory)
        return digest_run(BacktestResult(run=RunEngine.finalize(state)))

    with id_scope(config.seed):
        whole = RunEngine.initialize(config, started)
        for record in records[:3]:
            whole, _ = RunEngine.advance(whole, record, context_factory)
        expected = finished(whole)
    with RunEngine.resume(restored):
        assert finished(restored) == expected


def test_a_live_session_keeps_them() -> None:
    strategy = ScriptedStrategy(live._STRATEGY, live._ASSET, {2.0: Decimal("10")})
    state = LiveSession.initialize(
        live._config(),
        start_strategy(
            create_runtime(),
            live._STRATEGY,
            strategy,
            config=TypedConfiguration.of(SETTINGS),
            subscriptions=frozenset({"quotes"}),
            at=1.0,
        ),
        BrokerEngine.initialize("VENUE-X", Decimal("1000000"), "USD"),
        live._ROUTING,
    )
    objects = live._objects()
    typed = replace(
        objects,
        pipeline=replace(objects.pipeline, configuration_types={live._STRATEGY: CLASSES}),
    )
    payload = deserialize(serialize(live_snapshot.capture(state)))
    restored = live_snapshot.restore(live_snapshot.from_primitives(payload), typed)
    held = restored.run.pipeline.strategy.strategies[live._STRATEGY].config
    _same(held.value, SETTINGS)
    with pytest.raises(StateDecodeError, match="needs the class Window, Side, Mode, Point"):
        live_snapshot.restore(live_snapshot.from_primitives(payload), objects)


def test_restating_an_older_states_instants_leaves_its_settings_as_they_were() -> None:
    """A migration to whole nanoseconds (ADR-0092) is of the run's instants, and of no setting."""

    settings = TypedConfiguration.of(SETTINGS | {"warm_up_until": 1.5})
    payload = _written(_state(settings))
    migrated = to_whole_nanoseconds(
        lambda: restore(from_primitives(payload), _objects()), Instant.exactly
    )
    assert migrated.moments == {1.0: Instant(nanoseconds=1_000_000_000)}
    assert _config(migrated.state) == settings
    assert type(_config(migrated.state).value["warm_up_until"]) is float


# --------------------------------------------------------------------------- #
# The classes are the host's
# --------------------------------------------------------------------------- #


def test_a_restore_names_each_class_it_was_not_given() -> None:
    snapshot = from_primitives(_written(_state(TypedConfiguration.of(SETTINGS))))
    message = (
        rf"strategy '{STRATEGY}' cannot be read back: config: needs the class Side, Point, and "
        r"none of that name was given\. .* RuntimeObjects\.configuration_types\.$"
    )
    with pytest.raises(StateDecodeError, match=message):
        restore(snapshot, _objects(classes=(Window, Mode)))
    with pytest.raises(StateDecodeError, match="needs the class Window"):
        restore(snapshot, _objects(classes=()))


def test_a_host_reads_the_settings_before_it_has_a_strategy() -> None:
    """A strategy built from its settings needs them first: the payload gives them."""

    snapshot = from_primitives(_written(_state(TypedConfiguration.of(SETTINGS))))
    recorded = snapshot.pipeline.strategy[0].config

    assert isinstance(recorded, TypedConfiguration)
    assert recorded.names == ("Window", "Side", "Mode", "Point")
    with pytest.raises(StrategyConfigurationError, match="is of the class Window, which was not"):
        _ = recorded.value
    _same(recorded.resolved(CLASSES).value, SETTINGS)


def test_a_class_of_that_name_that_is_not_the_one_is_refused() -> None:
    @dataclass(frozen=True)
    class Narrow:
        fast: int

    Narrow.__qualname__ = "Window"
    snapshot = from_primitives(_written(_state(TypedConfiguration.of(Window(5, 20)))))
    with pytest.raises(StateDecodeError, match=r"config: Window has no field 'slow'"):
        restore(snapshot, _objects(classes=(Narrow,)))


def _named(cls: type, name: str) -> type:
    """``cls`` as it would be if its author had called it ``name``."""

    cls.__qualname__ = name
    return cls


def test_a_class_that_has_changed_since_still_reads_what_it_can() -> None:
    @dataclass(frozen=True)
    class Wider:
        fast: int
        slow: int
        skip: int = 3

    @dataclass(frozen=True)
    class Needy:
        fast: int
        slow: int
        skip: int

    payload = _written(_state(TypedConfiguration.of({"window": Window(5, 20)})))
    snapshot = from_primitives(payload)
    restored = restore(snapshot, _objects(classes=(_named(Wider, "Window"),)))
    assert _config(restored).value == {"window": Wider(5, 20, 3)}
    assert _written(restored) == payload, "what was recorded is what was given"

    with pytest.raises(StateDecodeError, match=r"config\['window'\]: Window refused .* 'skip'"):
        restore(snapshot, _objects(classes=(_named(Needy, "Window"),)))


def test_a_class_renamed_since_is_supplied_under_the_name_it_had() -> None:
    class Spread(Window):
        """What ``Window`` is called now."""

    class Direction(enum.StrEnum):
        BUY = "buy"

    settings = TypedConfiguration.of({"window": Window(5, 20), "side": Side.BUY})
    snapshot = from_primitives(_written(_state(settings)))
    with pytest.raises(StateDecodeError, match="needs the class Window, Side"):
        restore(snapshot, _objects(classes=(Spread, Direction)))
    renamed = (_named(Spread, "Window"), _named(Direction, "Side"))
    restored = restore(snapshot, _objects(classes=renamed))
    assert _config(restored).value == {"window": Spread(5, 20), "side": Direction.BUY}
    assert _config(restored) == settings


# --------------------------------------------------------------------------- #
# The payload's version, and a damaged one
# --------------------------------------------------------------------------- #


def test_a_payload_says_which_way_its_settings_are_written_once() -> None:
    payload = _written(_state(TypedConfiguration.of({"a": (1,)})))
    both = copy.deepcopy(payload)
    _record(both)["config"] = {"a": [1]}
    with pytest.raises(StateDecodeError, match="carries both 'config' and 'typed_config'"):
        from_primitives(both)

    neither = copy.deepcopy(payload)
    del _record(neither)["typed_config"]
    with pytest.raises(StateDecodeError, match="config"):
        from_primitives(neither)


@pytest.mark.parametrize("declared", [8, 9])
def test_an_older_version_never_carried_typed_settings(declared: int) -> None:
    payload = _written(_state(TypedConfiguration.of({"a": (1,)})))
    payload["pipeline"]["schema_version"] = declared
    with pytest.raises(StateDecodeError, match=rf"version {declared} .* introduced at version 10"):
        from_primitives(payload)


def test_the_newest_version_is_declared_by_a_run_that_needs_it() -> None:
    payload = _written(_state({"a": [1]}))
    payload["pipeline"]["schema_version"] = 10
    with pytest.raises(StateDecodeError, match="declares schema version 10"):
        from_primitives(payload)


def _paths(node: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    yield at
    if isinstance(node, dict):
        for key in node:
            yield from _paths(node[key], (*at, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from _paths(item, (*at, index))


def test_a_damaged_record_is_refused_or_is_what_it_says() -> None:
    """Every part of the recorded settings damaged seven ways: 0 raw errors, 0 silent readings."""

    recorded = _record(_written(_state(TypedConfiguration.of(SETTINGS))))["typed_config"]
    payload = _written(_state(TypedConfiguration.of(SETTINGS)))
    changes: tuple[Callable[[Any], Any], ...] = (
        *(lambda _: None, lambda _: 7, lambda _: "x", lambda _: [], lambda _: {}),
        *(lambda part: [part], lambda part: {"tuple": part}),
    )
    refused = read = 0
    for at in _paths(recorded):
        for change in changes:
            damaged = {"root": copy.deepcopy(recorded)}
            parent: Any = damaged
            for step in ("root", *at[:-1]) if at else ():
                parent = parent[step]
            parent[at[-1] if at else "root"] = change(parent[at[-1] if at else "root"])
            _record(payload)["typed_config"] = damaged["root"]
            try:
                restored = restore(from_primitives(payload), _objects())
            except StateDecodeError as error:
                assert STRATEGY in str(error) or "strategy[0].typed_config" in str(error)
                refused += 1
                continue
            read += 1
            assert _record(_written(restored))["typed_config"] == damaged["root"]
            assert TypedConfiguration.of(_config(restored).value) == _config(restored)
    assert refused > 300 and read > 50


# --------------------------------------------------------------------------- #
# The value itself
# --------------------------------------------------------------------------- #


def test_it_is_made_once_and_nothing_changes_it() -> None:
    given = {"windows": [5, 20]}
    settings = TypedConfiguration.of(given)
    given["windows"].append(60)
    settings.value["windows"].append(90)

    assert settings.value == {"windows": [5, 20]}
    assert settings.value is not settings.value


def test_two_are_equal_when_their_settings_are() -> None:
    one, other = TypedConfiguration.of({"a": 1, "b": 2}), TypedConfiguration.of({"a": 1, "b": 2})
    assert one == other and hash(one) == hash(other) and one is not other
    assert one != TypedConfiguration.of({"b": 2, "a": 1}), "a mapping's order is its own"
    assert one != TypedConfiguration.of({"a": 1.0, "b": 2})
    window = TypedConfiguration.of(Window(1, 2))
    assert window == TypedConfiguration.from_primitives(json.loads(window.text))
    assert "Window" in repr(window) and "classes" not in repr(window)


def test_one_inside_a_plain_configuration_is_recorded_as_the_object_it_is() -> None:
    settings = TypedConfiguration.of({"width": Decimal("2.50")})
    restored = restore(from_primitives(_written(_state({"inner": settings}))), _objects())

    assert _config(restored) == {"inner": json.loads(settings.text)}
    assert TypedConfiguration.from_primitives(_config(restored)["inner"]) == settings


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "is not JSON text"),
        (b'{"value":1,"version":1}', "is not the one text"),
        (None, "is not JSON text"),
        ("[" * 100_000, "is not JSON text"),
        ("9" * 5_000, "is not JSON text"),
        ("1", "states its version and its value"),
        ('{"version":1}', "states its version and its value"),
        ('{"also":1,"value":1,"version":1}', "states its version and its value"),
        ('{"value":1,"version":2}', "of version 2; this release reads version 1"),
        ('{"value":1,"version":true}', "of version True; this release reads version 1"),
        ('{"value":1,"version":1.0}', "of version 1.0; this release reads version 1"),
        ('{"value": 1, "version": 1}', "is not the one text"),
        ('{"version":1,"value":1}', "is not the one text"),
        ('{"value":1,"value":1,"version":1}', "is not the one text"),
        ('{"value":1.50,"version":1}', "is not the one text"),
        ('{"value":NaN,"version":1}', "is not JSON"),
        ('{"value":{"money":"1"},"version":1}', "names no type this release keeps"),
    ],
    ids=lambda case: repr(case)[:40],
)
def test_no_other_text_makes_one(text: Any, message: str) -> None:
    with pytest.raises(StrategyConfigurationError, match=message):
        TypedConfiguration(text)


@pytest.mark.parametrize(
    "payload", [1, None, [], {"version": 1}, {1: 2, "a": 3}, {"value": object()}]
)
def test_no_other_payload_records_one(payload: Any) -> None:
    with pytest.raises(StrategyConfigurationError):
        TypedConfiguration.from_primitives(payload)


@dataclass(frozen=True)
class Scaled:
    """Given in basis points, and held as a fraction."""

    limit: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "limit", self.limit / 10_000)


def test_what_would_not_read_back_is_refused_before_a_run_starts() -> None:
    with pytest.raises(StrategyConfigurationError, match=r"^config\['a'\]: a builtins\.object is"):
        TypedConfiguration.of({"a": object()})
    with pytest.raises(StrategyConfigurationError, match=r"^config\.limit: Scaled makes Decimal"):
        TypedConfiguration.of(Scaled(Decimal("5")))
    with pytest.raises(StrategyConfigurationError, match="is a TypedConfiguration already"):
        TypedConfiguration.of(TypedConfiguration.of(1))


# --------------------------------------------------------------------------- #
# A class that says how it is configured
# --------------------------------------------------------------------------- #


class Asks(ScriptedStrategy):
    configuration_type = TypedConfiguration


class Declares(ScriptedStrategy):
    configuration_type = Window


def test_a_class_may_ask_for_one() -> None:
    with pytest.raises(
        StrategyConfigurationError, match="expected a TypedConfiguration, found dict"
    ):
        _started({"a": 1}, _strategy(cls=Asks))
    settings = TypedConfiguration.of(SETTINGS)
    state = _state(settings, _strategy(cls=Asks))
    restored = restore(from_primitives(_written(state)), _objects(strategy=_strategy(cls=Asks)))
    assert _config(restored) == settings
    _same(_config(restored).value, SETTINGS)


def test_types_never_recorded_are_not_made_up() -> None:
    """A run started without them, restored under a class that has since come to ask for them."""

    payload = _written(_state({"width": Decimal("2.50")}))
    _record(payload)["instance_type"] = Asks.__name__
    with pytest.raises(StateDecodeError, match=r"recorded its configuration without its types\. "):
        restore(from_primitives(payload), _objects(strategy=_strategy(cls=Asks)))


def test_a_class_that_declares_its_type_is_given_the_value_itself() -> None:
    with pytest.raises(StrategyConfigurationError, match="give it the value itself"):
        _started(TypedConfiguration.of(Window(5, 20)), _strategy(cls=Declares))
    assert _started(Window(5, 20), _strategy(cls=Declares)).strategies[STRATEGY].config == Window(
        5, 20
    )


def test_a_run_keeps_the_way_it_was_started_when_its_class_comes_to_declare_a_type() -> None:
    """The value is held to the type, and the record, and so the run's identity, stays."""

    settings = TypedConfiguration.of(Window(5, 20))
    payload = _written(_state(settings))
    _record(payload)["instance_type"] = Declares.__name__
    restored = restore(from_primitives(payload), _objects(strategy=_strategy(cls=Declares)))
    assert _config(restored) == settings
    assert _written(restored) == payload

    other = _written(_state(TypedConfiguration.of({"fast": 5})))
    _record(other)["instance_type"] = Declares.__name__
    with pytest.raises(StateDecodeError, match="config: expected a Window, found dict"):
        restore(from_primitives(other), _objects(strategy=_strategy(cls=Declares)))


def test_each_member_of_an_ensemble_says_for_itself() -> None:
    def member(name: str, configured: Any) -> Member:
        return Member(name, ScriptedStrategy(name, ASSET, {}), configured, frozenset({"quotes"}))

    settings = TypedConfiguration.of({"windows": (5, 20)})
    runtime = start_ensemble(
        create_runtime(), (member("A", settings), member("B", {"windows": (5, 20)})), at=1.0
    )
    state = BacktestEngine.initialize(backtest_config("A"), runtime)
    payload = _written(state)
    first, second = payload["pipeline"]["strategy"]
    assert "typed_config" in first and "config" not in first
    assert second["config"] == {"windows": [5, 20]} and "typed_config" not in second

    objects = _objects()
    strategies = {name: ScriptedStrategy(name, ASSET, {}) for name in ("A", "B")}
    restored = restore(
        from_primitives(payload),
        replace(objects, pipeline=replace(objects.pipeline, strategies=strategies)),
    )
    held = restored.pipeline.strategy.strategies
    assert held["A"].config.value == {"windows": (5, 20)}
    assert held["B"].config == {"windows": [5, 20]}


# --------------------------------------------------------------------------- #
# The declared way, corrected
# --------------------------------------------------------------------------- #


def _declaring(declared: Any) -> type[ScriptedStrategy]:
    class Declared(ScriptedStrategy):
        configuration_type = declared

    return Declared


def _back(declared: Any, value: Any, written: bool) -> Any:
    """``value`` after a run of a class declaring ``declared``, from memory or through its text."""

    cls = _declaring(declared)
    state = _state(value, _strategy(cls=cls))
    snapshot = from_primitives(_written(state)) if written else capture(state)
    return _config(restore(snapshot, _objects(strategy=_strategy(cls=cls))))


DECLARED: tuple[tuple[Any, Any], ...] = (
    (Decimal, Decimal("10.00")),
    (tuple[int, ...], (2, 4)),
    (dict[int, str], {1: "one", 2: "two"}),
    (list[Window], [Window(2, 4)]),
    (Side, Side.BUY),
    (Mode, Mode.FAST),
    (UUID, UUID(int=7)),
    (Window, Window(2, 4)),
    (Decimal | None, None),
    (Any, {"native": [1, 2.5, None, True, "s"]}),
    # Declarable since v4.4: what the encoder writes as one text.
    (Instant, Instant(nanoseconds=1_700_000_000_000_000_100)),
    (date, date(2026, 1, 5)),
    (time, time(16, 0, 0, 5)),
    (dict[Instant, date], {Instant(nanoseconds=7): date(2026, 1, 5)}),
)


@pytest.mark.parametrize(("declared", "value"), DECLARED, ids=repr)
@pytest.mark.parametrize("written", [True, False], ids=["written", "in memory"])
def test_a_declared_configuration_is_read_back_from_text_and_from_memory(
    declared: Any, value: Any, written: bool
) -> None:
    """V44-F46: a snapshot nobody had written out was refused, its value not being its text."""

    _same(_back(declared, value, written), value)


def test_a_snapshot_in_memory_is_still_held_to_the_declared_type() -> None:
    snapshot = capture(_state((1, 2)))
    (record,) = snapshot.pipeline.strategy
    named = replace(record, instance_type=Declares.__name__)
    changed = replace(snapshot, pipeline=replace(snapshot.pipeline, strategy=(named,)))
    with pytest.raises(StateDecodeError, match="is not of the type its class declares"):
        restore(changed, _objects(strategy=_strategy(cls=Declares)))


@dataclass(frozen=True)
class Padded:
    """Given a width and a padding it adds to it, of which it keeps the sum."""

    width: int
    padding: InitVar[int] = 1

    def __post_init__(self, padding: int) -> None:
        object.__setattr__(self, "width", self.width + padding)


@dataclass(frozen=True)
class Counted:
    """Adds its names to the count it is given, and so again each time it is built."""

    names: tuple[str, ...]
    count: int = field(default=0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "count", self.count + len(self.names))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (
            Scaled(Decimal("5")),
            r"config\.limit: Scaled makes Decimal\('5E-8'\) of the Decimal\('0\.0",
        ),
        (Padded(5), r"config\.width: Padded makes 7 of the 6 recorded"),
        (Counted(("a", "b")), r"config\.count: Counted makes 4 of the 2 recorded"),
    ],
    ids=["scaled", "padded", "counted"],
)
def test_a_dataclass_that_changes_what_was_recorded_is_refused_by_name(
    value: Any, message: str
) -> None:
    """V44-F47: until v4.4 the run went on with the other value in its record."""

    with pytest.raises(StateDecodeError, match=message):
        _back(type(value), value, written=True)
    assert _back(type(value), value, written=False) == value, "nothing is rebuilt from memory"


@dataclass(frozen=True)
class Retyped:
    """Has come to hold the text of the number it is given: the record of the two is one."""

    width: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "width", str(self.width))


def test_a_dataclass_that_changes_only_the_type_of_what_was_recorded_is_refused() -> None:
    with pytest.raises(StrategyConfigurationError, match=r"config\.width: expected Decimal, found"):
        decode_configuration({"width": "2.50"}, Retyped, recorded=True)


def test_a_payload_so_refused_is_still_read_without_the_declaration() -> None:
    """The settings as JSON reads them, and the run's identity as it was saved."""

    cls = _declaring(Scaled)
    payload = _written(_state(Scaled(Decimal("5")), _strategy(cls=cls)))
    undeclared = type(cls.__name__, (ScriptedStrategy,), {})
    restored = restore(from_primitives(payload), _objects(strategy=_strategy(cls=undeclared)))
    assert _config(restored) == {"limit": "0.0005"}
    assert _written(restored) == payload


@dataclass(frozen=True)
class Tidied:
    """Holds its names in one order, its weights in another, and both in a dict of its own."""

    names: tuple[str, ...]
    weights: Mapping[str, Decimal]
    side: Side = Side.BUY

    def __post_init__(self) -> None:
        object.__setattr__(self, "names", tuple(sorted(self.names)))
        ranked = sorted(self.weights.items(), key=lambda item: -item[1])
        object.__setattr__(self, "weights", dict(ranked))


def test_a_dataclass_that_only_tidies_what_it_is_given_reads_back() -> None:
    """What was recorded is tidy already: the order of a mapping is no part of its record."""

    value = Tidied(("b", "a"), {"A": Decimal("0.10"), "B": Decimal("0.90")})
    restored = _back(Tidied, value, written=True)
    assert restored == value
    assert list(restored.weights) == ["B", "A"]


class Way(enum.Enum):
    """``BUY`` was a member of its own, and is kept as another name of ``LONG``."""

    LONG = 1
    BUY = 1


@dataclass(frozen=True)
class Held:
    way: Way


def test_a_member_kept_as_an_alias_of_another_still_reads() -> None:
    recorded = {"way": "Way.BUY"}
    assert decode_configuration(recorded, Held, recorded=True) == Held(Way.LONG)


def test_an_authored_configuration_is_still_built_by_its_class() -> None:
    """An experiment's candidate is what a configuration is made from, not a record of one."""

    assert decode_configuration({"limit": "5"}, Scaled).limit == Decimal("0.0005")
    with pytest.raises(StrategyConfigurationError, match="cannot be rebuilt from it"):
        decode_configuration({"limit": "5"}, Scaled, recorded=True)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (time(9, 30, tzinfo=UTC), "has a zone or a fold, which its recorded text would drop"),
        (time(1, 30, fold=1), "has a zone or a fold, which its recorded text would drop"),
        ("09:30:00", "expected time, found str"),
    ],
    ids=["zone", "fold", "text"],
)
def test_a_time_its_text_does_not_say_is_refused_at_configure(value: Any, message: str) -> None:
    with pytest.raises(StrategyConfigurationError, match=message):
        _started(value, _strategy(cls=_declaring(time)))


@pytest.mark.parametrize(
    ("declared", "recorded", "message"),
    [
        (time, "09:30", "'09:30' is not the text a time is written as"),
        (time, "09:30:00+01:00", "has a zone or a fold"),
        (time, "noon", "'noon' is not the text of a time"),
        (time, 930, "expected the text of a time, found int 930"),
        (date, "20260105", "'20260105' is not the text a date is written as"),
        (date, "2026-02-30", "'2026-02-30' is not the text of a date"),
        (date, None, "expected the text of a date, found NoneType None"),
        (Instant, "0017ns", "'0017ns' is not the text (of )?an Instant"),
        (Instant, 1.5, "expected the text of an Instant, found float 1.5"),
        (dict[Instant, int], {"1.5": 1}, "'1.5' is not the text of an Instant"),
    ],
    ids=repr,
)
def test_no_other_text_of_a_moment_is_read(declared: Any, recorded: Any, message: str) -> None:
    with pytest.raises(StrategyConfigurationError, match=message):
        decode_configuration(recorded, declared)
