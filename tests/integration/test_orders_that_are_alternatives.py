"""Orders that are alternatives: what one fills is taken from the others (ADR-0099, V44-F61).

A bracket is the commonest order there is after the market order: a target above a position
and a stop below it, of which one trades. AlphaLab could hold both orders and not that they
were one intention. Over a bar that reached both, each filled, and the strategy that had
sold its position was short as much again; the cancel it sent from ``on_fill`` came after
the bar. A long-only book took the first and declined the second. Every release since v3.11,
which gave orders their terms, did both.

The rule within a bar is held here to one written out apart from the engine: what the bar
opened at or beyond came first, what trades at its close came last, and between two prices
it went through the worse for the strategy is taken to have come first.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    ExecutionPlan,
    MarketDataset,
    QueuedResult,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import ScheduledSplit
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.data.feed import TradeAggressor
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.execution.queue import PriceTimeQueue
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import Split
from alphalab.risk.limits import PositionLimit
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import FillEvent, Intent, IntentKind, Leg, OrderEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_a_forced_trade_is_placed as forced
from tests.integration import test_computed_auctions as computed
from tests.integration import test_orders_queue_among_recorded_ones as feeds
from tests.integration import test_orders_walk_the_displayed_book as walks
from tests.integration import test_reopening_auctions as reopening
from tests.integration import test_trading_controls as controls
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import context_factory, equity, running_strategy_state
from tests.integration.harness import quote as sized

D = Decimal
GTC = TimeInForce.GTC
SHARE, OTHER = equity("SHRE"), equity("OTHR")
DAY = 86_400.0
EXIT = "exit"


def limit(price: str | int | Decimal, one_of: str | None = EXIT) -> OrderTerms:
    return OrderTerms.limit(D(price), GTC, one_of=one_of)


def stop(price: str | int | Decimal, one_of: str | None = EXIT) -> OrderTerms:
    return OrderTerms.stop(D(price), GTC, one_of=one_of)


def bar(day: int, *shape: Any, volume: int = 100_000, record: InstrumentRecord = SHARE) -> Bar:
    opened, high, low, close = map(D, map(str, shape))
    return Bar(
        record.asset_id, day * DAY, opened, high, low, close, D(volume), None, None, TimeFrame.D1
    )


FLAT = (100, "100.5", "99.5", 100)


def quoted(at: float, mid: str | int, record: InstrumentRecord = SHARE, size: int = 1_000) -> Quote:
    half = D("0.05")
    return Quote(record.asset_id, at, D(mid) - half, D(mid) + half, D(size), D(size), "X", "USD")


class Trades(BaseStrategy):
    """Places what its plan says at each instant, and keeps what it is told."""

    def __init__(
        self,
        plan: Mapping[float, Sequence[tuple[str | int, OrderTerms]]],
        *,
        sid: str = SID,
        record: InstrumentRecord = SHARE,
        kinds: Mapping[float, IntentKind] | None = None,
    ) -> None:
        self.plan, self.sid, self.record = plan, sid, record
        self.kinds = kinds or {}
        self.fills: list[tuple[Any, ...]] = []
        self.heard: list[tuple[Any, ...]] = []
        self.working: list[tuple[Any, ...]] = []

    def _at(self, context: StrategyContext, at: float) -> Iterable[Intent]:
        shares = context.orders.for_asset(self.record.asset_id)
        self.working.append(
            (at, context.orders.net_quantity(self.record.asset_id), [s.one_of for s in shares])
        )
        kind = self.kinds.get(at, IntentKind.DELTA)
        return tuple(
            Intent(self.sid, self.record.asset_id, D(units), timestamp=at, terms=terms, kind=kind)
            for units, terms in self.plan.get(at, ())
        )

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != self.record.asset_id:
            return ()
        return self._at(context, event.bar.timestamp / DAY)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != self.record.asset_id:
            return ()
        return self._at(context, event.quote.timestamp)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        assert event.attributed_quantity is not None
        self.fills.append((event.timestamp, event.attributed_quantity, event.fill_price))
        self.heard.append((event.timestamp, "fill"))
        return ()

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.heard.append((event.timestamp, event.status, event.reason))
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [[str(x) for x in each] for each in self.fills]

    def restore_state(self, payload: Any, version: int) -> None:
        self.fills = [(float(a), D(b), D(c)) for a, b, c in payload]


def ran(
    plan: Mapping[float, Sequence[tuple[str | int, OrderTerms]]],
    data: Sequence[Any],
    *,
    kinds: Mapping[float, IntentKind] | None = None,
    **given: Any,
) -> tuple[Trades, Any]:
    """The strategy after its run, each driver having run it to one result; and that run."""

    kept: list[Trades] = []

    def make() -> Trades:
        kept.append(Trades(plan, kinds=kinds))
        return kept[-1]

    settings = {
        "subscriptions": ("bars", "quotes", "fills", "orders"),
        "timing": FillTiming.NEXT_EVENT,
        **given,
    }
    inputs = family([SHARE, OTHER], data, make, **settings)
    whole = inputs.uninterrupted()
    strategy = kept[-1]
    assert whole.run.strategy_failures == ()
    if len(whole.run.pipeline.fills):
        through_every_driver(inputs)
    return strategy, whole.run.pipeline


def held(pipeline: Any, record: InstrumentRecord = SHARE) -> Decimal:
    position = pipeline.portfolio.positions.get(record.asset_id)
    return D(0) if position is None else position.quantity


def allocated(**given: Any) -> Callable[[RunConfig], RunConfig]:
    def configure(config: RunConfig) -> RunConfig:
        return replace(config, compile_analytics=False, pipeline=replace(config.pipeline, **given))

    return configure


LONG_ONLY = allocated(allocation_constraints=AllocationConstraints(allow_shorting=False))


def ceilinged(config: RunConfig) -> RunConfig:
    """Whole fills of what is offered, and each strategy held to its own capital."""

    budget = replace(config.pipeline.budget, enforce_strategy_budgets=True)
    return replace(allocated(budget=budget)(config), fill_policy=LiquidityCappedFill(D(1)))


# --------------------------------------------------------------------------- #
# Which of them trades at a bar
# --------------------------------------------------------------------------- #

#: A long's exits, 102 and 98, and a short's, 98 and 102; the bar; and what trades.
AT_A_BAR = [
    ("reaches both", (100, 104, 96, 101), 98, 102),
    ("reaches both and closes low", (100, 104, 96, 97), 98, 102),
    ("opens above", (103, 104, 96, 101), 103, 103),
    ("opens below", (97, 104, 96, 101), 97, 97),
    ("opens at the higher", (102, 104, 96, 101), 102, 102),
    ("opens at the lower", (98, 104, 96, 101), 98, 98),
    ("reaches the higher alone", (100, 103, 99, 101), 102, 102),
    ("reaches the lower alone", (100, 101, 97, 101), 98, 98),
    ("reaches neither", (100, 101, 99, 101), None, None),
]


@pytest.mark.parametrize(("shape", "long", "short"), [each[1:] for each in AT_A_BAR],
                         ids=[each[0] for each in AT_A_BAR])  # fmt: skip
@pytest.mark.parametrize("side", ["long", "short"])
def test_one_exit_trades_at_a_bar_and_the_other_is_withdrawn(
    side: str, shape: tuple[int, ...], long: int | None, short: int | None
) -> None:
    sign = 1 if side == "long" else -1
    price = long if side == "long" else short
    exits = (limit(102), stop(98)) if side == "long" else (limit(98), stop(102))
    plan = {2.0: [(10 * sign, MARKET)], 3.0: [(-10 * sign, each) for each in exits]}
    data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, *shape)]
    strategy, pipeline = ran(plan, data)
    if price is None:
        assert len(strategy.fills) == 1 and held(pipeline) == 10 * sign
        return
    assert strategy.fills[1:] == [(4 * DAY, D(-10 * sign), D(price))]
    assert held(pipeline) == 0
    told = [each[1:] for each in strategy.heard if each[0] == 4 * DAY]
    assert told == [("fill",), ("filled", ""), ("cancelled", "An alternative to it filled.")]
    (gone,) = [o for o in pipeline.oms.orders.orders() if o.status.value == "cancelled"]
    (went,) = [o for o in pipeline.oms.orders.orders() if o.updated_at == 4 * DAY and o != gone]
    assert gone.metadata["gave_way_to"] == str(went.order_id.value)


def test_without_a_name_two_orders_are_two_orders() -> None:
    """As in every release since v3.11: nothing said that they were one intention."""

    exits = [(-10, limit(102, None)), (-10, stop(98, None))]
    data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, 100, 104, 96, 101)]
    strategy, pipeline = ran({2.0: [(10, MARKET)], 3.0: exits}, data)
    assert [each[2] for each in strategy.fills] == [100, 102, 98] and held(pipeline) == -10


@pytest.mark.parametrize(
    ("close", "price", "units"),
    # Long from 105 or short from 95: whichever the close leaves worse off, the first
    # placed when neither is.
    [(103, 95, -10), (97, 105, 10), (100, 105, 10)],
)
def test_a_breakout_either_way_is_entered_once(close: int, price: int, units: int) -> None:
    entries = [(10, stop(105, "breakout")), (-10, stop(95, "breakout"))]
    data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, 100, 106, 94, close)]
    strategy, pipeline = ran({3.0: entries}, data)
    assert strategy.fills == [(4 * DAY, D(units), D(price))] and held(pipeline) == units


def test_a_sale_at_the_close_waits_for_the_target_through_the_day() -> None:
    closing = OrderTerms.at_close(one_of=EXIT)
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, closing), (-10, limit(102))]}
    for high, price in ((103, 102), (101, 100)):
        data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, 100, high, 99, 100)]
        strategy, pipeline = ran(plan, data)
        assert strategy.fills[1:] == [(4 * DAY, D(-10), D(price))] and held(pipeline) == 0


def test_a_sale_at_the_open_comes_before_what_the_day_reaches() -> None:
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, stop(98)), (-10, OrderTerms.at_open(one_of=EXIT))]}
    data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, 100, 104, 96, 97)]
    strategy, _ = ran(plan, data)
    assert strategy.fills[1:] == [(4 * DAY, D(-10), D(100))]


@pytest.mark.parametrize(
    ("timing", "price"), [(FillTiming.NEXT_EVENT, 102), (FillTiming.NEXT_OPEN, 100)]
)
def test_a_sale_at_the_market_comes_when_its_turn_does(timing: FillTiming, price: int) -> None:
    """At the close it has what the target leaves it; at the next open it is before it."""

    plan = {
        2.0: [(10, MARKET)],
        3.0: [(-10, OrderTerms.market(GTC, one_of=EXIT)), (-10, limit(102))],
    }
    data = [bar(2, *FLAT), bar(3, *FLAT), bar(4, 100, 104, 96, 101)]
    strategy, _ = ran(plan, data, timing=timing)
    assert strategy.fills[1:] == [(4 * DAY, D(-10), D(price))]


def test_a_stop_placed_during_the_day_has_only_its_close() -> None:
    """The target was there all day. The low the stop would have met was before it, or not."""

    noon = 3.5 * DAY
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102))], noon: [(-10, stop(98))]}
    data = [bar(2, *FLAT), bar(3, *FLAT), quoted(noon, 100), bar(4, 100, 103, 96, 97)]
    strategy, _ = ran(plan, data)
    assert strategy.fills[1:] == [(4 * DAY, D(-10), D(102))]


# --------------------------------------------------------------------------- #
# Against a book kept outside the engine
# --------------------------------------------------------------------------- #


def oracle(
    data: Sequence[Bar], sign: int, ahead: int, behind: int, *, at_open: bool, share: Decimal | None
) -> tuple[list[tuple[float, Decimal, Decimal]], Decimal]:
    """A bracket kept in place all through ``data``: its fills, and the cash it leaves.

    Enter for a hundred whenever flat with nothing working, by a market order; put a
    target ``ahead`` of the entry and a stop ``behind`` it when it has filled. With
    ``share``, an order gets at most that part of a bar's volume, whole units; what a
    market order or a stop leaves is withdrawn, and a target rests on.
    """

    fills: list[tuple[float, Decimal, Decimal]] = []
    cash, position = D(0), D(0)
    entering = False
    target: Decimal | None = None
    guard: Decimal | None = None
    left = {"target": D(0), "guard": D(0)}

    def gets(wanted: Decimal, volume: Decimal) -> Decimal:
        return wanted if share is None else min(wanted, D(int(volume * share)))

    for each in data:
        got = D(0)
        if entering:
            entering = False
            price = each.open if at_open else each.close
            got = gets(D(100), each.volume)
            if got:
                fills.append((each.timestamp, sign * got, price))
                cash, position = cash - sign * got * price, sign * got
        elif position:
            reached: list[tuple[int, Decimal, str, Decimal]] = []
            for name, level in (("target", target), ("guard", guard)):
                if level is None or not left[name]:
                    continue
                up = (name == "target") == (sign > 0)
                hit = each.high >= level if up else each.low <= level
                if not hit:
                    continue
                gapped = each.open >= level if up else each.open <= level
                price = each.open if gapped else level
                worth = sign * (price - each.close)
                reached.append((0 if gapped else 1, D(0) if gapped else worth, name, price))
            for _, _, name, price in sorted(reached, key=lambda one: one[:2]):
                got = gets(left[name], each.volume)
                if not got:
                    if name == "guard":
                        left[name] = D(0)
                    continue
                fills.append((each.timestamp, -sign * got, price))
                cash, position = cash + sign * got * price, position - sign * got
                other = "guard" if name == "target" else "target"
                left[name] -= got
                left[other] = max(D(0), left[other] - got)
                if name == "guard":
                    left[name] = D(0)
        if not position:
            target = guard = None
            left = {"target": D(0), "guard": D(0)}
            entering = True
        elif target is None and guard is None:
            entry = fills[-1][2]
            target, guard = entry + sign * ahead, entry - sign * behind
            left = {"target": abs(position), "guard": abs(position)}
    return fills, cash


class Brackets(BaseStrategy):
    """The oracle's strategy, as one is written for a run."""

    def __init__(self, sign: int, ahead: int, behind: int) -> None:
        self.sign, self.ahead, self.behind = sign, ahead, behind

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if context.portfolio.quantity(SHARE.asset_id):
            return ()
        units = D(100 * self.sign)
        return (Intent(SID, SHARE.asset_id, units, timestamp=event.bar.timestamp),)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        units, entry = event.attributed_quantity, event.fill_price
        assert units is not None
        if (units > 0) != (self.sign > 0):
            return ()
        exits = (limit(entry + self.sign * self.ahead), stop(entry - self.sign * self.behind))
        return tuple(
            Intent(SID, SHARE.asset_id, -units, timestamp=event.timestamp, terms=terms)
            for terms in exits
        )


def wandering(seed: int, length: int = 60) -> list[Bar]:
    draw, last, made = random.Random(seed), 100, []
    for day in range(2, 2 + length):
        opened = last + draw.choice((-3, -1, 0, 0, 1, 3))
        close = max(20, opened + draw.randint(-4, 4))
        high = max(opened, close) + draw.randint(0, 3)
        low = min(opened, close) - draw.randint(0, 3)
        made.append(bar(day, opened, high, low, close, volume=draw.randint(0, 2_000)))
        last = close
    return made


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("sign", [1, -1], ids=["long", "short"])
@pytest.mark.parametrize("timing", [FillTiming.NEXT_EVENT, FillTiming.NEXT_OPEN], ids=str)
@pytest.mark.parametrize("share", [None, D("0.1")], ids=["whole", "a tenth of the volume"])
def test_a_bracket_trades_what_one_kept_by_hand_does(
    share: Decimal | None, timing: FillTiming, sign: int, seed: int
) -> None:
    data = wandering(seed)
    ahead, behind = 2 + seed % 3, 1 + seed % 4

    def configure(config: RunConfig) -> RunConfig:
        whole = replace(config.pipeline.allocation_constraints, enforce_integer_quantities=True)
        units = allocated(allocation_constraints=whole)(config)
        return units if share is None else replace(units, fill_policy=LiquidityCappedFill(share))

    inputs = family(
        [SHARE],
        data,
        lambda: Brackets(sign, ahead, behind),
        subscriptions=("bars", "fills"),
        timing=timing,
        configure=configure,
    )
    run = through_every_driver(inputs)
    fills, cash = oracle(
        data, sign, ahead, behind, at_open=timing is FillTiming.NEXT_OPEN, share=share
    )
    signed = [
        (f.filled_at, f.quantity if f.side.value == "buy" else -f.quantity, f.price)
        for f in run.pipeline.fills
    ]
    assert signed == fills and len(fills) > (20 if share is None else 3)
    started = inputs.config.pipeline.starting_cash
    assert run.pipeline.portfolio.cash.balance("USD") - started == cash


# --------------------------------------------------------------------------- #
# Filled in parts
# --------------------------------------------------------------------------- #


def test_what_one_fills_is_taken_from_the_other_and_no_more() -> None:
    """Thirty a quote: the target fills four of ten, and the stop is left with six."""

    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-10, stop(98))]}
    capped = allocated()
    data = [
        quoted(2.0, 100), quoted(3.0, 100), quoted(4.0, 100),
        quoted(5.0, "102.1", size=4), quoted(6.0, 100), quoted(7.0, 97),
    ]  # fmt: skip

    def configure(config: RunConfig) -> RunConfig:
        return replace(capped(config), fill_policy=LiquidityCappedFill(D(1)))

    strategy, pipeline = ran(plan, data, configure=configure)
    assert strategy.fills[1:] == [(5.0, D(-4), D(102)), (7.0, D(-6), D(97))]
    assert held(pipeline) == 0
    target, guard = pipeline.oms.orders.orders()[1:]
    assert (guard.quantity, guard.filled_quantity, guard.status.value) == (6, 6, "filled")
    assert (target.quantity, target.filled_quantity, target.status.value) == (10, 4, "cancelled")
    # What is left of each counts once in what the strategy sees working.
    assert [each[:2] for each in strategy.working if each[0] in (4.0, 6.0)] == [
        (4.0, D(-10)),
        (6.0, D(-6)),
    ]


def test_one_smaller_than_the_other_leaves_it_the_rest() -> None:
    """Half off at a target, and the stop goes on behind what is left."""

    plan = {2.0: [(10, MARKET)], 3.0: [(-5, limit(102)), (-10, stop(98))]}
    data = [quoted(at, mid) for at, mid in ((2.0, 100), (3.0, 100), (4.0, 103), (5.0, 97))]
    strategy, pipeline = ran(plan, data)
    assert [(at, units) for at, units, _ in strategy.fills] == [(3.0, 10), (4.0, -5), (5.0, -5)]
    assert held(pipeline) == 0


@pytest.mark.parametrize(
    ("short", "ways", "reached", "units"),
    [
        (3, [(10, limit(99, "in")), (8, limit(98, "in"))], "98.95", [(2, 5), (2, 5)]),
        (0, [(10, limit(99, "in")), (8, limit(98, "in"))], "98.95", [(8, 8), (7, 7)]),
        (0, [(10, stop(101, "in")), (-8, stop(99, "in"))], "101", [(8, 8), (5, 6)]),
        (-3, [(-10, limit(101, "in")), (-8, limit(102, "in"))], "101.05", [(2, 5), (2, 5)]),
        (0, [(-10, stop(99, "in")), (8, stop(101, "in"))], "99", [(8, 8), (5, 6)]),
    ],
    ids=["through nothing", "from nothing", "either way", "down through nothing", "or down"],
)
def test_what_one_made_smaller_holds_is_what_it_still_adds(
    short: int, ways: list[Any], reached: str, units: list[tuple[int, int]]
) -> None:
    """In place of the other, from where its fill has left the position, by hand.

    One of ten is bought, and eight are seven. ``units`` is what eight held and what seven
    do, at a hundred each: of the account's capital for what the order adds to its exposure,
    and of the strategy's for what it opens. Eight bought from three short open five, and so
    do seven from two. Seven sold from one long open six, and add five.
    """

    marks = [quoted(2.0, 100), quoted(3.0, 100), quoted(4.0, 100)]
    opening = {2.0: [(-short, MARKET)]} if short else {}
    for n, data in enumerate((marks, [*marks, quoted(5.0, reached, size=1)])):
        _, pipeline = ran({**opening, 3.0: ways}, data, configure=ceilinged)
        order = pipeline.oms.orders.orders()[-1]
        name, allocation = str(order.order_id.value), pipeline.allocation
        opens = allocation.strategy_capital[SID].reserved.get(name, D(0))
        assert order.quantity == 8 - n
        assert (allocation.reservations[name], opens) == tuple(100 * each for each in units[n])
        total = sum(allocation.reservations.values(), D(0))
        assert allocation.notional_allocated == total


def test_two_brackets_on_one_position_are_two_sets() -> None:
    """Scaled out: each half has a target of its own, and a stop."""

    halves = [
        (-5, limit(102, "near")), (-5, stop(98, "near")),
        (-5, limit(104, "far")), (-5, stop(99, "far")),
    ]  # fmt: skip
    data = [quoted(at, mid) for at, mid in ((2.0, 100), (3.0, 100), (4.0, "102.5"), (5.0, "98.5"))]
    strategy, pipeline = ran({2.0: [(10, MARKET)], 3.0: halves}, data)
    assert [(at, units) for at, units, _ in strategy.fills] == [(3.0, 10), (4.0, -5), (5.0, -5)]
    assert held(pipeline) == 0
    assert not [o for o in pipeline.oms.orders.orders() if o.is_open]


# --------------------------------------------------------------------------- #
# When they are placed
# --------------------------------------------------------------------------- #


def test_one_that_fills_where_it_is_placed_leaves_nothing_for_the_other() -> None:
    """Under ``SAME_EVENT`` a target below the market sells there, before the stop is an order."""

    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(99)), (-10, stop(98))]}
    data = [quoted(at, mid) for at, mid in ((2.0, 100), (3.0, 100), (4.0, 97))]
    strategy, pipeline = ran(plan, data, timing=FillTiming.SAME_EVENT)
    assert [(at, units) for at, units, _ in strategy.fills] == [(2.0, 10), (3.0, -10)]
    assert held(pipeline) == 0
    assert (3.0, "cancelled", "An alternative to it filled.") in strategy.heard


def test_what_fills_where_it_is_placed_withdraws_what_waits() -> None:
    """Out at the market, beside a target and a stop placed before."""

    plan = {
        2.0: [(10, MARKET)],
        3.0: [(-10, limit(102)), (-10, stop(98))],
        4.0: [(-10, OrderTerms.market(one_of=EXIT))],
    }
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    strategy, pipeline = ran(plan, data, timing=FillTiming.SAME_EVENT)
    assert [each[:2] for each in strategy.fills] == [(2.0, 10), (4.0, -10)]
    assert not pipeline.oms.active_orders


def test_a_batch_that_could_all_fill_at_once_fills_one() -> None:
    ways = [(10, OrderTerms.market(one_of="in")), (10, limit(105, "in")), (10, limit(90, "in"))]
    data = [quoted(2.0, 100), quoted(3.0, 100)]
    strategy, pipeline = ran({2.0: ways}, data, timing=FillTiming.SAME_EVENT)
    assert [each[1] for each in strategy.fills] == [10] and not pipeline.oms.active_orders
    # Three of each are offered: three, and three of the seven left, and four are to come.
    data = [quoted(2.0, 100, size=3), quoted(3.0, 100, size=3)]
    strategy, pipeline = ran(
        {2.0: ways}, data[:1], timing=FillTiming.SAME_EVENT, configure=ceilinged
    )
    left = [o.remaining_quantity for o in pipeline.oms.orders.orders() if o.is_open]
    assert [each[1] for each in strategy.fills] == [3, 3] and left == [4, 4]


def test_what_is_placed_after_a_fill_of_its_set_holds_what_it_now_adds() -> None:
    """Three bought of ten, and ten to sell instead are seven: from three long they open four."""

    ways = [(10, OrderTerms.market(one_of="in")), (-10, stop(98, "in"))]
    data = [quoted(2.0, 100, size=3)]
    _, pipeline = ran({2.0: ways}, data, timing=FillTiming.SAME_EVENT, configure=ceilinged)
    (order,) = [each for each in pipeline.oms.orders.orders() if each.is_open]
    name, allocation = str(order.order_id.value), pipeline.allocation
    assert order.quantity == 7 and allocation.reservations[name] == 100
    assert allocation.strategy_capital[SID].reserved[name] == 400


def test_targets_restated_at_every_quote_place_each_exit_once() -> None:
    exits = [(0, limit(102)), (0, stop(98))]
    plan = {2.0: [(10, MARKET)], 4.0: exits, 5.0: exits, 6.0: exits}
    kinds = dict.fromkeys((4.0, 5.0, 6.0), IntentKind.TARGET_QUANTITY)
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0, 6.0, 7.0)]
    strategy, pipeline = ran(plan, [*data, quoted(8.0, 103)], kinds=kinds)
    assert len(pipeline.oms.orders.orders()) == 3 and held(pipeline) == 0
    assert strategy.fills[1:] == [(8.0, D(-10), D(102))]


def test_an_alternative_may_be_added_later() -> None:
    """A target quantity too: the target that works already is no step toward the stop's."""

    for kind, units in ((IntentKind.DELTA, -10), (IntentKind.TARGET_QUANTITY, 0)):
        plan = {2.0: [(10, MARKET)], 4.0: [(units, limit(102))], 5.0: [(units, stop(98))]}
        data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0, 6.0)]
        strategy, pipeline = ran(
            plan, [*data, quoted(7.0, 97)], kinds=dict.fromkeys((4.0, 5.0), kind),
            configure=LONG_ONLY,
        )  # fmt: skip
        assert strategy.fills[1:] == [(7.0, D(-10), D(97))] and held(pipeline) == 0


# --------------------------------------------------------------------------- #
# What they count for
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", [EXIT, None], ids=["alternatives", "two orders"])
def test_a_long_only_book_takes_both_exits_of_a_bracket(name: str | None) -> None:
    """And declines the second of two orders that say nothing of each other."""

    exits = [(-10, limit(102, name)), (-10, stop(98, name))]
    data = [quoted(at, mid) for at, mid in ((2.0, 100), (3.0, 100), (4.0, 100), (5.0, 97))]
    strategy, pipeline = ran({2.0: [(10, MARKET)], 3.0: exits}, data, configure=LONG_ONLY)
    refused = [each for each in strategy.heard if each[1] == "rejected"]
    assert held(pipeline) == (10 if name is None else 0) and len(refused) == (name is None)


def test_each_set_leaves_what_the_others_do() -> None:
    """Two halves guarded, their stops asked for in one batch; and nothing left for a third."""

    halves = ("near", "far")
    plan = {
        2.0: [(10, MARKET)],
        3.0: [(-5, limit(110, name)) for name in halves],
        4.0: [(-5, stop(90, name)) for name in halves],
        5.0: [(-1, stop(91, "third"))],
    }
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0, 6.0)]
    strategy, pipeline = ran(plan, data, configure=LONG_ONLY)
    working = [order for order in pipeline.oms.orders.orders() if order.is_open]
    assert [order.metadata["one_of"] for order in working] == ["near", "far", "near", "far"]
    assert [each[0] for each in strategy.heard if each[1] == "rejected"] == [5.0]


@pytest.mark.parametrize("name", [EXIT, None], ids=["alternatives", "two orders"])
def test_a_position_at_its_limit_can_be_given_both_exits(name: str | None) -> None:
    """Counted twice, the exits of ten sold ten short, past what a limit of five allows."""

    def configure(config: RunConfig) -> RunConfig:
        limits = config.pipeline.risk_limits
        tight = PositionLimit(D(5), limits.position.max_notional)
        return allocated(risk_limits=replace(limits, position=tight))(config)

    plan = {
        2.0: [(5, MARKET)],
        3.0: [(-5, limit(102, name)), (-5, stop(98, name)), (-5, limit(103, name))],
    }
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    strategy, pipeline = ran(plan, data, configure=configure)
    working = [o for o in pipeline.oms.orders.orders() if o.is_open]
    assert len(working) == (3 if name else 2)
    assert len([each for each in strategy.heard if each[1] == "rejected"]) == 3 - len(working)


def test_what_a_strategy_reads_of_its_orders_counts_a_set_once() -> None:
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-7, stop(98)), (-2, limit(105, None))]}
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0)]
    strategy, _ = ran(plan, data)
    assert strategy.working[-1] == (4.0, D(-12), [EXIT, EXIT, None])


@pytest.mark.parametrize("name", ["way in", None], ids=["alternatives", "two orders"])
def test_two_ways_into_a_position_are_paid_for_once(name: str | None) -> None:
    """A pullback or a breakout, whichever comes: at 105 the dearer of them, and it is paid."""

    entries = [(10, limit(95, name)), (10, stop(105, name))]
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 105), (5.0, 94))]
    configure = allocated(starting_cash=D(1_060))
    strategy, pipeline = ran({2.0: entries}, data, configure=configure)
    refused = [each for each in strategy.heard if each[1] == "rejected"]
    assert len(refused) == (name is None)
    price, at = (105, 4.0) if name else (95, 5.0)
    assert strategy.fills == [(at, D(10), D(price))] and held(pipeline) == 10


@pytest.mark.parametrize("name", [EXIT, None], ids=["alternatives", "two orders"])
def test_a_short_can_be_given_both_its_covers_with_no_cash_but_its_own(name: str | None) -> None:
    """Counted twice, the second cover of ten bought ten more, which nothing pays for."""

    plan = {2.0: [(-10, MARKET)], 4.0: [(10, limit(150, name)), (10, stop(210, name))]}
    marks = ((2.0, 100), (3.0, 100), (4.0, 205), (5.0, 205), (6.0, 210))
    configure = allocated(starting_cash=D(1_010))
    strategy, pipeline = ran(plan, [quoted(at, m) for at, m in marks], configure=configure)
    refused = [each for each in strategy.heard if each[1] == "rejected"]
    assert len(refused) == (name is None)
    assert held(pipeline) == (0 if name else -10)


def test_a_margin_call_withdraws_a_set_from_its_way_and_trades_the_same() -> None:
    """Both exits of all that is held stand in the way of a sale, and either would."""

    share = forced.LEVERED

    def guarded(name: str | None) -> Any:
        plan = {2.0: [(180, MARKET)], 3.0: [(-180, limit(150, name)), (-180, stop(20, name))]}
        data = [sized(share.asset_id, at, D(price)) for at, price in forced.FALL.items()]
        return family(
            [share], data, lambda: Trades(plan, record=share),
            subscriptions=("quotes", "orders"), timing=FillTiming.SAME_EVENT,
            configure=forced.account(shorting=False),
        )  # fmt: skip

    run = through_every_driver(guarded(EXIT))
    called, sold = forced.alone(forced.AFTER)
    assert forced.traded(run, share) == [(2.0, 180), *sold] and forced.calls(run) == called
    exits = [o for o in run.pipeline.oms.orders.orders() if "one_of" in o.metadata]
    assert len(exits) == 2 and not [o for o in exits if o.is_open or "gave_way_to" in o.metadata]


def test_what_is_left_in_a_forced_trades_way_is_counted_once() -> None:
    """A hundred of a hundred and eighty, twice over: eighty-seven more fit beside neither."""

    share = forced.LEVERED
    plan = {2.0: [(180, MARKET)], 3.0: [(-90, limit(150)), (-90, stop(20))]}
    data = [sized(share.asset_id, at, D(price)) for at, price in forced.FALL.items()]
    inputs = family(
        [share], [each for each in data if each.timestamp < 10.0],
        lambda: Trades(plan, record=share), subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT, configure=forced.account(shorting=False),
    )  # fmt: skip
    run = through_every_driver(inputs)
    # Eighty-seven are sold, and ninety-three are left: room for either exit's ninety.
    assert forced.traded(run, share) == [(2.0, 180), (9.0, -87)]
    assert len([o for o in run.pipeline.oms.orders.orders() if o.is_open]) == 2


# --------------------------------------------------------------------------- #
# In a queue, and in an auction
# --------------------------------------------------------------------------- #


def queued(target: str, *data: Quote | Tick) -> Any:
    """A target and a stop at 98 behind ten bought, the target waiting its turn in a queue."""

    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(target)), (-10, stop(98))]}
    kept: list[Trades] = []

    def make() -> Trades:
        kept.append(Trades(plan))
        return kept[-1]

    inputs = family(
        [SHARE],
        [quoted(2.0, 100), quoted(3.0, 100, size=5), *data],
        make,
        subscriptions=("quotes", "fills", "orders"),
        timing=FillTiming.NEXT_EVENT,
        queue=PriceTimeQueue(),
    )
    through_every_driver(inputs)
    result = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts, queue=inputs.queue
    )
    assert isinstance(result, QueuedResult)
    return kept[-1], result


def bought_at(at: float, price: str, size: int) -> Tick:
    """A print at the offer: who it filled was there before the rest."""

    return Tick(SHARE.asset_id, at, D(price), D(size), f"P{at}", "X", "USD", TradeAggressor.BUYER)


def test_a_target_leaves_its_queue_when_the_stop_trades() -> None:
    strategy, result = queued("102", quoted(4.0, "101.9"), quoted(5.0, 97), quoted(6.0, 103))
    target = result.state.oms.orders.orders()[1]
    assert strategy.fills[1:] == [(5.0, D(-10), D(97))] and held(result.state) == 0
    assert target.status.value == "cancelled"
    assert result.queue.position_of(str(target.order_id.value)) is None


def test_what_a_queue_gives_the_target_is_taken_from_the_stop() -> None:
    """Five were offered there before it: of nine bought four are its own, and the stop has six."""

    strategy, result = queued("100.05", bought_at(4.0, "100.05", 9), quoted(5.0, 97))
    assert strategy.fills[1:] == [(4.0, D(-4), D("100.05")), (5.0, D(-6), D(97))]
    assert held(result.state) == 0


def test_of_a_set_one_crosses_in_an_auction() -> None:
    """Two bids that wait through a halt: at the reopening price the first placed is filled."""

    asset = reopening.ACME.asset_id
    bids = tuple(
        controls.buy(3.0, "10", terms=replace(reopening.limit(price), one_of="way in"))
        for price in ("105", "104")
    )
    result, _ = reopening.run({(3.0, asset): bids}, reopening.halt(), reopening.BARS_AFTER)
    assert controls.trades(result) == [(5.0, D(10), D(103))]
    first, second = result.state.oms.orders.orders()
    assert second.metadata["gave_way_to"] == str(first.order_id.value)


def test_a_computed_auction_counts_a_set_once() -> None:
    """Sixty offered and two bids for forty that are one: forty cross, and not sixty."""

    asset = computed.ACME.asset_id
    bids = tuple(
        controls.buy(3.0, "40", terms=replace(reopening.limit(price), one_of="way in"))
        for price in ("105", "104")
    )
    declared = computed.computed(computed.book(offers=(("103", "60"),)))
    result, _ = reopening.run({(3.0, asset): bids}, declared, reopening.BARS_AFTER)
    assert controls.trades(result)[0][:2] == (5.0, D(40))
    assert held(result.state, computed.ACME) == 40
    # Counted twice, eighty would have been bid for sixty.
    auction = computed.reopened(result)
    assert (auction.matched, auction.imbalance) == (D(40), D(-20))


def test_one_placed_after_a_halt_takes_its_fill_from_the_other() -> None:
    """They waited for no auction, so each has its turn as at any event; and one trades."""

    peer = controls.PEER
    bids = tuple(
        controls.buy(4.8, "10", terms=replace(reopening.limit(price), one_of="way in"))
        for price in ("105", "104")
    )
    shown = [
        quoted(1.0, 100, reopening.ACME), quoted(4.0, 100, reopening.ACME), quoted(4.8, 50, peer),
        quoted(5.0, 103, reopening.ACME), quoted(6.0, 103, reopening.ACME),
    ]  # fmt: skip
    strategy = controls.Script({(4.8, peer.asset_id): bids})
    base = controls.config(reopening.ACME, peer, controls=reopening.halt())
    result = BacktestEngine.run(
        replace(base, pipeline=replace(base.pipeline, fill_timing=FillTiming.NEXT_EVENT)),
        MarketDataset.of("AFTER", shown), running_strategy_state("S", strategy), context_factory,
    )  # fmt: skip
    assert held(result.state, reopening.ACME) == 10


WAY_IN = "way in"


def recorded(*events: str, plan: Mapping[float, Sequence[Intent]], **given: Any) -> Any:
    return feeds.run(walks.feed(*feeds.BEGINS, *events), plan, **given)


def test_what_a_recorded_order_gives_one_is_taken_from_the_other() -> None:
    """Seven are offered to the higher bid where the book's other side is empty."""

    ways = [walks.buy(10, limit(price, WAY_IN)) for price in ("99.9", "99.8")]
    ran = recorded(
        "4 add b3 bid 99.8 5", "5 cancel b1 bid 99.9 30", "6 cancel b2 bid 99.9 20",
        "7 cancel b3 bid 99.8 5", "8 add s2 ask 99.9 7", "9 execute s2 ask 99.9 7",
        "10 add s3 ask 99.8 9",
        plan={3.0: ways},
    )  # fmt: skip
    assert ran.held() == 10
    # Ahead of the lower bid there was nobody when it was placed, and is nobody still.
    assert [order.quantity for order in ran.orders] == [10, 3]


def test_one_made_smaller_keeps_its_place() -> None:
    ways = [walks.buy(10, limit(price, WAY_IN)) for price in ("99.9", "99.8")]
    ran = recorded(
        "4 execute b1 bid 99.9 30", "5 execute b2 bid 99.9 20", "6 add b4 bid 99.8 40",
        "7 add s2 ask 99.9 7", "8 cancel s2 ask 99.9 3",
        plan={3.0: ways},
    )  # fmt: skip
    assert ran.held() == 7 and [order.quantity for order in ran.orders] == [10, 3]
    assert feeds.places(ran) == [feeds.at("0"), feeds.at("0", "b4", price="99.8")]


def test_all_that_a_walk_through_the_book_fills_is_taken() -> None:
    """The stop sells four at one price and three at the next: three are left to the target."""

    exits = [walks.sell(10, limit("101")), walks.sell(10, stop("99.6"))]
    shown = [
        walks.book(1.0), walks.book(2.0),
        walks.book(3.0, bids=(("99.5", 4), ("99.4", 3))), walks.book(4.0),
    ]  # fmt: skip
    ran = walks.run(shown, {1.0: [walks.buy(10)], 2.0: exits})
    assert ran.executions == ["1 100.1 10", "3 99.5 4", "3 99.4 3"]
    target, _ = ran.orders[1:]
    assert target.quantity == 3 and target.is_open and ran.held() == 3


# --------------------------------------------------------------------------- #
# Each strategy's own
# --------------------------------------------------------------------------- #


def test_two_strategies_brackets_are_kept_apart_whatever_they_are_called() -> None:
    """One name, one target, one stop each: ten sold for A leaves B's ten guarded."""

    kept: dict[str, Trades] = {}
    exits = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-10, stop(98))]}
    plans = {"A": exits, "B": {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-10, stop(99))]}}

    def make() -> dict[str, Trades]:
        kept.update({sid: Trades(plan, sid=sid) for sid, plan in plans.items()})
        return dict(kept)

    marks = ((2.0, 100), (3.0, 100), (4.0, "98.5"), (5.0, 103))
    inputs = book(
        [SHARE],
        [quoted(at, mid) for at, mid in marks],
        make,
        capital={"A": D(50_000), "B": D(50_000)},
        subscriptions=("quotes", "fills", "orders"),
        timing=FillTiming.NEXT_EVENT,
    )
    run = through_every_driver(inputs)
    assert held(run.pipeline) == 0
    assert [each[:2] for each in kept["A"].fills] == [(3.0, 10), (5.0, -10)]
    assert [each[:2] for each in kept["B"].fills] == [(3.0, 10), (4.0, -10)]
    targets = [o for o in run.pipeline.oms.orders.orders() if o.limit_price == 102]
    assert len(targets) == 2  # each its own order, though their terms are the same


# --------------------------------------------------------------------------- #
# Amended and withdrawn
# --------------------------------------------------------------------------- #


def test_a_stop_is_raised_while_the_target_beside_it_stands() -> None:
    """The amend names the stop by its type, and the stop it becomes is of the set still."""

    plan = {
        2.0: [(10, MARKET)],
        3.0: [(-10, limit(110)), (-10, stop(98))],
        4.0: [(10, stop(101))],
    }
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 103), (5.0, 102), (6.0, 100))]
    strategy, pipeline = ran(plan, data, kinds={4.0: IntentKind.AMEND}, configure=LONG_ONLY)
    assert strategy.fills[1:] == [(6.0, D(-10), D(100))] and held(pipeline) == 0
    raised = pipeline.oms.orders.orders()[-1]
    assert raised.stop_price == 101 and raised.metadata["one_of"] == EXIT


@pytest.mark.parametrize(
    ("terms", "why"),
    [
        (OrderTerms.stop_limit(D(98), D(97), GTC), "it has 4: 0 of them STOP_LIMIT"),
        (stop(97, None), "it has 4: 2 of them STOP"),
        (stop(97, "elsewhere"), "it has 4: 0 of them STOP, GTC one of 'elsewhere'"),
    ],
    ids=["no such type", "two of the type", "no such set"],
)
def test_an_amend_that_names_no_one_order_is_refused(terms: OrderTerms, why: str) -> None:
    exits = [
        (-5, limit(110, "near")), (-5, stop(98, "near")),
        (-5, limit(120, "far")), (-5, stop(97, "far")),
    ]  # fmt: skip
    plan = {2.0: [(10, MARKET)], 3.0: exits, 4.0: [(5, terms)]}
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    strategy, _ = ran(plan, data, kinds={4.0: IntentKind.AMEND})
    (told,) = [each for each in strategy.heard if each[1] == "rejected"]
    assert why in told[2]


def test_an_amend_names_one_of_several_stops_by_its_set() -> None:
    exits = [
        (-5, limit(110, "near")), (-5, stop(98, "near")),
        (-5, limit(120, "far")), (-5, stop(97, "far")),
    ]  # fmt: skip
    plan = {2.0: [(10, MARKET)], 3.0: exits, 4.0: [(5, stop(99, "far"))]}
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 100), (5.0, "98.6"))]
    _, pipeline = ran(plan, data, kinds={4.0: IntentKind.AMEND})
    assert held(pipeline) == 5
    assert sorted(o.metadata["one_of"] for o in pipeline.oms.orders.orders() if o.is_open) == [
        "near",
        "near",
    ]


def test_an_amend_names_one_of_several_by_how_long_it_lives() -> None:
    brief = replace(limit(120, None), time_in_force=TimeInForce.GTD, expire_at=50.0)
    plan = {
        2.0: [(10, MARKET)],
        3.0: [(-5, limit(110, None)), (-5, brief)],
        4.0: [(5, replace(brief, limit_price=D(115)))],
    }
    data = [quoted(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    _, pipeline = ran(plan, data, kinds={4.0: IntentKind.AMEND})
    assert sorted(o.limit_price for o in pipeline.oms.orders.orders() if o.is_open) == [110, 115]


def test_a_cancel_withdraws_the_whole_set() -> None:
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-10, stop(98))], 4.0: [(0, MARKET)]}
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 100), (5.0, 97))]
    _, pipeline = ran(plan, data, kinds={4.0: IntentKind.CANCEL})
    assert held(pipeline) == 10 and not [o for o in pipeline.oms.orders.orders() if o.is_open]


def test_one_ending_unfilled_leaves_the_others() -> None:
    """Only a fill is taken from them: a target good for a day leaves the stop at its close."""

    brief = replace(limit(102), time_in_force=TimeInForce.GTD, expire_at=4.5)
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, brief), (-10, stop(98))]}
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 100), (5.0, 103), (6.0, 97))]
    strategy, pipeline = ran(plan, data)
    assert strategy.fills[1:] == [(6.0, D(-10), D(97))] and held(pipeline) == 0


def test_a_split_withdraws_them_all() -> None:
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(120)), (-10, stop(40))]}
    data = [*(quoted(at, 100) for at in (2.0, 3.0, 4.0)), quoted(5.0, 50)]
    schedule = RunSchedule.of(splits=[ScheduledSplit(Split(SHARE.asset_id, D(2)), 4.5)])
    strategy, pipeline = ran(plan, data, schedule=schedule)
    assert held(pipeline) == 20 and not [o for o in pipeline.oms.orders.orders() if o.is_open]
    assert [each[1:] for each in strategy.heard if each[0] == 5.0] == [
        ("cancelled", "Its instrument was split.")
    ] * 2


# --------------------------------------------------------------------------- #
# Where they cannot be kept
# --------------------------------------------------------------------------- #


def test_an_execution_plan_refuses_one_and_says_so() -> None:
    plan = {2.0: [(10, limit(101))]}
    strategy, pipeline = ran(
        plan, [quoted(at, 100) for at in (2.0, 3.0, 4.0)],
        execution=ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D(1))),
    )  # fmt: skip
    assert pipeline.oms.orders.orders() == ()
    assert "an alternative gives way whole" in strategy.heard[0][2]


def test_a_package_refuses_to_be_one() -> None:
    class Packs(Trades):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            if event.quote.timestamp != 3.0 or event.quote.asset_id != SHARE.asset_id:
                return ()
            legs = (Leg(SHARE.asset_id, D(1)), Leg(OTHER.asset_id, D(-1)))
            terms = OrderTerms.market(one_of=EXIT)
            return (
                Intent(
                    SID,
                    "PAIR",
                    D(5),
                    timestamp=3.0,
                    kind=IntentKind.PACKAGE,
                    legs=legs,
                    terms=terms,
                ),
            )

    kept: list[Packs] = []

    def make() -> Packs:
        kept.append(Packs({}))
        return kept[-1]

    data = [quoted(at, 100, record) for at in (2.0, 3.0) for record in (OTHER, SHARE)]
    family(
        [SHARE, OTHER], data, make, subscriptions=("quotes", "orders"),
        timing=FillTiming.NEXT_EVENT,
    ).uninterrupted()  # fmt: skip
    assert "alternatives to nothing" in kept[-1].heard[0][2]


# --------------------------------------------------------------------------- #
# Saved
# --------------------------------------------------------------------------- #


def _paused(after: int) -> Any:
    plan = {2.0: [(10, MARKET)], 3.0: [(-10, limit(102)), (-10, stop(98))]}
    data = [quoted(at, m) for at, m in ((2.0, 100), (3.0, 100), (4.0, 100), (5.0, 97), (6.0, 100))]
    inputs = family(
        [SHARE], data, lambda: Trades(plan), subscriptions=("quotes", "fills", "orders"),
        timing=FillTiming.NEXT_EVENT, configure=allocated(),
    )  # fmt: skip
    return inputs, inputs.paused(after)


@pytest.mark.parametrize("after", range(1, 5))
def test_a_run_stopped_anywhere_goes_on_to_one_result(after: int) -> None:
    inputs, paused = _paused(after)
    text = serialize(capture_replay(paused))
    restored = replay_from_primitives(deserialize(text))
    assert serialize(restored) == text
    resumed = inputs.resumed(restored)
    assert digest_run(resumed).result_id == digest_run(inputs.uninterrupted()).result_id
    # An earlier release would leave the stop working beside the target that filled, so a
    # run is written where it cannot read it for as long as one of them works.
    version = deserialize(text)["run"]["pipeline"]["schema_version"]
    assert version == (10 if after in (2, 3) else 8)


def test_a_set_that_is_over_holds_no_later_order_to_that_version() -> None:
    """An order of nothing works after it, and an earlier release can read the run again."""

    plan = {3.0: [(10, limit(100, "in")), (10, limit(90, "in"))], 5.0: [(10, limit(90, None))]}
    data = [quoted(at, m) for at, m in ((2.0, 101), (3.0, 101), (4.0, 99), (5.0, 101), (6.0, 101))]
    inputs = family(
        [SHARE], data, lambda: Trades(plan), subscriptions=("quotes",), timing=FillTiming.NEXT_EVENT
    )
    versions = []
    for after, working in ((2, 2), (4, 1)):
        payload = deserialize(serialize(capture_replay(inputs.paused(after))))
        assert len(payload["run"]["pipeline"]["oms"]["active_orders"]) == working
        versions.append(payload["run"]["pipeline"]["schema_version"])
    assert versions == [10, 8]


@pytest.mark.parametrize(
    ("notes", "why"),
    [
        ({"one_of": ""}, "a set of alternatives has a name"),
        ({"one_of_by": None}, "a set of alternatives has a name"),
        ({"asked_quantity": "0"}, "asked_quantity cannot be '0'"),
        ({"asked_quantity": "-1"}, "asked_quantity cannot be '-1'"),
        ({"taken_there": "-1"}, "taken_there cannot be '-1'"),
        ({"set_filled": "NaN"}, "set_filled"),
    ],
    ids=["no-name", "nobodys", "nothing", "less", "taken-less", "moved-nowhere"],
)
def test_a_damaged_note_is_refused_when_it_is_read(notes: dict[str, Any], why: str) -> None:
    inputs, paused = _paused(3)
    payload = deserialize(serialize(capture_replay(paused)))
    (order, *_) = [
        o for o in payload["run"]["pipeline"]["oms"]["orders"] if "one_of" in o["metadata"]
    ]
    order["metadata"].update(notes)
    if notes.get("one_of_by", 0) is None:
        del order["metadata"]["one_of_by"]
    with pytest.raises(StateDecodeError, match=why):
        inputs.resumed(replay_from_primitives(payload))


def test_a_version_that_cannot_hold_them_is_not_read_with_any() -> None:
    inputs, paused = _paused(3)
    payload = deserialize(serialize(capture_replay(paused)))
    payload["run"]["pipeline"]["schema_version"] = 8
    with pytest.raises(StateDecodeError, match="schema version 8"):
        inputs.resumed(replay_from_primitives(payload))
