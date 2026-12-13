"""S-10's stress stage: a 12-scenario stress family recorded and reproduced; a book read by regime.

``examples/90_stress_a_strategy_and_read_it_by_regime.py`` runs a rotation
strategy over twelve declared scenarios through the ledger. These tests hold it
to the plan's WS-18 items 13, 14 and 18 and ADR-0078:

* **Every scenario is an experiment of its own**, its one trial completed, its
  parent the base experiment.
* **The family reproduces byte for byte** on a new ledger.
* **Each trial ran over its own stressed data**, and the ledger refuses the base
  data for a scenario's experiment, as it refuses any other experiment's.
* **The stresses move outcomes**, and a schedule's stress leaves the records as
  they were.
* **A family runs in this process**, over the base experiment's own data.
* **The book is read regime by regime** under estimated regimes, the report
  reproducible.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.lifecycle.designs import ExperimentError
from alphalab.lifecycle.experiments import (
    SequentialExecutor,
    SpawnExecutor,
    TrialLedger,
    TrialOutcome,
    dataset_identity,
    run_experiment,
)
from alphalab.lifecycle.stress import (
    ScenarioRecord,
    StressFamily,
    StressFamilyRecord,
    run_stress_family,
    scenario_experiment,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.scenario import PriceGap, StressScenario
from tests.integration import experiment_workload as workload

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "90_stress_a_strategy_and_read_it_by_regime.py"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_90", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def stressed(example: ModuleType) -> tuple[TrialLedger, StressFamilyRecord]:
    trials = example.ledger()
    return trials, example.stress(trials)


def test_every_scenario_is_an_experiment_of_its_own_its_trial_completed(
    example: ModuleType, stressed: tuple[TrialLedger, StressFamilyRecord]
) -> None:
    trials, record = stressed
    assert len(record.scenarios) == 12 == len(example.FAMILY.scenarios)
    assert record.base_experiment_id == example.SPEC.experiment_id
    assert len({each.experiment_id for each in record.scenarios}) == 12
    for scenario, each in zip(example.FAMILY.scenarios, record.scenarios, strict=True):
        assert (each.scenario, each.completed, each.recorded) == (scenario.name, 1, 1)
        child, _, _ = scenario_experiment(example.SPEC, scenario, example.MARKET, example.SCHEDULE)
        assert child.experiment_id == each.experiment_id
        assert child.parent_id == example.SPEC.experiment_id
        (trial,) = child.trials()
        held = trials.find(trial.trial_id)
        assert held is not None and held.outcome is TrialOutcome.COMPLETED


def test_the_family_reproduces_byte_for_byte_on_a_new_ledger(
    example: ModuleType, stressed: tuple[TrialLedger, StressFamilyRecord]
) -> None:
    _, record = stressed
    again = example.stress(example.ledger())
    assert again == record
    assert again.family_record_id == record.family_record_id


def test_each_trial_ran_over_its_own_stressed_data_and_the_base_data_is_refused_for_it(
    example: ModuleType, stressed: tuple[TrialLedger, StressFamilyRecord]
) -> None:
    seen = set()
    for scenario in example.FAMILY.scenarios:
        child, data, schedule = scenario_experiment(
            example.SPEC, scenario, example.MARKET, example.SCHEDULE
        )
        assert child.dataset == dataset_identity(data) and child.schedule == schedule.binding
        seen.add((data.dataset_id, schedule.binding))
    assert len(seen) == 12, "every scenario's data is its own"
    gap = example.FAMILY.scenarios[1]
    child, _, _ = scenario_experiment(example.SPEC, gap, example.MARKET, example.SCHEDULE)
    trials = example.ledger()
    refused = run_experiment(child, example.RUNNERS, "s10", trials, example.SequentialExecutor())
    assert refused.counts.recorded == 1 and refused.counts.completed == 0
    (trial,) = child.trials()
    held = trials.find(trial.trial_id)
    assert held is not None and held.outcome is TrialOutcome.REFUSED
    assert f"the dataset is not {child.dataset.dataset_id}" in held.diagnostics


def test_the_stresses_move_outcomes_and_a_schedules_stress_leaves_the_records(
    example: ModuleType, stressed: tuple[TrialLedger, StressFamilyRecord]
) -> None:
    trials, _ = stressed
    base = example.series(trials, "base")
    moved = [
        name
        for name in (s.name for s in example.FAMILY.scenarios[1:])
        if example.series(trials, name) != base
    ]
    assert len(moved) == 11
    cut = next(s for s in example.FAMILY.scenarios if s.name == "argon-dividend-cut")
    _, data, schedule = scenario_experiment(example.SPEC, cut, example.MARKET, example.SCHEDULE)
    assert data is example.MARKET and schedule.binding != example.SCHEDULE.binding


def test_a_family_runs_in_this_process_over_the_base_experiments_own_data(
    example: ModuleType,
) -> None:
    spawned: Any = SpawnExecutor("examples.ninety:DEFINITION", 1, None)
    with pytest.raises(ExperimentError, match="SequentialExecutor"):
        run_stress_family(
            example.SPEC, example.FAMILY, example.RUNNERS, "s10", example.ledger(), spawned,
            dataset=example.MARKET, schedule=example.SCHEDULE,
        )  # fmt: skip
    other = example.MarketDataset("other", example.MARKET.records[:-3])
    with pytest.raises(ExperimentError, match="the experiment's"):
        run_stress_family(
            example.SPEC, example.FAMILY, example.RUNNERS, "s10", example.ledger(),
            example.SequentialExecutor(), dataset=other, schedule=example.SCHEDULE,
        )  # fmt: skip
    with pytest.raises(ExperimentError, match="schedule is not the one"):
        run_stress_family(
            example.SPEC, example.FAMILY, example.RUNNERS, "s10", example.ledger(),
            example.SequentialExecutor(), dataset=example.MARKET, schedule=example.RunSchedule.of(),
        )  # fmt: skip


def test_a_scenarios_record_counts_its_completed_trials_apart_from_its_recorded_ones() -> None:
    """The reference experiment's trials fail in every way a trial can: a scenario records each."""

    reference = workload.spec()
    at = workload.DATASET.records[30].timestamp
    family = StressFamily(
        "reference", (StressScenario("dip", (PriceGap(workload.ASSET_ID, at, Decimal("-0.05")),)),)
    )
    trials = TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))
    record = run_stress_family(
        reference, family, workload.REGISTRY, "reference", trials, SequentialExecutor(),
        dataset=workload.DATASET, schedule=EMPTY_SCHEDULE,
    )  # fmt: skip
    (scenario,) = record.scenarios
    assert scenario.recorded == len(reference.trials())
    assert 0 < scenario.completed < scenario.recorded


def test_a_familys_identity_covers_every_scenarios_record() -> None:
    one = ScenarioRecord("dip", "a" * 64, "base+aaaaaaaaaaaa", "e" * 64, "f" * 64, 1, 1)
    named = StressFamilyRecord("family", "b" * 64, (one,)).family_record_id
    others = [
        StressFamilyRecord("family", "b" * 64, (replace(one, experiment_record_id="0" * 64),)),
        StressFamilyRecord("family", "b" * 64, (replace(one, experiment_id="0" * 64),)),
        StressFamilyRecord("family", "b" * 64, (replace(one, scenario_id="0" * 64),)),
        StressFamilyRecord("family", "b" * 64, (replace(one, scenario="other"),)),
        StressFamilyRecord("family", "0" * 64, (one,)),
        StressFamilyRecord("other", "b" * 64, (one,)),
    ]
    ids = {other.family_record_id for other in others}
    assert named not in ids and len(ids) == len(others)


def test_the_book_is_read_regime_by_regime_under_estimated_regimes(
    example: ModuleType, stressed: tuple[TrialLedger, StressFamilyRecord]
) -> None:
    trials, _ = stressed
    labels: dict[float, str] = example.index_regimes()
    turbulent = {
        session: example.QUARTERS[index // 63] is example.TURBULENT
        for index, session in enumerate(example.SESSIONS)
    }
    agree = sum((labels[t] == "turbulent") is turbulent[t] for t in labels) / len(labels)
    assert agree > 0.9, "the filtered states recover the quarters the market was built with"
    _, fit = example.index_fit()
    estimate = fit.estimate.parameters
    assert estimate["state_1_variance"] > 4 * estimate["state_2_variance"]
    instants, returns = example.series(trials, "base")
    report: Any = example.by_regime(instants, returns, labels)
    assert report.periods + report.unlabelled == len(returns)
    assert sum(regime.periods for regime in report.regimes) == report.periods
    assert {regime.label for regime in report.regimes} == {"turbulent", "calm"}
    assert example.by_regime(instants, returns, labels).report_id == report.report_id
    stressed_returns = example.series(trials, "boron-gap-down-30")
    other = example.by_regime(*stressed_returns, labels)
    assert other.report_id != report.report_id
