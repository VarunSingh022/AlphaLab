"""Runs on instants counted in whole nanoseconds, held to what floats of them do (v4.4, ADR-0092).

The workload (:mod:`tests.integration.nanosecond_workload`) states every instant
in ticks a float holds exactly, so one run can be given floats and another the
counts that equal them; and a third the counts moved by less than a float can
say. **Everything each holds is held to the first**: every order, fill, event,
transaction, snapshot, queue place and price, at the same place, with each
instant exactly where it was moved to. An instant turned into the nearest float
anywhere on its way would be another number.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import fields, replace
from decimal import Decimal
from functools import partial
from typing import Any, Final

import pytest

import alphalab.backtesting.capture as capture_module
from alphalab.backtesting import BacktestEngine, MarketDataset, ScheduleCursor
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CapturedReplay,
    CaptureSpec,
    CashFlows,
    Costs,
    EveryInstant,
    FixedInterval,
    Insolvency,
    ReturnExtractor,
    resume_captured_replay,
    run_captured_replay,
)
from alphalab.backtesting.replay import PausedReplay
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.broker import BrokerEngine
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import VenueEvent, apply_venue_event
from alphalab.broker.requests import CancelRequest, ModifyRequest
from alphalab.common.ids import id_scope
from alphalab.common.instant import Instant
from alphalab.core.enums import OrderStatus, Side
from alphalab.core.lifecycle import ExecutionEventKind as E
from alphalab.lifecycle import digest_run
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.record import MarketRecord
from alphalab.market.source import OrderingGuarantee
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.migrate import to_whole_nanoseconds
from alphalab.portfolio.types import TransactionType
from alphalab.runtime import live_snapshot
from alphalab.runtime.checkpoint import CheckpointMark, checkpoint, restore_checkpoints
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.runtime.run_snapshot import from_primitives as run_from_primitives
from alphalab.runtime.run_snapshot import restore as restore_run
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import BaseStrategy, Intent, SliceClosed
from alphalab.strategy.context import StrategyContext
from tests.integration import nanosecond_workload as busy
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    running_strategy_state,
    sized_quote,
)
from tests.integration.nanosecond_workload import MINUTE, D, counted, differences, seconds
from tests.regression.v4_2_1_workloads import Inputs

#: How the workload's orders are worked, and what governs those that rest.
KINDS: Final[dict[str, dict[str, Any]]] = {
    "plain": {},
    "worked": {"execution": busy.WORKED},
    "queued": {"queue": busy.QUEUED},
    "worked and queued": {"execution": busy.WORKED, "queue": busy.QUEUED},
}
#: Nanoseconds a float here cannot say: the nearest two are 238 apart.
MOVED: Final = (0, 1, 789)
RECORDS: Final = len(busy.records(seconds))
#: How many records a replay is paused after: its first, its last but one, and between.
PAUSES: Final = (1, 40, 97, 150, 233, 301, RECORDS - 1)


def inputs(
    clock: busy.Clock, kind: str = "plain", retention: RetentionPolicy | None = None
) -> Inputs:
    return Inputs(
        busy.config(clock, retention),
        busy.dataset(clock),
        lambda: busy.strategies(clock),
        context_factory,
        lambda: busy.objects(clock).pipeline.strategies,
        busy.schedule(clock),
        **KINDS[kind],
    )


def _digests(found: Iterator[str]) -> tuple[list[str], set[str]]:
    """The differences that are not a plan's configuration digest, and the fields those are in."""

    rest, digests = [], set()
    for each in found:
        at = each.split(": ", 1)[0].rsplit(".", 1)[-1]
        if at == "algorithm_id":
            digests.add(at)
        else:
            rest.append(each)
    return rest, digests


# --------------------------------------------------------------------------- #
# One run, however its instants are held
# --------------------------------------------------------------------------- #


def test_the_workload_does_what_it_is_here_to_do() -> None:
    result = inputs(seconds, "queued").uninterrupted()
    state = result.state
    orders = state.oms.orders.orders()
    assert {order.status for order in orders} >= {
        OrderStatus.FILLED,
        OrderStatus.CANCELLED,
        OrderStatus.EXPIRED,
        OrderStatus.ACCEPTED,
    }
    assert {order.side for order in orders} == {Side.BUY, Side.SELL}
    assert len(state.fills) >= 40
    assert {each.type for each in state.portfolio.ledger.transactions} >= {
        TransactionType.BUY,
        TransactionType.SELL,
        TransactionType.FUNDING,
        TransactionType.DIVIDEND,
        TransactionType.INTEREST,
        TransactionType.FEE,
        TransactionType.VARIATION_MARGIN,
    }
    assert {position.currency for position in state.portfolio.positions.values()} == {"USD", "EUR"}
    assert any(position.quantity < 0 for position in state.portfolio.positions.values())
    moments = Counter(record.timestamp for record in busy.dataset(seconds).records)
    assert max(moments.values()) == 4


@pytest.mark.parametrize("moved", MOVED)
@pytest.mark.parametrize("kind", KINDS)
def test_nothing_a_run_holds_depends_on_how_its_instants_are_held(kind: str, moved: int) -> None:
    stated = inputs(seconds, kind).uninterrupted()
    held = inputs(counted(moved), kind).uninterrupted()
    rest, digests = _digests(differences(held, stated, moved))
    assert rest == []
    # A plan's configuration names its window, so a counted one has its own name.
    assert digests == ({"algorithm_id"} if "worked" in kind else set())
    assert type(held.state.portfolio_snapshots[-1].timestamp) is Instant


def test_a_slice_has_one_name_however_its_instant_is_held() -> None:
    """Its event is named after its instant, and not drawn from the run's identifiers."""

    class Hears(BaseStrategy):
        def __init__(self) -> None:
            self.heard: list[str] = []

        def on_slice(self, context: StrategyContext, event: SliceClosed) -> tuple[Intent, ...]:
            self.heard.append(event.event_id)
            return ()

    def heard(*instants: float) -> list[str]:
        strategy = Hears()
        BacktestEngine.run(
            backtest_config("S"),
            MarketDataset.of(
                "slices", [sized_quote("SHARE", at, D(100), D(10)) for at in instants]
            ),
            running_strategy_state("S", strategy, subscriptions=frozenset({"*"})),
            context_factory,
        )
        return strategy.heard

    five, half_past = Instant.of(seconds=5), Instant.of(seconds=6, nanoseconds=500_000_000)
    assert heard(5.0, 6.5) == heard(five, half_past) == ["SLICE-5.0", "SLICE-6.5"]
    after = Instant.of(seconds=5, nanoseconds=1)
    assert heard(five, after) == ["SLICE-5.0", "SLICE-5000000001ns"]


def test_a_run_given_counts_is_another_statement_of_the_same_result() -> None:
    """The figures are one; the digest of what was stated is not, and none given floats moved."""

    stated, held = (digest_run(inputs(clock).uninterrupted()) for clock in (seconds, counted()))
    for name in ("result_id", "configuration", "configuration_id"):
        assert getattr(held, name) != getattr(stated, name)
    held, stated = (
        replace(each, result_id="", configuration="", configuration_id="")
        for each in (held, stated)
    )
    assert held == stated


# --------------------------------------------------------------------------- #
# Paused anywhere, and carried on from what was written
# --------------------------------------------------------------------------- #

#: A number in a payload that could be one of this run's instants, rounded.
_BARE: Final = re.compile(r"(?<![\w.\"-])1749[0-9]{6}(?:\.[0-9]+)?(?![\w.])")


def _apart(state: RunState, other: RunState) -> str | None:
    """Where the payloads of two states first differ, or ``None``: they are one, byte for byte."""

    mine, theirs = (serialize(capture_run(each)) for each in (state, other))
    if mine == theirs:
        return None
    at = next((n for n, (a, b) in enumerate(zip(mine, theirs, strict=False)) if a != b), len(mine))
    return f"{mine[max(0, at - 120) : at + 60]}\nbeside\n{theirs[max(0, at - 120) : at + 60]}"


@pytest.mark.parametrize("kind", KINDS)
def test_a_counted_replay_pauses_anywhere_and_resumes_to_its_end(kind: str) -> None:
    given = inputs(counted(789), kind)
    whole = given.uninterrupted()
    for after in PAUSES:
        text = serialize(capture_replay(given.paused(after)))
        assert _BARE.findall(text) == []
        resumed = given.resumed(replay_from_primitives(deserialize(text)))
        assert _apart(resumed.run, whole.run) is None
        for book in ("algorithms", "queue"):
            ours, theirs = getattr(resumed, book, None), getattr(whole, book, None)
            assert list(differences(ours, theirs, 0)) == []


@pytest.mark.parametrize("kind", KINDS)
def test_only_a_payload_holding_a_count_is_written_at_the_version_that_says_so(kind: str) -> None:
    def versions(value: Any, at: str = "") -> Iterator[tuple[str, int]]:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "schema_version":
                    yield at, item
                yield from versions(item, f"{at}.{key}")
        elif isinstance(value, list):
            for item in value:
                yield from versions(item, at)

    stated, held = (
        dict(versions(deserialize(serialize(capture_replay(inputs(clock, kind).paused(233))))))
        for clock in (seconds, counted())
    )
    assert held.keys() == stated.keys()
    assert {at: held[at] for at in held if held[at] != stated[at]} == {
        "": 4,
        ".run": 6,
        ".run.pipeline": 10,
        ".run.pipeline.allocation": 4,
        ".run.pipeline.oms": 3,
        ".run.pipeline.portfolio": 6,
    } | ({".algorithms": 2} if "worked" in kind else {})


def test_a_run_that_keeps_little_keeps_the_same() -> None:
    """Dropped entries, packed ones and the snapshots kept: none of it is read as a float."""

    policy = RetentionPolicy(market_history=20, steps=20, audit_events=30, results=25)
    stated, held = (
        inputs(clock, "queued", policy).uninterrupted() for clock in (seconds, counted(789))
    )
    assert list(differences(held, stated, 789)) == []
    assert held.state.market.history.dropped > 200
    given = inputs(counted(789), "queued", policy)
    text = serialize(capture_replay(given.paused(150)))
    resumed = given.resumed(replay_from_primitives(deserialize(text)))
    assert _apart(resumed.run, held.run) is None


# --------------------------------------------------------------------------- #
# A chain of checkpoints, and an older state carried on
# --------------------------------------------------------------------------- #


def _by_hand(
    cursor: ScheduleCursor, state: RunState, records: Sequence[MarketRecord]
) -> tuple[ScheduleCursor, RunState]:
    """What a driver does for each record, written out."""

    for record in records:
        cursor, state = cursor.before(state, record.timestamp, context_factory)
        state = RunEngine.close_slice(state, context_factory, cursor.rates, before=record.timestamp)
        state, _ = RunEngine.advance(state, record, context_factory, rates=cursor.rates)
    return cursor, state


def _finished(cursor: ScheduleCursor, state: RunState, last: float) -> RunState:
    cursor, state = cursor.finish(state, context_factory, last)
    return RunEngine.finalize(RunEngine.close_slice(state, context_factory, cursor.rates))


#: How many records each checkpoint of a chain is taken after.
TAKEN: Final = (60, 150, 233)


def _chain(
    clocks: Sequence[busy.Clock], taken: Sequence[int] = TAKEN
) -> tuple[list[str], RunState]:
    """A run checkpointed at each of ``taken``, the records up to each stated by its own clock."""

    config = busy.config(clocks[0])
    # Built outside the run's scope, as a driver's caller builds it.
    strategies = busy.strategies(clocks[0])
    links: list[str] = []
    mark: CheckpointMark | None = None
    done = 0
    with id_scope(config.seed):
        state = replace(RunEngine.initialize(config, strategies), source_id="BUSY")
        for clock, until in zip(clocks, taken, strict=True):
            records = busy.dataset(clock).records
            cursor = ScheduleCursor.start(busy.schedule(clock), state.last_record_timestamp)
            cursor, state = _by_hand(cursor, state, records[done:until])
            link, mark = checkpoint(state, mark)
            links.append(link)
            done = until
    return links, state


def _carried_on(state: RunState, clock: busy.Clock, done: int) -> RunState:
    """``state``, as it was restored, run on ``clock``'s records and schedule to their end."""

    records = busy.dataset(clock).records
    cursor = ScheduleCursor.start(busy.schedule(clock), state.last_record_timestamp)
    with RunEngine.resume(state):
        cursor, state = _by_hand(cursor, state, records[done:])
        return _finished(cursor, state, records[-1].timestamp)


def _whole(clock: busy.Clock) -> RunState:
    return BacktestEngine.run(
        busy.config(clock),
        busy.dataset(clock),
        busy.strategies(clock),
        context_factory,
        schedule=busy.schedule(clock),
    ).run


def test_a_chain_of_counted_checkpoints_is_the_run_it_was_taken_of() -> None:
    links, state = _chain([counted(789)] * 3)
    assert not any(_BARE.search(link) for link in links)
    restored = restore_checkpoints(links, busy.objects(counted(789)))
    assert _apart(restored, state) is None
    ended = _carried_on(restored, counted(789), TAKEN[-1])
    assert _apart(ended, _whole(counted(789))) is None


def test_an_older_state_is_carried_on_by_counted_records_as_it_is() -> None:
    """Begun on floats, continued on counts: each kept as it was stated, and one run."""

    links, _ = _chain([seconds] * 3)
    versions = deserialize(links[0])["run"]
    assert (versions["schema_version"], versions["pipeline"]["schema_version"]) == (5, 9)
    ended = _carried_on(restore_checkpoints(links, busy.objects(counted())), counted(), TAKEN[-1])
    assert list(differences(ended, _whole(seconds), 0, restored=True)) == []
    older, newer = ended.pipeline.fills[0].filled_at, ended.pipeline.fills[-1].filled_at
    assert (type(older), type(newer)) == (float, Instant)
    # What was measured across the change is seconds, as a time always was.
    held = [each.holding_period_seconds for each in ended.pipeline.trade_records]
    assert {type(each) for each in held} == {float, type(None)}
    # And it is written, read back and written again as the same thing.
    text = serialize(capture_run(ended))
    again = restore_run(run_from_primitives(deserialize(text)), busy.objects(counted()))
    assert serialize(capture_run(again)) == text
    assert deserialize(text)["schema_version"] == 6


def test_a_chain_begun_on_floats_and_continued_on_counts_is_read_whole() -> None:
    links, state = _chain([seconds, seconds, counted()])
    declared = [deserialize(link)["run"]["schema_version"] for link in links]
    assert declared == [5, 5, 6]
    for upto in (1, 2, 3):
        restored = restore_checkpoints(links[:upto], busy.objects(counted()))
        ended = _carried_on(restored, counted(), TAKEN[upto - 1])
        assert list(differences(ended, _whole(seconds), 0, restored=True)) == []
    whole = restore_checkpoints(links, busy.objects(counted()))
    assert _apart(whole, state) is None


def test_a_chain_whose_middle_alone_counts_is_read_whole() -> None:
    links, state = _chain([seconds, counted(), seconds])
    declared = [deserialize(link)["run"]["schema_version"] for link in links]
    # A segment states what it adds, and an order it still holds was placed at a count.
    assert declared == [5, 6, 6]
    whole = restore_checkpoints(links, busy.objects(seconds))
    assert _apart(whole, state) is None
    ended = _carried_on(whole, seconds, TAKEN[-1])
    assert list(differences(ended, _whole(seconds), 0, restored=True)) == []


def test_a_chain_may_have_dropped_every_count_it_held() -> None:
    """Its middle segment is the newer version's, and nothing kept needs it any more."""

    kept = RetentionPolicy(market_history=2, steps=2, audit_events=2, results=2)
    base = backtest_config("IDLE")
    config = replace(base, pipeline=replace(base.pipeline, retention=kept))
    idle = ScriptedStrategy("IDLE", live._ASSET, {})
    strategies = running_strategy_state("IDLE", idle)
    objects = RunObjects(
        RuntimeObjects(config.pipeline.sizing_model, config.pipeline.simulator, {"IDLE": idle}),
        config.fill_policy,
    )
    links: list[str] = []
    mark: CheckpointMark | None = None
    with id_scope(config.seed):
        state = replace(RunEngine.initialize(config, strategies), source_id="IDLE")
        for part, clock in enumerate((seconds, counted(), seconds)):
            for step in range(part * 6, part * 6 + 6):
                at = clock(step * MINUTE)
                quote = sized_quote(live._ASSET, at, D(100 + step), D(10))
                record = MarketRecord(f"R{step}", at, quote)
                state, _ = RunEngine.advance(state, record, context_factory)
            link, mark = checkpoint(state, mark)
            links.append(link)

    declared = [deserialize(link)["run"]["schema_version"] for link in links]
    assert declared == [5, 6, 5]
    text = serialize(capture_run(state))
    assert deserialize(text)["schema_version"] == 5
    assert re.search(r'[0-9]ns"', text) is None
    assert _apart(restore_checkpoints(links, objects), state) is None


# --------------------------------------------------------------------------- #
# An older state restated
# --------------------------------------------------------------------------- #


def test_a_migrated_state_goes_on_as_the_run_that_counted_from_the_start() -> None:
    """Every instant given back exactly: the state, and the run after it, value for value."""

    links, _ = _chain([seconds] * 3)
    migration = to_whole_nanoseconds(
        lambda: restore_checkpoints(links, busy.objects(counted())),
        partial(Instant.recorded, resolution=busy.TICK),
    )
    _, counting = _chain([counted()] * 3)
    assert list(differences(migration.state, counting, 0, restored=True)) == []
    ended = _carried_on(migration.state, counted(), TAKEN[-1])
    assert list(differences(ended, _whole(counted()), 0, restored=True)) == []
    # No instant is left a float: a session's end that a calendar gave is counted too.
    text = serialize(capture_run(migration.state))
    assert re.search(r'(?<![\w.\-"])17(?:49|50)[0-9]{6}', text) is None
    # Every one was a whole number of nanoseconds, so none was rounded; and all are listed.
    assert migration.rounded == {}
    assert {record.timestamp for record in busy.dataset(seconds).records[: TAKEN[-1]]} <= {
        *migration.moments
    }


def test_reading_an_older_state_restates_nothing_unasked() -> None:
    links, state = _chain([seconds] * 3)
    restored = restore_checkpoints(links, busy.objects(seconds))
    assert _apart(restored, state) is None
    assert re.search(r'[0-9]ns"', serialize(capture_run(restored))) is None


# --------------------------------------------------------------------------- #
# A session that trades a venue
# --------------------------------------------------------------------------- #


def _session(clock: busy.Clock, venue_clock: busy.Clock, *, restarted: bool) -> LiveRunState:
    with id_scope(4242):
        return _in_session(clock, venue_clock, restarted)


def _in_session(clock: busy.Clock, venue_clock: busy.Clock, restarted: bool) -> LiveRunState:
    """Two orders sent, one amended and filled in parts, one cancelled; restarted at each step."""

    asset, strategy_id, venue = live._ASSET, live._STRATEGY, live._Venue()
    plan: dict[float, Decimal] = {clock(MINUTE): D("10"), clock(3 * MINUTE): D("7")}
    config = live._config()
    config = replace(
        config,
        start_timestamp=clock(-MINUTE),
        pipeline=replace(
            config.pipeline, account=replace(config.pipeline.account, created_at=clock(-MINUTE))
        ),
    )

    def again(state: LiveRunState) -> LiveRunState:
        if not restarted:
            return state
        objects = live._objects()
        strategies = {strategy_id: ScriptedStrategy(strategy_id, asset, plan)}
        text = serialize(live_snapshot.capture(state))
        return live_snapshot.restore(
            live_snapshot.from_primitives(deserialize(text)),
            replace(objects, pipeline=replace(objects.pipeline, strategies=strategies)),
        )

    def record(tick: int) -> MarketRecord:
        at = clock(tick)
        return MarketRecord("DS-LIVE", at, sized_quote(asset, at, D("100"), D("1000")))

    def fill(name: str, handle: str, quantity: str, tick: int) -> BrokerExecution:
        return BrokerExecution(
            name, handle, asset, D(quantity), D("100.01"), D("0.10"), venue_clock(tick)
        )

    state = LiveSession.initialize(
        config,
        running_strategy_state(strategy_id, ScriptedStrategy(strategy_id, asset, plan)),
        BrokerEngine.initialize("VENUE-X", D("1000000"), "USD"),
        live._ROUTING,
    )
    state, _ = LiveSession.connect(state, venue, clock(-1))
    state, step = LiveSession.advance(again(state), record(MINUTE), context_factory, venue)
    first = step.routed[0].broker_order_id
    assert first is not None
    state, _, _ = LiveSession.amend(
        again(state), venue, ModifyRequest(first, 1, D("12"), D("101"), clock(MINUTE + 5))
    )
    part = fill("X-1", first, "4", MINUTE + 3)
    state, _ = LiveSession.advance(
        again(state), record(2 * MINUTE), context_factory, venue, executions=(part,)
    )
    state, step = LiveSession.advance(again(state), record(3 * MINUTE), context_factory, venue)
    second = step.routed[0].broker_order_id
    assert second is not None
    state, _, _ = LiveSession.cancel(
        again(state), venue, CancelRequest(second, 1, clock(3 * MINUTE + 2))
    )
    confirmed = VenueEvent(E.ORDER_CANCELLED, venue_clock(3 * MINUTE + 9), second)
    state = replace(state, broker=apply_venue_event(state.broker, confirmed)[0])
    rest = (part, fill("X-2", first, "6", 3 * MINUTE + 11))
    state, _ = LiveSession.advance(
        again(state), record(4 * MINUTE), context_factory, venue, executions=rest
    )
    return again(state)


@pytest.mark.parametrize("restarted", [False, True])
def test_a_session_on_counted_instants_does_what_it_does_on_floats(restarted: bool) -> None:
    stated = _session(seconds, seconds, restarted=restarted)
    assert [fill.quantity for fill in stated.run.pipeline.fills] == [D("4"), D("6")]
    for moved in MOVED:
        held = _session(counted(moved), counted(moved), restarted=restarted)
        assert list(differences(held, stated, moved)) == []


def test_a_venue_stamping_decimal_seconds_fills_a_session_that_counts() -> None:
    """A venue's own clock is never refused for the form it is in: only a record's order is."""

    def rounded(tick: int) -> float:
        return seconds(tick) + 3e-7

    for restarted in (False, True):
        state = _session(counted(789), rounded, restarted=restarted)
        first, last = (fill.filled_at for fill in state.run.pipeline.fills)
        assert (first, last) == (rounded(MINUTE + 3), rounded(3 * MINUTE + 11))
        assert type(first) is type(last) is float
        assert type(state.run.current_timestamp) is Instant


@pytest.mark.parametrize("ordering", OrderingGuarantee)
def test_a_run_that_counts_takes_no_rounded_float_after(ordering: OrderingGuarantee) -> None:
    """As the dataset of the same records is refused, so a session can always be replayed."""

    config = replace(backtest_config("S"), ordering=ordering)
    strategies = running_strategy_state("S", ScriptedStrategy("S", live._ASSET, {}))

    def advanced(state: RunState, at: float) -> RunState:
        record = MarketRecord("R", at, sized_quote(live._ASSET, at, D(100), D(10)))
        return RunEngine.advance(state, record, context_factory)[0]

    at = Instant.of(seconds=busy.OPEN, nanoseconds=123_456_789)
    rounded = float(at) + 1.0
    with id_scope(7):
        state = advanced(RunEngine.initialize(config, strategies), at)
        with pytest.raises(MarketValidationError, match="no whole number of nanoseconds"):
            advanced(state, rounded)
        assert state.processed == 1 and state.skipped.to_tuple() == ()
        # Stated as a moment it is one, whichever way; and so is a float that is one.
        assert advanced(state, Instant.nearest(rounded)).processed == 2
        assert advanced(state, busy.OPEN + 1.5).processed == 2
        # And a state older than the counts is carried on by them.
        older = advanced(RunEngine.initialize(config, strategies), rounded)
        assert advanced(older, Instant.nearest(rounded + 1.0)).processed == 2


# --------------------------------------------------------------------------- #
# What a run is captured as
# --------------------------------------------------------------------------- #


def _capture(grid: EveryInstant | FixedInterval) -> CaptureSpec:
    """A series that carries state across its grid, and the trace of every step."""

    return CaptureSpec(
        ReturnExtractor(grid, Costs.GROSS, CashFlows.EXCLUDED, "USD", Insolvency.REFUSE), True
    )


#: Each grid, stated by a run's own clock: every instant, and a minute's half, off the records'.
GRIDS: Final[dict[str, Callable[[busy.Clock], EveryInstant | FixedInterval]]] = {
    "every": lambda clock: EVERY_INSTANT,
    "fixed": lambda clock: FixedInterval(30.0, clock(7)),
}


def _replayed(clock: busy.Clock, grid: str, after: int | None = None) -> Any:
    taken = [0] if after is None else [after]
    return run_captured_replay(
        busy.config(clock),
        busy.dataset(clock),
        busy.strategies(clock),
        context_factory,
        capture=_capture(GRIDS[grid](clock)),
        pause_when=lambda progress: progress.records_replayed == taken[0] > 0,
        schedule=busy.schedule(clock),
    )


@pytest.mark.parametrize("grid", sorted(GRIDS))
def test_a_series_of_counted_instants_is_the_one_its_floats_give(
    grid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[str] = []

    def payload(*logs: Any) -> str:
        """The trace's own text of a step, held to what ``serialize`` makes of it."""

        text = _written(*logs)
        assert text == serialize([[[type(each).__name__, each] for each in log] for log in logs])
        written.append(text)
        return text

    _written = capture_module._payload
    monkeypatch.setattr(capture_module, "_payload", payload)
    stated = _replayed(seconds, grid).record
    assert len(stated.instants) > 30 and any(each for each in stated.returns)
    assert not re.search(r'[0-9]ns"', "".join(written))
    for moved in MOVED:
        written.clear()
        held = _replayed(counted(moved), grid).record
        # What it is a series of is stated by its instants, and so is what names it.
        names = ("series_id", "configuration_id", "trace_id")
        assert all(getattr(held, name) != getattr(stated, name) for name in names)
        assert (held.extractor_id == stated.extractor_id) is (grid == "every")
        for each in fields(stated):
            if each.name not in ("extractor_id", *names):
                mine, theirs = (getattr(record, each.name) for record in (held, stated))
                assert list(differences(mine, theirs, moved, each.name)) == []
        assert {type(at) for at in held.instants} == {Instant}
        assert _BARE.search("".join(written)) is None


@pytest.mark.parametrize("grid", sorted(GRIDS))
def test_a_captured_counted_replay_pauses_anywhere(grid: str) -> None:
    clock = counted(789)
    whole = _replayed(clock, grid)
    for after in PAUSES:
        paused = _replayed(clock, grid, after)
        assert isinstance(paused, PausedReplay)
        text = serialize(capture_replay(paused))
        assert _BARE.search(text) is None
        restored = restore_replay(
            replay_from_primitives(deserialize(text)),
            busy.objects(clock),
            busy.dataset(clock),
            schedule=busy.schedule(clock),
        )
        resumed = resume_captured_replay(restored, context_factory)
        assert isinstance(resumed, CapturedReplay)
        assert resumed.record == whole.record
        assert _apart(resumed.result.backtest.run, whole.result.backtest.run) is None
