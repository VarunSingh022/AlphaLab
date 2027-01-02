"""A corrupt persisted payload is refused by its decoder's declared error (v4.4, V44-F09).

v4.4's hardening corrupted every frozen v4.2.1 and v4.3.0 payload one change
at a time -- a key removed, a value of another type, a value of the right type
no state can hold -- and decoded each, about 28,000 in all. A decoder's
promise is a declared refusal: ``StateDecodeError``, or, for the OMS and the
broker, their own decode errors, which by design since v2.9 reach a caller of
an enclosing decoder as themselves (``tests/regression/test_pipeline_snapshot.py``).
What escaped instead:

* raw ``ValueError``, ``TypeError`` and ``KeyError`` from the OMS and broker
  decoders: an enum read by calling it, an instant by ``float``, a record
  indexed before it was known to be an object;
* the same from the observed volatility surfaces, which went to their reader
  unchecked;
* a ``NaN`` quantity reaching a fill's own validation, which signalled
  ``InvalidOperation``;
* a domain's own refusal -- a fill's, a trade's, a rate's, a position's, an
  economics', a strategy definition's, a model's, evidence's -- of well-formed
  fields no state can have, where the decoder promised its own.

Each site now checks its field, or turns the domain's declared refusal into
the decoder's with the field's path. This file pins one case per site and a
seeded sample of the whole search.

**A registry is read in two steps** (V44-F45): its payload is decoded, and the
terms, controls and margin model it holds are read when it is restored. The
search above stopped at the first. Damaging every field of every frozen
registry nine ways and restoring each found 254 of 16,677 that escaped v4.3.0
as raw errors -- a scenario's moves or a repriced option that is no mapping, a
settlement lag of infinite days, an instrument an older version's upgrade could
not read -- and every one is a ``StateDecodeError`` now.

**So is a run** (v4.5, V45-F94). Damaging every field of seventeen replays and eighteen
registries v4.5 froze twenty ways, and restoring each as well as reading it, found 360 of
324,620 refused under another name than the restore's own, one of them as a bare
``KeyError``, and a seventh of v4.4's fields found no other kind: an order said to be working
that is none of them, a subscription to no topic, an algorithm of no slices, a price at which
a contract is worth nothing. Each is the restore's ``StateDecodeError`` now. What it says it
refuses as a ``RuntimeValidationError``, a configuration at odds with itself, still is one.
"""

from __future__ import annotations

import copy
import importlib
import json
import math
import random
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from alphalab.backtesting import replay_snapshot as replays
from alphalab.broker import snapshot as broker
from alphalab.broker.snapshot import BrokerSnapshotDecodeError
from alphalab.instrument import snapshot as registry
from alphalab.oms.snapshot import SnapshotDecodeError as OMSSnapshotDecodeError
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.exceptions import RuntimeValidationError

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "snapshots"
DECODERS = {
    "portfolio": "alphalab.portfolio.snapshot",
    "oms": "alphalab.oms.snapshot",
    "allocation": "alphalab.allocation.snapshot",
    "instrument": "alphalab.instrument.snapshot",
    "lifecycle": "alphalab.lifecycle.snapshot",
    "fx_feed": "alphalab.portfolio.fx_feed",
    "broker": "alphalab.broker.snapshot",
    "run": "alphalab.runtime.run_snapshot",
    "live": "alphalab.runtime.live_snapshot",
    "replay": "alphalab.backtesting.replay_snapshot",
}
#: Every refusal a decoder may raise: its own, or a nested decoder's own.
DECLARED = (StateDecodeError, OMSSnapshotDecodeError, BrokerSnapshotDecodeError)
DELETE = object()


def _decode(name: str, payload: Any) -> None:
    stem = Path(name).stem
    (module,) = [m for p, m in DECODERS.items() if stem == p or stem.startswith(p + "_")]
    importlib.import_module(module).from_primitives(payload)


def _paths(node: Any, prefix: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield (*prefix, key), value
            yield from _paths(value, (*prefix, key))
    elif isinstance(node, list):
        for index, value in enumerate(node[:3]):
            yield (*prefix, index), value
            yield from _paths(value, (*prefix, index))


def _changed(payload: Any, path: tuple[Any, ...], value: Any) -> Any:
    copied = copy.deepcopy(payload)
    parent = copied
    for step in path[:-1]:
        parent = parent[step]
    if value is DELETE:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value
    return copied


def _first(payload: Any, wanted: Callable[[tuple[Any, ...]], bool]) -> tuple[Any, ...]:
    return next(path for path, _ in _paths(payload) if wanted(path))


def _load(name: str) -> Any:
    return json.loads((FIXTURES / "v4.3.0" / name).read_text(encoding="utf-8"))


# Each case: the payload, the field, what is put there, and the refusal promised.
CASES: list[tuple[str, Callable[[tuple[Any, ...]], bool], Any, type[Exception]]] = [
    # The OMS decoder: an enum, an instant, a record, an event's instant.
    ("oms.json", lambda p: p[-1] == "side", 12345, OMSSnapshotDecodeError),
    ("oms.json", lambda p: p[-1] == "created_at", "x", OMSSnapshotDecodeError),
    ("oms.json", lambda p: p == ("history", 0), [1], OMSSnapshotDecodeError),
    (
        "oms.json",
        lambda p: p[-1] == "timestamp" and "history" in p,
        "x",
        OMSSnapshotDecodeError,
    ),
    # The broker decoder, read inside a live session's.
    ("live.json", lambda p: p == ("broker", "last_heartbeat"), "x", BrokerSnapshotDecodeError),
    (
        "live.json",
        lambda p: p[:3] == ("broker", "orders", 0) and p[-1] == "created_at",
        "x",
        BrokerSnapshotDecodeError,
    ),
    ("live.json", lambda p: p == ("broker", "events", 0), [1], BrokerSnapshotDecodeError),
    (
        "live.json",
        lambda p: p == ("broker", "account", "metadata"),
        [1],
        BrokerSnapshotDecodeError,
    ),
    # The observed surfaces, read inside a pipeline's.
    (
        "replay_delivered_surfaces.json",
        lambda p: "surfaces" in p and p[-1] == "timestamp",
        DELETE,
        StateDecodeError,
    ),
    (
        "replay_delivered_surfaces.json",
        lambda p: "surfaces" in p and len(p) > 1 and p[-2] == "points",
        ["1"],
        StateDecodeError,
    ),
    (
        "replay_delivered_surfaces.json",
        lambda p: "surfaces" in p and len(p) > 1 and p[-2] == "points",
        ["x", "1", "0.2"],
        StateDecodeError,
    ),
    (
        "replay_delivered_surfaces.json",
        lambda p: "surfaces" in p and p[-1] == "known_at",
        -1.0,  # known before it was true: the surface's own refusal
        StateDecodeError,
    ),
    # A fill and a trade, read inside a pipeline's.
    (
        "run_backtest.json",
        lambda p: p[:2] == ("pipeline", "fills") and p[-1] == "quantity",
        "NaN",
        StateDecodeError,
    ),
    (
        "run_backtest.json",
        lambda p: p[:2] == ("pipeline", "fills") and p[-1] == "quantity",
        "-1",  # finite, so only the fill's own validation refuses it
        StateDecodeError,
    ),
    (
        "run_backtest.json",
        lambda p: p[:2] == ("pipeline", "trades") and p[-1] == "fill_ids",
        [],
        StateDecodeError,
    ),
    # An annotation the run reads back as an instant: held to being one.
    (
        "replay_latency.json",
        lambda p: "orders" in p and p[-1] == "latency_ready_at",
        "NaN",
        StateDecodeError,
    ),
    (
        "replay_latency.json",
        lambda p: "orders" in p and p[-1] == "latency_ready_at",
        "soon",
        StateDecodeError,
    ),
    # A rate, a position, an economics, a definition, evidence, an artifact.
    ("fx_feed.json", lambda p: p[0] == "rates" and p[-1] == "rate", "0", StateDecodeError),
    ("portfolio.json", lambda p: "positions" in p and p[-1] == "minor_units", -1, StateDecodeError),
    (
        "instrument_option_life.json",
        lambda p: "lot" in p and p[-1] == "minimum_quantity",
        "1E+40",  # more lots than the accounting precision divides exactly: a violation
        StateDecodeError,
    ),
    (
        "instrument_option_life.json",
        lambda p: "lot" in p and p[-1] == "lot_size",
        "NaN",  # a persisted decimal is finite
        StateDecodeError,
    ),
    (
        "run_backtest.json",
        lambda p: p[-1] == "cash" or p[-1] == "buying_power",
        "NaN",
        StateDecodeError,
    ),
    ("lifecycle.json", lambda p: p[-1] == "strategy_id", "", StateDecodeError),
    ("lifecycle.json", lambda p: p[-1] == "evidence_id", "", StateDecodeError),
    ("lifecycle.json", lambda p: p[-1] == "size_bytes", -1, StateDecodeError),
]


@pytest.mark.parametrize(("name", "wanted", "value", "refusal"), CASES)
def test_each_corruption_found_is_refused_as_the_decoder_promises(
    name: str, wanted: Callable[[tuple[Any, ...]], bool], value: Any, refusal: type[Exception]
) -> None:
    payload = _load(name)
    path = _first(payload, wanted)

    with pytest.raises(refusal):
        _decode(name, _changed(payload, path, value))


def _corrupted(value: Any, how: str, rng: random.Random) -> Any:
    if how == "delete":
        return DELETE
    if how == "retype":
        if isinstance(value, str):
            return 12345
        if isinstance(value, bool | int | float) or value is None:
            return "x"
        return {"x": 1} if isinstance(value, list) else [1]
    if isinstance(value, bool):
        return not value
    if isinstance(value, int | float):
        return rng.choice([-1, 0, -1e300, 10**30])
    if isinstance(value, list):
        return []
    if isinstance(value, str):
        return rng.choice(["", "-1", "0", "NaN", "Infinity", "not-a-uuid"])
    return DELETE


@pytest.mark.parametrize("version", ["v4.2.1", "v4.3.0"])
def test_a_seeded_sample_of_corruptions_is_refused_or_read(version: str) -> None:
    """Twenty-four fields a payload, each removed, retyped and given an impossible value."""

    rng = random.Random(20261220)
    escaped: list[str] = []
    for path_to in sorted((FIXTURES / version).glob("*.json")):
        payload = json.loads(path_to.read_text(encoding="utf-8"))
        candidates = [path for path, _ in _paths(payload) if path[0] != "schema_version"]
        for path in rng.sample(candidates, min(24, len(candidates))):
            parent = payload
            for step in path[:-1]:
                parent = parent[step]
            for how in ("delete", "retype", "semantic"):
                corrupted = _changed(payload, path, _corrupted(parent[path[-1]], how, rng))
                try:
                    _decode(path_to.name, corrupted)
                except DECLARED:
                    continue
                except Exception as exc:  # the defect this test exists to find
                    escaped.append(f"{path_to.name} {path} {how}: {type(exc).__name__}: {exc}")
    assert not escaped, escaped[:10]


# --------------------------------------------------------------------------- #
# A registry, restored
# --------------------------------------------------------------------------- #

RELEASES = sorted(folder.name for folder in FIXTURES.iterdir())


def _restored(payload: Any) -> None:
    registry.restore(registry.from_primitives(payload))


@pytest.mark.parametrize(
    ("release", "name", "path", "value"),
    [
        ("v4.3.0", "instrument_delivered_surfaces.json", ("scenarios", 0, "moves"), "x"),
        ("v4.3.0", "instrument_delivered_surfaces.json", ("scenarios", 0, "moves"), [1]),
        ("v4.3.0", "instrument_delivered_surfaces.json", ("repriced",), "x"),
        ("v4.3.0", "instrument_fx_roll.json", ("value_dates", "spot_lag"), math.inf),
        ("v4.3.0", "instrument_ndf.json", ("fixing", "fixing_lag"), math.inf),
        *(
            (release, "instrument.json", path, value)
            for release in ("v3.9.0", "v3.11.0", "v3.12.0", "v3.13.0")
            for path, value in ((("instruments",), DELETE), (("instruments", 0), "x"))
        ),
    ],
)
def test_a_damaged_registry_is_refused_by_name(
    release: str, name: str, path: tuple[Any, ...], value: Any
) -> None:
    payload = json.loads((FIXTURES / release / name).read_text(encoding="utf-8"))
    whole = _first(payload, lambda each: each[-len(path) :] == path)

    with pytest.raises(StateDecodeError):
        _restored(_changed(payload, whole, value))


@pytest.mark.parametrize("release", RELEASES)
def test_a_seeded_sample_of_damaged_registries_is_refused_or_restored(release: str) -> None:
    rng = random.Random(20261226)
    escaped: list[str] = []
    for path_to in sorted((FIXTURES / release).glob("instrument*.json")):
        payload = json.loads(path_to.read_text(encoding="utf-8"))
        candidates = [path for path, _ in _paths(payload) if path[0] != "schema_version"]
        for path in rng.sample(candidates, min(24, len(candidates))):
            for value in (DELETE, "x", [1], {"x": 1}, math.inf, "NaN"):
                try:
                    _restored(_changed(payload, path, value))
                except StateDecodeError:
                    continue
                except Exception as exc:  # the defect this test exists to find
                    escaped.append(f"{path_to.name} {path} {value}: {type(exc).__name__}: {exc}")
    assert not escaped, escaped[:10]


# --------------------------------------------------------------------------- #
# A run, restored
# --------------------------------------------------------------------------- #

#: What a restore promises to refuse a payload by: its decoder's own errors, and a
#: configuration at odds with itself by the one that would refuse to start it.
PROMISED = (*DECLARED, RuntimeValidationError)


def _replay(release: str, name: str) -> tuple[Any, Callable[[Any], None]]:
    """A frozen paused replay, and what reads and restores one with its workload's objects."""

    workloads = importlib.import_module(
        f"tests.regression.{release.replace('.', '_')}_workloads"
    )  # fmt: skip
    payload = json.loads((FIXTURES / release / name).read_text(encoding="utf-8"))
    inputs = workloads.BY_FIXTURE[name].inputs()
    return payload, lambda damaged: inputs.restore(replays.from_primitives(damaged))


@pytest.mark.parametrize(
    ("release", "name", "field", "value"),
    [
        ("v4.5.0", "crossed", ("oms", "orders"), []),
        ("v4.5.0", "timers", ("subscriptions",), []),
        ("v4.5.0", "timers", ("subscriptions", 0), "news"),
        ("v4.5.0", "named_plan", ("algorithm", "slices"), 0),
        ("v4.5.0", "named_plan", ("terms", "largest"), "-1"),
        ("v4.5.0", "named_limit", ("untold", 0, "refused"), DELETE),
        ("v4.5.0", "currency_limits", ("currencies", 1, "currency"), None),
        ("v4.5.0", "quoted_in_yield", ("value", "face"), "1E+40"),
        ("v4.5.0", "quoted_in_yield", ("positions", 0, "market_price"), "1E+40"),
        ("v4.4.0", "walked_plan", ("terms", "increment"), "0"),
    ],
)
def test_a_damaged_run_is_refused_by_its_restore(
    release: str, name: str, field: tuple[Any, ...], value: Any
) -> None:
    payload, restored = _replay(release, f"replay_{name}.json")
    restored(payload)
    path = _first(payload, lambda each: each[-len(field) :] == field)

    with pytest.raises(DECLARED):
        restored(_changed(payload, path, value))


@pytest.mark.parametrize("release", ["v4.4.0", "v4.5.0"])
def test_a_seeded_sample_of_damaged_runs_is_refused_or_restored(release: str) -> None:
    rng = random.Random(20270102)
    escaped: list[str] = []
    for path_to in sorted((FIXTURES / release).glob("replay_*.json")):
        payload, restored = _replay(release, path_to.name)
        candidates = [path for path, _ in _paths(payload) if path[0] != "schema_version"]
        for path in rng.sample(candidates, min(12, len(candidates))):
            for value in (DELETE, "x", [], math.inf, "NaN", -1):
                try:
                    restored(_changed(payload, path, value))
                except PROMISED:
                    continue
                except Exception as exc:  # the defect this test exists to find
                    escaped.append(f"{path_to.name} {path} {value}: {type(exc).__name__}: {exc}")
    assert not escaped, escaped[:10]


def test_a_broker_and_a_run_are_refused_by_their_restores() -> None:
    from alphalab.runtime import run_snapshot
    from tests.regression import test_a_branched_run_is_recorded as branch

    folder = FIXTURES / "v4.4.0"
    payload = json.loads((folder / "broker.json").read_text(encoding="utf-8"))
    bound = _first(payload, lambda path: len(path) == 2 and path[0] == "order_bindings")
    with pytest.raises(BrokerSnapshotDecodeError, match="order_bindings"):
        broker.restore(broker.from_primitives(_changed(payload, bound, "")))

    payload = json.loads((folder / "run_branch.json").read_text(encoding="utf-8"))
    damaged = run_snapshot.from_primitives(_changed(payload, ("seed",), -1))
    with pytest.raises(StateDecodeError, match="seed"):
        run_snapshot.restore(damaged, branch._objects())
