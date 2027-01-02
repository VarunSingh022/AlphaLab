"""The names a snapshot writes are part of its format, and are pinned here (ledger PER-004).

Three kinds of name reach a payload, and none of them is free to change:

* **A plain ``Enum`` member** is written as ``ClassName.MEMBER``
  (``"StrategyStatus.RUNNING"``), and :func:`~alphalab.persistence.decode.as_named_enum`
  reads only that form. Renaming the class, or a member, makes every payload
  already written unreadable -- v3.13's ``LifecycleState`` -> ``StrategyStatus``
  (ledger API-001) is exactly that change, made with pipeline schema 6 -> 7 to
  rewrite it.
* **A ``StrEnum`` member** is written as its value (``"market"``), so its values
  are the format and its names are not.
* **An event** in a persisted log is tagged with its class name
  (``"OrderSubmitted"``), and each decoder resolves the tag through a fixed
  table.

The tables below are every such name as v3.13 writes it. A test failing here is
not a test to update by itself: renaming something it lists needs a schema step
that rewrites what earlier releases wrote (``SchemaHistory`` in
:mod:`alphalab.persistence.upgrade`), and the golden payloads under
``tests/fixtures/snapshots/`` are the evidence that step works. Adding a member
or an event is additive -- extend the table.
"""

from __future__ import annotations

import ast
import importlib
from enum import Enum, IntEnum, StrEnum
from pathlib import Path

import pytest

from alphalab.broker.snapshot import BrokerSnapshotDecodeError

ROOT = Path(__file__).resolve().parents[2]

#: Every plain enum a decoder reads, by where it is defined: its member names.
NAMED: dict[str, tuple[str, ...]] = {
    # v4.2.0 (ledger FUT-020): what a venue does with an order beyond its band.
    "alphalab.instrument.controls.BandAction": ("REFUSE", "CAP"),
    # v4.5 (V45-F26): where a venue lets a short sale be offered.
    "alphalab.instrument.controls.ShortSalePrice": ("ABOVE_BID", "AT_ASK"),
    # v4.5 (V45-F16): a network's layers, in the bytes it is filed by.
    "alphalab.deep_learning.activations.ActivationType": ("LINEAR", "RELU", "SIGMOID", "TANH"),
    # Phase 4 (FUT-033): a halt's computed uncross, by its tie-break and priority.
    "alphalab.instrument.controls.AuctionTieBreak": ("HIGHEST", "LOWEST", "NEAREST_REFERENCE"),
    "alphalab.instrument.controls.AuctionPriority": ("PUBLISHED_FIRST", "PRO_RATA"),
    # Phase 3 (FUT-026): a repriced option's carry, by name, in a margin model.
    "alphalab.options.carry.CarryKind": ("DIVIDEND_YIELD", "FOREIGN_RATE", "FUTURES"),
    # v4.2.0 (ledger FUT-018): an instrument's borrow terms, by their day count.
    # v4.3.0 (plan N21, GAP-36): the world's day counts, appended -- every name
    # an earlier release wrote reads back unchanged.
    "alphalab.conventions.daycount.DayCount": (
        "ACT_365_FIXED",
        "ACT_360",
        "THIRTY_360_US",
        "THIRTY_E_360",
        "THIRTY_E_360_ISDA",
        "ACT_ACT_ISDA",
        "ACT_ACT_ICMA",
        "ACT_365_LEAP",
        "NO_LEAP_365",
        "BUSINESS_252",
    ),
    # v4.2.0 (ledger FUT-017): an instrument's margin terms, by their basis.
    "alphalab.instrument.margin.MarginBasis": ("VALUE_RATE", "PER_CONTRACT"),
    # v4.3.0 (ADR-0059): a historical universe's changes, by their kind.
    "alphalab.instrument.membership.MembershipKind": ("ADDITION", "REMOVAL", "DELISTING"),
    # v4.3.0 (WS-25, GAP-47): an incremental feature evaluator's restore reads its
    # definition's kind to rebuild what it keeps, and the captured state names the
    # definition by its feature version, a digest over the kind's name: a renamed
    # member leaves every captured evaluator unrestorable.
    "alphalab.factor_library.definition.FeatureKind": (
        "RETURN",
        "LOG_RETURN",
        "ROLLING_MEAN",
        "ROLLING_STD",
        "ROLLING_MIN",
        "ROLLING_MAX",
        "ROLLING_SUM",
        "EXPONENTIAL_MEAN",
        "REALIZED_VOLATILITY",
        "MOMENTUM",
        "MEAN_REVERSION",
        "ROLLING_ZSCORE",
        "ROLLING_RATIO",
        "VOLATILITY_REGIME",
        "TIME_OF_DAY",
        "DAY_OF_WEEK",
        "CROSS_SECTIONAL_RANK",
        "CROSS_SECTIONAL_ZSCORE",
        "CROSS_SECTIONAL_DEMEAN",
    ),
    # v4.1.1 (ledger FUT-013), found by the v4.2.0 scanner, which reads
    # terms_from_primitives: an option's declared terms, by name.
    "alphalab.options.enums.ExerciseStyle": ("AMERICAN", "EUROPEAN", "BERMUDAN"),
    "alphalab.options.enums.OptionType": ("CALL", "PUT"),
    "alphalab.options.expiration.SettlementStyle": ("PHYSICAL", "CASH"),
    # v4.3.0 (ADR-0067): an FX deal's declared terms, by name -- its kind and,
    # for a tenor, the business-day convention its value date lands by.
    "alphalab.instrument.terms.FxKind": ("SPOT", "FORWARD", "NDF"),
    # v4.3.0 (ADR-0065): a linker's declared terms, by how its reference index is read.
    "alphalab.rates.terms.Indexation": ("MONTHLY", "DAILY_INTERPOLATED"),
    # v4.4.0 (ADR-0090): where a document's rounding sends a tie.
    "alphalab.conventions.rounding.Ties": ("UP", "AWAY_FROM_ZERO", "EVEN"),
    # v4.4.0 (ADR-0083, LIM-014): what a total return swap resets, how a note's
    # basket is read, and which way and on what a note's barrier is watched.
    "alphalab.rates.terms.TotalReturnReset": ("NONE", "FUNDING", "UNITS"),
    "alphalab.rates.terms.BasketPerformance": ("WORST_OF", "BEST_OF", "WEIGHTED"),
    "alphalab.rates.terms.BarrierDirection": ("DOWN", "UP"),
    "alphalab.rates.terms.BarrierObservation": ("CONTINUOUS", "DAILY_CLOSE"),
    # v4.5.0 (ADR-0113): where a leg's broken period is, what of a swap's notionals changes
    # hands, and which side of its strike a rate option pays.
    "alphalab.rates.schedule.StubPlacement": (
        "SHORT_FIRST",
        "LONG_FIRST",
        "SHORT_LAST",
        "LONG_LAST",
    ),
    "alphalab.rates.terms.PrincipalExchange": ("NONE", "FINAL", "INITIAL_AND_FINAL"),
    "alphalab.rates.terms.RateOption": ("CAP", "FLOOR"),
    "alphalab.conventions.business_days.BusinessDayConvention": (
        "FOLLOWING",
        "MODIFIED_FOLLOWING",
        "PRECEDING",
        "UNADJUSTED",
    ),
    # v4.2.0 (ledger FUT-015): an instrument's settlement rule, by its basis.
    "alphalab.conventions.settlement.SettlementBasis": (
        "TRADE_DATE",
        "TRADING_DAYS",
        "CALENDAR_DAYS",
    ),
    "alphalab.broker.order.BrokerOrderStatus": ("PENDING_SUBMIT", "SUBMITTED", "PENDING_CANCEL"),
    "alphalab.broker.reconciliation.ExecutionOutcome": (
        "APPLIED",
        "DUPLICATE",
        "UNKNOWN_ORDER",
        "TERMINAL_ORDER",
        "OVERFILL",
        "INVALID",
    ),
    "alphalab.broker.state.ConnectionStatus": (
        "DISCONNECTED",
        "CONNECTING",
        "CONNECTED",
        "RECONNECTING",
        "FAILED",
    ),
    "alphalab.execution.fill.FillStatus": (
        "FULL_FILL",
        "PARTIAL_FILL",
        "NO_FILL",
        "REJECTED",
        "EXPIRED",
    ),
    "alphalab.experiment_tracking.tracker.RunStatus": ("RUNNING", "COMPLETED", "FAILED"),
    # v4.3 (ADR-0073 section 8): EXPERIMENT appended; no earlier name moved.
    "alphalab.lifecycle.evidence.ValidationMethod": (
        "BACKTEST",
        "RESEARCH",
        "EXTERNAL",
        "STUDY",
        "EXPERIMENT",
    ),
    "alphalab.market.source.OrderingGuarantee": ("CHRONOLOGICAL", "UNORDERED"),
    "alphalab.model_registry.registry.ModelStage": ("NONE", "STAGING", "PRODUCTION", "ARCHIVED"),
    "alphalab.portfolio.fx_feed.FxFeedOutcome": ("APPLIED", "DUPLICATE", "SUPERSEDED"),
    "alphalab.portfolio.types.TransactionType": (
        "BUY",
        "SELL",
        "DIVIDEND",
        "DEPOSIT",
        "WITHDRAWAL",
        "FEE",
        "INTEREST",
        "TRANSFER",
        "VARIATION_MARGIN",
        "FUNDING",
        # v4.2.0 (FUT-021): an exchange's cash part and cash in lieu.
        "EXCHANGE",
        # Phase 3 (FUT-023): a day's interest or fee accrued, not yet posted.
        "ACCRUAL",
        # v4.3.0 (ADR-0067): one currency's leg of an FX deal.
        "FX_LEG",
        # v4.4 (ADR-0085): cash posted as margin with an FX dealer, or returned.
        "COLLATERAL",
        # v4.5 (ADR-0113): a notional a swap exchanged, or the part of one it returned.
        "PRINCIPAL",
    ),
    "alphalab.runtime.execution_pipeline.ExecutionRouting": (
        "SIMULATED",
        "EXTERNAL",
        "ALGORITHMIC",
        "NAMED",
    ),
    "alphalab.runtime.execution_pipeline.UnpricedReason": (
        "NO_PRICE_OBSERVED",
        "NOT_REGISTERED",
        "REGISTERED_BUT_UNPRICED",
    ),
    # v4.3 (ADR-0063 section 6): a rebalancing strategy's declared state writes
    # each rebalance's construction status and cardinality outcome.
    "alphalab.portfolio_optimizer.construction.CardinalityOutcome": (
        "WITHIN",
        "RESTRICTED",
        "UNRESOLVED",
    ),
    "alphalab.portfolio_optimizer.construction.ConstructionStatus": (
        "OPTIMAL",
        "INFEASIBLE",
        "ITERATION_LIMIT",
        "NUMERICAL_FAILURE",
    ),
    # v4.1 (ledger FUT-001): a paused replay's cursor is written with its status.
    "alphalab.replay.state.ReplayStatus": ("READY", "RUNNING", "PAUSED", "STOPPED", "COMPLETED"),
    "alphalab.runtime.run.ExecutionMode": ("BACKTEST", "REPLAY", "PAPER", "LIVE"),
    # v4.4 (FUT-047): restored from whether a run snapshot carries a binding.
    "alphalab.runtime.schedule_check.ScheduleRecording": ("BESIDE", "IN_RECORD"),
    "alphalab.strategy.state.StrategyStatus": (
        "CREATED",
        "CONFIGURED",
        "INITIALIZED",
        "SUBSCRIBED",
        "RUNNING",
        "PAUSED",
        "STOPPING",
        "STOPPED",
        "FAILED",
        "DISPOSED",
    ),
}

#: Every enum written by value that a decoder reads: its values.
VALUES: dict[str, tuple[str, ...]] = {
    # v4.5 (V45-F16): what a network is trained to say.
    "alphalab.deep_learning.models.NetworkTask": ("regression", "classification"),
    # v4.3 (ADR-0070): an L3 feed's resting order's side, written only when a
    # run's books were built from orders.
    "alphalab.market.depth.BookSide": ("bid", "ask"),
    # v3.11 (ledger ACC-005), found by the v4.2.0 scanner, which reads
    # economics_from_primitives: how a position turns into cash.
    "alphalab.conventions.economics.SettlementModel": (
        "cash_equity",
        "futures_variation",
        "option_premium",
        "perpetual",
    ),
    # v4.1.1 (ledger FUT-009), found by the v4.2.0 scanner, which reads
    # book_from_primitives: a working algorithm's state and policies.
    "alphalab.execution.algorithms.AlgorithmStatus": (
        "working",
        "completed",
        "cancelled",
        "expired",
        "failed",
    ),
    "alphalab.execution.algorithms.IncompletePolicy": ("leave_unfilled", "complete_at_end"),
    "alphalab.execution.algorithms.MissingVolumePolicy": ("refuse", "time_weighted"),
    # v4.4 (FUT-048): a TWAP's or a VWAP's apportionment, written into its book
    # only when exact.
    "alphalab.execution.algorithms.Apportionment": ("rounded", "exact"),
    # v4.4 (ADR-0084): how an account values its forwards between quoted dates,
    # written only by an account that states it.
    "alphalab.portfolio.forwards.ForwardInterpolation": ("exact", "linear"),
    # v4.4 (ADR-0085): what offsets what under a margin agreement, and what follows
    # a call that is not paid, written only by an account that states one.
    "alphalab.portfolio.agreements.FxNetting": ("pair", "value_date"),
    "alphalab.portfolio.agreements.FxCloseOut": ("none", "reduce", "all"),
    "alphalab.analytics.report.Periodicity": ("DECLARED", "OBSERVED", "UNDEFINED", "ASSUMED"),
    "alphalab.common.order_terms.OrderType": ("market", "limit", "stop", "stop_limit"),
    "alphalab.common.order_terms.TimeInForce": (
        "day",
        "good_til_cancelled",
        "immediate_or_cancel",
        "fill_or_kill",
        "good_til_date",
        "at_the_opening",
        "at_the_close",
    ),
    # v4.1.1 added "bond" (ledger FUT-010) and "index" (FUT-013), last, so no
    # written value moved.
    "alphalab.core.enums.AssetType": (
        "equity",
        "future",
        "option",
        "forex",
        "crypto",
        "cash",
        "bond",
        "index",
        # v4.3.0 (ADR-0076): an ETF and an open-ended fund.
        "etf",
        "fund",
        # v4.3.0 (ADR-0065): a swap, an FRA and a repo, booked by their declared terms.
        "swap",
        "fra",
        "repo",
        # v4.3.0 (ADR-0066): a non-FX forward, settled at its delivery by its terms.
        "forward",
        # v4.4.0 (ADR-0079, FUT-055): a CDS, a TRS, a securities loan and a
        # structured note, each booked by its declared terms.
        "credit_default_swap",
        "total_return_swap",
        "securities_loan",
        "structured_note",
        # v4.5.0 (ADR-0128): a commodity owned outright.
        "commodity",
    ),
    # v4.5 (ADR-0127): when an account is held to its margin and its limits.
    "alphalab.runtime.execution_pipeline.JudgedAt": ("each_record", "whole_instant"),
    # v4.5 (ADR-0132): what becomes of what a failed strategy has.
    "alphalab.runtime.execution_pipeline.OnFailure": ("leave", "close"),
    # v4.5 (ADR-0138): what becomes of a package whose run's orders go to a venue.
    "alphalab.runtime.execution_pipeline.PackagesAtVenue": ("refused", "whole", "as_legs"),
    "alphalab.core.enums.OrderStatus": (
        "new",
        "pending",
        "accepted",
        "partially_filled",
        "filled",
        "cancel_pending",
        "cancelled",
        "rejected",
        "expired",
    ),
    "alphalab.core.enums.Side": ("buy", "sell"),
    "alphalab.data.feed.TradeAggressor": ("BUYER", "SELLER"),
    "alphalab.execution.policy.FillTiming": ("same_event", "next_event", "next_open"),
    # v4.3.0 (ADR-0060, plan WS-11): what a run's latency model does, which a
    # pipeline snapshot declaring it writes.
    "alphalab.execution.policy.LatencyPricing": ("stamp", "post_latency_event"),
    # v4.3.0 (ADR-0064, plan WS-08): a tree ensemble's loss, which every
    # captured model states and GradientBoostedTrees.restore reads back.
    "alphalab.ml.models.BoostingLoss": ("squared", "logistic"),
    "alphalab.risk.models.RiskSeverity": ("HIGH", "CRITICAL"),
}

#: Every persisted event log's tag table: the class names its decoder resolves.
EVENT_TAGS: dict[str, tuple[str, ...]] = {
    # v4.1 (ledger FUT-001): the lifecycle log of a paused replay's cursor.
    "alphalab.backtesting.replay_snapshot._EVENTS": (
        "ReplayAdvanced",
        "ReplayPaused",
        "ReplayResumed",
        "ReplayStarted",
    ),
    "alphalab.runtime.snapshot._MARKET_EVENTS": (
        "BarClosed",
        "BookUpdated",
        # v4.3 (ADR-0070): written only by a run fed depth records.
        "DepthReceived",
        "QuoteReceived",
        "SnapshotCreated",
        "TickReceived",
        "TradeReceived",
    ),
    "alphalab.runtime.snapshot._STRATEGY_EVENTS": (
        # Phase 3 (FUT-029): written only when a strategy's amend is refused.
        "AmendRefused",
        # v4.2.0: written only when a strategy's cancel leaves an order working.
        "CancelRefused",
        # v4.4 (ADR-0096): written only when a strategy asks to move capital it may not.
        "CapitalRefused",
        # v4.5 (ADR-0111): written only when a strategy's conversion is refused.
        "ConversionRefused",
        # Phase 3 (FUT-024): written only when a strategy elects in an action.
        "ElectionMade",
        # v4.2.0 (FUT-014): written only when a strategy's exercise is refused.
        "ExerciseRefused",
        "FillEvent",
        # Phase 4 (FUT-030): written only when an action records its holders.
        "HoldersRecorded",
        "LifecycleTransitioned",
        "OrderEvent",
        # v4.3 (ADR-0062): written only when a strategy's package is refused.
        "PackageRefused",
        # v4.5 (ADR-0109): written only when strategies answer each other without end.
        "PublishRefused",
        "SliceClosed",
        # Phase 5 (FUT-038): written only when an action's terms are corrected.
        "TermsAnnounced",
        "TimerEvent",
        # Phase 4 (FUT-030): written only when a strategy elects part of a holding.
        "UnitsElected",
    ),
    "alphalab.runtime.snapshot._RISK_EVENTS": (
        # v4.2.0 (ledger FUT-022): a recalled short bought in.
        "BuyIn",
        "BuyingPowerUpdated",
        "DrawdownTriggered",
        "ExposureUpdated",
        # v4.4 (ADR-0085): an FX dealer's call, what was paid and what was offset.
        "FxMarginCall",
        # v4.2.0 (ledger FUT-017): a margin call and the liquidation it placed.
        "MarginCall",
        "MarginUpdated",
        "RiskApproved",
        "RiskCheckStarted",
        "RiskRejected",
    ),
    "alphalab.runtime.snapshot._EXECUTION_EVENTS": (
        "ExecutionCompleted",
        "ExecutionExpired",
        "ExecutionPartiallyFilled",
        "ExecutionRejected",
        "ExecutionSubmitted",
    ),
    "alphalab.runtime.snapshot._ANALYTICS_EVENTS": ("ReportGenerated",),
    "alphalab.oms.snapshot._EVENT_TYPES": (
        "OrderAccepted",
        "OrderCancelled",
        "OrderExpired",
        "OrderFilled",
        "OrderPartiallyFilled",
        "OrderRejected",
        "OrderReplaced",
        "OrderSubmitted",
    ),
    "alphalab.portfolio.snapshot._EVENT_TYPES": (
        "CashConverted",
        "CashDeposited",
        "CashFlowBooked",
        "CashWithdrawn",
        # v4.4 (ADR-0085): written only by an account that margins its forwards.
        "CollateralMoved",
        # Phase 5 (FUT-037): written only when a delivery is amended.
        "DeliveryAmended",
        # v4.3.0 (ADR-0067): written only by a run that books an FX deal, or an NDF.
        "FxDealBooked",
        "MarketValueUpdated",
        "NdfDealt",
        "NdfFixed",
        # Phase 4 (FUT-034): written only by a run whose payment was amended.
        "PaymentAmended",
        "PortfolioValuationUpdated",
        "PositionClosed",
        # v4.2.0 (FUT-021): written only by a run whose holding was exchanged.
        "PositionExchanged",
        "PositionIncreased",
        "PositionOpened",
        "PositionReduced",
        "PositionSplit",
        "VariationSettled",
    ),
    "alphalab.allocation.snapshot._EVENT_TYPES": (
        "AllocationCompleted",
        "AllocationExecutionApplied",
        "AllocationRejected",
        "AllocationReservationReleased",
        "AllocationStarted",
        "BudgetExceeded",
        "NettingCompleted",
        # v4.4 (ADR-0096): written only when a run's allocator moves capital.
        "StrategiesCrossed",
        "StrategyCapitalSet",
    ),
    "alphalab.broker.snapshot._EVENT_TYPES": (
        "BrokerConnected",
        "BrokerDisconnected",
        "ExecutionReceived",
        "Heartbeat",
        "OrderAccepted",
        "OrderCancelled",
        "OrderRejected",
        "OrderSubmitted",
    ),
}

_RENAME = (
    "is part of the persisted format. Renaming it needs a schema step that rewrites "
    "what earlier releases wrote; then update this table."
)


def _resolve(qualified: str) -> object:
    module, _, name = qualified.rpartition(".")
    return getattr(importlib.import_module(module), name)


def is_decoder(name: str) -> bool:
    """Whether a function is one of the persistence layer's decoders, by its name.

    The decoding architecture names every decoder for what it reads: a
    snapshot's ``from_primitives``, or a part's ``<part>_from_primitives``
    (``terms_from_primitives``, ``margin_from_primitives``), and the
    ``restore`` -- ``restore_<part>``, ``<part>_restore`` -- that turns a
    decoded snapshot into live objects, where some payloads' names are read.
    Until v4.2.0 a module counted only when its text held ``def
    from_primitives``, so ``terms_from_primitives`` (FUT-013),
    ``economics_from_primitives`` (ACC-005), ``book_from_primitives`` (FUT-009)
    and ``margin_from_primitives`` (FUT-017) read enums no table pinned.
    """

    return (
        name in ("from_primitives", "restore")
        or name.endswith(("_from_primitives", "_restore"))
        or name.startswith("restore_")
    )


def decoded_names(tree: ast.Module) -> set[str]:
    """Every name a module's decoders read: their own bodies, what they reach, and its tables.

    From each decoder, the module's functions and methods it names are followed,
    as are the module-level tables (``_RISK_EVENTS = {...}``) it reads, so an
    enum read by a helper or through a table is found. A module with no decoder
    reads nothing; an enum the module uses elsewhere -- to validate, to route --
    is not a format name and is not reported.
    """

    functions: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions.setdefault(node.name, []).append(node)
    tables: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    tables[target.id] = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            tables[node.target.id] = node.value
    pending = [f for name, found in functions.items() if is_decoder(name) for f in found]
    seen: set[int] = set()
    names: set[str] = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                names.add(child.id)
                pending.extend(functions.get(child.id, ()))
                if child.id in tables:
                    pending.append(tables[child.id])
            elif isinstance(child, ast.Attribute):
                pending.extend(functions.get(child.attr, ()))
    return names


def _decoder_enums() -> set[str]:
    """Every enum the package's decoders read, by where it is defined."""

    found: set[str] = set()
    for path in sorted((ROOT / "alphalab").rglob("*.py")):
        names = decoded_names(ast.parse(path.read_text(encoding="utf-8")))
        if not names:
            continue
        module = importlib.import_module(".".join(path.relative_to(ROOT).with_suffix("").parts))
        for name in names:
            value = getattr(module, name, None)
            if (
                isinstance(value, type)
                and issubclass(value, Enum)
                and value not in (Enum, StrEnum, IntEnum)
            ):
                found.add(f"{value.__module__}.{value.__qualname__}")
    return found


@pytest.mark.parametrize(
    "name",
    [
        "from_primitives",
        "margin_from_primitives",
        "terms_from_primitives",
        "_legs_from_primitives",  # a private part decoder
        "restore",
        "restore_checkpoints",
        "venue_restore",
    ],
)
def test_a_decoder_is_recognised_by_every_name_the_architecture_gives_one(name: str) -> None:
    assert is_decoder(name)


@pytest.mark.parametrize("name", ["to_primitives", "margin_to_primitives", "restored", "decode"])
def test_an_encoder_or_another_function_is_not_a_decoder(name: str) -> None:
    assert not is_decoder(name)


def test_an_enum_read_by_a_decoders_helper_or_table_is_found_and_one_used_elsewhere_is_not() -> (
    None
):
    tree = ast.parse(
        "TABLE = {'X': Through}\n"
        "def basis_from_primitives(value):\n"
        "    return _read(value), TABLE\n"
        "def _read(value):\n"
        "    return Helped[value]\n"
        "class Snapshot:\n"
        "    @classmethod\n"
        "    def from_primitives(cls, value):\n"
        "        return cls._decode(value)\n"
        "    @staticmethod\n"
        "    def _decode(value):\n"
        "        return Method(value)\n"
        "def validate(value):\n"
        "    return Elsewhere[value]\n"
    )
    names = decoded_names(tree)
    assert {"Helped", "Through", "Method"} <= names
    assert "Elsewhere" not in names
    assert decoded_names(ast.parse("def to_primitives(v):\n    return Unread[v]\n")) == set()


def test_every_enum_a_decoder_reads_is_pinned() -> None:
    assert _decoder_enums() == set(NAMED) | set(VALUES)


@pytest.mark.parametrize("qualified", sorted(NAMED))
def test_a_plain_enum_keeps_its_class_and_member_names(qualified: str) -> None:
    cls = _resolve(qualified)
    assert isinstance(cls, type) and issubclass(cls, Enum)
    assert not issubclass(cls, str | int), f"{qualified} is written by value, not by name"
    assert cls.__name__ == qualified.rpartition(".")[2], f"{qualified}'s class name {_RENAME}"
    assert tuple(cls.__members__) == NAMED[qualified], f"{qualified}'s member names {_RENAME}"
    # What the encoder writes is ``str(member)``: an override of ``__str__``
    # would change the format as surely as a rename.
    assert [str(member) for member in cls] == [
        f"{cls.__name__}.{name}" for name in NAMED[qualified]
    ]


@pytest.mark.parametrize("qualified", sorted(VALUES))
def test_an_enum_written_by_value_keeps_its_values(qualified: str) -> None:
    cls = _resolve(qualified)
    assert isinstance(cls, type) and issubclass(cls, Enum)
    assert tuple(member.value for member in cls) == VALUES[qualified], (
        f"{qualified}'s values {_RENAME}"
    )


@pytest.mark.parametrize("qualified", sorted(EVENT_TAGS))
def test_every_event_tag_is_its_class_name_and_pinned(qualified: str) -> None:
    table = _resolve(qualified)
    assert isinstance(table, dict)
    assert tuple(sorted(table)) == EVENT_TAGS[qualified], f"an event tag in {qualified} {_RENAME}"
    assert all(cls.__name__ == tag for tag, cls in table.items())


def test_the_broker_decoder_reads_a_qualified_name_only_under_its_own_class() -> None:
    """Until v3.13 the broker codec discarded the qualifier unread (PER-004)."""

    from alphalab.broker.snapshot import _enum
    from alphalab.broker.state import ConnectionStatus

    assert _enum(ConnectionStatus, "ConnectionStatus.CONNECTED", "f") is ConnectionStatus.CONNECTED
    assert _enum(ConnectionStatus, "CONNECTED", "f") is ConnectionStatus.CONNECTED
    with pytest.raises(BrokerSnapshotDecodeError, match="qualified name must read"):
        _enum(ConnectionStatus, "OrderStatus.CONNECTED", "f")
