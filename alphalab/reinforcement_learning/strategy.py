"""A trained policy trading in a run, and a policy filed by its artifact (v4.3, ADR-0069).

:class:`PolicyStrategy` makes evaluating a policy an ordinary backtest. It reads
the traded assets' records into the very
:class:`~alphalab.reinforcement_learning.observing.ObservationBuilder` the episode
driver uses, and at each slice from ``trade_from`` on asks the policy for an
action and holds the target weights its declared space gives -- the decisions an
episode of :mod:`alphalab.backtesting.episodes` takes at the same slices, so the
same policy over the same records leaves the same P&L. Subscribe it to the
records its features read (bars, quotes or ticks) and to ``slices``.

A trial's runner trains a policy on its fit window, files it
(:func:`file_policy`), and returns inputs whose strategy restores it by its
artifact id (:func:`restore_policy`): the ledger counts every evaluated policy as
it counts any trial (ADR-0072), and a :class:`PolicyRecord` keeps what the policy
was trained from beside it, never in its name.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from alphalab.common.instant import kept_instant
from alphalab.common.types import ParamValue
from alphalab.model_registry.artifact_store import ARTIFACT_URI_SCHEME, ArtifactStore
from alphalab.model_registry.registry import ArtifactRef
from alphalab.reinforcement_learning.exceptions import RLInputError
from alphalab.reinforcement_learning.observing import ObservationBuilder, ObservationSpec
from alphalab.reinforcement_learning.protocol import (
    ContinuousActions,
    DiscreteActions,
    Policy,
    weight_intents,
)
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, SliceClosed
from alphalab.strategy.protocol import BaseStrategy

__all__ = ["PolicyRecord", "PolicyStrategy", "file_policy", "record_policy", "restore_policy"]


@dataclass(frozen=True, slots=True)
class PolicyRecord:
    """What a filed policy was trained from: kept beside its artifact, never in its name.

    Attributes:
        artifact_id: The policy's name, ``alphalab-artifact:sha256:<hex>``.
        policy_kind: The policy's kind.
        hyperparameters: Every choice it was given.
        seed: The seed its training was given.
        environment_id: The environment it was trained on
            (:attr:`~alphalab.backtesting.episodes.EpisodeEnvironment.environment_id`).
    """

    artifact_id: str
    policy_kind: str
    hyperparameters: Mapping[str, ParamValue]
    seed: int
    environment_id: str


def file_policy(policy: Policy, store: ArtifactStore) -> str:
    """File a policy's captured bytes in ``store``; return the artifact id naming them.

    Filing the same bytes again returns the same id: the same content is the
    same policy.

    Raises:
        RLInputError: If the policy's capture is not bytes.
    """

    payload = policy.capture()
    if not isinstance(payload, bytes):
        raise RLInputError(
            f"A policy's capture is bytes; {policy.policy_kind!r} returned "
            f"{type(payload).__name__}."
        )
    return store.put(payload).uri


def record_policy(
    policy: Policy, *, seed: int, environment_id: str, store: ArtifactStore
) -> PolicyRecord:
    """File ``policy`` and record what it was trained from.

    Raises:
        RLInputError: If ``seed`` is not an integer or ``environment_id`` not a
            digest, or the policy's capture is not bytes.
    """

    if isinstance(seed, bool) or not isinstance(seed, int):
        raise RLInputError(f"A seed is an integer, got {seed!r}.")
    if not isinstance(environment_id, str) or len(environment_id) != 64:
        raise RLInputError(f"An environment is named by its digest, got {environment_id!r}.")
    return PolicyRecord(
        artifact_id=file_policy(policy, store),
        policy_kind=policy.policy_kind,
        hyperparameters=MappingProxyType(dict(policy.hyperparameters())),
        seed=seed,
        environment_id=environment_id,
    )


def restore_policy[P: Policy](kind: type[P], store: ArtifactStore, artifact_id: str) -> P:
    """The policy ``artifact_id`` names, restored as ``kind`` from ``store``.

    The store verifies the bytes against the digest the id names before the
    policy reads them, so altered bytes are refused, never restored.

    Raises:
        RLInputError: If ``artifact_id`` is not an artifact id.
        StorageError: If the store does not hold the artifact, or its bytes do
            not hash to the id.
    """

    if not isinstance(artifact_id, str) or not artifact_id.startswith(ARTIFACT_URI_SCHEME):
        raise RLInputError(
            f"A policy is named by its artifact id, {ARTIFACT_URI_SCHEME}<hex>; "
            f"got {artifact_id!r}."
        )
    return kind.restore(store.get(ArtifactRef(uri=artifact_id)))


class PolicyStrategy(BaseStrategy):
    """Trades ``policy``: the episode driver's observation, the action its space declares.

    Args:
        strategy_id: The strategy's identity in the run.
        policy: The policy, restored by its artifact.
        assets: The assets it trades, in the order the policy was trained on.
        observation: What it observes, as the policy was trained to observe.
        actions: The space the policy's actions are declared in.
        trade_from: The first slice it decides at; before it, it observes
            only, as an episode's warm-up does.
    """

    def __init__(
        self,
        strategy_id: str,
        policy: Policy,
        assets: tuple[str, ...],
        observation: ObservationSpec,
        actions: DiscreteActions | ContinuousActions,
        trade_from: float,
    ) -> None:
        if not isinstance(actions, DiscreteActions | ContinuousActions):
            raise RLInputError(
                f"actions is a DiscreteActions or ContinuousActions, got {actions!r}."
            )
        if actions.width != len(assets):
            raise RLInputError(
                f"An action weighs every traded asset: {len(assets)} assets, actions weighing "
                f"{actions.width}."
            )
        self._strategy_id = strategy_id
        self._policy = policy
        self._assets = assets
        self._observation = observation
        self._actions = actions
        self._trade_from = kept_instant(trade_from)
        self._builder = ObservationBuilder(observation, assets)

    @property
    def policy(self) -> Policy:
        """The policy this strategy trades."""
        return self._policy

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._builder.read(event.bar)
        return ()

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._builder.read(event.quote)
        return ()

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._builder.read(event.tick)
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if event.timestamp < self._trade_from:
            return ()
        portfolio = context.portfolio
        currency = portfolio.account.base_currency
        observation = self._builder.observe(
            event.timestamp, portfolio.positions, portfolio.cash(currency), currency
        )
        weights = self._actions.weights(self._policy.act(observation))
        return weight_intents(self._strategy_id, self._assets, weights, event.timestamp)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"observation": self._builder.capture()}

    def restore_state(self, payload: Any, version: int) -> None:
        if version != 1:
            raise RLInputError(f"PolicyStrategy reads state version 1, got {version}.")
        self._builder = ObservationBuilder.restore(
            self._observation, self._assets, payload["observation"]
        )
