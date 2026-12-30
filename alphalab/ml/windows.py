"""Rows that are windows: what a model that reads a sequence is given (v4.5, ADR-0115).

A recurrent model reads the same measures at each of a number of steps, and a
:class:`~alphalab.ml.protocol.FeatureMatrix` is rows of named values. A window is a row of all of
them, oldest step first, each named by its measure and how many steps ago it was: ``ret@2``,
``vol@2``, ``ret@1``, ``vol@1``, ``ret@0``, ``vol@0``. So a model is handed the steps in the order
it was trained on, or refuses.

:class:`~alphalab.ml.strategy.ModelSignal` names what it trades on the same way (its ``steps``).
"""

from __future__ import annotations

from collections.abc import Sequence

from alphalab.ml.exceptions import MLInputError
from alphalab.ml.protocol import FeatureMatrix

__all__ = ["window_names", "windowed"]


def _steps(steps: object) -> int:
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise MLInputError(f"A window is a positive number of steps, got {steps!r}.")
    return steps


def window_names(names: Sequence[str], steps: int) -> tuple[str, ...]:
    """A window's columns: every measure at every step, oldest step first."""

    return tuple(f"{name}@{ago}" for ago in range(_steps(steps) - 1, -1, -1) for name in names)


def windowed(features: FeatureMatrix, steps: int) -> FeatureMatrix:
    """Each row of ``features`` from the ``steps``-th on, with those before it.

    The rows are one series, in order: windows of several instruments are made one instrument at
    a time, so that none reaches from the end of one into the start of another. The first
    ``steps - 1`` rows have no window, and a label of each is left out with it.

    Raises:
        MLInputError: If ``steps`` is not a positive integer, or there are fewer rows than one
            window needs.
    """

    count = _steps(steps)
    if len(features) < count:
        raise MLInputError(
            f"A window of {count} steps needs as many rows, and has {len(features)}."
        )
    rows = features.rows
    return FeatureMatrix(
        window_names(features.names, count),
        tuple(
            tuple(value for row in rows[end - count : end] for value in row)
            for end in range(count, len(rows) + 1)
        ),
    )
