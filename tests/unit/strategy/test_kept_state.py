"""A strategy's state, kept with its types (V45-F48, ADR-0117)."""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from typing import Any, NamedTuple

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.persistence import deserialize, serialize
from alphalab.strategy import KeepsState
from alphalab.strategy.exceptions import StrategyValidationError
from alphalab.strategy.protocol import BaseStrategy, StrategyStateProtocol

D = Decimal


class Mode(Enum):
    CALM = auto()
    WILD = auto()


@dataclass(frozen=True)
class Seen:
    price: Decimal
    on: date


class Bought(NamedTuple):
    units: int
    at: Decimal


class Ranks(KeepsState):
    """Keeps something of every kind, and a setting it does not keep."""

    KEEPS = ("closes", "bought", "mode", "last", "best", "days")
    KEPT_CLASSES = (Mode, Seen, Bought)

    def __init__(self, window: int = 3) -> None:
        self.window = window
        self.closes: dict[str, deque[Decimal]] = {}
        self.bought: dict[int, Bought] = {}
        self.mode = Mode.CALM
        self.last: Seen | None = None
        self.best = -math.inf
        self.days: set[date] = set()


def _through_text(strategy: Any) -> Any:
    """What a saved run hands back: the state as it is once it has been text."""

    return deserialize(serialize(strategy.capture_state()))


def _busy() -> Ranks:
    one = Ranks()
    one.closes = {"A": deque([D("1.50"), D("2")], maxlen=3), "B": deque(maxlen=None)}
    one.bought = {7: Bought(100, D("1.50"))}
    one.mode, one.last, one.best = Mode.WILD, Seen(D("2.0"), date(2026, 3, 2)), 1.25
    one.days = {date(2026, 3, 2), date(2026, 2, 27)}
    return one


def test_everything_named_comes_back_as_it_was() -> None:
    before, after = _busy(), Ranks(window=5)
    after.restore_state(_through_text(before), before.strategy_state_version())
    for name in Ranks.KEEPS:
        assert getattr(after, name) == getattr(before, name), name
    assert type(after.closes["A"]) is deque and after.closes["A"].maxlen == 3
    assert after.closes["B"].maxlen is None
    assert str(after.closes["A"][0]) == "1.50" and type(after.bought[7]) is Bought
    # A setting is what it was built with, and what is kept is its own: the text is not shared.
    assert after.window == 5
    after.closes["A"].append(D(3))
    assert len(before.closes["A"]) == 2
    assert _through_text(after) != _through_text(before)


def test_it_is_the_state_protocol_and_a_plain_strategy() -> None:
    strategy: StrategyStateProtocol = Ranks()
    assert isinstance(strategy, BaseStrategy) and strategy.strategy_state_version() == 1

    class Nothing(KeepsState):
        pass

    assert Nothing().capture_state() == {}
    Nothing().restore_state({}, 1)


def test_the_text_is_the_typed_form_and_stays_so() -> None:
    """A state written by one release is read by the next: these are its bytes."""

    text = json.dumps(_busy().capture_state(), sort_keys=True)
    assert json.loads(text)["closes"] == {
        "dict": [
            ["A", {"deque": [[{"decimal": "1.50"}, {"decimal": "2"}], 3]}],
            ["B", {"deque": [[], None]}],
        ]
    }
    assert json.loads(text)["mode"] == {"enum": ["Mode", "WILD"]}


def test_what_cannot_be_kept_is_refused_when_it_is_saved() -> None:
    lost = Ranks()
    del lost.mode
    with pytest.raises(StrategyValidationError, match="keeps 'mode', and it was never set"):
        lost.capture_state()
    strange = Ranks()
    strange.last = object()  # type: ignore[assignment]
    with pytest.raises(AlphaLabValidationError, match="last"):
        strange.capture_state()

    class Forgets(KeepsState):
        KEEPS = ("mode",)
        mode = Mode.CALM

    with pytest.raises(StrategyValidationError, match="mode holds a Mode, which"):
        Forgets().capture_state()


def test_a_state_of_another_shape_changes_nothing() -> None:
    held = _busy()
    kept = _through_text(held)
    with pytest.raises(StrategyValidationError, match="at version 1, and this is at 2"):
        held.restore_state(kept, 2)
    for payload in ({}, {**kept, "more": 1}, "closes"):
        with pytest.raises(StrategyValidationError, match="and this state is of"):
            held.restore_state(payload, 1)
    fresh = Ranks()
    with pytest.raises(AlphaLabValidationError):
        fresh.restore_state({**kept, "days": {"set": "no list"}}, 1)
    assert fresh.closes == {} and fresh.mode is Mode.CALM
