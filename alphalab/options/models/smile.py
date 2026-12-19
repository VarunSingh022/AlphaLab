"""SVI and SABR fitted to one expiry's smile, each fit an estimate (v4.3, ADR-0066 section 1).

BDY-015 kept parametric fits out: a fit is a model with parameters somebody has
to choose and defend, not a reading of quotes. Since ADR-0058 an estimate
records what was chosen, so a fit here records every choice it rests on. The
model is chosen and defended in the record.

* **SVI**, in its raw parameterization (Gatheral, 2004): the total implied
  variance at log-moneyness ``k = ln(K / F)`` is
  ``w(k) = a + b * (rho * (k - m) + sqrt((k - m)^2 + sigma^2))``.
* **SABR** (Hagan, Kumar, Lesniewski and Woodward, 2002): the lognormal
  implied volatility of Hagan's expansion, its ``beta`` stated, not fitted.

What a fit states
-----------------
The smile -- each quote with its weight in the objective, the expiry, and
where the quotes came from -- the bounds, the starting point, and the method's
tolerance, limit and history. Nothing is defaulted (AC-12). The objective is
the weighted sum of squared errors in the quoted quantity: total variance for
SVI, implied volatility for SABR. Each is minimized by L-BFGS-B within its
bounds (:func:`alphalab.common.optimize.l_bfgs_b`).

What a fit returns
------------------
A :class:`ModelFit`: ``CONVERGED`` with its :class:`~alphalab.common.estimate.Estimate`
and every quote's error, fitted less quoted, or ``NOT_CONVERGED`` with the
reason and no parameters. SVI is computed by ``+ - * /`` and ``sqrt`` in a
fixed order, numerical class 2, so its fitted parameters are in its identity.
SABR's expansion takes ``log`` and ``pow``, class 3, so its parameters are
recorded beside its identity and compared by a stated tolerance
(ADR-0058 section 3).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

from alphalab.common.estimate import Estimate, NumericalClass
from alphalab.common.exceptions import AlphaLabValidationError, ConvergenceError
from alphalab.common.optimize import l_bfgs_b, numerical_gradient
from alphalab.options.exceptions import OptionInputError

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

#: The method an SVI fit's estimate names; a change to the fit is a new version.
SVI_METHOD: Final = "alphalab.options.models.svi/raw-l-bfgs-b.v1"
#: The method a SABR fit's estimate names.
SABR_METHOD: Final = "alphalab.options.models.sabr/hagan-l-bfgs-b.v1"


def _finite(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise OptionInputError(f"{what} is {value!r}; it must be a finite number.")
    return float(value)


def _positive(value: object, what: str) -> float:
    number = _finite(value, what)
    if number <= 0.0:
        raise OptionInputError(f"{what} is {number!r}; it must be positive.")
    return number


def _range(value: object, what: str) -> tuple[float, float]:
    if not isinstance(value, tuple) or len(value) != 2:
        raise OptionInputError(f"{what} is a (low, high) pair, got {value!r}.")
    low, high = _finite(value[0], f"{what}'s low"), _finite(value[1], f"{what}'s high")
    if low > high:
        raise OptionInputError(f"{what} runs from {low!r} up to {high!r}, which is empty.")
    return low, high


def _source(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or any(c in value for c in "\n\r"):
        raise OptionInputError(
            f"A smile states where its quotes came from, on one line, got {value!r}."
        )
    return value


class FitStatus(Enum):
    """Whether a fit met its criterion."""

    CONVERGED = "converged"
    NOT_CONVERGED = "not_converged"


@dataclass(frozen=True, slots=True)
class ModelFit:
    """A model fitted to quotes: its estimate and errors, or why it has none.

    Attributes:
        status: Whether the fit met its criterion within its limit.
        estimate: The estimate, when it converged; ``None`` otherwise.
        errors: Each quote's error, fitted less quoted, in the smile's order;
            empty when it did not converge.
        reason: Why it did not converge; empty when it did.
    """

    status: FitStatus
    estimate: Estimate | None
    errors: tuple[float, ...]
    reason: str

    @property
    def largest_error(self) -> float:
        """The largest quote error in magnitude."""

        if not self.errors:
            raise OptionInputError(f"A fit that did not converge has no errors: {self.reason}")
        return max(abs(error) for error in self.errors)


# --------------------------------------------------------------------------- #
# SVI
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SmileQuote:
    """One quote on an expiry's smile: a log-moneyness, its total variance, and its weight.

    Raises:
        OptionInputError: If a field is not finite, the total variance is
            negative, or the weight is not positive.
    """

    log_moneyness: float
    total_variance: float
    weight: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "log_moneyness", _finite(self.log_moneyness, "A quote's log-moneyness")
        )
        variance = _finite(self.total_variance, "A quote's total variance")
        if variance < 0.0:
            raise OptionInputError(f"A total variance is never negative, got {variance!r}.")
        object.__setattr__(self, "total_variance", variance)
        object.__setattr__(self, "weight", _positive(self.weight, "A quote's weight"))


@dataclass(frozen=True, slots=True)
class Smile:
    """One expiry's quotes in total variance, and where they came from.

    Attributes:
        expiry: Years to the expiry, positive.
        quotes: At least five, one to a log-moneyness: SVI has five parameters.
        source: Where the quotes came from: a chain's id, a dataset's.
    """

    expiry: float
    quotes: tuple[SmileQuote, ...]
    source: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "expiry", _positive(self.expiry, "A smile's expiry"))
        quotes = tuple(self.quotes)
        if not all(isinstance(q, SmileQuote) for q in quotes):
            raise OptionInputError("A smile's quotes are SmileQuotes.")
        if len({q.log_moneyness for q in quotes}) != len(quotes):
            raise OptionInputError("A smile quotes each log-moneyness once.")
        object.__setattr__(self, "quotes", quotes)
        _source(self.source)

    @property
    def data_id(self) -> str:
        """SHA-256 over the smile's canonical form: its source, expiry and quotes."""

        rendered = [self.source, repr(self.expiry)] + [
            f"{q.log_moneyness!r}|{q.total_variance!r}|{q.weight!r}" for q in self.quotes
        ]
        return hashlib.sha256(json.dumps(rendered).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SviParameters:
    """Raw SVI's five parameters.

    Raises:
        OptionInputError: If ``b`` is negative, ``|rho|`` is not below one,
            ``sigma`` is not positive, or the smile's minimum, ``a + b * sigma *
            sqrt(1 - rho^2)``, is negative.
    """

    a: float
    b: float
    rho: float
    m: float
    sigma: float

    def __post_init__(self) -> None:
        for name in ("a", "b", "rho", "m", "sigma"):
            object.__setattr__(self, name, _finite(getattr(self, name), f"SVI's {name}"))
        if self.b < 0.0 or not -1.0 < self.rho < 1.0 or self.sigma <= 0.0:
            raise OptionInputError(
                f"SVI needs b >= 0, |rho| < 1 and sigma > 0; got b={self.b!r}, rho={self.rho!r}, "
                f"sigma={self.sigma!r}."
            )
        if self.a + self.b * self.sigma * math.sqrt(1.0 - self.rho * self.rho) < 0.0:
            raise OptionInputError(
                "SVI's least total variance, a + b * sigma * sqrt(1 - rho^2), is negative: no "
                "smile has a negative variance."
            )

    def total_variance(self, log_moneyness: float) -> float:
        """``w(k)``: the total implied variance at ``log_moneyness``."""

        shift = log_moneyness - self.m
        return self.a + self.b * (
            self.rho * shift + math.sqrt(shift * shift + self.sigma * self.sigma)
        )

    def as_tuple(self) -> tuple[float, float, float, float, float]:
        return (self.a, self.b, self.rho, self.m, self.sigma)


@dataclass(frozen=True, slots=True)
class SviBounds:
    """The box each SVI parameter is sought in, each a ``(low, high)`` pair, stated.

    Raises:
        OptionInputError: If a bound is not a finite, non-empty pair, or it
            admits ``b < 0``, ``|rho| >= 1`` or ``sigma <= 0``.
    """

    a: tuple[float, float]
    b: tuple[float, float]
    rho: tuple[float, float]
    m: tuple[float, float]
    sigma: tuple[float, float]

    def __post_init__(self) -> None:
        for name in ("a", "b", "rho", "m", "sigma"):
            object.__setattr__(self, name, _range(getattr(self, name), f"SVI's bound on {name}"))
        if self.b[0] < 0.0 or self.rho[0] <= -1.0 or self.rho[1] >= 1.0 or self.sigma[0] <= 0.0:
            raise OptionInputError(
                "SVI's bounds admit only b >= 0, -1 < rho < 1 and sigma > 0: each bound must "
                "lie inside them."
            )

    def as_tuple(self) -> tuple[tuple[float, float], ...]:
        return (self.a, self.b, self.rho, self.m, self.sigma)


_SVI_NAMES: Final = ("a", "b", "rho", "m", "sigma")


def _svi_objective(
    smile: Smile,
) -> tuple[Callable[[Sequence[float]], float], Callable[[Sequence[float]], Sequence[float]]]:
    ks = [q.log_moneyness for q in smile.quotes]
    ws = [q.total_variance for q in smile.quotes]
    weights = [q.weight for q in smile.quotes]

    def value(x: Sequence[float]) -> float:
        a, b, rho, m, sigma = x
        terms = []
        for k, w, weight in zip(ks, ws, weights, strict=True):
            shift = k - m
            error = a + b * (rho * shift + math.sqrt(shift * shift + sigma * sigma)) - w
            terms.append(weight * error * error)
        return math.fsum(terms)

    def gradient(x: Sequence[float]) -> Sequence[float]:
        a, b, rho, m, sigma = x
        parts: list[list[float]] = [[], [], [], [], []]
        for k, w, weight in zip(ks, ws, weights, strict=True):
            shift = k - m
            root = math.sqrt(shift * shift + sigma * sigma)
            error = a + b * (rho * shift + root) - w
            scale = 2.0 * weight * error
            parts[0].append(scale)
            parts[1].append(scale * (rho * shift + root))
            parts[2].append(scale * b * shift)
            parts[3].append(scale * b * (-rho - shift / root))
            parts[4].append(scale * b * sigma / root)
        return tuple(math.fsum(part) for part in parts)

    return value, gradient


def fit_svi(
    smile: Smile,
    *,
    start: SviParameters,
    bounds: SviBounds,
    tolerance: float,
    max_iterations: int,
    memory: int,
) -> ModelFit:
    """Raw SVI fitted to ``smile`` in total variance, within ``bounds``, from ``start``.

    Args:
        smile: The expiry's quotes, at least five.
        start: Where the search starts. Required.
        bounds: The box it searches. Required.
        tolerance: The projected gradient's largest component accepted.
        max_iterations: The iterations allowed.
        memory: L-BFGS-B's history, the pairs it keeps.

    Raises:
        OptionInputError: If the smile has fewer than five quotes, the start is
            outside the bounds, or an argument is malformed.
    """

    if not isinstance(smile, Smile):
        raise OptionInputError(f"smile is a Smile, got {smile!r}.")
    if len(smile.quotes) < 5:
        raise OptionInputError(
            f"SVI has five parameters, and the smile states {len(smile.quotes)} quotes: too few "
            "to determine them."
        )
    if not isinstance(start, SviParameters) or not isinstance(bounds, SviBounds):
        raise OptionInputError(
            "fit_svi takes SviParameters to start from and SviBounds to keep to."
        )
    for name, value, (low, high) in zip(
        _SVI_NAMES, start.as_tuple(), bounds.as_tuple(), strict=True
    ):
        if not low <= value <= high:
            raise OptionInputError(
                f"SVI's start has {name}={value!r}, outside its bound [{low!r}, {high!r}]."
            )
    objective, gradient = _svi_objective(smile)
    settings: dict[str, str | int | float | bool] = {
        "model": "svi-raw",
        "objective": "weighted squared error in total variance",
        "expiry": smile.expiry,
        "memory": memory,
    }
    for name, value, (low, high) in zip(
        _SVI_NAMES, start.as_tuple(), bounds.as_tuple(), strict=True
    ):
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
    except AlphaLabValidationError as exc:
        raise OptionInputError(str(exc)) from exc
    try:
        fitted = SviParameters(*found.x)
    except OptionInputError as exc:
        return ModelFit(FitStatus.NOT_CONVERGED, None, (), f"the minimum is not a smile: {exc}")
    estimate = Estimate(
        SVI_METHOD,
        smile.data_id,
        dict(zip(_SVI_NAMES, found.x, strict=True)),
        {},
        settings,
        NumericalClass.CORRECTLY_ROUNDED,
        found.convergence,
    )
    errors = tuple(fitted.total_variance(q.log_moneyness) - q.total_variance for q in smile.quotes)
    return ModelFit(FitStatus.CONVERGED, estimate, errors, "")


def svi_parameters(fit: ModelFit) -> SviParameters:
    """The SVI parameters a converged fit states.

    Raises:
        OptionInputError: If the fit did not converge, or is not an SVI fit.
    """

    estimate = _converged(fit, SVI_METHOD)
    return SviParameters(*(estimate.parameters[name] for name in _SVI_NAMES))


def _converged(fit: ModelFit, method: str) -> Estimate:
    if not isinstance(fit, ModelFit) or fit.estimate is None:
        raise OptionInputError(
            f"A fit that did not converge has no parameters: {getattr(fit, 'reason', fit)!r}."
        )
    if fit.estimate.method != method:
        raise OptionInputError(f"This fit is {fit.estimate.method}, not {method}.")
    return fit.estimate


# --------------------------------------------------------------------------- #
# SABR
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SabrQuote:
    """One quote on a SABR smile: a strike, its implied volatility, and its weight."""

    strike: float
    implied_vol: float
    weight: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "strike", _positive(self.strike, "A quote's strike"))
        object.__setattr__(
            self, "implied_vol", _positive(self.implied_vol, "A quote's implied volatility")
        )
        object.__setattr__(self, "weight", _positive(self.weight, "A quote's weight"))


@dataclass(frozen=True, slots=True)
class SabrSmile:
    """One expiry's implied volatilities by strike, its forward, and where they came from.

    Attributes:
        forward: The forward the strikes are struck against.
        expiry: Years to the expiry, positive.
        quotes: At least three, one to a strike: SABR fits three parameters.
        source: Where the quotes came from.
    """

    forward: float
    expiry: float
    quotes: tuple[SabrQuote, ...]
    source: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "forward", _positive(self.forward, "A smile's forward"))
        object.__setattr__(self, "expiry", _positive(self.expiry, "A smile's expiry"))
        quotes = tuple(self.quotes)
        if not all(isinstance(q, SabrQuote) for q in quotes):
            raise OptionInputError("A SABR smile's quotes are SabrQuotes.")
        if len({q.strike for q in quotes}) != len(quotes):
            raise OptionInputError("A smile quotes each strike once.")
        object.__setattr__(self, "quotes", quotes)
        _source(self.source)

    @property
    def data_id(self) -> str:
        rendered = [self.source, repr(self.forward), repr(self.expiry)] + [
            f"{q.strike!r}|{q.implied_vol!r}|{q.weight!r}" for q in self.quotes
        ]
        return hashlib.sha256(json.dumps(rendered).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SabrParameters:
    """SABR's parameters: ``alpha``, ``beta`` (stated), ``rho`` and ``nu``.

    Raises:
        OptionInputError: If ``alpha`` or ``nu`` is not positive, ``beta`` is
            not in ``[0, 1]``, or ``|rho|`` is not below one.
    """

    alpha: float
    beta: float
    rho: float
    nu: float

    def __post_init__(self) -> None:
        for name in ("alpha", "beta", "rho", "nu"):
            object.__setattr__(self, name, _finite(getattr(self, name), f"SABR's {name}"))
        if (
            self.alpha <= 0.0
            or self.nu <= 0.0
            or not 0.0 <= self.beta <= 1.0
            or not -1.0 < self.rho < 1.0
        ):
            raise OptionInputError(
                f"SABR needs alpha > 0, nu > 0, 0 <= beta <= 1 and |rho| < 1; got {self!r}."
            )


@dataclass(frozen=True, slots=True)
class SabrBounds:
    """The box ``alpha``, ``rho`` and ``nu`` are sought in, each stated."""

    alpha: tuple[float, float]
    rho: tuple[float, float]
    nu: tuple[float, float]

    def __post_init__(self) -> None:
        for name in ("alpha", "rho", "nu"):
            object.__setattr__(self, name, _range(getattr(self, name), f"SABR's bound on {name}"))
        if self.alpha[0] <= 0.0 or self.nu[0] <= 0.0 or self.rho[0] <= -1.0 or self.rho[1] >= 1.0:
            raise OptionInputError("SABR's bounds admit only alpha > 0, nu > 0 and -1 < rho < 1.")


#: Below this ``|z|``, ``z / x(z)`` is read from its series, where the ratio is
#: ``0 / 0`` as written.
_SMALL_Z: Final = 1e-6


def sabr_volatility(
    parameters: SabrParameters, forward: float, strike: float, expiry: float
) -> float:
    """Hagan's lognormal implied volatility for ``strike`` against ``forward``.

    ``alpha / ((F K)^((1 - beta) / 2) * (1 + (1 - beta)^2 / 24 * l^2 + (1 - beta)^4 / 1920 * l^4))
    * z / x(z) * (1 + ((1 - beta)^2 / 24 * alpha^2 / (F K)^(1 - beta) + rho * beta * nu * alpha
    / (4 (F K)^((1 - beta) / 2)) + (2 - 3 rho^2) / 24 * nu^2) * T)``, with ``l = ln(F / K)``,
    ``z = nu / alpha * (F K)^((1 - beta) / 2) * l`` and ``x(z) = ln((sqrt(1 - 2 rho z + z^2) +
    z - rho) / (1 - rho))``. At the money ``z / x(z)`` is one, and near it its series
    ``1 - rho z / 2``.
    """

    f, k, t = (
        _positive(forward, "A forward"),
        _positive(strike, "A strike"),
        _positive(expiry, "An expiry"),
    )
    alpha, beta, rho, nu = parameters.alpha, parameters.beta, parameters.rho, parameters.nu
    one = 1.0 - beta
    product = float((f * k) ** (one / 2.0))
    logged = math.log(f / k)
    denominator = product * (1.0 + one * one / 24.0 * logged * logged + one**4 / 1920.0 * logged**4)
    z = nu / alpha * product * logged
    if abs(z) < _SMALL_Z:
        ratio = 1.0 - rho * z / 2.0
    else:
        chi = math.log((math.sqrt(1.0 - 2.0 * rho * z + z * z) + z - rho) / (1.0 - rho))
        ratio = z / chi
    correction = (
        1.0
        + (
            one * one / 24.0 * alpha * alpha / (product * product)
            + rho * beta * nu * alpha / (4.0 * product)
            + (2.0 - 3.0 * rho * rho) / 24.0 * nu * nu
        )
        * t
    )
    return alpha / denominator * ratio * correction


_SABR_NAMES: Final = ("alpha", "rho", "nu")


def fit_sabr(
    smile: SabrSmile,
    *,
    beta: float,
    start: tuple[float, float, float],
    bounds: SabrBounds,
    step: float,
    tolerance: float,
    max_iterations: int,
    memory: int,
) -> ModelFit:
    """SABR's ``alpha``, ``rho`` and ``nu`` fitted to ``smile`` at a stated ``beta``.

    Args:
        smile: The expiry's quotes, at least three.
        beta: The backbone's exponent, stated: it is chosen, not fitted.
        start: ``(alpha, rho, nu)`` to start from. Required.
        bounds: The box they are sought in. Required.
        step: The central-difference gradient's relative step. Required.
        tolerance: The projected gradient's largest component accepted.
        max_iterations: The iterations allowed.
        memory: L-BFGS-B's history.

    Raises:
        OptionInputError: If the smile has fewer than three quotes, beta is not
            in ``[0, 1]``, the start is outside the bounds, or an argument is
            malformed.
    """

    if not isinstance(smile, SabrSmile):
        raise OptionInputError(f"smile is a SabrSmile, got {smile!r}.")
    if len(smile.quotes) < 3:
        raise OptionInputError(
            f"SABR fits three parameters, and the smile states {len(smile.quotes)} quotes."
        )
    beta = _finite(beta, "SABR's beta")
    if not 0.0 <= beta <= 1.0:
        raise OptionInputError(f"SABR's beta is in [0, 1], got {beta!r}.")
    if not isinstance(bounds, SabrBounds) or not isinstance(start, tuple) or len(start) != 3:
        raise OptionInputError("fit_sabr takes an (alpha, rho, nu) start and SabrBounds.")
    box = (bounds.alpha, bounds.rho, bounds.nu)
    for name, value, (low, high) in zip(_SABR_NAMES, start, box, strict=True):
        if not low <= _finite(value, f"SABR's start {name}") <= high:
            raise OptionInputError(
                f"SABR's start has {name}={value!r}, outside its bound [{low!r}, {high!r}]."
            )
    quotes = smile.quotes

    def objective(x: Sequence[float]) -> float:
        parameters = SabrParameters(x[0], beta, x[1], x[2])
        return math.fsum(
            q.weight
            * (sabr_volatility(parameters, smile.forward, q.strike, smile.expiry) - q.implied_vol)
            ** 2
            for q in quotes
        )

    def gradient(x: Sequence[float]) -> Sequence[float]:
        return numerical_gradient(objective, x, step=step)

    settings: dict[str, str | int | float | bool] = {
        "model": "sabr-hagan-lognormal",
        "objective": "weighted squared error in implied volatility",
        "beta": beta,
        "forward": smile.forward,
        "expiry": smile.expiry,
        "gradient_step": step,
        "memory": memory,
    }
    for name, value, (low, high) in zip(_SABR_NAMES, start, box, strict=True):
        settings[f"start.{name}"] = float(value)
        settings[f"bound.{name}.low"] = low
        settings[f"bound.{name}.high"] = high
    try:
        found = l_bfgs_b(
            objective,
            gradient,
            tuple(float(v) for v in start),
            bounds=box,
            memory=memory,
            tolerance=tolerance,
            max_iterations=max_iterations,
        )
    except ConvergenceError as exc:
        return ModelFit(FitStatus.NOT_CONVERGED, None, (), str(exc))
    except (AlphaLabValidationError, OptionInputError) as exc:
        raise OptionInputError(str(exc)) from exc
    fitted = SabrParameters(found.x[0], beta, found.x[1], found.x[2])
    estimate = Estimate(
        SABR_METHOD,
        smile.data_id,
        {"alpha": fitted.alpha, "rho": fitted.rho, "nu": fitted.nu},
        {},
        settings,
        NumericalClass.HOST_LIBM,
        found.convergence,
    )
    errors = tuple(
        sabr_volatility(fitted, smile.forward, q.strike, smile.expiry) - q.implied_vol
        for q in quotes
    )
    return ModelFit(FitStatus.CONVERGED, estimate, errors, "")


def sabr_parameters(fit: ModelFit) -> SabrParameters:
    """The SABR parameters a converged fit states, its beta as it was stated.

    Raises:
        OptionInputError: If the fit did not converge, or is not a SABR fit.
    """

    estimate = _converged(fit, SABR_METHOD)
    beta = estimate.settings["beta"]
    assert isinstance(beta, float)
    return SabrParameters(
        estimate.parameters["alpha"], beta, estimate.parameters["rho"], estimate.parameters["nu"]
    )
