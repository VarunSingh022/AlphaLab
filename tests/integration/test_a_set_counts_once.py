"""A set of alternatives counts once wherever what is working is counted (ADR-0099).

One of them trades. So an order asked for beside others of its set is judged in their
place, and one asked for beside a set is judged beside the largest of it. Each case here is
run twice, with orders that say so and with the same orders saying nothing: what a lender,
a dealer, a margin model, a fund, a foreign balance or the risk gate allows the first it
refuses the second, as it always has.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.runtime._pipeline import commitments, payments
from alphalab.runtime._pipeline.payments import _working_payments
from alphalab.runtime._pipeline.risk_checks import _committed_positions
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from tests.integration import test_borrow_recall as recall
from tests.integration import test_buy_in_premiums_and_located_borrow as located
from tests.integration import test_delayed_deliveries as deliveries
from tests.integration import test_elective_exchanges as elective
from tests.integration import test_financing_and_borrow as borrow
from tests.integration import test_funds_and_etfs as funds
from tests.integration import test_fx_margin_in_a_run as dealers
from tests.integration import test_holding_exchanges as exchanges
from tests.integration import test_margin_and_liquidation as margin
from tests.integration import test_portfolio_margin as models
from tests.integration.harness import context_factory
from tests.integration.test_fx_booking import FORWARD, SPOT, WED
from tests.regression import test_a_purchase_leaves_what_waiting_orders_pay as paying

D = Decimal
GTC = TimeInForce.GTC
Plan = Mapping[float, Sequence[tuple[str, OrderTerms]]]


class Asks(margin.Trader):
    """Asks for what ``plan`` has for each instant, in ``asset_id``."""

    def __init__(self, asset_id: str, plan: Plan, sid: str = "S") -> None:
        super().__init__({})
        self.asset_id, self.plan, self.sid = asset_id, plan, sid

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if event.quote.asset_id != self.asset_id:
            return ()
        return tuple(
            Intent(self.sid, self.asset_id, D(units), timestamp=at, terms=terms)
            for units, terms in self.plan.get(at, ())
        )


def limit(price: str, name: str | None) -> OrderTerms:
    return OrderTerms.limit(D(price), GTC, one_of=name)


def market(name: str | None) -> OrderTerms:
    return OrderTerms.market(one_of=name)


NAMED = pytest.mark.parametrize("name", ["way", None], ids=["one of two", "two orders"])


def said(trader: Any, words: str) -> bool:
    return any(words in reason for reason in trader.rejections)


# --------------------------------------------------------------------------- #
# Lent
# --------------------------------------------------------------------------- #


@NAMED
def test_a_short_either_way_borrows_once(name: str | None) -> None:
    """A hundred are lent, and sixty offered at 110 or sold now."""

    record = borrow.borrowing((1.0, "100", "0.10"))
    trader = Asks(
        record.asset_id, {2.0: [("-60", limit("110", name))], 3.0: [("-60", market(name))]}
    )
    result = borrow.run({}, record, strategy=trader)
    assert (margin.fills(result, record) == [(3.0, D(-60))]) is (name is not None)
    assert said(trader, "available to borrow") is (name is None)


@NAMED
def test_a_short_either_way_draws_on_what_is_shared_once(name: str | None) -> None:
    """B may draw twenty of its own and forty shared: sixty, whichever way it sells them."""

    plan = {2.0: [("-60", limit("110", name))], 3.0: [("-60", market(name))]}
    traders = {"A": located.Short("A", {}), "B": Asks(located.ACME, plan, "B")}
    result = BacktestEngine.run(
        recall.config(located.LOCATED, None, None), recall.data(located.LOCATED, None, None),
        elective.strategies(*traders.items()), context_factory,  # type: ignore[arg-type]
        schedule=RunSchedule.of(),
    )  # fmt: skip
    assert (recall.fills(result) == [(3.0, D(-60))]) is (name is not None)
    assert said(traders["B"], "located") is (name is None)


# --------------------------------------------------------------------------- #
# Margined
# --------------------------------------------------------------------------- #


@NAMED
def test_a_margin_model_is_shown_one_way_in(name: str | None) -> None:
    """Three hundred lose nine thousand of ten in the worst case; six hundred, eighteen."""

    plan = {2.0: [("300", limit("90", name))], 3.0: [("300", market(name))]}
    trader = Asks(models.A.asset_id, plan)
    model = models.one_sided(models.A, move="-0.30")
    result = models.run({}, models.flat(models.A), models.A, model=model, strategy=trader)
    assert (margin.fills(result, models.A) == [(3.0, D(300))]) is (name is not None)
    assert said(trader, "margin model") is (name is None)


def dealt(cash: str, plan: Plan) -> tuple[Any, Any]:
    trader: Any = Asks(FORWARD.asset_id, plan)
    return dealers.played(cash, marks=dict.fromkeys(plan, "1.1000"), trader=trader)


@NAMED
def test_a_dealer_is_asked_to_margin_one_way_in(name: str | None) -> None:
    """Sixty thousand dollars margin one million euros forward, and not two."""

    now, then = WED, WED + 60
    result, trader = dealt(
        "60000", {now: [("1000000", limit("1.0700", name))], then: [("1000000", market(name))]}
    )
    assert len(result.fills) == (name is not None)
    assert said(trader, "for a call of 100000 USD") is (name is None)


@NAMED
def test_a_deal_beside_a_set_leaves_it_the_margin_of_one(name: str | None) -> None:
    """A million wait at one price or another. Beside them a hundred and twenty thousand
    dollars margin a second million, and no third."""

    now, then = WED, WED + 60
    waiting = [("1000000", limit(price, name)) for price in ("1.0700", "1.0600")]
    result, trader = dealt("120000", {now: waiting, then: [("1000000", market(None))]})
    assert len(result.fills) == (name is not None)
    assert said(trader, "for a call of") is (name is None)


# --------------------------------------------------------------------------- #
# Paid for
# --------------------------------------------------------------------------- #


class Pays(paying._Deals):
    """Its ``script`` of orders in each instrument, one a quote."""

    def __init__(self, *orders: tuple[Any, str, OrderTerms]) -> None:
        super().__init__({})
        self.orders = list(orders)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if not self.orders or self.orders[0][0].asset_id != event.quote.asset_id:
            return ()
        record, units, terms = self.orders.pop(0)
        at = event.quote.timestamp
        return (Intent("S", record.asset_id, D(units), timestamp=at, terms=terms),)


@pytest.mark.parametrize("kept_from", [1, 10**9], ids=["kept", "by a pass"])
@pytest.mark.parametrize(
    ("record", "ways", "mid"),
    [
        (paying.BOUGHT, (("400", limit("99", "way")), ("400", market("way"))), "100"),
        (SPOT, (("-30000", limit("1.15", "way")), ("-30000", market("way"))), "1.1"),
    ],
    ids=["a foreign share", "a currency"],
)
def test_two_ways_to_spend_a_balance_spend_it_once(
    record: Any, ways: Sequence[tuple[str, OrderTerms]], mid: str, kept_from: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Of forty-five thousand euros."""

    monkeypatch.setattr(payments, "_KEPT_FROM", kept_from)
    for named in (True, False):
        orders = [
            (record, units, terms if named else replace(terms, one_of=None))
            for units, terms in ways
        ]
        strategy = Pays(*orders)
        state = paying._quoted(paying._started(strategy), record, mid).state
        assert len(state.oms.active_orders) == 1
        result = paying._quoted(state, record, mid, WED + 1)
        assert bool(result.fills) is named, strategy.refused
        assert any("the book can pay" in each for each in strategy.refused) is not named


def test_a_set_waiting_takes_its_dearest_from_the_balance_and_no_more() -> None:
    orders = [(paying.BOUGHT, units, limit(price, "way")) for units, price in
              (("100", "90"), ("50", "95"), ("110", "80"))]  # fmt: skip
    state = paying._started(Pays(*orders, (paying.EURO_SHARE, "10", limit("90", None))))
    for n in range(3):
        state = paying._quoted(state, paying.BOUGHT, "100", WED + n).state
    state = paying._quoted(state, paying.EURO_SHARE, "100", WED + 3).state
    assert _working_payments(state, "EUR", owed=False) == 9_000 + 900


@pytest.mark.parametrize("kept_from", [1, 10**9], ids=["kept", "by a pass"])
@NAMED
def test_the_gate_leaves_a_set_waiting_what_its_dearest_pays(
    name: str | None, kept_from: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four thousand of ten wait, one way or two: beside one, five more are bought."""

    monkeypatch.setattr(commitments, "_KEPT_FROM", kept_from)
    share = margin.PLAIN
    plan = {
        2.0: [("40", limit("99", name)), ("40", limit("98", name))],
        3.0: [("50", market(None))],
    }
    trader = Asks(share.asset_id, plan)
    result = borrow.run({}, share, strategy=trader)
    assert (margin.fills(result, share) == [(3.0, D(50))]) is (name is not None)
    probe = Intent("S", share.asset_id, D(0), kind=IntentKind.TARGET_QUANTITY)
    working = _committed_positions(result.state, (probe,))[share.asset_id]
    assert working == (90 if name else 80)


# --------------------------------------------------------------------------- #
# Held, and to be delivered
# --------------------------------------------------------------------------- #


@NAMED
def test_a_funds_units_are_redeemed_once(name: str | None) -> None:
    """A hundred held. Sixty are asked back at ten on Tuesday, and at eleven eighty instead."""

    fund, way, eleven = funds.FUND, OrderTerms.market(GTC, one_of=name), funds.TUE_10 + 3600
    plan: dict[float, tuple[Intent, ...]] = {
        funds.MON_10: (funds.asks(fund, "100", funds.MON_10),),
        funds.TUE_10: (funds.asks(fund, "-60", funds.TUE_10, way),),
        eleven: (funds.asks(fund, "-80", eleven, way),),
    }
    result, investor = funds.run(plan, also=((funds.ETF, eleven, "502.00"),))
    # At the one price of the day sixty are redeemed, and what is left of the eighty.
    assert result.state.portfolio.positions[fund.asset_id].quantity == (20 if name else 40)
    assert said(investor, "never sold short") is (name is None)


@NAMED
def test_units_owed_and_not_delivered_are_left_by_a_set_once(name: str | None) -> None:
    """Fifty are owed until the fifth. A hundred more are held, and sixty sold either way."""

    new = deliveries.NEW.asset_id
    ways = [("-60", limit("110", name)), ("-60", limit("120", name))]
    trader = Asks(new, {2.0: [("100", MARKET)], 4.0: ways})
    result = deliveries.run(trader=deliveries.elective_strategy(_Both(trader)))
    waiting = [order for order in result.state.oms.orders.orders() if order.is_open]
    assert len(waiting) == (2 if name else 1)
    assert said(trader, "pending delivery") is (name is None)


class _Both(margin.Trader):
    """A trader of the exchange's own plan, and of ``other``'s."""

    def __init__(self, other: Asks) -> None:
        super().__init__(dict(exchanges.BUY))
        self.other = other
        self.rejections = other.rejections

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return (*super().on_quote(context, event), *self.other.on_quote(context, event))
