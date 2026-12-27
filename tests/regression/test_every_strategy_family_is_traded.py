"""Every strategy family the repository names is held by a test that trades it (v4.4, W34).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` says of each family which tests trade a strategy
of it. A page like that is easy to leave behind, or to fill with what merely exists, so it
is held here to three things: the families are the repository's own list, whole and in
order; every test it cites is there; and each of them runs a strategy -- through a driver,
or through an example's own run. An example cited alone would not do.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LISTED = ROOT / "docs" / "audit" / "STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md"
COVERED = ROOT / "docs" / "audit" / "STRATEGY_FAMILY_COVERAGE.md"
#: What a strategy trades through; a test may call one, or an example or workload that does.
RUNS = re.compile(
    r"through_every_driver|BacktestEngine|ReplayBacktest|TradingSession|LiveSession"
    r"|EpisodeEnvironment|ExecutionPipeline|\bbacktest\(|examples|workload"
)
#: The one family no strategy of which can trade here, and why the row says so.
NOT_TRADED = {"DeFi / AMM"}


def _families() -> list[str]:
    text = LISTED.read_text(encoding="utf-8")
    body = text[text.index("## 1. Price") : text.index("## Combinations")]
    names = re.findall(r"^\| ([^|]+) \| ", body, re.MULTILINE)
    return [name for name in names if name not in ("Family", "---")]


def _rows() -> dict[str, tuple[int, str, str, str]]:
    text = COVERED.read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| (\d+) \| ([^|]+) \| ([^|]*) \| ([^|]*)\| ([^|]*)\|$", text, re.MULTILINE
    )
    return {
        name: (int(n), tests, held.strip(), other.strip()) for n, name, tests, held, other in rows
    }


def test_the_page_covers_the_repositorys_families_whole_and_in_order() -> None:
    families = _families()
    assert len(families) == 52
    assert list(_rows()) == families
    assert [row[0] for row in _rows().values()] == list(range(1, 53))


def _cited() -> list[tuple[str, str]]:
    return [
        (name, cited)
        for name, (_, tests, _, _) in _rows().items()
        for cited in re.findall(r"`([^`]+)`", tests)
    ]


@pytest.mark.parametrize(("family", "cited"), _cited())
def test_a_cited_test_exists_and_runs_a_strategy(family: str, cited: str) -> None:
    path, _, name = cited.partition("::")
    source = (ROOT / path).read_text(encoding="utf-8")
    functions = {
        node.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)
    }
    assert name.startswith("test_") and name in functions, f"{family}: {cited}"
    assert RUNS.search(source), f"{family}: {path} runs no strategy"


def test_every_family_is_traded_but_the_one_that_says_why_not() -> None:
    for name, (_, tests, held, other) in _rows().items():
        if name in NOT_TRADED:
            assert tests.strip() == "*nothing*" and other, name
        else:
            assert "`" in tests and held, f"{name} cites no test, or not what it is held to"
