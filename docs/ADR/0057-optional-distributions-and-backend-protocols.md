# ADR-0057: Optional Distributions and Backend Protocols -- The Core Stays Dependency-Free

## Status

**Accepted** (2026-11-16). It records G0's decision D-V2, which the owner
approved on 2026-11-09 (G0 item 3: "optional dependencies; core stays
dependency-free"), as option (d) of the v4.3.0 development plan (section P):
separate optional distributions implementing core protocols. The plan needs it
before WS-09's first distribution, `alphalab-models`, which is built at M7.

It depends on ADR-0056 (the charter) and ADR-0058 (the identity of an
estimate). It reverses no accepted ADR: frozen invariant #9, zero runtime
dependencies, stands for the `alphalab` distribution.

---

# Context

**The core has no runtime dependency, and keeps none.** `alphalab`'s
`dependencies` list is empty, and the release preflight and the installed
smoke test refuse a runtime requirement in the wheel. A security review of
AlphaLab is a review of AlphaLab alone, and every module imports in a fresh
interpreter with nothing else installed.

**What the core imports, measured at drafting.** Of 655 modules, none imports
a third-party package by an import statement. Three call
`importlib.import_module`:

- two load a module the researcher names: a cloud task's function, and an
  experiment's definition in a spawned worker (ADR-0072);
- `lifecycle.environment` imports `tzdata` by name, to record the version of
  the time-zone database that the standard library's `zoneinfo` falls back to
  when the host has none.

**Research at scale needs what the core cannot hold.** Arrays and linear
algebra at speed, gradient-boosted trees, deep-learning frameworks on a GPU,
and columnar files are third-party code. Without them, research that needs
them leaves AlphaLab, and its results lose their identity.

**Two routes the plan rejected.**

- *Extras of the same distribution* (`alphalab[models]`). The adapters would
  be modules inside `alphalab` that import third-party code. That breaks the
  fresh-interpreter import test and the rule that the core suite skips
  nothing. And an extra cannot name a sibling distribution while AlphaLab is
  installed from its release's wheel rather than from an index.
- *A hard dependency* (NumPy in the core). That is a 5.0 change at the
  earliest, and is not planned.

# Decision

## 1. Optional distributions live beside the core, under `distributions/`

Each has its own `pyproject.toml`, version, test suite and CI cells. Each
depends on `alphalab >=4.3,<5` and on a tested range of its third-party
packages.

| Distribution | Holds | Built at |
| --- | --- | --- |
| `alphalab-models` | Model adapters: scikit-learn, XGBoost, LightGBM, PyTorch (ADR-0064) | M7 (models), M12 (deep learning) |
| `alphalab-compute` | NumPy and SciPy: an array backend, cross-check oracles, the screening evaluator | M11 |
| `alphalab-columnar` | pyarrow: a columnar source | M11 |
| `alphalab-reference` | Data only: reference packs (ADR-0059) | M10 |

## 2. The core declares the protocols, and never imports an implementation

- **Protocols.** The core declares what an optional capability implements:
  `Model` at M7 (ADR-0064); `ArrayBackend`, `ColumnarSource` and
  `ScreeningEvaluator` when their distributions are built.
- **AC-38.** No module of `alphalab` imports a third-party package or an
  optional distribution, by an import statement or by a name written in its
  source. An AST sweep over the package holds it, beside
  `test_documented_dependencies_are_measured.py`. A module the researcher
  names, passed at run time, is the researcher's code, not the core's.
- **`tzdata` is read, not imported.** `lifecycle.environment` finds the
  package without executing it and reads its version from the package's
  files. The recorded version is the same, and no third-party code runs.
- **The core's CI installs no optional distribution.** The core suite stays
  without skips. An optional distribution's tests live in its own suite and
  run in its own CI cells, across its version matrix.

## 3. Discovery is explicit

A researcher constructs an implementation and passes it in, as any other
object: `from alphalab_models.sklearn import SklearnModel`. There is no
entry-point scanning and no name resolved to code (AC-10; ADR-0047 removed
`plugins`). A capability that needs an optional distribution refuses, with a
message naming the distribution to install. `alphalab.lab.capabilities()`
(ADR-0068, M13) reports what this process holds.

## 4. Identity never depends on optional code

- **A model** enters a run as an artifact: its bytes, hashed and filed, and
  restored or refused by them (ADR-0064). A retrained model with other bytes is
  another model.
- **A backend's result** is cross-checked against the core's reference under a
  stated tolerance, or it mints no identity. The core's implementations stay
  the reference (plan section H).
- **Statistical libraries** -- statsmodels, arch -- are test oracles in
  `alphalab-compute`'s suite, never runtime requirements of anything.
- **GPUs** are reached only through a framework adapter (PyTorch on CUDA or
  MPS). The core holds no GPU code.

## 5. Security

Third-party code runs only when the researcher imports it. Each adapter owns
its framework's deserialisation and documents the trust it needs. The core
treats an artifact as bytes and unpickles nothing. Each distribution's
dependency pins are reviewed as the core's are.

## 6. Release

How the optional distributions are released -- as separate tagged releases or
as extra assets -- is the owner's decision D-W3. They do not change the core
release's contract: four verified assets (RQ-01 to RQ-09, ADR-0071).

# Settled at implementation (2026-11-17)

1. **AC-38's sweep.** `tests/regression/test_the_core_imports_no_third_party_package.py`
   reads every module's syntax tree.
   - Every import statement names the standard library
     (`sys.stdlib_module_names`), `alphalab` or `__future__`.
   - So does every import by a name written in the source: a literal passed
     to `importlib.import_module` or `__import__`.
   - A planted import of each kind is caught, so the sweep checks itself.
   - A name passed at run time is the researcher's module, loaded at the two
     sites `tests/regression/test_one_executor_path.py` pins.
2. **`tzdata` is located, then read.** `importlib.util.find_spec` locates the
   top-level package without importing it. The version is the string literal
   its `__init__.py` assigns to `IANA_VERSION`, parsed with `ast`: the value
   the package's attribute holds, so the recorded version is unchanged.
   `tests/unit/lifecycle/test_engine_build.py` proves the read never runs the
   package: it plants a `tzdata` whose `__init__.py` raises if executed. A
   name now becomes code in two places, not three.
3. **The layout.** `distributions/alphalab-models/` has:
   - its own `pyproject.toml`: version 0.1.0, depending on `alphalab >=4.3,<5`,
     with scikit-learn `>=1.7,<2` as the `sklearn` extra;
   - a `src` layout;
   - its own suite, and its own pytest and mypy configuration.

   The core stays the core: its pytest collects only `tests/`, its wheel
   holds only `alphalab`, its sdist lists what it carries, and its mypy
   excludes `distributions/`.
4. **A workflow of its own, not jobs in `ci.yml`.** The plan's WS-09 names
   `ci.yml`, but the release preflight reuses `ci.yml`. Cells there would put
   scikit-learn into the core's release contract, which section 6 keeps the
   core's. So `.github/workflows/optional-distributions.yml` runs each
   distribution's cells:
   - alphalab-models on CPython 3.12, 3.13 and 3.14 with the latest
     scikit-learn its range admits;
   - the lowest it declares, 1.7, on 3.12.
5. **Nothing is published.** How a distribution is released is still the
   owner's decision D-W3. This one is built and tested in place.
6. **XGBoost and LightGBM join at M7, as section 1's table has them.** Points 3
   and 4 are extended as follows.
   - `alphalab-models` gains the `xgboost` extra (`>=3.0,<4`) and the
     `lightgbm` extra (`>=4.6,<5`). Both bring scikit-learn, whose estimators
     the two adapters wrap.
   - The workflow's cells run every framework: the latest of each on CPython
     3.12, 3.13 and 3.14, and the lowest of each on 3.12. The lowest are
     scikit-learn 1.7, XGBoost 3.0 and LightGBM 4.6, the first XGBoost and
     LightGBM releases with scikit-learn's estimator tags.
   - PyTorch remains M12's (deep learning, WS-16).

# Settled at implementation (2026-12-01, M11)

7. **The array backend's protocol.** `alphalab.common.backend.ArrayBackend` is a
   `name` -- the distribution and its libraries' versions -- and the kernels the
   core's certified methods spend their time in, each stated with plain
   sequences, so the protocol holds no third-party type. The first is
   `linear_program(costs, rows, bounds, equalities, lower, upper)`: a linear
   program's optimum proposed as a `LinearProposal`, a point and one multiplier
   per row, or `None`.
8. **It proposes; the core certifies.** `solve_linear_program(..., backend=)`
   hands the program to the backend instead of the interior point and checks
   the proposal with the very certificate its own candidates must pass, on the
   same standard form: every row and bound within the feasibility tolerance,
   and the objective within the convergence tolerance of the bound the
   multipliers prove by weak duality. A verified proposal is `OPTIMAL` with the
   certificate `BACKEND`, its detail naming the backend. A proposal that does
   not verify, or none, is `NUMERICAL_FAILURE`: a backend proves nothing, and
   only the core's own method proves infeasibility. The core does not fall back
   to its own method, which at the sizes a backend is for can take hours. A
   proposal of the wrong shape is the backend's defect and raises.
9. **A backend's result mints no identity** (section 4).
   `construct(problem, *, backend=None)` gives a linear objective's program to
   the backend; every other objective refuses one. The result is a
   `BackendConstructionResult`, a `ConstructionResult` naming its backend whose
   `result_id` refuses: its weights are the backend's arithmetic on that host,
   not the core's. The problem's identity is unchanged, and the identity of its
   answer is the core's, solved without a backend.
10. **The cross-check.** `construct_cross_checked(problem, *, backend,
    tolerance)` solves both ways and returns the core's result, with its
    identity, when the backend's has the same status and, when optimal, every
    weight and the objective within `tolerance`; otherwise it raises
    `BackendDisagreementError`. A backend that reaches another point of an
    optimal face disagrees: it is not the core's answer.
11. **`alphalab-compute` 0.1.0.** `SciPyBackend` solves a linear program with
    HiGHS through `scipy.optimize.linprog`. A `>=` row is handed over negated, as
    `-a'x <= -b`, so its multiplier is the negation of SciPy's; a wrong sign
    would fail the certificate, never pass it. It depends on NumPy `>=2.0,<3`
    and SciPy `>=1.14,<2`; its `oracles` extra holds statsmodels and arch, test
    oracles only. Its suite holds:
    - the backend's certified optima to the core's own on twenty generated
      programs, and minimum-CVaR and maximum-return constructions to the core's
      through the cross-check, up to 40 assets;
    - the core's distributions and its eigensystem, singular values, Cholesky
      factor and least squares to SciPy's and NumPy's;
    - the core's augmented Dickey-Fuller, KPSS, Phillips-Perron, Engle-Granger,
      Johansen and VAR statistics to statsmodels' and arch's, to 1e-8
      relative.

    `optional-distributions.yml` runs it on CPython 3.12 to 3.14 with the latest
    libraries, and on 3.12 with the lowest it declares (NumPy 2.0, SciPy 1.14,
    statsmodels 0.14, arch 7).
12. **WS-12's budget, met through the backend** (ADR-0063 section 7). The
    problem `benchmarks/benchmark_construction_cvar.py --budget` builds --
    minimum CVaR at 0.95 over 1,000 assets and 2,520 scenarios, fully invested,
    capped at 5% -- constructed through `SciPyBackend` in 20.1 CPU seconds on
    the reference machine (arm64, CPython 3.12.4), certified `OPTIMAL` with a
    largest violation of 2.4e-15 and a gap of 6.5e-14 against tolerances of
    1e-9. About 14 of those seconds are the core's own check that the
    covariance is positive definite. The budget is judged on the reference
    machine, as ADR-0063's measurements were; CI's cells run it and report
    their figure. The answer mints no identity.

13. **Screening** (ADR-0032's B9 extended outside the core, GAP-32).
    `alphalab.research.screening` declares `ScreeningEvaluator`: scores of many
    candidate weightings of one panel of returns -- growth, mean, volatility,
    Sharpe ratio, drawdown, turnover and fees -- minting no identity, recording
    nothing and entering no run. Its accounting is stated in the module:
    weights are fractions of the wealth before a period's trades, the rest cash
    earning nothing; the book drifts with each period's returns; trading to the
    next weights pays `cost_rate` times the turnover from cash; a period
    returns `sum_j w R - cost_rate * turnover`. That is the canonical engine's
    accounting: `tests/integration/test_screening_agrees_with_the_event_path.py`
    runs a slice strategy trading three assets to a schedule of weights, with a
    proportional fee, through the canonical path, and the reference screening of
    the holdings it held reproduces the run's wealth at every instant to 1e-9 --
    GAP-32's acceptance. `ReferenceScreening`, in pure Python, is the
    reference; `cross_check_screening` holds any evaluator to it, figure by
    figure, within a stated tolerance; `validate_screening` is the check every
    evaluator makes first, so each refuses the same inputs alike. A panel and a
    candidate keep their values as tuples, and again as one row-major
    `array('d')` (`buffer`, not a field) built as they are checked, so an array
    evaluator reads them without converting each value.
14. **`NumPyScreening`** in `alphalab-compute` applies that accounting to every
    candidate and asset of a period at once, reading the buffers in place, the
    periods in turn. The reference screening workload -- WS-09's [PR], stated in
    `benchmarks/benchmark_screening.py`: 100 momentum lookbacks over 50 assets
    and 1,260 daily periods, a 5-basis-point fee -- is scored in 0.047 CPU
    seconds against the reference's 1.02 on the reference machine, 22 times,
    cross-checked to 1e-9. The ratio is judged at ten times in every CI cell:
    both are measured on the same host.

15. **The columnar source** (N11). `alphalab.data.ColumnarSource` is a
    table held column by column: a `name`, its `columns` and each column's
    `values` in row order, `None` for a missing one.
    `alphalab.api.ingest_columns(source, request)` reads it into the very table
    `ingest_rows` builds from the same values row by row --
    `RawTable.from_columns` renders each value with `str`, `None` as empty,
    names normalized as a header, line numbers as under a header -- and ingests
    it as those rows are, the request's source used as given: the same
    detection, coercion, findings, transformations and dataset version. The
    plan's identity, "equal to row ingestion", holds by construction.
    `alphalab-columnar` 0.1.0 implements it with pyarrow: `ArrowSource` over a
    `pyarrow.Table`, or a Parquet file through `ArrowSource.read_parquet`, each
    column read with `to_pylist`. Its suite holds a Parquet file -- with string
    and with typed timestamps, a null dropped and reported -- and an Arrow
    table with decimals to `ingest_rows` of the same rows: dataset, quality
    report, transformations and version. Its cells run CPython 3.12 to 3.14
    with the latest pyarrow, and 3.12 with the lowest it declares, 18.

# Settled at implementation (2026-12-13, M12)

16. **PyTorch joins `alphalab-models` at M12, as section 1's table has it.**
    `alphalab_models.torch.FeedForwardNetwork` is a network of declared layers,
    fitted deterministically on its host and captured as its parameter values
    (ADR-0069 section 5).
    - The `torch` extra declares `>=2.9,<3`: 2.9 is the first torch with
      wheels for CPython 3.12, 3.13 and 3.14.
    - The cells install torch from its own index's CPU wheels before the
      extra, so no runner pulls a GPU runtime it never uses: the latest on
      each Python, and 2.9 on 3.12.
    - The adapters' shared capture module imports scikit-learn only where
      sample weights are checked, so the torch adapter needs no scikit-learn.

# Compatibility

- None for the core: no name, signature, identity or persisted format moves.
  Since M11 the core adds names (`ArrayBackend`, `LinearProposal`,
  `BackendConstructionResult`, `BackendDisagreementError`,
  `construct_cross_checked`, in `alphalab.research` the screening names, and
  `ColumnarSource`, `RawTable.from_columns` and `alphalab.api.ingest_columns`),
  the keyword-only `backend` of `construct` and `solve_linear_program`, and
  `LinearCertificate.BACKEND`; nothing changes unless a backend is given.
- New distributions are new packages with their own versions.

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

# Consequences

- ML, deep learning, GPUs and columnar files become usable from AlphaLab
  research, with identity, while the core stays auditable alone.
- Each distribution carries the cost of its own CI matrix and pins.
