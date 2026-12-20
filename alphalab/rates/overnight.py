"""Overnight rates compounded in arrears (v4.4, ADR-0080).

The convention of every overnight-rate swap and note since the IBOR
transition -- SOFR, ESTR, SONIA, TONA -- as the 2021 ISDA definitions state
it. A leg declaring :class:`~alphalab.rates.terms.CompoundedInArrears` reads a
rate for every business day of each period, not one fixing a period:

* each business day ``b_i`` of the period ``[start, end)``, in the leg's
  calendars, reads the rate published for the business day ``lookback``
  business days before it, weighted by the calendar days ``d_i`` to the next
  business day;
* under an **observation shift**, the weights are the observation period's
  -- every date shifted back ``lookback`` business days -- and each day reads
  its own rate;
* under a **lockout**, the period's last ``lockout`` business days read the
  rate of the business day before them;
* the period's rate is ``(prod(1 + r_i * d_i / B) - 1) * B / D``, ``B`` the
  basis's days (360 or 365) and ``D`` the days weighed, unrounded; the spread
  is added after compounding.

:func:`overnight_days` places each day, and :func:`compounded_rate` compounds
the published rates under the accounting context -- the same on every host,
as a booked payment must be. A valuation projects each day not yet published
off a curve (:mod:`alphalab.rates.pricing`); with no lookback, the projected
period telescopes to ``P(start) / P(end)``, as a quoted swap's floating leg
does.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.business_days import (
    add_business_days,
    is_business_day,
    subtract_business_days,
)
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.terms import OVERNIGHT_BASES, FloatingLeg, resolve_calendars

__all__ = ["OvernightDay", "compounded_rate", "overnight_days"]


@dataclass(frozen=True, slots=True)
class OvernightDay:
    """One business day of a compounded period.

    Attributes:
        accrues: The period's business day it is.
        rate_on: The business day whose published rate it reads.
        days: The calendar days that rate is weighted by.
    """

    accrues: date
    rate_on: date
    days: int


def overnight_days(
    leg: FloatingLeg,
    start: date,
    end: date,
    calendars: Mapping[str, TradingDayCalendar],
) -> tuple[OvernightDay, ...]:
    """Each business day a period of ``leg`` from ``start`` to ``end`` compounds, in order.

    Raises:
        RatesInputError: If the leg does not compound, a calendar it names is
            not supplied, ``start`` or ``end`` is not a business day of its
            calendars, or a lockout leaves no day before it.
    """

    compounding = leg.compounding
    if compounding is None:
        raise RatesInputError(f"{leg.index}'s leg reads one fixing a period: it does not compound.")
    found = resolve_calendars(leg.schedule.calendars, calendars, "A compounded leg")
    lookback = compounding.lookback
    try:
        for day in (start, end):
            if not is_business_day(day, found):
                raise RatesInputError(
                    f"A compounded period runs between business days, and {day} is not one of "
                    f"{', '.join(leg.schedule.calendars)}."
                )
        accrual = [start]
        while True:
            following = add_business_days(accrual[-1], 1, found)
            if following >= end:
                break
            accrual.append(following)
        bounds = [*accrual, end]
        if compounding.observation_shift:
            # The observation period's business days, each the accrual day
            # ``lookback`` business days on: the weights are theirs.
            observed = [subtract_business_days(day, lookback, found) for day in bounds]
            days = [
                OvernightDay(accrual[i], observed[i], (observed[i + 1] - observed[i]).days)
                for i in range(len(accrual))
            ]
        else:
            days = [
                OvernightDay(
                    accrual[i],
                    subtract_business_days(accrual[i], lookback, found) if lookback else accrual[i],
                    (bounds[i + 1] - accrual[i]).days,
                )
                for i in range(len(accrual))
            ]
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc
    lockout = compounding.lockout
    if lockout:
        if lockout >= len(days):
            raise RatesInputError(
                f"A lockout of {lockout} business days in a period of {len(days)} leaves no day "
                "before it whose rate the locked days read."
            )
        held = days[-lockout - 1].rate_on
        days[-lockout:] = [OvernightDay(day.accrues, held, day.days) for day in days[-lockout:]]
    return tuple(days)


def compounded_rate(
    leg: FloatingLeg, days: Sequence[OvernightDay], rates: Mapping[date, Decimal]
) -> Decimal:
    """A period's compounded rate, before its spread, from each day's published rate.

    ``(prod(1 + r_i * d_i / B) - 1) * B / D`` under the accounting context,
    unrounded: the same on every host.

    Raises:
        RatesInputError: If the leg does not compound, there is no day to
            compound, or a day's rate is not in ``rates``.
    """

    if leg.compounding is None:
        raise RatesInputError(f"{leg.index}'s leg reads one fixing a period: it does not compound.")
    if not days:
        raise RatesInputError("A compounded period has at least one business day.")
    ctx = ACCOUNTING_CONTEXT
    basis = Decimal(OVERNIGHT_BASES[leg.day_count])
    growth = Decimal(1)
    weighed = 0
    for day in days:
        if day.rate_on not in rates:
            raise RatesInputError(
                f"{leg.index}'s rate for {day.rate_on} is not supplied, and a compounded period "
                "reads every day's: none is assumed."
            )
        accrued = ctx.divide(ctx.multiply(rates[day.rate_on], Decimal(day.days)), basis)
        growth = ctx.multiply(growth, ctx.add(Decimal(1), accrued))
        weighed += day.days
    return ctx.divide(ctx.multiply(ctx.subtract(growth, Decimal(1)), basis), Decimal(weighed))
