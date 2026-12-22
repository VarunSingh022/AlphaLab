"""Pure functional Market Data engine."""

from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.market.bar import Bar
from alphalab.market.depth import DepthInput, DepthOrderEvent, replay_depth, top_of_book
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    DepthReceived,
    QuoteReceived,
    SnapshotCreated,
    TickReceived,
)
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.state import MarketState
from alphalab.market.tick import Tick
from alphalab.market.validation import (
    validate_bar,
    validate_quote,
    validate_snapshot,
    validate_tick,
)


class MarketEngine:
    """Stateless functional market data routing and distribution engine."""

    #: :func:`~alphalab.common.ids.new_id` itself: a record mints some twenty
    #: identifiers, and a method of its own was a frame each (v4.4, FUT-054).
    _create_event_id = staticmethod(new_id)

    @staticmethod
    def reset() -> MarketState:
        """Returns a completely fresh state."""
        return MarketState()

    @staticmethod
    def clear(state: MarketState) -> MarketState:
        """Returns a new state with cleared market caches."""
        return MarketState(events=state.events)

    @staticmethod
    def publish_tick(state: MarketState, tick: Tick) -> MarketState:
        """Validates and processes an incoming tick."""
        validate_tick(tick)

        event = TickReceived(
            event_id=MarketEngine._create_event_id(),
            timestamp=tick.timestamp,
            tick=tick,
        )

        return evolve(
            state,
            latest_ticks=state.latest_ticks.set(tick.asset_id, tick),
            history=state.history.append(event),
            events=state.events.append(event),
        )

    @staticmethod
    def publish_quote(state: MarketState, quote: Quote) -> MarketState:
        """Validates and processes an incoming Top of Book quote."""
        validate_quote(quote)

        event = QuoteReceived(
            event_id=MarketEngine._create_event_id(),
            timestamp=quote.timestamp,
            quote=quote,
        )

        return evolve(
            state,
            latest_quotes=state.latest_quotes.set(quote.asset_id, quote),
            history=state.history.append(event),
            events=state.events.append(event),
        )

    @staticmethod
    def publish_bar(state: MarketState, bar: Bar) -> MarketState:
        """Validates and processes a completed OHLCV bar."""
        validate_bar(bar)

        event = BarClosed(
            event_id=MarketEngine._create_event_id(),
            timestamp=bar.timestamp,
            bar=bar,
        )

        return evolve(
            state,
            latest_bars=state.latest_bars.set(f"{bar.asset_id}_{bar.timeframe.code}", bar),
            history=state.history.append(event),
            events=state.events.append(event),
        )

    @staticmethod
    def publish_book(state: MarketState, book: OrderBookSnapshot) -> MarketState:
        """Validates and processes a depth of book update."""
        validate_snapshot(book)

        if book.asset_id in state.latest_books:
            last_seq = state.latest_books[book.asset_id].sequence
            if book.sequence <= last_seq:
                raise MarketValidationError(
                    f"Duplicate or backward sequence. Last: {last_seq}, Current: {book.sequence}"
                )

        event = BookUpdated(
            event_id=MarketEngine._create_event_id(),
            timestamp=book.timestamp,
            snapshot=book,
        )

        return evolve(
            state,
            latest_books=state.latest_books.set(book.asset_id, book),
            history=state.history.append(event),
            events=state.events.append(event),
        )

    @staticmethod
    def publish_depth(state: MarketState, payload: DepthInput) -> MarketState:
        """Replay a depth record into its asset's book, and publish what the book shows (ADR-0070).

        The book is :func:`~alphalab.market.depth.replay_depth`'s, kept in
        ``latest_books``; an L3 feed's resting orders are kept in
        ``depth_orders``. A book with both sides is published as a
        :class:`~alphalab.market.events.DepthReceived` -- a quote, its top of the
        book, carrying the book -- and that quote becomes the asset's latest; a
        book with an empty side shows no quote, and is published as a
        :class:`~alphalab.market.events.BookUpdated`.

        Raises:
            MarketValidationError: If the record would leave the book other than
                the feed's (see :mod:`alphalab.market.depth`).
        """

        asset_id = payload.asset_id
        orders = state.depth_orders.get(asset_id)
        book, resting = replay_depth(state.latest_books.get(asset_id), orders, payload)
        quote = top_of_book(book, payload.venue, payload.currency)
        event_id = MarketEngine._create_event_id()
        event: DepthReceived | BookUpdated
        if quote is None:
            event = BookUpdated(event_id, payload.timestamp, book)
            latest_quotes = state.latest_quotes
        else:
            event = DepthReceived(event_id, payload.timestamp, quote, book)
            latest_quotes = state.latest_quotes.set(asset_id, quote)
        if isinstance(payload, DepthOrderEvent):
            assert resting is not None, "an L3 event leaves the book's orders"
            return evolve(
                state,
                latest_quotes=latest_quotes,
                latest_books=state.latest_books.set(asset_id, book),
                depth_orders=state.depth_orders.set(asset_id, resting),
                history=state.history.append(event),
                events=state.events.append(event),
            )
        return evolve(
            state,
            latest_quotes=latest_quotes,
            latest_books=state.latest_books.set(asset_id, book),
            history=state.history.append(event),
            events=state.events.append(event),
        )

    @staticmethod
    def publish_snapshot(state: MarketState, snapshot: OrderBookSnapshot) -> MarketState:
        """Validates and publishes a primary snapshot generation event."""
        validate_snapshot(snapshot)

        event = SnapshotCreated(
            event_id=MarketEngine._create_event_id(),
            timestamp=snapshot.timestamp,
            snapshot=snapshot,
        )

        return evolve(
            state,
            latest_books=state.latest_books.set(snapshot.asset_id, snapshot),
            history=state.history.append(event),
            events=state.events.append(event),
        )
