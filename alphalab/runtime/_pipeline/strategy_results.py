"""What each strategy makes of what it trades, in an account several share (v4.5, ADR-0134).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.

An account holds the difference of what its strategies hold, and its books are of that. What a
strategy has made is the market's price for what it holds, and what it has been paid less what it
has paid: for its part of each fill, for its part of what the fill cost, and for what its holding
paid or was charged. Each is kept as it happens, in the currency it happened in
(:meth:`~alphalab.allocation.engine.AllocationEngine.pay`), for a budget that keeps it. A deal of
two currencies is what it pays of each, which the rate says the worth of.

Interest on the account's cash, deposits and what a dealer holds are nobody's, and are not kept;
nor is what an issuer corrects of a payment it has made.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import StrategiesCrossed
from alphalab.allocation.state import AllocationState
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.contribution import StrategyContribution
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.exceptions import MixedCurrencyValuationError
from alphalab.portfolio.forwards import MissingForwardError
from alphalab.portfolio.fx import (
    FutureDatedRateError,
    FxRates,
    MissingRateError,
    StaleRateError,
)
from alphalab.portfolio.settlement import FX_DEAL, NDF_FIXING, NDF_NOTIONAL
from alphalab.portfolio.valuation import forward_marks_in
from alphalab.runtime._pipeline.economics import _economics_of
from alphalab.runtime._pipeline.instruments import _fx_record
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.values import _settlement_currency_for

_ZERO: Final = Decimal("0")


def _worth(economics: InstrumentEconomics | None, price: Decimal) -> Decimal:
    """What one unit is worth at ``price``: what its holder gains is the change of it."""

    return price if economics is None else economics.worth(price)


def _with_what_it_traded(
    state: ExecutionPipelineState,
    asset_id: str,
    quantity: Decimal,
    price: Decimal,
    currency: str,
    economics: InstrumentEconomics | None,
    contributions: Sequence[StrategyContribution],
    cost: Decimal = _ZERO,
) -> AllocationState:
    """The allocation with ``quantity``, signed, traded at ``price`` by ``contributions``.

    Each strategy pays or is paid for its part of the quantity, which for one on the other side
    of the order is the other way, and pays its part of ``cost`` by the size of what it asked
    for: a seller who met a buyer inside the account is charged as the buyer is.
    """

    allocation = state.allocation
    if not allocation.budget.keep_results:
        return allocation
    ctx = ACCOUNTING_CONTEXT
    parts = _parts(quantity, contributions)
    gross = sum((each.quantity.copy_abs() for each in contributions), _ZERO)
    unit = _worth(economics, price)
    asked = {each.strategy_id: each.quantity.copy_abs() for each in contributions}
    record = _fx_record(state, asset_id)
    if record is not None:
        # What it bought of the base is its own, and no position of the pair. An NDF moves
        # neither currency, and is paid for at its fixing.
        assert isinstance(record.terms, FxTerms)  # the registry's fx_pairs says so
        if record.terms.kind is FxKind.NDF:
            unit = _ZERO
        else:
            allocation = AllocationEngine.pay(allocation, asset_id, record.terms.base, parts)
    return AllocationEngine.pay(
        allocation,
        asset_id,
        currency,
        {
            strategy_id: ctx.subtract(
                -ctx.multiply(part, unit),
                ctx.divide(ctx.multiply(cost, asked[strategy_id]), gross),
            )
            for strategy_id, part in parts.items()
        },
    )


def _parts(quantity: Decimal, contributions: Sequence[StrategyContribution]) -> dict[str, Decimal]:
    """``quantity`` divided by ``contributions``, signed, unrounded; nothing where they cancel."""

    ctx = ACCOUNTING_CONTEXT
    net = sum((each.quantity for each in contributions), _ZERO)
    if not net:
        return {}
    return {
        each.strategy_id: ctx.divide(ctx.multiply(quantity, each.quantity), net)
        for each in contributions
    }


def _with_what_a_fixing_paid(
    state: ExecutionPipelineState, portfolio: PortfolioState, asset_id: str
) -> AllocationState:
    """The allocation with what ``portfolio`` has fixed of an NDF since ``state`` paid for.

    To those who asked for each deal it fixed, in the currency it settles in.
    """

    allocation = state.allocation
    if not allocation.budget.keep_results:
        return allocation
    asked = _who_dealt(state, asset_id)
    before = len(state.portfolio.ledger.by_asset(asset_id))
    for entry in portfolio.ledger.by_asset(asset_id)[before:]:
        deal = str(entry.metadata.get(FX_DEAL, ""))
        if NDF_FIXING in entry.metadata and deal in asked:
            paid = _parts(entry.quantity, asked[deal])
            allocation = AllocationEngine.pay(allocation, asset_id, entry.currency, paid)
    return allocation


def _who_dealt(
    state: ExecutionPipelineState, asset_id: str
) -> dict[str, tuple[StrategyContribution, ...]]:
    """Who asked for each FX deal the run holds of ``asset_id``, by the deal's own entry.

    The run's trade records of a pair are of its deals, in the order they were made.
    """

    deals = [
        entry.transaction_id
        for entry in state.portfolio.ledger.by_asset(asset_id)
        if NDF_NOTIONAL in entry.metadata or entry.metadata.get(FX_DEAL) == entry.transaction_id
    ]
    records = [each for each in state.trade_records if each.asset_id == asset_id]
    pairs = zip(reversed(deals), reversed(records), strict=False)
    return {deal: record.contributions for deal, record in pairs}


def _forward_points(
    state: ExecutionPipelineState, strategy_id: str, currency: str, rates: FxRates, at: float
) -> Decimal:
    """What valuing its forwards forward adds to what a strategy has made, in ``currency``.

    An account that says how its forwards are valued adds to the cash of each what it is worth
    at its value date (ADR-0084), and this is the strategy's part of it. Nothing for any other.
    """

    added = _ZERO
    if state.portfolio.account.forwards is None:
        return added
    asked: dict[str, dict[str, tuple[StrategyContribution, ...]]] = {}
    for mark in forward_marks_in(state.portfolio, currency, rates, at)[2]:
        if mark.asset_id not in asked:
            asked[mark.asset_id] = _who_dealt(state, mark.asset_id)
        dealt = asked[mark.asset_id].get(mark.transaction_id, ())
        added = ACCOUNTING_CONTEXT.add(added, _parts(mark.added, dealt).get(strategy_id, _ZERO))
    return added


def _with_what_it_paid(
    allocation: AllocationState,
    asset_id: str,
    currency: str,
    per_unit: Decimal,
    shares: Iterable[tuple[str, Decimal]],
) -> AllocationState:
    """The allocation with each of ``shares``, signed, paid ``per_unit`` of ``asset_id``."""

    if not allocation.budget.keep_results:
        return allocation
    ctx = ACCOUNTING_CONTEXT
    return AllocationEngine.pay(
        allocation,
        asset_id,
        currency,
        {strategy_id: ctx.multiply(per_unit, held) for strategy_id, held in shares},
    )


def _with_what_it_was_exchanged_for(
    allocation: AllocationState,
    asset_id: str,
    consideration: Mapping[str, Decimal],
    shares: Mapping[str, Decimal],
) -> AllocationState:
    """The allocation with the cash ``shares`` of ``asset_id`` were given up for, by currency."""

    given = sum(shares.values(), _ZERO)
    if not allocation.budget.keep_results or not given:
        return allocation
    for currency, amount in consideration.items():
        per_unit = ACCOUNTING_CONTEXT.divide(amount, given)
        allocation = _with_what_it_paid(allocation, asset_id, currency, per_unit, shares.items())
    return allocation


def _with_what_changed_hands(
    state: ExecutionPipelineState,
    allocation: AllocationState,
    crossed: Iterable[StrategiesCrossed],
) -> AllocationState:
    """``allocation`` with what strategies paid each other for what they took (ADR-0133)."""

    if not allocation.budget.keep_results:
        return allocation
    for each in crossed:
        worth = _worth(_economics_of(state, each.asset_id), each.price)
        allocation = _with_what_it_paid(
            allocation, each.asset_id, _settlement_currency_for(state, each.asset_id),
            -worth, ((part.strategy_id, part.quantity) for part in each.contributions),
        )  # fmt: skip
    return allocation


def _with_what_it_earned(
    state: ExecutionPipelineState, asset_id: str, currency: str, amount: Decimal
) -> AllocationState:
    """The allocation with ``amount``, paid on all the account holds of ``asset_id``, divided.

    By what each strategy holds of it, so that one short of it pays what one long of it is paid.
    """

    allocation = state.allocation
    if not allocation.budget.keep_results or not asset_id:
        return allocation
    shares = AllocationEngine.shares_of(allocation, asset_id)
    net = sum((held for _, held in shares), _ZERO)
    if not net:
        return allocation
    per_unit = ACCOUNTING_CONTEXT.divide(amount, net)
    return _with_what_it_paid(allocation, asset_id, currency, per_unit, shares)


def _made(state: ExecutionPipelineState, strategy_id: str) -> dict[str, dict[str, Decimal]] | None:
    """What ``strategy_id`` has made so far of each instrument, by currency.

    What it holds is at the price the account's own position is at, or where the account has
    none at the run's last price. ``None`` where the run keeps no results.
    """

    allocation = state.allocation
    if not allocation.budget.keep_results or allocation.strategy_positions is None:
        return None
    ctx = ACCOUNTING_CONTEXT
    made = {
        asset_id: dict(amounts)
        for asset_id, amounts in allocation.strategy_results.get(strategy_id, {}).items()
    }
    for asset_id, held in allocation.strategy_positions.get(strategy_id, {}).items():
        position = state.portfolio.positions.get(asset_id)
        price = (
            state.market_prices.get(asset_id)
            if position is None or not position.quantity
            else position.market_price
        )
        if not held or price is None or _fx_record(state, asset_id) is not None:
            continue
        amounts = made.setdefault(asset_id, {})
        currency = _settlement_currency_for(state, asset_id)
        worth = ctx.multiply(held, _worth(_economics_of(state, asset_id), price))
        amounts[currency] = ctx.add(amounts.get(currency, _ZERO), worth)
    return made


def _made_in(
    state: ExecutionPipelineState, strategy_id: str, currency: str, rates: FxRates, at: float
) -> Decimal | None:
    """What ``strategy_id`` has made so far, in ``currency`` at ``rates``; ``None`` if not kept.

    Raises:
        MissingRateError, MissingForwardError: If some of it is in a currency ``rates`` has no
            rate for, or is a forward whose pair it has no curve for.
        StaleRateError, FutureDatedRateError: If what it has is older than the table allows, or
            not yet true at ``at``.
    """

    made = _made(state, strategy_id)
    if made is None:
        return None
    total = CurrencyAmounts()
    for amounts in made.values():
        for each, amount in amounts.items():
            total = total.add(amount, each)
    units = state.portfolio.account.currency_units
    return ACCOUNTING_CONTEXT.add(
        total.total_in(currency, rates, at, units=units)[0],
        _forward_points(state, strategy_id, currency, rates, at),
    )


def _made_or_none(
    state: ExecutionPipelineState, rates: FxRates, at: float, strategy_id: str, currency: str = ""
) -> Decimal | None:
    """:func:`_made_in`, or ``None`` where there is no rate for it.

    In the budget's currency, unless told another.
    """

    stated_in = currency or state.allocation.budget.currency or state.config.currency
    try:
        return _made_in(state, strategy_id, stated_in, rates, at)
    except (
        MixedCurrencyValuationError,
        MissingRateError,
        MissingForwardError,
        StaleRateError,
        FutureDatedRateError,
    ):
        return None
