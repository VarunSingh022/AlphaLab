"""Any payoff of a path has a price (V45-F22, ADR-0112).

A digital and a geometric average have closed forms, and are held to them. Whatever has none is
held to what must be true of it on every path, so that the same seed shows it to the last digit:
a lookback struck at a price already seen is one that floats and the distance between, and an
arithmetic average is never less than a geometric one. And the caller's own payoff is priced as
any other is, which is what the rest of them are.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from alphalab.common.statistics import normal_cdf
from alphalab.options import OptionInputError, OptionType
from alphalab.options.models import (
    AverageOf,
    AveragePayoff,
    BarrierKind,
    BarrierPayoff,
    DigitalPayoff,
    EuropeanPayoff,
    GbmDynamics,
    HestonDynamics,
    HestonScheme,
    LookbackPayoff,
    MonteCarloPrice,
    PathPayoff,
    monte_carlo_price,
)

CALL, PUT = OptionType.CALL, OptionType.PUT
SPOT, YEARS, RATE, YIELD, SIGMA = 100.0, 0.5, 0.05, 0.02, 0.25
GBM = GbmDynamics(RATE, YIELD, SIGMA)
HESTON = HestonDynamics(RATE, YIELD, 1.5, 0.05, 0.6, -0.5, 0.06, HestonScheme.FULL_TRUNCATION_EULER)
type Payoff = EuropeanPayoff | BarrierPayoff | PathPayoff


def _price(
    payoff: Payoff, *, steps: int = 12, paths: int = 4_000, seed: int = 11,
    dynamics: GbmDynamics | HestonDynamics = GBM,
) -> MonteCarloPrice:  # fmt: skip
    return monte_carlo_price(
        payoff, dynamics, spot=SPOT, maturity=YEARS, steps=steps, paths=paths, seed=seed
    )


def _within(price: MonteCarloPrice, closed: float, errors: float = 3.5) -> None:
    assert abs(price.value - closed) < errors * price.standard_error, (price, closed)


@pytest.mark.parametrize("kind", OptionType)
def test_a_digital_is_worth_the_chance_of_its_amount(kind: OptionType) -> None:
    drift = (RATE - YIELD - 0.5 * SIGMA**2) * YEARS
    beyond = (math.log(SPOT / 105.0) + drift) / (SIGMA * math.sqrt(YEARS))
    chance = normal_cdf(beyond if kind is CALL else -beyond)
    price = _price(DigitalPayoff(kind, 105.0, 10.0), steps=1, paths=20_000)
    _within(price, 10.0 * math.exp(-RATE * YEARS) * chance)


@pytest.mark.parametrize("strike", [90.0, 100.0, 115.0])
@pytest.mark.parametrize("kind", OptionType)
def test_a_geometric_average_is_lognormal_and_has_its_formula(
    kind: OptionType, strike: float
) -> None:
    """The mean logarithm of ``n`` even steps: its mean and variance are sums of the steps'."""

    n = 6
    dt = YEARS / n
    mean = math.log(SPOT) + (RATE - YIELD - 0.5 * SIGMA**2) * dt * (n + 1) / 2
    variance = SIGMA**2 * dt * (n + 1) * (2 * n + 1) / (6 * n)
    deviation = math.sqrt(variance)
    d2 = (mean - math.log(strike)) / deviation
    forward = math.exp(mean + 0.5 * variance)
    sign = 1.0 if kind is CALL else -1.0
    closed = math.exp(-RATE * YEARS) * sign * (
        forward * normal_cdf(sign * (d2 + deviation)) - strike * normal_cdf(sign * d2)
    )  # fmt: skip
    _within(_price(AveragePayoff(kind, strike, AverageOf.GEOMETRIC), steps=n), closed)


@pytest.mark.parametrize("dynamics", [GBM, HESTON])
def test_an_arithmetic_average_is_the_higher_of_the_two_and_its_forward_is_the_mean_forward(
    dynamics: GbmDynamics | HestonDynamics,
) -> None:
    for strike in (80.0, 100.0, 120.0):
        above, below = (
            _price(AveragePayoff(CALL, strike, of), dynamics=dynamics)
            for of in (AverageOf.ARITHMETIC, AverageOf.GEOMETRIC)
        )
        assert above.value > below.value
        put = _price(AveragePayoff(PUT, strike, AverageOf.ARITHMETIC), dynamics=dynamics)
        # A call less a put is the average less the strike, on every path.
        whole = _price(AveragePayoff(CALL, 1e-9, AverageOf.ARITHMETIC), dynamics=dynamics)
        discount = math.exp(-RATE * YEARS)
        assert above.value - put.value == pytest.approx(whole.value - discount * strike, abs=1e-9)
        forwards = [SPOT * math.exp((RATE - YIELD) * YEARS * n / 12) for n in range(1, 13)]
        _within(whole, discount * math.fsum(forwards) / 12)


def test_an_average_begins_at_the_step_it_says_and_may_be_the_strike() -> None:
    """Over the last step alone it is the price at maturity, so it pays what a European does."""

    last = _price(AveragePayoff(CALL, 100.0, AverageOf.ARITHMETIC, first=12))
    assert last.value == _price(EuropeanPayoff(CALL, 100.0)).value
    assert _price(AveragePayoff(CALL, None, AverageOf.ARITHMETIC, first=12)).value == 0.0
    path = (100.0, 90.0, 120.0, 111.0)
    assert AveragePayoff(CALL, None, AverageOf.ARITHMETIC).pays(path) == 111.0 - 107.0
    assert AveragePayoff(PUT, 110.0, AverageOf.ARITHMETIC, first=2).pays(path) == 0.0
    geometric = AveragePayoff(CALL, 100.0, AverageOf.GEOMETRIC).pays((100.0, 80.0, 180.0))
    assert geometric == pytest.approx(120.0 - 100.0, rel=1e-12)


def test_a_lookback_struck_at_the_start_is_one_that_floats_and_the_distance_between() -> None:
    """``max - K`` is ``(max - S) + (S - K)`` wherever ``K`` has been reached."""

    path = (100.0, 90.0, 120.0, 111.0)
    assert LookbackPayoff(CALL, 100.0).pays(path) == 20.0
    assert LookbackPayoff(PUT, 100.0).pays(path) == 10.0
    assert LookbackPayoff(CALL, None).pays(path) == 21.0
    assert LookbackPayoff(PUT, None).pays(path) == 9.0
    whole = _price(EuropeanPayoff(CALL, 1e-9)).value
    discount = math.exp(-RATE * YEARS)
    struck, floats = _price(LookbackPayoff(CALL, SPOT)), _price(LookbackPayoff(PUT, None))
    assert struck.value - floats.value == pytest.approx(whole - discount * SPOT, abs=1e-9)
    # With one step the highest there was is the start or the end, and it is a European call.
    assert _price(LookbackPayoff(CALL, SPOT), steps=1, seed=5).value == pytest.approx(
        _price(EuropeanPayoff(CALL, SPOT), steps=1, seed=5).value, abs=1e-12
    )


@dataclass(frozen=True)
class _WorstOfItsMonths:
    """The caller's own: a coupon if no step's end is below the floor, and its fall if one is."""

    floor: float
    coupon: float

    def pays(self, path: Sequence[float]) -> float:
        worst = min(path[1:])
        return self.coupon if worst >= self.floor else worst - self.floor

    def canonical(self) -> str:
        return f"worst-of-its-months {self.floor!r} {self.coupon!r}"


def test_a_payoff_of_the_callers_own_is_priced_as_any_other_is() -> None:
    """It is two that are there: a digital that dies at the floor, and the fall below it."""

    mine = _WorstOfItsMonths(85.0, 4.0)
    assert isinstance(mine, PathPayoff)
    price = _price(mine, dynamics=HESTON)
    fall = _price(LookbackPayoff(PUT, 85.0), dynamics=HESTON)

    @dataclass(frozen=True)
    class Held:
        def pays(self, path: Sequence[float]) -> float:
            return 4.0 if min(path) >= 85.0 else 0.0

        def canonical(self) -> str:
            return "held"

    assert price.value == pytest.approx(
        _price(Held(), dynamics=HESTON).value - fall.value, abs=1e-12
    )
    assert price.price_id != _price(_WorstOfItsMonths(85.0, 5.0), dynamics=HESTON).price_id
    assert price == _price(mine, dynamics=HESTON)


def test_each_payoff_names_every_term_it_is_worth_something_by() -> None:
    payoffs: list[PathPayoff] = [
        AveragePayoff(CALL, 100.0, AverageOf.ARITHMETIC),
        AveragePayoff(PUT, 100.0, AverageOf.ARITHMETIC),
        AveragePayoff(CALL, 101.0, AverageOf.ARITHMETIC),
        AveragePayoff(CALL, None, AverageOf.ARITHMETIC),
        AveragePayoff(CALL, 100.0, AverageOf.GEOMETRIC),
        AveragePayoff(CALL, 100.0, AverageOf.ARITHMETIC, first=2),
        DigitalPayoff(CALL, 100.0, 1.0),
        DigitalPayoff(PUT, 100.0, 1.0),
        DigitalPayoff(CALL, 101.0, 1.0),
        DigitalPayoff(CALL, 100.0, 2.0),
        LookbackPayoff(CALL, 100.0),
        LookbackPayoff(PUT, 100.0),
        LookbackPayoff(CALL, None),
    ]
    assert len({payoff.canonical() for payoff in payoffs}) == len(payoffs)
    assert len({_price(payoff, paths=2).price_id for payoff in payoffs}) == len(payoffs)
    assert all(isinstance(json.loads(payoff.canonical()), dict) for payoff in payoffs)


def test_what_is_no_payoff_is_refused() -> None:
    class Nothing(_WorstOfItsMonths):
        def pays(self, path: Sequence[float]) -> float:
            return math.nan

    class TwoLines(_WorstOfItsMonths):
        def canonical(self) -> str:
            return "a\nb"

    with pytest.raises(OptionInputError, match="What a path pays"):
        _price(Nothing(1.0, 1.0))
    with pytest.raises(OptionInputError, match="one line of text"):
        _price(TwoLines(1.0, 1.0))
    with pytest.raises(OptionInputError, match="a BarrierPayoff or a PathPayoff"):
        _price("a call")  # type: ignore[arg-type]
    with pytest.raises(OptionInputError, match="none of the 12 taken"):
        _price(AveragePayoff(CALL, 100.0, AverageOf.ARITHMETIC, first=13))
    with pytest.raises(OptionInputError, match="AverageOf"):
        AveragePayoff(CALL, 100.0, "arithmetic")  # type: ignore[arg-type]
    with pytest.raises(OptionInputError, match="OptionType"):
        DigitalPayoff("call", 100.0, 1.0)  # type: ignore[arg-type]
    with pytest.raises(OptionInputError, match="must be positive"):
        DigitalPayoff(CALL, 100.0, 0.0)
    with pytest.raises(OptionInputError, match="must be positive"):
        LookbackPayoff(CALL, 0.0)


def test_a_barrier_that_is_and_one_that_is_not_crossed_are_the_european_between_them() -> None:
    for kinds, barrier in (
        ((BarrierKind.UP_AND_OUT, BarrierKind.UP_AND_IN), 120.0),
        ((BarrierKind.DOWN_AND_OUT, BarrierKind.DOWN_AND_IN), 90.0),
    ):
        parts = [_price(BarrierPayoff(CALL, 100.0, barrier, kind)).value for kind in kinds]
        assert sum(parts) == pytest.approx(_price(EuropeanPayoff(CALL, 100.0)).value, abs=1e-12)
