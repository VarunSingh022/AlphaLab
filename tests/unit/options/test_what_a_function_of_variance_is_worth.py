"""A capped variance swap and a volatility swap, against arithmetic done another way (V45-F74)."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from functools import partial
from itertools import pairwise
from typing import Any

import pytest

from alphalab.options import (
    FairVariance,
    OptionInputError,
    VarianceConvention,
    capped_variance_value,
    variance_swap_value,
    volatility_swap_value,
)

QUARTER = VarianceConvention(periods_per_year=252, expected=63)
IMPLIED = FairVariance(0.04 * 0.25, 0.25, (-3.0, 3.0))
NEW: dict[str, Any] = {
    "observed": [100.0],
    "remaining": IMPLIED,
    "convention": QUARTER,
    "discount": 0.99,
}


def _half(loud: float) -> dict[str, Any]:
    """Thirty-one returns in, each of ``loud`` a day, and as many and one to come."""

    draw, prices = random.Random(74), [100.0]
    for _ in range(31):
        prices.append(prices[-1] * math.exp(loud * (1 if draw.random() < 0.5 else -1)))
    left = 32 / 252
    return {**NEW, "observed": prices, "remaining": FairVariance(0.04 * left, left, (-3.0, 3.0))}


def _averaged(pays: Callable[[float], float], given: dict[str, Any], uncertainty: float) -> float:
    """What ``pays`` of the variance, added up over its distribution part by part."""

    counted = 4.0 * sum(math.log(b / a) ** 2 for a, b in pairwise(given["observed"]))
    rest = 4.0 * given["remaining"].total
    total, parts = 0.0, 200_000
    reach = 9.0
    for n in range(parts):
        z = -reach + (n + 0.5) * 2 * reach / parts
        density = math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi) * 2 * reach / parts
        v = counted + rest * math.exp(uncertainty * z - 0.5 * uncertainty**2)
        total += density * pays(v)
    return total


@pytest.mark.parametrize("loud", [0.0, 0.008, 0.02])
@pytest.mark.parametrize("uncertainty", [0.2, 0.9])
def test_each_is_the_average_of_what_it_pays(loud: float, uncertainty: float) -> None:
    given = _half(loud) if loud else NEW
    capped = partial(capped_variance_value, strike=0.04, cap=0.0625, uncertainty=uncertainty)
    by_parts = _averaged(lambda v: min(v, 0.0625) - 0.04, given, uncertainty)
    assert capped(**given) == pytest.approx(0.99 * by_parts, abs=1e-9)
    by_parts = _averaged(lambda v: math.sqrt(v) - 0.2, given, uncertainty)
    swap = volatility_swap_value(strike=0.2, uncertainty=uncertainty, **given)
    assert swap == pytest.approx(0.99 * by_parts, abs=1e-9)


def test_a_volatility_swap_is_worth_less_than_the_root_by_what_is_uncertain() -> None:
    for uncertainty in (0.0, 0.5, 1.0):
        swap = volatility_swap_value(strike=0.0, uncertainty=uncertainty, **NEW)
        assert swap == pytest.approx(0.99 * 0.2 * math.exp(-(uncertainty**2) / 8), rel=1e-12)


def test_a_cap_nothing_reaches_takes_nothing() -> None:
    plain = variance_swap_value(strike=0.04, **NEW)
    capped = partial(capped_variance_value, strike=0.04, **NEW)
    assert capped(cap=50.0, uncertainty=0.5) == pytest.approx(plain, abs=1e-15)
    worths = [capped(cap=cap, uncertainty=0.5) for cap in (0.01, 0.04, 0.09, 0.25, 1.0)]
    assert worths == sorted(worths) and worths[-1] <= plain
    assert capped(cap=0.0625, uncertainty=0.0) == pytest.approx(plain, abs=1e-15)
    # The more uncertain, the more of it is above the cap.
    worths = [capped(cap=0.09, uncertainty=u) for u in (0.1, 0.4, 0.8, 1.2)]
    assert worths == sorted(worths, reverse=True)


def test_what_is_counted_can_be_past_the_cap_already() -> None:
    """Eight per cent a day for a month and a half is 64% squared before anything else."""

    worth = capped_variance_value(strike=0.04, cap=0.25, uncertainty=0.5, **_half(0.08))
    assert worth == 0.99 * (0.25 - 0.04)


def test_at_the_end_each_pays_what_was_realized() -> None:
    prices = [100.0 * math.exp(0.01 * (n % 2)) for n in range(64)]
    done: dict[str, Any] = {**NEW, "observed": prices, "remaining": None, "discount": 1.0}
    realized = 252 * 0.01**2
    capped = partial(capped_variance_value, strike=0.0, uncertainty=0.7, **done)
    assert capped(cap=1.0) == pytest.approx(realized) and capped(cap=0.01) == 0.01
    assert volatility_swap_value(strike=0.0, uncertainty=0.7, **done) == pytest.approx(
        math.sqrt(realized)
    )


@pytest.mark.parametrize(
    "wrong",
    [{"cap": 0.0}, {"cap": -1.0}, {"uncertainty": -0.1}, {"uncertainty": math.nan},
     {"remaining": None}, {"discount": 0.0}],
)  # fmt: skip
def test_what_says_nothing_is_refused(wrong: dict[str, Any]) -> None:
    given: dict[str, Any] = {**NEW, "strike": 0.04, "cap": 0.09, "uncertainty": 0.5, **wrong}
    with pytest.raises(OptionInputError):
        capped_variance_value(**given)
    if "cap" not in wrong:
        del given["cap"]
        with pytest.raises(OptionInputError):
            volatility_swap_value(**given)
