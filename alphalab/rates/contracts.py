"""Valuing a CDS, a credit index, a total return swap and a securities loan (v4.4).

ADR-0079 and ADR-0083 (ledger FUT-055, LIM-014). Each value is to one unit
held, as of the discount curve's anchor, in the instrument's currency, from
inputs the researcher states -- curves, a recovery, a price, a yield -- none
defaulted. A value is class 3 in ADR-0058's sense where it reads ``exp`` or
``log``, and is recorded beside an identity, never in one; the cash a run books
is computed from the terms exactly (``backtesting.contract_payments``). A
structured note is valued in :mod:`alphalab.rates.notes`.

Each contract's risk is read by valuing it again: at a discount curve shifted
by a basis point, at a survival curve shifted by one (a parallel move of the
hazard), at a moved price (:meth:`~alphalab.rates.curve.DiscountCurve.shifted`).
What no small move shows is a default, which :func:`jump_to_default` states.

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

A credit index swap (:func:`value_credit_index`)
-------------------------------------------------
The sum over the constituents still in it of a CDS on each at its weight. On
one ``credit`` curve, the index's own, every constituent is taken to be it, as
an index quoted at one spread is valued; on a curve for each constituent the
value is the index's intrinsic value, and the difference between the two is
its basis. A constituent a credit event has already taken out is named in
``defaulted`` and has no part in either: what its event pays is settled apart.

A total return swap
--------------------
:func:`value_total_return_swap` is what has accrued: the current period's
realised total return less the funding accrued in it, ``units (P - P_0 +
dividends) - funding notional * rate * tau(s, today)``, undiscounted to the
period's end, the market's convention for a TRS's accrued value.

:func:`total_return_swap_present_value` is the whole swap: the current period
completed and every later one, each discounted from its end. The reference
grows at the discount curve less a stated dividend yield ``q``: ``F(t) = P
exp(-q t)/D(t)``, and pays over a day ``F(d) (exp(q dt) - 1)``. A later period
from ``s`` to ``t`` pays, to one unit of the reference, ``F(t) - F(s)`` and its
dividends, on the units or on the notional its ``reset`` gives it (ADR-0083).
A swap reset to its reference, funded at the curve it is discounted on, is
worth its current period and nothing after it.

A securities loan (:func:`value_securities_loan`)
--------------------------------------------------
The fee leg, the fee still to be billed, discounted: ``fee * value * tau_k *
D(t_k)`` over each billing period not yet paid, the current one's accrued fee
reported. Entering a loan costs nothing, so its mark is against the market:
with a ``market_fee`` stated, the value is the fee leg less the same leg at
that fee, negative when the market pays more than the loan does.

A loan marked again each day (ADR-0083) is on ``units * margin`` times the
security's price: published prices for the days already marked, and for each
later one the forward ``P exp(-q t)/D(t)``, ``q`` a stated yield.
"""

from __future__ import annotations

import json
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.business_days import (
    BusinessDayConvention,
    Tenor,
    TenorUnit,
    add_tenor,
    adjust,
    subtract_business_days,
)
from alphalab.conventions.daycount import DayCount, year_fraction
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import require_finite
from alphalab.rates.credit import CreditCurve
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.pricing import (
    VALUATION_KEY_SCHEME,
    CouponPeriod,
    Fixings,
    Valuation,
    _accrued_fraction,
    _fixing,
    _floating_rate,
    _overnight_to,
    _placed,
    _require_curves,
    leg_periods,
)
from alphalab.rates.schedule import tenor_months
from alphalab.rates.terms import (
    OVERNIGHT_BASES,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FixedLeg,
    RatesTerms,
    SecuritiesLoanTerms,
    TotalReturnReset,
    TotalReturnSwapTerms,
    rates_terms_to_primitives,
    resolve_calendars,
)

__all__ = [
    "LoanMark",
    "jump_to_default",
    "loan_marks",
    "loan_periods",
    "total_return_swap_present_value",
    "value_credit_default_swap",
    "value_credit_index",
    "value_securities_loan",
    "value_total_return_swap",
]

#: The basis a yield accrues on: a model's clock, not a coupon's.
_MODEL_CLOCK = DayCount.ACT_365_FIXED


def _key(kind: str, terms: RatesTerms, as_of: date, lines: Sequence[str]) -> str:
    """A valuation's problem: its terms whole, its date, and every input that is not one."""

    return "\n".join(
        [
            VALUATION_KEY_SCHEME,
            f"kind={kind}",
            f"terms={json.dumps(rates_terms_to_primitives(terms), sort_keys=True)}",
            f"as_of={as_of.isoformat()}",
            *lines,
        ]
    )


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


# --- credit: a default swap and an index -------------------------------------------


@dataclass(frozen=True, slots=True)
class _Protection:
    """A credit contract's premium periods still to pay, and what every curve is read with."""

    periods: tuple[CouponPeriod, ...]
    start: date
    as_of: date
    discounts: Mapping[date, float]

    @property
    def accrued(self) -> float:
        """The year fraction accrued in the current period, per unit of notional and coupon."""

        current = self.periods[0]
        if current.start >= self.as_of:
            return 0.0
        span = (current.end - current.start).days
        return current.accrual * (self.as_of - current.start).days / span

    def legs(self, credit: CreditCurve) -> tuple[float, float]:
        """Per unit of notional: the protection leg, and the risky annuity with its accrual."""

        survival, discounts = credit.survival.discount, self.discounts
        protection: list[float] = []
        annuity: list[float] = []
        first = self.periods[0].start
        previous = 1.0 if self.as_of >= first else survival(max(self.as_of, self.start))
        for period in self.periods:
            span = (period.end - period.start).days
            day = max(period.start, self.as_of)
            while day < period.end:
                day += timedelta(days=1)
                q = survival(day)
                default = previous - q
                if default:
                    d = discounts[day]
                    protection.append(d * default)
                    elapsed = (day - period.start).days / span
                    annuity.append(period.accrual * elapsed * d * default)
                previous = q
            annuity.append(period.accrual * discounts[period.end] * survival(period.end))
        return (1.0 - credit.recovery) * math.fsum(protection), math.fsum(annuity)


def _protection(
    terms: CreditDefaultSwapTerms | CreditIndexTerms,
    discount: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    what: str,
) -> _Protection:
    as_of = discount.anchor
    periods = tuple(
        period
        for period in leg_periods(terms.premium, terms.start, terms.length, calendars)
        if period.end > as_of
    )
    if not periods:
        raise RatesInputError(f"The {what} has ended by {as_of}: nothing remains.")
    first = max(periods[0].start, as_of)
    days = (periods[-1].end - first).days
    discounts = {
        day: discount.discount(day)
        for day in (first + timedelta(days=step) for step in range(1, days + 1))
    }
    return _Protection(periods, terms.start, as_of, discounts)


def _period_lines(periods: Sequence[CouponPeriod]) -> list[str]:
    lines = [f"period={p.start.isoformat()}|{p.end.isoformat()}|{p.accrual!r}" for p in periods]
    return [*lines, *(line for p in periods for line in _placed("", p))]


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
    book = _protection(terms, discount, calendars, "credit default swap")
    notional, coupon = float(terms.premium.notional), float(terms.premium.rate)
    unit_protection, unit_annuity = book.legs(credit)
    protection, annuity = notional * unit_protection, notional * unit_annuity
    premium = coupon * annuity
    lines = [
        f"discount={discount.curve_id}",
        f"survival={credit.survival.curve_id}",
        f"recovery={credit.recovery!r}",
        *_period_lines(book.periods),
    ]
    return Valuation(
        as_of=book.as_of,
        currency=terms.currency,
        value=protection - premium,
        legs=(("protection", protection), ("premium", premium)),
        accrued=notional * book.accrued * coupon,
        par_rate=protection / annuity if annuity > 0.0 else None,
        annuity=annuity,
        canonical_key=_key("credit_default_swap", terms, book.as_of, lines),
    )


def _index_curves(
    terms: CreditIndexTerms,
    discount: DiscountCurve,
    credit: CreditCurve | Mapping[str, CreditCurve],
    defaulted: Collection[str],
) -> dict[str, CreditCurve]:
    """The curve each constituent still in the index is read on, in the index's order."""

    if isinstance(defaulted, str):
        raise RatesInputError("defaulted is a collection of reference entities, not one name.")
    names = {m.reference for m in terms.constituents}
    unknown = sorted(set(defaulted) - names)
    if unknown:
        raise RatesInputError(f"{terms.index} has no constituent {', '.join(unknown)}.")
    left = [m.reference for m in terms.constituents if m.reference not in set(defaulted)]
    if not left:
        raise RatesInputError(f"Every constituent of {terms.index} has defaulted: nothing remains.")
    if isinstance(credit, CreditCurve):
        curves = dict.fromkeys(left, credit)
    else:
        missing = [name for name in left if name not in credit]
        if missing:
            raise RatesInputError(
                f"{terms.index}'s intrinsic value reads a curve for every constituent in it, and "
                f"{', '.join(missing)} {'has' if len(missing) == 1 else 'have'} none."
            )
        curves = {name: credit[name] for name in left}
    for curve in curves.values():
        _same_curves(discount, curve)
    return curves


def value_credit_index(
    terms: CreditIndexTerms,
    *,
    discount: DiscountCurve,
    credit: CreditCurve | Mapping[str, CreditCurve],
    calendars: Mapping[str, TradingDayCalendar],
    defaulted: Collection[str] = (),
) -> Valuation:
    """A credit index swap's value to its protection buyer: see the module docstring.

    Args:
        terms: The index swap.
        discount: The curve every payment is discounted at.
        credit: The index's own curve, read for every constituent; or a curve
            for each constituent, by its reference entity: the intrinsic value.
        calendars: The calendars its premium names.
        defaulted: The constituents credit events have taken out of it by the
            curves' date. What an event not yet settled will pay is not here.

    ``Valuation`` states a CDS's figures, over what survives: ``annuity`` is the
    weights' risky annuities, ``par_rate`` the spread that values the index at
    zero, the constituents' own weighted by those annuities.

    Raises:
        RatesInputError: If a curve is missing or disagrees with the discount
            curve on currency or date, a name is not a constituent's, none is
            left, or the swap has ended.
    """

    if not isinstance(terms, CreditIndexTerms):
        raise RatesInputError(f"terms are CreditIndexTerms, got {terms!r}.")
    curves = _index_curves(terms, discount, credit, defaulted)
    _require_currency(terms.currency, discount, "credit index swap")
    book = _protection(terms, discount, calendars, "credit index swap")
    weights = {m.reference: float(m.weight) for m in terms.constituents}
    priced: dict[int, tuple[float, float]] = {}
    for curve in curves.values():
        if id(curve) not in priced:
            priced[id(curve)] = book.legs(curve)
    notional, coupon = float(terms.premium.notional), float(terms.premium.rate)
    protection = notional * math.fsum(weights[n] * priced[id(c)][0] for n, c in curves.items())
    annuity = notional * math.fsum(weights[n] * priced[id(c)][1] for n, c in curves.items())
    premium = coupon * annuity
    factor = math.fsum(weights[name] for name in curves)
    lines = [
        f"discount={discount.curve_id}",
        *(
            f"constituent={name}|{curve.survival.curve_id}|{curve.recovery!r}"
            for name, curve in curves.items()
        ),
        *_period_lines(book.periods),
    ]
    return Valuation(
        as_of=book.as_of,
        currency=terms.currency,
        value=protection - premium,
        legs=(("protection", protection), ("premium", premium)),
        accrued=notional * factor * book.accrued * coupon,
        par_rate=protection / annuity if annuity > 0.0 else None,
        annuity=annuity,
        canonical_key=_key("credit_index_swap", terms, book.as_of, lines),
    )


def jump_to_default(
    terms: CreditDefaultSwapTerms | CreditIndexTerms,
    *,
    discount: DiscountCurve,
    credit: CreditCurve | Mapping[str, CreditCurve],
    calendars: Mapping[str, TradingDayCalendar],
    defaulted: Collection[str] = (),
) -> dict[str, float]:
    """What each reference entity's default today would change a unit's value by.

    To the protection buyer: the entity's notional less its curve's recovery,
    less the premium accrued on it, less what protection on it is worth now.
    The risk no small move of a curve shows, the default's own, by name: a
    single-name swap's one, or each constituent's of an index.

    Raises:
        RatesInputError: As :func:`value_credit_default_swap` and
            :func:`value_credit_index`.
    """

    if isinstance(terms, CreditDefaultSwapTerms):
        if not isinstance(credit, CreditCurve) or defaulted:
            raise RatesInputError(
                "A single-name swap's default is read on its one CreditCurve, while it stands."
            )
        _same_curves(discount, credit)
        what, curves = "credit default swap", {terms.reference: credit}
        weights = {terms.reference: 1.0}
    elif isinstance(terms, CreditIndexTerms):
        what, curves = "credit index swap", _index_curves(terms, discount, credit, defaulted)
        weights = {m.reference: float(m.weight) for m in terms.constituents}
    else:
        raise RatesInputError(
            f"terms are CreditDefaultSwapTerms or CreditIndexTerms, got {terms!r}."
        )
    _require_currency(terms.currency, discount, what)
    book = _protection(terms, discount, calendars, what)
    notional, coupon = float(terms.premium.notional), float(terms.premium.rate)
    jumps: dict[str, float] = {}
    priced: dict[int, float] = {}
    for name, curve in curves.items():
        if id(curve) not in priced:
            protection, annuity = book.legs(curve)
            priced[id(curve)] = (
                (1.0 - curve.recovery) - coupon * book.accrued - (protection - coupon * annuity)
            )
        jumps[name] = notional * weights[name] * priced[id(curve)]
    return jumps


# --- a total return swap ---------------------------------------------------------


def _require_prices(**prices: object) -> None:
    for name, value in prices.items():
        if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
            raise RatesInputError(f"{name} is a positive Decimal, got {value!r}.")


def _require_amounts(**amounts: object) -> None:
    for name, value in amounts.items():
        if not isinstance(value, Decimal) or not value.is_finite():
            raise RatesInputError(f"{name} is a finite Decimal, got {value!r}.")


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
    _require_prices(reference_price=reference_price, period_start_price=period_start_price)
    _require_amounts(dividends=dividends, funding_rate=funding_rate)
    periods = leg_periods(terms.funding, terms.start, terms.length, calendars)
    index, period = _period_holding(periods, as_of, "total return swap")
    units, notional = terms.exposure(period_start_price, first=index == 0)
    performance, funding = _accrued_return(
        terms,
        period,
        as_of,
        (units, notional),
        reference_price - period_start_price + dividends,
        float(funding_rate),
    )
    lines = [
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
        canonical_key=_key("total_return_swap", terms, as_of, lines),
    )


def _accrued_return(
    terms: TotalReturnSwapTerms,
    period: CouponPeriod,
    day: date,
    exposure: tuple[Decimal, Decimal],
    gained: Decimal,
    rate: float,
) -> tuple[float, float]:
    """A period's return to ``day`` on its units, and the funding accrued on its notional."""

    units, notional = exposure
    elapsed = _accrued_fraction(
        terms.funding, period, day, tenor_months(terms.funding.schedule.step)
    )
    return float(ACCOUNTING_CONTEXT.multiply(units, gained)), float(notional) * rate * elapsed


def _period_holding(
    periods: Sequence[CouponPeriod], day: date, what: str
) -> tuple[int, CouponPeriod]:
    for index, period in enumerate(periods):
        if period.start <= day < period.end:
            return index, period
    raise RatesInputError(f"{day} is in none of the {what}'s periods.")


@dataclass(frozen=True, slots=True)
class _Forward:
    """A reference's expected price and dividends: a spot price grown at the curve less a yield."""

    spot: float
    dividend_yield: float
    discount: DiscountCurve

    def price(self, day: date) -> float:
        t = year_fraction(self.discount.anchor, day, _MODEL_CLOCK)
        return self.spot * math.exp(-self.dividend_yield * t) / self.discount.discount(day)

    def dividends(self, after: date, until: date) -> float:
        """What a unit is expected to pay on the days after ``after``, to ``until``."""

        if self.dividend_yield == 0.0:
            return 0.0
        daily = math.expm1(self.dividend_yield / 365.0)
        days = range(1, (until - after).days + 1)
        return daily * math.fsum(self.price(after + timedelta(days=step)) for step in days)


def total_return_swap_present_value(
    terms: TotalReturnSwapTerms,
    *,
    spot: Decimal,
    period_start_price: Decimal | None,
    dividends: Decimal,
    dividend_yield: float,
    discount: DiscountCurve,
    projection: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """A total return swap's value to its receiver, every period to its end (ADR-0083).

    Args:
        terms: The swap.
        spot: The reference's price at the curves' date.
        period_start_price: Its price at the current period's start; ``None``
            for a swap that has not started.
        dividends: Per reference unit, every dividend it has gone ex in the
            current period by the curves' date.
        dividend_yield: Its continuous dividend yield after that, stated.
        discount: The curve every payment is discounted at, and the reference
            grows at.
        projection: The curve a floating funding index's forwards are read
            off: the discount curve itself, or the index's own.
        calendars: The calendars its funding leg names.
        fixings: Each fixing a period already fixed reads; empty for none.

    ``Valuation.annuity`` is the funding notional's, period by period, and
    ``par_rate`` the fixed funding rate that would value the swap at zero.

    Raises:
        RatesInputError: If an input is malformed, a curve disagrees on
            currency or date, a fixing or a calendar is missing, a price at the
            current period's start is missing or stated for a swap not yet
            started, or the swap has ended.
    """

    if not isinstance(terms, TotalReturnSwapTerms):
        raise RatesInputError(f"terms are TotalReturnSwapTerms, got {terms!r}.")
    _require_prices(spot=spot)
    _require_amounts(dividends=dividends)
    curves = _require_curves(terms.currency, discount, projection)
    q = require_finite(dividend_yield, "A dividend yield")
    as_of = discount.anchor
    funding = terms.funding
    periods = leg_periods(funding, terms.start, terms.length, calendars)
    if periods[-1].end <= as_of:
        raise RatesInputError(f"The total return swap has ended by {as_of}: nothing remains.")
    started = terms.start <= as_of
    if started != (period_start_price is not None):
        raise RatesInputError(
            "A swap that has started states its reference's price at the current period's start, "
            f"and one that has not states None: this one starts on {terms.start}, valued on "
            f"{as_of}, with {period_start_price!r}."
        )
    if not started and dividends:
        raise RatesInputError("A swap that has not started has no dividend of its own to state.")
    forward = _Forward(float(spot), q, discount)
    read: dict[tuple[str, date], Decimal] = {}
    returned, annuities, funded = [], [], []
    accrued = 0.0
    for index, period in enumerate(periods):
        if period.end <= as_of:
            continue
        paid = discount.discount(period.end)
        if isinstance(funding, FixedLeg):
            rate = float(funding.rate)
        else:
            rate = _floating_rate(funding, period, as_of, projection, fixings, read)
            rate += float(funding.spread)
        if period.start <= as_of:
            assert period_start_price is not None
            _require_prices(period_start_price=period_start_price)
            exposure = terms.exposure(period_start_price, first=index == 0)
            units, notional = float(exposure[0]), float(exposure[1])
            gained = forward.price(period.end) - float(period_start_price) + float(dividends)
            gained += forward.dividends(as_of, period.end)
            known = _accrued_funding_rate(terms, period, as_of, fixings, read)
            so_far, owed = _accrued_return(
                terms, period, as_of, exposure, spot - period_start_price + dividends, known
            )
            accrued = so_far - owed
        else:
            opening = forward.price(period.start)
            units, notional = float(terms.units), float(funding.notional)
            if index and terms.reset is TotalReturnReset.FUNDING:
                notional = units * opening
            elif index and terms.reset is TotalReturnReset.UNITS:
                units = notional / opening
            gained = forward.price(period.end) - opening
            gained += forward.dividends(period.start, period.end)
        returned.append(units * gained * paid)
        annuities.append(notional * period.accrual * paid)
        funded.append(rate * annuities[-1])
    total, cost, annuity = math.fsum(returned), math.fsum(funded), math.fsum(annuities)
    lines = [
        f"discount={curves[0].curve_id}",
        f"projection={curves[1].curve_id}",
        f"spot={spot}",
        f"period_start_price={period_start_price}",
        f"dividends={dividends}",
        f"dividend_yield={q!r}",
        *(
            f"fixing={name}|{day.isoformat()}|{value}"
            for (name, day), value in sorted(read.items())
        ),
        *_period_lines(periods),
    ]
    return Valuation(
        as_of=as_of,
        currency=terms.currency,
        value=total - cost,
        legs=(("total_return", total), ("funding", cost)),
        accrued=accrued,
        par_rate=total / annuity,
        annuity=annuity,
        canonical_key=_key("total_return_swap_present_value", terms, as_of, lines),
    )


def _accrued_funding_rate(
    terms: TotalReturnSwapTerms,
    period: CouponPeriod,
    day: date,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> float:
    """The rate the current period has accrued at to ``day``, from what has been published."""

    funding = terms.funding
    if isinstance(funding, FixedLeg):
        return float(funding.rate)
    if period.start >= day:
        return 0.0
    if funding.compounding is not None:
        rate = _overnight_to(funding, period, day, fixings, read)
    else:
        assert period.fixing is not None
        rate = _fixing(fixings, funding.index, period.fixing, read)
    return rate + float(funding.spread)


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


@dataclass(frozen=True, slots=True)
class LoanMark:
    """A price a loan marked each day reads, and the days of a billing period it is read for."""

    price_on: date
    days: int


def loan_marks(
    terms: SecuritiesLoanTerms, period: CouponPeriod, calendars: Mapping[str, TradingDayCalendar]
) -> tuple[LoanMark, ...]:
    """The marks a billing period of a loan marked each day accrues on, in order (ADR-0083).

    Each calendar day from the period's start to the day before its end is on
    the price of the business day its :class:`LoanRevaluation` gives it; days on
    one price are one mark.

    Raises:
        RatesInputError: If the loan is on a stated value, or a calendar is not
            supplied or cannot place a day.
    """

    marking = terms.revaluation
    if marking is None:
        raise RatesInputError("This securities loan is on a stated value: it is never marked.")
    found = resolve_calendars(marking.calendars, calendars, "A loan revaluation")
    marks: list[LoanMark] = []
    for step in range((period.end - period.start).days):
        try:
            open_day = adjust(
                period.start + timedelta(days=step), BusinessDayConvention.PRECEDING, found
            )
            day = subtract_business_days(open_day, marking.lag, found)
        except ConventionError as exc:
            raise RatesInputError(str(exc)) from exc
        if marks and marks[-1].price_on == day:
            marks[-1] = LoanMark(day, marks[-1].days + 1)
        else:
            marks.append(LoanMark(day, 1))
    return tuple(marks)


def value_securities_loan(
    terms: SecuritiesLoanTerms,
    *,
    discount: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    market_fee: Decimal | None = None,
    prices: Mapping[date, Decimal] | None = None,
    spot: Decimal | None = None,
    security_yield: float | None = None,
) -> Valuation:
    """A securities loan's value to its lender, per unit, on the curve's date.

    With no ``market_fee``, the value is the fee leg: the fee still to be
    billed, discounted -- what the loan will earn, not what it is worth to
    trade, since entering a loan costs nothing. With ``market_fee``, the fee a
    loan of the same security and term would earn today, the value is the
    loan's mark against the market: its fee leg less that fee's, so a lender
    locked in below the market holds a loan worth less than nothing. The
    legs report both, ``fee`` and ``market_fee``.

    Args:
        terms: The loan.
        discount: The curve its fees are discounted at; its date is the
            valuation date.
        calendars: The calendars its billing and its revaluation name.
        market_fee: See above.
        prices: For a loan marked each day, the security's price on each day
            already marked in the periods not yet billed.
        spot: For one, the security's price at the curve's date.
        security_yield: For one, what holding the security earns a year,
            continuously: its dividends and what else the caller states. Its
            price grows at the curve less it.

    Raises:
        RatesInputError: If the curve is not in the loan's currency, the loan
            has ended by the curve's date, ``market_fee`` is negative, a loan
            marked each day is not given its prices, spot and yield, or one on
            a stated value is.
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
    stated = (prices, spot, security_yield)
    if (terms.revaluation is not None) != all(item is not None for item in stated) or (
        terms.revaluation is None and any(item is not None for item in stated)
    ):
        raise RatesInputError(
            "A loan marked each day is valued from the security's prices so far, its spot and its "
            "yield; one on a stated value, from none of them."
        )
    marks: list[str] = []
    if terms.revaluation is None:
        assert terms.value is not None
        value_of = float(terms.value)
        accruals = [value_of * p.accrual for p in periods]
        current = periods[0]
        so_far = (
            value_of * year_fraction(current.start, as_of, terms.day_count)
            if current.start < as_of
            else 0.0
        )
    else:
        assert prices is not None and spot is not None and security_yield is not None
        accruals, so_far, marks = _marked_accruals(
            terms, periods, discount, calendars, prices, spot, security_yield
        )
    fee = float(terms.fee)
    discounted = math.fsum(
        accrual * discount.discount(p.end) for accrual, p in zip(accruals, periods, strict=True)
    )
    fee_leg = fee * discounted
    legs: tuple[tuple[str, float], ...] = (("fee", fee_leg),)
    value = fee_leg
    if market_fee is not None:
        market_leg = float(market_fee) * discounted
        legs = (("fee", fee_leg), ("market_fee", -market_leg))
        value = fee_leg - market_leg
    lines = [
        f"discount={discount.curve_id}",
        *(() if market_fee is None else (f"market_fee={market_fee}",)),
        *marks,
        *_period_lines(periods),
    ]
    return Valuation(
        as_of=as_of,
        currency=terms.currency,
        value=value,
        legs=legs,
        accrued=fee * so_far,
        par_rate=None,
        annuity=None,
        canonical_key=_key("securities_loan", terms, as_of, lines),
    )


def _marked_accruals(
    terms: SecuritiesLoanTerms,
    periods: Sequence[CouponPeriod],
    discount: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    prices: Mapping[date, Decimal],
    spot: Decimal,
    security_yield: float,
) -> tuple[list[float], float, list[str]]:
    """Each period's loan value times its year fraction; the first's to date; the inputs read.

    A day marked before the curve's date reads the price stated for it; one
    marked on it reads the spot, and one after it the forward.
    """

    marking = terms.revaluation
    assert marking is not None
    _require_prices(spot=spot)
    as_of = discount.anchor
    forward = _Forward(float(spot), require_finite(security_yield, "A security's yield"), discount)
    basis = OVERNIGHT_BASES[terms.day_count]
    scale = float(terms.units * marking.margin) / basis
    read: dict[date, Decimal] = {}
    accruals: list[float] = []
    so_far = 0.0
    for period in periods:
        weighed = []
        day = period.start
        for mark in loan_marks(terms, period, calendars):
            if mark.price_on < as_of:
                price = prices.get(mark.price_on)
                if price is None:
                    raise RatesInputError(
                        f"The loan is marked at {terms.security}'s price on {mark.price_on}, "
                        "before the valuation date, and none is supplied."
                    )
                _require_prices(price=price)
                read[mark.price_on] = price
                level = float(price)
            else:
                level = forward.price(mark.price_on)
            weighed.append(level * mark.days)
            # The days of this mark already behind the valuation date.
            behind = min(max((as_of - day).days, 0), mark.days)
            so_far += scale * level * behind
            day += timedelta(days=mark.days)
        accruals.append(scale * math.fsum(weighed))
    lines = [
        f"spot={spot}",
        f"security_yield={forward.dividend_yield!r}",
        *(f"price={day.isoformat()}|{value}" for day, value in sorted(read.items())),
    ]
    return accruals, so_far, lines
