"""A pair's line: an FX deal on credit, what it owes bounded by the line (v4.3, ADR-0077).

A deal is paid from the currency's own cash (ADR-0067). A pair declaring an
``FxLine`` deals on credit in the line's currency: the leg is owed on the line
until its value date, not paid from cash. The EUR/USD three-month forward and
the harness are ``test_fx_booking.py``'s, struck on Wednesday 2 July 2025 for
Tuesday 7 October.

* **Within the line**, a sale of euros the account does not hold is booked:
  the euros owed, the dollars received, both pending to the value date, and
  the deficit settled there, recorded rather than refused.
* **The line bounds what is owed, outstanding**: a second sale beyond what is
  left of it is refused, naming the line, whatever the cash.
* **Owed, not spent.** A purchase of a share priced in euros spends euros a
  hedge on a line has sold forward, since the hedge owes them only at its
  value date. A funded forward's euros stay earmarked, as before.
* **Buying power counts a line's owed legs back**, in the base currency.
* **A line is in one currency**: a dollar line pays no euros.
* **The terms** read and write their line, and write a pair declaring none
  as before.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from alphalab.core.enums import AssetType
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import (
    FxKind,
    FxLine,
    FxTerms,
    NdfFixing,
    terms_from_primitives,
    terms_to_primitives,
)
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineResult
from tests.integration.harness import context_factory, quote
from tests.integration.test_fx_booking import (
    CASH,
    FORWARD,
    RATES,
    THREE_MONTHS,
    WED,
    Trader,
    deal,
    legs,
    pipeline,
)

D = Decimal
LINE = FxLine("EUR", D("1000000"))
#: A share priced in euros, and the euros that pay for it.
SHARE = InstrumentRecord("EUSH", AssetType.EQUITY, "XFXV", "EUR")
EUROS = D("500000")
NONE = D("0")


def on_a_line(line: FxLine | None = LINE) -> InstrumentRecord:
    terms = FORWARD.terms
    assert isinstance(terms, FxTerms)
    return replace(FORWARD, terms=replace(terms, line=line))


def played(
    forward: InstrumentRecord,
    plan: dict[tuple[float, str], Decimal],
    marks: list[tuple[InstrumentRecord, float, str]],
    euros: Decimal = NONE,
) -> tuple[ExecutionPipelineResult, Trader]:
    trader = Trader(plan)
    state = pipeline(trader, forward, SHARE)
    if euros:
        state = ExecutionPipeline.fund(state, euros, "EUR", WED, RATES)
    result = None
    for record, at, mid in marks:
        result = ExecutionPipeline.process_quote(
            state, quote(record.asset_id, at, D(mid)), context_factory, rates=RATES
        )
        state = result.state
    assert result is not None
    return result, trader


def test_within_its_line_a_sale_of_what_is_not_held_is_booked_and_its_deficit_owed() -> None:
    result, trader = deal(on_a_line(), "-600000", "1.0912")
    assert trader.rejections == []
    portfolio = result.state.portfolio
    # By hand: 600,000 EUR owed; 600,000 x 1.0912 = 654,720.00 USD received,
    # less the 25.00 commission.
    assert portfolio.cash.balance("EUR") == D("-600000.00")
    assert portfolio.cash.balance("USD") == CASH + D("654720.00") - D("25.00")
    assert portfolio.positions == {}
    assert len(legs(result)) == 2
    value_open = datetime(2025, 10, 7, tzinfo=UTC).timestamp()
    euro = PortfolioEngine.cash_position(portfolio, "EUR", value_open - 1)
    assert euro.unsettled_debits == D("600000.00") and euro.settled == D("0")
    after = PortfolioEngine.cash_position(portfolio, "EUR", value_open)
    assert after.settled == after.trade_date == D("-600000.00")  # recorded, not refused
    valuation = result.valuation
    assert valuation is not None
    assert valuation.equity == CASH + D("654720.00") - D("25.00") - D("600000.00") * D("1.0900")


def test_the_line_bounds_what_the_pairs_deals_owe_outstanding_whatever_the_cash() -> None:
    later = WED + 60
    marks = [(on_a_line(), WED, "1.0912"), (on_a_line(), later, "1.0912")]
    # 600,000 owed: 500,000 more exceeds the line even with euros in the account.
    plan = {(WED, FORWARD.asset_id): D("-600000"), (later, FORWARD.asset_id): D("-500000")}
    result, trader = played(on_a_line(), plan, marks, euros=EUROS)
    (reason,) = trader.rejections
    assert "owes 600000.00 EUR on its line of 1000000 EUR" in reason
    assert "would owe 500000" in reason
    assert len(legs(result)) == 2
    # 400,000 more is within it.
    plan[(later, FORWARD.asset_id)] = D("-400000")
    result, trader = played(on_a_line(), plan, marks)
    assert trader.rejections == [] and len(legs(result)) == 4
    assert result.state.portfolio.cash.balance("EUR") == D("-1000000.00")


@pytest.mark.parametrize("financed", [True, False], ids=["on-a-line", "funded"])
def test_euros_a_hedge_owes_at_its_value_date_still_pay_for_a_share(financed: bool) -> None:
    # Funded with 500,000 EUR; 500,000 EUR sold forward; then 4,000 shares at 100.
    forward = on_a_line() if financed else FORWARD
    later = WED + 60
    plan = {(WED, FORWARD.asset_id): D("-500000"), (later, SHARE.asset_id): D("4000")}
    marks = [(forward, WED, "1.0912"), (SHARE, later, "100")]
    result, trader = played(forward, plan, marks, euros=EUROS)
    held = result.state.portfolio.positions.get(SHARE.asset_id)
    if financed:
        # On a line the forward owes its euros in October: they are not spent.
        assert trader.rejections == [] and held is not None and held.quantity == D("4000")
        # By hand: 500,000 funded, 500,000 owed forward, 400,000 for the shares and
        # their 25.00 commission.
        assert result.state.portfolio.cash.balance("EUR") == -D("400025.00")
    else:
        # Funded, the forward's euros are its own: the purchase is refused.
        assert held is None or held.quantity == 0
        assert any("The purchase costs 400000" in r for r in trader.rejections) or bool(
            result.settlement_refusals
        )


@pytest.mark.parametrize("financed", [True, False], ids=["on-a-line", "funded"])
def test_a_lines_owed_legs_are_counted_back_into_buying_power(financed: bool) -> None:
    # Funded with 500,000 EUR, then 500,000 EUR sold forward at 1.0912. By hand,
    # in dollars at 1.0900: trade-date cash 2,000,000 + 545,575.00 received (less
    # its 25.00 commission) + 0 EUR; the dollars not yet received, 545,575.00,
    # are not spendable; on a line the euros are owed in October, 545,000.00.
    forward = on_a_line() if financed else FORWARD
    plan = {(WED, FORWARD.asset_id): D("-500000")}
    result, trader = played(forward, plan, [(forward, WED, "1.0912")], euros=EUROS)
    assert trader.rejections == []
    owed = D("500000") * D("1.0900") if financed else D("0")
    assert result.state.risk.buying_power == CASH + owed


def test_a_line_is_in_one_currency_and_a_deal_paying_another_is_funded() -> None:
    # A dollar line does not pay euros: the sale of euros not held is refused, as
    # it is without a line.
    result, trader = deal(on_a_line(FxLine("USD", D("5000000"))), "-600000", "1.0912")
    assert legs(result) == []
    (reason,) = trader.rejections
    assert "pays 600000" in reason and "Fund the currency first" in reason


def test_the_terms_read_and_write_their_line_and_a_pair_declaring_none_as_before() -> None:
    terms = on_a_line().terms
    assert terms_from_primitives(terms_to_primitives(terms)) == terms
    plain = terms_to_primitives(FORWARD.terms)
    assert plain is not None and "line" not in plain


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda: FxLine("eur", D("1")), "ISO 4217"),
        (lambda: FxLine("EUR", D("0")), "positive finite"),
        (
            lambda: FxTerms("EUR", "USD", FxKind.FORWARD, THREE_MONTHS, line=FxLine("GBP", D("1"))),
            "not GBP",
        ),
        (
            lambda: FxTerms(
                "EUR",
                "USD",
                FxKind.NDF,
                THREE_MONTHS,
                NdfFixing("USD", 2, "a source"),
                line=FxLine("EUR", D("1")),
            ),
            "exchanges nothing",
        ),
    ],
    ids=["lowercase", "nothing", "other-currency", "ndf"],
)
def test_a_line_that_cannot_hold_is_refused(build: Any, match: str) -> None:
    with pytest.raises(InstrumentInputError, match=match):
        build()
