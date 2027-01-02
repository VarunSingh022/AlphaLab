"""A book that holds nothing of most things, or all it may of some, is rebalanced (V45-F57).

Construction with trading costs is solved side by side of the current book. Where an asset rests
at nothing or at its bound the multipliers it is certified by are not unique, and until v4.5 about
one such problem in ninety ended with no answer: every side its certificate asked for had been
solved. Most of a real book is at nothing or at a bound. Found by experiment S45-09, whose run
stopped for it.

The answers are held to the objective itself. Its constraints do not depend on the current book,
so the optimum of any problem that differs only in the book is a point this one could have chosen.
"""

from __future__ import annotations

import math
import random
from dataclasses import replace

import pytest

from alphalab.analytics.risk_model import Classification, CovarianceMatrix, FactorLoadings
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ConstructionStatus,
    ExpectedReturns,
    ExposureRange,
    FactorBound,
    GroupVolatilityLimit,
    LinearCosts,
    MeanVariance,
    SolverSettings,
    WeightBounds,
    construct,
)

SETTINGS = SolverSettings(1e-9, 1e-9, 5000)


def _problem(seed: int, *, one_sided: bool) -> ConstructionProblem:
    """A long-short book in two countries, each asset held at nothing, at a bound or between."""

    rng = random.Random(seed)
    size = rng.choice([6, 10, 14, 18])
    names = [f"A{index:02d}" for index in range(size)]
    loadings = FactorLoadings.of(
        {
            name: {
                "X": rng.uniform(0.8, 1.2) if index % 2 else 0.0,
                "Y": 0.0 if index % 2 else rng.uniform(0.8, 1.2),
            }
            for index, name in enumerate(names)
        },
        source="drawn", lineage={"X": "drawn", "Y": "drawn"}, as_of=None,
    )  # fmt: skip
    between = CovarianceMatrix.of(
        {"X": {"X": 6e-4, "Y": 4e-4}, "Y": {"X": 4e-4, "Y": 6e-4}},
        currency="EUR", period="1W", source="drawn", observations=None,
    )  # fmt: skip
    risk = CovarianceMatrix.factor_model(
        loadings, between, {name: rng.uniform(5e-4, 1.5e-3) for name in names}
    )
    sought = {name: rng.gauss(0.0, 0.006) for name in names}
    held = {name: rng.choice([0.0, 0.15, -0.15, rng.uniform(-0.15, 0.15)]) for name in names}
    buying = {name: rng.choice([0.0005, 0.0045]) for name in names}
    selling = {name: 0.0005 if one_sided else buying[name] for name in names}
    return ConstructionProblem(
        risk,
        MeanVariance(
            ExpectedReturns(sought, "EUR", "1W", "drawn"), 10.0,
            LinearCosts(held, buying, selling if one_sided else None),
        ),
        ConstraintSet(
            ExposureRange.exactly(0.0),
            WeightBounds.uniform(-0.15, 0.15),
            max_gross_exposure=1.5 if size > 10 else 0.9,
            factors=(
                FactorBound(loadings, "X", -0.02, 0.02),
                FactorBound(loadings, "Y", -0.02, 0.02),
            ),
        ),
        SETTINGS,
    )  # fmt: skip


def _worth(problem: ConstructionProblem, weights: dict[str, float]) -> float:
    """The objective worked out here: what is expected, less risk, less what getting there costs."""

    objective, risk = problem.objective, problem.covariance
    assert isinstance(objective, MeanVariance) and isinstance(risk, CovarianceMatrix)
    costs = objective.costs
    assert costs is not None
    names = list(weights)
    return math.fsum(
        [
            *(objective.expected_returns.values[a] * weights[a] for a in names),
            *(-5.0 * weights[a] * risk.covariance(a, b) * weights[b] for a in names for b in names),
            *(
                -costs.sides(a)[weights[a] < costs.current[a]] * abs(weights[a] - costs.current[a])
                for a in names
            ),
        ]
    )


#: The problems of the first fifteen hundred that v4.4 gave no answer to; and those of as many with
#: a rate for each side, which v4.4 could not state, that its method would not have.
ONE_RATE = (39, 68, 88, 145, 205, 213, 221, 236, 393, 586, 798, 857, 957, 1086, 1191, 1236, 1320)
TWO_RATES = (153, 345, 500, 519, 1110, 1133)
STUCK = [*((seed, False) for seed in ONE_RATE), *((seed, True) for seed in TWO_RATES)]


@pytest.mark.parametrize(("seed", "one_sided"), STUCK)
def test_the_best_way_from_a_corner_is_found(seed: int, one_sided: bool) -> None:
    problem = _problem(seed, one_sided=one_sided)
    answer = construct(problem)
    assert answer.status is ConstructionStatus.OPTIMAL, answer.diagnostics.detail
    best = _worth(problem, dict(answer.require_weights()))
    objective = problem.objective
    assert isinstance(objective, MeanVariance) and objective.costs is not None
    costs, rng, compared = objective.costs, random.Random(seed), 0
    for step in (1e-7, 1e-5, 1e-3, 3e-2):
        for _ in range(6):
            held = {name: at + rng.uniform(-step, step) for name, at in costs.current.items()}
            other = construct(
                replace(problem, objective=replace(objective, costs=replace(costs, current=held)))
            )
            if other.weights is not None:
                compared += 1
                assert _worth(problem, dict(other.weights)) <= best + 1e-12
    assert compared >= 20


def test_every_book_at_a_corner_is_answered() -> None:
    said = [construct(_problem(seed, one_sided=seed % 2 == 0)) for seed in range(2000, 2150)]
    assert all(answer.status is ConstructionStatus.OPTIMAL for answer in said)


def test_an_answer_says_how_it_was_certified() -> None:
    details = [construct(_problem(seed, one_sided=both)).diagnostics.detail for seed, both in STUCK]
    corner = [detail for detail in details if "at a degenerate vertex" in detail]
    assert corner and all("no way to trade from it lowers the objective" in d for d in corner)
    # The others were sent to an orthant that was lower, and certified there as any is.
    assert all("subgradient condition" in d for d in details if d not in corner)


def test_it_holds_under_a_limit_on_a_groups_volatility() -> None:
    """Half the universe allowed most of the volatility it would have had."""

    for seed in ONE_RATE[:6]:
        problem = _problem(seed, one_sided=False)
        country = Classification(
            "country", {n: str(k % 2) for k, n in enumerate(problem.universe)}, "drawn", None
        )
        free = dict(construct(problem).require_weights())
        group = [name for k, name in enumerate(problem.universe) if k % 2 == 0]
        risk = problem.covariance
        assert isinstance(risk, CovarianceMatrix)
        alone = math.sqrt(
            math.fsum(free[a] * risk.covariance(a, b) * free[b] for a in group for b in group)
        )
        limit = GroupVolatilityLimit(country, "0", round(0.95 * alone, 6))
        answer = construct(
            replace(problem, constraints=replace(problem.constraints, group_volatility=(limit,)))
        )
        assert answer.status is ConstructionStatus.OPTIMAL, answer.diagnostics.detail
        assert _worth(problem, dict(answer.require_weights())) < _worth(problem, free)
