"""The strategy context a step populates: what a strategy may see at its hook.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from functools import partial
from types import MappingProxyType
from typing import Final

from alphalab.common.evolve import evolve
from alphalab.portfolio.fx import FxRates
from alphalab.portfolio.fx_margin import FxMarginPosition, fx_margin_positions
from alphalab.runtime._pipeline.margin import margin_position
from alphalab.runtime._pipeline.model import (
    ContextFactory,
    ExecutionPipelineState,
    MarginPosition,
)
from alphalab.runtime._pipeline.resale import _awaits_delivery, _units_held_back
from alphalab.runtime._pipeline.strategy_results import _made_or_none
from alphalab.runtime.context_views import (
    _NO_ORDERS,
    CapitalView,
    HistoryView,
    HoldingsView,
    MarketView,
    OrderView,
    PortfolioView,
    ResultsView,
    RiskView,
    UniverseView,
    _WorkingOrders,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.context import StrategyContext

#: A strategy that holds nothing.
_NO_HOLDINGS: Final[Mapping[str, Decimal]] = MappingProxyType({})


class _Margins:
    """The account's margin at a hook's instant, read when a strategy asks for it (ADR-0097).

    Not worked out for a context whose strategy does not: it goes over what the account
    holds on margin, which is why the step's own check keeps its sums instead.
    """

    __slots__ = ("_as_of", "_rates", "_state")

    def __init__(self, state: ExecutionPipelineState, rates: FxRates, as_of: float) -> None:
        self._state = state
        self._rates = rates
        self._as_of = as_of

    def account(self) -> MarginPosition | None:
        """What the positions held on margin require, or ``None`` where none is."""

        return margin_position(self._state, self._rates, self._as_of)

    def dealers(self) -> tuple[FxMarginPosition, ...]:
        """What each of the account's FX margin agreements requires (ADR-0085)."""

        return fx_margin_positions(self._state.portfolio, self._rates, self._as_of)


def _populate_context(
    context_factory: ContextFactory,
    state: ExecutionPipelineState,
    rates: FxRates,
    as_of: float,
) -> ContextFactory:
    """Wrap a caller's factory so the pipeline owns what only it can know.

    Everything a strategy is shown is ``state``'s, as it stands when it is asked.
    ``as_of`` is the look-ahead bound: the instant of the hook, never a wall clock. A
    strategy sees everything up to and including what it is being told, and nothing after.

    The caller's :data:`ContextFactory` signature is unchanged and every
    existing factory keeps working: this calls it, then overlays the eight fields
    the pipeline is authoritative for. ``clock``, ``logger`` and ``config`` are
    passed through exactly as supplied -- which is what keeps
    :mod:`alphalab.reinforcement_learning`'s ``_PendingDecision`` channel, which
    rides on ``config``, working untouched.

    ``history`` and ``universe`` joined the overlay in v2.15, completing the
    boundary ADR-0026 deferred them from, ``holdings`` -- the strategy's own
    position as allocation measures it -- in v4.3, and ``capital`` -- what its weights are
    fractions of (ADR-0096) -- in v4.4. Each is a reference to state already in
    scope -- the market engine's event log, the config's registry, the allocation --
    so none changes what this function costs.

    **Pipeline-owned fields always win.** A caller that supplies a ``portfolio``
    has it replaced rather than merged, because a caller-installable portfolio
    is the second source of truth ADR-0026 decision 1 exists to prevent, and a
    test could otherwise pass against a fabricated book.

    Each context costs a ``replace`` and its views, which are references: a
    strategy's orders are read from ``oms`` and ``allocation`` when it asks for
    them (v4.4), and nothing here scans, copies or recomputes.

    Raises:
        RuntimeValidationError: If the caller's factory does not return a
            :class:`~alphalab.strategy.context.StrategyContext`. Substituting one
            would hand the strategy a context whose provenance nobody can state,
            which is the failure ADR-0026 decision 10 refuses.
    """

    portfolio, allocation, market = state.portfolio, state.allocation, state.market
    instruments = state.config.instruments
    held_back = None
    if (instruments is not None and instruments.resold) or _awaits_delivery(state):
        held_back = partial(_units_held_back, state, as_of)
    portfolio_view = PortfolioView(portfolio, held_back)
    if portfolio.account.agreements or (instruments is not None and instruments.margined):
        risk_view = RiskView(state.risk, _Margins(state, rates, as_of))
    else:
        risk_view = RiskView(state.risk)
    market_view = MarketView(market, state.market_prices)
    history_view = HistoryView(market, as_of, state.config.retention.market_history)
    universe_view = UniverseView(
        instruments, as_of, state.execution.reopened, market.auctions, market.controls
    )
    # None is working on most records of a run whose orders fill in the step that places them.
    working = _WorkingOrders(state.oms, allocation) if allocation.contributions else None
    holdings = allocation.strategy_positions
    made = None
    if allocation.budget.keep_results:
        made = partial(_made_or_none, state, rates, as_of)

    def populate(strategy_id: str) -> StrategyContext:
        supplied = context_factory(strategy_id)
        if not isinstance(supplied, StrategyContext):
            raise RuntimeValidationError(
                f"The context factory returned {type(supplied).__name__} for strategy "
                f"{strategy_id!r}, not a StrategyContext. The pipeline overlays the "
                "portfolio, orders, risk and market it owns onto the context a caller "
                "builds, and it cannot overlay them onto something else. Nothing is "
                "substituted: a strategy is never handed a context this pipeline "
                "cannot vouch for."
            )
        return evolve(
            supplied,
            portfolio=portfolio_view,
            orders=_NO_ORDERS if working is None else OrderView._over(working, strategy_id),
            risk_view=risk_view,
            market=market_view,
            history=history_view,
            universe=universe_view,
            holdings=HoldingsView(
                None if holdings is None else holdings.get(strategy_id, _NO_HOLDINGS)
            ),
            capital=CapitalView(allocation, strategy_id),
            results=ResultsView(allocation, strategy_id, made),
        )

    return populate
