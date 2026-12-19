"""A non-FX forward's declared terms, and the record that carries them (v4.3, ADR-0066 section 6).

* **The terms say what settles**: the underlying, the delivery instant, the
  delivery price, cash or physical, and a physical forward's deliverable --
  its underlying, in stated units per contract. What one unit is worth at
  delivery is the underlying's settlement value less the delivery price.
* **The record is a forward's**: an ``AssetType.FORWARD`` declares them, and
  only it; its price is its value, so it settles as a cash equity or as
  variation and admits a negative price; it stops trading at a stated instant,
  at or before its delivery.
* **The delivery instruction** carries a finite settlement value, which may be
  below zero.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.identity import derive_asset_id
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import Deliverable, ForwardContractTerms
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import ForwardDelivery
from alphalab.portfolio.exceptions import InvalidTransactionError

GOLD = InstrumentRecord("XAU", AssetType.EQUITY, "XLBM", "USD")
VALUED = InstrumentEconomics(
    Decimal("100"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
)
TERMS = ForwardContractTerms(
    GOLD.asset_id,
    200.0,
    Decimal("2000"),
    SettlementStyle.PHYSICAL,
    Deliverable(GOLD.asset_id, Decimal("100")),
)


def record(**change: Any) -> InstrumentRecord:
    fields: dict[str, Any] = {
        "symbol": "XAU-FWD",
        "asset_type": AssetType.FORWARD,
        "exchange": "XOTC",
        "currency": "USD",
        "economics": VALUED,
        "last_trade_at": 150.0,
        "terms": TERMS,
        **change,
    }
    return InstrumentRecord(**fields)


def test_a_forward_is_worth_its_underlyings_value_less_its_delivery_price_at_delivery() -> None:
    assert TERMS.settlement_value(Decimal("2150")) == Decimal("150")
    assert TERMS.settlement_value(Decimal("1900.5")) == Decimal("-99.5")
    with pytest.raises(InstrumentInputError, match="finite Decimal"):
        TERMS.settlement_value(Decimal("NaN"))


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (
            lambda: ForwardContractTerms(" ", 200.0, Decimal("1"), SettlementStyle.CASH),
            "names its underlying",
        ),
        (
            lambda: ForwardContractTerms("X", float("nan"), Decimal("1"), SettlementStyle.CASH),
            "Unix seconds",
        ),
        (
            lambda: ForwardContractTerms("X", 200.0, Decimal("Inf"), SettlementStyle.CASH),
            "finite Decimal",
        ),
        (
            lambda: ForwardContractTerms("X", 200.0, 2000, SettlementStyle.CASH),  # type: ignore[arg-type]
            "finite Decimal",
        ),
        (
            lambda: ForwardContractTerms("X", 200.0, Decimal("1"), "CASH"),  # type: ignore[arg-type]
            "SettlementStyle",
        ),
        (
            lambda: ForwardContractTerms(
                "X", 200.0, Decimal("1"), SettlementStyle.CASH, Deliverable("X", Decimal("1"))
            ),
            "delivers nothing",
        ),
        (
            lambda: ForwardContractTerms("X", 200.0, Decimal("1"), SettlementStyle.PHYSICAL),
            "delivers its underlying",
        ),
        (
            lambda: ForwardContractTerms(
                "X", 200.0, Decimal("1"), SettlementStyle.PHYSICAL, Deliverable("Y", Decimal("1"))
            ),
            "delivers its underlying, X",
        ),
    ],
    ids=[
        "underlying",
        "instant",
        "price",
        "price-type",
        "style",
        "cash-delivers",
        "no-deliverable",
        "other",
    ],
)
def test_terms_that_cannot_settle_are_refused(build: Any, match: str) -> None:
    with pytest.raises(InstrumentInputError, match=match):
        build()


def test_a_delivery_price_below_zero_is_a_term_like_any_other() -> None:
    terms = ForwardContractTerms("POWER", 200.0, Decimal("-12.5"), SettlementStyle.CASH)
    assert terms.settlement_value(Decimal("-2")) == Decimal("10.5")


def test_the_record_carries_its_terms_outside_its_identity() -> None:
    forward = record()
    assert forward.terms == TERMS
    assert (
        forward.asset_id
        == record(
            terms=ForwardContractTerms(GOLD.asset_id, 300.0, Decimal("1"), SettlementStyle.CASH)
        ).asset_id
    )
    variation = InstrumentEconomics(
        Decimal("100"), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    )
    assert record(economics=variation).economics == variation  # a collateralized forward
    assert record(last_trade_at=200.0).last_trade_at == 200.0  # trading may run to delivery


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"terms": None}, "is a forward, which settles at its delivery"),
        ({"asset_type": AssetType.FUTURE}, "ForwardContractTerms are a forward's terms"),
        ({"economics": None}, "ForwardContractTerms and no economics"),
        (
            {"economics": InstrumentEconomics(Decimal("100"), SettlementModel.OPTION_PREMIUM)},
            "economics settled as option_premium",
        ),
        (
            {"economics": InstrumentEconomics(Decimal("100"), SettlementModel.CASH_EQUITY)},
            "Declare allows_negative_prices",
        ),
        ({"last_trade_at": None}, "no last trading instant"),
        ({"last_trade_at": 250.0}, "delivery cannot come before trading ends"),
    ],
    ids=[
        "no-terms",
        "not-a-forward",
        "no-economics",
        "premium",
        "positive-only",
        "no-last-trade",
        "late",
    ],
)
def test_a_record_that_cannot_be_a_forward_is_refused(change: dict[str, Any], match: str) -> None:
    with pytest.raises(InstrumentInputError, match=match):
        record(**change)


def test_a_forward_is_not_its_own_underlying() -> None:
    own = derive_asset_id(AssetType.FORWARD, "XOTC", "XAU-FWD", "USD")
    with pytest.raises(InstrumentInputError, match="its own underlying"):
        record(terms=ForwardContractTerms(own, 200.0, Decimal("1"), SettlementStyle.CASH))


def test_a_delivery_carries_a_finite_settlement_value_below_zero_too() -> None:
    assert ForwardDelivery("F", Decimal("-37.63")).underlying_value == Decimal("-37.63")
    with pytest.raises(InvalidTransactionError, match="names the forward"):
        ForwardDelivery(" ", Decimal("1"))
    with pytest.raises(InvalidTransactionError, match="finite Decimal"):
        ForwardDelivery("F", Decimal("NaN"))
