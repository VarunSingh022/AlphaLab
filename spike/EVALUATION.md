# Native-compilation spike: evaluation (engineering evidence, never merged)

Branch `spike/native-compilation`. It branched from the development branch at
`c6b16a4` and its measured state is `391d6f3`. The owner authorized it on
2026-12-06 as a bounded prototype: compile the persistent containers and one
engine (the OMS) natively and measure whether native compilation could carry
WS-15 to 2.00x on the four run paths.

The owner decided the outcome on 2026-12-06:

- AlphaLab stays pure Python. mypyc and Cython are not adopted for production,
  and there are no platform-specific wheels.
- The distribution and release model are unchanged, with zero mandatory
  runtime dependencies.
- This branch is kept as evidence and is never merged.
- M11's required target becomes 1.50x on each path.
- The 2.00x objective moves to v4.4.0.

This report preserves what was measured.

## 1. What was compiled

| Module | Port needed for mypyc |
| --- | --- |
| `alphalab/common/persistent_map.py` (`PersistentMap`, `PersistentSet`, `_Store`) | A native class cannot inherit an ABC: each implements `Mapping` / `Set`'s mixin methods itself and is registered with the ABC. `Cls.__new__(Cls)` (an internal compiler error) becomes the class named. `__reduce__` rebuilds each for pickle and copy. `__bool__` is explicit: compiled truthiness ignores `__len__`, and the suite caught an empty working set kept in the OMS index without it. |
| `alphalab/common/append_log.py` (`AppendOnlyLog`) | Same as the persistent map: `Sequence`'s mixins, ABC registration, `__reduce__` and `__bool__`. |
| `alphalab/oms/order.py`, `book.py`, `state.py` (`Order`, `OrderBook`, `OMSState`) | Native frozen dataclasses with `__reduce__`. They drop `slot_init` (TD-132) and `clonable` (TD-126), which need an interpreted class (a generated `__init__`, a `__dict__`). |
| `alphalab/oms/engine.py`, `validation.py` | Compiled as written. |

Toolchain: mypy/mypyc 2.4.1 on the hosted runners (`.github/workflows/spike-native.yml`).

On the reference Mac two linkers failed with `tapi error: unknown
architecture`:

- Anaconda's `compiler_compat` ld;
- the Command Line Tools' ld, which is older than the macOS 27 SDK.

Builds there need Xcode's toolchain: `DEVELOPER_DIR`, `CC`/`LDSHARED` set to
Xcode's clang, and `SDKROOT` set to MacOSX26.4.sdk. `pyproject.toml` must be
moved aside for an in-place build.

Cython was evaluated first, on a scratch copy at `1ddbe2a`:

- Cython 3.3.2 cannot parse PEP 695. Downgrading 70 generic definitions in 35
  files made every module import.
- Compiling the containers as written, without typed `cdef` classes, was no
  faster under 3.12. Measured per operation:
  - `map.set` of a new key: 336 to 377 ns;
  - `set.add`: 545 to 605 ns;
  - `log.append`: 198 to 183 ns.
- CPython's specialising interpreter matches Cython's generic C-API calls.
  Cython would help only after a rewrite into typed `cdef` classes.

## 2. Correctness

**Identities.** `spike/identity_check.py` runs each path with every identifier
seeded, so that a run reproduces in any process. For the native and the pure
tree, under CPython 3.12, 3.13 and 3.14 on the reference Mac, it compares:

- the canonical `result_id` of the backtest, replay and marks runs;
- digests of the pipeline's OMS events, portfolio events, fills, trade records
  and snapshots.

Within each interpreter, native and pure agree on every value. The only
differing field is `native`. Each tree's output is also the same under all
three interpreters. Two of the values:

- backtest `result_id`: `7093151c...d0c636`;
- marks `result_id`: `a47148c3...444188`.

**Suite.** The full suite ran against the final native build in two places:

- hosted Linux, run 47677375883 at `391d6f3`, jobs 146170209976 (3.12),
  146170209948 (3.13) and 146170209820 (3.14);
- the reference Mac under 3.14.

Each run: 15,965 passed and the same 14 failed.

An earlier local run under 3.12, before `__bool__` was made explicit, failed
`test_prf006_fast_paths.py::test_a_transition_that_keeps_an_order_working_leaves_the_index_untouched`.
Compiled truthiness had kept an empty working set in the OMS index. That run
is why the port carries `__bool__`.

All 14 final failures come from the structure of a native build, not from
what the engine computes:

| Tests | Why they fail |
| --- | --- |
| `test_public_api_manifest.py` (4) | A native class's introspected signature has no annotations, so the manifest reads the exports as rebound. |
| `test_release_certification.py` (2) | The certificate's API check reads the same rebinding, and the source digest differs from the committed certificate. |
| `test_release_correspondence.py` (2) | The spike's environments did not install the `build` package (they installed mypy, setuptools and pytest, not the dev extras). These are not evidence either way: a native release would in any case need a different set of artifacts (section 4). |
| `test_release_gates_are_wired.py` (1) | The spike workflow's own `continue-on-error` on its suite step. |
| `test_spine_slot_init_td132.py` (3) | `Order` and `OrderBook` cannot carry TD-132's generated `__init__`. |
| `test_spine_states_cloned_td126.py` (2) | A native `OMSState` has no `__dict__` to clone through (TD-126). |

No determinism, parity, identity, numerical, persistence, replay or stress
test failed.

## 3. Performance

**Method.** `spike/measure_trees.py` follows `benchmark_spine_set.side_by_side`:

- each tree is timed in a fresh interpreter on the same runner;
- every tree runs the same workload code, the first tree's `benchmarks/`;
- three rounds are run, with the order rotating;
- each path keeps its fastest round.

**Hosted Linux, run 47677375883.** Microseconds per record, fastest of 3:

| CPython | Path | native (391d6f3) | pure (c6b16a4) | start (892470b) | native over pure | native over start | pure over start |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3.12.16 | pipeline | 252.3 | 264.5 | 401.8 | 1.048x | 1.592x | 1.519x |
| | backtest | 269.3 | 287.7 | 414.8 | 1.068x | 1.541x | 1.442x |
| | replay | 278.9 | 297.4 | 432.1 | 1.066x | 1.549x | 1.453x |
| | marks | 68.3 | 74.5 | 121.1 | 1.090x | 1.774x | 1.627x |
| | digest | 41.3 | 45.0 | 94.6 | 1.089x | 2.289x | 2.102x |
| 3.13.18 | pipeline | 365.6 | 357.1 | 553.8 | 0.977x | 1.515x | 1.551x |
| | backtest | 384.1 | 381.4 | 576.0 | 0.993x | 1.499x | 1.510x |
| | replay | 400.4 | 395.2 | 597.9 | 0.987x | 1.493x | 1.513x |
| | marks | 91.4 | 92.4 | 160.6 | 1.011x | 1.757x | 1.738x |
| | digest | 58.4 | 59.3 | 135.7 | 1.014x | 2.321x | 2.290x |
| 3.14.10 | pipeline | 262.5 | 267.4 | 383.9 | 1.019x | 1.462x | 1.435x |
| | backtest | 276.4 | 285.8 | 403.3 | 1.034x | 1.459x | 1.411x |
| | replay | 286.1 | 296.5 | 411.2 | 1.036x | 1.437x | 1.387x |
| | marks | 71.8 | 73.8 | 114.3 | 1.027x | 1.592x | 1.550x |
| | digest | 38.8 | 40.6 | 105.3 | 1.045x | 2.710x | 2.594x |

**Reference Mac, CPython 3.14.10.** Native over pure:

- pipeline 1.034x;
- backtest 1.035x;
- replay 1.035x;
- marks 1.031x;
- digest 1.078x.

These come from the local log's microseconds a record (native, pure and start
in turn):

- pipeline 194.6, 201.2, 303.0;
- backtest 205.3, 212.5, 291.2;
- replay 211.8, 219.2, 295.1;
- marks 52.4, 54.0, 82.1;
- digest 32.2, 34.7, 84.7.

Local figures are a cross-check only; the authoritative cells are hosted.

**Reading.**

- Compiling the containers and the OMS saved 4.8% to 9.0% a path under 3.12,
  1.9% to 4.5% under 3.14, and nothing under 3.13: native was 0.7% to 2.3%
  slower on three paths there, within the runner's noise.
- No cell came near 2.00x over the M11 start. The best was marks at 1.774x
  under 3.12, and the run paths reached 1.44x to 1.59x.
- The compiled share of a record's time is small. The remainder is interpreted
  orchestration across the runtime, portfolio, risk, allocation and execution
  layers. Reaching 2.00x natively would mean compiling most of the spine.

## 4. Compatibility and packaging costs

**Language.**

- Cython cannot parse PEP 695 generics or type aliases (52 generic definitions
  in 21 modules, and aliases in 15).
- A mypyc native class:
  - cannot inherit an ABC;
  - cannot be built with `Cls.__new__(Cls)`;
  - has no `__dict__`;
  - cannot take a replaced `__init__`;
  - needs explicit `__bool__` and `__reduce__`.
- TD-126's clone through `__dict__` and TD-132's generated initializers cannot
  apply to native classes. Each optimization would need a second, native
  implementation.

**Tests and mutations.**

- Tests that monkeypatch module internals do not reach compiled code.
- The mutation tables edit `.py` sources: 763 mutants for v4.3 alone. Each
  would need a rebuild, or mutation coverage would apply to the pure build
  only.

**API.** Introspected signatures of the compiled exports change, which moves
`docs/api/public_api.json`.

**Release.**

- One `py3-none-any` wheel becomes about 15 platform wheels (OS x architecture
  x 3.12/3.13/3.14), plus a pure fallback and the sdist.
- v4.3.0's four release assets and their guards RQ-01 to RQ-09 would change.
- An immutable release would have to attach every wheel in its draft.

**Build.**

- A pinned mypyc and a C toolchain become build dependencies on every
  platform.
- Byte-for-byte reproducible artifacts would also depend on compiler versions
  and embedded paths.
- The runtime would stay dependency-free.

**CI.** CI would build and test both the native and the pure trees, and check
that their identities are equal on every platform.

**Audit.** Binary artifacts are harder to review than the pure wheel.

## 5. Conclusion

Native compilation of the containers and the OMS keeps every identity. It buys
0% to 9% a path depending on the interpreter. Its costs fall on the release
model, the mutation discipline and two of M11's own optimizations.

The owner retained the pure-Python architecture on 2026-12-06:

- M11 completes against 1.50x a path in pure Python;
- the 2.00x objective and the native alternatives evaluated here are recorded
  for v4.4.0;
- this branch stays isolated, as evidence.

Raw logs (local only, not committed) are in
`~/Library/Caches/alphalab-m11/spike-logs`:

- build logs;
- suite logs;
- the hosted job logs;
- the identity JSON per interpreter and tree.
