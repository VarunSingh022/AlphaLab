"""Execution algorithms on the historical drivers: a parent worked in children over market events.

A strategy decides *what* to own; :mod:`alphalab.execution.algorithms` decides
how a large order is traded -- evenly over a window, with the market's expected
volume, a share of what trades, in slices, a tranche at a time. Until v4.1.1 an
algorithm worked children only on the live path, through
:func:`~alphalab.runtime.broker_routing.route_child_order`; a backtest filled
every order whole, so how a strategy's orders were executed could not be
measured against history (ledger FUT-009).

An :class:`ExecutionPlan` given to
:meth:`BacktestEngine.run <alphalab.backtesting.engine.BacktestEngine.run>` or
:meth:`ReplayBacktest.run <alphalab.backtesting.replay.ReplayBacktest.run>`
changes that, and changes nothing else about the run.

The path
--------
::

    strategy intent -> allocation -> risk -> OMS: the parent, accepted and held
      -> the algorithm (start_algorithm, release_children) at the asset's events
      -> capability check of each child, when the plan declares one
      -> ExecutionPipeline.work_child: the run's fill policy and cost model
      -> the fill settled on the parent: OMS, portfolio, reservation, attribution
      -> record_child_execution / record_child_outcome
      -> the parent ended when the algorithm is: filled, expired, cancelled

The run routes
:attr:`~alphalab.runtime.execution_pipeline.ExecutionRouting.ALGORITHMIC`, so
the pipeline accepts every order and never simulates one whole: risk judges the
whole parent when it is placed, allocation reserves its notional, and the OMS
holds it. Each child is simulated by the same fill policy, simulator and cost
model a whole order would be -- so a liquidity cap applies to each child, and
spread, slippage, impact, commission and fees are charged on each fill -- and
its fill reaches the books through the path every fill takes, so the parent is
one OMS order however many pieces it traded in, and the reservation is consumed
by its fills and released once, when it ends.

When a child may trade
----------------------
Everything happens at a market event of the parent's asset, in the order the run
reaches them. At each one, after the run's own step:

1. a parent placed since the asset's last event is **adopted**: its terms are
   the plan's window from the instant it was placed (clipped to its own
   expiry), its increment, and its own order type and limit -- a ``MARKET``
   parent's children are market orders, a ``LIMIT`` parent's are limit orders
   at its limit. A parent with no assignment, or one the algorithm refuses (a
   quantity not a whole number of increments, a VWAP profile that cannot
   plan), is **rejected**, never filled whole;
2. children past their slice -- or the window -- **expire**, but for one whose slice
   is the bar that has just closed, which has its turn first (v4.5, V45-F51);
3. working children have their **turn** at the event: a child released at an
   earlier instant, or -- under the optimistic
   :attr:`~alphalab.execution.policy.FillTiming.SAME_EVENT` -- at this one;
4. the algorithm **releases** what its rule says is due at the event's instant,
   :class:`~alphalab.execution.algorithms.Participation` sizing from the volume
   the asset's events have printed so far (a bar's volume, a trade's quantity;
   a quote shows depth, not volume, and counts as nothing observed). Under
   ``SAME_EVENT`` a child released now has its turn now;
5. a parent whose algorithm has finished is **ended** through
   :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_terminal_outcome`
   -- expired, cancelled, or rejected if it never filled -- which retires its
   reservation and contributions.

Nothing reads a later event: a child sees the event it is worked at, and the
algorithm sees the instant and the volume printed by it. A parent the run itself
ends -- a split or a contract settlement cancels working orders -- has its
algorithm cancelled. A parent still working when the data ends stays working, as
any resting order does, and is listed by :attr:`AlgorithmBook.incomplete`; a run
continued with more data continues it.

What is not done
----------------
A child's fill reaches its strategy through the portfolio its next context
shows, not through ``on_fill`` -- as a venue fill does on the live path.
:class:`~alphalab.execution.algorithms.Participation` with
:attr:`~alphalab.execution.algorithms.IncompletePolicy.COMPLETE_AT_END` is
refused: it sends a child after the window has closed, and here no child
outlives its window. Each child is judged by the capability declaration, if
the plan states one; risk judged the parent. Paper and live runs route children
to their venue instead.

Persistence
-----------
An :class:`AlgorithmBook` is a value. :func:`capture_book` writes it as plain
primitives and :func:`book_from_primitives` reads them back, given the plan it
was produced under -- refused, by :attr:`ExecutionPlan.plan_id`, if it is
another -- and every algorithm run is rebuilt by
:func:`~alphalab.execution.algorithms.start_algorithm` and checked against its
recorded ``algorithm_id``, so an altered payload is refused rather than
continued. A paused replay carries its book in its payload.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting.exceptions import BacktestError
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import canonical_text, finite_decimal
from alphalab.common.instant import finite_instant, holds_whole_nanoseconds, read_instant
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.core.capabilities import (
    Capability,
    CapabilityDeclaration,
    Compatibility,
    Support,
    check_compatibility,
    order_requirements,
)
from alphalab.core.contribution import StrategyContribution
from alphalab.core.enums import OrderStatus, OrderType, Side
from alphalab.core.order_request import OrderRequest
from alphalab.execution.algorithms import (
    TWAP,
    VWAP,
    AlgorithmState,
    AlgorithmStatus,
    AlgorithmTerms,
    Apportionment,
    ChildOrder,
    ChildProgress,
    ExecutionAlgorithm,
    Iceberg,
    IncompletePolicy,
    IntervalVolume,
    MissingVolumePolicy,
    Participation,
    Slicing,
    TrancheRandomization,
    Urgency,
    VolumeProfile,
    _run_id,
    algorithm_configuration_id,
    cancel_algorithm,
    record_child_execution,
    record_child_outcome,
    release_children,
    start_algorithm,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.policy import FillPolicy, FillTiming
from alphalab.execution.queue import (
    QueueBook,
    QueueObservation,
    QueueTurn,
    advance_order,
    join_order,
    reads_orders,
    unplaced,
)
from alphalab.market.depth import DepthOrderEvent
from alphalab.market.events import (
    BarClosed,
    MarketEvent,
    QuoteReceived,
    TickReceived,
    TradeReceived,
)
from alphalab.market.state import MarketState
from alphalab.oms.ids import OrderId
from alphalab.oms.order import _ALGORITHM
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.fx import NO_RATES, FxRates

# _queue_observation is what an event shows a queue model, read as the pipeline
# reads it for an order resting there: one reading for a plan's children and a
# run's own orders (ADR-0061). So is whether a bar opened before a child was
# there, and what such a bar shows it (V44-F27); whether a limit child is priced
# to take from the book its instrument displays (ADR-0086); and a feed's recorded
# orders, with how what they offer is shared among those they meet (ADR-0087).
from alphalab.runtime.execution_pipeline import (
    ContextFactory,
    ExecutionPipeline,
    ExecutionPipelineState,
    ExecutionRouting,
    _as_met,
    _child_to_take,
    _close_alone,
    _missed_open,
    _orders_shown,
    _queue_observation,
    _Reached,
    _recorded_orders,
    _share_out,
    _shown_book,
)
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState

__all__ = [
    "ALGORITHM_BOOK_SCHEMA",
    "EXECUTION_PLAN_SCHEME",
    "AlgorithmAssignment",
    "AlgorithmBook",
    "ChildFill",
    "ExecutionPlan",
    "ExecutionPlanError",
    "FinishedParent",
    "VenueCheck",
    "algorithmic_run",
    "book_from_primitives",
    "capture_book",
    "finish",
    "work",
]

#: Scheme tag of an execution plan's identity.
EXECUTION_PLAN_SCHEME: Final = "alphalab.execution_plan.v1"

#: The version of the primitives :func:`capture_book` writes for a book with a
#: child still to meet a displayed book (v4.4, ADR-0086), or an instant counted
#: in whole nanoseconds (ADR-0092).
ALGORITHM_BOOK_SCHEMA: Final = 2

#: What a book with neither is written as, and every book was before v4.4.
_WITHOUT_ARRIVALS: Final = 1

_ZERO = Decimal("0")


class ExecutionPlanError(BacktestError):
    """A plan, or a book written under one, that cannot be used as given."""


def _digest(lines: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# The plan
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class AlgorithmAssignment:
    """How the parents of one asset -- or of every asset -- are worked.

    Attributes:
        algorithm: The configuration, as :mod:`alphalab.execution.algorithms`
            states it.
        window_seconds: How long each parent is worked, from the instant it was
            placed. A parent with an earlier expiry is worked until then.
        quantity_increment: The smallest unit a child trades in -- a share, a
            contract, a lot. No default: it is a market convention. A parent
            that is not a whole number of them is rejected.

    Raises:
        ExecutionPlanError: If the window is not a positive finite number of
            seconds, the increment is not positive, or the algorithm sends
            children after its window (``Participation`` with
            ``COMPLETE_AT_END``), which a historical run does not model.
    """

    algorithm: ExecutionAlgorithm
    window_seconds: float
    quantity_increment: Decimal

    def __post_init__(self) -> None:
        window = self.window_seconds
        if isinstance(window, bool) or not isinstance(window, int | float):
            raise ExecutionPlanError(f"window_seconds must be a number, got {window!r}.")
        if not math.isfinite(window) or window <= 0:
            raise ExecutionPlanError(f"A window of {window!r} seconds contains no time to trade.")
        if not isinstance(self.quantity_increment, Decimal) or not self.quantity_increment > _ZERO:
            raise ExecutionPlanError(
                f"A quantity increment of {self.quantity_increment!r} is not a unit."
            )
        algorithm = self.algorithm
        if not isinstance(algorithm, TWAP | VWAP | Participation | Slicing | Iceberg):
            raise ExecutionPlanError(f"{algorithm!r} is not an execution algorithm.")
        if (
            isinstance(algorithm, Participation)
            and algorithm.at_end is IncompletePolicy.COMPLETE_AT_END
        ):
            raise ExecutionPlanError(
                "Participation with COMPLETE_AT_END sends a child after its window closes; a "
                "historical run works no child beyond its window. Use LEAVE_UNFILLED, and the "
                "quantity not filled is reported unfilled."
            )

    def _render(self) -> list[str]:
        return [
            f"algorithm={algorithm_configuration_id(self.algorithm)}",
            f"window={self.window_seconds!r}",
            f"increment={canonical_text(self.quantity_increment)}",
        ]


@dataclass(frozen=True, slots=True)
class VenueCheck:
    """What every child is checked against before it trades: the venue's declaration.

    Each child is checked as a ``DAY`` order of its own type, side and quantity,
    on the asset class and listing exchange its instrument record declares,
    short selling derived from the position held before it -- the check
    :func:`~alphalab.runtime.broker_routing.route_child_order` makes on the live
    path. A child the venue does not declare it can take is rejected, which
    stops the algorithm.

    Attributes:
        declaration: The venue's declared capabilities.
        account_id: The account the children are sent under.
        features: Venue-level capabilities the children depend on.
    """

    declaration: CapabilityDeclaration
    account_id: str
    features: frozenset[Capability] = frozenset()

    def __post_init__(self) -> None:
        if not self.account_id.strip():
            raise ExecutionPlanError("A capability check names no account.")


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """Which algorithm works which parents, in a historical run.

    A plan with a ``default``, or one ``by_asset``, works every order of the run. One with
    neither, and assignments ``by_name`` alone, works the orders that name one
    (:attr:`~alphalab.common.order_terms.OrderTerms.algorithm`), and every other meets the
    market as in a run with no plan: a stop, an auction order, a package (v4.5, ADR-0126).

    Attributes:
        default: The assignment for every asset ``by_asset`` does not name, or
            ``None`` -- a parent in an asset with no assignment is rejected.
        by_asset: ``(asset_id, assignment)`` pairs, one per asset; held sorted.
        capabilities: The venue declaration each child is checked against, or
            ``None`` for no check.
        by_name: ``(name, assignment)`` pairs, one per name; held sorted. An order that names
            one is worked by it whatever its asset, and one that names another is rejected.

    Raises:
        ExecutionPlanError: If the plan assigns nothing, or names an asset or an assignment
            twice, or one by a blank.
    """

    default: AlgorithmAssignment | None = None
    by_asset: tuple[tuple[str, AlgorithmAssignment], ...] = ()
    capabilities: VenueCheck | None = None
    by_name: tuple[tuple[str, AlgorithmAssignment], ...] = ()
    _assignments: Mapping[str, AlgorithmAssignment] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        pairs = tuple(sorted(self.by_asset, key=lambda pair: pair[0]))
        assets = [asset for asset, _ in pairs]
        if len(set(assets)) != len(assets):
            raise ExecutionPlanError(f"An execution plan names {assets} with repeats.")
        named = tuple(sorted(self.by_name, key=lambda pair: pair[0]))
        names = [name for name, _ in named]
        if len(set(names)) != len(names) or not all(name.strip() for name in names):
            raise ExecutionPlanError(
                f"An execution plan names each assignment once, and by something, got {names}."
            )
        if self.default is None and not pairs and not named:
            raise ExecutionPlanError(
                "An execution plan assigns no algorithm, so it would work no parent."
            )
        object.__setattr__(self, "by_asset", pairs)
        object.__setattr__(self, "by_name", named)
        object.__setattr__(self, "_assignments", dict(pairs))

    def assignment_for(self, asset_id: str, name: str | None = None) -> AlgorithmAssignment | None:
        """The assignment working a parent in ``asset_id`` that names ``name``, or ``None``."""

        if name is not None:
            return dict(self.by_name).get(name)
        return self._assignments.get(asset_id, self.default)

    @property
    def routing(self) -> ExecutionRouting:
        """How a run under the plan routes: every order to it, or those that name one alone."""

        whole = self.default is not None or self.by_asset
        return ExecutionRouting.ALGORITHMIC if whole else ExecutionRouting.NAMED

    @property
    def plan_id(self) -> str:
        """SHA-256 over every assignment and the capability check."""

        lines = [EXECUTION_PLAN_SCHEME]
        if self.default is not None:
            lines.extend(f"default.{line}" for line in self.default._render())
        for asset, assignment in self.by_asset:
            lines.extend(f"asset.{asset!r}.{line}" for line in assignment._render())
        for name, assignment in self.by_name:
            lines.extend(f"name.{name!r}.{line}" for line in assignment._render())
        check = self.capabilities
        if check is not None:
            lines.append(f"capabilities={check.declaration.declaration_id}")
            lines.append(f"account={check.account_id!r}")
            lines.append(f"features={sorted(str(f) for f in check.features)}")
        return _digest(lines)


# --------------------------------------------------------------------------- #
# The book
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ChildFill:
    """One child's fill, as the parent's books received it.

    Attributes:
        child_id: The child, ``"<parent>/<sequence>"``.
        parent_order_id: The parent OMS order the fill settled on.
        execution_id: The execution report's id -- the one the parent's OMS,
            portfolio and trade record carry.
        quantity: What filled.
        price: At what price, costs included.
        commission: The cash charges the report carried.
        timestamp: The event it filled at.
    """

    child_id: str
    parent_order_id: str
    execution_id: str
    quantity: Decimal
    price: Decimal
    commission: Decimal
    timestamp: float


@dataclass(frozen=True, slots=True)
class FinishedParent:
    """A parent the book no longer works, and why.

    Attributes:
        order_id: The parent OMS order.
        status: Its final OMS status.
        at: When it ended.
        reason: Why -- the algorithm's, or the book's own when it never worked it.
        algorithm: The algorithm's final state, or ``None`` for a parent rejected
            before an algorithm started.
    """

    order_id: str
    status: OrderStatus
    at: float
    reason: str
    algorithm: AlgorithmState | None


@dataclass(frozen=True, slots=True)
class AlgorithmBook:
    """Every parent a run's execution plan has worked, works, or refused. A value.

    Attributes:
        plan: The plan.
        working: The algorithm working each open parent, by parent order id, in
            the order the parents were adopted.
        finished: Every parent ended, by parent order id, in the order they ended.
        fills: Every child fill, in the order the books received them.
        arriving: The working limit children, by child id, that are to take where
            they reach the market and have still to: released to trade from a later
            event with the market already within their limit, or priced to take from
            a displayed book while none stood (v4.4, ADR-0086, V44-F58).
    """

    plan: ExecutionPlan
    working: PersistentMap[str, AlgorithmState] = field(default_factory=PersistentMap)
    finished: PersistentMap[str, FinishedParent] = field(default_factory=PersistentMap)
    fills: AppendOnlyLog[ChildFill] = field(default_factory=AppendOnlyLog)
    arriving: frozenset[str] = frozenset()

    @property
    def incomplete(self) -> tuple[AlgorithmState, ...]:
        """Algorithms still working a parent: what a run that ended now left unexecuted."""

        return tuple(self.working.values())

    def algorithm_for(self, parent_order_id: str) -> AlgorithmState | None:
        """The algorithm that worked, or works, a parent; ``None`` if none did."""

        working = self.working.get(parent_order_id)
        if working is not None:
            return working
        finished = self.finished.get(parent_order_id)
        return None if finished is None else finished.algorithm

    def fills_of(self, parent_order_id: str) -> tuple[ChildFill, ...]:
        """A parent's child fills, in order."""

        return tuple(f for f in self.fills if f.parent_order_id == parent_order_id)


# --------------------------------------------------------------------------- #
# Working the book at a market event
# --------------------------------------------------------------------------- #


def _event_asset(event: MarketEvent) -> str | None:
    if isinstance(event, BarClosed):
        return event.bar.asset_id
    if isinstance(event, QuoteReceived):
        return event.quote.asset_id
    if isinstance(event, TickReceived | TradeReceived):
        return event.tick.asset_id
    return None


def _printed_volume(event: MarketEvent) -> Decimal | None:
    """What the event says traded: a bar's volume, a print's quantity; a quote, nothing."""

    if isinstance(event, BarClosed):
        return event.bar.volume
    if isinstance(event, TickReceived | TradeReceived):
        return event.tick.quantity
    return None


def _request_of(pipeline: ExecutionPipelineState, parent: OMSOrder) -> OrderRequest:
    """The parent as the algorithm reads it: the request the OMS order was placed from."""

    order_id = str(parent.order_id.value)
    return OrderRequest(
        order_id=order_id,
        strategy_id=parent.strategy_id,
        asset_id=parent.asset_id,
        side=parent.side,
        quantity=parent.quantity,
        price=Decimal(parent.metadata["reference_price"]),
        timestamp=parent.created_at,
        contributions=AllocationEngine.contributions_for(pipeline.allocation, order_id),
        terms=parent.terms,
    )


def _end(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    parent: OMSOrder,
    status: OrderStatus,
    at: float,
    reason: str,
    algorithm: AlgorithmState | None,
) -> tuple[AlgorithmBook, ExecutionPipelineState]:
    """End a parent, once: through the pipeline when it is still open, then in the book."""

    order_id = str(parent.order_id.value)
    final = status
    if parent.is_open:
        if status is OrderStatus.REJECTED and parent.filled_quantity > _ZERO:
            # The OMS does not reject an order that has traded; what is left of
            # it is cancelled instead, and the reason says why.
            final = OrderStatus.CANCELLED
        pipeline = ExecutionPipeline.apply_terminal_outcome(pipeline, parent, final, at, reason)
    else:
        final = parent.status
    return (
        replace(
            book,
            working=book.working.delete(order_id) if order_id in book.working else book.working,
            finished=book.finished.set(
                order_id, FinishedParent(order_id, final, at, reason, algorithm)
            ),
        ),
        pipeline,
    )


def _venues_largest(pipeline: ExecutionPipelineState, asset_id: str) -> Decimal | None:
    """The most one order in ``asset_id`` may be for, where its lots state it (ADR-0130)."""

    registry = pipeline.config.instruments
    record = None if registry is None else registry.instruments.get(asset_id)
    if record is None or record.economics is None or record.economics.lot is None:
        return None
    return record.economics.lot.maximum_quantity


def _adopt(
    book: AlgorithmBook, pipeline: ExecutionPipelineState, asset_id: str, at: float
) -> tuple[AlgorithmBook, ExecutionPipelineState]:
    """Start an algorithm on every parent placed in ``asset_id`` since the book last looked."""

    for oms_id in pipeline.oms.working_orders_for(asset_id):
        order_id = str(oms_id.value)
        if order_id in book.working or order_id in book.finished:
            continue
        parent = pipeline.oms.orders.find(oms_id)
        named = parent.metadata.get(_ALGORITHM)
        if not pipeline.config.routing.works(named):
            continue  # the run's own to fill (ADR-0126)
        assignment = book.plan.assignment_for(asset_id, named)
        if assignment is None and named is not None:
            book, pipeline = _end(
                book,
                pipeline,
                parent,
                OrderStatus.REJECTED,
                at,
                f"The order asks to be worked by {named!r}, and the run's execution plan names "
                "no such assignment.",
                None,
            )
            continue
        if assignment is None:
            book, pipeline = _end(
                book,
                pipeline,
                parent,
                OrderStatus.REJECTED,
                at,
                f"No execution algorithm is assigned to {asset_id}; a run that works its "
                "orders in children does not fill one whole.",
                None,
            )
            continue
        start = parent.created_at
        end = start + assignment.window_seconds
        if parent.expire_at is not None:
            end = min(end, parent.expire_at)
        try:
            algorithm = start_algorithm(
                _request_of(pipeline, parent),
                assignment.algorithm,
                AlgorithmTerms(
                    start=start,
                    end=end,
                    quantity_increment=assignment.quantity_increment,
                    order_type=parent.order_type,
                    limit_price=parent.limit_price,
                    largest_child=_venues_largest(pipeline, asset_id),
                ),
            )
        except ExecutionValidationError as refused:
            book, pipeline = _end(
                book,
                pipeline,
                parent,
                OrderStatus.REJECTED,
                at,
                f"The execution algorithm cannot work this parent: {refused}",
                None,
            )
            continue
        book = replace(book, working=book.working.set(order_id, algorithm))
    return book, pipeline


def _capability_refusal(
    check: VenueCheck | None, pipeline: ExecutionPipelineState, child: ChildOrder
) -> str | None:
    if check is None:
        return None
    registry = pipeline.config.instruments
    record = None if registry is None else registry.record_for(child.asset_id)
    if record is None:
        return (
            f"Child {child.child_id} cannot be checked against the venue's declaration: no "
            f"instrument record declares {child.asset_id}'s asset class and listing exchange."
        )
    held = pipeline.portfolio.positions.get(child.asset_id)
    report = check_compatibility(
        order_requirements(
            asset_class=record.asset_type,
            listing_venue=record.exchange,
            account_id=check.account_id,
            order_type=child.order_type,
            time_in_force=TimeInForce.DAY,
            side=child.side,
            quantity=child.quantity,
            position_before=_ZERO if held is None else held.quantity,
            extended_hours=False,
            bracket_orders=False,
            margin=False,
            features=check.features,
        ),
        check.declaration,
    )
    if report.status is Compatibility.COMPATIBLE:
        return None
    failing = [c.requirement for c in report.checks if c.support is not Support.SUPPORTED]
    return (
        f"Child {child.child_id} is {report.status} with the venue's declaration: "
        f"{', '.join(failing)}."
    )


def _turn(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    algorithm: AlgorithmState,
    child: ChildOrder,
    event: MarketEvent,
    rates: FxRates,
    fill_policy: FillPolicy,
    *,
    arriving: bool,
    late: bool = False,
    opening: bool = False,
    queue_turn: QueueTurn | None = None,
    modelled: bool = False,
) -> tuple[AlgorithmBook, ExecutionPipelineState, AlgorithmState]:
    """One child's turn at ``event``: its fill settled on the parent, its outcome booked.

    ``modelled`` says that the run's queue model answers for what the child meets at its
    first turn (:func:`_met_by_its_model`), so one kept from trading here waits for nothing.
    """

    progress = algorithm.children[child.child_id]
    turn = ExecutionPipeline.work_child(
        pipeline,
        child,
        progress.working,
        event,
        fill_policy,
        rates,
        arriving=arriving,
        late=late,
        opening=opening,
        queue_turn=queue_turn,
    )
    fills = book.fills
    for report in turn.reports:
        algorithm = record_child_execution(
            algorithm, child.child_id, report.execution_id, report.fill_quantity, report.timestamp
        )
        fills = fills.append(
            ChildFill(
                child.child_id,
                child.parent_order_id,
                report.execution_id,
                report.fill_quantity,
                report.fill_price,
                report.commission,
                report.timestamp,
            )
        )
    if turn.outcome is not None and turn.outcome is not OrderStatus.FILLED:
        algorithm = record_child_outcome(algorithm, child.child_id, turn.outcome, event.timestamp)
    waiting = book.arriving
    if turn.waits and not modelled and _queued_child(child):
        waiting |= {child.child_id}
    elif (arriving or opening) and waiting:
        waiting -= {child.child_id}
    return replace(book, fills=fills, arriving=waiting), turn.state, algorithm


def _work_parent(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    order_id: str,
    event: MarketEvent,
    rates: FxRates,
    fill_policy: FillPolicy,
    queue: QueueBook | None,
    seen: _Seen | None,
    before: MarketState,
) -> tuple[AlgorithmBook, ExecutionPipelineState, QueueBook | None]:
    at = event.timestamp
    algorithm = book.working[order_id]
    parent = pipeline.oms.orders.find(_oms_id(order_id))
    same_event = pipeline.config.fill_timing is FillTiming.SAME_EVENT

    if not parent.is_open:
        # The run ended it -- a split, a settlement -- so the algorithm stops.
        algorithm = _cancel_working(algorithm, at, f"The run ended the parent: {parent.status}.")
        return (
            *_end(book, pipeline, parent, parent.status, at, algorithm.reason, algorithm),
            queue,
        )

    # Children past their slice, or the window, expire before anything trades.
    for child in algorithm.working_children:
        if _past_its_slice(algorithm, child, event):
            algorithm = record_child_outcome(algorithm, child.child_id, OrderStatus.EXPIRED, at)

    modelled = _met_by_its_model(pipeline, seen)
    # Children released before this event -- or at it, under SAME_EVENT -- trade:
    # under a queue model, a resting limit child from where the event leaves its
    # place in its level (ADR-0061).
    for child in algorithm.working_children:
        if child.released_at < at or (same_event and child.released_at == at):
            turn = None
            # A bar that opened before the child was released shows it its close alone.
            late = isinstance(event, BarClosed) and _missed_open(
                pipeline, event.bar, before, child.released_at, child.released_at
            )
            # One priced to take meets its first displayed book as one that takes
            # from it, and joins its level's queue with what it leaves (ADR-0086). Where
            # none is displayed it takes at the first price it meets, which is the open
            # of a bar it was there for (V44-F58).
            arriving = child.child_id in book.arriving
            opening = (
                arriving
                and isinstance(event, BarClosed)
                and not late
                and _shown_book(pipeline, event, child.asset_id) is None
            )
            arriving = arriving and not opening
            queued = queue is not None and seen is not None and _queued_child(child)
            if queued and not arriving:
                assert queue is not None and seen is not None  # as queued says
                if seen.turns is None:
                    working = algorithm.children[child.child_id].working
                    shown = seen.observation
                    shown = _close_alone(event, shown.orders) if late else shown
                    queue, turn = _advance_child(queue, child, working, shown)
                else:
                    turn = seen.turns[child.child_id]
            book, pipeline, algorithm = _turn(
                book,
                pipeline,
                algorithm,
                child,
                event,
                rates,
                fill_policy,
                arriving=arriving,
                late=late,
                opening=opening,
                queue_turn=turn,
                modelled=modelled,
            )
            if queued and arriving:
                assert queue is not None and seen is not None  # as queued says
                queue = _join_child(queue, book, pipeline, algorithm, child, seen.observation)

    # One whose slice was this bar has had its turn, and what is left of it goes with the slice.
    for child in algorithm.working_children:
        if _over(algorithm, child, at):
            algorithm = record_child_outcome(algorithm, child.child_id, OrderStatus.EXPIRED, at)

    if not algorithm.is_terminal:
        volumes: tuple[IntervalVolume, ...] = ()
        if isinstance(algorithm.algorithm, Participation):
            since = (
                algorithm.terms.start
                if algorithm.observed_until is None
                else algorithm.observed_until
            )
            until = min(at, algorithm.terms.end)
            if until > since:
                volumes = (IntervalVolume(since, until, _printed_volume(event)),)
        algorithm, released = release_children(algorithm, at, volumes)
        for child in released:
            refusal = _capability_refusal(book.plan.capabilities, pipeline, child)
            if refusal is not None:
                algorithm = record_child_outcome(
                    algorithm, child.child_id, OrderStatus.REJECTED, at
                )
                algorithm = replace(algorithm, reason=refusal)
                continue
            if same_event:
                book, pipeline, algorithm = _turn(
                    book,
                    pipeline,
                    algorithm,
                    child,
                    event,
                    rates,
                    fill_policy,
                    arriving=True,
                    modelled=modelled,
                )
            elif not modelled and _child_to_take(pipeline, child, event):
                book = replace(book, arriving=book.arriving | {child.child_id})
            if queue is not None and seen is not None and _queued_child(child):
                if not same_event and seen.observation.orders is not None:
                    continue  # it has met no recorded order yet, and joins where it does
                # Resting from the event it was placed at, it joins its level's
                # queue there, as a resting limit order does (ADR-0061).
                queue = _join_child(queue, book, pipeline, algorithm, child, seen.observation)

    return (*_worked(book, pipeline, order_id, algorithm, at), queue)


def _met_by_its_model(pipeline: ExecutionPipelineState, seen: _Seen | None) -> bool:
    """Whether the run's queue model says itself what a child meets at its first turn.

    One that reads the recorded orders does (ADR-0087), in a run that walks no book.
    """

    if seen is None or pipeline.execution.walked is not None:
        return False
    return seen.observation.orders is not None


def _worked(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    order_id: str,
    algorithm: AlgorithmState,
    at: float,
) -> tuple[AlgorithmBook, ExecutionPipelineState]:
    """The book after an event's work on a parent, which is ended with its algorithm."""

    if not algorithm.is_terminal:
        return replace(book, working=book.working.set(order_id, algorithm)), pipeline
    if algorithm.working_children:
        algorithm = _cancel_working(algorithm, at, algorithm.reason)
    parent = pipeline.oms.orders.find(_oms_id(order_id))
    status = {
        AlgorithmStatus.COMPLETED: OrderStatus.FILLED,
        AlgorithmStatus.EXPIRED: OrderStatus.EXPIRED,
        AlgorithmStatus.CANCELLED: OrderStatus.CANCELLED,
        AlgorithmStatus.FAILED: OrderStatus.REJECTED,
    }[algorithm.status]
    return _end(book, pipeline, parent, status, at, algorithm.reason, algorithm)


def _queued_child(child: ChildOrder) -> bool:
    """Whether a queue model governs ``child``: a limit child, which can rest (ADR-0061)."""

    return child.order_type is OrderType.LIMIT and child.limit_price is not None


def _over(algorithm: AlgorithmState, child: ChildOrder, at: float) -> bool:
    """Whether ``child``'s slice, or its parent's window, has ended by ``at``."""

    return at >= algorithm.terms.end or (child.expires_at is not None and at >= child.expires_at)


def _past_its_slice(algorithm: AlgorithmState, child: ChildOrder, event: MarketEvent) -> bool:
    """Whether ``child`` expires before anything trades at ``event``, its slice over.

    But for a bar that is the slice: one no shorter than it, which closes as it ends and opened
    no sooner than the child was there. All of its trades were in the slice, and the child is
    judged by them before it expires. Until v4.5 it was not, so an algorithm whose slices were
    as long as its bars filled nothing (V45-F51).
    """

    at = event.timestamp
    if not _over(algorithm, child, at):
        return False
    if not isinstance(event, BarClosed):
        return True
    seconds = event.bar.timeframe.seconds
    if seconds is None or child.released_at > at - seconds:
        return True
    start, end = algorithm.terms.start, algorithm.terms.end
    if algorithm.schedule is not None:
        _, current = algorithm.schedule.target_at(child.released_at)
        if current is not None:
            start, end = current.start, min(end, current.end)
    return at != end or end - start > seconds


def _children_seen(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    queue: QueueBook,
    event: MarketEvent,
    asset_id: str,
    before: MarketState,
    change: DepthOrderEvent | None,
) -> tuple[QueueBook, _Seen]:
    """What ``event`` shows ``queue``'s model of ``asset_id``, and the places it leaves.

    What :func:`~alphalab.runtime._pipeline.queues._queue_sight` is for a run's own
    orders: at an event of a feed whose orders the model reads, each limit child
    resting there, of whichever parent, has its turn decided in one pass.
    """

    if not reads_orders(queue.model):
        return queue, _Seen(_queue_observation(event))
    orders = _recorded_orders(pipeline.market, asset_id, before, change)
    if orders is None:
        return queue, _Seen(_queue_observation(event))
    observation = _orders_shown(queue, event, orders, _resting_children(book))
    if orders.change is None:
        return queue, _Seen(observation)
    at = event.timestamp
    same_event = pipeline.config.fill_timing is FillTiming.SAME_EVENT
    turns: dict[str, QueueTurn] = {}
    resting: list[_Reached[str]] = []
    for order_id, algorithm in book.working.items():
        if algorithm.parent.asset_id != asset_id:
            continue
        if not pipeline.oms.orders.find(_oms_id(order_id)).is_open:
            continue
        for child in algorithm.working_children:
            limit, key = child.limit_price, child.child_id
            there = child.released_at < at or (same_event and child.released_at == at)
            if limit is None or not there or key in book.arriving or not _queued_child(child):
                continue
            if _past_its_slice(algorithm, child, event):
                continue
            working = algorithm.children[key].working
            shown = _as_met(pipeline, asset_id, limit, observation)
            queue, turns[key] = _advance_child(queue, child, working, shown)
            resting.append(_Reached(key, child.side, limit, child.released_at, working))
    _share_out(turns, resting)
    return queue, _Seen(observation, turns)


def _fill_met_children(
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    order_id: str,
    event: MarketEvent,
    rates: FxRates,
    fill_policy: FillPolicy,
    seen: _Seen,
) -> tuple[AlgorithmBook, ExecutionPipelineState]:
    """Fill what an event with no price has recorded orders meet of a parent's children.

    Its schedule and its expiry wait for an event that prices the instrument; what
    met a resting child would have gone by then (ADR-0087).
    """

    algorithm = book.working[order_id]
    for child in algorithm.working_children:
        turn = None if seen.turns is None else seen.turns.get(child.child_id)
        if turn is None or turn.reach is None:
            continue
        book, pipeline, algorithm = _turn(
            book,
            pipeline,
            algorithm,
            child,
            event,
            rates,
            fill_policy,
            arriving=False,
            queue_turn=turn,
        )
    return _worked(book, pipeline, order_id, algorithm, event.timestamp)


def _join_child(
    queue: QueueBook,
    book: AlgorithmBook,
    pipeline: ExecutionPipelineState,
    algorithm: AlgorithmState,
    child: ChildOrder,
    observation: QueueObservation,
) -> QueueBook:
    """``queue`` with ``child`` joined at this event, when it now rests in its level.

    By its own key, with what of it still works (ADR-0070). One ended has no
    place, and one still to take where it reaches the market does not rest yet
    (ADR-0086, V44-F58).
    """

    progress = algorithm.children[child.child_id]
    if progress.outcome is not None or child.child_id in book.arriving:
        return queue
    assert child.limit_price is not None  # a queued child is a limit child
    joined = join_order(
        queue.model,
        child.child_id,
        child.side,
        child.limit_price,
        progress.working,
        _as_met(pipeline, child.asset_id, child.limit_price, observation),
    )
    return queue.placed(child.child_id, joined)


def _advance_child(
    queue: QueueBook, child: ChildOrder, working: Decimal, observation: QueueObservation
) -> tuple[QueueBook, QueueTurn]:
    """``child``'s place after an event, and the model's answer for its turn there.

    From where it stood -- or, for a child that has not joined, from an unknown
    queue, as for an order that has not (FUT-011). A model that reads the order is
    told the child's key and what of it is ``working``, as it is an order's
    (ADR-0070, V44-F25).
    """

    limit = child.limit_price
    assert limit is not None  # a queued child is a limit child
    held = queue.position_of(child.child_id)
    position = held
    if position is None or position.limit_price != limit:
        position = unplaced(queue.model, limit)
    turn = advance_order(queue.model, child.child_id, position, child.side, working, observation)
    if turn.position is not held and turn.position != held:
        queue = queue.placed(child.child_id, turn.position)
    return queue, turn


def _resting_children(book: AlgorithmBook) -> Iterable[str]:
    """Each working limit child: those a queue book keeps places for."""

    for algorithm in book.working.values():
        for child in algorithm.working_children:
            if _queued_child(child):
                yield child.child_id


def _oms_id(order_id: str) -> OrderId:
    """The OMS key of a parent the book names by its text id."""

    return OrderId(UUID(order_id))


def _cancel_working(algorithm: AlgorithmState, at: float, reason: str) -> AlgorithmState:
    """Stop an algorithm, with every child still working booked cancelled."""

    working = algorithm.working_children
    if not algorithm.is_terminal:
        algorithm, working = cancel_algorithm(algorithm, at, reason)
    for child in working:
        algorithm = record_child_outcome(algorithm, child.child_id, OrderStatus.CANCELLED, at)
    return algorithm


#: How a run with an execution plan routes.
_PLANNED: Final = (ExecutionRouting.ALGORITHMIC, ExecutionRouting.NAMED)


def algorithmic_run(
    config: RunConfig, plan: ExecutionPlan | None, mode: ExecutionMode
) -> tuple[RunConfig, AlgorithmBook | None]:
    """The configuration a driver runs in ``mode`` under a plan, and the book it starts with.

    A plan routes the run ``ALGORITHMIC``, or ``NAMED`` when it works only the orders that
    name an assignment (:attr:`ExecutionPlan.routing`); no plan leaves the routing to the
    mode. A configuration that routes either with no plan is refused: an
    order would be held, and none worked.

    Raises:
        ExecutionPlanError: If the configuration routes ``ALGORITHMIC`` or ``NAMED`` and no
            plan is given.
    """

    if plan is None:
        if config.pipeline.routing in _PLANNED:
            raise ExecutionPlanError(
                f"The run routes {config.pipeline.routing.name} and no execution plan was given, "
                "so its orders would be held and none worked. Pass execution=ExecutionPlan(...)."
            )
        return replace(config, mode=mode), None
    pipeline = replace(config.pipeline, routing=plan.routing)
    return replace(config, mode=mode, pipeline=pipeline), AlgorithmBook(plan)


def work(
    book: AlgorithmBook,
    state: RunState,
    event: MarketEvent,
    rates: FxRates = NO_RATES,
    *,
    context_factory: ContextFactory | None = None,
    before: MarketState | None = None,
) -> tuple[AlgorithmBook, RunState]:
    """Work every parent in ``event``'s asset at ``event``, after the run's own step at it.

    Call it with the event a record became -- the
    :attr:`~alphalab.runtime.execution_pipeline.ExecutionPipelineResult.market_event`
    of :meth:`~alphalab.runtime.run.RunEngine.advance` -- and not for a record
    the run skipped. See the module docstring for what happens, in order.
    Given ``context_factory`` (v4.3, ADR-0061), it then tells the strategies
    that define ``on_child_fill`` what their parents' children filled here
    (:meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.deliver_child_fills`),
    and each strategy which of its parents ended (v4.4, ADR-0098), as both historical
    drivers do.

    ``before`` (v4.4) is the market as it stood before the run's step at the
    event, ``state.pipeline.market`` of the state given to
    :meth:`~alphalab.runtime.run.RunEngine.advance`, as both drivers pass it. A
    bar that opened before a child was released gives the child its close alone,
    and the asset's last bar of the same interval, held there, says when a bar
    shorter than its interval opened; without it a bar is taken to be as long as
    its interval.

    Raises:
        ExecutionPlanError: If the run routes neither ``ALGORITHMIC`` nor ``NAMED``.
    """

    book, state, _ = _work(book, state, event, rates, None, context_factory, before)
    return book, state


@dataclass(frozen=True, slots=True)
class _Seen:
    """What an event shows a run's queue model of a plan's children.

    ``turns`` holds every resting child's turn at an event of a feed whose orders
    the model reads one by one, as the run's own orders' are held (ADR-0087);
    ``None`` at any other, where each child's is asked for as its turn comes.
    """

    observation: QueueObservation
    turns: Mapping[str, QueueTurn] | None = None


def _work(
    book: AlgorithmBook,
    state: RunState,
    event: MarketEvent,
    rates: FxRates,
    queue: QueueBook | None,
    context_factory: ContextFactory | None = None,
    before: MarketState | None = None,
    payload: object = None,
) -> tuple[AlgorithmBook, RunState, QueueBook | None]:
    """:func:`work`, under the queue book ``queue`` when one is given (ADR-0061).

    The book that comes back keeps a place for each limit child still working,
    and for nothing else, as a run's own book keeps only orders still working.

    ``payload`` is the record's the event was made from. One of an order-by-order
    feed moves the children's places under a model that reads those orders, and
    may fill them, at an event that prices nothing too: a book with an empty side
    (ADR-0087).
    """

    pipeline = state.pipeline
    if pipeline.config.routing is not book.plan.routing:
        raise ExecutionPlanError(
            f"The execution plan works a run that routes {book.plan.routing.name}; this one "
            f"routes {pipeline.config.routing.name}."
        )
    change = payload if isinstance(payload, DepthOrderEvent) else None
    asset_id = _event_asset(event)
    unpriced = asset_id is None
    if asset_id is None:
        if queue is None or change is None or not reads_orders(queue.model):
            return book, state, queue
        asset_id = change.asset_id
    else:
        book, pipeline = _adopt(book, pipeline, asset_id, event.timestamp)
    fills_before = len(book.fills)
    history_before = len(pipeline.execution.history)
    earlier = pipeline.market if before is None else before
    seen = None
    if queue is not None:
        queue, seen = _children_seen(book, pipeline, queue, event, asset_id, earlier, change)
    policy = state.config.fill_policy
    for order_id, algorithm in tuple(book.working.items()):
        if algorithm.parent.asset_id != asset_id:
            continue
        if unpriced:
            assert seen is not None  # there is a queue
            book, pipeline = _fill_met_children(
                book, pipeline, order_id, event, rates, policy, seen
            )
            continue
        book, pipeline, queue = _work_parent(
            book, pipeline, order_id, event, rates, policy, queue, seen, earlier
        )
    told = len(book.fills) > fills_before or pipeline.execution.untold
    if context_factory is not None and told:
        # The children's fills here, each with the report it settled through, and the
        # parents that ended.
        reports = {r.execution_id: r for r in pipeline.execution.history[history_before:]}
        filled = tuple((f.child_id, reports[f.execution_id]) for f in book.fills[fills_before:])
        pipeline, _ = ExecutionPipeline.deliver_child_fills(
            pipeline, event, filled, context_factory, state.config.fill_policy, rates
        )
    if queue is not None:
        queue = queue.keeping(_resting_children(book))
    if book.arriving:
        book = replace(book, arriving=book.arriving.intersection(_resting_children(book)))
    return book, replace(state, pipeline=pipeline), queue


def finish(book: AlgorithmBook, state: RunState) -> tuple[AlgorithmBook, RunState]:
    """Bring the book up to the run's end: what the run did after each asset's last event.

    A parent placed after its asset's last event -- on the data's last slice, by
    a timer -- is adopted, and starts no child, since no event follows. A
    contract settled after its last record, or a split applied to an asset that
    printed nothing after it, cancels working parents with no event of their
    asset to notice it at; their algorithms are cancelled. A parent still open
    stays working: :attr:`AlgorithmBook.incomplete`.
    """

    pipeline = state.pipeline
    at = state.current_timestamp
    for asset_id in dict.fromkeys(order.asset_id for order in state.working_orders):
        book, pipeline = _adopt(book, pipeline, asset_id, at)
    for order_id, algorithm in tuple(book.working.items()):
        parent = pipeline.oms.orders.find(_oms_id(order_id))
        if parent.is_open:
            continue
        algorithm = _cancel_working(algorithm, at, f"The run ended the parent: {parent.status}.")
        book, pipeline = _end(
            book, pipeline, parent, parent.status, at, algorithm.reason, algorithm
        )
    return book, replace(state, pipeline=pipeline)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _read_decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(value)


def _algorithm_out(algorithm: ExecutionAlgorithm) -> dict[str, Any]:
    # The apportionment is written only when it is not the default, so a book
    # written before v4.4 and one written since without it are the same (FUT-048).
    exact = (
        {"apportionment": algorithm.apportionment.value}
        if isinstance(algorithm, TWAP | VWAP) and algorithm.apportionment is Apportionment.EXACT
        else {}
    )
    if isinstance(algorithm, TWAP):
        return {
            "kind": "twap",
            "slices": algorithm.slices,
            "urgency": str(algorithm.urgency.kappa),
            **exact,
        }
    if isinstance(algorithm, VWAP):
        return {
            "kind": "vwap",
            "source": algorithm.profile.source,
            "intervals": [
                [i.start, i.end, _decimal(i.volume)] for i in algorithm.profile.intervals
            ],
            "missing_volume": algorithm.missing_volume.value,
            "urgency": str(algorithm.urgency.kappa),
            **exact,
        }
    if isinstance(algorithm, Participation):
        return {
            "kind": "participation",
            "rate": str(algorithm.rate),
            "min": _decimal(algorithm.min_child_quantity),
            "max": _decimal(algorithm.max_child_quantity),
            "at_end": algorithm.at_end.value,
        }
    if isinstance(algorithm, Slicing):
        return {
            "kind": "slicing",
            "slice_quantity": _decimal(algorithm.slice_quantity),
            "slice_count": algorithm.slice_count,
        }
    randomization = algorithm.randomization
    return {
        "kind": "iceberg",
        "display": str(algorithm.display_quantity),
        "randomization": None
        if randomization is None
        else {"spread": str(randomization.spread), "seed": randomization.seed},
    }


def _algorithm_in(payload: Mapping[str, Any]) -> ExecutionAlgorithm:
    kind = payload["kind"]
    apportionment = Apportionment(payload.get("apportionment", Apportionment.ROUNDED.value))
    if kind == "twap":
        return TWAP(
            int(payload["slices"]),
            Urgency(finite_decimal(payload["urgency"], "urgency")),
            apportionment,
        )
    if kind == "vwap":
        return VWAP(
            VolumeProfile(
                tuple(
                    IntervalVolume(read_instant(s), read_instant(e), _read_decimal(v))
                    for s, e, v in payload["intervals"]
                ),
                payload["source"],
            ),
            MissingVolumePolicy(payload["missing_volume"]),
            Urgency(finite_decimal(payload["urgency"], "urgency")),
            apportionment,
        )
    if kind == "participation":
        return Participation(
            finite_decimal(payload["rate"], "rate"),
            _read_decimal(payload["min"]),
            _read_decimal(payload["max"]),
            IncompletePolicy(payload["at_end"]),
        )
    if kind == "slicing":
        count = payload["slice_count"]
        return Slicing(
            _read_decimal(payload["slice_quantity"]), None if count is None else int(count)
        )
    if kind == "iceberg":
        drawn = payload["randomization"]
        return Iceberg(
            finite_decimal(payload["display"], "display"),
            None
            if drawn is None
            else TrancheRandomization(Decimal(drawn["spread"]), int(drawn["seed"])),
        )
    raise ExecutionPlanError(f"{kind!r} is not an execution algorithm this book can read.")


def _terms_out(terms: OrderTerms) -> dict[str, Any]:
    return {
        "order_type": terms.order_type.name,
        "limit_price": _decimal(terms.limit_price),
        "stop_price": _decimal(terms.stop_price),
        "time_in_force": terms.time_in_force.name,
        "expire_at": terms.expire_at,
    }


def _terms_in(payload: Mapping[str, Any]) -> OrderTerms:
    return OrderTerms(
        order_type=OrderType[payload["order_type"]],
        limit_price=_read_decimal(payload["limit_price"]),
        stop_price=_read_decimal(payload["stop_price"]),
        time_in_force=TimeInForce[payload["time_in_force"]],
        expire_at=None
        if payload["expire_at"] is None
        else finite_instant(payload["expire_at"], "expire_at"),
    )


def _request_out(request: OrderRequest) -> dict[str, Any]:
    return {
        "order_id": request.order_id,
        "strategy_id": request.strategy_id,
        "asset_id": request.asset_id,
        "side": request.side.name,
        "quantity": str(request.quantity),
        "price": str(request.price),
        "timestamp": request.timestamp,
        "contributions": [[c.strategy_id, str(c.quantity)] for c in request.contributions],
        "terms": _terms_out(request.terms),
    }


def _request_in(payload: Mapping[str, Any]) -> OrderRequest:
    return OrderRequest(
        order_id=payload["order_id"],
        strategy_id=payload["strategy_id"],
        asset_id=payload["asset_id"],
        side=Side[payload["side"]],
        quantity=finite_decimal(payload["quantity"], "quantity"),
        price=finite_decimal(payload["price"], "price"),
        timestamp=finite_instant(payload["timestamp"], "timestamp"),
        contributions=tuple(
            StrategyContribution(sid, Decimal(quantity))
            for sid, quantity in payload["contributions"]
        ),
        terms=_terms_in(payload["terms"]),
    )


def _state_out(state: AlgorithmState) -> dict[str, Any]:
    terms = state.terms
    return {
        "parent": _request_out(state.parent),
        "algorithm": _algorithm_out(state.algorithm),
        "terms": {
            "start": terms.start,
            "end": terms.end,
            "increment": str(terms.quantity_increment),
            "order_type": terms.order_type.name,
            "limit_price": _decimal(terms.limit_price),
            # A build before v4.5 that left it out would rebuild another run, and refuse it.
            **({} if terms.largest_child is None else {"largest": str(terms.largest_child)}),
        },
        "algorithm_id": state.algorithm_id,
        "children": [
            {
                "sequence": p.child.sequence,
                "quantity": str(p.child.quantity),
                "released_at": p.child.released_at,
                "expires_at": p.child.expires_at,
                "filled": str(p.filled),
                "outcome": None if p.outcome is None else p.outcome.name,
            }
            for p in state.children.values()
        ],
        "released": str(state.released),
        "filled": str(state.filled),
        "returned": str(state.returned),
        "executions": list(state.executions),
        "observed_volume": str(state.observed_volume),
        "observed_until": state.observed_until,
        "status": state.status.value,
        "reason": state.reason,
        "notes": list(state.notes),
    }


def _state_in(payload: Mapping[str, Any]) -> AlgorithmState:
    recorded = payload["terms"]
    parent = _request_in(payload["parent"])
    algorithm = _algorithm_in(payload["algorithm"])
    terms = AlgorithmTerms(
        start=read_instant(recorded["start"]),
        end=read_instant(recorded["end"]),
        quantity_increment=Decimal(recorded["increment"]),
        order_type=OrderType[recorded["order_type"]],
        limit_price=_read_decimal(recorded["limit_price"]),
        largest_child=_read_decimal(recorded.get("largest")),
    )
    # Asked before it is planned: a damaged count of slices is a schedule no machine can
    # hold, and planning it did not end (v4.4, V44-F74).
    named = _run_id(parent, algorithm, terms)
    if named != payload["algorithm_id"]:
        raise ExecutionPlanError(
            f"An algorithm run recorded as {payload['algorithm_id']} rebuilds as {named}: the "
            "payload was altered, and continuing it would work another order than the one "
            "recorded."
        )
    started = start_algorithm(parent, algorithm, terms)
    children: PersistentMap[str, ChildProgress] = PersistentMap()
    for entry in payload["children"]:
        sequence = int(entry["sequence"])
        child = ChildOrder(
            child_id=f"{started.parent.order_id}/{sequence}",
            parent_order_id=started.parent.order_id,
            sequence=sequence,
            asset_id=started.parent.asset_id,
            side=started.parent.side,
            quantity=finite_decimal(entry["quantity"], "quantity"),
            order_type=started.terms.order_type,
            limit_price=started.terms.limit_price,
            released_at=finite_instant(entry["released_at"], "released_at"),
            expires_at=None
            if entry["expires_at"] is None
            else finite_instant(entry["expires_at"], "expires_at"),
            strategy_id=started.parent.strategy_id,
            contributions=started.parent.contributions,
            algorithm_id=started.algorithm_id,
        )
        outcome = entry["outcome"]
        children = children.set(
            child.child_id,
            ChildProgress(
                child,
                finite_decimal(entry["filled"], "filled"),
                None if outcome is None else OrderStatus[outcome],
            ),
        )
    executions: PersistentSet[str] = PersistentSet()
    for execution_id in payload["executions"]:
        executions = executions.add(execution_id)
    until = payload["observed_until"]
    return replace(
        started,
        children=children,
        released=finite_decimal(payload["released"], "released"),
        filled=finite_decimal(payload["filled"], "filled"),
        returned=finite_decimal(payload["returned"], "returned"),
        executions=executions,
        observed_volume=finite_decimal(payload["observed_volume"], "observed_volume"),
        observed_until=None if until is None else read_instant(until),
        status=AlgorithmStatus(payload["status"]),
        reason=payload["reason"],
        notes=tuple(payload["notes"]),
    )


def _counted(book: AlgorithmBook) -> bool:
    """Whether an instant the book writes counts whole nanoseconds: its plan is supplied, not."""

    return holds_whole_nanoseconds((book.working, book.finished, book.fills))


def capture_book(book: AlgorithmBook) -> dict[str, Any]:
    """The book as plain primitives, for a payload. Read back by :func:`book_from_primitives`.

    Written as every book was before v4.4.0, unless a child has still to meet a
    displayed book or an instant of it counts whole nanoseconds.
    """

    late = bool(book.arriving) or _counted(book)
    return {
        "schema_version": ALGORITHM_BOOK_SCHEMA if late else _WITHOUT_ARRIVALS,
        **({"arriving": sorted(book.arriving)} if late else {}),
        "plan_id": book.plan.plan_id,
        "working": [_state_out(state) for state in book.working.values()],
        "finished": [
            {
                "order_id": f.order_id,
                "status": f.status.name,
                "at": f.at,
                "reason": f.reason,
                "algorithm": None if f.algorithm is None else _state_out(f.algorithm),
            }
            for f in book.finished.values()
        ],
        "fills": [
            [
                f.child_id,
                f.parent_order_id,
                f.execution_id,
                str(f.quantity),
                str(f.price),
                str(f.commission),
                f.timestamp,
            ]
            for f in book.fills
        ],
    }


def book_from_primitives(payload: Mapping[str, Any], plan: ExecutionPlan) -> AlgorithmBook:
    """Read a book :func:`capture_book` wrote, under the plan it was produced by.

    Raises:
        ExecutionPlanError: If the schema version is not this build's, ``plan``
            is not the plan the book was produced under, or an algorithm run
            does not rebuild to its recorded identity.
    """

    version = payload.get("schema_version")
    if version not in (_WITHOUT_ARRIVALS, ALGORITHM_BOOK_SCHEMA):
        raise ExecutionPlanError(
            f"An algorithm book of schema {version!r}; this build reads {_WITHOUT_ARRIVALS} and "
            f"{ALGORITHM_BOOK_SCHEMA}."
        )
    if payload["plan_id"] != plan.plan_id:
        raise ExecutionPlanError(
            f"The book was produced under plan {payload['plan_id']} and plan {plan.plan_id} "
            "was supplied; continuing it would work its parents another way."
        )
    working: PersistentMap[str, AlgorithmState] = PersistentMap()
    for entry in payload["working"]:
        state = _state_in(entry)
        working = working.set(state.parent.order_id, state)
    finished: PersistentMap[str, FinishedParent] = PersistentMap()
    for entry in payload["finished"]:
        recorded = entry["algorithm"]
        finished = finished.set(
            entry["order_id"],
            FinishedParent(
                entry["order_id"],
                OrderStatus[entry["status"]],
                finite_instant(entry["at"], "at"),
                entry["reason"],
                None if recorded is None else _state_in(recorded),
            ),
        )
    fills: AppendOnlyLog[ChildFill] = AppendOnlyLog()
    for child_id, parent_id, execution_id, quantity, price, commission, at in payload["fills"]:
        fills = fills.append(
            ChildFill(
                child_id,
                parent_id,
                execution_id,
                Decimal(quantity),
                Decimal(price),
                Decimal(commission),
                read_instant(at),
            )
        )
    book = AlgorithmBook(plan, working, finished, fills)
    counted = _counted(book)
    if version == _WITHOUT_ARRIVALS:
        if "arriving" in payload:
            raise ExecutionPlanError(
                f"An algorithm book of schema {_WITHOUT_ARRIVALS} names children still to meet a "
                f"displayed book, which only schema {ALGORITHM_BOOK_SCHEMA} does."
            )
        if counted:
            raise ExecutionPlanError(
                f"An algorithm book of schema {_WITHOUT_ARRIVALS} holds an instant counted in "
                f"whole nanoseconds, which only schema {ALGORITHM_BOOK_SCHEMA} states."
            )
        return book
    arriving = frozenset(payload["arriving"])
    unknown = arriving.difference(_resting_children(book))
    if unknown or not (arriving or counted):
        raise ExecutionPlanError(
            "An algorithm book of schema 2 names the limit children still to meet a displayed "
            f"book, and this one names {', '.join(sorted(map(str, unknown))) or 'none'}"
            f"{', which it is not working' if unknown else ''}."
        )
    return replace(book, arriving=arriving)
