"""A schedule that does not run a whole number of its steps (V45-F20, ADR-0113).

Fourteen months of six-month periods leaves two, and they go where the leg says: before the
others, after them, or into the one beside them. Each date and fraction below is worked by hand
on a calendar of weekdays. Until v4.5 any such schedule was refused, and nothing could say more.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from alphalab.common.arithmetic import accounting_context
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.business_days import TenorUnit
from alphalab.rates import (
    CompoundedInArrears,
    DiscountCurve,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    Interpolation,
    LegSchedule,
    Pillar,
    RatesInputError,
    StubPlacement,
    StubRate,
    SwapTerms,
    leg_periods,
    placed_schedule,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    regular_schedule,
    swap_accrued,
    value_swap,
)
from alphalab.rates.terms import states_v45_rates_terms

D = Decimal
MODIFIED, UNADJUSTED = (
    BusinessDayConvention.MODIFIED_FOLLOWING, BusinessDayConvention.UNADJUSTED
)  # fmt: skip
SIX, FOURTEEN = Tenor.parse("6M"), Tenor.parse("14M")
START, END = date(2026, 1, 15), date(2027, 3, 15)


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS = {"NY": Weekdays()}
PLAIN = (Weekdays(),)


@pytest.mark.parametrize(
    ("stub", "dates", "broken", "grid"),
    [
        # 15 March 2026 is a Sunday, so its date is Monday the 16th.
        (
            StubPlacement.SHORT_FIRST,
            [START, date(2026, 3, 16), date(2026, 9, 15), END],
            0,
            [date(2025, 9, 15), date(2026, 3, 16)],
        ),
        (
            StubPlacement.LONG_FIRST,
            [START, date(2026, 9, 15), END],
            0,
            [date(2025, 9, 15), date(2026, 3, 16), date(2026, 9, 15)],
        ),
        (
            StubPlacement.SHORT_LAST,
            [START, date(2026, 7, 15), date(2027, 1, 15), END],
            2,
            [date(2027, 1, 15), date(2027, 7, 15)],
        ),
        (
            StubPlacement.LONG_LAST,
            [START, date(2026, 7, 15), END],
            1,
            [date(2026, 7, 15), date(2027, 1, 15), date(2027, 7, 15)],
        ),
    ],
)
def test_two_months_too_many_go_where_the_leg_says(
    stub: StubPlacement, dates: list[date], broken: int, grid: list[date]
) -> None:
    placed = placed_schedule(START, FOURTEEN, SIX, MODIFIED, PLAIN, end_of_month=False, stub=stub)
    assert list(placed.dates) == dates
    assert (placed.broken, list(placed.grid)) == (broken, grid)
    plain = regular_schedule(START, FOURTEEN, SIX, MODIFIED, PLAIN, end_of_month=False, stub=stub)
    assert plain == placed.dates


def test_a_swap_between_two_stated_dates_is_so_many_days_long() -> None:
    """From Tuesday 20 January 2026 to Saturday 15 March 2031, a year at a time from the end."""

    start, end = date(2026, 1, 20), date(2031, 3, 15)
    length = Tenor((end - start).days, TenorUnit.DAYS)
    dates = regular_schedule(
        start, length, Tenor.parse("1Y"), MODIFIED, PLAIN, end_of_month=False,
        stub=StubPlacement.SHORT_FIRST,
    )  # fmt: skip
    assert dates == (
        start, date(2026, 3, 16), date(2027, 3, 15), date(2028, 3, 15), date(2029, 3, 15),
        date(2030, 3, 15), date(2031, 3, 17),
    )  # fmt: skip


def test_dates_counted_back_from_a_months_end_stay_on_them() -> None:
    """Friday 30 January 2026 is its month's last business day, and so is what is counted back."""

    dates = regular_schedule(
        date(2026, 1, 30), FOURTEEN, SIX, MODIFIED, PLAIN, end_of_month=True,
        stub=StubPlacement.SHORT_FIRST,
    )  # fmt: skip
    assert dates == (
        date(2026, 1, 30), date(2026, 3, 31), date(2026, 9, 30), date(2027, 3, 31)
    )  # fmt: skip


def test_a_leg_shorter_than_its_step_is_one_broken_period() -> None:
    four = Tenor.parse("4M")
    placed = placed_schedule(
        START, four, SIX, MODIFIED, PLAIN, end_of_month=False, stub=StubPlacement.SHORT_LAST
    )
    assert placed.dates == (START, date(2026, 5, 15))
    assert placed.grid == (START, date(2026, 7, 15))
    with pytest.raises(RatesInputError, match="no whole 6M period for a long stub"):
        placed_schedule(
            START, four, SIX, MODIFIED, PLAIN, end_of_month=False, stub=StubPlacement.LONG_FIRST
        )


def _fixed(stub: StubPlacement | None, basis: DayCount = DayCount.ACT_ACT_ICMA) -> FixedLeg:
    return FixedLeg(D(100), D("0.06"), basis, LegSchedule(SIX, MODIFIED, ("NY",), False, stub=stub))


@pytest.mark.parametrize(
    ("stub", "number", "fraction"),
    [
        # 60 days of the 182 from 15 September to 16 March, twice a year.
        (StubPlacement.SHORT_FIRST, 0, 60 / (2 * 182)),
        # Those, and the whole of the period after them.
        (StubPlacement.LONG_FIRST, 0, 60 / (2 * 182) + 0.5),
        # 59 days of the 181 from 15 January to 15 July.
        (StubPlacement.SHORT_LAST, 2, 59 / (2 * 181)),
        (StubPlacement.LONG_LAST, 1, 59 / (2 * 181) + 0.5),
    ],
)
def test_a_government_bond_basis_measures_it_by_the_regular_periods_it_lies_in(
    stub: StubPlacement, number: int, fraction: float
) -> None:
    """ICMA Rule 251: each part over the days of its own regular period, and the parts added."""

    periods = leg_periods(_fixed(stub), START, FOURTEEN, CALENDARS)
    assert periods[number].accrual == pytest.approx(fraction, rel=1e-15)
    assert all(p.accrual == 0.5 for n, p in enumerate(periods) if n != number)
    by_days = leg_periods(_fixed(stub, DayCount.ACT_360), START, FOURTEEN, CALENDARS)
    assert by_days[number].accrual == (periods[number].end - periods[number].start).days / 360


def test_what_a_broken_period_has_accrued_is_measured_the_same_way() -> None:
    """Half way through a long first one, on 16 June: its first 60 days and 92 of the next 183."""

    floating = _floating(StubPlacement.LONG_FIRST, StubRate(rate=D(0)))
    terms = SwapTerms("USD", START, FOURTEEN, _fixed(StubPlacement.LONG_FIRST), floating)
    accrued = swap_accrued(terms, date(2026, 6, 16), CALENDARS, {})
    assert accrued == pytest.approx(100 * 0.06 * (60 / 364 + 92 / 366), rel=1e-14)
    at_the_end = swap_accrued(terms, date(2026, 9, 14), CALENDARS, {})
    assert at_the_end == pytest.approx(100 * 0.06 * (60 / 364 + 182 / 366), rel=1e-14)


def _floating(stub: StubPlacement | None, rate: StubRate | None, **stated: object) -> FloatingLeg:
    leg = FloatingLeg(
        D(100), "EUR-6M", D(0), DayCount.ACT_360, LegSchedule(SIX, MODIFIED, ("NY",), False), 2, "T"
    )
    return replace(
        leg,
        schedule=replace(leg.schedule, stub=stub),
        stub_rate=rate,
        **stated,  # type: ignore[arg-type]
    )


NEAR, FAR = ("EUR-1M", Tenor.parse("1M")), ("EUR-3M", Tenor.parse("3M"))


def test_a_term_leg_reads_a_broken_period_between_two_indices() -> None:
    """60 days, between 32 to 16 February and 90 to 15 April: 28 of the 58 between them."""

    leg = _floating(StubPlacement.SHORT_FIRST, StubRate(between=(NEAR, FAR)))
    first, second, _ = leg_periods(leg, START, FOURTEEN, CALENDARS)
    assert first.fixing == date(2026, 1, 13)
    with accounting_context():
        assert first.reads == (("EUR-1M", 1 - D(28) / 58), ("EUR-3M", D(28) / 58))
    assert second.reads == () and second.grid == ()
    later = date(2026, 2, 2)
    fixings = {("EUR-1M", date(2026, 1, 13)): D("0.02"), ("EUR-3M", date(2026, 1, 13)): D("0.026")}
    rate = 0.02 + 0.006 * 28 / 58
    accrued = swap_accrued(
        SwapTerms("USD", START, FOURTEEN, _fixed(StubPlacement.SHORT_FIRST, DayCount.ACT_360), leg),
        later, CALENDARS, fixings,
    )  # fmt: skip
    assert accrued == pytest.approx(100 * (0.06 - rate) * 18 / 360, rel=1e-14)
    with pytest.raises(RatesInputError, match="is not between EUR-3M's 90 and EUR-6M's 181"):
        far = replace(leg, stub_rate=StubRate(between=(FAR, ("EUR-6M", SIX))))
        leg_periods(far, START, FOURTEEN, CALENDARS)


def test_a_term_leg_may_read_one_index_or_a_rate_the_contract_fixes() -> None:
    one = leg_periods(
        _floating(StubPlacement.SHORT_LAST, StubRate(between=(FAR,))), START, FOURTEEN, CALENDARS
    )
    assert one[2].reads == (("EUR-3M", D(1)),)
    fixed = leg_periods(
        _floating(StubPlacement.SHORT_LAST, StubRate(rate=D("0.031"))), START, FOURTEEN, CALENDARS
    )
    assert fixed[2].stated == D("0.031")


def _curve(anchor: date, *points: tuple[date, float]) -> DiscountCurve:
    return DiscountCurve(
        "USD", "USD", anchor, DayCount.ACT_365_FIXED, tuple(Pillar(d, p) for d, p in points),
        Interpolation.LOG_LINEAR_DISCOUNT,
    )  # fmt: skip


def test_a_swap_with_a_broken_period_is_worth_nothing_at_its_par_rate() -> None:
    curve = _curve(date(2026, 1, 12), (date(2026, 9, 15), 0.975), (END, 0.945))
    longer = (("EUR-6M", SIX), ("EUR-9M", Tenor.parse("9M")))
    for stub in StubPlacement:
        between = StubRate(between=longer if stub.long else (NEAR, FAR))
        terms = SwapTerms("USD", START, FOURTEEN, _fixed(stub), _floating(stub, between))
        given = {"discount": curve, "projection": curve, "calendars": CALENDARS, "fixings": {}}
        par = value_swap(terms, **given).par_rate  # type: ignore[arg-type]
        assert par is not None
        # Projected over its own dates, the floating leg is a loan and its return.
        annuity = value_swap(terms, **given).annuity  # type: ignore[arg-type]
        lent = 100 * (curve.discount(START) - 0.945)
        assert par * (annuity or 0) == pytest.approx(lent, rel=1e-13)
        struck = replace(terms, fixed=replace(terms.fixed, rate=D(repr(par))))
        assert abs(value_swap(struck, **given).value) < 1e-12  # type: ignore[arg-type]


def test_what_leaves_a_broken_period_unsaid_or_places_none_is_refused() -> None:
    broken = _fixed(StubPlacement.SHORT_FIRST)
    floating = _floating(StubPlacement.SHORT_FIRST, StubRate(rate=D(0)))
    with pytest.raises(RatesInputError, match="a stub is refused, not placed"):
        SwapTerms("USD", START, FOURTEEN, _fixed(None), floating)
    with pytest.raises(RatesInputError, match="its stub would place nothing"):
        SwapTerms("USD", START, Tenor.parse("1Y"), broken, floating)
    with pytest.raises(RatesInputError, match="a stub would place nothing"):
        year = Tenor((date(2027, 1, 15) - START).days, TenorUnit.DAYS)
        placed_schedule(
            START, year, SIX, MODIFIED, PLAIN, end_of_month=False, stub=StubPlacement.SHORT_LAST
        )
    with pytest.raises(RatesInputError, match="months or years"):
        SwapTerms("USD", START, Tenor(300, TenorUnit.DAYS), _fixed(None), _floating(None, None))
    with pytest.raises(RatesInputError, match="state its stub_rate"):
        _floating(StubPlacement.SHORT_FIRST, None)
    with pytest.raises(RatesInputError, match="has none"):
        _floating(None, StubRate(rate=D(0)))
    with pytest.raises(RatesInputError, match="reads every day's rate"):
        _floating(StubPlacement.SHORT_FIRST, StubRate(rate=D(0)), reset_lag=0,
                  compounding=CompoundedInArrears())  # fmt: skip
    with pytest.raises(RatesInputError, match="StubPlacement or None"):
        LegSchedule(SIX, MODIFIED, ("NY",), False, stub="first")  # type: ignore[arg-type]
    for between in ((), (NEAR, FAR, ("X", SIX)), (NEAR, NEAR), (("EUR-1M", "1M"),)):
        with pytest.raises(RatesInputError):
            StubRate(between=between)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="one of the two"):
        StubRate(rate=D(0), between=(NEAR,))


def test_an_overnight_leg_reads_the_days_of_a_broken_period_as_any_others() -> None:
    leg = _floating(StubPlacement.SHORT_FIRST, None, reset_lag=0, compounding=CompoundedInArrears())
    first, *_ = leg_periods(leg, START, FOURTEEN, CALENDARS)
    assert sum(day.days for day in first.overnight) == 60
    assert first.overnight[0].accrues == START
    assert first.overnight[-1].matures - timedelta(days=0) == first.end


def test_a_broken_period_is_written_where_it_is_stated() -> None:
    leg = _floating(StubPlacement.LONG_FIRST, StubRate(between=(NEAR, FAR)))
    terms = FloaterTerms("USD", START, FOURTEEN, leg, D(100))
    written = json.loads(json.dumps(rates_terms_to_primitives(terms)))
    assert written["leg"]["schedule"]["stub"] == "LONG_FIRST"
    assert rates_terms_from_primitives(written) == terms
    assert states_v45_rates_terms(terms)
    plain = FloaterTerms("USD", START, Tenor.parse("1Y"), _floating(None, None), D(100))
    assert "stub" not in rates_terms_to_primitives(plain)["leg"]["schedule"]
    assert "stub_rate" not in rates_terms_to_primitives(plain)["leg"]
    assert not states_v45_rates_terms(plain)
