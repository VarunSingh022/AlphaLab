"""An experiment built from the objects it runs over, and run through the session's ledger."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from alphalab.backtesting.capture import CaptureSpec
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.schedule import RunSchedule
from alphalab.common.registry import RunnerRegistry
from alphalab.instrument.snapshot import registry_digest
from alphalab.lab._session import LabError, Session
from alphalab.lifecycle.designs import ValidationDesign
from alphalab.lifecycle.experiments import (
    ExperimentDefinition,
    ExperimentRecord,
    ExperimentSpec,
    SequentialExecutor,
    TrialExecutor,
    TrialInputs,
    TrialLimits,
    TrialSpec,
    dataset_identity,
    read_lockbox,
    run_experiment,
)
from alphalab.lifecycle.stress import StressFamily, StressFamilyRecord, run_stress_family
from alphalab.research.walk_forward_optimization import ParameterSpace
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig
from alphalab.strategy.configuration import TypedConfiguration, declared_configuration
from alphalab.strategy.context import DiscardingLogger, FixedClock, context_factory
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.runtime import create_runtime, start_strategy

__all__ = ["Experiment", "experiment", "lockbox", "run", "stress"]

#: The one runner a ``lab`` experiment registers.
_RUNNER = "lab"


@dataclass(frozen=True, slots=True)
class Experiment:
    """An experiment and what runs its trials.

    Attributes:
        spec: The experiment, as :mod:`alphalab.lifecycle.experiments` states it.
        registry: The registry holding its runner.
        runner: The runner's name in it.
        data: The data every trial runs over.
        schedule: The schedule every trial is given.
    """

    spec: ExperimentSpec
    registry: RunnerRegistry
    runner: str
    data: MarketDataset
    schedule: RunSchedule

    @property
    def definition(self) -> ExperimentDefinition:
        """The experiment and its registry, as a spawned worker imports them.

        Defined at a module's top level, ``EXPERIMENT = lab.experiment(...)``, it is
        named to a :class:`~alphalab.lifecycle.experiments.SpawnExecutor` as
        ``"package.module:DEFINITION"`` with ``DEFINITION = EXPERIMENT.definition``.
        """

        return ExperimentDefinition(self.spec, self.registry)


def experiment(
    session: Session,
    *,
    name: str,
    fingerprint: str,
    idea: Callable[[Any], StrategyProtocol],
    configuration_type: type,
    space: ParameterSpace,
    data: MarketDataset,
    schedule: RunSchedule,
    config: RunConfig,
    subscriptions: Iterable[str],
    capture: CaptureSpec,
    retention: RetentionPolicy,
    validation: ValidationDesign,
    seed: int,
    limits: TrialLimits,
    parent: str | None,
) -> Experiment:
    """An experiment of ``idea`` over ``data``, its identities derived from what it runs.

    Each trial builds a strategy with ``idea(configuration)``, its candidate
    typed as ``configuration_type``, and starts it under the fingerprint's
    name, subscribed to ``subscriptions``, at the configuration's start. It
    runs under ``config`` over ``data`` and ``schedule``. The experiment states
    the session's hypothesis. Its identities are the ones the layers below
    derive from the same objects -- the dataset's identity, the schedule's
    binding, the instrument registry's digest, the execution assumptions -- so
    it is the experiment written by hand, with the same ``experiment_id``. A
    strategy whose class asks for a
    :class:`~alphalab.strategy.configuration.TypedConfiguration` is given its
    candidate as one (v4.4).

    Raises:
        LabError: If the fingerprint is not ``name@digest``, or ``config``
            declares no instrument registry.
        ExperimentError: As :class:`~alphalab.lifecycle.experiments.ExperimentSpec`
            refuses what it cannot hold.
    """

    if not isinstance(session, Session):
        raise LabError(f"An experiment belongs to a Session, got {session!r}.")
    strategy_id, at, _ = (
        fingerprint.partition("@") if isinstance(fingerprint, str) else ("", "", "")
    )
    if not strategy_id or not at:
        raise LabError(f"A fingerprint is 'name@digest', got {fingerprint!r}.")
    instruments = config.pipeline.instruments
    if instruments is None:
        raise LabError(
            "An experiment's run declares its instrument registry: its digest is identity."
        )
    topics = frozenset(subscriptions)
    start = config.start_timestamp
    contexts = context_factory(FixedClock(start), DiscardingLogger())

    def build(trial: TrialSpec) -> TrialInputs:
        strategy = idea(trial.configuration)
        typed = declared_configuration(strategy) is TypedConfiguration
        state = start_strategy(
            create_runtime(),
            strategy_id,
            strategy,
            config=TypedConfiguration.of(trial.configuration) if typed else trial.configuration,
            subscriptions=topics,
            at=start,
        )
        return TrialInputs(
            config=config,
            dataset=data,
            strategy_state=state,
            context_factory=contexts,
            schedule=schedule,
            observations=(),
        )

    spec = ExperimentSpec(
        name=name,
        hypothesis=session.hypothesis,
        strategy=fingerprint,
        configuration_type=configuration_type,
        space=space,
        dataset=dataset_identity(data),
        schedule=schedule.binding,
        instruments=registry_digest(instruments),
        execution=execution_assumptions(config.pipeline, config.fill_policy),
        capture=capture,
        retention=retention,
        validation=validation,
        seed=seed,
        parent_id=parent,
        limits=limits,
    )
    return Experiment(spec, RunnerRegistry().register(_RUNNER, build), _RUNNER, data, schedule)


def run(session: Session, experiment: Experiment, *, executor: TrialExecutor) -> ExperimentRecord:
    """Every trial of ``experiment`` run by ``executor`` and recorded in the session's ledger.

    A trial already recorded is not run again: running an experiment twice
    resumes it.
    """

    return run_experiment(
        experiment.spec, experiment.registry, experiment.runner, session.ledger, executor
    )


def lockbox(session: Session, experiment: Experiment, *, trial: TrialSpec) -> Any:
    """``trial``'s candidate over the whole data, the held-back records included: once.

    Raises:
        ExperimentError: If the experiment declares no lockbox, or its lockbox
            has been read and it is not a child that says why it reads again.
    """

    return read_lockbox(
        experiment.spec, experiment.registry, experiment.runner, session.ledger, trial
    )


def stress(
    session: Session, experiment: Experiment, *, family: StressFamily, executor: SequentialExecutor
) -> StressFamilyRecord:
    """``experiment`` run once per scenario of ``family``, each an experiment of its own.

    See :func:`~alphalab.lifecycle.stress.run_stress_family`: a family runs in
    this process.
    """

    return run_stress_family(
        experiment.spec,
        family,
        experiment.registry,
        experiment.runner,
        session.ledger,
        executor,
        dataset=experiment.data,
        schedule=experiment.schedule,
    )
