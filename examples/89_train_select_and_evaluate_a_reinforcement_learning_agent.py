"""S-08: train an agent on episodes, select it on 2021, read the 2022-2023 lockbox once (v4.3).

The plan's S-08 scenario, end to end (ADR-0069). An agent learns on episodes of
three equities' daily bars under the run a researcher declared; every policy it
is evaluated as is a counted trial; the selected one is evaluated once on data
nothing saw.

1. **The data.** Three synthetic equities' daily bars, 2015 to 2023, from one
   seeded generator of integer basis-point returns: the same bits on every host.
   Each drifts by a quarter's regime, so a trend is there to learn and to lose.
2. **The run, declared.** Limits, costs and fill timing are the researcher's: the
   environment invents none, and refuses a configuration it was not given whole
   (GAP-46).
3. **The environment.** Episodes of 40 decisions drawn from the training window,
   each after 25 instants of warm-up. The agent observes each equity's 20-day
   momentum and its own weights, and chooses among five target-weight vectors:
   flat, 90 percent in one equity, or 30 percent in each.
4. **The learner, the researcher's.** The cross-entropy method over a linear
   policy's scores: each candidate scored by its mean reward over episodes drawn
   by seed, the best kept, the rest redrawn around them. Its normal draws are
   sums of uniforms, so a seed gives the same policy on every host.
5. **The ledger.** A walk-forward experiment with one fold: every configuration of
   the learner is a trial, trained on 2015-2020 episodes by its trial seed, filed
   by its artifact and traded by ``PolicyStrategy`` on 2021 to November. The
   selection is reported on December 2021, the fold's test window, and the
   lockbox -- every record of 2022 and 2023 -- is read once.
6. **What is recorded.** Each trained policy's artifact, and beside it the seed it
   was trained with and the environment it was trained on. The policy a trial
   traded restores byte for byte, and a rerun reproduces it.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from types import MappingProxyType

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import ExecutionMode, MarketDataset, RunConfig
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.backtesting.episodes import EpisodeEnvironment, EpisodeSpec
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.common.types import ParamValue
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import registry_digest
from alphalab.lifecycle.designs import ExperimentError, Lockbox, WalkForward
from alphalab.lifecycle.experiments import (
    ExperimentRecord,
    ExperimentSpec,
    RunnerRegistry,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialLimits,
    TrialSpec,
    dataset_identity,
    read_lockbox,
    report_trial,
    run_experiment,
)
from alphalab.market.bar import Bar, TimeFrame
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.model_registry.registry import ArtifactRef
from alphalab.portfolio.account import Account
from alphalab.reinforcement_learning import (
    DiscreteActions,
    Observation,
    ObservationSpec,
    PolicyRecord,
    PolicyStrategy,
    record_policy,
    restore_policy,
)
from alphalab.research import ParameterSpace
from alphalab.research.selection import SelectionMeasure
from alphalab.research.walk_forward import WindowMode
from alphalab.research.walk_forward_optimization import Refit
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
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.runtime.retention import RetentionPolicy
from alphalab.strategy import DiscardingLogger, FixedClock, StrategyDefinition, context_factory
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.registry import StrategyClassRegistry, runtime_for
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

STRATEGY_ID = "EX89-AGENT"
SEED = 89
START_CASH = Decimal("1000000.00")
FIRST_DAY = datetime(2015, 1, 1, tzinfo=UTC)
LAST_DAY = datetime(2023, 12, 31, tzinfo=UTC)
LOCKBOX_START = datetime(2022, 1, 1, tzinfo=UTC).timestamp()
TRAINING_END = datetime(2021, 1, 1, tzinfo=UTC).timestamp()
DECEMBER = datetime(2021, 12, 1, tzinfo=UTC).timestamp()

#: Episodes: decisions an episode makes, and instants run before its first.
LENGTH = 40
WARM_UP = 25
#: The learner's choices the search does not vary.
POPULATION = 6
ITERATIONS = 3
EPISODES = 2
SPREAD_FLOOR = 0.05

INSTRUMENTS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XSYN", "USD")
    for symbol in ("AURA", "BOREAL", "CIRRUS")
)
REGISTRY: InstrumentRegistry = register_instruments(InstrumentRegistry(), INSTRUMENTS)
ASSETS = tuple(instrument.asset_id for instrument in INSTRUMENTS)
CONTEXTS = context_factory(FixedClock(FIRST_DAY.timestamp()), DiscardingLogger())

#: What the agent observes: each equity's 20-day momentum, then its weights.
OBSERVATION = ObservationSpec(
    (FeatureDefinition("mom_20", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=20),), True, "UTC"
)
#: What it may hold: flat, 90 percent in one equity, or 30 percent in each.
ACTIONS = DiscreteActions(
    (
        (0.0, 0.0, 0.0),
        (0.9, 0.0, 0.0),
        (0.0, 0.9, 0.0),
        (0.0, 0.0, 0.9),
        (0.3, 0.3, 0.3),
    )
)
STORE = MemoryArtifactStore()
#: What each filed policy was trained from, by its artifact id.
RECORDS: dict[str, PolicyRecord] = {}


# --------------------------------------------------------------------------- #
# 1. The data: integer returns, the same bits everywhere
# --------------------------------------------------------------------------- #


def _sessions() -> list[float]:
    day, sessions = FIRST_DAY, []
    while day <= LAST_DAY:
        if day.weekday() < 5:
            sessions.append(day.timestamp())
        day += timedelta(days=1)
    return sessions


SESSIONS = _sessions()


def _bars() -> list[Bar]:
    rng = random.Random(SEED)
    cent = Decimal("0.01")
    bars = []
    for asset in ASSETS:
        price = Decimal(rng.randrange(40, 160))
        drift = 0
        for index, session in enumerate(SESSIONS):
            if index % 63 == 0:
                drift = rng.choice((-9, -5, 5, 9))
            move = drift + rng.randrange(-140, 141)
            price = max(cent, (price * (10000 + move) / 10000).quantize(cent, ROUND_HALF_EVEN))
            bars.append(
                Bar(asset, session, price, price, price, price, Decimal("100000"), None, None,
                    TimeFrame.D1)
            )  # fmt: skip
    return sorted(bars, key=lambda bar: (bar.timestamp, bar.asset_id))


MARKET = MarketDataset.of("s08-three-equities", _bars())


# --------------------------------------------------------------------------- #
# 2. The run, declared: limits, costs and fill timing
# --------------------------------------------------------------------------- #


def run_config() -> RunConfig:
    ample = Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-EX89", "USD", "Example 89", 1.0),
            starting_cash=START_CASH,
            budget=CapitalBudget(
                global_capital=START_CASH,
                maximum_exposure=START_CASH,
                cash_buffer=Decimal("0"),
                strategy_budgets={STRATEGY_ID: START_CASH},
            ),
            allocation_constraints=AllocationConstraints(
                allow_shorting=False, enforce_integer_quantities=True
            ),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, START_CASH),
                position=PositionLimit(ample, START_CASH),
                exposure=ExposureLimit(START_CASH, START_CASH),
                leverage=LeverageLimit(Decimal("1")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, "UTC"),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=PerShareCommission(Decimal("0.005"))),
            instruments=REGISTRY,
            fill_timing=FillTiming.NEXT_EVENT,
        ),
        seed=SEED,
        start_timestamp=FIRST_DAY.timestamp() - 1.0,
    )


CONFIG = run_config()


# --------------------------------------------------------------------------- #
# 3 and 4. The policy and the learner: the researcher's own
# --------------------------------------------------------------------------- #

KIND = "examples:linear-argmax"


@dataclass(frozen=True, slots=True)
class LinearPolicy:
    """Scores each action linearly in the observation, and takes the best: deterministic."""

    names: tuple[str, ...]
    scores: tuple[tuple[float, ...], ...]
    settings: Mapping[str, ParamValue]

    @property
    def policy_kind(self) -> str:
        return KIND

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        return self.settings

    def act(self, observation: Observation) -> int:
        if observation.names != self.names:
            raise ValueError(f"This policy observes {self.names}, not {observation.names}.")
        best, top = 0, -math.inf
        for index, row in enumerate(self.scores):
            value = (
                math.fsum(w * x for w, x in zip(row, observation.values, strict=False)) + row[-1]
            )
            if value > top:
                best, top = index, value
        return best

    def capture(self) -> bytes:
        payload = {
            "kind": KIND,
            "names": list(self.names),
            "scores": [list(row) for row in self.scores],
            "settings": dict(self.settings),
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @classmethod
    def restore(cls, artifact: bytes) -> LinearPolicy:
        payload = json.loads(artifact.decode("utf-8"))
        if payload.get("kind") != KIND:
            raise ValueError(f"Not a {KIND} policy: {payload.get('kind')!r}.")
        return cls(
            tuple(payload["names"]),
            tuple(tuple(float(value) for value in row) for row in payload["scores"]),
            MappingProxyType(dict(payload["settings"])),
        )


@dataclass(frozen=True, slots=True)
class Settings:
    """What the search varies: how many candidates are kept, and how widely the first are drawn."""

    elite: int
    spread: float


def _deviate(rng: random.Random) -> float:
    """A near-normal draw from twelve uniforms (Irwin-Hall): arithmetic alone, so host-free."""

    return math.fsum(rng.random() for _ in range(12)) - 6.0


def _mean_reward(environment: EpisodeEnvironment, policy: LinearPolicy, seeds: list[int]) -> float:
    total = Decimal(0)
    for seed in seeds:
        observation = environment.reset(seed)
        while True:
            transition = environment.step(policy.act(observation))
            total += transition.reward
            if transition.done:
                break
            observation = transition.observation
    return float(total) / len(seeds)


def cross_entropy(environment: EpisodeEnvironment, settings: Settings, seed: int) -> LinearPolicy:
    """The cross-entropy method over a linear policy's scores, drawn from ``seed``."""

    rng = random.Random(seed)
    names = OBSERVATION.names(ASSETS)
    width = len(names) + 1
    actions = len(ACTIONS.choices)
    mean = [0.0] * (actions * width)
    spread = [settings.spread] * len(mean)
    chosen = {
        "elite": settings.elite,
        "spread": settings.spread,
        "population": POPULATION,
        "iterations": ITERATIONS,
        "episodes": EPISODES,
    }

    def policy(parameters: list[float]) -> LinearPolicy:
        rows = tuple(tuple(parameters[a * width : (a + 1) * width]) for a in range(actions))
        return LinearPolicy(names, rows, MappingProxyType(chosen))

    for _ in range(ITERATIONS):
        seeds = [rng.randrange(2**31) for _ in range(EPISODES)]
        drawn = [
            [m + s * _deviate(rng) for m, s in zip(mean, spread, strict=True)]
            for _ in range(POPULATION)
        ]
        ranked = sorted(
            range(POPULATION),
            key=lambda i: (-_mean_reward(environment, policy(drawn[i]), seeds), i),
        )
        kept = [drawn[i] for i in ranked[: settings.elite]]
        mean = [math.fsum(column) / len(kept) for column in zip(*kept, strict=True)]
        spread = [
            math.sqrt(math.fsum((x - m) ** 2 for x in column) / len(kept)) + SPREAD_FLOOR
            for column, m in zip(zip(*kept, strict=True), mean, strict=True)
        ]
    return policy(mean)


def environment(period: tuple[float, float]) -> EpisodeEnvironment:
    """Episodes within ``period`` under the declared run."""

    return EpisodeEnvironment(
        EpisodeSpec(
            MARKET, CONFIG, STRATEGY_ID, ASSETS, OBSERVATION, ACTIONS, period, LENGTH, WARM_UP
        )
    )


def train(settings: Settings, fit: tuple[float, ...], seed: int) -> PolicyRecord:
    """Train on episodes within ``fit``, file the policy, and record what it was trained from."""

    training = environment((fit[0], fit[-1]))
    policy = cross_entropy(training, settings, seed)
    record = record_policy(policy, seed=seed, environment_id=training.environment_id, store=STORE)
    RECORDS[record.artifact_id] = record
    return record


# --------------------------------------------------------------------------- #
# 5. The ledger: every configuration a trial, the lockbox read once
# --------------------------------------------------------------------------- #


def policy_factory(strategy_id: str, parameters: Mapping[str, ParamValue], /) -> StrategyProtocol:
    policy = restore_policy(LinearPolicy, STORE, str(parameters["policy"]))
    return PolicyStrategy(
        strategy_id, policy, ASSETS, OBSERVATION, ACTIONS, float(parameters["trade_from"])
    )


CLASSES = StrategyClassRegistry().register(STRATEGY_ID, policy_factory)


def definition(artifact_id: str, trade_from: float) -> StrategyDefinition:
    return StrategyDefinition(
        strategy_id=STRATEGY_ID,
        name="A cross-entropy agent over three equities",
        version="1",
        author="examples",
        description="a linear policy's best action at each slice, by its artifact",
        parameters={"policy": artifact_id, "trade_from": trade_from},
    )


def running(artifact_id: str, trade_from: float) -> RuntimeState:
    state = runtime_for(CLASSES, (definition(artifact_id, trade_from),))
    strategy = state.strategies[STRATEGY_ID]
    strategy, _ = RuntimeSupervisor.configure(strategy, {}, 1.0)
    strategy, _ = RuntimeSupervisor.initialize(strategy, 1.1)
    strategy, _ = RuntimeSupervisor.subscribe(strategy, frozenset({"bars", "slices"}), 1.2)
    strategy, _ = RuntimeSupervisor.start(strategy, 1.3)
    return replace(state, strategies={STRATEGY_ID: strategy})


#: The training window: every session of 2015 to 2020.
TRAINING = tuple(session for session in SESSIONS if session < TRAINING_END)
_SAMPLE = tuple(session for session in SESSIONS if session < LOCKBOX_START)
_TEST = tuple(session for session in _SAMPLE if session >= DECEMBER)
_VALIDATION = len(_SAMPLE) - len(TRAINING) - len(_TEST)


def build(trial: TrialSpec) -> TrialInputs:
    """The runner: train on the trial's fit window, trade the policy from its scored window.

    The lockbox read has no window: it trains on the same 2015-2020 window and
    trades from the lockbox's first instant.
    """

    settings: Settings = trial.configuration
    fit = TRAINING if trial.window is None else trial.window.fit
    trade_from = LOCKBOX_START if trial.window is None else trial.window.evaluate[0]
    record = train(settings, fit, trial.trial_seed)
    return TrialInputs(
        config=CONFIG,
        dataset=MARKET,
        strategy_state=running(record.artifact_id, trade_from),
        context_factory=CONTEXTS,
        schedule=EMPTY_SCHEDULE,
        observations=(),
    )


RUNNERS = RunnerRegistry().register("s08", build)
SPEC = ExperimentSpec(
    name="s08-cross-entropy-agent",
    hypothesis="an agent trained on 2015-2020 episodes keeps its edge on 2021",
    strategy="s08-cross-entropy-agent@" + "89" * 32,
    configuration_type=Settings,
    space=ParameterSpace.grid({"elite": [2, 3], "spread": [0.5, 1.0]}),
    dataset=dataset_identity(MARKET),
    schedule=EMPTY_SCHEDULE.binding,
    instruments=registry_digest(REGISTRY),
    execution=execution_assumptions(CONFIG.pipeline, CONFIG.fill_policy),
    capture=CaptureSpec(
        ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE),
        trace=False,
    ),
    retention=RetentionPolicy(market_history=24, steps=8, audit_events=32, results=8),
    validation=WalkForward(
        train=len(TRAINING),
        validation=_VALIDATION,
        test=len(_TEST),
        mode=WindowMode.ROLLING,
        step=None,
        warm_up=WARM_UP,
        refit=Refit.TRAIN,
        measure=SelectionMeasure.MEAN,
        purge=None,
        lockbox=Lockbox(LOCKBOX_START, None),
    ),
    seed=SEED,
    parent_id=None,
    limits=TrialLimits(None),
)


def ledger() -> TrialLedger:
    return TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))


def search(trials: TrialLedger) -> ExperimentRecord:
    return run_experiment(SPEC, RUNNERS, "s08", trials, SequentialExecutor())


def selected(record: ExperimentRecord) -> TrialSpec:
    """The selection's report trial: the configuration the fold chose, on its test window."""

    ((fold, chosen),) = record.selections
    assert chosen is not None
    (candidate,) = (c for c in SPEC.space.candidates if _label(c) == chosen)
    return report_trial(SPEC, fold, candidate)


def _label(candidate: Mapping[str, object]) -> str:
    return next(trial.label for trial in SPEC.trials() if trial.candidate == candidate)


# --------------------------------------------------------------------------- #
# The walk-through
# --------------------------------------------------------------------------- #


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 89 : Train, Select and Evaluate a Reinforcement-Learning Agent")
    print("=" * 72)
    print(f"\n  data       {len(INSTRUMENTS)} equities, {len(SESSIONS)} sessions, 2015-2023")
    print(
        f"  windows    train {len(TRAINING)} sessions (2015-2020), select "
        f"{_VALIDATION} (2021 to November), report {len(_TEST)} (December), "
        f"lockbox {len(SESSIONS) - len(_SAMPLE)} (2022-2023)"
    )

    trials = ledger()
    record = search(trials)
    print(
        f"  ledger     {record.counts.recorded} trials counted: {record.counts.completed} "
        f"completed; selected {record.selections[0][1]}"
    )
    report = selected(record)
    held = trials.find(report.trial_id)
    assert held is not None
    print(f"  report     December 2021, {held.outcome.name}")

    read = read_lockbox(SPEC, RUNNERS, "s08", trials, report)
    print(f"  lockbox    read once: {read.record.outcome.name}")
    try:
        read_lockbox(SPEC, RUNNERS, "s08", trials, report)
    except ExperimentError as refused:
        print(f"  again      refused: {type(refused).__name__}")

    trained = list(RECORDS.values())
    print(f"\n  policies   {len(trained)} trained and filed, each with its seed and environment")
    last = trained[-1]
    restored = restore_policy(LinearPolicy, STORE, last.artifact_id).capture()
    filed = STORE.get(ArtifactRef(uri=last.artifact_id))
    print(f"  restored   {'byte for byte' if restored == filed else 'CHANGED'}")
    print(f"  trained    on seed {last.seed}, environment {last.environment_id[:16]}...")
    traded = next(each for each in trained if each.seed == report.trial_seed)
    again = train(report.configuration, TRAINING, report.trial_seed)
    same = again.artifact_id == traded.artifact_id
    print(f"  retrained  {'the same artifact' if same else 'ANOTHER'}")


if __name__ == "__main__":
    main()
