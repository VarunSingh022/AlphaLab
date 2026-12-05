# alphalab-compute

NumPy and SciPy behind AlphaLab's array backend (ADR-0057). The core,
`alphalab`, computes every result itself in pure Python, with arithmetic chosen
so the same input gives the same bits on every host; its methods are the
reference. This distribution implements the core's protocols with array
libraries for the sizes where that is too slow.

The core has no runtime dependency and never imports this distribution
(AC-38). You import what it offers and pass it in, as any other object.

| What | Implements | Does |
| --- | --- | --- |
| `alphalab_compute.SciPyBackend` | `alphalab.common.ArrayBackend` | Solves a linear program with HiGHS and proposes its optimum, with a multiplier per row |

## The rules

- **It proposes; the core certifies.** A proposal is checked by the certificate
  the core's own method must pass: every row and bound met within the
  feasibility tolerance, and the objective within the convergence tolerance of
  the bound its multipliers prove by weak duality. One the certificate does not
  verify is not an answer.
- **Its results mint no identity.** Its arithmetic is HiGHS's and NumPy's on
  this host, not the core's. A construction computed through it is a
  `BackendConstructionResult`, which names the backend and refuses a
  `result_id`. The identity of an answer is the core's, solved without a
  backend.
- **Cross-check it on your own problems.** `construct_cross_checked` solves a
  problem both ways and returns the core's answer, with its identity, only when
  the backend's agrees within the tolerance you state.

## Install

AlphaLab is installed from its release's wheel, not from an index. Install the
core first, then this distribution beside it:

```bash
pip install "alphalab @ https://github.com/VarunSingh022/AlphaLab/releases/download/v4.3.0/alphalab-4.3.0-py3-none-any.whl"
pip install alphalab-compute
```

From a checkout, install both in editable mode:

```bash
pip install -e . -e "distributions/alphalab-compute[dev]"
```

## Use

```python
from alphalab.portfolio_optimizer import construct, construct_cross_checked
from alphalab_compute import SciPyBackend

backend = SciPyBackend()
fast = construct(problem, backend=backend)  # certified; mints no identity
checked = construct_cross_checked(problem, backend=backend, tolerance=1e-7)  # the core's answer
```

Only a linear objective takes a backend: minimum CVaR, maximum return, and a
linear objective of the protocol. A minimum-CVaR construction over 1,000 assets
and 2,520 scenarios -- WS-12's budget -- takes seconds through it, where the
core's own linear program takes hours.

## Versions

NumPy `>=2.0,<3` and SciPy `>=1.14,<2`, on CPython 3.12 to 3.14. The suite runs
on the latest of each on every supported Python, and on the lowest on 3.12.
