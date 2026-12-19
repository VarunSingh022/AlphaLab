"""
AlphaLab Examples
=================

Example 94 : A Passive Market Maker on Replayed Depth

Difficulty : Advanced

Estimated Time : 15 minutes

Topics
------

• Declared L2 depth read from a flat file and replayed into the run's book
  (ADR-0070, BDY-018)
• A strategy reading the book through ``on_depth`` and ``context.market.book``
• Passive orders joining the queue the book displays, filled only as prints
  consume it (``PriceTimeQueue``)
• The same study under pro-rata allocation, declared hidden liquidity and a
  declared fill probability

What this shows
---------------

WS-17's study (plan item 14). One equity's L2 feed -- ten levels a side, each
packet the levels that changed -- and the trade prints between them are
generated from a fixed seed and written as a depth table, the form a vendor's
file would take. ``read_depth_updates`` reads it through the columns stated for
it, and the records replay into the run's book.

A market maker quotes one lot at the best bid and one at the best ask. It
re-quotes only when the best prices move, so a quote keeps its place in the
queue while they hold; it stops buying at an inventory of +300 and stops
selling at -300, reading its own position from ``context.holdings``.

How many of its quotes fill is the whole question, and the answer is the queue
model's:

* **no queue model** -- a quote fills when the market touches it, as if nothing
  were ahead of it: the optimistic answer;
* **price-time** -- it joins behind what the book displays at its price and
  fills as prints at its price, by the other side, consume that queue;
* **pro rata** -- each print at its price is shared with what is displayed
  there in proportion to size;
* **hidden liquidity** -- half again what is displayed assumed hidden ahead;
* **a fill probability** -- each fill price-time allows happens three times in
  five, drawn by the order and the instant from a declared seed.

Each is a declared model in the run's execution assumptions, so two runs under
one are the same run, and under two are two.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.data.csv_source import read_delimited
from alphalab.data.feed import TradeAggressor
from alphalab.data.time import TimestampFormat
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.queue import FillProbability, HiddenLiquidity, PriceTimeQueue, ProRataQueue
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market import BookSide, DepthColumns, DepthReceived, read_depth_updates
from alphalab.market.tick import Tick
from alphalab.strategy import BaseStrategy, Intent, IntentKind, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

MMCO = InstrumentRecord("MMCO", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (MMCO,))
ASSET = MMCO.asset_id
STRATEGY = "MM"
CASH = Decimal("1000000.00")
T0 = 1_700_000_000.0
TICK = Decimal("0.01")
LOT = Decimal(100)
LIMIT = Decimal(300)
EVENTS = 3000

COLUMNS = DepthColumns(
    "time", "seq", "side", "price", "size", orders="orders",
    side_codes={"B": BookSide.BID, "S": BookSide.ASK},
)  # fmt: skip


def feed(seed: int = 94) -> tuple[str, list[Tick]]:
    """A seeded L2 feed as a depth table, and the prints between its packets.

    Ten levels a side about a mid that walks a tick at a time. Each event is a
    packet -- liquidity added or withdrawn near the top -- or a print at the
    best price by the other side, followed by the packet showing what it took.
    """

    draw = random.Random(seed)
    mid = 5000
    book = {
        BookSide.BID: {mid - 1 - i: draw.randint(2, 12) * 100 for i in range(10)},
        BookSide.ASK: {mid + 1 + i: draw.randint(2, 12) * 100 for i in range(10)},
    }
    rows = ["time,seq,side,price,size,orders"]
    prints: list[Tick] = []
    sequence = 0

    def packet(at: float, changes: list[tuple[BookSide, int, int]]) -> None:
        nonlocal sequence
        sequence += 1
        for side, price, size in changes:
            code = "B" if side is BookSide.BID else "S"
            rows.append(f"{at:.3f},{sequence},{code},{TICK * price},{size},{max(1, size // 300)}")

    packet(T0, [(s, p, q) for s in book for p, q in book[s].items()])
    for index in range(1, EVENTS):
        at = T0 + index * 0.25
        side = draw.choice((BookSide.BID, BookSide.ASK))
        levels = book[side]
        best = max(levels) if side is BookSide.BID else min(levels)
        roll = draw.random()
        if roll < 0.35:
            # A print at the best price, by the other side, and the packet after it.
            taken = min(levels[best], draw.randint(1, 6) * 100)
            aggressor = TradeAggressor.SELLER if side is BookSide.BID else TradeAggressor.BUYER
            prints.append(Tick(ASSET, at, TICK * best, Decimal(taken), f"P{index}", "XSYN", "USD",
                               aggressor))  # fmt: skip
            left = levels[best] - taken
            changes = [(side, best, left)]
            if left:
                levels[best] = left
            else:
                del levels[best]
                deeper = (min(levels) - 1) if side is BookSide.BID else (max(levels) + 1)
                levels[deeper] = draw.randint(2, 12) * 100
                changes.append((side, deeper, levels[deeper]))
            packet(at + 0.001, changes)
            continue
        offset = draw.randint(0, 3)
        price = best - offset if side is BookSide.BID else best + offset
        opposite = book[BookSide.ASK if side is BookSide.BID else BookSide.BID]
        if roll > 0.93 and len(opposite) > 1:
            # Liquidity steps inside the spread when there is room for it.
            inside = best + 1 if side is BookSide.BID else best - 1
            far = min(opposite) if side is BookSide.BID else max(opposite)
            if inside != far:
                price = inside
        size = max(0, levels.get(price, 0) + draw.choice((-2, -1, 1, 2, 3)) * 100)
        if size == 0 and price not in levels:
            size = 100
        if size:
            levels[price] = size
        else:
            del levels[price]
        changes = [(side, price, size)]
        if len(levels) < 10:
            deeper = (min(levels) - 1) if side is BookSide.BID else (max(levels) + 1)
            levels[deeper] = draw.randint(2, 12) * 100
            changes.append((side, deeper, levels[deeper]))
        packet(at, changes)
    return "\n".join(rows) + "\n", prints


class MarketMaker(BaseStrategy):
    """Quotes a lot at each best price, re-quoting only when they move."""

    def __init__(self) -> None:
        self._quoted: tuple[Decimal, Decimal] | None = None

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        if not isinstance(event, DepthReceived):
            return ()  # a one-sided book shows no spread to quote
        bid, ask = event.book.bids[0].price, event.book.asks[0].price
        if (bid, ask) == self._quoted:
            return ()  # keep the place in the queue
        self._quoted = (bid, ask)
        held = context.holdings.quantity(ASSET)
        now = event.timestamp
        intents = [Intent(STRATEGY, ASSET, Decimal(0), timestamp=now, kind=IntentKind.CANCEL)]
        if held < LIMIT:
            intents.append(Intent(STRATEGY, ASSET, LOT, timestamp=now, terms=OrderTerms.limit(bid)))
        if held > -LIMIT:
            intents.append(
                Intent(STRATEGY, ASSET, -LOT, timestamp=now, terms=OrderTerms.limit(ask))
            )
        return intents


CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())
MODELS: dict[str, Any] = {
    "no queue model": None,
    "price-time": PriceTimeQueue(),
    "pro rata": ProRataQueue(),
    "hidden liquidity 0.5": HiddenLiquidity(PriceTimeQueue(), Decimal("0.5")),
    "fill probability 0.6": FillProbability(PriceTimeQueue(), Decimal("0.6"), seed=94),
}


def dataset() -> MarketDataset:
    table, prints = feed()
    updates = read_depth_updates(
        read_delimited(table, None), COLUMNS, asset_id=ASSET, venue="XSYN", currency="USD",
        timestamp_format=TimestampFormat.EPOCH_SECONDS,
    )  # fmt: skip
    records: list[Any] = sorted([*updates, *prints], key=lambda item: item.timestamp)
    return MarketDataset.of("mm-replayed-depth", records)


def run(queue: Any, data: MarketDataset) -> Any:
    config = run_config(
        account="ACC-MM", currency="USD", cash=CASH, strategies={STRATEGY: CASH},
        cash_buffer=Decimal(0), limits=cash_account_limits(CASH, units=Decimal(1000), zone="UTC"),
        shorting=True, whole_units=True, commission=PerShareCommission(Decimal(0)),
        instruments=REGISTRY, fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(),
        seed=94, start=T0 - 1.0,
    )  # fmt: skip
    state = start_strategy(create_runtime(), STRATEGY, MarketMaker(), config={},
                           subscriptions={"depth"}, at=T0 - 1.0)  # fmt: skip
    return BacktestEngine.run(config, data, state, CONTEXTS, queue=queue)


def summary(result: Any) -> dict[str, Any]:
    pipeline = result.run.pipeline
    fills = list(pipeline.fills)
    bought = sum((f.quantity for f in fills if f.side.value == "buy"), Decimal(0))
    sold = sum((f.quantity for f in fills if f.side.value == "sell"), Decimal(0))
    equity = pipeline.portfolio_snapshots[-1].total_equity
    return {"fills": len(fills), "bought": bought, "sold": sold, "position": bought - sold,
            "pnl": equity - CASH}  # fmt: skip


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 94 : A Passive Market Maker on Replayed Depth")
    print("=" * 72)
    data = dataset()
    print(f"\n  {len(data.records)} records: depth packets read from the table, and prints")
    print(
        f"\n  {'queue model':22} {'fills':>6} {'bought':>8} {'sold':>8} {'position':>9} {'P&L':>11}"
    )
    for name, queue in MODELS.items():
        row = summary(run(queue, data))
        print(f"  {name:22} {row['fills']:>6} {row['bought']:>8} {row['sold']:>8} "
              f"{row['position']:>9} {row['pnl']:>11.2f}")  # fmt: skip
    print("\n  The quotes and the feed are the same in every row: what differs is how")
    print("  much of the queue the model says was ahead of them, and so what filled.")


if __name__ == "__main__":
    main()
