"""An order in an opening or closing auction pays for its size, where a run says so (ADR-0120).

An auction is no spread to cross, and an order in it was priced as a resting one: at the
auction's price whatever its size. A fund buying a tenth of a day's volume at the close paid what
one share did, and an index change, which is worth what its trades move, came out free of it
(V45-F54). Found by experiment S45-05.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.execution import AuctionImpact, ExecutionCostModel, ExecutionSimulator
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
    ImpactModel,
    LinearImpact,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
    SquareRootImpact,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, bars, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
ONE = equity("ONE")
#: What a bar shows: a million shares. A tenth of it moves a trade by a tenth of the coefficient.
VOLUME = D(1_000_000)
OPENS, CLOSES = [100, 102, 104, 106, 108], [101, 103, 105, 107, 109]
LINEAR = AuctionImpact(NoImpact(), LinearImpact(D("0.10")))


class _Asks(KeepsState):
    KEEPS = ("seen",)

    def __init__(self, plan: Mapping[int, Sequence[tuple[str, OrderTerms]]]) -> None:
        self.plan, self.seen = plan, 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        return tuple(
            Intent(SID, ONE.asset_id, D(size), terms=terms, timestamp=event.bar.timestamp)
            for size, terms in self.plan.get(self.seen, ())
        )


def _run(plan: Mapping[int, Sequence[tuple[str, OrderTerms]]], impact: ImpactModel) -> RunState:
    costs = ExecutionCostModel(
        NoSpread(), NoSlippage(), impact, PerShareCommission(D("0.01")), NoFee(), NoTax()
    )

    def charged(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(cost_model=costs)
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    data = [replace(bar, volume=VOLUME) for bar in bars(ONE.asset_id, CLOSES, opens=OPENS)]
    return through_every_driver(
        family([ONE], data, lambda: _Asks(plan), configure=charged, subscriptions=("bars",))
    )


def _prices(run: RunState) -> list[Decimal]:
    return [fill.price for fill in run.pipeline.fills]


@pytest.mark.parametrize(
    ("terms", "at"), [(OrderTerms.at_open(), 102), (OrderTerms.at_close(), 103)], ids=["o", "c"]
)
def test_a_tenth_of_the_day_moves_the_auction_against_whoever_asks(
    terms: OrderTerms, at: int
) -> None:
    small, large = _run({1: [("1000", terms)]}, LINEAR), _run({1: [("9000", terms)]}, LINEAR)
    # A thousandth of the volume, and nine: 0.10 x 0.001 and 0.10 x 0.009 of the price.
    assert _prices(small) == [at * D("1.0001")] and _prices(large) == [at * D("1.0009")]
    sold = _run({1: [("-9000", terms)]}, LINEAR)
    assert _prices(sold) == [at * D("0.9991")]
    # It is an auction's order still: it rested, and pays what any resting order does besides.
    (report,) = large.pipeline.execution.history
    assert (report.liquidity_flag, report.commission) == ("MAKER", D(90))


def test_a_run_that_says_nothing_of_auctions_charges_what_it_did() -> None:
    for impact in (NoImpact(), LinearImpact(D("0.10")), SquareRootImpact(D("0.10"))):
        run = _run({1: [("9000", OrderTerms.at_close())]}, impact)
        assert _prices(run) == [103], type(impact).__name__


def test_each_half_prices_its_own_orders_and_no_others() -> None:
    both = AuctionImpact(LinearImpact(D("0.10")), LinearImpact(D("0.50")))
    plan = {1: [("5000", OrderTerms.at_close())], 3: [("-5000", MARKET)]}
    assert _prices(_run(plan, both)) == [103 * D("1.0025"), 106 * D("0.9995")]
    # A limit that rests is the market's own liquidity, and moves nothing.
    resting = {1: [("5000", OrderTerms.limit(D("102.00")))]}
    assert _prices(_run(resting, both)) == [102]


@pytest.mark.parametrize(("limit", "prices"), [("103.10", [D("103.0927")]), ("103.05", [])])
def test_a_limit_is_held_to_the_price_the_order_itself_makes(
    limit: str, prices: list[Decimal]
) -> None:
    """The auction would be at 103.00 without it, and within either limit."""

    plan = {1: [("9000", OrderTerms.at_close(D(limit)))], 3: [("1", MARKET)]}
    assert _prices(_run(plan, LINEAR)) == [*prices, 106]


def test_what_an_auction_costs_is_not_itself_a_pair() -> None:
    for pair in ((LINEAR, NoImpact()), (NoImpact(), LINEAR)):
        with pytest.raises(ExecutionValidationError, match="that say nothing of auctions"):
            AuctionImpact(*pair)
