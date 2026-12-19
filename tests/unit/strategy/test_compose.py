"""Strategies composed from parts: ensembles, staged strategies, reference stages (v4.3, WS-10)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.strategy.compose import (
    Member,
    Staged,
    TargetWeightIntents,
    TopScores,
    start_ensemble,
)
from alphalab.strategy.events import IntentKind, SliceClosed
from alphalab.strategy.exceptions import StrategyValidationError
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import StrategyStatus

D = Decimal


class _Idle(BaseStrategy):
    pass


def _member(strategy_id: str) -> Member:
    return Member(strategy_id, _Idle(), {}, frozenset({"bars"}))


def test_an_ensemble_is_its_members_started_one_by_one() -> None:
    members = [_member("A"), _member("B"), _member("C")]
    ensemble = start_ensemble(create_runtime(), members, at=1.0)
    by_hand = create_runtime()
    for member in members:
        by_hand = start_strategy(
            by_hand, member.strategy_id, member.instance, config={}, subscriptions={"bars"}, at=1.0
        )
    assert list(ensemble.strategies) == ["A", "B", "C"]
    assert all(entry.status is StrategyStatus.RUNNING for entry in ensemble.strategies.values())
    assert {k: (v.status, v.subscriptions) for k, v in ensemble.strategies.items()} == {
        k: (v.status, v.subscriptions) for k, v in by_hand.strategies.items()
    }


@pytest.mark.parametrize(
    ("members", "said"),
    [
        ([], "at least one"),
        ([_member("A"), _member("A")], "unique"),
        (["A"], "a Member"),
    ],
)
def test_an_ensemble_that_cannot_be_started_is_refused(members: Any, said: str) -> None:
    with pytest.raises(StrategyValidationError, match=said):
        start_ensemble(create_runtime(), members, at=1.0)


def test_a_member_states_its_topics_as_a_frozenset() -> None:
    with pytest.raises(StrategyValidationError, match="frozenset"):
        Member("A", _Idle(), {}, {"bars"})  # type: ignore[arg-type]


class _Counting:
    """Scores each asset by how many of its records it has read, after three."""

    def __init__(self) -> None:
        self.seen: dict[str, int] = {}

    def read(self, record: Any) -> None:
        self.seen[record.asset_id] = self.seen.get(record.asset_id, 0) + 1

    def scores(self, timestamp: float) -> Mapping[str, float] | None:
        if not self.seen or min(self.seen.values()) < 3:
            return None
        return {asset: float(count) for asset, count in self.seen.items()}

    def capture(self) -> Any:
        return dict(self.seen)

    def restore(self, state: Any) -> None:
        self.seen = dict(state)


def _bar(asset: str) -> SimpleNamespace:
    return SimpleNamespace(bar=SimpleNamespace(asset_id=asset))


def _slice(at: float) -> SliceClosed:
    return SliceClosed(event_id=f"s{at}", timestamp=at, assets=("A", "B"))


def _staged(signal: _Counting, trade_from: float = 2.0) -> Staged:
    return Staged(
        "IDEA",
        signal=signal,
        construction=TopScores(1, D("0.5")),
        expression=TargetWeightIntents(MARKET),
        trade_from=trade_from,
    )


def test_a_staged_strategy_reads_every_record_and_decides_from_its_first_slice_once_scored() -> (
    None
):
    signal = _Counting()
    strategy = _staged(signal)
    context: Any = None
    for _ in range(2):
        for asset in ("A", "B"):
            strategy.on_bar(context, _bar(asset))
    assert list(strategy.on_slice(context, _slice(2.0))) == [], "not yet scored"
    strategy.on_bar(context, _bar("A"))
    strategy.on_bar(context, _bar("B"))
    strategy.on_bar(context, _bar("A"))
    assert list(strategy.on_slice(context, _slice(1.0))) == [], "before trade_from it only reads"
    intents = list(strategy.on_slice(context, _slice(3.0)))
    assert [(i.instrument, i.target, i.kind, i.terms, i.strategy_id) for i in intents] == [
        ("A", D("0.5"), IntentKind.TARGET_WEIGHT, MARKET, "IDEA"),
        ("B", D("0"), IntentKind.TARGET_WEIGHT, MARKET, "IDEA"),
    ]


def test_a_restored_staged_strategy_decides_as_the_captured_one_would_have() -> None:
    first = _staged(_Counting())
    context: Any = None
    for asset in ("A", "B", "A", "B", "B", "A", "B"):
        first.on_bar(context, _bar(asset))
    again = _staged(_Counting())
    again.restore_state(first.capture_state(), first.strategy_state_version())
    assert list(again.on_slice(context, _slice(3.0))) == list(first.on_slice(context, _slice(3.0)))
    with pytest.raises(StrategyValidationError, match="version 1"):
        again.restore_state(first.capture_state(), 2)


def test_a_staged_strategys_stages_are_checked_against_their_protocols() -> None:
    with pytest.raises(StrategyValidationError, match="signal implements Signal"):
        Staged("X", signal=object(), construction=TopScores(1, D(1)),  # type: ignore[arg-type]
               expression=TargetWeightIntents(MARKET), trade_from=0.0)  # fmt: skip
    with pytest.raises(StrategyValidationError, match="construction implements Construction"):
        Staged("X", signal=_Counting(), construction=object(),  # type: ignore[arg-type]
               expression=TargetWeightIntents(MARKET), trade_from=0.0)  # fmt: skip


def test_top_scores_weighs_the_best_equally_ties_to_the_first_name_and_never_concentrates() -> None:
    weights = TopScores(2, D("0.6")).weights({"C": 1.0, "A": 2.0, "B": 2.0, "D": -1.0})
    assert weights == {"A": D("0.3"), "B": D("0.3"), "C": D("0"), "D": D("0")}
    assert TopScores(3, D("0.9")).weights({"A": 1.0}) == {"A": D("0.3")}, "never more than declared"
    assert TopScores(1, D("1")).weights({}) == {}


def test_top_scores_breaks_a_tie_across_the_count_by_the_first_name() -> None:
    """A tie straddling the count decides what is held: the first name, on every host (CP02)."""

    weights = TopScores(1, D("1")).weights({"B": 2.0, "A": 2.0, "C": 1.0})
    assert weights == {"A": D("1"), "B": D("0"), "C": D("0")}
    weights = TopScores(2, D("1")).weights({"C": 2.0, "A": 3.0, "B": 2.0})
    assert weights == {"A": D("0.5"), "B": D("0.5"), "C": D("0")}


@pytest.mark.parametrize(
    ("build", "said"),
    [
        (lambda: TopScores(0, D(1)), "at least 1"),
        (lambda: TopScores(True, D(1)), "at least 1"),
        (lambda: TopScores(1, D(0)), "positive Decimal"),
        (lambda: TopScores(1, 0.5), "positive Decimal"),  # type: ignore[arg-type]
        (lambda: TopScores(1, D(1)).weights({"A": float("nan")}), "finite"),
        (lambda: TopScores(1, D(1)).weights({"A": True}), "a number"),
        (lambda: TargetWeightIntents("MARKET"), "OrderTerms"),  # type: ignore[arg-type]
    ],
)
def test_reference_stages_refuse_what_they_cannot_take(build: Any, said: str) -> None:
    with pytest.raises(StrategyValidationError, match=said):
        build()


def test_target_weights_carry_the_declared_terms_in_the_assets_order() -> None:
    terms = OrderTerms()
    intents = TargetWeightIntents(terms).intents("S", {"B": D("0.2"), "A": D("0.1")}, 5.0)
    assert [(i.instrument, i.target, i.terms, i.timestamp) for i in intents] == [
        ("A", D("0.1"), terms, 5.0),
        ("B", D("0.2"), terms, 5.0),
    ]
