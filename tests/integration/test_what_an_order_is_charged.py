"""An order is charged as its market and its broker say, however it fills (V45-F06, V45-F07).

Through every driver: a minimum taken once of an order that fills in parts, a tax whose rate
changes during the run, duties rounded each in its own way, and what a run paid by name, worked
out again from its record. The rates are inputs of these tests; which market states each, and
where, is in ``docs/work/v4.5.0/MARKET_CONVENTIONS.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.algorithmic import AlgorithmAssignment, ExecutionPlan
from alphalab.common.evolve import evolve
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.rounding import Ties
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import AssetType, Side
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeRounding,
    ChargeSchedule,
)
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import FREE, ExecutionCostModel, NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming, LiquidityCappedFill, RestRemainder
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.runtime import FillCharges, charges_paid
from alphalab.runtime.exceptions import HistoryNotRetainedError, RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import DAY, SID, T0, family, through_every_driver
from tests.regression.v4_2_1_workloads import FrozenReplay
from tests.regression.v4_4_0_workloads import FROZEN_REPLAYS

D = Decimal
SELLS, BUYS = frozenset({Side.SELL}), frozenset({Side.BUY})


class _Orders(BaseStrategy):
    """Orders so much of an asset at the ``n``-th complete instant."""

    def __init__(self, plan: Mapping[int, Sequence[tuple[str, int]]]) -> None:
        self._plan, self._seen = plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            Intent(SID, asset, D(quantity), timestamp=event.timestamp)
            for asset, quantity in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _bars(asset_id: str, prices: Sequence[str], volume: int = 100_000) -> list[Bar]:
    return [
        Bar(asset_id, T0 + n * DAY, D(p), D(p), D(p), D(p), D(volume), None, None, TimeFrame.D1)
        for n, p in enumerate(prices)
    ]


def _run(
    record: InstrumentRecord,
    prices: Sequence[str],
    plan: Mapping[int, Sequence[int]],
    costs: ExecutionCostModel,
    *,
    volume: int = 100_000,
    configure: Callable[[RunConfig], RunConfig] = lambda config: config,
    **drivers: Any,
) -> RunState:
    def configured(config: RunConfig) -> RunConfig:
        held = config.pipeline
        account = replace(held.account, base_currency=record.currency)
        pipeline = replace(
            held,
            account=account,
            currency=record.currency,
            simulator=ExecutionSimulator(cost_model=costs),
        )
        return configure(replace(config, pipeline=pipeline))

    orders = {at: [(record.asset_id, each) for each in sizes] for at, sizes in plan.items()}
    bars = _bars(record.asset_id, prices, volume)
    inputs = family([record], bars, lambda: _Orders(orders), configure=configured, **drivers)
    return through_every_driver(inputs)


def _model(*charges: Charge) -> ExecutionCostModel:
    return ChargeSchedule(charges).costs(
        spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact()
    )


def _named(paid: Sequence[FillCharges]) -> list[dict[str, Decimal]]:
    return [dict(fill.named) for fill in paid]


MINIMUM = Charge(
    "brokerage", ChargeBasis.VALUE, (ChargeRate(D("0.0008")),), BOTH_SIDES,
    role=ChargeRole.COMMISSION, minimum=D(100),
)  # fmt: skip
SHARE = InstrumentRecord("SHARE", AssetType.EQUITY, "XNAS", "USD")


def _in_parts(config: RunConfig) -> RunConfig:
    """A tenth of each bar's volume at the most, and what is left works on the next."""

    pipeline = replace(config.pipeline, remainder=RestRemainder(events=8))
    return replace(config, pipeline=pipeline, fill_policy=LiquidityCappedFill(D("0.1")))


def _with_capital(amount: int) -> Callable[[RunConfig], RunConfig]:
    cash = D(amount)

    def configure(config: RunConfig) -> RunConfig:
        budget = replace(config.pipeline.budget, strategy_budgets={SID: cash}, global_capital=cash)
        return replace(config, pipeline=replace(config.pipeline, starting_cash=cash, budget=budget))

    return configure


def test_an_order_that_fills_in_parts_pays_its_minimum_once() -> None:
    """3,000 shares at 30 over three bars of 10,000: 100, where each fill had paid 100."""

    run = _run(
        SHARE, ["30"] * 8, {1: [3000], 5: [-500]}, _model(MINIMUM),
        volume=10_000, configure=_in_parts,
    )  # fmt: skip
    fills = run.pipeline.fills
    assert [fill.quantity for fill in fills] == [1000, 1000, 1000, 500]
    assert [fill.commission for fill in fills] == [D(100), 0, 0, D(100)]


def test_two_orders_in_one_asset_each_pay_their_own() -> None:
    run = _run(SHARE, ["30"] * 5, {1: [10], 2: [10]}, _model(MINIMUM))
    assert [fill.commission for fill in run.pipeline.fills] == [D(100), D(100)]


def test_a_plans_children_are_one_order_to_the_broker() -> None:
    """A thousand shares worked in four by a TWAP: one ticket."""

    plan = ExecutionPlan(AlgorithmAssignment(TWAP(4, Urgency.neutral()), 5 * DAY, D(1)))

    def algorithmic(config: RunConfig) -> RunConfig:
        pipeline = replace(
            config.pipeline,
            routing=ExecutionRouting.ALGORITHMIC,
            fill_timing=FillTiming.SAME_EVENT,
        )
        return replace(config, pipeline=pipeline)

    run = _run(
        SHARE, ["30"] * 10, {1: [1000]}, _model(MINIMUM), configure=algorithmic, execution=plan
    )
    fills = run.pipeline.fills
    assert len(fills) == 4
    assert sum(fill.commission for fill in fills) == D(100)


# --------------------------------------------------------------------------- #
# A change of rate, and each market's own rounding
# --------------------------------------------------------------------------- #


def test_a_tax_that_changes_during_the_run_has_the_rate_of_each_day() -> None:
    """One NIFTY future of 75, sold on each side of a change from 0.0125% to 0.02%."""

    economics = InstrumentEconomics(D(75), SettlementModel.FUTURES_VARIATION)
    nifty = InstrumentRecord(
        "NIFTY", AssetType.FUTURE, "XNSE", "INR", economics=economics, last_trade_at=T0 + 1e8
    )
    tax = Charge(
        "STT", ChargeBasis.VALUE,
        (ChargeRate(D("0.000125")), ChargeRate(D("0.0002"), T0 + 3 * DAY)),
        SELLS, role=ChargeRole.TAX,
        rounding=ChargeRounding(D(1), RoundingDirection.NEAREST, Ties.UP),
    )  # fmt: skip
    plan = {1: [1], 2: [-1], 3: [1], 4: [-1]}
    funded = _with_capital(5_000_000)
    run = _run(nifty, ["25066.70"] * 7, plan, _model(tax), configure=funded)
    fills = run.pipeline.fills
    assert [fill.commission for fill in fills] == [0, D(235), 0, D(376)]
    assert [fill.filled_at for fill in fills][1::2] == [T0 + 2 * DAY, T0 + 4 * DAY]
    assert run.pipeline.portfolio.cash.balance("INR") == D(5_000_000) - 235 - 376


def test_a_hong_kong_trade_pays_each_of_its_charges_as_each_is_rounded() -> None:
    """5,000 at 24.69, worth 123,450.00: 124 of duty, 6.97 of fee, 3.33 and 0.19 of levies."""

    cent = ChargeRounding(D("0.01"), RoundingDirection.NEAREST, Ties.UP)
    charges = (
        Charge(
            "stamp duty", ChargeBasis.VALUE, (ChargeRate(D("0.001")),), BOTH_SIDES,
            role=ChargeRole.TAX, rounding=ChargeRounding(D(1), RoundingDirection.UP),
        ),
        Charge(
            "trading fee", ChargeBasis.VALUE, (ChargeRate(D("0.0000565")),), BOTH_SIDES,
            rounding=cent,
        ),
        Charge(
            "SFC levy", ChargeBasis.VALUE, (ChargeRate(D("0.000027")),), BOTH_SIDES, rounding=cent
        ),
        Charge(
            "AFRC levy", ChargeBasis.VALUE, (ChargeRate(D("0.0000015")),), BOTH_SIDES,
            rounding=cent,
        ),
    )  # fmt: skip
    share = InstrumentRecord("0001", AssetType.EQUITY, "XHKG", "HKD")
    run = _run(share, ["24.69"] * 6, {1: [5000], 3: [-5000]}, _model(*charges))
    paid = charges_paid(run.pipeline)
    each = {
        "stamp duty": D(124), "trading fee": D("6.97"), "SFC levy": D("3.33"),
        "AFRC levy": D("0.19"),
    }  # fmt: skip
    assert _named(paid) == [each, each]
    assert [(fill.commission, fill.fees, fill.tax) for fill in paid] == [
        (D(0), D("10.49"), D(124))
    ] * 2
    assert [fill.commission for fill in run.pipeline.fills] == [D("134.49")] * 2


def test_an_order_in_parts_is_rounded_once() -> None:
    """The same 5,000 shares in five fills: 124 of duty, where each fill's own is 25."""

    duty = Charge(
        "stamp duty", ChargeBasis.VALUE, (ChargeRate(D("0.001")),), BUYS,
        role=ChargeRole.TAX, rounding=ChargeRounding(D(1), RoundingDirection.UP),
    )  # fmt: skip
    run = _run(SHARE, ["24.69"] * 8, {1: [5000]}, _model(duty), volume=10_000, configure=_in_parts)
    charged = [fill.commission for fill in run.pipeline.fills]
    assert (len(charged), sum(charged)) == (5, D(124))


# --------------------------------------------------------------------------- #
# What a run paid, worked out again
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("frozen", FROZEN_REPLAYS, ids=lambda each: each.fixture)
def test_every_released_workloads_charges_are_what_its_book_was_charged(
    frozen: FrozenReplay,
) -> None:
    """Routed, resting, walked, planned, in two currencies: each fill's items come to its charge."""

    run = frozen.inputs().uninterrupted().run
    history = run.pipeline.execution.history
    paid = charges_paid(run.pipeline)
    assert [(fill.execution_id, fill.total) for fill in paid] == [
        (report.execution_id, report.commission) for report in history
    ]
    assert all(not fill.named for fill in paid)


def test_what_cannot_be_worked_out_again_is_refused() -> None:
    run = _run(SHARE, ["30"] * 5, {1: [10], 2: [10]}, _model(MINIMUM))
    pipeline = run.pipeline
    other = ExecutionSimulator(
        cost_model=replace(FREE, commission_model=PercentageCommission(D(1)))
    )
    changed = evolve(pipeline, config=replace(pipeline.config, simulator=other))
    with pytest.raises(
        RuntimeValidationError, match=r"was charged 100\.00 USD.* charges it 300\.00"
    ):
        charges_paid(changed)

    outside = replace(pipeline.config, routing=ExecutionRouting.EXTERNAL)
    with pytest.raises(RuntimeValidationError, match="execute at a venue"):
        charges_paid(evolve(pipeline, config=outside))


def test_a_run_that_let_go_of_its_fills_says_so() -> None:
    def bounded(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, retention=RetentionPolicy(audit_events=2))
        return replace(config, pipeline=pipeline, compile_analytics=False)

    orders = {n: [(SHARE.asset_id, 1)] for n in range(1, 9)}
    inputs = family(
        [SHARE], _bars(SHARE.asset_id, ["30"] * 10), lambda: _Orders(orders), configure=bounded
    )
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    assert run.pipeline.execution.history.dropped
    with pytest.raises(HistoryNotRetainedError, match="has let go of"):
        charges_paid(run.pipeline)
