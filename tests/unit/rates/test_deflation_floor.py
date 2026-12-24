"""A linker's deflation floor, valued by the model its caller states (v4.4, ADR-0091).

The option formulas are checked against an integral of the payoff over the
distribution each names, computed here, and against parity: a put less a call
at one strike is the strike less the forward, whatever the model. The rounded
index is the US Treasury's own worked example, in the appendix to its auction
regulations (31 CFR part 356, appendix B).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_DOWN, Decimal, localcontext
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
    DiscountCurve,
    FixedLeg,
    Indexation,
    IndexRatioModel,
    Interpolation,
    LegSchedule,
    LinkerTerms,
    LognormalIndexRatio,
    NormalIndexRatio,
    Pillar,
    RatesInputError,
    index_ratio,
    leg_periods,
    linker_principal,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    reference_index,
    value_linker,
)
from alphalab.rates.terms import states_v44_terms

D = Decimal
ANCHOR = date(2026, 1, 15)
MATURITY = date(2027, 1, 15)
ACT365 = DayCount.ACT_365_FIXED
PUBLISHED = date(2026, 12, 10)  # when the last print the maturity reads is out


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS = {"NY": Weekdays()}
PRINTS = {
    ("CPI", date(2025, 10, 1)): D("315.0"),
    ("CPI", date(2025, 11, 1)): D("316.5"),
}
SEMI = LegSchedule(Tenor.parse("6M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("NY",), False)


def linker(
    base: str = "315", *, floored: bool = True, indexation: Indexation = Indexation.MONTHLY
) -> LinkerTerms:
    leg = FixedLeg(D("100"), D("0.0125"), DayCount.ACT_ACT_ICMA, SEMI)
    start = date(2025, 1, 15)
    return LinkerTerms("USD", start, Tenor.parse("2Y"), leg, "CPI", 3, indexation, D(base), floored)


def flat(name: str, rate: float, anchor: date = ANCHOR) -> DiscountCurve:
    days = [date(anchor.year + k, 1, 20) for k in range(1, 4)]
    return DiscountCurve(
        name,
        "USD",
        anchor,
        ACT365,
        tuple(Pillar(d, math.exp(-rate * (d - anchor).days / 365.0)) for d in days),
        Interpolation.LOG_LINEAR_DISCOUNT,
    )


REAL, NOMINAL = flat("REAL", 0.015), flat("NOMINAL", 0.02)
LOGNORMAL = LognormalIndexRatio(0.02, PUBLISHED, ACT365)
NORMAL = NormalIndexRatio(0.02, PUBLISHED, ACT365)


def valued(terms: LinkerTerms, **stated: Any) -> Any:
    given: dict[str, Any] = {"real": REAL, "calendars": CALENDARS, "prints": PRINTS}
    return value_linker(terms, **{**given, **stated})


# --- the two models -----------------------------------------------------------------------


def _expected(payoff_at: Any, density: Any, low: float, high: float) -> float:
    steps = 200_000
    width = (high - low) / steps
    middles = (low + (k + 0.5) * width for k in range(steps))
    return width * math.fsum(payoff_at(x) * density(x) for x in middles)


@pytest.mark.parametrize("forward", [0.9, 0.97, 1.0, 1.02, 1.3])
@pytest.mark.parametrize("volatility", [0.01, 0.05, 0.3])
def test_each_put_is_the_payoffs_expectation_under_its_distribution(
    forward: float, volatility: float
) -> None:
    years = (PUBLISHED - ANCHOR).days / 365
    deviation = volatility * math.sqrt(years)

    def standard(z: float) -> float:
        return math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)

    lognormal = _expected(
        lambda z: max(1.0 - forward * math.exp(deviation * z - 0.5 * deviation**2), 0.0),
        standard,
        -12.0,
        12.0,
    )
    normal = _expected(lambda z: max(1.0 - forward - deviation * z, 0.0), standard, -12.0, 12.0)

    assert LognormalIndexRatio(volatility, PUBLISHED, ACT365).put(
        forward, 1.0, ANCHOR
    ) == pytest.approx(lognormal, abs=1e-9)
    assert NormalIndexRatio(volatility, PUBLISHED, ACT365).put(
        forward, 1.0, ANCHOR
    ) == pytest.approx(normal, abs=1e-9)


@pytest.mark.parametrize("model", [LOGNORMAL, NORMAL], ids=["lognormal", "normal"])
def test_a_put_is_worth_more_the_lower_the_forward_and_the_further_it_may_move(
    model: LognormalIndexRatio | NormalIndexRatio,
) -> None:
    forwards = [0.95, 0.98, 1.0, 1.02, 1.05]
    puts = [model.put(f, 1.0, ANCHOR) for f in forwards]

    assert puts == sorted(puts, reverse=True)
    assert all(p >= max(1.0 - f, 0.0) for p, f in zip(puts, forwards, strict=True))
    assert replace(model, volatility=0.04).put(1.0, 1.0, ANCHOR) > model.put(1.0, 1.0, ANCHOR)
    # Closer to the last print there is less time to fall.
    assert model.put(1.0, 1.0, date(2026, 11, 1)) < model.put(1.0, 1.0, ANCHOR)


@pytest.mark.parametrize("model", [LOGNORMAL, NORMAL], ids=["lognormal", "normal"])
@pytest.mark.parametrize("day", [PUBLISHED, date(2027, 1, 4)])
def test_once_the_last_print_is_out_a_put_is_worth_what_it_pays(
    model: LognormalIndexRatio | NormalIndexRatio, day: date
) -> None:
    assert model.put(0.97, 1.0, day) == pytest.approx(0.03, abs=1e-15)
    assert model.put(1.03, 1.0, day) == 0.0


@pytest.mark.parametrize("kind", [LognormalIndexRatio, NormalIndexRatio])
@pytest.mark.parametrize(
    ("volatility", "expiry", "basis", "match"),
    [
        (0.0, PUBLISHED, ACT365, "positive"),
        (-0.02, PUBLISHED, ACT365, "positive"),
        (math.nan, PUBLISHED, ACT365, "finite"),
        (None, PUBLISHED, ACT365, "finite"),
        (0.02, "2026-12-10", ACT365, "date"),
        (0.02, PUBLISHED, DayCount.ACT_ACT_ICMA, "needs an instrument"),
        (0.02, PUBLISHED, None, "DayCount"),
    ],
)
def test_a_model_states_every_input(
    kind: type[Any], volatility: object, expiry: object, basis: object, match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        kind(volatility, expiry, basis)


# --- a floored linker ---------------------------------------------------------------------


def test_a_floor_is_its_models_put_on_the_forward_the_two_curves_state() -> None:
    plain, floored = valued(linker()), valued(linker(), nominal=NOMINAL, floor=LOGNORMAL)

    (maturity,) = {
        p.pays for p in leg_periods(linker().leg, linker().start, Tenor.parse("2Y"), CALENDARS)[-1:]
    }
    # Today's ratio is one: 315 over a base of 315.
    forward = REAL.discount(maturity) / NOMINAL.discount(maturity)
    worth = 100 * NOMINAL.discount(maturity) * LOGNORMAL.put(forward, 1.0, ANCHOR)

    assert [name for name, _ in floored.legs] == ["coupons", "principal", "floor"]
    assert floored.legs[:2] == plain.legs
    assert dict(floored.legs)["floor"] == pytest.approx(worth, rel=1e-13)
    assert worth > 0.1  # at the money, a volatility of 2% is not small change
    assert floored.value == pytest.approx(plain.value + worth, rel=1e-15)
    assert floored.accrued == plain.accrued


def test_principal_and_floor_are_worth_the_larger_payment_and_never_less_than_either() -> None:
    # Parity: the indexed principal and its floor are par and a call on the ratio.
    for base in ("290", "315", "340"):
        found = dict(valued(linker(base), nominal=NOMINAL, floor=NORMAL).legs)
        held = found["principal"] + found["floor"]
        par = 100 * NOMINAL.discount(MATURITY)
        forward = found["principal"] / par
        deviation = 0.02 * math.sqrt((PUBLISHED - ANCHOR).days / 365)
        d = (forward - 1.0) / deviation
        call = (forward - 1.0) * 0.5 * math.erfc(-d / math.sqrt(2))
        call += deviation * math.exp(-0.5 * d * d) / math.sqrt(2 * math.pi)

        assert held == pytest.approx(par * (1.0 + call), rel=1e-13)
        assert held > max(par, found["principal"])


def test_with_no_nominal_curve_a_linker_is_valued_as_before() -> None:
    found = valued(linker())

    assert [name for name, _ in found.legs] == ["coupons", "principal"]
    assert "nominal=" not in found.canonical_key
    assert "floor=" not in found.canonical_key
    assert "print=" not in found.canonical_key


def test_with_no_model_a_floor_is_left_out_and_not_guessed() -> None:
    found = valued(linker(), nominal=NOMINAL)

    assert found.legs == valued(linker()).legs
    assert f"nominal={NOMINAL.curve_id}" in found.canonical_key


def test_a_callers_own_model_values_the_floor() -> None:
    @dataclass(frozen=True)
    class Smile:
        """A volatility read at the floor's strike, from a line the caller drew."""

        def put(self, forward: float, strike: float, as_of: date) -> float:
            volatility = 0.02 + 0.5 * max(forward - strike, 0.0)
            return NormalIndexRatio(volatility, PUBLISHED, ACT365).put(forward, strike, as_of)

        def canonical(self) -> str:
            return "smile|0.02|0.5"

    model = Smile()
    assert isinstance(model, IndexRatioModel)
    found = valued(linker("300"), nominal=NOMINAL, floor=model)

    assert (
        dict(found.legs)["floor"]
        > dict(valued(linker("300"), nominal=NOMINAL, floor=NORMAL).legs)["floor"]
    )
    assert "floor=smile|0.02|0.5" in found.canonical_key


@pytest.mark.parametrize("answer", [-0.01, 0.0, math.nan, math.inf, None, D("0.1")])
def test_a_model_that_expects_less_than_the_forward_alone_pays_is_refused(answer: Any) -> None:
    class Wrong:
        def put(self, forward: float, strike: float, as_of: date) -> Any:
            return answer

        def canonical(self) -> str:
            return "wrong"

    # Issued at 340, the forward ratio is about 0.93: at least 0.07 is expected.
    with pytest.raises(RatesInputError, match="no distribution about it"):
        valued(linker("340"), nominal=NOMINAL, floor=Wrong())


@pytest.mark.parametrize(
    ("terms", "stated", "match"),
    [
        (linker(), {"floor": LOGNORMAL}, "a nominal curve, and none is stated"),
        (linker(floored=False), {"floor": LOGNORMAL, "nominal": NOMINAL}, "no floor to value"),
        (linker(), {"floor": 0.02, "nominal": NOMINAL}, "IndexRatioModel"),
        (linker(), {"nominal": flat("LATE", 0.02, date(2026, 1, 16))}, "as of one date"),
        (linker(), {"nominal": replace(NOMINAL, currency="GBP")}, "is in GBP"),
        (linker(), {"nominal": 0.02}, "DiscountCurve"),
    ],
)
def test_a_floor_is_valued_only_where_everything_it_needs_is_stated(
    terms: LinkerTerms, stated: dict[str, Any], match: str
) -> None:
    with pytest.raises(RatesInputError, match=match):
        valued(terms, **stated)


# --- a payment whose index is out ---------------------------------------------------------

LATE = date(2026, 12, 15)
#: October 2026's print, out in December, decides January 2027's payments.
OUT = {
    ("CPI", date(2026, 9, 1)): D("322.0"),
    ("CPI", date(2026, 10, 1)): D("312.0"),
}


def _late(terms: LinkerTerms, **stated: Any) -> Any:
    given: dict[str, Any] = {
        "real": flat("REAL", 0.015, LATE),
        "nominal": flat("NOMINAL", 0.02, LATE),
        "calendars": CALENDARS,
        "prints": OUT,
    }
    return value_linker(terms, **{**given, **stated})


def test_a_payment_whose_index_is_published_is_worth_what_it_pays() -> None:
    # The ratio at maturity is 312 / 315, below one: the principal pays par.
    terms = linker()
    paid = flat("NOMINAL", 0.02, LATE).discount(MATURITY)
    owed = 312 / 315

    found = _late(terms)

    assert dict(found.legs) == {
        "coupons": pytest.approx(100 * 0.0125 * 0.5 * owed * paid, rel=1e-14),
        "principal": pytest.approx(100 * owed * paid, rel=1e-14),
        "floor": pytest.approx(100 * (1 - owed) * paid, rel=1e-13),
    }
    principal = float(linker_principal(terms, OUT, CALENDARS))
    assert found.legs[1][1] + found.legs[2][1] == pytest.approx(principal * paid, rel=1e-14)
    assert "print=CPI|2026-10-01|312.0" in found.canonical_key
    # A model is asked nothing: what the floor pays is known.
    modelled = _late(terms, floor=LOGNORMAL)
    assert modelled.legs == found.legs


def test_a_known_ratio_above_one_leaves_its_floor_worth_nothing() -> None:
    found = dict(_late(linker("310")).legs)

    assert found["floor"] == 0.0
    assert "floor" not in dict(_late(linker("310", floored=False)).legs)


def test_an_interpolated_index_is_known_when_both_its_prints_are_out() -> None:
    terms = linker(indexation=Indexation.DAILY_INTERPOLATED)
    assert "floor" not in dict(_late(terms).legs)

    both = {**OUT, ("CPI", date(2026, 11, 1)): D("311.0")}
    found = dict(_late(terms, prints=both).legs)

    ratio = float(reference_index(terms, MATURITY, both) / D("315"))
    assert found["principal"] == pytest.approx(
        100 * ratio * flat("NOMINAL", 0.02, LATE).discount(MATURITY), rel=1e-14
    )
    assert found["floor"] > 0.0


@pytest.mark.parametrize("month", [12, 11])
def test_a_print_of_a_month_not_over_is_refused(month: int) -> None:
    # A lag of one month reads December's print in January, and one of two
    # months November's: on 15 December the first cannot have been published.
    leg = linker().leg
    terms = replace(linker(), lag_months=13 - month, leg=leg)
    prints = {
        ("CPI", date(2026, 12 - (13 - month), 1)): D("316"),
        ("CPI", date(2026, month, 1)): D("312"),
    }
    if month == 12:
        with pytest.raises(RatesInputError, match=r"December 2026 is supplied.*not over"):
            _late(terms, prints=prints)
    else:
        assert "floor" in dict(_late(terms, prints=prints).legs)


def test_prints_beyond_the_date_are_read_by_nobody_without_a_nominal_curve() -> None:
    later = {**PRINTS, ("CPI", date(2026, 10, 1)): D("400")}

    assert valued(linker(), prints=later) == valued(linker())


# --- an index and a ratio rounded as the document says -------------------------------------

TREASURY = DecimalRounding(5, Ties.UP)


def test_the_treasurys_worked_example() -> None:
    # Issued as of 15 April 1996. Its reference index is 154.4 and 14/30 of the way
    # to 154.9, 154.633333..., stated as 154.63333; the next day's is 154.65000 and
    # its index ratio 1.000107..., stated as 1.00011.
    prints = {("CPI", date(1996, 1, 1)): D("154.4"), ("CPI", date(1996, 2, 1)): D("154.9")}
    terms = replace(
        linker(indexation=Indexation.DAILY_INTERPOLATED),
        start=date(1996, 4, 15),
        base=D("154.63333"),
        index_rounding=TREASURY,
    )

    assert str(reference_index(terms, date(1996, 4, 15), prints)) == "154.63333"
    assert str(index_ratio(terms, date(1996, 4, 15), prints)) == "1.00000"
    assert str(reference_index(terms, date(1996, 4, 16), prints)) == "154.65000"
    assert str(index_ratio(terms, date(1996, 4, 16), prints)) == "1.00011"
    exact = replace(terms, index_rounding=None)
    assert index_ratio(exact, date(1996, 4, 16), prints) != D("1.00011")


def test_a_rounded_ratio_is_what_its_payments_and_its_value_read() -> None:
    terms = replace(linker("315.7"), index_rounding=TREASURY)

    # 312 / 315.7 is 0.988279..., and 322 / 315.7 is 1.019955...
    assert index_ratio(terms, MATURITY, OUT) == D("0.98828")
    unfloored = replace(terms, floored=False)
    assert linker_principal(unfloored, OUT, CALENDARS) == D("98.82800")
    assert linker_principal(terms, OUT, CALENDARS) == D("100")
    known = dict(_late(terms).legs)
    assert known["principal"] == pytest.approx(
        98.828 * flat("NOMINAL", 0.02, LATE).discount(MATURITY), rel=1e-15
    )
    today = dict(_late(terms, nominal=None).legs)
    assert today["principal"] == pytest.approx(
        101.996 * flat("REAL", 0.015, LATE).discount(MATURITY), rel=1e-15
    )


def test_a_rounding_is_written_only_when_stated_and_read_back() -> None:
    plain, rounded = linker(), replace(linker(), index_rounding=TREASURY)

    assert "index_rounding" not in rates_terms_to_primitives(plain)
    written = rates_terms_to_primitives(rounded)
    assert written["index_rounding"] == {"places": 5, "ties": "UP"}
    assert rates_terms_from_primitives(written) == rounded
    # A reader that knows no rounding must not take the payload for the plain linker.
    assert states_v44_terms(rounded)
    assert not states_v44_terms(plain)
    with pytest.raises(RatesInputError, match="DecimalRounding or None"):
        replace(plain, index_rounding=5)  # type: ignore[arg-type]


def test_a_linkers_value_does_not_depend_on_the_callers_decimal_context() -> None:
    # The ratio was divided in whatever context the caller had set (V44-F43).
    expected = valued(linker("290"))

    with localcontext() as ctx:
        ctx.prec, ctx.rounding = 4, ROUND_DOWN
        assert valued(linker("290")) == expected
