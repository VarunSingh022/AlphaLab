"""pyarrow behind AlphaLab's columnar source (ADR-0057, N11).

:class:`ArrowSource` implements :class:`alphalab.data.columnar.ColumnarSource`
over a ``pyarrow.Table``; :meth:`ArrowSource.read_parquet` reads one from a
Parquet file. Pass it to :func:`alphalab.api.ingest_columns`: the table is
ingested as its rows would be, to the same dataset version. Each column is read
with ``to_pylist``, so each value is the Python object pyarrow gives -- a float,
an integer, a string, a ``datetime``, a ``Decimal``, ``None`` for a null -- and
the core renders it as it renders a row's value.
"""

from __future__ import annotations

from collections.abc import Sequence
from os import PathLike
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from alphalab_columnar._version import __version__

__all__ = ["ArrowSource"]


class ArrowSource:
    """A :class:`~alphalab.data.columnar.ColumnarSource` over a ``pyarrow.Table``."""

    def __init__(self, table: Any) -> None:
        if not isinstance(table, pa.Table):
            raise TypeError(f"ArrowSource reads a pyarrow.Table, not {type(table).__name__}.")
        self._table = table

    @classmethod
    def read_parquet(
        cls, path: str | PathLike[str], *, columns: Sequence[str] | None = None
    ) -> ArrowSource:
        """A source over a Parquet file: every column, or the ones named, in that order."""

        return cls(pq.read_table(path, columns=None if columns is None else list(columns)))

    @property
    def name(self) -> str:
        """``alphalab-columnar``'s version and pyarrow's: what read the table."""

        return f"alphalab-columnar {__version__} (pyarrow {pa.__version__})"

    @property
    def columns(self) -> tuple[str, ...]:
        """The table's column names, in its order."""

        return tuple(str(name) for name in self._table.column_names)

    def values(self, column: str) -> Sequence[object]:
        """One column's values in row order, ``None`` for a null."""

        values: list[object] = self._table.column(column).to_pylist()
        return values
