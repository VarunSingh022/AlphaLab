"""A variance swap held from its strike to its settlement (V45-F34, ADR-0114).

It is a forward on what is realized. Twelve closes of an index are written out; each day the swap
is marked at what has been counted of them and what a flat smile says of the rest, and on the last
it is delivered at the variance they had. So what is made is the size, times that less the strike,
and every day before it the book holds what the two parts come to.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledDelivery
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import ForwardContractTerms
from alphalab.options import (
    FairVariance,
    VarianceConvention,
    realized_variance,
    variance_swap_value,
)
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import ForwardDelivery
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, through_every_driver
from tests.integration.harness import START_CASH, quote

D = Decimal
DAY = 86400.0
T0 = 1_750_000_000.0
CLOSES = [100.0, 101.2, 99.8, 100.4, 97.1, 98.9, 98.2, 99.9, 101.5, 101.1, 102.6, 100.7]
CONVENTION = VarianceConvention(252, len(CLOSES) - 1)
STRIKE, IMPLIED = 0.040, 0.044
ENDS = T0 + 11 * DAY

#: What is realized is a reference the forward settles against, and never trades.
REALIZED = InstrumentRecord("IDX-RV-11D", AssetType.INDEX, "XSYN", "USD")
SWAP = InstrumentRecord(
    "IDX-VAR-11D", AssetType.FORWARD, "XOTC", "USD", last_trade_at=ENDS,
    economics=InstrumentEconomics(
        D(10_000), SettlementModel.CASH_EQUITY, allows_negative_prices=True
    ),
    terms=ForwardContractTerms(
        underlying=REALIZED.asset_id, delivers_at=ENDS, delivery_price=D(repr(STRIKE)),
        settlement=SettlementStyle.CASH,
    ),
)  # fmt: skip


def _mark(day: int) -> float:
    """What it is worth at ``day``'s close, 252 days to a year and nothing discounted."""

    left = CONVENTION.expected - day
    rest = FairVariance(IMPLIED * left / 252, left / 252, (-1.0, 1.0)) if left else None
    return variance_swap_value(
        strike=STRIKE, observed=CLOSES[: day + 1], remaining=rest, convention=CONVENTION,
        discount=1.0,
    )  # fmt: skip


class _Holds(BaseStrategy):
    def __init__(self, units: int) -> None:
        self._units, self._done = units, False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self._done:
            return ()
        self._done = True
        return (Intent(SID, SWAP.asset_id, D(self._units), timestamp=event.quote.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._done

    def restore_state(self, payload: Any, version: int) -> None:
        self._done = payload


@pytest.mark.parametrize("units", [50, -50])
def test_it_is_worth_its_two_parts_each_day_and_what_was_realized_at_the_end(units: int) -> None:
    marks = [D(f"{_mark(day):.8f}") for day in range(12)]
    quotes = [
        quote(SWAP.asset_id, T0 + day * DAY - 1, mark, spread=D(0))
        for day, mark in enumerate(marks)
    ]
    realized = D(f"{realized_variance(CLOSES, CONVENTION):.8f}")
    delivery = ScheduledDelivery(ForwardDelivery(SWAP.asset_id, realized), ENDS)
    # One more record, so that the delivery before it is reached.
    after = quote(REALIZED.asset_id, ENDS + 60, D(1), spread=D(0))
    inputs = book(
        [SWAP, REALIZED], [*quotes, after], lambda: {SID: _Holds(units)},
        capital={SID: START_CASH}, subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(deliveries=[delivery]),
    )  # fmt: skip
    run = through_every_driver(inputs)
    (fill,) = run.pipeline.fills
    size = 10_000 * units
    paid = size * fill.price + fill.commission
    assert fill.price == marks[0]
    held = run.pipeline.portfolio_snapshots
    by_day = {round((s.timestamp - T0 + 1) / DAY): s.total_equity for s in held}
    for day in range(1, 12):
        assert float(by_day[day]) == pytest.approx(
            float(START_CASH - paid + size * marks[day]), abs=0.011
        )
    cash = run.pipeline.portfolio.cash.balance("USD")
    made = size * (realized - D(repr(STRIKE)))
    assert cash == pytest.approx(START_CASH - paid + made, abs=D("0.02"))
    total = math.fsum(math.log(b / a) ** 2 for a, b in pairwise(CLOSES))
    assert float(realized) == pytest.approx(total * 252 / 11, abs=1e-8)
