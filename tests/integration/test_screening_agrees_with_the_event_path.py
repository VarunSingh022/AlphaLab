"""Screening's accounting is the canonical engine's (v4.3, GAP-32's acceptance).

A slice strategy trades three assets to a schedule of weights through the
canonical path -- allocation, risk, the OMS, the simulator charging a fee
proportional to what it trades, the portfolio -- and records, at each slice,
its cash, its holdings and the prices. From those records the weights it held
over each period are read as screening reads weights: fractions of the wealth
before the period's trades. Scored by the reference screening at the same
fee, they reproduce the run's wealth at every instant, to the cent's share of
it.

So a screening score is what the engine would have recorded for a book that
held those weights; what screening leaves out -- orders, events, identity --
is what it is for.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
    ProportionalFee,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.research.screening import (
    REFERENCE_SCREENING,
    ScreeningCandidate,
    ScreeningPanel,
)
from alphalab.strategy import SliceClosed
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    quote,
    running_strategy_state,
)

STRATEGY = "SCREENED"
ASSETS = (
    "5b1d0c7e-2a4f-4e3b-9c1d-7e8f9a0b1c21",
    "6c2e1d8f-3b5a-4f4c-8d2e-8f9a0b1c2d32",
    "7d3f2e9a-4c6b-4a5d-9e3f-9a0b1c2d3e43",
)
INSTANTS = 24
FEE = Decimal("0.0007")
CAPITAL = Decimal("100000000")


def _prices(seed: int) -> list[dict[str, Decimal]]:
    rng = random.Random(seed)
    level = {asset: Decimal(str(40 + 30 * index)) for index, asset in enumerate(ASSETS)}
    path = []
    for _ in range(INSTANTS):
        path.append(dict(level))
        level = {
            asset: max(
                Decimal("1.00"),
                (price * (Decimal(1) + Decimal(str(round(rng.gauss(0.0, 0.02), 6))))).quantize(
                    Decimal("0.01")
                ),
            )
            for asset, price in level.items()
        }
    return path


def _schedule(seed: int) -> list[tuple[Decimal, ...]]:
    """Weights at each slice: a moving long book, some of it in cash."""

    rng = random.Random(seed)
    schedule = []
    for _ in range(INSTANTS):
        raw = [rng.uniform(0.05, 1.0) for _ in ASSETS]
        invested = rng.uniform(0.5, 0.9)
        schedule.append(tuple(Decimal(str(round(invested * value / sum(raw), 6))) for value in raw))
    return schedule


def _priced(context: StrategyContext, asset: str) -> Decimal:
    price = context.market.price(asset)
    assert price is not None  # every asset is quoted at every instant
    return price


class _Weights(BaseStrategy):
    """Trades to a schedule of weights at each slice, and records what it holds there."""

    def __init__(self, schedule: list[tuple[Decimal, ...]]) -> None:
        self.schedule = schedule
        self.seen: list[tuple[Decimal, dict[str, Decimal], dict[str, Decimal]]] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        prices = {asset: _priced(context, asset) for asset in ASSETS}
        cash = context.portfolio.cash("USD")
        held = {asset: context.portfolio.quantity(asset) for asset in ASSETS}
        self.seen.append((cash, held, prices))
        weights = self.schedule[len(self.seen) - 1]
        equity = cash + sum(held[asset] * prices[asset] for asset in ASSETS)
        return tuple(
            Intent(
                STRATEGY,
                asset,
                weight * equity / prices[asset],
                timestamp=event.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            )
            for asset, weight in zip(ASSETS, weights, strict=True)
        )


def _run(seed: int) -> _Weights:
    path = _prices(seed)
    records = [
        quote(asset, 86_400.0 * (index + 1), prices[asset])
        for index, prices in enumerate(path)
        for asset in ASSETS
    ]
    costs = ExecutionCostModel(
        spread_model=NoSpread(),
        slippage_model=NoSlippage(),
        impact_model=NoImpact(),
        commission_model=FixedCommission(Decimal("0.00")),
        fee_model=ProportionalFee(FEE),
        tax_model=NoTax(),
    )
    strategy = _Weights(_schedule(seed + 1))
    BacktestEngine.run(
        backtest_config(
            STRATEGY, starting_cash=CAPITAL, simulator=ExecutionSimulator(cost_model=costs)
        ),
        MarketDataset.of(f"SCREENED-{seed}", records),
        running_strategy_state(STRATEGY, strategy),
        context_factory,
    )
    return strategy


@pytest.mark.parametrize("seed", [3, 17, 2026])
def test_the_reference_screening_reproduces_the_run_s_wealth(seed: int) -> None:
    seen = _run(seed).seen
    assert len(seen) == INSTANTS

    # Slice k sees the fills of the orders slice k - 1 placed, at instant k's prices.
    # Before them it held slice k - 1's holdings and cash: that is the wealth the
    # period starting at k trades from.
    def before(k: int) -> Decimal:
        cash, held, _ = seen[k - 1]
        _, _, prices = seen[k]
        return cash + sum(held[asset] * prices[asset] for asset in ASSETS)

    periods = range(1, INSTANTS - 1)
    weights = []
    returns = []
    for k in periods:
        _, held, prices = seen[k]
        _, _, after = seen[k + 1]
        wealth = before(k)
        weights.append(tuple(float(held[a] * prices[a] / wealth) for a in ASSETS))
        returns.append(tuple(float(after[a] / prices[a] - 1) for a in ASSETS))
    panel = ScreeningPanel(ASSETS, tuple(returns), 252.0)
    (score,) = REFERENCE_SCREENING.evaluate(
        panel, [ScreeningCandidate("the run's book", tuple(weights))], float(FEE), keep_returns=True
    )

    assert score.returns is not None
    screened = 1.0
    start = before(1)
    for k, period_return in zip(periods, score.returns, strict=True):
        screened *= 1.0 + period_return
        run = float(before(k + 1) / start)
        assert screened == pytest.approx(run, rel=1e-9, abs=0.0), f"period {k}"
    assert score.costs > 0.0
    assert score.growth == pytest.approx(float(before(INSTANTS - 1) / start), rel=1e-9)


def test_at_no_fee_a_period_returns_its_weighted_returns_and_a_fee_only_costs() -> None:
    seen = _run(5).seen
    periods = range(1, INSTANTS - 1)

    def before(k: int) -> Decimal:
        cash, held, _ = seen[k - 1]
        _, _, prices = seen[k]
        return cash + sum(held[asset] * prices[asset] for asset in ASSETS)

    weights = tuple(
        tuple(float(seen[k][1][a] * seen[k][2][a] / before(k)) for a in ASSETS) for k in periods
    )
    returns = tuple(
        tuple(float(seen[k + 1][2][a] / seen[k][2][a] - 1) for a in ASSETS) for k in periods
    )
    panel = ScreeningPanel(ASSETS, returns, 252.0)
    candidate = ScreeningCandidate("book", weights)
    (charged,) = REFERENCE_SCREENING.evaluate(panel, [candidate], float(FEE))
    (free,) = REFERENCE_SCREENING.evaluate(panel, [candidate], 0.0, keep_returns=True)

    assert free.costs == 0.0 and free.returns is not None
    for row, period, period_return in zip(weights, returns, free.returns, strict=True):
        assert period_return == pytest.approx(
            sum(w * r for w, r in zip(row, period, strict=True)), rel=1e-12, abs=1e-15
        )
    assert charged.costs == pytest.approx(float(FEE) * charged.turnover, rel=1e-15)
    assert charged.growth < free.growth
