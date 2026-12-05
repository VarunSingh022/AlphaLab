"""A table read column by column is ingested as its rows are (v4.3, ADR-0057, N11).

``alphalab-columnar`` reads Parquet and Arrow into a ``ColumnarSource``; the
core's suite installs no pyarrow, so the source here is written in Python. What
is held is the identity the plan asks for: ingesting a table's columns gives
the dataset, the quality report and the dataset version that ingesting the
same values as rows gives.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from alphalab.api import ingest_columns, ingest_rows
from alphalab.data import (
    CleaningPolicy,
    DataAssetClass,
    DataValidationError,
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
from alphalab.data.csv_source import RawTable
from alphalab.data.time import BarStamp

RETRIEVED_AT = 1_726_000_000.0
POLICY = CleaningPolicy(
    duplicates=DuplicatePolicy.KEEP_FIRST,
    ordering=OrderingPolicy.SORT,
    invalid_records=InvalidRecordPolicy.DROP,
    missing_values=MissingValuePolicy.DROP_ROW,
)


@dataclass(frozen=True)
class _Columns:
    """A ColumnarSource over columns already in memory."""

    names: tuple[str, ...]
    data: Mapping[str, Sequence[object]]

    @property
    def name(self) -> str:
        return "an in-memory column reader"

    @property
    def columns(self) -> tuple[str, ...]:
        return self.names

    def values(self, column: str) -> Sequence[object]:
        return self.data[column]


ROWS: list[dict[str, object]] = [
    {
        "symbol": "AAPL",
        "timestamp": f"2025-01-0{day}T21:00:00Z",
        "open": 100.0 + day,
        "high": Decimal(f"{102 + day}.50"),
        "low": 99 + day,
        "close": 101.25 + day,
        "volume": 1000 * day,
    }
    for day in range(2, 8)
]
#: A row with a missing value, which the policy drops and reports.
ROWS.append({**ROWS[-1], "timestamp": "2025-01-08T21:00:00Z", "close": None})


def _source(rows: list[dict[str, object]]) -> _Columns:
    names = tuple(rows[0])
    return _Columns(names, {name: [row[name] for row in rows] for name in names})


def _request() -> IngestionRequest:
    return IngestionRequest(
        name="COLUMNS",
        source=raw_source_from_bytes(
            SourceKind.IN_MEMORY,
            "fixture",
            b"columns",
            RETRIEVED_AT,
            "application/vnd.apache.parquet",
        ),
        frequency=TimeFrequency.DAILY,
        asset_class=DataAssetClass.EQUITY,
        cleaning_policy=POLICY,
        price_basis=PriceBasis.RAW,
        bar_stamp=BarStamp.INTERVAL_END,
    )


def test_columns_build_the_table_their_rows_build() -> None:
    values = [
        {
            "a": 1.5,
            "b": "x",
            "c": None,
            "d": Decimal("2.10"),
            "e": True,
            "f": datetime(2025, 1, 2, tzinfo=UTC),
        },
        {"a": -0.0, "b": "", "c": 7, "d": Decimal("1E+2"), "e": False, "f": None},
    ]
    names = tuple(values[0])

    by_columns = RawTable.from_columns(names, [[row[name] for row in values] for name in names])

    assert by_columns == RawTable.from_rows(values)


def test_column_names_are_read_as_a_header_is() -> None:
    table = RawTable.from_columns((" Close ", "VOLUME"), [[1.0], [2]])

    assert table.columns == ("close", "volume")
    assert table.rows[0].line_number == 2


def test_ingesting_columns_is_ingesting_their_rows() -> None:
    by_rows = ingest_rows(ROWS, _request())

    by_columns = ingest_columns(_source(ROWS), _request())

    assert by_columns.dataset_version == by_rows.dataset_version
    assert by_columns.dataset == by_rows.dataset
    assert by_columns.quality == by_rows.quality
    assert by_columns.transformations == by_rows.transformations
    assert len(by_columns.dataset.records) == len(ROWS) - 1, "the row missing a close is dropped"


def test_the_identity_is_the_content_s() -> None:
    other = [dict(row) for row in ROWS]
    other[0]["close"] = 999.0

    assert (
        ingest_columns(_source(other), _request()).dataset_version
        != ingest_columns(_source(ROWS), _request()).dataset_version
    )


@pytest.mark.parametrize(
    ("names", "columns", "match"),
    [
        (("a", "b"), [[1.0]], "2 column names for 1 columns"),
        (("a", "b"), [[1.0], [1.0, 2.0]], "1 to 2 values"),
        (("a",), [[]], "every column is empty"),
        ((), [], "every column is empty"),
        (("a", "A"), [[1.0], [2.0]], "more than once"),
        (("a", " "), [[1.0], [2.0]], "unnamed column"),
    ],
)
def test_a_table_that_is_not_one_is_refused(
    names: tuple[str, ...], columns: list[list[object]], match: str
) -> None:
    with pytest.raises(DataValidationError, match=match):
        RawTable.from_columns(names, columns)
