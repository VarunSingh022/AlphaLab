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


def _number(name: str) -> str:
    """The number an example's file name opens with: two digits, and three from the hundredth."""

    return name.partition("_")[0]


SCRIPTS = sorted(
    (path.name for path in (ROOT / "examples").glob("[0-9]*_*.py")),
    key=lambda name: int(_number(name)),
)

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
    """``count`` in words, as the README writes it: ``ninety-one``, ``one hundred and one``."""

    assert 0 < count < 1000
    hundreds, rest = divmod(count, 100)
    if hundreds:
        return f"{_ONES[hundreds]} hundred" + (f" and {_words(rest)}" if rest else "")
    if count < 20:
        return _ONES[count]
    tens, ones = divmod(count, 10)
    return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")


def test_the_examples_readme_lists_every_script_once_in_order() -> None:
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| (\d{2,}) \| `(\d{2,}_[a-z0-9_]+\.py)` \|", text, re.MULTILINE)
    assert [name for _, name in listed] == SCRIPTS
    assert all(_number(name) == number for number, name in listed)


def test_the_examples_readme_states_the_count() -> None:
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    count = _words(len(SCRIPTS))
    assert f"{count.capitalize()} runnable scripts" in text
    assert f"all {count} are executed" in " ".join(text.split())


def test_the_examples_guide_lists_every_script() -> None:
    """By number in its sections' tables, or by name in its learning path; some in both."""

    text = (ROOT / "docs" / "EXAMPLES.md").read_text(encoding="utf-8")
    numbers = re.findall(r"^\| (\d{2,}) \|", text, re.MULTILINE)
    named = re.findall(r"^\| `(\d{2,})_[a-z0-9_]+\.py` \|", text, re.MULTILINE)
    assert set(numbers) | set(named) == {_number(name) for name in SCRIPTS}


def test_the_readme_counts_the_other_examples() -> None:
    """The README names one example and counts the rest."""

    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"The other {len(SCRIPTS) - 1} examples" in " ".join(text.split())
