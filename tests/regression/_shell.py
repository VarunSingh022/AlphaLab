"""The shell a workflow's ``shell: bash`` steps run under, for tests that run them (v4.3).

On Windows a bare ``"bash"`` handed to :mod:`subprocess` is looked up by
``CreateProcess``, which searches the system directory before ``PATH`` and finds
WSL's launcher there -- a hosted runner has no Linux distribution installed, so
nothing runs. :func:`shutil.which` reads ``PATH`` in order and finds Git for
Windows' bash, the one the runner's bash steps use. Elsewhere it finds the
bash a bare name would have.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def bash() -> str:
    """The path of the first ``bash`` on ``PATH``."""

    found = shutil.which("bash")
    assert found is not None, "no bash on PATH: the workflow steps these tests run need one"
    return found


def python_shim(directory: Path) -> Path:
    """A ``python`` in ``directory`` that runs this interpreter, for a step that calls ``python``.

    A script rather than a link: Windows lets only an elevated process make a
    link, and a link to a virtual environment's ``python`` starts the base
    interpreter, outside that environment.
    """

    shim = directory / "python"
    if not shim.exists():
        shim.write_text(
            f"#!/bin/sh\nexec '{Path(sys.executable).as_posix()}' \"$@\"\n",
            encoding="utf-8",
            newline="\n",
        )
        shim.chmod(0o755)
    return shim
