"""Every numbered example is listed in both indexes, and the count stated is the count (WS-20).

``examples/README.md`` and ``docs/EXAMPLES.md`` are where a reader finds an
example. The first had fallen behind the scripts: it stopped at 83 of 91, and
said "seventy" and "seventy-five" in one paragraph. A count is held by a test
or it drifts (WS-20's count guards), so this one holds both lists to the files.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted(path.name for path in (ROOT / "examples").glob("[0-9][0-9]_*.py"))

_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def _words(count: int) -> str:
    """``count`` in words, as the README writes it: ``ninety-one``."""

    assert 0 < count < 100
    if count < 20:
        return _ONES[count]
    tens, ones = divmod(count, 10)
    return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")


def test_the_examples_readme_lists_every_script_once_in_order() -> None:
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| (\d\d) \| `(\d\d_[a-z0-9_]+\.py)` \|", text, re.MULTILINE)
    assert [name for _, name in listed] == SCRIPTS
    assert all(name.startswith(number) for number, name in listed)


def test_the_examples_readme_states_the_count() -> None:
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    count = _words(len(SCRIPTS))
    assert f"{count.capitalize()} runnable scripts" in text
    assert f"all {count} are executed" in " ".join(text.split())


def test_the_examples_guide_lists_every_script() -> None:
    """By number in its sections' tables, or by name in its learning path; some in both."""

    text = (ROOT / "docs" / "EXAMPLES.md").read_text(encoding="utf-8")
    numbers = re.findall(r"^\| (\d\d) \|", text, re.MULTILINE)
    named = re.findall(r"^\| `(\d\d)_[a-z0-9_]+\.py` \|", text, re.MULTILINE)
    assert set(numbers) | set(named) == {name[:2] for name in SCRIPTS}


def test_the_readme_counts_the_other_examples() -> None:
    """The README names one example and counts the rest."""

    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"The other {len(SCRIPTS) - 1} examples" in " ".join(text.split())
