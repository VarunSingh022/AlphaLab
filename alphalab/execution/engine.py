"""Pure functional execution engine."""

from decimal import Decimal

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.execution.events import (
    ExecutionCompleted,
    ExecutionEvent,
    ExecutionExpired,
    ExecutionPartiallyFilled,
    ExecutionRejected,
    ExecutionSubmitted,
)
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.report import ExecutionReport
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import ExecutionState


class ExecutionEngine:
    """Stateless functional execution engine."""

    #: :func:`~alphalab.common.ids.new_id` itself: a record mints some twenty
    #: identifiers, and a method of its own was a frame each (v4.4, FUT-054).
    _create_event_id = staticmethod(new_id)

    @staticmethod
    def execute(
        state: ExecutionState,
        report: ExecutionReport,
    ) -> ExecutionState:
        """Applies a full fill execution report to the state."""
        return _executed(state, state.events, report)

    @staticmethod
    def partial_fill(
        state: ExecutionState,
        report: ExecutionReport,
        remaining_quantity: Decimal,
    ) -> ExecutionState:
        """Applies a partial fill execution report to the state."""
        new_reports = state.reports.set(report.execution_id, report)

        event = ExecutionPartiallyFilled(
            event_id=ExecutionEngine._create_event_id(),
            timestamp=report.timestamp,
            order_id=report.order_id,
            execution_id=report.execution_id,
            fill_price=report.fill_price,
            fill_quantity=report.fill_quantity,
            remaining_quantity=remaining_quantity,
        )

        return evolve(
            state,
            reports=new_reports,
            history=state.history.append(report),
            events=state.events.append(event),
        )

    @staticmethod
    def reject(
        state: ExecutionState,
        instruction: OrderInstruction,
        reason: str,
        timestamp: float,
    ) -> ExecutionState:
        """Records an execution rejection."""
        event = ExecutionRejected(
            event_id=ExecutionEngine._create_event_id(),
            timestamp=timestamp,
            order_id=instruction.order_id,
            reason=reason,
        )
        return evolve(state, events=state.events.append(event))

    @staticmethod
    def expire(
        state: ExecutionState,
        instruction: OrderInstruction,
        timestamp: float,
    ) -> ExecutionState:
        """Records an execution expiration."""
        event = ExecutionExpired(
            event_id=ExecutionEngine._create_event_id(),
            timestamp=timestamp,
            order_id=instruction.order_id,
        )
        return evolve(state, events=state.events.append(event))

    @staticmethod
    def simulate(
        state: ExecutionState,
        simulator: ExecutionSimulator,
        instruction: OrderInstruction,
        fill_quantity: Decimal,
        market_price: Decimal,
        timestamp: float,
        status: FillStatus,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        available_liquidity: Decimal | None = None,
        *,
        passive: bool = False,
    ) -> ExecutionState:
        """Fully simulates an execution and updates the state deterministically.

        ``passive`` is a resting order's fill; see
        :meth:`~alphalab.execution.simulator.ExecutionSimulator.simulate_fill`.

        ``bid``, ``ask`` and ``available_liquidity`` are what the market event
        showed, and each is ``None`` when it showed nothing of the kind. They
        are forwarded to the simulator's cost model and used nowhere else.

        Passing them is what makes the quoted-spread and liquidity-aware impact
        roles of :mod:`alphalab.execution.costs` reachable from the canonical
        execution path at all: before v3.3 the simulator was handed a price and
        a quantity and nothing about the depth behind them, so a cost model that
        needed a participation rate had no denominator and refused. The fill
        policy has always been given this information -- see
        :class:`~alphalab.execution.policy.LiquidityContext` -- and this closes
        the gap so that the decision about *how much* fills and the pricing of
        *what it costs* read the same event.
        """
        # 1. Log submission event
        sub_event = ExecutionSubmitted(
            event_id=ExecutionEngine._create_event_id(),
            timestamp=timestamp,
            order_id=instruction.order_id,
            asset_id=instruction.asset_id,
            quantity=instruction.quantity,
            price=instruction.price,
        )

        submitted = state.events.append(sub_event)
        state_with_sub = None if status == FillStatus.FULL_FILL else evolve(state, events=submitted)

        # 2. Simulate
        report = simulator.simulate_fill(
            instruction=instruction,
            fill_quantity=fill_quantity,
            market_price=market_price,
            timestamp=timestamp,
            status=status,
            bid=bid,
            ask=ask,
            available_liquidity=available_liquidity,
            passive=passive,
        )

        # 3. Apply state change
        if status == FillStatus.FULL_FILL:
            # One state rather than two: the submission's alone is read by
            # nothing (v4.3, WS-15, TD-138).
            return _executed(state, submitted, report)
        assert state_with_sub is not None
        if status == FillStatus.PARTIAL_FILL:
            remaining = instruction.quantity - fill_quantity
            return ExecutionEngine.partial_fill(state_with_sub, report, remaining)
        elif status == FillStatus.REJECTED:
            return ExecutionEngine.reject(
                state_with_sub,
                instruction,
                "Rejected by simulator",
                timestamp,
            )
        elif status == FillStatus.EXPIRED:
            return ExecutionEngine.expire(state_with_sub, instruction, timestamp)

        return state_with_sub


def _executed(
    state: ExecutionState, events: AppendOnlyLog[ExecutionEvent], report: ExecutionReport
) -> ExecutionState:
    """``state`` with ``report`` recorded and its completion appended to ``events``.

    :meth:`ExecutionEngine.execute`, given the log it appends to: the state's own,
    or -- from :meth:`ExecutionEngine.simulate` -- its own with the submission
    already appended, so one state is built where two were (v4.3, WS-15, TD-138).
    """

    event = ExecutionCompleted(
        event_id=ExecutionEngine._create_event_id(),
        timestamp=report.timestamp,
        order_id=report.order_id,
        execution_id=report.execution_id,
        fill_price=report.fill_price,
        fill_quantity=report.fill_quantity,
    )
    return evolve(
        state,
        reports=state.reports.set(report.execution_id, report),
        history=state.history.append(report),
        events=events.append(event),
    )
