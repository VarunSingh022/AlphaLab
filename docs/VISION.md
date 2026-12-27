# AlphaLab Vision

## Vision Statement

AlphaLab aims to become a comprehensive, open-source quantitative research and algorithmic trading platform built on modern software engineering principles.

The project combines deterministic execution, immutable state management, event-driven architecture, and modular design to provide a foundation suitable for both individual researchers and institutional teams.

Rather than being a collection of independent tools, AlphaLab is designed as a unified ecosystem where research, portfolio construction, execution, production systems, and future AI capabilities operate through a consistent architecture.

Its charter is ADR-0056: a universal, strategy-agnostic quantitative research engine for global markets, where the researcher brings the hypothesis and AlphaLab supplies a deterministic, reproducible path from data to a validated result -- growing in capability on a contract that stays stable.

---

# Mission

AlphaLab exists to make institutional-quality quantitative infrastructure accessible to everyone.

The project emphasizes

- Deterministic execution
- Immutable state
- Strong typing
- Comprehensive testing
- Modular architecture
- Reproducible research
- Long-term maintainability

Every component should follow these principles.

---

# Current State

As of **v3.0.0** the architecture is frozen; **v3.1.0** through **v3.13.0** were
additive to it, and **v4.0.0** freezes the public API on top of it (ADR-0049).
AlphaLab provides:

- **One execution path with one owner per tier.**
  `alphalab.runtime.ExecutionPipeline` owns the execution step (mark to market →
  strategy → allocation → risk → OMS → execution → portfolio → analytics) and
  `alphalab.runtime.run.RunEngine` owns the run. Four interchangeable drivers
  feed it — backtest, replay, paper and live — so all four produce the same
  orders, fills and accounting wherever the venue is the same.
- **One lifecycle path, joined to it.** `alphalab.lifecycle` takes a research
  candidate to a deployment and back, with governance on every act that changes
  what is live, and refuses a run that would serve a version the ledger does not
  name.
- **Durable, typed state.** Eleven snapshot owners, eleven schema constants, typed
  decoding that names the field it rejects, and a run that can stop in one
  process and finish byte-identically in another.
- **Real connectivity.** An RFC 6455 WebSocket client and an HTTP transport
  that opens only `http://` and `https://`, both held to one TLS policy, and a
  content-addressed artifact store — written to protocol and exercised over real
  sockets, and **not** verified against any commercial venue. A venue adapter
  and its request signing are the host application's; the HMAC-signed reference
  adapter ships with the tests.
- **Money that refuses rather than guesses.** Per-currency settlement, a
  reporting currency converted on demand with every rate recorded, and no
  default, triangulated, inverted or stale rate anywhere.
- **Research on data it can trust.** Versioned datasets with provenance (v3.1),
  the feature, factor and validation methodology (v3.2), and point-in-time
  events, alternative data, fundamentals, regimes and adaptive strategies that
  never read information before it was knowable (v3.7).
- **Portfolio and risk across many strategies.** One risk model that states its
  currency, period and definiteness; construction solved over stated
  constraints, with a certified optimum or the conflicting constraints named;
  risk budgets along five dimensions; several strategies' books kept apart in
  one portfolio and valued across currencies; cross-strategy risk on a stated
  basis; and capital allocated across strategies, markets, brokers, accounts and
  currencies in the currency each account holds (v3.8).
- **One execution contract, whichever adapter.** What a venue can do declared
  where it is true and checked before anything is sent; one table of legal
  order transitions for the OMS and the venue, with every venue report given
  exactly one meaning; execution algorithms whose children stay their parent's;
  routing decided from supplied evidence and explained; and execution measured
  against named references — with no vendor, credential or connection inside
  AlphaLab (v3.9).
- **Standalone engines** for reporting, portfolio optimization, the feature
  store, ML / deep learning / RL, options, futures, crypto, macro, cloud
  research and cluster scheduling. (The Workbench, the Strategy Studio and the
  enterprise layer moved to the host application in v3.11, ADR-0046.)

Those standalone engines share the engineering model and are deliberately not
fused into a single runtime (ADR-0009). AlphaLab is a library, not a running
application: no server, no daemon, no CLI, and zero runtime dependencies.

---

# Guiding Principles

## Deterministic by Default

The same inputs should always produce the same outputs.

---

## Immutable State

State transitions produce new immutable objects rather than modifying existing state.

---

## Event-Driven Design

Subsystems communicate through explicit domain events instead of hidden side effects.

---

## Modular Architecture

Each package owns a single business capability and exposes a stable public API.

---

## Engineering Excellence

AlphaLab prioritizes correctness, clarity, and maintainability over unnecessary complexity.

---

# Long-Term Roadmap

The engine expansion planned after v1.0.0 is delivered (v1.34.0–v2.0.0), and so
is the integration work that followed it. The three items this section listed as
remaining — wiring `replay` into the execution path, mark-to-market repricing,
and consolidating the overlapping data surfaces — were delivered in **v2.2**,
**v2.1** and **v2.3** respectively, and the entry stood unchanged until v3.0.

What comes next is set by the charter (ADR-0056), not by a list of missing
layers: capability grows toward the universal objective on a contract that stays
stable. The v4.3.0 programme was its next stage -- research validation over
real backtests, experiments that count every trial, numerical and statistical
foundations, global reference data, deeper execution realism, and machine
learning through stable interfaces -- and v4.4.0's built or decided what every
release since v2.0 had left for later. `../ROADMAP.md` keeps the boundaries, each
standing until its own ADR reopens it, and the external dependencies that are
somebody else's to supply (FX data, classification data, a vendor's request
shapes, credentials).

---

# Community

AlphaLab welcomes contributions from researchers, engineers, students, and practitioners.

The project values thoughtful design, constructive collaboration, and high engineering standards.

---

# Looking Ahead

Version 1.0.0 established AlphaLab's architectural foundation; v1.34.0–v2.0.0
populated it with standalone quantitative engines; the v2 line integrated the
execution and lifecycle paths and made their state durable; v3.0.0 froze the
result; v3.1.0 to v3.13.0 showed what the freeze permits, adding capability
inside the packages without moving a boundary; and v4.0.0 classified the
history, re-audited the engine and froze the public API.

A frozen architecture is not a finished project (ADR-0056). What it changes is the bar: a
contribution that moves an ownership boundary, a schema contract or a documented
invariant, or the public API incompatibly, now needs an ADR and a major
release, while a new standalone engine, a strategy or a benchmark follows the
ordinary workflow; a vendor adapter belongs to the application that connects to
the venue. The
principles that decide those calls — determinism, immutability, modularity,
production readiness, and refusing rather than guessing — are unchanged.