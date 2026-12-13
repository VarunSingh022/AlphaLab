"""A trained policy traded as a strategy, and filed by its bytes (v4.3, ADR-0069).

``PolicyStrategy`` is how an evaluated policy becomes a backtest, and so a
counted trial. These tests hold what the episode tests reach only through a
whole run:

* **A restored strategy observes what the captured one would have**: its state
  carries the observation builder, so a run resumed from a checkpoint decides as
  the uninterrupted run does.
* **A policy is recorded beside the digest of the environment it learned in**,
  and restored only by an artifact id.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.market.bar import Bar, TimeFrame
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.reinforcement_learning import (
    AgentAction,
    ContinuousActions,
    Observation,
    ObservationSpec,
    PolicyStrategy,
    RLInputError,
    record_policy,
    restore_policy,
)
from alphalab.strategy.events import SliceClosed

DAY = 86_400.0
T0 = 1_577_836_800.0
SPEC = ObservationSpec(
    (FeatureDefinition("mom_3", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=3),),
    True,
    "UTC",
)
SPACE = ContinuousActions(1, 0.0, 1.0, 1.0)


class _Following:
    """Holds more of the asset the more its momentum rose: its action reads the observation."""

    policy_kind = "tests:following"

    def hyperparameters(self) -> Mapping[str, Any]:
        return {"scale": 4.0}

    def act(self, observation: Observation) -> AgentAction:
        return (min(1.0, max(0.0, 0.5 + 4.0 * observation.values[0])),)

    def capture(self) -> bytes:
        return b'{"scale":4.0}'

    @classmethod
    def restore(cls, artifact: bytes) -> _Following:
        if artifact != b'{"scale":4.0}':
            raise RLInputError("not a following policy's capture")
        return cls()


def _bar(index: int) -> SimpleNamespace:
    close = Decimal(str(round(100 + 6 * math.sin(index / 2), 2)))
    bar = Bar("A", T0 + index * DAY, close, close, close, close, Decimal(1000), None, None,
              TimeFrame.D1)  # fmt: skip
    return SimpleNamespace(bar=bar)


def _context() -> Any:
    account = SimpleNamespace(base_currency="USD")
    portfolio = SimpleNamespace(account=account, positions={}, cash=lambda currency: Decimal(1000))
    return SimpleNamespace(portfolio=portfolio)


def _slice(index: int) -> SliceClosed:
    return SliceClosed(event_id=f"slice-{index}", timestamp=T0 + index * DAY, assets=("A",))


def _strategy() -> PolicyStrategy:
    return PolicyStrategy("AGENT", _Following(), ("A",), SPEC, SPACE, trade_from=T0 + 4 * DAY)


def test_a_restored_policy_strategy_decides_as_the_captured_one_would_have() -> None:
    context = _context()
    first = _strategy()
    for index in range(6):
        first.on_bar(context, _bar(index))
    payload = first.capture_state()
    again = _strategy()
    again.restore_state(payload, first.strategy_state_version())
    for strategy in (first, again):
        strategy.on_bar(context, _bar(6))
    decided = list(first.on_slice(context, _slice(6)))
    assert decided and list(again.on_slice(context, _slice(6))) == decided
    with pytest.raises(RLInputError, match="version 1"):
        _strategy().restore_state(payload, 2)


def test_a_policy_strategy_observes_only_until_it_may_trade() -> None:
    context = _context()
    strategy = _strategy()
    for index in range(5):
        strategy.on_bar(context, _bar(index))
    assert list(strategy.on_slice(context, _slice(3))) == [], "before trade_from it only observes"
    assert list(strategy.on_slice(context, _slice(4))), "from trade_from on it decides"


def test_a_policy_is_recorded_beside_its_environments_digest_and_restored_by_its_artifact() -> None:
    store = MemoryArtifactStore()
    record = record_policy(_Following(), seed=7, environment_id="e" * 64, store=store)
    assert (record.seed, record.environment_id, record.policy_kind) == (
        7,
        "e" * 64,
        "tests:following",
    )
    assert isinstance(restore_policy(_Following, store, record.artifact_id), _Following)
    with pytest.raises(RLInputError, match="digest"):
        record_policy(_Following(), seed=7, environment_id="e" * 63, store=store)
    with pytest.raises(RLInputError, match="integer"):
        record_policy(_Following(), seed=True, environment_id="e" * 64, store=store)
    with pytest.raises(RLInputError, match="artifact id"):
        restore_policy(_Following, store, record.artifact_id.rpartition(":")[2])
