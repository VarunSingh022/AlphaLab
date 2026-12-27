"""How large one run can grow, and what it costs there (v4.4, W28; ledger LIM-006).

A run can be large in the assets it holds, the strategies it runs, the venues it
trades on, the records it has read, the orders it has placed or has waiting, the
fills it has yet to settle and, live, the orders it has sent. Each is an axis here.
Along each the same workload is grown to several sizes, and at each size this
reports:

* what the **next record** costs: one nobody trades on, and one an order is placed and
  filled on. The time is CPU time judged by ``_stable_timing`` -- the collector paused,
  the fastest of three stretches of ``STRETCH`` records -- and beside it are the Python
  calls a record makes, counted by the interpreter's own profiler. The count is the
  same on every host, so growth in it is the code's and not the machine's;
* what a record cost **on the way there**, on average, the collector running and with
  what a run does once in a while: closed orders packed, a map compacted;
* the most memory the process held. Each size runs in a process of its own, so the
  figure is that size's, and what one more of the axis's things adds is read from the
  two largest.

The next record should cost the same at any size. The benchmark fails when it does
not: when at an axis's largest size it takes more than ``MAX_GROWTH`` times what it
takes at the smallest, or makes more than ``MAX_CALLS_GROWTH`` times the calls.

``python benchmarks/benchmark_scale_envelope.py`` runs sizes a shared runner finishes
in about a minute. ``--envelope`` runs the full ones, which go past every size
measured before v4.4 -- 10,000 assets, 1,000 strategies, 100 venues and 1.26 million
records -- and takes about 20 minutes and 2 GB; run it alone.
``--axis NAME`` runs one, and ``--json PATH`` keeps the readings.

What this is not. Every record is made here and handed to the engine by a call, so it
says what the library costs and nothing about a feed, a network, a venue or a
deployment. ``benchmark_event_rates.py`` says how fast one process takes events in.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import subprocess
import sys
import time as clock
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from decimal import Decimal
from itertools import batched
from pathlib import Path
from typing import Any, Final
from uuid import UUID

if sys.platform != "win32":
    # Windows keeps no resource usage; the benchmarks run on Linux and macOS.
    import resource

sys.path.insert(0, str(Path(__file__).resolve().parent))

import benchmark_universe_scaling as book
from _stable_timing import SAMPLES, fastest

from alphalab.broker.broker import BrokerEngine
from alphalab.broker.events import BrokerEvent, OrderSubmitted
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.order import BrokerOrder, BrokerOrderStatus
from alphalab.broker.paper import PaperBroker
from alphalab.broker.state import BrokerState
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.costs import FREE
from alphalab.execution.policy import FillTiming
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.risk.limits import ClassificationLimit
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionRouting
from alphalab.runtime.live import LiveSession
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import ExecutionMode, RunEngine
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

D = Decimal

#: Records in one timed stretch, and in the one counted.
STRETCH: Final = 200
#: What the next record may cost at an axis's largest size, in times what it costs at
#: the smallest: in CPU time, which a shared runner blurs, and in calls.
MAX_GROWTH: Final = 2.0
MAX_CALLS_GROWTH: Final = 1.25
#: 27 March 2024, 15:00 in New York: a Wednesday inside every session used here.
NOON: Final = 1_711_566_000.0
#: Seconds from one quote to the next.
APART: Final = 0.05
#: What a run that bounds its histories keeps of each.
BOUNDED: Final = RetentionPolicy(market_history=500, steps=500, audit_events=500, results=500)
ONE: Final = D(1)
PLENTY: Final = D(1_000_000)
_ID: Final = book.STRATEGY_ID


# -- what the runs are made of ------------------------------------------------


@dataclass
class _Mind:
    """What a run's strategies are doing: one object, which every one of them asks."""

    buying: bool = True
    #: How many are bought at a time; sold, when negative.
    size: Decimal = ONE
    terms: OrderTerms = MARKET


class _Trader(BaseStrategy):
    """Trades whatever it is shown, while its run is trading."""

    def __init__(self, strategy_id: str, mind: _Mind) -> None:
        self._id, self._mind = strategy_id, mind

    def _asked(self, asset_id: str, at: float) -> Iterable[Intent]:
        mind = self._mind
        if not mind.buying:
            return ()
        return (Intent(self._id, asset_id, mind.size, timestamp=at, terms=mind.terms),)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._asked(event.quote.asset_id, event.quote.timestamp)

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._asked(event.bar.asset_id, event.bar.timestamp)


class _Tape:
    """Quotes, one every ``APART`` seconds, each moving its own asset's price."""

    def __init__(self) -> None:
        self._count = 0
        self._quoted = Counter[str]()

    def quote(self, asset_id: str, currency: str = "USD") -> MarketRecord:
        at, mid = NOON + APART * self._count, D(100 + self._quoted[asset_id] % 7)
        self._count += 1
        self._quoted[asset_id] += 1
        half = D("0.01")
        quote = Quote(asset_id, at, mid - half, mid + half, PLENTY, PLENTY, "XNYS", currency)
        return MarketRecord(f"Q-{self._count}", at, quote)


def _asset(index: int) -> str:
    return str(UUID(int=index + 1, version=4))


def _runtime(
    strategies: Mapping[str, BaseStrategy], topics: Callable[[str], frozenset[str]]
) -> RuntimeState:
    """Every strategy registered, started and subscribed to its ``topics``."""

    state = create_runtime()
    for strategy_id, strategy in strategies.items():
        state = register_strategy(state, strategy_id, strategy)
    running = {}
    for strategy_id, held in state.strategies.items():
        held, _ = RuntimeSupervisor.configure(held, {}, 1.0)
        held, _ = RuntimeSupervisor.initialize(held, 1.1)
        held, _ = RuntimeSupervisor.subscribe(held, topics(strategy_id), 1.2)
        held, _ = RuntimeSupervisor.start(held, 1.3)
        running[strategy_id] = held
    return RuntimeState(strategies=running)


def _registry(records: Iterable[InstrumentRecord]) -> InstrumentRegistry:
    return register_instruments(InstrumentRegistry(), tuple(records))


class _Run:
    """One workload, grown to a size by ``growing`` and carried on by ``after``."""

    #: Records in a timed stretch, and the orders one that trades places.
    stretch: int = STRETCH
    #: What the strategies ask for while the run grows, and on each record that trades.
    grows_by: _Mind = _Mind()
    asks: _Mind = _Mind()

    def __init__(
        self,
        growing: Iterable[MarketRecord],
        after: Callable[[], MarketRecord],
        *,
        strategies: Callable[[_Mind], RuntimeState] | None = None,
        **changes: Any,
    ) -> None:
        self.mind = _Mind()
        self.growing, self._after = growing, after
        one = {_ID: _Trader(_ID, self.mind)}
        runtime = strategies(self.mind) if strategies else _runtime(one, lambda _: frozenset("*"))
        base = book._config()
        self.config = replace(base, pipeline=replace(base.pipeline, **changes))
        self.state = self.begin(runtime)

    def begin(self, runtime: RuntimeState) -> Any:
        return RunEngine.initialize(self.config, runtime)

    def advance(self, record: MarketRecord) -> None:
        self.state, _ = RunEngine.advance(self.state, record, book._context)

    @property
    def pipeline(self) -> Any:
        """The execution pipeline's own state, which every count is read from."""

        return self.state.pipeline

    def play(self, records: Iterable[MarketRecord], mind: _Mind) -> None:
        self.mind.buying, self.mind.size, self.mind.terms = mind.buying, mind.size, mind.terms
        for record in records:
            self.advance(record)

    def settle(self) -> None:
        """Whatever the last of what it grew by still waits for."""

    def quiet(self) -> Callable[[], None]:
        """A stretch nobody trades on, its records already made."""

        records = [self._after() for _ in range(self.stretch)]
        return lambda: self.play(records, _Mind(buying=False))

    def trades(self) -> Callable[[], None]:
        """A stretch with an order placed and filled for each of its records."""

        records = [self._after() for _ in range(self.stretch)]
        return lambda: self.play(records, self.asks)


# -- the axes -----------------------------------------------------------------


def _assets(size: int) -> _Run:
    """Every one held, in a book whose sectors may each be a tenth of what it holds."""

    tape = _Tape()
    records = [
        InstrumentRecord(
            f"S{i:06d}", AssetType.EQUITY, f"X{i % 100:03d}", "USD", sector=f"Sector {i % 11}"
        )
        for i in range(size)
    ]
    ids, turn = [record.asset_id for record in records], iter(range(10**12))
    limits = replace(
        book._config().pipeline.risk_limits,
        classification=(ClassificationLimit("sector", max_gross=book.HUGE),),
    )
    return _Run(
        (tape.quote(asset_id) for asset_id in ids),
        lambda: tape.quote(ids[next(turn) * 7 % size]),
        instruments=_registry(records),
        risk_limits=limits,
        retention=BOUNDED,
    )


def _strategies(size: int) -> _Run:
    """Each hearing one asset, with a budget of its own that is enforced."""

    tape, turn = _Tape(), iter(range(10**12))
    ids = [str(UUID(int=0x10_0000 + index, version=4)) for index in range(size)]
    hears = {strategy_id: _asset(index) for index, strategy_id in enumerate(ids)}
    budget = replace(
        book._config().pipeline.budget,
        strategy_budgets=dict.fromkeys(ids, PLENTY),
        enforce_strategy_budgets=True,
    )
    return _Run(
        (tape.quote(hears[strategy_id]) for strategy_id in ids),
        lambda: tape.quote(hears[ids[next(turn) * 7 % size]]),
        strategies=lambda mind: _runtime(
            {strategy_id: _Trader(strategy_id, mind) for strategy_id in ids},
            lambda strategy_id: frozenset({f"quotes:{hears[strategy_id]}"}),
        ),
        budget=budget,
        retention=BOUNDED,
    )


def _calendar(name: str, holiday: int = 0) -> MarketCalendar:
    session = (SessionWindow(time(9, 30), time(16, 0)),)
    closed = date(2024, 4, 1) + timedelta(days=holiday)
    return MarketCalendar(
        name, "America/New_York", dict.fromkeys(range(5), session), frozenset({closed})
    )


_T_PLUS_2: Final = SettlementRule(SettlementBasis.TRADING_DAYS, 2)


def _venues(size: int) -> _Run:
    """One asset on each, every trade settling two of its own venue's trading days later."""

    tape, turn = _Tape(), iter(range(10**12))
    names = [f"V{i:04d}" for i in range(size)]
    records = [
        InstrumentRecord(f"ON-{name}", AssetType.EQUITY, name, "USD", settlement=_T_PLUS_2)
        for name in names
    ]
    ids = [record.asset_id for record in records]
    calendars = {name: _calendar(name, i % 200) for i, name in enumerate(names)}
    return _Run(
        (tape.quote(asset_id) for asset_id in ids),
        lambda: tape.quote(ids[next(turn) * 7 % size]),
        instruments=_registry(records),
        calendars=VenueCalendars(calendars),
        retention=BOUNDED,
    )


def _one_asset(size: int, **changes: Any) -> _Run:
    tape, asset = _Tape(), _asset(0)
    return _Run((tape.quote(asset) for _ in range(size)), lambda: tape.quote(asset), **changes)


def _records(size: int) -> _Run:
    """Read by a run that keeps the last few hundred of everything."""

    run = _one_asset(size, retention=BOUNDED)
    run.grows_by = _Mind(buying=False)
    return run


def _history(size: int) -> _Run:
    """Read by a run that keeps every one, and every step."""

    run = _one_asset(size)
    run.grows_by = _Mind(buying=False)
    return run


def _orders(size: int) -> _Run:
    """Placed and filled, one a record, by a run that bounds its histories."""

    return _one_asset(size, retention=BOUNDED)


def _waiting(size: int) -> _Run:
    """Limit orders resting far below the market, each in an asset of its own."""

    tape, last = _Tape(), _asset(size)
    run = _Run(
        (tape.quote(_asset(index)) for index in range(size)),
        lambda: tape.quote(last),
        retention=BOUNDED,
    )
    run.grows_by = _Mind(terms=OrderTerms.limit(D(50), TimeInForce.GTC))
    return run


def _unsettled(size: int) -> _Run:
    """Fills in one asset, none of them due to settle for two trading days."""

    record = InstrumentRecord("ACME", AssetType.EQUITY, "XNYS", "USD", settlement=_T_PLUS_2)
    tape = _Tape()
    return _Run(
        (tape.quote(record.asset_id) for _ in range(size)),
        lambda: tape.quote(record.asset_id),
        instruments=_registry([record]),
        calendars=VenueCalendars({"XNYS": _calendar("XNYS")}),
        retention=BOUNDED,
    )


def _rates(at: float) -> FxRates:
    moved = D(int(at / APART) % 7) / 1000
    there = FxRate("EUR", "USD", D("1.10") + moved, at, "BENCH")
    return FxRates.of((there, FxRate("USD", "EUR", D("0.90") + moved, at, "BENCH")))


class _Currencies(_Run):
    """A run given the euro's rate with every record."""

    def begin(self, runtime: RuntimeState) -> Any:
        state, half = super().begin(runtime), self.config.pipeline.starting_cash / 2
        funded, _ = ExecutionPipeline.convert_cash(
            state.pipeline, half, "USD", "EUR", _rates(NOON), NOON
        )
        return replace(state, pipeline=funded)

    def advance(self, record: MarketRecord) -> None:
        self.state, _ = RunEngine.advance(
            self.state, record, book._context, rates=_rates(record.timestamp)
        )


def _currencies(size: int) -> _Run:
    """Names held, half of them in euros at a rate that moves with every record."""

    tape, turn = _Tape(), iter(range(10**12))
    records = [
        InstrumentRecord(f"N{i:06d}", AssetType.EQUITY, "XNYS", ("USD", "EUR")[i % 2])
        for i in range(size)
    ]
    said = [(record.asset_id, record.currency) for record in records]
    return _Currencies(
        (tape.quote(*each) for each in said),
        lambda: tape.quote(*said[next(turn) * 7 % size]),
        instruments=_registry(records),
        also_settles=frozenset({"EUR"}),
        budget=book._config().pipeline.budget.in_currency("USD"),
        retention=BOUNDED,
    )


def _margined(size: int) -> _Run:
    """Names sold short on margin, on borrow whose lender may recall it."""

    tape, turn = _Tape(), iter(range(10**12))
    lent = BorrowAvailability(1.0, PLENTY, D("0.01"))
    recalled = BorrowAvailability(4e9, D(0), D("0.01"), buy_in_at=4e9)
    borrow = BorrowTerms((lent, recalled), DayCount.ACT_360)
    margin = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.4"))
    records = [
        InstrumentRecord(f"M{i:06d}", AssetType.EQUITY, "XNYS", "USD", margin=margin, borrow=borrow)
        for i in range(size)
    ]
    ids = [record.asset_id for record in records]
    allowed = replace(book._config().pipeline.allocation_constraints, allow_shorting=True)
    run = _Run(
        (tape.quote(asset_id) for asset_id in ids),
        lambda: tape.quote(ids[next(turn) * 7 % size]),
        instruments=_registry(records),
        allocation_constraints=allowed,
        retention=BOUNDED,
    )
    run.grows_by = run.asks = _Mind(size=-ONE)
    return run


def _one_at_a_time() -> MarketRecord:
    raise NotImplementedError("a day's bars are made together")


class _Daily(_Run):
    """A day's bars at a time: every name traded at one close, and filled at the next open."""

    def __init__(self, names: int) -> None:
        self._names, self._day = [_asset(index) for index in range(names)], 0
        self.stretch = names
        super().__init__(
            self._bars(), _one_at_a_time, fill_timing=FillTiming.NEXT_OPEN, retention=BOUNDED
        )

    def _bars(self) -> list[MarketRecord]:
        at, price = NOON + 86_400.0 * self._day, D(100 + self._day % 7)
        self._day += 1
        return [
            MarketRecord(
                f"B-{self._day}-{asset}",
                at,
                Bar(asset, at, price, price, price, price, PLENTY, None, None, TimeFrame.D1),
            )
            for asset in self._names
        ]

    def settle(self) -> None:
        self.quiet()()

    def quiet(self) -> Callable[[], None]:
        bars = self._bars()
        return lambda: self.play(bars, _Mind(buying=False))

    def trades(self) -> Callable[[], None]:
        placed, filled = self._bars(), self._bars()

        def work() -> None:
            self.play(placed, _Mind())
            self.play(filled, _Mind(buying=False))

        return work


class _Venue(PaperBroker):
    """Takes every order, and fills it when the session next hears from it."""

    def __init__(self) -> None:
        super().__init__(FREE)
        self._taken = 0

    def submit_order(
        self, state: BrokerState, order: BrokerOrder, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        self._taken += 1
        taken = replace(order, status=BrokerOrderStatus.SUBMITTED, updated_at=timestamp)
        event = OrderSubmitted(
            f"E-{self._taken}", timestamp, order.broker_order_id, order.oms_order_id
        )
        return (
            replace(
                state,
                orders=state.orders.set(order.broker_order_id, taken),
                events=state.events.append(event),
            ),
            (event,),
        )


class _Live(_Run):
    """A live session: each order sent, and its fill delivered with the next record."""

    def begin(self, runtime: RuntimeState) -> Any:
        self.config = replace(
            self.config,
            mode=ExecutionMode.LIVE,
            pipeline=replace(self.config.pipeline, routing=ExecutionRouting.EXTERNAL),
        )
        self._venue, self._filled = _Venue(), tuple[BrokerExecution, ...]()
        state = LiveSession.initialize(
            self.config,
            runtime,
            BrokerEngine.initialize("VENUE", book.HUGE, "USD"),
            RoutingConfig(venue="VENUE", currency="USD"),
        )
        return LiveSession.connect(state, self._venue, NOON - 1.0)[0]

    def advance(self, record: MarketRecord) -> None:
        self.state, step = LiveSession.advance(
            self.state, record, book._context, self._venue, executions=self._filled
        )
        self._filled = tuple(
            BrokerExecution(f"X-{sent}", sent, _asset(0), ONE, D(100), D(0), record.timestamp)
            for sent in (routed.broker_order_id for routed in step.routed)
            if sent
        )

    def settle(self) -> None:
        self.play([self._after()], _Mind(buying=False))

    @property
    def pipeline(self) -> Any:
        return self.state.run.pipeline


def _live(size: int) -> _Run:
    """Orders sent to a venue and filled there, by a session that bounds its histories."""

    tape, asset = _Tape(), _asset(0)
    return _Live(
        (tape.quote(asset) for _ in range(size)), lambda: tape.quote(asset), retention=BOUNDED
    )


def _held(pipeline: Any) -> int:
    return len(pipeline.portfolio.positions)


def _filled(pipeline: Any) -> int:
    return len(pipeline.oms.completed_orders)


@dataclass(frozen=True)
class _Axis:
    build: Callable[[int], _Run]
    #: What a unit of the axis is, in the plural, and how many a pipeline holds.
    unit: str
    holds: Callable[[Any], int]
    #: The sizes a shared runner takes, and the ones that say how far it goes.
    sizes: tuple[int, ...]
    envelope: tuple[int, ...]


AXES: Final[Mapping[str, _Axis]] = {
    "assets": _Axis(_assets, "assets held", _held, (500, 2_000), (10_000, 20_000, 40_000)),
    "strategies": _Axis(
        _strategies, "strategies", _held, (250, 1_000), (1_000, 2_000, 4_000, 8_000)
    ),
    "venues": _Axis(_venues, "venues", _held, (50, 200), (100, 200, 400, 800)),
    "records": _Axis(
        _records,
        "records read",
        lambda pipeline: pipeline.market.history.dropped + len(pipeline.market.history),
        (10_000, 40_000),
        (500_000, 1_000_000, 2_000_000),
    ),
    "history": _Axis(
        _history,
        "records read and kept",
        lambda pipeline: len(pipeline.market.history),
        (5_000, 20_000),
        (250_000, 500_000, 1_000_000),
    ),
    "orders": _Axis(
        _orders, "orders placed", _filled, (5_000, 20_000), (100_000, 400_000, 1_000_000)
    ),
    "waiting": _Axis(
        _waiting,
        "orders waiting",
        lambda pipeline: len(pipeline.oms.active_orders),
        (250, 1_000),
        (1_000, 2_000, 4_000, 8_000),
    ),
    "daily": _Axis(_Daily, "names rebalanced", _held, (100, 400), (500, 1_000, 2_000, 4_000)),
    "unsettled": _Axis(
        _unsettled,
        "trades to settle",
        lambda pipeline: len(pipeline.portfolio.unsettled),
        (500, 2_000),
        (4_000, 8_000, 16_000),
    ),
    "currencies": _Axis(
        _currencies, "names in two currencies", _held, (250, 1_000), (1_000, 2_000, 4_000, 8_000)
    ),
    "margined": _Axis(
        _margined, "names short on margin", _held, (250, 1_000), (1_000, 2_000, 4_000, 8_000)
    ),
    "live": _Axis(_live, "orders sent", _filled, (1_000, 4_000), (25_000, 50_000, 100_000)),
}


# -- measuring ----------------------------------------------------------------


@dataclass(frozen=True)
class _Reading:
    """One size of one axis, measured in a process of its own; a record's costs, each."""

    axis: str
    size: int
    #: CPU microseconds, on average while it grew, the collector running.
    growing: float
    #: CPU microseconds and calls, of a record nobody trades on.
    quiet: float
    quiet_calls: float
    #: The same, of one an order is placed and filled on.
    trades: float
    trades_calls: float
    #: Megabytes the process held at most.
    peak: float


def _peak_mb() -> float:
    if sys.platform != "win32":
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / 1e6 if sys.platform == "darwin" else peak * 1024 / 1e6
    raise SystemExit("Windows keeps no resource usage for a process; run this on Linux or macOS.")


def _calls(work: Callable[[], None]) -> int:
    profile = cProfile.Profile()
    profile.enable()
    work()
    profile.disable()
    counted: int = pstats.Stats(profile).total_calls  # type: ignore[attr-defined]
    return counted


def measure(name: str, size: int) -> _Reading:
    axis = AXES[name]
    run, spent, grown = axis.build(size), 0.0, 0
    # Made a few thousand at a time and outside the clock: the records are the caller's.
    for chunk in batched(run.growing, 5_000):
        start = clock.process_time()
        run.play(chunk, run.grows_by)
        spent += clock.process_time() - start
        grown += len(chunk)
    run.settle()
    held = axis.holds(run.pipeline)
    assert held >= size, f"{name}: grown to {held} {axis.unit}, not {size}"
    peak, stretch = _peak_mb(), run.stretch
    # Interleaved as they are played, so time runs one way.
    pairs = [(run.quiet(), run.trades()) for _ in range(SAMPLES)]
    quiet, trades = iter([each[0] for each in pairs]), iter([each[1] for each in pairs])
    calm, busy = fastest([lambda: next(quiet)(), lambda: next(trades)()])
    counted = [(_calls(run.quiet()), _calls(run.trades())) for _ in range(SAMPLES)]
    return _Reading(
        name,
        size,
        spent / grown * 1e6,
        calm / stretch * 1e6,
        min(each[0] for each in counted) / stretch,
        busy / stretch * 1e6,
        min(each[1] for each in counted) / stretch,
        peak,
    )


def _alone(name: str, size: int) -> _Reading:
    """``measure`` in a process that does nothing else, so its peak memory is its own."""

    done = subprocess.run(
        [sys.executable, "-W", "error", __file__, "--measure", name, str(size)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise SystemExit(f"{name} at {size:,} failed:\n{done.stdout}{done.stderr}")
    return _Reading(**json.loads(done.stdout.splitlines()[-1]))


def _report(readings: Sequence[_Reading]) -> list[str]:
    """Print one axis's table; give back what in it grew that should not have."""

    axis = AXES[readings[0].axis]
    print(f"\n{axis.build.__doc__ or axis.unit}".replace("\n\n", "\n").rstrip())
    print(
        f"  {axis.unit:>24} {'on the way':>11} {'next record':>12} {'calls':>7} "
        f"{'an order':>9} {'calls':>7} {'peak MB':>8}"
    )
    for each in readings:
        print(
            f"  {each.size:>24,} {each.growing:>8.0f} us {each.quiet:>9.0f} us "
            f"{each.quiet_calls:>7.0f} {each.trades:>6.0f} us {each.trades_calls:>7.0f} "
            f"{each.peak:>8.0f}",
            flush=True,
        )
    first, last, before = readings[0], readings[-1], readings[-2]
    times = {"next record": last.quiet / first.quiet, "order": last.trades / first.trades}
    calls = {
        "next record": last.quiet_calls / first.quiet_calls,
        "order": last.trades_calls / first.trades_calls,
    }
    each_adds = (last.peak - before.peak) * 1e6 / (last.size - before.size)
    print(
        f"  {last.size / first.size:.0f}x the size: the next record {times['next record']:.2f}x "
        f"the time and {calls['next record']:.2f}x the calls, an order {times['order']:.2f}x and "
        f"{calls['order']:.2f}x; {each_adds:,.0f} bytes more for each one"
    )
    grew = [
        f"{first.axis}: the {what} took {grown:.2f}x the time at {last.size:,}"
        for what, grown in times.items()
        if grown > MAX_GROWTH
    ]
    return grew + [
        f"{first.axis}: the {what} made {grown:.2f}x the calls at {last.size:,}"
        for what, grown in calls.items()
        if grown > MAX_CALLS_GROWTH
    ]


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="How large one run can grow, and what it costs.")
    parser.add_argument("--envelope", action="store_true", help="the full sizes; run it alone")
    parser.add_argument("--axis", action="append", choices=tuple(AXES), help="only this axis")
    parser.add_argument("--json", type=Path, help="keep the readings here")
    parser.add_argument("--measure", nargs=2, metavar=("AXIS", "SIZE"), help=argparse.SUPPRESS)
    return parser.parse_args()


def run_benchmark(names: Sequence[str], *, envelope: bool, kept: Path | None = None) -> None:
    print(
        f"One run grown along {len(names)} axes: CPU microseconds and Python calls a record, "
        f"the next record judged with the collector paused, the fastest of {SAMPLES} stretches"
    )
    readings: list[_Reading] = []
    grew: list[str] = []
    for name in names:
        axis = AXES[name]
        table = [_alone(name, size) for size in (axis.envelope if envelope else axis.sizes)]
        grew += _report(table)
        readings += table
        if kept is not None:
            kept.write_text(json.dumps([vars(each) for each in readings], indent=1) + "\n")
    if grew:
        raise SystemExit("A record's cost grew with the run:\n  " + "\n  ".join(grew))
    print("\nOn every axis the next record costs what it did at the smallest size.")


if __name__ == "__main__":
    asked = _arguments()
    if asked.measure:
        print(json.dumps(vars(measure(asked.measure[0], int(asked.measure[1])))))
    else:
        run_benchmark(asked.axis or tuple(AXES), envelope=asked.envelope, kept=asked.json)
