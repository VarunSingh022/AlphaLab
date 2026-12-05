"""Static arbitrage refused by name, and local volatility read from what passes (ADR-0066 s. 2, 3).

A surface of SVI slices, one per expiry, is arbitrage-free only if it states
no price a portfolio of its own options could beat for nothing. Two conditions
are checked, each on a grid of log-moneyness the caller states:

* **Butterfly**: each expiry's risk-neutral density is non-negative. For SVI
  this is Gatheral's condition (*The Volatility Surface*, 2006; Gatheral and
  Jacquier, 2014), with ``w`` the slice's total variance and its derivatives in
  ``k``::

      g(k) = (1 - k w' / (2 w))^2 - w'^2 / 4 * (1 / w + 1 / 4) + w'' / 2 >= 0

* **Calendar**: total variance does not decrease with maturity at any
  log-moneyness on the grid: ``w(k, T2) >= w(k, T1)`` for ``T1 < T2``.

:func:`checked_surface` refuses a surface that violates either
(:class:`StaticArbitrageError`), naming the condition, the expiry, and the
region of the grid where it fails. :func:`arbitrage_diagnostic` measures the
same violations and refuses nothing, for the researcher who asks to see them.

Local volatility, by Dupire's formula in total variance
-------------------------------------------------------
:func:`local_volatility` reads only a :class:`CheckedSurface`. Between two
expiries, total variance is linear in maturity at each log-moneyness, by name
(``TOTAL_VARIANCE_LINEAR``, as the surface interpolates quoted expiries);
before the first, it rises linearly from nothing at zero maturity; beyond the
last, it is refused. The local variance at ``(k, T)`` is Gatheral's form of
Dupire's::

    dw/dT / (1 - k / w * w' + 1/4 * (-1/4 - 1/w + k^2 / w^2) * w'^2 + w'' / 2)

and a point where the numerator or the denominator is not positive is refused,
not floored. Everything here is ``+ - * /`` and ``sqrt`` in a fixed order:
numerical class 2.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from itertools import pairwise

from alphalab.options.exceptions import OptionInputError, OptionsError
from alphalab.options.models.smile import SviParameters

__all__ = [
    "ArbitrageKind",
    "ArbitrageViolation",
    "CheckedSurface",
    "StaticArbitrageError",
    "SviSlice",
    "arbitrage_diagnostic",
    "butterfly_density",
    "checked_surface",
    "local_volatility",
]


class StaticArbitrageError(OptionsError):
    """A surface that states a static arbitrage, refused with the condition, expiry and region."""


class ArbitrageKind(Enum):
    """Which static arbitrage a surface states."""

    BUTTERFLY = "butterfly"
    CALENDAR = "calendar"


@dataclass(frozen=True, slots=True)
class SviSlice:
    """One expiry of a surface: its SVI parameters, and the fit they came from.

    Attributes:
        expiry: Years to the expiry, positive.
        parameters: The slice's raw SVI parameters.
        source: Where they came from: the fit's ``estimate_id``, or the
            researcher's statement of them.
    """

    expiry: float
    parameters: SviParameters
    source: str

    def __post_init__(self) -> None:
        if (
            isinstance(self.expiry, bool)
            or not isinstance(self.expiry, int | float)
            or not self.expiry > 0
        ):
            raise OptionInputError(
                f"A slice's expiry is a positive number of years, got {self.expiry!r}."
            )
        if not isinstance(self.parameters, SviParameters):
            raise OptionInputError(
                f"A slice's parameters are SviParameters, got {self.parameters!r}."
            )
        if not isinstance(self.source, str) or not self.source.strip():
            raise OptionInputError("A slice states where its parameters came from.")


@dataclass(frozen=True, slots=True)
class ArbitrageViolation:
    """Where a surface states a static arbitrage.

    Attributes:
        kind: Butterfly or calendar.
        expiry: The expiry it is found at; for a calendar arbitrage, the later.
        earlier: For a calendar arbitrage, the earlier expiry; ``None``
            otherwise.
        region: The first and last log-moneyness of the grid where it holds.
        worst: The most negative value found: ``g(k)`` for a butterfly, the
            fall in total variance for a calendar.
    """

    kind: ArbitrageKind
    expiry: float
    earlier: float | None
    region: tuple[float, float]
    worst: float

    def describe(self) -> str:
        span = f"log-moneyness {self.region[0]!r} to {self.region[1]!r}"
        if self.kind is ArbitrageKind.BUTTERFLY:
            return (
                f"a butterfly arbitrage at the {self.expiry!r}-year expiry, over {span}: its "
                f"density falls to {self.worst!r}, below nothing"
            )
        return (
            f"a calendar arbitrage between the {self.earlier!r}- and {self.expiry!r}-year "
            f"expiries, over {span}: total variance falls by {-self.worst!r} with maturity"
        )


def _derivatives(parameters: SviParameters, k: float) -> tuple[float, float, float]:
    """``w``, ``w'`` and ``w''`` of a raw SVI slice at ``k``."""

    shift = k - parameters.m
    root = math.sqrt(shift * shift + parameters.sigma * parameters.sigma)
    w = parameters.a + parameters.b * (parameters.rho * shift + root)
    first = parameters.b * (parameters.rho + shift / root)
    second = parameters.b * parameters.sigma * parameters.sigma / (root * root * root)
    return w, first, second


def butterfly_density(parameters: SviParameters, k: float) -> float:
    """Gatheral's ``g(k)`` for a slice: non-negative where its density is.

    Raises:
        OptionInputError: Where the slice's total variance is not positive, and
            ``g`` is not defined.
    """

    w, first, second = _derivatives(parameters, k)
    if w <= 0.0:
        raise OptionInputError(
            f"The slice's total variance at {k!r} is {w!r}: g is not defined there."
        )
    lead = 1.0 - k * first / (2.0 * w)
    return lead * lead - first * first / 4.0 * (1.0 / w + 0.25) + second / 2.0


def _grid(grid: Sequence[float]) -> tuple[float, ...]:
    points = tuple(grid)
    if len(points) < 2 or any(
        isinstance(p, bool) or not isinstance(p, int | float) or not math.isfinite(p)
        for p in points
    ):
        raise OptionInputError("A grid states at least two finite log-moneyness points.")
    if any(b <= a for a, b in pairwise(points)):
        raise OptionInputError("A grid's points are strictly increasing.")
    return tuple(float(p) for p in points)


def _slices(slices: Sequence[SviSlice]) -> tuple[SviSlice, ...]:
    stated = tuple(slices)
    if not stated or not all(isinstance(s, SviSlice) for s in stated):
        raise OptionInputError("A surface is at least one SviSlice.")
    if any(b.expiry <= a.expiry for a, b in pairwise(stated)):
        raise OptionInputError(
            "A surface's slices are in order of their expiries, one to an expiry."
        )
    return stated


def _runs(
    points: tuple[float, ...], values: list[float]
) -> list[tuple[tuple[float, float], float]]:
    """Each maximal run of grid points where ``values`` is negative, and its worst value."""

    runs: list[tuple[tuple[float, float], float]] = []
    start: int | None = None
    for index, value in enumerate([*values, 0.0]):
        if value < 0.0 and start is None:
            start = index
        elif value >= 0.0 and start is not None:
            worst = min(values[start:index])
            runs.append(((points[start], points[index - 1]), worst))
            start = None
    return runs


def arbitrage_diagnostic(
    slices: Sequence[SviSlice], grid: Sequence[float]
) -> tuple[ArbitrageViolation, ...]:
    """Every static arbitrage the surface states on ``grid``, measured and not refused.

    Raises:
        OptionInputError: If the slices or the grid are malformed.
    """

    stated, points = _slices(slices), _grid(grid)
    found: list[ArbitrageViolation] = []
    for item in stated:
        values = [butterfly_density(item.parameters, k) for k in points]
        for region, worst in _runs(points, values):
            found.append(
                ArbitrageViolation(ArbitrageKind.BUTTERFLY, item.expiry, None, region, worst)
            )
    for earlier, later in pairwise(stated):
        values = [
            later.parameters.total_variance(k) - earlier.parameters.total_variance(k)
            for k in points
        ]
        for region, worst in _runs(points, values):
            found.append(
                ArbitrageViolation(
                    ArbitrageKind.CALENDAR, later.expiry, earlier.expiry, region, worst
                )
            )
    return tuple(found)


_CHECKED = object()


@dataclass(frozen=True, slots=True)
class CheckedSurface:
    """A surface of SVI slices found free of static arbitrage on its grid.

    Built only by :func:`checked_surface`, and refused otherwise: local
    volatility reads nothing else, so nothing reaches it unchecked.
    """

    slices: tuple[SviSlice, ...]
    grid: tuple[float, ...]
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _CHECKED:
            raise OptionInputError(
                "A CheckedSurface is built by checked_surface, which refuses a static arbitrage; "
                "one built directly would carry no check."
            )


def checked_surface(slices: Sequence[SviSlice], grid: Sequence[float]) -> CheckedSurface:
    """The surface, refused if it states a static arbitrage on ``grid``.

    Raises:
        StaticArbitrageError: Naming each violation's condition, expiry and
            region.
        OptionInputError: If the slices or the grid are malformed.
    """

    violations = arbitrage_diagnostic(slices, grid)
    if violations:
        raise StaticArbitrageError(
            "The surface states "
            + "; and ".join(v.describe() for v in violations)
            + ". It is refused: ask arbitrage_diagnostic to measure it instead."
        )
    return CheckedSurface(_slices(slices), _grid(grid), _CHECKED)


def _at(surface: CheckedSurface, k: float, maturity: float) -> tuple[float, float, float, float]:
    """``w``, ``dw/dT``, ``w'`` and ``w''`` at ``(k, maturity)``, linear in maturity."""

    slices = surface.slices
    last = slices[-1].expiry
    if maturity > last:
        raise OptionInputError(
            f"A maturity of {maturity!r} years is beyond the surface's last expiry, {last!r}: "
            "local volatility is not read beyond what was fitted."
        )
    if maturity <= slices[0].expiry:
        w, first, second = _derivatives(slices[0].parameters, k)
        scale = maturity / slices[0].expiry
        return w * scale, w / slices[0].expiry, first * scale, second * scale
    for earlier, later in pairwise(slices):
        if maturity <= later.expiry:
            w0, f0, s0 = _derivatives(earlier.parameters, k)
            w1, f1, s1 = _derivatives(later.parameters, k)
            span = later.expiry - earlier.expiry
            weight = (maturity - earlier.expiry) / span
            return (
                w0 + weight * (w1 - w0),
                (w1 - w0) / span,
                f0 + weight * (f1 - f0),
                s0 + weight * (s1 - s0),
            )
    raise AssertionError("unreachable: the maturity is within the surface")  # pragma: no cover


def local_volatility(surface: CheckedSurface, log_moneyness: float, maturity: float) -> float:
    """Dupire's local volatility at ``(log_moneyness, maturity)``, from a checked surface.

    Raises:
        OptionInputError: If the surface was not checked, the maturity is not
            positive or is beyond the last expiry, or the local variance there
            is not positive: refused, never floored.
    """

    if not isinstance(surface, CheckedSurface):
        raise OptionInputError(
            "Local volatility is read only from a surface checked_surface passed."
        )
    k = float(log_moneyness)
    if isinstance(maturity, bool) or not isinstance(maturity, int | float) or not maturity > 0:
        raise OptionInputError(f"A maturity is a positive number of years, got {maturity!r}.")
    w, slope, first, second = _at(surface, k, float(maturity))
    denominator = (
        1.0
        - k / w * first
        + 0.25 * (-0.25 - 1.0 / w + k * k / (w * w)) * first * first
        + 0.5 * second
    )
    if slope <= 0.0 or denominator <= 0.0:
        raise OptionInputError(
            f"The local variance at log-moneyness {k!r} and {maturity!r} years has a numerator "
            f"{slope!r} and a denominator {denominator!r}: not positive, so it is refused rather "
            "than floored."
        )
    return math.sqrt(slope / denominator)
