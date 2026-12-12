"""Stress families as experiments: one experiment a scenario, every trial counted (v4.3, ADR-0078).

A stress family measures one experiment over paths it never saw. Each
:class:`~alphalab.scenario.paths.StressScenario` is applied to the base
experiment's dataset and schedule (:func:`alphalab.backtesting.stress.stressed`),
and the experiment is run again over the result as an experiment of its own: the
base spec with the stressed dataset's identity, the stressed schedule's binding,
and the base experiment's id as its parent. Its runner is the base runner, its
inputs carrying the stressed data in place of the base's. The ledger's refusals
are unchanged, so every trial is held to its scenario exactly.

::

    family = StressFamily("drawdowns", (StressScenario("base", ()), gap, drought))
    record = run_stress_family(
        spec,
        family,
        registry,
        "runner",
        ledger,
        SequentialExecutor(),
        dataset=data,
        schedule=schedule,
    )
    record.family_record_id, record.scenarios[1].experiment_record_id

A :class:`StressFamilyRecord` names the base experiment, every scenario's id and
every scenario experiment's record; its identity digests them all, so a family
run again reproduces it byte for byte.

The trials run in this process. A scenario's runner is the base runner over the
stressed data, which a spawned worker cannot rebuild from the runner's name, so a
family takes a :class:`~alphalab.lifecycle.experiments.SequentialExecutor`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import Final

from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.schedule import RunSchedule
from alphalab.backtesting.stress import stressed
from alphalab.lifecycle.designs import ExperimentError
from alphalab.lifecycle.experiments import (
    ExperimentSpec,
    RunnerRegistry,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialSpec,
    dataset_identity,
    run_experiment,
)
from alphalab.scenario.paths import StressScenario

__all__ = [
    "STRESS_FAMILY_SCHEME",
    "ScenarioRecord",
    "StressFamily",
    "StressFamilyRecord",
    "run_stress_family",
    "scenario_experiment",
]

#: The scheme a stress family record's identity is a digest under.
STRESS_FAMILY_SCHEME: Final = "alphalab-stress-family-v1"


@dataclass(frozen=True, slots=True)
class StressFamily:
    """A named family of scenarios, each run as an experiment of its own.

    Attributes:
        name: The family's name.
        scenarios: Its scenarios, their names unique; a scenario with no
            stresses runs the base path itself.
    """

    name: str
    scenarios: tuple[StressScenario, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ExperimentError(f"StressFamily.name is text, got {self.name!r}.")
        if (
            not isinstance(self.scenarios, tuple)
            or not self.scenarios
            or not all(isinstance(scenario, StressScenario) for scenario in self.scenarios)
        ):
            raise ExperimentError(
                f"StressFamily.scenarios is a tuple of StressScenario, got {self.scenarios!r}."
            )
        names = [scenario.name for scenario in self.scenarios]
        if len(set(names)) != len(names):
            raise ExperimentError(f"A family's scenario names are unique, got {names!r}.")


@dataclass(frozen=True, slots=True)
class ScenarioRecord:
    """One scenario of a family, as the ledger recorded its experiment.

    Attributes:
        scenario: The scenario's name.
        scenario_id: Its identity.
        dataset_id: The stressed dataset's id.
        experiment_id: The scenario experiment's identity.
        experiment_record_id: Its record's identity.
        completed: How many of its trials completed.
        recorded: How many were recorded.
    """

    scenario: str
    scenario_id: str
    dataset_id: str
    experiment_id: str
    experiment_record_id: str
    completed: int
    recorded: int


@dataclass(frozen=True, slots=True)
class StressFamilyRecord:
    """What a stress family left: the base experiment, and every scenario's record.

    Attributes:
        family: The family's name.
        base_experiment_id: The experiment every scenario re-runs.
        scenarios: One record per scenario, in the family's order.
    """

    family: str
    base_experiment_id: str
    scenarios: tuple[ScenarioRecord, ...]

    @property
    def family_record_id(self) -> str:
        """SHA-256 of the family, the base experiment and every scenario's record."""

        text = json.dumps(
            {
                "base_experiment_id": self.base_experiment_id,
                "family": self.family,
                "scenarios": [
                    [s.scenario, s.scenario_id, s.experiment_id, s.experiment_record_id]
                    for s in self.scenarios
                ],
                "scheme": STRESS_FAMILY_SCHEME,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        return hashlib.sha256(text.encode("ascii")).hexdigest()


def scenario_experiment(
    spec: ExperimentSpec, scenario: StressScenario, dataset: MarketDataset, schedule: RunSchedule
) -> tuple[ExperimentSpec, MarketDataset, RunSchedule]:
    """The scenario's experiment, and the stressed dataset and schedule it runs over."""

    data, timed = stressed(dataset, schedule, scenario)
    child = replace(
        spec,
        name=f"{spec.name}/{scenario.name}",
        dataset=dataset_identity(data),
        schedule=timed.binding,
        parent_id=spec.experiment_id,
    )
    return child, data, timed


def run_stress_family(
    spec: ExperimentSpec,
    family: StressFamily,
    registry: RunnerRegistry,
    runner: str,
    ledger: TrialLedger,
    executor: SequentialExecutor,
    *,
    dataset: MarketDataset,
    schedule: RunSchedule,
) -> StressFamilyRecord:
    """Run ``spec`` over every scenario of ``family``, each as its own experiment, and record them.

    ``dataset`` and ``schedule`` are the base experiment's own; the runner
    builds its inputs as for the base, and each scenario's stressed data take
    their place.

    Raises:
        ExperimentError: If ``dataset`` or ``schedule`` is not the experiment's,
            ``runner`` is not in ``registry``, or ``executor`` would run trials
            in another process.
    """

    if not isinstance(family, StressFamily):
        raise ExperimentError(f"A stress family is a StressFamily, got {family!r}.")
    if type(executor) is not SequentialExecutor:
        raise ExperimentError(
            "A stress family runs its trials in this process: a scenario's runner is the base "
            "runner over the stressed data, which a worker cannot rebuild from its name. Pass a "
            "SequentialExecutor."
        )
    if dataset_identity(dataset) != spec.dataset:
        raise ExperimentError(f"The dataset is not {spec.dataset.dataset_id}, the experiment's.")
    if schedule.binding != spec.schedule:
        raise ExperimentError("The schedule is not the one the experiment binds.")
    base = registry.runner(runner)
    records = []
    for scenario in family.scenarios:
        child, data, timed = scenario_experiment(spec, scenario, dataset, schedule)

        def stressed_runner(
            trial: TrialSpec, data: MarketDataset = data, timed: RunSchedule = timed
        ) -> TrialInputs:
            inputs: TrialInputs = base(trial)
            return replace(inputs, dataset=data, schedule=timed)

        done = run_experiment(
            child, RunnerRegistry().register(runner, stressed_runner), runner, ledger, executor
        )
        records.append(
            ScenarioRecord(
                scenario=scenario.name,
                scenario_id=scenario.scenario_id,
                dataset_id=data.dataset_id,
                experiment_id=child.experiment_id,
                experiment_record_id=done.experiment_record_id,
                completed=done.counts.completed,
                recorded=done.counts.recorded,
            )
        )
    return StressFamilyRecord(family.name, spec.experiment_id, tuple(records))
