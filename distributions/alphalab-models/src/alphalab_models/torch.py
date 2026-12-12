"""PyTorch: a feed-forward network as a research model (v4.3, M12, ADR-0069 section 5, ADR-0064).

:class:`FeedForwardNetwork` is a network of declared layers -- its hidden widths,
activation, optimiser, learning rate, epochs, batch size and weight decay, each
required -- fitted on an :class:`~alphalab.ml.protocol.TrainingSet` and captured
as bytes, so a strategy declares it by its artifact and a backtest restores it
byte for byte (ADR-0064). A regression network predicts values under mean
squared error; a classification network predicts P(label 1) under the logistic
loss, its labels 0 and 1.

A fit is deterministic on its host: in 64-bit floats, on one CPU thread, with
torch's deterministic algorithms, its initial weights and every epoch's batch
order drawn from a generator seeded by the fit's seed -- and torch's process-wide
settings put back as they were. Another host's arithmetic may differ in the last
bit, and then its bytes do too: the trained artifact, not the training run, is
the model's identity (plan section I.2).

The artifact is the adapters' canonical header -- the scheme, the kind, the
features, torch's and the adapter's versions, the stated parameters and the
payload's SHA-256 -- then the payload: every parameter tensor's name, shape and
values as canonical JSON, each 64-bit value written exactly. A restore unpickles
nothing: it builds the declared network and loads those values into it, and the
restored network's own capture must be the bytes it came from.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Any, Final, Self

import torch

from alphalab.common.types import ParamValue
from alphalab.ml.exceptions import MLInputError
from alphalab.ml.protocol import FeatureMatrix, TrainingSet
from alphalab_models._capture import (
    ADAPTER_VERSION,
    captured,
    constructed,
    matched,
    read,
    require_binary,
    require_training,
    stated,
    unfitted,
)

__all__ = ["ACTIVATIONS", "OPTIMISERS", "TASKS", "TORCH_SCHEME", "FeedForwardNetwork"]

#: The scheme tag of a PyTorch artifact's header.
TORCH_SCHEME: Final = "alphalab-models.torch.v1"
#: What a network predicts, and the loss it is fitted under.
TASKS: Final = ("regression", "classification")
#: The activations a hidden layer may take.
ACTIVATIONS: Final = ("relu", "tanh")
#: The optimisers a fit may take, torch's own.
OPTIMISERS: Final = ("adam", "sgd")

_KIND: Final = "torch:FeedForwardNetwork"
_HEADER_KEYS: Final = frozenset(
    {"scheme", "model_kind", "features", "torch", "adapter", "parameters", "payload_sha256"}
)
_SEEDS: Final = 2**64


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise MLInputError(f"FeedForwardNetwork.{name} is a positive integer, got {value!r}.")
    return value


def _finite(value: object, name: str, *, positive: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise MLInputError(f"FeedForwardNetwork.{name} is a finite number, got {value!r}.")
    number = float(value)
    if (number <= 0.0) if positive else (number < 0.0):
        bound = "positive" if positive else "not negative"
        raise MLInputError(f"FeedForwardNetwork.{name} is {bound}, got {number!r}.")
    return number


@contextlib.contextmanager
def _deterministic() -> Iterator[None]:
    """One thread and torch's deterministic algorithms, process-wide settings restored after."""

    threads = torch.get_num_threads()
    deterministic = torch.are_deterministic_algorithms_enabled()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    try:
        yield
    finally:
        torch.use_deterministic_algorithms(deterministic)
        torch.set_num_threads(threads)


class FeedForwardNetwork:
    """A feed-forward network of declared layers as a research model.

    Args:
        task: ``"regression"`` or ``"classification"``.
        hidden: The hidden layers' widths, in order; ``()`` for no hidden layer.
        activation: ``"relu"`` or ``"tanh"``, after every hidden layer.
        optimiser: ``"adam"`` or ``"sgd"``.
        learning_rate: The optimiser's step size, positive.
        epochs: Passes over the training set.
        batch_size: Rows a step reads.
        weight_decay: The optimiser's L2 penalty, not negative.

    Raises:
        MLInputError: If any choice is not one this docstring lists.
    """

    __slots__ = ("_features", "_network", "_parameters")

    def __init__(
        self,
        *,
        task: str,
        hidden: tuple[int, ...],
        activation: str,
        optimiser: str,
        learning_rate: float,
        epochs: int,
        batch_size: int,
        weight_decay: float,
    ) -> None:
        if task not in TASKS:
            raise MLInputError(f"FeedForwardNetwork.task is one of {TASKS}, got {task!r}.")
        if activation not in ACTIVATIONS:
            raise MLInputError(
                f"FeedForwardNetwork.activation is one of {ACTIVATIONS}, got {activation!r}."
            )
        if optimiser not in OPTIMISERS:
            raise MLInputError(
                f"FeedForwardNetwork.optimiser is one of {OPTIMISERS}, got {optimiser!r}."
            )
        if not isinstance(hidden, tuple):
            raise MLInputError(f"FeedForwardNetwork.hidden is a tuple of widths, got {hidden!r}.")
        for width in hidden:
            _positive_int(width, "hidden's width")
        self._parameters: dict[str, Any] = {
            "task": task,
            "hidden": hidden,
            "activation": activation,
            "optimiser": optimiser,
            "learning_rate": _finite(learning_rate, "learning_rate", positive=True),
            "epochs": _positive_int(epochs, "epochs"),
            "batch_size": _positive_int(batch_size, "batch_size"),
            "weight_decay": _finite(weight_decay, "weight_decay", positive=False),
        }
        self._features: tuple[str, ...] | None = None
        self._network: torch.nn.Sequential | None = None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, FeedForwardNetwork):
            return NotImplemented
        if self._network is None or other._network is None:
            return self is other
        return self.capture() == other.capture()

    def __hash__(self) -> int:
        return hash(self.capture()) if self._network is not None else id(self)

    def __repr__(self) -> str:
        state = "fitted" if self._network is not None else "unfitted"
        return f"FeedForwardNetwork({self._parameters['task']}, {state})"

    @property
    def model_kind(self) -> str:
        """``torch:FeedForwardNetwork``."""

        return _KIND

    @property
    def features(self) -> tuple[str, ...] | None:
        """The features a fitted model was fitted on, in column order; ``None`` before a fit."""

        return self._features

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        """Every choice, a tuple of widths written as its ``repr``."""

        return MappingProxyType(
            {
                name: repr(value) if isinstance(value, tuple) else value
                for name, value in sorted(self._parameters.items())
            }
        )

    def _built(self, width: int, generator: torch.Generator | None) -> torch.nn.Sequential:
        """The declared network over ``width`` features, its weights drawn from ``generator``.

        Every layer's weights and bias are uniform within one over the root of its
        inputs, as torch draws a linear layer's; without a generator they are left
        to be loaded. Torch's global generator is left as it was.
        """

        activation = self._parameters["activation"]
        # A linear layer's constructor draws from torch's global generator; the
        # caller's stream is put back, and the weights are this fit's own draws.
        with torch.random.fork_rng(devices=[]):
            layers: list[torch.nn.Module] = []
            inputs = width
            for size in self._parameters["hidden"]:
                layers.append(torch.nn.Linear(inputs, size, dtype=torch.float64))
                layers.append(torch.nn.ReLU() if activation == "relu" else torch.nn.Tanh())
                inputs = size
            layers.append(torch.nn.Linear(inputs, 1, dtype=torch.float64))
            network = torch.nn.Sequential(*layers)
        if generator is not None:
            with torch.no_grad():
                for layer in network:
                    if isinstance(layer, torch.nn.Linear):
                        bound = 1.0 / math.sqrt(layer.in_features)
                        for tensor in (layer.weight, layer.bias):
                            draw = torch.rand(
                                tensor.shape, generator=generator, dtype=torch.float64
                            )
                            tensor.copy_((draw * 2.0 - 1.0) * bound)
        return network

    def fit(self, training: TrainingSet, *, seed: int) -> Self:
        """A new model: the declared network fitted on ``training``, its draws from ``seed``.

        Raises:
            MLInputError: If ``training`` is not a TrainingSet, the seed is not
                an integer, or a classification network's labels are not 0 and
                1, both present.
        """

        training = require_training(training, seed)
        classifying = self._parameters["task"] == "classification"
        if classifying:
            require_binary(training, self.model_kind)
        with _deterministic():
            generator = torch.Generator().manual_seed(seed % _SEEDS)
            network = self._built(len(training.features.names), generator)
            design = torch.tensor(training.features.rows, dtype=torch.float64)
            labels = torch.tensor(training.labels, dtype=torch.float64)
            weights = (
                None
                if training.weights is None
                else torch.tensor(training.weights, dtype=torch.float64)
            )
            optimiser = self._optimiser(network)
            rows = len(training.labels)
            size = self._parameters["batch_size"]
            for _ in range(self._parameters["epochs"]):
                order = torch.randperm(rows, generator=generator)
                for start in range(0, rows, size):
                    batch = order[start : start + size]
                    optimiser.zero_grad()
                    output = network(design[batch]).squeeze(-1)
                    if classifying:
                        losses = torch.nn.functional.binary_cross_entropy_with_logits(
                            output, labels[batch], reduction="none"
                        )
                    else:
                        losses = (output - labels[batch]) ** 2
                    if weights is None:
                        loss = losses.mean()
                    else:
                        loss = (losses * weights[batch]).sum() / weights[batch].sum()
                    loss.backward()  # type: ignore[no-untyped-call]
                    optimiser.step()
        return self._fitted(network, training.features.names)

    def _optimiser(self, network: torch.nn.Sequential) -> torch.optim.Optimizer:
        rate = self._parameters["learning_rate"]
        decay = self._parameters["weight_decay"]
        if self._parameters["optimiser"] == "adam":
            return torch.optim.Adam(network.parameters(), lr=rate, weight_decay=decay)
        return torch.optim.SGD(network.parameters(), lr=rate, weight_decay=decay)

    def _fitted(self, network: torch.nn.Sequential, features: tuple[str, ...]) -> Self:
        model = type(self)(**self._parameters)
        model._network = network.eval()
        model._features = features
        return model

    def predict(self, features: FeatureMatrix) -> tuple[float, ...]:
        """A regression's values, or a classification's P(label 1), one per row.

        Raises:
            MLInputError: If the model is not fitted, or the rows name other
                features or another order.
        """

        if self._network is None or self._features is None:
            raise unfitted(self.model_kind)
        matrix = matched(features, self._features, self.model_kind)
        if not matrix.rows:
            return ()
        with torch.no_grad():
            output = self._network(torch.tensor(matrix.rows, dtype=torch.float64)).squeeze(-1)
            if self._parameters["task"] == "classification":
                output = torch.sigmoid(output)
        return tuple(float(value) for value in output.tolist())

    def _payload(self) -> bytes:
        assert self._network is not None
        tensors = [
            [name, list(tensor.shape), tensor.detach().reshape(-1).tolist()]
            for name, tensor in self._network.state_dict().items()
        ]
        return json.dumps(
            {"tensors": tensors}, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")

    def capture(self) -> bytes:
        """The canonical header, a newline, and every parameter tensor's values, exactly.

        Raises:
            MLInputError: If the model is not fitted.
        """

        if self._network is None or self._features is None:
            raise unfitted(self.model_kind)
        payload = self._payload()
        header = {
            "scheme": TORCH_SCHEME,
            "model_kind": self.model_kind,
            "features": list(self._features),
            "torch": torch.__version__,
            "adapter": ADAPTER_VERSION,
            "parameters": stated(self._parameters, self.model_kind),
            "payload_sha256": hashlib.sha256(payload).hexdigest(),
        }
        return captured(header, payload)

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        """The fitted network ``artifact`` captures: built as declared, its values loaded.

        Raises:
            MLInputError: If the artifact is not a canonical capture of this
                adapter's scheme, was captured under another torch, or its
                payload does not hold the declared network's tensors.
        """

        header, payload, features = read(
            artifact,
            framework="PyTorch",
            scheme=TORCH_SCHEME,
            keys=_HEADER_KEYS,
            version_key="torch",
            version=torch.__version__,
            promise="a network's arithmetic is held to the torch it was captured under.",
        )
        if header["model_kind"] != _KIND:
            raise MLInputError(f"The artifact holds a {header['model_kind']}, not a {_KIND}.")
        model = cls(**constructed(header["parameters"]))
        network = model._built(len(features), None)
        try:
            tensors = json.loads(payload.decode("ascii"))["tensors"]
            state = network.state_dict()
            if [name for name, _, _ in tensors] != list(state):
                raise ValueError("the tensors are not the declared network's")
            loaded = {
                name: torch.tensor(values, dtype=torch.float64).reshape(shape)
                for name, shape, values in tensors
            }
            network.load_state_dict(loaded)
        except (KeyError, TypeError, ValueError, RuntimeError) as refusal:
            raise MLInputError(
                f"The artifact's payload is not this network: {refusal}"
            ) from refusal
        restored = model._fitted(network, features)
        if restored.capture() != artifact:
            raise MLInputError(
                "The bytes describe a FeedForwardNetwork but are not its canonical capture; one "
                "model has one artifact."
            )
        return restored
