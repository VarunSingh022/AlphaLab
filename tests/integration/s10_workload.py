"""Plan scenario S-10, whole: an institutional multi-strategy book, end to end (M13).

S-10 is allocation, cross-strategy risk, rebalancing, path stress, certification,
and paper or live trading with delivered venue controls. Its acceptance: the
stress family is recorded and reproducible; a live halt delivered changes order
gating as announced. ``tests/integration/test_s10_end_to_end.py`` holds each.

The book is two strategies sharing one account, each with a budget of its own:
example 90's momentum rotation, and a rebalancer that holds the minimum-variance
book of the same three equities, rebalanced monthly. It runs over example 90's
market -- five years of three equities' daily bars, calm and turbulent quarters,
a declared dividend -- through example 90's twelve-scenario stress family, and,
for its live leg, in a live session against a paper venue that is told of a
halt during the run. Defined here, where the experiment's identity is stable.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import pairwise
from typing import Any

from alphalab.allocation.budget import CapitalBudget
from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.backtesting import RunConfig
from alphalab.common.order_terms import MARKET
from alphalab.common.registry import RunnerRegistry
from alphalab.lifecycle.experiments import (
    ExperimentSpec,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialSpec,
)
from alphalab.lifecycle.stress import StressFamilyRecord, run_stress_family
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExposureRange,
    MinimumVariance,
    SolverSettings,
    WeightBounds,
)
from alphalab.rebalancing import (
    CalendarTrigger,
    FixedCapital,
    Period,
    RebalanceExecution,
    RebalanceView,
    RebalancingStrategy,
)
from alphalab.strategy import BaseStrategy, StrategyContext
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor
from tests.regression.v4_3_0_workloads import module

#: Example 90, loaded once: its market, run, rotation, schedule and stress family.
EX90 = module("examples/90_stress_a_strategy_and_read_it_by_regime.py")

ROTATION = EX90.STRATEGY_ID
REBALANCER = "S10-MIN-VARIANCE"
#: Each strategy's own budget: half the account each.
BUDGET = EX90.START_CASH / 2
EQUITIES: tuple[str, ...] = EX90.EQUITIES
SETTINGS = SolverSettings(1e-9, 1e-9, 500)


@dataclass
class BarMinimumVariance:
    """The minimum-variance book of the equities priced at the slice, from their bars.

    Its covariance is the sample of the last ``lookback`` daily close-to-close
    returns the slice's context shows; it holds ``invested`` of its capital, at
    most ``cap`` in any one. It declines until each equity has that history.
    ``seen`` keeps each slice it stated a problem at.
    """

    lookback: int = 60
    cap: float = 0.6
    invested: float = 0.9
    seen: list[float] = field(default_factory=list)

    def problem(self, view: RebalanceView) -> ConstructionProblem | None:
        history = view.context.history
        closes = {
            asset: [bar.close for bar in history.bars(asset, limit=self.lookback + 1)]
            for asset in view.assets
        }
        if any(len(path) < self.lookback + 1 for path in closes.values()):
            return None
        self.seen.append(view.instant)
        assets = tuple(view.assets)
        returns = {
            asset: [float(b / a - 1) for a, b in pairwise(closes[asset])] for asset in assets
        }
        means = {asset: math.fsum(returns[asset]) / self.lookback for asset in assets}
        covariance = CovarianceMatrix.from_rows(
            assets,
            [
                [
                    math.fsum(
                        (x - means[a]) * (y - means[b])
                        for x, y in zip(returns[a], returns[b], strict=True)
                    )
                    / (self.lookback - 1)
                    for b in assets
                ]
                for a in assets
            ],
            currency="USD",
            period="1D",
            source="sample",
            observations=self.lookback,
        )
        constraints = ConstraintSet(
            ExposureRange.exactly(self.invested), WeightBounds(0.0, self.cap)
        )
        return ConstructionProblem(covariance, MinimumVariance(), constraints, SETTINGS)


def run_config() -> RunConfig:
    """Example 90's run, its budget split between the book's two strategies."""

    base: RunConfig = EX90.CONFIG
    cash = base.pipeline.starting_cash
    return replace(
        base,
        pipeline=replace(
            base.pipeline,
            budget=CapitalBudget(
                global_capital=cash,
                maximum_exposure=cash,
                cash_buffer=Decimal("0"),
                strategy_budgets={ROTATION: BUDGET, REBALANCER: BUDGET},
            ),
        ),
    )


def rebalancer(model: BarMinimumVariance | None = None) -> RebalancingStrategy:
    return RebalancingStrategy(
        REBALANCER,
        assets=EQUITIES,
        model=model or BarMinimumVariance(),
        triggers=(CalendarTrigger(Period.MONTH, zone="UTC"),),
        capital=FixedCapital(BUDGET),
        quantum=Decimal("1"),
        terms=MARKET,
        execution=RebalanceExecution.SIMULTANEOUS,
    )


class Recording:
    """What each strategy was told it held, slice by slice: its own book, as the run measured."""

    def __init__(self, watched: str | None = None) -> None:
        self.held: dict[str, list[tuple[float, dict[str, Decimal]]]] = {}
        #: For each strategy, each slice and whether ``watched`` was shown halted.
        self.halted: dict[str, list[tuple[float, bool]]] = {}
        self._watched = watched

    def record(self, strategy_id: str, context: StrategyContext, at: float) -> None:
        self.held.setdefault(strategy_id, []).append((at, dict(context.holdings.items())))
        if self._watched is not None:
            shown = context.universe.halted(self._watched)
            self.halted.setdefault(strategy_id, []).append((at, shown))


class _Recorded(BaseStrategy):
    """A strategy, wrapped so each slice records what its context said it held."""

    def __init__(self, strategy_id: str, inner: Any, recording: Recording) -> None:
        self._strategy_id, self._inner, self._recording = strategy_id, inner, recording

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def on_bar(self, context: StrategyContext, event: Any) -> Any:
        return self._inner.on_bar(context, event)

    def on_fill(self, context: StrategyContext, event: Any) -> Any:
        return self._inner.on_fill(context, event)

    def on_slice(self, context: StrategyContext, event: Any) -> Any:
        self._recording.record(self._strategy_id, context, float(event.timestamp))
        return self._inner.on_slice(context, event)


def book(
    lookback: int, model: BarMinimumVariance | None = None, recording: Recording | None = None
) -> tuple[RuntimeState, RebalancingStrategy]:
    """Both strategies registered and started: the rotation and the rebalancer."""

    rotation_state = EX90.running(lookback)
    rotation = rotation_state.strategies[ROTATION].instance
    balanced = rebalancer(model)
    instances: Mapping[str, Any] = {ROTATION: rotation, REBALANCER: balanced}
    if recording is not None:
        instances = {
            name: _Recorded(name, instance, recording) for name, instance in instances.items()
        }
    from alphalab.strategy.runtime import create_runtime, register_strategy

    runtime = create_runtime()
    subscriptions = {
        ROTATION: frozenset({"bars", "slices"}),
        REBALANCER: frozenset({"slices", "fills"}),
    }
    for name, instance in instances.items():
        runtime = register_strategy(runtime, name, instance)
    running = {}
    for name in instances:
        entry, _ = RuntimeSupervisor.configure(runtime.strategies[name], {}, 1.0)
        entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
        entry, _ = RuntimeSupervisor.subscribe(entry, subscriptions[name], 1.2)
        entry, _ = RuntimeSupervisor.start(entry, 1.3)
        running[name] = entry
    return replace(runtime, strategies=running), balanced


def build(trial: TrialSpec) -> TrialInputs:
    """The runner: the book, as for the base path; the family puts each scenario's data."""

    state, _ = book(trial.configuration.lookback)
    return TrialInputs(
        config=run_config(),
        dataset=EX90.MARKET,
        strategy_state=state,
        context_factory=EX90.CONTEXTS,
        schedule=EX90.SCHEDULE,
        observations=(),
    )


RUNNERS = RunnerRegistry().register("s10-book", build)
_CONFIG = run_config()
SPEC: ExperimentSpec = replace(
    EX90.SPEC,
    name="s10-book",
    hypothesis="a two-strategy book survives the paths its backtest never saw",
    strategy="s10-book@" + "10" * 32,
    execution=EX90.execution_assumptions(_CONFIG.pipeline, _CONFIG.fill_policy),
)


def ledger() -> TrialLedger:
    return TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))


def stress(trials: TrialLedger) -> StressFamilyRecord:
    """Example 90's twelve scenarios, over the book."""

    return run_stress_family(
        SPEC,
        EX90.FAMILY,
        RUNNERS,
        "s10-book",
        trials,
        SequentialExecutor(),
        dataset=EX90.MARKET,
        schedule=EX90.SCHEDULE,
    )
