"""A contract on realized variance: what has been realized, and what the smile says of the rest
(v4.5, ADR-0114).

A variance swap pays the variance its underlying turns out to have had, less a strike agreed at the
start. Three figures are all there is to it:

**What has been realized**, under the contract's own words
(:class:`VarianceConvention`). The market's confirmation takes the squared logarithm of each day's
price over the last, does not subtract a mean, and divides by how many days were expected when the
contract was struck::

    realized = periods_per_year / expected * sum(ln(P_i / P_(i - 1)) ** 2)

**What the rest is worth**, which needs no model of volatility. A strip of options at every strike,
each weighted by one over its strike squared, pays the logarithm of where the price ends, and hedged
as it goes that is the variance it had on the way (Demeterfi, Derman, Kamal and Zou, 1999)::

    total = 2 * integral over k of exp(-k) * out-of-the-money value of a unit forward at k

``k`` the logarithm of the strike over the forward. :func:`fair_variance` reads a smile for it, and
:func:`strip_variance` the strikes a venue lists. Both take the price to move without jumping.

**The two together** are what the contract is worth on any day (:func:`variance_swap_value`).

A contract on some other function of what is realized is worth more or less than that function of
what is expected, by how uncertain the rest is. A single name's variance swap pays no more than a
cap (:func:`capped_variance_value`), and a volatility swap pays the square root
(:func:`volatility_swap_value`). Both take the variance still to come as lognormal about what is
implied, and ``uncertainty``, the deviation of its logarithm, is the researcher's to state: no
smile of the underlying says it (Friz and Gatheral, 2005).

In a run
--------
It is a forward: on a reference that is the realized variance, an ``INDEX`` record, at a delivery
price that is the strike (:class:`~alphalab.instrument.terms.ForwardContractTerms`). It is marked at
:func:`variance_swap_value` each day and delivered at :func:`realized_variance`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Protocol, runtime_checkable

from alphalab.options.exceptions import OptionInputError
from alphalab.options.pricing import _norm_cdf

__all__ = [
    "FairVariance",
    "TotalVarianceSmile",
    "VarianceConvention",
    "capped_variance_value",
    "fair_variance",
    "realized_variance",
    "strip_variance",
    "variance_swap_value",
    "volatility_swap_value",
]


def _number(value: object, what: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise OptionInputError(f"{what} is a finite number, got {value!r}.")
    if positive and value <= 0:
        raise OptionInputError(f"{what} is above zero, got {value!r}.")
    return float(value)


def _count(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise OptionInputError(f"{what} is a positive integer, got {value!r}.")
    return value


@dataclass(frozen=True, slots=True)
class VarianceConvention:
    """How a contract counts variance.

    Attributes:
        periods_per_year: What a year's worth of its observations is taken to be: 252 for
            daily closes, whatever the calendar holds.
        expected: How many returns the contract is over, as it was agreed: the days expected
            at the start. A day the market does not open after all is still one of them.
        subtracts_mean: Whether the mean return is taken out, as a sample variance's is. A swap's
            confirmation does not.
    """

    periods_per_year: float
    expected: int
    subtracts_mean: bool = False

    def __post_init__(self) -> None:
        year = _number(self.periods_per_year, "A year's periods", positive=True)
        object.__setattr__(self, "periods_per_year", year)
        _count(self.expected, "How many returns are expected")
        if not isinstance(self.subtracts_mean, bool):
            raise OptionInputError(f"subtracts_mean is True or False, got {self.subtracts_mean!r}.")


def realized_variance(prices: Sequence[float], convention: VarianceConvention) -> float:
    """What the contract will have counted of ``prices``, a year's rate of it.

    ``prices`` are the observations so far, the first the one it starts from. Over all that are
    expected it is what the contract settles at; before then, the part of that already certain:
    one with a tenth of its returns has counted a tenth of a year's rate.

    Raises:
        OptionInputError: If a price is not above zero, there are more returns than the contract
            expects, or a mean is to be subtracted from fewer than all of them, which it is only
            known by.
    """

    if not isinstance(convention, VarianceConvention):
        raise OptionInputError(f"convention is a VarianceConvention, got {convention!r}.")
    held = [_number(price, "An observed price", positive=True) for price in prices]
    if not held:
        raise OptionInputError("Variance is counted from a first price: there is none.")
    returns = [math.log(later / earlier) for earlier, later in pairwise(held)]
    if len(returns) > convention.expected:
        raise OptionInputError(
            f"The contract is over {convention.expected} returns, and {len(returns)} are observed."
        )
    mean = 0.0
    if convention.subtracts_mean:
        if len(returns) < convention.expected:
            raise OptionInputError(
                f"The mean of {convention.expected} returns is known when there are that many, "
                f"and there are {len(returns)}."
            )
        mean = math.fsum(returns) / len(returns)
    total = math.fsum((r - mean) ** 2 for r in returns)
    return total * convention.periods_per_year / convention.expected


@runtime_checkable
class TotalVarianceSmile(Protocol):
    """A smile of one expiry: :class:`~alphalab.options.models.smile.SviParameters` is one."""

    def total_variance(self, log_moneyness: float) -> float:
        """Implied variance times years, at the logarithm of the strike over the forward."""
        ...


@dataclass(frozen=True, slots=True)
class FairVariance:
    """The variance a smile, or a strip of options, implies to an expiry.

    Attributes:
        total: The whole of it: a year's rate times the years.
        years: How long it is over.
        wings: The logarithms of the lowest and highest strikes read, over the forward. What lies
            beyond them is not in :attr:`total`, and nothing was assumed of it.
    """

    total: float
    years: float
    wings: tuple[float, float]

    @property
    def rate(self) -> float:
        """A year's: the fair strike of a swap that starts today."""

        return self.total / self.years


def _unit_option(k: float, total_variance: float) -> float:
    """The undiscounted out-of-the-money option on a forward of one, struck at ``exp(k)``."""

    deviation = math.sqrt(total_variance)
    if deviation == 0.0:
        return 0.0
    d1 = -k / deviation + 0.5 * deviation
    d2 = d1 - deviation
    if k >= 0.0:
        return _norm_cdf(d1) - math.exp(k) * _norm_cdf(d2)
    return math.exp(k) * _norm_cdf(-d2) - _norm_cdf(-d1)


def fair_variance(
    smile: TotalVarianceSmile, years: float, *, wings: tuple[float, float], steps: int
) -> FairVariance:
    """The variance to ``years`` from a smile read between ``wings``, by Simpson's rule.

    Args:
        smile: The expiry's smile.
        years: The time to it.
        wings: The logarithms of the lowest and highest strikes it is read at, either side of the
            forward. How far a smile is to be believed is the researcher's to say. Six
            deviations either side leave out less than a billionth of a flat one.
        steps: How many pieces each side is cut into, even.

    Raises:
        OptionInputError: If the wings are not either side of the forward, the steps not even, or
            the smile states a total variance below zero.
    """

    held = _number(years, "The years to an expiry", positive=True)
    if not isinstance(smile, TotalVarianceSmile):
        raise OptionInputError(f"smile states a total_variance by log-moneyness, got {smile!r}.")
    if not isinstance(wings, tuple) or len(wings) != 2:
        raise OptionInputError(f"wings are (low, high), got {wings!r}.")
    low, high = (_number(each, "A wing") for each in wings)
    if not low < 0.0 < high:
        raise OptionInputError(f"The wings are either side of the forward, got {low} and {high}.")
    if _count(steps, "steps") % 2:
        raise OptionInputError(f"Simpson's rule takes an even number of steps, got {steps}.")

    def weighed(k: float) -> float:
        variance = _number(smile.total_variance(k), "A smile's total variance")
        if variance < 0.0:
            raise OptionInputError(f"A smile's total variance is never negative, got {variance!r}.")
        return math.exp(-k) * _unit_option(k, variance)

    total = 0.0
    for edge in (low, high):
        # Each side on its own: at the forward a put becomes a call, and the curve has a corner.
        step = edge / steps
        inside = math.fsum((4.0 if n % 2 else 2.0) * weighed(step * n) for n in range(1, steps))
        total += abs(step) / 3.0 * (weighed(0.0) + inside + weighed(edge))
    return FairVariance(2.0 * total, held, (low, high))


def strip_variance(
    quotes: Sequence[tuple[float, float]], *, forward: float, years: float, discount: float
) -> FairVariance:
    """The variance to ``years`` from the options a venue lists, as its volatility index has it.

    ``quotes`` are strikes and the prices of what is out of the money there: a put below the highest
    strike no higher than the forward, a call above it, and at that strike itself the mean of the
    two. Each is weighed by half the distance between its neighbours over its strike squared, so
    strikes twice as close bring the answer four times as near.

    Args:
        quotes: ``(strike, price)``, in any order, at least three.
        forward: The underlying's forward to the expiry.
        years: The time to it.
        discount: What one unit paid at the expiry is worth now.

    Raises:
        OptionInputError: If there are fewer than three, a strike is given twice, a figure is not
            above zero, a price is below it, or no strike is at or below the forward.
    """

    ahead = _number(forward, "A forward", positive=True)
    held = _number(years, "The years to an expiry", positive=True)
    worth = _number(discount, "A discount factor", positive=True)
    strip = sorted(
        (_number(strike, "A strike", positive=True), _number(price, "An option's price"))
        for strike, price in quotes
    )
    strikes = [strike for strike, _ in strip]
    if len(strip) < 3 or len(set(strikes)) != len(strikes):
        raise OptionInputError(
            f"A strip is three strikes or more, each once, got {len(strip)} of {len(set(strikes))}."
        )
    if any(price < 0.0 for _, price in strip):
        raise OptionInputError("An option's price is never below zero.")
    below = [strike for strike in strikes if strike <= ahead]
    if not below:
        raise OptionInputError(f"No strike is at or below the forward of {ahead}: none is a put's.")
    pieces = []
    for n, (strike, price) in enumerate(strip):
        left, right = strikes[max(n - 1, 0)], strikes[min(n + 1, len(strikes) - 1)]
        span = (right - left) / (2.0 if 0 < n < len(strikes) - 1 else 1.0)
        pieces.append(span / (strike * strike) * price / worth)
    # The strike the strip turns at is seldom the forward: the last term is what that is worth.
    total = 2.0 * math.fsum(pieces) - (ahead / below[-1] - 1.0) ** 2
    if total <= 0.0:
        raise OptionInputError("These prices imply no variance: they are not a strip's.")
    return FairVariance(total, held, (math.log(strikes[0] / ahead), math.log(strikes[-1] / ahead)))


def variance_swap_value(
    *,
    strike: float,
    observed: Sequence[float],
    remaining: FairVariance | None,
    convention: VarianceConvention,
    discount: float,
) -> float:
    """What a swap that pays realized variance less ``strike`` is worth, to one unit.

    Args:
        strike: The variance agreed, a year's rate as a fraction: 0.04 is 20% squared.
        observed: The prices so far, the first the one it started from.
        remaining: What is implied of the time left, or ``None`` when every return is in.
        convention: The contract's.
        discount: What one unit paid when it settles is worth now.

    What has been counted is certain, and what is implied of the rest is counted by the same
    words: its total, a year's rate of it over the returns the contract expects.

    Raises:
        OptionInputError: As :func:`realized_variance`; or if returns are still to come and nothing
            is said of them, or none are and something is.
    """

    worth = _number(discount, "A discount factor", positive=True)
    counted, rest = _parts(observed, remaining, convention)
    return worth * (counted + rest - _number(strike, "A variance strike"))


def _parts(
    observed: Sequence[float], remaining: FairVariance | None, convention: VarianceConvention
) -> tuple[float, float]:
    """What has been counted of the contract's variance, and what is implied of the rest.

    Raises:
        OptionInputError: As :func:`variance_swap_value` says.
    """

    counted = realized_variance(observed, convention)
    left = convention.expected - (len(observed) - 1)
    if (remaining is None) is (left > 0):
        raise OptionInputError(
            f"{left} of the contract's {convention.expected} returns are to come, and "
            + ("nothing states" if remaining is None else "a FairVariance states")
            + " what is implied of them."
        )
    if remaining is None:
        return counted, 0.0
    if not isinstance(remaining, FairVariance):
        raise OptionInputError(f"remaining is a FairVariance or None, got {remaining!r}.")
    return counted, remaining.total * convention.periods_per_year / convention.expected


def _uncertainty(value: float) -> float:
    spread = _number(value, "An uncertainty of variance")
    if spread < 0.0:
        raise OptionInputError(f"An uncertainty of variance is zero at least, got {value!r}.")
    return spread


def capped_variance_value(
    *,
    strike: float,
    cap: float,
    observed: Sequence[float],
    remaining: FairVariance | None,
    convention: VarianceConvention,
    discount: float,
    uncertainty: float,
) -> float:
    """What a swap that pays realized variance, or ``cap`` if that is less, less ``strike`` is
    worth, to one unit.

    Args:
        strike: The variance agreed, a year's rate as a fraction.
        cap: The most that is paid, the same. A single name's is commonly two and a half times
            the strike as a volatility, so six and a quarter times as a variance.
        observed: The prices so far, the first the one it started from.
        remaining: What is implied of the time left, or ``None`` when every return is in.
        convention: The contract's.
        discount: What one unit paid when it settles is worth now.
        uncertainty: The deviation of the logarithm of the variance still to come. At zero it is
            as implied, and only what is counted can pass the cap.

    The rest ``V`` being lognormal of mean ``m``, and ``h`` what is left under the cap::

        E[min(V, h)] = m N(-d1) + h N(d2)
        d1 = ln(m / h) / u + u / 2,   d2 = d1 - u

    Raises:
        OptionInputError: As :func:`variance_swap_value`; or if the cap is not above zero or the
            uncertainty is below it.
    """

    worth = _number(discount, "A discount factor", positive=True)
    most = _number(cap, "A cap on variance", positive=True)
    spread = _uncertainty(uncertainty)
    counted, rest = _parts(observed, remaining, convention)
    room = most - counted
    if room <= 0.0:
        paid = most
    elif rest == 0.0 or spread == 0.0:
        paid = counted + min(rest, room)
    else:
        d1 = math.log(rest / room) / spread + 0.5 * spread
        paid = counted + rest * _norm_cdf(-d1) + room * _norm_cdf(d1 - spread)
    return worth * (paid - _number(strike, "A variance strike"))


#: The square root is averaged over this many steps of a standard normal, out to this far: the
#: integrand is smooth, and the trapezoid rule is then exact to the last digits kept.
_STEPS = 400
_REACH = 10.0


def volatility_swap_value(
    *,
    strike: float,
    observed: Sequence[float],
    remaining: FairVariance | None,
    convention: VarianceConvention,
    discount: float,
    uncertainty: float,
) -> float:
    """What a swap that pays the square root of realized variance, less ``strike``, is worth.

    As :func:`capped_variance_value`, with ``strike`` a volatility. A square root gains less above
    the mean than it loses below it, so the swap is worth less than the square root of the
    variance expected: before anything is counted, ``sqrt(m) * exp(-u ** 2 / 8)``.

    Raises:
        OptionInputError: As :func:`capped_variance_value`.
    """

    worth = _number(discount, "A discount factor", positive=True)
    spread = _uncertainty(uncertainty)
    counted, rest = _parts(observed, remaining, convention)
    if rest == 0.0 or spread == 0.0:
        expected = math.sqrt(counted + rest)
    else:
        step = 2.0 * _REACH / _STEPS
        total = []
        for n in range(_STEPS + 1):
            z = n * step - _REACH
            weight = math.exp(-0.5 * z * z) * (0.5 if n in (0, _STEPS) else 1.0)
            total.append(
                weight * math.sqrt(counted + rest * math.exp(spread * z - 0.5 * spread**2))
            )
        expected = math.fsum(total) * step / math.sqrt(2.0 * math.pi)
    return worth * (expected - _number(strike, "A volatility strike"))
