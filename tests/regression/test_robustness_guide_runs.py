"""The robustness guide's code runs, in order, as one script (WS-18 item 17, WS-20).

``docs/ROBUSTNESS.md`` shows path stresses, their application and
regime-conditioned evaluation as code, and code in a guide is worth only as
much as its being the library's current API. Its ``python`` blocks run here in
the order the guide gives them, in one namespace. Each block asserts what it
computed: the stressed dataset's name, the gap and the break on a path, a
regime report's figures, and an estimated fit's labels.
"""

from __future__ import annotations

import re
from pathlib import Path

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "ROBUSTNESS.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def test_every_code_block_of_the_guide_runs_in_order() -> None:
    blocks = BLOCK.findall(GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 4
    namespace: dict[str, object] = {"__name__": "robustness_guide"}
    for index, block in enumerate(blocks, start=1):
        exec(compile(block, f"{GUIDE.name}, block {index}", "exec"), namespace)
    assert {"crash", "shocked", "report", "fit", "seen"} <= set(namespace)


def test_the_guides_are_indexed() -> None:
    index = (GUIDE.parent / "README.md").read_text(encoding="utf-8")
    assert "`ROBUSTNESS.md`" in index
    assert "`REINFORCEMENT_AND_DEEP_LEARNING.md`" in index
    assert "`DISTRIBUTED.md`" in index
