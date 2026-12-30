"""Swaps of two floating legs, of two currencies and of notionals that move (V45-F19, ADR-0113).

What must be true of each is worked out here from discount factors alone. A floating leg read and
discounted on one curve is a loan and its return, whatever its period: so a basis swap without a
spread is worth nothing, and with one, the spread's annuity. A cross-currency swap at the spot
rate is two such loans. And a notional set again each period leaves a swap that is never worth
more than the period it is in.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.rates import (
    CouponPeriod,
    DiscountCurve,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    FxReset,
    Interpolation,
    LegSchedule,
    Pillar,
    PrincipalExchange,
    RatesInputError,
    SwapSide,
    SwapTerms,
    TwoLegSwapTerms,
    Valuation,
    leg_periods,
    period_notional,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    reset_days,
    value_swap,
    value_two_leg_swap,
)
from alphalab.rates.terms import states_v45_rates_terms

D = Decimal
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING
START, YEAR, TWO = date(2026, 1, 15), Tenor.parse("1Y"), Tenor.parse("2Y")
BEFORE = date(2026, 1, 12)  # a Monday, before anything is fixed


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS = {"NY": Weekdays(), "TARGET": Weekdays()}


def _curve(currency: str, rate: float, anchor: date = BEFORE) -> DiscountCurve:
    """A rate that rises by a tenth over each of four years, continuously compounded."""

    points = []
    for n in range(1, 5):
        day = date(anchor.year + n, anchor.month, anchor.day)
        years = (day - anchor).days / 365
        points.append(Pillar(day, math.exp(-rate * (1 + 0.1 * n) * years)))
    return DiscountCurve(
        f"{currency}-{rate}", currency, anchor, DayCount.ACT_365_FIXED, tuple(points),
        Interpolation.LOG_LINEAR_DISCOUNT,
    )  # fmt: skip


USD, EUR = _curve("USD", 0.040), _curve("EUR", 0.022)
CURVES = {"USD": USD, "EUR": EUR}


def _floats(index: str, step: str, notional: str = "100", spread: str = "0") -> FloatingLeg:
    calendar = "TARGET" if index.startswith("EUR") else "NY"
    return FloatingLeg(
        D(notional), index, D(spread), DayCount.ACT_360,
        LegSchedule(Tenor.parse(step), MODIFIED, (calendar,), False), 2, "T",
    )  # fmt: skip


def _swap(
    receives: SwapSide, pays: SwapSide,
    exchange: PrincipalExchange = PrincipalExchange.NONE, **stated: Any,
) -> TwoLegSwapTerms:  # fmt: skip
    return TwoLegSwapTerms("USD", START, TWO, receives, pays, exchange, **stated)


def _value(
    terms: TwoLegSwapTerms, *, spot: str | None = None,
    fixings: Mapping[Any, Decimal] | None = None, curves: Mapping[str, DiscountCurve] = CURVES,
) -> Valuation:  # fmt: skip
    reads = {
        side.leg.index: curves[side.currency]
        for side in (terms.receives, terms.pays)
        if isinstance(side.leg, FloatingLeg)
    }
    return value_two_leg_swap(
        terms, discounts=curves, projections=reads, calendars=CALENDARS, fixings=fixings or {},
        spot=None if spot is None else D(spot),
    )  # fmt: skip


def _pays(leg: FixedLeg | FloatingLeg, curve: DiscountCurve) -> list[tuple[CouponPeriod, float]]:
    return [
        (period, period.accrual * curve.discount(period.pays))
        for period in leg_periods(leg, START, TWO, CALENDARS)
    ]


# --------------------------------------------------------------------------- #
# One currency
# --------------------------------------------------------------------------- #


def test_three_months_against_six_is_worth_its_spread_and_nothing_else() -> None:
    three, six = _floats("USD-3M", "3M"), _floats("USD-6M", "6M")
    flat = _value(_swap(SwapSide("USD", three), SwapSide("USD", six)))
    assert abs(flat.value) < 1e-12
    lent = 100 * (USD.discount(START) - USD.discount(date(2028, 1, 17)))
    assert dict(flat.legs) == pytest.approx({"receives": lent, "pays": lent}, rel=1e-13)
    paid = replace(three, spread=D("0.0012"))
    spread = _value(_swap(SwapSide("USD", paid), SwapSide("USD", six)))
    annuity = 100 * math.fsum(weight for _, weight in _pays(three, USD))
    assert spread.annuity == pytest.approx(annuity, rel=1e-14)
    assert spread.value == pytest.approx(0.0012 * annuity, rel=1e-10)
    # The spread it would take for the swap to be worth nothing is none at all.
    assert spread.par_rate == pytest.approx(0.0, abs=1e-15)


def test_a_fixed_leg_against_a_floating_one_is_the_swap_it_always_was() -> None:
    fixed = FixedLeg(
        D(100), D("0.045"), DayCount.THIRTY_360_US,
        LegSchedule(Tenor.parse("6M"), MODIFIED, ("NY",), False),
    )  # fmt: skip
    floating = _floats("USD-3M", "3M", spread="0.001")
    either = _value(_swap(SwapSide("USD", fixed), SwapSide("USD", floating)))
    plain = value_swap(
        SwapTerms("USD", START, TWO, fixed, floating), discount=USD, projection=USD,
        calendars=CALENDARS, fixings={},
    )  # fmt: skip
    assert either.value == pytest.approx(plain.value, abs=1e-12)
    assert either.par_rate == pytest.approx(plain.par_rate, rel=1e-13)
    assert either.annuity == pytest.approx(plain.annuity, rel=1e-15)


FALLING = tuple(D(n) for n in (100, 100, 75, 75, 50, 50, 25, 25))


def test_a_notional_that_falls_is_paid_on_as_it_falls_and_returned_where_it_is_lent() -> None:
    """Interest on what is left; and with principal, lending it is worth nothing at the curve."""

    fixed = FixedLeg(
        D(100), D("0.045"), DayCount.ACT_360,
        LegSchedule(Tenor.parse("3M"), MODIFIED, ("NY",), False), notionals=FALLING,
    )  # fmt: skip
    floating = replace(_floats("USD-3M", "3M"), notionals=FALLING)
    periods = leg_periods(fixed, START, TWO, CALENDARS)
    assert [period_notional(fixed, p) for p in periods] == list(FALLING)
    swap = SwapTerms("USD", START, TWO, fixed, floating)
    value = value_swap(swap, discount=USD, projection=USD, calendars=CALENDARS, fixings={})
    weights = [float(n) * weight for n, (_, weight) in zip(FALLING, _pays(fixed, USD), strict=True)]
    assert value.annuity == pytest.approx(math.fsum(weights), rel=1e-14)
    floats = math.fsum(
        float(n) * (USD.discount(p.start) - USD.discount(p.end))
        for n, p in zip(FALLING, periods, strict=True)
    )
    assert value.value == pytest.approx(0.045 * math.fsum(weights) - floats, rel=1e-11)
    # Exchanged too, what falls due with each period's interest makes the leg a loan at the curve.
    lends = _swap(SwapSide("USD", floating), SwapSide("USD", floating),
                  PrincipalExchange.INITIAL_AND_FINAL)  # fmt: skip
    assert dict(_value(lends).legs)["receives"] == pytest.approx(0.0, abs=1e-12)
    final = _swap(SwapSide("USD", floating), SwapSide("USD", floating), PrincipalExchange.FINAL)
    lent = 100 * USD.discount(START)
    assert dict(_value(final).legs)["receives"] == pytest.approx(lent, rel=1e-13)


# --------------------------------------------------------------------------- #
# Two currencies
# --------------------------------------------------------------------------- #

BOTH = PrincipalExchange.INITIAL_AND_FINAL
IN_EUR, IN_USD = SwapSide("EUR", _floats("EUR-3M", "3M")), SwapSide(
    "USD", _floats("USD-3M", "3M", notional="110")
)  # fmt: skip


def test_two_floating_loans_at_the_spot_rate_are_worth_nothing() -> None:
    value = _value(_swap(IN_EUR, IN_USD, BOTH), spot="1.10")
    assert abs(value.value) < 1e-11
    # A tenth more dollars for a euro, and the euros coming back are worth a tenth more each.
    moved = _value(_swap(IN_EUR, IN_USD, BOTH), spot="1.20")
    assert abs(moved.value) < 1e-11  # nothing has been lent yet
    after = _value(_swap(IN_EUR, IN_USD, PrincipalExchange.FINAL), spot="1.20")
    assert after.value == pytest.approx(
        100 * 1.20 * EUR.discount(START) - 110 * USD.discount(START), rel=1e-13
    )


def test_each_side_is_discounted_in_its_own_currency_and_brought_across_at_spot() -> None:
    fixed = FixedLeg(
        D(100), D("0.03"), DayCount.THIRTY_360_US,
        LegSchedule(YEAR, MODIFIED, ("TARGET",), False),
    )  # fmt: skip
    value = _value(_swap(SwapSide("EUR", fixed), IN_USD, BOTH), spot="1.10")
    last = date(2028, 1, 17)
    coupons = math.fsum(weight for _, weight in _pays(fixed, EUR))
    euros = 100 * (0.03 * coupons + EUR.discount(last) - EUR.discount(START))
    assert dict(value.legs)["receives"] == pytest.approx(1.10 * euros, rel=1e-12)
    assert dict(value.legs)["pays"] == pytest.approx(0.0, abs=1e-12)
    assert value.annuity == pytest.approx(100 * coupons, rel=1e-14)  # of euros
    fair = replace(fixed, rate=D(repr(value.par_rate)))
    again = _value(_swap(SwapSide("EUR", fair), IN_USD, BOTH), spot="1.10")
    assert abs(again.value) < 1e-10


RESET = FxReset("USD", "EUR/USD", 2, ("NY", "TARGET"), "T")


def test_a_notional_set_again_each_period_is_what_the_other_side_is_worth_then() -> None:
    """After a quarter, with the euro at 1.25 from 1.10: the dollars owed are 125 and not 110."""

    today = date(2026, 4, 17)  # Friday, two days into the second period
    curves = {"USD": _curve("USD", 0.040, today), "EUR": _curve("EUR", 0.022, today)}
    terms = _swap(IN_EUR, IN_USD, BOTH, reset=RESET)
    days = reset_days(terms, IN_USD, leg_periods(IN_USD.leg, START, TWO, CALENDARS), CALENDARS)
    assert days[:3] == (None, date(2026, 4, 13), date(2026, 7, 13))
    assert reset_days(terms, IN_EUR, leg_periods(IN_EUR.leg, START, TWO, CALENDARS),
                      CALENDARS) == (None,) * 8  # fmt: skip
    fixed = date(2026, 4, 13)
    fixings = {
        ("EUR-3M", fixed): D("0.021"), ("USD-3M", fixed): D("0.041"), ("EUR/USD", fixed): D("1.25")
    }  # fmt: skip
    value = _value(terms, spot="1.25", fixings=fixings, curves=curves)
    # Each side is the period it is in: the loan returned at its end, with its interest.
    end = date(2026, 7, 15)
    dollars = 125 * (1 + 0.041 * 91 / 360) * curves["USD"].discount(end)
    assert dict(value.legs)["pays"] == pytest.approx(dollars, rel=1e-12)
    euros = 100 * (1 + 0.021 * 91 / 360) * curves["EUR"].discount(end) * 1.25
    assert dict(value.legs)["receives"] == pytest.approx(euros, rel=1e-12)
    assert abs(value.value) < 0.3
    held = _value(_swap(IN_EUR, IN_USD, BOTH), spot="1.25", fixings=fixings, curves=curves)
    assert held.value == pytest.approx(15, abs=0.3)  # one left alone is worth the move
    # Two days of each side's interest, on what each is on now.
    assert value.accrued == pytest.approx((100 * 1.25 * 0.021 - 125 * 0.041) * 2 / 360, rel=1e-12)


def test_what_a_notional_will_be_set_to_is_the_forward_rate() -> None:
    """Before it begins, a spread on the restated side is on what the euros will be worth."""

    spread = SwapSide("USD", _floats("USD-3M", "3M", notional="110", spread="0.002"))
    terms = _swap(IN_EUR, spread, BOTH, reset=RESET)
    value = _value(terms, spot="1.10")
    expected = 0.0
    for number, (period, weight) in enumerate(_pays(IN_USD.leg, USD)):
        ahead = 1.10 * EUR.discount(period.start) / USD.discount(period.start)
        expected += (110.0 if number == 0 else 100 * ahead) * weight * 0.002
    assert value.value == pytest.approx(-expected, rel=1e-9)


# --------------------------------------------------------------------------- #
# What is refused, and what is written
# --------------------------------------------------------------------------- #


def test_what_is_no_swap_of_two_legs_is_refused() -> None:
    three, six = SwapSide("USD", _floats("USD-3M", "3M")), SwapSide("USD", _floats("USD-6M", "6M"))
    with pytest.raises(RatesInputError, match="is not valued in GBP"):
        replace(_swap(three, six), currency="GBP")
    with pytest.raises(RatesInputError, match="exchange is a PrincipalExchange"):
        _swap(three, six, "none")  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="SwapSide received"):
        _swap(three, six.leg)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="FixedLeg or a FloatingLeg"):
        SwapSide("USD", "3M")  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="is not one of EUR, USD"):
        _swap(IN_EUR, IN_USD, BOTH, reset=replace(RESET, currency="GBP"))
    with pytest.raises(RatesInputError, match="is lent again"):
        _swap(IN_EUR, IN_USD, PrincipalExchange.FINAL, reset=RESET)
    with pytest.raises(RatesInputError, match="neither leg states"):
        falls = replace(IN_EUR, leg=replace(IN_EUR.leg, notionals=FALLING))
        _swap(falls, IN_USD, BOTH, reset=RESET)
    with pytest.raises(RatesInputError, match="FxReset or None"):
        _swap(IN_EUR, IN_USD, BOTH, reset="monthly")
    with pytest.raises(RatesInputError, match="has 8 periods and states 3 notionals"):
        _swap(three, replace(three, leg=replace(three.leg, notionals=(D(100), D(50), D(25)))))
    for notionals in ((D(90), D(50)), (D(100), D(100)), (D(100), D(0))):
        with pytest.raises(RatesInputError):
            replace(three.leg, notionals=notionals)
    with pytest.raises(RatesInputError, match="is on one notional"):
        FloaterTerms("USD", START, TWO, replace(_floats("USD-3M", "3M"), notionals=FALLING), D(100))


def test_a_valuation_is_given_what_it_reads() -> None:
    terms = _swap(IN_EUR, IN_USD, BOTH)
    with pytest.raises(RatesInputError, match="what one EUR is worth"):
        _value(terms)
    with pytest.raises(RatesInputError, match="reads a discount curve for EUR"):
        value_two_leg_swap(terms, discounts={"USD": USD}, projections={}, calendars=CALENDARS,
                           fixings={}, spot=D(1))  # fmt: skip
    with pytest.raises(RatesInputError, match="that side is paid in EUR"):
        value_two_leg_swap(terms, discounts={"USD": USD, "EUR": USD}, projections={},
                           calendars=CALENDARS, fixings={}, spot=D(1))  # fmt: skip
    basis = _swap(
        SwapSide("USD", _floats("USD-3M", "3M")), SwapSide("USD", _floats("USD-6M", "6M"))
    )
    with pytest.raises(RatesInputError, match="would be read by nothing"):
        _value(basis, spot="1")
    with pytest.raises(RatesInputError, match="A valuation is as of one date"):
        later = _curve("EUR", 0.02, date(2026, 1, 13))
        _value(terms, spot="1.1", curves={"USD": USD, "EUR": later})
    ended = {"USD": _curve("USD", 0.04, date(2028, 2, 1))}
    with pytest.raises(RatesInputError, match="nothing left to value"):
        _value(basis, curves=ended)
    assert _value(basis).valuation_id != _value(replace(basis, length=YEAR)).valuation_id
    near, far = (_value(terms, spot=s).valuation_id for s in ("1.10", "1.11"))
    assert near != far


def test_terms_are_written_whole_and_read_back() -> None:
    falls = replace(_floats("USD-3M", "3M"), notionals=FALLING)
    for terms in (
        _swap(IN_EUR, IN_USD, BOTH, reset=RESET),
        _swap(SwapSide("USD", falls), SwapSide("USD", _floats("USD-6M", "6M"))),
        SwapTerms("USD", START, TWO, FixedLeg(D(100), D("0.04"), DayCount.ACT_360, falls.schedule,
                                              FALLING), falls),
    ):  # fmt: skip
        written = json.loads(json.dumps(rates_terms_to_primitives(terms)))
        assert rates_terms_from_primitives(written) == terms
        assert states_v45_rates_terms(terms)
