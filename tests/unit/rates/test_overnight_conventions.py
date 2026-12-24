"""The conventions an overnight leg may state (v4.4, ADR-0090).

The market's published note and loan conventions are the outside check: the
days a five-day look-back reads around Independence Day 2019 are those the
Alternative Reference Rates Committee's 2020 technical appendices work through,
and each structure below -- a look-back, a shifted observation period, a
payment delay with a rate cut-off, daily simple interest -- is one its key
provisions define.

Every other expected value is computed here by a loop of its own over calendar
days, never by the library.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Any

import pytest

from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    DecimalRounding,
    Tenor,
    Ties,
)
from alphalab.rates import (
    AveragedInArrears,
    CompoundedInArrears,
    DiscountCurve,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    Interpolation,
    LegSchedule,
    OvernightDay,
    Pillar,
    RatesInputError,
    SwapTerms,
    leg_periods,
    overnight_days,
    overnight_rate,
    swap_accrued,
    value_floater,
    value_swap,
)

D = Decimal
Overnight = CompoundedInArrears | AveragedInArrears
KINDS = (CompoundedInArrears, AveragedInArrears)
UNADJUSTED = BusinessDayConvention.UNADJUSTED
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


#: The dollar government-securities market's days, and another market's.
USGS = Weekdays(
    frozenset(
        {
            date(2019, 7, 4),
            date(2026, 1, 19),
            date(2026, 2, 16),
            date(2026, 4, 3),
            date(2026, 5, 25),
            date(2026, 6, 19),
            date(2026, 7, 3),
        }
    )
)
LONDON = Weekdays(frozenset({date(2026, 4, 3), date(2026, 4, 6), date(2026, 5, 4)}))
CALENDARS = {"USGS": USGS, "LON": LONDON}


def leg(
    compounding: Overnight,
    *,
    calendars: tuple[str, ...] = ("USGS",),
    convention: BusinessDayConvention = MODIFIED,
    step: str = "3M",
    spread: str = "0",
    notional: str = "1",
) -> FloatingLeg:
    schedule = LegSchedule(Tenor.parse(step), convention, calendars, False)
    return FloatingLeg(
        D(notional), "SOFR", D(spread), DayCount.ACT_360, schedule, 0, "FRBNY", compounding
    )


def own(kind: type[Overnight] = CompoundedInArrears, **stated: Any) -> Overnight:
    """Terms that state the index's own calendars, so a period may start on any day."""

    return kind(calendars=("USGS",), **stated)


# --- the published example ----------------------------------------------------------------


def test_a_five_day_look_back_reads_the_days_the_published_example_reads() -> None:
    # Interest for Tuesday 2 July reads 25 June's rate for a day, and for
    # Wednesday 3 July reads 26 June's for two, over Independence Day.
    days = overnight_days(
        leg(CompoundedInArrears(lookback=5)), date(2019, 7, 2), date(2019, 7, 5), CALENDARS
    )

    assert [(day.accrues, day.rate_on, day.days) for day in days] == [
        (date(2019, 7, 2), date(2019, 6, 25), 1),
        (date(2019, 7, 3), date(2019, 6, 26), 2),
    ]


def test_a_shifted_look_back_weighs_the_day_the_published_example_weighs() -> None:
    # Shifted, 26 June's rate applies for the one day to 27 June.
    days = overnight_days(
        leg(CompoundedInArrears(lookback=5, observation_shift=True)),
        date(2019, 7, 2),
        date(2019, 7, 5),
        CALENDARS,
    )

    assert [(day.accrues, day.rate_on, day.days) for day in days] == [
        (date(2019, 7, 2), date(2019, 6, 25), 1),
        (date(2019, 7, 3), date(2019, 6, 26), 1),
    ]


# --- a period off the index's calendar ----------------------------------------------------


def test_a_period_that_starts_on_a_saturday_reads_fridays_rate_until_monday() -> None:
    # Saturday 10 January to Sunday 18 January 2026.
    days = overnight_days(
        leg(own(), convention=UNADJUSTED), date(2026, 1, 10), date(2026, 1, 18), CALENDARS
    )

    friday, monday = date(2026, 1, 9), date(2026, 1, 12)
    assert days[0] == OvernightDay(date(2026, 1, 10), friday, 2, monday)
    assert [day.accrues for day in days[1:]] == [monday + timedelta(k) for k in range(5)]
    # The last Friday holds for its Friday and Saturday alone: the period ends.
    assert days[-1] == OvernightDay(date(2026, 1, 16), date(2026, 1, 16), 2, date(2026, 1, 20))
    assert sum(day.days for day in days) == 8


def test_a_look_back_from_a_saturday_is_from_the_friday_it_holds() -> None:
    days = overnight_days(
        leg(own(lookback=2), convention=UNADJUSTED),
        date(2026, 1, 10),
        date(2026, 1, 16),
        CALENDARS,
    )

    # Friday the 9th looks back to Wednesday the 7th, and Monday to Thursday.
    assert [day.rate_on for day in days[:3]] == [
        date(2026, 1, 7),
        date(2026, 1, 8),
        date(2026, 1, 9),
    ]


def test_a_shifted_period_from_a_saturday_starts_where_mondays_does() -> None:
    # Two business days before Saturday the 10th and before Monday the 12th are
    # both Thursday the 8th, so the two periods observe the same days.
    terms = leg(own(lookback=2, observation_shift=True), convention=UNADJUSTED)
    saturday = overnight_days(terms, date(2026, 1, 10), date(2026, 1, 31), CALENDARS)
    monday = overnight_days(terms, date(2026, 1, 12), date(2026, 1, 31), CALENDARS)

    assert [(d.rate_on, d.days) for d in saturday] == [(d.rate_on, d.days) for d in monday]
    assert (saturday[0].accrues, monday[0].accrues) == (date(2026, 1, 10), date(2026, 1, 12))
    # Ending on Saturday the 31st, two business days back is Thursday the 29th.
    assert saturday[-1].matures == date(2026, 1, 29)
    with pytest.raises(RatesInputError, match="observes none"):
        overnight_days(terms, date(2026, 1, 10), date(2026, 1, 12), CALENDARS)


def test_a_leg_that_states_no_index_calendar_still_runs_between_business_days() -> None:
    plain = leg(CompoundedInArrears())
    for start, end, closed in (
        (date(2026, 1, 10), date(2026, 1, 16), "2026-01-10"),
        (date(2026, 1, 12), date(2026, 1, 18), "2026-01-18"),
    ):
        with pytest.raises(RatesInputError, match=f"{closed} is not one of USGS"):
            overnight_days(plain, start, end, CALENDARS)
    with pytest.raises(RatesInputError, match="State the index's own calendars"):
        leg(CompoundedInArrears(), convention=UNADJUSTED)


def test_an_index_reads_its_own_calendar_under_a_leg_on_two_markets_days() -> None:
    # Easter Monday is a London holiday and a SOFR day: a leg on both markets'
    # days that did not say SOFR has its own would skip its rate.
    both = ("USGS", "LON")
    start, end = date(2026, 4, 1), date(2026, 4, 8)
    legs_days = overnight_days(leg(CompoundedInArrears(), calendars=both), start, end, CALENDARS)
    index_days = overnight_days(leg(own(), calendars=both), start, end, CALENDARS)
    monday = date(2026, 4, 6)

    assert monday not in {day.rate_on for day in legs_days}
    assert monday in {day.rate_on for day in index_days}
    assert [day.days for day in legs_days] == [1, 5, 1]  # Thursday holds to Tuesday
    assert [day.days for day in index_days] == [1, 4, 1, 1]  # and to Easter Monday


def test_every_calendar_the_terms_name_is_supplied() -> None:
    with pytest.raises(RatesInputError, match="no calendar of that id"):
        overnight_days(leg(own()), date(2026, 1, 12), date(2026, 1, 16), {"LON": LONDON})


# --- any period, any convention, against a loop over calendar days ------------------------


def _published(day: date) -> date:
    while not USGS.is_trading_day(day):
        day -= timedelta(days=1)
    return day


def _before(day: date, count: int) -> date:
    for _ in range(count):
        day = _published(day - timedelta(days=1))
    return day


def _rate(day: date) -> Decimal:
    return D("0.03") + D(random.Random(day.toordinal()).randrange(-400, 400)) / 100000


def _by_calendar_day(terms: Overnight, start: date, end: date) -> dict[date, int]:
    """The days each published rate is weighted by, one calendar day at a time."""

    weights: dict[date, int] = {}
    if terms.observation_shift:
        day, last = _before(start, terms.lookback), _before(end, terms.lookback)
    else:
        day, last = start, end
    cut = None
    if terms.lockout:
        open_days = [start + timedelta(k) for k in range((end - start).days)]
        open_days = [d for d in open_days if USGS.is_trading_day(d)]
        cut = _published(open_days[-terms.lockout] - timedelta(days=1))
    while day < last:
        held = _published(day)
        if not terms.observation_shift:
            held = _before(held, terms.lookback)
        if cut is not None:
            held = min(held, cut)
        weights[held] = weights.get(held, 0) + 1
        day += timedelta(days=1)
    return weights


CONVENTIONS: tuple[dict[str, Any], ...] = (
    {},
    {"lookback": 1},
    {"lookback": 5},
    {"lookback": 2, "observation_shift": True},
    {"lookback": 5, "observation_shift": True},
    {"lockout": 1},
    {"lockout": 4},
)


@pytest.mark.parametrize("stated", CONVENTIONS, ids=str)
def test_every_calendar_day_is_weighed_once_whatever_day_a_period_starts_on(
    stated: dict[str, Any],
) -> None:
    terms = own(**stated)
    drawn = random.Random(90)
    for _ in range(60):
        start = date(2026, 1, 2) + timedelta(drawn.randrange(120))
        end = start + timedelta(drawn.randrange(14, 95))
        days = overnight_days(leg(terms, convention=UNADJUSTED), start, end, CALENDARS)
        weighed: dict[date, int] = {}
        for day in days:
            weighed[day.rate_on] = weighed.get(day.rate_on, 0) + day.days

        assert weighed == _by_calendar_day(terms, start, end), (start, end)
        assert days[0].accrues == start
        assert [d.accrues for d in days] == sorted({d.accrues for d in days})
        assert all(USGS.is_trading_day(d.rate_on) and d.days > 0 for d in days)
        assert all(d.matures == _next(d.rate_on) for d in days)


def _next(day: date) -> date:
    day += timedelta(days=1)
    while not USGS.is_trading_day(day):
        day += timedelta(days=1)
    return day


# --- averaging ----------------------------------------------------------------------------

WEEK = (date(2026, 1, 14), date(2026, 1, 21))  # over Monday 19 January's holiday
RATES = {
    date(2026, 1, 14): D("0.0360"),
    date(2026, 1, 15): D("0.0362"),
    date(2026, 1, 16): D("0.0365"),
    date(2026, 1, 20): D("0.0361"),
}


def test_an_averaged_period_is_its_rates_by_the_days_each_holds() -> None:
    averaged, compounded = (leg(kind()) for kind in (AveragedInArrears, CompoundedInArrears))
    days = overnight_days(averaged, *WEEK, CALENDARS)

    rate = overnight_rate(averaged, days, RATES)

    # (3.60 + 3.62 + 4 * 3.65 + 3.61) / 7 = 25.43 / 7 percent.
    with localcontext() as ctx:
        ctx.prec = 34
        assert abs(rate - D("0.2543") / 7) < D("1e-33")
    # The same days compounded earn interest on interest.
    more = overnight_rate(compounded, overnight_days(compounded, *WEEK, CALENDARS), RATES)
    assert 0 < more - rate < D("0.00001")


@pytest.mark.parametrize("kind", KINDS)
def test_an_overnight_rate_is_read_from_every_day_and_from_nothing_else(
    kind: type[Overnight],
) -> None:
    terms = leg(kind())
    days = overnight_days(terms, *WEEK, CALENDARS)

    with pytest.raises(RatesInputError, match="2026-01-20 is not supplied"):
        overnight_rate(terms, days, {k: v for k, v in RATES.items() if k.day != 20})
    with pytest.raises(RatesInputError, match="at least one business day"):
        overnight_rate(terms, (), RATES)
    with pytest.raises(RatesInputError, match="reads one fixing a period"):
        overnight_rate(replace(terms, compounding=None), days, RATES)


# --- rounding -----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("ties", Ties)
def test_a_period_rate_is_rounded_once_after_every_day_is_in_it(
    kind: type[Overnight], ties: Ties
) -> None:
    exact = leg(kind())
    rounded = leg(kind(rounding=DecimalRounding(7, ties)))
    days = overnight_days(exact, *WEEK, CALENDARS)

    rate = overnight_rate(rounded, days, RATES)

    assert rate == DecimalRounding(7, ties).round(overnight_rate(exact, days, RATES))
    assert rate.as_tuple().exponent == -7


def test_a_published_index_kept_to_eight_places_is_a_daily_rounding() -> None:
    # An index that starts the period at one, grows by each day's rate and is
    # kept to eight places as it does: the period's growth is its last level's.
    terms = leg(CompoundedInArrears(daily_rounding=DecimalRounding(8, Ties.UP)))
    days = overnight_days(terms, date(2026, 1, 5), date(2026, 4, 6), CALENDARS)
    rates = {day.rate_on: _rate(day.rate_on) for day in days}
    index = D(1)
    with localcontext() as ctx:
        ctx.prec = 34
        for day in days:
            step = index * rates[day.rate_on] * day.days / 360
            index += (step * 10**8 + D("0.5")).to_integral_value("ROUND_FLOOR") / 10**8
        expected = (index - 1) * 360 / 91

    assert overnight_rate(terms, days, rates) == expected
    assert expected != overnight_rate(leg(CompoundedInArrears()), days, rates)


def test_an_averaged_day_is_rounded_as_it_is_added() -> None:
    terms = leg(AveragedInArrears(daily_rounding=DecimalRounding(5, Ties.EVEN)))
    days = overnight_days(terms, *WEEK, CALENDARS)

    # Each day's interest to five places: 0.0001, 0.00010, 0.00041, 0.00010.
    with localcontext() as ctx:
        ctx.prec = 34
        assert overnight_rate(terms, days, RATES) == D("0.00071") * 360 / 7


@pytest.mark.parametrize("name", ["rounding", "daily_rounding"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_rounding_is_a_rate_rounding(kind: type[Overnight], name: str) -> None:
    with pytest.raises(RatesInputError, match=f"{name} is a DecimalRounding or None"):
        kind(**{name: 7})  # type: ignore[arg-type]


# --- a last period's own lockout ----------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_only_the_last_period_reads_the_last_periods_lockout(kind: type[Overnight]) -> None:
    # A payment-delay note's rate cut-off: the second business day before
    # maturity, whose rate every day from it to maturity reads.
    terms = leg(kind(last_lockout=1))
    start, end = date(2026, 1, 5), date(2026, 1, 16)

    earlier = overnight_days(terms, start, end, CALENDARS, last=False)
    last = overnight_days(terms, start, end, CALENDARS, last=True)

    assert earlier[-1].rate_on == date(2026, 1, 15)
    assert [day.rate_on for day in last[-2:]] == [date(2026, 1, 14)] * 2
    assert last[:-1] == earlier[:-1]
    assert last[-1].matures == date(2026, 1, 15)  # a locked day projects the rate it reads
    with pytest.raises(RatesInputError, match="state whether this period is the last"):
        overnight_days(terms, start, end, CALENDARS)


def test_a_last_period_may_lock_out_nothing() -> None:
    terms = leg(CompoundedInArrears(lockout=2, last_lockout=0))
    start, end = date(2026, 1, 5), date(2026, 1, 16)

    assert overnight_days(terms, start, end, CALENDARS, last=True)[-1].rate_on == date(2026, 1, 15)
    earlier = overnight_days(terms, start, end, CALENDARS, last=False)
    assert earlier[-1].rate_on == date(2026, 1, 13)


@pytest.mark.parametrize(
    ("stated", "match"),
    [
        ({"last_lockout": 0}, "states nothing"),
        ({"lockout": 2, "last_lockout": 2}, "states nothing"),
        ({"last_lockout": -1}, "last lockout"),
        ({"lookback": 2, "last_lockout": 1}, "one at a time"),
        ({"calendars": "USGS"}, "calendar"),
        ({"calendars": ("USGS", "USGS")}, "calendar"),
    ],
)
@pytest.mark.parametrize("kind", KINDS)
def test_terms_that_say_nothing_or_two_things_are_refused(
    kind: type[Overnight], stated: dict[str, Any], match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        kind(**stated)


def test_a_leg_places_its_last_period_as_its_last() -> None:
    terms = leg(CompoundedInArrears(last_lockout=2))
    periods = leg_periods(terms, date(2026, 1, 5), Tenor.parse("6M"), CALENDARS)

    assert [len({day.rate_on for day in p.overnight}) - len(p.overnight) for p in periods] == [
        0,
        -2,
    ]


# --- what has accrued ---------------------------------------------------------------------


def _fixings(first: date, count: int) -> dict[tuple[str, date], Decimal]:
    days = (first + timedelta(k) for k in range(count))
    return {("SOFR", day): _rate(day) for day in days if USGS.is_trading_day(day)}


@pytest.mark.parametrize("stated", [c for c in CONVENTIONS if "lockout" not in c], ids=str)
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("rounding", [None, DecimalRounding(7, Ties.UP)])
def test_what_has_accrued_to_a_day_is_what_a_period_ending_that_day_pays(
    kind: type[Overnight], stated: dict[str, Any], rounding: DecimalRounding | None
) -> None:
    floating = leg(own(kind, rounding=rounding, **stated), spread="0.001")
    fixed = FixedLeg(D("1"), D("0.035"), DayCount.ACT_360, floating.schedule)
    start = date(2026, 1, 5)
    swap = SwapTerms("USD", start, Tenor.parse("6M"), fixed, floating)
    fixings = _fixings(date(2025, 12, 15), 120)
    rates = {day: value for (_, day), value in fixings.items()}

    for elapsed in range(3, 90):
        day = start + timedelta(elapsed)
        if not USGS.is_trading_day(day):
            continue
        shorter = overnight_days(floating, start, day, CALENDARS)
        owed = float(overnight_rate(floating, shorter, rates)) + 0.001
        accrued = swap_accrued(swap, day, CALENDARS, fixings)
        assert accrued == pytest.approx((0.035 - owed) * elapsed / 360, abs=1e-17), day


# --- valuing one --------------------------------------------------------------------------


def _curve(anchor: date, rate: float = 0.036) -> DiscountCurve:
    days = [anchor + timedelta(days=30 * k + k * k) for k in range(1, 30)]
    return DiscountCurve(
        "OIS",
        "USD",
        anchor,
        DayCount.ACT_365_FIXED,
        tuple(
            Pillar(d, math.exp(-(rate + 0.0001 * k) * (d - anchor).days / 365.0))
            for k, d in enumerate(days)
        ),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def _day_by_day(
    floating: FloatingLeg,
    days: tuple[OvernightDay, ...],
    curve: DiscountCurve,
    fixings: Mapping[tuple[str, date], Decimal],
) -> float:
    """A period's rate with every projected day read on its own, none telescoped."""

    grown = 0.0
    for day in days:
        if day.rate_on < curve.anchor:
            rate = float(fixings["SOFR", day.rate_on])
        else:
            span = (_next(day.rate_on) - day.rate_on).days
            ratio = curve.discount(day.rate_on) / curve.discount(_next(day.rate_on))
            rate = (ratio - 1.0) * 360 / span
        interest = rate * day.days / 360
        compounds = isinstance(floating.compounding, CompoundedInArrears)
        grown += (1.0 + grown) * interest if compounds else interest
    return grown * 360 / sum(day.days for day in days)


@pytest.mark.parametrize("stated", CONVENTIONS, ids=str)
@pytest.mark.parametrize("kind", KINDS)
def test_a_projected_period_is_its_days_projected_one_by_one(
    kind: type[Overnight], stated: dict[str, Any]
) -> None:
    # Valued on Friday 13 February, in the first of four periods, on a leg whose
    # unadjusted periods start and end on days the index does not publish.
    note = FloaterTerms(
        "USD",
        date(2026, 1, 10),
        Tenor.parse("1Y"),
        leg(own(kind, **stated), convention=UNADJUSTED, spread="0.002"),
        D("1"),
    )
    curve = _curve(date(2026, 2, 13))
    fixings = _fixings(date(2025, 12, 15), 60)

    valued = value_floater(
        note, discount=curve, projection=curve, calendars=CALENDARS, fixings=fixings
    )

    coupons = 0.0
    for period in leg_periods(note.leg, note.start, note.length, CALENDARS):
        rate = _day_by_day(note.leg, period.overnight, curve, fixings)
        coupons += (rate + 0.002) * period.accrual * curve.discount(period.pays)
    assert dict(valued.legs)["coupons"] == pytest.approx(coupons, rel=1e-12)


def _owed(terms: Overnight, as_of: date) -> tuple[float, FloatingLeg]:
    """The value of a note's one coupon owed on ``as_of``, undiscounted, and its leg."""

    floating = replace(leg(terms, step="1M"), schedule=_LATE)
    note = FloaterTerms("USD", date(2026, 1, 5), Tenor.parse("1M"), floating, D("0.0000001"))
    curve = _curve(as_of)
    valued = value_floater(
        note,
        discount=curve,
        projection=curve,
        calendars=CALENDARS,
        fixings=_fixings(date(2025, 12, 15), 90),
    )
    (period,) = leg_periods(floating, note.start, note.length, CALENDARS)
    return dict(valued.legs)["coupons"] / (period.accrual * curve.discount(period.pays)), floating


_LATE = LegSchedule(Tenor.parse("1M"), MODIFIED, ("USGS",), False, 2)


def test_a_known_coupon_is_worth_the_rate_it_will_be_booked_at() -> None:
    # The period ends on Thursday 5 February and pays on Monday the 9th.
    terms = CompoundedInArrears(rounding=DecimalRounding(4, Ties.UP))
    known, floating = _owed(terms, date(2026, 2, 6))
    (period,) = leg_periods(floating, date(2026, 1, 5), Tenor.parse("1M"), CALENDARS)
    booked = overnight_rate(
        floating, period.overnight, {d.rate_on: _rate(d.rate_on) for d in period.overnight}
    )

    assert known == pytest.approx(float(booked), rel=1e-14)
    assert booked.as_tuple().exponent == -4

    # One day still to be published: projected, and not rounded.
    projected, _ = _owed(terms, date(2026, 2, 4))
    unrounded, _ = _owed(CompoundedInArrears(), date(2026, 2, 4))
    assert projected == unrounded
    assert abs(projected - round(projected, 4)) > 1e-6


# --- what a valuation's identity says -----------------------------------------------------


def test_a_holiday_inside_a_period_moves_the_value_and_its_identity() -> None:
    # The two calendars place every period's dates alike, and differ on one day
    # inside the first: Wednesday 11 February.
    floating = leg(CompoundedInArrears())
    fixed = FixedLeg(D("1"), D("0.035"), DayCount.ACT_360, floating.schedule)
    swap = SwapTerms("USD", date(2026, 1, 5), Tenor.parse("6M"), fixed, floating)
    shut = Weekdays(USGS.holidays | {date(2026, 2, 11)})
    curve = _curve(date(2026, 3, 2))
    fixings = {
        ("SOFR", date(2025, 12, 15) + timedelta(k)): _rate(date(2025, 12, 15) + timedelta(k))
        for k in range(120)
    }

    def valued(calendar: Weekdays) -> tuple[float, str, tuple[date, ...]]:
        found = value_swap(
            swap, discount=curve, projection=curve, calendars={"USGS": calendar}, fixings=fixings
        )
        periods = leg_periods(floating, swap.start, swap.length, {"USGS": calendar})
        return found.value, found.valuation_id, tuple(p.end for p in periods)

    plain, closed = valued(USGS), valued(shut)

    assert plain[2] == closed[2]
    assert plain[0] != closed[0]
    assert plain[1] != closed[1]
