"""What a linker's final index ratio may turn out to be, by a model its caller states (ADR-0091).

A floored linker repays its indexed principal or par, whichever is more. The
floor is an option on the index: it is worth par less the ratio where prices
end below where the bond was issued. A real curve and a nominal one state what
the ratio is expected to be, and nothing about how far it may fall short.

How far is a model's answer, and a volatility is a market's or a researcher's.
AlphaLab has neither to offer, so a valuation takes an
:class:`IndexRatioModel` and assumes none:

* :class:`LognormalIndexRatio`: the ratio's logarithm is normal, as Black's
  model takes a forward price to be;
* :class:`NormalIndexRatio`: the ratio itself is normal, as Bachelier's does;
* any object of the caller's with the same two methods -- a smile read at the
  floor's strike, a distribution estimated elsewhere.

Each is asked for one number, the expectation of ``max(strike - ratio, 0)``.
Discounting it, and stating the forward it is taken about, are the valuation's
(:func:`~alphalab.rates.securities.value_linker`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from alphalab.common.statistics import normal_cdf
from alphalab.conventions.daycount import DayCount
from alphalab.rates._checks import accrual, require_basis, require_day, require_finite
from alphalab.rates.exceptions import RatesInputError

__all__ = ["IndexRatioModel", "LognormalIndexRatio", "NormalIndexRatio"]


@runtime_checkable
class IndexRatioModel(Protocol):
    """A distribution of a linker's final index ratio about its forward."""

    def put(self, forward: float, strike: float, as_of: date) -> float:
        """What ``max(strike - ratio, 0)`` is expected to be, undiscounted.

        Args:
            forward: The ratio's expectation at the payment.
            strike: The ratio below which the option pays.
            as_of: The day it is asked on.
        """
        ...

    def canonical(self) -> str:
        """The model and every input it reads, on one line of a valuation's identity."""
        ...


def _check(volatility: object, expiry: object, day_count: object, what: str) -> float:
    sigma = require_finite(volatility, f"{what}'s volatility")
    if sigma <= 0.0:
        raise RatesInputError(f"{what}'s volatility is positive, got {sigma!r}.")
    require_day(expiry, f"{what}'s expiry")
    require_basis(day_count, f"{what}'s day count", terms_free=True)
    return sigma


@dataclass(frozen=True, slots=True)
class LognormalIndexRatio:
    """A ratio whose logarithm is normal: ``K N(-d2) - F N(-d1)``, Black's put on a forward.

    Attributes:
        volatility: A year's volatility of the forward ratio's logarithm.
        expiry: The day the ratio is known: when the last print it reads is
            published. From then on the option is worth what it pays.
        day_count: The basis the time to ``expiry`` is measured under.

    Raises:
        RatesInputError: If the volatility is not positive, or the basis is
            one that needs an instrument's terms.
    """

    volatility: float
    expiry: date
    day_count: DayCount

    def __post_init__(self) -> None:
        sigma = _check(self.volatility, self.expiry, self.day_count, "A lognormal index ratio")
        object.__setattr__(self, "volatility", sigma)

    def put(self, forward: float, strike: float, as_of: date) -> float:
        """See :meth:`IndexRatioModel.put`."""

        if as_of >= self.expiry:
            return max(strike - forward, 0.0)
        deviation = self.volatility * math.sqrt(accrual(as_of, self.expiry, self.day_count))
        d1 = math.log(forward / strike) / deviation + 0.5 * deviation
        return strike * normal_cdf(deviation - d1) - forward * normal_cdf(-d1)

    def canonical(self) -> str:
        """See :meth:`IndexRatioModel.canonical`."""

        return f"lognormal|{self.volatility!r}|{self.expiry.isoformat()}|{self.day_count.name}"


@dataclass(frozen=True, slots=True)
class NormalIndexRatio:
    """A ratio that is itself normal: ``(K - F) N(d) + s n(d)``, Bachelier's put on a forward.

    Attributes:
        volatility: A year's standard deviation of the forward ratio.
        expiry: The day the ratio is known, as :class:`LognormalIndexRatio`'s.
        day_count: The basis the time to ``expiry`` is measured under.

    Raises:
        RatesInputError: As :class:`LognormalIndexRatio`.
    """

    volatility: float
    expiry: date
    day_count: DayCount

    def __post_init__(self) -> None:
        sigma = _check(self.volatility, self.expiry, self.day_count, "A normal index ratio")
        object.__setattr__(self, "volatility", sigma)

    def put(self, forward: float, strike: float, as_of: date) -> float:
        """See :meth:`IndexRatioModel.put`."""

        if as_of >= self.expiry:
            return max(strike - forward, 0.0)
        deviation = self.volatility * math.sqrt(accrual(as_of, self.expiry, self.day_count))
        d = (strike - forward) / deviation
        density = math.exp(-0.5 * d * d) / math.sqrt(2.0 * math.pi)
        return (strike - forward) * normal_cdf(d) + deviation * density

    def canonical(self) -> str:
        """See :meth:`IndexRatioModel.canonical`."""

        return f"normal|{self.volatility!r}|{self.expiry.isoformat()}|{self.day_count.name}"
