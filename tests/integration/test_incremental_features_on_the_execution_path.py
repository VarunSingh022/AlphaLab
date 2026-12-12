"""A strategy evaluating its features incrementally trades as one recomputing them (v4.3, GAP-47).

``examples/73_train_and_trade_a_model.py`` evaluates its study's two feature
definitions in the strategy by recomputing them over every close it has been
shown -- the cost grows with the history. The strategy here is example 73's
with one change: each definition is an :class:`IncrementalFeature`, updated
once a bar. It is held to the recomputing strategy on the canonical path:

* the feature values equal at every instant, and the study's;
* the same orders, fills and equity;
* a run stored at any bar and continued with a rebuilt strategy is the same
  run, its evaluators restored from the strategy's captured state;
* that captured state holds a window of each feature, not the history.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.api import backtest, to_market_dataset
from alphalab.backtesting import BacktestEngine, BacktestResult
from alphalab.common.ids import id_scope
from alphalab.common.types import ParamValue
from alphalab.factor_library import IncrementalFeature
from alphalab.lifecycle import digest_run
from alphalab.ml import LinearRegressionModel, predict_linear
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.run import RunEngine
from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import (
    BaseStrategy,
    Intent,
    IntentKind,
    StrategyContext,
    StrategyDefinition,
)
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.registry import StrategyClassRegistry, runtime_for
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "73_train_and_trade_a_model.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_73_incremental", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


EX = _load()


class IncrementalModelStrategy(BaseStrategy):
    """Example 73's strategy, its features evaluated an observation at a time."""

    def __init__(self, strategy_id: str, parameters: Mapping[str, ParamValue]) -> None:
        self._strategy_id = strategy_id
        self._model = LinearRegressionModel(
            EX.FEATURE_NAMES,
            tuple(float(parameters[f"coef.{name}"]) for name in EX.FEATURE_NAMES),
            float(parameters["intercept"]),
            float(parameters["l2_penalty"]),
        )
        self._boundary = float(parameters["boundary_time"])
        self._size = Decimal(str(parameters["size"]))
        self._features = [IncrementalFeature(definition, "UTC") for definition in EX.FEATURES]
        self.seen: dict[float, tuple[float, ...]] = {}

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        bar = event.bar
        values = [feature.update(bar.timestamp, float(bar.close)) for feature in self._features]
        known = [value for value in values if value is not None]
        if len(known) < len(values):
            return ()
        self.seen[bar.timestamp] = tuple(known)
        if bar.timestamp < self._boundary:
            return ()
        (prediction,) = predict_linear(self._model, (tuple(known),))
        target = self._size if prediction > 0 else -self._size
        return (
            Intent(
                strategy_id=self._strategy_id,
                instrument=EX.INSTRUMENT.asset_id,
                target=target,
                timestamp=bar.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            ),
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"features": [feature.capture() for feature in self._features]}

    def restore_state(self, payload: Any, version: int) -> None:
        if version != 1:
            raise ValueError(f"IncrementalModelStrategy cannot read state version {version}")
        self._features = [
            IncrementalFeature.restore(definition, "UTC", state)
            for definition, state in zip(EX.FEATURES, payload["features"], strict=True)
        ]


def _factory(strategy_id: str, parameters: Mapping[str, ParamValue], /) -> StrategyProtocol:
    return IncrementalModelStrategy(strategy_id, parameters)


CLASSES = StrategyClassRegistry().register(EX.STRATEGY_ID, _factory)


def _running(training: Any) -> RuntimeState:
    definition = StrategyDefinition(
        strategy_id=EX.STRATEGY_ID,
        name="Linear model on momentum and z-score, evaluated incrementally",
        version="1",
        author="tests",
        description="example 73's model with incremental features",
        parameters=EX.model_parameters(training),
    )
    state = runtime_for(CLASSES, (definition,))
    strategy = state.strategies[EX.STRATEGY_ID]
    strategy, _ = RuntimeSupervisor.configure(strategy, {}, 1.0)
    strategy, _ = RuntimeSupervisor.initialize(strategy, 1.1)
    strategy, _ = RuntimeSupervisor.subscribe(strategy, frozenset({"bars"}), 1.2)
    strategy, _ = RuntimeSupervisor.start(strategy, 1.3)
    return replace(state, strategies={EX.STRATEGY_ID: strategy})


def _instance(result: BacktestResult) -> IncrementalModelStrategy:
    instance = result.state.strategy.strategies[EX.STRATEGY_ID].instance
    assert isinstance(instance, IncrementalModelStrategy)
    return instance


@pytest.fixture(scope="module")
def data() -> Any:
    return EX.dataset()


@pytest.fixture(scope="module")
def training(data: Any) -> Any:
    return EX.fit(data)


@pytest.fixture(scope="module")
def recomputed(data: Any, training: Any) -> BacktestResult:
    result: BacktestResult = EX.run(data, training)
    return result


@pytest.fixture(scope="module")
def incremental(data: Any, training: Any) -> BacktestResult:
    return backtest(EX.run_config(), data, _running(training), EX.CONTEXTS, EX.NORMALIZATION)


def test_the_features_equal_the_recomputed_ones_and_the_studys_at_every_instant(
    data: Any, recomputed: BacktestResult, incremental: BacktestResult
) -> None:
    seen = _instance(incremental).seen
    assert seen == EX.instance_of(recomputed).seen
    assert len(seen) == EX.SESSIONS - 9
    study = EX.study_features(data)
    for at, values in seen.items():
        assert values == tuple(study[name][at] for name in EX.FEATURE_NAMES)


def test_the_run_trades_as_the_recomputing_one_does(
    recomputed: BacktestResult, incremental: BacktestResult
) -> None:
    def orders(result: BacktestResult) -> list[tuple[Any, ...]]:
        return [(o.created_at, o.side, o.quantity) for o in result.orders]

    def fills(result: BacktestResult) -> list[tuple[Any, ...]]:
        return [(f.filled_at, f.quantity, f.price, f.commission) for f in result.fills]

    assert orders(incremental) and orders(incremental) == orders(recomputed)
    assert fills(incremental) == fills(recomputed)
    assert incremental.valuation.equity == recomputed.valuation.equity


@pytest.mark.parametrize("stop_after", [3, 10, 79, 80, 81, 119])
def test_a_run_stored_and_continued_with_a_rebuilt_strategy_is_the_same_run(
    data: Any, training: Any, incremental: BacktestResult, stop_after: int
) -> None:
    config = EX.run_config()
    records = to_market_dataset(data, EX.NORMALIZATION).records
    # Built before the run's id scope opens, as the backtest builds it.
    initial = _running(training)
    assert config.seed is not None
    with id_scope(config.seed):
        state = replace(BacktestEngine.initialize(config, initial), source_id=data.dataset_version)
        for record in records[:stop_after]:
            state = RunEngine.close_slice(state, EX.CONTEXTS, before=record.timestamp)
            state, _ = RunEngine.advance(state, record, EX.CONTEXTS)
    payload = serialize(capture(state))

    parameters = EX.model_parameters(training)
    restored = restore(
        from_primitives(deserialize(payload)),
        RunObjects(
            pipeline=RuntimeObjects(
                sizing_model=config.pipeline.sizing_model,
                simulator=config.pipeline.simulator,
                strategies={EX.STRATEGY_ID: CLASSES.construct(EX.STRATEGY_ID, parameters)},
                instruments=EX.REGISTRY,
            ),
            fill_policy=config.fill_policy,
        ),
    )
    with BacktestEngine.resume(restored):
        for record in records[stop_after:]:
            restored = RunEngine.close_slice(restored, EX.CONTEXTS, before=record.timestamp)
            restored, _ = RunEngine.advance(restored, record, EX.CONTEXTS)
        finished = BacktestResult(
            run=RunEngine.finalize(RunEngine.close_slice(restored, EX.CONTEXTS))
        )
    assert digest_run(finished).result_id == digest_run(incremental).result_id


def test_the_captured_state_holds_a_window_and_not_the_history(
    incremental: BacktestResult, recomputed: BacktestResult
) -> None:
    captured = _instance(incremental).capture_state()
    retained = [len(state["retained"]) for state in captured["features"]]
    # Momentum over 5 periods reads 6 closes; the z-score over 10 reads 10.
    assert retained == [6, 10]
    assert [state["observations"] for state in captured["features"]] == [EX.SESSIONS] * 2
    history = EX.instance_of(recomputed).capture_state()
    assert len(history["closes"]) == EX.SESSIONS
    assert len(json.dumps(captured)) < len(json.dumps(history))
