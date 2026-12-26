"""Unit tests for filling an order from a displayed book (v4.4, ADR-0086).

What a run does with the policy is ``tests/integration/test_orders_walk_the_displayed_book.py``'s.
Here are its parts: what an order takes of the prices it is offered, how a fill
at a displayed price is priced, and the reports one order's executions leave.
"""

from __future__ import annotations

import dataclasses
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.core.enums import Side
from alphalab.execution import (
    BookImpact,
    BookSpread,
    BookWalkFill,
    CostContext,
    DisplayedLevel,
    ExecutionCostModel,
    ExecutionEngine,
    ExecutionSimulator,
    ExecutionState,
    ExecutionValidationError,
    FillStatus,
    LevelFill,
    OrderInstruction,
)
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
    FixedHalfSpread,
    LinearImpact,
    PerTradeFee,
    ProportionalTax,
    reconciles,
)
from alphalab.execution.events import (
    ExecutionCompleted,
    ExecutionPartiallyFilled,
    ExecutionSubmitted,
)
from alphalab.execution.policy import (
    FillDecision,
    ImmediateFill,
    LiquidityContext,
    StrictLiquidityCappedFill,
)
from alphalab.execution.slippage import FixedSlippage

D = Decimal
#: Asks of 100.1 x 40, 100.2 x 60 and 100.4 x 200.
LEVELS = (
    DisplayedLevel(D("100.1"), D(40)),
    DisplayedLevel(D("100.2"), D(60)),
    DisplayedLevel(D("100.4"), D(200)),
)


def asked(quantity: str = "150", available: str | None = "40") -> LiquidityContext:
    return LiquidityContext(
        asset_id="AAPL",
        side=Side.BUY,
        requested_quantity=D(quantity),
        price=D("100"),
        available_quantity=None if available is None else D(available),
        timestamp=7.0,
    )


def taken(decision: FillDecision) -> list[str]:
    return [f"{fill.price} {fill.quantity.normalize():f}" for fill in decision.fills]


# --------------------------------------------------------------------------- #
# What an order takes
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("quantity", "status", "fills"),
    [
        ("30", FillStatus.FULL_FILL, ["100.1 30"]),
        ("40", FillStatus.FULL_FILL, ["100.1 40"]),
        ("150", FillStatus.FULL_FILL, ["100.1 40", "100.2 60", "100.4 50"]),
        ("300", FillStatus.FULL_FILL, ["100.1 40", "100.2 60", "100.4 200"]),
        ("301", FillStatus.PARTIAL_FILL, ["100.1 40", "100.2 60", "100.4 200"]),
    ],
)
def test_an_order_takes_each_price_until_it_is_filled(
    quantity: str, status: FillStatus, fills: list[str]
) -> None:
    decision = BookWalkFill().walk(asked(quantity), LEVELS, whole_units=False)

    assert (decision.status, taken(decision)) == (status, fills)
    assert decision.quantity == sum((fill.quantity for fill in decision.fills), D(0))


def test_what_the_run_took_already_is_not_there_to_take() -> None:
    levels = (replace(LEVELS[0], taken=D(40)), replace(LEVELS[1], taken=D(45)), LEVELS[2])
    decision = BookWalkFill().walk(asked("20"), levels, whole_units=False)

    assert [level.left for level in levels] == [D(0), D(15), D(200)]
    assert taken(decision) == ["100.2 15", "100.4 5"]


def test_the_rate_bounds_what_the_run_takes_of_a_price_in_all() -> None:
    """A quarter of 40, 60 and 200: 10, 15 and 50. The run has 6 of the first already."""

    levels = (replace(LEVELS[0], taken=D(6)), *LEVELS[1:])
    decision = BookWalkFill(D("0.25")).walk(asked("100"), levels, whole_units=False)

    assert decision.status is FillStatus.PARTIAL_FILL
    assert taken(decision) == ["100.1 4", "100.2 15", "100.4 50"]


@pytest.mark.parametrize(
    ("whole_units", "fills"),
    [
        (True, ["100.1 13", "100.2 19", "100.4 2"]),
        (False, ["100.1 13.32", "100.2 19.98", "100.4 0.7"]),
    ],
)
def test_a_run_of_whole_units_takes_the_whole_units_of_its_share(
    whole_units: bool, fills: list[str]
) -> None:
    """0.333 of 40 is 13.32, and of 60 is 19.98."""

    decision = BookWalkFill(D("0.333")).walk(asked("34"), LEVELS, whole_units=whole_units)

    assert (decision.status, taken(decision)) == (FillStatus.FULL_FILL, fills)


@pytest.mark.parametrize("levels", [(), (replace(LEVELS[0], taken=D(40)),)], ids=["none", "taken"])
def test_nothing_left_to_take_is_no_fill(levels: tuple[DisplayedLevel, ...]) -> None:
    decision = BookWalkFill().walk(asked(), levels, whole_units=False)

    assert decision == FillDecision(FillStatus.NO_FILL, None)


def test_an_instrument_that_displays_nothing_is_refused_unless_a_policy_is_named() -> None:
    with pytest.raises(ExecutionValidationError, match=r"AAPL has shown none by 7\.0, nor a quote"):
        BookWalkFill().walk(asked(), None, whole_units=False)

    named = BookWalkFill(otherwise=ImmediateFill())
    assert named.walk(asked(), None, whole_units=False) == ImmediateFill().decide(asked())


@pytest.mark.parametrize("rate", [D(0), D("-0.1"), D("1.01"), D("NaN"), D("Infinity"), 0.5, 1])
def test_a_rate_is_a_share(rate: Any) -> None:
    with pytest.raises(ExecutionValidationError, match="participation rate is a Decimal in"):
        BookWalkFill(rate)


@pytest.mark.parametrize("available", ["0", "40", "200", "900"])
def test_what_trades_at_one_price_is_capped_as_a_strict_cap_does(available: str) -> None:
    rate, context = D("0.5"), asked(available=available)

    assert BookWalkFill(rate).decide(context) == StrictLiquidityCappedFill(rate).decide(context)
    with pytest.raises(ExecutionValidationError, match="shows no size"):
        BookWalkFill(rate).decide(asked(available=None))


# --------------------------------------------------------------------------- #
# How a fill at a displayed price is priced
# --------------------------------------------------------------------------- #


def priced(side: Side = Side.BUY, **overrides: Any) -> CostContext:
    """60 bought at 100.2, or sold at 99.8, of a book 99.9 - 100.1 whose middle is 100."""

    settings: dict[str, Any] = {
        "asset_id": "AAPL",
        "side": side,
        "quantity": D(60),
        "reference_price": D("100"),
        "timestamp": 7.0,
        "venue": "SIM",
        "currency": "USD",
        "bid": D("99.9"),
        "ask": D("100.1"),
        "available_liquidity": D(60),
        "level_price": D("100.2") if side is Side.BUY else D("99.8"),
    }
    return CostContext(**{**settings, **overrides})


@pytest.mark.parametrize("side", list(Side))
def test_the_spread_is_what_was_crossed_and_the_impact_what_was_walked(side: Side) -> None:
    context = priced(side)

    assert BookSpread().half_spread(context) == D("0.1")
    assert BookImpact().impact(context) == D("0.1")
    best = replace(context, level_price=context.ask if side is Side.BUY else context.bid)
    assert BookImpact().impact(best) == D(0)


@pytest.mark.parametrize(
    "context",
    [replace(priced(), level_price=None), replace(priced(), ask=None)],
    ids=["no price taken", "an empty side"],
)
def test_a_fill_that_took_no_displayed_price_has_none_to_measure(context: CostContext) -> None:
    for measure in (BookSpread().half_spread, BookImpact().impact):
        with pytest.raises(ExecutionValidationError, match="took no displayed price"):
            measure(context)


def simulator() -> ExecutionSimulator:
    """A spread and an impact model a displayed price replaces, and four costs it does not."""

    return ExecutionSimulator(
        cost_model=ExecutionCostModel(
            spread_model=FixedHalfSpread(D("5")),
            slippage_model=FixedSlippage(D("0.01")),
            impact_model=LinearImpact(D("5")),
            commission_model=PerShareCommission(D("0.005")),
            fee_model=PerTradeFee(D("0.25")),
            tax_model=ProportionalTax(D("0.001"), frozenset({Side.BUY})),
        )
    )


def ordered(quantity: str = "150", side: Side = Side.BUY) -> OrderInstruction:
    return OrderInstruction(
        order_id="ORD-1",
        strategy_id="S",
        asset_id="AAPL",
        quantity=D(quantity),
        price=D("100"),
        side=side,
        venue="SIM",
        currency="USD",
    )


def test_a_fill_at_a_displayed_price_pays_it_the_slippage_and_the_cash_costs() -> None:
    """60 at 100.2 and a cent of slippage: 0.30 commission, 0.25 fee and a tax of 6.01."""

    report = simulator().simulate_fill(
        ordered(),
        D(60),
        D("100"),
        7.0,
        FillStatus.PARTIAL_FILL,
        D("99.9"),
        D("100.1"),
        D(60),
        level_price=D("100.2"),
    )

    assert report.fill_price == D("100.21")
    assert report.slippage == D("0.21")  # a unit, against the middle
    assert report.commission == D("6.56")
    costs = simulator().simulate_costs(
        ordered(), D(60), D("100"), 7.0, D("99.9"), D("100.1"), D(60), level_price=D("100.2")
    )
    assert (costs.spread, costs.slippage, costs.impact) == (D("0.1"), D("0.01"), D("0.1"))
    assert (costs.commission, costs.fees, costs.tax) == (D("0.30"), D("0.25"), D("6.01"))
    assert reconciles(costs, report.slippage, report.commission)


def test_a_resting_fill_trades_at_its_own_price_whatever_the_book_displayed() -> None:
    report = simulator().simulate_fill(
        ordered(),
        D(60),
        D("99.9"),
        7.0,
        FillStatus.PARTIAL_FILL,
        passive=True,
        level_price=D("99.8"),
    )

    assert (report.fill_price, report.slippage) == (D("99.9"), D(0))


def test_a_displayed_bid_below_zero_is_sold_to_whatever_the_middle_above_it() -> None:
    """And one above zero is not carried through it by the slippage configured."""

    below = priced(Side.SELL, reference_price=D("4.25"), bid=D("-0.5"), level_price=D("-0.7"))
    free = ExecutionSimulator().book_costs
    assert free.fill_price(below, free.quote(below)) == D("-0.7")

    slipping = ExecutionSimulator(slippage_model=FixedSlippage(D("0.4"))).book_costs
    above = priced(Side.SELL, reference_price=D("0.4"), bid=D("0.3"), level_price=D("0.3"))
    with pytest.raises(ExecutionValidationError, match="A sale cannot happen"):
        slipping.fill_price(above, slipping.quote(above))


# --------------------------------------------------------------------------- #
# One order's executions
# --------------------------------------------------------------------------- #


def walk(quantity: str, *sizes: str) -> ExecutionState:
    return ExecutionEngine.simulate_levels(
        ExecutionState(),
        ExecutionSimulator(),
        ordered(quantity),
        [(level, D(size)) for level, size in zip(LEVELS, sizes, strict=False)],
        D("100"),
        7.0,
        D("99.9"),
        D("100.1"),
    )


def test_one_submission_and_an_execution_at_each_price() -> None:
    state = walk("150", "40", "60", "50")

    assert [(r.fill_price, r.fill_quantity, r.status) for r in state.history] == [
        (D("100.1"), D(40), FillStatus.PARTIAL_FILL),
        (D("100.2"), D(60), FillStatus.PARTIAL_FILL),
        (D("100.4"), D(50), FillStatus.FULL_FILL),
    ]
    assert {(r.order_id, r.timestamp) for r in state.history} == {("ORD-1", 7.0)}
    assert len({r.execution_id for r in state.history}) == 3
    submitted, *events = state.events
    assert isinstance(submitted, ExecutionSubmitted)
    assert submitted.quantity == D(150)
    first, second, last = events
    assert isinstance(first, ExecutionPartiallyFilled)
    assert isinstance(second, ExecutionPartiallyFilled)
    assert isinstance(last, ExecutionCompleted)
    assert [e.remaining_quantity for e in (first, second)] == [D(110), D(50)]
    assert (last.fill_price, last.fill_quantity) == (D("100.4"), D(50))


def test_what_the_prices_do_not_fill_remains() -> None:
    state = walk("150", "40", "60")

    assert [r.status for r in state.history] == [FillStatus.PARTIAL_FILL] * 2
    last = state.events[-1]
    assert isinstance(last, ExecutionPartiallyFilled)
    assert last.remaining_quantity == D(50)


def test_what_a_level_and_a_fill_are_is_not_changed_in_place() -> None:
    for value in (LEVELS[0], LevelFill(D("100.1"), D(5))):
        with pytest.raises(dataclasses.FrozenInstanceError):
            value.price = D(1)  # type: ignore[misc]
