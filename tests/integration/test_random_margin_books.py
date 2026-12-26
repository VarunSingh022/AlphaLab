"""Random books dealing forwards on margin keep what their agreements promise (ADR-0085).

Forty steps of one strategy's random orders in three forwards, a spot pair and a
share, long and short, at the market and at limits, under one or two dealers whose
terms are drawn too. After every step, whatever was dealt, called, returned or
closed out:

* each currency's cash is what it started with and what every fill moved, no more;
* what is reserved is what the dealers hold;
* no dealer keeps what it should have returned;
* no call is left unpaid beside cash that could pay it;
* a deal leaves its margin short only when there was no cash to post;
* the book written and read back is the same book.

The one thing that may stop a run is an order filling on cash that was called, or
settled, after it was accepted.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import Side
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxTerms
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio import (
    FxCloseOut,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
    fx_margin_positions,
)
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.events import CollateralMoved
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio.fx_margin import FxMarginPosition, collateral_transfer
from alphalab.portfolio.snapshot import capture, from_primitives, restore
from alphalab.risk import FxMarginCall
from alphalab.runtime._pipeline.cash import _payable
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import context_factory, quote, running_strategy_state
from tests.integration.test_fx_booking import FORWARD, SPOT, WED, utc
from tests.integration.test_fx_margin_in_a_run import OCTOBER, POUND, SHARE, config

D = Decimal
CENT = D("0.01")
DAY = 86_400.0
BOOK = (FORWARD, OCTOBER, POUND, SPOT, SHARE)
CURRENCIES = ("USD", "EUR", "GBP")

#: An amount in each currency.
type Amounts = defaultdict[str, Decimal]


def agreements(draw: random.Random) -> tuple[FxMarginAgreement, ...]:
    """One dealer or two, on terms drawn."""

    euro = FxMarginRate("EUR", "USD", D(draw.choice(["0.02", "0.05", "0.10"])), D("0.02"))
    pound = FxMarginRate("GBP", "USD", D(draw.choice(["0.03", "0.06"])), D("0.03"))

    def one(dealer: str, *rates: FxMarginRate) -> FxMarginAgreement:
        return FxMarginAgreement(
            dealer=dealer,
            currency=draw.choice(["USD", "USD", "EUR"]),
            rates=rates,
            netting=draw.choice(list(FxNetting)),
            threshold=D(draw.choice(["0", "10000"])),
            dealer_threshold=draw.choice([None, D("0"), D("20000")]),
            minimum_transfer=D(draw.choice(["0", "5000"])),
            rounding=D(draw.choice(["0.01", "1", "1000"])),
            close_out=draw.choice(list(FxCloseOut)),
        )

    if draw.random() < 0.5:
        return (one("A", euro), one("B", pound))
    return (one("A", *draw.sample([euro, pound], 2)),)


class Restless(BaseStrategy):
    """Two times in three, an order in what is quoted."""

    def __init__(self, draw: random.Random) -> None:
        self._draw = draw

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        draw, asset = self._draw, event.quote.asset_id
        if draw.random() < 0.35:
            return ()
        sizes = [50, 200, 600] if asset == SHARE.asset_id else [20_000, 100_000, 300_000, 1_000_000]
        terms = MARKET
        if draw.random() < 0.25:
            limit = event.quote.bid * D(draw.choice(["0.99", "1", "1.01"]))
            terms = OrderTerms.limit(limit.quantize(D("0.0001")), TimeInForce.GTC)
        size = D(draw.choice(sizes) * draw.choice([1, -1]))
        return (Intent("S", asset, size, terms=terms, timestamp=event.quote.timestamp),)


def supplied(euro: Decimal, pound: Decimal, at: float) -> FxRates:
    worth = {"USD": D("1"), "EUR": euro, "GBP": pound}
    return FxRates.of(
        FxRate(base, term, worth[base] / worth[term], at, "test")
        for base in CURRENCIES
        for term in CURRENCIES
        if base != term
    )


def book_in(owned: Amounts, records: Mapping[str, InstrumentRecord], fills: Iterable[Any]) -> None:
    """Add to ``owned`` what ``fills`` move in each currency, each leg to its cent."""

    for fill in fills:
        sign = 1 if fill.side is Side.BUY else -1
        terms = records[fill.asset_id].terms
        if isinstance(terms, FxTerms):
            owned[terms.base] += sign * fill.quantity.quantize(CENT)
        owned["USD"] -= sign * (fill.quantity * fill.price).quantize(CENT)


def added_to(position: FxMarginPosition, before: FxMarginPosition) -> bool:
    """Whether a step's deals took some exposure further from nothing and brought none nearer."""

    was = {(e.base, e.quote, e.value_date): abs(e.notional) for e in before.exposures}
    grown = [
        abs(e.notional) - was.get((e.base, e.quote, e.value_date), D(0)) for e in position.exposures
    ]
    return bool(grown) and min(grown) >= 0 < max(grown) and position.initial > before.initial


def free(state: ExecutionPipelineState, currency: str, at: float) -> Decimal:
    return _payable(state.portfolio, state.config.instruments, currency, at, at)


def posted(book: PortfolioState) -> dict[str, Decimal]:
    held: Amounts = defaultdict(Decimal)
    for agreement in book.account.agreements:
        held[agreement.currency] += book.cash.posted.get(agreement.dealer, D(0))
    return {currency: amount for currency, amount in held.items() if amount}


def play(seed: int) -> Counter[str]:
    """The book of ``seed``, held to every promise after each step, and what happened in it."""

    draw, seen = random.Random(seed), Counter[str]()
    cash = draw.choice(["20000", "60000", "300000"])
    stated = agreements(draw)
    base = config(
        cash,
        *BOOK,
        agreements=stated,
        also_settles=frozenset({"EUR", "GBP"}),
        fill_timing=draw.choice([FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT]),
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("0"))),
    )
    strategy = running_strategy_state("S", Restless(draw))
    state = ExecutionPipeline.initialize(base.pipeline, strategy, 1.0)
    records = {record.asset_id: record for record in BOOK}
    euro, pound, share, at = D("1.1000"), D("1.3000"), D("100.00"), WED
    owned: Amounts = defaultdict(Decimal, USD=D(cash), EUR=D(draw.choice(["0", "200000"])))
    if owned["EUR"]:
        state = ExecutionPipeline.fund(state, owned["EUR"], "EUR", at, supplied(euro, pound, at))
    for _ in range(40):
        at += draw.choice([60.0, 3600.0, DAY, 4 * DAY])
        euro = (euro * D(1 + draw.uniform(-0.04, 0.04))).quantize(D("0.0001"))
        pound = (pound * D(1 + draw.uniform(-0.04, 0.04))).quantize(D("0.0001"))
        share = (share * D(1 + draw.uniform(-0.03, 0.03))).quantize(CENT)
        rates = supplied(euro, pound, at)
        record = draw.choice([r for r in BOOK if r is not OCTOBER or at < utc(1, 10)])
        price = share if record is SHARE else pound if record is POUND else euro
        before = {p.agreement.dealer: p for p in fx_margin_positions(state.portfolio, rates, at)}
        waiting = {state.oms.orders.find(order).asset_id for order in state.oms.active_orders}
        shown, known = quote(record.asset_id, at, price), len(tuple(state.portfolio.events))
        try:
            step = ExecutionPipeline.process_quote(state, shown, context_factory, rates=rates)
        except InsufficientFundsError:
            assert record.asset_id in waiting  # accepted before its cash was called or settled
            return seen
        state, book = step.state, step.state.portfolio

        book_in(owned, records, step.fills)
        assert {c: book.cash.balance(c) for c in CURRENCIES} == {c: owned[c] for c in CURRENCIES}
        assert {c: v for c, v in book.cash.reserved.items() if v} == posted(book)

        events = tuple(book.events)[known:]
        returned = any(isinstance(e, CollateralMoved) and e.amount < 0 for e in events)
        for position in fx_margin_positions(book, rates, at):
            agreement = position.agreement
            assert position.due >= 0, "a dealer kept what it should have returned"
            left = free(state, agreement.currency, at)
            assert position.due == 0 or left < CENT, "a call was left unpaid beside free cash"
            short = collateral_transfer(agreement, position.initial - position.posted)
            if step.fills and added_to(position, before[agreement.dealer]) and not returned:
                assert short <= 0 or left < CENT, "a deal's margin was not posted"
                seen["margined"] += 1
        seen["returned"] += returned
        assert restore(from_primitives(deserialize(serialize(capture(book))))) == book
    for event in state.risk.events:
        if isinstance(event, FxMarginCall):
            seen["calls"] += 1
            seen["unpaid"] += event.paid < event.called
            seen["closed out"] += bool(event.orders)
    return seen


@pytest.mark.parametrize("seed", range(60))
def test_a_random_book_keeps_what_its_agreements_promise(seed: int) -> None:
    play(seed)


def test_the_random_books_reach_what_they_are_drawn_to_reach() -> None:
    seen = sum((play(seed) for seed in range(20)), Counter[str]())
    assert min(seen[what] for what in ("margined", "returned", "calls", "unpaid")) > 20
    assert seen["closed out"] > 3
