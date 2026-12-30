"""Immutable Feature Store domain events."""

from dataclasses import dataclass

from alphalab.common.events import BaseEvent


@dataclass(frozen=True, slots=True)
class FeatureStoreEvent(BaseEvent):
    pass


@dataclass(frozen=True, slots=True)
class FeatureRegistered(FeatureStoreEvent):
    feature_id: str
    version: int


@dataclass(frozen=True, slots=True)
class FeatureDeprecated(FeatureStoreEvent):
    feature_id: str
    version: int


@dataclass(frozen=True, slots=True)
class FeatureValueWritten(FeatureStoreEvent):
    decision_id: str
    feature_id: str
    version: int
    asset_id: str | None


@dataclass(frozen=True, slots=True)
class FeatureValueRejected(FeatureStoreEvent):
    decision_id: str
    feature_id: str
    version: int
    reason: str


@dataclass(frozen=True, slots=True)
class CacheHit(FeatureStoreEvent):
    """A read a feature cache answered.

    Exported, and never emitted (V45-F15): :class:`~alphalab.feature_store.cache.FeatureCache` is a
    value its reader holds, and says what it has by returning it. The name is kept by the 4.x
    contract.
    """

    feature_id: str
    version: int


@dataclass(frozen=True, slots=True)
class CacheMiss(FeatureStoreEvent):
    """A read a feature cache could not answer.

    Exported, and never emitted (V45-F15): :class:`~alphalab.feature_store.cache.FeatureCache` is a
    value its reader holds, and says what it has by returning it. The name is kept by the 4.x
    contract.
    """

    feature_id: str
    version: int


@dataclass(frozen=True, slots=True)
class CacheInvalidated(FeatureStoreEvent):
    """A cached value discarded.

    Exported, and never emitted (V45-F15): :class:`~alphalab.feature_store.cache.FeatureCache` is a
    value its reader holds, and says what it has by returning it. The name is kept by the 4.x
    contract.
    """

    feature_id: str
    version: int
