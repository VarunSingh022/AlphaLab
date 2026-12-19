"""Which execution-path record answers which feature field (v4.3).

:data:`~alphalab.factor_library.observations.FIELD_READERS` reads the data
layer's wire records. A strategy receives the execution path's market records
-- :class:`~alphalab.market.bar.Bar`, :class:`~alphalab.market.quote.Quote` and
:class:`~alphalab.market.tick.Tick` -- and these are their readers, shared by
everything that computes features from a strategy's records as they arrive:
the episode driver's observations (ADR-0069) and a model signal (WS-10).

Read as ``MARKET_FIELD_READERS[type(record)][field]``. A record type absent from
the table, or a field absent from its entry, has no value for that field, and a
reader refuses it with a message naming both.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from alphalab.factor_library.definition import FeatureField
from alphalab.market.bar import Bar
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick

__all__ = ["MARKET_FIELD_READERS"]

MARKET_FIELD_READERS: Final[Mapping[type, Mapping[FeatureField, Callable[[Any], float]]]] = {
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
