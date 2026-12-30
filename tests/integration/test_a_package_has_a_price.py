"""A package is traded at a net price or better, or not at all (V45-F25, ADR-0110).

A spread is a price of its own: what is paid for one leg less what is received for another. Until
v4.5 a package was a market order, and filled at whatever the next instant showed. With a limit it
waits until what it comes to is within it, every leg at once, and rests as any limit order does.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, OrderStatus
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.slippage import FixedSlippage
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent, IntentKind, Leg, PackageRefused
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
CASH = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)
A, B = (InstrumentRecord(n, AssetType.EQUITY, "XSYN", "USD", economics=CASH) for n in "AB")
GTC = TimeInForce.GTC


def _spread(limit: str, size: int = 100, tif: TimeInForce = GTC, by: str = SID) -> Intent:
    """One of A for each of B sold, ``size`` times, for ``limit`` a pair or better."""

    terms = OrderTerms.limit(D(limit), tif)
    legs = (Leg(A.asset_id, D(1)), Leg(B.asset_id, D(-1)))
    return Intent(by, "A-B", D(size), terms=terms, kind=IntentKind.PACKAGE, legs=legs)


class _Says(BaseStrategy):
    def __init__(self, plan: Mapping[int, Sequence[Intent]]) -> None:
        self._plan, self._seen = plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(replace(i, timestamp=event.timestamp) for i in self._plan.get(self._seen, ()))

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _inputs(
    plan: Mapping[int, Sequence[Intent]],
    prices: Sequence[tuple[str, ...]],
    *,
    records: Sequence[InstrumentRecord] = (A, B),
    volume: Sequence[int] | None = None,
    second: Mapping[int, Sequence[Intent]] | None = None,
    configure: Callable[[RunConfig], RunConfig] = lambda config: config,
) -> Inputs:
    sizes = volume or [10**6] * len(prices)
    data = [
        Bar(r.asset_id, 60.0 * n, *(D(p),) * 4, D(size), None, None, TimeFrame.parse("1m"))
        for n, (row, size) in enumerate(zip(prices, sizes, strict=True), 1)
        for r, p in zip(records, row, strict=True)
    ]
    plans = {SID: plan} if second is None else {SID: plan, "TWO": second}
    return book(
        records, data, lambda: {name: _Says(held) for name, held in plans.items()},
        capital=dict.fromkeys(plans, D(10**6)), subscriptions=("slices",),
        timing=FillTiming.NEXT_EVENT, configure=configure,
    )  # fmt: skip


def _ran(inputs: Inputs) -> RunState:
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    return through_every_driver(inputs) if run.pipeline.fills else run


def _fills(run: RunState) -> list[tuple[int, int, str]]:
    return [
        (round(f.filled_at / 60), int(f.quantity if f.side.name == "BUY" else -f.quantity),
         f"{f.price.normalize():f}")
        for f in run.pipeline.fills
    ]  # fmt: skip


#: A less B: 2.00, 2.00, 1.75, 1.50, 1.25.
FALLING = [("10", "8"), ("10", "8"), ("9.75", "8"), ("9.5", "8"), ("9.5", "8.25")]


@pytest.mark.parametrize(
    ("limit", "filled"),
    [
        ("2.00", [(2, 100, "10"), (2, -100, "8")]),
        ("1.99", [(3, 100, "9.75"), (3, -100, "8")]),  # at the next it is better, and better it is
        ("1.50", [(4, 100, "9.5"), (4, -100, "8")]),
        ("1.49", [(5, 100, "9.5"), (5, -100, "8.25")]),
        ("1.24", []),
    ],
)
def test_it_is_bought_at_its_limit_or_better_and_rests_until_then(
    limit: str, filled: list[tuple[int, int, str]]
) -> None:
    assert _fills(_ran(_inputs({1: [_spread(limit)]}, FALLING))) == filled


@pytest.mark.parametrize(("limit", "at"), [("2.00", 2), ("2.01", 0)])
def test_it_is_sold_for_its_limit_or_more(limit: str, at: int) -> None:
    run = _ran(_inputs({1: [_spread(limit, size=-100)]}, FALLING))
    assert _fills(run) == ([] if not at else [(at, -100, "10"), (at, 100, "8")])


def test_one_that_is_paid_to_take_has_a_price_below_nothing() -> None:
    """B less A is -2.00 where A is 10: to be paid 1.75 for it is a limit of -1.75."""

    legs = (Leg(B.asset_id, D(1)), Leg(A.asset_id, D(-1)))
    asked = replace(_spread("1"), legs=legs, terms=OrderTerms.limit(D("-1.75"), GTC))
    rising = [("10", "8"), ("9.5", "8"), ("9.75", "8"), ("10", "8")]
    assert _fills(_ran(_inputs({1: [asked]}, rising))) == [(3, 100, "8"), (3, -100, "9.75")]


def test_what_a_unit_is_worth_is_in_the_price() -> None:
    """A hundred shares at 50 and one call written on them at 2.00: 4,800 for the pair of them."""

    option = InstrumentRecord(
        "C", AssetType.EQUITY, "XSYN", "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM),
    )  # fmt: skip
    legs = (Leg(A.asset_id, D(100)), Leg(option.asset_id, D(-1)))
    prices = [("50", "2"), ("50", "1.99"), ("50", "2.00"), ("49", "2")]
    for limit, at in (("4800", 3), ("4799", 4), ("4801", 2)):
        asked = Intent(
            SID, "BUY-WRITE", D(1), terms=OrderTerms.limit(D(limit), GTC),
            kind=IntentKind.PACKAGE, legs=legs,
        )  # fmt: skip
        run = _ran(_inputs({1: [asked]}, prices, records=(A, option)))
        assert [n for n, _, _ in _fills(run)] == [at, at], limit


def test_what_trading_costs_is_held_to_the_limit_as_any_orders_is() -> None:
    """A cent of slippage on each leg makes a spread of 2.00 cost 2.02."""

    def slipping(config: RunConfig) -> RunConfig:
        simulator = replace(config.pipeline.simulator, slippage_model=FixedSlippage(D("0.01")))
        assert isinstance(simulator, ExecutionSimulator)
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    still = [("10", "8")] * 3
    assert _fills(_ran(_inputs({1: [_spread("2.01")]}, still, configure=slipping))) == []
    run = _ran(_inputs({1: [_spread("2.02")]}, still, configure=slipping))
    assert _fills(run) == [(2, 100, "10.01"), (2, -100, "7.99")]


SESSIONS = MarketCalendar(
    "XSYN", "UTC", dict.fromkeys(range(7), (SessionWindow(time(0), time(0, 3, 30)),))
)


def _dated(config: RunConfig) -> RunConfig:
    calendars = VenueCalendars({"XSYN": SESSIONS})
    return replace(config, pipeline=replace(config.pipeline, calendars=calendars))


def test_one_good_for_the_day_ends_with_it() -> None:
    """The day ends at 210 seconds, between the third bar and the fourth, which would fill it."""

    for tif, count in ((TimeInForce.DAY, 0), (GTC, 2)):
        inputs = _inputs({1: [_spread("1.50", tif=tif)]}, FALLING, configure=_dated)
        run = _ran(inputs)
        assert len(run.pipeline.fills) == count
        ended = {order.status for order in run.pipeline.oms.orders.orders()}
        assert ended == {OrderStatus.FILLED if count else OrderStatus.EXPIRED}


def test_one_the_market_shows_too_little_for_rests_and_is_not_withdrawn() -> None:
    capped = LiquidityCappedFill(D("0.1"))
    inputs = _inputs(
        {1: [_spread("2.00")]}, [("10", "8")] * 4, volume=[10**6, 500, 999, 1000],
        configure=lambda config: replace(config, fill_policy=capped),
    )  # fmt: skip
    assert [n for n, _, _ in _fills(_ran(inputs))] == [4, 4]


def test_only_packages_at_one_price_net() -> None:
    same = _ran(
        _inputs({1: [_spread("2.00", 60)]}, FALLING, second={1: [_spread("2.00", 40, by="TWO")]})
    )
    assert _fills(same) == [(2, 100, "10"), (2, -100, "8")]
    apart = _ran(
        _inputs({1: [_spread("2.00", 60)]}, FALLING, second={1: [_spread("1.75", 40, by="TWO")]})
    )
    assert _fills(apart) == [
        (2, 60, "10"), (2, -60, "8"), (3, 40, "9.75"), (3, -40, "8"),
    ]  # fmt: skip


def test_a_run_saved_while_one_rests_fills_it_as_it_would_have() -> None:
    inputs = _inputs({1: [_spread("1.50")]}, FALLING)
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, 2 * len(FALLING), 2):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


def _why(run: RunState) -> list[str]:
    return [e.reason for e in run.pipeline.strategy.events if isinstance(e, PackageRefused)]


def test_what_cannot_be_held_to_one_price_is_refused() -> None:
    day = _ran(_inputs({1: [_spread("2.00", tif=TimeInForce.DAY)]}, FALLING))
    assert "no calendar declared" in _why(day)[0]
    stop = replace(_spread("2.00"), terms=OrderTerms.stop(D(2), GTC))
    assert "market or a limit order" in _why(_ran(_inputs({1: [stop]}, FALLING)))[0]

    euro = InstrumentRecord("E", AssetType.EQUITY, "XSYN", "EUR", economics=CASH)
    legs = (Leg(A.asset_id, D(1)), Leg(euro.asset_id, D(-1)))

    def both(config: RunConfig) -> RunConfig:
        held = config.pipeline
        budget = held.budget.in_currency("USD")
        pipeline = replace(held, also_settles=frozenset({"EUR"}), budget=budget)
        return replace(config, pipeline=pipeline)

    mixed = _inputs(
        {1: [replace(_spread("2.00"), legs=legs)]}, FALLING, records=(A, euro), configure=both
    )
    rate = FxRate("EUR", "USD", D("1.10"), 1.0, "test")
    run = replace(mixed, schedule=RunSchedule.of(rates=[rate])).uninterrupted().run
    assert "a limit is one price" in _why(run)[0]
