# Native-compilation spike (experimental, never merged)

**Concluded 2026-12-06.** The owner retained the pure-Python architecture:

- no mypyc or Cython in production;
- no platform wheels;
- the release model is unchanged.

M11's target became 1.50x a path, and the 2.00x objective moved to v4.4.0.
This branch stays isolated as engineering evidence. See
[EVALUATION.md](EVALUATION.md) for what was measured.

Owner's authorization of 2026-12-06: a bounded prototype compiling the persistent
containers and one engine (the OMS) natively, to measure whether native
compilation can reach WS-15's 2x on the four run paths. Not a migration: no
production dependency, release artifact, supported distribution or public API
changes, nothing merged into `work/v4.3.0-development`, nothing compiled
published.

What the branch changes, against `c6b16a4`:

- `alphalab/common/persistent_map.py`, `append_log.py`: `PersistentMap`,
  `PersistentSet`, `AppendOnlyLog` and `_Store` made mypyc-native. A native class
  cannot inherit an ABC, so each implements `Mapping` / `Set` / `Sequence`'s
  mixin methods itself and is registered with the ABC; `__reduce__` rebuilds
  each for pickle; `__bool__` is explicit (mypyc's truthiness ignores `__len__`).
- `alphalab/oms/order.py`, `book.py`, `state.py`: `Order`, `OrderBook`,
  `OMSState` native frozen dataclasses -- no `slot_init` (TD-132) or `clonable`
  (TD-126), which need an interpreted class; `__reduce__` for pickle.
- `alphalab/oms/engine.py`, `validation.py`: compiled as they are.
- `spike/measure_trees.py`, `.github/workflows/spike-native.yml`: the
  measurement, locally and on hosted Linux.
- `spike/identity_check.py`: the four paths' identities and outcome digests
  for one tree, every identifier seeded, to compare native with pure.

Build locally: `~/Library/Caches/alphalab-m11/spike-build.sh py312|py313|py314
<modules>` (Xcode's toolchain; the `.so` files are ignored by git).
