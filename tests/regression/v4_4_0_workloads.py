"""The workloads behind the v4.4.0 golden payloads, defined once (W35, ADR-0101).

``docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py`` runs each workload here, pauses it,
and freezes the payload -- with the ``result_id`` of the same workload run uninterrupted --
under ``tests/fixtures/snapshots/v4.4.0``. ``test_schema_upgrades_v4_4_0.py`` gives each frozen
payload back to the same workload, resumes it with this build and holds the result to that
``result_id``. One definition serves both.

The set is v4.3.0's, written again as 4.4.0 writes it, and one workload for each thing 4.4.0
writes that 4.3.0 never did:

* the pipeline's version 10, for each reason a run has to write it: forwards valued before they
  settle and dealt on margin (ADR-0084, ADR-0085), a fill policy that walks the displayed book
  (ADR-0086), settings kept with their types (ADR-0093), a branch of an identifier stream
  (ADR-0094), capital divided during the run (ADR-0096), news still to be told and requests
  still to be sent (ADR-0098), and orders of which one trades (ADR-0099);
* an algorithm book and a queue book at version 2 (ADR-0086, ADR-0087);
* a registry at version 5, and contracts this release defines (ADR-0080, ADR-0083, ADR-0090);
* time counted in whole nanoseconds, in every part of a run (ADR-0092);
* a run whose record names its schedule (version 6, FUT-047) and a replay paused with its
  capture (version 4, FUT-049);
* a live session at version 4 and its broker at 3; a rate feed holding forward curves
  (version 2); a lifecycle approved, and a run's provenance made, at a counted instant
  (versions 3 and 2).

As in the sets before it, every workload is one the repository already runs, named in its
``origin``. A change to one of them changes what it replays, and the restore then refuses the
payload. The answer is to keep the workload, never to regenerate a fixture.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from types import ModuleType
from typing import Any

from alphalab.backtesting import (
    BacktestResult,
    CapturedReplay,
    CaptureSpec,
    MarketDataset,
    PausedReplay,
    RunSchedule,
    resume_captured_replay,
    run_captured_replay,
)
from alphalab.backtesting.replay_snapshot import ReplaySnapshot
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.regression import v4_3_0_workloads as earlier
from tests.regression.v4_2_1_workloads import FrozenReplay, Inputs
from tests.regression.v4_3_0_workloads import Holds

D = Decimal

module: Callable[[str], ModuleType] = earlier.module


class AtInstants(BaseStrategy):
    """Asks for the units its plan states of an instrument at an instant, and keeps nothing."""

    def __init__(self, sid: str, plan: Mapping[tuple[float, str], Decimal]) -> None:
        self._sid, self._plan = sid, dict(plan)

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        quoted = event.quote
        units = self._plan.get((quoted.timestamp, quoted.asset_id))
        if units is None:
            return ()
        return (Intent(self._sid, quoted.asset_id, units, timestamp=quoted.timestamp),)


# --------------------------------------------------------------------------- #
# Forwards before they settle (ADR-0084, ADR-0085)
# --------------------------------------------------------------------------- #


def _valued_forward() -> Inputs:
    """``test_forward_valuation_in_a_run.paused_at``, discounting on one curve kept throughout."""

    from alphalab.portfolio.forwards import SettlementDiscounts
    from tests.integration import test_forward_valuation_in_a_run as valued
    from tests.integration.harness import context_factory, running_strategy_state
    from tests.integration.test_ndf_settlement import WED

    factors = SettlementDiscounts.of("USD", {valued.VALUE: D("0.9960")}, WED, "a desk's")
    return Inputs(
        valued.config(replace(valued.FACE, discounted=True)),
        valued.DATASET,
        lambda: running_strategy_state("S", valued.Buyer()),
        context_factory,
        lambda: {"S": valued.Buyer()},
        schedule=valued.schedule((replace(valued.CURVES[1], as_of=WED),), (factors,)),
    )


def _margined_forward() -> Inputs:
    """``test_fx_margin_in_a_run.replayed``: a hedge on margin, called twice and cut."""

    from tests.integration import test_fx_margin_in_a_run as margined
    from tests.integration.harness import context_factory, running_strategy_state
    from tests.integration.test_fx_booking import FORWARD, Trader

    return Inputs(
        margined.config("100000", agreements=(margined.CLOSED,)),
        margined.quotes((FORWARD, margined.FALLING)),
        lambda: running_strategy_state("S", Trader(dict(margined.HEDGE))),
        context_factory,
        lambda: {"S": Trader(dict(margined.HEDGE))},
        schedule=margined.inputs(margined.FALLING),
    )


# --------------------------------------------------------------------------- #
# The displayed book, and a place in it (ADR-0086, ADR-0087)
# --------------------------------------------------------------------------- #


def _walking(execution: Any = None) -> Inputs:
    """An order sent on a trade's instant, held to the book it is still to meet."""

    from alphalab.execution.policy import FillTiming
    from tests.integration import test_orders_walk_the_displayed_book as walks
    from tests.integration.harness import context_factory

    records: list[Any] = [
        walks.book(1.0), walks.trade(2.0, "100", 5), walks.book(3.0),
        walks.book(4.0, asks=(("100.3", 90),)), walks.trade(5.0, "100.1", 5), walks.book(6.0),
    ]  # fmt: skip
    plan = {1.0: [walks.buy(60)], 2.0: [walks.buy(150, walks.limit("100.3"))]}

    def script() -> Any:
        return walks.Script(plan)

    return Inputs(
        walks.configured(fill_timing=FillTiming.NEXT_EVENT),
        MarketDataset.of("WALK", tuple(records)),
        lambda: walks.strategies(script()),
        context_factory,
        lambda: {walks.SID: script()},
        execution=execution,
    )


def _walking_plan() -> Inputs:
    """The same, worked by a plan whose one child is still to meet the displayed book."""

    from tests.integration import test_orders_queue_among_recorded_ones as queued

    return _walking(queued.WHOLE)


def _recorded_queue() -> Inputs:
    """``test_orders_queue_among_recorded_ones.replay``: a bid among an L3 feed's orders."""

    from alphalab.execution.policy import ImmediateFill
    from tests.integration import test_orders_queue_among_recorded_ones as queued
    from tests.integration import test_orders_walk_the_displayed_book as walks
    from tests.integration.harness import context_factory

    return Inputs(
        walks.configured(ImmediateFill(), instruments=queued.HALTED),
        MarketDataset.of("WALK", queued.RECORDS),
        lambda: walks.strategies(walks.Script(queued.BID)),
        context_factory,
        lambda: {walks.SID: walks.Script(queued.BID)},
        queue=queued.QUEUE,
    )


# --------------------------------------------------------------------------- #
# What a strategy is given, asks for and is told
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class TypedInputs(Inputs):
    """Inputs whose restore is also given the classes the strategies' settings are of (ADR-0093)."""

    classes: Mapping[str, tuple[type, ...]] = field(default_factory=dict)

    def objects(self) -> RunObjects:
        objects = super().objects()
        return replace(
            objects, pipeline=replace(objects.pipeline, configuration_types=self.classes)
        )


def _typed_settings() -> Inputs:
    """``test_settings_keep_their_types``: every type a setting may be of, kept with it."""

    from alphalab.strategy.configuration import TypedConfiguration
    from tests.integration.harness import backtest_config, context_factory, dataset_of_quotes
    from tests.regression import test_settings_keep_their_types as typed

    return TypedInputs(
        backtest_config(typed.STRATEGY),
        dataset_of_quotes(typed.ASSET, typed.PRICES),
        lambda: typed._started(
            TypedConfiguration.of(typed.SETTINGS), typed._strategy(typed.TRADES)
        ),
        context_factory,
        lambda: {typed.STRATEGY: typed._strategy(typed.TRADES)},
        classes={typed.STRATEGY: typed.CLASSES},
    )


def _divided_capital() -> Inputs:
    """``test_capital_divided_during_a_run``: a book whose members' capital is moved twice."""

    from tests.integration import test_capital_divided_during_a_run as divided

    inputs: Inputs = divided.workload(divided.MOVES)
    return inputs


def _bracket() -> Inputs:
    """``test_orders_that_are_alternatives``: a target and a stop of which one trades."""

    from alphalab.common.order_terms import MARKET
    from alphalab.execution.policy import FillTiming, LiquidityCappedFill
    from tests.integration import test_orders_that_are_alternatives as sets
    from tests.integration.families import family

    plan = {1.0: [(100, MARKET)], 2.0: [(-100, sets.limit(110)), (-100, sets.stop(95))]}
    bars = [
        sets.bar(1, 100, 101, 99, 100), sets.bar(2, 100, 101, 99, 100),
        sets.bar(3, 100, 111, 99, 108, volume=40), sets.bar(4, 108, 109, 94, 96, volume=30),
        sets.bar(5, 96, 97, 90, 91, volume=1_000),
    ]  # fmt: skip
    return family(
        [sets.SHARE, sets.OTHER],
        bars,
        lambda: sets.Trades(plan),
        subscriptions=("bars", "fills", "orders"),
        timing=FillTiming.NEXT_EVENT,
        configure=lambda config: replace(config, fill_policy=LiquidityCappedFill(D(1))),
    )


def _call_put_off() -> Inputs:
    """``test_a_forced_trade_is_placed``: a margin call that waits a package out."""

    from alphalab.instrument.controls import TradingHalt
    from tests.integration import test_a_forced_trade_is_placed as forced

    halt = TradingHalt(2.5, None, asset_id=forced.HEDGE.asset_id)
    inputs: Inputs = forced.closing(halt, forced.FALL, forced.Closes, quoted=3.0)
    return inputs


# --------------------------------------------------------------------------- #
# Contracts, conventions and time
# --------------------------------------------------------------------------- #


def _contracts() -> Inputs:
    """Example 95's credit index and worst-of note, at prices stated and not modelled.

    The registry also holds what no price here moves: a total return swap that resets, funded
    at a rate averaged in arrears; a loan of shares marked to its collateral each day; and a
    note whose compounded rate is rounded, cut off at its end and paid late.
    """

    from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.instrument.registry import register_instruments
    from alphalab.market.quote import Quote
    from alphalab.rates import (
        AveragedInArrears,
        CompoundedInArrears,
        FloatingLeg,
        LegSchedule,
        LoanRevaluation,
        SecuritiesLoanTerms,
        TotalReturnReset,
        TotalReturnSwapTerms,
    )
    from tests.integration import test_overnight_booking as overnight
    from tests.integration.harness import backtest_config, context_factory, running_strategy_state

    ex = module("examples/95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py")
    economics = ex.INDEX.economics
    ends = date(2027, 1, 5)
    monthly = LegSchedule(
        Tenor.parse("1M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("WEEKDAYS",), False
    )
    late = LegSchedule(
        Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False, 2,
        last_payment_lag=0,
    )  # fmt: skip
    funding = FloatingLeg(
        D(1), "USD-SOFR", D("0.004"), DayCount.ACT_360, monthly, 0, "FRBNY",
        AveragedInArrears(lookback=2),
    )  # fmt: skip
    swap = InstrumentRecord(
        "ALDR-TRS", AssetType.TOTAL_RETURN_SWAP, "XOTC", "USD", economics=economics,
        last_trade_at=ex.ny(ends, 12),
        terms=TotalReturnSwapTerms(
            "USD", ex.START, Tenor.parse("1Y"), "ALDR", D(1000), funding, TotalReturnReset.UNITS
        ),
    )  # fmt: skip
    loan = InstrumentRecord(
        "ALDR-LOAN", AssetType.SECURITIES_LOAN, "XOTC", "USD", economics=economics,
        last_trade_at=ex.ny(ends, 12),
        terms=SecuritiesLoanTerms(
            "USD", "ALDR", D(1000), None, D("0.005"), DayCount.ACT_360, ex.START, ends, monthly,
            "US treasuries", LoanRevaluation(D("1.02"), 1, ("WEEKDAYS",)),
        ),
    )  # fmt: skip
    rounded = CompoundedInArrears(rounding=overnight.TO_THE_NOTE, last_lockout=1)
    floater = overnight.note(
        overnight.compounding("0.004", late, rounded), "SOFR-DELAY-2026", date(2026, 7, 6)
    )
    booked = ex.payments(ex.world())
    marks = {
        day: (D("1.20") + D(n) / 100, D(98) + D(n) / 4) for n, day in enumerate(ex.MARKS)
    }  # fmt: skip
    quotes = [
        Quote(record.asset_id, ex.ny(day, 16), price, price, D(10**9), D(10**9), "XOTC", "USD")
        for day, prices in marks.items()
        for record, price in zip((ex.INDEX, ex.NOTE), prices, strict=True)
        if record is ex.INDEX or day <= ex.FINAL
    ]
    first = ex.ny(next(iter(marks)), 16)
    plan = {(first, asset_id): units for asset_id, units in ex.HELD.items()}
    base = backtest_config("HOLDS", starting_cash=ex.CASH)
    pipeline = replace(
        base.pipeline,
        instruments=register_instruments(ex.REGISTRY, (swap, loan, floater)),
        budget=replace(
            base.pipeline.budget, global_capital=ex.CASH, maximum_exposure=ex.CASH * 100,
            strategy_budgets={"HOLDS": ex.CASH},
        ),
    )  # fmt: skip
    return Inputs(
        replace(base, pipeline=pipeline),
        MarketDataset.of("contracts", sorted(quotes, key=lambda q: q.timestamp)),
        lambda: running_strategy_state("HOLDS", AtInstants("HOLDS", plan)),
        context_factory,
        lambda: {"HOLDS": AtInstants("HOLDS", plan)},
        schedule=RunSchedule.of(
            distributions=[d for item in booked for d in item.distributions],
            settlements=[s for item in booked for s in item.settlements],
        ),
    )


def _nanoseconds(**more: Any) -> Inputs:
    """``nanosecond_workload``, every instant a count no float holds, its orders in a queue."""

    from alphalab.runtime.retention import RetentionPolicy
    from tests.integration import nanosecond_workload as busy
    from tests.integration.harness import context_factory

    clock = busy.counted(300)
    return Inputs(
        busy.config(clock, RetentionPolicy()),
        busy.dataset(clock),
        lambda: busy.strategies(clock),
        context_factory,
        lambda: busy.objects(clock).pipeline.strategies,
        busy.schedule(clock),
        **more,
    )


def _nanoseconds_queued() -> Inputs:
    from tests.integration import nanosecond_workload as busy

    return _nanoseconds(queue=busy.QUEUED)


# --------------------------------------------------------------------------- #
# What a run's record says of its inputs, and what it declined
# --------------------------------------------------------------------------- #


def _recorded_schedule() -> Inputs:
    """``test_schedule_in_the_record``: a run whose own record names the schedule it was given."""

    from tests.integration import test_schedule_in_the_record as recorded
    from tests.integration import test_scheduled_inputs as scheduled
    from tests.integration.harness import context_factory

    def planner() -> Any:
        return scheduled.Planner(dict(scheduled.EUR_PLAN))

    return Inputs(
        recorded._recording_config(),
        MarketDataset.of("EUR", scheduled._quotes(scheduled.SAP.asset_id, scheduled.SAP_MIDS)),
        lambda: scheduled._strategies(planner()),
        context_factory,
        lambda: {scheduled.STRATEGY: planner()},
        schedule=scheduled.EUR_SCHEDULE,
    )


@dataclass(frozen=True)
class CapturedInputs(Inputs):
    """Inputs whose replay is captured as it runs, and goes on capturing where it was paused."""

    capture: CaptureSpec | None = None

    def paused(self, after: int) -> PausedReplay:
        paused = self._captured(lambda progress: bool(progress.records_replayed == after))
        if not isinstance(paused, PausedReplay):
            raise AssertionError(f"the replay finished before it had taken {after} records")
        return paused

    def _captured(self, pause_when: Any = None) -> CapturedReplay | PausedReplay:
        assert self.capture is not None
        return run_captured_replay(
            self.config, self.dataset, self.strategies(), self.contexts, capture=self.capture,
            pause_when=pause_when, schedule=self.schedule,
        )  # fmt: skip

    def whole(self) -> CapturedReplay:
        whole = self._captured()
        assert isinstance(whole, CapturedReplay)
        return whole

    def gone_on(self, snapshot: ReplaySnapshot) -> CapturedReplay:
        finished = resume_captured_replay(self.restore(snapshot), self.contexts)
        assert isinstance(finished, CapturedReplay)
        return finished

    def uninterrupted(self) -> BacktestResult:
        return self.whole().result.backtest

    def resumed(self, snapshot: ReplaySnapshot) -> BacktestResult:
        return self.gone_on(snapshot).result.backtest


def _captured() -> CapturedInputs:
    """``test_capturing_a_paused_replay``: gross of commissions, on a grid between the records."""

    from tests.integration import test_capturing_a_paused_replay as capturing

    plain = earlier.FROZEN_REPLAYS[0].inputs()
    return CapturedInputs(
        plain.config, plain.dataset, plain.strategies, plain.contexts, plain.instances,
        plain.schedule, capture=capturing.SPECS["fixed-gross-excluded"],
    )  # fmt: skip


# --------------------------------------------------------------------------- #
# The set
# --------------------------------------------------------------------------- #

V4_4_REPLAYS: tuple[FrozenReplay, ...] = (
    FrozenReplay(
        "replay_valued_forward.json",
        "instrument_valued_forward.json",
        "tests/integration/test_forward_valuation_in_a_run.py",
        2,
        _valued_forward,
        "a policy valuing forwards, the curve and the factors held: portfolio version 6 (ADR-0084)",
    ),
    FrozenReplay(
        "replay_margined_forward.json",
        "instrument_margined_forward.json",
        "tests/integration/test_fx_margin_in_a_run.py",
        5,
        _margined_forward,
        "a dealer's agreement, what is posted with it and an offset working (ADR-0085)",
    ),
    FrozenReplay(
        "replay_walked_book.json",
        "instrument_walked_book.json",
        "tests/integration/test_orders_walk_the_displayed_book.py",
        2,
        _walking,
        "a book this run has taken from, and an order still to meet it (ADR-0086)",
    ),
    FrozenReplay(
        "replay_walked_plan.json",
        "instrument_walked_plan.json",
        "tests/integration/test_orders_walk_the_displayed_book.py",
        2,
        _walking_plan,
        "a plan's child still to meet the displayed book: algorithm book version 2 (ADR-0086)",
    ),
    FrozenReplay(
        "replay_recorded_queue.json",
        "instrument_recorded_queue.json",
        "tests/integration/test_orders_queue_among_recorded_ones.py",
        6,
        _recorded_queue,
        "a place kept among the orders a feed recorded: queue book version 2 (ADR-0087)",
    ),
    FrozenReplay(
        "replay_typed_settings.json",
        None,
        "tests/regression/test_settings_keep_their_types.py",
        3,
        _typed_settings,
        "a strategy's settings, each with its type (ADR-0093)",
    ),
    FrozenReplay(
        "replay_divided_capital.json",
        "instrument_divided_capital.json",
        "tests/integration/test_capital_divided_during_a_run.py",
        10,
        _divided_capital,
        "capital moved between strategies: allocation version 4 (ADR-0096)",
    ),
    FrozenReplay(
        "replay_bracket.json",
        "instrument_bracket.json",
        "tests/integration/test_orders_that_are_alternatives.py",
        3,
        _bracket,
        "a target half filled and the stop it is an alternative to (ADR-0099)",
    ),
    FrozenReplay(
        "replay_call_put_off.json",
        "instrument_call_put_off.json",
        "tests/integration/test_a_forced_trade_is_placed.py",
        13,
        _call_put_off,
        "a margin call that a package has put off for one instant (ADR-0097)",
    ),
    FrozenReplay(
        "replay_contracts.json",
        "instrument_contracts.json",
        "examples/95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py",
        9,
        _contracts,
        "a credit index and a note on two shares held, and a resetting swap and a marked loan "
        "declared: registry version 5 (ADR-0083, ADR-0090)",
    ),
    FrozenReplay(
        "replay_nanoseconds.json",
        "instrument_nanoseconds.json",
        "tests/integration/nanosecond_workload.py",
        90,
        _nanoseconds_queued,
        "every instant a count of nanoseconds that no float holds (ADR-0092)",
    ),
    FrozenReplay(
        "replay_recorded_schedule.json",
        "instrument_recorded_schedule.json",
        "tests/integration/test_schedule_in_the_record.py",
        3,
        _recorded_schedule,
        "a run whose record names its schedule: run version 6 (FUT-047)",
    ),
    FrozenReplay(
        "replay_captured.json",
        None,
        "tests/integration/test_capturing_a_paused_replay.py",
        11,
        _captured,
        "a capture's series and trace so far: replay version 4 (FUT-049)",
    ),
)

#: What each of v4.4's frozen replays must carry.
V4_4_HOLDS: Mapping[str, Holds] = {
    "replay_valued_forward.json": Holds(('"discounted":true', '"forward_base":"USD"'), 10),
    "replay_margined_forward.json": Holds(('"agreements":[', '"posted":{"Dealer":'), 10),
    "replay_walked_book.json": Holds(('"walked":{', '"book_arrival":'), 10),
    "replay_walked_plan.json": Holds(('"arriving":["',), 10),
    "replay_recorded_queue.json": Holds(('"model_type":"MarketByOrderQueue"',), 8),
    "replay_typed_settings.json": Holds(('"typed_config":',), 10),
    "replay_divided_capital.json": Holds(
        ('"allocator":"DIVIDER"', '"event_type":"StrategyCapitalSet"'), 10
    ),
    "replay_bracket.json": Holds(('"one_of":"exit"', '"one_of_by":'), 10),
    "replay_call_put_off.json": Holds(('"put_off":',), 8),
    "replay_contracts.json": Holds(
        (), 8, registry=('"index":"HEDGEROW"', '"revaluation":', '"barrier":', '"payment_lag":')
    ),
    "replay_nanoseconds.json": Holds(('ns"',), 10),
    "replay_recorded_schedule.json": Holds(('"schedule_binding":{',), 8),
    "replay_captured.json": Holds(('"capture":{',), 8),
}

#: What each frozen replay carries that was chosen for it, v4.3.0's and v4.4's.
HOLDS: Mapping[str, Holds] = {**earlier.HOLDS, **V4_4_HOLDS}

#: Every frozen replay of the v4.4.0 set: v4.3.0's, then v4.4's.
FROZEN_REPLAYS: tuple[FrozenReplay, ...] = (*earlier.FROZEN_REPLAYS, *V4_4_REPLAYS)
BY_FIXTURE: Mapping[str, FrozenReplay] = {each.fixture: each for each in FROZEN_REPLAYS}


# --------------------------------------------------------------------------- #
# A live session, stopped with something to tell and something to ask
# --------------------------------------------------------------------------- #

#: The identifier stream the session runs on.
LIVE_SEED = 60


def _bracket_at_a_venue() -> Any:
    from tests.integration import test_alternatives_at_a_venue as sets

    return sets.Pair((-10, sets.TARGET), (-10, sets.STOP))


def _live_inputs() -> RunSchedule:
    from alphalab.backtesting import ScheduledCashFlow
    from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind

    interest = CashFlow(CashFlowKind.INTEREST, D("40.00"), "USD")
    return RunSchedule.of(cash_flows=[ScheduledCashFlow(interest, at) for at in (2.5, 4.5)])


def live_session() -> tuple[str, BacktestResult]:
    """A bracket at a venue, saved with its line down; and the session that was not stopped.

    ``test_alternatives_at_a_venue``. Four of the target are filled and the strategy has not been
    told. Its stop is to be made that much smaller and the venue has not been asked. The session
    is told what its account is paid, and says how far it has been.
    """

    from alphalab.common.ids import id_scope
    from alphalab.persistence import serialize
    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.live_snapshot import capture
    from tests.integration import test_a_session_hears_its_venue as hears

    venue = hears.Street()
    with id_scope(LIVE_SEED):
        state = hears.opened((_bracket_at_a_venue(),), venue)
        inputs = LiveSession.inputs_for(state, _live_inputs())
        state, step = hears.seen(state, venue, 2.0, "100", inputs=inputs)
        (entry,) = state.run.working_orders
        bought = hears.trade(entry, "E", "10", "100", 2.4)
        state, _ = hears.seen(state, venue, 3.0, "100", [bought], inputs=step.inputs)
        state, _ = LiveSession.disconnect(state, venue, "line dropped", 3.2)
        target, _ = state.run.working_orders
        part = hears.trade(target, "X", "4", "102", 3.4)
        state, _ = LiveSession.apply_venue_events(state, [part])
        return serialize(capture(state)), _live_ended(state)


def live_continued(payload: str) -> BacktestResult:
    """The session read back, its strategy built afresh, and taken to its end."""

    from alphalab.persistence import deserialize
    from alphalab.runtime.execution_pipeline import ExecutionRouting
    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.live_snapshot import from_primitives, restore
    from alphalab.runtime.run_snapshot import RunObjects as Objects
    from alphalab.runtime.snapshot import RuntimeObjects
    from tests.integration import test_a_session_hears_its_venue as hears

    config = hears.config(("S",), ExecutionRouting.EXTERNAL)
    pipeline = config.pipeline
    held = RuntimeObjects(
        pipeline.sizing_model, pipeline.simulator, {"S": _bracket_at_a_venue()},
        pipeline.instruments,
    )  # fmt: skip
    state = restore(from_primitives(deserialize(payload)), Objects(held, config.fill_policy))
    with LiveSession.resume(state):
        return _live_ended(state)


def _live_ended(state: Any) -> BacktestResult:
    """The line is up again: the stop is made smaller, and trades."""

    from alphalab.runtime.live import LiveSession
    from tests.integration import test_a_session_hears_its_venue as hears

    venue = hears.Street()
    state, _ = LiveSession.connect(state, venue, 3.6)
    inputs = LiveSession.inputs_for(state, _live_inputs())
    state, step = hears.seen(state, venue, 4.0, "100", inputs=inputs)
    smaller = venue.since()
    state, step = hears.seen(state, venue, 5.0, "97", smaller, inputs=step.inputs)
    _, stop = state.run.working_orders
    sold = hears.trade(stop, "Y", "6", "98", 5.2)
    state, step = hears.seen(state, venue, 6.0, "97", [sold], inputs=step.inputs)
    state, _ = hears.seen(state, venue, 7.0, "97", venue.since(), inputs=step.inputs)
    return BacktestResult(LiveSession.finalize(state).run)


# --------------------------------------------------------------------------- #
# A run taken up on a branch of its stream (ADR-0094)
# --------------------------------------------------------------------------- #


def branched_run() -> tuple[str, BacktestResult]:
    """``test_a_branched_run_is_recorded``: taken up under a name, and saved two records on."""

    from alphalab.persistence import serialize
    from alphalab.runtime.run import RunEngine
    from alphalab.runtime.run_snapshot import capture
    from tests.regression import test_a_branched_run_is_recorded as branch

    half = branch._half()
    saved = branch._on_a_branch(half, branch.RECORDS[branch.CUT : branch.CUT + 2])
    with RunEngine.resume(half, branch="restart 1"):
        whole = RunEngine.finalize(branch._advanced(half, branch.RECORDS[branch.CUT :]))
    return serialize(capture(saved)), BacktestResult(whole)


def branch_continued(payload: str) -> BacktestResult:
    """The run read back and taken on where it stands, on the branch it was saved on."""

    from alphalab.persistence import deserialize
    from alphalab.runtime.run import RunEngine
    from alphalab.runtime.run_snapshot import from_primitives, restore
    from tests.regression import test_a_branched_run_is_recorded as branch

    state = restore(from_primitives(deserialize(payload)), branch._objects())
    with RunEngine.resume(state):
        done = branch._advanced(state, branch.RECORDS[branch.CUT + 2 :])
        return BacktestResult(RunEngine.finalize(done))


# --------------------------------------------------------------------------- #
# A rate feed's curves, and what is filed as evidence
# --------------------------------------------------------------------------- #


def rate_feed() -> str:
    """``test_fx_rate_feed``: a spot rate, two curves and a set of factors: version 2 (ADR-0084)."""

    from alphalab.persistence import serialize
    from alphalab.portfolio.fx_feed import FxFeed, FxQuote, capture
    from tests.regression import test_fx_rate_feed as feeds

    offers = (feeds._curve(), feeds._curve("84.10", as_of=200.0), feeds._factors())
    state, _ = FxFeed.apply(feeds._offered(*offers), FxQuote(feeds._rate("USD", "INR", "83.55")))
    return serialize(capture(state))


def counted_lifecycle() -> str:
    """``test_lifecycle_snapshot``'s registries, approved at a counted instant (ADR-0092)."""

    from alphalab.common.append_log import AppendOnlyLog
    from alphalab.common.instant import Instant
    from alphalab.lifecycle.governance import ApprovalRecord
    from alphalab.lifecycle.snapshot import capture
    from alphalab.persistence import serialize
    from tests.unit.lifecycle import test_lifecycle_snapshot as registries

    state = registries._state()
    at = Instant(nanoseconds=1_766_710_000_123_456_789)
    approval = ApprovalRecord("momentum", 1, "live", "risk", at)
    counted = replace(state, approvals=AppendOnlyLog([*state.approvals, approval]))
    return serialize(capture(counted))


def evidence() -> tuple[Any, ...]:
    """v4.3.0's three, and a run filed whole: its manifest and its provenance, made together.

    ``manifest_with_provenance`` records the registry the run held (ADR-0052). The provenance
    was made at a counted instant, so it is written at version 2 (ADR-0092).
    """

    from alphalab.common.instant import Instant
    from alphalab.lifecycle import manifest_with_provenance
    from tests.unit.lifecycle.evidence_harness import (
        BUILD,
        ENGINE,
        fingerprint,
        ingest,
        run_backtest,
    )

    dataset = ingest()
    filed = manifest_with_provenance(
        run_backtest(dataset), dataset, fingerprint(), ENGINE, build=BUILD, schedule=None,
        produced_at=Instant(nanoseconds=1_000_000_001),
    )  # fmt: skip
    return (*earlier.evidence(), filed.manifest, filed.provenance)


# --------------------------------------------------------------------------- #
# The checkpoint chains, as v4.3.0 froze them
# --------------------------------------------------------------------------- #

CHAIN_TAKEN = earlier.CHAIN_TAKEN
BOUND_TAKEN = earlier.BOUND_TAKEN
chain = earlier.chain
chain_objects = earlier.chain_objects
chain_continued = earlier.chain_continued
bound_chain = earlier.bound_chain
bound_continued = earlier.bound_continued
