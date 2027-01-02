"""What a state retains of its history, under the retention the run declares.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Final

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.market.events import MarketEvent
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.financing import ACCRUES
from alphalab.portfolio.settlement import _indexed
from alphalab.portfolio.types import TransactionType
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.packing import packed
from alphalab.runtime._pipeline.resale import _still_held_back
from alphalab.runtime.retention import slack, trimmed
from alphalab.strategy.events import (
    AmendRefused,
    CancelRefused,
    CapitalRefused,
    ConversionRefused,
    ExerciseRefused,
    PackageRefused,
    PublishRefused,
)
from alphalab.strategy.state import RuntimeState


def retained(state: ExecutionPipelineState) -> ExecutionPipelineState:
    """``state`` with each derived history held to the configured retention (PRF-004).

    Trims only the logs :mod:`alphalab.runtime.retention` names, only once one
    has grown past its bound by the slack, and never anything a step computes
    from; with nothing bounded, or nothing grown that far, ``state`` itself is
    returned. What a bounded run keeps of every order it placed is kept as bytes
    once the order is closed (:func:`~alphalab.runtime._pipeline.packing.packed`,
    v4.4). Called between records, never during one.
    """

    policy = state.config.retention
    if policy.keeps_everything:
        return state
    changes: dict[str, object] = {}

    market = state.market
    if not _in_the_open_instant(market.events, policy.market_history):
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
    ledger = portfolio.ledger
    held = partial(_still_held_back, state)
    transactions = trimmed(ledger.transactions, _ledger_bound(portfolio, policy.results, held))
    if transactions is not ledger.transactions:
        # Its own object while nothing of it is trimmed: a ledger keeps where its
        # accruals stand, and a new one reads all of itself to find them (LIM-006).
        ledger = evolve(ledger, transactions=transactions)
    if portfolio_events is not portfolio.events or ledger is not portfolio.ledger:
        changes["portfolio"] = evolve(portfolio, events=portfolio_events, ledger=ledger)

    for name in ("fills", "trades", "trade_records", "portfolio_snapshots"):
        log = getattr(state, name)
        bound = policy.equity_bound if name == "portfolio_snapshots" else policy.results
        kept = trimmed(log, bound)
        if kept is not log:
            changes[name] = kept

    strategy = _fewer_refusals(state.strategy, policy.refusals)
    if strategy is not state.strategy:
        changes["strategy"] = strategy
    return packed(evolve(state, **changes) if changes else state)


#: What is recorded of a request the run did not carry out, and nothing reads again.
_REFUSED: Final = (
    AmendRefused, CancelRefused, CapitalRefused, ConversionRefused, ExerciseRefused,
    PackageRefused, PublishRefused,
)  # fmt: skip


def _fewer_refusals(strategy: RuntimeState, bound: int | None) -> RuntimeState:
    """``strategy`` with its log's oldest refusals let go of, once ``bound`` is well passed.

    Its elections and its failures stay, whatever their number: later steps read them
    (v4.5, V45-F98). They are few, so the log is read whole only once in a while.
    """

    events = strategy.events
    if bound is None or len(events) <= bound + slack(bound):
        return strategy
    over = sum(isinstance(event, _REFUSED) for event in events) - bound
    if over <= slack(bound):
        return strategy
    kept, left = [], over
    for event in events:
        if left and isinstance(event, _REFUSED):
            left -= 1
        else:
            kept.append(event)
    dropped = strategy.refusals_dropped + over
    return replace(strategy.evolved(strategy.strategies, tuple(kept), ()), refusals_dropped=dropped)


def _in_the_open_instant(events: AppendOnlyLog[MarketEvent], bound: int | None) -> bool:
    """Whether trimming ``events`` to ``bound`` would drop one of the last instant's own.

    What closes an instant reads back every event of it: the assets a slice is of, and
    the prices a package's legs trade at. Until v4.4 a run that kept fewer events than an
    instant had records was shown a slice of the last few, and traded no package at all
    (V44-F57). They are in the order they were published, so the newest that would go
    says of all of them.
    """

    if bound is None or len(events) <= bound:
        return False
    return events[len(events) - bound - 1].timestamp == events[-1].timestamp


def _ledger_bound(
    portfolio: PortfolioState, bound: int | None, held: Callable[[], int] = lambda: 0
) -> int | None:
    """The ledger's bound, widened so nothing a restore rebuilds from is trimmed.

    A restore rebuilds the fills not yet settled (FUT-015) from the ledger they
    travel in, and a period's posting sums the accruals it has not closed
    (FUT-023): trimming one before it settles or posts would lose an obligation
    (ACC-015). The bound grows to keep the oldest such transaction and
    everything after it -- a settlement cycle's fills, a period's days -- and
    only while one is open. ``held`` is how far back the purchases reach that may not be sold
    yet, which say how much of a holding may (v4.5, ADR-0105).
    """

    if bound is None:
        return bound
    kept = len(portfolio.ledger.transactions)
    if kept <= bound + slack(bound):
        # Nothing is trimmed until a log stands that far past its bound, and a
        # wider bound is further off: asked on every record, this is not (v4.4).
        return bound
    return max(bound, _needed(portfolio), held())


def _needed(portfolio: PortfolioState) -> int:
    """How many of the ledger's newest entries reach back to the oldest still needed.

    Read from the oldest: what is not needed there is trimmed once it is an
    eighth of the rest, so the ledger a busy market holds open for days is read
    an entry or two at a time (v4.4), where it was read whole on every record.
    """

    transactions = portfolio.ledger.transactions
    accrued = portfolio.ledger._accrued()
    unsettled = _indexed(portfolio.unsettled)
    oldest = unsettled.oldest
    pending: frozenset[str] | None = None
    for depth, transaction in zip(range(len(transactions), 0, -1), transactions, strict=True):
        if oldest is not None and transaction.timestamp >= oldest.traded_at:
            if transaction.transaction_id == oldest.transaction_id:
                return depth
            # At its instant or since, and another: one of the others, if any.
            if pending is None:
                pending = frozenset(entry.transaction_id for entry in unsettled)
            if transaction.transaction_id in pending:
                return depth
        if accrued and transaction.type is TransactionType.ACCRUAL:
            place = transactions.dropped + len(transactions) - depth
            if accrued[transaction.metadata.get(ACCRUES)].closed < place:
                return depth
    return 0


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
retained.__module__ = "alphalab.runtime.execution_pipeline"
