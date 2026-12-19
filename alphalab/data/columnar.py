"""Columnar sources: a table an optional distribution reads column by column (v4.3, ADR-0057).

The core reads delimited text and rows already in memory. Columnar formats --
Parquet, Arrow -- need a library the core does not hold (AC-38).
``alphalab-columnar`` implements :class:`ColumnarSource` with pyarrow, and a
researcher passes one to :func:`alphalab.api.ingest_columns`, as any other
object: nothing is discovered (AC-10).

**Its identity is row ingestion's.** :func:`~alphalab.api.ingest_columns` reads
the source's columns into the very table
:meth:`~alphalab.data.csv_source.RawTable.from_rows` builds from the same values
row by row, and ingests it as :func:`~alphalab.api.ingest_rows` does: the same
detection, coercion, findings, transformations and dataset version. A table's
identity does not depend on how it was delivered.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

__all__ = ["ColumnarSource"]


class ColumnarSource(Protocol):
    """A table held column by column, each column's values in row order."""

    @property
    def name(self) -> str:
        """What read the table: the reader and its library, with versions."""
        ...

    @property
    def columns(self) -> tuple[str, ...]:
        """The column names, in the table's order."""
        ...

    def values(self, column: str) -> Sequence[object]:
        """One column's values in row order; ``None`` for a missing value.

        Each is rendered with ``str`` on its way into the table, as a row's
        value is (:meth:`~alphalab.data.csv_source.RawTable.from_rows`).
        """
        ...
