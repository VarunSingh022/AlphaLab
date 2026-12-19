"""S-08: an agent trained on dataset episodes, selected on 2021, read once on the lockbox (v4.3).

``examples/89_train_select_and_evaluate_a_reinforcement_learning_agent.py``
trains a cross-entropy agent on episodes of three equities and evaluates it
through the ledger. These tests hold it to the plan's S-08 and WS-16 items 13,
14 and 18:

* **The environment refuses limits it was not given** (GAP-46).
* **Every policy evaluated is a counted trial**: four configurations scored on
  2021 to November, and the selection reported on December 2021.
* **Every policy trains on 2015-2020 episodes alone**: its record names the
  environment it was trained on, and that environment's period ends with 2020.
* **The lockbox is held back from every trial and read once**: no trial's series
  reaches 2022; the read's does; a second read is refused.
* **Training seeds and artifacts are recorded**: each policy's record holds the
  seed of the trial that trained it, its bytes restore unchanged, the same seed
  retrains the same artifact, and a trial rerun reproduces its record.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.backtesting.episodes import EpisodeSpec
from alphalab.backtesting.exceptions import EpisodeError
from alphalab.lifecycle.designs import ExperimentError
from alphalab.lifecycle.experiments import (
    SequentialExecutor,
    TrialLedger,
    TrialOutcome,
    read_lockbox,
    rerun_trial,
)
from alphalab.model_registry.registry import ArtifactRef
from alphalab.reinforcement_learning.environment import TradingEnvConfig

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "89_train_select_and_evaluate_a_reinforcement_learning_agent.py"
YEAR_2021 = datetime(2021, 1, 1, tzinfo=UTC).timestamp()


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_89", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def searched(example: ModuleType) -> tuple[TrialLedger, Any]:
    ledger = example.ledger()
    return ledger, example.search(ledger)


def test_the_environment_refuses_limits_it_was_not_given(example: ModuleType) -> None:
    given = (
        example.MARKET, example.CONFIG, example.STRATEGY_ID, example.ASSETS, example.OBSERVATION,
        example.ACTIONS, (example.TRAINING[0], example.TRAINING[-1]), example.LENGTH,
        example.WARM_UP,
    )  # fmt: skip
    teaching = TradingEnvConfig(
        example.ASSETS[0], example.STRATEGY_ID, Decimal("10"), Decimal("1000000"), "USD"
    )
    unlimited = replace(
        example.CONFIG,
        pipeline=replace(example.CONFIG.pipeline, risk_limits=None),
    )
    for config, said in ((teaching, "GAP-46"), (unlimited, "RiskLimits")):
        with pytest.raises(EpisodeError, match=said):
            EpisodeSpec(given[0], config, *given[2:])  # type: ignore[arg-type]
    assert EpisodeSpec(*given).config is example.CONFIG


def test_every_policy_evaluated_is_a_counted_trial(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    ledger, record = searched
    trials = example.SPEC.trials()
    report = example.selected(record)
    assert len(trials) == 4 and record.counts.recorded == 5 == record.counts.completed
    for trial in (*trials, report):
        held = ledger.find(trial.trial_id)
        assert held is not None and held.outcome is TrialOutcome.COMPLETED
    assert record.selections == ((0, report.label),)


def test_every_policy_trains_on_2015_to_2020_episodes_alone(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    trained = example.environment((example.TRAINING[0], example.TRAINING[-1])).environment_id
    assert example.RECORDS and {r.environment_id for r in example.RECORDS.values()} == {trained}
    first, last = example.TRAINING[0], example.TRAINING[-1]
    assert datetime.fromtimestamp(first, UTC).year == 2015 and last < YEAR_2021
    for trial in example.SPEC.trials():
        assert trial.window.fit == example.TRAINING


def test_candidates_are_scored_on_2021_and_the_selection_reported_on_december(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    _, record = searched
    for trial in example.SPEC.trials():
        scored = trial.window.evaluate
        assert scored[0] >= YEAR_2021 and scored[-1] < example.DECEMBER
    report = example.selected(record)
    assert report.window.evaluate == tuple(
        session
        for session in example.SESSIONS
        if example.DECEMBER <= session < example.LOCKBOX_START
    )


def test_the_lockbox_is_held_back_from_every_trial_and_read_once(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    ledger, record = searched
    report = example.selected(record)
    for trial in (*example.SPEC.trials(), report):
        held = ledger.find(trial.trial_id)
        assert held is not None and held.series_id is not None
        instants, _ = ledger.series(held.series_id)
        assert instants[-1] < example.LOCKBOX_START
    read = read_lockbox(example.SPEC, example.RUNNERS, "s08", ledger, report)
    assert read.capture is not None
    assert read.capture.instants[-1] >= datetime(2023, 12, 1, tzinfo=UTC).timestamp()
    with pytest.raises(ExperimentError, match="has been read"):
        read_lockbox(example.SPEC, example.RUNNERS, "s08", ledger, report)


def test_each_policy_is_recorded_with_its_trials_seed_and_restores_unchanged(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    _, record = searched
    seeds = {trial.trial_seed for trial in (*example.SPEC.trials(), example.selected(record))}
    assert {each.seed for each in example.RECORDS.values()} == seeds
    for each in example.RECORDS.values():
        filed = example.STORE.get(ArtifactRef(uri=each.artifact_id))
        assert (
            example.restore_policy(example.LinearPolicy, example.STORE, each.artifact_id).capture()
            == filed
        )
        assert each.hyperparameters["population"] == example.POPULATION


def test_a_seed_retrains_its_artifact_and_another_seed_another(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    trial = example.SPEC.trials()[0]
    filed = next(each for each in example.RECORDS.values() if each.seed == trial.trial_seed)
    again = example.train(trial.configuration, example.TRAINING, trial.trial_seed)
    other = example.train(trial.configuration, example.TRAINING, trial.trial_seed + 1)
    assert again.artifact_id == filed.artifact_id != other.artifact_id


def test_a_trial_run_again_reproduces_its_record(
    example: ModuleType, searched: tuple[TrialLedger, Any]
) -> None:
    ledger, _ = searched
    trial = example.SPEC.trials()[1]
    rerun = rerun_trial(
        example.SPEC, example.RUNNERS, "s08", ledger, trial.trial_id, SequentialExecutor()
    )
    assert rerun.reproduced
