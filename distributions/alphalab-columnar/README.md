# alphalab-columnar

pyarrow behind AlphaLab's columnar source (ADR-0057). The core, `alphalab`,
reads delimited text and rows already in memory; Parquet and Arrow need a
library it does not hold (AC-38). This distribution implements the core's
`alphalab.data.ColumnarSource`, and you pass it to `alphalab.api.ingest_columns`,
as any other object.

| What | Implements | Does |
| --- | --- | --- |
| `alphalab_columnar.ArrowSource` | `alphalab.data.ColumnarSource` | Reads a `pyarrow.Table`, or a Parquet file with `ArrowSource.read_parquet` |

## Its identity is row ingestion's

`ingest_columns` reads the source's columns into the very table `ingest_rows`
builds from the same values row by row, and ingests it as those rows are: the
same detection, coercion, findings, transformations and dataset version. A
table's identity does not depend on how it was delivered. Each column is read
with pyarrow's `to_pylist`, so each value is the Python object pyarrow gives --
a float, an integer, a string, a `datetime`, a `Decimal`, `None` for a null --
and the core renders it as it renders a row's value.

## Install

AlphaLab is installed from its release's wheel, not from an index, and this
distribution is published on no index and attached to no release: it is
built from the tag, by a direct reference. Install the core first -- pinned by
its hash, as `docs/INTEGRATION.md` shows -- so that this distribution's
`alphalab>=4.3,<5` is met by the release and never looked up on an index; then
this distribution beside it:

```bash
pip install "alphalab @ https://github.com/VarunSingh022/AlphaLab/releases/download/v4.3.0/alphalab-4.3.0-py3-none-any.whl"
pip install "alphalab-columnar @ git+https://github.com/VarunSingh022/AlphaLab@v4.3.0#subdirectory=distributions/alphalab-columnar"
```

From a checkout, install both in editable mode:

```bash
pip install -e . -e "distributions/alphalab-columnar[dev]"
```

## Use

```python
from alphalab.api import ingest_columns
from alphalab.data import raw_source_from_path
from alphalab_columnar import ArrowSource

source = ArrowSource.read_parquet("bars.parquet")
result = ingest_columns(source, request)  # request.source: raw_source_from_path(...)
```

## Versions

pyarrow `>=18,<30`, on CPython 3.12 to 3.14. The suite runs on the latest on
every supported Python, and on the lowest on 3.12.
