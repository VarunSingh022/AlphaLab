"""Exchanges of one holding for another, and the adjustments they need first.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

import decimal
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import ForwardContractTerms, FutureTerms, OptionTerms
from alphalab.portfolio.corporate_actions import (
    ExchangedHolding,
    ExchangeLeg,
    HoldingExchange,
    Split,
    _ExtinguishedHolding,
)
from alphalab.portfolio.fx import FxRates, MissingRateError, StaleRateError
from alphalab.portfolio.position import Position
from alphalab.runtime._pipeline.economics import _multiplier
from alphalab.runtime._pipeline.instruments import _declared, _deliverable_multiplier
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime.exceptions import RuntimeValidationError


@dataclass(frozen=True, slots=True)
class _ExchangePlan:
    """What a holding exchange moves, planned before anything does (FUT-021)."""

    legs: tuple[tuple[ExchangeLeg, ExchangedHolding], ...]
    retained_basis: Decimal | None
    consideration: Mapping[str, Decimal]
    realized: Decimal

    @property
    def received(self) -> tuple[ExchangedHolding, ...]:
        return tuple(holding for _, holding in self.legs)


def _exchange_plan(
    state: ExecutionPipelineState,
    exchange: HoldingExchange,
    held: Position,
    at: float,
    rates: FxRates,
) -> _ExchangePlan:
    """Apportion a holding's basis and units across an exchange's legs and cash, or refuse it."""

    ctx = ACCOUNTING_CONTEXT
    sign = Decimal("1") if held.quantity > 0 else Decimal("-1")
    units = held.quantity.copy_abs()
    basis = held.basis
    source = held.currency
    account_units = state.portfolio.account.currency_units

    def convert(amount: Decimal, from_currency: str, to_currency: str) -> Decimal:
        if from_currency == to_currency or not amount:
            return amount
        try:
            return rates.convert(
                amount, from_currency, to_currency, at, units=account_units
            ).converted
        except (MissingRateError, StaleRateError) as error:
            raise RuntimeValidationError(
                f"The exchange of {exchange.asset_id} moves {from_currency} into {to_currency} at "
                f"{at!r}, and needs a rate the run holds then: {error}"
            ) from None

    def carries_a_basis(named: str, economics: InstrumentEconomics | None) -> None:
        if economics is not None and economics.value is not None:
            raise RuntimeValidationError(
                f"The exchange of {exchange.asset_id} moves the basis of {named}, a contract "
                "worth no multiple of its price: what it is carried at is what it was worth when "
                "it was last settled, and no part of another holding's cost."
            )
        if economics is not None and not economics.settlement.pays_notional:
            raise RuntimeValidationError(
                f"The exchange of {exchange.asset_id} moves the basis of {named}, whose gains are "
                "paid as they are made: it has no cost to give another holding or to take from "
                "one. Settle it at its last price (ContractSettlement), and trade the other."
            )

    carries_a_basis(exchange.asset_id, held.economics)
    legs: list[tuple[ExchangeLeg, ExchangedHolding]] = []
    consideration: dict[str, Decimal] = {}
    realized = Decimal("0")
    for leg in exchange.legs:
        record = _declared(state, leg.asset_id)
        if state.config.instruments is not None and record is None:
            raise RuntimeValidationError(
                f"The exchange of {exchange.asset_id} delivers {leg.asset_id}, which the run's "
                "registry does not declare; nothing can be delivered that the book cannot name."
            )
        currency = source if record is None else record.currency
        economics = None if record is None else record.economics
        carries_a_basis(leg.asset_id, economics)
        booked = (
            economics_for(record.asset_type, economics, record.symbol)
            if record is not None
            else None
        )
        received = ctx.multiply(units, leg.ratio)
        whole = received if booked is None else _whole_part(state, booked, received)
        fraction = ctx.subtract(received, whole)
        carried = ctx.multiply(basis, leg.basis_share)
        if fraction:
            if leg.in_lieu_price is None:
                raise RuntimeValidationError(
                    f"The exchange of {exchange.asset_id} delivers {received} {leg.asset_id}, of "
                    f"which {fraction} is less than a unit the book can hold, and declares no "
                    "in-lieu price for it (ExchangeLeg.in_lieu_price)."
                )
            fraction_basis = ctx.divide(ctx.multiply(carried, fraction), received)
            carried = ctx.subtract(carried, fraction_basis)
            paid = ctx.multiply(ctx.multiply(fraction, leg.in_lieu_price), _multiplier(economics))
            consideration[currency] = ctx.add(
                consideration.get(currency, Decimal("0")), ctx.multiply(sign, paid)
            )
            realized = ctx.add(
                realized,
                ctx.multiply(sign, ctx.subtract(convert(paid, currency, source), fraction_basis)),
            )
        if not whole:
            continue
        leg_basis = convert(carried, source, currency)
        price = state.market_prices.get(leg.asset_id)
        if price is None:
            price = ctx.divide(leg_basis, ctx.multiply(whole, _multiplier(economics)))
        legs.append(
            (
                leg,
                ExchangedHolding(
                    leg.asset_id, ctx.multiply(sign, whole), leg_basis, price, currency, economics
                ),
            )
        )
    if exchange.cash_per_unit:
        currency = exchange.cash_currency or source
        if currency not in _settlement_currencies(state):
            raise RuntimeValidationError(
                f"The exchange of {exchange.asset_id} pays cash in {currency}, which the run does "
                "not settle: declare it in ExecutionPipelineConfig.also_settles."
            )
        paid = ctx.multiply(units, exchange.cash_per_unit)
        consideration[currency] = ctx.add(
            consideration.get(currency, Decimal("0")), ctx.multiply(sign, paid)
        )
        share = ctx.multiply(basis, exchange.cash_basis_share)
        realized = ctx.add(
            realized, ctx.multiply(sign, ctx.subtract(convert(paid, currency, source), share))
        )
    elif isinstance(exchange, _ExtinguishedHolding):
        # A worthless delisting (v4.4, FUT-050): the whole basis realized against
        # nothing -- a long's loss, a short's gain -- and no cash moves.
        realized = ctx.add(realized, ctx.multiply(sign, ctx.minus(basis)))
    retained = (
        None
        if exchange.retained_basis_share is None
        else ctx.multiply(basis, exchange.retained_basis_share)
    )
    return _ExchangePlan(tuple(legs), retained, consideration, realized)


def _settlement_currencies(state: ExecutionPipelineState) -> frozenset[str]:
    config = state.config
    return frozenset({config.currency, *config.also_settles})


def _held_or_working(state: ExecutionPipelineState) -> Mapping[str, None]:
    """What the account holds, what its strategies hold against each other, and what is on order."""

    return dict.fromkeys(
        (
            *state.portfolio.positions,
            *(
                asset_id
                for held in (state.allocation.strategy_positions or {}).values()
                for asset_id, units in sorted(held.items())
                if units
            ),
            *(o for o in state.oms.working_by_asset if state.oms.working_orders_for(o)),
        )
    )


def _require_exchange_adjusted(
    state: ExecutionPipelineState, exchange: HoldingExchange, timestamp: float
) -> None:
    """Refuse an exchange of an instrument a held or working contract delivers, unless adjusted.

    A contract on the exchanged instrument keeps its economics only if its terms
    say what it delivers from the exchange's instant: it must declare an
    adjustment effective then -- an exchange's is the issuer's and the clearing
    house's published one, declared, not derived here. A future delivering it is
    refused: futures' terms are not adjusted (FUT-021).
    """

    _require_conversions_restated(
        state, exchange.asset_id, None, timestamp, gone=not exchange.retained
    )

    assets = _held_or_working(state)
    for asset_id in assets:
        if asset_id == exchange.asset_id:
            continue
        record = _declared(state, asset_id)
        terms = None if record is None else record.terms
        if terms is None:
            continue
        named = f"{record.symbol} on {record.exchange}"  # type: ignore[union-attr]
        if isinstance(terms, FutureTerms | ForwardContractTerms):
            if terms.deliverable is not None and terms.deliverable.asset_id == exchange.asset_id:
                raise RuntimeValidationError(
                    f"{named} delivers {exchange.asset_id}, which is exchanged at {timestamp!r}; "
                    "a future's or a forward's delivery is not adjusted for an exchange. Close "
                    "it before."
                )
            continue
        if not isinstance(terms, OptionTerms):
            continue  # an FX deal, a swap or an FRA delivers no instrument
        before = replace(
            terms, adjustments=tuple(a for a in terms.adjustments if a.effective_at < timestamp)
        ).effective(timestamp)
        if exchange.asset_id not in {d.asset_id for d in before.deliverables}:
            continue
        if not any(a.effective_at == timestamp for a in terms.adjustments):
            raise RuntimeValidationError(
                f"{named} delivers {exchange.asset_id}, which is exchanged at {timestamp!r}, and "
                "declares no adjustment effective then: it would deliver an instrument that no "
                "longer trades as it was. Declare its adjusted terms (OptionTerms.adjustments)."
            )


def _require_conversions_restated(
    state: ExecutionPipelineState,
    moved: str,
    ratio: Decimal | None,
    timestamp: float,
    *,
    gone: bool = False,
) -> None:
    """Refuse a split or an exchange that leaves a held instrument converting on stale terms.

    A convertible bond of 25 shares is one of 50 after a two-for-one split of the share, and a
    receipt that itself splits two for one stands for half as much. The record says so by a
    revision effective at the instant (ADR-0107): the terms before, restated by ``ratio``. An
    exchange, whose ``ratio`` is ``None``, is restated as its issuer says, and only that it is
    can be asked (ADR-0111). ``gone`` says that nobody holds ``moved`` after it: what it was
    converted into then matters to nobody.
    """

    registry = state.config.instruments
    if registry is None:
        return
    ctx = ACCOUNTING_CONTEXT
    for asset_id in _held_or_working(state):
        whole = registry.declared.record_for(asset_id)
        if whole is None or whole.conversion is None:
            continue
        earlier = tuple(each for each in whole.revisions if each.effective_at < timestamp)
        before = replace(whole, revisions=earlier).as_of(timestamp).conversion
        after = whole.as_of(timestamp).conversion
        assert before is not None and after is not None
        was = {each.asset_id: each.units for each in before.components}
        if (asset_id == moved and gone) or (asset_id != moved and moved not in was):
            continue
        named = f"{whole.symbol} on {whole.exchange}"
        restated = any(
            each.effective_at == timestamp and each.conversion is not None
            for each in whole.revisions
        )
        if ratio is None:
            if restated:
                continue
            raise RuntimeValidationError(
                f"{named} is converted into {moved}, which is exchanged at {timestamp!r}, and "
                "states no terms from then: say what it is converted into "
                "(TermsRevision.conversion)."
            )
        expected = {
            each: ctx.divide(units, ratio)
            if asset_id == moved
            else (ctx.multiply(units, ratio) if each == moved else units)
            for each, units in was.items()
        }
        if not restated or {each.asset_id: each.units for each in after.components} != expected:
            raise RuntimeValidationError(
                f"{named} is converted by the units of before {moved} splits {ratio} for one at "
                f"{timestamp!r}: state its terms from then (TermsRevision.conversion), into "
                f"{', '.join(f'{units} {each}' for each, units in expected.items())}."
            )


def _require_adjusted_for(state: ExecutionPipelineState, split: Split, timestamp: float) -> None:
    """Refuse a split of an instrument a held or working contract delivers, unless it is adjusted.

    A contract on the split instrument keeps its economics only if its terms say
    what it delivers afterwards: an option declaring, effective at the split's
    instant, the adjustment :meth:`~alphalab.instrument.terms.OptionTerms.split_adjusted`
    implies -- the split instrument's units times the ratio, everything else the
    same. Anything else would deliver the pre-split units at the pre-split strike,
    half the value of a two-for-one split's, so it is refused, naming the
    contract (FUT-016). Contracts are read by the keyed lookup alone, for the
    assets the book holds or works.
    """

    _require_conversions_restated(state, split.asset_id, split.ratio, timestamp)

    assets = _held_or_working(state)
    for asset_id in assets:
        if asset_id == split.asset_id:
            continue
        record = _declared(state, asset_id)
        if record is None or record.terms is None:
            continue
        terms = record.terms
        named = f"{record.symbol} on {record.exchange}"
        if isinstance(terms, FutureTerms | ForwardContractTerms):
            if terms.deliverable is not None and terms.deliverable.asset_id == split.asset_id:
                raise RuntimeValidationError(
                    f"{named} delivers {split.asset_id}, which splits at {timestamp!r}; a "
                    "future's or a forward's delivery is not adjusted for a split. Close it "
                    "before the split."
                )
            continue
        if not isinstance(terms, OptionTerms):
            continue  # an FX deal, a swap or an FRA delivers no instrument
        before = replace(
            terms, adjustments=tuple(a for a in terms.adjustments if a.effective_at < timestamp)
        ).effective(timestamp)
        if split.asset_id not in {d.asset_id for d in before.deliverables}:
            continue
        declared = [a for a in terms.adjustments if a.effective_at == timestamp]
        expected = before.split_adjusted(split.asset_id, split.ratio, timestamp).adjustments[-1]
        if not declared:
            raise RuntimeValidationError(
                f"{named} delivers {split.asset_id}, which splits {split.ratio} for one at "
                f"{timestamp!r}, and declares no adjustment effective then: it would deliver "
                "the units of before the split at the strike of before it. Declare its "
                "adjusted terms (OptionTerms.split_adjusted)."
            )
        (adjustment,) = declared
        if (
            adjustment.strike,
            adjustment.deliverable,
            adjustment.basket,
            adjustment.cash_per_contract,
        ) != (
            expected.strike,
            expected.deliverable,
            expected.basket,
            expected.cash_per_contract,
        ):
            raise RuntimeValidationError(
                f"{named} declares an adjustment at {timestamp!r} that does not preserve its "
                f"economics under a {split.ratio} split of {split.asset_id}: it delivers "
                f"{adjustment.deliverable}, {adjustment.basket} at {adjustment.strike}, and the "
                f"split implies {expected.deliverable}, {expected.basket} at {expected.strike}."
            )


def _observed(state: ExecutionPipelineState, asset_id: str, named: str, why: str) -> Decimal:
    """The last price the run observed for ``asset_id``, or a refusal saying why it was needed."""

    price = state.market_prices.get(asset_id)
    if price is None:
        raise RuntimeValidationError(
            f"{named} {why} at the price the run has observed for {asset_id}, and it has "
            "observed none."
        )
    return price


def _package_values(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: OptionTerms,
    timestamp: float,
) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Each deliverable's observed value and multiplier, by asset (FUT-016)."""

    named = f"{record.symbol} on {record.exchange}"
    values = {
        d.asset_id: _observed(state, d.asset_id, named, "values its package")
        for d in terms.deliverables
    }
    multipliers = {
        d.asset_id: _deliverable_multiplier(state, record, d) for d in terms.deliverables
    }
    return values, multipliers


def _whole_part(
    state: ExecutionPipelineState, economics: InstrumentEconomics, units: Decimal
) -> Decimal:
    """The part of ``units`` a book can hold: whole lots, or whole units if the run trades them.

    Whole units too of an instrument whose venue takes the odd part of a holding (V45-F04):
    what an issuer gives is held, and sold, by the share.
    """

    lot = economics.lot
    if lot is not None and lot.closes_remainder:
        return units.to_integral_value(rounding=decimal.ROUND_DOWN)
    if lot is not None:
        steps = ACCOUNTING_CONTEXT.divide(units, lot.lot_size).to_integral_value(
            rounding=decimal.ROUND_DOWN
        )
        return ACCOUNTING_CONTEXT.multiply(steps, lot.lot_size)
    if state.config.allocation_constraints.enforce_integer_quantities:
        return units.to_integral_value(rounding=decimal.ROUND_DOWN)
    return units
