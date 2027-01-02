"""A commodity is an instrument of its own kind: owned, kept, and delivered (V45-F70, ADR-0128).

A future could deliver gas, and the gas was then a share: no type said what a store holds, though
the data layer had named it since v3.1. So a limit on a class, and a report by class, counted a
cavern's gas among the equities. Found by experiment S45-22.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledDistribution, ScheduledSettlement
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    capture,
    from_primitives,
    restore,
)
from alphalab.instrument.terms import Deliverable, FutureTerms
from alphalab.market.quote import Quote
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import serialize
from alphalab.portfolio.corporate_actions import CashFlowKind, ContractSettlement
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver

D = Decimal
SIZE = D(10**6)
GAS = InstrumentRecord("TTF", AssetType.COMMODITY, "XTTF", "USD")
#: June's hours, a megawatt through each.
JUNE = InstrumentRecord(
    "TTFM5", AssetType.FUTURE, "XTTF", "USD",
    economics=InstrumentEconomics(D(720), SettlementModel.FUTURES_VARIATION),
    last_trade_at=350.0,
    terms=FutureTerms(SettlementStyle.PHYSICAL, Deliverable(GAS.asset_id, D(720))),
)  # fmt: skip


class _Taker(KeepsState):
    """Buys two contracts at its first quote, and sells what they delivered at its fifth."""

    KEEPS = ("seen",)

    def __init__(self) -> None:
        self.seen = 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != GAS.asset_id:
            return ()
        self.seen += 1
        now = event.quote.timestamp
        if self.seen == 1:
            return (Intent(SID, JUNE.asset_id, D(2), timestamp=now),)
        held = context.holdings.quantity(GAS.asset_id)
        if self.seen == 5:
            return (Intent(SID, GAS.asset_id, -held, timestamp=now),)
        return ()


def test_gas_is_delivered_kept_at_a_rent_and_sold() -> None:
    """Bought at 30, it is 1,440 units of gas; kept two nights at two cents each, and sold at 34."""

    quotes = [
        Quote(each.asset_id, 100.0 * n + place, D(price), D(price), SIZE, SIZE, "XTTF", "USD")
        for n, price in enumerate((30, 31, 32, 33, 34, 34), 1)
        for place, each in enumerate((JUNE, GAS))
        if each is GAS or n <= 3
    ]
    schedule = RunSchedule.of(
        settlements=[ScheduledSettlement(ContractSettlement(JUNE.asset_id, D(32)), 350.0)],
        distributions=[
            ScheduledDistribution(GAS.asset_id, D("-0.02"), "USD", night, CashFlowKind.FEE, "rent")
            for night in (360.0, 460.0)
        ],
    )
    run = through_every_driver(family(
        [GAS, JUNE], quotes, _Taker, subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=schedule,
    ))  # fmt: skip
    started = run.config.pipeline.starting_cash
    assert run.pipeline.portfolio.cash.balance("USD") - started == 1440 * 4 - D("57.60")
    left = run.pipeline.portfolio.positions.get(GAS.asset_id)
    assert left is None or not left.quantity
    assert run.skipped.to_tuple() == ()


def test_it_is_paid_in_full_and_written_as_what_it_is() -> None:
    assert economics_for(AssetType.COMMODITY, None).is_cash_equity
    registry = register_instruments(InstrumentRegistry(), [GAS])
    written = json.loads(serialize(capture(registry)))
    assert written["schema_version"] == INSTRUMENT_SNAPSHOT_SCHEMA
    (record,) = restore(from_primitives(written)).instruments.values()
    assert record == GAS and record.asset_type is AssetType.COMMODITY
