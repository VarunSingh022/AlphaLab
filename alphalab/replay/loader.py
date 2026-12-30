"""Interfaces and protocols for historical data ingestion."""

from typing import Protocol


class HistoricalEventProtocol(Protocol):
    """
    Protocol representing a generic historical event (e.g. Tick, Quote, Bar).
    Requires a timestamp for chronological sorting and replay routing.
    """

    @property
    def event_id(self) -> str: ...

    @property
    def timestamp(self) -> float: ...


class DataLoaderProtocol(Protocol):
    """Historical events of a span of time, loaded into memory.

    Nothing in AlphaLab takes one (V45-F15). A replay is given its events, and a backtest its
    :class:`~alphalab.backtesting.dataset.MarketDataset`. The name is kept by the 4.x contract.
    """

    def load(self, start_time: float, end_time: float) -> tuple[HistoricalEventProtocol, ...]: ...
