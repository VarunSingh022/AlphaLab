"""What an account's margin agreements require of its FX forwards (v4.4, ADR-0085).

An :class:`~alphalab.portfolio.agreements.FxMarginAgreement` states a dealer's
terms. :func:`fx_margin_positions` reads each of an account's against its book at
one instant, in the agreement's collateral currency and at the rates supplied:

* the **exposure** is what the deals under it net to, for a pair, or for a pair
  and value date, as the agreement nets them. A deliverable forward counts until
  its value date, a non-deliverable one until its fixing;
* their **value** is what the account's equity holds for them: the cash they are
  still to move, at spot, and what the account's
  :class:`~alphalab.portfolio.forwards.ForwardValuationPolicy` adds to it;
* the dealer's **claim** is each exposure at its rate, less that value;
* the **requirement** is the claim beyond the agreement's threshold, or, when the
  claim is the account's, beyond the dealer's. It is negative for what the dealer
  is to post.

A requirement is rounded once, to the currency's minor unit, and a transfer is
rounded as the agreement states. Nothing here moves collateral: a run does
(:meth:`~alphalab.portfolio.engine.PortfolioEngine.move_collateral`), at a deal
that raises what is required and at the end of every step.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.common.currency_units import CurrencyUnits
from alphalab.portfolio.agreements import FxMarginAgreement, FxNetting
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.money import ZERO_MONEY, to_money
from alphalab.portfolio.valuation import forward_amounts

__all__ = [
    "FxMarginExposure",
    "FxMarginPosition",
    "fx_margin_positions",
]

_ZERO = Decimal("0")

#: What one exposure is of: a pair, and its value date where the dates net apart.
type NettedPair = tuple[str, str, date | None]


@dataclass(frozen=True, slots=True)
class FxMarginExposure:
    """What the deals under an agreement net to, for one pair or one value date of it.

    Attributes:
        base: The pair's base currency.
        quote: The pair's quote currency.
        value_date: The date, when the agreement nets each apart; ``None`` when it
            nets the pair.
        notional: Units of the base, signed: bought positive. Zero for deals that
            offset each other.
    """

    base: str
    quote: str
    value_date: date | None
    notional: Decimal


@dataclass(frozen=True, slots=True)
class FxMarginPosition:
    """What one margin agreement requires at one instant, and what is posted.

    Every amount is in the agreement's collateral currency.

    Attributes:
        agreement: The terms.
        exposures: What its deals net to, in the order of its rates and then by
            value date.
        value: What its unsettled deals are worth to the account. Not rounded.
        claim: What the dealer claims at the initial rates; negative when the
            account claims it. Not rounded.
        initial: What is required at the initial rates; negative for what the
            dealer is to post.
        maintenance: What is required at the maintenance rates, signed likewise.
        posted: What the dealer holds; negative for the dealer's cash the account
            holds.
        unsettled: Whether a deal under it has yet to settle.
    """

    agreement: FxMarginAgreement
    exposures: tuple[FxMarginExposure, ...]
    value: Decimal
    claim: Decimal
    initial: Decimal
    maintenance: Decimal
    posted: Decimal
    unsettled: bool

    @property
    def due(self) -> Decimal:
        """What the agreement moves now: posted by the account, or returned when negative.

        Below the maintenance requirement, what restores the initial one; above
        the initial one, the excess; nothing between them, or when it is less
        than the agreement moves. All of what is posted, whatever the least it
        moves, once no deal is left.
        """

        if not self.unsettled:
            return -self.posted
        if self.maintenance <= self.posted <= self.initial:
            return _ZERO
        return collateral_transfer(self.agreement, self.initial - self.posted)


def collateral_transfer(agreement: FxMarginAgreement, difference: Decimal) -> Decimal:
    """``difference`` between what is required and posted, as ``agreement`` moves it.

    A multiple of the agreement's rounding: up when the account posts it, down
    when it is returned. Nothing when that is less than its minimum transfer.
    """

    multiple = agreement.rounding
    steps = ACCOUNTING_CONTEXT.divide(difference, multiple).to_integral_value(ROUND_CEILING)
    moved = ACCOUNTING_CONTEXT.multiply(steps, multiple)
    return moved if moved.copy_abs() >= agreement.minimum_transfer else _ZERO


def netted_notionals(
    state: PortfolioState, agreement: FxMarginAgreement, as_of: float
) -> dict[NettedPair, Decimal]:
    """What the deals under ``agreement`` net to at ``as_of``, in the order dealt."""

    apart = agreement.netting is FxNetting.VALUE_DATE
    nets: dict[NettedPair, Decimal] = {}
    for entry in state.unsettled:
        deal = entry.forward
        if deal is None or entry.agreement != agreement.dealer or not entry.pending_at(as_of):
            continue
        pair = (deal.base, deal.quote, deal.value_date if apart else None)
        nets[pair] = ACCOUNTING_CONTEXT.add(nets.get(pair, _ZERO), deal.notional)
    return nets


def converted(amount: Decimal, currency: str, to: str, rates: FxRates, as_of: float) -> Decimal:
    """``amount`` of ``currency`` in ``to`` at the supplied rate, unrounded."""

    if currency == to or not amount:
        return amount
    return ACCOUNTING_CONTEXT.multiply(amount, rates.rate_at(currency, to, as_of).rate)


@in_accounting_context
def value_under(
    state: PortfolioState, agreement: FxMarginAgreement, currency: str, rates: FxRates, as_of: float
) -> Decimal:
    """What the unsettled deals under ``agreement`` are worth in ``currency``, unrounded."""

    amounts = forward_amounts(state, rates, as_of, agreement=agreement.dealer)
    for entry in state.unsettled:
        if entry.agreement == agreement.dealer and entry.pending_at(as_of):
            amounts = amounts.add(entry.cash, entry.currency)
    return sum(
        (converted(amount, held, currency, rates, as_of) for held, amount in amounts.items()),
        _ZERO,
    )


@in_accounting_context
def claims(
    agreement: FxMarginAgreement,
    notionals: Mapping[NettedPair, Decimal],
    value: Decimal,
    rates: FxRates,
    as_of: float,
) -> tuple[Decimal, Decimal]:
    """What the dealer claims for ``notionals``, of deals worth ``value``: initial, maintenance.

    In the agreement's currency, unrounded; negative for what the account claims.
    """

    initial = maintenance = -value
    for (base, quote, _), notional in notionals.items():
        rate = agreement.rate_for(base, quote)
        assert rate is not None  # a deal is under the agreement that covers its pair
        size = converted(notional.copy_abs(), base, agreement.currency, rates, as_of)
        initial += size * rate.initial
        maintenance += size * rate.maintenance
    return initial, maintenance


def required(agreement: FxMarginAgreement, claim: Decimal, units: CurrencyUnits) -> Decimal:
    """What ``agreement`` requires for ``claim``, rounded once to its currency's minor unit."""

    return to_money(agreement.requirement(claim), agreement.currency, units)


def fx_margin_position(
    state: PortfolioState, agreement: FxMarginAgreement, rates: FxRates, as_of: float
) -> FxMarginPosition:
    """What ``agreement`` requires of ``state`` at ``as_of``, and what is posted.

    See :func:`fx_margin_positions`, which reads every agreement of the account.
    """

    units = state.account.currency_units
    notionals = netted_notionals(state, agreement, as_of)
    value = value_under(state, agreement, agreement.currency, rates, as_of)
    initial, maintenance = claims(agreement, notionals, value, rates, as_of)
    order = {rate.pair: position for position, rate in enumerate(agreement.rates)}
    return FxMarginPosition(
        agreement,
        tuple(
            FxMarginExposure(base, quote, dated, notional)
            for (base, quote, dated), notional in sorted(
                notionals.items(),
                key=lambda item: (order[item[0][:2]], item[0][2] or date.min),
            )
        ),
        value,
        initial,
        required(agreement, initial, units),
        required(agreement, maintenance, units),
        state.cash.posted.get(agreement.dealer, ZERO_MONEY),
        any(
            entry.agreement == agreement.dealer and entry.pending_at(as_of)
            for entry in state.unsettled
        ),
    )


def fx_margin_positions(
    state: PortfolioState, rates: FxRates, as_of: float
) -> tuple[FxMarginPosition, ...]:
    """What each of the account's margin agreements requires at ``as_of``, in their order.

    Empty for an account that states none.

    Raises:
        MissingRateError, FutureDatedRateError, StaleRateError: If a currency its
            deals are in has no usable rate to the agreement's.
        MissingForwardError: If the account values its forwards and a deal's
            curve does not reach it.
    """

    return tuple(
        fx_margin_position(state, agreement, rates, as_of) for agreement in state.account.agreements
    )
