"""Checkpoints of a long run that grow with what changed, not with the run (ledger PRF-004).

A run's snapshot (:mod:`alphalab.runtime.run_snapshot`) holds everything the
run kept, from its first record. Taken every ``n`` records, ``k`` checkpoints
write every log entry up to ``k`` times over -- quadratic in the run's length,
the cost ADR-0029 decision 8 measured and refused to pay per event.

A chain of checkpoints
----------------------
The first checkpoint of a chain is a **base**: the complete run snapshot. Each
one after it is a **segment**: the run snapshot of the same state with every log
cut to the entries appended since the checkpoint before it -- captured by the
run snapshot's own capture, so the format has one authority -- and, for each
log, where those entries start and end in the log's whole history and how many
of its entries the run has dropped (:mod:`alphalab.runtime.retention`).
Everything that is not a log is written whole in every segment -- positions,
cash, working orders, latest quotes: what the run *is*, rather than what it did
-- except the state that grows with every order the run places.

Per-order state (v3.13, ledger PRF-011)
---------------------------------------
The order book, the completed orders and the execution reports by order hold an
entry for every order the run ever placed, and until v3.13 every segment wrote
them whole: about a kilobyte per order, per segment, so a long session's
segments grew with its order count. Each of them is keyed, only ever grows, and
keeps every entry where it was first placed, so a segment now writes only the
entries added or replaced since the checkpoint before it, and a reader puts each
at its key. The :class:`CheckpointMark` holds, by reference, the maps the next
segment compares against (v4.4: the maps and not a list of their entries, so
that what a map keeps as bytes is not read back to be held, or compared --
:mod:`alphalab.common.packed`); a mark rebuilt from its digest and ends alone has
none, and the segment after it writes those maps whole -- as it does whenever an
entry is found removed or moved, which the run never does. A segment therefore
costs the size of the run's current state plus what it appended and changed,
whatever the run's length.

Each payload names its predecessor's digest -- SHA-256 of its exact text, which
is what :class:`~alphalab.persistence.run_store.RunStateStore` records beside
it -- so a chain is read only whole and in order: a missing, reordered,
substituted or altered checkpoint is refused, saying where the chain breaks.
Reading a chain stitches each log back together -- the base's entries, then
each segment's -- keeps what the run had kept, and decodes the result with the
run snapshot's own decoder. The state restored is the state a full capture would
have restored, and the merged payload is that capture's, value for value. A
segment declares the schema versions its own entries are written at, so the
merged payload declares the highest any checkpoint of the chain did (v4.4,
ADR-0092): an entry that needed one stays readable whichever checkpoint wrote it.

Starting a new chain -- writing a new base -- is the caller's decision, as
persisting is (ADR-0029): it bounds how many segments a restore reads. Nothing
here writes anywhere: a payload is a string, stored by whatever store the caller
uses, under whatever sequence the caller chooses.

The schedule a chain continues under (v4.3, ADR-0053)
-----------------------------------------------------
A backtest's schedule is a driver input that its record does not name, so a
chain restored and continued under another schedule continued as another run
with nothing to refuse it (ledger FUT-046). Given the run's
:class:`~alphalab.runtime.schedule_check.ScheduleBinding`, :func:`checkpoint`
records it in the envelope -- version 3 -- and :func:`restore_checkpoints` holds
the binding of the schedule supplied to it, as a paused replay holds its own.
Every checkpoint of a chain that records one records the same. Given none, a
checkpoint is written exactly as version 2 wrote it, so a chain written without
one, by this release or an earlier one, is read and restored as before and its
schedule is :attr:`~alphalab.runtime.schedule_check.ScheduleVerification.UNRECORDED`.

Nothing here mints an identifier, reads a clock or contacts anything.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.constants import DEFAULT_ENCODING
from alphalab.common.evolve import evolve
from alphalab.common.packed import changed_since
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.common.serialization import to_serializable
from alphalab.oms.book import OrderBook
from alphalab.persistence.decode import as_int, as_mapping, as_sequence, as_str, require
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.runtime.run import RunState
from alphalab.runtime.run_snapshot import RunObjects, RunSnapshot
from alphalab.runtime.run_snapshot import _decoded as run_decoded
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.runtime.run_snapshot import restore as restore_run
from alphalab.runtime.schedule_check import (
    ScheduleBinding,
    ScheduleVerification,
    verify_schedule_binding,
)
from alphalab.runtime.snapshot import _RETAINED

__all__ = [
    "CHECKPOINT_SCHEMA",
    "CheckpointMark",
    "chain_schedule_verification",
    "checkpoint",
    "checkpoint_schedule",
    "read_checkpoints",
    "restore_checkpoints",
]

#: Version of the checkpoint envelope: the chain fields, the log ranges and the
#: per-order maps around a run snapshot, which carries its own version. Version
#: 2 (v3.13) writes the per-order maps by their changes (ledger PRF-011); a
#: version-1 checkpoint wrote them whole, and is read as such. Version 3 (v4.3,
#: ADR-0053) adds the binding of the schedule the run was given, and is written
#: only when one is given: a checkpoint given none is version 2, byte for byte.
CHECKPOINT_SCHEMA: Final = 3

#: The version a checkpoint given no schedule binding is written as.
_UNBOUND: Final = 2

#: Every checkpoint version a release wrote, each read by this one.
_READABLE: Final = frozenset({1, _UNBOUND, CHECKPOINT_SCHEMA})

#: Every log a checkpoint cuts, and where its entries sit in a run snapshot's
#: primitives -- one entry per log entry (pinned by
#: ``tests/regression/test_checkpoints.py``).
_LOGS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("market.history", ("pipeline", "market", "history")),
    ("market.events", ("pipeline", "market", "events")),
    ("allocation.history", ("pipeline", "allocation", "history")),
    ("allocation.events", ("pipeline", "allocation", "events")),
    ("risk.history", ("pipeline", "risk", "history")),
    ("risk.events", ("pipeline", "risk", "events")),
    ("oms.history", ("pipeline", "oms", "history")),
    ("oms.events", ("pipeline", "oms", "events")),
    ("execution.history", ("pipeline", "execution", "history")),
    ("execution.events", ("pipeline", "execution", "events")),
    ("portfolio.events", ("pipeline", "portfolio", "events")),
    ("portfolio.ledger.transactions", ("pipeline", "portfolio", "transactions")),
    ("fills", ("pipeline", "fills")),
    ("trades", ("pipeline", "trades")),
    ("trade_records", ("pipeline", "trade_records")),
    ("portfolio_snapshots", ("pipeline", "portfolio_snapshots")),
    ("steps", ("steps",)),
    ("skipped", ("skipped",)),
)

#: The run's own logs, as opposed to the pipeline's.
_RUN_LOGS: Final = frozenset({"steps", "skipped"})

#: The per-order state a segment writes by its changes, and where it sits in a
#: run snapshot's primitives. Pinned by ``tests/regression/test_checkpoints.py``.
_MAPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("oms.orders", ("pipeline", "oms", "orders")),
    ("oms.completed_orders", ("pipeline", "oms", "completed_orders")),
    ("execution.reports", ("pipeline", "execution", "reports")),
)

#: Where a run snapshot's primitives declare a schema version: its own, and that
#: of each payload it holds.
_VERSIONED: Final[tuple[tuple[str, ...], ...]] = (
    (),
    ("pipeline",),
    ("pipeline", "allocation"),
    ("pipeline", "oms"),
    ("pipeline", "portfolio"),
)

#: Each per-order map, by its name in :data:`_MAPS`.
type _Maps = dict[str, PersistentMap[Any, Any]]


class _OfMaps:
    """The slot of a mark :func:`checkpoint` made: the per-order maps it was taken of."""

    __slots__ = ("_maps",)

    _maps: _Maps


@dataclass(frozen=True, slots=True)
class CheckpointMark(_OfMaps):
    """Where a checkpoint left off: what the next checkpoint of the chain builds on.

    Attributes:
        sequence: The checkpoint's position in its chain; the base is ``0``.
        digest: SHA-256 of the checkpoint's payload, which the next one names.
        ends: Each log's length over the run's whole history -- dropped entries
            included -- when the checkpoint was taken.
        entries: Each per-order map's entries when the checkpoint was taken,
            held by reference and written nowhere: what the next segment
            compares against to write only what changed (v3.13). A mark built
            from ``sequence``, ``digest`` and ``ends`` alone -- after a restart,
            say -- has none, and the next segment writes those maps whole. The
            mark :func:`checkpoint` returns holds the maps themselves, and lists
            their entries when it is asked to (v4.4).
    """

    sequence: int
    digest: str
    ends: Mapping[str, int]
    entries: Mapping[str, tuple[tuple[Any, Any], ...]] = field(
        default_factory=dict, compare=False, repr=False
    )

    if not TYPE_CHECKING:  # hidden from a type checker, which a misspelt name should fail

        def __getattr__(self, name: str) -> Any:
            # Asked only for a slot not yet written: the entries of a mark that
            # holds the maps, listed once and then kept.
            if name != "entries":
                raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")
            entries = {
                name: tuple((key, key) for key in held)
                if name == "oms.completed_orders"
                else tuple(held.items())
                for name, held in self._maps.items()
            }
            object.__setattr__(self, "entries", entries)
            return entries


def _mark(sequence: int, digest: str, ends: Mapping[str, int], maps: _Maps) -> CheckpointMark:
    """The mark of a checkpoint taken of a run holding ``maps``."""

    mark: CheckpointMark = object.__new__(CheckpointMark)
    for name, value in (("sequence", sequence), ("digest", digest), ("ends", ends)):
        object.__setattr__(mark, name, value)
    object.__setattr__(mark, "_maps", maps)
    return mark


def _marked(mark: CheckpointMark) -> _Maps:
    """The per-order maps ``mark`` was taken of: none for one that records no entries."""

    held: _Maps | None = getattr(mark, "_maps", None)
    if held is not None:
        return held
    # One built from a list of entries, as a mark was until v4.4.
    return {
        name: PersistentMap((key, None) for key, _ in entries)
        if name == "oms.completed_orders"
        else PersistentMap(entries)
        for name, entries in mark.entries.items()
    }


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode(DEFAULT_ENCODING)).hexdigest()


def _logs_of(state: RunState) -> dict[str, AppendOnlyLog[Any]]:
    logs: dict[str, AppendOnlyLog[Any]] = {
        name: read(state.pipeline) for name, read, _ in _RETAINED
    }
    logs["steps"] = state.steps
    logs["skipped"] = state.skipped
    return logs


def _cut(state: RunState, starts: Mapping[str, int]) -> RunState:
    """``state`` with each log holding only its entries from ``starts[name]`` on."""

    pipeline = state.pipeline
    for name, read, write in _RETAINED:
        log = read(pipeline)
        pipeline = write(pipeline, AppendOnlyLog(log[starts[name] - log.dropped :]))
    steps, skipped = state.steps, state.skipped
    return evolve(
        state,
        pipeline=pipeline,
        steps=AppendOnlyLog(steps[starts["steps"] - steps.dropped :]),
        skipped=AppendOnlyLog(skipped[starts["skipped"] - skipped.dropped :]),
    )


def _maps_of(state: RunState) -> _Maps:
    """Each per-order map, by reference; a completed order's is its identifier's place alone."""

    oms = state.pipeline.oms
    return {
        "oms.orders": oms.orders._orders,
        "oms.completed_orders": oms.completed_orders._members,
        "execution.reports": state.pipeline.execution.reports,
    }


def _with_entries(state: RunState, chosen: Mapping[str, list[tuple[Any, Any]]]) -> RunState:
    """``state`` with each per-order map in ``chosen`` holding only the given entries."""

    pipeline = state.pipeline
    oms, execution = pipeline.oms, pipeline.execution
    if "oms.orders" in chosen:
        book = OrderBook()
        for _, order in chosen["oms.orders"]:
            book = book.add(order)
        oms = evolve(oms, orders=book)
    if "oms.completed_orders" in chosen:
        oms = evolve(
            oms, completed_orders=PersistentSet(key for key, _ in chosen["oms.completed_orders"])
        )
    if "execution.reports" in chosen:
        execution = evolve(execution, reports=PersistentMap(chosen["execution.reports"]))
    return evolve(state, pipeline=evolve(pipeline, oms=oms, execution=execution))


def _place(run: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    node = run
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value


def _declared(run: Mapping[str, Any], path: tuple[str, ...]) -> int:
    """The schema version declared at ``path``; ``0``, for its own reader to refuse, if none is."""

    node: Any = run
    for key in path:
        node = node.get(key) if isinstance(node, Mapping) else None
    version = node.get("schema_version") if isinstance(node, Mapping) else None
    return version if isinstance(version, int) and not isinstance(version, bool) else 0


def _find(run: Mapping[str, Any], path: tuple[str, ...], where: str) -> Sequence[Any]:
    node: Any = run
    for key in path:
        node = as_mapping(node, where)
        node = require(node, key)
    return as_sequence(node, f"{where}.{'.'.join(path)}")


def checkpoint(
    state: RunState,
    previous: CheckpointMark | None = None,
    *,
    schedule: ScheduleBinding | None = None,
) -> tuple[str, CheckpointMark]:
    """The payload of the next checkpoint of ``state``, and the mark the one after builds on.

    With no ``previous`` mark, a base: the complete run snapshot. After one, a
    segment holding each log's entries appended since ``previous`` and the rest
    of the state whole. Pure: nothing is stored, minted or mutated.

    ``schedule`` (v4.3, ADR-0053) is the binding of the schedule the run was
    given -- :attr:`~alphalab.backtesting.schedule.RunSchedule.binding` of the
    effective schedule its cursor applies -- recorded in the envelope (version
    3), so that :func:`restore_checkpoints` refuses to continue the chain under
    another. Every checkpoint of one chain is given the same. Not given, the
    payload is version 2's, byte for byte.

    Raises:
        StateDecodeError: If ``previous`` covers a log further than ``state``
            has reached -- a mark of another run, or of a later state.
    """

    logs = _logs_of(state)
    ends = {name: log.dropped + len(log) for name, log in logs.items()}
    held = _maps_of(state)
    maps = {name: {"size": len(held[name]), "whole": True} for name, _ in _MAPS}
    if previous is None:
        starts = {name: log.dropped for name, log in logs.items()}
        run = to_serializable(capture_run(state))
        kind, sequence, before = "base", 0, None
    else:
        starts = {}
        for name, log in logs.items():
            covered = previous.ends.get(name)
            if covered is None or covered > ends[name]:
                raise StateDecodeError(
                    f"The previous checkpoint covers {name} to entry {covered}, and this state "
                    f"holds {ends[name]} of them. A segment continues the chain of its own run, "
                    "from a mark no later than the state it is taken of."
                )
            starts[name] = max(covered, log.dropped)
        # Whole when nothing was recorded to compare against, or when an entry the
        # previous checkpoint held is gone or has moved.
        chosen: dict[str, list[tuple[Any, Any]]] = {}
        marked = _marked(previous)
        for name, _ in _MAPS:
            changed = changed_since(marked[name], held[name]) if name in marked else None
            if changed is not None:
                chosen[name] = changed
                maps[name]["whole"] = False
        run = to_serializable(capture_run(_with_entries(_cut(state, starts), chosen)))
        # The cut logs dropped nothing; the counts are the run's.
        run["pipeline"]["dropped"] = {
            name: logs[name].dropped for name, _, _ in _RETAINED if logs[name].dropped
        }
        run["dropped"] = {
            name: logs[name].dropped for name in ("skipped", "steps") if logs[name].dropped
        }
        kind, sequence, before = "segment", previous.sequence + 1, previous.digest
    envelope: dict[str, Any] = {
        "schema_version": _UNBOUND if schedule is None else CHECKPOINT_SCHEMA,
        "kind": kind,
        "sequence": sequence,
        "previous": before,
        "logs": {
            name: {"start": starts[name], "end": ends[name], "dropped": logs[name].dropped}
            for name, _ in _LOGS
        },
        "maps": maps,
        "run": run,
    }
    if schedule is not None:
        envelope["schedule"] = {"scheme": schedule.scheme, "digest": schedule.digest}
    payload = serialize(envelope)
    return payload, _mark(sequence, _digest(payload), ends, held)


def _binding(payload: Mapping[str, Any], version: int, where: str) -> ScheduleBinding | None:
    """The schedule binding a version-3 envelope records; ``None`` for an earlier version."""

    if version != CHECKPOINT_SCHEMA:
        return None
    recorded = as_mapping(require(payload, "schedule"), f"{where}.schedule")
    digest = require(recorded, "digest")
    try:
        return ScheduleBinding(
            as_str(require(recorded, "scheme"), f"{where}.schedule.scheme"),
            None if digest is None else as_str(digest, f"{where}.schedule.digest"),
        )
    except ValueError as refused:
        raise StateDecodeError(f"{where}.schedule: {refused}") from None


def _ranges(value: Any, where: str) -> dict[str, tuple[int, int, int]]:
    payload = as_mapping(value, where)
    names = {name for name, _ in _LOGS}
    unknown = sorted(set(payload) - names)
    missing = sorted(names - set(payload))
    if unknown or missing:
        raise StateDecodeError(
            f"{where} must name exactly the logs a checkpoint cuts: missing {missing}, "
            f"unknown {unknown}."
        )
    ranges: dict[str, tuple[int, int, int]] = {}
    for name, _ in _LOGS:
        entry = as_mapping(payload[name], f"{where}.{name}")
        start = as_int(require(entry, "start"), f"{where}.{name}.start")
        end = as_int(require(entry, "end"), f"{where}.{name}.end")
        dropped = as_int(require(entry, "dropped"), f"{where}.{name}.dropped")
        if not 0 <= dropped <= start <= end:
            raise StateDecodeError(
                f"{where}.{name} says entries {start} to {end} after dropping {dropped}; a range "
                "starts no earlier than what was dropped and ends no earlier than it starts."
            )
        ranges[name] = (start, end, dropped)
    return ranges


def _map_header(value: Any, where: str) -> dict[str, tuple[int, bool]]:
    payload = as_mapping(value, where)
    names = {name for name, _ in _MAPS}
    if set(payload) != names:
        raise StateDecodeError(
            f"{where} must name exactly the per-order maps a checkpoint writes: "
            f"{sorted(names)}, not {sorted(payload)}."
        )
    header: dict[str, tuple[int, bool]] = {}
    for name, _ in _MAPS:
        entry = as_mapping(payload[name], f"{where}.{name}")
        size = as_int(require(entry, "size"), f"{where}.{name}.size")
        whole = require(entry, "whole")
        if size < 0 or not isinstance(whole, bool):
            raise StateDecodeError(f"{where}.{name} is not a size and a whole flag: {entry!r}.")
        header[name] = (size, whole)
    return header


def _keyed(name: str, run: Mapping[str, Any], path: tuple[str, ...], where: str) -> list[Any]:
    """A per-order map's entries in a payload, each as ``(key text, entry)``."""

    node: Any = run
    for key in path:
        node = require(as_mapping(node, where), key)
    if name == "execution.reports":
        return [
            (as_str(key, f"{where} key"), value) for key, value in as_mapping(node, where).items()
        ]
    entries = as_sequence(node, f"{where}.{'.'.join(path)}")
    if name == "oms.orders":
        return [(serialize(require(as_mapping(item, where), "order_id")), item) for item in entries]
    return [(serialize(item), item) for item in entries]


def read_checkpoints(payloads: Sequence[str]) -> RunSnapshot:
    """The run snapshot a chain of checkpoints records, verified link by link.

    ``payloads`` is the chain in order: its base, then every segment after it.

    Raises:
        StateDecodeError: If the chain is empty, does not start with a base,
            skips, repeats or reorders a checkpoint, names a predecessor other
            than the payload before it, leaves a gap or an overlap in a log,
            records two schedule bindings, or holds a payload the run
            snapshot's decoder refuses.
    """

    return _read_chain(payloads)[0]


def checkpoint_schedule(payloads: Sequence[str]) -> ScheduleBinding | None:
    """The schedule binding a chain records (v4.3, ADR-0053), or ``None`` if it records none.

    Read from the verified chain, as :func:`read_checkpoints` reads it: the
    binding to give :meth:`~alphalab.backtesting.schedule.ScheduleCursor.start`
    as ``expected`` when the chain is continued.

    Raises:
        StateDecodeError: As :func:`read_checkpoints`.
    """

    return _read_chain(payloads)[1]


def _read_chain(payloads: Sequence[str]) -> tuple[RunSnapshot, ScheduleBinding | None]:
    """The run snapshot a chain records, and the schedule binding it records, if any."""

    if not payloads:
        raise StateDecodeError("No checkpoint was given; a chain starts with its base.")
    kept: dict[str, list[Any]] = {}
    covered: dict[str, tuple[int, int]] = {}
    merged: dict[str, dict[str, Any]] = {}
    previous: str | None = None
    run: dict[str, Any] = {}
    highest = dict.fromkeys(_VERSIONED, 0)
    bound: ScheduleBinding | None = None
    for sequence, text in enumerate(payloads):
        where = f"checkpoint {sequence}"
        payload = as_mapping(deserialize(text), where)
        version = require(payload, "schema_version")
        if isinstance(version, bool) or version not in _READABLE:
            raise StateDecodeError(
                f"{where} declares checkpoint schema {version!r}; this build reads "
                f"{sorted(_READABLE)}."
            )
        binding = _binding(payload, version, where)
        if binding is not None:
            if bound is not None and binding != bound:
                raise StateDecodeError(
                    f"{where} binds schedule {binding.digest} under {binding.scheme!r}, and an "
                    f"earlier checkpoint of the chain binds {bound.digest} under "
                    f"{bound.scheme!r}: one run was given one schedule."
                )
            bound = binding
        kind = as_str(require(payload, "kind"), f"{where}.kind")
        expected = "base" if sequence == 0 else "segment"
        if kind != expected or as_int(require(payload, "sequence"), f"{where}.sequence") != (
            sequence
        ):
            raise StateDecodeError(
                f"{where} is a {kind} numbered {payload.get('sequence')!r}; a chain is its base "
                "then its segments, numbered from zero without a gap."
            )
        named = require(payload, "previous")
        if named != previous:
            raise StateDecodeError(
                f"{where} follows a checkpoint with digest {named!r}, and the one before it in "
                f"this chain has digest {previous!r}. The chain is broken here: a checkpoint is "
                "missing, out of order, or altered."
            )
        ranges = _ranges(require(payload, "logs"), f"{where}.logs")
        run = dict(as_mapping(require(payload, "run"), f"{where}.run"))
        run["pipeline"] = dict(as_mapping(require(run, "pipeline"), f"{where}.run.pipeline"))
        highest = {path: max(seen, _declared(run, path)) for path, seen in highest.items()}
        for name, path in _LOGS:
            start, end, dropped = ranges[name]
            entries = list(_find(run, path, f"{where}.run"))
            if len(entries) != end - start:
                raise StateDecodeError(
                    f"{where}.logs.{name} says entries {start} to {end}, and the payload holds "
                    f"{len(entries)}."
                )
            if sequence == 0:
                if start != dropped:
                    raise StateDecodeError(
                        f"{where} is a base, so {name} starts at the first entry the run kept "
                        f"({dropped}), not at {start}."
                    )
                kept[name] = entries
            else:
                first, last = covered[name]
                if dropped < first or start != max(last, dropped):
                    raise StateDecodeError(
                        f"{where}.logs.{name} starts at {start} after dropping {dropped}; the "
                        f"chain so far holds entries {first} to {last}, so it continues at "
                        f"{max(last, dropped)} and has dropped at least {first}."
                    )
                kept[name] = kept[name][dropped - first :] + entries
            covered[name] = (dropped, end)
        # Version 1 wrote every per-order map whole; version 2 says which it did.
        header = (
            {name: (None, True) for name, _ in _MAPS}
            if version == 1
            else _map_header(require(payload, "maps"), f"{where}.maps")
        )
        for name, path in _MAPS:
            size, whole = header[name]
            entries = _keyed(name, run, path, f"{where}.run")
            if whole:
                merged[name] = dict(entries)
            elif sequence == 0:
                raise StateDecodeError(f"{where} is a base, so it writes {name} whole.")
            else:
                # An entry already held stays where it is; a new one goes last.
                merged[name].update(entries)
            if size is not None and len(merged[name]) != size:
                raise StateDecodeError(
                    f"{where}.maps.{name} says the run held {size} entries, and the chain "
                    f"holds {len(merged[name])}: a change was lost or invented."
                )
        previous = _digest(text)
    for name, path in _LOGS:
        _place(run, path, kept[name])
    for name, path in _MAPS:
        held = merged[name]
        _place(run, path, dict(held) if name == "execution.reports" else list(held.values()))
    pipeline_dropped = {name: covered[name][0] for name, _, _ in _RETAINED if covered[name][0]}
    run_dropped = {name: covered[name][0] for name in sorted(_RUN_LOGS) if covered[name][0]}
    if (
        dict(as_mapping(require(run["pipeline"], "dropped"), "run.pipeline.dropped"))
        != pipeline_dropped
        or dict(as_mapping(require(run, "dropped"), "run.dropped")) != run_dropped
    ):
        raise StateDecodeError(
            "The last checkpoint's dropped counts disagree with its log ranges; the payload "
            "was not written by checkpoint()."
        )
    for path, version in highest.items():
        if version > _declared(run, path):
            _place(run, (*path, "schema_version"), version)
            if not path:
                run.setdefault("schedule_binding", None)  # which version 5 did not write
    return run_decoded(run, merged=len(payloads) > 1), bound


def restore_checkpoints(
    payloads: Sequence[str],
    objects: RunObjects,
    *,
    instruments_digest: str | None = None,
    schedule_binding: ScheduleBinding | None = None,
) -> RunState:
    """The run state a chain of checkpoints records: :func:`read_checkpoints`, then restore.

    ``instruments_digest`` holds the supplied registry to the terms it names
    (FUT-041); a chain records none of its own, being the run's snapshot.

    ``schedule_binding`` (v4.3, ADR-0053) is the binding of the schedule the
    chain is to continue under -- ``schedule.binding``. A chain that recorded
    one holds it to that binding, refusing another schedule, none where the run
    had one, or one where it had none, before any live object is touched;
    given none, such a chain is refused, since continuing it without its
    schedule would lose every input it still had to apply. A chain that
    recorded none (version 2 and earlier, or written without one) is not
    checked: :func:`chain_schedule_verification` reports it ``UNRECORDED``.

    Raises:
        StateDecodeError: As :func:`read_checkpoints`; if the chain's schedule
            binding is not the one supplied, or none is supplied for a chain
            that recorded one; or if a live object is missing or of the wrong
            type, or the registry's terms are not the ones named.
    """

    snapshot, recorded = _read_chain(payloads)
    # A run that records its schedule's binding in its own record (v4.4, FUT-047)
    # is held to it as a chain's envelope binding is: the two, when both are
    # there, are the same run's and agree.
    held = snapshot.schedule_binding
    if held is not None:
        if recorded is not None:
            verify_schedule_binding(held, recorded)
        recorded = held
    if recorded is not None:
        if schedule_binding is None:
            raise StateDecodeError(
                f"The chain was checkpointed bound to schedule {recorded.digest} under "
                f"{recorded.scheme!r}, and no schedule binding was supplied: pass the binding "
                "of the schedule it continues under, schedule.binding."
            )
        verify_schedule_binding(recorded, schedule_binding)
    return restore_run(snapshot, objects, instruments_digest=instruments_digest)


def chain_schedule_verification(
    payloads: Sequence[str], schedule_binding: ScheduleBinding
) -> ScheduleVerification:
    """How a chain would hold the schedule ``schedule_binding`` binds, if continued under it.

    ``DECLARED`` when the chain recorded this binding, ``NONE_GIVEN`` when it
    recorded that the run had no schedule and none is bound, ``UNRECORDED``
    when it recorded none -- never ``VERIFIED``, since a chain's record is not
    checked here against the schedule itself.

    Raises:
        StateDecodeError: As :func:`read_checkpoints`, or if the chain recorded
            another binding.
    """

    return verify_schedule_binding(_read_chain(payloads)[1], schedule_binding)
