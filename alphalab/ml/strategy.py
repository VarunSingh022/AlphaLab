"""A fitted model as a staged strategy's signal (v4.3, WS-10, ADR-0064).

:class:`ModelSignal` implements :class:`~alphalab.strategy.compose.Signal`. It
reads each traded asset's records into declared features, each computed
incrementally and point in time by the factor library's
:class:`~alphalab.factor_library.incremental.IncrementalFeature`. It scores
every asset by the fitted model's prediction on that asset's row of features,
the matrix named as the model was trained, so a column in the wrong place is
refused by the model rather than predicted from.

A model trades by its artifact (ADR-0064): restore it with
:func:`~alphalab.ml.restore_model` from the id the strategy declares, and pass
the restored model here. The signal's state is the features', captured and
restored with the strategy's.

A model that reads a window (v4.5, ADR-0115) is given one: with ``steps`` the row
is each feature as it was after each of the asset's last that many records,
named as :func:`~alphalab.ml.windows.window_names` names them.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from typing import Any

from alphalab.factor_library.definition import FeatureDefinition
from alphalab.factor_library.incremental import IncrementalFeature
from alphalab.factor_library.market_fields import MARKET_FIELD_READERS
from alphalab.ml.exceptions import MLInputError
from alphalab.ml.protocol import FeatureMatrix, Model
from alphalab.ml.windows import window_names

__all__ = ["ModelSignal"]


class ModelSignal:
    """Scores each asset by a fitted model's prediction on its features.

    Args:
        model: The fitted model, restored by its artifact.
        features: The features, in the order the model was trained on; each
            is computed for every asset.
        assets: The assets scored. A record of any other asset is ignored.
        timezone: The zone calendar features are kept in.
        steps: How many of an asset's records a row reaches over, the last
            included (v4.5). One is the features as they are now. A record
            after which a feature has no value yet is none of them.

    Raises:
        MLInputError: If there is no feature or asset, a feature or an asset
            is named twice, or ``steps`` is not a positive integer.
        FactorInputError: Through the factor library, if a feature is
            cross-sectional: a cross-section keeps no history to update.
    """

    __slots__ = (
        "_assets",
        "_definitions",
        "_features",
        "_latest",
        "_model",
        "_names",
        "_timezone",
        "_windows",
    )

    def __init__(
        self,
        model: Model,
        features: tuple[FeatureDefinition, ...],
        assets: tuple[str, ...],
        timezone: str,
        *,
        steps: int = 1,
    ) -> None:
        if not isinstance(features, tuple) or not features:
            raise MLInputError(f"A model signal reads at least one feature, got {features!r}.")
        names = tuple(definition.feature_id for definition in features)
        if len(set(names)) != len(names):
            raise MLInputError(f"A model signal's features are named once each: {names}.")
        if not isinstance(assets, tuple) or not assets or len(set(assets)) != len(assets):
            raise MLInputError(
                f"A model signal's assets are a tuple of unique ids, got {assets!r}."
            )
        self._model = model
        self._definitions = features
        reaches = window_names(names, steps)  # refuses what is no number of steps
        self._names = names if steps == 1 else reaches
        #: Each asset's features after each of its last records, where a row is a window.
        self._windows: dict[str, deque[tuple[float, ...]]] | None = (
            None if steps == 1 else {asset: deque(maxlen=steps) for asset in assets}
        )
        self._assets = assets
        self._timezone = timezone
        self._features = {
            asset: tuple(IncrementalFeature(definition, timezone) for definition in features)
            for asset in assets
        }
        self._latest: dict[str, list[float | None]] = {
            asset: [None] * len(features) for asset in assets
        }

    def read(self, record: Any) -> None:
        """Take one record into its asset's features; another asset's record is ignored.

        Raises:
            FactorInputError: Through the factor library, if a feature cannot
                be computed from the record.
            MLInputError: If the record cannot answer a feature's field.
        """

        asset = getattr(record, "asset_id", None)
        features = self._features.get(asset) if isinstance(asset, str) else None
        if features is None:
            return
        readers = MARKET_FIELD_READERS.get(type(record), {})
        latest = self._latest[asset]  # type: ignore[index]
        for index, feature in enumerate(features):
            field = feature.definition.source_field
            reader = readers.get(field)
            if reader is None:
                raise MLInputError(
                    f"{feature.definition.feature_id!r} reads {field.name}, which a "
                    f"{type(record).__name__} does not carry."
                )
            latest[index] = feature.update(record.timestamp, reader(record))
        if self._windows is not None and None not in latest:
            self._windows[asset].append(  # type: ignore[index]
                tuple(float(value) for value in latest)  # type: ignore[arg-type]
            )

    def scores(self, timestamp: float) -> Mapping[str, float] | None:
        """Every asset's predicted score, or ``None`` until every feature has a value."""

        rows = []
        for asset in self._assets:
            if self._windows is not None:
                window = self._windows[asset]
                if len(window) < (window.maxlen or 0):
                    return None
                rows.append(tuple(value for step in window for value in step))
                continue
            values = self._latest[asset]
            if any(value is None for value in values):
                return None
            rows.append(tuple(float(value) for value in values))  # type: ignore[arg-type]
        predictions = self._model.predict(FeatureMatrix.of(self._names, rows))
        return dict(zip(self._assets, (float(p) for p in predictions), strict=True))

    def capture(self) -> dict[str, Any]:
        """Every asset's features and their latest values, as plain values."""

        return {
            asset: {
                "features": [feature.capture() for feature in self._features[asset]],
                "latest": list(self._latest[asset]),
                # Written only where a row is a window (v4.5, ADR-0115).
                **(
                    {}
                    if self._windows is None
                    else {"window": [list(step) for step in self._windows[asset]]}
                ),
            }
            for asset in self._assets
        }

    def restore(self, state: Any) -> None:
        """Hold what :meth:`capture` stated.

        Raises:
            MLInputError: If the state names other assets or another number of
                features.
        """

        if not isinstance(state, Mapping) or set(state) != set(self._assets):
            raise MLInputError(f"A model signal's state names its assets, got {state!r}.")
        width = len(self._definitions)
        for asset in self._assets:
            entry = state[asset]
            if len(entry["features"]) != width or len(entry["latest"]) != width:
                raise MLInputError(f"{asset}'s state holds {width} features, got {entry!r}.")
            held = entry.get("window")
            if (held is None) is not (self._windows is None):
                raise MLInputError(
                    f"{asset}'s state is of a signal that reads "
                    + ("one record, not a window." if held is None else "a window, not one record.")
                )
            if self._windows is not None:
                window = self._windows[asset]
                if len(held) > (window.maxlen or 0) or any(len(step) != width for step in held):
                    raise MLInputError(
                        f"{asset}'s state holds {width} features at {window.maxlen} steps at "
                        f"most, got {held!r}."
                    )
                window.clear()
                window.extend(tuple(float(value) for value in step) for step in held)
            self._features[asset] = tuple(
                IncrementalFeature.restore(definition, self._timezone, held)
                for definition, held in zip(self._definitions, entry["features"], strict=True)
            )
            self._latest[asset] = [None if v is None else float(v) for v in entry["latest"]]
