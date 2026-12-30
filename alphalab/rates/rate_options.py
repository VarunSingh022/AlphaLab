"""Caps, floors and swaptions, by a model the caller states (v4.5, ADR-0113).

A cap pays each period's rate above its strike, and a floor what it is below. A swaption is the
right to enter a swap at a stated rate on a day, and is worth its annuity times an option on the
rate the swap would then be fair at::

    caplet   = N tau D(t) E[max(L - K, 0)]
    swaption = A E[max(S - K, 0)]        A = sum(N tau_i D(t_i))

The forward ``L`` or ``S`` is read off stated curves. How far it may move before it is set is a
model's answer, and a volatility a market's or a researcher's, so none is assumed: a valuation takes
a :class:`RateOptionModel`.

* :class:`LognormalRate`: the rate, or the rate and a stated shift, is lognormal: Black's model.
* :class:`NormalRate`: the rate itself is normal, by a volatility in points of rate: Bachelier's.
* any object of the caller's with the same two methods: a smile, a term structure of volatilities.

A rate set day by day
---------------------
An overnight rate compounded over its period is not known on one day. It is learned across the
period, each day a little less of it being left to learn, and its variance falls away as the square
of what is left (Lyashenko and Mercurio, 2019). So the time a model is told is

* to the period's first day and a third of its length, before it begins; and
* the cube of what is left over three times the square of its length, once it has.

For a rate fixed on one day it is the time to that day. Each is in years of 365 days, a model's
clock and not a coupon's.

A swaption that is traded in a run
----------------------------------
It is an option on the swap's own record, struck at a price of nothing
(:attr:`~alphalab.instrument.terms.OptionTerms.allows_negative_prices`): a call gives one unit of
the swap, and so receives its fixed rate, and a put takes one, and pays it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol, runtime_checkable

from alphalab.common.arithmetic import in_accounting_context
from alphalab.common.statistics import normal_cdf
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import accrual, require_day, require_finite
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.pricing import (
    CouponPeriod,
    Fixings,
    Valuation,
    _floating_rate,
    _key,
    _require_curves,
    leg_periods,
    period_notional,
    value_swap,
)
from alphalab.rates.terms import CapFloorTerms, RateOption, SwapTerms

__all__ = [
    "LognormalRate",
    "NormalRate",
    "RateOptionModel",
    "value_cap_floor",
    "value_swaption",
]


@runtime_checkable
class RateOptionModel(Protocol):
    """What an option on a rate is expected to pay, by however the rate is taken to move."""

    def option(self, forward: float, strike: float, years: float, *, call: bool) -> float:
        """What ``max(rate - strike, 0)`` is expected to be, or for a put its mirror.

        Args:
            forward: The rate's expectation.
            strike: The rate it is struck at.
            years: How long the rate has left to move: zero, and it is worth what it pays.
            call: Whether it pays the rate above the strike.
        """
        ...

    def canonical(self) -> str:
        """The model and every input it reads, on one line of a valuation's identity."""
        ...


def _volatility(value: object, what: str) -> float:
    sigma = require_finite(value, f"{what}'s volatility")
    if sigma <= 0.0:
        raise RatesInputError(f"{what}'s volatility is positive, got {sigma!r}.")
    return sigma


def _intrinsic(forward: float, strike: float, call: bool) -> float:
    return max(forward - strike if call else strike - forward, 0.0)


@dataclass(frozen=True, slots=True)
class LognormalRate:
    """A rate whose logarithm is normal once ``shift`` is added: Black's model, shifted or not.

    Attributes:
        volatility: A year's volatility of the logarithm.
        shift: What is added to the rate and the strike: how far below zero the rate may go.

    Raises:
        RatesInputError: If the volatility is not positive or the shift is negative.
    """

    volatility: float
    shift: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "volatility", _volatility(self.volatility, "A lognormal rate"))
        shift = require_finite(self.shift, "A lognormal rate's shift")
        if shift < 0.0:
            raise RatesInputError(f"A lognormal rate's shift is zero or more, got {shift!r}.")
        object.__setattr__(self, "shift", shift)

    def option(self, forward: float, strike: float, years: float, *, call: bool) -> float:
        """See :meth:`RateOptionModel.option`."""

        if years <= 0.0:
            return _intrinsic(forward, strike, call)
        moved, struck = forward + self.shift, strike + self.shift
        if moved <= 0.0 or struck <= 0.0:
            raise RatesInputError(
                f"A lognormal rate shifted by {self.shift!r} is above {-self.shift!r}, and the "
                f"forward is {forward!r} and the strike {strike!r}: shift it further, or take the "
                "rate to be normal (NormalRate)."
            )
        deviation = self.volatility * math.sqrt(years)
        d1 = math.log(moved / struck) / deviation + 0.5 * deviation
        d2 = d1 - deviation
        if call:
            return moved * normal_cdf(d1) - struck * normal_cdf(d2)
        return struck * normal_cdf(-d2) - moved * normal_cdf(-d1)

    def canonical(self) -> str:
        """See :meth:`RateOptionModel.canonical`."""

        return f"lognormal|{self.volatility!r}|{self.shift!r}"


@dataclass(frozen=True, slots=True)
class NormalRate:
    """A rate that is itself normal: Bachelier's model, and what most rate options are quoted in.

    Attributes:
        volatility: A year's standard deviation of the rate, as a fraction: ``0.0085`` is 85
            basis points.

    Raises:
        RatesInputError: If the volatility is not positive.
    """

    volatility: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "volatility", _volatility(self.volatility, "A normal rate"))

    def option(self, forward: float, strike: float, years: float, *, call: bool) -> float:
        """See :meth:`RateOptionModel.option`."""

        if years <= 0.0:
            return _intrinsic(forward, strike, call)
        deviation = self.volatility * math.sqrt(years)
        ahead = forward - strike if call else strike - forward
        d = ahead / deviation
        density = math.exp(-0.5 * d * d) / math.sqrt(2.0 * math.pi)
        return ahead * normal_cdf(d) + deviation * density

    def canonical(self) -> str:
        """See :meth:`RateOptionModel.canonical`."""

        return f"normal|{self.volatility!r}"


def _years(first: date, last: date) -> float:
    return accrual(first, last, DayCount.ACT_365_FIXED) if last > first else 0.0


def _left_to_move(period: CouponPeriod, as_of: date) -> float:
    """How long a period's rate has to move, in years: see the module docstring."""

    if period.stated is not None:
        return 0.0
    if not period.overnight:
        assert period.fixing is not None
        return _years(as_of, period.fixing)
    first, last = period.overnight[0].rate_on, period.overnight[-1].matures
    length = _years(first, last)
    if as_of <= first:
        return _years(as_of, first) + length / 3.0
    return float(_years(as_of, last) ** 3 / (3.0 * length * length))


def _model(model: object) -> RateOptionModel:
    if not isinstance(model, RateOptionModel):
        raise RatesInputError(f"model is a RateOptionModel, got {model!r}: none is assumed.")
    return model


@in_accounting_context
def value_cap_floor(
    terms: CapFloorTerms,
    *,
    discount: DiscountCurve,
    projection: DiscountCurve,
    model: RateOptionModel,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """A cap's or a floor's value to one unit held, on the curves' date.

    ``Valuation.legs`` is what each period still to pay is worth, by the day it begins;
    ``par_rate`` the strike at which a cap and a floor on these periods are worth the same, and
    ``annuity`` the sum it is an average over. Nothing accrues: each is worth what it will pay.

    Raises:
        RatesInputError: If a curve is in another currency or from another date, a calendar or a
            fixing is missing, no model is stated, or nothing is left to pay.
        CurveRangeError: If a payment lies beyond a curve that states no extrapolation.
    """

    if not isinstance(terms, CapFloorTerms):
        raise RatesInputError(f"terms are CapFloorTerms, got {terms!r}.")
    curves = _require_curves(terms.currency, discount, projection)
    moves, as_of, leg = _model(model), discount.anchor, terms.leg
    periods = leg_periods(leg, terms.start, terms.length, calendars)
    read: dict[tuple[str, date], Decimal] = {}
    legs, forwards, weights = [], [], []
    for period in periods[terms.first :]:
        if period.pays <= as_of:
            continue
        weight = float(period_notional(leg, period)) * period.accrual
        weight *= discount.discount(period.pays)
        rate = _floating_rate(leg, period, as_of, projection, fixings, read) + float(leg.spread)
        expected = moves.option(
            rate, float(terms.strike), _left_to_move(period, as_of),
            call=terms.kind is RateOption.CAP,
        )  # fmt: skip
        legs.append((period.start.isoformat(), weight * expected))
        forwards.append(weight * rate)
        weights.append(weight)
    if not legs:
        raise RatesInputError(f"On {as_of} the {terms.kind.value} has nothing left to pay.")
    annuity = math.fsum(weights)
    key = _key(
        "cap_floor", terms, as_of, (("discount", curves[0]), ("projection", curves[1])),
        ((terms.kind.value, periods),), read, (f"model={moves.canonical()}",),
    )  # fmt: skip
    return Valuation(
        as_of, terms.currency, math.fsum(value for _, value in legs), tuple(legs), 0.0,
        math.fsum(forwards) / annuity, annuity, key,
    )  # fmt: skip


@in_accounting_context
def value_swaption(
    terms: SwapTerms,
    *,
    expiry: date,
    receives_fixed: bool,
    discount: DiscountCurve,
    projection: DiscountCurve,
    model: RateOptionModel,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """The right to enter one unit of ``terms`` on ``expiry``, on the curves' date.

    ``receives_fixed`` is a receiver's right, worth something where rates are below the swap's
    own; a payer's, to pay it, where they are above. ``par_rate`` is the rate the swap would be
    fair at, and ``annuity`` its own. It is a European right to the swap itself: one settled in
    cash by the swap's value is worth the same, and one by its yield is not.

    Raises:
        RatesInputError: If the swap begins before the option expires, or it expires before the
            curves' date; as :func:`~alphalab.rates.pricing.value_swap`; or no model is stated.
        CurveRangeError: If a payment lies beyond a curve that states no extrapolation.
    """

    require_day(expiry, "A swaption's expiry")
    if not isinstance(receives_fixed, bool):
        raise RatesInputError(f"receives_fixed is True or False, got {receives_fixed!r}.")
    moves = _model(model)
    swap = value_swap(
        terms, discount=discount, projection=projection, calendars=calendars, fixings=fixings
    )
    as_of = swap.as_of
    if not as_of <= expiry <= terms.start:
        raise RatesInputError(
            f"The option expires on {expiry}, and is valued on {as_of} on a swap from "
            f"{terms.start}: it is a right to one that has not begun."
        )
    assert swap.par_rate is not None and swap.annuity is not None  # nothing of it has been paid
    expected = moves.option(
        swap.par_rate, float(terms.fixed.rate), _years(as_of, expiry), call=not receives_fixed
    )
    side = "receiver" if receives_fixed else "payer"
    key = "\n".join(
        [swap.canonical_key, f"option={side}|{expiry.isoformat()}", f"model={moves.canonical()}"]
    )
    value = swap.annuity * expected
    return Valuation(
        as_of, terms.currency, value, ((side, value),), 0.0, swap.par_rate, swap.annuity, key
    )
