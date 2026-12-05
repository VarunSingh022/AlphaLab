"""Factor research over a point-in-time panel, feeding the rebalancer (v4.3, WS-25).

WS-25's integration line, and S-01's factor stage: a factor studied over a
point-in-time panel, and what the study found traded by a construction rule run
as a strategy.

* **The data.** Twelve equities' daily bars for three years and ten days,
  ingested as a canonical dataset. Each holds a drift for half a year at a
  time, so an asset's trailing 63-day return says something about its next
  month: a momentum premium, planted.
* **The research**, over the training window alone -- the instants whose
  forward returns are realized before the first rebalance: the 63-day return
  computed from the dataset as a panel, its 21-day forward returns entered a
  day later, Fama-MacBeth's premium and the characteristic portfolios'
  spread. Both find the planted premium.
* **The rebalancer** trades after the training window, on the same dataset
  normalized into a run. At the first slice of each month its model reads the
  panel's cross-section at the slice as factor loadings -- the dataset's
  symbols mapped to the run's asset ids -- and states as its expected returns
  what the research priced them at: Fama-MacBeth's intercept plus its premium
  times each loading. A maximum-return book, 97% invested and capped at 25% an
  asset, is constructed and certified.
* **Point in time.** The panel is computed over the whole sample, the future
  included, and handed to the model whole. Each loading the model read is the
  value the feature takes over the bars the slice's context exposed, as the
  same bits: nothing later was read.
* **Reconciled.** Every rebalance is certified optimal, holds the four assets
  with the highest loadings, and becomes the strategy's book.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from typing import Any

import pytest

from alphalab.analytics.risk_model import CovarianceMatrix, FactorLoadings
from alphalab.api import backtest, ingest_rows
from alphalab.backtesting import BacktestResult
from alphalab.common.order_terms import MARKET
from alphalab.common.statistics import TieBreak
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
from alphalab.data.time import BarStamp
from alphalab.factor_library import (
    CharacteristicPortfolios,
    FamaMacBeth,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeaturePanel,
    ForwardReturnPanel,
    ObservationFrame,
    ObservationSeries,
    characteristic_portfolios,
    compute_feature,
    compute_panel,
    fama_macbeth,
    forward_returns,
    loadings_from_panels,
    observations_from_dataset,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.market.bar import TimeFrame
from alphalab.market.normalization import NormalizationPolicy
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ConstructionStatus,
    ExpectedReturns,
    ExposureRange,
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
from alphalab.runtime.run import RunConfig
from tests.integration.harness import backtest_config, context_factory, running_strategy_state

STRATEGY = "FACTOR-REBALANCER"
PROVIDER = "synthetic"
SYMBOLS = tuple(f"FR{letter}" for letter in "ABCDEFGHIJKL")
RECORDS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XSYN", "USD", aliases={PROVIDER: symbol})
    for symbol in SYMBOLS
)
REGISTRY: InstrumentRegistry = register_instruments(InstrumentRegistry(), RECORDS)
#: The dataset's symbol -> the run's asset id.
ASSET_IDS = {record.symbol: record.asset_id for record in RECORDS}
ASSETS = tuple(sorted(ASSET_IDS.values()))
NORMALIZATION = NormalizationPolicy(
    bar_stamp=BarStamp.INTERVAL_END,
    venue="XSYN",
    currency="USD",
    timeframe=TimeFrame.D1,
    identity=REGISTRY,
    provider=PROVIDER,
)
DAY = 86400.0
#: 2025-01-02 00:00:00 UTC, then one bar per symbol each day.
START = 1735776000.0
#: Three years, and ten days for the last rebalance's orders to fill.
DAYS = 3 * 365 + 10
#: Each symbol's drift is drawn again every this many days.
REGIME = 126
#: Two years of research; the rebalancer trades the third.
TRADE_FROM = START + 2 * 365 * DAY
LOOKBACK, HORIZON, LAG = 63, 21, 1
SETTINGS = SolverSettings(1e-9, 1e-9, 500)
MOMENTUM = FeatureDefinition("momentum_63", FeatureKind.RETURN, FeatureField.CLOSE, window=LOOKBACK)


def _closes() -> dict[str, list[Decimal]]:
    """Daily closes in cents, drawn with random() alone: a drift held for a regime, and noise."""

    rng = random.Random(20261205)
    closes: dict[str, list[Decimal]] = {}
    for symbol in SYMBOLS:
        price, path, drift = 100.0, [], 0.0
        for day in range(DAYS):
            if day % REGIME == 0:
                drift = 0.003 * (2.0 * rng.random() - 1.0)
            price *= 1.0 + drift + 0.02 * (2.0 * rng.random() - 1.0)
            path.append(Decimal(repr(price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
        closes[symbol] = path
    return closes


def _dataset() -> Dataset:
    closes = _closes()
    rows = [
        {
            "timestamp": str(START + day * DAY),
            "symbol": symbol,
            "open": str(closes[symbol][day]),
            "high": str(closes[symbol][day]),
            "low": str(closes[symbol][day]),
            "close": str(closes[symbol][day]),
            "volume": "1000000",
        }
        for day in range(DAYS)
        for symbol in SYMBOLS
    ]
    payload = json.dumps(rows, sort_keys=True).encode("utf-8")
    request = IngestionRequest(
        name="WS25-FACTOR-RESEARCH",
        source=raw_source_from_bytes(
            SourceKind.IN_MEMORY, "synthetic://ws-25", payload, START, "application/json"
        ),
        frequency=TimeFrequency.DAILY,
        bar_stamp=BarStamp.INTERVAL_END,
        asset_class=DataAssetClass.EQUITY,
        cleaning_policy=REFUSE_EVERYTHING,
        price_basis=PriceBasis.RAW,
    )
    return ingest_rows(rows, request).dataset


@dataclass(frozen=True)
class Research:
    data: Dataset
    panel: FeaturePanel
    training: ForwardReturnPanel
    premium: FamaMacBeth
    portfolios: CharacteristicPortfolios


@pytest.fixture(scope="module")
def research() -> Research:
    data = _dataset()
    frame = observations_from_dataset(data, FeatureField.CLOSE)
    panel = compute_panel(MOMENTUM, frame)
    returns = forward_returns(frame, HORIZON, lag=LAG, delistings=())
    # Training: the instants whose forward return is realized before the
    # rebalancer's first instant, at the exit LAG + HORIZON days later.
    realized_by = TRADE_FROM - (LAG + HORIZON) * DAY
    training = replace(
        returns, rows={t: row for t, row in returns.rows.items() if t <= realized_by}
    )
    premium = fama_macbeth(
        [panel],
        training,
        intercept=True,
        minimum_assets=len(SYMBOLS),
        newey_west_lag=HORIZON - 1,
        maximum_condition=1e8,
    )
    portfolios = characteristic_portfolios(
        panel,
        training,
        buckets=3,
        tie_break=TieBreak.LOW,
        weights=None,
        minimum_assets=len(SYMBOLS),
        newey_west_lag=HORIZON - 1,
    )
    return Research(data, panel, training, premium, portfolios)


@dataclass
class ResearchedMomentum:
    """The most expected return a capped book holds, its expected returns the research's.

    At each rebalance it reads the panel's cross-section at the slice's instant
    as loadings and prices each at Fama-MacBeth's intercept plus its premium
    times the loading, per day. Its covariance is the sample's over the last
    ``LOOKBACK`` daily returns the context exposes. It keeps what it read and
    the bars it was shown, for the test.
    """

    research: Research
    read: list[tuple[float, FactorLoadings, dict[str, Any]]] = field(default_factory=list)

    def problem(self, view: RebalanceView) -> ConstructionProblem | None:
        if view.instant < TRADE_FROM:
            return None
        loadings = loadings_from_panels(
            {"momentum": self.research.panel},
            instant=view.instant,
            source="the 63-day return, as the research computed it",
            asset_ids=ASSET_IDS,
        )
        shown = {
            asset: view.context.history.bars(asset, limit=LOOKBACK + 1) for asset in view.assets
        }
        self.read.append((view.instant, loadings, shown))
        parameters = self.research.premium.estimate.parameters
        intercept, premium = parameters["intercept"], parameters[MOMENTUM.feature_id]
        expected = ExpectedReturns(
            {
                asset: (intercept + premium * loadings.loading(asset, "momentum")) / HORIZON
                for asset in view.assets
            },
            currency="USD",
            period="1D",
            source="Fama-MacBeth's 21-day pricing of the 63-day return, per day",
        )
        daily = {
            asset: [float(b.close / a.close - 1) for a, b in pairwise(bars)]
            for asset, bars in shown.items()
        }
        means = {asset: math.fsum(values) / LOOKBACK for asset, values in daily.items()}
        covariance = CovarianceMatrix.from_rows(
            view.assets,
            [
                [
                    math.fsum(
                        (x - means[a]) * (y - means[b])
                        for x, y in zip(daily[a], daily[b], strict=True)
                    )
                    / (LOOKBACK - 1)
                    for b in view.assets
                ]
                for a in view.assets
            ],
            currency="USD",
            period="1D",
            source="sample",
            observations=LOOKBACK,
        )
        constraints = ConstraintSet(ExposureRange.exactly(0.97), WeightBounds(0.0, 0.25))
        return ConstructionProblem(covariance, MaximumReturn(expected), constraints, SETTINGS)


def _config() -> RunConfig:
    config = backtest_config(STRATEGY)
    return replace(config, pipeline=replace(config.pipeline, instruments=REGISTRY))


@pytest.fixture(scope="module")
def ran(research: Research) -> tuple[BacktestResult, RebalancingStrategy, ResearchedMomentum]:
    model = ResearchedMomentum(research)
    strategy = RebalancingStrategy(
        STRATEGY,
        assets=ASSETS,
        model=model,
        triggers=(CalendarTrigger(Period.MONTH, zone="UTC"),),
        capital=AccountEquity("USD"),
        quantum=Decimal("1"),
        terms=MARKET,
        execution=RebalanceExecution.SELLS_FIRST,
    )
    state = running_strategy_state(STRATEGY, strategy, frozenset({"slices", "fills"}))
    result = backtest(_config(), research.data, state, context_factory, NORMALIZATION)
    return result, strategy, model


def test_the_research_finds_the_planted_premium_on_the_training_window_alone(
    research: Research,
) -> None:
    last = max(research.training.rows)
    assert last + (LAG + HORIZON) * DAY <= TRADE_FROM
    assert research.premium.instants_measured == research.portfolios.instants_measured
    assert research.premium.instants_measured == len(research.training.rows) - LOOKBACK

    premium = research.premium.estimate.parameters[MOMENTUM.feature_id]
    assert premium > 0
    assert research.premium.t_statistics[MOMENTUM.feature_id] > 3
    spread = research.portfolios.estimate.parameters["spread"]
    assert spread > 0
    assert research.portfolios.t_statistics["spread"] > 3
    means = [research.portfolios.estimate.parameters[f"bucket {i}"] for i in range(3)]
    assert means == sorted(means)
    # Both studies read the same characteristic, by its lineage.
    assert research.portfolios.characteristic_lineage == research.panel.lineage
    assert research.premium.factor_lineage == (research.panel.lineage,)


def test_every_loading_the_model_read_is_the_feature_over_what_the_slice_had_shown(
    ran: tuple[BacktestResult, RebalancingStrategy, ResearchedMomentum],
) -> None:
    _, _, model = ran
    assert len(model.read) == 12
    symbol_of = {asset: symbol for symbol, asset in ASSET_IDS.items()}
    for instant, loadings, shown in model.read:
        assert all(bar.timestamp <= instant for bars in shown.values() for bar in bars)
        frame = ObservationFrame(
            FeatureField.CLOSE,
            {
                symbol_of[asset]: ObservationSeries(
                    symbol_of[asset],
                    tuple(bar.timestamp for bar in bars),
                    tuple(float(bar.close) for bar in bars),
                )
                for asset, bars in shown.items()
            },
            "UTC",
        )
        for series in compute_feature(MOMENTUM, frame):
            assert series.timestamps[-1] == instant
            assert loadings.loading(ASSET_IDS[series.symbol], "momentum") == series.values[-1]


def test_each_rebalance_is_certified_holds_the_highest_loadings_and_becomes_the_book(
    ran: tuple[BacktestResult, RebalancingStrategy, ResearchedMomentum],
) -> None:
    result, strategy, model = ran
    records = strategy.records
    assert len(records) == len(model.read) == 12
    for record, (instant, loadings, _) in zip(records, model.read, strict=True):
        assert record.instant == instant
        assert record.status is ConstructionStatus.OPTIMAL and record.traded
        ranked = sorted(ASSETS, key=lambda asset: loadings.loading(asset, "momentum"))
        held = {asset for asset, quantity in record.targets.items() if quantity}
        assert held == set(ranked[-4:])
    held_at_end = {asset: quantity for asset, quantity in records[-1].targets.items() if quantity}
    assert dict(strategy.holdings) == held_at_end
    positions = result.run.pipeline.portfolio.positions
    assert {
        asset: position.quantity for asset, position in positions.items() if position.quantity
    } == held_at_end
