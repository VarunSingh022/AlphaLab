"""
AlphaLab Examples
=================

Example 91 : Run the Trials Anywhere, Leave One Record

Difficulty : Intermediate

Estimated Time : 10 minutes

Topics
------

• Where an experiment's trials run is the executor's choice, never what they
  record
• Trials in this process, in spawned workers that refuse the network, and as
  jobs on a research cluster
• A cluster's scheduler, the cluster's own or a ``cluster_scheduler`` policy,
  placing the trials over several cycles
• One experiment record, whichever executor ran it

What this shows
---------------

The distributed path of the trial ledger (ADR-0072, GAP-31). The experiment is
example 80's, ``_ledgered_sweep``'s: nine candidates for a moving-average
crossover over 300 synthetic daily closes, two of which the strategy refuses.
It lives in a module of its own because a spawned worker imports an
experiment's definition by its module's name, and a request carries
identities, never code.

1. **In this process.** ``SequentialExecutor`` runs the nine trials one after
   another: the reference record.
2. **In spawned workers.** ``SpawnExecutor`` with two reused workers, then with a
   fresh interpreter for every trial. Each worker refuses the network before it
   imports the experiment. A separate process is not a sandbox: isolating
   untrusted code is the host's.
3. **On a research cluster.** ``ClusterExecutor`` submits each trial as a job to
   a ``cloud_research`` cluster, whose cycle drives ``distributed``'s job
   lifecycle: two workers with room for two each, under the cluster's own
   scheduler, then one worker with room for three, placed by
   ``cluster_scheduler``'s aging policy and then by its affinity policy. Either
   cluster has room for fewer trials than nine at once, so the trials take
   several cycles.
4. **One record.** Every executor leaves the experiment record the sequential run
   left, its identity included: the failed trials recorded as failed, the
   completed ones with the same captured returns.
"""

from __future__ import annotations

from functools import partial

from _ledgered_sweep import REGISTRY, SPEC

from alphalab.cloud_research import CloudResearchState, initialize_cluster
from alphalab.cluster_scheduler import assign_jobs_with_affinity, assign_jobs_with_aging
from alphalab.lifecycle.experiments import (
    ClusterExecutor,
    ExperimentRecord,
    SequentialExecutor,
    SpawnExecutor,
    TrialExecutor,
    TrialLedger,
    run_experiment,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex

#: Where a worker imports the experiment from: ``module:NAME``, the module on
#: the worker's search path, which is this interpreter's.
WHERE = "_ledgered_sweep:DEFINITION"


def cluster(workers: int, capacity: int) -> CloudResearchState:
    """An idle research cluster: ``workers`` workers, each with room for ``capacity`` jobs."""

    return initialize_cluster(
        "ex91-lab", num_workers=workers, capacity_per_worker=capacity, timestamp=0.0
    )


#: Every executor the experiment runs under, by what the reader sees it as.
EXECUTORS: tuple[tuple[str, TrialExecutor], ...] = (
    ("in this process", SequentialExecutor()),
    ("two spawned workers, reused", SpawnExecutor(WHERE, 2, None)),
    ("a fresh interpreter for every trial", SpawnExecutor(WHERE, 1, 1)),
    ("a cluster of 2 x 2, its own scheduler", ClusterExecutor(WHERE, cluster(2, 2))),
    (
        "a cluster of 1 x 3, the aging policy",
        ClusterExecutor(
            WHERE, cluster(1, 3), assign=partial(assign_jobs_with_aging, aging_rate=0.5)
        ),
    ),
    (
        "a cluster of 1 x 3, the affinity policy",
        ClusterExecutor(WHERE, cluster(1, 3), assign=assign_jobs_with_affinity),
    ),
)


def ledger() -> TrialLedger:
    return TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))


def run(executor: TrialExecutor) -> ExperimentRecord:
    """The experiment, on a new ledger, under ``executor``."""

    return run_experiment(SPEC, REGISTRY, "ma-cross", ledger(), executor)


def main() -> None:
    print("=" * 72)
    print("AlphaLab Example 91 : Run the Trials Anywhere, Leave One Record")
    print("=" * 72)
    trials = SPEC.trials()
    print(f"\n  experiment {SPEC.name}: {len(trials)} trials, {SPEC.experiment_id[:16]}...")
    reference: ExperimentRecord | None = None
    for name, executor in EXECUTORS:
        record = run(executor)
        if reference is None:
            reference = record
        same = record == reference
        counts = record.counts
        print(
            f"    {name:40} {counts.completed} completed, {counts.failed} failed  "
            f"{'the same record' if same else 'A DIFFERENT RECORD'}"
        )
        if not same:
            raise SystemExit(f"{name} left another record")
    assert reference is not None
    print(f"\n  record     {reference.experiment_record_id[:16]}... under every executor")


if __name__ == "__main__":
    main()
