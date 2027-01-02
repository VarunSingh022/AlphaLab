"""A holding turned into what it stands for, or made of it, when its holder asks (ADR-0111).

What an issuer's exchange does to every holder, done to one strategy's own units by the terms the
instrument states: the cost carried to what is received, by what each part of it is worth, and
the cash and the fees moved. And the same the other way, where the terms go both ways.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Final

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.common.instant import instant_key
from alphalab.conventions.economics import CASH_EQUITY
from alphalab.instrument.conversion import ConversionTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import (
    CashFlow,
    CashFlowKind,
    ExchangedHolding,
    ExchangeLeg,
    HoldingExchange,
)
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.settlement import DeliveryConvention
from alphalab.runtime._pipeline.cash import _spendable
from alphalab.runtime._pipeline.economics import _economics_of, _multiplier
from alphalab.runtime._pipeline.exchange import _exchange_plan
from alphalab.runtime._pipeline.instruments import (
    _contributions,
    _declared,
    _require_no_working_orders,
    _strategy_parts,
)
from alphalab.runtime._pipeline.lifecycle import _covered, _recorded
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.records import _after_book_change, _exchanged_part
from alphalab.runtime._pipeline.strategy_results import (
    _with_what_it_traded,
    _with_what_it_was_exchanged_for,
)
from alphalab.runtime._pipeline.values import _in_budget_currency
from alphalab.runtime.calendars import settles_at
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.events import ConversionRefused, Intent, IntentKind

_ZERO: Final = Decimal("0")
_ONE: Final = Decimal("1")


def _conversions_requested(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], at: float, rates: FxRates
) -> ExecutionPipelineState:
    """Carry out each conversion among ``intents``, in the order asked.

    One the run cannot carry out moves nothing, and is recorded as a
    :class:`~alphalab.strategy.events.ConversionRefused`; the strategy keeps running.
    """

    current = state
    for intent in intents:
        if intent.kind is not IntentKind.CONVERT:
            continue
        try:
            current = _converted(current, intent, at, rates)
        except (RuntimeValidationError, PortfolioError) as refused:
            strategy = current.strategy
            said = ConversionRefused(
                str(new_id()), at, intent.strategy_id, intent.instrument, intent.target,
                str(refused),
            )  # fmt: skip
            current = evolve(
                current,
                strategy=strategy.evolved(strategy.strategies, (*strategy.events, said), ()),
            )
    return current


def _converted(
    state: ExecutionPipelineState, intent: Intent, at: float, rates: FxRates
) -> ExecutionPipelineState:
    """``intent.target`` units of the asking strategy's own converted, or, below zero, made."""

    asset_id, who = intent.instrument, intent.strategy_id
    record = _declared(state, asset_id)
    terms = None if record is None else record.conversion
    if record is None or terms is None:
        raise RuntimeValidationError(
            f"{asset_id} declares no terms its holder could convert it on "
            "(InstrumentRecord.conversion)."
        )
    named = f"{record.symbol} on {record.exchange}"
    if state.config.routing is ExecutionRouting.EXTERNAL:
        raise RuntimeValidationError(
            f"{named} is converted by whoever holds it for the account, and not by this run: "
            "instruct them, and book it when it is done (LiveSession.apply_exchange)."
        )
    if not terms.open_at(at):
        raise RuntimeValidationError(
            f"{named} may be converted from {terms.opens!r} to {terms.closes!r}, and not at {at!r}."
        )
    units = intent.target.copy_abs()
    if ACCOUNTING_CONTEXT.remainder(units, terms.multiple) != 0:
        raise RuntimeValidationError(
            f"{named} is converted {terms.multiple} units at a time, and {units} is no multiple of "
            "it."
        )
    making = intent.target < 0
    if making and not terms.both_ways:
        raise RuntimeValidationError(f"{named} is not made of what it is converted into.")
    given = (
        {c.asset_id: ACCOUNTING_CONTEXT.multiply(units, c.units) for c in terms.components}
        if making
        else {asset_id: units}
    )
    for each, needed in given.items():
        _require_no_working_orders(state, each, each if making else named, "converted")
        own = dict(AllocationEngine.shares_of(state.allocation, each)).get(who, _ZERO)
        position = state.portfolio.positions.get(each)
        held = _ZERO if position is None else position.quantity
        if min(own, held) < needed:
            raise RuntimeValidationError(
                f"{who} asked to convert {needed} of {each}, holds {own} of its own, and the "
                f"account holds {held}: what is converted is held, and by whoever asks."
            )
    delivers = _arrives(state, record, terms, at)
    current = (
        _made(state, record, terms, units, who, at, rates, delivers)
        if making
        else _turned_into(state, record, terms, units, who, at, rates, delivers)
    )
    charged = ACCOUNTING_CONTEXT.add(
        ACCOUNTING_CONTEXT.multiply(units, terms.fee_per_unit), terms.fee
    )
    if charged:
        flow = CashFlow(
            CashFlowKind.FEE, -charged, terms.cash_currency or record.currency, asset_id,
            f"conversion:{who}",
        )  # fmt: skip
        current = evolve(
            current,
            portfolio=PortfolioEngine.apply_cash_flow(current.portfolio, flow, at),
            allocation=AllocationEngine.pay(
                current.allocation, asset_id, flow.currency, {who: flow.amount}
            ),
        )
    return _after_book_change(current, current.portfolio, at, rates)


def _arrives(
    state: ExecutionPipelineState, record: InstrumentRecord, terms: ConversionTerms, at: float
) -> float | None:
    """When what is received arrives, or ``None``: at once."""

    if terms.settles is None:
        return None
    calendar = state.config.calendars.calendar_for(record.exchange)
    if calendar is None:
        raise RuntimeValidationError(
            f"What {record.symbol} is converted into arrives by {record.exchange}'s calendar, and "
            "none is declared: declare it on ExecutionPipelineConfig.calendars."
        )
    day = calendar.trading_day_of(at) or calendar.local_datetime(at).date()
    arrives = settles_at(calendar, terms.settles, day)
    return arrives if arrives > at else None


def _shares_of_worth(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: ConversionTerms,
    rates: FxRates,
    at: float,
) -> dict[str, Decimal]:
    """The part of a unit's worth each component is, by asset, and of the cash, under ``""``.

    At the last price the run saw of each, in the account's currency. One component and no
    cash is the whole of it, and needs no price.
    """

    if len(terms.components) == 1 and not terms.cash_per_unit:
        return {terms.components[0].asset_id: _ONE}
    ctx = ACCOUNTING_CONTEXT
    base = state.portfolio.account.base_currency
    worth: dict[str, Decimal] = {}
    for component in terms.components:
        price = state.market_prices.get(component.asset_id)
        if price is None:
            raise RuntimeValidationError(
                f"The cost of {record.symbol} is carried by what each part of it is worth, and the "
                f"run has seen no price for {component.asset_id}."
            )
        declared = _declared(state, component.asset_id)
        currency = record.currency if declared is None else declared.currency
        value = ctx.multiply(ctx.multiply(component.units, price), _multiplier(
            _economics_of(state, component.asset_id)
        ))  # fmt: skip
        worth[component.asset_id] = _at_rate(state, value, currency, base, rates, at)
    if terms.cash_per_unit:
        currency = terms.cash_currency or record.currency
        worth[""] = _at_rate(state, terms.cash_per_unit, currency, base, rates, at)
    whole = sum(worth.values(), _ZERO)
    if whole <= 0:
        raise RuntimeValidationError(f"What {record.symbol} is converted into is worth nothing.")
    shares: dict[str, Decimal] = {}
    left = _ONE
    *others, last = worth
    for each in others:
        shares[each] = ctx.divide(worth[each], whole)
        left = ctx.subtract(left, shares[each])
    shares[last] = left
    return shares


def _at_rate(
    state: ExecutionPipelineState,
    amount: Decimal,
    currency: str,
    into: str,
    rates: FxRates,
    at: float,
) -> Decimal:
    if currency == into:
        return amount
    return ACCOUNTING_CONTEXT.multiply(amount, rates.rate_at(currency, into, at).rate)


def _turned_into(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: ConversionTerms,
    units: Decimal,
    who: str,
    at: float,
    rates: FxRates,
    arrives: float | None,
) -> ExecutionPipelineState:
    """``units`` of the instrument given up for its components and its cash."""

    shares = _shares_of_worth(state, record, terms, rates, at)
    exchange = HoldingExchange(
        record.asset_id,
        tuple(
            # A fraction of a unit is paid for at the last price the run saw, as cash in lieu.
            ExchangeLeg(
                each.asset_id,
                each.units,
                shares[each.asset_id],
                state.market_prices.get(each.asset_id),
            )
            for each in terms.components
        ),
        terms.cash_per_unit,
        terms.cash_currency,
        reference=f"conversion:{who}",
    )
    price = None
    if terms.paid_per_unit:
        currency = terms.cash_currency or record.currency
        price = ACCOUNTING_CONTEXT.multiply(units, terms.paid_per_unit), currency, shares
        free = _spendable(state, currency, at)
        if free < price[0]:
            raise RuntimeValidationError(
                f"Turning {units} {record.symbol} costs {price[0]} {currency}, and the account "
                f"has {free}."
            )
    return _exchanged_by_a_holder(state, exchange, {who: units}, at, rates, arrives, price)


def _exchanged_by_a_holder(
    state: ExecutionPipelineState,
    exchange: HoldingExchange,
    part: Mapping[str, Decimal],
    at: float,
    rates: FxRates,
    arrives: float | None,
    price: tuple[Decimal, str, Mapping[str, Decimal]] | None = None,
) -> ExecutionPipelineState:
    """Part of a holding exchanged, in the book and in each strategy's own.

    ``price`` is what its holder pays besides, in what currency, and the part of it each thing
    received carries: it cost that as well.
    """

    position = state.portfolio.positions[exchange.asset_id]
    owned = AllocationEngine.shares_of(state.allocation, exchange.asset_id)
    held, kept, shares = _exchanged_part(state, position, owned, part, at)
    plan = _exchange_plan(state, exchange, held, at, rates)
    ctx = ACCOUNTING_CONTEXT
    legs = tuple(
        (
            holding,
            _strategy_parts(
                tuple((sid, ctx.multiply(share, leg.ratio)) for sid, share in shares),
                holding.quantity,
            ),
        )
        for leg, holding in plan.legs
    )
    consideration = plan.consideration
    if price is not None:
        paid, currency, parts = price
        due = ctx.subtract(consideration.get(currency, _ZERO), paid)
        consideration = {**consideration, currency: due}
        legs = tuple(
            (
                replace(
                    holding,
                    basis=ctx.add(
                        holding.basis,
                        _at_rate(
                            state, ctx.multiply(paid, parts[holding.asset_id]), currency,
                            holding.currency, rates, at,
                        ),
                    ),
                ),
                given,
            )
            for holding, given in legs
        )  # fmt: skip
    return _booked(
        state, exchange.asset_id, legs, consideration, plan.realized, kept, dict(shares), at,
        rates, arrives, exchange.reference,
    )  # fmt: skip


def _booked(
    state: ExecutionPipelineState,
    given: str,
    legs: tuple[tuple[ExchangedHolding, Mapping[str, Decimal]], ...],
    consideration: Mapping[str, Decimal],
    realized: Decimal,
    kept: tuple[Decimal, Decimal] | None,
    shares: Mapping[str, Decimal],
    at: float,
    rates: FxRates,
    arrives: float | None,
    reference: str,
) -> ExecutionPipelineState:
    """What is given up leaves the book and what is received enters it, covering a short of it."""

    ctx = ACCOUNTING_CONTEXT
    portfolio = PortfolioEngine.apply_exchange(
        state.portfolio,
        given,
        tuple(holding for holding, _ in legs),
        None,
        consideration,
        realized,
        at,
        reference,
        pays_at=arrives,
        kept=kept,
        delivers=None
        if arrives is None
        else {holding.asset_id: (arrives, parts) for holding, parts in legs},
        convention=None if arrives is None else DeliveryConvention(),
        covers=True,
    )
    current = evolve(state, portfolio=portfolio)
    allocation = _with_what_it_was_exchanged_for(state.allocation, given, consideration, shares)
    closed = shares
    for number, (holding, parts) in enumerate(legs):
        size = _multiplier(holding.economics)
        allocation = AllocationEngine.apply_lifecycle(
            allocation, given, closed, holding.asset_id, parts,
            _in_budget_currency(
                state, ctx.multiply(holding.price, size), holding.currency, rates, at
            ),
        )  # fmt: skip
        closed = {}
        current = _covered(
            current, state.portfolio, holding, parts, at,
            f"CONVERSION-{holding.asset_id}-{instant_key(at)}-{reference}-{given}-{number}",
        )  # fmt: skip
    return evolve(current, allocation=allocation)


def _made(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: ConversionTerms,
    units: Decimal,
    who: str,
    at: float,
    rates: FxRates,
    arrives: float | None,
) -> ExecutionPipelineState:
    """``units`` of the instrument made of its components, and of the cash that goes with them.

    Each component becomes the part of the units its worth is of theirs, carrying its cost, and
    the cash buys the rest at what it is: together they are the units, whole.
    """

    ctx = ACCOUNTING_CONTEXT
    currency = terms.cash_currency or record.currency
    if terms.cash_per_unit and currency != record.currency:
        raise RuntimeValidationError(
            f"A unit of {record.symbol} is made with cash in {currency}, and is itself priced in "
            f"{record.currency}: convert the cash first."
        )
    shares = _shares_of_worth(state, record, terms, rates, at)
    economics = _economics_of(state, record.asset_id)
    size = _multiplier(economics)
    reference = f"conversion:{who}"
    left = units
    current = state
    last = terms.components[-1].asset_id if not terms.cash_per_unit else ""
    for each in terms.components:
        asset_id = each.asset_id
        made = left if asset_id == last else ctx.multiply(units, shares[asset_id])
        left = ctx.subtract(left, made)
        owned = AllocationEngine.shares_of(current.allocation, asset_id)
        held, kept, given = _exchanged_part(
            current, current.portfolio.positions[asset_id], owned,
            {who: ctx.multiply(units, each.units)}, at,
        )  # fmt: skip
        basis = _at_rate(state, held.basis, held.currency, record.currency, rates, at)
        price = state.market_prices.get(record.asset_id)
        if price is None:
            price = ctx.divide(basis, ctx.multiply(made, size))
        received = ExchangedHolding(record.asset_id, made, basis, price, record.currency, economics)
        current = _booked(
            current, asset_id, ((received, {who: made}),), {}, _ZERO, kept, dict(given), at, rates,
            arrives, reference,
        )  # fmt: skip
    if not terms.cash_per_unit:
        return current
    price = ctx.divide(ctx.multiply(units, terms.cash_per_unit), ctx.multiply(left, size))
    portfolio = PortfolioEngine.apply_fill(
        current.portfolio, record.asset_id, left, price, _ZERO, at, currency, economics=economics,
        settles_at=arrives,
    )  # fmt: skip
    traded = _with_what_it_traded(
        current, record.asset_id, left, price, currency, economics, _contributions({who: left})
    )
    current = evolve(current, allocation=traded)
    current = _recorded(
        current, portfolio, record.asset_id, left, price, at, economics or CASH_EQUITY,
        {who: left}, f"CONVERSION-{record.asset_id}-{instant_key(at)}-{reference}-cash",
    )  # fmt: skip
    allocation = AllocationEngine.apply_lifecycle(
        current.allocation, record.asset_id, {}, record.asset_id, {who: left},
        _in_budget_currency(current, ctx.multiply(price, size), currency, rates, at),
    )  # fmt: skip
    return evolve(current, allocation=allocation)
