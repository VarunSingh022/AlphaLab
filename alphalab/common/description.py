"""What an object says of itself: text that is the same in every process.

An object a run is configured with -- a fill policy, a cost model, a margin model -- may be a
researcher's own, of a class no payload can carry. So a payload names its type and keeps its
description, and whoever goes on with the run supplies the object again and is held to both.
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import fields, is_dataclass
from decimal import Decimal
from enum import Enum
from typing import Any

__all__ = ["describe", "type_named"]


def type_named(value: object) -> str:
    """The qualified name of ``value``'s type."""

    return f"{type(value).__module__}.{type(value).__qualname__}"


def describe(value: Any) -> str:
    """A deterministic description of a configuration object.

    A dataclass is written as its name and fields, recursively; a ``Decimal``
    as its exact text, an enum member by name, a primitive by ``repr``, a
    mapping or a set by its contents, and anything else by its qualified type
    name -- never by the default object ``repr``, which carries a memory address
    and so differs in every process.

    A mapping's entries and a set's members are written sorted by their own
    descriptions: two equal containers describe alike whatever order they were
    built in, and a set of strings, whose iteration order changes with the
    interpreter's hash seed, describes alike in every process. Until v4.0 a
    container was written by its type name alone, so a sizing model's per-asset
    volatilities or the sides a tax falls on did not reach the description that
    a restore compares and a run's identity records (ledger PER-009).
    """

    return _described(value, ())


def _described(value: Any, within: tuple[object, ...]) -> str:
    """:func:`describe`, of a ``value`` held by the objects ``within``, each found by ``is``.

    ``id`` raises an audit event, which a trial's worker and a capture count on not meeting.

    One that holds itself, by however many steps, is written ``...`` where it comes round, as
    Python writes a list in itself (v4.5, V45-F93). It raised ``RecursionError`` when a run that
    held one was saved, which said nothing of what or where.
    """

    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return f"{type(value).__qualname__}.{value.name}"
    if value is None or isinstance(value, bool | int | float | str):
        return repr(value)
    if any(value is held for held in within):
        return "..."
    inside = (*within, value)
    if is_dataclass(value) and not isinstance(value, type):
        body = ", ".join(
            f"{f.name}={_described(getattr(value, f.name), inside)}" for f in fields(value)
        )
        return f"{type(value).__qualname__}({body})"
    if isinstance(value, tuple | list):
        return "(" + ", ".join(_described(item, inside) for item in value) + ")"
    if isinstance(value, Mapping):
        entries = sorted(
            f"{_described(key, inside)}: {_described(item, inside)}" for key, item in value.items()
        )
        return "{" + ", ".join(entries) + "}"
    if isinstance(value, AbstractSet):
        return "{" + ", ".join(sorted(_described(item, inside) for item in value)) + "}"
    # A plain configuration class -- the commission and slippage models are
    # slotted classes, not dataclasses -- is written by its stored parameters,
    # so ``PercentageCommission(rate=0.001)`` and ``(rate=0.002)`` differ.
    stored = _stored(value)
    if stored:
        body = ", ".join(f"{name.lstrip('_')}={_described(item, inside)}" for name, item in stored)
        return f"{type(value).__qualname__}({body})"
    return f"{type(value).__module__}.{type(value).__qualname__}"


def _stored(value: Any) -> list[tuple[str, Any]]:
    """The attributes an object stores, by slot or in its ``__dict__``, in a fixed order."""

    names: list[str] = []
    for cls in reversed(type(value).__mro__):
        slots = cls.__dict__.get("__slots__", ())
        names.extend([slots] if isinstance(slots, str) else list(slots))
    stored = [(name, getattr(value, name)) for name in names if hasattr(value, name)]
    if hasattr(value, "__dict__"):
        stored.extend(sorted(vars(value).items()))
    return stored
