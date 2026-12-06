"""Immutable market events."""

from dataclasses import dataclass

from alphalab.common.events import BaseEvent
from alphalab.common.evolve import slot_init
from alphalab.market.bar import Bar
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.tick import Tick


@slot_init
@dataclass(frozen=True, slots=True)
class MarketEvent(BaseEvent):
    pass


@slot_init
@dataclass(frozen=True, slots=True)
class TickReceived(MarketEvent):
    tick: Tick


@slot_init
@dataclass(frozen=True, slots=True)
class TradeReceived(MarketEvent):
    tick: Tick


@slot_init
@dataclass(frozen=True, slots=True)
class QuoteReceived(MarketEvent):
    quote: Quote


@slot_init
@dataclass(frozen=True, slots=True)
class BarClosed(MarketEvent):
    bar: Bar


@slot_init
@dataclass(frozen=True, slots=True)
class BookUpdated(MarketEvent):
    snapshot: OrderBookSnapshot


@slot_init
@dataclass(frozen=True, slots=True)
class SnapshotCreated(MarketEvent):
    snapshot: OrderBookSnapshot
