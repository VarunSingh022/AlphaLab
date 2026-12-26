"""A Gaussian hidden Markov model over several series at once (v4.4, ledger FUT-052).

FUT-052's completion criteria: a GaussianHMM over ``d`` series with a full
covariance per state, recovered from simulated data within its standard
errors, refusing a singular covariance as it refuses a collapsing variance.
The standard errors were also checked against the spread of the estimates over
40 simulated samples of 800 observations (ratios 0.84 to 1.09), recorded in
the ledger entry.
"""

from __future__ import annotations

import functools
import math
import random

import pytest

from alphalab.common.estimate import NumericalClass
from alphalab.econometrics import (
    MULTIVARIATE_GAUSSIAN_HMM_METHOD,
    CollapsedStateError,
    EconometricsInputError,
    QuantileStart,
    RegimeFit,
    fit_gaussian_hmm,
    fit_multivariate_gaussian_hmm,
)
from alphalab.econometrics.series import system_identity

TRUTH = {
    "state_1_mean_1": -0.5,
    "state_1_mean_2": 0.2,
    "state_2_mean_1": 1.0,
    "state_2_mean_2": -0.8,
    "state_1_covariance_1_1": 0.5,
    "state_1_covariance_1_2": 0.15,
    "state_1_covariance_2_2": 0.3,
    "state_2_covariance_1_1": 1.5,
    "state_2_covariance_1_2": -0.6,
    "state_2_covariance_2_2": 1.0,
    "transition_1_1": 0.95,
    "transition_1_2": 0.05,
    "transition_2_1": 0.1,
    "transition_2_2": 0.9,
}


def _simulate(seed: int, length: int) -> tuple[list[list[float]], list[int]]:
    """Two series from TRUTH's chain, each state's pair drawn through its covariance's factor."""

    generator = random.Random(seed)
    factors = []
    for k in (1, 2):
        a = TRUTH[f"state_{k}_covariance_1_1"]
        b = TRUTH[f"state_{k}_covariance_1_2"]
        c = TRUTH[f"state_{k}_covariance_2_2"]
        first = math.sqrt(a)
        lower = b / first
        factors.append((first, lower, math.sqrt(c - lower * lower)))
    state, xs, ys, path = 0, [], [], []
    for t in range(length):
        if t:
            stay = TRUTH[f"transition_{state + 1}_{state + 1}"]
            state = state if generator.random() < stay else 1 - state
        first, lower, second = factors[state]
        z1, z2 = generator.gauss(0.0, 1.0), generator.gauss(0.0, 1.0)
        xs.append(TRUTH[f"state_{state + 1}_mean_1"] + first * z1)
        ys.append(TRUTH[f"state_{state + 1}_mean_2"] + lower * z1 + second * z2)
        path.append(state + 1)
    return [xs, ys], path


@functools.cache
def _fitted() -> tuple[RegimeFit, list[list[float]], list[int]]:
    series, path = _simulate(1, 1_200)
    fit = fit_multivariate_gaussian_hmm(
        series,
        states=2,
        start=QuantileStart(0.9),
        tolerance=1e-8,
        max_iterations=500,
        step=1e-4,
    )
    return fit, series, path


def test_the_model_is_recovered_within_its_standard_errors() -> None:
    fit, _, _ = _fitted()
    estimate = fit.estimate

    for name, truth in TRUTH.items():
        error = estimate.standard_errors[name]
        assert error > 0.0, name
        assert abs(estimate.parameters[name] - truth) <= 3.0 * error, (
            name,
            estimate.parameters[name],
            error,
        )
    for k in (1, 2):
        assert (
            estimate.parameters[f"initial_{k}"] in (0.0, 1.0)
            or 0.0 <= estimate.parameters[f"initial_{k}"] <= 1.0
        )


def test_the_path_and_the_probabilities_find_the_regimes() -> None:
    fit, _, path = _fitted()

    agreement = sum(a == b for a, b in zip(fit.path, path, strict=True)) / len(path)
    assert agreement > 0.9
    for filtered, smoothed in zip(fit.filtered, fit.smoothed, strict=True):
        assert math.isclose(math.fsum(filtered), 1.0, rel_tol=1e-12)
        assert math.isclose(math.fsum(smoothed), 1.0, rel_tol=1e-12)


def test_the_estimate_states_its_problem_and_its_class() -> None:
    fit, series, _ = _fitted()
    estimate = fit.estimate

    assert estimate.method == MULTIVARIATE_GAUSSIAN_HMM_METHOD
    assert estimate.data_id == system_identity(series)
    assert estimate.numerical_class is NumericalClass.HOST_LIBM
    assert estimate.settings["series"] == 2
    assert estimate.settings["states"] == 2
    assert estimate.settings["start"] == "quantile"
    assert fit.states == 2
    # The labelling: ascending first mean.
    assert estimate.parameters["state_1_mean_1"] < estimate.parameters["state_2_mean_1"]
    assert estimate.convergence is not None
    assert estimate.convergence.iterations >= 1


def test_an_explicit_start_at_the_answer_converges_to_it() -> None:
    fit, series, _ = _fitted()
    start = {
        name: value
        for name, value in fit.estimate.parameters.items()
        if not name.startswith("initial_")
    }
    start["initial_1"], start["initial_2"] = 0.5, 0.5
    start["transition_1_2"] = 1.0 - start["transition_1_1"]
    start["transition_2_1"] = 1.0 - start["transition_2_2"]

    again = fit_multivariate_gaussian_hmm(
        series, states=2, start=start, tolerance=1e-8, max_iterations=500, step=1e-4
    )

    assert again.log_likelihood == pytest.approx(fit.log_likelihood, abs=1e-5)
    assert again.estimate.settings["start"] == "explicit"


def test_a_state_collapsing_onto_a_line_is_refused_as_a_collapsing_variance() -> None:
    """The second half's two series lie on one line: that state's covariance is singular."""

    generator = random.Random(5)
    xs = [generator.gauss(0.0, 1.0) for _ in range(150)]
    ys = [generator.gauss(0.0, 1.0) for _ in range(150)]
    for _ in range(150):
        value = 4.0 + generator.gauss(0.0, 0.3)
        xs.append(value)
        ys.append(2.0 * value - 1.0)
    start = {
        "state_1_mean_1": 0.0,
        "state_1_mean_2": 0.0,
        "state_1_covariance_1_1": 1.0,
        "state_1_covariance_1_2": 0.0,
        "state_1_covariance_2_2": 1.0,
        "state_2_mean_1": 4.0,
        "state_2_mean_2": 7.0,
        "state_2_covariance_1_1": 0.5,
        "state_2_covariance_1_2": 0.2,
        "state_2_covariance_2_2": 1.0,
        "transition_1_1": 0.99,
        "transition_1_2": 0.01,
        "transition_2_1": 0.01,
        "transition_2_2": 0.99,
        "initial_1": 1.0,
        "initial_2": 0.0,
    }

    with pytest.raises(CollapsedStateError) as raised:
        fit_multivariate_gaussian_hmm(
            [xs, ys], states=2, start=start, tolerance=1e-8, max_iterations=200, step=1e-4
        )
    assert raised.value.state == 2


def test_one_series_is_the_univariate_models() -> None:
    series, _ = _simulate(2, 200)
    with pytest.raises(EconometricsInputError, match="two series at least"):
        fit_multivariate_gaussian_hmm(
            [series[0]],
            states=2,
            start=QuantileStart(0.9),
            tolerance=1e-8,
            max_iterations=50,
            step=1e-4,
        )
    # The univariate model is unchanged, and fits the one series.
    assert (
        fit_gaussian_hmm(
            series[0],
            states=2,
            start=QuantileStart(0.9),
            tolerance=1e-8,
            max_iterations=500,
            step=1e-4,
        ).states
        == 2
    )


@pytest.mark.parametrize(
    ("series", "found"),
    [
        ([[1.0, 2.0] * 30, [3.0, 1.0] * 29], "values and series 1"),
        ([[1.0] * 60, [float(t % 7) for t in range(60)]], "does not vary"),
        ([[float(t % 5) for t in range(60)], [2.0 * (t % 5) + 1.0 for t in range(60)]], "singular"),
        ([[float(t % 5) for t in range(30)], [float(t % 3) for t in range(30)]], "at least"),
    ],
    ids=["lengths", "constant", "collinear", "short"],
)
def test_data_that_cannot_hold_the_model_is_refused(series: list[list[float]], found: str) -> None:
    with pytest.raises(EconometricsInputError, match=found):
        fit_multivariate_gaussian_hmm(
            series, states=2, start=QuantileStart(0.9), tolerance=1e-8, max_iterations=50, step=1e-4
        )


def test_a_malformed_explicit_start_is_refused() -> None:
    _, series, _ = _fitted()
    start = {**TRUTH, "initial_1": 0.5, "initial_2": 0.5}

    def fit(given: dict[str, float]) -> RegimeFit:
        return fit_multivariate_gaussian_hmm(
            series, states=2, start=given, tolerance=1e-8, max_iterations=50, step=1e-4
        )

    with pytest.raises(EconometricsInputError, match="names every parameter"):
        fit({k: v for k, v in start.items() if k != "initial_2"})
    with pytest.raises(EconometricsInputError, match="not positive definite"):
        fit({**start, "state_1_covariance_1_2": 10.0})
    with pytest.raises(EconometricsInputError, match="is a distribution"):
        fit({**start, "transition_1_1": 0.5})
    with pytest.raises(EconometricsInputError, match="not a finite number"):
        fit({**start, "state_2_mean_2": math.nan})
    alike = dict(start)
    for name in [n for n in start if n.startswith("state_2")]:
        alike[name] = start[name.replace("state_2", "state_1")]
    with pytest.raises(EconometricsInputError, match="starts as another state"):
        fit(alike)
