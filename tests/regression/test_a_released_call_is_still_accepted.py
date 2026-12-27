"""Every call a released 4.x version accepted this one accepts, and it asks no more of anybody.

``docs/api/public_api.json`` holds each export's signature, and a changed one must be named in
the changelog. That says that a signature changed, and not that the calls written for the old
one still work; and it says nothing of methods, which are most of what a caller calls, or of
what a class written against a protocol must have. The review of v4.4.0 compared both with
v4.3.0, by hand at first (V44-F65). Two saved-state classes had taken a new field before an
old one, and ``RiskViewProtocol`` asked for two members it had not.

``docs/api/history/calls`` keeps what each release accepted and asked for, from v4.3.0 on.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

import alphalab

ROOT = Path(__file__).resolve().parents[2]
CALLS = ROOT / "docs" / "api" / "history" / "calls"


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


RECORDED = sorted((path.stem for path in CALLS.glob("*.json")), key=_version)
OLDER = [each for each in RECORDED if _version(each) < _version(alphalab.__version__)]


def _generator() -> Any:
    path = ROOT / "docs" / "api" / "generate_public_calls.py"
    spec = importlib.util.spec_from_file_location("generate_public_calls_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = _generator()


def _record(release: str) -> dict[str, Any]:
    read = json.loads((CALLS / f"{release}.json").read_text(encoding="utf-8"))
    assert read["release"] == release
    return dict(read)


type Parameter = tuple[str, str, bool]


def _parameters(call: str) -> list[Parameter]:
    """Each parameter of a recorded call: its name, how it is given, whether it may be left out."""

    (made,) = ast.parse(f"def call{call.partition(' ')[2]}: ...").body
    assert isinstance(made, ast.FunctionDef)
    given = made.args
    plain = [*given.posonlyargs, *given.args]
    left_out = len(plain) - len(given.defaults)
    found = [
        (each.arg, "position" if n < len(given.posonlyargs) else "either", n >= left_out)
        for n, each in enumerate(plain)
    ]
    if given.vararg is not None:
        found.append((given.vararg.arg, "any position", True))
    found += [
        (each.arg, "name", default is not None)
        for each, default in zip(given.kwonlyargs, given.kw_defaults, strict=True)
    ]
    if given.kwarg is not None:
        found.append((given.kwarg.arg, "any name", True))
    return found


def refused(was: str, now: str) -> str:
    """A call ``was`` accepted and ``now`` does not, in a sentence; nothing if there is none."""

    if was.partition(" ")[0] != now.partition(" ")[0]:
        return f"it was a {was.partition(' ')[0]} and is a {now.partition(' ')[0]}"
    if was == now or was == "property":
        return ""
    before, after = _parameters(was), _parameters(now)
    positions = [each for each in after if each[1] in ("position", "either")]
    by_name = {each[0]: each for each in after if not each[1].startswith("any")}
    kinds = {kind for _, kind, _ in after}
    place = 0
    for name, kind, optional in before:
        if kind in ("any position", "any name"):
            if kind not in kinds:
                return f"it took {kind} and does not"
            continue
        if kind in ("position", "either"):
            if place < len(positions) and positions[place][0] != name and kind == "either":
                return f"its argument {place + 1} was {name} and is {positions[place][0]}"
            if place >= len(positions) and "any position" not in kinds:
                return f"it took {name} by position and does not"
            place += 1
        found = by_name.get(name)
        if kind in ("either", "name"):
            if found is None and "any name" not in kinds:
                return f"it took {name} by name and does not"
            if found is not None and found[1] == "position":
                return f"it took {name} by name and takes it by position alone"
        if optional and found is not None and not found[2]:
            return f"{name} could be left out and cannot"
    known = {name for name, _, _ in before}
    new = [*positions[place:], *(each for each in after if each[1] == "name")]
    for name, _, optional in new:
        if name not in known and not optional:
            return f"it now needs {name}"
    return ""


@pytest.mark.parametrize(
    ("was", "now", "why"),
    [
        ("static (a, b=...)", "static (a, b=..., c=..., *, d=...)", ""),
        ("static (a, b=...)", "static (a, c=..., b=...)", "its argument 2 was b and is c"),
        ("static (a, b=...)", "static (a, b)", "b could be left out and cannot"),
        ("static (a)", "static (a, b)", "it now needs b"),
        ("static (a)", "static (a, *, b)", "it now needs b"),
        ("static (a, b=...)", "static (a)", "it took b by position and does not"),
        ("static (a, b=...)", "static (a, *, b=...)", "it took b by position and does not"),
        ("static (a, *, b=...)", "static (a, b=...)", ""),
        ("static (a, *, b=...)", "static (a)", "it took b by name and does not"),
        ("static (a, *, b=...)", "static (a, **k)", ""),
        ("static (a, b)", "static (a, /, b)", "it took a by name and takes it by position alone"),
        ("static (a, /, b)", "static (c, /, b)", ""),
        ("static (*a)", "static (a)", "it took any position and does not"),
        ("static (a, b)", "static (a, *b)", "it took b by name and does not"),
        ("method (self)", "static (self)", "it was a method and is a static"),
        ("property", "property", ""),
        ("property", "method (self)", "it was a property and is a method"),
    ],
)
def test_the_comparison_finds_what_it_should(was: str, now: str, why: str) -> None:
    assert refused(was, now) == why


@pytest.mark.parametrize("release", OLDER)
def test_every_call_a_release_accepted_is_accepted(release: str) -> None:
    broken: list[str] = []
    for export, members in _record(release)["calls"].items():
        package, _, name = export.rpartition(".")
        value = getattr(importlib.import_module(package), name, None)
        if value is None:
            broken.append(f"{export}: it is gone")
            continue
        now = (
            {"()": f"function {GENERATOR._call(value)}"}
            if "()" in members
            else GENERATOR._methods(value)
        )
        for member, was in members.items():
            why = refused(was, now[member]) if member in now else "it is gone"
            broken += [f"{export}.{member}: {why}"] * bool(why)
    assert not broken, "\n".join(broken)


@pytest.mark.parametrize("release", OLDER)
def test_no_protocol_a_release_had_asks_for_more(release: str) -> None:
    """A class written against it then satisfies it now. What a view gained has its own."""

    more: dict[str, list[str]] = {}
    for export, asked in _record(release)["asks"].items():
        package, _, name = export.rpartition(".")
        now = GENERATOR._asked(getattr(importlib.import_module(package), name))
        if set(now) - set(asked):
            more[export] = sorted(set(now) - set(asked))
    assert not more


def test_this_releases_record_is_what_the_generator_writes() -> None:
    """So that the next one is held to it: ``python docs/api/generate_public_calls.py``."""

    kept = (CALLS / f"{alphalab.__version__}.json").read_text(encoding="utf-8")
    assert kept == GENERATOR.written(ROOT)


def test_every_release_since_the_first_recorded_has_a_record() -> None:
    history = {path.stem for path in (ROOT / "docs" / "api" / "history").glob("*.json")}
    assert OLDER[0] == "4.3.0"
    assert {each for each in history if _version(each) >= (4, 3, 0)} == set(RECORDED)
