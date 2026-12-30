"""What a finished run's report says in money (v4.4, V44-F71, V44-F72, ADR-0101).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules. Nothing here is public API;
:meth:`alphalab.runtime.run.RunEngine.report` is.

A report is compiled from the run's trade records, one a fill, and three things a record
says are not what a report means by them:

* its P&L is in the currency its instrument settles in, and until v4.4 the report added them
  as they stood: 100 dollars and 10,000 yen were 10,100;
* its notional is quantity times price, so a contract worth 100 a point turned the book over
  by a hundredth of what it did;
* its P&L is what the fill itself was paid. A future or a perpetual is paid at every mark, so
  by the time it is sold nearly all it made has been, and a trade that made 700 was recorded as
  closed for nothing: a win rate of zero. An NDF is paid at its fixing, by no fill.

The report in the run's record is part of what a result is named after, so it stays as it was
compiled. :func:`_in_account_currency` states the same report over: each currency added on its
own and converted once, as :class:`~alphalab.portfolio.amounts.CurrencyAmounts` does for the
portfolio, and each trade at what it made, worked out from the run's ledger.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Final, NamedTuple

from alphalab.allocation.engine import AllocationEngine
from alphalab.analytics.attribution import AttributionMetrics, TradeRecord, split_realized_pnl
from alphalab.analytics.engine import average_equity
from alphalab.analytics.report import PerformanceReport
from alphalab.analytics.summary import TradeMetrics, calculate_trade_metrics
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.instant import seconds_between
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.contribution import StrategyContribution
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.portfolio.position import Position
from alphalab.portfolio.settlement import FX_DEAL, NDF_FIXING, NDF_NOTIONAL
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.instruments import _contributions, _fx_record, _held
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.values import _settlement_currency_for

_ZERO: Final = Decimal("0")
_FILLS: Final = frozenset({TransactionType.BUY, TransactionType.SELL})


class _Made(NamedTuple):
    """What one fill's trade made, in what currency, and how long what it closed was held.

    ``amount`` is ``None`` where the run no longer holds what would say, and ``held`` where
    the fill closed nothing.
    """

    amount: Decimal | None
    currency: str
    held: float | None


class _Sum:
    """Money added up by currency, or nothing at all once a part of it is not known."""

    __slots__ = ("amounts",)

    def __init__(self) -> None:
        self.amounts: CurrencyAmounts | None = CurrencyAmounts()

    def add(self, amount: Decimal | None, currency: str) -> None:
        if amount is None:
            self.amounts = None
        elif self.amounts is not None:
            self.amounts = self.amounts.add(amount, currency)


class _Stated:
    """Money in several currencies, stated in the account's at the rates given, if any are."""

    __slots__ = ("_as_of", "_rates", "_state")

    def __init__(self, state: ExecutionPipelineState, rates: FxRates | None) -> None:
        self._state = state
        self._rates = rates
        self._as_of = state.portfolio_snapshots[-1].timestamp

    def __call__(self, total: _Sum) -> Decimal | None:
        """The one figure, or ``None`` when a part is unknown or takes a rate nobody gave.

        Raises:
            MissingRateError: If rates were given and one it takes is not among them.
            FutureDatedRateError: If one was not yet true at the run's last instant.
            StaleRateError: If one is older than the table allows.
        """

        amounts, base = total.amounts, self._state.config.currency
        if amounts is None:
            return None
        if self._rates is None:
            if any(amount and held != base for held, amount in amounts.items()):
                return None
            return amounts.of(base)
        units = self._state.portfolio.account.currency_units
        return amounts.total_in(base, self._rates, self._as_of, units=units)[0]

    def each(self, buckets: Mapping[str, _Sum]) -> dict[str, Decimal]:
        """Every bucket that can be stated. One that cannot is left out, never filled in."""

        stated = ((name, self(total)) for name, total in buckets.items())
        return {name: amount for name, amount in stated if amount is not None}


def _in_account_currency(
    state: ExecutionPipelineState, rates: FxRates | None
) -> PerformanceReport | None:
    """The run's last report, its money in the account's currency; ``None`` if it has none.

    The recorded report itself, when everything traded settles in that currency, is paid for
    in full, is worth its price a unit and traded above zero: the report such a run compiles is
    already this one. Otherwise the figures that add money up are taken again from the trades
    the report was compiled from: with ``rates``, converted at them; without, stated only where
    everything added is in the account's currency already.
    """

    if not state.analytics.reports:
        return None
    report = state.analytics.reports[-1]
    records = state.trade_records[: report.trades.fills]
    traded = {record.asset_id for record in records}
    currencies = {asset_id: _settlement_currency_for(state, asset_id) for asset_id in traded}
    economics = {asset_id: _economics_of(state, asset_id) for asset_id in traded}
    elsewhere = {
        asset_id: terms for asset_id, terms in economics.items() if not _paid_in_full(terms)
    }
    fixings = {asset_id for asset_id in traded if _is_ndf(state, asset_id)}
    if (
        not elsewhere
        and not fixings
        and all(currency == state.config.currency for currency in currencies.values())
        and all(_multiplier(terms) == 1 for terms in economics.values())
        and all(record.notional_value >= _ZERO for record in records)
    ):
        return report

    # A run that went on after its report has a curve that does, and the ledger it has now is
    # not of the trades the report counted.
    went_on = state.portfolio_snapshots[-1].timestamp > report.timestamp
    results, paid = _results(state, went_on, currencies, elsewhere, fixings)
    made = results[: len(records)]
    turnover = _Sum()
    for record in records:
        terms = economics[record.asset_id]
        worth = record.notional_value.copy_abs()
        if terms is None or terms.value is None:  # else it is the fill's size already
            worth = ACCOUNTING_CONTEXT.multiply(worth, _multiplier(terms))
        turnover.add(worth, currencies[record.asset_id])
    stated = _Stated(state, rates)
    return evolve(
        report,
        trades=_trade_metrics(made, turnover, average_equity(state.portfolio_snapshots), stated),
        attribution=_attribution(state, records, made, paid, stated),
    )


def _paid_in_full(economics: InstrumentEconomics | None) -> bool:
    return economics is None or economics.settlement.pays_notional


def _is_ndf(state: ExecutionPipelineState, asset_id: str) -> bool:
    record = _fx_record(state, asset_id)
    terms = None if record is None else record.terms
    return isinstance(terms, FxTerms) and terms.kind is FxKind.NDF


# --------------------------------------------------------------------------- #
# What each trade made
# --------------------------------------------------------------------------- #


class _Contract:
    """One contract's fills, taken as those of a position paid for in full.

    A future sold for more than it was bought at has made the difference, whatever its marks
    paid on the way. The position that says how much is the one a share has: the fills at their
    own prices, at average cost, each closing one realizing its part. A contract worth no
    multiple of its price is taken at what it was worth at each, for the same reason (v4.5).
    """

    __slots__ = ("bought", "last", "made", "position", "worth")

    def __init__(
        self,
        state: ExecutionPipelineState,
        asset_id: str,
        currency: str,
        terms: InstrumentEconomics,
    ) -> None:
        self.position = Position(
            asset_id,
            _ZERO,
            _ZERO,
            _ZERO,
            ZERO_MONEY,
            currency,
            0.0,
            minor_units=state.portfolio.account.currency_units.minor_units(currency),
            economics=replace(terms, settlement=SettlementModel.OPTION_PREMIUM)
            if terms.value is None
            else None,
        )
        self.worth = None if terms.value is None else terms.worth
        self.made: list[Decimal] = []
        self.bought = _ZERO
        self.last = _ZERO

    def take(self, entry: Transaction) -> None:
        """One of its ledger entries: a fill, or a mark that paid."""

        self.last = entry.price if self.worth is None else self.worth(entry.price)
        if entry.type in _FILLS:
            self.bought += entry.quantity
            self.position, made = self.position.apply_fill(
                entry.quantity, self.last, entry.timestamp
            )
            self.made.append(made)

    @property
    def paid(self) -> Decimal:
        """What the position still open has been paid: its gain at the last mark that paid."""

        return self.position.update_market_price(self.last, 0.0).unrealized_pnl


def _results(
    state: ExecutionPipelineState,
    went_on: bool,
    currencies: Mapping[str, str],
    elsewhere: Mapping[str, InstrumentEconomics | None],
    fixings: Iterable[str],
) -> tuple[list[_Made], dict[str, _Made]]:
    """What the trade of each of the run's trade records made; and, by contract, what one still
    open has been paid.

    A record of anything paid for in full says so itself. A contract's fills are the ledger's,
    in the records' order, and so are an NDF's deals, each fixed or not yet. Neither is told of
    a run that ``went_on`` after its report.
    """

    contracts = {
        asset_id: _Contract(state, asset_id, currencies[asset_id], terms)
        for asset_id, terms in elsewhere.items()
        if terms is not None
    }
    deals: dict[str, list[Transaction]] = {asset_id: [] for asset_id in fixings}
    fixed: dict[str, Transaction] = {}
    for entry in state.portfolio.ledger.transactions if contracts or deals else ():
        contract = contracts.get(entry.asset_id)
        if contract is not None:
            if entry.type in _FILLS or entry.type is TransactionType.VARIATION_MARGIN:
                contract.take(entry)
        elif entry.asset_id in deals and entry.type is TransactionType.FX_LEG:
            if NDF_NOTIONAL in entry.metadata:
                deals[entry.asset_id].append(entry)
            elif NDF_FIXING in entry.metadata:
                fixed[str(entry.metadata[FX_DEAL])] = entry

    told: dict[str, list[_Made]] = {}
    for asset_id, contract in contracts.items():
        # A run keeping a bounded history has let go of a position's first fills, and one
        # whose contract was split has a position its fills do not add up to.
        if contract.bought == _held(state, asset_id):
            told[asset_id] = [_Made(made, currencies[asset_id], None) for made in contract.made]
    for asset_id, dealt in deals.items():
        told[asset_id] = [_fixed(deal, fixed.get(deal.transaction_id)) for deal in dealt]

    if went_on:
        told.clear()

    results: list[_Made] = []
    counts: dict[str, int] = defaultdict(int)
    for record in state.trade_records:
        counts[record.asset_id] += 1
    seen: dict[str, int] = defaultdict(int)
    for record in state.trade_records:
        asset_id, held = record.asset_id, record.holding_period_seconds
        currency = currencies.get(asset_id) or _settlement_currency_for(state, asset_id)
        if asset_id not in contracts and asset_id not in deals:
            results.append(_Made(record.realized_pnl, currency, held))
            continue
        # The newest of both are of the same fills, whatever either has let go of.
        place = seen[asset_id] - counts[asset_id]
        seen[asset_id] += 1
        entries = told.get(asset_id, [])
        if len(entries) + place < 0:
            # A fill that closed nothing made nothing. A deal gone from the ledger was fixed.
            opened = held is None and asset_id in contracts
            results.append(_Made(_ZERO if opened else None, currency, held))
        elif asset_id in deals:
            results.append(entries[place])
        else:
            results.append(entries[place]._replace(held=held))
    paid = {
        asset_id: _Made(contract.paid if asset_id in told else None, currencies[asset_id], None)
        for asset_id, contract in contracts.items()
    }
    return results, paid


def _fixed(deal: Transaction, fixing: Transaction | None) -> _Made:
    """What an NDF made: nothing until it is fixed, and then what the fixing pays."""

    if fixing is None:
        return _Made(ZERO_MONEY, deal.currency, None)
    held = seconds_between(deal.timestamp, fixing.timestamp)
    return _Made(fixing.quantity, fixing.currency, held)


# --------------------------------------------------------------------------- #
# The figures
# --------------------------------------------------------------------------- #


def _attribution(
    state: ExecutionPipelineState,
    records: Sequence[TradeRecord],
    made: Sequence[_Made],
    paid: Mapping[str, _Made],
    stated: _Stated,
) -> AttributionMetrics:
    """What trading made, by strategy, asset and sector.

    A trade's is divided among the strategies whose order it filled, as the recorded report
    divides it. What a contract still open has been paid is divided among those holding it.
    """

    strategies: defaultdict[str, _Sum] = defaultdict(_Sum)
    assets: defaultdict[str, _Sum] = defaultdict(_Sum)
    sectors: defaultdict[str, _Sum] = defaultdict(_Sum)
    sector_of: dict[str, str | None] = {}
    for record, each in zip(records, made, strict=True):
        sector_of[record.asset_id] = record.sector_id
        for strategy_id, share in _divided(each, record.contributions):
            strategies[strategy_id].add(share, each.currency)
        assets[record.asset_id].add(each.amount, each.currency)
        if record.sector_id is not None:
            sectors[record.sector_id].add(each.amount, each.currency)
    for asset_id, each in paid.items():
        holders = _contributions(dict(AllocationEngine.shares_of(state.allocation, asset_id)))
        for strategy_id, share in _divided(each, holders):
            strategies[strategy_id].add(share, each.currency)
        assets[asset_id].add(each.amount, each.currency)
        sector = sector_of.get(asset_id)
        if sector is not None:
            sectors[sector].add(each.amount, each.currency)
    return AttributionMetrics(
        pnl_by_strategy=stated.each(strategies),
        pnl_by_asset=stated.each(assets),
        pnl_by_sector=stated.each(sectors),
    )


def _divided(
    made: _Made, contributions: Sequence[StrategyContribution]
) -> Iterable[tuple[str, Decimal | None]]:
    """``made`` among ``contributions``; where it is not known, neither is any part of it."""

    if made.amount is None:
        return [(each.strategy_id, None) for each in contributions]
    return split_realized_pnl(made.amount, contributions)


def _trade_metrics(
    made: Sequence[_Made], turnover: _Sum, equity: Decimal, stated: _Stated
) -> TradeMetrics:
    """The trade statistics, by the definitions the recorded report's have."""

    ctx = ACCOUNTING_CONTEXT
    won, lost = _Sum(), _Sum()
    wins = losses = 0
    for each in made:
        if each.amount is None:
            won.add(None, each.currency)
            lost.add(None, each.currency)
        elif each.amount > _ZERO:
            wins += 1
            won.add(each.amount, each.currency)
        elif each.amount < _ZERO:
            losses += 1
            lost.add(-each.amount, each.currency)

    # What it counts, and the rates of what it counts, are the same in any currency.
    counted = calculate_trade_metrics(
        tuple(each.amount or _ZERO for each in made),
        tuple(each.held for each in made),
        _ZERO,
        equity,
    )
    closed = counted.closed_trades
    turned = stated(turnover)
    traded = float(ctx.divide(turned, equity)) if turned is not None and equity > _ZERO else None
    if won.amounts is None or lost.amounts is None:
        return evolve(
            counted, win_rate=None, loss_rate=None, avg_win=None, avg_loss=None,
            profit_factor=None, expectancy=None, turnover=traded,
        )  # fmt: skip
    gain, loss = stated(won), stated(lost)
    either = {*won.amounts, *lost.amounts}
    # So is a ratio whose two sides are in one currency, whichever it is.
    top, bottom = gain, loss
    if len(either) == 1:
        (currency,) = either
        top, bottom = won.amounts.of(currency), lost.amounts.of(currency)
    return evolve(
        counted,
        avg_win=ctx.divide(gain, Decimal(wins)) if wins and gain is not None else None,
        avg_loss=ctx.divide(-loss, Decimal(losses)) if losses and loss is not None else None,
        profit_factor=float(ctx.divide(top, bottom)) if top is not None and bottom else None,
        expectancy=(
            ctx.divide(gain - loss, Decimal(closed))
            if closed and gain is not None and loss is not None
            else None
        ),
        turnover=traded,
    )
