# ADR-0068: The Researcher's Entry Module `alphalab.lab` -- Thin Builders That Require Every Choice, a Composition Top Nothing Imports

## Status

**Accepted** (2026-12-13), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10). It is the
record workstream WS-19 needs at M13: engine N20, the researcher composition
layer; gap GAP-28, researcher boilerplate; and decision D-54-R3, settled at M4
as TD-23 -- `alphalab.lab`, a third composition top, at M13. Its
documented-module part landed at M4, when `lifecycle.experiments` became a
public module.

---

# Context

**Composing a ledgered experiment takes a page of boilerplate** (GAP-28).
Example 73 imports from about sixteen packages; the examples run 454 to 1,046
lines. A researcher who brings one idea writes, around it:

- a run configuration: an account, a budget, allocation constraints, seven
  declared risk limits, a simulator, fill timing and a fill policy;
- the strategy's start: four supervisor transitions, or `start_strategy`;
- the experiment's identities, computed by hand: the dataset's identity, the
  schedule's binding, the instrument registry's digest, the execution
  assumptions;
- a runner and a registry, and a ledger over an evidence store;
- the assessment's twelve arguments.

Every line is a real choice or a real identity. None may be defaulted (AC-12),
and nothing may be resolved by name (AC-10).

**The entry points today** are `alphalab.api` (data to a backtest),
`alphalab.strategy`, `alphalab.lifecycle` and the snapshot modules. None joins
an idea to a counted, assessed, exported experiment.

---

# Decision drivers

- **D1. Every choice is required** (AC-12). A builder takes keyword-only
  arguments, none defaulted. It invents nothing.
- **D2. Nothing new underneath.** `lab` composes the layers below. What it
  builds is what those layers build from the same choices: an experiment
  through `lab` is the `ExperimentSpec` written by hand, with the same
  `experiment_id`.
- **D3. A composition top that nothing imports** (AC-11), as `alphalab.api` is.
- **D4. Thin.** Values in, records out: no server, no state machine, no hidden
  store.
- **D5. Capabilities are reported, never loaded by name** (E.7, AC-10).

---

# Decision

## 1. A package, nothing beneath it changed

`alphalab.lab` is a package whose names live at its top. Nothing in AlphaLab
imports it. Every builder is a function of keyword-only arguments with no
default, or a record those functions return.

## 2. A session

`session(name=, hypothesis=, store=)` is the workspace: what the work is
called, the hypothesis under test, and a trial ledger over the researcher's
evidence store. `memory_store()` keeps records in the process; `file_store`
keeps them in a directory that must already exist. `session_id` digests the
name and the hypothesis, so the same work has one identity wherever it is
stored.

## 3. A run's configuration

`run_config(...)` builds a backtest's `RunConfig` from fourteen stated choices:
- the account, its currency and its cash;
- each strategy's capital and the cash held back;
- the limits, shorting and whole units;
- the commission, the instruments, fill timing and the fill policy;
- the seed and the start.

It nests nothing the researcher must nest by hand. Two values are derived, each
stated in the docstring: the budget deploys the cash, and caps exposure where
the limits cap gross exposure.

`cash_account_limits(capital, units=, zone=)` is a named policy, as
`conservative_execution` is (ADR-0060):
- no order or position worth more than the capital or larger than `units`;
- exposure at most the capital;
- no leverage and no margin;
- no daily loss or drawdown limit short of the capital itself.

Every number is the capital, the units or one.

## 4. An experiment

`experiment(session, ...)` builds the `ExperimentSpec` and its runner from the
objects it runs over:
- **The idea.** Any callable from a typed candidate to a strategy object.
- **Its fingerprint.** `fingerprint(name, *parts)` hashes the idea's own
  source code, so different code is never one fingerprint.
- **The data, schedule and configuration**, and the topics the strategy is
  called for.
- **The capture, retention, validation design, seed, limits and parent.**

The spec's identities are derived as the layers below derive them:
`dataset_identity`, the schedule's binding, `registry_digest` and
`execution_assumptions`. It states the session's hypothesis. Each trial starts
the idea's strategy under the fingerprint's name with `start_strategy`.
`Experiment.definition` is what a spawned worker imports when the experiment
is defined at a module's top level.

`run` runs it through the session's ledger, and running again resumes.
`lockbox` reads held-back data once. `stress` runs a stress family (ADR-0078).

## 5. Assessing, comparing, exporting

- **`assess(...)`** is `assess_experiment` with every choice required. Its
  benchmark may be one return for every period, zero for cash, as well as one
  return a period.
- **`compare(assessments)`** tabulates two or more assessments: each record,
  family, selected candidate, PBO, deflated Sharpe probability, Reality Check
  and SPA p-values. It ranks nothing, since a choice among experiments is
  itself a selection. `comparison_id` digests the rows in order.
- **`export(..., form=, at=)`** writes the record through `reporting` as JSON,
  CSV or Markdown:
  - its sections are the session, the experiment's identities and counts,
    each trial's outcome, and the assessment;
  - `at` is stated, so the same record exported twice is the same text;
  - `export_id` digests the content every form writes, so one record has one
    identity in every form.

## 6. Capabilities

`capabilities(*implementations)` reports:
- the core's version and the interpreter's;
- each extension protocol, with the core's own implementations and the optional
  distribution that offers more;
- whether that distribution is installed, read from its metadata without
  importing it;
- the implementations the researcher hands over.

`require_distribution(distribution)` returns an installed distribution's
version, or refuses with what to install.

---

# Alternatives considered

- **A facade re-exporting every type a session uses.** Rejected: `lab` would
  shadow the packages it composes and grow with each of them. A session
  imports types from where they live.
- **Defaults for the common choices** (fill timing, limits, costs). Rejected by
  AC-12. A named policy with stated numbers, such as `cash_account_limits`,
  gives the same brevity without a number nobody chose.
- **A stateful workspace object holding experiments.** Rejected by D4. A
  session is a value; its records are in its ledger.
- **Discovering installed distributions by importing them.** Rejected by D5
  and AC-10. Metadata says what is installed, and nothing is loaded.

---

# Compatibility

- **Additive.** A new package and new names, recorded in the API manifest.
  `reporting.ReportType` gains `EXPERIMENT`; it is not persisted.
- **Nothing moves.** No schema, identity or digest changes. An experiment built
  through `lab` has the identity it has when written by hand.

---

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

---

# Settled at implementation (2026-12-13)

1. **S-12 in a session of at most 60 lines** (example 92). A signal no part of
   AlphaLab anticipates is composed into a strategy with `strategy.compose`
   (WS-10), then run through a `lab` session with every guarantee: a declared
   configuration, a fingerprinted idea, four counted trials, the family
   assessed, the lockbox read once with a second read refused, and an export.
   - The session is 45 lines as written, several choices to a line, each one
     stated; ruff's one-argument-a-line layout would make it 76.
   - `tests/integration/test_lab_session_end_to_end.py` counts it as written,
     checks it calls for every guarantee, and runs it.
2. **Every choice required, held by a test.** No public `lab` function gives a
   parameter a default (`tests/unit/lab/test_lab.py`).
3. **The same identities.** An experiment through `lab` equals the
   `ExperimentSpec` written by hand, `experiment_id` included. `run_config`
   equals the `RunConfig` written by hand, field for field.
4. **A file store's directory must exist.** As every store refuses to create
   its own root, `file_store` refuses a missing directory and creates only its
   `artifacts` and `index` subdirectories inside it.
5. **Nothing imports `lab`**, held by an AST test over `alphalab/`.

---

# Consequences

- A researcher's idea reaches a counted, assessed, exported experiment in one
  short session, with no guarantee given up and no choice made for them.
- The layers below stay the authority: `lab` adds no identity, no default and
  no state of its own.
