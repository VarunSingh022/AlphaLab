"""Risk budgets with shorts, and the portfolio nearest them within constraints (v4.4, ADR-0088).

A portfolio's shares of risk are recomputed here in fractions, from the weights as they
are. The budgets' own portfolio is held to them directly. The nearest one is held to its
first-order conditions: with one exposure held exactly, ``(share_i - b_i) / w_i`` is the
same for every asset no other constraint holds, and a grid over three assets confirms the
criterion is least there.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal as D
from fractions import Fraction
from typing import Any

import pytest

from alphalab.analytics.risk_model import Classification, CovarianceMatrix
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionInputError,
    ConstructionProblem,
    ConstructionResult,
    ConstructionStatus,
    ExposureRange,
    GroupVolatilityLimit,
    NearestRiskParity,
    Objective,
    RiskParity,
    SolverSettings,
    TurnoverLimit,
    WeightBounds,
    construct,
    construct_with_cardinality,
)

ROWS = ((0.04, 0.01, 0.0), (0.01, 0.09, 0.02), (0.0, 0.02, 0.16))
SETTINGS = SolverSettings(1e-11, 1e-11, 2000)
FULL = ExposureRange.exactly(1.0)
LONG = WeightBounds.long_only(None)
FREE = WeightBounds.unbounded()
BUDGETS = {"A": D("0.5"), "B": D("0.3"), "C": D("0.2")}
SHORT_A = frozenset({"A"})


def covariance(rows: Sequence[Sequence[float]] = ROWS, assets: str = "ABC") -> CovarianceMatrix:
    return CovarianceMatrix.from_rows(
        tuple(assets), rows, currency="USD", period="1M", source="unit", observations=None
    )


def run(
    objective: Objective,
    constraints: ConstraintSet,
    matrix: CovarianceMatrix | None = None,
    settings: SolverSettings = SETTINGS,
) -> ConstructionResult:
    chosen = covariance() if matrix is None else matrix
    return construct(ConstructionProblem(chosen, objective, constraints, settings))


def weights_of(result: ConstructionResult) -> tuple[float, ...]:
    assert result.weights is not None, result.diagnostics.detail
    return tuple(result.weights[asset] for asset in sorted(result.weights))


def shares(w: Sequence[float], rows: Sequence[Sequence[float]] = ROWS) -> list[Fraction]:
    """Each asset's share of the portfolio's risk, exactly, from the weights as they are."""

    held = [Fraction(value) for value in w]
    products = [
        sum((Fraction(c) * v for c, v in zip(row, held, strict=True)), Fraction(0)) for row in rows
    ]
    variance = sum((v * p for v, p in zip(held, products, strict=True)), Fraction(0))
    return [v * p / variance for v, p in zip(held, products, strict=True)]


def pressure(w: Sequence[float], budgets: Sequence[float], rows: Any = ROWS) -> list[float]:
    """``(share_i - b_i) / w_i``: the gradient of the criterion, asset by asset."""

    return [
        float((share - Fraction(b)) / Fraction(v))
        for share, b, v in zip(shares(w, rows), budgets, w, strict=True)
    ]


def criterion(w: Sequence[float], budgets: Sequence[float]) -> float:
    variance = math.fsum(w[i] * ROWS[i][j] * w[j] for i in range(3) for j in range(3))
    return 0.5 * math.log(variance) - math.fsum(
        b * math.log(abs(v)) for b, v in zip(budgets, w, strict=True)
    )


# --------------------------------------------------------------------------- #
# Risk parity with shorts, and with its size stated
# --------------------------------------------------------------------------- #


def test_a_short_contributes_its_budget_like_a_long() -> None:
    result = run(
        RiskParity(BUDGETS, SHORT_A, 2.0), ConstraintSet(ExposureRange.between(-2.0, 2.0), FREE)
    )
    w = weights_of(result)

    assert w[0] < 0.0 < min(w[1:])
    assert math.fsum(abs(v) for v in w) == pytest.approx(2.0, abs=1e-15)
    assert [float(share) for share in shares(w)] == pytest.approx([0.5, 0.3, 0.2], abs=1e-11)
    assert result.diagnostics.budget_deviation is not None
    assert result.diagnostics.budget_deviation <= 1e-11
    assert result.diagnostics.objective_value is None


def test_shorts_are_the_long_portfolio_of_the_covariance_turned_over() -> None:
    turned = [
        [(-1.0 if i == 0 else 1.0) * v * (-1.0 if j == 0 else 1.0) for j, v in enumerate(row)]
        for i, row in enumerate(ROWS)
    ]
    long = weights_of(run(RiskParity(BUDGETS), ConstraintSet(FULL, LONG), covariance(turned)))
    short = weights_of(
        run(
            RiskParity(BUDGETS, SHORT_A, 1.0),
            ConstraintSet(ExposureRange.between(-1.0, 1.0), FREE),
        )
    )

    assert short == (-long[0], long[1], long[2])


def test_a_stated_gross_exposure_and_a_net_one_size_a_long_book_alike() -> None:
    by_net = run(RiskParity(BUDGETS), ConstraintSet(FULL, LONG))
    by_gross = run(RiskParity(BUDGETS, gross_exposure=1.0), ConstraintSet(FULL, LONG))

    assert by_gross.weights == by_net.weights
    assert by_gross.problem_id != by_net.problem_id


@pytest.mark.parametrize(("shorts", "net"), [(SHORT_A, -0.2), (frozenset("BC"), 0.2)])
def test_a_net_exposure_sizes_a_book_its_budgets_leave_net_that_way(
    shorts: frozenset[str], net: float
) -> None:
    w = weights_of(run(RiskParity(BUDGETS, shorts), _exactly(net)))

    assert math.fsum(w) == pytest.approx(net, abs=1e-14)
    assert all((v < 0.0) == (asset in shorts) for v, asset in zip(w, "ABC", strict=True))
    assert [float(share) for share in shares(w)] == pytest.approx([0.5, 0.3, 0.2], abs=1e-11)


def _exactly(net: float, **rest: Any) -> ConstraintSet:
    return ConstraintSet(ExposureRange.exactly(net), FREE, **rest)


def test_a_book_short_of_everything_has_a_negative_net_exposure() -> None:
    long = weights_of(run(RiskParity(BUDGETS), ConstraintSet(FULL, LONG)))
    short = weights_of(run(RiskParity(BUDGETS, frozenset("ABC")), _exactly(-1.0)))

    assert short == pytest.approx([-v for v in long], abs=1e-15)


@pytest.mark.parametrize(
    ("shorts", "net"), [(SHORT_A, 0.2), (frozenset("BC"), -0.2), (frozenset("ABC"), 1.0)]
)
def test_budgets_that_leave_a_book_net_the_other_way_have_no_portfolio(
    shorts: frozenset[str], net: float
) -> None:
    result = run(RiskParity(BUDGETS, shorts), _exactly(net))

    assert result.status is ConstructionStatus.INFEASIBLE
    assert result.weights is None
    assert result.diagnostics.conflict == ("risk budgets", f"net exposure = {net!r}")
    assert "no size of it has the net exposure asked for" in result.diagnostics.detail


def test_a_dollar_neutral_book_states_its_gross_exposure() -> None:
    with pytest.raises(ConstructionInputError, match="or its gross_exposure stated"):
        run(RiskParity(BUDGETS, SHORT_A), _exactly(0.0))
    neutral = run(RiskParity(BUDGETS, SHORT_A, 2.0), _exactly(0.0))

    # The budgets fix the proportions, and these are not neutral.
    assert neutral.status is ConstructionStatus.INFEASIBLE
    assert neutral.diagnostics.conflict == ("risk budgets", "net exposure = 0.0")


def test_what_risk_parity_cannot_read_is_refused() -> None:
    with pytest.raises(ConstructionInputError, match="shorts are outside the universe"):
        run(RiskParity(None, frozenset({"Z"}), 1.0), ConstraintSet(FULL, FREE))
    with pytest.raises(ConstructionInputError, match="the assets held short"):
        RiskParity(None, "AB")  # type: ignore[arg-type]
    for gross in (0.0, -1.0, math.inf):
        with pytest.raises(ConstructionInputError, match="gross_exposure"):
            RiskParity(None, frozenset(), gross)
    with pytest.raises(ConstructionInputError, match="without shorts the budgets are shares"):
        run(RiskParity(BUDGETS), _exactly(-1.0))
    with pytest.raises(ConstructionInputError, match="exact, positive net exposure"):
        run(RiskParity(BUDGETS), ConstraintSet(ExposureRange.between(0.5, 1.0), LONG))


def test_a_group_limit_is_checked_at_the_budgets_own_portfolio() -> None:
    sectors = Classification("sector", {"A": "Tech", "B": "Banks", "C": "Banks"}, "unit", None)
    own = weights_of(run(RiskParity(BUDGETS), ConstraintSet(FULL, LONG)))
    banks = math.sqrt(math.fsum(own[i] * ROWS[i][j] * own[j] for i in (1, 2) for j in (1, 2)))

    def limited(maximum: float) -> ConstructionResult:
        limit = GroupVolatilityLimit(sectors, "Banks", maximum)
        return run(RiskParity(BUDGETS), ConstraintSet(FULL, LONG, group_volatility=(limit,)))

    assert weights_of(limited(banks + 1e-6)) == own
    broken = limited(banks - 1e-6)
    assert broken.status is ConstructionStatus.INFEASIBLE
    assert broken.diagnostics.conflict == (
        "risk budgets",
        f"volatility of sector[Banks] <= {banks - 1e-6!r}",
    )


# --------------------------------------------------------------------------- #
# The nearest portfolio
# --------------------------------------------------------------------------- #


def test_where_the_budgets_portfolio_keeps_the_constraints_it_is_the_nearest() -> None:
    limits = ConstraintSet(FULL, WeightBounds.long_only(0.9), max_volatility=0.5)
    own = run(RiskParity(BUDGETS), limits)
    nearest = run(NearestRiskParity(RiskParity(BUDGETS)), limits)

    assert nearest.weights == own.weights
    assert nearest.diagnostics.budget_deviation == own.diagnostics.budget_deviation
    assert nearest.diagnostics.objective_value == 0.0
    assert nearest.problem_id != own.problem_id


def test_a_bound_moves_the_other_shares_by_one_multiplier() -> None:
    result = run(
        NearestRiskParity(RiskParity(BUDGETS)), ConstraintSet(FULL, WeightBounds.long_only(0.45))
    )
    w = weights_of(result)
    a, b, c = pressure(w, (0.5, 0.3, 0.2))

    assert w[0] == pytest.approx(0.45, abs=1e-11)  # A's budget asks for more
    assert "weight[A] <= 0.45" in result.diagnostics.binding
    assert b == pytest.approx(c, abs=1e-9)
    assert a < b  # and it would take more yet
    steps = 400
    best = min(
        criterion(((x + 1) / steps, (y + 1) / steps, (steps - x - y - 2) / steps), (0.5, 0.3, 0.2))
        for x in range(180)
        for y in range(180)
        if steps - x - y - 2 <= 180
    )
    assert criterion(w, (0.5, 0.3, 0.2)) <= best


def test_for_uncorrelated_assets_the_excess_is_half_the_divergence() -> None:
    rows = ((0.04, 0.0, 0.0), (0.0, 0.09, 0.0), (0.0, 0.0, 0.16))
    result = run(
        NearestRiskParity(RiskParity(BUDGETS)),
        ConstraintSet(FULL, WeightBounds.long_only(0.4)),
        covariance(rows),
    )
    w = weights_of(result)
    held = [float(share) for share in shares(w, rows)]
    budgets = (0.5, 0.3, 0.2)
    divergence = math.fsum(b * math.log(b / s) for b, s in zip(budgets, held, strict=True))

    assert result.diagnostics.objective_value == pytest.approx(0.5 * divergence, abs=1e-13)
    assert result.diagnostics.budget_deviation == pytest.approx(
        max(abs(s - b) for s, b in zip(held, budgets, strict=True)), abs=1e-13
    )


def test_a_dollar_neutral_book_nearest_its_budgets() -> None:
    result = run(NearestRiskParity(RiskParity(BUDGETS, SHORT_A, 2.0)), _exactly(0.0))
    w = weights_of(result)
    budgets = (0.5, 0.3, 0.2)

    # Neutral with a gross of two: a unit short of A, and a unit split between the others.
    assert w[0] == pytest.approx(-1.0, abs=1e-11)
    assert w[1] + w[2] == pytest.approx(1.0, abs=1e-11)
    _, b, c = pressure(w, budgets)
    assert b == pytest.approx(c, abs=1e-9)
    best = min(criterion((-1.0, x / 1000, 1.0 - x / 1000), budgets) for x in range(1, 1000))
    assert criterion(w, budgets) <= best
    assert {"gross exposure = 2.0", "net exposure = 0.0"} <= set(result.diagnostics.binding)


def test_the_nearest_portfolio_scales_with_its_size() -> None:
    def neutral(gross: float) -> ConstructionResult:
        bounds = WeightBounds.uniform(-0.6 * gross, 0.28 * gross)
        target = NearestRiskParity(RiskParity(BUDGETS, SHORT_A, gross))
        return run(target, ConstraintSet(ExposureRange.exactly(0.0), bounds))

    one, four = neutral(1.0), neutral(4.0)
    assert weights_of(four) == pytest.approx([4.0 * v for v in weights_of(one)], abs=1e-10)
    assert four.diagnostics.objective_value == pytest.approx(
        one.diagnostics.objective_value, abs=1e-13
    )


def test_a_book_net_the_other_way_than_its_budgets_is_found_within_a_cap() -> None:
    result = run(
        NearestRiskParity(RiskParity(BUDGETS, SHORT_A)), _exactly(0.2, max_gross_exposure=2.0)
    )
    w = weights_of(result)

    # The cap and the net exposure leave 0.9 short and 1.1 long.
    assert w[0] == pytest.approx(-0.9, abs=1e-11)
    _, b, c = pressure(w, (0.5, 0.3, 0.2))
    assert b == pytest.approx(c, abs=1e-9)


def test_a_volatility_cap_and_a_group_limit_both_decide_the_nearest_portfolio() -> None:
    sectors = Classification("sector", {"A": "Tech", "B": "Banks", "C": "Banks"}, "unit", None)
    limits = _exactly(
        0.5,
        max_volatility=0.105,
        max_gross_exposure=3.0,
        group_volatility=(GroupVolatilityLimit(sectors, "Banks", 0.05),),
    )
    result = run(NearestRiskParity(RiskParity(BUDGETS, frozenset({"C"}))), limits)
    w = weights_of(result)

    def volatility(held: Sequence[int]) -> float:
        return math.sqrt(math.fsum(w[i] * ROWS[i][j] * w[j] for i in held for j in held))

    assert math.fsum(w) == pytest.approx(0.5, abs=1e-11)
    assert volatility((0, 1, 2)) == pytest.approx(0.105, abs=1e-11)
    assert volatility((1, 2)) == pytest.approx(0.05, abs=1e-11)
    assert {"volatility <= 0.105", "volatility of sector[Banks] <= 0.05"} <= set(
        result.diagnostics.binding
    )
    budgets = (0.5, 0.3, 0.2)

    def allowed(p: tuple[float, float, float]) -> bool:
        own = [[ROWS[i][j] for j in range(3)] for i in range(3)]
        whole = math.fsum(p[i] * own[i][j] * p[j] for i in range(3) for j in range(3))
        banks = math.fsum(p[i] * own[i][j] * p[j] for i in (1, 2) for j in (1, 2))
        return p[2] < 0.0 < p[0] and whole <= 0.105**2 and banks <= 0.05**2

    grid = [
        (0.5 - b / 500 + c / 500, b / 500, -c / 500) for b in range(1, 100) for c in range(1, 75)
    ]
    inside = [criterion(point, budgets) for point in grid if allowed(point)]
    assert len(inside) >= 1000
    assert criterion(w, budgets) <= min(inside)


@pytest.mark.parametrize("tolerance", [1e-3, 1e-4])
def test_a_loose_tolerance_does_not_keep_the_search_where_it_is(tolerance: float) -> None:
    """A portfolio over the cap by less than the tolerance is better than any within it."""

    vol, (ab, ac, bc) = (0.1, 0.2, 0.3), (0.2, 0.2, 0.8)
    related = ((1.0, ab, ac), (ab, 1.0, bc), (ac, bc, 1.0))
    rows = [[vol[min(i, j)] * vol[max(i, j)] * related[i][j] for j in range(3)] for i in range(3)]
    target = NearestRiskParity(RiskParity({"A": D("0.33"), "B": D("0.33"), "C": D("0.34")}))
    capped = ConstraintSet(FULL, LONG, max_volatility=0.1)
    loose = SolverSettings(tolerance, tolerance, 1000)
    tight = weights_of(run(target, capped, covariance(rows)))

    assert weights_of(run(target, capped, covariance(rows), loose)) == pytest.approx(
        tight, abs=tolerance
    )


def test_a_cap_moved_a_little_moves_the_nearest_portfolio_a_little() -> None:
    """ADR-0088's reason for this criterion, on the example it gives.

    Choosing a barrier's multiplier so that the weights sum to one moves the first asset's
    share of risk from 20% to 36% when the cap goes from 0.375 to 0.37.
    """

    vol, correlations = (0.2, 0.05, 0.2), ((1.0, 0.7, 0.1), (0.7, 1.0, -0.5), (0.1, -0.5, 1.0))
    rows = [[vol[i] * vol[j] * correlations[i][j] for j in range(3)] for i in range(3)]
    budgets = {"A": D("0.2"), "B": D("0.02"), "C": D("0.78")}

    def capped(maximum: float) -> list[float]:
        bounds = LONG.with_asset("C", 0.0, maximum)
        result = run(
            NearestRiskParity(RiskParity(budgets)), ConstraintSet(FULL, bounds), covariance(rows)
        )
        return [float(share) for share in shares(weights_of(result), rows)]

    assert capped(0.375) == pytest.approx([0.2, 0.02, 0.78], abs=1e-9)
    assert capped(0.37) == pytest.approx([0.200763, 0.023152, 0.776085], abs=1e-6)


@pytest.mark.parametrize("seed", range(8))
def test_random_books_meet_their_first_order_conditions(seed: int) -> None:
    """Eight assets, some short, dollar neutral, no weight past a cap that binds."""

    rng = random.Random(seed)
    names = "ABCDEFGH"
    loads = [[rng.gauss(0.0, 0.1) for _ in range(3)] for _ in names]
    rows = [
        [
            math.fsum(x * y for x, y in zip(loads[i], loads[j], strict=True))
            + (rng.uniform(0.05, 0.2) ** 2 if i == j else 0.0)
            for j in range(8)
        ]
        for i in range(8)
    ]
    shorts = frozenset(names[:4])
    parts = [rng.randint(1, 9) for _ in names]
    budgets = {name: D(part) / D(sum(parts)) for name, part in zip(names, parts, strict=True)}
    budgets["H"] = D(1) - sum((budgets[name] for name in names[:-1]), D(0))
    result = run(
        NearestRiskParity(RiskParity(budgets, shorts, 2.0)),
        ConstraintSet(ExposureRange.exactly(0.0), WeightBounds.uniform(-0.35, 0.35)),
        covariance(rows, names),
    )
    w = weights_of(result)

    assert math.fsum(w) == pytest.approx(0.0, abs=1e-10)
    assert math.fsum(abs(v) for v in w) == pytest.approx(2.0, abs=1e-10)
    slopes = pressure(w, [float(budgets[name]) for name in names], rows)
    # Two exposures are exact: one multiplier for the shorts, another for the longs, and the
    # weights at the cap would go on past it.
    for group, side in ((range(4), -1.0), (range(4, 8), 1.0)):
        inside = [slopes[i] for i in group if abs(w[i]) < 0.35 - 1e-9]
        capped = [slopes[i] for i in group if abs(w[i]) >= 0.35 - 1e-9]
        assert max(inside) - min(inside) <= 1e-8
        assert all(side * (value - inside[0]) <= 1e-8 for value in capped)


# --------------------------------------------------------------------------- #
# What has no answer, and what is refused
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("volatilities", "correlations", "percent", "most"),
    [
        # A start that asked for a 256th of each own position would ask too much of C, and
        # one that asked for next to nothing would leave A or B next to nothing too.
        ((0.3, 0.1, 0.3), (0.8, 0.0, -0.5), (20, 2, 78), 0.001),
        ((0.4, 0.1, 0.4), (0.9, -0.2, -0.5), (10, 10, 80), 0.0001),
        # Whole steps would overshoot, further each time.
        ((0.05, 0.2, 0.3), (0.9, 0.5, 0.8), (2, 10, 88), 0.2),
        ((0.4, 0.1, 0.1), (-0.2, 0.0, 0.8), (10, 1, 89), 0.5),
    ],
)
def test_a_cap_far_below_an_assets_own_position(
    volatilities: tuple[float, ...],
    correlations: tuple[float, ...],
    percent: tuple[int, ...],
    most: float,
) -> None:
    ab, ac, bc = correlations
    related = ((1.0, ab, ac), (ab, 1.0, bc), (ac, bc, 1.0))
    rows = tuple(
        tuple(volatilities[min(i, j)] * volatilities[max(i, j)] * related[i][j] for j in range(3))
        for i in range(3)
    )
    budgets = {asset: D(share) / 100 for asset, share in zip("ABC", percent, strict=True)}
    within = ConstraintSet(FULL, LONG.with_asset("C", 0.0, most))
    result = run(NearestRiskParity(RiskParity(budgets)), within, covariance(rows))

    assert result.status is ConstructionStatus.OPTIMAL, result.diagnostics.detail
    w = weights_of(result)
    assert w[2] == pytest.approx(most, abs=1e-11)
    assert math.fsum(w) == pytest.approx(1.0, abs=1e-11)
    # The first-order conditions, which only the nearest portfolio meets: one multiplier
    # for the sum, and C held below what it would have.
    a, b, c = pressure(w, [share / 100 for share in percent], rows)
    assert a == pytest.approx(b, abs=1e-6)
    assert c < min(a, b)


def test_an_asset_kept_from_its_side_leaves_no_portfolio() -> None:
    bounds = WeightBounds.long_only(None).with_asset("B", 0.0, 0.0)
    result = run(NearestRiskParity(RiskParity(BUDGETS)), ConstraintSet(FULL, bounds))

    assert result.status is ConstructionStatus.INFEASIBLE
    assert "long[B]" in result.diagnostics.conflict
    assert "holds every asset on its stated side" in result.diagnostics.detail


def test_no_volatility_at_all_leaves_no_portfolio() -> None:
    result = run(
        NearestRiskParity(RiskParity(BUDGETS)), ConstraintSet(FULL, LONG, max_volatility=0.0)
    )

    assert result.status is ConstructionStatus.INFEASIBLE
    assert result.diagnostics.conflict == ("risk budgets", "volatility <= 0.0")


def test_limits_that_conflict_are_named() -> None:
    result = run(
        NearestRiskParity(RiskParity(BUDGETS, SHORT_A, 2.0)),
        _exactly(0.0, max_volatility=0.1),
    )

    assert result.status is ConstructionStatus.INFEASIBLE
    assert "volatility <= 0.1" in result.diagnostics.conflict


@pytest.mark.parametrize(
    "limits",
    [
        ConstraintSet(FULL, WeightBounds.long_only(0.45)),
        ConstraintSet(FULL, LONG, max_volatility=0.168),
        ConstraintSet(FULL, LONG.with_asset("C", 0.0, 0.001)),
    ],
    ids=["bound", "cap", "a small first holding"],
)
def test_every_step_budget_short_of_the_nearest_portfolio_is_kept(limits: ConstraintSet) -> None:
    def within(steps: int) -> ConstructionResult:
        budget = replace(SETTINGS, max_iterations=steps)
        return run(NearestRiskParity(RiskParity(BUDGETS)), limits, settings=budget)

    needed = within(SETTINGS.max_iterations).diagnostics.iterations
    assert within(needed).status is ConstructionStatus.OPTIMAL
    for steps in range(1, needed):
        result = within(steps)
        assert result.status is ConstructionStatus.ITERATION_LIMIT
        assert result.weights is None
        assert result.diagnostics.iterations <= steps
        assert result.diagnostics.binding == ()


BOUNDED: Mapping[str, ConstraintSet] = {
    "gross cap": _exactly(-0.2, max_gross_exposure=8.0),
    "volatility cap": _exactly(-0.2, max_volatility=1.0),
    "turnover": _exactly(-0.2, turnover=TurnoverLimit({"A": -0.4, "B": 0.4, "C": 0.2}, 9.0)),
    "every weight": _exactly(-0.2, max_abs_weight=5.0),
    "every long": ConstraintSet(
        ExposureRange.exactly(-0.2), FREE.with_asset("B", None, 3.0).with_asset("C", None, 3.0)
    ),
    "every short": ConstraintSet(ExposureRange.exactly(-0.2), FREE.with_asset("A", -5.0, None)),
}


@pytest.mark.parametrize("limits", BOUNDED.values(), ids=BOUNDED.keys())
def test_a_book_of_longs_and_shorts_is_sized_by_whatever_bounds_it(limits: ConstraintSet) -> None:
    target = RiskParity(BUDGETS, SHORT_A)
    assert run(NearestRiskParity(target), limits).weights == run(target, limits).weights


@pytest.mark.parametrize("net", [-0.2, 0.2], ids=["its own way", "the other way"])
def test_a_book_nothing_bounds_is_refused_whatever_its_budgets_leave_it(net: float) -> None:
    unbounded = ConstraintSet(
        ExposureRange.exactly(net), FREE.with_asset("B", None, 3.0).with_asset("A", None, 0.0)
    )
    with pytest.raises(ConstructionInputError, match="needs its size bounded"):
        run(NearestRiskParity(RiskParity(BUDGETS, SHORT_A)), unbounded)


def test_a_bound_on_one_short_does_not_bound_a_book_with_two() -> None:
    limits = ConstraintSet(ExposureRange.exactly(-0.2), FREE.with_asset("A", -5.0, None))
    with pytest.raises(ConstructionInputError, match="needs its size bounded"):
        run(NearestRiskParity(RiskParity(BUDGETS, frozenset({"A", "B"}))), limits)


def test_what_the_nearest_portfolio_cannot_be_asked() -> None:
    with pytest.raises(ConstructionInputError, match="nearest a RiskParity"):
        NearestRiskParity(None)  # type: ignore[arg-type]
    problem = ConstructionProblem(
        covariance(),
        NearestRiskParity(RiskParity(BUDGETS)),
        ConstraintSet(FULL, LONG),
        SETTINGS,
    )
    with pytest.raises(ConstructionInputError, match="budgets over the whole universe"):
        construct_with_cardinality(problem, 2)


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #


def test_sides_and_a_size_enter_the_identity_only_when_stated() -> None:
    assert RiskParity(None).rendering() == ["objective=risk_parity", "budgets=equal"]
    assert RiskParity(None, frozenset("BA"), 2.0).rendering() == [
        "objective=risk_parity",
        "budgets=equal",
        "short='A'",
        "short='B'",
        "gross=2.0",
    ]
    assert NearestRiskParity(RiskParity({"A": D(1)}, SHORT_A)).rendering() == [
        "objective=nearest_risk_parity",
        "budget['A']=1",
        "short='A'",
    ]
    # Any collection of the assets held short is one statement.
    listed: Any = ["B", "A", "B"]
    assert RiskParity(None, listed) == RiskParity(None, frozenset("AB"))
