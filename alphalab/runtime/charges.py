"""What each of a run's fills was charged, and by which charge (v4.5, ADR-0103).

A fill reaches the book with one cash figure, because the portfolio takes one. What it was
made of -- a broker's commission, an exchange's fee, a tax -- is not recorded beside it: it is
a function of the fill, its order and the run's cost model, all of which the run holds, and a
second copy would be a second thing to disagree. :func:`charges_paid` works it out again and
holds the answer to what was booked::

    paid = charges_paid(result.run.pipeline)
    duty = sum(fill.named["stamp duty"] for fill in paid)

It reads and changes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from uuid import UUID

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.core.enums import Side
from alphalab.execution.charges import ChargeSchedule
from alphalab.execution.costs import CostContext, ExecutionCostModel
from alphalab.oms.ids import OrderId
from alphalab.oms.status import Side as OMSSide
from alphalab.runtime._pipeline.economics import _economics_of
from alphalab.runtime._pipeline.venues import _simulator_for
from alphalab.runtime.exceptions import HistoryNotRetainedError, RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipelineState, ExecutionRouting

__all__ = ["FillCharges", "charges_paid"]

_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class FillCharges:
    """One fill's cash charges, itemized.

    Attributes:
        execution_id: The fill, as the run's execution reports name it.
        order_id: The order it filled.
        asset_id: What was traded.
        venue: Where.
        timestamp: When it filled.
        currency: What every amount here is in.
        commission: Its commission; below zero for a rebate.
        fees: Its fees.
        tax: Its taxes. The three come to what the book was charged.
        named: What the fill added to each :class:`~alphalab.execution.charges.Charge` of the
            cost model's schedules, by name and before it was rounded to money. Empty for a
            cost model that has none.
    """

    execution_id: str
    order_id: str
    asset_id: str
    venue: str
    timestamp: float
    currency: str
    commission: Decimal
    fees: Decimal
    tax: Decimal
    named: Mapping[str, Decimal]

    @property
    def total(self) -> Decimal:
        """What the book was charged."""

        ctx = ACCOUNTING_CONTEXT
        return ctx.add(ctx.add(self.commission, self.fees), self.tax)


@in_accounting_context
def charges_paid(state: ExecutionPipelineState) -> tuple[FillCharges, ...]:
    """Every simulated fill's charges, itemized, in the order they happened.

    Raises:
        HistoryNotRetainedError: If the run keeps a bounded history and has let go of some of
            its fills: what an order had come to before the rest is not there to read.
        RuntimeValidationError: If the run's orders execute at a venue, which charged them by
            its own schedule, or a fill was charged other than its cost model says.
    """

    if state.config.routing is ExecutionRouting.EXTERNAL:
        raise RuntimeValidationError(
            "The run's orders execute at a venue: what it charged is what it reported, and no "
            "cost model of the run's says what for."
        )
    history = state.execution.history
    if history.dropped:
        raise HistoryNotRetainedError(
            f"The run has let go of {history.dropped} of its execution reports, and what an order "
            "is charged depends on every fill it had."
        )
    units = state.portfolio.account.currency_units
    ctx = ACCOUNTING_CONTEXT
    so_far: dict[str, tuple[Decimal, Decimal]] = {}  # units filled, and their average price
    found = []
    for report in history:
        order = state.oms.orders.find(OrderId(UUID(report.order_id)))
        economics = _economics_of(state, report.asset_id)
        filled, average = so_far.get(report.order_id, (_ZERO, _ZERO))
        unit = average if economics is None or not filled else economics.size(average)
        passive = report.liquidity_flag == "MAKER"
        context = CostContext(
            report.asset_id,
            Side.BUY if order.side is OMSSide.BUY else Side.SELL,
            report.fill_quantity,
            report.fill_price,
            report.currency,
            report.venue,
            report.timestamp,
            minor_units=units.minor_units(report.currency),
            economics=economics,
            order_filled=filled,
            order_consideration=ctx.abs(ctx.multiply(unit, filled)),
            passive=passive,
        )
        simulator = _simulator_for(state, order)
        model = simulator.passive_costs if passive else simulator.costs
        commission, fees, tax = model.charged(context, report.fill_price)
        charges = FillCharges(
            report.execution_id,
            report.order_id,
            report.asset_id,
            report.venue,
            report.timestamp,
            report.currency,
            commission,
            fees,
            tax,
            _named(model, context, context.worth(report.fill_price)),
        )
        if charges.total != report.commission:
            raise RuntimeValidationError(
                f"The fill {report.execution_id} of {report.asset_id} was charged "
                f"{report.commission} {report.currency}, and the run's cost model charges it "
                f"{charges.total}: it is not the model the run was charged by."
            )
        found.append(charges)
        filled, average = order.averaged(filled, average, report.fill_quantity, report.fill_price)
        so_far[report.order_id] = filled, average
    return tuple(found)


def _named(
    model: ExecutionCostModel, context: CostContext, cash_base: Decimal
) -> Mapping[str, Decimal]:
    named: dict[str, Decimal] = {}
    asked: list[ChargeSchedule] = []
    for role in (model.commission_model, model.fee_model, model.tax_model):
        if isinstance(role, ChargeSchedule) and role not in asked:
            asked.append(role)
            named.update(role.itemize(context, cash_base))
    return MappingProxyType(named)
