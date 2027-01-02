"""What the guides' code calls is there, takes what it is given, and runs (v4.5).

Five guides' code was run by a test and nobody had run the others'. The first example of
``docs/FUTURES.md`` gave two contracts one month: for three releases it put both under one symbol
and lost a set of bars, and once a chain refused that (V45-F37) it did not run at all.

Much of a guide's code is a passage about names a reader has already, and cannot run by itself.
So each call it makes of AlphaLab is held to the signature the function has now, whoever reads it,
and the blocks that stand alone are run.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import inspect
import io
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)
GUIDES = sorted(
    path.name for path in (ROOT / "docs").glob("*.md") if BLOCK.search(path.read_text())
)
#: How many of a guide's blocks run as they are, one after another, in one namespace. Those a
#: test of their own runs whole are not here.
RUN = {
    "COMPOSING_STRATEGIES.md": 1,
    "EXECUTION_REALISM.md": 2,
    "FUTURES.md": 2,
    "FX.md": 3,
    "GLOBAL_MARKETS.md": 1,
    "ML.md": 1,
    "RATES.md": 3,
    "VOLATILITY.md": 3,
}


def _public(name: str) -> Any:
    """What ``name`` is, where one package alone exports it."""

    packages = json.loads((ROOT / "docs" / "api" / "public_api.json").read_text())["packages"]
    homes = [package for package, names in packages.items() if name in names]
    return getattr(importlib.import_module(homes[0]), name) if len(homes) == 1 else None


def _calls(
    tree: ast.Module, known: dict[str, Any]
) -> Iterator[tuple[int, str, Callable[..., Any], ast.Call]]:
    """Each call a block makes of something of AlphaLab's.

    ``known`` is what the guide has imported, and ``None`` for what it has defined itself.
    """

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            module = importlib.import_module(node.module)
            known.update({a.asname or a.name: getattr(module, a.name) for a in node.names})
        elif isinstance(node, ast.FunctionDef | ast.ClassDef):
            known[node.name] = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        called: ast.expr = node.func
        member = ""
        if isinstance(called, ast.Attribute):
            member, called = called.attr, called.value
        if not isinstance(called, ast.Name):
            continue
        target = known[called.id] if called.id in known else _public(called.id)
        if member and inspect.isclass(target):
            target, name = getattr(target, member, None), f"{called.id}.{member}"
            assert target is not None, f"{name} is not there"
        elif member:
            continue
        else:
            name = called.id
        if callable(target):
            yield node.lineno, name, target, node


@pytest.mark.parametrize("guide", GUIDES)
def test_each_call_is_of_something_that_takes_it(guide: str) -> None:
    known: dict[str, Any] = {}
    for block in BLOCK.findall((ROOT / "docs" / guide).read_text(encoding="utf-8")):
        try:
            tree = ast.parse(block)
        except SyntaxError:
            continue  # a signature, or a decorator, shown by itself
        for line, name, target, call in _calls(tree, known):
            try:
                signature = inspect.signature(target)
            except (TypeError, ValueError):
                continue
            starred = any(isinstance(each, ast.Starred) for each in call.args)
            shortened = any(isinstance(e, ast.Constant) and e.value is ... for e in call.args)
            keywords = {each.arg: None for each in call.keywords if each.arg}
            whole = not (starred or shortened or any(each.arg is None for each in call.keywords))
            bind = signature.bind if whole else signature.bind_partial
            places = [] if starred or shortened else call.args
            try:
                bind(*places, **keywords)
            except TypeError as refused:
                raise AssertionError(f"{guide}, {name}, line {line} of:\n{block}") from refused


@pytest.mark.parametrize("guide", sorted(RUN))
def test_the_blocks_that_stand_alone_run(guide: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    space: dict[str, Any] = {}
    ran = 0
    for block in BLOCK.findall((ROOT / "docs" / guide).read_text(encoding="utf-8")):
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                exec(compile(block, guide, "exec"), space)
            except NameError:
                continue  # about a name the reader has already
            except Exception as failed:
                if guide == "ML.md" and "does not exist" in str(failed):
                    continue  # a store on the reader's own disk
                raise
        ran += 1

    assert ran == RUN[guide], f"{guide}: {ran} blocks run"
