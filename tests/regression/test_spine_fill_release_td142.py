"""A fill's allocation and its release in one state; no growth asked of a run with no registry.

v4.3, WS-15, TD-142.

After a fill the step took the allocation the fill left into the pipeline's
state, then -- the order terminal -- released what its reservation still held
and retired its contributions into another. ``_released_allocation`` gives the
allocation the release leaves, and the step takes both into one state; every
other caller of ``_release_if_terminal`` goes through it too.

A run that declares no instruments has no margin, initial margin or borrow to
refuse an order by, so the step no longer asks of such a run whether each order
grows a position: the three checks it guarded answer nothing with no registry.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.evolve import evolve
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.enums import OrderStatus, OrderType
from alphalab.oms.engine import OMSEngine
from alphalab.oms.ids import OrderId, order_text
from alphalab.oms.order import Order
from alphalab.oms.status import Side
from alphalab.runtime._pipeline import risk_checks, routing
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.strategy.events import Intent
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    running_strategy_state,
)

STRATEGY = "00000000-0000-4000-8000-000000000142"
ASSET = "00000000-0000-4000-8000-000000000143"


def _placed(fill: bool) -> ExecutionPipelineState:
    """A pipeline holding one order, filled and terminal or resting and open."""

    from alphalab.execution.fill import FillStatus

    with use_id_source(DeterministicIdSource(142)):
        state = ExecutionPipeline.initialize(
            pipeline_config(STRATEGY),
            running_strategy_state(
                STRATEGY, ScriptedStrategy(STRATEGY, ASSET, {2.0: Decimal("5")})
            ),
            1.0,
        )
        status = FillStatus.FULL_FILL if fill else FillStatus.NO_FILL
        return ExecutionPipeline.process_quote(
            state, quote(ASSET, 2.0, Decimal("100.00")), context_factory, fill_status=status
        ).state


def _with_reservation(state: ExecutionPipelineState) -> tuple[ExecutionPipelineState, Any]:
    """The state with a fresh reservation and contribution under its order's id."""

    order = state.oms.orders.find(state.oms.events[0].order_id)
    text = order_text(order.order_id)
    allocation = state.allocation
    with use_id_source(DeterministicIdSource(1)):
        reserved, requests = AllocationEngine.allocate(
            allocation,
            (Intent(STRATEGY, ASSET, Decimal("1"), timestamp=3.0),),
            state.market_prices,
            state.config.sizing_model,
            state.config.allocation_constraints,
            3.0,
        )
    # Move the new request's ledger entries under the order's id, as a fill leaves them.
    request_id = requests[0].order_id
    reservations = reserved.reservations.set(text, reserved.reservations[request_id]).delete(
        request_id
    )
    contributions = reserved.contributions.set(text, reserved.contributions[request_id]).delete(
        request_id
    )
    allocation = evolve(reserved, reservations=reservations, contributions=contributions)
    return evolve(state, allocation=allocation), order


def test_a_terminal_orders_release_is_the_two_steps_it_was() -> None:
    state, order = _with_reservation(_placed(fill=True))
    text = order_text(order.order_id)
    assert text in state.allocation.reservations and text in state.allocation.contributions
    with use_id_source(DeterministicIdSource(9)):
        released = risk_checks._released_allocation(
            state.oms, state.allocation, order.order_id, 4.0
        )
    with use_id_source(DeterministicIdSource(9)):
        two_steps = AllocationEngine.retire_contributions(
            AllocationEngine.release_reservation(state.allocation, text, 4.0), text
        )
    assert released == two_steps
    assert released is not None and text not in released.reservations
    assert text not in released.contributions
    with use_id_source(DeterministicIdSource(9)):
        whole = risk_checks._release_if_terminal(state, order.order_id, 4.0)
    assert whole.allocation == two_steps


def test_a_terminal_order_holding_no_reservation_retires_its_contributions_alone() -> None:
    state, order = _with_reservation(_placed(fill=True))
    text = order_text(order.order_id)
    unreserved = evolve(
        state,
        allocation=evolve(
            state.allocation, reservations=state.allocation.reservations.delete(text)
        ),
    )
    released = risk_checks._released_allocation(
        unreserved.oms, unreserved.allocation, order.order_id, 4.0
    )
    assert released == AllocationEngine.retire_contributions(unreserved.allocation, text)


def test_an_open_order_or_one_the_book_does_not_hold_releases_nothing() -> None:
    state, filled = _with_reservation(_placed(fill=True))
    working = Order(
        OrderId.generate(),
        STRATEGY,
        ASSET,
        Side.BUY,
        OrderType.MARKET,
        OrderStatus.NEW,
        Decimal("1"),
        Decimal("0"),
        Decimal("1"),
        None,
        None,
        Decimal("0"),
        3.0,
        3.0,
        {},
    )
    with use_id_source(DeterministicIdSource(2)):
        oms, accepted = OMSEngine.submit_and_accept(state.oms, working, 3.0)
    held = evolve(state, oms=oms)
    assert accepted.is_open
    assert (
        risk_checks._released_allocation(held.oms, held.allocation, accepted.order_id, 4.0) is None
    )
    assert risk_checks._release_if_terminal(held, accepted.order_id, 4.0) is held
    stranger = OrderId.generate()
    assert risk_checks._released_allocation(state.oms, state.allocation, stranger, 4.0) is None
    assert risk_checks._release_if_terminal(state, stranger, 4.0) is state
    assert not filled.is_open


def test_a_run_with_no_registry_never_asks_whether_an_order_grows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(*_: object) -> bool:
        raise AssertionError("asked whether an order grows a position")

    monkeypatch.setattr(routing, "_increases", refused)
    state = _placed(fill=True)
    assert state.config.instruments is None
    assert state.fills, "the order was placed and filled without the question"
