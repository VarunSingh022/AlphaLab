"""A contract on realized variance has a value on every day of it (V45-F34, ADR-0114).

What has been realized is worked out by hand. What is implied of the rest is held to three things
that know nothing of how it is found: a flat smile, whose variance is its own; Gatheral's integral
over ``d2``, for a smile that is not flat; and Heston's model, whose expected variance is a formula,
read back from the options the model itself prices.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

import pytest

from alphalab.options import (
    FUTURES_CARRY,
    ExerciseStyle,
    FairVariance,
    OptionContract,
    OptionInputError,
    OptionType,
    TotalVarianceSmile,
    VarianceConvention,
    fair_variance,
    implied_volatility,
    realized_variance,
    strip_variance,
    variance_swap_value,
)
from alphalab.options.models import (
    HestonParameters,
    KronrodPanels,
    SviParameters,
    heston_price,
)

DAILY = VarianceConvention(252, 3)


@dataclass(frozen=True)
class Flat:
    volatility: float
    years: float

    def total_variance(self, log_moneyness: float) -> float:
        return self.volatility**2 * self.years


def test_what_is_realized_is_counted_as_the_contract_says() -> None:
    """100, 101, 99, 102: three returns of 0.995%, -2.000% and 2.985%, squared and summed."""

    prices = [100.0, 101.0, 99.0, 102.0]
    returns = [math.log(1.01), math.log(99 / 101), math.log(102 / 99)]
    total = sum(r * r for r in returns)
    assert realized_variance(prices, DAILY) == pytest.approx(total * 252 / 3, rel=1e-15)
    # Part way it is the part that is certain, over the three the contract is for.
    assert realized_variance(prices[:2], DAILY) == pytest.approx(returns[0] ** 2 * 84, rel=1e-15)
    assert realized_variance(prices[:1], DAILY) == 0.0
    mean = sum(returns) / 3
    sample = VarianceConvention(252, 3, subtracts_mean=True)
    assert realized_variance(prices, sample) == pytest.approx(
        sum((r - mean) ** 2 for r in returns) * 84, rel=1e-13
    )


@pytest.mark.parametrize(("volatility", "years"), [(0.08, 0.02), (0.2, 0.25), (0.6, 2.0)])
def test_a_flat_smiles_fair_variance_is_its_own(volatility: float, years: float) -> None:
    wide = 8.0 * volatility * math.sqrt(years)
    fair = fair_variance(Flat(volatility, years), years, wings=(-wide, wide), steps=1_000)
    assert fair.rate == pytest.approx(volatility**2, rel=1e-9)
    assert fair.total == pytest.approx(volatility**2 * years, rel=1e-9)
    assert fair.wings == (-wide, wide)


SVI = SviParameters(a=0.012, b=0.10, rho=-0.55, m=0.02, sigma=0.15)


def test_a_skewed_smiles_is_gatherals_integral_over_d2() -> None:
    """``E[w] = integral of n(z) w(z) dz``, ``z = -k / sqrt(w) - sqrt(w) / 2``: no option in it."""

    fair = fair_variance(SVI, 0.5, wings=(-12.0, 12.0), steps=6_000)
    steps, low, high, total = 100_000, -12.0, 12.0, 0.0
    before = None
    for n in range(steps + 1):
        k = low + (high - low) * n / steps
        w = SVI.total_variance(k)
        z = -k / math.sqrt(w) - 0.5 * math.sqrt(w)
        here = (z, math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi) * w)
        if before is not None:
            total += 0.5 * (here[1] + before[1]) * (before[0] - here[0])
        before = here
    assert fair.total == pytest.approx(total, rel=1e-6)
    at_the_money = SVI.total_variance(0.0)
    assert fair.total > at_the_money  # a skew is worth something


def test_hestons_expected_variance_is_read_back_from_its_own_options() -> None:
    """``theta + (v0 - theta)(1 - exp(-kappa T)) / (kappa T)``: 0.0436 a year here."""

    kappa, theta, xi, rho, v0, years = 2.0, 0.05, 0.4, -0.6, 0.03, 0.5
    held = HestonParameters(kappa=kappa, theta=theta, xi=xi, rho=rho, v0=v0)
    expected = theta + (v0 - theta) * (1 - math.exp(-kappa * years)) / (kappa * years)
    now, expiry = 0.0, years * 365.25 * 86400

    @dataclass(frozen=True)
    class FromPrices:
        def total_variance(self, log_moneyness: float) -> float:
            strike = 100.0 * math.exp(log_moneyness)
            kind = OptionType.CALL if log_moneyness >= 0 else OptionType.PUT
            price = heston_price(
                kind, held, spot=100.0, strike=strike, maturity=years, rate=0.0, dividend=0.0,
                quadrature=KronrodPanels(400),
            )  # fmt: skip
            contract = OptionContract(
                "X", Decimal(repr(strike)), expiry, kind, ExerciseStyle.EUROPEAN, 1
            )
            found = implied_volatility(
                contract, Decimal(repr(price)), Decimal(100), 0.0, now, carry=FUTURES_CARRY
            )
            return found.value**2 * years

    fair = fair_variance(FromPrices(), years, wings=(-1.2, 0.6), steps=50)
    assert fair.rate == pytest.approx(expected, rel=2e-4)


def _strip(volatility: float, years: float, rate: float, step: float) -> list[tuple[float, float]]:
    """Out-of-the-money prices on a flat smile, every ``step`` from 20 to 260, at 100.7 forward."""

    smile, quotes = Flat(volatility, years), []
    forward, turn = 100.7, math.floor(100.7 / step) * step
    deviation = math.sqrt(smile.total_variance(0.0))
    for n in range(1, round(240 / step) + 1):
        strike = 20 + step * n
        d1 = math.log(forward / strike) / deviation + 0.5 * deviation
        call = forward * _cdf(d1) - strike * _cdf(d1 - deviation)
        put = call - forward + strike
        out = 0.5 * (call + put) if strike == turn else put if strike < turn else call
        quotes.append((float(strike), max(math.exp(-rate * years) * out, 0.0)))
    return quotes


def _cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2))


def test_a_venues_strikes_say_the_same_the_closer_they_are() -> None:
    years, rate = 30 / 365, 0.04
    discount = math.exp(-rate * years)
    errors = []
    for step in (5.0, 2.5, 1.25):
        fair = strip_variance(
            list(reversed(_strip(0.2, years, rate, step))), forward=100.7, years=years,
            discount=discount,
        )  # fmt: skip
        errors.append(abs(fair.rate - 0.04))
    # Strikes twice as close are four times as near: the rule is a trapezium between them.
    assert errors[0] / errors[1] == pytest.approx(4.0, rel=0.15)
    assert errors[1] / errors[2] == pytest.approx(4.0, rel=0.05)
    assert errors[2] < 0.04 * 0.01
    assert fair.wings == pytest.approx((math.log(21.25 / 100.7), math.log(260 / 100.7)), rel=1e-12)


def test_a_swap_goes_from_what_is_implied_to_what_was_realized() -> None:
    convention = VarianceConvention(252, 63)
    implied = fair_variance(Flat(0.2, 0.25), 0.25, wings=(-0.8, 0.8), steps=200)
    # Struck at what the smile implies it is worth nothing: 0.25 of a year is 63 of 252 days.
    start = variance_swap_value(strike=implied.rate, observed=[100.0], remaining=implied,
                                convention=convention, discount=0.99)  # fmt: skip
    assert start == pytest.approx(0.0, abs=1e-15)
    # A day that moves by five hundredths is worth what it adds, over what was expected of it.
    moved = 100 * math.exp(0.05)
    rest = FairVariance(0.04 * 62 / 252, 62 / 252, (-0.8, 0.8))
    after = variance_swap_value(strike=0.04, observed=[100.0, moved], remaining=rest,
                                convention=convention, discount=0.99)  # fmt: skip
    assert after == pytest.approx(0.99 * (0.05**2 * 4 - 0.04 / 63), rel=1e-12)
    prices = [100 * math.exp(0.01 * (n % 2)) for n in range(64)]
    end = variance_swap_value(strike=0.04, observed=prices, remaining=None,
                              convention=convention, discount=1.0)  # fmt: skip
    assert end == pytest.approx(0.01**2 * 252 - 0.04, rel=1e-12)


def test_what_is_no_variance_is_refused() -> None:
    assert isinstance(SVI, TotalVarianceSmile)
    with pytest.raises(OptionInputError, match="over 3 returns, and 4"):
        realized_variance([1.0, 1.0, 1.0, 1.0, 1.0], DAILY)
    with pytest.raises(OptionInputError, match="above zero"):
        realized_variance([1.0, 0.0], DAILY)
    with pytest.raises(OptionInputError, match="there is none"):
        realized_variance([], DAILY)
    with pytest.raises(OptionInputError, match="known when there are that many"):
        realized_variance([1.0, 1.1], VarianceConvention(252, 3, subtracts_mean=True))
    for damage in ((0, 3), (252, 0), (252, 3.0)):
        with pytest.raises(OptionInputError):
            VarianceConvention(*damage)
    for wings, steps, why in (((0.1, 0.5), 10, "either side"), ((-0.5, 0.5), 7, "even")):
        with pytest.raises(OptionInputError, match=why):
            fair_variance(SVI, 1.0, wings=wings, steps=steps)
    with pytest.raises(OptionInputError, match="low, high"):
        fair_variance(SVI, 1.0, wings=(-0.5,), steps=10)  # type: ignore[arg-type]
    with pytest.raises(OptionInputError, match="states a total_variance"):
        fair_variance(0.04, 1.0, wings=(-1.0, 1.0), steps=10)  # type: ignore[arg-type]

    class Broken:
        def total_variance(self, log_moneyness: float) -> float:
            return -0.01

    with pytest.raises(OptionInputError, match="never negative"):
        fair_variance(Broken(), 1.0, wings=(-1.0, 1.0), steps=10)
    for quotes, why in (
        ([(90.0, 1.0), (110.0, 1.0)], "three strikes"),
        ([(90.0, 1.0), (90.0, 1.0), (95.0, 2.0)], "each once"),
        ([(90.0, 1.0), (95.0, -1.0), (105.0, 1.0)], "never below zero"),
        ([(101.0, 1.0), (105.0, 1.0), (110.0, 1.0)], "at or below the forward"),
        ([(90.0, 0.0), (95.0, 0.0), (105.0, 0.0)], "imply no variance"),
    ):
        with pytest.raises(OptionInputError, match=why):
            strip_variance(quotes, forward=100.0, years=0.1, discount=1.0)
    fair = FairVariance(0.01, 0.25, (-1.0, 1.0))
    for observed, remaining in (([1.0], None), ([1.0, 1.0, 1.0, 1.0], fair)):
        with pytest.raises(OptionInputError, match="are to come"):
            variance_swap_value(strike=0.04, observed=observed, remaining=remaining,
                                convention=DAILY, discount=1.0)  # fmt: skip
