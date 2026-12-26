"""What allocation declines, addressed to whoever asked for it (v4.4, ADR-0098)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation import (
    AllocationEngine,
    CapitalBudget,
    DeclinedIntent,
    FixedDollarSizing,
    FixedQuantitySizing,
)
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.allocation.events import AllocationRejected, BudgetExceeded
from alphalab.common.ids import id_scope
from alphalab.conventions import LotSpecification
from alphalab.strategy import Intent, IntentKind

D = Decimal
BUDGET = CapitalBudget(
    global_capital=D(1_000_000),
    maximum_exposure=D(1_000_000),
    strategy_budgets={"A": D(1_000_000), "B": D(1_000_000)},
)
LONG_ONLY = AllocationConstraints(allow_shorting=False)


def allocated(
    intents: Sequence[Intent], *, told: bool = True, budget: CapitalBudget = BUDGET, **given: Any
) -> tuple[Any, Any, list[DeclinedIntent]]:
    """A batch allocated from one seed, and what was declined of it."""

    declined: list[DeclinedIntent] = []
    given = {"sizing_model": FixedQuantitySizing(), "constraints": AllocationConstraints(), **given}
    with id_scope(7):
        state, requests = AllocationEngine.allocate(
            AllocationEngine.initialize(budget),
            tuple(intents),
            {"X": D(100), "Y": D(50)},
            timestamp=1.0,
            positions={},
            declined=declined if told else None,
            **given,
        )
    return state, requests, declined


BATCHES: dict[str, tuple[Sequence[Intent], dict[str, Any], list[tuple[str, tuple[str, ...]]]]] = {
    "invalid": ([Intent("A", "X", D(1), strength=D(2))], {}, [("X", ("A",))]),
    "unpriced": (
        [Intent("A", "Z", D(1))], {"sizing_model": FixedDollarSizing()}, [("Z", ("A",))],
    ),
    "short, of two strategies": (
        [Intent("B", "X", D(-1)), Intent("A", "X", D(-2))], {"constraints": LONG_ONLY},
        [("X", ("A", "B"))],
    ),
    "off its lots": (
        [Intent("A", "X", D(15))], {"lots": {"X": LotSpecification(D(10), D(10))}},
        [("X", ("A",))],
    ),
    "over a ceiling": (
        [Intent("A", "X", D(30)), Intent("B", "X", D(5))],
        {
            "budget": replace(
                BUDGET, strategy_budgets={"A": D(2_000), "B": D(2_000)},
                enforce_strategy_budgets=True,
            )
        },
        [("X", ("A",))],
    ),
}  # fmt: skip


@pytest.mark.parametrize("batch", BATCHES)
def test_a_refusal_is_addressed_and_named_by_the_event_that_records_it(batch: str) -> None:
    intents, given, expected = BATCHES[batch]
    state, _, declined = allocated(intents, **given)
    recorded = [event for event in state.events if isinstance(event, AllocationRejected)]
    assert [(each.asset_id, each.strategy_ids) for each in declined] == expected
    assert [(each.refusal_id, each.reason) for each in declined] == [
        (event.event_id, event.reason) for event in recorded
    ]


def test_a_batch_dropped_whole_is_addressed_order_by_order() -> None:
    small = replace(BUDGET, maximum_exposure=D(1_000))
    state, requests, declined = allocated(
        [Intent("A", "X", D(30)), Intent("B", "X", D(5)), Intent("B", "Y", D(1))], budget=small
    )
    (event,) = [each for each in state.events if isinstance(each, BudgetExceeded)]
    assert requests == ()
    assert [(each.asset_id, each.strategy_ids) for each in declined] == [
        ("X", ("A", "B")),
        ("Y", ("B",)),
    ]
    # One event records them all, so each goes by the name its order would have had.
    assert {each.reason for each in declined} == {event.reason}
    assert len({each.refusal_id for each in declined} | {event.event_id}) == 3


@pytest.mark.parametrize(
    "intents",
    [
        [Intent("A", "X", D(5)), Intent("A", "X", D(5))],
        [Intent("A", "X", D(0))],
        [Intent("A", "X", D(0), kind=IntentKind.TARGET_QUANTITY)],
        [Intent("A", "X", D(5)), Intent("B", "X", D(-5))],
        [Intent("A", "X", D(5))],
        [],
    ],
    ids=["stated twice", "of nothing", "held already", "netted away", "made", "none"],
)
def test_what_is_not_refused_is_not_declined(intents: list[Intent]) -> None:
    assert allocated(intents)[2] == []


@pytest.mark.parametrize("batch", BATCHES)
def test_asking_to_be_told_changes_nothing(batch: str) -> None:
    intents, given, _ = BATCHES[batch]
    asked, quiet = allocated(intents, **given), allocated(intents, told=False, **given)
    assert asked[:2] == quiet[:2] and quiet[2] == []
