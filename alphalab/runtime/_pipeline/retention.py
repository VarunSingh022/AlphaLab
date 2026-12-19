"""What a state retains of its history, under the retention the run declares.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from alphalab.common.evolve import evolve
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.financing import ACCRUAL_CLOSED, ACCRUES
from alphalab.portfolio.types import TransactionType
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime.retention import trimmed


def retained(state: ExecutionPipelineState) -> ExecutionPipelineState:
    """``state`` with each derived history held to the configured retention (PRF-004).

    Trims only the logs :mod:`alphalab.runtime.retention` names, only once one
    has grown past its bound by the slack, and never anything a step computes
    from; with nothing bounded, or nothing grown that far, ``state`` itself is
    returned. Called between records, never during one.
    """

    policy = state.config.retention
    if policy.keeps_everything:
        return state
    changes: dict[str, object] = {}

    market = state.market
    history = trimmed(market.history, policy.market_history)
    events = trimmed(market.events, policy.market_history)
    if history is not market.history or events is not market.events:
        changes["market"] = evolve(market, history=history, events=events)

    audit = policy.audit_events
    for name in ("allocation", "risk", "oms", "execution"):
        part = getattr(state, name)
        history = trimmed(part.history, audit)
        events = trimmed(part.events, audit)
        if history is not part.history or events is not part.events:
            changes[name] = evolve(part, history=history, events=events)

    portfolio = state.portfolio
    portfolio_events = trimmed(portfolio.events, audit)
    transactions = trimmed(portfolio.ledger.transactions, _ledger_bound(portfolio, policy.results))
    if (
        portfolio_events is not portfolio.events
        or transactions is not portfolio.ledger.transactions
    ):
        changes["portfolio"] = evolve(
            portfolio,
            events=portfolio_events,
            ledger=evolve(portfolio.ledger, transactions=transactions),
        )

    for name in ("fills", "trades", "trade_records", "portfolio_snapshots"):
        log = getattr(state, name)
        bound = policy.equity_bound if name == "portfolio_snapshots" else policy.results
        kept = trimmed(log, bound)
        if kept is not log:
            changes[name] = kept
    return evolve(state, **changes) if changes else state


def _ledger_bound(portfolio: PortfolioState, bound: int | None) -> int | None:
    """The ledger's bound, widened so nothing a restore rebuilds from is trimmed.

    A restore rebuilds the fills not yet settled (FUT-015) from the ledger they
    travel in, and a period's posting sums the accruals it has not closed
    (FUT-023): trimming one before it settles or posts would lose an obligation
    (ACC-015). The bound grows to keep the oldest such transaction and
    everything after it -- a settlement cycle's fills, a period's days -- and
    only while one is open.
    """

    if bound is None:
        return bound
    transactions = portfolio.ledger.transactions
    pending = {entry.transaction_id for entry in portfolio.unsettled}
    closed: set[object] = set()
    needed = 0
    for depth, transaction in enumerate(reversed(transactions.to_tuple()), start=1):
        if transaction.transaction_id in pending:
            needed = depth
        elif transaction.type is TransactionType.ACCRUAL:
            key = transaction.metadata.get(ACCRUES)
            if transaction.metadata.get(ACCRUAL_CLOSED):
                closed.add(key)
            elif key not in closed:
                needed = depth
    return max(bound, needed)


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
retained.__module__ = "alphalab.runtime.execution_pipeline"
