"""The microstructure guide's code runs, in order, as one script (WS-17 item 17; GAP-52).

``docs/MICROSTRUCTURE.md`` shows depth records, the book they build, a depth
table read through its declared columns, one stamped in nanoseconds, a strategy
reading the book, the queue
models over depth, the recipes for pegged, trailing and contingent orders that
AlphaLab keeps as strategy logic (GAP-52), an order that walks the book and a
place in the queue kept order by order. Its ``python`` blocks run here in
the order the guide gives them, in one namespace, and each asserts what it
computed -- so every recipe the guide documents is held by this test.
"""

from __future__ import annotations

import re
from pathlib import Path

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "MICROSTRUCTURE.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def test_every_code_block_of_the_guide_runs_in_order() -> None:
    blocks = BLOCK.findall(GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 10
    namespace: dict[str, object] = {"__name__": "microstructure_guide"}
    for index, block in enumerate(blocks, start=1):
        exec(compile(block, f"{GUIDE.name}, block {index}", "exec"), namespace)
    # The recipes ran and held what they claim (GAP-52).
    assert {"peg", "pegged", "trail", "trailed", "bracket", "bracketed"} <= set(namespace)
    assert {"walked", "twice"} <= set(namespace)  # so did the walk (ADR-0086)
    assert "queued" in namespace  # and the queue kept by order (ADR-0087)
    assert "exact" in namespace  # and the table read to the nanosecond (ADR-0092)


def test_the_guide_is_indexed_and_names_what_it_leaves_out() -> None:
    index = (GUIDE.parent / "README.md").read_text(encoding="utf-8")
    assert "`MICROSTRUCTURE.md`" in index
    text = GUIDE.read_text(encoding="utf-8")
    for named in ("GAP-52", "ADR-0070", "ADR-0092", "WS-26"):
        assert named in text, named
