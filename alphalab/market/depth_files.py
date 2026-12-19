"""Declared depth, read from a flat file (v4.3, ADR-0070; BDY-018 changed for depth).

In the market package, beside the records it builds, and read through the data
package's table and timestamp readers (:class:`~alphalab.data.csv_source.RawTable`,
:func:`~alphalab.data.time.parse_timestamp`): ``alphalab.market`` imports
``alphalab.data``, so the reader cannot live below it.

A table of depth is read only through the columns the caller states, as trade
prints are (:class:`~alphalab.data.schema.TradeColumns`, FEA-004): which column
is the instant, the sequence, the side, the price, the size -- and for an L3
feed the action and the order id -- and how the side and action columns write
each value. Nothing is detected from a header, because a ``price``/``size``
pair is as much a bar's or a print's as a level's.

* :class:`DepthColumns` and :func:`read_depth_updates` read an L2 table, one
  row a level change. Consecutive rows sharing a sequence number are one
  packet, read as one :class:`~alphalab.market.depth.DepthUpdate` and applied
  together; a packet's rows share one instant.
* :class:`OrderEventColumns` and :func:`read_depth_order_events` read an L3
  table, one row an event of one order.

Either returns depth records in the table's order, for
:meth:`~alphalab.backtesting.dataset.MarketDataset.of`; the replay into the
run's book is the market engine's, which refuses a feed that cannot be a book
(:mod:`alphalab.market.depth`). A row that cannot be read -- a blank required
cell, a number that is not one, a code the declaration does not name, a packet
whose rows disagree on their instant -- is refused with its line, and so is a
malformed line the table kept: a book missing one change is not the feed's.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from alphalab.data.csv_source import RawRow, RawTable
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import DateOnlyPolicy, TimestampFormat, parse_timestamp
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthUpdate,
    LevelChange,
)

__all__ = [
    "DepthColumns",
    "OrderEventColumns",
    "read_depth_order_events",
    "read_depth_updates",
]


def _codes[E](raw: Mapping[str, E], kind: type, what: str, owner: str) -> Mapping[str, E]:
    """A code table with surrounding whitespace stripped, each code once, each value a ``kind``."""

    codes: dict[str, E] = {}
    for written, value in raw.items():
        if not isinstance(value, kind):
            raise DataValidationError(
                f"{owner}: code {written!r} maps to {value!r}, which is not a {kind.__name__}."
            )
        code = written.strip()
        if not code or code in codes:
            raise DataValidationError(
                f"{owner}: {what} code {written!r} is blank or repeated once surrounding "
                "whitespace is stripped; each code names one value."
            )
        codes[code] = value
    if not codes:
        raise DataValidationError(
            f"{owner} declares no {what} codes: a column of codes needs them."
        )
    return MappingProxyType(codes)


def _distinct(owner: str, named: list[tuple[str, str | None]]) -> None:
    columns = []
    for role, column in named:
        if column is None:
            continue
        if not column.strip():
            raise DataValidationError(f"{owner}.{role} names a blank column.")
        columns.append(column)
    if len(set(columns)) != len(columns):
        raise DataValidationError(
            f"{owner} names one column for two roles ({columns}); a column holds one field."
        )


@dataclass(frozen=True, slots=True)
class DepthColumns:
    """Which columns of an L2 table -- one row a level change -- hold what. Stated, not found.

    Attributes:
        timestamp: The column holding each change's instant.
        sequence: The column holding the feed's sequence number; consecutive
            rows sharing one are one packet.
        side: The column naming the side.
        price: The column holding the level's price.
        size: The column holding the size now displayed there; zero removes
            the level.
        side_codes: How the side column writes each side -- ``{"B":
            BookSide.BID, "A": BookSide.ASK}``.
        orders: The column holding the number of orders at the level, or
            ``None`` when the feed counts none.

    Raises:
        DataValidationError: If a column is blank, two roles name one column, or
            the side codes are not a table of distinct codes to sides.
    """

    timestamp: str
    sequence: str
    side: str
    price: str
    size: str
    side_codes: Mapping[str, BookSide] = field(default_factory=dict)
    orders: str | None = None

    def __post_init__(self) -> None:
        _distinct(
            "DepthColumns",
            [
                ("timestamp", self.timestamp),
                ("sequence", self.sequence),
                ("side", self.side),
                ("price", self.price),
                ("size", self.size),
                ("orders", self.orders),
            ],
        )
        object.__setattr__(
            self, "side_codes", _codes(self.side_codes, BookSide, "side", "DepthColumns")
        )


@dataclass(frozen=True, slots=True)
class OrderEventColumns:
    """Which columns of an L3 table -- one row an event of one order -- hold what.

    Attributes:
        timestamp: The column holding each event's instant.
        sequence: The column holding the feed's sequence number.
        action: The column naming what happened to the order.
        order_id: The column holding the feed's id for the order.
        side: The column naming the order's side.
        price: The column holding the order's price.
        size: The column holding the order's size, or the size cancelled or
            executed (see :class:`~alphalab.market.depth.DepthAction`).
        action_codes: How the action column writes each action -- ``{"A":
            DepthAction.ADD, "D": DepthAction.CANCEL, ...}``.
        side_codes: How the side column writes each side.

    Raises:
        DataValidationError: If a column is blank, two roles name one column, or
            a code table is not distinct codes to values.
    """

    timestamp: str
    sequence: str
    action: str
    order_id: str
    side: str
    price: str
    size: str
    action_codes: Mapping[str, DepthAction] = field(default_factory=dict)
    side_codes: Mapping[str, BookSide] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _distinct(
            "OrderEventColumns",
            [
                ("timestamp", self.timestamp),
                ("sequence", self.sequence),
                ("action", self.action),
                ("order_id", self.order_id),
                ("side", self.side),
                ("price", self.price),
                ("size", self.size),
            ],
        )
        object.__setattr__(
            self,
            "action_codes",
            _codes(self.action_codes, DepthAction, "action", "OrderEventColumns"),
        )
        object.__setattr__(
            self, "side_codes", _codes(self.side_codes, BookSide, "side", "OrderEventColumns")
        )


class _Reader:
    """One table's cells, read with the line each came from."""

    def __init__(
        self,
        table: RawTable,
        timestamp_format: TimestampFormat,
        timezone_name: str | None,
        date_policy: DateOnlyPolicy | None,
    ) -> None:
        if table.malformed:
            bad = table.malformed[0]
            raise DataValidationError(
                f"line {bad.line_number}: {bad.reason}. A depth table is read whole: a book "
                f"missing one change is not the feed's ({len(table.malformed)} malformed "
                "line(s))."
            )
        self._table = table
        self._format, self._zone, self._policy = timestamp_format, timezone_name, date_policy

    def index(self, column: str) -> int:
        position = self._table.column_index(column)
        if position < 0:
            raise DataValidationError(
                f"No column named {column!r}; this table has {list(self._table.columns)}."
            )
        return position

    def text(self, row: RawRow, position: int, role: str) -> str:
        value = row.values[position].strip()
        if not value:
            raise DataValidationError(f"line {row.line_number}: the {role} is blank.")
        return value

    def instant(self, row: RawRow, position: int) -> float:
        value = self.text(row, position, "timestamp")
        try:
            return parse_timestamp(value, self._format, self._zone, self._policy)
        except DataValidationError as error:
            raise DataValidationError(f"line {row.line_number}: {error}") from None

    def number(self, row: RawRow, position: int, role: str) -> Decimal:
        value = self.text(row, position, role)
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise DataValidationError(
                f"line {row.line_number}: the {role} {value!r} is not a number."
            ) from None
        if not number.is_finite():
            raise DataValidationError(
                f"line {row.line_number}: the {role} {value!r} is not finite."
            )
        return number

    def integer(self, row: RawRow, position: int, role: str) -> int:
        value = self.text(row, position, role)
        try:
            return int(value)
        except ValueError:
            raise DataValidationError(
                f"line {row.line_number}: the {role} {value!r} is not an integer."
            ) from None

    def code[E](self, row: RawRow, position: int, role: str, codes: Mapping[str, E]) -> E:
        value = self.text(row, position, role)
        found = codes.get(value)
        if found is None:
            raise DataValidationError(
                f"line {row.line_number}: the {role} {value!r} is not one the declaration "
                f"names ({sorted(codes)})."
            )
        return found


def read_depth_updates(
    table: RawTable,
    columns: DepthColumns,
    *,
    asset_id: str,
    venue: str,
    currency: str,
    timestamp_format: TimestampFormat,
    timezone_name: str | None = None,
    date_policy: DateOnlyPolicy | None = None,
) -> tuple[DepthUpdate, ...]:
    """An L2 table's packets as depth updates, in the table's order.

    Each run of consecutive rows sharing a sequence number is one
    :class:`~alphalab.market.depth.DepthUpdate`, its changes in row order; its
    rows must share one instant.

    Raises:
        DataValidationError: If the table has a malformed line, lacks a declared
            column, or a row cannot be read -- each with its line.
    """

    reader = _Reader(table, timestamp_format, timezone_name, date_policy)
    at = {
        role: reader.index(column)
        for role, column in (
            ("timestamp", columns.timestamp),
            ("sequence", columns.sequence),
            ("side", columns.side),
            ("price", columns.price),
            ("size", columns.size),
        )
    }
    orders_at = None if columns.orders is None else reader.index(columns.orders)
    updates: list[DepthUpdate] = []
    packet: list[LevelChange] = []
    current: tuple[int, float, int] | None = None  # sequence, instant, first line

    def close() -> None:
        if current is not None:
            sequence, instant, _ = current
            updates.append(DepthUpdate(asset_id, instant, sequence, tuple(packet), venue, currency))

    for row in table.rows:
        sequence = reader.integer(row, at["sequence"], "sequence")
        instant = reader.instant(row, at["timestamp"])
        change = LevelChange(
            reader.code(row, at["side"], "side", columns.side_codes),
            reader.number(row, at["price"], "price"),
            reader.number(row, at["size"], "size"),
            0 if orders_at is None else reader.integer(row, orders_at, "order count"),
        )
        if current is not None and current[0] == sequence:
            if instant != current[1]:
                raise DataValidationError(
                    f"line {row.line_number}: a packet's rows share one instant; sequence "
                    f"{sequence} began at {current[1]!r} on line {current[2]} and this row is at "
                    f"{instant!r}."
                )
            packet.append(change)
            continue
        close()
        packet = [change]
        current = (sequence, instant, row.line_number)
    close()
    return tuple(updates)


def read_depth_order_events(
    table: RawTable,
    columns: OrderEventColumns,
    *,
    asset_id: str,
    venue: str,
    currency: str,
    timestamp_format: TimestampFormat,
    timezone_name: str | None = None,
    date_policy: DateOnlyPolicy | None = None,
) -> tuple[DepthOrderEvent, ...]:
    """An L3 table's rows as depth order events, in the table's order.

    Raises:
        DataValidationError: If the table has a malformed line, lacks a declared
            column, or a row cannot be read -- each with its line.
    """

    reader = _Reader(table, timestamp_format, timezone_name, date_policy)
    at = {
        role: reader.index(column)
        for role, column in (
            ("timestamp", columns.timestamp),
            ("sequence", columns.sequence),
            ("action", columns.action),
            ("order_id", columns.order_id),
            ("side", columns.side),
            ("price", columns.price),
            ("size", columns.size),
        )
    }
    return tuple(
        DepthOrderEvent(
            asset_id,
            reader.instant(row, at["timestamp"]),
            reader.integer(row, at["sequence"], "sequence"),
            reader.code(row, at["action"], "action", columns.action_codes),
            reader.text(row, at["order_id"], "order id"),
            reader.code(row, at["side"], "side", columns.side_codes),
            reader.number(row, at["price"], "price"),
            reader.number(row, at["size"], "size"),
            venue,
            currency,
        )
        for row in table.rows
    )
