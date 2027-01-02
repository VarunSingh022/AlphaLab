"""Typed decoding primitives for reading a snapshot back into domain values.

``serialize`` has always been strict: it writes deterministic JSON and raises on
anything it has no explicit branch for. ``deserialize`` was not its inverse --
it returns ``Any``, which is to say plain dicts, lists, strings and floats. Every
state in AlphaLab could be written down; only :mod:`alphalab.oms.snapshot` could
be read back.

This module is the other half. It is deliberately *not* a generic object mapper:
there is no reflection over dataclass fields and no "decode whatever this looks
like". A domain package states, field by field, what it expects, and each helper
here raises :class:`~alphalab.persistence.exceptions.StateDecodeError` naming the
field when the payload does not provide it. A wrong type, a missing key and a
malformed number are three different messages, and none of them is a default
value.

That distinction matters more than the convenience a reflective decoder would
buy. The failure this repository has already had once -- v2.1's append-only logs
persisted as the string ``"AppendOnlyLog([...])"`` -- came from a layer that
accepted anything rather than refusing what it did not understand.

Enum encoding
-------------
The encoder writes a ``StrEnum`` natively as its value, and every other ``Enum``
through ``str()``, which yields ``"ClassName.MEMBER"``. The two are decoded by
:func:`as_value_enum` and :func:`as_named_enum` respectively, and each accepts
only the form its encoder actually produces. Neither guesses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from types import MappingProxyType
from typing import Any

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import decoded_instant
from alphalab.common.order_terms import OrderTerms, OrderType, TimeInForce
from alphalab.persistence.exceptions import StateDecodeError

__all__ = [
    "MARKET_TERMS_PAYLOAD",
    "as_bool",
    "as_date",
    "as_decimal",
    "as_decimal_mapping",
    "as_float",
    "as_int",
    "as_mapping",
    "as_named_enum",
    "as_optional_decimal",
    "as_optional_str",
    "as_order_terms",
    "as_sequence",
    "as_str",
    "as_str_mapping",
    "as_value_enum",
    "require",
    "require_schema_version",
]


def require(payload: Mapping[str, Any], key: str) -> Any:
    """Return ``payload[key]``, or raise naming the field that is absent.

    A missing field is never filled in with a default: a snapshot that does not
    say what a value was cannot be read back into a state that claims one.
    """

    if key not in payload:
        raise StateDecodeError(f"Snapshot payload is missing {key!r}")
    return payload[key]


def require_schema_version(payload: Mapping[str, Any], supported: int, subsystem: str) -> int:
    """Check a snapshot's declared schema version against the one we can read.

    v2.5 supports exactly one version per subsystem, and there is nothing to
    migrate from. The field exists so that the first schema change is a decision
    someone makes rather than a payload that is silently misread.
    """

    version = require(payload, "schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise StateDecodeError(
            f"{subsystem} snapshot schema_version is not an integer: {version!r}"
        )
    if version != supported:
        raise StateDecodeError(
            f"{subsystem} snapshot declares schema version {version}, and this build "
            f"reads version {supported}. There is no migration path; read it with the "
            "build that wrote it."
        )
    return version


def as_mapping(value: Any, field: str) -> Mapping[str, Any]:
    """Require a JSON object."""

    if not isinstance(value, Mapping):
        raise StateDecodeError(f"{field} is not an object: {value!r}")
    return value


def as_sequence(value: Any, field: str) -> Sequence[Any]:
    """Require a JSON array. A string is a sequence in Python and is refused."""

    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise StateDecodeError(f"{field} is not an array: {value!r}")
    return value


def as_decimal(value: Any, field: str) -> Decimal:
    """Decode a monetary or quantity value: a finite number.

    ``Decimal(str(value))`` is the same conversion
    :mod:`alphalab.market.normalization` uses, for the same reason: the encoder
    writes a ``Decimal`` as its exact string, and going back through ``str``
    returns the number that was written rather than a float's binary expansion.

    ``NaN`` and ``Infinity`` are refused (v4.4, programme finding V44-F09). No
    state this library persists holds either -- every amount, price and
    quantity is held finite where it is made -- so one in a payload is
    corruption. Read, a quiet ``NaN`` passed through additions unsignalled into
    cash and equity, and signalled ``InvalidOperation`` from inside the first
    comparison that met it.
    """

    if isinstance(value, bool) or value is None:
        raise StateDecodeError(f"{field} is not a decimal: {value!r}")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise StateDecodeError(f"{field} is not a decimal: {value!r}") from exc
    if not number.is_finite():
        raise StateDecodeError(f"{field} is not a finite decimal: {value!r}")
    return number


def as_optional_decimal(value: Any, field: str) -> Decimal | None:
    """Decode a decimal that the domain allows to be absent."""

    return None if value is None else as_decimal(value, field)


def as_float(value: Any, field: str) -> float:
    """Decode a ratio, or a number of seconds that is no instant.

    An instant is decoded by :func:`as_instant`, which reads one counted in
    nanoseconds too.
    """

    if isinstance(value, bool) or not isinstance(value, int | float):
        raise StateDecodeError(f"{field} is not a number: {value!r}")
    return float(value)


def as_instant(value: Any, field: str) -> float:
    """Decode an instant, as it was given to the run that holds it (v4.4, ADR-0092).

    A number is a ``float`` of decimal seconds, as :func:`as_float` reads it. Text
    is a count of whole nanoseconds, ``"1700000000123456789ns"``, and reads back
    as the :class:`~alphalab.common.instant.Instant` it was. Neither is ever read
    as the other, and which versions of a payload may hold a count is the
    payload's to say
    (:func:`~alphalab.persistence.upgrade.require_written_version`).
    """

    instant = decoded_instant(value)
    if instant is None:
        raise StateDecodeError(f"{field} is not a number: {value!r}")
    return instant


def as_int(value: Any, field: str) -> int:
    """Decode a version number or count."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise StateDecodeError(f"{field} is not an integer: {value!r}")
    return int(value)


def as_bool(value: Any, field: str) -> bool:
    """Decode a flag. ``0`` and ``1`` are integers here, not booleans."""

    if not isinstance(value, bool):
        raise StateDecodeError(f"{field} is not a boolean: {value!r}")
    return value


def as_str(value: Any, field: str) -> str:
    """Decode a string. A number is not coerced into one."""

    if not isinstance(value, str):
        raise StateDecodeError(f"{field} is not a string: {value!r}")
    return value


def as_date(value: Any, field: str) -> date:
    """Decode a calendar date from the ISO text the encoder writes, ``YYYY-MM-DD`` (v4.4)."""

    text = as_str(value, field)
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        parsed = None
    # Python also reads "20250807" and "2025-W32-4", which the encoder never writes.
    if parsed is None or parsed.isoformat() != text:
        raise StateDecodeError(f"{field} is not a calendar date written as YYYY-MM-DD: {value!r}")
    return parsed


def as_optional_str(value: Any, field: str) -> str | None:
    """Decode a string the domain allows to be absent."""

    return None if value is None else as_str(value, field)


def as_str_mapping(value: Any, field: str) -> dict[str, str]:
    """Decode a mapping whose keys and values are both strings."""

    payload = as_mapping(value, field)
    return {
        as_str(key, f"{field} key"): as_str(item, f"{field}[{key}]")
        for key, item in payload.items()
    }


def as_decimal_mapping(value: Any, field: str) -> dict[str, Decimal]:
    """Decode a mapping of string keys to decimal values."""

    payload = as_mapping(value, field)
    return {
        as_str(key, f"{field} key"): as_decimal(item, f"{field}[{key}]")
        for key, item in payload.items()
    }


def as_value_enum[EnumT: Enum](enum_cls: type[EnumT], value: Any, field: str) -> EnumT:
    """Decode a ``StrEnum`` member, which the encoder writes as its value."""

    try:
        return enum_cls(value)
    except ValueError as exc:
        members = ", ".join(str(member.value) for member in enum_cls)
        raise StateDecodeError(
            f"{field} is not a {enum_cls.__name__}: {value!r}; expected one of {members}"
        ) from exc


def as_named_enum[EnumT: Enum](enum_cls: type[EnumT], value: Any, field: str) -> EnumT:
    """Decode a plain ``Enum`` member, which the encoder writes as ``"Cls.NAME"``.

    Only that form is accepted. A bare member name would also be unambiguous, but
    accepting it would mean this decoder reads payloads the encoder never writes,
    which is how a format quietly acquires two dialects.
    """

    text = as_str(value, field)
    prefix = f"{enum_cls.__name__}."
    if not text.startswith(prefix):
        raise StateDecodeError(
            f"{field} is not a {enum_cls.__name__}: {value!r}; expected {prefix!r} followed "
            "by a member name"
        )
    name = text[len(prefix) :]
    member = enum_cls.__members__.get(name)
    if member is None:
        members = ", ".join(enum_cls.__members__)
        raise StateDecodeError(
            f"{field} names no {enum_cls.__name__} member: {name!r}; expected one of {members}"
        )
    return member


#: How a market order good for the day -- what every order was until v3.11 --
#: is written. What an upgrade step supplies for an order request or an order
#: whose payload predates :class:`~alphalab.common.order_terms.OrderTerms`.
MARKET_TERMS_PAYLOAD: Mapping[str, Any] = MappingProxyType(
    {
        "expire_at": None,
        "limit_price": None,
        "order_type": OrderType.MARKET.value,
        "stop_price": None,
        "time_in_force": TimeInForce.DAY.value,
    }
)


def as_order_terms(value: Any, field: str) -> OrderTerms:
    """Decode :class:`~alphalab.common.order_terms.OrderTerms`, refusing terms that do not hold.

    The terms are checked on construction -- a limit order names its limit --
    and a payload that fails the check is refused as undecodable, never
    repaired.
    """

    payload = as_mapping(value, field)
    raw_expiry = require(payload, "expire_at")
    try:
        return OrderTerms(
            order_type=as_value_enum(
                OrderType, require(payload, "order_type"), f"{field}.order_type"
            ),
            limit_price=as_optional_decimal(
                require(payload, "limit_price"), f"{field}.limit_price"
            ),
            stop_price=as_optional_decimal(require(payload, "stop_price"), f"{field}.stop_price"),
            time_in_force=as_value_enum(
                TimeInForce, require(payload, "time_in_force"), f"{field}.time_in_force"
            ),
            expire_at=None if raw_expiry is None else as_instant(raw_expiry, f"{field}.expire_at"),
            # Written only when an order names its venue (v4.3, ADR-0061).
            venue=None
            if payload.get("venue") is None
            else as_str(payload["venue"], f"{field}.venue"),
            # Written only when an order is an alternative to others (v4.4, ADR-0099).
            one_of=None
            if payload.get("one_of") is None
            else as_str(payload["one_of"], f"{field}.one_of"),
            # Written only when an order names how it is worked (v4.5, ADR-0126).
            algorithm=None
            if payload.get("algorithm") is None
            else as_str(payload["algorithm"], f"{field}.algorithm"),
        )
    except AlphaLabValidationError as exc:
        raise StateDecodeError(f"{field} are not valid order terms: {exc}") from exc
