"""A depth-driven strategy backtest (v4.3, ADR-0070, WS-17 item 13).

Depth records replayed into the run's book on the canonical path, a strategy
subscribed to ``depth`` reading it through ``on_depth`` and
``context.market.book``, a passive order joining the queue the book displays and
filled by the prints that consume it, the price gate, and the run reproduced by
its seed with its depth persisted whole.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.backtesting.state import QueuedResult
from alphalab.common.order_terms import OrderTerms
from alphalab.data.feed import TradeAggressor
from alphalab.execution.queue import PriceTimeQueue, ProRataQueue
from alphalab.lifecycle.reproducibility import digest_run
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.events import BookUpdated, DepthReceived
from alphalab.market.level import OrderBookLevel
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.tick import Tick
from alphalab.persistence.serializer import serialize
from alphalab.runtime.snapshot import capture, from_primitives
from alphalab.strategy.context import DepthViewProtocol, StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import backtest_config, context_factory, running_strategy_state

D = Decimal
SID = "5d3c7a10-6f0e-4c8b-9a51-2b7e8f9d4c31"
AID = "9b2e4f60-1c7d-4e3a-8f25-6d0a1b3c5e77"
BID, ASK = BookSide.BID, BookSide.ASK


def _snapshot() -> DepthSnapshot:
    return DepthSnapshot(
        AID,
        1.0,
        1,
        (OrderBookLevel(D("99.9"), D(50), 3), OrderBookLevel(D("99.8"), D(70), 4)),
        (OrderBookLevel(D("100.1"), D(40), 2),),
        "XNAS",
        "USD",
    )


def _update(at: float, sequence: int, *changes: LevelChange) -> DepthUpdate:
    return DepthUpdate(AID, at, sequence, changes, "XNAS", "USD")


def _print(at: float, price: str, quantity: int) -> Tick:
    return Tick(AID, at, D(price), D(quantity), f"T{at}", "XNAS", "USD", TradeAggressor.SELLER)


class Passive(BaseStrategy):
    """Bids for ``quantity`` at ``price`` on the first book it reads, and records what it saw."""

    def __init__(self, price: str = "99.9", quantity: int = 10) -> None:
        self.price, self.quantity = D(price), D(quantity)
        self.depth: list[tuple[str, Decimal | None, Decimal | None]] = []
        self.quotes: list[object] = []
        self.books_read: list[Any] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.quotes.append(event)
        return ()

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        market = context.market
        assert isinstance(market, DepthViewProtocol)
        self.books_read.append(market.book(AID))
        return ()

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        book: OrderBookSnapshot = event.book if isinstance(event, DepthReceived) else event.snapshot
        market = context.market
        assert isinstance(market, DepthViewProtocol)
        assert market.book(AID) == book, "the context reads the book the event carries"
        self.depth.append(
            (
                type(event).__name__,
                book.bids[0].price if book.bids else None,
                book.asks[0].price if book.asks else None,
            )
        )
        if len(self.depth) > 1:
            return ()
        return (
            Intent(
                SID,
                AID,
                self.quantity,
                terms=OrderTerms.limit(self.price),
                timestamp=event.timestamp,
            ),
        )


def _run(
    inputs: list[Any],
    strategy: BaseStrategy,
    *,
    subscriptions: frozenset[str] = frozenset({"depth", "ticks"}),
    queue: Any = None,
) -> Any:
    dataset = MarketDataset.of("DEPTH-RUN", inputs)
    state = running_strategy_state(SID, strategy, subscriptions=subscriptions)
    return BacktestEngine.run(backtest_config(SID), dataset, state, context_factory, queue=queue)


def test_a_depth_strategy_reads_the_replayed_book_and_never_a_quote_hook() -> None:
    strategy = Passive()
    inputs: list[Any] = [
        _snapshot(),
        _update(2.0, 2, LevelChange(BID, D("99.9"), D(35), 2)),
        _update(3.0, 3, LevelChange(ASK, D("100.1"), D(0))),  # one-sided: a BookUpdated
        _update(4.0, 4, LevelChange(ASK, D("100.0"), D(5), 1)),
    ]
    result = _run(inputs, strategy, subscriptions=frozenset({"depth", "quotes"}))

    assert strategy.depth == [
        ("DepthReceived", D("99.9"), D("100.1")),
        ("DepthReceived", D("99.9"), D("100.1")),
        ("BookUpdated", D("99.9"), None),
        ("DepthReceived", D("99.9"), D("100.0")),
    ]
    assert strategy.quotes == [], "subscribed to quotes, handed no depth event"
    events = result.run.pipeline.market.events
    assert [type(e).__name__ for e in events] == [
        "DepthReceived",
        "DepthReceived",
        "BookUpdated",
        "DepthReceived",
    ]
    assert result.run.pipeline.market_prices[AID] == D("99.95"), "marked at the mid of its top"


def test_a_strategy_subscribed_without_depth_is_handed_no_book() -> None:
    strategy = Passive()
    _run(
        [_snapshot(), _update(2.0, 2, LevelChange(BID, D("99.9"), D(35)))],
        strategy,
        subscriptions=frozenset({"quotes", "ticks", "bars"}),
    )
    assert strategy.depth == [] and strategy.quotes == []


def test_a_passive_order_joins_the_displayed_queue_and_fills_as_prints_consume_it() -> None:
    """Joined behind 50; 30 printed (20 ahead); 35 displayed bounds nothing; 25 printed fills 5."""

    strategy = Passive()
    inputs: list[Any] = [
        _snapshot(),
        _print(2.0, "99.9", 30),
        _update(3.0, 2, LevelChange(BID, D("99.9"), D(35), 2)),
        _print(4.0, "99.9", 25),
        _print(5.0, "99.9", 10),
    ]
    result = _run(inputs, strategy, queue=PriceTimeQueue())

    fills = [(fill.filled_at, fill.price, fill.quantity) for fill in result.run.pipeline.fills]
    assert fills == [(4.0, D("99.9"), D(5)), (5.0, D("99.9"), D(5))]
    assert len(strategy.books_read) == 3 and strategy.books_read[-1].bids[0].size == D(35)


def test_an_order_behind_the_best_joins_behind_what_the_book_displays_there() -> None:
    strategy = Passive(price="99.8")
    result = _run(
        [_snapshot(), _update(2.0, 2, LevelChange(BID, D("99.8"), D(65), 4))],
        strategy,
        queue=PriceTimeQueue(),
    )

    assert isinstance(result, QueuedResult)
    (position,) = result.queue.positions.values()
    assert position.limit_price == D("99.8") and position.ahead == D(65), (
        "joined behind 70 displayed at 99.8, bounded to the 65 displayed after"
    )


def test_a_pro_rata_queue_shares_a_print_by_the_orders_own_size() -> None:
    """At 99.8: 70 displayed, the order 10; 40 printed by a seller -> 40 * 10 / 80 = 5."""

    strategy = Passive(price="99.8")
    inputs: list[Any] = [
        _snapshot(),
        _update(2.0, 2, LevelChange(BID, D("99.9"), D(0))),
        _print(3.0, "99.8", 40),
    ]
    result = _run(inputs, strategy, queue=ProRataQueue())

    assert [(fill.price, fill.quantity) for fill in result.run.pipeline.fills] == [
        (D("99.8"), D(5))
    ]


def test_a_depth_record_showing_a_price_below_zero_is_refused_by_the_price_gate() -> None:
    bad = _update(2.0, 2, LevelChange(BID, D("-1"), D(5)))
    result = _run([_snapshot(), bad], Passive())

    (skipped,) = result.run.skipped
    assert skipped.record.payload == bad and "must be positive" in skipped.reason
    assert [level.price for level in result.run.pipeline.market.latest_books[AID].bids] == [
        D("99.9"),
        D("99.8"),
    ]


def _l3() -> list[Any]:
    events = []
    for index, (action, order_id, side, price, size) in enumerate(
        [
            (DepthAction.ADD, "b1", BID, "99.9", 30),
            (DepthAction.ADD, "a1", ASK, "100.1", 20),
            (DepthAction.ADD, "b2", BID, "99.9", 15),
            (DepthAction.EXECUTE, "b1", BID, "99.9", 10),
            (DepthAction.MODIFY, "a1", ASK, "100.0", 25),
            (DepthAction.CANCEL, "b2", BID, "99.9", 15),
        ]
    ):
        events.append(
            DepthOrderEvent(
                AID,
                1.0 + index,
                index + 1,
                action,
                order_id,
                side,
                D(price),
                D(size),
                "XNAS",
                "USD",
            )
        )
    return events


def test_an_l3_run_is_reproduced_by_its_seed_and_its_depth_persisted_whole() -> None:
    first = _run(_l3(), Passive())
    second = _run(_l3(), Passive())

    assert digest_run(first) == digest_run(second)
    book = first.run.pipeline.market.latest_books[AID]
    assert [(level.price, level.size, level.orders) for level in book.bids] == [
        (D("99.9"), D(20), 1)
    ]
    assert [(level.price, level.size) for level in book.asks] == [(D("100.0"), D(25))]

    payload = serialize(capture(first.run.pipeline))
    restored = from_primitives(json.loads(payload))
    assert serialize(restored) == payload
    assert set(restored.market.depth_orders[AID]) == {"b1", "a1"}
    assert {type(record.event) for record in restored.market.history} == {
        DepthReceived,
        BookUpdated,
    }


@pytest.mark.parametrize("queue", [None, PriceTimeQueue()], ids=["no-queue", "price-time"])
def test_a_run_without_depth_is_what_it_was(queue: Any) -> None:
    """No depth record, no depth: the persisted market keeps its form (written only when used)."""

    from tests.integration.harness import dataset_of_quotes

    dataset = dataset_of_quotes(AID, [D(100), D("100.5"), D(101)])
    state = running_strategy_state(SID, BaseStrategy())
    result = BacktestEngine.run(backtest_config(SID), dataset, state, context_factory, queue=queue)
    assert "depth_orders" not in serialize(capture(result.run.pipeline))
