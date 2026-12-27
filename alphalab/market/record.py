"""The canonical market record: one market input plus its stream identity.

A :class:`MarketRecord` pairs one canonical market input -- a
:class:`~alphalab.market.quote.Quote`, :class:`~alphalab.market.bar.Bar` or
:class:`~alphalab.market.tick.Tick`, or since v4.3 a depth record
(:mod:`alphalab.market.depth`, ADR-0070) -- with the identity and timestamp
anything sequencing market data needs of it.

This type lives here, in the market package, rather than in the package that
first needed it. Before v2.3 it was defined in :mod:`alphalab.backtesting.dataset`,
which meant a live feed adapter could not produce one without importing the
backtesting package. The record is the currency every environment deals in --
historical, replay, paper and live -- so it belongs with the canonical market
models it carries, and :mod:`alphalab.backtesting.dataset` re-exports it
unchanged.

``MarketRecord`` satisfies :class:`~alphalab.replay.loader.HistoricalEventProtocol`,
which is what lets one record type feed both a dataset cursor and a replay cursor.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from operator import attrgetter

from alphalab.common.instant import Instant, rounded_beside_counted, unplaced
from alphalab.market.bar import Bar
from alphalab.market.depth import DepthOrderEvent, DepthSnapshot, DepthUpdate
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick

__all__ = [
    "MarketInput",
    "MarketRecord",
    "merge_records",
    "records_from_inputs",
    "restamp_records",
]

#: The canonical market inputs a record can carry: the top of the book, a bar, a
#: print, and since v4.3 the three depth records (ADR-0070).
MarketInput = Quote | Bar | Tick | DepthSnapshot | DepthUpdate | DepthOrderEvent


@dataclass(frozen=True, slots=True)
class MarketRecord:
    """One market input plus the identity and timestamp a stream needs of it."""

    event_id: str
    timestamp: float
    payload: MarketInput

    @property
    def asset_id(self) -> str:
        """Asset the underlying market input refers to."""

        return self.payload.asset_id


def records_from_inputs(stream_id: str, inputs: Sequence[MarketInput]) -> tuple[MarketRecord, ...]:
    """Assign deterministic record identities to ``inputs``.

    Ids are ``"<stream_id>-<index>"`` with a fixed-width index, so the same
    inputs always produce the same record identities -- which comparing two runs
    of one stream depends on.
    """

    width = max(len(str(max(len(inputs) - 1, 0))), 1)
    return tuple(
        MarketRecord(f"{stream_id}-{index:0{width}d}", item.timestamp, item)
        for index, item in enumerate(inputs)
    )


def unplaced_record(records: Sequence[MarketRecord]) -> str | None:
    """Why ``records`` are in no order, when a rounded float is beside counted instants.

    ``None`` when every one is placed: they are all decimal seconds, or every one
    that is not counted is a whole number of nanoseconds
    (:func:`~alphalab.common.instant.rounded_beside_counted`).
    """

    rounded = rounded_beside_counted(record.timestamp for record in records)
    if rounded is None:
        return None
    stray = next(
        record
        for record in records
        if type(record.timestamp) is not Instant and record.timestamp == rounded
    )
    return unplaced(f"Record {stray.event_id}", rounded)


def merge_records(feeds: Iterable[Iterable[MarketRecord]]) -> tuple[MarketRecord, ...]:
    """Several feeds' records in one total order (v4.4, ADR-0092).

    By instant; at one instant, by the place their feed has in ``feeds``; and
    within a feed, as it delivered them. The order is the caller's statement and
    nothing else's: two records of one instant are never told apart by an
    identifier, an asset or a price, and the same feeds in the same order are
    always merged alike. Records are given back as they are, with the
    identities they had.

    Each feed is an iterable of records that has already been delivered -- a
    dataset, a source's ``records()``, a list -- and is read to its end.

    Raises:
        MarketValidationError: If a feed's own records are not in order, or if one
            is stamped with a rounded float beside others that count nanoseconds.
    """

    merged: list[MarketRecord] = []
    for place, feed in enumerate(feeds):
        previous = float("-inf")
        for record in feed:
            if record.timestamp < previous:
                raise MarketValidationError(
                    f"Feed {place} is not in order: {record.event_id} at {record.timestamp} "
                    f"follows an event at {previous}."
                )
            previous = record.timestamp
            merged.append(record)
    reason = unplaced_record(merged)
    if reason is not None:
        raise MarketValidationError(reason)
    # A stable sort keeps what it finds equal as it found it: by feed, then place.
    merged.sort(key=attrgetter("timestamp"))
    return tuple(merged)


def restamp_records(
    records: Iterable[MarketRecord], moment: Callable[[float], Instant]
) -> tuple[MarketRecord, ...]:
    """``records`` with each float timestamp restated as ``moment`` says it was (v4.4, ADR-0092).

    For data already held as floats, beside data that counts nanoseconds or a run
    migrated to them: ``partial(Instant.recorded, resolution=1_000)`` gives back
    what a microsecond feed stamped, and :meth:`Instant.nearest
    <alphalab.common.instant.Instant.nearest>` the nanosecond nearest each float,
    which is all a finer feed's float still says. Reading the source again with
    an exact :class:`~alphalab.data.time.TimestampFormat` keeps every digit it
    has, and is better where the source is still there.

    A record that counts nanoseconds is given back as it is, and so is every
    identity.
    """

    restamped = []
    for record in records:
        if type(record.timestamp) is not Instant:
            at = moment(record.timestamp)
            if type(at) is not Instant:
                raise MarketValidationError(
                    f"Record {record.event_id} is restamped at an Instant; it was given {at!r}."
                )
            record = replace(record, timestamp=at, payload=replace(record.payload, timestamp=at))
        restamped.append(record)
    return tuple(restamped)
