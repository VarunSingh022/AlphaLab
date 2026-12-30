"""A network trained, filed, restored by its name and traded (V45-F16, ADR-0115).

Two assets take turns: whichever has just risen most falls behind next. A network is fitted on the
first two hundred days, filed by its bytes, and traded over the rest by whoever restores it from the
name alone, through every driver and across every pause. Each day's holding is worked out again
from the restored model and the closes, by hand.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.order_terms import MARKET
from alphalab.deep_learning import (
    ActivationType,
    DenseNetwork,
    NetworkTask,
    RecurrentNetwork,
)
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.ml import (
    FeatureMatrix,
    ModelSignal,
    TrainingSet,
    restore_model,
    train_model,
    windowed,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.strategy.compose import Staged, TargetWeightIntents
from tests.integration.families import (
    DAY,
    SID,
    T0,
    bars,
    family,
    held_after,
    through_every_driver,
)
from tests.integration.harness import equity

D = Decimal
ONE, TWO = equity("NET-A"), equity("NET-B")
ASSETS = (ONE.asset_id, TWO.asset_id)
DAYS, LEARNED = 140, 100
FEATURES = (
    FeatureDefinition("ret_1", FeatureKind.RETURN, FeatureField.CLOSE, window=1),
    FeatureDefinition("mom_2", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=2),
)
NAMES = tuple(feature.feature_id for feature in FEATURES)


def _closes() -> dict[str, list[float]]:
    """Each day's return answers the last: minus six tenths of it, and noise."""

    draw = random.Random(16)
    closes: dict[str, list[float]] = {}
    for asset in ASSETS:
        price, last, series = 100.0, 0.0, []
        for _ in range(DAYS):
            last = -0.6 * last + draw.gauss(0.0, 0.01)
            price *= 1.0 + last
            series.append(round(price, 2))
        closes[asset] = series
    return closes


CLOSES = _closes()


def _rows(asset: str) -> list[list[float]]:
    """A day's return, and its return over two, from the third day on."""

    held = CLOSES[asset]
    return [[held[n] / held[n - 1] - 1.0, held[n] / held[n - 2] - 1.0] for n in range(2, len(held))]


class _TheBetter:
    """Four tenths in the asset with the higher score: what its cash can turn over whole."""

    def weights(self, scores: Mapping[str, float]) -> Mapping[str, Decimal]:
        best = max(sorted(scores), key=lambda asset: scores[asset])
        return {asset: D("0.4") if asset == best else D(0) for asset in scores}


DENSE = DenseNetwork(
    hidden=(4,), activation=ActivationType.TANH, task=NetworkTask.REGRESSION, learning_rate=0.02,
    epochs=20, penalty=0.0, shuffled=True,
)  # fmt: skip
RECURRENT = RecurrentNetwork(
    steps=3, hidden=3, task=NetworkTask.REGRESSION, learning_rate=0.05, epochs=12, penalty=0.0,
    shuffled=False,
)  # fmt: skip


@pytest.mark.parametrize(
    ("untrained", "steps"), [(DENSE, 1), (RECURRENT, 3)], ids=["dense", "lstm"]
)
def test_it_trades_as_the_bytes_it_was_filed_by_say(
    untrained: DenseNetwork | RecurrentNetwork, steps: int
) -> None:
    rows: list[tuple[float, ...]] = []
    labels: list[float] = []
    names: tuple[str, ...] = ()
    for asset in ASSETS:
        # Each asset's windows by themselves, and tomorrow's return beside each.
        known = FeatureMatrix.of(NAMES, _rows(asset)[: LEARNED - 2])
        matrix = known if steps == 1 else windowed(known, steps)
        names = matrix.names
        first = 2 + steps - 1
        rows.extend(matrix.rows)
        labels.extend(
            CLOSES[asset][day + 1] / CLOSES[asset][day] - 1.0
            for day in range(first, first + len(matrix))
        )
    store = MemoryArtifactStore()
    fitted, record = train_model(
        untrained, TrainingSet.of(names, rows, labels), seed=16, store=store
    )
    said = fitted.predict(FeatureMatrix.of(names, rows))
    agree = sum((p > 0) == (label > 0) for p, label in zip(said, labels, strict=True))
    assert agree > 0.6 * len(labels)

    instants = [T0 + day * DAY for day in range(DAYS)]

    def make() -> Staged:
        model: Any = restore_model(type(untrained), store, record.artifact_id)
        return Staged(
            SID,
            signal=ModelSignal(model, FEATURES, ASSETS, "UTC", steps=steps),
            construction=_TheBetter(),
            expression=TargetWeightIntents(MARKET),
            trade_from=instants[LEARNED],
        )

    data = [bar for asset in ASSETS for bar in bars(asset, CLOSES[asset])]
    run = through_every_driver(family([ONE, TWO], data, make))
    held = {asset: held_after(run, asset, instants) for asset in ASSETS}
    restored: Any = restore_model(type(untrained), store, record.artifact_id)
    switched = 0
    for day in range(LEARNED, DAYS - 1):
        scores = {
            asset: restored.predict(
                FeatureMatrix.of(
                    names, [[v for row in _rows(asset)[day - 1 - steps : day - 1] for v in row]]
                )
            )[0]
            for asset in ASSETS
        }
        best = max(sorted(scores), key=lambda asset: scores[asset])
        other = ASSETS[1] if best == ASSETS[0] else ASSETS[0]
        assert held[best][day + 1] > 0, day
        assert held[other][day + 1] == 0, day
        switched += held[best][day] == 0
    assert switched > 5
    assert math.isfinite(float(run.pipeline.portfolio_snapshots[-1].total_equity))
