"""Every fill's price is one the market traded after the order was decided (V44-F27).

An independent check of the engine's timing. Each run here is made from prices
this file draws, one trade every ten seconds in each of two shares, and is given
only what is built from them: one-, five- and fifteen-minute bars, each from the
trades of its own interval, and a quote now and then between them. The strategy
asks for orders of every kind at random events of either share, by timers, and at
the close of slices.

The run never sees the trades, so they can judge it. For each fill, the trades of
its share between the instant the order was in the market and the fill are looked
up here, by this file's own arithmetic, and the fill must be explained by them:

* a market order's price was traded in that time -- or was one the run had been
  shown, for an order that had not to wait: the last before the order, under
  ``SAME_EVENT``, and one of the order's own instant, under ``NEXT_EVENT``;
* a limit order's limit was reached in that time, and it paid its limit or a
  better price that was traded;
* a stop's was reached in that time, and it paid the stop or a price traded.

An engine that fills an order from the part of a bar before it was placed fails
this for prices of any shape, without the test knowing how the engine works.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    BacktestResult,
    ExecutionPlan,
    MarketDataset,
    RunSchedule,
)
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import OrderType
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.latency import DeterministicLatency
from alphalab.execution.policy import FillTiming, LatencyPricing
from alphalab.execution.queue import PriceTimeQueue
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.oms.order import Order
from alphalab.oms.status import Side
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
    sized_quote,
)

D = Decimal
A, B = equity("AAA"), equity("BBB")
ASSETS = (A.asset_id, B.asset_id)
T0 = 1_767_657_600.0
STEP = 10.0  # seconds between trades
HOUR = 3_600.0
FRAMES = (TimeFrame.M1, TimeFrame.M5, TimeFrame.M15)
KINDS = (OrderType.MARKET, OrderType.LIMIT, OrderType.STOP, OrderType.STOP_LIMIT)


@dataclass(frozen=True)
class Tape:
    """One share's trades: the price at each instant, ``STEP`` apart, and the bars made of them."""

    prices: Mapping[float, Decimal]

    def between(self, start: float, end: float) -> list[Decimal]:
        """The prices traded after ``start`` and no later than ``end``."""

        return [price for at, price in self.prices.items() if start < at <= end]

    def last(self, at: float) -> Decimal:
        """The last price traded by ``at``."""

        return self.prices[max(t for t in self.prices if t <= at)]

    def bars(self, asset_id: str, frame: TimeFrame) -> list[Bar]:
        seconds = frame.seconds
        assert seconds is not None
        made = []
        for n in range(1, int(HOUR // seconds) + 1):
            traded = self.between(T0 + (n - 1) * seconds, T0 + n * seconds)
            made.append(
                Bar(
                    asset_id,
                    T0 + n * seconds,
                    traded[0],
                    max(traded),
                    min(traded),
                    traded[-1],
                    D(1000),
                    None,
                    None,
                    frame,
                )
            )
        return made


def tape(rng: random.Random) -> Tape:
    price, prices = D(100), {T0: D(100)}
    for n in range(1, int(HOUR / STEP) + 1):
        price = max(D(80), price + D(rng.choice((-50, -20, -10, 0, 10, 20, 50))) / 100)
        prices[T0 + n * STEP] = price
    return Tape(prices)


class Asks(BaseStrategy):
    """Places what it is given for each event it hears, each in the instrument it names."""

    def __init__(self, seed: int, tapes: Mapping[str, Tape], kinds: tuple[OrderType, ...]) -> None:
        self._rng, self._tapes, self._kinds = random.Random(seed), tapes, kinds

    def _ask(self, at: float, odds: float) -> Iterable[Intent]:
        rng = self._rng
        if rng.random() > odds:
            return ()
        asset_id = rng.choice(ASSETS)
        near = self._tapes[asset_id].last(at)
        kind = rng.choice(self._kinds)
        limit = near + D(rng.randint(-120, 60)) / 100
        stop = near + D(rng.randint(5, 120)) / 100
        terms = OrderTerms(
            kind,
            limit_price=limit if kind in (OrderType.LIMIT, OrderType.STOP_LIMIT) else None,
            stop_price=stop if kind in (OrderType.STOP, OrderType.STOP_LIMIT) else None,
            time_in_force=TimeInForce.GTC,
        )
        return (Intent("S", asset_id, D(rng.randint(1, 9)), terms=terms, timestamp=at),)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.timestamp, 0.10)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.timestamp, 0.30)

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        return self._ask(event.timestamp, 0.80)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._ask(event.timestamp, 0.05)


def records(rng: random.Random, tapes: Mapping[str, Tape]) -> tuple[Bar | Quote, ...]:
    """Both shares' bars and a few quotes, in time order, those of one instant in any order."""

    made: list[Bar | Quote] = [
        sized_quote(asset_id, T0, tapes[asset_id].last(T0), D(1000)) for asset_id in ASSETS
    ]
    later: list[Bar | Quote] = []
    for asset_id, trades in tapes.items():
        for frame in FRAMES:
            later.extend(trades.bars(asset_id, frame))
        for _ in range(12):
            at = T0 + STEP * rng.randint(1, int(HOUR / STEP) - 1)
            later.append(sized_quote(asset_id, at, trades.last(at), D(1000)))
    rng.shuffle(later)
    return (*made, *sorted(later, key=lambda record: record.timestamp))


def standing(
    shown: Iterable[Bar | Quote], asset_id: str, at: float, timing: FillTiming
) -> list[Decimal]:
    """What the run had been shown of a share that an order of instant ``at`` may still meet.

    Under ``SAME_EVENT``, its last price before the order's instant and any of
    that instant. A held order meets the next event, which may be of its own
    instant: any under ``NEXT_EVENT``; under ``NEXT_OPEN`` a quote, since a bar
    that closed then is not the next to open.
    """

    mine = [r for r in shown if r.asset_id == asset_id and r.timestamp <= at]
    now = [r for r in mine if r.timestamp == at]
    if timing is FillTiming.NEXT_OPEN:
        now = [r for r in now if isinstance(r, Quote)]
    before = [r for r in mine if r.timestamp < at][-1:] if timing is FillTiming.SAME_EVENT else []
    return [r.close if isinstance(r, Bar) else r.bid for r in (*before, *now)]


def judged(
    result: BacktestResult,
    tapes: Mapping[str, Tape],
    shown: tuple[Bar | Quote, ...],
    since: Mapping[str, float],
) -> int:
    """Hold every fill to the trades of its time, and say how many there were."""

    orders = {str(order.order_id.value): order for order in result.state.oms.orders.orders()}
    timing = result.config.pipeline.fill_timing
    for report in result.state.execution.history:
        order = orders[report.order_id]
        start = since.get(report.execution_id, _in_market(order))
        traded = tapes[report.asset_id].between(start, report.timestamp)
        seen = [*standing(shown, report.asset_id, start, timing), *traded]
        explained = _explains(order, report.fill_price, seen)
        assert explained, (order.terms, start - T0, report.timestamp - T0, report.fill_price, seen)
    return len(result.state.execution.history)


def _in_market(order: Order) -> float:
    return max(order.created_at, float(order.metadata.get("latency_ready_at", order.created_at)))


def _explains(order: Order, price: Decimal, seen: list[Decimal]) -> bool:
    buy = order.side is Side.BUY
    if order.order_type is OrderType.MARKET:
        return price in seen
    if order.order_type is OrderType.LIMIT:
        limit = order.limit_price
        assert limit is not None
        reached = min(seen) <= limit if buy else max(seen) >= limit
        within = price <= limit if buy else price >= limit
        return reached and within and (price == limit or price in seen)
    stop = order.stop_price
    assert stop is not None
    passed = max(seen) >= stop if buy else min(seen) <= stop
    if order.order_type is OrderType.STOP:
        return passed and (price == stop or price in seen)
    limit = order.limit_price
    assert limit is not None
    return passed and (price <= limit if buy else price >= limit)


def configured(timing: FillTiming, seed: int, pricing: LatencyPricing) -> Any:
    latency = DeterministicLatency(0.0, 90.0) if pricing is not LatencyPricing.STAMP else None
    base = backtest_config(
        "S",
        seed=seed,
        simulator=ExecutionSimulator()
        if latency is None
        else ExecutionSimulator(latency_model=latency),
        compile_analytics=False,
    )
    return replace(
        base,
        pipeline=replace(
            base.pipeline,
            fill_timing=timing,
            latency_pricing=pricing,
            instruments=registry_of(A, B),
        ),
    )


def simulated(
    seed: int,
    timing: FillTiming,
    pricing: LatencyPricing = LatencyPricing.STAMP,
    kinds: tuple[OrderType, ...] = KINDS,
    **driver: Any,
) -> tuple[BacktestResult, Mapping[str, Tape], tuple[Bar | Quote, ...]]:
    rng = random.Random(seed)
    tapes = {asset_id: tape(rng) for asset_id in ASSETS}
    shown = records(rng, tapes)
    timers = sorted({T0 + rng.uniform(1.0, HOUR - 1.0) for _ in range(20)})
    result = BacktestEngine.run(
        configured(timing, seed, pricing),
        MarketDataset.of(f"TAPE-{seed}", shown),
        running_strategy_state("S", Asks(seed, tapes, kinds)),
        context_factory,
        schedule=RunSchedule.of(
            timers=[TimerEvent(f"t-{n}", at, "tick", "once") for n, at in enumerate(timers)]
        ),
        **driver,
    )
    return result, tapes, shown


SEEDS = range(40)
EVERY = pytest.mark.parametrize("timing", list(FillTiming), ids=lambda t: t.value)


@EVERY
def test_every_fill_is_explained_by_the_trades_after_its_decision(timing: FillTiming) -> None:
    filled = 0
    for seed in SEEDS:
        result, tapes, shown = simulated(seed, timing)
        filled += judged(result, tapes, shown, {})
    assert filled > 100


@EVERY
def test_and_by_the_trades_after_its_latency(timing: FillTiming) -> None:
    filled = 0
    for seed in SEEDS:
        result, tapes, shown = simulated(seed, timing, LatencyPricing.POST_LATENCY_EVENT)
        filled += judged(result, tapes, shown, {})
    assert filled > 100


@EVERY
def test_and_behind_a_queue(timing: FillTiming) -> None:
    filled = 0
    for seed in SEEDS:
        result, tapes, shown = simulated(seed, timing, queue=PriceTimeQueue())
        filled += judged(result, tapes, shown, {})
    assert filled > 50


@EVERY
def test_and_by_the_trades_after_a_childs_release(timing: FillTiming) -> None:
    filled = 0
    plan = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 900.0, D("1")))
    for seed in SEEDS:
        result, tapes, shown = simulated(
            seed, timing, kinds=(OrderType.MARKET, OrderType.LIMIT), execution=plan
        )
        book = result.algorithms  # type: ignore[attr-defined]
        released = {
            child_id: progress.child.released_at
            for finished in book.finished.values()
            if finished.algorithm is not None
            for child_id, progress in finished.algorithm.children.items()
        } | {
            child_id: progress.child.released_at
            for algorithm in book.incomplete
            for child_id, progress in algorithm.children.items()
        }
        since = {fill.execution_id: released[fill.child_id] for fill in book.fills}
        filled += judged(result, tapes, shown, since)
    assert filled > 50
