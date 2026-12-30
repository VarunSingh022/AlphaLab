"""An order is as fine as its instrument trades (V45-F23).

Every quantity was cut to a millionth before the instrument's lot was asked. A venue that
trades a hundred-millionth of a coin was asked for 0.000123 where 0.00012345 was wanted, and
for nothing where 0.0000005 was.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.sizing import (
    QUANTITY_QUANTUM,
    EqualWeightSizing,
    FixedDollarSizing,
    FixedQuantitySizing,
    SizingModel,
    TargetWeightSizing,
    UncutSizingModel,
    VolatilityTargetSizing,
    quantity_quantum,
    sized,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import DAY, SID, T0, family, through_every_driver

D = Decimal
SATOSHI = LotSpecification(D("0.00000001"), D("0.00000001"))


def _coin(lot: LotSpecification | None) -> InstrumentRecord:
    economics = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, lot=lot)
    return InstrumentRecord("BTC", AssetType.CRYPTO, "XCRY", "USD", economics=economics)


class _Asks(BaseStrategy):
    """States one intent at each bar, in turn."""

    def __init__(self, asks: list[tuple[IntentKind, str]], asset_id: str) -> None:
        self._asks, self._asset, self._seen = asks, asset_id, 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        if self._seen > len(self._asks):
            return ()
        kind, target = self._asks[self._seen - 1]
        return (Intent(SID, self._asset, D(target), timestamp=event.timestamp, kind=kind),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _run(
    asks: list[tuple[IntentKind, str]],
    lot: LotSpecification | None,
    sizing: SizingModel | None = None,
) -> RunState:
    record = _coin(lot)
    price = D(60_000)
    data = [
        Bar(record.asset_id, T0 + n * DAY, price, price, price, price, D(10), None, None,
            TimeFrame.D1)
        for n in range(len(asks) + 2)
    ]  # fmt: skip

    def configure(config: RunConfig) -> RunConfig:
        constraints = replace(
            config.pipeline.allocation_constraints, enforce_integer_quantities=False
        )
        pipeline = replace(config.pipeline, allocation_constraints=constraints)
        if sizing is not None:
            pipeline = replace(pipeline, sizing_model=sizing)
        return replace(config, pipeline=pipeline)

    inputs = family([record], data, lambda: _Asks(asks, record.asset_id), configure=configure)
    return through_every_driver(inputs)


DELTA, QUANTITY, WEIGHT = IntentKind.DELTA, IntentKind.TARGET_QUANTITY, IntentKind.TARGET_WEIGHT


@pytest.mark.parametrize("kind", [DELTA, QUANTITY])
@pytest.mark.parametrize("asked", ["0.00012345", "0.0000005", "0.00000001", "1.23456789"])
def test_an_order_for_so_much_of_a_coin_is_for_that(kind: IntentKind, asked: str) -> None:
    run = _run([(kind, asked)], SATOSHI)
    assert [fill.quantity for fill in run.pipeline.fills] == [D(asked)]


def test_a_weight_is_reached_as_finely_as_the_lot_allows() -> None:
    """A millionth of a million is a dollar: 0.00001666 of a coin at 60,000, rounded down."""

    run = _run([(WEIGHT, "0.000001")], SATOSHI)
    assert [fill.quantity for fill in run.pipeline.fills] == [D("0.00001666")]


@pytest.mark.parametrize(
    ("lot", "asked", "filled"),
    [
        (None, "0.0123456", "0.012346"),
        (LotSpecification(D("0.0001"), D("0.0001")), "0.0123", "0.012300"),
        (LotSpecification(D("0.000001"), D("0.000001")), "0.0123456", "0.012346"),
    ],
)
def test_an_instrument_with_no_finer_lot_is_sized_as_it_was(
    lot: LotSpecification | None, asked: str, filled: str
) -> None:
    run = _run([(DELTA, asked)], lot)
    assert [str(fill.quantity) for fill in run.pipeline.fills] == [filled]


BUDGET = CapitalBudget(D(1000), D(1000), strategy_budgets={"S": D(1000)})
MODELS: list[UncutSizingModel] = [
    FixedQuantitySizing(),
    FixedDollarSizing(),
    TargetWeightSizing(),
    EqualWeightSizing(3),
    VolatilityTargetSizing(D("0.1"), {"A": D("0.7")}),
]


@pytest.mark.parametrize("model", MODELS, ids=lambda model: type(model).__name__)
def test_every_model_says_what_it_sizes_before_it_is_cut(model: UncutSizingModel) -> None:
    intent = Intent("S", "A", D("0.0123456789"), timestamp=1.0)
    exact = model.uncut(intent, BUDGET, D(7))
    assert model.calculate(intent, BUDGET, D(7)) == exact.quantize(QUANTITY_QUANTUM)
    assert sized(model, intent, BUDGET, D(7), None) == exact.quantize(QUANTITY_QUANTUM)
    assert sized(model, intent, BUDGET, D(7), SATOSHI) == exact.quantize(D("1E-8"))


def test_a_model_of_ones_own_sizes_to_what_it_always_did() -> None:
    class Mine:
        def calculate(self, intent: Intent, budget: CapitalBudget, price: Decimal) -> Decimal:
            return D("0.5")

    intent = Intent("S", "A", D(1), timestamp=1.0)
    assert sized(Mine(), intent, BUDGET, D(7), SATOSHI) == D("0.5")


@pytest.mark.parametrize(
    ("size", "quantum"),
    [("1", "0.000001"), ("0.000001", "0.000001"), ("0.00000001", "1E-8"), ("0.00000025", "1E-8")],
)
def test_a_quantum_is_as_fine_as_the_lot_is_written(size: str, quantum: str) -> None:
    assert quantity_quantum(LotSpecification(D(size), D(size))) == D(quantum)
    assert quantity_quantum(None) == QUANTITY_QUANTUM
