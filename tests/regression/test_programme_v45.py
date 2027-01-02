"""The v4.5.0 programme's records say nothing that cannot be followed.

``docs/audit/scripts/programme_v45.py`` renders each record and refuses one whose claims lead
nowhere. These hold the records to it, and hold the refusals themselves: a check that lets a
fixed finding cite no test, or a strategy call itself complete after four iterations, would be
worth nothing.
"""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    path = ROOT / "docs" / "audit" / "scripts" / "programme_v45.py"
    spec = importlib.util.spec_from_file_location("programme_v45", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REGISTER = _load()


def test_the_records_are_consistent_and_rendered() -> None:
    assert REGISTER.problems() == []


def _record(name: str) -> dict[str, Any]:
    held: dict[str, Any] = copy.deepcopy(REGISTER.load(name))
    return held


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"status": "Fixed", "tests": []}, "is called fixed and cites no test"),
        ({"status": "Future", "future": "FC-99"}, "names no entry of the future register"),
        ({"status": "Kept with its reason", "reason": ""}, "is kept and gives no reason"),
        ({"status": "Done"}, "is outside the vocabulary"),
        ({"observed": ""}, "does not state its observed"),
        (
            {"tests": ["tests/regression/test_programme_v45.py::test_no_such_thing"]},
            "which does not exist",
        ),
    ],
)
def test_a_finding_that_cannot_be_followed_is_refused(change: dict[str, Any], said: str) -> None:
    record = _record("findings")
    record["findings"][0].update(change)
    found = REGISTER.finding_problems(record, ["FC-01"])
    assert any(said in problem for problem in found), found


def test_a_capability_called_verified_names_its_evidence() -> None:
    record = _record("capabilities")
    findings = [each["id"] for each in _record("findings")["findings"]]
    record["capabilities"][0].update(status="Implemented and verified", evidence=[])
    found = REGISTER.capability_problems(record, findings)
    assert any("is called verified and names no evidence" in problem for problem in found)


def _strategy(**changes: Any) -> dict[str, Any]:
    """A strategy's entry whose one iteration ran, as a record would hold it."""

    here = "tests/regression/test_programme_v45.py"
    step = dict.fromkeys(REGISTER.ITERATION_KEYS, "stated") | {
        "number": 1,
        "ran": "Executed",
        "tests": [f"{here}::test_the_records_are_consistent_and_rendered"],
        "results": {"trades": 3},
        "found": [],
    }
    entry = dict.fromkeys(REGISTER.STRATEGY_KEYS, "stated") | {
        "id": "S45-01",
        "implementation": here,
        "workflows": {},
        "iterations": [step],
    }
    return entry | changes


def test_a_strategy_is_not_called_run_without_a_result_a_test_and_code() -> None:
    sound = REGISTER.strategy_problems({"strategies": [_strategy()]}, [])
    assert sound == ["the register holds 1 strategies and not 35"]
    assert REGISTER.strategy_problems({"strategies": [_strategy()]}, [], complete=False) == []

    bare = _strategy()
    bare["iterations"][0].update(tests=[], results={})
    found = REGISTER.strategy_problems({"strategies": [bare]}, [])
    assert any("is said to have run and shows no test or no result" in each for each in found)

    unwritten = REGISTER.strategy_problems({"strategies": [_strategy(implementation="")]}, [])
    assert any("has no implementation" in each for each in unwritten)


def test_the_count_of_complete_strategies_counts_five_that_ran() -> None:
    complete = _strategy()
    step = complete["iterations"][0]
    complete["iterations"] = [step | {"number": n} for n in range(1, 6)]
    failed: dict[str, Any] = copy.deepcopy(complete) | {"id": "S45-02"}
    failed["iterations"][4]["ran"] = "Executed, and failed"
    short = _strategy(id="S45-03")
    text = REGISTER.render_strategies(
        {"introduction": "x", "strategies": [complete, failed, short]}
    )
    assert "| Strategies with all five iterations executed | 1 |" in text
    assert "| Iterations recorded | 11 |" in text


def test_a_stale_document_is_refused(tmp_path: Path) -> None:
    for name in REGISTER.DOCUMENTS:
        source = REGISTER.HOME / f"{name}.json"
        if source.exists():
            (tmp_path / source.name).write_bytes(source.read_bytes())
    REGISTER.write(tmp_path)
    assert REGISTER.problems(tmp_path) == []
    (tmp_path / "FINDINGS.md").write_text("by hand\n", encoding="utf-8")
    assert REGISTER.problems(tmp_path) == [
        "FINDINGS.md is not what findings.json renders to; run this script"
    ]
