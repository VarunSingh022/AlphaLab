"""Path stresses, declared: what a stress family changes about a backtest's inputs (v4.3, ADR-0078).

A static shock (:class:`~alphalab.scenario.scenario.Scenario`) moves a book at one
instant. A path stress changes the path a strategy is run over, so that what the
strategy does about it -- trades it makes, or fails to -- is part of the
measurement. Each stress here is data, with a canonical key, and every magnitude,
window and seed is the caller's: no historical move is shipped (AC-33).

======================  =========================================================
:class:`PriceGap`       From an instant on, every price of an asset moves by a
                        declared fraction: a gap the path does not close
:class:`LiquidityDrought`  Within a window, an asset's quoted spread widens by a
                        declared multiple around its mid, and its quoted sizes,
                        a bar's volume and a tick's quantity shrink by a fraction
:class:`CorrelationBreak`  Within a window, each asset's own returns are
                        reordered by its own seeded permutation: each keeps
                        its moves, and they stop moving together
:class:`RateShock`      Within a window, a schedule's exchange rates for one
                        currency pair move by a declared fraction
:class:`DistributionCut`  Within a window, a schedule's distributions of an
                        asset are scaled
======================  =========================================================

A :class:`StressScenario` is a name and its stresses, applied in order;
:attr:`StressScenario.scenario_id` digests their keys. Applying one to a dataset
and a schedule is :func:`alphalab.backtesting.stress.stressed` -- this module, as
the package, imports :mod:`alphalab.common` and nothing else.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from alphalab.common.instant import kept_instant, with_instants_written
from alphalab.scenario.exceptions import ScenarioValidationError

__all__ = [
    "SCENARIO_SCHEME",
    "CorrelationBreak",
    "DistributionCut",
    "LiquidityDrought",
    "MarketStress",
    "PathStress",
    "PriceGap",
    "RateShock",
    "ScheduleStress",
    "StressScenario",
]

#: The scheme a stress scenario's identity is a digest under.
SCENARIO_SCHEME: Final = "alphalab-stress-scenario-v1"


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ScenarioValidationError(f"{where} is text, got {value!r}.")
    return value


def _instant(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ScenarioValidationError(f"{where} is a finite instant, got {value!r}.")
    return kept_instant(value)


def _window(start: object, end: object, owner: str) -> None:
    if _instant(start, f"{owner}.start") > _instant(end, f"{owner}.end"):
        raise ScenarioValidationError(
            f"{owner}'s window starts at {start!r}, after its end {end!r}."
        )


def _decimal(value: object, where: str) -> Decimal:
    if type(value) is not Decimal or not value.is_finite():
        raise ScenarioValidationError(f"{where} is a finite Decimal, got {value!r}.")
    return value


@dataclass(frozen=True, slots=True)
class PriceGap:
    """From ``at`` on, every price of ``asset_id`` moves by ``move``: ``-0.2`` is a 20% gap down.

    Attributes:
        asset_id: The asset.
        at: The first instant whose prices are moved.
        move: The fraction, greater than ``-1``.
    """

    asset_id: str
    at: float
    move: Decimal

    def __post_init__(self) -> None:
        _text(self.asset_id, "PriceGap.asset_id")
        _instant(self.at, "PriceGap.at")
        if _decimal(self.move, "PriceGap.move") <= Decimal(-1):
            raise ScenarioValidationError(f"A gap leaves a price positive: move {self.move} <= -1.")

    def key(self) -> dict[str, Any]:
        return {
            "kind": "price_gap",
            "asset_id": self.asset_id,
            "at": kept_instant(self.at),
            "move": str(self.move),
        }


@dataclass(frozen=True, slots=True)
class LiquidityDrought:
    """Within a window, an asset's spread widens by ``spread`` and its sizes shrink by ``depth``.

    Attributes:
        asset_id: The asset.
        start: The window's first instant.
        end: Its last.
        spread: The multiple a quote's spread is widened by around its mid, at
            least ``1``.
        depth: The fraction a quote's sizes, a bar's volume and a tick's
            quantity are kept at, in ``(0, 1]``.
    """

    asset_id: str
    start: float
    end: float
    spread: Decimal
    depth: Decimal

    def __post_init__(self) -> None:
        _text(self.asset_id, "LiquidityDrought.asset_id")
        _window(self.start, self.end, "LiquidityDrought")
        if _decimal(self.spread, "LiquidityDrought.spread") < Decimal(1):
            raise ScenarioValidationError(f"A drought widens a spread: spread {self.spread} < 1.")
        depth = _decimal(self.depth, "LiquidityDrought.depth")
        if not Decimal(0) < depth <= Decimal(1):
            raise ScenarioValidationError(
                f"A drought keeps a fraction of depth in (0, 1]: {depth}."
            )

    def key(self) -> dict[str, Any]:
        return {
            "kind": "liquidity_drought",
            "asset_id": self.asset_id,
            "start": kept_instant(self.start),
            "end": kept_instant(self.end),
            "spread": str(self.spread),
            "depth": str(self.depth),
        }


@dataclass(frozen=True, slots=True)
class CorrelationBreak:
    """Within a window, each asset's returns are reordered by its own permutation from ``seed``.

    Attributes:
        assets: Two or more assets, each permuted on its own.
        start: The window's first instant.
        end: Its last.
        seed: The draws' seed; each asset's permutation is drawn from it in
            the order ``assets`` names them.
    """

    assets: tuple[str, ...]
    start: float
    end: float
    seed: int

    def __post_init__(self) -> None:
        if not isinstance(self.assets, tuple) or len(self.assets) < 2:
            raise ScenarioValidationError(
                f"A correlation break reorders two or more assets, got {self.assets!r}."
            )
        for asset in self.assets:
            _text(asset, "CorrelationBreak's asset")
        if len(set(self.assets)) != len(self.assets):
            raise ScenarioValidationError(f"CorrelationBreak's assets are unique: {self.assets!r}.")
        _window(self.start, self.end, "CorrelationBreak")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ScenarioValidationError(
                f"CorrelationBreak.seed is an integer, got {self.seed!r}."
            )

    def key(self) -> dict[str, Any]:
        return {
            "kind": "correlation_break",
            "assets": list(self.assets),
            "start": kept_instant(self.start),
            "end": kept_instant(self.end),
            "seed": self.seed,
        }


@dataclass(frozen=True, slots=True)
class RateShock:
    """Within a window, every scheduled exchange rate of ``base``/``quote`` moves by ``move``.

    Its forward rates too (v4.4, ADR-0084): each point of a curve true within the
    window, by the same fraction, so the pair's interest differential is
    unchanged and a forward valued at the curve is shocked with the spot.

    Attributes:
        base: The currency the rate converts from.
        quote: The currency it converts to.
        start: The window's first instant, read against each rate's and each
            curve's ``as_of``.
        end: Its last.
        move: The fraction, greater than ``-1``.
    """

    base: str
    quote: str
    start: float
    end: float
    move: Decimal

    def __post_init__(self) -> None:
        _text(self.base, "RateShock.base")
        _text(self.quote, "RateShock.quote")
        _window(self.start, self.end, "RateShock")
        if _decimal(self.move, "RateShock.move") <= Decimal(-1):
            raise ScenarioValidationError(f"A rate shock leaves a rate positive: move {self.move}.")

    def key(self) -> dict[str, Any]:
        return {
            "kind": "rate_shock",
            "base": self.base,
            "quote": self.quote,
            "start": kept_instant(self.start),
            "end": kept_instant(self.end),
            "move": str(self.move),
        }


@dataclass(frozen=True, slots=True)
class DistributionCut:
    """Within a window, every scheduled distribution of ``asset_id`` is scaled by ``scale``.

    Attributes:
        asset_id: The asset.
        start: The window's first instant, read against each distribution's
            instant.
        end: Its last.
        scale: What each per-unit amount is multiplied by, not negative: ``0``
            cancels it, ``0.5`` halves it.
    """

    asset_id: str
    start: float
    end: float
    scale: Decimal

    def __post_init__(self) -> None:
        _text(self.asset_id, "DistributionCut.asset_id")
        _window(self.start, self.end, "DistributionCut")
        if _decimal(self.scale, "DistributionCut.scale") < Decimal(0):
            raise ScenarioValidationError(
                f"A distribution is scaled by a non-negative {self.scale}."
            )

    def key(self) -> dict[str, Any]:
        return {
            "kind": "distribution_cut",
            "asset_id": self.asset_id,
            "start": kept_instant(self.start),
            "end": kept_instant(self.end),
            "scale": str(self.scale),
        }


#: The stresses that change a dataset's records.
type MarketStress = PriceGap | LiquidityDrought | CorrelationBreak
#: The stresses that change a run's schedule.
type ScheduleStress = RateShock | DistributionCut
#: Every stress a scenario may hold.
type PathStress = MarketStress | ScheduleStress

_STRESSES: Final = (PriceGap, LiquidityDrought, CorrelationBreak, RateShock, DistributionCut)


@dataclass(frozen=True, slots=True)
class StressScenario:
    """A named scenario: its stresses, applied in the order given.

    Attributes:
        name: What the family calls it, unique within the family.
        stresses: The stresses; none for the base path itself.
    """

    name: str
    stresses: tuple[PathStress, ...]

    def __post_init__(self) -> None:
        _text(self.name, "StressScenario.name")
        if not isinstance(self.stresses, tuple) or not all(
            isinstance(stress, _STRESSES) for stress in self.stresses
        ):
            raise ScenarioValidationError(
                f"StressScenario.stresses is a tuple of path stresses, got {self.stresses!r}."
            )

    def key(self) -> dict[str, Any]:
        """The canonical description the scenario's identity covers."""

        return {
            "name": self.name,
            "scheme": SCENARIO_SCHEME,
            "stresses": [stress.key() for stress in self.stresses],
        }

    @property
    def scenario_id(self) -> str:
        """SHA-256 of the scenario's canonical key."""

        text = json.dumps(
            with_instants_written(self.key()),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        return hashlib.sha256(text.encode("ascii")).hexdigest()
