"""Strategies that share one account, at random, and what has to be so of them whatever they do.

Each case draws three strategies, what they ask for and when, the prices of shares in two
currencies, futures, options and a perpetual, and what happens to them on the way: dividends, a
split, a merger, expiries, deliveries and funding. Nobody chose the combination. What is checked is
arithmetic that holds of all of them:

* what the strategies hold of anything adds up to what the account holds of it;
* what each has made adds up to what the account has, but for what nobody made;
* nothing that has expired or been exchanged is still held, or still on order;
* no capital is held for an order that is not working, and nobody is named as having asked for one;
* a replay stopped anywhere, written down and read into strategies built afresh ends the same.
"""

from __future__ import annotations

import json
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import time
from decimal import Decimal
from functools import cache
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.backtesting.schedule import (
    Funding,
    RunSchedule,
    ScheduledDistribution,
    ScheduledExchange,
    ScheduledExpiry,
    ScheduledFundingRate,
    ScheduledSettlement,
    ScheduledSplit,
)
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions import LotSpecification
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.policy import FillTiming, SharedLiquidityCap
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    declare_trading_controls,
)
from alphalab.instrument.terms import (
    AutomaticExercise,
    Deliverable,
    FutureTerms,
    FxKind,
    FxTerms,
    FxValueDateRule,
    OptionTerms,
)
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import serialize
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.corporate_actions import (
    ContractSettlement,
    ExchangeLeg,
    HoldingExchange,
    OptionExpiry,
    Split,
)
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates
from alphalab.portfolio.types import TransactionType
from alphalab.portfolio.valuation import PortfolioValuation
from alphalab.runtime import JudgedAt, OnFailure, VenueCalendars
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import book, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
ONE = LotSpecification(D(1), D(1))
LOOKS, STEP = 14, 100.0
#: When each contract ends, when the split is, and when one share becomes the other.
ENDS, SPLITS, MERGES = 9 * STEP + 50, 5 * STEP + 50, 11 * STEP + 50
LENT = MarginTerms(MarginBasis.VALUE_RATE, D("0.4"), D("0.25"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip
POSTED = MarginTerms(MarginBasis.PER_CONTRACT, D(600), D(450))
WRITTEN = MarginTerms(MarginBasis.PER_CONTRACT, D(900), D(700), sale_on_margin=True)

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD", margin=LENT)
TARGET = InstrumentRecord("TARGET", AssetType.EQUITY, "XSYN", "USD", margin=LENT)
#: Four hundred may be borrowed, and a hundred once the lender asks for the rest back.
TOKYO = InstrumentRecord(
    "TOKYO", AssetType.EQUITY, "XTKS", "JPY", margin=LENT,
    borrow=BorrowTerms((
        BorrowAvailability(1.0, D(400), D("0.01")),
        BorrowAvailability(4 * STEP + 50, D(100), D("0.05"), buy_in_at=6 * STEP + 50),
    ), DayCount.ACT_365_FIXED),
)  # fmt: skip


def _future(symbol: str, terms: FutureTerms) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, AssetType.FUTURE, "XFUT", "USD",
        economics=InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION, lot=ONE),
        last_trade_at=ENDS, terms=terms, margin=POSTED,
    )  # fmt: skip


def _option(kind: OptionType, settlement: SettlementStyle) -> InstrumentRecord:
    return InstrumentRecord(
        f"ACME-{kind.name}", AssetType.OPTION, "XOPT", "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM, lot=ONE),
        last_trade_at=ENDS, margin=WRITTEN,
        terms=OptionTerms(
            option_type=kind, strike=D(50), exercise_style=ExerciseStyle.EUROPEAN,
            settlement=settlement, deliverable=Deliverable(ACME.asset_id, D(200)),
            expires_at=ENDS, automatic_exercise=AutomaticExercise(D(0)),
        ),
    )  # fmt: skip


IN_CASH = _future("ACMEF", FutureTerms(SettlementStyle.CASH, None))
DELIVERED = _future(
    "ACMED", FutureTerms(SettlementStyle.PHYSICAL, Deliverable(ACME.asset_id, D(100)))
)
CALL = _option(OptionType.CALL, SettlementStyle.PHYSICAL)
PUT = _option(OptionType.PUT, SettlementStyle.CASH)
PERPETUAL = InstrumentRecord(
    "COINP", AssetType.FUTURE, "XFUT", "USD", margin=POSTED,
    economics=InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION, lot=ONE),
)  # fmt: skip
YEN = InstrumentRecord(
    "USDJPY", AssetType.FOREX, "XFXV", "JPY",
    terms=FxTerms("USD", "JPY", FxKind.SPOT, FxValueDateRule(2, ("USD", "JPY"), ("USD", "JPY"))),
)  # fmt: skip
CLOCK = InstrumentRecord("ZCLOCK", AssetType.EQUITY, "XSYN", "USD")
TRADED = (ACME, TARGET, TOKYO, IN_CASH, DELIVERED, CALL, PUT, PERPETUAL)
RECORDS = (*TRADED, YEN, CLOCK)
#: The units each is asked for in: about five thousand dollars' worth.
UNITS = {"ACME": 50, "TARGET": 100, "TOKYO": 100, "ACMEF": 1, "ACMED": 1, "ACME-CALL": 2,
         "ACME-PUT": 2, "COINP": 3}  # fmt: skip
ENDING = {IN_CASH.asset_id, DELIVERED.asset_id, CALL.asset_id, PUT.asset_id}
MERGER = HoldingExchange(
    TARGET.asset_id, (ExchangeLeg(ACME.asset_id, D("0.25"), D("0.9")),), D("1"), "USD",
    reference="merger",
)  # fmt: skip
NAMES = ("ANN", "BEN", "CAT")


@dataclass(frozen=True, slots=True)
class Case:
    """One draw: what each strategy asks for at each look, the prices and the account."""

    seed: int
    asks: Mapping[str, Mapping[int, tuple[Intent, ...]]]
    fails: Mapping[str, int]
    prices: Mapping[str, tuple[Decimal, ...]]
    schedule: RunSchedule
    cash: Decimal
    timing: FillTiming
    judged: JudgedAt
    on_failure: OnFailure
    capped: bool
    rates: FxRates = field(default=NO_RATES)


def _alive(record: InstrumentRecord, look: int) -> bool:
    at = look * STEP
    if record.asset_id in ENDING:
        return at < ENDS
    return record is not TARGET or at < MERGES


def _asked(draw: random.Random, name: str, look: int) -> tuple[Intent, ...]:
    """One thing a strategy may ask for. A price is a part of the market's, until it is asked."""

    live = [record for record in TRADED if _alive(record, look)]
    record = draw.choice(live)
    one, units = record.asset_id, D(UNITS[record.symbol] * draw.randint(1, 4))
    signed, off = units * draw.choice((-1, 1)), D("0.01") * draw.randint(1, 3)
    what = draw.choices(
        ("trade", "target", "cancel", "pair", "limit", "stop", "bracket", "yen"),
        (30, 25, 6, 10, 12, 6, 6, 5),
    )[0]
    if what == "pair" and record is not TOKYO:
        other = draw.choice([each for each in live if each is not record and each is not TOKYO])
        legs = (Leg(one, D(UNITS[record.symbol])), Leg(other.asset_id, D(-UNITS[other.symbol])))
        size = D(draw.choice((-1, 1, 2)))
        return (Intent(name, "PAIR", size, kind=IntentKind.PACKAGE, legs=legs),)
    if what == "target":
        size = D(0) if draw.random() < 0.3 else signed
        return (Intent(name, one, size, kind=IntentKind.TARGET_QUANTITY),)
    if what == "cancel":
        return (Intent(name, one, D(0), kind=IntentKind.CANCEL),)
    if what == "limit":
        price = 1 - off if signed > 0 else 1 + off
        return (Intent(name, one, signed, terms=OrderTerms.limit(price, TimeInForce.GTC)),)
    if what == "stop":
        price = 1 + off if signed > 0 else 1 - off
        return (Intent(name, one, signed, terms=OrderTerms.stop(price)),)
    if what == "bracket":
        name_of = f"exit-{look}"
        return (
            Intent(name, one, -units,
                   terms=OrderTerms.limit(1 + off, TimeInForce.GTC, one_of=name_of)),
            Intent(name, one, -units, terms=OrderTerms.stop(1 - off, one_of=name_of)),
        )  # fmt: skip
    if what == "yen":
        return (Intent(name, YEN.asset_id, D(1000 * draw.choice((-2, -1, 1, 2, 3)))),)
    return (Intent(name, one, signed),)


@cache
def case(seed: int) -> Case:
    draw = random.Random(seed)
    start = (50.0, 25.0, 7000.0, 50.0, 50.0, 3.0, 3.0, 1500.0, 151.0, 1.0)
    wild = draw.choice((0.01, 0.03, 0.09))
    prices: dict[str, list[Decimal]] = {}
    for record, first in zip(RECORDS, start, strict=True):
        price, shown = first, []
        for look in range(1, LOOKS + 1):
            if record is TARGET and (look - 1) * STEP < SPLITS < look * STEP:
                price /= 2
            shown.append(D(str(round(price, 0 if record is TOKYO else 2))))
            if record is not CLOCK:
                much = 4 if record in (CALL, PUT) else 0.1 if record is YEN else 1
                price = max(0.05 * first, price * (1 + draw.gauss(0, wild) * much))
        prices[record.asset_id] = shown
    last = {each.symbol: prices[each.asset_id][int(ENDS // STEP) - 1] for each in TRADED}
    rate = [D(str(round(0.0066 * (1 + draw.gauss(0, 0.02)), 6))) for _ in range(3)]
    fx = [FxRate("JPY", "USD", value, 1.0 + n * 500, "test") for n, value in enumerate(rate)]
    schedule = RunSchedule.of(
        rates=fx,
        fundings=[Funding(D(2_000_000), "JPY", 2.0)],
        distributions=[
            ScheduledDistribution(ACME.asset_id, D("0.40"), "USD", 3 * STEP + 50),
            ScheduledDistribution(TOKYO.asset_id, D(55), "JPY", 7 * STEP + 50),
            ScheduledDistribution(TARGET.asset_id, D("0.10"), "USD", 8 * STEP + 50),
        ],
        funding_rates=[
            ScheduledFundingRate(PERPETUAL.asset_id, D(str(draw.choice((-0.001, 0.002)))), at)
            for at in (4 * STEP + 50, 10 * STEP + 50)
        ],
        splits=[ScheduledSplit(Split(TARGET.asset_id, D(2)), SPLITS)],
        settlements=[
            ScheduledSettlement(ContractSettlement(each.asset_id, last[each.symbol]), ENDS)
            for each in (IN_CASH, DELIVERED)
        ],
        expiries=[
            ScheduledExpiry(OptionExpiry(each.asset_id, last["ACME"]), ENDS) for each in (CALL, PUT)
        ],
        exchanges=[ScheduledExchange(MERGER, MERGES)],
    )
    asks = {
        name: {
            look: tuple(
                intent
                for _ in range(draw.choice((0, 1, 1, 2, 3)))
                for intent in _asked(draw, name, look)
            )
            for look in range(1, LOOKS + 1)
        }
        for name in NAMES
    }
    if seed % 5 == 2:  # the first divides the capital of the other two, as it likes
        for look in range(1, LOOKS + 1, 3):
            moved = D(draw.choice((0, 5_000, 20_000, 60_000)))
            given = Intent("ANN", draw.choice(NAMES[1:]), moved, kind=IntentKind.CAPITAL)
            asks["ANN"][look] = (given, *asks["ANN"][look])
    fails = {name: draw.randint(3, LOOKS) for name in NAMES if draw.random() < 0.15}
    return Case(
        seed, asks, fails, {key: tuple(each) for key, each in prices.items()}, schedule,
        D(draw.choice((8_000, 20_000, 60_000, 500_000))),
        draw.choice((FillTiming.SAME_EVENT, FillTiming.NEXT_EVENT)),
        draw.choice(tuple(JudgedAt)), draw.choice(tuple(OnFailure)), draw.random() < 0.3,
    )  # fmt: skip


class _Random(KeepsState):
    """Asks for what was drawn for it at each of its looks, and fails where it was drawn to."""

    KEEPS = ("seen",)

    def __init__(self, drawn: Case, name: str) -> None:
        self.drawn, self.name, self.seen = drawn, name, 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != CLOCK.asset_id:
            return ()
        self.seen += 1
        if self.drawn.fails.get(self.name) == self.seen:
            raise RuntimeError("drawn to fail")
        now = event.quote.timestamp
        return [
            replace(intent, timestamp=now, terms=self._near(context, intent))
            for intent in self.drawn.asks[self.name].get(self.seen, ())
        ]

    def _near(self, context: Any, intent: Intent) -> OrderTerms:
        """The terms drawn, with each price the part of the market's that it was drawn as."""

        terms = intent.terms
        if terms.limit_price is None and terms.stop_price is None:
            return terms
        market = context.market.price(intent.instrument)
        limit, stop = (
            None if part is None else (market * part).quantize(D("0.01"))
            for part in (terms.limit_price, terms.stop_price)
        )
        return replace(terms, limit_price=limit, stop_price=stop)


def _every_day(name: str) -> MarketCalendar:
    window = (SessionWindow(time(0), time(23, 59, 59)),)
    return MarketCalendar(name, "UTC", dict.fromkeys(range(7), window))


def _registry(registry: InstrumentRegistry, drawn: Case) -> InstrumentRegistry:
    """Margined together; and, one case in three, a share nobody may trade for two looks."""

    if drawn.seed % 3 == 1:
        halt = TradingHalt(6 * STEP + 40, 8 * STEP + 40, asset_id=ACME.asset_id)
        registry = declare_trading_controls(registry, TradingControls(halts=(halt,)))
    return declare_margin_model(registry, PerPositionMargin())


def inputs_of(drawn: Case) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        budget = replace(
            pipeline.budget, keep_results=True, currency="USD",
            enforce_strategy_budgets=drawn.seed % 3 == 0,
            allocator="ANN" if drawn.seed % 5 == 2 else "",
        )  # fmt: skip
        fee = PercentageCommission(D("0.0005"))
        pipeline = replace(
            pipeline, budget=budget, starting_cash=drawn.cash, judged_at=drawn.judged,
            on_failure=drawn.on_failure, also_settles=frozenset({"JPY"}),
            simulator=replace(pipeline.simulator, commission_model=fee),
            instruments=_registry(pipeline.instruments, drawn),
            calendars=VenueCalendars({name: _every_day(name) for name in ("USD", "JPY", "XFXV")}),
        )  # fmt: skip
        half = SharedLiquidityCap(D("0.5"), sizes_required=False)
        policy = half if drawn.capped else config.fill_policy
        return replace(config, pipeline=pipeline, fill_policy=policy)

    quotes = [
        Quote(record.asset_id, look * STEP + place, price, price, D(300), D(300), record.exchange,
              record.currency)
        for look in range(1, LOOKS + 1) for place, record in enumerate(RECORDS)
        if _alive(record, look)
        for price in (drawn.prices[record.asset_id][look - 1],)
    ]  # fmt: skip
    return book(
        RECORDS, quotes, lambda: {name: _Random(drawn, name) for name in NAMES},
        capital=dict.fromkeys(NAMES, drawn.cash), subscriptions=("quotes",), timing=drawn.timing,
        schedule=drawn.schedule, configure=configured,
    )  # fmt: skip


def _rates(drawn: Case) -> FxRates:
    rates = NO_RATES
    for entry in drawn.schedule.entries:
        if isinstance(entry.item, FxRate):
            rates = rates.with_rate(entry.item)
    return rates


def check(run: RunState, drawn: Case) -> None:
    """What holds of any of them, at its end."""

    pipeline = run.pipeline
    allocation, portfolio = pipeline.allocation, pipeline.portfolio
    for record in TRADED:
        shares = AllocationEngine.shares_of(allocation, record.asset_id)
        position = portfolio.positions.get(record.asset_id)
        whole = D(0) if position is None else position.quantity
        assert abs(sum((held for _, held in shares), D(0)) - whole) < D("1E-6"), record.symbol
        if not _alive(record, LOOKS):
            assert shares == () and whole == 0, f"{record.symbol} is over and still held"
            assert pipeline.oms.working_orders_for(record.asset_id) == ()
    working = {str(order_id.value) for order_id in pipeline.oms.active_orders}
    assert set(allocation.contributions) <= working
    assert {key for key, amount in allocation.reservations.items() if amount} <= working
    # What each has made, against what the account has.
    rates, units = _rates(drawn), portfolio.account.currency_units
    nobodys = CurrencyAmounts()
    for booked in portfolio.ledger.transactions:
        if booked.type is TransactionType.DEPOSIT:
            nobodys = nobodys.add(booked.quantity, booked.currency)
    at = run.current_timestamp
    worth = PortfolioValuation.snapshot(portfolio, at, "USD", rates).equity
    gained = worth - nobodys.total_in("USD", rates, at, units=units)[0]
    results = RunEngine.strategy_results(run, rates)
    assert results is not None
    made = sum((each.made for each in results if each.made is not None), D(0))
    assert abs(made - gained) < D("0.50"), f"made {made}, gained {gained}"


def finished(drawn: Case) -> RunState:
    inputs = inputs_of(drawn)
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip
    assert {each.strategy_id for each in run.strategy_failures} <= set(drawn.fails)
    return run


@pytest.mark.parametrize("seed", range(40))
def test_whatever_they_do_it_adds_up(seed: int) -> None:
    drawn = case(seed)
    check(finished(drawn), drawn)


@pytest.mark.parametrize("seed", [seed for seed in range(40, 50) if not case(seed).fails][:6])
def test_every_driver_does_the_same(seed: int) -> None:
    """The backtest, a replay stopped half way, and a paper session of the same records."""

    drawn = case(seed)
    check(through_every_driver(inputs_of(drawn)), drawn)


@pytest.mark.parametrize("seed", range(46, 58))
def test_a_replay_stopped_anywhere_ends_the_same(seed: int) -> None:
    drawn = case(seed)
    inputs = inputs_of(drawn)
    whole = digest_run(inputs.uninterrupted()).result_id
    records = len(inputs.dataset.records)
    for at in random.Random(seed).sample(range(1, records), 5):
        saved = json.loads(serialize(capture_replay(inputs.paused(at))))
        assert digest_run(inputs.resumed(read_replay(saved))).result_id == whole, at
