"""Identifiers, persistent maps and logs, read and written in fewer steps (v4.4, FUT-054, D-16).

Three containers a record uses some hundred times had a step each that decided
nothing: a written identifier was handed out through a call and copied to text
again; a tombstone was told by ``isinstance``, and a delete, an add or a discard
looked its key up twice; two events always recorded together were two views of
the log. Each test here holds the shorter form to what the longer one answered,
including the cases the shorter one could have dropped: a source of the caller's
own, an older version of a map, a copied or unpickled tombstone, an unhashable
member and an iterable that can be read once.
"""

from __future__ import annotations

import copy
import pickle
import random
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.common import ids
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.ids import DeterministicIdSource, new_id, use_id_source
from alphalab.common.persistent_map import _MISSING, PersistentMap, PersistentSet, _Missing
from alphalab.execution.engine import ExecutionEngine
from alphalab.market.engine import MarketEngine
from alphalab.risk.engine import RiskEngine

# --- identifiers ----------------------------------------------------------------------


@pytest.mark.parametrize("seed", [0, 1, 20220])
def test_identifiers_taken_through_new_id_are_the_sources_own_calls(seed: int) -> None:
    """Past the first batch and into the next: the same texts, and the same position."""

    called = DeterministicIdSource(seed)
    expected = [called() for _ in range(600)]
    taken = DeterministicIdSource(seed)
    with use_id_source(taken):
        minted = []
        for count in range(1, 601):
            minted.append(new_id())
            assert taken.draws == count, "every identifier handed out is counted"

    assert minted == expected
    assert taken.position == called.position


def test_new_id_and_the_source_can_be_drawn_from_in_turn() -> None:
    """One stream, whichever hands it out."""

    alone = DeterministicIdSource(7)
    expected = [alone() for _ in range(80)]
    shared = DeterministicIdSource(7)
    with use_id_source(shared):
        assert [new_id() if i % 3 else shared() for i in range(80)] == expected
    assert shared.draws == 80


def test_a_subclass_of_the_source_is_asked_its_own_way() -> None:
    """Its call may do more than hand out text; it is never read around."""

    class Counted(DeterministicIdSource):
        def __init__(self, seed: int) -> None:
            super().__init__(seed)
            self.asked = 0

        def __call__(self) -> str:
            self.asked += 1
            return super().__call__()

    source = Counted(3)
    with use_id_source(source):
        for _ in range(40):
            new_id()

    assert source.asked == source.draws == 40


def test_a_callers_own_source_answers_as_text_whatever_it_returns() -> None:
    """An engine asked for ``str(new_id())``; ``new_id`` is now what it asks, and is text."""

    known = [UUID(int=i, version=4) for i in range(8)]
    answers = iter(known)
    with use_id_source(lambda: next(answers)):  # type: ignore[arg-type,return-value]
        minted = [
            new_id(),
            AllocationEngine._create_id(),
            RiskEngine._create_id(),
            MarketEngine._create_event_id(),
            ExecutionEngine._create_event_id(),
        ]

    assert minted == [str(each) for each in known[:5]]
    assert all(type(each) is str for each in minted)


def test_an_unseeded_identifier_is_the_next_one_read_from_the_os(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Taken from what was read ahead; read ahead again when nothing is left."""

    monkeypatch.setattr(ids, "_entropy", ["second", "first"])
    assert (new_id(), new_id()) == ("first", "second")
    third = new_id()
    assert UUID(third).version == 4 and str(UUID(third)) == third
    assert len(ids._entropy) == ids._ENTROPY_BYTES // 16 - 1


# --- the persistent map and set --------------------------------------------------------


def _versions(seed: int) -> list[tuple[PersistentMap[str, int], dict[str, int]]]:
    """Every version of a map written at random, some branched from an older one, and its dict."""

    draw = random.Random(seed)
    versions: list[tuple[PersistentMap[str, int], dict[str, int]]] = [(PersistentMap(), {})]
    for step in range(120):
        # Mostly the newest version, as an engine writes; sometimes an older one.
        held, model = versions[-1] if draw.random() < 0.8 else draw.choice(versions)
        key = f"k{draw.randrange(9)}"
        if draw.random() < 0.45 and key in model:
            versions.append((held.delete(key), {k: v for k, v in model.items() if k != key}))
        else:
            written = dict(model)
            if key not in written:
                written[key] = step
            else:
                written = {k: (step if k == key else v) for k, v in written.items()}
            versions.append((held.set(key, step), written))
    return versions


@pytest.mark.parametrize("seed", range(12))
def test_every_version_reads_deletes_and_holds_as_its_dict(seed: int) -> None:
    for held, model in _versions(seed):
        assert dict(held.items()) == model and list(held) == list(model)
        assert len(held) == len(model)
        for key in (f"k{i}" for i in range(10)):
            assert (key in held) == (key in model)
            assert held.get(key, -1) == model.get(key, -1)
            if key in model:
                assert held[key] == model[key]
                left = held.delete(key)
                assert dict(left.items()) == {k: v for k, v in model.items() if k != key}
                assert dict(held.items()) == model, "the version it was deleted from stands"
            else:
                with pytest.raises(KeyError):
                    held[key]
                with pytest.raises(KeyError):
                    held.delete(key)


@pytest.mark.parametrize("seed", range(12))
def test_every_version_of_a_set_adds_and_discards_as_a_set_does(seed: int) -> None:
    draw = random.Random(seed)
    versions: list[tuple[PersistentSet[str], set[str]]] = [(PersistentSet(), set())]
    for _ in range(150):
        held, model = versions[-1] if draw.random() < 0.8 else draw.choice(versions)
        member = f"m{draw.randrange(8)}"
        if draw.random() < 0.5:
            after, expected = held.discard(member), model - {member}
            assert member in model or after is held, "nothing to leave out is the same set"
        else:
            after, expected = held.add(member), model | {member}
            assert member not in model or after is held, "a member already in is the same set"
        assert set(held) == model
        versions.append((after, expected))
        assert set(after) == expected and len(after) == len(expected)
        assert all((f"m{i}" in after) == (f"m{i}" in expected) for i in range(8))


def test_an_unhashable_member_is_in_no_set_and_discarding_it_changes_nothing() -> None:
    held = PersistentSet(("a", "b")).discard("a")

    assert held.discard(["b"]) is held  # type: ignore[arg-type]
    assert set(held) == {"b"}


def test_a_key_mapped_to_none_is_held() -> None:
    """``None`` is a value; only the tombstone says a key is absent."""

    held: PersistentMap[str, int | None] = PersistentMap({"a": None})

    assert "a" in held and held["a"] is None and held.get("a", 1) is None
    assert "a" not in held.delete("a")


def test_there_is_one_tombstone_however_it_is_made() -> None:
    """A read tells it by identity, so a copy of a store must hold this one and no other."""

    assert _Missing() is _MISSING
    assert copy.copy(_MISSING) is _MISSING and copy.deepcopy(_MISSING) is _MISSING
    for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1):
        assert pickle.loads(pickle.dumps(_MISSING, protocol)) is _MISSING


def _copies(value: Any) -> Iterator[Any]:
    yield copy.copy(value)
    yield copy.deepcopy(value)
    for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1):
        yield pickle.loads(pickle.dumps(value, protocol))


def test_a_copied_map_or_set_still_lacks_what_was_deleted() -> None:
    for held in _copies(PersistentMap({"a": 1, "b": 2, "c": 3}).delete("a")):
        assert (
            "a" not in held
            and held.get("a") is None
            and list(held.items())
            == [
                ("b", 2),
                ("c", 3),
            ]
        )
        assert dict(held.set("a", 9).delete("b").items()) == {"c": 3, "a": 9}
    for members in _copies(PersistentSet(("a", "b")).discard("a")):
        assert set(members) == {"b"} and "a" not in members and len(members) == 1
        assert set(members.add("a")) == {"a", "b"}


def test_a_tombstone_a_pickle_of_v43_rebuilds_is_this_one() -> None:
    """v4.3 pickled it as ``copyreg.__newobj__(_Missing)``, which is what making one runs."""

    v43 = (
        b"\x80\x02calphalab.common.persistent_map\n_Missing\nq\x00)\x81q\x01."  # GLOBAL, (), NEWOBJ
    )
    assert pickle.loads(v43) is _MISSING


# --- the append-only log ---------------------------------------------------------------


@pytest.mark.parametrize("kind", [tuple, list, iter], ids=["tuple", "list", "read-once"])
def test_a_log_extended_by_a_batch_is_the_log_appended_in_turn(kind: Any) -> None:
    held: AppendOnlyLog[int] = AppendOnlyLog((1, 2))
    extended = held.extend(kind((3, 4, 5)))
    appended = held.append(3).append(4).append(5)

    assert tuple(extended) == tuple(appended) == (1, 2, 3, 4, 5)
    assert tuple(held) == (1, 2), "the log it was extended from stands"
    assert held.extend(kind(())) is held


def test_a_tuple_a_log_is_extended_by_is_read_not_kept() -> None:
    """The log's buffer is its own: a branch extended by the same tuple is another log."""

    batch = (3, 4)
    held: AppendOnlyLog[int] = AppendOnlyLog((1, 2))
    first = held.extend(batch).append(5)
    second = held.extend(batch).append(6)

    assert tuple(first) == (1, 2, 3, 4, 5) and tuple(second) == (1, 2, 3, 4, 6)
    assert batch == (3, 4)


def test_a_named_tuple_or_a_list_a_caller_keeps_is_not_shared_with_the_log() -> None:
    kept = [3, 4]
    extended = AppendOnlyLog((1, 2)).extend(kept)
    kept.append(99)

    assert tuple(extended) == (1, 2, 3, 4)
