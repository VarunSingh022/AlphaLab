"""AlphaLab Lifecycle: one path from a research run to a rolled-back deployment.

This package adds no engine. Like :mod:`alphalab.backtesting`, which composed
the execution engines into one deterministic run in v2.2, it composes packages
AlphaLab already had -- experiment tracking, the model registry, strategy
definitions, and the deployment manager -- into the flow they were each written
for one stage of:

.. code-block:: text

    research candidate                 alphalab.research_assistant
          |
          v
    experiment run                     alphalab.experiment_tracking
          |
          v
    validation evidence                alphalab.lifecycle.evidence
          |                            (from alphalab.backtesting /
          |                             alphalab.research reports)
          v
    model version                      alphalab.model_registry
          |
          v
    strategy version                   alphalab.lifecycle.strategy_version
          |
          v
    promotion                          alphalab.lifecycle.promotion
          |
          v
    deployment                         alphalab.deployment_manager
          |
          v
    rollback

Each of those packages still works on its own, and none of them changed shape to
be composed here.

What this package adds
----------------------
**Typed references.** A model version and a strategy version are both a name and
a number, which is why they were previously passed around as opaque strings in a
release manifest. :mod:`~alphalab.lifecycle.identity` gives each its own type and
one canonical rendering, and refuses a name that would not round-trip.

**Validation evidence.** :mod:`~alphalab.lifecycle.evidence` records what was
measured, over what data, with what seed, and against thresholds stated in
advance. The measurements come from the two deterministic producers AlphaLab
already has -- a run's ``PerformanceReport`` and the research engine's
measurements (its ``ResearchScore`` grade until v3.12) -- and are referenced,
not recomputed.

**A strategy version.** :mod:`~alphalab.lifecycle.strategy_version` is the
immutable, numbered record that was missing: distinct from the strategy line,
from the model version it runs, and from the deployments it appears in.

**A gate.** :mod:`~alphalab.lifecycle.promotion` refuses a promotion that no
passing evidence stands behind, and refuses to put anything into production at
all -- a strategy version reaches production by being deployed, so the ledger is
the only thing that ever puts one live.

**Checked references.** :mod:`~alphalab.lifecycle.registration` is where a model
version's ``run_id`` and a strategy version's model reference are checked
against the runs and versions the lifecycle actually holds, which neither
package could do alone without depending on the other.

Deliberate limits
-----------------
A deployment here is a lifecycle fact, not an operation on a machine: it records
that an environment should be running a strategy version. It starts no process,
opens no connection, and reaches no venue. That is a statement about what a
*deployment* is and is unchanged by v2.15 adding a venue transport
(ADR-0012, ADR-0031): making a release active still records a fact and sends
nothing. Artifact bytes are held from v2.15 by
:mod:`alphalab.model_registry.artifact_store`; this package references artifacts
and stores none of them itself.

The lifecycle sits *above* :class:`~alphalab.runtime.execution_pipeline.ExecutionPipeline`
and is not wired into it. A deployment names what should run; running it is the
execution path's job.

**The two are joined by :mod:`alphalab.lifecycle.execution` from v2.16.** Until
then this paragraph ended "and the two are joined by the caller", which meant
nothing checked that a run was serving the version an environment actually had
live -- a run could execute a version that was never promoted, or one rolled
back an hour earlier, and nothing would notice.
:func:`~alphalab.lifecycle.execution.run_plan` resolves a deployment into what
should run and :func:`~alphalab.lifecycle.execution.authorize_run` refuses a run
that would serve anything else. Neither starts a process, constructs a strategy
or builds a ``RunConfig``: the join is a query with a refusal, not a second
runtime. See ADR-0033.

What v3.5 adds
--------------

The same package, carried past the deployment record into the thing a deployment
becomes. Five capabilities, each an extension of what was already here rather
than a parallel system, and none of them a runtime:

:mod:`~alphalab.lifecycle.progression`
    The research-to-live axis the roadmap names --
    ``RESEARCH -> BACKTEST -> VALIDATION -> PAPER -> PRODUCTION_CANDIDATE ->
    LIVE -> PAUSED -> ARCHIVED`` -- with declared transitions and a history.
    Distinct from :class:`~alphalab.model_registry.registry.ModelStage`, which
    asks whether an artifact is promotable, and from
    :class:`alphalab.strategy.state.StrategyStatus`, which asks whether an
    instance in a session is running.

:mod:`~alphalab.lifecycle.specification`
    What a strategy version needs in order to be deployed as it was researched:
    its parameters, its dataset assumptions by derived identity, the risk limits
    the pre-trade gate will enforce, the capital, and typed broker, market and
    runtime requirements. Self-identifying by the same content digest
    :func:`~alphalab.lifecycle.evidence.evidence_id_for` uses.

:mod:`~alphalab.lifecycle.health`
    Supplied observations judged against those runtime requirements, producing
    structured findings with severities. The structured counterpart to
    :func:`~alphalab.runtime.live.live_health`, which reports a live driver's own
    aggregate in plain sentences and is unchanged.

:mod:`~alphalab.lifecycle.comparison`
    Expected against paper against live -- trades, fills, slippage, P&L,
    exposure and execution latency -- with declared alignment and explicit
    tolerances.

:mod:`~alphalab.lifecycle.reconciliation`
    AlphaLab's execution state against a normalized broker state, with
    deterministic mismatch detection.
    :func:`alphalab.broker.reconciliation.reconcile` remains the authority for
    the *other* pair, the venue's records against AlphaLab's mirror of them.

None of the five opens a connection, holds a credential, names a venue or
changes any state. Detection is not remediation, and a deployment specification
is still a statement rather than an operation on a machine.

What v3.6 adds
--------------

The contracts an application needs in order to evaluate strategies it did not
write -- to admit, compare or list them -- without AlphaLab knowing anything
about that application. Four capabilities, each a value produced by a pure
function, and none of them a store, a registry or a workflow:

:mod:`~alphalab.lifecycle.fingerprint`
    One immutable identity per strategy version, derived from its code, its
    declared dependencies (with how complete that declaration is), its
    parameters, its research configuration and its engine version. Nothing
    environment-specific enters it, so it is the same identity in research,
    paper and live.

:mod:`~alphalab.lifecycle.reproducibility`
    A manifest naming everything one result was produced from -- dataset,
    strategy, configuration, seed, engine -- with every identity read from the
    authority that owns it, and an assessment that keeps identity, metadata
    completeness, a rerun and external dependencies as four separate answers.

:mod:`~alphalab.lifecycle.certification`
    Eight machine-verifiable properties -- deterministic, reproducible, risk
    limits, maximum leverage, supported markets, required data, resource usage,
    runtime behaviour -- each ``PASS``, ``FAIL``, ``NOT_ASSESSED`` or
    ``INSUFFICIENT_EVIDENCE``, with its methodology, evidence and limitations,
    and no overall score. Evidence is observed and never asserted: every verdict
    is derived here.

:mod:`~alphalab.lifecycle.portability`
    Whether a strategy version can move, unchanged, to an environment that
    declares its capabilities -- research, paper, live, or two brokers that
    differ -- and exactly what blocks it where it cannot.

None of the four persists anything, lists, ranks, sells or publishes a
strategy, or knows who is asking.

What v3.7 adds
--------------

Adaptive strategies and point-in-time research reach the same four contracts
without widening any of them.
:func:`~alphalab.lifecycle.fingerprint.research_configuration_with_adaptive`
names an adaptive component's configuration and starting state through the
research-settings section a fingerprint already hashes, so no fingerprint key
moved. A study that names auxiliary inputs -- event sets, observation sets,
fundamentals, regime definitions -- lists each as an external requirement of
its manifest. :func:`~alphalab.lifecycle.reproducibility.assess_adaptive_replay`
answers, for a research replay of an adaptive component, the question
:func:`~alphalab.lifecycle.reproducibility.assess_reproducibility` answers for a
run: did the same inputs produce the same result, and if not, where did it
first differ. A run of an adaptive strategy needs nothing new: its captured
state is in the run's record, so :func:`~alphalab.lifecycle.reproducibility.digest_run`
already commits to every update it made.

What v3.8 adds
--------------

:func:`~alphalab.lifecycle.fingerprint.research_configuration_with_portfolio`
names the portfolio construction and the capital plan a strategy was researched
under -- each construction's problem and result identity, each plan's plan and
allocation identity -- through the same research-settings section, so a
strategy researched as a constructed, funded portfolio is a different strategy
when either changes, and no fingerprint key moved. It reads both through
structural protocols and imports neither package (ADR-0043).
"""

from typing import TYPE_CHECKING, Any, Final

from alphalab.lifecycle.assessment import (
    ASSESSMENT_SCHEME,
    EffectiveTrials,
    ExperimentAssessment,
    assess_experiment,
    trial_matrix_of,
)
from alphalab.lifecycle.certification import (
    CERTIFICATION_REPORT_SCHEME,
    CertificationEvidence,
    CertificationProperty,
    CertificationReport,
    CertificationStatus,
    MeasurementBasis,
    PropertyAssessment,
    ResourceBudget,
    ResourceMeasurement,
    ResourceMetric,
    certify_strategy,
    resource_counts,
    verify_certification_report,
)
from alphalab.lifecycle.comparison import (
    MONETARY_METRICS,
    AlignmentKey,
    ComparisonEntry,
    ComparisonMetric,
    ComparisonOutcome,
    ComparisonSource,
    FillObservation,
    PairComparison,
    RunObservations,
    ThreeWayComparison,
    TradeObservation,
    compare_expected_paper_live,
    compare_runs,
    observations_from_backtest,
    observations_from_broker,
)
from alphalab.lifecycle.deployment import (
    DEPLOYABLE_STAGES,
    deploy_strategy_version,
    release_manifest,
    rollback_environment,
)
from alphalab.lifecycle.designs import (
    REPORT,
    SELECT,
    TEST,
    VALIDATE,
    CombinatorialPurged,
    CrossValidated,
    PurgeSpec,
    TrialWindow,
    ValidationDesign,
    WalkForward,
)
from alphalab.lifecycle.environment import (
    engine_source_digest,
    running_build,
    source_tree_digest,
    tz_database_version,
)
from alphalab.lifecycle.evidence import (
    EXPERIMENT_DEFLATED_SHARPE_METRIC,
    EXPERIMENT_FAMILY_METRIC,
    MetricThreshold,
    ValidationEvidence,
    ValidationMethod,
    ValidationOutcome,
    ValidationPolicy,
    build_evidence,
    evaluate_policy,
    evidence_from_backtest,
    evidence_from_experiment,
    evidence_from_research,
    evidence_from_study,
    evidence_id_for,
    verify_evidence_id,
)
from alphalab.lifecycle.exceptions import (
    LifecycleError,
    LifecycleInputError,
    LifecyclePermissionError,
    LifecycleTransitionError,
)
from alphalab.lifecycle.execution import (
    RunAuthorization,
    RunPlan,
    authorize_run,
    run_plan,
)
from alphalab.lifecycle.experiments import (
    EXPERIMENT_RECORD_SCHEME,
    EXPERIMENT_SCHEME,
    EXPERIMENT_TAG,
    SEARCH,
    TRIAL_MATRIX_SCHEME,
    TRIAL_RECORD_SCHEME,
    TRIAL_SCHEME,
    ClusterExecutor,
    DatasetIdentity,
    ExperimentDefinition,
    ExperimentError,
    ExperimentRecord,
    ExperimentSpec,
    FullSample,
    LedgerCount,
    Lockbox,
    LockboxRead,
    NondeterministicTrialError,
    Runner,
    RunnerRegistry,
    SequentialExecutor,
    SpawnExecutor,
    TrialExecutor,
    TrialInputs,
    TrialLedger,
    TrialLimits,
    TrialOutcome,
    TrialRecord,
    TrialRerun,
    TrialSpec,
    candidate_scores,
    canonical_experiment_key,
    dataset_identity,
    every_trial,
    experiment_tags,
    read_lockbox,
    report_trial,
    rerun_trial,
    run_experiment,
    run_trial,
    tracked_runs,
)
from alphalab.lifecycle.filing import ManifestedRun, manifest_with_provenance
from alphalab.lifecycle.fingerprint import (
    ADAPTIVE_SETTING_PREFIX,
    CAPITAL_SETTING_PREFIX,
    EXECUTION_SETTING_PREFIX,
    NO_DEPENDENCIES,
    PORTFOLIO_SETTING_PREFIX,
    ROUTING_SETTING_PREFIX,
    STRATEGY_FINGERPRINT_SCHEME,
    STRATEGY_SOURCE_SCHEME,
    UNDECLARED_DEPENDENCIES,
    CapitalPlanIdentity,
    CodeIdentity,
    ConstructionIdentity,
    DependencyCompleteness,
    DependencyManifest,
    DependencyPin,
    EngineBuild,
    EngineIdentity,
    ExecutionAlgorithmIdentity,
    ResearchConfiguration,
    RoutingPolicyIdentity,
    StrategyFingerprint,
    StudyIdentity,
    build_fingerprint,
    canonical_fingerprint_key,
    code_identity_for,
    derive_strategy_fingerprint,
    differing_parameters,
    fingerprint_differences,
    fingerprint_for_version,
    normalize_distribution_name,
    research_configuration,
    research_configuration_for_study,
    research_configuration_with_adaptive,
    research_configuration_with_execution,
    research_configuration_with_portfolio,
    running_engine,
    source_digest,
    verify_fingerprint,
)
from alphalab.lifecycle.governance import (
    LIFECYCLE_PERMISSIONS,
    PERMISSION_APPROVE,
    PERMISSION_DEPLOY,
    PERMISSION_PROMOTE,
    PERMISSION_RETIRE,
    PERMISSION_ROLLBACK,
    ApprovalRecord,
    Governance,
    GovernedAct,
    PermissionAuthority,
    StaticPermissions,
    approval_for,
    approvals_for,
)
from alphalab.lifecycle.health import (
    ExecutionObservation,
    HealthCategory,
    HealthFinding,
    HealthReport,
    HealthSeverity,
    HealthStatus,
    HealthWindowReport,
    RuntimeObservation,
    StateExpectation,
    UnevaluatedCategory,
    evaluate_health,
    evaluate_health_window,
    observation_from_live_run,
)
from alphalab.lifecycle.identity import (
    COMPONENT_EVIDENCE,
    COMPONENT_MODEL,
    COMPONENT_RUN,
    COMPONENT_STRATEGY,
    DeploymentRef,
    ModelRef,
    StrategyVersionRef,
    parse_ref,
)
from alphalab.lifecycle.lockfile import LockFormat, read_lock_file
from alphalab.lifecycle.portability import (
    PORTABILITY_REPORT_SCHEME,
    EnvironmentPortability,
    PortabilityReport,
    PortabilityRequirement,
    PortabilityStatus,
    RequirementCheck,
    RequirementOutcome,
    RuntimeProfile,
    TargetEnvironment,
    evaluate_portability,
    verify_portability_report,
)
from alphalab.lifecycle.progression import (
    INITIAL_STAGE,
    LEGAL_PROGRESSION_TRANSITIONS,
    PAUSABLE_STAGES,
    PROGRESSION_MODEL_STAGES,
    StageTransition,
    StrategyLifecycleStage,
    StrategyProgression,
    advance_progression,
    archive_progression,
    begin_progression,
    illegal_progression_move,
    pause_progression,
    progression_conflicts,
    resume_progression,
    resume_target,
)
from alphalab.lifecycle.promotion import (
    STAGEABLE_MODEL_STAGES,
    approve_deployment,
    promote_strategy_version,
    record_evidence,
    record_stage_change,
    retire_strategy_version,
    validate_strategy_version,
)
from alphalab.lifecycle.reconciliation import (
    BROKER_STATUS_EQUIVALENTS,
    AccountMirror,
    Mismatch,
    MismatchCategory,
    ReconciliationTolerances,
    StateReconciliation,
    SymbolMapping,
    UnreconciledArea,
    reconcile_accounts,
    reconcile_execution_state,
)
from alphalab.lifecycle.registration import register_model_version, register_strategy
from alphalab.lifecycle.reproducibility import (
    MANIFEST_IDENTITY_VERSIONS,
    REPRODUCIBILITY_MANIFEST_SCHEME,
    AdaptiveReplayAssessment,
    DatasetProvenanceView,
    ExternalInput,
    ExternalRequirement,
    ManifestMigration,
    ReproducibilityAssessment,
    ReproducibilityManifest,
    RerunOutcome,
    ResultKind,
    RunDigest,
    SeedRole,
    SourceBytesView,
    VersionedDataset,
    assess_adaptive_replay,
    assess_reproducibility,
    canonical_manifest_key,
    derive_manifest_id,
    digest_run,
    external_requirements,
    manifest_for_run,
    manifest_for_study,
    manifest_gaps,
    migrate_manifest,
    verify_manifest,
)
from alphalab.lifecycle.rerun import RERUN_DIFFERENCE_LIMIT, RerunReport, rerun_from_manifest
from alphalab.lifecycle.search import HalvingRecord, HalvingRound, run_successive_halving
from alphalab.lifecycle.selection import (
    CaptureAssessment,
    assess_captures,
    trial_matrix_from_captures,
)
from alphalab.lifecycle.specification import (
    DEPLOYMENT_SPECIFICATION_SCHEME,
    BrokerCapabilities,
    BrokerRequirements,
    CapitalPolicy,
    DatasetAssumption,
    DeploymentSpecification,
    MarketAvailability,
    MarketRequirements,
    RuntimeRequirements,
    broker_capabilities_from,
    build_specification,
    dataset_assumption_from,
    specification_for_version,
    specification_id_for,
    unmet_broker_requirements,
    unmet_market_requirements,
    validate_specification,
    verify_specification_id,
)
from alphalab.lifecycle.state import LifecycleState
from alphalab.lifecycle.strategy_version import (
    StrategyPromotionRecord,
    StrategyVersion,
    StrategyVersionRegistry,
    get_strategy_version,
    latest_strategy_version,
    list_strategy_versions,
    register_strategy_version,
    replace_strategy_version,
    strategy_names,
)
from alphalab.lifecycle.tolerance import Tolerance, ToleranceOutcome
from alphalab.lifecycle.views import (
    active_model_version,
    active_strategy_version,
    approvals_of,
    environments_running,
    evidence_for,
    governance_log,
    live_environments,
)

if TYPE_CHECKING:
    from alphalab.lifecycle.stress import (
        STRESS_FAMILY_SCHEME,
        ScenarioRecord,
        StressFamily,
        StressFamilyRecord,
        run_stress_family,
        scenario_experiment,
    )

#: Exported, and imported on first use: a stress family reads the backtest's
#: stresses and the scenario package, which no trial worker needs at its start
#: (ADR-0078).
_ON_USE: Final = frozenset(
    {
        "STRESS_FAMILY_SCHEME",
        "ScenarioRecord",
        "StressFamily",
        "StressFamilyRecord",
        "run_stress_family",
        "scenario_experiment",
    }
)


def __getattr__(name: str) -> Any:
    if name in _ON_USE:
        from alphalab.lifecycle import stress

        return getattr(stress, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ADAPTIVE_SETTING_PREFIX",
    "ASSESSMENT_SCHEME",
    "BROKER_STATUS_EQUIVALENTS",
    "CAPITAL_SETTING_PREFIX",
    "CERTIFICATION_REPORT_SCHEME",
    "COMPONENT_EVIDENCE",
    "COMPONENT_MODEL",
    "COMPONENT_RUN",
    "COMPONENT_STRATEGY",
    "DEPLOYABLE_STAGES",
    "DEPLOYMENT_SPECIFICATION_SCHEME",
    "EXECUTION_SETTING_PREFIX",
    "EXPERIMENT_DEFLATED_SHARPE_METRIC",
    "EXPERIMENT_FAMILY_METRIC",
    "EXPERIMENT_RECORD_SCHEME",
    "EXPERIMENT_SCHEME",
    "EXPERIMENT_TAG",
    "INITIAL_STAGE",
    "LEGAL_PROGRESSION_TRANSITIONS",
    "LIFECYCLE_PERMISSIONS",
    "MANIFEST_IDENTITY_VERSIONS",
    "MONETARY_METRICS",
    "NO_DEPENDENCIES",
    "PAUSABLE_STAGES",
    "PERMISSION_APPROVE",
    "PERMISSION_DEPLOY",
    "PERMISSION_PROMOTE",
    "PERMISSION_RETIRE",
    "PERMISSION_ROLLBACK",
    "PORTABILITY_REPORT_SCHEME",
    "PORTFOLIO_SETTING_PREFIX",
    "PROGRESSION_MODEL_STAGES",
    "REPORT",
    "REPRODUCIBILITY_MANIFEST_SCHEME",
    "RERUN_DIFFERENCE_LIMIT",
    "ROUTING_SETTING_PREFIX",
    "SEARCH",
    "SELECT",
    "STAGEABLE_MODEL_STAGES",
    "STRATEGY_FINGERPRINT_SCHEME",
    "STRATEGY_SOURCE_SCHEME",
    "STRESS_FAMILY_SCHEME",
    "TEST",
    "TRIAL_MATRIX_SCHEME",
    "TRIAL_RECORD_SCHEME",
    "TRIAL_SCHEME",
    "UNDECLARED_DEPENDENCIES",
    "VALIDATE",
    "AccountMirror",
    "AdaptiveReplayAssessment",
    "AlignmentKey",
    "ApprovalRecord",
    "BrokerCapabilities",
    "BrokerRequirements",
    "CapitalPlanIdentity",
    "CapitalPolicy",
    "CaptureAssessment",
    "CertificationEvidence",
    "CertificationProperty",
    "CertificationReport",
    "CertificationStatus",
    "ClusterExecutor",
    "CodeIdentity",
    "CombinatorialPurged",
    "ComparisonEntry",
    "ComparisonMetric",
    "ComparisonOutcome",
    "ComparisonSource",
    "ConstructionIdentity",
    "CrossValidated",
    "DatasetAssumption",
    "DatasetIdentity",
    "DatasetProvenanceView",
    "DependencyCompleteness",
    "DependencyManifest",
    "DependencyPin",
    "DeploymentRef",
    "DeploymentSpecification",
    "EffectiveTrials",
    "EngineBuild",
    "EngineIdentity",
    "EnvironmentPortability",
    "ExecutionAlgorithmIdentity",
    "ExecutionObservation",
    "ExperimentAssessment",
    "ExperimentDefinition",
    "ExperimentError",
    "ExperimentRecord",
    "ExperimentSpec",
    "ExternalInput",
    "ExternalRequirement",
    "FillObservation",
    "FullSample",
    "Governance",
    "GovernedAct",
    "HalvingRecord",
    "HalvingRound",
    "HealthCategory",
    "HealthFinding",
    "HealthReport",
    "HealthSeverity",
    "HealthStatus",
    "HealthWindowReport",
    "LedgerCount",
    "LifecycleError",
    "LifecycleInputError",
    "LifecyclePermissionError",
    "LifecycleState",
    "LifecycleTransitionError",
    "LockFormat",
    "Lockbox",
    "LockboxRead",
    "ManifestMigration",
    "ManifestedRun",
    "MarketAvailability",
    "MarketRequirements",
    "MeasurementBasis",
    "MetricThreshold",
    "Mismatch",
    "MismatchCategory",
    "ModelRef",
    "NondeterministicTrialError",
    "PairComparison",
    "PermissionAuthority",
    "PortabilityReport",
    "PortabilityRequirement",
    "PortabilityStatus",
    "PropertyAssessment",
    "PurgeSpec",
    "ReconciliationTolerances",
    "ReproducibilityAssessment",
    "ReproducibilityManifest",
    "RequirementCheck",
    "RequirementOutcome",
    "RerunOutcome",
    "RerunReport",
    "ResearchConfiguration",
    "ResourceBudget",
    "ResourceMeasurement",
    "ResourceMetric",
    "ResultKind",
    "RoutingPolicyIdentity",
    "RunAuthorization",
    "RunDigest",
    "RunObservations",
    "RunPlan",
    "Runner",
    "RunnerRegistry",
    "RuntimeObservation",
    "RuntimeProfile",
    "RuntimeRequirements",
    "ScenarioRecord",
    "SeedRole",
    "SequentialExecutor",
    "SourceBytesView",
    "SpawnExecutor",
    "StageTransition",
    "StateExpectation",
    "StateReconciliation",
    "StaticPermissions",
    "StrategyFingerprint",
    "StrategyLifecycleStage",
    "StrategyProgression",
    "StrategyPromotionRecord",
    "StrategyVersion",
    "StrategyVersionRef",
    "StrategyVersionRegistry",
    "StressFamily",
    "StressFamilyRecord",
    "StudyIdentity",
    "SymbolMapping",
    "TargetEnvironment",
    "ThreeWayComparison",
    "Tolerance",
    "ToleranceOutcome",
    "TradeObservation",
    "TrialExecutor",
    "TrialInputs",
    "TrialLedger",
    "TrialLimits",
    "TrialOutcome",
    "TrialRecord",
    "TrialRerun",
    "TrialSpec",
    "TrialWindow",
    "UnevaluatedCategory",
    "UnreconciledArea",
    "ValidationDesign",
    "ValidationEvidence",
    "ValidationMethod",
    "ValidationOutcome",
    "ValidationPolicy",
    "VersionedDataset",
    "WalkForward",
    "active_model_version",
    "active_strategy_version",
    "advance_progression",
    "approval_for",
    "approvals_for",
    "approvals_of",
    "approve_deployment",
    "archive_progression",
    "assess_adaptive_replay",
    "assess_captures",
    "assess_experiment",
    "assess_reproducibility",
    "authorize_run",
    "begin_progression",
    "broker_capabilities_from",
    "build_evidence",
    "build_fingerprint",
    "build_specification",
    "candidate_scores",
    "canonical_experiment_key",
    "canonical_fingerprint_key",
    "canonical_manifest_key",
    "certify_strategy",
    "code_identity_for",
    "compare_expected_paper_live",
    "compare_runs",
    "dataset_assumption_from",
    "dataset_identity",
    "deploy_strategy_version",
    "derive_manifest_id",
    "derive_strategy_fingerprint",
    "differing_parameters",
    "digest_run",
    "engine_source_digest",
    "environments_running",
    "evaluate_health",
    "evaluate_health_window",
    "evaluate_policy",
    "evaluate_portability",
    "every_trial",
    "evidence_for",
    "evidence_from_backtest",
    "evidence_from_experiment",
    "evidence_from_research",
    "evidence_from_study",
    "evidence_id_for",
    "experiment_tags",
    "external_requirements",
    "fingerprint_differences",
    "fingerprint_for_version",
    "get_strategy_version",
    "governance_log",
    "illegal_progression_move",
    "latest_strategy_version",
    "list_strategy_versions",
    "live_environments",
    "manifest_for_run",
    "manifest_for_study",
    "manifest_gaps",
    "manifest_with_provenance",
    "migrate_manifest",
    "normalize_distribution_name",
    "observation_from_live_run",
    "observations_from_backtest",
    "observations_from_broker",
    "parse_ref",
    "pause_progression",
    "progression_conflicts",
    "promote_strategy_version",
    "read_lock_file",
    "read_lockbox",
    "reconcile_accounts",
    "reconcile_execution_state",
    "record_evidence",
    "record_stage_change",
    "register_model_version",
    "register_strategy",
    "register_strategy_version",
    "release_manifest",
    "replace_strategy_version",
    "report_trial",
    "rerun_from_manifest",
    "rerun_trial",
    "research_configuration",
    "research_configuration_for_study",
    "research_configuration_with_adaptive",
    "research_configuration_with_execution",
    "research_configuration_with_portfolio",
    "resource_counts",
    "resume_progression",
    "resume_target",
    "retire_strategy_version",
    "rollback_environment",
    "run_experiment",
    "run_plan",
    "run_stress_family",
    "run_successive_halving",
    "run_trial",
    "running_build",
    "running_engine",
    "scenario_experiment",
    "source_digest",
    "source_tree_digest",
    "specification_for_version",
    "specification_id_for",
    "strategy_names",
    "tracked_runs",
    "trial_matrix_from_captures",
    "trial_matrix_of",
    "tz_database_version",
    "unmet_broker_requirements",
    "unmet_market_requirements",
    "validate_specification",
    "validate_strategy_version",
    "verify_certification_report",
    "verify_evidence_id",
    "verify_fingerprint",
    "verify_manifest",
    "verify_portability_report",
    "verify_specification_id",
]
