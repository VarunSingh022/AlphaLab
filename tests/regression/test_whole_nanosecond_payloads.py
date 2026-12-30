"""A saved state says how it counts time, and is never read as another (v4.4, ADR-0092).

Every payload a release froze states its instants in decimal seconds, and every
one is read and written back as it was (``test_schema_upgrades_*``). This file
holds the rest of what ADR-0092 promises about them:

* a payload of an older version that states an instant as a count of whole
  nanoseconds is refused, wherever the instant stands: no release wrote one;
* the version that may state a count is written when one is held and not
  otherwise, and a payload declaring the other is refused;
* only the text a count is written as is one: no other spelling, and no number;
* migrating a payload changes its instants, the versions that state them and
  nothing else, and gives a payload that reads back as itself;
* a paused replay is not migrated, and says what to do instead.
"""

from __future__ import annotations

import copy
import importlib
import json
from collections.abc import Iterator
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, Final

import pytest

from alphalab.backtesting.algorithmic import ExecutionPlanError, book_from_primitives
from alphalab.broker import BrokerEngine, ExecutionOutcome, ReconciliationLog
from alphalab.broker import snapshot as broker
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.reconciliation import ExecutionDecision
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant, holds_whole_nanoseconds, restating
from alphalab.oms import snapshot as oms
from alphalab.persistence import StateDecodeError, serialize
from alphalab.persistence.migrate import to_whole_nanoseconds
from tests.regression import v4_3_0_workloads as workloads
from tests.regression.test_corrupt_payloads_are_refused import DECLARED, DECODERS, _changed

#: What upgrading a v3.9 payload says it could not carry is held by ``test_schema_upgrades``.
pytestmark = pytest.mark.filterwarnings("ignore::alphalab.persistence.upgrade.SchemaUpgradeWarning")

SNAPSHOTS: Final = Path(__file__).resolve().parents[1] / "fixtures" / "snapshots"
#: Every release before the one whose newest versions may state a count.
RELEASES: Final = tuple(
    sorted(
        folder.name
        for folder in SNAPSHOTS.iterdir()
        if tuple(int(part) for part in folder.name[1:].split(".")) < (4, 4, 0)
    )
)


def _module(name: str) -> Any:
    stem = Path(name).stem
    (module,) = [m for p, m in DECODERS.items() if stem == p or stem.startswith(p + "_")]
    return importlib.import_module(module)


def _read(name: str, payload: Any) -> Any:
    return _module(name).from_primitives(copy.deepcopy(payload))


#: Frozen to be refused: it holds amounts no version since can (``test_schema_upgrades``).
UNREADABLE: Final = "portfolio_fractional_yen.json"


def _payloads(release: str) -> list[tuple[str, Any]]:
    folder = SNAPSHOTS / release
    return [
        (path.name, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(folder.glob("*.json"))
        if path.name != UNREADABLE
    ]


def _numbers(node: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], float]]:
    entries = node.items() if isinstance(node, dict) else enumerate(node)
    for key, value in entries:
        if isinstance(value, dict | list):
            yield from _numbers(value, (*at, key))
        elif type(value) in (int, float):
            yield (*at, key), value


def _shape(at: tuple[Any, ...]) -> str:
    """Which field of which record: a path, with the place in a list or a map left out."""

    return ".".join("*" if isinstance(p, int) or len(p) == 36 else p for p in at)


def _instants(name: str, payload: Any) -> set[float]:
    """Every number the reader of ``payload`` takes for an instant."""

    found: set[float] = set()

    def noted(seconds: float) -> Instant:
        found.add(seconds)
        return Instant.nearest(seconds)

    with restating(noted):
        _read(name, payload)
    return found


#: What a payload carries as whoever wrote it gave it: a reader hands the text
#: back, and what it says is its owner's to read.
AS_GIVEN: Final = ("state.payload", "definition.parameters", "algorithms.")


# --------------------------------------------------------------------------- #
# An older version states no count
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("release", RELEASES)
def test_no_older_payload_may_state_an_instant_as_a_count(release: str) -> None:
    """Each kind of instant in each kind of payload, stated as its own count, one at a time."""

    tried: set[tuple[str, str]] = set()
    for name, payload in _payloads(release):
        if name.startswith("replay"):
            name, payload = "run.json", payload["run"]
        instants = _instants(name, payload)
        kind = _module(name).__name__
        for at, number in _numbers(payload):
            field = (kind, _shape(at))
            if number not in instants or at[-1] == "schema_version" or field in tried:
                continue
            tried.add(field)
            altered = _changed(payload, at, repr(Instant.nearest(float(number))))
            if any(given in field[1] for given in AS_GIVEN):
                assert not holds_whole_nanoseconds(_read(name, altered)), field
                continue
            with pytest.raises(DECLARED):
                _read(name, altered)
    assert len(tried) > 20


def test_no_older_replay_may_state_its_cursor_as_a_count() -> None:
    (payload,) = [p for name, p in _payloads("v4.3.0") if name == "replay_paused.json"]
    held = {name for name in payload if name.endswith("_time") or name == "current_timestamp"}
    places: list[tuple[Any, ...]] = [(name,) for name in sorted(held)]
    places += [("session", "start_time"), ("session", "end_time")]
    places += [("events", 0, "event", name) for name in ("timestamp", "old_timestamp")]
    refused = 0
    for at in places:
        node = payload
        for step in at[:-1]:
            node = node[step]
        if at[-1] not in node:
            continue
        with pytest.raises(StateDecodeError, match="which only version 4 states"):
            _read("replay.json", _changed(payload, at, repr(Instant.nearest(node[at[-1]]))))
        refused += 1
    assert refused >= 6


def test_no_older_algorithm_book_may_state_a_count() -> None:
    """Kept by its replay as it was written, and read, and refused, under its plan."""

    frozen = workloads.BY_FIXTURE["replay_execution_plan.json"]
    execution = frozen.inputs().execution
    assert execution is not None
    (book,) = [p for name, p in _payloads("v4.3.0") if name == "replay_execution_plan.json"]
    written = book["algorithms"]
    assert written["schema_version"] == 1
    assert book_from_primitives(written, execution).working
    only = "which only schema 2 states"
    places: list[tuple[tuple[Any, ...], str]] = [
        # What an algorithm's identity is made of refuses it sooner: it is another algorithm.
        (("working", 0, "parent", "timestamp"), "the payload was altered"),
        (("working", 0, "terms", "start"), "the payload was altered"),
        (("working", 0, "children", 0, "released_at"), only),
        (("fills", 0, 6), only),
    ]
    for at, refusal in places:
        node: Any = written
        for step in at:
            node = node[step]
        with pytest.raises(ExecutionPlanError, match=refusal):
            book_from_primitives(_changed(written, at, repr(Instant.nearest(node))), execution)


# --------------------------------------------------------------------------- #
# Each payload declares the version it is written at
# --------------------------------------------------------------------------- #

#: One payload of each kind, and the versions it is written at: without a count, and with one.
KINDS: Final = {
    "allocation.json": (3, 4),
    "broker.json": (2, 3),
    "fx_feed.json": (1, 2),
    "instrument_financed_book.json": (4, 5),
    "lifecycle.json": (2, 3),
    "live.json": (3, 4),
    "oms.json": (2, 3),
    "portfolio.json": (5, 6),
    "run_backtest.json": (5, 6),
}


def _migrated(name: str, payload: Any) -> Any:
    return json.loads(
        serialize(to_whole_nanoseconds(partial(_read, name, payload), Instant.nearest).state)
    )


@pytest.mark.parametrize("name", sorted(KINDS))
def test_a_payload_declares_the_version_its_instants_need(name: str) -> None:
    payload = dict(_payloads("v4.3.0"))[name]
    before, since = KINDS[name]
    assert payload["schema_version"] == before
    # Declaring the version that may state a count, and stating none.
    with pytest.raises(DECLARED, match=f"version {since}, and .* is written at version {before}"):
        _read(name, payload | {"schema_version": since} | _always_written(name))
    # Stating one, and declaring any version that could not, or none at all.
    counted = _migrated(name, payload)
    if name == "live.json":  # What it holds is its run's and its broker's: they say so.
        assert counted["schema_version"] == before
        assert counted["run"]["schema_version"] == KINDS["run_backtest.json"][1]
        assert counted["broker"]["schema_version"] == KINDS["broker.json"][1]
        return
    assert counted["schema_version"] == since
    for declared in range(1, since):
        with pytest.raises(DECLARED):
            _read(name, counted | {"schema_version": declared})


def _always_written(name: str) -> dict[str, Any]:
    """What the newer version of ``name`` always writes, as it writes it for nothing."""

    if name == "fx_feed.json":
        return {"curve_decisions": [], "discounts": [], "forwards": []}
    return {"schedule_binding": None} if name == "run_backtest.json" else {}


def test_the_pipeline_inside_a_run_declares_its_own() -> None:
    payload = dict(_payloads("v4.3.0"))["run_backtest.json"]
    counted = _migrated("run_backtest.json", payload)["pipeline"]
    pipeline = importlib.import_module("alphalab.runtime.snapshot")
    assert counted["schema_version"] == 10
    for declared in (8, 9):
        with pytest.raises(StateDecodeError, match="which only versions from 10 state"):
            pipeline.from_primitives(counted | {"schema_version": declared})
    with pytest.raises(StateDecodeError, match="is written at version 8"):
        pipeline.from_primitives(payload["pipeline"] | {"schema_version": 10})


@pytest.mark.parametrize(
    "written",
    [
        "1717419690000000000",
        "1717419690000000000 ns",
        "+1717419690000000000ns",
        "01717419690000000000ns",
        "1717419690000000000NS",
        "1717419690000000000ns\n",
        "1717419690.5ns",
        "-0ns",
        "\u0661ns",
        "ns",
        "",
        "1e9ns",
        "1_000ns",
        "9" * 40 + "ns",
    ],
)
def test_only_the_text_a_count_is_written_as_is_one(written: str) -> None:
    payload = dict(_payloads("v4.3.0"))
    for name in ("oms.json", "portfolio.json", "run_backtest.json", "broker.json"):
        counted = _migrated(name, payload[name])
        at = next(
            place
            for place, _ in _texts(counted)
            if place[-1] in {"timestamp", "created_at"} and "metadata" not in place
        )
        with pytest.raises(DECLARED):
            _read(name, _changed(counted, at, written))


def _texts(node: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], str]]:
    entries = node.items() if isinstance(node, dict) else enumerate(node)
    for key, value in entries:
        if isinstance(value, dict | list):
            yield from _texts(value, (*at, key))
        elif isinstance(value, str):
            yield (*at, key), value


# --------------------------------------------------------------------------- #
# Migrating one
# --------------------------------------------------------------------------- #


def _changes(old: Any, new: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], Any]]:
    """Every place two payloads differ but in the form of one instant."""

    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted({*old, *new}):
            if key in old and key in new:
                yield from _changes(old[key], new[key], (*at, key))
            else:
                yield (*at, key), (old.get(key), new.get(key))
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for index, (one, other) in enumerate(zip(old, new, strict=True)):
            yield from _changes(one, other, (*at, index))
    elif type(old) in (int, float) and isinstance(new, str) and new.endswith("ns"):
        if Instant.parse(new) != Instant.nearest(float(old)):
            yield at, (old, new)
    elif old != new or type(old) is not type(new):
        yield at, (old, new)


#: An annotation is text either way: an instant in one is spelled as it is.
ANNOTATED: Final = frozenset({"latency_ready_at", "package_after", "package_from"})


@pytest.mark.parametrize("release", ["v4.2.1", "v4.3.0"])
def test_a_migrated_payload_says_everything_else_it_said(release: str) -> None:
    migrated = 0
    for name, payload in _payloads(release):
        if name.startswith("replay"):
            name, payload = "run.json", payload["run"]
        migration = to_whole_nanoseconds(partial(_read, name, payload), Instant.nearest)
        text = serialize(migration.state)
        after = json.loads(text)
        for at, (old, new) in _changes(payload, after):
            if at[-1] == "schema_version":
                assert old < new
            elif at[-1] in ANNOTATED:
                assert Instant.parse(new) == float(old)
            else:  # A field its newer version always writes, and writes empty.
                assert old is None and not new, (name, at, old, new)
        # It is a payload like any other, and no number left in it is an instant.
        assert serialize(_read(name, after)) == text
        assert _instants(name, after).isdisjoint(number for _, number in _numbers(after))
        migrated += bool(migration.moments)
    assert migrated > 20


def test_what_an_owner_says_an_instant_was_is_asked_once_and_listed() -> None:
    payload = dict(_payloads("v4.3.0"))["oms.json"]
    asked: list[float] = []

    def moment(seconds: float) -> Instant:
        asked.append(seconds)
        return Instant(nanoseconds=Instant.nearest(seconds).nanoseconds + 100)

    migration = to_whole_nanoseconds(partial(_read, "oms.json", payload), moment)
    assert len(asked) == len(set(asked)) == len(migration.moments) > 1
    assert set(migration.rounded) == set(asked)
    assert set(asked) == _instants("oms.json", payload)
    with pytest.raises(TypeError):
        migration.moments[1.0] = Instant(nanoseconds=1)  # type: ignore[index]


def test_a_migration_is_refused_where_the_payload_is_and_where_the_moment_is_none() -> None:
    payload = dict(_payloads("v4.3.0"))["oms.json"]
    never: list[float] = []
    with pytest.raises(DECLARED):
        to_whole_nanoseconds(
            partial(_read, "oms.json", payload | {"schema_version": 99}),
            lambda seconds: never.append(seconds) or Instant.nearest(seconds),  # type: ignore[func-returns-value]
        )
    assert never == [], "a payload no reader takes is refused before anything is restated"
    # One at the version that counts, counting nothing: restated, it would be read.
    late = payload | {"schema_version": oms.OMS_SNAPSHOT_SCHEMA}
    with restating(Instant.nearest):
        assert _read("oms.json", late).schema_version == oms.OMS_SNAPSHOT_SCHEMA
    for read in (partial(_read, "oms.json", late),) * 2:
        with pytest.raises(DECLARED, match="declares schema version 3"):
            to_whole_nanoseconds(read, Instant.nearest)
    with pytest.raises(AlphaLabValidationError, match="it was given"):
        to_whole_nanoseconds(partial(_read, "oms.json", payload), lambda seconds: seconds)  # type: ignore[arg-type,return-value]
    with pytest.raises(AlphaLabValidationError, match="more than one instant"):
        to_whole_nanoseconds(
            lambda: (
                Instant.nearest(_read("oms.json", payload).orders[0].created_at)
                and _read("oms.json", _late(payload))
            ),
            partial(Instant.recorded, resolution=1),
        )
    # And what is read afterwards is read as it is written.
    assert not holds_whole_nanoseconds(_read("oms.json", payload))


def _late(payload: Any) -> Any:
    """The same orders at today's epoch, where a float stands for hundreds of moments."""

    found = next(at for at, _ in _numbers(payload) if at[-1] == "created_at")
    return _changed(payload, found, 1_766_710_000.1234567)


def test_a_paused_replay_is_not_migrated_and_its_run_is() -> None:
    payload = dict(_payloads("v4.3.0"))["replay_paused.json"]
    with pytest.raises(StateDecodeError, match="continues only on the records it was reading"):
        to_whole_nanoseconds(partial(_read, "replay.json", payload), Instant.nearest)
    assert _read("replay.json", payload).run.schema_version == 5
    run = to_whole_nanoseconds(partial(_read, "run.json", payload["run"]), Instant.nearest).state
    assert (run.schema_version, type(run.current_timestamp)) == (6, Instant)


def test_a_refused_fill_is_kept_at_the_instant_the_venue_stated() -> None:
    """The reconciliation log's two halves, a count and a float beside each other in each."""

    state = BrokerEngine.initialize("VENUE", Decimal("1000"), "USD")
    log = ReconciliationLog()
    at_a_count = Instant(nanoseconds=1_766_710_000_123_456_789)
    outcomes = (ExecutionOutcome.OVERFILL, ExecutionOutcome.DUPLICATE) * 2
    instants = (at_a_count, 1_766_710_000.25, 1_766_710_000.5, at_a_count)
    for number, (outcome, at) in enumerate(zip(outcomes, instants, strict=True)):
        execution = BrokerExecution(
            f"E-{number}", "B-1", "AAPL", Decimal(1), Decimal(100), Decimal(0), at
        )
        log = log.record(ExecutionDecision(outcome, execution, "refused"))
    snapshot = broker.capture(state, None, log)
    assert snapshot.schema_version == broker.BROKER_SNAPSHOT_SCHEMA
    text = serialize(snapshot)
    _, _, read = broker.restore(broker.from_primitives(json.loads(text)))
    for name, kinds in (("breaks", [Instant, float]), ("duplicates", [float, Instant])):
        kept, stated = getattr(read, name).to_tuple(), getattr(log, name).to_tuple()
        assert kept == stated
        assert [type(each.execution.timestamp) for each in kept] == kinds
    # And of floats alone, it is the payload it always was.
    old = broker.capture(state, None, ReconciliationLog(AppendOnlyLog(log.breaks.to_tuple()[1:])))
    assert old.schema_version == broker.BROKER_SNAPSHOT_SCHEMA - 1
