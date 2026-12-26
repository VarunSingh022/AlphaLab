"""What a run keeps of every order it placed, kept as bytes once it is closed (v4.4, ADR-0089).

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules. Nothing here is public API.

A run that bounds its histories (:class:`~alphalab.runtime.retention.RetentionPolicy`)
still keeps each order and each execution report, which a late or repeated report
is judged against. They are what its memory grows with, so they are the part kept
as bytes; a run that keeps every history holds the same orders in its events, and
is left as it is.
"""

from __future__ import annotations

from typing import Final

from alphalab.common.evolve import evolve
from alphalab.common.packed import Form, packed_count, packed_map, packing_due
from alphalab.execution.report import ExecutionReport
from alphalab.oms.packing import packed_orders
from alphalab.runtime._pipeline.model import ExecutionPipelineState

#: How many orders close, and how many reports are booked, before they are packed
#: together. Packing costs each the same however many there are; this is what a
#: run holds as objects beside the bytes -- a couple of megabytes.
_PACK_AFTER: Final = 1024

_REPORTS: Final = Form(
    (ExecutionReport,),
    frozenset({"asset_id", "strategy_id", "liquidity_flag", "venue", "currency"}),
    "execution_id",
)


def packed(state: ExecutionPipelineState) -> ExecutionPipelineState:
    """``state`` with its closed orders and its reports kept as bytes, once enough wait.

    Equal to ``state``, and ``state`` itself when none is packed. Called between
    records, never during one.
    """

    oms = packed_orders(state.oms, _PACK_AFTER)
    execution = state.execution
    if packing_due(execution.reports, _PACK_AFTER):
        execution = evolve(execution, reports=packed_map(execution.reports, _REPORTS))
    if oms is state.oms and execution is state.execution:
        return state
    return evolve(state, oms=oms, execution=execution)


def packed_so_far(state: ExecutionPipelineState) -> tuple[int, int]:
    """How many closed orders and how many reports ``state`` keeps as bytes."""

    return packed_count(state.oms.completed_orders), packed_count(state.execution.reports)
