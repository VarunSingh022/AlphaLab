"""A seeded Monte Carlo pricer for any payoff of a path (v4.3, ADR-0066 section 3; ADR-0112).

The dynamics are each stated, with nothing defaulted:

* :class:`GbmDynamics`: geometric Brownian motion at a constant volatility,
  stepped exactly in the logarithm of the price.
* :class:`LocalVolDynamics`: Euler steps in the logarithm of the price, the
  volatility read from a checked surface
  (:func:`~alphalab.options.models.arbitrage.local_volatility`) at each step's
  log-moneyness against the forward and at the step's midpoint in time, where
  a maturity is always positive.
* :class:`HestonDynamics`: full-truncation Euler (Lord, Koekkoek and van Dijk,
  2010) in the logarithm of the price and in the variance, with two
  correlated normals a step. The negative part of the variance is truncated
  wherever it is read, and the variance itself is carried untruncated.

A payoff is European, a barrier option, or anything that says what a path pays
(:class:`PathPayoff`, v4.5): an average (:class:`AveragePayoff`), a digital
(:class:`DigitalPayoff`), a lookback (:class:`LookbackPayoff`), or one of the
caller's own. Each is monitored at each step's end, discretely and as stated. A
barrier pays no rebate.

Determinism
-----------
The seed is required (ADR-0029). Each uniform is Python's Mersenne Twister,
``random.Random(seed).random()``, exact on every host. Each normal is the AS241
quantile of a uniform, and every exponential and logarithm is the fixed-order
one (:mod:`alphalab.options.models._fixed`). So a price and its standard error
are numerical class 2: the same bits on every IEEE-754 host for one seed. A
uniform of exactly zero, which has no quantile, is drawn again.

The result
----------
:class:`MonteCarloPrice`: the discounted mean payoff, its standard error, and
the paths, steps and seed it came from. Its ``price_id`` is SHA-256 over the
problem: the payoff, the dynamics, the spot, the maturity, the paths, the
steps, the seed and the method.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final, Protocol, runtime_checkable

from alphalab.options.enums import OptionType
from alphalab.options.exceptions import OptionInputError
from alphalab.options.models._fixed import fixed_exp, fixed_log, fixed_normal_quantile
from alphalab.options.models.arbitrage import CheckedSurface, local_volatility

__all__ = [
    "MONTE_CARLO_METHOD",
    "AverageOf",
    "AveragePayoff",
    "BarrierKind",
    "BarrierPayoff",
    "DigitalPayoff",
    "EuropeanPayoff",
    "GbmDynamics",
    "HestonDynamics",
    "HestonScheme",
    "LocalVolDynamics",
    "LookbackPayoff",
    "MonteCarloPrice",
    "PathPayoff",
    "monte_carlo_price",
]

#: The method a price names; a change to the pricer is a new version.
MONTE_CARLO_METHOD: Final = "alphalab.options.models.monte_carlo/fixed-order.v1"


def _finite(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise OptionInputError(f"{what} is {value!r}; it must be a finite number.")
    return float(value)


def _positive(value: object, what: str) -> float:
    number = _finite(value, what)
    if number <= 0.0:
        raise OptionInputError(f"{what} is {number!r}; it must be positive.")
    return number


def _count(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise OptionInputError(f"{what} is {value!r}; a positive integer.")
    return value


@dataclass(frozen=True, slots=True)
class EuropeanPayoff:
    """A European call or put on the asset's price at maturity."""

    option_type: OptionType
    strike: float

    def __post_init__(self) -> None:
        if not isinstance(self.option_type, OptionType):
            raise OptionInputError(f"option_type is an OptionType, got {self.option_type!r}.")
        object.__setattr__(self, "strike", _positive(self.strike, "A strike"))


class BarrierKind(Enum):
    """Which way a barrier is crossed, and what crossing it does."""

    UP_AND_OUT = "up_and_out"
    UP_AND_IN = "up_and_in"
    DOWN_AND_OUT = "down_and_out"
    DOWN_AND_IN = "down_and_in"

    @property
    def up(self) -> bool:
        return self in (BarrierKind.UP_AND_OUT, BarrierKind.UP_AND_IN)

    @property
    def knocks_in(self) -> bool:
        return self in (BarrierKind.UP_AND_IN, BarrierKind.DOWN_AND_IN)


@dataclass(frozen=True, slots=True)
class BarrierPayoff:
    """A barrier option: a European payoff alive only if the barrier is, or is not, crossed.

    Monitored at each step's end: an up barrier is crossed by a price at or
    above it, a down barrier by one at or below it. No rebate is paid.
    """

    option_type: OptionType
    strike: float
    barrier: float
    kind: BarrierKind

    def __post_init__(self) -> None:
        if not isinstance(self.option_type, OptionType):
            raise OptionInputError(f"option_type is an OptionType, got {self.option_type!r}.")
        if not isinstance(self.kind, BarrierKind):
            raise OptionInputError(f"kind is a BarrierKind, got {self.kind!r}.")
        object.__setattr__(self, "strike", _positive(self.strike, "A strike"))
        object.__setattr__(self, "barrier", _positive(self.barrier, "A barrier"))


@runtime_checkable
class PathPayoff(Protocol):
    """What a path pays at maturity, and how it is told from any other payoff (v4.5, ADR-0112)."""

    def pays(self, path: Sequence[float]) -> float:
        """The payment at maturity, undiscounted, on one path.

        ``path`` is the price at the start and at each step's end, the last at maturity.
        """
        ...

    def canonical(self) -> str:
        """The payoff and every term of it, on one line of a price's identity."""
        ...


class AverageOf(Enum):
    """Which mean of the prices an average is."""

    ARITHMETIC = "arithmetic"
    #: The exponential of the mean logarithm, which has a closed form under GBM.
    GEOMETRIC = "geometric"


def _paid(option_type: OptionType, price: float, strike: float) -> float:
    return max(price - strike if option_type is OptionType.CALL else strike - price, 0.0)


def _described(kind: str, **terms: object) -> str:
    return json.dumps({"kind": kind, **terms}, sort_keys=True)


def _require_type(option_type: object) -> None:
    if not isinstance(option_type, OptionType):
        raise OptionInputError(f"option_type is an OptionType, got {option_type!r}.")


@dataclass(frozen=True, slots=True)
class AveragePayoff:
    """A call or put on the mean price at the steps' ends: an Asian option.

    Attributes:
        option_type: Call or put.
        strike: What the average is held against, or ``None``: the price at maturity is held
            against the average, a call paying its excess.
        of: Which mean.
        first: The first step whose end is averaged, from one. An average over a contract's last
            month starts where that month does.
    """

    option_type: OptionType
    strike: float | None
    of: AverageOf
    first: int = 1

    def __post_init__(self) -> None:
        _require_type(self.option_type)
        if self.strike is not None:
            object.__setattr__(self, "strike", _positive(self.strike, "A strike"))
        if not isinstance(self.of, AverageOf):
            raise OptionInputError(f"of is an AverageOf, got {self.of!r}.")
        _count(self.first, "first")

    def pays(self, path: Sequence[float]) -> float:
        """See :meth:`PathPayoff.pays`."""

        held = path[self.first :]
        if not held:
            raise OptionInputError(
                f"An average from step {self.first} on has none of the {len(path) - 1} taken."
            )
        mean = (
            math.fsum(held) / len(held)
            if self.of is AverageOf.ARITHMETIC
            else fixed_exp(math.fsum(map(fixed_log, held)) / len(held))
        )
        if self.strike is None:
            return _paid(self.option_type, path[-1], mean)
        return _paid(self.option_type, mean, self.strike)

    def canonical(self) -> str:
        """See :meth:`PathPayoff.canonical`."""

        return _described(
            "average",
            option_type=self.option_type.name,
            strike=None if self.strike is None else repr(self.strike),
            of=self.of.value,
            first=self.first,
        )


@dataclass(frozen=True, slots=True)
class DigitalPayoff:
    """A stated amount if the price at maturity is past the strike, and nothing if not.

    Attributes:
        option_type: A call pays above the strike and a put below it; neither at it.
        strike: The price it is held against.
        amount: What it pays.
    """

    option_type: OptionType
    strike: float
    amount: float

    def __post_init__(self) -> None:
        _require_type(self.option_type)
        object.__setattr__(self, "strike", _positive(self.strike, "A strike"))
        object.__setattr__(self, "amount", _positive(self.amount, "A digital's amount"))

    def pays(self, path: Sequence[float]) -> float:
        """See :meth:`PathPayoff.pays`."""

        return self.amount if _paid(self.option_type, path[-1], self.strike) > 0.0 else 0.0

    def canonical(self) -> str:
        """See :meth:`PathPayoff.canonical`."""

        return _described(
            "digital",
            option_type=self.option_type.name,
            strike=repr(self.strike),
            amount=repr(self.amount),
        )


@dataclass(frozen=True, slots=True)
class LookbackPayoff:
    """A call or put on the best price of the path, the start's included.

    Attributes:
        option_type: Call or put.
        strike: What the best price is held against -- the highest for a call, the lowest for a
            put -- or ``None``: the price at maturity is held against the best there was, the
            lowest for a call and the highest for a put.
    """

    option_type: OptionType
    strike: float | None

    def __post_init__(self) -> None:
        _require_type(self.option_type)
        if self.strike is not None:
            object.__setattr__(self, "strike", _positive(self.strike, "A strike"))

    def pays(self, path: Sequence[float]) -> float:
        """See :meth:`PathPayoff.pays`."""

        call = self.option_type is OptionType.CALL
        if self.strike is None:
            return path[-1] - min(path) if call else max(path) - path[-1]
        return _paid(self.option_type, max(path) if call else min(path), self.strike)

    def canonical(self) -> str:
        """See :meth:`PathPayoff.canonical`."""

        return _described(
            "lookback",
            option_type=self.option_type.name,
            strike=None if self.strike is None else repr(self.strike),
        )


@dataclass(frozen=True, slots=True)
class GbmDynamics:
    """Geometric Brownian motion: a constant rate, dividend yield and volatility, a year."""

    rate: float
    dividend: float
    volatility: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", _finite(self.rate, "A rate"))
        object.__setattr__(self, "dividend", _finite(self.dividend, "A dividend yield"))
        object.__setattr__(self, "volatility", _positive(self.volatility, "A volatility"))


@dataclass(frozen=True, slots=True)
class LocalVolDynamics:
    """Local volatility from a checked surface, with a constant rate and dividend yield."""

    rate: float
    dividend: float
    surface: CheckedSurface

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", _finite(self.rate, "A rate"))
        object.__setattr__(self, "dividend", _finite(self.dividend, "A dividend yield"))
        if not isinstance(self.surface, CheckedSurface):
            raise OptionInputError(
                "Local-volatility dynamics read a CheckedSurface, and only that."
            )


class HestonScheme(Enum):
    """How Heston's variance is stepped: stated, since the bias depends on it."""

    #: Lord, Koekkoek and van Dijk (2010): the variance's negative part is
    #: truncated wherever it is read, and the variance carried untruncated.
    FULL_TRUNCATION_EULER = "full_truncation_euler"


@dataclass(frozen=True, slots=True)
class HestonDynamics:
    """Heston's stochastic variance: its mean reversion, level, volatility, correlation and start.

    Raises:
        OptionInputError: If ``kappa``, ``theta``, ``xi`` or ``v0`` is not
            positive, ``|rho|`` is not below one, or the scheme is not one.
    """

    rate: float
    dividend: float
    kappa: float
    theta: float
    xi: float
    rho: float
    v0: float
    scheme: HestonScheme

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", _finite(self.rate, "A rate"))
        object.__setattr__(self, "dividend", _finite(self.dividend, "A dividend yield"))
        for name in ("kappa", "theta", "xi", "v0"):
            object.__setattr__(self, name, _positive(getattr(self, name), f"Heston's {name}"))
        rho = _finite(self.rho, "Heston's rho")
        if not -1.0 < rho < 1.0:
            raise OptionInputError(f"Heston's rho is in (-1, 1), got {rho!r}.")
        object.__setattr__(self, "rho", rho)
        if not isinstance(self.scheme, HestonScheme):
            raise OptionInputError(f"scheme is a HestonScheme, got {self.scheme!r}.")


@dataclass(frozen=True, slots=True)
class MonteCarloPrice:
    """A Monte Carlo price, its standard error, and the problem it answers.

    Attributes:
        value: The discounted mean payoff.
        standard_error: The sample standard deviation of the discounted
            payoffs over the root of the paths.
        paths: How many paths were drawn.
        steps: How many steps each took.
        seed: The seed they were drawn from.
        canonical_key: The problem, as the module docstring states it.
    """

    value: float
    standard_error: float
    paths: int
    steps: int
    seed: int
    canonical_key: str

    @property
    def price_id(self) -> str:
        """SHA-256 over :attr:`canonical_key`."""

        return hashlib.sha256(self.canonical_key.encode("utf-8")).hexdigest()


class _Normals:
    """Standard normals from a seeded Mersenne Twister, by the fixed-order quantile."""

    __slots__ = ("_uniform",)

    def __init__(self, seed: int) -> None:
        self._uniform = random.Random(seed).random

    def draw(self) -> float:
        u = self._uniform()
        while u == 0.0:
            u = self._uniform()
        return fixed_normal_quantile(u)


def _payoff_value(payoff: EuropeanPayoff | BarrierPayoff, price: float) -> float:
    if payoff.option_type is OptionType.CALL:
        return price - payoff.strike if price > payoff.strike else 0.0
    return payoff.strike - price if price < payoff.strike else 0.0


def _crossed(payoff: BarrierPayoff, price: float) -> bool:
    return price >= payoff.barrier if payoff.kind.up else price <= payoff.barrier


def _key(
    payoff: EuropeanPayoff | BarrierPayoff | PathPayoff,
    dynamics: GbmDynamics | LocalVolDynamics | HestonDynamics,
    spot: float,
    maturity: float,
    steps: int,
    paths: int,
    seed: int,
) -> str:
    if isinstance(dynamics, LocalVolDynamics):
        described: dict[str, object] = {
            "kind": "local_vol",
            "rate": repr(dynamics.rate),
            "dividend": repr(dynamics.dividend),
            "slices": [
                [repr(s.expiry), s.source, [repr(v) for v in s.parameters.as_tuple()]]
                for s in dynamics.surface.slices
            ],
            "grid": [repr(k) for k in dynamics.surface.grid],
        }
    elif isinstance(dynamics, HestonDynamics):
        described = {
            "kind": "heston",
            "scheme": dynamics.scheme.value,
            **{
                name: repr(getattr(dynamics, name))
                for name in ("rate", "dividend", "kappa", "theta", "xi", "rho", "v0")
            },
        }
    else:
        described = {
            "kind": "gbm",
            **{name: repr(getattr(dynamics, name)) for name in ("rate", "dividend", "volatility")},
        }
    if isinstance(payoff, EuropeanPayoff | BarrierPayoff):
        stated: dict[str, object] = {
            "option_type": payoff.option_type.name,
            "strike": repr(payoff.strike),
        }
        if isinstance(payoff, BarrierPayoff):
            stated.update(barrier=repr(payoff.barrier), kind=payoff.kind.value)
        named = json.dumps(stated, sort_keys=True)
    else:
        named = payoff.canonical()
        if not isinstance(named, str) or not named or "\n" in named:
            raise OptionInputError(f"A payoff names itself on one line of text, got {named!r}.")
    return "\n".join(
        [
            MONTE_CARLO_METHOD,
            f"payoff={named}",
            f"dynamics={json.dumps(described, sort_keys=True)}",
            f"spot={spot!r}",
            f"maturity={maturity!r}",
            f"steps={steps}",
            f"paths={paths}",
            f"seed={seed}",
        ]
    )


type _Dynamics = GbmDynamics | LocalVolDynamics | HestonDynamics


def _log_path(
    dynamics: _Dynamics, log_spot: float, dt: float, steps: int, normals: _Normals
) -> list[float]:
    """The logarithm of the price at the start and at each step's end, on one path."""

    root_dt = math.sqrt(dt)
    drift = dynamics.rate - dynamics.dividend
    draw = normals.draw
    x = log_spot
    path = [x]
    if isinstance(dynamics, GbmDynamics):
        sigma = dynamics.volatility
        step_drift = (drift - 0.5 * sigma * sigma) * dt
        step_scale = sigma * root_dt
        for _ in range(steps):
            x += step_drift + step_scale * draw()
            path.append(x)
    elif isinstance(dynamics, LocalVolDynamics):
        for step in range(steps):
            t = step * dt
            k = x - (log_spot + drift * t)
            sigma = local_volatility(dynamics.surface, k, t + 0.5 * dt)
            x += (drift - 0.5 * sigma * sigma) * dt + sigma * root_dt * draw()
            path.append(x)
    else:
        v = dynamics.v0
        mix = math.sqrt(1.0 - dynamics.rho * dynamics.rho)
        for _ in range(steps):
            first, second = draw(), draw()
            held = v if v > 0.0 else 0.0
            root = math.sqrt(held * dt)
            x += (drift - 0.5 * held) * dt + root * first
            v += dynamics.kappa * (dynamics.theta - held) * dt + dynamics.xi * root * (
                dynamics.rho * first + mix * second
            )
            path.append(x)
    return path


def _pays(
    payoff: EuropeanPayoff | BarrierPayoff | PathPayoff, spot: float, logs: list[float]
) -> float:
    """What one path pays at maturity."""

    if isinstance(payoff, EuropeanPayoff):
        return _payoff_value(payoff, fixed_exp(logs[-1]))
    if isinstance(payoff, BarrierPayoff):
        crossed = any(_crossed(payoff, fixed_exp(x)) for x in logs[1:])
        if crossed is not payoff.kind.knocks_in:
            return 0.0
        return _payoff_value(payoff, fixed_exp(logs[-1]))
    return _finite(payoff.pays((spot, *map(fixed_exp, logs[1:]))), "What a path pays")


def monte_carlo_price(
    payoff: EuropeanPayoff | BarrierPayoff | PathPayoff,
    dynamics: GbmDynamics | LocalVolDynamics | HestonDynamics,
    *,
    spot: float,
    maturity: float,
    steps: int,
    paths: int,
    seed: int,
) -> MonteCarloPrice:
    """The payoff's value under the dynamics, by ``paths`` paths of ``steps`` steps from ``seed``.

    Raises:
        OptionInputError: If an argument is malformed, the dynamics or payoff
            is not one, what a path pays is not a finite number, or a
            local-volatility path reads beyond its surface.
    """

    if not isinstance(payoff, EuropeanPayoff | BarrierPayoff | PathPayoff):
        raise OptionInputError(
            f"payoff is a EuropeanPayoff, a BarrierPayoff or a PathPayoff, got {payoff!r}."
        )
    if not isinstance(dynamics, GbmDynamics | LocalVolDynamics | HestonDynamics):
        raise OptionInputError(f"dynamics are GBM, local volatility or Heston, got {dynamics!r}.")
    s0 = _positive(spot, "The spot")
    horizon = _positive(maturity, "The maturity")
    steps = _count(steps, "steps")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise OptionInputError(f"A Monte Carlo price's seed is required, an integer, got {seed!r}.")
    paths = _count(paths, "paths")
    if paths < 2:
        raise OptionInputError("A standard error needs at least two paths.")
    if isinstance(dynamics, LocalVolDynamics) and horizon > dynamics.surface.slices[-1].expiry:
        raise OptionInputError(
            f"A maturity of {horizon!r} years is beyond the surface's last expiry; its local "
            "volatility is not read there."
        )
    dt = horizon / steps
    log_spot = fixed_log(s0)
    normals = _Normals(seed)
    discount = fixed_exp(-dynamics.rate * horizon)
    values = [
        discount * _pays(payoff, s0, _log_path(dynamics, log_spot, dt, steps, normals))
        for _ in range(paths)
    ]
    mean = math.fsum(values) / paths
    variance = math.fsum((value - mean) * (value - mean) for value in values) / (paths - 1)
    return MonteCarloPrice(
        mean,
        math.sqrt(variance / paths),
        paths,
        steps,
        seed,
        _key(payoff, dynamics, s0, horizon, steps, paths, seed),
    )
