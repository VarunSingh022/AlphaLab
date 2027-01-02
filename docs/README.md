# AlphaLab Documentation

Welcome to the official AlphaLab documentation.

This documentation provides a comprehensive guide to AlphaLab's architecture, design philosophy, engineering standards, and development workflow.

Whether you are evaluating AlphaLab, contributing to the project, or building quantitative trading systems, this documentation serves as the central reference.

---

# Documentation Overview

The documentation is organized into several categories.

```
Getting Started
│
├── Installation
├── First Project
└── Quick Start

Architecture
│
├── System Architecture
├── System Design
├── Event Model
└── State Model

Development
│
├── Engineering Guidelines
├── Contributing
└── ADRs

Reference
│
├── Examples
├── Roadmap
├── Changelog
└── Vision
```

---

# Documentation Index

## Getting Started

| Document | Description |
|-----------|-------------|
| `RESEARCH_WITH_ALPHALAB.md` | Research with AlphaLab: from install to a counted, assessed, exported experiment through `alphalab.lab` -- your data, your idea composed into a strategy, a session, a run configuration with every choice stated, an experiment whose identity is derived from what it runs, every candidate counted, the selection judged against the whole search, the lockbox read once, and a record others can read; its code run as a script (v4.3) |
| `GETTING_STARTED.md` | Installation, the repository, and building, checking and reproducing a first strategy |
| `COMPOSING_STRATEGIES.md` | Writing a strategy over several assets, datasets, external information and models: the contracts, the time guarantees and the boundaries (v4.1.1) |
| `AUTHORING_STRATEGIES.md` | Authoring strategies from one hook to an institutional book: intents and their kinds, typed configuration templates, strategies composed from a signal, a construction and an expression, a model's predictions as the signal, several strategies in one run netted and attributed by contribution, state that survives a checkpoint, optional protocols, and the trust boundary; its code run as a script (v4.3) |
| `EXPERIMENTS.md` | Experiments and the trial ledger: stating a search, running every candidate as a counted trial, resuming it, reproducing a record and reading held-back data once; validating over backtests -- walk-forward, cross-validation and CPCV -- and promoting on selection-aware evidence (v4.3) |
| `SELECTION_BIAS.md` | Reading the selection statistics -- PBO, the deflated Sharpe ratio, the Reality Check, SPA and MinTRL: what each measures, assumes and does not say (v4.3) |
| `ECONOMETRICS.md` | Time-series estimation with an identity: unit roots, cointegration and the VECM, the Ornstein-Uhlenbeck half-life, VARs, the GARCH family, state space, regime models, Fama-MacBeth and principal components, and screening many pairs with the family counted (v4.3) |
| `FACTOR_RESEARCH.md` | Factor research from a point-in-time panel to a traded book: features computed point in time, forward returns as the one quantity that looks ahead, the information coefficient, characteristic-sorted portfolios and Fama-MacBeth side by side, transforms and their lineage, a sort's book and its turnover, loadings feeding a construction, features evaluated incrementally in a strategy, and recipes for common factors, each run as code (v4.3) |
| `ML.md` | Machine learning where a trained model is its bytes: the model protocol and the reference models, filing and restoring artifacts, labels that know when they became known, point-in-time panels and purged splits, searches counted in the ledger, framework adapters and their trust, and S-07 end to end (v4.3) |
| `REINFORCEMENT_AND_DEEP_LEARNING.md` | Reinforcement and deep learning on declared runs: episodes over a dataset under the researcher's own limits, costs and simulator, actions declared and refused rather than clipped, observations computed point in time, a policy as its bytes traded by `PolicyStrategy` so every evaluated policy is a counted trial, S-08 end to end, PyTorch networks through the model protocol, and what an episode step costs (v4.3) |
| `ROBUSTNESS.md` | Robustness: stress families over backtests -- price gaps, liquidity droughts, correlation breaks, rate shocks and distribution cuts, every magnitude declared, each scenario an experiment of its own in the ledger and the family reproduced byte for byte -- and a backtest's returns read regime by regime under declared or estimated regimes, the decoding named; S-10's stress stage end to end, its code run as a script (v4.3) |
| `MICROSTRUCTURE.md` | Microstructure: L2 snapshots and updates and L3 order events replayed into the run's book and refused when the feed could not be a book; a depth table read through declared columns; a strategy reading the book through `on_depth` and `context.market.book`; passive orders queued behind the depth the book displays -- price-time, pro rata, declared hidden liquidity and a declared fill probability -- the recipes for pegged and trailing orders kept as strategy logic (GAP-52), a bracket whose two exits are alternatives, an order that takes one displayed price after another, and a place in the queue kept order by order, its code run as a script (v4.3, ADR-0070; v4.4, ADR-0086, ADR-0087, ADR-0099) |
| `DISTRIBUTED.md` | Distributed research: where an experiment's trials run -- in this process, in spawned workers that refuse the network, or as jobs on a research cluster under its scheduler or a `cluster_scheduler` policy -- and what never changes: one record under every executor; requests that carry identities, never code; time limits, interruptions and resumption; a separate process is not a sandbox; the cluster's own tasks and why a sweep outside the ledger is counted nowhere; and what an executor costs (v4.3) |
| `EXECUTION_REALISM.md` | What a simulated fill assumes, and how to state it: fill timing and the next open, fill policies, an order walked through the displayed book and resting remainders, latency pricing, the conservative builder, queues, plans and their children's fills, package intents, and an execution model per venue with routing, S-09 end to end, starting from `conservative_execution` and reading `execution_assumptions` field by field (v4.3) |
| `LIVE_SESSIONS.md` | Live sessions: a strategy at a venue through a broker adapter -- driving a session, what a host delivers as data (observations, surfaces, auction publications, and venue halts, bands and references), the rule they share that a delivery is known when it arrives, what an order is called there, restarting from one envelope without calling two orders alike, and replaying what a session heard to the same decisions (v4.3) |
| `SCALE.md` | Scale: what a run's next record costs as it grows along twelve axes, to 40,000 assets, 8,000 strategies, 800 venues, two million records and a million orders; how many events a second one process takes in for up to a thousand strategies, and what an arriving event waits; what still grows and why; and the benchmarks that say it again -- of the library, not of a deployment or a venue (v4.4) |
| `REBALANCING.md` | Construction in runs: a construction rule backtested as a strategy -- the model a rebalancing strategy asks, its calendar, threshold and drift triggers, capital, its own book, the execution order, lots, cardinality, what each rebalance records, and S-01's construction end to end, with what construction costs, measured (v4.3) |
| `GLOBAL_MARKETS.md` | Global markets: the world's day counts; business-day conventions, tenors and value dates by stated calendars; the reference-pack format -- its fields, entry types, digest and refusals -- and venues, settlement cycles and universes read from a pack, a day outside its range refused; a run citing the packs it read; lot relief by a stated method, Section 104 among them; funds and ETFs as booking classes; and what is not here (v4.3) |
| `FX.md` | FX deals: a pair's declared terms and value dates, the account holding currencies rather than pairs, cash trade-date, settled and available, forwards valued by their pending legs, a rollover as a swap, NDFs settled at a supplied fixing, and what is not here (v4.3) |
| `RATES.md` | Rates: curves under a required, named interpolation; the bootstrap from deposits, FRAs, futures, par swaps and bonds, solved pillar by pillar to a stated tolerance, and GR-6's published examples; swaps, FRAs, floaters, linkers and repos by declared terms, valued off supplied curves; credit by spread and hazard curves; payments on the run's path from fixings as published; S-06 end to end; and what is not here (v4.3). Overnight and term indices, payment dates and a linker's floor, each as its document states it (v4.4) |
| `VOLATILITY.md` | Volatility models as stated estimates: SVI in total variance and SABR at a stated beta, each fit recording every choice it rests on; butterfly and calendar arbitrage refused by name on a stated grid; local volatility read only from a checked surface; Heston in semi-closed form and fitted across expiries; a seeded Monte Carlo pricer whose seed gives the same bits on every host; choosing a tolerance and a gradient step, measured; models marking and margining but never booking; S-04 end to end; and what is not here (v4.3) |
| `FUTURES.md` | Futures and forwards: contract chains and roll rules; a continuous series as a dataset transform with an identity covering its chain, rule, adjustment, calendar and every roll, cited in a run's provenance; calendars from packs, a holiday moving a roll and its identity; futures on the run's path; non-FX forwards by declared terms, delivered at the underlying's settlement value, and valued before delivery as a stated valuation; S-03 end to end; and what is not here (v4.3) |
| `EXAMPLES.md` | End-to-end examples covering research, backtesting, portfolio optimization, and production workflows |
| `api/PUBLIC_API.md` | The public API, its manifest, and the stability policy from v4.0 |
| `INTEGRATION.md` | Depending on AlphaLab from an application: how to install a release, the tested Python, and what an application may rely on |

---

## Architecture

| Document | Description |
|-----------|-------------|
| `ARCHITECTURE.md` | High-level architecture of AlphaLab |
| `SYSTEM_DESIGN.md` | Internal design and interaction between subsystems |
| `EVENT_MODEL.md` | Event-driven architecture and lifecycle |
| `STATE_MODEL.md` | Immutable state management across all modules |

---

## Engineering

| Document | Description |
|-----------|-------------|
| `ENGINEERING_GUIDELINES.md` | Coding standards, architectural principles, and project conventions |
| `CONTRIBUTING.md` | Development workflow and contribution process |
| `ADR/` | Architectural Decision Records documenting major design decisions |

---

## Project

| Document | Description |
|-----------|-------------|
| `../ROADMAP.md` | What is delivered, what is a deliberate boundary, what is external, what is a stated limitation, and the future work accepted for later |
| `audit/` | The pre-v4 audit (`audit/PRE_V4_MASTER_AUDIT.md`) and completion ledger (`audit/PRE_V4_COMPLETION_LEDGER.yaml`); the v4.0 and v4.1 release audits (`audit/V4_RELEASE_AUDIT.md`, `audit/V4_1_RELEASE_AUDIT.md`); the historical inventory (`audit/V4_HISTORICAL_INVENTORY.md`); the v4.1.1 future-readiness report, strategy capability matrix and research-to-production gaps (`audit/FUTURE_READINESS_V4_1_1.md`, `audit/STRATEGY_CAPABILITY_MATRIX.md`, `audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`); what trades each of the fifty-two strategy families since v4.4 (`audit/STRATEGY_FAMILY_COVERAGE.md`); the v4.2.0 readiness evidence (`audit/V4_2_0_READINESS.md`); the release certificate (`audit/RELEASE_CERTIFICATION.md`); the release runbook (`audit/RELEASE_RUNBOOK.md`); and the phase 5 and phase 6 engine integration audits (`audit/ENGINE_INTEGRATION_AUDIT_PHASE5.md`, `audit/ENGINE_INTEGRATION_AUDIT_PHASE6.md`) |
| `../CHANGELOG.md` | Version history and release notes. Each entry is scoped to its own release |
| `../nowandfuture.md` | The long-form project reference: ownership, invariants, and what must not change casually |
| `VISION.md` | Long-term goals and project philosophy |
| `work/` | Per-release working handoffs (v2.15, v2.16). **Historical**: each records the state during that release, not the current state |

---

# Architecture Overview

AlphaLab has **two** wired-together paths, and as of v2.16 they meet. Everything
else is a standalone, individually tested engine (ADR-0009).

```
            the host application (UI, accounts, vendor adapters, credentials)
                            │  uses AlphaLab's public API
    ┌───────────────┬───────┴───────┬───────────────┐
    ▼               ▼               ▼               ▼
 Universal      Research        Portfolio      Model & Strategy
   Data          Engine         Optimizer        Lifecycle
    │               │               │               │
    └───────────────┴───────┬───────┴───────────────┘
                            ▼
                 Execution path (RunEngine)
                            │
                            ▼
                     Broker boundary  ──  the host's venue adapter
```

Presentation, orchestration, identity and vendor connectivity are the host
application's: the Strategy Studio, the Workbench and Enterprise left the
library in v3.11 (ADR-0046).

The paths that exist, precisely:

```
the execution step        (alphalab.runtime.ExecutionPipeline)
  market event → mark to market → strategy → allocation → risk → OMS
               → execution → portfolio → analytics

the run                   (alphalab.runtime.run.RunEngine, v2.14)
  driven by TradingSession | BacktestEngine | ReplayBacktest | LiveSession
         or, for an agent that learns, EpisodeEnvironment (v4.3)

market data in            (alphalab.market.provider v2.5, alphalab.market.stream v2.15)
  host provider → wire records → normalization (BarStamp, v3.10) → MarketDataSource → the run

orders out, fills back    (alphalab.runtime.broker_routing v2.3, LiveSession v2.16)
  OMS order → BrokerProtocol → venue → ExecutionPipeline.apply_execution_report

the execution contract    (alphalab.core / broker / execution / runtime, v3.9)
  capability check → algorithm children → route decision → route_child_order
    → normalized VenueEvents → mirror → apply_broker_execution (fills on the parent)
    → snapshot and book-to-mirror reconciliation → execution quality

the lifecycle             (alphalab.lifecycle, v2.4)
  research candidate → experiment run → validation evidence → model version
    → strategy version → promotion → deployment → rollback
```

**The two paths are joined, as of v2.16.** `lifecycle.execution.run_plan`
resolves what an environment has live and `authorize_run` refuses a run that
would serve anything else; `strategy.registry` (v2.17) turns the identity a
deployment names into the code a run executes. Both are queries with refusals,
not a second runtime — a deployment names what should run, and the execution path
runs it. *(This section said the two were "deliberately not joined" from v2.4
until v3.0 corrected it.)*

Each subsystem is independently testable, immutable where appropriate, and designed around deterministic execution.

---

# Core Components

AlphaLab consists of the packages below plus the canonical execution core
(`alphalab.core`, `runtime`, `strategy`, `allocation`, `risk`, `oms`,
`execution`, `portfolio`, `analytics`, `market`) that `ExecutionPipeline` wires
together.

## Research

Develop and validate quantitative strategies using deterministic research workflows.

---

## Universal Data Engine

Turn a raw source — a CSV on disk, an upload, a broker export, rows already in
memory — into a canonical dataset that can say where it came from.

Schema detection reports what it resolved and refuses what is ambiguous;
validation returns structured findings with source lines; cleaning runs under a
policy the caller supplies and records every change it makes. The result carries
provenance and a **derived, immutable version** that a backtest names as the
exact data it consumed.

AlphaLab ships no holiday data, no corporate actions and no vendor feed — the
calendars and the adjustment arithmetic are the mechanism, and the data is the
application's to supply.

---

## Market Data

Unified access to historical and live market data providers.

---

## Portfolio Optimizer

Construct institutional-grade portfolios using multiple optimization techniques, risk constraints, and transaction cost models.

---

## Replay Engine

Replay historical market events deterministically for repeatable backtests.

---

## Model and Strategy Lifecycle

Take a research candidate to a deployment and back: experiment run, validation
evidence, model version, strategy version, gated promotion, the deployment ledger
as the one answer to what is live, and deterministic rollback — with every act
naming the principal that caused it.

*(`alphalab/production`, which supervised long-running systems, had zero
importers and was removed in v2.17. Durable run state is
`alphalab.persistence.RunStateStore`; a live loop is
`alphalab.runtime.live.LiveSession`; supervision is the operator's.)*

---

## Broker boundary

Two boundaries, deliberately: `alphalab.broker` for **one** venue
(`BrokerProtocol`, implemented by `PaperBroker`; an adapter that reaches a real
venue is the host application's since v3.11), and
`alphalab.brokers` for **many** venues and accounts
(`BrokerConnectorProtocol`), which routes the canonical `alphalab.broker` types
rather than redefining them.

---

## Engine libraries (v1.34.0 – v2.0.0)

Additional standalone, individually tested engines added after v1.0.0:
`feature_store`, `factor_library`, `alt_data`, `options`, `futures`, `crypto`,
`macro`, `ml`, `deep_learning`, `reinforcement_learning`, `cloud_research`,
`cluster_scheduler`. Each is a library of its own, and none is a second way to run a strategy. What
reaches them has grown. The execution path reads `options`. Since v4.3 the lifecycle path reads
`cloud_research`, `ml`, `feature_store`, `deep_learning` and `reinforcement_learning`. `futures`, `crypto`,
`macro` and `cluster_scheduler` are reached by neither. `ARCHITECTURE.md` says by which edge, and a
test measures it.

**As of v3.2, `factor_library` is no longer standalone**: `alphalab.research`
imports it and `alphalab.lifecycle` imports `research`, so it is reached by the
lifecycle path, and `alphalab.api` reaches it directly.
`tests/regression/test_one_research_authority_per_concept.py` measures that
rather than leaving it to a sentence here. `feature_store` computes nothing, so the
computation engine writes through `FeatureValueProtocol` without either package
importing the other.

**As of v3.7, `alt_data` is no longer standalone either**: `alphalab.research`
imports it for event studies, `factor_library` for knowledge frames and
`alphalab.api` for ingestion, so it too is reached by the lifecycle path. It
imports `alphalab.common` and nothing else, and
`tests/regression/test_v37_invariants.py` measures that edge set (ADR-0042).

**As of v3.8, `portfolio_optimizer` reads the risk model in `analytics`** — the
one covariance authority — and is still standalone: nothing on either path
imports it, because a construction answers what to own and turning it into
orders is the caller's decision. `tests/regression/test_v38_invariants.py`
measures its edge set, `common`, `analytics` and, since v3.11, `conventions`
for lot arithmetic (ADR-0043, ADR-0046).

`experiment_tracking`, `model_registry`, `deployment_manager` and `research`
are imported by `alphalab.lifecycle` as of v2.4 (`studio` and `enterprise` were
too, until v3.11 removed them) and
remain usable on their own. `research_assistant` is the one the lifecycle names
without importing: it produces a candidate and `to_strategy_definition` lifts it
into the canonical `StrategyDefinition` the lifecycle takes.

---

# Development Workflow

`alphalab.lab` is the way in since v4.3 (`RESEARCH_WITH_ALPHALAB.md`): an idea, a run stated whole, an
experiment whose every candidate is counted, and its report. Underneath, or without it, the engines are
composed by hand, each one's immutable output passed into the next:

```
Market Data
      │
      ▼
Universal Data Engine
      │
      ▼
Research
      │
      ▼
Portfolio Optimization
      │
      ▼
Reporting
```

`replay` is a separate engine you can call, and nothing chains
the research → optimization → reporting sequence above automatically. For a
wired-together market-to-portfolio-to-analytics path, use
`alphalab.backtesting.BacktestEngine` over
`alphalab.runtime.ExecutionPipeline`; for the research-candidate-to-deployment
sequence, use `alphalab.lifecycle`.

---

# Engineering Principles

AlphaLab is built around a consistent set of engineering principles.

- Immutable state
- Event-driven architecture
- Deterministic execution
- Pure functional APIs
- Strict static typing
- Comprehensive automated testing
- Modular subsystem design
- Production-first engineering

These principles are applied consistently across every module.

---

# Version

```
v4.4.0
```

*(This block read `v2.5.0` from v2.5 through v2.16 -- twelve releases that shipped
without updating it -- and the v2.17 audit corrected it. Since v3.13
`tests/regression/test_version_markers_agree.py` holds it to the package.)*

**v4.4.0 -- the engine completed, additive on the v4.3 contract** (published 2026-12-27).
What every release since v2.0 had left for later is built or decided: contracts, forwards
and rates by the conventions their documents state (`RATES.md`, `FX.md`); orders filled
through the displayed book, placed among recorded ones, or alternatives of which one
trades (`EXECUTION_REALISM.md`, `MICROSTRUCTURE.md`); an account on margin, capital moved
during a run, and a strategy told what becomes of its orders, at a venue too
(`LIVE_SESSIONS.md`, `COMPOSING_STRATEGIES.md`); instants counted in whole nanoseconds; and
how a run's cost grows, measured (`SCALE.md`). New behaviour starts when a caller asks for
it. The programme's report is `work/v4.4.0/REPORT.md`.

**v4.3.0 -- the universal research engine's next stage, additive on the v4.2
contract** (published 2026-12-19). A researcher's search counted trial by trial
in the trial ledger and judged by statistics that account for the selection
(`EXPERIMENTS.md`, `SELECTION_BIAS.md`); econometrics and certified numerics; a
model protocol, with the third-party adapters in optional distributions the
core never imports (`ML.md`, `REINFORCEMENT_AND_DEEP_LEARNING.md`); execution realism -- next-open
fills, latency, packages, an execution model per venue, venue controls during a
run and L2/L3 depth with queue models (`EXECUTION_REALISM.md`,
`MICROSTRUCTURE.md`); construction run as a strategy (`REBALANCING.md`); FX,
rates, volatility, futures and funds by declared terms (`GLOBAL_MARKETS.md`);
stress families and regimes (`ROBUSTNESS.md`); and `alphalab.lab`, the
researcher's entry (`RESEARCH_WITH_ALPHALAB.md`). Windows runs every gate. No
pinned identity moved; where a result changes, the CHANGELOG entry says so. The
programme's evidence is `work/v4.3.0/PROGRESS.md`.

**v4.2.1 -- a documentation and release-integrity patch.** The release-facing
documents the 4.2 release shipped with corrected where they described it as
unpublished, the release checks that let them through extended, and the trust
boundary of `alphalab.cloud_research`'s task resolution stated (`SECURITY.md`).
The engine's behaviour, its public API, its persisted formats and every run's
`result_id` are unchanged.

**v4.2.0 -- additive on the v4.1 contract** (published 2026-11-01). Every
timed input on every driver; execution algorithms and a declared queue model on
the historical drivers; a derivative's lifecycle and richer contract terms;
strategy-directed exercise and cancellation; settlement-date cash; margin calls
and forced liquidation on declared margin terms; a strategy configuration read
back typed. The readiness evidence is `audit/V4_2_0_READINESS.md`.

**v4.1.0 -- the first minor release on the v4.0 contract, and additive.** A
replay pauses between two records and resumes -- in a new process too -- to the
result it would have had, byte for byte (`../examples/71_pause_and_resume_a_replay.py`,
FUT-001); CPython 3.12, 3.13 and 3.14 are supported on Linux and macOS; a run's
recorded figures and its `result_id` no longer depend on the host's maths
library; the release verification that failed after v4.0.0 was published is
fixed at its root; and the contract an application builds on is checked against
every built artifact (`INTEGRATION.md`). The audit is `audit/V4_1_RELEASE_AUDIT.md`.

**v4.0.0 -- the freeze of the universal engine contract.** The v2.0.0 to v3.13.0
history read and every deferral, non-goal, limitation and open question in it
classified with evidence (`audit/V4_HISTORICAL_INVENTORY.md`); the canonical path
re-audited, four defects fixed -- a restore that accepted a differently
configured live object, ingestion that dropped rows a refusing policy should
have refused, option pricing that returned `NaN`, fractional fills in a
whole-unit run -- each with a test that fails without the fix; a strategy built,
checked and reproduced through the public API (`GETTING_STARTED.md`,
`../examples/70_build_a_strategy.py`); and the public API held stable from here,
`alphalab.api` and the snapshot modules now within it (`api/PUBLIC_API.md`).
ADR-0049; the audit is `audit/V4_RELEASE_AUDIT.md`.

The release-by-release history -- what each of v1.0 to v3.13 established, and
every breaking change with its migration -- is in `../CHANGELOG.md`; the four
major milestones are summarized in the root `README.md`.

---

# Documentation Conventions

Throughout the documentation:

- Python examples target Python 3.12+
- All APIs use immutable state where applicable
- Event names follow PascalCase
- Modules follow consistent naming conventions
- Code snippets are simplified for clarity while remaining representative of the actual implementation

---

# Contributing to Documentation

Documentation improvements are welcome.

Please ensure that:

- Examples remain synchronized with the codebase.
- Architecture diagrams reflect the latest system design.
- New modules are added to the documentation index.
- Cross-references remain valid after changes.

See `CONTRIBUTING.md` for the full contribution workflow.

---

# Additional Resources

- Root `README.md` – Project overview
- `LICENSE` – Licensing information
- `CHANGELOG.md` – Release history
- `ROADMAP.md` – Boundaries, limitations and future work
- `ADR/` – Architectural Decision Records

---

# Next Reading

If you are new to AlphaLab, continue with:

1. **GETTING_STARTED.md**
2. **ARCHITECTURE.md**
3. **SYSTEM_DESIGN.md**
4. **EXAMPLES.md**

These documents provide the recommended path for understanding the platform from installation through production deployment.