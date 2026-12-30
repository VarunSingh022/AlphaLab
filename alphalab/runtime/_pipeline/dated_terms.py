"""The terms a run's instruments have now (v4.5, ADR-0107).

An instrument may state what its tick, its lot, its settlement, its margin and its resale became,
and when. A run's state holds its registry as those terms stand, and takes up the next ones at
the first thing it does at or after their instant. So whatever reads an instrument reads what is
in effect, and what a strategy is shown says nothing of what is to come. The registry is written
and identified as it was declared.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from alphalab.common.evolve import evolve
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.risk_checks import _grouped_book


def _in_effect(state: ExecutionPipelineState, at: float) -> ExecutionPipelineState:
    """``state`` with its instruments' terms as they stand at ``at``.

    One emptiness check, for a run whose instruments change none. The buckets its limits
    bound are grouped again, since the book keeps them by the registry they were read from.
    """

    registry = state.config.instruments
    if registry is None or not registry.revised:
        return state
    now = registry.in_effect(at)
    if now is registry:
        return state
    config = evolve(state.config, instruments=now)
    return evolve(state, config=config, portfolio=_grouped_book(state.portfolio, config))
