"""Nothing required is left for a later release (v3.13, ledger DOC-008).

v3.13 is the last release before the v4.0 freeze, and its claim is that every
entry of the pre-v4 ledger is implemented or kept with its reason, and that
nothing is assigned beyond it. When v3.13 re-read the current-state documents,
``docs/ARCHITECTURE.md``'s Implementation Status -- the section it calls
authoritative -- still called three rows "deliberately deferred": execution-path
delivery of external information (delivered in v3.12), construction's estimated,
EWMA and factor-model covariances (v3.11), and five execution capabilities
(v3.11 to v3.13). Nothing held the ledger's own claim either. These tests hold
both: the ledger, and the documents that describe the current state.
"""

from __future__ import annotations

import re
from pathlib import Path

import alphalab

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "docs" / "audit" / "PRE_V4_COMPLETION_LEDGER.yaml"

#: The documents that state what is built now, as opposed to what an ADR decided.
CURRENT_STATE = (
    "README.md",
    "docs/ARCHITECTURE.md",
    "docs/README.md",
    "ROADMAP.md",
    "nowandfuture.md",
)

#: How a closed entry's status begins: delivered, kept with its reason, or --
#: since v4.0 (TST-017) -- accepted as future work with its acceptance criteria,
#: which ``test_accepted_future_work_is_stated_and_on_the_roadmap`` holds; or, since
#: v4.4 (D-17), retired by the owner without being achieved, which
#: ``test_what_the_owner_retired_is_not_called_achieved_or_left_open`` holds.
CLOSED = (
    "implemented (",
    "kept as a boundary",
    "kept as a stated limitation",
    "kept as an external boundary",
    "accepted as future work (",
    "closed by the owner's decision, not achieved (",
)

#: What an accepted future-work entry must state, each by its label.
FUTURE_FIELDS = (
    "Limitation:",
    "Impact:",
    "Reason for deferral:",
    "Interim safe behaviour:",
    "Target horizon:",
    "Dependencies:",
    "Completion criteria:",
)


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.lstrip("v").split("."))


def _entries() -> list[tuple[str, str, str]]:
    """``(id, implementation status, release)`` of every ledger entry."""

    found = []
    for entry in LEDGER.read_text(encoding="utf-8").split('\n  - id: "')[1:]:
        status = re.search(r'\n    implementation_status: "([^"]*)"', entry)
        release = re.search(r'\n    release: "([^"]*)"', entry)
        assert status is not None and release is not None, entry[:40]
        found.append((entry.split('"', 1)[0], status.group(1), release.group(1)))
    return found


def test_the_ledger_is_read_whole() -> None:
    """A guard on the guard: every entry is parsed, and the count is the ledger's."""

    entries = _entries()
    text = LEDGER.read_text(encoding="utf-8")
    assert len(entries) == text.count('\n  - id: "') >= 215
    assert len({identifier for identifier, _, _ in entries}) == len(entries)


def test_accepted_future_work_is_stated_and_on_the_roadmap() -> None:
    """An entry may be left for later only as accepted, stated, tracked work (v4.0, TST-017).

    Each ``accepted as future work`` entry states its limitation, impact, reason,
    interim safe behaviour, horizon, dependencies and completion criteria, and
    ROADMAP's Future work section lists it by ID. Nothing else may stay open.
    """

    text = LEDGER.read_text(encoding="utf-8")
    roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    assert "\n# Future work" in roadmap, "ROADMAP has no Future work section"
    future = roadmap.split("\n# Future work", 1)[1].split("\n# ", 1)[0]
    statuses = {i: s for i, s, _ in _entries()}
    accepted = [(i, s) for i, s in statuses.items() if s.startswith("accepted as future work (")]
    # A guard on the guard: the statuses are read as written, so an empty list of
    # accepted work is a fact and not a misread. v4.0 accepted FUT-001, which v4.1
    # delivered; the v4.2.0 program delivered FUT-002 and FUT-009 to FUT-021, and
    # its phase 2 global gap audit accepted FUT-022 to FUT-029, which phase 3
    # delivers in turn: what remains open is whatever the ledger accepts now.
    assert statuses["FUT-001"].startswith("implemented ("), statuses["FUT-001"]
    assert statuses["FUT-021"].startswith("implemented ("), statuses["FUT-021"]
    assert statuses["FUT-022"].startswith("implemented ("), statuses["FUT-022"]
    assert statuses["FUT-023"].startswith("implemented ("), statuses["FUT-023"]
    assert statuses["FUT-025"].startswith("implemented ("), statuses["FUT-025"]
    assert statuses["FUT-026"].startswith("implemented ("), statuses["FUT-026"]
    assert statuses["FUT-024"].startswith("implemented ("), statuses["FUT-024"]
    assert statuses["FUT-028"].startswith("implemented ("), statuses["FUT-028"]
    assert statuses["FUT-027"].startswith("implemented ("), statuses["FUT-027"]
    assert statuses["FUT-029"].startswith("implemented ("), statuses["FUT-029"]
    # Phase 3's global gap audit accepted FUT-030 to FUT-036, which phase 4
    # delivers in turn.
    assert statuses["FUT-030"].startswith("implemented ("), statuses["FUT-030"]
    assert statuses["FUT-031"].startswith("implemented ("), statuses["FUT-031"]
    assert statuses["FUT-032"].startswith("implemented ("), statuses["FUT-032"]
    # Phase 4's global gap audit accepted FUT-037 to FUT-040, which phase 5
    # delivers in turn.
    assert statuses["FUT-037"].startswith("implemented ("), statuses["FUT-037"]
    assert statuses["FUT-038"].startswith("implemented ("), statuses["FUT-038"]
    assert statuses["FUT-039"].startswith("implemented ("), statuses["FUT-039"]
    assert statuses["FUT-040"].startswith("implemented ("), statuses["FUT-040"]
    # The phase 5 engine integration audit proposed FUT-041 to FUT-043, which
    # phase 6 takes up in turn.
    assert statuses["FUT-041"].startswith("implemented ("), statuses["FUT-041"]
    assert statuses["FUT-043"].startswith("implemented ("), statuses["FUT-043"]
    # The last of it was FUT-042, delivered in v4.4.0. A status in the words of one that
    # is accepted would still be read, so none is a fact here too.
    assert statuses["FUT-042"].startswith("implemented ("), statuses["FUT-042"]
    for identifier, _ in accepted:
        entry = text.split(f'\n  - id: "{identifier}"', 1)[1].split('\n  - id: "', 1)[0]
        change = re.search(r'\n    required_change: "([^"]*)"', entry)
        assert change is not None, identifier
        missing = [label for label in FUTURE_FIELDS if label not in change.group(1)]
        assert not missing, f"{identifier} does not state {missing}"
        assert identifier in future, f"{identifier} is not on ROADMAP's Future work"
    listed = set(re.findall(r"\bFUT-\d{3}\b", future))
    assert listed == {identifier for identifier, _ in accepted}, "ROADMAP lists other future work"


def test_what_the_owner_retired_is_not_called_achieved_or_left_open() -> None:
    """An obligation retired by decision is closed, and says what it did not reach (v4.4, D-17).

    FUT-054's twice M11's start was not achieved, and the owner retired it. Its
    entry keeps the requirement it had, names the decision, and says what
    reviving it takes; ROADMAP no longer plans it.
    """

    text = LEDGER.read_text(encoding="utf-8")
    roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    future = roadmap.split("\n# Future work", 1)[1].split("\n# ", 1)[0]
    register = (ROOT / "docs" / "work" / "v4.4.0" / "programme.json").read_text(encoding="utf-8")
    retired = {i: s for i, s, _ in _entries() if s.startswith("closed by the owner's decision")}

    assert set(retired) == {"FUT-054"}
    for identifier, status in retired.items():
        decision = re.fullmatch(
            r"closed by the owner's decision, not achieved \(v[\d.]+, (D-\d\d)\)", status
        )
        assert decision is not None, f"{identifier}: {status!r}"
        assert f'"id": "{decision.group(1)}"' in register, f"{identifier}'s decision is unrecorded"
        entry = text.split(f'\n  - id: "{identifier}"', 1)[1].split('\n  - id: "', 1)[0]
        assert "Completion criteria:" in entry, f"{identifier} no longer states its requirement"
        assert "was not achieved" in entry, f"{identifier} does not say it was not achieved"
        assert "a new, separately justified proposal" in entry, f"{identifier}: how it is revived"
        assert identifier not in future, f"{identifier} is retired and still on Future work"


def test_every_ledger_entry_is_implemented_or_kept_with_its_reason() -> None:
    still_open = [(i, s) for i, s, _ in _entries() if not s.startswith(CLOSED)]
    assert not still_open, f"open ledger entries: {still_open}"


def test_no_ledger_entry_is_assigned_beyond_this_release() -> None:
    current = _version(alphalab.__version__)
    later = [(i, r) for i, _, r in _entries() if _version(r) > current]
    assert not later, f"assigned to a later release: {later}"


def test_no_current_state_document_calls_anything_deferred() -> None:
    offenders = []
    for document in CURRENT_STATE:
        text = (ROOT / document).read_text(encoding="utf-8")
        for match in re.finditer(r"not implemented, deliberately deferred", text, re.IGNORECASE):
            line = text.count("\n", 0, match.start()) + 1
            offenders.append(f"{document}:{line}")
    assert not offenders, f"a deferral the ledger does not hold: {offenders}"


def test_every_item_roadmap_planned_before_v4_is_delivered() -> None:
    text = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    section = text.split("# Planned before v4", 1)[1].split("\n# ", 1)[0]
    rows = [line for line in section.splitlines() if re.match(r"^\| .* \| [A-Z]{3}-\d{3} \|", line)]
    assert rows, "the planned-before-v4 table moved; this guard reads it"
    undelivered = [row for row in rows if "delivered" not in row.rsplit("|", 2)[-2]]
    assert not undelivered, f"planned and not delivered: {undelivered}"


def test_no_text_promises_what_a_later_version_will_do() -> None:
    """The library and its guides say what is, not what 5.0 may be (v4.4, D-21).

    Until v4.4 a docstring said that 5.0 may change a schedule's default, a guide that it
    makes the fill timing required, and another that something v3.11 had delivered was planned
    for it. The stability policy names what 5.0 removes, and may.
    """

    promise = re.compile(
        r"\b5\.0\s+(?:makes|may|will|replaces|requires)\b|\bat\s+5\.0\b|\bplanned\s+for\s+v?\d"
    )
    files = [*(ROOT / "alphalab").rglob("*.py"), *(ROOT / "docs").glob("*.md")]
    files += [ROOT / name for name in ("README.md", "ROADMAP.md", "SECURITY.md")]
    promised = [
        f"{path.relative_to(ROOT)}: {found.group(0)!r}"
        for path in files
        for found in promise.finditer(path.read_text(encoding="utf-8"))
    ]
    assert promised == []
