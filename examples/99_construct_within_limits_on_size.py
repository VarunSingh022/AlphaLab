"""
AlphaLab Examples
=================

Example 99 : Construct Within Limits on Size

Difficulty : Advanced

Estimated Time : 15 minutes

Prerequisites
-------------

✓ Example 56 (portfolio construction)
✓ Example 57 (risk decomposition and budgets)

Topics
------

• Rebalancing toward the most diversified book within a turnover limit
• The same book under a cap on its volatility
• A risk budget for one sector inside another objective, and why it is on the
  sector's own volatility
• Risk parity with some names held short, sized by its gross exposure
• A dollar-neutral mandate the budgets cannot keep: refused by risk parity, and
  answered by the nearest book, which says how far it is
• What cannot be answered: limits that conflict, and a book nothing bounds

What this shows
---------------

A turnover limit, a volatility cap and a gross exposure depend on how large a
portfolio is, and not only on its proportions. Each is a constraint here: it
narrows which portfolios are allowed and changes nothing in what is optimized.
Where no portfolio keeps every constraint the answer is ``INFEASIBLE`` with the
conflict named. A researcher who wants the budgets relaxed asks for that by
name, with ``NearestRiskParity``.

Run

    python examples/99_construct_within_limits_on_size.py
"""

from _portfolio_world import (
    SYMBOLS,
    banner,
    covariance,
    header,
    refusal,
    row,
    section,
    sectors,
    wrapped,
)

from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionInputError,
    ConstructionObjective,
    ConstructionProblem,
    ConstructionResult,
    ConstructionStatus,
    ExposureRange,
    GroupVolatilityLimit,
    MaximumDiversification,
    MinimumVariance,
    NearestRiskParity,
    RiskParity,
    SolverSettings,
    TurnoverLimit,
    WeightBounds,
    construct,
)

COVARIANCE = covariance()
SETTINGS = SolverSettings(
    feasibility_tolerance=1e-10, convergence_tolerance=1e-10, max_iterations=5_000
)
INVESTED = ExposureRange.exactly(1.0)
LONG = WeightBounds.long_only(None)
TOLERANCE = 1e-9

#: The book held today, as fractions of capital.
HELD = {
    "ATLS": 0.25,
    "BRCK": 0.05,
    "CEDR": 0.20,
    "DUNE": 0.05,
    "ELBE": 0.05,
    "FALK": 0.15,
    "GINZ": 0.20,
    "HAKO": 0.05,
}


def solve(objective: ConstructionObjective, constraints: ConstraintSet) -> ConstructionResult:
    return construct(ConstructionProblem(COVARIANCE, objective, constraints, SETTINGS))


def moved(result: ConstructionResult) -> float:
    """What the answer trades away from today's book, both ways."""

    weights = result.require_weights()
    return sum(abs(weights[name] - HELD[name]) for name in SYMBOLS)


def volatility(result: ConstructionResult) -> float:
    assert result.diagnostics.volatility is not None
    return result.diagnostics.volatility


def ratio(result: ConstructionResult) -> float:
    assert result.diagnostics.diversification_ratio is not None
    return result.diagnostics.diversification_ratio


def shares(result: ConstructionResult) -> dict[str, float]:
    """Each name's share of the book's own risk."""

    assert result.diagnostics.risk is not None
    return dict(result.diagnostics.risk.relative)


def main() -> None:
    banner(99, "Construct Within Limits on Size")

    # ----------------------------------------------------------------- #
    # 1. The most diversified book, and how much of the way a limit allows
    # ----------------------------------------------------------------- #

    section("1. Toward the most diversified book, within a turnover limit")
    free = solve(MaximumDiversification(), ConstraintSet(INVESTED, LONG))
    print(header("weight, %"))
    print(row("held today", HELD))
    print(row("no limit", free.require_weights()))
    steps = [free]
    for limit in (0.60, 0.30, 0.15):
        limited = solve(
            MaximumDiversification(),
            ConstraintSet(INVESTED, LONG, turnover=TurnoverLimit(HELD, limit)),
        )
        print(row(f"turnover <= {limit:.0%}", limited.require_weights()))
        assert moved(limited) <= limit + TOLERANCE
        assert ratio(limited) < ratio(steps[-1])  # less room, less diversified
        steps.append(limited)
    print()
    print(f"  {'':<20}{'traded, %':>11}{'ratio':>9}{'vol %/day':>12}")
    for name, result in zip(("no limit", "60%", "30%", "15%"), steps, strict=True):
        print(
            f"  {name:<20}{100 * moved(result):11.1f}{ratio(result):9.4f}"
            f"{100 * volatility(result):12.3f}"
        )
    print(
        "  Every row is the best the limit allows. Nothing about the objective\n"
        "  changed, and no weight was scaled back afterwards."
    )

    # ----------------------------------------------------------------- #
    # 2. The same objective under a volatility cap
    # ----------------------------------------------------------------- #

    section("2. The most diversified book under a volatility cap")
    calm = solve(MinimumVariance(), ConstraintSet(INVESTED, LONG))
    cap = round(0.5 * (volatility(calm) + volatility(free)), 5)
    capped = solve(MaximumDiversification(), ConstraintSet(INVESTED, LONG, max_volatility=cap))
    print(f"  {'':<20}{'vol %/day':>11}{'ratio':>9}")
    for name, result in (("least variance", calm), ("under the cap", capped), ("no cap", free)):
        print(f"  {name:<20}{100 * volatility(result):11.4f}{ratio(result):9.4f}")
    print(wrapped("binding under the cap", capped.diagnostics.binding))
    assert abs(volatility(capped) - cap) <= TOLERANCE
    assert ratio(calm) < ratio(capped) < ratio(free)
    below = solve(
        MaximumDiversification(),
        ConstraintSet(INVESTED, LONG, max_volatility=round(0.9 * volatility(calm), 5)),
    )
    print(f"  a cap below the least there is: {below.status.name}")
    print(wrapped("in conflict", below.diagnostics.conflict))
    assert below.status is ConstructionStatus.INFEASIBLE and below.weights is None

    # ----------------------------------------------------------------- #
    # 3. A risk budget for a sector
    # ----------------------------------------------------------------- #

    section("3. A risk budget for one sector, inside another objective")
    technology = sectors().members("Technology")
    free_share = sum(shares(free)[name] for name in technology) * volatility(free)
    budget = round(0.8 * free_share, 5)
    held_down = solve(
        MaximumDiversification(),
        ConstraintSet(
            INVESTED,
            LONG,
            group_volatility=(GroupVolatilityLimit(sectors(), "Technology", budget),),
        ),
    )
    contributed = sum(shares(held_down)[name] for name in technology) * volatility(held_down)
    own = held_down.diagnostics.limit_values["volatility of sector[Technology]"]
    print(header("weight, %"))
    print(row("no budget", free.require_weights()))
    print(row("with it", held_down.require_weights()))
    print(f"  Technology contributes, without a budget : {100 * free_share:.4f}% a day")
    print(f"  its budget                               : {100 * budget:.4f}% a day")
    print(f"  its own volatility in the answer         : {100 * own:.4f}% a day")
    print(f"  what it contributes in the answer        : {100 * contributed:.4f}% a day")
    assert own <= budget + TOLERANCE
    assert contributed <= own + TOLERANCE  # a contribution is never more than that
    print(
        "  The limit is on what the sector would have moved by itself. That is a\n"
        "  convex constraint, so the answer is certified, and the sector can never\n"
        "  contribute more than it whatever else is held."
    )

    # ----------------------------------------------------------------- #
    # 4. Risk parity, long and short
    # ----------------------------------------------------------------- #

    section("4. Equal risk from every name, three of them short")
    shorts = frozenset({"DUNE", "HAKO", "BRCK"})
    target = RiskParity(None, shorts, gross_exposure=1.5)
    anywhere = ConstraintSet(ExposureRange.between(-1.5, 1.5), WeightBounds.unbounded())
    parity = solve(target, anywhere)
    weights = parity.require_weights()
    print(header())
    print(row("weight, %", weights))
    print(row("risk share, %", shares(parity)))
    net = sum(weights.values())
    print(f"  gross {sum(abs(value) for value in weights.values()):.4f}, net {net:+.4f}")
    assert all((weights[name] < 0.0) == (name in shorts) for name in SYMBOLS)
    assert all(abs(share - 1.0 / len(SYMBOLS)) <= TOLERANCE for share in shares(parity).values())

    # ----------------------------------------------------------------- #
    # 5. A mandate the budgets cannot keep
    # ----------------------------------------------------------------- #

    section("5. The same budgets, dollar neutral, no name past 30%")
    neutral = ConstraintSet(ExposureRange.exactly(0.0), WeightBounds.uniform(-0.30, 0.30))
    exact = solve(target, neutral)
    print(f"  risk parity       : {exact.status.name}")
    print(wrapped("in conflict", exact.diagnostics.conflict))
    assert exact.status is ConstructionStatus.INFEASIBLE
    nearest = solve(NearestRiskParity(target), neutral)
    weights = nearest.require_weights()
    print(f"  nearest to it     : {nearest.status.name}")
    print(header())
    print(row("weight, %", weights))
    print(row("risk share, %", shares(nearest)))
    print(f"  gross {sum(abs(value) for value in weights.values()):.4f}, ", end="")
    print(f"net {sum(weights.values()) + 0.0:+.4f}")
    deviation, excess = nearest.diagnostics.budget_deviation, nearest.diagnostics.objective_value
    assert deviation is not None and excess is not None
    print(f"  largest distance of a share from its 12.5% budget: {100 * deviation:.2f} points")
    print(f"  excess of the criterion over the budgets' own book: {excess:.5f}")
    assert abs(sum(weights.values())) <= TOLERANCE
    assert max(abs(value) for value in weights.values()) <= 0.30 + TOLERANCE
    assert deviation > TOLERANCE and excess > 0.0
    relaxed = solve(NearestRiskParity(target), anywhere)
    assert relaxed.weights == parity.weights  # where the budgets can be kept, they are

    # ----------------------------------------------------------------- #
    # 6. A question with no answer
    # ----------------------------------------------------------------- #

    section("6. A book nothing bounds")
    try:
        solve(
            NearestRiskParity(RiskParity(None, shorts)),
            ConstraintSet(ExposureRange.exactly(0.2), WeightBounds.unbounded()),
        )
    except ConstructionInputError as error:
        refusal("refused", error)
    else:
        raise AssertionError("a long-short book of unbounded size was solved")


if __name__ == "__main__":
    main()
