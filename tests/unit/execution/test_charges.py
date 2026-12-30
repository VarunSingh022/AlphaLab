"""Charges as markets and brokers state them, worked out on the order (V45-F06, V45-F07).

The figures are arithmetic done here by hand from what each market publishes; which market,
and where it says so, is in ``docs/work/v4.5.0/MARKET_CONVENTIONS.md``. A rate used here is an
input to a test, and nothing in the engine knows any of them.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.rounding import Ties
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import Side
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeRounding,
    ChargeSchedule,
)
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    CostContext,
    ExecutionCostModel,
    ExecutionCosts,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.simulator import ExecutionSimulator

D = Decimal
UP = RoundingDirection.UP
NEAREST = RoundingDirection.NEAREST
BUYS, SELLS = frozenset({Side.BUY}), frozenset({Side.SELL})


def rates(*stated: str) -> tuple[ChargeRate, ...]:
    return tuple(ChargeRate(D(rate)) for rate in stated)


def model(*charges: Charge) -> ExecutionCostModel:
    return ChargeSchedule(charges).costs(
        spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact()
    )


def fills(
    costs: ExecutionCostModel,
    taken: Sequence[tuple[int, str]],
    side: Side = Side.BUY,
    at: float = 1.0,
    **context: Any,
) -> list[ExecutionCosts]:
    """What each fill of one order pays, the order's part so far carried from one to the next."""

    paid, units, value = [], D(0), D(0)
    economics = context.get("economics")
    for quantity, price in taken:
        each = CostContext(
            "A", side, D(quantity), D(price), "USD", "X", at,
            order_filled=units, order_consideration=value, **context,
        )  # fmt: skip
        paid.append(costs.quote(each))
        units += quantity
        value += quantity * (D(price) if economics is None else economics.size(D(price)))
    return paid


def cash(paid: Sequence[ExecutionCosts]) -> Decimal:
    return sum((each.cash_charged for each in paid), D(0))


# --------------------------------------------------------------------------- #
# Taken of the order, however it fills
# --------------------------------------------------------------------------- #

MINIMUM = Charge(
    "brokerage", ChargeBasis.VALUE, rates("0.0008"), BOTH_SIDES,
    role=ChargeRole.COMMISSION, minimum=D(100),
)  # fmt: skip


@pytest.mark.parametrize(
    ("parts", "each"),
    [([3000], ["100"]), ([1000, 1000, 1000], ["100", "0", "0"]), ([1, 2999], ["100", "0"])],
)
def test_a_minimum_is_an_orders_and_not_a_fills(parts: list[int], each: list[str]) -> None:
    """Eight hundredths of a percent of 3,000 at 30, 72.00, is the minimum: once."""

    paid = fills(model(MINIMUM), [(units, "30") for units in parts])
    assert [costs.commission for costs in paid] == [D(amount) for amount in each]


def test_an_order_past_its_minimum_pays_what_is_beyond_it() -> None:
    """9,000 at 30 is 216.00: the first 3,000 pay the minimum, and the rest what is left."""

    paid = fills(model(MINIMUM), [(3000, "30")] * 3)
    assert [costs.commission for costs in paid] == [D(100), D(44), D(72)]
    assert cash(paid) == D(216)


def test_a_flat_charge_is_paid_by_the_first_fill_and_a_new_order_pays_again() -> None:
    flat = model(Charge("ticket", ChargeBasis.ORDER, rates("6.95"), BOTH_SIDES))
    assert [c.fees for c in fills(flat, [(10, "5"), (10, "5"), (10, "5")])] == [D("6.95"), 0, 0]
    assert cash(fills(flat, [(10, "5")])) == D("6.95")


def test_a_charge_a_share_has_a_least_and_a_most_of_the_value() -> None:
    """Half a cent a share, at least a dollar, and never more than one percent of the trade."""

    charge = model(
        Charge(
            "commission", ChargeBasis.UNIT, rates("0.005"), BOTH_SIDES,
            role=ChargeRole.COMMISSION, minimum=D(1), maximum_fraction=D("0.01"),
        )
    )  # fmt: skip
    assert cash(fills(charge, [(1000, "25")])) == D(5)
    assert cash(fills(charge, [(100, "25")])) == D(1)
    assert cash(fills(charge, [(100, "0.25")])) == D("0.25")  # the cap is under the minimum
    assert cash(fills(charge, [(60, "0.25"), (40, "0.25")])) == D("0.25")


def test_a_cap_is_reached_once() -> None:
    """0.000166 a share sold, at most 8.30 a trade."""

    levy = Charge("activity", ChargeBasis.UNIT, rates("0.000166"), SELLS, maximum=D("8.30"))
    paid = fills(model(levy), [(40_000, "10"), (40_000, "10")], Side.SELL)
    assert [costs.fees for costs in paid] == [D("6.64"), D("1.66")]
    assert cash(fills(model(levy), [(80_000, "10")], Side.BUY)) == 0


def test_a_charge_by_size_takes_each_part_at_its_own_rate_or_the_whole_at_one() -> None:
    bands = (ChargeRate(D("0.01")), ChargeRate(D("0.005"), above=D(10_000)))
    marginal = Charge("each", ChargeBasis.VALUE, bands, BOTH_SIDES, role=ChargeRole.COMMISSION)
    whole = replace(marginal, name="whole", whole=True)
    assert cash(fills(model(marginal), [(1500, "10")])) == D(125)
    assert cash(fills(model(whole), [(1500, "10")])) == D(75)
    # Part by part each comes to the same, the whole order's by giving some back.
    assert [c.commission for c in fills(model(marginal), [(900, "10"), (600, "10")])] == [90, 35]
    assert [c.commission for c in fills(model(whole), [(900, "10"), (600, "10")])] == [90, -15]


def test_a_flat_levy_above_a_size() -> None:
    """The United Kingdom's panel levy: 1.50 on a trade above 10,000, nothing on any other."""

    bands = (ChargeRate(D(0)), ChargeRate(D("1.50"), above=D(10_000)))
    levy = model(Charge("panel levy", ChargeBasis.ORDER, bands, BOTH_SIDES))
    assert cash(fills(levy, [(1000, "10")])) == 0
    assert cash(fills(levy, [(1001, "10")])) == D("1.50")
    assert [c.fees for c in fills(levy, [(600, "10"), (600, "10"), (600, "10")])] == [
        0, D("1.50"), 0,
    ]  # fmt: skip


# --------------------------------------------------------------------------- #
# Rounded as the market says, once
# --------------------------------------------------------------------------- #


def test_stamp_duty_rounded_up_to_the_dollar() -> None:
    """A tenth of a percent of 123,450 is 123.45, and Hong Kong takes 124."""

    duty = Charge(
        "stamp duty", ChargeBasis.VALUE, rates("0.001"), BOTH_SIDES,
        role=ChargeRole.TAX, rounding=ChargeRounding(D(1), UP),
    )  # fmt: skip
    assert cash(fills(model(duty), [(12_345, "10")])) == D(124)
    paid = fills(model(duty), [(5000, "10"), (5000, "10"), (2345, "10")])
    assert [costs.tax for costs in paid] == [D(50), D(50), D(24)]


@pytest.mark.parametrize(
    ("value", "duty"), [("2690.94", "13.45"), ("2691.00", "13.46"), ("2690.99", "13.45")]
)
def test_stamp_duty_reserve_tax_to_the_nearest_penny_half_up(value: str, duty: str) -> None:
    """HMRC's own pair: 13.4547 is 13.45 and 13.4550 is 13.46."""

    tax = Charge(
        "SDRT", ChargeBasis.VALUE, rates("0.005"), BUYS,
        role=ChargeRole.TAX, rounding=ChargeRounding(D("0.01"), NEAREST, Ties.UP),
    )  # fmt: skip
    assert cash(fills(model(tax), [(1, value)])) == D(duty)
    assert cash(fills(model(tax), [(1, value)], Side.SELL)) == 0


@pytest.mark.parametrize(
    ("direction", "ties", "expected"),
    [
        (UP, None, ["1", "1", "2"]),
        (RoundingDirection.DOWN, None, ["0", "1", "1"]),
        (NEAREST, Ties.UP, ["1", "1", "2"]),
        (NEAREST, Ties.AWAY_FROM_ZERO, ["1", "1", "2"]),
        (NEAREST, Ties.EVEN, ["0", "1", "2"]),
    ],
)
def test_every_rounding(
    direction: RoundingDirection, ties: Ties | None, expected: list[str]
) -> None:
    rounding = ChargeRounding(D(1), direction, ties)
    assert [rounding.round(D(x)) for x in ("0.5", "1", "1.5")] == [D(x) for x in expected]


def test_a_rebates_tie_goes_where_it_is_said_to() -> None:
    assert ChargeRounding(D(1), NEAREST, Ties.UP).round(D("-0.5")) == 0
    assert ChargeRounding(D(1), NEAREST, Ties.AWAY_FROM_ZERO).round(D("-0.5")) == -1


# --------------------------------------------------------------------------- #
# From a date, and of other charges
# --------------------------------------------------------------------------- #

OCTOBER_2024, APRIL_2026 = 1_727_721_000.0, 1_774_981_800.0
STT = Charge(
    "STT", ChargeBasis.VALUE,
    (
        ChargeRate(D("0.000125")),
        ChargeRate(D("0.0002"), OCTOBER_2024),
        ChargeRate(D("0.0005"), APRIL_2026),
    ),
    SELLS, role=ChargeRole.TAX, rounding=ChargeRounding(D(1), NEAREST, Ties.UP),
)  # fmt: skip


@pytest.mark.parametrize(
    ("at", "tax"),
    [
        (OCTOBER_2024 - 1, "235"),
        (OCTOBER_2024, "376"),
        (APRIL_2026 - 1, "376"),
        (APRIL_2026, "940"),
    ],
)
def test_a_tax_has_the_rate_of_its_day(at: float, tax: str) -> None:
    """One NIFTY future of 75 sold at 25,066.70, worth 1,880,002.50, to the nearest rupee."""

    nifty = InstrumentEconomics(D(75), SettlementModel.FUTURES_VARIATION)
    sold = fills(model(STT), [(1, "25066.70")], Side.SELL, at, economics=nifty)
    assert cash(sold) == D(tax)


def test_a_tax_on_charges_is_of_what_they_came_to() -> None:
    """Eighteen percent of the brokerage and the exchange's fee, and not of the stamp duty."""

    charges = (
        Charge("brokerage", ChargeBasis.ORDER, rates("20"), BOTH_SIDES, role=ChargeRole.COMMISSION),
        Charge("exchange", ChargeBasis.VALUE, rates("0.0000173"), BOTH_SIDES),
        Charge("stamp", ChargeBasis.VALUE, rates("0.00002"), BUYS, role=ChargeRole.TAX),
        Charge(
            "GST", ChargeBasis.CHARGES, rates("0.18"), BOTH_SIDES,
            role=ChargeRole.TAX, of=("brokerage", "exchange"),
        ),
    )  # fmt: skip
    (paid,) = fills(model(*charges), [(1000, "1000")])
    assert (paid.commission, paid.fees) == (D(20), D("17.30"))
    assert paid.tax == D("20.00") + D("6.71")  # 0.18 x 37.30 is 6.714
    schedule = ChargeSchedule(charges)
    context = CostContext("A", Side.BUY, D(1000), D(1000), "USD", "X", 1.0)
    named = schedule.itemize(context, D(1_000_000))
    assert list(named) == ["brokerage", "exchange", "stamp", "GST"]
    assert named["GST"] == D("6.714")


def test_a_rounded_tax_on_charges_is_rounded_on_the_order() -> None:
    brokerage = Charge(
        "brokerage", ChargeBasis.VALUE, rates("0.001"), BOTH_SIDES,
        role=ChargeRole.COMMISSION, minimum=D("5.05"),
    )  # fmt: skip
    gst = Charge(
        "GST", ChargeBasis.CHARGES, rates("0.10"), BOTH_SIDES, role=ChargeRole.TAX,
        of=("brokerage",), rounding=ChargeRounding(D("0.01"), NEAREST, Ties.UP),
    )  # fmt: skip
    paid = fills(model(brokerage, gst), [(100, "10"), (100, "10"), (400, "10")])
    assert [costs.tax for costs in paid] == [D("0.51"), 0, D("0.09")]  # 0.505, then 0.60
    assert cash(paid) == D("6.60")


# --------------------------------------------------------------------------- #
# Which fills
# --------------------------------------------------------------------------- #


def test_a_venue_charges_what_takes_and_pays_what_rests() -> None:
    maker = Charge(
        "maker", ChargeBasis.UNIT, rates("-0.002"), BOTH_SIDES,
        role=ChargeRole.COMMISSION, passive=True,
    )  # fmt: skip
    taker = Charge(
        "taker", ChargeBasis.UNIT, rates("0.003"), BOTH_SIDES,
        role=ChargeRole.COMMISSION, passive=False,
    )  # fmt: skip
    costs = model(maker, taker)
    assert cash(fills(costs, [(1000, "10")], passive=True)) == D(-2)
    assert cash(fills(costs, [(1000, "10")], passive=False)) == D(3)


def test_a_charge_falls_on_the_instruments_it_names() -> None:
    only = replace(MINIMUM, assets=frozenset({"B"}))
    assert cash(fills(model(only), [(1, "10")])) == 0
    assert cash(fills(model(replace(only, assets=frozenset({"A", "B"}))), [(1, "10")])) == D(100)


# --------------------------------------------------------------------------- #
# However it fills
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("seed", range(40))
def test_an_order_in_any_parts_is_charged_what_it_is_whole(seed: int) -> None:
    """Every kind of charge at once, a random order, a random division of it: one total."""

    rng = random.Random(seed)

    def some(low: int, high: int, places: int) -> Decimal:
        return D(rng.randint(low, high)).scaleb(-places)

    least = some(0, 500, 2)
    bands = (ChargeRate(some(1, 90, 5)), ChargeRate(some(1, 90, 5), above=some(1, 9000, 0)))
    cent = ChargeRounding(D("0.01"), rng.choice([UP, RoundingDirection.DOWN]))
    first = Charge(
        "a", rng.choice([ChargeBasis.VALUE, ChargeBasis.UNIT]), bands, BOTH_SIDES,
        role=ChargeRole.COMMISSION, minimum=least, maximum=least + some(0, 9000, 2),
        rounding=cent,
    )  # fmt: skip
    second = Charge("b", ChargeBasis.ORDER, rates("1.25"), BOTH_SIDES)
    third = Charge(
        "c", ChargeBasis.CHARGES, (ChargeRate(some(1, 30, 2)),), BOTH_SIDES,
        role=ChargeRole.TAX, of=("a", "b"), rounding=cent,
    )  # fmt: skip
    costs = model(first, second, third)
    total, price = rng.randint(1, 5000), str(some(1, 9999, 2))
    whole = cash(fills(costs, [(total, price)]))
    cuts = sorted(rng.sample(range(1, total), min(total - 1, rng.randint(0, 6))))
    parts = [b - a for a, b in zip([0, *cuts], [*cuts, total], strict=True)]
    paid = fills(costs, [(part, price) for part in parts])
    assert cash(paid) == whole
    assert all(each.fees >= 0 and each.tax >= 0 for each in paid)


# --------------------------------------------------------------------------- #
# What cannot be stated
# --------------------------------------------------------------------------- #

VALUE, RATE = ChargeBasis.VALUE, rates("0.001")


@pytest.mark.parametrize(
    ("made", "why"),
    [
        (lambda: Charge("", VALUE, RATE, BUYS), "has a name"),
        (lambda: Charge("x", VALUE, (), BUYS), "at least one ChargeRate"),
        (lambda: Charge("x", VALUE, RATE, frozenset()), "names no side"),
        (lambda: Charge("x", VALUE, rates("-0.001"), BUYS), "only a commission may be a rebate"),
        (lambda: Charge("x", ChargeBasis.CHARGES, RATE, BUYS), "exactly when it names them"),
        (lambda: Charge("x", VALUE, RATE, BUYS, of=("y",)), "exactly when it names them"),
        (lambda: Charge("x", VALUE, RATE, BUYS, minimum=D(-1)), "minimum is -1"),
        (lambda: Charge("x", VALUE, RATE, BUYS, minimum=D(1), passive=True), "two answers"),
        (
            lambda: Charge("x", VALUE, (ChargeRate(D(1), above=D(5)),), BUYS),
            "says nothing of an order up to 5",
        ),
        (lambda: Charge("x", VALUE, rates("0.1", "0.2"), BUYS), "two rates for one size"),
        (
            lambda: Charge(
                "x", VALUE, (ChargeRate(D("0.2")), ChargeRate(D("0.1"), above=D(5))), BUYS,
                whole=True,
            ),
            "falls as an order grows",
        ),
        (lambda: ChargeRate(0.1), "finite Decimal"),  # type: ignore[arg-type]
        (lambda: ChargeRate(D(1), float("nan")), "an instant in Unix seconds"),
        (lambda: ChargeRounding(D(0), UP), "above zero"),
        (lambda: ChargeRounding(D(1), NEAREST), "states where a tie goes"),
        (lambda: ChargeRounding(D(1), UP, Ties.UP), "has no tie to settle"),
        (lambda: ChargeSchedule((MINIMUM, MINIMUM)), "Two charges are called"),
        (
            lambda: ChargeSchedule(
                (Charge("t", ChargeBasis.CHARGES, RATE, BUYS, of=("later",)), MINIMUM)
            ),
            "does not come before it",
        ),
        (lambda: ChargeSchedule(("fee",)), "holds Charges"),  # type: ignore[arg-type]
    ],
)  # fmt: skip
def test_a_charge_that_says_too_little_or_two_things_is_refused(made: Any, why: str) -> None:
    with pytest.raises(ExecutionValidationError, match=why):
        made()


def test_a_charge_on_what_only_some_fills_pay_is_not_taken_of_the_order() -> None:
    maker = Charge("maker", ChargeBasis.UNIT, rates("0.1"), BOTH_SIDES, passive=True)
    of_it = Charge("levy", ChargeBasis.CHARGES, rates("0.5"), BOTH_SIDES, of=("maker",))
    assert cash(fills(model(maker, of_it), [(10, "1")], passive=True)) == D("1.50")
    assert cash(fills(model(maker, of_it), [(10, "1")], passive=False)) == 0
    rounded = Charge(
        "again", ChargeBasis.CHARGES, rates("0.5"), BOTH_SIDES, of=("levy",),
        rounding=ChargeRounding(D(1), UP),
    )  # fmt: skip
    with pytest.raises(ExecutionValidationError, match="some of its fills and not others"):
        ChargeSchedule((maker, of_it, rounded))


def test_a_cost_model_that_would_leave_a_charge_out_is_refused() -> None:
    schedule = ChargeSchedule((MINIMUM, replace(STT, name="tax")))
    with pytest.raises(
        ExecutionValidationError, match="'tax' is a tax, and the cost model asks NoTax"
    ):
        ExecutionCostModel(NoSpread(), NoSlippage(), NoImpact(), schedule, NoFee(), NoTax())
    with pytest.raises(ExecutionValidationError, match="asks FixedCommission"):
        ExecutionSimulator(cost_model=model(MINIMUM), maker_commission_model=FixedCommission(D(0)))
    with pytest.raises(ExecutionValidationError, match="do not say which"):
        schedule.calculate(D(1), D(1))
