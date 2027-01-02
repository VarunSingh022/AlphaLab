"""The risk state refreshed from a marked book, and its exposure.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any, Final

from alphalab.common.arithmetic import in_accounting_context, unpinned
from alphalab.common.evolve import evolve
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.portfolio.book import BookGroups, PositionBook
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.portfolio.nav import NAVCalculator
from alphalab.portfolio.valuation import assert_single_currency_book, book_totals_in, cash_in
from alphalab.risk.engine import RiskEngine
from alphalab.risk.exposure import ExposureStatus
from alphalab.risk.margin import MarginStatus
from alphalab.risk.state import RiskState
from alphalab.runtime._pipeline.cash import (
    _is_owed,
    _pending_in,
    _pending_moves,
    _pending_path,
)
from alphalab.runtime._pipeline.instruments import _sector_of

#: No money, at the cent: one value, not a literal parsed on every resync (v4.3, WS-15).
_ZERO_MONEY: Final = Decimal("0.00")


def _sync_risk_from_portfolio(
    risk: RiskState,
    portfolio: PortfolioState,
    instruments: InstrumentRegistry | None,
    rates: FxRates = NO_RATES,
    *,
    as_of: float,
    context_kept: bool = False,
) -> RiskState:
    """Refresh the risk state from a marked book.

    ``instruments`` is threaded rather than defaulted so that no call site can
    silently stop reporting sector exposure by forgetting it. It is read only by
    :func:`_risk_exposure`, and only to classify; nothing here resolves,
    registers or classifies anything.

    ``rates`` is threaded for a sharper reason, and it closes the fourth blocker
    ADR-0033 decision 13 named. **Risk limits are stated in one currency**:
    ``buying_power``, ``current_nav``, ``peak_nav`` and every limit checked
    against them are figures in ``account.base_currency``. Reading cash with
    ``cash.balance(base)`` on a book that also holds JPY silently *dropped* the
    JPY -- so a run holding most of its capital abroad would have reported
    almost no buying power and refused every order, with nothing saying why.
    ``cash_in`` includes every balance and converts what is not already in the
    base currency; a book it cannot convert refuses rather than under-reports.

    A single-currency book takes the same addition it always did and touches no
    rate, which is what keeps the per-event risk resync at the cost ADR-0028
    decision 7 measured.

    ``context_kept`` says the current decimal context is a copy of the
    accounting context that nothing has changed -- the step's resync before
    any strategy runs -- so net asset value and the refresh are computed in it
    rather than in a fresh copy, which computes the same (v4.3, WS-15, TD-137).
    Every resync after user code has run switches, once for both (TD-138).
    """

    base = portfolio.account.base_currency
    # ``as_of`` is the instant the book is being marked at, and every conversion
    # here is checked against it: a rate from the future or one older than the
    # table tolerates is refused, as it is on every other conversion path. Until
    # v3.10 this resync converted with no instant, so the guards never ran on the
    # figures every pre-trade check reads (ledger EXE-008).
    cash, _ = cash_in(portfolio.cash, base, rates, as_of, portfolio.account.currency_units)
    exposure = _risk_exposure(portfolio, instruments, rates, as_of)
    # Net asset value, its margin and the refresh in one accounting context;
    # cash and exposure, as before, in the caller's (v4.3, WS-15, TD-138). A
    # book they would refuse is refused by cash_in first, and net asset value
    # and exposure refuse a mixed book through the one rule, in the same words.
    marked = (_valued_and_refreshed_body if context_kept else _valued_and_refreshed)(
        risk, portfolio, base, rates, as_of, exposure, cash
    )
    if not portfolio.unsettled and not portfolio.cash.posted:
        return marked
    spendable = _cash_to_spend(portfolio, instruments, rates, as_of, marked.cash)
    return evolve(marked, buying_power=max(_ZERO_MONEY, spendable))


def _cash_to_spend(
    portfolio: PortfolioState,
    instruments: InstrumentRegistry | None,
    rates: FxRates,
    as_of: float,
    cash: Decimal,
) -> Decimal:
    """The base currency's figure of the cash there is to spend, below zero where it is borrowed.

    ``cash`` is the book's trade-date cash in the base currency: what buying power is
    when nothing is pending and nothing is posted.
    """

    if not portfolio.unsettled and not portfolio.cash.posted:
        return cash
    base = portfolio.account.base_currency
    # Proceeds traded and not yet received are not cash a run may spend
    # (FUT-015): buying power is trade-date cash less them, in the base currency.
    # A pair's line owes its legs at their value date, and so does a forward on
    # margin, so what they owe is counted back: it is not spent yet (ADR-0077,
    # ADR-0085). What margin is posted is spent on nothing else, and is taken
    # out; a dealer's cash the account holds is there to use. A debit paid from cash that
    # credits arriving by its date pay is counted back too (ADR-0077, settled
    # point 8): what they pay of it is converted on its own, so a book in which
    # no credit arrives by a debit's date reads the figure it always read.
    credits = Decimal("0")
    owed = Decimal("0")
    paying: set[str] = set()
    debiting: set[str] = set()
    units = portfolio.account.currency_units
    moves = _pending_moves(portfolio.unsettled, instruments)
    # Read by the dates they settle on (v4.4); each of another currency is converted, and
    # rounded, on its own, and the sum of them kept while its rate stands (v4.5, V45-F66).
    for currency, dated in () if moves is None else moves.items():
        received = owes = funded = Decimal("0")
        for (settles, unfixed), each in dated.moves.items():
            if unfixed or settles > as_of:
                received += each.received
                owes += each.owed
                funded += each.paid
        if received:
            paying.add(currency)
        if funded:
            debiting.add(currency)
        if currency != base and (received or owes):
            received, owes = _pending_in(
                portfolio.unsettled, instruments, currency, base, rates, as_of, units
            )
        credits += received
        owed += owes
    # One by one where a sum could drop a digit.
    for entry in portfolio.unsettled if moves is None else ():
        if not entry.pending_at(as_of):
            continue
        if entry.cash > 0:
            paying.add(entry.currency)
            credits += (
                entry.cash
                if entry.currency == base
                else rates.convert(entry.cash, entry.currency, base, as_of, units=units).converted
            )
        elif entry.cash < 0 and _is_owed(instruments, entry):
            owed += (
                -entry.cash
                if entry.currency == base
                else rates.convert(-entry.cash, entry.currency, base, as_of, units=units).converted
            )
        elif entry.cash < 0:
            debiting.add(entry.currency)
    for agreement in portfolio.account.agreements:
        held = portfolio.cash.posted.get(agreement.dealer)
        if held:
            owed -= (
                held
                if agreement.currency == base
                else rates.convert(held, agreement.currency, base, as_of, units=units).converted
            )
    if not credits and not owed:
        return cash
    for currency in sorted(paying & debiting):
        lowest, _, funded = _pending_path(portfolio.unsettled, instruments, currency, as_of, as_of)
        paid = lowest + funded  # what credits arriving by the debits' dates pay of them
        if paid > 0:
            owed += (
                paid
                if currency == base
                else rates.convert(paid, currency, base, as_of, units=units).converted
            )
    return cash - credits + owed


_nav = unpinned(NAVCalculator.calculate)
_nav_of = unpinned(NAVCalculator.of)
_refresh = unpinned(RiskEngine.refresh)


@in_accounting_context
def _valued_and_refreshed(
    risk: RiskState,
    portfolio: PortfolioState,
    base: str,
    rates: FxRates,
    as_of: float,
    exposure: ExposureStatus,
    cash: Decimal,
) -> RiskState:
    """Net asset value, the margin it backs, and the refresh: one switch for two transitions.

    :meth:`NAVCalculator.calculate <alphalab.portfolio.nav.NAVCalculator.calculate>`
    and :meth:`RiskEngine.refresh <alphalab.risk.engine.RiskEngine.refresh>` each
    switched to a fresh copy of the accounting context until v4.3; the first
    changes no context, so the second computes the same in the first's (WS-15,
    TD-138).
    """

    if portfolio.account.forwards is None:
        nav = _nav(portfolio.cash, portfolio.positions, base, rates, as_of)
    else:
        # What the account's unsettled forwards are worth counts too (ADR-0084).
        nav = _nav_of(portfolio, base, rates, as_of)
    # Exposure and margin through the RiskEngine, so risk events are produced
    # consistently with other codepaths, and the engine marks NAV and cash,
    # which is where the high-water mark and the daily loss are maintained: one
    # transition, as update_exposure, update_margin and mark give in turn
    # (TD-112). Margin is full-notional: gross exposure against net asset value.
    margin = MarginStatus(
        _ZERO_MONEY,  # initial_margin
        _ZERO_MONEY,  # maintenance_margin
        nav,  # available_margin
        exposure.gross_exposure,  # margin_used
    )
    return _refresh(risk, exposure=exposure, margin=margin, nav=nav, cash=cash, timestamp=as_of)


#: The same, in a context that is already the accounting one and nothing has
#: changed: the step's resync before any strategy runs (TD-137).
_valued_and_refreshed_body = unpinned(_valued_and_refreshed)


class _ValuesInBase(Mapping[str, Decimal]):
    """Each position's market value in the base currency, converted when read.

    The per-asset figures of a mixed book. Converting all of them on every event
    cost a conversion per position; the risk gate reads one -- the asset an
    order is for -- so each converts when it is read, at the rate and instant
    the event fixed, and is kept (PRF-001).
    """

    __slots__ = ("_as_of", "_base", "_book", "_rates", "_read")

    def __init__(self, book: PositionBook, base: str, rates: FxRates, as_of: float | None) -> None:
        self._book = book
        self._base = base
        self._rates = rates
        self._as_of = as_of
        self._read: dict[str, Decimal] = {}

    def _are_of(self, book: PositionBook) -> bool:
        """Whether these are ``book``'s own."""

        return self._book is book

    @property
    def groups(self) -> BookGroups | None:
        return self._book.groups

    def group_gross(self, dimension: str, label: str) -> Mapping[str, Decimal] | None:
        return self._book.group_gross(dimension, label)

    def __getitem__(self, asset_id: str) -> Decimal:
        value = self._read.get(asset_id)
        if value is None:
            currency = self._book[asset_id].currency
            value = self._book.market_value(asset_id)
            if currency != self._base:
                value = self._rates.convert(value, currency, self._base, self._as_of).converted
            self._read[asset_id] = value
        return value

    def __contains__(self, asset_id: object) -> bool:
        return asset_id in self._book

    def __iter__(self) -> Iterator[str]:
        return iter(self._book)

    def __len__(self) -> int:
        return len(self._book)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Mapping):
            return dict(self.items()) == dict(other.items())
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return repr(dict(self.items()))

    def __serializable__(self) -> dict[str, Decimal]:
        return dict(self.items())

    def __reduce__(self) -> tuple[Any, ...]:
        return (dict, (dict(self.items()),))


class _SectorExposure(Mapping[str, Decimal]):
    """Signed market value by sector, summed when first read (PRF-001).

    Produced on every event and fill, and read by no risk check: only a
    snapshot, or a caller inspecting the risk state, reads it. The sum over
    every position is therefore taken at the first read, from the immutable
    market values and registry the event produced, and kept. The figures are
    those the eager sum gave; only when the work is done changes.
    """

    __slots__ = ("_instruments", "_sums", "_values")

    def __init__(self, values: Mapping[str, Decimal], instruments: InstrumentRegistry) -> None:
        self._values = values
        self._instruments = instruments
        self._sums: dict[str, Decimal] | None = None

    def _summed(self) -> dict[str, Decimal]:
        if self._sums is None:
            sums: dict[str, Decimal] = {}
            for asset_id, value in self._values.items():
                sector = _sector_of(self._instruments, asset_id)
                if sector is not None:
                    sums[sector] = sums.get(sector, Decimal("0.00")) + value
            self._sums = sums
        return self._sums

    def __getitem__(self, sector: str) -> Decimal:
        return self._summed()[sector]

    def __iter__(self) -> Iterator[str]:
        return iter(self._summed())

    def __len__(self) -> int:
        return len(self._summed())

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Mapping):
            return self._summed() == dict(other.items())
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return repr(self._summed())

    def __serializable__(self) -> dict[str, Decimal]:
        return dict(self._summed())

    def __reduce__(self) -> tuple[Any, ...]:
        return (dict, (dict(self._summed()),))


def _risk_exposure(
    portfolio: PortfolioState,
    instruments: InstrumentRegistry | None,
    rates: FxRates = NO_RATES,
    as_of: float | None = None,
) -> ExposureStatus:
    """Exposure by asset and, when the run classifies its instruments, by sector.

    :attr:`~alphalab.risk.exposure.ExposureStatus.sector_exposure` has been
    declared, typed, persisted and decoded since before v2.6 and populated by
    nothing at all. It is filled here, in the **same pass** that builds
    ``asset_exposure`` -- this runs on the per-event path and again on the
    per-fill path, so a second traversal is not free enough to spend.

    Bucketed on **signed** market value, matching ``asset_exposure`` and
    ``net_exposure`` rather than ``gross_exposure``: the sectors therefore sum
    to the net exposure of the classified positions. An unclassified position is
    omitted rather than bucketed under a placeholder, for the reason a trade
    with no sector is omitted from ``pnl_by_sector`` -- an absent breakdown
    beats a fictional one (ADR-0027 decision 8).

    A run with no registry pays one ``is not None`` comparison per position and
    nothing else, and gets an empty mapping -- which is what every run produced
    before v2.11.

    Every figure here aggregates market values across positions and is reported
    against the account's base currency, so this is a valuation in the sense the
    module docstring of :mod:`alphalab.portfolio.valuation` defines, and it
    refuses a book it cannot express. ``sector_exposure`` is the newest such
    aggregation in the tree and was blind from the day it was written: v2.11
    bucketed signed market value by sector with no regard for what each position
    traded in, so a mixed book produced sector totals summed across currencies.
    The check folds into the pass this function already makes -- one string
    comparison per position, the same shape as the ``instruments is not None``
    test beside it -- and delegates the message to the one rule that owns it.
    See ADR-0028 decision 7.

    **v2.17 converts where v2.16 could only refuse.** A position in a currency
    ``rates`` covers is expressed in the base currency and bucketed there, so a
    multi-currency book produces exposure figures that are genuinely one number.
    One that no rate covers is still refused, through the same rule and with the
    same message. A homogeneous book takes the identical path it always did and
    touches no rate, which is what keeps the per-event resync at the cost
    ADR-0028 decision 7 measured.

    Raises:
        MixedCurrencyValuationError: If the book holds positions or non-zero cash
            in a currency the account's base currency cannot express and no rate
            converts.
    """

    base_currency = portfolio.account.base_currency
    book = portfolio.book
    if book.holds_only(base_currency):
        # Homogeneous: the book's own totals, kept as it changes, are the
        # figures -- no pass over the positions for them (PRF-001). The sums
        # start from 0.00 as the pass below does, so they are written the same.
        totals = book.totals(base_currency)
        long_total = _ZERO_MONEY + totals.long_value
        short_total = _ZERO_MONEY + totals.short_value
        values = book.market_values
        return ExposureStatus(
            long_total + abs(short_total),  # gross_exposure
            long_total + short_total,  # net_exposure
            long_total,  # long_exposure
            short_total,  # short_exposure
            values,  # asset_exposure
            _SectorExposure(values, instruments) if instruments is not None else {},
        )

    # Mixed: refused if a currency has no rate into the base, through the one
    # rule that owns the message; otherwise each currency's totals convert
    # once, and the per-asset figures convert when read (PRF-001).
    assert_single_currency_book(portfolio.cash, portfolio.positions, base_currency, rates)
    long_value, short_value, _, _, _ = book_totals_in(book, base_currency, rates, as_of)
    long_total = _ZERO_MONEY + long_value
    short_total = _ZERO_MONEY + short_value
    converted = _ValuesInBase(book, base_currency, rates, as_of)
    return ExposureStatus(
        gross_exposure=long_total + abs(short_total),
        net_exposure=long_total + short_total,
        long_exposure=long_total,
        short_exposure=short_total,
        asset_exposure=converted,
        sector_exposure=(
            _SectorExposure(converted, instruments) if instruments is not None else {}
        ),
    )
