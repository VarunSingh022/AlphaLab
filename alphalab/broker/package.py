"""A package as a venue is asked for it: several orders it is to trade as one (v4.5, ADR-0138)."""

from dataclasses import dataclass
from decimal import Decimal

from alphalab.broker.exceptions import BrokerValidationError
from alphalab.broker.order import BrokerOrder
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.core.enums import Side as CoreSide

__all__ = ["BrokerPackage"]


@dataclass(frozen=True, slots=True)
class BrokerPackage:
    """Orders a venue trades together: every leg in step with the others, or none of it.

    What a :class:`~alphalab.broker.protocol.PackageBroker` is given. Each leg is an order of
    its own in the venue's mirror, under its own handle, and its fills come back under that;
    what makes them one is that the adapter sends them as one.

    Attributes:
        package_id: AlphaLab's name for it: its first leg's ``oms_order_id``.
        label: What its strategy calls it.
        units: How many of it, signed: below zero each leg is taken the other way round.
        legs: Its legs, each with its whole quantity and side.
        limit: The price of one, where it has one: what is paid less what is received, each
            leg at its ratio. Bought at that or less, sold at that or more, and below zero of a
            package that is paid to be taken. ``None`` is at the market.

    Raises:
        BrokerValidationError: If it has fewer than two legs, two under one handle, or no units,
            or a number in it is not one.
    """

    package_id: str
    label: str
    units: Decimal
    legs: tuple[BrokerOrder, ...]
    limit: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.package_id:
            raise BrokerValidationError("A package has an identifier.")
        if not self.units.is_finite() or self.units == 0:
            raise BrokerValidationError(f"A package is traded a number of times, got {self.units}.")
        if self.limit is not None and not self.limit.is_finite():
            raise BrokerValidationError(f"A package's limit is a finite price, got {self.limit}.")
        if len(self.legs) < 2:
            raise BrokerValidationError(f"A package has two legs or more, got {len(self.legs)}.")
        handles = [leg.broker_order_id for leg in self.legs]
        if len(set(handles)) != len(handles):
            raise BrokerValidationError(f"Two legs of a package share a handle: {handles}.")

    @property
    def ratios(self) -> tuple[Decimal, ...]:
        """What one of the package trades of each leg, signed: a sale's below zero."""

        return tuple(
            ACCOUNTING_CONTEXT.divide(
                leg.quantity if leg.side is CoreSide.BUY else -leg.quantity, self.units
            )
            for leg in self.legs
        )
