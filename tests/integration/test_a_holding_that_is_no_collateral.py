"""A holding may be declared no collateral for what the account owes (V45-F69, ADR-0128).

An account's margin is answered by its equity, and its equity counts what it holds at the market.
Gas in a cavern, or shares with a custodian the lender has no claim on, answer for nothing, and
there was no saying so: a haircut was less than one. So a store's gas, sold forward, let its owner
owe millions on the contracts that hedged it, which nobody had lent. Found by experiment S45-22.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    declare_trading_controls,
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
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SIZE = D(10**6)
NOTHING = MarginTerms(MarginBasis.VALUE_RATE, D(0), D(0), haircut=D(1), priority=9)
GAS = InstrumentRecord("CAVERN", AssetType.EQUITY, "XTTF", "USD")
WINTER = InstrumentRecord(
    "WINTER", AssetType.FUTURE, "XTTF", "USD",
    economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(500), D(400)),
)  # fmt: skip


class _Hedged(KeepsState):
    """Buys a thousand of the gas, and sells ten contracts of a hundred against it."""

    KEEPS = ("done", "refused")

    def __init__(self, *orders: tuple[InstrumentRecord, int]) -> None:
        self.orders = orders
        self.done = False
        self.refused: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done or event.quote.asset_id != WINTER.asset_id:
            return ()
        self.done = True
        now = event.quote.timestamp
        return [Intent(SID, each.asset_id, D(many), timestamp=now) for each, many in self.orders]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            self.refused.append(event.reason)
        return ()


HEDGED = ((GAS, 1000), (WINTER, -10))


def _inputs(
    terms: MarginTerms | None, *orders: tuple[InstrumentRecord, int], shut: bool = False
) -> Inputs:
    """``shut`` is a cavern nothing comes out of from the third instant on."""

    gas = replace(GAS, margin=terms)

    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        registry = declare_margin_model(pipeline.instruments, PerPositionMargin())
        if shut:
            halt = TradingHalt(250.0, None, asset_id=gas.asset_id)
            registry = declare_trading_controls(registry, TradingControls(halts=(halt,)))
        return replace(
            config, pipeline=replace(pipeline, starting_cash=D(40_000), instruments=registry)
        )

    quotes = [
        Quote(each.asset_id, 100.0 * n + place, D(price), D(price), SIZE, SIZE, "XTTF", "USD")
        for n, price in enumerate((30, 30, 35, 50, 60, 60, 60), 1)
        for place, each in enumerate((gas, WINTER))
    ]
    return family(
        [gas, WINTER], quotes, lambda: _Hedged(*(orders or HEDGED)),
        configure=configured, subscriptions=("quotes", "orders"), timing=FillTiming.SAME_EVENT,
    )  # fmt: skip


def _calls(run: RunState) -> list[MarginCall]:
    return [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]


def _held(run: RunState, record: InstrumentRecord) -> Decimal:
    position = run.pipeline.portfolio.positions.get(record.asset_id)
    return D(0) if position is None else position.quantity


def test_what_is_held_is_collateral_unless_it_is_said_not_to_be() -> None:
    """The hedge has lost 30,000 of the 10,000 dollars there were, and the gas has gained it."""

    free = through_every_driver(_inputs(None))
    assert _calls(free) == [] and _held(free, WINTER) == -10
    assert free.pipeline.portfolio.cash.balance("USD") == -20_000


def test_gas_that_answers_for_nothing_leaves_its_hedge_to_be_closed() -> None:
    """Twenty dollars up, the cash is gone; and what is in the cavern cannot be sold for more."""

    run = through_every_driver(_inputs(NOTHING, shut=True))
    called = _calls(run)
    assert called[0].equity == 5_000 - 15_000 and called[0].maintenance_requirement == 4_000
    assert _held(run, WINTER) == 0 and _held(run, GAS) == 1000
    assert run.pipeline.portfolio.cash.balance("USD") < 0, "what the hedge lost is owed"


def test_it_is_sold_where_it_can_be_for_what_it_brings() -> None:
    """Put first, it is sold before the hedge is touched, each unit worth its whole price."""

    first = replace(NOTHING, priority=-1)
    run = through_every_driver(_inputs(first))
    forced = [fill for fill in run.pipeline.fills if fill.filled_at > 200.0]
    assert forced[0].asset_id == GAS.asset_id
    # 10,000 less the 20,000 lost at 50, and 5,000 required: 15,000 dollars of gas at 50.
    assert forced[0].quantity == 300 and _calls(run)[0].deficit == 15_000


def test_it_is_not_sold_short() -> None:
    run = _inputs(NOTHING, (GAS, -1)).uninterrupted().run
    assert run.strategy_failures == () and len(run.pipeline.fills) == 0
    held: _Hedged = run.pipeline.strategy.strategies[SID].instance  # type: ignore[assignment]
    (why,) = held.refused
    assert "declared no collateral" in why


def test_it_is_written_as_it_is_declared() -> None:
    def kept(terms: MarginTerms | None) -> dict[str, Any]:
        registry = register_instruments(InstrumentRegistry(), [replace(GAS, margin=terms)])
        written: dict[str, Any] = json.loads(serialize(capture(registry)))
        again = restore(from_primitives(written))
        (record,) = again.instruments.values()
        assert record.margin == terms
        return written

    plain = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.25"), haircut=D("0.9"))
    assert kept(NOTHING)["schema_version"] == INSTRUMENT_SNAPSHOT_SCHEMA
    assert kept(plain)["schema_version"] < kept(NOTHING)["schema_version"]


@pytest.mark.parametrize(
    ("basis", "initial", "maintenance", "haircut"),
    [
        (MarginBasis.PER_CONTRACT, "0", "0", "1"),  # an amount a contract is asked, and none
        (MarginBasis.VALUE_RATE, "0", "0", "0.99"),  # some of it answers, and it asks nothing
        (MarginBasis.VALUE_RATE, "0.1", "0", "1"),
        (MarginBasis.VALUE_RATE, "0", "0", "1.01"),
    ],
)
def test_what_says_neither_is_refused(
    basis: MarginBasis, initial: str, maintenance: str, haircut: str
) -> None:
    with pytest.raises(InstrumentInputError):
        MarginTerms(basis, D(initial), D(maintenance), haircut=D(haircut))
