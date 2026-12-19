"""The factor-research guide's code runs, in order, as one script (WS-25).

``docs/FACTOR_RESEARCH.md`` gives the factor library's recipes as code rather
than as a catalogue, and code in a guide is worth only as much as its being the
library's current API. Its ``python`` blocks are run here in the order the
guide gives them, in one namespace, as the guide says they run. Each block
asserts what it computed: the first instant a recipe can be computed at, the
premium the study finds, a loading read back, an incremental value equal to the
batch's.
"""

from __future__ import annotations

import re
from pathlib import Path

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "FACTOR_RESEARCH.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def test_every_code_block_of_the_guide_runs_in_order() -> None:
    blocks = BLOCK.findall(GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 9
    namespace: dict[str, object] = {"__name__": "factor_research_guide"}
    for index, block in enumerate(blocks, start=1):
        exec(compile(block, f"{GUIDE.name}, block {index}", "exec"), namespace)
    assert {"data", "momentum", "sorts", "priced", "loadings", "evaluator", "panels"} <= set(
        namespace
    )


def test_the_guide_is_indexed() -> None:
    index = (GUIDE.parent / "README.md").read_text(encoding="utf-8")
    assert "`FACTOR_RESEARCH.md`" in index
