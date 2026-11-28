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
"""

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
    "SABR_METHOD",
    "SVI_METHOD",
    "FitStatus",
    "ModelFit",
    "SabrBounds",
    "SabrParameters",
    "SabrQuote",
    "SabrSmile",
    "Smile",
    "SmileQuote",
    "SviBounds",
    "SviParameters",
    "fit_sabr",
    "fit_svi",
    "sabr_parameters",
    "sabr_volatility",
    "svi_parameters",
]
