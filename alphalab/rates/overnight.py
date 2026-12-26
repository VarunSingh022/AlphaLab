"""Overnight rates compounded or averaged in arrears (v4.4, ADR-0080, ADR-0090).

The convention of every overnight-rate swap, note and loan since the IBOR
transition -- SOFR, ESTR, SONIA, TONA -- as the 2021 ISDA definitions and the
market's published note and loan conventions state it. A leg declaring
:class:`~alphalab.rates.terms.CompoundedInArrears` or
:class:`~alphalab.rates.terms.AveragedInArrears` reads a rate for every
business day of each period, not one fixing a period:

* each business day ``b_i`` of the period ``[start, end)`` reads the rate
  published for the business day ``lookback`` business days before it,
  weighted by the calendar days ``d_i`` to the next business day. Business
  days are the index's own calendars' where the leg states them, and its
  schedule's where it does not;
* a period that starts on no business day of the index reads, until the first,
  the rate of the last one before it; one that ends on none weighs its last
  rate to its end. Every calendar day of the period is weighed once. Only a
  leg that states its index's calendars has such a period;
* under an **observation shift**, the weights are the observation period's:
  from ``lookback`` business days before the start to ``lookback`` business
  days before the end, each of its days reading its own rate;
* under a **lockout**, the period's last ``lockout`` business days read the
  rate of the business day before them;
* a compounded period's rate is ``(prod(1 + r_i * d_i / B) - 1) * B / D`` and
  an averaged one's ``sum(r_i * d_i) / D``, ``B`` the basis's days (360 or 365)
  and ``D`` the days weighed. The spread is added after.

Nothing is rounded unless the leg says so: each day's interest as it is added,
the period's rate before its spread, or both, by the places and the ties it
states (:class:`~alphalab.conventions.rounding.DecimalRounding`).

:func:`overnight_days` places each day, and :func:`overnight_rate` reads the
published rates under the accounting context -- the same on every host, as a
booked payment must be. A valuation projects each day not yet published off a
curve (:mod:`alphalab.rates.pricing`); where a compounded period weighs each
day by its own deposit's days, the projected days telescope to
``P(first) / P(last)``, as a quoted swap's floating leg does.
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
from alphalab.rates.terms import (
    OVERNIGHT_BASES,
    AveragedInArrears,
    CompoundedInArrears,
    FloatingLeg,
    resolve_calendars,
)

__all__ = ["OvernightDay", "overnight_days", "overnight_rate"]


@dataclass(frozen=True, slots=True)
class OvernightDay:
    """One published rate an overnight period reads, and the days it is weighted by.

    Attributes:
        accrues: The day of the period it accrues from: a business day of the
            index, or the period's first day.
        rate_on: The business day whose published rate it reads.
        days: The calendar days that rate is weighted by.
        matures: The business day after ``rate_on``: the end of the overnight
            deposit whose rate it is, which a curve projects it over.
    """

    accrues: date
    rate_on: date
    days: int
    matures: date


def overnight_days(
    leg: FloatingLeg,
    start: date,
    end: date,
    calendars: Mapping[str, TradingDayCalendar],
    *,
    last: bool | None = None,
) -> tuple[OvernightDay, ...]:
    """Each rate a period of ``leg`` from ``start`` to ``end`` reads, in order.

    Args:
        leg: An overnight leg: its ``compounding`` is stated.
        start: The period's first day.
        end: The day it ends, not itself accrued.
        calendars: Each calendar the leg names, by id.
        last: Whether it is the leg's last period. Needed only where that one
            locks out its own number of days, and refused if not stated then.

    Raises:
        RatesInputError: If the leg reads one fixing a period, a calendar it
            names is not supplied, ``start`` or ``end`` is not a business day
            and the leg does not state its index's calendars, a lockout leaves
            no day before it, or a shifted period observes no day at all.
    """

    terms = _overnight(leg)
    if end <= start:
        raise RatesInputError(f"An overnight period runs from {start} to a later date, not {end}.")
    if terms.last_lockout is not None and last is None:
        raise RatesInputError(
            f"{leg.index}'s leg locks out {terms.last_lockout} business days in its last period "
            f"and {terms.lockout} in the others: state whether this period is the last."
        )
    ids = terms.calendars or leg.schedule.calendars
    found = resolve_calendars(ids, calendars, "An overnight leg")
    try:
        open_start = is_business_day(start, found)
        if not terms.calendars and not (open_start and is_business_day(end, found)):
            closed = end if open_start else start
            raise RatesInputError(
                f"A compounded period runs between business days, and {closed} is not one of "
                f"{', '.join(ids)}. A leg that states its index's own calendars reads the last "
                "rate before a day that is not one of them."
            )
        ladder = _ladder(start, end, terms.lookback, found, open_start=open_start)
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc
    back = terms.lookback
    count = len(ladder) - 1 - back
    if terms.observation_shift:
        # ``lookback`` business days before a start that is not one is the day
        # the next business day looks back to as well: the two are one.
        first = 0 if open_start else 1
        days = [
            OvernightDay(
                start if i == first else ladder[back + i],
                ladder[i],
                (ladder[i + 1] - ladder[i]).days,
                ladder[i + 1],
            )
            for i in range(first, count)
        ]
        if not days:
            raise RatesInputError(
                f"The period from {start} to {end}, shifted back {back} business days of "
                f"{', '.join(ids)}, observes none of them."
            )
    else:
        days = [
            OvernightDay(
                max(start, ladder[back + i]),
                ladder[i],
                (min(end, ladder[back + i + 1]) - max(start, ladder[back + i])).days,
                ladder[i + 1],
            )
            for i in range(count)
        ]
    lockout = terms.last_lockout if last and terms.last_lockout is not None else terms.lockout
    if lockout:
        if lockout >= len(days):
            raise RatesInputError(
                f"A lockout of {lockout} business days in a period of {len(days)} leaves no day "
                "before it whose rate the locked days read."
            )
        held = days[-lockout - 1]
        days[-lockout:] = [
            OvernightDay(day.accrues, held.rate_on, day.days, held.matures)
            for day in days[-lockout:]
        ]
    return tuple(days)


def _overnight(leg: FloatingLeg) -> CompoundedInArrears | AveragedInArrears:
    if leg.compounding is None:
        raise RatesInputError(
            f"{leg.index}'s leg reads one fixing a period: it neither compounds nor averages an "
            "overnight rate."
        )
    return leg.compounding


def _ladder(
    start: date,
    end: date,
    lookback: int,
    calendars: Sequence[TradingDayCalendar],
    *,
    open_start: bool,
) -> list[date]:
    """Every business day from ``lookback`` before the period to the first at or after its end.

    The one at ``lookback`` is the period's first: ``start``, or the last
    business day before a start that is not one.
    """

    first = start if open_start else subtract_business_days(start, 1, calendars)
    before = [first]
    for _ in range(lookback):
        before.append(subtract_business_days(before[-1], 1, calendars))
    ladder = before[::-1]
    while ladder[-1] < end:
        ladder.append(add_business_days(ladder[-1], 1, calendars))
    return ladder


def overnight_rate(
    leg: FloatingLeg, days: Sequence[OvernightDay], rates: Mapping[date, Decimal]
) -> Decimal:
    """A period's rate, before its spread, from each day's published rate.

    Compounded, ``(prod(1 + r_i * d_i / B) - 1) * B / D``; averaged,
    ``sum(r_i * d_i) / D``: under the accounting context, so the same on every
    host. Each day's interest and the period's rate are rounded where the leg
    states a rounding of them, and nothing is where it does not.

    Raises:
        RatesInputError: If the leg reads one fixing a period, there is no day
            to read, or a day's rate is not in ``rates``.
    """

    terms = _overnight(leg)
    if not days:
        raise RatesInputError("An overnight period reads at least one business day.")
    ctx = ACCOUNTING_CONTEXT
    basis = Decimal(OVERNIGHT_BASES[leg.day_count])
    compounds, daily = isinstance(terms, CompoundedInArrears), terms.daily_rounding
    one = Decimal(1)
    grown, weighed = Decimal(0), 0
    for day in days:
        if day.rate_on not in rates:
            raise RatesInputError(
                f"{leg.index}'s rate for {day.rate_on} is not supplied, and an overnight period "
                "reads every day's: none is assumed."
            )
        interest = ctx.divide(ctx.multiply(rates[day.rate_on], Decimal(day.days)), basis)
        if compounds:
            interest = ctx.multiply(ctx.add(one, grown), interest)
        if daily is not None:
            interest = daily.round(interest)
        grown = ctx.add(grown, interest)
        weighed += day.days
    rate = ctx.divide(ctx.multiply(grown, basis), Decimal(weighed))
    return rate if terms.rounding is None else terms.rounding.round(rate)
