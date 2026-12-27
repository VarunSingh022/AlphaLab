"""What the strategy-family tests share: a run taken through every driver, and synthetic bars.

A family is supported when a strategy of it trades through the canonical path, does what
arithmetic outside the engine says it should, and does the same in every environment. The
second is each test's own; the first and the third are here.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.source import SequenceSource
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import capture
from alphalab.runtime.session import TradingSession
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import (
    START_CASH,
    backtest_config,
    context_factory,
    registry_of,
)
from tests.regression.v4_2_1_workloads import Inputs
from tests.regression.v4_3_0_workloads import RoutedInputs

D = Decimal
DAY = 86_400.0
#: 2 January 2024, 21:00 UTC: a close.
T0 = 1_704_229_200.0
SID = "FAMILY"
CAPITAL = float(START_CASH)


def book(
    records: Iterable[InstrumentRecord],
    data: Iterable[Any],
    make: Callable[[], Mapping[str, StrategyProtocol]],
    *,
    capital: Mapping[str, Decimal],
    allocator: str = "",
    subscriptions: Iterable[str] = ("bars", "slices"),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    timing: FillTiming = FillTiming.NEXT_OPEN,
    configure: Callable[[RunConfig], RunConfig] = lambda config: config,
    **drivers: Any,
) -> Inputs:
    """Strategies over ``data`` in the instruments ``records``, ready for every driver.

    ``make`` builds them afresh, by id and in the run's order; each starts with its amount
    of ``capital``, which ``allocator`` may move during the run.
    """

    base = backtest_config(SID, seed=2024)
    budget = replace(base.pipeline.budget, strategy_budgets=dict(capital), allocator=allocator)
    pipeline = replace(
        base.pipeline, instruments=registry_of(*records), fill_timing=timing, budget=budget
    )
    ordered = sorted(data, key=lambda item: item.timestamp)
    topics = frozenset(subscriptions)

    def running() -> RuntimeState:
        state = create_runtime()
        for strategy_id, strategy in make().items():
            state = start_strategy(
                state, strategy_id, strategy, config={}, subscriptions=topics, at=1.0
            )
        return state

    return RoutedInputs(
        config=configure(replace(base, pipeline=pipeline)),
        dataset=MarketDataset.of("FAMILY", ordered),
        strategies=running,
        contexts=context_factory,
        instances=make,
        schedule=schedule,
        **drivers,
    )


def family(
    records: Iterable[InstrumentRecord],
    data: Iterable[Any],
    make: Callable[[], StrategyProtocol],
    **inputs: Any,
) -> Inputs:
    """One strategy holding the whole of the capital, as :func:`book` holds several."""

    return book(records, data, lambda: {SID: make()}, capital={SID: START_CASH}, **inputs)


def _record(state: RunState) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(serialize(capture(state)))
    del payload["mode"]
    return payload


def through_every_driver(inputs: Inputs) -> RunState:
    """The run's backtest, once every other environment is known to give the same.

    Twice as a backtest; as a replay, uninterrupted and stopped half way, written to
    text, read back into a strategy built afresh, and finished; and, where no plan and no
    queue is the driver's to hold, as a paper session of the same records.
    """

    def backtest(config: RunConfig) -> Any:
        return BacktestEngine.run(
            config,
            inputs.dataset,
            inputs.strategies(),
            inputs.contexts,
            schedule=inputs.schedule,
            execution=inputs.execution,
            queue=inputs.queue,
        )

    result = backtest(inputs.config)
    # A hook that raises stops its strategy and not the run, which would then hold nothing
    # to account for and look like a strategy with nothing to do.
    assert result.run.strategy_failures == ()
    assert digest_run(result).result_id == digest_run(backtest(inputs.config)).result_id

    replayed = inputs.uninterrupted()
    assert _record(replayed.run) == _record(result.run)
    text = serialize(capture_replay(inputs.paused(len(inputs.dataset.records) // 2)))
    resumed = inputs.resumed(from_primitives(deserialize(text)))
    assert digest_run(resumed).result_id == digest_run(replayed).result_id

    if inputs.execution is None and inputs.queue is None:
        bare = replace(inputs.config, compile_analytics=False)
        records = inputs.dataset.records
        session = TradingSession.run(
            replace(bare, mode=ExecutionMode.PAPER),
            SequenceSource.from_records(inputs.dataset.dataset_id, records),
            inputs.strategies(),
            inputs.contexts,
            schedule=inputs.schedule,
        )
        # A session may go on, so what its last record left to tell is still there.
        assert _record(RunEngine.finalize(session)) == _record(backtest(bare).run)
    assert len(result.run.pipeline.fills), "a family that never trades shows nothing"
    return result.run  # type: ignore[no-any-return]


def bars(
    asset_id: str,
    closes: Sequence[float],
    *,
    opens: Sequence[float] | None = None,
    start: float = T0,
    volume: int = 1_000_000,
    timeframe: TimeFrame = TimeFrame.D1,
) -> list[Bar]:
    """A bar a day for each close; each opens where the last one closed unless told."""

    made = []
    for index, close in enumerate(closes):
        before = closes[index - 1] if index else close
        opened = before if opens is None else opens[index]
        high, low = max(opened, close), min(opened, close)
        first, top, bottom, last = (Decimal(f"{p:.2f}") for p in (opened, high, low, close))
        stamp, traded = start + index * DAY, Decimal(volume)
        made.append(Bar(asset_id, stamp, first, top, bottom, last, traded, None, None, timeframe))
    return made


def held_after(run: RunState, asset_id: str, instants: Sequence[float]) -> list[Decimal]:
    """The run's position in ``asset_id`` once each instant's records are in, from its fills."""

    fills = [fill for fill in run.pipeline.fills if fill.asset_id == asset_id]
    held = []
    for instant in instants:
        signed = (
            fill.quantity if fill.side.name == "BUY" else -fill.quantity
            for fill in fills
            if fill.filled_at <= instant
        )
        held.append(sum(signed, Decimal(0)))
    return held


def equity_of(
    run: RunState, prices: Mapping[str, float], multipliers: Mapping[str, float] | None = None
) -> float:
    """What the run's cash and its positions at ``prices`` are worth, from its ledger alone."""

    cash = float(run.pipeline.portfolio.cash.balance("USD"))
    worth = multipliers or {}
    for asset, price in prices.items():
        cash += float(held_after(run, asset, [math.inf])[0]) * price * worth.get(asset, 1.0)
    return cash


def closes_of(inputs: Inputs) -> Mapping[str, list[tuple[float, float]]]:
    """Each asset's (instant, close), read from the dataset and never through the run."""

    found: dict[str, list[tuple[float, float]]] = {}
    for record in inputs.dataset.records:
        close = float(getattr(record.payload, "close"))  # noqa: B009
        found.setdefault(record.asset_id, []).append((record.timestamp, close))
    return found
