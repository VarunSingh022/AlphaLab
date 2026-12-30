"""Volatility models: every model a stated estimate (v4.3, ADR-0066, plan N14).

BDY-015 kept parametric fits out of AlphaLab because a fit is a model with
parameters somebody has to choose and defend. ADR-0066 reopens it on those
terms: each fit here is an :class:`~alphalab.common.estimate.Estimate` that
records the quotes and their provenance, the objective and its weights, the
bounds, the starting point, the method and its tolerance, the parameters, and
every quote's error. Nothing is defaulted, and a fit that does not converge
returns its status and no parameters.

* :func:`fit_svi`: raw SVI per expiry, in total variance.
* :func:`fit_sabr`: SABR per expiry by Hagan's expansion, its beta stated.
* :func:`checked_surface`: a surface of SVI slices, refused if it states a
  butterfly or a calendar arbitrage on a stated grid, naming where;
  :func:`arbitrage_diagnostic` measures the same without refusing.
* :func:`local_volatility`: Dupire's, in total variance, read only from a
  checked surface.
* :func:`heston_price` and :func:`fit_heston`: Heston in semi-closed form, by
  the little trap's characteristic function under a stated rule, and fitted
  across expiries.
* :func:`monte_carlo_price`: any payoff of a path -- European, barrier, average,
  digital, lookback, or the caller's own :class:`PathPayoff` -- under GBM, local
  volatility or Heston, with a standard error and a required seed. One seed
  gives the same bits on every host.
"""

from alphalab.options.models.arbitrage import (
    ArbitrageKind,
    ArbitrageViolation,
    CheckedSurface,
    StaticArbitrageError,
    SviSlice,
    arbitrage_diagnostic,
    butterfly_density,
    checked_surface,
    local_volatility,
)
from alphalab.options.models.heston import (
    HESTON_METHOD,
    HestonBounds,
    HestonParameters,
    HestonQuote,
    HestonQuotes,
    KronrodPanels,
    fit_heston,
    heston_characteristic,
    heston_parameters,
    heston_price,
)
from alphalab.options.models.monte_carlo import (
    MONTE_CARLO_METHOD,
    AverageOf,
    AveragePayoff,
    BarrierKind,
    BarrierPayoff,
    DigitalPayoff,
    EuropeanPayoff,
    GbmDynamics,
    HestonDynamics,
    HestonScheme,
    LocalVolDynamics,
    LookbackPayoff,
    MonteCarloPrice,
    PathPayoff,
    monte_carlo_price,
)
from alphalab.options.models.smile import (
    SABR_METHOD,
    SVI_METHOD,
    FitStatus,
    ModelFit,
    SabrBounds,
    SabrParameters,
    SabrQuote,
    SabrSmile,
    Smile,
    SmileQuote,
    SviBounds,
    SviParameters,
    fit_sabr,
    fit_svi,
    sabr_parameters,
    sabr_volatility,
    svi_parameters,
)

__all__ = [
    "HESTON_METHOD",
    "MONTE_CARLO_METHOD",
    "SABR_METHOD",
    "SVI_METHOD",
    "ArbitrageKind",
    "ArbitrageViolation",
    "AverageOf",
    "AveragePayoff",
    "BarrierKind",
    "BarrierPayoff",
    "CheckedSurface",
    "DigitalPayoff",
    "EuropeanPayoff",
    "FitStatus",
    "GbmDynamics",
    "HestonBounds",
    "HestonDynamics",
    "HestonParameters",
    "HestonQuote",
    "HestonQuotes",
    "HestonScheme",
    "KronrodPanels",
    "LocalVolDynamics",
    "LookbackPayoff",
    "ModelFit",
    "MonteCarloPrice",
    "PathPayoff",
    "SabrBounds",
    "SabrParameters",
    "SabrQuote",
    "SabrSmile",
    "Smile",
    "SmileQuote",
    "StaticArbitrageError",
    "SviBounds",
    "SviParameters",
    "SviSlice",
    "arbitrage_diagnostic",
    "butterfly_density",
    "checked_surface",
    "fit_heston",
    "fit_sabr",
    "fit_svi",
    "heston_characteristic",
    "heston_parameters",
    "heston_price",
    "local_volatility",
    "monte_carlo_price",
    "sabr_parameters",
    "sabr_volatility",
    "svi_parameters",
]
