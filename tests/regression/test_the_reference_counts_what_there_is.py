"""What ``nowandfuture.md`` counts is counted here too (v4.5 documentation audit).

It said for three releases that there were 43 packages, and named in no table the four that v4.3
had added. It gave ``RunState`` eight fields when it had twelve, and a strategy's context nine.
Nothing read those figures, and each was true when it was written.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from alphalab.runtime.execution_pipeline import ExecutionPipelineState
from alphalab.runtime.run import RunState
from alphalab.strategy.context import StrategyContext

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "nowandfuture.md").read_text(encoding="utf-8")
NUMBERS = {
    word: n for n, word in enumerate(["ten", "eleven", "twelve", "thirteen", "fourteen"], 10)
}


def _section(number: int) -> str:
    """One numbered section, whole."""

    start = TEXT.index(f"\n# {number}. ")
    return TEXT[start : TEXT.index(f"\n# {number + 1}. ")]


def test_every_package_is_counted_and_named() -> None:
    section = _section(4)
    packages = sorted(p.parent.name for p in (ROOT / "alphalab").glob("*/__init__.py"))

    counted = re.search(r"All (\d+) packages", section)
    assert counted is not None and int(counted[1]) == len(packages)
    assert [name for name in packages if f"`{name}`" not in section] == []


def test_each_states_fields_are_counted() -> None:
    section = _section(3)

    for state in (ExecutionPipelineState, RunState):
        counted = re.search(rf"`{state.__name__}` \((\d+) fields\)", section)
        assert counted is not None, state.__name__
        assert int(counted[1]) == len(dataclasses.fields(state)), state.__name__


def test_what_a_strategy_may_see_is_counted_and_named() -> None:
    section = _section(11)
    names = [field.name for field in dataclasses.fields(StrategyContext)]

    counted = re.search(r"`StrategyContext`, (\w+) fields", section)
    assert counted is not None and NUMBERS[counted[1]] == len(names)
    assert [name for name in names if f"`{name}`" not in section] == []
