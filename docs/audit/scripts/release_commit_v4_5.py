"""The changes of the 4.5.0 release commit, made in this tree (v4.5).

    python docs/audit/scripts/release_commit_v4_5.py 2027-01-10

``docs/work/v4.5.0/RELEASE_COMMIT.md`` says what the commit is and why making it is the
owner's: until it is made, the tree is a development tree the release gate refuses. This
dates the CHANGELOG's heading with the day given, puts the release summary under it, and
moves the documents a reader installs from to 4.5.0. It then asks ``release_preflight``
whether every place agrees, and says what is left if one does not. It commits nothing, tags
nothing and publishes nothing, and it refuses to run a second time.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
VERSION: Final = "4.5.0"
BEFORE: Final = "4.4.0"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


#: What the last release's command reads and counts by, unchanged.
V44: Final = _load("release_commit_v4_4")
Text: Any = V44.Text


def findings() -> int:
    """How many faults and omissions the programme found and corrected."""

    held = ROOT / "docs" / "work" / "v4.5.0" / "findings.json"
    return len(json.loads(held.read_text(encoding="utf-8"))["findings"])


def headline() -> str:
    """The release in one sentence, for the README, ``nowandfuture.md`` and the release tables."""

    return (
        "the engine examined from its code, and corrected: what a contract is worth, what it "
        "costs and what its venue lets be done with it stated where its market states it, on "
        "the day it changes; several strategies in one account that hear each other, trade with "
        "each other and have results of their own; swaps of any two legs, caps, floors, "
        "swaptions, variance swaps and conversions; an account judged once its instant is whole; "
        f"and {findings()} faults and omissions that the code and thirty-five strategy "
        "experiments showed"
    )


def summary() -> str:
    """The release summary, as ``RELEASE_COMMIT.md`` states it for the CHANGELOG."""

    prepared = Text("docs/work/v4.5.0/RELEASE_COMMIT.md").text
    first = prepared.index("> **The engine examined from its code, and corrected.")
    last = prepared.index("\n## 2. ", first)
    return re.sub(r"(?m)^> ?", "", prepared[first:last]).strip() + "\n"


def _line(text: Any, begins: str, becomes: str) -> None:
    """The one line that begins so, whole, becomes another."""

    first = text.text.index(begins)
    last = text.text.index("\n", first)
    text.text = text.text[:first] + becomes + text.text[last:]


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
    _line(
        text,
        "**Current Release:** ",
        f"**Current Release:** **v{VERSION} — {headline()}; published {day} -- additive on the "
        "v4.4 contract**",
    )
    text.sub(f"| Version | {BEFORE} |", f"| Version | {VERSION} |")
    _line(
        text,
        "| Tests | **",
        f"| Tests | **{tests:,} passing, 0 skipped, 0 warnings** on Linux and macOS under each "
        f"of CPython 3.12, 3.13, 3.14; on Windows {tests - 1:,} passing and 1 skipped -- a forked "
        "child's identifiers, which cannot arise without `os.fork` |",
    )
    _line(text, "| Examples | **", f"| Examples | **{examples} / {examples}** |")
    text.sub(
        "timers, durable strategy state, adaptive strategies that replay exactly;",
        "timers a strategy asks for, what strategies tell each other, durable strategy state, "
        "adaptive strategies that replay exactly;",
    )
    text.sub(
        "orders of which one trades; a venue contract any broker adapter can implement |",
        "orders of which one trades; charges by date, minimum and rounding; odd lots, resale "
        "days, limits that lock and short-sale price tests; a venue contract any broker adapter "
        "can implement |",
    )
    text.sub(
        "accounts and FX forwards on margin |",
        "accounts and FX forwards on margin; limits on one instrument and on each currency; what "
        "each strategy has made |",
    )
    text.sub(
        "repos, credit default swaps and their index,",
        "repos, swaps of any two legs, caps, floors and swaptions, variance swaps, convertible "
        "bonds, contracts quoted in yield or paid in a coin, credit default swaps and their index,",
    )
    row = "| [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md) | "
    text.sub(
        row,
        "| [`docs/work/v4.5.0/REPORT.md`](docs/work/v4.5.0/REPORT.md) | The v4.5.0 programme: "
        "what the engine can carry and what it cannot, thirty-five strategy experiments of five "
        "iterations each, every fault they showed, and what was verified on which commit; its "
        "records are beside it in `docs/work/v4.5.0/` |\n" + row,
    )
    text.sub(
        "scale. For 4.4\n"
        "  they are `docs/audit/scripts/mutation_v4_4.py`, run by `mutation_covering.py`,\n"
        "  and `docs/audit/scripts/stress_v4_4.py`, recorded in\n"
        "  [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md); the earlier\n"
        "  releases' are in\n",
        "scale. For 4.5\n"
        "  they are `docs/audit/scripts/mutation_v4_5.py`, run by `mutation_covering.py`,\n"
        "  and `docs/audit/scripts/stress_v4_5.py`, recorded in\n"
        "  [`docs/work/v4.5.0/REPORT.md`](docs/work/v4.5.0/REPORT.md); the earlier\n"
        "  releases' are in [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md),\n",
    )
    text.save()


def docs_readme(day: str) -> None:
    text = Text("docs/README.md")
    text.sub(f"```\nv{BEFORE}\n```", f"```\nv{VERSION}\n```")
    old = f"**v{BEFORE} -- the engine completed, additive on the v4.3 contract**"
    text.sub(
        old,
        f"**v{VERSION} -- the engine examined from its code, and corrected** (published {day}).\n"
        "What a contract is worth, costs and lets be done with it is stated where its market\n"
        "states it, and changes on the day it changed (`GLOBAL_MARKETS.md`, "
        "`EXECUTION_REALISM.md`);\nseveral strategies in one account hear each other, trade with "
        "each other and have results\nof their own (`COMPOSING_STRATEGIES.md`); swaps of any two "
        "legs, caps, floors and\nswaptions (`RATES.md`), variance swaps and options struck below "
        "nothing (`VOLATILITY.md`).\nNew behaviour starts when a caller asks for it. What was "
        "found, and how, is in\n`work/v4.5.0/`; its report is `work/v4.5.0/REPORT.md`.\n\n" + old,
    )
    text.save()


def integration() -> None:
    text = Text("docs/INTEGRATION.md")
    title = "# Depending on AlphaLab {} from an application\n"
    text.sub(title.format("4.4"), title.format("4.5"))
    first = text.text.index("Every payload v3.9.0, v3.11.0")
    last = text.text.index("A later 4.x\nreading what", first)
    text.text = (
        text.text[:first]
        + "Every payload v3.9.0, v3.11.0, v3.12.0, v3.13.0, v4.1.0,\nv4.2.1, v4.3.0 and v4.4.0 "
        "wrote and froze is read by 4.5.0, and so are 4.5.0's own (REP-3).\nWhere a run uses "
        "nothing 4.3 or a later release added, 4.5.0 writes what 4.2.1 wrote, the run and\n"
        "pipeline schemas 4.0.0 wrote (5 and 8) among them; a format steps only for what is new.\n"
        + text.text[last:]
    )
    text.sub("reading what 4.2 to 4.4 write is", "reading what 4.2 to 4.5 write is")
    text.sub(
        "CHANGELOG's 4.4.0 section -- needs 4.4,\nso it can accept `>=4.4,<5`; pinning `4.4.0` "
        "exactly, with its hash,\n",
        "CHANGELOG's [4.4.0] entry -- needs 4.4. One using what 4.5 added\n-- a venue's lots, "
        "resale days and limits stated on an instrument, contracts worth no multiple of their\n"
        "price, what strategies tell and sell each other, an account judged once its instant is\n"
        "whole, and the rest of the CHANGELOG's 4.5.0 section -- needs 4.5,\n"
        "so it can accept `>=4.5,<5`; pinning `4.5.0` exactly, with its hash,\n",
    )
    smoked = re.search(r"examples (?:`\d+`(?: to `\d+`)?(?:, | and )?)+ run", text.text)
    if smoked is None:
        raise SystemExit("INTEGRATION.md: the examples a release gate runs are not said")
    text.sub(smoked[0], f"examples {V44._smoked()} run")
    # How many public names there are is kept current as they are added, by a test.
    if f"snapshot module -- {V44.names(VERSION):,} names." not in text.text:
        raise SystemExit("INTEGRATION.md does not count this release's public names")
    # Every other mention is of the release a reader installs. These two are history.
    history = ("CHANGELOG's [4.4.0] entry", "v4.3.0 and v4.4.0 wrote")
    flat = {passage: passage for passage in history}
    for passage in history:
        if text.text.count(passage) != 1:
            flat[passage] = passage.replace(" and ", " and\n", 1)
    for n, passage in enumerate(flat.values()):
        text.sub(passage, f"\0{n}\0")
    text.text = text.text.replace(BEFORE, VERSION)
    for n, passage in enumerate(flat.values()):
        text.sub(f"\0{n}\0", passage)
    text.save()


def architecture() -> None:
    text = Text("docs/ARCHITECTURE.md")
    for passage in (
        "**Implementation Status ({})** section",
        "\n# Implementation Status ({})\n",
        "Status: Implementation Status ({}) describes",
    ):
        text.sub(passage.format("v4.4"), passage.format("v4.5"))
    text.sub(f"\nVersion: v{BEFORE}\n", f"\nVersion: v{VERSION}\n")
    text.sub(
        "**v4.5** adds no package and moves no ownership boundary.",
        f"**v4.5** (v{VERSION}) added no package and moved no ownership boundary.",
    )
    first = text.text.index(f"| **v{BEFORE}** | **")
    last = text.text.index("\n", first) + 1
    said = headline()
    row = f"| **v{VERSION}** | **{said[0].upper()}{said[1:]} (ADR-0102 to ADR-0137)** |\n"
    text.text = text.text[:last] + row + text.text[last:]
    text.save()


def future(day: str, tests: int) -> None:
    text = Text("nowandfuture.md")
    for passage in (
        "written at v3.0.0 and updated at v{}.",
        "| Version | **{}** |",
        "at each release since, through v{}. At",
    ):
        text.sub(passage.format(BEFORE), passage.format(VERSION))
    text.sub(
        "None is accepted for later now.** |",
        f"None is accepted for later now. v{VERSION}, published {day}, examined the engine from "
        "its code and took thirty-five strategy experiments through it (ADR-0102 to ADR-0137): "
        f"{findings()} faults and omissions are corrected, and what it did not build is a "
        "register of its own, `docs/work/v4.5.0/FUTURE_CAPABILITIES.md`.** |",
    )
    text.sub("the release has: 21,882 at", f"the release has: {tests:,} at v{VERSION}, 21,882 at")
    first = text.text.index(f"| **v{BEFORE}** | **")
    last = text.text.index("\n", first) + 1
    said = headline()
    text.text = (
        text.text[:last]
        + f"| **v{VERSION}** | **{said[0].upper()}{said[1:]}; snapshots portfolio 7, pipeline "
        "11, allocation 5, instrument 6 (ADR-0102 to ADR-0137)** |\n" + text.text[last:]
    )
    text.save()


def roadmap(day: str) -> None:
    text = Text("ROADMAP.md")
    text.sub(
        "The engine examined from its code, and corrected. `CHANGELOG.md` is the record, and\n",
        f"The engine examined from its code, and corrected (published {day}). `CHANGELOG.md` is\n"
        "the record, and\n",
    )
    text.save()


def distributions() -> None:
    """What a reader of an optional distribution is told to install beside it."""

    for name in (
        "distributions/alphalab-columnar/README.md",
        "distributions/alphalab-compute/README.md",
        "distributions/alphalab-models/README.md",
        "docs/REINFORCEMENT_AND_DEEP_LEARNING.md",
    ):
        text = Text(name)
        for passage in (f"AlphaLab@v{BEFORE}", f"download/v{BEFORE}/alphalab-{BEFORE}-py3"):
            text.text = text.text.replace(passage, passage.replace(BEFORE, VERSION))
        text.save()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the 4.5.0 release commit's changes.")
    parser.add_argument("day", type=date.fromisoformat, help="the day the tag is made")
    parser.add_argument("--tests", type=int, help="how many there are; pytest is asked if not said")
    given = parser.parse_args(arguments)
    day, tests = given.day.isoformat(), given.tests or V44.counted()
    readme(day, tests)
    docs_readme(day)
    integration()
    architecture()
    future(day, tests)
    roadmap(day)
    distributions()
    changelog(day)
    gate = str(Path(__file__).with_name("release_preflight.py"))
    asked = [sys.executable, gate, "version", "--expected", VERSION]
    done = subprocess.run(asked, cwd=ROOT, check=False)
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
