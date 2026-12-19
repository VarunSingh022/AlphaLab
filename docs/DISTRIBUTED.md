# Distributed Research: Where Trials Run, and What Never Changes

An experiment's trials can run in this process, in interpreters AlphaLab
spawns, or as jobs on a research cluster (ADR-0072, GAP-31). The executor
decides where each trial runs. It never decides what a trial records: the same
experiment leaves the same record, byte for byte, under every executor.

Three packages make up the cluster:
- **`alphalab.distributed`** is the job and worker lifecycle: submission,
  assignment, completion and failure, as a state machine.
- **`alphalab.cloud_research`** runs a cycle of that lifecycle: the jobs
  assigned to idle workers run in a `concurrent.futures` executor, and each
  result is recorded on its job.
- **`alphalab.cluster_scheduler`** holds assignment policies a cycle can follow
  in place of the cluster's own.

The trial ledger's `ClusterExecutor` is the one path from an experiment to the
cluster. `cloud_research` and `distributed` import nothing of the lifecycle that
composes them, and `cluster_scheduler` joins without an import edge.

"Remote" here means another operating-system process, not another machine.

---

## Three rules that hold everywhere

**The executor decides where, never what.** Each trial is the same function of
its specification wherever it runs. An experiment run sequentially, in spawned
workers or on a cluster under any policy leaves an equal `ExperimentRecord`,
its identity included: failed trials recorded as failed, completed ones with
the same captured returns.

**A request carries identities, never code.** A spawned worker or a cluster job
is told an experiment id, a runner's name and a trial id. The worker imports
the experiment's definition from where the executor names it in code,
`"package.module:NAME"`, and refuses a definition whose experiment is not the
one submitted.

**A separate process is not a sandbox** (ADR-0056, ledger BDY-029). A spawned
worker installs an audit hook that refuses the network before it imports
anything of the researcher's. The hook guards against accidents and records
intent. Isolating untrusted code is the host's job: a container, a virtual
machine, an account with nothing to lose.

---

## The executors

| Executor | Where each trial runs |
| --- | --- |
| `SequentialExecutor()` | In this process, one after another |
| `SpawnExecutor(definition, workers, trials_per_worker)` | In up to `workers` interpreters AlphaLab spawns at once. Each runs trials until it has run `trials_per_worker` of them, then a fresh one takes its place; `None` reuses a worker for every trial it is given |
| `ClusterExecutor(definition, cluster, assign, timestamp)` | As a job on an idle `cloud_research` cluster, placed by the cluster's scheduler or by `assign`, in a spawned worker of its own |

Every executor is passed to `run_experiment` the same way:

```python
from alphalab.lifecycle.experiments import SpawnExecutor, run_experiment

record = run_experiment(spec, registry, "ma-cross", ledger, SpawnExecutor(WHERE, 2, None))
```

## Spawned workers

- **The definition.** `definition` is `"module:NAME"`: a module on the worker's
  search path, which is the parent's, and an `ExperimentDefinition` in it. An
  experiment run in workers therefore lives in a module of its own, as
  `examples/_ledgered_sweep.py` does. A script's `__main__` cannot be imported
  by name.
- **Time limits.** `TrialLimits(seconds)` bounds a trial's wall-clock time in a
  worker. It is timed from the trial's request, so the interpreter's start and
  its imports never count against it. A trial still running at the limit ends
  its worker and is interrupted: it records nothing, and running the
  experiment again runs it again.
- **A worker that dies** answers nothing, its trial is interrupted, and a fresh
  worker takes its place.
- **Isolation per trial.** `trials_per_worker=1` gives every trial a fresh
  interpreter: nothing one trial leaves in a process reaches the next. It costs
  a start per trial.

## On a research cluster

```python
from functools import partial

from alphalab.cloud_research import initialize_cluster
from alphalab.cluster_scheduler import assign_jobs_with_aging
from alphalab.lifecycle.experiments import ClusterExecutor

lab = initialize_cluster("lab", num_workers=1, capacity_per_worker=3, timestamp=0.0)
executor = ClusterExecutor(WHERE, lab, assign=partial(assign_jobs_with_aging, aging_rate=0.5))
```

- **An idle cluster.** The cluster must have a worker with capacity and no job
  queued or running, so that no job but the experiment's runs in its cycles.
- **Cycles.** Each cycle runs as many trials as the workers have room for. The
  trials are yielded to the ledger in submission order, whatever order they
  finish in.
- **Policies.** `assign` is any `AssignmentPolicy`. `cluster_scheduler`'s
  `assign_jobs_with_aging` assigns queued jobs in descending effective
  priority, a job's priority growing at `aging_rate` the longer it waits;
  `assign_jobs_with_affinity` assigns a job only to a worker whose tags cover
  the job's required tags. A policy that places no trial while trials wait is
  refused, never waited on forever.
- **Failures.** A trial past its limit, or a worker that dies, fails its job
  and is interrupted, as in a spawned worker. The cluster's bookkeeping stays
  the executor's; the ledger records the trials.

## The cluster's own tasks

`cloud_research.run_cluster_cycle` also runs research tasks that are not
trials: a job names a task registered in a `RunnerRegistry`, and a cycle looks
it up by name (GAP-05). No path is ever resolved to code. `resolve_task`, which
did, is superseded, and is kept until 5.0. `submit_parameter_sweep` and
`collect_sweep` run a function over a parameter space this way.

**A sweep outside the ledger is counted nowhere.** Choosing a configuration
from such a sweep is a selection no record knows the size of. A search whose
result will be chosen from belongs in an experiment, where every trial is a
record (`docs/EXPERIMENTS.md`, `docs/SELECTION_BIAS.md`).

## What it costs

`benchmarks/benchmark_experiments.py` measures an executor's own cost as CPU
time, the parent's and its workers', against the same trials run in this
process:
- **One reused worker** costs a start (an interpreter, AlphaLab's imports and
  the experiment, about half a second) and a request and an answer per trial.
  The worker freezes what it loaded, so its trials pay less for collection than
  the same trials in this process, which offsets part of its start. The plan
  holds the net cost to 5 percent of the trials' time.
- **More workers** each add a start. A worker's start weighs less the longer
  the trials it runs.
- **A fresh interpreter per trial** pays a start every trial: the most isolated
  executor, chosen for that, and printed rather than judged.

## End to end

`examples/91_run_trials_anywhere_one_record.py` runs example 80's nine-trial
sweep six ways:
- in this process;
- in two reused workers;
- in a fresh interpreter per trial;
- on a cluster of two workers under its own scheduler;
- on one worker under the aging policy;
- on one worker under the affinity policy.

Each leaves the same record. The example exits with an error if any does not,
and every example runs under `-W error` in CI.
`tests/integration/test_cluster_executor.py` holds the cluster's refusals,
interruptions and resumption.

## Not here

- **Another machine.** A worker is another process on this one. A host that
  runs workers elsewhere brings its own transport and its own isolation.
- **A sandbox.** See the third rule.
- **Scheduling by measured resources.** Policies place jobs by priority, waiting
  time and declared tags, not by a worker's measured memory or accelerators.
