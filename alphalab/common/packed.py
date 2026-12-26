"""Entries kept as bytes once they have stopped changing (v4.4, ADR-0089).

Some of a run's state grows with everything it ever did and may never be
dropped: an execution report can arrive for any order the run placed -- late,
twice, or long after the order closed -- and is judged against the order and the
reports already booked. Kept as objects, one closed order costs a bounded run
about 2.6 kilobytes in the order book, the set of completed orders and the
reports, and a live session as much again in the venue's mirror; most of that is
the objects themselves, not what they say.

:func:`packed_map`, :func:`packed_set` and :func:`packed_log` give back the same
container with the entries that will not change again written as bytes, end to
end in one buffer, a map's and a set's found by their keys. **Nothing is dropped
and nothing is rounded**: a packed entry reads back as a value equal to the one
packed, of the same types, in the same place in the container's order. Whoever
reads a map, a set or a log cannot tell a packed one from another, except by how
much room it takes and by a packed value being built afresh each time it is read.

What is written
---------------
A :class:`Form` names the classes an entry is made of. A value is written by the
exact type of everything in it -- ``None``, ``bool``, ``int``, ``float``, an
:class:`~alphalab.common.instant.Instant`, ``str``, :class:`~decimal.Decimal`,
:class:`~uuid.UUID`, a ``tuple``, a ``dict`` or a read-only view of one, and a
dataclass the form names -- so an ``int`` where a ``float`` is usual reads back
an ``int``, an instant keeps its count of nanoseconds, and a decimal its trailing
zeros. Anything else -- an enum's member, a number of another library's, an
instance of a class the form does not name -- is kept as the object it is, and
that object is what reads back.

How it is read
--------------
The containers are immutable, and a packed one is a view, as
:class:`~alphalab.common.persistent_map.PersistentMap` is: the entries still kept
as they are, how many of the shared records it reads, and the records. An entry
kept as it is always comes first, so a record is read only by a view that no
longer keeps that entry. Records are only ever added to; a view that packs again
after another view of the same records did copies them first.

An entry packed into a later place than one that must stay as it is -- a closed
order after one still working -- leaves that one's place marked, so that the
container keeps its order, and the record is written there when it is packed in
its turn.

When
----
:func:`packing_due` says when packing again is worth it: once as many entries have
been kept as they are since the last time as were left then, and some more. Every
entry is therefore looked at a bounded number of times however long it stays as
it is, and packing costs each entry the same however many there are.

A packed container is made by those three functions and by nothing else: calling
its class makes the ordinary container, so what a caller builds from the type of
one a run holds is what it was before there were packed ones.
"""

from __future__ import annotations

import dataclasses
import struct
from array import array
from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Final, overload
from uuid import UUID

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import _reader
from alphalab.common.instant import Instant
from alphalab.common.persistent_map import _MISSING, PersistentMap, PersistentSet

__all__ = [
    "Form",
    "PackedLog",
    "PackedMap",
    "PackedSet",
    "changed_since",
    "kept_apart",
    "packed_count",
    "packed_log",
    "packed_map",
    "packed_set",
    "packing_due",
    "unpacked_values",
]

_new: Final = object.__new__

# What each value's first byte says it is, and that byte.
_NONE, _TRUE, _FALSE, _FLOAT, _INT, _DECIMAL, _UUID, _TEXT = range(8)
_ID_TEXT, _OBJECT, _TUPLE, _DICT, _VIEW, _RECORD, _INSTANT = range(8, 15)
_BYTE: Final = tuple(bytes((number,)) for number in range(256))
_NONE_, _TRUE_, _FALSE_, _INT_, _DECIMAL_, _UUID_, _TEXT_ = (
    _BYTE[tag] for tag in (_NONE, _TRUE, _FALSE, _INT, _DECIMAL, _UUID, _TEXT)
)
_ID_TEXT_, _OBJECT_, _TUPLE_, _DICT_, _VIEW_, _RECORD_, _INSTANT_ = (
    _BYTE[tag] for tag in (_ID_TEXT, _OBJECT, _TUPLE, _DICT, _VIEW, _RECORD, _INSTANT)
)

_pack_float: Final = struct.Struct("<Bd").pack
_read_float: Final = struct.Struct("<d").unpack_from
_wide: Final = struct.Struct("<BI")
#: A length or a number below this is one byte; one at or above it is this byte and four more.
_WIDE: Final = 0xFF
#: An identifier as text: thirty-six characters, sixteen bytes.
_ID_LENGTH: Final = 36
#: How many texts no form names as shared -- a mapping's names, what comes before an
#: identifier -- are shared all the same: they repeat, but nobody has said they do.
_UNNAMED_SHARED: Final = 256
#: What is kept of a key's hash.
_HASH_BITS: Final = 0xFFFF_FFFF


def _field_names(kind: type) -> tuple[str, ...]:
    """The fields ``kind``'s constructor takes, in order, and takes nothing but.

    Raises:
        TypeError: If it is not a dataclass built that way.
    """

    declared = dataclasses.fields(kind) if dataclasses.is_dataclass(kind) else ()
    if (
        not declared
        # An init-only variable is in the class's table and is not a field.
        or len(getattr(kind, "__dataclass_fields__", ())) != len(declared)
        or not all(item.init and not item.kw_only for item in declared)
    ):
        raise TypeError(f"{kind.__qualname__} is not a dataclass built from its fields in order")
    return tuple(item.name for item in declared)


@dataclass(frozen=True, slots=True)
class Form:
    """How one kind of entry is kept as bytes.

    Attributes:
        classes: The dataclasses an entry may be made of. An instance of any
            other class, a subclass of these included, is kept as it is.
        shared: The names of the fields whose text repeats from entry to entry
            -- an instrument, a venue, a currency -- each text kept once.
        key: The field of a map's values that holds the entry's key, which is
            then written once; ``None`` when no field does.

    Raises:
        TypeError: If a class is not a dataclass whose constructor takes its
            fields, in order, and nothing else.
    """

    classes: tuple[type, ...] = ()
    shared: frozenset[str] = frozenset()
    key: str | None = None

    def __post_init__(self) -> None:
        for kind in self.classes:
            _field_names(kind)


@dataclass(frozen=True, slots=True)
class _Fields:
    """Some of one class's fields, in order: how they are read, and which share their text."""

    read: Callable[[Any], tuple[Any, ...]]
    shared: tuple[bool, ...]


@dataclass(frozen=True, slots=True)
class _Plan:
    """How one class's instances are written."""

    every: _Fields
    #: Every field but the entry's key, and the key's place among them, or -1.
    but_key: _Fields
    key: int


def _plan(kind: type, form: Form) -> _Plan:
    def fields(names: tuple[str, ...]) -> _Fields:
        return _Fields(_reader(names), tuple(name in form.shared for name in names))

    names = _field_names(kind)
    key = names.index(form.key) if form.key in names else -1
    return _Plan(fields(names), fields(tuple(name for name in names if name != form.key)), key)


def _number(number: int) -> bytes:
    return _BYTE[number] if number < _WIDE else _wide.pack(_WIDE, number)


def _whole(number: int) -> bytes:
    """A whole number of any size, its length first.

    As bytes and not as digits, of which text allows a few thousand.
    """

    raw = number.to_bytes(number.bit_length() // 8 + 1, "big", signed=True)
    return _number(len(raw)) + raw


def _numbered(data: bytearray, at: int) -> tuple[int, int]:
    """The number written at ``at``, and where what follows it starts."""

    short = data[at]
    if short != _WIDE:
        return short, at + 1
    return _wide.unpack_from(data, at)[1], at + 5


def _id_text(raw: bytes | bytearray) -> str:
    text = raw.hex()
    return f"{text[:8]}-{text[8:12]}-{text[12:16]}-{text[16:20]}-{text[20:]}"


class _Packer:
    """Writes values as bytes and reads them back, what repeats kept once.

    A shared text, a class and an object kept as it is are written as a number,
    which stands for the thing itself here for as long as any record names it.
    What a value is written as says where it ends, and one value is always
    written alike, so two are the same exactly when their bytes are.
    """

    __slots__ = ("_numbers", "_objects", "_plans", "_texts", "_unnamed")

    def __init__(self, form: Form) -> None:
        self._plans = {kind: _plan(kind, form) for kind in form.classes}
        self._objects: list[Any] = []
        #: What each shared text is written as.
        self._texts: dict[str, bytes] = {}
        #: What each other object is, by its identity: two enums may have members
        #: that compare equal, to one another and to a text. An object is held
        #: here for good, so no other can come to have its identity.
        self._numbers: dict[int, bytes] = {}
        #: How many of the shared texts the form does not name as shared.
        self._unnamed = 0

    # -- writing ------------------------------------------------------------

    def pack(self, value: Any, out: list[bytes], shared: bool = False) -> None:
        """Append ``value``'s bytes to ``out``."""

        kind = type(value)
        if kind is Decimal:
            text = str(value).encode("ascii")
            out.append(_DECIMAL_ + _number(len(text)) + text)
        elif kind is str:
            out.append(self._shared(value) if shared else self._text(value))
        elif value is None:
            out.append(_NONE_)
        elif kind is float:
            out.append(_pack_float(_FLOAT, value))
        elif kind is UUID:
            out.append(_UUID_ + value.bytes)
        elif kind in self._plans:
            self.pack_record(value, out)
        elif kind is bool:
            out.append(_TRUE_ if value else _FALSE_)
        elif kind is int:
            out.append(_INT_ + _whole(value))
        elif kind is Instant:
            out.append(_INSTANT_ + _whole(value.nanoseconds))
        elif kind is tuple:
            out.append(_TUPLE_ + _number(len(value)))
            for item in value:
                self.pack(item, out)
        elif kind is dict or kind is MappingProxyType:
            out.append((_DICT_ if kind is dict else _VIEW_) + _number(len(value)))
            for name, item in value.items():
                known = self._repeated(name) if type(name) is str else None
                if known is None:
                    self.pack(name, out)
                else:
                    out.append(known)
                self.pack(item, out)
        else:
            out.append(self._object(value))

    def pack_record(self, value: Any, out: list[bytes], *, but_key: bool = False) -> None:
        """A dataclass the form names, field by field; without its entry's key if ``but_key``.

        Field by field as :meth:`pack` writes each, the kinds most fields are of
        written here: a call for each was half of what writing an order cost.
        """

        kind = type(value)
        plan = self._plans[kind]
        fields = plan.but_key if but_key else plan.every
        write, texts, numbers = out.append, self._texts, self._numbers
        write(_RECORD_ + self._object(kind))
        for item, shared in zip(fields.read(value), fields.shared, strict=True):
            kind = type(item)
            if kind is Decimal:
                text = str(item).encode("ascii")
                write(_DECIMAL_ + _number(len(text)) + text)
            elif item is None:
                write(_NONE_)
            elif kind is float:
                write(_pack_float(_FLOAT, item))
            elif shared and kind is str:
                write(texts.get(item) or self._shared(item))
            else:
                # An object kept as it is, seen before: an enum's member, mostly.
                write(known) if (known := numbers.get(id(item))) else self.pack(item, out)

    def names(self, value: Any) -> bool:
        """Whether ``value`` is written field by field, and not kept as it is."""

        return type(value) in self._plans

    def _object(self, value: object) -> bytes:
        written = self._numbers.get(id(value))
        if written is None:
            written = self._numbers[id(value)] = _OBJECT_ + _number(len(self._objects))
            self._objects.append(value)
        return written

    def _shared(self, text: str) -> bytes:
        written = self._texts.get(text)
        if written is None:
            written = self._texts[text] = _OBJECT_ + _number(len(self._objects))
            self._objects.append(text)
        return written

    def _repeated(self, text: str) -> bytes | None:
        """:meth:`_shared` for a text no form names as shared; ``None`` past a few hundred."""

        if text not in self._texts:
            if self._unnamed >= _UNNAMED_SHARED:
                return None
            self._unnamed += 1
        return self._shared(text)

    def _text(self, text: str) -> bytes:
        """``text``, an identifier at its end kept as the sixteen bytes it stands for."""

        if len(text) >= _ID_LENGTH:
            tail = text[-_ID_LENGTH:]
            try:
                raw = bytes.fromhex(tail.replace("-", ""))
            except ValueError:
                raw = b""
            if len(raw) == 16 and _id_text(raw) == tail:
                before = text[:-_ID_LENGTH].encode("utf-8", "surrogatepass")
                return _ID_TEXT_ + _number(len(before)) + before + raw
        written = text.encode("utf-8", "surrogatepass")
        return _TEXT_ + _number(len(written)) + written

    # -- reading ------------------------------------------------------------

    def read(self, data: bytearray, at: int) -> tuple[Any, int]:
        """The value written at ``at``, and where the one after it starts."""

        tag = data[at]
        at += 1
        if tag == _RECORD:
            return self.read_record(data, at - 1)
        if tag == _FLOAT:
            return _read_float(data, at)[0], at + 8
        if tag == _UUID:
            return UUID(bytes=bytes(data[at : at + 16])), at + 16
        if tag <= _FALSE:
            return (None if tag == _NONE else tag == _TRUE), at
        number, at = _numbered(data, at)
        if tag == _OBJECT:
            return self._objects[number], at
        if tag <= _ID_TEXT or tag == _INSTANT:
            end = at + number
            if tag in (_INT, _INSTANT):
                whole = int.from_bytes(data[at:end], "big", signed=True)
                return (whole if tag == _INT else Instant(nanoseconds=whole)), end
            text = data[at:end].decode("utf-8", "surrogatepass")
            if tag == _ID_TEXT:
                return text + _id_text(data[end : end + 16]), end + 16
            return (Decimal(text) if tag == _DECIMAL else text), end
        items: list[Any] = []
        for _ in range(number if tag == _TUPLE else 2 * number):
            item, at = self.read(data, at)
            items.append(item)
        if tag == _TUPLE:
            return tuple(items), at
        held = dict(zip(items[::2], items[1::2], strict=True))
        return (held if tag == _DICT else MappingProxyType(held)), at

    def read_record(self, data: bytearray, at: int, *key: Any) -> tuple[Any, int]:
        """The dataclass written at ``at``; ``key``, when given, is the field left out of it."""

        kind, at = self.read(data, at + 1)
        plan = self._plans[kind]
        values: list[Any] = []
        for _ in (plan.but_key if key else plan.every).shared:
            value, at = self.read(data, at)
            values.append(value)
        if key:
            values.insert(plan.key, key[0])
        return kind(*values), at


class _Records:
    """Packed entries, end to end in one buffer, each read by its position.

    Added to by the newest view of them alone, which :attr:`turn` tells: every
    older view reads no further than the records there were when it was made.
    """

    __slots__ = ("count", "data", "form", "packer", "starts", "turn")

    def __init__(self, form: Form) -> None:
        self.form = form
        self.packer = _Packer(form)
        self.data = bytearray()
        self.starts = array("Q")
        self.count = 0
        self.turn = 0

    def packed(self, value: Any) -> bytes:
        """What ``value`` is written as."""

        out: list[bytes] = []
        self.packer.pack(value, out)
        return b"".join(out)

    def add(self, record: bytes) -> None:
        start = len(self.data)
        self.data += record
        self.starts.append(start)
        self.count += 1

    def read(self, position: int) -> Any:
        return self.packer.read(self.data, self.starts[position])[0]

    def _copy_into(self, fresh: _Records, count: int) -> None:
        fresh.packer = self.packer
        fresh.data = bytearray(self.data)
        fresh.starts = self.starts[:count]
        fresh.count = count

    def copied(self, count: int) -> _Records:
        """The first ``count`` records, for another view to add to as its own."""

        fresh = _Records(self.form)
        self._copy_into(fresh, count)
        return fresh


#: How a keyed record starts: its place marked and nothing packed there, its
#: entry packed with the key left out of the value, or with the value whole.
_MARKED, _KEY_ONCE, _WHOLE = b"\0", b"\1", b"\2"


def _place(slots: array[int], held: int, hashed: int) -> None:
    """Put ``held`` in the first empty slot from where ``hashed`` says."""

    mask = len(slots) - 1
    slot = hashed & mask
    while slots[slot]:
        slot = (slot + 1) & mask
    slots[slot] = held


class _KeyedRecords(_Records):
    """Packed entries of a map, each found by its key.

    A record is a byte that says how its entry is written, the key, and the value.
    """

    __slots__ = ("hashes", "slots")

    def __init__(self, form: Form) -> None:
        super().__init__(form)
        #: The low bits of each record's key's hash, which is this process's own.
        self.hashes = array("I")
        #: Each record's position plus one, by its key's hash; zero is empty. An
        #: open-addressed table no more than half full: eight to sixteen bytes a
        #: record, where a ``dict`` of keys would hold an object for each.
        self.slots = array("I", bytes(64))

    def entry(self, key: Any, value: Any) -> bytes:
        """What an entry is written as, its key once when the form's field holds it."""

        packer = self.packer
        out = [_WHOLE]
        packer.pack(key, out)
        named = self.form.key
        if named is not None and packer.names(value):
            held = getattr(value, named, _MISSING)
            if type(held) is type(key) and held == key:
                out[0] = _KEY_ONCE
                packer.pack_record(value, out, but_key=True)
                return b"".join(out)
        packer.pack(value, out)
        return b"".join(out)

    def mark(self, key: Any) -> bytes:
        """What marks the place of ``key``'s entry."""

        return _MARKED + self.packed(key)

    def find(self, key: Any) -> int:
        """The position of the record with this key, or ``-1``.

        Raises:
            TypeError: If ``key`` cannot be hashed, as a ``dict`` does.
        """

        hashed = hash(key) & _HASH_BITS
        slots = self.slots
        mask = len(slots) - 1
        slot = hashed & mask
        while held := slots[slot]:
            if self.hashes[held - 1] == hashed and self.key(held - 1) == key:
                return held - 1
            slot = (slot + 1) & mask
        return -1

    def written(self, position: int) -> bool:
        """Whether the entry at ``position`` is packed, and not only its place marked."""

        return self.data[self.starts[position]] != 0

    def key(self, position: int) -> Any:
        return self.packer.read(self.data, self.starts[position] + 1)[0]

    def item(self, position: int) -> tuple[Any, Any]:
        """The key and the value packed at ``position``."""

        start = self.starts[position]
        key, at = self.packer.read(self.data, start + 1)
        if self.data[start] == _KEY_ONCE[0]:
            return key, self.packer.read_record(self.data, at, key)[0]
        return key, self.packer.read(self.data, at)[0]

    def holds(self, position: int, record: bytes) -> bool:
        """Whether what is written at ``position`` is ``record``."""

        return self.data.startswith(record, self.starts[position])

    def add_keyed(self, key: Any, record: bytes) -> None:
        """Add ``key``'s entry, or the mark of its place, after every other."""

        if 2 * (self.count + 1) > len(self.slots):
            self._index(2 * len(self.slots))
        hashed = hash(key) & _HASH_BITS
        self.add(record)
        self.hashes.append(hashed)
        _place(self.slots, self.count, hashed)

    def rewrite(self, position: int, record: bytes) -> None:
        """Pack the entry whose place is marked, or mark the place of one kept as it is again."""

        start = len(self.data)
        self.data += record
        self.starts[position] = start

    def _index(self, size: int) -> None:
        """Make the table again, of ``size``, and use it only once it is whole."""

        slots = array("I", bytes(4 * size))
        for position, hashed in enumerate(self.hashes):
            _place(slots, position + 1, hashed)
        self.slots = slots

    def copied(self, count: int) -> _KeyedRecords:
        fresh = _KeyedRecords(self.form)
        self._copy_into(fresh, count)
        fresh.hashes = self.hashes[:count]
        fresh._index(len(self.slots))
        return fresh


class _Share[R: _Records]:
    """What a view reads of the records it shares with the views written from it."""

    __slots__ = ("count", "left", "records", "turn")

    def __init__(self, records: R, left: int = 0) -> None:
        self.records = records
        #: How many of the records there were when they were packed.
        self.count = records.count
        #: The records' turn then: another by now, and another view has added to them.
        self.turn = records.turn
        #: How many entries were left as they are.
        self.left = left


class PackedMap[K: Hashable, V](PersistentMap[K, V]):
    """A :class:`~alphalab.common.persistent_map.PersistentMap` with entries kept as bytes.

    Made by :func:`packed_map`. Every operation answers what it would on the map
    packed. Removing an entry that has a place among the records, which a run's
    state never does, gives back an ordinary map.
    """

    __slots__ = ("_kept", "_share")

    #: The entries kept as they are: those not to be packed, and those written since.
    _kept: PersistentMap[K, V]
    _share: _Share[_KeyedRecords]

    def __new__(cls, items: Mapping[K, V] | Iterable[tuple[K, V]] = ()) -> Any:
        """An ordinary map of ``items``: what calling the type of a run's map has always made."""

        return PersistentMap(items)

    def _find(self, key: Any) -> int:
        """The position of ``key`` among the records this view reads, or ``-1``.

        A place marked and not written is one of an entry this view keeps as it
        is, which whoever asks has looked for first.
        """

        share = self._share
        position = share.records.find(key)
        return position if position < share.count else -1

    def __getitem__(self, key: K) -> V:
        value: Any = self._kept.get(key, _MISSING)
        if value is _MISSING:
            position = self._find(key)
            if position < 0:
                raise KeyError(key)
            value = self._share.records.item(position)[1]
        found: V = value
        return found

    def get(self, key: K, default: Any = None) -> Any:
        """``self[key]``, or ``default`` when the key is absent."""

        value: Any = self._kept.get(key, _MISSING)
        if value is not _MISSING:
            return value
        position = self._find(key)
        return default if position < 0 else self._share.records.item(position)[1]

    def __contains__(self, key: object) -> bool:
        if key in self._kept:
            return True
        try:
            return self._find(key) >= 0
        except TypeError:  # unhashable key
            return False

    def __iter__(self) -> Iterator[K]:
        return self._keys()

    def _keys(self, start: int = 0) -> Iterator[K]:
        """Every key in the map's order, from the place ``start``."""

        for position in range(start, self._share.count):
            key: K = self._share.records.key(position)
            yield key
        yield from (key for key in self._kept if self._find(key) < 0)

    def _iter_items(self) -> Iterator[tuple[K, V]]:
        kept, records = self._kept, self._share.records
        for position in range(self._share.count):
            key = records.key(position)
            value: Any = kept.get(key, _MISSING)
            yield records.item(position) if value is _MISSING else (key, value)
        for key, value in kept.items():
            if self._find(key) < 0:
                yield key, value

    def set(self, key: K, value: V) -> PackedMap[K, V]:
        """Return a new map with ``key`` bound to ``value``."""

        before = self._kept
        kept = before.set(key, value)
        new = kept._size > before._size and self._find(key) < 0
        return self._with(kept, self._size + new)

    def delete(self, key: K) -> PersistentMap[K, V]:
        """Return a new map without ``key``. Raises ``KeyError`` if absent."""

        if self._find(key) < 0:
            return self._with(self._kept.delete(key), self._size - 1)
        return PersistentMap(self.items()).delete(key)

    def _with(self, kept: PersistentMap[K, V], size: int) -> PackedMap[K, V]:
        view: PackedMap[K, V] = _new(PackedMap)
        view._kept = kept
        view._share = self._share
        view._size = size
        return view

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled as the ordinary map it equals."""

        return PersistentMap, (tuple(self.items()),)


class PackedSet[T: Hashable](PersistentSet[T]):
    """A :class:`~alphalab.common.persistent_map.PersistentSet` with members kept as bytes.

    Made by :func:`packed_set`.
    """

    __slots__ = ()

    _members: PackedMap[T, None]

    def __new__(cls, members: Iterable[T] = ()) -> Any:
        """An ordinary set of ``members``, which is what ``|``, ``&`` and ``-`` make too."""

        return PersistentSet(members)

    def add(self, member: T) -> PersistentSet[T]:
        """Return a new set containing ``member``."""

        members = self._members
        if member in members:
            return self
        return PackedSet._wrap(members._with(members._kept.set(member, None), members._size + 1))

    def discard(self, member: T) -> PersistentSet[T]:
        """Return a new set without ``member``; a no-op if it is absent."""

        if member not in self._members:
            return self
        left = self._members.delete(member)
        return (PackedSet if type(left) is PackedMap else PersistentSet)._wrap(left)

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled as the ordinary set it equals."""

        return PersistentSet, (tuple(self),)


class PackedLog[T](AppendOnlyLog[T]):
    """An :class:`~alphalab.common.append_log.AppendOnlyLog` with its older entries kept as bytes.

    Made by :func:`packed_log`.
    """

    __slots__ = ("_share", "_tail")

    _share: _Share[_Records]
    #: The entries after the packed ones, as they are.
    _tail: AppendOnlyLog[T]

    def __new__(cls, items: Iterable[T] = ()) -> Any:
        """An ordinary log of ``items``, which :meth:`restored` puts back too."""

        return AppendOnlyLog(items)

    @property
    def dropped(self) -> int:
        """How many entries this log's history held before its first and no longer keeps."""

        return self._tail.dropped

    def append(self, item: T) -> PackedLog[T]:
        """Return a new log with ``item`` appended."""

        return self._with(self._tail.append(item))

    def extend(self, items: Iterable[T]) -> PackedLog[T]:
        """Return a new log with every element of ``items`` appended in order."""

        tail = self._tail.extend(items)
        return self if tail is self._tail else self._with(tail)

    def retain_last(self, count: int) -> AppendOnlyLog[T]:
        """This log with only its newest ``count`` entries; the rest are counted as dropped."""

        # The check on ``count`` is the tail's own.
        tail = self._tail.retain_last(count)
        excess = len(self) - count
        if excess <= 0:
            return self
        return AppendOnlyLog.restored(
            tail if count <= len(tail) else self[excess:], self.dropped + excess
        )

    def _with(self, tail: AppendOnlyLog[T]) -> PackedLog[T]:
        log: PackedLog[T] = _new(PackedLog)
        log._share = self._share
        log._tail = tail
        return log

    def to_tuple(self) -> tuple[T, ...]:
        """Return the log's elements as a plain tuple."""

        return tuple(self)

    def __len__(self) -> int:
        return self._share.count + len(self._tail)

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[T, ...]: ...

    def __getitem__(self, index: int | slice) -> T | tuple[T, ...]:
        if isinstance(index, slice):
            return tuple(self[position] for position in range(*index.indices(len(self))))
        position = index + len(self) if index < 0 else index
        if not 0 <= position < len(self):
            raise IndexError("AppendOnlyLog index out of range")
        if position >= self._share.count:
            return self._tail[position - self._share.count]
        packed: T = self._share.records.read(position)
        return packed

    def __iter__(self) -> Iterator[T]:
        """Iterate this view's elements, in order."""

        for position in range(self._share.count):
            yield self._share.records.read(position)
        yield from self._tail

    def __reversed__(self) -> Iterator[T]:
        """Iterate this view's elements, newest first."""

        yield from reversed(self._tail)
        for position in reversed(range(self._share.count)):
            yield self._share.records.read(position)

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled as the ordinary log it equals."""

        return AppendOnlyLog.restored, (self.to_tuple(), self.dropped)


type _Container = PersistentMap[Any, Any] | PersistentSet[Any] | AppendOnlyLog[Any]


def packed_count(entries: _Container) -> int:
    """How many of ``entries`` are kept as bytes."""

    held = entries._members if isinstance(entries, PersistentSet) else entries
    if isinstance(held, PackedMap):
        return held._size - held._kept._size
    return held._share.count if isinstance(held, PackedLog) else 0


def packing_due(entries: _Container, after: int) -> bool:
    """Whether to pack ``entries``: more than ``after`` are kept as they are that were not before.

    Of a map that was packed before, that many and as many again as were left as
    they are then: an entry that stays so, for however long, is looked at a
    bounded number of times.
    """

    asked: Any = entries
    kind = type(asked)
    # By their very types, which none is made a subclass of: a run asks this of
    # each of them on every record.
    if kind is PackedSet or kind is PackedMap:
        held = asked._members if kind is PackedSet else asked
        kept: int = held._kept._size
        left: int = held._share.left
        return kept > 2 * left + after
    return len(asked._tail if kind is PackedLog else asked) > after


def _everything(key: Any, value: Any) -> bool:
    return True


def packed_map[K: Hashable, V](
    entries: PersistentMap[K, V], form: Form, settled: Callable[[K, V], bool] = _everything
) -> PackedMap[K, V]:
    """``entries``, with every one that ``settled`` accepts kept as bytes: an equal map.

    In the same order. What ``settled`` is asked is whether an entry will change
    again; one that does is kept as it is from then on, in its place. A map packed
    before keeps the form it was packed with. A key must equal what it reads back
    as, which only a number that is not equal to itself does not.
    """

    if isinstance(entries, PackedMap):
        kept, records = entries._kept, entries._share.records
        if entries._share.turn != records.turn:
            # Another view of these records has added to them since.
            records = records.copied(entries._share.count)
            for key in kept:
                position = records.find(key)
                if position >= 0 and records.written(position):
                    records.rewrite(position, records.mark(key))
    else:
        kept, records = entries, _KeyedRecords(form)
    # Each entry kept as it is: its place among the records or -1, and what it is
    # written as when it is to be packed.
    held: list[tuple[K, V, int, bytes | None]] = []
    last = -1
    for index, (key, value) in enumerate(kept.items()):
        position = records.find(key)
        # One packed once and written over since: its record is an older view's.
        over = position >= 0 and records.written(position)
        record = None if over or not settled(key, value) else records.entry(key, value)
        if record is not None:
            last = index
        held.append((key, value, position, record))
    # From here on no other view may add to the records without copying them:
    # said first, so that packing cut short leaves nothing a view could read.
    records.turn += 1
    for index, (key, _, position, record) in enumerate(held):
        if position >= 0:
            if record is not None:
                records.rewrite(position, record)
        elif index <= last:
            records.add_keyed(key, records.mark(key) if record is None else record)
    view: PackedMap[K, V] = _new(PackedMap)
    view._kept = PersistentMap((key, value) for key, value, _, record in held if record is None)
    view._share = _Share(records, view._kept._size)
    view._size = entries._size
    return view


def packed_set[T: Hashable](members: PersistentSet[T], form: Form) -> PackedSet[T]:
    """``members``, every one kept as bytes: an equal set, in the same order."""

    packed: PackedSet[T] = _new(PackedSet)
    packed._members = packed_map(members._members, form)
    return packed


def packed_log[T](entries: AppendOnlyLog[T], form: Form) -> PackedLog[T]:
    """``entries``, every one kept as bytes: an equal log."""

    if isinstance(entries, PackedLog):
        records, tail = entries._share.records, entries._tail
        if entries._share.turn != records.turn:
            records = records.copied(entries._share.count)
    else:
        records, tail = _Records(form), entries
    records.turn += 1
    for value in tail:
        records.add(records.packed(value))
    log: PackedLog[T] = _new(PackedLog)
    log._share = _Share(records)
    log._tail = AppendOnlyLog.restored((), tail.dropped)
    return log


def kept_apart[K: Hashable, V](entries: PersistentMap[K, V]) -> PersistentMap[K, V]:
    """The entries of ``entries`` not kept as bytes: every one written since they were packed."""

    return entries._kept if isinstance(entries, PackedMap) else entries


def unpacked_values[V](entries: PersistentMap[Any, V]) -> Iterator[V]:
    """The values of ``entries`` not kept as bytes, in the map's order.

    Every value of a map none of whose entries is packed.
    """

    if not isinstance(entries, PackedMap):
        yield from entries.values()
        return
    placed: dict[int, V] = {}
    after: list[V] = []
    for key, value in entries._kept.items():
        position = entries._find(key)
        if position < 0:
            after.append(value)
        else:
            placed[position] = value
    for position in sorted(placed):
        yield placed[position]
    yield from after


def _replaced(before: PersistentMap[Any, Any], now: PersistentMap[Any, Any], key: Any) -> bool:
    """Whether ``now`` holds another value for ``key`` than ``before``, both holding one."""

    held = (before._kept if isinstance(before, PackedMap) else before).get(key, _MISSING)
    value = (now._kept if isinstance(now, PackedMap) else now).get(key, _MISSING)
    if held is not _MISSING and value is not _MISSING:
        return value is not held
    packed, kept = (before, value) if held is _MISSING else (now, held)
    assert isinstance(packed, PackedMap)
    if kept is _MISSING:
        # Bytes in both: the same record, or two, of which one is read back.
        if isinstance(now, PackedMap) and now._share.records is packed._share.records:
            return False
        kept = now[key]
    records = packed._share.records
    return not records.holds(packed._find(key), records.entry(key, kept))


def changed_since[K: Hashable, V](
    before: PersistentMap[K, V], now: PersistentMap[K, V]
) -> list[tuple[K, V]] | None:
    """The entries of ``now`` added or replaced since ``before``, in order.

    ``None`` when an entry ``before`` held is gone or has moved: a reader merging
    by key would then put it in the wrong place. A value that both keep as it is
    was replaced if it is another object; one that either keeps as bytes, if it
    is written as others.

    What both read from the same records is not looked at, so a map is compared
    with itself at an earlier record by the entries that either keeps as they
    are and those packed between.
    """

    if len(now) < len(before):
        return None
    changed: list[tuple[K, V]] = []
    if not isinstance(before, PackedMap) and not isinstance(now, PackedMap):
        entries = iter(now.items())
        for (held_key, held), (key, value) in zip(before.items(), entries, strict=False):
            if key is not held_key and key != held_key:
                return None
            if value is not held:
                changed.append((key, value))
        changed.extend(entries)
        return changed
    earlier, later = iter(before), iter(now)
    if (
        isinstance(before, PackedMap)
        and isinstance(now, PackedMap)
        and now._share.records is before._share.records
        and now._share.turn >= before._share.turn
    ):
        # ``now`` was packed from a view that had, up to this place, every record
        # ``before`` reads: one that packs after another did copies them.
        shared = before._share.count
        places = {view._find(key) for view in (before, now) for key in view._kept}
        for position in sorted(place for place in places if 0 <= place < shared):
            placed: K = now._share.records.key(position)
            if _replaced(before, now, placed):
                changed.append((placed, now[placed]))
        earlier, later = before._keys(shared), now._keys(shared)
    for held_key in earlier:
        key = next(later)
        if key != held_key:
            return None
        if _replaced(before, now, key):
            changed.append((key, now[key]))
    changed.extend((key, now[key]) for key in later)
    return changed
