"""Generate and check v4.4.0's consolidated historical work register (W01).

Usage, from the repository root::

    python docs/audit/scripts/historical_reconciliation_v44.py           # write the register
    python docs/audit/scripts/historical_reconciliation_v44.py --check   # fail when stale

The v4.4.0 brief asks for one register of every obligation AlphaLab has
recorded from v2.0 to v4.3, each with an evidence-backed disposition. The
records already exist, each in its own place, and this script reads them
rather than copying them, so the register cannot drift from its sources:

* the pre-v4 completion ledger (``docs/audit/PRE_V4_COMPLETION_LEDGER.yaml``):
  every KD, FUT, GAP-class, LIM, BDY, DOC, TST ... finding from v3.9 to v4.3;
* the v4.0 historical inventory (``docs/audit/V4_HISTORICAL_INVENTORY.md``):
  every non-goal, deferral and open question the v2.0 to v3.13 ADRs and
  CHANGELOG stated, 257 items in 39 sections;
* v4.3.0's gap register (``docs/work/v4.3.0/progress.json``): GAP-01 to GAP-53;
* every ADR's status (``docs/ADR``), to the last v4.4.0 accepted, ADR-0101;
* the limitations the v4.3 ADRs record as settled at implementation, which no
  ledger entry classified (found by this audit: :data:`SETTLED_LIMITATIONS`);
* what v4.4 itself found (:data:`V44_FINDINGS`).

Each item gets one of the brief's six dispositions, or the one the brief has no
name for: **7. Closed by the owner's decision, not achieved** -- an obligation
the owner retired without its being met (D-17, which retired FUT-054's 2.00
times M11's start). It is neither completed nor open: its ledger entry says
both that the owner closed it and that it was not achieved, and names the
decision, which the programme register records. The evidence an item's
disposition rests on is checked, not trusted: a ledger entry closed as
implemented must cite a test, benchmark or example that exists in the tree,
or be one of the documentation entries :data:`DOCUMENTATION_ONLY` names, and
every item this programme takes up names its workstream in
``docs/work/v4.4.0/programme.json``. The suite as a whole -- which the
local gate and hosted CI run -- is the behavioural evidence for every
completed item.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
LEDGER: Final = ROOT / "docs" / "audit" / "PRE_V4_COMPLETION_LEDGER.yaml"
INVENTORY: Final = ROOT / "docs" / "audit" / "V4_HISTORICAL_INVENTORY.md"
PROGRESS_V43: Final = ROOT / "docs" / "work" / "v4.3.0" / "progress.json"
PROGRAMME: Final = ROOT / "docs" / "work" / "v4.4.0" / "programme.json"
ADR_DIR: Final = ROOT / "docs" / "ADR"
#: This register is v4.4.0's: what a later release decided is in its own records.
LAST_ADR: Final = "0101"
OUTPUT: Final = ROOT / "docs" / "work" / "v4.4.0" / "HISTORICAL_RECONCILIATION.md"

#: The brief's six dispositions, in its order, then the one for an obligation the
#: owner retired without its being achieved (D-17): never counted as completed.
COMPLETED: Final = "1. Completed and verified"
VALIDATE: Final = "2. Implemented, further validation required"
PARTIAL: Final = "3. Partially implemented"
V44: Final = "4. To be implemented in v4.4"
SUPERSEDED: Final = "5. Superseded or reclassified"
EXCLUDED: Final = "6. Deliberately excluded"
RETIRED: Final = "7. Closed by the owner's decision, not achieved"
DISPOSITIONS: Final = (COMPLETED, VALIDATE, PARTIAL, V44, SUPERSEDED, EXCLUDED, RETIRED)

#: How the ledger states such a closure, naming the owner's decision.
_RETIRED_STATUS: Final = re.compile(
    r"closed by the owner's decision, not achieved \(v\d+\.\d+\.\d+, (D-\d\d)\)"
)

#: Ledger entries closed with no test to cite, and the evidence they rest on instead.
DOCUMENTATION_ONLY: Final[Mapping[str, str]] = {
    "DOC-001": "documentation review (the documents themselves)",
    "DOC-002": "documentation review (the documents themselves)",
    "DOC-003": "the scripted README package-tree check of the release audit",
    "DOC-004": "documentation",
    "DOC-007": "documentation",
    "EXM-001": "the examples gate (every example runs in CI)",
    "PER-005": "the schema upgrade path, whose tests read every older payload",
    "TST-010": "benchmarks/benchmark_institutional.py, run by the benchmarks workflow",
}

#: Ledger entries closed because what they named left the library.
LEDGER_SUPERSEDED: Final[Mapping[str, str]] = {
    "DET-002": "the optimizer package it pinned was removed in v3.12 (its pin went with it)",
}

#: What v4.4 does with each obligation it takes up, by identifier: the
#: workstream, and the disposition this programme has reached. An entry moves
#: from V44 to its final disposition only with its evidence.
V44_DISPOSITIONS: Final[Mapping[str, tuple[str, str, str]]] = {
    "DAT-008": (
        "W31",
        COMPLETED,
        "Delivered in v4.4.0 (W31, ADR-0092): the ledger cites its tests. It was what v4.3 left "
        "of GAP-22.",
    ),
    "FUT-042": (
        "W35",
        COMPLETED,
        "Opt-in since v4.3; the migration in W09 (migrate_manifest), and in W35 a call that "
        "records everything without being asked (manifest_with_provenance). What "
        "manifest_for_run returns stays as it is for good (D-20): the ledger cites its tests.",
    ),
    "FUT-047": (
        "W08",
        COMPLETED,
        "Brought forward from v5.0 and delivered in v4.4.0 as a stated choice (W08, D-01).",
    ),
    "FUT-048": (
        "W07",
        COMPLETED,
        "Brought forward from v5.0 and delivered in v4.4.0 as a stated choice (W07, D-01).",
    ),
    "FUT-049": ("W05", COMPLETED, "Delivered in v4.4.0 (W05): the ledger cites its tests."),
    "FUT-050": ("W06", COMPLETED, "Delivered in v4.4.0 (W06): the ledger cites its tests."),
    "FUT-051": ("W02", COMPLETED, "Delivered in v4.4.0 (W02): the ledger cites its tests."),
    "FUT-052": ("W04", COMPLETED, "Delivered in v4.4.0 (W04): the ledger cites its tests."),
    "FUT-053": ("W03", COMPLETED, "Delivered in v4.4.0 (W03): the ledger cites its tests."),
    "FUT-054": (
        "W19",
        RETIRED,
        "The 2.00 objective was not achieved. The owner withdrew it (D-16) and, the bounded "
        "work done, retired it permanently (D-17): docs/work/v4.4.0/FUT-054-CLOSURE.md.",
    ),
    "FUT-055": (
        "W10",
        COMPLETED,
        "Delivered in v4.4.0 (W10, ADR-0079): the ledger cites its tests; what the four "
        "classes did not express is LIM-014, delivered too (W22, ADR-0083).",
    ),
}


@dataclass(frozen=True, slots=True)
class Settled:
    """A limitation a v4.3 ADR records as settled at implementation."""

    key: str
    adr: str
    text: str
    disposition: str
    note: str


#: The v4.3 ADRs' limitations stated under "None is accepted at drafting ...
#: settled at implementation", or as plain bullets after it. The ledger's ADR
#: reader (tests/regression/test_every_adr_deferral_is_classified.py) reads the
#: "**Known limitations**" bullets only, so none of these was classified until
#: this audit (ledger TST-027).
SETTLED_LIMITATIONS: Final[tuple[Settled, ...]] = (
    Settled(
        "ADR-0063 L1",
        "0063",
        "WS-12's construction budget (1,000 assets, CVaR over 2,520 scenarios, 60 s) is not met "
        "by the pure-Python method (10,265 s).",
        COMPLETED,
        "Met at M11 through the optional compute backend (20.1 CPU s), the core certifying the "
        "result; the pure-Python figure is LIM-010's.",
    ),
    Settled(
        "ADR-0065 L1",
        "0065",
        "A bond's coupon is discounted at its unadjusted date.",
        COMPLETED,
        "Built in v4.4.0 (W11, ADR-0080): BondQuote's payment convention and calendars; "
        "tests/unit/rates/test_overnight_compounding.py.",
    ),
    Settled(
        "ADR-0065 L2",
        "0065",
        "A quoted swap's floating forward is its accrual period's: no reset lag or index tenor "
        "in a quote.",
        COMPLETED,
        "Built in v4.4.0 (W29, ADR-0090): IndexConventions states the index's own deposit, and a "
        "ParSwapQuote is solved on its own terms; tests/unit/rates/test_par_swap_quotes.py.",
    ),
    Settled(
        "ADR-0065 L3",
        "0065",
        "A linker's deflation floor has no option value: pricing it needs an inflation "
        "volatility model.",
        COMPLETED,
        "Built in v4.4.0 (W29, ADR-0091): value_linker takes the IndexRatioModel the caller "
        "states, and assumes none; tests/unit/rates/test_deflation_floor.py.",
    ),
    Settled(
        "ADR-0065 L4",
        "0065",
        "A coupon pays at its period's end: no payment lag or payment calendar.",
        COMPLETED,
        "Built in v4.4.0 (W11, ADR-0080): LegSchedule.payment_lag; and (W29, ADR-0090) its "
        "payment_calendars, payment_convention and last_payment_lag.",
    ),
    Settled(
        "ADR-0066 L1",
        "0066",
        "A Heston fit's line search can fail from a start, and returns NOT_CONVERGED with the "
        "reason.",
        EXCLUDED,
        "A refusal, not a defect: the start and the difference step are the researcher's to "
        "state (AC-12); nothing returns a best effort.",
    ),
    Settled(
        "ADR-0066 L2",
        "0066",
        "No open-interest roll trigger: the roll triggers are calendar days, trading days and a "
        "volume crossover.",
        COMPLETED,
        "Built in v4.4.0 (W11): RollTrigger.OPEN_INTEREST_CROSSOVER on published OpenInterest "
        "figures; tests/unit/futures/test_open_interest_roll.py.",
    ),
    Settled(
        "ADR-0067 L1",
        "0067",
        "A financed FX deal: margining a pending leg is not built (narrowed by ADR-0077's lines).",
        COMPLETED,
        "Built in v4.4.0 (W23, ADR-0085): an account states an FxMarginAgreement with each dealer, "
        "and its forwards under it are owed, margined, called for and closed out by its terms; "
        "tests/integration/test_fx_margin_in_a_run.py. One that states none is as it was.",
    ),
    Settled(
        "ADR-0067 L2",
        "0067",
        "An NDF is in the book at nothing until it is fixed.",
        COMPLETED,
        "Built in v4.4.0 (W24, ADR-0084): an account that states a ForwardValuationPolicy values "
        "it at the forward curves the caller supplies; "
        "tests/integration/test_forward_valuation_in_a_run.py. One that states none is as it was.",
    ),
    Settled(
        "ADR-0070 L1",
        "0070",
        "No book is walked: a marketable order takes the best level's displayed size per event.",
        COMPLETED,
        "Built in v4.4.0 (W25, ADR-0086): a run may state a fill policy that walks "
        "(BookWalkFill), and an order then takes one displayed price after another; "
        "tests/integration/test_orders_walk_the_displayed_book.py. One that states none is as "
        "it was.",
    ),
    Settled(
        "ADR-0070 L2",
        "0070",
        "Queue models read the L2 aggregate: an L3 feed's per-order priority is not used.",
        COMPLETED,
        "Built in v4.4.0 (W26, ADR-0087): a run may state a queue model that keeps an order's "
        "place by the ids of an L3 feed's orders (MarketByOrderQueue); "
        "tests/regression/test_every_place_in_a_recorded_queue_is_exact.py. One that states none "
        "is as it was.",
    ),
    Settled(
        "ADR-0070 L3",
        "0070",
        "Float-second time.",
        COMPLETED,
        "Built in v4.4.0 (W31, ADR-0092): a caller may state an instant as an Instant, a whole "
        "count of nanoseconds, and a run keeps it as one; "
        "tests/integration/test_whole_nanosecond_runs.py. One given as a float stays one, and "
        "no identity over it moves.",
    ),
    Settled(
        "ADR-0070 L4",
        "0070",
        "No native pegged orders.",
        EXCLUDED,
        "Kept (LIM-018): GAP-52 closed at After M13 with pegs and trailing stops as strategy "
        "recipes held by tests (ADR-0070 section 9); a peg the venue re-prices is a venue's.",
    ),
    Settled(
        "ADR-0070 L5",
        "0070",
        "No venue's matching rules: each venue's matching engine is the host's or a pack's.",
        EXCLUDED,
        "A venue's matching engine is the venue's (plan WS-17 item 6); AlphaLab supplies the "
        "queue and depth models a researcher states.",
    ),
    Settled(
        "ADR-0071 L1",
        "0071",
        "The GitHub interface can still publish a draft release.",
        EXCLUDED,
        "D-W3: a repository setting outside the code; publication through any other path is "
        "detected after the fact.",
    ),
    Settled(
        "ADR-0071 L2",
        "0071",
        "The release environment and its reviewer are repository settings only the owner can "
        "create.",
        COMPLETED,
        "Created by the owner on 2026-12-19; it approved the publication of v4.3.0 the same day.",
    ),
    Settled(
        "ADR-0071 L3",
        "0071",
        "The owner's scratch-repository rehearsal is the owner's to run (D-W2).",
        EXCLUDED,
        "The owner's.",
    ),
    Settled(
        "ADR-0077 L1",
        "0077",
        "A line's leg settles from the cash at its value date; a shortfall is owed, not refused.",
        EXCLUDED,
        "Stated behaviour, not a gap: an obligation is recorded as every obligation is.",
    ),
)

#: What v4.4 found that no earlier record held: (id, what, disposition, workstream, note).
V44_FINDINGS: Final[tuple[tuple[str, str, str, str, str], ...]] = (
    (
        "REL-V43-1",
        "Release Validation (release.yml) never runs for a published release: Release Publish "
        "publishes with GITHUB_TOKEN, whose events start no workflow. Its checks were run by "
        "hand for v4.3.0 on 2026-12-19.",
        COMPLETED,
        "W13",
        "Fixed in v4.4.0 (W13, D-12): release.yml gains workflow_call and workflow_dispatch; "
        "Release Publish calls it on the tag it published.",
    ),
    (
        "TST-027",
        "The ADR reader classifies only the '**Known limitations**' bullets: the limitations "
        "the v4.3 ADRs record as settled at implementation (ADR-0063, 0065, 0066, 0067, 0070, "
        "0071, 0077) were classified by nothing.",
        COMPLETED,
        "W11",
        "Fixed in v4.4.0 (W11): the reader reads the heading form too, and all eighteen are "
        "classified by closed entries (FEA-010, FEA-011, LIM-010, LIM-016 to LIM-019, DAT-008).",
    ),
)


# --- reading the sources ----------------------------------------------------------


def _ledger() -> list[dict[str, Any]]:
    """The ledger's findings, read without a YAML dependency (the core has none)."""

    findings: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    pattern = re.compile(r"^    ([a-z_0-9]+): (.*)$")
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if line.startswith("  - id: "):
            current = {"id": _scalar(line[len("  - id: ") :])}
            findings.append(current)
            continue
        if current is None:
            continue
        match = pattern.match(line)
        if match:
            current[match.group(1)] = _scalar(match.group(2))
    return findings


def _scalar(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        decoded: str = json.loads(text)
        return decoded
    return text


def _inventory() -> list[tuple[str, str, str, str]]:
    """The historical inventory's rows: (section, item, status, evidence)."""

    rows = []
    section = ""
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        heading = re.match(r"^## (HIS-\d{3}) ", line)
        if heading:
            section = heading.group(1)
            continue
        if not section or not line.startswith("| ") or line.startswith("| Item") or "---" in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        if len(cells) >= 4:
            rows.append((section, cells[0], cells[1], cells[2]))
    return rows


def _adr_status(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"^## Status\s*\n(.*?)(?:\n## |\n# |\Z)", text, re.S | re.M)
    if not match:
        return ""
    return " ".join(match.group(1).split())


# --- the register -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Row:
    source: str
    identifier: str
    description: str
    target: str
    status: str
    evidence: str
    disposition: str
    workstream: str


_CITED = re.compile(r"((?:tests|benchmarks|examples)/[\w/.\-]+\.py)")


def _ledger_rows(programme: Mapping[str, Any]) -> tuple[list[Row], list[str]]:
    rows: list[Row] = []
    problems: list[str] = []
    recorded = {decision["id"] for decision in programme["decisions"]}
    for finding in _ledger():
        identifier = finding["id"]
        status = str(finding.get("implementation_status", ""))
        retired = _RETIRED_STATUS.fullmatch(status)
        cited = _CITED.findall(str(finding.get("test_status", "")))
        missing = [path for path in cited if not (ROOT / path).exists()]
        workstream = ""
        if identifier in V44_DISPOSITIONS:
            workstream, disposition, _ = V44_DISPOSITIONS[identifier]
        elif identifier in LEDGER_SUPERSEDED:
            disposition = SUPERSEDED
        elif status.startswith("implemented"):
            disposition = COMPLETED
            if missing:
                problems.append(f"{identifier} cites {', '.join(missing)}, which does not exist")
                disposition = VALIDATE
            elif not cited and identifier not in DOCUMENTATION_ONLY:
                problems.append(f"{identifier} is closed as implemented and cites no evidence")
                disposition = VALIDATE
        elif status.startswith("kept"):
            disposition = EXCLUDED
        elif retired is not None:
            disposition = RETIRED
        elif status.startswith("accepted as future work"):
            problems.append(f"{identifier} is future work this programme does not take up")
            disposition = V44
        else:
            problems.append(f"{identifier} has an unrecognised status {status!r}")
            disposition = VALIDATE
        # The ledger and this register agree on what the owner retired, and the
        # decision that did is one the programme records (D-17).
        if (retired is not None) != (disposition == RETIRED):
            problems.append(
                f"{identifier} is {disposition!r} here and {status!r} in the ledger: "
                "an obligation the owner retired says so in both"
            )
        elif retired is not None and retired.group(1) not in recorded:
            problems.append(
                f"{identifier} is closed by {retired.group(1)}, which the programme does not record"
            )
        evidence = "; ".join(cited) or DOCUMENTATION_ONLY.get(
            identifier, LEDGER_SUPERSEDED.get(identifier, str(finding.get("test_status", "")))
        )
        rows.append(
            Row(
                source="ledger",
                identifier=identifier,
                description=str(finding.get("finding", "")),
                target=str(finding.get("release", "")),
                status=status,
                evidence=evidence,
                disposition=disposition,
                workstream=workstream,
            )
        )
    known = {stream["id"] for stream in programme["workstreams"]}
    for identifier, (workstream, _, _) in V44_DISPOSITIONS.items():
        if workstream not in known:
            problems.append(f"{identifier}'s workstream {workstream} is not in the programme")
    return rows, problems


_INVENTORY_DISPOSITIONS: Final[Mapping[str, str]] = {
    "DELIVERED": COMPLETED,
    "FIXED-v4": COMPLETED,
    "BOUNDARY": EXCLUDED,
    "LIMITATION": EXCLUDED,
    "EXTERNAL": EXCLUDED,
    "REMOVED": SUPERSEDED,
    "EXPIRED": SUPERSEDED,
    "SUPERSEDED": SUPERSEDED,
    # The inventory's two FUTURE items are FUT-001, delivered in v4.1.
    "FUTURE": COMPLETED,
}


def _inventory_rows() -> tuple[list[Row], list[str]]:
    rows, problems = [], []
    for index, (section, item, status, evidence) in enumerate(_inventory(), start=1):
        disposition = _INVENTORY_DISPOSITIONS.get(status)
        if disposition is None:
            problems.append(f"{section} item {index} has an unrecognised status {status!r}")
            disposition = VALIDATE
        if status == "FUTURE" and "FUT-001" not in evidence:
            problems.append(f"{section} item {index} is FUTURE but not FUT-001")
        rows.append(
            Row("inventory", f"{section}.{index}", item, "", status, evidence, disposition, "")
        )
    return rows, problems


#: Gaps v4.3 closed as narrowed, whose remainder is a ledger entry.
_GAP_REMAINDERS: Final[Mapping[str, str]] = {
    "GAP-14": "FUT-054",
    "GAP-22": "DAT-008",
    "GAP-51": "FUT-055",
}


def _gap_rows() -> tuple[list[Row], list[str]]:
    rows, problems = [], []
    progress = json.loads(PROGRESS_V43.read_text(encoding="utf-8"))
    for gap in progress["gaps"]:
        identifier = gap["id"]
        if gap["status"] == "Closed":
            # A gap closed as narrowed follows its remainder: complete once v4.4
            # delivers the remainder (GAP-51's, FUT-055), closed by the owner's
            # decision when the owner retired it (GAP-14's, FUT-054), partial
            # while it is neither.
            remainder_id = _GAP_REMAINDERS.get(identifier)
            follows = V44_DISPOSITIONS.get(remainder_id or "", ("", PARTIAL, ""))[1]
            if remainder_id is None:
                disposition = COMPLETED
            else:
                disposition = follows if follows in (COMPLETED, RETIRED) else PARTIAL
        elif gap["status"] == "Discarded":
            disposition = SUPERSEDED
        else:
            problems.append(f"{identifier} is {gap['status']}, not closed or discarded")
            disposition = V44
        remainder = _GAP_REMAINDERS.get(identifier, "")
        rows.append(
            Row(
                source="v4.3 gap register",
                identifier=identifier,
                description=gap["problem"],
                target="v4.3.0",
                status=gap["status"],
                evidence=gap["status_note"][:300]
                + (f" Remainder: {remainder}." if remainder else ""),
                disposition=disposition,
                workstream="",
            )
        )
    return rows, problems


def _adr_disposition(status: str) -> str | None:
    """An ADR's disposition, read from its status; ``None`` when the status says none.

    Superseded, then the two states a record can hold without its decision
    being in force -- read before "accepted", which their statuses may mention:
    a **proposal** is open work its programme takes up, pending the owner's
    decision (ADR-0081, D-14); a proposal the owner **rejected** is deliberately
    excluded, its reasons in the record (ADR-0081, D-15). Neither is ever
    counted as completed. Then accepted.
    """

    lowered = status.lower()
    if "superseded" in lowered and "supersedes" not in lowered[: lowered.find("superseded")]:
        return SUPERSEDED
    opening = lowered.lstrip("*")
    if opening.startswith("proposed"):
        return V44
    if opening.startswith("rejected"):
        return EXCLUDED
    if "accepted" in lowered:
        return COMPLETED
    return None


def _adr_rows(programme: Mapping[str, Any]) -> tuple[list[Row], list[str]]:
    rows, problems = [], []
    obligations = {
        obligation: stream["id"]
        for stream in programme["workstreams"]
        for obligation in stream["obligations"]
    }
    for path in sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")):
        if path.name[:4] > LAST_ADR:
            break
        status = _adr_status(path)
        number = path.name[:4]
        if not status:
            problems.append(f"ADR-{number} states no status")
        found = _adr_disposition(status)
        if found is None:
            problems.append(
                f"ADR-{number}'s status is neither accepted, superseded, proposed nor rejected"
            )
            disposition = VALIDATE
        else:
            disposition = found
        title = path.stem[5:].replace("-", " ")
        rows.append(
            Row(
                "ADR",
                f"ADR-{number}",
                title,
                "",
                status[:160],
                path.name,
                disposition,
                obligations.get(f"ADR-{number}", ""),
            )
        )
    return rows, problems


def _settled_rows(programme: Mapping[str, Any]) -> tuple[list[Row], list[str]]:
    rows, problems = [], []
    obligations = {
        obligation: stream["id"]
        for stream in programme["workstreams"]
        for obligation in stream["obligations"]
    }
    for item in SETTLED_LIMITATIONS:
        adr = next(ADR_DIR.glob(f"{item.adr}-*.md"), None)
        if adr is None:
            problems.append(f"{item.key} names ADR-{item.adr}, which does not exist")
        workstream = obligations.get(item.key, "")
        if not workstream:
            problems.append(f"{item.key} is in no workstream")
        rows.append(
            Row(
                "ADR settled limitation",
                item.key,
                item.text,
                "v4.3.0",
                "stated in the ADR, classified by no ledger entry",
                item.note,
                item.disposition,
                workstream,
            )
        )
    return rows, problems


def _finding_rows(programme: Mapping[str, Any]) -> tuple[list[Row], list[str]]:
    known = {stream["id"] for stream in programme["workstreams"]}
    rows, problems = [], []
    for identifier, what, disposition, workstream, note in V44_FINDINGS:
        if workstream not in known:
            problems.append(f"{identifier}'s workstream {workstream} is not in the programme")
        rows.append(
            Row("v4.4 audit", identifier, what, "v4.4.0", "found", note, disposition, workstream)
        )
    return rows, problems


def build() -> tuple[list[Row], list[str]]:
    programme = json.loads(PROGRAMME.read_text(encoding="utf-8"))
    rows: list[Row] = []
    problems: list[str] = []
    for part in (
        _ledger_rows(programme),
        _inventory_rows(),
        _gap_rows(),
        _adr_rows(programme),
        _settled_rows(programme),
        _finding_rows(programme),
    ):
        rows.extend(part[0])
        problems.extend(part[1])
    seen = Counter((row.source, row.identifier) for row in rows)
    problems.extend(f"{key} appears {count} times" for key, count in seen.items() if count > 1)
    return rows, problems


# --- rendering --------------------------------------------------------------------


def _cell(text: str, limit: int = 220) -> str:
    text = " ".join(str(text).split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _table(rows: Iterable[Row]) -> list[str]:
    lines = [
        "| ID | What | Target | Status recorded | Evidence | Disposition | v4.4 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    row.identifier,
                    _cell(row.description),
                    _cell(row.target, 40),
                    _cell(row.status, 120),
                    _cell(row.evidence, 160),
                    row.disposition,
                    row.workstream,
                )
            )
            + " |"
        )
    return lines


SOURCES: Final[Sequence[tuple[str, str]]] = (
    ("v4.4 audit", "Found by the v4.4 audit"),
    ("ADR settled limitation", "The v4.3 ADRs' settled limitations"),
    ("ledger", "The completion ledger (v3.9 to v4.3)"),
    ("v4.3 gap register", "v4.3.0's gap register"),
    ("ADR", "Architecture decision records"),
    ("inventory", "The v4.0 historical inventory (v2.0 to v3.13)"),
)


def render(rows: Sequence[Row]) -> str:
    counts = Counter(row.disposition for row in rows)
    lines = [
        "# AlphaLab v4.4.0: the consolidated historical work register",
        "",
        "Generated by `docs/audit/scripts/historical_reconciliation_v44.py` from the records it",
        "reads; `tests/regression/test_historical_reconciliation_v44.py` fails when this file is",
        "stale or a disposition lacks its evidence. Do not edit it by hand.",
        "",
        "Every obligation AlphaLab recorded from v2.0 to v4.3 -- in the completion ledger, the",
        "v4.0 historical inventory of the v2.0 to v3.13 ADRs and CHANGELOG, v4.3.0's gap",
        "register, the ADRs and the v4.3 ADRs' settled limitations -- with the disposition the",
        "v4.4.0 brief asks for. A ledger entry closed as implemented is held to the test,",
        "benchmark or example it cites, each checked to exist; the suite the gate runs is the",
        "behavioural evidence. An item this programme takes up names its workstream in",
        "`docs/work/v4.4.0/programme.json`.",
        "",
        f"**{len(rows)} items.**",
        "",
        "| Disposition | Items |",
        "| --- | ---: |",
        *(f"| {disposition} | {counts.get(disposition, 0)} |" for disposition in DISPOSITIONS),
        "",
    ]
    for source, title in SOURCES:
        selected = [row for row in rows if row.source == source]
        by = Counter(row.disposition for row in selected)
        lines += [
            f"## {title}",
            "",
            f"{len(selected)} items: "
            + ", ".join(f"{d.split('. ', 1)[1].lower()} {by[d]}" for d in DISPOSITIONS if by[d])
            + ".",
            "",
            *_table(selected),
            "",
        ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail when stale or inconsistent")
    arguments = parser.parse_args(argv)
    rows, problems = build()
    text = render(rows)
    if arguments.check:
        if OUTPUT.read_text(encoding="utf-8") != text:
            problems.append(f"{OUTPUT.relative_to(ROOT)} is stale: regenerate it")
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    OUTPUT.write_text(text, encoding="utf-8")
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
