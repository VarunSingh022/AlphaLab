"""An order submitted and accepted in one state, as the two transitions leave it (v4.3, TD-130).

Every simulated order the execution pipeline places is submitted to the OMS and
accepted at once, and each transition stored the order, rewrote the sets and the
working index and built a state. :meth:`~alphalab.oms.engine.OMSEngine.submit_and_accept`
does both in one: the same checks in the same order, the same two events with
their identifiers minted in the same order, the accepted order stored once.
These tests hold it to what :meth:`submit` then :meth:`accept` build, from the
same identifier stream, by every part of the state a run reads or records.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.enums import OrderStatus, OrderType, Side
from alphalab.oms.engine import OMSEngine
from alphalab.oms.events import OrderAccepted, OrderSubmitted
from alphalab.oms.exceptions import DuplicateOrderError
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order
from alphalab.oms.state import OMSState


def _order(
    timestamp: float,
    asset: str = "ASSET-A",
    strategy: str = "STRATEGY-A",
    order_type: Any = OrderType.MARKET,
) -> Order:
    return Order(
        order_id=OrderId.generate(),
        strategy_id=strategy,
        asset_id=asset,
        side=Side.BUY,
        order_type=order_type,
        status=OrderStatus.NEW,
        quantity=Decimal("10"),
        filled_quantity=Decimal("0"),
        remaining_quantity=Decimal("10"),
        limit_price=Decimal("100") if order_type is OrderType.LIMIT else None,
        stop_price=None,
        average_fill_price=Decimal("0"),
        created_at=timestamp,
        updated_at=timestamp,
    )


def _two_steps(state: OMSState, order: Order, timestamp: float) -> tuple[OMSState, Order]:
    stepped = OMSEngine.submit(state, order, timestamp)
    stepped = OMSEngine.accept(stepped, order.order_id, timestamp)
    return stepped, stepped.orders.find(order.order_id)


def _observed(state: OMSState) -> tuple[object, ...]:
    """Every part of an OMS state a run reads or records, as values."""

    book = state.orders
    return (
        tuple(book.orders()),
        tuple((asset, tuple(ids)) for asset, ids in book._by_asset.items()),
        tuple((strategy, tuple(ids)) for strategy, ids in book._by_strategy.items()),
        tuple(state.active_orders),
        tuple(state.completed_orders),
        tuple(state.history),
        tuple(state.events),
        tuple((asset, tuple(ids)) for asset, ids in state.working_by_asset.items()),
    )


def _history() -> list[tuple[str, str, str]]:
    """Orders already in the book before the one placed: same asset, another, another strategy."""

    return [
        ("ASSET-A", "STRATEGY-A", "first"),
        ("ASSET-B", "STRATEGY-A", "other asset"),
        ("ASSET-A", "", "netted"),
    ]


@pytest.mark.parametrize("before", [0, 1, 2, 3])
@pytest.mark.parametrize("order_type", [OrderType.MARKET, OrderType.LIMIT])
def test_one_state_is_what_the_two_transitions_leave(before: int, order_type: Any) -> None:
    def build(fused: bool) -> tuple[tuple[object, ...], Order]:
        with use_id_source(DeterministicIdSource(130)):
            state = OMSState()
            for asset, strategy, _ in _history()[:before]:
                state, _ = _two_steps(state, _order(2.0, asset, strategy), 2.0)
            order = _order(3.0, order_type=order_type)
            if fused:
                state, accepted = OMSEngine.submit_and_accept(state, order, 3.0)
            else:
                state, accepted = _two_steps(state, order, 3.0)
            return _observed(state), accepted

    fused_state, fused_order = build(fused=True)
    stepped_state, stepped_order = build(fused=False)

    assert fused_order == stepped_order
    assert fused_order.status is OrderStatus.ACCEPTED
    assert fused_state == stepped_state


def test_the_submitted_event_carries_the_order_as_submitted() -> None:
    order = _order(3.0)
    state, accepted = OMSEngine.submit_and_accept(OMSState(), order, 3.0)
    submitted, accepted_event = tuple(state.events)
    assert isinstance(submitted, OrderSubmitted) and isinstance(accepted_event, OrderAccepted)

    assert submitted.order is order and submitted.order.status is OrderStatus.NEW
    assert accepted_event.order_id == order.order_id and accepted.status is OrderStatus.ACCEPTED
    assert submitted.event_id != accepted_event.event_id


def test_a_duplicate_is_refused_before_anything_is_minted() -> None:
    order = _order(3.0)
    for place in (
        lambda state: OMSEngine.submit_and_accept(state, order, 4.0),
        lambda state: OMSEngine.submit(state, order, 4.0),
    ):
        source = DeterministicIdSource(131)
        with use_id_source(source):
            state, _ = OMSEngine.submit_and_accept(OMSState(), order, 3.0)
            minted = source.draws
            with pytest.raises(DuplicateOrderError):
                place(state)
        assert minted == 2
        assert source.draws == minted, "refused before an identifier was minted"
