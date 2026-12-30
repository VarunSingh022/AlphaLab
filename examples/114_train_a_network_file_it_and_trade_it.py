"""
AlphaLab Examples
=================

Example 114 : Train a Network, File It and Trade It

Difficulty : Advanced

Estimated Time : 15 minutes

Prerequisites
-------------

✓ Example 73 (train and trade a model)
✓ Example 26 (the network's own functions)

Topics
------

• ``RecurrentNetwork`` and ``DenseNetwork``: networks as models, with no framework
• ``windowed``: rows that are windows, with each step named
• ``train_model`` and ``restore_model``: filed by its bytes, restored from its name
• ``ModelSignal(steps=...)``: the same window, kept as the market is shown

What this shows
---------------

1. **Something a line cannot see.** Each day's move answers the last two together: it goes one way
   if they agree and the other if they do not, nine days in ten. A ridge does no better than a coin.
   A recurrent network reading two days is right on most of the days it never saw.
2. **A model is its bytes.** It is filed by them, and what is restored from the name says the same.
3. **It trades what it was trained on.** The strategy keeps each asset's last two days as they are
   shown, and holds whatever the network scores higher.

The prices are **synthetic**, made to hold a pattern that a line cannot see. Nothing here is a claim
about returns.

Run

    python examples/114_train_a_network_file_it_and_trade_it.py
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from itertools import pairwise

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.order_terms import MARKET
from alphalab.core.enums import AssetType
from alphalab.deep_learning import NetworkTask, RecurrentNetwork
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.ml import (
    FeatureMatrix,
    Model,
    ModelSignal,
    RidgeRegression,
    TrainingSet,
    restore_model,
    train_model,
    windowed,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.strategy import (
    DiscardingLogger,
    FixedClock,
    Staged,
    TargetWeightIntents,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S114"
CASH = D(1_000_000)
DAY = 86_400.0
T0 = 1_700_000_000.0
DAYS, LEARNED, STEPS = 420, 300, 2
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())
ASSETS = tuple(InstrumentRecord(name, AssetType.EQUITY, "XNYS", "USD") for name in ("ASH", "ELM"))
RETURN = FeatureDefinition("ret", FeatureKind.RETURN, FeatureField.CLOSE, window=1)


def closes(seed: int) -> list[float]:
    """Up by about a percent when the last two moves agree and down when not, nine days in ten."""

    draw, moves, price, series = random.Random(seed), [0.01, -0.01], 100.0, []
    for _ in range(DAYS):
        up = (moves[-1] * moves[-2] > 0) is (draw.random() < 0.9)
        moves.append((0.01 if up else -0.01) + draw.gauss(0.0, 0.002))
        price *= 1.0 + moves[-1]
        series.append(round(price, 2))
    return series


CLOSES = {record.asset_id: closes(114 + n) for n, record in enumerate(ASSETS)}


def windows(first: int, last: int) -> TrainingSet:
    """Each day's last two returns, and the next day's, from day ``first`` to ``last``."""

    rows: list[tuple[float, ...]] = []
    labels: list[float] = []
    names: tuple[str, ...] = ()
    for prices in CLOSES.values():
        returns = [b / a - 1.0 for a, b in pairwise(prices)]
        seen = windowed(FeatureMatrix.of(("ret",), [(r,) for r in returns[first:last]]), STEPS)
        names = seen.names
        rows.extend(seen.rows)
        labels.extend(returns[first + STEPS : last + 1])
    return TrainingSet.of(names, rows, labels)


def right(model: Model, held: TrainingSet) -> float:
    """How often the model has the direction."""

    said = model.predict(held.features)
    return sum((p > 0) == (y > 0) for p, y in zip(said, held.labels, strict=True)) / len(said)


class TheBetter:
    """Four tenths of the account in the asset scored higher, and none in the other."""

    def weights(self, scores: Mapping[str, float]) -> Mapping[str, Decimal]:
        best = max(sorted(scores), key=lambda asset: scores[asset])
        return {asset: D("0.4") if asset == best else D(0) for asset in scores}


def main() -> None:
    known, unseen = windows(0, LEARNED), windows(LEARNED, DAYS - 2)
    print(f"1. {len(known.features)} windows of {', '.join(known.features.names)}")
    ridge = RidgeRegression(penalty=0.1, intercept=True, maximum_condition=1e8).fit(known, seed=1)
    network = RecurrentNetwork(
        steps=STEPS, hidden=5, task=NetworkTask.REGRESSION, learning_rate=0.05, epochs=30,
        penalty=0.0, shuffled=True,
    )  # fmt: skip
    store = MemoryArtifactStore()
    fitted, record = train_model(network, known, seed=114, store=store)
    line, net = right(ridge, unseen), right(fitted, unseen)
    print(f"      the next day's direction, unseen: ridge {line:.0%}, network {net:.0%}")
    assert net > 0.8 and line < 0.6

    restored = restore_model(RecurrentNetwork, store, record.artifact_id)
    print(f"\n2. Filed as {record.artifact_id[:42]}...")
    assert restored.predict(unseen.features) == fitted.predict(unseen.features)
    assert restored.capture() == fitted.capture()
    print("      restored from its name, and it says the same")

    print("\n3. Traded over the days it was not trained on")
    ids = tuple(record.asset_id for record in ASSETS)
    strategy = Staged(
        SID,
        signal=ModelSignal(restored, (RETURN,), ids, "UTC", steps=STEPS),
        construction=TheBetter(),
        expression=TargetWeightIntents(MARKET),
        trade_from=T0 + LEARNED * DAY,
    )
    bars = [
        Bar(asset, T0 + DAY * n, *(D(str(CLOSES[asset][n])),) * 4, D(10**7), None, None,
            TimeFrame.D1)
        for n in range(DAYS)
        for asset in ids
    ]  # fmt: skip
    config = run_config(
        account="ACC-114", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(100_000), zone="UTC"), shorting=False,
        whole_units=True, commission=PerShareCommission(D("0.005")),
        instruments=register_instruments(InstrumentRegistry(), ASSETS),
        fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(), seed=114, start=T0 - 1.0,
    )  # fmt: skip
    running = start_strategy(create_runtime(), SID, strategy, config={"model": record.artifact_id},
                             subscriptions={"bars", "slices"}, at=T0 - 1.0)  # fmt: skip
    result = BacktestEngine.run(
        replace(config, compile_analytics=False), MarketDataset.of("EX114", bars), running, CONTEXTS
    )
    pipeline = result.state
    worth = pipeline.portfolio.cash.balance("USD") + sum(
        position.quantity * D(str(CLOSES[asset][-1]))
        for asset, position in pipeline.portfolio.positions.items()
    )
    fees = sum((fill.commission for fill in pipeline.fills), D(0))
    print(f"      {len(pipeline.fills)} fills, {fees:,.2f} in commission, worth {worth:,.2f}")
    assert len(pipeline.fills) > 100 and worth > CASH


if __name__ == "__main__":
    main()
