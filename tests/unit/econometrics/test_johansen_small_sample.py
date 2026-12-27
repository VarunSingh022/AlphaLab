"""Johansen's tests with a stated small-sample correction (v4.4, ledger FUT-053).

The asymptotic tables over-reject a true null in a small sample. Reinsel and
Ahn's correction scales each statistic by ``(T - p k) / T``; FUT-053's
completion criterion is that, at 100 observations, each case's corrected 5
percent test rejects a true null within three standard deviations of 5 percent.
The null is simulated as each case's table assumes it: no cointegration, and
the deterministic terms the case allows in the levels.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

import pytest

from alphalab.econometrics import (
    EconometricsInputError,
    FixedLags,
    JohansenCase,
    SmallSampleCorrection,
    johansen,
)


def _run(
    series: Sequence[Sequence[float]],
    case: JohansenCase,
    lags: int,
    correction: SmallSampleCorrection | None,
) -> object:
    return johansen(
        series,
        case=case,
        lags=FixedLags(lags),
        tolerance=1e-12,
        max_iterations=200,
        maximum_condition=1e12,
        correction=correction,
    )


def _null(
    generator: random.Random, length: int, count: int, case: JohansenCase
) -> list[list[float]]:
    """``count`` independent random walks with the deterministic terms ``case`` allows."""

    drifting = case in (JohansenCase.UNRESTRICTED_CONSTANT, JohansenCase.RESTRICTED_TREND)
    walks = []
    for series in range(count):
        level, path = 0.0, []
        for t in range(length):
            step = generator.gauss(0.0, 1.0)
            if drifting:
                step += 0.5 * (series + 1)
            if case is JohansenCase.UNRESTRICTED_TREND:
                step += 0.5 + 0.02 * (series + 1) * t
            level += step
            path.append(level)
        walks.append(path)
    return walks


def _system(seed: int = 3) -> list[list[float]]:
    generator = random.Random(seed)
    trend = 0.0
    first, second = [], []
    for _ in range(80):
        trend += generator.gauss(0.0, 1.0)
        first.append(trend + generator.gauss(0.0, 0.5))
        second.append(0.5 * trend + generator.gauss(0.0, 0.5))
    return [first, second]


def test_the_corrected_statistic_is_the_scaled_one_and_the_rest_is_unchanged() -> None:
    series = _system()
    plain = johansen(
        series,
        case=JohansenCase.RESTRICTED_CONSTANT,
        lags=FixedLags(2),
        tolerance=1e-12,
        max_iterations=200,
        maximum_condition=1e12,
    )
    corrected = johansen(
        series,
        case=JohansenCase.RESTRICTED_CONSTANT,
        lags=FixedLags(2),
        tolerance=1e-12,
        max_iterations=200,
        maximum_condition=1e12,
        correction=SmallSampleCorrection.REINSEL_AHN,
    )
    observations, order, count = plain.observations, plain.lags + 1, plain.variables
    factor = (observations - count * order) / observations

    assert plain.correction is None
    assert corrected.correction is SmallSampleCorrection.REINSEL_AHN
    for before, after in zip(plain.ranks, corrected.ranks, strict=True):
        assert before.uncorrected_trace is None and before.uncorrected_maximum_eigenvalue is None
        assert after.uncorrected_trace == before.trace
        assert after.uncorrected_maximum_eigenvalue == before.maximum_eigenvalue
        assert after.trace == pytest.approx(before.trace * factor, rel=4e-16)
        assert after.maximum_eigenvalue == pytest.approx(
            before.maximum_eigenvalue * factor, rel=4e-16
        )
        assert after.trace < before.trace
        assert after.eigenvalue == before.eigenvalue
        assert after.trace_critical_values == before.trace_critical_values
        assert after.trace_critical_values.observations is None, "the tables stay asymptotic"
    # The correction is a stated choice, so it is in the estimate's identity;
    # an uncorrected test's settings, and so its identity, are what they were.
    assert "small_sample_correction" not in plain.estimate.settings
    assert corrected.estimate.settings["small_sample_correction"] == "reinsel_ahn"
    assert corrected.estimate.parameters == plain.estimate.parameters
    assert corrected.estimate.estimate_id != plain.estimate.estimate_id


@pytest.mark.parametrize("case", list(JohansenCase), ids=lambda case: case.value)
def test_the_corrected_test_holds_its_size_at_100_observations(case: JohansenCase) -> None:
    """FUT-053's completion criterion, for two series and one lagged difference."""

    generator = random.Random(4_400_053)
    replications = 2_000
    corrected = uncorrected = 0
    for _ in range(replications):
        test = _run(_null(generator, 102, 2, case), case, 1, SmallSampleCorrection.REINSEL_AHN)
        rank = test.ranks[0]  # type: ignore[attr-defined]
        critical = rank.trace_critical_values.values[0.05]
        corrected += rank.trace > critical
        uncorrected += rank.uncorrected_trace > critical
    deviation = math.sqrt(0.05 * 0.95 / replications)

    assert abs(corrected / replications - 0.05) <= 3.0 * deviation, corrected / replications
    assert uncorrected >= corrected, "the correction only ever lowers a statistic"


def test_a_correction_that_is_not_one_is_refused() -> None:
    with pytest.raises(EconometricsInputError, match="SmallSampleCorrection or None"):
        _run(_system(), JohansenCase.NONE, 1, "reinsel_ahn")  # type: ignore[arg-type]


def test_a_correction_with_no_degrees_of_freedom_left_is_refused() -> None:
    generator = random.Random(9)
    series = [[generator.gauss(0.0, 1.0) for _ in range(22)] for _ in range(12)]

    with pytest.raises(EconometricsInputError, match="no degrees of freedom"):
        _run(series, JohansenCase.NONE, 1, SmallSampleCorrection.REINSEL_AHN)
