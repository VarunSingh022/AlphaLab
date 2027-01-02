"""AlphaLab Runtime: two tiers, one owner each.

:class:`~alphalab.runtime.execution_pipeline.ExecutionPipeline` owns the
**execution step** -- market, strategy, allocation, risk, OMS, execution,
portfolio, analytics -- and is the stable core ADR-0030 freezes.
:class:`~alphalab.runtime.run.RunEngine` owns the **run**: how far it has read,
what it declined to act on, what each record produced, and the scope a stopped
run continues in.

Around them sit drivers, which own the input and the clock and nothing else:
:class:`~alphalab.runtime.session.TradingSession` over a
:class:`~alphalab.market.source.MarketDataSource`,
:class:`~alphalab.backtesting.engine.BacktestEngine` over a
:class:`~alphalab.backtesting.dataset.MarketDataset`,
:class:`~alphalab.backtesting.replay.ReplayBacktest` over :mod:`alphalab.replay`'s
cursor, and :class:`~alphalab.runtime.live.LiveSession` over a venue. That is
what makes backtest, replay, paper and live one loop rather than four; and
:mod:`alphalab.runtime.broker_routing` is the boundary an order crosses to reach
a real venue and its fills cross to come back -- since v3.9 with a capability
gate, and for an execution algorithm's child orders as well as whole ones.

Removed in v2.17
----------------
Ten modules here -- ``engine``, ``dispatcher``, ``supervisor``, ``events``,
``validation``, ``state``, ``views``, ``metrics``, ``runtime`` and ``lifecycle``
-- implemented a pure lifecycle state machine with heartbeats and dispatch
telemetry. They were deprecated in v2.14 with a v3.0 removal date; ADR-0034
brings that removal forward, and they are **gone**.

They had zero production importers when they were deprecated and zero when they
were removed. The decisive reason was never that they were unused, though: their
names collided with the canonical ones, and the canonical ones lost.
``from alphalab.runtime import create_runtime`` returned the dead function while
the one every harness calls is :func:`alphalab.strategy.runtime.create_runtime`;
``RuntimeState`` here was a heartbeat record while the ``RuntimeState`` the
pipeline threads is :class:`alphalab.strategy.state.RuntimeState`. A release that
freezes runtime ownership cannot ship :class:`~alphalab.runtime.run.RunEngine`
beside a ``RuntimeEngine`` that means something else, and v2.17 is that release.

**Nothing is aliased.** There is no compatibility shim and no PEP 562 hook here
any more. ``EventDispatcher``, ``RuntimeEngine``, ``RuntimeSupervisor``,
``RuntimeStatus``, ``create_runtime`` and the rest are simply absent from this
package; the canonical names beside them are unchanged.
"""

from alphalab.runtime.assumptions import (
    ExecutionAssumptions,
    conservative_execution,
    execution_assumptions,
)
from alphalab.runtime.broker_routing import (
    ChildOrderBindings,
    ChildRoutingResult,
    RoutingConfig,
    RoutingDecision,
    RoutingRefusal,
    RoutingResult,
    apply_broker_execution,
    child_broker_order_id,
    execution_report_from_broker,
    route_child_order,
    route_order,
    venue_order_type,
)
from alphalab.runtime.calendars import VenueCalendars, session_close, settles_at
from alphalab.runtime.charges import FillCharges, charges_paid
from alphalab.runtime.checkpoint import (
    CHECKPOINT_SCHEMA,
    CheckpointMark,
    chain_schedule_verification,
    checkpoint,
    checkpoint_schedule,
    read_checkpoints,
    restore_checkpoints,
)
from alphalab.runtime.exceptions import (
    AlphaLabRuntimeError,
    HistoryNotRetainedError,
    RuntimeValidationError,
)
from alphalab.runtime.execution_pipeline import (
    BorrowClaim,
    ExecutionPipeline,
    ExecutionPipelineConfig,
    ExecutionPipelineResult,
    ExecutionPipelineState,
    ExecutionRouting,
    JudgedAt,
    MarginHolding,
    MarginPosition,
    OnFailure,
    PackagesAtVenue,
    SettlementRefusal,
    UnpricedAsset,
    UnpricedReason,
    borrow_claims,
    margin_position,
    wants_slices,
)
from alphalab.runtime.inputs import InputCursor, InputsReached, TimedInputs
from alphalab.runtime.live import (
    HeardEvent,
    LiveRunState,
    LiveSession,
    LiveStep,
    RoutedOrder,
    SettledExecution,
    live_health,
)
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import (
    ExecutionMode,
    RunConfig,
    RunEngine,
    RunState,
    RunStep,
    SkippedRecord,
    StrategyFailedError,
    StrategyFailure,
    StrategyResult,
)
from alphalab.runtime.schedule_check import (
    ScheduleBinding,
    ScheduleRecording,
    ScheduleVerification,
)
from alphalab.runtime.session import TradingSession

__all__ = [
    "CHECKPOINT_SCHEMA",
    "AlphaLabRuntimeError",
    "BorrowClaim",
    "CheckpointMark",
    "ChildOrderBindings",
    "ChildRoutingResult",
    "ExecutionAssumptions",
    "ExecutionMode",
    "ExecutionPipeline",
    "ExecutionPipelineConfig",
    "ExecutionPipelineResult",
    "ExecutionPipelineState",
    "ExecutionRouting",
    "FillCharges",
    "HeardEvent",
    "HistoryNotRetainedError",
    "InputCursor",
    "InputsReached",
    "JudgedAt",
    "LiveRunState",
    "LiveSession",
    "LiveStep",
    "MarginHolding",
    "MarginPosition",
    "OnFailure",
    "PackagesAtVenue",
    "RetentionPolicy",
    "RoutedOrder",
    "RoutingConfig",
    "RoutingDecision",
    "RoutingRefusal",
    "RoutingResult",
    "RunConfig",
    "RunEngine",
    "RunState",
    "RunStep",
    "RuntimeValidationError",
    "ScheduleBinding",
    "ScheduleRecording",
    "ScheduleVerification",
    "SettledExecution",
    "SettlementRefusal",
    "SkippedRecord",
    "StrategyFailedError",
    "StrategyFailure",
    "StrategyResult",
    "TimedInputs",
    "TradingSession",
    "UnpricedAsset",
    "UnpricedReason",
    "VenueCalendars",
    "apply_broker_execution",
    "borrow_claims",
    "chain_schedule_verification",
    "charges_paid",
    "checkpoint",
    "checkpoint_schedule",
    "child_broker_order_id",
    "conservative_execution",
    "execution_assumptions",
    "execution_report_from_broker",
    "live_health",
    "margin_position",
    "read_checkpoints",
    "restore_checkpoints",
    "route_child_order",
    "route_order",
    "session_close",
    "settles_at",
    "venue_order_type",
    "wants_slices",
]
