"""Non-FX forwards, booked and delivered by their declared terms (v4.3, ADR-0066 section 6).

Every scenario runs through :meth:`BacktestEngine.run`: a strategy trades the
forward at its value, the run's schedule carries the delivery, and the cash,
the holdings and the valuation are checked against the arithmetic the terms
produce. Fills are immediate and free, so every figure is the contract's own.

* **Struck at the market, it trades at nothing**, and is marked at its value,
  below zero too.
* **Cash settlement** pays the underlying's settlement value less the delivery
  price, per unit, times the multiplier.
* **Physical settlement** closes the forward at that value and moves the
  deliverable at the settlement value: the long takes the shares and pays the
  delivery price net, the short delivers them and receives it. Whether the
  long can pay is judged after its forward has closed.
* **Refused**: a price the caller computed for a forward whose terms decide
  it; a delivery before its instant, or of a contract declaring no forward
  terms; a held forward left undelivered at the run's end; a split of what a
  held forward delivers.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    RunSchedule,
    ScheduledDelivery,
    ScheduledSettlement,
    ScheduledSplit,
    ScheduleValidationError,
)
from alphalab.backtesting.dataset import MarketDataset
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import capture as capture_registry
from alphalab.instrument.snapshot import from_primitives as registry_from_primitives
from alphalab.instrument.snapshot import restore as restore_registry
from alphalab.instrument.terms import (
    Deliverable,
    ForwardContractTerms,
    FutureTerms,
    terms_from_primitives,
    terms_to_primitives,
)
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import ContractSettlement, ForwardDelivery, Split
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor
from tests.integration.harness import (
    START_CASH,
    backtest_config,
    context_factory,
    quote,
    registry_of,
)

LAST_TRADE = 6.0
DELIVERS = 6.5
ONE = LotSpecification(Decimal("1"), Decimal("1"))
SHARE = InstrumentRecord("ACME", AssetType.EQUITY, "XNAS", "USD")
#: A forward's price is its value per share; a hundred shares a contract.
VALUED = InstrumentEconomics(
    Decimal("100"), SettlementModel.CASH_EQUITY, lot=ONE, allows_negative_prices=True
)


def forward(
    symbol: str,
    settlement: SettlementStyle,
    *,
    strike: str = "105",
    economics: InstrumentEconomics = VALUED,
) -> InstrumentRecord:
    return InstrumentRecord(
        symbol,
        AssetType.FORWARD,
        "XOTC",
        "USD",
        economics=economics,
        last_trade_at=LAST_TRADE,
        terms=ForwardContractTerms(
            SHARE.asset_id,
            DELIVERS,
            Decimal(strike),
            settlement,
            Deliverable(SHARE.asset_id, Decimal("100"))
            if settlement is SettlementStyle.PHYSICAL
            else None,
        ),
    )


CASH_FORWARD = forward("ACME-FWD-C", SettlementStyle.CASH)
PHYSICAL_FORWARD = forward("ACME-FWD-P", SettlementStyle.PHYSICAL)


class Holder(BaseStrategy):
    """Holds a target in an asset from chosen instants."""

    def __init__(self, strategy_id: str, plan: dict[tuple[float, str], Decimal]) -> None:
        self._id = strategy_id
        self._plan = plan

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        target = self._plan.get((event.quote.timestamp, event.quote.asset_id))
        if target is None:
            return ()
        return (
            Intent(
                self._id,
                event.quote.asset_id,
                target,
                timestamp=event.quote.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            ),
        )


def runtime(plan: dict[tuple[float, str], Decimal]) -> RuntimeState:
    state = register_strategy(create_runtime(), "S", Holder("S", plan))
    entry = state.strategies["S"]
    entry, _ = RuntimeSupervisor.configure(entry, {}, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"*"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(state, strategies={"S": entry})


def config(records: Iterable[InstrumentRecord], cash: Decimal) -> RunConfig:
    base = backtest_config("S", starting_cash=cash)
    pipeline = replace(
        base.pipeline,
        instruments=registry_of(*records),
        budget=replace(base.pipeline.budget, strategy_budgets={"S": cash}),
        allocation_constraints=replace(base.pipeline.allocation_constraints, allow_shorting=True),
    )
    return replace(base, pipeline=pipeline)


def series(*values: str, start: float = 2.0) -> dict[float, str]:
    return {start + n: v for n, v in enumerate(values)}


#: The share all along; each forward's value per share until it stops trading,
#: below zero on the third.
SHARE_MIDS = series("100", "104", "108", "110", "112", "112", "111", "113")
FORWARD_MIDS = series("0", "1.5", "-0.75", "2")


def run(
    contract: InstrumentRecord,
    contracts: str,
    schedule: RunSchedule,
    *,
    cash: Decimal = START_CASH,
    contract_mids: dict[float, str] = FORWARD_MIDS,
) -> BacktestResult:
    mids = {SHARE.asset_id: SHARE_MIDS, contract.asset_id: contract_mids}
    quotes = [
        quote(asset, at, Decimal(mid))
        for asset, prices in mids.items()
        for at, mid in prices.items()
    ]
    dataset = MarketDataset.of("FWD", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))
    plan = {(2.0, contract.asset_id): Decimal(contracts)}
    return BacktestEngine.run(
        config((contract, SHARE), cash),
        dataset,
        runtime(plan),
        context_factory,
        schedule=schedule,
    )


def delivery(contract: InstrumentRecord, value: str, at: float = DELIVERS) -> RunSchedule:
    return RunSchedule.of(
        deliveries=[ScheduledDelivery(ForwardDelivery(contract.asset_id, Decimal(value)), at)]
    )


def cash(result: BacktestResult) -> Decimal:
    return result.state.portfolio.cash.balance("USD")


def held(result: BacktestResult, record: InstrumentRecord) -> Decimal:
    position = result.state.portfolio.positions.get(record.asset_id)
    return Decimal("0") if position is None else position.quantity


def identity(result: BacktestResult, start: Decimal = START_CASH) -> None:
    valuation = result.valuation
    assert valuation.equity == (
        start + valuation.realized_pnl + valuation.unrealized_pnl - valuation.commission_paid
    )


# --------------------------------------------------------------------------- #
# Cash and physical delivery, long and short
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("contracts", "value", "paid"),
    [
        ("2", "112", "1400"),  # 2 x 100 x (112 - 105)
        ("2", "100", "-1000"),  # below the strike, the long pays
        ("-3", "112", "-2100"),  # the short pays the long's gain
    ],
    ids=["long-gain", "long-loss", "short"],
)
def test_a_cash_forward_pays_the_settlement_value_less_its_delivery_price(
    contracts: str, value: str, paid: str
) -> None:
    result = run(CASH_FORWARD, contracts, delivery(CASH_FORWARD, value))
    assert held(result, CASH_FORWARD) == 0 and held(result, SHARE) == 0
    # Struck at the market it traded at nothing, so all it pays is its settlement.
    assert cash(result) == START_CASH + Decimal(paid)
    assert result.valuation.realized_pnl == Decimal(paid)
    identity(result)


def test_a_forward_is_marked_at_its_value_below_zero_too() -> None:
    marks = [
        point.total_equity
        for point in run(CASH_FORWARD, "2", delivery(CASH_FORWARD, "112")).equity_curve
        if 3.5 < point.timestamp < 4.5
    ]
    # At 4.0 it is worth -0.75 a share: 2 x 100 x -0.75 below the cash.
    assert Decimal("-150") + START_CASH in marks


def test_a_long_physical_forward_takes_the_shares_and_pays_its_delivery_price_net() -> None:
    result = run(PHYSICAL_FORWARD, "2", delivery(PHYSICAL_FORWARD, "112"))
    assert held(result, PHYSICAL_FORWARD) == 0
    assert held(result, SHARE) == Decimal("200")
    # The forward's gain, 2 x 100 x 7, less 200 shares at 112: 200 x 105 net.
    assert cash(result) == START_CASH + Decimal("1400") - Decimal("22400")
    assert START_CASH - cash(result) == Decimal("200") * Decimal("105")
    shares = result.state.portfolio.positions[SHARE.asset_id]
    assert shares.average_cost == Decimal("112")  # the deliverable enters at its market value
    assert result.valuation.realized_pnl == Decimal("1400")  # the forward's gain is its own
    identity(result)


def test_a_short_physical_forward_delivers_the_shares_and_receives_its_delivery_price() -> None:
    result = run(PHYSICAL_FORWARD, "-2", delivery(PHYSICAL_FORWARD, "112"))
    assert held(result, PHYSICAL_FORWARD) == 0
    assert held(result, SHARE) == Decimal("-200")  # shorting is allowed and nothing was held
    assert cash(result) == START_CASH - Decimal("1400") + Decimal("22400")
    identity(result)


def test_whether_the_long_can_pay_is_judged_after_its_forward_has_closed() -> None:
    # 21,000 pays the delivery price, though not 200 shares at 112 before the
    # forward's 1,400 is counted.
    enough = Decimal("21000")
    result = run(PHYSICAL_FORWARD, "2", delivery(PHYSICAL_FORWARD, "112"), cash=enough)
    assert held(result, SHARE) == Decimal("200") and cash(result) == Decimal("0")
    identity(result, enough)
    with pytest.raises(RuntimeValidationError, match="takes delivery of 200"):
        run(PHYSICAL_FORWARD, "2", delivery(PHYSICAL_FORWARD, "112"), cash=Decimal("20999"))


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #


def test_a_forward_declaring_its_terms_is_not_settled_at_a_stated_price() -> None:
    stated = RunSchedule.of(
        settlements=[
            ScheduledSettlement(ContractSettlement(CASH_FORWARD.asset_id, Decimal("7")), DELIVERS)
        ]
    )
    with pytest.raises(RuntimeValidationError, match="declares its forward terms"):
        run(CASH_FORWARD, "2", stated)


def test_a_settlement_and_a_delivery_of_one_forward_at_one_instant_are_given_twice() -> None:
    with pytest.raises(ScheduleValidationError, match="twice"):
        RunSchedule.of(
            settlements=[
                ScheduledSettlement(
                    ContractSettlement(CASH_FORWARD.asset_id, Decimal("7")), DELIVERS
                )
            ],
            deliveries=[
                ScheduledDelivery(ForwardDelivery(CASH_FORWARD.asset_id, Decimal("112")), DELIVERS)
            ],
        )


def test_a_forward_is_not_delivered_before_its_instant() -> None:
    with pytest.raises(RuntimeValidationError, match="before its delivery instant"):
        run(CASH_FORWARD, "2", delivery(CASH_FORWARD, "112", at=6.25))


def test_a_contract_declaring_no_forward_terms_is_not_delivered_as_one() -> None:
    future = InstrumentRecord(
        "ACMEF",
        AssetType.FUTURE,
        "XFUT",
        "USD",
        economics=InstrumentEconomics(Decimal("100"), SettlementModel.FUTURES_VARIATION, lot=ONE),
        last_trade_at=LAST_TRADE,
        terms=FutureTerms(SettlementStyle.CASH, None),
    )
    with pytest.raises(RuntimeValidationError, match="declares no ForwardContractTerms"):
        run(future, "2", delivery(future, "112"), contract_mids=series("100", "101", "102", "103"))


def test_a_held_forward_left_undelivered_fails_the_run() -> None:
    with pytest.raises(RuntimeValidationError, match="its ForwardDelivery"):
        run(CASH_FORWARD, "2", RunSchedule())


def test_a_split_of_what_a_held_forward_delivers_is_refused() -> None:
    split = RunSchedule.of(splits=[ScheduledSplit(Split(SHARE.asset_id, Decimal("2")), 4.0)])
    with pytest.raises(RuntimeValidationError, match="a forward's delivery is not adjusted"):
        run(PHYSICAL_FORWARD, "2", split)


# --------------------------------------------------------------------------- #
# The terms, written and read
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("record", [CASH_FORWARD, PHYSICAL_FORWARD], ids=["cash", "physical"])
def test_forward_terms_round_trip_and_ride_outside_the_identity(record: InstrumentRecord) -> None:
    terms = record.terms
    assert isinstance(terms, ForwardContractTerms)
    assert terms_from_primitives(terms_to_primitives(terms)) == terms
    payload = deserialize(serialize(capture_registry(registry_of(record, SHARE))))
    restored = restore_registry(registry_from_primitives(payload))
    assert restored.instruments[record.asset_id].terms == terms
    struck_elsewhere = replace(record, terms=replace(terms, delivery_price=Decimal("90")))
    assert struck_elsewhere.asset_id == record.asset_id
