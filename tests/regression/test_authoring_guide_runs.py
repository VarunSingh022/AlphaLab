"""The strategy-authoring guide's code runs, in order, as one script (WS-10 items 17 and 18).

``docs/AUTHORING_STRATEGIES.md`` goes from one hook to several strategies in one
run. Its ``python`` blocks are written out as one script, as a reader writes
them, and run: each asserts what its strategy did -- a position bought at the
next bar, a typed configuration, a composed strategy holding the best-scoring
asset, a model's predictions as its signal, an ensemble's netted order
attributed by share, what each of two strategies made of what one sold the other, capital moved
between strategies, and a state kept with its types and restored from the text a saved run holds.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "AUTHORING_STRATEGIES.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def test_every_code_block_of_the_guide_runs_in_order(tmp_path: Path) -> None:
    blocks = BLOCK.findall(GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 10
    script = tmp_path / "authoring_guide.py"
    script.write_text("\n".join(blocks), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("authoring_guide", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    defined = {"BuyTheFirstRise", "Window", "staged", "predicted", "members", "Averages", "again"}
    assert defined <= set(vars(module))


def test_the_guide_is_indexed() -> None:
    index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    assert "`AUTHORING_STRATEGIES.md`" in index
