"""Orders that are alternatives, as allocation counts them and as they are named (ADR-0099)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation import (
    AllocationEngine,
    Alternative,
    CapitalBudget,
    FixedQuantitySizing,
    NettingEngine,
)
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.common.persistent_map import PersistentMap
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.decode import as_order_terms
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.strategy import Intent, IntentKind

D = Decimal
GTC = TimeInForce.GTC
TARGET = OrderTerms.limit(D(102), one_of="exit")
STOP = OrderTerms.stop(D(98), one_of="exit")
SET = ("A", "X", "exit")
BUDGET = CapitalBudget(
    global_capital=D(1_000_000), maximum_exposure=D(1_000_000), strategy_budgets={"A": D(1_000)}
)
LONG_ONLY = AllocationConstraints(allow_shorting=False)


def allocated(
    *intents: Intent,
    held: str = "10",
    working: str = "0",
    alternatives: Mapping[Any, Sequence[Alternative]] | None = None,
    constraints: AllocationConstraints = LONG_ONLY,
    ceilings: bool = False,
) -> tuple[Any, list[tuple[Decimal, OrderTerms]]]:
    """``intents`` allocated for an account and a strategy that hold ``held`` of X at 100.

    ``working`` is what else is working in it, sets counted once.
    """

    state = AllocationEngine.initialize(replace(BUDGET, enforce_strategy_budgets=ceilings))
    state = replace(state, strategy_positions=PersistentMap({"A": PersistentMap({"X": D(held)})}))
    state, requests = AllocationEngine.allocate(
        state,
        intents,
        {"X": D(100)},
        FixedQuantitySizing(),
        constraints,
        1.0,
        positions={"X": D(held) + D(working)},
        working={("A", "X"): D(working)},
        alternatives={key: tuple(each) for key, each in (alternatives or {}).items()},
    )
    signed = [(r.quantity if r.side.value == "buy" else -r.quantity, r.terms) for r in requests]
    return state, signed


def asks(units: int, terms: OrderTerms, sid: str = "A", **given: Any) -> Intent:
    return Intent(sid, "X", D(units), terms=terms, **given)


# --------------------------------------------------------------------------- #
# Counted once
# --------------------------------------------------------------------------- #


def test_both_exits_of_what_is_held_are_allocated_and_hold_no_capital() -> None:
    state, orders = allocated(asks(-10, TARGET), asks(-10, STOP))
    assert orders == [(D(-10), TARGET), (D(-10), STOP)]
    assert set(state.reservations.values()) == {D(0)}


def test_two_orders_that_name_nothing_are_two_orders() -> None:
    plain = [replace(each, one_of=None) for each in (TARGET, STOP)]
    _, orders = allocated(*(asks(-10, each) for each in plain))
    assert orders == [(D(-10), plain[0])]


def test_a_later_order_sells_what_the_set_leaves() -> None:
    """Ten are held and seven spoken for, once: three may go, and not four."""

    pair = (asks(-7, TARGET), asks(-5, STOP))
    for units, sold in ((-3, 3), (-4, 2)):
        _, orders = allocated(*pair, asks(units, MARKET))
        assert len(orders) == sold


def test_one_asked_for_later_is_judged_without_those_that_work() -> None:
    standing = {SET: (Alternative(TARGET, D(-10)),)}
    _, orders = allocated(asks(-10, STOP), working="-10", alternatives=standing)
    assert orders == [(D(-10), STOP)]
    # And one larger than what is held is a short, whatever else works.
    _, orders = allocated(asks(-11, STOP), working="-10", alternatives=standing)
    assert orders == []


def test_a_sale_that_is_an_alternative_to_a_purchase_sells_none_of_it() -> None:
    """From nothing, a breakout either way: a long-only book takes the way up."""

    up = OrderTerms.stop(D(105), one_of="breakout")
    down = OrderTerms.stop(D(95), one_of="breakout")
    _, orders = allocated(asks(10, up), asks(-10, down), held="0")
    assert orders == [(D(10), up)]
    state, orders = allocated(
        asks(10, up), asks(-10, down), held="0", constraints=AllocationConstraints()
    )
    # Each holds what it alone would take: one may end and leave the other.
    assert orders == [(D(10), up), (D(-10), down)]
    assert sorted(state.reservations.values()) == [1000, 1000]


def test_a_ceiling_charges_a_set_once() -> None:
    """A thousand is the most A may commit, and ten are held already."""

    _, orders = allocated(asks(-10, TARGET), asks(-10, STOP), ceilings=True)
    assert len(orders) == 2
    plain = [asks(-10, replace(each, one_of=None)) for each in (TARGET, STOP)]
    _, orders = allocated(*plain, ceilings=True, constraints=AllocationConstraints())
    assert len(orders) == 2  # the second sells ten short, a thousand's worth, and just may
    shorts = [asks(-11, replace(each, one_of=None)) for each in (TARGET, STOP)]
    state, orders = allocated(*shorts, ceilings=True, constraints=AllocationConstraints())
    assert len(orders) == 1 and "ceiling" in state.events[-3].reason
    named = [asks(-11, each) for each in (TARGET, STOP)]
    _, orders = allocated(*named, ceilings=True, constraints=AllocationConstraints())
    assert len(orders) == 2


# --------------------------------------------------------------------------- #
# Targets
# --------------------------------------------------------------------------- #


def test_a_target_quantity_is_measured_without_the_other_alternatives() -> None:
    standing = {SET: (Alternative(TARGET, D(-10)),)}
    out = {"kind": IntentKind.TARGET_QUANTITY, "working": "-10", "alternatives": standing}
    kind = out.pop("kind")
    # The target works already, and is asked for again at every slice: nothing more of it.
    _, orders = allocated(asks(0, TARGET, kind=kind), **out)  # type: ignore[arg-type]
    assert orders == []
    # The stop does not: it would trade in the target's place.
    _, orders = allocated(asks(0, STOP, kind=kind), **out)  # type: ignore[arg-type]
    assert orders == [(D(-10), STOP)]


def test_the_same_alternative_is_known_by_what_it_trades_at() -> None:
    """A day's order has the instant its session closes once it is placed, and is the same."""

    day = OrderTerms.limit(D(102), TimeInForce.DAY, one_of="exit")
    placed = Alternative(replace(day, expire_at=86_400.0), D(-10))
    assert placed.is_at(day)
    for other in (
        replace(day, limit_price=D(103)),
        replace(day, time_in_force=GTC),
        OrderTerms.stop_limit(D(101), D(102), TimeInForce.DAY),
        OrderTerms.stop(D(102), TimeInForce.DAY),
    ):
        assert not placed.is_at(other)
    assert Alternative(STOP, D(-10)).is_at(STOP)
    assert not Alternative(STOP, D(-10)).is_at(replace(STOP, stop_price=D(97)))


# --------------------------------------------------------------------------- #
# Netted within one strategy
# --------------------------------------------------------------------------- #


def test_two_strategies_sets_of_one_name_and_price_are_two_orders() -> None:
    from alphalab.allocation.netting import _netted

    plain = replace(TARGET, one_of=None)
    batch = [
        ("A", "X", TARGET, D(-10)), ("B", "X", TARGET, D(-5)), ("A", "X", TARGET, D(-1)),
        ("A", "X", plain, D(-2)), ("B", "X", plain, D(-3)),
    ]  # fmt: skip
    found = [
        (asset, terms, qty, [(c.strategy_id, c.quantity) for c in asked])
        for asset, terms, qty, asked in _netted(batch)
    ]
    assert found == [
        ("X", TARGET, D(-11), [("A", D(-11))]),
        ("X", TARGET, D(-5), [("B", D(-5))]),
        ("X", plain, D(-5), [("A", D(-2)), ("B", D(-3))]),
    ]
    # What was asked for with no name nets as it always has.
    assert NettingEngine.net_by_terms(batch[3:]) == {("X", plain): D(-5)}


# --------------------------------------------------------------------------- #
# The name
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "terms",
    [
        OrderTerms.market(one_of="exit"),
        OrderTerms.limit(D(1), one_of="exit"),
        OrderTerms.stop(D(1), one_of="exit"),
        OrderTerms.stop_limit(D(1), D(2), one_of="exit"),
        OrderTerms.at_open(one_of="exit"),
        OrderTerms.at_close(D(1), one_of="exit"),
    ],
    ids=lambda terms: terms.rendering(),
)
def test_every_kind_of_order_can_be_an_alternative_and_reads_back(terms: OrderTerms) -> None:
    written = deserialize(serialize(terms))
    assert written["one_of"] == "exit" and as_order_terms(written, "terms") == terms
    assert terms.rendering().endswith("one_of=exit")
    alone = replace(terms, one_of=None)
    assert "one_of" not in deserialize(serialize(alone)) and alone != terms
    assert as_order_terms(deserialize(serialize(alone)), "terms") == alone


@pytest.mark.parametrize("name", ["", "  ", 5])
def test_a_set_has_a_name(name: Any) -> None:
    with pytest.raises(AlphaLabValidationError, match="share a name"):
        OrderTerms.limit(D(1), one_of=name)
    written = {**deserialize(serialize(TARGET)), "one_of": name}
    with pytest.raises(StateDecodeError):
        as_order_terms(written, "terms")
