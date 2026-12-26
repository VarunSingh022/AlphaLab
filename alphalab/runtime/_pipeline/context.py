"""The strategy context a step populates: what a strategy may see at its hook.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType
from typing import Final

from alphalab.allocation.state import AllocationState
from alphalab.common.evolve import evolve
from alphalab.execution.auction import AuctionReopening
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.market.state import MarketState
from alphalab.oms.state import OMSState
from alphalab.portfolio.engine import PortfolioState
from alphalab.risk.state import RiskState
from alphalab.runtime._pipeline.model import ContextFactory
from alphalab.runtime.context_views import (
    CapitalView,
    HistoryView,
    HoldingsView,
    MarketView,
    OrderView,
    PortfolioView,
    RiskView,
    UniverseView,
    _WorkingOrders,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.context import StrategyContext

#: A strategy that holds nothing.
_NO_HOLDINGS: Final[Mapping[str, Decimal]] = MappingProxyType({})

#: No instrument has reopened by auction.
_NO_REOPENINGS: Final[Mapping[str, AuctionReopening]] = MappingProxyType({})


def _populate_context(
    context_factory: ContextFactory,
    *,
    portfolio: PortfolioState,
    risk: RiskState,
    market: MarketState,
    market_prices: Mapping[str, Decimal],
    oms: OMSState,
    allocation: AllocationState,
    instruments: InstrumentRegistry | None,
    as_of: float,
    window: int | None,
    reopened: Mapping[str, AuctionReopening] = _NO_REOPENINGS,
) -> ContextFactory:
    """Wrap a caller's factory so the pipeline owns what only it can know.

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

    portfolio_view = PortfolioView(portfolio)
    risk_view = RiskView(risk)
    market_view = MarketView(market, market_prices)
    history_view = HistoryView(market, as_of, window)
    universe_view = UniverseView(instruments, as_of, reopened, market.auctions, market.controls)
    working = _WorkingOrders(oms, allocation)
    holdings = allocation.strategy_positions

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
            orders=OrderView._over(working, strategy_id),
            risk_view=risk_view,
            market=market_view,
            history=history_view,
            universe=universe_view,
            holdings=HoldingsView(
                None if holdings is None else holdings.get(strategy_id, _NO_HOLDINGS)
            ),
            capital=CapitalView(allocation, strategy_id),
        )

    return populate
