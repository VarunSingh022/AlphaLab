"""v4.4.0's consolidated historical work register is current and every disposition earned (W01).

The v4.4.0 brief asks for one register of every obligation recorded from v2.0
to v4.3, each with an evidence-backed disposition, none silently dropped.
``docs/audit/scripts/historical_reconciliation_v44.py`` reads the records that
hold them -- the completion ledger, the v4.0 historical inventory, v4.3.0's gap
register, the ADRs, the v4.3 ADRs' settled limitations -- and this test holds
the generated register to them: it is current, every ledger entry closed as
implemented cites evidence that exists, and every item the programme takes up
is in a workstream.
"""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path = ROOT / "docs" / "audit" / "scripts" / "historical_reconciliation_v44.py"
    spec = importlib.util.spec_from_file_location("historical_reconciliation_v44", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_register_is_current_and_every_disposition_has_its_evidence(
    script: ModuleType,
) -> None:
    rows, problems = script.build()

    assert problems == []
    assert script.OUTPUT.read_text(encoding="utf-8") == script.render(rows)


def test_every_source_is_read_whole(script: ModuleType) -> None:
    """Nothing is dropped: each source's count is the count its own record states.

    An ADR of a later release is no item of v4.4.0's register: it is in its own programme's.
    """

    rows, _ = script.build()
    by_source = Counter(row.source for row in rows)
    ledger = (ROOT / "docs" / "audit" / "PRE_V4_COMPLETION_LEDGER.yaml").read_text(encoding="utf-8")
    inventory = (ROOT / "docs" / "audit" / "V4_HISTORICAL_INVENTORY.md").read_text(encoding="utf-8")

    assert by_source["ledger"] == ledger.count("\n  - id: ")
    assert f"**{by_source['inventory']} items in 39 sections:**" in inventory
    assert by_source["v4.3 gap register"] == 53
    decided = sorted(path.name[:4] for path in (ROOT / "docs" / "ADR").glob("[0-9]*.md"))
    assert script.LAST_ADR == "0101"
    assert by_source["ADR"] == decided.index(script.LAST_ADR) + 1


def test_nothing_is_partly_done_or_still_to_do(script: ModuleType) -> None:
    """The owner's mandate leaves no obligation for a later release (D-18).

    FUT-042 was delivered whole and still read as partial here, its disposition being
    written by hand: what the ledger calls implemented is held to be so.
    """

    rows, _ = script.build()
    unfinished = {script.VALIDATE, script.PARTIAL, script.V44}

    assert [row.identifier for row in rows if row.disposition in unfinished] == []
    delivered = {
        finding["id"]
        for finding in script._ledger()
        if finding["implementation_status"].startswith("implemented (")
    }
    settled = {script.COMPLETED, script.SUPERSEDED}
    assert [
        row.identifier
        for row in rows
        if row.identifier in delivered and row.disposition not in settled
    ] == []


def test_the_ledgers_reader_agrees_with_every_entry_it_reads(script: ModuleType) -> None:
    """The reader needs no YAML library; it must still read what the ledger says."""

    findings = script._ledger()

    assert len({finding["id"] for finding in findings}) == len(findings)
    assert all(finding.get("implementation_status") for finding in findings)
    assert all(finding.get("finding") for finding in findings)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("**Accepted** (2026-12-20), under the owner's delegation.", "COMPLETED"),
        ("Superseded by ADR-0042, which states the rule whole.", "SUPERSEDED"),
        ("Accepted; supersedes ADR-0011's narrower rule.", "COMPLETED"),
        (
            "**Proposed -- awaiting the owner's review**. It changes no accepted decision "
            "until the owner accepts it.",
            "V44",
        ),
        (
            "**Rejected for adoption** -- the owner's decision. The decisions it records "
            "were accepted; its proposal was not.",
            "EXCLUDED",
        ),
        ("Draft, under discussion.", None),
    ],
)
def test_an_adrs_disposition_is_read_from_its_status(
    script: ModuleType, status: str, expected: str | None
) -> None:
    """A proposal or a rejected proposal is never completed, whatever its status mentions."""

    assert script._adr_disposition(status) == (
        None if expected is None else getattr(script, expected)
    )


def test_the_2x_objective_is_closed_by_the_owner_and_never_counted_as_achieved(
    script: ModuleType,
) -> None:
    """FUT-054 and the gap it was the remainder of: retired by D-17, not met, not open."""

    rows, _ = script.build()
    by_id = {row.identifier: row for row in rows}

    for identifier in ("FUT-054", "GAP-14"):
        assert by_id[identifier].disposition == script.RETIRED
    assert by_id["FUT-054"].status.startswith("closed by the owner's decision, not achieved")
    assert "not achieved" in script.RETIRED
    # Two items, and no other: a second retirement is a decision to record here.
    assert [row.identifier for row in rows if row.disposition == script.RETIRED] == [
        "FUT-054",
        "GAP-14",
    ]


@pytest.mark.parametrize(
    ("status", "found"),
    [
        # The ledger says it is delivered, or left for later: this register would hide which.
        ("implemented (v4.4.0)", "says so in both"),
        ("accepted as future work (v5.0): ROADMAP Future work FUT-054", "says so in both"),
        # Retired, but by a decision nobody recorded, or without saying it was not achieved.
        (
            "closed by the owner's decision, not achieved (v4.4.0, D-99)",
            "D-99, which the programme does not record",
        ),
        ("closed by the owner's decision (v4.4.0, D-17)", "says so in both"),
    ],
)
def test_a_retirement_the_records_do_not_agree_on_is_refused(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, status: str, found: str
) -> None:
    entries: list[dict[str, Any]] = [dict(finding) for finding in script._ledger()]
    for entry in entries:
        if entry["id"] == "FUT-054":
            entry["implementation_status"] = status
    monkeypatch.setattr(script, "_ledger", lambda: entries)

    _, problems = script.build()

    assert any(p.startswith("FUT-054") and found in p for p in problems), problems


def test_an_entry_retired_in_the_ledger_alone_is_refused(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other way round: this register still calls it delivered."""

    entries: list[dict[str, Any]] = [dict(finding) for finding in script._ledger()]
    for entry in entries:
        if entry["id"] == "FUT-055":
            entry["implementation_status"] = (
                "closed by the owner's decision, not achieved (v4.4.0, D-17)"
            )
    monkeypatch.setattr(script, "_ledger", lambda: entries)

    _, problems = script.build()

    assert any(p.startswith("FUT-055") and "says so in both" in p for p in problems), problems


def test_every_obligation_taken_up_names_its_workstream(script: ModuleType) -> None:
    rows, _ = script.build()

    for row in rows:
        if row.disposition == script.V44:
            assert row.workstream, row.identifier
