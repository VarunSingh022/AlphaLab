"""A shared liquidity cap is what the run may take, with however many orders (V45-F10).

``LiquidityCappedFill`` said its rate was the share of what an event showed that *this
participant* may take, and each order took it whole: a remainder still working and the next
day's order took a fifth of a bar under a cap of a tenth. It stays each order's, so that a run
saved under it goes on as it began, and ``SharedLiquidityCap`` is the participant's. A run under
that one remembers what it took of what each instrument last showed, across a pause, a restore
and a split.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.algorithmic import AlgorithmAssignment, ExecutionPlan
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType, Side
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.fill import FillStatus
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import (
    FillDecision,
    FillPolicy,
    FillTiming,
    ImmediateFill,
    LiquidityCappedFill,
    LiquidityContext,
    RestRemainder,
    SharedLiquidityCap,
    StrictLiquidityCappedFill,
)
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.state import TakenOfEvent
from alphalab.execution.venue_models import VenueExecution
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import Split
from alphalab.runtime import execution_assumptions
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionRouting
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import DAY, SID, T0, family, through_every_driver
from tests.integration.harness import backtest_config
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SHARE = InstrumentRecord("SHARE", AssetType.EQUITY, "XNAS", "USD")
OTHER = InstrumentRecord("OTHER", AssetType.EQUITY, "XNAS", "USD")
A, B = SHARE.asset_id, OTHER.asset_id

CAP = SharedLiquidityCap(D("0.1"), sizes_required=True)

type Plan = Mapping[int, Sequence[tuple[str, int, OrderTerms]]]
MARKET = OrderTerms()


class _Orders(BaseStrategy):
    """Orders at the ``n``-th thing it hears, of any kind."""

    def __init__(self, plan: Plan) -> None:
        self._plan, self._seen = plan, 0

    def _next(self, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            Intent(SID, asset, D(quantity), timestamp=event.timestamp, terms=terms)
            for asset, quantity, terms in self._plan.get(self._seen, ())
        )

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(event)

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(event)

    def on_tick(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(event)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _bar(asset: str, at: float, volume: int = 1000, price: str = "10") -> Bar:
    p = D(price)
    return Bar(asset, at, p, p, p, p, D(volume), None, None, TimeFrame.D1)


def _inputs(
    data: Iterable[Any],
    plan: Plan,
    *,
    policy: FillPolicy | None = None,
    timing: FillTiming = FillTiming.NEXT_EVENT,
    remainder: RestRemainder | None = None,
    configure: Callable[[RunConfig], RunConfig] = lambda config: config,
    **drivers: Any,
) -> Inputs:
    def capped(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, remainder=remainder)
        cap = CAP if policy is None else policy
        return configure(replace(config, pipeline=pipeline, fill_policy=cap))

    return family(
        [SHARE, OTHER], data, lambda: _Orders(plan), configure=capped, timing=timing,
        subscriptions=("bars", "quotes", "ticks"), **drivers,
    )  # fmt: skip


def _filled(run: RunState, asset: str = A) -> list[tuple[int, int]]:
    """Each fill of ``asset``: the day it was filled on, and its size."""

    return [
        (round((fill.filled_at - T0) / DAY), int(fill.quantity))
        for fill in run.pipeline.fills
        if fill.asset_id == asset
    ]


# --------------------------------------------------------------------------- #
# One share, whatever the orders
# --------------------------------------------------------------------------- #


def test_a_remainder_and_a_new_order_share_a_bars_tenth() -> None:
    """250 on the first day and 150 on the second, a hundred a bar: 400 over four bars.

    The remainder came first, so it is filled first; the new order has what it leaves.
    """

    plan: Plan = {1: [(A, 250, MARKET)], 2: [(A, 150, MARKET)]}
    data = [_bar(A, T0 + n * DAY) for n in range(8)]
    run = through_every_driver(_inputs(data, plan, remainder=RestRemainder(events=8)))
    assert _filled(run) == [(1, 100), (2, 100), (3, 50), (3, 50), (4, 100)]


@pytest.mark.parametrize(
    ("rest", "filled"),
    [
        (None, [(1, 100)]),
        (RestRemainder(events=1), [(1, 100), (2, 50), (2, 50)]),
        (RestRemainder(events=2), [(1, 100), (2, 50), (2, 50), (3, 100)]),
        (RestRemainder(seconds=1.5 * DAY), [(1, 100), (2, 50), (2, 50)]),
    ],
)
def test_an_order_that_finds_the_share_used_works_on_only_where_a_remainder_rests(
    rest: RestRemainder | None, filled: list[tuple[int, int]]
) -> None:
    """150 and 150 on one day: the second has nothing of the first bar, and is all remainder.

    The second is a stop the price is already past, so that the two are not netted.
    """

    plan: Plan = {1: [(A, 150, MARKET), (A, 150, OrderTerms.stop(D("9")))]}
    data = [_bar(A, T0 + n * DAY) for n in range(8)]
    inputs = _inputs(data, plan, remainder=rest)
    run = through_every_driver(inputs)
    assert _filled(run) == filled
    assert not run.pipeline.oms.active_orders
    assert not run.pipeline.allocation.reservations


def test_resting_orders_reached_by_one_bar_share_it() -> None:
    """Two bids at 9.90 and 9.80 of a hundred each, and a bar that trades through both."""

    data = [_bar(A, T0), _bar(A, T0 + DAY), _bar(A, T0 + 2 * DAY, price="9.50")]
    bids = [(A, 100, OrderTerms.limit(D(p))) for p in ("9.90", "9.80")]
    run = through_every_driver(_inputs(data, {1: bids}))
    assert _filled(run) == [(2, 100)]
    assert [str(fill.price) for fill in run.pipeline.fills] == ["9.50"]


def test_purchases_and_sales_share_a_bars_volume_and_have_a_quotes_two_sides() -> None:
    """A bar's volume is one. A quote's bid and its offer are two."""

    sides: Plan = {
        1: [(A, 80, OrderTerms.limit(D("11"))), (A, -80, OrderTerms.limit(D("9")))],
    }
    bars = [_bar(A, T0 + n * DAY) for n in range(3)]
    run = through_every_driver(_inputs(bars, sides))
    assert _filled(run) == [(1, 80), (1, 20), (2, 60)]

    quotes = [
        Quote(A, T0 + n * DAY, D("9.99"), D("10.01"), D(1000), D(1000), "XNAS", "USD")
        for n in range(3)
    ]
    run = through_every_driver(_inputs(quotes, sides))
    assert _filled(run) == [(1, 80), (1, 80)]


def test_a_print_at_the_same_instant_is_another_print() -> None:
    """Two prints of a hundred in one instant: ten of each, whoever takes them."""

    data = [
        Tick(A, T0 + at * DAY, D("10"), D(100), str(n), "XNAS", "USD")
        for n, at in enumerate((0, 1, 1, 2))
    ]
    plan: Plan = {1: [(A, 30, OrderTerms.limit(D("10")))]}
    run = through_every_driver(_inputs(data, plan))
    assert _filled(run) == [(1, 10), (1, 10), (2, 10)]


def test_a_single_order_an_event_fills_what_it_did() -> None:
    """With one order to a bar nothing is shared, and nothing is any different."""

    plan: Plan = {1: [(A, 250, MARKET)]}
    data = [_bar(A, T0 + n * DAY) for n in range(8)]
    run = through_every_driver(_inputs(data, plan, remainder=RestRemainder(events=8)))
    assert _filled(run) == [(1, 100), (2, 100), (3, 50)]


@pytest.mark.parametrize(
    "policy", [LiquidityCappedFill(D("0.1")), StrictLiquidityCappedFill(D("0.1"))]
)
def test_the_released_caps_are_each_orders_as_they_were(policy: FillPolicy) -> None:
    plan: Plan = {1: [(A, 250, MARKET)], 2: [(A, 150, MARKET)]}
    data = [_bar(A, T0 + n * DAY) for n in range(8)]
    rest = RestRemainder(events=8)
    run = through_every_driver(_inputs(data, plan, remainder=rest, policy=policy))
    assert _filled(run) == [(1, 100), (2, 100), (2, 100), (3, 50), (3, 50)]
    assert run.pipeline.execution.taken is None


def test_a_callers_own_policy_shares_when_it_says_so() -> None:
    class Mine:
        """Half of what is shown, less what the run took; said nowhere else."""

        shares_an_event = True

        def decide(self, context: LiquidityContext) -> FillDecision:
            assert context.available_quantity is not None
            left = context.available_quantity / 2 - context.taken
            return FillDecision(FillStatus.PARTIAL_FILL if left else FillStatus.NO_FILL, left)

    class Unaware(Mine):
        shares_an_event = False

    bids: Plan = {1: [(A, 900, OrderTerms.limit(D(p))) for p in ("9.90", "9.80")]}
    data = [_bar(A, T0), _bar(A, T0 + DAY), _bar(A, T0 + 2 * DAY, price="9.50")]
    assert _filled(through_every_driver(_inputs(data, bids, policy=Mine()))) == [(2, 500)]
    whole = through_every_driver(_inputs(data, bids, policy=Unaware()))
    assert _filled(whole) == [(2, 500), (2, 500)]
    assert whole.pipeline.execution.taken is None


def test_a_cap_says_what_an_event_with_no_size_does() -> None:
    context = LiquidityContext(A, Side.BUY, D(10), D(5), None, T0)
    filled = SharedLiquidityCap(D("0.1"), sizes_required=False).decide(context)
    assert (filled.status, filled.quantity) == (FillStatus.FULL_FILL, D(10))
    with pytest.raises(ExecutionValidationError, match="shows no size"):
        CAP.decide(context)
    with pytest.raises(ExecutionValidationError, match="sizes_required is True or False"):
        SharedLiquidityCap(D("0.1"), None)  # type: ignore[arg-type]
    with pytest.raises(ExecutionValidationError):
        SharedLiquidityCap(D("1.1"), sizes_required=True)


def test_two_venues_are_shown_one_size() -> None:
    """A hundred at each of two venues, of one bar of a thousand at a tenth: a hundred."""

    def routed(config: RunConfig) -> RunConfig:
        free = VenueExecution(ExecutionSimulator())
        pipeline = replace(config.pipeline, venues={"ALPHA": free, "BETA": free})
        return replace(config, pipeline=pipeline)

    plan: Plan = {1: [(A, 100, OrderTerms(venue=name)) for name in ("ALPHA", "BETA")]}
    data = [_bar(A, T0 + n * DAY) for n in range(3)]
    run = through_every_driver(_inputs(data, plan, configure=routed))
    assert _filled(run) == [(1, 100)]


def test_what_a_run_assumed_of_its_cap_is_said() -> None:
    def said(policy: FillPolicy) -> str:
        return execution_assumptions(backtest_config(SID).pipeline, policy).liquidity_cap

    assert "each order's" in said(LiquidityCappedFill(D("0.1")))
    assert "each order's" in said(StrictLiquidityCappedFill(D("0.1")))
    assert said(ImmediateFill()) == "no cap: every order fills in full"
    assert said(CAP).startswith("the fill policy's own: SharedLiquidityCap(")


def test_two_plans_children_share_a_bar() -> None:
    plan = ExecutionPlan(AlgorithmAssignment(TWAP(4, Urgency.neutral()), 5 * DAY, D(1)))

    def algorithmic(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, routing=ExecutionRouting.ALGORITHMIC)
        return replace(config, pipeline=pipeline)

    orders: Plan = {1: [(A, 400, MARKET), (A, 400, OrderTerms.limit(D("11")))]}
    data = [_bar(A, T0 + n * DAY) for n in range(9)]
    run = through_every_driver(
        _inputs(data, orders, timing=FillTiming.SAME_EVENT, configure=algorithmic, execution=plan)
    )
    by_day: dict[int, int] = {}
    for day, size in _filled(run):
        by_day[day] = by_day.get(day, 0) + size
    assert by_day
    assert max(by_day.values()) <= 100


# --------------------------------------------------------------------------- #
# Remembered across a pause, and across another instrument's events
# --------------------------------------------------------------------------- #


def _same_event_twice() -> Inputs:
    """80 of A at its own bar, and 80 more of the same bar at B's, in the same instant."""

    data = [each for n in range(4) for each in (_bar(A, T0 + n * DAY), _bar(B, T0 + n * DAY))]
    plan: Plan = {3: [(A, 80, MARKET)], 4: [(A, 80, MARKET)]}
    return _inputs(data, plan, timing=FillTiming.SAME_EVENT)


def test_a_bar_met_again_at_another_instruments_event_is_the_same_bar() -> None:
    run = through_every_driver(_same_event_twice())
    assert _filled(run) == [(1, 80), (1, 20)]


@pytest.mark.parametrize("after", range(1, 8))
def test_a_run_saved_between_the_two_takes_what_was_left(after: int) -> None:
    """Paused after any record: the payload is the earlier version, for its reports say it."""

    inputs = _same_event_twice()
    text = serialize(capture_replay(inputs.paused(after)))
    payload = json.loads(text)["run"]["pipeline"]
    assert payload["schema_version"] < 11
    assert "taken" not in payload["execution"]
    resumed = inputs.resumed(from_primitives(deserialize(text)))
    whole = digest_run(inputs.uninterrupted()).result_id
    assert digest_run(resumed).result_id == whole


def _stamped_late() -> Inputs:
    """A fill stamped a day after the bar it met: its report reads as the next bar's."""

    def late(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(latency_model=ConstantLatency(DAY))
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    data = [each for n in range(5) for each in (_bar(A, T0 + n * DAY), _bar(B, T0 + n * DAY))]
    plan: Plan = {1: [(A, 80, MARKET)], 4: [(A, 80, MARKET)]}
    return _inputs(data, plan, timing=FillTiming.SAME_EVENT, configure=late)


def test_what_reports_would_misstate_is_stated_at_a_version_of_its_own() -> None:
    inputs = _stamped_late()
    whole = through_every_driver(inputs)
    assert [int(fill.quantity) for fill in whole.pipeline.fills] == [80, 80]
    text = serialize(capture_replay(inputs.paused(3)))  # A has shown a bar nothing was taken of
    pipeline = json.loads(text)["run"]["pipeline"]
    assert pipeline["schema_version"] == pipeline_snapshot.PIPELINE_SNAPSHOT_SCHEMA == 11
    assert pipeline["execution"]["taken"] == {}
    resumed = inputs.resumed(from_primitives(deserialize(text)))
    assert digest_run(resumed).result_id == digest_run(inputs.uninterrupted()).result_id

    older = json.loads(text)
    older["run"]["pipeline"]["schema_version"] = 8
    with pytest.raises(StateDecodeError, match="11"):
        from_primitives(older)
    negative = json.loads(text)
    negative["run"]["pipeline"]["execution"]["taken"] = {A: {"bought": "-1", "sold": "0"}}
    with pytest.raises(StateDecodeError, match="less than nothing"):
        from_primitives(negative)


def test_a_split_restates_what_was_taken_of_the_bar_before_it() -> None:
    inputs = _same_event_twice()
    paused = inputs.paused(3).run.pipeline
    assert paused.execution.taken is not None
    assert paused.execution.taken[A] == TakenOfEvent(D(80), D(0))
    split = ExecutionPipeline.apply_split(paused, Split(A, D(2)), T0 + DAY)
    assert split.execution.taken is not None
    assert split.execution.taken[A] == TakenOfEvent(D(160), D(0))
    other = ExecutionPipeline.apply_split(paused, Split(B, D(2)), T0 + DAY)
    assert other.execution.taken == paused.execution.taken


def test_a_run_whose_policy_shares_nothing_keeps_no_such_record() -> None:
    data = [_bar(A, T0 + n * DAY) for n in range(4)]
    inputs = family([SHARE], data, lambda: _Orders({1: [(A, 10, MARKET)]}))
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    assert run.pipeline.execution.taken is None
