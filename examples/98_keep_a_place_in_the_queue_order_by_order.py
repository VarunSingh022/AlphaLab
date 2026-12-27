"""
AlphaLab Examples
=================

Example 98 : Keep a Place in the Queue, Order by Order

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 82 (a resting order behind a queue)
✓ Example 94 (depth replayed into a run's book)

Topics
------

• A queue model that reads every order of the feed (``MarketByOrderQueue``,
  ADR-0087)
• The same bid under no queue model, and under one that reads displayed sizes
• How far each is from the venue's own answer
• What the strategy itself is told of the orders ahead of it (``event.record``,
  ``context.market.feed_orders``, ADR-0100)

What this shows
---------------

A buyer joins the best bid of a quiet stock and waits. When does the bid fill?
The recorded market never held it, so a backtest has to say where it stood:

* **with no queue model** it is first in line, and the first sale at its price
  fills it;
* **by displayed sizes** (``PriceTimeQueue``) sales are counted off the size it
  joined behind. When the level shrinks for another reason, nothing says whether
  the order that left was ahead of it or behind, so the wait can come out too
  long. A trade past its price fills it whole, so it can also come out too short;
* **order by order** the feed names who left, who came after, and how much traded.

The venue here is **synthetic**: a small matching engine worked by a seeded
script of messages -- orders, cancels and sales. That lets the example do what no
recorded feed can. It works the same script twice: without the buyer, which is
the feed the backtests replay, and with the buyer's bid in the book, which is the
answer. The example stops if the order-by-order run and the venue differ in one
fill, for any of the moments the buyer might have joined.

They agree because nobody in the script changes their mind when the buyer
appears. In a real market somebody might, and no replay can say who.

Run

    python examples/98_keep_a_place_in_the_queue_order_by_order.py
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.data.feed import TradeAggressor
from alphalab.execution import ImmediateFill, MarketByOrderQueue, PriceTimeQueue, QueueModel
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market import BookSide, DepthAction, DepthOrderEvent, Tick
from alphalab.runtime import execution_assumptions
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (ACME,))
STRATEGY = "BIDDER"
CASH = Decimal("1000000.00")
T0 = 1_700_000_000.0
#: Prices in cents, and the messages of the script: five a second, for eight minutes.
MIDDLE, MESSAGES = 5000, 2400
LIMIT, SIZE = Decimal("49.99"), 1000
BUYER = "the buyer"


@dataclass(frozen=True)
class Message:
    """One line of the script: an ``order``, a ``cancel`` of one, or a ``sale`` or ``purchase``."""

    at: float
    kind: str
    name: str = ""
    side: BookSide = BookSide.BID
    price: int = 0
    size: int = 0


def script(seed: int = 98) -> tuple[Message, ...]:
    """What traders send the venue. Nothing in it depends on what the book looks like."""

    draw = random.Random(seed)
    messages: list[Message] = []
    names: list[str] = []
    for number in range(MESSAGES):
        at = T0 + number / 5
        chance = draw.random()
        if number < 40 or chance < 0.50:
            side = draw.choice((BookSide.BID, BookSide.ASK))
            away = draw.choices((1, 2, 3, 4), (55, 25, 12, 8))[0]
            price = MIDDLE - away if side is BookSide.BID else MIDDLE + away
            name = f"o{number}"
            names.append(name)
            messages.append(Message(at, "order", name, side, price, draw.randint(1, 6) * 100))
        elif chance < 0.86:
            messages.append(Message(at, "cancel", draw.choice(names[-110:])))
        else:
            kind = draw.choice(("sale", "purchase"))
            messages.append(Message(at, kind, size=draw.randint(1, 12) * 100))
    return tuple(messages)


@dataclass
class Venue:
    """A price-time matching engine, and the order-by-order feed it publishes."""

    queues: dict[tuple[BookSide, int], list[list[Any]]] = field(default_factory=dict)
    feed: list[DepthOrderEvent | Tick] = field(default_factory=list)
    bought: list[tuple[float, int]] = field(default_factory=list)
    sequence: int = 0

    def work(self, message: Message) -> None:
        if message.kind == "order":
            self.rest(message.at, message.name, message.side, message.price, message.size)
        elif message.kind == "cancel":
            for (side, price), queue in self.queues.items():
                for order in queue:
                    if order[0] == message.name:
                        queue.remove(order)
                        name, size = order
                        self._tell(message.at, DepthAction.CANCEL, name, side, price, size)
                        return
        else:
            hit = BookSide.BID if message.kind == "sale" else BookSide.ASK
            self._trade(message.at, hit, message.size)

    def rest(self, at: float, name: str, side: BookSide, price: int, size: int) -> None:
        self.queues.setdefault((side, price), []).append([name, size])
        self._tell(at, DepthAction.ADD, name, side, price, size)

    def ahead(self, side: BookSide, price: int) -> int:
        return sum(size for _, size in self.queues.get((side, price), []))

    def _trade(self, at: float, hit: BookSide, size: int) -> None:
        """Best price first, and at each price the first there first."""

        best = -1 if hit is BookSide.BID else 1
        for price in sorted((p for s, p in self.queues if s is hit), key=lambda p: best * p):
            queue = self.queues[hit, price]
            while queue and size > 0:
                name, resting = queue[0]
                traded = min(resting, size)
                size -= traded
                if traded == resting:
                    queue.pop(0)
                else:
                    queue[0][1] = resting - traded
                self._tell(at, DepthAction.EXECUTE, name, hit, price, traded)

    def _tell(
        self, at: float, action: DepthAction, name: str, side: BookSide, price: int, size: int
    ) -> None:
        if name == BUYER:
            if action is DepthAction.EXECUTE:
                self.bought.append((at, size))
            return
        self.sequence += 1
        cents, shares = Decimal(price) / 100, Decimal(size)
        if action is DepthAction.EXECUTE:
            seller = side is BookSide.BID
            who = TradeAggressor.SELLER if seller else TradeAggressor.BUYER
            trade = f"T{self.sequence}"
            self.feed.append(Tick(ACME.asset_id, at, cents, shares, trade, "XSYN", "USD", who))
        self.feed.append(
            DepthOrderEvent(
                ACME.asset_id,
                at,
                self.sequence,
                action,
                name,
                side,
                cents,
                shares,
                "XSYN",
                "USD",
            )
        )


SCRIPT = script()


def worked(joins: float | None = None) -> tuple[Venue, int]:
    """The venue after the whole script, and what the buyer joined behind at ``joins``."""

    venue, ahead = Venue(), 0
    price = int(LIMIT * 100)
    for message in SCRIPT:
        venue.work(message)
        if message.at == joins:
            ahead = venue.ahead(BookSide.BID, price)
            venue.rest(message.at, BUYER, BookSide.BID, price, SIZE)
    return venue, ahead


RECORDED = MarketDataset.of("acme-orders", worked()[0].feed)


class Bids(BaseStrategy):
    """Bids for ``SIZE`` at ``LIMIT``, once."""

    def __init__(self, at: float) -> None:
        self._at = at

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.timestamp != self._at:
            return ()
        terms = OrderTerms.limit(LIMIT)
        return (Intent(STRATEGY, ACME.asset_id, Decimal(SIZE), timestamp=self._at, terms=terms),)


class Watches(Bids):
    """The same bid, and what became of the orders that were ahead of it (v4.4, ADR-0100).

    The feed names each order, and the strategy is handed what the feed says of it.
    """

    def __init__(self, at: float) -> None:
        super().__init__(at)
        self.ahead: set[str] = set()
        self.gone = {DepthAction.CANCEL: 0, DepthAction.EXECUTE: 0}

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        change = event.record
        if change.order_id in self.ahead and change.action in self.gone:
            self.gone[change.action] += int(change.size)
        elif event.timestamp == self._at:
            self.ahead = {
                name
                for name, order in context.market.feed_orders(ACME.asset_id).items()
                if (order.side, order.price) == (BookSide.BID, LIMIT)
            }
        return super().on_depth(context, event)


def replayed(
    joins: float, queue: QueueModel | None, strategy: Bids | None = None
) -> BacktestResult:
    """The backtest of the bid placed at ``joins``, its place kept by ``queue``."""

    config = run_config(
        account="ACC-98",
        currency="USD",
        cash=CASH,
        strategies={STRATEGY: CASH},
        cash_buffer=Decimal(0),
        limits=cash_account_limits(CASH, units=Decimal(50000), zone="UTC"),
        shorting=False,
        whole_units=True,
        commission=PerShareCommission(Decimal(0)),
        instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT,
        fill_policy=ImmediateFill(),
        seed=98,
        start=T0 - 1.0,
    )
    state = start_strategy(
        create_runtime(),
        STRATEGY,
        strategy or Bids(joins),
        config={},
        subscriptions={"depth"},
        at=T0 - 1.0,
    )
    result: BacktestResult = BacktestEngine.run(
        config,
        RECORDED,
        state,
        context_factory(FixedClock(T0), DiscardingLogger()),
        queue=queue,
    )
    return result


def fills(result: BacktestResult) -> list[tuple[float, int]]:
    """When and how much the bid bought, an instant's executions together."""

    bought: dict[float, int] = {}
    for report in result.state.execution.history:
        if report.fill_price != LIMIT or report.liquidity_flag != "MAKER":
            raise SystemExit("A resting bid fills at its limit, as a maker.")
        bought[report.timestamp] = bought.get(report.timestamp, 0) + int(report.fill_quantity)
    return list(bought.items())


def together(bought: Sequence[tuple[float, int]]) -> list[tuple[float, int]]:
    found: dict[float, int] = {}
    for at, size in bought:
        found[at] = found.get(at, 0) + size
    return list(found.items())


def waited(joins: float, bought: Sequence[tuple[float, int]]) -> float | None:
    """How long the bid waited to be filled whole, or ``None`` if it was not."""

    return bought[-1][0] - joins if sum(size for _, size in bought) == SIZE else None


def shown(seconds: float | None) -> str:
    return "not filled" if seconds is None else f"{seconds:.1f} s"


def who_left(joins: float, ahead: int, first: float) -> tuple[int, int]:
    """Of the size the bid joined behind, what was cancelled and what traded before it filled."""

    before = {order[0] for order in _standing(joins)}
    gone = {DepthAction.CANCEL: 0, DepthAction.EXECUTE: 0}
    for event in RECORDED.records:
        change = event.payload
        if not isinstance(change, DepthOrderEvent) or not joins < change.timestamp <= first:
            continue
        if change.order_id in before and change.action in gone:
            gone[change.action] += int(change.size)
    if sum(gone.values()) != ahead:
        raise SystemExit("The bid filled with someone still ahead of it.")
    return gone[DepthAction.CANCEL], gone[DepthAction.EXECUTE]


def _standing(at: float) -> list[list[Any]]:
    venue = Venue()
    for message in SCRIPT:
        if message.at > at:
            break
        venue.work(message)
    return venue.queues[BookSide.BID, int(LIMIT * 100)]


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 98 : Keep a Place in the Queue, Order by Order")
    print("=" * 72)
    orders = [m.at for m in SCRIPT if m.kind == "order"]
    moments = orders[60:1000:85]
    changes = sum(isinstance(r.payload, DepthOrderEvent) for r in RECORDED.records)
    print(f"\n  {changes:,} order events and {len(RECORDED.records) - changes:,} trades. A bid for")
    print(f"  {SIZE:,} at {LIMIT} joins at each of {len(moments)} moments, and waits:")
    print(
        f"\n  {'joins at':>8}{'behind':>8}{'cancelled':>11}{'traded':>8}"
        f"{'no queue':>12}{'by size':>12}{'by order':>12}{'the venue':>12}"
    )
    models: tuple[QueueModel | None, ...] = (None, PriceTimeQueue(), MarketByOrderQueue())
    errors: list[list[float]] = [[], [], []]
    for joins in moments:
        venue, ahead = worked(joins)
        truth = together(venue.bought)
        watching = Watches(joins)
        answers = [fills(replayed(joins, model)) for model in models[:-1]]
        answers.append(fills(replayed(joins, models[-1], watching)))
        if answers[-1] != truth:
            raise SystemExit(f"Order by order the run says {answers[-1]}, and the venue {truth}.")
        waits = [waited(joins, answer) for answer in (*answers, truth)]
        exact = waits[-1]
        for error, wait in zip(errors, waits, strict=False):
            if exact is not None and wait is not None:
                error.append(wait - exact)
        cancelled, traded = who_left(joins, ahead, truth[0][0])
        if tuple(watching.gone.values()) != (cancelled, traded):
            raise SystemExit("The strategy was told of other orders leaving.")
        print(
            f"  {joins - T0:>7.0f}s{ahead:>8,}{cancelled:>11,}{traded:>8,}"
            + "".join(f"{shown(wait):>12}" for wait in waits)
        )
    print("\n  How far each is from the venue's own answer, on average:")
    names = ("no queue model", "by displayed size", "order by order")
    for name, error in zip(names, errors, strict=True):
        away = sum(map(abs, error)) / len(error)
        print(f"  {name:<20}{away:>7.1f} s, over the {len(error)} it filled")
    config = replayed(moments[0], models[-1])
    described = execution_assumptions(config.run.config.pipeline, ImmediateFill(), models[-1])
    print(f"\n  The run records its queue model: {described.queue_model}")
    print("  Every fill of the order-by-order runs is the venue's own.")
    print("  And the strategy, reading the feed, counted the same orders leave ahead of it.")


if __name__ == "__main__":
    main()
