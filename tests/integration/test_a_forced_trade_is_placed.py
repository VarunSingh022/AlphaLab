"""What an account has to trade is traded, whatever its strategies' orders would be refused for.

A margin call's liquidation and a lender's buy-in go through allocation, risk and the OMS
like any order, and each of those refused one for what a strategy's own order may not be.
Every time, the call was recorded with nothing placed and made again at the next record,
while the account ran on (v4.4, V44-F54; v4.2.1 and v4.3.0 did the same):

* while **a market order that would do its work** was held by a halt, or was a package's leg
  waiting for the others: no other position was sold, and no call was even recorded;
* beside **what its strategies had resting**, counted as filled before it: a take-profit for
  the whole of a long made its liquidation read as a new short;
* over **the run's largest order**;
* under **the instrument's smallest**, in units or by value;
* where **several strategies held the position** and no one's part was whole lots.

Every trade expected here is worked out from the terms, outside the engine.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.execution import FillTiming
from alphalab.execution.policy import BookWalkFill
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.margin import MarginBasis, MarginScenario, MarginTerms, ScenarioMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model, declare_trading_controls
from alphalab.market.depth import DepthSnapshot
from alphalab.market.level import OrderBookLevel
from alphalab.oms.status import OrderStatus
from alphalab.risk.events import BuyIn, MarginCall
from alphalab.risk.limits import MarginLimit, OrderSizeLimit
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, OrderEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import context_factory, equity, permissive_risk_limits, quote
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
WIDE = D(10**7)
GTC = TimeInForce.GTC


def share(
    symbol: str = "LEVD",
    *,
    lot: str = "1",
    least: str | None = None,
    worth: str | None = None,
    **terms: Any,
) -> InstrumentRecord:
    """A share bought on half its value, called below three tenths of it."""

    stated = LotSpecification(D(lot), D(least or lot))
    held = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), purchase_on_margin=True)
    return InstrumentRecord(
        symbol,
        AssetType.EQUITY,
        "XNAS",
        "USD",
        economics=InstrumentEconomics(
            D(1),
            SettlementModel.CASH_EQUITY,
            lot=stated,
            minimum_notional=None if worth is None else D(worth),
        ),
        margin=replace(held, **terms),
    )


LEVERED = InstrumentRecord(
    "LEVD",
    AssetType.EQUITY,
    "XNAS",
    "USD",
    margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), purchase_on_margin=True),
)
OTHER = equity("LONG")


def lent(*, record: InstrumentRecord = OTHER, left: int = 0, **entry: Any) -> InstrumentRecord:
    """``record``, borrowed: a thousand lent until 5.0, then ``left``, and bought in from 6.0."""

    return replace(
        record,
        symbol="SHRT",
        borrow=BorrowTerms(
            (
                BorrowAvailability(1.0, D(1000), D("0.01")),
                BorrowAvailability(5.0, D(left), D("0.01"), buy_in_at=6.0, **entry),
            ),
            DayCount.ACT_360,
        ),
    )


#: What a strategy asks for: units, and the price it waits for or "" for the market.
type Asked = tuple[int | str, str]


class Plans(BaseStrategy):
    """Asks for each (instant, asset)'s orders once, and keeps what it is told of them."""

    def __init__(self, plan: Mapping[tuple[float, str], Sequence[Asked]], sid: str = SID) -> None:
        self._plan = plan
        self._sid = sid
        self.told: list[tuple[float, str, str]] = []
        self.reasons: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at, asset = event.quote.timestamp, event.quote.asset_id
        return tuple(
            Intent(self._sid, asset, D(units), timestamp=at)
            if not price
            else Intent(
                self._sid, asset, D(units), timestamp=at, terms=OrderTerms.limit(D(price), GTC)
            )
            for units, price in self._plan.get((at, asset), ())
        )

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.told.append((event.timestamp, event.status, str(event.quantity)))
        self.reasons += [event.reason] * bool(event.reason)
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {"told": [list(entry) for entry in self.told], "reasons": self.reasons}

    def restore_state(self, payload: Any, version: int) -> None:
        self.told = [(entry[0], entry[1], entry[2]) for entry in payload["told"]]
        self.reasons = list(payload["reasons"])


def account(
    *strategies: str,
    cash: int = 10_000,
    shorting: bool = True,
    routing: ExecutionRouting = ExecutionRouting.SIMULATED,
    largest: tuple[str, str] | None = None,
    whole: bool = False,
    model: ScenarioMargin | None = None,
    halts: tuple[TradingHalt, ...] = (),
) -> Callable[[RunConfig], RunConfig]:
    """``cash``, and nothing but it, the terms and what a test states to stop an order."""

    def stated(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        limits = replace(permissive_risk_limits(), margin=MarginLimit(D(100)))
        if largest is not None:
            limits = replace(limits, order_size=OrderSizeLimit(D(largest[0]), D(largest[1])))
        registry = pipeline.instruments
        assert registry is not None
        if model is not None:
            registry = declare_margin_model(registry, model)
        if halts:
            registry = declare_trading_controls(registry, TradingControls(halts=halts))
        return replace(
            config,
            compile_analytics=False,
            pipeline=replace(
                pipeline,
                starting_cash=D(cash),
                instruments=registry,
                budget=replace(
                    pipeline.budget,
                    global_capital=WIDE,
                    maximum_exposure=WIDE,
                    strategy_budgets=dict.fromkeys(strategies or (SID,), WIDE),
                ),
                risk_limits=limits,
                allocation_constraints=replace(
                    pipeline.allocation_constraints,
                    allow_shorting=shorting,
                    enforce_integer_quantities=whole,
                ),
                routing=routing,
            ),
        )

    return stated


def played(
    records: Sequence[InstrumentRecord],
    marks: Mapping[str, Mapping[float, Any]],
    plans: Mapping[str, Mapping[tuple[float, str], Sequence[Asked]]],
    configure: Any,
) -> Inputs:
    """A run of ``plans``, one a strategy, over quotes of ``marks``, one a record."""

    data = [
        quote(record.asset_id, at, D(price))
        for record in records
        for at, price in marks[record.symbol].items()
    ]
    return book(
        records,
        data,  # by instant, and at each in the records' own order
        lambda: {sid: Plans(plan, sid) for sid, plan in plans.items()},
        capital=dict.fromkeys(plans, WIDE),
        subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT,
        configure=configure,
    )


def traded(run: RunState, record: InstrumentRecord) -> list[tuple[float, int]]:
    return [
        (fill.filled_at, int(fill.quantity) * (1 if fill.side.value == "buy" else -1))
        for fill in run.pipeline.fills
        if fill.asset_id == record.asset_id
    ]


def calls(run: RunState) -> list[tuple[float, int]]:
    events = run.pipeline.risk.events
    return [(e.timestamp, len(e.orders)) for e in events if isinstance(e, MarginCall)]


def buy_ins(run: RunState) -> list[tuple[float, int, int]]:
    events = run.pipeline.risk.events
    return [(e.timestamp, int(e.excess), len(e.orders)) for e in events if isinstance(e, BuyIn)]


def told(run: RunState, sid: str = SID) -> list[tuple[float, str, str]]:
    strategy = run.pipeline.strategy.strategies[sid].instance
    assert isinstance(strategy, Plans)
    return strategy.told


@dataclass
class Outside:
    """The same account outside the engine: called at a quote, and trading at the next.

    ``held`` is in the order a call reduces it. Every figure is the terms' own.
    """

    held: dict[str, int]
    cash: float
    initial: float = 0.5
    maintenance: float = 0.3
    lot: int = 1
    least: int = 1
    worth: int = 0
    most: float = math.inf
    #: By symbol, from when it is halted and until when.
    halts: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    called: list[tuple[float, int]] = field(default_factory=list)
    traded: dict[str, list[tuple[float, int]]] = field(default_factory=dict)

    def trades(self, symbol: str, at: float) -> bool:
        start, end = self.halts.get(symbol, (math.inf, math.inf))
        return not start <= at < end

    def through(self, *quotes: tuple[float, str, int], marks: Mapping[str, int]) -> Outside:
        """What becomes of it, quote by quote, having last been worth ``marks``."""

        seen, waiting = dict(marks), dict.fromkeys(self.held, 0)
        self.traded = {symbol: [] for symbol in self.held}
        for at, symbol, price in quotes:
            seen[symbol] = price
            if waiting.get(symbol) and self.trades(symbol, at):
                units, waiting[symbol] = waiting[symbol], 0
                self.held[symbol] += units
                self.cash -= units * price
                self.traded[symbol].append((at, units))
            size = sum(abs(units) * seen[each] for each, units in self.held.items())
            equity = self.cash + sum(units * seen[each] for each, units in self.held.items())
            if not size or equity >= self.maintenance * size - 1e-9:
                continue
            holding = [each for each, units in self.held.items() if units]
            trading = [each for each in holding if self.trades(each, at)]
            if any(waiting[each] for each in trading):
                continue  # a liquidation is about to trade
            stopped = [each for each in holding if each not in trading and not waiting[each]]
            short, placed = self.initial * size - equity, 0
            for each in (*trading, *stopped):
                units = self.units(short, seen[each], self.held[each])
                if units:
                    short -= units * self.initial * seen[each]
                    waiting[each] = int(math.copysign(min(units, self.most), -self.held[each]))
                    placed += 1
            if placed or trading:
                self.called.append((at, placed))
        return self

    def units(self, short: float, price: int, held: int) -> int:
        """The least that restores ``short``, as an order the instrument takes."""

        if short <= 1e-9:
            return 0
        least = max(self.least, math.ceil(self.worth / price / self.lot) * self.lot)
        units = math.ceil(short / (self.initial * price) / self.lot - 1e-9) * self.lot
        units = min(max(units, least), abs(held) // self.lot * self.lot)
        return units if units >= least else 0


def alone(marks: Mapping[float, int], held: int = 180, cash: float = -8_000, **terms: Any) -> Any:
    """The levered share on its own, through ``marks``: what is called, and what is traded."""

    outside = Outside({"LEVD": held}, cash, **terms)
    outside.through(*((at, "LEVD", price) for at, price in marks.items()), marks={"LEVD": 100})
    return outside.called, outside.traded["LEVD"]


#: 180 bought at 100 with 10,000: called at 60, at 45 and at 40.
FALL = {
    2.0: 100, 3.0: 100, 4.0: 90, 5.0: 75, 6.0: 70, 7.0: 65, 8.0: 60, 9.0: 55, 10.0: 50,
    11.0: 45, 12.0: 40, 13.0: 40,
}  # fmt: skip
AFTER = {at: price for at, price in FALL.items() if at > 3.0}


# --------------------------------------------------------------------------- #
# Beside what rests
# --------------------------------------------------------------------------- #


def falling(
    resting: tuple[Asked, ...],
    *,
    make: type[Plans] = Plans,
    **stated: Any,
) -> Inputs:
    plan = {(2.0, LEVERED.asset_id): ((180, ""),), (3.0, LEVERED.asset_id): resting}
    return family(
        [LEVERED],
        [quote(LEVERED.asset_id, at, D(price)) for at, price in FALL.items()],
        lambda: make(plan),
        subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT,
        configure=account(**stated),
    )


@pytest.mark.parametrize("shorting", [False, True])
@pytest.mark.parametrize("resting", [(), ((-180, "150"),), ((-100, "150"), (-80, "140"))], ids=len)
def test_a_margin_call_trades_the_same_whatever_rests(
    resting: tuple[Asked, ...], shorting: bool
) -> None:
    run = through_every_driver(falling(resting, shorting=shorting))
    # At 60 the equity is 2,800 against 10,800 of stock, less than three tenths of it. Half
    # of what is kept is 2,800 at 93, so 87 are sold, at the next quote; and so on down.
    called, sold = alone(AFTER)
    assert sold == [(9.0, -87), (12.0, -50), (13.0, -18)]
    assert traded(run, LEVERED) == [(2.0, 180), *sold]
    assert calls(run) == called == [(8.0, 1), (11.0, 1), (12.0, 1)]
    ended = [o for o in run.pipeline.oms.orders.orders() if o.limit_price is not None]
    if resting:
        assert ended[-1].status is OrderStatus.CANCELLED
        # The strategy is told which of its orders went, and when.
        withdrawn = [entry for entry in told(run) if entry[1] == OrderStatus.CANCELLED.value]
        assert withdrawn and withdrawn[0][0] == calls(run)[0][0]


def test_what_the_position_has_room_for_keeps_its_place() -> None:
    def standing(inputs: Inputs, after: int) -> dict[Decimal | None, OrderStatus]:
        orders = inputs.paused(after).run.pipeline.oms.orders.orders()
        return {o.limit_price: o.status for o in orders if o.limit_price is not None}

    accepted, gone = OrderStatus.ACCEPTED, OrderStatus.CANCELLED
    two = falling(((-60, "150"), (-50, "140")))
    assert standing(two, 6) == {D(150): accepted, D(140): accepted}
    # The first call sells 87 and leaves 93: room for the older order, and not for both.
    assert standing(two, 7) == {D(150): accepted, D(140): gone}
    # The second leaves 43.
    assert standing(two, 10) == {D(150): gone, D(140): gone}
    # And for as much as it leaves, to the share.
    for units, stays in ((93, accepted), (94, gone)):
        assert standing(falling(((-units, "150"),)), 7) == {D(150): stays}


class AsksAgain(Plans):
    """Rests another take-profit, for what it still holds, when one is withdrawn."""

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        super().on_order(context, event)
        if event.status != OrderStatus.CANCELLED.value:
            return ()
        # Its forced sale is working by now: what it can rest is what that leaves.
        left = context.holdings.quantity(LEVERED.asset_id) + context.orders.net_quantity(
            LEVERED.asset_id
        )
        terms = OrderTerms.limit(D(140), GTC)
        return (Intent(SID, LEVERED.asset_id, -left, timestamp=event.timestamp, terms=terms),)


def test_a_strategy_told_may_ask_again_for_what_it_has_left() -> None:
    quiet = traded(through_every_driver(falling(())), LEVERED)
    run = through_every_driver(falling(((-180, "150"),), make=AsksAgain))
    assert traded(run, LEVERED) == quiet
    resting = [o for o in run.pipeline.oms.orders.orders() if o.limit_price == 140]
    held = run.pipeline.portfolio.positions[LEVERED.asset_id].quantity
    # Each call withdraws the last one asked for, and the strategy rests one that fits.
    assert len(resting) == len(calls(run)) >= 2
    assert [o.status for o in resting[:-1]] == [OrderStatus.CANCELLED] * (len(resting) - 1)
    assert resting[-1].quantity <= held


def test_an_order_held_at_a_venue_is_its_hosts_to_withdraw() -> None:
    """The run has no say over it, so the call it stands in the way of places nothing."""

    inputs = falling(((-180, "150"),))
    paused = inputs.paused(2)  # held, with the take-profit resting; and at a venue from here on
    pipeline = paused.run.pipeline
    config = replace(pipeline.config, routing=ExecutionRouting.EXTERNAL)
    state = replace(paused.run, pipeline=replace(pipeline, config=config))
    for record in inputs.dataset.records[2:]:
        state, _ = RunEngine.advance(state, record, context_factory)
    (resting,) = [o for o in state.pipeline.oms.orders.orders() if o.limit_price == 150]
    assert resting.status is OrderStatus.ACCEPTED
    assert calls(state) == [(at, 0) for at in FALL if at >= 8.0]
    assert traded(state, LEVERED) == [(2.0, 180)]


@pytest.mark.parametrize("bid", ["", "90"])
def test_a_recalled_short_is_bought_in_beside_its_strategys_own_bid(bid: str) -> None:
    recalled = lent()
    plan: dict[tuple[float, str], tuple[Asked, ...]] = {
        (2.0, recalled.asset_id): ((-100, ""),),
        (3.0, OTHER.asset_id): ((190, ""),),
    }
    if bid:
        plan[4.0, recalled.asset_id] = ((100, bid),)
    flat = {float(at): 100 for at in range(2, 14)}
    run = through_every_driver(
        played([recalled, OTHER], {"SHRT": flat, "LONG": flat}, {SID: plan}, account())
    )
    # A thousand in cash, and a cover that costs ten: booked as the debit it is.
    assert buy_ins(run) == [(6.0, 100, 1)]
    assert recalled.asset_id not in run.pipeline.portfolio.positions
    assert run.pipeline.portfolio.cash.balance("USD") == D(-9_000)
    if bid:
        assert (6.0, OrderStatus.CANCELLED.value, "100.000000") in told(run)


# --------------------------------------------------------------------------- #
# While something that would do its work waits
# --------------------------------------------------------------------------- #

#: Short fifty of it beside the levered long: a pair a package closes.
HEDGE = equity("HEDG")


class Closes(Plans):
    """Asks at 3.0 to sell the levered long and buy its hedge back, both or neither."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at, asset = event.quote.timestamp, event.quote.asset_id
        if (at, asset) != (3.0, LEVERED.asset_id):
            return super().on_quote(context, event)
        legs = (Leg(LEVERED.asset_id, D(-180)), Leg(HEDGE.asset_id, D(50)))
        terms = OrderTerms(time_in_force=GTC)
        return (
            Intent(
                SID, "PAIR", D(1), timestamp=at, kind=IntentKind.PACKAGE, legs=legs, terms=terms
            ),
        )


def closing(
    halt: TradingHalt, marks: Mapping[float, int], make: type[Plans], quoted: float = math.inf
) -> Inputs:
    """The levered long and its hedge, a hundred until it is no longer ``quoted``, and ``halt``."""

    plan = {(2.0, HEDGE.asset_id): ((-50, ""),), (2.0, LEVERED.asset_id): ((180, ""),)}
    data = [
        quote(asset, at, D(price))
        for at, mark in marks.items()
        for asset, price in ((LEVERED.asset_id, mark), (HEDGE.asset_id, 100))
        if asset == LEVERED.asset_id or at <= quoted
    ]
    data[:2] = data[1::-1]  # the hedge is sold while there is cash to answer for it

    return family(
        [LEVERED, HEDGE],
        data,
        lambda: make(plan),
        subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT,
        configure=account(halts=(halt,)),
    )


def test_a_package_waiting_for_a_halted_leg_puts_a_call_off_for_one_instant() -> None:
    """At 8.0 it might still have traded; at 9.0 it is withdrawn, both legs, and the call met.

    The halted share is not quoted again, so nothing else would have ended its leg.
    """

    halt = TradingHalt(2.5, None, asset_id=HEDGE.asset_id)
    run = through_every_driver(closing(halt, FALL, Closes, quoted=3.0))
    # 10,000 and the hedge's 5,000, less 18,000; the hedge is owed 5,000 throughout.
    late = {at: price for at, price in AFTER.items() if at > 8.0}
    called, sold = alone(late, cash=10_000 + 5_000 - 18_000 - 5_000)
    assert calls(run) == called and called[0] == (9.0, 1)
    assert traded(run, LEVERED) == [(2.0, 180), *sold]
    assert traded(run, HEDGE) == [(2.0, -50)]
    gone = [entry for entry in told(run) if entry[1] == OrderStatus.CANCELLED.value]
    assert gone == [(9.0, "cancelled", "180.000000"), (9.0, "cancelled", "50.000000")]


def test_a_package_that_trades_at_the_instant_the_account_is_called_is_the_liquidation() -> None:
    """The halt ends with the instant's quotes: the package closes the pair, and none is forced."""

    halt = TradingHalt(2.5, 8.0, asset_id=HEDGE.asset_id)
    run = through_every_driver(closing(halt, FALL, Closes))
    assert traded(run, LEVERED) == [(2.0, 180), (8.0, -180)]
    assert traded(run, HEDGE) == [(2.0, -50), (8.0, 50)]
    assert calls(run) == [] and run.pipeline.portfolio.positions == {}


@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
@pytest.mark.parametrize("since", [7.5, 8.5], ids=["before-the-call", "after-it"])
def test_what_can_trade_is_sold_when_what_comes_first_is_halted(since: float, model: bool) -> None:
    """Two levered shares of ninety each. The one a call sells first is halted, for good."""

    first, second = share("HALT", priority=0), share("OPEN", priority=1)
    moves = {first.asset_id: D("0.5"), second.asset_id: D("0.5")}
    declared = ScenarioMargin(
        (
            MarginScenario("up", moves),
            MarginScenario("down", {asset: -move for asset, move in moves.items()}),
        ),
        maintenance_ratio=D("0.6"),
        floor_rate=D("0.1"),
    )
    halt = TradingHalt(since, None, asset_id=first.asset_id)

    plan = {(2.0, record.asset_id): ((90, ""),) for record in (first, second)}
    stated = account(model=declared if model else None, halts=(halt,))
    run = through_every_driver(
        played([first, second], {"HALT": FALL, "OPEN": FALL}, {SID: plan}, stated)
    )
    outside = Outside({"HALT": 90, "OPEN": 90}, -8_000, halts={"HALT": (since, math.inf)})
    quotes = [(at, symbol, price) for at, price in AFTER.items() for symbol in ("HALT", "OPEN")]
    outside.through(*quotes, marks={"HALT": 100, "OPEN": 100})
    assert outside.traded["HALT"] == [] and outside.traded["OPEN"]
    assert calls(run) == outside.called
    assert traded(run, first) == [(2.0, 90)]
    assert traded(run, second) == [(2.0, 90), *outside.traded["OPEN"]]
    # Never below nothing, which is where the account ended until the other was sold.
    points = [point.total_equity for point in run.pipeline.portfolio_snapshots]
    assert min(points) > 0


def test_a_single_position_held_by_a_halt_is_sold_when_it_reopens_and_called_once() -> None:
    """There is nothing else to sell: the order placed at the call rests through the halt."""

    marks = {**{at: price for at, price in FALL.items() if at < 9.0}}
    marks |= {float(at): 60 for at in range(9, 14)}
    halt = TradingHalt(8.5, 11.5, asset_id=LEVERED.asset_id)
    run = through_every_driver(closing(halt, marks, Plans))
    called, sold = alone(
        {at: price for at, price in marks.items() if at > 3.0}, halts={"LEVD": (8.5, 11.5)}
    )
    assert calls(run) == called == [(8.0, 1)]
    assert traded(run, LEVERED) == [(2.0, 180), *sold] and sold == [(12.0, -87)]


@pytest.mark.parametrize("package", [False, True], ids=["alone", "beside-a-package"])
def test_a_recalled_short_is_bought_in_past_a_package_that_cannot_trade(package: bool) -> None:
    """The package would cover it, and its other leg is halted. The lender does not wait."""

    recalled = lent()

    class Unwinds(Plans):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            at, asset = event.quote.timestamp, event.quote.asset_id
            if not package or (at, asset) != (4.0, recalled.asset_id):
                return super().on_quote(context, event)
            legs = (Leg(recalled.asset_id, D(100)), Leg(HEDGE.asset_id, D(-50)))
            terms = OrderTerms(time_in_force=GTC)
            return (
                Intent(
                    SID, "PAIR", D(1), timestamp=at, kind=IntentKind.PACKAGE, legs=legs, terms=terms
                ),
            )

    halt = TradingHalt(3.5, None, asset_id=HEDGE.asset_id)

    plan = {(2.0, HEDGE.asset_id): ((50, ""),), (2.0, recalled.asset_id): ((-100, ""),)}
    flat = [
        quote(record.asset_id, float(at), D(100))
        for at in range(2, 12)
        for record in (recalled, HEDGE)
    ]
    run = through_every_driver(
        family(
            [recalled, HEDGE],
            flat,
            lambda: Unwinds(plan),
            subscriptions=("quotes", "orders"),
            timing=FillTiming.SAME_EVENT,
            configure=account(cash=20_000, halts=(halt,)),
        )
    )
    # Due at 6.0, and an instant later where the package might still have covered it.
    due = 7.0 if package else 6.0
    assert buy_ins(run) == [(due, 100, 1)]
    assert traded(run, recalled) == [(2.0, -100), (due + 1.0, 100)]
    assert traded(run, HEDGE) == [(2.0, 50)]


# --------------------------------------------------------------------------- #
# Over the run's largest order
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("largest", "most"),
    [(("30", "10000000"), 30), (("1000000", "2000"), None)],
    ids=["units", "value"],
)
def test_what_is_over_the_largest_order_is_sold_at_the_calls_after(
    largest: tuple[str, str], most: int | None
) -> None:
    """Thirty at a time, or two thousand dollars' worth at the call's price."""

    record = share()
    buys = [30] * 6 if most else [20] * 9
    # Asked for at one quote they would net into one order, so a quote apart.
    plan = {(2.0 + n / 16, record.asset_id): ((units, ""),) for n, units in enumerate(buys)}
    marks = {**{2.0 + n / 16: 100 for n in range(len(buys))}, **AFTER}
    run = through_every_driver(
        played([record], {"LEVD": marks}, {SID: plan}, account(largest=largest))
    )
    sold = [trade for trade in traded(run, record) if trade[1] < 0]
    if most:
        called, expected = alone(AFTER, most=most)
        assert (calls(run), sold) == (called, expected)
    else:
        # As many as 2,000 dollars are at the call before each.
        before = dict(zip(list(AFTER)[1:], AFTER.values(), strict=False))
        assert all(-units <= 2_000 // before[at] for at, units in sold)
        assert -sold[0][1] == 2_000 // before[sold[0][0]]
    assert len(sold) >= 4 and all(orders == 1 for _, orders in calls(run))


def test_a_buy_in_over_the_largest_order_covers_in_as_many_as_it_takes() -> None:
    recalled = lent()
    plan = {(2.0 + n / 4, recalled.asset_id): ((-40, ""),) for n in range(3)}
    marks = {**{2.0 + n / 4: 100 for n in range(3)}, **{float(at): 100 for at in range(4, 12)}}
    run = through_every_driver(
        played([recalled], {"SHRT": marks}, {SID: plan}, account(largest=("50", "10000000")))
    )
    # What must be covered is said at each round, and what one order may be is placed.
    assert buy_ins(run) == [(6.0, 120, 1), (7.0, 70, 1), (8.0, 20, 1)]
    assert traded(run, recalled)[3:] == [(7.0, 50), (8.0, 50), (9.0, 20)]


def test_a_limit_no_order_in_the_instrument_is_within_leaves_the_call_recorded() -> None:
    """Lots of fifty, and no order over ten: there is nothing the run could place."""

    record = share(lot="50")
    marks = {2.0: 100, 3.0: 100, **{float(at): 45 for at in range(4, 8)}}
    inputs = played([record], {"LEVD": marks}, {SID: {}}, account(largest=("10", "10000000")))
    bought = played(
        [record], {"LEVD": marks}, {SID: {(2.0, record.asset_id): ((150, ""),)}}, account()
    )
    # The position is the wide run's; from there on the narrow one's limits are in force.
    paused = bought.paused(2)
    narrow = replace(
        paused.run.pipeline,
        risk=replace(
            paused.run.pipeline.risk,
            active_limits=inputs.config.pipeline.risk_limits,
        ),
    )
    state = replace(paused.run, pipeline=narrow)
    for record_ in bought.dataset.records[2:]:
        state, _ = RunEngine.advance(state, record_, context_factory)
    assert calls(state) == [(4.0, 0), (5.0, 0), (6.0, 0), (7.0, 0)]
    assert traded(state, record) == [(2.0, 150)]


@pytest.mark.parametrize(("least", "covered"), [("1", 37), ("100", 0)])
def test_a_hedge_no_order_would_improve_is_left_alone(least: str, covered: int) -> None:
    """Long 160 and short 150 of two that move together, or apart by a tenth of their value.

    The short is at 115, so 1,150 are left of 3,400. Its rise by 15% beside the long's by 5%
    would lose 1,787.50, less 17.25 for each one bought back: 37 make it 1,149.25. A hundred,
    the least it trades in, would leave the long unhedged, and 2,050 to lose.
    """

    long, hedge = share("LONG", purchase_on_margin=False), share("HEDG", least=least)
    futures = InstrumentEconomics(
        D(1), SettlementModel.FUTURES_VARIATION, lot=LotSpecification(D(1), D(least))
    )
    long, hedge = (replace(record, economics=futures) for record in (long, hedge))
    declared = ScenarioMargin(
        (
            MarginScenario("up", {long.asset_id: D("0.2"), hedge.asset_id: D("0.2")}),
            MarginScenario("down", {long.asset_id: D("-0.2"), hedge.asset_id: D("-0.2")}),
            MarginScenario("apart", {long.asset_id: D("0.05"), hedge.asset_id: D("0.15")}),
        ),
        maintenance_ratio=D("0.8"),
        floor_rate=D("0.01"),
    )
    plan = {(2.0, long.asset_id): ((160, ""),), (2.0, hedge.asset_id): ((-150, ""),)}
    marks = {"LONG": {2.0: 100, 3.0: 100, 4.0: 100}, "HEDG": {2.0: 100, 3.0: 115, 4.0: 115}}
    run = through_every_driver(
        played([long, hedge], marks, {SID: plan}, account(cash=3_400, model=declared))
    )
    assert traded(run, hedge) == [(2.0, -150), (4.0, covered)][: 1 + bool(covered)]
    assert calls(run)[0] == (3.0, int(bool(covered)))


def test_a_position_no_order_of_the_runs_fits_in_leaves_the_call_to_the_next() -> None:
    """The first trades in lots of fifty, and no order may be over ten: the second is reduced."""

    lots, single = share("LOTS", lot="50", priority=0), share("UNIT", priority=1)
    marks = {at: price for at, price in FALL.items() if at < 12.0}
    wide = played(
        [lots, single],
        {"LOTS": marks, "UNIT": marks},
        {SID: {(2.0, lots.asset_id): ((100, ""),), (2.0, single.asset_id): ((80, ""),)}},
        account(),
    )
    paused = wide.paused(4)  # both are held, and the narrow limits are in force from here on
    pipeline = paused.run.pipeline
    limits = replace(pipeline.risk.active_limits, order_size=OrderSizeLimit(D(10), WIDE))
    state = replace(
        paused.run,
        pipeline=replace(pipeline, risk=replace(pipeline.risk, active_limits=limits)),
    )
    for record in wide.dataset.records[4:]:
        state, _ = RunEngine.advance(state, record, context_factory)
    assert traded(state, lots) == [(2.0, 100)]
    assert traded(state, single)[1:] == [(at, -10) for at in (8.0, 9.0, 10.0, 11.0)]


# --------------------------------------------------------------------------- #
# Under the instrument's smallest
# --------------------------------------------------------------------------- #

#: A short of a hundred on nine tenths of its value, called at 106 for want of two of them.
TIGHT: dict[str, Any] = {
    "initial": D("0.9"),
    "maintenance": D("0.89"),
    "purchase_on_margin": False,
}
RISE = {2.0: 100, 3.0: 106, 4.0: 106, 5.0: 106, 6.0: 106}


@pytest.mark.parametrize(
    ("record", "covered"),
    [
        (share(**TIGHT), 2),
        (share(least="20", **TIGHT), 20),
        (share(worth="2000", **TIGHT), 19),
        (share(lot="5", worth="2000", **TIGHT), 20),
        (share(least="20", worth="2500", **TIGHT), 24),
    ],
    ids=["none", "units", "value", "value-in-lots", "both"],
)
@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
def test_a_liquidation_is_no_smaller_than_the_smallest_order(
    record: InstrumentRecord, covered: int, model: bool
) -> None:
    """2,000 dollars at 106 is nineteen units, and twenty in lots of five."""

    # The same requirement either way: nine tenths of the value, as a scenario's loss.
    moves = {record.asset_id: D("0.9")}
    declared = ScenarioMargin(
        (MarginScenario("up", moves), MarginScenario("down", {record.asset_id: D("-0.9")})),
        maintenance_ratio=D("0.89") / D("0.9"),
        floor_rate=D("0.1"),
    )
    run = through_every_driver(
        played(
            [record],
            {"LEVD": RISE},
            {SID: {(2.0, record.asset_id): ((-100, ""),)}},
            account(model=declared if model else None),
        )
    )
    assert traded(run, record) == [(2.0, -100), (4.0, covered)]
    assert calls(run) == [(3.0, 1)]


@pytest.mark.parametrize(
    ("record", "covered"),
    [(lent(left=97), 3), (lent(record=share("SHRT", least="25"), left=97), 25)],
    ids=["none", "units"],
)
def test_a_buy_in_is_no_smaller_than_the_smallest_order(
    record: InstrumentRecord, covered: int
) -> None:
    marks = {float(at): 100 for at in range(2, 10)}
    run = through_every_driver(
        played([record], {"SHRT": marks}, {SID: {(2.0, record.asset_id): ((-100, ""),)}}, account())
    )
    # Three are recalled: what is said is what must be covered, and what is bought what can be.
    assert buy_ins(run) == [(6.0, 3, 1)]
    assert traded(run, record) == [(2.0, -100), (7.0, covered)]


@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
def test_a_position_smaller_than_any_order_is_left_and_the_next_reduced(model: bool) -> None:
    """Reduced first by its priority, and thirty are held where an order is of fifty or more."""

    dust, kept = share("DUST", least="50", priority=0), share("KEPT", priority=1)
    split = replace(dust, economics=replace(share(least="1").economics, lot=None))  # type: ignore[type-var]
    marks = {at: price for at, price in FALL.items() if at < 10.0}
    plan = {(2.0, dust.asset_id): ((30, ""),), (2.0, kept.asset_id): ((150, ""),)}
    moves = {dust.asset_id: D("0.5"), kept.asset_id: D("0.5")}
    declared = ScenarioMargin(
        (
            MarginScenario("up", moves),
            MarginScenario("down", {asset: -move for asset, move in moves.items()}),
        ),
        maintenance_ratio=D("0.6"),
        floor_rate=D("0.1"),
    )
    stated = account(model=declared if model else None)
    bought = played([split, kept], {"DUST": marks, "KEPT": marks}, {SID: plan}, stated)
    assert split.asset_id == dust.asset_id
    records = played([dust, kept], {"DUST": marks, "KEPT": marks}, {SID: plan}, stated)
    paused = bought.paused(2)
    pipeline = paused.run.pipeline
    config = replace(pipeline.config, instruments=records.config.pipeline.instruments)
    state = replace(paused.run, pipeline=replace(pipeline, config=config))
    for record in bought.dataset.records[2:]:
        state, _ = RunEngine.advance(state, record, context_factory)
    sold = [trade for trade in traded(state, kept) if trade[1] < 0]
    assert sold and traded(state, dust) == [(2.0, 30)]


# --------------------------------------------------------------------------- #
# Held by several strategies
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("lot", "worth", "parts", "sold"),
    [
        # Ninety are called for, and a hundred in lots of fifty: neither's part is one.
        ("50", None, {"A": 100, "B": 100}, 100),
        # Thirty and seventy in lots of ten.
        ("10", None, {"A": 60, "B": 120}, 90),
        # One of them holds less than a lot of it.
        ("50", None, {"A": 30, "B": 170}, 100),
        ("1", None, {"A": 100, "B": 100}, 97),
        # At 60, half of what is sold is worth 2,900 and all of it twice that.
        ("1", "5000", {"A": 100, "B": 100}, 97),
    ],
)
def test_a_position_held_between_strategies_is_sold_as_one_order(
    lot: str, worth: str | None, parts: dict[str, int], sold: int
) -> None:
    record = share(lot=lot, least=lot, worth=worth)
    held = sum(parts.values())
    marks = {at: price for at, price in FALL.items() if at < 9.5}
    run = through_every_driver(
        played(
            [record],
            {"LEVD": marks},
            {sid: {(2.0, record.asset_id): ((units, ""),)} for sid, units in parts.items()},
            account(*parts, cash=held * 100 - held * 100 * 8 // 18),
        )
    )
    after = {at: price for at, price in marks.items() if at > 3.0}
    owed = -(held * 100 * 8 // 18)
    assert alone(after, held, owed, lot=int(lot), least=int(lot)) == ([(8.0, 1)], [(9.0, -sold)])
    assert traded(run, record) == [(2.0, held), (9.0, -sold)]
    # One order, each of them asking for its own part of it.
    order = run.pipeline.oms.orders.orders()[-1]
    assert (order.quantity, order.status) == (D(sold), OrderStatus.FILLED)
    shares = dict(run.pipeline.allocation.strategy_positions or {})
    left = {sid: shares[sid].get(record.asset_id, D(0)) for sid in parts}
    assert sum(left.values()) == held - sold
    for sid, units in parts.items():
        assert abs((units - left[sid]) - D(sold * units) / held) <= 1


@pytest.mark.parametrize("lots", [True, False], ids=["single-units", "no-lots"])
def test_parts_of_a_unit_add_up_to_whole_ones(lots: bool) -> None:
    """Three strategies hold a hundred shares in thirds; the run trades whole ones."""

    record = share(**TIGHT)
    if not lots:
        record = replace(record, economics=None)
    thirds = {"A": "-33.333333", "B": "-33.333333", "C": "-33.333334"}
    run = through_every_driver(
        played(
            [record],
            {"LEVD": RISE},
            {sid: {(2.0, record.asset_id): ((units, ""),)} for sid, units in thirds.items()},
            account(*thirds, whole=True),
        )
    )
    # Two between three: none has a whole one to buy back, and two are bought.
    assert traded(run, record) == [(2.0, -100), (4.0, 2)]
    order = run.pipeline.oms.orders.orders()[-1]
    assert order.quantity == D(2)
    shares = dict(run.pipeline.allocation.strategy_positions or {})
    back = {sid: shares[sid][record.asset_id] - D(units) for sid, units in thirds.items()}
    assert back == {"A": D("0.666666"), "B": D("0.666666"), "C": D("0.666668")}


def test_a_buy_in_of_a_short_held_between_strategies_is_one_order() -> None:
    recalled = lent(record=share("SHRT", lot="50", least="50"), left=50)
    marks = {float(at): 100 for at in range(2, 10)}
    plans = {sid: {(2.0, recalled.asset_id): ((-50, ""),)} for sid in ("A", "B")}
    run = through_every_driver(played([recalled], {"SHRT": marks}, plans, account("A", "B")))
    assert buy_ins(run) == [(6.0, 50, 1)]
    assert traded(run, recalled) == [(2.0, -100), (7.0, 50)]
    shares = dict(run.pipeline.allocation.strategy_positions or {})
    assert [shares[sid][recalled.asset_id] for sid in ("A", "B")] == [D(-25), D(-25)]


# --------------------------------------------------------------------------- #
# Through a displayed book
# --------------------------------------------------------------------------- #


def test_a_calls_sale_takes_each_displayed_price_of_the_book() -> None:
    """Forty are bid for ten cents under the middle, sixty at twenty: the called sale walks them."""

    def shown(at: float, middle: int) -> DepthSnapshot:
        steps = [(D(n) / 10, D(size)) for n, size in ((1, 40), (2, 60), (3, 200))]
        bids = tuple(OrderBookLevel(middle - away, size, 1) for away, size in steps)
        asks = tuple(OrderBookLevel(middle + away, size, 1) for away, size in steps)
        return DepthSnapshot(LEVERED.asset_id, at, int(at), bids, asks, "XNAS", "USD")

    class Buys(BaseStrategy):
        def on_depth(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            if event.timestamp != 2.0:
                return ()
            return (Intent(SID, LEVERED.asset_id, D(180), timestamp=2.0),)

    def walks(config: RunConfig) -> RunConfig:
        return replace(account()(config), fill_policy=BookWalkFill())

    data = [shown(at, middle) for at, middle in FALL.items()]
    inputs = family([LEVERED], data, Buys, subscriptions=("depth",), timing=FillTiming.SAME_EVENT,
                    configure=walks)  # fmt: skip
    run = through_every_driver(inputs)
    taken = [(f.filled_at, int(f.quantity), f.price) for f in run.pipeline.fills]
    # Bought up the asks, and called at 60, 45 and 40: each sale the next event's, down the bids.
    assert taken == [
        (2.0, 40, D("100.1")), (2.0, 60, D("100.2")), (2.0, 80, D("100.3")),
        (9.0, 40, D("54.9")), (9.0, 48, D("54.8")),
        (12.0, 40, D("39.9")), (12.0, 11, D("39.8")), (13.0, 18, D("39.8")),
    ]  # fmt: skip
    cash = 10_000 - sum(q * p for _, q, p in taken[:3]) + sum(q * p for _, q, p in taken[3:])
    assert run.pipeline.portfolio.cash.balance("USD") == cash
