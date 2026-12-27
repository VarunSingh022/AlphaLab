"""Plan scenario S-01, whole: global cross-sectional equity factors, end to end (M13).

S-01 is point-in-time fundamentals -> a factor -> Fama-MacBeth -> a rebalancer's
construction -> per-venue costs -> a walk-forward experiment -> PBO and the
ledger's deflated Sharpe ratio -> a selection-aware promotion. Its acceptance: a
delisted constituent's terminal return is realised; every trial is counted; PBO
and DSR are computed from captured returns; a promotion refuses evidence without
the family count. ``tests/integration/test_s01_end_to_end.py`` holds each.

Defined here, where its identity is stable -- an experiment's identity names its
configuration type by module -- and synthetic, every choice stated:

* **The universe.** Eight equities in four sectors, quoted every weekday of
  2022-2024 after New York's close. One, ``S01H``, is acquired for cash: its last
  quote is at :data:`DELISTED_AT`, and a holder is paid :data:`TERMINAL_CASH` a
  share, 30% over that close. Its membership ends then, announced two weeks
  before; the run settles the holding by the scheduled cash merger (written
  before v4.4, when the caller scheduled it; since FUT-050 the delisting may
  state its cash-out instead, and S-01 keeps its pinned form).
* **The filings.** Each name's diluted EPS for every quarter from 2021 on, filed
  forty days after the quarter ends and knowable that evening. A name's EPS is
  its *value* -- a quality drawn for each half-year -- times a reference price, so
  the trailing-twelve-month earnings yield ranks the names by value.
* **The premium, planted.** Each name's daily drift is proportional to its
  value: cheap names earn more. Nothing here says whether value pays.
* **The research.** The earnings yield, as it was knowable at each instant, is
  ranked across the universe; forward returns realize the acquired name's
  terminal return; Fama-MacBeth prices the rank on each trial's fit window.
* **The strategy.** At the first slice of each month it holds the most expected
  return a sector-capped book offers, its expected returns what the research
  priced the ranks it can see at, over the universe's members as known then.
* **The costs.** Two venues, ALPHA and BETA, each with its own commission, and a
  router choosing the cheaper for each order.
"""

from __future__ import annotations

import functools
import json
import math
import random
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.alt_data import Aggregation, FundamentalInput, StatementType, VintagePolicy
from alphalab.analytics.risk_model import Classification, CovarianceMatrix
from alphalab.api import (
    AvailabilityFromColumn,
    FundamentalColumns,
    TimestampReading,
    ingest_fundamentals,
    ingest_rows,
    observation_source,
)
from alphalab.backtesting import ExecutionMode, RunConfig, RunSchedule
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.schedule import ScheduledExchange
from alphalab.common import VisibilityRule
from alphalab.common.order_terms import MARKET
from alphalab.common.registry import RunnerRegistry
from alphalab.core.enums import AssetType
from alphalab.data import (
    REFUSE_EVERYTHING,
    DataAssetClass,
    Dataset,
    IngestionRequest,
    PriceBasis,
    SourceKind,
    TimeFrequency,
    raw_source_from_bytes,
)
from alphalab.data.time import BarStamp, TimestampFormat
from alphalab.execution import CheapestVenue, VenueExecution
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.factor_library import (
    DelistingReturn,
    FamaMacBeth,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeaturePanel,
    FeatureScope,
    ForwardReturnPanel,
    ResearchClock,
    align_prices,
    compute_panel,
    divide_frames,
    fama_macbeth,
    forward_returns,
    fundamental_frame,
    observations_from_dataset,
)
from alphalab.instrument.membership import HistoricalUniverse, MembershipChange, MembershipKind
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    register_instruments,
    register_universe,
)
from alphalab.instrument.snapshot import registry_digest
from alphalab.lifecycle.designs import WalkForward
from alphalab.lifecycle.experiments import (
    ExperimentRecord,
    ExperimentSpec,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialLimits,
    TrialSpec,
    dataset_identity,
    run_experiment,
)
from alphalab.market.quote import Quote
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.portfolio.account import Account
from alphalab.portfolio.corporate_actions import HoldingExchange
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExpectedReturns,
    ExposureRange,
    GroupBound,
    LinearCosts,
    MaximumReturn,
    SolverSettings,
    WeightBounds,
)
from alphalab.rebalancing import (
    AccountEquity,
    CalendarTrigger,
    Period,
    RebalanceExecution,
    RebalanceView,
    RebalancingStrategy,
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
from alphalab.strategy import (
    DiscardingLogger,
    FixedClock,
    context_factory,
    create_runtime,
    start_strategy,
)

STRATEGY_ID = "S01-VALUE-REBALANCER"
UNIVERSE = "S01"
ZONE = "America/New_York"
START_CASH = Decimal("1000000.00")
CENT = Decimal("0.01")
DAY = 86400.0

# --------------------------------------------------------------------------- #
# The universe: eight equities in four sectors, one of them acquired for cash
# --------------------------------------------------------------------------- #

#: Symbol -> sector.
SECTORS = {
    "S01A": "ENERGY",
    "S01B": "ENERGY",
    "S01C": "FINANCIALS",
    "S01D": "FINANCIALS",
    "S01E": "TECHNOLOGY",
    "S01F": "TECHNOLOGY",
    "S01G": "UTILITIES",
    "S01H": "UTILITIES",
}
SYMBOLS = tuple(SECTORS)
ACQUIRED = "S01H"
RECORDS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XNYS", "USD", sector=sector)
    for symbol, sector in SECTORS.items()
)
ASSET = {record.symbol: record.asset_id for record in RECORDS}
SYMBOL = {asset: symbol for symbol, asset in ASSET.items()}
ASSETS = tuple(sorted(SYMBOL))


def _weekdays() -> tuple[float, ...]:
    """Each weekday of 2022-2024 at 21:00 UTC, after New York's close."""

    day, last = datetime(2022, 1, 3, 21, tzinfo=UTC), datetime(2024, 12, 31, 21, tzinfo=UTC)
    instants = []
    while day <= last:
        if day.weekday() < 5:
            instants.append(day.timestamp())
        day += timedelta(days=1)
    return tuple(instants)


INSTANTS = _weekdays()
#: The acquired name's last quote: its 600th weekday, in May 2024.
DELISTED_INDEX = 600
DELISTED_AT = INSTANTS[DELISTED_INDEX]
#: The cash merger, an hour after its last close.
MERGER_AT = DELISTED_AT + 3600.0
TERMINAL_PREMIUM = 0.30

# --------------------------------------------------------------------------- #
# Value, prices and filings -- drawn with random() and arithmetic alone
# --------------------------------------------------------------------------- #

#: A name's value is drawn again every this many weekdays (half a year).
REGIME = 126
#: The planted premium: a unit of value adds this much daily drift.
PREMIUM = 0.0008


def _values() -> dict[str, list[float]]:
    """Each name's value for each half-year, centred across the universe."""

    rng = random.Random(1301)
    regimes = len(INSTANTS) // REGIME + 2
    values: dict[str, list[float]] = {symbol: [] for symbol in SYMBOLS}
    for _ in range(regimes):
        draws = {symbol: 2.0 * rng.random() - 1.0 for symbol in SYMBOLS}
        mean = math.fsum(draws.values()) / len(draws)
        for symbol in SYMBOLS:
            values[symbol].append(draws[symbol] - mean)
    return values


VALUES = _values()


def value_at(symbol: str, index: int) -> float:
    """A name's value on its ``index``-th weekday."""

    return VALUES[symbol][max(index, 0) // REGIME]


def _mids() -> dict[str, list[Decimal]]:
    rng = random.Random(1302)
    level = {symbol: 30.0 + 5.0 * position for position, symbol in enumerate(SYMBOLS)}
    mids: dict[str, list[Decimal]] = {symbol: [] for symbol in SYMBOLS}
    for index in range(len(INSTANTS)):
        market = 0.016 * (rng.random() - 0.5)
        for symbol in SYMBOLS:
            own = 0.024 * (rng.random() - 0.5)
            level[symbol] *= 1.0 + 0.0002 + market + PREMIUM * value_at(symbol, index) + own
            mids[symbol].append(
                Decimal(repr(level[symbol])).quantize(CENT, rounding=ROUND_HALF_EVEN)
            )
    return mids


MIDS = _mids()
#: What the acquirer pays a share: 30% over the last close.
TERMINAL_CASH = (MIDS[ACQUIRED][DELISTED_INDEX] * Decimal("1.30")).quantize(
    CENT, rounding=ROUND_HALF_EVEN
)


def quoted(symbol: str, index: int) -> bool:
    """Whether ``symbol`` traded on its ``index``-th weekday: the acquired name stops."""

    return symbol != ACQUIRED or index <= DELISTED_INDEX


#: The run's market: a quote a cent either side of each mid, a thousand deep.
DATASET = MarketDataset.of(
    "S01-SYNTHETIC",
    [
        Quote(
            asset_id=ASSET[symbol],
            timestamp=instant,
            bid=MIDS[symbol][index] - CENT,
            ask=MIDS[symbol][index] + CENT,
            bid_size=Decimal("1000"),
            ask_size=Decimal("1000"),
            venue="XNYS",
            currency="USD",
        )
        for index, instant in enumerate(INSTANTS)
        for symbol in SYMBOLS
        if quoted(symbol, index)
    ],
)


def _quarters() -> list[tuple[int, int, date, date]]:
    """Every fiscal quarter from 2021 to the third of 2024: year, quarter, start, end."""

    quarters = []
    for year in range(2021, 2025):
        for quarter, (start, end) in enumerate(
            (((1, 1), (3, 31)), ((4, 1), (6, 30)), ((7, 1), (9, 30)), ((10, 1), (12, 31))),
            start=1,
        ):
            if (year, quarter) <= (2024, 3):
                quarters.append((year, quarter, date(year, *start), date(year, *end)))
    return quarters


def _index_at(day: date) -> int:
    """The weekday index on or before ``day``; -1 before the first."""

    instant = datetime(day.year, day.month, day.day, 21, tzinfo=UTC).timestamp()
    return sum(1 for at in INSTANTS if at <= instant) - 1


def _epoch(day: date) -> float:
    """``day``'s midnight in UTC, in seconds: every timestamp column is read one way."""

    return datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()


def filing_rows() -> list[dict[str, str]]:
    """Each name's diluted EPS for each quarter, filed forty days after it ends."""

    rows = []
    for symbol in SYMBOLS:
        reference = float(MIDS[symbol][0])
        for year, quarter, start, end in _quarters():
            filed = end + timedelta(days=40)
            if symbol == ACQUIRED and _index_at(filed) > DELISTED_INDEX:
                continue  # an acquired company files no more
            eps = value_at(symbol, _index_at(end)) * reference / 4.0 + reference / 100.0
            available = datetime(filed.year, filed.month, filed.day, 21, tzinfo=UTC)
            rows.append(
                {
                    "issuer": symbol,
                    "statement": "INCOME_STATEMENT",
                    "item": "eps_diluted",
                    "fy": str(year),
                    "fq": str(quarter),
                    "start": str(_epoch(start)),
                    "end": str(_epoch(end)),
                    "value": f"{eps:.4f}",
                    "unit": "USD/share",
                    "filed": str(_epoch(filed)),
                    "available": str(available.timestamp()),
                }
            )
    return rows


# --------------------------------------------------------------------------- #
# The research: the earnings yield as knowable, ranked; forward returns; prices
# --------------------------------------------------------------------------- #

HORIZON, LAG = 21, 1
#: The rank of the trailing-twelve-month earnings yield across the universe.
YIELD_RANK = FeatureDefinition(
    "earnings_yield_rank",
    FeatureKind.CROSS_SECTIONAL_RANK,
    FeatureField.OBSERVATION,
    scope=FeatureScope.CROSS_SECTIONAL,
)


def research_dataset(until: float | None = None) -> Dataset:
    """The same closes, ingested as a canonical dataset by symbol; up to ``until`` if given."""

    rows = [
        {
            "timestamp": str(instant),
            "symbol": symbol,
            "open": str(MIDS[symbol][index]),
            "high": str(MIDS[symbol][index]),
            "low": str(MIDS[symbol][index]),
            "close": str(MIDS[symbol][index]),
            "volume": "1000000",
        }
        for index, instant in enumerate(INSTANTS)
        for symbol in SYMBOLS
        if quoted(symbol, index) and (until is None or instant <= until)
    ]
    payload = json.dumps(rows, sort_keys=True).encode("utf-8")
    request = IngestionRequest(
        name="S01-RESEARCH",
        source=raw_source_from_bytes(
            SourceKind.IN_MEMORY, "synthetic://s-01", payload, INSTANTS[0], "application/json"
        ),
        frequency=TimeFrequency.DAILY,
        bar_stamp=BarStamp.INTERVAL_END,
        asset_class=DataAssetClass.EQUITY,
        cleaning_policy=REFUSE_EVERYTHING,
        price_basis=PriceBasis.RAW,
    )
    return ingest_rows(rows, request).dataset


#: The acquired name's terminal event, as research declares it.
DELISTINGS = (DelistingReturn(ACQUIRED, MERGER_AT, TERMINAL_PREMIUM),)


@dataclass(frozen=True)
class Research:
    """The panel of ranks and the forward returns, over the whole sample."""

    panel: FeaturePanel
    returns: ForwardReturnPanel


@functools.cache
def research() -> Research:
    """Computed once over the whole sample: every value at an instant is what was knowable then."""

    return research_until(None)


def research_until(until: float | None) -> Research:
    """The research over what had happened and been filed by ``until``; the whole sample if None.

    What the test holds the model's reading to: a rank read at a slice must be the
    one this computes from the data that slice could know.
    """

    closes = observations_from_dataset(research_dataset(until), FeatureField.CLOSE)
    rows = [row for row in filing_rows() if until is None or float(row["available"]) <= until]
    source = observation_source(
        raw_source_from_bytes(
            SourceKind.IN_MEMORY,
            "synthetic://s-01/filings",
            json.dumps(rows, sort_keys=True).encode("utf-8"),
            INSTANTS[0],
            "application/json",
        ),
        "s01.filings",
        None,
    )
    columns = FundamentalColumns(
        subject="issuer",
        statement="statement",
        line_item="item",
        fiscal_year="fy",
        fiscal_quarter="fq",
        period_start="start",
        period_end="end",
        value="value",
        unit="unit",
        published_at="filed",
        availability=AvailabilityFromColumn("available"),
        revision=None,
        ingested_at_retrieval=False,
    )
    reading = TimestampReading(TimestampFormat.EPOCH_SECONDS, None, None)
    filings = ingest_fundamentals(rows, "s01-filings", source, columns, reading).observations
    eps = FundamentalInput(
        "eps_ttm",
        StatementType.INCOME_STATEMENT,
        "eps_diluted",
        Aggregation.TRAILING_TWELVE_MONTHS,
    )
    knowledge = fundamental_frame(
        filings.view(VisibilityRule.PUBLICATION),
        eps,
        ResearchClock.of_frame(closes),
        SYMBOLS,
        max_age_seconds=None,
        policy=VintagePolicy.AS_KNOWN,
    )
    yields = divide_frames(knowledge.frame, align_prices(closes, knowledge), name="earnings_yield")
    panel = compute_panel(YIELD_RANK, yields.frame)
    returns = forward_returns(closes, HORIZON, lag=LAG, delistings=DELISTINGS)
    return Research(panel, returns)


def fitted(fit: tuple[float, ...]) -> FamaMacBeth:
    """Fama-MacBeth over ``fit``'s entries whose forward returns were realized within it."""

    found = research()
    last = INSTANTS.index(fit[-1])
    realized_by = INSTANTS[max(last - (LAG + HORIZON), 0)]
    training = replace(
        found.returns,
        rows={t: row for t, row in found.returns.rows.items() if fit[0] <= t <= realized_by},
    )
    return fama_macbeth(
        [found.panel],
        training,
        intercept=True,
        minimum_assets=6,
        newey_west_lag=HORIZON - 1,
        maximum_condition=1e8,
    )


def ranks_at(instant: float) -> dict[str, float]:
    """Each symbol's rank at the panel's latest instant at or before ``instant``."""

    panel = research().panel
    known = [at for at in panel.timestamps if at <= instant]
    if not known:
        return {}
    cross_section = panel.cross_section(known[-1])
    return {symbol: value for symbol, value in cross_section.items() if value is not None}


# --------------------------------------------------------------------------- #
# The model and the run
# --------------------------------------------------------------------------- #

SETTINGS = SolverSettings(
    feasibility_tolerance=1e-9, convergence_tolerance=1e-9, max_iterations=500
)


@dataclass
class PricedValue:
    """The most expected return a sector-capped book holds, priced by the research.

    It reads the ranks knowable at the slice and the universe's members as known
    then, and states each asset's expected daily return as the intercept plus
    the premium times its rank -- what Fama-MacBeth priced the rank at over the
    trial's fit window, per day. ``seen`` keeps each slice's members and ranks
    for the test to hold to the research.
    """

    premium: float
    intercept: float
    cap: float
    sector_cap: float = 0.5
    invested: float = 0.95
    scenarios: int = 40
    cost_rate: float = 0.0005
    seen: list[tuple[float, tuple[str, ...], dict[str, float]]] = field(default_factory=list)

    def problem(self, view: RebalanceView) -> ConstructionProblem | None:
        members = view.context.universe.members(UNIVERSE, view.instant)
        ranks = ranks_at(view.instant)
        assets = tuple(
            asset for asset in view.assets if asset in members and SYMBOL[asset] in ranks
        )
        history = view.context.history
        mids = {
            asset: [(q.bid + q.ask) / 2 for q in history.quotes(asset, limit=self.scenarios + 1)]
            for asset in assets
        }
        assets = tuple(asset for asset in assets if len(mids[asset]) == self.scenarios + 1)
        if len(assets) < 4:
            return None
        self.seen.append((view.instant, assets, {SYMBOL[a]: ranks[SYMBOL[a]] for a in assets}))
        returns = {asset: [float(b / a - 1) for a, b in pairwise(mids[asset])] for asset in assets}
        means = {asset: math.fsum(returns[asset]) / self.scenarios for asset in assets}
        covariance = CovarianceMatrix.from_rows(
            assets,
            [
                [
                    math.fsum(
                        (x - means[a]) * (y - means[b])
                        for x, y in zip(returns[a], returns[b], strict=True)
                    )
                    / (self.scenarios - 1)
                    for b in assets
                ]
                for a in assets
            ],
            currency="USD",
            period="1D",
            source="sample",
            observations=self.scenarios,
        )
        expected = ExpectedReturns(
            {
                asset: (self.intercept + self.premium * ranks[SYMBOL[asset]]) / HORIZON
                for asset in assets
            },
            currency="USD",
            period="1D",
            source="Fama-MacBeth's price of the earnings-yield rank, per day",
        )
        sectors = Classification(
            "sector",
            {asset: SECTORS[SYMBOL[asset]] for asset in assets},
            source="the instrument registry's sectors",
            as_of=None,
        )
        constraints = ConstraintSet(
            ExposureRange.exactly(self.invested),
            WeightBounds(0.0, self.cap),
            groups=tuple(
                GroupBound(sectors, sector, None, self.sector_cap)
                for sector in sorted(set(sectors.labels.values()))
            ),
        )
        weights = {asset: view.weights.get(asset, 0.0) for asset in assets}
        objective = MaximumReturn(
            expected, LinearCosts(weights, dict.fromkeys(assets, self.cost_rate))
        )
        return ConstructionProblem(covariance, objective, constraints, SETTINGS)


def _venue(per_share: str) -> VenueExecution:
    return VenueExecution(
        ExecutionSimulator(commission_model=PerShareCommission(Decimal(per_share)))
    )


#: ALPHA charges a fifth of a cent a share, BETA half a cent: the router prefers ALPHA.
VENUES = {"ALPHA": _venue("0.002"), "BETA": _venue("0.005")}

#: The universe, dated: every name a member from the start; the acquired one
#: delisted at the merger, announced two weeks before.
MEMBERSHIP = HistoricalUniverse(
    UNIVERSE,
    (
        *(
            MembershipChange(UNIVERSE, asset, MembershipKind.ADDITION, INSTANTS[0] - 1.0,
                             INSTANTS[0] - 1.0)
            for asset in ASSETS
        ),
        MembershipChange(
            UNIVERSE, ASSET[ACQUIRED], MembershipKind.DELISTING, MERGER_AT, DELISTED_AT - 14 * DAY
        ),
    ),
)  # fmt: skip
INSTRUMENTS: InstrumentRegistry = register_universe(
    register_instruments(InstrumentRegistry(), RECORDS), MEMBERSHIP
)

#: The cash merger the caller schedules (S-01's form, kept since v4.3): each share paid for.
MERGER = HoldingExchange(
    ASSET[ACQUIRED],
    cash_per_unit=TERMINAL_CASH,
    cash_currency="USD",
    reference="S01H acquired for cash",
)
SCHEDULE = RunSchedule.of(exchanges=[ScheduledExchange(MERGER, MERGER_AT)])


def run_config() -> RunConfig:
    """Capital, limits, venues and fills -- each stated, none assumed."""

    ample = Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-S01", "USD", "S-01", 1.0),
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
                order_size=OrderSizeLimit(ample, ample),
                position=PositionLimit(ample, ample),
                exposure=ExposureLimit(ample, ample),
                leverage=LeverageLimit(Decimal("1")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, ZONE),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=PerShareCommission(Decimal("0.005"))),
            instruments=INSTRUMENTS,
            fill_timing=FillTiming.NEXT_EVENT,
            venues=VENUES,
            router=CheapestVenue(),
        ),
        fill_policy=ImmediateFill(),
        seed=1301,
        start_timestamp=INSTANTS[0] - 1.0,
    )


@dataclass(frozen=True)
class Cap:
    """A candidate: the most any one name may weigh."""

    cap: float


#: Each trial's model and strategy, by trial id, for the test to read.
BUILT: dict[str, tuple[PricedValue, RebalancingStrategy]] = {}


def model_for(cap: float, fit: tuple[float, ...]) -> PricedValue:
    """The model a trial runs: the research priced over ``fit``."""

    estimate = fitted(fit)
    parameters = estimate.estimate.parameters
    return PricedValue(
        premium=parameters[YIELD_RANK.feature_id], intercept=parameters["intercept"], cap=cap
    )


def build(trial: TrialSpec) -> TrialInputs:
    """The runner: one trial's inputs, its model priced over its fit window."""

    fit = INSTANTS[:252] if trial.window is None else trial.window.fit
    model = model_for(trial.configuration.cap, fit)
    strategy = RebalancingStrategy(
        STRATEGY_ID,
        assets=ASSETS,
        model=model,
        triggers=(CalendarTrigger(Period.MONTH, zone=ZONE),),
        capital=AccountEquity("USD"),
        quantum=Decimal("1"),
        terms=MARKET,
        execution=RebalanceExecution.SELLS_FIRST,
    )
    BUILT[trial.trial_id] = (model, strategy)
    return TrialInputs(
        config=run_config(),
        dataset=DATASET,
        strategy_state=start_strategy(
            create_runtime(),
            STRATEGY_ID,
            strategy,
            config={},
            subscriptions={"slices", "fills"},
            at=INSTANTS[0] - 1.0,
        ),
        context_factory=context_factory(FixedClock(INSTANTS[0]), DiscardingLogger()),
        schedule=SCHEDULE,
        observations=(),
    )


REGISTRY = RunnerRegistry().register("s01-whole", build)
_CONFIG = run_config()
SPEC = ExperimentSpec(
    name="s01-whole-synthetic",
    hypothesis=(
        "a sector-capped book priced by the earnings-yield rank's Fama-MacBeth premium, "
        "rebalanced monthly, earns out of sample what it earned in sample"
    ),
    strategy="s01-whole@" + "13" * 32,
    configuration_type=Cap,
    space=ParameterSpace.grid({"cap": [0.2, 0.3, 0.45]}),
    dataset=dataset_identity(DATASET),
    schedule=SCHEDULE.binding,
    instruments=registry_digest(INSTRUMENTS),
    execution=execution_assumptions(_CONFIG.pipeline, _CONFIG.fill_policy),
    capture=CaptureSpec(
        ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE),
        trace=True,
    ),
    retention=RetentionPolicy(market_history=4096, steps=64, audit_events=256, results=4096),
    validation=WalkForward(
        train=252,
        validation=63,
        test=63,
        mode=WindowMode.ROLLING,
        step=None,
        warm_up=63,
        refit=Refit.TRAIN,
        measure=SelectionMeasure.MEAN,
        purge=None,
        lockbox=None,
    ),
    seed=1301,
    parent_id=None,
    limits=TrialLimits(None),
)


def ledger() -> TrialLedger:
    """A trial ledger in memory."""

    return TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))


def run(where: TrialLedger) -> ExperimentRecord:
    """Every trial of the experiment, in this process."""

    return run_experiment(SPEC, REGISTRY, "s01-whole", where, SequentialExecutor())
