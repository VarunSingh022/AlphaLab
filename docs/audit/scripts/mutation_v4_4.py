"""v4.4.0's mutation catalogue: v4.3's, its patterns kept current, and v4.4's own series.

Usage, from the repository root (as every catalogue before it)::

    python docs/audit/scripts/mutation_v4_4.py --check .     # every pattern applies exactly once
    python docs/audit/scripts/mutation_v4_4.py .             # run the series

v4.3's catalogue (``mutation_v4_3.py``) carries every series since v3.12. Four
of its patterns no longer match the code v4.4 changed, and are re-targeted
here as the same defect in today's code (``RETARGETED``), as v4.3 re-targeted
v4.1's:

* **M09** (v3.12, "sample variance divides by n"): NUM-019 squares by
  multiplication, so the variance's line changed.
* **EC07** (M6, "Johansen's trace leaves out the eigenvalue its null sets to
  zero"): FUT-053 scales the statistic by ``scale``, ``T`` without a
  correction.
* **EC24** and **EC25** (M6, a structural zero made free; EM stopping early):
  FUT-052's multivariate model shares the univariate lines, so each pattern
  is anchored on the univariate model's own context.
* **MA59**, **MA75** and **MA76** (M10's rates): ADR-0080 discounts and books
  each coupon on the day it pays, ``period.pays``, its end unless lagged.
* **C04** (v4.1, release validation proceeding when the tag is another
  commit): REL-V43-1 splits the commit check, the tag and the checkout held to
  each other always and the event's commit only for a release event.

v4.4's own series (``V44``) holds one mutation per rule the programme added,
each named for the defect it would be.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


V43 = _load("mutation_v4_3", Path(__file__).with_name("mutation_v4_3.py"))
Mutation: Any = V43.Mutation

_STATISTICS = "alphalab/common/statistics.py"
_COINTEGRATION = "alphalab/econometrics/cointegration.py"
_REGIMES = "alphalab/econometrics/regimes.py"
_RATES_PRICING = "alphalab/rates/pricing.py"
_RATES_PAYMENTS = "alphalab/backtesting/rates_payments.py"

#: v4.3's mutations whose patterns v4.4 moved: the same defect, now.
RETARGETED: dict[str, Any] = {
    "M09": Mutation(
        "M09",
        "sample variance divides by n",
        _STATISTICS,
        "variance = sum([d * d for d in [value - average for value in values]])"
        " / (len(values) - 1)",
        "variance = sum([d * d for d in [value - average for value in values]]) / len(values)",
    ),
    "EC07": Mutation(
        "EC07",
        "Johansen's trace leaves out the eigenvalue its null sets to zero",
        _COINTEGRATION,
        "        trace = _statistic(scale, logs[rank:])\n",
        "        trace = _statistic(scale, logs[rank + 1 :])\n",
    ),
    "EC24": Mutation(
        "EC24",
        "a structural zero is a free coordinate",
        _REGIMES,
        "    width = len(model.scales)\n"
        "    transition = parameters.transition\n"
        "    references = [max(range(states), key=row.__getitem__) for row in transition]\n"
        "    free = [\n"
        "        (j, k)\n"
        "        for j in range(states)\n"
        "        for k in range(states)\n"
        "        if k != references[j] and transition[j][k] > 0.0\n",
        "    width = len(model.scales)\n"
        "    transition = parameters.transition\n"
        "    references = [max(range(states), key=row.__getitem__) for row in transition]\n"
        "    free = [\n"
        "        (j, k)\n"
        "        for j in range(states)\n"
        "        for k in range(states)\n"
        "        if k != references[j]\n",
    ),
    "EC25": Mutation(
        "EC25",
        "EM stops at a change a thousand times its tolerance",
        _REGIMES,
        "        if change <= tolerance:\n            report = ConvergenceReport(\n",
        "        if change <= 1e3 * tolerance:\n            report = ConvergenceReport(\n",
    ),
    "C04": Mutation(
        "C04",
        "release validation proceeds when the tag is another commit",
        ".github/workflows/release.yml",
        '          if [ "${tagged}" != "${head}" ]; then\n',
        "          if false; then\n",
    ),
    "MA59": Mutation(
        "MA59",
        "a fixed coupon is discounted from its period's start",
        _RATES_PRICING,
        "        weight = float(fixed.notional) * period.accrual * discount.disco"
        "unt(period.pays)\n",
        "        weight = float(fixed.notional) * period.accrual * discount.disco"
        "unt(period.start)\n",
    ),
    "MA75": Mutation(
        "MA75",
        "a swap's floating coupon is received",
        _RATES_PAYMENTS,
        '            add(period.pays, "floating", -amount if isinstance(terms, Swa'
        "pTerms) else amount)\n",
        '            add(period.pays, "floating", amount)\n',
    ),
    "MA76": Mutation(
        "MA76",
        "a linker's coupon is not indexed",
        _RATES_PAYMENTS,
        '            add(period.pays, "indexed", ctx.multiply(real, ratio))\n',
        '            add(period.pays, "indexed", real)\n',
    ),
}

#: v4.4's own mutations, one per rule the programme added (filled as each
#: workstream's series is written).
V44: tuple[Any, ...] = ()

MUTATIONS: tuple[Any, ...] = (
    tuple(RETARGETED.get(mutation.ident, mutation) for mutation in V43.MUTATIONS) + V44
)


def main(argv: Sequence[str] | None = None) -> int:
    """v4.1's runner over this table."""

    runner = V43.V41
    vars(runner.V40)["MUTATIONS"] = MUTATIONS
    vars(runner)["MUTATIONS"] = MUTATIONS
    vars(runner.V40)["__doc__"] = __doc__
    result: int = runner.V40.main(argv)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
