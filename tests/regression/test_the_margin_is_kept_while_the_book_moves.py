"""The margin a book requires is kept while it moves, and is what a pass over it gives.

V44-F38. Whether the account is below its maintenance requirement is asked at every
record, and whether it can carry an order at each one that grows a position. Until v4.4
both went through every instrument declaring margin: a book of five hundred of them took
sixteen thousand calls to hear one quote, and sixty-three thousand to place one order.
What each position requires is now kept beside the positions, and what each asset's
working orders would add beside the prices, and only what was written since is read
again (``alphalab/runtime/_pipeline/kept.py``).

The oracle is :func:`~alphalab.runtime.execution_pipeline.margin_position`, which still
goes through them all, and the sum of the working orders' growth written out here. A
random book on margin -- long, short and futures, in dollars and in euros whose rate
moves, with haircuts, units bought and not yet delivered, calls and liquidations -- is
held to both at every question the run asks.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, Side
from alphalab.execution.costs import FREE
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model
from alphalab.persistence import serialize
from alphalab.portfolio import DeliveryConvention
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates, MissingRateError
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import MarginLimit
from alphalab.runtime._pipeline import fx_margin, margin, margin_calls, routing
from alphalab.runtime._pipeline.kept import _KEPT_FROM
from alphalab.runtime._pipeline.margin import _Standing
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineState,
    margin_position,
)
from alphalab.runtime.snapshot import capture
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_delayed_deliveries as deliveries
from tests.integration import test_fx_margin_in_a_run as forwards
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    permissive_risk_limits,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_fx_booking import FORWARD, WED

D = Decimal
ZERO = D("0")


def _terms(initial: str, maintenance: str, **more: Any) -> MarginTerms:
    return MarginTerms(MarginBasis.VALUE_RATE, D(initial), D(maintenance), **more)


def _share(symbol: str, currency: str, terms: MarginTerms | None) -> InstrumentRecord:
    return InstrumentRecord(symbol, AssetType.EQUITY, "XNYS", currency, margin=terms)


def _future(symbol: str, currency: str, initial: str) -> InstrumentRecord:
    return InstrumentRecord(
        symbol,
        AssetType.FUTURE,
        "XEUR",
        currency,
        economics=InstrumentEconomics(D("5"), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(initial), D("80.125"), priority=2),
    )


ON_MARGIN = _terms("0.5", "0.45", purchase_on_margin=True)
CUT = _terms("0.5", "0.4", haircut=D("0.15"), purchase_on_margin=True)
RECORDS = (
    *(_share(f"U{i}", "USD", ON_MARGIN) for i in range(4)),
    *(_share(f"H{i}", "USD", CUT) for i in range(3)),
    *(_share(f"E{i}", "EUR", CUT) for i in range(3)),
    _future("FD", "USD", "150"),
    _future("FE", "EUR", "120.5"),
    _share("PLAIN", "USD", None),
)
CURRENCY = {record.asset_id: record.currency for record in RECORDS}


def _rates(rate: str, as_of: float) -> FxRates:
    there = D(rate)
    back = (1 / there).quantize(D("0.000001"))
    return FxRates.of(
        [FxRate("EUR", "USD", there, as_of, "T"), FxRate("USD", "EUR", back, as_of, "T")]
    )


def _way(asset_id: str) -> int:
    """The way a :class:`_Levered` leans in an asset: 1 to hold it, -1 to be short of it."""

    return 1 if int(asset_id[:2], 16) % 2 else -1


class _Levered(BaseStrategy):
    """On most quotes an order either way, some resting; larger the way it already leans.

    With ``named``, those that rest are alternatives to each other.
    """

    def __init__(self, seed: int, named: bool = False) -> None:
        self.seed, self.named = seed, named

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        observed = event.quote
        rng = random.Random(f"{self.seed}:{observed.timestamp}:{observed.asset_id}")
        given: dict[str, Any] = {"timestamp": observed.timestamp}
        choice = rng.random()
        if choice < 0.05:
            return (Intent("S", observed.asset_id, ZERO, kind=IntentKind.CANCEL, **given),)
        if choice < 0.5:
            away = D(rng.choice(["-8", "-3.5", "3.25", "7"]))
            name = "x" if self.named else None
            given["terms"] = OrderTerms.limit(observed.bid + away, TimeInForce.GTC, one_of=name)
        elif choice > 0.9:
            return ()
        size = D(rng.choice([10, 25, 60, -10, -20]) * _way(observed.asset_id))
        return (Intent("S", observed.asset_id, size, **given),)


def _started(
    strategy: BaseStrategy,
    *,
    cash: str,
    euros: str,
    records: Iterable[InstrumentRecord] = RECORDS,
    model: bool = False,
) -> ExecutionPipelineState:
    limits = replace(permissive_risk_limits(), margin=MarginLimit(D("100")))
    base = pipeline_config("S", D(cash), ExecutionSimulator(cost_model=FREE), limits)
    wide = D("100000000")
    instruments = registry_of(*records)
    if model:
        instruments = declare_margin_model(instruments, PerPositionMargin())
    config = replace(
        base,
        also_settles=frozenset({"EUR"}),
        budget=replace(
            base.budget.in_currency("USD"),
            global_capital=wide,
            maximum_exposure=wide,
            strategy_budgets={"S": wide},
        ),
        instruments=instruments,
    )
    state = ExecutionPipeline.initialize(config, running_strategy_state("S", strategy), 1.0)
    if D(euros):
        state, _ = ExecutionPipeline.convert_cash(
            state, D(euros), "USD", "EUR", _rates("1.1", 1.0), 1.5
        )
    return state


def _grown_by_a_pass(
    state: ExecutionPipelineState, rates: FxRates, at: float, aside: Any
) -> Decimal:
    """The initial requirement of what the working orders add, order by order, written out.

    Those ``aside`` are left out, and of a set of alternatives the largest each way is
    counted (ADR-0099).
    """

    total = ZERO
    for record in RECORDS:
        terms, price = record.margin, state.market_prices.get(record.asset_id)
        if terms is None or price is None:
            continue
        rate = D(1) if record.currency == "USD" else rates.rate_at("EUR", "USD", at).rate
        position = state.portfolio.positions.get(record.asset_id)
        held = ZERO if position is None else position.quantity
        most: dict[Any, tuple[Side, Decimal]] = {}
        for order_id in state.oms.working_orders_for(record.asset_id):
            order = state.oms.orders.find(order_id)
            name = order.metadata.get("one_of")
            key = order_id if name is None else (name, order.side)
            if order_id not in aside and order.remaining_quantity > most.get(key, (0, ZERO))[1]:
                most[key] = (order.side, order.remaining_quantity)
        for side, left in most.values():
            after = held + (left if side is Side.BUY else -left)
            grown = abs(after) if held * after < 0 else max(ZERO, abs(after) - abs(held))
            if not grown:
                continue
            if terms.basis is MarginBasis.VALUE_RATE:
                each = price * rate * terms.initial
            else:
                each = (terms.initial * rate).quantize(D("0.01"))
            total = ACCOUNTING_CONTEXT.add(total, ACCOUNTING_CONTEXT.multiply(grown, each))
    return total


class _Compared:
    """What a run is told of its margin, held to a pass over the book each time."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.counted: Counter[str] = Counter()
        self.standing, self.grown = margin._margin_standing, margin._growth_required
        for asker in (margin, margin_calls, routing):
            monkeypatch.setattr(asker, "_margin_standing", self._standing)
        monkeypatch.setattr(margin, "_growth_required", self._grown)

    def _standing(self, state: ExecutionPipelineState, rates: FxRates, at: float) -> Any:
        found, passed = self.standing(state, rates, at), margin_position(state, rates, at)
        self.counted["kept" if isinstance(found, _Standing) else type(found).__name__] += 1
        if found is None or passed is None:
            assert found is passed
            return found
        for name in ("equity", "initial", "maintenance"):
            assert repr(getattr(found, name)) == repr(getattr(passed, name)), name
        self.counted["below"] += found.equity < found.maintenance
        return found

    def _grown(self, state: ExecutionPipelineState, *rest: Any, **request: Any) -> Decimal:
        found = self.grown(state, *rest, **request)
        rates, at = rest[-2:]
        assert found == _grown_by_a_pass(state, rates, at, request["aside"])
        self.counted["judged without its own set"] += bool(request["aside"])
        self.counted["growth"] += 1
        self.counted["growth of something"] += found > 0
        return found


def _play(
    seed: int, against: float, records: int = 300, named: bool = False
) -> tuple[Any, Counter[str]]:
    """Quotes at random and a rate that moves now and then, the prices going ``against`` it."""

    state = _started(_Levered(seed, named), cash="30000", euros="9000")
    rng = random.Random(seed)

    mids, rate, seen = dict.fromkeys(CURRENCY, 100.0), "1.1", Counter[str]()
    for step in range(records):
        if rng.random() < 0.1:
            rate = rng.choice(["1.05", "1.0825", "1.1", "1.12375"])
        asset_id = rng.choice(RECORDS).asset_id
        mids[asset_id] *= 1 + rng.randrange(-70, 71) / 1000 - against * _way(asset_id)
        at, mid = 10.0 + step, D(f"{mids[asset_id]:.2f}")
        observed = replace(quote(asset_id, at, mid), currency=CURRENCY[asset_id])
        result = ExecutionPipeline.process_quote(
            state, observed, context_factory, rates=_rates(rate, at)
        )
        seen["filled"] += len(result.fills)
        state = result.state
    seen["called"] = sum(isinstance(each, MarginCall) for each in state.risk.events)
    seen["held"] = sum(1 for each in state.portfolio.positions.values() if each.quantity)
    return state, seen


# --------------------------------------------------------------------------- #
# The same figures
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("named", [False, True], ids=["each alone", "alternatives"])
@pytest.mark.parametrize("seed", range(5))
def test_a_margined_book_is_asked_what_a_pass_over_it_says(
    seed: int, named: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    compared = _Compared(monkeypatch)
    _, seen = _play(seed, against=0.0, named=named)
    counted = compared.counted
    assert (counted["judged without its own set"] > 10) is named
    assert counted["kept"] > 300 and counted["growth of something"] > 20
    assert counted["MarginPosition"] == 0 and counted["NoneType"] < 30
    assert seen["filled"] > 60 and seen["held"] > 6


def test_a_book_that_is_called_and_liquidated_is_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prices against it: it is below its maintenance requirement again and again.

    And is met each time. Until v4.4's release one of these books was called seventy times
    for a liquidation its own limits refused, beside what it had resting (V44-F54).
    """

    compared, seen = _Compared(monkeypatch), Counter[str]()
    for seed in range(1, 6):
        state, counted = _play(seed, against=0.03)
        seen += counted
        assert all(e.orders for e in state.risk.events if isinstance(e, MarginCall)), seed
    assert compared.counted["below"] >= seen["called"] > 10
    assert compared.counted["kept"] > 800 and compared.counted["MarginPosition"] == 0


def test_reading_all_of_it_leaves_the_same_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every decision, call, identifier and event of the run, with nothing kept and with it."""

    for seed, against in ((0, 0.0), (1, 0.03), (4, 0.03)):
        captured = []
        for kept_from in (1, 10**9):
            monkeypatch.setattr(margin, "_KEPT_FROM", kept_from)
            with id_scope(38):
                state, seen = _play(seed, against)
            captured.append(serialize(capture(state)))
        assert captured[0] == captured[1] and bool(seen["called"]) is bool(against)


# --------------------------------------------------------------------------- #
# What is read
# --------------------------------------------------------------------------- #


def _counting(
    monkeypatch: pytest.MonkeyPatch, module: Any, name: str
) -> Callable[[], dict[str, int]]:
    """What ``name`` was asked for since last asked, by its last argument."""

    asked, called = Counter[str](), getattr(module, name)

    def counting(*args: Any, **more: Any) -> Any:
        asked[args[-1] if isinstance(args[-1], str) else args[1]] += 1
        return called(*args, **more)

    monkeypatch.setattr(module, name, counting)

    def since() -> dict[str, int]:
        counted = dict(asked)
        asked.clear()
        return counted

    return since


def _holding_each(records: Iterable[InstrumentRecord] = RECORDS, **more: Any) -> Any:
    """Ten bought of each at 100, on a book that can carry it."""

    records = tuple(records)
    plan = {10.0 + step: D(10) for step in range(len(records))}

    class Buys(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            at = event.quote.timestamp
            if at not in plan:
                return ()
            return (Intent("S", event.quote.asset_id, plan[at], timestamp=at),)

    state = _started(Buys(), cash="10000000", euros="1000000", records=records, **more)
    for step, record in enumerate(records):
        state = _quoted(state, record, 10.0 + step)
    held = [state.portfolio.positions[each.asset_id].quantity for each in records]
    assert held == [D(10)] * len(records)
    return state


def _quoted(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    at: float,
    mid: str = "100",
    rate: str = "1.1",
) -> ExecutionPipelineState:
    observed = replace(quote(record.asset_id, at, D(mid)), currency=record.currency)
    rates = _rates(rate, at)
    return ExecutionPipeline.process_quote(state, observed, context_factory, rates=rates).state


def test_a_record_reads_the_position_it_marked(monkeypatch: pytest.MonkeyPatch) -> None:
    state = _holding_each()
    asked = _counting(monkeypatch, margin, "_required_in")
    dollars, euros = RECORDS[0], next(each for each in RECORDS if each.symbol == "E0")

    state = _quoted(state, dollars, 100.0, "101")
    assert asked() == {dollars.asset_id: 1}
    state = _quoted(state, RECORDS[-1], 101.0, "99")
    assert asked() == {}, "it declares no margin"
    state = _quoted(state, euros, 102.0, "102")
    assert asked() == {euros.asset_id: 1}
    in_euros = {each.asset_id for each in RECORDS if each.margin and each.currency == "EUR"}
    state = _quoted(state, dollars, 103.0, "101", rate="1.2")
    assert asked() == dict.fromkeys({dollars.asset_id, *in_euros}, 1), "and what is in euros"
    _quoted(state, dollars, 104.0, "100.5", rate="1.2")
    assert asked() == {dollars.asset_id: 1}


def test_an_order_reads_the_growth_of_what_was_ordered_since(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = 40
    records = [_share(f"W{i}", "EUR" if i % 2 else "USD", ON_MARGIN) for i in range(names)]
    plan = {10.0 + step: D(5) for step in range(names)}

    class Rests(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            at = event.quote.timestamp
            terms = OrderTerms.limit(D(90), TimeInForce.GTC)
            return (Intent("S", event.quote.asset_id, plan[at], terms=terms, timestamp=at),)

    asked = _counting(monkeypatch, margin, "_growth_in")
    state = _started(Rests(), cash="10000000", euros="1000000", records=records)
    for step, record in enumerate(records):
        state = _quoted(state, record, 10.0 + step)
    assert len(state.oms.active_orders) == names
    assert sum(asked().values()) == _KEPT_FROM * (_KEPT_FROM - 1) // 2 + names - 1


# --------------------------------------------------------------------------- #
# What leaves it to a pass
# --------------------------------------------------------------------------- #


def test_a_declared_margin_model_is_given_every_position() -> None:
    """Its requirement is of the book as a whole (FUT-019), which no sum by asset is."""

    state = _holding_each(model=True)
    found = margin._margin_standing(state, _rates("1.1", 100.0), 100.0)
    assert found == margin_position(state, _rates("1.1", 100.0), 100.0)
    assert found is not None and not isinstance(found, _Standing)
    assert len(found.holdings) == len(RECORDS) - 1


def test_a_book_of_few_margined_instruments_is_read_whole() -> None:
    state, rates = _holding_each(RECORDS[: _KEPT_FROM - 1]), _rates("1.1", 100.0)
    assert margin._margin_standing(state, rates, 100.0) == margin_position(state, rates, 100.0)
    one_more = _holding_each(RECORDS[:_KEPT_FROM])
    found = margin._margin_standing(one_more, rates, 100.0)
    assert isinstance(found, _Standing)


def test_a_missing_rate_is_refused_as_a_pass_refuses_it() -> None:
    state = _holding_each()
    said = []
    for ask in (margin._margin_standing, margin_position):
        with pytest.raises(MissingRateError) as refused:
            ask(state, NO_RATES, 100.0)
        said.append(str(refused.value))
    assert said[0] == said[1] and "EUR/USD" in said[0]


def test_a_book_holding_nothing_margined_has_no_margin() -> None:
    plain = ScriptedStrategy("S", RECORDS[-1].asset_id, {5.0: D(3)})
    state = _started(plain, cash="60000", euros="20000")
    state = _quoted(state, RECORDS[-1], 5.0)
    assert state.portfolio.positions[RECORDS[-1].asset_id].quantity == 3
    assert margin._margin_standing(state, _rates("1.1", 9.0), 9.0) is None


def test_an_earlier_book_requires_what_it_required() -> None:
    """Asked after a later one, and gone on from another way."""

    rates = _rates("1.1", 200.0)
    before = _holding_each()
    said = margin._margin_standing(before, rates, 200.0)
    assert isinstance(said, _Standing)
    later = _quoted(before, RECORDS[0], 100.0, "200")
    beside = _quoted(before, RECORDS[1], 100.0, "150")
    for state in (later, before, beside, later):
        found, passed = (
            margin._margin_standing(state, rates, 200.0),
            margin_position(state, rates, 200.0),
        )
        assert found is not None and passed is not None
        assert (found.equity, found.initial, found.maintenance) == (
            passed.equity,
            passed.initial,
            passed.maintenance,
        )
    assert margin._margin_standing(before, rates, 200.0) == said


def test_an_account_that_rounds_to_other_places_is_read_again() -> None:
    """Money converted into a currency ISO 4217 does not list, kept to the places declared."""

    state = _holding_each()
    into = {"USD": "1.0001", "EUR": "1.123456"}
    rates = FxRates.of(
        [FxRate(currency, "USDX", D(rate), 100.0, "T") for currency, rate in into.items()],
        currency_units=CurrencyUnits({"USDX": 2}),
    )
    said = []
    for places in (2, 0, 2):
        units = CurrencyUnits({"USDX": places})
        account = replace(state.portfolio.account, base_currency="USDX", currency_units=units)
        state = evolve(state, portfolio=evolve(state.portfolio, account=account))
        found, passed = (
            margin._margin_standing(state, rates, 100.0),
            margin_position(state, rates, 100.0),
        )
        assert isinstance(found, _Standing) and passed is not None
        assert (found.initial, found.maintenance) == (passed.initial, passed.maintenance)
        said.append(found.initial)
    assert said[0] == said[2] != said[1]


@pytest.mark.parametrize("collateral", [True, False])
def test_units_an_exchange_owes_are_no_collateral_until_they_arrive(collateral: bool) -> None:
    """Fifty at 100, held since the exchange at 3.0 and delivered at 5.0 (FUT-037)."""

    owed = replace(deliveries.NEW, margin=ON_MARGIN)
    others = [_share(f"D{i}", "USD", ON_MARGIN) for i in range(_KEPT_FROM)]
    result = deliveries.run(
        deliveries.delivered(convention=DeliveryConvention(collateral=collateral)),
        plan={(4.0, deliveries.OLD.asset_id): ZERO},
        records=(deliveries.OLD, owed, *others),
    )
    equities = []
    for at in (4.0, 5.5):
        found, passed = (
            margin._margin_standing(result.state, NO_RATES, at),
            margin_position(result.state, NO_RATES, at),
        )
        assert isinstance(found, _Standing) and passed is not None
        assert tuple(found) == (passed.equity, passed.initial, passed.maintenance)
        equities.append(found.equity)
    assert equities[1] - equities[0] == (0 if collateral else 5000)


# --------------------------------------------------------------------------- #
# The forwards an agreement covers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("waiting", [10, 80])
def test_a_deal_on_margin_looks_for_the_forwards_that_wait(
    waiting: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Among the pairs declared: what waits in shares beside it is not gone through."""

    shares = [InstrumentRecord(f"W{i}", AssetType.EQUITY, "XFXV", "USD") for i in range(waiting)]
    limit = OrderTerms.limit(D("1.05"), TimeInForce.GTC)

    class Rests(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            given: dict[str, Any] = {"terms": limit, "timestamp": event.quote.timestamp}
            return (Intent("S", event.quote.asset_id, D(1000), **given),)

    run = forwards.config("50000000", FORWARD, forwards.OCTOBER, *shares)
    state = ExecutionPipeline.initialize(run.pipeline, running_strategy_state("S", Rests()), 1.0)
    rates = _rates("1.1", WED)
    for step, record in enumerate((FORWARD, *shares)):
        priced = quote(record.asset_id, WED + step, D("1.1"))
        state = ExecutionPipeline.process_quote(state, priced, context_factory, rates=rates).state
    assert len(state.oms.active_orders) == waiting + 1

    asked = _counting(monkeypatch, fx_margin, "_margined_forward")
    found = fx_margin._working_under(state, forwards.AGREED, WED + waiting)
    assert found == {("EUR", "USD", None): (D(1000), ZERO)}
    assert asked() == {FORWARD.asset_id: 1}, "and nothing waits in October's"
