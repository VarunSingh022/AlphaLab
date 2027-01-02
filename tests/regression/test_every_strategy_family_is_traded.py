"""Every strategy family the repository names, but one, is held by a test that trades it (v4.4).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` says of each family which tests stand for it. A page
like that is easy to leave behind, or to fill with what merely exists, so it is held here to
four things. The families are the repository's own list, whole and in order. Every test it cites
is there. Each family but DeFi has one that books trades. And the page says of every test what it
was measured to do.

Until v4.5 this said that each cited test runs a strategy. Three do not: they hold a valuation,
a fit or a reading of accounts, beside a test of the same family that trades. What was asked was
whether the *file* a test is in names a driver anywhere. What a test does is measured now, by
``docs/audit/scripts/family_runs.py``, and read here.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LISTED = ROOT / "docs" / "audit" / "STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md"
COVERED = ROOT / "docs" / "audit" / "STRATEGY_FAMILY_COVERAGE.md"
#: What each cited test was measured to drive and to book, by ``family_runs.py``.
MEASURED = json.loads(
    (ROOT / "docs" / "audit" / "strategy_family_runs.json").read_text(encoding="utf-8")
)
SCRIPT = ROOT / "docs" / "audit" / "scripts" / "family_runs.py"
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
def test_a_cited_test_exists_and_was_measured(family: str, cited: str) -> None:
    path, _, name = cited.partition("::")
    source = (ROOT / path).read_text(encoding="utf-8")
    functions = {
        node.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)
    }
    assert name.startswith("test_") and name in functions, f"{family}: {cited}"
    assert cited in MEASURED, f"{family}: run docs/audit/scripts/family_runs.py for {cited}"


def test_every_family_is_traded_but_the_one_that_says_why_not() -> None:
    for name, (_, tests, held, other) in _rows().items():
        if name in NOT_TRADED:
            assert tests.strip() == "*nothing*" and other, name
            continue
        assert "`" in tests and held, f"{name} cites no test, or not what it is held to"
        booked = sum(MEASURED[cited]["booked"] for family, cited in _cited() if family == name)
        assert booked, f"no test cited for {name} trades anything"


def test_the_page_says_what_was_measured() -> None:
    spec = importlib.util.spec_from_file_location("family_runs", SCRIPT)
    assert spec is not None and spec.loader is not None
    runs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runs)

    assert set(MEASURED) == {cited for _, cited in _cited()}
    assert runs.page_with(runs.rendered(MEASURED)) == COVERED.read_text(encoding="utf-8")
