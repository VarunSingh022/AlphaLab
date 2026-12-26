"""A queue model holds every resting limit order, however it came to rest (v4.4.0).

Two ways an order passed its queue by, both as old as the queue models (v4.1.1,
ledger FUT-011), found while order-by-order places were being built:

* **V44-F30.** A step told the orders it had placed by counting how many were
  working, so an order placed at an event that also ended another in its
  instrument -- a quote moved by a cancel and a new order, or by an amend --
  joined no queue there. It started from an unknown one at its next event, and a
  market maker that re-quoted filled nothing where the same order alone filled.
* **V44-F31.** An order that reached the market after a halt had ended, and so
  waited for no auction, was worked at the reopening's own event with no queue
  at all: the market touching its limit filled it whole, whatever was ahead.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.order_terms import OrderTerms
from alphalab.execution.policy import FillTiming
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.registry import declare_trading_controls
from alphalab.market.bar import Bar
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from tests.integration.harness import context_factory, equity, registry_of
from tests.integration.test_queue_model import (
    ACME,
    ACME_RECORD,
    LIMIT,
    QUEUE,
    SELLER,
    T0,
    Poster,
    bar,
    config,
    dataset,
    fills,
    quote,
    run,
    strategies,
    tick,
)

D = Decimal
HUNDRED = D("100")
OLD = D("99.90")


def _limit(price: Decimal, at: float, quantity: Decimal = HUNDRED) -> Intent:
    return Intent("S", ACME, quantity, terms=OrderTerms.limit(price), timestamp=at)


def _positions(result: Any) -> dict[Decimal, Decimal | None]:
    """What is ahead of each order still resting when the run ended, by its limit."""

    return {held.limit_price: held.ahead for held in result.queue.positions.values()}


# --- V44-F30: a step that places an order may end another ---------------------------


class Requoter(Poster):
    """Rests at 99.90 and moves to 99.99 a second later, in one of three ways -- or starts there."""

    def __init__(self, how: str) -> None:
        super().__init__()
        self.how = how

    def _place(self, timestamp: float) -> Iterable[Intent]:
        second = timestamp - T0
        if second == 0:
            return () if self.how == "alone" else (_limit(OLD, timestamp),)
        if second != 1:
            return ()
        moved = _limit(LIMIT, timestamp)
        if self.how == "amend":
            return (replace(moved, kind=IntentKind.AMEND),)
        if self.how == "cancel and replace":
            return (_withdrawn(timestamp), moved)
        return (moved,)


def _withdrawn(at: float) -> Intent:
    return Intent("S", ACME, D(0), timestamp=at, kind=IntentKind.CANCEL)


#: 300 rest at 99.99 as the order is placed there; 320 are sold to them, then 50.
REQUOTED = (
    quote(0, "99.99", "300", "100.01", "300"),
    quote(1, "99.99", "300", "100.01", "300"),
    tick(2, "99.99", "320", SELLER),
    tick(3, "99.99", "10", SELLER),
)


@pytest.mark.parametrize("how", ["cancel and replace", "amend"])
def test_a_quote_moved_joins_its_queue_where_it_is_placed(how: str) -> None:
    moved, alone = run(REQUOTED, poster=Requoter(how)), run(REQUOTED, poster=Requoter("alone"))
    assert fills(moved) == [
        (2.0, D("20.000000"), LIMIT, "MAKER"),
        (3.0, D("10.000000"), LIMIT, "MAKER"),
    ]
    assert fills(moved) == fills(alone)
    assert _positions(moved) == _positions(alone) == {LIMIT: D(0)}


def test_every_order_a_step_places_joins_whatever_it_ends() -> None:
    """One order withdrawn and two placed, at prices the book displays nothing better than."""

    class Ladder(Poster):
        def _place(self, timestamp: float) -> Iterable[Intent]:
            second = timestamp - T0
            if second == 0:
                return (_limit(OLD, timestamp),)
            if second == 1:
                # A buy at the best bid, and a sell at the best offer.
                return (
                    _withdrawn(timestamp),
                    _limit(LIMIT, timestamp),
                    _limit(D("100.01"), timestamp, D("-40")),
                )
            return ()

    result = run(REQUOTED[:2], poster=Ladder())
    assert _positions(result) == {LIMIT: D("300"), D("100.01"): D("300")}


PEER = equity("PEER")


def test_an_order_an_event_gives_no_turn_joins_no_queue_there() -> None:
    """One decided at the peer's bar, as its own instrument's bar of that close arrives.

    Under the next open it waits for the bar after that one (V44-F27). It was
    working before the step there, which places another: that one joins, and it
    does not.
    """

    class AtBothBars(Poster):
        def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            if event.timestamp != T0 + 60:
                return ()
            return (_limit(OLD if event.bar.asset_id == ACME else LIMIT, event.timestamp),)

    def peer_bar(t: int) -> Bar:
        return replace(bar(t, "50", "50", "50", "50"), asset_id=PEER.asset_id)

    settings = config()
    pipeline = replace(
        settings.pipeline,
        fill_timing=FillTiming.NEXT_OPEN,
        instruments=registry_of(ACME_RECORD, PEER),
    )
    first = (bar(0, "100", "100", "100", "100"), peer_bar(0), peer_bar(60))
    own = bar(60, "100", "100", "99.99", "100")
    result = BacktestEngine.run(
        replace(settings, pipeline=pipeline),
        dataset((*first, own)),
        strategies(AtBothBars()),
        context_factory,
        queue=QUEUE,
    )
    assert len(result.state.oms.active_orders) == 2
    assert _positions(result) == {OLD: None}


# --- V44-F31: the first event after a halt -----------------------------------------


def _peer(t: float) -> Quote:
    return Quote(PEER.asset_id, T0 + t, D("50"), D("50.1"), D(10), D(10), "SIM", "USD")


class AfterTheHalt(Poster):
    """Rests a buy in ACME at the peer's event at 11 seconds: after the halt, before ACME's own."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id == PEER.asset_id and event.timestamp == T0 + 11:
            return (_limit(LIMIT, event.timestamp, D(10)),)
        return ()

    def on_tick(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return ()


def _reopened(records: tuple[Quote | Tick, ...], *, halted: bool, queued: bool = True) -> Any:
    settings = config()
    registry = registry_of(ACME_RECORD, PEER)
    if halted:
        halt = TradingHalt(T0 + 5, T0 + 10, asset_id=ACME, auction=True)
        registry = declare_trading_controls(registry, TradingControls(halts=(halt,)))
    settings = replace(settings, pipeline=replace(settings.pipeline, instruments=registry))
    return BacktestEngine.run(
        settings,
        dataset(records),
        strategies(AfterTheHalt()),
        context_factory,
        queue=QUEUE if queued else None,
    )


@pytest.mark.parametrize("halted", [False, True], ids=["no halt", "after a halt"])
def test_an_order_placed_after_a_halt_waits_in_its_queue(halted: bool) -> None:
    opening = (quote(0, "99.99", "300", "100.01", "300"), _peer(0), _peer(11))
    touched = (*opening, tick(12, "99.99", "25", SELLER))
    assert fills(_reopened(touched, halted=halted, queued=False)) == [
        (12.0, D("10.000000"), LIMIT, "MAKER")
    ]
    waiting = _reopened(touched, halted=halted)
    assert fills(waiting) == []
    assert _positions(waiting) == {LIMIT: None}

    # The level displayed there from then on is what it queues behind.
    shown = (*touched, quote(13, "99.99", "30", "100.01", "300"), tick(14, "99.99", "36", SELLER))
    filled = _reopened(shown, halted=halted)
    assert fills(filled) == [(14.0, D("6.000000"), LIMIT, "MAKER")]
    assert _positions(filled) == {LIMIT: D(0)}


def test_an_order_filled_at_the_reopening_leaves_its_queue() -> None:
    opening = (quote(0, "99.99", "300", "100.01", "300"), _peer(0), _peer(11))
    through = _reopened((*opening, tick(12, "99.98", "25", SELLER)), halted=True)
    assert fills(through) == [(12.0, D("10.000000"), LIMIT, "MAKER")]
    assert through.queue.positions == {}
