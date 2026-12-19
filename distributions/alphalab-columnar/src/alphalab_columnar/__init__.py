"""alphalab-columnar: pyarrow behind AlphaLab's columnar source (ADR-0057, N11).

The core reads delimited text and rows already in memory; columnar formats need
a library it does not hold (AC-38). This distribution implements
:class:`alphalab.data.columnar.ColumnarSource`:

* :class:`alphalab_columnar.source.ArrowSource` -- a ``pyarrow.Table``, or a
  Parquet file through :meth:`~alphalab_columnar.source.ArrowSource.read_parquet`.

Passed to :func:`alphalab.api.ingest_columns`, a table is ingested as its rows
would be: the same detection, coercion, findings, transformations and dataset
version. The core never imports this distribution: a researcher imports it and
passes it in, as any other object.
"""

from __future__ import annotations

from alphalab_columnar._version import __version__
from alphalab_columnar.source import ArrowSource

__all__ = ["ArrowSource", "__version__"]
