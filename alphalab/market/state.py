"""Global immutable state container for Market Data Engine."""

from dataclasses import dataclass, field

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import clonable
from alphalab.common.persistent_map import PersistentMap
from alphalab.instrument.controls import DeliveredAuction, DeliveredControl
from alphalab.market.bar import Bar
from alphalab.market.depth import RestingOrder
from alphalab.market.events import MarketEvent
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.tick import Tick


@clonable
@dataclass(frozen=True)
class MarketState:
    """Deterministic snapshot of recent market environment.

    The ``latest_*`` indexes are
    :class:`~alphalab.common.persistent_map.PersistentMap` rather than ``dict``
    because publishing rebuilt the whole index on every update: one quote cost
    O(universe), so ingesting a wide universe slowed down in proportion to how
    wide it was. Writing to a persistent map is O(1) amortized, and it iterates
    in insertion order, so a serialized snapshot of this state stays
    deterministic.
    """

    latest_quotes: PersistentMap[str, Quote] = field(default_factory=PersistentMap)
    latest_books: PersistentMap[str, OrderBookSnapshot] = field(default_factory=PersistentMap)
    latest_ticks: PersistentMap[str, Tick] = field(default_factory=PersistentMap)
    latest_bars: PersistentMap[str, Bar] = field(default_factory=PersistentMap)

    # Unbounded history is still retained; AppendOnlyLog makes growing it
    # O(1) amortized instead of rebuilding a tuple on every publish.
    history: AppendOnlyLog[MarketEvent] = field(default_factory=AppendOnlyLog)
    events: AppendOnlyLog[MarketEvent] = field(default_factory=AppendOnlyLog)
    #: What the venues published of their auctions during the run, by
    #: ``asset_id``, each delivery as it arrived (FUT-043, phase 6); empty for a
    #: run delivered none, whose auctions read only what was declared.
    auctions: PersistentMap[str, tuple[DeliveredAuction, ...]] = field(
        default_factory=PersistentMap
    )
    #: The halts, bands and references the venues announced during the run,
    #: each as it arrived, in time order (FUT-044); empty for a run delivered
    #: none, whose order gate reads only what was declared.
    controls: tuple[DeliveredControl, ...] = ()
    #: The orders an L3 feed showed resting, by ``asset_id`` and then the feed's
    #: order id (ADR-0070); empty for a run whose books were never built from
    #: orders, and written by a snapshot only when it holds one.
    depth_orders: PersistentMap[str, PersistentMap[str, RestingOrder]] = field(
        default_factory=PersistentMap
    )
