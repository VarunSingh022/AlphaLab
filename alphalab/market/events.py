"""Immutable market events."""

from dataclasses import dataclass, field, fields
from typing import Any

from alphalab.common.events import BaseEvent
from alphalab.common.evolve import slot_init
from alphalab.market.bar import Bar
from alphalab.market.depth import DepthInput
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


def _without_its_record(event: MarketEvent) -> dict[str, Any]:
    """A depth event as it is written: its book, and not the record that left the book so.

    The record is the feed's, and is read when the strategy is handed it. What a run keeps
    of it is what it did to the book (ADR-0100).
    """

    return {each.name: getattr(event, each.name) for each in fields(event) if each.name != "record"}


@slot_init
@dataclass(frozen=True, slots=True)
class BookUpdated(MarketEvent):
    """A book, published whole: one an order book published, or a depth record left one-sided.

    Attributes:
        snapshot: The book.
        record: The depth record that left it so, as the feed gave it (v4.4, ADR-0100):
            a :class:`~alphalab.market.depth.DepthSnapshot`,
            :class:`~alphalab.market.depth.DepthUpdate` or
            :class:`~alphalab.market.depth.DepthOrderEvent`. ``None`` for a book no
            depth record made, and in an event read back from a saved run. Not part
            of what is written, or of whether two events are equal.
    """

    snapshot: OrderBookSnapshot
    record: DepthInput | None = field(default=None, compare=False, repr=False)

    def __serializable__(self) -> dict[str, Any]:
        """The event's fields but ``record``."""

        return _without_its_record(self)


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

    Attributes:
        book: The book as the record left it.
        record: The record, as the feed gave it (v4.4, ADR-0100); as
            :attr:`BookUpdated.record` is.
    """

    book: OrderBookSnapshot
    record: DepthInput | None = field(default=None, compare=False, repr=False)

    def __serializable__(self) -> dict[str, Any]:
        """The event's fields but ``record``."""

        return _without_its_record(self)
