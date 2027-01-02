"""AlphaLab Options Engine.

Option chains, Greeks, implied volatility, volatility surfaces, Black-Scholes
pricing, expiry resolution and multi-leg strategy simulation. Deliberately does
not define a new Position or Order/Side model -- `occ_symbol` and
`open_option_position` bridge option contracts into the existing
`alphalab.portfolio.position.Position`, and `OptionLeg` reuses
`alphalab.core.enums.Side`, avoiding the domain model fragmentation PR-034/035's
unification work had to clean up after the fact.

What v3.4 added
---------------

The inversion (`implied_volatility`), which refuses rather than fabricating when
a quote has no volatility that reproduces it; `ModelAssumptions`, so a Greek can
travel with the four things the model does not do; and `resolve_expiration`,
which says whether a contract was exercised, assigned or abandoned and moves
cash and underlying units as two separate signed quantities.

What v3.13 added
----------------

A second model: a Cox-Ross-Rubinstein lattice of a stated number of steps
(`BinomialLattice`) that exercises an American contract early and escrows a
stock's cash dividends (`CashDividend`), with its own Greeks and an inversion
on it (`implied_volatility(..., lattice=)`); and interpolation across expiries
in total variance, by name (`implied_vol_across_expiries`), refusing
extrapolation and calendar arbitrage.

What v4.5 added
---------------

A third model, for what may be worth nothing or less: Bachelier's normal one
(`normal_price`, `normal_greeks`, `implied_normal_volatility`), and contracts
that say they may be struck there (`OptionContract.allows_negative_prices`). And
contracts on realized variance: what has been realized, what a smile or a strip of
options implies of the rest, and the two together (`variance_swap_value`).
"""

from alphalab.options.binomial import (
    MAX_STEPS,
    BinomialLattice,
    CashDividend,
    binomial_greeks,
    binomial_price,
    binomial_value,
)
from alphalab.options.carry import FUTURES_CARRY, Carry, CarryKind, dividend_yield, foreign_rate
from alphalab.options.chain import (
    OptionChain,
    by_expiry,
    calls,
    expiries,
    puts,
    strikes_for_expiry,
)
from alphalab.options.contract import OptionContract, occ_symbol, open_option_position
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.exceptions import OptionInputError, OptionPricingError, OptionsError
from alphalab.options.expiration import (
    ExpirationOutcome,
    ExpirationPolicy,
    ExpirationResult,
    Moneyness,
    SettlementStyle,
    intrinsic_value,
    moneyness,
    resolve_expiration,
    resolve_strategy_expiration,
)
from alphalab.options.greeks import Greeks
from alphalab.options.implied import (
    ImpliedVolatility,
    ImpliedVolatilityError,
    implied_volatility,
)
from alphalab.options.model import (
    BLACK_SCHOLES_MERTON,
    NORMAL_BACHELIER,
    ModelAssumptions,
    PricingModel,
)
from alphalab.options.normal import (
    implied_normal_volatility,
    normal_greeks,
    normal_price,
    normal_value,
)
from alphalab.options.pricing import (
    black_scholes_greeks,
    black_scholes_price,
    black_scholes_value,
    time_to_expiry_years,
)
from alphalab.options.strategy import (
    OptionLeg,
    OptionStrategy,
    compute_payoff_at_expiry,
    compute_pnl,
    net_greeks,
    net_premium,
    signed_quantity,
)
from alphalab.options.variance import (
    FairVariance,
    TotalVarianceSmile,
    VarianceConvention,
    capped_variance_value,
    fair_variance,
    realized_variance,
    strip_variance,
    variance_swap_value,
    volatility_swap_value,
)
from alphalab.options.volatility_surface import (
    ExpiryInterpolation,
    SurfaceRefusal,
    VolatilitySurface,
    VolPoint,
    VolSlice,
    implied_vol_across_expiries,
    implied_vol_at,
    surface_expiries,
    surface_from_chain,
    surface_slice,
    term_structure,
)

__all__ = [
    "BLACK_SCHOLES_MERTON",
    "FUTURES_CARRY",
    "MAX_STEPS",
    "NORMAL_BACHELIER",
    "BinomialLattice",
    "Carry",
    "CarryKind",
    "CashDividend",
    "ExerciseStyle",
    "ExpirationOutcome",
    "ExpirationPolicy",
    "ExpirationResult",
    "ExpiryInterpolation",
    "FairVariance",
    "Greeks",
    "ImpliedVolatility",
    "ImpliedVolatilityError",
    "ModelAssumptions",
    "Moneyness",
    "OptionChain",
    "OptionContract",
    "OptionInputError",
    "OptionLeg",
    "OptionPricingError",
    "OptionStrategy",
    "OptionType",
    "OptionsError",
    "PricingModel",
    "SettlementStyle",
    "SurfaceRefusal",
    "TotalVarianceSmile",
    "VarianceConvention",
    "VolPoint",
    "VolSlice",
    "VolatilitySurface",
    "binomial_greeks",
    "binomial_price",
    "binomial_value",
    "black_scholes_greeks",
    "black_scholes_price",
    "black_scholes_value",
    "by_expiry",
    "calls",
    "capped_variance_value",
    "compute_payoff_at_expiry",
    "compute_pnl",
    "dividend_yield",
    "expiries",
    "fair_variance",
    "foreign_rate",
    "implied_normal_volatility",
    "implied_vol_across_expiries",
    "implied_vol_at",
    "implied_volatility",
    "intrinsic_value",
    "moneyness",
    "net_greeks",
    "net_premium",
    "normal_greeks",
    "normal_price",
    "normal_value",
    "occ_symbol",
    "open_option_position",
    "puts",
    "realized_variance",
    "resolve_expiration",
    "resolve_strategy_expiration",
    "signed_quantity",
    "strikes_for_expiry",
    "strip_variance",
    "surface_expiries",
    "surface_from_chain",
    "surface_slice",
    "term_structure",
    "time_to_expiry_years",
    "variance_swap_value",
    "volatility_swap_value",
]
