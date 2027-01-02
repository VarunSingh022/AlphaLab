"""The live driver: the loop that routes an order and settles the fill it returns.

ADR-0030 named this module before it existed. Its Tier-3 table lists
``TradingSession``, ``BacktestEngine``, ``ReplayBacktest`` and then
"``(later) StreamingDriver, LiveDriver``", and its consequences section records
the gap plainly: "no live driver exists".

Every half of the live path was already here and tested. What nothing owned was
the **cycle**:

.. code-block:: text

    venue fills ---> settle ---> RunEngine.advance ---> route working orders
         ^                                                      |
         +------------------------------------------------------+

:mod:`alphalab.runtime.session` said so against itself -- "a live session driven
by this module still produces working orders and stops" -- and left the caller
to decide when to route, which orders were already routed, where
:class:`~alphalab.broker.state.BrokerState` and
:class:`~alphalab.broker.reconciliation.ExternalOrderMap` lived across steps,
and how to apply what came back. Four decisions, each of which is a way to
duplicate an order at a venue if it is got wrong.

What this module is, and is not
-------------------------------

**It is a driver, on ADR-0030's definition, and it holds no state.** It decides
which record comes next and what clock reading judges it, exactly as
``TradingSession`` does. Every method is a ``@staticmethod`` over an immutable
value, and the value it transforms is an *aggregate*, not a new authority:

============================  ==================================================
:attr:`LiveRunState.run`      the canonical ``RunState`` -- ``RunEngine``'s
:attr:`LiveRunState.broker`   the canonical ``BrokerState`` -- the adapter's
:attr:`LiveRunState.mapping`  the canonical ``ExternalOrderMap`` -- reconciliation's
============================  ==================================================

**There is no second cursor, no second accounting and no second order book.**
``processed``, ``steps``, ``skipped`` and the whole execution state stay on
``RunState``; cash, positions and fills stay on ``ExecutionPipelineState``; the
venue's view stays on ``BrokerState``. This module adds the two facts that
genuinely belong to neither -- what each routing attempt decided, and what each
returning fill turned out to be -- and nothing else.

Broker fields were deliberately **not** added to ``RunState``. ADR-0030 decision
2 fixes it at eight fields, four of which are the continuation, and moving it
would move ``RUN_SNAPSHOT_SCHEMA`` and reshape the envelope a backtest shares.
Venue-side durability has its own envelope; see
:mod:`alphalab.runtime.live_snapshot`.

The order of a step, and why
---------------------------

:meth:`LiveSession.advance` does three things in a fixed order:

1. **Settle** the fills that arrived since the last step. A fill the venue has
   already given us must reach the portfolio *before* the strategy is dispatched,
   or the strategy reads a book that does not know about a position it already
   holds. This is the same rule ``ExecutionPipeline.process_market_event``
   follows when it marks before it dispatches.
2. **Advance** the run over the record, through the canonical step. Unchanged,
   and this module does not reimplement one line of it.
3. **Route** every working order the venue does not already hold. After the
   step, because that is when the orders exist.

How fills arrive is not this module's business
----------------------------------------------

A pull-based adapter's ``poll_executions`` (the reference REST adapter in the
test suite has one) is deliberately not part of
:class:`~alphalab.broker.protocol.BrokerProtocol` -- "how fills
arrive is a venue's business", and a push-based venue delivers the same
:class:`~alphalab.broker.execution.BrokerExecution` values with no polling at
all. So :meth:`LiveSession.advance` *takes* the executions that arrived, and the
caller gets them from a poll, a socket or a callback. Inventing a feed
abstraction here would add a second answer to a question the broker layer has
already answered.

Idempotence, twice over
-----------------------

A venue redelivers fills after a reconnect. Both layers refuse a repeat
independently: :func:`~alphalab.broker.reconciliation.classify_execution` sees
the ``execution_id`` in ``BrokerState.executions`` and returns ``DUPLICATE``,
and :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_execution_report`
is itself idempotent in that id. Nothing here counts on which one fires first.

Determinism
-----------

Nothing in this module reads a wall clock. ``now`` is a parameter, as ADR-0030
decision 4 requires, and every timestamp written comes from a record, a report
or a caller-supplied reading. A live run draws identifiers from the same
``id_scope`` a backtest does, so :mod:`alphalab.runtime.run_snapshot` continues
it unchanged -- with what its venue's adapter drew from it too, since v4.4: an
adapter that names its events from the run's stream did so after the step had
recorded where the stream stood, and a session saved then went on to give those
names again (V44-F48).

An order's name reaches the venue: its handle is derived from it
(:func:`~alphalab.runtime.broker_routing.broker_order_id_for`), so that sending
it again addresses the same order. A seed therefore names a session's orders for
the venue too. Two sessions started from one seed, or one restored from a save
older than the last order it sent, would send different orders under one handle.
:meth:`LiveSession.resume` takes the name of a ``branch`` for that (v4.4,
ADR-0094); ``RunConfig.seed`` left ``None``, its default, has no such question.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from alphalab.alt_data.streaming import ObservationDelivery
from alphalab.broker.events import (
    BrokerConnected,
    BrokerDisconnected,
    BrokerEvent,
    ExecutionReceived,
    Heartbeat,
    OrderAccepted,
    OrderCancelled,
    OrderRejected,
    OrderSubmitted,
)
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import (
    LifecycleDecision,
    VenueEvent,
    apply_venue_event,
    classify_venue_event,
)
from alphalab.broker.order import BrokerOrder, canonical_status
from alphalab.broker.protocol import BrokerProtocol, PackageBroker
from alphalab.broker.reconciliation import (
    ExecutionDecision,
    ExecutionOutcome,
    ExternalOrderMap,
    ReconciliationLog,
    apply_execution,
)
from alphalab.broker.requests import (
    CancelRequest,
    ModifyRequest,
    RequestDecision,
    RequestLedger,
    RequestOutcome,
    issue_cancel,
    issue_modify,
)
from alphalab.broker.state import BrokerState, ConnectionStatus
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.arithmetic import in_accounting_context
from alphalab.common.evolve import evolve
from alphalab.common.ids import current_id_position
from alphalab.common.instant import kept_instant
from alphalab.common.packed import Form, packed_log, packed_map, packing_due
from alphalab.common.persistent_map import PersistentMap
from alphalab.core.capabilities import CompatibilityReport
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.lifecycle import ExecutionEventKind
from alphalab.execution.algorithms import ChildOrder
from alphalab.execution.feedback import VenueAsk
from alphalab.instrument.controls import (
    BandReference,
    DeliveredAuction,
    DeliveredControl,
    PriceBand,
    TradingHalt,
)
from alphalab.market.record import MarketRecord
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import _ALGORITHM
from alphalab.oms.order import Order as OMSOrder
from alphalab.oms.status import OrderStatus, OrderType
from alphalab.portfolio.corporate_actions import CashFlow, Exercise, HoldingExchange, Split
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.risk.surfaces import ObservedSurface
from alphalab.runtime._pipeline.common import _PACKAGE, _PACKAGE_LEGS, _with_unsent
from alphalab.runtime._pipeline.packing import packed_so_far
from alphalab.runtime.broker_routing import (
    ChildOrderBindings,
    ChildRoutingResult,
    RoutingConfig,
    RoutingDecision,
    RoutingRefusal,
    apply_broker_execution,
    child_id_of,
    route_child_order,
    route_order,
    route_package,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import (
    ContextFactory,
    ExecutionPipeline,
    ExecutionPipelineConfig,
    ExecutionPipelineResult,
    PackagesAtVenue,
)
from alphalab.runtime.inputs import InputCursor, InputsReached, TimedInputs
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState

__all__ = [
    "HeardEvent",
    "LiveRunState",
    "LiveSession",
    "LiveStep",
    "RoutedOrder",
    "SettledExecution",
]


@dataclass(frozen=True, slots=True)
class RoutedOrder:
    """One routing attempt, and what the venue boundary decided about it.

    Kept because a refusal is information: ``DISCONNECTED`` means the run held an
    order rather than losing it, and an operator needs to see how many.
    """

    oms_order_id: str
    broker_order_id: str | None
    decision: RoutingDecision

    @property
    def routed(self) -> bool:
        """Whether the order reached the venue."""

        return self.decision.routed


@dataclass(frozen=True, slots=True)
class SettledExecution:
    """One returning fill, what the venue-side ledger made of it, and what the
    portfolio did with it.

    The two are independent, which is why both are recorded.
    :attr:`decision` is the *broker* layer's answer -- ``APPLIED`` the first time
    that ledger sees a fill, ``DUPLICATE`` afterwards, or a break.
    :attr:`fills` is what reached the *portfolio*, which is empty for a break,
    for a fill naming no order this run holds, and for a report the pipeline had
    already applied. See :meth:`LiveSession.settle` for why a ``DUPLICATE`` at
    one layer says nothing about the other.
    """

    execution: BrokerExecution
    decision: ExecutionDecision
    fills: tuple[CoreFill, ...] = ()

    @property
    def booked(self) -> bool:
        """Whether this fill moved the portfolio.

        The question a caller almost always means. ``decision.applied`` is the
        venue-side ledger's answer and is a different one.
        """

        return bool(self.fills)

    @property
    def is_break(self) -> bool:
        """Whether AlphaLab and the venue disagree about this fill."""

        return self.decision.is_break


@dataclass(frozen=True, slots=True)
class HeardEvent:
    """One event a venue reported, and what was made of it (v4.4, ADR-0098).

    Attributes:
        event: The event, as the adapter normalized it.
        decision: What the venue's mirror made of it
            (:func:`~alphalab.broker.lifecycle.apply_venue_event`).
        settled: For a fill, what became of it in the book, as
            :meth:`LiveSession.settle` answers; ``None`` for any other event.
    """

    event: VenueEvent
    decision: LifecycleDecision
    settled: SettledExecution | None = None

    @property
    def is_break(self) -> bool:
        """Whether AlphaLab and the venue disagree about it, for a reconcile to settle."""

        return self.decision.is_break or (self.settled is not None and self.settled.is_break)


@dataclass(frozen=True, slots=True)
class LiveStep:
    """What one live step produced, beyond the run step itself."""

    settled: tuple[SettledExecution, ...] = ()
    routed: tuple[RoutedOrder, ...] = ()
    result: ExecutionPipelineResult | None = None
    events: tuple[BrokerEvent, ...] = ()
    #: The session's place among its timed inputs after the step, when it was given one
    #: (v4.4, ADR-0095): what the next step is given.
    inputs: InputCursor | None = None
    #: What the venue reported before the step, when it was given any, and what was made
    #: of each (v4.4, ADR-0098).
    heard: tuple[HeardEvent, ...] = ()

    @property
    def breaks(self) -> tuple[SettledExecution, ...]:
        """Fills AlphaLab and the venue disagree about.

        A duplicate is not a break -- redelivery is expected. Everything else
        that was refused is.
        """

        heard = tuple(each.settled for each in self.heard if each.settled is not None)
        return tuple(settled for settled in (*self.settled, *heard) if settled.is_break)


@dataclass(frozen=True, slots=True)
class LiveRunState:
    """A live run: the run, the venue connection, and the binding between them.

    An **aggregate of three existing authorities**, not a fourth one. See the
    module docstring for why no field of it duplicates a field of ``RunState``.

    Attributes:
        run: The canonical run. ``RunEngine`` owns every field of it.
        broker: The venue connection as AlphaLab believes it. The adapter owns it.
        routing: How this session addresses and denominates orders at the venue.
            Required since v3.10: it defaulted to a venue called ``"LIVE"``
            denominated in ``"USD"`` (ledger API-003).
        mapping: ``oms_order_id`` <-> ``broker_order_id``. Reconciliation owns it,
            and it is the single answer to "has this order already been sent?"
        reconciliation: Every fill the broker layer refused, kept so none is lost.
        routed: Every routing attempt this run has made, in order.
        settled: Every returning fill this run has seen, in order.
        children: Which venue handles are an execution algorithm's children, and
            of which OMS order (:meth:`LiveSession.route_child`). Held here since
            v3.11 rather than by the caller, and rebuilt exactly from the mirror
            on restore: every child handle names its parent.
        requests: Every cancel and amendment this run has issued
            (:meth:`LiveSession.cancel`, :meth:`LiveSession.amend`), so a retry
            is recognised as one -- across a restart too, since v3.11 persists
            it with the live envelope.
        held: The OMS orders an execution algorithm works (:meth:`LiveSession.hold`):
            never routed whole, only ever through their children. Since v3.11,
            and persisted: a restarted run that forgot a hold would send the
            parent whole on its next step.
        inputs_reached: How far the session has been told its timed inputs, when it
            takes any (v4.4, ADR-0095), and persisted: a timer that fired while the
            market was quiet would otherwise fire again after a restart, since no
            record says that its instant had passed.
    """

    run: RunState
    broker: BrokerState
    routing: RoutingConfig
    mapping: ExternalOrderMap = field(default_factory=ExternalOrderMap)
    reconciliation: ReconciliationLog = field(default_factory=ReconciliationLog)
    routed: AppendOnlyLog[RoutedOrder] = field(default_factory=AppendOnlyLog)
    settled: AppendOnlyLog[SettledExecution] = field(default_factory=AppendOnlyLog)
    children: ChildOrderBindings = field(default_factory=ChildOrderBindings)
    requests: RequestLedger = field(default_factory=RequestLedger)
    held: frozenset[str] = frozenset()
    inputs_reached: InputsReached | None = None

    @property
    def connected(self) -> bool:
        """Whether the venue connection can currently carry an order."""

        return self.broker.connection_status.can_trade

    def _at_venue(self, order: OMSOrder) -> bool:
        order_id = str(order.order_id.value)
        return self.mapping.broker_id_for(order_id) is not None or bool(
            self.children.children_of(order_id)
        )

    def _for_an_algorithm(self, order: OMSOrder) -> bool:
        """Whether ``order`` goes as children alone: it is held, or names how it is worked."""

        return order_text(order.order_id) in self.held or _ALGORITHM in order.metadata

    def _worked_in_children(self, order: OMSOrder) -> bool:
        return self._for_an_algorithm(order) or bool(
            self.children.children_of(order_text(order.order_id))
        )

    @property
    def unrouted_orders(self) -> tuple[OMSOrder, ...]:
        """Working orders to be sent whole that the venue does not hold yet.

        Read from the OMS, the mapping and the algorithm bindings rather than
        stored again, so the run and its venue binding cannot disagree about
        what is outstanding. A parent an execution algorithm is working in
        children is at the venue: until v3.11 the bindings were the caller's,
        this property could not see them, and :meth:`LiveSession.advance` would
        have sent the whole parent as well. A parent :attr:`held` for an
        algorithm is not to be sent whole at all, children or none (ledger
        LIV-001), nor is one whose strategy named its algorithm (v4.5, ADR-0140).
        """

        return tuple(
            order
            for order in self.run.working_orders
            if not self._at_venue(order) and not self._for_an_algorithm(order)
        )

    @property
    def held_orders(self) -> tuple[OMSOrder, ...]:
        """Working orders an execution algorithm is to work, whether or not a child is out yet.

        Those its host held (:meth:`LiveSession.hold`), and those whose strategy named the
        algorithm: ``order.metadata["algorithm"]`` says which (v4.5, ADR-0140).
        """

        return tuple(order for order in self.run.working_orders if self._for_an_algorithm(order))

    @property
    def orders_at_venue(self) -> tuple[OMSOrder, ...]:
        """Working orders the venue holds: bound to a handle, or worked in children."""

        return tuple(order for order in self.run.working_orders if self._at_venue(order))

    @property
    def open_breaks(self) -> tuple[ExecutionDecision, ...]:
        """Fills that need a human or a reconcile to resolve."""

        return self.reconciliation.breaks.to_tuple()


def _oms_order_for(state: LiveRunState, execution: BrokerExecution) -> OMSOrder | None:
    """The OMS order a venue fill belongs to, or ``None`` when it names none.

    The run's own bindings are the only authority for which order a fill belongs
    to: the mapping, for an order sent whole, and :attr:`LiveRunState.children`,
    for one an algorithm works, whose children's fills are its own. Until v4.4
    the second was not read, and a child's fill was recorded and booked nowhere
    (V44-F37). Matching on anything else -- asset, quantity, timestamp -- is
    guessing, and a wrong guess books one order's fill against another.

    The book is then read by **key**, not scanned.
    :class:`~alphalab.oms.book.OrderBook` indexes by ``OrderId`` and v2.2 made
    that index a :class:`~alphalab.common.persistent_map.PersistentMap` for
    exactly this reason; walking ``orders()`` to find one would put a linear
    term back on the fill path that the order book has not had since.

    ``None`` covers both absences and they are deliberately not distinguished:
    a handle the mapping does not know and a handle it knows for an order this
    run no longer holds are the same thing to a caller, which is a
    reconciliation break either way.
    """

    handle = execution.broker_order_id
    oms_order_id = state.mapping.oms_id_for(handle)
    if oms_order_id is None:
        oms_order_id = state.children.parent_of(handle)
    if oms_order_id is None:
        return None
    return _order_named(state, oms_order_id)


def _order_named(state: LiveRunState, oms_order_id: str) -> OMSOrder | None:
    """The order the run holds under ``oms_order_id``, or ``None``."""

    try:
        order_id = OrderId(UUID(oms_order_id))
    except ValueError:
        # A binding whose OMS side is not a UUID did not come from this run;
        # `broker_order_id_for` derives the handle from an OrderId.
        return None
    book = state.run.pipeline.oms.orders
    return book.find(order_id) if book.contains(order_id) else None


# --------------------------------------------------------------------------- #
# What a session keeps of its closed orders, as bytes (v4.4, ADR-0089)
# --------------------------------------------------------------------------- #

_TEXTS: Final = Form()
_REPEATED: Final = frozenset({"symbol", "account_id", "asset_id", "broker_name"})
_BROKER_ORDERS: Final = Form((BrokerOrder,), _REPEATED, "broker_order_id")
_BROKER_EXECUTIONS: Final = Form((BrokerExecution,), _REPEATED, "execution_id")
_BROKER_EVENTS: Final = Form(
    (
        BrokerConnected,
        BrokerDisconnected,
        ExecutionReceived,
        Heartbeat,
        OrderAccepted,
        OrderCancelled,
        OrderRejected,
        OrderSubmitted,
    ),
    _REPEATED,
)
_REQUESTS: Final = Form((CancelRequest, ModifyRequest))
_ROUTED: Final = Form((RoutedOrder, RoutingDecision))
_SETTLED: Final = Form(
    (SettledExecution, BrokerExecution, ExecutionDecision, CoreFill),
    _REPEATED,
)

#: How many entries each part of a session holds before it is packed with the
#: rest: a packed container has a table and a buffer of its own.
_PACK_PART: Final = 64


def _packed(state: LiveRunState) -> LiveRunState:
    """``state`` with what it keeps of the orders that are over held as bytes: an equal one.

    Nothing a late or a repeated fill is judged against goes: the venue's mirror,
    the bindings, the requests and the logs hold what they held, in their order.
    """

    # The mirror is the adapter's: a container of its own kind is left as it is.
    def parts[K, V](entries: PersistentMap[K, V], form: Form, over: Any) -> PersistentMap[K, V]:
        if isinstance(entries, PersistentMap) and packing_due(entries, _PACK_PART):
            return packed_map(entries, form, over)
        return entries

    def log[E](entries: AppendOnlyLog[E], form: Form) -> AppendOnlyLog[E]:
        if isinstance(entries, AppendOnlyLog) and packing_due(entries, _PACK_PART):
            return packed_log(entries, form)
        return entries

    broker, mapping, children = state.broker, state.mapping, state.children
    requests, reconciliation = state.requests, state.reconciliation
    working = {order_text(order_id) for order_id in state.run.pipeline.oms.active_orders}

    def always(*_: object) -> bool:
        return True

    def ended(_: str, order: BrokerOrder) -> bool:
        return order.is_terminal

    def done_with(handle: str, _: object) -> bool:
        order = broker.orders.get(handle)
        return order is None or order.is_terminal

    def not_working(oms_order_id: str, _: object) -> bool:
        return oms_order_id not in working

    return evolve(
        state,
        broker=evolve(
            broker,
            orders=parts(broker.orders, _BROKER_ORDERS, ended),
            executions=parts(broker.executions, _BROKER_EXECUTIONS, always),
            events=log(broker.events, _BROKER_EVENTS),
        ),
        mapping=evolve(
            mapping,
            to_broker=parts(mapping.to_broker, _TEXTS, always),
            to_oms=parts(mapping.to_oms, _TEXTS, always),
        ),
        reconciliation=evolve(
            reconciliation,
            breaks=log(reconciliation.breaks, _SETTLED),
            duplicates=log(reconciliation.duplicates, _SETTLED),
        ),
        routed=log(state.routed, _ROUTED),
        settled=log(state.settled, _SETTLED),
        children=evolve(
            children,
            to_parent=parts(children.to_parent, _TEXTS, always),
            by_parent=parts(children.by_parent, _TEXTS, not_working),
        ),
        requests=evolve(
            requests,
            issued=parts(requests.issued, _REQUESTS, always),
            latest_cancel=parts(requests.latest_cancel, _TEXTS, done_with),
            latest_revision=parts(requests.latest_revision, _TEXTS, done_with),
        ),
    )


# --------------------------------------------------------------------------- #
# The book, once its venue has moved an order (v4.4, ADR-0098)
# --------------------------------------------------------------------------- #

#: What ends an order at a venue, but for its fills.
_ENDED: Final = frozenset({OrderStatus.CANCELLED, OrderStatus.REJECTED, OrderStatus.EXPIRED})
_PRICED: Final = frozenset({OrderType.LIMIT, OrderType.STOP_LIMIT})


def _followed(state: LiveRunState, handle: str, rates: FxRates, reason: str = "") -> LiveRunState:
    """``state`` with the order ``handle`` names, sent whole, as its venue's mirror has it.

    One the mirror holds ended is ended in the book, once the book has every fill the
    mirror counts: a fill still to come is of an order still working. One whose quantity
    or limit the venue changed is changed. A child's handle names no order sent whole.
    """

    oms_order_id = state.mapping.oms_id_for(handle)
    mirror = state.broker.orders.get(handle)
    if oms_order_id is None or mirror is None:
        return state
    order = _order_named(state, oms_order_id)
    if order is None or not order.is_open:
        return state
    pipeline = state.run.pipeline
    at = max(order.updated_at, mirror.updated_at)
    status = canonical_status(mirror.status)
    if status in _ENDED:
        if mirror.filled_quantity != order.filled_quantity:
            return state
        if status is OrderStatus.REJECTED and order.filled_quantity:
            status = OrderStatus.CANCELLED  # what has traded is not rejected: its rest is over
        pipeline = ExecutionPipeline.apply_terminal_outcome(pipeline, order, status, at, reason)
    elif mirror.quantity > order.filled_quantity and (
        mirror.quantity != order.quantity
        or (order.order_type in _PRICED and mirror.price != order.limit_price)
    ):
        limit = mirror.price if order.order_type in _PRICED else None
        pipeline = ExecutionPipeline.apply_amendment(
            pipeline, order, mirror.quantity, limit, at, rates, reason=reason
        )
    else:
        return state
    return evolve(state, run=evolve(state.run, pipeline=pipeline))


def _caught_up(state: LiveRunState, rates: FxRates) -> LiveRunState:
    """Every order at the venue as its mirror has it, whoever told the mirror.

    An adapter may answer a cancel in the mirror it returns, with no event of it. The
    book is not moved inside the call that asked, since a host may end the order itself
    there, as it had to until v4.4.
    """

    current = state
    for order in state.run.working_orders:
        handle = state.mapping.broker_id_for(str(order.order_id.value))
        if handle is not None:
            current = _followed(current, handle, rates)
    return current


def _cancel_refused(state: LiveRunState, event: VenueEvent) -> LiveRunState:
    """The strategies to be told that the venue would not withdraw their order, and why."""

    oms_order_id = state.mapping.oms_id_for(event.broker_order_id)
    order = None if oms_order_id is None else _order_named(state, oms_order_id)
    if order is None or not order.is_open:
        return state
    said = f"The venue did not cancel it: {event.reason or 'it gave no reason'}"
    pipeline = ExecutionPipeline.note_order(state.run.pipeline, order, said)
    return evolve(state, run=evolve(state.run, pipeline=pipeline))


def _asks_sent(
    state: LiveRunState, broker: BrokerProtocol, timestamp: float, rates: FxRates
) -> tuple[LiveRunState, list[BrokerEvent]]:
    """What the strategies asked of orders their venue holds, sent; see ``route_working_orders``."""

    asks = state.run.pipeline.execution.unsent
    if not asks:
        return state, []
    current = state
    waiting: list[VenueAsk] = []
    events: list[BrokerEvent] = []
    for ask in asks:
        order = _order_named(current, ask.order_id)
        if order is None or not order.is_open:
            continue  # it ended before it could be asked
        handle = current.mapping.broker_id_for(ask.order_id)
        if handle is not None and not broker.status(current.broker).can_trade:
            waiting.append(ask)
            continue
        refused = ""
        pipeline = current.run.pipeline
        if handle is None and current._worked_in_children(order):
            refused = (
                "The order is worked in children, by an execution algorithm its caller runs: "
                "what is left of it is the algorithm's to withdraw or change."
            )
        elif handle is None and ask.quantity is None:
            pipeline = ExecutionPipeline.apply_terminal_outcome(
                pipeline, order, OrderStatus.CANCELLED, timestamp, "It had not been sent."
            )
        elif handle is None:
            assert ask.quantity is not None  # not a cancel
            pipeline = ExecutionPipeline.apply_amendment(
                pipeline, order, ask.quantity, ask.limit_price, timestamp, rates
            )
        else:
            current, refused, sent = _asked_of_the_venue(current, broker, ask, handle, timestamp)
            events.extend(sent)
            pipeline = current.run.pipeline
        if refused:
            pipeline = ExecutionPipeline.refuse_ask(pipeline, ask, refused, timestamp)
        current = evolve(current, run=evolve(current.run, pipeline=pipeline))
    pipeline = _with_unsent(current.run.pipeline, tuple(waiting))
    return evolve(current, run=evolve(current.run, pipeline=pipeline)), events


def _asked_of_the_venue(
    state: LiveRunState, broker: BrokerProtocol, ask: VenueAsk, handle: str, timestamp: float
) -> tuple[LiveRunState, str, tuple[BrokerEvent, ...]]:
    """``ask`` sent under its order's next number; and why not, when it could not be."""

    if ask.quantity is None:
        last, _ = state.requests.latest_cancel.get(handle, (0, ""))
        state, decision, events = LiveSession.cancel(
            state, broker, CancelRequest(handle, last + 1, timestamp)
        )
    else:
        price = ask.limit_price
        if price is None:
            price = state.broker.orders[handle].price
        if price < 0:
            return state, "A venue is asked for a limit of nothing or more.", ()
        last, _ = state.requests.latest_revision.get(handle, (0, ""))
        state, decision, events = LiveSession.amend(
            state, broker, ModifyRequest(handle, last + 1, ask.quantity, price, timestamp)
        )
    return state, decision.reason if decision.outcome is RequestOutcome.REFUSED else "", events


def _settled_by(config: ExecutionPipelineConfig) -> str:
    return ", ".join(repr(each) for each in sorted(config.settlement_currencies))


def _require_settled_routing(config: ExecutionPipelineConfig, routing: RoutingConfig) -> None:
    """Refuse a session whose fills would come back in a currency its run does not settle.

    The fill itself is refused where it meets the portfolio (ADR-0028's Seam 2),
    which is after the venue has filled the order. This asks before the venue is
    reached (HIS-018.106). Exact, as every currency comparison here is: a ledger
    keeps ``"usd"`` and ``"USD"`` as two balances.
    """

    if routing.currency not in config.settlement_currencies:
        raise RuntimeValidationError(
            f"This session's fills at {routing.venue!r} are denominated in "
            f"{routing.currency!r} (RoutingConfig.currency), and its run settles in "
            f"{_settled_by(config)}. The first of them would be refused after the venue had "
            "filled the order. Nothing has reached the venue. Name a currency the run settles, "
            f"or add {routing.currency!r} to ExecutionPipelineConfig.also_settles."
        )


def _require_settled_account(config: ExecutionPipelineConfig, broker: BrokerState) -> None:
    """Refuse a venue account held in a currency its run keeps no cash in (HIS-018.106).

    What the session's orders cost is paid from it, and the run would hold no
    balance to set beside it. The mirror keeps the account to this currency for
    as long as it lives: a later report in another is refused.
    """

    account = broker.account
    if account.currency not in config.settlement_currencies:
        raise RuntimeValidationError(
            f"The venue account {account.account_id!r} at {broker.broker_name!r} is denominated "
            f"in {account.currency!r}, and this session's run settles in {_settled_by(config)}. "
            "It pays for the orders the session sends, and the run holds no cash in its "
            "currency to set beside it. Nothing has reached the venue. Open the session on the "
            "account's balance in a currency the run settles, or add "
            f"{account.currency!r} to ExecutionPipelineConfig.also_settles."
        )


def _require_packages_sent(config: ExecutionPipelineConfig, broker: BrokerProtocol) -> None:
    """Refuse a session that sends its packages whole an adapter that cannot (ADR-0138)."""

    if config.packages_at_venue is PackagesAtVenue.WHOLE and not isinstance(broker, PackageBroker):
        raise RuntimeValidationError(
            f"This run sends its venue each package as one order, and {type(broker).__name__} "
            "takes one order at a time: it has no submit_package. Give the session an adapter "
            "that is a PackageBroker, or state PackagesAtVenue.AS_LEGS and have each leg sent "
            "as an order of its own."
        )


def _package_sent(
    state: LiveRunState, broker: BrokerProtocol, leg: OMSOrder, timestamp: float
) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
    """The package ``leg`` is one of sent whole, or what is left of it ended (ADR-0138).

    One that lost a leg before it could be sent -- its host ended an order of its own book while
    the connection was down -- is no longer what its strategy asked for: the rest ends with it.
    """

    named = [_order_named(state, each) for each in leg.metadata[_PACKAGE_LEGS].split(",")]
    legs = [each for each in named if each is not None and each.is_open]
    if len(legs) < len(named):
        pipeline = state.run.pipeline
        why = "Another leg of its package ended before the package was sent."
        for each in legs:
            pipeline = ExecutionPipeline.apply_terminal_outcome(
                pipeline, each, OrderStatus.CANCELLED, timestamp, why
            )
        return evolve(state, run=evolve(state.run, pipeline=pipeline)), (), ()
    result = route_package(
        state.broker, broker, legs, timestamp, state.mapping, config=state.routing
    )
    at_venue: tuple[BrokerOrder | None, ...] = (
        (None,) * len(legs) if result.package is None else result.package.legs
    )
    return (
        evolve(state, broker=result.broker_state, mapping=result.mapping),
        tuple(
            RoutedOrder(
                str(each.order_id.value),
                None if sent is None else sent.broker_order_id,
                result.decision,
            )
            for each, sent in zip(legs, at_venue, strict=True)
        ),
        result.events,
    )


def _furthest(state: LiveRunState, at: float, through: bool) -> InputsReached:
    """How far the session has been told its inputs once it is told them to ``at``."""

    known = state.inputs_reached
    if known is not None and (known.at, known.through) >= (at, through):
        return known
    return InputsReached(kept_instant(at), through)


def _with_names_drawn(state: LiveRunState) -> LiveRunState:
    """``state`` with its run where its identifier stream stands, the adapter having drawn from it.

    A run's step records where the stream had got to; what an adapter mints comes
    after it (:class:`~alphalab.broker.paper.PaperBroker` names four things a
    market order). Read only from the run's own stream -- the one its position or
    its configuration names -- and never back: a call made outside the session's
    scope, or in one opened afresh, leaves the run where it was.
    """

    run = state.run
    known, reached = run.pipeline.id_position, current_id_position()
    if (
        reached.seed is None
        or reached == known
        or reached.seed not in (known.seed, run.config.seed)
        or known.minted_on(reached) > reached.draws
    ):
        return state
    return evolve(state, run=evolve(run, pipeline=evolve(run.pipeline, id_position=reached)))


class LiveSession:
    """Drives a live run: settle, advance, route.

    Stateless. Every method takes a :class:`LiveRunState` and returns a new one,
    the way :class:`~alphalab.runtime.session.TradingSession` does with a
    :class:`~alphalab.runtime.run.RunState`.
    """

    @staticmethod
    @in_accounting_context
    def initialize(
        config: RunConfig,
        strategy_state: StrategyRuntimeState,
        broker_state: BrokerState,
        routing: RoutingConfig,
    ) -> LiveRunState:
        """Fund the portfolio and build the state a live run starts from.

        Raises:
            RuntimeValidationError: If ``config.mode`` is not
                :attr:`~alphalab.runtime.run.ExecutionMode.LIVE`. A run whose
                mode routes to the simulator would have its orders filled twice
                -- once by ``ExecutionSimulator`` and once by the venue -- and
                that is the one mistake this driver exists to make impossible.
                Since v4.4, also if the run does not settle the currency
                ``routing`` denominates fills in, or the one the venue account
                in ``broker_state`` is held in: a session that could not book
                its first fill is refused before it can send an order.
        """

        if config.mode is not ExecutionMode.LIVE:
            raise RuntimeValidationError(
                f"A live session requires ExecutionMode.LIVE and this run declares "
                f"{config.mode.name}. In any other mode an accepted order is filled by "
                "ExecutionSimulator, so routing it to a venue as well would book the "
                "same order twice. Use TradingSession for a paper run."
            )
        _require_settled_routing(config.pipeline, routing)
        _require_settled_account(config.pipeline, broker_state)

        return LiveRunState(
            run=RunEngine.initialize(config, strategy_state),
            broker=broker_state,
            routing=routing,
        )

    @staticmethod
    @in_accounting_context
    def connect(
        state: LiveRunState, broker: BrokerProtocol, timestamp: float
    ) -> tuple[LiveRunState, tuple[BrokerEvent, ...]]:
        """Open the venue connection. Nothing routes until this succeeds.

        A session rebuilt from a snapshot comes this way without
        :meth:`initialize`, so what it asks of ``routing`` is asked here too,
        before the adapter is called. The account is not: a session already
        under way may hold orders at the venue, and is not refused its
        connection for what it was allowed to start with.

        Raises:
            RuntimeValidationError: If the run does not settle the currency
                ``state.routing`` denominates fills in (v4.4), or sends its packages
                whole and ``broker`` is no
                :class:`~alphalab.broker.protocol.PackageBroker` (v4.5).
        """

        _require_settled_routing(state.run.pipeline.config, state.routing)
        _require_packages_sent(state.run.pipeline.config, broker)
        broker_state, events = broker.connect(state.broker, timestamp)
        return _with_names_drawn(evolve(state, broker=broker_state)), events

    @staticmethod
    @in_accounting_context
    def disconnect(
        state: LiveRunState, broker: BrokerProtocol, reason: str, timestamp: float
    ) -> tuple[LiveRunState, tuple[BrokerEvent, ...]]:
        """Close the venue connection.

        Orders already at the venue stay there. Disconnecting is not cancelling,
        and this driver will not silently decide otherwise: an operator who
        wants the book flat cancels it, and the venue confirms.
        """

        broker_state, events = broker.disconnect(state.broker, reason, timestamp)
        return _with_names_drawn(evolve(state, broker=broker_state)), events

    @staticmethod
    @in_accounting_context
    def settle(
        state: LiveRunState,
        executions: Iterable[BrokerExecution],
        rates: FxRates = NO_RATES,
    ) -> tuple[LiveRunState, tuple[SettledExecution, ...]]:
        """Apply the fills the venue has reported, through the canonical path.

        ``rates`` reaches the portfolio with each fill, exactly as
        :meth:`~alphalab.runtime.run.RunEngine.advance` passes it to a simulated
        one, and is read only when the book holds more than one currency. Until
        v3.11 it was not taken here, so a multi-currency live run could not
        settle a fill denominated in a foreign currency (ledger EXE-009).

        **Two ledgers, two questions, and they are not the same question.**
        :attr:`~alphalab.broker.state.BrokerState.executions` answers "has the
        venue-side bookkeeping recorded this fill?";
        :attr:`~alphalab.execution.state.ExecutionState.reports` answers "has the
        *portfolio* booked it?". Both are keyed by ``execution_id`` and both
        refuse their own repeat, and a fill can be in one and not the other --
        which is the normal case, not an edge one:
        an adapter's poll -- the reference REST adapter's ``poll_executions``,
        for one -- applies every fill it fetches to the broker state before
        returning it, so by the
        time a caller hands it here the venue-side ledger already holds it and
        the portfolio has never seen it.

        So a ``DUPLICATE`` from
        :func:`~alphalab.broker.reconciliation.classify_execution` is **not** a
        reason to stop: it is an answer about the other ledger. What does stop a
        fill is a *break* -- ``UNKNOWN_ORDER``, ``TERMINAL_ORDER``, ``OVERFILL``,
        ``INVALID`` -- because each of those means AlphaLab and the venue
        disagree about something the portfolio must not be moved on.
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.apply_execution_report`
        then answers the portfolio's own question and returns no fills for a
        report it has already applied, so a genuine redelivery books nothing
        twice however it arrives.

        A fill naming an order this run does not hold is recorded and changes
        nothing. It is not an error to raise on -- a venue reporting a fill for
        an order AlphaLab has forgotten is precisely what reconciliation is for,
        and raising here would stop a live run over a bookkeeping disagreement.

        Nor is a fill of an order the run has ended and the venue had not (v4.4,
        V44-F59): a cancel and a fill that crossed, seen from the book. It is a
        ``TERMINAL_ORDER`` break, as it is when the venue-side ledger holds the
        order ended: recorded, not booked, and for a reconcile to settle. Until
        v4.4 it raised, and the fills reported with it were not booked either.
        """

        current = state
        outcomes: list[SettledExecution] = []

        for execution in executions:
            broker_state, decision, log = apply_execution(
                current.broker, execution, current.reconciliation
            )
            current = evolve(current, broker=broker_state, reconciliation=log)

            if decision.is_break:
                outcomes.append(SettledExecution(execution, decision))
                continue

            # An amendment the venue has made, and the book has not heard of, comes
            # before a fill it made room for (ADR-0098).
            current = _followed(current, execution.broker_order_id, rates)
            oms_order = _oms_order_for(current, execution)
            if oms_order is None:
                # The venue-side ledger accepted it, but the run holds no order
                # under that handle. Recorded, not raised: see the docstring.
                outcomes.append(SettledExecution(execution, decision))
                continue

            booked = current.run.pipeline.execution.reports
            if not oms_order.is_open and execution.execution_id not in booked:
                decision = ExecutionDecision(
                    ExecutionOutcome.TERMINAL_ORDER,
                    execution,
                    f"This run ended order {oms_order.order_id.value} ({oms_order.status}), and "
                    f"the venue reports a fill of it: nothing is booked until they agree.",
                )
                current = evolve(current, reconciliation=current.reconciliation.record(decision))
                outcomes.append(SettledExecution(execution, decision))
                continue

            pipeline, fills, _trades = apply_broker_execution(
                current.run.pipeline,
                oms_order,
                execution,
                current.routing,
                rates,
                child_id=child_id_of(execution.broker_order_id),
            )
            current = evolve(current, run=evolve(current.run, pipeline=pipeline))
            outcomes.append(SettledExecution(execution, decision, fills))

        settled = tuple(outcomes)
        return evolve(current, settled=current.settled.extend(settled)), settled

    @staticmethod
    @in_accounting_context
    def apply_venue_events(
        state: LiveRunState, events: Iterable[VenueEvent], rates: FxRates = NO_RATES
    ) -> tuple[LiveRunState, tuple[HeardEvent, ...]]:
        """Take in what the venue has reported: its mirror, and then the book (v4.4, ADR-0098).

        One call for everything a venue says, in the order it said it. An adapter
        translates each message into a
        :class:`~alphalab.broker.lifecycle.VenueEvent`, and
        :func:`~alphalab.broker.lifecycle.apply_venue_event` decides what it means for
        the mirror. The book then follows, for an order sent whole:

        * a fill is settled as :meth:`settle` settles it;
        * an order cancelled, rejected or expired is ended, and the capital it held is
          free, once the book has every fill the mirror counts;
        * an amended one is amended, and holds what it now commits.

        A child of an execution algorithm moves the mirror alone: its fill is its
        parent's, and what its ending means for the parent is the algorithm's to say.
        Each strategy that asked for the order is told at the end of the next step, or by
        :meth:`deliver_order_news`, with what the venue said.

        A break is returned and changes nothing (:attr:`HeardEvent.is_break`); one that
        is a fill is in :attr:`LiveRunState.open_breaks` too. A repeat is no break.

        Until v4.4 nothing here took these: an order its venue had rejected worked on in
        the book, its capital held for good, and an amended one stopped the session at
        its first fill past the old quantity (V44-F60).
        """

        current = state
        heard: list[HeardEvent] = []
        for event in events:
            if event.execution is not None:
                decision = classify_venue_event(current.broker, event)
                current, (settled,) = LiveSession.settle(current, (event.execution,), rates)
                heard.append(HeardEvent(event, decision, settled))
                continue
            mirror, decision = apply_venue_event(current.broker, event)
            current = evolve(current, broker=mirror)
            heard.append(HeardEvent(event, decision))
            if decision.is_break or not event.broker_order_id:
                continue
            if event.kind is ExecutionEventKind.ORDER_CANCEL_REJECTED:
                # Told once: said again, the mirror already has the order working.
                if decision.applied:
                    current = _cancel_refused(current, event)
            else:
                current = _followed(current, event.broker_order_id, rates, event.reason)
        return current, tuple(heard)

    @staticmethod
    @in_accounting_context
    def deliver_order_news(
        state: LiveRunState,
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Tell the strategies now what became of their orders, and send what they answer.

        For a market that is quiet (v4.4, ADR-0098): a fill settled between two records
        is told to its strategies by the next one, and this tells it when it has come.
        :meth:`~alphalab.runtime.run.RunEngine.deliver_order_news`, then
        :meth:`route_working_orders`, both at ``now``. ``route=False`` leaves the
        routing to the caller, as for :meth:`advance`.
        """

        run = RunEngine.deliver_order_news(state.run, context_factory, now, rates)
        current = evolve(state, run=run)
        if not route:
            return current, (), ()
        return LiveSession.route_working_orders(current, broker, now, rates=rates)

    @staticmethod
    @in_accounting_context
    def route_working_orders(
        state: LiveRunState,
        broker: BrokerProtocol,
        timestamp: float,
        *,
        rates: FxRates = NO_RATES,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Send every working order the venue does not already hold.

        Orders already bound are skipped rather than refused: they are at the
        venue and re-sending is what ``DUPLICATE_SUBMISSION`` exists to prevent.
        ``route_order`` refuses them too -- this is the same answer reached one
        step earlier, so a disconnected session does not fill its log with a
        refusal per already-routed order per record.

        **First, what the strategies asked of orders the venue holds** (v4.4,
        ADR-0098): each cancel, through :meth:`cancel`, and each amendment, through
        :meth:`amend`, under the next attempt or revision of its order. The book does not
        move until the venue says that it did it. One of an order that was never sent is
        carried out here, and nothing is sent. One of an order held for an execution
        algorithm is refused: working it is the algorithm's. While the connection is down
        each waits, as an order does. ``rates`` value what an amended order commits.

        The legs of a package that is sent whole go together, in one call of the adapter's
        ``submit_package`` (v4.5, ADR-0138): a :class:`RoutedOrder` of each leg, and one
        decision for them all.
        """

        current, events = _asks_sent(state, broker, timestamp, rates)
        attempts: list[RoutedOrder] = []
        packages: set[str] = set()

        for order in current.unrouted_orders:
            package = order.metadata.get(_PACKAGE)
            if package is not None:
                if package not in packages:
                    packages.add(package)
                    current, sent, said = _package_sent(current, broker, order, timestamp)
                    attempts.extend(sent)
                    events.extend(said)
                continue
            result = route_order(
                current.broker,
                broker,
                order,
                timestamp,
                current.mapping,
                config=current.routing,
            )
            current = evolve(current, broker=result.broker_state, mapping=result.mapping)
            events.extend(result.events)
            attempts.append(
                RoutedOrder(
                    oms_order_id=str(order.order_id.value),
                    broker_order_id=(
                        result.order.broker_order_id if result.order is not None else None
                    ),
                    decision=result.decision,
                )
            )

        routed = tuple(attempts)
        return (
            _with_names_drawn(evolve(current, routed=current.routed.extend(routed))),
            routed,
            tuple(events),
        )

    @staticmethod
    @in_accounting_context
    def advance(
        state: LiveRunState,
        record: MarketRecord,
        context_factory: ContextFactory,
        broker: BrokerProtocol,
        now: float | None = None,
        executions: Sequence[BrokerExecution] = (),
        rates: FxRates = NO_RATES,
        *,
        route: bool = True,
        inputs: InputCursor | None = None,
        reports: Iterable[VenueEvent] = (),
    ) -> tuple[LiveRunState, LiveStep]:
        """One whole live step: settle what came back, advance, route what is new.

        ``executions`` are the fills that arrived since the last step, from
        wherever the venue delivers them, and ``reports`` everything it reported, fills
        among them, where the adapter normalizes it (v4.4, :meth:`apply_venue_events`);
        what became of each is in :attr:`LiveStep.heard`. The strategies that asked for
        the orders are told at the end of the step, after they have seen the record, as
        a backtest under ``NEXT_EVENT`` tells them (ADR-0098). ``now`` is the session's clock, used
        by the staleness gate and as the timestamp routing is recorded at; it
        defaults to the record's own timestamp. ``rates`` is the FX table the
        step's fills and marks are converted at -- the settled venue fills and
        the run step alike.

        ``route=False`` stops the step before routing, so the caller can decide
        about the orders it created first -- :meth:`hold` the ones an execution
        algorithm is to work, then :meth:`route_working_orders` for the rest.
        Until v3.11 there was no such pause: the step that created an order sent
        it whole, before any algorithm could be bound to it (ledger LIV-001).

        ``inputs`` (v4.4, ADR-0095) is the session's place among what it is told
        between records (:meth:`inputs_for`). Each that comes before the records of
        ``record``'s instant is applied first, in order and at its own date, exactly as
        a backtest applies it; the step's rates are then theirs, and ``rates`` is not
        given. The place after the step is :attr:`LiveStep.inputs`. While the market is
        quiet, :meth:`deliver_due` applies what falls due.

        The order is the contract, and it is the same one the execution step
        keeps: what is already known is applied before anything is dispatched.
        See the module docstring.

        Raises:
            RuntimeValidationError: If both ``rates`` and ``inputs`` are given: they
                would be two answers to what a currency was worth.
        """

        clock = now if now is not None else record.timestamp
        if inputs is not None:
            if rates is not NO_RATES:
                raise RuntimeValidationError(
                    "This step is given exchange rates, and timed inputs that carry their own: "
                    "two answers to what a currency was worth. Put the rates on the schedule."
                )
            rates = inputs.rates

        current, heard = LiveSession.apply_venue_events(state, reports, rates)
        current, settled = LiveSession.settle(current, executions, rates)
        current = _caught_up(current, rates)
        if inputs is not None:
            inputs, told = inputs.before(current.run, record.timestamp, context_factory)
            rates = inputs.rates
            current = evolve(
                current, run=told, inputs_reached=_furthest(current, record.timestamp, False)
            )
        run_state, result = RunEngine.advance(current.run, record, context_factory, now, rates)
        packed_before = packed_so_far(current.run.pipeline)
        current = evolve(current, run=run_state)
        if packed_so_far(run_state.pipeline) != packed_before:
            # The run's closed orders were packed after its step; the session's
            # part of them goes with them (ADR-0089).
            current = _packed(current)
        if not route:
            return current, LiveStep(settled=settled, result=result, inputs=inputs, heard=heard)
        current, routed, events = LiveSession.route_working_orders(
            current, broker, clock, rates=rates
        )

        return current, LiveStep(settled, routed, result, events, inputs, heard)

    @staticmethod
    @in_accounting_context
    def inputs_for[C: InputCursor](state: LiveRunState, schedule: TimedInputs[C]) -> C:
        """``schedule``, at the place this session has reached among it (v4.4, ADR-0095).

        ``schedule`` is what the session is told between its records: a
        :class:`~alphalab.backtesting.schedule.RunSchedule` of timers, rates, dividends,
        interest and the rest. The start of it for a session told nothing yet, and for
        a restored one the place it was saved at, so nothing is applied a second time.
        What arrives during the session joins the cursor
        (:meth:`~alphalab.backtesting.schedule.ScheduleCursor.joined`), and is on the
        schedule a restart is given.
        """

        return schedule.cursor_for(state.run.config, reached=state.inputs_reached)

    @staticmethod
    @in_accounting_context
    def deliver_due[C: InputCursor](
        state: LiveRunState,
        inputs: C,
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, C, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Apply every timed input dated at or before ``now``, and send what comes of it (v4.4).

        For a market that is quiet: a timer fires and a dividend is paid when the
        session's clock says so, whether or not a record has come since. Each is
        applied at its own date, in order, by the run's own operation for it. Then
        :meth:`route_working_orders` at ``now``, as :meth:`close_slice` does;
        ``route=False`` leaves the routing to the caller. Returns the session, its place
        after it, and what was routed.

        ``now`` is the time the session's feeds have reached. A record that comes later
        stamped before an input already applied is processed after it, and an exchange
        rate so applied is refused to it, as one from its future.

        Until v4.4 a live session had no call for a timer or a cash flow: a host
        reached into ``state.run`` for one, and nothing remembered across a restart
        that it had fired (ADR-0095).
        """

        inputs, told = inputs.through(state.run, now, context_factory)
        current = evolve(state, run=told, inputs_reached=_furthest(state, now, True))
        if not route:
            return current, inputs, (), ()
        current, routed, events = LiveSession.route_working_orders(
            current, broker, now, rates=inputs.rates
        )
        return current, inputs, routed, events

    @staticmethod
    @in_accounting_context
    def wake_due(
        state: LiveRunState,
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Fire the timers strategies asked for that are due by ``now``, and send what they ask.

        :meth:`~alphalab.runtime.run.RunEngine.wake_due`, then :meth:`route_working_orders`
        at ``now`` (v4.5, ADR-0109). For a market that is quiet: a record's step fires what
        fell due before it, and :meth:`deliver_due` does with the session's timed inputs.
        When the first is due is ``state.run.pipeline.execution.wakes[0].at``.
        ``route=False`` leaves the routing to the caller.
        """

        current = evolve(state, run=RunEngine.wake_due(state.run, context_factory, now, rates))
        if not route:
            return current, (), ()
        return LiveSession.route_working_orders(current, broker, now, rates=rates)

    @staticmethod
    @in_accounting_context
    def stop(
        state: LiveRunState,
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        strategy_ids: Iterable[str] | None = None,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Stop strategies and send what their ``on_shutdown`` asked for.

        :meth:`~alphalab.runtime.run.RunEngine.stop` at ``now``, then
        :meth:`route_working_orders`, so a strategy flattening itself as it
        stops has its orders at the venue in the same call. Nothing else is
        cancelled: orders already at the venue stay there, as they do on
        :meth:`disconnect`. ``route=False`` leaves the routing to the caller, as
        for :meth:`advance`.
        """

        current = evolve(
            state, run=RunEngine.stop(state.run, context_factory, now, rates, strategy_ids)
        )
        if not route:
            return current, (), ()
        return LiveSession.route_working_orders(current, broker, now, rates=rates)

    @staticmethod
    @in_accounting_context
    def close_slice(
        state: LiveRunState,
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Close the instant of the last record, and send what the strategies ask for.

        :meth:`~alphalab.runtime.run.RunEngine.close_slice`, then
        :meth:`route_working_orders` at ``now``. A live session cannot know an
        instant is complete by looking ahead, so the caller says when -- at a
        bar's close, say, once every instrument's bar is in (ledger EXE-004). A
        slice is closed once, so a session restarted inside an instant does not
        decide on it twice. ``route=False`` leaves the routing to the caller, as
        for :meth:`advance`.
        """

        current = evolve(state, run=RunEngine.close_slice(state.run, context_factory, rates))
        if not route:
            return current, (), ()
        return LiveSession.route_working_orders(current, broker, now, rates=rates)

    @staticmethod
    @in_accounting_context
    def deliver_observation(
        state: LiveRunState,
        delivery: ObservationDelivery[Any],
        broker: BrokerProtocol,
        context_factory: ContextFactory,
        now: float,
        rates: FxRates = NO_RATES,
        *,
        route: bool = True,
    ) -> tuple[LiveRunState, tuple[RoutedOrder, ...], tuple[BrokerEvent, ...]]:
        """Deliver a record that has arrived, and send what the strategies ask for (v4.1.1).

        :meth:`~alphalab.runtime.run.RunEngine.deliver_observation` with the
        session's clock ``now``: a record that arrives after it became knowable
        is delivered when it arrived, never earlier, and one delivered before is
        not delivered again -- across a restart too, since the run's observation
        cursor is in its snapshot (ledger OFE-009). Then
        :meth:`route_working_orders` at ``now``, as :meth:`close_slice` does.
        Until v4.1.1 a live host reached into ``state.run`` to deliver one and
        had no session call that routed what it produced. ``route=False`` leaves
        the routing to the caller, as for :meth:`advance`.
        """

        run = RunEngine.deliver_observation(state.run, delivery, context_factory, rates, now=now)
        current = evolve(state, run=run)
        if not route:
            return current, (), ()
        return LiveSession.route_working_orders(current, broker, now, rates=rates)

    @staticmethod
    @in_accounting_context
    def deliver_surface(state: LiveRunState, observed: ObservedSurface, now: float) -> LiveRunState:
        """Receive a volatility surface that has arrived (FUT-039, phase 5 integration audit).

        :meth:`~alphalab.runtime.run.RunEngine.deliver_surface` with the
        session's clock ``now``: a surface is known to the session when it
        arrives, so one a vendor stamps as known earlier is recorded as known at
        ``now`` -- a replay of the record then reads it from the same instant --
        and one claiming to be known after ``now`` is refused. Nothing is routed:
        a surface moves no order, only the margin checks from ``now`` on.

        Raises:
            RuntimeValidationError: If ``observed`` is known after ``now``.
        """

        if observed.known_at > now:
            raise RuntimeValidationError(
                f"A surface known at {observed.known_at!r} cannot have arrived at {now!r}."
            )
        arrived = replace(observed, known_at=now)
        return evolve(state, run=RunEngine.deliver_surface(state.run, arrived))

    @staticmethod
    @in_accounting_context
    def deliver_auction(
        state: LiveRunState, delivered: DeliveredAuction, now: float
    ) -> LiveRunState:
        """Receive a venue's auction book or indication that has arrived (FUT-043, phase 6).

        :meth:`~alphalab.runtime.run.RunEngine.deliver_auction` with the
        session's clock ``now``: a publication is known to the session when it
        arrives, so one stamped as known earlier is recorded as known at
        ``now`` -- a replay of the record then reads it from the same instant
        -- and one claiming to be known after ``now`` is refused, and so one
        published after it, which is never known before it is published. A
        strategy is shown it at its next event, never the uncross the run will
        compute. Nothing is routed: a publication moves no order.

        Raises:
            RuntimeValidationError: If ``delivered`` is known after ``now``.
        """

        if delivered.known_at > now:
            raise RuntimeValidationError(
                f"An auction publication as of {delivered.published.published_at!r}, known at "
                f"{delivered.known_at!r}, cannot have arrived at {now!r}."
            )
        arrived = replace(delivered, known_at=now)
        return evolve(state, run=RunEngine.deliver_auction(state.run, arrived))

    @staticmethod
    @in_accounting_context
    def deliver_halt(state: LiveRunState, delivered: DeliveredControl, now: float) -> LiveRunState:
        """Receive a venue's halt -- or its end, a later version of its notice -- as it arrives.

        Ledger FUT-044, with :meth:`deliver_band` and :meth:`deliver_reference`.
        A control is known to the session when it arrives, so one stamped as
        known earlier is recorded as known at ``now`` -- a replay of the record
        then applies it from the same instant -- and one claiming to be known
        after ``now`` is refused. From then on the order gate stops a trade it
        halts, and a strategy's ``context.universe.halted`` says so. Nothing is
        routed: what a venue does with orders already working there is the
        venue's, and its reports say.

        Raises:
            RuntimeValidationError: If ``delivered`` is not a halt's, or is
                known after ``now``.
        """

        return LiveSession._deliver_control(state, delivered, now, TradingHalt, "halt")

    @staticmethod
    @in_accounting_context
    def deliver_band(state: LiveRunState, delivered: DeliveredControl, now: float) -> LiveRunState:
        """Receive a venue's price band as it arrives (FUT-044); see :meth:`deliver_halt`.

        From ``now``, or the band's own start if later, it is the band in force:
        the venue's latest word, read before a declared one.

        Raises:
            RuntimeValidationError: If ``delivered`` is not a band's, or is known
                after ``now``.
        """

        return LiveSession._deliver_control(state, delivered, now, PriceBand, "band")

    @staticmethod
    @in_accounting_context
    def deliver_reference(
        state: LiveRunState, delivered: DeliveredControl, now: float
    ) -> LiveRunState:
        """Receive a venue's reference price as it arrives (FUT-044); see :meth:`deliver_halt`.

        A band rule declared for the instrument is computed around it once it
        takes effect.

        Raises:
            RuntimeValidationError: If ``delivered`` is not a reference's, or is
                known after ``now``.
        """

        return LiveSession._deliver_control(state, delivered, now, BandReference, "reference")

    @staticmethod
    def _deliver_control(
        state: LiveRunState, delivered: DeliveredControl, now: float, kind: type, what: str
    ) -> LiveRunState:
        if not isinstance(delivered, DeliveredControl) or not isinstance(delivered.control, kind):
            raise RuntimeValidationError(
                f"deliver_{what} receives a DeliveredControl of a {kind.__name__}, got "
                f"{delivered!r}."
            )
        if delivered.known_at > now:
            raise RuntimeValidationError(
                f"A {what} known at {delivered.known_at!r} cannot have arrived at {now!r}."
            )
        arrived = replace(delivered, known_at=now)
        return evolve(state, run=RunEngine.deliver_control(state.run, arrived))

    @staticmethod
    @in_accounting_context
    def apply_cash_flow(
        state: LiveRunState,
        flow: CashFlow,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> LiveRunState:
        """Book a cash flow the venue paid or charged (ledger ACC-006).

        :meth:`~alphalab.runtime.run.RunEngine.apply_cash_flow` on the run. The
        venue's own record of it is the broker mirror's, which its adapter keeps.
        """

        return evolve(state, run=RunEngine.apply_cash_flow(state.run, flow, timestamp, rates))

    @staticmethod
    @in_accounting_context
    def apply_split(
        state: LiveRunState,
        split: Split,
        timestamp: float,
        rates: FxRates = NO_RATES,
    ) -> LiveRunState:
        """Apply a corporate action the venue has applied (ledger ACC-006).

        :meth:`~alphalab.runtime.run.RunEngine.apply_split` on the run. Refused
        while orders in the asset are working at the venue: the venue decides
        what becomes of them and reports it.
        """

        return evolve(state, run=RunEngine.apply_split(state.run, split, timestamp, rates))

    @staticmethod
    @in_accounting_context
    def exercise(
        state: LiveRunState,
        exercise: Exercise,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        part: Mapping[str, Decimal] | None = None,
    ) -> LiveRunState:
        """Book an exercise that whoever holds the account has made (v4.5, ADR-0139).

        No run exercises what a broker holds, so a strategy that asks for one in a session is
        refused, with an :class:`~alphalab.strategy.events.ExerciseRefused` that says whose, of
        what and how many. The host instructs the holder, and books it here when it is done:
        ``part`` says whose contracts they were, and without it they are every holder's in
        proportion. :meth:`~alphalab.runtime.run.RunEngine.exercise` on the run.
        """

        run = RunEngine.exercise(state.run, exercise, timestamp, rates, part=part)
        return evolve(state, run=run)

    @staticmethod
    @in_accounting_context
    def apply_exchange(
        state: LiveRunState,
        exchange: HoldingExchange,
        timestamp: float,
        rates: FxRates = NO_RATES,
        *,
        part: Mapping[str, Decimal] | None = None,
    ) -> LiveRunState:
        """Book a holding turned into another, as a conversion made elsewhere is (v4.5, ADR-0139).

        What :meth:`exercise` is of an option this is of whatever its holder may convert
        (:class:`~alphalab.strategy.events.ConversionRefused`), and of an issuer's exchange that
        no schedule foretold. :meth:`~alphalab.runtime.run.RunEngine.apply_exchange` on the run,
        which takes more: what is paid or delivered later.
        """

        run = RunEngine.apply_exchange(state.run, exchange, timestamp, rates, part=part)
        return evolve(state, run=run)

    @staticmethod
    @in_accounting_context
    def hold(state: LiveRunState, order_ids: Iterable[str]) -> LiveRunState:
        """Mark working orders as an execution algorithm's to work: never sent whole.

        A held order reaches the venue only as the children
        :meth:`route_child` sends for it; :meth:`route_working_orders` passes
        over it, now and after a restart, since the hold is persisted. Call it
        between an :meth:`advance` with ``route=False`` and the routing of the
        rest (ledger LIV-001).

        Raises:
            RuntimeValidationError: If an id names no working order of this run,
                or an order the venue already holds whole -- a hold cannot
                recall what has been sent -- or a leg of a package that is sent whole.
        """

        working = {str(order.order_id.value): order for order in state.run.working_orders}
        held = set(state.held)
        for order_id in order_ids:
            order = working.get(order_id)
            if order is None:
                raise RuntimeValidationError(
                    f"Order {order_id!r} is not a working order of this run, so there is "
                    "nothing for an execution algorithm to work."
                )
            if state.mapping.broker_id_for(order_id) is not None:
                raise RuntimeValidationError(
                    f"Order {order_id!r} is already at the venue whole; holding it now "
                    "would not recall it, and working it in children as well would "
                    "double it."
                )
            if _PACKAGE in order.metadata:
                raise RuntimeValidationError(
                    f"Order {order_id!r} is a leg of a package its venue trades as one, so it "
                    "is not worked apart from the others."
                )
            held.add(order_id)
        return evolve(state, held=frozenset(held))

    @staticmethod
    @in_accounting_context
    def route_child(
        state: LiveRunState,
        broker: BrokerProtocol,
        parent: OMSOrder,
        child: ChildOrder,
        timestamp: float,
        *,
        capability: CompatibilityReport | None,
    ) -> tuple[LiveRunState, ChildRoutingResult]:
        """Send one execution-algorithm child for ``parent``, through the run's own bindings.

        :func:`~alphalab.runtime.broker_routing.route_child_order` with the run's
        mapping, bindings and routing, so a child bound here is one a restored
        run knows about. Every gate is that function's; a refusal changes nothing.

        ``parent`` says which order it is for. What that order has left, and
        whether it is still working, the run's own book says (v4.4, V44-F37):
        a ``parent`` read before its last fill would let the children ask for
        more than it has. One the run does not hold is refused
        (:attr:`~alphalab.runtime.broker_routing.RoutingRefusal.INVALID_CHILD`):
        its children's fills would have nothing to be booked on.
        """

        book = state.run.pipeline.oms.orders
        if not book.contains(parent.order_id):
            reason = (
                f"This run holds no order {parent.order_id.value}, so what child "
                f"{child.child_id} trades could not be booked on it."
            )
            refused = RoutingDecision(False, RoutingRefusal.INVALID_CHILD, reason)
            return state, ChildRoutingResult(state.broker, state.children, None, refused)
        result = route_child_order(
            state.broker,
            broker,
            book.find(parent.order_id),
            child,
            timestamp,
            mapping=state.mapping,
            children=state.children,
            config=state.routing,
            capability=capability,
        )
        sent = evolve(state, broker=result.broker_state, children=result.children)
        return _with_names_drawn(sent), result

    @staticmethod
    @in_accounting_context
    def cancel(
        state: LiveRunState, broker: BrokerProtocol, request: CancelRequest
    ) -> tuple[LiveRunState, RequestDecision, tuple[BrokerEvent, ...]]:
        """Ask the venue to cancel an order -- once, however often this is retried.

        :func:`~alphalab.broker.requests.issue_cancel` decides against the run's
        request ledger, and only a ``NEW`` request reaches the adapter's
        ``cancel_order``. A retry of the same attempt is a ``DUPLICATE`` and
        sends nothing, before and after a restart alike.
        """

        broker_state, ledger, decision = issue_cancel(state.broker, state.requests, request)
        events: tuple[BrokerEvent, ...] = ()
        if decision.send:
            broker_state, events = broker.cancel_order(
                broker_state, request.broker_order_id, request.requested_at
            )
        asked = evolve(state, broker=broker_state, requests=ledger)
        return _with_names_drawn(asked), decision, events

    @staticmethod
    @in_accounting_context
    def amend(
        state: LiveRunState, broker: BrokerProtocol, request: ModifyRequest
    ) -> tuple[LiveRunState, RequestDecision, tuple[BrokerEvent, ...]]:
        """Ask the venue to amend an order's quantity and price -- once per revision.

        :func:`~alphalab.broker.requests.issue_modify` decides against the run's
        request ledger, and only a ``NEW`` request reaches the adapter's
        ``replace_order``. Whether the venue can amend in place at all is the
        caller's capability check, as ``issue_modify`` documents.
        """

        broker_state, ledger, decision = issue_modify(state.broker, state.requests, request)
        events: tuple[BrokerEvent, ...] = ()
        if decision.send:
            broker_state, events = broker.replace_order(
                broker_state,
                request.broker_order_id,
                request.quantity,
                request.price,
                request.requested_at,
            )
        asked = evolve(state, broker=broker_state, requests=ledger)
        return _with_names_drawn(asked), decision, events

    @staticmethod
    def resume(state: LiveRunState, *, branch: str | None = None) -> AbstractContextManager[None]:
        """The scope a restored live run continues in.

        Delegates to :meth:`~alphalab.runtime.run.RunEngine.resume`, which is the
        only implementation of this contract in AlphaLab. A live run's
        identifier stream is the run's, and restoring the venue binding does not
        touch it.

        **A restart of a seeded session names a ``branch`` unless its envelope was
        saved after the last order was sent** (v4.4, ADR-0094). An order the
        venue holds and the envelope does not was named from the stream this
        would continue, and its handle with it: the next order would go out under
        the same one, and the venue's fill of the first would be taken for the
        second's. A session that saves before it sends -- :meth:`advance` with
        ``route=False``, save, :meth:`route_working_orders` -- has no such order.
        Use a name no other restart has, such as the instant it is made.
        """

        return RunEngine.resume(state.run, branch=branch)

    @staticmethod
    @in_accounting_context
    def finalize(state: LiveRunState) -> LiveRunState:
        """Close the run out. The venue binding is left exactly as it is.

        Finalizing does not cancel, disconnect or reconcile. Every one of those
        is an operator decision with a consequence at the venue, and a function
        called ``finalize`` is not where they belong.
        """

        return evolve(state, run=RunEngine.finalize(state.run))


def live_health(state: LiveRunState) -> tuple[str, ...]:
    """Everything wrong with this live run right now, in plain sentences.

    Empty means healthy. This is the one place that answers "should a human look
    at this?", and it reads existing state rather than recording anything of its
    own.
    """

    problems: list[str] = []

    if state.broker.connection_status is not ConnectionStatus.CONNECTED:
        problems.append(
            f"The venue connection is {state.broker.connection_status.name}, so no order "
            "can be routed."
        )
    if state.open_breaks:
        problems.append(
            f"{len(state.open_breaks)} reported fill(s) could not be applied and need reconciling."
        )
    held = tuple(
        attempt
        for attempt in state.routed
        if attempt.decision.refusal is RoutingRefusal.DISCONNECTED
    )
    if held:
        problems.append(f"{len(held)} order(s) were held because the venue was unreachable.")
    if state.unrouted_orders and state.connected:
        problems.append(f"{len(state.unrouted_orders)} working order(s) are not at the venue.")
    return tuple(problems)
