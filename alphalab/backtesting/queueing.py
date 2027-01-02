"""A queue model on the historical drivers: which resting limit orders reached the front.

Without a queue model a backtest fills a resting limit order when the market
reaches its limit, as if it had been first in line there -- optimistic for every
passive order, and most of all for a market maker's (ledger FUT-011). A
:class:`~alphalab.execution.queue.QueueModel` given to
:meth:`BacktestEngine.run <alphalab.backtesting.engine.BacktestEngine.run>` or
:meth:`ReplayBacktest.run <alphalab.backtesting.replay.ReplayBacktest.run>` keeps
each resting limit order's place at its price level, and the order fills only as
far as the model says has reached the front of it. Everything else about the run
is unchanged.

The path
--------
::

    strategy intent -> allocation -> risk -> OMS: a limit order, accepted
      -> its first turn, as before: it takes the market if that is within its
         limit, or rests
      -> resting: it joins its level's queue, from the event it was placed at
      -> at each later event of its asset, before the strategy decides there:
         the queue model advances its position from what the event showed,
         then the run's fill policy decides its fill within what the model
         allows; the simulator prices it at the limit, as a maker
      -> the fill settled as every fill is: OMS, portfolio, reservation,
         attribution, feedback

The queue book is driver state, threaded through
:meth:`RunEngine.advance <alphalab.runtime.run.RunEngine.advance>` as an
execution plan's book is, so the run's record and ``result_id`` are what they
would be without it, and :class:`~alphalab.backtesting.state.QueuedResult` names
the model in its execution assumptions. A queue model works simulated orders
only, and is refused on a run that routes to a venue. Beside an execution plan
(v4.3, ADR-0061) it governs the plan's limit children instead, each resting
child joining its level from the event it was placed at, and the result is an
:class:`~alphalab.backtesting.state.AlgorithmicQueuedResult` holding both books.

What is governed, and what is not
---------------------------------
A limit order, or a stop-limit once triggered, that is neither immediate nor an
auction order. A market order, an immediate-or-cancel or fill-or-kill order and
an auction order never rest in a queue, and are worked exactly as before. An
order placed outside a market event of its asset -- by a timer, a slice or an
observation -- has no event to join at, and starts from an unknown queue: it
fills only once the market trades through its limit or its level is shown to be
empty. A cancelled, expired or filled order leaves the book. One made smaller
where it rests keeps its place; one changed in any other way is a new order, and
joins at the back.

Order by order
--------------
A feed of every order (L3) says who was ahead of a resting order and who came
after it, and :class:`~alphalab.execution.queue.MarketByOrderQueue` reads it
(v4.4, ADR-0087). Every event of the feed then moves the places of the orders
resting in its instrument, one that empties a side of the book included, and
fills those it says were met: at their own limit, for what met them, which the
run's orders share by price and then by when they arrived. An order the run
places at an event joins behind what rests there as it stands; one held to a
later event joins at its first turn, behind what rested before it. Any other
event -- a print, a bar, a quote -- moves and fills nothing in such an
instrument.

Persistence
-----------
:func:`capture_queue` writes a book as plain primitives with its model's type
and configuration, and :func:`queue_from_primitives` reads it back given the
model -- refused if it is another. A paused replay carries its book in its
payload. A book with a place kept order by order is written at version 2, which
names the recorded orders behind it; every other is written at version 1, as
before.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from alphalab.backtesting.algorithmic import AlgorithmBook, _resting_children
from alphalab.backtesting.exceptions import BacktestError
from alphalab.backtesting.state import AlgorithmicQueuedResult, QueuedResult
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.execution.queue import QueueBook, QueueModel, QueuePosition
from alphalab.persistence.decode import (
    as_bool,
    as_decimal,
    as_optional_decimal,
    as_sequence,
    as_str,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.assumptions import describe
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.run import RunConfig, RunEngine, RunState

__all__ = [
    "QUEUE_BOOK_SCHEMA",
    "QueueModelError",
    "capture_queue",
    "queue_from_primitives",
    "queued_result",
    "queued_run",
]

#: The version of the primitives :func:`capture_queue` writes for a book with a
#: place kept order by order (v4.4, ADR-0087).
QUEUE_BOOK_SCHEMA: Final = 2

#: The version of every other book's, which is how all were written before v4.4.
_BY_SIZE: Final = 1


class QueueModelError(BacktestError):
    """A queue model, or a queue book written under one, that cannot be used as given."""


def queued_run(config: RunConfig, model: QueueModel | None) -> QueueBook | None:
    """The empty book a run under ``model`` starts with, or ``None`` without one.

    Under an execution plan the book holds the plan's resting limit children
    (v4.3, ADR-0061): the run's own orders are the plan's parents, which never
    rest.

    Raises:
        QueueModelError: If the run does not simulate its orders: it routes to a
            venue.
    """

    if model is None:
        return None
    routing = config.pipeline.routing
    if routing is ExecutionRouting.EXTERNAL:
        raise QueueModelError(
            "A queue model governs simulated resting orders, and this run routes EXTERNAL: "
            "its orders are its venue's to fill."
        )
    if routing is ExecutionRouting.NAMED:
        raise QueueModelError(
            "A queue model governs a run's own resting orders or its plan's children, and under a "
            "plan that works only the orders that name an algorithm there are both: name how "
            "every order is worked (ExecutionPlan.default), or give no queue model."
        )
    return QueueBook(model)


def queued_result(state: RunState, queue: QueueBook) -> QueuedResult:
    """The finished run and its book, holding the orders still resting when it ended.

    An order the run ended after its asset's last event -- a settlement, a
    split, an expiry the data's end reached -- leaves the book here.
    """

    working = (str(order_id.value) for order_id in state.pipeline.oms.active_orders)
    return QueuedResult(run=RunEngine.finalize(state), queue=queue.keeping(working))


def _planned_result(
    state: RunState, book: AlgorithmBook, queue: QueueBook
) -> AlgorithmicQueuedResult:
    """The finished run, its algorithm book, and its queue holding the children still resting."""

    return AlgorithmicQueuedResult(
        run=RunEngine.finalize(state), algorithms=book, queue=queue.keeping(_resting_children(book))
    )


def capture_queue(book: QueueBook) -> dict[str, Any]:
    """The book as plain primitives, for a payload. Read back by :func:`queue_from_primitives`.

    Written as every book was before v4.4.0, unless a place in it is kept order by
    order (ADR-0087): that place names the recorded orders that came after it too,
    and whether it has still to meet what the other side displays.
    """

    return {
        "schema_version": _version_of(book),
        "model_type": type(book.model).__name__,
        "model": describe(book.model),
        "positions": [_place_out(key, position) for key, position in book.positions.items()],
    }


def queue_from_primitives(payload: Mapping[str, Any], model: QueueModel) -> QueueBook:
    """Read a book :func:`capture_queue` wrote, under the model it was produced by.

    Raises:
        QueueModelError: If the schema version is not one this build reads, or not
            the one the book's places are written at, or ``model`` is not the
            model -- the type and configuration -- the book was produced under.
        StateDecodeError: If a place is not one :func:`capture_queue` writes.
    """

    version = payload.get("schema_version")
    if version not in (_BY_SIZE, QUEUE_BOOK_SCHEMA):
        raise QueueModelError(
            f"A queue book of schema {version!r}; this build reads {_BY_SIZE} and "
            f"{QUEUE_BOOK_SCHEMA}."
        )
    recorded = payload["model"]
    supplied = describe(model)
    if payload["model_type"] != type(model).__name__ or recorded != supplied:
        raise QueueModelError(
            f"The queue book was produced under {recorded} and {supplied} was supplied; "
            "continuing it would decide the resting orders' fills another way."
        )
    positions: PersistentMap[str, QueuePosition] = PersistentMap()
    for entry in as_sequence(payload["positions"], "positions"):
        positions = positions.set(*_place_in(entry))
    book = QueueBook(model, positions)
    if version != _version_of(book):
        raise QueueModelError(
            f"A queue book of schema {version} whose places are written at {_version_of(book)}: "
            f"{QUEUE_BOOK_SCHEMA} is the version of a book with a place kept order by order, and "
            f"{_BY_SIZE} of one without."
        )
    return book


def _version_of(book: QueueBook) -> int:
    return QUEUE_BOOK_SCHEMA if any(map(_by_order, book.positions.values())) else _BY_SIZE


def _by_order(position: QueuePosition) -> bool:
    """Whether a place holds what only a model that reads a feed's orders keeps of it."""

    return position.behind is not None or position.unmet


def _place_out(key: str, position: QueuePosition) -> list[Any]:
    ahead = None if position.ahead is None else str(position.ahead)
    place: list[Any] = [key, str(position.limit_price), ahead]
    if _by_order(position):
        behind = None if position.behind is None else sorted(position.behind)
        place += [behind, position.unmet]
    return place


def _place_in(entry: object) -> tuple[str, QueuePosition]:
    key, limit, ahead, *kept = _of_length(entry, 3, 5)
    behind, unmet = kept or (None, False)
    came: PersistentSet[str] | None = None
    if behind is not None:
        named = as_sequence(behind, "positions.behind")
        names = [as_str(name, "positions.behind") for name in named]
        came = PersistentSet(names)
        if len(came) != len(names):
            raise StateDecodeError("positions.behind names an order twice")
    place = QueuePosition(
        as_decimal(limit, "positions.limit_price"),
        as_optional_decimal(ahead, "positions.ahead"),
        came,
        as_bool(unmet, "positions.unmet"),
    )
    if place.ahead is not None and place.ahead < 0:
        raise StateDecodeError(f"positions.ahead is a quantity, got {place.ahead}")
    if kept and not _by_order(place):
        raise StateDecodeError("A place of 5 values is one kept order by order, and this is not")
    return as_str(key, "positions.order_id"), place


def _of_length(entry: object, *lengths: int) -> list[Any]:
    values = list(as_sequence(entry, "positions"))
    if len(values) not in lengths:
        wanted = " or ".join(map(str, lengths))
        raise StateDecodeError(f"A place in a queue book has {wanted} values, got {len(values)}")
    return values
