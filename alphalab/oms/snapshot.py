"""Complete, restorable snapshots of an :class:`~alphalab.oms.state.OMSState`.

Why the state needs an explicit projection
------------------------------------------
``OMSState`` holds its orders in an :class:`~alphalab.oms.book.OrderBook`, which
indexes them by ``OrderId`` -- a dataclass. JSON object keys are strings, so
neither ``dataclasses.asdict`` nor ``json.dumps`` can encode that mapping, and
until v2.2 the whole state was simply not serializable. Replay and persistence
need whole-state snapshots, so v2.2 gives the state a projection instead of
weakening its typed identifiers:

* orders serialize as an **array**, in submission order, each carrying its own
  ``OrderId`` as a value (which encodes fine) rather than as a key;
* the book's asset and strategy indices are omitted -- they are derived from the
  order array and rebuilt exactly by :func:`restore`;
* the active/completed order sets serialize as arrays of ``OrderId`` in
  insertion order;
* every event carries an explicit ``event_type`` tag, without which a heterogenous
  event log cannot be read back into typed events.

Everything in a snapshot is either a dataclass, a ``Decimal``, an enum, a
``UUID`` or a primitive, so ``alphalab.persistence.serialize`` encodes it with no
new encoder branches -- and still raises on anything it does not recognise.

Round trip
----------
:func:`capture` and :func:`restore` are inverses in memory. Across JSON, decode
the payload with ``alphalab.persistence.deserialize`` and pass it through
:func:`from_primitives` first::

    payload = serialize(state)  # str
    restored = restore(from_primitives(deserialize(payload)))
    assert restored == state

Schema version
--------------
Every payload :func:`capture` produces carries ``schema_version``, and
:func:`from_primitives` refuses a version it does not read -- the rule ADR-0014
set for every snapshot envelope, which this one was the last to adopt.

There is one bounded exception, and it is a decision rather than a default.
Payloads written between v2.2 and v2.8 through the public recipe above carry no
version at all, and unlike the portfolio's refused version 1 they are missing no
data: every field this decoder reads is present. Such a payload is therefore
still readable, but *only* when its top-level keys are exactly
:data:`LEGACY_UNVERSIONED_V0_KEYS`. That is a total structural match, not a
subset test and not "a missing version means 1": a payload one key short, one
key long, or otherwise unversioned is refused, because nothing but a pre-v2.9
writer produces that exact shape. See ADR-0023.

Reading a legacy payload does not make it version 1. It classifies it as
``LEGACY_UNVERSIONED_V0`` and decodes it into the current :class:`OMSSnapshot`,
which -- like every in-memory snapshot -- carries the current constant. Capturing
and serializing that state again writes ``schema_version`` explicitly, which is
the whole of the migration.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from decimal import Decimal
from enum import Enum
from typing import Any, Final
from uuid import UUID

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.instant import decoded_instant, holds_whole_nanoseconds
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.core.enums import OrderStatus, OrderType, Side, TimeInForce
from alphalab.oms.book import OrderBook
from alphalab.oms.events import (
    OMSEvent,
    OrderAccepted,
    OrderCancelled,
    OrderExpired,
    OrderFilled,
    OrderPartiallyFilled,
    OrderRejected,
    OrderReplaced,
    OrderSubmitted,
)
from alphalab.oms.exceptions import OMSError
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order
from alphalab.oms.state import OMSState
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import (
    SchemaHistory,
    SchemaStep,
    require_written_version,
    whole_nanoseconds_step,
)

__all__ = [
    "LEGACY_UNVERSIONED_V0_KEYS",
    "OMS_SCHEMA_HISTORY",
    "OMS_SNAPSHOT_SCHEMA",
    "OMSEventRecord",
    "OMSSnapshot",
    "SnapshotDecodeError",
    "capture",
    "from_primitives",
    "order_v1_to_v2",
    "restore",
]


class SnapshotDecodeError(OMSError):
    """Raised when a snapshot payload cannot be read back into OMS types."""


#: Schema version this module reads and writes. See ADR-0023.
#:
#: Version 1 is the first *declared* OMS snapshot shape, not the first shape:
#: the projection has been stable since v2.2 and no field is added here. It is a
#: module-local literal rather than ``DEFAULT_SCHEMA_VERSION`` for the reason
#: v2.6 gave for the portfolio and v2.8 for the lifecycle -- that constant also
#: versions ``BaseEvent``, so bumping it would version every
#: event in the system as a side effect of one subsystem's change.
#:
#: Version 2 (v3.11) records each order's time in force, expiry and stop
#: trigger (ledger EXE-003); see :func:`_v1_to_v2`. Version 3 (v4.4, ADR-0092)
#: is version 2 and may state an instant as a count of whole nanoseconds. It is
#: written only for a book that holds one: every other is written at version 2,
#: byte for byte (:data:`_DECIMAL_SECONDS`).
OMS_SNAPSHOT_SCHEMA: Final = 3

#: The version a book whose every instant is decimal seconds is written at.
_DECIMAL_SECONDS: Final = 2

_SUBSYSTEM: Final = "oms"

#: The exact top-level key set of a pre-v2.9, unversioned OMS payload.
#:
#: Recognition is a *total* match against this set, never a subset test. Nothing
#: but a writer older than v2.9 produces exactly these five keys and no
#: ``schema_version``, because every later writer adds one -- which is what makes
#: the match evidence of origin rather than a guess.
LEGACY_UNVERSIONED_V0_KEYS: Final[frozenset[str]] = frozenset(
    {"orders", "active_orders", "completed_orders", "history", "events"}
)


#: Every OMS event type, by the tag written into a snapshot.
_EVENT_TYPES: Mapping[str, type[OMSEvent]] = {
    cls.__name__: cls
    for cls in (
        OrderSubmitted,
        OrderAccepted,
        OrderRejected,
        OrderCancelled,
        OrderExpired,
        OrderReplaced,
        OrderPartiallyFilled,
        OrderFilled,
    )
}


@dataclass(frozen=True, slots=True)
class OMSEventRecord:
    """One OMS event plus the tag needed to read it back as its own type."""

    event_type: str
    event: OMSEvent


@dataclass(frozen=True, slots=True)
class OMSSnapshot:
    """Complete, JSON-serializable projection of an :class:`OMSState`."""

    orders: tuple[Order, ...]
    active_orders: tuple[OrderId, ...]
    completed_orders: tuple[OrderId, ...]
    history: tuple[OMSEventRecord, ...]
    events: tuple[OMSEventRecord, ...]
    schema_version: int = _DECIMAL_SECONDS


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------


def _records(log: Sequence[OMSEvent]) -> tuple[OMSEventRecord, ...]:
    return tuple(OMSEventRecord(type(event).__name__, event) for event in log)


def _counted(snapshot: OMSSnapshot) -> bool:
    """Whether an instant of the book counts whole nanoseconds (ADR-0092)."""

    return holds_whole_nanoseconds((snapshot.orders, snapshot.history, snapshot.events))


def capture(state: OMSState) -> OMSSnapshot:
    """Project ``state`` into its complete serializable snapshot."""

    snapshot = OMSSnapshot(
        orders=tuple(state.orders.orders()),
        active_orders=tuple(state.active_orders),
        completed_orders=tuple(state.completed_orders),
        history=_records(state.history),
        events=_records(state.events),
    )
    return replace(snapshot, schema_version=OMS_SNAPSHOT_SCHEMA) if _counted(snapshot) else snapshot


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


def restore(snapshot: OMSSnapshot) -> OMSState:
    """Rebuild the state a snapshot was captured from.

    The book's asset and strategy indices are rebuilt from the order array, so
    the restored book indexes exactly as the captured one did.

    Raises:
        SnapshotDecodeError: If an order is said to be working and is none of them (v4.5,
            V45-F94).
    """

    book = OrderBook()
    for order in snapshot.orders:
        book = book.add(order)

    working: dict[str, PersistentSet[OrderId]] = {}
    for order_id in snapshot.active_orders:
        if not book.contains(order_id):
            raise SnapshotDecodeError(
                f"Order {order_id.value} is among active_orders and none of the orders is it."
            )
        asset_id = book.find(order_id).asset_id
        working[asset_id] = working.get(asset_id, PersistentSet()).add(order_id)

    return OMSState(
        orders=book,
        active_orders=PersistentSet(snapshot.active_orders),
        completed_orders=PersistentSet(snapshot.completed_orders),
        history=AppendOnlyLog(record.event for record in snapshot.history),
        events=AppendOnlyLog(record.event for record in snapshot.events),
        working_by_asset=PersistentMap(working),
    )


# ---------------------------------------------------------------------------
# Decoding a JSON payload back into snapshot types
# ---------------------------------------------------------------------------


def _require(payload: Mapping[str, Any], key: str) -> Any:
    if key not in payload:
        raise SnapshotDecodeError(f"Snapshot payload is missing {key!r}")
    return payload[key]


def _decimal(value: Any, field_name: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except Exception as exc:  # pragma: no cover - defensive
        raise SnapshotDecodeError(f"{field_name} is not a decimal: {value!r}") from exc
    if not number.is_finite():
        # No OMS state is held non-finite: one in a payload is corruption (V44-F09).
        raise SnapshotDecodeError(f"{field_name} is not a finite decimal: {value!r}")
    return number


def _optional_decimal(value: Any, field_name: str) -> Decimal | None:
    return None if value is None else _decimal(value, field_name)


def _order_id(value: Any) -> OrderId:
    """Decode an ``OrderId``, which serializes as ``{"value": "<uuid>"}``."""

    raw = value.get("value") if isinstance(value, Mapping) else value
    try:
        return OrderId(UUID(str(raw)))
    except Exception as exc:
        raise SnapshotDecodeError(f"Not a valid OrderId: {value!r}") from exc


def _text(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise SnapshotDecodeError(f"{field_name} is not a string: {value!r}")
    return value


def _member[E: Enum](cls: type[E], value: Any, field_name: str) -> E:
    try:
        return cls(value)
    except ValueError:
        raise SnapshotDecodeError(
            f"{field_name} {value!r} is not a {cls.__name__}. Known: "
            f"{sorted(str(member.value) for member in cls)}"
        ) from None


def _instant(value: Any, field_name: str) -> float:
    instant = decoded_instant(value)
    if instant is None:
        raise SnapshotDecodeError(f"{field_name} is not an instant: {value!r}")
    return instant


def _order(payload: Mapping[str, Any]) -> Order:
    if not isinstance(payload, Mapping):
        raise SnapshotDecodeError(f"An order is not an object: {payload!r}")
    metadata = payload.get("metadata") or {}
    if not isinstance(metadata, Mapping):
        raise SnapshotDecodeError(f"metadata is not an object: {metadata!r}")
    return Order(
        order_id=_order_id(_require(payload, "order_id")),
        strategy_id=_text(_require(payload, "strategy_id"), "strategy_id"),
        asset_id=_text(_require(payload, "asset_id"), "asset_id"),
        side=_member(Side, _require(payload, "side"), "side"),
        order_type=_member(OrderType, _require(payload, "order_type"), "order_type"),
        status=_member(OrderStatus, _require(payload, "status"), "status"),
        quantity=_decimal(_require(payload, "quantity"), "quantity"),
        filled_quantity=_decimal(_require(payload, "filled_quantity"), "filled_quantity"),
        remaining_quantity=_decimal(_require(payload, "remaining_quantity"), "remaining_quantity"),
        limit_price=_optional_decimal(payload.get("limit_price"), "limit_price"),
        stop_price=_optional_decimal(payload.get("stop_price"), "stop_price"),
        average_fill_price=_decimal(_require(payload, "average_fill_price"), "average_fill_price"),
        created_at=_instant(_require(payload, "created_at"), "created_at"),
        updated_at=_instant(_require(payload, "updated_at"), "updated_at"),
        metadata=dict(metadata),
        time_in_force=_time_in_force(_require(payload, "time_in_force")),
        expire_at=_optional_instant(_require(payload, "expire_at"), "expire_at"),
        triggered_at=_optional_instant(_require(payload, "triggered_at"), "triggered_at"),
    )


def _time_in_force(value: Any) -> TimeInForce:
    try:
        return TimeInForce(value)
    except ValueError:
        raise SnapshotDecodeError(
            f"time_in_force {value!r} is not a TimeInForce. Known: "
            f"{sorted(member.value for member in TimeInForce)}"
        ) from None


def _optional_instant(value: Any, field_name: str) -> float | None:
    return None if value is None else _instant(value, field_name)


#: How to decode each event field that is not already a JSON primitive.
_EVENT_FIELD_DECODERS: Mapping[str, Callable[[Any], Any]] = {
    "order_id": _order_id,
    "order": lambda value: _order(value),
    "fill_quantity": lambda value: _decimal(value, "fill_quantity"),
    "fill_price": lambda value: _decimal(value, "fill_price"),
    "new_quantity": lambda value: _decimal(value, "new_quantity"),
    "new_limit_price": lambda value: _optional_decimal(value, "new_limit_price"),
    "timestamp": lambda value: _instant(value, "timestamp"),
}


def _event(record: Mapping[str, Any]) -> OMSEvent:
    if not isinstance(record, Mapping):
        raise SnapshotDecodeError(f"An OMS event record is not an object: {record!r}")
    event_type = _text(_require(record, "event_type"), "event_type")
    cls = _EVENT_TYPES.get(event_type)
    if cls is None:
        raise SnapshotDecodeError(f"Unknown OMS event type: {event_type!r}")

    payload = _require(record, "event")
    if not isinstance(payload, Mapping):
        raise SnapshotDecodeError(f"{event_type} payload is not an object: {payload!r}")

    kwargs: dict[str, Any] = {}
    for field in fields(cls):
        raw = _require(payload, field.name)
        decoder = _EVENT_FIELD_DECODERS.get(field.name)
        kwargs[field.name] = decoder(raw) if decoder is not None else raw
    return cls(**kwargs)


def _event_record(record: Any) -> OMSEventRecord:
    """One history or event record: its type, and its event decoded by it."""

    event = _event(record)  # refuses a record that is not an object, first
    return OMSEventRecord(record["event_type"], event)


def _sequence(payload: Mapping[str, Any], key: str) -> Sequence[Any]:
    value = _require(payload, key)
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise SnapshotDecodeError(f"Snapshot field {key!r} is not an array: {value!r}")
    return value


def order_v1_to_v2(order: Any) -> Any:
    """A version-1 order payload as version 2 writes it; see :func:`_v1_to_v2`.

    Public for the envelopes that embed OMS orders in records of their own --
    the run envelope's steps -- so that they upgrade an order by this module's
    rule rather than by a copy of it.
    """

    if not isinstance(order, Mapping):
        return order
    return {
        **order,
        "time_in_force": TimeInForce.DAY.value,
        "expire_at": None,
        "triggered_at": None,
    }


def _v1_record(record: Any) -> Any:
    if not isinstance(record, Mapping):
        return record
    event = record.get("event")
    if isinstance(event, Mapping) and "order" in event:
        return {**record, "event": {**event, "order": order_v1_to_v2(event["order"])}}
    return record


def _v1_to_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """Record each order's lifetime, expiry and stop trigger, as a version-1 order had them.

    A version-1 order recorded no lifetime: ``DAY`` is what every order was
    placed and routed as, and a market order -- which every canonical-path
    order was -- is worked once whatever its lifetime. It recorded no expiry
    and no stop trigger because it had neither. Orders embedded in
    ``OrderSubmitted`` events are carried the same way.
    """

    upgraded = dict(payload)
    upgraded["orders"] = [order_v1_to_v2(order) for order in payload.get("orders", ())]
    for log in ("history", "events"):
        upgraded[log] = [_v1_record(record) for record in payload.get(log, ())]
    return upgraded


#: How every OMS payload a release has written is read by this one. See
#: :mod:`alphalab.persistence.upgrade`. The unversioned pre-v2.9 shape is not a
#: version and is recognised structurally, below; its content is version 1's.
OMS_SCHEMA_HISTORY = SchemaHistory(
    _SUBSYSTEM,
    OMS_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 records each order's time in force, expiry and stop trigger",
            upgrade=_v1_to_v2,
            adds=("orders[].time_in_force", "orders[].expire_at", "orders[].triggered_at"),
        ),
        whole_nanoseconds_step(2),
    ),
)


def _readable(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], int | None]:
    """The payload in the current schema and the version it declared, or why it cannot be.

    Exactly two shapes are readable, and they are recognised by two different
    questions rather than by one falling back to the other:

    * a payload that **declares** a version is checked against
      :data:`OMS_SCHEMA_HISTORY`, so an unreadable, non-integer, zero or
      future version is refused by the same rule every snapshot uses;
    * a payload that declares **no** version is readable only if its top-level
      keys are exactly :data:`LEGACY_UNVERSIONED_V0_KEYS`.

    Nothing here assigns a version to a payload that lacks one. The absence of
    ``schema_version`` is never treated as ``1``; it sends the payload to a
    structural test it either passes whole or fails. See ADR-0023.

    A declared version is upgraded through :data:`OMS_SCHEMA_HISTORY`. The
    legacy shape holds version 1's content -- the projection was stable from
    v2.2 until version 1 declared it -- so it is carried through version 1's
    step, without being assigned a version it never declared. Until v3.11 this
    ran the upgrade and discarded its result, which no step made visible while
    the history had none.

    Raises:
        SnapshotDecodeError: If the declared version is not readable, or the
            payload is unversioned and is not the exact legacy shape.
    """

    if "schema_version" in payload:
        try:
            return OMS_SCHEMA_HISTORY.read(payload)
        except StateDecodeError as exc:
            # The rule is shared; the error type is this module's, because
            # SnapshotDecodeError is what every OMS decode failure raises and
            # what callers catch.
            raise SnapshotDecodeError(str(exc)) from exc

    if frozenset(payload) == LEGACY_UNVERSIONED_V0_KEYS:
        return _v1_to_v2(dict(payload)), None

    unexpected = sorted(frozenset(payload) - LEGACY_UNVERSIONED_V0_KEYS)
    absent = sorted(LEGACY_UNVERSIONED_V0_KEYS - frozenset(payload))
    raise SnapshotDecodeError(
        f"{_SUBSYSTEM} snapshot declares no schema_version and is not the "
        f"pre-v2.9 payload shape: it is missing {absent} and carries "
        f"{unexpected} that shape does not. An unversioned payload is read only "
        "when it matches that shape exactly; a missing schema_version is not "
        "read as version 1 or as any other."
    )


def from_primitives(payload: Mapping[str, Any]) -> OMSSnapshot:
    """Decode a JSON-decoded snapshot payload back into :class:`OMSSnapshot`.

    The snapshot declares the version its content is written at, whichever the
    payload was, so writing it again writes what a capture of the state would.

    Raises:
        SnapshotDecodeError: If the payload is not an object, declares a schema
            version this build does not read, is an unversioned payload that is
            not the exact pre-v2.9 shape, is missing a field, or holds a value
            of the wrong type. The message names what did not match.
    """

    return _decoded(payload)


def _decoded(payload: Mapping[str, Any], *, merged: bool = False) -> OMSSnapshot:
    """:func:`from_primitives`; ``merged`` for a payload a chain of checkpoints was put into."""

    if not isinstance(payload, Mapping):
        raise SnapshotDecodeError(f"Snapshot payload is not an object: {payload!r}")

    payload, declared = _readable(payload)

    snapshot = OMSSnapshot(
        orders=tuple(_order(order) for order in _sequence(payload, "orders")),
        active_orders=tuple(_order_id(oid) for oid in _sequence(payload, "active_orders")),
        completed_orders=tuple(_order_id(oid) for oid in _sequence(payload, "completed_orders")),
        history=tuple(_event_record(record) for record in _sequence(payload, "history")),
        events=tuple(_event_record(record) for record in _sequence(payload, "events")),
    )
    counted = _counted(snapshot)
    written = OMS_SNAPSHOT_SCHEMA if counted else _DECIMAL_SECONDS
    try:
        require_written_version(
            _SUBSYSTEM,
            declared,
            written,
            current=OMS_SNAPSHOT_SCHEMA,
            earliest=_DECIMAL_SECONDS,
            counted=counted,
            merged=merged,
        )
    except StateDecodeError as exc:
        raise SnapshotDecodeError(str(exc)) from exc
    return replace(snapshot, schema_version=written)
