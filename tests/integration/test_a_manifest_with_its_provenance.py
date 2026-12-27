"""One call files a run with everything it was produced from (v4.4, ledger FUT-042, ADR-0052).

A manifest that ``manifest_for_run`` makes names the instrument registry a run held by type
alone, so two experiments under different terms whose records agree share one. Recording the
registry there would file a run already on file a second time under another id.
``manifest_with_provenance`` is a call of its own that leaves nothing out.

The run is example 72's multi-asset composition, which holds a registry and is given a
schedule of delivered observations.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, BacktestResult, RunSchedule, run_provenance
from alphalab.backtesting.provenance import ProvenanceError, verify_provenance
from alphalab.data.transforms import TransformCitation
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.registry import declare_trading_controls
from alphalab.lifecycle import (
    ManifestedRun,
    RerunOutcome,
    assess_reproducibility,
    manifest_for_run,
    manifest_gaps,
    manifest_with_provenance,
    running_build,
    running_engine,
    verify_manifest,
)
from alphalab.lifecycle.exceptions import LifecycleInputError
from alphalab.persistence import deserialize, serialize
from tests.unit.lifecycle import test_reproducibility as reproducibility
from tests.unit.lifecycle.evidence_harness import fingerprint, ingest

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "72_compose_a_multi_asset_strategy.py"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_72_filed", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def data(example: ModuleType) -> Any:
    return example.inputs()


@pytest.fixture(scope="module")
def result(example: ModuleType, data: Any) -> BacktestResult:
    run: BacktestResult = example.run(data)
    return run


def filed(example: ModuleType, data: Any, result: BacktestResult, **given: Any) -> ManifestedRun:
    given.setdefault("schedule", data.schedule())
    return manifest_with_provenance(
        result, data.prices, example.fingerprint(data), running_engine(), build=running_build(),
        **given,
    )  # fmt: skip


def test_it_is_the_manifest_that_records_the_registry_and_cites_the_provenance(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    made = filed(example, data, result)
    provenance = run_provenance(result, schedule=data.schedule())
    assert made.provenance == provenance and verify_provenance(result, provenance, data.schedule())
    assert made.manifest == manifest_for_run(
        result, data.prices, example.fingerprint(data), running_engine(), build=running_build(),
        schedule=data.schedule(), provenance=provenance, identity_version=2,
    )  # fmt: skip
    assert made.manifest.provenance_id == provenance.provenance_id
    assert made.manifest.instruments_digest == provenance.instruments_digest is not None
    assert verify_manifest(made.manifest) and manifest_gaps(made.manifest) == ()
    # And what the older call makes is what it made: named by type, under its own id.
    plain = example.manifest(data, result)
    assert plain.identity_version == 1 and plain.instruments_digest is None
    named = "names the instrument registry by type"
    of_registry = [each for each in assess_reproducibility(plain).findings if "registry" in each]
    assert of_registry, named
    assert not [e for e in assess_reproducibility(made.manifest).findings if "registry" in e]


def test_two_runs_under_other_terms_share_the_one_and_not_the_other(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    """A halt long after the run's end changes the terms it held, and nothing in its record."""

    config = example.run_config()
    later = TradingHalt(4e9, 4e9 + 60, asset_id=example.ACME.asset_id)
    terms = declare_trading_controls(config.pipeline.instruments, TradingControls(halts=(later,)))
    other = BacktestEngine.run(
        replace(config, pipeline=replace(config.pipeline, instruments=terms)),
        example.combined_market_dataset(data.prices), example.running(data), example.CONTEXTS,
        schedule=data.schedule(),
    )  # fmt: skip
    assert example.manifest(data, other) == example.manifest(data, result)
    one, two = filed(example, data, result), filed(example, data, other)
    assert one.manifest.result_id == two.manifest.result_id
    assert one.manifest.manifest_id != two.manifest.manifest_id
    assessed = assess_reproducibility(one.manifest, two.manifest)
    assert assessed.rerun is RerunOutcome.INPUTS_DIFFER


def test_a_rerun_reproduces_it_whichever_call_made_either(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    again = example.run(example.inputs())
    whole, plain = filed(example, data, result).manifest, example.manifest(data, result)
    for original in (whole, plain):
        rerun = filed(example, data, again).manifest
        assert assess_reproducibility(original, rerun).rerun is RerunOutcome.REPRODUCED


def test_a_schedule_the_run_refutes_is_refused(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    """Required, so that giving none is a statement; and a statement is held to the record."""

    with pytest.raises((ProvenanceError, LifecycleInputError)):
        filed(example, data, result, schedule=None)
    with pytest.raises((ProvenanceError, LifecycleInputError)):
        filed(example, data, result, schedule=RunSchedule())
    with pytest.raises(TypeError, match="schedule"):
        manifest_with_provenance(  # type: ignore[call-arg]
            result, data.prices, example.fingerprint(data), running_engine(), build=None
        )


def test_what_the_data_came_from_is_cited_and_when_it_was_filed_is_not_hashed(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    citation = TransformCitation("alphalab.futures.continuous.v1", "a" * 64)
    cited = filed(example, data, result, transforms=(citation,))
    assert cited.provenance.transforms == (citation,)
    assert cited.manifest.manifest_id != filed(example, data, result).manifest.manifest_id
    late, early = (filed(example, data, result, produced_at=at) for at in (2.0, 1.0))
    assert late.provenance.produced_at == 2.0
    assert late.manifest == early.manifest
    assert deserialize(serialize(late.manifest)) == deserialize(serialize(early.manifest))


def test_the_plan_that_worked_a_runs_orders_is_named() -> None:
    dataset = ingest()
    planned = reproducibility._algorithmic(dataset)

    def made(plan: Any) -> ManifestedRun:
        return manifest_with_provenance(
            planned, dataset, fingerprint(), running_engine(),
            build=running_build(), schedule=None, execution=plan,
        )  # fmt: skip

    plan = reproducibility.WINDOW_PLAN
    assert made(plan).manifest.execution_plan_id == plan.plan_id
    with pytest.raises(LifecycleInputError, match="no execution plan was given"):
        made(None)
