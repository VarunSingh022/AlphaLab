"""S-10's stress stage: a 12-scenario family recorded and reproduced, a book read by regime (v4.3).

A rotation strategy is run over paths it never saw -- gaps, droughts, broken
correlations, a cut dividend -- each scenario an experiment of its own in the
ledger, and its returns are read regime by regime under regimes estimated from
the market (ADR-0078).

1. **The data.** Three synthetic equities' daily bars, 2019 to 2023, from
   integer basis-point returns (the same bits on every host). Each quarter the
   market is calm -- drifting up, its days quiet -- or turbulent -- drifting
   down, its days wide; the first equity pays a declared dividend every
   quarter.
2. **The run, declared.** A fill takes at most a tenth of the bar's volume, so
   a strategy that needs more than the market shows fills only part of it.
3. **The strategy.** Each slice it ranks the three by their 60-day momentum and
   holds 35 percent of its capital in the first and a fifth in the second.
   Its orders fill in each asset's next bar, so a purchase can come before the
   sale that pays for it; the 45 percent it keeps in cash pays for it.
4. **The family.** Twelve scenarios, every magnitude declared: the base path;
   three gaps; two liquidity droughts; three correlation breaks, each its own
   seed; the dividend cut to nothing; and two combinations. Each scenario's
   experiment is the base experiment over its stressed data, held to it by the
   ledger as any experiment is.
5. **Reproduced.** The family run again on a new ledger leaves the same record,
   byte for byte.
6. **By regime.** A two-state hidden Markov model of the equal-weighted index's
   daily return, fitted by EM, labels each day by its filtered state -- what
   was known that day. The states are numbered by ascending mean, so the first
   is named turbulent and the second calm, and the fit's own means and
   volatilities are printed beside the names. The base book's and a stressed
   book's returns are read regime by regime.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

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
from alphalab.backtesting.schedule import RunSchedule, ScheduledDistribution
from alphalab.common.types import ParamValue
from alphalab.core.enums import AssetType
from alphalab.econometrics.regimes import QuantileStart, RegimeFit, fit_gaussian_hmm
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import registry_digest
from alphalab.lifecycle.designs import FullSample
from alphalab.lifecycle.experiments import (
    ExperimentSpec,
    RunnerRegistry,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialLimits,
    TrialSpec,
    dataset_identity,
)
from alphalab.lifecycle.stress import (
    StressFamily,
    StressFamilyRecord,
    run_stress_family,
    scenario_experiment,
)
from alphalab.market.bar import Bar, TimeFrame
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.portfolio.account import Account
from alphalab.research import (
    Decoding,
    ParameterSpace,
    RegimeConditionedReport,
    labels_from_fit,
    regime_conditioned_evaluation,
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
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.runtime.retention import RetentionPolicy
from alphalab.scenario import (
    CorrelationBreak,
    DistributionCut,
    LiquidityDrought,
    PriceGap,
    StressScenario,
)
from alphalab.strategy import (
    BaseStrategy,
    DiscardingLogger,
    FixedClock,
    Intent,
    IntentKind,
    StrategyContext,
    StrategyDefinition,
    context_factory,
)
from alphalab.strategy.events import SliceClosed
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.registry import StrategyClassRegistry, runtime_for
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

STRATEGY_ID = "EX90-ROTATION"
SEED = 90
START_CASH = Decimal("1000000.00")
FIRST_DAY = datetime(2019, 1, 1, tzinfo=UTC)
LAST_DAY = datetime(2023, 12, 31, tzinfo=UTC)
VOLUME = Decimal("60000")

INSTRUMENTS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XSYN", "USD")
    for symbol in ("ARGON", "BORON", "CERIUM")
)
REGISTRY: InstrumentRegistry = register_instruments(InstrumentRegistry(), INSTRUMENTS)
ARGON, BORON, CERIUM = (instrument.asset_id for instrument in INSTRUMENTS)
CONTEXTS = context_factory(FixedClock(FIRST_DAY.timestamp()), DiscardingLogger())


def _instant(year: int, month: int, day: int) -> float:
    return datetime(year, month, day, tzinfo=UTC).timestamp()


# --------------------------------------------------------------------------- #
# 1. The data, and the dividend
# --------------------------------------------------------------------------- #


def _sessions() -> list[float]:
    day, sessions = FIRST_DAY, []
    while day <= LAST_DAY:
        if day.weekday() < 5:
            sessions.append(day.timestamp())
        day += timedelta(days=1)
    return sessions


SESSIONS = _sessions()


#: A quarter's daily drift and the widest move either way, in basis points.
CALM, TURBULENT = (6, 90), (-12, 260)


def _quarters(rng: random.Random) -> list[tuple[int, int]]:
    """Each quarter of 63 sessions calm or, three times in ten, turbulent."""

    return [TURBULENT if rng.random() < 0.3 else CALM for _ in range(len(SESSIONS) // 63 + 1)]


def _bars(rng: random.Random, quarters: list[tuple[int, int]]) -> list[Bar]:
    cent = Decimal("0.01")
    bars = []
    for asset in (ARGON, BORON, CERIUM):
        price = Decimal(rng.randrange(60, 140))
        tilt = 0
        for index, session in enumerate(SESSIONS):
            drift, width = quarters[index // 63]
            if index % 63 == 0:
                tilt = rng.choice((-4, 0, 4))
            move = drift + tilt + rng.randrange(-width, width + 1)
            price = max(cent, (price * (10000 + move) / 10000).quantize(cent, ROUND_HALF_EVEN))
            bars.append(
                Bar(asset, session, price, price, price, price, VOLUME, None, None, TimeFrame.D1)
            )
    return sorted(bars, key=lambda bar: (bar.timestamp, bar.asset_id))


_DRAWS = random.Random(SEED)
QUARTERS = _quarters(_DRAWS)
MARKET = MarketDataset.of("s10-three-equities", _bars(_DRAWS, QUARTERS))
#: ARGON pays 0.40 a share on the last session of every quarter.
SCHEDULE = RunSchedule.of(
    distributions=[
        ScheduledDistribution(ARGON, Decimal("0.40"), "USD", session)
        for index, session in enumerate(SESSIONS)
        if index % 63 == 62
    ]
)


# --------------------------------------------------------------------------- #
# 2. The run, declared
# --------------------------------------------------------------------------- #


def run_config() -> RunConfig:
    ample = Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-EX90", "USD", "Example 90", 1.0),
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
        fill_policy=LiquidityCappedFill(Decimal("0.1")),
        seed=SEED,
        start_timestamp=FIRST_DAY.timestamp() - 1.0,
    )


CONFIG = run_config()


# --------------------------------------------------------------------------- #
# 3. The strategy
# --------------------------------------------------------------------------- #


class Rotation(BaseStrategy):
    """35 percent of its capital in the best 60-day momentum, a fifth in the second."""

    def __init__(self, strategy_id: str, parameters: Mapping[str, ParamValue]) -> None:
        self._strategy_id = strategy_id
        self._lookback = int(parameters["lookback"])
        self._closes: dict[str, list[Decimal]] = {}

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._closes.setdefault(event.bar.asset_id, []).append(event.bar.close)
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        momentum = {}
        for asset, closes in self._closes.items():
            if len(closes) <= self._lookback:
                return ()
            momentum[asset] = closes[-1] / closes[-1 - self._lookback]
        ranked = sorted(momentum, key=lambda asset: (-momentum[asset], asset))
        weights = dict.fromkeys(ranked, Decimal(0))
        weights[ranked[0]], weights[ranked[1]] = Decimal("0.35"), Decimal("0.2")
        return tuple(
            Intent(
                strategy_id=self._strategy_id,
                instrument=asset,
                target=weight,
                timestamp=event.timestamp,
                kind=IntentKind.TARGET_WEIGHT,
            )
            for asset, weight in sorted(weights.items())
        )


def rotation_factory(strategy_id: str, parameters: Mapping[str, ParamValue], /) -> StrategyProtocol:
    return Rotation(strategy_id, parameters)


CLASSES = StrategyClassRegistry().register(STRATEGY_ID, rotation_factory)


def running(lookback: int) -> RuntimeState:
    definition = StrategyDefinition(
        strategy_id=STRATEGY_ID,
        name="Momentum rotation",
        version="1",
        author="examples",
        description="35 percent in the best 60-day momentum, a fifth in the second",
        parameters={"lookback": lookback},
    )
    state = runtime_for(CLASSES, (definition,))
    strategy = state.strategies[STRATEGY_ID]
    strategy, _ = RuntimeSupervisor.configure(strategy, {}, 1.0)
    strategy, _ = RuntimeSupervisor.initialize(strategy, 1.1)
    strategy, _ = RuntimeSupervisor.subscribe(strategy, frozenset({"bars", "slices"}), 1.2)
    strategy, _ = RuntimeSupervisor.start(strategy, 1.3)
    return replace(state, strategies={STRATEGY_ID: strategy})


@dataclass(frozen=True, slots=True)
class Settings:
    """The rotation's lookback, in sessions."""

    lookback: int


def build(trial: TrialSpec) -> TrialInputs:
    """The runner, as for the base path: the family puts each scenario's data in its place."""

    settings: Settings = trial.configuration
    return TrialInputs(
        config=CONFIG,
        dataset=MARKET,
        strategy_state=running(settings.lookback),
        context_factory=CONTEXTS,
        schedule=SCHEDULE,
        observations=(),
    )


RUNNERS = RunnerRegistry().register("s10", build)
SPEC = ExperimentSpec(
    name="s10-rotation",
    hypothesis="a momentum rotation survives the paths its backtest never saw",
    strategy="s10-rotation@" + "90" * 32,
    configuration_type=Settings,
    space=ParameterSpace.grid({"lookback": [60]}),
    dataset=dataset_identity(MARKET),
    schedule=SCHEDULE.binding,
    instruments=registry_digest(REGISTRY),
    execution=execution_assumptions(CONFIG.pipeline, CONFIG.fill_policy),
    capture=CaptureSpec(
        ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE),
        trace=False,
    ),
    retention=RetentionPolicy(market_history=24, steps=8, audit_events=32, results=8),
    validation=FullSample(None),
    seed=SEED,
    parent_id=None,
    limits=TrialLimits(None),
)


# --------------------------------------------------------------------------- #
# 4. The family: twelve scenarios, every magnitude declared
# --------------------------------------------------------------------------- #

D = Decimal
SPRING_2020 = (_instant(2020, 3, 1), _instant(2020, 6, 30))
BROKEN = (_instant(2021, 1, 1), _instant(2022, 12, 31))
EQUITIES = (ARGON, BORON, CERIUM)
FAMILY = StressFamily(
    "s10-stress",
    (
        StressScenario("base", ()),
        StressScenario("argon-gap-down-15", (PriceGap(ARGON, _instant(2021, 3, 1), D("-0.15")),)),
        StressScenario("boron-gap-down-30", (PriceGap(BORON, _instant(2022, 3, 1), D("-0.30")),)),
        StressScenario("cerium-gap-up-20", (PriceGap(CERIUM, _instant(2020, 6, 1), D("0.20")),)),
        StressScenario(
            "argon-drought", (LiquidityDrought(ARGON, *SPRING_2020, D("1"), D("0.05")),)
        ),
        StressScenario(
            "boron-drought", (LiquidityDrought(BORON, *SPRING_2020, D("1"), D("0.05")),)
        ),
        StressScenario("break-1", (CorrelationBreak(EQUITIES, *BROKEN, 1),)),
        StressScenario("break-2", (CorrelationBreak(EQUITIES, *BROKEN, 2),)),
        StressScenario("break-3", (CorrelationBreak(EQUITIES, *BROKEN, 3),)),
        StressScenario(
            "argon-dividend-cut", (DistributionCut(ARGON, SESSIONS[0], SESSIONS[-1], D("0")),)
        ),
        StressScenario(
            "argon-gap-in-drought",
            (
                LiquidityDrought(ARGON, *SPRING_2020, D("1"), D("0.05")),
                PriceGap(ARGON, _instant(2020, 4, 1), D("-0.25")),
            ),
        ),
        StressScenario(
            "break-then-cerium-gap",
            (
                CorrelationBreak(EQUITIES, *BROKEN, 4),
                PriceGap(CERIUM, _instant(2023, 2, 1), D("-0.25")),
            ),
        ),
    ),
)


def ledger() -> TrialLedger:
    return TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))


def stress(trials: TrialLedger) -> StressFamilyRecord:
    return run_stress_family(
        SPEC,
        FAMILY,
        RUNNERS,
        "s10",
        trials,
        SequentialExecutor(),
        dataset=MARKET,
        schedule=SCHEDULE,
    )


def series(trials: TrialLedger, scenario: str) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """The instants and returns of ``scenario``'s one trial, as the ledger filed them."""

    chosen = next(each for each in FAMILY.scenarios if each.name == scenario)
    child, _, _ = scenario_experiment(SPEC, chosen, MARKET, SCHEDULE)
    (trial,) = child.trials()
    held = trials.find(trial.trial_id)
    assert held is not None and held.series_id is not None
    return trials.series(held.series_id)


# --------------------------------------------------------------------------- #
# 6. Regimes, estimated from the market
# --------------------------------------------------------------------------- #


REGIMES = ("turbulent", "calm")


def index_fit() -> tuple[list[float], RegimeFit]:
    """The sessions and a two-state Gaussian HMM of the index's daily return."""

    closes: dict[float, list[Decimal]] = {}
    for record in MARKET.records:
        bar = record.payload
        assert isinstance(bar, Bar)
        closes.setdefault(record.timestamp, []).append(bar.close)
    stamps = sorted(closes)
    levels = [sum(closes[t]) for t in stamps]
    returns = [float(b / a) - 1.0 for a, b in itertools.pairwise(levels)]
    fit = fit_gaussian_hmm(
        returns, states=2, start=QuantileStart(0.95), tolerance=1e-6, max_iterations=1000, step=1e-5
    )
    return stamps[1:], fit


def index_regimes() -> dict[float, str]:
    """Each session's filtered regime: what was known of it that day."""

    stamps, fit = index_fit()
    return labels_from_fit(fit, stamps, REGIMES, Decoding.FILTERED)


def by_regime(instants: Any, returns: Any, labels: Mapping[float, str]) -> RegimeConditionedReport:
    return regime_conditioned_evaluation(
        instants, returns, labels, periods_per_year=252, risk_free_rate=0.0
    )


# --------------------------------------------------------------------------- #
# The walk-through
# --------------------------------------------------------------------------- #


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 90 : Stress a Strategy, and Read It by Regime")
    print("=" * 72)
    first = ledger()
    record = stress(first)
    print(f"\n  family     {record.family}: {len(record.scenarios)} scenarios, each an experiment")
    for each in record.scenarios:
        _, returns = series(first, each.scenario)
        total = 1.0
        for value in returns:
            total *= 1.0 + value
        print(
            f"    {each.scenario:24} {each.completed}/{each.recorded} trial   {total - 1.0:+8.2%}"
        )
    again = stress(ledger())
    same = again.family_record_id == record.family_record_id
    print(
        f"\n  again      {'reproduced byte for byte' if same else 'DIFFERENT'}: "
        f"{record.family_record_id[:16]}..."
    )

    _, fit = index_fit()
    print("\n  regimes    a two-state HMM of the index's daily return, states by ascending mean:")
    for state, name in enumerate(REGIMES, start=1):
        mean = fit.estimate.parameters[f"state_{state}_mean"]
        variance = fit.estimate.parameters[f"state_{state}_variance"]
        print(f"    {name:10} mean {mean:+.4%} a day, volatility {math.sqrt(variance):.3%}")
    labels = index_regimes()
    for scenario in ("base", "boron-gap-down-30"):
        instants, returns = series(first, scenario)
        report = by_regime(instants, returns, labels)
        print(f"\n  {scenario} by regime ({report.unlabelled} periods unlabelled):")
        for regime in report.regimes:
            print(
                f"    {regime.label:8} {regime.periods:5} periods  "
                f"compounded {regime.compounded:+7.2%}"
                f"  volatility {regime.volatility or 0.0:6.2%}  drawdown {regime.max_drawdown:6.2%}"
            )


if __name__ == "__main__":
    main()
