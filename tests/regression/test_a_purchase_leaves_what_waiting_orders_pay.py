"""A purchase leaves its currency the cash that waiting orders will pay, and no more.

V44-F40. A book settling several currencies pays each fill from the cash of its own
(ACC-017), so a purchase has to leave what the orders already working will pay in it.
Until v4.4 an order that pays nothing when it fills was counted as if it paid its whole
value. One contract of a future waiting on a limit held back its notional, and a
purchase the euros at hand could pay for many times over was refused; a
non-deliverable forward, which exchanges nothing before its fixing, did the same.

V44-F38. What they pay is kept by asset from one purchase to the next, and only the
assets something was written for since are read again. Until v4.4 every purchase went
through every order that waited.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, Side
from alphalab.execution.costs import FREE
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxLine
from alphalab.oms.order import Order
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.runtime._pipeline import payments
from alphalab.runtime._pipeline.kept import _KEPT_FROM
from alphalab.runtime._pipeline.payments import _working_payments
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineResult,
    ExecutionPipelineState,
)
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    context_factory,
    permissive_risk_limits,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_fx_booking import CALENDARS, NDF, SPOT, WED
from tests.integration.test_fx_lines import on_a_line

D = Decimal
ZERO = D("0")
GTC = TimeInForce.GTC


def _euros(symbol: str, kind: AssetType, settles: SettlementModel, unit: str) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, kind, "XFXV", "EUR", economics=InstrumentEconomics(D(unit), settles)
    )


EURO_SHARE = InstrumentRecord("EUSH", AssetType.EQUITY, "XFXV", "EUR")
BOUGHT = InstrumentRecord("EUSH2", AssetType.EQUITY, "XFXV", "EUR")
DOLLAR_SHARE = InstrumentRecord("USSH", AssetType.EQUITY, "XFXV", "USD")
FUTURE = _euros("FUT", AssetType.FUTURE, SettlementModel.FUTURES_VARIATION, "1000")
PERPETUAL = _euros("PERP", AssetType.FUTURE, SettlementModel.PERPETUAL, "10")
OPTION = _euros("OPT", AssetType.OPTION, SettlementModel.OPTION_PREMIUM, "100")
#: Euros three months forward, whose dollars are owed on a line until then.
ON_A_LINE = on_a_line(FxLine("USD", D("5000000")))
#: And one whose euros are, when they are sold.
EUROS_OWED = replace(on_a_line(FxLine("EUR", D("5000000"))), symbol="EURUSD3ME")
EVERY = (
    *(EURO_SHARE, BOUGHT, DOLLAR_SHARE, FUTURE, PERPETUAL, OPTION),
    *(SPOT, ON_A_LINE, EUROS_OWED, NDF),
)
CURRENCY = {record.asset_id: record.currency for record in EVERY}
RATES = FxRates.of(
    [FxRate("EUR", "USD", D("1.1"), WED, "test"), FxRate("USD", "EUR", D("0.9"), WED, "test")]
)


class _Deals(BaseStrategy):
    """On each quote, the order a script has for its instrument, if any is left."""

    def __init__(self, script: Mapping[str, tuple[str, str | None]]) -> None:
        self.script = dict(script)
        self.refused: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        wanted = self.script.pop(event.quote.asset_id, None)
        if wanted is None:
            return ()
        quantity, limit = wanted
        terms = OrderTerms.market() if limit is None else OrderTerms.limit(D(limit), GTC)
        given: dict[str, Any] = {"terms": terms, "timestamp": event.quote.timestamp}
        return (Intent("S", event.quote.asset_id, D(quantity), **given),)

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.refused.append(event.reason)
        return ()


def _started(
    strategy: BaseStrategy, *more: InstrumentRecord, euros: str = "45000"
) -> ExecutionPipelineState:
    """Two million dollars, 50,000 of them changed for ``euros``."""

    base = pipeline_config(
        "S",
        D("2000000"),
        ExecutionSimulator(cost_model=FREE),
        permissive_risk_limits(D("100000000")),
    )
    ample = D("100000000")
    config = replace(
        base,
        budget=replace(
            base.budget.in_currency("USD"),
            global_capital=ample,
            maximum_exposure=ample,
            strategy_budgets={"S": ample},
        ),
        instruments=registry_of(*EVERY, *more),
        calendars=CALENDARS,
        also_settles=frozenset({"EUR"}),
    )
    state = ExecutionPipeline.initialize(config, running_strategy_state("S", strategy), 1.0)
    dollars = D(euros) / D("0.9")
    state, _ = ExecutionPipeline.convert_cash(state, dollars, "USD", "EUR", RATES, WED)
    assert state.portfolio.cash.balance("EUR") == D(euros)
    return state


def _quoted(
    state: ExecutionPipelineState, record: InstrumentRecord, mid: str, at: float = WED
) -> ExecutionPipelineResult:
    observed = replace(quote(record.asset_id, at, D(mid)), currency=record.currency)
    return ExecutionPipeline.process_quote(state, observed, context_factory, rates=RATES)


#: An order, what its instrument trades at when it is placed, and what it pays in euros
#: and in dollars now -- and in each counting what is owed on a line.
WAITING = {
    "a share bought": (EURO_SHARE, "10", "100", "90", ("900", "0", "900", "0")),
    "a share sold": (EURO_SHARE, "-10", "100", "110", ("0", "0", "0", "0")),
    "a dollar share bought": (DOLLAR_SHARE, "10", "100", "90", ("0", "900", "0", "900")),
    "an option bought": (OPTION, "3", "2", "1.50", ("450", "0", "450", "0")),
    "a future bought": (FUTURE, "2", "100", "90", ("0", "0", "0", "0")),
    "a future sold": (FUTURE, "-2", "100", "110", ("0", "0", "0", "0")),
    "a perpetual bought": (PERPETUAL, "5", "100", "90", ("0", "0", "0", "0")),
    "euros bought": (SPOT, "1000", "1.1", "1.05", ("0", "1050", "0", "1050")),
    "euros sold": (SPOT, "-1000", "1.1", "1.15", ("1000", "0", "1000", "0")),
    "euros bought on a line": (ON_A_LINE, "1000", "1.1", "1.05", ("0", "0", "0", "1050")),
    "euros sold forward": (ON_A_LINE, "-1000", "1.1", "1.15", ("1000", "0", "1000", "0")),
    "dollars bought forward for euros on a line": (
        EUROS_OWED,
        "-1000",
        "1.1",
        "1.15",
        ("0", "0", "1000", "0"),
    ),
    "euros bought forward, a line in euros": (
        EUROS_OWED,
        "1000",
        "1.1",
        "1.05",
        ("0", "1050", "0", "1050"),
    ),
    "an NDF bought": (NDF, "1000", "1.1", "1.05", ("0", "0", "0", "0")),
    "an NDF sold": (NDF, "-1000", "1.1", "1.15", ("0", "0", "0", "0")),
}


@pytest.mark.parametrize("kept_from", [1, 10**9], ids=["kept", "by a pass"])
@pytest.mark.parametrize("waiting", WAITING.values(), ids=WAITING)
def test_what_an_order_pays_when_it_fills(
    waiting: tuple[InstrumentRecord, str, str, str, tuple[str, str, str, str]],
    kept_from: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(payments, "_KEPT_FROM", kept_from)
    record, quantity, mid, limit, (euros, dollars, euros_owed, dollars_owed) = waiting
    state = _quoted(_started(_Deals({record.asset_id: (quantity, limit)})), record, mid).state
    assert len(state.oms.active_orders) == 1
    assert _working_payments(state, "EUR", owed=False) == D(euros)
    assert _working_payments(state, "EUR", owed=True) == D(euros_owed)
    assert _working_payments(state, "USD", owed=False) == D(dollars)
    assert _working_payments(state, "USD", owed=True) == D(dollars_owed)
    assert _working_payments(state, "GBP", owed=True) == 0


@pytest.mark.parametrize("waiting", WAITING.values(), ids=WAITING)
def test_a_purchase_may_spend_all_but_what_waits(
    waiting: tuple[InstrumentRecord, str, str, str, tuple[str, str, str, str]],
) -> None:
    """At 1.00 a share: every euro the waiting order leaves buys one, and not one more."""

    record, quantity, mid, limit, (euros, *_) = waiting
    left = D("45000") - D(euros)
    for shares, filled in ((left, True), (left + 1, False)):
        strategy = _Deals(
            {record.asset_id: (quantity, limit), BOUGHT.asset_id: (str(shares), None)}
        )
        state = _quoted(_started(strategy), record, mid).state
        result = _quoted(state, BOUGHT, "1")
        assert bool(result.fills) is filled, strategy.refused
        if not filled:
            assert f"the book can pay {left}" in strategy.refused[-1]


def test_an_order_filled_or_cancelled_is_left_nothing() -> None:
    script = {
        EURO_SHARE.asset_id: ("10", "90"),
        SPOT.asset_id: ("-1000", "1.15"),
    }
    state = _quoted(_quoted(_started(_Deals(script)), EURO_SHARE, "100").state, SPOT, "1.1").state
    assert _working_payments(state, "EUR", owed=False) == 1900
    state = _quoted(state, EURO_SHARE, "89").state
    assert _working_payments(state, "EUR", owed=False) == 1000
    state = _quoted(state, SPOT, "1.16").state
    assert _working_payments(state, "EUR", owed=False) == 0 and not state.oms.active_orders


# --------------------------------------------------------------------------- #
# Kept from one purchase to the next
# --------------------------------------------------------------------------- #


class _Anything(BaseStrategy):
    """On each quote, an order either way: at the market, near it or far; or one cancelled.

    With ``named``, many of them alternatives to each other (ADR-0099).
    """

    def __init__(self, named: bool = False) -> None:
        self.named = named

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        observed = event.quote
        rng = random.Random(f"{observed.timestamp}:{observed.asset_id}")
        given: dict[str, Any] = {"timestamp": observed.timestamp}
        if rng.random() < 0.1:
            return (Intent("S", observed.asset_id, ZERO, kind=IntentKind.CANCEL, **given),)
        away = 1 + D(rng.choice([-20, -10, -5, 0, 5, 10])) / 100
        name = random.Random(observed.timestamp).choice(["x", "x", None]) if self.named else None
        terms = OrderTerms.limit((observed.bid * away).quantize(D("0.0001")), GTC, one_of=name)
        quantity = D(rng.choice([-40, -15, -1, 1, 15, 40]))
        return (Intent("S", observed.asset_id, quantity, terms=terms, **given),)


def _written_out(state: ExecutionPipelineState, order: Order) -> dict[tuple[str, bool], Decimal]:
    """What ``order`` pays by :data:`WAITING`'s table, by currency and whether owed counts."""

    asset_id, buying = order.asset_id, order.side is Side.BUY
    limit = order.limit_price or state.market_prices[asset_id]
    left = order.remaining_quantity
    if asset_id in (SPOT.asset_id, ON_A_LINE.asset_id, EUROS_OWED.asset_id):
        paid, amount = ("USD", left * limit) if buying else ("EUR", left)
        owed_later = asset_id == (ON_A_LINE if buying else EUROS_OWED).asset_id
        return {(paid, owed): amount for owed in ((True,) if owed_later else (True, False))}
    unit = {
        EURO_SHARE.asset_id: 1,
        BOUGHT.asset_id: 1,
        DOLLAR_SHARE.asset_id: 1,
        OPTION.asset_id: 100,
    }
    if not buying or asset_id not in unit:
        return {}
    pays_in = CURRENCY[asset_id]
    return dict.fromkeys(((pays_in, False), (pays_in, True)), left * limit * unit[asset_id])


@pytest.mark.parametrize(
    ("seed", "named", "kept_from"),
    [(seed, named, 1) for named in (False, True) for seed in range(3)] + [(3, True, 10**9)],
)
def test_what_is_kept_is_what_every_order_pays(
    seed: int, named: bool, kept_from: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """And of a set of alternatives, what the dearest of them pays; and by a pass alike."""

    monkeypatch.setattr(payments, "_KEPT_FROM", kept_from)
    rng, counted = random.Random(seed), Counter[str]()
    state = _started(_Anything(named), euros="450000")
    mids = {record.asset_id: 1.1 if "EURUSD" in record.symbol else 20.0 for record in EVERY}
    for step in range(260):
        record = rng.choice(EVERY)
        mids[record.asset_id] *= 1 + rng.randrange(-60, 61) / 1000
        result = _quoted(state, record, f"{mids[record.asset_id]:.4f}", WED + step)
        state = result.state
        counted["filled"] += len(result.fills)
        orders = [state.oms.orders.find(each) for each in state.oms.active_orders]
        counted["working"] += len(orders)
        sets: dict[tuple[str, Any], set[Any]] = {}
        for order in orders:
            if "one_of" in order.metadata:
                of = (order.asset_id, order.metadata["one_of"])
                sets.setdefault(of, set()).add(order.order_id)
        one_set = max(sets.values(), key=len, default=set())
        counted["sets"] += len(one_set) > 1
        for currency in ("EUR", "USD"):
            for owed in (True, False):
                for aside in (frozenset[Any](), frozenset(one_set)):
                    paid: dict[Any, Decimal] = {}
                    for order in orders:
                        pays = _written_out(state, order).get((currency, owed))
                        if pays is not None and order.order_id not in aside:
                            name = order.metadata.get("one_of")
                            whose: Any = order.order_id if name is None else name
                            of = (order.asset_id, whose)
                            paid[of] = max(paid.get(of, ZERO), pays)
                    total = ZERO
                    for pays in paid.values():
                        total = ACCOUNTING_CONTEXT.add(total, pays)
                    where = next((asset for asset, _ in sets if sets[asset, _] == one_set), "")
                    found = _working_payments(
                        state, currency, owed=owed, asset_id=where, aside=aside
                    )
                    assert found == total, (currency, owed, aside)
                counted[f"{currency} {owed}"] += total > 0
    assert (counted["sets"] > 100) is named
    assert counted["filled"] > 40 and counted["working"] > (1000 if named else 3000)
    assert min(counted[f"{c} {o}"] for c in ("EUR", "USD") for o in (True, False)) > 100


@pytest.mark.parametrize("names", [40, 160])
def test_a_purchase_reads_what_was_placed_since_the_last(
    names: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pass for each would read half their square."""

    read = Counter[str]()
    payment_of = payments._payment_of

    def counted(state: ExecutionPipelineState, order: Order) -> Any:
        read[order.asset_id] += 1
        return payment_of(state, order)

    monkeypatch.setattr(payments, "_payment_of", counted)
    records = [
        InstrumentRecord(f"W{i}", AssetType.EQUITY, "XFXV", "EUR" if i % 2 else "USD")
        for i in range(names)
    ]
    state = _started(_Deals({record.asset_id: ("1", "90") for record in records}), *records)
    for step, record in enumerate(records):
        state = _quoted(state, record, "100", WED + step).state
    assert len(state.oms.active_orders) == names
    # The first few go through those before them; then each is read once.
    assert read.total() == _KEPT_FROM * (_KEPT_FROM - 1) // 2 + names - 1
