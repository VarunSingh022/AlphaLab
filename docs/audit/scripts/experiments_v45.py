"""Run the v4.5.0 strategy experiments and write what they measured into the register.

Usage, from the repository root::

    python docs/audit/scripts/experiments_v45.py             # run all, write the register
    python docs/audit/scripts/experiments_v45.py S45-07 ...  # run these, keep the others
    python docs/audit/scripts/experiments_v45.py T45-02 ...  # the scenarios of several together

Each experiment is a module of ``tests/experiments`` with an
:class:`~tests.experiments.experiment.Experiment` named ``E`` and five iterations declared under it.
An entry of ``docs/work/v4.5.0/strategies.json`` is what the module says of itself, beside what was
found by running it: each iteration's results, the workflows its runs went through, and the
packages of ``alphalab`` whose code ran. Nothing of the second kind is typed.

``programme_v45.py`` renders the register, and the experiments' tests hold every later run to it.
"""

from __future__ import annotations

import importlib
import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
REGISTER: Final = ROOT / "docs" / "work" / "v4.5.0" / "strategies.json"
PROPOSED_ON: Final = "2026-12-31"
INTRODUCTION: Final = (
    "Each idea is an instrument for testing the engine, and was taken through five iterations for "
    "the reason each states. Most prices are simulated, by a rule the entry gives: what an "
    "experiment earns then says what the rule was, and nothing of any market. Where prices are "
    "recorded, the entry says so and tests/experiments/data names the source. Every figure is "
    "written by docs/audit/scripts/experiments_v45.py from a run, and every run of the suite "
    "holds the engine to it. All of it is simulation, the paper sessions included: no order was "
    "placed at any venue."
)
_TOOL: Final = 4  # one of the identifiers sys.monitoring leaves to whoever asks


def _modules() -> list[str]:
    return sorted(path.stem for path in (ROOT / "tests" / "experiments").glob("test_s*.py"))


def _watch(ran: set[str]) -> None:
    """Note each package of the engine whose code runs, once for each function."""

    home = str(ROOT / "alphalab") + "/"

    def started(code: Any, _: int) -> Any:
        if code.co_filename.startswith(home):
            ran.add(code.co_filename[len(home) :].split("/")[0].removesuffix(".py"))
        return sys.monitoring.DISABLE

    if sys.monitoring.get_tool(_TOOL) is None:
        sys.monitoring.use_tool_id(_TOOL, "experiments")
    # A worker runs several experiments, and each is to see every function start afresh.
    sys.monitoring.restart_events()
    sys.monitoring.register_callback(_TOOL, sys.monitoring.events.PY_START, started)
    sys.monitoring.set_events(_TOOL, sys.monitoring.events.PY_START)


def perform(name: str) -> dict[str, Any]:
    """One experiment's entry, its iterations run now."""

    warnings.simplefilter("error")
    sys.path.insert(0, str(ROOT))
    from tests.experiments import lab
    from tests.experiments.experiment import said

    ran: set[str] = set()
    experiment = importlib.import_module(f"tests.experiments.{name}").E
    _watch(ran)
    workflows: dict[str, list[str]] = {}
    iterations = []
    for step in experiment.iterations:
        lab.THROUGH.clear()
        results = json.loads(json.dumps(said(step.perform())))
        for workflow in lab.THROUGH:
            workflows.setdefault(workflow, []).append(step.test)
        iterations.append(
            {
                "number": step.number,
                "title": step.title,
                "why": step.why,
                "changed": step.changed,
                "ran": "Executed",
                "results": results,
                "tests": [step.test],
                "found": list(step.found),
                "remains": step.remains,
            }
        )
    return {
        "id": experiment.id,
        "title": experiment.title,
        "hypothesis": experiment.hypothesis,
        "rationale": experiment.rationale,
        "markets": list(experiment.markets),
        "instruments": experiment.instruments,
        "data": experiment.data,
        "conventions": list(experiment.conventions),
        "modules": sorted(ran - {"__init__"}),
        "construction": experiment.construction,
        "execution": experiment.execution,
        "risk_and_accounting": experiment.risk_and_accounting,
        "proposed_on": PROPOSED_ON,
        "implementation": f"tests/experiments/{name}.py",
        "workflows": workflows,
        "iterations": iterations,
        "limitations": experiment.limitations,
    }


def together() -> list[dict[str, Any]]:
    """Every scenario of several strategies in one account, run now."""

    warnings.simplefilter("error")
    sys.path.insert(0, str(ROOT))
    for name in ("test_together", "test_one_idea_all_the_way"):
        importlib.import_module(f"tests.experiments.{name}")
    from tests.experiments.experiment import TOGETHER, said

    entries = []
    for each in TOGETHER:
        assert each.perform is not None
        ran: set[str] = set()
        _watch(ran)
        results = json.loads(json.dumps(said(each.perform())))
        entries.append(
            {
                "id": each.id,
                "title": each.title,
                "strategies": list(each.strategies),
                "shares": each.shares,
                "question": each.question,
                "data": each.data,
                "modules": sorted(ran - {"__init__"}),
                "ran": "Executed",
                "results": results,
                "tests": [each.test],
                "found": list(each.found),
                "limitations": each.limitations,
            }
        )
        print(each.id, each.title)
    return entries


def main(wanted: list[str]) -> int:
    names = [
        name for name in _modules() if not wanted or f"S45-{name[len('test_s') :][:2]}" in wanted
    ]
    held = json.loads(REGISTER.read_text(encoding="utf-8")) if REGISTER.exists() else {}
    shared = held.get("together", [])
    if not wanted or any(each.startswith("T45-") for each in wanted):
        shared = together()
    entries = {each["id"]: each for each in held.get("strategies", ())} if wanted else {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for entry in pool.map(perform, names):
            entries[entry["id"]] = entry
            print(entry["id"], len(entry["iterations"]), "iterations", entry["title"])
    register = {
        "introduction": INTRODUCTION,
        "strategies": [entries[key] for key in sorted(entries)],
        "together": shared,
    }
    text = json.dumps(register, indent=1, ensure_ascii=False) + "\n"
    REGISTER.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
