"""v4.3.0's own tests, run on this tree's library (v4.4, ADR-0101).

The tests a release shipped say what it promised better than any list of names.
This exports the tag v4.3.0, puts this tree's ``alphalab`` where that release's was,
and runs its unit, integration and regression tests. Each that does not hold must have a
reason in :data:`EXPECTED`, and each expected not to hold must not::

    python docs/audit/scripts/earlier_suite_v4_4.py           # run, and held to the record
    python docs/audit/scripts/earlier_suite_v4_4.py --write   # run, and kept as the record

It counts tests, each by an outcome of its own, and adds up no summary line. A test collected
holds, does not hold, or is :data:`LEFT_OUT`; one skipped, or that never ended, is none of
them and is refused. One that does not hold has one reason, and is refused with none or two.
Every case v4.3.0's tests make on its own library must be among those they make here.

``docs/audit/earlier_suite_v4_4.json`` is the record. It names each test that does not hold
and keeps no total of them, so there is none for it to contradict: a total is counted from
the names (:func:`totals`). What a document says of them is written by :func:`stated`,
:func:`stated_shortly` and :func:`stated_in_full`, and
``tests/regression/test_the_earlier_suite_adds_up.py`` holds the documents to it.

It needs the tag, pytest, and about three minutes on eight cores. It is no part of the
suite, which a clone without tags runs; the release gate's operator runs it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from fnmatch import fnmatchcase
from io import BytesIO
from pathlib import Path
from typing import Any, Final, NamedTuple

ROOT: Final = Path(__file__).resolve().parents[3]
RECORD: Final = ROOT / "docs" / "audit" / "earlier_suite_v4_4.json"
RELEASE: Final = "v4.3.0"
SUITES: Final = ("tests/unit", "tests/integration", "tests/regression")

OPTIONS: Final = ("-q", "-p", "no:cacheprovider", "-p", "said", "--tb=no")

#: Asked, and counted neither way: what each asks is no question of the library.
LEFT_OUT: Final[dict[str, str]] = {
    "tests/unit/test_package_metadata.py::test_package_exposes_version": (
        "asks which version is installed beside the tests"
    ),
}

#: What a reason is an instance of, as a document says it of that many tests.
KINDS: Final[dict[str, str]] = {
    "grown": "state a version, a list or a manifest that has grown",
    "source": "read AlphaLab's own source",
    "relabelled": "give a new payload an old version's number",
    "corrected": "meet a correction or a capability recorded elsewhere",
}

#: Why a test of v4.3.0's does not hold here: the kind of reason, how many do not for it, and
#: which. The number is held too, so that one more in a file already named is seen.
EXPECTED: Final[dict[str, tuple[str, int, tuple[str, ...]]]] = {
    "states the package's version, or a file that names it": (
        "grown",
        11,
        (
            "*/test_package_metadata.py::test_the_declared_version_is_the_release_version",
            "*/test_one_version_source.py::test_the_changelog_leads_with_this_version",
            "*/test_release_certification.py::*certificate*",
            "*/test_release_preflight.py::test_push_and_pull_request_runs_require_the_release*",
            "*/test_release_preflight.py::test_the_candidate_s_release_is_*",
            "*/test_release_preflight.py::test_this_release_identity_agrees_everywhere",
        ),
    ),
    "states the public names v4.3.0 had; every one is held by the manifest's history": (
        "grown",
        36,
        (
            "*/test_public_api_manifest.py::*",
            "*/test_api_changes_are_in_the_changelog.py::*",
        ),
    ),
    "states a format's newest version, which is written only when something needs it": (
        "grown",
        66,
        (
            "*/test_allocation_snapshot.py::test_capture_declares_the_version",
            "*/test_allocation_snapshot.py::test_the_*constant*",
            "*/test_consumer_contract.py::test_the_consumer_contract_holds_against_this_tree",
            "*/test_currency_authority.py::test_every_environment_refuses_the_same_instrument_*",
            "*/test_dataset_identity_survives_a_run.py::test_neither_identity_enters_*",
            "*/test_documented_schemas_are_current.py::*",
            "*/test_durable_run_continuation.py::test_*version*",
            "*/test_durable_run_continuation.py::test_the_constant_is_not_an_alias*",
            "*/test_durable_run_continuation.py::test_the_refusal_names_the_run_subsystem",
            "*/test_durable_run_continuation.py::test_the_run_schema_moved_*",
            "*/test_evidence_derives_dataset_identity.py::test_the_lifecycle_snapshot_schema_*",
            "*/test_fx_rate_feed.py::*version*",
            "*/test_fx_valuation.py::test_the_pipeline_config_carries_no_rate_table",
            "*/test_lifecycle_governance.py::test_the_schema_moved_once_and_says_what_for",
            "*/test_lifecycle_schema_is_not_an_alias.py::*",
            "*/test_lifecycle_snapshot.py::test_the_snapshot_declares_its_schema_version",
            "*/test_live_controls.py::*_its_envelope_unchanged",
            "*/test_live_session.py::test_a_live_run_captures_and_restores_as_one_envelope",
            "*/test_live_session.py::test_the_run_snapshot_schema_did_not_move",
            "*/test_oms_snapshot_schema.py::*",
            "*/test_pipeline_snapshot.py::*",
            "*/test_portfolio_snapshot.py::test_the_snapshot_declares_its_schema_version",
            "*/test_portfolio_snapshot_schema_2.py::test_the_portfolio_snapshot_declares_*",
            "*/test_queue_model.py::test_a_queue_book_round_trips_and_is_held_to_its_model",
            "*/test_replay_pause_and_resume.py::test_a_nested_older_run_payload_*",
            "*/test_replay_pause_and_resume.py::test_a_payload_of_another_schema_is_refused*",
            "*/test_replay_pause_and_resume.py::test_capture_is_pure_and_repeatable",
            "*/test_replay_pause_and_resume.py::test_the_run_is_nested_exactly_*",
            "*/test_run_runtime_boundary.py::test_a_current_payload_still_reads",
            "*/test_run_runtime_boundary.py::test_the_lifecycle_constant_moved_*",
            "*/test_run_runtime_boundary.py::test_the_pipeline_schema_does_not_move",
            "*/test_run_runtime_boundary.py::test_the_run_envelope_is_the_only_new_constant",
            "*/test_run_state_store.py::test_no_existing_snapshot_schema_moved",
            "*/test_schema_upgrades.py::test_a_v3_9_*",
            "*/test_schema_upgrades_v3_1?.py::test_a_v3_1?_*",
            "*/test_sector_classification_*::test_a_payload_carrying_a_null_sector_still_restores",
            "*/test_settlement_multi_currency.py::test_the_payload_records_each_currency_*",
            "*/test_shared_names_stay_distinct.py::test_the_three_new_states_*",
            "*/test_strategy_context_visibility.py::test_the_context_is_not_added_*",
            "*/test_strategy_state_continuation.py::test_the_*_round_trips_and_*",
            "*/test_strategy_state_continuation.py::test_the_readable_versions_*",
            "*/test_v3?_invariants.py::*",
        ),
    ),
    "states every field, kind or tag there was, and there are more": (
        "grown",
        29,
        (
            "*/test_allocation_semantics.py::test_an_intent_is_a_delta_by_construction",
            "*/test_capture_types.py::test_an_extractor_has_no_defaults",
            "*/test_durable_run_continuation.py::test_every_*_config_field_*",
            "*/test_durable_run_state_cross_process.py::test_the_localization_list_*",
            "*/test_evidence_derives_dataset_identity.py::test_the_dataset_id_parameter_*",
            "*/test_id_stream_continuation.py::test_the_generator_state_is_not_*",
            "*/test_integrated_runtime.py::test_the_run_state_still_carries_no_*",
            "*/test_live_session.py::test_the_live_state_holds_no_accounting_of_its_own",
            "*/test_live_session.py::test_the_run_state_gained_no_broker_fields",
            "*/test_persisted_enum_names.py::*",
            "*/test_replay_pause_and_resume.py::test_the_snapshot_covers_every_cursor_field",
            "*/test_run_runtime_boundary.py::test_the_*_covers_every_*",
            "*/test_schedule_digest_pins.py::*",
            "*/test_snapshot_field_coverage.py::test_the_portfolio_snapshot_carries_nothing_*",
            "*/test_strategy_context_contracts.py::*",
            "*/test_v21[67]_capabilities.py::test_no_capability_moved_another_ones_boundary",
        ),
    ),
    "reads AlphaLab's own source, or calls a function it keeps to itself": (
        "source",
        9,
        (
            "*/test_capture_costs_td143.py::test_a_record_of_numbers_is_written_by_one_template_*",
            "*/test_live_session.py::test_a_fill_finds_its_order_by_key_and_never_by_scanning",
            "*/test_sector_classification_*::test_the_runtime_reads_the_registry_*",
            "*/test_spine_quiet_record_td135.py::test_an_empty_batch_is_allocated_*",
            "*/test_spine_risk_refresh_td127.py::test_the_arithmetic_answers_only_where_*",
        ),
    ),
    "gives a payload of today an older version's number (V44-F75)": (
        "relabelled",
        9,
        (
            "*/test_allocation_snapshot.py::test_a_version_one_request_is_a_market_order_*",
            "*/test_classification_limits.py::test_a_version_2_registry_payload_*",
            "*/test_external_information.py::*_a_version_3_payload_delivered_nothing",
            "*/test_heterogeneous_inputs_on_every_driver.py::test_a_version_1_payload_*",
            "*/test_interval_value_type.py::test_a_version_4_payload_*",
            "*/test_strategy_state_continuation.py::*_schema_one_payload_*",
        ),
    ),
    "trades a run in one currency through a venue account in another (V44-F44, ADR-0028)": (
        "corrected",
        2,
        (
            "*/test_live_auctions.py::test_a_live_session_records_a_publication_*",
            "*/test_live_auctions.py::test_a_replay_of_what_a_live_session_heard_*",
        ),
    ),
    "files a run whose identifiers its seed did not make (V44-F50, ADR-0094)": (
        "corrected",
        1,
        ("*/test_v36_capabilities.py::test_the_paper_run_is_another_result_*",),
    ),
    "has a fee refused for want of its currency (V44-F56, ADR-0097)": (
        "corrected",
        1,
        (
            "*/test_ndf_deals.py::test_a_deal_that_cannot_be_booked_is_refused[[]commission-uncovered]",
        ),
    ),
    "fills a limit order the market was through as if it had waited (V44-F58, ADR-0060)": (
        "corrected",
        4,
        (
            "*/test_algorithms_on_the_historical_path.py::test_a_limit_parents_children_*",
            "*/test_execution_research_end_to_end.py::test_each_venue_fills_*",
            "*/test_execution_research_end_to_end.py::test_the_router_prices_*",
            "*/test_plans_with_queues.py::test_the_fill_policy_is_not_asked_*",
        ),
    ),
    "has a strategy not told, or a venue not asked, of an amendment (V44-F60, ADR-0098)": (
        "corrected",
        2,
        (
            "*/test_strategy_amends.py::test_an_amend_routed_to_a_venue_*",
            "*/test_strategy_amends.py::test_an_increase_the_cash_cannot_pay_*",
        ),
    ),
    "has a construction refused that is now solved (LIM-002, ADR-0088)": (
        "corrected",
        3,
        (
            "*/test_construction.py::test_maximum_diversification_refuses_*",
            "*/test_objective_protocol.py::test_a_volatility_cap_under_an_objective_*",
        ),
    ),
}


class Asked(NamedTuple):
    """What came of asking this library v4.3.0's tests."""

    #: The cases they make on v4.3.0's own library.
    before: frozenset[str]
    #: The cases they make here. Some are asked of each class or kind the library has.
    collected: tuple[str, ...]
    #: What each case said, by phase: ``setup``, ``call`` and ``teardown``.
    phases: Mapping[str, Mapping[str, str]]
    #: What could not be read, so was asked nothing.
    unread: tuple[str, ...]


class Totals(NamedTuple):
    """What a record adds up to."""

    before: int
    collected: int
    left_out: int
    hold: int
    kinds: dict[str, int]

    @property
    def asked(self) -> int:
        """The cases that ask something of the library."""

        return self.collected - self.left_out

    @property
    def rest(self) -> int:
        """Those that do not hold, of every kind."""

        return sum(self.kinds.values())


def outcome(phases: Mapping[str, str]) -> str:
    """A case's one outcome: its call's, unless setting it up or taking it down failed."""

    if "failed" in (phases.get("setup"), phases.get("teardown")):
        return "failed"
    if "call" in phases:
        return phases["call"]
    # Without a call it was skipped where it was set up, or the process ended in it.
    said = phases.get("setup", "passed")
    return "never ended" if said == "passed" else said


def reasons(test: str) -> list[str]:
    """Every reason :data:`EXPECTED` gives for ``test`` not to hold."""

    return [
        why
        for why, (_, _, names) in EXPECTED.items()
        if any(fnmatchcase(test, name) for name in names)
    ]


def reconcile(asked: Asked, library: str) -> tuple[dict[str, Any], list[str]]:
    """The record of ``asked``, and whatever in it does not add up."""

    here = set(asked.collected)
    amiss = [f"could not be read, so asked nothing: {file}" for file in asked.unread]
    amiss += [f"collected twice: {t}" for t, n in Counter(asked.collected).items() if n > 1]
    amiss += [f"asked of {RELEASE}, and not here: {t}" for t in sorted(asked.before - here)]
    amiss += [f"left out, and not among them: {t}" for t in LEFT_OUT if t not in here]
    amiss += [f"ran, and was not collected: {t}" for t in sorted(asked.phases.keys() - here)]

    hold = 0
    filed: dict[str, list[str]] = {why: [] for why in EXPECTED}
    for test in sorted(here - LEFT_OUT.keys()):
        said = outcome(asked.phases.get(test, {}))
        if said == "passed":
            hold += 1
            continue
        if said != "failed":
            amiss.append(f"neither holds nor fails, but {said}: {test}")
            continue
        why = reasons(test)
        if len(why) == 1:
            filed[why[0]].append(test)
        else:
            amiss.append(f"has {len(why)} reasons, and needs one: {test} {why}")

    record: dict[str, Any] = {
        "release": RELEASE,
        "library": library,
        "before": len(asked.before),
        "collected": len(here),
        "left_out": LEFT_OUT,
        "hold": hold,
        "do_not_hold": [
            {"kind": kind, "why": why, "tests": filed[why]}
            for why, (kind, _, _) in EXPECTED.items()
        ],
    }
    return record, amiss + adds_up(record)


def totals(record: Mapping[str, Any]) -> Totals:
    """What ``record`` adds up to, the tests that do not hold counted by their names."""

    kinds = dict.fromkeys(KINDS, 0)
    for reason in record["do_not_hold"]:
        kinds[reason["kind"]] = kinds.get(reason["kind"], 0) + len(reason["tests"])
    return Totals(
        record["before"], record["collected"], len(record["left_out"]), record["hold"], kinds
    )


def adds_up(record: Mapping[str, Any]) -> list[str]:
    """Whatever in ``record`` contradicts itself, or what :data:`EXPECTED` says of it."""

    amiss: list[str] = []
    named: Counter[str] = Counter()
    for reason in record["do_not_hold"]:
        why, tests = reason["why"], reason["tests"]
        named.update(tests)
        kind, count, names = EXPECTED.get(why, ("", 0, ()))
        if reason["kind"] != kind:
            amiss.append(f"of the kind {reason['kind']!r}, where {kind!r} is expected: {why}")
        if len(tests) != count:
            amiss.append(f"{count} were expected of these, and there are {len(tests)}: {why}")
        amiss += [f"filed where it does not belong: {t}" for t in tests if reasons(t) != [why]]
        amiss += [
            f"expected not to hold, and does: {name}"
            for name in names
            if not any(fnmatchcase(test, name) for test in tests)
        ]
    given = {reason["why"] for reason in record["do_not_hold"]}
    amiss += [f"a reason the record leaves out: {why}" for why in EXPECTED if why not in given]
    amiss += [f"named twice: {test}" for test, n in named.items() if n > 1]
    amiss += [f"left out, and counted: {test}" for test in record["left_out"] if test in named]
    t = totals(record)
    if t.hold + t.rest != t.asked:
        amiss.append(f"{t.hold:,} hold and {t.rest:,} do not, which is not the {t.asked:,} asked")
    return amiss


def stated(record: Mapping[str, Any]) -> str:
    """What a document says of ``record``, with each kind of the tests that do not hold."""

    t = totals(record)
    said = [f"{t.kinds[kind]} {what}" for kind, what in KINDS.items()]
    return (
        f"{t.hold:,} of {t.asked:,} hold; of the other {t.rest}, "
        f"{', '.join(said[:-1])}, and {said[-1]}"
    )


def stated_shortly(record: Mapping[str, Any]) -> str:
    """The same, where the kinds are said elsewhere."""

    t = totals(record)
    return (
        f"{t.hold:,} of {t.asked:,} hold, and each of the other {t.rest} is named with its reason"
    )


def stated_in_full(record: Mapping[str, Any]) -> str:
    """The same, as the final report has it: a table from what is collected down."""

    t = totals(record)
    (left_out,) = record["left_out"].values()
    rows = [
        (f"Cases {RELEASE}'s tests make on this library", t.collected),
        (f"Left out, since it {left_out} and nothing of the library", t.left_out),
        ("**Asked of the library**", t.asked),
        ("Hold", t.hold),
        ("**Do not hold**", t.rest),
        *((what[0].upper() + what[1:], t.kinds[kind]) for kind, what in KINDS.items()),
    ]
    table = ["| | Cases |", "| --- | ---: |", *(f"| {what} | {count:,} |" for what, count in rows)]
    return "\n".join(table) + (
        f"\n\nThe {t.before:,} cases they make on {RELEASE}'s own library are all among them. The "
        f"other {t.collected - t.before} are of tests asked once of each class or kind the library "
        "has."
    )


#: What pytest is given so that each case says what came of it, a line a phase.
_SAID: Final = """
import json, os

_said = open(os.environ["SAID"], "w", buffering=1, encoding="utf-8")


def _say(*what):
    _said.write(json.dumps(what) + "\\n")


def pytest_collection_finish(session):
    for item in session.items:
        _say("collected", item.nodeid)


def pytest_collectreport(report):
    if report.failed:
        _say("unread", report.nodeid)


def pytest_runtest_logreport(report):
    outcome = "expected to fail" if hasattr(report, "wasxfail") else report.outcome
    _say("phase", report.nodeid, report.when, outcome)


def pytest_unconfigure(config):
    _said.close()
"""


def _tree(where: Path, library: Path | None) -> Path:
    """v4.3.0 as it was tagged, with ``library`` in the place of its own."""

    archive = subprocess.run(
        ["git", "archive", RELEASE], cwd=ROOT, check=True, capture_output=True
    ).stdout
    with tarfile.open(fileobj=BytesIO(archive)) as held:
        held.extractall(where, filter="data")
    if library is not None:
        shutil.rmtree(where / "alphalab")
        shutil.copytree(library, where / "alphalab", ignore=shutil.ignore_patterns("__pycache__"))
    return where


def _files(where: Path) -> list[str]:
    return sorted(
        path.relative_to(where).as_posix()
        for suite in SUITES
        for path in (where / suite).rglob("test_*.py")
    )


def _begun(where: Path, files: Collection[str], said: Path, *more: str) -> subprocess.Popen[bytes]:
    path = os.pathsep.join((str(where), str(said.parent)))
    return subprocess.Popen(
        [sys.executable, "-m", "pytest", *OPTIONS, *more, *files],
        cwd=where,
        # Under one hash seed, or a case named by a set is asked of each library by another name.
        env={**os.environ, "PYTHONPATH": path, "PYTHONHASHSEED": "0", "SAID": str(said)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def heard(before: Iterable[Sequence[str]], here: Iterable[Sequence[str]]) -> Asked:
    """What the cases said, on v4.3.0's own library and on this one."""

    phases: dict[str, dict[str, str]] = {}
    collected: list[str] = []
    unread: list[str] = []
    for what, test, *more in here:
        if what == "collected":
            collected.append(test)
        elif what == "unread":
            unread.append(test)
        else:
            phases.setdefault(test, {})[more[0]] = more[1]
    own = frozenset(test for what, test, *_ in before if what == "collected")
    return Asked(own, tuple(collected), phases, tuple(unread))


def ask(folder: Path, workers: int) -> Asked:
    """Run v4.3.0's tests on this library, in ``workers`` parts, and collect them on its own."""

    (folder / "said").mkdir()
    (folder / "said" / "said.py").write_text(_SAID, encoding="utf-8")
    own, here = _tree(folder / "own", None), _tree(folder / "here", ROOT / "alphalab")
    files = _files(here)
    alone = folder / "said" / "own"
    parts = [folder / "said" / f"part{start}" for start in range(workers)]
    runs = [_begun(own, _files(own), alone, "--collect-only")]
    runs += [
        _begun(here, files[start::workers], part, "--continue-on-collection-errors")
        for start, part in enumerate(parts)
    ]
    for run in runs:
        run.wait()

    def lines(said: Path) -> list[Sequence[str]]:
        return [json.loads(line) for line in said.read_text(encoding="utf-8").splitlines()]

    return heard(lines(alone), [line for part in parts for line in lines(part)])


def _library() -> str:
    """The digest of this tree's library, as the release certificate gives it."""

    sys.path.insert(0, str(ROOT))
    from alphalab.lifecycle import engine_source_digest

    return engine_source_digest()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--write", action="store_true", help="keep what is found as the record")
    given = parser.parse_args(arguments)
    with tempfile.TemporaryDirectory() as folder:
        record, amiss = reconcile(ask(Path(folder), given.workers), _library())
    t = totals(record)
    print(f"{RELEASE}'s tests make {t.collected:,} cases on this library, {t.before:,} on its own")
    print(f"  {t.left_out:6,}  left out: {'; '.join(record['left_out'].values())}")
    print(f"  {t.hold:6,}  hold")
    print(f"  {t.rest:6,}  do not:")
    for reason in record["do_not_hold"]:
        print(f"    {len(reason['tests']):6,}  {reason['why']}")
    if not amiss and given.write:
        text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
        RECORD.write_text(text, encoding="utf-8", newline="\n")
    kept = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else {}
    amiss += [
        f"not what {RECORD.name} says: {part}" for part in record if record[part] != kept.get(part)
    ]
    print("\n".join(amiss) if amiss else f"{stated(record)}.")
    return 1 if amiss else 0


if __name__ == "__main__":
    raise SystemExit(main())
