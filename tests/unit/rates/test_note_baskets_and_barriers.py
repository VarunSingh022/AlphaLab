"""Valuing a note on several underlyings, and one with a barrier (v4.4, ADR-0083).

Each Monte Carlo value against a formula that knows nothing of it:

* a weighted basket's linear payoff against its members' forwards, and the best
  and the worst of two against Margrabe's exchange option, at two correlations;
* a barrier watched continuously against the reflection principle, from above
  and below, at any step; watched on one day's close against a digital, and on
  every close against Broadie, Glasserman and Kou's shifted barrier; and a
  basket's, its members independent, against the product of their own;
* the sensitivities of a note with a closed form against its derivatives.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Any

import pytest

from alphalab.common.statistics import normal_cdf
from alphalab.conventions.daycount import DayCount
from alphalab.rates import (
    BarrierDirection,
    BarrierObservation,
    BasketMember,
    BasketPerformance,
    NoteAutocall,
    NoteBarrier,
    NoteBasket,
    NoteCoupon,
    NoteValuation,
    PayoffSegment,
    RatesInputError,
    StructuredNoteTerms,
    UnderlyingModel,
    barrier_days,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    structured_note_sensitivities,
    value_structured_note,
)
from alphalab.rates.curve import DiscountCurve, Interpolation, Pillar

D = Decimal
ANCHOR = date(2026, 1, 2)
FINAL, MATURITY = date(2027, 1, 4), date(2027, 1, 6)
RATE = 0.03
PATHS = 4000

DOWN, UP = BarrierDirection.DOWN, BarrierDirection.UP
CONTINUOUS, CLOSE = BarrierObservation.CONTINUOUS, BarrierObservation.DAILY_CLOSE
WORST, BEST, WEIGHTED = (
    BasketPerformance.WORST_OF,
    BasketPerformance.BEST_OF,
    BasketPerformance.WEIGHTED,
)


class Weekdays:
    calendar_id = "USNY"

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"USNY": Weekdays()}


def _t(day: date) -> float:
    return (day - ANCHOR).days / 365.0


def _flat(rate: float = RATE, anchor: date = ANCHOR) -> DiscountCurve:
    return DiscountCurve(
        "FLAT",
        "USD",
        anchor,
        DayCount.ACT_365_FIXED,
        tuple(
            Pillar(day, math.exp(-rate * (day - anchor).days / 365.0))
            for day in (date(2027, 6, 1), date(2030, 1, 2))
        ),
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )


def _pays(*segments: tuple[str, str | None, str, str]) -> tuple[PayoffSegment, ...]:
    return tuple(
        PayoffSegment(D(low), None if high is None else D(high), D(a), D(b))
        for low, high, a, b in segments
    )


NOTHING, PAR, LINEAR = (
    _pays(("0", None, "0", "0")),
    _pays(("0", None, "1", "0")),
    _pays(("0", None, "0", "1")),
)


def _barrier(
    level: str,
    direction: BarrierDirection = DOWN,
    observation: BarrierObservation = CONTINUOUS,
    first: date = ANCHOR + timedelta(days=1),
    last: date = FINAL,
    payoff: tuple[PayoffSegment, ...] = PAR,
) -> NoteBarrier:
    return NoteBarrier(D(level), direction, observation, first, last, ("USNY",), payoff)


def _note(
    payoff: tuple[PayoffSegment, ...] = NOTHING,
    barrier: NoteBarrier | None = None,
    underlying: str | NoteBasket = "ONE",
    coupons: tuple[NoteCoupon, ...] = (),
    autocalls: tuple[NoteAutocall, ...] = (),
    struck: date | None = None,
) -> StructuredNoteTerms:
    """A note issued on the anchor at 100; or on ``struck``, at whatever that day publishes."""

    return StructuredNoteTerms(
        "USD",
        struck or ANCHOR,
        MATURITY,
        D("1000"),
        underlying,
        D("100") if isinstance(underlying, str) and struck is None else None,
        coupons,
        autocalls,
        FINAL,
        payoff,
        barrier,
    )


ONE = UnderlyingModel("ONE", D("100"), 0.25, 0.01, {})
TWO = UnderlyingModel("TWO", D("47.5"), 0.35, 0.02, {})


def _basket(performance: BasketPerformance, *weights: str) -> NoteBasket:
    stated: Sequence[Decimal | None] = [D(w) for w in weights] or [None, None]
    return NoteBasket(
        (BasketMember("ONE", D("100"), stated[0]), BasketMember("TWO", D("50"), stated[1])),
        performance,
    )


def _joint(rho: float) -> tuple[tuple[float, ...], ...]:
    return ((1.0, rho), (rho, 1.0))


def _value(terms: StructuredNoteTerms, *models: UnderlyingModel, **inputs: Any) -> NoteValuation:
    stated = {"discount": _flat(), "paths": PATHS, "seed": 11, **inputs}
    return value_structured_note(terms, underlyings=models or (ONE,), **stated)


def _agrees(valued: NoteValuation, expected: float, tolerance: float = 0.0) -> None:
    assert valued.method == "monte_carlo" and valued.standard_error is not None
    assert abs(valued.valuation.value - expected) <= 3 * valued.standard_error + tolerance


def _discount(day: date) -> float:
    return math.exp(-RATE * _t(day))


def _forward(model: UnderlyingModel, initial: float) -> float:
    grown = math.exp((RATE - model.dividend_yield) * _t(FINAL))
    return float(model.spot) / initial * grown


# --- several underlyings ----------------------------------------------------------------


def test_a_weighted_basket_is_worth_its_members_forwards_at_their_weights() -> None:
    # Weights of 3 to 1: they need not sum to one.
    valued = _value(
        _note(LINEAR, underlying=_basket(WEIGHTED, "3", "1")), ONE, TWO, correlation=_joint(0.4)
    )
    expected = 0.75 * _forward(ONE, 100) + 0.25 * _forward(TWO, 50)

    _agrees(valued, 1000 * _discount(MATURITY) * expected)


@pytest.mark.parametrize("rho", [-0.5, 0.6])
def test_the_best_and_the_worst_of_two_are_margrabes(rho: float) -> None:
    f1, f2, t = _forward(ONE, 100), _forward(TWO, 50), _t(FINAL)
    joint = math.sqrt(0.25**2 + 0.35**2 - 2 * rho * 0.25 * 0.35) * math.sqrt(t)
    d1 = math.log(f1 / f2) / joint + joint / 2
    exchanged = f1 * normal_cdf(d1) - f2 * normal_cdf(d1 - joint)
    par = 1000 * _discount(MATURITY)

    best = _value(_note(LINEAR, underlying=_basket(BEST)), ONE, TWO, correlation=_joint(rho))
    worst = _value(_note(LINEAR, underlying=_basket(WORST)), ONE, TWO, correlation=_joint(rho))
    _agrees(best, par * (f2 + exchanged))
    _agrees(worst, par * (f1 - exchanged))
    # On one set of paths, the best and the worst are the two between them.
    assert best.valuation.value + worst.valuation.value == pytest.approx(par * (f1 + f2), rel=0.01)


# --- a barrier ----------------------------------------------------------------------------


def _touches(model: UnderlyingModel, initial: float, level: float, down: bool, t: float) -> float:
    """The chance a lognormal path touches a level by ``t``: the reflection principle."""

    sigma, b = model.volatility, math.log(level * initial / float(model.spot))
    drift = RATE - model.dividend_yield - sigma * sigma / 2
    root, sign = sigma * math.sqrt(t), 1.0 if down else -1.0
    return normal_cdf(sign * (b - drift * t) / root) + math.exp(
        2 * drift * b / sigma**2
    ) * normal_cdf(sign * (b + drift * t) / root)


@pytest.mark.parametrize(("direction", "level"), [(DOWN, "0.75"), (UP, "1.3")])
@pytest.mark.parametrize("step_days", [20, 1000])
def test_a_barrier_watched_continuously_is_the_reflection_principle_at_any_step(
    direction: BarrierDirection, level: str, step_days: int
) -> None:
    valued = _value(_note(barrier=_barrier(level, direction)), touched=False, step_days=step_days)
    chance = _touches(ONE, 100, float(level), direction is DOWN, _t(FINAL))

    assert 0.2 < chance < 0.5
    _agrees(valued, 1000 * _discount(MATURITY) * chance)


def test_a_barrier_watched_from_later_or_until_sooner_is_touched_less() -> None:
    whole = _value(_note(barrier=_barrier("0.8")), touched=False, step_days=30)
    half = date(2026, 7, 2)
    sooner = _value(_note(barrier=_barrier("0.8", last=half)), touched=False, step_days=30)
    later = _value(_note(barrier=_barrier("0.8", first=half)), touched=False, step_days=30)

    _agrees(sooner, 1000 * _discount(MATURITY) * _touches(ONE, 100, 0.8, True, _t(half)))
    # From a day on, it is touched at least where the path stands beyond it that day.
    root = 0.25 * math.sqrt(_t(half) - 1 / 365)
    drift = (RATE - 0.01 - 0.25**2 / 2) * (_t(half) - 1 / 365)
    standing = 1000 * _discount(MATURITY) * normal_cdf((math.log(0.8) - drift) / root)
    assert standing < later.valuation.value < whole.valuation.value
    assert sooner.valuation.value < whole.valuation.value


def test_a_barrier_watched_on_one_close_is_a_digital() -> None:
    day = date(2026, 9, 1)
    valued = _value(
        _note(barrier=_barrier("0.9", DOWN, CLOSE, day, day)), touched=False, calendars=CALENDARS
    )
    root = 0.25 * math.sqrt(_t(day))
    drift = (RATE - 0.01 - 0.25**2 / 2) * _t(day)

    _agrees(valued, 1000 * _discount(MATURITY) * normal_cdf((math.log(0.9) - drift) / root))


def test_a_barrier_watched_on_every_close_is_a_continuous_one_moved_away() -> None:
    # Broadie, Glasserman and Kou (1997): watched every dt, a barrier is one watched
    # continuously exp(0.5826 sigma sqrt(dt)) further from the spot, to o(1/sqrt(m)).
    valued = _value(
        _note(barrier=_barrier("0.8", DOWN, CLOSE)),
        touched=False,
        calendars=CALENDARS,
        paths=1500,
    )
    closes = len(barrier_days(_note(barrier=_barrier("0.8", DOWN, CLOSE)), CALENDARS))
    moved = 0.8 * math.exp(-0.5826 * 0.25 * math.sqrt(_t(FINAL) / closes))

    assert closes == 261  # 52 weeks of weekdays, and Monday 4 January
    _agrees(
        valued,
        1000 * _discount(MATURITY) * _touches(ONE, 100, moved, True, _t(FINAL)),
        tolerance=2.0,
    )


def test_a_baskets_barrier_is_its_independent_members_own() -> None:
    chances = [_touches(ONE, 100, 0.7, True, _t(FINAL)), _touches(TWO, 50, 0.7, True, _t(FINAL))]
    both = _value(
        _note(barrier=_barrier("0.7"), underlying=_basket(WORST)),
        ONE,
        TWO,
        correlation=_joint(0.0),
        touched=False,
        step_days=400,
    )
    neither = (1 - chances[0]) * (1 - chances[1])

    _agrees(both, 1000 * _discount(MATURITY) * (1 - neither))


def test_a_touched_barrier_redeems_its_payoff_and_an_untouched_one_the_notes_own() -> None:
    knocked_in = _pays(("0", "1", "0", "1"), ("1", None, "1", "0"))
    note = _note(PAR, _barrier("0.6", payoff=knocked_in, first=ANCHOR))
    in_already = _value(note, touched=True, step_days=30)
    outright = value_structured_note(_note(knocked_in), underlyings=[ONE], discount=_flat())
    _agrees(in_already, outright.valuation.value)
    # Its window behind it, untouched: par, whatever the last day brings.
    ended = _note(PAR, _barrier("0.6", payoff=NOTHING, first=ANCHOR, last=ANCHOR))
    safe = _value(ended, touched=False, step_days=30)
    assert safe.valuation.value == pytest.approx(1000 * _discount(MATURITY), rel=1e-12)
    assert safe.standard_error == pytest.approx(0.0, abs=1e-9)
    # A knock-in is worth no more than par and no less than the payoff it may leave.
    may = _value(replace(note, barrier=_barrier("0.6", payoff=knocked_in)), touched=False,
                 step_days=30)  # fmt: skip
    assert outright.valuation.value < may.valuation.value < 1000 * _discount(MATURITY)


# --- what has been observed ------------------------------------------------------------------


def test_observations_already_made_leave_nothing_to_chance() -> None:
    called = NoteAutocall(date(2025, 12, 31), date(2026, 1, 5), D("1.05"), D("1.02"))
    coupon = NoteCoupon(date(2025, 12, 31), date(2026, 1, 5), D("0.03"), D("0.8"))
    issued = _note(PAR, coupons=(coupon,), autocalls=(called,), struck=date(2025, 6, 2))
    seen = {date(2025, 6, 2): D("80"), date(2025, 12, 31): D("90")}
    model = replace(ONE, fixings=seen)
    valued = _value(issued, model)
    paid = math.exp(-RATE * 3 / 365)

    # At 90 on 80 it was called at 112.5%: 102 and a coupon of 30, both on Monday the 5th.
    assert dict(valued.valuation.legs) == pytest.approx(
        {"coupons": 30 * paid, "early_redemption": 1020 * paid, "redemption": 0.0}, rel=1e-12
    )
    assert valued.standard_error == 0.0
    with pytest.raises(RatesInputError, match="2025-12-31, an observation, is not supplied"):
        _value(issued, replace(ONE, fixings={date(2025, 6, 2): D("80")}))
    # Its last observation made and its payment still to come: the performance is known.
    late = FINAL + timedelta(days=1)
    settled = value_structured_note(
        _note(LINEAR),
        underlyings=[replace(ONE, fixings={FINAL: D("120")})],
        discount=_flat(anchor=late),
    )
    assert settled.valuation.value == pytest.approx(1200 * math.exp(-RATE / 365), rel=1e-12)


# --- risk --------------------------------------------------------------------------------------


def test_a_closed_forms_sensitivities_are_its_derivatives() -> None:
    # A bond, and 0.8 of a call struck at the initial level.
    note = _note(_pays(("0", "1", "1", "0"), ("1", None, "0.2", "0.8")))
    risk = structured_note_sensitivities(
        note,
        spot_move=0.001,
        volatility_move=0.0001,
        rate_move=0.00001,
        underlyings=[ONE],
        discount=_flat(),
    )
    t, sigma, q = _t(FINAL), 0.25, 0.01
    d1 = (RATE - q + sigma * sigma / 2) * t / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    paid, lag = _discount(MATURITY), _t(MATURITY) - t
    density = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
    forward = _forward(ONE, 100)
    call = forward * normal_cdf(d1) - normal_cdf(d2)

    assert risk.deltas[0][0] == risk.vegas[0][0] == "ONE"
    assert risk.deltas[0][1] == pytest.approx(
        1000 * 0.8 * paid * forward * normal_cdf(d1) / 100, rel=1e-5
    )
    assert risk.vegas[0][1] == pytest.approx(
        1000 * 0.8 * paid * forward * density * math.sqrt(t), rel=1e-5
    )
    # The rate discounts everything to maturity, and lifts the forward to the final day.
    rho = -1000 * _t(MATURITY) * paid * (1 + 0.8 * call)
    rho += 1000 * 0.8 * paid * t * forward * normal_cdf(d1)
    assert lag > 0 and risk.rho == pytest.approx(rho, rel=1e-5)


def test_a_simulated_notes_deltas_are_read_on_one_set_of_paths() -> None:
    risk = structured_note_sensitivities(
        _note(LINEAR, underlying=_basket(WEIGHTED, "3", "1")),
        spot_move=0.01,
        volatility_move=0.01,
        rate_move=0.0001,
        underlyings=[ONE, TWO],
        discount=_flat(),
        correlation=_joint(0.4),
        paths=PATHS,
        seed=11,
    )
    paid = 1000 * _discount(MATURITY)

    # A linear payoff's delta is its forward's: a few thousand paths know it to a percent or
    # two, where two values drawn apart would differ by more than the move does.
    assert dict(risk.deltas)["ONE"] == pytest.approx(
        paid * 0.75 * _forward(ONE, 100) / 100, rel=0.02
    )
    assert dict(risk.deltas)["TWO"] == pytest.approx(
        paid * 0.25 * _forward(TWO, 50) / 47.5, rel=0.03
    )


def test_a_sensitivity_needs_a_move_it_can_make() -> None:
    moves = {"spot_move": 0.01, "volatility_move": 0.01, "rate_move": 0.0001}
    for change, message in (
        ({"spot_move": 0.0}, "A spot move is positive"),
        ({"rate_move": -0.1}, "A rate move is positive"),
        ({"spot_move": 1.0}, "under one"),
        ({"volatility_move": 0.25}, "volatility is positive"),
    ):
        stated: dict[str, Any] = {**moves, **change}
        with pytest.raises(RatesInputError, match=message):
            structured_note_sensitivities(
                _note(LINEAR), underlyings=[ONE], discount=_flat(), **stated
            )


# --- what is refused ------------------------------------------------------------------------------


def test_a_basket_is_valued_from_every_members_model_and_their_correlation() -> None:
    note = _note(LINEAR, underlying=_basket(WORST))
    with pytest.raises(RatesInputError, match="ONE, TWO, in that order"):
        _value(note, TWO, ONE, correlation=_joint(0.1))
    with pytest.raises(RatesInputError, match="models given are of ONE"):
        _value(note, ONE, correlation=_joint(0.1))
    with pytest.raises(RatesInputError, match="states their correlation"):
        _value(note, ONE, TWO)
    with pytest.raises(RatesInputError, match="states their correlation"):
        _value(_note(LINEAR), ONE, correlation=((1.0,),))
    for matrix, message in (
        (((1.0, 0.1),), "2 rows of 2"),
        (((1.0, 0.1), (0.2, 1.0)), "symmetric"),
        (((0.9, 0.1), (0.1, 1.0)), "ones on its diagonal"),
        (((1.0, 1.0), (1.0, 1.0)), "not a joint model's"),
        (((1.0, -1.5), (-1.5, 1.0)), "not a joint model's"),
    ):
        with pytest.raises(RatesInputError, match=message):
            _value(note, ONE, TWO, correlation=matrix)
    with pytest.raises(RatesInputError, match="ONE's volatility is positive"):
        replace(ONE, volatility=0.0)
    with pytest.raises(RatesInputError, match="ONE's spot is a positive Decimal"):
        replace(ONE, spot=D(0))


def test_a_barrier_is_valued_from_what_its_observation_needs_and_nothing_else() -> None:
    watched = _note(barrier=_barrier("0.8"))
    closes = _note(barrier=_barrier("0.8", DOWN, CLOSE))
    with pytest.raises(RatesInputError, match="whether it had been touched"):
        _value(watched, step_days=30)
    with pytest.raises(RatesInputError, match="cannot have been touched"):
        _value(watched, touched=True, step_days=30)
    for terms, inputs in (
        (watched, {}),
        (watched, {"step_days": 30, "calendars": CALENDARS}),
        (closes, {}),
        (closes, {"step_days": 30, "calendars": CALENDARS}),
    ):
        with pytest.raises(RatesInputError, match="with step_days"):
            _value(terms, touched=False, **inputs)
    with pytest.raises(RatesInputError, match="step_days is an integer"):
        _value(watched, touched=False, step_days=0)
    with pytest.raises(RatesInputError, match="no touch, calendars or step"):
        _value(_note(LINEAR), touched=False, paths=None, seed=None)
    with pytest.raises(RatesInputError, match="no calendar"):
        _value(closes, touched=False, calendars={})
    with pytest.raises(RatesInputError, match="from stated paths and seed"):
        _value(watched, touched=False, step_days=30, paths=None, seed=None)


def test_a_barrier_that_a_days_ranges_cannot_decide_is_refused() -> None:
    for performance, direction in ((WORST, UP), (BEST, DOWN), (WEIGHTED, DOWN), (WEIGHTED, UP)):
        basket = _basket(performance, *(("1", "1") if performance is WEIGHTED else ()))
        with pytest.raises(RatesInputError, match="cannot be observed continuously"):
            _note(barrier=_barrier("1", direction), underlying=basket)
        # Each day's closes do decide it.
        _note(barrier=_barrier("1", direction, CLOSE), underlying=basket)


def test_terms_that_cannot_be_a_basket_or_a_barrier_are_refused() -> None:
    member = BasketMember("ONE", D(1))
    with pytest.raises(RatesInputError, match="two BasketMember values or more"):
        NoteBasket((member,), WORST)
    with pytest.raises(RatesInputError, match="names a member twice"):
        NoteBasket((member, member), WORST)
    with pytest.raises(RatesInputError, match="states its weight"):
        NoteBasket((BasketMember("ONE", D(1), D(1)), BasketMember("TWO", D(1))), WEIGHTED)
    with pytest.raises(RatesInputError, match="reads no weight"):
        _basket(BEST, "1", "1")
    with pytest.raises(RatesInputError, match="on its BasketMember"):
        replace(_note(LINEAR, underlying=_basket(WORST)), initial=D(100))
    with pytest.raises(RatesInputError, match="not inside it"):
        _note(barrier=_barrier("0.8", last=MATURITY))
    with pytest.raises(RatesInputError, match="not back to"):
        _barrier("0.8", first=FINAL, last=ANCHOR)
    with pytest.raises(RatesInputError, match="A note barrier's payoff covers"):
        _barrier("0.8", payoff=_pays(("0.5", None, "1", "0")))
    with pytest.raises(RatesInputError, match="has none to touch"):
        _note(LINEAR).redemption(D(1), touched=True)


# --- identity and persistence --------------------------------------------------------------


def test_two_notes_are_two_problems_however_alike_their_inputs() -> None:
    # The defect this guards against: the key named the inputs and not the terms, so a note
    # redeeming twice another's par had the other's identity (W22, before v4.4.0's release).
    def key(terms: StructuredNoteTerms, *models: UnderlyingModel, **inputs: Any) -> str:
        return _value(terms, *models, **(inputs | {"paths": 20})).valuation.valuation_id

    double = _pays(("0", None, "2", "0"))
    plain = [
        value_structured_note(_note(payoff), underlyings=[ONE], discount=_flat())
        for payoff in (PAR, double)
    ]
    assert plain[0].valuation.valuation_id != plain[1].valuation.valuation_id
    basket = _note(LINEAR, underlying=_basket(WORST))
    keys = [
        key(basket, ONE, TWO, correlation=_joint(0.1)),
        key(basket, ONE, TWO, correlation=_joint(0.2)),
        key(_note(LINEAR, underlying=_basket(BEST)), ONE, TWO, correlation=_joint(0.1)),
        key(_note(barrier=_barrier("0.8")), touched=False, step_days=30),
        key(_note(barrier=_barrier("0.8")), touched=False, step_days=60),
        key(_note(barrier=_barrier("0.8", first=ANCHOR)), touched=False, step_days=30),
        key(_note(barrier=_barrier("0.8", first=ANCHOR)), touched=True, step_days=30),
        key(_note(barrier=_barrier("0.8", DOWN, CLOSE)), touched=False, calendars=CALENDARS),
    ]
    assert len(set(keys)) == len(keys)
    again = key(basket, ONE, TWO, correlation=_joint(0.1))
    assert again == keys[0]


@pytest.mark.parametrize(
    "terms",
    [
        _note(LINEAR, underlying=_basket(WORST)),
        _note(LINEAR, underlying=_basket(WEIGHTED, "3", "1")),
        _note(PAR, _barrier("0.7", payoff=_pays(("0", "1", "0", "1"), ("1", None, "1", "0")))),
        _note(PAR, _barrier("1.2", UP, CLOSE), _basket(WORST)),
        _note(
            PAR,
            _barrier("1.5", UP),
            NoteBasket((BasketMember("A", None), BasketMember("B", None)), BEST),
        ),
    ],
    ids=["worst", "weighted", "knock-in", "closes", "unstruck"],
)
def test_a_notes_terms_round_trip_through_json(terms: StructuredNoteTerms) -> None:
    written = json.dumps(rates_terms_to_primitives(terms))
    assert rates_terms_from_primitives(json.loads(written)) == terms


def test_a_note_on_one_underlying_is_written_as_it_was() -> None:
    written = rates_terms_to_primitives(_note(LINEAR))
    assert (written["underlying"], written["initial"]) == ("ONE", "100")
    assert "basket" not in written and "barrier" not in written
    both = {**written, **{"basket": rates_terms_to_primitives(
        _note(LINEAR, underlying=_basket(WORST)))["basket"]}}  # fmt: skip
    with pytest.raises(RatesInputError, match="this one states both"):
        rates_terms_from_primitives(both)


def test_a_performance_and_a_redemption_are_exact_whatever_context_the_caller_is_in() -> None:
    basket = _note(LINEAR, underlying=_basket(WEIGHTED, "3", "1"))
    levels = [D("1.000000001"), D("0.900000001")]
    stated = basket.performance(levels), basket.redemption(D("1.23456789"))
    with localcontext() as context:
        context.prec = 3
        assert (basket.performance(levels), basket.redemption(D("1.23456789"))) == stated
    assert stated == (D("0.975000001"), D("1.23456789"))
