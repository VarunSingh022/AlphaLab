"""Two strategies that ask for opposite sides of one instrument each have what they asked for.

V45-F80, ADR-0133. In an account strategies share, what one buys and another sells is one order
for the difference. Where there was no difference there was no order, and until v4.5 neither had
what it asked for: each was flat in its own book, was told nothing, and asked again at every step.
A hundred against ninety-nine gave each its own. And a buyer and a seller at one limit were one
order too, so the seller waited with the buyer for a price it was already past (V45-F81). Found by
experiment S45-32.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import StrategiesCrossed
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import book
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
ONE = InstrumentRecord("ONE", AssetType.EQUITY, "XSYN", "USD")
TWO = InstrumentRecord("TWO", AssetType.EQUITY, "XSYN", "USD")
MARKET = OrderTerms()
#: Two instruments at four instants.
RECORDS = 8
SPREAD = (Leg(ONE.asset_id, D(1)), Leg(TWO.asset_id, D(-1)))


class _Asks(KeepsState):
    """Asks for what it is given to at each of its looks, and keeps what it is told."""

    KEEPS = ("heard", "seen")

    def __init__(self, name: str, asks: Mapping[int, tuple[Intent, ...]]) -> None:
        self.name, self.asks, self.seen = name, asks, 0
        self.heard: list[tuple[str, str, str, str]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != TWO.asset_id:
            return ()
        self.seen += 1
        now = event.quote.timestamp
        return [
            replace(each, strategy_id=self.name, timestamp=now)
            for each in self.asks.get(self.seen, ())
        ]

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        part = event.attributed_quantity
        self.heard.append((event.instrument, event.side, f"{part.normalize():f}",
                           str(event.fill_price)))  # fmt: skip
        return ()


def _delta(units: str, record: InstrumentRecord = ONE, terms: OrderTerms = MARKET) -> Intent:
    return Intent("", record.asset_id, D(units), terms=terms)


def _target(units: str) -> Intent:
    return Intent("", ONE.asset_id, D(units), kind=IntentKind.TARGET_QUANTITY)


def _spread(units: str, terms: OrderTerms = MARKET) -> Intent:
    return Intent("", "SPREAD", D(units), kind=IntentKind.PACKAGE, legs=SPREAD, terms=terms)


def _inputs(
    a: Mapping[int, tuple[Intent, ...]], b: Mapping[int, tuple[Intent, ...]],
    prices: tuple[int, ...] = (100, 100, 110, 120), *, ceiling: bool = False, whole: bool = True,
) -> Inputs:  # fmt: skip
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        budget = replace(pipeline.budget, enforce_strategy_budgets=ceiling)
        constraints = replace(pipeline.allocation_constraints, enforce_integer_quantities=whole)
        pipeline = replace(pipeline, budget=budget, allocation_constraints=constraints)
        return replace(config, pipeline=pipeline)

    quotes = [
        Quote(each.asset_id, 100.0 * n + place, D(price), D(price), D(10**6), D(10**6), "XSYN",
              "USD")
        for n, price in enumerate(prices, 1) for place, each in enumerate((ONE, TWO))
    ]  # fmt: skip
    return book(
        (ONE, TWO), quotes, lambda: {"A": _Asks("A", a), "B": _Asks("B", b)},
        capital={"A": D(100_000), "B": D(100_000)}, configure=configured,
        subscriptions=("quotes", "fills"),
    )  # fmt: skip


def _run(inputs: Inputs) -> RunState:
    """The backtest, and a replay of it stopped at every record that ends the same."""

    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    )  # fmt: skip
    assert run.run.strategy_failures == ()
    whole = digest_run(inputs.uninterrupted()).result_id
    for records in range(1, RECORDS):
        paused = json.loads(serialize(capture_replay(inputs.paused(records))))
        assert digest_run(inputs.resumed(read_replay(paused))).result_id == whole, records
    return run.run


def _own(run: RunState, record: InstrumentRecord = ONE) -> dict[str, Decimal]:
    return dict(AllocationEngine.shares_of(run.pipeline.allocation, record.asset_id))


def _crossings(run: RunState) -> list[StrategiesCrossed]:
    return [each for each in run.pipeline.allocation.events if isinstance(each, StrategiesCrossed)]


def _heard(run: RunState, name: str) -> list[tuple[str, str, str, str]]:
    strategy = run.pipeline.strategy.strategies[name].instance
    assert isinstance(strategy, _Asks)
    return strategy.heard


def test_each_has_what_it_asked_for_and_the_account_trades_nothing() -> None:
    """A wants fifty and B would be short fifty. Each then closes, and the account deals once."""

    run = _run(_inputs({1: (_delta("50"),)}, {1: (_delta("-50"),)}))
    assert run.pipeline.fills == () and ONE.asset_id not in run.pipeline.portfolio.positions
    assert _own(run) == {"A": 50, "B": -50}
    (crossed,) = _crossings(run)
    assert crossed.price == 100 and crossed.timestamp == 101.0
    assert _heard(run, "A") == [(ONE.asset_id, "buy", "50", "100")]
    assert _heard(run, "B") == [(ONE.asset_id, "sell", "-50", "100")]

    later = _run(_inputs({1: (_delta("50"),), 3: (_delta("-50"),)}, {1: (_delta("-50"),)}))
    assert _own(later) == {"B": -50}
    (sold,) = later.pipeline.fills
    assert (sold.side.name, sold.quantity) == ("SELL", D(50))


def test_a_target_is_met_once_and_not_asked_for_again() -> None:
    every = dict.fromkeys(range(1, 5), ())
    run = _run(_inputs({n: (_target("50"),) for n in every}, {n: (_target("-50"),) for n in every}))
    assert len(_crossings(run)) == 1 and _own(run) == {"A": 50, "B": -50}


def test_what_is_over_of_a_fraction_is_shared_as_it_was_asked() -> None:
    """Of 50.3 wanted and 50 offered, in an account that trades whole units, 50 change hands."""

    run = _run(_inputs({1: (_delta("50.3"),)}, {1: (_delta("-50"),)}))
    assert _own(run) == {"A": 50, "B": -50}
    run = _run(_inputs({1: (_delta("50.3"),)}, {1: (_delta("-50"),)}, whole=False))
    assert _own(run) == {"A": D("50.3"), "B": -50}, "the three tenths are an order"


def test_a_ceiling_counts_what_was_taken_from_another() -> None:
    """A may put in 100,000. Six hundred at 100 taken from B leave room for four hundred."""

    asks = {1: (_delta("600"),), 2: (_delta("401"),), 3: (_delta("363"),)}
    level = (100, 100, 110, 110)
    run = _run(_inputs(asks, {1: (_delta("-600"),)}, level, ceiling=True))
    held = run.pipeline.allocation.strategy_capital["A"]
    assert held.deployed_total == 60_000 + 363 * 110
    assert _own(run) == {"A": 963, "B": -600}


@pytest.mark.parametrize("terms", [OrderTerms.at_close(), OrderTerms.at_open()])
def test_for_an_auction_each_is_placed_as_it_was_asked(terms: OrderTerms) -> None:
    ask = {1: (_delta("50", terms=terms),)}, {1: (_delta("-50", terms=terms),)}
    run = _run(_inputs(*ask))
    sides = [(each.side.name, each.quantity) for each in run.pipeline.allocation.history]
    assert sorted(sides) == [("BUY", D(50)), ("SELL", D(50))] and _crossings(run) == []


def test_a_seller_at_a_limit_does_not_wait_for_the_buyer() -> None:
    """Both name 95 in a market of 100: the seller trades at once, at 100, and the buyer waits."""

    limit = OrderTerms.limit(D(95))
    for bought in ("50", "80"):
        ask = {1: (_delta(bought, terms=limit),)}, {1: (_delta("-50", terms=limit),)}
        run = _run(_inputs(*ask))
        (sold,) = run.pipeline.fills
        assert (sold.side.name, sold.quantity, sold.price) == ("SELL", D(50), D(100))
        assert _own(run) == {"B": -50}
        (waiting,) = run.working_orders
        assert (waiting.side.name, waiting.quantity) == ("BUY", D(bought))


def test_opposite_packages_change_hands_leg_by_leg() -> None:
    run = _run(_inputs({1: (_spread("10"),)}, {1: (_spread("-10"),)}))
    assert run.pipeline.fills == ()
    assert _own(run) == {"A": 10, "B": -10} and _own(run, TWO) == {"A": -10, "B": 10}


def test_it_is_written_only_where_it_happened() -> None:
    def saved(b: str) -> dict[str, Any]:
        inputs = _inputs({1: (_delta("50"),)}, {1: (_delta(b),)})
        payload = json.loads(serialize(capture_replay(inputs.paused(4))))
        pipeline: dict[str, Any] = payload["run"]["pipeline"]["allocation"]
        return pipeline

    assert saved("-50")["schema_version"] == 5
    assert "StrategiesCrossed" in {each["event_type"] for each in saved("-50")["events"]}
    assert saved("-49")["schema_version"] == 3


def test_a_package_whose_other_side_is_refused_is_placed_alone() -> None:
    """B has spent its ceiling, so its ten of the spread are refused, and A has nobody to take
    its ten from. They are placed, and wait for an instant that prices both legs, as any do."""

    asks = {1: (_delta("999"),), 2: (_spread("-10"),)}
    run = _run(_inputs({2: (_spread("10"),)}, asks, (100, 100, 100, 100), ceiling=True))
    assert _own(run) == {"B": 999} and _crossings(run) == []
    legs = {str(each.order_id.value): each for each in run.working_orders}
    assert sorted((each.side.name, str(each.quantity.normalize())) for each in legs.values()) == [
        ("BUY", "1E+1"), ("SELL", "1E+1")
    ]  # fmt: skip
    asked = run.pipeline.allocation.contributions
    assert set(asked) == set(legs)
    assert {each.strategy_id for of in asked.values() for each in of} == {"A"}
