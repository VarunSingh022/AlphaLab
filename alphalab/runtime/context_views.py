"""Read-only views the pipeline hands a strategy through its context.

`StrategyContext` has existed since v0.10.0 with nine fields, six of whose
supporting protocols declare no methods at all, and every construction site in
the repository passed ``object()`` for them. A strategy could observe the event
handed to its hook and nothing else -- not its position, not its cash, not its
own orders, not the price it was about to be marked at. ADR-0026 settles what it
sees and who assembles it; this module is the "what".

Every view here is a **reference** to state the pipeline already holds. Nothing
is copied, nothing is recomputed, and no view owns a fact: if
:class:`~alphalab.portfolio.engine.PortfolioState` says a position is 15 units,
:class:`PortfolioView` cannot say otherwise, because it *is* that state. That is
ADR-0026 decision 1, and it is what stops a context becoming a second source of
truth.

Immutability, and why a frozen dataclass is not enough
------------------------------------------------------
The states these views wrap are immutable at the top level and are **not**
immutable all the way down: ``PortfolioState.positions``, ``CashLedger.balances``
and ``CashLedger.reserved`` are typed ``Mapping`` and are plain ``dict`` at
runtime, as is ``ExecutionPipelineState.market_prices``. Handing one out
directly would give a strategy a live, writable handle on pipeline state through
a field documented as read-only.

Every mapping this module returns is therefore wrapped in
:class:`types.MappingProxyType`, which is O(1) and copies nothing, and every
sequence is a ``tuple``. ``MarketState.latest_*`` and
``AllocationState.contributions`` are already :class:`PersistentMap` and need no
wrapping. See ADR-0026 decision 5.

Order attribution, and the index that looks right and is not
------------------------------------------------------------
:meth:`~alphalab.oms.book.OrderBook.orders_for_strategy` exists, is public, and
answers ``()`` for every order the execution path produces. ADR-0015 decision 4
settled that a netted order declares no owning strategy -- ``MOMENTUM`` wanting
``+60`` and ``MEANREV`` wanting ``+40`` produce one ``BUY 100``, and a
single-valued index cannot describe it. Attribution lives in
``AllocationState.contributions``, keyed by order id, and that is what
:func:`order_shares_by_strategy` reads.

Two consequences, both stated rather than worked around:

* A strategy sees its **share** of an order, never sole ownership. An order
  carrying two contributions appears in both strategies' views, with different
  quantities and no claim of exclusivity.
* The view covers **live** orders only. ADR-0021 retires a contribution when its
  order reaches a terminal state, so a filled or cancelled order leaves the view
  and its history is not available here.

The orders are shown in the order they were placed, which is the OMS's to say
(v4.4, V44-F35): the ledger is written as a JSON object, whose keys are sorted,
so a restored run read from it saw its orders in another order than the run it
was captured from. And a view is read from the run's state when a strategy first
asks it something, so a record costs nothing for the orders nobody asks about.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Protocol

from alphalab.allocation.alternatives import _ONE_OF
from alphalab.allocation.state import AllocationState
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import slot_init
from alphalab.core.contribution import split_by_contribution
from alphalab.execution.auction import AuctionReopening
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.controls import (
    AuctionIndication,
    AuctionInterest,
    DeliveredAuction,
    DeliveredControl,
    KnownControls,
    PublishedAuction,
    ShortSalePrice,
    TradingControls,
    published,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.instrument.terms import OptionTerms
from alphalab.market.bar import Bar
from alphalab.market.depth import RestingOrder
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.state import MarketState
from alphalab.market.tick import Tick
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.state import OMSState
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.account import Account
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.fx_margin import FxMarginPosition
from alphalab.portfolio.position import Position
from alphalab.risk.exposure import ExposureStatus
from alphalab.risk.limits import RiskLimits
from alphalab.risk.margin import MarginStatus
from alphalab.risk.state import RiskState
from alphalab.risk.surfaces import ObservedSurface, select
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM
from alphalab.runtime.exceptions import HistoryNotRetainedError, RuntimeValidationError
from alphalab.strategy.context import HoldingsProtocol, NoHoldings

if TYPE_CHECKING:
    from alphalab.runtime._pipeline.model import MarginPosition

__all__ = [
    "CapitalView",
    "HistoryView",
    "HoldingsView",
    "MarketView",
    "OrderShare",
    "OrderView",
    "PortfolioView",
    "ResultsView",
    "RiskView",
    "UniverseView",
    "order_shares_by_strategy",
]

_EMPTY_DECIMALS: Mapping[str, Decimal] = MappingProxyType({})
_NO_SHARES: Mapping[str, tuple[OrderShare, ...]] = MappingProxyType({})


# ---------------------------------------------------------------------------
# Holdings
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HoldingsView:
    """This strategy's own position per asset, as allocation measures its targets (v4.3).

    Read from ``AllocationState.strategy_positions``: the strategy's share of
    every fill of an order it contributed to (ledger FEA-001), restated by a
    split, a stock dividend or an issuer's exchange as the account's position
    is (ACC-006, FUT-021) -- which is why a strategy that keeps its own book
    from its fills alone drifts from it. ``positions`` is ``None`` for a run
    whose positions were never recorded -- one upgraded from before v3.11 --
    and :attr:`available` then says so.
    """

    _positions: Mapping[str, Decimal] | None

    @property
    def available(self) -> bool:
        return self._positions is not None

    def __bool__(self) -> bool:
        # Whether any position is held: the first non-zero ends the search, where
        # items() would sort them all.
        return self._positions is not None and any(self._positions.values())

    def quantity(self, asset_id: str) -> Decimal:
        if self._positions is None:
            return Decimal("0")
        return self._positions.get(asset_id, Decimal("0"))

    def items(self) -> tuple[tuple[str, Decimal], ...]:
        if self._positions is None:
            return ()
        return tuple(sorted((asset, held) for asset, held in self._positions.items() if held))


# ---------------------------------------------------------------------------
# Capital
# ---------------------------------------------------------------------------

_HOLDS_NOTHING: Mapping[str, Decimal] = MappingProxyType({})


@slot_init
@dataclass(frozen=True, slots=True)
class CapitalView:
    """One strategy's capital, and each member's for the strategy that divides it (v4.4, ADR-0096).

    Read from ``AllocationState.budget`` as it stands: the amount
    :meth:`~alphalab.allocation.budget.CapitalBudget.available_strategy_capital`
    sizes the strategy's target weights against. Its members are the strategies the
    budget states an amount for, in the order of their ids, and only the budget's
    allocator is told of them.
    """

    _allocation: AllocationState
    _strategy_id: str

    @property
    def available(self) -> bool:
        return True

    @property
    def amount(self) -> Decimal:
        return self._allocation.budget.available_strategy_capital(self._strategy_id)

    @property
    def members(self) -> tuple[str, ...]:
        budget = self._allocation.budget
        if budget.allocator != self._strategy_id:
            return ()
        return tuple(sorted(budget.strategy_budgets))

    def of(self, strategy_id: str) -> Decimal | None:
        budget = self._allocation.budget
        if budget.allocator != self._strategy_id:
            return None
        return budget.strategy_budgets.get(strategy_id)

    def holdings(self, strategy_id: str) -> HoldingsProtocol:
        if self.of(strategy_id) is None:
            return NoHoldings()
        positions = self._allocation.strategy_positions
        return HoldingsView(
            None if positions is None else positions.get(strategy_id, _HOLDS_NOTHING)
        )


@slot_init
@dataclass(frozen=True, slots=True)
class ResultsView:
    """What one strategy has made, and each member for the one that divides the capital (v4.5).

    Worked out when it is asked for, from ``AllocationState.strategy_results``, what the
    strategy holds and the run's prices and rates (ADR-0134).
    """

    _allocation: AllocationState
    _strategy_id: str
    #: What a strategy has made; ``None`` for a run that does not keep it.
    _made: Callable[[str], Decimal | None] | None

    @property
    def available(self) -> bool:
        return self._made is not None

    def __bool__(self) -> bool:
        return self._made is not None

    @property
    def made(self) -> Decimal | None:
        return None if self._made is None else self._made(self._strategy_id)

    def of(self, strategy_id: str) -> Decimal | None:
        budget = self._allocation.budget
        if (
            self._made is None
            or budget.allocator != self._strategy_id
            or strategy_id not in budget.strategy_budgets
        ):
            return None
        return self._made(strategy_id)


# ---------------------------------------------------------------------------
# Portfolio
# ---------------------------------------------------------------------------


@slot_init
@dataclass(frozen=True, slots=True)
class PortfolioView:
    """The marked portfolio, as of the event being dispatched.

    Wraps the ``PortfolioState`` produced by
    :meth:`~alphalab.portfolio.engine.PortfolioEngine.update_market_prices` for
    *this* event, so a position's ``market_price`` is the price the run is
    marking at now and not the previous event's. See ADR-0026 decision 3.

    Unrealized P&L and equity are deliberately absent: they are derived by
    :class:`~alphalab.portfolio.valuation.PortfolioValuation`, which refuses a
    book it cannot express in one currency (ADR-0020), and a view that computed
    them itself would be the second source of truth decision 1 forbids.
    """

    _state: PortfolioState
    #: What of an asset was bought too recently to be sold; ``None`` where nothing is held back.
    _held_back: Callable[[str], Decimal] | None = None

    @property
    def account(self) -> Account:
        return self._state.account

    @property
    def positions(self) -> Mapping[str, Position]:
        """Marked positions by ``asset_id``. Read-only; assignment raises."""

        return MappingProxyType(dict(self._state.positions))

    def position(self, asset_id: str) -> Position | None:
        """This strategy's book for one asset, or ``None`` when flat.

        ``None`` is a real answer -- the run holds nothing in this asset -- and
        not a substituted placeholder.
        """

        return self._state.positions.get(asset_id)

    def quantity(self, asset_id: str) -> Decimal:
        """Signed position size, zero when flat."""

        position = self._state.positions.get(asset_id)
        return Decimal("0") if position is None else position.quantity

    def sellable(self, asset_id: str) -> Decimal:
        """The units held long, less what was bought too recently to be sold; zero when none.

        Its venue says how recently, by the instrument's ``resale`` (v4.5, ADR-0105); an
        instrument that states none may be sold whole. What is working to be sold already is
        among them: it is in ``context.orders``. Worked out when read.

        Raises:
            RuntimeValidationError: If the venue's calendar, which the days are counted by, is
                not declared.
        """

        held = max(Decimal("0"), self.quantity(asset_id))
        if not held or self._held_back is None:
            return held
        return max(Decimal("0"), ACCOUNTING_CONTEXT.subtract(held, self._held_back(asset_id)))

    def cash(self, currency: str) -> Decimal:
        """Settled cash balance in ``currency``."""

        return self._state.cash.balance(currency)

    def available_cash(self, currency: str) -> Decimal:
        """Cash not held against an outstanding reservation."""

        return self._state.cash.available_cash(currency)

    @property
    def balances(self) -> Mapping[str, Decimal]:
        return MappingProxyType(dict(self._state.cash.balances))

    @property
    def reserved(self) -> Mapping[str, Decimal]:
        return MappingProxyType(dict(self._state.cash.reserved))

    @property
    def realized_pnl(self) -> Mapping[str, Decimal]:
        """Realized P&L keyed by settlement currency (ADR-0035)."""

        return MappingProxyType(dict(self._state.realized_pnl))

    @property
    def commission_paid(self) -> Mapping[str, Decimal]:
        """Commission expensed, keyed by settlement currency."""

        return MappingProxyType(dict(self._state.commission_paid))

    def realized_pnl_in(self, currency: str) -> Decimal:
        """Realized P&L settled in ``currency``; zero if none was."""

        return self._state.realized_pnl.of(currency)

    def commission_paid_in(self, currency: str) -> Decimal:
        """Commission expensed in ``currency``; zero if none was."""

        return self._state.commission_paid.of(currency)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OrderShare:
    """One live order, and this strategy's attributable share of it.

    ``quantity`` is the strategy's own signed contribution as the sizing model
    produced it, *before* netting -- it is not what executed, and it is not the
    order's quantity. ``order.quantity`` is the netted total, which may belong to
    several strategies at once.

    Attributes:
        order: The OMS order, frozen and canonical.
        quantity: This strategy's signed contribution, in the asset's units.
        remaining: Its share of what the order has left to trade, signed, divided as the
            order's fills are (v4.4): what allocation counts toward its targets.
            ``None`` for a share built without it.
        tags: What this strategy called each of its requests the order is for (v4.5,
            ADR-0125).
    """

    order: OMSOrder
    quantity: Decimal
    remaining: Decimal | None = None
    tags: tuple[str, ...] = ()

    @property
    def asset_id(self) -> str:
        return self.order.asset_id

    @property
    def is_sole_contributor(self) -> bool:
        """Whether this strategy's share is the whole order.

        A strategy that wants to reason about "my order" rather than "my share
        of an order" has to ask, because the honest default is that it does not
        know.
        """

        return self.quantity == self.order.quantity

    @property
    def order_id(self) -> str:
        """The order's id, as ``on_order`` gives it and a cancel or an amend names it (v4.4)."""

        return order_text(self.order.order_id)

    @property
    def one_of(self) -> str | None:
        """What the order is one of several alternatives for, as its terms named it (ADR-0099)."""

        return self.order.metadata.get(_ONE_OF)


class _WorkingOrders:
    """The orders one event finds working, and which strategies asked for each.

    What every context built for the event reads its strategy's orders from, when
    the strategy asks: a run with thousands of orders resting reads the ones a
    strategy looks at, not all of them on every record.
    """

    __slots__ = ("_allocation", "_oms", "_shares", "any")

    def __init__(self, oms: OMSState, allocation: AllocationState) -> None:
        self._oms = oms
        self._allocation = allocation
        self._shares: Mapping[str, tuple[OrderShare, ...]] | None = None
        #: Whether any order is working for a strategy. None is, on most records of
        #: a run whose orders fill in the step that places them.
        self.any = bool(allocation.contributions)

    def shares(self, strategy_id: str) -> tuple[OrderShare, ...]:
        """``strategy_id``'s share of every order, indexed once for all who ask."""

        if self._shares is None:
            self._shares = order_shares_by_strategy(self._oms, self._allocation)
        return self._shares.get(strategy_id, ())

    def shares_in(self, strategy_id: str, asset_id: str) -> tuple[OrderShare, ...]:
        """``strategy_id``'s share of the orders in one asset, read from those alone."""

        working = self._oms.working_orders_for(asset_id)
        return tuple(
            share
            for owner, share in _shares_of(self._oms, self._allocation, working)
            if owner == strategy_id
        )


class _ReadWhenAsked:
    """The slots of a view over a run's state: whose orders, among which."""

    __slots__ = ("_strategy_id", "_working")

    _strategy_id: str
    _working: _WorkingOrders


@slot_init
@dataclass(frozen=True, slots=True)
class OrderView(_ReadWhenAsked):
    """This strategy's live working orders, in the order they were placed, and nothing else.

    A query surface only. There is no ``submit``, ``cancel``, ``replace`` or
    ``modify`` here and there must never be: the only way an effect leaves a
    strategy is the ``Iterable[Intent]`` its hook returns, which is what keeps
    one audited channel for "a strategy wants something to happen" (ADR-0026
    decision 5).

    Shows no other strategy's orders, so isolation is structural rather than a
    rule callers are trusted to follow.

    The view a run hands its strategy reads the run's state as the event left it,
    when first asked, and answers :meth:`for_asset` and :meth:`net_quantity` from
    the orders in that asset alone (v4.4). It says what a view built from the
    same shares does, however long it is kept.
    """

    shares: tuple[OrderShare, ...] = ()

    @staticmethod
    def _over(working: _WorkingOrders, strategy_id: str) -> OrderView:
        """The view of ``strategy_id``'s orders among ``working``, read when asked."""

        if not working.any:
            return _NO_ORDERS
        view = _new(OrderView)
        _set_working(view, working)
        _set_strategy_id(view, strategy_id)
        return view

    if not TYPE_CHECKING:  # hidden from a type checker, which a misspelt name should fail

        def __getattr__(self, name: str) -> Any:
            # Asked only for a slot not yet written: the shares of a view over a
            # run's state, read from it once and then kept.
            if name != "shares":
                raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")
            shares = self._working.shares(self._strategy_id)
            object.__setattr__(self, "shares", shares)
            return shares

    def __iter__(self) -> Iterator[OrderShare]:
        return iter(self.shares)

    def __len__(self) -> int:
        return len(self.shares)

    def __bool__(self) -> bool:
        return bool(self.shares)

    def for_asset(self, asset_id: str) -> tuple[OrderShare, ...]:
        """This strategy's live shares in one asset."""

        working: _WorkingOrders | None = getattr(self, "_working", None)
        if working is not None:
            return working.shares_in(self._strategy_id, asset_id)
        return tuple(share for share in self.shares if share.order.asset_id == asset_id)

    def net_quantity(self, asset_id: str) -> Decimal:
        """This strategy's signed working quantity in one asset.

        The number a strategy needs to answer "have I already asked for this?"
        without keeping its own copy -- which is the copy most likely to desync
        across a restore (ADR-0026 decision 9). What is left of each order: what has
        filled is in its position. Until v4.4 the whole of a half-filled order was
        counted, and a strategy that added its holdings to this had the filled part
        twice (V44-F62). Of a set of alternatives only the largest purchase and the
        largest sale are counted, as one at most trades (ADR-0099).
        """

        total = Decimal("0")
        sets: dict[str, tuple[Decimal, Decimal]] = {}
        for share in self.for_asset(asset_id):
            left = share.quantity if share.remaining is None else share.remaining
            name = share.one_of
            if name is None:
                total += left
                continue
            bought, sold = sets.get(name, (Decimal("0"), Decimal("0")))
            sets[name] = max(bought, left), min(sold, left)
        for bought, sold in sets.values():
            total += bought + sold
        return total


_new: Final = object.__new__
_set_working: Final = _ReadWhenAsked.__dict__["_working"].__set__
_set_strategy_id: Final = _ReadWhenAsked.__dict__["_strategy_id"].__set__

#: What a strategy sees when no order is working for anybody.
_NO_ORDERS: Final = OrderView()


def _shares_of(
    oms: OMSState, allocation: AllocationState, orders: Iterable[OrderId]
) -> Iterator[tuple[str, OrderShare]]:
    """Every strategy's share of each of ``orders``, working ones, order by order.

    One that no strategy asked for -- a margin call's, a buy-in's -- is nobody's
    to see. One the book does not hold open is skipped, whatever names it, so a
    view cannot outlive the order it describes.
    """

    book, ledger = oms.orders, allocation.contributions
    for order_id in orders:
        asked = ledger.get(str(order_id.value))
        if not asked or not book.contains(order_id):
            continue
        order = book.find(order_id)
        if order.is_open:
            left = order.remaining_quantity
            signed = left if order.side is OMSSide.BUY else -left
            parts = (
                {asked[0].strategy_id: signed}
                if len(asked) == 1
                else dict(split_by_contribution(signed, asked, _ATTRIBUTION_QUANTUM))
            )
            for contribution in asked:
                yield (
                    contribution.strategy_id,
                    OrderShare(
                        order,
                        contribution.quantity,
                        parts[contribution.strategy_id],
                        contribution.tags,
                    ),
                )


def order_shares_by_strategy(
    oms: OMSState, allocation: AllocationState
) -> Mapping[str, tuple[OrderShare, ...]]:
    """Index the live orders by the strategies that contributed to them.

    Each strategy's shares are in the order their orders were placed: the order
    of ``OMSState.active_orders``, which a capture keeps. Until v4.4 it was the
    contribution ledger's, which a capture writes as a JSON object, its keys
    sorted -- so a restored run showed a strategy its orders sorted by identifier,
    and one that took its first order to be its oldest acted differently from the
    run it was captured from (V44-F35).

    **The iteration runs over the working orders, never over the order book**,
    and that is a performance requirement rather than a stylistic choice:
    ``OrderBook.open_orders`` is bounded by every order the run has ever placed,
    because it filters the whole book on ``is_open``. Driving this loop from the
    book made a 4,000-event benchmark quadratic -- 3,770 events/sec fell to 721,
    and 4x the work cost 10.63x the time instead of 4.31x. Each order here is
    fetched by key from the book's :class:`PersistentMap`, which is O(1).

    A run does not call this for every event: what it hands a strategy is read
    when the strategy asks (:class:`OrderView`).
    """

    if not allocation.contributions:
        # ``__len__`` reads a stored size, where iterating the ledger would walk
        # every key it has held since it was last compacted.
        return _NO_SHARES
    collected: dict[str, list[OrderShare]] = {}
    for strategy_id, share in _shares_of(oms, allocation, oms.active_orders):
        collected.setdefault(strategy_id, []).append(share)
    return MappingProxyType(
        {strategy_id: tuple(shares) for strategy_id, shares in collected.items()}
    )


# ---------------------------------------------------------------------------
# Risk
# ---------------------------------------------------------------------------


class _MarginReader(Protocol):
    """Works out the account's margin at a hook's instant."""

    def account(self) -> MarginPosition | None: ...

    def dealers(self) -> tuple[FxMarginPosition, ...]: ...


@slot_init
@dataclass(frozen=True, slots=True)
class RiskView:
    """Risk headroom, from the state resynced immediately before dispatch.

    Visibility, never authority: enforcement stays with
    :class:`~alphalab.risk.engine.RiskEngine`, and nothing here can alter a
    limit. A strategy reads this to self-limit rather than to discover its
    limits through rejections.
    """

    _state: RiskState
    #: Reads the account's margin when asked; ``None`` where nothing declares any.
    _margins: _MarginReader | None = None

    @property
    def account_margin(self) -> MarginPosition | None:
        """What the account's positions on margin require now, or ``None`` where none is held.

        The very figures the run calls margin on, and judges an order that needs any by
        (v4.4, ADR-0097): its equity, the initial and maintenance requirements and each
        position's own part, by the terms its instrument declares or the account's margin
        model. ``excess`` is what new positions may require, ``lent`` what an order on
        margin may commit past the cash. Of the positions held: what the strategy's own
        working orders will require is ``context.orders``' to say. Worked out when read.

        :attr:`margin` stays what it was: gross exposure against net asset value, which
        the run's :class:`~alphalab.risk.limits.MarginLimit` bounds.

        Raises:
            PortfolioError: If a position's currency has no usable rate to the base.
        """

        return None if self._margins is None else self._margins.account()

    @property
    def dealer_margin(self) -> tuple[FxMarginPosition, ...]:
        """What each of the account's FX margin agreements requires now, and holds (ADR-0085).

        In the account's order of them; empty for an account that states none. Worked out
        when read.

        Raises:
            PortfolioError: If a deal's currency has no usable rate to its agreement's.
        """

        return () if self._margins is None else self._margins.dealers()

    @property
    def active_limits(self) -> RiskLimits:
        return self._state.active_limits

    def volatility_surface(
        self, underlying: str, source: str | None = None
    ) -> ObservedSurface | None:
        """The latest volatility surface delivered for ``underlying``, or ``None`` (FUT-039).

        Of the surfaces the run has received by now -- never one not yet
        known -- the one as of the latest instant, a revision preferred to what
        it revises; only ``source``'s, when named.
        """

        observed = self._state.surfaces.get(underlying, ())
        if source is not None:
            observed = tuple(o for o in observed if o.source == source)
        return select(observed, math.inf)

    @property
    def cash(self) -> Decimal:
        return self._state.cash

    @property
    def buying_power(self) -> Decimal:
        return self._state.buying_power

    @property
    def current_nav(self) -> Decimal:
        return self._state.current_nav

    @property
    def peak_nav(self) -> Decimal:
        return self._state.peak_nav

    @property
    def daily_loss(self) -> Decimal:
        return self._state.daily_loss

    @property
    def margin(self) -> MarginStatus:
        return self._state.margin

    @property
    def exposure(self) -> ExposureStatus:
        return self._state.exposure


# ---------------------------------------------------------------------------
# Market
# ---------------------------------------------------------------------------


class _FeedOrders(Mapping[str, RestingOrder]):
    """An order-by-order feed's resting orders, read through in the order of their ids.

    They are kept as they came, and come back from a saved run in the order of their ids.
    A strategy that goes through them must find the same in both, so it is shown the
    order that both can keep.
    """

    __slots__ = ("_orders",)

    def __init__(self, orders: Mapping[str, RestingOrder]) -> None:
        self._orders = orders

    def __getitem__(self, order_id: str) -> RestingOrder:
        return self._orders[order_id]

    def __len__(self) -> int:
        return len(self._orders)

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._orders))


@slot_init
@dataclass(frozen=True, slots=True)
class MarketView:
    """The market as of this event: latest indexes and the marking prices.

    Deliberately *not* a historical accessor. ``MarketState.history`` is in
    scope of the object this wraps and is not exposed, because a clock-bounded
    lookback needs a look-ahead guard enforced at construction and that is a
    release of its own (ADR-0026, non-goals).
    """

    _market: MarketState
    _prices: Mapping[str, Decimal] = field(default_factory=lambda: _EMPTY_DECIMALS)

    def quote(self, asset_id: str) -> Quote | None:
        return self._market.latest_quotes.get(asset_id)

    def tick(self, asset_id: str) -> Tick | None:
        return self._market.latest_ticks.get(asset_id)

    def book(self, asset_id: str) -> OrderBookSnapshot | None:
        """``asset_id``'s book as the depth records so far left it, or ``None`` (ADR-0070).

        Best level first on each side, as the replay validated it. It is what
        :class:`~alphalab.strategy.context.DepthViewProtocol` names: read from the
        market state this view already holds, so a context costs nothing more.
        """

        return self._market.latest_books.get(asset_id)

    def feed_orders(self, asset_id: str) -> Mapping[str, RestingOrder] | None:
        """The orders an order-by-order feed has resting in ``asset_id``, by its ids (ADR-0100).

        ``None`` for an asset no such feed has built a book of. What
        :class:`~alphalab.strategy.context.OrderFeedViewProtocol` names. Looked up by
        id at no cost that grows with the book, and read through in the order of the
        ids, whether or not the run was saved in between.
        """

        orders = self._market.depth_orders.get(asset_id)
        return None if orders is None else _FeedOrders(orders)

    def bar(self, asset_id: str) -> Bar | None:
        """The latest bar published for ``asset_id``, of whatever interval, or ``None``.

        The market engine keeps one latest bar per asset *and interval*, keyed
        ``"<asset_id>_<interval code>"`` (:func:`alphalab.market.views.latest_bar`
        reads one by both). Until v4.1.1 this looked the bare ``asset_id`` up in
        that index, which no key ever equals, so it returned ``None`` for every
        asset in every run since v2.10 -- a strategy reading its context's bars
        saw none, and no test read one. It now finds the asset's bars by their
        key and returns the most recent; of two closing at the same instant, the
        one covering the longer interval, which contains the other. Linear in the
        bars the market holds, as :attr:`prices` is in the prices.
        """

        prefix = f"{asset_id}_"
        latest: Bar | None = None
        for key, bar in self._market.latest_bars.items():
            if not key.startswith(prefix) or bar.asset_id != asset_id:
                continue
            if latest is None or _bar_order(bar) > _bar_order(latest):
                latest = bar
        return latest

    def price(self, asset_id: str) -> Decimal | None:
        """The price the run is marking this asset at, or ``None`` if unpriced.

        ``None`` is the same absence
        :class:`~alphalab.runtime.execution_pipeline.UnpricedAsset` records: the
        run has never seen a price for this asset, which is a fact rather than a
        missing value.
        """

        return self._prices.get(asset_id)

    @property
    def prices(self) -> Mapping[str, Decimal]:
        return MappingProxyType(dict(self._prices))

    @property
    def assets(self) -> Sequence[str]:
        """Assets the run has priced, in sorted order for determinism."""

        return tuple(sorted(self._prices))


def _bar_order(bar: Bar) -> tuple[float, float]:
    """Latest first, then the longer interval; a month-counted interval is the longest."""

    seconds = bar.timeframe.seconds
    return (bar.timestamp, float("inf") if seconds is None else seconds)


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


def _quote_of(event: MarketEvent) -> Quote | None:
    """The quote this event carries, or ``None`` if it carries none."""

    return event.quote if isinstance(event, QuoteReceived) else None


def _bar_of(event: MarketEvent) -> Bar | None:
    """The bar this event carries, or ``None`` if it carries none."""

    return event.bar if isinstance(event, BarClosed) else None


def _tick_of(event: MarketEvent) -> Tick | None:
    """The trade print this event carries, or ``None`` if it carries none.

    ``TickReceived`` and ``TradeReceived`` carry the same payload and both mean
    a trade printed, so one accessor answers for both and a caller's ``limit``
    bounds the combined result rather than each type separately.
    """

    return event.tick if isinstance(event, TickReceived | TradeReceived) else None


@slot_init
@dataclass(frozen=True, slots=True)
class HistoryView:
    """What the run has already seen, bounded so a strategy cannot see ahead.

    ADR-0026 deferred this field with a precise reason: it "requires a
    clock-bounded accessor whose bound is enforced at construction, plus a
    look-ahead regression suite". Both are here.

    Look-ahead safety, twice over
    -----------------------------
    The guarantee rests on a structural fact first and a check second, and the
    structural one is what makes it trustworthy:

    * :attr:`~alphalab.market.state.MarketState.history` is an
      :class:`~alphalab.common.append_log.AppendOnlyLog` of events that have
      *already been published*. The context is assembled after publishing the
      current event and before dispatching it, so a future event is not merely
      filtered out -- it does not exist in the log yet. There is nothing to leak.
    * Every accessor nevertheless refuses an event later than :attr:`as_of`. A
      view is only as good as its weakest guarantee, and a filter that can be
      tested is better than an invariant that can only be argued.

    :attr:`as_of` is the **event's** timestamp, taken from the record being
    dispatched, and never a wall clock. That is what makes a backtest and a live
    session bound history identically, and it is the authoritative time semantic
    in the context: ``clock`` stays the caller's (ADR-0026 decision 2), because
    what needs to be right here is the look-ahead bound, not who owns a clock.

    Cost, and where it falls
    ------------------------
    **Constructing this is O(1)** -- two references, no scan, no copy -- which is
    what ADR-0026 decision 7 requires of a context, and a strategy that never
    asks for history pays nothing at all.

    Reading it costs what it returns. Each accessor walks the log *backwards*
    and stops as soon as it has ``limit`` matches, so ``bars(asset, 20)`` is O(20)
    in the common case rather than O(history). Asking without a limit walks the
    whole log, and a strategy doing that on every event makes its own run
    quadratic in its own length -- a real cost, stated here rather than hidden,
    and avoided by passing a limit.

    Nothing is indexed per asset. An index would be a second structure for the
    market engine to keep true, paid for on every publish by every run, to speed
    up a call many strategies never make.

    A bounded window (v3.12)
    ------------------------
    A run whose :class:`~alphalab.runtime.retention.RetentionPolicy` bounds
    market history gives this view a :attr:`window`: it reads only the newest
    ``window`` events, however many the log holds at that moment, so what a
    strategy sees does not depend on when the log was last trimmed. An answer
    that would need an event outside the window -- ``limit`` matches not found
    within it, or no ``limit`` at all, while older events exist -- is refused
    with :class:`~alphalab.runtime.exceptions.HistoryNotRetainedError` rather
    than shortened: a short answer would read as "not enough history yet"
    (ledger PRF-004).
    """

    _market: MarketState
    #: The instant this view is bounded at: the timestamp of the event being
    #: dispatched. Nothing at or before it is hidden; nothing after it is
    #: reachable.
    as_of: float
    #: How many of the newest market events this view reads, or ``None`` for
    #: every one the run kept -- the policy's ``market_history``.
    window: int | None = None

    @property
    def visible(self) -> int:
        """How many market events this view can read: its window, or the whole log."""

        size = len(self._market.history)
        return size if self.window is None else min(self.window, size)

    @property
    def complete(self) -> bool:
        """Whether this view reaches the run's first event -- nothing older was dropped."""

        history = self._market.history
        return history.dropped == 0 and self.visible == len(history)

    def _collect[T: Quote | Bar | Tick](
        self, pick: Callable[[MarketEvent], T | None], asset_id: str, limit: int | None
    ) -> tuple[T, ...]:
        """Backwards over the log, collecting matches until ``limit`` is reached.

        ``pick`` names both the event type and the payload to take from it, so
        the walk stays one loop and each accessor stays typed in its own payload.

        Returned oldest-first, because that is the order an indicator consumes.
        The reversal is over what was collected, not over the log.
        """

        collected: list[T] = []
        remaining = self.visible
        for event in reversed(self._market.history):
            if remaining == 0:
                break
            remaining -= 1
            payload = pick(event)
            if payload is None or payload.asset_id != asset_id:
                continue
            # The look-ahead bound. Belt-and-braces beside the structural fact
            # that the log holds only already-published events -- see the class
            # docstring.
            if payload.timestamp > self.as_of:
                continue
            collected.append(payload)
            if limit is not None and len(collected) >= limit:
                break
        if (limit is None or len(collected) < limit) and not self.complete:
            history = self._market.history
            wanted = "every one" if limit is None else f"{limit}"
            raise HistoryNotRetainedError(
                f"Asked for {wanted} of {asset_id!r}'s history and found {len(collected)} in "
                f"the {self.visible} newest market events this run keeps; "
                f"{history.dropped + len(history) - self.visible} older events are outside "
                "the retention window (RetentionPolicy.market_history). A shorter answer would "
                "read as too little history, so none is given: ask for what the window holds, "
                "or keep more."
            )
        collected.reverse()
        return tuple(collected)

    def quotes(self, asset_id: str, limit: int | None = None) -> tuple[Quote, ...]:
        """Quotes seen for ``asset_id`` up to :attr:`as_of`, oldest first.

        ``limit`` keeps the most recent ``limit`` of them, which is the shape an
        indicator wants and the one that does not walk the whole run.
        """

        return self._collect(_quote_of, asset_id, limit)

    def bars(self, asset_id: str, limit: int | None = None) -> tuple[Bar, ...]:
        """Bars closed for ``asset_id`` up to :attr:`as_of`, oldest first."""

        return self._collect(_bar_of, asset_id, limit)

    def ticks(self, asset_id: str, limit: int | None = None) -> tuple[Tick, ...]:
        """Trade prints seen for ``asset_id`` up to :attr:`as_of`, oldest first.

        Covers both :class:`~alphalab.market.events.TickReceived` and
        :class:`~alphalab.market.events.TradeReceived`, which carry the same
        payload and both mean "a trade printed". One walk, not two, so the
        ``limit`` bounds the whole result rather than each event type
        separately.
        """

        return self._collect(_tick_of, asset_id, limit)

    def __len__(self) -> int:
        """How many events are visible at :attr:`as_of`.

        Walks the log, and is here so a strategy can ask "has anything happened
        yet" without asking for the events themselves.
        """

        visible = self.visible
        history = self._market.history
        return sum(
            1 for event in history[len(history) - visible :] if event.timestamp <= self.as_of
        )

    def __bool__(self) -> bool:
        return len(self) > 0


# ---------------------------------------------------------------------------
# Universe
# ---------------------------------------------------------------------------


def _announced_terms(record: InstrumentRecord, as_of: float) -> InstrumentRecord:
    """``record`` with its contract adjustments only as far as announced by ``as_of`` (FUT-024)."""

    terms = record.terms
    if not isinstance(terms, OptionTerms) or not any(
        a.announced_at is not None and a.announced_at > as_of for a in terms.adjustments
    ):
        return record
    known = tuple(a for a in terms.adjustments if a.announced_at is None or a.announced_at <= as_of)
    return replace(record, terms=replace(terms, adjustments=known))


@slot_init
@dataclass(frozen=True, slots=True)
class UniverseView:
    """The instruments this run may trade, as its registry declares them.

    ADR-0026 deferred this field because it "requires deciding whether
    membership is configuration, instrument-registry state, or a risk control. A
    semantic decision, not a wiring one."

    **The decision is the instrument registry**, and the reason is that the
    alternatives would each invent an authority AlphaLab already has. ADR-0016
    makes :class:`~alphalab.instrument.registry.InstrumentRegistry` the authority
    on what an instrument *is*; it is already on
    :attr:`~alphalab.runtime.execution_pipeline.ExecutionPipelineConfig.instruments`,
    already read-only, and already the thing that decides whether an asset id
    names a real instrument. A separate universe list would be a second place to
    declare membership and a second thing to keep true, and a risk control would
    make "what exists" depend on "what is currently permitted".

    What an empty universe means
    ----------------------------
    ``instruments`` is optional and a run without one is fully supported. Such a
    run's universe is **empty**, and :attr:`configured` says why: the registry is
    absent, not the registry is empty. Substituting the assets the run happens to
    have priced would answer a different question -- "what have I seen a price
    for" is :attr:`~MarketView.assets`, and giving it this name would make two
    concepts one word.

    Cost
    ----
    Constructing this is O(1): it holds a reference to the registry the config
    already carries and copies nothing. :meth:`__contains__`,
    :meth:`instrument` and :meth:`sector` are keyed lookups.
    """

    _registry: InstrumentRegistry | None
    _as_of: float | None = None
    #: Each instrument's last reopening auction (FUT-033): one extended is
    #: halted until it is held again.
    _reopened: Mapping[str, AuctionReopening] = field(default_factory=dict)
    #: What the venues published of their auctions during the run (FUT-043).
    _delivered: Mapping[str, tuple[DeliveredAuction, ...]] = field(default_factory=dict)
    #: The halts, bands and references announced during the run (FUT-044).
    _controls: tuple[DeliveredControl, ...] = ()

    def _known(self) -> TradingControls | KnownControls | None:
        """The declared controls, with what was delivered (FUT-044): read as of the view."""

        declared = None if self._registry is None else self._registry.controls
        if not self._controls:
            return declared
        return KnownControls(declared, self._controls)

    def halted(self, asset_id: str) -> bool:
        """Whether ``asset_id`` is halted now, by its venue's halts (FUT-020, FUT-044).

        Declared before the run, or announced during it and known by now. Now
        only: when a halt ends is the venue's announcement to come, and not a
        strategy's to read before it is made.
        """

        controls = self._known()
        if controls is None or self._as_of is None:
            return False
        if self._reopened:
            # An auction extended past its price band is a halt until it is
            # held again (FUT-033).
            held = self._reopened.get(asset_id)
            if held is not None and held.extended_to is not None and self._as_of < held.extended_to:
                return True
        record = self._registry.record_for(asset_id) if self._registry is not None else None
        venue = "" if record is None else record.exchange
        return controls.halt(asset_id, venue, self._as_of) is not None

    def auction(self, asset_id: str) -> PublishedAuction | None:
        """What the venue has published of ``asset_id``'s auction yet to be held (FUT-040).

        ``None`` unless an auction is pending now: a halt reopening by auction
        in force, one ended whose auction the run has not yet held -- at the
        instrument's first event after it -- or one extended (FUT-033) and not
        yet held again. Then the
        book and the indication last published since the halt began, as of now;
        never the uncross the run will compute, nor anything published later.
        """

        controls = None if self._registry is None else self._registry.controls
        if controls is None or self._as_of is None or not controls.auctions:
            return None
        now = self._as_of
        record = self._registry.record_for(asset_id) if self._registry is not None else None
        venue = "" if record is None else record.exchange
        halt = controls.halt(asset_id, venue, now)
        extended_to = None
        if halt is None or not halt.auction:
            ended = controls.reopened_by_auction(asset_id, venue, now)
            held = self._reopened.get(asset_id)
            if ended is None:
                return None
            if held is not None and held.halt_end == ended.end:
                if held.extended_to is None:
                    return None
                # Extended, and pending until held again at the instrument's
                # first event from extended_to -- however long after it that is.
                extended_to = held.extended_to
            halt = ended
        delivered = self._delivered.get(asset_id, ())
        return PublishedAuction(
            asset_id,
            now,
            halt.start,
            published(
                controls.auction_book(asset_id, halt.start, now),
                delivered, AuctionInterest, halt.start, now,
            ),
            published(
                controls.indication(asset_id, halt.start, now),
                delivered, AuctionIndication, halt.start, now,
            ),
            extended_to,
        )  # fmt: skip

    def reopening(self, asset_id: str) -> AuctionReopening | None:
        """``asset_id``'s last reopening auction, as the run held it, or ``None`` (FUT-043).

        Its price, matched volume and imbalance, or why nothing crossed, and
        an extension's instant: the venue's result, published when the auction
        was held -- so never before. An auction still pending is
        :meth:`auction`'s.
        """

        return self._reopened.get(asset_id)

    def price_band(self, asset_id: str) -> tuple[Decimal, Decimal] | None:
        """The limit down and up in force for ``asset_id`` now, or ``None`` (FUT-020, FUT-044)."""

        controls = self._known()
        if controls is None or self._as_of is None:
            return None
        record = self._registry.record_for(asset_id) if self._registry is not None else None
        band = controls.band(asset_id, self._as_of, None if record is None else record.tick)
        return None if band is None else (band.lower, band.upper)

    def short_sale_price(self, asset_id: str) -> ShortSalePrice | None:
        """What ``asset_id``'s venue asks of a short sale's price now, or ``None`` (ADR-0105).

        By the tests declared before the run, and those announced during it and known by
        now. When one lapses is not said: a halt's end is not either.
        """

        controls = self._known()
        if controls is None or self._as_of is None:
            return None
        test = controls.short_sale_test(asset_id, self._as_of)
        return None if test is None else test.price

    def borrow(self, asset_id: str) -> tuple[Decimal | None, Decimal] | None:
        """What a lender offers on ``asset_id`` now: units available and the fee rate.

        ``None`` when the instrument declares no borrow terms -- it is shorted as
        the run allows, at no fee. Otherwise the entry in effect now, the units
        ``None`` where the lender states no limit; before the first entry takes
        effect nothing is available, ``(0, 0)``, as the execution path reads it
        (FUT-018). Never a later entry: what a lender will offer is its to state.
        A view with no instant has no "now", and answers ``None``.
        """

        record = self.instrument(asset_id)
        if record is None or record.borrow is None or self._as_of is None:
            return None
        # The view's terms end at the entry in effect now, or the stand-in for
        # none yet -- see instrument().
        entry = record.borrow.entries[-1]
        return (entry.available, entry.annual_rate)

    @property
    def configured(self) -> bool:
        """Whether this run has an instrument registry at all.

        Distinguishes "no universe was declared" from "the declared universe is
        empty", which are different facts and would otherwise both read as zero
        instruments.
        """

        return self._registry is not None

    @property
    def assets(self) -> tuple[str, ...]:
        """Every registered ``asset_id``, in registration order."""

        if self._registry is None:
            return ()
        return tuple(self._registry.instruments)

    def members(self, universe: str, at: float) -> frozenset[str]:
        """The assets in the historical universe ``universe`` at ``at``, as known now (ADR-0059).

        Known now: only the membership changes announced by this context's own
        instant are read, so a strategy never sees a change before it is
        announced. ``at`` may be past, present or future: a future instant
        reads the changes already announced for it. A run with no registry has
        no universe, and answers none, as :attr:`configured` says.

        Raises:
            RuntimeValidationError: If the registry carries no historical
                universe of that name -- it is refused, not answered with every
                instrument -- or this view has no instant to read it as of.
        """

        if self._registry is None:
            return frozenset()
        history = self._registry.universes.get(universe)
        if history is None:
            carried = ", ".join(sorted(self._registry.universes)) or "none"
            raise RuntimeValidationError(
                f"The registry carries no historical universe {universe!r} (it carries "
                f"{carried}). Membership is refused rather than answered with every "
                "instrument, which is today's survivors applied to the past."
            )
        if self._as_of is None:
            raise RuntimeValidationError(
                "This universe view has no instant, so there is no 'known now' to read "
                "membership as of."
            )
        return history.members(at, as_of=self._as_of)

    def __contains__(self, asset_id: object) -> bool:
        """Whether ``asset_id`` names an instrument this run's registry declares."""

        if self._registry is None or not isinstance(asset_id, str):
            return False
        return self._registry.record_for(asset_id) is not None

    def __iter__(self) -> Iterator[str]:
        return iter(self.assets)

    def __len__(self) -> int:
        return 0 if self._registry is None else len(self._registry.instruments)

    def __bool__(self) -> bool:
        return len(self) > 0

    def instrument(self, asset_id: str) -> InstrumentRecord | None:
        """What ``asset_id`` is -- symbol, type, exchange, currency, sector.

        ``None`` when unregistered, or when the run has no registry. The
        registry's own
        :meth:`~alphalab.instrument.registry.InstrumentRegistry.record_for`,
        which answers ``None`` rather than raising, so a strategy asking about an
        instrument it does not have is not an error.

        Its borrow terms are those in effect by now: a lender's later entries --
        a rate it will raise, a recall it will make -- are dated inputs the run
        applies at their instants, not facts a strategy can read before them
        (FUT-018). A record declaring none, and every other field, is the
        registry's as declared.
        """

        record = None if self._registry is None else self._registry.record_for(asset_id)
        if record is None or self._as_of is None:
            return record
        record = _announced_terms(record, self._as_of)
        if record.borrow is None:
            return record
        terms = record.borrow
        known = tuple(e for e in terms.entries if e.effective_at <= self._as_of)
        if len(known) == len(terms.entries):
            return record
        # Before the first entry the lender has stated nothing yet: the view
        # says so as the execution path reads it, nothing available from now.
        stated = known or (BorrowAvailability(self._as_of, Decimal("0"), Decimal("0")),)
        return replace(record, borrow=BorrowTerms(stated, terms.day_count))

    def sector(self, asset_id: str) -> str | None:
        """The sector ``asset_id`` is currently classified as, or ``None``.

        The security master reaching the strategy boundary. ``None`` covers
        unregistered, unclassified and no-registry alike -- the v2.6 "absent, not
        fabricated" rule, and the same absence
        :attr:`~alphalab.analytics.attribution.TradeRecord.sector_id` records.

        This is the **present** classification, which is the only one a strategy
        deciding what to do now can act on. What a finished run *recorded* is
        frozen per fill and is not reachable from here; see ADR-0027 decision 5.
        """

        record = self.instrument(asset_id)
        return None if record is None else record.sector
