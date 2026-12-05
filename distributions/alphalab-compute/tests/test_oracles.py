"""SciPy and NumPy as oracles for the core's own numerics (ADR-0057's cross-check oracles).

The core implements its distributions and linear algebra in pure Python, and
those implementations are the reference that identities are computed with
(plan section H). Here they are held to SciPy's and NumPy's, which are not
reference to anything in AlphaLab, only a second, independent computation: a
disagreement beyond the stated tolerance names a defect in one of them.

Tolerances are relative where a value spans magnitudes, absolute for
probabilities, and stated beside each family.
"""

from __future__ import annotations

import random

import numpy as np
import pytest
from scipy import stats

from alphalab.common import distributions as core
from alphalab.common.linalg import (
    cholesky,
    least_squares,
    singular_value_decomposition,
    symmetric_eigensystem,
)

#: Probabilities agree to this, absolutely.
PROBABILITY = 1e-12
#: Quantiles and densities agree to this, relatively.
RELATIVE = 1e-9

POINTS = (-6.0, -2.5, -1.0, -0.1, 0.0, 0.3, 1.0, 2.2, 4.0, 8.0)
LEVELS = (1e-8, 1e-4, 0.01, 0.05, 0.3, 0.5, 0.7, 0.95, 0.99, 0.9999)


@pytest.mark.parametrize("x", POINTS)
def test_the_normal_distribution(x: float) -> None:
    assert core.normal_cdf(x) == pytest.approx(stats.norm.cdf(x), abs=PROBABILITY)
    assert core.normal_sf(x) == pytest.approx(stats.norm.sf(x), abs=PROBABILITY)


@pytest.mark.parametrize("p", LEVELS)
def test_the_normal_quantile(p: float) -> None:
    assert core.normal_quantile(p) == pytest.approx(stats.norm.ppf(p), rel=RELATIVE)


@pytest.mark.parametrize("df", [1.0, 2.5, 5.0, 30.0, 200.0])
def test_student_t(df: float) -> None:
    for x in POINTS:
        assert core.student_t_cdf(x, df) == pytest.approx(stats.t.cdf(x, df), abs=PROBABILITY)
        assert core.student_t_sf(x, df) == pytest.approx(stats.t.sf(x, df), abs=PROBABILITY)
    for p in LEVELS[1:-1]:
        assert core.student_t_quantile(p, df) == pytest.approx(stats.t.ppf(p, df), rel=RELATIVE)


@pytest.mark.parametrize("df", [1.0, 3.0, 10.0, 50.0])
def test_chi_squared(df: float) -> None:
    for x in (0.01, 0.5, 1.0, 3.0, 10.0, 40.0):
        assert core.chi_squared_cdf(x, df) == pytest.approx(stats.chi2.cdf(x, df), abs=PROBABILITY)
        assert core.chi_squared_sf(x, df) == pytest.approx(stats.chi2.sf(x, df), abs=PROBABILITY)
    for p in LEVELS[1:-1]:
        assert core.chi_squared_quantile(p, df) == pytest.approx(
            stats.chi2.ppf(p, df), rel=RELATIVE
        )


@pytest.mark.parametrize(("d1", "d2"), [(1.0, 1.0), (3.0, 7.0), (10.0, 40.0), (25.0, 5.0)])
def test_f(d1: float, d2: float) -> None:
    for x in (0.05, 0.5, 1.0, 2.0, 5.0, 20.0):
        assert core.f_cdf(x, d1, d2) == pytest.approx(stats.f.cdf(x, d1, d2), abs=PROBABILITY)
        assert core.f_sf(x, d1, d2) == pytest.approx(stats.f.sf(x, d1, d2), abs=PROBABILITY)
    for p in LEVELS[2:-1]:
        assert core.f_quantile(p, d1, d2) == pytest.approx(stats.f.ppf(p, d1, d2), rel=RELATIVE)


@pytest.mark.parametrize(("shape", "scale"), [(0.5, 1.0), (2.0, 0.5), (9.0, 2.0)])
def test_gamma(shape: float, scale: float) -> None:
    for x in (0.01, 0.2, 1.0, 4.0, 20.0):
        assert core.gamma_cdf(x, shape, scale) == pytest.approx(
            stats.gamma.cdf(x, shape, scale=scale), abs=PROBABILITY
        )
    for p in LEVELS[1:-1]:
        assert core.gamma_quantile(p, shape, scale) == pytest.approx(
            stats.gamma.ppf(p, shape, scale=scale), rel=RELATIVE
        )


@pytest.mark.parametrize(("a", "b"), [(0.5, 0.5), (2.0, 5.0), (8.0, 1.5)])
def test_beta(a: float, b: float) -> None:
    for x in (0.001, 0.1, 0.4, 0.75, 0.999):
        assert core.beta_cdf(x, a, b) == pytest.approx(stats.beta.cdf(x, a, b), abs=PROBABILITY)
        assert core.beta_sf(x, a, b) == pytest.approx(stats.beta.sf(x, a, b), abs=PROBABILITY)
    for p in LEVELS[1:-1]:
        assert core.beta_quantile(p, a, b) == pytest.approx(stats.beta.ppf(p, a, b), rel=RELATIVE)


@pytest.mark.parametrize(("n", "p"), [(10, 0.3), (50, 0.05), (200, 0.6)])
def test_binomial(n: int, p: float) -> None:
    for k in range(0, n + 1, max(1, n // 10)):
        assert core.binomial_pmf(k, n, p) == pytest.approx(
            stats.binom.pmf(k, n, p), abs=PROBABILITY
        )
        assert core.binomial_cdf(k, n, p) == pytest.approx(
            stats.binom.cdf(k, n, p), abs=PROBABILITY
        )
    for level in (0.01, 0.25, 0.5, 0.9, 0.999):
        assert core.binomial_quantile(level, n, p) == int(stats.binom.ppf(level, n, p))


@pytest.mark.parametrize("mu", [0.5, 4.0, 30.0])
def test_poisson(mu: float) -> None:
    for k in range(0, int(3 * mu) + 5):
        assert core.poisson_pmf(k, mu) == pytest.approx(stats.poisson.pmf(k, mu), abs=PROBABILITY)
        assert core.poisson_cdf(k, mu) == pytest.approx(stats.poisson.cdf(k, mu), abs=PROBABILITY)
    for level in (0.01, 0.25, 0.5, 0.9, 0.999):
        assert core.poisson_quantile(level, mu) == int(stats.poisson.ppf(level, mu))


def _symmetric(seed: int, size: int) -> list[list[float]]:
    rng = random.Random(seed)
    base = [[rng.gauss(0.0, 1.0) for _ in range(size)] for _ in range(size)]
    return [
        [
            sum(base[i][k] * base[j][k] for k in range(size)) + (size if i == j else 0.0)
            for j in range(size)
        ]
        for i in range(size)
    ]


@pytest.mark.parametrize(("seed", "size"), [(1, 3), (2, 8), (3, 20)])
def test_a_symmetric_eigensystem(seed: int, size: int) -> None:
    matrix = _symmetric(seed, size)

    ours = symmetric_eigensystem(matrix, tolerance=1e-15, max_iterations=60 * size)
    values, vectors = np.linalg.eigh(np.asarray(matrix))

    # Largest first here, ascending there.
    np.testing.assert_allclose(ours.eigenvalues, values[::-1], rtol=1e-12)
    for ours_vector, theirs in zip(ours.eigenvectors, vectors.T[::-1], strict=True):
        # Each vector is defined up to its sign; the core fixes its largest component positive.
        aligned = theirs if theirs[np.argmax(np.abs(theirs))] > 0 else -theirs
        np.testing.assert_allclose(ours_vector, aligned, atol=1e-10)


@pytest.mark.parametrize(("seed", "rows", "columns"), [(4, 6, 3), (5, 10, 10), (6, 4, 9)])
def test_a_singular_value_decomposition(seed: int, rows: int, columns: int) -> None:
    rng = random.Random(seed)
    matrix = [[rng.gauss(0.0, 1.0) for _ in range(columns)] for _ in range(rows)]

    ours = singular_value_decomposition(matrix, tolerance=1e-14, max_sweeps=60)
    theirs = np.linalg.svd(np.asarray(matrix), compute_uv=False)

    np.testing.assert_allclose(ours.singular_values, theirs, rtol=1e-11)


@pytest.mark.parametrize(("seed", "size"), [(7, 4), (8, 15)])
def test_a_cholesky_factor(seed: int, size: int) -> None:
    matrix = _symmetric(seed, size)

    ours = cholesky(matrix)
    theirs = np.linalg.cholesky(np.asarray(matrix))

    np.testing.assert_allclose(np.asarray(ours.lower), theirs, rtol=1e-12, atol=1e-12)


def test_least_squares() -> None:
    rng = random.Random(9)
    design = [[1.0, rng.gauss(0.0, 1.0), rng.gauss(0.0, 2.0)] for _ in range(40)]
    target = [0.5 + 2.0 * row[1] - 0.7 * row[2] + rng.gauss(0.0, 0.1) for row in design]

    ours = least_squares(design, target, maximum_condition=1e8)
    theirs, *_ = np.linalg.lstsq(np.asarray(design), np.asarray(target), rcond=None)

    np.testing.assert_allclose(ours.coefficients, theirs, rtol=1e-11)
