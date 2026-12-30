"""AlphaLab Backtesting: one deterministic path from dataset to analytics.

This package does not add another engine. It composes the ones AlphaLab already
has -- market, strategy, allocation, risk, OMS, execution, portfolio, analytics
-- through :class:`~alphalab.runtime.execution_pipeline.ExecutionPipeline`, so a
backtest runs the production execution path rather than a parallel model of it.

Two drivers, one loop:

* :class:`~alphalab.backtesting.engine.BacktestEngine` walks a
  :class:`~alphalab.backtesting.dataset.MarketDataset` directly.
* :class:`~alphalab.backtesting.replay.ReplayBacktest` walks the same dataset
  through :mod:`alphalab.replay`'s cursor.

Both hand every record to :meth:`~alphalab.runtime.run.RunEngine.advance`, so
they share order, fill and accounting semantics by construction. Both stop and
continue durably: a backtest through the run snapshot, and since v4.1 a replay
through :class:`~alphalab.backtesting.replay.PausedReplay` and
:mod:`alphalab.backtesting.replay_snapshot` (ledger FUT-001).

Since v4.3 a third entry drives the backtest's own step loop:
:func:`~alphalab.backtesting.capture.run_captured` returns the result
:meth:`~alphalab.backtesting.engine.BacktestEngine.run` returns, beside the
run's return series and an identity of its history that no retention moves
(ADR-0055). And :class:`~alphalab.backtesting.episodes.EpisodeEnvironment`
drives episodes over a dataset's windows for an agent that decides at each
slice (ADR-0069), and :func:`~alphalab.backtesting.stress.stressed` applies a
declared stress scenario to a backtest's dataset and schedule (ADR-0078). Their
names are exported and imported on first use: the episode driver reads the
reinforcement-learning package and the stresses the scenario package, which a
backtest's own path never needs and every trial worker would otherwise import
at its start.

As of v2.14 neither owns run state. A run is a
:class:`~alphalab.runtime.run.RunState` configured by a
:class:`~alphalab.runtime.run.RunConfig`, and these are drivers over it --
``BacktestConfig``, ``BacktestState`` and ``BacktestStep`` are gone, and
``BacktestStep`` is :class:`~alphalab.runtime.run.RunStep`. See ADR-0030.
"""

from typing import TYPE_CHECKING, Any, Final

from alphalab.backtesting.algorithmic import (
    AlgorithmAssignment,
    AlgorithmBook,
    ChildFill,
    ExecutionPlan,
    ExecutionPlanError,
    FinishedParent,
    VenueCheck,
)
from alphalab.backtesting.capture import (
    CAPTURE_CONVERSION_SCHEME,
    CAPTURE_CONVERTED_EXTRACTOR_SCHEME,
    CAPTURE_CONVERTED_STATE_SCHEME,
    CAPTURE_EXTRACTOR_SCHEME,
    CAPTURE_SERIES_SCHEME,
    CAPTURE_STATE_SCHEME,
    CAPTURE_TRACE_SCHEME,
    EVERY_INSTANT,
    CalendarSessions,
    Captured,
    CapturedReplay,
    CaptureError,
    CaptureRecord,
    CaptureSpec,
    CashFlows,
    Costs,
    EveryInstant,
    FixedInterval,
    Insolvency,
    InsolventCaptureError,
    ReturnExtractor,
    SeriesConversion,
    TraceCounts,
    canonical_captured_series_key,
    canonical_conversion_key,
    canonical_extractor_key,
    resume_captured_replay,
    run_captured,
    run_captured_replay,
)
from alphalab.backtesting.contract_payments import (
    CreditEvent,
    PublishedPrice,
    PublishedRange,
    ReferenceDividend,
    barrier_touched,
    credit_default_payments,
    credit_index_payments,
    securities_loan_payments,
    structured_note_payments,
    total_return_payments,
)
from alphalab.backtesting.dataset import (
    MarketDataset,
    MarketInput,
    MarketRecord,
    validate_dataset,
)
from alphalab.backtesting.dated_tables import (
    DATED_TABLE_SCHEME,
    BorrowColumns,
    DatedColumns,
    DatedInputs,
    DatedReading,
    DistributionColumns,
    FixingColumns,
    FundingRateColumns,
    FxRateColumns,
    SplitColumns,
    read_dated,
)
from alphalab.backtesting.engine import (
    BacktestEngine,
    advance,
    finalize,
    id_scope,
    id_source,
    initialize,
    publish,
)
from alphalab.backtesting.exceptions import (
    BacktestError,
    DatasetValidationError,
    EpisodeError,
    UnsupportedRecordError,
)
from alphalab.backtesting.provenance import (
    RUN_PROVENANCE_SCHEMA,
    RUN_PROVENANCE_SCHEME,
    ProvenanceError,
    RunProvenance,
    payload_provenance,
    provenance_from_primitives,
    run_provenance,
    verify_provenance,
)
from alphalab.backtesting.queueing import QueueModelError
from alphalab.backtesting.rates_payments import (
    PaymentTime,
    PublishedFixing,
    PublishedPrint,
    RatesPayments,
    rates_payments,
)
from alphalab.backtesting.replay import (
    PausedReplay,
    ReplayBacktest,
    ReplayProgress,
    session_for,
)
from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    RUN_SCHEDULE_DIGEST_SCHEME,
    DailyAccrual,
    DailyBorrowFee,
    DailyInterest,
    DeliveredExchange,
    DeliveryAmendment,
    EarlierElections,
    ElectiveExchange,
    ElectiveTerms,
    Funding,
    PaidExchange,
    PaymentAmendment,
    RateChange,
    RunSchedule,
    ScheduleCursor,
    ScheduledAssignment,
    ScheduledBorrowFee,
    ScheduledCashFlow,
    ScheduledDelivery,
    ScheduledDistribution,
    ScheduledExchange,
    ScheduledExercise,
    ScheduledExpiry,
    ScheduledFixing,
    ScheduledFundingRate,
    ScheduledInterest,
    ScheduledSettlement,
    ScheduledSplit,
    ScheduleValidationError,
)
from alphalab.backtesting.state import (
    AlgorithmicQueuedResult,
    AlgorithmicResult,
    BacktestResult,
    QueuedResult,
    ReplayResult,
)
from alphalab.backtesting.views import (
    commission_paid,
    equity_values,
    executed_fills,
    final_cash,
    final_equity,
    performance_report,
    realized_pnl,
    steps_with_fills,
    submitted_orders,
    unrealized_pnl,
)
from alphalab.execution.policy import (
    BookWalkFill,
    FillDecision,
    FillPolicy,
    ImmediateFill,
    LiquidityCappedFill,
    LiquidityContext,
    RestRemainder,
    SharedLiquidityCap,
    StaticFill,
    StrictLiquidityCappedFill,
)
from alphalab.execution.queue import PriceTimeQueue, QueueBook, QueueModel
from alphalab.runtime.execution_pipeline import UnpricedAsset, UnpricedReason
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState, RunStep

if TYPE_CHECKING:
    from alphalab.backtesting.episodes import ENVIRONMENT_SCHEME, EpisodeEnvironment, EpisodeSpec
    from alphalab.backtesting.stress import StressError, stressed

#: Exported, and imported on first use, by the module they live in (see the
#: module docstring). Each import is written out, so no name becomes code.
_EPISODES: Final = frozenset({"ENVIRONMENT_SCHEME", "EpisodeEnvironment", "EpisodeSpec"})
_STRESS: Final = frozenset({"StressError", "stressed"})


def __getattr__(name: str) -> Any:
    if name in _EPISODES:
        from alphalab.backtesting import episodes

        return getattr(episodes, name)
    if name in _STRESS:
        from alphalab.backtesting import stress

        return getattr(stress, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "CAPTURE_CONVERSION_SCHEME",
    "CAPTURE_CONVERTED_EXTRACTOR_SCHEME",
    "CAPTURE_CONVERTED_STATE_SCHEME",
    "CAPTURE_EXTRACTOR_SCHEME",
    "CAPTURE_SERIES_SCHEME",
    "CAPTURE_STATE_SCHEME",
    "CAPTURE_TRACE_SCHEME",
    "DATED_TABLE_SCHEME",
    "EMPTY_SCHEDULE",
    "ENVIRONMENT_SCHEME",
    "EVERY_INSTANT",
    "RUN_PROVENANCE_SCHEMA",
    "RUN_PROVENANCE_SCHEME",
    "RUN_SCHEDULE_DIGEST_SCHEME",
    "AlgorithmAssignment",
    "AlgorithmBook",
    "AlgorithmicQueuedResult",
    "AlgorithmicResult",
    "BacktestEngine",
    "BacktestError",
    "BacktestResult",
    "BookWalkFill",
    "BorrowColumns",
    "CalendarSessions",
    "CaptureError",
    "CaptureRecord",
    "CaptureSpec",
    "Captured",
    "CapturedReplay",
    "CashFlows",
    "ChildFill",
    "Costs",
    "CreditEvent",
    "DailyAccrual",
    "DailyBorrowFee",
    "DailyInterest",
    "DatasetValidationError",
    "DatedColumns",
    "DatedInputs",
    "DatedReading",
    "DeliveredExchange",
    "DeliveryAmendment",
    "DistributionColumns",
    "EarlierElections",
    "ElectiveExchange",
    "ElectiveTerms",
    "EpisodeEnvironment",
    "EpisodeError",
    "EpisodeSpec",
    "EveryInstant",
    "ExecutionMode",
    "ExecutionPlan",
    "ExecutionPlanError",
    "FillDecision",
    "FillPolicy",
    "FinishedParent",
    "FixedInterval",
    "FixingColumns",
    "Funding",
    "FundingRateColumns",
    "FxRateColumns",
    "ImmediateFill",
    "Insolvency",
    "InsolventCaptureError",
    "LiquidityCappedFill",
    "LiquidityContext",
    "MarketDataset",
    "MarketInput",
    "MarketRecord",
    "PaidExchange",
    "PausedReplay",
    "PaymentAmendment",
    "PaymentTime",
    "PriceTimeQueue",
    "ProvenanceError",
    "PublishedFixing",
    "PublishedPrice",
    "PublishedPrint",
    "PublishedRange",
    "QueueBook",
    "QueueModel",
    "QueueModelError",
    "QueuedResult",
    "RateChange",
    "RatesPayments",
    "ReferenceDividend",
    "ReplayBacktest",
    "ReplayProgress",
    "ReplayResult",
    "RestRemainder",
    "ReturnExtractor",
    "RunConfig",
    "RunProvenance",
    "RunSchedule",
    "RunState",
    "RunStep",
    "ScheduleCursor",
    "ScheduleValidationError",
    "ScheduledAssignment",
    "ScheduledBorrowFee",
    "ScheduledCashFlow",
    "ScheduledDelivery",
    "ScheduledDistribution",
    "ScheduledExchange",
    "ScheduledExercise",
    "ScheduledExpiry",
    "ScheduledFixing",
    "ScheduledFundingRate",
    "ScheduledInterest",
    "ScheduledSettlement",
    "ScheduledSplit",
    "SeriesConversion",
    "SharedLiquidityCap",
    "SplitColumns",
    "StaticFill",
    "StressError",
    "StrictLiquidityCappedFill",
    "TraceCounts",
    "UnpricedAsset",
    "UnpricedReason",
    "UnsupportedRecordError",
    "VenueCheck",
    "advance",
    "barrier_touched",
    "canonical_captured_series_key",
    "canonical_conversion_key",
    "canonical_extractor_key",
    "commission_paid",
    "credit_default_payments",
    "credit_index_payments",
    "equity_values",
    "executed_fills",
    "final_cash",
    "final_equity",
    "finalize",
    "id_scope",
    "id_source",
    "initialize",
    "payload_provenance",
    "performance_report",
    "provenance_from_primitives",
    "publish",
    "rates_payments",
    "read_dated",
    "realized_pnl",
    "resume_captured_replay",
    "run_captured",
    "run_captured_replay",
    "run_provenance",
    "securities_loan_payments",
    "session_for",
    "steps_with_fills",
    "stressed",
    "structured_note_payments",
    "submitted_orders",
    "total_return_payments",
    "unrealized_pnl",
    "validate_dataset",
    "verify_provenance",
]
