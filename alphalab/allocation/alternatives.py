"""Orders that are alternatives to each other, counted once (v4.4, ADR-0099).

A target and a stop on one position are two orders and one intention: what one of them
fills is taken from the other. A position that counted both would be sold twice, so a
long-only book refused the second and a ceiling charged it as a short. Of each set of
alternatives a strategy names (:attr:`~alphalab.common.order_terms.OrderTerms.one_of`),
only the largest purchase and the largest sale count.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.order_terms import OrderTerms

__all__ = ["Alternative", "SetOfAlternatives"]

_ZERO: Final = Decimal("0")

#: What an order is one of several alternatives for, in the metadata of the order.
_ONE_OF: Final = "one_of"

#: What names a set: the strategy, the instrument, and what its orders are one of.
type SetOfAlternatives = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class Alternative:
    """One order working as an alternative to others, as allocation reads it.

    Attributes:
        terms: The terms it was asked on.
        quantity: What is left of it to work, signed: positive to buy.
    """

    terms: OrderTerms
    quantity: Decimal

    def is_at(self, terms: OrderTerms) -> bool:
        """Whether an order on ``terms`` would be this one again.

        By what it trades at and how long it lives. The instant a day's order ends is
        the calendar's to say and the venue the router's, so neither is asked.
        """

        mine = self.terms
        return (
            mine.order_type is terms.order_type
            and mine.limit_price == terms.limit_price
            and mine.stop_price == terms.stop_price
            and mine.time_in_force is terms.time_in_force
        )


class _Sets:
    """What each set of alternatives counts for in a position, as a batch adds to it."""

    __slots__ = ("_counted", "_working")

    def __init__(self, working: Mapping[SetOfAlternatives, tuple[Alternative, ...]]) -> None:
        self._working = working
        self._counted: dict[SetOfAlternatives, tuple[Decimal, Decimal]] = {}

    def counted(self, of: SetOfAlternatives) -> tuple[Decimal, Decimal]:
        """The set's largest purchase and its largest sale, signed; nothing where it has none."""

        found = self._counted.get(of)
        if found is None:
            signed = [each.quantity for each in self._working.get(of, ())]
            found = max((_ZERO, *signed)), min((_ZERO, *signed))
        return found

    def beside(self, of: SetOfAlternatives, position: Decimal) -> Decimal:
        """``position`` without what the set counts for.

        What another order of the set is judged against: it would trade in place of the
        others and not after them. Either way, too: a sale that is an alternative to a
        purchase does not sell what the purchase would have bought.
        """

        return ACCOUNTING_CONTEXT.subtract(position, ACCOUNTING_CONTEXT.add(*self.counted(of)))

    def with_one_more(self, of: SetOfAlternatives, position: Decimal, signed: Decimal) -> Decimal:
        """``position`` with an order for ``signed`` among the set, which still counts once."""

        bought, sold = self.counted(of)
        now = (max(bought, signed), sold) if signed > 0 else (bought, min(sold, signed))
        self._counted[of] = now
        ctx = ACCOUNTING_CONTEXT
        moved = ctx.subtract(ctx.add(*now), ctx.add(bought, sold))
        return ctx.add(position, moved)

    def already(self, of: SetOfAlternatives, share: Decimal, terms: OrderTerms) -> Decimal:
        """Of a strategy's working ``share``, what an order on ``terms`` would ask for again.

        A target is measured against what already works toward it. Another alternative
        does not: it would trade in place of this one. The same one does.
        """

        ctx = ACCOUNTING_CONTEXT
        others = ctx.subtract(share, ctx.add(*self.counted(of)))
        for each in self._working.get(of, ()):
            if each.is_at(terms):
                others = ctx.add(others, each.quantity)
        return others
