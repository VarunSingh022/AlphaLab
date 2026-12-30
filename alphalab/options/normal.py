"""Bachelier's normal model: options on what may be worth nothing, or less (v4.5, ADR-0112).

The closed form of :mod:`alphalab.options.pricing` takes the underlying to be lognormal, so
that it can neither reach zero nor be struck at it. Crude oil settled at -37.63 on 20 April
2020, a calendar spread is as often below zero as above it, and power is sold at a negative
price on a windy night. CME Clearing valued its crude oil options by this model from the
margin cycle of 22 April 2020, so that prices and strikes could be negative (advisory 20-171).

The underlying's forward ``F`` is normal about where it is, by a **volatility in units of its
price** a root year -- 25.00 dollars, and not 25%::

    s    = volatility x sqrt(T)
    d    = (F - K) / s
    call = e^(-rT) [ (F - K) N(d) + s n(d) ]
    put  = e^(-rT) [ (K - F) N(-d) + s n(d) ]

``F`` is the spot grown at its :class:`~alphalab.options.carry.Carry`, as in the lognormal
form: for a futures contract, the future's own price. A European contract is priced; an
American one is priced as though it were one, as the lognormal closed form does.

A contract struck at or below zero says that it may be
(:attr:`~alphalab.options.contract.OptionContract.allows_negative_prices`), and only these
functions price it.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Final

from alphalab.options.carry import Carry
from alphalab.options.contract import OptionContract
from alphalab.options.enums import OptionType
from alphalab.options.exceptions import OptionInputError
from alphalab.options.greeks import Greeks
from alphalab.options.implied import (
    MAX_ITERATIONS,
    MIN_IDENTIFIABLE_VEGA,
    PRICE_TOLERANCE,
    ImpliedVolatility,
    ImpliedVolatilityError,
)
from alphalab.options.model import NORMAL_BACHELIER
from alphalab.options.pricing import (
    _DAYS_PER_YEAR,
    _PRICE_QUANT,
    _norm_cdf,
    _norm_pdf,
    _require_market_inputs,
    time_to_expiry_years,
)

__all__ = ["implied_normal_volatility", "normal_greeks", "normal_price", "normal_value"]

#: How narrow, of itself, the inversion's bracket becomes: a volatility in price units has no
#: scale of its own to be close in.
_WIDTH: Final = 1e-15


def normal_value(
    contract: OptionContract,
    spot: float,
    volatility: float,
    risk_free_rate: float,
    years: float,
    *,
    carry: Carry,
) -> float:
    """The value of one unit as a ``float``, before any rounding.

    What the option is worth in the money, and what it may yet come to: the two are added, so
    that a value deep in the money keeps the digits of the second.
    """

    forward = spot * math.exp(carry.cost_of_carry(risk_free_rate) * years)
    ahead = forward - float(contract.strike)
    if contract.option_type is OptionType.PUT:
        ahead = -ahead
    spread = volatility * math.sqrt(years)
    d = abs(ahead) / spread
    hoped = spread * _norm_pdf(d) - abs(ahead) * _norm_cdf(-d)
    return math.exp(-risk_free_rate * years) * (max(ahead, 0.0) + max(hoped, 0.0))


def _validated(
    contract: OptionContract,
    spot: Decimal,
    risk_free_rate: float,
    valuation_timestamp: float,
    carry: Carry,
    volatility: float | None = None,
    market_price: Decimal | None = None,
) -> float:
    """The years left, once every input has been found to be one."""

    _require_market_inputs(spot, risk_free_rate, volatility, market_price)
    if volatility is not None and volatility <= 0.0:
        raise OptionInputError(f"volatility must be positive, got {volatility}.")
    if not isinstance(carry, Carry):
        raise OptionInputError(
            f"carry must be a Carry -- dividend_yield(q), foreign_rate(r_f) or "
            f"FUTURES_CARRY -- got {carry!r}."
        )
    return time_to_expiry_years(contract, valuation_timestamp)


def normal_price(
    contract: OptionContract,
    spot: Decimal,
    volatility: float,
    risk_free_rate: float,
    valuation_timestamp: float,
    *,
    carry: Carry,
) -> Decimal:
    """The price of one contract's underlying unit, to four decimal places.

    As :func:`~alphalab.options.pricing.black_scholes_price`, for a spot of any sign and a
    volatility in units of its price a root year.

    Raises:
        OptionInputError: If an input is not a finite number, the volatility is not positive,
            the carry is not a :class:`~alphalab.options.carry.Carry`, or the contract has
            expired.
    """

    years = _validated(contract, spot, risk_free_rate, valuation_timestamp, carry, volatility)
    value = normal_value(contract, float(spot), volatility, risk_free_rate, years, carry=carry)
    return Decimal(str(value)).quantize(_PRICE_QUANT, rounding=ROUND_HALF_EVEN)


def normal_greeks(
    contract: OptionContract,
    spot: Decimal,
    volatility: float,
    risk_free_rate: float,
    valuation_timestamp: float,
    *,
    carry: Carry,
) -> Greeks:
    """The sensitivities of :func:`normal_value`, in the units of :class:`Greeks`.

    Vega is for one price unit of volatility a root year. Theta is a calendar day's, and rho
    holds the carry's yield fixed, as the lognormal form's do.

    Raises:
        OptionInputError: As :func:`normal_price`.
    """

    years = _validated(contract, spot, risk_free_rate, valuation_timestamp, carry, volatility)
    strike = float(contract.strike)
    cost = carry.cost_of_carry(risk_free_rate)
    grown = math.exp(cost * years)
    forward = float(spot) * grown
    spread = volatility * math.sqrt(years)
    d = (forward - strike) / spread
    discount = math.exp(-risk_free_rate * years)
    density = _norm_pdf(d)
    value = normal_value(contract, float(spot), volatility, risk_free_rate, years, carry=carry)
    sign = 1.0 if contract.option_type is OptionType.CALL else -1.0
    exercised = sign * _norm_cdf(sign * d)
    ageing = discount * (cost * forward * exercised + 0.5 * volatility * density / math.sqrt(years))
    rho = -years * value
    if carry.moves_with_rate:
        rho += years * discount * forward * exercised
    return Greeks(
        delta=discount * grown * exercised,
        gamma=discount * grown * grown * density / spread,
        theta=(risk_free_rate * value - ageing) / _DAYS_PER_YEAR,
        vega=discount * math.sqrt(years) * density,
        rho=rho,
    )


def implied_normal_volatility(
    contract: OptionContract,
    market_price: Decimal,
    spot: Decimal,
    risk_free_rate: float,
    valuation_timestamp: float,
    *,
    carry: Carry,
) -> ImpliedVolatility:
    """The normal volatility, in price units a root year, that reproduces ``market_price``.

    There is always one above the floor, the discounted worth of the forward against the strike:
    a normal price has no ceiling, as the underlying has none and no floor of its own.

    Raises:
        OptionInputError: As :func:`normal_price`.
        ImpliedVolatilityError: If the price is at or below the floor, the bracket did not close,
            or vega at the solution is below
            :data:`~alphalab.options.implied.MIN_IDENTIFIABLE_VEGA`.
    """

    years = _validated(
        contract, spot, risk_free_rate, valuation_timestamp, carry, market_price=market_price
    )
    spot_f, target = float(spot), float(market_price)
    named = f"{contract.option_type.name} at strike {contract.strike}"

    def price_at(volatility: float) -> float:
        return normal_value(contract, spot_f, volatility, risk_free_rate, years, carry=carry)

    forward = spot_f * math.exp(carry.cost_of_carry(risk_free_rate) * years)
    ahead = forward - float(contract.strike)
    discount = math.exp(-risk_free_rate * years)
    floor = discount * max(ahead if contract.option_type is OptionType.CALL else -ahead, 0.0)
    if target <= floor:
        raise ImpliedVolatilityError(
            f"{named} is quoted {target}, at or below its no-arbitrage floor of {floor:.10g}. "
            "Volatility only adds value to an option, so none prices it this low."
        )
    # What it may yet come to is at most s n(0), so this much volatility is too little or just
    # enough; doubling it finds one that is too much.
    low = (target - floor) / discount * math.sqrt(2.0 * math.pi / years)
    high = low
    while price_at(high) < target:
        high *= 2.0
    iterations = 0
    volatility = high
    for iterations in range(1, MAX_ITERATIONS + 1):  # noqa: B007 - the count is reported
        volatility = (low + high) / 2.0
        value = price_at(volatility)
        if abs(value - target) <= PRICE_TOLERANCE or high - low <= _WIDTH * high:
            break
        if value < target:
            low = volatility
        else:
            high = volatility
    else:
        raise ImpliedVolatilityError(
            f"The bracket for {named} did not close within {MAX_ITERATIONS} steps. Returning the "
            "last iterate would present a number the solver itself did not accept."
        )
    vega = normal_greeks(
        contract, spot, volatility, risk_free_rate, valuation_timestamp, carry=carry
    ).vega
    if vega < MIN_IDENTIFIABLE_VEGA:
        raise ImpliedVolatilityError(
            f"Vega at the solution is {vega:.3g}, below {MIN_IDENTIFIABLE_VEGA:g}: a whole unit "
            "of volatility barely moves this price, so the inversion is decided by "
            "floating-point noise rather than by the quote."
        )
    return ImpliedVolatility(
        value=volatility,
        market_price=target,
        repriced=price_at(volatility),
        vega=vega,
        iterations=iterations,
        assumptions=NORMAL_BACHELIER,
        carry=carry,
    )
