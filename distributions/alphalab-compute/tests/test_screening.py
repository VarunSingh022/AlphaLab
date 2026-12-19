"""NumPyScreening scores as the reference does (ADR-0057, GAP-32).

Held to the core's ReferenceScreening by ``cross_check_screening`` over
generated panels -- long, short and cash, flat and moving, one period and
many, with and without a fee -- and figure by figure where the reference's
accounting is worked by hand in the core's own suite.
"""

from __future__ import annotations

import random

import pytest
from alphalab_compute import NumPyScreening, __version__

from alphalab.research.exceptions import ResearchValidationError
from alphalab.research.screening import (
    REFERENCE_SCREENING,
    ScreeningCandidate,
    ScreeningPanel,
    cross_check_screening,
)

TOLERANCE = 1e-10


def _space(
    seed: int, periods: int, width: int, count: int
) -> tuple[ScreeningPanel, list[ScreeningCandidate]]:
    rng = random.Random(seed)
    assets = tuple(f"A{index}" for index in range(width))
    returns = tuple(tuple(rng.gauss(0.0005, 0.02) for _ in assets) for _ in range(periods))
    candidates = []
    for index in range(count):
        style = index % 3
        rows = []
        for _ in range(periods):
            if style == 0:  # long only, some cash
                raw = [rng.random() for _ in assets]
                scale = rng.uniform(0.3, 1.0) / sum(raw)
                rows.append(tuple(value * scale for value in raw))
            elif style == 1:  # long and short
                rows.append(tuple(rng.uniform(-0.5, 0.5) for _ in assets))
            else:  # mostly unchanged, sometimes flat
                rows.append(
                    tuple(0.0 for _ in assets)
                    if rng.random() < 0.2
                    else rows[-1]
                    if rows
                    else tuple(1.0 / width for _ in assets)
                )
        candidates.append(ScreeningCandidate(f"candidate {index}", tuple(rows)))
    return ScreeningPanel(assets, returns, 252.0), candidates


def test_the_name_says_whose_arithmetic_a_score_is() -> None:
    assert (
        NumPyScreening().name
        == f"alphalab-compute {__version__} screening (NumPy {__import__('numpy').__version__})"
    )


@pytest.mark.parametrize(
    ("seed", "periods", "width", "count"), [(1, 1, 3, 6), (2, 40, 5, 12), (3, 250, 20, 30)]
)
@pytest.mark.parametrize("rate", [0.0, 0.001])
def test_the_scores_are_the_reference_s(
    seed: int, periods: int, width: int, count: int, rate: float
) -> None:
    panel, candidates = _space(seed, periods, width, count)

    checked = cross_check_screening(NumPyScreening(), panel, candidates, rate, tolerance=TOLERANCE)

    assert len(checked) == count


def test_each_period_s_return_is_the_reference_s() -> None:
    panel, candidates = _space(4, 60, 6, 9)

    ours = NumPyScreening().evaluate(panel, candidates, 0.002, keep_returns=True)
    reference = REFERENCE_SCREENING.evaluate(panel, candidates, 0.002, keep_returns=True)

    for theirs, mine in zip(ours, reference, strict=True):
        assert theirs.returns is not None and mine.returns is not None
        assert theirs.returns == pytest.approx(mine.returns, rel=TOLERANCE, abs=1e-15)


def test_no_candidate_is_no_score_and_a_misfit_is_refused_as_the_reference_refuses() -> None:
    panel, candidates = _space(5, 10, 3, 1)

    assert NumPyScreening().evaluate(panel, [], 0.0) == ()
    with pytest.raises(ResearchValidationError, match="periods of weights"):
        NumPyScreening().evaluate(
            panel, [ScreeningCandidate("short", candidates[0].weights[:-1])], 0.0
        )
    with pytest.raises(ResearchValidationError, match="not negative"):
        NumPyScreening().evaluate(panel, candidates, -0.1)
