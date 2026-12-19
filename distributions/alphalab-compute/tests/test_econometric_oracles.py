"""statsmodels and arch as oracles for the core's econometrics (ADR-0057 section 4).

The core's unit-root, cointegration and VAR statistics are its own, in pure
Python, and they are the reference its identities are computed with. Here each
is computed again by statsmodels or arch, with the same choices stated -- the
deterministic terms, a fixed lag count or bandwidth -- on seeded series. They
are test oracles only: no part of AlphaLab requires them at run time.

Each statistic is a closed form of least-squares fits and sums, so the two
agree to rounding, stated as a relative tolerance.
"""

from __future__ import annotations

import math
import random
import warnings
from collections.abc import Callable
from typing import Any, Literal

import numpy as np
import pytest
from arch.unitroot import PhillipsPerron
from statsmodels.tsa.api import VAR
from statsmodels.tsa.stattools import adfuller, coint, kpss
from statsmodels.tsa.vector_ar.vecm import coint_johansen

from alphalab.econometrics.cointegration import engle_granger, johansen
from alphalab.econometrics.critical_values import Deterministic, JohansenCase
from alphalab.econometrics.unit_root import (
    FixedBandwidth,
    FixedLags,
    augmented_dickey_fuller,
    phillips_perron,
)
from alphalab.econometrics.unit_root import kpss as core_kpss
from alphalab.econometrics.var import fit_var

#: Statistics agree to this, relatively.
RELATIVE = 1e-8
#: The largest condition number the core's fits accept here.
CONDITION = 1e10


def _oracle(compute: Callable[[], Any]) -> Any:
    """An oracle's answer, its own warnings silenced: a p-value interpolated beyond its
    table, a complex part it discards, a default it plans to change. They are the
    oracle's, about what it reports besides the statistic compared, and the suite
    runs with every warning an error."""

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return compute()


def _walk(seed: int, length: int, drift: float = 0.0) -> list[float]:
    rng = random.Random(seed)
    level = 0.0
    path = []
    for _ in range(length):
        level += drift + rng.gauss(0.0, 1.0)
        path.append(level)
    return path


def _ar(seed: int, length: int, phi: float) -> list[float]:
    rng = random.Random(seed)
    value = 0.0
    path = []
    for _ in range(length):
        value = phi * value + rng.gauss(0.0, 1.0)
        path.append(value)
    return path


@pytest.mark.parametrize(
    ("deterministic", "regression"),
    [
        (Deterministic.NONE, "n"),
        (Deterministic.CONSTANT, "c"),
        (Deterministic.CONSTANT_TREND, "ct"),
    ],
)
@pytest.mark.parametrize("lags", [0, 2, 5])
def test_the_augmented_dickey_fuller_statistic(
    deterministic: Deterministic, regression: str, lags: int
) -> None:
    series = _ar(11 + lags, 240, 0.9)

    ours = augmented_dickey_fuller(
        series, deterministic=deterministic, lags=FixedLags(lags), maximum_condition=CONDITION
    )
    theirs = _oracle(
        lambda: adfuller(np.asarray(series), maxlag=lags, regression=regression, autolag=None)
    )

    assert ours.statistic == pytest.approx(theirs[0], rel=RELATIVE)
    assert ours.observations == theirs[3]


@pytest.mark.parametrize(
    ("deterministic", "regression"),
    [(Deterministic.CONSTANT, "c"), (Deterministic.CONSTANT_TREND, "ct")],
)
@pytest.mark.parametrize("lags", [0, 4, 12])
def test_the_kpss_statistic(deterministic: Deterministic, regression: str, lags: int) -> None:
    series = _ar(23 + lags, 300, 0.5)

    ours = core_kpss(
        series,
        deterministic=deterministic,
        bandwidth=FixedBandwidth(lags),
        maximum_condition=CONDITION,
    )
    theirs = _oracle(lambda: kpss(np.asarray(series), regression=regression, nlags=lags))

    assert ours.statistic == pytest.approx(theirs[0], rel=RELATIVE)


@pytest.mark.parametrize(
    ("deterministic", "trend"),
    [
        (Deterministic.NONE, "n"),
        (Deterministic.CONSTANT, "c"),
        (Deterministic.CONSTANT_TREND, "ct"),
    ],
)
@pytest.mark.parametrize("lags", [3, 8])
def test_the_phillips_perron_statistic(
    deterministic: Deterministic, trend: Literal["n", "c", "ct"], lags: int
) -> None:
    series = _ar(31 + lags, 260, 0.95)

    ours = phillips_perron(
        series,
        deterministic=deterministic,
        bandwidth=FixedBandwidth(lags),
        maximum_condition=CONDITION,
    )
    theirs = _oracle(
        lambda: PhillipsPerron(np.asarray(series), lags=lags, trend=trend, test_type="tau").stat
    )

    assert ours.statistic == pytest.approx(theirs, rel=RELATIVE)


@pytest.mark.parametrize("lags", [0, 3])
def test_the_engle_granger_statistic(lags: int) -> None:
    common = _walk(41, 250)
    rng = random.Random(43)
    first = [value + rng.gauss(0.0, 0.5) for value in common]
    second = [0.7 * value + rng.gauss(0.0, 0.5) for value in common]

    ours = engle_granger(
        first,
        [second],
        deterministic=Deterministic.CONSTANT,
        lags=FixedLags(lags),
        maximum_condition=CONDITION,
    )
    theirs = _oracle(
        lambda: coint(np.asarray(first), np.asarray(second), trend="c", maxlag=lags, autolag=None)
    )

    assert ours.statistic == pytest.approx(theirs[0], rel=RELATIVE)


@pytest.mark.parametrize("lags", [1, 2])
def test_johansen_s_trace_statistics_with_no_deterministic_terms(lags: int) -> None:
    common = _walk(51, 220)
    rng = random.Random(53)
    system = [
        [value + rng.gauss(0.0, 0.4) for value in common],
        [0.5 * value + rng.gauss(0.0, 0.4) for value in common],
        _walk(57, 220),
    ]

    ours = johansen(
        system,
        case=JohansenCase.NONE,
        lags=FixedLags(lags),
        tolerance=1e-14,
        max_iterations=500,
        maximum_condition=CONDITION,
    )
    theirs = _oracle(lambda: coint_johansen(np.asarray(system).T, det_order=-1, k_ar_diff=lags))

    for rank, trace in zip(ours.ranks, theirs.lr1, strict=True):
        assert rank.trace == pytest.approx(trace, rel=RELATIVE)
    for rank, maximum in zip(ours.ranks, theirs.lr2, strict=True):
        assert rank.maximum_eigenvalue == pytest.approx(maximum, rel=RELATIVE)


@pytest.mark.parametrize("lags", [1, 3])
def test_a_var_s_residual_covariance(lags: int) -> None:
    system = [_ar(61, 200, 0.6), _ar(62, 200, -0.3), _ar(63, 200, 0.2)]

    ours = fit_var(
        system,
        deterministic=Deterministic.CONSTANT,
        lags=FixedLags(lags),
        maximum_condition=CONDITION,
    )
    theirs = _oracle(lambda: VAR(np.asarray(system).T).fit(maxlags=lags, trend="c"))

    assert ours.observations == theirs.nobs
    sigma = theirs.sigma_u_mle
    for i in range(3):
        for k in range(3):
            ours_value = ours.covariance.parameters[f"sigma_{i + 1}_{k + 1}"]
            assert math.isclose(ours_value, sigma[i, k], rel_tol=RELATIVE, abs_tol=1e-14)
