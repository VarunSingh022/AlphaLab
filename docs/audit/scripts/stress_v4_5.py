"""The v4.5 programme's stress run: v4.4's scenarios, and what v4.5 added asked for at length.

Kept for provenance and re-runnable, not run by the suite (it takes minutes)::

    PYTHONHASHSEED=0 python docs/audit/scripts/stress_v4_5.py [scenario ...]

The scenarios of ``stress_v4_4.py`` -- and through it every earlier programme's -- are re-run as
they were written. Each v4.5 scenario asserts its outcome as well as printing its cost, in CPU
seconds by ``time.process_time``. Several are the probes that found a defect, kept so that they
can find the next.

``together_at_random`` (ADR-0132 to ADR-0134)
            Three strategies in one account over 1,000 drawn worlds: ten instruments of eight
            kinds in two currencies, a split, a merger, expiries, settlements, distributions,
            funding, halts and failures. What each has adds up to what the account has, and what
            each has made to what the account gained, within half a dollar. The suite asks it of
            forty.
``long_company`` (V45-F98)
            Two strategies that trade with each other, set timers and publish at every record,
            under a policy that bounds everything: over 2,000, 4,000 and 8,000 records. A record
            costs about the same, and what is saved grows with the orders placed and nothing
            else. Then two whose cancels are refused at every record: what is saved does not
            grow.
``damaged_runs`` (V45-F94)
            A fifth of the fields of every run and registry v4.5 froze damaged twenty ways, read
            and restored: refused by the errors the restore names, or restored.
``mistyped_tables`` (V45-F95)
            Dated tables of every kind filled at random with cells no table should hold, and
            files with up to six bytes changed: read, or refused as data.
``strange_messages`` (V45-F97)
            Messages no venue should send, 60,000 of them: a record, or counted.
``uneven_peers`` (V45-F96)
            Two hundred messages from a local server that cuts what it sends into random pieces
            and pauses between them, some inside a frame and one with the handshake: each is
            heard once, in order.
``storage_plans`` (V45-F71)
            Linear programs of the size and shape of a gas cavern's plan, 300 of them, drawn with
            prices of every scale: each is solved, its answer feasible, and what its multipliers
            prove within the tolerance of it.
"""

from __future__ import annotations

import collections
import importlib
import importlib.util
import json
import math
import random
import socket
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


V44 = _load("stress_v4_4", Path(__file__).with_name("stress_v4_4.py"))
D = Decimal


def scenario_together_at_random() -> None:
    print("together_at_random (ADR-0132 to ADR-0134)")
    drawn = importlib.import_module("tests.integration.test_strategies_together_at_random")
    begun, fills, failures, crossed = time.process_time(), 0, 0, 0
    for seed in range(10_000, 11_000):
        case = drawn.case.__wrapped__(seed)
        run = drawn.finished(case)
        drawn.check(run, case)
        fills += len(run.pipeline.fills)
        failures += len(run.strategy_failures)
        crossed += sum(
            type(event).__name__ == "StrategiesCrossed" for event in run.pipeline.allocation.events
        )
    spent = time.process_time() - begun
    print(f"  1,000 worlds, {fills:,} fills, {crossed:,} sold by one strategy to another, "
          f"{failures} strategies failed: {spent:.1f}s")  # fmt: skip
    assert fills > 10_000 and failures > 50 and crossed > 50


# --------------------------------------------------------------------------- #
# A long session
# --------------------------------------------------------------------------- #


def _company(records: int, refused: bool) -> tuple[float, int, int]:
    """The CPU seconds a record, what is saved at the end, and the orders placed."""

    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.market.quote import Quote
    from alphalab.persistence import serialize
    from alphalab.runtime.execution_pipeline import JudgedAt, OnFailure
    from alphalab.runtime.retention import RetentionPolicy
    from alphalab.runtime.run_snapshot import capture
    from alphalab.strategy import KeepsState
    from alphalab.strategy.events import Intent, IntentKind
    from tests.integration.families import book

    one, two = (InstrumentRecord(n, AssetType.EQUITY, "XSYN", "USD") for n in ("AA", "BB"))

    class Busy(KeepsState):
        KEEPS = ("seen",)

        def __init__(self, name: str) -> None:
            self.name, self.seen = name, 0

        def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
            if event.quote.asset_id != two.asset_id:
                return ()
            self.seen += 1
            at, name, odd = event.quote.timestamp, self.name, self.seen % 2 == 1
            if refused:
                return (Intent(name, one.asset_id, D(0), kind=IntentKind.CANCEL, timestamp=at,
                               metadata={"order": "nobody's"}),)  # fmt: skip
            side = 1 if odd == (name == "A") else -1
            return (
                Intent(name, one.asset_id, D(10 * side), timestamp=at, tag=f"t{self.seen}"),
                Intent(name, two.asset_id, D(7 if odd else -7), timestamp=at),
                Intent(name, "pulse", D(30), kind=IntentKind.WAKE, timestamp=at),
                Intent(name, "regime", D(self.seen), kind=IntentKind.PUBLISH, timestamp=at),
            )

        def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
            return ()

        on_observation = on_order = on_fill = on_timer

    def configured(config: Any) -> Any:
        keeps = replace(config.pipeline.budget, keep_results=True)
        policy = RetentionPolicy(market_history=50, steps=50, audit_events=50, results=50,
                                 refusals=50)  # fmt: skip
        pipeline = replace(
            config.pipeline, judged_at=JudgedAt.WHOLE_INSTANT, on_failure=OnFailure.CLOSE,
            budget=keeps, retention=policy,
        )  # fmt: skip
        return replace(config, pipeline=pipeline)

    size = D(10**6)
    quotes = [
        Quote(each.asset_id, 100.0 * n, D(100 + n % 5), D(100 + n % 5), size, size, "XSYN", "USD")
        for n in range(1, records // 2 + 1) for each in (one, two)
    ]  # fmt: skip
    run, spent = V44._ran(book(
        (one, two), quotes, lambda: {name: Busy(name) for name in "AB"},
        capital={"A": size, "B": size}, configure=configured,
        subscriptions=("quotes", "fills", "orders", "timers", "observations"),
    ))  # fmt: skip
    return spent / records, len(serialize(capture(run))), len(run.pipeline.oms.orders.orders())


def scenario_long_company() -> None:
    print("long_company (V45-F98)")
    each: dict[int, float] = {}
    saved: dict[int, tuple[int, int]] = {}
    for records in (2_000, 4_000, 8_000):
        each[records], size, orders = _company(records, refused=False)
        saved[records] = size, orders
        print(f"  {records:,} records, {orders:,} orders: {each[records] * 1e6:.0f} us a record, "
              f"{size / 1e6:.2f} MB saved")  # fmt: skip
    V44._flat("long_company", {at: each[at] for at in (2_000, 8_000)}, "a record")
    grown = [
        (saved[more][0] - saved[fewer][0]) / (saved[more][1] - saved[fewer][1])
        for fewer, more in ((2_000, 4_000), (4_000, 8_000))
    ]
    print(f"  what is saved grows by {grown[0]:.0f} and then {grown[1]:.0f} bytes an order")
    assert abs(grown[1] / grown[0] - 1) < 0.03, "something else grows with the run"
    sizes = [_company(records, refused=True)[1] for records in (2_000, 8_000)]
    print(f"  refused at every record: {sizes[0]:,} and {sizes[1]:,} bytes saved")
    assert sizes[1] - sizes[0] < 2_000


# --------------------------------------------------------------------------- #
# What is damaged, and what is mistyped
# --------------------------------------------------------------------------- #

WRONG: tuple[Any, ...] = (
    None, "x", "", [1], {"x": 1}, [], {}, math.inf, math.nan, "NaN", "Infinity", -1, 0, "-1", "0",
    "1E+40", True, 10**30, -1e300,
)  # fmt: skip


def scenario_damaged_runs() -> None:
    print("damaged_runs (V45-F94)")
    from alphalab.backtesting import replay_snapshot as replay
    from alphalab.instrument import snapshot as registry
    from tests.integration.test_a_researchers_own_terms_are_saved import Spread, Squared

    guard = importlib.import_module("tests.regression.test_corrupt_payloads_are_refused")
    workloads = importlib.import_module("tests.regression.v4_5_0_workloads")
    own = [Spread(D("0.2")), Squared(D("0.01"))]
    begun, found, escaped = time.process_time(), collections.Counter[str](), list[str]()
    for path_to in sorted((guard.FIXTURES / "v4.5.0").glob("*.json")):
        payload = json.loads(path_to.read_text(encoding="utf-8"))
        frozen = workloads.BY_FIXTURE.get(path_to.name)
        inputs = None if frozen is None else frozen.inputs()
        for path, _ in list(guard._paths(payload))[::5]:
            for value in (guard.DELETE, *WRONG):
                damaged = guard._changed(payload, path, value)
                try:
                    if inputs is None:
                        registry.restore(registry.from_primitives(damaged), supplied=own)
                    else:
                        inputs.restore(replay.from_primitives(damaged))
                    found["restored"] += 1
                except guard.PROMISED:
                    found["refused"] += 1
                except Exception as exc:  # the defect this scenario exists to find
                    escaped.append(f"{path_to.name} {path} {value!r}: {type(exc).__name__}")
    spent = time.process_time() - begun
    print(f"  {found['refused']:,} refused and {found['restored']:,} restored in {spent:.1f}s; "
          f"{len(escaped)} escaped")  # fmt: skip
    assert not escaped, escaped[:10]
    assert found["refused"] > 10_000


NUMBERS = (
    "1", "0.5", "", " ", "NaN", "sNaN", "inf", "1e400", "1E+999999999", "-1", "0", "-0", "1_000",
    "1,000", "0x10", "1e-400", "9" * 400, "true", "\x00", "+5", "--5", "0.2",
)  # fmt: skip
DATES = (
    "2025-02-10", "", "2025-13-01", "0001-01-01", "9999-12-31", "1969-12-31", "2025-02-30",
    "20250210", "2025-02-10T00:00:00Z", "2025-02-10T09:30:00+05:30", "2025-02-10T24:00:00Z",
    "1e30", "-1", "x" * 5_000,
)  # fmt: skip
NAMES = ("A", "B", "", " A ", "a", "NOBODY", "\ud800", "A\x00", "A" * 5_000, "USD", "usd", "EUR")


def scenario_mistyped_tables() -> None:
    print("mistyped_tables (V45-F95)")
    from alphalab.api import TimestampReading
    from alphalab.backtesting import dated_tables as tables
    from alphalab.common.exceptions import AlphaLabError
    from alphalab.data.csv_source import CsvDialect, decode_text, read_delimited
    from alphalab.data.exceptions import DataValidationError
    from alphalab.data.source import raw_source_from_path
    from alphalab.data.time import DateOnlyPolicy, TimestampFormat

    days = TimestampReading(
        TimestampFormat.DATE_ONLY, "America/New_York", DateOnlyPolicy.START_OF_DAY
    )
    times = TimestampReading(TimestampFormat.ISO_8601_AWARE, None, None)
    paid = tables.DistributionColumns("a", "n", "t", "c", None, "t2", "m")
    kinds: tuple[tuple[Any, TimestampReading], ...] = (
        (paid, days), (tables.SplitColumns("a", "t", "n", "m"), days),
        (tables.FxRateColumns("c", "c2", "n", "t", "the desk"), times),
        (tables.FundingRateColumns("a", "n", "t"), times),
        (tables.BorrowColumns("a", "t", "n", "m"), days),
    )  # fmt: skip
    assets = {"A": "id-a", "B": "id-b"}
    rng, found = random.Random(45), collections.Counter[str]()
    with tempfile.TemporaryDirectory() as folder:
        held = Path(folder) / "t.csv"
        held.write_text("x")
        source, _ = raw_source_from_path(held, 1.0, "text/csv")
    begun = time.process_time()
    for _ in range(60_000):
        columns, reading = rng.choice(kinds)
        when = "2025-02-11" if reading is days else "2025-02-11T00:00:00Z"
        rows = [
            {
                "a": rng.choice((*NAMES, "A")), "c": rng.choice((*NAMES, "USD")),
                "c2": rng.choice(("EUR", "JPY", *NAMES)), "n": rng.choice((*NUMBERS, "0.5")),
                "m": rng.choice(NUMBERS), "t": rng.choice((*DATES, when)), "t2": rng.choice(DATES),
            }
            for _ in range(rng.randint(1, 5))
        ]  # fmt: skip
        try:
            read = tables.read_dated(rows, "a table", source, columns, reading, assets=assets)
            found["rows read"] += len(read.records)
            found["rows refused"] += len(read.rejected)
        except DataValidationError:
            found["tables refused"] += 1
    text = b"a,c,n,m,t,t2\n" + b"".join(
        b"%c,USD,0.5,0.2,2025-02-%d,2025-02-12\n" % (name, day)
        for name in b"AB" for day in range(10, 13)
    )  # fmt: skip
    for _ in range(30_000):
        raw = bytearray(text)
        for _ in range(rng.randint(1, 6)):
            at, how = rng.randrange(len(raw)), rng.random()
            if how < 0.5:
                raw[at] = rng.randrange(256)
            elif how < 0.75:
                raw[at:at] = rng.choice((b'"', b"\n", b"\r", b"\x00", b",", b'"\n"'))
            else:
                del raw[at]
        try:
            table = read_delimited(decode_text(bytes(raw), "utf-8"), CsvDialect(","))
            tables.read_dated(table, "bytes", source, paid, days, assets=assets)
            found["files read"] += 1
        except AlphaLabError:
            found["files refused"] += 1
    print(f"  {dict(found)} in {time.process_time() - begun:.1f}s")
    assert min(found.values()) > 1_000


# --------------------------------------------------------------------------- #
# What a venue sends
# --------------------------------------------------------------------------- #


def scenario_strange_messages() -> None:
    print("strange_messages (V45-F97)")
    from alphalab.market.stream import StreamingSource

    streams = importlib.import_module("tests.integration.test_streaming_market_data")
    source = StreamingSource("strange", streams._config("ws://127.0.0.1:9/"))
    symbol = source._config.symbols[0]
    shared = {"symbol": symbol, "timestamp": 1.0}
    good: tuple[dict[str, Any], ...] = (
        {"type": "quote", **shared, "bid": 10.0, "ask": 10.1, "bid_size": 5, "ask_size": 5},
        {"type": "trade", **shared, "price": 10.0, "size": 5},
        {"type": "bar", **shared, "open": 10, "high": 11, "low": 9, "close": 10, "volume": 5},
    )
    strange = (*WRONG, 10**400, -(10**400), "1e999", "1ns", "9" * 40 + "ns", "\ud800", [[1]])
    whole = ("[" * 200_000, '{"a":' * 50_000, "1" * 5_000, "", "null", '{"type":[]}', "NaN")
    rng, heard = random.Random(45), 0
    begun = time.process_time()
    for text in whole:
        assert source._record_from(text) is None
    for _ in range(60_000):
        message = {**rng.choice(good), "sequence": rng.choice((None, 1, *strange))}
        for _ in range(rng.randint(0, 3)):
            message[rng.choice(list(message))] = rng.choice(strange)
        source._sequences.clear()
        heard += source._record_from(json.dumps(message)) is not None
    stats = source.stats
    print(f"  60,007 messages in {time.process_time() - begun:.1f}s: {heard:,} records, "
          f"{stats.malformed:,} counted as malformed")  # fmt: skip
    assert heard > 1_000 and stats.malformed > 10_000


def scenario_uneven_peers() -> None:
    print("uneven_peers (V45-F96)")
    from alphalab.marketdata.websocket import connect_websocket

    guard = importlib.import_module("tests.regression.test_a_peer_that_is_slow_or_endless")
    rng = random.Random(45)
    said = [f"{n}:" + "x" * rng.choice((1, 50, 130, 900, 70_000)) for n in range(200)]
    frames = []
    for text in said:
        body = text.encode("utf-8")
        cut = rng.randrange(len(body)) if rng.random() < 0.3 else 0
        frames.append(
            guard.frame(body[:cut], fin=False) + guard.frame(body[cut:], opcode=0)
            if cut else guard.frame(body)
        )  # fmt: skip
    whole = b"".join(frames)

    def serve(conn: socket.socket, answer: bytes) -> None:
        sent = answer + whole[:11]
        at = 11
        while sent:
            conn.sendall(sent)
            size = rng.choice((1, 2, 3, 7, 60, 2_000, 60_000))
            time.sleep(0.3 if rng.random() < 0.03 else 0.0)
            sent, at = whole[at : at + size], at + size
        with suppress(OSError):
            conn.recv(1)

    begun, heard = time.perf_counter(), list[str]()
    connection = connect_websocket(guard._serving(serve))
    while len(heard) < len(said) and time.perf_counter() - begun < 60:
        message = connection.poll()
        heard += [] if message is None else [message]
    connection.close()
    print(f"  200 messages of {len(whole):,} bytes in {time.perf_counter() - begun:.1f}s")
    assert heard == said


# --------------------------------------------------------------------------- #
# Plans
# --------------------------------------------------------------------------- #


def scenario_storage_plans() -> None:
    print("storage_plans (V45-F71)")
    from alphalab.portfolio_optimizer.linear import LinearProgram, solve_linear_program
    from alphalab.portfolio_optimizer.quadratic import LinearConstraint, SolveStatus

    drawn = random.Random(45)
    begun, worst, steps = time.process_time(), 0.0, 0
    for _ in range(300):
        months, scale = drawn.randint(6, 24), 10.0 ** drawn.randint(-3, 4)
        prices = [scale * (1 + 0.4 * math.sin(n / 2) + drawn.gauss(0, 0.2)) for n in range(months)]
        rate = drawn.uniform(0.05, 0.5)
        # What is put in each month and then what is taken out, each to its rate; what is in
        # store is no less than nothing and no more than there is room for.
        rows = []
        for n in range(months):
            held = [*((k, 1.0) for k in range(n + 1)), *((months + k, -1.0) for k in range(n + 1))]
            out = tuple((k, -a) for k, a in held)
            rows.append(LinearConstraint(f"some in {n}", tuple(held), 0.0, False))
            rows.append(LinearConstraint(f"room in {n}", out, -1.0, False))
        program = LinearProgram(
            costs=(*prices, *(-0.98 * price for price in prices)), constraints=tuple(rows),
            lower=(0.0,) * (2 * months), upper=(rate,) * (2 * months),
        )  # fmt: skip
        answer = solve_linear_program(
            program, feasibility_tolerance=1e-9, convergence_tolerance=1e-9, max_iterations=5_000
        )
        assert answer.status is SolveStatus.OPTIMAL, answer.detail
        assert answer.x is not None and answer.objective is not None and answer.bound is not None
        stored = 0.0
        for n in range(months):
            stored += answer.x[n] - answer.x[months + n]
            assert -1e-7 < stored < 1 + 1e-7
        size = max(scale, abs(answer.objective))
        worst, steps = (
            max(worst, (answer.objective - answer.bound) / size),
            steps + answer.iterations,
        )
    print(f"  300 plans, {steps / 300:.0f} steps each, in {time.process_time() - begun:.1f}s; the "
          f"furthest from what is proved best, {worst:.1e}")  # fmt: skip
    assert worst < 1e-7


SCENARIOS: Mapping[str, Callable[[], None]] = {
    **V44.SCENARIOS,
    "together_at_random": scenario_together_at_random,
    "long_company": scenario_long_company,
    "damaged_runs": scenario_damaged_runs,
    "mistyped_tables": scenario_mistyped_tables,
    "strange_messages": scenario_strange_messages,
    "uneven_peers": scenario_uneven_peers,
    "storage_plans": scenario_storage_plans,
}
if __name__ == "__main__":
    chosen = sys.argv[1:] or list(SCENARIOS)
    for name in chosen:
        started = time.perf_counter()
        SCENARIOS[name]()
        print(f"  ({name}: {time.perf_counter() - started:.1f}s wall)")
