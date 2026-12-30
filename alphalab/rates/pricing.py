"""Swaps and FRAs: their periods from declared terms, and their values off curves (ADR-0065).

A leg's periods are its regular schedule from the instrument's start
(:func:`~alphalab.rates.schedule.regular_schedule`), each paying at its end, or
where its leg's payment lag, calendars and convention put it (ADR-0080,
ADR-0090). A floating period's fixing date is the leg's reset lag in business
days before the period's start, in its index's calendars where it states them
and the leg's where it does not. Every calendar is the caller's, found by the
id the terms name.

What is known and what is projected
-----------------------------------
A valuation is as of the discount curve's anchor. A period paying on or before
the anchor has been paid, and is not valued. A floating period fixed before
the anchor has a known rate: its fixing is the caller's to supply, and one not
supplied is refused, never projected. A period fixing on or after the anchor is
projected: the simple forward over the period itself, read off the projection
curve, as a bootstrap's quoted swap reads it -- or, where the leg states its
index's conventions, over the index's own deposit, from its spot date for its
tenor (ADR-0090).

An overnight period reads a rate for every business day: those before the
anchor are known, and the rest projected, each over its own overnight deposit.
A rounding the leg states is applied once every rate the period reads is
known, when its coupon is the one that will be booked. A period still
projecting a rate is not rounded: a curve's value would then move in steps.

Values, to one unit held
------------------------
Writing ``D`` for the discount curve and ``tau`` for a period's year fraction
under its leg's basis:

* a fixed leg: ``sum(notional * rate * tau_i * D(t_i))``;
* a floating leg: ``sum(notional * (rate_j + spread) * tau_j * D(t_j))``, each
  ``rate_j`` fixed or projected;
* a swap: its fixed leg less its floating leg. Its annuity is
  ``sum(notional * tau_i * D(t_i))`` over the fixed periods still to pay, and
  its par rate is the fixed rate that values it at zero: the floating leg over
  the annuity;
* an FRA, until it settles at its start: ``notional * (F - rate) * tau *
  D(end)``, ``F`` its fixing or its projected forward.

What a position has accrued is stated by its terms (:func:`swap_accrued`): each
leg's notional times its rate times the year fraction from the current period's
start under its basis, a floating period's at its fixing plus its spread.

Identity
--------
A :class:`Valuation`'s ``valuation_id`` is SHA-256 over its canonical key: the
terms, the periods as the calendars placed them, the curves' identities, every
fixing read, and the date. Its values are class 3 -- the curves are read
through ``exp`` -- and are recorded beside the identity, never in it.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Final, Protocol

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.conventions.business_days import (
    Tenor,
    add_business_days,
    add_tenor,
    adjust,
    is_business_day,
    subtract_business_days,
)
from alphalab.conventions.daycount import DayCount, DayCountTerms, required_terms
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import accrual, period_fraction
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.overnight import OvernightDay, overnight_days, overnight_rate
from alphalab.rates.schedule import placed_schedule, tenor_months
from alphalab.rates.terms import (
    OVERNIGHT_BASES,
    CompoundedInArrears,
    FixedLeg,
    FloatingLeg,
    FraTerms,
    LegSchedule,
    RatesTerms,
    SwapTerms,
    rates_terms_to_primitives,
    resolve_calendars,
)

__all__ = [
    "VALUATION_KEY_SCHEME",
    "CouponPeriod",
    "Fixings",
    "Valuation",
    "fra_settlement",
    "leg_periods",
    "period_notional",
    "swap_accrued",
    "value_flows",
    "value_fra",
    "value_swap",
]

#: The scheme of a valuation's canonical key; a change to the key is a new scheme.
VALUATION_KEY_SCHEME: Final = "alphalab.rates.valuation.v1"

#: Fixings by index name and fixing date: the rate each was fixed at.
Fixings = Mapping[tuple[str, date], Decimal]


@dataclass(frozen=True, slots=True)
class CouponPeriod:
    """One period of a leg: its dates, its year fraction, and a floating period's fixing date.

    Attributes:
        start: Its first accrual date.
        end: Its last.
        accrual: Its year fraction under the leg's basis.
        fixing: The day its rate is fixed; ``None`` for a fixed leg's. An
            overnight period's is the day of the last rate it reads.
        payment: The day it pays: its end, unless its leg states a payment
            lag (v4.4, ADR-0080) or a payment convention (ADR-0090). ``None``
            given is its end.
        overnight: Each rate an overnight period reads, in order (v4.4,
            ADR-0090); empty for any other.
        deposit: The dates its index's own deposit runs between, where the leg
            states its index's conventions (v4.4, ADR-0090); ``None`` for any
            other, whose forward is read over the period.
        notional: Its own notional, where its leg states one of each period's
            (v4.5, ADR-0113); ``None`` where it is the leg's.
        grid: For a broken period, the regular dates it lies between.
        reads: For a broken period of a term leg, the indices its rate is read
            off and the weight of each.
        stated: For one whose rate the contract fixes, that rate.
    """

    start: date
    end: date
    accrual: float
    fixing: date | None
    payment: date | None = None
    overnight: tuple[OvernightDay, ...] = ()
    deposit: tuple[date, date] | None = None
    notional: Decimal | None = None
    grid: tuple[date, ...] = ()
    reads: tuple[tuple[str, Decimal], ...] = ()
    stated: Decimal | None = None

    def __post_init__(self) -> None:
        if self.payment is None:
            object.__setattr__(self, "payment", self.end)

    @property
    def pays(self) -> date:
        """The day it pays, as a date: :attr:`payment`, which is never ``None`` once made."""

        assert self.payment is not None
        return self.payment


def period_notional(leg: FixedLeg | FloatingLeg, period: CouponPeriod) -> Decimal:
    """What a period accrues on: its own notional, or its leg's (v4.5, ADR-0113)."""

    return leg.notional if period.notional is None else period.notional


def leg_periods(
    leg: FixedLeg | FloatingLeg,
    start: date,
    length: Tenor,
    calendars: Mapping[str, TradingDayCalendar],
) -> tuple[CouponPeriod, ...]:
    """A leg's periods from ``start`` for ``length``, placed in the calendars it names.

    Raises:
        RatesInputError: If a calendar it names is not supplied, the length is
            not a whole number of its steps, its basis cannot measure a
            period, or a rate it reads has no day it is published on.
    """

    schedule = leg.schedule
    found = resolve_calendars(schedule.calendars, calendars, "A leg")
    placed = placed_schedule(
        start,
        length,
        schedule.step,
        schedule.convention,
        found,
        end_of_month=schedule.end_of_month,
        stub=schedule.stub,
    )
    dates = placed.dates
    if leg.notionals and len(leg.notionals) != len(dates) - 1:
        raise RatesInputError(
            f"A leg of {len(dates) - 1} periods states {len(leg.notionals)} notionals: each "
            "period has its own."
        )
    months = tenor_months(schedule.step)
    frequency = 12 // months if 12 % months == 0 else None
    periods = []
    for number, (first, last) in enumerate(pairwise(dates)):
        grid = placed.grid if number == placed.broken else ()
        tau = period_fraction(
            first, last, leg.day_count, frequency=frequency, termination=dates[-1], grid=grid
        )
        reads: tuple[tuple[str, Decimal], ...] = ()
        stated: Decimal | None = None
        fixing: date | None = None
        overnight: tuple[OvernightDay, ...] = ()
        deposit: tuple[date, date] | None = None
        final = last == dates[-1]
        try:
            if isinstance(leg, FloatingLeg):
                if leg.compounding is not None:
                    overnight = overnight_days(leg, first, last, calendars, last=final)
                    fixing = overnight[-1].rate_on
                elif grid:
                    assert leg.stub_rate is not None  # a term leg with a stub states it
                    fixing = subtract_business_days(first, leg.reset_lag, found)
                    stated = leg.stub_rate.rate
                    reads = _interpolated(leg, first, last, found)
                elif leg.index_conventions is not None:
                    fixing, deposit = _deposit(leg, first, calendars)
                else:
                    fixing = subtract_business_days(first, leg.reset_lag, found)
            payment = _payment(schedule, last, final, calendars)
        except ConventionError as exc:
            raise RatesInputError(str(exc)) from exc
        own = leg.notionals[number] if leg.notionals else None
        periods.append(
            CouponPeriod(
                first, last, tau, fixing, payment, overnight, deposit, own, grid, reads, stated
            )
        )
    return tuple(periods)


def _interpolated(
    leg: FloatingLeg, first: date, last: date, calendars: Sequence[TradingDayCalendar]
) -> tuple[tuple[str, Decimal], ...]:
    """The indices a broken period reads, and each one's weight: linear in the days they run for."""

    assert leg.stub_rate is not None
    between = leg.stub_rate.between
    if len(between) < 2:
        return tuple((index, Decimal(1)) for index, _ in between)
    schedule = leg.schedule
    (near, shorter), (far, longer) = between
    low, high = (
        (
            add_tenor(
                first, tenor, schedule.convention, calendars, end_of_month=schedule.end_of_month
            )
            - first
        ).days
        for tenor in (shorter, longer)
    )
    days = (last - first).days
    if not low <= days <= high or low == high:
        raise RatesInputError(
            f"A broken period of {days} days from {first} is not between {near}'s {low} and "
            f"{far}'s {high}: its rate is read between two that are either side of it."
        )
    weight = ACCOUNTING_CONTEXT.divide(Decimal(days - low), Decimal(high - low))
    return (near, ACCOUNTING_CONTEXT.subtract(Decimal(1), weight)), (far, weight)


def _payment(
    schedule: LegSchedule, end: date, final: bool, calendars: Mapping[str, TradingDayCalendar]
) -> date:
    """The day a period ending on ``end`` pays, by its leg's lag, calendars and convention."""

    own = schedule.last_payment_lag
    lag = own if final and own is not None else schedule.payment_lag
    if not lag and schedule.payment_convention is None:
        return end
    ids = schedule.payment_calendars or schedule.calendars
    found = resolve_calendars(ids, calendars, "A leg's payment")
    if lag:
        return add_business_days(end, lag, found)
    assert schedule.payment_convention is not None
    return adjust(end, schedule.payment_convention, found)


def _deposit(
    leg: FloatingLeg, start: date, calendars: Mapping[str, TradingDayCalendar]
) -> tuple[date, tuple[date, date]]:
    """A term index's fixing for a period from ``start``, and the dates its deposit runs between."""

    own = leg.index_conventions
    assert own is not None
    found = resolve_calendars(own.calendars, calendars, "A term index")
    fixing = subtract_business_days(start, leg.reset_lag, found)
    if not is_business_day(fixing, found):
        raise RatesInputError(
            f"A period from {start} resets with no lag, on no business day of "
            f"{', '.join(own.calendars)}: {leg.index} is not published that day."
        )
    begins = add_business_days(fixing, own.spot_lag, found)
    ends = add_tenor(begins, own.tenor, own.convention, found, end_of_month=own.end_of_month)
    if ends <= begins:
        raise RatesInputError(
            f"{leg.index}'s deposit from {begins} for {own.tenor.label} ends on {ends}, not after "
            "it: it has no rate."
        )
    return fixing, (begins, ends)


@dataclass(frozen=True, slots=True)
class Valuation:
    """What an instrument is worth to one unit held, as of a date, and the problem it answers.

    Attributes:
        as_of: The discount curve's anchor.
        currency: The instrument's currency.
        value: Its value to one unit held.
        legs: Each leg's value, by name, to the side that receives it.
        accrued: What one unit has accrued in the current periods.
        par_rate: For a swap, the fixed rate that values it at zero; for an
            FRA, the forward its period is fixed or projected at; for a repo
            not yet started, the rate that values it at zero. ``None`` where
            an instrument has none.
        annuity: For a swap, ``sum(notional * tau_i * D(t_i))`` over the
            fixed periods still to pay; ``None`` otherwise.
        canonical_key: The problem, as the module docstring states it.
    """

    as_of: date
    currency: str
    value: float
    legs: tuple[tuple[str, float], ...]
    accrued: float
    par_rate: float | None
    annuity: float | None
    canonical_key: str

    @property
    def valuation_id(self) -> str:
        """SHA-256 over :attr:`canonical_key`."""

        return hashlib.sha256(self.canonical_key.encode("utf-8")).hexdigest()

    @property
    def clean(self) -> float:
        """The value less what is accrued."""

        return self.value - self.accrued


def _require_curves(
    currency: str, discount: object, projection: object
) -> tuple[DiscountCurve, DiscountCurve]:
    for curve, what in ((discount, "discount"), (projection, "projection")):
        if not isinstance(curve, DiscountCurve):
            raise RatesInputError(f"The {what} curve is a DiscountCurve, got {curve!r}.")
        if curve.currency != currency:
            raise RatesInputError(
                f"The {what} curve {curve.name!r} is in {curve.currency}; the instrument is in "
                f"{currency}."
            )
    assert isinstance(discount, DiscountCurve) and isinstance(projection, DiscountCurve)
    if discount.anchor != projection.anchor:
        raise RatesInputError(
            f"The discount curve is from {discount.anchor} and the projection curve from "
            f"{projection.anchor}: a valuation is as of one date."
        )
    return discount, projection


def _fixing(
    fixings: Fixings, index: str, day: date, read: dict[tuple[str, date], Decimal]
) -> float:
    key = (index, day)
    if key not in fixings:
        raise RatesInputError(
            f"{index}'s fixing on {day} is not supplied, and a rate fixed before the valuation "
            "date is known, never projected."
        )
    value = fixings[key]
    if not isinstance(value, Decimal) or not value.is_finite():
        raise RatesInputError(f"{index}'s fixing on {day} is {value!r}, not a finite Decimal.")
    read[key] = value
    return float(value)


def _term_fixing(
    leg: FloatingLeg,
    period: CouponPeriod,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> float:
    """A term period's rate, once it is known: its index's fixing, or what a broken one reads."""

    if period.stated is not None:
        return float(period.stated)
    assert period.fixing is not None
    if period.reads:
        return math.fsum(
            float(weight) * _fixing(fixings, index, period.fixing, read)
            for index, weight in period.reads
        )
    return _fixing(fixings, leg.index, period.fixing, read)


class _Discounts(Protocol):
    """What a projection reads: a curve, or one being solved."""

    def discount(self, day: date) -> float: ...


def _published(
    days: Sequence[OvernightDay],
    leg: FloatingLeg,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> dict[date, Decimal]:
    """The published rate of each day ``days`` read, each one supplied."""

    for day in days:
        _fixing(fixings, leg.index, day.rate_on, read)
    return {day.rate_on: fixings[leg.index, day.rate_on] for day in days}


def _rate_reader(
    leg: FloatingLeg,
    period: CouponPeriod,
    as_of: date,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> Callable[[_Discounts], float]:
    """A period's rate, before its spread, as a function of the curve its forwards are read off.

    What was published before ``as_of`` is read here, once; the function
    returned reads only the curve, so a bootstrap can ask it for each trial.
    """

    if leg.compounding is not None:
        return _overnight_reader(leg, period, as_of, fixings, read)
    assert period.fixing is not None
    if period.fixing < as_of or period.stated is not None:
        known = _term_fixing(leg, period, fixings, read)
        return lambda curve: known
    own = leg.index_conventions
    if own is None or period.deposit is None:
        first, last, tau = period.start, period.end, period.accrual
    else:
        assert period.deposit is not None
        first, last = period.deposit
        tau = accrual(first, last, own.day_count)
    return lambda curve: (curve.discount(first) / curve.discount(last) - 1.0) / tau


def _overnight_reader(
    leg: FloatingLeg,
    period: CouponPeriod,
    as_of: date,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> Callable[[_Discounts], float]:
    """An overnight period's rate: the published days', and the rest projected (ADR-0080).

    Each projected day's rate is the curve's forward over its own overnight
    deposit. Compounded days that follow one another, each weighed by its
    deposit's own days, telescope to one ratio of discount factors.
    """

    days = period.overnight
    if days[-1].rate_on < as_of:
        rate = float(overnight_rate(leg, days, _published(days, leg, fixings, read)))
        return lambda curve: rate
    basis = OVERNIGHT_BASES[leg.day_count]
    compounds = isinstance(leg.compounding, CompoundedInArrears)
    known, weighed = 0.0, 0
    # Each projected stretch: the deposit's dates, and the share of its growth earned.
    stretches: list[tuple[date, date, float]] = []
    for day in days:
        weighed += day.days
        if day.rate_on < as_of:
            interest = _fixing(fixings, leg.index, day.rate_on, read) * day.days / basis
            known += (1.0 + known) * interest if compounds else interest
            continue
        share = day.days / (day.matures - day.rate_on).days
        if compounds and share == 1.0 and stretches and stretches[-1][1:] == (day.rate_on, 1.0):
            stretches[-1] = (stretches[-1][0], day.matures, 1.0)
        else:
            stretches.append((day.rate_on, day.matures, share))

    def projected(curve: _Discounts) -> float:
        grown = known
        for first, last, share in stretches:
            interest = (curve.discount(first) / curve.discount(last) - 1.0) * share
            grown += (1.0 + grown) * interest if compounds else interest
        return grown * basis / weighed

    return projected


def _floating_rate(
    leg: FloatingLeg,
    period: CouponPeriod,
    as_of: date,
    projection: DiscountCurve,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> float:
    return _rate_reader(leg, period, as_of, fixings, read)(projection)


def _period_keys(name: str, periods: Sequence[CouponPeriod]) -> list[str]:
    """A leg's periods as a key states them."""

    lines = [
        f"period={name}|{p.start.isoformat()}|{p.end.isoformat()}|"
        f"{'' if p.fixing is None else p.fixing.isoformat()}"
        # A period paid on another day than its end says so (v4.4); every
        # other line is v4.3's.
        + ("" if p.pays == p.end else f"|{p.pays.isoformat()}")
        for p in periods
    ]
    return [*lines, *(line for p in periods for line in _placed(f"{name}|", p))]


def _placed(name: str, period: CouponPeriod) -> list[str]:
    """What a leg's calendars placed for a period beyond its own dates (v4.4), as key lines."""

    lines = []
    if period.overnight:
        stated = "\n".join(
            f"{day.accrues}|{day.rate_on}|{day.days}|{day.matures}" for day in period.overnight
        )
        digest = hashlib.sha256(stated.encode("utf-8")).hexdigest()
        lines.append(f"overnight={name}{period.start.isoformat()}|{digest}")
    if period.deposit is not None:
        first, last = period.deposit
        lines.append(f"deposit={name}{period.start.isoformat()}|{first}|{last}")
    if period.grid:
        between = "|".join(day.isoformat() for day in period.grid)
        read = "|".join(f"{index}*{weight}" for index, weight in period.reads)
        lines.append(f"broken={name}{period.start.isoformat()}|{between}|{read}")
    return lines


def _key(
    kind: str,
    terms: RatesTerms,
    as_of: date,
    curves: Sequence[tuple[str, DiscountCurve]],
    periods: tuple[tuple[str, tuple[CouponPeriod, ...]], ...],
    read: Mapping[tuple[str, date], Decimal],
    stated: Sequence[str] = (),
) -> str:
    lines = [
        VALUATION_KEY_SCHEME,
        f"kind={kind}",
        f"terms={json.dumps(rates_terms_to_primitives(terms), sort_keys=True)}",
        f"as_of={as_of.isoformat()}",
        *(f"{role}={curve.curve_id}" for role, curve in curves),
        *stated,
    ]
    for name, leg in periods:
        lines += _period_keys(name, leg)
    lines += [
        f"fixing={index}|{day.isoformat()}|{value}" for (index, day), value in sorted(read.items())
    ]
    return "\n".join(lines)


def _accrued_fraction(
    leg: FixedLeg | FloatingLeg, period: CouponPeriod, day: date, months: int
) -> float:
    if day <= period.start:
        return 0.0
    frequency = 12 // months if 12 % months == 0 else None
    needed = required_terms(leg.day_count)
    if not needed:
        return accrual(period.start, day, leg.day_count)
    if needed == frozenset({"termination"}):
        return accrual(period.start, day, leg.day_count, DayCountTerms(termination=period.end))
    if period.grid and leg.day_count is DayCount.ACT_ACT_ICMA:
        return period_fraction(
            period.start,
            day,
            leg.day_count,
            frequency=frequency,
            termination=period.end,
            grid=period.grid,
        )
    return accrual(
        period.start,
        day,
        leg.day_count,
        DayCountTerms(period_start=period.start, period_end=period.end, frequency=frequency),
    )


def swap_accrued(
    terms: SwapTerms,
    day: date,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> float:
    """What one unit of the swap has accrued on ``day``: its fixed leg's less its floating leg's.

    Each leg's current period -- the one that started before ``day``, ends
    after it and is still to pay -- accrues its notional times its rate times
    the year fraction from its start to ``day`` under its basis. A floating
    period's rate is its fixing plus its spread, and its fixing must be
    supplied.

    Raises:
        RatesInputError: As :func:`leg_periods`, or if a fixing is missing.
    """

    return _swap_accrued(
        terms,
        day,
        leg_periods(terms.fixed, terms.start, terms.length, calendars),
        leg_periods(terms.floating, terms.start, terms.length, calendars),
        fixings,
    )


def _swap_accrued(
    terms: SwapTerms,
    day: date,
    fixed: Sequence[CouponPeriod],
    floating: Sequence[CouponPeriod],
    fixings: Fixings,
) -> float:
    read: dict[tuple[str, date], Decimal] = {}
    received = _leg_accrued(terms.fixed, fixed, day, fixings, read)
    return received - _leg_accrued(terms.floating, floating, day, fixings, read)


def _leg_accrued(
    leg: FixedLeg | FloatingLeg,
    periods: Sequence[CouponPeriod],
    day: date,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
    notional: Callable[[int], float] | None = None,
) -> float:
    """What a leg has accrued on ``day``, on each period's own notional or ``notional`` of it."""

    total = 0.0
    for number, period in enumerate(periods):
        # One whose convention pays it before its last day has paid what
        # it accrues from then on (ADR-0090).
        if not period.start < day < min(period.end, period.pays):
            continue
        fraction = _accrued_fraction(leg, period, day, tenor_months(leg.schedule.step))
        if isinstance(leg, FloatingLeg) and leg.compounding is not None:
            # The period compounded to ``day``: every rate it reads was
            # published before it, so a curve is never read (ADR-0080).
            rate = _overnight_to(leg, period, day, fixings, read)
            rate += float(leg.spread)
        elif isinstance(leg, FloatingLeg):
            rate = _term_fixing(leg, period, fixings, read) + float(leg.spread)
        else:
            rate = float(leg.rate)
        held = float(period_notional(leg, period)) if notional is None else notional(number)
        total += held * rate * fraction
    return total


def _overnight_to(
    leg: FloatingLeg,
    period: CouponPeriod,
    day: date,
    fixings: Fixings,
    read: dict[tuple[str, date], Decimal],
) -> float:
    """An overnight period's rate to ``day``, from the rates published before it.

    What a period of the leg ending on ``day`` would pay, by the leg's own
    rounding: annualized over the days it weighs, so the accrued interest is it
    times the accrued fraction, as a term floater's is its fixing times the
    fraction.
    """

    assert leg.compounding is not None
    days = [item for item in period.overnight if item.accrues < day]
    if not days:
        return 0.0
    if not leg.compounding.observation_shift:
        # A shifted period weighs its observation period's days, which the
        # day it has accrued to does not cut short.
        held = days[-1]
        days[-1] = replace(held, days=min(held.days, (day - held.accrues).days))
    return float(overnight_rate(leg, days, _published(days, leg, fixings, read)))


def value_swap(
    terms: SwapTerms,
    *,
    discount: DiscountCurve,
    projection: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """A swap's value to one unit held, receiving fixed and paying floating, on the curves' date.

    Args:
        terms: The swap's terms.
        discount: The curve every payment is discounted at.
        projection: The curve the floating leg's forwards are read off: the
            discount curve itself for one curve, or the index's own.
        calendars: Each calendar the terms name, by id.
        fixings: Each fixing a period fixed before the valuation date reads.
            Required; an empty mapping states that there is none to read.

    Raises:
        RatesInputError: If a curve is in another currency or from another
            date, a calendar or a fixing is missing, or the swap has nothing
            left to pay.
        CurveRangeError: If a payment lies beyond a curve that states no
            extrapolation.
    """

    if not isinstance(terms, SwapTerms):
        raise RatesInputError(f"terms are SwapTerms, got {terms!r}.")
    curves = _require_curves(terms.currency, discount, projection)
    as_of = discount.anchor
    fixed_periods = leg_periods(terms.fixed, terms.start, terms.length, calendars)
    floating_periods = leg_periods(terms.floating, terms.start, terms.length, calendars)
    if fixed_periods[-1].pays <= as_of and floating_periods[-1].pays <= as_of:
        last = max(fixed_periods[-1].pays, floating_periods[-1].pays)
        raise RatesInputError(
            f"The swap's last payment was on {last}; on {as_of} it has nothing left to value."
        )
    read: dict[tuple[str, date], Decimal] = {}
    fixed, annuity = terms.fixed, 0.0
    fixed_terms = []
    # Every period not yet paid: one that has ended but pays later is owed,
    # its rate known (v4.4, ADR-0080). Without a payment lag, the periods
    # not yet ended, as before.
    for period in fixed_periods:
        if period.pays <= as_of:
            continue
        weight = float(period_notional(fixed, period)) * period.accrual
        weight *= discount.discount(period.pays)
        annuity += weight
        fixed_terms.append(weight)
    fixed_value = float(fixed.rate) * math.fsum(fixed_terms)
    floating = terms.floating
    pieces = []
    for period in floating_periods:
        if period.pays <= as_of:
            continue
        rate = _floating_rate(floating, period, as_of, projection, fixings, read)
        pieces.append(
            float(period_notional(floating, period))
            * (rate + float(floating.spread))
            * period.accrual
            * discount.discount(period.pays)
        )
    floating_value = math.fsum(pieces)
    accrued = _swap_accrued(terms, as_of, fixed_periods, floating_periods, fixings)
    key = _key(
        "swap",
        terms,
        as_of,
        (("discount", curves[0]), ("projection", curves[1])),
        (("fixed", fixed_periods), ("floating", floating_periods)),
        read,
    )
    return Valuation(
        as_of,
        terms.currency,
        fixed_value - floating_value,
        (("fixed", fixed_value), ("floating", floating_value)),
        accrued,
        floating_value / annuity if annuity else None,
        annuity,
        key,
    )


def value_fra(
    terms: FraTerms,
    *,
    discount: DiscountCurve,
    projection: DiscountCurve,
    calendars: Mapping[str, TradingDayCalendar],
    fixings: Fixings,
) -> Valuation:
    """An FRA's value to one unit held -- receiving the fixing, paying its rate -- until it settles.

    Raises:
        RatesInputError: As :func:`value_swap`, or if the FRA has settled: it
            settles at its start, and after that nothing is left to value.
    """

    if not isinstance(terms, FraTerms):
        raise RatesInputError(f"terms are FraTerms, got {terms!r}.")
    curves = _require_curves(terms.currency, discount, projection)
    as_of = discount.anchor
    if terms.start <= as_of:
        raise RatesInputError(
            f"The FRA settled at its start, {terms.start}; on {as_of} nothing is left to value."
        )
    found = resolve_calendars(terms.calendars, calendars, "An FRA")
    try:
        fixed_on = subtract_business_days(terms.start, terms.fixing_lag, found)
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc
    tau = accrual(terms.start, terms.end, terms.day_count)
    period = CouponPeriod(terms.start, terms.end, tau, fixed_on)
    read: dict[tuple[str, date], Decimal] = {}
    if fixed_on < as_of:
        forward = _fixing(fixings, terms.index, fixed_on, read)
    else:
        forward = (projection.discount(terms.start) / projection.discount(terms.end) - 1.0) / tau
    value = (
        float(terms.notional) * (forward - float(terms.rate)) * tau * discount.discount(terms.end)
    )
    key = _key(
        "fra",
        terms,
        as_of,
        (("discount", curves[0]), ("projection", curves[1])),
        (("period", (period,)),),
        read,
    )
    return Valuation(
        as_of, terms.currency, value, (("difference", value),), 0.0, forward, None, key
    )


@in_accounting_context
def fra_settlement(terms: FraTerms, fixing: Decimal) -> Decimal:
    """What one unit of an FRA settles for at its start, at ``fixing``: ADR-0065's FRA settlement.

    ``notional * (fixing - rate) * tau / (1 + fixing * tau)``: the period's
    difference, discounted from its end to its start at the fixing itself.
    Exact in ``Decimal`` from the terms and the period's year fraction.

    Raises:
        RatesInputError: If ``fixing`` is not a finite Decimal.
    """

    if not isinstance(fixing, Decimal) or not fixing.is_finite():
        raise RatesInputError(f"A fixing is a finite Decimal, got {fixing!r}.")
    tau = Decimal(repr(accrual(terms.start, terms.end, terms.day_count)))
    return terms.notional * (fixing - terms.rate) * tau / (1 + fixing * tau)


def value_flows(flows: Sequence[tuple[date, float]], *, discount: DiscountCurve) -> Valuation:
    """Riskless flows' value on the discount curve's date: ``sum(cf * D(t))``.

    A fixed-coupon bond's value off a curve, with its flows from
    :func:`~alphalab.rates.quotes.fixed_bond_flows`. A flow on or before the
    curve's date has been paid, and is not valued.

    Raises:
        RatesInputError: If the curve is not one, or a flow is not a finite
            number.
        CurveRangeError: If a flow lies beyond a curve that states no
            extrapolation.
    """

    if not isinstance(discount, DiscountCurve):
        raise RatesInputError(f"discount is a DiscountCurve, got {discount!r}.")
    as_of = discount.anchor
    stated = []
    for day, amount in flows:
        if (
            not isinstance(day, date)
            or isinstance(amount, bool)
            or not isinstance(amount, int | float)
            or not math.isfinite(amount)
        ):
            raise RatesInputError(f"A flow is a date and a finite amount, got {(day, amount)!r}.")
        if day > as_of:
            stated.append((day, float(amount)))
    value = math.fsum(amount * discount.discount(day) for day, amount in stated)
    key = "\n".join(
        [
            VALUATION_KEY_SCHEME,
            "kind=flows",
            f"as_of={as_of.isoformat()}",
            f"discount={discount.curve_id}",
            *(f"flow={day.isoformat()}|{amount!r}" for day, amount in stated),
        ]
    )
    return Valuation(as_of, discount.currency, value, (("flows", value),), 0.0, None, None, key)
