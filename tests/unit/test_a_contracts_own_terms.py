"""A contract's size and its name are what its exchange says, exactly (v4.5).

A multiplier read from a provider was cut to a whole number (V45-F31); an option's symbol
rounded its strike to a thousandth, so two strikes a half-tick apart were one contract
(V45-F36); and a chain took two contracts of one month under one symbol, and would have
spliced one's bars into the other's place (V45-F37).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from alphalab.api import future_contract_from_spec, option_contract_from_spec
from alphalab.core.enums import Side
from alphalab.data.assets import FutureSpec, OptionSpec
from alphalab.futures.chain import ContractChain, RollPolicy, RollTrigger
from alphalab.futures.continuous import ContinuousFutures, _key
from alphalab.futures.contract import FutureContract, contract_tick_value, futures_symbol
from alphalab.futures.exceptions import FuturesInputError
from alphalab.futures.roll import AdjustmentMethod
from alphalab.options.contract import OptionContract, occ_symbol
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.strategy import (
    OptionLeg,
    OptionStrategy,
    compute_payoff_at_expiry,
    compute_pnl,
)

D = Decimal


def _at(year: int, month: int, day: int) -> float:
    return datetime(year, month, day, 21, tzinfo=UTC).timestamp()


# --------------------------------------------------------------------------- #
# V45-F31: a multiplier is a size, and need not be whole
# --------------------------------------------------------------------------- #


def _future_spec(multiplier: float) -> FutureSpec:
    return FutureSpec(
        symbol="MBTZ26", currency="USD", exchange="XCME", root="MBT", expiry=_at(2026, 12, 25),
        multiplier=multiplier, tick_size=5.0, contract_month=_at(2026, 12, 1),
    )  # fmt: skip


def _option_spec(multiplier: float) -> OptionSpec:
    return OptionSpec(
        symbol="WM1Z26C", currency="USD", exchange="XCME", underlying_symbol="MBT",
        strike=60_000.0, expiry=_at(2026, 12, 25), option_type=OptionType.CALL,
        style=ExerciseStyle.EUROPEAN, multiplier=multiplier,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("stated", "held"), [(0.1, D("0.1")), (1.5, D("1.5")), (1000.0, 1000), (50.0, 50)]
)
def test_a_multiplier_is_carried_exactly(stated: float, held: int | Decimal) -> None:
    future = future_contract_from_spec(_future_spec(stated))
    option = option_contract_from_spec(_option_spec(stated))
    assert future.multiplier == option.multiplier == held
    assert type(future.multiplier) is type(option.multiplier) is type(held)


def test_a_tenth_of_a_coin_ticks_and_pays_a_tenth() -> None:
    """A micro bitcoin future moves in 5 dollars a coin: 0.50 a contract."""

    future = future_contract_from_spec(_future_spec(0.1))
    assert contract_tick_value(future).amount == D("0.5")
    call = option_contract_from_spec(_option_spec(0.1))
    held = OptionStrategy((OptionLeg(call, Side.BUY, 1),))
    assert compute_payoff_at_expiry(held, D(65_000)) == D(500)


def test_a_chain_is_identified_by_a_whole_multiplier_as_it_always_was() -> None:
    def key(multiplier: int | Decimal) -> str:
        chain = ContractChain("CL", tuple(_wti(month, multiplier) for month in (11, 12)))
        policy = RollPolicy(RollTrigger.CALENDAR_DAYS_BEFORE_EXPIRY, 5)
        return _key(ContinuousFutures(chain, policy, AdjustmentMethod.UNADJUSTED, None, None), ())

    assert '"CL_202611"' in key(1000)
    assert ", 1000, " in key(1000)
    assert key(1000) == key(D("1000")) == key(D("1000.0"))
    assert ', "0.1", ' in key(D("0.1"))


def _wti(month: int, multiplier: int | Decimal) -> FutureContract:
    return FutureContract(
        "CL", _at(2026, month, 1), _at(2026, month, 20), multiplier, D("0.01"), "USD"
    )


# --------------------------------------------------------------------------- #
# V45-F36: every strike its own symbol
# --------------------------------------------------------------------------- #


def _call(strike: str) -> OptionContract:
    return OptionContract(
        "6E", D(strike), _at(2026, 12, 18), OptionType.CALL, ExerciseStyle.AMERICAN, 125_000
    )


@pytest.mark.parametrize(
    ("strike", "code"),
    [
        ("150", "00150000"),
        ("150.000", "00150000"),
        ("1.080", "00001080"),
        ("1.0805", "00001080.5"),
        ("1.08050", "00001080.5"),
        ("0.00665", "00000006.65"),
        ("0.0067", "00000006.7"),
    ],
)
def test_a_strikes_code_is_its_own(strike: str, code: str) -> None:
    assert occ_symbol(_call(strike)) == f"6E_20261218_C_{code}"


def test_a_spread_of_neighbouring_strikes_reads_two_prices() -> None:
    legs = (
        OptionLeg(_call("1.0800"), Side.BUY, 1),
        OptionLeg(_call("1.0805"), Side.SELL, 1),
    )
    assert len({occ_symbol(leg.contract) for leg in legs}) == 2
    prices = {occ_symbol(legs[0].contract): D("0.0110"), occ_symbol(legs[1].contract): D("0.0107")}
    paid = D("0.0003") * 125_000
    assert compute_pnl(OptionStrategy(legs), prices, D("1.0900")) == D("62.5") - paid


# --------------------------------------------------------------------------- #
# V45-F37: a chain's contracts are told apart
# --------------------------------------------------------------------------- #


def _vix(day: int, series: str = "") -> FutureContract:
    return FutureContract(
        "VX", _at(2026, 12, 1), _at(2026, 12, day), 1000, D("0.05"), "USD", series
    )


def test_two_contracts_of_one_month_are_named_apart_or_refused() -> None:
    with pytest.raises(FuturesInputError, match="two contracts are both VX_202612"):
        ContractChain("VX", (_vix(9), _vix(16)))
    weekly = ContractChain("VX", (_vix(9, "W49"), _vix(16)))
    assert weekly.symbols == ("VX_202612_W49", "VX_202612")


def test_a_months_only_contract_is_named_as_it_was() -> None:
    assert futures_symbol(_vix(16)) == "VX_202612"
    spec = _future_spec(0.1)
    assert futures_symbol(future_contract_from_spec(spec)) == "MBT_202612"
    assert futures_symbol(future_contract_from_spec(spec, series="W52")) == "MBT_202612_W52"
