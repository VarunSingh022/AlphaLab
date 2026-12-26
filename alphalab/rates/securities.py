"""Floaters, linkers and repos: their cash flows by declared terms, and their values (ADR-0065).

* **A floater** pays each floating period's ``notional * (rate + spread) *
  tau`` and its redemption at maturity. A rate fixed before the valuation date
  is read as supplied, and one fixing on or after it is projected, as a swap's
  floating leg is (:mod:`alphalab.rates.pricing`).
* **A linker** pays each real coupon, ``notional * rate * tau``, scaled by the
  index ratio ``I(t) / base`` on its period's end. At maturity it pays the
  scaled principal, or the notional itself when it is floored and the ratio is
  below one. ``I(t)`` is its reference index (:func:`reference_index`), read
  from the index's monthly prints by the bond's lag and indexation, and rounded
  as its document says (:func:`index_ratio`). A print it needs and nobody
  supplies is refused, never assumed.
* **A repo** lends one unit of cash per unit held from its start and is repaid
  ``1 + rate * tau`` at its end.

Values
------
A floater and a repo are valued as a swap is, off the curves supplied, as of
the discount curve's anchor. A linker is valued off a **real** curve: its real
coupons and principal discounted at real rates are worth that sum in today's
index units, so its value is today's index ratio times it,
``I(today) / base * (sum(notional * rate * tau_i * R(t_i)) + notional * R(T))``.

Given a **nominal** curve ``N`` as well (v4.4, ADR-0091), a payment whose index
is already published is known, and is worth its amount at ``N``. Its deflation
floor, an option on the ratio at maturity, is valued by the model a caller
states (:mod:`alphalab.rates.inflation`): ``notional * N(T)`` times what the
model expects ``max(1 - ratio, 0)`` to be about the forward the two curves
state, ``I(today) / base * R(T) / N(T)``. No model is assumed: with none
stated the floor is left out of the value, and its leg out of the valuation.
Where a principal is paid, :func:`linker_principal` applies the floor.
"""

from __future__ import annotations

import calendar as gregorian
import math
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import accrual
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.inflation import IndexRatioModel
from alphalab.rates.pricing import (
    Fixings,
    Valuation,
    _accrued_fraction,
    _floating_rate,
    _key,
    _overnight_to,
    _require_curves,
    leg_periods,
)
from alphalab.rates.schedule import tenor_months
from alphalab.rates.terms import (
    FloaterTerms,
    Indexation,
    LinkerTerms,
    RepoTerms,
)

__all__ = [
    "IndexPrints",
    "floater_maturity",
    "index_ratio",
    "linker_principal",
    "reference_index",
    "repo_repayment",
    "value_floater",
    "value_linker",
    "value_repo",
]

#: An index's monthly prints, by index name and the first day of the month each measures.
IndexPrints = Mapping[tuple[str, date], Decimal]

_FIRST: Final = 1


def _month_back(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, _FIRST)


def _print(prints: IndexPrints, index: str, month: date) -> Decimal:
    value = prints.get((index, month))
    if value is None:
        raise RatesInputError(
            f"{index}'s print for {month:%B %Y} is not supplied, and a linker's reference index "
            "is read from its prints, never assumed."
        )
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise RatesInputError(
            f"{index}'s print for {month:%B %Y} is {value!r}, not a positive Decimal."
        )
    return value


def reference_index(terms: LinkerTerms, day: date, prints: IndexPrints) -> Decimal:
    """``day``'s reference index for the linker, by its lag and indexation, in ``Decimal``.

    ``MONTHLY`` is the print of the month ``lag_months`` before ``day``'s.
    ``DAILY_INTERPOLATED`` moves from that print towards the next month's by
    the day of the month: ``I(m - lag) + (d - 1) / D * (I(m - lag + 1) -
    I(m - lag))`` on day ``d`` of a month of ``D`` days. Computed under the
    accounting context, so it is the same on every host, and rounded where the
    linker says so.

    Raises:
        RatesInputError: If a print it reads is not supplied.
    """

    if not isinstance(terms, LinkerTerms):
        raise RatesInputError(f"terms are LinkerTerms, got {terms!r}.")
    first = _print(prints, terms.index, _month_back(day, terms.lag_months))
    if terms.indexation is Indexation.MONTHLY:
        return _rounded(terms, first)
    second = _print(prints, terms.index, _month_back(day, terms.lag_months - 1))
    ctx = ACCOUNTING_CONTEXT
    days = gregorian.monthrange(day.year, day.month)[1]
    weight = ctx.divide(Decimal(day.day - 1), Decimal(days))
    return _rounded(terms, ctx.add(first, ctx.multiply(weight, ctx.subtract(second, first))))


def index_ratio(terms: LinkerTerms, day: date, prints: IndexPrints) -> Decimal:
    """What one unit of real principal is of nominal on ``day``: its reference index over its base.

    Rounded where the linker says so, after the reference index is: a US
    inflation-protected security rounds each to five places (v4.4, ADR-0091).

    Raises:
        RatesInputError: As :func:`reference_index`.
    """

    index = reference_index(terms, day, prints)
    return _rounded(terms, ACCOUNTING_CONTEXT.divide(index, terms.base))


def _rounded(terms: LinkerTerms, figure: Decimal) -> Decimal:
    return figure if terms.index_rounding is None else terms.index_rounding.round(figure)


def _reference_months(terms: LinkerTerms, day: date) -> tuple[date, ...]:
    """The months whose prints ``day``'s reference index reads."""

    first = _month_back(day, terms.lag_months)
    if terms.indexation is Indexation.MONTHLY:
        return (first,)
    return first, _month_back(day, terms.lag_months - 1)


def _published_ratio(
    terms: LinkerTerms,
    day: date,
    as_of: date,
    prints: IndexPrints,
    read: dict[tuple[str, date], Decimal],
) -> float | None:
    """``day``'s index ratio where every print it reads is supplied; ``None`` where one is not.

    Raises:
        RatesInputError: If a print supplied measures a month not over by
            ``as_of``: it was not published by then, and a value that read it
            would know the future.
    """

    months = _reference_months(terms, day)
    if any((terms.index, month) not in prints for month in months):
        return None
    for month in months:
        if month >= as_of.replace(day=_FIRST):
            raise RatesInputError(
                f"{terms.index}'s print for {month:%B %Y} is supplied to a valuation on {as_of}, "
                "and that month is not over: given a nominal curve, every print supplied is one "
                "published by the valuation date."
            )
        read[terms.index, month] = _print(prints, terms.index, month)
    return float(index_ratio(terms, day, prints))


def linker_principal(
    terms: LinkerTerms, prints: IndexPrints, calendars: Mapping[str, TradingDayCalendar]
) -> Decimal:
    """What one unit's principal pays at maturity: the indexed notional, floored at par if stated.

    Raises:
        RatesInputError: As :func:`reference_index`, or if a calendar is missing.
    """

    maturity = leg_periods(terms.leg, terms.start, terms.length, calendars)[-1].end
    ratio = index_ratio(terms, maturity, prints)
    if terms.floored and ratio < 1:
        ratio = Decimal(1)
    return ACCOUNTING_CONTEXT.multiply(terms.leg.notional, ratio)


def floater_maturity(terms: FloaterTerms, calendars: Mapping[str, TradingDayCalendar]) -> date:
    """The day a floater's last coupon and its redemption are paid.

    Its last period's end, or the day after it its leg's payment lag states
    (v4.4, ADR-0080).
    """

    return leg_periods(terms.leg, terms.start, terms.length, calendars)[-1].pays


def repo_repayment(terms: RepoTerms) -> Decimal:
    """What one unit of a repo repays at its end: ``1 + rate * tau``, in ``Decimal``.

    ``tau`` is the shortest ``repr`` of the period's year fraction under the
    repo's basis, so the repayment is the same on every host.
    """

    if not isinstance(terms, RepoTerms):
        raise RatesInputError(f"terms are RepoTerms, got {terms!r}.")
    tau = Decimal(repr(accrual(terms.start, terms.end, terms.day_count)))
    ctx = ACCOUNTING_CONTEXT
    return ctx.add(Decimal(1), ctx.multiply(terms.rate, tau))


def value_floater(
    terms: FloaterTerms,
    *,
    discount: DiscountCurve,
    projection: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """A floater's value to one unit held, as of the curves' date.

    Raises:
        RatesInputError: As :func:`~alphalab.rates.pricing.value_swap`, or if
            the floater has matured.
    """

    if not isinstance(terms, FloaterTerms):
        raise RatesInputError(f"terms are FloaterTerms, got {terms!r}.")
    curves = _require_curves(terms.currency, discount, projection)
    as_of = discount.anchor
    periods = leg_periods(terms.leg, terms.start, terms.length, calendars)
    maturity = periods[-1].pays
    if maturity <= as_of:
        raise RatesInputError(
            f"The floater matured on {maturity}; on {as_of} nothing is left to value."
        )
    leg = terms.leg
    read: dict[tuple[str, date], Decimal] = {}
    coupons: list[float] = []
    accrued = 0.0
    for period in periods:
        # Every coupon not yet paid, discounted from the day it pays: one whose
        # period has ended but pays later is owed, not accrued (ADR-0080).
        if period.pays <= as_of:
            continue
        rate = _floating_rate(leg, period, as_of, projection, fixings, read)
        coupons.append(
            float(leg.notional)
            * (rate + float(leg.spread))
            * period.accrual
            * discount.discount(period.pays)
        )
        if period.start < as_of < period.end:
            fraction = _accrued_fraction(leg, period, as_of, tenor_months(leg.schedule.step))
            # A compounded period has accrued what it compounded to the day,
            # from the rates published before it -- not its projected whole
            # period's rate, which the coupon reads (ADR-0080).
            earned = (
                _overnight_to(leg, period, as_of, fixings, read)
                if leg.compounding is not None
                else rate
            )
            accrued += float(leg.notional) * (earned + float(leg.spread)) * fraction
    coupon_value = math.fsum(coupons)
    principal = float(terms.redemption) * discount.discount(maturity)
    key = _key(
        "floater",
        terms,
        as_of,
        (("discount", curves[0]), ("projection", curves[1])),
        (("coupon", periods),),
        read,
    )
    return Valuation(
        as_of,
        terms.currency,
        coupon_value + principal,
        (("coupons", coupon_value), ("redemption", principal)),
        accrued,
        None,
        None,
        key,
    )


def value_linker(
    terms: LinkerTerms,
    *,
    real: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    prints: IndexPrints,
    nominal: DiscountCurve | None = None,
    floor: IndexRatioModel | None = None,
) -> Valuation:
    """A linker's value to one unit held, off a real curve, as of its date.

    Args:
        terms: The linker.
        real: The curve its real payments are discounted at.
        calendars: Each calendar its leg names, by id.
        prints: Its index's monthly prints. With ``nominal``, only those
            published by the curves' date: a payment they decide is known.
        nominal: The curve a known payment, and the deflation floor, are
            discounted at (v4.4, ADR-0091). ``None``, the default, values
            every payment at real rates, as before.
        floor: How far the ratio at maturity may fall below one, as the caller
            models it. ``None`` values no floor, unless the ratio at maturity
            is known: then what the floor pays is known with it.

    The value's legs are its coupons, its principal and, where it is valued,
    its floor.

    Raises:
        RatesInputError: If a curve is in another currency or from another
            date, a calendar or a print is missing, a print measures a month
            not over, the linker has matured, or a floor is modelled for a
            linker that has none, or without a nominal curve.
    """

    if not isinstance(terms, LinkerTerms):
        raise RatesInputError(f"terms are LinkerTerms, got {terms!r}.")
    if not isinstance(real, DiscountCurve) or real.currency != terms.currency:
        raise RatesInputError(f"A linker in {terms.currency} is valued off a real curve in it.")
    if nominal is not None:
        _require_curves(terms.currency, nominal, real)
    _require_floor(terms, nominal, floor)
    as_of = real.anchor
    periods = leg_periods(terms.leg, terms.start, terms.length, calendars)
    maturity = periods[-1].pays
    if maturity <= as_of:
        raise RatesInputError(
            f"The linker matured on {maturity}; on {as_of} nothing is left to value."
        )
    today = reference_index(terms, as_of, prints)
    ratio = float(index_ratio(terms, as_of, prints))
    leg = terms.leg
    read: dict[tuple[str, date], Decimal] = {}
    # Each at real rates and today's ratio, or known and at nominal rates.
    coupons: list[float] = []
    known: list[float] = []
    published: float | None = None
    accrued = 0.0
    for period in periods:
        if period.pays <= as_of:
            continue
        amount = float(leg.notional) * float(leg.rate) * period.accrual
        if nominal is not None:
            published = _published_ratio(terms, period.end, as_of, prints, read)
        if published is None:
            coupons.append(amount * real.discount(period.pays))
        else:
            assert nominal is not None
            known.append(amount * published * nominal.discount(period.pays))
        if period.start < as_of < period.end:
            fraction = _accrued_fraction(leg, period, as_of, tenor_months(leg.schedule.step))
            accrued += float(leg.notional) * float(leg.rate) * fraction * ratio
    coupon_value = ratio * math.fsum(coupons) + math.fsum(known)
    # The last period's ratio is the principal's: both are read at maturity.
    legs = [("coupons", coupon_value)]
    if published is None:
        legs.append(("principal", ratio * float(leg.notional) * real.discount(maturity)))
    else:
        assert nominal is not None
        legs.append(("principal", published * float(leg.notional) * nominal.discount(maturity)))
    if nominal is not None and terms.floored:
        forward = legs[-1][1] / (float(leg.notional) * nominal.discount(maturity))
        shortfall = _shortfall(floor, forward, as_of, known=published is not None)
        if shortfall is not None:
            worth = float(leg.notional) * nominal.discount(maturity) * shortfall
            legs.append(("floor", worth))
    stated = [f"reference_index={today}"]
    if nominal is not None:
        stated.append(f"nominal={nominal.curve_id}")
        stated += [f"print={i}|{month}|{value}" for (i, month), value in sorted(read.items())]
    if floor is not None:
        stated.append(f"floor={floor.canonical()}")
    key = _key("linker", terms, as_of, (("real", real),), (("coupon", periods),), {}, stated)
    value = math.fsum(worth for _, worth in legs)
    return Valuation(as_of, terms.currency, value, tuple(legs), accrued, None, None, key)


def _require_floor(terms: LinkerTerms, nominal: DiscountCurve | None, floor: object) -> None:
    if floor is None:
        return
    if not isinstance(floor, IndexRatioModel):
        raise RatesInputError(
            f"A deflation floor is valued by an IndexRatioModel, got {floor!r}: how far an index "
            "may fall is its caller's to state."
        )
    if not terms.floored:
        raise RatesInputError(
            "This linker repays its indexed principal whatever it is: it has no floor to value."
        )
    if nominal is None:
        raise RatesInputError(
            "A deflation floor pays par less the indexed principal, in money: its value is "
            "discounted at a nominal curve, and none is stated."
        )


def _shortfall(
    floor: IndexRatioModel | None, forward: float, as_of: date, *, known: bool
) -> float | None:
    """What ``max(1 - ratio, 0)`` is, or is expected to be; ``None`` with no model of it."""

    paid = max(1.0 - forward, 0.0)
    if known:
        return paid
    if floor is None:
        return None
    expected = floor.put(forward, 1.0, as_of)
    if not isinstance(expected, float) or not math.isfinite(expected) or expected < paid - 1e-12:
        raise RatesInputError(
            f"The floor's model expects {expected!r} of a ratio whose forward is {forward!r}: no "
            f"distribution about it expects less than {paid!r}."
        )
    return max(expected, paid)


def value_repo(terms: RepoTerms, *, discount: DiscountCurve) -> Valuation:
    """A repo's value to one unit held -- one unit of cash lent -- as of the curve's date.

    Before its start: its repayment discounted from its end, less the unit lent
    at its start. From its start: its repayment discounted. Its par rate, before
    it starts, is the rate that values it at zero.

    Raises:
        RatesInputError: If the curve is in another currency, or the repo has
            been repaid.
    """

    if not isinstance(terms, RepoTerms):
        raise RatesInputError(f"terms are RepoTerms, got {terms!r}.")
    if not isinstance(discount, DiscountCurve) or discount.currency != terms.currency:
        raise RatesInputError(f"A repo in {terms.currency} is discounted at a curve in it.")
    as_of = discount.anchor
    if terms.end <= as_of:
        raise RatesInputError(
            f"The repo was repaid on {terms.end}; on {as_of} nothing is left to value."
        )
    tau = accrual(terms.start, terms.end, terms.day_count)
    repaid = (1.0 + float(terms.rate) * tau) * discount.discount(terms.end)
    if as_of < terms.start:
        lent = discount.discount(terms.start)
        value, accrued = repaid - lent, 0.0
        par: float | None = (lent / discount.discount(terms.end) - 1.0) / tau
    else:
        value, par = repaid, None
        accrued = (
            float(terms.rate) * accrual(terms.start, as_of, terms.day_count)
            if as_of > terms.start
            else 0.0
        )
    key = _key("repo", terms, as_of, (("discount", discount),), (), {})
    return Valuation(
        as_of, terms.currency, value, (("repayment", repaid),), accrued, par, None, key
    )
