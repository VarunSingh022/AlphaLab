"""Contracts worth something other than a multiple of their price (v4.5, V45-F12).

The bond and bill figures are ASX's own, from its Interest Rate Derivatives Price and
Valuation Guide (2025), pages 5 to 19: each contract value, variation margin and tick value
it works through, to the cent it prints. The inverse contract is held to arithmetic done here.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, localcontext

import pytest

from alphalab.conventions import (
    ContractValue,
    ConventionInputError,
    ConventionViolationError,
    DecimalRounding,
    InstrumentEconomics,
    InverseValue,
    SettlementModel,
    SuppliedContractValue,
    Ties,
    YieldQuotedBill,
    YieldQuotedBond,
    contract_value_from_primitives,
    contract_value_to_primitives,
    economics_from_primitives,
)
from alphalab.persistence import deserialize, serialize

D = Decimal
STEP = DecimalRounding(8, Ties.UP)
CENT = DecimalRounding(2, Ties.UP)
#: More places than a rounding would touch: the examples the guide leaves unrounded.
FINE = DecimalRounding(12, Ties.UP)

THREE = YieldQuotedBond(D(100_000), D(6), 6, STEP, CENT)
FIVE = YieldQuotedBond(D(100_000), D(2), 10, STEP, CENT)
TEN = YieldQuotedBond(D(100_000), D(6), 20, STEP, CENT)
TWENTY = YieldQuotedBond(D(65_000), D(4), 40, STEP, CENT)
BILL = YieldQuotedBill(D(1_000_000), 90, 365, CENT)


@pytest.mark.parametrize(
    ("contract", "price", "published"),
    [
        (THREE, "95.505", "104180.10"),
        (THREE, "94.490", "101338.06"),
        (THREE, "100", "118000"),
        (FIVE, "98.505", "102424.22"),
        (FIVE, "98.420", "102011.57"),
        (TEN, "95.500", "111972.78"),
        (TEN, "95.350", "110698.74"),
        (TEN, "100", "160000"),
        (TWENTY, "97.500", "80271.88"),
        (TWENTY, "96.660", "71222.18"),
        (TWENTY, "96.550", "70134.16"),
        (TWENTY, "100", "117000"),
        (BILL, "95.00", "987821.38"),
        (BILL, "94.99", "987797.32"),
        (BILL, "94.54", "986715.83"),
        (BILL, "94.51", "986643.82"),
        (BILL, "96.50", "991443.71"),
        (BILL, "96.55", "991564.91"),
        (BILL, "96.54", "991540.66"),
    ],
)
def test_a_contract_is_worth_what_its_exchange_publishes(
    contract: ContractValue, price: str, published: str
) -> None:
    assert contract.worth(D(price)) == D(published)
    assert contract.size(D(price)) == D(published)


def test_the_steps_before_the_last_are_the_published_ones() -> None:
    """Unrounded at the end, the guide's step J for each of the three it works through."""

    assert replace(THREE, result=FINE).worth(D("95.505")) == D("104180.095150")
    assert replace(TEN, result=FINE).worth(D("95.500")) == D("111972.784330")
    assert replace(TWENTY, result=FINE).worth(D("97.500")) == D("80271.880910")


def test_two_published_figures_do_not_follow_the_published_steps() -> None:
    """The guide's twenty-year margin and tick examples, a cent and three cents from its method.

    Its own table for 97.500 ends at 80,271.88 where its text says 80,271.89, so its examples
    for this contract were not all worked by the steps it states. The steps are the rule.
    """

    published = {"96.675": "71372.19", "96.560": "70232.16"}
    apart = {price: TWENTY.worth(D(price)) - D(said) for price, said in published.items()}
    assert apart == {"96.675": D("0.01"), "96.560": D("0.03")}


@pytest.mark.parametrize(
    ("contract", "above", "below", "tick"),
    [
        (THREE, "94.760", "94.750", "27.77"),
        (FIVE, "98.5150", "98.5050", "48.67"),
        (TEN, "94.360", "94.350", "76.87"),
        (BILL, "95.00", "94.99", "24.06"),
    ],
)
def test_a_tick_is_worth_what_the_exchange_says_there(
    contract: YieldQuotedBond | YieldQuotedBill, above: str, below: str, tick: str
) -> None:
    whole = replace(contract, result=FINE)
    assert CENT.round(whole.worth(D(above)) - whole.worth(D(below))) == D(tick)


def test_a_tick_is_worth_more_the_lower_the_yield() -> None:
    """Why no multiplier serves: the ten-year's hundredth at 97 and at 92."""

    at = {p: TEN.worth(D(p)) - TEN.worth(D(p) - D("0.01")) for p in ("97.00", "92.00")}
    assert at == {"97.00": D("98.50"), "92.00": D("61.90")}


def test_a_yield_below_nothing_is_a_price_above_a_hundred() -> None:
    assert TEN.worth(D("100.5")) > TEN.worth(D("100")) > TEN.worth(D("99.5"))


def test_an_inverse_contract_is_a_sum_divided_by_the_price() -> None:
    one = InverseValue(D(100))
    assert one.size(D(50_000)) == D("0.002")
    gained = one.worth(D(40_000)) - one.worth(D(50_000))
    assert 1000 * gained == D("-0.5")  # 1,000 contracts of 100: 100,000 x (1/50,000 - 1/40,000)


def test_what_it_answers_does_not_depend_on_who_asks() -> None:
    fine = (TEN.worth(D("95.501")), InverseValue(D(1)).worth(D(3)))
    with localcontext() as coarse:
        coarse.prec = 5
        assert (TEN.worth(D("95.501")), InverseValue(D(1)).worth(D(3))) == fine


@pytest.mark.parametrize(
    "refused",
    [
        lambda: InverseValue(D(0)),
        lambda: InverseValue(100),  # type: ignore[arg-type]
        lambda: YieldQuotedBond(D(0), D(6), 20, STEP, CENT),
        lambda: YieldQuotedBond(D(1), D(-1), 20, STEP, CENT),
        lambda: YieldQuotedBond(D(1), D(6), 0, STEP, CENT),
        lambda: YieldQuotedBond(D(1), D(6), True, STEP, CENT),
        lambda: YieldQuotedBond(D(1), D(6), 20, 8, CENT),  # type: ignore[arg-type]
        lambda: YieldQuotedBill(D(1), 0, 365, CENT),
        lambda: YieldQuotedBill(D(1), 90, 0, CENT),
        lambda: YieldQuotedBill(D(1), 90, 365, None),  # type: ignore[arg-type]
    ],
)
def test_a_contract_that_says_too_little_is_refused(refused: object) -> None:
    with pytest.raises(ConventionInputError):
        refused()  # type: ignore[operator]


def test_a_price_with_no_value_is_refused() -> None:
    for contract, price in ((InverseValue(D(1)), "0"), (InverseValue(D(1)), "-3")):
        with pytest.raises(ConventionViolationError, match="must be above zero"):
            contract.size(D(price))
    with pytest.raises(ConventionViolationError, match="nothing can be discounted"):
        TEN.worth(D(300))
    with pytest.raises(ConventionViolationError, match="nothing can be discounted"):
        BILL.worth(D(600))
    with pytest.raises(ConventionViolationError, match="finite"):
        BILL.worth(D("NaN"))


# --- as an instrument's economics state it ----------------------------------------------


def test_economics_answer_worth_and_size() -> None:
    plain = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)
    assert plain.worth(D(5000)) == plain.size(D(5000)) == D(250_000)
    assert plain.multiple_at(D(5000)) == 50

    stated = InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION, value=TEN)
    assert stated.worth(D("95.5")) == stated.size(D("95.5")) == D("111972.78")
    assert stated.multiple_at(D("95.5")) * D("95.5") == pytest.approx(D("111972.78"))

    coin = InstrumentEconomics(D(10), SettlementModel.PERPETUAL, value=InverseValue(D(1)))
    assert (coin.worth(D(40_000)), coin.size(D(40_000))) == (D("-0.00025"), D("0.00025"))


@pytest.mark.parametrize("paid", [SettlementModel.CASH_EQUITY, SettlementModel.OPTION_PREMIUM])
def test_what_is_paid_for_at_the_trade_is_worth_what_was_paid(paid: SettlementModel) -> None:
    with pytest.raises(ConventionInputError, match="paid for at the trade"):
        InstrumentEconomics(D(1), paid, value=TEN)


def test_a_value_that_cannot_answer_is_refused() -> None:
    with pytest.raises(ConventionInputError, match="with worth and size"):
        InstrumentEconomics(D(1), SettlementModel.PERPETUAL, value=TEN.worth)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [TEN, BILL, InverseValue(D("0.10"))])
def test_it_is_written_and_read_back(value: ContractValue) -> None:
    economics = InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION, value=value)
    assert economics_from_primitives(deserialize(serialize(economics))) == economics
    assert contract_value_from_primitives(contract_value_to_primitives(value)) == value


def test_economics_that_state_no_value_are_written_as_they_were() -> None:
    plain = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)
    assert deserialize(serialize(plain)) == {
        "multiplier": "50",
        "settlement": "futures_variation",
        "lot": None,
        "minimum_notional": None,
        "allows_negative_prices": False,
    }


class _Mine:
    """A caller's own: a contract worth the square of its price."""

    def worth(self, price: Decimal) -> Decimal:
        return price * price

    def size(self, price: Decimal) -> Decimal:
        return price * price


def test_a_callers_own_value_serves_and_is_written_as_what_it_is() -> None:
    economics = InstrumentEconomics(D(2), SettlementModel.FUTURES_VARIATION, value=_Mine())
    assert economics.worth(D(3)) == 18
    written = contract_value_to_primitives(_Mine())
    named = f"{_Mine.__module__}._Mine"
    assert written == {"kind": "supplied", "type": named, "description": named}
    read = contract_value_from_primitives(written)
    assert isinstance(read, SuppliedContractValue) and read.is_of(_Mine())
    assert contract_value_to_primitives(read) == written
    for asked in (read.worth, read.size):
        with pytest.raises(ConventionViolationError, match="was not supplied again"):
            asked(D(3))


@pytest.mark.parametrize(
    "damaged",
    [
        "inverse",
        {},
        {"kind": "cubic"},
        {"kind": "inverse"},
        {"kind": "inverse", "face": 1},
        {"kind": "inverse", "face": "a lot"},
        {"kind": "inverse", "face": "1", "more": 2},
        {"kind": "supplied", "type": "mine"},
        {"kind": "supplied", "type": "mine", "description": ""},
        contract_value_to_primitives(TEN) | {"step": 8},
        contract_value_to_primitives(TEN) | {"step": {"places": 8, "ties": "sideways"}},
        contract_value_to_primitives(TEN) | {"half_years": "20"},
        contract_value_to_primitives(BILL) | {"days": 0},
    ],
)
def test_a_damaged_value_is_refused(damaged: object) -> None:
    with pytest.raises(ConventionInputError):
        contract_value_from_primitives(damaged)
