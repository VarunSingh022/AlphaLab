"""What the risk gate reads of the whole book: what is committed, and what each bucket holds.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

The risk gate judges an order on the book it would leave, counting every order
already working (RSK-004). Until v4.4 it valued each of them again for every order
it judged (V44-F38). :func:`_working` keeps what each asset's orders commit from one
judgement to the next, as :mod:`~alphalab.runtime._pipeline.kept` says, with
:func:`_working_exposure` the pass it is held to.

:func:`_gross_in_base` keeps, beside the positions, what those of a book in several
currencies come to in each bucket a limit bounds. Until v4.4 an order under such a
limit converted and added up every position in its bucket.
"""

from __future__ import annotations

from collections.abc import Collection, Hashable, Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from functools import partial
from typing import Final, NamedTuple

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.persistent_map import keep, kept_since, marked
from alphalab.core.enums import Side as CoreSide
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.state import OMSState
from alphalab.portfolio.book import BookGroups, BookMarketValues
from alphalab.portfolio.fx import FxRates
from alphalab.risk.projection import (
    NO_WORKING_ORDERS,
    SummedExposures,
    WorkingExposure,
    committed_by,
)
from alphalab.runtime._pipeline.alternatives import _ALL, _counted, _most_of_each, _working_in
from alphalab.runtime._pipeline.economics import _economics_of, _unit_value
from alphalab.runtime._pipeline.instruments import _declared, _fx_record
from alphalab.runtime._pipeline.kept import (
    _KEPT_FROM,
    _NOT_KEPT,
    _NOTHING,
    _in_place_of,
    _Kept,
    _of_the_orders,
    _Sum,
    _Terms,
)
from alphalab.runtime._pipeline.margin import _buying_power_charge, _kept_back
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.payments import _purchased_on_margin
from alphalab.runtime._pipeline.risk_sync import _ValuesInBase
from alphalab.runtime._pipeline.values import _price_in_base, _settlement_currency_for

_ZERO: Final = Decimal("0")

#: What is kept beside the prices, and beside the positions, by name.
_KEPT: Final = "what the working orders commit"
_BUCKETS: Final = "what the positions in each bucket come to"


# -- what one asset's orders commit ------------------------------------------


def _exposure_in(
    state: ExecutionPipelineState,
    asset_id: str,
    orders: Sequence[OMSOrder],
    rates: FxRates,
    as_of: float,
) -> WorkingExposure | None:
    """What ``orders``, the ones working in ``asset_id``, commit, in the base currency.

    An order that has not filled commits its remaining quantity, valued at the
    asset's market price, or at the first reference price among the orders when the
    asset has not been priced since. ``None`` when there is neither. A set of
    alternatives counts once (ADR-0099).
    """

    mark = state.market_prices.get(asset_id)
    priced = mark is not None
    quantity = _ZERO
    for order in _counted(orders):
        remaining = order.remaining_quantity
        signed = remaining if order.side is CoreSide.BUY else -remaining
        quantity = ACCOUNTING_CONTEXT.add(quantity, signed)
        if not priced and mark is None:
            quoted = order.metadata.get("reference_price")
            if quoted is not None:
                mark = Decimal(str(quoted))
    if mark is None:
        return None
    held = state.portfolio.positions.get(asset_id)
    unit = _unit_value(
        state, asset_id, _price_in_base(state, asset_id, mark, rates, as_of)
    ).copy_abs()
    return WorkingExposure(
        quantity=quantity,
        price=unit,
        position=held.quantity if held is not None else _ZERO,
        charge=_buying_power_charge(state, asset_id, unit, rates, as_of, quantity > 0),
    )


def _working_exposure(
    state: ExecutionPipelineState,
    rates: FxRates,
    as_of: float,
    aside: Collection[OrderId] = _ALL,
) -> Mapping[str, WorkingExposure]:
    """What the OMS's working orders commit, per asset, in the base currency.

    Read from the active-order set, so the cost follows the orders that are
    working rather than every order ever placed: each asset at its first order's
    place, which is the order a sum over them is taken in. Those ``aside`` are left out.
    """

    oms = state.oms
    if not oms.active_orders:
        return NO_WORKING_ORDERS
    working: dict[str, WorkingExposure] = {}
    for asset_id, orders in _active_by_asset(oms).items():
        if aside:
            orders = [order for order in orders if order.order_id not in aside]
        exposure = _exposure_in(state, asset_id, orders, rates, as_of)
        if exposure is not None:
            working[asset_id] = exposure
    return working


def _active_by_asset(oms: OMSState) -> dict[str, list[OMSOrder]]:
    """The working orders by asset, both in the order they were placed."""

    found: dict[str, list[OMSOrder]] = {}
    for order_id in oms.active_orders:
        order = oms.orders.find(order_id)
        found.setdefault(order.asset_id, []).append(order)
    return found


def _pays_cash(state: ExecutionPipelineState, asset_id: str) -> bool:
    """Whether a purchase of ``asset_id`` pays its value in cash when it fills.

    Not one whose gains settle as cash (ACC-005), nor an FX deal, whose own
    currency's cash is read by its own rule (ADR-0067).
    """

    if _fx_record(state, asset_id) is not None:
        return False
    economics = _economics_of(state, asset_id)
    return economics is None or economics.settlement.pays_notional


def _financed(
    state: ExecutionPipelineState, asset_id: str, quantity: Decimal, held: Decimal
) -> bool:
    """Whether buying ``quantity`` is booked whatever the cash: a cover, or on margin.

    A purchase within the short is owed (FUT-017), and one on margin borrowed
    (FUT-018). Any other needs the cash to be there when it fills.
    """

    return quantity <= -held or _purchased_on_margin(state, asset_id, quantity)


def _paid_at(
    state: ExecutionPipelineState,
    asset_id: str,
    unit: Decimal,
    limit_price: Decimal | None,
    rates: FxRates,
    at: float,
) -> Decimal:
    """What one unit bought pays: ``unit``, the market's value, or a limit below it.

    A limit above the market is judged at the market, as what an order adds always
    was: the gate does not know whether the order will meet the market or rest.
    """

    if limit_price is None:
        return unit
    limit = _price_in_base(state, asset_id, limit_price, rates, at)
    return min(unit, _unit_value(state, asset_id, limit).copy_abs())


def _paid_by(
    state: ExecutionPipelineState,
    order: OMSOrder,
    pending: WorkingExposure,
    rates: FxRates,
    at: float,
) -> Decimal:
    """What ``order``, a purchase paid in cash, takes of it for what is left of the order.

    One on margin takes what is not lent again on the long it opens: its requirement and
    its haircut. Until v4.4 it was counted at its whole price, and a purchase placed
    beside it was refused where the account could pay for both (V44-F55).
    """

    ctx, units = ACCOUNTING_CONTEXT, order.remaining_quantity
    paid = _paid_at(state, order.asset_id, pending.price, order.limit_price, rates, at)
    kept = _kept_back(state, order.asset_id, pending.price, rates, at)
    if kept is None or kept >= paid:
        return ctx.multiply(units, paid)
    covered = min(units, max(_ZERO, -pending.position))
    opened = ctx.subtract(units, covered)
    return ctx.add(ctx.multiply(covered, paid), ctx.multiply(opened, kept))


# -- what they all commit -----------------------------------------------------

#: What the working orders add to gross exposure and to net, what their growth spends
#: of buying power, what the purchases among them pay in cash, and what those pay that
#: are neither a cover nor on margin. By its dimension and label, what they change of
#: the gross of a bucket a limit bounds.
_GROSS, _NET, _GROWTH, _PAID, _DRAWN = "gross", "net", "growth", "paid", "drawn"


class _KeptExposures(SummedExposures):
    """What is kept of the working orders, as the risk engine reads it: by asset, and summed."""

    __slots__ = ("_kept", "_oms")

    def __init__(self, kept: _Kept, oms: OMSState) -> None:
        self._kept = kept
        self._oms = oms

    def __getitem__(self, asset_id: str) -> WorkingExposure:
        exposure: WorkingExposure | None = self._kept.assets[asset_id].detail
        if exposure is None:  # nothing prices the asset, and nothing is counted for it
            raise KeyError(asset_id)
        return exposure

    def __iter__(self) -> Iterator[str]:
        # As a pass over the working orders finds them: the order a sum that
        # rounds depends on.
        assets = self._kept.assets
        for asset_id in _active_by_asset(self._oms):
            if assets[asset_id].detail is not None:
                yield asset_id

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def committed(self, gross: Decimal, net: Decimal) -> tuple[Decimal, Decimal, Decimal] | None:
        total = self._kept.total
        found = total(_GROSS, gross), total(_NET, net), total(_GROWTH)
        if found[0] is None or found[1] is None or found[2] is None:
            return None
        return found[0], found[1], found[2]

    def payable(self, power: Decimal, first: bool) -> Decimal | None:
        """``power`` less what the working purchases pay; ``None`` if a pass might round.

        ``first`` leaves out those an order that fills at once is ahead of: the
        covers and the purchases on margin.
        """

        return self._kept.total(_DRAWN if first else _PAID, power)

    def bucket_gross(self, dimension: str, label: str, filled: Decimal) -> Decimal | None:
        """``filled``, the gross a bucket's positions have, with its working orders counted."""

        return self._kept.total((dimension, label), filled)


def _working(
    state: ExecutionPipelineState,
    rates: FxRates,
    as_of: float,
    *,
    asset_id: str = "",
    aside: Collection[OrderId] = _ALL,
) -> Mapping[str, WorkingExposure]:
    """What every working order commits, per asset, in the base currency.

    :func:`_working_exposure`, unless enough orders are working for it to be worth
    keeping and it can be: then as the last judgement left it, with the assets read
    again that something was written for since. ``aside`` are orders in ``asset_id`` left
    out, for one judged in their place (ADR-0099).
    """

    orders = len(state.oms.active_orders)
    if not orders:
        return NO_WORKING_ORDERS
    if orders >= _KEPT_FROM:
        try:
            kept = _commitments(state, rates, as_of, asset_id, aside)
        except _NOT_KEPT:
            kept = None
        if kept is not None:
            return _KeptExposures(kept, state.oms)
    return _working_exposure(state, rates, as_of, aside)


def _commitments(
    state: ExecutionPipelineState,
    rates: FxRates,
    as_of: float,
    asset_id: str,
    aside: Collection[OrderId],
) -> _Kept | None:
    """What the working orders commit now, or ``None`` when only a pass can say."""

    values = state.risk.exposure.asset_exposure
    if not isinstance(values, BookMarketValues | _ValuesInBase):
        return None
    if not values._are_of(state.portfolio.book):
        return None
    limits = state.risk.active_limits
    dimensions = sorted({limit.dimension for limit in limits.classification})
    read = partial(_committed_in, state, values, dimensions, rates, as_of)
    rate = partial(_rates_in_force, state, values, rates, as_of)
    kept = _of_the_orders(state, _KEPT, (state.config, state.portfolio.account, limits), read, rate)
    if kept is None or not aside:
        return kept
    return _in_place_of(kept, asset_id, partial(read, aside=aside), rate)


def _rates_in_force(
    state: ExecutionPipelineState,
    values: BookMarketValues | _ValuesInBase,
    rates: FxRates,
    as_of: float,
    currency: str,
) -> tuple[str, str]:
    """The rates into the base currency a price in ``currency``, and a position in it, are read at.

    As they are written, which is all a value read at them has of them: a rate
    published again at the same figure moves nothing. A position's value is money, so
    the decimal places its table rounds the base currency to are read with its rate.

    Raises:
        PortfolioError: If there is none, or it is not to be used at the instant.
    """

    priced = str(rates.rate_at(currency, state.portfolio.account.base_currency, as_of).rate)
    if isinstance(values, BookMarketValues):  # a book holding the base currency alone
        return priced, ""
    return priced, _valued_at(values, currency)


def _valued_at(values: _ValuesInBase, currency: str) -> str:
    """The rate a position in ``currency`` is valued at and the places its value is rounded to."""

    table, base = values._rates, values._base
    return (
        f"{table.rate_at(currency, base, values._as_of).rate} to {table.currency_units.get(base)}"
    )


def _committed_in(
    state: ExecutionPipelineState,
    values: Mapping[str, Decimal],
    dimensions: Sequence[str],
    rates: FxRates,
    as_of: float,
    asset_id: str,
    aside: Collection[OrderId] = _ALL,
) -> _Terms | None:
    """What the orders working in ``asset_id`` commit; ``None`` when there are none."""

    orders = _working_in(state, asset_id)
    if not orders:
        return None
    working = len(orders)
    if aside:
        orders = [order for order in orders if order.order_id not in aside]
    pending = _exposure_in(state, asset_id, orders, rates, as_of)
    if pending is None:
        return _Terms(working, ())
    filled = values.get(asset_id, _ZERO)
    gross, net, growth = committed_by(filled, pending)
    added: list[tuple[Hashable, tuple[Decimal, ...]]] = [
        (_GROSS, (gross,)),
        (_NET, (net,)),
        (_GROWTH, (growth,)),
    ]
    if _pays_cash(state, asset_id):
        paid: list[tuple[OMSOrder, Decimal]] = []
        drawn: list[tuple[OMSOrder, Decimal]] = []
        for order in orders:
            if order.side is not CoreSide.BUY:
                continue
            pays = _paid_by(state, order, pending, rates, as_of)
            paid.append((order, pays))
            if not _financed(state, asset_id, order.remaining_quantity, pending.position):
                drawn.append((order, pays))
        for name, each in ((_PAID, paid), (_DRAWN, drawn)) if paid else ():
            added.append((name, tuple(most.copy_negate() for most in _most_of_each(each))))
    instruments = state.config.instruments
    if dimensions and instruments is not None:
        committed = ACCOUNTING_CONTEXT.add(filled, net)
        for dimension in dimensions:
            label = instruments.label_of(asset_id, dimension)
            if label is not None:
                terms = filled.copy_abs().copy_negate(), committed.copy_abs()
                added.append(((dimension, label), terms))
    return _Terms(working, tuple(added), _currencies_in(state, asset_id), pending)


def _currencies_in(state: ExecutionPipelineState, asset_id: str) -> frozenset[str]:
    """The currencies other than the base one that ``asset_id`` is priced, held or margined in."""

    named = {_settlement_currency_for(state, asset_id)}
    record = _declared(state, asset_id)
    if record is not None:
        named.add(record.currency)
    held = state.portfolio.positions.get(asset_id)
    if held is not None:
        named.add(held.currency)
    named.discard(state.portfolio.account.base_currency)
    return frozenset(named)


# -- what the positions of a book in several currencies come to by bucket -----


class _Buckets(NamedTuple):
    """The gross of each bucket asked for, in the base currency, and what it is a sum of."""

    groups: BookGroups
    #: By currency, what every position in it was valued at (:func:`_valued_at`).
    rates: Mapping[str, str]
    sums: dict[tuple[str, str], _Sum]
    #: By asset, the term it adds to each of :attr:`sums` it is in: none without a position.
    terms: dict[str, tuple[Decimal, ...]]


def _gross_in_base(
    values: _ValuesInBase, bucket: tuple[str, str], members: Iterable[str]
) -> Decimal | None:
    """The summed magnitudes of the positions in ``bucket``, whose assets are ``members``.

    A position's value is rounded as money where it is converted, so the totals the
    book keeps in each currency do not say it. The values themselves are summed, and
    the sum kept while the rates stand still, with a position's term changed when the
    position is written.

    ``None`` when a pass has to say: a rate has moved since the last order, a sum is
    not one that is held exactly, the book has been written since. What is kept is
    changed where it is, and goes on from the newest book alone.

    Raises:
        PortfolioError: If a rate is missing, or not to be used at the instant.
        decimal.Inexact: If a sum cannot be held exactly.
        decimal.InvalidOperation: If a value is not a finite number.
    """

    book = values._book
    groups, positions = book.groups, book._positions
    if groups is None or marked(positions) is None:
        return None
    rates = {
        currency: _valued_at(values, currency)
        for currency in book.currencies
        if currency != values._base
    }
    before = kept_since(positions, _BUCKETS)
    if before is None or before[0].groups is not groups or before[0].rates != rates:
        keep(positions, _BUCKETS, _Buckets(groups, rates, {}, {}))
        return None
    kept: _Buckets = before[0]

    def term(asset_id: str) -> tuple[Decimal, ...]:
        return (values[asset_id].copy_abs(),) if asset_id in book else ()

    for asset_id in dict.fromkeys(before[1]):
        counted = [each for each in groups.keys.get(asset_id, ()) if each in kept.sums]
        if counted:  # and otherwise it is read with its bucket
            now, was = term(asset_id), kept.terms[asset_id]
            kept.sums.update([(each, kept.sums[each].moved(was, now)) for each in counted])
            kept.terms[asset_id] = now
    if bucket not in kept.sums:
        found = {asset_id: term(asset_id) for asset_id in members}
        kept.sums[bucket] = _NOTHING.moved((), (one for each in found.values() for one in each))
        kept.terms.update(found)
    keep(positions, _BUCKETS, kept)
    return kept.sums[bucket].added_to(_ZERO)
