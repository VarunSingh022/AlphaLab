"""The networks as models: fitted, filed by their bytes, and traded (v4.5, ADR-0115).

:mod:`alphalab.deep_learning` is functions over layers. What a strategy trades is a
:class:`~alphalab.ml.protocol.Model`: it states every choice it was given, is fitted purely on named
features, and is its captured bytes (ADR-0064). Two networks are:

* :class:`DenseNetwork`: layers over a row of features.
* :class:`RecurrentNetwork`: an LSTM over a row that is a window: the same measures at each of a
  number of steps, oldest first.

Each is trained one row at a time by gradient descent, as the functions train them, on features
set to a mean of nothing and a deviation of one by the rows it is fitted on, which are part of the
fit. A regression is trained on the square of its error, with its labels set the same way, and a
classifier on the logarithm of the probability it gave what happened.

A fit passes through ``exp`` and ``tanh``, numerical class 3 (ADR-0058): its bytes are its host's
own. What is held to across hosts is the artifact, which any host restores to the same predictions
within the last digits.

For a network with more than a few hundred weights, an adapter to a framework belongs in
``alphalab-models`` (ADR-0057). These are pure Python: a year of days is seconds, and a
year of minutes is not.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final, Self

from alphalab.common.types import ParamValue
from alphalab.deep_learning.activations import ActivationType, sigmoid
from alphalab.deep_learning.dense import (
    DenseLayer,
    apply_gradients,
    backward_dense,
    create_dense_layer,
    forward_dense,
)
from alphalab.deep_learning.lstm import (
    LSTMCell,
    apply_lstm_gradients,
    create_lstm_cell,
    lstm_backward,
    lstm_sequence,
)
from alphalab.deep_learning.network import Sequential, forward_network
from alphalab.ml.exceptions import MLInputError
from alphalab.ml.protocol import (
    FeatureMatrix,
    TrainingSet,
    canonical_capture,
    read_capture,
    restored,
)

__all__ = [
    "DENSE_NETWORK_KIND",
    "RECURRENT_NETWORK_KIND",
    "DenseNetwork",
    "NetworkFit",
    "NetworkTask",
    "RecurrentNetwork",
]

#: :class:`DenseNetwork`'s kind.
DENSE_NETWORK_KIND: Final = "alphalab:dense-network"

#: :class:`RecurrentNetwork`'s kind.
RECURRENT_NETWORK_KIND: Final = "alphalab:lstm"

type _Row = tuple[float, ...]


class NetworkTask(StrEnum):
    """What a network is trained to say of a row."""

    #: The label itself.
    REGRESSION = "regression"
    #: The probability that the label is one, and not nothing.
    CLASSIFICATION = "classification"


@dataclass(frozen=True, slots=True)
class NetworkFit:
    """What a network learned, and the scale it learned it on.

    Attributes:
        features: The features it was fitted on, in order.
        centres: Each one's mean over the training rows.
        scales: Each one's deviation, or one where it never moved.
        label_centre: The labels' mean, for a regression; nothing for a classifier.
        label_scale: Their deviation, or one.
        layers: Every layer's weights: a dense network's in order, and a recurrent one's four
            gates -- forget, input, candidate, output -- and its head.
    """

    features: tuple[str, ...]
    centres: _Row
    scales: _Row
    label_centre: float
    label_scale: float
    layers: tuple[DenseLayer, ...]

    def scaled(self, row: Sequence[float]) -> _Row:
        """A row on the scale the network was trained on."""

        return tuple(
            (value - centre) / scale
            for value, centre, scale in zip(row, self.centres, self.scales, strict=True)
        )


# -- what both check, and how both are written ----------------------------------


def _whole(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise MLInputError(f"{what} is a positive integer, got {value!r}.")
    return value


def _real(value: object, what: str, *, least: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise MLInputError(f"{what} is a finite number, got {value!r}.")
    if value < 0.0 if least is None else value <= least:
        bound = "at least zero" if least is None else f"above {least:g}"
        raise MLInputError(f"{what} is {bound}, got {value!r}.")
    return float(value)


def _choice[E: (NetworkTask, ActivationType)](value: object, kind: type[E], what: str) -> E:
    if not isinstance(value, kind):
        raise MLInputError(f"{what} is a {kind.__name__}, got {value!r}.")
    return value


def _checked_training(model: DenseNetwork | RecurrentNetwork, name: str) -> None:
    _choice(model.task, NetworkTask, f"A {name}'s task")
    rate = _real(model.learning_rate, "A learning rate", least=0.0)
    object.__setattr__(model, "learning_rate", rate)
    _whole(model.epochs, "How many epochs a network is trained for")
    object.__setattr__(model, "penalty", _real(model.penalty, "A weight penalty"))
    if not isinstance(model.shuffled, bool):
        raise MLInputError(f"shuffled is True or False, got {model.shuffled!r}.")


def _moments(values: Sequence[float]) -> tuple[float, float]:
    centre = math.fsum(values) / len(values)
    spread = math.sqrt(math.fsum((v - centre) ** 2 for v in values) / len(values))
    return centre, spread or 1.0


def _shrunk(layer: DenseLayer, kept: float) -> DenseLayer:
    if kept == 1.0:
        return layer
    weights = tuple(tuple(w * kept for w in row) for row in layer.weights)
    return DenseLayer(weights, layer.bias, layer.activation)


def _descended[M](
    start: M,
    rows: Sequence[_Row],
    training: TrainingSet,
    fit: NetworkFit,
    model: DenseNetwork | RecurrentNetwork,
    seed: int,
    step: Callable[[M, _Row, Callable[[float], float], float], M],
) -> M:
    """Gradient descent, a row at a time: ``step`` moves the network by one row's error."""

    if isinstance(seed, bool) or not isinstance(seed, int):
        raise MLInputError(f"A seed is an integer, got {seed!r}.")
    classifies = model.task is NetworkTask.CLASSIFICATION
    if classifies and set(training.labels) != {0.0, 1.0}:
        raise MLInputError(
            f"A classifier's labels are 0 and 1, both present, got {sorted(set(training.labels))}."
        )
    weights = training.weights or (1.0,) * len(rows)
    mean = math.fsum(weights) / len(weights)
    counts = [weight / mean for weight in weights]
    targets = [(label - fit.label_centre) / fit.label_scale for label in training.labels]
    order, draw = list(range(len(rows))), random.Random(f"{seed}/order")
    held = start
    for _ in range(model.epochs):
        if model.shuffled:
            draw.shuffle(order)
        for index in order:
            target = targets[index]

            def error(output: float, target: float = target) -> float:
                if not math.isfinite(output):
                    raise MLInputError(
                        f"The network diverged: it says {output!r}. Its learning rate of "
                        f"{model.learning_rate!r} is too high for these rows."
                    )
                return (sigmoid(output) if classifies else output) - target

            held = step(held, rows[index], error, model.learning_rate * counts[index])
    return held


def _said(task: NetworkTask, fit: NetworkFit, output: float) -> float:
    if task is NetworkTask.CLASSIFICATION:
        return sigmoid(output)
    return fit.label_centre + fit.label_scale * output


def _matched(
    features: object, fit: NetworkFit | None, name: str
) -> tuple[FeatureMatrix, NetworkFit]:
    if fit is None:
        raise MLInputError(f"This {name} is not fitted: fit it, or restore a fitted one.")
    if not isinstance(features, FeatureMatrix):
        raise MLInputError(f"A {name} predicts from a FeatureMatrix, got {features!r}.")
    if features.names != fit.features:
        raise MLInputError(
            f"The {name} was fitted on {list(fit.features)}, in that order; the rows name "
            f"{list(features.names)}."
        )
    return features, fit


def _captured(
    kind: str, hyperparameters: Mapping[str, ParamValue], fit: NetworkFit | None, name: str
) -> bytes:
    if fit is None:
        raise MLInputError(f"This {name} is not fitted: fit it, or restore a fitted one.")
    state = {
        "centres": list(fit.centres),
        "scales": list(fit.scales),
        "label_centre": fit.label_centre,
        "label_scale": fit.label_scale,
        "layers": [
            {
                "weights": [list(row) for row in layer.weights],
                "bias": list(layer.bias),
                "activation": layer.activation.name,
            }
            for layer in fit.layers
        ],
    }
    return canonical_capture(kind, hyperparameters, fit.features, state)


def _floats(values: object, count: int, where: str) -> _Row:
    if (
        not isinstance(values, list)
        or len(values) != count
        or any(not isinstance(v, float) or not math.isfinite(v) for v in values)
    ):
        raise MLInputError(f"The capture's {where} is not {count} finite floats.")
    return tuple(values)


def _read(
    state: Mapping[str, Any], features: tuple[str, ...],
    shapes: Sequence[tuple[int, int, ActivationType]],
) -> NetworkFit:  # fmt: skip
    """The fit a capture states, of exactly the layers its hyperparameters say it has."""

    if set(state) != {"centres", "scales", "label_centre", "label_scale", "layers"}:
        raise MLInputError(f"A network's state is not {sorted(state)}.")
    written = state["layers"]
    if not isinstance(written, list) or len(written) != len(shapes):
        raise MLInputError(f"The capture has not the {len(shapes)} layers it says it has.")
    layers = []
    for number, (layer, (inputs, outputs, activation)) in enumerate(
        zip(written, shapes, strict=True)
    ):
        where = f"layer {number}"
        if not isinstance(layer, dict) or set(layer) != {"weights", "bias", "activation"}:
            raise MLInputError(f"The capture's {where} is not a layer.")
        rows = layer["weights"]
        if (
            not isinstance(rows, list)
            or len(rows) != inputs
            or layer["activation"] != activation.name
        ):
            raise MLInputError(
                f"The capture's {where} is not {inputs} by {outputs} under {activation.name}."
            )
        weights = tuple(_floats(row, outputs, f"{where}'s weights") for row in rows)
        layers.append(DenseLayer(weights, _floats(layer["bias"], outputs, f"{where}'s bias"),
                                 activation))  # fmt: skip
    label = _floats([state["label_centre"], state["label_scale"]], 2, "label's scale")
    scales = _floats(state["scales"], len(features), "scales")
    if min(*scales, label[1]) <= 0.0:
        raise MLInputError("The capture's scales are above zero.")
    centres = _floats(state["centres"], len(features), "centres")
    return NetworkFit(features, centres, scales, label[0], label[1], tuple(layers))


def _stated(captured: Mapping[str, ParamValue], names: Sequence[str], kind: str) -> dict[str, Any]:
    if sorted(captured) != sorted(names):
        raise MLInputError(
            f"A {kind} states {sorted(names)}; the capture states {sorted(captured)}."
        )
    return dict(captured)


def _member[E: (NetworkTask, ActivationType)](kind: type[E], name: object) -> E:
    for member in kind:
        if member.name == name:
            return member
    raise MLInputError(f"The capture's {kind.__name__} is {name!r}, which is none.")


# -- a dense network ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DenseNetwork:
    """Layers over a row of features, each feeding the next, and one number at the end.

    Attributes:
        hidden: How many units each hidden layer has, first to last; none is a linear model.
        activation: Every hidden unit's.
        task: A regression, or a classification.
        learning_rate: How far each row's error moves the weights.
        epochs: How many times every row is seen.
        penalty: How fast each weight decays towards nothing: ``1 - learning_rate * penalty`` of it
            is kept at each step. Not a bias.
        shuffled: Whether the rows are seen in a new order each time, drawn from the seed, or
            always as they were given.
        fitted: The fit, or ``None`` for a network not yet fitted.

    Raises:
        MLInputError: If a choice is outside its range.
    """

    hidden: tuple[int, ...]
    activation: ActivationType
    task: NetworkTask
    learning_rate: float
    epochs: int
    penalty: float
    shuffled: bool
    fitted: NetworkFit | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.hidden, tuple):
            raise MLInputError(f"hidden is a tuple of layer sizes, got {self.hidden!r}.")
        for size in self.hidden:
            _whole(size, "A hidden layer's size")
        _choice(self.activation, ActivationType, "A hidden unit's activation")
        _checked_training(self, "dense network")

    @property
    def model_kind(self) -> str:
        return DENSE_NETWORK_KIND

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        return MappingProxyType(
            {
                "hidden": ",".join(map(str, self.hidden)),
                "activation": self.activation.name,
                "task": self.task.name,
                "learning_rate": self.learning_rate,
                "epochs": self.epochs,
                "penalty": self.penalty,
                "shuffled": self.shuffled,
            }
        )

    def _shapes(self, width: int) -> list[tuple[int, int, ActivationType]]:
        sizes = (width, *self.hidden, 1)
        kinds = [self.activation] * len(self.hidden) + [ActivationType.LINEAR]
        return [(a, b, kind) for a, b, kind in zip(sizes, sizes[1:], kinds, strict=False)]

    def fit(self, training: TrainingSet, *, seed: int) -> Self:
        """See :meth:`~alphalab.ml.protocol.Model.fit`."""

        fit = _prepared(training, self.task, width=None)
        shapes = self._shapes(len(fit.features))
        start = tuple(
            create_dense_layer(inputs, outputs, kind, seed=seed + number)
            for number, (inputs, outputs, kind) in enumerate(shapes)
        )
        penalty = self.penalty

        def step(
            layers: tuple[DenseLayer, ...], row: _Row, error: Callable[[float], float], rate: float
        ) -> tuple[DenseLayer, ...]:
            caches, output = forward_network(Sequential(layers), row)
            gradient: _Row = (error(output[0]),)
            moved = []
            for layer, cache in zip(reversed(layers), reversed(caches), strict=True):
                gradients = backward_dense(layer, cache, gradient)
                moved.append(apply_gradients(_shrunk(layer, 1.0 - rate * penalty), gradients, rate))
                gradient = gradients.input_gradients
            return tuple(reversed(moved))

        rows = [fit.scaled(row) for row in training.features.rows]
        layers = _descended(start, rows, training, fit, self, seed, step)
        return replace(self, fitted=replace(fit, layers=layers))

    def predict(self, features: FeatureMatrix) -> tuple[float, ...]:
        """See :meth:`~alphalab.ml.protocol.Model.predict`."""

        matrix, fit = _matched(features, self.fitted, "dense network")
        network = Sequential(fit.layers)
        return tuple(
            _said(self.task, fit, forward_network(network, fit.scaled(row))[1][0])
            for row in matrix.rows
        )

    def capture(self) -> bytes:
        """See :meth:`~alphalab.ml.protocol.Model.capture`."""

        return _captured(DENSE_NETWORK_KIND, self.hyperparameters(), self.fitted, "dense network")

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        """See :meth:`~alphalab.ml.protocol.Model.restore`."""

        capture = read_capture(artifact, DENSE_NETWORK_KIND)
        said = _stated(
            capture.hyperparameters,
            ("hidden", "activation", "task", "learning_rate", "epochs", "penalty", "shuffled"),
            DENSE_NETWORK_KIND,
        )
        sizes = str(said["hidden"])
        if sizes and not all(size.isdigit() for size in sizes.split(",")):
            raise MLInputError(f"The capture's hidden layers are {sizes!r}, which are no sizes.")
        model = cls(
            hidden=tuple(int(size) for size in sizes.split(",")) if sizes else (),
            activation=_member(ActivationType, said["activation"]),
            task=_member(NetworkTask, said["task"]),
            learning_rate=said["learning_rate"],
            epochs=said["epochs"],
            penalty=said["penalty"],
            shuffled=said["shuffled"],
        )
        fit = _read(capture.state, capture.features, model._shapes(len(capture.features)))
        return restored(replace(model, fitted=fit), artifact)


# -- a recurrent network ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecurrentNetwork:
    """An LSTM over a window, and one number from where it ends.

    A row is a window: its features are the same measures at each of ``steps`` instants, oldest
    first, so ``("ret-2", "vol-2", "ret-1", "vol-1", "ret-0", "vol-0")`` is three steps of two. Each
    measure is set to one scale over every step of it.

    Attributes:
        steps: How many instants a window has.
        hidden: How many units the cell carries.
        task: A regression, or a classification.
        learning_rate: As :attr:`DenseNetwork.learning_rate`.
        epochs: As :attr:`DenseNetwork.epochs`.
        penalty: As :attr:`DenseNetwork.penalty`.
        shuffled: As :attr:`DenseNetwork.shuffled`.
        fitted: The fit, or ``None``.

    Raises:
        MLInputError: If a choice is outside its range.
    """

    steps: int
    hidden: int
    task: NetworkTask
    learning_rate: float
    epochs: int
    penalty: float
    shuffled: bool
    fitted: NetworkFit | None = None

    def __post_init__(self) -> None:
        _whole(self.steps, "A window's steps")
        _whole(self.hidden, "A cell's size")
        _checked_training(self, "recurrent network")

    @property
    def model_kind(self) -> str:
        return RECURRENT_NETWORK_KIND

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        return MappingProxyType(
            {
                "steps": self.steps,
                "hidden": self.hidden,
                "task": self.task.name,
                "learning_rate": self.learning_rate,
                "epochs": self.epochs,
                "penalty": self.penalty,
                "shuffled": self.shuffled,
            }
        )

    def _width(self, features: Sequence[str]) -> int:
        width, over = divmod(len(features), self.steps)
        if over or not width:
            raise MLInputError(
                f"A window of {self.steps} steps has as many features at each, and "
                f"{len(features)} features are not so many times {self.steps}."
            )
        return width

    def _window(self, row: _Row) -> tuple[_Row, ...]:
        width = len(row) // self.steps
        return tuple(row[n * width : (n + 1) * width] for n in range(self.steps))

    def fit(self, training: TrainingSet, *, seed: int) -> Self:
        """See :meth:`~alphalab.ml.protocol.Model.fit`."""

        if not isinstance(training, TrainingSet):
            raise MLInputError(f"A model is fitted on a TrainingSet, got {training!r}.")
        width = self._width(training.features.names)
        fit = _prepared(training, self.task, width=width)
        start = (
            create_lstm_cell(width, self.hidden, seed),
            create_dense_layer(self.hidden, 1, ActivationType.LINEAR, seed=seed + 4),
        )
        penalty = self.penalty

        def step(
            held: tuple[LSTMCell, DenseLayer], row: _Row, error: Callable[[float], float],
            rate: float,
        ) -> tuple[LSTMCell, DenseLayer]:  # fmt: skip
            cell, head = held
            passed = lstm_sequence(cell, self._window(row))
            cache = forward_dense(head, passed[-1].state.hidden)
            back = backward_dense(head, cache, (error(cache.output[0]),))
            nothing = (0.0,) * cell.hidden_size
            gradients = lstm_backward(
                cell, passed, (*((nothing,) * (len(passed) - 1)), back.input_gradients)
            )
            kept = 1.0 - rate * penalty
            forget, admitted, candidate, output = (_shrunk(gate, kept) for gate in _gates(cell))
            decayed = LSTMCell(forget, admitted, candidate, output, cell.hidden_size)
            return (
                apply_lstm_gradients(decayed, gradients, rate),
                apply_gradients(_shrunk(head, kept), back, rate),
            )

        rows = [fit.scaled(row) for row in training.features.rows]
        cell, head = _descended(start, rows, training, fit, self, seed, step)
        return replace(self, fitted=replace(fit, layers=(*_gates(cell), head)))

    def predict(self, features: FeatureMatrix) -> tuple[float, ...]:
        """See :meth:`~alphalab.ml.protocol.Model.predict`."""

        matrix, fit = _matched(features, self.fitted, "recurrent network")
        forget, admitted, candidate, output, head = fit.layers
        cell = LSTMCell(forget, admitted, candidate, output, self.hidden)
        return tuple(
            _said(
                self.task, fit,
                forward_dense(
                    head, lstm_sequence(cell, self._window(fit.scaled(row)))[-1].state.hidden
                ).output[0],
            )
            for row in matrix.rows
        )  # fmt: skip

    def capture(self) -> bytes:
        """See :meth:`~alphalab.ml.protocol.Model.capture`."""

        return _captured(
            RECURRENT_NETWORK_KIND, self.hyperparameters(), self.fitted, "recurrent network"
        )

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        """See :meth:`~alphalab.ml.protocol.Model.restore`."""

        capture = read_capture(artifact, RECURRENT_NETWORK_KIND)
        said = _stated(
            capture.hyperparameters,
            ("steps", "hidden", "task", "learning_rate", "epochs", "penalty", "shuffled"),
            RECURRENT_NETWORK_KIND,
        )
        model = cls(
            steps=said["steps"],
            hidden=said["hidden"],
            task=_member(NetworkTask, said["task"]),
            learning_rate=said["learning_rate"],
            epochs=said["epochs"],
            penalty=said["penalty"],
            shuffled=said["shuffled"],
        )
        joined = model.hidden + model._width(capture.features)
        gate, tanh = ActivationType.SIGMOID, ActivationType.TANH
        shapes = [(joined, model.hidden, kind) for kind in (gate, gate, tanh, gate)]
        fit = _read(capture.state, capture.features,
                    [*shapes, (model.hidden, 1, ActivationType.LINEAR)])  # fmt: skip
        return restored(replace(model, fitted=fit), artifact)


def _gates(cell: LSTMCell) -> tuple[DenseLayer, DenseLayer, DenseLayer, DenseLayer]:
    return cell.forget_gate, cell.input_gate, cell.candidate_gate, cell.output_gate


def _prepared(training: object, task: NetworkTask, *, width: int | None) -> NetworkFit:
    """The scale a network is trained on: each feature's, or each measure's of a window."""

    if not isinstance(training, TrainingSet):
        raise MLInputError(f"A model is fitted on a TrainingSet, got {training!r}.")
    names, rows = training.features.names, training.features.rows
    count = len(names)
    every = count if width is None else width
    moments = [
        _moments([row[column] for row in rows for column in range(measure, count, every)])
        for measure in range(every)
    ]
    centre, scale = _moments(training.labels) if task is NetworkTask.REGRESSION else (0.0, 1.0)
    return NetworkFit(
        names,
        tuple(moments[column % every][0] for column in range(count)),
        tuple(moments[column % every][1] for column in range(count)),
        centre,
        scale,
        (),
    )
