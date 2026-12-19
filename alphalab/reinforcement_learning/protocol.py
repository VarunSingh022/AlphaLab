"""What an environment, a step and a trained policy are, and an agent's actions (v4.3, ADR-0069).

An :class:`Environment` has gym's shape without the dependency: ``reset(seed)``
begins an episode and returns its first :class:`Observation`; ``step(action)``
takes one decision and returns a :class:`Transition`. A :class:`Policy` is what a
trained agent leaves -- declared, deterministic in what it does, and captured as
bytes, so that it is named by its artifact rather than by the run that trained it
(ADR-0064's rule for a model).

An action is never interpreted. A space states what it means:

* :class:`DiscreteActions` -- a tuple of choices, each a target weight for every
  traded asset; the action is a choice's index.
* :class:`ContinuousActions` -- a bound on each weight and on their gross sum; the
  action is one weight per asset.

Both become ``TARGET_WEIGHT`` intents (:func:`weight_intents`): the signed
fraction of the strategy's capital it wants to hold in each asset. An action
outside its space is refused, never clipped -- a silent adjustment would train an
agent on decisions it did not take.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Protocol, Self

from alphalab.common.types import ParamValue
from alphalab.reinforcement_learning.exceptions import RLInputError
from alphalab.strategy.events import Intent, IntentKind

__all__ = [
    "ActionSpace",
    "AgentAction",
    "ContinuousActions",
    "DiscreteActions",
    "Environment",
    "Observation",
    "Policy",
    "Transition",
    "weight_intents",
]

#: An agent's decision: a :class:`DiscreteActions` index, or one
#: :class:`ContinuousActions` weight per asset.
type AgentAction = int | tuple[float, ...]


def _finite(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise RLInputError(f"{where} is a number, got {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise RLInputError(f"{where} is finite, got {number!r}.")
    return number


@dataclass(frozen=True, slots=True)
class Observation:
    """What an agent sees at a decision: an instant, and the values the environment declares.

    Attributes:
        timestamp: The instant the observation was taken at.
        names: Each value's name, in order and unique.
        values: The values, finite and as many as the names.
    """

    timestamp: float
    names: tuple[str, ...]
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        _finite(self.timestamp, "An observation's timestamp")
        if not isinstance(self.names, tuple) or not all(isinstance(n, str) for n in self.names):
            raise RLInputError(f"An observation's names are a tuple of text, got {self.names!r}.")
        if len(set(self.names)) != len(self.names):
            raise RLInputError(f"An observation's names are unique, got {self.names!r}.")
        if not isinstance(self.values, tuple) or len(self.values) != len(self.names):
            raise RLInputError(
                f"An observation has one value per name: {len(self.names)} names, "
                f"values {self.values!r}."
            )
        for name, value in zip(self.names, self.values, strict=True):
            if type(value) is not float or not math.isfinite(value):
                raise RLInputError(f"{name!r} is a finite float, got {value!r}.")


@dataclass(frozen=True, slots=True)
class Transition:
    """One step's outcome.

    Attributes:
        observation: What the agent sees next; the last one when ``done``.
        reward: The step's reward, in the account's base currency.
        done: Whether the episode is over: no further step is taken.
        info: What the step did -- fills and refusals -- read-only.
    """

    observation: Observation
    reward: Decimal
    done: bool
    info: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not isinstance(self.observation, Observation):
            raise RLInputError(f"A transition carries an Observation, got {self.observation!r}.")
        if type(self.reward) is not Decimal or not self.reward.is_finite():
            raise RLInputError(f"A reward is a finite Decimal, got {self.reward!r}.")
        if type(self.done) is not bool:
            raise RLInputError(f"done is a bool, got {self.done!r}.")
        if not isinstance(self.info, MappingProxyType):
            object.__setattr__(self, "info", MappingProxyType(dict(self.info)))


class Environment(Protocol):
    """An episode an agent steps through (gym's shape, without the dependency)."""

    def reset(self, seed: int) -> Observation:
        """Begin the episode ``seed`` names, and return its first observation."""
        ...

    def step(self, action: AgentAction) -> Transition:
        """Take ``action`` at the current decision, and return what followed."""
        ...


class Policy(Protocol):
    """A trained agent: declared, deterministic in what it does, and captured as bytes.

    Exploration belongs to the learner that trained the policy, drawn from the
    learner's own seed; a policy's :meth:`act` gives the same action for the
    same observation, so its evaluation is reproducible.
    """

    @property
    def policy_kind(self) -> str:
        """The family and its implementation, such as ``"alphalab:linear-softmax"``."""
        ...

    def hyperparameters(self) -> Mapping[str, ParamValue]:
        """Every choice the policy was given."""
        ...

    def act(self, observation: Observation) -> AgentAction:
        """The action for ``observation``."""
        ...

    def capture(self) -> bytes:
        """The policy's canonical bytes."""
        ...

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        """The policy ``artifact`` captures; refused if it is not one."""
        ...


@dataclass(frozen=True, slots=True)
class DiscreteActions:
    """Declared choices, each a target weight for every traded asset.

    Attributes:
        choices: The choices, in order; the action is a choice's index. Every
            choice holds one finite weight per asset.
    """

    choices: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        if not isinstance(self.choices, tuple) or not self.choices:
            raise RLInputError(
                f"DiscreteActions declares a tuple of choices, got {self.choices!r}."
            )
        width = None
        for index, choice in enumerate(self.choices):
            if not isinstance(choice, tuple) or not choice:
                raise RLInputError(f"Choice {index} is a tuple of weights, got {choice!r}.")
            for weight in choice:
                _finite(weight, f"Choice {index}'s weight")
            if width is not None and len(choice) != width:
                raise RLInputError(
                    f"Every choice weighs the same assets: choice {index} has {len(choice)} "
                    f"weights, the first {width}."
                )
            width = len(choice)

    @property
    def width(self) -> int:
        """How many assets every choice weighs."""
        return len(self.choices[0])

    def weights(self, action: object) -> tuple[float, ...]:
        """The target weights ``action`` chooses.

        Raises:
            RLInputError: If ``action`` is not an index of a choice.
        """

        if isinstance(action, bool) or not isinstance(action, int):
            raise RLInputError(f"A discrete action is a choice's index, got {action!r}.")
        if not 0 <= action < len(self.choices):
            raise RLInputError(
                f"Action {action} names no choice: there are {len(self.choices)}, indexed from 0."
            )
        return tuple(float(weight) for weight in self.choices[action])


@dataclass(frozen=True, slots=True)
class ContinuousActions:
    """A weight per asset, each within declared bounds and their gross sum bounded.

    Attributes:
        width: How many assets an action weighs.
        lower: The least weight an asset may be given.
        upper: The most.
        gross: The most the absolute weights may sum to.
    """

    width: int
    lower: float
    upper: float
    gross: float

    def __post_init__(self) -> None:
        if isinstance(self.width, bool) or not isinstance(self.width, int) or self.width < 1:
            raise RLInputError(f"ContinuousActions weighs at least one asset, got {self.width!r}.")
        lower = _finite(self.lower, "ContinuousActions.lower")
        upper = _finite(self.upper, "ContinuousActions.upper")
        gross = _finite(self.gross, "ContinuousActions.gross")
        if lower > upper:
            raise RLInputError(f"ContinuousActions.lower {lower!r} exceeds upper {upper!r}.")
        if gross <= 0.0:
            raise RLInputError(f"ContinuousActions.gross is positive, got {gross!r}.")

    def weights(self, action: object) -> tuple[float, ...]:
        """``action``'s weights, refused unless every bound holds.

        Raises:
            RLInputError: If ``action`` is not ``width`` finite weights, a weight
                is out of its bounds, or their absolute values sum past ``gross``.
        """

        if not isinstance(action, tuple) or len(action) != self.width:
            raise RLInputError(f"An action weighs {self.width} assets, got {action!r}.")
        weights = tuple(_finite(weight, "A weight") for weight in action)
        for index, weight in enumerate(weights):
            if not self.lower <= weight <= self.upper:
                raise RLInputError(
                    f"Weight {index}, {weight!r}, is outside [{self.lower!r}, {self.upper!r}]: "
                    "an action is refused, never clipped."
                )
        total = math.fsum(abs(weight) for weight in weights)
        if total > self.gross:
            raise RLInputError(
                f"The weights' absolute values sum to {total!r}, past the gross bound "
                f"{self.gross!r}: an action is refused, never scaled."
            )
        return weights


#: The spaces an agent's action may be declared in.
type ActionSpace = DiscreteActions | ContinuousActions


def weight_intents(
    strategy_id: str, assets: tuple[str, ...], weights: tuple[float, ...], timestamp: float
) -> tuple[Intent, ...]:
    """The ``TARGET_WEIGHT`` intents that hold ``weights`` of the strategy's capital in ``assets``.

    A weight is written as its shortest decimal (``0.25``, not its binary
    expansion), so an action and its intent read alike.

    Raises:
        RLInputError: If there is not one weight per asset.
    """

    if len(weights) != len(assets):
        raise RLInputError(f"One weight per asset: {len(assets)} assets, weights {weights!r}.")
    return tuple(
        Intent(
            strategy_id=strategy_id,
            instrument=asset,
            target=Decimal(repr(weight)),
            timestamp=timestamp,
            kind=IntentKind.TARGET_WEIGHT,
        )
        for asset, weight in zip(assets, weights, strict=True)
    )
