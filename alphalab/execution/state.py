"""Global immutable state container for the Execution Engine."""

from dataclasses import dataclass, field
from decimal import Decimal

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import clonable, slot_init
from alphalab.common.persistent_map import PersistentMap
from alphalab.execution.auction import AuctionReopening
from alphalab.execution.events import ExecutionEvent
from alphalab.execution.feedback import OrderNews, VenueAsk, Wake
from alphalab.execution.policy import LevelFill
from alphalab.execution.report import ExecutionReport


@slot_init
@dataclass(frozen=True, slots=True)
class WalkedBook:
    """What a run that walks the book knows of one instrument's beyond its feed (v4.4, ADR-0086).

    The replayed book never met the run's orders and goes on displaying what they
    took, so that is kept here and taken off what the next order finds: at each
    price, as much of it as the book still displays there. A price the book shows
    is gone is forgotten, and what it displays there later is new; one deeper than
    the book reaches is kept, since nothing says it is gone. An order-by-order
    feed's book reaches every price.

    Attributes:
        bids: What the run took at each displayed bid, best first.
        asks: What the run took at each displayed ask, best first.
        stands: Whether the book last displayed is still the one an order would
            meet. ``False`` from the first trade at its best prices or beyond them,
            the first bar that closed beyond them, or a split, until the book is
            displayed again.
    """

    bids: tuple[LevelFill, ...] = ()
    asks: tuple[LevelFill, ...] = ()
    stands: bool = True


@slot_init
@dataclass(frozen=True, slots=True)
class TakenOfEvent:
    """What a run's orders took of what one instrument last showed (v4.5, V45-F10).

    Attributes:
        bought: Units its purchases took of it.
        sold: Units its sales took of it.
    """

    bought: Decimal
    sold: Decimal


@clonable
@dataclass(frozen=True)
class ExecutionState:
    """Deterministic snapshot of execution history and generated reports.

    ``reports`` is a :class:`~alphalab.common.persistent_map.PersistentMap`
    rather than a ``dict``: the engine stored a report by rebuilding the whole
    mapping, so N fills copied O(N^2) entries -- the same defect the OMS order
    book had, on the same execution path. It is still an immutable ``Mapping``
    keyed by execution id, and it still serializes as the object it always did.
    """

    reports: PersistentMap[str, ExecutionReport] = field(default_factory=PersistentMap)
    history: AppendOnlyLog[ExecutionReport] = field(default_factory=AppendOnlyLog)
    events: AppendOnlyLog[ExecutionEvent] = field(default_factory=AppendOnlyLog)
    #: Each instrument's last reopening auction (FUT-033, phase 4), by
    #: ``asset_id``; empty for a run whose venues declare no auction.
    reopened: PersistentMap[str, AuctionReopening] = field(default_factory=PersistentMap)
    #: What the run knows of each instrument's displayed book beyond its feed, by
    #: ``asset_id``, when its fill policy walks the book (ADR-0086); ``None`` for a
    #: run whose policy does not, which keeps no such record.
    walked: PersistentMap[str, WalkedBook] | None = None
    #: What became of orders outside a step since the strategies were last told, in the
    #: order it reached the book (v4.4, ADR-0098): the next step tells it, and empties this.
    untold: tuple[OrderNews, ...] = ()
    #: What strategies have asked of orders their venue holds, and no session has sent
    #: yet: one to an order, the latest (v4.4, ADR-0098).
    unsent: tuple[VenueAsk, ...] = ()
    #: What the run's orders have taken of the last quote, print or bar of each
    #: instrument, by ``asset_id``, when its fill policy caps the run's share of one and
    #: not each order's (v4.5); ``None`` for a run whose policy does not.
    taken: PersistentMap[str, TakenOfEvent] | None = None
    #: The timers strategies have asked for, in the order they are due (v4.5, ADR-0109).
    wakes: tuple[Wake, ...] = ()
