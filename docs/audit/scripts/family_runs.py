"""What the tests cited for each strategy family drive, and what they book, as measured (v4.5).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` said of every row that its tests go through a backtest,
a replay stopped and resumed and a paper session. Nobody had counted, and it was so of twenty-seven
of the fifty-one families that trade. This runs each cited test in a process of its own, counts the
drivers it calls and the fills and currency deals booked while it runs, and writes that down.

    python docs/audit/scripts/family_runs.py                      # measure, and write both
    python docs/audit/scripts/family_runs.py --models PYTHON      # the optional package's too
    python docs/audit/scripts/family_runs.py --check              # the page says what was measured

The tests of an optional distribution need its dependencies, and so an interpreter that has them:
without one, what was measured before is kept.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
PAGE: Final = ROOT / "docs" / "audit" / "STRATEGY_FAMILY_COVERAGE.md"
MEASURED: Final = ROOT / "docs" / "audit" / "strategy_family_runs.json"
ROW: Final = re.compile(
    r"^\| (\d+) \| ([^|]+) \| ([^|]*) \| ([^|]*)\| ([^|]*)\|$", re.MULTILINE
)  # fmt: skip
BEGIN: Final = "<!-- measured: begin -->"
END: Final = "<!-- measured: end -->"

#: What is counted, and the calls that are it. A test that captures a run, steps one by hand or
#: searches through the ledger begins a run and calls no driver by name.
COUNTED: Final[Mapping[str, tuple[tuple[str, str], ...]]] = {
    "runs": (("alphalab.runtime.run:RunEngine", "initialize"),),
    "replay": (("alphalab.backtesting.replay:ReplayBacktest", "run"),),
    "resumed": (("alphalab.backtesting.replay:ReplayBacktest", "resume"),),
    "paper": (("alphalab.runtime.session:TradingSession", "run"),),
    "episode": (("alphalab.backtesting.episodes:EpisodeEnvironment", "step"),),
    "booked": (
        ("alphalab.portfolio.engine:PortfolioEngine", "apply_fill"),
        ("alphalab.portfolio.engine:PortfolioEngine", "apply_fx_deal"),
        ("alphalab.portfolio.engine:PortfolioEngine", "apply_ndf_deal"),
    ),
}

# --- the plugin: this module, loaded by pytest in the process that runs one test --------

_SEEN: Counter[str] = Counter()


def _count(owner: type, name: str, what: str) -> None:
    held = owner.__dict__[name]
    inner = held.__func__ if isinstance(held, staticmethod | classmethod) else held

    def counted(*args: Any, **kwargs: Any) -> Any:
        _SEEN[what] += 1
        return inner(*args, **kwargs)

    counted.__signature__ = inspect.signature(inner)  # type: ignore[attr-defined]
    setattr(owner, name, staticmethod(counted) if isinstance(held, staticmethod) else counted)


def pytest_configure(config: object) -> None:
    from importlib import import_module

    for what, calls in COUNTED.items():
        for where, name in calls:
            module, _, owner = where.partition(":")
            _count(getattr(import_module(module), owner), name, what)


def pytest_runtest_logreport(report: Any) -> None:
    if report.when == "call" and report.passed:
        _SEEN["passed"] += 1


def pytest_unconfigure(config: object) -> None:
    Path(os.environ["FAMILY_RUNS_OUT"]).write_text(json.dumps(_SEEN), encoding="utf-8")


# --- the measurement --------------------------------------------------------------------


def families() -> dict[str, tuple[int, list[str]]]:
    """Each family of the page, its number and the tests cited for it."""

    text = PAGE.read_text(encoding="utf-8")
    return {
        name.strip(): (int(n), re.findall(r"`([^`]+)`", tests))
        for n, name, tests, _, _ in ROW.findall(text)
    }


def _measured(test: str, python: str) -> dict[str, int]:
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(scratch) / "seen.json"
        source = ROOT / Path(test).parts[0] / Path(test).parts[1] / "src"
        paths = [str(ROOT), str(Path(__file__).parent), *([str(source)] if source.is_dir() else [])]
        ran = subprocess.run(
            [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "family_runs", test],
            cwd=ROOT,
            env={
                **os.environ,
                "FAMILY_RUNS_OUT": str(out),
                "PYTHONPATH": os.pathsep.join(paths),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        if ran.returncode != 0:
            raise SystemExit(f"{test} did not pass:\n{ran.stdout[-2000:]}")
        seen: dict[str, int] = json.loads(out.read_text(encoding="utf-8"))
    return {what: seen.get(what, 0) for what in COUNTED}


def measure(models: str | None, workers: int) -> dict[str, dict[str, int]]:
    held = json.loads(MEASURED.read_text(encoding="utf-8")) if MEASURED.exists() else {}
    cited = sorted({test for _, tests in families().values() for test in tests})
    interpreters = {
        test: models if test.startswith("distributions/") else sys.executable for test in cited
    }
    kept = {test: held[test] for test, python in interpreters.items() if python is None}
    wanted = [(test, python) for test, python in interpreters.items() if python is not None]
    with ThreadPoolExecutor(workers) as pool:
        found = pool.map(lambda each: _measured(*each), wanted)
        kept.update({test: seen for (test, _), seen in zip(wanted, found, strict=True)})
    return dict(sorted(kept.items()))


# --- what the page says of it -----------------------------------------------------------


def through(tests: Sequence[str], seen: Mapping[str, Mapping[str, int]], what: str) -> bool:
    return any(seen[test][what] for test in tests)


def rendered(seen: Mapping[str, Mapping[str, int]]) -> str:
    rows = {name: row for name, row in families().items() if row[1]}
    every = [
        name
        for name, (_, tests) in rows.items()
        if all(through(tests, seen, what) for what in ("runs", "replay", "resumed", "paper"))
    ]
    idle = [test for test, counts in seen.items() if not counts["booked"]]
    out = [
        BEGIN,
        "",
        f"**{len(every)} of the {len(rows)} families that trade** have a test that goes through a "
        "backtest, a replay stopped and resumed, and a paper session. The others go through "
        "what is marked.",
        "",
        "| # | Family | Backtest | Replay | Resumed | Paper | Episodes | Fills and deals booked |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, (number, tests) in rows.items():
        marks = [
            "yes" if through(tests, seen, what) else ""
            for what in ("runs", "replay", "resumed", "paper", "episode")
        ]
        booked = sum(seen[test]["booked"] for test in tests)
        out.append(f"| {number} | {name} | " + " | ".join(marks) + f" | {booked:,} |")
    out += [
        "",
        f"{len(idle)} of the {len(seen)} tests cited trade nothing themselves. Each stands beside "
        "one that does, and shows something else of its family:",
        "",
        *(
            f"- `{test}`: " + ("runs a strategy" if seen[test]["runs"] else "runs no strategy")
            for test in idle
        ),
        "",
        END,
    ]
    return "\n".join(out)


def page_with(table: str) -> str:
    text = PAGE.read_text(encoding="utf-8")
    start, end = text.index(BEGIN), text.index(END) + len(END)
    return text[:start] + table + text[end:]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--models", help="an interpreter with the optional models package's needs")
    parser.add_argument("--workers", type=int, default=3)
    asked = parser.parse_args(argv)
    if asked.check:
        seen = json.loads(MEASURED.read_text(encoding="utf-8"))
        stale = page_with(rendered(seen)) != PAGE.read_text(encoding="utf-8")
        print("the page does not say what was measured" if stale else "the page says what was")
        return int(stale)
    seen = measure(asked.models, asked.workers)
    MEASURED.write_text(json.dumps(seen, indent=1) + "\n", encoding="utf-8")
    PAGE.write_text(page_with(rendered(seen)), encoding="utf-8")
    print(f"{len(seen)} tests measured")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
