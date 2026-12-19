"""The position book's same-side change and a single mark, without needless work (v4.3, TD-133).

Every mark-to-market re-marks one position on the same side of the book, and
every fill that resizes a position does too: the book's totals move by the
entry's change. :func:`~alphalab.portfolio.book._moved` takes its six exact
operations inline now, in the order the stepwise form takes them, and that form
raises when one cannot be exact; :meth:`~alphalab.portfolio.book.PositionBook.set`
reads the old entry once, from its own view; and a mark with nothing pending
sorts nothing. These tests hold the inline form to the stepwise one digit for
digit and refusal for refusal, a change made to an older book to one made to a
fresh one, and a mark to :meth:`~alphalab.portfolio.engine.PortfolioEngine.update_market_prices`.
"""

from __future__ import annotations

import random
from dataclasses import replace
from decimal import Decimal

import pytest

from alphalab.portfolio.account import Account
from alphalab.portfolio.book import CurrencyTotals, PositionBook, _moved, _moved_stepwise
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.events import MarketValueUpdated
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.portfolio.position import Position

Entry = tuple[Decimal, Decimal, Decimal]


def _written(totals: CurrencyTotals) -> tuple[object, ...]:
    """Every figure as the number it is and as it is written."""

    figures = (totals.long_value, totals.short_value, totals.unrealized_pnl, totals.uncarried_value)
    return (totals.positions, totals.longs, totals.shorts, figures, tuple(map(str, figures)))


def _outcome(function: object, *args: object) -> object:
    try:
        return _written(function(*args))  # type: ignore[operator]
    except PortfolioError as refused:
        return ("refused", str(refused))


def _money(rng: random.Random) -> Decimal:
    digits = rng.choice([0, 2, 3])
    whole = rng.randrange(-(10**7), 10**7)
    return Decimal(whole).scaleb(-digits)


@pytest.mark.parametrize("seed", range(8))
def test_the_inline_move_is_the_stepwise_one_digit_for_digit(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(400):
        longs, shorts = rng.choice([(0, 0), (1, 0), (0, 1), (3, 2), (1, 1)])
        totals = CurrencyTotals(
            longs + shorts + rng.randrange(0, 3),
            longs,
            shorts,
            _money(rng) if longs else ZERO_MONEY,
            _money(rng) if shorts else ZERO_MONEY,
            _money(rng),
            _money(rng),
        )
        old: Entry = (_money(rng), _money(rng), _money(rng))
        new: Entry = (_money(rng), _money(rng), _money(rng))
        long = rng.random() < 0.5
        assert _outcome(_moved, totals, long, old, new) == _outcome(
            _moved_stepwise, totals, long, old, new
        )


@pytest.mark.parametrize("failing", range(6))
@pytest.mark.parametrize("long", [True, False])
def test_a_figure_that_cannot_be_kept_is_refused_as_the_stepwise_move_refuses_it(
    failing: int, long: bool
) -> None:
    """Each of the six operations made the first that cannot be exact, in turn."""

    exact = Decimal("1.00")
    huge = Decimal("9" * 33 + ".99")
    totals = [Decimal(0)] * 4  # long, short, unrealized, uncarried totals
    old: list[Decimal] = [exact, exact, exact]
    new: list[Decimal] = [exact, exact, exact]
    entry = failing // 2
    if failing % 2 == 0:
        # The entry's own change cannot be exact.
        new[entry], old[entry] = huge, Decimal("-0.001")
    else:
        # The change is exact; the total it joins cannot hold the sum.
        new[entry] = Decimal("0.001")
        # The value entry moves the long or the short total; the others their own.
        totals[(0 if long else 1) if entry == 0 else entry + 1] = huge
    state = CurrencyTotals(3, 2, 1, totals[0], totals[1], totals[2], totals[3])
    stepwise = _outcome(_moved_stepwise, state, long, tuple(old), tuple(new))
    assert _outcome(_moved, state, long, tuple(old), tuple(new)) == stepwise
    assert isinstance(stepwise, tuple) and stepwise[0] == "refused"


def _position(asset_id: str, quantity: str, price: str) -> Position:
    return Position(
        asset_id=asset_id,
        quantity=Decimal(quantity),
        average_cost=Decimal("100"),
        market_price=Decimal(price),
        realized_pnl=ZERO_MONEY,
        currency="USD",
        last_updated=1.0,
    )


def _book_figures(book: PositionBook) -> tuple[object, ...]:
    return (
        dict(book.items()),
        _written(book.totals("USD")),
        {asset: tuple(map(str, book._entries[asset])) for asset in book},
    )


def test_a_change_to_an_older_book_is_the_change_to_a_fresh_one() -> None:
    first = (
        PositionBook().set("A", _position("A", "10", "101")).set("B", _position("B", "-4", "99"))
    )
    later = first.set("A", _position("A", "10", "103.5")).set("B", _position("B", "-6", "98"))
    assert later.totals("USD").longs == 1

    for change in (
        ("A", _position("A", "12", "100.25")),
        ("A", _position("A", "-3", "100")),
        ("B", _position("B", "-4", "97.75")),
        ("C", _position("C", "1", "50")),
    ):
        branched = first.set(*change)
        fresh = PositionBook(dict(first.items())).set(*change)
        assert _book_figures(branched) == _book_figures(fresh)


def _state(pending: tuple[str, ...]) -> tuple[PortfolioState, dict[str, Decimal]]:
    account = Account("acct-133", "USD", "TD-133", 1.0)
    state = PortfolioEngine.apply_deposit(
        PortfolioState(account=account), Decimal("1000000"), "USD", 1.0
    )
    prices = {"A": Decimal("100"), "B": Decimal("50"), "C": Decimal("20")}
    for asset, quantity in (("A", "10"), ("B", "-5"), ("C", "7")):
        state = PortfolioEngine.apply_fill(
            state, asset, Decimal(quantity), prices[asset], Decimal("0"), 2.0, "USD"
        )
    state = PortfolioEngine.update_market_prices(state, prices, 3.0)
    for asset in pending:
        state = PortfolioEngine.apply_fill(
            state, asset, Decimal("1"), prices[asset] + Decimal("1"), Decimal("0"), 4.0, "USD"
        )
    return state, prices


@pytest.mark.parametrize("pending", [(), ("B",), ("A", "C")])
@pytest.mark.parametrize("changed", ["A", "B", "Z", None])
def test_a_mark_is_the_full_re_mark_it_stands_for(
    pending: tuple[str, ...], changed: str | None
) -> None:
    """update_market_prices' book, but for the last_updated of positions it need not re-mark."""

    state, prices = _state(pending)
    assert state.pending_marks == tuple(sorted(pending))
    moved = dict(prices)
    if changed is not None:
        moved[changed] = prices.get(changed, Decimal("10")) + Decimal("0.25")

    marked = PortfolioEngine.mark_changed(state, moved, 5.0, changed)
    reference = PortfolioEngine.update_market_prices(state, moved, 5.0)

    remarked = ({changed} | set(pending)) & set(state.book)
    assert list(marked.book) == list(reference.book)
    for asset, position in reference.book.items():
        kept = marked.book[asset]
        if asset in remarked:
            assert kept == position
        else:
            assert kept is state.book[asset]
            assert replace(position, last_updated=kept.last_updated) == kept
    assert marked.pending_marks == ()
    assert _written(marked.book.totals("USD")) == _written(reference.book.totals("USD"))
    assert (marked.cash, marked.ledger, marked.realized_pnl) == (
        reference.cash,
        reference.ledger,
        reference.realized_pnl,
    )
    if remarked:
        event = marked.events[-1]
        assert isinstance(event, MarketValueUpdated)
        assert set(event.prices) == remarked
    else:
        assert marked is state


def test_a_pending_asset_the_mark_has_no_price_for_stays_pending() -> None:
    state, prices = _state(("A", "C"))
    without_c = {asset: price for asset, price in prices.items() if asset != "C"}

    marked = PortfolioEngine.mark_changed(state, without_c, 5.0, "B")

    assert marked.pending_marks == ("C",)
    assert marked.book["C"] is state.book["C"]
    assert marked.book["A"].market_price == prices["A"]
