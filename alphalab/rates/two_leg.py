"""A swap of any two legs, valued: a basis swap, a cross-currency swap (v4.5, ADR-0113).

:class:`~alphalab.rates.terms.TwoLegSwapTerms` states two sides, each a currency and a leg, and
what of their notionals changes hands. Each side is worth, in its own currency and off its own
curves, the interest it has still to pay and the principal it has still to exchange::

    sum(N_i * rate_i * tau_i * D(t_i)) + sum(moved_j * D(d_j))

where a side's principal is lent at the start, returned at the end, and moves between two periods
by what the notional falls. The swap is what one unit receives less what it pays, in the currency
its terms name, the other side's at the spot rate of the day.

Two currencies need two discount curves that agree with each other: the forward exchange rate
between them is ``spot * D(t) / D'(t)``, and a pair that does not give the market's prices the
swap at something else. A market's basis is in one of the curves, and which is the caller's to say
by supplying them.

A notional that is set again
----------------------------
Where the terms say so (:class:`~alphalab.rates.terms.FxReset`), one side's notional is restated at
the start of each period but the first at the exchange rate of the day. One already fixed is read
from the fixings, and one to come is the forward rate's.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from alphalab.common.arithmetic import in_accounting_context
from alphalab.conventions.business_days import subtract_business_days
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.pricing import (
    CouponPeriod,
    Fixings,
    Valuation,
    _fixing,
    _floating_rate,
    _key,
    _leg_accrued,
    leg_periods,
    period_notional,
)
from alphalab.rates.terms import (
    FloatingLeg,
    PrincipalExchange,
    SwapSide,
    TwoLegSwapTerms,
    resolve_calendars,
)

__all__ = ["reset_days", "value_two_leg_swap"]


def reset_days(
    terms: TwoLegSwapTerms,
    side: SwapSide,
    periods: Sequence[CouponPeriod],
    calendars: Mapping[str, TradingDayCalendar],
) -> tuple[date | None, ...]:
    """When each period's notional is set again, ``None`` where it is the leg's own.

    Raises:
        RatesInputError: If a calendar the reset names is not supplied.
    """

    reset = terms.reset
    if reset is None or side.currency != reset.currency:
        return (None,) * len(periods)
    found = resolve_calendars(reset.calendars, calendars, "A reset")
    try:
        return (
            None,
            *(subtract_business_days(p.start, reset.lag, found) for p in periods[1:]),
        )
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc


def _curves(
    terms: TwoLegSwapTerms,
    discounts: Mapping[str, DiscountCurve],
    projections: Mapping[str, DiscountCurve],
) -> tuple[date, list[tuple[str, DiscountCurve]]]:
    """The day every curve is from, and each one the swap reads, by what it is read for."""

    named: list[tuple[str, DiscountCurve]] = []
    for side in (terms.receives, terms.pays):
        wanted = [("discount", side.currency, discounts)]
        if isinstance(side.leg, FloatingLeg):
            wanted.append(("projection", side.leg.index, projections))
        for role, key, supplied in wanted:
            curve = supplied.get(key)
            if not isinstance(curve, DiscountCurve):
                raise RatesInputError(f"The swap reads a {role} curve for {key}, and has none.")
            if curve.currency != side.currency:
                raise RatesInputError(
                    f"The {role} curve {curve.name!r} for {key} is in {curve.currency}, and that "
                    f"side is paid in {side.currency}."
                )
            if (f"{role}:{key}", curve) not in named:
                named.append((f"{role}:{key}", curve))
    anchors = {curve.anchor for _, curve in named}
    if len(anchors) != 1:
        raise RatesInputError(
            f"A valuation is as of one date, and the curves are from {sorted(anchors)}."
        )
    return anchors.pop(), named


def _spot(terms: TwoLegSwapTerms, spot: Decimal | None) -> dict[str, float]:
    """What one unit of each side's currency is, in the swap's."""

    other = {terms.receives.currency, terms.pays.currency} - {terms.currency}
    if not other:
        if spot is not None:
            raise RatesInputError(
                f"The swap is in {terms.currency} alone: an exchange rate would be read by nothing."
            )
        return {terms.currency: 1.0}
    (foreign,) = other
    if not isinstance(spot, Decimal) or not spot.is_finite() or spot <= 0:
        raise RatesInputError(
            f"The swap is valued in {terms.currency}, and one of its sides is in {foreign}: state "
            f"what one {foreign} is worth, a positive Decimal, got {spot!r}."
        )
    return {terms.currency: 1.0, foreign: float(spot)}


@in_accounting_context
def value_two_leg_swap(
    terms: TwoLegSwapTerms,
    *,
    discounts: Mapping[str, DiscountCurve],
    projections: Mapping[str, DiscountCurve],
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
    spot: Decimal | None = None,
) -> Valuation:
    """The swap's value to one unit held, in its terms' currency, on the curves' date.

    Args:
        terms: The swap's terms.
        discounts: The curve each side is discounted at, by currency.
        projections: The curve each floating side's forwards are read off, by its index.
        calendars: Each calendar the terms name, by id.
        fixings: Each fixing a period fixed before the valuation date reads, and each
            exchange rate a notional was set again at.
        spot: What one unit of the other side's currency is worth in the terms', for a swap of
            two. Refused for a swap of one.

    ``Valuation.legs`` is what each side is worth in the terms' currency, principal included;
    ``annuity`` the received side's, in its own currency, and ``par_rate`` the rate, or the
    spread, that side would pay for the swap to be worth nothing.

    Raises:
        RatesInputError: If a curve, a calendar, a fixing or the exchange rate is missing, the
            curves are not from one date, or the swap has nothing left to pay.
        CurveRangeError: If a payment lies beyond a curve that states no extrapolation.
    """

    if not isinstance(terms, TwoLegSwapTerms):
        raise RatesInputError(f"terms are TwoLegSwapTerms, got {terms!r}.")
    as_of, named = _curves(terms, discounts, projections)
    worth = _spot(terms, spot)
    read: dict[tuple[str, date], Decimal] = {}
    sides = (("receives", terms.receives, terms.pays), ("pays", terms.pays, terms.receives))
    placed: list[tuple[str, tuple[CouponPeriod, ...]]] = []
    values, accruals = [], []
    annuity, left = 0.0, False
    for name, side, other in sides:
        leg, discount = side.leg, discounts[side.currency]
        periods = leg_periods(leg, terms.start, terms.length, calendars)
        placed.append((name, periods))
        notionals = _notionals(terms, side, other, periods, as_of, discounts, worth, calendars,
                               fixings, read)  # fmt: skip
        pieces = []
        for held, period in zip(notionals, periods, strict=True):
            if period.pays <= as_of:
                continue
            left = True
            weight = held * period.accrual * discount.discount(period.pays)
            if name == "receives":
                annuity += weight
            rate = (
                _floating_rate(leg, period, as_of, projections[leg.index], fixings, read)
                + float(leg.spread)
                if isinstance(leg, FloatingLeg)
                else float(leg.rate)
            )
            pieces.append(weight * rate)
        for day, moved in _principal(terms, periods, notionals):
            if day > as_of:
                left = True
                pieces.append(moved * discount.discount(day))
        values.append(math.fsum(pieces) * worth[side.currency])
        accrued = _leg_accrued(leg, periods, as_of, fixings, read, notionals.__getitem__)
        accruals.append(accrued * worth[side.currency])
    if not left:
        raise RatesInputError(f"On {as_of} the swap has nothing left to value.")
    received, paid = values
    leg = terms.receives.leg
    stated = float(leg.spread if isinstance(leg, FloatingLeg) else leg.rate)
    short = (received - paid) / worth[terms.receives.currency]
    return Valuation(
        as_of,
        terms.currency,
        received - paid,
        (("receives", received), ("pays", paid)),
        accruals[0] - accruals[1],
        stated - short / annuity if annuity else None,
        annuity,
        _key("two_leg_swap", terms, as_of, named, tuple(placed), read,
             () if spot is None else (f"spot={spot}",)),
    )  # fmt: skip


def _notionals(
    terms: TwoLegSwapTerms,
    side: SwapSide,
    other: SwapSide,
    periods: Sequence[CouponPeriod],
    as_of: date,
    discounts: Mapping[str, DiscountCurve],
    worth: Mapping[str, float],
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> tuple[float, ...]:
    """Each period's notional: its own, or the other side's at the rate it is set again at."""

    held = []
    for day, period in zip(reset_days(terms, side, periods, calendars), periods, strict=True):
        if day is None:
            held.append(float(period_notional(side.leg, period)))
            continue
        assert terms.reset is not None
        if day < as_of:
            rate = _fixing(fixings, terms.reset.index, day, read)
        else:
            grown = discounts[other.currency].discount(period.start)
            rate = worth[other.currency] / worth[side.currency] * grown
            rate /= discounts[side.currency].discount(period.start)
        held.append(float(other.leg.notional) * rate)
    return tuple(held)


def _principal(
    terms: TwoLegSwapTerms, periods: Sequence[CouponPeriod], notionals: Sequence[float]
) -> list[tuple[date, float]]:
    """What of a side's notional moves on each day, to whoever receives its interest."""

    if terms.exchange is PrincipalExchange.NONE:
        return []
    flows = []
    if terms.exchange is PrincipalExchange.INITIAL_AND_FINAL:
        flows.append((periods[0].start, -notionals[0]))
    for number, period in enumerate(periods):
        after = notionals[number + 1] if number + 1 < len(periods) else 0.0
        if notionals[number] != after:
            flows.append((period.end, notionals[number] - after))
    return flows
