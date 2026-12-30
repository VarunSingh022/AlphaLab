"""The networks as models a strategy can trade (V45-F16, ADR-0115).

What each step of training does is held to the loss it says it descends, by moving every weight a
little and measuring. What training comes to is held to problems with known answers: a line, which
least squares solves; exclusive or, which no line does; and a sequence whose answer is at its start,
which only something with a memory can give. And the artifact is held to its bytes.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from alphalab.deep_learning import (
    ActivationType,
    DenseLayer,
    DenseNetwork,
    NetworkFit,
    NetworkTask,
    RecurrentNetwork,
)
from alphalab.ml import (
    FeatureMatrix,
    MLInputError,
    Model,
    RidgeRegression,
    TrainingSet,
    restore_model,
    train_model,
    window_names,
    windowed,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore

REGRESSION, CLASSIFICATION = NetworkTask.REGRESSION, NetworkTask.CLASSIFICATION
TANH = ActivationType.TANH


def _dense(**stated: Any) -> DenseNetwork:
    return DenseNetwork(
        **{"hidden": (3,), "activation": TANH, "task": REGRESSION, "learning_rate": 0.05,
           "epochs": 1, "penalty": 0.0, "shuffled": False, **stated}
    )  # fmt: skip


def _recurrent(**stated: Any) -> RecurrentNetwork:
    return RecurrentNetwork(
        **{"steps": 3, "hidden": 2, "task": REGRESSION, "learning_rate": 0.05, "epochs": 1,
           "penalty": 0.0, "shuffled": False, **stated}
    )  # fmt: skip


def _noise(rows: int, width: int, seed: int = 5) -> list[list[float]]:
    draw = random.Random(seed)
    return [[draw.gauss(0.0, 1.0) for _ in range(width)] for _ in range(rows)]


def _loss(model: DenseNetwork | RecurrentNetwork, row: list[float], label: float) -> float:
    """Half the square of the error on the scale trained on, or the cross entropy."""

    assert model.fitted is not None
    (said,) = model.predict(FeatureMatrix.of(model.fitted.features, [row]))
    if model.task is CLASSIFICATION:
        return -math.log(said if label == 1.0 else 1.0 - said)
    return 0.5 * ((said - label) / model.fitted.label_scale) ** 2


def _nudged(fit: NetworkFit, at: tuple[int, str, int, int], by: float) -> NetworkFit:
    number, part, i, j = at
    layer = fit.layers[number]
    if part == "bias":
        bias = tuple(b + by * (k == j) for k, b in enumerate(layer.bias))
        changed = DenseLayer(layer.weights, bias, layer.activation)
    else:
        weights = tuple(
            tuple(w + by * ((a, b) == (i, j)) for b, w in enumerate(row))
            for a, row in enumerate(layer.weights)
        )
        changed = DenseLayer(weights, layer.bias, layer.activation)
    layers = tuple(changed if n == number else kept for n, kept in enumerate(fit.layers))
    return replace(fit, layers=layers)


@pytest.mark.parametrize("task", NetworkTask)
@pytest.mark.parametrize("build", [_dense, _recurrent], ids=["dense", "recurrent"])
def test_a_step_is_down_the_slope_of_the_loss_it_says(
    build: Callable[..., Any], task: NetworkTask
) -> None:
    """One row's step from where training stood, against each weight moved a little either way."""

    rows = _noise(6, 6)
    labels = (
        [1.0, 0.0, 1.0, 1.0, 0.0, 1.0] if task is CLASSIFICATION else [r[0] - r[3] for r in rows]
    )
    names = [f"f{n}" for n in range(6)]
    rate, tiny = 0.01, 1e-6
    # Five rows are seen and then the sixth, weighed at next to nothing and then as the others
    # are. The rate makes up for what that does to the mean weight, so all that tells the two
    # networks apart is the last step.
    first, second = [1.0] * 5 + [1e-13], [1.0] * 6
    slower = rate * sum(first) / 6
    stood = build(task=task, learning_rate=slower).fit(
        TrainingSet.of(names, rows, labels, first), seed=3
    )
    moved = build(task=task, learning_rate=rate).fit(
        TrainingSet.of(names, rows, labels, second), seed=3
    )
    checked = 0
    for number, layer in enumerate(stood.fitted.layers):
        after = moved.fitted.layers[number]
        for i in range(len(layer.weights)):
            for j in range(len(layer.bias)):
                up, down = (
                    _loss(replace(stood, fitted=_nudged(stood.fitted, (number, "w", i, j), by)),
                          rows[5], labels[5])
                    for by in (tiny, -tiny)
                )  # fmt: skip
                slope = (up - down) / (2 * tiny)
                step = (layer.weights[i][j] - after.weights[i][j]) / rate
                assert step == pytest.approx(slope, abs=1e-8)
                checked += 1
    assert checked >= 21


def test_without_a_hidden_layer_it_comes_to_what_least_squares_does() -> None:
    rows = _noise(80, 3)
    draw = random.Random(9)
    labels = [2.0 + 1.5 * a - 0.7 * b + 0.2 * c + draw.gauss(0, 0.05) for a, b, c in rows]
    training = TrainingSet.of(["a", "b", "c"], rows, labels)
    network = _dense(hidden=(), learning_rate=0.002, epochs=400, shuffled=True).fit(
        training, seed=1
    )
    ridge = RidgeRegression(0.0, True, 1e8).fit(training, seed=1)
    fresh = FeatureMatrix.of(["a", "b", "c"], _noise(20, 3, seed=77))
    for said, solved in zip(network.predict(fresh), ridge.predict(fresh), strict=True):
        assert said == pytest.approx(solved, abs=0.02)


def test_a_hidden_layer_learns_what_no_line_can() -> None:
    rows = [[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]
    training = TrainingSet.of(["a", "b"], rows, [0.0, 1.0, 1.0, 0.0])
    learned = _dense(hidden=(4,), task=CLASSIFICATION, learning_rate=0.1, epochs=1_500).fit(
        training, seed=2
    )
    said = learned.predict(training.features)
    assert said[0] < 0.1 and said[1] > 0.9 and said[2] > 0.9 and said[3] < 0.1
    line = _dense(hidden=(), task=CLASSIFICATION, learning_rate=0.1, epochs=300).fit(
        training, seed=2
    )
    assert all(abs(p - 0.5) < 0.15 for p in line.predict(training.features))


def test_a_recurrent_network_remembers_how_a_window_began() -> None:
    """The answer is the first step's sign, four steps back, whatever came after."""

    rows = _noise(120, 5)
    labels = [1.0 if row[0] > 0 else 0.0 for row in rows]
    names = window_names(["x"], 5)
    learned = _recurrent(steps=5, hidden=4, task=CLASSIFICATION, learning_rate=0.2, epochs=50).fit(
        TrainingSet.of(names, rows, labels), seed=4
    )
    fresh = _noise(60, 5, seed=31)
    said = learned.predict(FeatureMatrix.of(names, fresh))
    right = sum((p > 0.5) == (row[0] > 0) for p, row in zip(said, fresh, strict=True))
    assert right >= 54


@pytest.mark.parametrize(
    "model",
    [_dense(hidden=(4, 2), epochs=2), _dense(hidden=(), task=CLASSIFICATION),
     _recurrent(epochs=2, penalty=0.1), _recurrent(task=CLASSIFICATION, shuffled=True)],
    ids=["two layers", "none", "recurrent", "recurrent classifier"],
)  # fmt: skip
def test_what_was_learned_is_its_bytes_and_comes_back_from_them(model: Model) -> None:
    rows = _noise(12, 6)
    names = [f"f{n}" for n in range(6)]
    training = TrainingSet.of(names, rows, [float(n % 2) for n in range(12)])
    store = MemoryArtifactStore()
    fitted, record = train_model(model, training, seed=8, store=store)
    again = restore_model(type(model), store, record.artifact_id)
    assert again == fitted
    assert again.capture() == fitted.capture()
    assert again.predict(training.features) == fitted.predict(training.features)
    assert record.model_kind == model.model_kind
    assert dict(record.hyperparameters) == dict(fitted.hyperparameters())
    assert model.fit(training, seed=8).capture() == fitted.capture()
    assert model.fit(training, seed=9).capture() != fitted.capture()
    with pytest.raises(MLInputError, match="is not fitted"):
        model.capture()
    with pytest.raises(MLInputError, match="is not fitted"):
        model.predict(training.features)
    with pytest.raises(MLInputError, match="in that order"):
        fitted.predict(FeatureMatrix.of(list(reversed(names)), rows))


def test_an_artifact_that_is_not_what_it_says_is_refused() -> None:
    training = TrainingSet.of(["a", "b"], _noise(8, 2), [float(n) for n in range(8)])
    for model in (_dense(), _recurrent(steps=2)):
        written = json.loads(model.fit(training, seed=1).capture())
        damages: list[Callable[[dict[str, Any]], object]] = [
            lambda d: d["state"]["layers"].pop(),
            lambda d: d["state"]["layers"][0].update(activation="RELU"),
            lambda d: d["state"]["layers"][0]["weights"].pop(),
            lambda d: d["state"]["layers"][0]["weights"][0].pop(),
            lambda d: d["state"]["layers"][0].update(bias="none"),
            lambda d: d["state"]["layers"].__setitem__(0, []),
            lambda d: d["state"].update(scales=[0.0, 1.0]),
            lambda d: d["state"].update(label_scale=-1.0),
            lambda d: d["state"].pop("centres"),
            lambda d: d["hyperparameters"].pop("epochs"),
            lambda d: d["hyperparameters"].update(epochs=0),
            lambda d: d["hyperparameters"].update(task="GUESS"),
            lambda d: d["hyperparameters"].update(hidden="4,x" if "activation" in
                                                 d["hyperparameters"] else 0),
            lambda d: d.update(features=["a"]),
        ]  # fmt: skip
        for damage in damages:
            held = json.loads(json.dumps(written))
            damage(held)
            payload = json.dumps(held, sort_keys=True, separators=(",", ":")).encode()
            with pytest.raises(MLInputError):
                type(model).restore(payload)
        spaced = json.dumps(written, sort_keys=True).encode()
        with pytest.raises(MLInputError, match="canonical"):
            type(model).restore(spaced)


def test_a_weight_counts_a_row_and_a_penalty_holds_the_weights_down() -> None:
    rows, labels = _noise(20, 2), [float(n % 3) for n in range(20)]
    plain = TrainingSet.of(["a", "b"], rows, labels)
    same = TrainingSet.of(["a", "b"], rows, labels, [3.0] * 20)
    assert _dense().fit(plain, seed=1).capture() == _dense().fit(same, seed=1).capture()
    heavy = TrainingSet.of(["a", "b"], rows, labels, [5.0] + [1.0] * 19)
    assert _dense().fit(plain, seed=1).capture() != _dense().fit(heavy, seed=1).capture()

    def size(model: Any) -> float:
        return math.fsum(
            w * w for layer in model.fitted.layers for row in layer.weights for w in row
        )

    for build in (_dense, _recurrent):
        width = 3 if build is _recurrent else 2
        training = TrainingSet.of([f"f{n}" for n in range(width)], _noise(20, width), labels)
        free, held = (build(epochs=20, penalty=p).fit(training, seed=1) for p in (0.0, 1.0))
        assert size(held) < 0.8 * size(free)


def test_a_feature_that_never_moves_and_a_label_that_does_not_are_no_trouble() -> None:
    training = TrainingSet.of(["a", "b"], [[1.0, float(n)] for n in range(10)], [2.0] * 10)
    learned = _dense(epochs=30).fit(training, seed=1)
    assert learned.fitted is not None
    assert learned.fitted.scales[0] == 1.0 and learned.fitted.label_scale == 1.0
    assert all(p == pytest.approx(2.0, abs=0.2) for p in learned.predict(training.features))


@pytest.mark.parametrize(
    ("damage", "why"),
    [
        ({"hidden": [3]}, "tuple of layer sizes"), ({"hidden": (0,)}, "layer's size"),
        ({"activation": "TANH"}, "ActivationType"), ({"task": "regression"}, "NetworkTask"),
        ({"learning_rate": 0.0}, "above 0"), ({"epochs": 1.5}, "positive integer"),
        ({"penalty": -0.1}, "at least zero"), ({"shuffled": 1}, "True or False"),
    ],
)  # fmt: skip
def test_every_choice_is_checked(damage: dict[str, Any], why: str) -> None:
    with pytest.raises(MLInputError, match=why):
        _dense(**damage)


def test_what_a_network_cannot_be_fitted_on_is_refused() -> None:
    rows = _noise(6, 4)
    training = TrainingSet.of(["a", "b", "c", "d"], rows, [0.0, 1.0, 2.0, 0.0, 1.0, 0.0])
    with pytest.raises(MLInputError, match="both present"):
        _dense(task=CLASSIFICATION).fit(training, seed=1)
    with pytest.raises(MLInputError, match="not so many times 3"):
        _recurrent().fit(training, seed=1)
    with pytest.raises(MLInputError, match="A seed is an integer"):
        _dense().fit(training, seed=1.5)  # type: ignore[arg-type]
    for build in (_dense, _recurrent):
        with pytest.raises(MLInputError, match="fitted on a TrainingSet"):
            build().fit("rows", seed=1)  # type: ignore[arg-type]
    with pytest.raises(MLInputError, match="is too high for these rows"):
        _dense(activation=ActivationType.RELU, learning_rate=1e9, epochs=50).fit(training, seed=1)


def test_a_window_is_every_measure_at_every_step_oldest_first() -> None:
    held = FeatureMatrix.of(["r", "v"], [[1.0, 10.0], [2.0, 20.0], [3.0, 30.0], [4.0, 40.0]])
    window = windowed(held, 3)
    assert window.names == ("r@2", "v@2", "r@1", "v@1", "r@0", "v@0")
    assert window.rows == ((1.0, 10.0, 2.0, 20.0, 3.0, 30.0), (2.0, 20.0, 3.0, 30.0, 4.0, 40.0))
    assert windowed(held, 1).rows == held.rows
    for steps in (0, 1.5, True):
        with pytest.raises(MLInputError, match="positive number of steps"):
            windowed(held, steps)  # type: ignore[arg-type]
    with pytest.raises(MLInputError, match="needs as many rows"):
        windowed(held, 5)
