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


@slot_init
@dataclass(frozen=True, slots=True)
class DepthReceived(QuoteReceived):
    """A depth record's publication: the quote its book shows, and the book (ADR-0070).

    A :class:`QuoteReceived` -- its ``quote`` the top of ``book`` -- so every part
    of a run that reads a quote reads it alike: the mark, the price gate, the fill
    policies, the queue models. It routes by its own name, to the optional depth
    hook only (AC-31), so ``on_quote`` never receives a book. A book with an empty
    side shows no quote, and is published as a :class:`BookUpdated` instead.
    """

    book: OrderBookSnapshot
