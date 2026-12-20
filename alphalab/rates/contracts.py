"""Valuing a CDS, a total return swap, a securities loan and a structured note (v4.4, ADR-0079).

ADR-0079 (ledger FUT-055). Each value is to one unit held, as of the discount
curve's anchor, in the instrument's currency, from inputs the researcher
states -- curves, a recovery, a volatility, a price -- none defaulted. A value
is class 3 in ADR-0058's sense where it reads ``exp``, ``log`` or the normal
distribution, and is recorded beside an identity, never in one; the cash a run
books is computed from the terms exactly (``backtesting.contract_payments``).

A credit default swap (:func:`value_credit_default_swap`)
----------------------------------------------------------
To the protection buyer, with ``N`` the notional, ``c`` the coupon, ``D`` the
discount curve, ``Q`` the survival curve and ``R`` its recovery, over the
premium periods not yet paid:

* the protection leg, ``(1 - R) N sum_d D(d) (Q(d - 1) - Q(d))`` over every day
  ``d`` from the valuation date to the last period's end: a default is placed
  on the day it happens, a discretisation stated here, within a few parts in a
  million of the ISDA standard model's exact integral for piecewise-flat
  hazards and forwards;
* the premium leg, each coupon ``c N tau_i D(t_i) Q(t_i)`` paid if the
  reference survives to its date, and the premium accrued to a default day
  paid at it, ``c N tau_i (d - s_i)/(t_i - s_i) D(d) (Q(d - 1) - Q(d))``;
* its value, the protection less the premium; the accrued premium, owed by
  the buyer since the current period began; the par spread, the coupon that
  values it at zero, the protection over the risky annuity.

A total return swap (:func:`value_total_return_swap`)
------------------------------------------------------
The current period's realised total return less the funding accrued in it:
``units (P - P_0 + dividends) - funding notional * rate * tau(s, today)``,
undiscounted to the period's end, the market's convention for a TRS's
accrued value. Every later period is reset to its reference at its start, and
under floating funding is at market by construction; under fixed funding its
value is the fixed rate's difference from the market's, which this does not
state (ADR-0079's known limitation).

A securities loan (:func:`value_securities_loan`)
--------------------------------------------------
The fee leg, the fee still to be billed, discounted: ``fee * value * tau_k *
D(t_k)`` over each billing period not yet paid, the current one's accrued fee
reported. Entering a loan costs nothing, so its mark is against the market:
with a ``market_fee`` stated, the value is the fee leg less the same leg at
that fee, negative when the market pays more than the loan does.

A structured note (:func:`value_structured_note`)
--------------------------------------------------
Under a lognormal underlying with a stated volatility and dividend yield,
forwards read off the discount curve. Without early redemption, in closed
form: each conditional coupon a digital, ``N(d2)``, and the redemption at
maturity the sum over its segments of ``a (N2(l) - N2(u)) + b (F/S_0)
(N1(l) - N1(u))``. With early redemption, by Monte Carlo over the observation
days, ``paths`` paths from a stated ``seed``, its standard error reported. An
observation already made is read from the levels supplied for it.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Final

from alphalab.common.statistics import normal_cdf
from alphalab.conventions.business_days import Tenor, TenorUnit, add_tenor
from alphalab.conventions.daycount import DayCount, year_fraction
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import require_finite
from alphalab.rates.credit import CreditCurve
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.pricing import VALUATION_KEY_SCHEME, CouponPeriod, Valuation, leg_periods
from alphalab.rates.schedule import tenor_months
from alphalab.rates.terms import (
    CreditDefaultSwapTerms,
    NoteCoupon,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnSwapTerms,
    resolve_calendars,
)

__all__ = [
    "NoteValuation",
    "loan_periods",
    "value_credit_default_swap",
    "value_securities_loan",
    "value_structured_note",
    "value_total_return_swap",
]

#: The basis a note's observation times are measured on: a model's clock, not a coupon's.
_MODEL_CLOCK: Final = DayCount.ACT_365_FIXED


def _key(kind: str, as_of: date, lines: Sequence[str]) -> str:
    return "\n".join([VALUATION_KEY_SCHEME, f"kind={kind}", f"as_of={as_of.isoformat()}", *lines])


def _same_curves(discount: DiscountCurve, credit: CreditCurve) -> None:
    if not isinstance(discount, DiscountCurve) or not isinstance(credit, CreditCurve):
        raise RatesInputError(
            "A credit default swap is valued on a DiscountCurve and a CreditCurve."
        )
    if discount.currency != credit.survival.currency or discount.anchor != credit.survival.anchor:
        raise RatesInputError(
            "The discount and survival curves are of one currency and one date: "
            f"{discount.currency} from {discount.anchor}, {credit.survival.currency} from "
            f"{credit.survival.anchor}."
        )


def _require_currency(currency: str, discount: DiscountCurve, what: str) -> None:
    if discount.currency != currency:
        raise RatesInputError(
            f"The {what} is in {currency} and the discount curve in {discount.currency}."
        )


# --- a credit default swap ------------------------------------------------------


def value_credit_default_swap(
    terms: CreditDefaultSwapTerms,
    *,
    discount: DiscountCurve,
    credit: CreditCurve,
    calendars: Mapping[str, TradingDayCalendar],
) -> Valuation:
    """A credit default swap's value to its protection buyer: see the module docstring.

    ``Valuation.legs`` holds the protection and premium legs, ``accrued`` the
    premium owed since the current period began, ``par_rate`` the par spread
    and ``annuity`` the risky annuity, ``N sum tau_i D(t_i) Q(t_i)`` plus the
    accrual on default per unit of coupon.

    Raises:
        RatesInputError: If the curves disagree on currency or date, are not in
            the swap's currency, the swap has ended by the valuation date, or a
            calendar its premium names is not supplied.
    """

    if not isinstance(terms, CreditDefaultSwapTerms):
        raise RatesInputError(f"terms are CreditDefaultSwapTerms, got {terms!r}.")
    _same_curves(discount, credit)
    _require_currency(terms.currency, discount, "credit default swap")
    as_of = discount.anchor
    periods = [
        period
        for period in leg_periods(terms.premium, terms.start, terms.length, calendars)
        if period.end > as_of
    ]
    if not periods:
        raise RatesInputError(f"The credit default swap has ended by {as_of}: nothing remains.")
    notional = float(terms.premium.notional)
    coupon = float(terms.premium.rate)
    recovery = credit.recovery
    survival = credit.survival.discount
    protection_terms: list[float] = []
    annuity_terms: list[float] = []
    accrued = 0.0
    previous_q = 1.0 if as_of >= periods[0].start else survival(max(as_of, terms.start))
    for period in periods:
        span = (period.end - period.start).days
        first = max(period.start, as_of)
        if period.start < as_of:
            accrued = notional * period.accrual * (as_of - period.start).days / span
        day = first
        while day < period.end:
            day += timedelta(days=1)
            q = survival(day)
            default = previous_q - q
            if default:
                d = discount.discount(day)
                protection_terms.append(d * default)
                elapsed = (day - period.start).days / span
                annuity_terms.append(notional * period.accrual * elapsed * d * default)
            previous_q = q
        annuity_terms.append(
            notional * period.accrual * discount.discount(period.end) * survival(period.end)
        )
    protection = (1.0 - recovery) * notional * math.fsum(protection_terms)
    annuity = math.fsum(annuity_terms)
    premium = coupon * annuity
    value = protection - premium
    lines = [
        f"discount={discount.curve_id}",
        f"survival={credit.survival.curve_id}",
        f"recovery={recovery!r}",
        f"reference={terms.reference}",
        f"coupon={terms.premium.rate}",
        f"notional={terms.premium.notional}",
        *(f"period={p.start.isoformat()}|{p.end.isoformat()}|{p.accrual!r}" for p in periods),
    ]
    return Valuation(
        as_of=as_of,
        currency=terms.currency,
        value=value,
        legs=(("protection", protection), ("premium", premium)),
        accrued=accrued * coupon,
        par_rate=protection / annuity if annuity > 0.0 else None,
        annuity=annuity,
        canonical_key=_key("credit_default_swap", as_of, lines),
    )


# --- a total return swap ---------------------------------------------------------


def value_total_return_swap(
    terms: TotalReturnSwapTerms,
    *,
    as_of: date,
    reference_price: Decimal,
    period_start_price: Decimal,
    dividends: Decimal,
    funding_rate: Decimal,
    calendars: Mapping[str, TradingDayCalendar],
) -> Valuation:
    """A total return swap's accrued value to its total-return receiver: see the module docstring.

    Args:
        terms: The swap.
        as_of: The valuation date, inside one of its periods.
        reference_price: The reference's price at ``as_of``.
        period_start_price: Its price at the current period's start.
        dividends: Per reference unit, every dividend the reference has gone
            ex in the current period by ``as_of``.
        funding_rate: The current period's funding rate: its fixing plus the
            spread under floating funding, the fixed rate under fixed.
        calendars: The calendars its funding leg names.

    Raises:
        RatesInputError: If ``as_of`` is not inside a period, a price is not
            positive, or a calendar is missing.
    """

    if not isinstance(terms, TotalReturnSwapTerms):
        raise RatesInputError(f"terms are TotalReturnSwapTerms, got {terms!r}.")
    for name, value in (
        ("reference_price", reference_price),
        ("period_start_price", period_start_price),
    ):
        if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
            raise RatesInputError(f"{name} is a positive Decimal, got {value!r}.")
    for name, value in (("dividends", dividends), ("funding_rate", funding_rate)):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise RatesInputError(f"{name} is a finite Decimal, got {value!r}.")
    period = _period_holding(
        leg_periods(terms.funding, terms.start, terms.length, calendars), as_of, "total return swap"
    )
    performance = float(terms.units * (reference_price - period_start_price + dividends))
    elapsed = year_fraction(period.start, as_of, terms.funding.day_count)
    funding = float(terms.funding.notional) * float(funding_rate) * elapsed
    lines = [
        f"reference={terms.reference}",
        f"units={terms.units}",
        f"price={reference_price}",
        f"period_start_price={period_start_price}",
        f"dividends={dividends}",
        f"funding_rate={funding_rate}",
        f"period={period.start.isoformat()}|{period.end.isoformat()}",
    ]
    return Valuation(
        as_of=as_of,
        currency=terms.currency,
        value=performance - funding,
        legs=(("total_return", performance), ("funding", funding)),
        accrued=performance - funding,
        par_rate=None,
        annuity=None,
        canonical_key=_key("total_return_swap", as_of, lines),
    )


def _period_holding(periods: Sequence[CouponPeriod], day: date, what: str) -> CouponPeriod:
    for period in periods:
        if period.start <= day < period.end:
            return period
    raise RatesInputError(f"{day} is in none of the {what}'s periods.")


# --- a securities loan --------------------------------------------------------------


def loan_periods(
    terms: SecuritiesLoanTerms, calendars: Mapping[str, TradingDayCalendar]
) -> tuple[CouponPeriod, ...]:
    """A loan's billing periods: a step of ``billing`` at a time, the last ending at its end.

    Each billing date is a whole number of steps from the start, moved to a
    business day by the billing schedule's convention and calendars, as a
    leg's dates are; the last period ends at the loan's end, short if the term
    is not a whole number of steps. With no billing, one period, from start to
    end. Accrual counts the days between those dates under the loan's basis.

    Raises:
        RatesInputError: If a billing calendar is not supplied, or a date
            cannot be moved to a business day.
    """

    bounds = [terms.start]
    billing = terms.billing
    if billing is not None:
        resolved = resolve_calendars(billing.calendars, calendars, "A securities loan")
        months = tenor_months(billing.step)
        step = 1
        while True:
            try:
                day = add_tenor(
                    terms.start,
                    Tenor(months * step, TenorUnit.MONTHS),
                    billing.convention,
                    resolved,
                    end_of_month=billing.end_of_month,
                )
            except ConventionError as exc:
                raise RatesInputError(str(exc)) from exc
            if day >= terms.end:
                break
            if day > bounds[-1]:
                bounds.append(day)
            step += 1
    bounds.append(terms.end)
    return tuple(
        CouponPeriod(first, last, year_fraction(first, last, terms.day_count), None)
        for first, last in pairwise(bounds)
    )


def value_securities_loan(
    terms: SecuritiesLoanTerms,
    *,
    discount: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    market_fee: Decimal | None = None,
) -> Valuation:
    """A securities loan's value to its lender, per unit, on the curve's date.

    With no ``market_fee``, the value is the fee leg: the fee still to be
    billed, discounted -- what the loan will earn, not what it is worth to
    trade, since entering a loan costs nothing. With ``market_fee``, the fee a
    loan of the same security and term would earn today, the value is the
    loan's mark against the market: its fee leg less that fee's, so a lender
    locked in below the market holds a loan worth less than nothing. The
    legs report both, ``fee`` and ``market_fee``.

    Raises:
        RatesInputError: If the curve is not in the loan's currency, the loan
            has ended by the curve's date, or ``market_fee`` is negative.
    """

    if not isinstance(terms, SecuritiesLoanTerms):
        raise RatesInputError(f"terms are SecuritiesLoanTerms, got {terms!r}.")
    if market_fee is not None and (
        not isinstance(market_fee, Decimal) or not market_fee.is_finite() or market_fee < 0
    ):
        raise RatesInputError(
            f"market_fee is a finite Decimal at least zero, or None, got {market_fee!r}."
        )
    _require_currency(terms.currency, discount, "securities loan")
    as_of = discount.anchor
    periods = [p for p in loan_periods(terms, calendars) if p.end > as_of]
    if not periods:
        raise RatesInputError(f"The securities loan has ended by {as_of}: nothing remains.")
    rate = float(terms.fee) * float(terms.value)
    fee_leg = math.fsum(rate * p.accrual * discount.discount(p.end) for p in periods)
    current = periods[0]
    accrued = (
        rate * year_fraction(current.start, as_of, terms.day_count)
        if current.start < as_of
        else 0.0
    )
    legs: tuple[tuple[str, float], ...] = (("fee", fee_leg),)
    value = fee_leg
    if market_fee is not None:
        market_leg = math.fsum(
            float(market_fee) * float(terms.value) * p.accrual * discount.discount(p.end)
            for p in periods
        )
        legs = (("fee", fee_leg), ("market_fee", -market_leg))
        value = fee_leg - market_leg
    lines = [
        f"discount={discount.curve_id}",
        f"security={terms.security}",
        f"fee={terms.fee}",
        f"value={terms.value}",
        *(() if market_fee is None else (f"market_fee={market_fee}",)),
        *(f"period={p.start.isoformat()}|{p.end.isoformat()}|{p.accrual!r}" for p in periods),
    ]
    return Valuation(
        as_of=as_of,
        currency=terms.currency,
        value=value,
        legs=legs,
        accrued=accrued,
        par_rate=None,
        annuity=None,
        canonical_key=_key("securities_loan", as_of, lines),
    )


# --- a structured note -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NoteValuation:
    """A structured note's value, and how it was computed.

    Attributes:
        valuation: The value to one unit held, its legs -- the coupons, the
            early redemptions and the redemption at maturity -- and its
            problem's identity.
        method: ``"closed_form"`` for a note without early redemption,
            ``"monte_carlo"`` for one with.
        standard_error: The Monte Carlo estimate's standard error; ``None`` in
            closed form.
        paths: The paths drawn; ``None`` in closed form.
        seed: The seed they were drawn from; ``None`` in closed form.
    """

    valuation: Valuation
    method: str
    standard_error: float | None
    paths: int | None
    seed: int | None


def value_structured_note(
    terms: StructuredNoteTerms,
    *,
    spot: Decimal,
    volatility: float,
    dividend_yield: float,
    discount: DiscountCurve,
    fixings: Mapping[date, Decimal],
    paths: int | None = None,
    seed: int | None = None,
) -> NoteValuation:
    """A structured note's value under a lognormal underlying: see the module docstring.

    Args:
        terms: The note.
        spot: The underlying's level at the curve's date.
        volatility: A year's volatility of its log-returns, stated.
        dividend_yield: Its continuous dividend yield, stated.
        discount: The note's discount curve; its date is the valuation date.
        fixings: The underlying's level on each observation day already
            passed (and on ``issue`` when the terms state no initial level).
        paths: For a note with early redemption, the Monte Carlo paths;
            refused for one without.
        seed: Their seed; required with ``paths``.

    Raises:
        RatesInputError: If an input is malformed, an observation already
            passed has no fixing, or ``paths`` and ``seed`` are given for a note
            valued in closed form or missing for one that is not.
    """

    if not isinstance(terms, StructuredNoteTerms):
        raise RatesInputError(f"terms are StructuredNoteTerms, got {terms!r}.")
    _require_currency(terms.currency, discount, "structured note")
    if not isinstance(spot, Decimal) or not spot.is_finite() or spot <= 0:
        raise RatesInputError(f"spot is a positive Decimal, got {spot!r}.")
    sigma = require_finite(volatility, "A volatility")
    if sigma <= 0.0:
        raise RatesInputError(f"A volatility is positive, got {sigma!r}.")
    q = require_finite(dividend_yield, "A dividend yield")
    as_of = discount.anchor
    if as_of >= terms.maturity:
        raise RatesInputError(f"The note has matured by {as_of}.")
    initial = terms.initial
    if initial is None:
        if terms.issue > as_of:
            raise RatesInputError(
                "The note states no initial level and is not yet struck: state its initial "
                "level to value it before its issue."
            )
        initial = _fixing(fixings, terms.issue, "the issue")
    autocalled = bool(terms.autocalls)
    if autocalled != (paths is not None) or (paths is None) != (seed is None):
        raise RatesInputError(
            "A note with early redemption is valued by Monte Carlo, from stated paths and seed; "
            "one without, in closed form, from neither."
        )
    if paths is not None and (isinstance(paths, bool) or not isinstance(paths, int) or paths < 2):
        raise RatesInputError(f"paths is an integer of two at least, got {paths!r}.")
    model = _Model(as_of, initial, fixings, float(spot), q, sigma, discount)
    notional = float(terms.notional)
    lines = [
        f"discount={discount.curve_id}",
        f"underlying={terms.underlying}",
        f"spot={spot}",
        f"initial={initial}",
        f"volatility={sigma!r}",
        f"dividend_yield={q!r}",
        *(f"fixing={day.isoformat()}|{value}" for day, value in sorted(fixings.items())),
    ]
    if paths is not None and seed is not None:
        return _monte_carlo(terms, model, paths, seed, lines)
    coupons = math.fsum(
        float(c.rate) * notional * discount.discount(c.paid) * _probability_above(c, model)
        for c in terms.coupons
        if c.paid > as_of
    )
    redemption = notional * discount.discount(terms.maturity) * _expected_redemption(terms, model)
    valuation = Valuation(
        as_of,
        terms.currency,
        coupons + redemption,
        (("coupons", coupons), ("redemption", redemption)),
        0.0,
        None,
        None,
        _key("structured_note", as_of, [*lines, "method=closed_form"]),
    )
    return NoteValuation(valuation, "closed_form", None, None, None)


def _fixing(fixings: Mapping[date, Decimal], day: date, what: str) -> Decimal:
    value = fixings.get(day)
    if value is None:
        raise RatesInputError(f"The underlying's level on {day}, {what}, is not supplied.")
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise RatesInputError(f"The fixing on {day} is a positive Decimal, got {value!r}.")
    return value


def _d2(forward: float, strike: float, sigma: float, t: float) -> float:
    return (math.log(forward / strike) - 0.5 * sigma * sigma * t) / (sigma * math.sqrt(t))


@dataclass(frozen=True, slots=True)
class _Model:
    """What a note's closed form reads: its date, initial level, forwards and volatility."""

    as_of: date
    initial: Decimal
    fixings: Mapping[date, Decimal]
    spot: float
    dividend_yield: float
    sigma: float
    discount: DiscountCurve

    def forward(self, day: date) -> float:
        t = year_fraction(self.as_of, day, _MODEL_CLOCK)
        return self.spot * math.exp(-self.dividend_yield * t) / self.discount.discount(day)


def _probability_above(coupon: NoteCoupon, model: _Model) -> float:
    """The chance a coupon's condition holds: known for an observation made, a digital otherwise."""

    if coupon.barrier is None:
        return 1.0
    barrier = coupon.barrier * model.initial
    if coupon.observed <= model.as_of:
        observed = _fixing(model.fixings, coupon.observed, "a coupon's observation")
        return 1.0 if observed >= barrier else 0.0
    t = year_fraction(model.as_of, coupon.observed, _MODEL_CLOCK)
    return normal_cdf(_d2(model.forward(coupon.observed), float(barrier), model.sigma, t))


def _expected_redemption(terms: StructuredNoteTerms, model: _Model) -> float:
    """The expected redemption at maturity, a fraction of the notional: see the module docstring."""

    final = terms.final_observed
    if final <= model.as_of:
        observed = _fixing(model.fixings, final, "the final observation")
        return float(terms.redemption(observed / model.initial))
    t = year_fraction(model.as_of, final, _MODEL_CLOCK)
    s0 = float(model.initial)
    f = model.forward(final)
    root = model.sigma * math.sqrt(t)

    def tails(bound: Decimal | None) -> tuple[float, float]:
        """``(P(x >= k), E[x 1{x >= k}])`` for ``x`` the performance, ``k`` a bound."""

        if bound is None:
            return 0.0, 0.0
        if bound <= 0:
            return 1.0, f / s0
        d2 = _d2(f, float(bound) * s0, model.sigma, t)
        return normal_cdf(d2), (f / s0) * normal_cdf(d2 + root)

    total = []
    for segment in terms.payoff:
        low_p, low_x = tails(segment.lower)
        high_p, high_x = tails(segment.upper)
        total.append(float(segment.intercept) * (low_p - high_p))
        total.append(float(segment.slope) * (low_x - high_x))
    return math.fsum(total)


def _monte_carlo(
    terms: StructuredNoteTerms,
    model: _Model,
    paths: int,
    seed: int,
    lines: Sequence[str],
) -> NoteValuation:
    """A note with early redemption, by Monte Carlo over its observation days."""

    as_of, discount, sigma = model.as_of, model.discount, model.sigma
    days = sorted(
        {c.observed for c in terms.coupons}
        | {a.observed for a in terms.autocalls}
        | {terms.final_observed}
    )
    future = [day for day in days if day > as_of]
    known = {day: _fixing(model.fixings, day, "an observation") for day in days if day <= as_of}
    coupons = {c.observed: c for c in terms.coupons}
    calls = {a.observed: a for a in terms.autocalls}
    notional = float(terms.notional)
    s0 = float(model.initial)
    generator = random.Random(seed)
    totals: list[float] = []
    for _ in range(paths):
        levels = {day: float(value) for day, value in known.items()}
        level = model.spot
        clock = as_of
        for day in future:
            dt = year_fraction(clock, day, _MODEL_CLOCK)
            drift = math.log(discount.discount(clock) / discount.discount(day))
            drift -= model.dividend_yield * dt + 0.5 * sigma * sigma * dt
            level *= math.exp(drift + sigma * math.sqrt(dt) * generator.gauss(0.0, 1.0))
            levels[day] = level
            clock = day
        paid: list[float] = []
        for day in days:
            performance = levels[day] / s0
            coupon = coupons.get(day)
            if (
                coupon is not None
                and coupon.paid > as_of
                and (coupon.barrier is None or performance >= float(coupon.barrier))
            ):
                paid.append(float(coupon.rate) * notional * discount.discount(coupon.paid))
            call = calls.get(day)
            if call is not None and performance >= float(call.level):
                if call.paid > as_of:
                    paid.append(float(call.redemption) * notional * discount.discount(call.paid))
                break
            if day == terms.final_observed:
                redemption = float(terms.redemption(Decimal(repr(performance))))
                paid.append(redemption * notional * discount.discount(terms.maturity))
        totals.append(math.fsum(paid))
    mean = math.fsum(totals) / paths
    variance = math.fsum((v - mean) * (v - mean) for v in totals) / (paths - 1)
    key = _key(
        "structured_note", as_of, [*lines, "method=monte_carlo", f"paths={paths}", f"seed={seed}"]
    )
    valuation = Valuation(as_of, terms.currency, mean, (("note", mean),), 0.0, None, None, key)
    return NoteValuation(valuation, "monte_carlo", math.sqrt(variance / paths), paths, seed)
