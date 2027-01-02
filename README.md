<div align="center">

# AlphaLab

### A deterministic quantitative research and execution engine for Python

**Deterministic • Immutable • Fully typed • Zero runtime dependencies**

[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)]()
[![Version](https://img.shields.io/badge/Version-4.4.0-blue)]()
[![License](https://img.shields.io/badge/License-MIT-green.svg)]()
[![Typing](https://img.shields.io/badge/MyPy-Strict-blue)]()
[![Style](https://img.shields.io/badge/Ruff-Clean-red)]()

</div>

---

# What is AlphaLab?

AlphaLab is an open-source Python **library** for building, testing and running
systematic trading strategies whose results can be trusted and reproduced. It is
an engine, not an application: there is no server, daemon, CLI or user
interface, and it declares **no runtime dependencies** -- the standard library is
the whole of it. You import the packages you need and call pure functions over
immutable state.

It exists to answer the questions that decide whether a backtest means anything:

- **Is the result reproducible?** Seeded identifiers, derived dataset versions
  and content digests mean the same bytes, configuration and seed produce the
  same run, byte for byte, in another process -- and a stopped run continued
  from its snapshot equals one that never stopped.
- **Is the accounting right?** Money is exact at each currency's minor unit,
  cash and P&L are kept per settlement currency, and nothing converts without a
  stated rate.
- **Did the research see the future?** Bars are stamped at their close,
  information carries the instant it became knowable, and fills can be taken at
  the next event rather than the one that decided them.
- **Was anything invented?** No silent default for a currency, a rate, a
  tolerance or a cleaning policy; an input the engine cannot use is refused with
  a reason, not repaired.

---

# Release Status

**Current Release:** **v4.4.0 — the engine completed: what every release since v2.0 had left for later built or decided; credit default swaps and their index, resetting swaps, notes on several names and barriers watched at every price; FX forwards valued before they settle and dealt on margin; orders filled through the displayed book, placed among recorded ones, or alternatives of which one trades; an account on margin, capital moved between strategies during a run, and a strategy told what becomes of its orders, at a venue too; instants counted in whole nanoseconds; settings kept with their types; published 2026-12-27 -- additive on the v4.3 contract**

| Metric | Status |
|---------|--------|
| Python | CPython 3.12, 3.13, 3.14 (Linux, macOS, Windows) |
| Version | 4.4.0 |
| Runtime dependencies | **None** (standard library only; Windows lacks a time-zone database, so a caller there installs `tzdata`) |
| Tests | **21,882 passing, 0 skipped, 0 warnings** on Linux and macOS under each of CPython 3.12, 3.13, 3.14; on Windows 21,881 passing and 1 skipped -- a forked child's identifiers, which cannot arise without `os.fork` |
| Static typing | **Strict mypy**, repository-wide |
| Examples | **107 / 107** |
| Release certificate | [11 / 11 checks](docs/audit/RELEASE_CERTIFICATION.md) |
| License | MIT |

---

# Milestones

| Release | What it established |
| --- | --- |
| **v1.0.0** | The foundation: immutable domain models and deterministic engine APIs; a strategy runtime with lifecycle and intents; the universal data engine; historical replay; the portfolio optimizer |
| **v2.0.0** | One canonical execution domain -- one `Side`, one `OrderRequest`, one lifecycle `Order` -- with `ExecutionPipeline` as the single spine every run takes. The v2 line built on it: backtest and replay on one step, one market-data model, one broker boundary, the strategy lifecycle, durable run state and multi-currency settlement |
| **v3.0.0** | The architecture frozen and the documentation made true. The v3 line then added data ingestion with provenance, research methodology without look-ahead, institutional backtesting, global markets and derivatives, point-in-time research, portfolio and risk construction, and the universal execution contract, and its four pre-v4 releases made the canonical path correct, complete and hardened |
| **v4.0.0** | The freeze: every deferral since v2.0 classified with evidence, the canonical path re-audited (four defects fixed), a strategy built and reproduced end to end through the public API, and the public API stable until 5.0 |

Every release is in [`CHANGELOG.md`](CHANGELOG.md); every decision in
[`docs/ADR/`](docs/ADR).

---

# What it does

| Area | Capabilities |
| --- | --- |
| Data | CSV and in-memory ingestion with schema detection, structured validation, cleaning under an explicit policy, market calendars, corporate actions, and a dataset version derived from the content; historical universes as they were known; reference-data packs; L2 and L3 depth; a columnar source in the optional `alphalab-columnar` |
| Research | Features and factors with identity and lineage, signal diagnostics, walk-forward and purged cross-validation, overfitting and multiple-testing corrections, event studies, point-in-time fundamentals and alternative data; the trial ledger, which counts every trial a search runs; validation designs and selection statistics (PBO, Reality Check, SPA) over backtests; streaming capture; econometrics; stress families and evaluation by regime |
| Strategies | A small strategy protocol, target-position and delta intents, subscriptions, slices, timers, durable strategy state, adaptive strategies that replay exactly; strategies composed from parts and built through `alphalab.lab`; trained models and reinforcement-learning policies traded as strategies |
| Execution | Market, limit, stop and auction orders with time in force; simulated fills under a stated timing and cost model, the next open among them; latency, a working remainder and packages traded all or none; algorithms (TWAP, VWAP, participation, iceberg), routing, an execution model per venue and execution analytics; venue controls delivered during a run; queue models over replayed depth, an exact place among recorded orders included; orders walked through the displayed book, and orders of which one trades; a venue contract any broker adapter can implement |
| Portfolio and risk | Exact multi-currency accounting, instrument economics (futures, options, perpetuals), corporate actions, lot relief by a stated method; pre-trade risk on the projected book; a risk model, constrained construction with a certified linear program and scenario risk, rebalancing run as a strategy across currencies, risk budgets, multi-strategy books, and capital allocated once or moved while a run goes on; accounts and FX forwards on margin |
| Machine learning | A model protocol under which a trained model is its bytes; point-in-time labels and panels; searches with every configuration counted; incremental features; reinforcement-learning episodes; adapters for scikit-learn, XGBoost, LightGBM and PyTorch, and an array backend, in the optional `alphalab-models` and `alphalab-compute`, which the core never imports |
| Reproducibility | Run snapshots and checkpoints with schema upgrades, a durable run store, a run's provenance and its schedule's binding, strategy fingerprints, reproducibility manifests, a rerun harness, each release's payloads frozen for every later build, and a release certificate |
| Asset classes | Options (Black–Scholes–Merton, an American lattice, implied volatility, SVI and SABR fits, local volatility, Heston and a seeded Monte Carlo pricer), futures and continuous contracts, crypto perpetuals, FX deals, forwards and NDFs, bonds, swaps, FRAs, floaters, inflation-linked bonds and repos, credit default swaps and their index, total return swaps, securities loans, structured notes, non-FX forwards, funds and ETFs |

What it deliberately does **not** do -- vendor adapters, credentials, market or
reference data, user accounts, a UI, a running process -- is listed with the
reason for each in [`ROADMAP.md`](ROADMAP.md).

---

# Architecture in brief

```text
dataset / live feed
      │
      ▼
mark → strategy → allocation → risk → OMS → execution → portfolio → analytics
      ▲                                                   runtime.ExecutionPipeline
      │                                                   (the step)
BacktestEngine · ReplayBacktest · TradingSession · LiveSession
      (drivers: each chooses the next record; none holds state)
```

- **The execution path** is one spine. `ExecutionPipeline` owns the step and
  `RunEngine` the run; a backtest, a replay, a paper run and a live run of one
  dataset take the same step, and produce the same orders, fills and P&L
  wherever the venue is the same.
- **The lifecycle path** (`alphalab.lifecycle`) takes a research candidate to a
  deployment and back, and refuses a run that would serve a version the
  deployment ledger does not name.
- **Standalone engines** -- futures, crypto, macro, the optimizer, reporting,
  the cluster scheduler and the rest -- are deterministic libraries that
  neither path chains together, on purpose (ADR-0009). Since v4.3 the
  lifecycle path reaches machine learning, scenario stresses and the research
  cluster, and the optimizer reaches a run only as a rebalancing strategy's
  intents.
- **The boundary.** A broker or data vendor connects through an adapter the
  host application writes against AlphaLab's contracts; AlphaLab names no
  vendor, holds no credential and opens no connection on the research path.

More: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md),
[`docs/STATE_MODEL.md`](docs/STATE_MODEL.md),
[`nowandfuture.md`](nowandfuture.md).

---

# Installation

```bash
git clone https://github.com/VarunSingh022/AlphaLab.git
cd AlphaLab
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"     # or `pip install .` for the library alone
```

AlphaLab needs only the standard library; the `[dev]` extra installs the
lint, type-check, test and build toolchain.

**Depending on AlphaLab from an application?** Install the release's wheel by a
pinned direct reference, not a checkout and not a bare name from a public index
(AlphaLab is not on PyPI): [`docs/INTEGRATION.md`](docs/INTEGRATION.md) gives
the requirement line, the tested Pythons (CPython 3.12, 3.13 and 3.14) and what the application
may rely on.

---

# Your first strategy

A strategy is a class with a hook. This one holds ten shares while the fast
average of closes is above the slow one -- an excerpt of
[`examples/70_build_a_strategy.py`](examples/70_build_a_strategy.py), which runs
it end to end on synthetic data, checks every fill against arithmetic done by
hand, refuses invalid input, and continues a stopped run byte for byte:

```python
class MovingAverageCrossover(BaseStrategy):
    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        bar = event.bar
        self._closes.append(bar.close)
        if len(self._closes) < self._slow:
            return ()
        fast = sum(self._closes[-self._fast :]) / self._fast
        slow = sum(self._closes[-self._slow :]) / self._slow
        return (
            Intent(
                strategy_id=STRATEGY_ID,
                instrument=self._asset_id,
                target=self._size if fast > slow else Decimal("0"),
                timestamp=bar.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            ),
        )
```

Started, run and read through the public API:

```python
    return start_strategy(
        create_runtime(),
        STRATEGY_ID,
        instance,
        config={},
        subscriptions={"bars"},
        at=FIRST_BAR - 1.0,
    )
```

```bash
python examples/70_build_a_strategy.py
```

[`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md) walks through every step --
ingesting data, stating capital, limits and costs, running, inspecting fills and
P&L, and reproducing the run. The other 113 examples cover one capability each
([`examples/README.md`](examples/README.md)).

---

# Documentation

| Document | What it covers |
| --- | --- |
| [`docs/RESEARCH_WITH_ALPHALAB.md`](docs/RESEARCH_WITH_ALPHALAB.md) | From an idea to a counted, assessed, exported experiment through `alphalab.lab`, without reading source: the first guide to read (v4.3) |
| [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md) | Installation, the repository, and building a first strategy |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | What is built, how the packages relate, and what each owns |
| [`docs/STATE_MODEL.md`](docs/STATE_MODEL.md) | Immutable state, snapshots, schemas and upgrades |
| [`docs/EVENT_MODEL.md`](docs/EVENT_MODEL.md) | Events and their routing |
| [`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) | Subsystem interaction |
| [`docs/ENGINEERING_GUIDELINES.md`](docs/ENGINEERING_GUIDELINES.md) | Engineering standards and the release checklist |
| [`docs/api/PUBLIC_API.md`](docs/api/PUBLIC_API.md) | The public API, its manifest and its stability policy |
| [`docs/INTEGRATION.md`](docs/INTEGRATION.md) | Depending on AlphaLab from an application: installation, versions and guarantees |
| [`docs/ADR/`](docs/ADR) | The architectural decision records |
| [`ROADMAP.md`](ROADMAP.md) | Boundaries, external dependencies, limitations and future work |
| [`nowandfuture.md`](nowandfuture.md) | The long-form reference: ownership, invariants, what must not change casually |
| [`docs/audit/`](docs/audit) | The pre-v4, v4.0 and v4.1 audits, the completion ledger, the historical inventory, the release certificate and the release runbook |
| [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md) | The v4.4.0 programme: what was asked and done, the faults found, compatibility, speed, and what was verified on which commit; its register is `docs/work/v4.4.0/PROGRAMME.md` |
| [`docs/work/v4.3.0/PROGRESS.md`](docs/work/v4.3.0/PROGRESS.md) | The v4.3.0 programme's register: every milestone, workstream, gap and decision, with its evidence and hosted results |

---

# API stability

The public API is every name a package lists in `__all__`, and every name
`alphalab.api` and the snapshot modules list in theirs -- 3,663 names, recorded
as data in [`docs/api/public_api.json`](docs/api/public_api.json) and held to the
package by a test. From v4.0 a minor release adds and corrects but does not break; an
incompatible change waits for 5.0 with an ADR and a migration, and a persisted
format moves only by a schema step that reads every older payload
([`docs/api/PUBLIC_API.md`](docs/api/PUBLIC_API.md)).

---

# Quality

Every gate below runs in CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
and can be run locally:

```bash
python -m ruff check . && python -m ruff format --check .
python -m mypy .
python -m pytest -W error
python docs/audit/scripts/certify_release.py --check
```

- The suite reports **0 skipped and 0 warnings** on Linux and macOS, enforced
  by tests that refuse a skip or an expected failure in any test module and
  import every module in a fresh interpreter with deprecation warnings as
  errors; CI runs the suite itself with `-W error`. On Windows one test skips
  on the one environment fact the suite permits: Windows has no `os.fork`, so
  a forked child's identifiers cannot arise there.
- Every example runs under `-W error`; the benchmarks run weekly.
- A defect-injection harness makes each of its mutations in turn and runs the
  tests that reach the line it changes, each survivor explained or caught by a
  new test, and a stress program measures the canonical path at scale. For 4.4
  they are `docs/audit/scripts/mutation_v4_4.py`, run by `mutation_covering.py`,
  and `docs/audit/scripts/stress_v4_4.py`, recorded in
  [`docs/work/v4.4.0/REPORT.md`](docs/work/v4.4.0/REPORT.md); the earlier
  releases' are in
  [`docs/audit/V4_1_RELEASE_AUDIT.md`](docs/audit/V4_1_RELEASE_AUDIT.md) and
  [`docs/audit/V4_RELEASE_AUDIT.md`](docs/audit/V4_RELEASE_AUDIT.md).
- Each built distribution is installed into a clean environment and exercised
  from outside the checkout (`tests/installed_smoke.py`), the consumer contract
  an application relies on included (`tests/consumer_contract.py`), on CPython
  3.12, 3.13 and 3.14 on Linux and macOS, and since v4.3 on Windows.
- Before a release is published, **Release Preflight**
  ([`.github/workflows/preflight.yml`](.github/workflows/preflight.yml)) runs
  every gate above, CodeQL and the benchmarks against the exact candidate
  commit, and keeps the artifacts it built with their SHA-256 sums
  ([`docs/ENGINEERING_GUIDELINES.md`](docs/ENGINEERING_GUIDELINES.md)).

---

# Contributing

Contributions are welcome -- see [`CONTRIBUTING.md`](CONTRIBUTING.md) and
[`docs/ENGINEERING_GUIDELINES.md`](docs/ENGINEERING_GUIDELINES.md). A change to an
ownership boundary, a schema or the public API needs an ADR; a new engine, a
strategy, an example, a test or a documentation fix follows the ordinary
workflow. Security reports: [`SECURITY.md`](SECURITY.md).

# License

MIT -- see [`LICENSE`](LICENSE).
