"""The run runtime: one owner for a record-driven run, and the drivers around it.

Two tiers, and this module is the second of them.
:class:`~alphalab.runtime.execution_pipeline.ExecutionPipeline` owns the
*execution step* -- market, strategy, allocation, risk, OMS, execution,
portfolio, analytics -- and is unchanged by this module.
:class:`RunEngine` owns the *run*: how far it has read, what it declined to act
on, what each record produced, and the scope a stopped run continues in.

Why this exists
---------------
Until v2.14 the run layer was implemented twice.
``TradingSession.resume`` and ``BacktestEngine.resume`` were
character-identical::

    return use_id_source(id_source_for(state.pipeline.id_position))

Two owners of one determinism contract is a contract that can drift, and
ADR-0023 decision 1 had already recorded that this layer was the one a future
integrated-runtime release would reshape. ADR-0030 is that reshape.
:meth:`RunEngine.resume` is now the only definition in the repository that
derives an identifier source from a pipeline's stream position.

What a driver is
----------------
Anything that decides **which record comes next** and **what clock reading to
judge it by**, and that shapes a finished :class:`RunState` into its own result
type. A driver holds no execution state and no run state of its own:

======================================================  ==========================
:class:`~alphalab.runtime.session.TradingSession`       a ``MarketDataSource``
:class:`~alphalab.backtesting.engine.BacktestEngine`    a ``MarketDataset``
:class:`~alphalab.backtesting.replay.ReplayBacktest`    ``alphalab.replay``'s cursor
======================================================  ==========================

A streaming driver and a live driver are later additions to that table and
require no change here -- which is the whole point of putting the clock in a
parameter rather than in the state. See ADR-0030.

The clock
---------
Nothing on the execution path reads a wall clock; every timestamp comes from
``event.timestamp``, ``record.timestamp`` or ``report.timestamp``. The one clock
in a run is the ``now`` argument to :meth:`RunEngine.advance`, supplied per step
by the driver and never stored. It decides exactly one thing: whether a record
is too old to act on. A historical run passes nothing and each record is judged
against its own timestamp, under which no record is ever stale.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum, auto
from typing import Any

from alphalab.allocation.engine import AllocationEngine
from alphalab.alt_data.streaming import ObservationDelivery
from alphalab.analytics.report import PerformanceReport
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import in_accounting_context, unpinned
from alphalab.common.evolve import clonable, evolve, slot_init
from alphalab.common.ids import IdStreamPosition, id_source_for, require_seed, use_id_source
from alphalab.common.instant import Instant, rounded_beside_counted, unplaced
from alphalab.core.fill import Fill as CoreFill
from alphalab.execution.policy import FillPolicy, ImmediateFill
from alphalab.execution.queue import QueueBook
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.controls import DeliveredAuction, DeliveredControl
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.normalization import is_stale
from alphalab.market.record import MarketRecord
from alphalab.market.source import OrderingGuarantee
from alphalab.market.state import MarketState
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.corporate_actions import (
    Assignment,
    CashFlow,
    CashFlowKind,
    ContractSettlement,
    Exercise,
    ForwardDelivery,
    HoldingExchange,
    OptionExpiry,
    Split,
)
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates
from alphalab.portfolio.settlement import DeliveryConvention, PaymentChange
from alphalab.risk.surfaces import ObservedSurface
from alphalab.runtime._pipeline.common import _with_untold
from alphalab.runtime._pipeline.performance import _in_account_currency
from alphalab.runtime._pipeline.strategy_results import (
    _made,
    _made_in,
    _made_or_none,
    _with_what_it_paid,
)
from alphalab.runtime.assumptions import ExecutionAssumptions, execution_assumptions
from alphalab.runtime.exceptions import AlphaLabRuntimeError, RuntimeValidationError
from alphalab.runtime.execution_pipeline import (
    ContextFactory,
    ExecutionPipeline,
    ExecutionPipelineConfig,
    ExecutionPipelineResult,
    ExecutionPipelineState,
    ExecutionRouting,
    UnpricedAsset,
    _instant_assets,
    _packages_working,
    held_past_expiry,
    price_refusal,
    retained,
    wants_slices,
)
from alphalab.runtime.retention import trimmed
from alphalab.runtime.schedule_check import ScheduleBinding, ScheduleRecording
from alphalab.strategy.events import LifecycleTransitioned, ObservationReceived, TimerEvent
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState

__all__ = [
    "ExecutionMode",
    "RunConfig",
    "RunEngine",
    "RunState",
    "RunStep",
    "SkippedRecord",
]


class ExecutionMode(Enum):
    """Which of the four environments a run is in.

    Every driver declares one. Until v2.14 ``BACKTEST`` and ``REPLAY`` were set
    by nothing in the package -- only a session carried a mode, so the
    environment a run was in was stated in one driver and defaulted in the
    others. A captured run can now say what it was.
    """

    BACKTEST = auto()
    REPLAY = auto()
    PAPER = auto()
    LIVE = auto()

    @property
    def routing(self) -> ExecutionRouting:
        """Where an accepted order executes in this mode, unless the run works it in children.

        A historical run may instead route
        :attr:`~alphalab.runtime.execution_pipeline.ExecutionRouting.ALGORITHMIC`
        (v4.1.1), or ``NAMED`` (v4.5): see :attr:`works_children`.
        """

        return (
            ExecutionRouting.EXTERNAL if self is ExecutionMode.LIVE else ExecutionRouting.SIMULATED
        )

    @property
    def works_children(self) -> bool:
        """Whether a run in this mode may have an execution algorithm work its orders in children.

        A backtest and a replay (v4.1.1, ledger FUT-009). A live run's children
        are the venue's to fill, through
        :func:`~alphalab.runtime.broker_routing.route_child_order`, and a paper
        run's are its broker's.
        """

        return self in {ExecutionMode.BACKTEST, ExecutionMode.REPLAY}

    @property
    def is_realtime(self) -> bool:
        """Whether records arrive against a moving wall clock.

        The only thing this changes is whether staleness is a meaningful
        question. It does not change how anything executes.
        """

        return self in {ExecutionMode.PAPER, ExecutionMode.LIVE}


@dataclass(frozen=True, slots=True)
class SkippedRecord:
    """A record the run declined to act on, and why."""

    record: MarketRecord
    reason: str


@slot_init
@dataclass(frozen=True, slots=True)
class RunStep:
    """What one record produced when it went through the path.

    Every field is derived from the record and the
    :class:`~alphalab.runtime.execution_pipeline.ExecutionPipelineResult` it
    produced, and no decision reads one. It is observability, and it belongs to
    the run rather than to any one driver: this was ``BacktestStep`` until v2.14
    only because the backtest was the first driver to want a per-record log.
    """

    index: int
    event_id: str
    timestamp: float
    orders: tuple[OMSOrder, ...]
    reports: tuple[ExecutionReport, ...]
    fills: tuple[CoreFill, ...]
    equity: Decimal


@dataclass(frozen=True, slots=True)
class RunConfig:
    """Everything a run needs beyond the execution path's own configuration.

    The union of what ``SessionConfig`` and ``BacktestConfig`` carried, and not
    a merger of two things that looked alike: every field here is read by a
    run-level function :class:`RunEngine` owns. ``ordering`` and
    ``max_market_data_age_seconds`` are read by :meth:`RunEngine.advance`;
    ``years_elapsed``, ``risk_free_rate`` and ``compile_analytics`` by
    :meth:`RunEngine.finalize`. That only one of the two old drivers exposed
    each of them was an accident of which driver was written first -- a session
    that wants a performance report needs exactly the three ``finalize`` reads.

    Attributes:
        pipeline: Execution-path configuration threaded through every record.
            The same object as ``RunState.pipeline.config``, so the snapshot
            carries it once.
        mode: Which environment this run is in. Required: a run that cannot say
            which environment it is in cannot say what its captured state means.
        fill_policy: How a simulated venue answers each order. Ignored when
            ``mode`` routes externally, because then no fill is simulated.
        seed: Seed for the run's identifier stream. ``None`` leaves identifiers
            on ``uuid4``.
        start_timestamp: Instant the portfolio is funded, before any record.
        ordering: What this run will accept from its records. The default
            requires timestamps never to go backwards, and a record that
            regresses raises. Set it to ``UNORDERED`` to have such a record
            skipped and recorded instead. See ADR-0014.
        max_market_data_age_seconds: Oldest record the run will act on, measured
            against the clock passed to :meth:`RunEngine.advance`. ``None``
            disables the gate, which is correct for historical runs.
        years_elapsed: The span CAGR is compounded over, in years. ``None`` --
            the default as of v3.10 -- derives it from the equity curve's first
            and last instants. It defaulted to ``1.0``, so every run's CAGR and
            Calmar ratio were computed as if it had lasted exactly a year.
        risk_free_rate: Annual risk-free rate the Sharpe and Sortino ratios are
            in excess of. Recorded on the performance report.
        periods_per_year: How many return periods make a year, for
            annualization. ``None`` observes it from the curve (return periods
            divided by the years they span); the report records which.
        compile_analytics: Whether :meth:`RunEngine.finalize` compiles a
            performance report.
        halt_on_strategy_failure: Stop the run when a strategy fails: the
            record during which a strategy's hook raised, or it emitted an
            invalid intent, is processed and recorded, and then
            :meth:`RunEngine.advance` raises
            :class:`StrategyFailedError` carrying the
            run. ``False`` keeps running the strategies that did not fail, as
            every run before v3.10 did -- and either way the failure is on
            :attr:`RunState.strategy_failures` and the result (ledger EXE-006).
        schedule_recording: Where the binding of the schedule the run is given
            is recorded (v4.4, ledger FUT-047). ``ScheduleRecording.BESIDE``,
            the default, keeps it beside the record, as every run before v4.4;
            ``IN_RECORD`` writes it into the run's own record -- its snapshot,
            and so its ``result_id`` -- so every continuation is held to it.
    """

    pipeline: ExecutionPipelineConfig
    mode: ExecutionMode
    fill_policy: FillPolicy = field(default_factory=ImmediateFill)
    seed: int | None = None
    start_timestamp: float = 0.0
    ordering: OrderingGuarantee = OrderingGuarantee.CHRONOLOGICAL
    max_market_data_age_seconds: float | None = None
    years_elapsed: float | None = None
    risk_free_rate: float = 0.0
    compile_analytics: bool = True
    periods_per_year: float | None = None
    halt_on_strategy_failure: bool = False
    schedule_recording: ScheduleRecording = ScheduleRecording.BESIDE

    def __post_init__(self) -> None:
        if self.seed is not None:
            require_seed(self.seed, "RunConfig.seed")
        if not isinstance(self.schedule_recording, ScheduleRecording):
            raise RuntimeValidationError(
                "RunConfig.schedule_recording is a ScheduleRecording, got "
                f"{self.schedule_recording!r}."
            )
        # The mode decides routing; a config that disagreed with its own mode
        # would execute one way and describe itself another. A historical run
        # may work its orders in children instead (FUT-009); any other run asked
        # to is refused, not quietly routed some other way.
        planned = self.pipeline.routing
        if planned in (ExecutionRouting.ALGORITHMIC, ExecutionRouting.NAMED):
            if not self.mode.works_children:
                raise RuntimeValidationError(
                    f"A {self.mode.name} run cannot route {planned.name}: its children are its "
                    "venue's to fill. Route them with route_child_order."
                )
        elif self.pipeline.routing is not self.mode.routing:
            object.__setattr__(self, "pipeline", evolve(self.pipeline, routing=self.mode.routing))

    @property
    def execution_assumptions(self) -> ExecutionAssumptions:
        """How this run models execution, and which of its assumptions are optimistic."""

        return execution_assumptions(self.pipeline, self.fill_policy)


@dataclass(frozen=True, slots=True)
class StrategyResult:
    """What one strategy has made in the account it trades in (v4.5, ADR-0134).

    Attributes:
        strategy_id: The strategy.
        made: What it has made in all, in the account's currency: what it holds at the run's
            last price for it, and what it has been paid less what it has paid, its part of
            what its trades cost among it. ``None`` where some of it takes a rate nobody gave.
        by_instrument: What it has made of each instrument, by currency.
    """

    strategy_id: str
    made: Decimal | None
    by_instrument: Mapping[str, Mapping[str, Decimal]]


@dataclass(frozen=True, slots=True)
class StrategyFailure:
    """One strategy that failed during a run, and why.

    Attributes:
        strategy_id: The strategy that failed.
        timestamp: The market instant it failed at.
        error: What its hook raised, or why its intent was refused.
    """

    strategy_id: str
    timestamp: float
    error: str


@clonable
@dataclass(frozen=True)
class RunState:
    """Immutable snapshot of a run in progress.

    The run owns no accounting of its own: cash, positions, orders, fills and
    the identifier stream position all live on ``pipeline``, which is the
    :class:`~alphalab.runtime.execution_pipeline.ExecutionPipelineState` every
    environment threads. What this adds is the run's own bookkeeping -- how far
    it has read, what it declined to act on, what each record produced, and
    which stream it read.

    Five of these nine fields are what a *continuation* needs: ``pipeline``,
    ``processed``, ``current_timestamp``, ``last_record_timestamp`` and -- since
    v3.11 -- ``last_slice_at``. The rest is provenance and observability,
    carried because ADR-0023's Class 1 includes it rather than because a
    decision reads it.
    """

    config: RunConfig
    pipeline: ExecutionPipelineState
    processed: int = 0
    current_timestamp: float = 0.0
    #: Timestamp of the newest record actually processed, or ``None`` before the
    #: first one. Kept apart from ``current_timestamp``, which starts at the
    #: funding instant, so the ordering check only ever compares record to
    #: record.
    last_record_timestamp: float | None = None
    #: The stream this run read: a source's ``source_id``, a dataset's
    #: ``dataset_id``, or ``None`` when the run was driven record by record and
    #: named nothing. **One home for one fact.** Until v2.14 a session kept its
    #: ``source_id`` on the state and captured it, while a backtest's
    #: ``dataset_id`` was an argument to ``finalize`` that no snapshot carried --
    #: so a backtest that stopped and continued in another process lost the
    #: identity its evidence depends on. ``None`` is an honest absence and not a
    #: default identity; see ADR-0017 and ADR-0030.
    source_id: str | None = None
    steps: AppendOnlyLog[RunStep] = field(default_factory=AppendOnlyLog)
    skipped: AppendOnlyLog[SkippedRecord] = field(default_factory=AppendOnlyLog)
    #: The instant of the last slice this run closed, or ``None`` before the
    #: first (ledger EXE-004). A cursor, as ``last_record_timestamp`` is, and on
    #: the run rather than the pipeline for the same reason -- ADR-0030's
    #: performance budget, which the pipeline state spends eleven times a record.
    #: A slice is closed once: asked again for the same instant -- by a
    #: restarted live session, say -- the run does nothing, so no strategy
    #: decides twice on one instant. Set only when a strategy was there to
    #: receive the slice, which keeps a run without one exactly what it was.
    last_slice_at: float | None = None
    #: How many point-in-time records the run has delivered (ledger OFE-009).
    observations_delivered: int = 0
    #: ``(known_at, delivery_id)`` of the last record delivered, or ``None``: a
    #: cursor, so a delivery at or before it -- a restarted stream sending a
    #: record again -- is not delivered twice.
    last_observation: tuple[float, str] | None = None
    #: The binding of the schedule the run was given, when its configuration
    #: records it in the run's own record (v4.4, FUT-047,
    #: ``ScheduleRecording.IN_RECORD``); ``None`` otherwise, as every run before
    #: v4.4. Set by the driver that starts the run, never changed after.
    schedule_binding: ScheduleBinding | None = None

    @property
    def working_orders(self) -> tuple[OMSOrder, ...]:
        """Orders still open in the OMS.

        In a live run these are the orders awaiting routing, or already routed
        and awaiting fills -- see :mod:`alphalab.runtime.broker_routing`. In the
        order they were placed, read from the OMS's own set of working orders: a
        live session asks on every step, and until v4.4 the whole book was walked
        for them, every order the run had ever placed (V44-F34).
        """

        oms = self.pipeline.oms
        return tuple(oms.orders.find(order_id) for order_id in oms.active_orders)

    @property
    def strategy_failures(self) -> tuple[StrategyFailure, ...]:
        """Every strategy that failed during the run, in the order it failed.

        A strategy whose hook raises, or that emits an invalid intent, is moved
        to ``FAILED`` and dispatched nothing more; the run goes on with the
        others. Until v3.10 nothing on the run or its result said so, so a run
        whose only strategy crashed on its first record read as a successful
        run that chose not to trade (ledger EXE-006). Read from the strategy
        runtime's own lifecycle events, which the run snapshot carries.
        """

        return tuple(
            StrategyFailure(event.strategy_id, event.timestamp, event.reason)
            for event in self.pipeline.strategy.events
            if isinstance(event, LifecycleTransitioned) and event.new_state == "FAILED"
        )

    @property
    def unpriced_assets(self) -> tuple[UnpricedAsset, ...]:
        """Assets this run declined to trade for want of a price.

        Read from the pipeline rather than stored again, so a run and its
        execution state cannot disagree. Distinct from :attr:`skipped`, which is
        about *records* the run declined to process at all: an unpriced asset's
        records were processed normally, and it is the strategy's order for
        something the run never priced that was dropped.
        """

        return tuple(self.pipeline.unpriced_assets.values())


class StrategyFailedError(AlphaLabRuntimeError):
    """A strategy failed and the run was configured to stop when one does.

    Raised by :meth:`~alphalab.runtime.run.RunEngine.advance` after the record
    during which a strategy's hook raised or emitted an invalid intent, when
    ``RunConfig.halt_on_strategy_failure`` is set (ledger EXE-006).

    Attributes:
        state: The run as it stood after that record, failure recorded -- what
            a caller inspects, or captures, to see what the run did up to it.
        failures: The failures that record produced.
    """

    def __init__(
        self, message: str, state: RunState, failures: tuple[StrategyFailure, ...]
    ) -> None:
        super().__init__(message)
        self.state = state
        self.failures = failures


def _out_of_order(
    state: RunState, record: MarketRecord, previous: float
) -> tuple[RunState, ExecutionPipelineResult | None]:
    """Answer a record whose timestamp went backwards.

    The market engine writes ``latest_quotes[asset_id]`` unconditionally and the
    pipeline marks the portfolio to whatever it finds there, so acting on an
    older record rewrites valuation backwards and nothing downstream notices.
    Neither answer here is a reorder: the record is refused or it is dropped,
    and nothing is buffered or held back.
    """

    detail = (
        f"Record {record.event_id!r} is timestamped {record.timestamp}, which is "
        f"before the last record processed at {previous}."
    )
    if state.config.ordering is OrderingGuarantee.CHRONOLOGICAL:
        raise MarketValidationError(
            f"{detail} This run requires chronological records, so its source "
            "broke the guarantee it declared. Set RunConfig.ordering to "
            "UNORDERED to skip such records instead."
        )
    return evolve(state, skipped=state.skipped.append(SkippedRecord(record, detail))), None


def _nothing_to_close(state: RunState, before: float | None = None) -> bool:
    """Whether :meth:`RunEngine.close_slice` would return ``state`` as it is.

    Its first answers -- nothing published, the instant not yet complete, a
    slice already closed, no strategy wanting a slice and no order working --
    read timestamps and the run's subscriptions and compute nothing. A driver
    that asks before every record asks this first, and calls ``close_slice``,
    which enters the accounting context, only when it might close something
    (v4.3, WS-15, TD-137). ``False`` is not a promise that a slice closes.
    """

    pipeline = state.pipeline
    if pipeline.execution.wakes:
        return False
    events = pipeline.market.events
    if not len(events):
        return True
    at = events[-1].timestamp
    if before is not None and at >= before:
        return True
    if state.last_slice_at is not None and at <= state.last_slice_at:
        return True
    return (
        not wants_slices(pipeline.strategy)
        and not pipeline.oms.active_orders
        and not pipeline.risk.instant_open
    )


def _retained(state: RunState) -> RunState:
    """``state`` with its derived histories held to the configured retention (PRF-004)."""

    policy = state.config.pipeline.retention
    if policy.keeps_everything:
        return state
    pipeline = retained(state.pipeline)
    steps = trimmed(state.steps, policy.steps)
    skipped = trimmed(state.skipped, policy.steps)
    if pipeline is state.pipeline and steps is state.steps and skipped is state.skipped:
        return state
    return evolve(state, pipeline=pipeline, steps=steps, skipped=skipped)


class RunEngine:
    """The canonical owner of a record-driven run."""

    @staticmethod
    @in_accounting_context
    def initialize(config: RunConfig, strategy_state: StrategyRuntimeState) -> RunState:
        """Fund the portfolio and build the state a run starts from."""

        return RunState(
            config=config,
            pipeline=ExecutionPipeline.initialize(
                config.pipeline, strategy_state, config.start_timestamp
            ),
            current_timestamp=config.start_timestamp,
        )

    @staticmethod
    def publish_record(market: MarketState, record: MarketRecord) -> MarketState:
        """Publish one market record to the market engine.

        Delegates to
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.publish_record`,
        which every environment publishes through.
        """

        return ExecutionPipeline.publish_record(market, record)

    @staticmethod
    @in_accounting_context
    def advance(
        state: RunState,
        record: MarketRecord,
        context_factory: ContextFactory,
        now: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        queue: QueueBook | None = None,
    ) -> tuple[RunState, ExecutionPipelineResult | None]:
        """Move one record through the execution path, and record what it did.

        The canonical run step, and the one every driver takes. In order:

        1. the staleness gate, judged against ``now``;
        2. the ordering gate, judged against ``last_record_timestamp``: a record
           whose instant was rounded has no place after one that counts whole
           nanoseconds (v4.4, ADR-0092), as it has none beside it in a dataset;
        3. the price gate (since v3.11): a price the instrument's declared
           economics do not admit -- a non-positive one, unless they allow
           negative prices -- is recorded as skipped
           (:func:`~alphalab.runtime.execution_pipeline.price_refusal`);
        4. :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.process_record`;
        5. a :class:`RunStep` recording what the record produced;
        6. the run cursor;
        7. since v3.12, the configured retention
           (:class:`~alphalab.runtime.retention.RetentionPolicy`): each derived
           history grown past its bound is trimmed back to it -- after the
           record, never during it (ledger PRF-004).

        ``now`` is the run's clock. It defaults to the record's own timestamp,
        under which no record is ever stale -- the right answer for a historical
        run. A live or paper run passes its real clock.

        ``queue`` (v4.1.1, ledger FUT-011) is the run's queue book, for a
        simulated run whose resting limit orders a queue model governs; the
        book after the step is :attr:`ExecutionPipelineResult.queue
        <alphalab.runtime.execution_pipeline.ExecutionPipelineResult.queue>`,
        and a skipped record leaves it as it was. It is the driver's to carry,
        as an execution plan's book is, so a run without one records exactly
        what it did before.

        Returns the next state and the pipeline result, or ``None`` when the
        record was skipped -- because it was stale, or because its timestamp went
        backwards and the run tolerates that.

        Raises:
            MarketValidationError: If the record's timestamp regresses and
                ``config.ordering`` is ``CHRONOLOGICAL``. Acting on it would mark
                the portfolio at a price the market has already moved past, and
                the market engine's ``latest_*`` index would silently take the
                older quote as current. See ADR-0014. And, whatever
                ``config.ordering`` says, if it is a rounded float after a record
                that counts nanoseconds: whether it regresses cannot be told.
            RuntimeValidationError: If a queue book is given to a run that does
                not simulate its orders: a venue, or an execution plan's
                children, are filled elsewhere, and no queue governs them.
        """

        if queue is not None and state.config.pipeline.routing is not ExecutionRouting.SIMULATED:
            raise RuntimeValidationError(
                f"A queue model governs simulated resting orders; this run routes "
                f"{state.config.pipeline.routing.name}, so none would be governed by it."
            )
        if state.pipeline.execution.wakes:
            # For a driver that closes no slices: nothing is left to fire for one that does.
            state = RunEngine.wake_due(
                state, context_factory, record.timestamp, rates, including=False
            )
        clock = record.timestamp if now is None else now
        limit = state.config.max_market_data_age_seconds
        if limit is not None and is_stale(record.timestamp, clock, limit):
            skipped = SkippedRecord(
                record,
                f"Market data timestamped {record.timestamp} is older than the "
                f"{limit}s limit at {clock}.",
            )
            return _retained(evolve(state, skipped=state.skipped.append(skipped))), None

        previous = state.last_record_timestamp
        if (
            type(previous) is Instant
            and type(record.timestamp) is not Instant
            and rounded_beside_counted((previous, record.timestamp)) is not None
        ):
            raise MarketValidationError(unplaced(f"Record {record.event_id!r}", record.timestamp))
        if previous is not None and record.timestamp < previous:
            skipped_state, _ = _out_of_order(state, record, previous)
            return _retained(skipped_state), None

        refusal = price_refusal(state.pipeline, record.payload)
        if refusal is not None:
            # Recorded, not raised and not dropped: a price the instrument cannot
            # take is bad data, and a run says what it declined (ACC-007).
            return (
                _retained(
                    evolve(state, skipped=state.skipped.append(SkippedRecord(record, refusal)))
                ),
                None,
            )

        # The pipeline's step, in this transition's own context: nothing above
        # changed it, and nothing below computes in it -- the run step and the
        # retention (v4.3, WS-15, TD-137).
        result = unpinned(ExecutionPipeline.process_record)(
            state.pipeline, record, context_factory, state.config.fill_policy, rates, queue=queue
        )
        step = RunStep(
            state.processed,  # index
            record.event_id,
            record.timestamp,
            result.oms_orders,  # orders
            result.execution_reports,  # reports
            result.fills,
            result.state.portfolio_snapshots[-1].total_equity,  # equity
        )
        advanced = evolve(
            state,
            pipeline=result.state,
            processed=state.processed + 1,
            current_timestamp=record.timestamp,
            last_record_timestamp=record.timestamp,
            steps=state.steps.append(step),
        )
        if state.config.halt_on_strategy_failure and len(result.state.strategy.events) != len(
            state.pipeline.strategy.events
        ):
            before = len(state.strategy_failures)
            failures = advanced.strategy_failures[before:]
            if failures:
                named = ", ".join(f"{f.strategy_id} ({f.error})" for f in failures)
                raise StrategyFailedError(
                    f"The run stopped at record {state.processed} ({record.event_id}, "
                    f"t={record.timestamp}) because a strategy failed: {named}. "
                    "halt_on_strategy_failure is set; the error carries the run.",
                    state=advanced,
                    failures=failures,
                )
        return _retained(advanced), result

    @staticmethod
    def resume(state: RunState, *, branch: str | None = None) -> AbstractContextManager[None]:
        """The scope a restored run continues in.

        **The only definition in AlphaLab that derives an identifier source from
        a pipeline's stream position.** Until v2.14 there were two, one per
        driver, and they were character-identical -- see this module's docstring
        and ADR-0030.

        The counterpart of the ``id_scope`` a driver's ``run`` opens: ``run``
        starts a stream from a seed, a resumed run continues one, so the source
        is rebuilt from the position the restored pipeline carries rather than
        from the seed alone. That is what stops a continued run re-minting
        identifiers it has already used. An unseeded run resumes on ``uuid4``,
        exactly as it ran.

        Restoring state and continuing execution stay separate:
        :func:`alphalab.runtime.run_snapshot.restore` installs nothing, and this
        installs nothing but the source. Advance the records the run has not seen
        inside the block::

            with RunEngine.resume(restored):
                for record in remaining:
                    restored, _ = RunEngine.advance(restored, record, factory)

        The boundary is between :meth:`advance` calls. A run that processed N
        records resumes at record N+1; nothing is replayed.

        ``branch`` (v4.4, ADR-0094) is for a continuation that is not that one:
        the state is behind what the run went on to do -- a live session saved
        before its last order went to the venue -- or is being continued a second
        time, another way. Minting what the run would have minted would then give
        one identifier to two facts. Named, the continuation mints from a stream
        of its own (:meth:`IdStreamPosition.branched
        <alphalab.common.ids.IdStreamPosition.branched>`), as reproducible as the
        one it leaves, and every state after its first step records where it left
        and under what name. Give each such continuation a name no other has. An
        unseeded run needs none, and is resumed on ``uuid4`` either way.

        Raises:
            AlphaLabValidationError: If ``branch`` is given and is empty, or not
                text.
        """

        position = state.pipeline.id_position
        if branch is not None:
            position = position.branched(branch)
        return use_id_source(RunEngine.id_source_at(position))

    @staticmethod
    def id_source_at(position: IdStreamPosition) -> Callable[[], str] | None:
        """An identifier source whose stream has already reached ``position``.

        **The only function in AlphaLab that derives an identifier source from a
        stream position** (ADR-0030). :meth:`resume` continues a run's stream
        through it, and since v4.1 the replay driver continues its cursor's
        second stream through it as well (ledger FUT-001): two streams, one
        definition of what continuing one means.

        Returns ``None`` for an unseeded position, which
        :func:`~alphalab.common.ids.use_id_source` reads as ``uuid4`` -- the
        stream ran on ``uuid4`` and continues on it.
        """

        return id_source_for(position)

    @staticmethod
    @in_accounting_context
    def fire_timer(
        state: RunState,
        timer: TimerEvent,
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Deliver a timer the driver decided is due (ledger EXE-005).

        Strategies subscribed to ``timers`` receive it; what they ask for rests
        until each asset's next event. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.process_timer`.
        The run's clock moves to the timer's instant when that is later.
        """

        pipeline, _, _ = ExecutionPipeline.process_timer(
            state.pipeline, timer, context_factory, rates
        )
        return evolve(
            state,
            pipeline=pipeline,
            current_timestamp=max(state.current_timestamp, timer.timestamp),
        )

    @staticmethod
    @in_accounting_context
    def deliver_order_news(
        state: RunState,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Tell the strategies now what has become of their orders since the last step (ADR-0098).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.deliver_order_news`:
        the next step would tell it. The run's clock moves to ``now`` when that is later
        and there was something to tell.
        """

        if not state.pipeline.execution.untold:
            return state
        pipeline, _, _ = ExecutionPipeline.deliver_order_news(
            state.pipeline, context_factory, now, rates
        )
        return evolve(state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, now))

    @staticmethod
    @in_accounting_context
    def deliver_observation(
        state: RunState,
        delivery: ObservationDelivery[Any],
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
        *,
        now: float | None = None,
    ) -> RunState:
        """Deliver one record of a schedule at the instant it became knowable (ledger OFE-009).

        Strategies subscribed to ``observations`` that define ``on_observation``
        receive an :class:`~alphalab.strategy.events.ObservationReceived`; what
        they ask for rests until each asset's next event. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.process_observation`.

        A historical driver delivers each record at its knowledge instant, and
        merges the schedule with its market records so that none is late
        (:meth:`~alphalab.backtesting.engine.BacktestEngine.run`). A live driver
        passes ``now``, its clock: a record arriving after it became knowable
        is delivered when it arrived, never earlier. A delivery at or before the
        run's cursor is a repeat and changes nothing.

        Raises:
            RuntimeValidationError: If the delivery instant is before the last
                event the run processed.
        """

        key = delivery.order_key
        if state.last_observation is not None and key <= state.last_observation:
            return state
        at = delivery.known_at if now is None else max(now, delivery.known_at)
        event = ObservationReceived(
            # Derived, not drawn from the run's identifier stream: delivering
            # information must not move every identifier minted after it.
            f"OBSERVATION-{delivery.delivery_id}",
            at,
            delivery_id=delivery.delivery_id,
            subject=delivery.record.subject,
            record=delivery.record,
        )
        pipeline, _, _ = ExecutionPipeline.process_observation(
            state.pipeline, event, context_factory, rates
        )
        return evolve(
            state,
            pipeline=pipeline,
            current_timestamp=max(state.current_timestamp, at),
            observations_delivered=state.observations_delivered + 1,
            last_observation=key,
        )

    @staticmethod
    @in_accounting_context
    def close_slice(
        state: RunState,
        context_factory: ContextFactory,
        rates: FxRates = NO_RATES,
        *,
        before: float | None = None,
    ) -> RunState:
        """Close the instant of the last record the run published (ledger EXE-004).

        Strategies subscribed to ``slices`` that define ``on_slice`` see the
        instant complete -- every price, every asset it was about -- and what
        they ask for rests until each asset's next event; see
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.close_slice`.

        Only the driver knows an instant is complete, so the driver calls this.
        ``before`` is how it does so without looking ahead: called with the
        timestamp of the record about to be advanced, the slice is closed only
        when the last published instant is earlier -- the first record of the
        next instant completes the previous one. Called without it, the last
        instant is closed as it stands, which is right at the end of the data
        and is the caller's judgement anywhere else. A slice is closed once;
        asking again for the same instant does nothing.

        Then every timer a strategy asked for that is due before ``before``, or by the
        last instant when it is not given, is fired (:meth:`wake_due`).
        """

        closed = RunEngine._close_instant(state, context_factory, rates, before=before)
        if not closed.pipeline.execution.wakes:
            return closed
        events = closed.pipeline.market.events
        if before is not None:
            return RunEngine.wake_due(closed, context_factory, before, rates, including=False)
        if not len(events):
            return closed
        return RunEngine.wake_due(closed, context_factory, events[-1].timestamp, rates)

    @staticmethod
    @in_accounting_context
    def wake_due(
        state: RunState,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        *,
        including: bool = True,
    ) -> RunState:
        """Fire, in order, every timer a strategy asked for that is due by ``now`` (v4.5, ADR-0109).

        Each at its own instant, after the slice of any instant before it is closed; one its
        strategy asks for as it wakes is fired too, when it is due as well. ``including``
        says whether one due at ``now`` itself is. A driver need not ask: closing a slice and
        advancing a record do, with the instant of what comes next. This is for a host whose
        market is quiet (:meth:`~alphalab.runtime.live.LiveSession.wake_due`).

        The run's clock moves to each timer's instant when that is later.
        """

        current = state
        while waiting := current.pipeline.execution.wakes:
            at = waiting[0].at
            if at > now or (at == now and not including):
                break
            current = RunEngine._close_instant(current, context_factory, rates, before=at)
            pipeline, _, _ = ExecutionPipeline.process_wake(
                current.pipeline, context_factory, rates
            )
            current = evolve(
                current,
                pipeline=pipeline,
                current_timestamp=max(current.current_timestamp, at),
            )
        return current

    @staticmethod
    def _close_instant(
        state: RunState,
        context_factory: ContextFactory,
        rates: FxRates,
        *,
        before: float | None,
    ) -> RunState:
        """The slice of :meth:`close_slice`, and nothing that is due after it."""

        pipeline = state.pipeline
        events = pipeline.market.events
        if not len(events):
            return state
        at = events[-1].timestamp
        if before is not None and at >= before:
            return state
        if state.last_slice_at is not None and at <= state.last_slice_at:
            return state
        # A package works at a slice close whether or not a strategy wants the
        # slice (ADR-0062), and an account is judged there where its run says so
        # (ADR-0127); a run with none of them closes nothing. With no order
        # working at all, no package is: one test, which every run pays.
        if (
            not wants_slices(pipeline.strategy)
            and not pipeline.risk.instant_open
            and not (
                pipeline.oms.active_orders
                and _packages_working(pipeline, _instant_assets(events, at))
            )
        ):
            return state
        closed, _, _ = ExecutionPipeline.close_slice(
            pipeline, context_factory, rates, fill_policy=state.config.fill_policy
        )
        return evolve(state, pipeline=closed, last_slice_at=at)

    @staticmethod
    @in_accounting_context
    def apply_cash_flow(
        state: RunState,
        flow: CashFlow,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        pays_at: float | None = None,
        withheld: Decimal = Decimal("0"),
    ) -> RunState:
        """Book a dividend, interest, a fee or a funding payment at ``timestamp`` (ACC-006).

        ``timestamp`` defaults to the run's current instant, and ``pays_at`` to it. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_cash_flow`.
        The driver supplies cash flows as it supplies records: they are
        reference data, and which the run receives is its business.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.apply_cash_flow(
            state.pipeline, flow, clock, rates, pays_at=pays_at, withheld=withheld
        )
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def record_accrual(
        state: RunState, key: str, amount: Decimal, currency: str, timestamp: float
    ) -> RunState:
        """Record one day's accrued interest or fee (FUT-023).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.record_accrual`.
        """

        pipeline = ExecutionPipeline.record_accrual(
            state.pipeline, key, amount, currency, timestamp
        )
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, timestamp)
        )

    @staticmethod
    @in_accounting_context
    def post_accrual(
        state: RunState,
        key: str,
        kind: CashFlowKind,
        currency: str,
        asset_id: str,
        reference: str,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Post a period's accrual once (FUT-023).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.post_accrual`.
        """

        pipeline = ExecutionPipeline.post_accrual(
            state.pipeline, key, kind, currency, asset_id, reference, timestamp, rates
        )
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, timestamp)
        )

    @staticmethod
    @in_accounting_context
    def apply_split(
        state: RunState,
        split: Split,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Apply a split, reverse split or stock dividend at ``timestamp`` (ACC-006).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_split`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.apply_split(state.pipeline, split, clock, rates)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def apply_exchange(
        state: RunState,
        exchange: HoldingExchange,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        payment_at: float | None = None,
        part: Mapping[str, Decimal] | None = None,
        delivers_at: Mapping[str, float] | None = None,
        delivery: DeliveryConvention | None = None,
    ) -> RunState:
        """Exchange a holding by its declared terms at ``timestamp`` (FUT-021).

        ``timestamp`` defaults to the run's current instant; ``payment_at`` is
        when its cash is paid, if later (FUT-025); ``part`` is each strategy's
        units of it exchanged, when not the whole (FUT-030); ``delivers_at`` the
        legs delivered later, under ``delivery`` (FUT-037). See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_exchange`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.apply_exchange(
            state.pipeline, exchange, clock, rates, payment_at=payment_at, part=part,
            delivers_at=delivers_at, delivery=delivery,
        )  # fmt: skip
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def deliver_surface(state: RunState, observed: ObservedSurface) -> RunState:
        """Receive a volatility surface as data at its knowledge instant (FUT-039, phase 5).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.deliver_surface`.
        """

        pipeline = ExecutionPipeline.deliver_surface(state.pipeline, observed)
        return evolve(
            state,
            pipeline=pipeline,
            current_timestamp=max(state.current_timestamp, observed.known_at),
        )

    @staticmethod
    @in_accounting_context
    def deliver_auction(state: RunState, delivered: DeliveredAuction) -> RunState:
        """Receive a venue's auction publication as data at its knowledge instant (FUT-043).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.deliver_auction`.
        """

        pipeline = ExecutionPipeline.deliver_auction(state.pipeline, delivered)
        return evolve(
            state,
            pipeline=pipeline,
            current_timestamp=max(state.current_timestamp, delivered.known_at),
        )

    @staticmethod
    @in_accounting_context
    def deliver_control(state: RunState, delivered: DeliveredControl) -> RunState:
        """Receive a venue's halt, band or reference as data at its knowledge instant (FUT-044).

        See :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.deliver_control`.
        """

        pipeline = ExecutionPipeline.deliver_control(state.pipeline, delivered)
        return evolve(
            state,
            pipeline=pipeline,
            current_timestamp=max(state.current_timestamp, delivered.known_at),
        )

    @staticmethod
    @in_accounting_context
    def record_terms(
        state: RunState, asset_id: str, action: str, version: int, timestamp: float | None = None
    ) -> RunState:
        """Record a corrected version of an action's terms at its announcement (FUT-038, phase 5).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.record_terms`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.record_terms(state.pipeline, asset_id, action, version, clock)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def record_holders(
        state: RunState, asset_id: str, action: str, timestamp: float | None = None
    ) -> RunState:
        """Record who holds ``asset_id`` at an action's record instant (FUT-030, phase 4).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.record_holders`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.record_holders(state.pipeline, asset_id, action, clock)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def amend_delivery(
        state: RunState,
        holding: str,
        effective_at: float,
        asset_id: str,
        change: PaymentChange,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        delivers_at: float | None = None,
        units: Decimal | None = None,
        reference: str = "",
    ) -> RunState:
        """Book a later word on units an exchange delivers after its instant (FUT-037, phase 5).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.amend_delivery`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.amend_delivery(
            state.pipeline, holding, effective_at, asset_id, change, clock, rates,
            delivers_at=delivers_at, units=units, reference=reference,
        )  # fmt: skip
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def amend_payment(
        state: RunState,
        holding: str,
        effective_at: float,
        currency: str,
        change: PaymentChange,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        per_unit: Decimal | None = None,
        replacement_currency: str | None = None,
        payment_at: float | None = None,
        reference: str = "",
    ) -> RunState:
        """Book an issuer's later word on a corporate action's payment (FUT-034, phase 4).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.amend_payment`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.amend_payment(
            state.pipeline, holding, effective_at, currency, change, clock, rates,
            per_unit=per_unit, replacement_currency=replacement_currency,
            payment_at=payment_at, reference=reference,
        )  # fmt: skip
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def fund(
        state: RunState,
        amount: Decimal,
        currency: str,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Deposit cash in a currency this run settles, at ``timestamp`` (v4.1.1).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.fund`: the
        way a run that settles a second currency gets cash in it, which no fill
        conjures for itself.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.fund(state.pipeline, amount, currency, clock, rates)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def settle_contract(
        state: RunState,
        settlement: ContractSettlement | ForwardDelivery,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Close every position in an expired contract at its final settlement (FUT-012).

        A :class:`~alphalab.portfolio.corporate_actions.ForwardDelivery` settles
        a forward by its declared terms (v4.3.0, ADR-0066).
        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.settle_contract`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.settle_contract(state.pipeline, settlement, clock, rates)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def exercise(
        state: RunState,
        exercise: Exercise,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        part: Mapping[str, Decimal] | None = None,
    ) -> RunState:
        """Exercise contracts of a long option, by its declared terms (FUT-013).

        ``timestamp`` defaults to the run's current instant, and ``part`` says whose contracts
        they were (v4.5). See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.exercise`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.exercise(state.pipeline, exercise, clock, rates, part=part)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def assign(
        state: RunState,
        assignment: Assignment,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Assign contracts of a short option, by its declared terms (FUT-013).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.assign`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.assign(state.pipeline, assignment, clock, rates)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def expire_option(
        state: RunState,
        expiry: OptionExpiry,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
    ) -> RunState:
        """Resolve every position in an option at its expiry, by its declared terms (FUT-013).

        ``timestamp`` defaults to the run's current instant. See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.expire_option`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.expire_option(state.pipeline, expiry, clock, rates)
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def fix_ndf(
        state: RunState,
        asset_id: str,
        fixing: FxRate,
        timestamp: float | None = None,
        rates: FxRates = NO_RATES,
        *,
        needed: bool = True,
    ) -> RunState:
        """Fix every open NDF in ``asset_id`` that fixes on ``fixing``'s day (v4.3.0, ADR-0067).

        ``timestamp`` defaults to the run's current instant, and a rate that no deal fixes on
        is refused unless it is not ``needed`` (v4.5). See
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.fix_ndf`.
        """

        clock = state.current_timestamp if timestamp is None else timestamp
        pipeline = ExecutionPipeline.fix_ndf(
            state.pipeline, asset_id, fixing, clock, rates, needed=needed
        )
        return evolve(
            state, pipeline=pipeline, current_timestamp=max(state.current_timestamp, clock)
        )

    @staticmethod
    @in_accounting_context
    def stop(
        state: RunState,
        context_factory: ContextFactory,
        now: float | None = None,
        rates: FxRates = NO_RATES,
        strategy_ids: Iterable[str] | None = None,
    ) -> RunState:
        """Stop the run's strategies: ``on_shutdown``, then ``on_stop``, then ``STOPPED``.

        The one place a run delivers the two hooks (ledger EXE-005), and a
        deliberate act rather than a side effect of :meth:`finalize`: a backtest
        that finalizes one segment of its data may be continued with the next,
        and a stopped strategy is dispatched nothing more. ``now`` is the instant
        the strategies are stopped, defaulting to the run's current timestamp.
        Shutdown orders rest until their asset's next event -- see
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.stop_strategies`.
        """

        clock = state.current_timestamp if now is None else now
        pipeline, _, _ = ExecutionPipeline.stop_strategies(
            state.pipeline, context_factory, clock, rates, strategy_ids
        )
        return evolve(state, pipeline=pipeline)

    @staticmethod
    @in_accounting_context
    def finalize(state: RunState) -> RunState:
        """Compile analytics, if the run is configured to, and return the run.

        Separate from any driver's result type: a driver turns a finished
        :class:`RunState` into whatever it reports, and this is the last thing
        the runtime itself does to one.

        Raises:
            RuntimeValidationError: If the book still holds a contract past its
                declared last trading instant (v4.1.1, FUT-012): a run is not
                finished with a position no contract could still have.
        """

        # The latest instant the run was handed: a record skipped after expiry
        # is a record of time passing even though it moved nothing else.
        latest = state.current_timestamp
        if len(state.skipped):
            latest = max(latest, state.skipped[-1].record.timestamp)
        expired = held_past_expiry(state.pipeline, latest)
        if expired:
            raise RuntimeValidationError(
                f"The run ends holding {len(expired)} contract(s) past their last trading "
                f"instant ({', '.join(expired)}) with no settlement: a position the contract "
                "could not have had would be reported as held and marked at its last price. "
                "Close it before expiry, or apply its ContractSettlement (FUT-012) -- or, for an "
                "option whose terms are declared, its OptionExpiry (FUT-013), and for a forward "
                "its ForwardDelivery (ADR-0066)."
            )
        if state.pipeline.execution.untold:
            # No step follows to tell it, and no strategy is left to hear it.
            state = evolve(state, pipeline=_with_untold(state.pipeline, ()))
        if not state.config.compile_analytics:
            return state

        return evolve(
            state,
            pipeline=ExecutionPipeline.compile_analytics(
                state.pipeline,
                state.current_timestamp,
                state.config.years_elapsed,
                state.config.risk_free_rate,
                state.config.periods_per_year,
            ),
        )

    @staticmethod
    @in_accounting_context
    def report(state: RunState, rates: FxRates | None = None) -> PerformanceReport | None:
        """A finished run's performance report: what its trades made, in the account's currency.

        ``None`` when analytics did not run. The equity curve is in the account's
        currency already, so the returns, the ratios and the drawdowns are the record's.
        The attribution, the average win and loss, the expectancy, the profit factor and
        the turnover add up what the fills made and traded, and until v4.4 they added the
        run's trade records as they stood (V44-F71, V44-F72). Here:

        * **Each currency is added on its own**, and with ``rates`` its sum is converted at
          them, as of the run's last instant. Without, a figure is stated where everything
          in it is in the account's currency already.
        * **A contract is worth its multiplier** in the turnover.
        * **A trade made what it was bought and sold at.** A future or a perpetual is paid
          at every mark, so its closing fill's own P&L is only what was left since the last;
          each of its trades is taken here as one in a contract paid for in full is, at
          average cost. What one still open has been paid is in the attribution, divided
          among the strategies holding it, and is no closed trade. An NDF's trade is closed
          by its fixing and made what that pays.

        A figure that cannot be stated is absent: ``None`` in
        :class:`~alphalab.analytics.summary.TradeMetrics`, and no entry in
        :class:`~alphalab.analytics.attribution.AttributionMetrics`. That is one a rate
        nobody gave would take, and what a contract's trades made where the run no longer
        holds the fills that say: one that keeps a bounded history
        (:class:`~alphalab.runtime.retention.RetentionPolicy`), or whose contract was split.
        How many trades won and how long they were held need no rate.

        It is a report of trades. A dividend, a coupon, a funding payment, interest, a fee
        and what a merger paid are no trade's: the valuation's ``realized_pnl`` has them.

        The report in ``state.pipeline.analytics`` is part of what a result is named
        after, so it is as it was compiled, those sums included. Read it here.

        Raises:
            MissingRateError: If ``rates`` lacks one that a figure takes.
            FutureDatedRateError: If one was not yet true at the run's last instant.
            StaleRateError: If one is older than ``rates`` allows.
        """

        return _in_account_currency(state.pipeline, rates)

    @staticmethod
    @in_accounting_context
    def strategy_results(
        state: RunState, rates: FxRates | None = None
    ) -> tuple[StrategyResult, ...] | None:
        """What each of a run's strategies has made, in the order of their ids (v4.5, ADR-0134).

        ``None`` for a run whose budget does not keep it
        (:attr:`~alphalab.allocation.budget.CapitalBudget.keep_results`). Together they are what
        the account has made of what it traded. Interest on its cash, and what its balances in
        other currencies have gained, are the account's.

        The attribution of :meth:`report` is another figure: what the account realized, divided
        among the strategies whose orders realized it. Where two strategies trade one
        instrument, that is not what each has made.

        Raises:
            MissingRateError: If ``rates`` are given and lack one that is needed.
            FutureDatedRateError: If one was not yet true at the run's last instant.
            StaleRateError: If one is older than ``rates`` allows.
        """

        pipeline = state.pipeline
        if not pipeline.allocation.budget.keep_results:
            return None
        currency, at = pipeline.config.currency, state.current_timestamp
        results = []
        for strategy_id in sorted(pipeline.strategy.strategies):
            made = (
                _made_or_none(pipeline, NO_RATES, at, strategy_id, currency)
                if rates is None
                else _made_in(pipeline, strategy_id, currency, rates, at)
            )
            by_instrument = _made(pipeline, strategy_id) or {}
            results.append(StrategyResult(strategy_id, made, by_instrument))
        return tuple(results)

    @staticmethod
    @in_accounting_context
    def pay_between(state: RunState, asset_id: str, currency: str, per_unit: Decimal) -> RunState:
        """What strategies pay one another on an instrument the account holds none of (ADR-0134).

        A dividend on a hundred shares one strategy is long and another short of reaches no
        account: the one owes it the other. Nothing where the account holds some, whose own
        payment is divided as it is booked, or for a run that keeps no results.
        """

        pipeline = state.pipeline
        position = pipeline.portfolio.positions.get(asset_id)
        if position is not None and position.quantity != 0:
            return state
        shares = AllocationEngine.shares_of(pipeline.allocation, asset_id)
        paid = _with_what_it_paid(pipeline.allocation, asset_id, currency, per_unit, shares)
        if paid is pipeline.allocation:
            return state
        return evolve(state, pipeline=evolve(pipeline, allocation=paid))
