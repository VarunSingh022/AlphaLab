"""The "Research with AlphaLab" guide's code runs, in order, as one script (WS-19, WS-20).

``docs/RESEARCH_WITH_ALPHALAB.md`` takes a new researcher from install to a
counted, assessed, exported experiment through ``alphalab.lab``. Its
``python`` blocks run here in the order the guide gives them, in one
namespace, so the guide is the library's current API. Each block asserts what
it produced: the data, the session, the four trials counted and resumed, the
assessment over the family, the lockbox read once, and an export's identity in
every form.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "RESEARCH_WITH_ALPHALAB.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def test_every_code_block_of_the_guide_runs_in_order(tmp_path: Path) -> None:
    blocks = BLOCK.findall(GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 12
    # One script, as a reader writes it: a file, so ``lab.fingerprint`` reads the
    # idea's source, imported as a module of its own.
    script = tmp_path / "research_guide.py"
    script.write_text("\n".join(blocks), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("research_guide", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    names = set(vars(module))
    assert {"session", "experiment", "record", "assessment", "held_back", "markdown"} <= names


def test_the_guide_is_the_first_document_after_the_readme() -> None:
    index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    rows = [line for line in index.split("\n") if line.startswith("| `") and ".md` |" in line]
    assert rows[0].startswith("| `RESEARCH_WITH_ALPHALAB.md` |")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/RESEARCH_WITH_ALPHALAB.md" in readme
