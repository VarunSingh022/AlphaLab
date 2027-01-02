"""What each strategy of an account has made is what it would have made alone (V45-F82, V45-F83).

ADR-0134. An account holds the difference of what its strategies hold, and its books are of that.
One strategy bought at 100 what another sold short at 110: the account had closed a trade for a
thousand, and its report gave all of it to the seller, who was losing. Nothing said what each had
made. And where two strategies held an option against each other, the account held none, so its
expiry reached nobody: each went on holding it. Found by experiment S45-32.

The oracle here is the account each strategy would have had to itself.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from functools import partial
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import StrategiesCrossed
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    Funding,
    RunSchedule,
    ScheduledDistribution,
    ScheduledExchange,
    ScheduledExpiry,
    ScheduledFundingRate,
    ScheduledSettlement,
    ScheduledSplit,
    ScheduleKind,
)
from alphalab.conventions import LotSpecification
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PercentageCommission
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import AutomaticExercise, Deliverable, FutureTerms, OptionTerms
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import serialize
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.corporate_actions import (
    CashFlowKind,
    ContractSettlement,
    ExchangeLeg,
    HoldingExchange,
    OptionExpiry,
    Split,
)
from alphalab.portfolio.fx import NO_RATES, FxRate
from alphalab.portfolio.types import TransactionType
from alphalab.portfolio.valuation import PortfolioValuation
from alphalab.runtime import StrategyResult
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.families import book
from tests.regression.v4_2_1_workloads import FrozenReplay, Inputs
from tests.regression.v4_4_0_workloads import FROZEN_REPLAYS

D = Decimal
ONE = LotSpecification(D(1), D(1))
LAST = 620.0
SHARE = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
OTHER = InstrumentRecord("NEWCO", AssetType.EQUITY, "XSYN", "USD")
TOKYO = InstrumentRecord("TOKYO", AssetType.EQUITY, "XTKS", "JPY")
#: The last to be priced at every instant, and what the strategies look up at.
CLOCK = InstrumentRecord("ZCLOCK", AssetType.EQUITY, "XSYN", "USD")
FIFTY = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION, lot=ONE)
IN_CASH = InstrumentRecord(
    "ACMEF", AssetType.FUTURE, "XFUT", "USD", economics=FIFTY, last_trade_at=LAST,
    terms=FutureTerms(SettlementStyle.CASH, None),
)  # fmt: skip
DELIVERED = replace(
    IN_CASH, symbol="ACMED",
    terms=FutureTerms(SettlementStyle.PHYSICAL, Deliverable(SHARE.asset_id, D(50))),
)  # fmt: skip
PERPETUAL = InstrumentRecord(
    "COINP", AssetType.FUTURE, "XFUT", "USD",
    economics=InstrumentEconomics(D("0.1"), SettlementModel.FUTURES_VARIATION, lot=ONE),
)  # fmt: skip


def _option(kind: OptionType, settlement: SettlementStyle) -> InstrumentRecord:
    return InstrumentRecord(
        f"ACME{kind.name}", AssetType.OPTION, "XOPT", "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM, lot=ONE),
        last_trade_at=LAST,
        terms=OptionTerms(
            option_type=kind, strike=D(100), exercise_style=ExerciseStyle.EUROPEAN,
            settlement=settlement, deliverable=Deliverable(SHARE.asset_id, D(100)),
            expires_at=LAST, automatic_exercise=AutomaticExercise(D(0)),
        ),
    )  # fmt: skip


class _Buys(KeepsState):
    """Asks for what its plan says at each of its looks."""

    KEEPS = ("made", "seen")

    def __init__(self, name: str, plan: Mapping[int, int], record: InstrumentRecord) -> None:
        self.name, self.plan, self.record, self.seen = name, plan, record, 0
        self.made: list[Decimal | None] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != CLOCK.asset_id:
            return ()
        self.seen += 1
        self.made.append(context.results.made)
        units = self.plan.get(self.seen, 0)
        now = event.quote.timestamp
        return (Intent(self.name, self.record.asset_id, D(units), timestamp=now),) if units else ()


@dataclass(frozen=True, slots=True)
class _Case:
    """An instrument, its prices at each instant, what its underlying goes for and what happens."""

    record: InstrumentRecord
    prices: tuple[str, ...]
    schedule: Callable[[], RunSchedule] = lambda: EMPTY_SCHEDULE
    share: tuple[str, ...] = ("100", "100", "104", "106", "110", "111", "112", "113")
    other: str = "40"


def _settled(record: InstrumentRecord, price: str) -> RunSchedule:
    return RunSchedule.of(
        settlements=[ScheduledSettlement(ContractSettlement(record.asset_id, D(price)), LAST)]
    )


def _expires(record: InstrumentRecord, at: str) -> RunSchedule:
    return RunSchedule.of(
        expiries=[ScheduledExpiry(OptionExpiry(record.asset_id, D(at)), LAST)]
    )  # fmt: skip


UP = ("100", "100", "104", "106", "110", "111", "112", "113")
PREMIUM = ("5", "5", "6", "7", "11", "11", "12", "12")
MERGER = HoldingExchange(
    SHARE.asset_id, (ExchangeLeg(OTHER.asset_id, D(2), D("0.8")),), D("25"), "USD"
)
SPUN_OFF = HoldingExchange(
    SHARE.asset_id, (ExchangeLeg(OTHER.asset_id, D(1), D("0.3")),),
    retained_basis_share=D("0.7"),
)  # fmt: skip
CASES: dict[str, _Case] = {
    "a share": _Case(SHARE, UP),
    "a dividend": _Case(SHARE, UP, lambda: RunSchedule.of(distributions=[
        ScheduledDistribution(
            asset_id=SHARE.asset_id, per_unit=D("1.5"), currency="USD", at=LAST,
            kind=CashFlowKind.DIVIDEND,
        )
    ])),
    "a split": _Case(
        SHARE, ("100", "100", "104", "106", "110", "111", "56", "56.5"),
        lambda: RunSchedule.of(splits=[ScheduledSplit(Split(SHARE.asset_id, D(2)), LAST)]),
    ),
    "a merger for shares and cash": _Case(
        SHARE, (*UP[:6],), lambda: RunSchedule.of(exchanges=[ScheduledExchange(MERGER, LAST)])
    ),
    "a spin-off": _Case(
        SHARE, ("100", "100", "104", "106", "110", "111", "72", "73"),
        lambda: RunSchedule.of(exchanges=[ScheduledExchange(SPUN_OFF, LAST)]),
    ),
    "a future settled in cash": _Case(IN_CASH, UP[:6], lambda: _settled(IN_CASH, "111.5")),
    "a future delivered": _Case(DELIVERED, UP[:6], lambda: _settled(DELIVERED, "111.5")),
    "a perpetual that pays funding": _Case(
        PERPETUAL, ("50000", "50000", "52000", "53000", "54000", "55000", "56000", "56500"),
        lambda: RunSchedule.of(funding_rates=[
            ScheduledFundingRate(PERPETUAL.asset_id, D("0.0003"), at) for at in (420.0, LAST)
        ]),
    ),
}  # fmt: skip
for _kind, _at in ((OptionType.CALL, "111.5"), (OptionType.PUT, "91")):
    for _style in SettlementStyle:
        _record = _option(_kind, _style)
        CASES[f"a {_kind.name.lower()} settled by {_style.name.lower()}"] = _Case(
            _record, PREMIUM[:6], partial(_expires, _record, _at)
        )


def _inputs(
    case: _Case, plans: Mapping[str, Mapping[int, int]], *, cost: str = "0", keeps: bool = True,
    currencies: tuple[str, ...] = (),
) -> Inputs:  # fmt: skip
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        budget = replace(pipeline.budget, keep_results=keeps, currency="USD")
        simulator = pipeline.simulator
        if cost != "0":
            simulator = replace(simulator, commission_model=PercentageCommission(D(cost)))
        pipeline = replace(
            pipeline, budget=budget, simulator=simulator, also_settles=frozenset(currencies)
        )
        return replace(config, pipeline=pipeline)

    quotes = []
    for n in range(1, 9):
        shown = [(SHARE, case.share), (OTHER, (case.other,) * 8), (CLOCK, ("1",) * 8)]
        if case.record is not SHARE:
            shown.insert(0, (case.record, case.prices))
        else:
            shown[0] = (SHARE, case.prices)
        for place, (record, prices) in enumerate(shown):
            if n <= len(prices):
                price = D(prices[n - 1])
                quotes.append(Quote(
                    record.asset_id, 100.0 * n + place, price, price, D(10**6), D(10**6),
                    record.exchange, record.currency,
                ))  # fmt: skip
    return book(
        (SHARE, OTHER, CLOCK, *(() if case.record is SHARE else (case.record,))), quotes,
        lambda: {name: _Buys(name, plan, case.record) for name, plan in plans.items()},
        capital=dict.fromkeys(plans, D(500_000)), subscriptions=("quotes",),
        schedule=case.schedule(), configure=configured,
    )  # fmt: skip


def _run(inputs: Inputs) -> RunState:
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    )  # fmt: skip
    assert run.run.strategy_failures == ()
    return run.run


def _gained(run: RunState) -> Decimal:
    """What the account is worth over what was put in."""

    return run.pipeline.portfolio_snapshots[-1].total_equity - D(1_000_000)


def _results(run: RunState) -> dict[str, StrategyResult]:
    results = RunEngine.strategy_results(run)
    assert results is not None
    return {each.strategy_id: each for each in results}


def _own(run: RunState, record: InstrumentRecord) -> dict[str, Decimal]:
    return dict(AllocationEngine.shares_of(run.pipeline.allocation, record.asset_id))


#: The long buys at the first look and adds at the fourth; the short sells at the second.
LONG, ADDS = {1: 8, 4: 4}, {1: 8}


@pytest.mark.parametrize("sold", [-8, -3], ids=["as much", "less"])
@pytest.mark.parametrize("name", CASES)
def test_each_has_made_what_it_would_have_alone(name: str, sold: int) -> None:
    """Against each other in full, so the account holds none when it happens, and in part."""

    case = CASES[name]
    plans = {"LONG": ADDS, "SHORT": {2: sold}}
    shared = _run(_inputs(case, plans))
    made = _results(shared)
    for who, plan in plans.items():
        alone = _run(_inputs(case, {who: plan}))
        assert made[who].made == _gained(alone) != 0, who
        assert made[who] == _results(alone)[who]
        # And it holds what it would have held.
        for record in (SHARE, OTHER, case.record):
            assert _own(shared, record).get(who, 0) == _own(alone, record).get(who, 0), record
    total = sum((each.made or D(0) for each in made.values()), D(0))
    assert total == _gained(shared)


def test_the_reports_figure_is_what_their_orders_realized() -> None:
    """A bought at 100 and B sold at 110, short of it. At 130 A has 3,000 and B has lost 2,000."""

    case = _Case(SHARE, ("100", "100", "110", "110", "130", "130"))
    plans = {"A": {1: 100}, "B": {3: -100}}
    run = _run(_inputs(case, plans))
    assert {who: each.made for who, each in _results(run).items()} == {"A": 3000, "B": -2000}
    report = RunEngine.report(run)
    assert report is not None and report.attribution.pnl_by_strategy == {"A": 0, "B": 1000}


def test_each_pays_for_what_it_asked_for() -> None:
    """A hundred bought and sixty sold are forty to deal, and a tenth of a per cent of that."""

    case = _Case(SHARE, ("100",) * 8)
    run = _run(_inputs(case, {"A": {1: 100}, "B": {1: -60}}, cost="0.001"))
    made = _results(run)
    assert [fill.quantity for fill in run.pipeline.fills] == [40]
    assert (made["A"].made, made["B"].made) == (D("-2.5"), D("-1.5"))


def test_what_changed_hands_is_bought_by_one_and_sold_by_the_other() -> None:
    case = _Case(SHARE, ("100", "104", "104", "107", "107", "107", "107", "107"))
    run = _run(_inputs(case, {"A": {1: 50}, "B": {1: -50}}))
    assert any(isinstance(each, StrategiesCrossed) for each in run.pipeline.allocation.events)
    made = _results(run)
    assert {who: each.made for who, each in made.items()} == {"A": 350, "B": -350}


def test_a_strategy_reads_what_it_has_made_and_no_others() -> None:
    case = _Case(SHARE, ("100", "100", "110", "110", "130", "130", "130", "130"))
    run = _run(_inputs(case, {"A": {1: 100}, "B": {3: -100}}))
    mine = run.pipeline.strategy.strategies["A"].instance
    assert isinstance(mine, _Buys)
    assert mine.made == [0, 0, 1000, 1000, 3000, 3000, 3000, 3000]
    unkept = _run(_inputs(case, {"A": {1: 100}}, keeps=False))
    other = unkept.pipeline.strategy.strategies["A"].instance
    assert isinstance(other, _Buys) and set(other.made) == {None}
    assert RunEngine.strategy_results(unkept) is None


@pytest.mark.parametrize("sold", [-8, -3], ids=["as much", "less"])
def test_a_contract_held_between_them_is_restated_as_any_is(sold: int) -> None:
    """The share two strategies' option delivers is split, and nobody has said what it delivers now.

    An account that held some was stopped. One whose strategies held it against each other was
    not, and would have delivered the units of before.
    """

    case = replace(
        CASES["a call settled by physical"],
        schedule=lambda: RunSchedule.of(
            splits=[ScheduledSplit(Split(SHARE.asset_id, D(2)), 450.0)]
        ),
    )
    with pytest.raises(RuntimeValidationError, match="declares no adjustment effective then"):
        _run(_inputs(case, {"LONG": {1: 8}, "SHORT": {2: sold}}))


class _Divides(_Buys):
    """Reads what each member has made, at each of its looks."""

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id == CLOCK.asset_id:
            self.made += [context.results.of("A"), context.results.of("NOBODY")]
        return ()


def test_who_divides_the_capital_reads_what_each_member_has_made() -> None:
    """A has 100 from the second instant; the one that divides the capital is asked before it."""

    case = _Case(SHARE, ("100", "100", "110", "110", "130", "130", "130", "130"))
    inputs = _inputs(case, {"A": {1: 100}, "TOP": {}})
    budget = replace(inputs.config.pipeline.budget, allocator="TOP")
    pipeline = replace(inputs.config.pipeline, budget=budget)
    makers = {"A": _Buys("A", {1: 100}, SHARE), "TOP": _Divides("TOP", {}, SHARE)}
    run = _run(replace(
        inputs, config=replace(inputs.config, pipeline=pipeline),
        strategies=lambda: _started(makers),
    ))  # fmt: skip
    top = run.pipeline.strategy.strategies["TOP"].instance
    assert isinstance(top, _Divides)
    assert top.made[::2] == [0, 0, 1000, 1000, 3000, 3000, 3000, 3000]
    assert set(top.made[1::2]) == {None}


def _started(makers: Mapping[str, _Buys]) -> RuntimeState:
    state = create_runtime()
    for name, strategy in makers.items():
        state = start_strategy(
            state, name, strategy, config={}, subscriptions=frozenset({"quotes"}), at=1.0
        )
    return state


def test_it_goes_on_after_a_stop_and_is_written_only_where_it_is_kept() -> None:
    case = CASES["a merger for shares and cash"]
    plans = {"LONG": LONG, "SHORT": {2: -8}}
    inputs = _inputs(case, plans, cost="0.001")
    whole = digest_run(inputs.uninterrupted()).result_id
    for records in (3, 9, 17, 19):
        saved = json.loads(serialize(capture_replay(inputs.paused(records))))
        assert digest_run(inputs.resumed(read_replay(saved))).result_id == whole, records
    kept = saved["run"]["pipeline"]
    assert kept["schema_version"] == 11 and kept["allocation"]["schema_version"] == 5
    assert set(kept["allocation"]["strategy_results"]) == {"LONG", "SHORT"}
    inputs = _inputs(case, plans, keeps=False)
    plain = json.loads(serialize(capture_replay(inputs.paused(17))))["run"]["pipeline"]
    assert "strategy_results" not in plain["allocation"]
    assert "keep_results" not in plain["allocation"]["budget"]


def test_money_in_another_currency_is_stated_at_the_rate_it_is_given() -> None:
    """Ten bought at 10,000 yen are at 11,300: 130 dollars at 0.01, 117 at 0.009. Four sold at
    10,400 have lost 3,600 yen."""

    prices = ("10000", "10000", "10400", "10600", "11000", "11100", "11200", "11300")

    def told(rate: str) -> tuple[RunState, tuple[StrategyResult, ...] | None]:
        first = FxRate("JPY", "USD", D("0.01"), 1.0, "test")
        last = FxRate("JPY", "USD", D(rate), 550.0, "test")
        rates = NO_RATES.with_rate(last)
        schedule = RunSchedule.of(rates=[first, last], fundings=[Funding(D(200_000), "JPY", 50.0)])
        case = _Case(TOKYO, prices, lambda: schedule)
        run = _run(_inputs(case, {"A": {1: 10}, "B": {2: -4}}, currencies=("JPY",)))
        return run, RunEngine.strategy_results(run, rates)

    for rate, made in (("0.01", [130, -36]), ("0.009", [117, D("-32.4")])):
        run, results = told(rate)
        assert results is not None
        assert [each.made for each in results] == made
        assert results[0].by_instrument == {TOKYO.asset_id: {"JPY": 13_000}}
        unstated = RunEngine.strategy_results(run)
        assert unstated is not None and [each.made for each in unstated] == [None, None]


#: What the issuer of one tender corrected after it had paid: the account's, and nobody's.
CORRECTED = {"replay_prorated_tender.json": D(-120)}


MOVES_NOTHING = {TransactionType.ACCRUAL, TransactionType.COLLATERAL}


@pytest.mark.parametrize("frozen", FROZEN_REPLAYS, ids=lambda each: each.fixture[7:-5])
def test_what_they_have_made_is_what_the_account_has(frozen: FrozenReplay) -> None:
    """Every workload earlier releases froze: options, swaps, funds, borrowed shares, FX deals.

    What the account is worth, less what was put in and what its cash earned or was charged.
    """

    inputs = frozen.inputs()
    pipeline = inputs.config.pipeline
    base = pipeline.currency
    budget = replace(pipeline.budget, keep_results=True, currency=pipeline.budget.currency or base)
    config = replace(inputs.config, pipeline=replace(pipeline, budget=budget))
    done = replace(inputs, config=config).uninterrupted()
    run = done if isinstance(done, RunState) else done.run
    at, portfolio = run.current_timestamp, run.pipeline.portfolio
    rates = NO_RATES
    for entry in inputs.schedule.entries:
        if entry.at <= at and entry.kind is ScheduleKind.RATE:
            rates = rates.with_rate(entry.item)
        elif entry.at <= at and entry.kind is ScheduleKind.FORWARDS:
            rates = rates.with_forwards(entry.item)
        elif entry.at <= at and entry.kind is ScheduleKind.DISCOUNTS:
            rates = rates.with_discounts(entry.item)
    nobodys = CurrencyAmounts()
    for booked in portfolio.ledger.transactions:
        if booked.type is TransactionType.WITHDRAWAL:
            nobodys = nobodys.add(-booked.quantity, booked.currency)
        elif booked.asset_id == "CASH" and booked.type not in MOVES_NOTHING:
            nobodys = nobodys.add(booked.quantity, booked.currency)
    units = portfolio.account.currency_units
    worth = PortfolioValuation.snapshot(portfolio, at, base, rates).equity
    gained = worth - nobodys.total_in(base, rates, at, units=units)[0]
    results = RunEngine.strategy_results(run, rates)
    assert results is not None
    made = sum((each.made for each in results if each.made is not None), D(0))
    assert abs(made + CORRECTED.get(frozen.fixture, D(0)) - gained) <= D("0.02")
