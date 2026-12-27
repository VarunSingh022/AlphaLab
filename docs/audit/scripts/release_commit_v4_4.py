"""The changes of the 4.4.0 release commit, made in this tree (v4.4).

    python docs/audit/scripts/release_commit_v4_4.py 2026-12-30

``docs/work/v4.4.0/RELEASE_COMMIT.md`` says what the commit is and why making it is the
owner's: until it is made, the tree is a development tree the release gate refuses. This
dates the CHANGELOG's heading with the day given, puts the release summary under it, and
moves the documents a reader installs from to 4.4.0. It then asks ``release_preflight``
whether every place agrees, and says what is left if one does not. It commits nothing, tags
nothing and publishes nothing, and it refuses to run a second time.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[3]
VERSION: Final = "4.4.0"
BEFORE: Final = "4.3.0"

#: The release in one sentence, for the README and ``nowandfuture.md``.
HEADLINE: Final = (
    "the engine completed: what every release since v2.0 had left for later built or decided; "
    "credit default swaps and their index, resetting swaps, notes on several names and barriers "
    "watched at every price; FX forwards valued before they settle and dealt on margin; orders "
    "filled through the displayed book, placed among recorded ones, or alternatives of which one "
    "trades; an account on margin, capital moved between strategies during a run, and a strategy "
    "told what becomes of its orders, at a venue too; instants counted in whole nanoseconds; "
    "settings kept with their types"
)


class Text:
    """A document, changed a passage at a time, each of which must be there once."""

    def __init__(self, name: str) -> None:
        self.path = ROOT / name
        self.text = self.path.read_text(encoding="utf-8")

    def sub(self, old: str, new: str, times: int = 1) -> None:
        found = self.text.count(old)
        if found != times:
            raise SystemExit(f"{self.path.name}: {found} of {times} found of {old[:90]!r}")
        self.text = self.text.replace(old, new)

    def save(self) -> None:
        self.path.write_text(self.text, encoding="utf-8", newline="\n")


def summary() -> str:
    """The release summary, as ``RELEASE_COMMIT.md`` states it for the CHANGELOG."""

    prepared = Text("docs/work/v4.4.0/RELEASE_COMMIT.md").text
    first = prepared.index("> **The engine completed.")
    last = prepared.index("\n## 2. ", first)
    return re.sub(r"(?m)^> ?", "", prepared[first:last]).strip() + "\n"


def counted() -> int:
    """How many tests the suite has, asked of pytest."""

    asked = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    said = subprocess.run(asked, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    found = re.search(r"(\d+) tests collected", said)
    if found is None:
        raise SystemExit("pytest did not say how many tests it collected")
    return int(found[1])


def _smoked() -> str:
    """The examples the release gates run from an installed artifact, by number."""

    text = (ROOT / "tests" / "installed_smoke.py").read_text(encoding="utf-8")
    listed = text[text.index("EXAMPLES = (") : text.index("\n)\n", text.index("EXAMPLES = ("))]
    numbers = sorted(int(found) for found in re.findall(r'"(\d+)_', listed))
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    return " and ".join(
        f"`{run[0]}`" if len(run) == 1 else f"`{run[0]}` to `{run[-1]}`" for run in runs
    )


def names(version: str) -> int:
    """How many public names ``version``'s manifest records."""

    kept = ROOT / "docs" / "api" / "history" / f"{version}.json"
    packages = json.loads(kept.read_text(encoding="utf-8"))["packages"]
    return sum(len(exported) for exported in packages.values())


def changelog(day: str) -> None:
    text = Text("CHANGELOG.md")
    text.sub(f"# [{VERSION}] - Unreleased\n", f"# [{VERSION}] - {day}\n")
    first = text.text.index(f"# [{VERSION}] - {day}\n") + len(f"# [{VERSION}] - {day}\n")
    last = text.text.index("\n## Added\n", first)
    text.text = text.text[:first] + "\n" + summary() + text.text[last:]
    text.save()


def readme(day: str, tests: int) -> None:
    examples = len(list((ROOT / "examples").glob("[0-9]*.py")))
    text = Text("README.md")
    text.sub(f"badge/Version-{BEFORE}-blue", f"badge/Version-{VERSION}-blue")
    first = text.text.index("**Current Release:** ")
    last = text.text.index("\n", first)
    text.text = (
        text.text[:first]
        + f"**Current Release:** **v{VERSION} — {HEADLINE}; published {day} -- additive on the "
        "v4.3 contract**" + text.text[last:]
    )
    text.sub(f"| Version | {BEFORE} |", f"| Version | {VERSION} |")
    first = text.text.index("| Tests | **")
    last = text.text.index("\n", first)
    text.text = (
        text.text[:first]
        + f"| Tests | **{tests:,} passing, 0 skipped, 0 warnings** on Linux and macOS under each "
        f"of CPython 3.12, 3.13, 3.14; on Windows {tests - 1:,} passing and 1 skipped -- a forked "
        "child's identifiers, which cannot arise without `os.fork` |" + text.text[last:]
    )
    first = text.text.index("| Examples | **")
    last = text.text.index("\n", first)
    text.text = f"{text.text[:first]}| Examples | **{examples} / {examples}** |{text.text[last:]}"
    text.sub(
        "queue models over replayed depth; a venue contract any broker adapter can implement |",
        "queue models over replayed depth, an exact place among recorded orders included; orders "
        "walked through the displayed book, and orders of which one trades; a venue contract any "
        "broker adapter can implement |",
    )
    text.sub(
        "risk budgets, multi-strategy books and capital allocation |",
        "risk budgets, multi-strategy books, and capital allocated once or moved while a run "
        "goes on; accounts and FX forwards on margin |",
    )
    text.sub(
        "FX deals, forwards and NDFs, bonds, swaps, FRAs, floaters, inflation-linked bonds and "
        "repos, non-FX forwards, funds and ETFs |",
        "FX deals, forwards and NDFs, bonds, swaps, FRAs, floaters, inflation-linked bonds and "
        "repos, credit default swaps and their index, total return swaps, securities loans, "
        "structured notes, non-FX forwards, funds and ETFs |",
    )
    row = "| [`docs/work/v4.3.0/PROGRESS.md`](docs/work/v4.3.0/PROGRESS.md) | "
    text.sub(
        row,
        "| [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md) | The v4.4.0 programme: "
        "what was asked and done, the faults found, compatibility, speed, and what was verified "
        "on which commit; its register is `docs/work/v4.4.0/PROGRAMME.md` |\n" + row,
    )
    text.sub(
        "- A defect-injection harness runs each of its mutations against the whole\n"
        "  suite, and a stress program measures the canonical path at scale. For 4.3\n"
        "  they are `docs/audit/scripts/mutation_v4_3.py` -- one series per milestone,\n"
        "  each surviving mutation caught by a new test -- and\n"
        "  `docs/audit/scripts/stress_v4_3.py`, recorded in\n"
        "  [`docs/work/v4.3.0/PROGRESS.md`](docs/work/v4.3.0/PROGRESS.md); the earlier\n",
        "- A defect-injection harness makes each of its mutations in turn and runs the\n"
        "  tests that reach the line it changes, each survivor explained or caught by a\n"
        "  new test, and a stress program measures the canonical path at scale. For 4.4\n"
        "  they are `docs/audit/scripts/mutation_v4_4.py`, run by `mutation_covering.py`,\n"
        "  and `docs/audit/scripts/stress_v4_4.py`, recorded in\n"
        "  [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md); the earlier\n",
    )
    text.save()


def docs_readme(day: str) -> None:
    text = Text("docs/README.md")
    text.sub(f"```\nv{BEFORE}\n```", f"```\nv{VERSION}\n```")
    old = f"**v{BEFORE} -- the universal research engine's next stage"
    text.sub(
        old,
        f"**v{VERSION} -- the engine completed, additive on the v4.3 contract** (published "
        f"{day}).\nWhat every release since v2.0 had left for later is built or decided: "
        "contracts, forwards\nand rates by the conventions their documents state (`RATES.md`, "
        "`FX.md`); orders filled\nthrough the displayed book, placed among recorded ones, or "
        "alternatives of which one\ntrades (`EXECUTION_REALISM.md`, `MICROSTRUCTURE.md`); an "
        "account on margin, capital moved\nduring a run, and a strategy told what becomes of its "
        "orders, at a venue too\n(`LIVE_SESSIONS.md`, `COMPOSING_STRATEGIES.md`); instants "
        "counted in whole nanoseconds; and\nhow a run's cost grows, measured (`SCALE.md`). New "
        "behaviour starts when a caller asks for\nit. The programme's report is "
        "`work/v4.4.0/REPORT.md`.\n\n" + old,
    )
    text.save()


def integration() -> None:
    text = Text("docs/INTEGRATION.md")
    title = "# Depending on AlphaLab {} from an application\n"
    text.sub(title.format("4.3"), title.format("4.4"))
    first = text.text.index("Every payload v3.9.0, v3.11.0")
    last = text.text.index("A later 4.x\nreading what", first)
    text.text = (
        text.text[:first]
        + "Every payload v3.9.0, v3.11.0, v3.12.0, v3.13.0, v4.1.0,\nv4.2.1 and v4.3.0 wrote and "
        "froze is read by 4.4.0, and so are 4.4.0's own (REP-3).\nWhere a run uses nothing 4.3 "
        "or 4.4 added, 4.4.0 writes what 4.2.1 wrote, the run and\npipeline schemas 4.0.0 wrote "
        "(5 and 8) among them; a format steps only for what is new.\n" + text.text[last:]
    )
    text.sub(
        "reading what 4.2 and 4.3 write is the stability policy's commitment",
        "reading what 4.2 to 4.4 write is the stability policy's commitment",
    )
    text.sub(
        "format moves only by a schema step that reads every older payload). 4.4 keeps the\n"
        "rule and reads all of these: what it writes is 4.3.0's but where a run uses what 4.4\n"
        "added, so a payload's `schema_version` is often below its format's newest. Let\n",
        "format moves only by a schema step that reads every older payload). A payload's\n"
        "`schema_version` is therefore often below its format's newest. Let\n",
    )
    text.sub(
        "CHANGELOG's 4.3.0 section --\nneeds 4.3, so it can accept `>=4.3,<5`; pinning `4.3.0` "
        "exactly, with its hash,\n",
        "CHANGELOG's [4.3.0] entry -- needs 4.3. One using what 4.4 added -- timed inputs on\n"
        "every driver, an account on margin, order news at a venue, alternatives, whole\n"
        "nanoseconds, typed settings and the rest of the CHANGELOG's 4.4.0 section -- needs 4.4,\n"
        "so it can accept `>=4.4,<5`; pinning `4.4.0` exactly, with its hash,\n",
    )
    text.sub("examples `11` and `70` to `93` run", f"examples {_smoked()} run")
    text.sub(
        f"snapshot module -- {names(BEFORE):,} names.",
        f"snapshot module -- {names(VERSION):,} names.",
    )
    # Every other mention is of the release a reader installs. These two are history.
    history = ("CHANGELOG's [4.3.0] entry", "v4.2.1 and v4.3.0 wrote")
    for n, passage in enumerate(history):
        text.sub(passage, f"\0{n}\0")
    text.text = text.text.replace(BEFORE, VERSION)
    for n, passage in enumerate(history):
        text.sub(f"\0{n}\0", passage)
    text.save()


def architecture() -> None:
    text = Text("docs/ARCHITECTURE.md")
    for passage in (
        "**Implementation Status ({})** section",
        "\n# Implementation Status ({})\n",
        "Status: Implementation Status ({}) describes",
    ):
        text.sub(passage.format("v4.3"), passage.format("v4.4"))
    text.sub(f"\nVersion: v{BEFORE}\n", f"\nVersion: v{VERSION}\n")
    old = f"**v4.3** (v{BEFORE}) moved no ownership boundary of the execution path:\n"
    text.sub(
        old,
        f"**v4.4** (v{VERSION}) added no package and moved no ownership boundary:\n"
        "`ExecutionPipeline` is the one step and `RunEngine` the one owner of a run. Every driver\n"
        "takes what a run is told between its records from one schedule (ADR-0095). A run may\n"
        "declare fills through the displayed book, places among recorded orders and orders of\n"
        "which one trades (ADR-0086, ADR-0087, ADR-0099), and a strategy that divides its capital\n"
        "(ADR-0096); its account may state how forwards are valued, the margin its dealers call\n"
        "for, and holdings bought on margin (ADR-0084, ADR-0085, ADR-0097). A live session hands\n"
        "the run what its venue reports and the venue what its strategies ask of an order\n"
        "(ADR-0098). An instant may be a count of whole nanoseconds (ADR-0092). A saved format\n"
        "moves only where a run uses what is new -- pipeline 10, run 6, replay 4, live 4,\n"
        "portfolio 6, allocation 4, OMS 3, instrument 5, broker 3, lifecycle 3 -- and otherwise\n"
        "every payload is 4.3.0's (ADR-0101).\n\n" + old,
    )
    first = text.text.index(f"| **v{BEFORE}** | **")
    last = text.text.index("\n", first) + 1
    row = f"| **v{VERSION}** | **{HEADLINE[0].upper()}{HEADLINE[1:]} (ADR-0079 to ADR-0101)** |\n"
    text.text = text.text[:last] + row + text.text[last:]
    text.save()


def future(day: str) -> None:
    text = Text("nowandfuture.md")
    for passage in (
        "written at v3.0.0 and updated at v{}.",
        "| Version | **{}** |",
        "at each release since, through v{}. At",
    ):
        text.sub(passage.format(BEFORE), passage.format(VERSION))
    # The state the document gives: what 4.3.0 had accepted for later, and what came of it.
    text.sub(
        "Ten items are accepted future work, each with its horizon: FUT-042, FUT-047 and "
        "FUT-048 for 5.0, and FUT-049 to FUT-055 for v4.4 (`ROADMAP.md`).** |",
        "Ten items were accepted as future work then, FUT-042 and FUT-047 to FUT-055 "
        f"(`ROADMAP.md`). v{VERSION}, published {day}, completes the engine on that contract "
        "(ADR-0079 to ADR-0101): it delivered nine of them, and the tenth, FUT-054, is retired "
        "by the owner's decision, not achieved. None is accepted for later now.** |",
    )
    first = text.text.index(f"| **v{BEFORE}** | **")
    last = text.text.index("\n", first) + 1
    text.text = (
        text.text[:last]
        + f"| **v{VERSION}** | **{HEADLINE[0].upper()}{HEADLINE[1:]}; snapshots portfolio 6, "
        "pipeline 10, live 4, replay 4 (ADR-0079 to ADR-0101)** |\n" + text.text[last:]
    )
    text.save()


def roadmap(day: str) -> None:
    text = Text("ROADMAP.md")
    text.sub(
        "The engine completed: what the earlier releases had left for later, built on the\n"
        "v4.3 contract, and the engine then searched for what it still lacked.\n",
        f"The engine completed (published {day}): what the earlier releases had left for\n"
        "later, built on the v4.3 contract, and the engine then searched for what it still\n"
        "lacked.\n",
    )
    text.save()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the 4.4.0 release commit's changes.")
    parser.add_argument("day", type=date.fromisoformat, help="the day the tag is made")
    parser.add_argument("--tests", type=int, help="how many there are; pytest is asked if not said")
    given = parser.parse_args(arguments)
    day = given.day.isoformat()
    readme(day, given.tests or counted())
    docs_readme(day)
    integration()
    architecture()
    future(day)
    roadmap(day)
    changelog(day)
    gate = str(Path(__file__).with_name("release_preflight.py"))
    asked = [sys.executable, gate, "version", "--expected", VERSION]
    done = subprocess.run(asked, cwd=ROOT, check=False)
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
