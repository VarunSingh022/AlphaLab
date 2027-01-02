"""Dividends, splits, rates, funding, borrow and fixings, read from the files they arrive in
(V45-F29, ADR-0116).

What decides a run's cash was built by hand, and said nothing of where it came from. Here each table
is a file on disk: its rows become the schedule's records or are refused by their line, its version
is what it holds and how it was read, and a run paid by it cites it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from alphalab.api import TimestampReading
from alphalab.backtesting import RunSchedule
from alphalab.backtesting.dated_tables import (
    DATED_TABLE_SCHEME,
    BorrowColumns,
    DatedColumns,
    DatedInputs,
    DistributionColumns,
    FixingColumns,
    FundingRateColumns,
    FxRateColumns,
    SplitColumns,
    read_dated,
)
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.provenance import run_provenance, verify_provenance
from alphalab.backtesting.rates_payments import PublishedFixing
from alphalab.data.csv_source import CsvDialect, RawTable, decode_text, read_delimited
from alphalab.data.exceptions import DataValidationError
from alphalab.data.source import RawSource, raw_source_from_path
from alphalab.data.time import DateOnlyPolicy, TimestampFormat
from alphalab.data.validation import FindingKind
from alphalab.instrument.borrow import BorrowAvailability
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.portfolio.fx import FxRate
from alphalab.runtime.schedule_check import ScheduleVerification
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, bars, family, through_every_driver
from tests.integration.harness import START_CASH, equity

D = Decimal
DAY = 86400.0
#: Dates are midnight in New York; a time with an offset is itself.
DATES = TimestampReading(TimestampFormat.DATE_ONLY, "America/New_York", DateOnlyPolicy.START_OF_DAY)
TIMES = TimestampReading(TimestampFormat.ISO_8601_AWARE, None, None)


def ny(text: str) -> float:
    return DATES.read(text)


def _file(folder: Path, name: str, text: str) -> tuple[RawTable, RawSource]:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    source, payload = raw_source_from_path(path, 1_750_000_000.0, "text/csv")
    return read_delimited(decode_text(payload, "utf-8"), CsvDialect(",")), source


SHARE, OTHER = equity("ACME"), equity("OTHER")
ASSETS = {"US0000000001": SHARE.asset_id, "US0000000002": OTHER.asset_id}

DIVIDENDS = """isin,ex_date,pay_date,gross,ccy,tax,note
US0000000001,2025-02-10,2025-02-28,0.50,USD,0.15,Q4
US0000000002,2025-02-12,,1.25,USD,,special
US0000000009,2025-02-13,2025-02-20,0.10,USD,,Q4
US0000000001,2025-05-12,2025-05-30,n/a,USD,,Q1
US0000000001,2025-02-10,2025-02-28,0.50,USD,0.15,Q4
US0000000001,2025-08-11,2025-08-01,0.55,USD,,Q2
US0000000001,2025-11-10
US0000000001,11/12/2025,,0.55,USD,,Q3
US0000000001,2025-11-14,,0.55,USD,,
"""
PAID = DistributionColumns(
    asset="isin", per_unit="gross", at="ex_date", currency="ccy", paid_at="pay_date",
    withholding="tax", reference="note",
)  # fmt: skip


def _dividends(folder: Path, text: str = DIVIDENDS, **stated: Any) -> DatedInputs[Any]:
    table, source = _file(folder, "dividends.csv", text)
    given = {"columns": PAID, "reading": DATES, "assets": ASSETS, "name": "dividends", **stated}
    return read_dated(table, given["name"], source, given["columns"], given["reading"],
                      assets=given["assets"])  # fmt: skip


def test_each_row_is_a_dividend_or_is_refused_by_its_line(tmp_path: Path) -> None:
    read = _dividends(tmp_path)
    first, special, last = read.records
    assert (first.asset_id, first.per_unit, first.currency) == (SHARE.asset_id, D("0.50"), "USD")
    assert (first.at, first.paid_at) == (ny("2025-02-10"), ny("2025-02-28"))
    assert (first.withholding, first.reference, first.kind) == (
        D("0.15"), "Q4", CashFlowKind.DIVIDEND
    )  # fmt: skip
    assert (special.asset_id, special.paid_at, special.withholding) == (OTHER.asset_id, None, 0)
    assert (last.at, last.reference) == (ny("2025-11-14"), "")
    why = {row.line_number: (row.findings[0].kind, row.findings[0].column) for row in read.rejected}
    assert why == {
        4: (FindingKind.UNKNOWN_CODE, "isin"),
        5: (FindingKind.NON_NUMERIC, "gross"),
        6: (FindingKind.DUPLICATE_TIMESTAMP, None),
        7: (FindingKind.INCONSISTENT_RECORD, None),  # paid before it is earned
        8: (FindingKind.MALFORMED_ROW, None),
        9: (FindingKind.UNPARSEABLE_TIMESTAMP, "ex_date"),
    }
    assert read.rejected[0].values[0] == "US0000000009"
    assert "before it" in read.rejected[3].findings[0].detail


def test_rows_between_two_stray_quotation_marks_are_not_a_note(tmp_path: Path) -> None:
    """Read as one cell of one row, they were that dividend's reference (V45-F95)."""

    rows = [
        f"US0000000001,2025-{month:02d}-10,2025-{month:02d}-28,0.50,USD,,Q{month}\n"
        for month in range(1, 7)
    ]
    rows[1] = rows[1].replace("Q2", '"Q2')
    rows[3] = rows[3].replace("Q4", '"Q4')
    read = _dividends(tmp_path, DIVIDENDS.splitlines(keepends=True)[0] + "".join(rows))
    assert [record.reference for record in read.records] == ["Q1", "Q5", "Q6"]
    (lost,) = read.rejected
    assert (lost.line_number, lost.findings[0].kind) == (3, FindingKind.MALFORMED_ROW)
    assert "several lines" in lost.findings[0].detail


def test_figures_that_overflow_are_a_row_refused(tmp_path: Path) -> None:
    rows = ("isin,on,after,before", "US0000000001,2025-02-10,1E+999999,0.001",
            "US0000000002,2025-02-10,2,1")  # fmt: skip
    table, source = _file(tmp_path, "splits.csv", "\n".join(rows))
    read = read_dated(table, "splits", source, SplitColumns("isin", "on", "after", "before"),
                      DATES, assets=ASSETS)  # fmt: skip
    assert [record.split.ratio for record in read.records] == [2]
    assert read.rejected[0].findings[0].detail == "its figures overflow"


def test_a_table_read_twice_is_one_version_and_read_otherwise_another(tmp_path: Path) -> None:
    read = _dividends(tmp_path)
    assert read.version == _dividends(tmp_path).version
    assert read.citation.scheme == DATED_TABLE_SCHEME
    others = [
        _dividends(tmp_path, DIVIDENDS.replace("1.25", "1.26")),
        _dividends(tmp_path, name="dividends, revised"),
        _dividends(tmp_path, columns=replace(PAID, withholding=None)),
        _dividends(tmp_path, assets={**ASSETS, "US0000000009": "x"}),
        _dividends(tmp_path, reading=replace(DATES, timezone_name="Asia/Tokyo")),
    ]
    assert len({read.version, *(other.version for other in others)}) == 6
    # The rows alone, in memory, are the same records under the version of their own source.
    table, source = _file(tmp_path, "again.csv", DIVIDENDS)
    rows = [dict(zip(table.columns, row.values, strict=True)) for row in table.rows]
    memory = read_dated(rows, "dividends", source, PAID, DATES, assets=ASSETS)
    assert memory.records == read.records


class _Holds(BaseStrategy):
    def __init__(self) -> None:
        self._done = False

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        if self._done:
            return ()
        self._done = True
        return (Intent(SID, SHARE.asset_id, D(1000), timestamp=event.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._done

    def restore_state(self, payload: Any, version: int) -> None:
        self._done = payload


def test_a_run_is_paid_what_the_files_say_and_cites_them(tmp_path: Path) -> None:
    """1,000 shares at 30.00 are split three for one, and each of the 3,000 earns 0.50 less 15%."""

    table, source = _file(
        tmp_path, "splits.csv", "isin,date,new,old\nUS0000000001,2025-02-05,3,1\n"
    )
    splits = read_dated(table, "splits", source, SplitColumns("isin", "date", "new", "old"), DATES,
                        assets=ASSETS)  # fmt: skip
    dividends = _dividends(tmp_path)
    start = ny("2025-02-03") + 16 * 3600
    closes = [30.0, 30.0, 10.0, 10.0, 10.0, 10.0, 10.0, *([10.0] * 25)]
    schedule = RunSchedule.of(distributions=dividends.records[:1], splits=splits.records)
    inputs = family([SHARE], bars(SHARE.asset_id, closes, start=start), _Holds, schedule=schedule)
    run = through_every_driver(inputs)
    (fill,) = run.pipeline.fills
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert run.pipeline.portfolio.positions[SHARE.asset_id].quantity == 3000
    assert cash == START_CASH - fill.quantity * fill.price - fill.commission + D("1275.00")

    result = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts, schedule=schedule
    )
    cited = run_provenance(
        result, schedule=schedule, transforms=(dividends.citation, splits.citation)
    )
    assert {each.transform_id for each in cited.transforms} == {dividends.version, splits.version}
    assert verify_provenance(result, cited, schedule) is ScheduleVerification.VERIFIED
    other = run_provenance(result, schedule=schedule, transforms=(splits.citation,))
    assert other.provenance_id != cited.provenance_id


def test_rates_funding_borrow_and_fixings_arrive_in_files_too(tmp_path: Path) -> None:
    def read(name: str, text: str, columns: DatedColumns[Any], reading: Any,
             assets: Mapping[str, str] | None = None) -> tuple[Any, ...]:  # fmt: skip
        table, source = _file(tmp_path, f"{name}.csv", text)
        return read_dated(table, name, source, columns, reading, assets=assets).records

    noon = TIMES.read("2025-02-10T12:00:00+00:00")
    assert read(
        "rates", "from,to,mid,time\nEUR,USD,1.0321,2025-02-10T12:00:00+00:00\n",
        FxRateColumns("from", "to", "mid", "time", source="ECB"), TIMES,
    ) == (FxRate("EUR", "USD", D("1.0321"), noon, "ECB"),)  # fmt: skip
    (funding,) = read(
        "funding", "symbol,rate,time\nACME-PERP,-0.0001,2025-02-10T12:00:00+00:00\n",
        FundingRateColumns("symbol", "rate", "time"), TIMES, {"ACME-PERP": "perp"},
    )  # fmt: skip
    assert (funding.asset_id, funding.rate, funding.at) == ("perp", D("-0.0001"), noon)
    offers = read(
        "borrow", "isin,date,fee,units\nUS0000000001,2025-02-11,0.08,0\n"
        "US0000000001,2025-02-10,0.03,50000\nUS0000000002,2025-02-10,0.004,\n",
        BorrowColumns("isin", "date", "fee", "units"), DATES, ASSETS,
    )  # fmt: skip
    assert BorrowColumns.by_asset(offers) == {
        SHARE.asset_id: (
            BorrowAvailability(ny("2025-02-10"), D(50000), D("0.03")),
            BorrowAvailability(ny("2025-02-11"), D(0), D("0.08")),
        ),
        OTHER.asset_id: (BorrowAvailability(ny("2025-02-10"), None, D("0.004")),),
    }
    columns = FixingColumns("day", "rate", "published", index_is="SOFR")
    assert read(
        "sofr", "day,rate,published\n2025-02-07,0.0436,2025-02-10T13:00:00+00:00\n", columns, TIMES
    ) == (PublishedFixing("SOFR", date(2025, 2, 7), D("0.0436"), noon + 3600),)
    named = FixingColumns("day", "rate", "published", index="index")
    (euribor,) = read(
        "euribor", "index,day,rate,published\nEUR-3M,2025-02-07,0.025,2025-02-07T10:00:00+00:00\n",
        named, TIMES,
    )  # fmt: skip
    assert euribor.index == "EUR-3M"
    ratio = SplitColumns("isin", "date", "ratio")
    (split,) = read(
        "ratio", "isin,date,ratio\nUS0000000001,2025-02-05,1.05\n", ratio, DATES, ASSETS
    )
    assert split.split.ratio == D("1.05")


def test_a_source_that_contradicts_itself_or_says_nothing_is_refused(tmp_path: Path) -> None:
    twice = DIVIDENDS.split("\n")[0] + "\n" + "\n".join(
        f"US0000000001,2025-02-10,,{gross},USD,,Q4" for gross in ("0.50", "0.51")
    )  # fmt: skip
    with pytest.raises(DataValidationError, match="answers one matter twice, on lines 2 and 3"):
        _dividends(tmp_path, twice)
    with pytest.raises(DataValidationError, match="No row of 'dividends' became a record"):
        _dividends(tmp_path, assets={})
    with pytest.raises(DataValidationError, match="has no column 'paid'"):
        _dividends(tmp_path, columns=replace(PAID, paid_at="paid"))
    with pytest.raises(DataValidationError, match="named on one line"):
        _dividends(tmp_path, name=" ")
    with pytest.raises(DataValidationError, match="say which"):
        replace(PAID, currency=None)
    with pytest.raises(DataValidationError, match="say which"):
        FixingColumns("day", "rate", "published")
    table, source = _file(tmp_path, "zero.csv", "isin,date,new,old\nUS0000000001,2025-02-05,3,0\n")
    with pytest.raises(DataValidationError, match="none to split"):
        read_dated(table, "zero", source, SplitColumns("isin", "date", "new", "old"), DATES,
                   assets=ASSETS)  # fmt: skip
    one = DistributionColumns("isin", "gross", "ex_date", currency_is="JPY")
    assert {each.currency for each in _dividends(tmp_path, columns=one).records} == {"JPY"}
