"""Options on what may be worth less than nothing (V45-F21, ADR-0112).

Bachelier's closed form, held to its definition: the discounted expectation of what the option
pays when the forward is normal. That integral is done here by Simpson's rule, from the strike,
where what it pays begins, to sixteen deviations past the forward.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal

import pytest

from alphalab.options import (
    FUTURES_CARRY,
    NORMAL_BACHELIER,
    BinomialLattice,
    Carry,
    ExerciseStyle,
    ExpirationPolicy,
    ImpliedVolatilityError,
    OptionContract,
    OptionInputError,
    OptionType,
    PricingModel,
    SettlementStyle,
    binomial_price,
    black_scholes_greeks,
    black_scholes_price,
    dividend_yield,
    implied_normal_volatility,
    implied_volatility,
    intrinsic_value,
    normal_greeks,
    normal_price,
    normal_value,
    occ_symbol,
    resolve_expiration,
)

D = Decimal
NOW = 1_700_000_000.0
YEAR = 365.25 * 86400


def _option(kind: OptionType, strike: str, years: float = 0.5) -> OptionContract:
    return OptionContract("CL", D(strike), NOW + years * YEAR, kind, ExerciseStyle.EUROPEAN, 1000,
                          allows_negative_prices=True)  # fmt: skip


def _expected(
    kind: OptionType, forward: float, strike: float, spread: float, pieces: int = 4_000
) -> float:
    """The mean of what the option pays, from its strike to sixteen deviations from the forward."""

    sign = 1.0 if kind is OptionType.CALL else -1.0
    far = forward + sign * 16.0 * spread
    if sign * (far - strike) <= 0:
        return 0.0
    step = (far - strike) / pieces
    total = 0.0
    for n in range(pieces + 1):
        x = strike + n * step
        density = math.exp(-0.5 * ((x - forward) / spread) ** 2) / (spread * math.sqrt(2 * math.pi))
        weight = 1.0 if n in (0, pieces) else 4.0 if n % 2 else 2.0
        total += weight * sign * (x - strike) * density
    return total * abs(step) / 3.0


@pytest.mark.parametrize("kind", OptionType)
@pytest.mark.parametrize(
    ("forward", "strike"),
    [(20.0, "20"), (20.0, "25"), (3.0, "-5"), (-37.63, "-40"), (-37.63, "0"), (0.0, "0.5")],
)
def test_it_is_worth_the_expectation_of_what_it_pays(
    kind: OptionType, forward: float, strike: str
) -> None:
    contract, volatility, rate, years = _option(kind, strike), 25.0, 0.03, 0.5
    spread = volatility * math.sqrt(years)
    by_hand = math.exp(-rate * years) * _expected(kind, forward, float(strike), spread)
    value = normal_value(contract, forward, volatility, rate, years, carry=FUTURES_CARRY)
    assert value == pytest.approx(by_hand, rel=1e-10)


def test_one_at_the_money_is_two_fifths_of_a_deviation() -> None:
    """``s / sqrt(2 pi)``: 25.00 a root year over half of one is 7.0524, discounted at 3%."""

    price = normal_price(_option(OptionType.CALL, "20"), D(20), 25.0, 0.03, NOW,
                         carry=FUTURES_CARRY)  # fmt: skip
    assert price == D("6.9474")
    assert float(price) == pytest.approx(
        math.exp(-0.015) * 25.0 * math.sqrt(0.5) / math.sqrt(2 * math.pi), abs=5e-5
    )


@pytest.mark.parametrize("carry", [FUTURES_CARRY, dividend_yield(0.02)])
def test_a_call_less_a_put_is_the_forward_less_the_strike(carry: Carry) -> None:
    rate, years = 0.04, 0.5
    for spot, strike in itertools.product((-30.0, -1.0, 0.0, 12.0), ("-20", "0", "7.5")):
        call, put = (
            normal_value(_option(kind, strike), spot, 18.0, rate, years, carry=carry)
            for kind in (OptionType.CALL, OptionType.PUT)
        )
        forward = spot * math.exp(carry.cost_of_carry(rate) * years)
        assert call - put == pytest.approx(
            math.exp(-rate * years) * (forward - float(strike)), abs=1e-12
        )


@pytest.mark.parametrize("kind", OptionType)
@pytest.mark.parametrize("carry", [FUTURES_CARRY, dividend_yield(0.02)])
@pytest.mark.parametrize(("spot", "strike"), [("-8", "-5"), ("0", "1"), ("15", "-2")])
def test_each_sensitivity_is_the_change_it_says(
    kind: OptionType, carry: Carry, spot: str, strike: str
) -> None:
    contract = _option(kind, strike)
    volatility, rate, years = 12.0, 0.035, 0.5

    def value(s: float = float(spot), v: float = volatility, r: float = rate,
              t: float = years) -> float:  # fmt: skip
        found: float = normal_value(contract, s, v, r, t, carry=carry)
        return found

    def slope(at: Callable[[float], float], h: float) -> float:
        return (at(h) - at(-h)) / (2 * h)

    greeks = normal_greeks(contract, D(spot), volatility, rate, NOW, carry=carry)
    s = float(spot)
    assert greeks.delta == pytest.approx(slope(lambda h: value(s=s + h), 1e-4), abs=1e-7)
    second = (value(s=s + 0.01) - 2 * value() + value(s=s - 0.01)) / 1e-4
    assert greeks.gamma == pytest.approx(second, abs=1e-6)
    assert greeks.vega == pytest.approx(slope(lambda h: value(v=volatility + h), 1e-4), abs=1e-7)
    assert greeks.rho == pytest.approx(slope(lambda h: value(r=rate + h), 1e-5), abs=1e-6)
    assert greeks.theta * 365.25 == pytest.approx(
        -slope(lambda h: value(t=years + h), 1e-5), abs=1e-5
    )


@pytest.mark.parametrize("kind", OptionType)
@pytest.mark.parametrize("volatility", [0.35, 9.0, 140.0])
def test_a_volatility_is_found_again_from_its_price_on_either_side_of_nothing(
    kind: OptionType, volatility: float
) -> None:
    for spot, strike in (("-37.63", "-35"), ("0", "0"), ("0.5", "-0.25"), ("60", "62.5")):
        contract = _option(kind, strike, years=0.08)
        value = normal_value(contract, float(spot), volatility, 0.02, 0.08, carry=FUTURES_CARRY)
        gone = abs(float(spot) - float(strike)) / (volatility * math.sqrt(0.08))
        if gone > 5.0:
            continue  # what is left of it is less than a price can carry
        found = implied_normal_volatility(
            contract, D(repr(value)), D(spot), 0.02, NOW, carry=FUTURES_CARRY
        )
        assert found.value == pytest.approx(volatility, rel=1e-6)
        assert abs(found.residual) <= 1e-10
        assert found.assumptions is NORMAL_BACHELIER
        assert found.assumptions.model is PricingModel.BACHELIER


def test_a_price_no_volatility_reaches_is_refused() -> None:
    call = _option(OptionType.CALL, "-40")
    worth = math.exp(-0.02 * 0.5) * 10.0
    with pytest.raises(ImpliedVolatilityError, match="no-arbitrage floor"):
        implied_normal_volatility(call, D(repr(worth)), D(-30), 0.02, NOW, carry=FUTURES_CARRY)
    far = _option(OptionType.CALL, "40", years=1 / 365.25)
    with pytest.raises(ImpliedVolatilityError, match="floating-point noise"):
        implied_normal_volatility(far, D("1e-12"), D(-30), 0.02, NOW, carry=FUTURES_CARRY)


def test_a_lognormal_model_refuses_a_strike_no_lognormal_price_reaches() -> None:
    struck = _option(OptionType.PUT, "-1")
    lattice = BinomialLattice(50, ())
    for priced in (
        lambda: black_scholes_price(struck, D(5), 0.3, 0.02, NOW, carry=FUTURES_CARRY),
        lambda: black_scholes_greeks(struck, D(5), 0.3, 0.02, NOW, carry=FUTURES_CARRY),
        lambda: implied_volatility(struck, D(1), D(5), 0.02, NOW, carry=FUTURES_CARRY),
        lambda: binomial_price(struck, D(5), 0.3, 0.02, NOW, carry=FUTURES_CARRY, lattice=lattice),
    ):
        with pytest.raises(OptionInputError, match="price an option struck there by the normal"):
            priced()


def test_a_contract_says_that_its_strike_may_be_below_nothing() -> None:
    said = _option(OptionType.CALL, "-10")
    with pytest.raises(OptionInputError, match="strike must be positive"):
        replace(said, allows_negative_prices=False)
    with pytest.raises(OptionInputError, match="strike must be finite"):
        replace(said, strike=D("Infinity"))
    assert intrinsic_value(said, D(-4)) == 6
    assert intrinsic_value(replace(said, option_type=OptionType.PUT), D(-14)) == 4
    symbols = {occ_symbol(replace(said, strike=D(k))) for k in ("-10", "10", "-1.0805", "-1.0804")}
    assert len(symbols) == 4
    assert any(symbol.endswith("_C_-0001080.5") for symbol in symbols)


def test_an_expiry_below_nothing_is_resolved_where_the_contract_says_it_may_be() -> None:
    policy = ExpirationPolicy(SettlementStyle.CASH, exercise_in_the_money=True)
    put = _option(OptionType.PUT, "5")
    settled = resolve_expiration(put, D(-2), D("-37.63"), policy)
    assert settled.cash_flow == -2 * 1000 * D("42.63")
    delivered = resolve_expiration(
        _option(OptionType.CALL, "-40"), D(1), D("-37.63"),
        ExpirationPolicy(SettlementStyle.PHYSICAL, exercise_in_the_money=True),
    )  # fmt: skip
    # The holder is paid 40 a barrel to take what is worth less than nothing.
    assert delivered.cash_flow == 40_000
    assert delivered.underlying_units == 1000
    with pytest.raises(OptionInputError, match="below nothing is not assumed"):
        resolve_expiration(replace(put, allows_negative_prices=False), D(1), D(-1), policy)


@pytest.mark.parametrize(
    ("spot", "volatility", "carry", "why"),
    [
        (D("NaN"), 1.0, FUTURES_CARRY, "spot must be a finite number"),
        (D(1), 0.0, FUTURES_CARRY, "volatility must be positive"),
        (D(1), float("inf"), FUTURES_CARRY, "volatility must be a finite number"),
        (D(1), 1.0, 0.0, "carry must be a Carry"),
    ],
)
def test_what_is_no_input_is_named(
    spot: Decimal, volatility: float, carry: Carry, why: str
) -> None:
    with pytest.raises(OptionInputError, match=why):
        normal_price(_option(OptionType.CALL, "1"), spot, volatility, 0.02, NOW, carry=carry)
    with pytest.raises(OptionInputError, match="expired"):
        normal_price(_option(OptionType.CALL, "1", years=-1.0), D(1), 1.0, 0.02, NOW,
                     carry=FUTURES_CARRY)  # fmt: skip
