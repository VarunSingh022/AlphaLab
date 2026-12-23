"""Persistent map and set with O(1) amortized update and structural sharing.

AlphaLab's engines are pure: every state transition returns a new immutable
state. Keyed indexes were previously modelled as ``dict`` / ``frozenset`` fields
and grown with ``dict(old)`` / ``frozenset(set(old) | {x})``, which rebuilds the
whole container on every update. A run of ``N`` transitions therefore copies
``O(N^2)`` entries -- that is what made ``benchmarks/benchmark_oms.py`` unable to
finish its 100k-order workload, once :class:`~alphalab.common.append_log.AppendOnlyLog`
had removed the event-accumulation term in v2.1.

:class:`PersistentMap` keeps the value semantics those containers provided -- it
is an immutable ``Mapping`` and every mutation returns a new map -- while making
the common case (update the newest version of a map) O(1) amortized.

How it works
------------
This is the same idea as :class:`~alphalab.common.append_log.AppendOnlyLog`,
generalised from "append to a sequence" to "write to a key": shared append-only
storage plus a version number, and *copy on branch*.

A map is a *view* over a shared store: the triple ``(store, version, size)``.
The store keeps, per key, the append-only chain of ``version, value`` entries
written to that key, plus the order in which keys were first inserted. A view at
version ``v`` reads a key by finding the newest chain entry whose version is at
most ``v`` -- so a write made at version ``v + 1`` is invisible to it, and older
views keep observing exactly what they observed before. Writing to the newest
view (``version == store.live_version``) appends one chain entry and returns a
view one version newer; writing to an *older* view would need a version number
another lineage already used, so that case copies the view's contents into a
fresh store -- "copy on branch". Linear histories, which is what the engines
produce, never branch and never copy.

Because the store is only ever appended to, every existing view stays valid and
keeps reading its own version's contents. As with ``AppendOnlyLog``, this is not
safe under concurrent mutation of the same store from multiple threads;
AlphaLab's engines are single-threaded and deterministic by design.

Iteration is in insertion order, exactly as a ``dict`` iterates: rewriting a key
keeps its position, and a key that is deleted and later inserted again moves to
the end. A map -- and any state holding one -- therefore iterates and serializes
deterministically, and in the order a ``dict`` built by the same writes would.

Compaction, and what v3.10 changed
----------------------------------
Until v3.10 a store never reclaimed anything: every key ever written stayed in
its key list and every value ever written stayed in its chain. Iterating a map
cost ``O(keys ever written)`` rather than ``O(keys present)``, and memory grew
with the total number of writes -- an order index that had seen a million orders
come and go iterated a million entries to list its three open ones.

A store now counts its chain entries, and the newest view **rebases** a write
onto a fresh store holding only its live keys once the store holds more than
twice as many entries as the view has keys (plus a small constant). Older views
keep the store they were built on and observe nothing. Each rebase copies the
live keys once and follows at least as many writes as it copies, so writes stay
O(1) amortized and iteration becomes ``O(keys present)``. Because iteration
order is ``dict`` order, a rebase never changes it: dropping dead entries does
not reorder the live ones, which is what makes the rebase unobservable.

A chain is one flat list, ``[version, value, version, value, ...]``, rather
than a list of pairs (v3.11, ledger PRF-008): a write appends to a list that
already exists instead of allocating a pair, and a rebase allocates one list per
live key instead of a list and a pair. Every allocation that survives is one
more object the cyclic garbage collector walks for as long as the store lives,
and a rebase of a large map promotes its copy into the oldest generation at
once -- which is what had the OMS benchmark's accept-and-fill stage spend
nearly half its time in the collector.

What was written since (v4.4)
-----------------------------
A reader that keeps something it worked out from a map -- the risk gate, which
keeps what each asset's working orders commit -- needs to know which keys to
read again. :func:`marked` says where a map stands, and from then on the store
notes each key it writes; :func:`written_since` gives the keys written between
that place and a later view of the same line. A rebase takes the notes along. A
map nobody has marked notes nothing, and a branch from an older view starts a
line of its own, of which nothing is known.

What the reader worked out can stay with the notes (:func:`keep`), and is given
back with the keys written since (:func:`kept_since`). It is no part of the map: no
state carries it, and no copy, snapshot or comparison of one sees it.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Hashable, ItemsView, Iterable, Iterator, Mapping, ValuesView
from collections.abc import Set as AbstractSet
from typing import Any, Final, Self, TypeVar, overload

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")
T = TypeVar("T", bound=Hashable)
D = TypeVar("D")


class _Missing:
    """Tombstone marking a key as absent from some version onwards.

    There is one, :data:`_MISSING`, so a read tells it by identity, at a third of
    ``isinstance``'s cost (v4.4, FUT-054). Making another answers that one, which
    is how a copied or an unpickled store comes to hold it too.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return _MISSING  # type: ignore[return-value]

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<missing>"


_new: Final = object.__new__
_MISSING: Final = _new(_Missing)


#: A newest-version write rebases onto a fresh store once the store holds more
#: than ``_REBASE_FACTOR * size + _REBASE_SLACK`` chain entries.
_REBASE_FACTOR: Final = 2
_REBASE_SLACK: Final = 64

#: The fewest keys a rebase leaves noted: a reader further behind reads the map again.
_NOTED: Final = 4096


class _Journal:
    """The keys written to one line of newest views since it was first marked, in order."""

    __slots__ = ("kept", "keys", "offset", "start")

    keys: list[Any]
    #: By reader, what it worked out from the line and the place it worked it out at.
    kept: dict[str, tuple[int, Any]]
    #: The place in the line of the first of :attr:`keys`.
    start: int
    #: The place in the line of version 0 of the store that has this.
    offset: int

    def __init__(self, start: int) -> None:
        self.keys = []
        self.kept = {}
        self.start = start
        self.offset = 0

    def __reduce__(self) -> tuple[type[None], tuple[()]]:
        """``None`` once copied or pickled: the copy is of a line of its own."""

        return type(None), ()


#: Where a map stood: the line it is of, and its place there.
type Mark = tuple[_Journal, int]


class _Store[K: Hashable, V]:
    """Append-only backing storage shared by every view of one lineage."""

    __slots__ = (
        "chains",
        "entries",
        "inserted_at",
        "journal",
        "keys",
        "live_version",
        "reinsertions",
    )

    #: Per key, the writes to it in ascending version order, flat: the version of
    #: write ``i`` at index ``2 * i`` and its value at ``2 * i + 1``.
    chains: dict[K, list[Any]]
    #: Every insertion -- a first write, or a write after a deletion -- in
    #: ascending version order: the key here and, at the same index, the version
    #: in :attr:`inserted_at`. Two flat lists rather than a list of pairs, so an
    #: insertion allocates no container the cyclic garbage collector must then
    #: walk for as long as the store lives (ledger PRF-006). Never removed.
    keys: list[K]
    inserted_at: list[int]
    #: The versions a key was inserted at, ascending -- kept only for a key
    #: inserted more than once. A key inserted once was inserted at the version
    #: of its chain's first entry, which is the one record of it needed.
    reinsertions: dict[K, list[int]]
    #: Version of the view that currently owns this store.
    live_version: int
    #: Total chain entries, which is what a rebase is triggered by.
    entries: int
    #: The keys written since the newest view was first marked; ``None`` until it is.
    journal: _Journal | None

    def __init__(
        self,
        chains: dict[K, list[Any]],
        keys: list[K],
        inserted_at: list[int],
        live_version: int,
        entries: int,
    ) -> None:
        self.chains = chains
        self.keys = keys
        self.inserted_at = inserted_at
        self.reinsertions = {}
        self.live_version = live_version
        self.entries = entries
        self.journal = None


class PersistentMap(Mapping[K, V]):
    """Immutable mapping with O(1) amortized set/delete and structural sharing."""

    __slots__ = ("_size", "_store", "_version")

    _store: _Store[K, V]
    _version: int
    _size: int

    def __init__(self, items: Mapping[K, V] | Iterable[tuple[K, V]] = ()) -> None:
        pairs = items.items() if isinstance(items, Mapping) else items
        chains: dict[K, list[Any]] = {}
        keys: list[K] = []
        for key, value in pairs:
            if key not in chains:
                keys.append(key)
            chains[key] = [0, value]
        self._store = _Store(chains, keys, [0] * len(keys), 0, len(keys))
        self._version = 0
        self._size = len(keys)

    # -- construction -------------------------------------------------------

    @classmethod
    def _view(cls, store: _Store[K, V], version: int, size: int) -> PersistentMap[K, V]:
        """Build a map viewing ``store`` as of ``version``."""

        view: PersistentMap[K, V] = cls.__new__(cls)
        view._store = store
        view._version = version
        view._size = size
        return view

    def _branch(self) -> PersistentMap[K, V]:
        """Copy this view's contents into a store it owns outright.

        For the newest view -- a rebase, which is the common case -- every
        key's current value is the last entry of its chain and its current
        insertion the last of its insertions, so the copy reads those directly
        rather than resolving each key by version (ledger PRF-006). An older
        view resolves as any read does.
        """

        store = self._store
        if self._version != store.live_version:
            return PersistentMap(self.items())
        chains = store.chains
        reinsertions = store.reinsertions
        fresh: dict[K, list[Any]] = {}
        keys: list[K] = []
        for key, inserted_at in zip(store.keys, store.inserted_at, strict=True):
            history = reinsertions.get(key)
            if history is not None and history[-1] != inserted_at:
                continue
            value = chains[key][-1]
            if value is _MISSING:
                continue
            fresh[key] = [0, value]
            keys.append(key)
        rebased: _Store[K, V] = _Store(fresh, keys, [0] * len(keys), 0, len(keys))
        journal = store.journal
        if journal is not None:
            # The line goes on in the store built here. This one's newest view may
            # be written again, and that is a branch.
            store.journal = None
            journal.offset += store.live_version
            surplus = len(journal.keys) - max(len(keys), _NOTED)
            if surplus > 0:
                del journal.keys[:surplus]
                journal.start += surplus
            rebased.journal = journal
        return PersistentMap._view(rebased, 0, len(keys))

    # -- reads --------------------------------------------------------------

    def _lookup(self, key: K) -> V | _Missing:
        """Value of ``key`` at this view's version, or the tombstone."""

        chain = self._store.chains.get(key)
        if chain is None:
            return _MISSING
        version = self._version
        if chain[-2] <= version:
            # Overwhelmingly the common case: this view is at or past the
            # newest write to the key, so no search is needed. (An annotated
            # local, not ``cast``: ``cast(V | _Missing, ...)`` builds a union
            # at run time on every read.)
            newest: V | _Missing = chain[-1]
            return newest
        # The newest write at or before ``version``: a binary search over the
        # versions, at the even positions. Versions are unique per chain and
        # ascending, and only versions are compared -- values need not be
        # orderable. ``low`` ends as the number of writes at or before it.
        low, high = 0, len(chain) // 2
        while low < high:
            middle = (low + high) // 2
            if chain[2 * middle] <= version:
                low = middle + 1
            else:
                high = middle
        if low == 0:
            return _MISSING
        found: V | _Missing = chain[2 * low - 1]
        return found

    def __getitem__(self, key: K) -> V:
        # The newest write's value, when this view is at or past it, is read
        # here rather than through _lookup: the common case, without the frame
        # (v4.3, TD-113).
        chain = self._store.chains.get(key)
        if chain is None:
            raise KeyError(key)
        value: Any = chain[-1] if chain[-2] <= self._version else self._lookup(key)
        if value is _MISSING:
            raise KeyError(key)
        found: V = value
        return found

    @overload
    def get(self, key: K, /) -> V | None: ...

    @overload
    def get(self, key: K, default: V, /) -> V: ...

    @overload
    def get(self, key: K, default: D, /) -> V | D: ...

    def get(self, key: K, default: object = None) -> object:
        """``self[key]``, or ``default`` when the key is absent.

        ``Mapping.get``'s answer, read as :meth:`__getitem__` reads: the mixin
        raised and caught a ``KeyError`` for every absent key, about a
        microsecond each, and the pipeline asks after absent keys on every
        event (v4.3, TD-113). An unhashable key raises ``TypeError``, as it did.
        """

        chain = self._store.chains.get(key)
        if chain is None:
            return default
        value = chain[-1] if chain[-2] <= self._version else self._lookup(key)
        return default if value is _MISSING else value

    def __contains__(self, key: object) -> bool:
        # An annotated local, not ``cast``, which is a call (v4.3, TD-116).
        probe: Any = key
        try:
            chain = self._store.chains.get(probe)
        except TypeError:  # unhashable key
            return False
        if chain is None:
            # Never written: absent from every version.
            return False
        if chain[-2] <= self._version:
            return chain[-1] is not _MISSING
        return self._lookup(probe) is not _MISSING

    def __len__(self) -> int:
        return self._size

    def _live(self) -> Iterator[tuple[K, V | _Missing]]:
        """Each insertion this view can see that is still its key's current one.

        Yields ``(key, value)`` with ``value`` possibly the tombstone; callers
        skip those. An insertion is current for this view when it is the key's
        newest insertion at or before the view's version -- an earlier one was
        superseded by a delete and a re-insert, which moved the key to the end.
        """

        store = self._store
        version = self._version
        reinsertions = store.reinsertions
        lookup = self._lookup
        for key, inserted_at in zip(store.keys, store.inserted_at, strict=False):
            if inserted_at > version:
                # Insertions are in ascending version order; nothing later is
                # visible to this view.
                return
            history = reinsertions.get(key)
            if history is not None:
                # Inserted more than once: only the insertion current at this
                # view's version places the key.
                if history[-1] <= version:
                    current = history[-1]
                else:
                    current = history[bisect_right(history, version) - 1]
                if inserted_at != current:
                    continue
            yield key, lookup(key)

    def __iter__(self) -> Iterator[K]:
        for key, value in self._live():
            if value is not _MISSING:
                yield key

    def _iter_items(self) -> Iterator[tuple[K, V]]:
        """Every live ``(key, value)`` pair, resolving each key once.

        ``Mapping``'s default views iterate the keys and then index the map,
        which resolves every key twice: once to decide it is present, once to
        read it. On a persistent map a resolution is a chain probe rather than a
        hash lookup, so paying for it twice is worth avoiding -- it made
        ``values()`` over a 500-entry map about 1.7x slower than it needed to
        be, which showed up as a regression in every reader that scans a whole
        map. :meth:`items` and :meth:`values` are built on this.
        """

        for key, value in self._live():
            if value is not _MISSING:
                yield key, value  # type: ignore[misc]

    def items(self) -> ItemsView[K, V]:
        """A view of the map's items, iterating with one lookup per entry."""

        return _PersistentItemsView(self)

    def values(self) -> ValuesView[V]:
        """A view of the map's values, iterating with one lookup per entry."""

        return _PersistentValuesView(self)

    # -- writes -------------------------------------------------------------

    def set(self, key: K, value: V) -> PersistentMap[K, V]:
        """Return a new map with ``key`` bound to ``value``."""

        store = self._store
        size = self._size
        # A rebase is due by the rule at _REBASE_FACTOR, read inline: this runs
        # on every write (v4.3, TD-113).
        if (
            self._version != store.live_version
            or store.entries > _REBASE_FACTOR * size + _REBASE_SLACK
        ):
            return self._branch().set(key, value)

        version = self._version + 1
        chain = store.chains.get(key)
        if chain is None:
            store.chains[key] = [version, value]
            store.keys.append(key)
            store.inserted_at.append(version)
            size += 1
        else:
            if chain[-1] is _MISSING:
                # A re-insert: the key moves to the end, as it would in a dict.
                store.keys.append(key)
                store.inserted_at.append(version)
                history = store.reinsertions.get(key)
                if history is None:
                    # Its first insertion was its chain's first write.
                    store.reinsertions[key] = [chain[0], version]
                else:
                    history.append(version)
                size += 1
            chain.append(version)
            chain.append(value)
        store.entries += 1
        store.live_version = version
        if store.journal is not None:
            store.journal.keys.append(key)
        # The new view, built inline rather than through _view.
        view: PersistentMap[K, V] = _new(PersistentMap)
        view._store = store
        view._version = version
        view._size = size
        return view

    def delete(self, key: K) -> PersistentMap[K, V]:
        """Return a new map without ``key``. Raises ``KeyError`` if absent."""

        # Read as __getitem__ reads, the chain kept for the write (v4.4, FUT-054).
        chain = self._store.chains.get(key)
        if chain is None:
            raise KeyError(key)
        if (chain[-1] if chain[-2] <= self._version else self._lookup(key)) is _MISSING:
            raise KeyError(key)
        return self._without(key, chain)

    def _without(self, key: K, chain: list[Any]) -> PersistentMap[K, V]:
        """This map without ``key``, which it holds, written in ``chain``."""

        store = self._store
        if (
            self._version != store.live_version
            or store.entries > _REBASE_FACTOR * self._size + _REBASE_SLACK
        ):
            return self._branch().delete(key)

        version = self._version + 1
        chain.append(version)
        chain.append(_MISSING)
        store.entries += 1
        store.live_version = version
        if store.journal is not None:
            store.journal.keys.append(key)
        view: PersistentMap[K, V] = _new(PersistentMap)
        view._store = store
        view._version = version
        view._size = self._size - 1
        return view

    # -- conversion ---------------------------------------------------------

    def to_dict(self) -> dict[K, V]:
        """Return this map's contents as a plain ``dict``, in insertion order."""

        return dict(self._iter_items())

    def __serializable__(self) -> dict[K, V]:
        """Serialize exactly as the ``dict`` field this map replaced.

        A map whose keys are not valid JSON object keys is still rejected by
        the encoder rather than stringified; a type with such keys declares its
        own projection instead (see :class:`~alphalab.oms.book.OrderBook`).
        """

        return self.to_dict()

    def __repr__(self) -> str:
        return f"PersistentMap({self.to_dict()!r})"


def marked(entries: PersistentMap[Any, Any]) -> Mark | None:
    """Where ``entries`` stands, for :func:`written_since` to be asked about later.

    ``None`` for a view that is not the newest of its store: what is written after
    it is written to another line.
    """

    store = entries._store
    if entries._version != store.live_version:
        return None
    journal = store.journal
    if journal is None:
        journal = store.journal = _Journal(entries._version)
    return journal, journal.offset + entries._version


def written_since[Key: Hashable](mark: Mark, now: PersistentMap[Key, Any]) -> list[Key] | None:
    """The keys written after ``mark`` was taken, up to ``now``: each as often as it was.

    ``None`` when that cannot be told: ``now`` is no later view of the line marked,
    or more has been written since than is noted.
    """

    journal, place = mark
    if now._store.journal is not journal:
        return None
    start = journal.start
    reached = journal.offset + now._version
    if not start <= place <= reached:
        return None
    return journal.keys[place - start : reached - start]


def keep(entries: PersistentMap[Any, Any], reader: str, value: object) -> None:
    """Keep ``value``, worked out from ``entries``, for ``reader`` to be given back.

    In the place of what it kept before. Not kept when :func:`marked` has no answer:
    nothing could be told of it later.
    """

    mark = marked(entries)
    if mark is not None:
        journal, place = mark
        journal.kept[reader] = place, value


def kept_since[Key: Hashable](
    entries: PersistentMap[Key, Any], reader: str
) -> tuple[Any, list[Key]] | None:
    """What ``reader`` last kept of the line ``entries`` is of, and the keys written since.

    ``None`` when it kept nothing, or :func:`written_since` cannot tell.
    """

    journal = entries._store.journal
    if journal is None or reader not in journal.kept:
        return None
    place, value = journal.kept[reader]
    written = written_since((journal, place), entries)
    return None if written is None else (value, written)


class _PersistentItemsView(ItemsView[K, V]):
    """``ItemsView`` that iterates a :class:`PersistentMap` in one pass."""

    __slots__ = ("_source",)

    def __init__(self, mapping: PersistentMap[K, V]) -> None:
        super().__init__(mapping)
        self._source = mapping

    def __iter__(self) -> Iterator[tuple[K, V]]:
        return self._source._iter_items()


class _PersistentValuesView(ValuesView[V]):
    """``ValuesView`` that iterates a :class:`PersistentMap` in one pass."""

    __slots__ = ("_source",)

    def __init__(self, mapping: PersistentMap[Any, V]) -> None:
        super().__init__(mapping)
        self._source = mapping

    def __iter__(self) -> Iterator[V]:
        for _, value in self._source._iter_items():
            yield value


class PersistentSet(AbstractSet[T]):
    """Immutable set with O(1) amortized add/discard and structural sharing.

    The frozenset counterpart of :class:`PersistentMap`, and backed by one.
    Unlike ``frozenset`` it iterates in insertion order, so states holding one
    serialize deterministically.
    """

    __slots__ = ("_members",)

    _members: PersistentMap[T, None]

    def __init__(self, members: Iterable[T] = ()) -> None:
        self._members = PersistentMap((member, None) for member in members)

    @classmethod
    def _wrap(cls, members: PersistentMap[T, None]) -> PersistentSet[T]:
        wrapped: PersistentSet[T] = _new(cls)
        wrapped._members = members
        return wrapped

    @classmethod
    def _single(cls, member: T) -> PersistentSet[T]:
        """``PersistentSet((member,))``, its one-entry store built directly.

        The store, the view and the set :class:`PersistentMap`'s constructor
        builds from one pair, without the generator, the ``Mapping`` test and the
        loop: the OMS starts an asset's working set this way for every order
        placed in an asset with none working (v4.3, WS-15, TD-139).
        """

        members: PersistentMap[T, None] = _new(PersistentMap)
        members._store = _Store({member: [0, None]}, [member], [0], 0, 1)
        members._version = 0
        members._size = 1
        return cls._wrap(members)

    def add(self, member: T) -> PersistentSet[T]:
        """Return a new set containing ``member``."""

        if member in self._members:
            return self
        wrapped: PersistentSet[T] = _new(PersistentSet)
        wrapped._members = self._members.set(member, None)
        return wrapped

    def discard(self, member: T) -> PersistentSet[T]:
        """Return a new set without ``member``; a no-op if it is absent."""

        members = self._members
        try:
            chain = members._store.chains.get(member)
        except TypeError:  # an unhashable member is in no set
            return self
        if chain is None:
            return self
        newest = chain[-1] if chain[-2] <= members._version else members._lookup(member)
        if newest is _MISSING:
            return self
        wrapped: PersistentSet[T] = _new(PersistentSet)
        wrapped._members = members._without(member, chain)
        return wrapped

    def __contains__(self, member: object) -> bool:
        return member in self._members

    def __iter__(self) -> Iterator[T]:
        return iter(self._members)

    def __len__(self) -> int:
        return self._members._size

    def __serializable__(self) -> tuple[T, ...]:
        """Serialize as the ordered sequence of members.

        A set has no JSON form of its own, and a mapping key is not always
        JSON-safe (``OrderId`` is a dataclass), so the members serialize as an
        array in insertion order -- deterministic, and reconstructible.
        """

        return tuple(self)

    def __repr__(self) -> str:
        return f"PersistentSet({list(self)!r})"
