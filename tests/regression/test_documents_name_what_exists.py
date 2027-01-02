"""Every class, event and method the documents name is there (v4.5 documentation audit).

Four documents illustrated AlphaLab's events by ``DatasetLoaded``, ``PortfolioOptimized``,
``StrategyPromoted`` and ten more that no package has ever defined, its errors by two that do
not exist, and its engines by ``ResearchEngine.run()`` and ``PortfolioEngine.execute()``, which
neither has. They were written at v1.0.0 as what there would be, and read through eleven audits. A
reader who types one is told it is not there, and doubts the rest.

A name that left the library is history, and is listed here with when it left.
"""

from __future__ import annotations

import ast
import builtins
import re
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = [
    *(ROOT / name for name in ("README.md", "ROADMAP.md", "nowandfuture.md", "SECURITY.md")),
    ROOT / "CONTRIBUTING.md",
    *sorted((ROOT / "docs").glob("*.md")),
]
SOURCES = (
    "alphalab/**/*.py",
    "tests/**/*.py",
    "examples/*.py",
    "benchmarks/*.py",
    "distributions/*/src/**/*.py",
)
#: What was there once, by when it left, and is named as having been.
GONE = {
    "BacktestCompleted": "v3.11, with the studio",
    "LiveDriver": "never: ADR-0030's name for what became LiveSession",
    "OptimizerState": "v3.12",
    "RecoveryEngine": "v2.17",
    "ResearchScore": "v3.12",
    "RuntimeRecovered": "v2.17",
    "StrategyStudioState": "v3.11",
    "WorkbenchState": "v3.11",
}
#: What stands for a name, or is given as one not to choose.
STANDS_FOR = {
    "ClassName", "ExecutePipeline", "LoadDataset", "MyProvider", "OptimizePortfolio", "PascalCase",
    "SomethingEngine", "SomethingHappened", "SomethingState",
}  # fmt: skip
#: Names of people, products and measures, which are spelled so.
PROPER = {
    "AlphaLab", "CodeQL", "GitHub", "GradientBoostingClassifier", "HiGHS", "MacBeth", "MinTRL",
    "MyPy", "OpenBB", "OpenSSL", "PyPI", "RedDesk", "VaR", "VarunSingh022", "WebSocket",
}  # fmt: skip
CAMEL = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+\b")
CALL = re.compile(r"\b([A-Z]\w+)\.([a-z_]\w+)\(")


@cache
def _source() -> tuple[frozenset[str], dict[str, tuple[set[str], list[str]]]]:
    """Every name the code has, and each class's own members and bases."""

    names: set[str] = set(dir(builtins))
    classes: dict[str, tuple[set[str], list[str]]] = {}
    for pattern in SOURCES:
        for path in ROOT.glob(pattern):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Name):
                    names.add(node.id)
                elif isinstance(node, ast.alias):
                    names.add((node.asname or node.name).rpartition(".")[2])
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if node.value.isidentifier():
                        names.add(node.value)
                elif isinstance(node, ast.ClassDef):
                    names.add(node.name)
                    members, bases = classes.setdefault(node.name, (set(), []))
                    bases += [base.id for base in node.bases if isinstance(base, ast.Name)]
                    for each in node.body:
                        if isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef):
                            members.add(each.name)
                        elif isinstance(each, ast.AnnAssign) and isinstance(each.target, ast.Name):
                            members.add(each.target.id)
                        elif isinstance(each, ast.Assign):
                            members |= {t.id for t in each.targets if isinstance(t, ast.Name)}
    return frozenset(names), classes


def _has(owner: str, member: str, seen: frozenset[str] = frozenset()) -> bool:
    """Whether a class, or one it is made from, has ``member``; true of one not defined here."""

    classes = _source()[1]
    if owner not in classes:
        return True
    members, bases = classes[owner]
    return member in members or any(
        _has(base, member, seen | {owner}) for base in bases if base not in seen
    )


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.relative_to(ROOT).as_posix())
def test_every_name_is_in_the_source_or_said_to_have_left(document: Path) -> None:
    text = document.read_text(encoding="utf-8")
    known = _source()[0] | GONE.keys() | STANDS_FOR | PROPER
    known |= set(re.findall(r"^\s*class (\w+)", text, re.MULTILINE))

    unknown = {
        name: number
        for number, line in enumerate(text.splitlines(), 1)
        for name in CAMEL.findall(line)
        # "VenueEvents" is several of them, and an identifier in a table of data is neither.
        if name not in known and name.removesuffix("s") not in known and not name[1].isdigit()
    }
    missing = {
        f"{owner}.{member}()": number
        for number, line in enumerate(text.splitlines(), 1)
        for owner, member in CALL.findall(line)
        if not _has(owner, member)
    }
    assert {**unknown, **missing} == {}


def test_what_is_listed_as_gone_is_gone() -> None:
    _, classes = _source()

    assert sorted(GONE.keys() & classes.keys()) == []
