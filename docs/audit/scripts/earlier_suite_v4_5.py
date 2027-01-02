"""v4.4.0's own tests, run on this tree's library (v4.5, ADR-0101).

What ``earlier_suite_v4_4.py`` did of v4.3.0 this does of v4.4.0, by the same code: it exports the
tag, puts this tree's ``alphalab`` where that release's was, and runs its unit, integration and
regression tests. Each that does not hold must have a reason in :data:`EXPECTED`, and each
expected not to hold must not::

    python docs/audit/scripts/earlier_suite_v4_5.py           # run, and held to the record
    python docs/audit/scripts/earlier_suite_v4_5.py --write   # run, and kept as the record

``docs/audit/earlier_suite_v4_5.json`` is the record: it names each test that does not hold and
keeps no total of them. It needs the tag, pytest, and some minutes on eight cores. It is no part
of the suite, which a clone without tags runs; the release gate's operator runs it.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Final


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"{name}_of_v4_5", Path(__file__).with_name(f"{name}.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


#: The code that asks, and how it counts: v4.4's, asked of another release.
ASKS: Final = _load("earlier_suite_v4_4")
ROOT: Final = ASKS.ROOT
RELEASE: Final = "v4.4.0"
RECORD: Final = ROOT / "docs" / "audit" / "earlier_suite_v4_5.json"

#: Why a test of v4.4.0's does not hold here: the kind of reason, how many do not for it, and which.
EXPECTED: Final[dict[str, tuple[str, int, tuple[str, ...]]]] = {
    "states the package's version, or a file that names it": (
        "grown",
        13,
        (
            "*/test_package_metadata.py::test_the_declared_version_is_the_release_version",
            "*/test_one_version_source.py::test_the_changelog_leads_with_this_version",
            "*/test_release_certification.py::*certificate*",
            "*/test_release_preflight.py::test_push_and_pull_request_runs_require_the_release*",
            "*/test_release_preflight.py::test_the_candidate_s_release_is_*",
            "*/test_release_preflight.py::test_this_release_identity_agrees_everywhere",
            "*/test_schema_upgrades_v4_4_0.py::test_another_hosts_maths_library_*",
            "*/test_schema_upgrades_v4_4_0.py::test_this_build_writes_the_set_again_*",
        ),
    ),
    "states the public names v4.4.0 had; every one is held by the manifest's history": (
        "grown",
        35,
        (
            "*/test_public_api_manifest.py::*",
            "*/test_api_changes_are_in_the_changelog.py::*",
            "*/test_a_released_call_is_still_accepted.py::test_this_releases_record_is_*",
        ),
    ),
    "states a format's newest version, which is written only when something needs it": (
        "grown",
        34,
        (
            "*/test_allocation_snapshot.py::test_capture_declares_the_version",
            "*/test_allocation_snapshot.py::test_the_*constant*",
            "*/test_capital_divided_during_a_run.py::test_a_divided_run_is_written_*",
            "*/test_dataset_identity_survives_a_run.py::test_neither_identity_enters_*",
            "*/test_documented_schemas_are_current.py::*",
            "*/test_every_order_is_told_of_to_its_end.py::test_news_still_to_tell_*",
            "*/test_fx_valuation.py::test_the_pipeline_config_carries_no_rate_table",
            "*/test_lifecycle_schema_is_not_an_alias.py::*",
            "*/test_oms_snapshot_schema.py::*",
            "*/test_overnight_compounding.py::test_a_registry_is_written_at_version_5_*",
            "*/test_pipeline_snapshot.py::*",
            "*/test_portfolio_snapshot.py::test_the_snapshot_declares_its_schema_version",
            "*/test_portfolio_snapshot_schema_2.py::test_the_portfolio_snapshot_declares_*",
            "*/test_run_runtime_boundary.py::test_the_pipeline_schema_does_not_move",
            "*/test_run_state_store.py::test_no_existing_snapshot_schema_moved",
            "*/test_schema_upgrades.py::test_a_v3_9_*",
            "*/test_schema_upgrades_v3_11.py::test_a_v3_11_*",
            "*/test_schema_upgrades_v4_4_0.py::test_the_newest_version_of_every_format_is_frozen",
            "*/test_sector_classification_*::test_a_payload_carrying_a_null_sector_still_restores",
            "*/test_settlement_multi_currency.py::test_the_payload_records_each_currency_*",
            "*/test_shared_names_stay_distinct.py::test_the_three_new_states_*",
            "*/test_snapshot_defaults_are_v43s.py::test_each_default_is_*",
            "*/test_strategy_context_visibility.py::test_the_context_is_not_added_*",
            "*/test_strategy_state_continuation.py::test_the_*",
            "*/test_v21[67]_capabilities.py::test_no_capability_moved_another_ones_boundary",
            "*/test_whole_nanosecond_payloads.py::test_the_pipeline_inside_a_run_declares_its_own",
        ),
    ),
    "states every field, kind, tag or edge there was, and there are more": (
        "grown",
        20,
        (
            "*/test_a_run_is_asked_only_about_what_it_declares.py::test_an_instruction_allocation_is_handed_*",
            "*/test_allocation_semantics.py::test_an_intent_is_a_delta_by_construction",
            "*/test_every_order_is_told_of_to_its_end.py::test_news_of_nothing_the_run_holds_is_refused*",
            "*/test_fx_rate_feed.py::test_a_restore_reconnects_nothing",
            "*/test_persisted_enum_names.py::*",
            "*/test_strategy_context_contracts.py::*",
            "*/test_typed_strategy_configuration.py::test_no_class_of_ours_*",
            "*/test_v3?_invariants.py::*",
            "*/test_damaged_terms.py::test_the_sweep_damages_every_kind_there_is",
        ),
    ),
    "reads AlphaLab's own source, or calls a function it keeps to itself": (
        "source",
        21,
        (
            "*/test_sector_classification_*::test_the_runtime_reads_the_registry_*",
            "*/test_spine_batch_and_fill_fut054.py::test_a_batch_nets_to_what_*",
            "*/test_spine_states_constructed_fut054.py::test_arguments_it_cannot_take_*",
            "*/test_the_gate_keeps_what_orders_commit.py::*",
        ),
    ),
    "charges a future its commission on one of the fifty units it is (V45-F01)": (
        "corrected",
        2,
        ("*/test_provenance_end_to_end.py::*",),
    ),
    "refuses an instant before 1970 (V45-F24)": (
        "corrected",
        10,
        (
            "*/test_allocation.py::test_validation_rejects_negative_timestamp",
            "*/test_spine_questions_fut054.py::test_an_instant_that_is_not_one_is_refused*",
        ),
    ),
    "stops a run at a fill its account cannot pay for (V45-F49)": (
        "corrected",
        5,
        (
            "*/test_a_fee_is_owed.py::test_a_purchase_paid_in_cash_pays_its_fee_with_it",
            "*/test_a_purchase_pays_for_all_it_buys.py::test_a_cover_accepted_after_a_purchase_*",
            "*/test_an_account_on_margin.py::*",
            "*/test_pending_cash_by_date.py::test_a_fill_beyond_what_the_book_can_pay_*",
        ),
    ),
    "refuses what v4.5 takes: a package with a price (V45-F25), a holding that answers for no "
    "margin (V45-F69), a margin model of a caller's own (V45-F72), a week that changes (V45-F08), "
    "a queue a strategy keeps (V45-F48)": (
        "grown",
        5,
        (
            "*/test_package_intents.py::test_a_package_that_cannot_be_traded_is_refused_whole*",
            "*/test_margin_and_liquidation.py::test_terms_that_cannot_hold_are_refused*",
            "*/test_portfolio_margin.py::test_a_declared_model_round_trips_*",
            "*/test_venue_packs.py::test_what_a_pack_cannot_state_*",
            "*/test_typed_form.py::test_a_value_with_no_form_is_refused_*",
        ),
    ),
    "stops a run at a merger for what the book is short of (V45-F52), or at a fixing no deal "
    "needs (V45-F62)": (
        "corrected",
        2,
        (
            "*/test_holding_exchanges.py::test_a_leg_the_book_holds_the_other_side_of_is_refused",
            "*/test_ndf_settlement.py::test_a_fixing_the_deal_cannot_be_settled_by_*",
        ),
    ),
}

vars(ASKS).update(RELEASE=RELEASE, RECORD=RECORD, EXPECTED=EXPECTED)
adds_up, reasons, totals = ASKS.adds_up, ASKS.reasons, ASKS.totals
stated, stated_shortly, stated_in_full = ASKS.stated, ASKS.stated_shortly, ASKS.stated_in_full


def main(arguments: Sequence[str] | None = None) -> int:
    """The same run, of this release's questions."""

    result: int = ASKS.main(arguments)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
