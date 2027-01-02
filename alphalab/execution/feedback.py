"""What has become of a run's orders and is still to be told, and what is still to be asked.

A step tells its strategies what it did to their orders. What happens to an order
between two steps is kept in :class:`~alphalab.execution.state.ExecutionState` as an
:class:`OrderNews` until the next step tells it, and what a strategy asks of an order
its venue holds is kept there as a :class:`VenueAsk` until a session has sent it
(v4.4, ADR-0098). Both are values, and a saved run carries them.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from alphalab.core.contribution import StrategyContribution


@dataclass(frozen=True, slots=True)
class OrderNews:
    """What became of one order outside a step, which its strategies have still to be told.

    A venue filled or ended it, a split or a settlement ended it, the execution plan
    working it did, or it was asked for from ``on_fill`` or ``on_order``, whose step had
    told all it had to tell. Kept from then to the end of the next step, where a
    strategy hears it as it hears of anything a step did: a fill in ``on_fill``, and
    where the order stands in ``on_order``.

    Attributes:
        order_id: The order; for a request refused before there was one, what names the
            refusal.
        contributions: Who asked for it, as the ledger held it then: an ended order's
            entry is gone by the time they are told. Whoever asked for what was refused
            has a share of nothing.
        execution_id: The fill, for one; empty for an ending, a change or a refusal.
        child_id: Whose fill it was, when a child of the order's filled: told in
            ``on_child_fill``, as a historical plan's are.
        reason: Why it ended or was refused, in the venue's words when it was the
            venue's doing; empty when nothing was said.
        refused: The instrument, or a package's label, for a request refused before it
            became an order; empty for an order's.
        breached: For a request risk refused, each limit it would have passed: the rule's
            name, what it came to and what is allowed (v4.5, ADR-0098). Empty otherwise.
        crossed: For what strategies took of each other, the instrument and the price it
            changed hands at (v4.5, ADR-0133); ``contributions`` is what each took. ``None``
            for an order, or a request.
    """

    order_id: str
    contributions: tuple[StrategyContribution, ...]
    execution_id: str = ""
    child_id: str = ""
    reason: str = ""
    refused: str = ""
    breached: tuple[tuple[str, Decimal, Decimal], ...] = ()
    crossed: tuple[str, Decimal] | None = None

    def __serializable__(self) -> dict[str, Any]:
        """The fields, v4.5's only where there is one: a release before it knows none."""

        written = {
            "order_id": self.order_id,
            "contributions": self.contributions,
            "execution_id": self.execution_id,
            "child_id": self.child_id,
            "reason": self.reason,
            "refused": self.refused,
        }
        if self.breached:
            written["breached"] = self.breached
        if self.crossed is not None:
            written["crossed"] = self.crossed
        return written


@dataclass(frozen=True, slots=True)
class VenueAsk:
    """A cancel or an amendment a strategy asked for of an order its venue holds (ADR-0098).

    Kept until the session that holds the order's venue has sent it. The book changes
    when the venue says that it did it, and not before.

    Attributes:
        order_id: The order.
        strategy_id: The strategy that asked, which alone placed it.
        asked_at: When it asked.
        quantity: The order's whole quantity after the amendment, what has filled
            included; ``None`` for a cancel.
        limit_price: Its limit after the amendment; ``None`` for a cancel.
    """

    order_id: str
    strategy_id: str
    asked_at: float
    quantity: Decimal | None = None
    limit_price: Decimal | None = None

    @property
    def cancels(self) -> bool:
        """Whether it asks for the order to be withdrawn."""

        return self.quantity is None


@dataclass(frozen=True, slots=True)
class Wake:
    """A timer a strategy asked for, and has not been given yet (v4.5, ADR-0109).

    Attributes:
        strategy_id: Whom it wakes.
        name: What the strategy named it: the ``timer_id`` it is given.
        at: When.
    """

    strategy_id: str
    name: str
    at: float
