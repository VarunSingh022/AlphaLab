"""Valuing a CDS, a total return swap, a securities loan and a structured note (v4.4, ADR-0079).

FUT-055's completion criterion asks each class's cash flows and valuation to be
tested against hand calculations or published results. Here, each valuation
against an independent formula:

* a credit default swap's protection leg against the closed form for flat
  hazard and rates, ``(1 - R) lambda/(lambda + r) (1 - exp(-(lambda + r) T))``,
  and its par spread against the credit triangle ``lambda (1 - R)``;
* a total return swap's and a securities loan's against their arithmetic;
* a structured note's closed form against Black-Scholes prices assembled by
  hand -- a capital-protected note is a zero-coupon bond and a call, a
  reverse convertible a bond less a put struck at its barrier -- and its Monte
  Carlo against the closed form.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from alphalab.common.statistics import normal_cdf
from alphalab.conventions.business_days import BusinessDayConvention, Tenor
from alphalab.conventions.daycount import DayCount
from alphalab.rates import (
    CreditDefaultSwapTerms,
    FixedLeg,
    FloatingLeg,
    LegSchedule,
    NoteAutocall,
    NoteCoupon,
    PayoffSegment,
    RatesInputError,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnSwapTerms,
    loan_periods,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    value_credit_default_swap,
    value_securities_loan,
    value_structured_note,
    value_total_return_swap,
)
from alphalab.rates.credit import hazard_curve
from alphalab.rates.curve import DiscountCurve, Interpolation, Pillar

D = Decimal
ANCHOR = date(2026, 1, 2)
RATE = 0.03
YEARS = [date(2026 + k, 1, 2) for k in range(1, 9)]


class Weekdays:
    calendar_id = "USNY"

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"USNY": Weekdays()}


def _t(day: date) -> float:
    return (day - ANCHOR).days / 365.0


def _flat(rate: float = RATE, currency: str = "USD") -> DiscountCurve:
    return DiscountCurve(
        "FLAT",
        currency,
        ANCHOR,
        DayCount.ACT_365_FIXED,
        tuple(Pillar(day, math.exp(-rate * _t(day))) for day in YEARS),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def _schedule(step: str = "3M") -> LegSchedule:
    return LegSchedule(Tenor.parse(step), BusinessDayConvention.UNADJUSTED, ("USNY",), False)


def _cds(
    coupon: str = "0.01", day_count: DayCount = DayCount.ACT_365_FIXED
) -> CreditDefaultSwapTerms:
    return CreditDefaultSwapTerms(
        "USD",
        ANCHOR,
        Tenor.parse("5Y"),
        "XYZ Corp",
        FixedLeg(D("10000000"), D(coupon), day_count, _schedule()),
    )


def _hazard(rate: float, recovery: float = 0.4):  # type: ignore[no-untyped-def]
    return hazard_curve(
        "XYZ", "USD", ANCHOR, DayCount.ACT_365_FIXED, [(day, rate) for day in YEARS], recovery
    )


# --- a credit default swap ------------------------------------------------------


def test_the_protection_leg_is_the_closed_form_for_flat_curves() -> None:
    hazard, recovery = 0.02, 0.4
    valued = value_credit_default_swap(
        _cds(), discount=_flat(), credit=_hazard(hazard, recovery), calendars=CALENDARS
    )
    maturity = _t(date(2031, 1, 2))
    closed = (
        (1 - recovery)
        * hazard
        / (hazard + RATE)
        * (1 - math.exp(-(hazard + RATE) * maturity))
        * 10_000_000
    )

    assert dict(valued.legs)["protection"] == pytest.approx(closed, rel=1e-4)


@pytest.mark.parametrize("hazard", [0.005, 0.02, 0.06])
def test_the_par_spread_is_the_credit_triangle_on_a_matched_basis(hazard: float) -> None:
    valued = value_credit_default_swap(
        _cds(), discount=_flat(), credit=_hazard(hazard), calendars=CALENDARS
    )

    assert valued.par_rate is not None
    # Quarterly coupons and the premium accrued to a default put it a little
    # above the continuous triangle; half a basis point at 2%.
    assert valued.par_rate == pytest.approx(hazard * 0.6, rel=0.01)


def test_a_swap_at_its_par_coupon_is_worth_nothing_and_value_rises_with_the_hazard() -> None:
    first = value_credit_default_swap(
        _cds(), discount=_flat(), credit=_hazard(0.02), calendars=CALENDARS
    )
    assert first.par_rate is not None
    assert first.annuity is not None
    at_par = value_credit_default_swap(
        _cds(repr(first.par_rate)), discount=_flat(), credit=_hazard(0.02), calendars=CALENDARS
    )
    riskier = value_credit_default_swap(
        _cds(), discount=_flat(), credit=_hazard(0.03), calendars=CALENDARS
    )

    assert abs(at_par.value) < 1e-6
    assert riskier.value > first.value > 0.0, "the 1% coupon is below the 1.2% par spread"
    assert dict(first.legs)["premium"] == pytest.approx(0.01 * first.annuity, rel=1e-12)


def test_the_premium_owed_since_the_period_began_is_accrued() -> None:
    later = DiscountCurve(
        "FLAT",
        "USD",
        ANCHOR + timedelta(days=30),
        DayCount.ACT_365_FIXED,
        tuple(Pillar(day, math.exp(-RATE * _t(day))) for day in YEARS),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )
    survival = hazard_curve(
        "XYZ",
        "USD",
        ANCHOR + timedelta(days=30),
        DayCount.ACT_365_FIXED,
        [(day, 0.02) for day in YEARS],
        0.4,
    )
    valued = value_credit_default_swap(_cds(), discount=later, credit=survival, calendars=CALENDARS)

    # 30 days of a 90-day first period (2 Jan to 2 Apr 2026) on 10m at 1%.
    tau = (date(2026, 4, 2) - ANCHOR).days / 365
    assert valued.accrued == pytest.approx(10_000_000 * 0.01 * tau * 30 / 90, rel=1e-12)


def test_curves_that_disagree_are_refused() -> None:
    with pytest.raises(RatesInputError, match="one currency"):
        value_credit_default_swap(
            _cds(), discount=_flat(currency="EUR"), credit=_hazard(0.02), calendars=CALENDARS
        )


# --- a total return swap and a securities loan ---------------------------------------


def test_a_total_return_swap_accrues_its_performance_less_its_funding() -> None:
    terms = TotalReturnSwapTerms(
        "USD",
        ANCHOR,
        Tenor.parse("1Y"),
        "REF",
        D("1000"),
        FloatingLeg(D("100000"), "USD-SOFR", D("0.005"), DayCount.ACT_360, _schedule(), 2, "FED"),
    )
    valued = value_total_return_swap(
        terms,
        as_of=ANCHOR + timedelta(days=30),
        reference_price=D("105"),
        period_start_price=D("100"),
        dividends=D("0.5"),
        funding_rate=D("0.04"),
        calendars=CALENDARS,
    )

    assert dict(valued.legs)["total_return"] == pytest.approx(5_500.0)
    assert dict(valued.legs)["funding"] == pytest.approx(100_000 * 0.04 * 30 / 360)
    assert valued.value == pytest.approx(5_500.0 - 100_000 * 0.04 * 30 / 360)


def _loan(billing: str | None = "1M") -> SecuritiesLoanTerms:
    return SecuritiesLoanTerms(
        "USD",
        "SHARE",
        D("10000"),
        D("1000000"),
        D("0.005"),
        DayCount.ACT_360,
        ANCHOR,
        date(2026, 7, 15),
        None
        if billing is None
        else LegSchedule(Tenor.parse(billing), BusinessDayConvention.FOLLOWING, ("USNY",), False),
        "US treasuries",
    )


def test_a_loans_billing_periods_step_by_month_and_end_at_its_end() -> None:
    periods = loan_periods(_loan(), CALENDARS)

    # Saturday 2 May is billed on Monday the 4th, following; the last bill is
    # the loan's end, 13 days after the last whole month.
    assert [p.end for p in periods] == [
        date(2026, 2, 2),
        date(2026, 3, 2),
        date(2026, 4, 2),
        date(2026, 5, 4),
        date(2026, 6, 2),
        date(2026, 7, 2),
        date(2026, 7, 15),
    ]
    assert [p.end for p in loan_periods(_loan(None), CALENDARS)] == [date(2026, 7, 15)]


def test_a_loan_is_worth_the_fees_still_to_bill_discounted() -> None:
    valued = value_securities_loan(_loan(), discount=_flat(), calendars=CALENDARS)
    expected = math.fsum(
        0.005 * 1_000_000 * (p.end - p.start).days / 360 * math.exp(-RATE * _t(p.end))
        for p in loan_periods(_loan(), CALENDARS)
    )

    assert valued.value == pytest.approx(expected, rel=1e-12)
    assert valued.accrued == 0.0
    assert valued.legs == (("fee", valued.value),)


def test_a_loan_marked_against_the_market_is_worth_its_fee_less_the_markets() -> None:
    periods = loan_periods(_loan(), CALENDARS)
    annuity = math.fsum(
        1_000_000 * (p.end - p.start).days / 360 * math.exp(-RATE * _t(p.end)) for p in periods
    )

    at_its_fee = value_securities_loan(
        _loan(), discount=_flat(), calendars=CALENDARS, market_fee=D("0.005")
    )
    above = value_securities_loan(
        _loan(), discount=_flat(), calendars=CALENDARS, market_fee=D("0.008")
    )

    assert at_its_fee.value == pytest.approx(0.0, abs=1e-9)
    # Lent at 0.5% while the market pays 0.8%: worth 0.3% of the annuity less than nothing.
    assert above.value == pytest.approx(-0.003 * annuity, rel=1e-12)
    assert dict(above.legs)["market_fee"] == pytest.approx(-0.008 * annuity, rel=1e-12)
    assert above.canonical_key != at_its_fee.canonical_key
    with pytest.raises(RatesInputError, match="market_fee"):
        value_securities_loan(_loan(), discount=_flat(), calendars=CALENDARS, market_fee=D("-1"))


def test_a_loan_billed_in_a_calendar_not_supplied_is_refused() -> None:
    with pytest.raises(RatesInputError, match="A securities loan names GBLO, and no calendar"):
        loan_periods(
            replace(
                _loan(),
                billing=LegSchedule(
                    Tenor.parse("1M"), BusinessDayConvention.FOLLOWING, ("GBLO",), False
                ),
            ),
            CALENDARS,
        )


# --- a structured note ---------------------------------------------------------------

SPOT, SIGMA, DIVIDENDS = D("100"), 0.25, 0.01
MATURITY = date(2029, 1, 2)


def _note(
    payoff: tuple[PayoffSegment, ...],
    coupons: tuple[NoteCoupon, ...] = (),
    autocalls: tuple[NoteAutocall, ...] = (),
) -> StructuredNoteTerms:
    return StructuredNoteTerms(
        "USD",
        ANCHOR,
        MATURITY,
        D("1000"),
        "UNDERLYING",
        SPOT,
        coupons,
        autocalls,
        MATURITY,
        payoff,
    )


def _forward_and_d(strike: float, day: date) -> tuple[float, float, float, float]:
    t = _t(day)
    discount = math.exp(-RATE * t)
    forward = float(SPOT) * math.exp(-DIVIDENDS * t) / discount
    d1 = (math.log(forward / strike) + 0.5 * SIGMA * SIGMA * t) / (SIGMA * math.sqrt(t))
    return forward, discount, d1, d1 - SIGMA * math.sqrt(t)


def test_a_capital_protected_note_is_a_bond_and_a_call() -> None:
    participation = D("0.8")
    note = _note(
        (
            PayoffSegment(D(0), D(1), D(1), D(0)),
            PayoffSegment(D(1), None, D(1) - participation, participation),
        )
    )
    valued = value_structured_note(
        note, spot=SPOT, volatility=SIGMA, dividend_yield=DIVIDENDS, discount=_flat(), fixings={}
    )
    forward, discount, d1, d2 = _forward_and_d(100.0, MATURITY)
    call = discount * (forward * normal_cdf(d1) - 100.0 * normal_cdf(d2))

    assert valued.method == "closed_form" and valued.standard_error is None
    assert valued.valuation.value == pytest.approx(
        1000 * discount + 1000 * 0.8 * call / 100.0, rel=1e-12
    )


def test_a_reverse_convertible_is_a_bond_less_a_put_at_its_barrier() -> None:
    barrier = D("0.7")
    coupon = NoteCoupon(date(2027, 1, 4), date(2027, 1, 6), D("0.08"), barrier)
    note = _note(
        (PayoffSegment(D(0), barrier, D(0), D(1)), PayoffSegment(barrier, None, D(1), D(0))),
        coupons=(coupon,),
    )
    valued = value_structured_note(
        note, spot=SPOT, volatility=SIGMA, dividend_yield=DIVIDENDS, discount=_flat(), fixings={}
    )
    forward, discount, d1, d2 = _forward_and_d(70.0, MATURITY)
    # Below the barrier the note pays the performance, above it par.
    redemption = 1000 * discount * ((forward / 100.0) * (1 - normal_cdf(d1)) + normal_cdf(d2))
    _, _, _, coupon_d2 = _forward_and_d(70.0, date(2027, 1, 4))
    paid = 1000 * 0.08 * math.exp(-RATE * _t(date(2027, 1, 6))) * normal_cdf(coupon_d2)

    assert dict(valued.valuation.legs)["redemption"] == pytest.approx(redemption, rel=1e-12)
    assert dict(valued.valuation.legs)["coupons"] == pytest.approx(paid, rel=1e-12)


def test_monte_carlo_agrees_with_the_closed_form_and_an_autocall_redeems_early() -> None:
    payoff = (PayoffSegment(D(0), D("0.7"), D(0), D(1)), PayoffSegment(D("0.7"), None, D(1), D(0)))
    closed = value_structured_note(
        _note(payoff),
        spot=SPOT,
        volatility=SIGMA,
        dividend_yield=DIVIDENDS,
        discount=_flat(),
        fixings={},
    )
    never = NoteAutocall(date(2027, 1, 4), date(2027, 1, 6), D("1000"), D("1"))
    simulated = value_structured_note(
        _note(payoff, autocalls=(never,)),
        spot=SPOT,
        volatility=SIGMA,
        dividend_yield=DIVIDENDS,
        discount=_flat(),
        fixings={},
        paths=4000,
        seed=7,
    )
    always = NoteAutocall(date(2027, 1, 4), date(2027, 1, 6), D("0.0001"), D("1.05"))
    called = value_structured_note(
        _note(payoff, autocalls=(always,)),
        spot=SPOT,
        volatility=SIGMA,
        dividend_yield=DIVIDENDS,
        discount=_flat(),
        fixings={},
        paths=50,
        seed=7,
    )

    assert simulated.method == "monte_carlo" and simulated.standard_error is not None
    assert abs(simulated.valuation.value - closed.valuation.value) <= 3 * simulated.standard_error
    assert called.valuation.value == pytest.approx(
        1050 * math.exp(-RATE * _t(date(2027, 1, 6))), rel=1e-12
    )
    assert called.standard_error == pytest.approx(0.0, abs=1e-9)


def test_a_note_needs_its_method_and_its_past_observations() -> None:
    payoff = (PayoffSegment(D(0), None, D(1), D(0)),)
    with pytest.raises(RatesInputError, match="closed form, from neither"):
        value_structured_note(
            _note(payoff), spot=SPOT, volatility=SIGMA, dividend_yield=DIVIDENDS,
            discount=_flat(), fixings={}, paths=100, seed=1,
        )  # fmt: skip
    unstruck = StructuredNoteTerms(
        "USD", date(2025, 12, 1), MATURITY, D("1000"), "UNDERLYING", None, (), (), MATURITY, payoff
    )
    with pytest.raises(RatesInputError, match="not supplied"):
        value_structured_note(
            unstruck, spot=SPOT, volatility=SIGMA, dividend_yield=DIVIDENDS,
            discount=_flat(), fixings={},
        )  # fmt: skip
    struck = value_structured_note(
        unstruck, spot=SPOT, volatility=SIGMA, dividend_yield=DIVIDENDS,
        discount=_flat(), fixings={date(2025, 12, 1): D("95")},
    )  # fmt: skip
    assert struck.valuation.value == pytest.approx(1000 * math.exp(-RATE * _t(MATURITY)))


# --- terms ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "terms",
    [
        _cds(),
        TotalReturnSwapTerms(
            "USD", ANCHOR, Tenor.parse("1Y"), "REF", D("10"),
            FixedLeg(D("1000"), D("0.04"), DayCount.ACT_360, _schedule()),
        ),
        _loan(),
        _note(
            (PayoffSegment(D(0), D(1), D(0), D(1)), PayoffSegment(D(1), None, D(1), D(0))),
            coupons=(NoteCoupon(date(2027, 1, 4), date(2027, 1, 6), D("0.05"), None),),
            autocalls=(NoteAutocall(date(2027, 6, 4), date(2027, 6, 8), D("1.1"), D("1")),),
        ),
    ],
    ids=["cds", "trs", "loan", "note"],
)  # fmt: skip
def test_each_contracts_terms_round_trip(terms: object) -> None:
    written = rates_terms_to_primitives(terms)  # type: ignore[arg-type]
    assert rates_terms_from_primitives(written) == terms


def test_terms_that_cannot_be_a_contract_are_refused() -> None:
    with pytest.raises(RatesInputError, match="protection is paid for"):
        _cds("-0.01")
    with pytest.raises(RatesInputError, match="every performance from zero"):
        _note((PayoffSegment(D("0.5"), None, D(1), D(0)),))
    with pytest.raises(RatesInputError, match="segments meet"):
        _note(
            (PayoffSegment(D(0), D("0.5"), D(1), D(0)), PayoffSegment(D("0.6"), None, D(1), D(0)))
        )
    with pytest.raises(RatesInputError, match="every higher performance"):
        _note((PayoffSegment(D(0), D("2"), D(1), D(0)),))
    with pytest.raises(RatesInputError, match="a lender is paid"):
        SecuritiesLoanTerms(
            "USD", "S", D(1), D(1), D("-0.01"), DayCount.ACT_360, ANCHOR, MATURITY, None, "c"
        )
