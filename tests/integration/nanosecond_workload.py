"""A busy book built from a clock: what whole-nanosecond time is held to (v4.4, ADR-0092, DAT-008).

One workload, its every instant stated in ticks of ``1/512`` of a second -- a whole
number of nanoseconds, and exactly a float at today's epoch -- and built with
whatever a :data:`Clock` makes of each: floats of decimal seconds
(:func:`seconds`), counted instants equal to them, or counted instants moved by
a few hundred nanoseconds, which no float holds (:func:`counted`). What the book
does cannot depend on which, so everything one run holds is held to what another
does: :func:`differences`.

It trades equities in two currencies, an option, a perpetual, and two instruments
whose books move -- one shown level by level, one order by order -- on market,
limit, stop and good-till-date orders, after a latency, in partial fills whose
remainders rest; it is short a stock it borrows; its shares settle two days on;
it is halted; and it is told rates, a funding, a dividend, a split, interest,
fees, a delivered halt and an expiry, some at a record's own instant. By
:data:`WORKED` its orders are worked in slices, and by :data:`QUEUED` those that
rest wait among the ones the feeds record.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import fields, is_dataclass, replace
from datetime import date, time
from decimal import Decimal
from fractions import Fraction
from functools import partial
from typing import Any, Final

from alphalab.backtesting import (
    AlgorithmAssignment,
    ExecutionPlan,
    Funding,
    MarketDataset,
    RunSchedule,
    ScheduledDistribution,
    ScheduledExpiry,
    ScheduledFundingRate,
    ScheduledSplit,
)
from alphalab.backtesting.schedule import ScheduledBorrowFee, ScheduledInterest
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.instant import Instant, read_instant
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType, OrderType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.data.feed import TradeAggressor
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, LiquidityCappedFill, RestRemainder
from alphalab.execution.queue import MarketByOrderQueue, PriceTimeQueue
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.controls import DeliveredControl, TradingControls, TradingHalt
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, declare_trading_controls
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.level import OrderBookLevel
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import OptionExpiry, Split
from alphalab.portfolio.financing import FinancingTier
from alphalab.portfolio.fx import FxRate
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from tests.integration.harness import backtest_config, registry_of, running_strategy_state

D = Decimal
type Clock = Callable[[int], float]

#: Thursday 12 June 2025, 13:30 UTC: the open in New York.
OPEN: Final = 1_749_735_000
#: Nanoseconds in a tick.
TICK: Final = 1_953_125
#: Ticks in a minute.
MINUTE: Final = 60 * 512
MINUTES: Final = 40
SID: Final = "BUSY"


def seconds(tick: int) -> float:
    """The instant as a float of decimal seconds, which it is exactly."""

    return OPEN + tick / 512


def counted(moved: int = 0) -> Clock:
    """The instant counted in nanoseconds, ``moved`` of them later."""

    return lambda tick: Instant(nanoseconds=OPEN * 10**9 + tick * TICK + moved)


# --------------------------------------------------------------------------- #
# What is traded
# --------------------------------------------------------------------------- #

NEW_YORK: Final = MarketCalendar(
    "SYN-NEW-YORK",
    "America/New_York",
    dict.fromkeys(range(5), (SessionWindow(time(9, 30), time(16, 0)),)),
    frozenset({date(2025, 6, 19)}),
)
T_PLUS_2: Final = SettlementRule(SettlementBasis.TRADING_DAYS, 2)
ACME: Final = InstrumentRecord("ACME", AssetType.EQUITY, "XNAS", "USD", settlement=T_PLUS_2)
EURX: Final = InstrumentRecord("EURX", AssetType.EQUITY, "XETR", "EUR")
DEEP: Final = InstrumentRecord("DEEP", AssetType.EQUITY, "XNAS", "USD")
LADDER: Final = InstrumentRecord("LADDER", AssetType.EQUITY, "XNAS", "USD")
PERP: Final = InstrumentRecord(
    "PERP",
    AssetType.CRYPTO,
    "XCRY",
    "USD",
    economics=InstrumentEconomics(D("1"), SettlementModel.PERPETUAL),
)


def short_stock(clock: Clock) -> InstrumentRecord:
    """BETA, borrowed at a rate that rises during the run."""

    return InstrumentRecord(
        "BETA",
        AssetType.EQUITY,
        "XNAS",
        "USD",
        borrow=BorrowTerms(
            (
                BorrowAvailability(clock(-MINUTE), D("5000"), D("0.03")),
                BorrowAvailability(clock(20 * MINUTE + 7), D("5000"), D("0.05")),
            ),
            DayCount.ACT_360,
        ),
    )


BETA: Final = short_stock(seconds).asset_id


def call(clock: Clock) -> InstrumentRecord:
    """A call on ACME struck at 100, dead a tick after the thirtieth minute."""

    return InstrumentRecord(
        "ACMEC100",
        AssetType.OPTION,
        "XOPT",
        "USD",
        economics=InstrumentEconomics(D("100"), SettlementModel.OPTION_PREMIUM),
        last_trade_at=clock(30 * MINUTE),
        terms=OptionTerms(
            option_type=OptionType.CALL,
            strike=D("100"),
            exercise_style=ExerciseStyle.AMERICAN,
            settlement=SettlementStyle.CASH,
            deliverable=Deliverable(ACME.asset_id, D("100")),
            expires_at=clock(30 * MINUTE + 1),
            automatic_exercise=AutomaticExercise(D("0.01")),
        ),
    )


CALL: Final = call(seconds).asset_id


def registry(clock: Clock) -> InstrumentRegistry:
    halted = TradingHalt(clock(8 * MINUTE - 5), clock(10 * MINUTE + 5), asset_id=DEEP.asset_id)
    return declare_trading_controls(
        registry_of(ACME, EURX, DEEP, LADDER, PERP, short_stock(clock), call(clock)),
        TradingControls(halts=(halted,)),
    )


# --------------------------------------------------------------------------- #
# What the market did
# --------------------------------------------------------------------------- #


def _wave(n: int, base: str, step: str) -> Decimal:
    return D(base) + D(step) * ((n * 7) % 11 - 5)


def _quote(asset: str, at: float, mid: Decimal, size: int, currency: str = "USD") -> Quote:
    half = D("0.02")
    return Quote(asset, at, mid - half, mid + half, D(size), D(size), "SIM", currency)


def _levels(*pairs: tuple[str, int]) -> tuple[OrderBookLevel, ...]:
    return tuple(OrderBookLevel(D(price), D(size), 1) for price, size in pairs)


def _ladder(clock: Clock, n: int) -> list[tuple[int, Any]]:
    """What the order-by-order feed shows in minute ``n``: several events at each instant."""

    events: list[tuple[int, DepthAction, str, BookSide, str, int]] = [
        (16, DepthAction.ADD, f"b{n}", BookSide.BID, "9.99", 20 + n % 7),
        (16, DepthAction.ADD, f"s{n}", BookSide.ASK, "10.01", 25 + n % 5),
        (16, DepthAction.ADD, f"d{n}", BookSide.BID, "9.98", 40),
    ]
    if n > 1:
        events += [
            (20, DepthAction.EXECUTE, f"b{n - 1}", BookSide.BID, "9.99", 12),
            (20, DepthAction.MODIFY, f"s{n - 1}", BookSide.ASK, "10.02", 30),
            (20, DepthAction.CANCEL, f"d{n - 1}", BookSide.BID, "9.98", 15),
            (24, DepthAction.EXECUTE, f"b{n - 1}", BookSide.BID, "9.99", 8 + (n - 1) % 7),
        ]
    return [
        (
            n * MINUTE + after,
            DepthOrderEvent(
                LADDER.asset_id, clock(n * MINUTE + after), 10 * n + k, action, order_id, side,
                D(price), D(size), "SIM", "USD",
            ),
        )
        for k, (after, action, order_id, side, price, size) in enumerate(events)
    ]  # fmt: skip


def records(clock: Clock) -> list[Any]:
    """Each minute: quotes at its instant, several at once; a bar; a print; the books' moves.

    Several of the books' events are at one instant, told apart by their sequence.
    """

    out: list[tuple[int, Any]] = []
    for n in range(1, MINUTES + 1):
        at = n * MINUTE
        now = clock(at)
        out += [
            (at, _quote(ACME.asset_id, now, _wave(n, "100", "0.25"), 60)),
            (at, _quote(EURX.asset_id, now, _wave(n, "50", "0.1"), 80, "EUR")),
            (at, _quote(PERP.asset_id, now, _wave(n, "2000", "3"), 40)),
        ]
        if n <= 30:
            out.append((at, _quote(CALL, now, _wave(n, "3", "0.05"), 20)))
        close = _wave(n, "40", "0.1")
        bar = Bar(
            BETA, clock(at + 3), close, close + 1, close - 1, close, D(900), None, None,
            TimeFrame.M1,
        )  # fmt: skip
        out.append((at + 3, bar))
        printed = Tick(
            ACME.asset_id, clock(at + 9), _wave(n, "100", "0.25"), D(30), TradeAggressor.BUYER,
            "SIM", "USD",
        )  # fmt: skip
        out.append((at + 9, printed))
        if n % 10 == 1:
            shown = DepthSnapshot(
                DEEP.asset_id, clock(at + 11), 10 * n,
                _levels(("19.99", 40), ("19.98", 70)), _levels(("20.01", 40), ("20.02", 70)),
                "SIM", "USD",
            )  # fmt: skip
            out.append((at + 11, shown))
        for k, (side, price) in enumerate(((BookSide.BID, "19.99"), (BookSide.ASK, "20.01"))):
            change = LevelChange(side, D(price), D(30 + (n * 5 + k) % 23))
            shown_at = clock(at + 13)
            update = DepthUpdate(DEEP.asset_id, shown_at, 10 * n + 1 + k, (change,), "SIM", "USD")
            out.append((at + 13, update))
        out += _ladder(clock, n)
    out.sort(key=lambda placed: placed[0])
    return [record for _, record in out]


def dataset(clock: Clock) -> MarketDataset:
    return MarketDataset.of("BUSY", records(clock))


def schedule(clock: Clock) -> RunSchedule:
    """Everything the run is told: some of it at a record's own instant, some between two."""

    halt = TradingHalt(clock(26 * MINUTE + 1), clock(28 * MINUTE), asset_id=ACME.asset_id)
    return RunSchedule.of(
        rates=[
            FxRate("EUR", "USD", D("1.10") + D("0.01") * k, clock(k * 9 * MINUTE), "ECB")
            for k in range(5)
        ],
        fundings=[Funding(D("50000"), "EUR", clock(1))],
        distributions=[
            ScheduledDistribution(ACME.asset_id, D("0.35"), "USD", clock(12 * MINUTE)),
            ScheduledDistribution(EURX.asset_id, D("0.20"), "EUR", clock(12 * MINUTE + 1)),
        ],
        funding_rates=[
            ScheduledFundingRate(PERP.asset_id, D("0.0001"), clock(k * 8 * MINUTE + 2))
            for k in (1, 2, 3)
        ],
        splits=[ScheduledSplit(Split(BETA, D(2)), clock(15 * MINUTE + 5))],
        timers=[
            TimerEvent(f"{SID}-T{k}", clock(k * MINUTE + offset), f"timer-{k}", "ONCE")
            for k, offset in ((7, 0), (9, 1), (21, 12))
        ],
        interest=[
            ScheduledInterest(
                "USD", date(2025, 6, 11), date(2025, 6, 12), clock(5 * MINUTE + 1),
                DayCount.ACT_360, (FinancingTier(None, D("0.06")),), D("0.02"),
            )
        ],
        borrow_fees=[
            ScheduledBorrowFee(date(2025, 6, 11), date(2025, 6, 12), clock(25 * MINUTE + 1))
        ],
        controls=[
            DeliveredControl(halt, clock(25 * MINUTE), "XNAS", "volatility", "v1"),
        ],
        expiries=[ScheduledExpiry(OptionExpiry(CALL, D("101.5")), clock(30 * MINUTE + 1))],
    )  # fmt: skip


# --------------------------------------------------------------------------- #
# What the strategy did
# --------------------------------------------------------------------------- #


def plan(clock: Clock) -> dict[int, tuple[tuple[str, str, OrderTerms], ...]]:
    """At which quote of ACME it asks for what: an asset, a signed quantity, and the terms.

    What is left of a minute at each expiry is a whole number of ticks in each of
    :data:`WORKED`'s four slices: a boundary between two is computed, and one that
    is no whole number of nanoseconds is another float.
    """

    def limit(price: str, until: float | None = None) -> OrderTerms:
        return OrderTerms(
            OrderType.LIMIT,
            limit_price=D(price),
            time_in_force=TimeInForce.GTC if until is None else TimeInForce.GTD,
            expire_at=until,
        )

    market = OrderTerms.market()
    stop = OrderTerms(OrderType.STOP, stop_price=D("99.3"), time_in_force=TimeInForce.GTC)
    return {
        1: ((ACME.asset_id, "120", market), (EURX.asset_id, "100", market)),
        2: ((BETA, "-90", market), (PERP.asset_id, "5", market)),
        3: ((CALL, "4", market), (DEEP.asset_id, "45", limit("20.00"))),
        4: ((ACME.asset_id, "50", limit("99.1", clock(11 * MINUTE + 64 + 4))),),
        5: ((ACME.asset_id, "40", limit("90", clock(11 * MINUTE + 4))),),
        6: ((ACME.asset_id, "-35", stop),),
        9: ((DEEP.asset_id, "60", market),),
        14: ((EURX.asset_id, "-60", market), (PERP.asset_id, "-2", market)),
        11: ((LADDER.asset_id, "30", limit("9.99")), (LADDER.asset_id, "-10", market)),
        18: ((ACME.asset_id, "25", limit("99.6")), (BETA, "40", market)),
        22: ((EURX.asset_id, "30", limit("49.7", clock(33 * MINUTE))),),
        27: ((ACME.asset_id, "-20", market),),
        31: ((LADDER.asset_id, "24", limit("9.99", clock(36 * MINUTE + 20))),),
        34: ((ACME.asset_id, "-60", market), (DEEP.asset_id, "-20", market)),
    }


class Busy(BaseStrategy):
    """Asks for what its plan says at each quote of ACME, and remembers when it was told things."""

    def __init__(self, clock: Clock) -> None:
        self._plan = plan(clock)
        self.heard: list[float] = []
        self.timed: list[float] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != ACME.asset_id:
            return ()
        self.heard.append(event.quote.timestamp)
        wanted = self._plan.get(len(self.heard), ())
        return tuple(
            Intent(SID, asset, D(quantity), timestamp=event.quote.timestamp, terms=terms)
            for asset, quantity, terms in wanted
        )

    def on_timer(self, context: StrategyContext, event: TimerEvent) -> Iterable[Intent]:
        self.timed.append(event.timestamp)
        if event.timer_id != "timer-21":
            return ()
        return (
            Intent(SID, ACME.asset_id, D(0), timestamp=event.timestamp, kind=IntentKind.CANCEL),
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"heard": list(self.heard), "timed": list(self.timed)}

    def restore_state(self, payload: Any, version: int) -> None:
        # An instant a strategy saved comes back as the payload wrote it.
        self.heard = [read_instant(at) for at in payload["heard"]]
        self.timed = [read_instant(at) for at in payload["timed"]]


#: Every order worked in four slices over ten minutes, but the two that say when to trade.
WORKED: Final = ExecutionPlan(AlgorithmAssignment(TWAP(4, Urgency.neutral()), 600.0, D("1")))
#: An order that rests keeps its place among the orders a feed records, and behind the size a
#: quote or a book displays where it records none.
QUEUED: Final = MarketByOrderQueue(PriceTimeQueue())


def strategies(clock: Clock) -> StrategyRuntimeState:
    return running_strategy_state(SID, Busy(clock))


def config(clock: Clock, retention: RetentionPolicy | None = None) -> RunConfig:
    base = backtest_config(SID, fill_policy=LiquidityCappedFill(D("0.5")))
    pipeline = replace(
        base.pipeline,
        currency="USD",
        also_settles=frozenset({"EUR"}),
        budget=base.pipeline.budget.in_currency("USD"),
        instruments=registry(clock),
        simulator=ExecutionSimulator(latency_model=ConstantLatency(64 / 512)),
        fill_timing=FillTiming.NEXT_EVENT,
        remainder=RestRemainder(seconds=150.0),
        calendars=VenueCalendars({"XNAS": NEW_YORK}),
        account=replace(base.pipeline.account, created_at=clock(-2 * MINUTE)),
        retention=RetentionPolicy() if retention is None else retention,
    )
    return replace(base, pipeline=pipeline, start_timestamp=clock(-MINUTE))


def objects(clock: Clock, retention: RetentionPolicy | None = None) -> RunObjects:
    stated = config(clock, retention)
    pipeline = stated.pipeline
    return RunObjects(
        RuntimeObjects(
            pipeline.sizing_model, pipeline.simulator, {SID: Busy(clock)}, pipeline.instruments
        ),
        stated.fill_policy,
    )


# --------------------------------------------------------------------------- #
# Held to one another
# --------------------------------------------------------------------------- #

#: A count of nanoseconds in a text, and the sign of one that a hyphen before it is not.
_COUNT: Final = re.compile(r"((?:(?<!\w)-)?\d+)ns")


def _in_seconds(text: str, moved: int) -> str:
    """``text`` with each count of nanoseconds in it as the float it stands ``moved`` after."""

    def stated(found: re.Match[str]) -> str:
        whole, rest = divmod(int(found.group(1)) - moved, 10**9)
        return repr(whole + rest / 10**9)

    return _COUNT.sub(stated, text)


def differences(
    mine: Any, theirs: Any, moved: int, at: str = "", *, restored: bool = False
) -> Iterator[str]:
    """Where ``mine``, of instants counted ``moved`` nanoseconds later, is not ``theirs``.

    Each of ``theirs`` that is a float of seconds is that moment in ``mine``,
    counted and moved by exactly as much; or the same float in both, when it is a
    duration, or an instant a calendar gave. Everything else is equal, and nothing
    but what takes no part in a value is left out: an instant rounded anywhere on
    its way would be another float.

    ``restored`` says one of them was read back from a payload, which writes a
    mapping as a plain one in the order of its keys: mappings are then the same
    entries, whatever their type and order.
    """

    inside = partial(_differences, moved=moved, at=at, restored=restored)
    if isinstance(mine, Instant) and isinstance(theirs, float):
        if Fraction(mine) - Fraction(moved, 10**9) != Fraction(theirs):
            yield f"{at}: {mine!r} beside {theirs!r}"
    elif isinstance(mine, str) and isinstance(theirs, str):
        if _in_seconds(mine, moved) != _in_seconds(theirs, 0):
            yield f"{at}: {mine!r} beside {theirs!r}"
    elif isinstance(mine, Mapping) and isinstance(theirs, Mapping) and restored:
        yield from inside(
            sorted(mine.items(), key=lambda entry: _in_seconds(repr(entry[0]), moved)),
            sorted(theirs.items(), key=lambda entry: _in_seconds(repr(entry[0]), 0)),
        )
    elif type(mine) is not type(theirs):
        yield f"{at}: {type(mine).__name__} {mine!r} beside {type(theirs).__name__} {theirs!r}"
    elif is_dataclass(mine) and not isinstance(mine, type):
        for item in fields(mine):
            if item.compare:
                ours, other = getattr(mine, item.name), getattr(theirs, item.name)
                name = f"{at}.{item.name}"
                yield from differences(ours, other, moved, name, restored=restored)
    elif isinstance(mine, Mapping):
        yield from inside(list(mine.items()), list(theirs.items()))
    elif isinstance(mine, frozenset | set):
        yield from inside(sorted(mine, key=repr), sorted(theirs, key=repr))
    elif isinstance(mine, AppendOnlyLog | Sequence | AbstractSet) and not isinstance(mine, bytes):
        yield from inside(list(mine), list(theirs))
    elif all("__eq__" not in vars(kind) for kind in type(mine).__mro__[:-1]) and mine != theirs:
        # An object equal only to itself is what it holds.
        yield from differences(_held(mine), _held(theirs), moved, at, restored=restored)
    elif mine != theirs:
        yield f"{at}: {mine!r} beside {theirs!r}"


def _held(value: object) -> dict[str, Any]:
    slots = [name for kind in type(value).__mro__ for name in getattr(kind, "__slots__", ())]
    return {name: getattr(value, name) for name in slots} | dict(getattr(value, "__dict__", {}))


def _differences(
    mine: Sequence[Any], theirs: Sequence[Any], *, moved: int, at: str, restored: bool
) -> Iterator[str]:
    if len(mine) != len(theirs):
        yield f"{at}: {len(mine)} beside {len(theirs)}"
    for index, (ours, other) in enumerate(zip(mine, theirs, strict=False)):
        yield from differences(ours, other, moved, f"{at}[{index}]", restored=restored)
