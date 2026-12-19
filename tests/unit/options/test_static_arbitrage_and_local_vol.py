"""Static arbitrage refused by name, and local volatility read from what passes (ADR-0066 s. 2, 3).

* **A published butterfly arbitrage.** Axel Vogt's SVI parameters, the example
  Gatheral and Jacquier ("Arbitrage-free SVI volatility surfaces",
  *Quantitative Finance*, 2014) give of a slice free of calendar arbitrage but
  with a negative density: ``a = -0.0410``, ``b = 0.1331``, ``rho = 0.3060``,
  ``m = 0.3586``, ``sigma = 0.4153``. Gatheral's ``g`` falls below nothing on
  the right wing, and the surface is refused, naming the expiry and the region.
* **A calendar arbitrage**: a later slice with less total variance than an
  earlier one, over part of the grid, refused with its region.
* **The diagnostic** measures the same without refusing.
* **Local volatility by hand.** On flat slices of 0.02 at half a year and 0.11
  at two, the local variance is 0.04 a year before the first expiry and the
  forward variance, 0.06, between them; a smile's local volatility at the money obeys
  Dupire's formula in total variance. A maturity beyond the last expiry, and a
  surface that was not checked, are refused.
"""

from __future__ import annotations

import math

import pytest

from alphalab.options.exceptions import OptionInputError
from alphalab.options.models import (
    ArbitrageKind,
    CheckedSurface,
    StaticArbitrageError,
    SviParameters,
    SviSlice,
    arbitrage_diagnostic,
    butterfly_density,
    checked_surface,
    local_volatility,
)

GRID = tuple(i / 20 for i in range(-30, 31))  # log-moneyness -1.5 to 1.5
VOGT = SviParameters(-0.0410, 0.1331, 0.3060, 0.3586, 0.4153)
CLEAN = SviParameters(0.04, 0.1, -0.4, 0.05, 0.2)


def test_vogts_slice_states_a_butterfly_arbitrage_and_is_refused_by_name() -> None:
    assert butterfly_density(VOGT, 0.0) > 0 and butterfly_density(VOGT, 1.0) < 0
    (violation,) = arbitrage_diagnostic((SviSlice(1.0, VOGT, "Vogt's parameters"),), GRID)
    assert violation.kind is ArbitrageKind.BUTTERFLY and violation.expiry == 1.0
    low, high = violation.region
    assert 0.5 < low <= 0.7 and high >= 1.2  # the right wing, where g < 0
    assert violation.worst < 0
    with pytest.raises(
        StaticArbitrageError,
        match=r"butterfly arbitrage at the 1.0-year expiry, over log-moneyness 0.65",
    ):
        checked_surface((SviSlice(1.0, VOGT, "Vogt's parameters"),), GRID)


def test_a_violation_reaching_the_grids_last_point_is_stated_there() -> None:
    # On a grid ending at 1.0, inside Vogt's negative density, the run of
    # violations reaches the grid's last point and is closed there.
    short = tuple(i / 20 for i in range(-20, 21))  # -1.0 to 1.0
    (violation,) = arbitrage_diagnostic((SviSlice(1.0, VOGT, "Vogt's parameters"),), short)
    low, high = violation.region
    assert 0.5 < low <= 0.7 and high == 1.0


def test_a_later_slice_below_an_earlier_states_a_calendar_arbitrage() -> None:
    earlier = SviSlice(1.0, CLEAN, "stated")
    # The same smile with less variance on its left wing, half a year later.
    later = SviSlice(1.5, SviParameters(0.04, 0.1, -0.1, 0.05, 0.2), "stated")
    violations = arbitrage_diagnostic((earlier, later), GRID)
    (calendar,) = [v for v in violations if v.kind is ArbitrageKind.CALENDAR]
    assert (calendar.earlier, calendar.expiry) == (1.0, 1.5)
    assert calendar.region[0] == -1.5 and calendar.region[1] < 0.05
    with pytest.raises(
        StaticArbitrageError, match=r"calendar arbitrage between the 1\.0- and 1\.5-year"
    ):
        checked_surface((earlier, later), GRID)


def test_a_clean_surface_passes_and_is_the_only_thing_local_volatility_reads() -> None:
    surface = checked_surface(
        (
            SviSlice(1.0, CLEAN, "stated"),
            SviSlice(2.0, SviParameters(0.08, 0.1, -0.4, 0.05, 0.2), "stated"),
        ),
        GRID,
    )
    assert surface.slices[0].expiry == 1.0
    with pytest.raises(OptionInputError, match="built by checked_surface"):
        CheckedSurface(surface.slices, surface.grid)
    with pytest.raises(OptionInputError, match="read only from a surface checked_surface passed"):
        local_volatility(surface.slices, 0.0, 1.0)  # type: ignore[arg-type]


def flat(variance: float) -> SviParameters:
    return SviParameters(variance, 0.0, 0.0, 0.0, 0.1)  # b = 0: the same total variance at every k


def test_local_volatility_on_flat_slices_is_the_forward_variances_root() -> None:
    # 0.02 of total variance at half a year and 0.11 at two: a variance of 0.04 a
    # year to the first expiry, then (0.11 - 0.02) / 1.5 = 0.06 a year after it.
    surface = checked_surface(
        (SviSlice(0.5, flat(0.02), "stated"), SviSlice(2.0, flat(0.11), "stated")), GRID
    )
    assert local_volatility(surface, 0.3, 0.25) == pytest.approx(math.sqrt(0.04), rel=1e-14)
    assert local_volatility(surface, -0.2, 1.5) == pytest.approx(math.sqrt(0.06), rel=1e-14)
    with pytest.raises(OptionInputError, match="beyond the surface's last expiry"):
        local_volatility(surface, 0.0, 2.5)


def test_before_the_first_expiry_total_variance_grows_from_nothing() -> None:
    # Half a year in, before the first slice at a year: total variance is half the
    # slice's, its slope the slice's over its expiry, and each strike derivative
    # half the slice's, by central differences as below.
    later = SviParameters(0.08, 0.1, -0.4, 0.05, 0.2)
    surface = checked_surface(
        (SviSlice(1.0, CLEAN, "stated"), SviSlice(2.0, later, "stated")), GRID
    )
    k, maturity, h = 0.1, 0.5, 1e-4
    w = CLEAN.total_variance
    total = 0.5 * w(k)
    slope = w(k) / 1.0
    first = 0.5 * (w(k + h) - w(k - h)) / (2 * h)
    second = 0.5 * (w(k + h) - 2 * w(k) + w(k - h)) / (h * h)
    denominator = (
        1
        - k / total * first
        + 0.25 * (-0.25 - 1 / total + k * k / total**2) * first**2
        + 0.5 * second
    )
    assert local_volatility(surface, k, maturity) == pytest.approx(
        math.sqrt(slope / denominator), rel=1e-6
    )


def test_a_local_variance_that_is_not_positive_is_refused_not_floored() -> None:
    # The same smile at one year and at two: no calendar arbitrage, but no
    # variance accrues between them, so the local variance there is nothing.
    surface = checked_surface(
        (SviSlice(1.0, CLEAN, "stated"), SviSlice(2.0, CLEAN, "stated")), GRID
    )
    with pytest.raises(OptionInputError, match="refused rather than floored"):
        local_volatility(surface, 0.1, 1.5)


def test_local_volatility_obeys_dupires_formula_in_total_variance() -> None:
    later = SviParameters(0.08, 0.1, -0.4, 0.05, 0.2)
    surface = checked_surface(
        (SviSlice(1.0, CLEAN, "stated"), SviSlice(2.0, later, "stated")), GRID
    )
    k, maturity = 0.1, 1.5

    # By hand: total variance linear in maturity between the slices.
    def w(parameters: SviParameters, x: float) -> float:
        return parameters.total_variance(x)

    h = 1e-4
    blend = 0.5
    total = (1 - blend) * w(CLEAN, k) + blend * w(later, k)
    slope = w(later, k) - w(CLEAN, k)
    first = (
        (1 - blend) * (w(CLEAN, k + h) - w(CLEAN, k - h))
        + blend * (w(later, k + h) - w(later, k - h))
    ) / (2 * h)
    second = (
        (1 - blend) * (w(CLEAN, k + h) - 2 * w(CLEAN, k) + w(CLEAN, k - h))
        + blend * (w(later, k + h) - 2 * w(later, k) + w(later, k - h))
    ) / (h * h)
    denominator = (
        1
        - k / total * first
        + 0.25 * (-0.25 - 1 / total + k * k / total**2) * first**2
        + 0.5 * second
    )
    assert local_volatility(surface, k, maturity) == pytest.approx(
        math.sqrt(slope / denominator), rel=1e-6
    )
