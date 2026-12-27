"""A step served by a stream that is behind its run is refused (ADR-0094).

A run's identifiers come from the stream its caller has open. One opened again
from the seed, where the run should have been taken up, starts at the first
identifier -- and until v4.4 gave a run already past it the same names a second
time, one identifier for two facts, with nothing said. It is the defect ADR-0022
removed from a restored run, made by hand.
"""

from collections.abc import Iterable
from decimal import Decimal

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.ids import (
    IdStreamPosition,
    current_id_position,
    id_position_after,
    id_scope,
    id_source_for,
    new_id,
    use_id_source,
)
from alphalab.market.record import MarketRecord
from alphalab.persistence import serialize
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import capture
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    dataset_of_quotes,
    running_strategy_state,
)

SEED = 7
ASSET = "00000000-0000-4000-8000-000000000033"
PLAN = {2.0: Decimal(10), 3.0: Decimal(-4), 5.0: Decimal(3)}
RECORDS = tuple(dataset_of_quotes(ASSET, [Decimal(100 + step) for step in range(8)]).records)


def _config(seed: int | None = SEED) -> RunConfig:
    return backtest_config("S", seed=seed)


def _strategies() -> RuntimeState:
    """The strategy, started in a scope of its own: its lifecycle is no part of the run's stream."""

    with id_scope(12345):
        return running_strategy_state("S", ScriptedStrategy("S", ASSET, dict(PLAN)))


def _advanced(state: RunState, records: Iterable[MarketRecord]) -> RunState:
    for record in records:
        state, _ = RunEngine.advance(state, record, context_factory)
    return state


def _run(records: Iterable[MarketRecord]) -> RunState:
    """A run begun and advanced over ``records`` in one scope of its seed."""

    strategies = _strategies()
    with id_scope(SEED):
        return _advanced(RunEngine.initialize(_config(), strategies), records)


def test_a_scope_opened_again_from_the_seed_does_not_serve_the_run() -> None:
    state = _run(())
    drawn = state.pipeline.id_position.draws
    assert drawn > 0

    said = f"has minted {drawn} identifiers from the stream seeded 7, and the one open here had"
    with id_scope(SEED), pytest.raises(AlphaLabValidationError, match=said):
        _advanced(state, RECORDS[:1])


def test_a_scope_for_each_record_is_refused_at_the_second() -> None:
    """A stream shorter than its run at the start of a step is, however long it is by the end."""

    state = _run(RECORDS[:1])
    with id_scope(SEED):
        for _ in range(state.pipeline.id_position.draws + 50):
            new_id()
        with pytest.raises(AlphaLabValidationError, match=r"RunEngine\.resume"):
            _advanced(state, RECORDS[1:2])
    with RunEngine.resume(state):
        assert _advanced(state, RECORDS[1:2]).processed == 2


def test_every_way_a_run_is_taken_up_serves_it() -> None:
    whole, half = _run(RECORDS), _run(RECORDS[:4])

    with RunEngine.resume(half):
        assert serialize(capture(_advanced(half, RECORDS[4:]))) == serialize(capture(whole))
    with RunEngine.resume(half, branch="another way"):
        branched = _advanced(half, RECORDS[4:])
    assert branched.pipeline.id_position.branches[0].draws == half.pipeline.id_position.draws
    # Outside any scope: named by uuid4, and never twice.
    assert _advanced(half, RECORDS[4:]).pipeline.id_position == IdStreamPosition()


def test_a_run_that_has_left_for_a_branch_is_not_served_by_what_it_left() -> None:
    state = _run(RECORDS[:3])
    left = state.pipeline.id_position
    with RunEngine.resume(state, branch="restart"):
        state = _advanced(state, RECORDS[3:4])
    assert state.pipeline.id_position.draws < left.draws

    with (
        use_id_source(id_source_for(IdStreamPosition(SEED, left.draws - 1))),
        pytest.raises(AlphaLabValidationError, match=f"has minted {left.draws} identifiers"),
    ):
        _advanced(state, RECORDS[4:5])
    # Taken up exactly where it was left, the stream names nothing twice.
    with use_id_source(id_source_for(left)):
        assert _advanced(state, RECORDS[4:5]).pipeline.id_position.branches == ()


def test_two_runs_stepped_in_turn_in_one_scope_are_both_served() -> None:
    with id_scope(SEED):
        first = RunEngine.initialize(_config(), _strategies())
        second = RunEngine.initialize(_config(), _strategies())
        for record in RECORDS:
            first, second = _advanced(first, (record,)), _advanced(second, (record,))
    names = [
        str(entry.transaction_id)
        for state in (first, second)
        for entry in state.pipeline.portfolio.ledger.transactions
    ]
    assert len(set(names)) == len(names) > 4


def test_another_seeds_stream_and_an_unseeded_section_are_the_callers_to_choose() -> None:
    with id_scope(99):
        assert _advanced(_run(()), RECORDS[:2]).pipeline.id_position.seed == 99
    strategies = _strategies()
    with id_scope(SEED):
        state = _advanced(RunEngine.initialize(_config(), strategies), RECORDS[:1])
        with use_id_source(None):
            inside = _advanced(state, RECORDS[1:2])
        assert inside.pipeline.id_position == IdStreamPosition()
        assert _advanced(inside, RECORDS[2:3]).pipeline.id_position.seed == SEED


def test_a_position_read_from_the_stream_counts_as_told() -> None:
    with id_scope(SEED):
        for _ in range(5):
            new_id()
        read = current_id_position()
        new_id()
        assert id_position_after(IdStreamPosition(SEED, 5)) == IdStreamPosition(SEED, 6)
        assert read == IdStreamPosition(SEED, 5)
        new_id()
        with pytest.raises(AlphaLabValidationError, match="had given 6 when the step began"):
            id_position_after(IdStreamPosition(SEED, 7))


def test_a_stream_taken_up_part_way_serves_a_run_no_further_than_it() -> None:
    with use_id_source(id_source_for(IdStreamPosition(SEED, 40))):
        assert id_position_after(IdStreamPosition(SEED, 40)) == IdStreamPosition(SEED, 40)
        with pytest.raises(AlphaLabValidationError, match="had given 40"):
            id_position_after(IdStreamPosition(SEED, 41))


def test_no_stream_answers_for_none() -> None:
    assert id_position_after(IdStreamPosition(SEED, 40)) == IdStreamPosition()
    with use_id_source(lambda: "a"):
        assert id_position_after(IdStreamPosition(SEED, 40)) == IdStreamPosition()
