"""What v4.4 writes below the current version is read without copying it whole (V44-F12).

D-01 writes a payload at the lowest version that represents it: an uncaptured
replay at version 3, a run that records no schedule binding at version 5 and an
instrument registry whose terms neither pay late nor compound at version 4 --
the versions v4.3.0 wrote -- as v4.3's M8 already wrote a pipeline declaring no
execution option at version 8. Each is read through one step that builds a new
mapping and modifies nothing it is given (``in_place=False``). Deep-copying such
a payload before that step cost more than decoding it: a paused replay's decode
took 2.2 times v4.3.0's, three copies deep, until the chain read it uncopied.
"""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, NoReturn

import pytest

from alphalab.backtesting.replay import PausedReplay, ReplayBacktest
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import capture as capture_registry
from alphalab.instrument.snapshot import from_primitives as registry_from_primitives
from alphalab.persistence import serialize, upgrade
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)

STRATEGY = "5c1e7a2b-3d4f-4a5b-8c6d-7e8f9a0b1c20"
ASSET = "6d2f8b3c-4e5a-4b6c-9d7e-8f9a0b1c2d30"


def _refuse_deep_copies(monkeypatch: pytest.MonkeyPatch) -> None:
    def deepcopy(value: Any) -> NoReturn:
        raise AssertionError(f"the upgrade chain deep-copied a {type(value).__name__}")

    monkeypatch.setattr(upgrade, "copy", SimpleNamespace(deepcopy=deepcopy))


def _paused_replay() -> PausedReplay:
    records = 30
    plan = {
        2.0 + index: Decimal("5") if index % 10 == 0 else Decimal("-5")
        for index in range(0, records, 5)
    }
    paused = ReplayBacktest.run(
        backtest_config(STRATEGY, seed=41),
        dataset_of_quotes(ASSET, [Decimal(100) + Decimal(index % 7) for index in range(records)]),
        running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, plan)),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == records - 1,
    )
    assert isinstance(paused, PausedReplay)
    return paused


def test_an_uncaptured_replay_and_its_run_are_read_uncopied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = serialize(capture_replay(_paused_replay()))
    payload = json.loads(written)
    assert (payload["schema_version"], payload["run"]["schema_version"]) == (3, 5)
    kept = copy.deepcopy(payload)
    _refuse_deep_copies(monkeypatch)

    read = replay_from_primitives(payload)

    assert serialize(read) == written
    assert payload == kept, "reading a payload never modifies it"


def test_a_registry_whose_terms_neither_pay_late_nor_compound_is_read_uncopied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = capture_registry(
        register_instruments(
            InstrumentRegistry(), (InstrumentRecord("ACME", AssetType.EQUITY, "XNAS", "USD"),)
        )
    )
    payload = json.loads(serialize(snapshot))
    assert payload["schema_version"] == 4
    kept = copy.deepcopy(payload)
    _refuse_deep_copies(monkeypatch)

    assert registry_from_primitives(payload) == snapshot
    assert payload == kept, "reading a payload never modifies it"
