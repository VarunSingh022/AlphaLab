"""Plan scenario S-01, whole: global cross-sectional equity factors, end to end (M13).

Point-in-time fundamentals, a factor, Fama-MacBeth, a rebalancer's construction,
per-venue costs, a walk-forward experiment, PBO and the ledger's DSR, and a
selection-aware promotion -- ``tests/integration/s01_workload.py``'s, composed
in one flow. S-01's acceptance, each held here:

* **A delisted constituent's terminal return is realised** -- in research, where
  the forward returns of the acquired name end in what its holders were paid,
  and in the run, where a book holding it through the cash merger is paid for
  every share, and goes on rebalancing over the universe without it.
* **Every trial is counted**: each fold's candidates and its selection, all
  completed, none dropped.
* **PBO and the DSR are computed from captured returns**: the matrix the
  assessment reads is the ledger's own series, trial for trial.
* **Promotion refuses evidence without the family count**, its thresholds met
  or not, and passes on the experiment's own evidence.

And what the stages between hold: the premium is found point in time, each rank
the model read is the one the data could show at its slice, and every order
pays the venue the router chose.
"""

from __future__ import annotations

import functools
import math
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import pytest

from alphalab.lifecycle import (
    EXPERIMENT_FAMILY_METRIC,
    ExperimentAssessment,
    LedgerCount,
    LifecycleState,
    LifecycleTransitionError,
    MetricThreshold,
    StrategyVersionRef,
    ValidationMethod,
    ValidationPolicy,
    assess_experiment,
    build_evidence,
    evidence_from_experiment,
    get_strategy_version,
    promote_strategy_version,
    record_evidence,
    register_strategy,
    trial_matrix_of,
)
from alphalab.lifecycle.experiments import ExperimentRecord, TrialLedger
from alphalab.lifecycle.governance import LIFECYCLE_PERMISSIONS, Governance, StaticPermissions
from alphalab.model_registry import ModelStage
from alphalab.portfolio.types import TransactionType
from alphalab.rebalancing import RebalancingStrategy
from alphalab.research.selection import SelectionMeasure, Trim
from alphalab.strategy import StrategyDefinition
from tests.integration import s01_workload as s01

ACQUIRED = s01.ASSET[s01.ACQUIRED]
FOLDS = 7
CANDIDATES = 3


@functools.cache
def _ran() -> tuple[TrialLedger, ExperimentRecord]:
    s01.BUILT.clear()
    ledger = s01.ledger()
    return ledger, s01.run(ledger)


@functools.cache
def _assessed() -> ExperimentAssessment:
    ledger, record = _ran()
    periods = trial_matrix_of(s01.SPEC, ledger, record, path=None).periods
    return assess_experiment(
        s01.SPEC,
        ledger,
        record,
        path=None,
        blocks=6,
        measure=SelectionMeasure.MEAN,
        # 442 periods: the oldest four are dropped, as stated, to fill six blocks.
        trim=Trim.OLDEST,
        benchmark=[0.0] * periods,
        replications=200,
        mean_block_length=5.0,
        seed=7,
        effective_trials=None,
    )


def _through_the_merger() -> list[tuple[s01.PricedValue, RebalancingStrategy]]:
    _ran()
    spanning = []
    for model, strategy in s01.BUILT.values():
        instants = [at for at, _, _ in model.seen]
        if instants and min(instants) < s01.MERGER_AT < max(instants):
            spanning.append((model, strategy))
    return spanning


# --------------------------------------------------------------------------- #
# The research
# --------------------------------------------------------------------------- #


def test_the_premium_is_found_on_the_first_training_year() -> None:
    estimate = s01.fitted(s01.INSTANTS[:252])

    assert estimate.estimate.parameters[s01.YIELD_RANK.feature_id] > 0
    assert estimate.t_statistics[s01.YIELD_RANK.feature_id] > 2


def test_each_rank_the_model_read_is_the_one_its_slice_could_know() -> None:
    """The panel is computed over the whole sample; what was read at a slice is not later.

    At two slices the model read, the research is computed again from only the
    closes and filings that had happened and been filed by then, and its
    cross-section at the slice is the one the model was given, as the same bits.
    """

    model, _ = _through_the_merger()[0]
    for at, assets, read in (model.seen[0], model.seen[-1]):
        known = s01.research_until(at)
        instant = max(t for t in known.panel.timestamps if t <= at)
        recomputed = known.panel.cross_section(instant)
        assert read == {s01.SYMBOL[a]: recomputed[s01.SYMBOL[a]] for a in assets}


def test_research_realizes_the_acquired_name_s_terminal_return() -> None:
    returns = s01.research().returns
    # Entered at its last close, a holding is the merger's cash: exactly 30% more.
    last = returns.rows[s01.INSTANTS[s01.DELISTED_INDEX - 1]][s01.ACQUIRED]
    assert last == pytest.approx(s01.TERMINAL_PREMIUM, abs=1e-12)
    # Entered five weekdays before, it is the closes since, then the cash.
    entered = s01.DELISTED_INDEX - 5 + s01.LAG
    path = float(s01.MIDS[s01.ACQUIRED][s01.DELISTED_INDEX]) / float(
        s01.MIDS[s01.ACQUIRED][entered]
    )
    earlier = returns.rows[s01.INSTANTS[s01.DELISTED_INDEX - 5]][s01.ACQUIRED]
    assert earlier == pytest.approx(path * (1 + s01.TERMINAL_PREMIUM) - 1, rel=1e-12)
    assert returns.delistings == s01.DELISTINGS
    assert returns.delisted_instants > 0
    after = [row for at, row in returns.rows.items() if at > s01.MERGER_AT]
    assert after and all(s01.ACQUIRED not in row for row in after)


# --------------------------------------------------------------------------- #
# The experiment
# --------------------------------------------------------------------------- #


def test_every_trial_of_every_fold_is_counted() -> None:
    _, record = _ran()

    assert record.counts == LedgerCount(
        completed=FOLDS * (CANDIDATES + 1), insolvent=0, strategy_failed=0, refused=0, failed=0
    )
    assert len(record.trial_record_ids) == FOLDS * (CANDIDATES + 1)
    assert [fold for fold, _ in record.selections] == list(range(FOLDS))


def test_a_book_holding_the_acquired_name_is_paid_for_it_and_rebalances_without_it() -> None:
    spanning = _through_the_merger()
    assert spanning, "a fold's run holds the acquired name through the merger"
    for model, strategy in spanning:
        held = [record for record in strategy.records if record.instant < s01.MERGER_AT][-1]
        assert held.targets.get(ACQUIRED, Decimal("0")) > 0
        after = [record for record in strategy.records if record.instant > s01.MERGER_AT]
        assert after, "it keeps rebalancing after the merger"
        assert all(ACQUIRED not in assets for at, assets, _ in model.seen if at > s01.MERGER_AT)
        assert ACQUIRED not in strategy.holdings


def test_the_cash_merger_pays_the_terminal_value_for_every_share() -> None:
    """One trial's run, again in this process: its ledger shows the payment."""

    from alphalab.backtesting import BacktestEngine
    from alphalab.lifecycle.experiments import TrialSpec

    trial = TrialSpec("s01", {"cap": 0.45}, s01.Cap(0.45), 0, "search", 1301)
    inputs = s01.build(trial)
    _, strategy = s01.BUILT[trial.trial_id]
    result = BacktestEngine.run(
        inputs.config,
        inputs.dataset,
        inputs.strategy_state,
        inputs.context_factory,
        schedule=inputs.schedule,
    )

    held = [r for r in strategy.records if r.instant < s01.MERGER_AT][-1].targets[ACQUIRED]
    paid = [
        transaction
        for transaction in result.state.portfolio.ledger.transactions
        if transaction.type is TransactionType.EXCHANGE
        and transaction.asset_id == ACQUIRED
        and transaction.timestamp == s01.MERGER_AT
    ]
    assert [t.metadata.get("exchange") for t in paid] == [s01.MERGER.reference]
    assert paid[0].quantity == held * s01.TERMINAL_CASH, "every share paid the terminal cash"
    assert ACQUIRED not in {a for a, p in result.state.portfolio.positions.items() if p.quantity}
    assert ACQUIRED not in strategy.holdings


def test_every_fill_pays_the_venue_the_router_chose() -> None:
    from alphalab.backtesting import BacktestEngine
    from alphalab.lifecycle.experiments import TrialSpec

    trial = TrialSpec("s01", {"cap": 0.3}, s01.Cap(0.3), 0, "search", 1301)
    inputs = s01.build(trial)
    result = BacktestEngine.run(
        inputs.config,
        inputs.dataset,
        inputs.strategy_state,
        inputs.context_factory,
        schedule=inputs.schedule,
    )

    orders = list(result.state.oms.orders.orders())
    assert orders and {order.metadata["venue"] for order in orders} == {"ALPHA"}
    assert result.fills
    cent = Decimal("0.01")
    saved = Decimal("0")
    for fill in result.fills:
        # Money is rounded half-even to the cent (ADR-0045); BETA would have charged more.
        alpha = (Decimal("0.002") * fill.quantity).quantize(cent, rounding=ROUND_HALF_EVEN)
        beta = (Decimal("0.005") * fill.quantity).quantize(cent, rounding=ROUND_HALF_EVEN)
        assert fill.commission == alpha <= beta
        saved += beta - alpha
    assert saved > 0, "the router's choice saved what BETA would have charged"


# --------------------------------------------------------------------------- #
# Selection statistics, and the promotion they decide
# --------------------------------------------------------------------------- #


def test_pbo_and_the_dsr_are_computed_from_the_captured_returns() -> None:
    from alphalab.lifecycle.designs import SELECT
    from alphalab.lifecycle.experiments import every_trial

    ledger, record = _ran()
    matrix = trial_matrix_of(s01.SPEC, ledger, record, path=None)
    assessment = _assessed()

    # Each candidate's column is its validation trials' captured series, joined
    # fold by fold, read back from the ledger.
    joined: dict[str, list[float]] = {}
    for trial in sorted((t for t in every_trial(s01.SPEC) if t.phase == SELECT), key=_fold):
        found = ledger.find(trial.trial_id)
        assert found is not None and found.series_id is not None
        _, values = ledger.series(found.series_id)
        joined.setdefault(trial.label, []).extend(values)
    assert list(matrix.labels) == sorted(joined)
    for label, column in zip(matrix.labels, matrix.columns, strict=True):
        assert list(column) == joined[label]
    assert 0.0 <= assessment.overfitting.probability <= 1.0
    assert assessment.deflated is not None
    assert 0.0 <= assessment.deflated.inference.probabilistic_sharpe <= 1.0
    assert assessment.family == FOLDS * (CANDIDATES + 1)
    assert all(math.isfinite(value) for column in matrix.columns for value in column)


def _fold(trial: Any) -> int:
    return int(trial.fold)


GOVERNANCE = Governance(StaticPermissions({"researcher": LIFECYCLE_PERMISSIONS}), "researcher")
POLICY = ValidationPolicy(
    "s01-selection-aware",
    (MetricThreshold("experiment.pbo", maximum=1.0),),
    required_method=ValidationMethod.EXPERIMENT,
)


def _registered() -> tuple[LifecycleState, StrategyVersionRef]:
    return register_strategy(
        LifecycleState(),
        "s01-value",
        StrategyDefinition(
            strategy_id=s01.STRATEGY_ID,
            name="S-01 value",
            version="1",
            author="research",
            description="The walk-forward selection of S-01's priced-value rebalancer",
            parameters={"cap": 0.3},
        ),
        5.0,
    )


def test_the_experiment_s_own_evidence_promotes_and_states_its_family() -> None:
    _, record = _ran()
    state, ref = _registered()
    evidence = evidence_from_experiment(s01.SPEC, record, _assessed(), str(ref), 9.0)
    state = record_evidence(state, evidence)

    promoted = promote_strategy_version(
        state, GOVERNANCE, ref.name, ref.version, POLICY, evidence.evidence_id, 10.0
    )

    assert evidence.metrics[EXPERIMENT_FAMILY_METRIC] == FOLDS * (CANDIDATES + 1)
    assert get_strategy_version(promoted.strategies, ref.name, ref.version).stage is (
        ModelStage.STAGING
    )


def test_evidence_without_its_family_count_is_refused() -> None:
    state, ref = _registered()
    evidence = build_evidence(
        ValidationMethod.EXPERIMENT, str(ref), "S01", {"experiment.pbo": 0.1}, 9.0, seed=1301
    )
    state = record_evidence(state, evidence)

    with pytest.raises(LifecycleTransitionError, match="states no family count"):
        promote_strategy_version(
            state, GOVERNANCE, ref.name, ref.version, POLICY, evidence.evidence_id, 10.0
        )
    assert get_strategy_version(state.strategies, ref.name, ref.version).stage is ModelStage.NONE
