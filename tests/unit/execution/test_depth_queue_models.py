"""Queue models over depth, held to hand-worked scenarios (v4.3, ADR-0070 section 6).

The queue-model oracles WS-17 names. Every expected position and allocation is
worked by hand from the observation in the test: what was displayed at the
order's level, what printed there and on which side, and what the declared
model assumes beyond that.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from alphalab.common.instant import Instant
from alphalab.core.enums import Side
from alphalab.execution.queue import (
    FillProbability,
    HiddenLiquidity,
    PriceTimeQueue,
    ProRataQueue,
    QueueObservation,
    QueuePosition,
    QueueTurn,
    advance_order,
    fill_draw,
    join_order,
)
from alphalab.runtime.assumptions import describe

D = Decimal
BUY, SELL = Side.BUY, Side.SELL

#: A book: best bid 99.9 for 50, then 99.8 for 70 and 99.6 for 30 (99.7 empty);
#: best ask 100.1 for 40, then 100.2 for 60.
BOOK = QueueObservation(
    1.0,
    bid=D("99.9"),
    bid_size=D(50),
    ask=D("100.1"),
    ask_size=D(40),
    bid_levels=((D("99.9"), D(50)), (D("99.8"), D(70)), (D("99.6"), D(30))),
    ask_levels=((D("100.1"), D(40)), (D("100.2"), D(60))),
)


def _print(price: str, quantity: int, aggressor: Side | None, at: float = 2.0) -> QueueObservation:
    return QueueObservation(
        at, trade_price=D(price), trade_quantity=D(quantity), aggressor=aggressor
    )


# --- PriceTimeQueue reads displayed depth -------------------------------------------


@pytest.mark.parametrize(
    ("side", "limit", "ahead"),
    [
        (BUY, "100.0", D(0)),  # better than the best: nothing ahead
        (BUY, "99.9", D(50)),  # at the best: what the quote showed
        (BUY, "99.8", D(70)),  # behind it: what the book displays there
        (BUY, "99.7", D(0)),  # within the levels, none there
        (BUY, "99.5", None),  # beyond the deepest level: unknown
        (SELL, "100.2", D(60)),
        (SELL, "100.15", D(0)),
        (SELL, "100.3", None),
    ],
)
def test_an_order_joins_behind_what_the_book_displays_at_its_price(
    side: Side, limit: str, ahead: Decimal | None
) -> None:
    assert PriceTimeQueue().join(side, D(limit), BOOK) == QueuePosition(D(limit), ahead)


def test_without_depth_an_order_behind_the_best_joins_an_unknown_queue_as_before() -> None:
    quote = QueueObservation(1.0, bid=D("99.9"), bid_size=D(50), ask=D("100.1"), ask_size=D(40))

    assert PriceTimeQueue().join(BUY, D("99.8"), quote) == QueuePosition(D("99.8"), None)
    turn = PriceTimeQueue().advance(QueuePosition(D("99.8"), D(12)), BUY, quote)
    assert turn == QueueTurn(QueuePosition(D("99.8"), D(12)), D(0)), "a quote alone bounds nothing"


def test_depth_bounds_the_queue_behind_the_best_as_the_quote_bounds_it_at_the_best() -> None:
    queue = PriceTimeQueue()
    smaller = QueueObservation(
        3.0,
        bid=D("99.9"),
        bid_size=D(50),
        ask=D("100.1"),
        ask_size=D(40),
        bid_levels=((D("99.9"), D(50)), (D("99.8"), D(25))),
        ask_levels=((D("100.1"), D(40)),),
    )
    assert queue.advance(QueuePosition(D("99.8"), D(70)), BUY, smaller).position.ahead == D(25)
    assert queue.advance(QueuePosition(D("99.8"), D(10)), BUY, smaller).position.ahead == D(10), (
        "what is displayed bounds the queue ahead; it never adds to it"
    )
    gone = QueueObservation(
        4.0,
        bid=D("99.9"),
        bid_size=D(50),
        ask=D("100.1"),
        ask_size=D(40),
        bid_levels=((D("99.9"), D(50)), (D("99.7"), D(5))),
        ask_levels=((D("100.1"), D(40)),),
    )
    assert queue.advance(QueuePosition(D("99.8"), D(70)), BUY, gone).position.ahead == D(0)


# --- ProRataQueue -------------------------------------------------------------------


def test_a_print_at_the_level_is_shared_pro_rata_with_what_is_displayed_there() -> None:
    model = ProRataQueue()
    position = join_order(model, "k", BUY, D("99.8"), D(10), BOOK)
    assert position == QueuePosition(D("99.8"), D(70)), "the competition at the level"

    # 40 printed by a seller at 99.8: the order's share is 40 * 10 / (70 + 10) = 5.
    turn = advance_order(model, "k", position, BUY, D(10), _print("99.8", 40, SELL))
    assert turn == QueueTurn(QueuePosition(D("99.8"), D(70)), D(5))


def test_a_share_is_rounded_down_to_the_orders_own_precision() -> None:
    model = ProRataQueue()
    position = QueuePosition(D("99.8"), D(4))
    # 5 * 3 / (4 + 3) = 2.142857...: whole lots for an order of whole lots.
    assert advance_order(model, "k", position, BUY, D(3), _print("99.8", 5, SELL)).eligible == D(2)
    # 8 * 3 / (6 + 3) = 2.666...: down to 2, never up to 3.
    assert advance_order(
        model, "k", QueuePosition(D("99.8"), D(6)), BUY, D(3), _print("99.8", 8, SELL)
    ).eligible == D(2)
    # 5 * 3.5 / 7.5 = 2.3333...: to the tenth an order sized in tenths is.
    assert advance_order(
        model, "k", position, BUY, D("3.5"), _print("99.8", 5, SELL)
    ).eligible == D("2.3")


def test_a_pro_rata_share_never_exceeds_the_order() -> None:
    turn = advance_order(
        ProRataQueue(), "k", QueuePosition(D("99.8"), D(0)), BUY, D(10), _print("99.8", 500, SELL)
    )
    assert turn.eligible == D(10)


def test_a_print_on_the_orders_own_side_or_unsigned_allocates_nothing_unless_counted() -> None:
    position = QueuePosition(D("99.8"), D(70))
    assert advance_order(
        ProRataQueue(), "k", position, BUY, D(10), _print("99.8", 40, BUY)
    ).eligible == D(0)
    assert advance_order(
        ProRataQueue(), "k", position, BUY, D(10), _print("99.8", 40, None)
    ).eligible == D(0)
    counted = ProRataQueue(count_unsigned_trades=True)
    assert advance_order(
        counted, "k", position, BUY, D(10), _print("99.8", 40, None)
    ).eligible == D(5)


def test_through_and_touch_are_read_as_price_time_reads_them() -> None:
    model = ProRataQueue()
    position = QueuePosition(D("99.8"), D(70))
    through = QueueObservation(5.0, bid=D("99.5"), bid_size=D(1), ask=D("99.7"), ask_size=D(1))
    assert advance_order(model, "k", position, BUY, D(10), through).eligible is None
    # Touched with 30 still displayed at the level: a touch is no trade, nothing allocated.
    crowded = QueueObservation(5.0, bid=D("99.8"), bid_size=D(30), ask=D("99.8"), ask_size=D(1))
    turn = advance_order(model, "k", position, BUY, D(10), crowded)
    assert turn == QueueTurn(QueuePosition(D("99.8"), D(30)), D(0))
    # The best bid below the level: nothing displayed there now, so the order is alone.
    alone = QueueObservation(5.0, bid=D("99.5"), bid_size=D(1), ask=D("99.8"), ask_size=D(1))
    turn = advance_order(model, "k", position, BUY, D(10), alone)
    assert turn == QueueTurn(QueuePosition(D("99.8"), D(0)), None)


def test_without_the_orders_size_nothing_is_allocated_pro_rata() -> None:
    turn = ProRataQueue().advance(QueuePosition(D("99.8"), D(70)), BUY, _print("99.8", 40, SELL))
    assert turn.eligible == D(0)


# --- HiddenLiquidity ----------------------------------------------------------------


def test_hidden_liquidity_scales_what_is_displayed_on_the_orders_side() -> None:
    model = HiddenLiquidity(PriceTimeQueue(), D("0.5"))

    assert model.join(BUY, D("99.9"), BOOK) == QueuePosition(D("99.9"), D(75))  # 50 * 1.5
    assert model.join(BUY, D("99.8"), BOOK) == QueuePosition(D("99.8"), D(105))  # 70 * 1.5
    assert model.join(SELL, D("100.2"), BOOK) == QueuePosition(D("100.2"), D(90))  # 60 * 1.5
    # A print is what it was: 80 by a seller at 99.9 leaves 75 - 80 -> 5 beyond.
    turn = model.advance(QueuePosition(D("99.9"), D(75)), BUY, _print("99.9", 80, SELL))
    assert turn == QueueTurn(QueuePosition(D("99.9"), D(0)), D(5))


def test_no_hidden_liquidity_is_the_inner_model() -> None:
    model = HiddenLiquidity(PriceTimeQueue(), D(0))
    for limit in ("99.9", "99.8", "99.5"):
        assert model.join(BUY, D(limit), BOOK) == PriceTimeQueue().join(BUY, D(limit), BOOK)


def test_hidden_liquidity_around_pro_rata_shrinks_the_share() -> None:
    model = HiddenLiquidity(ProRataQueue(), D("0.25"))
    position = join_order(model, "k", BUY, D("99.8"), D(10), BOOK)
    assert position.ahead == D("87.50")  # 70 * 1.25
    # 40 * 10 / (87.5 + 10) = 4.10..., down to whole lots: 4.
    assert advance_order(model, "k", position, BUY, D(10), _print("99.8", 40, SELL)).eligible == D(
        4
    )


@pytest.mark.parametrize("ratio", [D(-1), D("NaN"), D("Infinity"), 0.5, True])
def test_a_ratio_that_is_not_a_fraction_of_liquidity_is_refused(ratio: object) -> None:
    with pytest.raises(ValueError, match="hidden-liquidity ratio"):
        HiddenLiquidity(PriceTimeQueue(), ratio)  # type: ignore[arg-type]


# --- FillProbability ----------------------------------------------------------------


AT_THE_FRONT = QueuePosition(D("99.9"), D(0))
TOUCH = QueueObservation(6.0, bid=D("99.5"), bid_size=D(1), ask=D("99.9"), ask_size=D(1))
THROUGH = QueueObservation(6.0, bid=D("99.5"), bid_size=D(1), ask=D("99.8"), ask_size=D(1))


def test_probability_one_is_the_inner_model_and_zero_never_fills_at_the_level() -> None:
    inner = PriceTimeQueue()
    certain = FillProbability(inner, D(1), seed=7)
    never = FillProbability(inner, D(0), seed=7)
    expected = inner.advance(AT_THE_FRONT, BUY, TOUCH)
    assert expected.may_fill

    assert advance_order(certain, "o1", AT_THE_FRONT, BUY, D(10), TOUCH) == expected
    assert advance_order(never, "o1", AT_THE_FRONT, BUY, D(10), TOUCH) == QueueTurn(
        expected.position, D(0)
    )


def test_a_trade_through_fills_whatever_the_probability() -> None:
    never = FillProbability(PriceTimeQueue(), D(0), seed=7)
    assert (
        advance_order(never, "o1", QueuePosition(D("99.9"), D(30)), BUY, D(10), THROUGH).eligible
        is None
    )


def test_a_draw_is_a_function_of_the_seed_the_order_and_the_instant() -> None:
    assert fill_draw(7, "o1", 6.0) == fill_draw(7, "o1", 6.0)
    assert (
        len(
            {
                fill_draw(7, "o1", 6.0),
                fill_draw(8, "o1", 6.0),
                fill_draw(7, "o2", 6.0),
                fill_draw(7, "o1", 6.5),
            }
        )
        == 4
    )
    assert D(0) <= fill_draw(7, "o1", 6.0) < D(1)
    # The instant is the moment, however it is held (ADR-0092).
    assert fill_draw(7, "o1", Instant.of(seconds=6)) == fill_draw(7, "o1", 6.0)
    assert fill_draw(7, "o1", Instant.of(seconds=6, nanoseconds=1)) != fill_draw(7, "o1", 6.0)
    # The formula, re-derived: SHA-256 is the same on every host and interpreter.
    assert fill_draw(0, "", 0.0) == D(
        int.from_bytes(__import__("hashlib").sha256(b"0\x1f\x1f0.0").digest()[:8], "big")
    ) / D(2**64)


def test_a_probability_fills_about_its_share_of_opportunities() -> None:
    model = FillProbability(PriceTimeQueue(), D("0.3"), seed=20261219)
    filled = sum(
        advance_order(model, f"o{index}", AT_THE_FRONT, BUY, D(1), TOUCH).may_fill
        for index in range(4000)
    )
    assert 1100 <= filled <= 1300, filled  # 0.3 of 4,000 is 1,200


@pytest.mark.parametrize(
    ("probability", "seed"),
    [(D("1.01"), 1), (D(-0.1), 1), (D("NaN"), 1), (0.5, 1), (D("0.5"), True), (D("0.5"), 1.5)],
)
def test_a_probability_or_seed_out_of_its_range_is_refused(
    probability: object, seed: object
) -> None:
    with pytest.raises(ValueError, match="fill probability"):
        FillProbability(PriceTimeQueue(), probability, seed)  # type: ignore[arg-type]


# --- identity -----------------------------------------------------------------------


def test_each_model_is_described_whole_for_the_runs_identity() -> None:
    assert describe(ProRataQueue()) == "ProRataQueue(count_unsigned_trades=False)"
    assert describe(HiddenLiquidity(PriceTimeQueue(), D("0.2"))) == (
        "HiddenLiquidity(inner=PriceTimeQueue(count_unsigned_trades=False), ratio=0.2)"
    )
    assert describe(FillProbability(ProRataQueue(), D("0.5"), 7)) == (
        "FillProbability(inner=ProRataQueue(count_unsigned_trades=False), probability=0.5, seed=7)"
    )
    assert describe(PriceTimeQueue()) == "PriceTimeQueue(count_unsigned_trades=False)", (
        "PriceTimeQueue's description, in every run's identity that declares it, is unchanged"
    )
