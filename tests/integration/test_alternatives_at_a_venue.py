"""Orders that are alternatives, at a venue (ADR-0099).

Two orders are two orders to a venue that is told nothing more. So the session keeps the
set: when it hears that one of it has filled, it asks for that much less of the others. The
book follows what the venue then says. Either may fill before it is asked, and both fills
are booked, as what happened is. An adapter whose venue links orders itself reads the set's
name on each, and what the venue then does of its own accord is what the session would ask.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.constraints import AllocationConstraints
from alphalab.broker.lifecycle import VenueEvent
from alphalab.broker.snapshot import BrokerSnapshotDecodeError
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.oms.order import Order as OMSOrder
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.broker_routing import broker_order_id_for
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import FillEvent, Intent, IntentKind, OrderEvent
from tests.integration.harness import context_factory
from tests.integration.test_a_session_hears_its_venue import (
    SHARE,
    Street,
    Tells,
    backtested,
    by_record,
    config,
    lived,
    news,
    opened,
    saved,
    seen,
    trade,
    walk,
)

D = Decimal
GTC = TimeInForce.GTC
LONG_ONLY = AllocationConstraints(allow_shorting=False)


class Bracket(Tells):
    """Ten bought whenever it holds none, and one of two exits: it withdraws nothing itself."""

    def __init__(self, sid: str = "S", *, every: int = 6, wide: int = 2) -> None:
        super().__init__(sid)
        self.every, self.wide, self.seen, self.flat = every, D(wide), 0, True

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.seen += 1
        if not self.flat or self.seen % self.every:
            return ()
        self.flat = False
        return (self.asks(10, event.quote.timestamp),)

    def filled(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        at, entry = event.timestamp, event.fill_price
        if event.side == "sell":
            self.flat = not context.portfolio.quantity(event.instrument)
            return ()
        return (
            self.asks(-10, at, OrderTerms.limit(entry + self.wide, GTC, one_of="exit")),
            self.asks(-10, at, OrderTerms.stop(entry - self.wide, GTC, one_of="exit")),
        )

    def capture_state(self) -> Any:
        return {**super().capture_state(), "seen": self.seen, "flat": self.flat}

    def restore_state(self, payload: Any, version: int) -> None:
        super().restore_state(payload, version)
        self.seen, self.flat = payload["seen"], payload["flat"]


@pytest.mark.parametrize("seed", range(1, 5))
def test_a_bracket_of_two_alternatives_trades_at_a_venue_as_in_the_backtest(seed: int) -> None:
    """In a long-only book, restarted at every turn as well, and with no cancel of its own."""

    def make() -> Sequence[Tells]:
        return (Bracket(),)

    data = walk(seed, 70)
    run, (tested,) = backtested(make, data, LONG_ONLY)
    fills = by_record(run)
    assert sum(map(len, fills.values())) > 3
    for restarts in (False, True) if seed == 1 else (False,):
        state, (live_one,) = lived(make, data, fills, constraints=LONG_ONLY, restarts=restarts)
        assert news(live_one, state.run) == news(tested, run)
        assert state.run.pipeline.portfolio.cash == run.pipeline.portfolio.cash
        events = state.run.pipeline.strategy.events
        assert not [each for each in events if "Refused" in type(each).__name__]


class Pair(Tells):
    """Ten bought at the first quote, and whatever ``exits`` says of them at the next."""

    def __init__(
        self, *exits: tuple[int, OrderTerms], later: dict[float, Sequence[Intent]] | None = None
    ) -> None:
        super().__init__("S")
        self.exits, self.later = exits, later or {}
        self.reasons: list[tuple[str, str]] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at == 2.0:
            return (self.asks(10, at),)
        if at == 3.0:
            return tuple(self.asks(units, at, terms) for units, terms in self.exits)
        return tuple(self.later.get(at, ()))

    def told(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.reasons.append((event.status, event.reason))
        return ()


TARGET = OrderTerms.limit(D(102), GTC, one_of="exit")
STOP = OrderTerms.stop(D(98), GTC, one_of="exit")


def held(*exits: tuple[int, OrderTerms], **given: Any) -> tuple[LiveRunState, Street, Pair]:
    """A session holding ten, with its exits working at the venue."""

    strategy, venue = Pair(*(exits or ((-10, TARGET), (-10, STOP))), **given), Street()
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100")
    (entry,) = state.run.working_orders
    state, _ = seen(state, venue, 3.0, "100", [trade(entry, "E", "10", "100", 2.4)])
    assert len(state.run.working_orders) == 2 and not venue.since()
    return state, venue, strategy


def owns(state: LiveRunState) -> Decimal:
    position = state.run.pipeline.portfolio.positions.get(SHARE.asset_id)
    return D(0) if position is None else position.quantity


def sent(venue: Street, order: OMSOrder) -> list[str]:
    return [what for what, handle in venue.sent if handle == broker_order_id_for(order)]


def test_what_fills_one_withdraws_the_other_when_the_venue_says_so() -> None:
    state, venue, strategy = held()
    target, stop = state.run.working_orders
    state, _ = seen(state, venue, 4.0, "102", [trade(target, "X", "10", "102", 3.4)])
    # Asked for, and working until the venue has done it.
    assert sent(venue, stop) == ["submit", "cancel"]
    assert [o.order_id for o in state.run.working_orders] == [stop.order_id]
    state, _ = seen(state, venue, 5.0, "102", venue.since())
    assert state.run.working_orders == () and strategy.reasons[-1][0] == "cancelled"
    assert owns(state) == 0


def test_in_a_quiet_market_the_other_is_asked_for_at_once() -> None:
    state, venue, _ = held()
    target, stop = state.run.working_orders
    state, _ = LiveSession.apply_venue_events(state, [trade(target, "X", "10", "102", 3.4)])
    assert sent(venue, stop) == ["submit"]
    state, _, _ = LiveSession.deliver_order_news(state, venue, context_factory, 3.5)
    assert sent(venue, stop) == ["submit", "cancel"]


def test_a_part_filled_makes_the_other_smaller_and_each_part_once() -> None:
    """Three and then two before the venue has answered: five are left of it, and not eight."""

    state, venue, _ = held()
    target, stop = state.run.working_orders
    state, _ = seen(state, venue, 4.0, "102", [trade(target, "X", "3", "102", 3.4)])
    (made,) = venue.since()
    assert (made.kind, made.quantity) == (Kind.ORDER_REPLACED, D(7))
    target = state.run.pipeline.oms.orders.find(target.order_id)
    state, _ = seen(state, venue, 5.0, "102", [trade(target, "Y", "2", "102", 4.4)])
    (again,) = venue.since()
    assert again.quantity == 5
    state, _ = seen(state, venue, 6.0, "102", [made, again])
    assert state.run.pipeline.oms.orders.find(stop.order_id).quantity == 5
    # And two parts in one message are one request.
    target = state.run.pipeline.oms.orders.find(target.order_id)
    parts = [trade(target, f"Z{n}", "1", "102", 6.4) for n in range(2)]
    state, _ = seen(state, venue, 7.0, "102", parts)
    assert [each.quantity for each in venue.since()] == [3]


def test_when_both_fill_before_either_is_asked_for_both_are_booked() -> None:
    """The race every venue that is not told of the set allows; the strategy hears of each."""

    state, venue, strategy = held()
    target, stop = state.run.working_orders
    crossed = [trade(target, "X", "10", "102", 3.4), trade(stop, "Y", "10", "98", 3.5)]
    state, step = seen(state, venue, 4.0, "98", crossed)
    assert not [each for each in step.heard if each.is_break]
    assert owns(state) == -10
    assert len([each for each in strategy.heard if each[2] == "fill"]) == 3
    assert state.run.working_orders == () and sent(venue, stop) == ["submit"]


def test_a_venue_that_links_them_is_told_their_name_and_asked_for_nothing_more() -> None:
    """It withdraws the stop itself, and says so with the fill."""

    state, venue, strategy = held()
    target, stop = state.run.working_orders
    names = {state.broker.orders[broker_order_id_for(o)].one_of for o in (target, stop)}
    assert names == {f"S/{SHARE.asset_id}/exit"}
    done = VenueEvent(Kind.ORDER_CANCELLED, 3.4, broker_order_id_for(stop), reason="linked")
    state, _ = seen(state, venue, 4.0, "102", [trade(target, "X", "10", "102", 3.4), done])
    assert sent(venue, stop) == ["submit"] and state.run.working_orders == ()
    assert strategy.reasons[-1] == ("cancelled", "linked")


def test_a_venue_that_links_them_may_say_so_before_it_tells_of_the_fill() -> None:
    """A fill it has taken from the stop already is not taken again, and one it has not is."""

    state, venue, _ = held()
    target, stop = state.run.working_orders

    def hears(at: float, *reports: VenueEvent) -> tuple[Decimal, Decimal]:
        nonlocal state
        state, _ = seen(state, venue, at, "102", reports)
        return owns(state), state.run.pipeline.oms.orders.find(stop.order_id).quantity

    def sells(at: float, units: int) -> VenueEvent:
        order = state.run.pipeline.oms.orders.find(target.order_id)
        return trade(order, f"X{at}", str(units), "102", at)

    def links(at: float, left: int) -> VenueEvent:
        named = broker_order_id_for(stop)
        return VenueEvent(Kind.ORDER_REPLACED, at, named, quantity=D(left), price=D(0))

    # Three it has taken itself, and tells of in two parts, are not asked for.
    assert hears(4.0, links(3.4, 7)) == (D(10), D(7))
    assert hears(5.0, sells(4.4, 1)) == (D(9), D(7)) and not venue.since()
    assert hears(6.0, sells(5.4, 2)) == (D(7), D(7)) and not venue.since()
    # Two it says nothing of are, and taken in when it answers.
    assert hears(7.0, sells(6.4, 2)) == (D(5), D(7))
    assert hears(8.0, *venue.since()) == (D(5), D(5))
    # And of two more it has taken one.
    assert hears(9.0, links(8.4, 4), sells(8.5, 2)) == (D(3), D(4))
    assert [(each.kind, each.quantity) for each in venue.since()] == [(Kind.ORDER_REPLACED, D(3))]


@pytest.mark.parametrize("apart", [True, False], ids=["one at a time", "both before an answer"])
@pytest.mark.parametrize(
    ("short", "ways", "units"),
    [
        (3, ((10, OrderTerms.limit(D(99), GTC, one_of="in")),
             (8, OrderTerms.limit(D(98), GTC, one_of="in"))), [(2, 5), (2, 5), (2, 5)]),
        (0, ((10, OrderTerms.stop(D(101), GTC, one_of="in")),
             (-8, OrderTerms.stop(D(99), GTC, one_of="in"))), [(8, 8), (5, 6), (2, 4)]),
    ],
    ids=["through nothing", "either way"],
)  # fmt: skip
def test_one_made_smaller_at_a_venue_holds_what_it_still_adds(
    short: int, ways: Sequence[tuple[int, OrderTerms]], units: list[tuple[int, int]], apart: bool
) -> None:
    """As in a simulated run, and only once the venue has done it: until then it may fill whole.

    Two of the ten are bought. ``units`` is what the eight held, and the seven, and the
    six: of the account's capital for what they add, and of the strategy's for what they open.
    """

    settings = config(("S",), ExecutionRouting.EXTERNAL)
    budget = replace(settings.pipeline.budget, enforce_strategy_budgets=True)
    settings = replace(settings, pipeline=replace(settings.pipeline, budget=budget))
    opening = Intent("S", SHARE.asset_id, D(-short), timestamp=1.9)
    later: dict[float, Sequence[Intent]] = {2.5: (opening,)} if short else {}
    strategy, venue = Pair(*ways, later=later), Street()
    state = opened((strategy,), venue, settings=settings)
    if short:
        state, _ = seen(state, venue, 2.5, "100")
        (entry,) = state.run.working_orders
        state, _ = seen(state, venue, 2.6, "100", [trade(entry, "E", str(short), "100", 2.55)])
    state, _ = seen(state, venue, 3.0, "100")
    ten, eight = state.run.working_orders

    def holds() -> tuple[Decimal, Decimal]:
        allocation, name = state.run.pipeline.allocation, str(eight.order_id.value)
        return allocation.reservations[name], allocation.strategy_capital["S"].reserved[name]

    hundreds = [tuple(100 * D(each) for each in pair) for pair in units]
    assert holds() == hundreds[0]
    for n in (1, 2):
        order = state.run.pipeline.oms.orders.find(ten.order_id)
        before = holds()
        state, _ = seen(state, venue, 2.0 + 2 * n, "100", [trade(order, f"X{n}", "1", "100", 3.4)])
        assert holds() == before
        if apart or n == 2:
            state, _ = seen(state, venue, 3.0 + 2 * n, "100", venue.since())
            assert holds() == hundreds[n]
    assert abs(state.run.pipeline.oms.orders.find(eight.order_id).quantity) == 6


def test_one_withdrawn_by_its_strategy_is_not_asked_for_smaller() -> None:
    gone = Intent("S", SHARE.asset_id, D(0), timestamp=4.0, kind=IntentKind.CANCEL)
    state, venue, _ = held(later={4.0: (gone,)})
    target, stop = state.run.working_orders
    state, _ = LiveSession.disconnect(state, venue, "line dropped", 3.2)
    state, _ = seen(state, venue, 4.0, "100")
    state, _ = seen(state, venue, 5.0, "102", [trade(target, "X", "4", "102", 4.4)])
    state, _ = LiveSession.connect(state, venue, 5.5)
    state, _, _ = LiveSession.route_working_orders(state, venue, 5.6)
    assert sent(venue, stop) == ["submit", "cancel"]


def test_a_stop_raised_and_not_yet_sent_is_sent_raised_and_smaller() -> None:
    """The limit a strategy asked for goes with what a fill has taken since."""

    lower = OrderTerms.limit(D(101), GTC, one_of="exit")
    moved = Intent("S", SHARE.asset_id, D(10), timestamp=4.0, kind=IntentKind.AMEND, terms=lower)
    state, venue, _ = held(later={4.0: (moved,)})
    target, stop = state.run.working_orders
    state, _ = LiveSession.disconnect(state, venue, "line dropped", 3.2)
    state, _ = seen(state, venue, 4.0, "100")
    state, _ = seen(state, venue, 5.0, "98", [trade(stop, "X", "4", "98", 4.4)])
    state, _ = LiveSession.connect(state, venue, 5.5)
    state, _, _ = LiveSession.route_working_orders(state, venue, 5.6)
    ((quantity, price),) = [(each.quantity, each.price) for each in venue.since()]
    assert (quantity, price) == (D(6), D(101)) and sent(venue, target) == ["submit", "replace"]


def test_one_never_sent_is_made_smaller_here_and_sent_so() -> None:
    guard = Intent("S", SHARE.asset_id, D(-10), timestamp=4.0, terms=STOP)
    strategy, venue = Pair((-10, TARGET), later={4.0: (guard,)}), Street()
    state = opened((strategy,), venue)
    state, _ = seen(state, venue, 2.0, "100")
    (entry,) = state.run.working_orders
    state, _ = seen(state, venue, 3.0, "100", [trade(entry, "E", "10", "100", 2.4)])
    state, _ = seen(state, venue, 4.0, "100", route=False)
    target, stop = state.run.working_orders
    state, _ = seen(state, venue, 5.0, "102", [trade(target, "X", "4", "102", 4.4)])
    assert sent(venue, stop) == ["submit"]
    assert state.broker.orders[broker_order_id_for(stop)].quantity == 6


# --------------------------------------------------------------------------- #
# Saved
# --------------------------------------------------------------------------- #


def test_a_session_keeps_the_set_across_a_restart_and_asks_once() -> None:
    state, venue, _ = held()
    target, stop = state.run.working_orders
    state, _ = LiveSession.apply_venue_events(state, [trade(target, "X", "4", "102", 3.4)])
    payload = deserialize(serialize(capture(state)))
    assert payload["broker"]["schema_version"] == 3
    state, _ = saved(state, lambda: (Pair(),))
    state, _ = seen(state, venue, 4.0, "100")
    assert [each.quantity for each in venue.since()] == [6]
    state, _ = seen(state, venue, 5.0, "100")
    assert sent(venue, stop) == ["submit", "replace"]


def test_a_mirror_with_no_set_is_written_as_it_was() -> None:
    state, _, _ = held((-10, replace(TARGET, one_of=None)), (-10, replace(STOP, one_of=None)))
    broker = deserialize(serialize(capture(state)))["broker"]
    assert broker["schema_version"] == 2
    assert not [each for each in broker["orders"] if "one_of" in each]


def test_a_set_with_no_name_is_refused_when_it_is_read() -> None:
    state, _, _ = held()
    payload = deserialize(serialize(capture(state)))
    payload["broker"]["orders"][-1]["one_of"] = ""
    with pytest.raises(BrokerSnapshotDecodeError, match="written with a name"):
        from_primitives(payload)


# --------------------------------------------------------------------------- #
# Any venue
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("seed", range(8))
def test_a_set_never_sells_more_than_is_held_but_for_what_crossed(seed: int) -> None:
    """A venue that fills either in parts when it likes, and answers when it likes.

    What is sold beyond the ten held is what it filled before it had taken in what it had
    been asked for, and no more: an account of that is kept here, apart from the engine.
    """

    draw = random.Random(seed)
    state, venue, _ = held()
    asked: list[VenueEvent] = []
    left = {str(o.order_id.value): D(10) for o in state.run.working_orders}
    whole, sold, late = dict(left), D(0), D(0)
    for n in range(400):
        if not any(left.values()) and not asked:
            break
        at = 4.0 + n
        reports: list[VenueEvent] = []
        asked += venue.since()
        while asked and draw.random() < 0.6:
            answer = asked.pop(0)
            named = state.mapping.oms_id_for(answer.broker_order_id)
            assert named is not None
            if answer.kind is Kind.ORDER_CANCELLED:
                if left[named]:
                    reports.append(answer)
                left[named] = D(0)
            elif left[named]:
                assert answer.quantity is not None
                done = whole[named] - left[named]
                if answer.quantity > done:
                    whole[named], left[named] = answer.quantity, answer.quantity - done
                    reports.append(answer)
        for name in left:
            order = next(
                o for o in state.run.pipeline.oms.orders.orders() if str(o.order_id.value) == name
            )
            if left[name] and draw.random() < 0.15:
                units = D(draw.randint(1, int(left[name])))
                late += max(D(0), units - max(D(0), 10 - sold))
                sold, left[name] = sold + units, left[name] - units
                fill = trade(order, f"F-{n}-{name[:4]}", units, "100", at - 0.3)
                kind = Kind.ORDER_PARTIALLY_FILLED if left[name] else Kind.ORDER_FILLED
                reports.append(replace(fill, kind=kind))
        state, step = seen(state, venue, at, "100", reports)
        assert not [each for each in step.heard if each.is_break]
        assert owns(state) == 10 - sold and max(D(0), sold - 10) == late
    assert sold >= 10 and state.run.working_orders == ()
