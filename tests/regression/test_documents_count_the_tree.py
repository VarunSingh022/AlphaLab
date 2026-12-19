"""What the documents count, list or suggest is what the tree holds (plan WS-20, GAP-30).

Each of these drifted while every gate passed, and was found only by reading:
README's 2,617 public names against the manifest's 2,754 (CON-X10) and its one
tested Python against three (CON-X12); CONTRIBUTING's 50 packages, 65 examples,
44 ADRs and 59 benchmarks (CON-X13); the documentation index naming eight of
the audit directory's twelve reports (CON-X8); a reference configuration
suggesting a seed, a time zone and a currency the engine refuses to assume
(CON-X15, GR-7). Each is now read here and held to what it describes.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _number(text: str) -> int:
    return int(text.replace(",", ""))


def test_the_readme_counts_the_public_names_the_manifest_records() -> None:
    manifest = json.loads(_text("docs/api/public_api.json"))
    exports = sum(len(names) for names in manifest["packages"].values())
    stated = re.search(r"snapshot modules list in theirs -- ([\d,]+) names", _text("README.md"))

    assert stated is not None, "the sentence moved; this test reads it"
    assert _number(stated[1]) == exports


def test_the_readme_names_every_python_ci_tests() -> None:
    ci = _text(".github/workflows/ci.yml")
    tested = re.findall(r'^\s+- "(3\.\d+)"$', ci[ci.index("python-version:") :], re.MULTILINE)
    stated = re.search(r"the tested Pythons \(CPython ([\d., and]+)\)", _text("README.md"))

    assert stated is not None, "the sentence moved; this test reads it"
    assert re.findall(r"3\.\d+", stated[1]) == sorted(set(tested), key=lambda v: int(v[2:]))
    assert "Tested on CPython 3.12, 3.13 and 3.14" in _text("docs/INTEGRATION.md")


def test_contributing_counts_the_tree() -> None:
    text = _text("CONTRIBUTING.md")
    counts = {
        "packages": sum(
            1 for path in (ROOT / "alphalab").iterdir() if (path / "__init__.py").is_file()
        ),
        "runnable examples": len(list((ROOT / "examples").glob("[0-9]*.py"))),
        "ADRs": len(list((ROOT / "docs" / "ADR").glob("[0-9]*.md"))),
        "performance benchmarks": len(list((ROOT / "benchmarks").glob("benchmark_*.py"))),
    }
    for what, count in counts.items():
        stated = re.search(rf"\b(\d+) {what}\b", text)
        assert stated is not None, f"CONTRIBUTING no longer counts its {what}"
        assert int(stated[1]) == count, (what, stated[1], count)


def test_the_documentation_index_names_every_audit_report() -> None:
    index = _text("docs/README.md")
    reports = sorted(path.name for path in (ROOT / "docs" / "audit").glob("*.md"))

    assert len(reports) >= 12
    assert [name for name in reports if f"audit/{name}" not in index] == []


def test_the_reference_configurations_suggest_no_seed_time_zone_or_currency() -> None:
    """The engine assumes none of them (AC-12); a reference configuration must not either."""

    suggested = []
    for path in sorted((ROOT / "configs").rglob("*.toml")):
        stack = [tomllib.loads(path.read_text(encoding="utf-8"))]
        while stack:
            table = stack.pop()
            for key, value in table.items():
                if isinstance(value, dict):
                    stack.append(value)
                elif re.search(r"seed|timezone|time_zone|currency", key):
                    suggested.append((path.name, key, value))

    assert suggested == []
