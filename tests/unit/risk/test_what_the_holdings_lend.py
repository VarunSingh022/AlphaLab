"""What an order charged its margin may commit beyond the cash, on the gate alone (ADR-0097)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from alphalab.core.enums import Side
from alphalab.risk import OrderRequest, RiskEngine
from alphalab.risk.decision import RiskDecision
from tests.regression.test_risk_projection import _book, _limits

D = Decimal


def judged(quantity: str, lent: str | None) -> RiskDecision:
    """An order at a hundred, charged fifty a unit, of an account with a thousand in cash."""

    state = _book(_limits(), cash="1000")
    order = OrderRequest("O", "S", "A", Side.BUY, D(quantity), D("100"))
    return RiskEngine.evaluate(
        state, order, 1.0, charge=D("50"), lent=None if lent is None else D(lent)
    )[1]


@pytest.mark.parametrize("lent", [None, "0", "5000"])
def test_an_order_the_cash_covers_is_judged_on_the_cash(lent: str | None) -> None:
    decision = judged("20", lent)
    assert decision.approved
    assert (decision.required_margin, decision.remaining_buying_power) == (D("1000"), D("0"))


@pytest.mark.parametrize(("quantity", "approved"), [("120", True), ("121", False)])
def test_past_the_cash_it_may_commit_what_is_lent(quantity: str, approved: bool) -> None:
    decision = judged(quantity, "5000")
    assert decision.approved is approved
    if not approved:
        (violation,) = decision.violations
        assert violation.rule == "BuyingPowerLimit"
        assert (violation.current_value, violation.allowed_value) == (D("6050"), D("6000"))
    assert not judged("21", None).approved
