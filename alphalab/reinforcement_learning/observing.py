"""What an agent observes: declared features of each traded asset, and its weights (v4.3, ADR-0069).

An :class:`ObservationSpec` declares the features (each a time-series
:class:`~alphalab.factor_library.definition.FeatureDefinition`), the zone a
calendar feature reads, and whether the account's weights follow. An
:class:`ObservationBuilder` reads each traded asset's market records, in order,
into an :class:`~alphalab.factor_library.incremental.IncrementalFeature` per
feature -- equal to ``compute_feature`` over the same records at every instant --
and observes at an instant: each asset's latest value of each feature, then, when
declared, each asset's share of the account's net asset value.

The episode driver (:mod:`alphalab.backtesting.episodes`) and the strategy a
trained policy trades through (:class:`~alphalab.reinforcement_learning.strategy.PolicyStrategy`)
build their observations with this one builder, from the same records and the
same book, so an agent is evaluated on exactly what it was trained to see.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.factor_library.definition import (
    FeatureDefinition,
    FeatureField,
    FeatureScope,
    canonical_feature_key,
)
from alphalab.factor_library.incremental import IncrementalFeature
from alphalab.market.bar import Bar
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.portfolio.position import Position
from alphalab.reinforcement_learning.exceptions import RLInputError
from alphalab.reinforcement_learning.protocol import Observation

__all__ = ["ObservationBuilder", "ObservationSpec", "account_weights"]

#: The fields each market record carries. A field a record does not carry is
#: refused rather than read as zero, as the factor library refuses it.
_READERS: Final[Mapping[type, Mapping[FeatureField, Callable[[Any], float]]]] = {
    Bar: {
        FeatureField.OPEN: lambda record: float(record.open),
        FeatureField.HIGH: lambda record: float(record.high),
        FeatureField.LOW: lambda record: float(record.low),
        FeatureField.CLOSE: lambda record: float(record.close),
        FeatureField.VOLUME: lambda record: float(record.volume),
    },
    Quote: {
        FeatureField.BID: lambda record: float(record.bid),
        FeatureField.ASK: lambda record: float(record.ask),
        FeatureField.MID: lambda record: (float(record.bid) + float(record.ask)) / 2.0,
    },
    Tick: {
        FeatureField.PRICE: lambda record: float(record.price),
        FeatureField.SIZE: lambda record: float(record.quantity),
    },
}


@dataclass(frozen=True, slots=True)
class ObservationSpec:
    """The features an agent observes for each traded asset, and whether its weights follow.

    Attributes:
        features: Time-series feature definitions, their ids unique, evaluated
            for every traded asset in this order.
        weights: Whether each asset's share of the account's net asset value
            follows the features.
        timezone: The IANA zone a calendar feature reads. Required, as the
            factor library requires it: a calendar has no default zone.
    """

    features: tuple[FeatureDefinition, ...]
    weights: bool
    timezone: str

    def __post_init__(self) -> None:
        if not isinstance(self.features, tuple) or not all(
            isinstance(definition, FeatureDefinition) for definition in self.features
        ):
            raise RLInputError(
                f"ObservationSpec.features is a tuple of FeatureDefinition, got {self.features!r}."
            )
        for definition in self.features:
            if definition.scope is not FeatureScope.TIME_SERIES:
                raise RLInputError(
                    f"{definition.feature_id!r} is cross-sectional; an observation reads each "
                    "asset's own history."
                )
        ids = [definition.feature_id for definition in self.features]
        if len(set(ids)) != len(ids):
            raise RLInputError(f"ObservationSpec's feature ids are unique, got {ids!r}.")
        if type(self.weights) is not bool:
            raise RLInputError(f"ObservationSpec.weights is a bool, got {self.weights!r}.")
        if not self.features and not self.weights:
            raise RLInputError("An observation declares at least one feature, or the weights.")
        if not isinstance(self.timezone, str) or not self.timezone:
            raise RLInputError(f"ObservationSpec.timezone names a zone, got {self.timezone!r}.")

    def names(self, assets: tuple[str, ...]) -> tuple[str, ...]:
        """Each observed value's name: ``asset:feature`` for every asset, then ``asset:weight``."""

        names = [f"{asset}:{d.feature_id}" for asset in assets for d in self.features]
        if self.weights:
            names.extend(f"{asset}:weight" for asset in assets)
        return tuple(names)

    def key(self) -> dict[str, Any]:
        """The canonical description an environment's identity covers."""

        return {
            "features": [canonical_feature_key(definition) for definition in self.features],
            "weights": self.weights,
            "timezone": self.timezone,
        }


def account_weights(
    positions: Mapping[str, Position], cash: Decimal, currency: str, assets: tuple[str, ...]
) -> tuple[float, ...]:
    """Each asset's market value as a share of the account's net asset value.

    Net asset value is ``cash`` and every position's carrying value, all in
    ``currency``, summed in the accounting context whatever the caller's.

    Raises:
        RLInputError: If a position is held in another currency -- a weight in
            a mixed book needs exchange rates a strategy is not shown -- or the
            net asset value is not positive.
    """

    nav = cash
    for asset_id, position in positions.items():
        if position.currency != currency:
            raise RLInputError(
                f"{asset_id} is held in {position.currency}, not {currency}: weights are "
                "observed in a book held in one currency."
            )
        nav = ACCOUNTING_CONTEXT.add(nav, position.carrying_value)
    if nav <= 0:
        raise RLInputError(f"Weights are shares of a positive net asset value, got {nav}.")
    weights = []
    for asset in assets:
        held = positions.get(asset)
        if held is None:
            weights.append(0.0)
        else:
            weights.append(float(ACCOUNTING_CONTEXT.divide(held.market_value, nav)))
    return tuple(weights)


class ObservationBuilder:
    """Reads the traded assets' records into their features, and observes at an instant."""

    __slots__ = ("_assets", "_features", "_latest", "_names", "_spec")

    def __init__(self, spec: ObservationSpec, assets: tuple[str, ...]) -> None:
        if not isinstance(spec, ObservationSpec):
            raise RLInputError(f"An ObservationBuilder reads an ObservationSpec, got {spec!r}.")
        if not isinstance(assets, tuple) or not assets or len(set(assets)) != len(assets):
            raise RLInputError(
                f"An observation's assets are a tuple of unique ids, got {assets!r}."
            )
        self._spec = spec
        self._assets = assets
        self._names = spec.names(assets)
        self._features = {
            asset: tuple(IncrementalFeature(d, spec.timezone) for d in spec.features)
            for asset in assets
        }
        self._latest: dict[str, list[float | None]] = {
            asset: [None] * len(spec.features) for asset in assets
        }

    @property
    def names(self) -> tuple[str, ...]:
        """The names of the values an observation holds, in order."""
        return self._names

    def capture(self) -> dict[str, Any]:
        """What the builder holds, as plain values a captured strategy state can carry."""

        return {
            asset: {
                "features": [feature.capture() for feature in self._features[asset]],
                "latest": list(self._latest[asset]),
            }
            for asset in self._assets
        }

    @classmethod
    def restore(
        cls, spec: ObservationSpec, assets: tuple[str, ...], state: Mapping[str, Any]
    ) -> ObservationBuilder:
        """Rebuild a builder from what :meth:`capture` stated.

        Raises:
            RLInputError: If the state names other assets or another number of
                features.
            FactorInputError: If a feature's state is not its definition's.
        """

        builder = cls(spec, assets)
        if not isinstance(state, Mapping) or set(state) != set(assets):
            raise RLInputError(f"A builder's state names its assets {assets!r}, got {state!r}.")
        width = len(spec.features)
        for asset in assets:
            entry = state[asset]
            features, latest = entry["features"], entry["latest"]
            if len(features) != width or len(latest) != width:
                raise RLInputError(
                    f"{asset}'s state holds {width} features' values, got {entry!r}."
                )
            builder._features[asset] = tuple(
                IncrementalFeature.restore(definition, spec.timezone, held)
                for definition, held in zip(spec.features, features, strict=True)
            )
            builder._latest[asset] = [None if value is None else float(value) for value in latest]
        return builder

    def read(self, record: object) -> None:
        """Read one market record into its asset's features; a record of another asset is ignored.

        Raises:
            RLInputError: If the record cannot answer a declared feature's field.
        """

        asset = getattr(record, "asset_id", None)
        features = self._features.get(asset) if isinstance(asset, str) else None
        if features is None:
            return
        readers = _READERS.get(type(record))
        latest = self._latest[asset]  # type: ignore[index]
        timestamp = record.timestamp  # type: ignore[attr-defined]
        for index, feature in enumerate(features):
            field = feature.definition.source_field
            reader = readers.get(field) if readers is not None else None
            if reader is None:
                raise RLInputError(
                    f"{feature.definition.feature_id!r} reads {field.name}, which a "
                    f"{type(record).__name__} does not carry."
                )
            latest[index] = feature.update(timestamp, reader(record))

    def observe(
        self, timestamp: float, positions: Mapping[str, Position], cash: Decimal, currency: str
    ) -> Observation:
        """The observation at ``timestamp``: every asset's latest features, then its weights.

        Raises:
            RLInputError: If a feature has no value yet -- its window has not
                filled, and a longer warm-up gives it one.
        """

        values: list[float] = []
        for asset in self._assets:
            for definition, value in zip(self._spec.features, self._latest[asset], strict=True):
                if value is None:
                    raise RLInputError(
                        f"{asset}'s {definition.feature_id!r} has no value at {timestamp!r}: "
                        "its window has not filled, and a longer warm-up gives it one."
                    )
                values.append(value)
        if self._spec.weights:
            values.extend(account_weights(positions, cash, currency, self._assets))
        return Observation(float(timestamp), self._names, tuple(values))
