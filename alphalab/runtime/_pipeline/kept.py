"""Sums over a whole book, kept from one order to the next.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

An order is judged against the whole book: what every order already working commits,
what they will pay, what every position requires on margin. Until v4.4 each of those
was added up again for every order, so a rebalance of a thousand names took ten times
as long for each order as one of a hundred (V44-F38).

:func:`_kept_sums` keeps what each asset adds to such a set of sums, with the sums, and
reads again only the assets something was written for since: a price, a position, an
order. The maps themselves say which (:func:`~alphalab.common.persistent_map.marked`).
What is kept stays beside a map's own notes, where no state carries it, and is worked
out afresh whenever it cannot be shown to be of the same line: after a restore, on a
branch, when the orders were packed. What is read of an asset is the reader's to say.

Why the sums are the ones a pass gives
--------------------------------------
What one asset adds is worked out by the one function a pass over the assets uses. Only
the adding up is different. An exact sum of decimals does not depend on the order it is
taken in, in value or in digits: it is written to the finest exponent among its terms.
So each :class:`_Sum` holds the total, how many terms are written to each exponent, and
the sum of the terms' magnitudes, which no partial sum of them exceeds. While that fits
in the accounting context's digits, a pass rounds nothing and gives this total written
this way. When it does not, the sum says so, and the pass is made.
"""

from __future__ import annotations

import decimal
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any, Final, NamedTuple

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, ACCOUNTING_PRECISION
from alphalab.common.packed import kept_apart
from alphalab.common.persistent_map import (
    Mark,
    PersistentMap,
    keep,
    kept_since,
    marked,
    written_since,
)
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.runtime._pipeline.model import ExecutionPipelineState

_ZERO: Final = Decimal("0")

#: How many orders have to be working for what they add up to to be kept. Keeping it
#: is quicker from about four, and starting again takes the time of two passes.
_KEPT_FROM: Final = 8

#: Room for a total whose terms alone could fill the accounting context several times
#: over, and a refusal of one that needs more.
_WIDE: Final = ACCOUNTING_CONTEXT.copy()
_WIDE.prec = 4 * ACCOUNTING_PRECISION
_WIDE.traps[decimal.Inexact] = True

#: What stops a set of sums from being kept: a rate that is missing or out of its time,
#: which a pass says in its own order; a sum that is not held exactly.
_NOT_KEPT: Final = (PortfolioError, decimal.Inexact, decimal.InvalidOperation)


# -- a sum kept as its terms change ------------------------------------------


def _exponent(value: Decimal) -> int:
    """The exponent ``value`` is written to.

    Raises:
        decimal.InvalidOperation: If it is not a finite number, which has none.
    """

    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int):
        raise decimal.InvalidOperation(f"{value} is written to no exponent")
    return exponent


class _Sum:
    """Decimals added up exactly while they come and go."""

    __slots__ = ("exponents", "size", "total")

    #: How many of the terms are written to each exponent.
    exponents: Mapping[int, int]
    #: The sum of the terms' magnitudes.
    size: Decimal
    total: Decimal

    def __init__(self, total: Decimal, size: Decimal, exponents: Mapping[int, int]) -> None:
        self.total = total
        self.size = size
        self.exponents = exponents

    def moved(self, out: Iterable[Decimal], into: Iterable[Decimal]) -> _Sum:
        """This sum without the terms ``out`` and with the terms ``into``.

        Raises:
            decimal.Inexact: If it cannot be held exactly.
            decimal.InvalidOperation: If a term is not a finite number.
        """

        total, size, exponents = self.total, self.size, dict(self.exponents)
        for term in out:
            total = _WIDE.subtract(total, term)
            size = _WIDE.subtract(size, term.copy_abs())
            exponent = _exponent(term)
            exponents[exponent] -= 1
            if not exponents[exponent]:
                del exponents[exponent]
        for term in into:
            exponent = _exponent(term)
            total = _WIDE.add(total, term)
            size = _WIDE.add(size, term.copy_abs())
            exponents[exponent] = exponents.get(exponent, 0) + 1
        return _Sum(total, size, exponents)

    def added_to(self, start: Decimal) -> Decimal | None:
        """``start`` with every term added to it in turn, or ``None`` if one might round."""

        if not self.exponents:
            return start
        if not start.is_finite() or (start.is_signed() and not start):
            return None  # infinite, or minus nothing, whose sign a pass may keep
        finest = min(self.exponents)
        lowest = min(finest, _exponent(start))
        most = ACCOUNTING_CONTEXT.add(self.size, start.copy_abs())
        if most.adjusted() - lowest >= ACCOUNTING_PRECISION:
            return None
        written = self.total.quantize(Decimal((0, (1,), finest)), context=_WIDE)
        return ACCOUNTING_CONTEXT.add(start, written)


#: A sum of nothing.
_NOTHING: Final = _Sum(_ZERO, _ZERO, {})


# -- a set of sums over a book -----------------------------------------------


class _Terms(NamedTuple):
    """What one asset adds to a set of sums."""

    #: Of how many orders, for a reader of the orders working.
    orders: int
    #: For each sum it adds to, by the sum's name, its terms.
    added: tuple[tuple[Hashable, tuple[Decimal, ...]], ...]
    #: The currencies whose rates it was read at.
    currencies: frozenset[str] = frozenset()
    #: What else the reader wants of it.
    detail: Any = None


class _Kept:
    """What one reader keeps of a book: each asset's terms, their sums, what they were read from."""

    __slots__ = ("assets", "marks", "orders", "rates", "read_with", "sums")

    #: By asset, every one that adds something.
    assets: PersistentMap[str, _Terms]
    #: Where the maps other than the one it is kept beside stood.
    marks: tuple[Mark, ...]
    #: How many orders the assets' terms are of.
    orders: int
    #: By currency, the rate an asset read at it was read at.
    rates: Mapping[str, Hashable]
    #: What every asset was read with, each the very object.
    read_with: tuple[object, ...]
    sums: PersistentMap[Hashable, _Sum]

    def total(self, name: Hashable, start: Decimal = _ZERO) -> Decimal | None:
        """``start`` with each term of the sum ``name`` added to it; ``None`` if one might round."""

        return self.sums.get(name, _NOTHING).added_to(start)


def _orders_written(state: ExecutionPipelineState) -> PersistentMap[OrderId, OMSOrder]:
    """The book's orders, those kept as bytes apart: every order written is among them."""

    return kept_apart(state.oms.orders._orders)


def _of_the_orders(
    state: ExecutionPipelineState,
    name: str,
    read_with: tuple[object, ...],
    read: Callable[[str], _Terms | None],
    rate: Callable[[str], Hashable],
) -> _Kept | None:
    """:func:`_kept_sums` of the orders working, by asset; ``None`` when only a pass can say.

    Beside the prices, since most of what is written between two orders is a price.
    """

    prices = state.market_prices
    if not isinstance(prices, PersistentMap):
        return None
    return _kept_sums(
        name,
        (prices, state.portfolio.book._positions),
        _orders_written(state),
        read_with,
        state.oms.working_by_asset,
        read,
        rate,
        len(state.oms.active_orders),
    )


def _kept_sums(
    name: str,
    lines: Sequence[PersistentMap[str, Any]],
    orders: PersistentMap[OrderId, OMSOrder] | None,
    read_with: tuple[object, ...],
    index: Collection[str],
    read: Callable[[str], _Terms | None],
    rate: Callable[[str], Hashable],
    working: int = 0,
) -> _Kept | None:
    """What the reader ``name`` kept, with the assets read again that were written for since.

    ``lines`` are the maps by asset that ``read`` reads, what is kept staying beside the
    first, and ``orders`` the one by order. ``read`` says what an asset adds, ``None`` for
    one that adds nothing; ``index`` names every asset that may add something, and
    ``rate`` the rate one in a currency is read at. ``read_with`` is all else ``read``
    reads: another object there, and everything is read again.

    ``None`` when the terms read are not those of ``working`` orders: nobody kept the index
    of them by asset.

    Raises:
        PortfolioError: If a rate is missing, or not to be used at the instant.
        decimal.Inexact: If a sum cannot be held exactly.
        decimal.InvalidOperation: If a term is not a finite number.
    """

    first, others = lines[0], lines[1:]
    kept = None
    before = kept_since(first, name)
    if before is not None:
        held: _Kept = before[0]
        found = _to_read_again(held, before[1], others, orders, read_with, rate)
        if found is not None:
            again, rates = found
            again = {each for each in again if each in index or each in held.assets}
            kept = _read(held, again, read, rate, rates)
    if kept is None or kept.orders != working:
        kept = _read(None, index, read, rate, {})
        if kept.orders != working:
            return None
    kept.read_with = read_with
    marks = [marked(each) for each in others]
    if orders is not None:
        marks.append(marked(orders))
    known = tuple(each for each in marks if each is not None)
    if len(known) == len(marks):
        kept.marks = known
        keep(first, name, kept)
    return kept


def _in_place_of(
    kept: _Kept,
    asset_id: str,
    read: Callable[[str], _Terms | None],
    rate: Callable[[str], Hashable],
) -> _Kept:
    """``kept`` with ``asset_id`` as ``read`` finds it, for one judgement and not to be kept.

    For an order judged in place of its alternatives (ADR-0099): the rest of the book is
    what it was.

    Raises:
        What :func:`_kept_sums` does.
    """

    return _read(kept, (asset_id,), read, rate, dict(kept.rates))


def _to_read_again(
    held: _Kept,
    written: Iterable[str],
    others: Sequence[PersistentMap[str, Any]],
    orders: PersistentMap[OrderId, OMSOrder] | None,
    read_with: tuple[object, ...],
    rate: Callable[[str], Hashable],
) -> tuple[set[str], dict[str, Hashable]] | None:
    """The assets whose terms may not be what ``held`` says, and the rates in force.

    ``None`` when any may not be. ``written`` is every asset written for in the map it is
    kept beside.
    """

    if any(one is not other for one, other in zip(held.read_with, read_with, strict=True)):
        return None
    again = set(written)
    for entries, mark in zip(others, held.marks, strict=False):
        since = written_since(mark, entries)
        if since is None:
            return None
        again.update(since)
    if orders is not None:
        ordered = written_since(held.marks[-1], orders)
        if ordered is None:
            return None
        for order_id in ordered:
            order = orders.get(order_id)
            if order is not None:  # one taken out leaves a count that is not the book's
                again.add(order.asset_id)
    rates = {}
    for currency, read_at in held.rates.items():
        try:
            rates[currency] = now = rate(currency)
        except PortfolioError:  # and perhaps nothing is in that currency any more
            return None
        if now != read_at:
            again.update(
                asset_id for asset_id, each in held.assets.items() if currency in each.currencies
            )
    return again, rates


def _read(
    held: _Kept | None,
    again: Iterable[str],
    read: Callable[[str], _Terms | None],
    rate: Callable[[str], Hashable],
    rates: dict[str, Hashable],
) -> _Kept:
    """``held`` with the assets ``again`` read now, or everything read when it is ``None``."""

    found = {asset_id: read(asset_id) for asset_id in again}
    kept = _Kept()
    left: list[_Terms] = []
    if held is None:
        kept.assets = PersistentMap((k, v) for k, v in found.items() if v is not None)
        kept.sums, kept.orders = PersistentMap(), 0
    else:
        kept.assets, kept.sums, kept.orders = held.assets, held.sums, held.orders
        for asset_id, terms in found.items():
            before = held.assets.get(asset_id)
            if before is not None:
                left.append(before)
            if terms is not None:
                kept.assets = kept.assets.set(asset_id, terms)
            elif before is not None:
                kept.assets = kept.assets.delete(asset_id)
    come = [terms for terms in found.values() if terms is not None]
    kept.orders += sum(each.orders for each in come) - sum(each.orders for each in left)
    moves: dict[Hashable, tuple[list[Decimal], list[Decimal]]] = {}
    for side, each in enumerate((left, come)):
        for terms in each:
            for name, added in terms.added:
                moves.setdefault(name, ([], []))[side].extend(added)
    for name, (out, into) in moves.items():
        kept.sums = kept.sums.set(name, kept.sums.get(name, _NOTHING).moved(out, into))
    for terms in come:
        for currency in terms.currencies:
            if currency not in rates:
                rates[currency] = rate(currency)
    kept.rates = rates
    return kept
