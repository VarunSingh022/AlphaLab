"""Overnight rates compounded in arrears, and payments made late (v4.4, ADR-0080).

By hand, below, on a weekday calendar with Monday 19 January 2026 a holiday:
a period from Wednesday 14 January to Wednesday 21 January has four business
days -- the 14th, 15th and 16th, and the 20th -- weighted 1, 1, 4 (Friday to
Tuesday) and 1 day. At 3.60%, 3.62%, 3.65% and 3.61% ACT/360 it compounds to
``(1.0001 * 1.000100555... * 1.000405555... * 1.000100277... - 1) * 360 / 7``.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest

from alphalab.conventions.business_days import BusinessDayConvention, Tenor
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    capture,
    from_primitives,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import serialize
from alphalab.rates import (
    CompoundedInArrears,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    LegSchedule,
    OvernightDay,
    RatesInputError,
    SwapTerms,
    TotalReturnSwapTerms,
    leg_periods,
    overnight_days,
    overnight_rate,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    swap_accrued,
    value_floater,
    value_swap,
)
from alphalab.rates.curve import DiscountCurve, Interpolation, Pillar
from alphalab.rates.quotes import BondQuote
from alphalab.rates.terms import states_v44_terms

D = Decimal
HOLIDAY = date(2026, 1, 19)
ANCHOR = date(2026, 1, 2)


class Weekdays:
    calendar_id = "USGS"

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day != HOLIDAY


CALENDARS = {"USGS": Weekdays()}
FOLLOWING = BusinessDayConvention.MODIFIED_FOLLOWING


def _schedule(step: str = "1M", lag: int = 0) -> LegSchedule:
    return LegSchedule(Tenor.parse(step), FOLLOWING, ("USGS",), False, lag)


def _sofr(
    compounding: CompoundedInArrears | None = None, *, step: str = "1M", lag: int = 0
) -> FloatingLeg:
    return FloatingLeg(
        D("1"),
        "USD-SOFR",
        D("0"),
        DayCount.ACT_360,
        _schedule(step, lag),
        0,
        "FRBNY",
        CompoundedInArrears() if compounding is None else compounding,
    )


WEEK = (date(2026, 1, 14), date(2026, 1, 21))
RATES = {
    date(2026, 1, 14): D("0.0360"),
    date(2026, 1, 15): D("0.0362"),
    date(2026, 1, 16): D("0.0365"),
    date(2026, 1, 20): D("0.0361"),
}


# --- the terms ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lookback", "shift", "lockout", "match"),
    [
        (-1, False, 0, "lookback"),
        (True, False, 0, "lookback"),
        (0, False, -2, "lockout"),
        (0, True, 0, "shift nothing"),
        (2, False, 2, "one at a time"),
        (2, 1, 0, "True or False"),
    ],
)
def test_a_malformed_convention_is_refused(
    lookback: object, shift: object, lockout: object, match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        CompoundedInArrears(lookback, shift, lockout)  # type: ignore[arg-type]


def test_a_compounded_leg_states_no_reset_lag_an_overnight_basis_and_business_days() -> None:
    leg = _sofr()
    with pytest.raises(RatesInputError, match="no reset lag"):
        replace(leg, reset_lag=2)
    with pytest.raises(RatesInputError, match="ACT/360 or ACT/365"):
        replace(leg, day_count=DayCount.THIRTY_360_US)
    with pytest.raises(RatesInputError, match="UNADJUSTED"):
        replace(
            leg,
            schedule=LegSchedule(
                Tenor.parse("1M"), BusinessDayConvention.UNADJUSTED, ("USGS",), False
            ),
        )
    with pytest.raises(RatesInputError, match="payment lag"):
        _schedule(lag=-1)


# --- the days a period compounds ------------------------------------------------------


def test_each_business_day_reads_its_own_rate_weighted_to_the_next() -> None:
    days = overnight_days(_sofr(), *WEEK, CALENDARS)

    assert days == (
        OvernightDay(date(2026, 1, 14), date(2026, 1, 14), 1, date(2026, 1, 15)),
        OvernightDay(date(2026, 1, 15), date(2026, 1, 15), 1, date(2026, 1, 16)),
        # Friday to Tuesday, over the holiday.
        OvernightDay(date(2026, 1, 16), date(2026, 1, 16), 4, date(2026, 1, 20)),
        OvernightDay(date(2026, 1, 20), date(2026, 1, 20), 1, date(2026, 1, 21)),
    )


def test_a_lookback_reads_the_rate_two_business_days_before() -> None:
    days = overnight_days(_sofr(CompoundedInArrears(lookback=2)), *WEEK, CALENDARS)

    assert [day.rate_on for day in days] == [
        date(2026, 1, 12),
        date(2026, 1, 13),
        date(2026, 1, 14),
        date(2026, 1, 15),  # two business days before the 20th, over the holiday
    ]
    assert [day.days for day in days] == [1, 1, 4, 1]  # the accrual period's weights


def test_an_observation_shift_weighs_the_shifted_period() -> None:
    days = overnight_days(
        _sofr(CompoundedInArrears(lookback=2, observation_shift=True)), *WEEK, CALENDARS
    )

    # The observation period runs from the 12th to the 16th: Monday to Friday.
    assert [(day.rate_on, day.days) for day in days] == [
        (date(2026, 1, 12), 1),
        (date(2026, 1, 13), 1),
        (date(2026, 1, 14), 1),
        (date(2026, 1, 15), 1),
    ]
    assert sum(day.days for day in days) == 4


def test_a_lockout_holds_the_last_days_at_the_rate_before_them() -> None:
    days = overnight_days(_sofr(CompoundedInArrears(lockout=2)), *WEEK, CALENDARS)

    assert [day.rate_on for day in days] == [
        date(2026, 1, 14),
        date(2026, 1, 15),
        date(2026, 1, 15),
        date(2026, 1, 15),
    ]
    with pytest.raises(RatesInputError, match="leaves no day"):
        overnight_days(_sofr(CompoundedInArrears(lockout=4)), *WEEK, CALENDARS)


def test_a_period_between_non_business_days_is_refused() -> None:
    with pytest.raises(RatesInputError, match="not one of USGS"):
        overnight_days(_sofr(), HOLIDAY, date(2026, 1, 21), CALENDARS)


# --- the compounded rate -----------------------------------------------------------------


def test_the_compounded_rate_is_the_hand_calculation_to_the_last_digit() -> None:
    days = overnight_days(_sofr(), *WEEK, CALENDARS)

    with localcontext() as ctx:
        ctx.prec = 34
        growth = (
            (1 + D("0.0360") * 1 / 360)
            * (1 + D("0.0362") * 1 / 360)
            * (1 + D("0.0365") * 4 / 360)
            * (1 + D("0.0361") * 1 / 360)
        )
        by_hand = (growth - 1) * 360 / 7

    rate = overnight_rate(_sofr(), days, RATES)

    assert abs(rate - by_hand) < D("1e-30")
    # Just above the days' weighted average, 25.43 / 7 = 3.6329%: interest
    # earns interest.
    assert D("0.036328") < rate < D("0.036340")
    with pytest.raises(RatesInputError, match="2026-01-20"):
        overnight_rate(
            _sofr(), days, {k: v for k, v in RATES.items() if k != HOLIDAY + timedelta(1)}
        )


# --- valuing it ----------------------------------------------------------------------------

YEARS = [date(2026 + k, 1, 2) for k in range(1, 6)]


def _curve(rate: float) -> DiscountCurve:
    return DiscountCurve(
        "OIS",
        "USD",
        ANCHOR,
        DayCount.ACT_365_FIXED,
        tuple(Pillar(day, math.exp(-rate * (day - ANCHOR).days / 365.0)) for day in YEARS),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def _ois(lag: int = 0, *, term: bool = False) -> SwapTerms:
    floating = _sofr(step="3M", lag=lag)
    if term:
        floating = replace(floating, compounding=None)
    return SwapTerms(
        "USD",
        date(2026, 1, 5),
        Tenor.parse("1Y"),
        FixedLeg(D("1"), D("0.035"), DayCount.ACT_360, _schedule("3M", lag)),
        floating,
    )


def test_projected_days_telescope_to_the_period_forward() -> None:
    # With no lookback and no day yet published, each period's projected rate
    # is P(start) / P(end) - 1 over its year fraction: a term floater's forward.
    curve = _curve(0.035)
    compounded = value_swap(
        _ois(), discount=curve, projection=curve, calendars=CALENDARS, fixings={}
    )
    term = value_swap(
        _ois(term=True), discount=curve, projection=curve, calendars=CALENDARS, fixings={}
    )

    assert compounded.value == pytest.approx(term.value, abs=1e-12)
    assert compounded.par_rate == pytest.approx(term.par_rate, rel=1e-11)
    assert compounded.canonical_key != term.canonical_key


def test_a_payment_lag_discounts_each_coupon_from_the_day_it_pays() -> None:
    curve = _curve(0.035)
    lagged = value_swap(_ois(2), discount=curve, projection=curve, calendars=CALENDARS, fixings={})
    periods = leg_periods(_ois(2).fixed, date(2026, 1, 5), Tenor.parse("1Y"), CALENDARS)

    assert [p.pays - p.end for p in periods] == [timedelta(days=2)] * 4
    by_hand = 0.035 * math.fsum(p.accrual * curve.discount(p.pays) for p in periods)
    assert dict(lagged.legs)["fixed"] == pytest.approx(by_hand, rel=1e-14)
    assert "|2026-04-08" in lagged.canonical_key  # a period paid late says so


def test_a_running_period_compounds_what_was_published_and_projects_the_rest() -> None:
    curve = _curve(0.035)
    terms = _ois()
    as_of = ANCHOR + timedelta(days=12)  # Wednesday 14 January
    later = replace(curve, anchor=as_of)
    first = leg_periods(terms.floating, terms.start, terms.length, CALENDARS)[0]
    published = {
        ("USD-SOFR", day): D("0.0350")
        for day in (date(2026, 1, 5) + timedelta(k) for k in range(9))
    }

    valued = value_swap(
        terms, discount=later, projection=later, calendars=CALENDARS, fixings=published
    )

    # By hand: the days from the 5th to the 13th at 3.50%, then P(14th) / P(end).
    known = 1.0
    for day in overnight_days(terms.floating, first.start, first.end, CALENDARS):
        if day.rate_on < as_of:
            known *= 1.0 + 0.035 * day.days / 360
    growth = known * later.discount(as_of) / later.discount(first.end)
    rate = (growth - 1.0) * 360 / (first.end - first.start).days
    coupon = rate * first.accrual * later.discount(first.pays)
    rest = [
        (later.discount(p.start) / later.discount(p.end) - 1.0) * later.discount(p.pays)
        for p in leg_periods(terms.floating, terms.start, terms.length, CALENDARS)[1:]
    ]
    assert dict(valued.legs)["floating"] == pytest.approx(coupon + math.fsum(rest), rel=1e-11)
    with pytest.raises(RatesInputError, match="not supplied"):
        value_swap(terms, discount=later, projection=later, calendars=CALENDARS, fixings={})


def test_a_running_period_accrues_what_it_has_compounded() -> None:
    terms = _ois()
    day = date(2026, 1, 14)
    published = {
        ("USD-SOFR", d): D("0.0360") for d in (date(2026, 1, 5) + timedelta(k) for k in range(9))
    }

    accrued = swap_accrued(terms, day, CALENDARS, published)

    growth = 1.0
    for item in overnight_days(terms.floating, date(2026, 1, 5), date(2026, 4, 6), CALENDARS):
        if item.accrues < day:
            growth *= 1.0 + 0.036 * min(item.days, (day - item.accrues).days) / 360
    floating = growth - 1.0  # nine days compounded, on a notional of one
    fixed = 0.035 * 9 / 360
    assert accrued == pytest.approx(fixed - floating, rel=1e-12)


def test_a_floater_paid_late_is_redeemed_on_its_payment_day() -> None:
    curve = _curve(0.035)
    note = FloaterTerms("USD", date(2026, 1, 5), Tenor.parse("1Y"), _sofr(step="3M", lag=2), D("1"))

    valued = value_floater(note, discount=curve, projection=curve, calendars=CALENDARS, fixings={})

    last = leg_periods(note.leg, note.start, note.length, CALENDARS)[-1]
    assert dict(valued.legs)["redemption"] == pytest.approx(curve.discount(last.pays), rel=1e-15)


# --- written and read back ------------------------------------------------------------------


def test_a_compounded_leg_is_written_without_a_reset_lag_and_read_back() -> None:
    terms = _ois(2)
    written = rates_terms_to_primitives(terms)

    assert "reset_lag" not in written["floating"]
    assert written["floating"]["compounding"] == {
        "lookback": 0,
        "observation_shift": False,
        "lockout": 0,
    }
    assert written["fixed"]["schedule"]["payment_lag"] == 2
    assert rates_terms_from_primitives(written) == terms
    both = {**written, "floating": {**written["floating"], "reset_lag": 0}}
    with pytest.raises(RatesInputError, match="states both"):
        rates_terms_from_primitives(both)


def test_terms_of_v43_are_written_and_read_as_v43_wrote_them() -> None:
    plain = _ois(term=True)
    plain = replace(plain, floating=replace(plain.floating, schedule=_schedule("3M")))
    written = rates_terms_to_primitives(plain)

    assert "payment_lag" not in written["fixed"]["schedule"]
    assert "compounding" not in written["floating"]
    assert written["floating"]["reset_lag"] == 0
    assert rates_terms_from_primitives(written) == plain
    assert not states_v44_terms(plain)
    assert states_v44_terms(_ois()) and states_v44_terms(_ois(2))


def test_a_contract_that_pays_on_its_periods_ends_refuses_a_payment_lag() -> None:
    with pytest.raises(RatesInputError, match="payment lag"):
        TotalReturnSwapTerms(
            "USD", date(2026, 1, 5), Tenor.parse("1Y"), "REF", D("1"), _sofr(step="3M", lag=2)
        )


# --- the registry that holds them --------------------------------------------------------------


def _registry(terms: SwapTerms) -> InstrumentRegistry:
    return register_instruments(
        InstrumentRegistry(),
        (
            InstrumentRecord(
                "USD-OIS-1Y",
                AssetType.SWAP,
                "XOTC",
                "USD",
                economics=InstrumentEconomics(
                    D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
                ),
                terms=terms,
            ),
        ),
    )


def test_a_registry_is_written_at_version_5_only_when_its_terms_need_it() -> None:
    plain = _ois(term=True)
    plain = replace(plain, floating=replace(plain.floating, schedule=_schedule("3M")))

    assert capture(_registry(plain)).schema_version == 4
    late = capture(_registry(_ois(2)))
    assert late.schema_version == INSTRUMENT_SNAPSHOT_SCHEMA - 1 == 5
    payload = json.loads(serialize(late))
    assert from_primitives(payload) == late
    with pytest.raises(StateDecodeError, match="written at version 5"):
        from_primitives({**payload, "schema_version": 4})
    with pytest.raises(StateDecodeError, match="written at version 4"):
        from_primitives({**json.loads(serialize(capture(_registry(plain)))), "schema_version": 5})


# --- a bond quote's payment dates ---------------------------------------------------------------


def test_a_bond_quote_discounts_a_weekend_coupon_from_the_day_it_is_paid() -> None:
    # Semi-annual to Friday 15 May 2026: November's coupon falls on Saturday the
    # 15th, paid on Monday the 17th; its amount is the unadjusted period's.
    plain = BondQuote(date(2025, 8, 1), date(2026, 5, 15), 0.04, 2, DayCount.ACT_ACT_ICMA, 100.5)
    paid = BondQuote(
        date(2025, 8, 1),
        date(2026, 5, 15),
        0.04,
        2,
        DayCount.ACT_ACT_ICMA,
        100.5,
        BusinessDayConvention.FOLLOWING,
        (Weekdays(),),
    )

    assert [day for day, _ in plain.flows] == [date(2025, 11, 15), date(2026, 5, 15)]
    assert [day for day, _ in paid.flows] == [date(2025, 11, 17), date(2026, 5, 15)]
    assert [amount for _, amount in paid.flows] == [amount for _, amount in plain.flows]
    assert plain.canonical() == "bond|2025-08-01|2026-05-15|0.04|2|ACT_ACT_ICMA|100.5"
    assert paid.canonical().endswith("|paid=FOLLOWING:2025-11-17,2026-05-15")


def test_a_bond_payment_convention_and_its_calendars_come_together() -> None:
    with pytest.raises(RatesInputError, match="none is assumed open"):
        BondQuote(
            date(2025, 8, 1),
            date(2026, 5, 15),
            0.04,
            2,
            DayCount.ACT_ACT_ICMA,
            100.5,
            BusinessDayConvention.FOLLOWING,
        )
    with pytest.raises(RatesInputError, match="would move nothing"):
        BondQuote(
            date(2025, 8, 1),
            date(2026, 5, 15),
            0.04,
            2,
            DayCount.ACT_ACT_ICMA,
            100.5,
            None,
            (Weekdays(),),
        )


def test_a_compounded_floater_accrues_what_it_has_compounded_to_the_day() -> None:
    # Not its projected whole period's rate times the elapsed fraction: the
    # rates published before the day, compounded, plus the spread (ADR-0080).
    note = FloaterTerms(
        "USD",
        date(2026, 1, 5),
        Tenor.parse("1Y"),
        replace(_sofr(step="3M"), spread=D("0.004")),
        D("1"),
    )
    as_of = date(2026, 1, 14)
    later = replace(_curve(0.05), anchor=as_of)
    published = {("USD-SOFR", date(2026, 1, 5) + timedelta(k)): D("0.0360") for k in range(9)}

    valued = value_floater(
        note, discount=later, projection=later, calendars=CALENDARS, fixings=published
    )

    growth = 1.0
    for item in overnight_days(note.leg, date(2026, 1, 5), date(2026, 4, 6), CALENDARS):
        if item.accrues < as_of:
            growth *= 1.0 + 0.036 * min(item.days, (as_of - item.accrues).days) / 360
    compounded_to_date = (growth - 1.0) * 360 / 9
    by_hand = (compounded_to_date + 0.004) * 9 / 360
    assert valued.accrued == pytest.approx(by_hand, rel=1e-12)
