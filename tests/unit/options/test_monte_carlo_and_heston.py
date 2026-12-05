"""Monte Carlo under stated dynamics, the same bits on every host, and Heston (ADR-0066 s. 1, 3).

* **The fixed-order functions** are within a few units in the last place of
  the host's, and their bits are pinned here, so CI on Linux and on macOS
  holds them equal. The standard library's own normal quantile, compiled C,
  differs from them by a unit in the last place at some points: the reason
  they exist.
* **A price is its seed's.** A seed gives the same price and standard error
  bit for bit, pinned here for a GBM European and a Heston barrier; another
  seed gives another price.
* **Monte Carlo against closed forms**: under GBM against Black-Scholes, and
  under Heston against its semi-closed form, each within a few standard
  errors.
* **Barrier parity**: a knock-in and its knock-out sum to the vanilla, path by
  path, on one seed.
* **Local volatility on flat slices is GBM**: the same draws give the same
  price.
* **Heston's pricer** reproduces Fang and Oosterlee's COS-paper benchmark (2008)
  to 5e-8. Its characteristic function at ``-i`` is the forward. Calibration
  recovers its five parameters from its own prices across expiries.
"""

from __future__ import annotations

import math
import random
import statistics

import pytest

from alphalab.options.enums import OptionType
from alphalab.options.exceptions import OptionInputError
from alphalab.options.models import (
    BarrierKind,
    BarrierPayoff,
    EuropeanPayoff,
    FitStatus,
    GbmDynamics,
    HestonBounds,
    HestonDynamics,
    HestonParameters,
    HestonQuote,
    HestonQuotes,
    HestonScheme,
    KronrodPanels,
    LocalVolDynamics,
    SviParameters,
    SviSlice,
    checked_surface,
    fit_heston,
    heston_characteristic,
    heston_parameters,
    heston_price,
    monte_carlo_price,
)
from alphalab.options.models._fixed import fixed_exp, fixed_log, fixed_normal_quantile

CALL = EuropeanPayoff(OptionType.CALL, 100.0)
GBM = GbmDynamics(0.03, 0.01, 0.2)
HESTON = HestonDynamics(0.03, 0.01, 1.5, 0.04, 0.5, -0.7, 0.04, HestonScheme.FULL_TRUNCATION_EULER)
TRUE_HESTON = HestonParameters(1.5, 0.04, 0.5, -0.7, 0.04)


def black_scholes_call(
    spot: float, strike: float, rate: float, dividend: float, vol: float, years: float
) -> float:
    forward = spot * math.exp((rate - dividend) * years)
    d1 = (math.log(forward / strike) + 0.5 * vol * vol * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    normal = statistics.NormalDist()
    return math.exp(-rate * years) * (forward * normal.cdf(d1) - strike * normal.cdf(d2))


def test_the_fixed_order_functions_are_the_hosts_within_a_few_units_and_their_bits_are_pinned() -> (
    None
):
    draws = random.Random(66)
    for _ in range(20000):
        x = (draws.random() - 0.5) * 80.0
        assert fixed_exp(x) == pytest.approx(math.exp(x), rel=4e-16)
        y = math.exp((draws.random() - 0.5) * 100.0)
        assert fixed_log(y) == pytest.approx(math.log(y), rel=6e-16, abs=1e-300)
        p = draws.random()
        if 0.0 < p < 1.0:
            # The standard library's is compiled C, which may fuse a multiply and an
            # add: within a unit or two in the last place, and not always the same bits.
            expected = statistics.NormalDist().inv_cdf(p)
            assert fixed_normal_quantile(p) == pytest.approx(expected, rel=2e-15, abs=1e-300)
    assert fixed_exp(0.5).hex() == "0x1.a61298e1e069cp+0"
    assert fixed_log(3.0).hex() == "0x1.193ea7aad030bp+0"
    assert fixed_normal_quantile(0.01).hex() == "-0x1.29c5c4630ff0ep+1"
    assert fixed_log(1.0) == 0.0 and fixed_exp(0.0) == 1.0


def test_a_price_is_its_seeds_the_same_bits_on_every_host() -> None:
    first = monte_carlo_price(
        CALL, GBM, spot=100.0, maturity=1.0, steps=4, paths=1000, seed=20261128
    )
    again = monte_carlo_price(
        CALL, GBM, spot=100.0, maturity=1.0, steps=4, paths=1000, seed=20261128
    )
    assert (first.value, first.standard_error) == (again.value, again.standard_error)
    assert first.value.hex() == "0x1.10543699129a0p+3"
    assert first.standard_error.hex() == "0x1.c01440deb122bp-2"
    assert first.price_id == again.price_id
    other = monte_carlo_price(CALL, GBM, spot=100.0, maturity=1.0, steps=4, paths=1000, seed=7)
    assert other.value != first.value and other.price_id != first.price_id
    barrier = BarrierPayoff(OptionType.PUT, 100.0, 80.0, BarrierKind.DOWN_AND_OUT)
    heston = monte_carlo_price(
        barrier, HESTON, spot=100.0, maturity=1.0, steps=12, paths=500, seed=20261128
    )
    assert heston.value.hex() == "0x1.78c2a81fd280ap+0"


class _Draws:
    """The pricer's normals rebuilt by hand: the fixed quantile of the seed's uniforms."""

    def __init__(self, seed: int) -> None:
        self._uniform = random.Random(seed).random

    def __call__(self) -> float:
        u = self._uniform()
        while u == 0.0:
            u = self._uniform()
        return fixed_normal_quantile(u)


def test_a_standard_error_is_the_paths_sample_deviation_over_their_root() -> None:
    # Two paths of one step from seed 2, both in the money, rebuilt by hand in the
    # pricer's arithmetic: their
    # mean is the price, and the standard error is their sample standard
    # deviation, over n - 1, divided by the root of n.
    draw, sigma, values = _Draws(2), GBM.volatility, []
    step_drift = (GBM.rate - GBM.dividend - 0.5 * sigma * sigma) * 1.0
    discount = fixed_exp(-GBM.rate * 1.0)
    for _ in range(2):
        x = fixed_log(100.0)
        x += step_drift + sigma * math.sqrt(1.0) * draw()
        price = fixed_exp(x)
        values.append(discount * (price - 100.0 if price > 100.0 else 0.0))
    mean = math.fsum(values) / 2
    deviation = math.fsum((value - mean) * (value - mean) for value in values) / (2 - 1)
    priced = monte_carlo_price(CALL, GBM, spot=100.0, maturity=1.0, steps=1, paths=2, seed=2)
    assert values[0] > 0.0 and values[1] > 0.0 and values[0] != values[1]
    assert priced.value == mean
    assert priced.standard_error == math.sqrt(deviation / 2)


def test_hestons_variance_is_truncated_at_nothing_not_reflected() -> None:
    # Two paths of two half-year steps under a volatility of variance high enough
    # to send a variance below nothing after the first step. Full truncation then
    # holds it at nothing in the second: rebuilt by hand, bit for bit.
    dynamics = HestonDynamics(
        0.03, 0.01, 1.0, 0.04, 3.0, -0.7, 0.01, HestonScheme.FULL_TRUNCATION_EULER
    )
    draw, dt, values, negative = _Draws(17), 0.5, [], 0
    drift, mix = dynamics.rate - dynamics.dividend, math.sqrt(1.0 - dynamics.rho * dynamics.rho)
    discount = fixed_exp(-dynamics.rate * 1.0)
    for _ in range(2):
        x, v = fixed_log(100.0), dynamics.v0
        for _ in range(2):
            first, second = draw(), draw()
            held = v if v > 0.0 else 0.0
            root = math.sqrt(held * dt)
            x += (drift - 0.5 * held) * dt + root * first
            v += dynamics.kappa * (dynamics.theta - held) * dt + dynamics.xi * root * (
                dynamics.rho * first + mix * second
            )
            negative += v < 0.0
        price = fixed_exp(x)
        values.append(discount * (price - 100.0 if price > 100.0 else 0.0))
    priced = monte_carlo_price(CALL, dynamics, spot=100.0, maturity=1.0, steps=2, paths=2, seed=17)
    assert negative > 0  # the truncation is exercised
    assert priced.value == math.fsum(values) / 2


def test_monte_carlo_under_gbm_agrees_with_black_scholes() -> None:
    priced = monte_carlo_price(CALL, GBM, spot=100.0, maturity=1.0, steps=1, paths=40000, seed=5)
    exact = black_scholes_call(100.0, 100.0, 0.03, 0.01, 0.2, 1.0)
    assert abs(priced.value - exact) < 3.0 * priced.standard_error


def test_a_knock_in_and_its_knock_out_sum_to_the_vanilla_on_one_seed() -> None:
    def price(payoff: EuropeanPayoff | BarrierPayoff) -> float:
        return monte_carlo_price(
            payoff, GBM, spot=100.0, maturity=1.0, steps=12, paths=4000, seed=9
        ).value

    vanilla = price(CALL)
    for out_kind, in_kind, level in (
        (BarrierKind.UP_AND_OUT, BarrierKind.UP_AND_IN, 125.0),
        (BarrierKind.DOWN_AND_OUT, BarrierKind.DOWN_AND_IN, 85.0),
    ):
        knocked_out = price(BarrierPayoff(OptionType.CALL, 100.0, level, out_kind))
        knocked_in = price(BarrierPayoff(OptionType.CALL, 100.0, level, in_kind))
        assert knocked_out + knocked_in == pytest.approx(vanilla, rel=1e-13)
        assert 0.0 < knocked_out < vanilla


def test_local_volatility_on_flat_slices_prices_as_gbm() -> None:
    flat = checked_surface(
        (
            SviSlice(0.5, SviParameters(0.02, 0.0, 0.0, 0.0, 0.1), "flat"),
            SviSlice(2.0, SviParameters(0.08, 0.0, 0.0, 0.0, 0.1), "flat"),
        ),
        tuple(i / 10 for i in range(-20, 21)),
    )
    local = monte_carlo_price(
        CALL,
        LocalVolDynamics(0.03, 0.01, flat),
        spot=100.0,
        maturity=1.0,
        steps=8,
        paths=2000,
        seed=3,
    )
    gbm = monte_carlo_price(
        CALL, GbmDynamics(0.03, 0.01, 0.2), spot=100.0, maturity=1.0, steps=8, paths=2000, seed=3
    )
    assert local.value == pytest.approx(gbm.value, rel=1e-12)
    with pytest.raises(OptionInputError, match="beyond the surface's last expiry"):
        monte_carlo_price(
            CALL,
            LocalVolDynamics(0.03, 0.01, flat),
            spot=100.0,
            maturity=3.0,
            steps=8,
            paths=10,
            seed=3,
        )


def test_hestons_pricer_reproduces_the_cos_benchmark_and_its_monte_carlo() -> None:
    # Fang and Oosterlee (2008): kappa 1.5768, theta 0.0398, xi 0.5751, rho -0.5711,
    # v0 0.0175, a year, at the money, no rates: 5.785155450.
    cos = HestonParameters(1.5768, 0.0398, 0.5751, -0.5711, 0.0175)
    benchmark = heston_price(
        OptionType.CALL,
        cos,
        spot=100.0,
        strike=100.0,
        maturity=1.0,
        rate=0.0,
        dividend=0.0,
        quadrature=KronrodPanels(128),
    )
    assert abs(benchmark - 5.785155450) < 5e-8
    forward = heston_characteristic(
        -1j, TRUE_HESTON, log_spot=math.log(100.0), maturity=1.0, rate=0.03, dividend=0.01
    )
    assert (
        forward.real == pytest.approx(100.0 * math.exp(0.02), rel=1e-14)
        and abs(forward.imag) < 1e-12
    )
    closed = heston_price(
        OptionType.CALL,
        TRUE_HESTON,
        spot=100.0,
        strike=100.0,
        maturity=1.0,
        rate=0.03,
        dividend=0.01,
        quadrature=KronrodPanels(128),
    )
    simulated = monte_carlo_price(
        CALL, HESTON, spot=100.0, maturity=1.0, steps=25, paths=10000, seed=11
    )
    assert abs(simulated.value - closed) < 4.0 * simulated.standard_error
    put = heston_price(
        OptionType.PUT,
        TRUE_HESTON,
        spot=100.0,
        strike=100.0,
        maturity=1.0,
        rate=0.03,
        dividend=0.01,
        quadrature=KronrodPanels(128),
    )
    assert put == pytest.approx(
        closed - 100.0 * math.exp(-0.01) + 100.0 * math.exp(-0.03), rel=1e-14
    )


def test_heston_calibration_recovers_its_parameters_across_expiries() -> None:
    rule = KronrodPanels(32)
    quotes = tuple(
        HestonQuote(
            strike,
            maturity,
            heston_price(
                OptionType.CALL,
                TRUE_HESTON,
                spot=100.0,
                strike=strike,
                maturity=maturity,
                rate=0.03,
                dividend=0.01,
                quadrature=rule,
            ),
            1.0,
        )
        for maturity in (0.5, 1.0, 2.0)
        for strike in (85.0, 100.0, 115.0)
    )
    fitted = fit_heston(
        HestonQuotes(100.0, 0.03, 0.01, quotes, "synthetic: Heston at 1.5, 0.04, 0.5, -0.7, 0.04"),
        start=HestonParameters(2.0, 0.05, 0.7, -0.5, 0.03),
        bounds=HestonBounds((0.1, 10.0), (0.005, 0.5), (0.05, 2.0), (-0.99, 0.99), (0.005, 0.5)),
        quadrature=rule,
        # The central difference's own error must sit below the tolerance. At a
        # step of 1e-7 it is 1.8e-9 at the true parameters, where the gradient is
        # nil, so whether the fit reached 1e-10 was each host's rounding: four of
        # six CI cells stalled at 1.3e-10 to 1.0e-9. At 1e-8 it is about 2e-11, and
        # sixteen fits under simulated host rounding all converged.
        step=1e-8,
        tolerance=1e-10,
        max_iterations=500,
        memory=10,
    )
    assert fitted.status is FitStatus.CONVERGED
    recovered = heston_parameters(fitted)
    for name in ("kappa", "theta", "xi", "rho", "v0"):
        assert getattr(recovered, name) == pytest.approx(getattr(TRUE_HESTON, name), abs=1e-7)


def test_a_price_is_refused_where_it_cannot_be() -> None:
    with pytest.raises(OptionInputError, match="seed is required"):
        monte_carlo_price(CALL, GBM, spot=100.0, maturity=1.0, steps=1, paths=10, seed=None)  # type: ignore[arg-type]
    with pytest.raises(OptionInputError, match="at least two paths"):
        monte_carlo_price(CALL, GBM, spot=100.0, maturity=1.0, steps=1, paths=1, seed=1)
    with pytest.raises(OptionInputError, match=r"rho is in \(-1, 1\)"):
        HestonParameters(1.5, 0.04, 0.5, -1.0, 0.04)
    with pytest.raises(OptionInputError, match="positive integer"):
        KronrodPanels(0)
    with pytest.raises(OptionInputError, match="only that"):
        LocalVolDynamics(0.03, 0.01, "a surface")  # type: ignore[arg-type]
