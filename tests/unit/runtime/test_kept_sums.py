"""Sums over a book, kept while it changes: the ones a pass gives, reading what was written.

V44-F38: ``alphalab/runtime/_pipeline/kept.py``, which what the risk gate counts of the
working orders, what they pay and what the positions require on margin are kept by. Here
the reader adds up plain numbers, so what is read, and when, is all there is to see.
"""

from __future__ import annotations

import decimal
import random
from collections import Counter
from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.persistent_map import PersistentMap, kept_since
from alphalab.oms.ids import OrderId
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.runtime._pipeline.kept import _NOTHING, _Kept, _kept_sums, _Terms

D = Decimal
ZERO = D("0")


# --------------------------------------------------------------------------- #
# One sum
# --------------------------------------------------------------------------- #


def _one_by_one(start: Decimal, terms: Iterable[Decimal]) -> Decimal:
    for term in terms:
        start = ACCOUNTING_CONTEXT.add(start, term)
    return start


@pytest.mark.parametrize("seed", range(5))
def test_a_kept_sum_is_the_one_an_addition_in_turn_gives(seed: int) -> None:
    """Digit for digit, for any terms that came and went -- or it says it cannot tell."""

    rng = random.Random(seed)
    total, terms = _NOTHING, list[Decimal]()
    told = untold = 0

    def term() -> Decimal:
        low, high = (-6, 3) if rng.random() < 0.97 else (-26, 14)
        digits = rng.choice([0, rng.randrange(10), rng.randrange(10**9)])
        return D((rng.randrange(2), tuple(map(int, str(digits))), rng.randrange(low, high)))

    for _ in range(3000):
        out = [terms.pop(rng.randrange(len(terms))) for _ in range(rng.randrange(3)) if terms]
        into = [term() for _ in range(rng.randrange(3))]
        if len(terms) > 40:
            out += [terms.pop() for _ in range(20)]
        terms += into
        total = total.moved(out, into)
        start = term()
        found, expected = total.added_to(start), _one_by_one(start, terms)
        if found is None:
            untold += 1
            continue
        told += 1
        assert repr(found) == repr(expected)
        rng.shuffle(terms)
        assert repr(found) == repr(_one_by_one(start, terms))
    assert told > 1000 and untold > 100


def test_a_kept_sum_forgets_what_was_taken_out() -> None:
    """The room a large term took and the digits a fine one asked for go with them."""

    large, fine = D("1E+33"), D("1E-20")
    total = _NOTHING.moved([], [large, D("2.50")])
    assert total.added_to(D("0.001")) is None
    total = total.moved([large], [fine]).moved([fine], [])
    assert repr(total.added_to(D(1))) == repr(D("3.50"))


def test_a_kept_sum_of_nothing_leaves_what_it_is_added_to() -> None:
    a_cent, gone = D("0.01"), _NOTHING.moved([], [D("5.000"), D("-2")])
    gone = gone.moved([D("-2"), D("5.000")], [])
    for start in (a_cent, D("7E+3"), D("-0.0"), D("Infinity")):
        assert repr(gone.added_to(start)) == repr(start)
        assert repr(_NOTHING.added_to(start)) == repr(start)


def test_what_is_no_finite_number_is_not_summed() -> None:
    one = _NOTHING.moved([], [D(1)])
    assert one.added_to(D("Infinity")) is None and one.added_to(D("NaN")) is None
    for term in (D("Infinity"), D("-Infinity"), D("NaN")):
        with pytest.raises(decimal.InvalidOperation, match="written to no exponent"):
            one.moved([], [term])


def test_a_sum_beyond_what_is_held_exactly_is_refused() -> None:
    with pytest.raises(decimal.Inexact):
        _NOTHING.moved([], [D("1E+100"), D("1E-60")])


# --------------------------------------------------------------------------- #
# A set of sums over a book
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Book:
    """Orders of a quantity in assets of a price and a group, each priced in a currency."""

    prices: PersistentMap[str, Decimal] = field(default_factory=PersistentMap)
    groups: PersistentMap[str, str] = field(default_factory=PersistentMap)
    orders: PersistentMap[OrderId, Any] = field(default_factory=PersistentMap)
    #: The orders working, by asset.
    index: PersistentMap[str, tuple[OrderId, ...]] = field(default_factory=PersistentMap)
    rates: PersistentMap[str, str] = field(default_factory=PersistentMap)
    config: object = "the configuration"

    def priced(self, asset_id: str, price: str) -> _Book:
        return replace(self, prices=self.prices.set(asset_id, D(price)))

    def placed(self, number: int, asset_id: str, quantity: int) -> _Book:
        order_id = OrderId(UUID(int=number))
        order = SimpleNamespace(asset_id=asset_id, quantity=quantity)
        working = (*self.index.get(asset_id, ()), order_id)
        return replace(
            self,
            orders=self.orders.set(order_id, order),
            index=self.index.set(asset_id, working),
        )

    def closed(self, order_id: OrderId, removed: bool = False) -> _Book:
        order = self.orders[order_id]
        left = tuple(each for each in self.index[order.asset_id] if each != order_id)
        index = self.index
        index = index.set(order.asset_id, left) if left else index.delete(order.asset_id)
        orders = self.orders.delete(order_id) if removed else self.orders.set(order_id, order)
        return replace(self, orders=orders, index=index)

    @property
    def working(self) -> int:
        return sum(len(each) for each in self.index.values())


def _rate(book: _Book, currency: str) -> str:
    if currency not in book.rates:
        raise PortfolioError(f"no rate for {currency}")
    return book.rates[currency]


class _Reads:
    """A reader of :class:`_Book`, and how often it was asked for each asset."""

    def __init__(self, name: str = "value") -> None:
        self.name = name
        self.asked: Counter[str] = Counter()

    def of(self, book: _Book, asset_id: str) -> _Terms | None:
        self.asked[asset_id] += 1
        orders = book.index.get(asset_id)
        if orders is None:
            return None
        price = book.prices.get(asset_id)
        if price is None:
            return _Terms(len(orders), ())
        currency = asset_id[:3]
        rate = D(1) if currency == "USD" else D(_rate(book, currency))
        terms = tuple(book.orders[each].quantity * price * rate for each in orders)
        return _Terms(
            len(orders),
            (("value", terms), (("group", book.groups.get(asset_id)), terms)),
            frozenset({currency}) - {"USD"},
            detail=price,
        )

    def ask(self, book: _Book, working: int | None = None) -> _Kept | None:
        return _kept_sums(
            self.name,
            (book.prices, book.groups),
            book.orders,
            (book.config,),
            book.index,
            lambda asset_id: self.of(book, asset_id),
            lambda currency: _rate(book, currency),
            book.working if working is None else working,
        )

    def reads(self, book: _Book) -> dict[str, int]:
        """What asking again reads, once checked against a reader who kept nothing."""

        self.asked.clear()
        kept = self.ask(book)
        assert kept is not None
        asked = dict(self.asked)
        self.asked.clear()
        assert _said(kept) == _by_a_pass(book)
        assert kept.orders == book.working
        assert {k: v.detail for k, v in kept.assets.items()} == {
            asset_id: book.prices.get(asset_id) for asset_id in book.index
        }
        return asked


def _said(kept: _Kept) -> dict[Hashable, str]:
    return {name: repr(kept.total(name)) for name, each in kept.sums.items() if each.exponents}


def _by_a_pass(book: _Book) -> dict[Hashable, str]:
    sums: dict[Hashable, Decimal] = {}
    for asset_id in book.index:
        found = _Reads().of(book, asset_id)
        for name, terms in () if found is None else found.added:
            sums[name] = _one_by_one(sums.get(name, ZERO), terms)
    return {name: repr(each) for name, each in sums.items()}


def _of_three() -> _Book:
    book = _Book(rates=PersistentMap({"EUR": "1.1", "JPY": "0.0067"}))
    for number, asset_id in enumerate(("USD-A", "EUR-A", "JPY-A", "USD-B")):
        book = book.priced(asset_id, f"{number + 1}.25").placed(number, asset_id, 10)
    return book


def test_an_asset_is_read_again_when_something_was_written_for_it() -> None:
    book, reader = _of_three(), _Reads()
    assert reader.reads(book) == {"USD-A": 1, "EUR-A": 1, "JPY-A": 1, "USD-B": 1}
    assert reader.reads(book) == {}
    book = book.priced("EUR-A", "7").priced("EUR-A", "7.5")
    assert reader.reads(book) == {"EUR-A": 1}
    book = replace(book, groups=book.groups.set("USD-B", "banks"))
    assert reader.reads(book) == {"USD-B": 1}
    book = book.placed(9, "JPY-A", 3)
    assert reader.reads(book) == {"JPY-A": 1}
    assert reader.reads(book.closed(OrderId(UUID(int=0)))) == {"USD-A": 1}


def test_what_no_order_is_in_is_not_read() -> None:
    """A price of an asset nobody has an order in: most of what a run is told."""

    book, reader = _of_three(), _Reads()
    reader.reads(book)
    for step in range(20):
        book = book.priced(f"USD-{step}", "3")
    assert reader.reads(book) == {}


def test_a_rate_that_moves_is_read_for_what_is_in_its_currency() -> None:
    book, reader = _of_three(), _Reads()
    reader.reads(book)
    book = replace(book, rates=PersistentMap({"EUR": "1.1", "JPY": "0.0068"}))
    assert reader.reads(book) == {"JPY-A": 1}
    assert reader.reads(replace(book, rates=PersistentMap(book.rates.items()))) == {}


def test_a_currency_nothing_is_in_any_more_needs_no_rate() -> None:
    book, reader = _of_three(), _Reads()
    reader.reads(book)
    book = replace(book.closed(OrderId(UUID(int=1))), rates=PersistentMap({"JPY": "0.0067"}))
    assert len(reader.reads(book)) == 3, "whether anything still was in it is not known"
    assert reader.reads(book) == {}
    with pytest.raises(PortfolioError, match="no rate for JPY"):
        reader.ask(replace(book, rates=PersistentMap()))


def test_everything_is_read_with_another_object_to_read_it_with() -> None:
    book, reader = _of_three(), _Reads()
    reader.reads(book)
    assert len(reader.reads(replace(book, config=["another"]))) == 4


def test_an_order_taken_out_of_the_book_is_no_longer_counted() -> None:
    """Nothing says which asset it was in, so everything is read again."""

    book, reader = _of_three(), _Reads()
    reader.reads(book)
    assert len(reader.reads(book.closed(OrderId(UUID(int=2)), removed=True))) == 3


def test_a_book_whose_orders_no_index_holds_is_left_to_a_pass() -> None:
    book, reader = _of_three(), _Reads()
    assert reader.ask(book, working=book.working + 1) is None
    assert reader.asked.total() == 4
    reader.reads(book)
    assert reader.ask(book, working=book.working - 1) is None


def test_two_readers_keep_their_own() -> None:
    book, one, other = _of_three(), _Reads("one"), _Reads("other")
    one.reads(book)
    book = book.priced("USD-A", "9")
    assert len(other.reads(book)) == 4
    assert one.reads(book) == {"USD-A": 1} and other.reads(book) == {}


def test_a_book_beside_the_one_kept_is_read_whole() -> None:
    """The same prices, and another way taken in the groups or in the orders."""

    grouped, ordered = _of_three(), _of_three()
    for one, other in (
        [replace(grouped, groups=grouped.groups.set("USD-A", name)) for name in "ab"],
        [ordered.placed(9, "USD-A", 1), ordered.placed(10, "USD-B", 2)],
    ):
        reader = _Reads()
        assert len(reader.reads(one)) == 4
        assert kept_since(one.prices, "value") is not None
        assert len(reader.reads(other)) == 4


def test_nothing_is_kept_of_a_book_that_has_been_written_since() -> None:
    """Either map: what is written to a branch is no line's, and what was kept stands."""

    book, reader = _of_three(), _Reads()
    reader.reads(book)
    before = kept_since(book.prices, "value")
    assert before is not None
    # Each of the other two maps written, so the book asked about is the older one of it.
    _ = book.groups.set("USD-A", "written"), book.orders.set(OrderId(UUID(int=99)), None)
    later = book.priced("USD-A", "6")
    reader.reads(later)
    after = kept_since(later.prices, "value")
    assert after is not None and after[0] is before[0]


@pytest.mark.parametrize("seed", range(4))
def test_a_book_that_changes_any_way_sums_as_a_pass_does(seed: int) -> None:
    """Prices, groups, orders placed and closed, rates; and now and then back to an earlier one."""

    rng, reader, number = random.Random(seed), _Reads(), 0
    names = [f"{currency}-{i}" for currency in ("USD", "EUR", "JPY") for i in range(12)]
    book = _Book(rates=PersistentMap({"EUR": "1.1", "JPY": "0.0067"}))
    earlier = [book]
    read = whole = 0
    for _ in range(600):
        choice, asset_id = rng.random(), rng.choice(names)
        if choice < 0.4:
            book = book.priced(asset_id, f"{rng.randrange(1, 9999)}E{rng.randrange(-4, 2)}")
        elif choice < 0.5:
            book = replace(book, groups=book.groups.set(asset_id, rng.choice("abc")))
        elif choice < 0.75:
            number += 1
            book = book.placed(number, asset_id, rng.randrange(-50, 50))
        elif choice < 0.95 and book.index:
            working = book.index[rng.choice(list(book.index))]
            book = book.closed(rng.choice(working), removed=rng.random() < 0.05)
        elif choice < 0.98:
            moved = rng.choice(["EUR", "JPY"])
            book = replace(book, rates=book.rates.set(moved, str(rng.randrange(1, 200))))
        else:
            book = rng.choice(earlier)
        earlier.append(book)
        if rng.random() < 0.7:
            asked = reader.reads(book)
            whole += len(asked) == len(book.index)
            read += len(asked)
    assert read < 420 * 5 and whole < 150, "and not by reading everything every time"
