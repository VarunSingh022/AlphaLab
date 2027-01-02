"""A venue takes no order larger than so much, and a larger trade goes in several (V45-F75).

Shanghai takes a million shares in one order, and Mumbai a few dozen lots of an index option. It
could be stated only as the account's own limit on an order, which refused whatever was over it.
A strategy could not ask for the same in parts either: what it asks for at one instant on one set
of terms is one order. An algorithm could not help, since its parent was refused too. Found by
experiment S45-28.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions import ConventionInputError, LotSpecification
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import lot_from_primitives
from alphalab.core.enums import AssetType
from alphalab.execution.algorithms import TWAP, Slicing, Urgency
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    register_instruments,
)
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    capture,
    from_primitives,
    restore,
)
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import book, through_every_driver
from tests.integration.harness import START_CASH
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
LOTS = LotSpecification(D(65), D(65), maximum_quantity=D(1755))
OPTION = InstrumentRecord(
    "INDEX-C", AssetType.EQUITY, "XNSE", "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, lot=LOTS),
)  # fmt: skip

OTHER = replace(OPTION, symbol="INDEX-P")


class _Asks(KeepsState):
    """Asks for each thing at the quote it is for, and keeps what it is told."""

    KEEPS = ("seen", "told")

    def __init__(self, name: str, plan: Mapping[int, tuple[Intent, ...]]) -> None:
        self.name, self.plan, self.seen = name, plan, 0
        self.told: list[tuple[str, str]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != OPTION.asset_id:
            return ()
        self.seen += 1
        now = event.quote.timestamp
        return [
            replace(each, strategy_id=self.name, timestamp=now)
            for each in self.plan.get(self.seen, ())
        ]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status in ("rejected", "cancelled"):
            self.told.append((event.status, event.reason))
        return ()


def _for(units: int, terms: OrderTerms | None = None, **more: Any) -> Intent:
    return Intent("", OPTION.asset_id, D(units), terms=terms or OrderTerms(), **more)


def _inputs(
    plans: Mapping[str, Mapping[int, tuple[Intent, ...]]], *, prices: Iterable[float] = (100,) * 8,
    record: InstrumentRecord = OPTION, beside: InstrumentRecord | None = None,
    cash: int | None = None, **more: Any,
) -> Inputs:  # fmt: skip
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        costs = ExecutionCostModel(
            NoSpread(), NoSlippage(), NoImpact(), FixedCommission(D(20)), NoFee(), NoTax()
        )
        changed = replace(pipeline, simulator=replace(pipeline.simulator, cost_model=costs))
        if cash is not None:
            assert pipeline.instruments is not None
            registry = declare_margin_model(pipeline.instruments, PerPositionMargin())
            changed = replace(changed, starting_cash=D(cash), instruments=registry)
        return replace(config, pipeline=changed)

    traded = [record] if beside is None else [beside, record]
    data = [
        Quote(each.asset_id, 100.0 * n, D(str(price)), D(str(price)), D(10**6), D(10**6),
              "XNSE", "USD")
        for n, price in enumerate(prices, 1) for each in traded
    ]  # fmt: skip
    return book(
        traded, data, lambda: {name: _Asks(name, plan) for name, plan in plans.items()},
        capital=dict.fromkeys(plans, START_CASH), configure=configured,
        subscriptions=("quotes", "orders"), **{"timing": FillTiming.SAME_EVENT, **more},
    )  # fmt: skip


def _fills(run: RunState) -> list[tuple[float, Decimal]]:
    return [(fill.filled_at, fill.quantity) for fill in run.pipeline.fills]


def _told(run: RunState, name: str = "S") -> list[tuple[str, str]]:
    held: _Asks = run.pipeline.strategy.strategies[name].instance  # type: ignore[assignment]
    return held.told


def test_what_is_over_it_goes_in_several_orders_each_with_its_own_charge() -> None:
    """Ninety lots at a venue that takes twenty-seven: three of those, and nine."""

    run = through_every_driver(_inputs({"S": {1: (_for(5850),)}}))
    assert _fills(run) == [(100.0, D(1755))] * 3 + [(100.0, D(585))]
    assert sum(fill.commission for fill in run.pipeline.fills) == 80
    within = through_every_driver(_inputs({"S": {1: (_for(1755),)}}))
    assert _fills(within) == [(100.0, D(1755))]


def test_each_strategys_share_of_the_parts_is_its_share_of_the_whole() -> None:
    """One buys 4,550 and another sells 1,170: what is left is 3,380, and goes in two."""

    run = through_every_driver(_inputs({"A": {1: (_for(4550),)}, "B": {1: (_for(-1170),)}}))
    assert _fills(run) == [(100.0, D(1755)), (100.0, D(1625))]
    shares = AllocationEngine.shares_of(run.pipeline.allocation, OPTION.asset_id)
    assert dict(shares) == {"A": 4550, "B": -1170}


def test_a_target_is_reached_in_parts_and_not_asked_for_again() -> None:
    wants = _for(5850, kind=IntentKind.TARGET_QUANTITY)
    run = through_every_driver(_inputs({"S": {1: (wants,), 2: (wants,), 3: (wants,)}}))
    assert sum(quantity for _, quantity in _fills(run)) == 5850 and len(_fills(run)) == 4
    waits = _for(5850, OrderTerms.limit(D(90)), kind=IntentKind.TARGET_QUANTITY)
    resting = _inputs({"S": {1: (waits,), 2: (waits,)}}, prices=(100, 100, 90, 90))
    assert [quantity for _, quantity in _fills(through_every_driver(resting))] == [
        1755, 1755, 1755, 585
    ]  # fmt: skip


def test_its_parts_are_withdrawn_together() -> None:
    """A cancel names the instrument, as it ever did."""

    waits = _for(5850, OrderTerms.limit(D(90)))
    gone = Intent("", OPTION.asset_id, D(0), kind=IntentKind.CANCEL)
    run = _inputs({"S": {1: (waits,), 2: (gone,)}}, prices=(100, 100, 90)).uninterrupted().run
    assert not run.pipeline.fills.to_tuple()
    assert [status for status, _ in _told(run)] == ["cancelled"] * 4


@pytest.mark.parametrize(
    "terms",
    [OrderTerms(time_in_force=TimeInForce.FOK), replace(OrderTerms.limit(D(90)), one_of="a set")],
)
def test_one_that_is_whole_or_nothing_is_not_divided(terms: OrderTerms) -> None:
    run = _inputs({"S": {1: (_for(5850, terms),)}}).uninterrupted().run
    assert not run.pipeline.fills.to_tuple()
    ((status, reason),) = _told(run)
    assert status == "rejected" and "over the 1755 its venue takes in one" in reason


def test_a_quantity_mistyped_is_refused_and_not_a_million_orders() -> None:
    """Nobody means a thousand of the largest order a venue takes (V45-F92)."""

    most = 1_000 * 1755
    run = _inputs({"S": {1: (_for(most + 65),)}}, cash=10**12).uninterrupted().run
    assert not run.pipeline.oms.orders.orders()
    ((status, reason),) = _told(run)
    assert status == "rejected" and "1,000 orders at most" in reason


def test_what_is_no_whole_number_of_lots_is_refused_whole() -> None:
    run = _inputs({"S": {1: (_for(5851),)}}).uninterrupted().run
    assert not run.pipeline.fills.to_tuple() and "65 lots" in _told(run)[0][1]


def test_a_forced_sale_is_no_larger_either() -> None:
    margined = replace(OPTION, margin=MarginTerms(
        MarginBasis.VALUE_RATE, D("0.5"), D("0.4"), purchase_on_margin=True
    ))  # fmt: skip
    plan = {1: (_for(5850),)}
    run = through_every_driver(
        _inputs({"S": plan}, prices=(100, 100, 60, 60, 60, 60, 60), record=margined, cash=300_000)
    )
    forced = _fills(run)[4:]
    assert len(forced) > 1 and all(quantity <= 1755 for _, quantity in forced)


PLAN = ExecutionPlan(by_name=(
    ("one slice", AlgorithmAssignment(Slicing(None, 1), 700.0, D(65))),
    ("two slices", AlgorithmAssignment(TWAP(2, Urgency(D(0))), 400.0, D(65))),
))  # fmt: skip


@pytest.mark.parametrize("how", ["two slices", "one slice"])
def test_an_algorithms_children_are_cut_to_it(how: str) -> None:
    terms = OrderTerms(algorithm=how)
    run = through_every_driver(_inputs(
        {"S": {1: (_for(5850, terms),)}}, prices=(100,) * 12, execution=PLAN,
        timing=FillTiming.NEXT_EVENT,
    ))  # fmt: skip
    fills = [quantity for _, quantity in _fills(run)]
    assert max(fills) == 1755 and sum(fills) <= 5850 and len(fills) >= 2


def test_a_packages_leg_is_held_to_its_lots() -> None:
    def asks(units: int) -> dict[int, tuple[Intent, ...]]:
        legs = (Leg(OPTION.asset_id, D(units)), Leg(OTHER.asset_id, D(-units)))
        return {1: (Intent("", "P", D(1), kind=IntentKind.PACKAGE, legs=legs),)}

    for units, said in ((1755, None), (5850, "1755"), (1000, "65 lots")):
        run = _inputs({"S": asks(units)}, beside=OTHER).uninterrupted().run
        assert len(run.pipeline.fills) == (2 if said is None else 0), units
        assert (
            [reason for _, reason in _told(run)] == [] if said is None else said in str(_told(run))
        )


def test_a_working_order_is_not_amended_past_it() -> None:
    """An amendment leaves one order where there was one."""

    waits = _for(650, OrderTerms.limit(D(90)))
    for units, said in ((1755, ""), (1820, "takes in one")):
        more = _for(units, OrderTerms.limit(D(91)), kind=IntentKind.AMEND)
        run = _inputs({"S": {1: (waits,), 2: (more,)}}, prices=(100, 100, 100)).uninterrupted().run
        (order,) = run.working_orders
        assert order.quantity == (650 if said else 1755)
        assert said in str(_told(run))


def test_it_is_written_only_where_it_is_stated() -> None:
    def kept(record: InstrumentRecord) -> dict[str, Any]:
        registry = register_instruments(InstrumentRegistry(), [record])
        written: dict[str, Any] = json.loads(serialize(capture(registry)))
        assert restore(from_primitives(written)).instruments[record.asset_id] == record
        return written

    plain = replace(OPTION, economics=InstrumentEconomics(
        D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(65), D(65))
    ))  # fmt: skip
    assert (
        kept(OPTION)["schema_version"] == INSTRUMENT_SNAPSHOT_SCHEMA > kept(plain)["schema_version"]
    )
    assert "maximum_quantity" not in serialize(kept(plain))


def test_a_trade_is_divided_into_what_can_be_ordered() -> None:
    def divided(lots: LotSpecification, units: int) -> list[int]:
        return [int(each) for each in lots.in_orders(D(units))]

    assert divided(LOTS, 1755) == [1755] and divided(LOTS, -1820) == [-1755, -65]
    tight = LotSpecification(D(100), D(500), maximum_quantity=D(1000))
    # Two hundred are fewer than it takes, so the order before gives up three hundred.
    assert divided(tight, 2200) == [1000, 700, 500] and sum(divided(tight, 99_900)) == 99_900
    for wrong in (D(0), D(64), D(100), D(-65), D("NaN")):
        with pytest.raises(ConventionInputError):
            LotSpecification(D(65), D(65), maximum_quantity=wrong)
    with pytest.raises(ConventionInputError):
        lot_from_primitives({"lot_size": "65", "minimum_quantity": "65", "maximum_quantity": None})
