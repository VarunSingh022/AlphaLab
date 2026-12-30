"""Smoke check for an *installed* AlphaLab distribution (ledger TST-003).

Run with an interpreter whose environment holds the built wheel or sdist and
nothing else, from a directory outside the source tree::

    python /path/to/tests/installed_smoke.py 3.11.0

It checks what the test suite cannot, because the suite runs against the source
tree: that the distribution carries every module the source has, that it reports
the version it was built as, that it ships its type marker, that importing any
of it warns about nothing, and that a backtest runs end to end from it. CI runs
it against the wheel and against the sdist, each in a fresh virtual environment.

Since v4.0 it also checks what an application depending on the release relies
on (``docs/INTEGRATION.md``): ``pip check`` finds nothing broken, the
distribution declares no runtime requirement, every name the public-API
manifest records is present with the binding it records, and the examples run
with every socket operation refused -- the engine needs no network. Since v4.1
it runs ``tests/consumer_contract.py`` too: the contract an application such as
iluvtrade builds on, exercised through public names against the artifact.

Not collected by pytest (the name does not start with ``test_``): against the
source tree it would prove nothing.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import json
import pkgutil
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any

SOURCE_TREE = Path(__file__).resolve().parents[1]

#: The examples run against the installed artifact, in the order they run.
EXAMPLES = (
    "11_unified_backtest.py",
    "70_build_a_strategy.py",
    "71_pause_and_resume_a_replay.py",
    "72_compose_a_multi_asset_strategy.py",
    "73_train_and_trade_a_model.py",
    "74_evaluate_an_execution_algorithm.py",
    "75_exercise_assign_and_deliver.py",
    "76_a_financed_long_short_book.py",
    "77_a_short_squeezed_by_its_lender.py",
    "78_a_tender_split_between_holders.py",
    "79_bid_into_a_reopening_auction.py",
    "80_a_ledgered_sweep.py",
    "81_search_train_and_trade_a_model.py",
    "82_research_execution_across_venues.py",
    "83_rebalance_a_factor_neutral_book.py",
    "84_carry_a_book_of_fx_forwards.py",
    "85_trade_a_duration_neutral_curve_book.py",
    "86_trade_a_global_futures_trend_and_carry.py",
    "87_delta_hedge_an_options_book_on_fitted_surfaces.py",
    "88_construct_a_currency_hedged_book_across_markets.py",
    "89_train_select_and_evaluate_a_reinforcement_learning_agent.py",
    "90_stress_a_strategy_and_read_it_by_regime.py",
    "91_run_trials_anywhere_one_record.py",
    "92_an_unanticipated_idea_in_a_lab_session.py",
    "93_a_live_session_told_of_a_halt_and_a_band.py",
    "94_a_passive_market_maker_on_replayed_depth.py",
    "95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py",
    "96_value_and_margin_forwards_before_they_settle.py",
    "97_buy_through_the_displayed_book.py",
    "98_keep_a_place_in_the_queue_order_by_order.py",
    "99_construct_within_limits_on_size.py",
    "100_read_rates_as_their_documents_write_them.py",
    "101_trade_on_a_feed_stamped_in_nanoseconds.py",
    "102_keep_a_strategys_settings_with_their_types.py",
    "103_restart_a_live_session.py",
    "104_move_capital_by_a_regime.py",
    "105_keep_a_leveraged_book_from_a_margin_call.py",
    "106_a_bracket_at_a_venue.py",
    "107_a_target_and_a_stop_that_are_one_order.py",
    "108_three_strategies_that_make_one_decision.py",
    "109_close_an_arbitrage_by_converting.py",
    "110_an_option_when_oil_is_worth_less_than_nothing.py",
    "111_swap_one_currency_for_another.py",
    "112_sell_variance_and_settle_at_what_was_realized.py",
    "113_pay_a_run_from_the_files_that_say_so.py",
    "114_train_a_network_file_it_and_trade_it.py",
)


def _numbered(names: tuple[str, ...]) -> str:
    """The examples' numbers as runs, ``11 and 70 to 88``, so the summary follows the list."""

    runs: list[list[int]] = []
    for number in (int(name.split("_", 1)[0]) for name in names):
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    parts = [str(low) if low == high else f"{low} to {high}" for low, high in runs]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _source_modules() -> set[str]:
    """Every module the source tree defines, by dotted name."""

    package = SOURCE_TREE / "alphalab"
    names = set()
    for path in package.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(SOURCE_TREE).with_suffix("")
        parts = relative.parts[:-1] if relative.name == "__init__" else relative.parts
        names.add(".".join(parts))
    return names


def _check_public_api() -> int:
    """Every name ``docs/api/public_api.json`` records, present in the installed package.

    Each binding is recomputed with the manifest generator's own ``describe``, so
    a name that is present but re-signed fails as surely as one that is absent.
    """

    spec = importlib.util.spec_from_file_location(
        "installed_smoke_manifest", SOURCE_TREE / "docs" / "api" / "generate_public_api.py"
    )
    assert spec is not None and spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    manifest = json.loads(
        (SOURCE_TREE / "docs" / "api" / "public_api.json").read_text(encoding="utf-8")
    )
    names = 0
    for module_name, exports in manifest["packages"].items():
        module = importlib.import_module(module_name)
        for name, binding in exports.items():
            assert hasattr(module, name), f"{module_name}.{name} is missing from the distribution"
            found = generator.describe(getattr(module, name))
            assert found == binding, f"{module_name}.{name} is {found}, the manifest says {binding}"
            names += 1
    return names


def _refuse_the_network(event: str, args: tuple[Any, ...]) -> None:
    if event.startswith(("socket.", "http.client.connect", "urllib.Request", "ssl.")):
        raise PermissionError(f"the installed package reached for the network: {event}")


def main(expected_version: str) -> None:
    checked = subprocess.run(
        [sys.executable, "-m", "pip", "check"], capture_output=True, text=True, check=False
    )
    assert checked.returncode == 0, f"pip check: {checked.stdout}{checked.stderr}"

    import alphalab

    location = Path(alphalab.__file__).resolve()
    assert SOURCE_TREE not in location.parents, (
        f"alphalab was imported from the source tree ({location}), not from the "
        "installed distribution; run this from outside the checkout"
    )

    assert alphalab.__version__ == expected_version, (
        f"the package reports {alphalab.__version__!r}, expected {expected_version!r}"
    )
    installed = importlib.metadata.version("alphalab")
    assert installed == expected_version, (
        f"the installed metadata says {installed!r}, expected {expected_version!r}"
    )
    assert (location.parent / "py.typed").is_file(), "the distribution lacks py.typed"
    runtime = [
        requirement
        for requirement in importlib.metadata.requires("alphalab") or []
        if "extra ==" not in requirement
    ]
    assert not runtime, f"the distribution declares runtime requirements: {runtime}"

    imported = {"alphalab"}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for info in pkgutil.walk_packages(alphalab.__path__, "alphalab."):
            importlib.import_module(info.name)
            imported.add(info.name)

    missing = _source_modules() - imported
    assert not missing, f"the distribution lacks modules the source has: {sorted(missing)}"
    extra = imported - _source_modules()
    assert not extra, f"the distribution carries modules the source does not: {sorted(extra)}"

    public = _check_public_api()

    # End to end, from the installed package: the unified backtest example,
    # which drives a dataset through strategy, allocation, risk, OMS,
    # execution and portfolio, and checks a replay against the backtest; and
    # (v4.0) the strategy-building acceptance example, which ingests data,
    # starts a strategy through the public helpers, checks every fill against
    # arithmetic done by hand, refuses invalid input and continues a run from
    # its snapshot byte for byte.
    # (v4.0) with the network refused: an audit hook stays for the process.
    sys.addaudithook(_refuse_the_network)
    sys.path.insert(0, str(SOURCE_TREE / "examples"))
    # (v4.1) and the replay paused, kept in a file store, restored and resumed.
    # (v4.1.1) and the multi-asset acceptance scenario: two datasets combined,
    # sentiment and macro releases delivered at their availability, a hedge in
    # a future, a manifest, a replay paused and resumed, a run stored and
    # continued -- every name it imports, from the installed artifact; a
    # model fitted before a boundary and traded after it; and one decision
    # executed by four algorithms in children, measured and replayed; and an
    # option's whole life -- exercised early, delivered, settled -- on a
    # declared market's calendar; and a financed long-short book on a broker's,
    # a venue's and an issuer's declared terms; and a short squeezed by its
    # lender's recall, through a halt and its reopening auction; and a tender
    # split between holders, prorated, its payment delayed and corrected; and
    # (phase 5) a bid into a reopening auction from the venue's indications;
    # and (v4.3) a ledgered sweep, its trials run in spawned workers that refuse
    # the network, every trial counted, one record reproduced and the lockbox
    # read once; and (v4.3, S-07) a model searched by successive halving through
    # the ledger, trained on what was known before the lockbox, and traded by its
    # artifact.
    for name in EXAMPLES:
        # Loaded as a module, registered first: a dataclass with postponed
        # annotations looks its module up in sys.modules while it is built.
        spec = importlib.util.spec_from_file_location(
            f"installed_smoke_{name[:2]}", (SOURCE_TREE / "examples" / name)
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        run = module.main
        assert callable(run)
        run()

    # (v4.1) The engine contract an application relies on (docs/INTEGRATION.md),
    # through public names, against this installed artifact -- a replay paused in
    # one process and resumed in another included.
    spec = importlib.util.spec_from_file_location(
        "consumer_contract", SOURCE_TREE / "tests" / "consumer_contract.py"
    )
    assert spec is not None and spec.loader is not None
    contract = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = contract
    spec.loader.exec_module(contract)
    contract.main(expected_version)

    print(
        f"installed alphalab {installed} at {location.parent}: pip check clean, no runtime "
        f"requirement, {len(imported)} modules, {public} public names as the manifest records, "
        f"py.typed present, examples {_numbered(EXAMPLES)} and the consumer contract ran with "
        "the network refused"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: installed_smoke.py EXPECTED_VERSION")
    main(sys.argv[1])
