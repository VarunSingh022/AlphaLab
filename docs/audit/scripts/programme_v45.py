"""Render and check the v4.5.0 programme's records.

Usage, from the repository root::

    python docs/audit/scripts/programme_v45.py           # render every document
    python docs/audit/scripts/programme_v45.py --check   # fail when stale or inconsistent

Each record is a JSON file in ``docs/work/v4.5.0/`` and a Markdown document rendered from
it beside it, never edited by hand:

* ``programme.json`` -- the baseline, the authority, the three phases, risks, decisions,
  validation tied to exact commits, and the log;
* ``findings.json`` -- what the archaeology and the strategy experiments found, one entry a
  finding: what was expected, what happened, how to see it, and what became of it;
* ``capabilities.json`` -- what a researcher anywhere may need and how the engine stands on
  it, in the brief's eight words;
* ``conventions.json`` -- each market convention read from its publisher, with the source,
  the date it was read and what it is used for;
* ``strategies.json`` -- the thirty-five experiments and the five iterations of each;
* ``future.json`` -- capabilities a later version would need an architecture for;
* ``documentation.json`` -- each statement a document made and the engine did not bear out.

``--check``, which ``tests/regression/test_programme_v45.py`` runs, refuses a record whose
claims cannot be followed: a status outside its vocabulary, a finding called fixed that
cites no test, a test that does not exist, a capability called verified without evidence, a
strategy called complete with fewer than five iterations run, or a document that is not
what its record renders to.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
HOME: Final = ROOT / "docs" / "work" / "v4.5.0"

type Record = Mapping[str, Any]

#: What a finding is. The brief's six words.
KINDS: Final = (
    "bug",
    "missing functionality",
    "architectural limitation",
    "data dependency",
    "documentation issue",
    "future capability",
)
SEVERITIES: Final = ("critical", "major", "moderate", "minor")
#: What became of a finding. Only ``Future`` leaves it, and it names the entry that says why.
FINDING_STATUSES: Final = ("Open", "Fixed", "Kept with its reason", "Future")
FINDING_KEYS: Final = (
    "id",
    "phase",
    "title",
    "where",
    "responsibility",
    "expected",
    "observed",
    "reproduction",
    "impact",
    "affects",
    "kind",
    "severity",
    "solution",
    "regression",
    "status",
)

#: How the engine stands on a capability: the brief's eight, in its order.
CAPABILITY_STATUSES: Final = (
    "Implemented and verified",
    "Implemented, insufficiently tested",
    "Partially implemented",
    "Missing",
    "External data or configuration",
    "External provider or venue",
    "Intentionally excluded",
    "Future architecture",
)
CAPABILITY_KEYS: Final = ("id", "area", "capability", "was", "status", "evidence", "notes")

CONVENTION_KEYS: Final = (
    "id",
    "market",
    "convention",
    "publisher",
    "source",
    "document_date",
    "read_on",
    "assumption",
    "used_for",
)

FUTURE_KEYS: Final = (
    "id",
    "title",
    "what",
    "why_a_researcher_needs_it",
    "why_the_engine_cannot",
    "what_it_would_take",
    "core_or_external",
    "risks",
    "why_not_now",
)

DOCUMENTATION_KEYS: Final = ("id", "document", "said", "true", "correction", "status")
DOCUMENTATION_STATUSES: Final = ("Open", "Corrected", "Kept as history")

#: Each a separate thing a strategy may be said to be, so none is read as another.
STRATEGY_KEYS: Final = (
    "id",
    "title",
    "hypothesis",
    "rationale",
    "markets",
    "instruments",
    "data",
    "conventions",
    "modules",
    "construction",
    "execution",
    "risk_and_accounting",
    "proposed_on",
    "implementation",
    "workflows",
    "iterations",
    "limitations",
)
ITERATION_KEYS: Final = (
    "number",
    "title",
    "why",
    "changed",
    "ran",
    "results",
    "tests",
    "found",
    "remains",
)
TOGETHER_KEYS: Final = (
    "title",
    "strategies",
    "shares",
    "question",
    "data",
    "modules",
    "ran",
    "results",
    "tests",
    "limitations",
)
ITERATION_TITLES: Final = (
    "Initial formulation",
    "Research correctness",
    "Instrument and portfolio realism",
    "Execution and risk realism",
    "Robustness",
)
#: Whether an iteration's experiment ran, and ended as its tests say.
RAN: Final = ("Not run", "Executed", "Executed, and failed")
STRATEGIES: Final = 35

DECISION_KEYS: Final = (
    "id",
    "date",
    "title",
    "problem",
    "alternatives",
    "decision",
    "rationale",
    "compatibility",
)
PHASE_STATUSES: Final = ("Not started", "In progress", "Complete")
PROGRAMME_KEYS: Final = (
    "programme",
    "objective",
    "baseline",
    "branch",
    "authority",
    "boundary",
    "phases",
    "risks",
    "decisions",
    "validation",
    "state",
    "log",
)


def load(name: str, home: Path = HOME) -> dict[str, Any]:
    """The record ``name`` holds, or an empty one where it is not written yet."""

    path = home / f"{name}.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        loaded: dict[str, Any] = json.load(handle)
    return loaded


# --- what a citation must point at ----------------------------------------------------


@cache
def _functions(path: Path) -> frozenset[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return frozenset(node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef))


def uncited(citations: Iterable[str]) -> list[str]:
    """Each of ``citations`` that points at nothing: a file, or a test, that is not there."""

    missing = []
    for cited in citations:
        path, _, name = cited.partition("::")
        target = ROOT / path
        if not target.exists() or (name and name.split("[")[0] not in _functions(target)):
            missing.append(cited)
    return missing


def _lacking(entry: Record, keys: Sequence[str], named: str) -> list[str]:
    return [f"{named} does not state its {key}" for key in keys if entry.get(key) in (None, "")]


def _numbered(ids: Sequence[str], pattern: Callable[[int], str], what: str) -> list[str]:
    expected = [pattern(number) for number in range(1, len(ids) + 1)]
    return [] if list(ids) == expected else [f"{what} are not numbered in order: {ids}"]


# --- the checks -----------------------------------------------------------------------


def finding_problems(record: Record, future: Iterable[str]) -> list[str]:
    found: list[str] = []
    findings = record.get("findings", ())
    found += _numbered([f.get("id", "") for f in findings], "V45-F{:02d}".format, "findings")
    known = set(future)
    for each in findings:
        named = str(each.get("id"))
        found += _lacking(each, FINDING_KEYS, named)
        for key, words in (
            ("kind", KINDS),
            ("severity", SEVERITIES),
            ("status", FINDING_STATUSES),
        ):
            if each.get(key) not in words:
                found.append(f"{named}'s {key} {each.get(key)!r} is outside the vocabulary")
        tests = each.get("tests", ())
        if each.get("status") == "Fixed" and not tests:
            found.append(f"{named} is called fixed and cites no test")
        if each.get("status") == "Kept with its reason" and not each.get("reason"):
            found.append(f"{named} is kept and gives no reason")
        if each.get("status") == "Future" and each.get("future") not in known:
            found.append(f"{named} is left for later and names no entry of the future register")
        found += [f"{named} cites {cited}, which does not exist" for cited in uncited(tests)]
    return found


def capability_problems(record: Record, findings: Iterable[str]) -> list[str]:
    found: list[str] = []
    entries = record.get("capabilities", ())
    found += _numbered([c.get("id", "") for c in entries], "C{:03d}".format, "capabilities")
    known = set(findings)
    for each in entries:
        named = str(each.get("id"))
        found += _lacking(each, [k for k in CAPABILITY_KEYS if k != "evidence"], named)
        for key in ("was", "status"):
            if each.get(key) not in CAPABILITY_STATUSES:
                found.append(f"{named}'s {key} {each.get(key)!r} is outside the vocabulary")
        evidence = each.get("evidence", ())
        if each.get("status") == CAPABILITY_STATUSES[0] and not evidence:
            found.append(f"{named} is called verified and names no evidence")
        found += [f"{named} cites {cited}, which does not exist" for cited in uncited(evidence)]
        for finding in each.get("findings", ()):
            if finding not in known:
                found.append(f"{named} names {finding}, which is no finding")
    return found


def strategy_problems(
    record: Record, findings: Iterable[str], *, complete: bool = True
) -> list[str]:
    """What is wrong with the register. Until its phase is ``complete`` it may hold fewer."""

    found: list[str] = []
    entries = record.get("strategies", ())
    found += _numbered([s.get("id", "") for s in entries], "S45-{:02d}".format, "strategies")
    if len(entries) > STRATEGIES or (entries and complete and len(entries) != STRATEGIES):
        found.append(f"the register holds {len(entries)} strategies and not {STRATEGIES}")
    known = set(findings)
    for each in entries:
        named = str(each.get("id"))
        found += _lacking(
            each, [k for k in STRATEGY_KEYS if k not in ("workflows", "implementation")], named
        )
        implementation = each.get("implementation", "")
        if implementation:
            found += [f"{named}'s {cited} does not exist" for cited in uncited([implementation])]
        iterations = each.get("iterations", ())
        if [i.get("number") for i in iterations] != list(range(1, len(iterations) + 1)):
            found.append(f"{named}'s iterations are not numbered in order")
        if len(iterations) > len(ITERATION_TITLES):
            found.append(f"{named} records {len(iterations)} iterations")
        for step in iterations:
            at = f"{named} iteration {step.get('number')}"
            found += _lacking(step, [k for k in ITERATION_KEYS if k not in ("found",)], at)
            if step.get("ran") not in RAN:
                found.append(f"{at} ran as {step.get('ran')!r}, outside the vocabulary")
            if step.get("ran") != RAN[0]:
                if not implementation:
                    found.append(f"{at} is said to have run and {named} has no implementation")
                if not step.get("tests") or not step.get("results"):
                    found.append(f"{at} is said to have run and shows no test or no result")
            found += [f"{at} cites {c}, which does not exist" for c in uncited(step["tests"])]
            for finding in step.get("found", ()):
                if finding not in known:
                    found.append(f"{at} names {finding}, which is no finding")
        for workflow, cited in each.get("workflows", {}).items():
            missing = uncited(cited)
            found += [f"{named}'s {workflow} cites {c}, which does not exist" for c in missing]
    shared = record.get("together", ())
    found += _numbered([s.get("id", "") for s in shared], "T45-{:02d}".format, "scenarios")
    for each in shared:
        named = str(each.get("id"))
        found += _lacking(each, TOGETHER_KEYS, named)
        found += [f"{named} cites {c}, which does not exist" for c in uncited(each["tests"])]
        for finding in each.get("found", ()):
            if finding not in known:
                found.append(f"{named} names {finding}, which is no finding")
    return found


def programme_problems(record: Record) -> list[str]:
    found = _lacking(record, PROGRAMME_KEYS, "the programme")
    if found:
        return found
    for phase in record["phases"]:
        if phase.get("status") not in PHASE_STATUSES:
            found.append(f"{phase.get('id')}'s status is outside the vocabulary")
    found += _numbered([d["id"] for d in record["decisions"]], "D45-{:02d}".format, "decisions")
    for decision in record["decisions"]:
        found += _lacking(decision, DECISION_KEYS, str(decision.get("id")))
    for run in record["validation"]:
        found += _lacking(run, ("commit", "what", "where", "result"), "a validation")
    dates = [entry["date"] for entry in record["log"]]
    if not dates or dates != sorted(dates):
        found.append("the log is empty or out of date order")
    return found


def _listed_problems(entries: Sequence[Record], keys: Sequence[str], what: str) -> list[str]:
    found = []
    ids = [entry.get("id") for entry in entries]
    if len(set(ids)) != len(ids):
        found.append(f"one of the {what} is repeated")
    for entry in entries:
        found += _lacking(entry, keys, f"{what} {entry.get('id')}")
    return found


def documentation_problems(record: Record) -> list[str]:
    entries = record.get("corrections", ())
    found = _listed_problems(entries, DOCUMENTATION_KEYS, "documentation entry")
    for entry in entries:
        if entry.get("status") not in DOCUMENTATION_STATUSES:
            found.append(f"{entry.get('id')}'s status is outside the vocabulary")
        if not (ROOT / str(entry.get("document", "")).split("#")[0]).exists():
            found.append(f"{entry.get('id')} is about {entry.get('document')}, which is not there")
    return found


# --- the documents --------------------------------------------------------------------


def _cell(value: object) -> str:
    if isinstance(value, Mapping):
        value = "; ".join(f"{key}: {held}" for key, held in value.items())
    elif isinstance(value, list | tuple):
        value = ", ".join(str(each) for each in value)
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(head: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = [f"| {' | '.join(head)} |", f"|{' --- |' * len(head)}"]
    lines += [f"| {' | '.join(_cell(cell) for cell in row)} |" for row in rows]
    return [*lines, ""]


def _front(title: str, name: str, said: str) -> list[str]:
    return [
        f"# {title}",
        "",
        f"Rendered by `docs/audit/scripts/programme_v45.py` from `{name}.json` beside it; never",
        "edited by hand.",
        "",
        said,
        "",
    ]


def _counted(entries: Iterable[Record], key: str, words: Sequence[str]) -> list[str]:
    counts = Counter(entry[key] for entry in entries)
    return _table((key.capitalize(), "How many"), [(w, counts[w]) for w in words if counts[w]])


def render_programme(record: Record) -> str:
    out = _front(f"AlphaLab v4.5.0 -- {record['programme']}", "programme", record["objective"])
    out += ["## Baseline", "", *_table(("What", "Value"), record["baseline"].items())]
    out += [f"**Branch:** {record['branch']}", ""]
    out += ["## Authority", "", record["authority"], "", "**The boundary.**", ""]
    out += [f"- {line}" for line in record["boundary"]] + [""]
    out += ["## Phases", ""]
    for phase in record["phases"]:
        out += [f"### {phase['id']}: {phase['title']} -- {phase['status']}", ""]
        out += [phase["objective"], "", "**Deliverables**", ""]
        out += [f"- {line}" for line in phase["deliverables"]]
        out += ["", "**Evidence it needs**", ""]
        out += [f"- {line}" for line in phase["evidence"]] + [""]
    out += ["## Risks", ""]
    out += _table(
        ("Risk", "What it would cost", "What is done about it"),
        [(r["risk"], r["cost"], r["response"]) for r in record["risks"]],
    )
    out += ["## Decisions", ""]
    for decision in record["decisions"]:
        out += [f"### {decision['id']}: {decision['title']}", "", f"*{decision['date']}*", ""]
        for key in ("problem", "alternatives", "decision", "rationale", "compatibility"):
            out += [f"**{key.capitalize()}.** {decision[key]}", ""]
    out += ["## Validation", "", "Each result is of the commit it names and of no other.", ""]
    out += _table(
        ("Commit", "What ran", "Where", "Result"),
        [(v["commit"], v["what"], v["where"], v["result"]) for v in record["validation"]],
    )
    out += ["## Where it stands", "", record["state"], "", "## Log", ""]
    for entry in record["log"]:
        out += [f"**{entry['date']}.** {entry['entry']}", ""]
    return "\n".join(out).rstrip() + "\n"


def render_findings(record: Record) -> str:
    entries = record["findings"]
    out = _front(
        "What v4.5.0 found",
        "findings",
        "What the archaeology (phase 1), the strategy experiments (phase 2) and the hardening\n"
        "(phase 3) found: what was expected, what happened, how to see it, what it costs a\n"
        "researcher, and what became of it.",
    )
    out += _counted(entries, "status", FINDING_STATUSES)
    out += _counted(entries, "kind", KINDS)
    out += _counted(entries, "severity", SEVERITIES)
    out += ["## All of them", ""]
    out += _table(
        ("Finding", "Kind", "Severity", "Phase", "Status"),
        [
            (f"{f['id']} {f['title']}", f["kind"], f["severity"], f["phase"], f["status"])
            for f in entries
        ],
    )
    for each in entries:
        out += [f"## {each['id']}: {each['title']}", ""]
        out += [
            f"*{each['kind']}, {each['severity']}; phase {each['phase']}; **{each['status']}***",
            "",
        ]
        for label, key in (
            ("Where", "where"),
            ("What it is for", "responsibility"),
            ("Expected", "expected"),
            ("Observed", "observed"),
            ("To see it", "reproduction"),
            ("What it costs", "impact"),
            ("Who meets it", "affects"),
            ("Solution", "solution"),
            ("What must hold", "regression"),
            ("What was done", "done"),
            ("Why it is kept", "reason"),
            ("Left for", "future"),
        ):
            if each.get(key):
                out += [f"- **{label}.** {_cell(each[key])}"]
        if each.get("tests"):
            out += ["- **Held by.** " + ", ".join(f"`{cited}`" for cited in each["tests"])]
        out += [""]
    return "\n".join(out).rstrip() + "\n"


def render_capabilities(record: Record) -> str:
    entries = record["capabilities"]
    out = _front(
        "What the engine can do for a researcher anywhere",
        "capabilities",
        record["introduction"],
    )
    out += _counted(entries, "status", CAPABILITY_STATUSES)
    for area in dict.fromkeys(entry["area"] for entry in entries):
        out += [f"## {area}", ""]
        out += _table(
            ("", "Capability", "When phase 1 ended", "Now", "Evidence", "Notes"),
            [
                (
                    c["id"],
                    c["capability"],
                    c["was"],
                    c["status"],
                    ", ".join(f"`{cited}`" for cited in c.get("evidence", ())) or "--",
                    c["notes"] + (f" ({', '.join(c['findings'])})" if c.get("findings") else ""),
                )
                for c in entries
                if c["area"] == area
            ],
        )
    return "\n".join(out).rstrip() + "\n"


def render_conventions(record: Record) -> str:
    out = _front(
        "Market conventions, each from its publisher", "conventions", record["introduction"]
    )
    for market in dict.fromkeys(entry["market"] for entry in record["conventions"]):
        out += [f"## {market}", ""]
        out += _table(
            ("", "Convention", "Publisher and source", "Dated", "Read", "Assumed", "Used for"),
            [
                (
                    c["id"],
                    c["convention"],
                    f"{c['publisher']}: <{c['source']}>",
                    c["document_date"],
                    c["read_on"],
                    c["assumption"],
                    c["used_for"],
                )
                for c in record["conventions"]
                if c["market"] == market
            ],
        )
    return "\n".join(out).rstrip() + "\n"


def render_future(record: Record) -> str:
    out = _front("What a later version would need", "future", record["introduction"])
    for each in record["capabilities"]:
        out += [f"## {each['id']}: {each['title']}", ""]
        for label, key in (
            ("What it is", "what"),
            ("Why a researcher needs it", "why_a_researcher_needs_it"),
            ("Why the engine cannot do it now", "why_the_engine_cannot"),
            ("What it would take", "what_it_would_take"),
            ("Core or external", "core_or_external"),
            ("Risks and dependencies", "risks"),
            ("Why not in v4.5", "why_not_now"),
        ):
            out += [f"- **{label}.** {each[key]}"]
        out += [""]
    return "\n".join(out).rstrip() + "\n"


def render_strategies(record: Record) -> str:
    entries = record["strategies"]
    steps = [step for each in entries for step in each["iterations"]]
    out = _front("Thirty-five strategy experiments", "strategies", record["introduction"])
    complete = [e for e in entries if len(e["iterations"]) == len(ITERATION_TITLES)]
    done = [e for e in complete if all(s["ran"] == RAN[1] for s in e["iterations"])]
    out += _table(
        ("What is counted", "How many"),
        [
            ("Strategies proposed", len(entries)),
            ("Strategies implemented", sum(bool(e.get("implementation")) for e in entries)),
            ("Iterations recorded", len(steps)),
            ("Iterations whose experiment ran", sum(s["ran"] != RAN[0] for s in steps)),
            ("Strategies with all five iterations executed", len(done)),
            (
                "Strategies validated through more than a backtest",
                sum(len(e.get("workflows", {})) > 1 for e in entries),
            ),
            ("Strategies with limitations stated", sum(bool(e["limitations"]) for e in entries)),
            ("Scenarios of several in one account", len(record.get("together", ()))),
        ],
    )
    for each in entries:
        out += [f"## {each['id']}: {each['title']}", ""]
        for label, key in (
            ("Hypothesis", "hypothesis"),
            ("Why it might hold", "rationale"),
            ("Markets", "markets"),
            ("Instruments", "instruments"),
            ("Data", "data"),
            ("Conventions", "conventions"),
            ("What of AlphaLab it uses", "modules"),
            ("Construction", "construction"),
            ("Execution", "execution"),
            ("Risk and accounting", "risk_and_accounting"),
            ("Proposed", "proposed_on"),
        ):
            out += [f"- **{label}.** {_cell(each[key])}"]
        out += [f"- **Implementation.** `{each['implementation']}`"]
        for workflow, cited in each.get("workflows", {}).items():
            out += [f"- **Validated through {workflow}.** " + ", ".join(f"`{c}`" for c in cited)]
        out += [f"- **What remains.** {_cell(each['limitations'])}", ""]
        out += _table(
            ("Iteration", "Why", "What changed", "Ran", "Results", "Held by", "Found", "Remains"),
            [
                (
                    f"{s['number']}. {s['title']}",
                    s["why"],
                    s["changed"],
                    s["ran"],
                    s["results"],
                    ", ".join(f"`{c}`" for c in s["tests"]),
                    s.get("found", ()) or "nothing",
                    s["remains"],
                )
                for s in each["iterations"]
            ],
        )
    if record.get("together"):
        out += [
            "## Several in one account, and one all the way",
            "",
            "What none of the thirty-five asks by itself: strategies of different kinds in "
            "one account, and one thing that touches all of them at once. Beside these, "
            "`tests/integration/test_strategies_together_at_random.py` draws strategies, "
            "instruments and events at random, and holds every account it draws to arithmetic "
            "that is true of any. It found V45-F89 and V45-F90. The last is of one strategy and "
            "not of several: what the thirty-five do not ask either is whether an idea gets from "
            "a notebook to a venue, through every package between.",
            "",
        ]
    for each in record.get("together", ()):
        out += [f"### {each['id']}: {each['title']}", ""]
        for label, key in (
            ("The strategies", "strategies"),
            ("What they share", "shares"),
            ("What was asked", "question"),
            ("Data", "data"),
            ("What of AlphaLab it uses", "modules"),
            ("Results", "results"),
            ("Found", "found"),
            ("What remains", "limitations"),
        ):
            out += [f"- **{label}.** {_cell(each[key]) if each[key] else 'Nothing.'}"]
        out += ["- **Held by.** " + ", ".join(f"`{c}`" for c in each["tests"]), ""]
    return "\n".join(out).rstrip() + "\n"


def render_documentation(record: Record) -> str:
    out = _front(
        "What the documents said and the engine did not", "documentation", record["introduction"]
    )
    out += _counted(record["corrections"], "status", DOCUMENTATION_STATUSES)
    out += _table(
        ("", "Document", "It said", "What is true", "Correction", "Status"),
        [
            (c["id"], c["document"], c["said"], c["true"], c["correction"], c["status"])
            for c in record["corrections"]
        ],
    )
    return "\n".join(out).rstrip() + "\n"


#: The completion report, written by hand but for what it says of each experiment.
REPORT: Final = "REPORT.md"
#: Where that part begins and ends in it.
WRITTEN_HERE: Final = (
    "<!-- From strategies.json and findings.json, by docs/audit/scripts/programme_v45.py. -->",
    "<!-- End of what that script writes. -->",
)


def _shown(results: Mapping[str, Any], most: int = 3) -> str:
    """The first of an iteration's results, each by its name."""

    told = [f"{name}: {_cell(value)}" for name, value in list(results.items())[:most]]
    more = len(results) - len(told)
    return "; ".join(told) + (f"; and {more} more" if more > 0 else "")


def render_experiments(strategies: Record, findings: Record) -> str:
    """Each experiment in short: what was asked, done and seen, and what it found."""

    titles = {each["id"]: each["title"] for each in findings["findings"]}
    out: list[str] = []
    for each in strategies["strategies"]:
        found = [name for step in each["iterations"] for name in step.get("found", ())]
        ways = ", ".join(each.get("workflows", {}))
        out += [
            f"#### {each['id']}: {each['title']}",
            "",
            f"- **Hypothesis.** {_cell(each['hypothesis'])}",
            f"- **Market and instruments.** {_cell(each['markets'])}. {_cell(each['instruments'])}",
            f"- **Exercised.** {_cell(each['modules'])}. Validated through: {ways}.",
        ]
        out += [
            f"- **{step['number']}. {step['title']}** ({step['ran'].lower()}). "
            f"{_cell(step['changed'])} *{_shown(step['results'])}.*"
            for step in each["iterations"]
        ]
        told = "; ".join(f"{name}, {titles[name][0].lower()}{titles[name][1:]}"
                         for name in dict.fromkeys(found))  # fmt: skip
        out += [
            f"- **Faults it showed, each corrected.** {told or 'None'}.",
            f"- **What remains.** {_cell(each['limitations'])}",
            "",
        ]
    return "\n".join(out).rstrip()


def report_with(text: str, experiments: str) -> str:
    """The report with what the records say of the experiments in its place."""

    begins, ends = WRITTEN_HERE
    first, last = text.index(begins) + len(begins), text.index(ends)
    return f"{text[:first]}\n\n{experiments}\n\n{text[last:]}"


#: Each record, the document it renders to, and how.
DOCUMENTS: Final[Mapping[str, tuple[str, Callable[[Record], str]]]] = {
    "programme": ("PROGRAMME.md", render_programme),
    "findings": ("FINDINGS.md", render_findings),
    "capabilities": ("CAPABILITY_MATRIX.md", render_capabilities),
    "conventions": ("MARKET_CONVENTIONS.md", render_conventions),
    "strategies": ("STRATEGIES.md", render_strategies),
    "future": ("FUTURE_CAPABILITIES.md", render_future),
    "documentation": ("DOCUMENTATION_AUDIT.md", render_documentation),
}


def problems(home: Path = HOME) -> list[str]:
    """Everything the records say that cannot be followed, and every stale document."""

    held = {name: load(name, home) for name in DOCUMENTS}
    findings = [f.get("id", "") for f in held["findings"].get("findings", ())]
    future = [c.get("id", "") for c in held["future"].get("capabilities", ())]
    found = programme_problems(held["programme"])
    found += finding_problems(held["findings"], future)
    found += capability_problems(held["capabilities"], findings)
    done = {phase.get("id"): phase.get("status") for phase in held["programme"].get("phases", ())}
    found += strategy_problems(
        held["strategies"], findings, complete=done.get("Phase 2") == PHASE_STATUSES[-1]
    )
    found += _listed_problems(
        held["conventions"].get("conventions", ()), CONVENTION_KEYS, "conventions"
    )
    found += _listed_problems(
        held["future"].get("capabilities", ()), FUTURE_KEYS, "future capabilities"
    )
    found += documentation_problems(held["documentation"])
    if found:
        return found
    for name, (document, render) in DOCUMENTS.items():
        path = home / document
        if held[name] and (
            not path.exists() or path.read_text(encoding="utf-8") != render(held[name])
        ):
            found.append(f"{document} is not what {name}.json renders to; run this script")
    report = home / REPORT
    if report.exists():
        text = report.read_text(encoding="utf-8")
        if text != report_with(text, render_experiments(held["strategies"], held["findings"])):
            found.append(
                f"{REPORT} is not what the records say of the experiments; run this script"
            )
    return found


def write(home: Path = HOME) -> None:
    for name, (document, render) in DOCUMENTS.items():
        record = load(name, home)
        if record:
            (home / document).write_text(render(record), encoding="utf-8", newline="\n")
    report = home / REPORT
    if report.exists():
        experiments = render_experiments(load("strategies", home), load("findings", home))
        text = report_with(report.read_text(encoding="utf-8"), experiments)
        report.write_text(text, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail when stale or inconsistent")
    options = parser.parse_args(argv)
    if not options.check:
        write()
    found = problems()
    for problem in found:
        print(problem)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
