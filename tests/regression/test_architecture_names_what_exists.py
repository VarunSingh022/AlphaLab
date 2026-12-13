"""ARCHITECTURE's diagrams name only what exists, and its layout names every package.

The document's footer says both of its halves "name only packages that exist".
Its target half drew the Workbench, Strategy Studio and a cloud runtime as the
layers above the library long after v3.11 removed them to the application
(ADR-0046) -- a recurrence, since v3.0's truth freeze and v3.13's DOC-008 had
each corrected the class (plan GAP-30, CON-A13). And its source layout, the
list a reader takes as the package set, had lost five packages (CON-A9). These
tests hold both, so neither drifts again: prose may tell the history of a
removed package, but no diagram draws one, and no package is missing from the
layout.

The list of standalone engines -- the packages reached by neither wired path --
is measured too. It carried ``options``, which the execution path has always
read (CON-A3), and five packages that v4.3's own edges brought onto the
lifecycle path. A claim in a document decays the moment somebody changes an
import, so the import graph is read here and both documents that state the list
are held to it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHITECTURE = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")

#: Names of what left the library: v2.17 (ADR-0034), v3.10 (ADR-0045), v3.11
#: (ADR-0046) and v3.12 (ADR-0047) -- and a hosted cloud, which never was.
REMOVED = (
    "Workbench",
    "Studio",
    "Cloud Runtime",
    "AlphaLab Cloud",
    "Cloud API",
    "enterprise/",
    "feed/",
    "live/",
    "plugins/",
    "kernel/",
    "production/",
    "integrations/",
)


def _fences() -> list[str]:
    return re.findall(r"^```[a-z]*\n(.*?)^```", ARCHITECTURE, re.MULTILINE | re.DOTALL)


def test_no_diagram_draws_a_package_that_left_the_library() -> None:
    drawn = [
        (name, line.strip())
        for fence in _fences()
        for line in fence.splitlines()
        for name in REMOVED
        if name in line
    ]
    assert len(_fences()) > 100
    assert drawn == []


def test_the_source_layout_names_every_package() -> None:
    layout = ARCHITECTURE[ARCHITECTURE.index("# Source Code") :].split("```")[3]
    listed = set(re.findall(r"\b([a-z_]+)/", layout))
    packages = {
        path.name for path in (ROOT / "alphalab").iterdir() if (path / "__init__.py").is_file()
    }

    assert packages - listed == set()
    assert listed - packages == {"alphalab"}
    assert "api.py" in layout


def _edges() -> dict[str, set[str]]:
    """Package-level imports: ``alphalab.<a>`` imports ``alphalab.<b>``, anywhere in its code."""

    edges: dict[str, set[str]] = {}
    for path in (ROOT / "alphalab").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(ROOT / "alphalab")
        package = relative.parts[0] if len(relative.parts) > 1 else relative.stem
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            for module in modules:
                parts = module.split(".")
                if parts[0] == "alphalab" and len(parts) > 1 and parts[1] != package:
                    edges.setdefault(package, set()).add(parts[1])
    return edges


def _reached(root: str, edges: dict[str, set[str]]) -> set[str]:
    seen, stack = {root}, [root]
    while stack:
        for target in edges.get(stack.pop(), ()):
            if target not in seen:
                seen.add(target)
                stack.append(target)
    return seen


#: Reached by neither path and not standalone engines: the composition tops,
#: and the strategy library a run reaches as a strategy (ADR-0063).
_NOT_ENGINES = frozenset({"api", "lab", "rebalancing"})


def test_the_standalone_engines_are_the_packages_neither_path_reaches() -> None:
    edges = _edges()
    packages = {
        path.name for path in (ROOT / "alphalab").iterdir() if (path / "__init__.py").is_file()
    } | {"api"}
    engines = packages - _reached("runtime", edges) - _reached("lifecycle", edges) - _NOT_ENGINES
    statements = {
        "docs/ARCHITECTURE.md": ARCHITECTURE.split("reached by\n**neither** wired path:")[1],
        "nowandfuture.md": (ROOT / "nowandfuture.md")
        .read_text(encoding="utf-8")
        .split("## Standalone engines — reached by neither path\n\n")[1],
    }

    assert len(engines) >= 9
    for document, after in statements.items():
        listed = set(re.findall(r"`([a-z_]+)`", after[: after.index(".")]))
        assert listed == engines, (document, sorted(listed ^ engines))
