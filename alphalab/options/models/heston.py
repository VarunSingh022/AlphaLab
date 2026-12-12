"""Heston's model priced in semi-closed form, and fitted across expiries (v4.3, ADR-0066 s. 1).

Pricing
-------
A call is Gil-Pelaez's inversion of the characteristic function ``phi`` of the
logarithm of the price at maturity, in one integral::

    C = (S e^(-qT) - K e^(-rT)) / 2
        + e^(-rT) / pi * integral_0^inf Re[e^(-iu ln K) (phi(u - i) - K phi(u)) / (iu)] du

``phi`` is in Albrecher, Mayer, Schoutens and Tistaert's form ("The little
Heston trap", 2007), which stays on the principal branch of the complex
logarithm at every maturity. The integral is taken on ``[0, 1)`` under ``u = t /
(1 - t)`` by a fixed rule the caller states (:class:`KronrodPanels`): the
15-point Kronrod rule on that many equal panels
(:func:`alphalab.common.quadrature.composite_kronrod`, QUADPACK's nodes). A
fixed rule makes a price a smooth function of the parameters, which a fit's
gradient needs and an adaptive rule, choosing different subdivisions at nearby
parameters, does not give. Short maturities need more panels, since the
integrand decays more slowly. A put is its call by parity. The complex
exponential and logarithm are the host's, numerical class 3.

Fitting
-------
:func:`fit_heston` fits ``kappa``, ``theta``, ``xi``, ``rho`` and ``v0`` to call
prices across expiries: by L-BFGS-B, within stated bounds, from a stated start,
on a central-difference gradient whose step is stated, to the weighted sum of
squared price errors. It is an estimate, class 3, and calibration recovery
from the model's own prices is its test.

The step decides whether the tolerance can be reached at all. A central
difference errs by about the objective's third derivative times the step
squared, and that error must sit below the tolerance: where it does not, the
fit chases a gradient wrong by more than it is asked to reach, and whether it
gets there turns on the host's rounding.
"""

from __future__ import annotations

import cmath
import hashlib
import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from alphalab.common.estimate import Estimate, NumericalClass
from alphalab.common.exceptions import AlphaLabValidationError, ConvergenceError
from alphalab.common.optimize import l_bfgs_b, numerical_gradient
from alphalab.common.quadrature import composite_kronrod
from alphalab.options.enums import OptionType
from alphalab.options.exceptions import OptionInputError
from alphalab.options.models.smile import FitStatus, ModelFit

__all__ = [
    "HESTON_METHOD",
    "HestonBounds",
    "HestonParameters",
    "HestonQuote",
    "HestonQuotes",
    "KronrodPanels",
    "fit_heston",
    "heston_characteristic",
    "heston_parameters",
    "heston_price",
]

#: The method a Heston fit's estimate names.
HESTON_METHOD: Final = "alphalab.options.models.heston/little-trap-l-bfgs-b.v1"
_NAMES: Final = ("kappa", "theta", "xi", "rho", "v0")


def _finite(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise OptionInputError(f"{what} is {value!r}; it must be a finite number.")
    return float(value)


def _positive(value: object, what: str) -> float:
    number = _finite(value, what)
    if number <= 0.0:
        raise OptionInputError(f"{what} is {number!r}; it must be positive.")
    return number


@dataclass(frozen=True, slots=True)
class HestonParameters:
    """Heston's mean reversion, long-run variance, volatility of variance, correlation and start.

    Raises:
        OptionInputError: If ``kappa``, ``theta``, ``xi`` or ``v0`` is not
            positive, or ``|rho|`` is not below one.
    """

    kappa: float
    theta: float
    xi: float
    rho: float
    v0: float

    def __post_init__(self) -> None:
        for name in ("kappa", "theta", "xi", "v0"):
            object.__setattr__(self, name, _positive(getattr(self, name), f"Heston's {name}"))
        rho = _finite(self.rho, "Heston's rho")
        if not -1.0 < rho < 1.0:
            raise OptionInputError(f"Heston's rho is in (-1, 1), got {rho!r}.")
        object.__setattr__(self, "rho", rho)

    def as_tuple(self) -> tuple[float, float, float, float, float]:
        return (self.kappa, self.theta, self.xi, self.rho, self.v0)


@dataclass(frozen=True, slots=True)
class KronrodPanels:
    """The pricing integral's rule: the 15-point Kronrod rule on ``panels`` equal panels.

    Stated, since it decides the price. A year's maturity is priced to about
    1e-10 by 64 panels; a tenth of a year needs several hundred.
    """

    panels: int

    def __post_init__(self) -> None:
        if isinstance(self.panels, bool) or not isinstance(self.panels, int) or self.panels < 1:
            raise OptionInputError(f"A rule's panels are a positive integer, got {self.panels!r}.")

    def apply(self, function: Callable[[float], float]) -> float:
        """``function``'s integral on ``[0, 1)`` under this rule, never evaluated at either end."""

        return composite_kronrod(function, 0.0, 1.0, panels=self.panels)


def heston_characteristic(
    u: complex,
    parameters: HestonParameters,
    *,
    log_spot: float,
    maturity: float,
    rate: float,
    dividend: float,
) -> complex:
    """``E[exp(i u ln S_T)]`` under Heston, in the little trap's form, for complex ``u``."""

    kappa, theta, xi, rho, v0 = parameters.as_tuple()
    iu = 1j * u
    beta = kappa - rho * xi * iu
    d = cmath.sqrt(beta * beta + xi * xi * (iu + u * u))
    g = (beta - d) / (beta + d)
    decay = cmath.exp(-d * maturity)
    c = (rate - dividend) * iu * maturity + kappa * theta / (xi * xi) * (
        (beta - d) * maturity - 2.0 * cmath.log((1.0 - g * decay) / (1.0 - g))
    )
    dv = (beta - d) / (xi * xi) * (1.0 - decay) / (1.0 - g * decay)
    return cmath.exp(c + dv * v0 + iu * log_spot)


def heston_price(
    option_type: OptionType,
    parameters: HestonParameters,
    *,
    spot: float,
    strike: float,
    maturity: float,
    rate: float,
    dividend: float,
    quadrature: KronrodPanels,
) -> float:
    """A European call's or put's Heston price, by Gil-Pelaez's integral under a stated rule.

    Raises:
        OptionInputError: If an argument is malformed.
    """

    if not isinstance(option_type, OptionType) or not isinstance(parameters, HestonParameters):
        raise OptionInputError("heston_price takes an OptionType and HestonParameters.")
    if not isinstance(quadrature, KronrodPanels):
        raise OptionInputError(f"quadrature is KronrodPanels, got {quadrature!r}.")
    s = _positive(spot, "The spot")
    k = _positive(strike, "The strike")
    t = _positive(maturity, "The maturity")
    r, q = _finite(rate, "The rate"), _finite(dividend, "The dividend yield")
    log_spot, log_strike = math.log(s), math.log(k)

    def phi(u: complex) -> complex:
        return heston_characteristic(
            u, parameters, log_spot=log_spot, maturity=t, rate=r, dividend=q
        )

    def integrand(x: float) -> float:
        u = x / (1.0 - x)
        value = cmath.exp(-1j * u * log_strike) * (phi(u - 1j) - k * phi(u)) / (1j * u)
        return value.real / ((1.0 - x) * (1.0 - x))

    integral = quadrature.apply(integrand)
    discount = math.exp(-r * t)
    call = 0.5 * (s * math.exp(-q * t) - k * discount) + discount / math.pi * integral
    if option_type is OptionType.CALL:
        return call
    return call - s * math.exp(-q * t) + k * discount


@dataclass(frozen=True, slots=True)
class HestonQuote:
    """One call quoted for a fit: its strike, maturity, price and weight."""

    strike: float
    maturity: float
    price: float
    weight: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "strike", _positive(self.strike, "A quote's strike"))
        object.__setattr__(self, "maturity", _positive(self.maturity, "A quote's maturity"))
        object.__setattr__(self, "price", _positive(self.price, "A quote's price"))
        object.__setattr__(self, "weight", _positive(self.weight, "A quote's weight"))


@dataclass(frozen=True, slots=True)
class HestonQuotes:
    """Calls across expiries on one underlying, and where they came from.

    Attributes:
        spot: The underlying's price.
        rate: The continuously compounded rate, a year.
        dividend: The continuous dividend yield, a year.
        quotes: At least five, one to a strike and maturity: Heston has five
            parameters.
        source: Where the quotes came from.
    """

    spot: float
    rate: float
    dividend: float
    quotes: tuple[HestonQuote, ...]
    source: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "spot", _positive(self.spot, "The spot"))
        object.__setattr__(self, "rate", _finite(self.rate, "The rate"))
        object.__setattr__(self, "dividend", _finite(self.dividend, "The dividend yield"))
        quotes = tuple(self.quotes)
        if len(quotes) < 5 or not all(isinstance(q, HestonQuote) for q in quotes):
            raise OptionInputError(
                "A Heston fit reads at least five HestonQuotes: it fits five parameters."
            )
        if len({(q.strike, q.maturity) for q in quotes}) != len(quotes):
            raise OptionInputError("Each strike and maturity is quoted once.")
        object.__setattr__(self, "quotes", quotes)
        if not isinstance(self.source, str) or not self.source.strip():
            raise OptionInputError("Quotes state where they came from.")

    @property
    def data_id(self) -> str:
        rendered = [self.source, repr(self.spot), repr(self.rate), repr(self.dividend)] + [
            f"{q.strike!r}|{q.maturity!r}|{q.price!r}|{q.weight!r}" for q in self.quotes
        ]
        return hashlib.sha256(json.dumps(rendered).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class HestonBounds:
    """The box each Heston parameter is sought in, each stated."""

    kappa: tuple[float, float]
    theta: tuple[float, float]
    xi: tuple[float, float]
    rho: tuple[float, float]
    v0: tuple[float, float]

    def __post_init__(self) -> None:
        for name in _NAMES:
            low, high = getattr(self, name)
            low, high = _finite(low, f"{name}'s low"), _finite(high, f"{name}'s high")
            if low > high:
                raise OptionInputError(f"Heston's bound on {name} is empty.")
            object.__setattr__(self, name, (low, high))
        if (
            min(self.kappa[0], self.theta[0], self.xi[0], self.v0[0]) <= 0.0
            or self.rho[0] <= -1.0
            or self.rho[1] >= 1.0
        ):
            raise OptionInputError(
                "Heston's bounds admit only positive kappa, theta, xi, v0 and |rho| < 1."
            )

    def as_tuple(self) -> tuple[tuple[float, float], ...]:
        return tuple(getattr(self, name) for name in _NAMES)


def fit_heston(
    quotes: HestonQuotes,
    *,
    start: HestonParameters,
    bounds: HestonBounds,
    quadrature: KronrodPanels,
    step: float,
    tolerance: float,
    max_iterations: int,
    memory: int,
) -> ModelFit:
    """Heston's five parameters fitted to calls across expiries.

    Raises:
        OptionInputError: If the start is outside the bounds, or an argument is
            malformed.
    """

    if not isinstance(quotes, HestonQuotes) or not isinstance(start, HestonParameters):
        raise OptionInputError("fit_heston takes HestonQuotes and HestonParameters to start from.")
    if not isinstance(bounds, HestonBounds):
        raise OptionInputError(f"bounds are HestonBounds, got {bounds!r}.")
    for name, value, (low, high) in zip(_NAMES, start.as_tuple(), bounds.as_tuple(), strict=True):
        if not low <= value <= high:
            raise OptionInputError(
                f"Heston's start has {name}={value!r}, outside [{low!r}, {high!r}]."
            )

    def model(parameters: HestonParameters, quote: HestonQuote) -> float:
        return heston_price(
            OptionType.CALL,
            parameters,
            spot=quotes.spot,
            strike=quote.strike,
            maturity=quote.maturity,
            rate=quotes.rate,
            dividend=quotes.dividend,
            quadrature=quadrature,
        )

    def objective(x: Sequence[float]) -> float:
        parameters = HestonParameters(*x)
        return math.fsum(q.weight * (model(parameters, q) - q.price) ** 2 for q in quotes.quotes)

    def gradient(x: Sequence[float]) -> Sequence[float]:
        return numerical_gradient(objective, x, step=step)

    settings: dict[str, str | int | float | bool] = {
        "model": "heston",
        "objective": "weighted squared error in call price",
        "characteristic": "albrecher-mayer-schoutens-tistaert-2007",
        "quadrature": "kronrod-15-equal-panels",
        "quadrature.panels": quadrature.panels,
        "gradient_step": step,
        "memory": memory,
    }
    for name, value, (low, high) in zip(_NAMES, start.as_tuple(), bounds.as_tuple(), strict=True):
        settings[f"start.{name}"] = value
        settings[f"bound.{name}.low"] = low
        settings[f"bound.{name}.high"] = high
    try:
        found = l_bfgs_b(
            objective,
            gradient,
            start.as_tuple(),
            bounds=bounds.as_tuple(),
            memory=memory,
            tolerance=tolerance,
            max_iterations=max_iterations,
        )
    except ConvergenceError as exc:
        return ModelFit(FitStatus.NOT_CONVERGED, None, (), str(exc))
    except (AlphaLabValidationError, OptionInputError) as exc:
        raise OptionInputError(str(exc)) from exc
    fitted = HestonParameters(*found.x)
    estimate = Estimate(
        HESTON_METHOD,
        quotes.data_id,
        dict(zip(_NAMES, found.x, strict=True)),
        {},
        settings,
        NumericalClass.HOST_LIBM,
        found.convergence,
    )
    errors = tuple(model(fitted, q) - q.price for q in quotes.quotes)
    return ModelFit(FitStatus.CONVERGED, estimate, errors, "")


def heston_parameters(fit: ModelFit) -> HestonParameters:
    """The Heston parameters a converged fit states.

    Raises:
        OptionInputError: If the fit did not converge, or is not a Heston fit.
    """

    if not isinstance(fit, ModelFit) or fit.estimate is None:
        raise OptionInputError("A fit that did not converge has no parameters.")
    if fit.estimate.method != HESTON_METHOD:
        raise OptionInputError(f"This fit is {fit.estimate.method}, not {HESTON_METHOD}.")
    return HestonParameters(*(fit.estimate.parameters[name] for name in _NAMES))
