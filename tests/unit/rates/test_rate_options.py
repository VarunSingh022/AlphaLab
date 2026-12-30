"""Caps, floors and swaptions (V45-F33, ADR-0113).

Two are the worked examples of Hull's *Options, Futures, and Other Derivatives*, in its chapter on
interest rate derivatives: a caplet worth 5.162 and a swaption worth 2.07 million. The rest is what
must be so whatever the model: a cap less a floor is the swap between them, a payer's right less a
receiver's is the swap itself, and a rate that is known is worth what it pays.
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
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates import (
    CapFloorTerms,
    CompoundedInArrears,
    DiscountCurve,
    Extrapolation,
    FixedLeg,
    FloatingLeg,
    Interpolation,
    LegSchedule,
    LognormalRate,
    NormalRate,
    Pillar,
    RateOption,
    RateOptionModel,
    RatesInputError,
    SwapTerms,
    leg_periods,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    value_cap_floor,
    value_swap,
    value_swaption,
)
from alphalab.rates.rate_options import _left_to_move
from alphalab.rates.terms import states_v45_rates_terms

D = Decimal
CAP, FLOOR = RateOption.CAP, RateOption.FLOOR


@dataclass(frozen=True)
class EveryDay:
    def is_trading_day(self, day: date) -> bool:
        return True


@dataclass(frozen=True)
class Weekdays:
    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays


CALENDARS: dict[str, TradingDayCalendar] = {"ALL": EveryDay(), "NY": Weekdays()}
MODELS: tuple[RateOptionModel, ...] = (
    LognormalRate(0.25),
    LognormalRate(0.15, 0.02),
    NormalRate(0.009),
)


def _flat(rate: float, anchor: date) -> DiscountCurve:
    """A continuously compounded rate, on a clock of 30-day months so a quarter is a quarter."""

    far = date(anchor.year + 12, anchor.month, anchor.day)
    return DiscountCurve(
        f"flat {rate}", "USD", anchor, DayCount.THIRTY_360_US,
        (Pillar(far, math.exp(-12 * rate)),), Interpolation.LOG_LINEAR_DISCOUNT,
        Extrapolation.FLAT_ZERO,
    )  # fmt: skip


def _leg(notional: str, step: str = "3M", **stated: Any) -> FloatingLeg:
    leg = FloatingLeg(
        D(notional), "USD-3M", D(0), DayCount.THIRTY_360_US,
        LegSchedule(Tenor.parse(step), BusinessDayConvention.UNADJUSTED, ("ALL",), False), 0, "T",
    )  # fmt: skip
    return replace(leg, **stated)


def _value(
    terms: CapFloorTerms, model: RateOptionModel, curve: DiscountCurve,
    fixings: Mapping[Any, Decimal] | None = None,
) -> Any:  # fmt: skip
    return value_cap_floor(
        terms, discount=curve, projection=curve, model=model, calendars=CALENDARS,
        fixings=fixings or {},
    )  # fmt: skip


def test_hulls_caplet() -> None:
    """10,000 for three months from a year on, capped at 8%, at 7% compounded quarterly and 20%."""

    today, starts = date(2026, 1, 15), date(2027, 1, 15)
    curve = _flat(4 * math.log(1.0175), today)
    terms = CapFloorTerms("USD", starts, Tenor.parse("3M"), _leg("10000"), D("0.08"), CAP)
    value = _value(terms, LognormalRate(0.20), curve)
    assert value.par_rate == pytest.approx(0.07, abs=1e-12)
    assert value.value == pytest.approx(5.162, abs=2e-3)


def test_hulls_swaption() -> None:
    """The right to pay 6.2% for three years from five on: 100 million at a flat 6% and 20%."""

    today, starts = date(2026, 1, 15), date(2031, 1, 15)
    curve = _flat(0.06, today)
    schedule = LegSchedule(Tenor.parse("6M"), BusinessDayConvention.UNADJUSTED, ("ALL",), False)
    fixed = FixedLeg(D(100), D("0.062"), DayCount.THIRTY_360_US, schedule)
    terms = SwapTerms("USD", starts, Tenor.parse("3Y"), fixed, _leg("100", "6M"))
    value = value_swaption(
        terms, expiry=starts, receives_fixed=False, discount=curve, projection=curve,
        model=LognormalRate(0.20), calendars=CALENDARS, fixings={},
    )  # fmt: skip
    assert value.annuity == pytest.approx(100 * 2.0035, abs=1e-2)
    assert value.par_rate == pytest.approx(0.0609, abs=5e-5)
    assert value.value == pytest.approx(2.07, abs=5e-3)


TODAY = date(2026, 1, 15)
SWAP_START, THREE = date(2026, 4, 15), Tenor.parse("3Y")


def _swap(rate: str, leg: FloatingLeg, start: date = SWAP_START) -> SwapTerms:
    """The swap that pays ``leg`` and receives ``rate`` on the leg's own dates and basis."""

    return SwapTerms(
        "USD", start, THREE, FixedLeg(leg.notional, D(rate), leg.day_count, leg.schedule), leg
    )


OVERNIGHT = _leg(
    "100", day_count=DayCount.ACT_360, compounding=CompoundedInArrears(), index="SOFR",
    schedule=LegSchedule(
        Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("NY",), False
    ),
)  # fmt: skip


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.canonical())
@pytest.mark.parametrize("leg", [_leg("100"), OVERNIGHT], ids=["term", "overnight"])
@pytest.mark.parametrize("strike", ["0.02", "0.0405", "0.07"])
def test_a_cap_less_a_floor_is_the_swap_that_pays_the_strike(
    model: RateOptionModel, leg: FloatingLeg, strike: str
) -> None:
    curve = _flat(0.04, TODAY)
    cap, floor = (
        _value(CapFloorTerms("USD", SWAP_START, THREE, leg, D(strike), kind), model, curve)
        for kind in (CAP, FLOOR)
    )
    swap = value_swap(
        _swap(strike, leg), discount=curve, projection=curve, calendars=CALENDARS, fixings={}
    )
    assert cap.value > 0 and floor.value > 0
    assert cap.value - floor.value == pytest.approx(-swap.value, abs=1e-11)
    assert cap.par_rate == pytest.approx(swap.par_rate, rel=1e-12)
    assert cap.annuity == pytest.approx(swap.annuity, rel=1e-14)
    assert math.fsum(value for _, value in cap.legs) == cap.value and len(cap.legs) == 12


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.canonical())
def test_a_payers_right_less_a_receivers_is_the_swap(model: RateOptionModel) -> None:
    curve, terms = _flat(0.04, TODAY), _swap("0.045", _leg("100"))
    given: dict[str, Any] = {
        "expiry": date(2026, 4, 13), "discount": curve, "projection": curve, "model": model,
        "calendars": CALENDARS, "fixings": {},
    }  # fmt: skip
    payer = value_swaption(terms, receives_fixed=False, **given)
    receiver = value_swaption(terms, receives_fixed=True, **given)
    swap = value_swap(terms, discount=curve, projection=curve, calendars=CALENDARS, fixings={})
    assert payer.value > 0 and receiver.value > max(swap.value, 0)
    assert receiver.value - payer.value == pytest.approx(swap.value, abs=1e-12)
    assert payer.valuation_id != receiver.valuation_id
    # On the day itself each is worth what the swap is, if it is worth anything.
    today = value_swaption(terms, receives_fixed=True, **{**given, "expiry": TODAY})
    assert today.value == pytest.approx(swap.value, rel=1e-13)


def test_a_rate_that_is_known_is_worth_what_it_pays() -> None:
    """Fixed at 5% against a cap of 4%: a hundredth of 100 for a quarter, discounted."""

    today = date(2026, 5, 15)
    curve = _flat(0.03, today)
    terms = CapFloorTerms("USD", SWAP_START, Tenor.parse("6M"), _leg("100"), D("0.04"), CAP)
    fixings = {("USD-3M", SWAP_START): D("0.05")}
    first = dict(_value(terms, NormalRate(0.01), curve, fixings).legs)["2026-04-15"]
    assert first == pytest.approx(0.25 * curve.discount(date(2026, 7, 15)), rel=1e-13)
    floor = replace(terms, kind=FLOOR)
    assert dict(_value(floor, NormalRate(0.01), curve, fixings).legs)["2026-04-15"] == 0.0
    with pytest.raises(RatesInputError, match="is not supplied"):
        _value(terms, NormalRate(0.01), curve)
    # A cap bought spot pays nothing for the period whose rate is known already.
    later = replace(terms, first=1)
    assert [day for day, _ in _value(later, NormalRate(0.01), curve).legs] == ["2026-07-15"]


def test_a_rate_learned_day_by_day_has_less_and_less_left_to_move() -> None:
    """The variance of what is left: the integral of the square of the part not yet known."""

    leg = replace(OVERNIGHT, schedule=replace(OVERNIGHT.schedule, step=Tenor.parse("1Y")))
    (period,) = leg_periods(leg, SWAP_START, Tenor.parse("1Y"), CALENDARS)
    first, last = period.overnight[0].rate_on, period.overnight[-1].matures
    length = (last - first).days / 365
    for today in (TODAY, first, date(2026, 7, 1), date(2027, 4, 1)):
        begins, ends = ((day - today).days / 365 for day in (first, last))
        steps, total = 20_000, 0.0
        for n in range(steps):
            t = ends * (n + 0.5) / steps
            total += min((ends - t) / length, 1.0) ** 2 if t > begins else 1.0
        by_hand = total * ends / steps
        assert _left_to_move(period, today) == pytest.approx(by_hand, rel=1e-6)
    assert _left_to_move(period, last) == 0.0
    term = leg_periods(_leg("1"), SWAP_START, Tenor.parse("3M"), CALENDARS)[0]
    assert _left_to_move(term, TODAY) == 90 / 365


def test_a_rate_below_nothing_takes_a_model_that_goes_there() -> None:
    curve = _flat(-0.006, TODAY)
    terms = CapFloorTerms("USD", SWAP_START, THREE, _leg("100"), D("-0.002"), CAP)
    with pytest.raises(RatesInputError, match="shift it further"):
        _value(terms, LognormalRate(0.3), curve)
    # Near the money the two agree where the one's volatility is the other's of the rate between
    # the forward and the strike: 0.3 of 2.6%, shifted by three.
    between = NormalRate(0.3 * math.sqrt(0.024 * 0.028))
    shifted, normal = (_value(terms, m, curve) for m in (LognormalRate(0.3, 0.03), between))
    assert shifted.value == pytest.approx(normal.value, rel=0.02)
    with pytest.raises(RatesInputError, match="zero or more"):
        LognormalRate(0.3, -0.01)
    with pytest.raises(RatesInputError, match="is positive"):
        NormalRate(0.0)


@dataclass(frozen=True)
class _Smile:
    """The caller's own: a normal model whose volatility rises with the distance to the strike."""

    level: float
    wing: float

    def option(self, forward: float, strike: float, years: float, *, call: bool) -> float:
        held = NormalRate(self.level + self.wing * abs(forward - strike))
        return held.option(forward, strike, years, call=call)

    def canonical(self) -> str:
        return f"smile|{self.level!r}|{self.wing!r}"


def test_a_model_of_the_callers_own_is_read_as_any_other() -> None:
    curve = _flat(0.04, TODAY)
    terms = CapFloorTerms("USD", SWAP_START, THREE, _leg("100"), D("0.06"), CAP)
    smile, flat = (_value(terms, _Smile(0.009, wing), curve) for wing in (0.1, 0.0))
    assert isinstance(_Smile(1.0, 0.0), RateOptionModel)
    assert smile.value > flat.value
    assert flat.value == _value(terms, NormalRate(0.009), curve).value
    assert smile.valuation_id != flat.valuation_id
    with pytest.raises(RatesInputError, match="none is assumed"):
        _value(terms, 0.2, curve)  # type: ignore[arg-type]


def test_what_is_no_cap_or_swaption_is_refused() -> None:
    terms = CapFloorTerms("USD", SWAP_START, THREE, _leg("100"), D("0.04"), CAP)
    for damage in (
        {"kind": "cap"}, {"first": -1}, {"strike": 0.04}, {"leg": "3M"},
        {"length": Tenor.parse("14M")}, {"currency": "usd"},
    ):  # fmt: skip
        with pytest.raises(RatesInputError):
            replace(terms, **damage)
    curve = _flat(0.04, TODAY)
    given: dict[str, Any] = {
        "discount": curve, "projection": curve, "model": NormalRate(0.01), "calendars": CALENDARS,
        "fixings": {},
    }  # fmt: skip
    with pytest.raises(RatesInputError, match="a right to one that has not begun"):
        value_swaption(
            _swap("0.04", _leg("1")), expiry=date(2026, 4, 16), receives_fixed=True, **given
        )
    with pytest.raises(RatesInputError, match="True or False"):
        value_swaption(_swap("0.04", _leg("1")), expiry=TODAY, receives_fixed=1, **given)  # type: ignore[arg-type]
    ended = _flat(0.04, date(2030, 1, 1))
    with pytest.raises(RatesInputError, match="nothing left to pay"):
        _value(terms, NormalRate(0.01), ended)


def test_a_cap_is_written_whole_and_read_back() -> None:
    falling = tuple(D(n) for n in range(120, 0, -10))
    leg = replace(OVERNIGHT, notional=D(120), notionals=falling)
    terms = CapFloorTerms("USD", SWAP_START, THREE, leg, D("0.04"), FLOOR, first=1)
    written = json.loads(json.dumps(rates_terms_to_primitives(terms)))
    assert (written["kind"], written["option"], written["first"]) == ("cap_floor", "FLOOR", 1)
    assert rates_terms_from_primitives(written) == terms
    assert states_v45_rates_terms(terms)
