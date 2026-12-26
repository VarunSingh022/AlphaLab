"""A manifest vouches for a run only when its seed names what the run recorded (V44-F50).

:func:`~alphalab.lifecycle.reproducibility.manifest_for_run` refuses an unseeded
run because no rerun gives its record again. Until v4.4 it asked the
configuration alone, so a run that *declares* a seed and never opened its stream
-- one stepped by hand with no scope, or one opened after the run was funded --
was vouched for with no gap, and an identical rerun had another result.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import replace
from decimal import Decimal

import pytest

from alphalab.api import to_market_dataset
from alphalab.backtesting import BacktestResult
from alphalab.broker import BrokerEngine, PaperBroker
from alphalab.broker.events import BrokerEvent
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.order import BrokerOrder
from alphalab.broker.state import BrokerState
from alphalab.common.evolve import evolve
from alphalab.common.ids import id_scope, use_id_source
from alphalab.core.enums import OrderType
from alphalab.data.dataset import Dataset
from alphalab.execution.costs import FREE
from alphalab.lifecycle import (
    LifecycleInputError,
    ReproducibilityManifest,
    assess_reproducibility,
    digest_run,
    manifest_for_run,
    manifest_gaps,
    migrate_manifest,
    reproducibility,
)
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.live import LiveSession
from alphalab.runtime.run import ExecutionMode, RunEngine, RunState
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import context_factory, running_strategy_state
from tests.unit.lifecycle.evidence_harness import (
    ASSET_ID,
    BUILD,
    ENGINE,
    NORMALIZATION,
    PLAN,
    SEED,
    STRATEGY_ID,
    BarStrategy,
    fingerprint,
    ingest,
    run_backtest,
    run_config,
)

type Scope = Callable[[], AbstractContextManager[None]]


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    return ingest()


def _own() -> AbstractContextManager[None]:
    return id_scope(SEED)


def _strategies() -> RuntimeState:
    return running_strategy_state(STRATEGY_ID, BarStrategy(STRATEGY_ID, ASSET_ID, PLAN))


def _by_hand(
    dataset: Dataset, begun: Scope, stepped: Scope, elsewhere: Mapping[int, Scope] | None = None
) -> RunState:
    """A run stepped by hand: begun in one scope, advanced and finalized in another.

    ``elsewhere`` gives a step a scope of its own inside that one.
    """

    strategies, config = _strategies(), run_config()
    with begun():
        state = RunEngine.initialize(config, strategies)
    state = replace(state, source_id=dataset.require_provenance().dataset_version)
    with stepped():
        for step, record in enumerate(to_market_dataset(dataset, NORMALIZATION).records):
            with (elsewhere or {}).get(step, nullcontext)():
                state, _ = RunEngine.advance(state, record, context_factory)
        return RunEngine.finalize(state)


def _taken_up_each_record(dataset: Dataset, branch_at: int | None = None) -> RunState:
    """A run begun in its scope, and taken up again for every record -- one of them on a branch."""

    strategies = _strategies()
    with _own():
        state = RunEngine.initialize(run_config(), strategies)
    state = replace(state, source_id=dataset.require_provenance().dataset_version)
    for step, record in enumerate(to_market_dataset(dataset, NORMALIZATION).records):
        with RunEngine.resume(state, branch="restart 1" if step == branch_at else None):
            state, _ = RunEngine.advance(state, record, context_factory)
    with RunEngine.resume(state):
        return RunEngine.finalize(state)


def _vouched(state: RunState, dataset: Dataset) -> ReproducibilityManifest:
    result = BacktestResult(state)
    return manifest_for_run(result, dataset, fingerprint(), ENGINE, build=BUILD)


def _refused(state: RunState, dataset: Dataset) -> str:
    with pytest.raises(LifecycleInputError) as refused:
        _vouched(state, dataset)
    return str(refused.value)


def test_a_run_taken_up_where_it_stood_is_the_engines_own(dataset: Dataset) -> None:
    state = _taken_up_each_record(dataset)
    by_engine = manifest_for_run(run_backtest(dataset), dataset, fingerprint(), ENGINE, build=BUILD)

    assert digest_run(BacktestResult(state)) == digest_run(run_backtest(dataset))
    assert _vouched(state, dataset) == by_engine
    assert manifest_gaps(by_engine) == ()


def test_a_seeded_run_that_never_opened_its_stream_is_refused(dataset: Dataset) -> None:
    """Two of them differ, though every input the manifest would have named is the same."""

    first, second = (_by_hand(dataset, nullcontext, nullcontext) for _ in range(2))
    one, other = digest_run(BacktestResult(first)), digest_run(BacktestResult(second))
    assert one.seed == other.seed == SEED
    assert one.configuration_id == other.configuration_id
    assert one.result_id != other.result_id

    said = _refused(first, dataset)
    assert f"declares seed {SEED} and ended minting its identifiers from uuid4" in said
    assert "id_scope(config.seed)" in said


def test_a_run_named_by_another_runs_stream_is_refused(dataset: Dataset) -> None:
    state = _by_hand(dataset, lambda: id_scope(99), lambda: id_scope(98))
    assert "from a stream seeded 98" in _refused(state, dataset)


def test_a_run_funded_before_its_stream_was_opened_is_refused(dataset: Dataset) -> None:
    state = _by_hand(dataset, nullcontext, _own)
    assert state.pipeline.id_position.seed == SEED

    # The opening deposit alone.
    said = _refused(state, dataset)
    assert "1 of the run's 11 orders, fills, trades, reports and transactions" in said
    assert f"named by something other than its seed {SEED}" in said


def test_one_step_outside_the_stream_is_enough(dataset: Dataset) -> None:
    # The strategy orders at its second record, which fills there: an order, a
    # fill, a trade, a report and a transaction.
    state = _by_hand(dataset, nullcontext, _own, {1: lambda: use_id_source(None)})
    assert state.pipeline.id_position.seed == SEED
    assert "6 of the run's 11" in _refused(state, dataset)


def test_a_run_continued_on_a_branch_is_refused_and_the_branch_is_named(
    dataset: Dataset,
) -> None:
    state = _taken_up_each_record(dataset, branch_at=3)
    (branch,) = state.pipeline.id_position.branches

    said = _refused(state, dataset)
    assert f"on a branch of its identifier stream ('restart 1' after {branch.draws})" in said


def test_a_record_with_one_name_on_two_facts_is_refused(dataset: Dataset) -> None:
    run = run_backtest(dataset).run
    fills = run.pipeline.fills
    twice = evolve(run, pipeline=evolve(run.pipeline, fills=fills.append(fills[0])))

    assert "1 identifiers of the run name more than one fact" in _refused(twice, dataset)


class _Accepts(PaperBroker):
    """A venue that takes every order and answers later, naming its fills itself."""

    def submit_order(
        self, state: BrokerState, order: BrokerOrder, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        resting = replace(order, order_type=OrderType.LIMIT)
        return super().submit_order(state, resting, timestamp)


def test_a_live_runs_reports_are_its_venues_to_name(dataset: Dataset) -> None:
    """Everything else the run recorded is still its seed's."""

    venue, strategies = _Accepts(FREE), _strategies()
    with _own():
        session = LiveSession.initialize(
            run_config(mode=ExecutionMode.LIVE),
            strategies,
            BrokerEngine.initialize("VENUE-X", Decimal("1000000"), "USD"),
            RoutingConfig(venue="VENUE-X", currency="USD"),
        )
        session, _ = LiveSession.connect(session, venue, 1.5)
        for record in to_market_dataset(dataset, NORMALIZATION).records:
            at = record.timestamp
            session, step = LiveSession.advance(session, record, context_factory, venue)
            for sent in step.routed:
                handle = str(sent.broker_order_id)
                quantity = session.broker.orders[handle].quantity
                fill = BrokerExecution(
                    f"VENUE-{handle}", handle, ASSET_ID, quantity, Decimal(102), Decimal(0), at
                )
                session, (settled,) = LiveSession.settle(session, (fill,))
                assert settled.booked
    state = replace(session.run, source_id=dataset.require_provenance().dataset_version)
    reports = [str(report.execution_id) for report in state.pipeline.execution.history]
    assert len(reports) == 2 and all(name.startswith("VENUE-ALB-") for name in reports)

    assessed = assess_reproducibility(_vouched(state, dataset))
    assert any("a live run" in finding for finding in assessed.findings)


def test_a_manifest_an_earlier_release_made_for_such_a_run_is_not_migrated(
    dataset: Dataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _by_hand(dataset, nullcontext, nullcontext)
    with monkeypatch.context() as earlier:
        earlier.setattr(reproducibility, "_require_named_by_its_seed", lambda *_: None)
        vouched = _vouched(state, dataset)
        assert manifest_gaps(vouched) == (), "as v4.3.0 vouched for it"

    with pytest.raises(LifecycleInputError, match="ended minting its identifiers from uuid4"):
        migrate_manifest(vouched, BacktestResult(state))
