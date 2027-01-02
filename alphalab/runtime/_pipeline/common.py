"""Constants and small records more than one of the pipeline's modules reads.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Final

from alphalab.common.evolve import evolve, slot_init
from alphalab.conventions.lot import LotSpecification
from alphalab.core.contribution import StrategyContribution
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.order_request import OrderRequest
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.feedback import OrderNews, VenueAsk
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.report import ExecutionReport
from alphalab.market.bar import IntervalUnit
from alphalab.oms.order import _ALGORITHM
from alphalab.oms.order import Order as OMSOrder
from alphalab.risk.decision import RiskDecision
from alphalab.runtime._pipeline.model import (
    ExecutionPipelineConfig,
    ExecutionPipelineState,
    SettlementRefusal,
)
from alphalab.strategy.events import Intent, IntentKind


@slot_init
@dataclass(frozen=True, slots=True)
class _Routed:
    """What routing a batch of requests produced, accumulated across one step."""

    decisions: tuple[RiskDecision, ...] = ()
    orders: tuple[OMSOrder, ...] = ()
    reports: tuple[ExecutionReport, ...] = ()
    fills: tuple[CoreFill, ...] = ()
    trades: tuple[CoreTrade, ...] = ()
    unpriced: tuple[OrderRequest, ...] = ()
    refusals: tuple[SettlementRefusal, ...] = ()
    #: Every request that never became an order, and why.
    dropped: tuple[tuple[OrderRequest, str], ...] = ()
    #: The resting orders withdrawn to make way for a forced trade (V44-F54).
    withdrawn: tuple[OMSOrder, ...] = ()
    #: What was refused before there was a request: an intent allocation declined, and
    #: an amendment, a cancel or a package that could not be made (ADR-0098).
    refused: tuple[OrderNews, ...] = ()

    def then(self, later: _Routed) -> _Routed:
        """This, followed by ``later``."""

        if later is _NO_ROUTING:
            return self
        if self is _NO_ROUTING:
            return later
        return _Routed(
            (*self.decisions, *later.decisions),
            (*self.orders, *later.orders),
            (*self.reports, *later.reports),
            (*self.fills, *later.fills),
            (*self.trades, *later.trades),
            (*self.unpriced, *later.unpriced),
            (*self.refusals, *later.refusals),
            (*self.dropped, *later.dropped),
            (*self.withdrawn, *later.withdrawn),
            (*self.refused, *later.refused),
        )


#: What a step carries when nothing was routed.
_NO_ROUTING: Final = _Routed()

#: The unit a fill is divided among the strategies of a netted order in, for
#: :attr:`~alphalab.strategy.events.FillEvent.attributed_quantity`. Every part
#: but the last is rounded to it and the last takes the remainder, so the parts
#: sum to the fill exactly (:func:`~alphalab.core.contribution.split_by_contribution`).
_ATTRIBUTION_QUANTUM: Final = Decimal("1E-12")

#: The order metadata key naming the buy-in an order covers, by its instant (FUT-035).
BUY_IN: Final = "buy_in"

_NOT_ORDERS: Final = (
    IntentKind.EXERCISE,
    IntentKind.CANCEL,
    IntentKind.ELECT,
    IntentKind.AMEND,
    # Placed whole, by _packages_requested (ADR-0062).
    IntentKind.PACKAGE,
    # Set by _capital_requested (ADR-0096).
    IntentKind.CAPITAL,
    # Told by _published, and kept by _wakes_asked (ADR-0109).
    IntentKind.PUBLISH,
    IntentKind.WAKE,
    # Carried out by _conversions_requested (ADR-0111).
    IntentKind.CONVERT,
)

#: Where a leg records its package's identity -- the first leg's order id --
#: and its legs' order ids, in its metadata, which every snapshot carries.
_PACKAGE: Final = "package_id"
_PACKAGE_LEGS: Final = "package_legs"

#: The package's label, its intent's ``instrument``: never resolved, and what a cancel names it
#: by (ADR-0138).
_PACKAGE_LABEL: Final = "package_label"

#: The most a package with a limit may come to, signed: what is paid (ADR-0110).
_PACKAGE_MOST: Final = "package_most"

#: Of a package a venue trades as one order: how many of it, signed, and the limit one is held
#: to, if it has one (ADR-0138).
_PACKAGE_UNITS: Final = "package_units"
_PACKAGE_LIMIT: Final = "package_limit"

#: The venue an order's terms name, where whoever it is sent to chooses one: what it is told
#: (ADR-0140). Among venues a run declares, the routing is recorded instead (ADR-0061).
_VENUE_ASKED: Final = "venue_asked"

_NO_LOTS: Mapping[str, LotSpecification] = MappingProxyType({})

_NO_MINIMUMS: Mapping[str, Decimal] = MappingProxyType({})

_NO_MULTIPLIERS: Mapping[str, Decimal] = MappingProxyType({})

#: Where a resting remainder's allowance is kept, in its order's metadata
#: (ADR-0060): the turns it may still take, or the instant its rest ends.
_REST_TURNS: Final = "remainder_turns"

_REST_UNTIL: Final = "remainder_until"

#: Of an order the account could not pay for when it would have filled, why: in its
#: metadata, for its strategy to be told (ADR-0118).
_UNPAID: Final = "unpaid"

#: Where an order kept from the market by its latency records the instant it
#: may first meet it, in its metadata (ADR-0060).
_READY_AT: Final = "latency_ready_at"

#: When a package may first fill: at the close of the instant it was decided in
#: (``_PACKAGE_FROM``) or of a later one (``_PACKAGE_AFTER``) -- the run's fill
#: timing, or a package placed from feedback, which rests.
_PACKAGE_FROM: Final = "package_from"

_PACKAGE_AFTER: Final = "package_after"

#: The bar that opened before a package's leg was decided, by its event's id: at
#: that bar the leg is priced at the close, not at the open (V44-F27).
_MISSED_OPEN: Final = "package_missed_open"

#: What a note that something is still due says while it is; it is gone once it is not.
_DUE: Final = "1"

#: That a limit order priced to take has still to meet a displayed book, in a run
#: that walks one (ADR-0086).
_BOOK_ARRIVAL: Final = "book_arrival"

#: That a limit order held to a later event found the market within its limit, or must
#: trade at once, and has still to take there, its instrument displaying no book
#: (V44-F58).
_TO_TAKE: Final = "to_take"

#: The annotations a run writes in an order's metadata and reads back as an
#: instant, the one it reads back as a count, and those that say something is due
#: (``_DUE``, or nothing): a payload restoring an order is held to them, so a corrupt
#: one is refused when it is read, not followed as an instant no time ever reaches
#: (v4.4, programme finding V44-F09).
INSTANT_ANNOTATIONS: Final = (_READY_AT, _REST_UNTIL, _PACKAGE_FROM, _PACKAGE_AFTER, BUY_IN)
COUNT_ANNOTATIONS: Final = (_REST_TURNS,)
DUE_ANNOTATIONS: Final = (_BOOK_ARRIVAL, _TO_TAKE)

#: How a fund's order fills at its NAV: in full (ADR-0076).
_DEALT_IN_FULL: Final = ImmediateFill()

#: The latency model a fill is simulated with once its latency was spent
#: waiting for its event: stamped at that event (ADR-0060).
_NO_LATENCY: Final = ConstantLatency(0.0)

#: The daily-or-longer interval units: a bar of one of these opens and closes a
#: session, so its open and close are auction prices.
_SESSION_UNITS: Final = frozenset({IntervalUnit.DAY, IntervalUnit.WEEK, IntervalUnit.MONTH})

#: The fill timings under which every simulated order is held to its asset's
#: next event: it has no turn at the event that decided it (EXE-001, ADR-0060).
_HELD_TIMINGS: Final = frozenset({FillTiming.NEXT_EVENT, FillTiming.NEXT_OPEN})


def _is_parent(config: ExecutionPipelineConfig, order: OMSOrder) -> bool:
    """Whether the run's execution plan works ``order`` in children, and the run does not."""

    return config.routing.works(order.metadata.get(_ALGORITHM))


def _works_slowly(config: ExecutionPipelineConfig, order: OMSOrder) -> bool:
    """Whether ``order`` is a plan's parent in a run that fills its other orders itself.

    A market order that is not about to trade, whatever its terms say: what would wait for one
    does not wait for it (ADR-0126). Where a plan works every order, what would wait is its
    parent too, and waits as it did.
    """

    return config.routing.simulates(None) and _is_parent(config, order)


def _limits_passed(decision: RiskDecision) -> tuple[tuple[str, Decimal, Decimal], ...]:
    """Each limit a refusal found passed: the rule, what it came to and what is allowed (v4.5)."""

    return tuple(
        (each.rule, each.current_value, each.allowed_value) for each in decision.violations
    )


def _asked_by(
    *strategy_ids: str, tags: tuple[tuple[str, ...], ...] = ()
) -> tuple[StrategyContribution, ...]:
    """Who asked for what became no part of an order: each with a share of nothing.

    ``tags`` is what each called what it asked for, where one named it (ADR-0125).
    """

    named = tags or ((),) * len(strategy_ids)
    return tuple(
        StrategyContribution(strategy_id, Decimal("0"), called)
        for strategy_id, called in zip(strategy_ids, named, strict=True)
    )


def _whose(intent: Intent) -> tuple[StrategyContribution, ...]:
    """The strategy of ``intent``, an instruction or a package that came to nothing."""

    return _asked_by(intent.strategy_id, tags=((intent.tag,),) if intent.tag else ())


def _with_untold(
    state: ExecutionPipelineState, untold: tuple[OrderNews, ...]
) -> ExecutionPipelineState:
    """``state`` with ``untold`` for its strategies still to hear (ADR-0098)."""

    return evolve(state, execution=evolve(state.execution, untold=untold))


def _with_unsent(
    state: ExecutionPipelineState, unsent: tuple[VenueAsk, ...]
) -> ExecutionPipelineState:
    """``state`` with ``unsent`` still to be asked of its orders' venue (ADR-0098)."""

    return evolve(state, execution=evolve(state.execution, unsent=unsent))
