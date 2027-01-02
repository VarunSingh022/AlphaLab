# AlphaLab System Design

## Overview

This document describes the internal system design of AlphaLab.

While the Architecture document explains the overall organization of the platform, this document focuses on implementation details, execution flow, package interactions, and subsystem responsibilities.

The intended audience includes

- contributors
- maintainers
- developers extending it through its protocols
- enterprise adopters

---

# Design Objectives

AlphaLab is designed to satisfy several engineering objectives.

- Deterministic execution
- Immutable state
- Event-driven workflows
- High testability
- Low coupling
- High cohesion
- Production readiness
- Long-term extensibility

Every implementation decision should reinforce these objectives.

---

# System Overview

```
                        User
                          │
                          ▼
   The host application (UI, workspaces, orchestration)
                          │
                          ▼
                     alphalab.api
                          │
     ┌────────────┬───────┴──────┬─────────────┐
     ▼            ▼              ▼             ▼
 Universal    Research      Portfolio      Model &
 Data         Engine        Optimizer     Strategy
     │            │              │        Lifecycle
     └────────────┴───────┬──────┴─────────────┘
                          ▼
               Execution path (RunEngine)
                          │
                          ▼
                   Broker boundary
                          │
                          ▼
                    External Systems
```

---

# Integrated Execution Path

`alphalab.runtime.ExecutionPipeline` is the one place several domain engines are
composed. It is a stateless facade: each method takes an immutable
`ExecutionPipelineState` and a market event and returns a new state plus an
`ExecutionPipelineResult`. Internally it calls, in order, `StrategyEngine`,
`AllocationEngine`, `RiskEngine`, `OMSEngine`, `ExecutionEngine` (deterministic
simulator), `PortfolioEngine`, and — on demand — `AnalyticsEngine`. Boundary
conversions between packages live in `runtime/execution_adapters.py`; the
canonical entities (`core.enums.Side`, `core.OrderRequest`, `oms.order.Order`,
`core.Fill`, `core.Trade`) are preserved end to end.

`replay` is **not** standalone: since v2.2, `alphalab.backtesting.replay` drives
`ExecutionPipeline` from the replay cursor, so a replay produces the same orders,
fills and P&L as the equivalent backtest (ADR-0010). This document said otherwise
from v2.2 until v2.5.

**The run is owned above the step, as of v2.14.** `alphalab.runtime.run.RunEngine`
over `RunState` holds the cursor, the skips, the per-record steps and the
identifier scope a stopped run continues in; `ExecutionPipeline` keeps the
execution step and nothing else. `TradingSession`, `BacktestEngine`,
`ReplayBacktest` and `LiveSession` are **drivers** — each decides only which
record comes next and what clock reading judges it, and holds no state of its own
(ADR-0030). `EpisodeEnvironment` is a fifth, for an agent that learns (v4.3, ADR-0069).

Two further paths are wired, and neither runs through `ExecutionPipeline`:
`alphalab.lifecycle` composes experiment tracking, the model registry, the
deployment manager and `research` (v2.4, ADR-0013; `studio` and `enterprise`
until v3.11, ADR-0046), and
`alphalab.market.provider` / `alphalab.market.stream` turn a provider's history
or a live socket into a `MarketDataSource` the run can read (v2.5, v2.15).
**The lifecycle path and the execution path meet** at
`lifecycle.execution.authorize_run` and `strategy.registry` — a query with a
refusal and a mapping with a refusal, not a second runtime (v2.16, v2.17).

The asset-class engines (`futures`, `crypto`, `macro`), `reporting`, `portfolio_optimizer` and
the schedulers are standalone, and neither path invokes them. The learning engines and
`options` are read by one or the other since v4.3: `ARCHITECTURE.md` says by which edge, and a test
measures it. `alphalab/production`, which earlier revisions of this
document named here, was removed in v2.17.

---

# Execution Philosophy

AlphaLab executes operations through immutable state transitions.

Every operation follows the same lifecycle.

```
Request

↓

Validation

↓

Business Logic

↓

New State

↓

Events

↓

Return
```

The previous state is never modified.

---

# Core Design Principles

## Stateless Engines

Engine classes do not own mutable state.

Example

```python
new_state = ResearchEngine.run_full_research(
    previous_state,
    payload,
    policy,
    timestamp,
    seed,
)
```

The engine acts as a coordinator.

---

## Managers

Managers implement business logic.

Responsibilities include

- validation
- orchestration
- state creation
- event generation

Managers remain internal implementation details.

---

## Registries

Registries own immutable collections.

Examples

- datasets
- brokers
- portfolios
- strategies

Registries never expose mutable containers.

---

## Views

Views provide read-only projections of state.

Views simplify inspection while preserving encapsulation.

---

## Validation

Every operation validates its inputs before execution.

Validation is centralized inside

```
validation.py
```

Validation should never be duplicated across managers.

---

# Package Interaction

The following diagram illustrates communication between major subsystems.

```
The host application (imports alphalab.api, and since v4.3 alphalab.lab)

↓

Drivers: backtesting, replay, the live session

↓

runtime: RunEngine (the run) → ExecutionPipeline (the step):
strategy → allocation → risk → OMS → execution → portfolio → analytics

↓

Adapters at the boundary (broker, marketdata)
```

Beside the path, research and the lifecycle -- experiments, the trial ledger,
the model registry -- compose runs and record them, and a standalone engine is
called by the code that uses it (ADR-0009).

Communication always follows public APIs. The top of both diagrams was
`workbench` and `studio` until v3.11, when they moved to the host application
with `enterprise` (ADR-0046); this document drew them until v3.13.

---

# Engine Pattern

Every engine follows a common structure.

```
Engine

↓

Manager

↓

Registry

↓

State

↓

Events
```

The engine itself contains very little business logic.

---

# Internal Package Pattern

Each subsystem follows the same implementation model.

```
engine.py

↓

manager.py

↓

validation.py

↓

state.py

↓

events.py

↓

views.py
```

Consistency is preferred over cleverness.

---

# Immutable State

Every package owns one immutable state object.

Example

```
ResearchState

PortfolioState

OMSState

ExecutionPipelineState   (the execution step)

RunState                 (the run)

LifecycleState

BrokerConnectorState
```

Each operation returns a new instance. The full ownership table is in
`ARCHITECTURE.md` under **State Ownership**, and the snapshot and schema for each
is in `STATE_MODEL.md`.

---

# Event Lifecycle

Operations generate events after successful execution.

```
Validation

↓

Execution

↓

Event

↓

State

↓

Return
```

Events never mutate state.

---

# Error Handling

Recoverable problems are represented by package-specific exceptions.

Examples

```
ResearchValidationError

BrokerValidationError

OptimizationError

MissingRateError / StaleRateError
```

Validation errors occur before business logic executes. A condition the system
cannot represent honestly is **refused** rather than defaulted — a missing or
stale FX rate, an instrument in a currency the run does not settle, an unknown
strategy identity, and a snapshot whose schema this build does not read all
raise.

---

# Deterministic Processing

The same inputs must always produce the same outputs.

This applies to

- research
- replay
- optimization
- reporting

Randomized algorithms should expose explicit seeds.

---

# Package Isolation

Subsystems should remain independent.

For example

`research` does not import

- `lifecycle`, which composes it
- `data`: it reads point-in-time information through `alt_data` (ADR-0042)

`portfolio_optimizer` imports `common`, `analytics` and `conventions`, and
nothing else (ADR-0043, ADR-0046); `tests/regression/test_v38_invariants.py`
reads the import graph to hold it.

Isolation simplifies testing and maintenance.

---

# Public API

Applications interact only through

```
__init__.py
```

Example

```python
from alphalab.research import ResearchEngine
```

Internal modules are considered implementation details.

---

# Testing Strategy

Every subsystem is expected to provide

- unit tests
- deterministic outputs
- type safety
- complete Ruff compliance
- complete MyPy compliance

Testing mirrors the production package layout.

---

# Performance

Performance optimization should never compromise determinism.

Before introducing optimization, contributors should verify

- correctness
- reproducibility
- maintainability

Optimization is secondary to correctness.

---

# Extension Model

New functionality should extend

- protocols
- adapters

rather than modifying existing engines. (There is no plugin system: the
`plugins` package, whose loader executed nothing, was removed in v3.12 --
ADR-0047. Loading third-party code is the host application's.)

The architecture favors extension over modification.

---

# Future Compatibility

The system design established in v1.0.0 absorbed distributed execution, cloud
research, machine learning and enterprise deployment as standalone packages
(v1.34.0–v2.0.0) without architectural redesign, and then absorbed the
integration work the same way: v2.2 wired `replay` onto the execution step, v2.3
converged the market-data and broker models, v2.4 composed the lifecycle
packages, v2.5 connected the provider boundary, v2.14 gave the run one owner,
v2.15 made the transports real, and v2.16 joined the two paths.

**As of v3.0.0 the architecture is frozen**, and since v4.0 the public contract
(ADR-0049); capability keeps growing on it (ADR-0056). No single runtime spans
the engines (ADR-0009): an engine joins the research path through a tested
bridge called by the code that uses it -- as a fitted model reaches the
execution path in example 73 -- or stays a library by stated choice, with an
ADR. v3.10 retired the *optional future evolution* class that
was listed here: what a future release will add is in `../ROADMAP.md` under
*Future work*, each item with its acceptance criteria (ADR-0049), and nothing in
the engine depends on any of it.

---

# Summary

AlphaLab follows a consistent engineering model across every subsystem.

```
Request

↓

Validation

↓

Manager

↓

Immutable State

↓

Events

↓

Return
```

This pattern enables predictable behavior, comprehensive testing, and long-term maintainability.

Future modules should preserve this execution model to ensure consistency across the platform.