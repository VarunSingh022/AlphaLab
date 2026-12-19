"""The book a run replays from depth records, held to the feed (v4.3, ADR-0070, WS-17).

The depth oracles. Each refusal ADR-0070 section 2 names is tried, and the
incremental replay is held, event by event, to a reference that rebuilds the
book from scratch: random L2 packets against a map of price to size, random L3
events against a map of order id to order summed by price. The streams are
seeded and built so that every refusal they reach is reached by construction --
a crossing change, a removal of an absent level, an oversized execution -- and
the reference says what each event must leave.
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from alphalab.common.persistent_map import PersistentMap
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
    RestingOrder,
    replay_depth,
    top_of_book,
)
from alphalab.market.engine import MarketEngine
from alphalab.market.events import BookUpdated, DepthReceived
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.level import OrderBookLevel
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.state import MarketState

D = Decimal
ASSET = "XYZ"
BID, ASK = BookSide.BID, BookSide.ASK


def _level(price: str, size: str | int, orders: int = 1) -> OrderBookLevel:
    return OrderBookLevel(D(price), D(size), orders)


def _snapshot(
    sequence: int, bids: list[OrderBookLevel], asks: list[OrderBookLevel], at: float = 1.0
) -> DepthSnapshot:
    return DepthSnapshot(ASSET, at, sequence, tuple(bids), tuple(asks), "XNAS", "USD")


def _update(sequence: int, *changes: LevelChange, at: float = 2.0) -> DepthUpdate:
    return DepthUpdate(ASSET, at, sequence, changes, "XNAS", "USD")


def _order(
    sequence: int,
    action: DepthAction,
    order_id: str,
    side: BookSide,
    price: str,
    size: str | int | Decimal,
) -> DepthOrderEvent:
    return DepthOrderEvent(
        ASSET, float(sequence), sequence, action, order_id, side, D(price), D(size), "XNAS", "USD"
    )


def _book() -> OrderBookSnapshot:
    book, _ = replay_depth(
        None,
        None,
        _snapshot(1, [_level("99.9", 50, 3), _level("99.8", 70, 4)], [_level("100.1", 40, 2)]),
    )
    return book


# --- L2 snapshots -------------------------------------------------------------------


def test_a_snapshot_is_the_book() -> None:
    book = _book()

    assert book.sequence == 1 and book.timestamp == 1.0
    assert [(level.price, level.size, level.orders) for level in book.bids] == [
        (D("99.9"), D(50), 3),
        (D("99.8"), D(70), 4),
    ]
    assert [level.price for level in book.asks] == [D("100.1")]


@pytest.mark.parametrize(
    ("bids", "asks", "reason"),
    [
        ([_level("99.8", 1), _level("99.9", 1)], [], "best first"),
        ([_level("99.9", 1), _level("99.9", 2)], [], "best first and distinct"),
        ([], [_level("100.2", 1), _level("100.1", 1)], "best first"),
        ([_level("99.9", 0)], [], "displays 0"),
        ([_level("99.9", -1)], [], "displays -1"),
        ([OrderBookLevel(D("NaN"), D(1), 1)], [], "not finite"),
        ([_level("99.9", 1, orders=-1)], [], "counts orders below zero"),
        ([_level("100.2", 1)], [_level("100.1", 1)], "crossed"),
    ],
    ids=[
        "bids-worst-first",
        "bids-repeated",
        "asks-worst-first",
        "empty-level",
        "negative-size",
        "nan-price",
        "negative-count",
        "crossed",
    ],
)
def test_a_snapshot_that_is_not_a_book_is_refused(
    bids: list[OrderBookLevel], asks: list[OrderBookLevel], reason: str
) -> None:
    with pytest.raises(MarketValidationError, match=reason):
        replay_depth(None, None, _snapshot(1, bids, asks))


def test_a_locked_book_is_data() -> None:
    book, _ = replay_depth(None, None, _snapshot(1, [_level("100", 1)], [_level("100", 2)]))

    quote = top_of_book(book, "XNAS", "USD")
    assert quote is not None and quote.bid == quote.ask == D(100)


# --- L2 updates ---------------------------------------------------------------------


def test_an_update_sets_inserts_and_removes_levels_best_first() -> None:
    book, orders = replay_depth(
        _book(),
        None,
        _update(
            2,
            LevelChange(BID, D("99.9"), D(45), 2),  # set
            LevelChange(BID, D("99.85"), D(5), 1),  # insert between
            LevelChange(BID, D("99.8"), D(0)),  # remove
            LevelChange(ASK, D("100.3"), D(9), 1),  # append behind
            LevelChange(ASK, D("100.0"), D(3), 1),  # insert at the top
        ),
    )

    assert orders is None
    assert [(level.price, level.size) for level in book.bids] == [
        (D("99.9"), D(45)),
        (D("99.85"), D(5)),
    ]
    assert [level.price for level in book.asks] == [D("100.0"), D("100.1"), D("100.3")]
    assert book.sequence == 2 and book.timestamp == 2.0


def test_a_packet_may_cross_between_its_changes_but_not_after_them() -> None:
    # The ask moves up before the bid does: crossed after the first change only.
    book, _ = replay_depth(
        _book(),
        None,
        _update(
            2,
            LevelChange(BID, D("100.2"), D(1)),
            LevelChange(ASK, D("100.3"), D(5)),
            LevelChange(ASK, D("100.1"), D(0)),
        ),
    )
    assert book.bids[0].price == D("100.2") and book.asks[0].price == D("100.3")

    with pytest.raises(MarketValidationError, match="crossed at sequence 2"):
        replay_depth(_book(), None, _update(2, LevelChange(BID, D("100.2"), D(1))))


def test_an_update_removing_a_level_the_book_does_not_hold_is_refused() -> None:
    for price in ("99.85", "99.0", "101"):
        with pytest.raises(MarketValidationError, match="does not hold"):
            replay_depth(_book(), None, _update(2, LevelChange(BID, D(price), D(0))))


@pytest.mark.parametrize("sequence", [1, 0, -5], ids=["repeated", "earlier", "negative"])
def test_a_sequence_at_or_before_the_books_last_is_refused(sequence: int) -> None:
    with pytest.raises(MarketValidationError, match="sequence went from 1"):
        replay_depth(_book(), None, _update(sequence, LevelChange(BID, D("99.9"), D(1))))


def test_a_change_that_is_not_a_size_is_refused() -> None:
    for change, reason in (
        (LevelChange(BID, D("99.9"), D(-1)), "never below zero"),
        (LevelChange(BID, D("Infinity"), D(1)), "not finite"),
        (LevelChange(BID, D("99.9"), D("NaN")), "finite"),
        (LevelChange(BID, D("99.9"), D(1), -2), "counts orders below zero"),
    ):
        with pytest.raises(MarketValidationError, match=reason):
            replay_depth(_book(), None, _update(2, change))


def test_a_book_starts_empty() -> None:
    book, _ = replay_depth(None, None, _update(7, LevelChange(ASK, D("10"), D(3))))

    assert book.bids == () and [level.price for level in book.asks] == [D(10)]
    assert top_of_book(book, "XNAS", "USD") is None, "one side shows no spread"


def test_an_invalid_timestamp_is_refused() -> None:
    with pytest.raises(MarketValidationError, match="invalid timestamp"):
        replay_depth(None, None, _update(1, LevelChange(ASK, D("10"), D(3)), at=float("nan")))


# --- L3 -----------------------------------------------------------------------------


def test_orders_sum_to_levels_and_count_them() -> None:
    book: OrderBookSnapshot | None = None
    orders: PersistentMap[str, RestingOrder] | None = None
    for event in (
        _order(1, DepthAction.ADD, "a", BID, "10", 5),
        _order(2, DepthAction.ADD, "b", BID, "10", 3),
        _order(3, DepthAction.ADD, "c", ASK, "11", 2),
        _order(4, DepthAction.ADD, "d", BID, "9.5", 4),
    ):
        book, orders = replay_depth(book, orders, event)
    assert book is not None and orders is not None
    assert [(level.price, level.size, level.orders) for level in book.bids] == [
        (D(10), D(8), 2),
        (D("9.5"), D(4), 1),
    ]

    book, orders = replay_depth(book, orders, _order(5, DepthAction.EXECUTE, "a", BID, "10", 2))
    assert book.bids[0].size == D(6) and book.bids[0].orders == 2
    book, orders = replay_depth(book, orders, _order(6, DepthAction.CANCEL, "a", BID, "10", 3))
    assert orders is not None and "a" not in orders
    assert book.bids[0].size == D(3) and book.bids[0].orders == 1
    book, orders = replay_depth(book, orders, _order(7, DepthAction.MODIFY, "b", BID, "10", 1))
    assert book.bids[0].size == D(1)
    book, orders = replay_depth(book, orders, _order(8, DepthAction.MODIFY, "b", BID, "10.5", 1))
    assert [level.price for level in book.bids] == [D("10.5"), D("9.5")], "moved, its level gone"
    book, orders = replay_depth(book, orders, _order(9, DepthAction.EXECUTE, "c", ASK, "11", 2))
    assert orders is not None and set(orders) == {"b", "d"}
    assert book.asks == ()


@pytest.mark.parametrize(
    ("event", "reason"),
    [
        (_order(2, DepthAction.ADD, "a", BID, "10", 1), "added already"),
        (_order(2, DepthAction.ADD, "z", BID, "10", 0), "added with no size"),
        (_order(2, DepthAction.EXECUTE, "z", BID, "10", 1), "not resting"),
        (_order(2, DepthAction.CANCEL, "a", BID, "10", 6), "has 5 resting"),
        (_order(2, DepthAction.EXECUTE, "a", BID, "10", 6), "executes 6"),
        (_order(2, DepthAction.MODIFY, "a", BID, "10", 0), "modified to no size"),
        (_order(2, DepthAction.ADD, "x", ASK, "9", 1), "crossed"),
        (_order(2, DepthAction.ADD, "y", BID, "NaN", 1), "priced at NaN"),
        (_order(2, DepthAction.ADD, "y", BID, "10", -1), "has size -1"),
    ],
    ids=[
        "re-added",
        "no-size",
        "unknown",
        "oversize-cancel",
        "oversize-execute",
        "modify-to-zero",
        "crossing-add",
        "nan-price",
        "negative-size",
    ],
)
def test_an_order_event_that_is_not_the_books_is_refused(
    event: DepthOrderEvent, reason: str
) -> None:
    book, orders = replay_depth(None, None, _order(1, DepthAction.ADD, "a", BID, "10", 5))

    with pytest.raises(MarketValidationError, match=reason):
        replay_depth(book, orders, event)


def test_a_book_is_fed_by_l2_records_or_by_l3_events_not_both() -> None:
    l3_book, orders = replay_depth(None, None, _order(1, DepthAction.ADD, "a", BID, "10", 5))
    with pytest.raises(MarketValidationError, match="built from L3 orders"):
        replay_depth(l3_book, orders, _update(2, LevelChange(BID, D(10), D(1))))
    with pytest.raises(MarketValidationError, match="built from L2 records"):
        replay_depth(_book(), None, _order(2, DepthAction.ADD, "a", BID, "10", 5))

    emptied, _ = replay_depth(
        _book(),
        None,
        _update(
            2,
            LevelChange(BID, D("99.9"), D(0)),
            LevelChange(BID, D("99.8"), D(0)),
            LevelChange(ASK, D("100.1"), D(0)),
        ),
    )
    book, orders = replay_depth(emptied, None, _order(3, DepthAction.ADD, "a", BID, "10", 5))
    assert orders is not None and book.bids[0].size == D(5), "an empty L2 book may begin an L3 feed"


def test_sizes_are_summed_exactly_whatever_the_callers_decimal_precision() -> None:
    """A strategy may shorten the decimal context; a replayed size never rounds by it."""

    from decimal import localcontext

    with localcontext() as context:
        context.prec = 3
        book, orders = replay_depth(
            None, None, _order(1, DepthAction.ADD, "a", BID, "10", "12345.67")
        )
        book, orders = replay_depth(
            book, orders, _order(2, DepthAction.ADD, "b", BID, "10", "0.01")
        )
        book, orders = replay_depth(
            book, orders, _order(3, DepthAction.EXECUTE, "a", BID, "10", "0.02")
        )
    assert book.bids[0].size == D("12345.66")
    assert orders is not None and orders["a"].size == D("12345.65")


# --- the engine's publication ---------------------------------------------------------


def test_a_two_sided_book_is_published_as_its_quote_and_a_one_sided_one_as_a_book() -> None:
    state = MarketEngine.publish_depth(
        MarketState(), _snapshot(1, [_level("99.9", 50)], [_level("100.1", 40)])
    )
    event = state.events[-1]
    assert isinstance(event, DepthReceived) and event.book is state.latest_books[ASSET]
    assert (event.quote.bid, event.quote.ask, event.quote.bid_size, event.quote.ask_size) == (
        D("99.9"),
        D("100.1"),
        D(50),
        D(40),
    )
    assert state.latest_quotes[ASSET] is event.quote
    assert (event.quote.venue, event.quote.currency) == ("XNAS", "USD")

    state = MarketEngine.publish_depth(state, _update(2, LevelChange(ASK, D("100.1"), D(0))))
    event = state.events[-1]
    assert isinstance(event, BookUpdated) and not isinstance(event, DepthReceived)
    assert state.latest_quotes[ASSET].ask == D("100.1"), "the last quote stays the latest one"
    assert len(state.history) == 2


def test_an_l3_feeds_orders_are_kept_per_asset_and_l2_keeps_none() -> None:
    state = MarketEngine.publish_depth(MarketState(), _order(1, DepthAction.ADD, "a", BID, "10", 5))
    state = MarketEngine.publish_depth(state, _order(2, DepthAction.ADD, "b", ASK, "11", 1))
    assert dict(state.depth_orders[ASSET]) == {
        "a": RestingOrder(BID, D(10), D(5)),
        "b": RestingOrder(ASK, D(11), D(1)),
    }

    other = DepthSnapshot("OTHER", 1.0, 1, (_level("5", 1),), (), "XNAS", "USD")
    state = MarketEngine.publish_depth(state, other)
    assert "OTHER" not in state.depth_orders and "OTHER" in state.latest_books


def test_a_refused_record_leaves_the_market_state_as_it_was() -> None:
    state = MarketEngine.publish_depth(MarketState(), _snapshot(1, [_level("99.9", 1)], []))

    with pytest.raises(MarketValidationError):
        MarketEngine.publish_depth(state, _update(1, LevelChange(BID, D("99.9"), D(2))))
    assert state.latest_books[ASSET].bids[0].size == D(1)


# --- the oracles: random streams against books rebuilt from scratch --------------------


def _reference_levels(
    side: dict[Decimal, tuple[Decimal, int]], bid: bool
) -> list[tuple[Decimal, Decimal, int]]:
    return [(price, size, count) for price, (size, count) in sorted(side.items(), reverse=bid)]


def _crossed(
    bids: dict[Decimal, tuple[Decimal, int]], asks: dict[Decimal, tuple[Decimal, int]]
) -> bool:
    return bool(bids) and bool(asks) and min(asks) < max(bids)


def _levels(book: OrderBookSnapshot, side: BookSide) -> list[tuple[Decimal, Decimal, int]]:
    return [
        (level.price, level.size, level.orders)
        for level in (book.bids if side is BID else book.asks)
    ]


@pytest.mark.parametrize("seed", [20261219, 7, 1913])
def test_an_l2_replay_is_the_book_rebuilt_from_scratch_after_every_packet(seed: int) -> None:
    draw = random.Random(seed)
    grid = [D(9000 + step) / D(100) for step in range(0, 2001, 5)]  # 90.00 .. 110.00
    bids: dict[Decimal, tuple[Decimal, int]] = {}
    asks: dict[Decimal, tuple[Decimal, int]] = {}
    book: OrderBookSnapshot | None = None
    sequence = 0
    refused = {"crossed": 0, "absent": 0}
    for _ in range(1500):
        sequence += draw.choice((1, 1, 1, 2, 5))
        changes = []
        trial_bids, trial_asks = dict(bids), dict(asks)
        expected_refusal: str | None = None
        for _ in range(draw.randint(1, 4)):
            side = draw.choice((BID, ASK))
            held = trial_bids if side is BID else trial_asks
            roll = draw.random()
            if roll < 0.04:
                # A removal of a level the reference does not hold: refused.
                price = draw.choice([p for p in grid if p not in held])
                changes.append(LevelChange(side, price, D(0)))
                expected_refusal = expected_refusal or "does not hold"
                continue
            if held and roll < 0.30:
                price = draw.choice(sorted(held))
                changes.append(LevelChange(side, price, D(0)))
                del held[price]
                continue
            opposite = trial_asks if side is BID else trial_bids
            if opposite and roll > 0.95:
                # Beyond the opposite best: the packet would leave the book crossed.
                best = min(opposite) if side is BID else max(opposite)
                beyond = [p for p in grid if (p > best if side is BID else p < best)]
                price = draw.choice(beyond) if beyond else draw.choice(grid)
            else:
                price = draw.choice(
                    [p for p in grid if (p < D(100) if side is BID else p > D(100))]
                )
            size, count = D(draw.randint(1, 500)), draw.randint(1, 9)
            changes.append(LevelChange(side, price, size, count))
            held[price] = (size, count)
        if expected_refusal is None and _crossed(trial_bids, trial_asks):
            expected_refusal = "crossed"
        update = DepthUpdate(ASSET, float(sequence), sequence, tuple(changes), "XNAS", "USD")
        if expected_refusal is not None:
            with pytest.raises(MarketValidationError, match=expected_refusal):
                replay_depth(book, None, update)
            refused["absent" if expected_refusal == "does not hold" else "crossed"] += 1
            continue
        book, orders = replay_depth(book, None, update)
        bids, asks = trial_bids, trial_asks
        assert orders is None
        assert _levels(book, BID) == _reference_levels(bids, True)
        assert _levels(book, ASK) == _reference_levels(asks, False)
        assert book.sequence == sequence
    assert refused["crossed"] > 20 and refused["absent"] > 20, refused


@pytest.mark.parametrize("seed", [20261219, 11, 4242])
def test_an_l3_replay_is_its_orders_summed_by_price_after_every_event(seed: int) -> None:
    draw = random.Random(seed)
    resting: dict[str, tuple[BookSide, Decimal, Decimal]] = {}
    book: OrderBookSnapshot | None = None
    orders: PersistentMap[str, RestingOrder] | None = None
    sequence, next_id = 0, 0
    refusals = 0

    def summed(side: BookSide) -> list[tuple[Decimal, Decimal, int]]:
        levels: dict[Decimal, tuple[Decimal, int]] = {}
        for held_side, price, size in resting.values():
            if held_side is side:
                total, count = levels.get(price, (D(0), 0))
                levels[price] = (total + size, count + 1)
        return _reference_levels(levels, side is BID)

    def price_for(side: BookSide) -> Decimal:
        return D(draw.randint(9500, 9995) if side is BID else draw.randint(10005, 10500)) / D(100)

    for _ in range(3000):
        sequence += 1
        roll = draw.random()
        expected: tuple[BookSide, Decimal, Decimal] | None
        if resting and roll < 0.05:
            # More than an order holds: refused, the book unchanged.
            order_id = draw.choice(sorted(resting))
            side, price, size = resting[order_id]
            action = draw.choice((DepthAction.CANCEL, DepthAction.EXECUTE))
            with pytest.raises(MarketValidationError, match="resting"):
                replay_depth(
                    book, orders, _order(sequence, action, order_id, side, str(price), size + 1)
                )
            refusals += 1
            continue
        if not resting or roll < 0.35:
            side = draw.choice((BID, ASK))
            order_id, next_id = f"o{next_id}", next_id + 1
            event = _order(
                sequence, DepthAction.ADD, order_id, side, str(price_for(side)), draw.randint(1, 50)
            )
            expected = (side, event.price, event.size)
        else:
            order_id = draw.choice(sorted(resting))
            side, price, size = resting[order_id]
            if roll < 0.55:
                new_size = D(draw.randint(1, 60))
                new_price = price_for(side) if draw.random() < 0.3 else price
                event = _order(
                    sequence, DepthAction.MODIFY, order_id, side, str(new_price), new_size
                )
                expected = (side, new_price, new_size)
            else:
                action = draw.choice((DepthAction.CANCEL, DepthAction.EXECUTE))
                taken = D(draw.randint(1, int(size)))
                event = _order(sequence, action, order_id, side, str(price), taken)
                expected = (side, price, size - taken) if taken < size else None
        book, orders = replay_depth(book, orders, event)
        if expected is None:
            del resting[order_id]
        else:
            resting[order_id] = expected
        assert orders is not None and set(orders) == set(resting)
        assert _levels(book, BID) == summed(BID)
        assert _levels(book, ASK) == summed(ASK)
    assert refusals > 50


def test_updates_replayed_are_the_snapshots_the_feed_publishes_between_them() -> None:
    """A feed that interleaves snapshots: the book replayed from updates equals each one."""

    draw = random.Random(31)
    reference: dict[BookSide, dict[Decimal, Decimal]] = {BID: {}, ASK: {}}
    book: OrderBookSnapshot | None = None
    for sequence in range(1, 801):
        if sequence % 50 == 0:
            snapshot = DepthSnapshot(
                ASSET,
                float(sequence),
                sequence,
                tuple(
                    OrderBookLevel(p, s, 0) for p, s in sorted(reference[BID].items(), reverse=True)
                ),
                tuple(OrderBookLevel(p, s, 0) for p, s in sorted(reference[ASK].items())),
                "XNAS",
                "USD",
            )
            assert book is not None
            assert (book.bids, book.asks) == (snapshot.bids, snapshot.asks)
            book, _ = replay_depth(book, None, snapshot)
            continue
        side = draw.choice((BID, ASK))
        price = D(draw.randint(9000, 9999) if side is BID else draw.randint(10001, 11000)) / D(100)
        size = D(0) if price in reference[side] and draw.random() < 0.4 else D(draw.randint(1, 99))
        if size == 0:
            del reference[side][price]
        else:
            reference[side][price] = size
        book, _ = replay_depth(
            book, None, _update(sequence, LevelChange(side, price, size), at=float(sequence))
        )
