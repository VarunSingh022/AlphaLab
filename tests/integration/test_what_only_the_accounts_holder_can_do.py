"""An exercise and a conversion are made by whoever holds the account, not by a session (ADR-0139).

Until v4.5 a strategy that exercised its calls in a live session had them turned into shares in
AlphaLab's book, and paid for, when nobody had asked its broker for anything (V45-F107). The book
was wrong from then on, and every order the strategy placed after it was judged on that book.

A session refuses it and says who is to be asked. The host asks them, and books what they did,
for the strategy whose it was. The oracle is the backtest, where the run is the holder.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.broker.broker import BrokerEngine
from alphalab.market.record import MarketRecord
from alphalab.portfolio.corporate_actions import ExchangeLeg, Exercise, HoldingExchange
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState
from alphalab.strategy.events import ConversionRefused, ExerciseRefused, Intent
from tests.integration import test_a_holder_converts_what_it_holds as converts
from tests.integration import test_strategy_directed_exercise as directed
from tests.integration.harness import context_factory
from tests.integration.test_a_session_hears_its_venue import Street, trade
from tests.integration.test_option_lifecycle import AM_CALL, SHARE, config

D = Decimal
CALL = AM_CALL.asset_id
#: When the broker says that it has exercised them: a quote after it was asked.
CONFIRMED = 5.0
type Plans = Mapping[str, directed.Plan]


def _asks(sid: str, bought: str, exercised: str | None = None) -> directed.Plan:
    """Buys at the first quote, and exercises at the third if it is to."""

    plan: dict[tuple[float, str], tuple[Intent, ...]] = {
        (2.0, CALL): (directed.hold(sid, CALL, bought),)
    }
    if exercised is not None:
        plan[4.0, CALL] = (directed.exercise(sid, CALL, exercised, 4.0),)
    return plan


def _live(config: RunConfig) -> RunConfig:
    return replace(
        config, mode=ExecutionMode.LIVE,
        pipeline=replace(config.pipeline, routing=ExecutionRouting.EXTERNAL),
    )  # fmt: skip


def _session(config: RunConfig, strategies: Any, records: Iterable[MarketRecord]) -> LiveRunState:
    """A session over ``records`` whose venue fills each order at once, at the price asked."""

    venue = Street()
    state = LiveSession.initialize(
        _live(config), strategies, BrokerEngine.initialize("STREET", D(10**7), "USD"),
        RoutingConfig(venue="STREET", currency="USD"),
    )  # fmt: skip
    state, _ = LiveSession.connect(state, venue, 1.5)
    given = tuple(records)
    for n, record in enumerate(given):
        at = record.timestamp
        state, _ = LiveSession.advance(state, record, context_factory, venue)
        if n + 1 == len(given) or given[n + 1].timestamp != at:
            state, _, _ = LiveSession.close_slice(state, venue, context_factory, at)
        for k, order in enumerate(state.run.working_orders):
            price = state.run.pipeline.market_prices[order.asset_id]
            fill = trade(order, f"X{n}-{k}", order.quantity, price, at)
            state, _ = LiveSession.apply_venue_events(state, [fill])
    return state


def _calls(plans: Plans) -> LiveRunState:
    """The session up to the quote after the one the exercise is asked for at."""

    account = config((AM_CALL, SHARE), tuple(plans))
    records = [each for each in directed.inputs(AM_CALL).records if each.timestamp <= CONFIRMED]
    return _session(account, directed.strategies(plans), records)


def _held(state: RunState) -> dict[str, Decimal]:
    positions = state.pipeline.portfolio.positions
    held = {name: p.quantity for name, p in positions.items() if p.quantity}
    return {**held, "cash": state.pipeline.portfolio.cash.balances["USD"]}


def _shares(state: RunState, asset_id: str) -> dict[str, Decimal]:
    return dict(AllocationEngine.shares_of(state.pipeline.allocation, asset_id))


def _refused(state: LiveRunState) -> list[ExerciseRefused]:
    return [e for e in state.run.pipeline.strategy.events if isinstance(e, ExerciseRefused)]


def test_a_session_moves_nothing_and_says_who_is_to_be_asked_for_what() -> None:
    state = _calls({"S": _asks("S", "2", "2")})
    assert _held(state.run)[CALL] == 2 and SHARE.asset_id not in _held(state.run)
    (asked,) = _refused(state)
    assert (asked.strategy_id, asked.asset_id, asked.contracts) == ("S", CALL, D(2))
    assert asked.reason == (
        "ACMEC100 on XOPT is exercised by whoever holds it for the account, and not by this run: "
        "instruct them, and book it when it is done (LiveSession.exercise)."
    )


def test_once_its_holder_has_made_it_the_book_is_the_backtests() -> None:
    plans = {"S": _asks("S", "2", "2")}
    state = LiveSession.exercise(_calls(plans), Exercise(CALL, D(2), reference="OCC-1"), CONFIRMED)
    tested = directed.run(AM_CALL, plans)
    assert _held(state.run) == _held(tested.run)
    assert _shares(state.run, SHARE.asset_id) == {"S": D(200)}


def test_of_two_that_hold_the_same_it_is_booked_to_the_one_that_asked() -> None:
    plans = {"ASKS": _asks("ASKS", "2", "2"), "KEEPS": _asks("KEEPS", "6")}
    state, made = _calls(plans), Exercise(CALL, D(2))
    (asked,) = _refused(state)
    booked = LiveSession.exercise(state, made, CONFIRMED, part={asked.strategy_id: asked.contracts})
    assert _shares(booked.run, SHARE.asset_id) == {"ASKS": D(200)}
    assert _shares(booked.run, CALL).get("KEEPS") == 6
    # Not told whose, it is taken of each in proportion, in whole contracts: one that was kept goes.
    everybody = LiveSession.exercise(state, made, CONFIRMED)
    assert _shares(everybody.run, SHARE.asset_id) == {"ASKS": D(100), "KEEPS": D(100)}
    assert _held(everybody.run) == _held(booked.run), "the account is the same either way"


@pytest.mark.parametrize(
    ("part", "said"),
    [
        ({"ASKS": D(3)}, "ASKS's part of an exercise of ACMEC100 on XOPT, 3, is not of its 2"),
        ({"NOBODY": D(2)}, "NOBODY's part .* is not of its 0"),
        ({"ASKS": D(-1), "KEEPS": D(3)}, "ASKS's part .* is not of its 2"),
        ({"ASKS": D(1)}, "come to 1: together they say whose every contract was"),
        ({}, "come to 0: together"),
    ],
)
def test_whose_it_was_is_held_to_what_each_has(part: dict[str, Decimal], said: str) -> None:
    state = _calls({"ASKS": _asks("ASKS", "2"), "KEEPS": _asks("KEEPS", "6")})
    with pytest.raises(RuntimeValidationError, match=said):
        LiveSession.exercise(state, Exercise(CALL, D(2)), CONFIRMED, part=part)


def test_what_no_holder_could_make_is_refused_for_that() -> None:
    """More than it has: nobody is to be asked for it."""

    (refused,) = _refused(_calls({"S": _asks("S", "2", "3")}))
    assert "asked to exercise 3 contracts" in refused.reason and "holds 2" in refused.reason


def test_a_conversion_is_its_holders_too() -> None:
    bond, stock = converts.BOND, converts.STOCK
    plan = {1: [converts._buy(bond, "10")], 3: [converts._convert(bond, "10")]}
    inputs = converts._inputs((bond, stock), [("102", "40")] * 5, plan)
    state = _session(inputs.config, inputs.strategies(), inputs.dataset.records)
    (asked,) = [e for e in state.run.pipeline.strategy.events if isinstance(e, ConversionRefused)]
    assert "instruct them" in asked.reason and "LiveSession.apply_exchange" in asked.reason
    before = _held(state.run)
    assert before[bond.asset_id] == 10 and stock.asset_id not in before

    turned = HoldingExchange(bond.asset_id, (ExchangeLeg(stock.asset_id, D(25), D(1)),))
    at = state.run.current_timestamp
    after = LiveSession.apply_exchange(state, turned, at, part={asked.strategy_id: asked.units})
    assert bond.asset_id not in _held(after.run) and _held(after.run)[stock.asset_id] == 250
    tested = inputs.uninterrupted().run
    assert _held(after.run) == _held(tested) and _shares(after.run, stock.asset_id) == {"A": D(250)}
