"""Every price a walking run traded at was displayed, and none was taken twice (ADR-0086).

An independent check of the fill model that walks the book. Each run here is made
of random books, quotes, trades and bars in two shares, and a strategy that asks
for orders of every kind at random events of either. The run is then judged from
its feed and its executions alone: this file keeps its own account of what each
share displays and of what has been taken of it, and holds every execution to it:

* an order that takes trades at prices displayed at that instant, by a book that
  still stands: best first, passing by nothing it could have had, and never for
  more than is left there of what the feed shows;
* what it did not get was not there to be had, and an order that finds no book
  standing trades nothing until one does;
* a limit order takes only at the first book it meets, and only if it was priced
  to; anything it trades after, or resting from the first, is at its own limit;
* what an order gets from inside a bar is the bar's price, not the book's.

An engine that traded through a price, took one twice, or met a book that a trade
had already moved, fails this without the test knowing how the engine works.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_DOWN, Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import OrderType
from alphalab.data.feed import TradeAggressor
from alphalab.execution.latency import ConstantLatency, DeterministicLatency
from alphalab.execution.policy import BookWalkFill, FillTiming, LatencyPricing, RestRemainder
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.slippage import FixedSlippage
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.depth import DepthSnapshot
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.oms.order import Order
from alphalab.oms.status import OrderStatus, Side
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
)

D = Decimal
DEEP, TOP = equity("DEEP"), equity("TOP")  # one feeds its depth, the other its quotes
ASSETS = (DEEP.asset_id, TOP.asset_id)
T0, STEP = 1_767_657_600.0, 30.0  # one event every thirty seconds, so a minute's bar spans two
TICK = D("0.1")
NOW_OR_NEVER = (TimeInForce.IOC, TimeInForce.FOK)

Record = DepthSnapshot | Quote | Tick | Bar
Levels = tuple[tuple[Decimal, Decimal], ...]


# --------------------------------------------------------------------------- #
# The feed
# --------------------------------------------------------------------------- #


def side_of_book(rng: random.Random, best: Decimal, away: int, depth: int) -> Levels:
    levels, price = [], best
    for _ in range(depth):
        levels.append((price, D(rng.choice((3, 5, 10, 20, 40, 60)))))
        price += away * TICK * rng.choice((1, 1, 2, 4))
    return tuple(levels)


def feed(rng: random.Random, events: int) -> tuple[Record, ...]:
    """Books and quotes that often show again what they showed, and trades and bars between."""

    middle = dict.fromkeys(ASSETS, D(100))
    shown: dict[str, tuple[Levels, Levels]] = {}
    made: list[Record] = []
    for n in range(events):
        asset_id = ASSETS[n] if n < 2 else rng.choice(ASSETS)
        at = T0 + n * STEP
        kind = "book" if n < 2 else rng.choice(("book",) * 6 + ("trade",) * 2 + ("bar",) * 2)
        if rng.random() < 0.35:
            middle[asset_id] += TICK * rng.randint(-6, 6)
        mid = middle[asset_id]
        if kind == "book":
            bids, asks = shown.get(asset_id, ((), ()))
            moved = not bids or not bids[0][0] < mid < asks[0][0]
            if moved or rng.random() < 0.3:
                depth = 1 if asset_id == TOP.asset_id else rng.randint(1, 5)
                bids = side_of_book(rng, mid - TICK * rng.randint(1, 3), -1, depth)
                asks = side_of_book(rng, mid + TICK * rng.randint(1, 3), 1, depth)
            elif rng.random() < 0.5:  # one size changes
                price, _ = asks[-1]
                asks = (*asks[:-1], (price, D(rng.randint(1, 60))))
            shown[asset_id] = bids, asks
            made.append(displaying(rng, asset_id, at, n, bids, asks))
        elif kind == "trade":
            price = mid + TICK * rng.randint(-4, 4)
            size = D(rng.randint(1, 40))
            made.append(
                Tick(asset_id, at, price, size, f"T{n}", "XNAS", "USD", TradeAggressor.BUYER)
            )
        else:
            opened, closed = (mid + TICK * rng.randint(-3, 3) for _ in range(2))
            high = max(opened, closed) + TICK * rng.randint(0, 4)
            low = min(opened, closed) - TICK * rng.randint(0, 4)
            volume = D(rng.randint(1, 80))
            made.append(
                Bar(asset_id, at, opened, high, low, closed, volume, None, None, TimeFrame.M1)
            )
    return tuple(made)


def displaying(
    rng: random.Random, asset_id: str, at: float, n: int, bids: Levels, asks: Levels
) -> Record:
    if asset_id == TOP.asset_id:
        (bid, bid_size), (ask, ask_size) = bids[0], asks[0]
        return Quote(asset_id, at, bid, ask, bid_size, ask_size, "XNAS", "USD")
    if rng.random() < 0.06:  # now and then one side is empty
        bids, asks = rng.choice((((), asks), (bids, ())))
    bid_side, ask_side = (
        tuple(OrderBookLevel(price, size, 1) for price, size in side) for side in (bids, asks)
    )
    return DepthSnapshot(asset_id, at, n, bid_side, ask_side, "XNAS", "USD")


# --------------------------------------------------------------------------- #
# The orders
# --------------------------------------------------------------------------- #


class Asks(BaseStrategy):
    """Asks at random, near the middle the run marks each share at."""

    def __init__(self, rng: random.Random, odds: float) -> None:
        self._rng, self._odds = rng, odds
        self._marks: dict[str, Decimal] = {}

    def _ask(self, asset_id: str, price: Decimal | None) -> Iterable[Intent]:
        rng = self._rng
        if price is not None:
            self._marks[asset_id] = price
        if len(self._marks) < 2 or rng.random() > self._odds:
            return ()
        target = rng.choice(ASSETS)
        asked = {self._terms(target) for _ in range(rng.choice((1, 1, 2)))}
        return tuple(
            Intent("S", target, D(rng.choice((-1, 1)) * rng.randint(1, 70)), terms=terms)
            for terms in sorted(asked, key=repr)
        )

    def _terms(self, asset_id: str) -> OrderTerms:
        rng, near = self._rng, self._marks[asset_id]
        near = near.quantize(TICK)
        kind = rng.choice((OrderType.MARKET,) * 4 + (OrderType.LIMIT,) * 5 + (OrderType.STOP,) * 2)
        if kind is OrderType.MARKET:
            return MARKET
        price = near + TICK * rng.randint(-6, 6)
        if kind is OrderType.LIMIT:
            return OrderTerms(
                kind,
                limit_price=price,
                time_in_force=rng.choice((TimeInForce.GTC,) * 3 + NOW_OR_NEVER),
            )
        if rng.random() < 0.5:
            return OrderTerms(kind, stop_price=price, time_in_force=TimeInForce.GTC)
        return OrderTerms(
            OrderType.STOP_LIMIT,
            limit_price=price + TICK * rng.randint(-2, 2),
            stop_price=price,
            time_in_force=TimeInForce.GTC,
        )

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.asset_id if hasattr(event, "asset_id") else DEEP.asset_id, None)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.quote.asset_id, (event.quote.bid + event.quote.ask) / 2)

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.tick.asset_id, event.tick.price)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.bar.asset_id, event.bar.close)


# --------------------------------------------------------------------------- #
# This file's own account of what is displayed
# --------------------------------------------------------------------------- #


@dataclass
class Shown:
    """One share's book, from its feed, and what this run's executions took of it."""

    rate: Decimal
    whole: bool
    slip: Decimal
    against: dict[Side, Levels] = field(default_factory=lambda: {Side.BUY: (), Side.SELL: ()})
    taken: dict[Side, dict[Decimal, Decimal]] = field(
        default_factory=lambda: {Side.BUY: {}, Side.SELL: {}}
    )
    stands: bool = False
    mark: Decimal | None = None

    def meet(self, record: Record) -> None:
        """What ``record`` says of the book."""

        if isinstance(record, DepthSnapshot | Quote):
            bids, asks = levels_of(record)
            self._displays(Side.SELL, bids)
            self._displays(Side.BUY, asks)
            self.stands = True
            if bids and asks:
                self.mark = (bids[0][0] + asks[0][0]) / 2
            return
        asks, bids = self.against[Side.BUY], self.against[Side.SELL]
        if isinstance(record, Tick):
            price = record.price
            gone = (bids and price <= bids[0][0]) or (asks and price >= asks[0][0])
        else:
            price = record.close
            gone = (bids and price < bids[0][0]) or (asks and price > asks[0][0])
        self.mark = price
        if gone:
            self.stands = False

    def _displays(self, side: Side, levels: Levels) -> None:
        now, held = dict(levels), self.taken[side]
        for price in list(held):
            if price in now:
                held[price] = min(held[price], now[price])
            elif not levels or not self._worse(side, price, levels[-1][0]):
                del held[price]  # gone; one behind the deepest shown is not seen to be
        self.against[side] = levels

    @staticmethod
    def _worse(side: Side, price: Decimal, than: Decimal) -> bool:
        return price > than if side is Side.BUY else price < than

    def paid(self, side: Side, price: Decimal) -> Decimal:
        """What a taker pays for a displayed price: that, and the run's slippage."""

        return price + self.slip if side is Side.BUY else price - self.slip

    def open_to(self, side: Side, limit: Decimal | None, slipped: bool = True) -> Levels:
        """The displayed prices with something left for an order, and how much, best first."""

        found = []
        for price, size in self.against[side]:
            costs = self.paid(side, price) if slipped else price
            if limit is not None and self._worse(side, costs, limit):
                break
            left = size * self.rate - self.taken[side].get(price, D(0))
            left = left.to_integral_value(ROUND_DOWN) if self.whole else left
            if left > 0:
                found.append((price, left))
        return tuple(found)

    def take(self, side: Side, price: Decimal, quantity: Decimal) -> None:
        self.taken[side][price] = self.taken[side].get(price, D(0)) + quantity

    def priced_to_take(self, side: Side, limit: Decimal) -> bool:
        """Whether a limit is at or through the best price against it, or the mark without one."""

        best = self.mark
        if self.stands:
            if not self.against[side]:
                return False
            best = self.against[side][0][0]
        assert best is not None
        return not self._worse(side, best, limit)


def levels_of(record: DepthSnapshot | Quote) -> tuple[Levels, Levels]:
    if isinstance(record, Quote):
        return ((record.bid, record.bid_size),), ((record.ask, record.ask_size),)
    return (
        tuple((level.price, level.size) for level in record.bids),
        tuple((level.price, level.size) for level in record.asks),
    )


# --------------------------------------------------------------------------- #
# The judge
# --------------------------------------------------------------------------- #


@dataclass
class Placed:
    """One order, and how far its executions have come."""

    order: Order
    ready: float  # when it reached the market: as it was placed, or once its latency had passed
    left: Decimal
    may_take: bool = True  # a limit order's, as it was priced when it reached the market
    turned: bool = False  # whether it has had a turn
    met: float | None = None  # when it met the book it could take from: its one attempt


class Judge:
    """Holds a run's executions, in order, to the feed it was given."""

    def __init__(self, result: BacktestResult, records: Sequence[Record], slip: Decimal) -> None:
        pipeline, policy = result.config.pipeline, result.config.fill_policy
        assert isinstance(policy, BookWalkFill)
        self.timing = pipeline.fill_timing
        whole = pipeline.allocation_constraints.enforce_integer_quantities
        self.rate, self.rests = policy.participation_rate, pipeline.remainder is not None
        self.books = {
            asset_id: Shown(policy.participation_rate, whole, slip) for asset_id in ASSETS
        }
        self.records = records
        self.reports = result.state.execution.history
        self.placed = {}
        for order in result.state.oms.orders.orders():
            ready = float(order.metadata.get("latency_ready_at", order.created_at))
            self.placed[str(order.order_id.value)] = Placed(order, ready, order.quantity)
        self.opened: dict[str, float] = {}
        self.seen: Counter[str] = Counter()

    def run(self) -> Counter[str]:
        for record in self.records:
            now = [r for r in self.reports if r.timestamp == record.timestamp]
            self.books[record.asset_id].meet(record)
            opened = self._opening(record)
            for order in self.placed.values():
                self._priced(order, record, opened)
            for report in now:
                self._judge(report, record, opened)
            took = {r.order_id for r in now if r.liquidity_flag == "TAKER"}
            self._nothing_left(record, took, opened)
            if isinstance(record, Bar):
                self.opened[record.asset_id] = record.timestamp
        assert sum(o.order.quantity - o.left for o in self.placed.values()) == sum(
            r.fill_quantity for r in self.reports
        )
        return self.seen

    def _opening(self, record: Record) -> float | None:
        """When a bar opened: with its minute, or at the share's last bar when that is later."""

        if not isinstance(record, Bar):
            return None
        return max(record.timestamp - 60.0, self.opened.get(record.asset_id, 0.0))

    def _priced(self, placed: Placed, record: Record, opened: float | None) -> None:
        """Whether a limit order is to take: as the market stands when the order gets to it.

        That is as the last event before then left it, or, for an order that got
        there within a bar, as the bar closed.
        """

        order, at = placed.order, record.timestamp
        if order.order_type is not OrderType.LIMIT or order.time_in_force in NOW_OR_NEVER:
            return
        assert order.limit_price is not None
        coming = order.asset_id == record.asset_id and order.created_at < at < placed.ready
        within = (
            not placed.turned
            and order.created_at < placed.ready <= at
            and opened is not None
            and order.asset_id == record.asset_id
            and placed.ready > opened
        )
        if order.created_at == at or coming or within:
            book = self.books[order.asset_id]
            placed.may_take = book.priced_to_take(order.side, order.limit_price)

    def _inside(self, placed: Placed, record: Record, opened: float | None) -> bool:
        """Whether the order had the whole bar, and its price came from inside it."""

        order = placed.order
        if opened is None or max(placed.ready, order.created_at) > opened:
            return False
        triggered = order.triggered_at
        if order.stop_price is None or (triggered is not None and triggered < record.timestamp):
            # Its turn is the bar's open, or a stop triggered since the bar opened has none.
            started = triggered is None or triggered <= opened
            return self.timing is FillTiming.NEXT_OPEN and started
        return triggered in (None, record.timestamp)

    def _judge(self, report: Any, record: Record, opened: float | None) -> None:
        placed = self.placed[report.order_id]
        order, book, price = placed.order, self.books[report.asset_id], report.fill_price
        quantity, side = report.fill_quantity, order.side
        why = (order.terms, order.created_at - T0, report, book)
        assert 0 < quantity <= placed.left, why
        assert placed.ready <= report.timestamp, why
        limit = order.limit_price
        if limit is not None:
            assert not book._worse(side, price, limit), why
        if report.liquidity_flag == "MAKER":
            self._resting(placed, report, record, why)
        elif self._inside(placed, record, opened):
            assert isinstance(record, Bar), why
            base = record.open
            if order.stop_price is not None and order.triggered_at in (None, record.timestamp):
                assert record.low <= order.stop_price <= record.high or not book._worse(
                    side, order.stop_price, record.open
                ), why
                base = max(base, order.stop_price) if side is Side.BUY else min(
                    base, order.stop_price
                )  # fmt: skip
            assert price == book.paid(side, base), why
            placed.met = report.timestamp
            self.seen["inside a bar"] += 1
        else:
            self._taking(placed, report, why)
        placed.left -= quantity

    def _taking(self, placed: Placed, report: Any, why: Any) -> None:
        """An execution at a displayed price: the best there is, for no more than is left there."""

        order, book = placed.order, self.books[report.asset_id]
        assert book.stands, why
        assert placed.may_take, why
        assert placed.met in (None, report.timestamp) or self._goes_on(order), why
        offered = book.open_to(order.side, order.limit_price)
        assert offered, why
        best, left = offered[0]
        assert report.fill_price == book.paid(order.side, best), why
        assert report.fill_quantity == min(left, placed.left), why
        book.take(order.side, best, report.fill_quantity)
        placed.met = report.timestamp
        self.seen["taken later" if order.created_at < report.timestamp else "taken at once"] += 1
        self.seen["a price after the best"] += best != book.against[order.side][0][0]

    def _resting(self, placed: Placed, report: Any, record: Record, why: Any) -> None:
        """A fill at the order's own limit, for no more than reached it there."""

        order, book, limit = placed.order, self.books[report.asset_id], placed.order.limit_price
        assert limit is not None and record.asset_id == report.asset_id, why
        better = isinstance(record, Bar) and report.fill_price == record.open
        assert report.fill_price == limit or better, why
        quantity = report.fill_quantity
        if isinstance(record, DepthSnapshot | Quote):
            for price, left in book.open_to(order.side, limit, slipped=False):
                part = min(left, quantity)
                book.take(order.side, price, part)
                quantity -= part
                if not quantity:
                    break
            assert not quantity, why
            self.seen["reached by a display"] += 1
            return
        traded, size = (
            ((record.price,), record.quantity)
            if isinstance(record, Tick)
            else ((record.high, record.low), record.volume)
        )
        assert any(not book._worse(order.side, each, limit) for each in traded), why
        assert quantity <= size * self.rate, why
        self.seen["reached by a trade"] += 1

    def _goes_on(self, order: Order) -> bool:
        """Whether what an order did not get at its attempt is tried for again."""

        return self.rests and order.order_type in (OrderType.MARKET, OrderType.STOP)

    def _nothing_left(self, record: Record, took: set[str], opened: float | None) -> None:
        """No order that had its turn at a standing book left what it could have taken."""

        for key, placed in self.placed.items():
            order, book = placed.order, self.books[placed.order.asset_id]
            if not self._has_turn(placed, record):
                continue
            placed.turned = True
            if self._inside(placed, record, opened):
                if order.stop_price is None:
                    placed.may_take = placed.may_take and order.order_type is OrderType.MARKET
                continue
            if not (placed.may_take and book.stands):
                continue
            if order.stop_price is not None and key not in took:
                continue  # its price may not have been reached
            if placed.met not in (None, record.timestamp):
                continue
            placed.met = record.timestamp
            if not placed.left:
                continue
            offered = book.open_to(order.side, order.limit_price)
            if order.time_in_force is TimeInForce.FOK:
                assert key not in took
                assert sum(left for _, left in offered) < order.quantity
                self.seen["killed"] += 1
            else:
                assert not offered, (order.terms, order.created_at - T0, record, offered, book)
                self.seen["the rest was not there"] += 1

    def _has_turn(self, placed: Placed, record: Record) -> bool:
        """Whether the order had a turn at ``record``: its own event, or a later one of its share.

        A book with an empty side prices nothing, and gives no working order a turn.
        """

        order = placed.order
        if placed.ready > record.timestamp or order.created_at > record.timestamp:
            return False
        if order.created_at == record.timestamp:
            return self.timing is FillTiming.SAME_EVENT and placed.ready == order.created_at
        if record.asset_id != order.asset_id:
            return False
        return not (isinstance(record, DepthSnapshot) and not (record.bids and record.asks))


# --------------------------------------------------------------------------- #
# The runs
# --------------------------------------------------------------------------- #

SETTINGS: Mapping[str, Mapping[str, Any]] = {
    "same event": {},
    "same event, a share, whole units": {"rate": D("0.5"), "whole": True},
    "same event, resting remainders": {"remainder": RestRemainder(events=2)},
    "same event, slippage": {"slip": D("0.1")},
    "next event": {"fill_timing": FillTiming.NEXT_EVENT},
    "next event, a share": {"fill_timing": FillTiming.NEXT_EVENT, "rate": D("0.3")},
    "next open": {"fill_timing": FillTiming.NEXT_OPEN},
    "latency": {"latency": True},
}


def ran(seed: int, name: str, events: int = 160) -> tuple[BacktestResult, tuple[Record, ...]]:
    rng, given = random.Random(seed), dict(SETTINGS[name])
    records = feed(rng, events)
    slip, latency = given.pop("slip", D(0)), given.pop("latency", False)
    simulator = ExecutionSimulator(
        slippage_model=FixedSlippage(slip),
        latency_model=DeterministicLatency(0.0, 75.0) if latency else ConstantLatency(0.0),
    )
    policy = BookWalkFill(given.pop("rate", D(1)))
    whole = given.pop("whole", False)
    if latency:
        given["latency_pricing"] = LatencyPricing.POST_LATENCY_EVENT
    config = backtest_config(
        "S", seed=seed, fill_policy=policy, simulator=simulator, compile_analytics=False
    )
    constraints = replace(config.pipeline.allocation_constraints, enforce_integer_quantities=whole)
    pipeline = replace(
        config.pipeline,
        instruments=registry_of(DEEP, TOP),
        allocation_constraints=constraints,
        **given,
    )
    result = BacktestEngine.run(
        replace(config, pipeline=pipeline),
        MarketDataset.of("WALKED", records),
        running_strategy_state(
            "S",
            Asks(rng, 0.5),
            subscriptions=frozenset({"depth", "quotes", "ticks", "bars"}),
        ),
        context_factory,
    )
    return result, records


@pytest.mark.parametrize("name", SETTINGS)
def test_every_execution_is_explained_by_what_was_displayed(name: str) -> None:
    seen: Counter[str] = Counter()
    for seed in range(12):
        result, records = ran(seed, name)
        seen += Judge(result, records, SETTINGS[name].get("slip", D(0))).run()
        assert any(o.status is OrderStatus.FILLED for o in result.state.oms.orders.orders())

    # Each rule was met, and often: a judge that saw nothing would pass anything.
    expected = ["taken later", "a price after the best", "reached by a display"]
    expected += ["reached by a trade", "the rest was not there", "killed", "inside a bar"]
    if name.startswith("same event"):
        expected += ["taken at once"]
    assert all(seen[each] >= 10 for each in expected), seen
