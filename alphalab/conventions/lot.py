"""The quantity grid: how much of a thing may be traded at once.

A lot size is not a multiplier and not a tick size. It constrains *quantity*
where the multiplier scales *value* and the tick constrains *price*, and the
three are independent: an instrument can have a lot size of 1 and a multiplier
of 1,000, or a lot of 100 and a multiplier of 1.

Markets differ here more than anywhere else in this package. A US equity trades
in single shares with odd lots routinely accepted; an Indian derivative trades
only in exchange-declared lots that the exchange revises; a Japanese equity
trades in units of 100; a crypto venue quotes a step size with eight decimals.
None of those is the default, so :class:`LotSpecification` has none.

A bonus issue, a split or a rights issue leaves a holding that is no whole number of
lots. Some venues take the odd part back: Shanghai sells what of a balance is less than a
lot, all of it in one order. A venue that does says so
(:attr:`LotSpecification.closes_remainder`), and at any other the part stays where it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import (
    ROUND_FLOOR,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
)
from typing import Any, Final

from alphalab.common.arithmetic import ACCOUNTING_PRECISION
from alphalab.conventions.exceptions import ConventionInputError, ConventionViolationError

__all__ = ["LotSpecification", "lot_from_primitives", "lots_in", "round_down_to_lot"]

#: Lot arithmetic is exact or refused: a remainder, a lot count and a rounded
#: quantity are computed at the accounting precision with ``Inexact`` trapped,
#: whatever context the caller runs in. Until v3.11 they ran in the caller's
#: context, where a division rounded *before* the floor was taken: under a
#: precision of 5, ``round_down_to_lot(12345.9, lot 1)`` returned 12346 -- a
#: quantity further from zero than the one asked for (ledger NUM-013).
_EXACT: Final = Context(
    prec=ACCOUNTING_PRECISION,
    rounding=ROUND_FLOOR,
    Emin=-999999,
    Emax=999999,
    traps=[InvalidOperation, DivisionByZero, Overflow, Inexact],
)


def _remainder(magnitude: Decimal, lot_size: Decimal) -> Decimal:
    """``magnitude mod lot_size``, exactly, or a refusal."""

    try:
        return _EXACT.remainder(magnitude, lot_size)
    except (InvalidOperation, Inexact) as exc:
        raise ConventionViolationError(
            f"{magnitude} is {ACCOUNTING_PRECISION} or more significant digits of "
            f"{lot_size} lots; it cannot be divided into lots exactly."
        ) from exc


def _exactly(operation: str, left: Decimal, right: Decimal) -> Decimal:
    try:
        if operation == "whole lots":
            return _EXACT.divide_int(left, right)
        if operation == "times":
            return _EXACT.multiply(left, right)
        return _EXACT.divide(left, right)
    except (InvalidOperation, Inexact) as exc:
        raise ConventionViolationError(
            f"{left} and {right} need more than {ACCOUNTING_PRECISION} significant digits to "
            "count in lots exactly."
        ) from exc


@dataclass(frozen=True, slots=True)
class LotSpecification:
    """The quantity increment an instrument trades in.

    Attributes:
        lot_size: The quantity step. ``Decimal("1")`` for a market trading in
            whole single units, ``Decimal("0.00001")`` for a crypto venue's step
            size, ``Decimal("50")`` for an index derivative quoted in lots of
            fifty.
        minimum_quantity: The smallest tradable quantity, which is not always
            one lot -- a venue may require a minimum of five lots. Must itself
            be a whole number of lots.
        closes_remainder: Whether the venue takes in one sale what a holding has
            beyond whole lots, or a whole holding below the minimum, with whole lots
            beside it or alone (v4.5). See :meth:`admits_sale`.
        maximum_quantity: The most one order may be for, or ``None`` where the venue states
            none (v4.5, ADR-0130): a million shares in Shanghai, some lots of an index
            option in Mumbai. A whole number of lots, and no less than the minimum. What is
            asked for beyond it is placed in several orders. See :meth:`in_orders`.

    Raises:
        ConventionInputError: If a value is not positive, the minimum or the maximum is
            not a whole number of lots, or the maximum is less than the minimum.
    """

    lot_size: Decimal
    minimum_quantity: Decimal
    closes_remainder: bool = False
    maximum_quantity: Decimal | None = None

    def __serializable__(self) -> dict[str, Any]:
        """The fields, what v4.5 added only when it is stated: as it always was, without."""

        most = self.maximum_quantity
        return {
            "lot_size": self.lot_size,
            "minimum_quantity": self.minimum_quantity,
            **({"closes_remainder": True} if self.closes_remainder else {}),
            **({} if most is None else {"maximum_quantity": most}),
        }

    @classmethod
    def __from_serializable__(cls, written: Any) -> LotSpecification:
        """The inverse of :meth:`__serializable__`."""

        return lot_from_primitives(written)

    def __post_init__(self) -> None:
        if not isinstance(self.closes_remainder, bool):
            raise ConventionInputError(
                f"closes_remainder is True or False, got {self.closes_remainder!r}."
            )
        if self.lot_size <= Decimal("0"):
            raise ConventionInputError(
                f"lot_size is {self.lot_size}; a non-positive step admits every quantity and "
                "constrains nothing."
            )
        if self.minimum_quantity <= Decimal("0"):
            raise ConventionInputError(
                f"minimum_quantity is {self.minimum_quantity}; a market with no minimum states "
                "one lot, not zero."
            )
        if _remainder(self.minimum_quantity, self.lot_size) != Decimal("0"):
            raise ConventionInputError(
                f"minimum_quantity {self.minimum_quantity} is not a whole number of "
                f"{self.lot_size} lots, so the smallest tradable quantity is not tradable."
            )
        most = self.maximum_quantity
        if most is not None and (
            not isinstance(most, Decimal)
            or not most.is_finite()
            or most < self.minimum_quantity
            or _remainder(most, self.lot_size) != Decimal("0")
        ):
            raise ConventionInputError(
                f"maximum_quantity is a whole number of {self.lot_size} lots, no less than the "
                f"minimum of {self.minimum_quantity}, or None; got {most!r}."
            )

    @classmethod
    def single_units(cls) -> LotSpecification:
        """One unit per lot, minimum one. A US-style cash equity, stated rather
        than assumed -- it is a real convention that happens to be the simplest,
        not the absence of one."""

        return cls(lot_size=Decimal("1"), minimum_quantity=Decimal("1"))

    def admits(self, quantity: Decimal) -> bool:
        """Whether ``quantity`` is tradable: a whole number of lots, at or above
        the minimum. Sign is ignored -- a short of 50 is as tradable as a long
        of 50, and direction is not this type's question."""

        magnitude = quantity.copy_abs()
        return magnitude >= self.minimum_quantity and _remainder(
            magnitude, self.lot_size
        ) == Decimal("0")

    def admits_sale(self, quantity: Decimal, held: Decimal) -> bool:
        """Whether ``quantity`` may be sold out of a holding of ``held``.

        Whatever :meth:`admits`; and, where the venue takes a remainder, the odd part of
        the holding whole, with whole lots beside it or alone, and all of a holding
        below the minimum. Of 130 in lots of 100: 30, 100 or 130, and never 20. Of 150
        where the least is 200 and the step one: 150.
        """

        if self.admits(quantity):
            return True
        if not self.closes_remainder or not Decimal("0") < quantity <= held:
            return False
        odd = _remainder(held, self.lot_size)
        if _remainder(quantity, self.lot_size) != odd:
            return False
        return quantity in (held, odd) or quantity >= self.minimum_quantity

    def largest_sale(self, quantity: Decimal, held: Decimal) -> Decimal:
        """The most of ``held`` that may be sold in one order, no more than ``quantity``."""

        most = round_down_to_lot(quantity, self)
        if not self.closes_remainder or held <= Decimal("0"):
            return most
        within = min(quantity, held)
        odd = _remainder(held, self.lot_size)
        candidates = [most, held]
        if within >= odd:
            lots = _exactly("whole lots", within - odd, self.lot_size)
            candidates += [odd, odd + _exactly("times", lots, self.lot_size)]
        return max(
            (each for each in candidates if each <= within and self.admits_sale(each, held)),
            default=most,
        )

    def least_sale(self, quantity: Decimal, held: Decimal) -> Decimal:
        """The least that may be sold of ``held`` in one order, no less than ``quantity``.

        Zero when no sale of the holding is as large.
        """

        lots = _exactly("whole lots", quantity, self.lot_size)
        most = _exactly("times", lots, self.lot_size)
        up = most if most == quantity else most + self.lot_size
        candidates = [max(up, self.minimum_quantity)]
        if self.closes_remainder:
            odd = _remainder(held, self.lot_size)
            with_odd = most + odd
            candidates += [held, odd, with_odd, with_odd + self.lot_size]
        return min(
            (
                each
                for each in candidates
                if quantity <= each <= held and self.admits_sale(each, held)
            ),
            default=Decimal("0"),
        )

    def in_orders(self, quantity: Decimal) -> tuple[Decimal, ...]:
        """``quantity``, signed, as the orders the venue takes of it: each the largest it may be,
        and the last what is left.

        Where that would be less than the smallest order, the one before gives it the
        difference. One within the maximum is itself.
        """

        most, left = self.maximum_quantity, quantity.copy_abs()
        if most is None or left <= most:
            return (quantity,)
        whole = _exactly("whole lots", left, most)
        orders = [most] * int(whole)
        rest = _remainder(left, most)
        if rest:
            short = self.minimum_quantity - rest
            if short > Decimal("0") and self.admits(rest + short) and self.admits(most - short):
                orders[-1], rest = most - short, rest + short
            orders.append(rest)
        return tuple(-each for each in orders) if quantity < Decimal("0") else tuple(orders)

    def require(self, quantity: Decimal) -> Decimal:
        """``quantity`` if it is tradable, else a refusal naming why.

        Raises:
            ConventionViolationError: If it is below the minimum or not a whole
                number of lots. Rounding it silently is what this refuses: an
                order for 150 where the lot is 100 is either 100 or 200, and
                which one is the caller's decision.
        """

        magnitude = quantity.copy_abs()
        if magnitude < self.minimum_quantity:
            raise ConventionViolationError(
                f"{quantity} is below the minimum tradable quantity of {self.minimum_quantity}."
            )
        if _remainder(magnitude, self.lot_size) != Decimal("0"):
            raise ConventionViolationError(
                f"{quantity} is not a whole number of {self.lot_size} lots. Rounding it here "
                "would choose between two different orders on the caller's behalf."
            )
        return quantity


def lot_from_primitives(value: Any, where: str = "lot") -> LotSpecification:
    """Read a :class:`LotSpecification` back from its serialized form.

    Raises:
        ConventionInputError: If a field is missing, unknown or malformed.
    """

    stated = {"lot_size", "minimum_quantity"}
    added = {"closes_remainder", "maximum_quantity"}
    if not isinstance(value, Mapping) or not stated <= set(value) <= stated | added:
        raise ConventionInputError(
            f"{where} is a mapping of lot_size and minimum_quantity, got {value!r}."
        )
    if "closes_remainder" in value and value["closes_remainder"] is not True:
        raise ConventionInputError(
            f"{where}.closes_remainder is written only when the venue takes a remainder, got "
            f"{value['closes_remainder']!r}."
        )
    return LotSpecification(
        _size(value["lot_size"], f"{where}.lot_size"),
        _size(value["minimum_quantity"], f"{where}.minimum_quantity"),
        closes_remainder="closes_remainder" in value,
        maximum_quantity=_size(value["maximum_quantity"], f"{where}.maximum_quantity")
        if "maximum_quantity" in value
        else None,
    )


def _size(text: Any, where: str) -> Decimal:
    if isinstance(text, bool) or not isinstance(text, str | int | Decimal):
        raise ConventionInputError(f"{where} is a decimal written as text, got {text!r}.")
    try:
        size = Decimal(text)
    except InvalidOperation as exc:
        raise ConventionInputError(f"{where} is not a decimal: {text!r}.") from exc
    if not size.is_finite():
        raise ConventionInputError(f"{where} is not a finite decimal: {text!r}.")
    return size


def lots_in(quantity: Decimal, specification: LotSpecification) -> Decimal:
    """How many lots ``quantity`` is, signed the way ``quantity`` is.

    Raises:
        ConventionViolationError: If ``quantity`` is not a whole number of lots.
            A fractional lot count is not a quantity any venue accepts, and
            returning one invites it to be multiplied by a lot value.
    """

    if _remainder(quantity.copy_abs(), specification.lot_size) != Decimal("0"):
        raise ConventionViolationError(
            f"{quantity} is not a whole number of {specification.lot_size} lots, so it is not "
            "a lot count."
        )
    return _exactly("divide", quantity, specification.lot_size)


def round_down_to_lot(quantity: Decimal, specification: LotSpecification) -> Decimal:
    """The largest tradable quantity no further from zero than ``quantity``.

    Always toward zero, so a long shrinks and a short shrinks: rounding a
    position *up* in magnitude would add exposure the caller did not ask for.
    Returns zero when the magnitude is below the minimum, which is the honest
    answer -- there is no tradable quantity there.
    """

    magnitude = quantity.copy_abs()
    lots = _exactly("whole lots", magnitude, specification.lot_size)
    rounded = _exactly("times", lots, specification.lot_size)
    if rounded < specification.minimum_quantity:
        return Decimal("0")
    return rounded.copy_negate() if quantity < Decimal("0") else rounded
