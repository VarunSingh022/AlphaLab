"""What an object says of itself is the same in every process, whatever it holds."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any

from alphalab.common.description import describe, type_named


class Side(Enum):
    LONG = 1


@dataclass
class Node:
    name: str
    held: dict[str, Any] = field(default_factory=dict)


class Plain:
    __slots__ = ("_rate", "parent")

    def __init__(self, rate: Decimal) -> None:
        self._rate = rate
        self.parent: object = None


def test_each_kind_of_value_is_written_by_what_it_holds() -> None:
    assert describe(Node("a", {"side": Side.LONG, "rates": {Decimal("0.10"), 2}})) == (
        "Node(name='a', held={'rates': {0.10, 2}, 'side': Side.LONG})"
    )
    assert describe(Plain(Decimal("0.5"))) == "Plain(rate=0.5, parent=None)"
    assert describe(object()) == "builtins.object" and type_named(Side.LONG).endswith("Side")


def test_an_object_that_holds_itself_is_written_where_it_comes_round() -> None:
    """A margin model that knows the book it is of, which knows its model (V45-F93)."""

    model, book = Plain(Decimal(1)), Node("book")
    model.parent, book.held["model"] = book, model

    assert describe(model) == "Plain(rate=1, parent=Node(name='book', held={'model': ...}))"


def test_what_is_held_twice_and_not_within_itself_is_written_twice() -> None:
    rate = Plain(Decimal(2))

    assert describe((rate, rate)) == "(Plain(rate=2, parent=None), Plain(rate=2, parent=None))"


def test_it_is_the_same_under_another_hash_seed() -> None:
    said = {
        subprocess.run(
            [sys.executable, "-c", "from alphalab.common.description import describe;"
             "print(describe({'b', 'a', 'd', 'c'}))"],
            env={"PYTHONHASHSEED": seed, "PYTHONPATH": ":".join(sys.path)},
            capture_output=True, text=True, check=True,
        ).stdout
        for seed in ("1", "2")
    }  # fmt: skip
    assert said == {"{'a', 'b', 'c', 'd'}\n"}
