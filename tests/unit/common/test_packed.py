"""Unit tests for entries kept as bytes (ADR-0089).

A packed container has to be the container it was made from in everything but the
room it takes, for every view of it still held. Most of these tests therefore
say nothing about bytes: they drive a packed container and an ordinary one
through the same operations and hold every version of the two to one another.
"""

from __future__ import annotations

import copy
import pickle
import random
import struct
from collections.abc import Callable, Hashable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import InitVar, dataclass, field, fields, is_dataclass
from decimal import Decimal
from enum import Enum, StrEnum
from types import MappingProxyType
from typing import Any
from uuid import UUID

import pytest

from alphalab.common.append_log import AppendOnlyLog, _since
from alphalab.common.instant import Instant
from alphalab.common.packed import (
    Form,
    PackedLog,
    PackedMap,
    PackedSet,
    _KeyedRecords,
    _Packer,
    changed_since,
    kept_apart,
    packed_count,
    packed_log,
    packed_map,
    packed_set,
    packing_due,
    unpacked_values,
)
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.common.serialization import to_serializable
from alphalab.oms.ids import OrderId


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


class Word(StrEnum):
    RED = "red"


class Price(Decimal):
    """A number that is not exactly a Decimal."""


class Text(str):
    __slots__ = ()


@dataclass(frozen=True, slots=True)
class Leg:
    price: Decimal | None
    size: Any


@dataclass(frozen=True)
class Entry:
    name: str
    venue: str = "X"
    legs: tuple[Leg, ...] = ()
    notes: Mapping[Any, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SpecialEntry(Entry):
    pass


FORM = Form((Entry, Leg, OrderId), frozenset({"venue"}), "name")

_ID = "0b9c8a51-3f0e-4c55-8a6d-6f2f7f0a1c2d"

VALUES: tuple[Any, ...] = (
    None,
    True,
    False,
    0,
    1,
    -1,
    255,
    -(2**63),
    2**40_000 + 1,
    0.0,
    -0.0,
    0.1,
    float("inf"),
    # Two numbers that are not a number, told apart by their bits alone.
    struct.unpack("<d", struct.pack("<Q", 0x7FF8000000000000))[0],
    struct.unpack("<d", struct.pack("<Q", 0xFFF800000000BEEF))[0],
    # Counts of nanoseconds no float is, a whole second one is, and one before the epoch (ADR-0092).
    Instant(nanoseconds=1_766_710_000_123_456_789),
    Instant(nanoseconds=1_766_710_000_000_000_000),
    Instant(nanoseconds=-1),
    Decimal("1.50"),
    Decimal("-0.00"),
    Decimal("1E+400"),
    Decimal("NaN123"),
    Decimal("sNaN"),
    Decimal("-Infinity"),
    Decimal("0." + "1" * 300),
    "",
    "text",
    "naïve 数",
    "\ud800 alone",
    "a" * 254,
    "a" * 255,
    "a" * 70_000,
    # An identifier, one with something before it, and three texts that only look like one.
    _ID,
    f"parent/{_ID}",
    _ID.upper(),
    _ID.replace("-", ""),
    "g" + _ID[1:],
    UUID(_ID),
    (),
    (1, 1.0, True, "1", Decimal(1)),
    tuple(range(300)),
    ((), ((None,),)),
    {},
    {"b": 1, "a": 2, 3: Decimal("3.0"), (4, "x"): {"deep": ()}},
    {f"name-{index}": index for index in range(600)},
    MappingProxyType({"b": 1, "a": {"c": MappingProxyType({})}}),
    Colour.BLUE,
    Word.RED,
    Leg(None, 5),
    Leg(Decimal("1.10"), 5.0),
    Entry("a", legs=(Leg(Decimal(1), 1), Leg(None, _ID)), notes={"why": Colour.RED}),
    OrderId(UUID(_ID)),
)


def _exact(value: Any) -> Any:
    """What ``value`` is, equal for two only when they are the same in every part and type."""

    kind = type(value)
    if kind is float:
        return kind, struct.pack("<d", value)
    if kind is Decimal:
        return kind, value.as_tuple()
    if kind is Instant:
        return kind, value.nanoseconds
    if kind is tuple:
        return kind, [_exact(item) for item in value]
    if kind is dict or kind is MappingProxyType:
        return kind, [(_exact(name), _exact(item)) for name, item in value.items()]
    if is_dataclass(value):
        return kind, [_exact(getattr(value, item.name)) for item in fields(value)]
    return kind, value


# ---------------------------------------------------------------------------
# What is written reads back
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", VALUES, ids=lambda value: type(value).__name__)
def test_a_value_reads_back_as_what_it_was(value: Any) -> None:
    """The same type, the same bits, the same trailing zeros, in the same order."""

    held = packed_map(PersistentMap({"k": value, "after": 1}), FORM)
    log = packed_log(AppendOnlyLog((value, 1)), FORM)

    assert packed_count(held) == packed_count(log) == 2
    assert _exact(held["k"]) == _exact(held.get("k")) == _exact(value)
    assert _exact(log[0]) == _exact(value)
    # What follows it is read from where it ends.
    assert held["after"] == log[1] == 1


def _is_a_key(value: Any) -> bool:
    """Whether a dictionary finds an entry by another value equal to ``value``."""

    try:
        return isinstance(hash(value), int) and bool(value == value)
    except TypeError:
        return False


@pytest.mark.parametrize(
    "key", [value for value in VALUES if _is_a_key(value)], ids=lambda key: type(key).__name__
)
def test_a_key_is_found_and_reads_back_as_what_it_was(key: Hashable) -> None:
    held = packed_map(PersistentMap([("before", 0), (key, "found")]), FORM)
    members = packed_set(PersistentSet(("before", key)), FORM)

    assert held[key] == "found"
    assert key in held
    assert key in members
    assert [_exact(name) for name in held] == [_exact("before"), _exact(key)]
    assert [_exact(name) for name in members] == [_exact("before"), _exact(key)]


@pytest.mark.parametrize(
    "value",
    [Text("red"), Price("1.10"), [1, 2], {1, 2}, SpecialEntry("a"), Colour.RED, Word.RED, object()],
    ids=lambda value: type(value).__name__,
)
def test_what_has_no_byte_form_is_kept_as_the_object_it_is(value: Any) -> None:
    held = packed_map(PersistentMap({"k": value, "in": (value,)}), FORM)

    assert held["k"] is value
    assert held["in"][0] is value


def test_members_that_compare_equal_are_not_taken_for_one_another() -> None:
    """``Word.RED == "red" == Text("red")``, and each reads back as itself."""

    values: tuple[Any, ...] = (Word.RED, "red", Text("red"), Entry("n", venue="red"), Word.RED)
    log = packed_log(AppendOnlyLog(values), FORM)

    assert [type(item) for item in log] == [Word, str, Text, Entry, Word]
    assert type(log[3].venue) is str


def test_a_text_the_form_shares_is_one_text() -> None:
    entries = AppendOnlyLog(Entry(str(index), venue=f"venue-{index % 300}") for index in range(900))
    log = packed_log(entries, FORM)

    # Past the first 255 a text's number takes more than a byte.
    assert [entry.venue for entry in log] == [f"venue-{index % 300}" for index in range(900)]
    assert log[299].venue is log[599].venue is log[899].venue


def test_a_mappings_names_are_shared_until_there_are_a_few_hundred() -> None:
    """Nobody has said that they repeat, and what is shared is kept as long as the records are."""

    notes = [{f"name-{index}": index, "every": None} for index in range(2_000)]
    log = packed_log(AppendOnlyLog(notes), FORM)

    assert list(log) == notes
    assert len(log._share.records.packer._objects) < 300


def test_the_entrys_key_is_the_values_own_only_where_the_two_are_one() -> None:
    """Written once when the value holds it, and never read back as the other's."""

    entries: PersistentMap[Any, Any] = PersistentMap(
        [("a", Entry("a")), ("b", Entry("other")), (1, Entry(1)), (2, Entry(2.0))]  # type: ignore[arg-type]
    )
    held = packed_map(entries, FORM)

    assert [(_exact(key), _exact(value)) for key, value in held.items()] == [
        (_exact(key), _exact(value)) for key, value in entries.items()
    ]
    records = held._share.records
    sizes = [end - start for start, end in zip(records.starts, records.starts[1:], strict=False)]
    assert sizes[0] < sizes[1] - len("other")


@dataclass
class KeywordOnly:
    name: str = field(kw_only=True)


@dataclass
class Computed:
    name: str
    size: int = field(init=False, default=0)


@dataclass
class WithSetup:
    name: str
    given: InitVar[int]


@dataclass
class Empty:
    pass


@pytest.mark.parametrize("kind", [KeywordOnly, Computed, WithSetup, Empty, str])
def test_a_class_its_fields_do_not_build_is_refused(kind: type) -> None:
    with pytest.raises(TypeError, match="not a dataclass built from its fields in order"):
        Form((Entry, kind))


# ---------------------------------------------------------------------------
# Every view reads as an ordinary container of its version
# ---------------------------------------------------------------------------


def _id_key(index: int) -> Hashable:
    return OrderId(UUID(int=index))


def _one_hash(index: int) -> Hashable:
    """Keys whose hashes agree in every bit that is kept of them."""

    return index * 2**32 + 7


KEYS = pytest.mark.parametrize("key_of", [str, _id_key, _one_hash])


def _maps(
    seed: int, key_of: Callable[[int], Hashable], steps: int = 220
) -> list[tuple[PersistentMap[Any, Any], dict[Any, Any]]]:
    """Views written, packed, deleted from and branched at random, each with its ``dict``."""

    rng = random.Random(seed)
    views: list[tuple[PersistentMap[Any, Any], dict[Any, Any]]] = [(PersistentMap(), {})]
    for step in range(steps):
        view, model = views[-1] if rng.random() < 0.85 else rng.choice(views)
        key = key_of(rng.randrange(30))
        action = rng.random()
        if action < 0.55:
            value = Entry(str(step)) if step % 2 else step
            view, model = view.set(key, value), {**model, key: value}
        elif action < 0.63:
            if key in model:
                view, model = view.delete(key), {k: v for k, v in model.items() if k != key}
            else:
                with pytest.raises(KeyError):
                    view.delete(key)
        else:
            waiting = {key_of(rng.randrange(30)) for _ in range(rng.choice((0, 0, 3, 40)))}
            view = packed_map(view, FORM, lambda key, _, waiting=waiting: key not in waiting)  # type: ignore[misc]
        views.append((view, model))
    return views


def _assert_reads_as(
    view: PersistentMap[Any, Any], model: dict[Any, Any], key_of: Callable[[int], Hashable]
) -> None:
    assert list(view.items()) == list(model.items())
    assert list(view) == list(view.keys()) == list(model)
    assert list(view.values()) == list(model.values())
    assert len(view) == len(model)
    assert view == model
    assert view.to_dict() == model
    assert repr(view) == repr(PersistentMap(model))
    for index in range(31):
        key = key_of(index)
        assert (key in view) is (key in model)
        assert view.get(key, "absent") == model.get(key, "absent")
        if key in model:
            assert view[key] == model[key]
        else:
            with pytest.raises(KeyError):
                view[key]


@KEYS
@pytest.mark.parametrize("seed", range(4))
def test_every_view_of_a_packed_map_reads_as_the_dict_of_its_version(
    seed: int, key_of: Callable[[int], Hashable]
) -> None:
    views = _maps(seed, key_of)

    assert sum(packed_count(view) > 0 for view, _ in views) > len(views) // 3
    for view, model in views:
        _assert_reads_as(view, model, key_of)


@pytest.mark.parametrize("seed", range(6))
def test_every_view_of_a_packed_set_reads_as_the_members_of_its_version(seed: int) -> None:
    rng = random.Random(seed)
    views: list[tuple[PersistentSet[int], list[int]]] = [(PersistentSet(), [])]
    for _ in range(250):
        view, model = views[-1] if rng.random() < 0.85 else rng.choice(views)
        member = rng.randrange(30)
        action = rng.random()
        if action < 0.6:
            view = view.add(member)
            model = model if member in model else [*model, member]
        elif action < 0.7:
            view = view.discard(member)
            model = [held for held in model if held != member]
        else:
            view = packed_set(view, Form())
        views.append((view, model))

    assert sum(packed_count(view) > 0 for view, _ in views) > len(views) // 3
    for view, model in views:
        assert list(view) == model
        assert len(view) == len(model)
        members: AbstractSet[int] = frozenset(model)
        assert view == members
        assert members == view
        assert [member in view for member in range(31)] == [m in model for m in range(31)]
        assert repr(view) == repr(PersistentSet(model))


@pytest.mark.parametrize("seed", range(6))
def test_every_view_of_a_packed_log_reads_as_the_entries_of_its_version(seed: int) -> None:
    rng = random.Random(seed)
    views: list[tuple[AppendOnlyLog[Any], AppendOnlyLog[Any]]] = [
        (AppendOnlyLog(), AppendOnlyLog())
    ]
    for step in range(200):
        view, plain = views[-1] if rng.random() < 0.85 else rng.choice(views)
        action = rng.random()
        if action < 0.5:
            view, plain = view.append(step), plain.append(step)
        elif action < 0.65:
            added = [step + part / 8 for part in range(rng.randrange(4))]
            view, plain = view.extend(added), plain.extend(added)
        elif action < 0.75:
            keep = rng.randrange(25)
            view, plain = view.retain_last(keep), plain.retain_last(keep)
        else:
            view = packed_log(view, Form())
        views.append((view, plain))

    assert sum(packed_count(view) > 0 for view, _ in views) > len(views) // 3
    for view, plain in views:
        entries = plain.to_tuple()
        assert view == plain
        assert plain == view
        assert hash(view) == hash(plain)
        assert view.to_tuple() == tuple(view) == entries
        assert tuple(reversed(view)) == entries[::-1]
        assert (len(view), view.dropped) == (len(plain), plain.dropped)
        for cut in (slice(None), slice(3, -2), slice(-4, None), slice(None, None, -3), slice(9, 2)):
            assert view[cut] == entries[cut]
        for place in range(-len(entries), len(entries)):
            assert view[place] == entries[place]
        for place in (len(entries), -len(entries) - 1):
            with pytest.raises(IndexError):
                view[place]
        for read in range(-1, view.dropped + len(view) + 2):
            assert _since(view, read) == _since(plain, read)


def test_a_log_cannot_keep_a_negative_number_of_entries() -> None:
    log = packed_log(AppendOnlyLog((1, 2, 3)), Form())

    for count in (-1, True, 1.0):
        with pytest.raises(ValueError, match="cannot keep"):
            log.retain_last(count)  # type: ignore[arg-type]


def test_an_unhashable_key_is_treated_as_an_ordinary_map_treats_it() -> None:
    held: Any = packed_map(PersistentMap({"a": 1}), Form())
    members: Any = packed_set(PersistentSet(("a",)), Form())

    assert [] not in held
    assert [] not in members
    assert members.discard([]) is members
    with pytest.raises(TypeError, match="unhashable"):
        held[[]]
    with pytest.raises(TypeError, match="unhashable"):
        held.get([])
    with pytest.raises(TypeError, match="unhashable"):
        held.set([], 1)
    with pytest.raises(TypeError, match="unhashable"):
        members.add([])


# ---------------------------------------------------------------------------
# When packing again is due
# ---------------------------------------------------------------------------


def test_packing_is_due_once_as_many_more_have_been_written_as_were_left() -> None:
    entries: PersistentMap[int, int] = PersistentMap((index, index) for index in range(10))
    assert not packing_due(entries, 10)
    assert packing_due(entries, 9)

    # Seven are left as they are, so seven more and another five have to come first.
    held: PersistentMap[int, int] = packed_map(entries, Form(), lambda key, _: key < 3)
    assert packed_count(held) == 3
    for index in range(10, 22):
        held = held.set(index, index)
        assert not packing_due(held, 5)
    assert packing_due(held.set(22, 22), 5)

    members = packed_set(PersistentSet(range(3)), Form())
    log = packed_log(AppendOnlyLog(range(3)), Form())
    assert not packing_due(members, 0)
    assert not packing_due(log, 0)
    assert packing_due(members.add(9), 0)
    assert packing_due(log.append(9), 0)
    assert not packing_due(members.add(9), 1)
    assert not packing_due(log.append(9), 1)
    assert not packing_due(PersistentSet(range(3)), 3)
    assert packing_due(PersistentSet(range(3)), 2)


def test_an_entry_that_never_settles_is_looked_at_a_bounded_number_of_times() -> None:
    """Two hundred orders resting for the whole of a run cost it nothing more as it goes on."""

    looks = 0

    def settled(key: int, _: int) -> bool:
        nonlocal looks
        looks += 1
        return key >= 200

    held: PersistentMap[int, int] = PersistentMap((index, index) for index in range(200))
    for index in range(200, 6200):
        held = held.set(index, index)
        if packing_due(held, 16):
            held = packed_map(held, Form(), settled)

    assert packed_count(held) > 5700
    assert looks < 2 * 6200


def test_an_entry_written_over_once_it_was_packed_stays_as_it_is() -> None:
    held: PersistentMap[str, Any] = packed_map(PersistentMap({"a": 1, "b": 2}), Form())
    again = packed_map(held.set("a", 3).set("c", 4), Form())

    assert list(again.items()) == [("a", 3), ("b", 2), ("c", 4)]
    assert packed_count(again) == 2
    assert dict(held) == {"a": 1, "b": 2}


# ---------------------------------------------------------------------------
# What changed since
# ---------------------------------------------------------------------------


def _changes(
    before: PersistentMap[Any, Any], now: PersistentMap[Any, Any]
) -> list[tuple[Any, Any]] | None:
    """What the function says it answers, from every entry of the two."""

    was, model = dict(before.items()), dict(now.items())
    if list(model)[: len(was)] != list(was):
        return None

    def replaced(key: Any) -> bool:
        held, value = before[key], now[key]
        # Kept as it is, an entry is the one object however often it is read.
        if held is before[key] and value is now[key]:
            return held is not value
        return bool(held != value)

    return [(key, value) for key, value in model.items() if key not in was or replaced(key)]


@KEYS
@pytest.mark.parametrize("seed", range(4))
def test_what_changed_is_what_a_comparison_of_every_entry_finds(
    seed: int, key_of: Callable[[int], Hashable]
) -> None:
    views = _maps(seed, key_of)
    rng = random.Random(seed)
    answers = 0
    for _ in range(1500):
        place = rng.randrange(len(views))
        later = min(place + rng.randrange(25), len(views) - 1) if rng.random() < 0.8 else 0
        (before, _), (now, _) = views[place], views[later]
        found = changed_since(before, now)
        assert found == _changes(before, now)
        answers += bool(found)
    assert answers > 300


def test_what_two_views_share_is_not_read_to_tell_what_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A checkpoint of a run a million orders long costs what the run did since the last."""

    before: PersistentMap[int, int] = packed_map(
        PersistentMap((index, index) for index in range(5000)), Form(), lambda key, _: key != 17
    )
    now = before.set(17, -17).set(4000, -4000).set(5000, 5000)
    later = packed_map(now, Form())
    read, reads = _Packer.read, 0

    def counting(self: _Packer, data: bytearray, at: int) -> tuple[Any, int]:
        nonlocal reads
        reads += 1
        return read(self, data, at)

    monkeypatch.setattr(_Packer, "read", counting)
    assert changed_since(before, now) == [(17, -17), (4000, -4000), (5000, 5000)]
    assert changed_since(before, later) == [(17, -17), (4000, -4000), (5000, 5000)]
    assert changed_since(now, later) == []
    assert reads < 60


# ---------------------------------------------------------------------------
# What a caller can do with one
# ---------------------------------------------------------------------------


def test_the_type_of_a_packed_container_makes_an_ordinary_one() -> None:
    """``type(state.execution.reports)()`` is an empty map to write to, as it always was."""

    held: Any = packed_map(PersistentMap({"a": 1}), Form())
    members: Any = packed_set(PersistentSet(("a", "b")), Form())
    log: Any = packed_log(AppendOnlyLog(("a",)), Form())
    assert (type(held), type(members), type(log)) == (PackedMap, PackedSet, PackedLog)

    assert type(type(held)()) is PersistentMap
    assert type(held)({"b": 2}).set("c", 3) == {"b": 2, "c": 3}
    assert type(type(members)()) is PersistentSet
    assert list(type(members)(("x",)).add("y")) == ["x", "y"]
    assert type(type(log)()) is AppendOnlyLog
    assert type(log)(("x",)).append("y") == ("x", "y")
    restored = type(log).restored(("x",), 4)
    assert (type(restored), restored.append("y"), restored.dropped) == (
        AppendOnlyLog,
        ("x", "y"),
        4,
    )

    for made, expected in (
        (members | {"c"}, ["a", "b", "c"]),
        (members & {"b"}, ["b"]),
        (members - {"b"}, ["a"]),
        (members ^ {"b"}, ["a"]),
    ):
        assert type(made) is PersistentSet
        assert sorted(made.add("z")) == [*expected, "z"]


@pytest.mark.parametrize(
    "copied",
    [copy.copy, copy.deepcopy, lambda value: pickle.loads(pickle.dumps(value))],
    ids=["copy", "deepcopy", "pickle"],
)
def test_a_copy_is_an_ordinary_container(copied: Callable[[Any], Any]) -> None:
    held = packed_map(PersistentMap({"a": 1, "b": Entry("b")}), FORM).set("c", 3)
    members = packed_set(PersistentSet(("b", "a")), FORM).add("c")
    log = packed_log(AppendOnlyLog((1, 2, 3)).retain_last(2), FORM).append(4)

    for value, kind in ((held, PersistentMap), (members, PersistentSet), (log, AppendOnlyLog)):
        made = copied(value)
        assert type(made) is kind
        assert made == value
        assert list(made) == list(value)
    assert copied(log).dropped == 1


def test_one_is_written_out_as_the_container_it_was() -> None:
    entries = PersistentMap({"b": Entry("b", legs=(Leg(Decimal("1.50"), 2),)), "a": Entry("a")})
    members = PersistentSet(("b", "a"))
    log = AppendOnlyLog((Decimal("1.0"), "x"))

    assert to_serializable(packed_map(entries, FORM)) == to_serializable(entries)
    assert to_serializable(packed_set(members, FORM)) == to_serializable(members)
    assert to_serializable(packed_log(log, FORM)) == to_serializable(log)


def test_what_is_not_packed_is_read_in_order_and_nothing_else_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries: PersistentMap[str, Any] = PersistentMap((str(index), index) for index in range(12))
    assert list(unpacked_values(entries)) == list(range(12))

    held = packed_map(entries, Form(), lambda _, value: value not in {2, 9, 11})
    held = held.set("20", 20).set("5", -5).set("2", -2)
    monkeypatch.setattr(
        _KeyedRecords, "item", lambda *_: pytest.fail("a packed entry was read back")
    )
    assert list(unpacked_values(held)) == [-2, -5, 9, 11, 20]


@pytest.mark.parametrize("cut_at", ["add_keyed", "rewrite", "_index"])
def test_a_packing_cut_short_harms_no_view(monkeypatch: pytest.MonkeyPatch, cut_at: str) -> None:
    """Out of memory half way: every view reads what it did, and packing again works."""

    model = {index: Entry(str(index)) for index in range(50)}
    before = packed_map(PersistentMap(model), FORM, lambda key, _: key % 3 > 0)
    grown: PersistentMap[int, Entry] = before
    larger = dict(model)
    for index in range(50, 140):
        grown, larger = grown.set(index, Entry("x")), {**larger, index: Entry("x")}
    inner, calls = getattr(_KeyedRecords, cut_at), 0

    def cut(self: _KeyedRecords, *given: Any) -> None:
        nonlocal calls
        calls += 1
        if calls > (0 if cut_at == "_index" else 7):
            raise MemoryError
        inner(self, *given)

    with monkeypatch.context() as patch:
        patch.setattr(_KeyedRecords, cut_at, cut)
        with pytest.raises(MemoryError):
            packed_map(grown, FORM)

    for _ in range(2):
        assert list(before.items()) == list(model.items())
        assert list(grown.items()) == list(larger.items())
        assert [index in before for index in range(141)] == [i in model for i in range(141)]
        again = packed_map(grown, FORM)
        assert list(again.items()) == list(larger.items())
        assert packed_count(again) == 140


def test_the_entries_kept_apart_are_every_one_written_since() -> None:
    """What a reader watching a packed map for its writes watches (v4.4, V44-F38)."""

    ordinary: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2, "c": 3})
    assert kept_apart(ordinary) is ordinary

    held = packed_map(ordinary, Form(), lambda key, _: key != "c")
    assert dict(kept_apart(held)) == {"c": 3}
    written = held.set("d", 4).set("a", 5)
    assert dict(kept_apart(written)) == {"c": 3, "d": 4, "a": 5}
    assert dict(kept_apart(written.delete("d"))) == {"c": 3, "a": 5}
