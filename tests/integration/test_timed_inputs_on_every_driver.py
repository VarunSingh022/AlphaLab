"""What a run is told between its records, told to it by every driver (ADR-0095).

A backtest and a replay took rates, timers, dividends, interest, releases and the
rest as a schedule. A paper session took none, and a live one had no call for a timer
or a cash flow, so a strategy that used one ran in a backtest and nowhere else
without a driver written by hand.

Here every frozen workload the releases left is run again as a paper session and is
the backtest's own record; and a live session takes the same schedule record by
record, hears a timer while its market is quiet, and after a restart is told nothing
twice.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    Funding,
    MarketDataset,
    RunSchedule,
    ScheduleCursor,
    ScheduledCashFlow,
    ScheduledDistribution,
)
from alphalab.backtesting.schedule import ScheduleValidationError
from alphalab.broker import BrokerEngine, PaperBroker
from alphalab.common.ids import id_scope
from alphalab.common.instant import Instant
from alphalab.core.enums import AssetType
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming
from alphalab.execution.queue import QueueBook
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.record import MarketRecord
from alphalab.market.source import SequenceSource
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio.types import TransactionType
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.inputs import InputCursor, InputsReached
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.runtime.schedule_check import NO_SCHEDULE, ScheduleRecording
from alphalab.runtime.session import TradingSession
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import BaseStrategy, Intent
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import SliceClosed, TimerEvent
from tests.integration.harness import (
    backtest_config,
    context_factory,
    registry_of,
    running_strategy_state,
    sized_quote,
)
from tests.regression.v4_2_1_workloads import FrozenReplay
from tests.regression.v4_3_0_workloads import FROZEN_REPLAYS

D = Decimal
SID = "TOLD"
ASSET = "5d41402a-bc4b-4a76-b971-9d911017c592"

# --------------------------------------------------------------------------- #
# A paper session
# --------------------------------------------------------------------------- #

#: Every workload a release froze, but the two whose driver holds a book beside the run.
PAPERABLE = [
    frozen
    for frozen in FROZEN_REPLAYS
    if frozen.inputs().execution is None and frozen.inputs().queue is None
]


def _record(state: RunState) -> dict[str, Any]:
    """The run's record but for the environment it names."""

    payload: dict[str, Any] = json.loads(serialize(capture_run(state)))
    del payload["mode"]
    return payload


def _apart(left: Any, right: Any, at: str = "$") -> str | None:
    """Where two payloads first differ, or ``None``."""

    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return f"{at}: {sorted(left.keys() ^ right.keys())}"
        found = (_apart(left[key], right[key], f"{at}.{key}") for key in left)
        return next((each for each in found if each), None)
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return f"{at}: {len(left)} / {len(right)} items"
        pairs = enumerate(zip(left, right, strict=True))
        found = (_apart(a, b, f"{at}[{index}]") for index, (a, b) in pairs)
        return next((each for each in found if each), None)
    return None if left == right else f"{at}: {str(left)[:80]} / {str(right)[:80]}"


def test_the_frozen_workloads_a_session_can_run_hold_schedules() -> None:
    assert len(PAPERABLE) == 18
    assert sum(1 for frozen in PAPERABLE if len(frozen.inputs().schedule)) == 10


@pytest.mark.parametrize("frozen", PAPERABLE, ids=lambda frozen: frozen.fixture)
def test_a_paper_session_is_the_backtest_of_its_records(frozen: FrozenReplay) -> None:
    inputs = frozen.inputs()
    config = replace(inputs.config, compile_analytics=False)
    backtest = BacktestEngine.run(
        config, inputs.dataset, inputs.strategies(), inputs.contexts, schedule=inputs.schedule
    )
    source = SequenceSource.from_records(inputs.dataset.dataset_id, inputs.dataset.records)
    session = TradingSession.run(
        replace(config, mode=ExecutionMode.PAPER),
        source,
        inputs.strategies(),
        inputs.contexts,
        schedule=inputs.schedule,
    )
    assert session.config.mode is ExecutionMode.PAPER
    assert _apart(_record(session), _record(backtest.run)) is None


class _BuysOnATimer(BaseStrategy):
    """Ten at each timer, and nothing else."""

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        return (Intent(SID, ASSET, D(10), timestamp=event.timestamp),)


def _state(strategy: BaseStrategy) -> Any:
    return running_strategy_state(SID, strategy)


def _timer(at: float, name: str = "rebalance") -> TimerEvent:
    return TimerEvent(event_id=f"T-{name}-{at}", timestamp=at, timer_id=name, schedule_type="once")


def _quotes(*instants: float) -> tuple[MarketRecord, ...]:
    return tuple(
        MarketRecord(f"Q{at}", at, sized_quote(ASSET, at, D(100) + D(str(at)), D(1000)))
        for at in instants
    )


def _quote(at: float) -> MarketRecord:
    return _quotes(at)[0]


def _paper(config: RunConfig, records: tuple[MarketRecord, ...], **given: Any) -> RunState:
    source = SequenceSource.from_records("paper", records)
    return TradingSession.run(
        replace(config, mode=ExecutionMode.PAPER),
        source,
        _state(_BuysOnATimer()),
        context_factory,
        **given,
    )


def test_a_session_told_nothing_is_what_it_was_and_one_past_its_data_is_not_told() -> None:
    config = backtest_config(SID, seed=7, compile_analytics=False)
    records = _quotes(2.0, 3.0, 4.0)
    bare = _paper(config, records)
    late = _paper(config, records, schedule=RunSchedule.of(timers=[_timer(4.5)]))
    due = _paper(config, records, schedule=RunSchedule.of(timers=[_timer(2.5)]))

    assert _apart(_record(bare), _record(late)) is None
    assert not bare.pipeline.fills
    assert [fill.filled_at for fill in due.pipeline.fills] == [3.0]


def test_what_is_due_before_a_record_the_session_skips_is_applied() -> None:
    """A stale record is time passing: the timer before it fires, and its order waits."""

    config = replace(
        backtest_config(SID, seed=7, compile_analytics=False), max_market_data_age_seconds=1.0
    )
    records = _quotes(2.0, 3.0, 4.0)
    schedule = RunSchedule.of(timers=[_timer(2.5)])
    state = _paper(config, records, clock=(2.0, 9.0, 4.0), schedule=schedule)

    assert [skipped.record.timestamp for skipped in state.skipped] == [3.0]
    assert [fill.filled_at for fill in state.pipeline.fills] == [4.0]


@pytest.mark.parametrize(
    ("schedule", "bound"),
    [(None, NO_SCHEDULE), (RunSchedule.of(timers=[_timer(2.5)]), None)],
    ids=["none", "one"],
)
def test_a_session_whose_configuration_records_its_schedule_records_it(
    schedule: RunSchedule | None, bound: Any
) -> None:
    config = backtest_config(SID, seed=7, compile_analytics=False)
    recording = replace(config, schedule_recording=ScheduleRecording.IN_RECORD)
    state = _paper(recording, _quotes(2.0, 3.0), schedule=schedule)

    assert state.schedule_binding == (bound if schedule is None else schedule.binding)
    assert _paper(config, _quotes(2.0, 3.0), schedule=schedule).schedule_binding is None


EUR_RECORD = InstrumentRecord("ACME.DE", AssetType.EQUITY, "XETR", "EUR")


class _BuysAtASlice(BaseStrategy):
    """Ten of the euro share when an instant is whole: sized in dollars, at a rate."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if event.timestamp != 3.0:
            return ()
        return (Intent(SID, EUR_RECORD.asset_id, D(10), timestamp=event.timestamp),)


def test_a_sessions_slices_close_at_its_schedules_rates() -> None:
    base = _live_config()
    pipeline = replace(
        base.pipeline,
        routing=ExecutionRouting.SIMULATED,
        instruments=registry_of(EUR_RECORD),
        fill_timing=FillTiming.NEXT_EVENT,
    )
    config = replace(base, mode=ExecutionMode.PAPER, pipeline=pipeline)
    records = tuple(
        MarketRecord(
            f"E{at}",
            at,
            replace(
                sized_quote(EUR_RECORD.asset_id, at, D(100), D(1000)), venue="XETR", currency="EUR"
            ),
        )
        for at in (2.0, 3.0, 4.0)
    )
    schedule = RunSchedule.of(rates=[RATE], fundings=[Funding(D("5000.00"), "EUR", 1.8)])
    states = running_strategy_state(SID, _BuysAtASlice(), subscriptions=frozenset({"slices"}))
    source = SequenceSource.from_records("euro", records)
    state = TradingSession.run(config, source, states, context_factory, schedule=schedule)

    assert [fill.filled_at for fill in state.pipeline.fills] == [4.0]
    assert state.pipeline.portfolio.cash.balance("EUR") == D("4000.00")


# --------------------------------------------------------------------------- #
# Where a run stands in its schedule
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("reached", "pending"),
    [
        (None, [2.0, 3.0, 3.0]),
        (InputsReached(1.9, through=True), [2.0, 3.0, 3.0]),
        (InputsReached(2.0, through=False), [2.0, 3.0, 3.0]),
        (InputsReached(2.0, through=True), [3.0, 3.0]),
        (InputsReached(3.0, through=False), [3.0]),
        (InputsReached(3.0, through=True), []),
    ],
)
def test_a_cursor_stands_where_the_run_had_got_to(
    reached: InputsReached | None, pending: list[float]
) -> None:
    """At an instant's records a rate has been told and a timer has not; past it, both."""

    schedule = RunSchedule.of(timers=[_timer(2.0), _timer(3.0)], rates=[replace(LATER, as_of=3.0)])
    cursor = schedule.cursor_for(_live_config(), reached=reached)

    assert [entry.at for entry in cursor.pending] == pending
    told = len(cursor.rates.rates)
    assert told == (1 if reached is not None and reached.at == 3.0 else 0)


def test_an_instant_no_order_places_among_the_inputs_is_refused_before_any_is_applied() -> None:
    schedule = RunSchedule.of(timers=[_timer(2.0000000001)])
    config = _live_config()
    counted = Instant(nanoseconds=2_000_000_001)
    with id_scope(11):
        state = RunEngine.initialize(config, _state(_BuysOnATimer()))
        for ask in (schedule.cursor_for(config).before, schedule.cursor_for(config).through):
            with pytest.raises(ScheduleValidationError, match="no whole number of nanoseconds"):
                ask(state, counted, context_factory)
        # One that is told apart from the entry's own rounding is not refused for it.
        cursor, _ = schedule.cursor_for(config).before(state, 2.0, context_factory)
        assert cursor.position == 0


# --------------------------------------------------------------------------- #
# A hand-written loop over the drivers' own steps
# --------------------------------------------------------------------------- #


def test_a_session_stepped_by_hand_takes_its_rates() -> None:
    frozen = next(each for each in PAPERABLE if each.fixture == "replay_fx_roll.json").inputs()
    config = replace(frozen.config, mode=ExecutionMode.PAPER, compile_analytics=False)
    records = frozen.dataset.records
    source = SequenceSource.from_records("fx", records)
    whole = TradingSession.run(
        config, source, frozen.strategies(), frozen.contexts, schedule=frozen.schedule
    )
    strategies = frozen.strategies()
    with id_scope(config.seed):
        state = replace(TradingSession.initialize(config, strategies), source_id="fx")
        cursor = frozen.schedule.cursor_for(config)
        for record in records:
            cursor, state = cursor.before(state, record.timestamp, frozen.contexts)
            state = RunEngine.close_slice(
                state, frozen.contexts, cursor.rates, before=record.timestamp
            )
            state, _ = TradingSession.advance(state, record, frozen.contexts, rates=cursor.rates)
        cursor, state = cursor.finish(state, frozen.contexts)
        state = RunEngine.close_slice(state, frozen.contexts, cursor.rates)

    assert serialize(capture_run(state)) == serialize(capture_run(whole))


@pytest.mark.parametrize("driver", [BacktestEngine, TradingSession])
def test_a_run_stepped_by_hand_keeps_its_orders_places_in_their_queues(
    driver: type[BacktestEngine | TradingSession],
) -> None:
    frozen = next(each for each in FROZEN_REPLAYS if each.fixture == "replay_queue.json").inputs()
    whole = BacktestEngine.run(
        frozen.config, frozen.dataset, frozen.strategies(), frozen.contexts, queue=frozen.queue
    )
    strategies = frozen.strategies()
    book = QueueBook(frozen.queue)
    with id_scope(frozen.config.seed):
        state = driver.initialize(whole.config, strategies)
        for record in frozen.dataset.records:
            state = RunEngine.close_slice(state, frozen.contexts, before=record.timestamp)
            state, result = driver.advance(state, record, frozen.contexts, queue=book)
            assert result is not None and result.queue is not None
            book = result.queue

    held = [fill.fill_id for fill in state.pipeline.fills]
    assert held == [fill.fill_id for fill in whole.run.pipeline.fills] and held
    bare = BacktestEngine.run(
        frozen.config, frozen.dataset, frozen.strategies(), frozen.contexts
    ).run.pipeline.fills
    assert [f.filled_at for f in bare] != [f.filled_at for f in state.pipeline.fills]


def test_a_backtest_stepped_by_hand_takes_its_rates() -> None:
    frozen = next(each for each in PAPERABLE if each.fixture == "replay_fx_roll.json").inputs()
    whole = BacktestEngine.run(
        frozen.config,
        frozen.dataset,
        frozen.strategies(),
        frozen.contexts,
        schedule=frozen.schedule,
    )
    strategies = frozen.strategies()
    with id_scope(frozen.config.seed):
        state = BacktestEngine.initialize(whole.config, strategies)
        state = replace(state, source_id=frozen.dataset.dataset_id)
        cursor = frozen.schedule.cursor_for(frozen.config)
        for record in frozen.dataset.records:
            cursor, state = cursor.before(state, record.timestamp, frozen.contexts)
            state = BacktestEngine.close_slice(
                state, frozen.contexts, cursor.rates, before=record.timestamp
            )
            state, _ = BacktestEngine.advance(state, record, frozen.contexts, cursor.rates)
        cursor, state = cursor.finish(state, frozen.contexts)
        state = BacktestEngine.close_slice(state, frozen.contexts, cursor.rates)
        result = BacktestEngine.finalize(state)

    assert serialize(capture_run(result.run)) == serialize(capture_run(whole.run))


# --------------------------------------------------------------------------- #
# A live session
# --------------------------------------------------------------------------- #


def _live_config(seed: int | None = 11) -> RunConfig:
    base = backtest_config(SID, seed=seed, compile_analytics=False)
    pipeline = replace(
        base.pipeline,
        routing=ExecutionRouting.EXTERNAL,
        also_settles=frozenset({"EUR"}),
        budget=base.pipeline.budget.in_currency("USD"),
    )
    return replace(base, pipeline=pipeline, mode=ExecutionMode.LIVE)


def _started(venue: PaperBroker, strategy: BaseStrategy, seed: int | None = 11) -> LiveRunState:
    state = LiveSession.initialize(
        _live_config(seed),
        _state(strategy),
        BrokerEngine.initialize("VENUE", D(1_000_000), "USD"),
        RoutingConfig(venue="VENUE", currency="USD"),
    )
    return LiveSession.connect(state, venue, 1.5)[0]


def _again(state: LiveRunState, strategy: BaseStrategy) -> LiveRunState:
    """Through JSON text and back, as a restarted process reads it."""

    config = state.run.config
    live = RuntimeObjects(config.pipeline.sizing_model, config.pipeline.simulator, {SID: strategy})
    objects = RunObjects(live, config.fill_policy)
    return restore(from_primitives(deserialize(serialize(capture(state)))), objects)


def _due(state: LiveRunState) -> tuple[Any, ...]:
    """The fills the venue's mirror holds and the run has not booked."""

    booked = {str(report.execution_id) for report in state.run.pipeline.execution.history}
    return tuple(e for e in state.broker.executions.values() if e.execution_id not in booked)


RATE = FxRate("EUR", "USD", D("1.10"), 1.0, "test")
LATER = FxRate("EUR", "USD", D("1.25"), 3.5, "test")
DIVIDEND = ScheduledDistribution(ASSET, D("0.50"), "USD", 5.0)
COUPON = ScheduledCashFlow(CashFlow(CashFlowKind.INTEREST, D("40.00"), "EUR"), 6.0)
SCHEDULE = RunSchedule.of(
    rates=[RATE, LATER],
    fundings=[Funding(D("1000.00"), "EUR", 1.8)],
    timers=[_timer(2.5)],
    distributions=[DIVIDEND],
    cash_flows=[COUPON],
)
INSTANTS = (2.0, 3.0, 4.0, 5.0, 6.0, 7.0)


@pytest.mark.parametrize("restart", [None, 0, 1, 2, 3, 4, 5])
def test_a_live_session_books_what_its_schedule_says_as_a_backtest_does(
    restart: int | None,
) -> None:
    """Rates, a funding, a dividend on what a timer bought, and a coupon in euros."""

    venue, contexts = PaperBroker(FREE), context_factory
    records = _quotes(*INSTANTS)
    with id_scope(11):
        state = _started(venue, _BuysOnATimer())
        cursor: InputCursor = LiveSession.inputs_for(state, SCHEDULE)
        for step, record in enumerate(records):
            if step == restart:
                state = _again(state, _BuysOnATimer())
                cursor = LiveSession.inputs_for(state, SCHEDULE)
            state, taken = LiveSession.advance(
                state, record, contexts, venue, executions=_due(state), inputs=cursor
            )
            assert taken.inputs is not None
            cursor = taken.inputs
            assert state.inputs_reached == InputsReached(record.timestamp, through=False)

    backtest = BacktestEngine.run(
        replace(
            _live_config(),
            mode=ExecutionMode.BACKTEST,
            pipeline=replace(_live_config().pipeline, routing=ExecutionRouting.SIMULATED),
        ),
        MarketDataset("live", records),
        _state(_BuysOnATimer()),
        contexts,
        schedule=SCHEDULE,
    )
    live, back = state.run.pipeline.portfolio, backtest.run.pipeline.portfolio
    trades = {TransactionType.BUY, TransactionType.SELL}
    flows = [
        [
            (entry.type.name, entry.currency, entry.timestamp, entry.quantity * entry.price)
            for entry in book.ledger.transactions
            if entry.type not in trades
        ]
        for book in (live, back)
    ]
    assert flows[0] == flows[1]
    assert [(name, at, amount) for name, _, at, amount in flows[0]][1:] == [
        ("DEPOSIT", 1.8, D("1000.00")),
        ("DIVIDEND", 5.0, D("5.00")),
        ("INTEREST", 6.0, D("40.00")),
    ]
    assert live.cash.balance("EUR") == back.cash.balance("EUR") == D("1040.00")
    assert live.positions[ASSET].quantity == back.positions[ASSET].quantity == D(10)
    # The last step valued the euros at the rate in force, dated 3.5.
    assert cursor.rates.rate_at("EUR", "USD", 7.0).rate == D("1.25")


def test_a_timer_fires_in_a_quiet_market_and_its_order_goes_to_the_venue() -> None:
    venue, schedule = PaperBroker(FREE), RunSchedule.of(timers=[_timer(30.0), _timer(60.0)])
    with id_scope(None):
        state = _started(venue, _BuysOnATimer(), seed=None)
        cursor = LiveSession.inputs_for(state, schedule)
        state, _ = LiveSession.advance(state, _quote(2.0), context_factory, venue, inputs=cursor)
        state, cursor, routed, _ = LiveSession.deliver_due(
            state, schedule.cursor_for(state.run.config), venue, context_factory, 29.9
        )
        assert routed == () and len(cursor.pending) == 2

        state, cursor, routed, events = LiveSession.deliver_due(
            state, cursor, venue, context_factory, 30.0
        )
        assert [attempt.routed for attempt in routed] == [True] and events
        assert state.inputs_reached == InputsReached(30.0, through=True)

        # The process dies. No record says that 30.0 has passed; the envelope does.
        state = _again(state, _BuysOnATimer())
        state, cursor, routed, _ = LiveSession.deliver_due(
            state, LiveSession.inputs_for(state, schedule), venue, context_factory, 45.0
        )
        assert routed == () and [entry.at for entry in cursor.pending] == [60.0]
        state, cursor, routed, _ = LiveSession.deliver_due(
            state, cursor, venue, context_factory, 61.0, route=False
        )
        assert routed == () and len(state.unrouted_orders) == 1 and not cursor.pending
        _, held = LiveSession.advance(
            state, _quote(62.0), context_factory, venue, inputs=cursor, route=False
        )
        assert held.routed == () and held.inputs == cursor


def test_what_arrives_during_a_session_joins_what_is_to_come() -> None:
    schedule = RunSchedule.of(timers=[_timer(30.0)], rates=[RATE])
    config = _live_config()
    with id_scope(11):
        state = RunEngine.initialize(config, _state(_BuysOnATimer()))
        cursor, state = schedule.cursor_for(config).through(state, 10.0, context_factory)
        assert cursor.position == 1

        joined = cursor.joined(RunSchedule.of(cash_flows=[COUPON], timers=[_timer(6.0)]))
        assert [entry.at for entry in joined.pending] == [6.0, 6.0, 30.0]
        assert joined.rates is cursor.rates and joined.position == cursor.position
        assert cursor.joined(RunSchedule()) is cursor
        after, state = joined.through(state, 30.0, context_factory)
        assert state.pipeline.portfolio.cash.balance("EUR") == D("40.00")

        # What a restart is given is the schedule with what arrived on it.
        assert after.schedule.cursor_for(config, reached=InputsReached(30.0, True)) == after


@pytest.mark.parametrize(
    ("arrived", "said"),
    [
        (RunSchedule.of(cash_flows=[COUPON]), "dated 6.0, before the timer at 30.0"),
        (RunSchedule.of(timers=[_timer(30.0)]), "is already on the schedule"),
        (RunSchedule.of(timers=[_timer(60.0)]), "is already on the schedule"),
        (
            RunSchedule.of(timers=[_timer(70.0)], rate_max_age_seconds=5.0),
            "holds a rate to None seconds of age",
        ),
        (
            RunSchedule.of(timers=[_timer(Instant(nanoseconds=70_000_000_001))]),
            "no whole number of nanoseconds",
        ),
    ],
    ids=["late", "applied", "held", "tolerance", "clock"],
)
def test_what_arrives_too_late_or_twice_is_refused(arrived: RunSchedule, said: str) -> None:
    rounded = 90.0000000001
    schedule = RunSchedule.of(timers=[_timer(30.0), _timer(60.0), _timer(rounded)])
    config = _live_config()
    with id_scope(11):
        state = RunEngine.initialize(config, _state(_BuysOnATimer()))
        cursor, _ = schedule.cursor_for(config).through(state, 30.0, context_factory)
        with pytest.raises(ScheduleValidationError, match=said):
            cursor.joined(arrived)


def test_a_record_no_order_places_beside_an_input_is_refused() -> None:
    """A session learns its records one at a time, so each is asked as it comes (ADR-0092)."""

    rounded = 2.0000000001
    schedule = RunSchedule.of(timers=[_timer(rounded)])
    config = backtest_config(SID, seed=7, compile_analytics=False)
    counted = tuple(
        replace(record, timestamp=at, payload=replace(record.payload, timestamp=at))
        for record in _quotes(2.0)
        for at in (Instant(nanoseconds=2_000_000_001),)
    )
    with pytest.raises(ScheduleValidationError, match="no whole number of nanoseconds"):
        _paper(config, counted, schedule=schedule)


def test_rates_and_a_schedule_that_carries_them_are_two_answers() -> None:
    venue = PaperBroker(FREE)
    with id_scope(11):
        state = _started(venue, _BuysOnATimer())
        with pytest.raises(RuntimeValidationError, match="two answers to what a currency was"):
            LiveSession.advance(
                state,
                _quote(2.0),
                context_factory,
                venue,
                rates=FxRates.of((RATE,)),
                inputs=LiveSession.inputs_for(state, SCHEDULE),
            )


# --------------------------------------------------------------------------- #
# What the live envelope says
# --------------------------------------------------------------------------- #


def _envelope(reached: InputsReached | None) -> dict[str, Any]:
    with id_scope(11):
        state = _started(PaperBroker(FREE), _BuysOnATimer())
    payload: dict[str, Any] = json.loads(serialize(capture(replace(state, inputs_reached=reached))))
    return payload


def test_only_a_session_that_takes_inputs_says_how_far_it_was_told_them() -> None:
    assert _envelope(None)["schema_version"] == 3
    assert "inputs_reached" not in _envelope(None)
    told = _envelope(InputsReached(30.0, through=True))
    assert told["schema_version"] == 4
    assert told["inputs_reached"] == {"at": 30.0, "through": True}
    assert from_primitives(told).inputs_reached == InputsReached(30.0, through=True)
    counted = _envelope(InputsReached(Instant(nanoseconds=30_000_000_001), through=False))
    assert counted["inputs_reached"]["at"] == "30000000001ns"
    read = from_primitives(counted).inputs_reached
    assert read is not None and type(read.at) is Instant


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"schema_version": 3}, "declares schema version 3"),
        ({"inputs_reached": None}, "inputs_reached"),
        ({"inputs_reached": {"at": 30.0}}, "through"),
        ({"inputs_reached": {"at": 30.0, "through": 1}}, "is not true or false: 1"),
        ({"inputs_reached": {"at": "noon", "through": True}}, "inputs_reached.at"),
        ({"inputs_reached": {"through": True}}, "at"),
    ],
)
def test_an_envelope_that_says_it_otherwise_is_refused(change: dict[str, Any], said: str) -> None:
    payload = _envelope(InputsReached(30.0, through=True)) | change
    with pytest.raises(StateDecodeError, match=said):
        from_primitives(payload)


def test_an_envelope_that_has_lost_how_far_it_was_told_is_refused() -> None:
    payload = _envelope(InputsReached(30.0, through=True))
    del payload["inputs_reached"]
    with pytest.raises(StateDecodeError, match="declares schema version 4"):
        from_primitives(payload)


def test_a_session_keeps_the_furthest_it_was_told() -> None:
    """A record stamped before a quiet market's timer does not take the session back to it."""

    venue = PaperBroker(FREE)
    schedule = RunSchedule.of(timers=[_timer(30.0)])
    with id_scope(11):
        state = _started(venue, _BuysOnATimer())
        cursor: ScheduleCursor = schedule.cursor_for(state.run.config)
        state, _ = LiveSession.advance(state, _quote(2.0), context_factory, venue)
        state, cursor, _, _ = LiveSession.deliver_due(state, cursor, venue, context_factory, 30.0)
        state, _ = LiveSession.advance(state, _quote(29.0), context_factory, venue, inputs=cursor)
        assert state.inputs_reached == InputsReached(30.0, through=True)
        state, cursor, _, _ = LiveSession.deliver_due(state, cursor, venue, context_factory, 31.0)
    assert state.inputs_reached == InputsReached(31.0, through=True)
    assert len(state.run.pipeline.oms.orders.orders()) == 1
