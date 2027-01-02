"""What the experiments share: numbers drawn alike on every host, markets, books, and every driver.

Prices here are **simulated** unless an experiment says they are recorded. A simulated market is
drawn from a seed by a rule the experiment states, so what is true of it is known, and an experiment
that finds it is a test of the engine and says nothing of any market. Draws use only the arithmetic
IEEE 754 rounds correctly, so every host draws the same prices to the last bit.

``every_driver`` takes a run through each environment and holds them to each other. What a run went
through is kept in :data:`THROUGH`, which the register reads: a workflow is listed because it ran.
"""

from __future__ import annotations

import functools
import json
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any, Final
from zoneinfo import ZoneInfo

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.alt_data import build_observation_set, delivery_schedule
from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    ExecutionPlan,
    MarketDataset,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.common.point_in_time import VisibilityRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
)
from alphalab.execution.policy import FillPolicy, FillTiming, ImmediateFill, RestRemainder
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.controls import TradingControls
from alphalab.instrument.margin import MarginModel
from alphalab.instrument.membership import HistoricalUniverse
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    declare_trading_controls,
    register_instruments,
    register_universe,
)
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.source import SequenceSource
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.account import Account
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.runtime import VenueCalendars
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import capture
from alphalab.runtime.session import TradingSession
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import StrategyProtocol
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import context_factory
from tests.regression.v4_2_1_workloads import Inputs
from tests.regression.v4_3_0_workloads import RoutedInputs
from tests.unit.alt_data.pit_harness import SOURCE, observation

D: Final = Decimal
DAY: Final = 86_400.0
HOUR: Final = 3_600.0
MINUTE: Final = 60.0
CASH: Final = D(1_000_000)

_MOST: Final = D(10) ** 13
#: Limits that nothing here comes near, in any currency: what an experiment limits, it states.
WIDE: Final = RiskLimits(
    order_size=OrderSizeLimit(_MOST, _MOST),
    position=PositionLimit(_MOST, _MOST),
    exposure=ExposureLimit(_MOST, _MOST),
    leverage=LeverageLimit(D(1000)),
    margin=MarginLimit(D(1)),
    daily_loss=DailyLossLimit(_MOST, "UTC"),
    drawdown=DrawdownLimit(D(1)),
)

#: The workflows an iteration's runs went through, in the order they first did.
THROUGH: Final[dict[str, None]] = {}


def went_through(*workflows: str) -> None:
    THROUGH.update(dict.fromkeys(workflows))


# -- numbers -------------------------------------------------------------------


class Draw:
    """Draws alike on every host: no logarithm, no root, no sine."""

    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)

    def unit(self) -> float:
        return self._random.random()

    def normal(self, scale: float = 1.0) -> float:
        """Twelve uniforms less six: mean nothing, deviation one, and never beyond six."""

        total = 0.0
        for _ in range(12):
            total += self._random.random()
        return scale * (total - 6.0)

    def chance(self, probability: float) -> bool:
        return self._random.random() < probability

    def pick[T](self, among: Sequence[T]) -> T:
        return among[int(self._random.random() * len(among))]


def to_grid(value: float | Decimal, step: str = "0.01") -> Decimal:
    """``value`` to the nearest multiple of ``step``."""

    grid = D(step)
    held = value if isinstance(value, Decimal) else D(repr(value))
    return (held / grid).quantize(D(1), rounding=ROUND_HALF_EVEN) * grid


# -- time ----------------------------------------------------------------------


def window(opens: str, closes: str) -> SessionWindow:
    return SessionWindow(time.fromisoformat(opens), time.fromisoformat(closes))


def hours(
    venue: str, zone: str, *windows: tuple[str, str], days: Iterable[int] = range(5), **more: Any
) -> MarketCalendar:
    """A venue's week, the same on each of its days."""

    held = tuple(window(*each) for each in windows)
    return MarketCalendar(venue, zone, dict.fromkeys(days, held), **more)


def at(zone: str, day: str | date, clock: str) -> float:
    """An instant by its date and wall clock in ``zone``."""

    on = date.fromisoformat(day) if isinstance(day, str) else day
    return datetime.combine(on, time.fromisoformat(clock), ZoneInfo(zone)).timestamp()


def sessions(calendar: MarketCalendar, first: str, count: int) -> list[date]:
    """The first ``count`` days from ``first`` on that ``calendar`` trades."""

    day, found = date.fromisoformat(first), list[date]()
    while len(found) < count:
        if calendar.is_trading_day(day):
            found.append(day)
        day += timedelta(days=1)
    return found


# -- markets -------------------------------------------------------------------


def share(
    symbol: str, venue: str = "XNYS", currency: str = "USD", **terms: Any
) -> InstrumentRecord:
    return InstrumentRecord(symbol, AssetType.EQUITY, venue, currency, **terms)


#: Where currencies are dealt, and each one's own calendar: every weekday, for want of a list.
FX_VENUE: Final = hours("XFXV", "UTC", ("00:00", "23:59"))


def money(currency: str) -> MarketCalendar:
    """A currency's calendar: every weekday."""

    return hours(currency, "UTC", ("00:00", "23:59"))


def spot(base: str, quote_currency: str, days: int = 2) -> InstrumentRecord:
    """A currency pair dealt for value ``days`` business days on."""

    rule = FxValueDateRule(days, (base, quote_currency), (base, quote_currency))
    return InstrumentRecord(
        base + quote_currency, AssetType.FOREX, "XFXV", quote_currency,
        terms=FxTerms(base, quote_currency, FxKind.SPOT, rule),
    )  # fmt: skip


def bar(
    record: InstrumentRecord | str,
    stamp: float,
    close: Decimal | float | str,
    *,
    opens: Decimal | float | str | None = None,
    volume: int = 1_000_000,
    timeframe: TimeFrame = TimeFrame.D1,
    high: Decimal | None = None,
    low: Decimal | None = None,
) -> Bar:
    """A bar that opens at ``opens`` and closes at ``close``, and goes no further unless told."""

    asset = record if isinstance(record, str) else record.asset_id
    last = close if isinstance(close, Decimal) else D(str(close))
    first = last if opens is None else opens if isinstance(opens, Decimal) else D(str(opens))
    top = max(first, last) if high is None else high
    bottom = min(first, last) if low is None else low
    return Bar(asset, stamp, first, top, bottom, last, D(volume), None, None, timeframe)


def quote(
    record: InstrumentRecord, stamp: float, bid: Decimal, ask: Decimal, size: int = 1000
) -> Quote:
    return Quote(
        record.asset_id, stamp, bid, ask, D(size), D(size), record.exchange, record.currency
    )


def known(
    name: str, rows: Iterable[tuple[str, str, Decimal | float | str, float, float]], **more: Any
) -> tuple[Any, ...]:
    """Readings a strategy is told of when they could be known, and not before.

    Each row is what it is about, what it measures, what it says, when that was so and when anyone
    could know it. A second row about the same at the same instant revises the first.
    """

    made, seen = [], dict[tuple[str, str, float], int]()
    for subject, metric, value, observed, at_ in rows:
        revision = seen.get((subject, metric, observed), -1) + 1
        seen[subject, metric, observed] = revision
        made.append(
            observation(subject, metric, str(value), observed, at_, revision=revision, **more)
        )
    held = delivery_schedule(build_observation_set(name, made, SOURCE), VisibilityRule.PUBLICATION)
    assert held.unverified == 0
    return held.deliveries


# -- books ---------------------------------------------------------------------


@dataclass(frozen=True)
class Book:
    """An account, what it may trade and what happens to it: everything a run needs but strategies.

    Attributes:
        records: The instruments.
        data: What the market shows, in any order.
        cash: What the account starts with, in ``currency``.
        settles: Other currencies it keeps.
        schedule: What happens at an instant beside the market's records.
        costs: What a fill costs.
        policy, timing, remainder: How orders are filled.
        limits: What risk allows; the harness's permissive ones unless stated.
        calendars: Each venue's sessions.
        shorts: Whether it may be short.
        whole: Whether it trades whole units.
        execution, queue: An execution plan, and a queue, where it has one.
        controls, margin: What the venues declare, and how the account is margined.
        universes: Who was in what, when, and what became of what left.
        capital: What each strategy is given; the whole of the cash each, unless stated.
        pipeline: Anything else of the pipeline's configuration.
        run: Anything else of the run's.
    """

    records: Sequence[InstrumentRecord]
    data: Sequence[Any]
    cash: Decimal = CASH
    currency: str = "USD"
    settles: frozenset[str] = frozenset()
    schedule: RunSchedule = EMPTY_SCHEDULE
    costs: ExecutionCostModel = FREE
    policy: FillPolicy = field(default_factory=ImmediateFill)
    timing: FillTiming = FillTiming.NEXT_EVENT
    remainder: RestRemainder | None = None
    limits: RiskLimits | None = None
    calendars: VenueCalendars | None = None
    shorts: bool = True
    whole: bool = False
    execution: ExecutionPlan | None = None
    queue: Any = None
    controls: TradingControls | None = None
    universes: Sequence[HistoricalUniverse] = ()
    margin: MarginModel | None = None
    capital: Mapping[str, Decimal] | None = None
    account: Mapping[str, Any] = field(default_factory=dict)
    pipeline: Mapping[str, Any] = field(default_factory=dict)
    run: Mapping[str, Any] = field(default_factory=dict)

    def inputs(
        self,
        make: Callable[[], Mapping[str, StrategyProtocol]],
        *,
        topics: Iterable[str] = ("slices",),
        settings: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> Inputs:
        """The book and the strategies ``make`` builds, by id, ready for every driver."""

        names = tuple(make())
        capital = (
            dict(self.capital) if self.capital is not None else dict.fromkeys(names, self.cash)
        )
        ordered = sorted(self.data, key=lambda item: item.timestamp)
        start = ordered[0].timestamp - 1.0
        # What an account may buy is what its cash and its margin pay for, however it has grown.
        wide = D(10) ** 13
        more = dict(self.pipeline)
        budget = CapitalBudget(
            wide, wide, D(0), capital, currency=self.currency,
            allocator=more.pop("allocator", ""),
            enforce_strategy_budgets=more.pop("enforce_strategy_budgets", False),
        )  # fmt: skip
        if self.calendars is not None:
            more["calendars"] = self.calendars
        registry = register_instruments(InstrumentRegistry(), self.records)
        if self.controls is not None:
            registry = declare_trading_controls(registry, self.controls)
        if self.margin is not None:
            registry = declare_margin_model(registry, self.margin)
        for universe in self.universes:
            registry = register_universe(registry, universe)
        config = RunConfig(
            pipeline=ExecutionPipelineConfig(
                account=Account("EXPERIMENT", self.currency, "Experiment", start, **self.account),
                starting_cash=self.cash,
                budget=budget,
                allocation_constraints=AllocationConstraints(
                    allow_shorting=self.shorts, enforce_integer_quantities=self.whole
                ),
                risk_limits=self.limits or WIDE,
                simulator=ExecutionSimulator(cost_model=self.costs),
                currency=self.currency,
                also_settles=self.settles,
                instruments=registry,
                fill_timing=self.timing,
                remainder=self.remainder,
                **more,
            ),
            mode=ExecutionMode.BACKTEST,
            fill_policy=self.policy,
            seed=45,
            start_timestamp=start,
            compile_analytics=False,
            **self.run,
        )
        heard = frozenset(topics)

        def running() -> RuntimeState:
            state = create_runtime()
            for name, strategy in make().items():
                state = start_strategy(
                    state, name, strategy, config=dict((settings or {}).get(name, {})),
                    subscriptions=heard, at=start,
                )  # fmt: skip
            return state

        return RoutedInputs(
            config=config,
            dataset=MarketDataset.of("EXPERIMENT", ordered),
            strategies=running,
            contexts=context_factory,
            instances=make,
            schedule=self.schedule,
            execution=self.execution,
            queue=self.queue,
        )


# -- drivers -------------------------------------------------------------------


def _backtest(inputs: Inputs, config: RunConfig) -> BacktestResult:
    return BacktestEngine.run(
        config, inputs.dataset, inputs.strategies(), inputs.contexts, schedule=inputs.schedule,
        execution=inputs.execution, queue=inputs.queue,
    )  # fmt: skip


def backtest(inputs: Inputs) -> RunState:
    """One backtest, none of whose strategies failed."""

    went_through("backtest")
    run: RunState = _backtest(inputs, inputs.config).run
    assert run.strategy_failures == (), run.strategy_failures[0]
    return run


#: The one strategy of a run that has one, by name.
IDEA: Final = "IDEA"


def alone(book: Book, make: Callable[[], StrategyProtocol], topics: Iterable[str]) -> Inputs:
    """The book with one strategy, by the name :data:`IDEA`."""

    return book.inputs(lambda: {IDEA: make()}, topics=topics or ("slices",))


def play(book: Book, make: Callable[[], StrategyProtocol], *topics: str) -> RunState:
    """One backtest of one strategy, told of ``topics``: of complete instants, unless stated."""

    return backtest(alone(book, make, topics))


def play_everywhere(book: Book, make: Callable[[], StrategyProtocol], *topics: str) -> RunState:
    """:func:`play`, through every driver."""

    return every_driver(alone(book, make, topics))


def _kept(state: RunState) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(serialize(capture(state)))
    del payload["mode"]
    return payload


def every_driver(inputs: Inputs) -> RunState:
    """The backtest, once every other environment is known to do the same.

    Twice as a backtest; as a replay, uninterrupted; stopped half way, written to text, read into
    strategies built afresh and finished; and, where no plan and no queue is the driver's to hold,
    as a paper session of the same records.
    """

    run = backtest(inputs)
    first = _backtest(inputs, inputs.config)
    again = digest_run(first).result_id
    assert again == digest_run(_backtest(inputs, inputs.config)).result_id
    replayed = inputs.uninterrupted()
    assert _kept(replayed.run) == _kept(run)
    went_through("replay")
    text = serialize(capture_replay(inputs.paused(len(inputs.dataset.records) // 2)))
    resumed = inputs.resumed(from_primitives(deserialize(text)))
    assert digest_run(resumed).result_id == digest_run(replayed).result_id
    went_through("replay paused, saved, restored and finished")
    if inputs.execution is None and inputs.queue is None:
        session = TradingSession.run(
            replace(inputs.config, mode=ExecutionMode.PAPER),
            SequenceSource.from_records(inputs.dataset.dataset_id, inputs.dataset.records),
            inputs.strategies(),
            inputs.contexts,
            schedule=inputs.schedule,
        )
        assert _kept(RunEngine.finalize(session)) == _kept(run)
        went_through("paper session")
    assert len(run.pipeline.fills), "a run that never trades shows nothing"
    return run


# -- what a run did, read from its fills and worked out again here ---------------


def order(
    sid: str, record: InstrumentRecord, quantity: Decimal | int, now: float, **more: Any
) -> Intent:
    return Intent(sid, record.asset_id, D(quantity), timestamp=now, **more)


def ask(record: InstrumentRecord, quantity: Decimal | int, now: float, **more: Any) -> Intent:
    """:func:`order`, by the one strategy of a run that has one."""

    return order(IDEA, record, quantity, now, **more)


def instance(run: RunState, sid: str) -> Any:
    """The strategy itself as the run left it."""

    return run.pipeline.strategy.strategies[sid].instance


def held(run: RunState, record: InstrumentRecord) -> Decimal:
    """What the run holds of an instrument at its end."""

    position = run.pipeline.portfolio.positions.get(record.asset_id)
    return D(0) if position is None else position.quantity


def cash(run: RunState, currency: str = "USD") -> Decimal:
    return run.pipeline.portfolio.cash.balance(currency)


def bought(
    run: RunState, record: InstrumentRecord
) -> list[tuple[float, Decimal, Decimal, Decimal]]:
    """Each fill of an instrument: when, its signed quantity, its price and what it cost."""

    return [
        (fill.filled_at, fill.quantity if fill.side.name == "BUY" else -fill.quantity, fill.price,
         fill.commission)
        for fill in run.pipeline.fills
        if fill.asset_id == record.asset_id
    ]  # fmt: skip


def worth(run: RunState, data: Iterable[Any], *records: InstrumentRecord) -> Decimal:
    """The account's dollars, and what it holds of shares in dollars at the last bar of each."""

    last = {each.asset_id: each.close for each in sorted(data, key=lambda b: b.timestamp)}
    return cash(run) + sum((held(run, r) * last[r.asset_id] for r in records), D(0))


def curve(run: RunState, data: Iterable[Any], *records: InstrumentRecord) -> list[Decimal]:
    """What an account of dollars and shares was worth after each instant, from its fills alone."""

    shares = {r.asset_id for r in records}
    fills = sorted(
        ((f.filled_at, f.asset_id, f.quantity if f.side.name == "BUY" else -f.quantity, f.price,
          f.commission) for f in run.pipeline.fills if f.asset_id in shares),
        key=lambda f: f[0],
    )  # fmt: skip
    money, units, last = run.config.pipeline.starting_cash, dict[str, Decimal](), {}
    made: dict[float, Decimal] = {}
    for each in sorted(data, key=lambda b: b.timestamp):
        last[each.asset_id] = each.close
        while fills and fills[0][0] <= each.timestamp:
            _, asset, quantity, price, cost = fills.pop(0)
            units[asset] = units.get(asset, D(0)) + quantity
            money -= quantity * price + cost
        made[each.timestamp] = money + sum((q * last[a] for a, q in units.items() if q), D(0))
    return list(made.values())


def paid_in_shares(run: RunState, *records: InstrumentRecord) -> Decimal:
    """What buying and selling the shares took out of the account, costs included."""

    return sum(
        (
            quantity * price + cost
            for record in records
            for _, quantity, price, cost in bought(run, record)
        ),
        D(0),
    )


# -- recorded data (``tests/experiments/data``, each file with its source) -----


_DATA: Final = Path(__file__).resolve().parent / "data"


@functools.cache
def _recorded(name: str) -> Mapping[str, Any]:
    held: dict[str, Any] = json.loads((_DATA / f"{name}.json").read_text(encoding="utf-8"))
    return held


def _day(text: str) -> date:
    return datetime.strptime(text, "%y%m%d" if len(text) == 6 else "%Y%m%d").date()


def recorded_rates(currency: str) -> list[tuple[date, Decimal]]:
    """The Federal Reserve's noon rate, the last of each week of 2023 to 2025, as it is quoted."""

    file = _recorded("exchange_rates")
    values = file["rates"][currency].split()
    return [(_day(day), D(v)) for day, v in zip(file["dates"].split(), values, strict=True)]


def policy_rate(currency: str, on: date) -> Decimal:
    """A central bank's rate in force on a day, percent a year."""

    steps = _recorded("policy_rates")["rates"][currency]["from"]
    in_force = [value for start, value in steps.items() if date.fromisoformat(start) <= on]
    return D(in_force[-1])


def recorded_yields(kind: str) -> list[tuple[date, dict[str, Decimal]]]:
    """The Treasury's par yields by tenor, percent a year, ``nominal`` or ``real``."""

    file = _recorded("treasury_yields")
    tenors = file[f"{kind}_tenors"].split()
    return [
        (_day(day), {t: D(v) / 100 for t, v in zip(tenors, row.split(), strict=True) if v != "-"})
        for day, row in file[kind].items()
    ]


def recorded_crude() -> list[tuple[date, Decimal, Decimal, Decimal]]:
    """The three nearest crude oil futures of each day, 24 February to 26 June 2020."""

    file = _recorded("crude_futures_2020")
    columns = (file[name].split() for name in ("dates", "first", "second", "third"))
    return [(_day(d), D(a), D(b), D(c)) for d, a, b, c in zip(*columns, strict=True)]


def recorded_prices_index() -> Mapping[str, Any]:
    """Consumer prices by month, the days they were released, and the month that never was."""

    return _recorded("consumer_prices")
