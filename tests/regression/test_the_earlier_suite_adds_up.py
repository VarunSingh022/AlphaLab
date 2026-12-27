"""What v4.3.0's own tests say of this library is counted once, and said alike everywhere (V44-F80).

``docs/audit/scripts/earlier_suite_v4_4.py`` runs them. It needs the release's tag and some
minutes, so it is no part of this suite. On 2026-12-27 its figures were given in ways that did
not agree. A message added up six summary lines and said 15,359 for 16,559. 174 counted the one
test that asks which version is installed, 173 left it out, and a reason's pattern fitted it
too. Two documents sorted the 173 differently. Each sum was right of something, and nothing
held them to each other.

Now the script counts tests and not summary lines, and its record names every test that does
not hold and no total of them. These tests hold the record to itself, to the reasons and to the
library it is of, and every document to what is written from it.
"""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab import __version__
from alphalab.lifecycle import engine_source_digest

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    path = ROOT / "docs" / "audit" / "scripts" / "earlier_suite_v4_4.py"
    spec = importlib.util.spec_from_file_location("earlier_suite_v4_4", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUITE = _load()
RECORD: dict[str, Any] = json.loads(SUITE.RECORD.read_text(encoding="utf-8"))
NAMED = [test for reason in RECORD["do_not_hold"] for test in reason["tests"]]

# --- the record -----------------------------------------------------------------------


def test_the_record_adds_up() -> None:
    assert SUITE.adds_up(RECORD) == []
    # And by hand: every case collected is left out, holds, or is named once.
    assert len(set(NAMED)) == len(NAMED)
    assert not set(NAMED) & set(RECORD["left_out"])
    assert RECORD["collected"] == len(RECORD["left_out"]) + RECORD["hold"] + len(NAMED)
    assert RECORD["before"] <= RECORD["collected"]


def test_each_test_that_does_not_hold_has_the_one_reason_it_is_filed_under() -> None:
    for reason in RECORD["do_not_hold"]:
        for test in reason["tests"]:
            assert SUITE.reasons(test) == [reason["why"]], test
    for test in RECORD["left_out"]:
        assert SUITE.reasons(test) == [], "left out, and a reason's pattern fits it all the same"


def test_the_record_is_of_the_library_it_is_released_with() -> None:
    """As the release certificate is: a change to the library is asked again (three minutes)."""

    assert __version__ != "4.4.0" or RECORD["library"] == engine_source_digest(), (
        "run: python docs/audit/scripts/earlier_suite_v4_4.py --write"
    )


# --- what is said of it ---------------------------------------------------------------

#: Each document that gives a figure of it, and the words it is given in.
SAID: dict[str, tuple[Callable[[Any], str], ...]] = {
    "docs/ADR/0101-what-a-release-keeps-for-the-one-before.md": (SUITE.stated,),
    "docs/work/v4.4.0/PROGRAMME.md": (SUITE.stated, SUITE.stated_shortly),
    "docs/work/v4.4.0/REPORT.md": (SUITE.stated, SUITE.stated_shortly, SUITE.stated_in_full),
    "docs/work/v4.4.0/programme.json": (SUITE.stated, SUITE.stated_shortly),
}

#: A text about these tests, and a figure: three digits or more, and no part of a name or date.
_ABOUT = re.compile(
    r"v4\.3\.0's (?:own )?(?:[\d,]+ )?(?:own )?(?:tests|test suite|unit)|earlier_suite"
)
_FIGURE = re.compile(r"(?<![\w.,/`-])\d{1,3}(?:,\d{3})+(?![\w-])|(?<![\w.,/`-])\d{3,}(?![\w.-])")


def _plain(text: str) -> str:
    return " ".join(text.split())


#: What the script writes of the record, each line of it.
WRITTEN = [
    _plain(line)
    for say in (SUITE.stated_in_full, SUITE.stated, SUITE.stated_shortly)
    for line in say(RECORD).splitlines()
    if line
]


def _figures(passage: str) -> list[str]:
    """The figures ``passage`` gives of these tests beside what the script writes."""

    passage = _plain(passage)
    for written in WRITTEN:
        passage = passage.replace(written, "")
    return _FIGURE.findall(passage) if _ABOUT.search(passage) else []


def _strings(held: Any) -> Iterator[str]:
    if isinstance(held, str):
        yield held
    elif isinstance(held, dict):
        # The account of what was wrong gives the wrong figures, and is the one place that may.
        if held.get("id") != "V44-F80":
            yield from (text for each in held.values() for text in _strings(each))
    elif isinstance(held, list):
        yield from (text for each in held for text in _strings(each))


def _passages(path: Path) -> Iterator[str]:
    """``path`` a paragraph, a table's row, a line of YAML or a JSON string at a time."""

    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        yield from _strings(json.loads(text))
        return
    for paragraph in re.split(r"\n\s*\n", text):
        lines = paragraph.splitlines()
        alone = path.suffix != ".md" or all(line.lstrip().startswith("|") for line in lines)
        yield from lines if alone else [paragraph]


@pytest.mark.parametrize("document", SAID)
def test_a_document_says_what_the_record_does(document: str) -> None:
    text = _plain((ROOT / document).read_text(encoding="utf-8"))
    for written in SAID[document]:
        assert _plain(written(RECORD)) in text, written.__name__


def test_nothing_else_gives_a_figure_of_it() -> None:
    """A figure of one's own is a second count, and in time another number."""

    documents = {*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")}
    documents |= {*(ROOT / "docs").rglob("*.yaml"), *(ROOT / "docs" / "work").rglob("*.json")}
    # The register's rendering, which a test of its own holds to the register read here.
    documents.remove(ROOT / "docs" / "work" / "v4.4.0" / "PROGRAMME.md")
    assert len(documents) > 100
    found = {
        path.relative_to(ROOT).as_posix(): (figures, passage[:200])
        for path in sorted(documents)
        for passage in _passages(path)
        if (figures := _figures(passage))
    }
    assert not found


@pytest.mark.parametrize(
    ("said", "figures"),
    [
        ("15,359 of v4.3.0's tests pass on this library and 174 don't.", ["15,359", "174"]),
        ("v4.3.0's own 16,732 tests, run on this library", ["16,732"]),
        ("v4.3.0's own test suite: 152 state a version, 13 meet a correction", ["152"]),
        (f"v4.3.0's own tests on this library: {SUITE.stated(RECORD)}.", []),
        (f"v4.3.0's own tests, as W35 ran them for ADR-0101: {SUITE.stated_shortly(RECORD)}", []),
        ("each of v4.3.0's 4,646 public functions and methods", []),
        ("The suite, warnings as errors: 21,849 tests passed", []),
    ],
)
def test_a_figure_given_beside_the_record_is_seen(said: str, figures: list[str]) -> None:
    assert _figures(said) == figures


# --- the script -----------------------------------------------------------------------


def _made() -> Any:
    """What the record was made from: its named tests failing, and as many holding as hold."""

    holding = [f"tests/unit/test_holds.py::test_{n}" for n in range(RECORD["hold"])]
    passed = {"setup": "passed", "call": "passed", "teardown": "passed"}
    phases = dict.fromkeys(holding, passed)
    phases |= dict.fromkeys([*NAMED, *RECORD["left_out"]], passed | {"call": "failed"})
    collected = (*RECORD["left_out"], *NAMED, *holding)
    return SUITE.Asked(frozenset(collected[: RECORD["before"]]), collected, phases, ())


ASKED = _made()
HELD = "tests/unit/test_holds.py::test_0"


def test_the_record_is_what_the_script_makes_of_such_a_run() -> None:
    record, amiss = SUITE.reconcile(ASKED, RECORD["library"])
    assert amiss == []
    assert record == RECORD


@pytest.mark.parametrize(
    ("said", "amiss"),
    [
        (
            {"setup": "skipped", "teardown": "passed"},
            f"neither holds nor fails, but skipped: {HELD}",
        ),
        ({"setup": "passed", "call": "skipped"}, f"neither holds nor fails, but skipped: {HELD}"),
        ({"setup": "passed"}, f"neither holds nor fails, but never ended: {HELD}"),
        ({}, f"neither holds nor fails, but never ended: {HELD}"),
        (
            {"setup": "passed", "call": "expected to fail", "teardown": "passed"},
            f"neither holds nor fails, but expected to fail: {HELD}",
        ),
        ({"setup": "failed"}, f"has 0 reasons, and needs one: {HELD} []"),
        ({"setup": "passed", "call": "failed"}, f"has 0 reasons, and needs one: {HELD} []"),
        (
            {"setup": "passed", "call": "passed", "teardown": "failed"},
            f"has 0 reasons, and needs one: {HELD} []",
        ),
    ],
)
def test_a_case_that_did_not_plainly_hold_is_never_counted_as_one_that_did(
    said: dict[str, str], amiss: str
) -> None:
    record, found = SUITE.reconcile(ASKED._replace(phases={**ASKED.phases, HELD: said}), "")
    assert amiss in found
    assert record["hold"] == RECORD["hold"] - 1
    assert any("which is not the" in each for each in found), "nor is it lost"


def test_a_test_with_two_reasons_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the one left out had been, when it was counted and a reason's pattern fitted it."""

    again = {"says it again": ("grown", 1, (NAMED[0],))}
    monkeypatch.setattr(SUITE, "EXPECTED", SUITE.EXPECTED | again)
    _, amiss = SUITE.reconcile(ASKED, "")
    assert any(each.startswith(f"has 2 reasons, and needs one: {NAMED[0]}") for each in amiss)


def test_a_case_that_is_missing_unread_or_there_twice_is_seen() -> None:
    asked = ASKED
    gone = asked._replace(before=asked.before | {"tests/unit/test_gone.py::test_it"})
    assert (
        "asked of v4.3.0, and not here: tests/unit/test_gone.py::test_it"
        in (SUITE.reconcile(gone, "")[1])
    )
    unread = asked._replace(unread=("tests/unit/test_unread.py",))
    assert (
        "could not be read, so asked nothing: tests/unit/test_unread.py"
        in (SUITE.reconcile(unread, "")[1])
    )
    twice = asked._replace(collected=(*asked.collected, HELD))
    assert f"collected twice: {HELD}" in SUITE.reconcile(twice, "")[1]
    stray = asked._replace(collected=tuple(t for t in asked.collected if t != HELD))
    assert f"ran, and was not collected: {HELD}" in SUITE.reconcile(stray, "")[1]
    (left_out,) = RECORD["left_out"]
    absent = asked._replace(collected=tuple(t for t in asked.collected if t != left_out))
    assert f"left out, and not among them: {left_out}" in SUITE.reconcile(absent, "")[1]


def test_one_that_was_expected_not_to_hold_and_does_is_seen() -> None:
    asked = ASKED
    now = {"setup": "passed", "call": "passed", "teardown": "passed"}
    (reason,) = [r for r in RECORD["do_not_hold"] if r["why"].startswith("files a run whose")]
    (test,) = reason["tests"]
    _, amiss = SUITE.reconcile(asked._replace(phases={**asked.phases, test: now}), "")
    assert f"1 were expected of these, and there are 0: {reason['why']}" in amiss
    assert any(each.startswith("expected not to hold, and does: ") for each in amiss)


def test_a_record_that_contradicts_itself_is_refused() -> None:
    def altered(change: Callable[[dict[str, Any]], object]) -> list[str]:
        record = json.loads(json.dumps(RECORD))
        change(record)
        return list(SUITE.adds_up(record))

    asked = SUITE.totals(RECORD).asked
    total = altered(lambda r: r.update(hold=15_359))
    assert total == [f"15,359 hold and {len(NAMED)} do not, which is not the {asked:,} asked"]
    (left_out,) = RECORD["left_out"]
    counted = altered(lambda r: r["do_not_hold"][0]["tests"].append(left_out))
    assert f"left out, and counted: {left_out}" in counted
    first = RECORD["do_not_hold"][0]["tests"][0]
    moved = altered(lambda r: r["do_not_hold"][1]["tests"].append(first))
    assert f"named twice: {first}" in moved and f"filed where it does not belong: {first}" in moved
    dropped = altered(lambda r: r["do_not_hold"].pop())
    assert any(each.startswith("a reason the record leaves out: ") for each in dropped)
    kind = altered(lambda r: r["do_not_hold"][0].update(kind="corrected"))
    assert any(each.startswith("of the kind 'corrected', where 'grown' is ") for each in kind)


def test_a_run_is_held_to_the_record_and_kept_only_where_it_adds_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked = ASKED
    monkeypatch.setattr(SUITE, "ask", lambda folder, workers: asked)
    monkeypatch.setattr(SUITE, "_library", lambda: RECORD["library"])
    assert SUITE.main([]) == 0
    assert SUITE.stated(RECORD) in capsys.readouterr().out

    # One more that fails, with a reason or none, is not what the record says.
    monkeypatch.setattr(SUITE, "RECORD", tmp_path / "kept.json")
    failed = {**asked.phases, HELD: {"setup": "passed", "call": "failed"}}
    monkeypatch.setattr(SUITE, "ask", lambda folder, workers: asked._replace(phases=failed))
    assert SUITE.main(["--write"]) == 1
    assert not SUITE.RECORD.exists(), "what does not add up is not kept"
    monkeypatch.setattr(SUITE, "ask", lambda folder, workers: asked)
    assert SUITE.main([]) == 1, "there is no record to hold it to"
    assert "not what kept.json says: hold" in capsys.readouterr().out
    assert SUITE.main(["--write"]) == 0
    assert json.loads(SUITE.RECORD.read_text(encoding="utf-8")) == RECORD


def test_what_each_case_says_is_heard_by_phase_and_by_library() -> None:
    before = [("collected", "a"), ("collected", "b")]
    here = [
        ("collected", "a"),
        ("collected", "b"),
        ("collected", "b[new]"),
        ("unread", "c.py"),
        ("phase", "a", "setup", "passed"),
        ("phase", "a", "call", "failed"),
        ("phase", "a", "teardown", "passed"),
    ]
    asked = SUITE.heard(before, here)
    assert asked.before == {"a", "b"}
    assert asked.collected == ("a", "b", "b[new]")
    assert asked.unread == ("c.py",)
    assert asked.phases == {"a": {"setup": "passed", "call": "failed", "teardown": "passed"}}
    assert SUITE.outcome(asked.phases["a"]) == "failed"
