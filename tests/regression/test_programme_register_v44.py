"""The v4.4.0 programme register holds its own rules (W01).

``docs/work/v4.4.0/programme.json`` records the programme's baseline, its
authority and what that forbids, its workstreams, decisions, findings,
compatibility record, benchmarks, release checklist and continuation log;
``PROGRAMME.md`` is its rendering. A register that drifts from its rendering,
or records a decision without its alternatives and compatibility, misreports
the programme, so the suite holds both.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path = ROOT / "docs" / "audit" / "scripts" / "programme_register_v44.py"
    spec = importlib.util.spec_from_file_location("programme_register_v44", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_register_is_consistent_and_its_rendering_current(script: ModuleType) -> None:
    register = script.load()

    assert script.problems(register, script.RENDERED.read_text(encoding="utf-8")) == []


def test_the_release_boundary_is_recorded_as_the_owners(script: ModuleType) -> None:
    """The brief reserves the tag, the release and publication to the owner."""

    forbidden = " ".join(script.load()["authority"]["forbidden"]).lower()

    for reserved in ("tag", "github release", "pypi", "force-push", "v4.5.0"):
        assert reserved in forbidden


_EDITS: list[tuple[Callable[[dict[str, Any]], object], str]] = [
    (lambda r: r["workstreams"][0].update(status="Done"), "vocabulary"),
    # A workstream closed by the owner names the recorded decision that closed it (D-15).
    (lambda r: r["workstreams"][0].update(status="Closed by the owner's decision"), "closed_by"),
    (
        lambda r: r["workstreams"][0].update(
            status="Closed by the owner's decision", closed_by="D-99"
        ),
        "closed_by",
    ),
    (lambda r: r["workstreams"][0].update(closed_by="D-01"), "closed_by"),
    (lambda r: r["workstreams"].pop(0), "W01"),
    (lambda r: r["log"].clear(), "continuation log is empty"),
    (lambda r: r["log"].append({"date": "2000-01-01", "entry": "x"}), "not in date order"),
    (lambda r: r["state"].pop("remote_head"), "current-state record lacks"),
    (lambda r: r["authority"].update(forbidden=[]), "what it forbids"),
    (
        lambda r: r["decisions"].append(
            {"id": "D-99", "date": "2026-12-20", "workstream": "W01", "title": "t"}
        ),
        "D-01 onwards",
    ),
    (
        lambda r: r["findings"].append({"id": "X", "workstream": "W99", "status": "Done"}),
        "unknown workstream",
    ),
    (lambda r: r.pop("benchmarks"), "lacks 'benchmarks'"),
]


@pytest.mark.parametrize(("edit", "found"), _EDITS)
def test_a_broken_register_is_refused(
    script: ModuleType, edit: Callable[[dict[str, Any]], object], found: str
) -> None:
    register = copy.deepcopy(script.load())
    edit(register)

    assert any(found in problem for problem in script.problems(register))


def test_a_stale_rendering_is_refused(script: ModuleType) -> None:
    register = script.load()
    # A rendering one line short of the register's: stale whatever the register
    # holds (the first form replaced a "Not started" status, which a finished
    # programme no longer has).
    stale = "\n".join(script.render(register).splitlines()[:-1]) + "\n"

    assert any("PROGRAMME.md" in problem for problem in script.problems(register, stale))
