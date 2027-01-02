"""The execution pipeline's public data types: its configuration, state and result, the
routing it names, and the margin, borrow, settlement and unpriced records it reports.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum, StrEnum, auto
from types import MappingProxyType

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.allocation.sizing import FixedQuantitySizing, SizingModel
from alphalab.allocation.state import AllocationState
from alphalab.analytics.attribution import TradeRecord
from alphalab.analytics.engine import PortfolioSnapshot
from alphalab.analytics.state import AnalyticsState
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import clonable, slot_init
from alphalab.common.ids import IdStreamPosition
from alphalab.common.persistent_map import PersistentMap
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.policy import FillTiming, LatencyPricing, RestRemainder
from alphalab.execution.queue import QueueBook
from alphalab.execution.report import ExecutionReport
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import ExecutionState
from alphalab.execution.venue_models import VenueExecution, VenueRouter
from alphalab.instrument.margin import MarginExposure, MarginModel, MarginTerms, OptionRisk
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.market.events import MarketEvent
from alphalab.market.state import MarketState
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.state import OMSState
from alphalab.oms.status import OrderStatus
from alphalab.portfolio.account import Account
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.valuation import PortfolioValuationSnapshot
from alphalab.risk.decision import RiskDecision
from alphalab.risk.limits import RiskLimits
from alphalab.risk.state import RiskState
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.retention import RetentionPolicy
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState

ContextFactory = Callable[[str], StrategyContext]


class ExecutionRouting(Enum):
    """Where an accepted order executes -- the one thing environments differ in.

    Everything before this point is identical in a backtest, a replay, a paper
    run and a live session: the same market event, strategy, allocation, risk
    and OMS. What changes is only what happens to an order the OMS has
    accepted.
    """

    #: The order executes against :class:`~alphalab.execution.simulator.ExecutionSimulator`,
    #: with a :class:`~alphalab.execution.policy.FillPolicy` deciding the outcome
    #: from the liquidity the market event showed. Backtest, replay and paper.
    SIMULATED = auto()

    #: The order is left working in the OMS for a broker adapter to route; no
    #: fill is invented for it. Its allocation reservation stays held, because
    #: the order is still live and that capital is still committed. Fills come
    #: back later through :mod:`alphalab.runtime.broker_routing`. Live only.
    EXTERNAL = auto()

    #: The order is the parent an execution algorithm works in children, in a
    #: historical run (v4.1.1, ledger FUT-009). It is accepted and left working,
    #: holding its reservation and its contributions, and the pipeline never
    #: simulates it whole: each child is simulated by
    #: :meth:`ExecutionPipeline.work_child` against the run's own fill policy,
    #: simulator and cost model, and its fill settles on the parent. Terms an
    #: algorithm cannot work -- a stop, an auction, an immediate order -- are
    #: refused before an order exists. Backtest and replay only; see
    #: :mod:`alphalab.backtesting.algorithmic`.
    ALGORITHMIC = auto()

    #: An order that names an execution algorithm
    #: (:attr:`~alphalab.common.order_terms.OrderTerms.algorithm`) is a parent, as under
    #: ``ALGORITHMIC``; every other executes against the simulator, as under ``SIMULATED``
    #: (v4.5, ADR-0126). So one strategy's orders are worked over an afternoon while
    #: another's stop, auction order or package is filled as it always was. Backtest and
    #: replay only.
    NAMED = auto()

    def simulates(self, algorithm: str | None) -> bool:
        """Whether the pipeline itself fills an order that names ``algorithm``, or names none."""

        return self is ExecutionRouting.SIMULATED or (
            self is ExecutionRouting.NAMED and algorithm is None
        )

    def works(self, algorithm: str | None) -> bool:
        """Whether an order that names ``algorithm``, or names none, is a plan's to work."""

        return self is ExecutionRouting.ALGORITHMIC or (
            self is ExecutionRouting.NAMED and algorithm is not None
        )


class JudgedAt(StrEnum):
    """When a run holds what an account is worth to its margin and its limits (v4.5, ADR-0127).

    Records that share a timestamp are one instant: the settlements of a day, the bars of a
    minute. A run is handed them one at a time, and between the first and the last some of the
    book is marked at the instant and some at the one before. A spread whose short leg has
    risen and whose long leg has not been read is a loss nobody has made.
    """

    #: After every record, as every run before v4.5 did, and the default, so what a released
    #: run made it makes still. Right for a feed whose records each have an instant of their
    #: own, and for a book of one instrument.
    EACH_RECORD = "each_record"
    #: Once every record of the instant is in. The account's margin and its dealers' are then
    #: called for, and its highest value and its day's loss taken. Until then each is what the
    #: last whole instant left. State it for a book of several instruments on bars or
    #: settlements.
    WHOLE_INSTANT = "whole_instant"


class OnFailure(StrEnum):
    """What becomes of what a strategy has when one of its hooks raises (v4.5, ADR-0132).

    The strategy is stopped, and the run goes on with the others.
    """

    #: Its orders work on and its holdings stay, as in every run before v4.5, and the default.
    LEAVE = "leave"
    #: The orders it alone has working are withdrawn, and what it holds is closed at the
    #: market, each instrument at its next event.
    CLOSE = "close"


class PackagesAtVenue(StrEnum):
    """What becomes of a package when the run's orders go to a venue (v4.5, ADR-0138).

    The simulator trades a package's legs together or not at all (ADR-0062). A venue does so
    only where it takes such an order, and a run cannot tell, so it is told. Read under
    ``EXTERNAL`` routing and nowhere else: one configuration serves a backtest and the session
    after it.
    """

    #: It is refused whole and its strategy told, as every one was before v4.5, and the
    #: default.
    REFUSED = "refused"
    #: It goes as one order, by an adapter that is a
    #: :class:`~alphalab.broker.protocol.PackageBroker`: its venue trades the legs in step, at
    #: the package's own limit if it has one.
    WHOLE = "whole"
    #: Each leg goes as an order of its own, all at one instant and none unless every one may
    #: be sent alone. Nothing holds them to each other after that: one may fill, or be refused,
    #: without the rest, and what the strategy is then left with is its own to deal with.
    AS_LEGS = "as_legs"


@dataclass(frozen=True, slots=True)
class ExecutionPipelineConfig:
    """Configuration required to connect the production execution path.

    Attributes:
        account: Portfolio account used by the resulting portfolio state.
        starting_cash: Initial cash deposited before the first market event.
        budget: Allocation budget used to size strategy intents.
        allocation_constraints: Constraints applied by the allocation engine.
        risk_limits: Limits applied by the risk engine.
        sizing_model: Sizing model used by allocation.
        simulator: Execution simulator used for deterministic fills.
        venue: Execution venue label for generated instructions. This is the
            venue an order *executes at*, and it is not the venue market data
            was attributed to, nor the exchange an instrument is listed on. See
            :class:`~alphalab.instrument.record.InstrumentRecord` for the
            listing exchange and :class:`~alphalab.market.quote.Quote` for
            market-data attribution; the three are distinct.
        currency: The **reporting settlement currency** of this pipeline --
            what starting cash is funded in, what risk and NAV are expressed in,
            and what a fill settles in unless the registry names another this
            pipeline also settles. It must equal ``account.base_currency``;
            :meth:`ExecutionPipeline.initialize` refuses a config where the two
            disagree. Left empty it **is** ``account.base_currency``: until
            v3.10 it defaulted to ``"USD"`` whatever the account said, so a
            euro account's config was refused unless it repeated the currency
            (ledger API-003).
        also_settles: Other currencies a fill may settle in. **Empty by
            default**, which is the single-currency pipeline every run had
            before v2.17 and is byte-identical to it: one permitted currency,
            the same two refusals, the same fast path.

            Naming a currency here does three things and no more. It lets
            :func:`_settlement_refusal` pass a request for an instrument that
            trades in it (ADR-0028 seam 1), lets
            :func:`_require_settlement_currency` book a venue fill denominated
            in it (seam 2), and makes the resulting book genuinely mixed -- so
            every valuation of it needs an
            :class:`~alphalab.portfolio.fx.FxRates` covering the pair, and
            refuses without one. It does **not** convert anything by itself, and
            it is not a licence to guess a rate: ADR-0035 keeps settlement in the
            currency traded and reporting in ``currency``, joined only by a rate
            a caller supplied.

            It is a ``frozenset`` because it is a membership test on the hot
            path and because a list would let the same currency be named twice.
        routing: Where an accepted order executes. Defaults to ``SIMULATED``,
            which is what every environment before v2.3 did.
        instruments: The registry the run's market data was resolved against, or
            ``None``. **Read-only, and read for declared facts only**: when a
            request is dropped for want of a price, whether the ``asset_id``
            names a registered instrument at all; since v2.11, the sector a
            fill's asset is classified as, which is frozen onto that fill's
            :class:`~alphalab.analytics.attribution.TradeRecord` (ADR-0027);
            since v2.12, the currency it trades in (ADR-0028); and since v3.11,
            the lot grid and minimum notional its
            :class:`~alphalab.instrument.economics.InstrumentEconomics` declare,
            which a target intent is rounded to and refused below (FEA-001).
            Every one is
            :meth:`~alphalab.instrument.registry.InstrumentRegistry.record_for`,
            which remains the only method ever called on it. The pipeline never
            resolves a provider symbol, never derives an ``asset_id``, never
            registers anything and never classifies anything: ADR-0016 gives
            resolution to the wire boundary and classification to the operator,
            and this takes neither back. Leaving it ``None`` is fully supported
            and changes nothing except how precisely an unpriced asset can be
            described and whether a run can report P&L by sector.
        fill_timing: When a simulated order fills: at the event that decided it
            (``SAME_EVENT``, optimistic, and what every run did before v3.10),
            at its asset's next event (``NEXT_EVENT``), or there with a market
            order's turn at a bar priced at the bar's open (``NEXT_OPEN``, v4.3,
            ADR-0060), an intraday bar outside the listing venue's sessions
            passing the order by when the venue's calendar is declared. See
            :class:`~alphalab.execution.policy.FillTiming`. Ignored under
            ``EXTERNAL`` routing, where nothing is simulated. Recorded with the
            run, its snapshot and its results.
        calendars: The trading calendar of each listing venue, read for one
            question: when a simulated resting **day** order that states no
            ``expire_at`` expires. It is given the last close of its trading
            day by the calendar of its instrument's listing venue -- read
            through ``instruments`` -- or by ``calendars.default``, and is
            refused, naming the venue, when neither is declared. Empty by
            default, which refuses every such order, as v3.11 did. Ignored under
            ``EXTERNAL`` routing, where the venue works the order. Carried by
            the pipeline snapshot. See :mod:`alphalab.runtime.calendars`
            (ledger EXE-010).
        retention: How much of each derived history the run keeps -- market
            events (and a strategy's history window), per-record steps, audit
            logs and results -- applied between records by
            :meth:`~alphalab.runtime.run.RunEngine.advance`. Keeps everything by
            default, as every run before v3.12 did. Never touches positions,
            cash, orders or anything else a step computes from. Carried by the
            pipeline snapshot. See :mod:`alphalab.runtime.retention` (ledger
            PRF-004).
        remainder: What a partial fill leaves of a simulated order that would
            otherwise be cancelled for it: ``None``, the default, cancels it in
            the step that partially filled it, as every run before v4.3 did
            (ADR-0014 decision 3); a
            :class:`~alphalab.execution.policy.RestRemainder` keeps it working
            for a stated number of its asset's events or seconds (ADR-0060).
            Carried by the pipeline snapshot, and only when declared.
        latency_pricing: What the simulator's latency model does: ``STAMP``,
            the default, moves a fill's timestamp and nothing else, as every
            run before v4.3 did; ``POST_LATENCY_EVENT`` keeps an order from the
            market until its latency has passed, its first turn its asset's
            first event at or after then, and the fill stamped there
            (ADR-0060). See :class:`~alphalab.execution.policy.LatencyPricing`.
            Carried by the pipeline snapshot, and only when declared.
        venues: Each declared execution venue's model, by its code (v4.3,
            ADR-0061): the simulator that prices and stamps the fills of the
            orders routed to it. Empty -- the default -- is one simulator,
            ``simulator``, for every order, as every run before v4.3 had. With
            venues declared, every simulated order is routed to one of them --
            by the venue its terms name, then ``router``, then its instrument's
            listing venue -- or refused. See
            :mod:`alphalab.execution.venue_models`. Carried by the pipeline
            snapshot, and only when declared.
        router: How an order naming no venue is routed among ``venues``
            (ADR-0061), or ``None`` for its listing venue. Requires venues.
        judged_at: When margin is called and the account's highest value and day's loss are
            taken: after each record, the default, or once the whole of an instant is in
            (:class:`JudgedAt`, v4.5, ADR-0127). Carried by the pipeline snapshot, and only
            when it is the second.
        on_failure: What becomes of a failed strategy's orders and holdings: left, the
            default, or withdrawn and closed (:class:`OnFailure`, v4.5, ADR-0132). Carried
            by the pipeline snapshot, and only when it is the second.
        packages_at_venue: What becomes of a package under ``EXTERNAL`` routing: refused, the
            default, sent as one order, or sent as its legs (:class:`PackagesAtVenue`, v4.5,
            ADR-0138). Ignored under every other. Carried by the pipeline snapshot, and only
            when it is not refused.
        host_algorithms: The execution algorithms whoever runs a session works orders by, as
            an order's terms name them (v4.5, ADR-0140). Under ``EXTERNAL`` routing an order
            that names one is accepted and never sent whole: it goes as the children
            :meth:`~alphalab.runtime.live.LiveSession.route_child` sends. One that names
            another is refused, as every one is where none is given. Ignored under every other
            routing, whose driver has a plan. Carried by the pipeline snapshot, and only when
            there is one.
    """

    account: Account
    starting_cash: Decimal
    budget: CapitalBudget
    allocation_constraints: AllocationConstraints
    risk_limits: RiskLimits
    sizing_model: SizingModel = field(default_factory=FixedQuantitySizing)
    simulator: ExecutionSimulator = field(default_factory=ExecutionSimulator)
    venue: str = "SIM"
    currency: str = ""
    also_settles: frozenset[str] = frozenset()
    routing: ExecutionRouting = ExecutionRouting.SIMULATED
    instruments: InstrumentRegistry | None = None
    fill_timing: FillTiming = FillTiming.SAME_EVENT
    calendars: VenueCalendars = field(default_factory=VenueCalendars)
    retention: RetentionPolicy = field(default_factory=RetentionPolicy)
    remainder: RestRemainder | None = None
    latency_pricing: LatencyPricing = LatencyPricing.STAMP
    venues: Mapping[str, VenueExecution] = field(default_factory=lambda: MappingProxyType({}))
    router: VenueRouter | None = None
    judged_at: JudgedAt = JudgedAt.EACH_RECORD
    on_failure: OnFailure = OnFailure.LEAVE
    packages_at_venue: PackagesAtVenue = PackagesAtVenue.REFUSED
    host_algorithms: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.judged_at, JudgedAt):
            raise RuntimeValidationError(f"judged_at is a JudgedAt, got {self.judged_at!r}.")
        if not isinstance(self.on_failure, OnFailure):
            raise RuntimeValidationError(f"on_failure is an OnFailure, got {self.on_failure!r}.")
        if not isinstance(self.packages_at_venue, PackagesAtVenue):
            raise RuntimeValidationError(
                f"packages_at_venue is a PackagesAtVenue, got {self.packages_at_venue!r}."
            )
        if not isinstance(self.host_algorithms, frozenset) or not all(
            isinstance(name, str) and name.strip() for name in self.host_algorithms
        ):
            raise RuntimeValidationError(
                f"host_algorithms is a frozenset of names, got {self.host_algorithms!r}."
            )
        if not self.currency:
            # The account names the currency; the config does not name a second.
            object.__setattr__(self, "currency", self.account.base_currency)
        for code, venue in self.venues.items():
            if not isinstance(code, str) or not code.strip():
                raise RuntimeValidationError(f"A venue is declared by its code, got {code!r}.")
            if not isinstance(venue, VenueExecution):
                raise RuntimeValidationError(
                    f"Venue {code}'s model is a VenueExecution, got {type(venue).__name__}."
                )
        if self.router is not None and not self.venues:
            raise RuntimeValidationError(
                "A router chooses among declared venues, and this configuration declares none."
            )
        # Sorted by code, so two equal declarations describe and persist alike.
        object.__setattr__(self, "venues", MappingProxyType(dict(sorted(self.venues.items()))))

    @property
    def settlement_currencies(self) -> frozenset[str]:
        """Every currency this pipeline may settle a fill in.

        Always contains :attr:`currency`; a pipeline that could not settle its
        own reporting currency could not fund its own cash.
        """

        return frozenset({self.currency, *self.also_settles})

    @property
    def is_multi_currency(self) -> bool:
        """Whether this pipeline may produce a book holding two currencies."""

        # Without a second currency declared there is one; asked on every order, so the
        # set is built only when one is (v4.4, FUT-054).
        return bool(self.also_settles) and len(self.settlement_currencies) > 1


class UnpricedReason(Enum):
    """Why a request was dropped for want of a price.

    Three members, and no fourth for "unknown": :attr:`NO_PRICE_OBSERVED` is not
    a stand-in for an answer the pipeline failed to get, it is the complete
    answer when no registry was configured to ask.
    """

    #: No :class:`~alphalab.instrument.registry.InstrumentRegistry` was
    #: configured, so the run knows only that it never priced this asset. It
    #: cannot say whether the identifier names a real instrument.
    NO_PRICE_OBSERVED = auto()

    #: A registry was configured and holds no instrument under this
    #: ``asset_id``. This is the ADR-0016 section 3 failure mode -- a strategy
    #: naming an instrument the registry does not have -- which until now
    #: produced zero fills and no explanation.
    NOT_REGISTERED = auto()

    #: A registry was configured and does hold this instrument; the run simply
    #: never saw a price for it. Widening the data window, not the registry, is
    #: the fix.
    REGISTERED_BUT_UNPRICED = auto()


@dataclass(frozen=True, slots=True)
class UnpricedAsset:
    """One asset the run declined to trade, and what it knows about why.

    Aggregated per ``asset_id`` rather than logged per occurrence. The five
    hundredth drop of one asset for one reason says nothing the first did not,
    and a live session that is misconfigured drops one request per event
    indefinitely -- so the count is kept and the repetition is not.

    Attributes:
        asset_id: The asset no price was observed for.
        reason: What the run could establish about why.
        detail: The same in a sentence, naming the instrument when a registry
            supplied one. Descriptive; read ``reason`` to branch on.
        first_timestamp: Market timestamp of the first drop.
        last_timestamp: Market timestamp of the most recent drop. Equal to
            ``first_timestamp`` after a single occurrence.
        occurrences: How many requests were dropped, not how many events passed.
            An event whose intents for the asset could not be sized into a
            request at all -- a sizing model that needs a price refuses one --
            counts once, as the netted request it would have been.
    """

    asset_id: str
    reason: UnpricedReason
    detail: str
    first_timestamp: float
    last_timestamp: float
    occurrences: int


@dataclass(frozen=True, slots=True)
class SettlementRefusal:
    """One request refused because the instrument does not settle here.

    A pipeline settles in exactly one currency -- ``ExecutionPipelineConfig.currency``,
    which :func:`_require_one_account_currency` already requires to equal
    ``Account.base_currency``. An instrument trades in whatever
    :attr:`~alphalab.instrument.record.InstrumentRecord.currency` declares, and
    that is an *identity* input, so it is immutable and cannot be reclassified.
    When the two disagree the run cannot trade the instrument: booking it in the
    settlement currency would label a position with a currency the instrument
    does not trade in, and booking it honestly would make the book mixed, which
    the very next portfolio snapshot refuses. See ADR-0028.

    **This is not a missing rate.** ``MixedCurrencyValuationError`` is about the
    absence of FX; this is about a pipeline that settles in one currency being
    pointed at an instrument that trades in another. The fix is to run a pipeline
    that settles in the instrument's currency, not to supply a rate.

    Reported per occurrence on :class:`ExecutionPipelineResult`, and deliberately
    not accumulated onto :class:`ExecutionPipelineState`: an aggregated, durable
    record in the manner of :class:`UnpricedAsset` would add a field to the state
    and move the snapshot schema for observability the result already carries.
    That belongs with the release that moves the schema anyway (ADR-0028).

    Attributes:
        asset_id: The instrument the request named.
        instrument_currency: What the registry says it trades in.
        settlement_currency: What this pipeline settles in.
        detail: The same in a sentence, naming the instrument and the fix.
        timestamp: Market timestamp of the event whose request was refused.
    """

    asset_id: str
    instrument_currency: str
    settlement_currency: str
    detail: str
    timestamp: float


@dataclass(frozen=True, slots=True)
class ChildTurn:
    """What one execution-algorithm child did at one market event (v4.1.1, ledger FUT-009).

    Attributes:
        state: The pipeline after the child's fill, if any, settled on its parent.
        reports: The execution reports the fill produced -- each against the
            **parent** order, as a venue fill of a routed child is.
        fills: The canonical fills.
        trades: The canonical trades.
        filled: What the child filled at this event.
        outcome: ``None`` while the child works on; ``FILLED`` once it has filled
            in full; ``CANCELLED`` for a market child's unfilled remainder, which
            is withdrawn after its one attempt, as a market order's is, and for a
            child the account could not pay for (v4.5, ADR-0118);
            ``REJECTED`` or ``EXPIRED`` when the fill policy decided so.
        waits: Whether the child has still to take: it had no turn at this event,
            since the run's fill policy walks a book and none stood (v4.4,
            ADR-0086), or since its venue let nothing trade (V44-F58).
    """

    state: ExecutionPipelineState
    reports: tuple[ExecutionReport, ...]
    fills: tuple[CoreFill, ...]
    trades: tuple[CoreTrade, ...]
    filled: Decimal
    outcome: OrderStatus | None
    waits: bool = False


@clonable
@dataclass(frozen=True)
class ExecutionPipelineState:
    """Immutable snapshot of all subsystems in the execution path."""

    config: ExecutionPipelineConfig
    market: MarketState
    strategy: StrategyRuntimeState
    allocation: AllocationState
    risk: RiskState
    oms: OMSState
    execution: ExecutionState
    portfolio: PortfolioState
    analytics: AnalyticsState
    market_prices: Mapping[str, Decimal] = field(default_factory=dict)
    fills: AppendOnlyLog[CoreFill] = field(default_factory=AppendOnlyLog)
    trades: AppendOnlyLog[CoreTrade] = field(default_factory=AppendOnlyLog)
    trade_records: AppendOnlyLog[TradeRecord] = field(default_factory=AppendOnlyLog)
    portfolio_snapshots: AppendOnlyLog[PortfolioSnapshot] = field(default_factory=AppendOnlyLog)
    #: Assets the run declined to trade for want of a price, keyed by
    #: ``asset_id`` and never removed -- this records what happened, not what is
    #: unpriced now. Of the ways a request can end without a fill, this was the
    #: only one leaving no reason behind: allocation and risk rejections land in
    #: their own event logs, and a non-trading execution leaves the order closed
    #: in the OMS with its status, but a dropped request emitted only an
    #: ``AllocationReservationReleased`` identical to the one three other
    #: outcomes emit. Bounded by the distinct instruments the run's strategies
    #: named, never by event count. Captured and restored by
    #: :mod:`alphalab.runtime.snapshot` since v2.9, so a continued run does not
    #: forget what it declined to trade -- this comment claimed the opposite
    #: until v2.11, and the code always did the right thing.
    unpriced_assets: PersistentMap[str, UnpricedAsset] = field(default_factory=PersistentMap)
    #: How far this run's identifier stream had advanced when the last transition
    #: finished. Refreshed by every method that returns a state and mints
    #: identifiers, so the state -- not the ambient
    #: :class:`~alphalab.common.ids.DeterministicIdSource` -- is what says where
    #: the stream is. A run that stops here and rebuilds its source with
    #: :func:`~alphalab.common.ids.id_source_for` continues the stream instead of
    #: restarting it, which is what stops a continued run re-minting identifiers
    #: it has already used. ``seed=None`` for an unseeded run, which has no
    #: cursor and needs none. See ADR-0022.
    id_position: IdStreamPosition = field(default_factory=IdStreamPosition)


@slot_init
@dataclass(frozen=True, slots=True)
class ExecutionPipelineResult:
    """Result emitted after one market event moves through the execution path."""

    state: ExecutionPipelineState
    market_event: MarketEvent
    intents: tuple[Intent, ...]
    order_requests: tuple[OrderRequest, ...]
    risk_decisions: tuple[RiskDecision, ...]
    oms_orders: tuple[OMSOrder, ...]
    execution_reports: tuple[ExecutionReport, ...]
    fills: tuple[CoreFill, ...]
    trades: tuple[CoreTrade, ...]
    unpriced_requests: tuple[OrderRequest, ...] = field(default_factory=tuple)
    valuation: PortfolioValuationSnapshot | None = None
    #: Requests refused because the instrument does not settle in this
    #: pipeline's currency. Appended after ``valuation`` rather than beside
    #: ``unpriced_requests`` so that positional construction of this result
    #: keeps working. Derived and never persisted: no snapshot carries an
    #: ``ExecutionPipelineResult``. See :class:`SettlementRefusal` and ADR-0028.
    settlement_refusals: tuple[SettlementRefusal, ...] = field(default_factory=tuple)
    #: The run's queue book after the step, when one was given (v4.1.1, ledger
    #: FUT-011): each resting limit order's place at its price level. ``None``
    #: for a step taken without one.
    queue: QueueBook | None = None


@dataclass(frozen=True, slots=True)
class MarginHolding:
    """One margined position's part of the account's margin, in the base currency (FUT-017).

    Attributes:
        asset_id: The position.
        quantity: Its signed quantity.
        terms: What its instrument declares.
        initial: What it requires at the initial rate.
        maintenance: What it requires at maintenance.
        unit_initial: What one unit of it requires at the initial rate.
        unit_collateral: What selling one unit adds to equity: its haircut on a
            long, fully paid position, nothing otherwise.
        unit_value: One unit's market value in the base currency.
        unit_maintenance: What one unit requires at maintenance.
        haircut_rate: The haircut a long holding of it takes as collateral:
            its terms' haircut when it pays its notional, nothing otherwise.
    """

    asset_id: str
    quantity: Decimal
    terms: MarginTerms
    initial: Decimal
    maintenance: Decimal
    unit_initial: Decimal
    unit_collateral: Decimal
    unit_value: Decimal = Decimal("0")
    unit_maintenance: Decimal = Decimal("0")
    haircut_rate: Decimal = Decimal("0")
    #: An option the account's model reprices: its facts, ``units`` per
    #: contract held (FUT-026); ``None`` otherwise.
    option: OptionRisk | None = None
    #: What it lends the account beyond its own requirement (v4.4, ADR-0097): the value of
    #: a long holding its terms let be bought on margin, less its haircut and what it
    #: requires at the initial rate. Zero for any other.
    lent: Decimal = Decimal("0")

    def exposure(self, quantity: Decimal | None = None) -> MarginExposure:
        """This position as a margin model reads it, at ``quantity`` units (its own by default).

        At its own quantity the figures are the ones its terms gave; at another
        they are the per-unit figures scaled, which is what a model is asked
        when a liquidation or an order is being sized (FUT-019).
        """

        held = self.quantity if quantity is None else quantity
        option = (
            None
            if self.option is None
            else replace(self.option, units=ACCOUNTING_CONTEXT.multiply(held, self.option.units))
        )
        if quantity is None or quantity == self.quantity:
            sign = Decimal("1") if self.quantity > 0 else Decimal("-1")
            value = ACCOUNTING_CONTEXT.multiply(
                sign, ACCOUNTING_CONTEXT.multiply(self.quantity.copy_abs(), self.unit_value)
            )
            return MarginExposure(self.asset_id, value, self.initial, self.maintenance, option)
        units = quantity.copy_abs()
        return MarginExposure(
            self.asset_id,
            ACCOUNTING_CONTEXT.multiply(quantity, self.unit_value),
            ACCOUNTING_CONTEXT.multiply(units, self.unit_initial),
            ACCOUNTING_CONTEXT.multiply(units, self.unit_maintenance),
            option,
        )

    def haircut(self, quantity: Decimal) -> Decimal:
        """What a holding of ``quantity`` is not counted for as collateral."""

        if quantity <= 0 or not self.haircut_rate:
            return Decimal("0")
        return ACCOUNTING_CONTEXT.multiply(
            ACCOUNTING_CONTEXT.multiply(quantity, self.unit_value), self.haircut_rate
        )


@dataclass(frozen=True, slots=True)
class MarginPosition:
    """The account's margin at one instant, in the base currency (FUT-017).

    Attributes:
        equity: Net asset value less each long position's haircut.
        initial: Every margined position's initial requirement, summed.
        maintenance: Every margined position's maintenance requirement, summed.
        holdings: The margined positions, in the order a liquidation reduces them.
        model: The account's declared margin model, or ``None``: each
            position's own requirement, summed (FUT-019).
    """

    equity: Decimal
    initial: Decimal
    maintenance: Decimal
    holdings: tuple[MarginHolding, ...]
    model: MarginModel | None = None

    def figures(
        self, quantities: Mapping[str, Decimal], added: tuple[MarginHolding, ...] = ()
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Equity, initial and maintenance were the margined positions ``quantities``.

        A position ``quantities`` does not name keeps its own; ``added`` are
        positions not held yet, at their own quantities. Equity moves only by
        the haircuts the changed holdings take -- a trade at the mark moves no
        net asset value -- and the requirement is the declared model's, or each
        position's own summed (FUT-019).
        """

        ctx = ACCOUNTING_CONTEXT
        equity = self.equity
        exposures: list[MarginExposure] = []
        held_ids = {id(holding) for holding in self.holdings}
        for holding in (*self.holdings, *added):
            held = holding.quantity if id(holding) in held_ids else Decimal("0")
            after = quantities.get(holding.asset_id, holding.quantity)
            equity = ctx.add(equity, ctx.subtract(holding.haircut(held), holding.haircut(after)))
            if after:
                exposures.append(holding.exposure(after))
        exposed = tuple(exposures)
        if self.model is None:
            return (
                equity,
                sum((e.initial for e in exposed), Decimal("0")),
                sum((e.maintenance for e in exposed), Decimal("0")),
            )
        required = self.model.requirement(exposed)
        return equity, required.initial, required.maintenance

    @property
    def in_breach(self) -> bool:
        """Whether equity is below the maintenance requirement: a margin call."""

        return self.equity < self.maintenance

    @property
    def deficit(self) -> Decimal:
        """What a liquidation restores: the initial requirement less the equity."""

        return max(Decimal("0"), self.initial - self.equity)

    @property
    def excess(self) -> Decimal:
        """What new margined positions may require: the equity less the initial requirement.

        Of the positions held. What the orders still working would require as well is
        for the reader to take from it (v4.4, ADR-0097).
        """

        return max(Decimal("0"), ACCOUNTING_CONTEXT.subtract(self.equity, self.initial))

    @property
    def lent(self) -> Decimal:
        """What the holdings bought on margin lend beyond their own requirement (v4.4, ADR-0097).

        An order charged its margin may commit it once the cash is spent. What of it is
        borrowed already is the account's cash below zero.
        """

        ctx = ACCOUNTING_CONTEXT
        total = Decimal("0")
        for holding in self.holdings:
            total = ctx.add(total, holding.lent)
        return total


@dataclass(frozen=True, slots=True)
class BorrowClaim:
    """One strategy's claim on an instrument's borrow at one instant (FUT-035, phase 4).

    Attributes:
        strategy_id: The strategy.
        short: Its own short, filled and working, as a positive number of units.
        located: What the lender located for it; zero where none is.
        drawn: What it draws beyond that on the borrow the lender shares.
        share: Its fraction of the strategies' shorts -- what a fee on the
            book's borrow is attributed to it by.
    """

    strategy_id: str
    short: Decimal
    located: Decimal
    drawn: Decimal
    share: Decimal


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
ExecutionRouting.__module__ = "alphalab.runtime.execution_pipeline"
JudgedAt.__module__ = "alphalab.runtime.execution_pipeline"
OnFailure.__module__ = "alphalab.runtime.execution_pipeline"
PackagesAtVenue.__module__ = "alphalab.runtime.execution_pipeline"
ExecutionPipelineConfig.__module__ = "alphalab.runtime.execution_pipeline"
UnpricedReason.__module__ = "alphalab.runtime.execution_pipeline"
UnpricedAsset.__module__ = "alphalab.runtime.execution_pipeline"
SettlementRefusal.__module__ = "alphalab.runtime.execution_pipeline"
ChildTurn.__module__ = "alphalab.runtime.execution_pipeline"
ExecutionPipelineState.__module__ = "alphalab.runtime.execution_pipeline"
ExecutionPipelineResult.__module__ = "alphalab.runtime.execution_pipeline"
MarginHolding.__module__ = "alphalab.runtime.execution_pipeline"
MarginPosition.__module__ = "alphalab.runtime.execution_pipeline"
BorrowClaim.__module__ = "alphalab.runtime.execution_pipeline"
