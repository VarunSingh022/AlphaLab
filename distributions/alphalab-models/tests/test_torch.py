"""The PyTorch adapter: a network declared, fitted deterministically, and its bytes (M12).

Held here: a fit is a function of its training set and seed on its host, and
leaves torch's process-wide settings and global generator as they were; a
network's artifact restores to a network with the same artifact and the same
predictions; classification and regression each learn what they are given; and
every refusal the adapter states is made.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import pytest
import torch
from alphalab_models.torch import TORCH_SCHEME, FeedForwardNetwork

from alphalab.ml.exceptions import MLInputError
from alphalab.ml.protocol import FeatureMatrix, TrainingSet

NAMES = ("x1", "x2")


def _rows(count: int) -> tuple[tuple[float, float], ...]:
    return tuple((math.sin(i / 3.0), math.cos(i / 5.0)) for i in range(count))


def _regression(count: int = 64, weights: tuple[float, ...] | None = None) -> TrainingSet:
    rows = _rows(count)
    labels = tuple(2.0 * a - 0.5 * b + 0.25 for a, b in rows)
    return TrainingSet(FeatureMatrix(NAMES, rows), labels, weights)


def _classification(count: int = 64) -> TrainingSet:
    rows = _rows(count)
    labels = tuple(1.0 if a + 0.3 * b > 0.0 else 0.0 for a, b in rows)
    return TrainingSet(FeatureMatrix(NAMES, rows), labels, None)


def _network(**changes: Any) -> FeedForwardNetwork:
    chosen: dict[str, Any] = {
        "task": "regression",
        "hidden": (8, 4),
        "activation": "tanh",
        "optimiser": "adam",
        "learning_rate": 0.02,
        "epochs": 60,
        "batch_size": 16,
        "weight_decay": 0.0,
    }
    chosen.update(changes)
    return FeedForwardNetwork(**chosen)


def test_a_fit_is_its_training_set_and_seed_and_another_seed_another_network() -> None:
    first = _network().fit(_regression(), seed=11)
    again = _network().fit(_regression(), seed=11)
    other = _network().fit(_regression(), seed=12)
    assert first.capture() == again.capture() != other.capture()
    assert first == again != other


def test_a_fit_leaves_torchs_settings_and_global_generator_as_they_were() -> None:
    threads = torch.get_num_threads()
    deterministic = torch.are_deterministic_algorithms_enabled()
    state = torch.random.get_rng_state()
    _network().fit(_regression(), seed=5)
    FeedForwardNetwork.restore(_network().fit(_regression(), seed=5).capture())
    assert torch.get_num_threads() == threads
    assert torch.are_deterministic_algorithms_enabled() is deterministic
    assert torch.equal(torch.random.get_rng_state(), state)


def test_a_restored_network_has_the_same_bytes_and_the_same_predictions() -> None:
    fitted = _network(task="classification").fit(_classification(), seed=3)
    artifact = fitted.capture()
    restored = FeedForwardNetwork.restore(artifact)
    assert restored.capture() == artifact
    matrix = FeatureMatrix(NAMES, _rows(9))
    assert restored.predict(matrix) == fitted.predict(matrix)
    header = json.loads(artifact.partition(b"\n")[0])
    assert header["scheme"] == TORCH_SCHEME and header["torch"] == torch.__version__
    assert header["parameters"]["hidden"] == {"tuple": [8, 4]}


def test_a_classification_network_learns_its_labels_and_predicts_probabilities() -> None:
    training = _classification(96)
    fitted = _network(task="classification", epochs=120).fit(training, seed=1)
    odds = fitted.predict(training.features)
    assert all(0.0 < p < 1.0 for p in odds)
    right = sum((p > 0.5) == (label == 1.0) for p, label in zip(odds, training.labels, strict=True))
    assert right / len(odds) > 0.9


def test_a_regression_network_fits_its_targets() -> None:
    training = _regression(96)
    fitted = _network(epochs=150).fit(training, seed=2)
    predicted = fitted.predict(training.features)
    error = math.fsum((p - y) ** 2 for p, y in zip(predicted, training.labels, strict=True))
    variance = math.fsum((y - sum(training.labels) / 96) ** 2 for y in training.labels)
    assert error / variance < 0.05


def test_sample_weights_change_what_a_network_is_fitted_to() -> None:
    weights = tuple(5.0 if i % 2 else 1.0 for i in range(64))
    plain = _network().fit(_regression(), seed=4)
    weighed = _network().fit(_regression(weights=weights), seed=4)
    assert plain.capture() != weighed.capture()


def test_the_hyperparameters_are_every_choice_stated() -> None:
    stated = dict(_network(optimiser="sgd", weight_decay=0.001).hyperparameters())
    assert stated == {
        "activation": "tanh",
        "batch_size": 16,
        "epochs": 60,
        "hidden": "(8, 4)",
        "learning_rate": 0.02,
        "optimiser": "sgd",
        "task": "regression",
        "weight_decay": 0.001,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"task": "ranking"},
        {"activation": "sigmoid"},
        {"optimiser": "rmsprop"},
        {"hidden": [8]},
        {"hidden": (0,)},
        {"learning_rate": 0.0},
        {"learning_rate": math.nan},
        {"epochs": 0},
        {"batch_size": True},
        {"weight_decay": -0.1},
    ],
)
def test_a_choice_outside_what_the_adapter_lists_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(MLInputError):
        _network(**changes)


def test_an_unfitted_network_and_other_features_are_refused() -> None:
    with pytest.raises(MLInputError, match="not fitted"):
        _network().predict(FeatureMatrix(NAMES, _rows(2)))
    with pytest.raises(MLInputError, match="not fitted"):
        _network().capture()
    fitted = _network().fit(_regression(), seed=6)
    with pytest.raises(MLInputError, match="in that order"):
        fitted.predict(FeatureMatrix(("x2", "x1"), _rows(2)))
    with pytest.raises(MLInputError, match="labels 0 and 1"):
        _network(task="classification").fit(_regression(), seed=6)


def test_an_artifact_from_another_torch_or_altered_is_refused() -> None:
    artifact = _network().fit(_regression(), seed=7).capture()
    line, _, payload = artifact.partition(b"\n")
    header = json.loads(line)
    elsewhere = dict(header, torch="1.0.0")
    other = json.dumps(elsewhere, sort_keys=True, separators=(",", ":")).encode() + b"\n" + payload
    with pytest.raises(MLInputError, match=r"captured under PyTorch 1\.0\.0"):
        FeedForwardNetwork.restore(other)
    with pytest.raises(MLInputError, match="does not hash"):
        FeedForwardNetwork.restore(line + b"\n" + payload.replace(b"0", b"1", 1))
    spaced = payload.replace(b",", b", ", 1)
    digest = dict(header, payload_sha256=hashlib.sha256(spaced).hexdigest())
    loose = json.dumps(digest, sort_keys=True, separators=(",", ":")).encode() + b"\n" + spaced
    with pytest.raises(MLInputError, match="canonical capture"):
        FeedForwardNetwork.restore(loose)
