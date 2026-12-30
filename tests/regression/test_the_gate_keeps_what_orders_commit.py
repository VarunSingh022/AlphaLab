"""The risk gate keeps what the working orders commit, and judges as a pass over them does.

V44-F38. The gate counts every order already working when it judges another. Until
v4.4 it valued each of them again every time, so a daily rebalance whose orders wait
for the next open cost the square of the names in it: 919 microseconds an order at
250 names, 3,219 at 1,000. It now keeps what each asset's orders commit, with the sums
over them, and reads again only the assets something was written for since
(``alphalab/runtime/_pipeline/commitments.py``; ``kept.py`` says how). A book in several
currencies keeps what its positions come to in each bucket a limit bounds the same way,
where an order under a sector limit converted and added up its whole sector.

The oracle is the pass, which is still made below a few working orders. Every order of
a random book -- two currencies whose rate moves, purchases on margin, a margined
future quoted in the other currency, limits on sectors, orders that rest, fill, are
cancelled or are withdrawn by a split -- is judged both ways, and every figure must
be the same number written the same way. So it must where some are alternatives to each
other (v4.4, ADR-0099): each set counts once, and an order is judged without its own.
"""

from __future__ import annotations

import copy
import decimal
import pickle
import random
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_scope
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.common.persistent_map import PersistentMap, kept_since
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, OrderStatus, Side
from alphalab.core.order_request import OrderRequest
from alphalab.execution.costs import FREE
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument import SECTOR, InstrumentRecord
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.oms.ids import OrderId
from alphalab.oms.state import OMSState
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import Split
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates, MissingRateError
from alphalab.risk import ClassificationLimit, projection
from alphalab.risk.decision import RiskDecision
from alphalab.risk.projection import WorkingExposure, committed_by
from alphalab.runtime._pipeline import commitments, packing, risk_checks
from alphalab.runtime._pipeline import kept as keeping
from alphalab.runtime._pipeline.commitments import _KeptExposures
from alphalab.runtime._pipeline.kept import _KEPT_FROM, _Sum
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio, _ValuesInBase
from alphalab.runtime._pipeline.values import _committed_value
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.runtime.snapshot import RuntimeObjects, capture, from_primitives, restore
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    permissive_risk_limits,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
ZERO = D("0")
ON_MARGIN = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.4"), purchase_on_margin=True)
PER_CONTRACT = MarginTerms(MarginBasis.PER_CONTRACT, D("150"), D("100"))
FUTURE = InstrumentRecord(
    "FE",
    AssetType.FUTURE,
    "XEUR",
    "EUR",
    economics=InstrumentEconomics(D("5"), SettlementModel.FUTURES_VARIATION),
    margin=PER_CONTRACT,
)
RECORDS = (
    *(
        InstrumentRecord(f"U{i}", AssetType.EQUITY, "XNYS", "USD", sector=f"S{i % 2}")
        for i in range(9)
    ),
    *(
        InstrumentRecord(f"M{i}", AssetType.EQUITY, "XNYS", "USD", sector="S0", margin=ON_MARGIN)
        for i in range(2)
    ),
    *(InstrumentRecord(f"E{i}", AssetType.EQUITY, "XETR", "EUR", sector="S1") for i in range(4)),
    FUTURE,
)
CURRENCY = {record.asset_id: record.currency for record in RECORDS}
LIMITS = (ClassificationLimit(SECTOR, max_gross=D("60000")),)
GTC = TimeInForce.GTC


def _rates(rate: str, as_of: float) -> FxRates:
    """EUR in USD at ``rate`` and back, as true at ``as_of``."""

    there = D(rate)
    back = (1 / there).quantize(D("0.000001"))
    return FxRates.of(
        [FxRate("EUR", "USD", there, as_of, "T"), FxRate("USD", "EUR", back, as_of, "T")]
    )


class _Random(BaseStrategy):
    """On each quote a random order, most of them limits that rest; or one cancelled.

    With ``named``, many of them alternatives to each other, in one of two sets.
    """

    def __init__(self, seed: int, named: bool = False) -> None:
        self.seed, self.named = seed, named

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        observed = event.quote
        rng = random.Random(f"{self.seed}:{observed.timestamp}:{observed.asset_id}")
        mid, choice = observed.bid, rng.random()
        given: dict[str, Any] = {"timestamp": observed.timestamp}
        if choice < 0.06:
            return (Intent("R", observed.asset_id, ZERO, kind=IntentKind.CANCEL, **given),)
        if choice < 0.2:
            terms = OrderTerms.market()
        else:
            away = D(rng.choice(["-9", "-4.5", "-1", "0", "1.25", "6"]))
            name = random.Random(f"{self.seed}:{observed.timestamp}").choice(["x", "x", "y", None])
            terms = OrderTerms.limit(mid + away, GTC, one_of=name if self.named else None)
        target = D(rng.choice([-25, -10, -5, -1, 1, 5, 10, 25]))
        return (Intent("R", observed.asset_id, target, terms=terms, **given),)


def _started(
    strategy: BaseStrategy, euros: str | None = "400000", **changes: Any
) -> ExecutionPipelineState:
    """A book in dollars, with euros bought at that many dollars for what it trades in them."""

    base = pipeline_config("R", simulator=ExecutionSimulator(cost_model=FREE))
    config = replace(
        base,
        also_settles=frozenset({"EUR"}),
        budget=base.budget.in_currency("USD"),
        risk_limits=replace(permissive_risk_limits(), classification=LIMITS),
        instruments=registry_of(*RECORDS),
        **changes,
    )
    state = ExecutionPipeline.initialize(config, running_strategy_state("R", strategy), 1.0)
    if euros is not None:
        state, _ = ExecutionPipeline.convert_cash(
            state, D(euros), "USD", "EUR", _rates("1.1", 1.0), 1.5
        )
    return state


def _summed_by_a_pass(
    state: ExecutionPipelineState, working: Mapping[str, WorkingExposure]
) -> tuple[Decimal, Decimal, Decimal]:
    """What :func:`~alphalab.risk.projection.project` adds up of ``working``, one by one.

    Written out here rather than asked of ``committed_by``, which is what the kept sums
    are made of.
    """

    exposure = state.risk.exposure
    gross, net, growth = exposure.gross_exposure, exposure.net_exposure, ZERO
    with decimal.localcontext(ACCOUNTING_CONTEXT):
        for asset_id, pending in working.items():
            filled = exposure.asset_exposure.get(asset_id, ZERO)
            value = pending.quantity * pending.price
            gross += abs(filled + value) - abs(filled)
            net += value
            before, after = pending.position, pending.position + pending.quantity
            # Through nothing, it is all of it on the other side.
            grown = abs(after) if before * after < 0 else max(ZERO, abs(after) - abs(before))
            growth += grown * (pending.price if pending.charge is None else pending.charge)
    return gross, net, growth


def _named(order: Any) -> tuple[Any, ...]:
    """What tells an order's set from every other: itself, for one that is in none."""

    name = order.metadata.get("one_of")
    return (order.order_id,) if name is None else (order.asset_id, name)


def _worked_by_hand(state: ExecutionPipelineState, aside: Iterable[OrderId]) -> dict[str, Decimal]:
    """What is working in each asset, signed: of each set its most either way, and no more."""

    most: dict[tuple[Any, ...], Decimal] = {}
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        if order_id not in aside:
            key = (order.asset_id, order.side, *_named(order))
            most[key] = max(most.get(key, ZERO), order.remaining_quantity)
    total: dict[str, Decimal] = {}
    for (asset_id, side, *_), left in most.items():
        total[asset_id] = total.get(asset_id, ZERO) + (left if side is Side.BUY else -left)
    return total


def _paid_by_a_pass(
    state: ExecutionPipelineState,
    working: Mapping[str, WorkingExposure],
    rates: FxRates,
    at: float,
    first: bool,
    aside: Iterable[OrderId] = (),
) -> Decimal:
    """The cash the working purchases leave, one by one, as the gate reads it."""

    paid: dict[tuple[Any, ...], Decimal] = {}
    for order_id in state.oms.active_orders:
        order = state.oms.orders.find(order_id)
        if order_id in aside:
            continue
        asset_id = order.asset_id
        if order.side is not Side.BUY or asset_id not in working:
            continue
        if not commitments._pays_cash(state, asset_id):
            continue
        pending = working[asset_id]
        left = order.remaining_quantity
        if first and commitments._financed(state, asset_id, left, pending.position):
            continue
        pays = commitments._paid_by(state, order, pending, rates, at)
        paid[_named(order)] = max(paid.get(_named(order), pays), pays)
    payable = state.risk.buying_power
    for pays in paid.values():
        payable = ACCOUNTING_CONTEXT.subtract(payable, pays)
    return payable


def _bucket_by_a_pass(
    state: ExecutionPipelineState, working: Mapping[str, WorkingExposure], label: str
) -> Decimal:
    """A sector's gross with its working orders counted, one member at a time."""

    instruments, values = state.config.instruments, state.risk.exposure.asset_exposure
    assert instruments is not None
    gross = ZERO
    for member in instruments.bucket_members(SECTOR, label):
        gross = ACCOUNTING_CONTEXT.add(gross, abs(_committed_value(values, working, member)))
    return gross


class _Compared:
    """What the gate is given of the whole book, held to a pass over it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.counted: Counter[str] = Counter()
        self.working = commitments._working
        self.read = keeping._read
        monkeypatch.setattr(risk_checks, "_working", self)
        monkeypatch.setattr(keeping, "_read", self._reading)

    def _reading(self, held: Any, again: Iterable[str], read: Any, *rest: Any) -> Any:
        again = list(again)
        if read.func is commitments._committed_in:  # and not the payments or the margin
            self.counted["everything read" if held is None else "some read again"] += 1
            self.counted["assets read again"] += 0 if held is None else len(again)
        return self.read(held, again, read, *rest)

    def __call__(
        self,
        state: ExecutionPipelineState,
        rates: FxRates,
        at: float,
        *,
        asset_id: str = "",
        aside: frozenset[OrderId] = frozenset(),
    ) -> Mapping[str, WorkingExposure]:
        found = self.working(state, rates, at, asset_id=asset_id, aside=aside)
        self.counted["judged without its own set"] += bool(aside)
        by_hand = _worked_by_hand(state, aside)
        assert {key: each.quantity for key, each in found.items() if each.quantity} == {
            key: each for key, each in by_hand.items() if each and key in found
        }
        self._buckets(state, found)
        if not isinstance(found, _KeptExposures):
            self.counted["a pass"] += 1
            return found
        self.counted["kept"] += 1
        self.counted["orders"] += len(state.oms.active_orders)

        passed = commitments._working_exposure(state, rates, at, aside)
        assert [(key, repr(each)) for key, each in found.items()] == [
            (key, repr(each)) for key, each in passed.items()
        ]
        assert len(found) == len(passed)
        exposure = state.risk.exposure
        summed = found.committed(exposure.gross_exposure, exposure.net_exposure)
        assert repr(summed) == repr(_summed_by_a_pass(state, passed))
        for first in (True, False):
            payable = found.payable(state.risk.buying_power, first)
            by_a_pass = _paid_by_a_pass(state, passed, rates, at, first, aside)
            assert repr(payable) == repr(by_a_pass)
        return found

    def _buckets(
        self, state: ExecutionPipelineState, working: Mapping[str, WorkingExposure]
    ) -> None:
        instruments, values = state.config.instruments, state.risk.exposure.asset_exposure
        assert instruments is not None
        for label in ("S0", "S1"):
            kept = risk_checks._kept_bucket_gross(
                values, working, instruments, SECTOR, label, "USD"
            )
            self.counted["buckets" if kept is not None else "buckets by a pass"] += 1
            if kept is not None:
                assert repr(kept) == repr(_bucket_by_a_pass(state, working, label))


def _play(
    state: ExecutionPipelineState,
    rng: random.Random,
    start: float,
    records: int,
    seen: Counter[str],
    traded: tuple[InstrumentRecord, ...] = RECORDS,
) -> ExecutionPipelineState:
    """Quotes at random, the rate moving or published again unmoved, and now and then a split."""

    rate, true_at = "1.1", start
    for step in range(records):
        at, choice = start + step, rng.random()
        if choice < 0.1:
            rate, true_at = rng.choice(["1.05", "1.0825", "1.1", "1.12375"]), at
        elif choice < 0.2:
            true_at = at
        rates, asset_id = _rates(rate, true_at), rng.choice(traded).asset_id
        if asset_id != FUTURE.asset_id and rng.random() < 0.03:
            before = len(state.oms.active_orders)
            state = ExecutionPipeline.apply_split(state, Split(asset_id, D("2")), at, rates)
            seen["withdrawn by a split"] += before - len(state.oms.active_orders)
            continue
        mid = D(rng.randrange(9000, 11000)) / 100
        observed = replace(quote(asset_id, at, mid), currency=CURRENCY[asset_id])
        result = ExecutionPipeline.process_quote(state, observed, context_factory, rates=rates)
        seen["refused"] += sum(1 for each in result.risk_decisions if not each.approved)
        seen["filled"] += len(result.fills)
        state = result.state
    return state


@pytest.mark.parametrize("named", [False, True], ids=["each alone", "some alternatives"])
@pytest.mark.parametrize("euros", ["400000", None], ids=["in two currencies", "in one"])
@pytest.mark.parametrize("seed", range(3))
def test_every_order_is_judged_as_a_pass_judges_it(
    seed: int, euros: str | None, named: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the threshold the gate uses, through a restore and with closed orders packed."""

    compared, seen = _Compared(monkeypatch), Counter[str]()
    monkeypatch.setattr(packing, "_PACK_AFTER", 25)
    strategy, rng = _Random(seed, named), random.Random(seed)
    state = _started(strategy, euros)
    traded = RECORDS if euros else tuple(each for each in RECORDS if each.currency == "USD")
    for leg in range(8):
        state = _play(state, rng, 10.0 + 60 * leg, 60, seen, traded)
        state = packing.packed(state)
        if leg == 4:
            restored = restore(
                from_primitives(deserialize(serialize(capture(state)))),
                RuntimeObjects(
                    sizing_model=state.config.sizing_model,
                    simulator=state.config.simulator,
                    strategies={"R": strategy},
                    instruments=state.config.instruments,
                ),
            )
            assert restored == state
            state = restored

    counted = compared.counted
    assert packing.packed_so_far(state)[0] > 200
    assert counted["kept"] > 150 and counted["orders"] > (8 if named else 10) * counted["kept"]
    assert counted["some read again"] > 10 * counted["everything read"] > 0
    # In two currencies a sector is added up again whenever the rate has moved.
    assert counted["buckets"] > 5 * counted["buckets by a pass"]
    assert (counted["buckets by a pass"] > 20) is bool(euros)
    assert seen["filled"] > 200 and seen["withdrawn by a split"] > (2 if named else 5)
    assert (counted["judged without its own set"] > 25) is named


@pytest.mark.parametrize("named", [False, True], ids=["each alone", "some alternatives"])
def test_judging_by_a_pass_leaves_the_same_run(
    named: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every decision, identifier and event of the run, with nothing kept and with it."""

    captured = []
    for kept_from in (1, 10**9):
        monkeypatch.setattr(commitments, "_KEPT_FROM", kept_from)
        with id_scope(38):
            state = _play(_started(_Random(9, named)), random.Random(9), 10.0, 200, Counter())
        assert (_kept(state.market_prices, commitments._KEPT) is not None) is (kept_from == 1)
        captured.append(serialize(capture(state)))
    assert captured[0] == captured[1]


# --------------------------------------------------------------------------- #
# What is read again, and when everything is
# --------------------------------------------------------------------------- #


class _Rests(BaseStrategy):
    """On each quote, a purchase ten under it, which waits; or a sale ten over it."""

    def __init__(self, target: int = 5) -> None:
        self.target = target

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        observed = event.quote
        terms = OrderTerms.limit(observed.bid + (-10 if self.target > 0 else 10), GTC)
        given: dict[str, Any] = {"terms": terms, "timestamp": observed.timestamp}
        return (Intent("R", observed.asset_id, D(self.target), **given),)


def _resting(
    records: Iterable[InstrumentRecord] = RECORDS, start: float = 10.0
) -> ExecutionPipelineState:
    """A purchase waiting in each of ``records``, none of them filled."""

    return _quoted(_started(_Rests()), records, start)


def _quoted(
    state: ExecutionPipelineState, records: Iterable[InstrumentRecord], start: float
) -> ExecutionPipelineState:
    for step, record in enumerate(records):
        at = start + step
        observed = replace(quote(record.asset_id, at, D(100)), currency=record.currency)
        state = ExecutionPipeline.process_quote(
            state, observed, context_factory, rates=_rates("1.1", 1.0)
        ).state
    return state


def _kept(entries: Mapping[Any, Any], name: str) -> object:
    """What the gate keeps beside ``entries``, by name; ``None`` when nothing."""

    assert isinstance(entries, PersistentMap)
    return kept_since(entries, name)


def _judged(
    state: ExecutionPipelineState, rates: FxRates = NO_RATES, at: float = 900.0
) -> tuple[ExecutionPipelineState, RiskDecision]:
    """An order in the first instrument, judged on ``state`` and not placed."""

    request = OrderRequest("O-1", "R", RECORDS[0].asset_id, Side.BUY, D(3), D(100))
    risk, decision = risk_checks._risk_decision(state, request, at, rates)
    return evolve(state, risk=risk), decision


@pytest.mark.parametrize("names", [40, 160])
def test_an_order_is_judged_without_valuing_the_ones_that_wait(
    names: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One asset is read again for each order placed: a pass over them values half their square.

    Nor are they gone through to add up what they commit or what they pay.
    """

    read, passes = Counter[str](), Counter[str]()
    committed_in = commitments._committed_in

    def counted(*args: Any) -> Any:
        read[args[-1]] += 1
        return committed_in(*args)

    def one_more(name: str, called: Callable[..., Any]) -> Callable[..., Any]:
        def counting(*args: Any) -> Any:
            passes[name] += 1
            return called(*args)

        return counting

    monkeypatch.setattr(commitments, "_committed_in", counted)
    monkeypatch.setattr(projection, "committed_by", one_more("added", committed_by))
    monkeypatch.setattr(risk_checks, "_paid_by", one_more("paid", commitments._paid_by))
    records = tuple(
        InstrumentRecord(f"W{i}", AssetType.EQUITY, "XNYS", "USD", sector=f"S{i % 2}")
        for i in range(names)
    )
    state = _started(_Rests())
    state = evolve(state, config=replace(state.config, instruments=registry_of(*records)))
    state = _quoted(state, records, 10.0)
    assert len(state.oms.active_orders) == names
    assert sum(read.values()) == names - 1 and max(read.values()) == 1
    # What the first few orders took, each going through those before it.
    few = _KEPT_FROM * (_KEPT_FROM - 1) // 2
    assert passes == {"added": few, "paid": few}


def test_a_rate_that_moves_is_read_for_its_own_currency_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compared = _Compared(monkeypatch)
    state, _ = _judged(_resting(), _rates("1.1", 1.0))
    euros = sum(1 for record in RECORDS if record.currency == "EUR")

    def read_for(rates: FxRates) -> int:
        nonlocal state
        before = compared.counted["assets read again"]
        state, _ = _judged(state, rates)
        return compared.counted["assets read again"] - before

    assert read_for(_rates("1.1", 1.0)) == 0
    assert read_for(_rates("1.1", 500.0)) == 0  # published again, unmoved
    assert read_for(_rates("1.2", 600.0)) == euros
    assert read_for(_rates("1.20", 700.0)) == euros  # what it is written to is in every product
    assert compared.counted["everything read"] == 1 and compared.counted["kept"] > len(RECORDS) - 8


def test_a_position_is_read_at_the_rate_the_book_was_valued_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The book was valued at its last record's rates: an order may be judged at others."""

    compared = _Compared(monkeypatch)
    euro = next(record for record in RECORDS if record.symbol == "E0")
    state = _started(ScriptedStrategy("R", euro.asset_id, {5.0: D(30)}))
    state = _quoted(state, [euro], 5.0)
    assert state.portfolio.positions[euro.asset_id].quantity == 30
    waiting = evolve(state, strategy=running_strategy_state("R", _Rests()))
    state, _ = _judged(_quoted(waiting, RECORDS, 10.0), _rates("1.1", 1.0))

    # The same book valued at another rate, and an order priced where it was.
    for rate, moved in (("1.3", True), ("1.3", False), ("1.1", True)):
        before = compared.counted["assets read again"]
        risk = _sync_risk_from_portfolio(
            state.risk, state.portfolio, state.config.instruments, _rates(rate, 1.0), as_of=850.0
        )
        state, _ = _judged(evolve(state, risk=risk), _rates("1.1", 1.0))
        assert (compared.counted["assets read again"] > before) is moved
    assert compared.counted["everything read"] == 1


@pytest.mark.parametrize("currencies", [1, 2])
def test_a_position_that_changed_alone_is_read_again(
    monkeypatch: pytest.MonkeyPatch, currencies: int
) -> None:
    """As an assignment leaves one: no order of the asset was written, and no price.

    Judged first while the risk state still holds the values of the book before it,
    which are no reading of this book and only a pass can take together with it.
    """

    compared = _Compared(monkeypatch)
    asset_id, rates = RECORDS[1].asset_id, _rates("1.1", 1.0)
    bought = _quoted(_started(_Buys()), [RECORDS[1]], 5.0).portfolio.positions[asset_id]
    state, _ = _judged(_resting(), rates)
    if currencies == 2:
        book = state.portfolio.book.set("E0", replace(bought, asset_id="E0", currency="EUR"))
        portfolio = evolve(state.portfolio, positions=book)
        risk = _sync_risk_from_portfolio(
            state.risk, portfolio, state.config.instruments, rates, as_of=840.0
        )
        state, _ = _judged(evolve(state, portfolio=portfolio, risk=risk), rates)
    converted = isinstance(state.risk.exposure.asset_exposure, _ValuesInBase)
    assert converted == (currencies == 2)
    assert asset_id not in state.portfolio.positions

    book = state.portfolio.book.set(asset_id, replace(bought, quantity=D(-300)))
    changed = evolve(state, portfolio=evolve(state.portfolio, positions=book))
    passes = compared.counted["a pass"]
    changed, _ = _judged(changed, rates)
    assert compared.counted["a pass"] == passes + 1

    risk = _sync_risk_from_portfolio(
        changed.risk, changed.portfolio, changed.config.instruments, rates, as_of=850.0
    )
    before = compared.counted["assets read again"]
    _judged(evolve(changed, risk=risk), rates)
    assert compared.counted["assets read again"] == before + 1
    assert compared.counted["a pass"] == passes + 1


def test_a_rate_is_read_with_the_units_its_table_rounds_the_base_currency_to() -> None:
    """Which a table may declare, for a base currency ISO 4217 does not list."""

    state = _resting()
    account = replace(state.portfolio.account, base_currency="USDX")
    state = evolve(state, portfolio=evolve(state.portfolio, account=account))
    rate = FxRate("EUR", "USDX", D("1.1"), 1.0, "T")

    def read(units: int) -> tuple[str, str]:
        table = FxRates.of([rate], currency_units=CurrencyUnits({"USDX": units}))
        values = _ValuesInBase(state.portfolio.book, "USDX", table, 1.0)
        return commitments._rates_in_force(state, values, FxRates.of([rate]), 2.0, "EUR")

    assert read(2) == read(2) != read(6)
    assert read(2)[0] == read(6)[0] == "1.1"


def test_a_missing_rate_is_refused_as_a_pass_refuses_it(monkeypatch: pytest.MonkeyPatch) -> None:
    state, _ = _judged(_resting(), _rates("1.1", 1.0))
    said = []
    for kept_from in (1, 10**9):
        monkeypatch.setattr(commitments, "_KEPT_FROM", kept_from)
        with pytest.raises(MissingRateError) as refused:
            _judged(state, NO_RATES)
        said.append(str(refused.value))
    assert said[0] == said[1] and "EUR/USD" in said[0]


def test_a_currency_no_order_is_in_any_more_needs_no_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    """What was kept remembers euros; once their orders are gone, their rate may go too."""

    monkeypatch.setattr(commitments, "_KEPT_FROM", 1)
    compared = _Compared(monkeypatch)
    state, _ = _judged(_resting(), _rates("1.1", 1.0))
    for order_id in tuple(state.oms.active_orders):
        if CURRENCY[state.oms.orders.find(order_id).asset_id] == "EUR":
            order = state.oms.orders.find(order_id)
            state = ExecutionPipeline.apply_terminal_outcome(
                state, order, OrderStatus.CANCELLED, 800.0
            )
    passes = compared.counted["a pass"]
    for _ in range(3):
        state, decision = _judged(state, NO_RATES)
        assert decision.approved
    assert compared.counted["a pass"] == passes


def _without(oms: OMSState, order_id: OrderId) -> OMSState:
    """``oms`` with a working order taken out of its book, as if it had never been placed."""

    asset_id, index = oms.orders.find(order_id).asset_id, oms.working_by_asset
    left = index[asset_id].discard(order_id)
    return evolve(
        oms,
        orders=oms.orders.remove(order_id),
        active_orders=oms.active_orders.discard(order_id),
        working_by_asset=index.set(asset_id, left) if left else index.delete(asset_id),
    )


def test_everything_is_read_again_when_what_changed_is_not_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compared = _Compared(monkeypatch)
    state, rates = _resting(), _rates("1.1", 1.0)

    def everything(changed: ExecutionPipelineState) -> bool:
        _judged(state, rates)
        before = compared.counted["everything read"]
        _judged(changed, rates)
        return compared.counted["everything read"] == before + 1

    assert not everything(state)
    first = next(iter(state.oms.active_orders))
    for changed in (
        evolve(state, config=replace(state.config)),
        evolve(state, risk=evolve(state.risk, active_limits=replace(state.risk.active_limits))),
        evolve(state, portfolio=evolve(state.portfolio, account=replace(state.portfolio.account))),
        # The same entries, in a map of their own.
        evolve(state, market_prices=PersistentMap(state.market_prices.items())),
        # One order taken out of the book, and out of the orders working.
        evolve(state, oms=_without(state.oms, first)),
    ):
        assert everything(changed)


def test_a_state_the_pass_must_answer_for_is_left_to_it(monkeypatch: pytest.MonkeyPatch) -> None:
    compared = _Compared(monkeypatch)
    state, _ = _judged(_resting(), _rates("1.1", 1.0))
    rates = _rates("1.1", 1.0)
    exposure = state.risk.exposure
    kept = compared.counted["kept"]
    for changed in (
        # Prices a caller put in a dictionary, and values that are not the book's.
        evolve(state, market_prices=dict(state.market_prices)),
        evolve(
            state,
            risk=evolve(
                state.risk,
                exposure=evolve(exposure, asset_exposure=dict(exposure.asset_exposure)),
            ),
        ),
        # Nothing kept, and orders working that no index by asset holds.
        evolve(
            state,
            oms=evolve(state.oms, working_by_asset=PersistentMap()),
            market_prices=PersistentMap(state.market_prices.items()),
        ),
    ):
        judged, decision = _judged(changed, rates)
        monkeypatch.setattr(commitments, "_KEPT_FROM", 10**9)
        assert repr(_judged(changed, rates)[1].required_margin) == repr(decision.required_margin)
        monkeypatch.setattr(commitments, "_KEPT_FROM", 1)
        assert judged.risk.history[-1] == decision
    assert compared.counted["kept"] == kept


def test_an_asset_nothing_prices_commits_nothing_and_is_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One order of it, stating no reference price either, in a run with no price for it."""

    compared = _Compared(monkeypatch)
    state, rates = _resting(), _rates("1.1", 1.0)
    first = state.oms.orders.find(next(iter(state.oms.active_orders)))
    prices = {key: price for key, price in state.market_prices.items() if key != first.asset_id}
    state = evolve(
        state,
        market_prices=PersistentMap(prices),
        oms=evolve(state.oms, orders=state.oms.orders.replace(replace(first, metadata={}))),
    )
    working = commitments._working(state, rates, 900.0)
    assert isinstance(working, _KeptExposures)
    assert first.asset_id not in working and first.asset_id not in set(working)
    assert len(working) == len(state.oms.active_orders) - 1
    _judged(state, rates)
    # As they were placed, each beside those before it: the first beside none, and not asked.
    assert compared.counted["kept"] and compared.counted["a pass"] == 7


def test_a_rate_the_book_was_not_valued_with_leaves_it_to_the_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Euros held, and sales waiting in pounds, which a book holding none is valued without."""

    pound = InstrumentRecord("G0", AssetType.EQUITY, "XLON", "GBP", sector="S0")
    euro = next(record for record in RECORDS if record.symbol == "E0")
    state = _quoted(_started(_Buys()), [euro], 5.0)
    config = replace(
        state.config,
        also_settles=frozenset({"EUR", "GBP"}),
        instruments=registry_of(*RECORDS, pound),
    )
    state = evolve(state, config=config, strategy=running_strategy_state("R", _Rests(-5)))
    known = _rates("1.1", 1.0)
    rates = known.with_rate(FxRate("GBP", "USD", D("1.3"), 1.0, "T"))
    for step, record in enumerate((*RECORDS[:8], pound)):
        observed = replace(quote(record.asset_id, 10.0 + step, D(100)), currency=record.currency)
        state = ExecutionPipeline.process_quote(state, observed, context_factory, rates=rates).state
    assert len(state.oms.active_orders) == 9

    risk = _sync_risk_from_portfolio(
        state.risk, state.portfolio, state.config.instruments, known, as_of=850.0
    )
    compared = _Compared(monkeypatch)
    assert _judged(evolve(state, risk=risk), rates)[1].approved
    assert compared.counted["a pass"] == 1 and not compared.counted["kept"]


def test_an_earlier_state_is_judged_on_what_it_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Going back to a state, and on from it another way, reads nothing of the way not taken."""

    compared = _Compared(monkeypatch)
    strategy, seen = _Random(5), Counter[str]()
    state = _play(_started(strategy), random.Random(5), 10.0, 80, seen)
    for turn in range(6):
        _play(state, random.Random(turn), 200.0, 25, seen)
        state = _play(state, random.Random(100 + turn), 200.0 + 30 * turn, 25, seen)
    assert compared.counted["kept"] > 150


def test_a_sum_that_might_round_is_added_up_one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = []
    for never in (True, False):
        with monkeypatch.context() as patched:
            patched.setattr(commitments, "_KEPT_FROM", 1)
            if never:
                patched.setattr(_Sum, "added_to", lambda self, start: None)
            with id_scope(38):
                state = _play(_started(_Random(4)), random.Random(4), 10.0, 120, Counter())
            captured.append(serialize(capture(state)))
    assert captured[0] == captured[1]


# --------------------------------------------------------------------------- #
# A sector of a book in two currencies
# --------------------------------------------------------------------------- #


class _Buys(BaseStrategy):
    """On each quote, one of it."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        observed = event.quote
        return (Intent("R", observed.asset_id, D(1), timestamp=observed.timestamp),)


@pytest.mark.parametrize("names", [20, 80])
def test_an_order_under_a_sector_limit_converts_its_own_position_alone(
    names: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever else is held in the sector: until v4.4, all of it for every order."""

    read = Counter[str]()
    value_of = _ValuesInBase.__getitem__

    def counted(self: _ValuesInBase, asset_id: str) -> Decimal:
        read[asset_id] += 1
        return value_of(self, asset_id)

    records = tuple(
        InstrumentRecord(f"H{i}", AssetType.EQUITY, "XETR", "EUR" if i % 2 else "USD", sector="S0")
        for i in range(names)
    )
    state = _started(_Buys())
    state = evolve(state, config=replace(state.config, instruments=registry_of(*records)))
    state = evolve(
        state, portfolio=risk_checks._grouped_book(state.portfolio, state.config)
    )  # as a run declaring these instruments from the start keeps it
    state = _quoted(state, records, 10.0)
    assert len(state.portfolio.positions) == names

    monkeypatch.setattr(_ValuesInBase, "__getitem__", counted)
    _quoted(state, records[:10], 500.0)
    # And the last one bought before them, whose position was written since.
    assert set(read) == {record.asset_id for record in (*records[:10], records[-1])}


def test_a_sector_is_added_up_again_when_a_rate_has_moved() -> None:
    """By the pass, and once more to keep it: at rates that move with every order, never kept."""

    state = _quoted(_started(_Buys()), RECORDS[:15], 10.0)
    instruments = state.config.instruments
    assert instruments is not None
    said = []
    for rate, true_at in (("1.1", 1.0), ("1.1", 2.0), ("1.2", 2.0), ("1.2", 3.0), ("1.1", 3.0)):
        values = _ValuesInBase(state.portfolio.book, "USD", _rates(rate, true_at), 600.0)
        risk = evolve(state.risk, exposure=evolve(state.risk.exposure, asset_exposure=values))
        kept = risk_checks._kept_bucket_gross(values, {}, instruments, SECTOR, "S1", "USD")
        expected = _bucket_by_a_pass(evolve(state, risk=risk), {}, "S1")
        assert kept is None or repr(kept) == repr(expected)
        said.append(kept is not None)
    assert said == [True, True, False, True, False]


def test_a_sector_of_an_earlier_book_is_not_a_later_ones() -> None:
    """Books of one line, each with one position more changed, asked about out of their order."""

    state = _quoted(_started(_Buys()), RECORDS[:15], 10.0)
    instruments = state.config.instruments
    assert instruments is not None

    def asked(portfolio: PortfolioState) -> bool:
        values = _ValuesInBase(portfolio.book, "USD", _rates("1.1", 1.0), 600.0)
        risk = evolve(state.risk, exposure=evolve(state.risk.exposure, asset_exposure=values))
        judged = evolve(state, portfolio=portfolio, risk=risk)
        kept = risk_checks._kept_bucket_gross(values, {}, instruments, SECTOR, "S1", "USD")
        assert kept is None or repr(kept) == repr(_bucket_by_a_pass(judged, {}, "S1"))
        return kept is not None

    books = [risk_checks._grouped_book(state.portfolio, state.config)]
    assert not asked(books[0]) and asked(books[0]), "kept, now, of the first"
    for asset_id in [record.asset_id for record in RECORDS if record.symbol in ("E1", "E2", "E3")]:
        book = books[-1].book
        changed = book.set(asset_id, replace(book[asset_id], quantity=D(-300)))
        books.append(evolve(books[-1], positions=changed))
    assert [asked(books[place]) for place in (2, 1, 0)] == [False] * 3, "none is the newest"
    assert asked(books[3]) and not asked(books[2]) and asked(books[3])


def test_a_sector_is_read_by_the_registry_the_book_is_grouped_by() -> None:
    """The same positions, classified another way, are not what was kept of them.

    Both sectors hold something in euros either way, or the book's own totals answer.
    """

    state = _quoted(_started(_Buys()), RECORDS[:15], 10.0)
    others = {"S0": "S1", "S1": "S0"}
    swapped = registry_of(
        *(
            record if record.symbol == "E0" else replace(record, sector=others[record.sector or ""])
            for record in RECORDS[:15]
        )
    )
    other = replace(state.config, instruments=swapped)
    for config in (state.config, other, state.config, state.config):
        portfolio = risk_checks._grouped_book(state.portfolio, config)
        values = _ValuesInBase(portfolio.book, "USD", _rates("1.1", 1.0), 600.0)
        risk = evolve(state.risk, exposure=evolve(state.risk.exposure, asset_exposure=values))
        judged = evolve(state, config=config, portfolio=portfolio, risk=risk)
        assert config.instruments is not None
        for _ in range(2):
            kept = risk_checks._kept_bucket_gross(
                values, {}, config.instruments, SECTOR, "S1", "USD"
            )
            assert kept is None or repr(kept) == repr(_bucket_by_a_pass(judged, {}, "S1"))
        assert kept is not None
        rates, *_ = kept_since(portfolio.book._positions, commitments._BUCKETS) or (None,)
        assert rates is not None and rates.groups is portfolio.book.groups


# --------------------------------------------------------------------------- #
# No part of any state
# --------------------------------------------------------------------------- #


def test_what_is_kept_is_no_part_of_any_state() -> None:
    held = _quoted(_started(_Buys()), RECORDS[:15], 10.0)
    state = _quoted(evolve(held, strategy=running_strategy_state("R", _Rests())), RECORDS, 30.0)
    before = serialize(capture(state))
    _judged(state, _rates("1.1", 1.0))
    kept = (
        (state.market_prices, commitments._KEPT),
        (state.portfolio.book._positions, commitments._BUCKETS),
    )
    assert all(_kept(entries, name) is not None for entries, name in kept)
    assert serialize(capture(state)) == before

    # Nor of a copy, which is of a line of its own.
    for entries, name in kept:
        for copied in (copy.deepcopy(entries), pickle.loads(pickle.dumps(entries))):
            assert copied == entries and _kept(copied, name) is None
