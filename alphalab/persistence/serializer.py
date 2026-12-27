"""Deterministic serialization utilities using strict JSON.

Strict means RFC 8259 JSON and nothing else. Until v3.10 :func:`serialize` passed
``allow_nan=True`` (``json.dumps``'s default), so a ``float('nan')`` or an
infinity became the bare tokens ``NaN`` and ``Infinity`` -- which strict parsers
reject, and which do not round-trip to an equal value (``nan != nan``). A payload
holding one is now refused at write time, naming the failure, so an undefined
statistic cannot be persisted as if it were a number.

Decimals, and the exponent rule
-------------------------------
A ``Decimal`` is written as ``str(value)``: exactly, including its exponent.
``Decimal("100")`` and ``Decimal("100.00")`` are equal numbers and render as
``"100"`` and ``"100.00"``. That is deliberate -- the exponent is part of what
was recorded (a cash balance kept at the cent is ``"100.00"``) and a snapshot
restores it -- and it means a *content identity* must not hash this rendering
when two equal amounts may arrive with different exponents. Identities that
compare numbers across sources (the broker's reconciliation evidence, for
example) normalize them first.

Instants, and the count rule
----------------------------
An instant is written as it was given: a ``float`` of decimal seconds as a
number, and a moment counted in whole nanoseconds
(:class:`~alphalab.common.instant.Instant`) as text, its count and its unit --
``"1700000000123456789ns"`` (v4.4, ADR-0092). Never the one as the other: JSON's
encoder would write the nearest decimal for it, being a ``float``, and a count
written as a number would read back as that many seconds.
"""

import json
from dataclasses import is_dataclass
from datetime import date, time
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Any
from uuid import UUID

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.instant import with_instants_written
from alphalab.common.serialization import dataclass_to_dict, encoder_dict
from alphalab.persistence.exceptions import SerializationError


class DeterministicEncoder(json.JSONEncoder):
    """Strict JSON encoder handling Decimals, dataclasses, logs and enums.

    Every supported type is handled by an explicit branch. Anything else raises
    :class:`SerializationError` rather than being coerced with ``str()``: a
    silent stringify turns an unserializable value into a plausible-looking
    payload that cannot be read back, which is exactly how append-only histories
    came to be persisted as ``"AppendOnlyLog([...])"``.
    """

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return str(obj)
        # A plain dataclass -- one converted by its fields -- one level at a
        # time: a plain dataclass among its fields comes back here when the
        # encoder reaches it, so a run's record is never held converted whole
        # (v4.3, TD-115). Asked first, by one lookup, since the record is mostly
        # dataclasses; it is none of what the branches below handle.
        converted = encoder_dict(obj)
        if converted is not None:
            return converted
        if not isinstance(obj, type) and hasattr(type(obj), "__serializable__"):
            # A value that declares its own projection -- a PersistentMap, a
            # PositionBook -- serializes as that projection, as it does inside a
            # dataclass (see alphalab.common.serialization). Reached when one is
            # serialized bare.
            return with_instants_written(obj.__serializable__())
        if is_dataclass(obj) and not isinstance(obj, type):
            # A dataclass declaring a projection is handled above; this is
            # unreachable, and kept as the branch the order states.
            return dataclass_to_dict(obj)
        if isinstance(obj, AppendOnlyLog):
            # A log serializes as the sequence it stands in for. Reached only
            # when a bare log is serialized; inside a dataclass, the conversion
            # has already happened in dataclass_to_dict.
            return with_instants_written(list(obj))
        if isinstance(obj, MappingProxyType):
            # A mapping nobody may edit is written as the one it is a view of, as it is inside
            # a dataclass. Reached when one is serialized bare, or a projection holds one: a
            # budget's ceilings given read-only (v4.4, V44-F77).
            return with_instants_written(dict(obj))
        if isinstance(obj, Enum):
            # StrEnum members never reach here (json encodes them natively);
            # plain Enum members serialize by name, as they always have.
            return str(obj)
        if isinstance(obj, UUID):
            # Typed identifiers (OrderId, FillId, ...) wrap a UUID.
            return str(obj)
        if type(obj) is date:
            # A calendar date -- an accrual period's bounds (v4.2.0, FUT-018) --
            # as ISO 8601. Exactly ``date``: a ``datetime`` carries a clock and a
            # zone this text would drop, so it still raises below.
            return obj.isoformat()
        if type(obj) is time and obj.tzinfo is None:
            # A wall-clock time of day -- a daily accrual's cutoff (phase 3,
            # FUT-023) -- as ISO 8601. Naive only: its zone is declared beside
            # it, and an aware time's offset would be a second answer to it.
            return obj.isoformat()
        raise SerializationError(
            f"No deterministic JSON representation for {type(obj).__module__}."
            f"{type(obj).__name__}. Add an explicit branch to DeterministicEncoder "
            f"rather than relying on a string fallback."
        )


def serialize(obj: Any) -> str:
    """Serializes an object into a strict, deterministic, sorted JSON string."""
    try:
        return json.dumps(
            with_instants_written(obj),
            cls=DeterministicEncoder,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except Exception as e:
        raise SerializationError(f"Failed to serialize object: {e}") from e


def deserialize(payload: str) -> Any:
    """Deserializes a strict JSON string back into primitive Python structures.

    Raises:
        SerializationError: If it is not JSON, or is JSON no payload is: a whole number of
            more digits than Python reads, or nested deeper than it does (v4.4, V44-F67).
    """
    try:
        return json.loads(payload)
    except (ValueError, RecursionError) as e:
        raise SerializationError(f"Failed to deserialize payload. Corrupt JSON: {e}") from e
