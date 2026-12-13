"""Strategies composed from parts (v4.3, WS-10).

A strategy is any object with :class:`~alphalab.strategy.protocol.StrategyProtocol`'s
hooks. Nothing here changes that protocol or how a run treats a strategy: these
are conveniences in user space, each deterministic, built only on
:mod:`alphalab.strategy` and :mod:`alphalab.common`.

* :func:`start_ensemble` starts several strategies in one run, each under its
  own identity. The pipeline nets what they ask for and keeps each one's signed
  contribution on every netted order (ADR-0015), so each fill is attributed to
  the members that asked for it.
* :class:`Staged` is one strategy assembled from three declared stages:
  - a :class:`Signal`, which reads the records the strategy receives and scores
    assets;
  - a :class:`Construction`, which turns scores into target weights;
  - an :class:`Expression`, which turns weights into the intents the strategy
    asks for, its execution preference among them.
  Each stage is the researcher's or one of the reference stages here:
  :class:`TopScores` and :class:`TargetWeightIntents`.

A stage that reads models or features belongs to the package that holds them:
:class:`~alphalab.ml.strategy.ModelSignal` scores assets by a fitted model's
predictions, and :class:`~alphalab.reinforcement_learning.PolicyStrategy`
trades a trained policy.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

from alphalab.common.order_terms import OrderTerms
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, SliceClosed
from alphalab.strategy.exceptions import StrategyValidationError
from alphalab.strategy.protocol import BaseStrategy, StrategyProtocol
from alphalab.strategy.runtime import start_strategy
from alphalab.strategy.state import RuntimeState

__all__ = [
    "Construction",
    "Expression",
    "Member",
    "Signal",
    "Staged",
    "TargetWeightIntents",
    "TopScores",
    "start_ensemble",
]


# --------------------------------------------------------------------------- #
# An ensemble: several strategies in one run
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Member:
    """One strategy of an ensemble.

    Attributes:
        strategy_id: Its identity in the run, unique among the members.
        instance: The strategy.
        config: Its configuration, as :func:`start_strategy` takes it.
        subscriptions: The topics it is called for.
    """

    strategy_id: str
    instance: StrategyProtocol
    config: Any
    subscriptions: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.strategy_id, str) or not self.strategy_id:
            raise StrategyValidationError(f"Member.strategy_id is text, got {self.strategy_id!r}.")
        if not isinstance(self.subscriptions, frozenset):
            raise StrategyValidationError(
                f"Member.subscriptions is a frozenset of topic names, got {self.subscriptions!r}."
            )


def start_ensemble(state: RuntimeState, members: Sequence[Member], *, at: float) -> RuntimeState:
    """``state`` with every member registered and started, in order, at ``at``.

    Each member is started by :func:`start_strategy`, the supervisor's four
    transitions, so an ensemble is exactly the strategies started one by one.

    Raises:
        StrategyValidationError: If there is no member, a member is not a
            :class:`Member`, or two share an identity.
    """

    if not isinstance(members, Sequence) or isinstance(members, str) or not members:
        raise StrategyValidationError(f"An ensemble has at least one member, got {members!r}.")
    identities = []
    for member in members:
        if not isinstance(member, Member):
            raise StrategyValidationError(f"An ensemble's member is a Member, got {member!r}.")
        identities.append(member.strategy_id)
    if len(set(identities)) != len(identities):
        raise StrategyValidationError(
            f"An ensemble's members have unique identities: {identities}."
        )
    for member in members:
        state = start_strategy(
            state,
            member.strategy_id,
            member.instance,
            config=member.config,
            subscriptions=member.subscriptions,
            at=at,
        )
    return state


# --------------------------------------------------------------------------- #
# A staged strategy: signal -> construction -> expression
# --------------------------------------------------------------------------- #


@runtime_checkable
class Signal(Protocol):
    """Reads the records a strategy receives, and scores assets.

    ``scores`` returns ``None`` until the signal can score -- a window not yet
    full -- and then a score for each asset it ranks. Its state is captured and
    restored with the strategy's, so a resumed run scores as the uninterrupted
    run would.
    """

    def read(self, record: Any) -> None:
        """Take one market record: a bar, a quote or a tick."""
        ...

    def scores(self, timestamp: float) -> Mapping[str, float] | None:
        """Each asset's score at ``timestamp``, or ``None`` until it can score."""
        ...

    def capture(self) -> Any:
        """What the signal holds, as plain values."""
        ...

    def restore(self, state: Any) -> None:
        """Hold what :meth:`capture` stated."""
        ...


@runtime_checkable
class Construction(Protocol):
    """Turns scores into target weights of the strategy's capital."""

    def weights(self, scores: Mapping[str, float]) -> Mapping[str, Decimal]:
        """Each asset's target weight; an asset weighted zero is to be held at none."""
        ...


@runtime_checkable
class Expression(Protocol):
    """Turns target weights into the intents a strategy asks for."""

    def intents(
        self, strategy_id: str, weights: Mapping[str, Decimal], timestamp: float
    ) -> tuple[Intent, ...]:
        """The intents that ask for ``weights`` at ``timestamp``."""
        ...


class Staged(BaseStrategy):
    """A strategy assembled from a signal, a construction and an expression.

    Every market record it receives is read by the signal. At each slice from
    ``trade_from`` on, the signal's scores, once it has them, are turned into
    weights by the construction and into intents by the expression. Before
    ``trade_from`` it only reads, as a warm-up does. Its captured state is the
    signal's.

    Args:
        strategy_id: Its identity in the run; it stamps every intent.
        signal: What reads and scores.
        construction: What weighs.
        expression: What asks.
        trade_from: The first slice it may decide at.

    Raises:
        StrategyValidationError: If a stage does not implement its protocol.
    """

    def __init__(
        self,
        strategy_id: str,
        *,
        signal: Signal,
        construction: Construction,
        expression: Expression,
        trade_from: float,
    ) -> None:
        for name, stage, kind in (
            ("signal", signal, Signal),
            ("construction", construction, Construction),
            ("expression", expression, Expression),
        ):
            if not isinstance(stage, kind):
                raise StrategyValidationError(
                    f"A staged strategy's {name} implements {kind.__name__}, got {stage!r}."
                )
        if not isinstance(strategy_id, str) or not strategy_id:
            raise StrategyValidationError(f"strategy_id is text, got {strategy_id!r}.")
        self._strategy_id = strategy_id
        self._signal = signal
        self._construction = construction
        self._expression = expression
        self._trade_from = float(trade_from)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._signal.read(event.bar)
        return ()

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._signal.read(event.quote)
        return ()

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._signal.read(event.tick)
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if event.timestamp < self._trade_from:
            return ()
        scores = self._signal.scores(event.timestamp)
        if scores is None:
            return ()
        weights = self._construction.weights(scores)
        return self._expression.intents(self._strategy_id, weights, event.timestamp)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"signal": self._signal.capture()}

    def restore_state(self, payload: Any, version: int) -> None:
        if version != 1:
            raise StrategyValidationError(
                f"A staged strategy reads state version 1, got {version}."
            )
        self._signal.restore(payload["signal"])


# --------------------------------------------------------------------------- #
# Reference stages
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class TopScores:
    """``gross / count`` on each of the ``count`` best scores, the rest held at none.

    Each of the ``count`` assets with the highest scores is weighted
    ``gross / count``, even when fewer assets are scored, so no position grows
    past what was declared. Every other scored asset is weighted zero, so a
    position it held is closed. Ties go to the asset whose identifier sorts
    first, so the same scores give the same weights on every host.

    Attributes:
        count: How many assets are held.
        gross: The share of capital they hold together, positive.
    """

    count: int
    gross: Decimal

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise StrategyValidationError(f"TopScores.count is at least 1, got {self.count!r}.")
        if type(self.gross) is not Decimal or not self.gross.is_finite() or self.gross <= 0:
            raise StrategyValidationError(
                f"TopScores.gross is a positive Decimal, got {self.gross!r}."
            )

    def weights(self, scores: Mapping[str, float]) -> Mapping[str, Decimal]:
        """``gross / count`` on each of the ``count`` best scores, zero on the rest.

        Raises:
            StrategyValidationError: If a score is not a finite number.
        """

        for asset, score in scores.items():
            if isinstance(score, bool) or not isinstance(score, int | float):
                raise StrategyValidationError(f"{asset}'s score is a number, got {score!r}.")
            if not math.isfinite(score):
                raise StrategyValidationError(f"{asset}'s score is finite, got {score!r}.")
        ranked = sorted(scores, key=lambda asset: (-scores[asset], asset))
        held = set(ranked[: self.count])
        each = self.gross / self.count
        return {asset: (each if asset in held else Decimal(0)) for asset in sorted(scores)}


@dataclass(frozen=True, slots=True)
class TargetWeightIntents:
    """Each weight asked for as a ``TARGET_WEIGHT`` intent, under declared order terms.

    The terms are the execution preference: market orders, or limit orders with
    their price and time in force. They are required, never assumed.

    Attributes:
        terms: The terms every intent carries.
    """

    terms: OrderTerms

    def __post_init__(self) -> None:
        if not isinstance(self.terms, OrderTerms):
            raise StrategyValidationError(
                f"TargetWeightIntents.terms is an OrderTerms, got {self.terms!r}."
            )

    def intents(
        self, strategy_id: str, weights: Mapping[str, Decimal], timestamp: float
    ) -> tuple[Intent, ...]:
        """One ``TARGET_WEIGHT`` intent an asset, in the assets' sorted order."""

        return tuple(
            Intent(
                strategy_id=strategy_id,
                instrument=asset,
                target=weights[asset],
                terms=self.terms,
                timestamp=timestamp,
                kind=IntentKind.TARGET_WEIGHT,
            )
            for asset in sorted(weights)
        )
