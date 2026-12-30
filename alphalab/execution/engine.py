"""Pure functional execution engine."""

from collections.abc import Sequence
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import _new_id_text
from alphalab.execution.events import (
    ExecutionCompleted,
    ExecutionExpired,
    ExecutionPartiallyFilled,
    ExecutionRejected,
    ExecutionSubmitted,
)
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.policy import DisplayedLevel
from alphalab.execution.report import ExecutionReport
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import ExecutionState


class ExecutionEngine:
    """Stateless functional execution engine."""

    #: An identifier's text, minted in one call: a record mints some twenty, and a
    #: method of its own was a frame each (v4.4, FUT-054).
    _create_event_id = staticmethod(_new_id_text)

    @staticmethod
    def execute(
        state: ExecutionState,
        report: ExecutionReport,
    ) -> ExecutionState:
        """Applies a full fill execution report to the state."""
        return _executed(state, report)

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
            ExecutionEngine._create_event_id(),  # event_id
            timestamp,
            instruction.order_id,
            instruction.asset_id,
            instruction.quantity,
            instruction.price,
        )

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
            # nothing (v4.3, WS-15, TD-138), and so is its log's (v4.4, FUT-054).
            return _executed(state, report, sub_event)
        state_with_sub = evolve(state, events=state.events.append(sub_event))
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

    @staticmethod
    def simulate_levels(
        state: ExecutionState,
        simulator: ExecutionSimulator,
        instruction: OrderInstruction,
        taken: Sequence[tuple[DisplayedLevel, Decimal]],
        reference_price: Decimal,
        timestamp: float,
        bid: Decimal | None,
        ask: Decimal | None,
    ) -> ExecutionState:
        """One order taking several of a book's displayed prices (v4.4, ADR-0086).

        ``taken`` names each displayed price the order takes and how much of it,
        best first. The order is submitted once and executes at each price in
        turn, at one instant: a report, and its event, for each -- partial until
        the one that fills the instruction, each saying what remained after it.
        ``reference_price`` is the book's midpoint, and ``bid`` and ``ask`` its
        best prices, ``None`` for an empty side.
        """

        current = evolve(
            state,
            events=state.events.append(
                ExecutionSubmitted(
                    ExecutionEngine._create_event_id(),  # event_id
                    timestamp,
                    instruction.order_id,
                    instruction.asset_id,
                    instruction.quantity,
                    instruction.price,
                )
            ),
        )
        remaining = instruction.quantity
        for level, quantity in taken:
            remaining = ACCOUNTING_CONTEXT.subtract(remaining, quantity)
            filled = remaining <= 0
            report = simulator.simulate_fill(
                instruction,
                quantity,
                reference_price,
                timestamp,
                FillStatus.FULL_FILL if filled else FillStatus.PARTIAL_FILL,
                bid,
                ask,
                level.size,  # available_liquidity
                level_price=level.price,
            )
            current = (
                _executed(current, report)
                if filled
                else ExecutionEngine.partial_fill(current, report, remaining)
            )
            if not filled:
                # What the next price's charges read the order as having filled (v4.5).
                instruction = _filled_further(instruction, report)
        return current


def _filled_further(instruction: OrderInstruction, report: ExecutionReport) -> OrderInstruction:
    """``instruction`` once ``report`` is part of what its order has filled."""

    economics, ctx = instruction.economics, ACCOUNTING_CONTEXT
    unit = report.fill_price if economics is None else economics.size(report.fill_price)
    paid = ctx.abs(ctx.multiply(unit, report.fill_quantity))
    return evolve(
        instruction,
        filled=ctx.add(instruction.filled, report.fill_quantity),
        consideration=ctx.add(instruction.consideration, paid),
    )


def _executed(
    state: ExecutionState, report: ExecutionReport, submitted: ExecutionSubmitted | None = None
) -> ExecutionState:
    """``state`` with ``report`` recorded and its completion appended to its events.

    :meth:`ExecutionEngine.execute`; from :meth:`ExecutionEngine.simulate`, with
    the submission recorded before the completion, so one state is built where two
    were (v4.3, WS-15, TD-138).
    """

    event = ExecutionCompleted(
        ExecutionEngine._create_event_id(),  # event_id
        report.timestamp,
        report.order_id,
        report.execution_id,
        report.fill_price,
        report.fill_quantity,
    )
    return evolve(
        state,
        reports=state.reports.set(report.execution_id, report),
        history=state.history.append(report),
        events=state.events.append(event)
        if submitted is None
        else state.events.extend((submitted, event)),
    )
