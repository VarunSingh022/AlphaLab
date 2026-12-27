"""The deflated Sharpe ratio in promotion evidence, the same bits on every host (v4.4, FUT-051).

v4.3 recorded every exact statistic of an experiment's assessment as
``EXPERIMENT`` evidence, but not the deflated Sharpe ratio: it ran through the
host's normal CDF and quantile (class 3, ADR-0058), and an evidence identity
covers its metrics. v4.4 gives the normal distribution correctly rounded forms
(:mod:`alphalab.common.distributions`), so an assessment computed with
``numerical_class=NumericalClass.CORRECTLY_ROUNDED`` deflates on class-2 paths,
and its evidence carries the ratio, which a promotion policy may threshold.

The values below are pinned. The suite runs on Linux, macOS and Windows under
CPython 3.12, 3.13 and 3.14, so these pins are FUT-051's completion evidence:
the same ratio and the same ``evidence_id`` on every host. The default -- the
host's normal distribution -- is what it was: its evidence carries no deflated
Sharpe ratio and keeps its identity.
"""

from __future__ import annotations

import functools

import pytest

from alphalab.common.estimate import NumericalClass
from alphalab.lifecycle import (
    EXPERIMENT_DEFLATED_SHARPE_METRIC,
    ExperimentAssessment,
    ExperimentRecord,
    ExperimentSpec,
    MetricThreshold,
    ValidationMethod,
    ValidationPolicy,
    assess_experiment,
    evaluate_policy,
    evidence_from_experiment,
    trial_matrix_of,
    verify_evidence_id,
)
from alphalab.lifecycle.experiments import SequentialExecutor, TrialLedger, run_experiment
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.research import ResearchValidationError, deflated_sharpe_ratio
from alphalab.research.selection import SelectionMeasure, Trim
from tests.integration.experiment_workload import REGISTRY, walk_forward_spec

#: The walk-forward reference experiment's deflated Sharpe ratio, correctly rounded.
DEFLATED: float = 0.006503924922499498

#: Its EXPERIMENT evidence's identity, the same on every host.
EVIDENCE_ID = "c80c58fa7d18bf4702e69d4a5aa6683fa4557893ec0d614e03f3ba850b0e2b60"


@functools.cache
def _assessed(
    numerical_class: NumericalClass,
) -> tuple[ExperimentSpec, ExperimentRecord, ExperimentAssessment]:
    experiment = walk_forward_spec()
    ledger = TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))
    record = run_experiment(experiment, REGISTRY, "reference", ledger, SequentialExecutor())
    periods = trial_matrix_of(experiment, ledger, record, path=None).periods
    assessment = assess_experiment(
        experiment,
        ledger,
        record,
        path=None,
        blocks=6,
        measure=SelectionMeasure.MEAN,
        trim=Trim.NONE,
        benchmark=[0.0] * periods,
        replications=200,
        mean_block_length=5.0,
        seed=7,
        effective_trials=None,
        numerical_class=numerical_class,
    )
    return experiment, record, assessment


def test_a_correctly_rounded_deflation_is_recorded_and_pinned() -> None:
    experiment, record, assessment = _assessed(NumericalClass.CORRECTLY_ROUNDED)
    assert assessment.deflated is not None
    assert assessment.deflated.inference.numerical_class is NumericalClass.CORRECTLY_ROUNDED

    evidence = evidence_from_experiment(experiment, record, assessment, "strategy://x@1", 9.0)

    assert evidence.method is ValidationMethod.EXPERIMENT
    assert evidence.metrics[EXPERIMENT_DEFLATED_SHARPE_METRIC] == DEFLATED
    assert assessment.deflated.deflated_sharpe == DEFLATED
    assert evidence.evidence_id == EVIDENCE_ID
    assert verify_evidence_id(evidence)


def test_the_default_deflation_is_the_hosts_and_stays_beside_the_evidence() -> None:
    experiment, record, host = _assessed(NumericalClass.HOST_LIBM)
    _, _, exact = _assessed(NumericalClass.CORRECTLY_ROUNDED)
    assert host.deflated is not None and exact.deflated is not None

    evidence = evidence_from_experiment(experiment, record, host, "strategy://x@1", 9.0)

    assert EXPERIMENT_DEFLATED_SHARPE_METRIC not in evidence.metrics
    assert host.deflated.inference.numerical_class is NumericalClass.HOST_LIBM
    # The two agree to the host functions' error, and nothing else differs.
    assert host.deflated.deflated_sharpe == pytest.approx(DEFLATED, rel=1e-12)
    assert host.deflated.inference.sharpe == exact.deflated.inference.sharpe
    assert host.deflated.inference.standard_error == exact.deflated.inference.standard_error
    # The assessment's identity covers the exact statistics and every choice,
    # never the deflation: it is the same whichever class deflated.
    assert host.assessment_id == exact.assessment_id


def test_a_policy_thresholds_the_deflated_sharpe_ratio() -> None:
    experiment, record, exact = _assessed(NumericalClass.CORRECTLY_ROUNDED)
    _, _, host = _assessed(NumericalClass.HOST_LIBM)
    policy = ValidationPolicy(
        "deflated",
        (MetricThreshold(EXPERIMENT_DEFLATED_SHARPE_METRIC, minimum=0.95),),
        required_method=ValidationMethod.EXPERIMENT,
    )

    recorded = evidence_from_experiment(experiment, record, exact, "strategy://x@1", 9.0)
    absent = evidence_from_experiment(experiment, record, host, "strategy://x@1", 9.0)

    refused = evaluate_policy(policy, recorded)
    assert not refused.passed, "the selection is the best of noise: its DSR is 0.0065"
    assert evaluate_policy(policy, absent).failures == (
        f"'{EXPERIMENT_DEFLATED_SHARPE_METRIC}' is not among the recorded metrics.",
    )
    lenient = ValidationPolicy(
        "lenient",
        (MetricThreshold(EXPERIMENT_DEFLATED_SHARPE_METRIC, minimum=0.005),),
        required_method=ValidationMethod.EXPERIMENT,
    )
    assert evaluate_policy(lenient, recorded).passed


def test_an_exact_deflation_is_refused() -> None:
    returns = [0.01 * ((k * 7) % 11 - 5) for k in range(40)]
    with pytest.raises(ResearchValidationError, match="HOST_LIBM or CORRECTLY_ROUNDED"):
        deflated_sharpe_ratio(
            returns, [0.1, 0.2, 0.3], independent_trials=3, numerical_class=NumericalClass.EXACT
        )


def test_a_correctly_rounded_psr_is_the_correctly_rounded_cdf_of_its_statistic() -> None:
    """On every host, ``CORRECTLY_ROUNDED`` reads the correctly rounded CDF, never the host's.

    Exactly equal on every host for correct code. A build reading the host's
    CDF instead differs wherever the host's libm is not correctly rounded --
    on macOS arm64, across the left tail these benchmarks reach (W15, VF01).
    """

    from alphalab.common.distributions import correctly_rounded_normal_cdf
    from alphalab.research.sharpe_inference import probabilistic_sharpe_ratio

    returns = [0.004 * ((k * 7) % 11 - 5) + 0.001 for k in range(250)]
    for benchmark in [0.0, 0.1, 0.2, 0.3, 0.35, 0.4, 0.45, 0.5]:
        inference = probabilistic_sharpe_ratio(
            returns, benchmark, numerical_class=NumericalClass.CORRECTLY_ROUNDED
        )
        statistic = (inference.sharpe - inference.benchmark_sharpe) / inference.standard_error
        assert inference.probabilistic_sharpe == correctly_rounded_normal_cdf(statistic)
