"""Strongly typed identifiers for OMS entities."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Final

from alphalab.common.evolve import slot_init
from alphalab.common.ids import new_id


@slot_init
@dataclass(frozen=True)
class OrderId:
    """Typed UUID-backed identifier for an Order.

    Its hash is computed once, at construction, and is the value the generated
    dataclass hash always had -- ``hash((value,))`` -- so every set and mapping
    keyed by order ids iterates exactly as before. Computing it on every lookup
    took three Python-level calls, and an OMS transition looks an order id up
    about twenty-five times (ledger PRF-006).

    Its text -- ``str(value)`` -- is kept once written (:func:`order_text`): the
    pipeline wrote it from the UUID three times an order, about 0.4
    microseconds each (v4.3, WS-15, TD-139). It is not a field: equality,
    hashing, ``repr``, pickling and every serialized form read ``value``
    alone, as before.
    """

    __slots__ = ("_hash", "_text", "value")

    value: uuid.UUID

    def __post_init__(self) -> None:
        _set_hash(self, hash((self.value,)))
        # Not written yet, and said: to look for a slot nothing has set raises an
        # error to find that out, which costs as much as writing the text (v4.4).
        _set_text(self, None)

    def __hash__(self) -> int:
        return self._hash  # type: ignore[attr-defined,no-any-return]

    def __reduce__(self) -> tuple[type[OrderId], tuple[uuid.UUID]]:
        return (OrderId, (self.value,))

    @classmethod
    def generate(cls) -> OrderId:
        """Generates a new, unique OrderId.

        Draws from the ambient identifier source, so an OrderId minted inside
        ``use_id_source`` is reproducible (see :mod:`alphalab.common.ids`).
        """
        return cls(uuid.UUID(str(new_id())))


#: What each id keeps beside its value, written by its slot: the class is frozen.
_set_hash: Final = OrderId.__dict__["_hash"].__set__
_set_text: Final = OrderId.__dict__["_text"].__set__


def order_text(order_id: OrderId) -> str:
    """``str(order_id.value)``, written once for each id and kept (v4.3, WS-15, TD-139)."""

    text: str | None
    try:
        text = order_id._text  # type: ignore[attr-defined]
    except AttributeError:  # one made without its constructor
        text = None
    if text is None:
        text = str(order_id.value)
        _set_text(order_id, text)
    return text
