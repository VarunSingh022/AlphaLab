"""Construction under limits that depend on a portfolio's size (v4.4, ADR-0088).

Maximum diversification within a turnover limit or a volatility cap, a volatility limit on
one group under every objective solved by quadratic programs, and a cap under a quadratic
objective of the protocol. Three assets make a two-dimensional problem, so a fine grid over
the constraints sees anything better; the exact enumerator confirms the first-order
conditions in fractions.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal as D

import pytest

from alphalab.analytics.risk_model import (
    Classification,
    CovarianceMatrix,
    FactorLoadings,
    FactorStructure,
)
from alphalab.portfolio_optimizer import (
    BoxUncertainty,
    CardinalityOutcome,
    ConstraintSet,
    ConstructionInputError,
    ConstructionProblem,
    ConstructionResult,
    ConstructionStatus,
    Convexity,
    EllipsoidalUncertainty,
    ExpectedReturns,
    ExposureRange,
    GroupVolatilityLimit,
    LinearCosts,
    MaximumDiversification,
    MaximumReturn,
    MeanVariance,
    MinimumVariance,
    NearestRiskParity,
    Objective,
    QuadraticForm,
    RiskParity,
    RobustMeanVariance,
    SolverSettings,
    TurnoverLimit,
    WeightBounds,
    construct,
    construct_with_cardinality,
    construction,
)
from alphalab.portfolio_optimizer.volatility_limits import SETTLED_WITH_ROOM
from tests.unit.portfolio_optimizer.qp_reference import Row, exact_optimum

ROWS = ((0.04, 0.01, 0.0), (0.01, 0.09, 0.02), (0.0, 0.02, 0.16))
SIGMA = (0.2, 0.3, 0.4)
SETTINGS = SolverSettings(1e-10, 1e-10, 2000)
FULL = ExposureRange.exactly(1.0)
LONG = WeightBounds.long_only(None)
HELD = {"A": 0.0, "B": 0.0, "C": 1.0}
MU = ExpectedReturns({"A": 0.01, "B": 0.03, "C": 0.05}, "USD", "1M", "unit forecast")
SECTORS = Classification("sector", {"A": "Tech", "B": "Banks", "C": "Banks"}, "unit", None)


def covariance(rows: Sequence[Sequence[float]] = ROWS, assets: str = "ABC") -> CovarianceMatrix:
    return CovarianceMatrix.from_rows(
        tuple(assets), rows, currency="USD", period="1M", source="unit", observations=None
    )


def run(
    objective: Objective,
    constraints: ConstraintSet,
    matrix: CovarianceMatrix | FactorStructure | None = None,
    settings: SolverSettings = SETTINGS,
) -> ConstructionResult:
    chosen = covariance() if matrix is None else matrix
    return construct(ConstructionProblem(chosen, objective, constraints, settings))


def weights_of(result: ConstructionResult) -> tuple[float, ...]:
    assert result.weights is not None, result.diagnostics.detail
    return tuple(result.weights[asset] for asset in sorted(result.weights))


def volatility(w: Sequence[float], held: Sequence[int] = (0, 1, 2)) -> float:
    return math.sqrt(math.fsum(w[i] * ROWS[i][j] * w[j] for i in held for j in held))


def ratio(w: Sequence[float]) -> float:
    return math.fsum(a * s for a, s in zip(w, SIGMA, strict=True)) / volatility(w)


def turnover(w: Sequence[float]) -> float:
    return math.fsum(abs(a - b) for a, b in zip(w, HELD.values(), strict=True))


def best_on_a_grid(
    value: Callable[[Sequence[float]], float], allowed: Callable[[Sequence[float]], bool]
) -> float:
    """The most of ``value`` over fully invested long portfolios, to a two-hundredth of weight."""

    steps = 200
    points = (
        (a / steps, b / steps, (steps - a - b) / steps)
        for a in range(steps + 1)
        for b in range(steps + 1 - a)
    )
    return max(value(point) for point in points if allowed(point))


# --------------------------------------------------------------------------- #
# Maximum diversification
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "limited",
    [
        ConstraintSet(FULL, LONG, turnover=TurnoverLimit(HELD, 2.0)),
        ConstraintSet(FULL, LONG, max_volatility=0.5),
        ConstraintSet(FULL, LONG, group_volatility=(GroupVolatilityLimit(SECTORS, "Banks", 0.5),)),
    ],
    ids=["turnover", "volatility", "group"],
)
def test_a_slack_limit_leaves_the_most_diversified_portfolio(limited: ConstraintSet) -> None:
    """The frontier reaches the answer the change of variables gives without the limit."""

    free = run(MaximumDiversification(), ConstraintSet(FULL, LONG))
    held = run(MaximumDiversification(), limited)

    assert weights_of(held) == pytest.approx(weights_of(free), abs=1e-9)
    assert held.diagnostics.objective_value == pytest.approx(
        free.diagnostics.objective_value, rel=1e-12
    )


def test_no_portfolio_within_the_turnover_is_more_diversified() -> None:
    result = run(
        MaximumDiversification(),
        ConstraintSet(FULL, LONG, turnover=TurnoverLimit(HELD, 0.9)),
    )
    w = weights_of(result)

    assert turnover(w) == pytest.approx(0.9, abs=1e-10)
    assert "turnover <= 0.9" in result.diagnostics.binding
    assert best_on_a_grid(ratio, lambda p: turnover(p) <= 0.9 + 1e-12) <= ratio(w) + 1e-12
    # Its first-order condition, in fractions: the least variance for sigma' w held, at the
    # trade-off variance / sigma' w, with the turnover limit's eight facets written out.
    trade = volatility(w) ** 2 / math.fsum(a * s for a, s in zip(w, SIGMA, strict=True))
    rows: list[Row] = [([1.0, 1.0, 1.0], 1.0, True)]
    rows += [([1.0 if i == j else 0.0 for j in range(3)], 0.0, False) for i in range(3)]
    for signs in itertools.product((1.0, -1.0), repeat=3):
        reach = math.fsum(s * c for s, c in zip(signs, HELD.values(), strict=True))
        rows.append(([-s for s in signs], -0.9 - reach, False))
    exact = exact_optimum(ROWS, [-trade * s for s in SIGMA], rows)
    assert w == pytest.approx(exact, abs=1e-9)


def test_a_volatility_cap_is_reached_by_the_most_diversified_portfolio_under_it() -> None:
    free = volatility(weights_of(run(MaximumDiversification(), ConstraintSet(FULL, LONG))))
    cap = 0.17
    result = run(MaximumDiversification(), ConstraintSet(FULL, LONG, max_volatility=cap))
    w = weights_of(result)

    assert free > cap
    assert volatility(w) == pytest.approx(cap, abs=1e-10)
    assert "volatility <= 0.17" in result.diagnostics.binding
    assert best_on_a_grid(ratio, lambda p: volatility(p) <= cap) <= ratio(w) + 1e-12


def test_a_turnover_limit_and_a_cap_hold_together() -> None:
    limits = ConstraintSet(FULL, LONG, turnover=TurnoverLimit(HELD, 1.5), max_volatility=0.175)
    w = weights_of(run(MaximumDiversification(), limits))

    def allowed(p: Sequence[float]) -> bool:
        return turnover(p) <= 1.5 and volatility(p) <= 0.175

    assert turnover(w) <= 1.5 + 1e-10
    assert volatility(w) <= 0.175 + 1e-10
    assert best_on_a_grid(ratio, allowed) <= ratio(w) + 1e-12


def test_the_search_for_the_ratio_never_rests_on_a_portfolio_over_the_cap() -> None:
    """The most turnover allowed reaches a better ratio past the cap, and both decide."""

    rows = ((0.01, 0.0, 0.0), (0.0, 0.04, 0.012), (0.0, 0.012, 0.09))
    vol = (0.1, 0.2, 0.3)
    held = TurnoverLimit({"A": 0.0, "B": 1.0, "C": 0.0}, 0.4)
    result = run(
        MaximumDiversification(),
        ConstraintSet(FULL, LONG, turnover=held, max_volatility=0.18),
        covariance(rows),
    )
    w = weights_of(result)

    def spread(p: Sequence[float]) -> float:
        return math.sqrt(math.fsum(p[i] * rows[i][j] * p[j] for i in range(3) for j in range(3)))

    def value(p: Sequence[float]) -> float:
        return math.fsum(a * s for a, s in zip(p, vol, strict=True)) / spread(p)

    def allowed(p: Sequence[float]) -> bool:
        return p[0] + p[2] <= 0.2 + 1e-12 and spread(p) <= 0.18

    assert spread(w) == pytest.approx(0.18, abs=1e-10)
    assert w[1] == pytest.approx(0.8, abs=1e-10)
    assert {"turnover <= 0.4", "volatility <= 0.18"} <= set(result.diagnostics.binding)
    assert best_on_a_grid(value, allowed) <= value(w) + 1e-12


def test_diversification_limits_nothing_can_meet_are_infeasible_and_named() -> None:
    least = weights_of(run(MinimumVariance(), ConstraintSet(FULL, LONG)))
    capped = run(
        MaximumDiversification(),
        ConstraintSet(FULL, LONG, max_volatility=volatility(least) * 0.99),
    )
    pinned = run(
        MaximumDiversification(),
        ConstraintSet(FULL, WeightBounds.long_only(0.4), turnover=TurnoverLimit(HELD, 0.5)),
    )
    nothing = run(MaximumDiversification(), ConstraintSet(FULL, LONG, max_volatility=0.0))

    assert capped.status is ConstructionStatus.INFEASIBLE
    assert capped.diagnostics.conflict[0].startswith("volatility <= ")
    assert "above the cap" in capped.diagnostics.detail
    assert pinned.status is ConstructionStatus.INFEASIBLE
    assert "turnover <= 0.5" in pinned.diagnostics.conflict
    assert nothing.status is ConstructionStatus.INFEASIBLE


@pytest.mark.parametrize(
    "limits",
    [
        ConstraintSet(FULL, LONG, turnover=TurnoverLimit(HELD, 0.9)),
        ConstraintSet(FULL, LONG, max_volatility=0.17),
        ConstraintSet(FULL, LONG, group_volatility=(GroupVolatilityLimit(SECTORS, "Banks", 0.1),)),
    ],
    ids=["turnover", "volatility", "group"],
)
def test_every_step_budget_short_of_a_limited_diversification_is_kept(
    limits: ConstraintSet,
) -> None:
    def within(steps: int) -> ConstructionResult:
        budget = replace(SETTINGS, max_iterations=steps)
        return run(MaximumDiversification(), limits, settings=budget)

    needed = run(MaximumDiversification(), limits).diagnostics.iterations
    assert within(needed).status is ConstructionStatus.OPTIMAL
    for steps in range(1, needed):
        result = within(steps)
        assert result.status is ConstructionStatus.ITERATION_LIMIT
        assert result.weights is None
        assert result.diagnostics.iterations <= steps
        assert "not reached within the step budget" in result.diagnostics.detail


@pytest.mark.parametrize("seed", range(12))
def test_random_limits_admit_nothing_more_diversified(seed: int) -> None:
    rng = random.Random(seed)
    held = {"A": rng.random(), "B": rng.random(), "C": rng.random()}
    total = math.fsum(held.values())
    held = {asset: value / total for asset, value in held.items()}
    most = rng.uniform(0.1, 0.8)
    limits = ConstraintSet(
        FULL,
        LONG,
        turnover=TurnoverLimit(held, most),
        max_volatility=volatility(tuple(held.values())) * rng.uniform(0.97, 1.05),
    )
    result = run(MaximumDiversification(), limits)

    def allowed(p: Sequence[float]) -> bool:
        moved = math.fsum(abs(a - b) for a, b in zip(p, held.values(), strict=True))
        assert limits.max_volatility is not None
        return moved <= most and volatility(p) <= limits.max_volatility

    if result.status is ConstructionStatus.INFEASIBLE:
        with pytest.raises(ValueError, match="empty"):
            best_on_a_grid(ratio, allowed)
    else:
        assert best_on_a_grid(ratio, allowed) <= ratio(weights_of(result)) + 1e-12


def test_a_cardinality_limit_applies_within_a_turnover_limit() -> None:
    problem = ConstructionProblem(
        covariance(),
        MaximumDiversification(),
        ConstraintSet(FULL, LONG, turnover=TurnoverLimit(HELD, 1.2)),
        SETTINGS,
    )
    two = construct_with_cardinality(problem, 2)

    assert two.outcome is CardinalityOutcome.RESTRICTED
    assert two.weights is not None and sum(v > 1e-9 for v in two.weights.values()) == 2
    assert two.gap is not None and two.gap > 0.0


def test_a_weight_rounded_below_zero_leaves_the_portfolio_long() -> None:
    """V44-F33: the ratio was not stated when rounding left a weight at -3e-17."""

    vol = (0.3, 0.15, 0.2, 0.3, 0.3)
    load = (0.8, 0.8, 0.95, 0.5, 0.8)
    rows = [
        [vol[i] * vol[j] * (1.0 if i == j else load[i] * load[j]) for j in range(5)]
        for i in range(5)
    ]
    problem = ConstructionProblem(
        covariance(rows, "ABCDE"),
        MaximumDiversification(),
        ConstraintSet(FULL, WeightBounds.long_only(0.5)),
        SETTINGS,
    )
    result = construct(problem)
    w = weights_of(result)

    assert min(w) < 0.0 and min(w) > -1e-15  # the rounding this test is about
    weighted = math.fsum(a * s for a, s in zip(w, vol, strict=True))
    spread = math.sqrt(math.fsum(w[i] * rows[i][j] * w[j] for i in range(5) for j in range(5)))
    assert result.diagnostics.diversification_ratio == pytest.approx(weighted / spread, rel=1e-12)
    assert result.diagnostics.objective_value == result.diagnostics.diversification_ratio
    # So a cardinality limit states how far from the best its answer can be.
    assert construct_with_cardinality(problem, 3).gap is not None


# --------------------------------------------------------------------------- #
# A volatility limit on one group
# --------------------------------------------------------------------------- #


def banks(maximum: float) -> tuple[GroupVolatilityLimit, ...]:
    return (GroupVolatilityLimit(SECTORS, "Banks", maximum),)


def utility(w: Sequence[float], aversion: float = 2.0) -> float:
    gain = math.fsum(a * m for a, m in zip(w, MU.values.values(), strict=True))
    return gain - 0.5 * aversion * volatility(w) ** 2


def robust_box(w: Sequence[float]) -> float:
    return utility(w) - math.fsum(a * h for a, h in zip(w, (0.001, 0.01, 0.02), strict=True))


def robust_ellipsoid(w: Sequence[float]) -> float:
    return utility(w) - 0.1 * volatility(w)


def costed(w: Sequence[float]) -> float:
    return utility(w) - 0.004 * turnover(w)


@pytest.mark.parametrize(
    ("objective", "value", "maximum"),
    [
        (MinimumVariance(), lambda w: -(volatility(w) ** 2), 0.09),
        (MeanVariance(MU, 2.0), utility, 0.12),
        (
            MeanVariance(MU, 2.0, LinearCosts(HELD, dict.fromkeys("ABC", 0.004))),
            costed,
            0.12,
        ),
        (
            RobustMeanVariance(MU, 2.0, BoxUncertainty({"A": 0.001, "B": 0.01, "C": 0.02})),
            robust_box,
            0.1,
        ),
        (
            RobustMeanVariance(MU, 2.0, EllipsoidalUncertainty(covariance(), 0.1)),
            robust_ellipsoid,
            0.11,
        ),
        (MaximumDiversification(), ratio, 0.13),
    ],
    ids=["least-variance", "mean-variance", "costs", "box", "ellipsoid", "diversification"],
)
def test_a_group_limit_holds_under_every_quadratic_objective(
    objective: Objective, value: Callable[[Sequence[float]], float], maximum: float
) -> None:
    free = weights_of(run(objective, ConstraintSet(FULL, LONG)))
    assert volatility(free, (1, 2)) > maximum  # the limit decides something

    result = run(objective, ConstraintSet(FULL, LONG, group_volatility=banks(maximum)))
    w = weights_of(result)

    assert volatility(w, (1, 2)) == pytest.approx(maximum, abs=1e-9)
    assert f"volatility of sector[Banks] <= {maximum!r}" in result.diagnostics.binding
    assert result.diagnostics.limit_values == {
        "volatility of sector[Banks]": pytest.approx(maximum, abs=1e-9)
    }
    best = best_on_a_grid(value, lambda p: volatility(p, (1, 2)) <= maximum)
    assert best <= value(w) + 1e-10
    # What the group contributes to the portfolio's volatility is within its limit too.
    assert result.diagnostics.risk is not None
    contributed = result.diagnostics.risk.total
    assert contributed["B"] + contributed["C"] <= maximum + 1e-10


#: The only portfolio of ``ROWS`` at the least volatility there is, fully invested.
LEAST = (0.6461538461538462, 0.20512820512820512, 0.14871794871794872)
#: And the only one with the banks at their least, when they must hold at least half.
LEAST_BANKS = (0.5, 1.0 / 3.0, 1.0 / 6.0)
HALF = WeightBounds.long_only(None).with_asset("A", 0.0, 0.5)


@pytest.mark.parametrize("short", [0.0, 2e-11], ids=["at it", "just under it"])
@pytest.mark.parametrize("whole", [True, False], ids=["portfolio", "group"])
@pytest.mark.parametrize(
    "objective",
    [
        MinimumVariance(),
        MeanVariance(MU, 2.0),
        RobustMeanVariance(MU, 2.0, BoxUncertainty({"A": 0.001, "B": 0.01, "C": 0.02})),
        MaximumDiversification(),
        NearestRiskParity(RiskParity({"A": D("0.5"), "B": D("0.3"), "C": D("0.2")})),
    ],
    ids=["least-variance", "mean-variance", "box", "diversification", "risk-parity"],
)
def test_a_limit_at_the_least_volatility_there_is(
    objective: Objective, whole: bool, short: float
) -> None:
    """One portfolio meets it. Every objective finds that one, and says what it took."""

    if whole:
        maximum = volatility(LEAST) - short
        limits = ConstraintSet(FULL, LONG, max_volatility=maximum)
    else:
        maximum = volatility(LEAST_BANKS, (1, 2)) - short
        limits = ConstraintSet(FULL, HALF, group_volatility=banks(maximum))
    result = run(objective, limits)
    w = weights_of(result)
    over = volatility(w, (0, 1, 2) if whole else (1, 2)) - maximum

    assert w == pytest.approx(LEAST if whole else LEAST_BANKS, abs=3e-5)
    assert over <= SETTINGS.feasibility_tolerance
    if not whole:
        assert result.diagnostics.max_violation == pytest.approx(over, rel=1e-3)
        assert result.diagnostics.detail.endswith(SETTLED_WITH_ROOM)


def test_a_group_limit_and_a_portfolio_cap_hold_together() -> None:
    limits = ConstraintSet(FULL, LONG, max_volatility=0.18, group_volatility=banks(0.15))
    w = weights_of(run(MeanVariance(MU, 2.0), limits))

    def allowed(p: Sequence[float]) -> bool:
        return volatility(p) <= 0.18 and volatility(p, (1, 2)) <= 0.15

    assert volatility(w) <= 0.18 + 1e-10
    assert volatility(w, (1, 2)) <= 0.15 + 1e-10
    assert best_on_a_grid(utility, allowed) <= utility(w) + 1e-10


def test_group_limits_that_leave_no_portfolio_are_infeasible_and_named() -> None:
    both = (
        GroupVolatilityLimit(SECTORS, "Tech", 0.05),
        GroupVolatilityLimit(SECTORS, "Banks", 0.10),
    )
    result = run(MinimumVariance(), ConstraintSet(FULL, LONG, group_volatility=both))

    assert result.status is ConstructionStatus.INFEASIBLE
    assert {
        "volatility of sector[Tech] <= 0.05",
        "volatility of sector[Banks] <= 0.1",
    } <= set(result.diagnostics.conflict)


def test_a_group_with_no_asset_here_has_no_volatility_to_limit() -> None:
    wider = Classification(
        "sector", {"A": "Tech", "B": "Banks", "C": "Banks", "Z": "Mining"}, "unit", None
    )
    limited = ConstraintSet(
        FULL, LONG, group_volatility=(GroupVolatilityLimit(wider, "Mining", 0.01),)
    )
    result = run(MinimumVariance(), limited)

    assert weights_of(result) == weights_of(run(MinimumVariance(), ConstraintSet(FULL, LONG)))
    assert result.diagnostics.limit_values == {"volatility of sector[Mining]": 0.0}


def test_a_linear_objective_takes_no_group_limit() -> None:
    with pytest.raises(ConstructionInputError, match="on the portfolio or on a group"):
        run(MaximumReturn(MU), ConstraintSet(FULL, LONG, group_volatility=banks(0.1)))


def test_malformed_group_limits_are_refused() -> None:
    with pytest.raises(ConstructionInputError, match="bounded at zero weight"):
        GroupVolatilityLimit(SECTORS, "Banks", 0.0)
    with pytest.raises(ConstructionInputError, match="finite"):
        GroupVolatilityLimit(SECTORS, "Banks", math.inf)
    with pytest.raises(ConstructionInputError, match="limited twice"):
        ConstraintSet(FULL, LONG, group_volatility=(*banks(0.1), *banks(0.2)))
    other = Classification("sector", {"A": "Banks", "B": "Tech", "C": "Tech"}, "another", None)
    with pytest.raises(ConstructionInputError, match="share a dimension and label"):
        ConstraintSet(
            FULL,
            LONG,
            group_volatility=(*banks(0.1), GroupVolatilityLimit(other, "Banks", 0.1)),
        )
    partial = Classification("sector", {"A": "Tech"}, "unit", None)
    with pytest.raises(ConstructionInputError, match=r"volatility of sector\[Tech\]"):
        run(
            MinimumVariance(),
            ConstraintSet(
                FULL, LONG, group_volatility=(GroupVolatilityLimit(partial, "Tech", 1.0),)
            ),
        )


def test_group_limits_enter_the_identity_in_any_order_and_only_when_stated() -> None:
    tech = GroupVolatilityLimit(SECTORS, "Tech", 0.1)

    def identity(*limits: GroupVolatilityLimit) -> str:
        constraints = ConstraintSet(FULL, LONG, group_volatility=limits)
        return ConstructionProblem(
            covariance(), MinimumVariance(), constraints, SETTINGS
        ).problem_id

    plain = ConstructionProblem(
        covariance(), MinimumVariance(), ConstraintSet(FULL, LONG), SETTINGS
    ).problem_id
    assert identity() == plain
    assert identity(tech, *banks(0.1)) == identity(*banks(0.1), tech)
    assert len({identity(), identity(tech), identity(*banks(0.1)), identity(*banks(0.2))}) == 4


def test_a_group_limit_over_a_large_factor_model_is_solved_by_the_dense_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The structured method does not take a limit's curvature, and the identity says so."""

    rng = random.Random(11)
    assets = tuple(f"A{index:03d}" for index in range(110))
    loadings = FactorLoadings.of(
        {asset: {"market": rng.uniform(0.6, 1.4)} for asset in assets},
        source="unit model",
        lineage={"market": "unit"},
        as_of=None,
    )
    factor = CovarianceMatrix.from_rows(
        ("market",), ((0.0016,),), currency="USD", period="1M", source="unit", observations=None
    )
    structure = FactorStructure.of(
        loadings, factor, {asset: rng.uniform(0.002, 0.01) for asset in assets}
    )
    halves = Classification(
        "half", {asset: "low" if i < 55 else "high" for i, asset in enumerate(assets)}, "unit", None
    )
    bounds = WeightBounds.long_only(0.05)
    free = ConstructionProblem(structure, MinimumVariance(), ConstraintSet(FULL, bounds), SETTINGS)
    reached = construct(free).require_weights()
    dense = structure.matrix().values

    def low(weights: Mapping[str, float]) -> float:
        w = [weights[asset] for asset in assets[:55]]
        return math.sqrt(math.fsum(w[i] * dense[i][j] * w[j] for i in range(55) for j in range(55)))

    maximum = low(reached) * 0.8
    limited = replace(
        free,
        constraints=ConstraintSet(
            FULL, bounds, group_volatility=(GroupVolatilityLimit(halves, "low", maximum),)
        ),
    )
    answer = construct(limited)

    assert low(answer.require_weights()) == pytest.approx(maximum, abs=1e-9)
    # The same problem over the matrix the structure implies: the same method, the same floats.
    written = construct(replace(limited, covariance=structure.matrix()))
    assert written.require_weights() == answer.require_weights()
    monkeypatch.setattr(construction, "_digest", " ".join)
    assert "solver=factor-structured" in free.problem_id
    assert "solver=" not in limited.problem_id


# --------------------------------------------------------------------------- #
# A volatility cap under a quadratic objective of the protocol
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Forecast:
    """Mean-variance, stated through the protocol rather than by the package's class."""

    returns: Mapping[str, float]
    aversion: float

    @property
    def convexity(self) -> Convexity:
        return Convexity.CONVEX_QUADRATIC

    def rendering(self) -> list[str]:
        return [f"aversion={self.aversion!r}", *(f"{a}={v!r}" for a, v in self.returns.items())]

    def quadratic_form(self, problem: ConstructionProblem) -> QuadraticForm:
        return QuadraticForm(self.aversion, {a: -v for a, v in self.returns.items()})


@pytest.mark.parametrize("cap", [0.17, 0.5], ids=["binding", "slack"])
def test_a_protocol_objective_meets_a_cap_as_mean_variance_does(cap: float) -> None:
    limits = ConstraintSet(FULL, LONG, max_volatility=cap)
    stated = run(Forecast(MU.values, 2.0), limits)
    shipped = run(MeanVariance(MU, 2.0), limits)

    assert stated.weights == shipped.weights
    assert stated.diagnostics.binding == shipped.diagnostics.binding
    assert stated.diagnostics.effective_risk_aversion == shipped.diagnostics.effective_risk_aversion
    assert (stated.diagnostics.effective_risk_aversion is None) == (cap == 0.5)


def test_a_cap_no_portfolio_meets_is_infeasible_under_a_protocol_objective() -> None:
    result = run(Forecast(MU.values, 2.0), ConstraintSet(FULL, LONG, max_volatility=0.1))

    assert result.status is ConstructionStatus.INFEASIBLE
    assert result.diagnostics.conflict[0] == "volatility <= 0.1"
