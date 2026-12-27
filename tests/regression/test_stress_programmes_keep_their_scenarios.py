"""The latest stress programme re-runs every earlier one's scenarios as written (v4.3, WS-21).

Each programme builds its table of scenarios on the one before it --
``stress_v4_3`` on ``stress_v4_1``, on ``stress_v4_0``, on ``stress_v3_13``, on
``stress_v3_12`` -- and says it re-runs their scenarios as they were written.
At M8 the v4.3 programme added its per-venue scenario under the name
``venues``, which v3.12's 100-venue scenario already had: the table kept the
newer one under the older name, and from M8 to M11 nothing ran v3.12's. M11's
full run found it. These tests hold the table to what the programme says.
"""

from __future__ import annotations

import importlib.util
import itertools
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "docs" / "audit" / "scripts"

#: The programmes, oldest first, each building on the one before it.
CHAIN = (
    "stress_v3_12",
    "stress_v3_13",
    "stress_v4_0",
    "stress_v4_1",
    "stress_v4_3",
    "stress_v4_4",
)


def _programme(name: str) -> ModuleType:
    """The programme ``name``, loaded once: each loads the ones before it by name."""

    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def _scenarios(name: str) -> dict[str, Callable[[], None]]:
    scenarios: dict[str, Callable[[], None]] = _programme(name).SCENARIOS
    return scenarios


def test_the_latest_programme_runs_every_earlier_scenario_as_written() -> None:
    latest = _scenarios(CHAIN[-1])
    previous = _scenarios(CHAIN[-2])
    for name, scenario in previous.items():
        assert latest.get(name) is scenario, (
            f"{CHAIN[-1]} does not run {CHAIN[-2]}'s {name!r} as written"
        )


def test_no_programme_loses_a_scenario_of_the_one_before_it() -> None:
    for older, newer in itertools.pairwise(CHAIN):
        lost = set(_scenarios(older)) - set(_scenarios(newer))
        assert not lost, f"{newer} no longer runs {sorted(lost)} from {older}"


def test_the_latest_programme_s_own_scenarios_take_no_earlier_name() -> None:
    earlier: set[str] = set()
    for name in CHAIN[:-1]:
        earlier |= set(_scenarios(name))
    own = {
        name for name, scenario in _scenarios(CHAIN[-1]).items() if scenario.__module__ == CHAIN[-1]
    }
    assert own == {
        "overnight_book",
        "captured_pauses",
        "note_book",
        "watched_book",
        "walked_book",
        "recorded_queue",
        "limited_books",
        "long_order_book",
        "nanosecond_race",
        "corrupt_payloads",
        "bracketed_book",
        "margined_book",
        "order_flow",
        "heard_session",
        "moved_capital",
    }
    assert not own & earlier, f"{sorted(own & earlier)} shadow an earlier programme's scenario"
