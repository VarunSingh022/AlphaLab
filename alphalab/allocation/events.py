"""Immutable domain events describing changes in Allocation State."""

from dataclasses import dataclass
from decimal import Decimal

from alphalab.common.events import BaseEvent
from alphalab.common.evolve import slot_init
from alphalab.core.contribution import StrategyContribution


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationEvent(BaseEvent):
    pass


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationStarted(AllocationEvent):
    num_intents: int


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationCompleted(AllocationEvent):
    num_orders_generated: int
    total_notional: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class NettingCompleted(AllocationEvent):
    asset_id: str
    net_quantity: Decimal
    side: str


@slot_init
@dataclass(frozen=True, slots=True)
class BudgetExceeded(AllocationEvent):
    """A batch was refused because it did not fit the remaining budget.

    Attributes:
        reason: Why the batch was refused.
        requested_notional: The batch's own notional.
        available_budget: What was left to commit -- the configured budget
            *minus* capital already committed to unsettled orders. It is not the
            configured budget: reporting that would say a batch of 900,000 was
            refused against 1,000,000, which reads as a contradiction rather
            than an explanation.
    """

    reason: str
    requested_notional: Decimal
    available_budget: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationRejected(AllocationEvent):
    reason: str


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationExecutionApplied(AllocationEvent):
    event_id: str
    timestamp: float
    order_id: str
    executed_notional: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class AllocationReservationReleased(AllocationEvent):
    event_id: str
    timestamp: float
    order_id: str
    released_notional: Decimal


@slot_init
@dataclass(frozen=True, slots=True)
class StrategiesCrossed(AllocationEvent):
    """What strategies asked for came to nothing between them, and each has it (v4.5, ADR-0133).

    One asked to buy what another asked to sell, so the account trades nothing. Each
    strategy's own position is what it asked for all the same: what one gave up, the other
    took, at the price the account was marked at.

    Attributes:
        asset_id: The instrument.
        price: The price it changed hands at, in the instrument's own currency.
        contributions: What each strategy took, signed. They add up to nothing.
    """

    asset_id: str
    price: Decimal
    contributions: tuple[StrategyContribution, ...]


@slot_init
@dataclass(frozen=True, slots=True)
class StrategyCapitalSet(AllocationEvent):
    """The run's allocator gave a member other capital than it had (v4.4, ADR-0096).

    Attributes:
        strategy_id: The member.
        capital: What it has from here on, in the budget's currency.
        previous: What it had.
        allocator: The strategy that set it.
    """

    strategy_id: str
    capital: Decimal
    previous: Decimal
    allocator: str
