"""A replay fed depth, paused, carried through its payload and resumed (v4.3, ADR-0070).

The replay evidence WS-17 needs: a run driven by L3 order events -- whose book
lives partly in the resting orders the market state keeps -- and trade prints,
with a strategy that reads the book and places passive orders, paused at
several boundaries, captured, serialized, decoded, restored with freshly built
objects and resumed. Each resumed replay must be the uninterrupted one: the
same result identity, the same orders, fills and book.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import MarketDataset, ReplayBacktest, replay_snapshot
from alphalab.backtesting.replay import PausedReplay, ReplayProgress
from alphalab.backtesting.state import ReplayResult
from alphalab.common.order_terms import OrderTerms
from alphalab.data.feed import TradeAggressor
from alphalab.lifecycle.reproducibility import digest_run
from alphalab.market.depth import BookSide, DepthAction, DepthOrderEvent
from alphalab.market.events import DepthReceived
from alphalab.market.tick import Tick
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import backtest_config, context_factory, running_strategy_state

D = Decimal
SID = "5d3c7a10-6f0e-4c8b-9a51-2b7e8f9d4c31"
AID = "9b2e4f60-1c7d-4e3a-8f25-6d0a1b3c5e77"


def _records() -> list[Any]:
    """Forty L3 events building and churning a book, a seller's print every fifth."""

    events: list[Any] = []
    for step in range(40):
        sequence = step + 1
        at = 1.0 + step
        if step < 10:
            side = BookSide.BID if step % 2 == 0 else BookSide.ASK
            price = D("99.9") - D(step) / 20 if side is BookSide.BID else D("100.1") + D(step) / 20
            events.append(DepthOrderEvent(AID, at, sequence, DepthAction.ADD, f"o{step}", side,
                                          price, D(100 + step), "XNAS", "USD"))  # fmt: skip
        elif step % 5 == 0:
            events.append(Tick(AID, at, D("99.9"), D(30), f"T{step}", "XNAS", "USD",
                               TradeAggressor.SELLER))  # fmt: skip
        else:
            order = f"o{(step % 10) // 2 * 2}"  # a bid of the first ten
            events.append(DepthOrderEvent(AID, at, sequence, DepthAction.MODIFY, order,
                                          BookSide.BID, D("99.9") - D((step % 10) // 2 * 2) / 20,
                                          D(50 + step), "XNAS", "USD"))  # fmt: skip
    return events


DATASET = MarketDataset.of("DEPTH-REPLAY", _records())


class BidsOnTheBook(BaseStrategy):
    """Joins the best bid once a book shows one, and keeps what it saw."""

    def __init__(self) -> None:
        self.bid = False

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self.bid or not isinstance(event, DepthReceived):
            return ()
        self.bid = True
        price = event.book.bids[0].price
        return (Intent(SID, AID, D(20), terms=OrderTerms.limit(price), timestamp=event.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"bid": self.bid}

    def restore_state(self, payload: Any, version: int) -> None:
        self.bid = bool(payload["bid"])


def _run(pause_when: Any = None) -> ReplayResult | PausedReplay:
    state = running_strategy_state(
        SID, BidsOnTheBook(), subscriptions=frozenset({"depth", "ticks"})
    )
    if pause_when is None:
        return ReplayBacktest.run(backtest_config(SID), DATASET, state, context_factory)
    return ReplayBacktest.run(
        backtest_config(SID), DATASET, state, context_factory, pause_when=pause_when
    )


def _resumed(paused: PausedReplay) -> ReplayResult:
    config = backtest_config(SID)
    fresh = RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={SID: BidsOnTheBook()},
            instruments=config.pipeline.instruments,
        ),
        fill_policy=config.fill_policy,
    )
    payload = serialize(replay_snapshot.capture(paused))
    restored = replay_snapshot.restore(
        replay_snapshot.from_primitives(deserialize(payload)), fresh, DATASET
    )
    result = ReplayBacktest.resume(restored, context_factory)
    assert isinstance(result, ReplayResult)
    return result


def _outcome(result: ReplayResult) -> tuple[Any, ...]:
    run = result.backtest
    book = run.state.market.latest_books[AID]
    return (
        digest_run(run).result_id,
        serialize(run.fills),
        serialize((book.bids, book.asks)),
        sorted(run.state.market.depth_orders[AID]),
    )


UNINTERRUPTED = _run()


def test_the_uninterrupted_replay_reads_the_book_and_trades_on_it() -> None:
    assert isinstance(UNINTERRUPTED, ReplayResult)
    run = UNINTERRUPTED.backtest
    assert run.fills, "the passive bid filled on the prints"
    assert len(run.state.market.depth_orders[AID]) == 10


@pytest.mark.parametrize("boundary", [5, 10, 11, 23, 39])
def test_a_depth_replay_paused_anywhere_resumes_to_the_uninterrupted_run(boundary: int) -> None:
    def pause(progress: ReplayProgress) -> bool:
        return progress.records_replayed == boundary

    paused = _run(pause)
    assert isinstance(paused, PausedReplay)
    assert isinstance(UNINTERRUPTED, ReplayResult)
    assert _outcome(_resumed(paused)) == _outcome(UNINTERRUPTED)
