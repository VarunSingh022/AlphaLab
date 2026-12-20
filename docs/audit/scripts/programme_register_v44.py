"""Render and check the v4.4.0 programme register (W01).

Usage, from the repository root::

    python docs/audit/scripts/programme_register_v44.py           # render PROGRAMME.md
    python docs/audit/scripts/programme_register_v44.py --check   # fail when stale or inconsistent

``docs/work/v4.4.0/programme.json`` is the register the v4.4.0 brief asks for:
the baseline the programme starts from, the authority it works under and what
that forbids, each workstream with the obligations it carries and its
evidence, every technical decision with its problem, alternatives, rationale
and compatibility, the findings (defects and gaps) the programme found, the
compatibility and migration record, the benchmark history, the release
checklist and a dated continuation log. ``PROGRAMME.md`` is its rendering and
is never edited by hand.

The status vocabulary is the register's own ``statuses`` list. One status says
what a workstream's evidence alone would not: ``Closed by the owner's
decision`` -- the workstream ended on a recorded owner decision without its
proposal being adopted, its evidence kept. It is not complete work. Such a
workstream names the decision in ``closed_by``, which must be one the register
records, and no other workstream carries ``closed_by`` (D-15).

``--check`` -- which ``tests/regression/test_programme_register_v44.py`` runs --
fails when the rendering is stale, a status is outside the vocabulary, a
closed workstream names no recorded decision, a workstream or decision is
repeated or out of order, a decision omits what it must state, or the log is
empty or out of date order.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
REGISTER: Final = ROOT / "docs" / "work" / "v4.4.0" / "programme.json"
RENDERED: Final = REGISTER.with_name("PROGRAMME.md")

KEYS: Final = (
    "register_version",
    "programme",
    "objective",
    "baseline",
    "branch",
    "pull_request",
    "statuses",
    "authority",
    "workstreams",
    "decisions",
    "findings",
    "compatibility",
    "benchmarks",
    "release_checklist",
    "state",
    "log",
)
#: A workstream that ended on the owner's decision, its proposal not adopted (D-15).
CLOSED: Final = "Closed by the owner's decision"
DECISION_KEYS: Final = (
    "id",
    "date",
    "workstream",
    "title",
    "problem",
    "alternatives",
    "decision",
    "rationale",
    "compatibility",
    "record",
)
FINDING_KEYS: Final = (
    "id",
    "date",
    "workstream",
    "kind",
    "what",
    "cause",
    "fix",
    "tests",
    "status",
)
FINDING_STATUSES: Final = ("Open", "Fixed", "Kept with its reason")
STATE_KEYS: Final = ("updated", "remote_head", "hosted_ci", "next")


def load(path: Path = REGISTER) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        loaded: dict[str, Any] = json.load(handle)
    return loaded


def problems(register: Mapping[str, Any], rendered: str | None = None) -> list[str]:
    found: list[str] = []
    for key in KEYS:
        if key not in register:
            found.append(f"the register lacks {key!r}")
    if found:
        return found
    statuses = tuple(register["statuses"])
    streams = [stream["id"] for stream in register["workstreams"]]
    if streams != [f"W{number:02d}" for number in range(1, len(streams) + 1)]:
        found.append(f"the workstreams are not W01 to W{len(streams):02d} in order: {streams}")
    for stream in register["workstreams"]:
        if stream["status"] not in statuses:
            found.append(f"{stream['id']}'s status {stream['status']!r} is outside the vocabulary")
    known = set(streams)
    decisions = [decision.get("id") for decision in register["decisions"]]
    for stream in register["workstreams"]:
        closed_by = stream.get("closed_by")
        if stream["status"] == CLOSED and closed_by not in decisions:
            found.append(f"{stream['id']} is closed but its closed_by names no recorded decision")
        elif stream["status"] != CLOSED and closed_by is not None:
            found.append(f"{stream['id']} names a closed_by decision but is not closed")
    if decisions != [f"D-{number:02d}" for number in range(1, len(decisions) + 1)]:
        found.append(f"the technical decisions are not D-01 onwards in order: {decisions}")
    for decision in register["decisions"]:
        for key in DECISION_KEYS:
            if not decision.get(key):
                found.append(f"{decision.get('id')} does not state its {key}")
        if decision.get("workstream") not in known:
            found.append(f"{decision.get('id')} names an unknown workstream")
    findings = [finding.get("id") for finding in register["findings"]]
    if len(set(findings)) != len(findings):
        found.append("a finding is repeated")
    for finding in register["findings"]:
        for key in FINDING_KEYS:
            if not finding.get(key):
                found.append(f"finding {finding.get('id')} does not state its {key}")
        if finding.get("workstream") not in known:
            found.append(f"finding {finding.get('id')} names an unknown workstream")
        if finding.get("status") not in FINDING_STATUSES:
            found.append(f"finding {finding.get('id')}'s status is outside the vocabulary")
    for item in register["release_checklist"]:
        if item["status"] not in statuses:
            found.append(f"checklist item {item['item']!r} has a status outside the vocabulary")
    state = register["state"]
    for key in STATE_KEYS:
        if key not in state:
            found.append(f"the current-state record lacks {key!r}")
    if not register["authority"].get("forbidden"):
        found.append("the authority does not state what it forbids")
    log = register["log"]
    if not log:
        found.append("the continuation log is empty")
    dates = [entry["date"] for entry in log]
    if dates != sorted(dates):
        found.append("the continuation log is not in date order")
    if rendered is not None and rendered != render(register):
        found.append(f"{RENDERED.relative_to(ROOT)} is stale: render it again")
    return found


def _cell(value: Any) -> str:
    if isinstance(value, list | tuple):
        value = "; ".join(str(item) for item in value)
    return " ".join(str(value).split()).replace("|", "\\|")


def _row(*values: Any) -> str:
    return "| " + " | ".join(_cell(value) for value in values) + " |"


def render(register: Mapping[str, Any]) -> str:
    baseline = register["baseline"]
    authority = register["authority"]
    state = register["state"]
    lines = [
        f"# {register['programme']}",
        "",
        "Rendered by `docs/audit/scripts/programme_register_v44.py` from `programme.json` beside",
        "it; never edited by hand.",
        "",
        register["objective"],
        "",
        "## Baseline",
        "",
        "| What | Value |",
        "| --- | --- |",
        *(_row(key.replace("_", " "), value) for key, value in baseline.items()),
        "",
        f"**Branch:** {register['branch']}. **Pull request:** {register['pull_request']}.",
        "",
        "## Authority",
        "",
        f"Granted {authority['granted']}. {authority['summary']}",
        "",
        "**Binding:**",
        "",
        *(f"- {item}" for item in authority["binding"]),
        "",
        "**Reserved to the owner, and forbidden here:**",
        "",
        *(f"- {item}" for item in authority["forbidden"]),
        "",
        "## Current state",
        "",
        f"Updated {state['updated']}. Remote head: {state['remote_head']}. Next: {state['next']}",
        "",
    ]
    if state["hosted_ci"]:
        lines += [
            "| Commit | Workflow | Run | Result |",
            "| --- | --- | --- | --- |",
            *(
                _row(run["sha"], run["workflow"], run["run"], run["result"])
                for run in state["hosted_ci"]
            ),
            "",
        ]
    lines += [
        "## Workstreams",
        "",
        "| ID | Workstream | Obligations | Status | Evidence |",
        "| --- | --- | --- | --- | --- |",
        *(
            _row(
                s["id"],
                s["title"],
                s["obligations"],
                f"{s['status']} ({s['closed_by']})" if "closed_by" in s else s["status"],
                s["evidence"],
            )
            for s in register["workstreams"]
        ),
        "",
        "## Technical decisions",
        "",
    ]
    if not register["decisions"]:
        lines += ["None yet.", ""]
    for decision in register["decisions"]:
        lines += [
            f"### {decision['id']}: {decision['title']}",
            "",
            f"*{decision['date']}, {decision['workstream']}.*",
            "",
            *(
                f"**{key.capitalize()}.** {_cell(decision[key])}" + "\n"
                for key in ("problem", "alternatives", "decision", "rationale", "compatibility")
            ),
            f"**Record.** {_cell(decision['record'])}",
            "",
        ]
    lines += ["## Findings: defects and gaps found by v4.4", ""]
    if register["findings"]:
        lines += [
            "| ID | Date | Workstream | Kind | What | Cause | Fix | Tests | Status |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            *(_row(*(finding[key] for key in FINDING_KEYS)) for finding in register["findings"]),
            "",
        ]
    else:
        lines += ["None yet.", ""]
    lines += ["## Compatibility and migration", ""]
    if register["compatibility"]:
        lines += [
            "| Change | Kind | What it moves | Migration |",
            "| --- | --- | --- | --- |",
            *(
                _row(entry["change"], entry["kind"], entry["moves"], entry["migration"])
                for entry in register["compatibility"]
            ),
            "",
        ]
    else:
        lines += ["None yet.", ""]
    lines += ["## Benchmark history", ""]
    if register["benchmarks"]:
        lines += [
            "| Date | Commit | Where | What | Result |",
            "| --- | --- | --- | --- | --- |",
            *(
                _row(entry["date"], entry["commit"], entry["where"], entry["what"], entry["result"])
                for entry in register["benchmarks"]
            ),
            "",
        ]
    else:
        lines += ["None yet.", ""]
    lines += [
        "## Release-readiness checklist",
        "",
        "| Item | Status |",
        "| --- | --- |",
        *(_row(item["item"], item["status"]) for item in register["release_checklist"]),
        "",
        "## Continuation log",
        "",
        *(f"- **{entry['date']}.** {_cell(entry['entry'])}" for entry in register["log"]),
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail when stale or inconsistent")
    arguments = parser.parse_args(argv)
    register = load()
    if arguments.check:
        found = problems(register, RENDERED.read_text(encoding="utf-8"))
        for problem in found:
            print(problem, file=sys.stderr)
        return 1 if found else 0
    found = problems(register)
    for problem in found:
        print(problem, file=sys.stderr)
    RENDERED.write_text(render(register), encoding="utf-8")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
