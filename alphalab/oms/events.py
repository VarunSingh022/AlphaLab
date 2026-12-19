"""Immutable domain events describing changes in OMS State."""

from dataclasses import dataclass
from decimal import Decimal

from alphalab.common.events import BaseEvent
from alphalab.common.evolve import slot_init
from alphalab.oms.ids import OrderId
from alphalab.oms.order import Order


@slot_init
@dataclass(frozen=True, slots=True)
class OMSEvent(BaseEvent):
    """Base class for all Order Management System events."""

    order_id: OrderId


@slot_init
@dataclass(frozen=True, slots=True)
class OrderSubmitted(OMSEvent):
    order: Order


@slot_init
@dataclass(frozen=True, slots=True)
class OrderAccepted(OMSEvent):
    pass


@slot_init
@dataclass(frozen=True, slots=True)
class OrderRejected(OMSEvent):
    reason: str


@slot_init
@dataclass(frozen=True, slots=True)
class OrderCancelled(OMSEvent):
    pass


@slot_init
@dataclass(frozen=True, slots=True)
class OrderExpired(OMSEvent):
    pass


@slot_init
@dataclass(frozen=True, slots=True)
class OrderReplaced(OMSEvent):
    new_quantity: Decimal
    new_limit_price: Decimal | None


@slot_init
@dataclass(frozen=True, slots=True)
class OrderPartiallyFilled(OMSEvent):
    fill_quantity: Decimal
    fill_price: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class OrderFilled(OMSEvent):
    fill_quantity: Decimal
    fill_price: Decimal
