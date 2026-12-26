"""Book events a second through the market engine's depth path (v4.3, ADR-0070, WS-17 item 15).

The plan requires at least 50,000 book events a second (WS-17 item 15, "may
need the backend"). It is met here in pure Python, by the owner's decision: no
compiled code, no optional backend.

What is timed is the path every depth record takes into a run's book,
:meth:`~alphalab.market.engine.MarketEngine.publish_depth`: the record validated
and replayed into the asset's persistent book -- an L3 event through the
book's resting orders -- the quote at the top of the book and the event built,
and the market state advanced. Two streams, each 50,000 records, generated from
a fixed seed:

* **L2** -- a 20-level book walking about its mid, each update one to three
  level changes near the top, levels added and removed, never crossed;
* **L3** -- orders added, modified, cancelled and executed over about 2,000
  resting orders.

Each is judged on its fastest of three runs, CPU time, the collector paused
(``_stable_timing``), against :data:`REQUIRED`: a failure in an authoritative
cell (hosted Linux, and any run told nothing) fails the benchmark; a diagnostic
cell prints its figures and fails nothing, as every benchmark's does.

Each is timed twice: with its instants floats of seconds, and with them counted
in whole nanoseconds (v4.4, ADR-0092), a stamp no two events share. Both are
held to the same rate, for a feed stamped to the nanosecond is the one that
sends the most.

Beside them, ungated, a depth-driven backtest's records a second: the same L2
stream as a dataset, through the whole pipeline, with a strategy subscribed to
depth that reads the book and asks for nothing. That is every record's cost in
a run, of which the book is a part.

Each stream's final book is checked against a rebuild from scratch, and the
counted stream's against the other's, so the rate is never a fast wrong answer.
"""

from __future__ import annotations

import os
import random
import sys
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _stable_timing import fastest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.instant import Instant
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.engine import MarketEngine
from alphalab.market.level import OrderBookLevel
from alphalab.market.state import MarketState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy

#: Book events a second each stream must reach in an authoritative cell.
REQUIRED = 50_000
RECORDS = 50_000
#: Records of the ungated backtest.
BACKTEST_RECORDS = 10_000
ASSET = "DEPTH-BENCH"
ROLE = os.environ.get("ALPHALAB_BENCHMARK_ROLE", "authoritative")
TICK = Decimal("0.01")


def l2_stream(count: int, seed: int = 20261219) -> list[DepthSnapshot | DepthUpdate]:
    """A 20-level book walking about its mid: a snapshot, then ``count - 1`` updates."""

    draw = random.Random(seed)
    mid = 10_000  # in ticks
    bids = {mid - 1 - level: draw.randint(1, 900) for level in range(20)}
    asks = {mid + 1 + level: draw.randint(1, 900) for level in range(20)}

    def level(price: int, size: int) -> OrderBookLevel:
        return OrderBookLevel(TICK * price, Decimal(size), 1)

    stream: list[DepthSnapshot | DepthUpdate] = [
        DepthSnapshot(
            ASSET,
            1.0,
            1,
            tuple(level(p, bids[p]) for p in sorted(bids, reverse=True)),
            tuple(level(p, asks[p]) for p in sorted(asks)),
            "BENCH",
            "USD",
        )
    ]
    for sequence in range(2, count + 1):
        changes = []
        for _ in range(draw.choice((1, 1, 2, 3))):
            side = draw.choice((BookSide.BID, BookSide.ASK))
            book, other = (bids, asks) if side is BookSide.BID else (asks, bids)
            best = max(book) if side is BookSide.BID else min(book)
            roll = draw.random()
            if roll < 0.15 and len(book) > 5:
                price = draw.choice(sorted(book))
                del book[price]
                changes.append(LevelChange(side, TICK * price, Decimal(0)))
                continue
            offset = draw.randint(0, 4)
            price = best - offset if side is BookSide.BID else best + offset
            if roll > 0.9:
                price = best + 1 if side is BookSide.BID else best - 1  # improve the best
            opposite = min(other) if side is BookSide.BID else max(other)
            if (price >= opposite) if side is BookSide.BID else (price <= opposite):
                price = opposite - 1 if side is BookSide.BID else opposite + 1
            size = draw.randint(1, 900)
            book[price] = size
            changes.append(LevelChange(side, TICK * price, Decimal(size), 1))
        stream.append(DepthUpdate(ASSET, float(sequence), sequence, tuple(changes), "BENCH", "USD"))
    return stream


def l3_stream(
    count: int, seed: int = 1219
) -> tuple[list[DepthOrderEvent], dict[str, tuple[BookSide, int, int]]]:
    """``count`` order events over about 2,000 resting orders, and what rests after them."""

    draw = random.Random(seed)
    resting: dict[str, tuple[BookSide, int, int]] = {}
    events: list[DepthOrderEvent] = []
    next_id = 0
    for sequence in range(1, count + 1):
        roll = draw.random()
        if len(resting) < 2000 and (roll < 0.45 or not resting):
            side = draw.choice((BookSide.BID, BookSide.ASK))
            price = draw.randint(9900, 9999) if side is BookSide.BID else draw.randint(10001, 10100)
            size = draw.randint(1, 500)
            order_id, next_id = f"o{next_id}", next_id + 1
            resting[order_id] = (side, price, size)
            action = DepthAction.ADD
        else:
            order_id = (
                draw.choice(list(resting))
                if len(resting) < 64
                else f"o{draw.randint(0, next_id - 1)}"
            )
            while order_id not in resting:
                order_id = f"o{draw.randint(0, next_id - 1)}"
            side, price, held = resting[order_id]
            if roll < 0.65:
                action, size = DepthAction.MODIFY, draw.randint(1, 500)
                resting[order_id] = (side, price, size)
            else:
                action = DepthAction.CANCEL if roll < 0.85 else DepthAction.EXECUTE
                size = draw.randint(1, held)
                if size == held:
                    del resting[order_id]
                else:
                    resting[order_id] = (side, price, held - size)
        events.append(
            DepthOrderEvent(
                ASSET,
                float(sequence),
                sequence,
                action,
                order_id,
                side,
                TICK * price,
                Decimal(size),
                "BENCH",
                "USD",
            )
        )
    return events, resting


def counted(stream: Iterable[Any]) -> list[Any]:
    """``stream`` with each event's second counted, and the nanoseconds past it its own."""

    return [
        replace(
            event,
            timestamp=Instant.of(
                seconds=int(event.timestamp), nanoseconds=event.sequence * 7_919 % 10**9
            ),
        )
        for event in stream
    ]


def replay(stream: Iterable[Any]) -> MarketState:
    state = MarketState()
    publish = MarketEngine.publish_depth
    for payload in stream:
        state = publish(state, payload)
    return state


class _Reader(BaseStrategy):
    """Reads the book at every depth event and asks for nothing."""

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        market = context.market
        book = getattr(market, "book", None)
        if book is not None:
            book(ASSET)
        return ()


def _backtest(dataset: MarketDataset) -> object:
    from tests.integration.harness import backtest_config, context_factory, running_strategy_state

    state = running_strategy_state("BENCH-S", _Reader(), subscriptions=frozenset({"depth"}))
    return BacktestEngine.run(backtest_config("BENCH-S"), dataset, state, context_factory)


def _check(
    l2: list[Any], l3: list[DepthOrderEvent], resting: dict[str, tuple[BookSide, int, int]]
) -> None:
    """Each stream's final book against a rebuild from scratch."""

    book = replay(l2).latest_books[ASSET]
    levels: dict[BookSide, dict[Decimal, Decimal]] = {BookSide.BID: {}, BookSide.ASK: {}}
    for payload in l2:
        if isinstance(payload, DepthSnapshot):
            levels[BookSide.BID] = {lv.price: lv.size for lv in payload.bids}
            levels[BookSide.ASK] = {lv.price: lv.size for lv in payload.asks}
            continue
        for change in payload.changes:
            if change.size:
                levels[change.side][change.price] = change.size
            else:
                del levels[change.side][change.price]
    assert [(lv.price, lv.size) for lv in book.bids] == sorted(
        levels[BookSide.BID].items(), reverse=True
    )
    assert [(lv.price, lv.size) for lv in book.asks] == sorted(levels[BookSide.ASK].items())
    state = replay(l3)
    summed: dict[tuple[BookSide, Decimal], Decimal] = {}
    for side, price, size in resting.values():
        summed[(side, TICK * price)] = summed.get((side, TICK * price), Decimal(0)) + size
    book = state.latest_books[ASSET]
    assert {(BookSide.BID, lv.price): lv.size for lv in book.bids} | {
        (BookSide.ASK, lv.price): lv.size for lv in book.asks
    } == summed
    assert set(state.depth_orders[ASSET]) == set(resting)


def run_benchmark() -> int:
    if ROLE not in ("authoritative", "diagnostic"):
        raise SystemExit(f"ALPHALAB_BENCHMARK_ROLE is authoritative or diagnostic, not {ROLE!r}.")
    print(f"Starting Depth Benchmark ({RECORDS} L2 updates, {RECORDS} L3 events, {ROLE})...")
    l2 = l2_stream(RECORDS)
    l3, resting = l3_stream(RECORDS)
    _check(l2, l3, resting)
    streams: dict[str, list[Any]] = {
        "L2 updates": l2,
        "L3 events": l3,
        "L2 updates, nanoseconds counted": counted(l2),
        "L3 events, nanoseconds counted": counted(l3),
    }
    for stated in ("L2 updates", "L3 events"):
        held, book = (
            replay(streams[name]).latest_books[ASSET]
            for name in (stated, f"{stated}, nanoseconds counted")
        )
        assert (held.bids, held.asks, held.sequence) == (book.bids, book.asks, book.sequence)
        assert type(book.timestamp) is Instant and book.timestamp > held.timestamp
    times = fastest([lambda stream=stream: replay(stream) for stream in streams.values()])
    failures = 0
    for name, seconds in zip(streams, times, strict=True):
        rate = RECORDS / seconds
        verdict = (
            "ok"
            if rate >= REQUIRED
            else (
                "BELOW THE REQUIRED RATE"
                if ROLE == "authoritative"
                else "below, diagnostic, not judged"
            )
        )
        if rate < REQUIRED and ROLE == "authoritative":
            failures += 1
        print(
            f"  {name}: {seconds:.3f} CPU s, {rate:,.0f} book events a second "
            f"(required {REQUIRED:,}), {seconds / RECORDS * 1e6:.1f} us an event {verdict}"
        )
    datasets = [
        MarketDataset.of("DEPTH-BENCH", streams[name][:BACKTEST_RECORDS])
        for name in ("L2 updates", "L2 updates, nanoseconds counted")
    ]
    run_times = fastest([lambda dataset=dataset: _backtest(dataset) for dataset in datasets])
    for name, run_time in zip(("", ", nanoseconds counted"), run_times, strict=True):
        print(
            f"  a depth-driven backtest{name}, the whole pipeline (not judged): "
            f"{BACKTEST_RECORDS / run_time:,.0f} records a second, "
            f"{run_time / BACKTEST_RECORDS * 1e6:.1f} us a record"
        )
    print(
        "  judged: CPU time, collector paused, the fastest of 3; "
        "final books checked against rebuilds"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run_benchmark())
