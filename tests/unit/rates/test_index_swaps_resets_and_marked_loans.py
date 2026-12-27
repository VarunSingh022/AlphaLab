"""Valuing a credit index, a resetting total return swap and a loan marked daily (v4.4, ADR-0083).

Each against something computed another way:

* an index on one curve against the single-name swap it is a portfolio of, and
  its intrinsic value against the sum of its constituents' own swaps, each
  constituent's default against the swap revalued without it;
* a swap reset to its reference and funded at the curve it is discounted on
  against nothing, its value by arbitrage; one never reset against the
  difference its fixed notional leaves; a dividend yield against the geometric
  sum its daily dividends are;
* a loan marked daily whose security's forward is flat against the same loan
  on that stated value, and its marks against a calendar written out.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest

from alphalab.common.arithmetic import accounting_context
from alphalab.conventions.business_days import BusinessDayConvention, Tenor
from alphalab.conventions.daycount import DayCount
from alphalab.rates import (
    CompoundedInArrears,
    CreditCurve,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FixedLeg,
    FloatingLeg,
    IndexConstituent,
    LegSchedule,
    LoanMark,
    LoanRevaluation,
    RatesInputError,
    SecuritiesLoanTerms,
    TotalReturnReset,
    TotalReturnSwapTerms,
    jump_to_default,
    leg_periods,
    loan_marks,
    loan_periods,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    total_return_swap_present_value,
    value_credit_default_swap,
    value_credit_index,
    value_securities_loan,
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

    def __init__(self, *shut: date) -> None:
        self.shut = shut

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.shut


CALENDARS = {"USNY": Weekdays()}


def _t(day: date) -> float:
    return (day - ANCHOR).days / 365.0


def _flat(rate: float = RATE, anchor: date = ANCHOR, currency: str = "USD") -> DiscountCurve:
    return DiscountCurve(
        "FLAT",
        currency,
        anchor,
        DayCount.ACT_365_FIXED,
        tuple(Pillar(day, math.exp(-rate * (day - anchor).days / 365.0)) for day in YEARS),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def _schedule(step: str = "3M") -> LegSchedule:
    return LegSchedule(Tenor.parse(step), BusinessDayConvention.UNADJUSTED, ("USNY",), False)


def _hazard(rate: float, recovery: float = 0.4, anchor: date = ANCHOR) -> CreditCurve:
    return hazard_curve(
        "XYZ", "USD", anchor, DayCount.ACT_365_FIXED, [(day, rate) for day in YEARS], recovery
    )


# --- a credit index ------------------------------------------------------------------

NOTIONAL = D("10000000")
PREMIUM = FixedLeg(NOTIONAL, D("0.01"), DayCount.ACT_365_FIXED, _schedule())
WEIGHTS = {"A Corp": D("0.4"), "B Corp": D("0.35"), "C Corp": D("0.25")}
CURVES = {"A Corp": _hazard(0.01), "B Corp": _hazard(0.03, 0.25), "C Corp": _hazard(0.08, 0.1)}


def _index(**weights: Decimal) -> CreditIndexTerms:
    stated = weights or WEIGHTS
    return CreditIndexTerms(
        "USD",
        ANCHOR,
        Tenor.parse("5Y"),
        "CDX.TEST",
        tuple(IndexConstituent(name, weight) for name, weight in stated.items()),
        PREMIUM,
    )


def _single(name: str, notional: Decimal = NOTIONAL) -> CreditDefaultSwapTerms:
    return CreditDefaultSwapTerms(
        "USD", ANCHOR, Tenor.parse("5Y"), name, replace(PREMIUM, notional=notional)
    )


def test_an_index_on_its_own_curve_is_worth_a_swap_on_that_curve() -> None:
    index = value_credit_index(
        _index(), discount=_flat(), credit=_hazard(0.02), calendars=CALENDARS
    )
    single = value_credit_default_swap(
        _single("Any"), discount=_flat(), credit=_hazard(0.02), calendars=CALENDARS
    )

    assert index.value == pytest.approx(single.value, rel=1e-12)
    assert index.par_rate == pytest.approx(single.par_rate, rel=1e-12)
    assert index.annuity == pytest.approx(single.annuity, rel=1e-12)


def test_an_indexs_intrinsic_value_is_its_constituents_own_at_their_weights() -> None:
    index = value_credit_index(_index(), discount=_flat(), credit=CURVES, calendars=CALENDARS)
    singles = {
        name: value_credit_default_swap(
            _single(name, NOTIONAL * weight),
            discount=_flat(),
            credit=CURVES[name],
            calendars=CALENDARS,
        )
        for name, weight in WEIGHTS.items()
    }

    assert index.value == pytest.approx(math.fsum(s.value for s in singles.values()), rel=1e-12)
    for leg in ("protection", "premium"):
        assert dict(index.legs)[leg] == pytest.approx(
            math.fsum(dict(s.legs)[leg] for s in singles.values()), rel=1e-12
        )
    # Its par spread is theirs, weighted by their risky annuities.
    annuities = {name: s.annuity or 0.0 for name, s in singles.items()}
    weighed = math.fsum((s.par_rate or 0.0) * annuities[name] for name, s in singles.items())
    assert index.par_rate == pytest.approx(weighed / math.fsum(annuities.values()), rel=1e-12)


def test_a_constituent_that_has_defaulted_has_no_part_in_what_is_left() -> None:
    left = value_credit_index(
        _index(), discount=_flat(), credit=CURVES, calendars=CALENDARS, defaulted=("B Corp",)
    )
    without = value_credit_index(
        _index(**{"A Corp": D("0.4"), "C Corp": D("0.25")}),
        discount=_flat(),
        credit=CURVES,
        calendars=CALENDARS,
    )

    assert left.value == pytest.approx(without.value, rel=1e-12)
    assert left.annuity == pytest.approx(without.annuity, rel=1e-12)
    # Two problems, though they come to one value.
    assert left.valuation_id != without.valuation_id


def test_each_constituents_default_is_the_index_revalued_without_it() -> None:
    # A month into its third quarter, so a default owes premium accrued on it.
    as_of = date(2026, 8, 4)
    curves = {
        name: _hazard(rate, recovery, as_of)
        for name, (rate, recovery) in {
            "A Corp": (0.01, 0.4),
            "B Corp": (0.03, 0.25),
            "C Corp": (0.08, 0.1),
        }.items()
    }
    discount = _flat(anchor=as_of)
    before = value_credit_index(_index(), discount=discount, credit=curves, calendars=CALENDARS)
    jumps = jump_to_default(_index(), discount=discount, credit=curves, calendars=CALENDARS)
    accrued = float(PREMIUM.rate) * (as_of - date(2026, 7, 2)).days / 365

    assert list(jumps) == list(WEIGHTS)
    for name, weight in WEIGHTS.items():
        after = value_credit_index(
            _index(), discount=discount, credit=curves, calendars=CALENDARS, defaulted=(name,)
        )
        paid = float(NOTIONAL * weight) * ((1 - curves[name].recovery) - accrued)
        assert jumps[name] == pytest.approx(after.value + paid - before.value, rel=1e-9)
    single = jump_to_default(
        _single("A Corp"), discount=discount, credit=curves["A Corp"], calendars=CALENDARS
    )
    assert single["A Corp"] * float(WEIGHTS["A Corp"]) == pytest.approx(jumps["A Corp"], rel=1e-12)


def test_an_index_is_refused_what_cannot_be_one_or_be_valued() -> None:
    with pytest.raises(RatesInputError, match="names a constituent twice"):
        replace(_index(), constituents=(IndexConstituent("A", D("0.5")),) * 2)
    with pytest.raises(RatesInputError, match=r"weights sum to 1\.01"):
        _index(A=D("0.5"), B=D("0.51"))
    with pytest.raises(RatesInputError, match="states its constituents"):
        replace(_index(), constituents=())
    with pytest.raises(RatesInputError, match="weight"):
        IndexConstituent("A", D(0))
    valued = {"discount": _flat(), "calendars": CALENDARS}
    with pytest.raises(RatesInputError, match="C Corp has none"):
        value_credit_index(
            _index(),
            credit={k: v for k, v in CURVES.items() if k != "C Corp"},
            **valued,  # type: ignore[arg-type]
        )
    with pytest.raises(RatesInputError, match="no constituent D Corp"):
        value_credit_index(_index(), credit=CURVES, defaulted=("D Corp",), **valued)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="nothing remains"):
        value_credit_index(_index(), credit=CURVES, defaulted=tuple(WEIGHTS), **valued)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="not one name"):
        value_credit_index(_index(), credit=CURVES, defaulted="A Corp", **valued)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="one CreditCurve"):
        jump_to_default(_single("A Corp"), credit=CURVES, **valued)  # type: ignore[arg-type]


# --- a total return swap to its end ------------------------------------------------------

UNITS, PRICE = D("1000"), D("100")
FLOATING = FloatingLeg(
    UNITS * PRICE, "USD-SOFR", D("0"), DayCount.ACT_365_FIXED, _schedule(), 2, "FED"
)


def _trs(
    reset: TotalReturnReset = TotalReturnReset.NONE,
    funding: FixedLeg | FloatingLeg = FLOATING,
    start: date = ANCHOR,
) -> TotalReturnSwapTerms:
    return TotalReturnSwapTerms("USD", start, Tenor.parse("1Y"), "REF", UNITS, funding, reset)


FIXED_ON_ANCHOR = {("USD-SOFR", date(2025, 12, 31)): D("0.0301")}


@pytest.mark.parametrize("reset", [TotalReturnReset.FUNDING, TotalReturnReset.UNITS])
def test_a_swap_reset_to_its_reference_is_worth_nothing_by_arbitrage(
    reset: TotalReturnReset,
) -> None:
    # It starts next month, so nothing has been fixed; the reference pays no dividend, and both
    # sides grow at the one curve.
    start = date(2026, 2, 2)
    terms = _trs(reset, start=start)
    spot = PRICE
    valued = total_return_swap_present_value(
        terms,
        spot=spot,
        period_start_price=None,
        dividends=D(0),
        dividend_yield=0.0,
        discount=_flat(),
        projection=_flat(),
        calendars=CALENDARS,
        fixings={},
    )
    # What is left is the first period's, on units and a notional stated apart: a notional short
    # of the units' forward value by its growth to the start.
    first = leg_periods(FLOATING, start, Tenor.parse("1Y"), CALENDARS)[0]
    forward = float(PRICE) * math.exp(RATE * _t(start))
    left = (float(UNITS) * forward - float(FLOATING.notional)) * (
        math.exp(-RATE * _t(first.start)) - math.exp(-RATE * _t(first.end))
    )

    assert valued.value == pytest.approx(left, rel=1e-9)
    assert valued.accrued == 0.0


def test_a_day_its_funding_does_not_compound_on_is_in_a_swaps_identity() -> None:
    # The market shuts on Wednesday 11 February, inside a period: no period of the swap moves,
    # what its funding compounds to does.
    schedule = replace(_schedule(), convention=BusinessDayConvention.MODIFIED_FOLLOWING)
    funding = replace(
        FLOATING, schedule=schedule, reset_lag=0, compounding=CompoundedInArrears(lookback=2)
    )
    terms = _trs(funding=funding, start=date(2026, 2, 2))
    shut = {"USNY": Weekdays(date(2026, 2, 11))}
    one, other = (
        total_return_swap_present_value(
            terms,
            spot=PRICE,
            period_start_price=None,
            dividends=D(0),
            dividend_yield=0.0,
            discount=_flat(),
            projection=_flat(),
            calendars=calendars,
            fixings={},
        )
        for calendars in (CALENDARS, shut)
    )
    placed = [
        [(p.start, p.end, p.accrual) for p in leg_periods(funding, terms.start, terms.length, on)]
        for on in (CALENDARS, shut)
    ]

    assert placed[0] == placed[1]
    assert one.value != other.value
    assert one.canonical_key != other.canonical_key


def test_a_swap_never_reset_keeps_what_its_reference_outgrows() -> None:
    start = date(2026, 2, 2)
    valued = total_return_swap_present_value(
        _trs(start=start),
        spot=PRICE,
        period_start_price=None,
        dividends=D(0),
        dividend_yield=0.0,
        discount=_flat(),
        projection=_flat(),
        calendars=CALENDARS,
        fixings={},
    )
    periods = leg_periods(FLOATING, start, Tenor.parse("1Y"), CALENDARS)
    expected = math.fsum(
        (float(UNITS) * float(PRICE) * math.exp(RATE * _t(p.start)) - float(FLOATING.notional))
        * (math.exp(-RATE * _t(p.start)) - math.exp(-RATE * _t(p.end)))
        for p in periods
    )

    assert expected > 0
    assert valued.value == pytest.approx(expected, rel=1e-9)


@pytest.mark.parametrize("reset", list(TotalReturnReset))
def test_a_swap_under_way_is_its_periods_each_on_its_own_exposure(reset: TotalReturnReset) -> None:
    # A month and two days into its second quarter, the reference gone ex a dollar.
    as_of, spot, opening, q = date(2026, 5, 4), D("104"), D("98"), 0.02
    funding = FixedLeg(UNITS * PRICE, D("0.035"), DayCount.ACT_365_FIXED, _schedule())
    terms = _trs(reset, funding)
    discount = _flat(anchor=as_of)
    valued = total_return_swap_present_value(
        terms,
        spot=spot,
        period_start_price=opening,
        dividends=D(1),
        dividend_yield=q,
        discount=discount,
        projection=discount,
        calendars=CALENDARS,
        fixings={},
    )

    def forward(day: date) -> float:
        return float(spot) * math.exp((RATE - q) * (day - as_of).days / 365)

    def dividends(after: date, until: date) -> float:
        # A geometric sum: each day's dividend is the forward times what the yield earns in it.
        grown, days = math.exp((RATE - q) / 365), (until - after).days
        first = forward(after + timedelta(days=1))
        return math.expm1(q / 365) * first * (grown**days - 1) / (grown - 1)

    periods = leg_periods(funding, ANCHOR, Tenor.parse("1Y"), CALENDARS)[1:]
    expected = []
    for index, period in enumerate(periods):
        begins = float(opening) if index == 0 else forward(period.start)
        units, notional = float(UNITS), float(funding.notional)
        if reset is TotalReturnReset.FUNDING:
            notional = units * begins
        elif reset is TotalReturnReset.UNITS:
            units = notional / begins
        gained = forward(period.end) - begins + dividends(max(period.start, as_of), period.end)
        gained += 1.0 if index == 0 else 0.0
        cost = notional * 0.035 * (period.end - period.start).days / 365
        expected.append((units * gained - cost) * math.exp(-RATE * (period.end - as_of).days / 365))

    assert valued.value == pytest.approx(math.fsum(expected), rel=1e-9)
    # Its accrued value is the current period's alone, undiscounted.
    now = value_total_return_swap(
        terms,
        as_of=as_of,
        reference_price=spot,
        period_start_price=opening,
        dividends=D(1),
        funding_rate=D("0.035"),
        calendars=CALENDARS,
    )
    assert valued.accrued == pytest.approx(now.value, rel=1e-12)
    # At the funding rate it reports as par, it is worth nothing.
    assert valued.par_rate is not None
    at_par = replace(funding, rate=D(repr(valued.par_rate)))
    fair = total_return_swap_present_value(
        replace(terms, funding=at_par),
        spot=spot,
        period_start_price=opening,
        dividends=D(1),
        dividend_yield=q,
        discount=discount,
        projection=discount,
        calendars=CALENDARS,
        fixings={},
    )
    assert fair.value == pytest.approx(0.0, abs=1e-6)


def test_the_hedge_of_a_swap_reset_to_its_reference_is_its_units() -> None:
    def value(spot: str) -> float:
        return total_return_swap_present_value(
            _trs(TotalReturnReset.UNITS),
            spot=D(spot),
            period_start_price=PRICE,
            dividends=D(0),
            dividend_yield=0.0,
            discount=_flat(),
            projection=_flat(),
            calendars=CALENDARS,
            fixings=FIXED_ON_ANCHOR,
        ).value

    assert (value("101") - value("99")) / 2 == pytest.approx(float(UNITS), rel=1e-9)


def test_a_swap_is_refused_the_price_it_cannot_have_and_missing_the_one_it_needs() -> None:
    base = {
        "spot": PRICE,
        "dividends": D(0),
        "dividend_yield": 0.0,
        "discount": _flat(),
        "projection": _flat(),
        "calendars": CALENDARS,
        "fixings": FIXED_ON_ANCHOR,
    }
    with pytest.raises(RatesInputError, match="current period's start"):
        total_return_swap_present_value(_trs(), period_start_price=None, **base)  # type: ignore[arg-type]
    later = _trs(start=date(2026, 2, 2))
    with pytest.raises(RatesInputError, match="has not states None"):
        total_return_swap_present_value(later, period_start_price=PRICE, **base)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="no dividend of its own"):
        total_return_swap_present_value(
            later,
            period_start_price=None,
            **(base | {"dividends": D(1)}),  # type: ignore[arg-type]
        )
    with pytest.raises(RatesInputError, match="has ended"):
        total_return_swap_present_value(
            _trs(start=date(2024, 12, 2)),
            period_start_price=PRICE,
            **base,  # type: ignore[arg-type]
        )
    with pytest.raises(RatesInputError, match="reset is a TotalReturnReset"):
        _trs("units")  # type: ignore[arg-type]


# --- a securities loan marked each day ---------------------------------------------------

MARKING = LoanRevaluation(D("1.02"), 1, ("USNY",))


def _loan(marking: LoanRevaluation | None = MARKING) -> SecuritiesLoanTerms:
    return SecuritiesLoanTerms(
        "USD",
        "SHARE",
        D("10000"),
        None if marking is not None else D("1020000"),
        D("0.005"),
        DayCount.ACT_360,
        ANCHOR,
        date(2026, 4, 2),
        LegSchedule(Tenor.parse("1M"), BusinessDayConvention.FOLLOWING, ("USNY",), False),
        "US treasuries",
        marking,
    )


def test_a_loan_is_marked_on_the_business_day_before_each_day() -> None:
    first = loan_periods(_loan(), CALENDARS)[0]
    marks = loan_marks(_loan(), first, CALENDARS)

    # From Friday 2 January. Friday reads Thursday's close; the weekend, Friday still, so
    # Thursday's again; Monday reads Friday's, and so on to Sunday 1 February, whose Friday
    # reads Thursday 29 January.
    assert marks[:3] == (
        LoanMark(date(2026, 1, 1), 3),
        LoanMark(date(2026, 1, 2), 1),
        LoanMark(date(2026, 1, 5), 1),
    )
    assert marks[-1] == LoanMark(date(2026, 1, 29), 3)
    assert sum(mark.days for mark in marks) == (first.end - first.start).days == 31
    # On its own close, each day but a weekend's reads itself.
    same = loan_marks(_loan(LoanRevaluation(D(1), 0, ("USNY",))), first, CALENDARS)
    assert same[0] == LoanMark(date(2026, 1, 2), 3) and same[-1] == LoanMark(date(2026, 1, 30), 3)


def test_a_marked_loan_on_a_flat_forward_is_the_loan_on_that_value() -> None:
    # Yielding what the curve does, the security's forward is its spot.
    marked = value_securities_loan(
        _loan(),
        discount=_flat(),
        calendars=CALENDARS,
        prices={date(2026, 1, 1): D(100)},
        spot=D(100),
        security_yield=RATE,
        market_fee=D("0.004"),
    )
    stated = value_securities_loan(
        _loan(None), discount=_flat(), calendars=CALENDARS, market_fee=D("0.004")
    )

    assert marked.value == pytest.approx(stated.value, rel=1e-9)
    assert dict(marked.legs)["fee"] == pytest.approx(dict(stated.legs)["fee"], rel=1e-9)


def test_a_loan_under_way_is_billed_on_what_was_published_and_on_the_forward_after() -> None:
    as_of = date(2026, 1, 7)  # Wednesday
    prices = {
        date(2026, 1, 1): D(100),
        date(2026, 1, 2): D(110),
        date(2026, 1, 5): D(120),
        date(2026, 1, 6): D(130),
    }
    discount = _flat(anchor=as_of)
    valued = value_securities_loan(
        _loan(),
        discount=discount,
        calendars=CALENDARS,
        prices=prices,
        spot=D(125),
        security_yield=0.0,
    )
    scale = 0.005 * 10_000 * 1.02 / 360
    # Friday and the weekend on 100, Monday on 110, Tuesday on 120: five days to Wednesday.
    assert valued.accrued == pytest.approx(scale * (3 * 100 + 110 + 120), rel=1e-12)

    def level(day: date) -> float:
        if day in prices:
            return float(prices[day])
        return 125 * math.exp(RATE * (day - as_of).days / 365)

    expected = math.fsum(
        scale
        * math.fsum(level(mark.price_on) * mark.days for mark in loan_marks(_loan(), p, CALENDARS))
        * math.exp(-RATE * (p.end - as_of).days / 365)
        for p in loan_periods(_loan(), CALENDARS)
    )
    assert valued.value == pytest.approx(expected, rel=1e-12)


def test_a_loan_is_on_a_stated_value_or_a_marked_one_and_valued_as_it_is() -> None:
    with pytest.raises(RatesInputError, match="and not both"):
        replace(_loan(), value=D(1))
    with pytest.raises(RatesInputError, match="and not both"):
        replace(_loan(None), value=None)
    with pytest.raises(RatesInputError, match="does not count days"):
        replace(_loan(), day_count=DayCount.THIRTY_360_US)
    with pytest.raises(RatesInputError, match="margin"):
        LoanRevaluation(D(0), 1, ("USNY",))
    with pytest.raises(RatesInputError, match="never marked"):
        loan_marks(_loan(None), loan_periods(_loan(None), CALENDARS)[0], CALENDARS)
    base = {"discount": _flat(), "calendars": CALENDARS}
    marks = {"prices": {date(2026, 1, 1): D(100)}, "spot": D(100), "security_yield": 0.0}
    with pytest.raises(RatesInputError, match="from none of them"):
        value_securities_loan(_loan(None), **base, **marks)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="its spot and its yield"):
        value_securities_loan(_loan(), **base)  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="2026-01-01, before the valuation date"):
        value_securities_loan(_loan(), **base, **(marks | {"prices": {}}))  # type: ignore[arg-type]
    with pytest.raises(RatesInputError, match="A loan revaluation names GBLO, and no calendar"):
        value_securities_loan(
            _loan(replace(MARKING, calendars=("GBLO",))),
            **base,  # type: ignore[arg-type]
            **marks,  # type: ignore[arg-type]
        )


# --- terms -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "terms",
    [
        _index(),
        _trs(TotalReturnReset.FUNDING),
        _trs(TotalReturnReset.UNITS),
        _loan(),
    ],
    ids=["index", "funding reset", "units reset", "marked loan"],
)
def test_each_contracts_terms_round_trip_through_json(terms: object) -> None:
    written = json.dumps(rates_terms_to_primitives(terms))  # type: ignore[arg-type]
    assert rates_terms_from_primitives(json.loads(written)) == terms


def test_what_a_contract_does_not_state_is_not_written() -> None:
    assert "reset" not in rates_terms_to_primitives(_trs())
    assert "revaluation" not in rates_terms_to_primitives(_loan(None))


def test_an_exposure_is_exact_whatever_context_the_caller_is_in() -> None:
    with localcontext() as context:
        context.prec = 3
        units, notional = _trs(TotalReturnReset.UNITS).exposure(D("97.13"), first=False)
        reset = _trs(TotalReturnReset.FUNDING).exposure(D("97.13"), first=False)

    with accounting_context():
        assert (units, notional) == (D("100000") / D("97.13"), D("100000"))
    assert reset == (UNITS, D("97130.00"))
    assert _trs(TotalReturnReset.UNITS).exposure(D("97.13"), first=True) == (UNITS, D("100000"))
