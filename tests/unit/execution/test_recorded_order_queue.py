"""Where an order stands among a feed's recorded orders, and what meets it there (ADR-0087).

:class:`~alphalab.execution.queue.MarketByOrderQueue` alone, one event of an
order-by-order feed at a time: what moves a place, what fills an order, what does
not, and what the model refuses to say. Each test names the run's order as "the
bid": a buy resting at 99.9, among recorded bids of 30 (``a``) and 20 (``b``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import NamedTuple

import pytest

from alphalab.common.persistent_map import PersistentSet
from alphalab.core.enums import Side
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.queue import (
    FillProbability,
    HiddenLiquidity,
    MarketByOrderQueue,
    OrderChange,
    PriceTimeQueue,
    ProRataQueue,
    QueueObservation,
    QueuePosition,
    QueueReach,
    QueueTurn,
    RecordedBook,
    RecordedOrder,
    RecordedOrders,
    reads_orders,
    unplaced,
)

D = Decimal
BUY, SELL = Side.BUY, Side.SELL
LIMIT = D("99.9")
MODEL = MarketByOrderQueue()

#: The recorded orders of an instrument, by the feed's ids.
Orders = Mapping[str, RecordedOrder]


class Level(NamedTuple):
    price: Decimal
    size: Decimal


def order(side: Side, price: str, size: str) -> RecordedOrder:
    return RecordedOrder(side, D(price), D(size))


REST: Orders = {
    "a": order(BUY, "99.9", "30"),
    "b": order(BUY, "99.9", "20"),
    "low": order(BUY, "99.8", "70"),
    "s": order(SELL, "100.1", "50"),
}


def book(orders: Orders) -> RecordedBook:
    def side(which: Side) -> list[Level]:
        sizes: dict[Decimal, Decimal] = {}
        for each in orders.values():
            if each.side is which:
                sizes[each.price] = sizes.get(each.price, D(0)) + each.size
        return [Level(p, sizes[p]) for p in sorted(sizes, reverse=which is BUY)]

    return RecordedBook(side(BUY), side(SELL))


def seen(
    before: Orders | None,
    name: str,
    now: RecordedOrder | None,
    executed: str = "0",
    trading: bool = True,
) -> tuple[Orders, QueueObservation]:
    """What the feed's event on ``name`` leaves resting, and what it shows the model."""

    held = {} if before is None else before
    after = {key: each for key, each in held.items() if key != name}
    if now is not None:
        after[name] = now
    change = OrderChange(name, held.get(name), now, D(executed))
    was = None if before is None else book(before)
    return after, QueueObservation(7.0, orders=RecordedOrders(was, book(after), change, trading))


def turn(
    place: QueuePosition,
    name: str,
    now: RecordedOrder | None,
    executed: str = "0",
    *,
    before: Orders | None = REST,
    side: Side = BUY,
    trading: bool = True,
) -> QueueTurn:
    return MODEL.advance(place, side, seen(before, name, now, executed, trading)[1])


def at(ahead: str, *behind: str, unmet: bool = False, limit: str = "99.9") -> QueuePosition:
    return QueuePosition(D(limit), D(ahead), PersistentSet(behind), unmet)


NOTHING = (D(0), None)


def met(found: QueueTurn) -> tuple[Decimal | None, QueueReach | None]:
    return found.eligible, found.reach


# --- joining -------------------------------------------------------------------------


def test_an_order_joins_behind_every_order_recorded_at_its_price() -> None:
    shown = QueueObservation(7.0, orders=RecordedOrders(book(REST), book(REST)))
    assert MODEL.join(BUY, LIMIT, shown) == at("50")
    assert MODEL.join(SELL, D("100.1"), shown) == at("50", limit="100.1")
    # Better than every recorded price, or between two of them: nothing is ahead.
    assert MODEL.join(BUY, D("100.0"), shown) == at("0", limit="100.0")
    assert MODEL.join(BUY, D("99.85"), shown) == at("0", limit="99.85")


def test_an_order_with_no_place_yet_joins_behind_what_rested_before_the_event() -> None:
    fresh = unplaced(MODEL, LIMIT)
    assert fresh == QueuePosition(LIMIT, None, None, True)
    # The event's own order came after it.
    assert turn(fresh, "c", order(BUY, "99.9", "40")).position == at("50", "c")
    # What the event took from the front was ahead of it.
    assert turn(fresh, "a", None, "30").position == at("20")
    # A model that reads no orders is given an order with no place as it always was.
    assert unplaced(PriceTimeQueue(), LIMIT) == QueuePosition(LIMIT, None)


# --- what moves a place --------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "now", "executed", "ahead"),
    [
        ("a", None, "0", "20"),  # cancelled
        ("a", order(BUY, "99.9", "12"), "0", "32"),  # cancelled in part, or made smaller
        ("a", None, "30", "20"),  # executed
        ("a", order(BUY, "99.9", "25"), "5", "45"),  # executed in part
        ("a", order(BUY, "99.8", "30"), "0", "20"),  # moved to a worse price
        ("a", order(BUY, "100.0", "30"), "0", "20"),  # moved to a better one
        ("low", None, "0", "50"),  # an order at another price
        ("s", None, "0", "50"),  # one of the other side
    ],
)
def test_what_leaves_from_ahead_is_no_longer_ahead(
    name: str, now: RecordedOrder | None, executed: str, ahead: str
) -> None:
    found = turn(at("50"), name, now, executed)
    assert found.position == at(ahead)
    assert met(found) == NOTHING


def test_an_order_that_comes_to_the_price_is_behind_and_stays_there() -> None:
    place, orders = at("50"), REST
    steps: list[tuple[str, RecordedOrder | None, QueuePosition]] = [
        ("c", order(BUY, "99.9", "40"), at("50", "c")),  # added
        ("low", order(BUY, "99.9", "70"), at("50", "c", "low")),  # moved here
        ("a", order(BUY, "99.9", "31"), at("20", "c", "low", "a")),  # made larger: to the back
        ("c", order(BUY, "99.9", "90"), at("20", "c", "low", "a")),  # behind, larger or smaller
        ("c", order(BUY, "99.9", "4"), at("20", "c", "low", "a")),
        ("c", order(BUY, "99.7", "4"), at("20", "low", "a")),  # moved away
        ("low", None, at("20", "a")),  # cancelled
        ("c", order(BUY, "99.9", "4"), at("20", "a", "c")),  # back again, behind again
    ]
    for name, now, expected in steps:
        orders, shown = seen(orders, name, now)
        found = MODEL.advance(place, BUY, shown)
        place = found.position
        assert place == expected
        assert met(found) == NOTHING


def test_an_event_that_moves_nothing_gives_back_the_place_itself() -> None:
    place = at("50", "z")
    assert turn(place, "low", None).position is place


# --- what trades with it -------------------------------------------------------------


def test_an_execution_behind_an_order_at_the_front_would_have_met_it_first() -> None:
    held = {**REST, "c": order(BUY, "99.9", "40")}
    front = at("0", "c")
    found = turn(front, "c", order(BUY, "99.9", "34"), "6", before=held)
    assert met(found) == (D(6), QueueReach.TRADED)
    assert found.position == front
    # So would one at a worse price, whoever is behind the order at its own.
    assert met(turn(at("0"), "low", order(BUY, "99.8", "50"), "20")) == (D(20), QueueReach.TRADED)
    # One at a better price came before it.
    better = {**REST, "top": order(BUY, "100.0", "9")}
    assert met(turn(at("0"), "top", None, "9", before=better)) == NOTHING


def test_an_execution_behind_an_order_with_others_ahead_fills_nothing() -> None:
    held = {**REST, "c": order(BUY, "99.9", "40")}
    assert met(turn(at("20", "c"), "c", None, "40", before=held)) == NOTHING
    assert met(turn(at("20", "c"), "low", None, "70", before=held)) == NOTHING


def test_the_last_order_ahead_trading_brings_the_order_to_the_front_and_no_further() -> None:
    found = turn(at("30"), "a", None, "30")
    assert found.position == at("0")
    assert met(found) == NOTHING


@pytest.mark.parametrize(
    ("price", "size"), [("99.9", D(8)), ("99.7", D(8)), ("100.0", D(0)), ("99.91", D(0))]
)
def test_an_order_coming_to_the_other_side_within_the_limit_meets_it(
    price: str, size: Decimal
) -> None:
    alone = {"s": REST["s"], "low": order(BUY, "99.6", "70")}
    found = turn(at("0"), "s2", order(SELL, price, "8"), before=alone)
    assert met(found) == ((size, QueueReach.DISPLAYED) if size else NOTHING)


def test_an_order_is_met_once_by_each_order_that_comes() -> None:
    came = {"s2": order(SELL, "99.9", "8")}
    assert met(turn(at("0"), "s2", order(SELL, "99.9", "5"), "3", before=came)) == NOTHING
    # Made larger, or moved closer still: it was within the limit before.
    assert met(turn(at("0"), "s2", order(SELL, "99.8", "80"), before=came)) == NOTHING
    # One moved there from beyond it had not met the order.
    beyond = {"s2": order(SELL, "100.0", "8")}
    found = turn(at("0"), "s2", order(SELL, "99.9", "5"), before=beyond)
    assert met(found) == (D(5), QueueReach.DISPLAYED)


def test_an_order_locked_at_the_limit_did_not_trade_with_those_there_nor_with_this_one() -> None:
    """Recorded bids stand at 99.9, and an offer comes to 99.9: they did not trade."""

    offer = order(SELL, "99.9", "8")
    assert met(turn(at("50"), "s2", offer)) == NOTHING
    # At the front it is no different while others stand behind it there.
    held = {"c": order(BUY, "99.9", "40")}
    assert met(turn(at("0", "c"), "s2", offer, before=held)) == NOTHING
    # Priced through the limit, it would have traded with every one of them.
    through = order(SELL, "99.8", "8")
    assert met(turn(at("0", "c"), "s2", through, before=held)) == (D(8), QueueReach.DISPLAYED)


def test_a_sell_is_met_as_a_buy_is() -> None:
    place = at("0", "s2", limit="100.1")
    held = {"s2": order(SELL, "100.1", "40"), "far": order(SELL, "100.3", "9")}
    found = turn(place, "s2", order(SELL, "100.1", "25"), "15", before=held, side=SELL)
    assert met(found) == (D(15), QueueReach.TRADED)
    found = turn(place, "far", None, "9", before=held, side=SELL)
    assert met(found) == (D(9), QueueReach.TRADED)
    came = turn(at("0", limit="100.1"), "b", order(BUY, "100.2", "6"), before={}, side=SELL)
    assert met(came) == (D(6), QueueReach.DISPLAYED)
    assert met(turn(place, "b", order(BUY, "100.0", "6"), before=held, side=SELL)) == NOTHING


# --- what it has still to meet ---------------------------------------------------------


def test_a_first_turn_meets_everything_displayed_within_the_limit() -> None:
    offers = {"s": order(SELL, "99.7", "5"), "s2": order(SELL, "99.9", "9")}
    held = {**offers, "s3": order(SELL, "100.0", "11")}
    found = turn(unplaced(MODEL, LIMIT), "s4", order(SELL, "99.9", "2"), before=held)
    assert met(found) == (D(16), QueueReach.DISPLAYED)
    assert found.position == at("0")  # it has met them
    # With nothing within it, it is met by what comes, as any order is.
    found = turn(unplaced(MODEL, LIMIT), "low", None, before=REST)
    assert (found.position, met(found)) == (at("50"), NOTHING)


def test_what_traded_comes_first_and_what_is_displayed_is_still_to_be_met() -> None:
    held = {"c": order(BUY, "99.8", "40"), "s": order(SELL, "99.85", "5")}
    found = turn(unplaced(MODEL, LIMIT), "c", None, "40", before=held)
    assert met(found) == (D(40), QueueReach.TRADED)
    assert found.position == at("0", unmet=True)
    found = turn(found.position, "far", order(BUY, "99.0", "1"), before={"s": held["s"]})
    assert met(found) == (D(5), QueueReach.DISPLAYED)
    assert found.position == at("0")


def test_while_nothing_can_trade_a_place_moves_and_nothing_is_met() -> None:
    found = turn(at("30"), "a", None, "30", trading=False)
    assert (found.position, met(found)) == (at("0"), NOTHING)
    # What traded meanwhile has gone by; what came to the other side is still there.
    held = {"low": REST["low"]}
    found = turn(at("0"), "low", None, "70", before=held, trading=False)
    assert (found.position, met(found)) == (at("0"), NOTHING)
    found = turn(at("0"), "s2", order(SELL, "99.9", "8"), before=held, trading=False)
    assert (found.position, met(found)) == (at("0", unmet=True), NOTHING)
    # Another event that brings nothing, still in the halt, does not make it forget.
    held = {**held, "s2": order(SELL, "99.9", "8")}
    found = turn(found.position, "far", order(SELL, "101", "3"), before=held, trading=False)
    assert (found.position, met(found)) == (at("0", unmet=True), NOTHING)
    after = turn(found.position, "low", None, before=held)
    assert (after.position, met(after)) == (at("0"), (D(8), QueueReach.DISPLAYED))


def test_an_order_that_joins_while_nothing_can_trade_has_still_to_meet_what_is_there() -> None:
    crossed = book({"s": order(SELL, "99.8", "5")})
    shown = QueueObservation(7.0, orders=RecordedOrders(crossed, crossed, trading=False))
    assert MODEL.join(BUY, LIMIT, shown) == at("0", unmet=True)
    assert MODEL.join(BUY, D("99.7"), shown) == at("0", limit="99.7")
    trading = QueueObservation(7.0, orders=RecordedOrders(crossed, crossed))
    assert MODEL.join(BUY, LIMIT, trading) == at("0")  # it had its turn where it was placed


# --- what is not the feed's ------------------------------------------------------------


@pytest.mark.parametrize("place", [at("0", "c"), unplaced(MODEL, LIMIT)], ids=["placed", "new"])
def test_a_print_a_bar_or_a_quote_moves_nothing_and_meets_nothing(place: QueuePosition) -> None:
    rested = RecordedOrders(book(REST), book(REST))
    for shown in (
        QueueObservation(7.0, trade_price=LIMIT, trade_quantity=D(900), aggressor=SELL),
        QueueObservation(7.0, low=D("90"), high=D("110")),
        QueueObservation(7.0, bid=D("99"), bid_size=D(1), ask=D("99.5"), ask_size=D(1)),
    ):
        found = MODEL.advance(place, BUY, replace(shown, orders=rested))
        assert found.position is place
        assert met(found) == NOTHING


def test_no_place_is_claimed_without_recorded_orders() -> None:
    quoted = QueueObservation(7.0, bid=LIMIT, bid_size=D(30), ask=D("100.1"), ask_size=D(5))
    for ask in (
        lambda: MODEL.join(BUY, LIMIT, quoted),
        lambda: MODEL.advance(unplaced(MODEL, LIMIT), BUY, quoted),
        lambda: turn(unplaced(MODEL, LIMIT), "a", REST["a"], before=None),
    ):
        with pytest.raises(ExecutionValidationError, match="its place in the queue is not known"):
            ask()


def test_another_model_governs_where_there_are_no_recorded_orders() -> None:
    model = MarketByOrderQueue(otherwise=PriceTimeQueue())
    quoted = QueueObservation(7.0, bid=LIMIT, bid_size=D(30), ask=D("100.1"), ask_size=D(5))
    place = model.join(BUY, LIMIT, quoted)
    assert place == QueuePosition(LIMIT, D(30))
    hit = QueueObservation(8.0, trade_price=LIMIT, trade_quantity=D(33), aggressor=SELL)
    found = model.advance(place, BUY, hit)
    assert (found.position, met(found)) == (QueuePosition(LIMIT, D(0)), (D(3), None))


def test_an_order_from_before_the_feed_began_stays_with_the_other_model() -> None:
    """What was resting when it got there is not the feed's to say, then or later."""

    model = MarketByOrderQueue(otherwise=PriceTimeQueue())
    # At the feed's first event, whether it has a place or not.
    first, shown = seen(None, "a", REST["a"])
    found = model.advance(unplaced(model, LIMIT), BUY, shown)
    assert found.position == QueuePosition(LIMIT, None)
    held = QueuePosition(LIMIT, D(12))
    assert model.advance(held, BUY, shown).position == held
    # At a later one, though the feed has a book by then.
    _, shown = seen(first, "b", REST["b"])
    for place in (found.position, held):
        assert model.advance(place, BUY, shown).position == place
    # And at a print in the instrument, which the other model does read.
    printed = QueueObservation(
        8.0, trade_price=LIMIT, trade_quantity=D(15), aggressor=SELL, orders=shown.orders
    )
    assert model.advance(held, BUY, printed).eligible == D(3)
    # An order that gets there after the feed began has its exact place.
    exact = model.advance(unplaced(model, LIMIT), BUY, shown).position
    assert exact == at("30", "b")


def test_the_other_model_is_given_no_place_among_recorded_orders() -> None:
    """A caller's own, which gives back what it was given, is not taken for an order just there."""

    class Waits:
        """A model that keeps a place as it is, and fills nothing."""

        def join(self, side: Side, limit_price: Decimal, shown: QueueObservation) -> QueuePosition:
            return QueuePosition(limit_price, None)

        def advance(
            self, position: QueuePosition, side: Side, shown: QueueObservation
        ) -> QueueTurn:
            return QueueTurn(position, D(0))

    model = MarketByOrderQueue(otherwise=Waits())
    before = model.advance(unplaced(model, LIMIT), BUY, QueueObservation(6.0)).position
    assert before == QueuePosition(LIMIT, None)
    first, _ = seen(None, "a", REST["a"])
    assert model.advance(before, BUY, seen(first, "b", REST["b"])[1]).position == before


# --- with the other models -------------------------------------------------------------


def test_which_models_read_recorded_orders() -> None:
    assert reads_orders(MODEL)
    assert reads_orders(FillProbability(MODEL, D("0.5"), 7))
    for model in (PriceTimeQueue(), ProRataQueue(), HiddenLiquidity(PriceTimeQueue(), D("0.5"))):
        assert not reads_orders(model)
    assert not reads_orders(FillProbability(PriceTimeQueue(), D("0.5"), 7))


def test_what_cannot_be_combined_is_refused() -> None:
    with pytest.raises(ValueError, match="it would change nothing"):
        HiddenLiquidity(MODEL, D("0.5"))
    for reader in (MODEL, FillProbability(MODEL, D("0.5"), 7)):
        with pytest.raises(ValueError, match="'otherwise' governs the instruments that have none"):
            MarketByOrderQueue(otherwise=reader)


def test_a_chance_of_a_fill_is_drawn_when_recorded_orders_met_the_order() -> None:
    held = {"c": order(BUY, "99.9", "40")}
    shown = seen(held, "c", None, "40")[1]
    never, always = (FillProbability(MODEL, D(p), 7) for p in ("0", "1"))
    kept = never.advance_order("k", at("0", "c"), BUY, D(10), shown)
    assert (kept.position, kept.may_fill) == (at("0"), False)
    assert met(always.advance_order("k", at("0", "c"), BUY, D(10), shown)) == (
        D(40),
        QueueReach.TRADED,
    )
    # The market through the limit fills it whatever is drawn, as it does under any model.
    worse = seen({"low": REST["low"]}, "low", None, "70")[1]
    assert met(never.advance_order("k", at("0"), BUY, D(10), worse)) == (D(70), QueueReach.TRADED)
    offered = seen({}, "s2", order(SELL, "99.8", "8"))[1]
    found = never.advance_order("k", at("0"), BUY, D(10), offered)
    assert met(found) == (D(8), QueueReach.DISPLAYED)
    touching = seen({}, "s2", order(SELL, "99.9", "8"))[1]
    assert not never.advance_order("k", at("0"), BUY, D(10), touching).may_fill


# --- the book itself ---------------------------------------------------------------------


def test_what_a_recorded_book_holds_at_a_price_and_within_a_limit() -> None:
    held = book({**REST, "s2": order(SELL, "100.2", "7"), "s3": order(SELL, "100.4", "1")})
    assert [held.size_at(BUY, D(p)) for p in ("100", "99.9", "99.85", "99.8", "1")] == [
        D(0),
        D(50),
        D(0),
        D(70),
        D(0),
    ]
    assert [
        held.size_at(SELL, D(p)) for p in ("100", "100.1", "100.2", "100.3", "100.4", "101")
    ] == [
        D(0),
        D(50),
        D(7),
        D(0),
        D(1),
        D(0),
    ]
    assert [held.within(BUY, D(p)) for p in ("100", "100.1", "100.3", "105")] == [
        D(0),
        D(50),
        D(57),
        D(58),
    ]
    assert [held.within(SELL, D(p)) for p in ("100", "99.9", "99.85", "90")] == [
        D(0),
        D(50),
        D(50),
        D(120),
    ]
    # Locked at 99.9: what stands at the limit on both sides did not trade.
    locked = book({"a": REST["a"], "s": order(SELL, "99.9", "5")})
    assert (locked.within(BUY, LIMIT), locked.within(SELL, LIMIT)) == (D(0), D(0))
    assert (locked.within(BUY, D("99.95")), locked.within(SELL, D("99.8"))) == (D(5), D(30))
