"""Every fill and every place a recorded queue gives, against a book matched by hand (ADR-0087).

``MarketByOrderQueue`` keeps, for each of the run's orders, a quantity ahead and
the recorded orders behind. The judge here keeps neither. It holds every order of
the instrument, the run's among the recorded, in one list a price level in the
order they arrived, and reads who would have traded off the lists:

* a recorded order that traded was taken from the front: every order of the run's
  before it, at a better price or earlier in its list, would have been met first;
* an order that came to the other side would have met every order of the run's it
  crosses, best price first, unless recorded ones stood before them -- they did
  not trade with it, so it would not have reached the run's.

The feeds are drawn at random, valid as the market engine reads them: orders
added, moved, made smaller and larger, cancelled in part, and executed -- mostly
from the front of the best price, as a price-time venue does, and sometimes not,
which gives no order anything it cannot be shown to have been owed.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import Side
from alphalab.execution.policy import BookWalkFill, FillPolicy, FillTiming
from alphalab.execution.queue import MarketByOrderQueue
from alphalab.market.depth import BookSide, DepthAction, DepthOrderEvent
from alphalab.market.engine import MarketEngine
from alphalab.market.events import BookUpdated
from alphalab.market.state import MarketState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import backtest_config, context_factory, running_strategy_state

D = Decimal
SID = "5d3c7a10-6f0e-4c8b-9a51-2b7e8f9d4c31"
AID = "9b2e4f60-1c7d-4e3a-8f25-6d0a1b3c5e77"
TICK = D("0.1")
ADD, MODIFY, CANCEL, EXECUTE = (
    DepthAction.ADD,
    DepthAction.MODIFY,
    DepthAction.CANCEL,
    DepthAction.EXECUTE,
)

#: What the run does at the event of a second: a signed quantity at a limit, or a cancel.
Plan = dict[int, tuple[int, Decimal] | None]


# --- the judge ---------------------------------------------------------------------


@dataclass
class Standing:
    """One order in a level's list: a recorded one by its id, or one of the run's."""

    name: str
    size: Decimal
    own: bool = False
    placed: int = 0
    met: bool = False


@dataclass
class Judge:
    """An instrument's whole book as lists, the run's orders standing among the recorded."""

    levels: dict[tuple[Side, Decimal], list[Standing]] = field(default_factory=dict)
    where: dict[str, tuple[Side, Decimal]] = field(default_factory=dict)
    fills: list[tuple[int, str, Decimal]] = field(default_factory=list)

    def place(
        self, name: str, side: Side, limit: Decimal, size: Decimal, at: int, met: bool
    ) -> None:
        """One of the run's orders, after everything that stands at its price."""

        self.levels.setdefault((side, limit), []).append(Standing(name, size, True, at, met))

    def withdraw_all(self) -> None:
        for queue in self.levels.values():
            queue[:] = [each for each in queue if not each.own]

    def ours(self, side: Side) -> list[tuple[Decimal, Standing]]:
        """The run's orders of ``side``, best price first and in their lists' order."""

        prices = sorted((p for s, p in self.levels if s is side), reverse=side is Side.BUY)
        return [(p, each) for p in prices for each in self.levels[side, p] if each.own]

    def recorded_before(self, side: Side, price: Decimal, order: Standing) -> bool:
        queue = self.levels[side, price]
        return any(not each.own for each in queue[: queue.index(order)])

    def recorded_at(self, side: Side, price: Decimal) -> Decimal:
        queue = self.levels.get((side, price), [])
        return sum((each.size for each in queue if not each.own), D(0))

    def crosses(self, side: Side, limit: Decimal, price: Decimal) -> bool:
        """Whether an order of the other side at ``price`` would trade with one at ``limit``."""

        if price == limit:
            return self.recorded_at(side, limit) == 0
        return price < limit if side is Side.BUY else price > limit

    def displayed_to(self, side: Side, limit: Decimal) -> Decimal:
        other = Side.SELL if side is Side.BUY else Side.BUY
        prices = [p for s, p in self.levels if s is other and self.crosses(side, limit, p)]
        return sum((self.recorded_at(other, p) for p in prices), D(0))

    def see(self, event: DepthOrderEvent) -> None:
        """What ``event`` gives the run's orders, and what it leaves of the recorded ones."""

        side = Side.BUY if event.side is BookSide.BID else Side.SELL
        other = Side.SELL if side is Side.BUY else Side.BUY
        held = self.where.get(event.order_id)
        offers: dict[int, Decimal] = {}
        if event.action is EXECUTE:
            assert held is not None
            for limit, each in self.ours(side):
                if self._before(each, limit, event.order_id, held):
                    offers[id(each)] = event.size
        reached = self._crossed(other, held) if event.action is MODIFY else set()
        self._change(event, side, held)
        arrived = (
            self._crossed(other, (side, event.price)) if event.action in (ADD, MODIFY) else set()
        )
        for either in (Side.BUY, Side.SELL):
            for limit, each in self.ours(either):
                if id(each) in offers:
                    continue  # it traded first: what is displayed it has still to meet
                if not each.met:
                    offers[id(each)] = self.displayed_to(either, limit)
                    each.met = True
                elif id(each) in arrived - reached:
                    offers[id(each)] = event.size
        self._give(event.sequence, offers)

    def _before(
        self, order: Standing, limit: Decimal, name: str, held: tuple[Side, Decimal]
    ) -> bool:
        """Whether who traded with the recorded order ``name`` would have met ``order`` first."""

        side, price = held
        if self.recorded_before(side, limit, order):
            return False
        if limit != price:
            return limit > price if side is Side.BUY else limit < price
        names = [each.name for each in self.levels[held]]
        return names.index(order.name) < names.index(name)

    def _crossed(self, side: Side, held: tuple[Side, Decimal] | None) -> set[int]:
        """The run's orders of ``side`` that a recorded one, where it is ``held``, crosses."""

        if held is None or held[0] is side:
            return set()
        return {id(o) for limit, o in self.ours(side) if self.crosses(side, limit, held[1])}

    def _change(self, event: DepthOrderEvent, side: Side, held: Any) -> None:
        name, size = event.order_id, event.size
        if event.action is ADD:
            self.levels.setdefault((side, event.price), []).append(Standing(name, size))
            self.where[name] = (side, event.price)
            return
        queue = self.levels[held]
        order = next(each for each in queue if each.name == name)
        if event.action is MODIFY:
            if (side, event.price) == held and size <= order.size:
                order.size = size
                return
            queue.remove(order)
            self.levels.setdefault((side, event.price), []).append(Standing(name, size))
            self.where[name] = (side, event.price)
            return
        order.size -= size
        if order.size == 0:
            queue.remove(order)
            del self.where[name]

    def _give(self, at: int, offers: dict[int, Decimal]) -> None:
        """Each side's best price first, the earliest first, and nothing twice."""

        given: list[tuple[int, str, Decimal]] = []
        for side in (Side.BUY, Side.SELL):
            taken = D(0)
            prices = sorted((p for s, p in self.levels if s is side), reverse=side is Side.BUY)
            for price in prices:
                queue = self.levels[side, price]
                for each in [one for one in queue if one.own and id(one) in offers]:
                    quantity = min(each.size, offers[id(each)] - taken)
                    if quantity <= 0:
                        continue
                    taken += quantity
                    each.size -= quantity
                    given.append((at, each.name, quantity))
                    if each.size == 0:
                        queue.remove(each)
        self.fills.extend(sorted(given))


# --- the feed, the run, and the comparison -------------------------------------------


def _feed(rng: random.Random, events: int) -> list[DepthOrderEvent]:
    """A valid order-by-order feed of one instrument, never crossed, now and then one-sided."""

    held: dict[str, tuple[BookSide, Decimal, Decimal]] = {}
    queues: dict[tuple[BookSide, Decimal], list[str]] = {}
    out: list[DepthOrderEvent] = []

    def best(side: BookSide) -> Decimal | None:
        prices = [price for each, price, _ in held.values() if each is side]
        if not prices:
            return None
        return max(prices) if side is BookSide.BID else min(prices)

    def free(side: BookSide) -> Decimal:
        """A price near the market that crosses nothing; now and then one that locks it."""

        bid, ask = best(BookSide.BID), best(BookSide.ASK)
        away = TICK * rng.choice((0, 0, 1, 1, 2, 3, -1))
        if side is BookSide.BID:
            price = (bid if bid is not None else D("99.9")) - away
            return price if ask is None or price <= ask else ask
        price = (ask if ask is not None else D("100.1")) + away
        return price if bid is None or price >= bid else bid

    def leave(name: str) -> None:
        side, price, _ = held.pop(name)
        queues[side, price].remove(name)

    for sequence in range(1, events + 1):
        action = rng.choices((ADD, MODIFY, CANCEL, EXECUTE), (45, 10, 20, 25))[0]
        if not held or sequence <= 4:
            action = ADD
        if action is ADD:
            side = rng.choice((BookSide.BID, BookSide.ASK))
            name, price, size = f"o{sequence}", free(side), D(rng.randint(1, 40))
            held[name] = (side, price, size)
            queues.setdefault((side, price), []).append(name)
        else:
            name = rng.choice(sorted(held))
            side, price, resting = held[name]
            if action is EXECUTE and rng.random() < 0.85:
                price = best(side) or price
                name = queues[side, price][0]
                resting = held[name][2]
            if action is MODIFY:
                size = D(rng.randint(1, 40))
                if size > resting or rng.random() < 0.5:  # it goes to the back, here or elsewhere
                    leave(name)
                    price = free(side) if rng.random() < 0.7 else price
                    queues.setdefault((side, price), []).append(name)
                held[name] = (side, price, size)
            else:
                size = resting if rng.random() < 0.6 else D(rng.randint(1, int(resting)))
                if size == resting:
                    leave(name)
                else:
                    held[name] = (side, price, resting - size)
        out.append(
            DepthOrderEvent(
                AID, float(sequence), sequence, action, name, side, price, size, "XNAS", "USD"
            )
        )
    return out


class Follows(BaseStrategy):
    """Places what its plan says at the event of each second."""

    def __init__(self, plan: Plan) -> None:
        self.plan = plan

    def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.timestamp
        if int(at) not in self.plan:
            return ()
        asked = self.plan[int(at)]
        if asked is None:
            return (Intent(SID, AID, D(0), timestamp=at, kind=IntentKind.CANCEL),)
        quantity, limit = asked
        return (Intent(SID, AID, D(quantity), terms=OrderTerms.limit(limit), timestamp=at),)


@dataclass
class Drawn:
    """One random feed, and what a run does at some of its events."""

    feed: list[DepthOrderEvent]
    plan: Plan


def _drawn(seed: int, *, passive: bool, events: int = 260) -> Drawn:
    """A feed and a plan; ``passive`` keeps every order off the market as it is placed."""

    rng = random.Random(seed)
    feed = _feed(rng, events)
    market = MarketState()
    mark: Decimal | None = None
    plan: Plan = {}
    for event in feed:
        market = MarketEngine.publish_depth(market, event)
        quote = market.latest_quotes.get(AID)
        if quote is not None and quote.timestamp == event.timestamp:
            mark = (quote.bid + quote.ask) / 2
        if mark is None or rng.random() > 0.35:
            continue
        if rng.random() < 0.06:
            plan[event.sequence] = None
            continue
        sign = rng.choice((1, -1))
        near = (mark / TICK).to_integral_value(ROUND_DOWN if sign > 0 else ROUND_UP) * TICK
        limit = near - sign * TICK * rng.choice((0, 0, 1, 2) if passive else (-2, -1, 0, 0, 1))
        book = market.latest_books[AID]
        against = [level.price for level in (book.asks if sign > 0 else book.bids)[:1]]
        while passive and any(sign * limit >= sign * price for price in (mark, *against)):
            limit -= sign * TICK
        plan[event.sequence] = (sign * rng.randint(1, 60), limit)
    return Drawn(feed, plan)


def _run(drawn: Drawn, timing: FillTiming, policy: FillPolicy | None) -> Any:
    settings = backtest_config(SID, fill_policy=policy, starting_cash=D("10000000"))
    settings = replace(settings, pipeline=replace(settings.pipeline, fill_timing=timing))
    state = running_strategy_state(SID, Follows(drawn.plan), subscriptions=frozenset({"depth"}))
    dataset = MarketDataset.of("RECORDED", list(drawn.feed))
    return BacktestEngine.run(settings, dataset, state, context_factory, queue=MarketByOrderQueue())


def _judged(drawn: Drawn, timing: FillTiming) -> Judge:
    judge = Judge()
    for event in drawn.feed:
        judge.see(event)
        if event.sequence not in drawn.plan:
            continue
        asked = drawn.plan[event.sequence]
        if asked is None:
            judge.withdraw_all()
            continue
        quantity, limit = asked
        side = Side.BUY if quantity > 0 else Side.SELL
        # At its own event an order has its turn as it is placed; held to the next, it has none.
        met = timing is FillTiming.SAME_EVENT
        judge.place(f"at {event.sequence:03}", side, limit, D(abs(quantity)), event.sequence, met)
    return judge


def _compared(drawn: Drawn, timing: FillTiming, policy: FillPolicy | None = None) -> Judge:
    """The run and the judge agree on every fill, and on every place at the end."""

    result, judge = _run(drawn, timing, policy), _judged(drawn, timing)
    orders = {str(o.order_id.value): o for o in result.state.oms.orders.orders()}
    names = {key: f"at {int(order.created_at):03}" for key, order in orders.items()}
    assert len(set(names.values())) == len([p for p in drawn.plan.values() if p is not None])
    fills = [
        (int(report.timestamp), names[report.order_id], report.fill_quantity)
        for report in result.state.execution.history
    ]
    assert sorted(fills) == sorted(judge.fills)
    for report in result.state.execution.history:
        assert report.fill_price == orders[report.order_id].limit_price
        assert report.liquidity_flag == "MAKER"

    standing = {
        each.name: (side, price, each)
        for (side, price), queue in judge.levels.items()
        for each in queue
        if each.own
    }
    places = {names[key]: place for key, place in result.queue.positions.items()}
    working = {names[str(i.value)] for i in result.state.oms.active_orders}
    assert working == set(standing)
    last = f"at {drawn.feed[-1].sequence:03}"
    assert set(places) == (working if timing is FillTiming.SAME_EVENT else working - {last})
    for name, place in places.items():
        side, price, each = standing[name]
        queue = judge.levels[side, price]
        index = queue.index(each)
        assert place.ahead == sum((o.size for o in queue[:index] if not o.own), D(0))
        assert place.behind == {o.name for o in queue[index:] if not o.own}
        assert place.unmet is not each.met
    return judge


def _all_compared(
    seeds: Iterable[int], timing: FillTiming, policy: FillPolicy | None, *, passive: bool
) -> Counter[str]:
    """Every feed of ``seeds`` compared, and how often each way of being filled came up."""

    seen: Counter[str] = Counter()
    for seed in seeds:
        drawn = _drawn(seed, passive=passive)
        judge = _compared(drawn, timing, policy)
        actions = {event.sequence: event.action for event in drawn.feed}
        market, one_sided = MarketState(), set()
        for event in drawn.feed:
            market = MarketEngine.publish_depth(market, event)
            if isinstance(market.events[-1], BookUpdated):
                one_sided.add(event.sequence)
        at = Counter(second for second, _, _ in judge.fills)
        seen["fills"] += len(judge.fills)
        seen["shared"] += sum(1 for count in at.values() if count > 1)
        seen["one-sided"] += sum(1 for second, _, _ in judge.fills if second in one_sided)
        for second, _, _ in judge.fills:
            seen[actions[second].value] += 1
    return seen


@pytest.mark.parametrize("policy", [None, BookWalkFill()], ids=["one price", "walked"])
@pytest.mark.parametrize("timing", [FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT])
def test_a_resting_order_fills_when_who_traded_would_have_met_it(
    timing: FillTiming, policy: FillPolicy | None
) -> None:
    """Placed to rest: at the event it is placed at or held to the next, walked or not."""

    # In feed 2005 the last price displayed goes, and comes back, after the run took of it.
    seen = _all_compared([*range(24), 2005], timing, policy, passive=True)
    assert seen["execute"] > 1000 and seen["add"] > 10 and seen["modify"] > 5
    assert seen["shared"] > 150 and seen["one-sided"] > 30


def test_an_order_held_to_the_next_event_meets_what_is_displayed_there() -> None:
    """Priced to take or to rest, its first turn meets what the other side shows it."""

    seen = _all_compared(range(100, 112), FillTiming.NEXT_EVENT, None, passive=False)
    assert seen["execute"] > 500 and seen["add"] > 200 and seen["cancel"] > 30
    assert seen["modify"] > 30 and seen["shared"] > 100 and seen["one-sided"] > 10
