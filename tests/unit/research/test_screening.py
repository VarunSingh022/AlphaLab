"""The reference screening, figure by figure, and the cross-check that holds others to it (v4.3).

The accounting is worked by hand on two assets over three periods. The
integration test ``test_screening_agrees_with_the_event_path.py`` holds the
same accounting to the canonical engine's.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import pytest

from alphalab.research.exceptions import ResearchValidationError
from alphalab.research.screening import (
    REFERENCE_SCREENING,
    ScreeningCandidate,
    ScreeningDisagreementError,
    ScreeningPanel,
    ScreeningScore,
    cross_check_screening,
)

PANEL = ScreeningPanel(
    ("A", "B"),
    ((0.10, -0.05), (-0.20, 0.10), (0.05, 0.00)),
    252.0,
)
#: Half in each, then all in A, then a quarter in B and the rest in cash.
CANDIDATE = ScreeningCandidate("rotation", ((0.5, 0.5), (1.0, 0.0), (0.0, 0.25)))
RATE = 0.01


def _by_hand() -> tuple[list[float], list[float]]:
    """Each period's return and turnover, from the module's formulas."""

    # Period 0: from cash. Turnover 1.0; r0 = 0.5*0.10 + 0.5*-0.05 - 0.01*1.0 = 0.015.
    r0 = 0.5 * 0.10 + 0.5 * -0.05 - RATE * 1.0
    drifted = (0.5 * 1.10 / (1 + r0), 0.5 * 0.95 / (1 + r0))
    t1 = abs(1.0 - drifted[0]) + abs(0.0 - drifted[1])
    r1 = 1.0 * -0.20 - RATE * t1
    drifted = (1.0 * 0.80 / (1 + r1), 0.0)
    t2 = abs(0.0 - drifted[0]) + abs(0.25 - drifted[1])
    r2 = 0.25 * 0.00 - RATE * t2
    return [r0, r1, r2], [1.0, t1, t2]


def test_a_candidate_is_scored_as_the_accounting_says() -> None:
    returns, turnovers = _by_hand()

    (score,) = REFERENCE_SCREENING.evaluate(PANEL, [CANDIDATE], RATE, keep_returns=True)

    assert score.label == "rotation"
    assert score.returns == pytest.approx(returns, rel=1e-15)
    assert score.turnover == pytest.approx(sum(turnovers), rel=1e-15)
    assert score.costs == pytest.approx(RATE * sum(turnovers), rel=1e-15)
    growth = math.prod(1 + r for r in returns)
    assert score.growth == pytest.approx(growth, rel=1e-15)
    mean = sum(returns) / 3
    volatility = math.sqrt(sum((r - mean) ** 2 for r in returns) / 2)
    assert score.mean == pytest.approx(mean, rel=1e-15)
    assert score.volatility == pytest.approx(volatility, rel=1e-14)
    assert score.sharpe == pytest.approx(mean / volatility * math.sqrt(252.0), rel=1e-14)
    # The peak is after the first period; the last period's fee deepens the fall.
    wealth = [1 + returns[0], (1 + returns[0]) * (1 + returns[1]), growth]
    peak = max(1.0, wealth[0])
    assert score.max_drawdown == pytest.approx(1 - min(wealth[1:]) / peak, rel=1e-14)
    assert wealth[2] < wealth[1]


def test_returns_are_kept_only_when_asked_for() -> None:
    (score,) = REFERENCE_SCREENING.evaluate(PANEL, [CANDIDATE], RATE)

    assert score.returns is None


def test_one_period_has_no_volatility_and_a_flat_book_no_sharpe() -> None:
    one = ScreeningPanel(("A",), ((0.03,),), 12.0)
    flat = ScreeningPanel(("A",), ((0.0,), (0.0,)), 12.0)

    (single,) = REFERENCE_SCREENING.evaluate(one, [ScreeningCandidate("a", ((1.0,),))], 0.0)
    (still,) = REFERENCE_SCREENING.evaluate(flat, [ScreeningCandidate("a", ((1.0,), (1.0,)))], 0.0)

    assert single.volatility is None and single.sharpe is None
    assert single.growth == pytest.approx(1.03)
    assert still.volatility == 0.0 and still.sharpe is None
    assert still.max_drawdown == 0.0


def test_a_short_book_drifts_and_draws_down() -> None:
    panel = ScreeningPanel(("A",), ((0.10,), (0.10,)), 252.0)

    (score,) = REFERENCE_SCREENING.evaluate(
        panel, [ScreeningCandidate("short", ((-1.0,), (-1.0,)))], 0.0, keep_returns=True
    )

    # Short one unit of wealth: -10%; the short has grown to -1.1/0.9 of the wealth,
    # and trading back to -1.0 buys the difference.
    assert score.returns == pytest.approx([-0.10, -0.10])
    assert score.turnover == pytest.approx(1.0 + abs(-1.0 - (-1.0 * 1.1 / 0.9)))
    assert score.max_drawdown == pytest.approx(1 - 0.81)


@pytest.mark.parametrize(
    ("assets", "returns", "periods", "match"),
    [
        ((), ((),), 252.0, "at least one asset"),
        (("A", "A"), ((0.0, 0.0),), 252.0, "each asset once"),
        (("A", " "), ((0.0, 0.0),), 252.0, "none blank"),
        (("A",), (), 252.0, "at least one period"),
        (("A",), ((0.0, 0.1),), 252.0, "2 values for 1 assets"),
        (("A",), ((float("nan"),),), 252.0, "must be finite"),
        (("A",), ((-1.0,),), 252.0, "fall by all of itself"),
        (("A",), ((0.0,),), 0.0, "must be positive"),
        (("A",), ((True,),), 252.0, "real number"),
    ],
)
def test_a_panel_refuses_what_it_cannot_score(
    assets: tuple[str, ...],
    returns: tuple[tuple[float, ...], ...],
    periods: float,
    match: str,
) -> None:
    with pytest.raises(ResearchValidationError, match=match):
        ScreeningPanel(assets, returns, periods)


def test_a_candidate_is_labelled_and_finite() -> None:
    with pytest.raises(ResearchValidationError, match="labelled"):
        ScreeningCandidate(" ", ((1.0,),))
    with pytest.raises(ResearchValidationError, match="finite"):
        ScreeningCandidate("x", ((float("inf"),),))


@pytest.mark.parametrize(
    ("weights", "rate", "match"),
    [
        (((0.5, 0.5), (1.0, 0.0)), 0.0, "2 periods of weights for a panel of 3"),
        (((0.5,), (1.0,), (0.0,)), 0.0, "for a panel of 3 periods and 2 assets"),
        (((0.5, 0.5), (1.0, 0.0), (0.0, 0.25)), -0.01, "not negative"),
        (((0.5, 0.5), (1.0, 0.0), (0.0, 0.25)), float("nan"), "must be finite"),
    ],
)
def test_evaluation_refuses_a_candidate_that_does_not_fit_the_panel(
    weights: tuple[tuple[float, ...], ...], rate: float, match: str
) -> None:
    with pytest.raises(ResearchValidationError, match=match):
        REFERENCE_SCREENING.evaluate(PANEL, [ScreeningCandidate("x", weights)], rate)


# --------------------------------------------------------------------------- #
# The cross-check
# --------------------------------------------------------------------------- #


@dataclass
class _Off:
    """An evaluator that moves one figure of every score by ``by``, relatively."""

    figure: str = "growth"
    by: float = 0.0
    relabel: bool = False
    drop: bool = False

    @property
    def name(self) -> str:
        return "an evaluator off by a little"

    def evaluate(
        self,
        panel: ScreeningPanel,
        candidates: Sequence[ScreeningCandidate],
        cost_rate: float,
        *,
        keep_returns: bool = False,
    ) -> tuple[ScreeningScore, ...]:
        scores = REFERENCE_SCREENING.evaluate(panel, candidates, cost_rate)
        moved = []
        for score in scores:
            value = getattr(score, self.figure)
            changes: dict[str, Any] = {
                self.figure: None if value is None else value * (1 + self.by)
            }
            score = replace(score, **changes)
            if self.relabel:
                score = replace(score, label=score.label + "'")
            moved.append(score)
        return tuple(moved[:-1] if self.drop else moved)


def test_a_cross_check_returns_the_reference_s_scores_when_they_agree() -> None:
    checked = cross_check_screening(_Off(by=1e-12), PANEL, [CANDIDATE], RATE, tolerance=1e-9)

    assert checked == REFERENCE_SCREENING.evaluate(PANEL, [CANDIDATE], RATE)


@pytest.mark.parametrize(
    "figure", ["growth", "mean", "max_drawdown", "turnover", "costs", "sharpe"]
)
def test_a_cross_check_names_the_figure_that_disagrees(figure: str) -> None:
    with pytest.raises(ScreeningDisagreementError, match=f"{figure} of 'rotation'"):
        cross_check_screening(_Off(figure, by=1e-6), PANEL, [CANDIDATE], RATE, tolerance=1e-9)


@dataclass
class _NoVolatility(_Off):
    """An evaluator that leaves out every score's volatility."""

    def evaluate(
        self,
        panel: ScreeningPanel,
        candidates: Sequence[ScreeningCandidate],
        cost_rate: float,
        *,
        keep_returns: bool = False,
    ) -> tuple[ScreeningScore, ...]:
        return tuple(
            replace(score, volatility=None)
            for score in REFERENCE_SCREENING.evaluate(panel, candidates, cost_rate)
        )


def test_a_cross_check_refuses_a_missing_figure() -> None:
    with pytest.raises(ScreeningDisagreementError, match="volatility of 'rotation' is None"):
        cross_check_screening(_NoVolatility(), PANEL, [CANDIDATE], RATE, tolerance=1e-9)


def test_a_cross_check_refuses_another_label_or_a_missing_score() -> None:
    with pytest.raises(ScreeningDisagreementError, match='scored "rotation\'"'):
        cross_check_screening(_Off(relabel=True), PANEL, [CANDIDATE], RATE, tolerance=1e-9)
    with pytest.raises(ScreeningDisagreementError, match="0 scores for 1 candidates"):
        cross_check_screening(_Off(drop=True), PANEL, [CANDIDATE], RATE, tolerance=1e-9)


@pytest.mark.parametrize("tolerance", [0.0, -1.0, float("nan"), True])
def test_a_cross_check_states_a_positive_tolerance(tolerance: float) -> None:
    with pytest.raises(ResearchValidationError):
        cross_check_screening(_Off(), PANEL, [CANDIDATE], RATE, tolerance=tolerance)
