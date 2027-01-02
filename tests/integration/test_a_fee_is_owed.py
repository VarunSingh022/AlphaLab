"""A commission is owed for what was done, whether or not there is cash for it (V44-F56).

``CashLedger.settle`` has said since v3.11 that a fee is an obligation and not a choice
(ACC-005), and a fill's was paid from cash the account held or not at all. So a margin call
that closed futures, once the losses had taken the cash, stopped the run at its own
commission; so did any sale worth less than its fee, and any contract dealt, by an account
that had borrowed. v4.2.1 and v4.3.0 did the same.

A purchase paid in cash is the exception it always was. Its price has to be there when it
fills, and its fee is part of what it costs.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import FixedCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.oms.status import OrderStatus
from alphalab.portfolio.account import Account
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.runtime.run import RunConfig
from tests.integration.families import SID, through_every_driver
from tests.integration.harness import equity
from tests.integration.test_a_forced_trade_is_placed import (
    Asked,
    account,
    calls,
    played,
    share,
    traded,
)

D = Decimal
LEVERED = share()
PENNY = equity("PENY")
#: Fifty of an index a contract: five hundred dollars down, and four to keep.
FUTURE = InstrumentRecord(
    "MESX",
    AssetType.FUTURE,
    "XCME",
    "USD",
    economics=InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(500), D(400)),
)


def charged(fee: str) -> Any:
    """Ten thousand dollars, and a broker that takes ``fee`` of every fill."""

    def stated(config: RunConfig) -> RunConfig:
        config = account()(config)
        simulator = ExecutionSimulator(commission_model=FixedCommission(D(fee)))
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    return stated


def test_a_margin_call_closes_futures_whose_losses_have_taken_the_cash() -> None:
    """Ten at 100 fall to 79: 10,500 lost of 10,000. The call sells them, for five dollars more."""

    marks = {2.0: 100, 3.0: 79, 4.0: 79, 5.0: 79}
    plan = {(2.0, FUTURE.asset_id): ((10, ""),)}
    ends = {}
    for fee in ("0", "5"):
        run = through_every_driver(played([FUTURE], {"MESX": marks}, {SID: plan}, charged(fee)))
        assert calls(run) == [(3.0, 1)] and traded(run, FUTURE) == [(2.0, 10), (4.0, -10)]
        ends[fee] = run.pipeline.portfolio.cash.balance("USD")
    assert ends == {"0": D("-500.00"), "5": D("-510.00")}


def test_a_borrowing_account_deals_a_contract_and_sells_what_is_worth_less_than_the_fee() -> None:
    """150 levered shares leave 5,000 owed. Three pennies are sold for less than the fee."""

    asks: list[tuple[InstrumentRecord, tuple[Asked, ...]]] = [
        (PENNY, ((3, ""),)),
        (LEVERED, ((150, ""),)),
        (FUTURE, ((1, ""),)),
        (PENNY, ((-3, ""),)),
    ]
    plan = {(2.0 + n, record.asset_id): orders for n, (record, orders) in enumerate(asks)}
    marks = {
        "PENY": {2.0: 1, 5.0: 1},
        "LEVD": {3.0: 100},
        "MESX": {4.0: 100},
    }
    run = through_every_driver(played([PENNY, LEVERED, FUTURE], marks, {SID: plan}, charged("5")))
    assert [record for record in (PENNY, LEVERED, FUTURE) if traded(run, record)] == [
        PENNY,
        LEVERED,
        FUTURE,
    ]
    assert traded(run, PENNY) == [(2.0, 3), (5.0, -3)]
    # Four fees, the levered shares, and pennies bought and sold at one price.
    assert run.pipeline.portfolio.cash.balance("USD") == D(10_000) - 4 * D(5) - D(15_000)
    assert run.pipeline.portfolio.commission_paid.of("USD") == D(20)


def test_a_purchase_paid_in_cash_pays_its_fee_with_it() -> None:
    """A hundred at a hundred are all the cash, and there is none for the five dollars."""

    plan = {(2.0, PENNY.asset_id): ((100, ""),)}
    marks = {"PENY": {2.0: 100, 3.0: 100}}
    inputs = played([PENNY], marks, {SID: plan}, charged("5"))
    run = inputs.uninterrupted().run
    assert not run.pipeline.fills
    (order,) = run.pipeline.oms.orders.orders()
    assert order.status is OrderStatus.CANCELLED
    assert "Cannot withdraw 10005.00 USD" in order.metadata["unpaid"]


# --------------------------------------------------------------------------- #
# The book on its own
# --------------------------------------------------------------------------- #


def _book(**cash: str) -> PortfolioState:
    account = Account(account_id="FEES", base_currency="USD", name="Fees", created_at=1.0)
    state = PortfolioState(account=account)
    for currency, amount in cash.items():
        state = PortfolioEngine.apply_deposit(state, D(amount), currency, 1.0)
    return state


def _dealt(state: PortfolioState, quantity: str, price: str, commission: str) -> PortfolioState:
    return PortfolioEngine.apply_fx_deal(
        state,
        "EURUSD",
        D(quantity),
        D(price),
        D(commission),
        2.0,
        "EUR",
        "USD",
        value_date=date(2025, 7, 7),
        settles_at=100.0,
    )


def test_a_sale_of_currency_owes_what_its_commission_is_past_what_it_brings() -> None:
    sold = _dealt(_book(EUR="10"), "-1", "1.10", "5")
    assert dict(sold.cash.balances) == {"EUR": D("9.00"), "USD": D("-3.90")}
    # The leg it pays, and a purchase with its commission, are paid from what is held.
    with pytest.raises(InsufficientFundsError, match="Available: 10"):
        _dealt(_book(EUR="10"), "-11", "1.10", "5")
    with pytest.raises(InsufficientFundsError, match=r"Cannot withdraw 6\.10 USD"):
        _dealt(_book(USD="6"), "1", "1.10", "5")


@pytest.mark.parametrize(
    ("quantity", "price", "commission", "economics", "left"),
    [
        ("-3", "1", "5", None, "-1.00"),
        ("-3", "1", "2", None, "2.00"),
        ("1", "100", "5", FUTURE.economics, "-4.00"),
        ("-1", "100", "5", FUTURE.economics, "-4.00"),
        ("1", "100", "-2", FUTURE.economics, "3.00"),
        ("1", "0.50", "0.50", None, "0.00"),
    ],
    ids=["past-the-sale", "within-it", "contract", "contract-sold", "rebate", "all-the-cash"],
)
def test_what_a_fill_leaves_of_a_dollar(
    quantity: str, price: str, commission: str, economics: InstrumentEconomics | None, left: str
) -> None:
    booked = PortfolioEngine.apply_fill(
        _book(USD="1"), "A", D(quantity), D(price), D(commission), 2.0, "USD", economics=economics
    )
    assert str(booked.cash.balance("USD")) == left
