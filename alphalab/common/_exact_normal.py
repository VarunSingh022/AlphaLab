"""The standard normal CDF, survival function and quantile, correctly rounded (v4.4, FUT-051).

ADR-0058 keeps a value that enters an identity on class 1 or 2 paths: exact
arithmetic, or IEEE 754 operations that are correctly rounded and so the same
bits on every host. The normal CDF in :mod:`alphalab.common.statistics` goes
through the host's ``erfc``, and the quantile through
:class:`statistics.NormalDist`'s polynomial in ``log`` and ``sqrt``: class 3.
These are their class-2 forms. Each result is the binary64 number nearest the
exact mathematical value -- *correctly rounded* -- which a host's libm is not
required to give, so every host returns the same bits.

How
---
Each value is computed in :mod:`decimal`, whose arithmetic, ``exp`` and
``sqrt`` are the same software on every host and correctly rounded to the
context's precision, and converted to a float once (``float`` of a ``Decimal``
is correctly rounded). With ``φ`` the density, ``z >= 0`` and ``Q(z) = 1 - Φ(z)``:

* below :data:`_SERIES_LIMIT`, ``Q(z) = 1/2 - φ(z) Σ z^(2n+1) / (1·3·…·(2n+1))``,
  whose terms are all positive (Abramowitz and Stegun 26.2.11);
* above it, ``Q(z) = φ(z) / (z + 1/(z + 2/(z + 3/(z + …))))``, Laplace's
  continued fraction for Mills' ratio (A&S 26.2.14), evaluated by the modified
  Lentz method;

and ``Φ(x)`` is ``Q(-x)`` below zero and ``1 - Q(x)`` above, so the lower tail
keeps its relative precision down to the smallest subnormal.

Correct rounding (Ziv's strategy)
---------------------------------
At a working precision of ``w`` significant digits, each step's truncation is
held below ``10**-(w + 2)`` of its result and the subtraction under the series
is given :data:`_GUARD` more digits than it can cancel, so the value carries a
relative error below ``10**-(w - _MARGIN)``. If both ends of that interval
round to the same float, it is the correctly rounded value; otherwise the
precision doubles, up to :data:`_MAX_DIGITS`, which no input has reached (a
value within ``10**-600`` of a rounding boundary). The quantile is Newton's
method on the same functions, its root bounded by the residual over the
density, and rounded the same way.

Every function here is pure: no state, no default, no host function.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal, localcontext
from functools import cache
from statistics import NormalDist
from typing import Final

from alphalab.common.exceptions import AlphaLabValidationError, ConvergenceError

__all__ = [
    "correctly_rounded_normal_cdf",
    "correctly_rounded_normal_quantile",
    "correctly_rounded_normal_sf",
]

#: The working precision tried first, in significant decimal digits.
_START_DIGITS: Final = 40

#: The working precision beyond which a value is refused rather than rounded.
_MAX_DIGITS: Final = 640

#: Digits of the working precision held back for the truncation and rounding
#: errors of each step: the stated relative error of a value is
#: ``10**-(w - _MARGIN)``.
_MARGIN: Final = 8

#: Extra digits the series is computed with beyond those its subtraction cancels.
_GUARD: Final = 6

#: Where the series gives way to the continued fraction: ``Q(4)`` is about
#: ``3.2e-5``, so the series' subtraction cancels at most five digits.
_SERIES_LIMIT: Final = Decimal(4)

#: Beyond this ``|x|`` the lower tail is below ``1e-349``, which rounds to zero
#: (the smallest subnormal is ``4.9e-324``), and the upper tail's complement
#: rounds to one.
_ZERO_BEYOND: Final = 40.0

#: Newton steps a quantile may take at one precision.
_NEWTON_LIMIT: Final = 200

_HALF: Final = Decimal(1) / Decimal(2)


@cache
def _pi(digits: int) -> Decimal:
    """π to ``digits`` significant digits, by Machin's formula."""

    with localcontext(Context(prec=digits + 10)) as context:
        tiny = Decimal(10) ** -(digits + 8)

        def arctan_inverse(k: int) -> Decimal:
            # arctan(1/k) = Σ (-1)^n / ((2n + 1) k^(2n + 1))
            power = Decimal(1) / k
            square = Decimal(k * k)
            total = power
            n = 0
            while True:
                n += 1
                power /= square
                term = power / (2 * n + 1)
                if term < tiny:
                    break
                total = total - term if n % 2 else total + term
            return total

        pi = 16 * arctan_inverse(5) - 4 * arctan_inverse(239)
        return context.plus(pi)


@cache
def _sqrt_two_pi(digits: int) -> Decimal:
    with localcontext(Context(prec=digits + 10)) as context:
        return context.sqrt(2 * _pi(digits))


def _density(z: Decimal, digits: int) -> Decimal:
    """``φ(z) = exp(-z²/2) / sqrt(2π)`` at the current context's precision."""

    return (-(z * z) / 2).exp() / _sqrt_two_pi(digits)


def _upper_tail(z: Decimal, digits: int) -> Decimal:
    """``Q(z)`` for ``z >= 0``, to a relative error below ``10**-(digits - _MARGIN)``."""

    if z < _SERIES_LIMIT:
        # The subtraction cancels at most log10(1/2 / Q(4)) < 5 digits.
        with localcontext(Context(prec=digits + _GUARD + 5, Emin=-999999, Emax=999999)):
            tiny = Decimal(10) ** -(digits + _GUARD + 7)
            square = z * z
            term = z
            total = z
            n = 0
            while term > tiny * total:
                n += 1
                term = term * square / (2 * n + 1)
                total += term
            value = _HALF - _density(z, digits + _GUARD + 5) * total
        return +value
    with localcontext(Context(prec=digits + _GUARD, Emin=-999999, Emax=999999)):
        tiny = Decimal(10) ** -(digits + _GUARD + 2)
        floor = Decimal(10) ** -(digits * 4)
        # Lentz on g = z + 1/(z + 2/(z + 3/(z + ...))); Q = φ / g.
        g = z
        c = z
        d = Decimal(0)
        k = 0
        while True:
            k += 1
            d = z + k * d
            if d == 0:
                d = floor
            d = 1 / d
            c = z + k / c
            if c == 0:
                c = floor
            delta = c * d
            g *= delta
            if abs(delta - 1) < tiny:
                break
            if k > 1_000_000:
                raise ConvergenceError(
                    "the normal tail's continued fraction", float(tiny), 1_000_000, float(delta)
                )
        value = _density(z, digits + _GUARD) / g
    return +value


def _rounded(value: Decimal, digits: int) -> float | None:
    """The float nearest ``value`` if every value within its error bound rounds to it."""

    bound = abs(value) * Decimal(10) ** -(digits - _MARGIN)
    with localcontext(Context(prec=digits + 10, Emin=-999999, Emax=999999)):
        low, high = float(value - bound), float(value + bound)
    return low if low == high else None


def _finite_or_nan_refused(x: float, what: str) -> float:
    if isinstance(x, bool) or not isinstance(x, int | float):
        raise AlphaLabValidationError(f"{what} takes a real number, got {x!r}.")
    x = float(x)
    if math.isnan(x):
        raise AlphaLabValidationError(f"{what} of nan is undefined.")
    return x


def _cdf(x: float) -> float:
    if x == 0.0:
        return 0.5
    if x <= -_ZERO_BEYOND:
        return 0.0
    if x >= _ZERO_BEYOND:
        return 1.0
    z = Decimal(abs(x))
    digits = _START_DIGITS
    while digits <= _MAX_DIGITS:
        tail = _upper_tail(z, digits)
        if x < 0.0:
            value = tail
        else:
            with localcontext(Context(prec=digits + _GUARD)):
                value = 1 - tail
        rounded = _rounded(value, digits)
        if rounded is not None:
            return rounded
        digits *= 2
    raise ConvergenceError(  # pragma: no cover - no binary64 input reaches it
        "the correctly rounded normal CDF", 10.0**-_MAX_DIGITS, _MAX_DIGITS, x
    )


def correctly_rounded_normal_cdf(x: float) -> float:
    """``Φ(x)``, the binary64 number nearest the standard normal CDF at ``x`` (class 2).

    The same bits on every host and every CPython (ADR-0058 section 3), so it
    may enter an identity. Agrees with
    :func:`~alphalab.common.statistics.normal_cdf` to within the latter's error;
    differs from it where the host's ``erfc`` is not correctly rounded.

    Raises:
        AlphaLabValidationError: If ``x`` is not a real number, or is ``nan``.
    """

    return _cdf(_finite_or_nan_refused(x, "The normal CDF"))


def correctly_rounded_normal_sf(x: float) -> float:
    """``1 - Φ(x)``, computed directly and correctly rounded (class 2).

    Raises:
        AlphaLabValidationError: If ``x`` is not a real number, or is ``nan``.
    """

    return _cdf(-_finite_or_nan_refused(x, "The normal survival function"))


def correctly_rounded_normal_quantile(probability: float) -> float:
    """``Φ⁻¹(p)``, the binary64 number nearest the standard normal quantile (class 2).

    For ``p`` strictly inside ``(0, 1)``. Above one half the quantile is the
    upper tail's, solved at ``1 - p`` computed exactly, so no digit of a
    probability near one is lost.

    Raises:
        AlphaLabValidationError: If ``probability`` is not a real number
            strictly inside ``(0, 1)``, where the quantile is infinite.
    """

    if (
        isinstance(probability, bool)
        or not isinstance(probability, int | float)
        or not 0.0 < probability < 1.0
    ):
        raise AlphaLabValidationError(
            f"A normal quantile is defined strictly inside (0, 1); got {probability!r}."
        )
    p = float(probability)
    if p == 0.5:
        return 0.0
    exact = Decimal(p)
    # The tail probability Q(z) = q the quantile's magnitude z solves, exactly:
    # a float above one half has at most 53 significant bits, all after the point
    # within 54 places, so 1 - p is exact at 60 digits.
    with localcontext(Context(prec=60)):
        q = exact if p < 0.5 else 1 - exact
    sign = -1.0 if p < 0.5 else 1.0
    # A starting point only: Newton's root does not depend on it.
    start = abs(NormalDist().inv_cdf(min(float(q), 0.5)))
    digits = _START_DIGITS
    z = Decimal(start)
    while digits <= _MAX_DIGITS:
        with localcontext(Context(prec=digits + _GUARD, Emin=-999999, Emax=999999)):
            step_floor = Decimal(10) ** -(digits + 2)
            # What Q's own error leaves of the root: no step can resolve less.
            noise = q * Decimal(10) ** -(digits - _MARGIN)
            for _ in range(_NEWTON_LIMIT):
                density = _density(z, digits + _GUARD)
                step = (_upper_tail(z, digits) - q) / density
                z += step
                if abs(step) <= step_floor * z + noise / density:
                    break
            else:
                raise ConvergenceError(
                    "the correctly rounded normal quantile", float(step_floor), _NEWTON_LIMIT, p
                )
            density = _density(z, digits + _GUARD)
            residual = abs(_upper_tail(z, digits) - q)
            # The root lies within the residual, and Q's own error, over the density.
            bound = (residual + q * Decimal(10) ** -(digits - _MARGIN)) / density
            bound += z * Decimal(10) ** -(digits - _MARGIN)
            low, high = float(z - bound), float(z + bound)
        if low == high:
            return sign * low
        digits *= 2
    raise ConvergenceError(  # pragma: no cover - no binary64 input reaches it
        "the correctly rounded normal quantile", 10.0**-_MAX_DIGITS, _MAX_DIGITS, p
    )
