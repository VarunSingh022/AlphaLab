"""A Parquet file or Arrow table is ingested as its rows are (ADR-0057, N11).

The plan's identity for a columnar store: ingestion through
``alphalab.api.ingest_columns`` equal to row ingestion. Each test writes rows to
Parquet (or builds an Arrow table) with pyarrow, reads them back through
``ArrowSource``, and holds the result to ``ingest_rows`` of the same rows: the
dataset, its quality report, its transformations and its dataset version.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from alphalab_columnar import ArrowSource, __version__

from alphalab.api import ingest_columns, ingest_rows
from alphalab.data import (
    CleaningPolicy,
    DataAssetClass,
    DuplicatePolicy,
    IngestionRequest,
    InvalidRecordPolicy,
    MissingValuePolicy,
    OrderingPolicy,
    PriceBasis,
    SourceKind,
    TimeFrequency,
    raw_source_from_bytes,
)
from alphalab.data.time import BarStamp

RETRIEVED_AT = 1_726_000_000.0


def _request() -> IngestionRequest:
    return IngestionRequest(
        name="PARQUET",
        source=raw_source_from_bytes(
            SourceKind.IN_MEMORY,
            "suite",
            b"parquet",
            RETRIEVED_AT,
            "application/vnd.apache.parquet",
        ),
        frequency=TimeFrequency.DAILY,
        asset_class=DataAssetClass.EQUITY,
        cleaning_policy=CleaningPolicy(
            duplicates=DuplicatePolicy.KEEP_FIRST,
            ordering=OrderingPolicy.SORT,
            invalid_records=InvalidRecordPolicy.DROP,
            missing_values=MissingValuePolicy.DROP_ROW,
        ),
        price_basis=PriceBasis.RAW,
        bar_stamp=BarStamp.INTERVAL_END,
    )


def _rows(typed_time: bool) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = [
        {
            "symbol": "AAPL",
            "timestamp": datetime(2025, 1, day, 21, tzinfo=UTC)
            if typed_time
            else f"2025-01-{day:02d}T21:00:00Z",
            "open": 100.0 + day,
            "high": 103.5 + day,
            "low": 99.0 + day,
            "close": 101.25 + day,
            "volume": 1000 * day,
        }
        for day in range(2, 9)
    ]
    rows[3] = {**rows[3], "close": None}  # missing: dropped and reported
    return rows


def _table(rows: list[dict[str, object]]) -> pa.Table:
    return pa.Table.from_pylist(rows)


def test_the_name_says_what_read_the_table() -> None:
    assert ArrowSource(_table(_rows(False))).name == (
        f"alphalab-columnar {__version__} (pyarrow {pa.__version__})"
    )


@pytest.mark.parametrize("typed_time", [False, True])
def test_a_parquet_file_is_ingested_as_its_rows(tmp_path: Path, typed_time: bool) -> None:
    rows = _rows(typed_time)
    path = tmp_path / "bars.parquet"
    pq.write_table(_table(rows), path)

    by_columns = ingest_columns(ArrowSource.read_parquet(path), _request())
    by_rows = ingest_rows(rows, _request())

    assert by_columns.dataset_version == by_rows.dataset_version
    assert by_columns.dataset == by_rows.dataset
    assert by_columns.quality == by_rows.quality
    assert by_columns.transformations == by_rows.transformations
    assert len(by_columns.dataset.records) == len(rows) - 1


def test_an_arrow_table_with_decimals_is_ingested_as_its_rows() -> None:
    rows = [
        {
            **row,
            "close": None
            if row["close"] is None
            else Decimal(str(row["close"])).quantize(Decimal("0.01")),
        }
        for row in _rows(False)
    ]

    by_columns = ingest_columns(ArrowSource(_table(rows)), _request())

    assert by_columns.dataset_version == ingest_rows(rows, _request()).dataset_version


def test_columns_are_read_as_named_and_in_that_order(tmp_path: Path) -> None:
    rows = _rows(False)
    path = tmp_path / "bars.parquet"
    pq.write_table(_table(rows), path)
    order = ("close", "symbol", "timestamp", "open", "high", "low", "volume")

    source = ArrowSource.read_parquet(path, columns=order)

    assert source.columns == order
    assert source.values("close")[3] is None
    reordered = [{name: row[name] for name in order} for row in rows]
    assert (
        ingest_columns(source, _request()).dataset_version
        == ingest_rows(reordered, _request()).dataset_version
    )


def test_only_a_table_is_read() -> None:
    with pytest.raises(TypeError, match=r"pyarrow\.Table"):
        ArrowSource([{"close": 1.0}])
