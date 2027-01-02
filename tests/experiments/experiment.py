"""What an experiment is, and how its record is held to what it does.

An experiment is a module here: a hypothesis, the market it is about, and five iterations. Each is
a test that runs the engine, checks it against arithmetic done outside and returns what it measured.
``docs/audit/scripts/experiments_v45.py`` runs them all and writes the register,
``docs/work/v4.5.0/strategies.json``. Every later run of the suite holds each iteration to what the
register says it measured, so no figure there is one the code does not give.

A figure is kept to four significant digits, or exactly where it is money or a count.
"""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[2]
REGISTER: Final = ROOT / "docs" / "work" / "v4.5.0" / "strategies.json"

type Results = Mapping[str, object]

#: What the five iterations are about, unless one says otherwise.
TITLES: Final = (
    "Initial formulation",
    "Research correctness",
    "Instrument and portfolio realism",
    "Execution and risk realism",
    "Robustness",
)


def said(value: object) -> object:
    """A measured value as the register writes it."""

    if isinstance(value, bool | int | str) or value is None:
        return value
    if isinstance(value, Decimal):
        plain = format(value, "f")
        return plain.rstrip("0").rstrip(".") if "." in plain else plain
    if isinstance(value, float):
        return float(f"{value:.4g}")
    if isinstance(value, Mapping):
        return {str(key): said(held) for key, held in value.items()}
    if isinstance(value, Sequence):
        return [said(each) for each in value]
    raise TypeError(f"A result is a number, words or a collection of them, got {value!r}.")


@dataclass(frozen=True, slots=True)
class Iteration:
    """One iteration: what it is about, why it was made, what it changed and the test it is."""

    number: int
    title: str
    why: str
    changed: str
    remains: str
    found: tuple[str, ...]
    test: str
    perform: Callable[[], Results]


@functools.cache
def _register() -> dict[tuple[str, int], object]:
    if not REGISTER.exists():
        return {}
    held = json.loads(REGISTER.read_text(encoding="utf-8"))
    steps = {
        (each["id"], step["number"]): step["results"]
        for each in held["strategies"]
        for step in each["iterations"]
    }
    return steps | {(each["id"], 0): each["results"] for each in held.get("together", ())}


@dataclass(slots=True)
class Experiment:
    """A strategy, what it is for, and its iterations as they are declared below it.

    Attributes:
        number: Its place in the register.
        title: What it does.
        hypothesis: What it says of a market.
        rationale: Why that might be so.
        markets: Where.
        instruments: What is traded and what is read.
        data: What the prices are, and where they came from: recorded, or simulated and by what.
        conventions: The market conventions it rests on, by their number in the record of them.
        construction: How a view becomes a book.
        execution: How the book becomes fills.
        risk_and_accounting: What limits it, and what the ledger has to get right.
        limitations: What it still does not show, after five iterations.
    """

    number: int
    title: str
    hypothesis: str
    rationale: str
    markets: tuple[str, ...]
    instruments: str
    data: str
    conventions: tuple[str, ...]
    construction: str
    execution: str
    risk_and_accounting: str
    limitations: str
    iterations: list[Iteration] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"S45-{self.number:02d}"

    def iteration(
        self,
        *,
        why: str,
        changed: str,
        remains: str,
        found: tuple[str, ...] = (),
        title: str = "",
    ) -> Callable[[Callable[[], Results]], Callable[[], None]]:
        """The next iteration: the test under it returns what it measured."""

        def declare(perform: Callable[[], Results]) -> Callable[[], None]:
            number = len(self.iterations) + 1
            path = Path(inspect.getfile(perform)).resolve().relative_to(ROOT).as_posix()
            self.iterations.append(
                Iteration(number, title or TITLES[number - 1], why, changed, remains, found,
                          f"{path}::{perform.__name__}", perform)
            )  # fmt: skip

            @functools.wraps(perform)
            def test() -> None:
                measured = json.loads(json.dumps(said(perform())))
                held = _register().get((self.id, number))
                assert measured == held, (
                    f"{self.id} iteration {number} measured {measured}, and the register says "
                    f"{held}. If the change is meant, run docs/audit/scripts/experiments_v45.py."
                )

            # A test takes no fixture, and what pytest reads is the function it wraps.
            test.__annotations__ = {"return": None}
            return test

        return declare


#: Every scenario of several strategies in one account, in the order they are declared.
TOGETHER: Final[list[Together]] = []


@dataclass(slots=True)
class Together:
    """Strategies of different kinds in one account, and one thing that touches them all.

    Attributes:
        number: Its place in the register.
        title: What happens.
        strategies: What each of them does.
        shares: What they have in common.
        question: What might go wrong where each alone is right.
        data: What the prices are.
        limitations: What it does not show.
    """

    number: int
    title: str
    strategies: tuple[str, ...]
    shares: str
    question: str
    data: str
    limitations: str
    found: tuple[str, ...] = ()
    test: str = ""
    perform: Callable[[], Results] | None = None

    @property
    def id(self) -> str:
        return f"T45-{self.number:02d}"

    def checked(
        self, *, found: tuple[str, ...] = ()
    ) -> Callable[[Callable[[], Results]], Callable[[], None]]:
        """The scenario's test: the function under it returns what it measured."""

        def declare(perform: Callable[[], Results]) -> Callable[[], None]:
            path = Path(inspect.getfile(perform)).resolve().relative_to(ROOT).as_posix()
            self.found, self.perform = found, perform
            self.test = f"{path}::{perform.__name__}"
            TOGETHER.append(self)

            @functools.wraps(perform)
            def test() -> None:
                measured = json.loads(json.dumps(said(perform())))
                held = _register().get((self.id, 0))
                assert measured == held, (
                    f"{self.id} measured {measured}, and the register says {held}. If the change "
                    "is meant, run docs/audit/scripts/experiments_v45.py."
                )

            test.__annotations__ = {"return": None}
            return test

        return declare
