"""What an episode step costs over a plain backtest step (v4.3, ADR-0069, WS-16 item 15).

The plan budgets an episode step at 10 percent over a plain backtest step of the
same run. Both are measured here on one window of three equities' daily bars,
under one configuration, with one deterministic policy:

* **the backtest** runs :class:`~alphalab.reinforcement_learning.PolicyStrategy`
  over the window's records, deciding at every slice from the first decision on;
* **the episode** resets :class:`~alphalab.backtesting.episodes.EpisodeEnvironment`
  to that window and steps it with the same policy until it is done.

They take the same decisions at the same slices -- the benchmark refuses to time
them unless their fills are identical -- so the difference is the driver's own
work: carrying the decision into the run, counting a step's fills and refusals,
and building each transition. The strategy builds the same observation in the
backtest as the driver does in the episode. Analytics are not compiled, so a
backtest's finalisation flatters neither side.

The overhead is the median of paired ratios over nine rounds, each round both
workloads back to back, judged through ``_stable_timing``: CPU time, collector
paused. A figure over ``MAX_EPISODE_OVERHEAD`` fails this benchmark.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _stable_timing import rounds

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import BacktestEngine, ExecutionMode, MarketDataset, RunConfig
from alphalab.backtesting.episodes import EpisodeEnvironment, EpisodeSpec
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.portfolio.account import Account
from alphalab.reinforcement_learning import (
    ContinuousActions,
    Observation,
    ObservationSpec,
    PolicyStrategy,
)
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.strategy import DiscardingLogger, FixedClock, context_factory
from alphalab.strategy.state import RuntimeState, StrategyState, StrategyStatus

#: The plan's budget for an episode step over a plain backtest step.
MAX_EPISODE_OVERHEAD = 0.10
SESSIONS = 420
LENGTH = 360
WARM_UP = 25
SEED = 7
#: Rounds of the two workloads, the ratio's median judged.
SAMPLES = 9
#: Whether this run's verdict fails it: hosted Linux and any run told nothing are
#: ``authoritative``; hosted macOS is ``diagnostic``.
ROLE = os.environ.get("ALPHALAB_BENCHMARK_ROLE", "authoritative")

AGENT = "agent"
DAY = 86_400.0
FIRST = datetime(2020, 1, 1, tzinfo=UTC).timestamp()
ASSETS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XBEN", "USD").asset_id
    for symbol in ("EPA", "EPB", "EPC")
)
OBSERVATION = ObservationSpec(
    (FeatureDefinition("mom_10", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=10),), True, "UTC"
)
ACTIONS = ContinuousActions(3, 0.0, 0.6, 0.9)
CONTEXTS = context_factory(FixedClock(FIRST), DiscardingLogger())


def _dataset() -> MarketDataset:
    bars = []
    for number, asset in enumerate(ASSETS):
        price = Decimal(100 + 20 * number)
        for index in range(SESSIONS):
            step = ((index * (7 + number)) % 23) - 11
            price = (price * (Decimal(10000) + step * 9) / Decimal(10000)).quantize(Decimal("0.01"))
            bars.append(
                Bar(asset, FIRST + index * DAY, price, price, price, price, Decimal("100000"),
                    None, None, TimeFrame.D1)
            )  # fmt: skip
    return MarketDataset.of("episodes", sorted(bars, key=lambda bar: (bar.timestamp, bar.asset_id)))


def _config() -> RunConfig:
    cash, ample = Decimal("1000000"), Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-EPISODES", "USD", "Episodes", 1.0),
            starting_cash=cash,
            budget=CapitalBudget(
                global_capital=cash,
                maximum_exposure=cash,
                cash_buffer=Decimal("0"),
                strategy_budgets={AGENT: cash},
            ),
            allocation_constraints=AllocationConstraints(
                allow_shorting=False, enforce_integer_quantities=True
            ),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, cash),
                position=PositionLimit(ample, cash),
                exposure=ExposureLimit(cash, cash),
                leverage=LeverageLimit(Decimal("1")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, "UTC"),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=PerShareCommission(Decimal("0.005"))),
        ),
        seed=SEED,
        start_timestamp=FIRST - 1.0,
        compile_analytics=False,
    )


class _Momentum:
    """Holds the two equities with the best momentum: a deterministic policy."""

    policy_kind = "benchmarks:momentum"

    def hyperparameters(self) -> Mapping[str, Any]:
        return {}

    def act(self, observation: Observation) -> tuple[float, ...]:
        momentum = observation.values[:3]
        ranked = sorted(range(3), key=lambda index: (-momentum[index], index))
        weights = [0.0, 0.0, 0.0]
        weights[ranked[0]], weights[ranked[1]] = 0.5, 0.35
        return tuple(weights)

    def capture(self) -> bytes:
        return b"momentum"

    @classmethod
    def restore(cls, artifact: bytes) -> _Momentum:
        return cls()


def _episode(environment: EpisodeEnvironment, policy: _Momentum) -> Any:
    observation = environment.reset(SEED)
    while True:
        transition = environment.step(policy.act(observation))
        if transition.done:
            return environment.state
        observation = transition.observation


def run_benchmark() -> int:
    if ROLE not in ("authoritative", "diagnostic"):
        raise SystemExit(f"ALPHALAB_BENCHMARK_ROLE is authoritative or diagnostic, not {ROLE!r}.")
    print(f"Starting Episode Benchmark ({LENGTH} decisions over three equities, {ROLE})...")
    dataset, config, policy = _dataset(), _config(), _Momentum()
    period = (FIRST, FIRST + (SESSIONS - 1) * DAY)
    environment = EpisodeEnvironment(
        EpisodeSpec(dataset, config, AGENT, ASSETS, OBSERVATION, ACTIONS, period, LENGTH, WARM_UP)
    )
    stepped = _episode(environment, policy)
    first, last = environment.first_instant, stepped.pipeline.market.events[-1].timestamp
    window = MarketDataset(
        "window", tuple(r for r in dataset.records if first <= r.timestamp <= last)
    )
    decide_from = sorted({record.timestamp for record in window.records})[WARM_UP]

    def backtest() -> Any:
        strategy = PolicyStrategy(AGENT, policy, ASSETS, OBSERVATION, ACTIONS, decide_from)
        runtime = RuntimeState(
            strategies={
                AGENT: StrategyState(
                    strategy_id=AGENT,
                    status=StrategyStatus.RUNNING,
                    instance=strategy,
                    subscriptions=frozenset({"bars", "slices"}),
                )
            }
        )
        return BacktestEngine.run(config, window, runtime, CONTEXTS)

    plain = backtest().run.pipeline
    fills = [(f.asset_id, f.quantity, f.price, f.filled_at) for f in plain.fills]
    if fills != [(f.asset_id, f.quantity, f.price, f.filled_at) for f in stepped.pipeline.fills]:
        raise SystemExit("The episode and the backtest of its policy took different decisions.")

    table = rounds([backtest, lambda: _episode(environment, policy)], SAMPLES)
    ratios = sorted(row[1] / max(row[0], 1e-9) for row in table)
    overhead = median(ratios) - 1.0
    run_time = min(row[0] for row in table)
    per_step = run_time / LENGTH * 1e6
    over = overhead > MAX_EPISODE_OVERHEAD
    verdict = "ok"
    if over:
        verdict = (
            "over the budget; diagnostic, not judged"
            if ROLE == "diagnostic"
            else "OVER THE PLAN'S BUDGET"
        )
    print(
        f"  {len(fills)} fills; a backtest step {per_step:.1f} us; an episode step "
        f"{overhead:+.2%} over it (rounds {ratios[0] - 1:+.1%} to {ratios[-1] - 1:+.1%}; budget "
        f"{MAX_EPISODE_OVERHEAD:.0%}) {verdict}"
    )
    print(
        f"  judged: CPU time, collector paused, the median of paired ratios over {SAMPLES} rounds"
    )
    return 1 if over and ROLE == "authoritative" else 0


if __name__ == "__main__":
    raise SystemExit(run_benchmark())
