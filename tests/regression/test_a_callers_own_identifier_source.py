"""What a caller's own identifier source is asked for, and what becomes of its answer.

``use_id_source`` takes a ``Callable[[], str]``, and has since it was introduced
(v2.2). ``new_id`` returns the very object the source answered -- a subclass of
``str`` stays that subclass -- and every engine records its ``str()``. FUT-054's
bounded work (v4.4, D-16) had ``new_id`` convert the answer itself, so that eight
sites a record passes could drop their own ``str``: a caller whose source answers
a ``str`` of its own got another object back, and from one whose ``str()`` is not
its value, another value. That was found before release. ``new_id`` hands the
answer on again, and those sites mint their text in one call of their own. Each
test here holds one half of the contract, in ``new_id`` and in what a run records.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from decimal import Decimal
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.common import ids
from alphalab.common.ids import DeterministicIdSource, new_id, use_id_source
from alphalab.execution.engine import ExecutionEngine
from alphalab.execution.policy import LiquidityCappedFill
from alphalab.market.engine import MarketEngine
from alphalab.risk.engine import RiskEngine
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    running_strategy_state,
    sized_quote,
)

ROOT = Path(__file__).resolve().parents[2]
TEXT = "00000000-0000-4000-8000-0000000000aa"


class _Told(str):
    """A ``str`` of a caller's own, which says where it came from."""

    __slots__ = ()
    origin = "the caller's source"


class _Shown(str):
    """A ``str`` whose ``str()`` is not its value."""

    __slots__ = ()

    def __str__(self) -> str:
        return f"shown {self[:8]}"


class _Mixed(str, Enum):  # noqa: UP042 -- its str() is its name, which a StrEnum's is not
    ONE = TEXT


class _Named(StrEnum):
    ONE = TEXT


# --- new_id ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [TEXT, _Told(TEXT), _Shown(TEXT), _Mixed.ONE, _Named.ONE],
    ids=["a str", "a subclass", "a subclass shown otherwise", "a str enum", "a StrEnum"],
)
def test_new_id_returns_the_object_the_source_answered(answer: str) -> None:
    """Each is a ``str``, so each is within the contract, and is what the caller gets."""

    with use_id_source(lambda: answer):
        assert new_id() is answer


@pytest.mark.parametrize("answer", [UUID(TEXT), 7, None], ids=["a UUID", "an int", "None"])
def test_an_answer_outside_the_contract_is_not_made_into_one_within_it(answer: Any) -> None:
    """Never supported, never checked, and not quietly converted: ``None`` is not ``"None"``."""

    with use_id_source(lambda: answer):
        assert new_id() is answer


def test_a_subclass_of_the_seeded_source_answers_for_itself() -> None:
    class Telling(DeterministicIdSource):
        def __call__(self) -> str:
            return _Told(super().__call__())

    alone = DeterministicIdSource(5)
    with use_id_source(Telling(5)):
        minted = [new_id() for _ in range(40)]

    assert all(isinstance(each, _Told) for each in minted)
    assert minted == [alone() for _ in range(40)]


# --- what an engine records -----------------------------------------------------------


@pytest.mark.parametrize(
    "mint",
    [
        ids._new_id_text,
        AllocationEngine._create_id,
        RiskEngine._create_id,
        MarketEngine._create_event_id,
        ExecutionEngine._create_event_id,
    ],
    ids=["the mint itself", "allocation", "risk", "market", "execution"],
)
@pytest.mark.parametrize("answer", [_Told(TEXT), _Shown(TEXT), _Mixed.ONE, UUID(TEXT)])
def test_an_engine_mints_the_text_of_what_the_source_answered(
    mint: Callable[[], str], answer: Any
) -> None:
    with use_id_source(lambda: answer):
        minted = mint()
        wrapped = str(new_id())

    assert type(minted) is str
    assert minted == wrapped


STRATEGY = "00000000-0000-4000-8000-0000000000ab"
ASSET = "00000000-0000-4000-8000-0000000000ac"
PLAN = {2.0: Decimal("10"), 4.0: Decimal("-10"), 5.0: Decimal("60")}
#: One of each for every run: a strategy and a simulator are equal only to themselves.
CONFIG = pipeline_config(STRATEGY)
START = running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, PLAN))


def _run(answer: Callable[[str], Any]) -> ExecutionPipelineState:
    """Six quotes that buy, sell and leave an order part filled, their ids ``answer``'s own."""

    texts = DeterministicIdSource(54)
    with use_id_source(lambda: answer(texts())):
        state = ExecutionPipeline.initialize(CONFIG, START, 1.0)
        for index in range(6):
            state = ExecutionPipeline.process_quote(
                state,
                sized_quote(ASSET, 2.0 + index, Decimal("100") + index, Decimal("40")),
                context_factory,
                fill_policy=LiquidityCappedFill(Decimal("0.5")),
            ).state
    return state


def _held(value: object, seen: dict[int, object]) -> Iterator[object]:
    """Every value ``value`` holds, through its dataclasses, mappings, sequences and sets."""

    if id(value) in seen:
        return
    seen[id(value)] = value
    yield value
    inner: list[object] = []
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        inner = [getattr(value, item.name) for item in dataclasses.fields(value)]
    elif isinstance(value, Mapping):
        inner = [part for pair in value.items() for part in pair]
    elif isinstance(value, Sequence | AbstractSet) and not isinstance(value, str | bytes):
        inner = list(value)
    for each in inner:
        yield from _held(each, seen)


def test_a_run_records_the_text_and_never_the_callers_own_object() -> None:
    """The whole path, whatever the source answers: the same state, text and nothing else."""

    plain = _run(str)
    assert len(plain.fills) >= 3 and plain.oms.events and plain.risk.events
    recorded = {type(each) for each in _held(plain, {})}
    assert str in recorded and _Told not in recorded

    told = _run(_Told)
    assert told == plain
    assert [each for each in _held(told, {}) if isinstance(each, _Told)] == []

    # A UUID is outside the contract, and every engine has always recorded its text.
    assert _run(UUID) == plain


def test_the_mint_in_one_call_is_used_where_a_record_passes_and_nowhere_else() -> None:
    """Every other module mints through ``new_id``, by which the determinism guards know it."""

    users = {
        path.relative_to(ROOT).as_posix()
        for tree in ("alphalab", "distributions")
        for path in (ROOT / tree).rglob("*.py")
        if "_new_id_text" in path.read_text(encoding="utf-8")
    }

    assert users == {
        "alphalab/common/ids.py",
        "alphalab/allocation/engine.py",
        "alphalab/execution/engine.py",
        "alphalab/execution/simulator.py",
        "alphalab/market/engine.py",
        "alphalab/oms/engine.py",
        "alphalab/risk/engine.py",
    }
