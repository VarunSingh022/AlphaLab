"""The correctly rounded normal CDF, survival function and quantile (v4.4, ledger FUT-051).

Each is held to the binary64 number nearest the exact value. The references
below were computed with mpmath at 200 significant digits (the quantile at 450,
which a probability of ``5e-324`` needs) and rounded once to the nearest float
-- an oracle independent of the implementation, which computes in ``decimal``.
The suite runs on Linux, macOS and Windows under CPython 3.12, 3.13 and 3.14
(ADR-0058 section 5), so these pins are the evidence that every host returns
the same bits.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction

import pytest

from alphalab.common import (
    correctly_rounded_normal_cdf,
    correctly_rounded_normal_quantile,
    correctly_rounded_normal_sf,
    normal_cdf,
    normal_quantile,
)
from alphalab.common.exceptions import AlphaLabValidationError

#: (x, Φ(x)) -- mpmath.ncdf at 200 digits, rounded to the nearest binary64.
CDF = [
    (-39.5, 0.0),
    (-38.4, 6.4e-323),
    (-37.5, 4.605353009581955e-308),
    (-30.0, 4.906713927148187e-198),
    (-20.0, 2.7536241186062337e-89),
    (-10.0, 7.619853024160525e-24),
    (-8.3, 5.205569744890254e-17),
    (-5.0, 2.866515718791939e-07),
    (-4.0, 3.1671241833119924e-05),
    (-3.9999999999999996, 3.167124183311998e-05),
    (-3.0, 0.0013498980316300946),
    (-2.0, 0.02275013194817921),
    (-1.959963984540054, 0.025000000000000012),
    (-1.0, 0.15865525393145705),
    (-0.5, 0.3085375387259869),
    (-1e-08, 0.4999999960105772),
    (-5e-324, 0.5),
    (0.0, 0.5),
    (1e-300, 0.5),
    (0.25, 0.5987063256829237),
    (1.0, 0.8413447460685429),
    (1.959963984540054, 0.975),
    (2.0, 0.9772498680518208),
    (3.0, 0.9986501019683699),
    (4.0, 0.9999683287581669),
    (5.0, 0.9999997133484281),
    (8.0, 0.9999999999999993),
    (8.25, 0.9999999999999999),
    (8.3, 1.0),
    (9.0, 1.0),
]

#: (p, Φ⁻¹(p)) -- sqrt(2) erfinv(2p - 1) at 450 digits, rounded to the nearest binary64.
QUANTILE = [
    (5e-324, -38.467405617144344),
    (1e-300, -37.0470962993612),
    (2.2250738585072014e-308, -37.5193793471445),
    (1e-100, -21.273453560965326),
    (1e-20, -9.262340089798407),
    (1e-10, -6.361340902404057),
    (1e-05, -4.264890793922825),
    (0.001, -3.0902323061678136),
    (0.01, -2.326347874040841),
    (0.025, -1.9599639845400543),
    (0.05, -1.6448536269514726),
    (0.1, -1.2815515655446004),
    (0.25, -0.6744897501960817),
    (0.4999999999999999, -2.782916424671767e-16),
    (0.49999999999999994, -1.3914582123358836e-16),
    (0.5000000000000001, 2.782916424671767e-16),
    (0.6, 0.2533471031357997),
    (0.75, 0.6744897501960817),
    (0.9, 1.2815515655446006),
    (0.95, 1.6448536269514722),
    (0.975, 1.9599639845400538),
    (0.99, 2.3263478740408408),
    (0.999, 3.090232306167813),
    (0.9999999, 5.199337582290661),
    (0.9999999999999999, 8.209536151601387),
]


@pytest.mark.parametrize(("x", "expected"), CDF)
def test_the_cdf_is_the_nearest_float_to_the_exact_value(x: float, expected: float) -> None:
    assert correctly_rounded_normal_cdf(x) == expected


@pytest.mark.parametrize(("x", "expected"), CDF)
def test_the_survival_function_is_the_cdf_of_the_reflection(x: float, expected: float) -> None:
    assert correctly_rounded_normal_sf(-x) == expected


@pytest.mark.parametrize(("p", "expected"), QUANTILE)
def test_the_quantile_is_the_nearest_float_to_the_exact_value(p: float, expected: float) -> None:
    assert correctly_rounded_normal_quantile(p) == expected


def test_published_values() -> None:
    """Abramowitz and Stegun's table 26.1 and the familiar two-sided 95% point."""

    assert correctly_rounded_normal_cdf(1.0) == 0.8413447460685429
    assert correctly_rounded_normal_cdf(-3.0) == 0.0013498980316300946
    assert correctly_rounded_normal_quantile(0.975) == 1.9599639845400538
    assert correctly_rounded_normal_quantile(0.5) == 0.0


def test_the_host_functions_agree_to_their_error() -> None:
    """The class-3 forms differ only in the last bits (where the host's are not exact)."""

    generator = random.Random(4_400_051)
    for _ in range(200):
        x = generator.uniform(-8.0, 8.0)
        exact = correctly_rounded_normal_cdf(x)
        assert math.isclose(normal_cdf(x), exact, rel_tol=1e-13, abs_tol=1e-300)
        p = generator.random()
        if 0.0 < p < 1.0:
            assert math.isclose(
                normal_quantile(p), correctly_rounded_normal_quantile(p), rel_tol=1e-12
            )


def test_the_cdf_is_monotone_and_the_quantile_inverts_it() -> None:
    generator = random.Random(51)
    xs = sorted(generator.uniform(-9.0, 9.0) for _ in range(150))
    values = [correctly_rounded_normal_cdf(x) for x in xs]
    assert values == sorted(values)
    for x in xs[::5]:
        p = correctly_rounded_normal_cdf(x)
        if 0.0 < p < 1.0 and abs(x) < 7.0:
            # Φ⁻¹(Φ(x)) is x to within Φ's rounding over the density.
            back = correctly_rounded_normal_quantile(p)
            density = math.exp(-x * x / 2.0) / math.sqrt(2.0 * math.pi)
            assert abs(back - x) <= 2.0 * math.ulp(p) / density + 2.0 * math.ulp(x)


def test_the_quantile_is_odd_where_1_minus_p_is_exact() -> None:
    for p in (2.0**-20, 2.0**-10, 0.0625, 0.25, 0.375, 0.4375):
        assert Fraction(1) - Fraction(p) == Fraction(1.0 - p)
        assert correctly_rounded_normal_quantile(1.0 - p) == -correctly_rounded_normal_quantile(p)


def test_infinities_are_the_limits() -> None:
    assert correctly_rounded_normal_cdf(-math.inf) == 0.0
    assert correctly_rounded_normal_cdf(math.inf) == 1.0
    assert correctly_rounded_normal_sf(math.inf) == 0.0


@pytest.mark.parametrize("bad", [math.nan, True, "1.0", None])
def test_a_value_that_is_not_a_real_number_is_refused(bad: object) -> None:
    with pytest.raises(AlphaLabValidationError):
        correctly_rounded_normal_cdf(bad)  # type: ignore[arg-type]
    with pytest.raises(AlphaLabValidationError):
        correctly_rounded_normal_sf(bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [0.0, 1.0, -0.1, 1.5, math.nan, math.inf, True, None])
def test_a_probability_outside_the_open_interval_is_refused(bad: object) -> None:
    with pytest.raises(AlphaLabValidationError):
        correctly_rounded_normal_quantile(bad)  # type: ignore[arg-type]
