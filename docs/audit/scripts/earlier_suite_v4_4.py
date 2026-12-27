"""v4.3.0's own tests, run on this tree's library (v4.4, ADR-0101).

The tests a release shipped say what it promised better than any list of names.
This exports the tag v4.3.0, puts this tree's ``alphalab`` where that release's was,
and runs its unit, integration and regression tests. Each that fails must be one of
:data:`EXPECTED`, which says why, and each of those must fail::

    python docs/audit/scripts/earlier_suite_v4_4.py

It needs the tag, pytest, and about three minutes on eight cores. It is no part of the
suite, which a clone without tags runs; the release gate's operator runs it.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from collections.abc import Iterator, Sequence
from fnmatch import fnmatchcase
from io import BytesIO
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[3]
RELEASE: Final = "v4.3.0"
SUITES: Final = ("tests/unit", "tests/integration", "tests/regression")

OPTIONS: Final = (
    *("-q", "-p", "no:cacheprovider", "-rfE", "--tb=no"),
    "--continue-on-collection-errors",
)

#: What a test of the environment asks, which is not what this asks of the library.
NOT_ASKED: Final = "tests/unit/test_package_metadata.py::test_package_exposes_version"

#: Why a test of v4.3.0's does not hold here, how many do not for that reason, and which.
#: The number is held too, so that one more in a file already named is seen.
EXPECTED: Final[dict[str, tuple[int, tuple[str, ...]]]] = {
    "states the package's version, or a file that names it": (
        11,
        (
            "*/test_package_metadata.py::*version*",
            "*/test_one_version_source.py::test_the_changelog_leads_with_this_version",
            "*/test_release_certification.py::*certificate*",
            "*/test_release_preflight.py::test_push_and_pull_request_runs_require_the_release*",
            "*/test_release_preflight.py::test_the_candidate_s_release_is_*",
            "*/test_release_preflight.py::test_this_release_identity_agrees_everywhere",
        ),
    ),
    "states the public names v4.3.0 had; every one is held by the manifest's history": (
        36,
        (
            "*/test_public_api_manifest.py::*",
            "*/test_api_changes_are_in_the_changelog.py::*",
        ),
    ),
    "states a format's newest version, which is written only when something needs it": (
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
        2,
        (
            "*/test_live_auctions.py::test_a_live_session_records_a_publication_*",
            "*/test_live_auctions.py::test_a_replay_of_what_a_live_session_heard_*",
        ),
    ),
    "files a run whose identifiers its seed did not make (V44-F50, ADR-0094)": (
        1,
        ("*/test_v36_capabilities.py::test_the_paper_run_is_another_result_*",),
    ),
    "has a fee refused for want of its currency (V44-F56, ADR-0097)": (
        1,
        (
            "*/test_ndf_deals.py::test_a_deal_that_cannot_be_booked_is_refused[[]commission-uncovered]",
        ),
    ),
    "fills a limit order the market was through as if it had waited (V44-F58, ADR-0060)": (
        4,
        (
            "*/test_algorithms_on_the_historical_path.py::test_a_limit_parents_children_*",
            "*/test_execution_research_end_to_end.py::test_each_venue_fills_*",
            "*/test_execution_research_end_to_end.py::test_the_router_prices_*",
            "*/test_plans_with_queues.py::test_the_fill_policy_is_not_asked_*",
        ),
    ),
    "has a strategy not told, or a venue not asked, of an amendment (V44-F60, ADR-0098)": (
        2,
        (
            "*/test_strategy_amends.py::test_an_amend_routed_to_a_venue_*",
            "*/test_strategy_amends.py::test_an_increase_the_cash_cannot_pay_*",
        ),
    ),
    "has a construction refused that is now solved (LIM-002, ADR-0088)": (
        3,
        (
            "*/test_construction.py::test_maximum_diversification_refuses_*",
            "*/test_objective_protocol.py::test_a_volatility_cap_under_an_objective_*",
        ),
    ),
}


def why(test: str) -> str | None:
    """Why ``test`` is expected to fail, or ``None`` when it is not."""

    return next(
        (
            reason
            for reason, (_, names) in EXPECTED.items()
            if any(fnmatchcase(test, name) for name in names)
        ),
        None,
    )


def tree(where: Path) -> Path:
    """v4.3.0 as it was tagged, with this tree's library in the place of its own."""

    archive = subprocess.run(
        ["git", "archive", RELEASE], cwd=ROOT, check=True, capture_output=True
    ).stdout
    with tarfile.open(fileobj=BytesIO(archive)) as held:
        held.extractall(where, filter="data")
    shutil.rmtree(where / "alphalab")
    shutil.copytree(
        ROOT / "alphalab", where / "alphalab", ignore=shutil.ignore_patterns("__pycache__")
    )
    return where


def _parts(where: Path, count: int) -> list[list[str]]:
    files = sorted(
        path.relative_to(where).as_posix()
        for suite in SUITES
        for path in (where / suite).rglob("test_*.py")
    )
    return [files[start::count] for start in range(count)]


def _outcomes(text: str) -> Iterator[str]:
    for line in text.splitlines():
        found = re.match(r"(?:FAILED|ERROR) (\S+?\.py(?:::.*?)?)(?: - .*)?$", line)
        if found:
            yield found.group(1)


def run(where: Path, workers: int) -> tuple[int, list[str]]:
    """How many tests passed, and each that did not."""

    runs = [
        subprocess.Popen(
            [sys.executable, "-m", "pytest", *OPTIONS, "--deselect", NOT_ASKED, *files],
            cwd=where,
            env={**os.environ, "PYTHONPATH": str(where)},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for files in _parts(where, workers)
        if files
    ]
    passed, failed = 0, []
    for each in runs:
        text, _ = each.communicate()
        failed += list(_outcomes(text))
        passed += int((re.search(r"(\d+) passed", text) or ["", "0"])[1])
    return passed, sorted(set(failed))


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--workers", type=int, default=6)
    given = parser.parse_args(arguments)
    with tempfile.TemporaryDirectory() as folder:
        passed, failed = run(tree(Path(folder)), given.workers)
    print(f"{RELEASE}'s tests on this library: {passed} pass, {len(failed)} do not")
    found = Counter(why(test) for test in failed)
    amiss = [f"unexplained: {test}" for test in failed if why(test) is None]
    for reason, (count, names) in EXPECTED.items():
        print(f"  {found[reason]:4d}  {reason}")
        if found[reason] != count:
            amiss.append(f"{count} were expected of these, and there are {found[reason]}: {reason}")
        amiss += [
            f"expected to fail, and does not: {name}"
            for name in names
            if not any(fnmatchcase(test, name) for test in failed)
        ]
    print("\n".join(amiss) if amiss else "Each is one that is expected, and why is known.")
    return 1 if amiss else 0


if __name__ == "__main__":
    raise SystemExit(main())
