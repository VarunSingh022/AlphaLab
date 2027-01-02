"""How much of its derived history a run keeps (v3.12, ledger PRF-004).

Every state a run threads keeps its histories whole: every market event it
published, every decision risk made, every OMS and execution event, every fill,
trade and equity point, every per-record step. A backtest wants that -- its
analytics are computed from it -- and a months-long live session cannot afford
it: memory grows with the session, and so does every checkpoint of it.

A :class:`RetentionPolicy` declares, in the pipeline's configuration, how many
entries of each kind of history a run keeps. It is data: it travels in the run's
snapshot and enters nothing a fill, a position or a cash balance is computed
from.

What is bounded, and what is not
--------------------------------
Only **derived** histories -- logs a later step reads no further back than its
newest entry, or than the entries appended during the same step. Positions, cash,
reservations, working orders, risk's running figures and every other piece of
state a step computes from are never touched, so a run with a policy holds
exactly the positions, cash and orders the same run without one holds. That is
what the policy may change, and all it may change:

=================== =============================================================
``market_history``  the market events published (``MarketState.history`` and
                    ``.events``) -- and the window a strategy's
                    :class:`~alphalab.runtime.context_views.HistoryView` reads
``steps``           the per-record results (``RunState.steps`` and ``.skipped``)
``audit_events``    each subsystem's audit trail: allocation, risk, OMS and
                    execution histories and events, and the portfolio's events
``results``         what the run produced: fills, trades, trade records, the
                    equity curve and the transaction ledger -- the inputs of
                    compiled analytics, which then describe the entries kept
``refusals``        what the strategies asked for and were refused (v4.5): the
                    cancels, amends, exercises, conversions, packages, capital and
                    publications in ``RuntimeState.events``
=================== =============================================================

The strategies' log is the one that is not history alone: a later step reads back the
elections and the failures in it. So ``audit_events`` does not reach it, and
``refusals`` lets go of the refusals and of nothing else. Until v4.5 nothing did: a
strategy whose cancels were refused at every quote grew the log, and every checkpoint
of it, by one each, under any policy (V45-F98).

``keep_equity`` (v4.3, ADR-0055) exempts the equity curve from ``results``: a
run that bounds its fills and ledger keeps every equity point, so its compiled
analytics describe its whole history. It is written into a snapshot only when it
is true, so a policy without it is stored exactly as before.

The OMS order book, the execution reports by order and, in a live session, the
routed and settled orders are kept for every order the run has placed: they are
state a later step looks orders up in, not history, and they grow with orders
rather than with events. Since v4.4 a run whose policy bounds anything keeps those
that are over as bytes, in about a sixth of the room (ADR-0089): each reads back as
it was, and a late or repeated report for it is answered as before.

When, and how much
------------------
Entries are dropped **between records** -- by
:meth:`~alphalab.runtime.run.RunEngine.advance`, after a record's step -- never
during one: a step reads the entries appended within it by position, and a log
that shortened mid-step would move them. A bounded log keeps at least its bound
and at most an eighth more (:func:`slack`): it is trimmed back to its bound once
it has grown that far past it, so that dropping costs nothing per record. The market
events of the instant still open are all kept, however many it has: closing it reads
every one, for the assets of a strategy's slice and the prices of a package's legs
(v4.4, V44-F57; a bound smaller than an instant cut both short before). Each
log counts what it has dropped
(:attr:`~alphalab.common.append_log.AppendOnlyLog.dropped`), and the count
travels in the snapshot with the entries.

A strategy's history window is exact. :class:`~alphalab.runtime.context_views.HistoryView`
reads only the newest ``market_history`` events, however many more the log
happens to hold, and refuses -- rather than shortens -- an answer that needs an
event older than that window, so a strategy sees the same history whenever the
log was last trimmed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from alphalab.common.append_log import AppendOnlyLog
from alphalab.runtime.exceptions import RuntimeValidationError

__all__ = [
    "RetentionPolicy",
    "slack",
    "trimmed",
]

#: How far past its bound a log grows before it is trimmed back, as a divisor
#: of the bound: an eighth.
_SLACK_DIVISOR: Final = 8


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """How many entries each kind of derived history keeps; ``None`` keeps all.

    The default keeps everything, which is what every run before v3.12 did. See
    the module docstring for exactly which logs each bound covers.

    Attributes:
        market_history: Market events kept, and a strategy's history window.
        steps: Per-record results kept.
        audit_events: Entries kept in each subsystem audit log.
        results: Fills, trades, trade records, equity points and ledger
            transactions kept, each.
        keep_equity: Whether the equity points are kept whole whatever
            ``results`` bounds (v4.3, ADR-0055).
        refusals: Refusals kept in the strategies' log (v4.5). Each strategy is
            told of every one as it happens, whatever is kept.

    Raises:
        RuntimeValidationError: If a bound is not a positive integer or ``None``,
            or ``keep_equity`` is not a boolean.
    """

    market_history: int | None = None
    steps: int | None = None
    audit_events: int | None = None
    results: int | None = None
    keep_equity: bool = False
    refusals: int | None = None

    def __post_init__(self) -> None:
        for name in ("market_history", "steps", "audit_events", "results", "refusals"):
            value = getattr(self, name)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise RuntimeValidationError(
                    f"RetentionPolicy.{name} is {value!r}; it must be a positive whole number "
                    "of entries, or None to keep every one."
                )
        if not isinstance(self.keep_equity, bool):
            raise RuntimeValidationError(
                f"RetentionPolicy.keep_equity is {self.keep_equity!r}; it must be True or False."
            )

    def __serializable__(self) -> dict[str, int | bool | None]:
        """The bounds, ``keep_equity`` only when it is true and ``refusals`` only when stated.

        Every policy written before v4.3 is stored, and so digested, exactly as
        it was (ADR-0055 section 5), and every one before v4.5.
        """

        stored: dict[str, int | bool | None] = {
            "market_history": self.market_history,
            "steps": self.steps,
            "audit_events": self.audit_events,
            "results": self.results,
        }
        if self.keep_equity:
            stored["keep_equity"] = True
        if self.refusals is not None:
            stored["refusals"] = self.refusals
        return stored

    @property
    def equity_bound(self) -> int | None:
        """The bound the equity points are trimmed to: ``results``, unless kept whole."""

        return None if self.keep_equity else self.results

    @property
    def keeps_everything(self) -> bool:
        """Whether no history is bounded -- the default, and every pre-v3.12 run."""

        return (
            self.market_history is None
            and self.steps is None
            and self.audit_events is None
            and self.results is None
            and self.refusals is None
        )


def slack(bound: int) -> int:
    """How far past ``bound`` a log grows before it is trimmed back: an eighth, at least one."""

    return max(1, bound // _SLACK_DIVISOR)


def trimmed[T](log: AppendOnlyLog[T], bound: int | None) -> AppendOnlyLog[T]:
    """``log`` trimmed back to ``bound`` once it has grown :func:`slack` past it; else ``log``."""

    if bound is None or len(log) <= bound + slack(bound):
        return log
    return log.retain_last(bound)
