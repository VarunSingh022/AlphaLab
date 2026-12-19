"""A fitted model as a staged strategy's signal (v4.3, WS-10, ADR-0064)."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.factor_library.incremental import IncrementalFeature
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.ml import FeatureMatrix, RidgeRegression, TrainingSet
from alphalab.ml.exceptions import MLInputError
from alphalab.ml.strategy import ModelSignal
from alphalab.strategy.compose import Signal

DAY = 86_400.0
T0 = 1_577_836_800.0
FEATURES = (
    FeatureDefinition("mom_3", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=3),
    FeatureDefinition("z_4", FeatureKind.ROLLING_ZSCORE, FeatureField.CLOSE, window=4),
)
NAMES = tuple(d.feature_id for d in FEATURES)
MODEL = RidgeRegression(penalty=0.1, intercept=True, maximum_condition=1e8).fit(
    TrainingSet.of(
        NAMES, [(0.01, 0.5), (-0.02, -1.0), (0.03, 1.2), (0.0, 0.1)], [1.0, -1.5, 2.0, 0.2]
    ),
    seed=3,
)


def _close(asset: str, index: int) -> Decimal:
    phase = 0.0 if asset == "A" else 1.3
    return Decimal(str(round(100 + 4 * math.sin(index / 2 + phase) + index / 5, 2)))


def _bar(asset: str, index: int) -> Bar:
    c = _close(asset, index)
    return Bar(asset, T0 + index * DAY, c, c, c, c, Decimal("1000"), None, None, TimeFrame.D1)


def _feed(signal: ModelSignal, start: int, stop: int) -> None:
    for index in range(start, stop):
        for asset in ("A", "B", "C"):
            signal.read(_bar(asset, index))


def test_a_model_signal_scores_each_asset_by_the_models_prediction_on_its_features() -> None:
    signal = ModelSignal(MODEL, FEATURES, ("A", "B"), "UTC")
    assert isinstance(signal, Signal)
    _feed(signal, 0, 3)
    assert signal.scores(T0 + 2 * DAY) is None, "z_4's window is not yet full"
    _feed(signal, 3, 8)
    rows = []
    for asset in ("A", "B"):
        alone = tuple(IncrementalFeature(d, "UTC") for d in FEATURES)
        latest: list[float | None] = [None, None]
        for index in range(8):
            for column, feature in enumerate(alone):
                latest[column] = feature.update(T0 + index * DAY, float(_close(asset, index)))
        rows.append(tuple(float(v) for v in latest if v is not None))
    expected = MODEL.predict(FeatureMatrix.of(NAMES, rows))
    assert signal.scores(T0 + 7 * DAY) == {"A": expected[0], "B": expected[1]}


def test_a_restored_model_signal_scores_as_the_captured_one_would_have() -> None:
    first = ModelSignal(MODEL, FEATURES, ("A", "B"), "UTC")
    _feed(first, 0, 6)
    again = ModelSignal(MODEL, FEATURES, ("A", "B"), "UTC")
    again.restore(first.capture())
    for signal in (first, again):
        for asset in ("A", "B"):
            signal.read(_bar(asset, 6))
    assert again.scores(T0 + 6 * DAY) == first.scores(T0 + 6 * DAY) is not None
    with pytest.raises(MLInputError, match="names its assets"):
        again.restore({"A": first.capture()["A"]})


def test_a_model_signal_refuses_a_record_that_cannot_answer_a_feature() -> None:
    signal = ModelSignal(MODEL, FEATURES, ("A",), "UTC")
    quote = Quote("A", T0, Decimal("99"), Decimal("101"), Decimal(1), Decimal(1), "X", "USD")
    with pytest.raises(MLInputError, match="CLOSE, which a Quote does not carry"):
        signal.read(quote)


@pytest.mark.parametrize(
    ("features", "assets", "said"),
    [
        ((), ("A",), "at least one feature"),
        ((FEATURES[0], FEATURES[0]), ("A",), "named once each"),
        (FEATURES, (), "unique ids"),
        (FEATURES, ("A", "A"), "unique ids"),
    ],
)
def test_a_model_signal_states_its_features_and_assets_once_each(
    features: tuple[FeatureDefinition, ...], assets: tuple[str, ...], said: str
) -> None:
    with pytest.raises(MLInputError, match=said):
        ModelSignal(MODEL, features, assets, "UTC")
