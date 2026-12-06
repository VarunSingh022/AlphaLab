"""The execution pipeline's source, wherever its code lives (v4.3, GAP-34).

:mod:`alphalab.runtime.execution_pipeline` keeps the step and imports its helpers
and public types from the internal modules under ``alphalab.runtime._pipeline``.
A check that reads the pipeline's source -- what it imports, what it calls and
what it must never call -- reads every one of them, so that no code moved there
escapes it.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import pkgutil
from types import ModuleType


def pipeline_modules() -> tuple[ModuleType, ...]:
    """The pipeline module, then each of its internal modules by name."""

    from alphalab.runtime import _pipeline, execution_pipeline

    internal = tuple(
        importlib.import_module(f"{_pipeline.__name__}.{info.name}")
        for info in sorted(pkgutil.iter_modules(_pipeline.__path__), key=lambda found: found.name)
    )
    assert internal, "the pipeline's internal modules were not found"
    return (execution_pipeline, *internal)


def pipeline_source() -> str:
    """Every line of the pipeline's code, the pipeline module first."""

    return "\n".join(inspect.getsource(module) for module in pipeline_modules())


def pipeline_code() -> str:
    """:func:`pipeline_source` without its import statements.

    What a count of calls or reads is taken over: an import names a module, and
    each internal module repeats the imports it needs, so a module path that
    happens to hold the text being counted is not counted once per module.
    """

    kept: list[str] = []
    for module in pipeline_modules():
        source = inspect.getsource(module)
        lines = source.splitlines()
        skip: set[int] = set()
        for node in ast.parse(source).body:
            if isinstance(node, ast.Import | ast.ImportFrom):
                skip.update(range(node.lineno - 1, node.end_lineno or node.lineno))
        kept.extend(line for index, line in enumerate(lines) if index not in skip)
    return "\n".join(kept)
