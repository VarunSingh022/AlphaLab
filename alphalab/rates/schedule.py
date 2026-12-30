"""A leg's dates, by its declared step, convention and calendars (v4.3, ADR-0065 section 4).

A regular schedule runs from its start for a whole number of steps. Its k-th
date is the start plus k steps -- each counted from the start, never from the
date before it, so a month-end start does not drift -- moved to a business day
of every calendar by the leg's convention, under its end-of-month rule
(:func:`alphalab.conventions.business_days.add_tenor`). A length that is not a
whole number of steps leaves a broken period, and where that goes is the
instrument's choice: a leg states it (:class:`StubPlacement`, v4.5, ADR-0113),
and one that does not is refused rather than placed.

A broken period first is what is left when the regular dates are counted back
from the end, and one last what is left when they are counted forward from the
start. A long one is what is left and the regular period beside it.

The dates accrue as they are adjusted: each period runs from one adjusted date
to the next, and pays at its end.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from itertools import pairwise

from alphalab.conventions.business_days import (
    BusinessDayConvention,
    Tenor,
    TenorUnit,
    add_months,
    add_tenor,
    adjust,
)
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates.exceptions import RatesInputError

__all__ = [
    "PlacedSchedule",
    "StubPlacement",
    "placed_schedule",
    "regular_schedule",
    "tenor_months",
]


class StubPlacement(Enum):
    """Where a schedule's broken period is, and whether the regular one beside it is in it."""

    SHORT_FIRST = "short_first"
    LONG_FIRST = "long_first"
    SHORT_LAST = "short_last"
    LONG_LAST = "long_last"

    @property
    def first(self) -> bool:
        return self in (StubPlacement.SHORT_FIRST, StubPlacement.LONG_FIRST)

    @property
    def long(self) -> bool:
        return self in (StubPlacement.LONG_FIRST, StubPlacement.LONG_LAST)


@dataclass(frozen=True, slots=True)
class PlacedSchedule:
    """A schedule's adjusted dates, and what its broken period is measured against (v4.5).

    Attributes:
        dates: Its start, then each period's end.
        broken: Which period is broken: the first, ``0``, the last, or ``None``.
        grid: The regular dates that period lies between, ascending: the one it starts after,
            and on to the one it ends by. A basis that measures a coupon period measures the
            broken one by these. Empty where none is broken.
    """

    dates: tuple[date, ...]
    broken: int | None = None
    grid: tuple[date, ...] = ()


def tenor_months(tenor: Tenor) -> int:
    """A tenor in months; one in days or weeks is refused, since it is no whole month.

    Raises:
        RatesInputError: If ``tenor`` is not a :class:`Tenor` in months or years.
    """

    if not isinstance(tenor, Tenor):
        raise RatesInputError(f"{tenor!r} is not a Tenor.")
    if tenor.unit is TenorUnit.MONTHS:
        return tenor.count
    if tenor.unit is TenorUnit.YEARS:
        return 12 * tenor.count
    raise RatesInputError(
        f"A schedule steps in months or years; {tenor.label} is in "
        f"{tenor.unit.name.lower()}, which no whole number of months is."
    )


def regular_schedule(
    start: date,
    length: Tenor,
    step: Tenor,
    convention: BusinessDayConvention,
    calendars: Sequence[TradingDayCalendar],
    *,
    end_of_month: bool,
    stub: StubPlacement | None = None,
) -> tuple[date, ...]:
    """The adjusted dates of a regular schedule: its start, then each step's end.

    Args:
        start: The first accrual date, before adjustment.
        length: How long the schedule runs, a whole number of ``step``.
        step: The period, in months or years.
        convention: How a date off a business day moves.
        calendars: The calendars a date must be a business day of, at least one.
        end_of_month: Whether a start on its month's last business day holds
            each date to its month's last business day.
        stub: Where the broken period goes, if ``length`` leaves one (v4.5).

    Raises:
        RatesInputError: If ``length`` is not a whole number of ``step`` and no
            ``stub`` says where the rest goes, or is one and it does; the step is
            in days or weeks, or the length is and there is no stub; or a
            convention or calendar is malformed.
    """

    return placed_schedule(
        start, length, step, convention, calendars, end_of_month=end_of_month, stub=stub
    ).dates


def placed_schedule(
    start: date,
    length: Tenor,
    step: Tenor,
    convention: BusinessDayConvention,
    calendars: Sequence[TradingDayCalendar],
    *,
    end_of_month: bool,
    stub: StubPlacement | None = None,
) -> PlacedSchedule:
    """:func:`regular_schedule`, with which period is broken and what it is measured against.

    ``length`` may be in days or weeks where a ``stub`` is stated: that is how a schedule from
    one stated date to another is.
    """

    if stub is not None:
        return _broken(start, length, step, convention, calendars, end_of_month, stub)
    months, every = tenor_months(length), tenor_months(step)
    if months % every:
        raise RatesInputError(
            f"{length.label} is not a whole number of {step.label} periods, and where the broken "
            "one goes is the instrument's choice: state it (LegSchedule.stub)."
        )
    try:
        dates = [adjust(start, convention, calendars)]
        dates += [
            add_tenor(
                start,
                Tenor(every * k, TenorUnit.MONTHS),
                convention,
                calendars,
                end_of_month=end_of_month,
            )
            for k in range(1, months // every + 1)
        ]
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc
    return PlacedSchedule(_ordered(dates))


def _ordered(dates: Sequence[date]) -> tuple[date, ...]:
    for earlier, later in pairwise(dates):
        if later <= earlier:
            raise RatesInputError(
                f"The schedule's dates {earlier} and {later} are not in order after adjustment: "
                "its step is shorter than a calendar's closures."
            )
    return tuple(dates)


def _broken(
    start: date,
    length: Tenor,
    step: Tenor,
    convention: BusinessDayConvention,
    calendars: Sequence[TradingDayCalendar],
    end_of_month: bool,
    stub: StubPlacement,
) -> PlacedSchedule:
    """The regular dates counted from the end that is regular, as far as the other."""

    if not isinstance(stub, StubPlacement):
        raise RatesInputError(f"A schedule's stub is a StubPlacement, got {stub!r}.")
    if not isinstance(length, Tenor):
        raise RatesInputError(f"{length!r} is not a Tenor.")
    every = tenor_months(step)
    unadjusted = BusinessDayConvention.UNADJUSTED
    try:
        if length.unit in (TenorUnit.DAYS, TenorUnit.WEEKS):
            days = length.count * (7 if length.unit is TenorUnit.WEEKS else 1)
            end = start + timedelta(days=days)
        else:
            end = add_tenor(start, length, unadjusted, calendars, end_of_month=end_of_month)
        anchor, other, sign = (end, start, -1) if stub.first else (start, end, 1)

        def regular(k: int, moves: BusinessDayConvention) -> date:
            if k == 0:
                return adjust(anchor, moves, calendars)
            months = sign * every * k
            return add_months(anchor, months, moves, calendars, end_of_month=end_of_month)

        whole = 0
        while sign * (regular(whole + 1, unadjusted) - other).days < 0:
            whole += 1
        beyond = whole + 1
        if regular(beyond, unadjusted) == other:
            raise RatesInputError(
                f"{length.label} from {start} is {beyond} whole {step.label} periods: a stub "
                "would place nothing, so leave it out."
            )
        if stub.long:
            if whole == 0:
                raise RatesInputError(
                    f"{length.label} from {start} holds no whole {step.label} period for a long "
                    "stub to take in: it is one short one."
                )
            whole -= 1
        kept = [regular(k, convention) for k in range(whole + 1)]
        grid = [regular(k, convention) for k in range(whole, beyond + 1)]
        far = adjust(other, convention, calendars)
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc
    dates = [far, *reversed(kept)] if stub.first else [*kept, far]
    placed = _ordered(dates)
    measured = tuple(reversed(grid)) if stub.first else tuple(grid)
    return PlacedSchedule(placed, 0 if stub.first else len(placed) - 2, measured)
