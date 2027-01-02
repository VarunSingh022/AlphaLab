"""A batch netted in one pass, events recorded together, a fill booked with one read (v4.4, D-16).

FUT-054's bounded changes to what the engines do for one order. Allocation nets a
batch once and appends its events together; an execution, a risk check and a risk
refresh each append the two events they always write as one view; booking a fill
keeps the marks still owed and each currency's totals without rebuilding either.
None of that may be seen: the same events in the order they were minted, the same
quantities to the digit, the same marks owed and the same totals.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Iterator
from decimal import Decimal, localcontext
from typing import Any

import pytest

from alphalab.allocation import AllocationConstraints, CapitalBudget, FixedQuantitySizing
from alphalab.allocation.engine import AllocationEngine
from alphalab.allocation.events import AllocationCompleted, AllocationRejected, AllocationStarted
from alphalab.allocation.netting import NettingEngine, _netted
from alphalab.backtesting import BacktestEngine
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.common.order_terms import OrderTerms
from alphalab.core.contribution import StrategyContribution
from alphalab.portfolio.account import Account
from alphalab.portfolio.book import PositionBook
from alphalab.portfolio.engine import PortfolioEngine, PortfolioState, _pending, _without
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.portfolio.position import Position
from alphalab.runtime import RunState
from alphalab.runtime._pipeline import routing
from alphalab.strategy.events import Intent, IntentKind
from tests.integration.harness import context_factory, permissive_risk_limits, scripted_run

STRATEGY = "00000000-0000-4000-8000-000000000054"
ASSET = "00000000-0000-4000-8000-000000000055"
SEED = 54054
BUDGET = CapitalBudget(Decimal("1000000"), Decimal("1000000"))
CONSTRAINTS = AllocationConstraints(allow_shorting=True, enforce_integer_quantities=False)


# --- netting ---------------------------------------------------------------------------


def _sized(seed: int) -> list[tuple[str, str, OrderTerms, Decimal]]:
    draw = random.Random(seed)
    terms = (OrderTerms(), OrderTerms.limit(Decimal("99.5")), OrderTerms.limit(Decimal("101")))
    return [
        (
            f"S{draw.randrange(4)}",
            f"A{draw.randrange(3)}",
            draw.choice(terms),
            Decimal(draw.randrange(-500, 500)).scaleb(-draw.randrange(4)),
        )
        for _ in range(draw.choice((1, 1, 2, 3, 9)))
    ]


@pytest.mark.parametrize("seed", range(60))
def test_a_batch_nets_to_what_the_two_readings_of_it_say(seed: int) -> None:
    sized = _sized(seed)
    net = NettingEngine.net_by_terms(sized)
    asked = NettingEngine.contributions_by_terms(sized)
    netted = list(_netted(sized))

    orders: dict[tuple[str, OrderTerms], list[tuple[Decimal, tuple[StrategyContribution, ...]]]]
    orders = {}
    for asset_id, terms, quantity, contributions in netted:
        orders.setdefault((asset_id, terms), []).append((quantity, contributions))
    assert list(orders) == list(net) == list(asked)
    for key, placed in orders.items():
        bought = tuple(each for each in asked[key] if each.quantity > 0)
        sold = tuple(each for each in asked[key] if each.quantity < 0)
        if bought and sold and key[1].limit_price is not None:
            # A limit is met for one side before the other, so each has its own (v4.5, ADR-0133).
            assert [contributions for _, contributions in placed] == [bought, sold]
            assert [quantity for quantity, _ in placed] == [
                sum(each.quantity for each in side) for side in (bought, sold)
            ]
            assert sum(quantity for quantity, _ in placed) == net[key]
            continue
        ((quantity, contributions),) = placed
        # Digit for digit: a quantity's exponent is in every identity it reaches.
        assert str(quantity) == str(net[key])
        assert repr(contributions) == repr(asked[key])


def test_a_batch_of_nothing_nets_to_nothing() -> None:
    assert list(_netted([])) == []


# --- a batch's events ------------------------------------------------------------------


def _batch() -> tuple[Intent, ...]:
    """One intent of each kind allocation refuses, a repeated one, and two it orders."""

    def intent(kind: IntentKind = IntentKind.DELTA, target: str = "10", **more: Any) -> Intent:
        return Intent(STRATEGY, ASSET, Decimal(target), timestamp=1.0, kind=kind, **more)

    return (
        intent(target="3"),
        intent(strength=Decimal("2")),
        intent(IntentKind.CANCEL),
        intent(IntentKind.EXERCISE),
        intent(target="3"),
        intent(target="4", metadata={"why": "signal"}),
    )


def test_a_batchs_events_are_in_the_order_its_intents_were_and_minted_in_it() -> None:
    drawn = DeterministicIdSource(SEED)
    stream = [drawn() for _ in range(40)]
    state = AllocationEngine.initialize(BUDGET)
    with use_id_source(DeterministicIdSource(SEED)):
        after, requests = AllocationEngine.allocate(
            state, _batch(), {ASSET: Decimal("100")}, FixedQuantitySizing(), CONSTRAINTS, 1.0
        )

    assert [request.quantity for request in requests] == [Decimal("7")]
    assert [type(event).__name__ for event in after.events] == [
        "AllocationStarted",
        "AllocationRejected",
        "AllocationRejected",
        "AllocationRejected",
        "AllocationRejected",
        "NettingCompleted",
        "AllocationCompleted",
    ]
    started, *_, completed = after.events
    assert isinstance(started, AllocationStarted) and started.num_intents == 6
    assert isinstance(completed, AllocationCompleted)
    reasons = [event.reason for event in after.events if isinstance(event, AllocationRejected)]
    for reason, named in zip(reasons, ("strength", "cancel", "exercise", "twice"), strict=True):
        assert named in reason.lower()
    minted = [stream.index(event.event_id) for event in after.events]
    assert minted == sorted(minted) and minted[0] == 0
    assert tuple(state.events) == (), "the state the batch was given stands"


def test_a_batch_of_which_nothing_is_an_order_still_records_every_refusal() -> None:
    state = AllocationEngine.initialize(BUDGET)
    after, requests = AllocationEngine.allocate(
        state, _batch()[1:4], {ASSET: Decimal("100")}, FixedQuantitySizing(), CONSTRAINTS, 1.0
    )

    assert requests == ()
    assert [type(event).__name__ for event in after.events] == [
        "AllocationStarted",
        "AllocationRejected",
        "AllocationRejected",
        "AllocationRejected",
    ]


@pytest.mark.parametrize("precision", [28, 3])
def test_an_empty_batch_records_that_it_started_and_nothing_else(precision: int) -> None:
    """Asked for without the accounting context's switch, whatever context the caller is in."""

    state = AllocationEngine.initialize(BUDGET)
    arguments = (state, (), {ASSET: Decimal("100")}, FixedQuantitySizing(), CONSTRAINTS, 1.0)
    with localcontext() as caller:
        caller.prec = precision
        with use_id_source(source := DeterministicIdSource(SEED)):
            after, requests = routing._allocate_nothing(*arguments)
        with use_id_source(DeterministicIdSource(SEED)):
            pinned, _ = AllocationEngine.allocate(*arguments)

    assert requests == () and source.draws == 1
    assert after == pinned
    (started,) = after.events
    assert isinstance(started, AllocationStarted) and started.num_intents == 0
    assert after.history is state.history and after.reservations is state.reservations


# --- every engine's log ----------------------------------------------------------------


def _run() -> RunState:
    """Orders filled, one past the risk limit, and records between with nothing to do."""

    plan = {
        2.0: Decimal("10"),
        4.0: Decimal("-4"),
        5.0: Decimal("51"),  # over the order limit: refused by risk
        7.0: Decimal("-6"),
        8.0: Decimal("-5"),
    }
    mids = [Decimal("100") + Decimal(i % 5) for i in range(10)]
    config, dataset, state = scripted_run(
        plan, mids, STRATEGY, ASSET, seed=SEED, risk_limits=permissive_risk_limits(Decimal("50"))
    )
    return BacktestEngine.run(config, dataset, state, context_factory).run


def _identified(events: Iterable[Any]) -> Iterator[str]:
    return (str(event.event_id) for event in events)


def test_every_log_is_in_the_order_its_events_were_minted() -> None:
    """Two events appended as one are appended in the order each was made."""

    pipeline = _run().pipeline
    source = DeterministicIdSource(SEED)
    place = {source(): index for index in range(4000)}
    logs: dict[str, Iterable[Any]] = {
        "market": pipeline.market.events,
        "allocation": pipeline.allocation.events,
        "risk": pipeline.risk.events,
        "oms": pipeline.oms.events,
        "execution": pipeline.execution.events,
    }
    for name, events in logs.items():
        minted = [place[event_id] for event_id in _identified(events)]
        assert len(minted) > 3, name
        assert minted == sorted(minted), f"the {name} log is out of the order it was minted in"


def test_a_risk_check_and_an_execution_are_recorded_as_they_began() -> None:
    pipeline = _run().pipeline
    checks = [
        type(event).__name__
        for event in pipeline.risk.events
        if type(event).__name__.startswith("Risk")
    ]
    executions = [type(event).__name__ for event in pipeline.execution.events]

    assert (
        checks
        == ["RiskCheckStarted", "RiskApproved"] * 2
        + [
            "RiskCheckStarted",
            "RiskRejected",
        ]
        + ["RiskCheckStarted", "RiskApproved"] * 2
    )
    assert executions == ["ExecutionSubmitted", "ExecutionCompleted"] * 4


# --- the marks a fill owes -------------------------------------------------------------


def _booked(state: PortfolioState, asset_id: str, quantity: str, at: float) -> PortfolioState:
    return PortfolioEngine.apply_fill(
        state, asset_id, Decimal(quantity), Decimal("10"), Decimal("0.01"), at, "USD"
    )


def _account() -> PortfolioState:
    return PortfolioEngine.apply_deposit(
        PortfolioState(account=Account("acct", "USD", "fill booking", 1.0)),
        Decimal("1000000"),
        "USD",
        1.0,
    )


@pytest.mark.parametrize("seed", range(12))
def test_the_marks_owed_are_the_held_assets_a_fill_touched_since(seed: int) -> None:
    """Opened, added to, cut, closed and turned round, with a mark now and then."""

    draw = random.Random(seed)
    state, held, owed = _account(), dict.fromkeys("ABCD", 0), set[str]()
    for step in range(60):
        if draw.random() < 0.2:
            changed = draw.choice((None, "A", "C"))
            prices = {asset: Decimal("10") + draw.randrange(3) for asset in "ABCD"}
            state = PortfolioEngine.mark_changed(state, prices, 2.0 + step, changed)
            owed.clear()
        else:
            asset = draw.choice("ABCD")
            quantity = -held[asset] if draw.random() < 0.4 else draw.randrange(-5, 6)
            if not quantity:
                continue
            state = _booked(state, asset, str(quantity), 2.0 + step)
            held[asset] += quantity
            owed = owed | {asset} if held[asset] else owed - {asset}
        assert state.pending_marks == tuple(sorted(owed))
        assert set(state.positions) == {asset for asset, units in held.items() if units}


def test_marks_are_added_sorted_and_once_and_left_out_in_place() -> None:
    assert _pending(("B", "D"), add=("C", "B", "A")) == ("A", "B", "C", "D")
    assert _pending(("D", "B", "B")) == ("B", "D")
    assert _without(("A", "B", "C"), ("B", "X")) == ("A", "C")
    assert _without(("A",), {"A": 1}) == ()


# --- the book's totals -----------------------------------------------------------------


def _position(asset_id: str, quantity: str, currency: str) -> Position:
    return Position(
        asset_id, Decimal(quantity), Decimal("10"), Decimal("11"), ZERO_MONEY, currency, 1.0
    )


def test_a_currency_leaves_the_book_with_its_last_position() -> None:
    held = PositionBook(
        {
            "A": _position("A", "1", "USD"),
            "B": _position("B", "-2", "EUR"),
            "C": _position("C", "3", "EUR"),
        }
    )
    assert held.currencies == ("EUR", "USD")

    one_left = held.delete("B")
    assert one_left.currencies == ("EUR", "USD") and one_left.totals("EUR").positions == 1
    assert one_left.delete("C").currencies == ("USD",)
    assert one_left.delete("C").totals("EUR") == PositionBook().totals("EUR")
    assert held.currencies == ("EUR", "USD"), "the book it was deleted from stands"


def test_a_position_that_changes_currency_takes_its_total_with_it() -> None:
    held = PositionBook({"A": _position("A", "1", "USD"), "B": _position("B", "2", "EUR")})
    moved = held.set("B", _position("B", "2", "USD"))
    shared = held.set("A", _position("A", "1", "EUR"))

    assert moved.currencies == ("USD",) and moved.totals("USD").positions == 2
    assert moved.totals("EUR") == PositionBook().totals("EUR")
    assert shared.currencies == ("EUR",) and shared.totals("EUR").positions == 2


def test_a_position_turned_round_keeps_its_currencys_total() -> None:
    """Out of the long side and into the short in one write: never the last position."""

    held = PositionBook({"A": _position("A", "1", "USD")})
    turned = held.set("A", _position("A", "-1", "USD"))

    totals = turned.totals("USD")
    assert (totals.positions, totals.longs, totals.shorts) == (1, 0, 1)
