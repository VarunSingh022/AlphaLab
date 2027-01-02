"""Complete, restorable snapshots of the composite execution-path state.

Projects :class:`~alphalab.runtime.execution_pipeline.ExecutionPipelineState`
into a versioned, JSON-serializable form and back again.

The composite state
-------------------
``ExecutionPipelineState`` is the state every environment threads: a backtest, a
replay, a paper run and a live session all advance the same value through the
same step. Three of the states it composes already had snapshots of their own --
:mod:`alphalab.portfolio.snapshot`, :mod:`alphalab.oms.snapshot` and, since v2.9,
:mod:`alphalab.allocation.snapshot` -- and this envelope reuses each of them
rather than decoding their contents a second time. Market, risk, execution,
analytics and the strategy runtime have no standalone consumer, so they are
carried inline and versioned by this envelope; giving each a public module and a
constant of its own would create five future churn points for nobody (ADR-0023).

What the projection changes, and why
------------------------------------
Only what JSON cannot carry, or what is not data at all:

* **Live objects are referenced, not reconstructed.** ``sizing_model``,
  ``simulator``, the optional ``instruments`` registry and every
  ``StrategyProtocol`` instance are recorded as a *type name* and required back
  from the caller. :func:`restore` raises when one is missing and raises when a
  supplied object is of the wrong type; it never substitutes ``None``. This is
  ADR-0014's rule, and the shape of :func:`alphalab.lifecycle.snapshot.restore`'s
  ``models`` argument, applied to the execution path.
* **Heterogeneous event logs are tagged.** Market, strategy, risk, execution and
  analytics events each carry an explicit ``event_type``, without which a decoder
  cannot know which class a payload describes.
* ``strategy[*].subscriptions`` is a ``frozenset``, which the encoder has no
  representation for, so it projects as a sorted tuple and restores as a
  frozenset. Sorting is what keeps the payload deterministic.
* ``market_prices``, ``unpriced_assets`` and the order book project as plain
  mappings and arrays; :func:`restore` rebuilds the persistent forms. ADR-0014
  settled that a restored value compares equal without reproducing lineage.

The identifier position is **data**, taken from ``state.id_position`` and never
from the ambient source. A capture is therefore a pure function of the state it
is given, which is the whole reason Step 5 put the cursor on the state. Restoring
it puts the position back on the state and does nothing else: installing a source
and continuing execution is a separate concern with a separate owner
(:func:`~alphalab.common.ids.id_source_for`), and this module never calls it.

Nothing here mints an identifier, runs a strategy, processes an event, executes
an order or contacts a venue.

Construction-time validation is replayed
----------------------------------------
``_require_one_account_currency`` is called by
:meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.initialize` and by
nothing else. A restore that skipped it could rebuild a state that ``initialize``
would have refused, and ADR-0019's guarantee would hold for started runs but not
for restored ones -- an invariant that stops being checked on the second path
into the same state is exactly what makes a round trip untrustworthy. This module
calls the *same* function rather than reimplementing the rule, and calls it
before the state is built, as ``initialize`` does.

Schema version
--------------
Every payload carries ``schema_version``; a missing or unreadable version is
refused. There is no legacy path: pipeline snapshots are new in v2.9, so there is
nothing to be compatible with. Nested payloads keep their own versions and their
own decoders, so an OMS payload inside this envelope is validated by
``OMS_SNAPSHOT_SCHEMA`` and a portfolio payload by ``PORTFOLIO_SNAPSHOT_SCHEMA``.

Round trip
----------
::

    payload = serialize(capture(state))
    restored = restore(from_primitives(deserialize(payload)), objects)
    assert restored == state
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from decimal import Decimal
from typing import Any, Final

from alphalab.allocation.alternatives import _ONE_OF
from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.allocation.snapshot import AllocationSnapshot, _tags
from alphalab.allocation.snapshot import _decoded as allocation_decoded
from alphalab.allocation.snapshot import capture as capture_allocation
from alphalab.allocation.snapshot import restore as restore_allocation
from alphalab.analytics.attribution import AttributionMetrics, TradeRecord
from alphalab.analytics.drawdown import DrawdownMetrics
from alphalab.analytics.engine import PortfolioSnapshot as EquityPoint
from alphalab.analytics.events import AnalyticsEvent, ReportGenerated
from alphalab.analytics.exposure import ExposureMetrics
from alphalab.analytics.report import PerformanceReport, Periodicity, ReturnSummary, RiskSummary
from alphalab.analytics.state import AnalyticsState
from alphalab.analytics.summary import TradeMetrics
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.common.exceptions import AlphaLabError
from alphalab.common.ids import IdStreamBranch, IdStreamPosition
from alphalab.common.instant import holds_whole_nanoseconds, read_instant, restated, stated_instant
from alphalab.common.iso import read_time
from alphalab.common.persistent_map import PersistentMap
from alphalab.common.serialization import to_serializable
from alphalab.conventions.contract_value import SuppliedContractValue
from alphalab.core.contribution import StrategyContribution
from alphalab.core.enums import Side
from alphalab.core.exceptions import DomainValidationError
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.ids import AssetId, FillId, TradeId
from alphalab.core.ids import OrderId as CoreOrderId
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.data.feed import TradeAggressor
from alphalab.execution.auction import AuctionReopening
from alphalab.execution.events import (
    ExecutionCompleted,
    ExecutionEvent,
    ExecutionExpired,
    ExecutionPartiallyFilled,
    ExecutionRejected,
    ExecutionSubmitted,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.feedback import OrderNews, VenueAsk, Wake
from alphalab.execution.fill import FillStatus
from alphalab.execution.policy import FillTiming, LatencyPricing, LevelFill, RestRemainder
from alphalab.execution.report import ExecutionReport
from alphalab.execution.state import ExecutionState, TakenOfEvent, WalkedBook
from alphalab.execution.venue_models import VenueExecution
from alphalab.instrument.controls import (
    DeliveredAuction,
    DeliveredControl,
    delivered_controls_from_primitives,
    delivered_controls_to_primitives,
    delivered_from_primitives,
    delivered_to_primitives,
    states_v45_delivery,
)
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
    RestingOrder,
)
from alphalab.market.events import (
    BarClosed,
    BookUpdated,
    DepthReceived,
    MarketEvent,
    QuoteReceived,
    SnapshotCreated,
    TickReceived,
    TradeReceived,
)
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.snapshot import OrderBookSnapshot
from alphalab.market.state import MarketState
from alphalab.market.tick import Tick
from alphalab.oms.ids import OrderId
from alphalab.oms.order import _ALGORITHM
from alphalab.oms.snapshot import OMSSnapshot
from alphalab.oms.snapshot import _decoded as oms_decoded
from alphalab.oms.snapshot import capture as capture_oms
from alphalab.oms.snapshot import restore as restore_oms
from alphalab.persistence.decode import (
    MARKET_TERMS_PAYLOAD,
    as_bool,
    as_decimal,
    as_decimal_mapping,
    as_float,
    as_instant,
    as_int,
    as_mapping,
    as_named_enum,
    as_optional_decimal,
    as_optional_str,
    as_order_terms,
    as_sequence,
    as_str,
    as_value_enum,
    require,
)
from alphalab.persistence.exceptions import SerializationError, StateDecodeError
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.persistence.upgrade import (
    SchemaHistory,
    SchemaStep,
    SchemaUpgradeWarning,
    require_written_version,
)
from alphalab.portfolio.account import Account
from alphalab.portfolio.position import Position
from alphalab.portfolio.snapshot import (
    PortfolioSnapshot,
    account_from,
    declared_units_of_v3_book,
)
from alphalab.portfolio.snapshot import _decoded as portfolio_decoded
from alphalab.portfolio.snapshot import capture as capture_portfolio
from alphalab.portfolio.snapshot import restore as restore_portfolio
from alphalab.risk.decision import RiskDecision
from alphalab.risk.events import (
    BuyIn,
    BuyingPowerUpdated,
    DrawdownTriggered,
    ExposureUpdated,
    FxMarginCall,
    MarginCall,
    MarginUpdated,
    RiskApproved,
    RiskCheckStarted,
    RiskEvent,
    RiskRejected,
)
from alphalab.risk.exceptions import RiskError
from alphalab.risk.exposure import ExposureStatus
from alphalab.risk.limits import (
    ClassificationLimit,
    CurrencyLimit,
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    InstrumentLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.risk.margin import MarginStatus
from alphalab.risk.models import RiskSeverity, RiskViolation
from alphalab.risk.state import RiskState
from alphalab.risk.surfaces import (
    ObservedSurface,
    observed_from_primitives,
    observed_to_primitives,
)
from alphalab.runtime._pipeline.alternatives import (
    _ASKED_FOR,
    _ONE_OF_BY,
    _SET_FILLED,
    _TAKEN_THERE,
)
from alphalab.runtime._pipeline.common import (
    _DUE,
    _PACKAGE_MOST,
    _VENUE_ASKED,
    COUNT_ANNOTATIONS,
    DUE_ANNOTATIONS,
    INSTANT_ANNOTATIONS,
)
from alphalab.runtime._pipeline.fx_margin import _require_marginable
from alphalab.runtime._pipeline.shared import _stated_taken
from alphalab.runtime.assumptions import describe
from alphalab.runtime.calendars import VenueCalendars, venue_calendars_from_primitives
from alphalab.runtime.execution_pipeline import (
    ExecutionPipelineConfig,
    ExecutionPipelineState,
    ExecutionRouting,
    JudgedAt,
    OnFailure,
    PackagesAtVenue,
    UnpricedAsset,
    UnpricedReason,
    _grouped_book,
    _require_classifiable,
    _require_instruments_limited,
    _require_one_account_currency,
    _require_run_by_its_members,
)
from alphalab.runtime.registry_check import verify_registry
from alphalab.runtime.retention import RetentionPolicy
from alphalab.strategy.configuration import (
    StrategyConfigurationError,
    TypedConfiguration,
    declared_configuration,
    decode_configuration,
    require_configuration,
)
from alphalab.strategy.events import (
    AmendRefused,
    CancelRefused,
    CapitalRefused,
    ConversionRefused,
    ElectionMade,
    ExerciseRefused,
    FillEvent,
    HoldersRecorded,
    LifecycleTransitioned,
    OrderEvent,
    PackageRefused,
    PublishRefused,
    SliceClosed,
    StrategyRuntimeEvent,
    TermsAnnounced,
    TimerEvent,
    UnitsElected,
)
from alphalab.strategy.exceptions import StrategyValidationError
from alphalab.strategy.protocol import StrategyProtocol, StrategyStateProtocol
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from alphalab.strategy.state import StrategyState, StrategyStatus
from alphalab.strategy.subscription import SUBSCRIBE_ALL

__all__ = [
    "NOT_ASKED",
    "PIPELINE_SCHEMA_HISTORY",
    "PIPELINE_SNAPSHOT_SCHEMA",
    "READABLE_PIPELINE_SCHEMAS",
    "RETAINED_LOGS",
    "AnalyticsEventRecord",
    "ExecutionEventRecord",
    "MarketEventRecord",
    "PipelineSnapshot",
    "RiskEventRecord",
    "RuntimeObjects",
    "StrategyEventRecord",
    "StrategyRecord",
    "StrategyStateRecord",
    "capture",
    "from_primitives",
    "restore",
]

#: Schema version this module writes. See ADR-0023, and ADR-0025 decision 8 for
#: the move to 2.
#:
#: A module-local literal rather than ``DEFAULT_SCHEMA_VERSION``, for the reason
#: v2.6 gave for the portfolio and v2.8 for the lifecycle: that constant also
#: versions ``BaseEvent``, so bumping it would version every
#: event in the system as a side effect of one subsystem's change.
#:
#: Version 2 adds one field to each strategy record: what that strategy said
#: when it was asked for its state. Nothing else about the envelope changed, and
#: the run envelope nesting this payload did not move with it -- it nests this
#: payload and this decoder validates its own version, which is the churn
#: confinement ADR-0023 decision 1 separated the envelopes to buy.
#:
#: v2.14 spent that confinement exactly as intended, and this constant stayed at
#: 2. ``SESSION_SNAPSHOT_SCHEMA`` and ``BACKTEST_SNAPSHOT_SCHEMA`` were retired
#: with the two run states they versioned, replaced by the single
#: :data:`~alphalab.runtime.run_snapshot.RUN_SNAPSHOT_SCHEMA`: the run layer
#: moved and this core did not. See ADR-0030.
#:
#: Version 3 carries two configuration fields settlement-level multi-currency
#: added: ``ExecutionPipelineConfig.also_settles`` and ``CapitalBudget.currency``
#: (ADR-0035). Both are on the *configuration*, which is why the envelope moved
#: and no state record did.
#:
#: Version 4 (v3.10) records the minor units the account books money at
#: (``config.account.currency_units``, see :mod:`alphalab.common.currency_units`).
#:
#: Version 5 (v3.11) writes a bar's interval as its code (``"30m"``) rather than
#: as a member of the closed enumeration it replaced (``"TimeFrame.M1"``), and
#: allows a bar's ``vwap`` and ``trade_count`` to be ``null`` -- not reported
#: (ledger DAT-005). Each strategy record says whether the strategy is owed its
#: ``on_start`` (``started``, ledger EXE-005), and its subscriptions are the
#: routing rather than a note (ledger EXE-007).
#:
#: Version 6 (v3.12) carries the trading calendar declared for each listing
#: venue (``config.calendars``, ledger EXE-010): a calendar is data, so it is
#: recorded rather than supplied back. It also records whether the budget
#: enforces per-strategy ceilings (``config.budget.enforce_strategy_budgets``,
#: ledger OFE-003) and each classification-bucket limit
#: (``risk_limits.classification``, ledger OFE-001) -- and the run's retention
#: policy (``config.retention``) with, for each log it trimmed, how many entries
#: were dropped before those recorded (``dropped``, ledger PRF-004), and each
#: trade print's aggressor side, when its source reported one (``aggressor`` on
#: every tick, ledger FEA-004).
#:
#: Version 7 (v3.13) writes each strategy's status under the enum's v3.13 name,
#: ``StrategyStatus.RUNNING`` where version 6 wrote ``LifecycleState.RUNNING``
#: (ledger API-001): a plain enum member is persisted with its class name, so
#: the name is part of the format (ledger PER-004).
#:
#: Version 8 (v4.0) records each live object's parameters beside its type --
#: ``sizing_model_description`` and ``simulator_description``, written by
#: :func:`~alphalab.runtime.assumptions.describe` -- so that :func:`restore`
#: refuses a sizing model or simulator configured differently from the one the
#: run was captured with, where version 7 accepted any object of the right class
#: (ledger PER-008). Every earlier version is read through
#: :data:`PIPELINE_SCHEMA_HISTORY`.
#:
#: Version 9 (v4.3, ADR-0060) records the execution options M8 adds -- today a
#: run's ``NEXT_OPEN`` fill timing, a resting remainder and ``POST_LATENCY_EVENT``
#: latency pricing -- and is written **only when a run declares one**: a run
#: declaring none writes version 8, byte for byte, as the checkpoint writes its
#: version 2 when it is given no schedule binding. A payload declares the version
#: its own configuration implies, and is refused otherwise, so one state has one
#: payload.
#:
#: Version 10 (v4.4) records how the account values its forwards before they
#: settle (ADR-0084) and the margin agreements it deals them under (ADR-0085), on
#: the same terms: written only by a run whose account states either, so a release
#: that knows no version 10 refuses the payload rather than valuing them, or
#: dealing them, as if nothing were stated. It also records what a run whose fill
#: policy walks the book knows of each displayed one (ADR-0086), and only such a
#: run writes it for that; and it may state an instant as a count of whole
#: nanoseconds (ADR-0092), and is written by a run that holds one of its own.
#: What the allocation, the orders and the portfolio hold, their own payloads
#: declare. And it records the settings of a strategy configured with a
#: :class:`~alphalab.strategy.configuration.TypedConfiguration` with their types,
#: under ``typed_config`` in place of ``config`` (ADR-0093), and the branches a run's
#: identifier stream was taken up on, when it was continued on one (ADR-0094). And it
#: names the strategy that divides the budget's capital, when one does (ADR-0096). And
#: its execution holds what became of orders and the strategies have still to be told
#: (``untold``), and what they asked of orders at a venue and is still to be sent
#: (``unsent``), when there is any (ADR-0098). And it is what a run writes while an order
#: works as an alternative to others, whose metadata names the set (ADR-0099).
#:
#: Version 11 (v4.5) says what the run has taken of what each instrument last showed, under a
#: fill policy that caps the run's share of it (V45-F10), and is written only where the
#: run's own reports would say otherwise: a fill stamped later than the event it met, or two
#: events at one instant. A release that knows no version 11 would let the next order take the
#: share again. And it is what a run writes whose risk limits bound an instrument on its own, or
#: that was told during it of a band that locks or of a short sale's price test (ADR-0105), or
#: whose venue's week changes (ADR-0107), or while a timer a strategy asked for is still to come
#: (ADR-0109), or a refusal is still to be told whose limits it names (V45-F53).
PIPELINE_SNAPSHOT_SCHEMA: Final = 11

#: The version of a run that needs something version 10 records and nothing version 11 does.
_NEEDS_V44: Final = 10

#: The version a run declaring one of M8's execution options writes that needs
#: nothing version 10 records (ADR-0060).
_EXECUTION_DECLARED: Final = 9

#: The version a run declaring neither writes.
_UNDECLARED: Final = 8

_SUBSYSTEM: Final = "pipeline"

#: Every pipeline log a :class:`~alphalab.runtime.retention.RetentionPolicy` may
#: trim, by the dotted path from the pipeline state that reaches it -- the names
#: the snapshot's ``dropped`` counts travel under -- with how to read it and how
#: to put it back. Spelled out rather than walked by name: this module turns no
#: string into an attribute (v3.12, ledger PRF-004).
_RETAINED: Final[
    tuple[
        tuple[
            str,
            Callable[[ExecutionPipelineState], AppendOnlyLog[Any]],
            Callable[[ExecutionPipelineState, AppendOnlyLog[Any]], ExecutionPipelineState],
        ],
        ...,
    ]
] = (
    (
        "market.history",
        lambda s: s.market.history,
        lambda s, log: evolve(s, market=evolve(s.market, history=log)),
    ),
    (
        "market.events",
        lambda s: s.market.events,
        lambda s, log: evolve(s, market=evolve(s.market, events=log)),
    ),
    (
        "allocation.history",
        lambda s: s.allocation.history,
        lambda s, log: evolve(s, allocation=evolve(s.allocation, history=log)),
    ),
    (
        "allocation.events",
        lambda s: s.allocation.events,
        lambda s, log: evolve(s, allocation=evolve(s.allocation, events=log)),
    ),
    (
        "risk.history",
        lambda s: s.risk.history,
        lambda s, log: evolve(s, risk=evolve(s.risk, history=log)),
    ),
    (
        "risk.events",
        lambda s: s.risk.events,
        lambda s, log: evolve(s, risk=evolve(s.risk, events=log)),
    ),
    (
        "oms.history",
        lambda s: s.oms.history,
        lambda s, log: evolve(s, oms=evolve(s.oms, history=log)),
    ),
    ("oms.events", lambda s: s.oms.events, lambda s, log: evolve(s, oms=evolve(s.oms, events=log))),
    (
        "execution.history",
        lambda s: s.execution.history,
        lambda s, log: evolve(s, execution=evolve(s.execution, history=log)),
    ),
    (
        "execution.events",
        lambda s: s.execution.events,
        lambda s, log: evolve(s, execution=evolve(s.execution, events=log)),
    ),
    (
        "portfolio.events",
        lambda s: s.portfolio.events,
        lambda s, log: evolve(s, portfolio=evolve(s.portfolio, events=log)),
    ),
    (
        "portfolio.ledger.transactions",
        lambda s: s.portfolio.ledger.transactions,
        lambda s, log: evolve(
            s, portfolio=evolve(s.portfolio, ledger=evolve(s.portfolio.ledger, transactions=log))
        ),
    ),
    ("fills", lambda s: s.fills, lambda s, log: evolve(s, fills=log)),
    ("trades", lambda s: s.trades, lambda s, log: evolve(s, trades=log)),
    ("trade_records", lambda s: s.trade_records, lambda s, log: evolve(s, trade_records=log)),
    (
        "portfolio_snapshots",
        lambda s: s.portfolio_snapshots,
        lambda s, log: evolve(s, portfolio_snapshots=log),
    ),
)

#: The names of the pipeline's retained logs, in a fixed order.
RETAINED_LOGS: Final = tuple(path for path, _, _ in _RETAINED)

#: What a count of the refusals let go of from the strategies' log goes by, whose other events
#: are read again (v4.5, V45-F98): beside those logs, and no log of its own.
_REFUSALS: Final = "strategy.refusals"


def _dropped_counts(state: ExecutionPipelineState) -> dict[str, int]:
    """Each retained log's non-zero dropped count, by its name."""

    counts = {path: count for path, read, _ in _RETAINED if (count := read(state).dropped)}
    refusals = state.strategy.refusals_dropped
    return {**counts, _REFUSALS: refusals} if refusals else counts


def _with_dropped(
    state: ExecutionPipelineState, dropped: Mapping[str, int]
) -> ExecutionPipelineState:
    """``state`` with each named log saying how many entries it dropped before its first."""

    for path, read, write in _RETAINED:
        count = dropped.get(path, 0)
        if count:
            state = write(state, AppendOnlyLog.restored(read(state), count))
    refusals = dropped.get(_REFUSALS, 0)
    if refusals:
        state = evolve(state, strategy=replace(state.strategy, refusals_dropped=refusals))
    return state


def _v2_to_v3(payload: dict[str, Any]) -> dict[str, Any]:
    """Add what settlement-level multi-currency recorded, as a v2 payload meant it.

    A v2.16 pipeline settled exactly one currency by construction, so its
    ``also_settles`` is the empty set -- what the payload says, not a value
    invented for it -- and its budget's currency is ``""``, which is how v2.17
    spells "determined, not stated". See ADR-0035 and ADR-0025 decision 9.
    """

    config = dict(payload["config"])
    config.setdefault("also_settles", [])
    config["budget"] = {"currency": "", **config["budget"]}
    return {**payload, "config": config}


def _v3_report(report: dict[str, Any]) -> dict[str, Any]:
    """Restate one version-3 performance report in version 4's shape.

    Nothing is recomputed: the figures are the ones the v3.9 writer reported.
    What changes is that the report now *says* how they were computed. v3.9
    annualized every run with 252 periods without asking, so the basis is
    recorded as :attr:`~alphalab.analytics.report.Periodicity.ASSUMED` at 252.
    The span its CAGR used and the risk-free rate its ratios used were the run's
    and were not written into the report, so they are ``None`` -- not recorded
    -- as are the trade counts v3.9 did not keep. A profit factor v3.9 wrote as
    an infinity is ``None``, which is how v3.10 records "undefined".
    """

    returns = dict(report["returns"])
    returns["period_returns"] = returns.pop("daily_returns")
    returns.update(periods_per_year=252.0, periodicity="ASSUMED", years_elapsed=None)
    risk = {**report["risk"], "risk_free_rate": None}
    trades = {**report["trades"], "fills": None, "closed_trades": None}
    for key, value in trades.items():
        if isinstance(value, float) and not math.isfinite(value):
            trades[key] = None
    return {**report, "returns": returns, "risk": risk, "trades": trades}


def _v3_to_v4(payload: dict[str, Any]) -> dict[str, Any]:
    """Record the account's minor units, and restate the analytics basis.

    The configuration's account is the portfolio's account; both must declare
    the same units, so they are computed from the nested version-3 portfolio
    payload by the portfolio's own rule (which also refuses a book holding
    fractional amounts of a currency ISO 4217 gives no decimals). Compiled
    performance reports are restated by :func:`_v3_report`.
    """

    portfolio = payload["portfolio"]
    declared = (
        declared_units_of_v3_book(portfolio)
        if portfolio.get("schema_version") == 3
        else dict(portfolio["account"].get("currency_units", {}))
    )
    config = dict(payload["config"])
    config["account"] = {**config["account"], "currency_units": declared}
    # Every simulated order before v3.10 filled at the event that decided it.
    config["fill_timing"] = FillTiming.SAME_EVENT.value
    analytics = dict(payload["analytics"])
    analytics["reports"] = [_v3_report(report) for report in analytics["reports"]]
    config["risk_limits"] = _v3_risk_limits(config["risk_limits"], "config.risk_limits")
    risk = dict(payload["risk"])
    risk["active_limits"] = _v3_risk_limits(risk["active_limits"], "risk.active_limits")
    risk["history"] = [{**decision, "breaches": []} for decision in risk["history"]]
    # v3.9 maintained no trading day, so none had begun.
    risk.update(trading_day=None, day_start_nav=None)
    return {**payload, "config": config, "analytics": analytics, "risk": risk}


def _v3_risk_limits(limits: dict[str, Any], where: str) -> dict[str, Any]:
    """Carry a version-3 limit set into version 4, which declares a daily loss's day.

    A v3.9 ``DailyLossLimit`` recorded an amount and no trading day, and the
    v3.9 gate never enforced it -- nothing maintained the loss it read (ledger
    KD-002). The faithful reading of what that limit *did* is no limit, so the
    upgraded configuration has none, and the resumed run behaves as the v3.9 run
    did. The amount is not carried, because v3.10 cannot state it without a day,
    and no day is invented: :class:`SchemaUpgradeWarning` says so, naming it.
    """

    upgraded = dict(limits)
    daily = upgraded.get("daily_loss")
    if daily is not None:
        warnings.warn(
            SchemaUpgradeWarning(
                f"{where}.daily_loss of {daily.get('max_daily_loss')} was not carried into "
                "schema version 4: v3.9 recorded no trading day for it and never enforced it, "
                "so the upgraded run has no daily loss limit, as the v3.9 run had none in "
                "effect. Restate it as DailyLossLimit(amount, zone=...) to enforce it."
            ),
            stacklevel=2,
        )
    upgraded["daily_loss"] = None
    return upgraded


#: The interval code of each member of the enumeration ``TimeFrame`` was until
#: v3.11, as the version-4 encoder wrote them.
_V4_TIMEFRAME_CODES: Final = {
    "TimeFrame.M1": "1m",
    "TimeFrame.M5": "5m",
    "TimeFrame.M15": "15m",
    "TimeFrame.H1": "1h",
    "TimeFrame.H4": "4h",
    "TimeFrame.D1": "1d",
    "TimeFrame.W1": "1w",
    "TimeFrame.MN1": "1M",
}


def _v4_intervals(value: Any) -> Any:
    """Rewrite every bar's ``TimeFrame.<member>`` as the member's interval code.

    Bars sit in the market record's latest bars and inside its history and event
    logs; every mapping holding a ``timeframe`` in the version-4 spelling is one,
    and nothing else in a version-4 payload is spelled that way. A bar's
    ``vwap`` and ``trade_count`` are carried as written: a version-4 zero may
    have meant "not reported", but it may equally have been a reported zero,
    and the payload does not say which -- so it is not guessed.
    """

    if isinstance(value, dict):
        rewritten = {key: _v4_intervals(item) for key, item in value.items()}
        code = rewritten.get("timeframe")
        if isinstance(code, str) and code in _V4_TIMEFRAME_CODES:
            rewritten["timeframe"] = _V4_TIMEFRAME_CODES[code]
        return rewritten
    if isinstance(value, list):
        return [_v4_intervals(item) for item in value]
    return value


def _v4_strategy(record: dict[str, Any], where: str) -> dict[str, Any]:
    """Carry one version-4 strategy record into version 5.

    Two facts, each read as what the version-4 run *did*:

    * **It owes no** ``on_start``. v3.10 never delivered the hook, and a
      continued run delivering it mid-run would call setup on a strategy that
      has been trading; ``started`` is ``True``.
    * **It received every event.** v3.10 recorded subscriptions and routed on
      none of them, so the faithful reading of a declaration it never enforced is
      ``"*"`` -- the precedent the version-4 upgrade set for a daily loss limit
      v3.9 never enforced. A declaration other than ``"*"`` is not carried, and
      :class:`SchemaUpgradeWarning` names it.
    """

    declared = record.get("subscriptions")
    if declared != [SUBSCRIBE_ALL]:
        warnings.warn(
            SchemaUpgradeWarning(
                f"{where}.subscriptions {declared!r} were recorded and never enforced before "
                "schema version 5, so the upgraded strategy keeps receiving every event, as "
                "it did: its subscriptions are ['*']. Resubscribe to have them enforced."
            ),
            stacklevel=2,
        )
    return {**record, "subscriptions": [SUBSCRIBE_ALL], "started": True}


def _v4_risk_event(record: Any) -> Any:
    """A version-4 risk event, its request given the terms every request then had."""

    if not isinstance(record, dict):
        return record
    event = record.get("event")
    if isinstance(event, dict) and isinstance(event.get("request"), dict):
        request = {**event["request"], "terms": dict(MARKET_TERMS_PAYLOAD)}
        return {**record, "event": {**event, "request": request}}
    return record


def _v4_to_v5(payload: dict[str, Any]) -> dict[str, Any]:
    """Write each bar's interval as its code, restate each strategy's routing, and give
    each order request its terms.

    See :func:`_v4_intervals` and :func:`_v4_strategy`. Every request a
    version-4 run made was a market order good for the day -- the pipeline could
    make no other (ledger EXE-003) -- so a request inside a risk event is given
    exactly those terms. The allocation and OMS payloads nested here carry their
    own versions and are upgraded by their own histories.
    """

    strategies = [
        _v4_strategy(dict(record), f"strategy[{index}]")
        for index, record in enumerate(payload["strategy"])
    ]
    risk = dict(payload["risk"])
    risk["events"] = [_v4_risk_event(record) for record in risk.get("events", ())]
    return {
        **payload,
        "market": _v4_intervals(payload["market"]),
        "strategy": strategies,
        "risk": risk,
    }


def _v5_to_v6(payload: dict[str, Any]) -> dict[str, Any]:
    """Record that a version-5 run declared no venue calendar, ceiling, bucket limit or retention,
    and that none of its prints carried an aggressor side (:func:`_v5_ticks`).

    A v3.11 pipeline could hold no calendar (ledger EXE-010): it refused a
    simulated day order that did not state its close, and that is exactly what
    an empty declaration does. The order a v3.11 run did place carries the
    close its caller stated, so nothing it holds is reinterpreted. Nor did any
    v3.11 budget enforce a strategy's amount as a ceiling (OFE-003). The nested
    allocation payload carries its own version and is upgraded by its own
    history.
    """

    config = dict(payload["config"])
    config["calendars"] = {"by_exchange": {}, "default": None}
    config["budget"] = {**config["budget"], "enforce_strategy_budgets": False}
    # Nor did any limit a classification bucket (OFE-001), and none trimmed a
    # history (PRF-004).
    config["risk_limits"] = {**config["risk_limits"], "classification": []}
    config["retention"] = dict.fromkeys(("market_history", "steps", "audit_events", "results"))
    risk = dict(payload["risk"])
    risk["active_limits"] = {**risk["active_limits"], "classification": []}
    return {
        **payload,
        "config": config,
        "risk": risk,
        "dropped": {},
        "market": _v5_ticks(payload["market"]),
    }


#: A version-5 tick's fields, exactly: what identifies one inside the market record.
_V5_TICK_FIELDS: Final = frozenset(
    ("asset_id", "timestamp", "price", "quantity", "trade_id", "venue", "currency")
)


def _v5_ticks(value: Any) -> Any:
    """Give every version-5 tick the aggressor side it could not record: none.

    Ticks sit in the market record's latest ticks and inside its history and
    event logs, and a mapping holding exactly a tick's seven fields is one. No
    v3.11 print carried a direction (ledger FEA-004), so ``None`` -- "not
    reported" -- is what each one already meant.
    """

    if isinstance(value, dict):
        rewritten = {key: _v5_ticks(item) for key, item in value.items()}
        if set(rewritten) == _V5_TICK_FIELDS:
            rewritten["aggressor"] = None
        return rewritten
    if isinstance(value, list):
        return [_v5_ticks(item) for item in value]
    return value


#: How a version-6 strategy status begins: the enum's name before v3.13.
_V6_STATUS_PREFIX: Final = "LifecycleState."


def _v6_to_v7(payload: dict[str, Any]) -> dict[str, Any]:
    """Write each strategy's status under the enum's v3.13 name.

    A plain enum member is persisted as ``ClassName.MEMBER``, so renaming the
    strategy runtime's ``LifecycleState`` to
    :class:`~alphalab.strategy.state.StrategyStatus` (ledger API-001) changed
    how a status is written and nothing about what it means:
    ``LifecycleState.RUNNING`` was always ``StrategyStatus.RUNNING``. A status
    written any other way is left as it is, for the decoder to refuse by name.
    """

    strategies: list[Any] = []
    for record in payload["strategy"]:
        status = record.get("status") if isinstance(record, dict) else None
        if isinstance(status, str) and status.startswith(_V6_STATUS_PREFIX):
            member = status.removeprefix(_V6_STATUS_PREFIX)
            record = {**record, "status": f"{StrategyStatus.__name__}.{member}"}
        strategies.append(record)
    return {**payload, "strategy": strategies}


def _v7_to_v8(payload: dict[str, Any]) -> dict[str, Any]:
    """Record that a version-7 payload does not say how its live objects were configured.

    Version 7 wrote the sizing model's and the simulator's types and nothing
    else (ledger PER-008). ``None`` is not a configuration invented for them: it
    is "not recorded", and :func:`restore` checks such an object by its type
    alone, exactly as the release that wrote the payload did.
    """

    config = {
        **payload["config"],
        "sizing_model_description": None,
        "simulator_description": None,
    }
    return {**payload, "config": config}


#: How every pipeline payload a release has written is read by this one.
#:
#: A version-1 payload is still missing nothing: it records every field its
#: writer knew about, and "this run captured no strategy state" is an accurate
#: reading of it rather than an invented value -- the decoder reads a strategy
#: record without ``state`` as :data:`NOT_ASKED` exactly when the payload
#: *started* at version 1 (see :meth:`SchemaHistory.read
#: <alphalab.persistence.upgrade.SchemaHistory.read>`). Contrast the portfolio,
#: which refuses its own versions 1 and 2: a default is allowed only when it is
#: what the payload already meant.
PIPELINE_SCHEMA_HISTORY: Final = SchemaHistory(
    _SUBSYSTEM,
    PIPELINE_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 recorded what each strategy said when asked for its state",
            upgrade=lambda payload: payload,
        ),
        SchemaStep(
            2,
            "version 3 recorded also_settles and the budget's currency",
            upgrade=_v2_to_v3,
        ),
        SchemaStep(
            3,
            "version 4 records the account's minor units and each report's analytics basis",
            upgrade=_v3_to_v4,
            adds=("config.fill_timing", "risk.trading_day", "risk.day_start_nav"),
        ),
        SchemaStep(
            4,
            "version 5 writes a bar's interval as its code, allows an unreported vwap, "
            "records whether each strategy is owed on_start and routes on its subscriptions, "
            "and gives each order request its terms",
            upgrade=_v4_to_v5,
            adds=("strategy[].started",),
        ),
        SchemaStep(
            5,
            "version 6 carries the trading calendar declared for each listing venue, "
            "whether the budget enforces per-strategy ceilings, classification limits, the "
            "retention policy with what each trimmed log dropped, and each print's aggressor",
            upgrade=_v5_to_v6,
            adds=(
                "dropped",
                "config.calendars",
                "config.retention",
                "config.budget.enforce_strategy_budgets",
                "config.risk_limits.classification",
            ),
        ),
        SchemaStep(
            6,
            "version 7 writes each strategy's status under the enum's v3.13 name, StrategyStatus",
            upgrade=_v6_to_v7,
        ),
        SchemaStep(
            7,
            "version 8 records how the sizing model and the simulator were configured; a "
            "version-7 payload recorded their types alone, and is checked by type alone",
            upgrade=_v7_to_v8,
            adds=("config.sizing_model_description", "config.simulator_description"),
        ),
        SchemaStep(
            8,
            "version 9 records M8's execution options, written only when a run declares one; "
            "a version-8 payload declares none, which is what it already meant",
            upgrade=lambda payload: payload,
            in_place=False,
        ),
        SchemaStep(
            9,
            "version 10 records how the account values its forwards before they settle, the "
            "margin agreements it deals them under, what a walking fill policy knows of each "
            "book and the types of a strategy's settings, and may state an instant as a count of "
            "whole nanoseconds, written only when it needs to; a version-9 payload needed none of "
            "it, which is what it already meant",
            upgrade=lambda payload: payload,
            in_place=False,
        ),
        SchemaStep(
            10,
            "version 11 says what a run under a shared liquidity cap took of what each instrument "
            "last showed, written only where its reports would say otherwise, an instrument's own "
            "risk limits, the locking bands and short-sale tests a run was told of, and a venue's "
            "week that changes, and the timers its strategies asked for and have not been given; "
            "until v4.5 no run had any of it",
            upgrade=lambda payload: payload,
            in_place=False,
        ),
    ),
)

#: The versions :func:`from_primitives` reads -- every one a release wrote.
READABLE_PIPELINE_SCHEMAS: Final = PIPELINE_SCHEMA_HISTORY.readable

#: The version whose strategy records first carried ``state`` (v2.10).
_STATE_INTRODUCED_AT: Final = 2

#: The version whose strategy records may keep their settings' types (v4.4).
_TYPED_CONFIGURATION_INTRODUCED_AT: Final = 10


class _NotAsked:
    """The type of :data:`NOT_ASKED`. Deliberately not serializable."""

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - diagnostic only
        return "NOT_ASKED"


#: What a strategy record carries when the payload's writer never asked.
#:
#: Three states must stay distinguishable, and two of them are not ``None``:
#:
#: ==================================  ==========================  ============
#: ``StrategyRecord.state``            JSON                        Means
#: ==================================  ==========================  ============
#: :data:`NOT_ASKED`                   key absent (version 1)      not asked
#: ``None``                            ``null``                    declared none
#: :class:`StrategyStateRecord`        ``{"payload":…,"version":…}``  declared
#: ==================================  ==========================  ============
#:
#: :func:`capture` never produces this: a version-2 capture always asks. It
#: arises only from decoding a version-1 payload, and it has no version-2
#: representation -- which is why it has no serializable projection and the
#: encoder refuses it rather than inventing one.
NOT_ASKED: Final = _NotAsked()


# ---------------------------------------------------------------------------
# Tagged event records: five heterogeneous logs the envelope carries inline
# ---------------------------------------------------------------------------


def _types[EventT](*classes: type[EventT]) -> Mapping[str, type[EventT]]:
    return {cls.__name__: cls for cls in classes}


_MARKET_EVENTS: Mapping[str, type[MarketEvent]] = _types(
    QuoteReceived,
    TickReceived,
    TradeReceived,
    BarClosed,
    BookUpdated,
    SnapshotCreated,
    # v4.3 (ADR-0070): written only by a run fed depth records, so no earlier
    # payload holds one.
    DepthReceived,
)
_STRATEGY_EVENTS: Mapping[str, type[StrategyRuntimeEvent]] = _types(
    LifecycleTransitioned,
    FillEvent,
    OrderEvent,
    TimerEvent,
    SliceClosed,
    # v4.2.0 (ledger FUT-014): written only by a run whose strategy asked for an
    # exercise the run refused, so no earlier payload holds one.
    ExerciseRefused,
    # v4.2.0: written only by a run whose strategy's cancel left an order working.
    CancelRefused,
    # Phase 3 (ledger FUT-024): written only by a run whose strategy elected in a
    # corporate action.
    ElectionMade,
    # Phase 3 (ledger FUT-029): written only by a run whose strategy's amend
    # could not be made.
    AmendRefused,
    # Phase 4 (ledger FUT-030): written only by a run whose strategy elected
    # part of a holding, or whose action declared a record instant.
    UnitsElected,
    HoldersRecorded,
    # Phase 5 (ledger FUT-038): written only by a run whose elective action's
    # terms were corrected.
    TermsAnnounced,
    # v4.3 (ADR-0062): written only by a run whose strategy's package was refused.
    PackageRefused,
    # v4.4 (ADR-0096): written only by a run whose strategy asked to set capital it
    # may not.
    CapitalRefused,
    # v4.5 (ADR-0111): written only by a run whose strategy asked for a conversion the run
    # refused.
    ConversionRefused,
    # v4.5 (ADR-0109): written only by a run whose strategies answered each other's
    # publications without end.
    PublishRefused,
)
_RISK_EVENTS: Mapping[str, type[RiskEvent]] = _types(
    RiskCheckStarted,
    RiskApproved,
    RiskRejected,
    MarginUpdated,
    ExposureUpdated,
    BuyingPowerUpdated,
    DrawdownTriggered,
    # v4.2.0 (ledger FUT-017): written only by a run holding margined positions
    # that fell below maintenance, so no earlier payload holds one.
    MarginCall,
    # v4.2.0 (ledger FUT-022): written only by a run whose recalled short was
    # bought in.
    BuyIn,
    # v4.4 (ADR-0085): written only by a run whose FX dealer called for margin.
    FxMarginCall,
)
_EXECUTION_EVENTS: Mapping[str, type[ExecutionEvent]] = _types(
    ExecutionSubmitted,
    ExecutionCompleted,
    ExecutionPartiallyFilled,
    ExecutionRejected,
    ExecutionExpired,
)
_ANALYTICS_EVENTS: Mapping[str, type[AnalyticsEvent]] = _types(ReportGenerated)


@dataclass(frozen=True, slots=True)
class MarketEventRecord:
    """One market event plus the tag needed to read it back as its own type."""

    event_type: str
    event: MarketEvent


@dataclass(frozen=True, slots=True)
class StrategyEventRecord:
    """One strategy runtime event plus its type tag."""

    event_type: str
    event: StrategyRuntimeEvent


@dataclass(frozen=True, slots=True)
class RiskEventRecord:
    """One risk event plus its type tag."""

    event_type: str
    event: RiskEvent


@dataclass(frozen=True, slots=True)
class ExecutionEventRecord:
    """One execution event plus its type tag."""

    event_type: str
    event: ExecutionEvent


@dataclass(frozen=True, slots=True)
class AnalyticsEventRecord:
    """One analytics event plus its type tag."""

    event_type: str
    event: AnalyticsEvent


# ---------------------------------------------------------------------------
# The projection
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConfigRecord:
    """The pipeline configuration, with its live objects reduced to type names.

    ``sizing_model_type``, ``simulator_type`` and ``instruments_type`` record
    *what the object was*, never the object. :func:`restore` requires the caller
    to supply each one back and checks the type it is given, exactly as
    :func:`alphalab.lifecycle.snapshot.restore` does for a trained model.
    ``instruments_type`` is ``None`` when the run configured no registry, which
    is fully supported -- and a run that had one must be given one back.

    ``sizing_model_description`` and ``simulator_description`` record *how it
    was configured*: :func:`~alphalab.runtime.assumptions.describe` of the
    object, its parameters written out with no memory address in them. Since
    v4.0 :func:`restore` refuses an object of the right type whose description
    differs, because a commission model with another rate is another run
    (ledger PER-008). ``None`` only in a payload upgraded from version 7 or
    earlier, which recorded the type alone, and whose objects are therefore
    checked by type alone. The instrument registry is not described: it is
    configuration that ADR-0027 decision 5 says ``restore`` must not compare.
    """

    account: Account
    starting_cash: Decimal
    budget: CapitalBudget
    allocation_constraints: AllocationConstraints
    risk_limits: RiskLimits
    venue: str
    currency: str
    #: Sorted, not a ``frozenset``: this record is the serializable projection,
    #: and a set has no deterministic JSON order. ``restore`` rebuilds the set.
    also_settles: tuple[str, ...]
    routing: ExecutionRouting
    sizing_model_type: str
    simulator_type: str
    instruments_type: str | None
    fill_timing: FillTiming
    calendars: VenueCalendars
    retention: RetentionPolicy
    sizing_model_description: str | None
    simulator_description: str | None
    #: What a partial fill leaves (ADR-0060). Written only when a run declares
    #: a resting remainder, so every other payload keeps its form and its
    #: identity, and one written before reads as none.
    remainder: RestRemainder | None = None
    #: What the latency model does (ADR-0060). Written only when a run declares
    #: ``POST_LATENCY_EVENT``, on the same terms; absent reads as ``STAMP``.
    latency_pricing: LatencyPricing = LatencyPricing.STAMP
    #: Each declared venue's model (ADR-0061), and the router among them, each
    #: by type and configuration. Written only when declared.
    venues: tuple[VenueRecord, ...] = ()
    router_type: str | None = None
    router_description: str | None = None
    #: When the account is judged (v4.5, ADR-0127). Written only for a run that judges it once
    #: an instant is whole; absent reads as every record.
    judged_at: JudgedAt = JudgedAt.EACH_RECORD
    on_failure: OnFailure = OnFailure.LEAVE
    packages_at_venue: PackagesAtVenue = PackagesAtVenue.REFUSED
    #: The algorithms its host works orders by, in order (v4.5, ADR-0140). Written only when
    #: there is one.
    host_algorithms: tuple[str, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        """The record's fields, those of an option only when it is declared."""

        return {
            "account": self.account,
            "starting_cash": self.starting_cash,
            "budget": self.budget,
            "allocation_constraints": self.allocation_constraints,
            "risk_limits": self.risk_limits,
            "venue": self.venue,
            "currency": self.currency,
            "also_settles": self.also_settles,
            "routing": self.routing,
            "sizing_model_type": self.sizing_model_type,
            "simulator_type": self.simulator_type,
            "instruments_type": self.instruments_type,
            "fill_timing": self.fill_timing,
            "calendars": self.calendars,
            "retention": self.retention,
            "sizing_model_description": self.sizing_model_description,
            "simulator_description": self.simulator_description,
            **({"remainder": self.remainder} if self.remainder is not None else {}),
            **(
                {"latency_pricing": self.latency_pricing}
                if self.latency_pricing is not LatencyPricing.STAMP
                else {}
            ),
            **({"venues": self.venues} if self.venues else {}),
            **(
                {"router_type": self.router_type, "router_description": self.router_description}
                if self.router_type is not None
                else {}
            ),
            **({"judged_at": self.judged_at} if self.judged_at is not JudgedAt.EACH_RECORD else {}),
            **({"on_failure": self.on_failure} if self.on_failure is not OnFailure.LEAVE else {}),
            **(
                {"packages_at_venue": self.packages_at_venue}
                if self.packages_at_venue is not PackagesAtVenue.REFUSED
                else {}
            ),
            **({"host_algorithms": self.host_algorithms} if self.host_algorithms else {}),
        }


@dataclass(frozen=True, slots=True)
class VenueRecord:
    """One declared venue's model, as a snapshot records it (v4.3, ADR-0061).

    The venue's code, and its simulator's type and configuration -- the live
    model is supplied back on :func:`restore`, and held to both.
    """

    code: str
    simulator_type: str
    simulator_description: str


@dataclass(frozen=True, slots=True)
class StrategyStateRecord:
    """What one declaring strategy said when it was asked for its state.

    ``payload`` is the value the strategy's own ``capture_state`` returned, and
    is not decoded by this module: reconstructing it is the strategy's job, and
    the reason the codec is two-sided (ADR-0025 decision 3). ``version`` is the
    strategy author's own integer, carried and handed back, never interpreted.

    A ``payload`` of ``None`` here is still a *declared* state -- the record's
    existence is what says the strategy declared. "Declared nothing" is the
    absence of this record, not a record holding nothing.
    """

    payload: Any
    version: int


#: Where a strategy record keeps a configuration written with its types.
_TYPED_CONFIG: Final = "typed_config"


@dataclass(frozen=True, slots=True)
class StrategyRecord:
    """One registered strategy's durable metadata, without its instance.

    ``instance_type`` records what the strategy was; the object itself is
    supplied back on restore. ``subscriptions`` is a sorted tuple because a
    ``frozenset`` has no deterministic JSON form. ``config`` is carried as the
    value the encoder wrote: a configuration the encoder cannot write is refused
    at capture, by the encoder, as it is for every other state in the repository.
    Its semantics are unchanged by schema 2 (ADR-0025 decision 4). A
    :class:`~alphalab.strategy.configuration.TypedConfiguration` is written with the
    type of every setting, under ``typed_config`` in place of ``config``, so that
    neither is ever read as the other (schema 10, ADR-0093).

    ``state`` is the schema-2 addition and is three-valued -- see
    :data:`NOT_ASKED`. It defaults to :data:`NOT_ASKED` so that a record built
    without it reads as "nobody asked", which is the only safe default: it makes
    a declaring strategy's restore refuse rather than silently start empty.
    """

    strategy_id: str
    status: StrategyStatus
    config: Any
    subscriptions: tuple[str, ...]
    last_error: str | None
    instance_type: str
    state: StrategyStateRecord | _NotAsked | None = NOT_ASKED
    #: Whether the strategy is owed no ``on_start`` (schema 5). See
    #: :attr:`~alphalab.strategy.state.StrategyState.started`.
    started: bool = False

    @property
    def configured(self) -> dict[str, Any]:
        """The configuration under the one key that says how it is written."""

        typed = isinstance(self.config, TypedConfiguration)
        return {_TYPED_CONFIG if typed else "config": self.config}

    def __serializable__(self) -> dict[str, Any]:
        """The record's fields, its configuration as :attr:`configured` names it."""

        return {
            "strategy_id": self.strategy_id,
            "status": self.status,
            "subscriptions": self.subscriptions,
            "last_error": self.last_error,
            "instance_type": self.instance_type,
            "state": self.state,
            "started": self.started,
            **self.configured,
        }


@dataclass(frozen=True, slots=True)
class MarketRecord:
    """The market engine's indexes and logs, carried inline."""

    latest_quotes: Mapping[str, Quote]
    latest_books: Mapping[str, OrderBookSnapshot]
    latest_ticks: Mapping[str, Tick]
    latest_bars: Mapping[str, Bar]
    history: tuple[MarketEventRecord, ...]
    events: tuple[MarketEventRecord, ...]
    #: What the venues published of their auctions during the run (FUT-043,
    #: phase 6). Written only when a run was delivered some, so every other
    #: payload keeps its form and its identity, and one written before reads as
    #: none.
    auctions: Mapping[str, tuple[DeliveredAuction, ...]] = field(default_factory=dict)
    #: The halts, bands and references announced during the run (FUT-044).
    #: Written only when a run was delivered some, as ``auctions`` is.
    controls: tuple[DeliveredControl, ...] = ()
    #: The orders an L3 feed showed resting, by asset and the feed's order id
    #: (ADR-0070). Written only when a run's books were built from orders, as
    #: ``auctions`` is.
    depth_orders: Mapping[str, Mapping[str, RestingOrder]] = field(default_factory=dict)

    def __serializable__(self) -> dict[str, Any]:
        """The record's fields, ``auctions``, ``controls`` and ``depth_orders`` only when any."""

        return {
            "latest_quotes": self.latest_quotes,
            "latest_books": self.latest_books,
            "latest_ticks": self.latest_ticks,
            "latest_bars": self.latest_bars,
            "history": self.history,
            "events": self.events,
            **({"auctions": delivered_to_primitives(self.auctions)} if self.auctions else {}),
            **(
                {"controls": delivered_controls_to_primitives(self.controls)}
                if self.controls
                else {}
            ),
            **(
                {
                    "depth_orders": {
                        asset: {
                            order_id: {
                                "price": str(order.price),
                                "side": order.side.value,
                                "size": str(order.size),
                            }
                            for order_id, order in orders.items()
                        }
                        for asset, orders in self.depth_orders.items()
                    }
                }
                if self.depth_orders
                else {}
            ),
        }


@dataclass(frozen=True, slots=True)
class RiskRecord:
    """The risk engine's limits, utilisation and logs, carried inline."""

    active_limits: RiskLimits
    margin: MarginStatus
    exposure: ExposureStatus
    cash: Decimal
    buying_power: Decimal
    peak_nav: Decimal
    current_nav: Decimal
    daily_loss: Decimal
    history: tuple[RiskDecision, ...]
    events: tuple[RiskEventRecord, ...]
    trading_day: str | None = None
    day_start_nav: Decimal | None = None
    #: Each underlying's volatility surfaces as they arrived (FUT-039, phase 5).
    #: Written only when a run was given one, so every other payload keeps its
    #: form and its identity, and one written before reads as none.
    surfaces: Mapping[str, tuple[ObservedSurface, ...]] = field(default_factory=dict)
    #: Whether an instant is part-way through, in a run that judges the account once the whole
    #: of one is in (v4.5, ADR-0127); written only when it is.
    instant_open: bool = False

    def __serializable__(self) -> dict[str, Any]:
        """The record's fields, the last two only when there is something to say."""

        return {
            "active_limits": self.active_limits,
            "margin": self.margin,
            "exposure": self.exposure,
            "cash": self.cash,
            "buying_power": self.buying_power,
            "peak_nav": self.peak_nav,
            "current_nav": self.current_nav,
            "daily_loss": self.daily_loss,
            "history": self.history,
            "events": self.events,
            "trading_day": self.trading_day,
            "day_start_nav": self.day_start_nav,
            **({"surfaces": observed_to_primitives(self.surfaces)} if self.surfaces else {}),
            **({"instant_open": True} if self.instant_open else {}),
        }


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    """The execution engine's applied-report ledger and logs, carried inline."""

    reports: Mapping[str, ExecutionReport]
    history: tuple[ExecutionReport, ...]
    events: tuple[ExecutionEventRecord, ...]
    #: Each instrument's last reopening auction (FUT-033, phase 4). Written only
    #: when a run held one, so every other payload keeps its form -- and its
    #: identity -- and one written before reads as none.
    reopened: Mapping[str, AuctionReopening] = field(default_factory=dict)
    #: What the run knows of each displayed book beyond its feed, when its fill
    #: policy walks one (ADR-0086); ``None``, and not written, for any other run.
    walked: Mapping[str, WalkedBook] | None = None
    #: What the run took of what each instrument last showed, under a policy that caps the
    #: run's share of it (v4.5); ``None``, and not written, where the reports say it.
    taken: Mapping[str, TakenOfEvent] | None = None
    #: What has become of orders and the strategies have still to be told, and what
    #: strategies have asked of orders at a venue and is still to be sent (ADR-0098);
    #: not written when there is none.
    untold: tuple[OrderNews, ...] = ()
    unsent: tuple[VenueAsk, ...] = ()
    #: The timers strategies have asked for and not been given (v4.5, ADR-0109); not written
    #: when there are none.
    wakes: tuple[Wake, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        """The record's fields, those after ``events`` only when the run has them."""

        return {
            "reports": self.reports,
            "history": self.history,
            "events": self.events,
            **({"reopened": self.reopened} if self.reopened else {}),
            **({} if self.walked is None else {"walked": self.walked}),
            **({} if self.taken is None else {"taken": self.taken}),
            **({"untold": self.untold} if self.untold else {}),
            **({"unsent": self.unsent} if self.unsent else {}),
            **({"wakes": self.wakes} if self.wakes else {}),
        }


@dataclass(frozen=True, slots=True)
class AnalyticsRecord:
    """Compiled reports and analytics events, carried inline."""

    reports: tuple[PerformanceReport, ...]
    events: tuple[AnalyticsEventRecord, ...]


@dataclass(frozen=True, slots=True)
class PipelineSnapshot:
    """Complete, JSON-serializable projection of an :class:`ExecutionPipelineState`."""

    config: ConfigRecord
    market: MarketRecord
    strategy: tuple[StrategyRecord, ...]
    strategy_events: tuple[StrategyEventRecord, ...]
    allocation: AllocationSnapshot
    risk: RiskRecord
    oms: OMSSnapshot
    execution: ExecutionRecord
    portfolio: PortfolioSnapshot
    analytics: AnalyticsRecord
    market_prices: Mapping[str, Decimal]
    fills: tuple[CoreFill, ...]
    trades: tuple[CoreTrade, ...]
    trade_records: tuple[TradeRecord, ...]
    portfolio_snapshots: tuple[EquityPoint, ...]
    unpriced_assets: Mapping[str, UnpricedAsset]
    id_position: IdStreamPosition
    #: For each log a retention policy trimmed, how many entries it dropped
    #: before the ones recorded here, by the path :data:`RETAINED_LOGS` names
    #: it by. Only non-zero counts are written (v3.12, ledger PRF-004).
    dropped: Mapping[str, int] = field(default_factory=dict)
    #: The version written: the earliest that can say what the run declares
    #: (:func:`_written_version`). :func:`capture` sets it from the state.
    schema_version: int = _UNDECLARED


@dataclass(frozen=True, slots=True)
class RuntimeObjects:
    """The live objects a snapshot records but does not carry.

    Supplied by the caller on :func:`restore`, which raises when one is missing
    and raises when one is of a type the snapshot did not record. Nothing is
    substituted and nothing is constructed from a recorded name: a type string is
    evidence, never an instruction to import.

    Attributes:
        sizing_model: The allocation sizing model the run used.
        simulator: The execution simulator the run used.
        strategies: Strategy instances by ``strategy_id``.
        instruments: The instrument registry, when the run configured one. The
            snapshot says whether it did; supplying one for a run that had none,
            or omitting one for a run that had one, is refused.
        venues: Each declared venue's model, by code, when the run declared
            venues (v4.3, ADR-0061); held to what the snapshot recorded of each.
        router: The venue router, when the run declared one.
        configuration_types: The enums, dataclasses and named tuples each strategy's
            typed configuration holds, by ``strategy_id`` (v4.4, ADR-0093). A payload
            names them and does not carry them, so one that is missing is refused.
    """

    sizing_model: object
    simulator: object
    strategies: Mapping[str, StrategyProtocol]
    instruments: InstrumentRegistry | None = None
    venues: Mapping[str, VenueExecution] = field(default_factory=dict)
    router: object | None = None
    configuration_types: Mapping[str, tuple[type, ...]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Capture -- a pure projection of the state it is given
# ---------------------------------------------------------------------------


def _type_name(value: object) -> str:
    return type(value).__name__


def _tagged[EventT, RecordT](log: Sequence[EventT], record: type[RecordT]) -> tuple[RecordT, ...]:
    return tuple(record(type(event).__name__, event) for event in log)  # type: ignore[call-arg]


def _capture_config(config: ExecutionPipelineConfig) -> ConfigRecord:
    return ConfigRecord(
        account=config.account,
        starting_cash=config.starting_cash,
        budget=config.budget,
        allocation_constraints=config.allocation_constraints,
        risk_limits=config.risk_limits,
        venue=config.venue,
        currency=config.currency,
        also_settles=tuple(sorted(config.also_settles)),
        routing=config.routing,
        sizing_model_type=_type_name(config.sizing_model),
        simulator_type=_type_name(config.simulator),
        instruments_type=(None if config.instruments is None else _type_name(config.instruments)),
        fill_timing=config.fill_timing,
        calendars=config.calendars,
        retention=config.retention,
        sizing_model_description=describe(config.sizing_model),
        simulator_description=describe(config.simulator),
        remainder=config.remainder,
        latency_pricing=config.latency_pricing,
        judged_at=config.judged_at,
        on_failure=config.on_failure,
        packages_at_venue=config.packages_at_venue,
        host_algorithms=tuple(sorted(config.host_algorithms)),
        venues=tuple(
            VenueRecord(code, _type_name(venue.simulator), describe(venue.simulator))
            for code, venue in config.venues.items()
        ),
        router_type=None if config.router is None else _type_name(config.router),
        router_description=None if config.router is None else describe(config.router),
    )


#: The members a strategy defines to declare that it owns durable state, taken
#: from the protocol itself so the two cannot drift. Defining all of them is
#: :class:`~alphalab.strategy.protocol.StrategyStateProtocol`; defining some is
#: refused (ADR-0025 decision 3).
_STATE_MEMBERS: Final = tuple(
    sorted(StrategyStateProtocol.__protocol_attrs__)  # type: ignore[attr-defined]
)


def _defines(instance: object, name: str) -> bool:
    """Whether ``name`` is defined on ``instance``'s class or one of its bases.

    Deliberately a lookup through ``__mro__`` rather than ``getattr``: declaring
    durable state is a property of a strategy *class*, not something an instance
    acquires at runtime, and a class with a ``__getattr__`` catch-all would
    otherwise answer yes to everything and be asked for state it does not have.
    Stricter than ``isinstance`` against the protocol, and in the safe
    direction.
    """

    for klass in type(instance).__mro__:
        if name in klass.__dict__:
            # First hit wins, as attribute lookup does, and it must be callable:
            # a subclass setting the name to ``None`` is removing the member, not
            # defining it.
            return callable(klass.__dict__[name])
    return False


def _declares_state(instance: object, strategy_id: str) -> bool:
    """Whether ``instance`` declares durable state, refusing a partial codec.

    Structural, and it agrees with ``isinstance(instance, StrategyStateProtocol)``
    for every class-defined strategy. The partial case is the reason this is a
    function rather than an ``isinstance`` call: ``isinstance`` answers ``False``
    for a strategy that defines ``capture_state`` and no ``restore_state``,
    silently treating a half-written codec as no codec -- and the run would then
    continue from a payload whose state was never captured.

    Raises:
        SerializationError: If some but not all members are defined.
    """

    present = tuple(name for name in _STATE_MEMBERS if _defines(instance, name))
    if len(present) == len(_STATE_MEMBERS):
        return True
    if not present:
        return False

    missing = sorted(set(_STATE_MEMBERS) - set(present))
    raise SerializationError(
        f"Strategy {strategy_id!r} ({_type_name(instance)}) defines {sorted(present)} "
        f"but not {missing}. A strategy that owns durable state supplies both "
        "directions of its codec and its version; declaring one without the "
        "others writes a payload nothing can read back. Define the missing "
        "members, or none of them. See ADR-0025 decision 3."
    )


def _capture_state(instance: object, strategy_id: str) -> StrategyStateRecord | None:
    """Ask one strategy for its state, or record that it declared none.

    A pure read of the instance. Nothing here mints an identifier, mutates the
    strategy or emits an event -- and a strategy whose own ``capture_state``
    does is outside what this module can police, which is the residual ADR-0025
    decision 13 states.

    **The state is put through the existing encoder here, not later.** Two
    things follow from that, and both are the point:

    * A state the encoder cannot write is refused *at capture*, so an
      unencodable value can never reach a :class:`PipelineSnapshot` that looks
      valid in memory and fails at some unrelated ``serialize`` call later.
      ADR-0025 decision 3 says the encoder raises at capture; this is what makes
      that literally true rather than eventually true.
    * The record carries the **JSON-decoded primitives**, which is what
      ADR-0025 decision 3 promises ``restore_state`` receives. Without this
      normalization the in-memory path would hand a strategy its ``Decimal`` and
      ``tuple`` back while the JSON path handed it ``str`` and ``list``, so a
      codec written against one shape would break on the other -- a divergence
      between two paths into the same contract.

    No encoder branch is added and nothing is reflected over: this is the same
    :func:`~alphalab.persistence.serializer.serialize` every other state uses,
    and a strategy type with no JSON form declares its projection through
    ``__serializable__``, which that encoder already honours.

    Raises:
        SerializationError: If the codec is partial, if the version is not an
            integer, if the strategy's own ``capture_state`` raises, or if the
            state it returns is one the encoder refuses to write.
    """

    if not _declares_state(instance, strategy_id):
        return None

    try:
        version = instance.strategy_state_version()  # type: ignore[attr-defined]
        raw = instance.capture_state()  # type: ignore[attr-defined]
    except Exception as exc:
        raise SerializationError(
            f"Strategy {strategy_id!r} ({_type_name(instance)}) raised while "
            f"describing its state: {exc!r}. A strategy that cannot describe "
            "its state must not produce a snapshot claiming it did."
        ) from exc

    if not isinstance(version, int) or isinstance(version, bool):
        raise SerializationError(
            f"Strategy {strategy_id!r} ({_type_name(instance)}) returned "
            f"{version!r} from strategy_state_version(), which is not an integer."
        )

    try:
        # ``to_serializable`` first, exactly as the real encoding path reaches
        # this value: ``serialize`` applies that conversion through the
        # enclosing dataclass, and it is the step that honours
        # ``__serializable__``. Validating the bare value without it would
        # refuse a custom type that encodes perfectly well in place.
        payload = deserialize(serialize(to_serializable(raw)))
    except SerializationError as exc:
        raise SerializationError(
            f"Strategy {strategy_id!r} ({_type_name(instance)}) returned state the "
            f"encoder cannot write: {exc}. Return a value the encoder accepts -- a "
            "Decimal, a dataclass, an Enum, a UUID, a JSON native, or a mapping or "
            "sequence of those -- or give the type a '__serializable__' projection, "
            "which is the extension point that already exists. No encoder branch is "
            "added for strategy state."
        ) from exc

    return StrategyStateRecord(payload=payload, version=version)


def _capture_strategies(state: StrategyRuntimeState) -> tuple[StrategyRecord, ...]:
    return tuple(
        StrategyRecord(
            strategy_id=strategy_id,
            status=strategy.status,
            config=strategy.config,
            subscriptions=tuple(sorted(strategy.subscriptions)),
            last_error=strategy.last_error,
            instance_type=_type_name(strategy.instance),
            state=_capture_state(strategy.instance, strategy_id),
            started=strategy.started,
        )
        for strategy_id, strategy in state.strategies.items()
    )


def _counted(snapshot: PipelineSnapshot) -> bool:
    """Whether an instant of the pipeline's own counts whole nanoseconds (ADR-0092).

    The allocation, the orders and the portfolio are payloads of their own and say
    so for themselves; what a strategy gave to be kept is its own to read back.
    """

    return holds_whole_nanoseconds(
        (
            snapshot.config.account,
            snapshot.market,
            snapshot.strategy_events,
            snapshot.risk,
            snapshot.execution,
            snapshot.analytics,
            snapshot.fills,
            snapshot.trades,
            snapshot.trade_records,
            snapshot.portfolio_snapshots,
            snapshot.unpriced_assets,
            snapshot.execution.unsent,
        )
    )


def _any_alternative_works(oms: OMSSnapshot) -> bool:
    """Whether an order still working is an alternative to others (ADR-0099)."""

    return bool(oms.active_orders) and any(
        _ONE_OF in order.metadata and order.is_open for order in oms.orders
    )


#: What an order's metadata may hold it to that only v4.5 does.
_HELD_TO_BY_V45: Final = frozenset({_ALGORITHM, _PACKAGE_MOST, _VENUE_ASKED})


def _works_as_v45_works_one(snapshot: PipelineSnapshot) -> bool:
    """Whether an order still working is held to what no release before v4.5 would hold it to.

    To an algorithm it names (ADR-0126), with the other legs of its package to a price
    (ADR-0110), or to the venue it is to be executed at (ADR-0140): v4.4 read each of those
    orders, and would have done without.
    """

    oms = snapshot.oms
    return bool(oms.active_orders) and any(
        order.is_open and not _HELD_TO_BY_V45.isdisjoint(order.metadata) for order in oms.orders
    )


def _names_a_request(snapshot: PipelineSnapshot) -> bool:
    """Whether what a strategy called a request is among what the run keeps (ADR-0125)."""

    asked = [each.contributions for each in snapshot.execution.untold]
    asked += [each.contributions for each in snapshot.trade_records]
    asked += [
        each.event.request.contributions
        for each in snapshot.risk.events
        if isinstance(each.event, RiskCheckStarted)
    ]
    return any(each.tags for contributions in asked for each in contributions) or any(
        isinstance(each.event, FillEvent | OrderEvent) and bool(each.event.tags)
        for each in snapshot.strategy_events
    )


def _written_version(snapshot: PipelineSnapshot, counted: bool) -> int:
    """The schema version ``snapshot`` is written at (ADR-0060).

    :data:`PIPELINE_SNAPSHOT_SCHEMA` when it says what the run took of what an instrument
    last showed (v4.5, V45-F10), bounds one instrument on its own, was delivered a control
    v4.5 added (ADR-0105), states a venue's week that changes (ADR-0107), has a timer to
    give a strategy that asked for it (ADR-0109), has still to tell one of the limits its
    refused request passed (V45-F53), limits what the account may have of a currency
    (ADR-0123), keeps what a strategy called a request (ADR-0125), works an order by the
    algorithm it names (ADR-0126), in a package held to a price (ADR-0110) or for a venue
    to be named to whoever it is sent to (ADR-0140), judges its account once an instant is
    whole (ADR-0127), lends on part of its cash in another currency (ADR-0128), closes what a
    failed strategy holds (ADR-0132), bounds the refusals it keeps (V45-F98), or says what its
    venue does with a package (ADR-0138) or its host with an order that names an algorithm
    (ADR-0140);
    version 10 when its account states how its forwards are
    valued (ADR-0084) or margined (ADR-0085), its fill policy walks the book
    (ADR-0086), an instant of its own is ``counted`` in nanoseconds (ADR-0092), a
    strategy's settings are kept with their types (ADR-0093), its identifiers are
    minted on a branch of their stream (ADR-0094), a strategy divides its budget
    (ADR-0096), there is news of an order still to tell, or a strategy's request
    still to send to a venue (ADR-0098), or an order works as an alternative to others,
    which an earlier release would leave working beside the one that filled (ADR-0099);
    version 9 when the run declares one of M8's execution options -- a
    ``NEXT_OPEN`` fill timing, a resting remainder, ``POST_LATENCY_EVENT``
    latency pricing, venues or a router (ADR-0061) -- and version 8 otherwise. So
    each is written at the earliest version that can say what it says, and a run
    declaring none of it as it was before any of it existed.
    """

    if (
        snapshot.execution.taken is not None
        or snapshot.config.risk_limits.instruments
        or snapshot.config.risk_limits.currencies
        or snapshot.risk.active_limits.instruments
        or snapshot.risk.active_limits.currencies
        or any(map(states_v45_delivery, snapshot.market.controls))
        or snapshot.config.calendars.changes
        or snapshot.execution.wakes
        or any(each.breached or each.crossed for each in snapshot.execution.untold)
        or _names_a_request(snapshot)
        or snapshot.config.judged_at is not JudgedAt.EACH_RECORD
        or snapshot.config.on_failure is not OnFailure.LEAVE
        or snapshot.config.packages_at_venue is not PackagesAtVenue.REFUSED
        or snapshot.config.host_algorithms
        or snapshot.config.budget.keep_results
        or snapshot.config.retention.refusals is not None
        or snapshot.config.account.haircuts
        or snapshot.config.routing is ExecutionRouting.NAMED
        or _works_as_v45_works_one(snapshot)
    ):
        return PIPELINE_SNAPSHOT_SCHEMA
    config = snapshot.config
    if (
        config.account.forwards is not None
        or config.account.agreements
        or snapshot.execution.walked is not None
        or counted
        or any(isinstance(record.config, TypedConfiguration) for record in snapshot.strategy)
        or snapshot.id_position.branches
        or config.budget.allocator
        or snapshot.execution.untold
        or snapshot.execution.unsent
        or _any_alternative_works(snapshot.oms)
    ):
        return _NEEDS_V44
    if (
        config.fill_timing is FillTiming.NEXT_OPEN
        or config.remainder is not None
        or config.latency_pricing is not LatencyPricing.STAMP
        or config.venues
        or config.router_type is not None
    ):
        return _EXECUTION_DECLARED
    return _UNDECLARED


def capture(state: ExecutionPipelineState) -> PipelineSnapshot:
    """Project ``state`` into its complete serializable snapshot.

    Pure: nothing is mutated, no identifier is minted, and ``id_position`` comes
    from the state rather than from the ambient identifier source -- so a state
    captured while a different source happens to be installed still records its
    own position.
    """

    config = _capture_config(state.config)
    walked = state.execution.walked
    execution = ExecutionRecord(
        reports=dict(state.execution.reports),
        history=state.execution.history.to_tuple(),
        events=_tagged(state.execution.events, ExecutionEventRecord),
        reopened=dict(state.execution.reopened),
        walked=None if walked is None else dict(walked),
        taken=_stated_taken(state),
        untold=state.execution.untold,
        unsent=state.execution.unsent,
        wakes=state.execution.wakes,
    )
    snapshot = PipelineSnapshot(
        config=config,
        market=MarketRecord(
            latest_quotes=dict(state.market.latest_quotes),
            latest_books=dict(state.market.latest_books),
            latest_ticks=dict(state.market.latest_ticks),
            latest_bars=dict(state.market.latest_bars),
            history=_tagged(state.market.history, MarketEventRecord),
            events=_tagged(state.market.events, MarketEventRecord),
            auctions=dict(state.market.auctions),
            controls=state.market.controls,
            depth_orders={
                asset: dict(orders) for asset, orders in state.market.depth_orders.items()
            },
        ),
        strategy=_capture_strategies(state.strategy),
        strategy_events=_tagged(state.strategy.events, StrategyEventRecord),
        allocation=capture_allocation(state.allocation),
        risk=RiskRecord(
            active_limits=state.risk.active_limits,
            margin=state.risk.margin,
            exposure=state.risk.exposure,
            cash=state.risk.cash,
            buying_power=state.risk.buying_power,
            peak_nav=state.risk.peak_nav,
            current_nav=state.risk.current_nav,
            daily_loss=state.risk.daily_loss,
            history=state.risk.history.to_tuple(),
            events=_tagged(state.risk.events, RiskEventRecord),
            trading_day=state.risk.trading_day,
            day_start_nav=state.risk.day_start_nav,
            surfaces=dict(state.risk.surfaces),
            instant_open=state.risk.instant_open,
        ),
        oms=capture_oms(state.oms),
        execution=execution,
        portfolio=capture_portfolio(state.portfolio),
        analytics=AnalyticsRecord(
            reports=tuple(state.analytics.reports),
            events=_tagged(state.analytics.events, AnalyticsEventRecord),
        ),
        market_prices=dict(state.market_prices),
        fills=state.fills.to_tuple(),
        trades=state.trades.to_tuple(),
        trade_records=state.trade_records.to_tuple(),
        portfolio_snapshots=state.portfolio_snapshots.to_tuple(),
        unpriced_assets=dict(state.unpriced_assets),
        id_position=state.id_position,
        dropped=_dropped_counts(state),
    )
    return replace(snapshot, schema_version=_written_version(snapshot, _counted(snapshot)))


# ---------------------------------------------------------------------------
# Restore -- reconstruction, with live objects supplied back
# ---------------------------------------------------------------------------


def _require_object(
    supplied: object | None, recorded: str, what: str, description: str | None = None
) -> Any:
    """Take a live object back from the caller, or refuse.

    Following :func:`alphalab.lifecycle.snapshot.restore`'s ``_require_model``:
    the object must be supplied, and it must be what the snapshot recorded.
    ``None`` is never substituted, and the recorded name is never used to import
    anything.

    When the snapshot also recorded the object's ``description`` (version 8 on,
    ledger PER-008), the supplied object must be configured the same way: an
    ``ExecutionSimulator`` charging another commission rate is the right type
    and the wrong run, and continuing with it would book the rest of the run at
    costs the captured part never paid while the result described the whole run
    by the new ones.
    """

    if supplied is None:
        raise StateDecodeError(
            f"No {what} supplied. A pipeline snapshot records that it was a "
            f"{recorded} and never the object itself; pass it back through "
            "restore(snapshot, RuntimeObjects(...))."
        )
    actual = _type_name(supplied)
    if actual != recorded:
        raise StateDecodeError(
            f"The {what} supplied is a {actual}, but the snapshot recorded a {recorded}."
        )
    if description is not None:
        configured = describe(supplied)
        if configured != description:
            raise StateDecodeError(
                f"The {what} supplied is configured as {configured}, but the snapshot "
                f"recorded {description}. A restored run continues with the objects it "
                "was captured with; supply one configured as recorded."
            )
    return supplied


def _restore_config(record: ConfigRecord, objects: RuntimeObjects) -> ExecutionPipelineConfig:
    if record.instruments_type is None:
        if objects.instruments is not None:
            raise StateDecodeError(
                "An instrument registry was supplied, but the snapshot records that "
                "the run configured none. Leaving it None is fully supported and "
                "supplying one would change what the run could say about an "
                "unpriced asset."
            )
        instruments = None
    else:
        instruments = _require_object(
            objects.instruments, record.instruments_type, "instrument registry"
        )

    return ExecutionPipelineConfig(
        account=record.account,
        starting_cash=record.starting_cash,
        budget=record.budget,
        allocation_constraints=record.allocation_constraints,
        risk_limits=record.risk_limits,
        sizing_model=_require_object(
            objects.sizing_model,
            record.sizing_model_type,
            "sizing model",
            record.sizing_model_description,
        ),
        simulator=_require_object(
            objects.simulator, record.simulator_type, "simulator", record.simulator_description
        ),
        venue=record.venue,
        currency=record.currency,
        also_settles=frozenset(record.also_settles),
        routing=record.routing,
        instruments=instruments,
        fill_timing=record.fill_timing,
        calendars=record.calendars,
        retention=record.retention,
        remainder=record.remainder,
        latency_pricing=record.latency_pricing,
        judged_at=record.judged_at,
        on_failure=record.on_failure,
        packages_at_venue=record.packages_at_venue,
        host_algorithms=frozenset(record.host_algorithms),
        venues=_restore_venues(record, objects),
        router=_restore_router(record, objects),
    )


def _restore_venues(record: ConfigRecord, objects: RuntimeObjects) -> dict[str, VenueExecution]:
    """The venues the run declared, as supplied, each held to its record (ADR-0061)."""

    recorded = {venue.code: venue for venue in record.venues}
    supplied = dict(objects.venues)
    if set(supplied) != set(recorded):
        raise StateDecodeError(
            f"The snapshot records venues {sorted(recorded)}, and venues {sorted(supplied)} were "
            "supplied. A restored run continues with the venues it was captured with."
        )
    for code, venue in recorded.items():
        model = supplied[code]
        if not isinstance(model, VenueExecution):
            raise StateDecodeError(f"Venue {code} was supplied as a {_type_name(model)}.")
        _require_object(
            model.simulator,
            venue.simulator_type,
            f"simulator of venue {code}",
            venue.simulator_description,
        )
    return supplied


def _restore_router(record: ConfigRecord, objects: RuntimeObjects) -> Any:
    """The router the run declared, as supplied and held to its record, or ``None``."""

    if record.router_type is None:
        if objects.router is not None:
            raise StateDecodeError(
                "A venue router was supplied, and the snapshot records that the run declared none."
            )
        return None
    return _require_object(
        objects.router, record.router_type, "venue router", record.router_description
    )


def _restore_state(record: StrategyRecord, instance: object) -> None:
    """Reconcile what the payload records against what the instance declares.

    Four mismatches, each refusing the **whole** restore rather than this one
    strategy (ADR-0025 decision 11). Restoring the others and skipping this one
    would produce a state that is internally consistent, compares equal on every
    Class-1 value, and is wrong -- the failure mode the release exists to
    remove.

    Nothing is ever substituted: no fresh state, no empty mapping, no default.

    Raises:
        StateDecodeError: On any of the four mismatches, or when the strategy's
            own ``restore_state`` raises. The message names the strategy, and
            the original exception is chained.
    """

    strategy_id = record.strategy_id
    declares = _declares_state(instance, strategy_id)

    if isinstance(record.state, _NotAsked):
        if declares:
            raise StateDecodeError(
                f"Strategy {strategy_id!r} ({_type_name(instance)}) declares durable "
                f"state, but this payload is schema version 1 and was written before "
                "strategy state could be captured. It cannot say whether the strategy "
                "had state, and starting it empty would invent the one fact that "
                "decides whether the continuation is correct. Continue this run with a "
                "strategy that declares no state, or resume from a payload of schema version "
                f"{_STATE_INTRODUCED_AT} or later."
            )
        return

    if record.state is None:
        if declares:
            raise StateDecodeError(
                f"Strategy {strategy_id!r} ({_type_name(instance)}) declares durable "
                "state, but the payload records that it declared none. One of the two "
                "is wrong and this module cannot tell which, so it refuses rather than "
                "restoring a strategy whose memory the payload never held."
            )
        return

    if not declares:
        raise StateDecodeError(
            f"Strategy {strategy_id!r} ({_type_name(instance)}) does not declare durable "
            "state, but the payload carries state for it. The supplied instance cannot "
            "consume it, and discarding it would silently lose exactly what was "
            "captured. Supply an instance that declares state, or a payload that "
            "carries none."
        )

    try:
        instance.restore_state(  # type: ignore[attr-defined]
            record.state.payload, record.state.version
        )
    except Exception as exc:
        raise StateDecodeError(
            f"Strategy {strategy_id!r} ({_type_name(instance)}) raised while restoring "
            f"its state at version {record.state.version}: {exc!r}. The whole restore is "
            "refused; nothing partial is returned."
        ) from exc


def _restore_configuration(
    record: StrategyRecord, instance: object, classes: tuple[type, ...]
) -> Any:
    """The strategy's configuration, read back as the payload and its class say.

    One recorded with its types stays the :class:`TypedConfiguration` it was, so the
    run keeps its identity, and its value is held to the type the class declares, when
    it declares one (v4.4, ADR-0093). For any other the payload holds what the encoder
    wrote, as it always has: a strategy whose class declares ``configuration_type``
    reads it back as that type (FUT-002) -- see :mod:`alphalab.strategy.configuration`
    -- and one that declares nothing reads it back as JSON reads it (LIM-004).
    """

    declared = declared_configuration(instance)
    where = f"{record.strategy_id} config"
    recorded = record.config
    if isinstance(recorded, TypedConfiguration):
        try:
            settings = recorded.resolved(classes)
            if declared is not None and declared is not TypedConfiguration:
                require_configuration(settings.value, declared, where)
        except StrategyConfigurationError as refused:
            raise StateDecodeError(
                f"The typed configuration recorded for strategy {record.strategy_id!r} cannot "
                f"be read back: {refused}. The classes it holds are supplied as "
                "RuntimeObjects.configuration_types."
            ) from refused
        return settings
    if declared is None:
        return recorded
    if declared is TypedConfiguration:
        raise StateDecodeError(
            f"Strategy {record.strategy_id!r} declares a TypedConfiguration, and the payload "
            "recorded its configuration without its types. They cannot be known from it; supply "
            "a strategy that declares the type, or none, to read it as it was written."
        )
    try:
        return decode_configuration(recorded, declared, where, recorded=True)
    except StrategyConfigurationError as refused:
        if _is_configured(recorded, declared):
            return recorded
        raise StateDecodeError(
            f"The configuration recorded for strategy {record.strategy_id!r} is not of the "
            f"type its class declares: {refused}"
        ) from refused


def _is_configured(value: Any, declared: Any) -> bool:
    """Whether ``value`` is the configuration itself, as a snapshot never written out holds it."""

    try:
        require_configuration(value, declared)
    except StrategyConfigurationError:
        return False
    return True


def _restore_strategies(
    records: tuple[StrategyRecord, ...],
    events: tuple[StrategyEventRecord, ...],
    objects: RuntimeObjects,
) -> StrategyRuntimeState:
    strategies = {}
    for record in records:
        instance = _require_object(
            objects.strategies.get(record.strategy_id),
            record.instance_type,
            f"strategy instance for {record.strategy_id!r}",
        )
        # Reconciled before any state is built, so a refusal returns nothing
        # partial -- the boundary rule every other decoder here keeps.
        _restore_state(record, instance)
        config = _restore_configuration(
            record, instance, objects.configuration_types.get(record.strategy_id, ())
        )
        try:
            strategies[record.strategy_id] = StrategyState(
                strategy_id=record.strategy_id,
                status=record.status,
                instance=instance,
                config=config,
                subscriptions=frozenset(record.subscriptions),
                last_error=record.last_error,
                started=record.started,
            )
        except StrategyValidationError as exc:
            raise StateDecodeError(
                f"The record of strategy {record.strategy_id!r} is not one: {exc}"
            ) from exc
    return StrategyRuntimeState(
        strategies=strategies, events=tuple(record.event for record in events)
    )


def _values_again(
    portfolio: PortfolioSnapshot, registry: InstrumentRegistry | None
) -> PortfolioSnapshot:
    """``portfolio``, each contract value of the caller's own as the registry supplied holds it.

    A position is booked by its instrument's economics, and a payload names a value of the
    caller's own without carrying it (v4.5, ADR-0129).

    Raises:
        StateDecodeError: If the registry holds no such value for a position's instrument.
    """

    def again(position: Position) -> Position:
        economics = position.economics
        if economics is None or not isinstance(economics.value, SuppliedContractValue):
            return position
        record = None if registry is None else registry.instruments.get(position.asset_id)
        held = None if record is None or record.economics is None else record.economics.value
        if held is None or not economics.value.is_of(held):
            raise StateDecodeError(
                f"The position in {position.asset_id} is worth what the caller's own "
                f"{economics.value.type} says, {economics.value.description}, and the registry "
                "supplied holds no such value for it."
            )
        return replace(position, economics=replace(economics, value=held))

    return replace(portfolio, positions=tuple(map(again, portfolio.positions)))


def restore(
    snapshot: PipelineSnapshot,
    objects: RuntimeObjects,
    *,
    instruments_digest: str | None = None,
) -> ExecutionPipelineState:
    """Rebuild the state a snapshot was captured from.

    Args:
        snapshot: The captured projection.
        objects: The live objects the snapshot recorded but did not carry. Every
            one must be present and of the recorded type.
        instruments_digest: The digest of the registry the run held, as a
            paused replay, a live run's payload or a manifest recorded it
            (FUT-041), or ``None``: the supplied registry is then held to its
            terms, not only its type -- see :func:`verify_registry`.

    Returns:
        The reconstructed state, with ``id_position`` set to the captured
        position. No identifier source is installed and no identifier is minted:
        continuing a run is the caller's next step, not this function's.

    Raises:
        StateDecodeError: If a required live object is missing or of the wrong
            type, or the registry's terms are not the recorded ones.
        RuntimeValidationError: If the restored configuration fails a validation
            :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.initialize`
            enforces -- that its two currencies agree, that classification
            limits have a registry to read, and that its margin agreements can be
            kept. The checks run before the state is built, so nothing is
            reconstructed against a refused configuration.
    """

    config = _restore_config(snapshot.config, objects)
    verify_registry(snapshot.config.instruments_type, instruments_digest, config.instruments)
    _require_one_account_currency(config)
    _require_classifiable(config)
    _require_instruments_limited(config)
    _require_marginable(config)
    _require_run_by_its_members(config, (record.strategy_id for record in snapshot.strategy))

    state = ExecutionPipelineState(
        config=config,
        market=MarketState(
            latest_quotes=PersistentMap(snapshot.market.latest_quotes),
            latest_books=PersistentMap(snapshot.market.latest_books),
            latest_ticks=PersistentMap(snapshot.market.latest_ticks),
            latest_bars=PersistentMap(snapshot.market.latest_bars),
            history=AppendOnlyLog(record.event for record in snapshot.market.history),
            events=AppendOnlyLog(record.event for record in snapshot.market.events),
            auctions=PersistentMap(snapshot.market.auctions),
            controls=snapshot.market.controls,
            depth_orders=PersistentMap(
                {
                    asset: PersistentMap(orders)
                    for asset, orders in snapshot.market.depth_orders.items()
                }
            ),
        ),
        strategy=_restore_strategies(snapshot.strategy, snapshot.strategy_events, objects),
        allocation=restore_allocation(snapshot.allocation),
        risk=RiskState(
            active_limits=snapshot.risk.active_limits,
            margin=snapshot.risk.margin,
            exposure=snapshot.risk.exposure,
            cash=snapshot.risk.cash,
            buying_power=snapshot.risk.buying_power,
            peak_nav=snapshot.risk.peak_nav,
            current_nav=snapshot.risk.current_nav,
            daily_loss=snapshot.risk.daily_loss,
            history=AppendOnlyLog(snapshot.risk.history),
            events=AppendOnlyLog(record.event for record in snapshot.risk.events),
            trading_day=snapshot.risk.trading_day,
            day_start_nav=snapshot.risk.day_start_nav,
            surfaces=PersistentMap(snapshot.risk.surfaces),
            instant_open=snapshot.risk.instant_open,
        ),
        oms=restore_oms(snapshot.oms),
        execution=ExecutionState(
            reports=PersistentMap(snapshot.execution.reports),
            history=AppendOnlyLog(snapshot.execution.history),
            events=AppendOnlyLog(record.event for record in snapshot.execution.events),
            reopened=PersistentMap(snapshot.execution.reopened),
            walked=(
                None
                if snapshot.execution.walked is None
                else PersistentMap(snapshot.execution.walked)
            ),
            taken=(
                None
                if snapshot.execution.taken is None
                else PersistentMap(snapshot.execution.taken)
            ),
            untold=snapshot.execution.untold,
            unsent=snapshot.execution.unsent,
            wakes=snapshot.execution.wakes,
        ),
        portfolio=_grouped_book(
            restore_portfolio(_values_again(snapshot.portfolio, config.instruments)), config
        ),
        analytics=AnalyticsState(
            reports=snapshot.analytics.reports,
            events=tuple(record.event for record in snapshot.analytics.events),
        ),
        market_prices=dict(snapshot.market_prices),
        fills=AppendOnlyLog(snapshot.fills),
        trades=AppendOnlyLog(snapshot.trades),
        trade_records=AppendOnlyLog(snapshot.trade_records),
        portfolio_snapshots=AppendOnlyLog(snapshot.portfolio_snapshots),
        unpriced_assets=PersistentMap(snapshot.unpriced_assets),
        id_position=snapshot.id_position,
    )
    return _with_dropped(state, snapshot.dropped)


# ---------------------------------------------------------------------------
# Decoding a JSON payload back into snapshot types
# ---------------------------------------------------------------------------


def _mapping_of[ValueT](value: Any, where: str, decode: Any) -> dict[str, ValueT]:
    """Decode a JSON object whose values all decode the same way."""

    payload = as_mapping(value, where)
    return {
        as_str(key, f"{where} key"): decode(item, f"{where}[{key}]")
        for key, item in payload.items()
    }


def _sequence_of[ItemT](value: Any, where: str, decode: Any) -> tuple[ItemT, ...]:
    return tuple(
        decode(item, f"{where}[{index}]") for index, item in enumerate(as_sequence(value, where))
    )


def _event[EventT](
    value: Any,
    where: str,
    known: Mapping[str, type[EventT]],
    subsystem: str,
    decoders: Mapping[str, Any],
) -> tuple[str, EventT]:
    """Decode one tagged event, refusing a tag this build does not know."""

    record = as_mapping(value, where)
    event_type = as_str(require(record, "event_type"), f"{where}.event_type")
    cls = known.get(event_type)
    if cls is None:
        names = ", ".join(sorted(known))
        raise StateDecodeError(
            f"{where}.event_type is not a {subsystem} event: {event_type!r}; "
            f"expected one of {names}"
        )

    payload = as_mapping(require(record, "event"), f"{where}.event")
    kwargs: dict[str, Any] = {}
    for member in fields(cls):  # type: ignore[arg-type]
        if member.name in _ADDED_EVENT_FIELDS and member.name not in payload:
            continue  # written before the field existed: its default (ADR-0062)
        if member.name in _NOT_KEPT_OF_AN_EVENT:
            continue
        raw = require(payload, member.name)
        decoder = decoders.get(member.name)
        kwargs[member.name] = (
            decoder(raw, f"{where}.{member.name}")
            if decoder is not None
            else as_str(raw, f"{where}.{member.name}")
        )
    return event_type, cls(**kwargs)


# --- value types ------------------------------------------------------------


def _budget(value: Any, where: str = "config.budget") -> CapitalBudget:
    payload = as_mapping(value, where)
    return CapitalBudget(
        global_capital=as_decimal(require(payload, "global_capital"), f"{where}.global_capital"),
        maximum_exposure=as_decimal(
            require(payload, "maximum_exposure"), f"{where}.maximum_exposure"
        ),
        cash_buffer=as_decimal(require(payload, "cash_buffer"), f"{where}.cash_buffer"),
        strategy_budgets=as_decimal_mapping(
            require(payload, "strategy_budgets"), f"{where}.strategy_budgets"
        ),
        # "" in a payload upgraded from version 1 or 2, where it means
        # "unstated" -- what a single-currency pipeline's budget was.
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        # False in a payload upgraded from version 5 or earlier: nothing before
        # v3.12 enforced a strategy's budget (OFE-003).
        enforce_strategy_budgets=as_bool(
            require(payload, "enforce_strategy_budgets"), f"{where}.enforce_strategy_budgets"
        ),
        # Absent unless a strategy divides the budget (v4.4, ADR-0096).
        allocator=as_str(payload.get("allocator", ""), f"{where}.allocator"),
        # Absent unless the run keeps what each strategy makes (v4.5, ADR-0134).
        keep_results=as_bool(payload.get("keep_results", False), f"{where}.keep_results"),
    )


def _constraints(value: Any, where: str = "config.allocation_constraints") -> AllocationConstraints:
    payload = as_mapping(value, where)
    return AllocationConstraints(
        max_weight_per_asset=as_decimal(
            require(payload, "max_weight_per_asset"), f"{where}.max_weight_per_asset"
        ),
        min_weight_per_asset=as_decimal(
            require(payload, "min_weight_per_asset"), f"{where}.min_weight_per_asset"
        ),
        allow_shorting=as_bool(require(payload, "allow_shorting"), f"{where}.allow_shorting"),
        enforce_integer_quantities=as_bool(
            require(payload, "enforce_integer_quantities"), f"{where}.enforce_integer_quantities"
        ),
    )


def _risk_limits(value: Any, where: str) -> RiskLimits:
    payload = as_mapping(value, where)

    def limit(key: str, cls: Any, *names: str) -> Any:
        inner = as_mapping(require(payload, key), f"{where}.{key}")
        return cls(
            **{name: as_decimal(require(inner, name), f"{where}.{key}.{name}") for name in names}
        )

    try:
        return RiskLimits(
            order_size=limit("order_size", OrderSizeLimit, "max_quantity", "max_notional"),
            position=limit("position", PositionLimit, "max_quantity", "max_notional"),
            exposure=limit("exposure", ExposureLimit, "max_gross_exposure", "max_net_exposure"),
            leverage=limit("leverage", LeverageLimit, "max_leverage"),
            margin=limit("margin", MarginLimit, "max_margin_utilization"),
            daily_loss=_daily_loss_limit(require(payload, "daily_loss"), f"{where}.daily_loss"),
            drawdown=limit("drawdown", DrawdownLimit, "max_drawdown_pct"),
            # Empty in a payload upgraded from version 5 or earlier: nothing before
            # v3.12 limited a classification bucket (OFE-001).
            classification=tuple(
                _classification_limit(item, f"{where}.classification[{index}]")
                for index, item in enumerate(
                    as_sequence(require(payload, "classification"), f"{where}.classification")
                )
            ),
            # Written since v4.5, and only where an instrument has limits of its own.
            instruments=tuple(
                _instrument_limit(item, f"{where}.instruments[{index}]")
                for index, item in enumerate(
                    as_sequence(payload.get("instruments", ()), f"{where}.instruments")
                )
            ),
            # Written since v4.5, and only where a currency is limited.
            currencies=tuple(
                _currency_limit(item, f"{where}.currencies[{index}]")
                for index, item in enumerate(
                    as_sequence(payload.get("currencies", ()), f"{where}.currencies")
                )
            ),
        )
    except RiskError as exc:
        raise StateDecodeError(f"{where} are not a run's risk limits: {exc}") from exc


def _currency_limit(value: Any, where: str) -> CurrencyLimit:
    payload = as_mapping(value, where)
    try:
        return CurrencyLimit(
            as_optional_str(require(payload, "currency"), f"{where}.currency"),
            as_optional_decimal(require(payload, "max_net"), f"{where}.max_net"),
            as_optional_decimal(require(payload, "max_share"), f"{where}.max_share"),
        )
    except AlphaLabError as exc:
        raise StateDecodeError(f"{where} is not a valid currency limit: {exc}") from exc


def _instrument_limit(value: Any, where: str) -> InstrumentLimit:
    payload = as_mapping(value, where)
    names = ("max_order_quantity", "max_order_notional", "max_quantity", "max_notional")
    try:
        return InstrumentLimit(
            as_str(require(payload, "asset_id"), f"{where}.asset_id"),
            **{
                name: as_optional_decimal(require(payload, name), f"{where}.{name}")
                for name in names
            },
        )
    except AlphaLabError as exc:
        raise StateDecodeError(f"{where} is not a valid instrument limit: {exc}") from exc


def _classification_limit(value: Any, where: str) -> ClassificationLimit:
    payload = as_mapping(value, where)
    try:
        return ClassificationLimit(
            dimension=as_str(require(payload, "dimension"), f"{where}.dimension"),
            max_gross=as_optional_decimal(require(payload, "max_gross"), f"{where}.max_gross"),
            max_share=as_optional_decimal(require(payload, "max_share"), f"{where}.max_share"),
            label=as_optional_str(require(payload, "label"), f"{where}.label"),
            refuse_unclassified=as_bool(
                require(payload, "refuse_unclassified"), f"{where}.refuse_unclassified"
            ),
        )
    except AlphaLabError as exc:
        raise StateDecodeError(f"{where} is not a valid classification limit: {exc}") from exc


def _daily_loss_limit(value: Any, where: str) -> DailyLossLimit | None:
    if value is None:
        return None
    payload = as_mapping(value, where)
    raw_start = as_str(require(payload, "day_start"), f"{where}.day_start")
    try:
        return DailyLossLimit(
            max_daily_loss=as_decimal(
                require(payload, "max_daily_loss"), f"{where}.max_daily_loss"
            ),
            zone=as_str(require(payload, "zone"), f"{where}.zone"),
            day_start=read_time(raw_start),
        )
    except (ValueError, AlphaLabError) as exc:
        raise StateDecodeError(f"{where} is not a valid daily loss limit: {exc}") from exc


def _quote(value: Any, where: str) -> Quote:
    payload = as_mapping(value, where)
    return Quote(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        bid=as_decimal(require(payload, "bid"), f"{where}.bid"),
        ask=as_decimal(require(payload, "ask"), f"{where}.ask"),
        bid_size=as_decimal(require(payload, "bid_size"), f"{where}.bid_size"),
        ask_size=as_decimal(require(payload, "ask_size"), f"{where}.ask_size"),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
    )


def _tick(value: Any, where: str) -> Tick:
    payload = as_mapping(value, where)
    aggressor = require(payload, "aggressor")
    return Tick(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
        trade_id=as_str(require(payload, "trade_id"), f"{where}.trade_id"),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        aggressor=None
        if aggressor is None
        else as_value_enum(TradeAggressor, aggressor, f"{where}.aggressor"),
    )


def _bar(value: Any, where: str) -> Bar:
    payload = as_mapping(value, where)
    return Bar(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        open=as_decimal(require(payload, "open"), f"{where}.open"),
        high=as_decimal(require(payload, "high"), f"{where}.high"),
        low=as_decimal(require(payload, "low"), f"{where}.low"),
        close=as_decimal(require(payload, "close"), f"{where}.close"),
        volume=as_decimal(require(payload, "volume"), f"{where}.volume"),
        vwap=as_optional_decimal(require(payload, "vwap"), f"{where}.vwap"),
        trade_count=_optional_int(require(payload, "trade_count"), f"{where}.trade_count"),
        timeframe=_timeframe(require(payload, "timeframe"), f"{where}.timeframe"),
    )


def _timeframe(value: Any, where: str) -> TimeFrame:
    """Decode an interval from its code (schema 5); earlier codes were upgraded to it."""

    try:
        return TimeFrame.parse(as_str(value, where))
    except MarketValidationError as error:
        raise StateDecodeError(f"{where}: {error}") from None


def _level(value: Any, where: str) -> OrderBookLevel:
    payload = as_mapping(value, where)
    return OrderBookLevel(
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        size=as_decimal(require(payload, "size"), f"{where}.size"),
        orders=as_int(require(payload, "orders"), f"{where}.orders"),
    )


def _book(value: Any, where: str) -> OrderBookSnapshot:
    payload = as_mapping(value, where)
    return OrderBookSnapshot(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        bids=_sequence_of(require(payload, "bids"), f"{where}.bids", _level),
        asks=_sequence_of(require(payload, "asks"), f"{where}.asks", _level),
        sequence=as_int(require(payload, "sequence"), f"{where}.sequence"),
    )


def _depth_snapshot(value: Any, where: str) -> DepthSnapshot:
    payload = as_mapping(value, where)
    return DepthSnapshot(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        sequence=as_int(require(payload, "sequence"), f"{where}.sequence"),
        bids=_sequence_of(require(payload, "bids"), f"{where}.bids", _level),
        asks=_sequence_of(require(payload, "asks"), f"{where}.asks", _level),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
    )


def _level_change(value: Any, where: str) -> LevelChange:
    payload = as_mapping(value, where)
    return LevelChange(
        side=as_value_enum(BookSide, require(payload, "side"), f"{where}.side"),
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        size=as_decimal(require(payload, "size"), f"{where}.size"),
        orders=as_int(require(payload, "orders"), f"{where}.orders"),
    )


def _depth_update(value: Any, where: str) -> DepthUpdate:
    payload = as_mapping(value, where)
    return DepthUpdate(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        sequence=as_int(require(payload, "sequence"), f"{where}.sequence"),
        changes=_sequence_of(require(payload, "changes"), f"{where}.changes", _level_change),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
    )


def _depth_order_event(value: Any, where: str) -> DepthOrderEvent:
    payload = as_mapping(value, where)
    return DepthOrderEvent(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        sequence=as_int(require(payload, "sequence"), f"{where}.sequence"),
        action=as_value_enum(DepthAction, require(payload, "action"), f"{where}.action"),
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        side=as_value_enum(BookSide, require(payload, "side"), f"{where}.side"),
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        size=as_decimal(require(payload, "size"), f"{where}.size"),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
    )


def _contribution(value: Any, where: str) -> StrategyContribution:
    payload = as_mapping(value, where)
    return StrategyContribution(
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
        tags=_tags(payload, where),
    )


def _order_request(value: Any, where: str) -> OrderRequest:
    payload = as_mapping(value, where)
    return OrderRequest(
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        side=as_value_enum(Side, require(payload, "side"), f"{where}.side"),
        quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
        price=as_decimal(require(payload, "price"), f"{where}.price"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        contributions=_sequence_of(
            require(payload, "contributions"), f"{where}.contributions", _contribution
        ),
        terms=as_order_terms(require(payload, "terms"), f"{where}.terms"),
    )


def _margin(value: Any, where: str) -> MarginStatus:
    payload = as_mapping(value, where)
    return MarginStatus(
        **{
            name: as_decimal(require(payload, name), f"{where}.{name}")
            for name in ("initial_margin", "maintenance_margin", "available_margin", "margin_used")
        }
    )


def _exposure(value: Any, where: str) -> ExposureStatus:
    payload = as_mapping(value, where)
    return ExposureStatus(
        gross_exposure=as_decimal(require(payload, "gross_exposure"), f"{where}.gross_exposure"),
        net_exposure=as_decimal(require(payload, "net_exposure"), f"{where}.net_exposure"),
        long_exposure=as_decimal(require(payload, "long_exposure"), f"{where}.long_exposure"),
        short_exposure=as_decimal(require(payload, "short_exposure"), f"{where}.short_exposure"),
        asset_exposure=as_decimal_mapping(
            require(payload, "asset_exposure"), f"{where}.asset_exposure"
        ),
        sector_exposure=as_decimal_mapping(
            require(payload, "sector_exposure"), f"{where}.sector_exposure"
        ),
    )


def _violation(value: Any, where: str) -> RiskViolation:
    payload = as_mapping(value, where)
    return RiskViolation(
        rule=as_str(require(payload, "rule"), f"{where}.rule"),
        description=as_str(require(payload, "description"), f"{where}.description"),
        severity=as_value_enum(RiskSeverity, require(payload, "severity"), f"{where}.severity"),
        current_value=as_decimal(require(payload, "current_value"), f"{where}.current_value"),
        allowed_value=as_decimal(require(payload, "allowed_value"), f"{where}.allowed_value"),
    )


def _decision(value: Any, where: str) -> RiskDecision:
    payload = as_mapping(value, where)
    return RiskDecision(
        decision_id=as_str(require(payload, "decision_id"), f"{where}.decision_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        approved=as_bool(require(payload, "approved"), f"{where}.approved"),
        reason=as_str(require(payload, "reason"), f"{where}.reason"),
        violations=_sequence_of(require(payload, "violations"), f"{where}.violations", _violation),
        required_margin=as_decimal(require(payload, "required_margin"), f"{where}.required_margin"),
        remaining_buying_power=as_decimal(
            require(payload, "remaining_buying_power"), f"{where}.remaining_buying_power"
        ),
        exposure=_exposure(require(payload, "exposure"), f"{where}.exposure"),
        breaches=_sequence_of(require(payload, "breaches"), f"{where}.breaches", _violation),
    )


def _report(value: Any, where: str) -> ExecutionReport:
    payload = as_mapping(value, where)
    return ExecutionReport(
        execution_id=as_str(require(payload, "execution_id"), f"{where}.execution_id"),
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        fill_price=as_decimal(require(payload, "fill_price"), f"{where}.fill_price"),
        fill_quantity=as_decimal(require(payload, "fill_quantity"), f"{where}.fill_quantity"),
        commission=as_decimal(require(payload, "commission"), f"{where}.commission"),
        slippage=as_decimal(require(payload, "slippage"), f"{where}.slippage"),
        liquidity_flag=as_str(require(payload, "liquidity_flag"), f"{where}.liquidity_flag"),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        status=as_named_enum(FillStatus, require(payload, "status"), f"{where}.status"),
    )


def _floats(value: Any, where: str) -> tuple[float, ...]:
    return tuple(
        as_float(item, f"{where}[{index}]") for index, item in enumerate(as_sequence(value, where))
    )


def _optional_float(value: Any, field: str) -> float | None:
    return None if value is None else as_float(value, field)


def _optional_decimal(value: Any, field: str) -> Decimal | None:
    return None if value is None else as_decimal(value, field)


def _optional_int(value: Any, field: str) -> int | None:
    return None if value is None else as_int(value, field)


def _performance(value: Any, where: str) -> PerformanceReport:
    payload = as_mapping(value, where)

    def inner(key: str) -> Mapping[str, Any]:
        return as_mapping(require(payload, key), f"{where}.{key}")

    def floats(block: Mapping[str, Any], key: str, *names: str) -> dict[str, float | None]:
        # Every statistic may be ``null``: undefined is recorded as undefined.
        return {
            name: _optional_float(require(block, name), f"{where}.{key}.{name}") for name in names
        }

    block = inner("returns")
    returns = ReturnSummary(
        **floats(block, "returns", "total_return", "cagr", "arithmetic_return", "geometric_return"),
        period_returns=_floats(require(block, "period_returns"), f"{where}.returns.period_returns"),
        periods_per_year=_optional_float(
            require(block, "periods_per_year"), f"{where}.returns.periods_per_year"
        ),
        periodicity=as_value_enum(
            Periodicity, require(block, "periodicity"), f"{where}.returns.periodicity"
        ),
        years_elapsed=_optional_float(
            require(block, "years_elapsed"), f"{where}.returns.years_elapsed"
        ),
    )

    block = inner("risk")
    risk = RiskSummary(
        **floats(
            block,
            "risk",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "value_at_risk_95",
            "cvar_95",
            "annualized_volatility",
        ),
        risk_free_rate=_optional_float(
            require(block, "risk_free_rate"), f"{where}.risk.risk_free_rate"
        ),
    )

    block = inner("drawdowns")
    drawdowns = DrawdownMetrics(
        max_drawdown=as_float(require(block, "max_drawdown"), f"{where}.drawdowns.max_drawdown"),
        ulcer_index=as_float(require(block, "ulcer_index"), f"{where}.drawdowns.ulcer_index"),
        drawdowns=_floats(require(block, "drawdowns"), f"{where}.drawdowns.drawdowns"),
    )

    block = inner("exposure")
    exposure = ExposureMetrics(
        cash_pct=as_float(require(block, "cash_pct"), f"{where}.exposure.cash_pct"),
        leverage=as_float(require(block, "leverage"), f"{where}.exposure.leverage"),
        **{
            name: as_decimal(require(block, name), f"{where}.exposure.{name}")
            for name in ("gross", "net", "long", "short")
        },
    )

    block = inner("trades")
    optional_floats = floats(
        block, "trades", "win_rate", "loss_rate", "profit_factor", "avg_holding_period", "turnover"
    )
    trades = TradeMetrics(
        win_rate=optional_floats["win_rate"],
        loss_rate=optional_floats["loss_rate"],
        avg_win=_optional_decimal(require(block, "avg_win"), f"{where}.trades.avg_win"),
        avg_loss=_optional_decimal(require(block, "avg_loss"), f"{where}.trades.avg_loss"),
        profit_factor=optional_floats["profit_factor"],
        expectancy=_optional_decimal(require(block, "expectancy"), f"{where}.trades.expectancy"),
        avg_holding_period=optional_floats["avg_holding_period"],
        turnover=optional_floats["turnover"],
        fills=_optional_int(require(block, "fills"), f"{where}.trades.fills"),
        closed_trades=_optional_int(
            require(block, "closed_trades"), f"{where}.trades.closed_trades"
        ),
    )

    attribution_at = f"{where}.attribution"
    attribution_payload = as_mapping(require(payload, "attribution"), attribution_at)
    attribution = AttributionMetrics(
        pnl_by_strategy=as_decimal_mapping(
            require(attribution_payload, "pnl_by_strategy"), f"{attribution_at}.pnl_by_strategy"
        ),
        pnl_by_asset=as_decimal_mapping(
            require(attribution_payload, "pnl_by_asset"), f"{attribution_at}.pnl_by_asset"
        ),
        pnl_by_sector=as_decimal_mapping(
            require(attribution_payload, "pnl_by_sector"), f"{attribution_at}.pnl_by_sector"
        ),
    )

    return PerformanceReport(
        report_id=as_str(require(payload, "report_id"), f"{where}.report_id"),
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        returns=returns,
        risk=risk,
        drawdowns=drawdowns,
        exposure=exposure,
        trades=trades,
        attribution=attribution,
        ending_capital=as_decimal(require(payload, "ending_capital"), f"{where}.ending_capital"),
    )


def _fill(value: Any, where: str) -> CoreFill:
    payload = as_mapping(value, where)
    try:
        return CoreFill(
            fill_id=FillId(as_str(require(payload, "fill_id"), f"{where}.fill_id")),
            order_id=CoreOrderId(as_str(require(payload, "order_id"), f"{where}.order_id")),
            asset_id=AssetId(as_str(require(payload, "asset_id"), f"{where}.asset_id")),
            side=as_value_enum(Side, require(payload, "side"), f"{where}.side"),
            quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
            price=as_decimal(require(payload, "price"), f"{where}.price"),
            filled_at=as_instant(require(payload, "filled_at"), f"{where}.filled_at"),
            commission=as_decimal(require(payload, "commission"), f"{where}.commission"),
        )
    except DomainValidationError as exc:
        # Well-formed fields no fill can have: the domain's refusal, as this
        # decoder's (v4.4, V44-F09).
        raise StateDecodeError(f"{where} is not a fill: {exc}") from exc


def _trade(value: Any, where: str) -> CoreTrade:
    payload = as_mapping(value, where)
    order_id = as_optional_str(require(payload, "order_id"), f"{where}.order_id")
    try:
        return CoreTrade(
            trade_id=TradeId(as_str(require(payload, "trade_id"), f"{where}.trade_id")),
            asset_id=AssetId(as_str(require(payload, "asset_id"), f"{where}.asset_id")),
            side=as_value_enum(Side, require(payload, "side"), f"{where}.side"),
            quantity=as_decimal(require(payload, "quantity"), f"{where}.quantity"),
            average_price=as_decimal(require(payload, "average_price"), f"{where}.average_price"),
            fill_ids=tuple(
                FillId(as_str(item, f"{where}.fill_ids[{index}]"))
                for index, item in enumerate(
                    as_sequence(require(payload, "fill_ids"), f"{where}.fill_ids")
                )
            ),
            executed_at=as_instant(require(payload, "executed_at"), f"{where}.executed_at"),
            order_id=None if order_id is None else CoreOrderId(order_id),
        )
    except DomainValidationError as exc:
        raise StateDecodeError(f"{where} is not a trade: {exc}") from exc


def _trade_record(value: Any, where: str) -> TradeRecord:
    payload = as_mapping(value, where)
    holding = require(payload, "holding_period_seconds")
    return TradeRecord(
        trade_id=as_str(require(payload, "trade_id"), f"{where}.trade_id"),
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        sector_id=as_optional_str(require(payload, "sector_id"), f"{where}.sector_id"),
        realized_pnl=as_decimal(require(payload, "realized_pnl"), f"{where}.realized_pnl"),
        notional_value=as_decimal(require(payload, "notional_value"), f"{where}.notional_value"),
        holding_period_seconds=(
            None if holding is None else as_float(holding, f"{where}.holding_period_seconds")
        ),
        contributions=_sequence_of(
            require(payload, "contributions"), f"{where}.contributions", _contribution
        ),
    )


def _equity_point(value: Any, where: str) -> EquityPoint:
    payload = as_mapping(value, where)
    return EquityPoint(
        timestamp=as_instant(require(payload, "timestamp"), f"{where}.timestamp"),
        total_equity=as_decimal(require(payload, "total_equity"), f"{where}.total_equity"),
        cash=as_decimal(require(payload, "cash"), f"{where}.cash"),
        long_exposure=as_decimal(require(payload, "long_exposure"), f"{where}.long_exposure"),
        short_exposure=as_decimal(require(payload, "short_exposure"), f"{where}.short_exposure"),
    )


def _unpriced(value: Any, where: str) -> UnpricedAsset:
    payload = as_mapping(value, where)
    return UnpricedAsset(
        asset_id=as_str(require(payload, "asset_id"), f"{where}.asset_id"),
        reason=as_named_enum(UnpricedReason, require(payload, "reason"), f"{where}.reason"),
        detail=as_str(require(payload, "detail"), f"{where}.detail"),
        first_timestamp=as_instant(require(payload, "first_timestamp"), f"{where}.first_timestamp"),
        last_timestamp=as_instant(require(payload, "last_timestamp"), f"{where}.last_timestamp"),
        occurrences=as_int(require(payload, "occurrences"), f"{where}.occurrences"),
    )


def _reopening(value: Any, where: str) -> AuctionReopening:
    payload = as_mapping(value, where)
    extended_to = require(payload, "extended_to")
    return AuctionReopening(
        halt_end=as_instant(require(payload, "halt_end"), f"{where}.halt_end"),
        at=as_instant(require(payload, "at"), f"{where}.at"),
        price=as_optional_decimal(require(payload, "price"), f"{where}.price"),
        matched=as_optional_decimal(require(payload, "matched"), f"{where}.matched"),
        imbalance=as_optional_decimal(require(payload, "imbalance"), f"{where}.imbalance"),
        extended_to=None
        if extended_to is None
        else as_instant(extended_to, f"{where}.extended_to"),
        reason=as_str(require(payload, "reason"), f"{where}.reason"),
    )


#: Everything a position states. A key this build does not know would say how the
#: identifiers after it are minted, so none is passed over (ADR-0094).
_POSITION_KEYS: Final = frozenset({"seed", "draws", "branches"})


def _count(value: Any, where: str) -> int:
    count = as_int(value, where)
    if count < 0:
        raise StateDecodeError(f"{where} is below zero: {count}")
    return count


def _id_position(value: Any, where: str = "id_position") -> IdStreamPosition:
    payload = as_mapping(value, where)
    unknown = sorted(str(key) for key in payload.keys() - _POSITION_KEYS)
    if unknown:
        raise StateDecodeError(
            f"{where} states {', '.join(map(repr, unknown))}, which this build does not know: "
            "the identifiers minted after it could not be the ones the run would have minted."
        )
    seed = require(payload, "seed")
    draws = _count(require(payload, "draws"), f"{where}.draws")
    branches = _id_branches(payload["branches"], where) if "branches" in payload else ()
    if seed is None:
        if draws or branches:
            raise StateDecodeError(
                f"{where} names no seed and a place in a stream: without a seed there is none."
            )
        return IdStreamPosition()
    return IdStreamPosition(_count(seed, f"{where}.seed"), draws, branches)


def _id_branches(value: Any, position: str) -> tuple[IdStreamBranch, ...]:
    """The branches a position is reached by, in order; one with none does not state them."""

    where = f"{position}.branches"
    branches = []
    for index, item in enumerate(as_sequence(value, where)):
        at = f"{where}[{index}]"
        payload = as_mapping(item, at)
        name = as_str(require(payload, "name"), f"{at}.name")
        if not name:
            raise StateDecodeError(f"{at}.name is empty: a branch is told apart by its name.")
        branches.append(IdStreamBranch(_count(require(payload, "draws"), f"{at}.draws"), name))
    if not branches:
        raise StateDecodeError(f"{where} is empty; a position on its seed's own stream has none.")
    return tuple(branches)


# --- event field decoders, per subsystem ------------------------------------

_MARKET_FIELDS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "quote": _quote,
    "tick": _tick,
    "bar": _bar,
    "snapshot": _book,
    # v4.3 (ADR-0070): a DepthReceived's book.
    "book": _book,
}


def _assets(value: Any, where: str) -> tuple[str, ...]:
    return tuple(
        as_str(item, f"{where}[{index}]") for index, item in enumerate(as_sequence(value, where))
    )


#: Event fields added after events carrying them could be written: a payload
#: from before reads each as its default. ``package_id`` (v4.3, ADR-0062) is a
#: fill's or an order event's package, empty for an order that is no leg; ``breached``
#: (v4.5, V45-F53) the limits a refused request would have passed, and ``tags`` (ADR-0125)
#: what its strategy called a request, each written only where there is one.
_ADDED_EVENT_FIELDS: Final = frozenset({"package_id", "breached", "tags"})

#: What a strategy is handed with an event and a run does not keep: the depth record that
#: left a book as the event shows it (ADR-0100).
_NOT_KEPT_OF_AN_EVENT: Final = frozenset({"record"})

_STRATEGY_FIELDS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "fill_quantity": as_decimal,
    "fill_price": as_decimal,
    "attributed_quantity": as_optional_decimal,
    "quantity": as_optional_decimal,
    "filled_quantity": as_optional_decimal,
    "assets": _assets,
    "contracts": as_decimal,
    "capital": as_decimal,
    # Phase 3 (FUT-024): an election's alternative, by index.
    "alternative": as_int,
    # Phase 4 (FUT-030): the units an election names; the holders recorded.
    "units": as_decimal,
    "holders": as_decimal_mapping,
    # Phase 5 (FUT-038): a corrected version of an action's terms.
    "version": as_int,
    "breached": lambda value, where: _sequence_of(value, where, _limit_passed),
    "tags": _assets,
}
_RISK_FIELDS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "request": _order_request,
    "margin_used": as_decimal,
    "available_margin": as_decimal,
    "gross_exposure": as_decimal,
    "net_exposure": as_decimal,
    "buying_power": as_decimal,
    "current_drawdown": as_decimal,
    "max_drawdown": as_decimal,
    "equity": as_decimal,
    "initial_requirement": as_decimal,
    "maintenance_requirement": as_decimal,
    "deficit": as_decimal,
    "orders": _assets,
    # v4.2.0 (ledger FUT-022): a buy-in's short, availability and excess.
    "short": as_decimal,
    "available": as_decimal,
    "excess": as_decimal,
    # v4.4 (ADR-0085): what a dealer held, called for and was paid.
    "posted": as_decimal,
    "called": as_decimal,
    "paid": as_decimal,
}
_EXECUTION_FIELDS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "quantity": as_decimal,
    "price": as_decimal,
    "fill_price": as_decimal,
    "fill_quantity": as_decimal,
    "remaining_quantity": as_decimal,
}
_ANALYTICS_FIELDS: Mapping[str, Any] = {
    "timestamp": as_instant,
    "num_snapshots": as_int,
    "num_trades": as_int,
}


def _config(value: Any) -> ConfigRecord:
    where = "config"
    payload = as_mapping(value, where)
    instruments = require(payload, "instruments_type")
    return ConfigRecord(
        account=account_from(require(payload, "account"), "config.account"),
        starting_cash=as_decimal(require(payload, "starting_cash"), f"{where}.starting_cash"),
        budget=_budget(require(payload, "budget")),
        allocation_constraints=_constraints(require(payload, "allocation_constraints")),
        risk_limits=_risk_limits(require(payload, "risk_limits"), f"{where}.risk_limits"),
        venue=as_str(require(payload, "venue"), f"{where}.venue"),
        currency=as_str(require(payload, "currency"), f"{where}.currency"),
        # Empty in a payload upgraded from version 1 or 2: such a pipeline
        # settled exactly one currency. See PIPELINE_SCHEMA_HISTORY.
        also_settles=tuple(
            as_str(entry, f"{where}.also_settles[{index}]")
            for index, entry in enumerate(
                as_sequence(require(payload, "also_settles"), f"{where}.also_settles")
            )
        ),
        routing=as_named_enum(ExecutionRouting, require(payload, "routing"), f"{where}.routing"),
        sizing_model_type=as_str(
            require(payload, "sizing_model_type"), f"{where}.sizing_model_type"
        ),
        simulator_type=as_str(require(payload, "simulator_type"), f"{where}.simulator_type"),
        instruments_type=(
            None if instruments is None else as_str(instruments, f"{where}.instruments_type")
        ),
        fill_timing=_fill_timing(require(payload, "fill_timing"), f"{where}.fill_timing"),
        # Empty in a payload upgraded from version 5 or earlier: such a pipeline
        # held no calendar. See PIPELINE_SCHEMA_HISTORY.
        calendars=venue_calendars_from_primitives(
            require(payload, "calendars"), f"{where}.calendars"
        ),
        # Keeps everything in a payload upgraded from version 5 or earlier: no
        # earlier run trimmed a history. See PIPELINE_SCHEMA_HISTORY.
        retention=_retention(require(payload, "retention"), f"{where}.retention"),
        # None in a payload upgraded from version 7 or earlier, which recorded
        # each live object's type alone. See PIPELINE_SCHEMA_HISTORY.
        sizing_model_description=as_optional_str(
            require(payload, "sizing_model_description"), f"{where}.sizing_model_description"
        ),
        simulator_description=as_optional_str(
            require(payload, "simulator_description"), f"{where}.simulator_description"
        ),
        # Absent from every payload but a version-9 one declaring it (ADR-0060).
        remainder=_rest_remainder(payload.get("remainder"), f"{where}.remainder"),
        # Likewise absent unless a version-9 payload declares it (ADR-0060).
        latency_pricing=_latency_pricing(
            payload.get("latency_pricing"), f"{where}.latency_pricing"
        ),
        judged_at=JudgedAt.EACH_RECORD
        if "judged_at" not in payload
        else as_value_enum(JudgedAt, payload["judged_at"], f"{where}.judged_at"),
        on_failure=OnFailure.LEAVE
        if "on_failure" not in payload
        else as_value_enum(OnFailure, payload["on_failure"], f"{where}.on_failure"),
        packages_at_venue=PackagesAtVenue.REFUSED
        if "packages_at_venue" not in payload
        else as_value_enum(
            PackagesAtVenue, payload["packages_at_venue"], f"{where}.packages_at_venue"
        ),
        host_algorithms=_host_algorithms(payload, where),
        # And the venues and router (ADR-0061).
        venues=_venue_records(payload.get("venues"), f"{where}.venues"),
        router_type=_optional_text(payload.get("router_type"), f"{where}.router_type"),
        router_description=_optional_text(
            payload.get("router_description"), f"{where}.router_description"
        ),
    )


def _venue_records(value: Any, where: str) -> tuple[VenueRecord, ...]:
    """The declared venues' records, or none (ADR-0061)."""

    if value is None:
        return ()
    records = []
    for index, item in enumerate(as_sequence(value, where)):
        entry = as_mapping(item, f"{where}[{index}]")
        records.append(
            VenueRecord(
                code=as_str(require(entry, "code"), f"{where}[{index}].code"),
                simulator_type=as_str(
                    require(entry, "simulator_type"), f"{where}[{index}].simulator_type"
                ),
                simulator_description=as_str(
                    require(entry, "simulator_description"),
                    f"{where}[{index}].simulator_description",
                ),
            )
        )
    return tuple(records)


def _optional_text(value: Any, where: str) -> str | None:
    return None if value is None else as_str(value, where)


def _host_algorithms(payload: Mapping[str, Any], where: str) -> tuple[str, ...]:
    """The algorithms a session's host works orders by, written only where there is one."""

    if "host_algorithms" not in payload:
        return ()
    at = f"{where}.host_algorithms"
    names = tuple(as_str(name, at) for name in as_sequence(payload["host_algorithms"], at))
    if not names or names != tuple(sorted(set(names))) or not all(name.strip() for name in names):
        raise StateDecodeError(f"{at} is written in order, each name once, got {names!r}.")
    return names


def _rest_remainder(value: Any, where: str) -> RestRemainder | None:
    """A declared resting remainder, or ``None`` for the default cancel (ADR-0060)."""

    if value is None:
        return None
    payload = as_mapping(value, where)
    events = payload.get("events")
    seconds = payload.get("seconds")
    try:
        return RestRemainder(
            events=None if events is None else as_int(events, f"{where}.events"),
            seconds=None if seconds is None else as_float(seconds, f"{where}.seconds"),
        )
    except ExecutionValidationError as refusal:
        raise StateDecodeError(f"{where}: {refusal}") from refusal


def _latency_pricing(value: Any, where: str) -> LatencyPricing:
    """A declared latency pricing, or the default ``STAMP`` when none is written (ADR-0060)."""

    if value is None:
        return LatencyPricing.STAMP
    text = as_str(value, where)
    try:
        return LatencyPricing(text)
    except ValueError as exc:
        raise StateDecodeError(
            f"{where} must be one of {[pricing.value for pricing in LatencyPricing]}, got {text!r}."
        ) from exc


def _retention(value: Any, where: str) -> RetentionPolicy:
    payload = as_mapping(value, where)
    bounds: dict[str, int | None] = {}
    for name in ("market_history", "steps", "audit_events", "results"):
        bound = require(payload, name)
        bounds[name] = None if bound is None else as_int(bound, f"{where}.{name}")
    if "refusals" in payload:  # written only when it is stated (v4.5, V45-F98)
        bounds["refusals"] = as_int(payload["refusals"], f"{where}.refusals")
    # Written only when true (v4.3, ADR-0055): absent is every earlier policy's False.
    keep_equity = payload.get("keep_equity", False)
    if not isinstance(keep_equity, bool):
        raise StateDecodeError(f"{where}.keep_equity is {keep_equity!r}; it must be a boolean.")
    try:
        return RetentionPolicy(**bounds, keep_equity=keep_equity)
    except AlphaLabError as error:
        raise StateDecodeError(f"{where}: {error}") from error


def _dropped(value: Any) -> dict[str, int]:
    """The non-zero dropped counts of the retained logs, each a log this envelope names."""

    payload = as_mapping(value, "dropped")
    counts: dict[str, int] = {}
    for path, count in payload.items():
        if path not in RETAINED_LOGS and path != _REFUSALS:
            raise StateDecodeError(
                f"dropped names {path!r}, which is not a log a retention policy trims; it "
                f"names one of {[*RETAINED_LOGS, _REFUSALS]}."
            )
        number = as_int(count, f"dropped.{path}")
        if number < 1:
            raise StateDecodeError(
                f"dropped.{path} is {number}; only a positive count of dropped entries is written."
            )
        counts[path] = number
    return counts


def _fill_timing(value: Any, where: str) -> FillTiming:
    text = as_str(value, where)
    try:
        return FillTiming(text)
    except ValueError as exc:
        raise StateDecodeError(
            f"{where} must be one of {[timing.value for timing in FillTiming]}, got {text!r}."
        ) from exc


def _strategy_state_record(value: Any, where: str) -> StrategyStateRecord:
    """Decode one declared state: the strategy's payload, and its own version.

    ``payload`` is required to be present and is taken exactly as written --
    this module does not decode it, because only the strategy knows what it
    means. ``version`` is validated as an integer, because this module does
    carry it and a non-integer version is a malformed payload rather than a
    strategy's business.
    """

    payload = as_mapping(value, where)
    return StrategyStateRecord(
        payload=require(payload, "payload"),
        version=as_int(require(payload, "version"), f"{where}.version"),
    )


def _recorded_config(payload: Mapping[str, Any], where: str, version: int) -> Any:
    """A strategy's configuration: with its types, or as JSON reads it."""

    if _TYPED_CONFIG not in payload:
        return require(payload, "config")
    if version < _TYPED_CONFIGURATION_INTRODUCED_AT:
        raise StateDecodeError(
            f"{where} declares schema version {version} and carries {_TYPED_CONFIG!r}, which was "
            f"introduced at version {_TYPED_CONFIGURATION_INTRODUCED_AT}."
        )
    if "config" in payload:
        raise StateDecodeError(
            f"{where} carries both 'config' and {_TYPED_CONFIG!r}; a strategy has one "
            "configuration, and which is it cannot be told."
        )
    try:
        return TypedConfiguration.from_primitives(payload[_TYPED_CONFIG])
    except StrategyConfigurationError as refused:
        raise StateDecodeError(f"{where}.{_TYPED_CONFIG}: {refused}") from refused


def _strategy_record(value: Any, where: str, version: int) -> StrategyRecord:
    """Decode one strategy record, at the envelope version that carried it.

    ``version`` decides whether ``state`` is expected at all: a schema-1 payload
    has no such field and must not carry one, and a schema-2 payload must always
    have it -- present and ``null`` for a strategy that declared none. That is
    ``require``'s existing rule, that a missing field is never filled in with a
    default, applied to the one field whose absence means something.
    """

    payload = as_mapping(value, where)
    # Compared with the version that introduced ``state``, not with the current
    # one. Until v3.10 this read ``version < PIPELINE_SNAPSHOT_SCHEMA``, which was
    # right while the constant was 2 and wrong from v2.17, when it became 3: a
    # genuine version-2 payload -- which always carries ``state`` -- was then
    # refused as malformed, and one missing it read as "never asked".
    if version < _STATE_INTRODUCED_AT:
        if "state" in payload:
            raise StateDecodeError(
                f"{where} declares schema version {version} and carries 'state', "
                f"which was introduced at version {_STATE_INTRODUCED_AT}. A "
                "payload that says it predates a field and then carries it is "
                "malformed; it is not read as the later version."
            )
        state: StrategyStateRecord | _NotAsked | None = NOT_ASKED
    else:
        raw = require(payload, "state")
        state = None if raw is None else _strategy_state_record(raw, f"{where}.state")

    return StrategyRecord(
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        status=as_named_enum(StrategyStatus, require(payload, "status"), f"{where}.status"),
        config=_recorded_config(payload, where, version),
        subscriptions=tuple(
            as_str(item, f"{where}.subscriptions[{index}]")
            for index, item in enumerate(
                as_sequence(require(payload, "subscriptions"), f"{where}.subscriptions")
            )
        ),
        last_error=as_optional_str(require(payload, "last_error"), f"{where}.last_error"),
        instance_type=as_str(require(payload, "instance_type"), f"{where}.instance_type"),
        state=state,
        started=as_bool(require(payload, "started"), f"{where}.started"),
    )


def _market(value: Any) -> MarketRecord:
    where = "market"
    payload = as_mapping(value, where)

    def log(key: str) -> tuple[MarketEventRecord, ...]:
        return tuple(
            MarketEventRecord(
                *_event(
                    item,
                    f"{where}.{key}[{index}]",
                    _MARKET_EVENTS,
                    "market",
                    _MARKET_FIELDS,
                )
            )
            for index, item in enumerate(as_sequence(require(payload, key), f"{where}.{key}"))
        )

    return MarketRecord(
        latest_quotes=_mapping_of(
            require(payload, "latest_quotes"), f"{where}.latest_quotes", _quote
        ),
        latest_books=_mapping_of(require(payload, "latest_books"), f"{where}.latest_books", _book),
        latest_ticks=_mapping_of(require(payload, "latest_ticks"), f"{where}.latest_ticks", _tick),
        latest_bars=_mapping_of(require(payload, "latest_bars"), f"{where}.latest_bars", _bar),
        history=log("history"),
        events=log("events"),
        auctions=_delivered_auctions(payload.get("auctions", {}), f"{where}.auctions"),
        controls=_delivered_controls(payload.get("controls", ()), f"{where}.controls"),
        depth_orders=_depth_orders(payload.get("depth_orders", {}), f"{where}.depth_orders"),
    )


def _depth_orders(value: Any, where: str) -> dict[str, dict[str, RestingOrder]]:
    """An L3 feed's resting orders, by asset and order id (ADR-0070); none when absent."""

    def order(item: Any, at: str) -> RestingOrder:
        inner = as_mapping(item, at)
        side = as_str(require(inner, "side"), f"{at}.side")
        try:
            book_side = BookSide(side)
        except ValueError:
            raise StateDecodeError(f"{at}.side: {side!r} is not a side of a book.") from None
        return RestingOrder(
            book_side,
            as_decimal(require(inner, "price"), f"{at}.price"),
            as_decimal(require(inner, "size"), f"{at}.size"),
        )

    return {
        as_str(asset, f"{where} key"): {
            as_str(order_id, f"{where}.{asset} key"): order(item, f"{where}.{asset}.{order_id}")
            for order_id, item in as_mapping(orders, f"{where}.{asset}").items()
        }
        for asset, orders in as_mapping(value, where).items()
    }


def _delivered_controls(value: Any, where: str) -> tuple[DeliveredControl, ...]:
    """Controls announced during the run (FUT-044); a payload written before records none."""

    try:
        return delivered_controls_from_primitives(as_sequence(value, where))
    except InstrumentInputError as refused:
        raise StateDecodeError(f"{where}: {refused}") from refused


def _delivered_auctions(value: Any, where: str) -> dict[str, tuple[DeliveredAuction, ...]]:
    try:
        return delivered_from_primitives(as_mapping(value, where))
    except InstrumentInputError as refused:
        raise StateDecodeError(f"{where}: {refused}") from refused


def _risk(value: Any) -> RiskRecord:
    where = "risk"
    payload = as_mapping(value, where)
    return RiskRecord(
        active_limits=_risk_limits(require(payload, "active_limits"), f"{where}.active_limits"),
        margin=_margin(require(payload, "margin"), f"{where}.margin"),
        exposure=_exposure(require(payload, "exposure"), f"{where}.exposure"),
        cash=as_decimal(require(payload, "cash"), f"{where}.cash"),
        buying_power=as_decimal(require(payload, "buying_power"), f"{where}.buying_power"),
        peak_nav=as_decimal(require(payload, "peak_nav"), f"{where}.peak_nav"),
        current_nav=as_decimal(require(payload, "current_nav"), f"{where}.current_nav"),
        daily_loss=as_decimal(require(payload, "daily_loss"), f"{where}.daily_loss"),
        history=_sequence_of(require(payload, "history"), f"{where}.history", _decision),
        events=tuple(
            RiskEventRecord(
                *_event(item, f"{where}.events[{index}]", _RISK_EVENTS, "risk", _RISK_FIELDS)
            )
            for index, item in enumerate(as_sequence(require(payload, "events"), f"{where}.events"))
        ),
        trading_day=as_optional_str(require(payload, "trading_day"), f"{where}.trading_day"),
        day_start_nav=_optional_decimal(
            require(payload, "day_start_nav"), f"{where}.day_start_nav"
        ),
        surfaces=_surfaces(payload.get("surfaces", {}), f"{where}.surfaces"),
        instant_open=as_bool(payload.get("instant_open", False), f"{where}.instant_open"),
    )


def _annotated(oms: OMSSnapshot) -> OMSSnapshot:
    """The OMS's orders, each annotation the run reads back as a number held to being one.

    The run writes an order's latency, its rest, its package's first instant
    and its buy-in into the order's metadata as text, and reads each back as an
    instant or a count. The OMS keeps metadata as text it does not read, so the
    run's decoder checks what the run will read: a corrupt annotation is refused
    here rather than followed as an instant no time reaches (v4.4, V44-F09). A
    migration restates each instant among them, as it does every other the run
    recorded (ADR-0092).
    """

    orders = []
    for order in oms.orders:
        metadata = order.metadata
        for key in INSTANT_ANNOTATIONS:
            text = metadata.get(key)
            if text is None:
                continue
            try:
                number = read_instant(text)
            except (TypeError, ValueError):
                number = math.nan
            if not math.isfinite(number):
                raise StateDecodeError(
                    f"oms order {order.order_id}'s {key} is not a finite instant: {text!r}"
                )
            if restated():
                metadata = {**metadata, key: repr(stated_instant(number))}
        for key in COUNT_ANNOTATIONS:
            text = metadata.get(key)
            if text is not None and not (isinstance(text, str) and text.isdecimal()):
                raise StateDecodeError(
                    f"oms order {order.order_id}'s {key} is not a count: {text!r}"
                )
        for key in DUE_ANNOTATIONS:
            text = metadata.get(key)
            if text not in (None, _DUE):
                raise StateDecodeError(
                    f"oms order {order.order_id}'s {key} is neither due nor over: {text!r}"
                )
        if any(key in metadata for key in _OF_A_SET):
            _require_alternative(order.order_id, metadata)
        orders.append(replace(order, metadata=metadata) if restated() else order)
    return replace(oms, orders=tuple(orders)) if restated() else oms


#: An order's notes of the set of alternatives it is one of.
_OF_A_SET: Final = (_ONE_OF, _ONE_OF_BY, _ASKED_FOR, _SET_FILLED, _TAKEN_THERE)


def _require_alternative(order_id: OrderId, metadata: Mapping[str, Any]) -> None:
    """Hold an order's notes of its set of alternatives to ones the run can read (ADR-0099)."""

    named = (metadata.get(_ONE_OF), metadata.get(_ONE_OF_BY))
    if not all(isinstance(each, str) and each for each in named):
        raise StateDecodeError(
            f"oms order {order_id} is one of {named[0]!r} for strategy {named[1]!r}: a set of "
            "alternatives has a name and a strategy."
        )
    for key in (_ASKED_FOR, _TAKEN_THERE, _SET_FILLED):
        if key not in metadata:
            continue
        quantity = as_decimal(metadata[key], f"oms order {order_id}'s {key}")
        # How far the position moved has a sign. What a venue is asked for is something.
        least = quantity if key == _SET_FILLED else Decimal(0)
        if quantity < least or (key == _ASKED_FOR and not quantity):
            raise StateDecodeError(f"oms order {order_id}'s {key} cannot be {metadata[key]!r}.")


def _number_text(value: Any, field: str, read: Callable[[str], float]) -> None:
    """Hold ``value`` to being a number written as its ``repr``: text ``read`` reads as finite."""

    text = as_str(value, field)
    try:
        number = read(text)
    except ValueError:
        raise StateDecodeError(f"{field} is not a number written as text: {value!r}") from None
    if not math.isfinite(number):
        raise StateDecodeError(f"{field} is not finite: {value!r}")


def _surfaces(value: Any, where: str) -> dict[str, tuple[ObservedSurface, ...]]:
    """The observed surfaces (FUT-039), each field checked as every other risk field is.

    Until v4.4 the payload went straight to the surfaces' reader, so a corrupt
    one raised a ``KeyError`` or a ``TypeError`` rather than this decoder's
    refusal (programme finding V44-F09).
    """

    payload = as_mapping(value, where)
    for underlying, items in payload.items():
        for index, item in enumerate(as_sequence(items, f"{where}[{underlying!r}]")):
            at = f"{where}[{underlying!r}][{index}]"
            entry = as_mapping(item, at)
            as_instant(require(entry, "timestamp"), f"{at}.timestamp")
            as_instant(require(entry, "known_at"), f"{at}.known_at")
            as_str(require(entry, "source"), f"{at}.source")
            as_str(require(entry, "version"), f"{at}.version")
            for k, point in enumerate(as_sequence(require(entry, "points"), f"{at}.points")):
                triple = as_sequence(point, f"{at}.points[{k}]")
                if len(triple) != 3:
                    raise StateDecodeError(
                        f"{at}.points[{k}] is a strike, an expiry and a volatility, got {point!r}"
                    )
                for part, read in zip(triple, (float, read_instant, float), strict=True):
                    _number_text(part, f"{at}.points[{k}]", read)
    try:
        return observed_from_primitives(payload)
    except RiskError as exc:
        raise StateDecodeError(f"{where}: {exc}") from exc


def _execution(value: Any) -> ExecutionRecord:
    where = "execution"
    payload = as_mapping(value, where)
    return ExecutionRecord(
        reports=_mapping_of(require(payload, "reports"), f"{where}.reports", _report),
        history=_sequence_of(require(payload, "history"), f"{where}.history", _report),
        events=tuple(
            ExecutionEventRecord(
                *_event(
                    item,
                    f"{where}.events[{index}]",
                    _EXECUTION_EVENTS,
                    "execution",
                    _EXECUTION_FIELDS,
                )
            )
            for index, item in enumerate(as_sequence(require(payload, "events"), f"{where}.events"))
        ),
        reopened=_mapping_of(payload.get("reopened", {}), f"{where}.reopened", _reopening),
        walked=(
            _mapping_of(payload["walked"], f"{where}.walked", _walked_book)
            if "walked" in payload
            else None
        ),
        taken=(
            _mapping_of(payload["taken"], f"{where}.taken", _taken_of_event)
            if "taken" in payload
            else None
        ),
        untold=_some_of(payload, "untold", where, _order_news),
        unsent=_some_of(payload, "unsent", where, _venue_ask),
        wakes=_some_of(payload, "wakes", where, _wake),
    )


def _some_of[T](
    payload: Mapping[str, Any], name: str, where: str, decode: Callable[[Any, str], T]
) -> tuple[T, ...]:
    """``name``'s items, a list written only when there are any."""

    if name not in payload:
        return ()
    items: tuple[T, ...] = _sequence_of(payload[name], f"{where}.{name}", decode)
    if not items:
        raise StateDecodeError(f"{where}.{name} is written only when there is any, and is empty.")
    return items


def _taken_of_event(value: Any, where: str) -> TakenOfEvent:
    payload = as_mapping(value, where)
    bought, sold = (as_decimal(require(payload, n), f"{where}.{n}") for n in ("bought", "sold"))
    if bought < 0 or sold < 0:
        raise StateDecodeError(f"{where} says less than nothing was taken: {bought}, {sold}.")
    return TakenOfEvent(bought, sold)


def _walked_book(value: Any, where: str) -> WalkedBook:
    payload = as_mapping(value, where)
    return WalkedBook(
        _taken_of(require(payload, "bids"), f"{where}.bids", highest_first=True),
        _taken_of(require(payload, "asks"), f"{where}.asks", highest_first=False),
        as_bool(require(payload, "stands"), f"{where}.stands"),
    )


def _taken_of(value: Any, where: str, *, highest_first: bool) -> tuple[LevelFill, ...]:
    """What a run took of one side of a book: a positive size at each price, best price first."""

    fills: list[LevelFill] = []
    for index, item in enumerate(as_sequence(value, where)):
        at = f"{where}[{index}]"
        payload = as_mapping(item, at)
        fill = LevelFill(
            as_decimal(require(payload, "price"), f"{at}.price"),
            as_decimal(require(payload, "quantity"), f"{at}.quantity"),
        )
        if not fill.quantity > 0:
            raise StateDecodeError(f"{at}.quantity is not above zero: {fill.quantity}")
        if fills:
            before = fills[-1].price
            if not (fill.price < before if highest_first else fill.price > before):
                raise StateDecodeError(
                    f"{at}.price is {fill.price} after {before}: a side's prices are best first."
                )
        fills.append(fill)
    return tuple(fills)


def _analytics(value: Any) -> AnalyticsRecord:
    where = "analytics"
    payload = as_mapping(value, where)
    return AnalyticsRecord(
        reports=_sequence_of(require(payload, "reports"), f"{where}.reports", _performance),
        events=tuple(
            AnalyticsEventRecord(
                *_event(
                    item,
                    f"{where}.events[{index}]",
                    _ANALYTICS_EVENTS,
                    "analytics",
                    _ANALYTICS_FIELDS,
                )
            )
            for index, item in enumerate(as_sequence(require(payload, "events"), f"{where}.events"))
        ),
    )


def _order_news(value: Any, where: str) -> OrderNews:
    payload = as_mapping(value, where)
    contributions: tuple[StrategyContribution, ...] = _sequence_of(
        require(payload, "contributions"), f"{where}.contributions", _contribution
    )
    if not contributions:
        raise StateDecodeError(f"{where} is news of an order nobody asked for.")
    breached = _some_of(payload, "breached", where, _limit_passed)
    if breached and not require(payload, "refused"):
        raise StateDecodeError(f"{where} names limits, and is of no request refused.")
    crossed: tuple[str, Decimal] | None = None
    if "crossed" in payload:
        parts = as_sequence(payload["crossed"], f"{where}.crossed")
        if len(parts) != 2:
            raise StateDecodeError(f"{where}.crossed is an instrument and a price.")
        crossed = as_str(parts[0], f"{where}.crossed"), as_decimal(parts[1], f"{where}.crossed")
    return OrderNews(
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        contributions=contributions,
        execution_id=as_str(require(payload, "execution_id"), f"{where}.execution_id"),
        child_id=as_str(require(payload, "child_id"), f"{where}.child_id"),
        reason=as_str(require(payload, "reason"), f"{where}.reason"),
        refused=as_str(require(payload, "refused"), f"{where}.refused"),
        breached=breached,
        crossed=crossed,
    )


def _limit_passed(value: Any, where: str) -> tuple[str, Decimal, Decimal]:
    parts = as_sequence(value, where)
    if len(parts) != 3:
        raise StateDecodeError(f"{where} is a rule, what it came to and what is allowed.")
    rule, came, allowed = parts
    return as_str(rule, where), as_decimal(came, where), as_decimal(allowed, where)


def _wake(value: Any, where: str) -> Wake:
    payload = as_mapping(value, where)
    return Wake(
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        name=as_str(require(payload, "name"), f"{where}.name"),
        at=as_instant(require(payload, "at"), f"{where}.at"),
    )


def _venue_ask(value: Any, where: str) -> VenueAsk:
    payload = as_mapping(value, where)
    quantity = as_optional_decimal(require(payload, "quantity"), f"{where}.quantity")
    limit_price = as_optional_decimal(require(payload, "limit_price"), f"{where}.limit_price")
    if limit_price is not None and quantity is None:
        raise StateDecodeError(f"{where} asks for an order to be withdrawn, and for a limit.")
    if quantity is not None and not (quantity.is_finite() and quantity > 0):
        raise StateDecodeError(f"{where}.quantity is not one an order can have: {quantity}")
    return VenueAsk(
        order_id=as_str(require(payload, "order_id"), f"{where}.order_id"),
        strategy_id=as_str(require(payload, "strategy_id"), f"{where}.strategy_id"),
        asked_at=as_instant(require(payload, "asked_at"), f"{where}.asked_at"),
        quantity=quantity,
        limit_price=limit_price,
    )


def _require_known_news(snapshot: PipelineSnapshot) -> None:
    """Hold what is still to be told, sent and given to what the run holds and the order due."""

    execution = snapshot.execution
    strategies = {record.strategy_id for record in snapshot.strategy} if execution.wakes else set()
    for index, wake in enumerate(execution.wakes):
        if wake.strategy_id not in strategies:
            raise StateDecodeError(
                f"execution.wakes[{index}] is for {wake.strategy_id}, a strategy the run does not "
                "hold."
            )
        if index and wake.at < execution.wakes[index - 1].at:
            raise StateDecodeError(f"execution.wakes[{index}] is due before the one ahead of it.")
    if not (execution.untold or execution.unsent):
        return
    orders = {str(order.order_id.value) for order in snapshot.oms.orders}
    for index, each in enumerate(execution.untold):
        where = f"execution.untold[{index}]"
        if (each.order_id in orders) is bool(each.refused):
            of = "a request refused" if each.refused else "an order"
            held = "holds" if each.refused else "does not hold"
            raise StateDecodeError(f"{where} is of {of}, and the run {held} order {each.order_id}.")
        if each.execution_id and each.execution_id not in execution.reports:
            raise StateDecodeError(f"{where} is of a fill the run has not booked.")
    for index, ask in enumerate(execution.unsent):
        if ask.order_id not in orders:
            raise StateDecodeError(
                f"execution.unsent[{index}] is of an order the run does not hold."
            )


def from_primitives(payload: Mapping[str, Any]) -> PipelineSnapshot:
    """Decode a JSON-decoded snapshot payload back into :class:`PipelineSnapshot`.

    Nested payloads are decoded by the module that owns them, so an OMS payload
    is validated against ``OMS_SNAPSHOT_SCHEMA`` and a portfolio payload against
    ``PORTFOLIO_SNAPSHOT_SCHEMA`` -- their errors reach the caller as their own,
    not flattened into an opaque pipeline failure.

    Raises:
        StateDecodeError: If the payload is not an object, declares no schema
            version or one this build does not read, is missing a field, or holds
            a value of the wrong type. The message names the field.
    """

    return _decoded(payload)


def _decoded(payload: Mapping[str, Any], *, merged: bool = False) -> PipelineSnapshot:
    """:func:`from_primitives`; ``merged`` for a payload a chain of checkpoints was put into."""

    payload = as_mapping(payload, "pipeline snapshot")
    payload, version = PIPELINE_SCHEMA_HISTORY.read(payload)
    config = _config(require(payload, "config"))
    execution = _execution(require(payload, "execution"))

    snapshot = PipelineSnapshot(
        config=config,
        market=_market(require(payload, "market")),
        strategy=tuple(
            _strategy_record(item, f"strategy[{index}]", version)
            for index, item in enumerate(as_sequence(require(payload, "strategy"), "strategy"))
        ),
        strategy_events=tuple(
            StrategyEventRecord(
                *_event(
                    item,
                    f"strategy_events[{index}]",
                    _STRATEGY_EVENTS,
                    "strategy",
                    _STRATEGY_FIELDS,
                )
            )
            for index, item in enumerate(
                as_sequence(require(payload, "strategy_events"), "strategy_events")
            )
        ),
        allocation=allocation_decoded(
            as_mapping(require(payload, "allocation"), "allocation"), merged=merged
        ),
        risk=_risk(require(payload, "risk")),
        oms=_annotated(oms_decoded(as_mapping(require(payload, "oms"), "oms"), merged=merged)),
        execution=execution,
        portfolio=portfolio_decoded(
            as_mapping(require(payload, "portfolio"), "portfolio"), merged=merged
        ),
        analytics=_analytics(require(payload, "analytics")),
        market_prices=as_decimal_mapping(require(payload, "market_prices"), "market_prices"),
        fills=_sequence_of(require(payload, "fills"), "fills", _fill),
        trades=_sequence_of(require(payload, "trades"), "trades", _trade),
        trade_records=_sequence_of(
            require(payload, "trade_records"), "trade_records", _trade_record
        ),
        portfolio_snapshots=_sequence_of(
            require(payload, "portfolio_snapshots"), "portfolio_snapshots", _equity_point
        ),
        unpriced_assets=_mapping_of(
            require(payload, "unpriced_assets"), "unpriced_assets", _unpriced
        ),
        id_position=_id_position(require(payload, "id_position")),
        dropped=_dropped(require(payload, "dropped")),
    )
    _require_known_news(snapshot)
    counted = _counted(snapshot)
    written = _written_version(snapshot, counted)
    # One state has one payload: version 9 is written when, and only when, the run
    # declares one of M8's execution options (ADR-0060), and version 10 when its
    # account states how its forwards are valued or margined (ADR-0084, ADR-0085),
    # its fill policy walks the book (ADR-0086), an instant of its own is counted in
    # nanoseconds (ADR-0092), a strategy's settings keep their types (ADR-0093) or its
    # identifiers are minted on a branch of their stream (ADR-0094), and version 11 when
    # its reports do not say what it took of what an instrument last showed (v4.5), or it
    # holds an instrument's own limit, a delivered control v4.5 added (ADR-0105), a venue's
    # week that changes (ADR-0107) or a timer still to be given (ADR-0109).
    require_written_version(
        _SUBSYSTEM,
        version,
        written,
        current=PIPELINE_SNAPSHOT_SCHEMA,
        earliest=_UNDECLARED,
        counted=counted,
        subject="its configuration",
        merged=merged,
        counts_from=_NEEDS_V44,
    )
    return replace(snapshot, schema_version=written)
