"""An algorithm whose slices are as long as its bars trades in every one of them (V45-F51).

A child expired as its slice ended, before the event at that instant could trade; and a bar closes
at the end of what it covers. So four slices over four daily bars, the first thing anyone would ask
for, released four children and filled none, and the parent expired whole. Found by the test of what
an algorithm's child does when it cannot be paid for.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.execution.algorithms import (
    TWAP,
    VWAP,
    IntervalVolume,
    MissingVolumePolicy,
    Urgency,
    VolumeProfile,
)
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import DAY, SID, T0, bars, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
SHARE = equity("SHARE")
CLOSES = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0]


class _Buys(KeepsState):
    KEEPS = ("asked",)

    def __init__(self, terms: OrderTerms) -> None:
        self.terms, self.asked = terms, False

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.asked:
            return ()
        self.asked = True
        stamp = event.bar.timestamp
        return (Intent(SID, SHARE.asset_id, D(900), terms=self.terms, timestamp=stamp),)


def _run(algorithm: Any, terms: OrderTerms, timing: FillTiming, **more: Any) -> RunState:
    plan = ExecutionPlan(
        by_asset=((SHARE.asset_id, AlgorithmAssignment(algorithm, 4 * DAY, D(1))),)
    )
    data = bars(SHARE.asset_id, CLOSES, volume=more.pop("volume", 1_000_000))
    return through_every_driver(
        family([SHARE], data, lambda: _Buys(terms), timing=timing, execution=plan, **more)
    )


def _fills(run: RunState) -> list[tuple[int, str]]:
    return [(int(fill.quantity), str(fill.price)) for fill in run.pipeline.fills]


@pytest.mark.parametrize(
    ("timing", "prices"),
    [
        (FillTiming.NEXT_EVENT, ["101.00", "102.00", "103.00", "104.00"]),
        # A child takes the market at its first event's price: a bar's is its close.
        (FillTiming.NEXT_OPEN, ["101.00", "102.00", "103.00", "104.00"]),
    ],
)
def test_four_slices_over_four_bars_are_four_fills(timing: FillTiming, prices: list[str]) -> None:
    run = _run(TWAP(4, Urgency.neutral()), OrderTerms.market(), timing)
    assert _fills(run) == [(225, price) for price in prices]


def test_a_volume_profile_of_a_slice_a_bar() -> None:
    volumes = tuple(
        IntervalVolume(T0 + n * DAY, T0 + (n + 1) * DAY, D(size))
        for n, size in enumerate((4, 3, 2, 1))
    )
    work = VWAP(VolumeProfile(volumes, "a test"), MissingVolumePolicy.REFUSE, Urgency.neutral())
    run = _run(work, OrderTerms.market(), FillTiming.NEXT_EVENT)
    assert [quantity for quantity, _ in _fills(run)] == [360, 270, 180, 90]


def test_a_limit_child_has_its_bar_and_goes_with_its_slice() -> None:
    """At 102 the first two bars are within the limit. The rest are beyond it, and expire."""

    terms = OrderTerms.limit(D("101.5"), TimeInForce.GTC)
    run = _run(TWAP(4, Urgency.neutral()), terms, FillTiming.NEXT_EVENT)
    assert _fills(run)[0] == (225, "100.00")
    assert sum(quantity for quantity, _ in _fills(run)) < 900
    (parent,) = run.pipeline.oms.orders.orders()
    assert parent.is_closed


def test_what_a_thin_bar_leaves_is_caught_up_with() -> None:
    """Two hundred a bar at the most, of the 225 each slice wants."""

    run = _run(
        TWAP(4, Urgency.neutral()), OrderTerms.market(), FillTiming.NEXT_EVENT, volume=2000,
        configure=_a_tenth,
    )  # fmt: skip
    assert [quantity for quantity, _ in _fills(run)] == [200, 200, 200, 200]


def _a_tenth(config: RunConfig) -> RunConfig:
    return replace(config, fill_policy=LiquidityCappedFill(D("0.1")))
