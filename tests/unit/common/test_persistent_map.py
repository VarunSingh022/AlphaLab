"""Unit tests for the persistent map and set behind the OMS order book.

The structure's whole reason to exist is that it is cheap *and* still a value:
an older version must keep observing exactly what it observed before a newer
version wrote. These tests pin both halves -- the value semantics first,
because a fast structure that quietly mutates history is worse than a slow one.
"""

import copy
import pickle
import random
from collections.abc import Set as AbstractSet
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common import persistent_map
from alphalab.common.persistent_map import (
    Mark,
    PersistentMap,
    PersistentSet,
    keep,
    kept_since,
    marked,
    written_since,
)

# ---------------------------------------------------------------------------
# Value semantics
# ---------------------------------------------------------------------------


def test_empty_map_is_empty() -> None:
    empty: PersistentMap[str, int] = PersistentMap()

    assert len(empty) == 0
    assert dict(empty) == {}
    assert "a" not in empty


def test_set_returns_a_new_map_and_leaves_the_old_one_alone() -> None:
    base: PersistentMap[str, int] = PersistentMap({"a": 1})
    updated = base.set("b", 2)

    assert dict(base) == {"a": 1}
    assert dict(updated) == {"a": 1, "b": 2}
    assert base is not updated


def test_overwriting_a_key_does_not_change_older_versions() -> None:
    """The property a shared backing store could most easily get wrong."""

    v1: PersistentMap[str, int] = PersistentMap({"a": 1})
    v2 = v1.set("a", 2)
    v3 = v2.set("a", 3)

    assert v1["a"] == 1
    assert v2["a"] == 2
    assert v3["a"] == 3


def test_deleting_a_key_does_not_change_older_versions() -> None:
    v1: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2})
    v2 = v1.delete("a")

    assert dict(v1) == {"a": 1, "b": 2}
    assert dict(v2) == {"b": 2}
    assert "a" in v1
    assert "a" not in v2
    assert len(v1) == 2
    assert len(v2) == 1


def test_a_key_can_be_deleted_and_reinserted() -> None:
    v1: PersistentMap[str, int] = PersistentMap({"a": 1})
    v2 = v1.delete("a")
    v3 = v2.set("a", 9)

    assert v1["a"] == 1
    assert "a" not in v2
    assert v3["a"] == 9
    assert len(v3) == 1


def test_deleting_an_absent_key_raises() -> None:
    empty: PersistentMap[str, int] = PersistentMap()

    with pytest.raises(KeyError):
        empty.delete("missing")


def test_missing_key_raises_on_lookup_but_not_on_get() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1})

    with pytest.raises(KeyError):
        _ = book["b"]
    assert book.get("b") is None
    assert book.get("b", 7) == 7


def test_branching_from_an_older_version_keeps_both_lineages_correct() -> None:
    """Writing to a superseded version must not disturb the newer one."""

    v1: PersistentMap[str, int] = PersistentMap({"a": 1})
    main = v1.set("b", 2).set("c", 3)
    branch = v1.set("b", 99)

    assert dict(v1) == {"a": 1}
    assert dict(main) == {"a": 1, "b": 2, "c": 3}
    assert dict(branch) == {"a": 1, "b": 99}

    # And both lineages keep growing independently afterwards.
    assert dict(main.set("d", 4)) == {"a": 1, "b": 2, "c": 3, "d": 4}
    assert dict(branch.set("d", 40)) == {"a": 1, "b": 99, "d": 40}


def test_iteration_is_in_first_insertion_order() -> None:
    """Deterministic order is what makes a state holding one serialize stably."""

    built: PersistentMap[str, int] = PersistentMap()
    for key in ("c", "a", "b"):
        built = built.set(key, 1)
    built = built.set("a", 2)  # overwrite does not move the key

    assert list(built) == ["c", "a", "b"]


def test_equality_matches_a_plain_mapping() -> None:
    assert PersistentMap({"a": 1}) == {"a": 1}
    assert PersistentMap({"a": 1}) == PersistentMap({"a": 1})
    assert PersistentMap({"a": 1}) != PersistentMap({"a": 2})


def test_map_serializes_as_the_dict_it_replaced() -> None:
    assert PersistentMap({"a": Decimal("1.00")}).__serializable__() == {"a": Decimal("1.00")}


def test_constructed_from_pairs_last_value_wins() -> None:
    built = PersistentMap([("a", 1), ("b", 2), ("a", 3)])

    assert dict(built) == {"a": 3, "b": 2}
    assert list(built) == ["a", "b"]


# ---------------------------------------------------------------------------
# Structural sharing
# ---------------------------------------------------------------------------


def test_a_linear_run_of_writes_shares_one_backing_store() -> None:
    """The property the O(1) amortized claim rests on: no copying per write."""

    built: PersistentMap[int, int] = PersistentMap()
    stores = set()
    for i in range(500):
        built = built.set(i, i)
        stores.add(id(built._store))

    assert len(stores) == 1
    assert len(built) == 500


def test_only_branching_copies() -> None:
    v1: PersistentMap[int, int] = PersistentMap({0: 0})
    main = v1.set(1, 1)
    branch = v1.set(1, 100)

    assert id(main._store) != id(branch._store)


# ---------------------------------------------------------------------------
# PersistentSet
# ---------------------------------------------------------------------------


def test_set_add_and_discard_are_value_operations() -> None:
    v1: PersistentSet[str] = PersistentSet(("a",))
    v2 = v1.add("b")
    v3 = v2.discard("a")

    assert set(v1) == {"a"}
    assert set(v2) == {"a", "b"}
    assert set(v3) == {"b"}


def test_set_add_of_an_existing_member_is_a_no_op() -> None:
    v1: PersistentSet[str] = PersistentSet(("a",))

    assert v1.add("a") is v1


def test_set_discard_of_an_absent_member_is_a_no_op() -> None:
    v1: PersistentSet[str] = PersistentSet(("a",))

    assert v1.discard("zzz") is v1


def test_set_compares_equal_to_a_frozenset_both_ways() -> None:
    members: AbstractSet[str] = PersistentSet(("a", "b"))
    same: AbstractSet[str] = frozenset({"a", "b"})
    smaller: AbstractSet[str] = frozenset({"a"})

    assert members == same
    assert same == members
    assert members != smaller


def test_set_iterates_in_insertion_order_and_serializes_as_an_array() -> None:
    members: PersistentSet[str] = PersistentSet()
    for name in ("c", "a", "b"):
        members = members.add(name)

    assert list(members) == ["c", "a", "b"]
    assert members.__serializable__() == ("c", "a", "b")


# ---------------------------------------------------------------------------
# Views (v2.4)
# ---------------------------------------------------------------------------


def test_values_and_items_agree_with_the_mapping() -> None:
    built: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2, "c": 3})

    assert list(built.values()) == [1, 2, 3]
    assert list(built.items()) == [("a", 1), ("b", 2), ("c", 3)]
    assert dict(built.items()) == {"a": 1, "b": 2, "c": 3}


def test_views_skip_deleted_keys_and_see_overwrites() -> None:
    built: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2, "c": 3})
    updated = built.delete("b").set("a", 10)

    assert list(updated.values()) == [10, 3]
    assert list(updated.items()) == [("a", 10), ("c", 3)]
    # The older view is unchanged, as with every other read.
    assert list(built.values()) == [1, 2, 3]


def test_views_iterate_in_first_insertion_order() -> None:
    built: PersistentMap[str, int] = PersistentMap()
    for key in ("z", "a", "m"):
        built = built.set(key, 1)
    built = built.set("z", 2)  # a rewrite keeps the key's original position

    assert [key for key, _ in built.items()] == ["z", "a", "m"]


def test_views_still_behave_as_set_like_mapping_views() -> None:
    built: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2})

    assert len(built.values()) == 2
    assert len(built.items()) == 2
    assert 1 in built.values()
    assert ("a", 1) in built.items()
    assert ("a", 9) not in built.items()


def test_views_of_an_empty_map_are_empty() -> None:
    empty: PersistentMap[str, int] = PersistentMap()

    assert list(empty.values()) == []
    assert list(empty.items()) == []


# ---------------------------------------------------------------------------
# Reads on every version (v4.3, TD-113)
# ---------------------------------------------------------------------------


def _versions(seed: int) -> list[tuple[PersistentMap[str, int], dict[str, int]]]:
    """Every view a run of writes leaves, newest and older, branches among them,
    each beside the dict of its version: deletes, re-inserts and rebases included."""

    rng = random.Random(seed)
    keys = [f"k{i}" for i in range(8)]
    views: list[tuple[PersistentMap[str, int], dict[str, int]]] = [(PersistentMap(), {})]
    for _ in range(400):
        view, model = views[rng.randrange(len(views))] if rng.random() < 0.2 else views[-1]
        key = rng.choice(keys)
        if key in model and rng.random() < 0.4:
            views.append((view.delete(key), {k: v for k, v in model.items() if k != key}))
        else:
            value = rng.randrange(1000)
            views.append((view.set(key, value), {**model, key: value}))
    return views


@pytest.mark.parametrize("seed", [113, 7])
def test_every_view_reads_as_the_dict_of_its_version(seed: int) -> None:
    """``get``, ``[]`` and ``in`` answer on each view as its version's dict does.

    The newest write is read without a search, and ``get`` no longer goes through
    ``Mapping.get``, which raised and caught a ``KeyError`` for every absent key:
    so each is held to a dict on views at, before and beside the newest write.
    """

    absent = object()
    for view, model in _versions(seed):
        for key in [*(f"k{i}" for i in range(8)), "never"]:
            assert view.get(key) == model.get(key)
            assert view.get(key, absent) == model.get(key, absent)
            # By keyword, as Mapping.get accepts it at run time.
            assert getattr(view, "get")(key, default=absent) == model.get(key, absent)  # noqa: B009
            assert (key in view) is (key in model)
            if key in model:
                assert view[key] == model[key]
            else:
                with pytest.raises(KeyError):
                    _ = view[key]
        assert list(view.items()) == list(model.items())
        assert len(view) == len(model)


def test_an_unhashable_key_is_refused_by_get_and_absent_from_in() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1})

    unhashable: Any = []

    with pytest.raises(TypeError):
        book.get(unhashable)
    assert unhashable not in book


# ---------------------------------------------------------------------------
# What was written since (v4.4, V44-F38)
# ---------------------------------------------------------------------------


def _mark(entries: PersistentMap[Any, Any]) -> Mark:
    found = marked(entries)
    assert found is not None
    return found


def test_the_keys_written_since_a_mark_are_given_in_order_and_as_often() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1, "b": 2})
    mark = _mark(book)
    assert written_since(mark, book) == []

    first = book.set("b", 3)
    middle = _mark(first)
    last = first.set("c", 4).set("b", 5).delete("a")

    assert written_since(mark, last) == ["b", "c", "b", "a"]
    assert written_since(middle, last) == ["c", "b", "a"]
    # An earlier view of the line is answered up to where it stands, and one from
    # before the mark is not answered.
    assert written_since(mark, first) == ["b"]
    assert written_since(middle, book) is None


def test_a_map_nobody_marked_notes_nothing() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1})
    for value in range(300):
        book = book.set("a", value)
    assert book._store.journal is None


def test_a_mark_is_kept_across_every_rebase() -> None:
    book: PersistentMap[int, int] = PersistentMap(dict.fromkeys(range(5), 0))
    mark, written, rebases = _mark(book), [], 0
    for step in range(2000):
        key, store = step % 7, book._store
        book = book.set(key, step)
        written.append(key)
        rebases += book._store is not store
        assert written_since(mark, book) == written
    assert rebases > 5  # or this says nothing of one


def test_a_reader_too_far_behind_is_told_to_read_the_map_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(persistent_map, "_NOTED", 10)
    book: PersistentMap[int, int] = PersistentMap(dict.fromkeys(range(5), 0))
    first = _mark(book)
    longest = 0
    for step in range(5000):
        near = _mark(book)
        for offset in range(10):
            book = book.set((step + offset) % 5, step)
        assert written_since(near, book) == [(step + offset) % 5 for offset in range(10)]
        longest = max(longest, len(near[0].keys))
    assert written_since(first, book) is None
    # Ten are left noted at a rebase, and one follows within 2 x 5 + 64 writes.
    assert longest <= 100


def test_as_many_keys_as_the_map_has_stay_noted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(persistent_map, "_NOTED", 10)
    book: PersistentMap[int, int] = PersistentMap(dict.fromkeys(range(400), 0))
    journal, left = _mark(book)[0], []
    for step in range(5000):
        store = book._store
        book = book.set(step % 400, step)
        if book._store is not store:
            left.append(len(journal.keys))
    # A rebase leaves as many noted as the map has, and the write it was for follows.
    assert left == [401] * len(left) and len(left) > 5


def test_what_a_branch_wrote_is_not_known() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1})
    mark = _mark(book)
    line = book.set("b", 2)
    branch = book.set("c", 3)

    assert written_since(mark, branch) is None
    assert written_since(mark, line) == ["b"]
    # The view both came from is no longer the newest: what follows it is not one line.
    assert marked(book) is None
    assert written_since(mark, book) == []
    # And the branch is a line of its own from here.
    assert written_since(_mark(branch), branch.set("d", 4)) == ["d"]


def test_the_store_a_line_left_at_a_rebase_is_not_of_it_any_more() -> None:
    """The newest view of a store whose line was rebased can still be written: a branch."""

    book: PersistentMap[str, int] = PersistentMap({"a": 0})
    mark = _mark(book)
    left = book
    while (book := left.set("a", 1))._store is left._store:
        left = book
    assert book._store is not left._store
    assert left._version == left._store.live_version  # nothing else tells it was left

    other = left.set("z", 9)
    assert written_since(mark, left) is None
    assert written_since(mark, other) is None
    assert set(written_since(mark, book) or ()) == {"a"}
    assert set(written_since(mark, book.set("a", 2)) or ()) == {"a"}


@pytest.mark.parametrize("seed", range(6))
def test_what_was_written_is_known_exactly_or_not_at_all(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every view beside the writes that led to it, over branches, deletes and rebases."""

    monkeypatch.setattr(persistent_map, "_NOTED", 30)
    rng = random.Random(seed)
    views: list[tuple[PersistentMap[int, int], tuple[int, ...]]] = [(PersistentMap(), ())]
    marks: list[tuple[Mark, tuple[int, ...]]] = []
    known = unknown = 0
    for step in range(1500):
        view, writes = views[-1] if rng.random() < 0.97 else rng.choice(views[-40:])
        if rng.random() < 0.3 and (mark := marked(view)) is not None:
            marks.append((mark, writes))
        key = rng.randrange(9)
        view = view.delete(key) if key in view and rng.random() < 0.3 else view.set(key, step)
        writes = (*writes, key)
        views.append((view, writes))
        for mark, before in marks[-12:]:
            since = written_since(mark, view)
            if since is None:
                unknown += 1
                continue
            known += 1
            assert writes[: len(before)] == before
            assert tuple(since) == writes[len(before) :]
    assert known > 3000 and unknown > 300


def test_a_copy_of_a_map_carries_no_notes() -> None:
    book: PersistentMap[str, int] = PersistentMap({"a": 1})
    mark = _mark(book)
    book = book.set("b", 2)
    for copied in (copy.deepcopy(book), pickle.loads(pickle.dumps(book))):
        assert copied == book
        assert copied._store.journal is None
        assert written_since(mark, copied) is None
        assert dict(copied.set("c", 3)) == {"a": 1, "b": 2, "c": 3}
    assert written_since(mark, book) == ["b"]


def test_what_a_reader_keeps_comes_back_with_the_keys_written_since() -> None:
    book = PersistentMap({"a": 1, "b": 2})
    assert kept_since(book, "sum") is None, "nobody has kept anything"
    keep(book, "sum", 3)
    assert kept_since(book, "sum") == (3, [])

    later = book.set("a", 5).delete("b")
    assert kept_since(later, "sum") == (3, ["a", "b"])
    keep(later, "sum", 5)
    assert kept_since(later.set("c", 1), "sum") == (5, ["c"])
    assert kept_since(book, "sum") is None, "an earlier view than it was worked out from"


def test_each_reader_keeps_its_own_from_its_own_place() -> None:
    book = PersistentMap({"a": 1})
    keep(book, "sum", 1)
    book = book.set("b", 2)
    keep(book, "size", 2)
    book = book.set("c", 3)
    assert kept_since(book, "sum") == (1, ["b", "c"])
    assert kept_since(book, "size") == (2, ["c"])
    assert kept_since(book, "mean") is None


def test_nothing_is_kept_from_a_view_that_is_not_the_newest() -> None:
    """What is written after it is another line's, and what was kept of this one stands."""

    book = PersistentMap({"a": 1})
    keep(book, "sum", 1)
    later = book.set("b", 2)
    keep(book, "sum", 7)
    assert kept_since(later, "sum") == (1, ["b"])
    keep(book.set("z", 0), "sum", 9)  # a branch, and so a map of its own
    assert kept_since(later, "sum") == (1, ["b"])


def test_what_is_kept_outlives_a_rebase_and_no_copy() -> None:
    book: PersistentMap[int, int] = PersistentMap(dict.fromkeys(range(5), 0))
    keep(book, "sum", 0)
    store = book._store
    for step in range(200):
        book = book.set(step % 5, step)
    assert book._store is not store
    assert kept_since(book, "sum") == (0, [step % 5 for step in range(200)])
    for copied in (copy.deepcopy(book), pickle.loads(pickle.dumps(book))):
        assert copied == book and kept_since(copied, "sum") is None
