"""Dividends, splits, exchange rates, funding, borrow and fixings, from the tables they arrive in
(v4.5, ADR-0116).

A price file is read with evidence: the digest of its bytes, the columns that were read as what, and
every row that was not read, by its line. What decides a run's cash was built by hand instead, and
said nothing of where it came from. This reads a table of dated inputs the same way, into the
schedule's own types::

    dividends = read_dated(
        table,  # a file's rows, or rows in memory
        "2025 dividends",
        source,  # what it is, and where its bytes came from
        DistributionColumns(asset="isin", per_unit="gross", currency="ccy", at="ex_date"),
        reading,  # how its dates are read: format, zone, time of day
        assets={"JP3756600007": nintendo.asset_id},
    )
    RunSchedule.of(distributions=dividends.records)

Each kind of input has its columns' declaration: :class:`DistributionColumns`,
:class:`SplitColumns`, :class:`FxRateColumns`, :class:`FundingRateColumns`, :class:`BorrowColumns`
and :class:`FixingColumns`. None guesses a column, a currency or a time of day.

What becomes of a row
---------------------
It is a record, or a :class:`~alphalab.data.validation.RowRejection` with its line and the reason:
a name nobody mapped to an instrument, a number that is none, a date that does not read, terms the
record itself refuses. A row given twice is rejected the second time. Two rows that say different
things of one matter at one instant are a contradiction in the source, which dropping either would
settle by accident, and the table is refused.

What it is known by
-------------------
:attr:`DatedInputs.version`: SHA-256 over the table's own contents, the digest of the source it was
read from, the declaration, the reading and what each name was mapped to. A table read twice is one
version, on any host. Its :attr:`~DatedInputs.citation` goes in the run's provenance
(:func:`~alphalab.backtesting.provenance.run_provenance`, its ``transforms``), so that what a run
was paid can be traced to the file that said so.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Protocol

from alphalab.backtesting.rates_payments import PublishedFixing
from alphalab.backtesting.schedule import (
    ScheduledDistribution,
    ScheduledFundingRate,
    ScheduledSplit,
)
from alphalab.common.exceptions import AlphaLabError
from alphalab.data.csv_source import RawTable
from alphalab.data.exceptions import DataValidationError
from alphalab.data.ingestion import rows_content_hash
from alphalab.data.source import RawSource
from alphalab.data.transforms import TransformCitation
from alphalab.data.validation import FindingKind, RowRejection, Severity, ValidationFinding
from alphalab.instrument.borrow import BorrowAvailability
from alphalab.portfolio.corporate_actions import CashFlowKind, Split
from alphalab.portfolio.fx import FxRate

__all__ = [
    "DATED_TABLE_SCHEME",
    "BorrowColumns",
    "DatedColumns",
    "DatedInputs",
    "DatedReading",
    "DistributionColumns",
    "FixingColumns",
    "FundingRateColumns",
    "FxRateColumns",
    "SplitColumns",
    "read_dated",
]

#: The scheme a table's version is derived under. A change to it is a new version of every table.
DATED_TABLE_SCHEME: Final = "alphalab.dated_table.v1"


class DatedReading(Protocol):
    """How a date or a time is read: :class:`~alphalab.api.TimestampReading` is one.

    Its ``repr`` is part of a table's version, so it is a value: frozen, and written whole.
    """

    def read(self, text: str) -> float:
        """One timestamp, as canonical Unix seconds."""
        ...


class _Refused(Exception):
    """A row that is no record, and why."""

    def __init__(self, kind: FindingKind, column: str | None, detail: str) -> None:
        super().__init__(detail)
        self.kind, self.column, self.detail = kind, column, detail


@dataclass(frozen=True, slots=True)
class _Row:
    """One row's cells, and how each is read."""

    cells: Mapping[str, str]
    reading: DatedReading
    assets: Mapping[str, str]

    def text(self, column: str) -> str:
        cell = self.cells[column].strip()
        if not cell:
            raise _Refused(FindingKind.MISSING_VALUE, column, f"{column!r} is empty")
        if len(cell.splitlines()) > 1:
            # Between two stray quotation marks there may be rows, read as one cell (V45-F95).
            raise _Refused(FindingKind.MALFORMED_ROW, column, f"{column!r} runs over several lines")
        return cell

    def number(self, column: str) -> Decimal:
        text = self.text(column)
        try:
            value = Decimal(text)
        except ArithmeticError:
            raise _Refused(FindingKind.NON_NUMERIC, column, f"{text!r} is no number") from None
        if not value.is_finite():
            raise _Refused(FindingKind.NON_FINITE, column, f"{text!r} is not finite")
        return value

    def at(self, column: str) -> float:
        text = self.text(column)
        try:
            return self.reading.read(text)
        except AlphaLabError as error:
            raise _Refused(FindingKind.UNPARSEABLE_TIMESTAMP, column, str(error)) from None

    def day(self, column: str) -> date:
        text = self.text(column)
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise _Refused(
                FindingKind.UNPARSEABLE_TIMESTAMP, column, f"{text!r} is no ISO 8601 date"
            ) from None

    def maybe[T](self, column: str | None, read: Callable[[str], T]) -> T | None:
        """What an optional column says, or ``None`` where it is not stated or its cell is empty."""

        return None if column is None or not self.cells[column].strip() else read(column)

    def asset(self, column: str) -> str:
        named = self.text(column)
        if named not in self.assets:
            raise _Refused(
                FindingKind.UNKNOWN_CODE, column, f"{named!r} is mapped to no instrument"
            )
        return self.assets[named]


class DatedColumns[T](Protocol):
    """Which column says what, for one kind of record.

    ``build`` makes a row's record of it, ``settles`` is what the record is the one answer to,
    and ``reads`` every column it names: a table without one of them is refused whole.
    """

    def reads(self) -> tuple[str, ...]: ...

    def build(self, row: _Row) -> T: ...

    def settles(self, record: T) -> object: ...


def _stated(*columns: str | None) -> tuple[str, ...]:
    return tuple(column for column in columns if column is not None)


@dataclass(frozen=True, slots=True)
class DistributionColumns:
    """A table of dividends or coupons, into :class:`ScheduledDistribution`.

    Attributes:
        asset: The column naming the holding.
        per_unit: What each unit earns, before tax.
        at: The ex-date.
        currency: The column naming what it is paid in, or ``None``: every row is in
            ``currency_is``.
        currency_is: The one currency of the whole table, where no column says.
        paid_at: The payment date's column, or ``None``. An empty cell is one the source does not
            state, and the payment is then made on the ex-date.
        withholding: The fraction kept as tax, or ``None``.
        kind: What every row is.
        reference: A column kept as each record's reference, or ``None``.
    """

    asset: str
    per_unit: str
    at: str
    currency: str | None = None
    currency_is: str | None = None
    paid_at: str | None = None
    withholding: str | None = None
    kind: CashFlowKind = CashFlowKind.DIVIDEND
    reference: str | None = None

    def __post_init__(self) -> None:
        if (self.currency is None) is (self.currency_is is None):
            raise DataValidationError(
                "A distribution is paid in a currency its row states or the table's one: say which."
            )

    def reads(self) -> tuple[str, ...]:
        return _stated(self.asset, self.per_unit, self.at, self.currency, self.paid_at,
                       self.withholding, self.reference)  # fmt: skip

    def build(self, row: _Row) -> ScheduledDistribution:
        currency = row.text(self.currency) if self.currency is not None else self.currency_is
        assert currency is not None
        kept = row.maybe(self.withholding, row.number)
        return ScheduledDistribution(
            row.asset(self.asset), row.number(self.per_unit), currency, row.at(self.at), self.kind,
            row.maybe(self.reference, row.text) or "", row.maybe(self.paid_at, row.at),
            Decimal(0) if kept is None else kept,
        )  # fmt: skip

    def settles(self, record: ScheduledDistribution) -> object:
        return record.asset_id, record.kind, record.at, record.currency, record.reference


@dataclass(frozen=True, slots=True)
class SplitColumns:
    """A table of splits, into :class:`ScheduledSplit`.

    Attributes:
        asset: The column naming the holding.
        at: When it takes effect.
        after: Units after. Alone it is the ratio itself.
        before: Units before, or ``None``: one.
    """

    asset: str
    at: str
    after: str
    before: str | None = None

    def reads(self) -> tuple[str, ...]:
        return _stated(self.asset, self.at, self.after, self.before)

    def build(self, row: _Row) -> ScheduledSplit:
        after = row.number(self.after)
        before = Decimal(1) if self.before is None else row.number(self.before)
        if before <= 0:
            raise _Refused(
                FindingKind.INCONSISTENT_RECORD, self.before, f"{before} units were none to split"
            )
        return ScheduledSplit(Split(row.asset(self.asset), after / before), row.at(self.at))

    def settles(self, record: ScheduledSplit) -> object:
        return record.split.asset_id, record.at


@dataclass(frozen=True, slots=True)
class FxRateColumns:
    """A table of exchange rates, into :class:`~alphalab.portfolio.fx.FxRate`.

    Attributes:
        base: The column naming the currency converted from.
        quote: The column naming the one converted to.
        rate: What one of ``base`` is worth in it.
        as_of: When the rate was true.
        source: Who says so, for every row: an unattributed rate is refused.
    """

    base: str
    quote: str
    rate: str
    as_of: str
    source: str

    def reads(self) -> tuple[str, ...]:
        return self.base, self.quote, self.rate, self.as_of

    def build(self, row: _Row) -> FxRate:
        return FxRate(row.text(self.base), row.text(self.quote), row.number(self.rate),
                      row.at(self.as_of), self.source)  # fmt: skip

    def settles(self, record: FxRate) -> object:
        return record.base, record.quote, record.as_of


@dataclass(frozen=True, slots=True)
class FundingRateColumns:
    """A table of perpetuals' funding, into :class:`ScheduledFundingRate`.

    Attributes:
        asset: The column naming the contract.
        rate: The rate for the interval, a fraction.
        at: When it is settled.
    """

    asset: str
    rate: str
    at: str

    def reads(self) -> tuple[str, ...]:
        return self.asset, self.rate, self.at

    def build(self, row: _Row) -> ScheduledFundingRate:
        return ScheduledFundingRate(row.asset(self.asset), row.number(self.rate), row.at(self.at))

    def settles(self, record: ScheduledFundingRate) -> object:
        return record.asset_id, record.at


@dataclass(frozen=True, slots=True)
class BorrowColumns:
    """A table of what a lender offers, into ``(asset_id, BorrowAvailability)``.

    :meth:`by_asset` gathers them for :class:`~alphalab.instrument.borrow.BorrowTerms`.

    Attributes:
        asset: The column naming the share.
        effective_at: When the offer takes effect.
        annual_rate: The fee, a fraction a year.
        available: Units to be had, or ``None``: the table states no limit. An empty cell says that
            of its row.
    """

    asset: str
    effective_at: str
    annual_rate: str
    available: str | None = None

    def reads(self) -> tuple[str, ...]:
        return _stated(self.asset, self.effective_at, self.annual_rate, self.available)

    def build(self, row: _Row) -> tuple[str, BorrowAvailability]:
        return row.asset(self.asset), BorrowAvailability(
            row.at(self.effective_at), row.maybe(self.available, row.number),
            row.number(self.annual_rate),
        )  # fmt: skip

    def settles(self, record: tuple[str, BorrowAvailability]) -> object:
        return record[0], record[1].effective_at

    @staticmethod
    def by_asset(
        records: Sequence[tuple[str, BorrowAvailability]],
    ) -> dict[str, tuple[BorrowAvailability, ...]]:
        """Each share's offers, in the order they take effect."""

        held: dict[str, list[BorrowAvailability]] = {}
        for asset_id, offer in records:
            held.setdefault(asset_id, []).append(offer)
        return {
            asset_id: tuple(sorted(offers, key=lambda offer: offer.effective_at))
            for asset_id, offers in held.items()
        }


@dataclass(frozen=True, slots=True)
class FixingColumns:
    """A table of an index's fixings, into :class:`PublishedFixing`.

    Attributes:
        index: The column naming the index, or ``None``: every row is of ``index_is``.
        index_is: The one index of the whole table.
        fixed_on: The day it is fixed for, an ISO 8601 date.
        value: The rate, a fraction a year.
        published_at: When it was published: a payment reads it from then on.
    """

    fixed_on: str
    value: str
    published_at: str
    index: str | None = None
    index_is: str | None = None

    def __post_init__(self) -> None:
        if (self.index is None) is (self.index_is is None):
            raise DataValidationError(
                "A fixing is of an index its row names or of the table's one: say which."
            )

    def reads(self) -> tuple[str, ...]:
        return _stated(self.fixed_on, self.value, self.published_at, self.index)

    def build(self, row: _Row) -> PublishedFixing:
        index = row.text(self.index) if self.index is not None else self.index_is
        assert index is not None
        return PublishedFixing(index, row.day(self.fixed_on), row.number(self.value),
                               row.at(self.published_at))  # fmt: skip

    def settles(self, record: PublishedFixing) -> object:
        return record.index, record.fixed_on, record.at


@dataclass(frozen=True, slots=True)
class DatedInputs[T]:
    """A table's records, what was not read of it, and what it is known by.

    Attributes:
        name: What the table is, as the researcher names it.
        records: Its records, in the table's order.
        rejected: Every row that is none, by its line, with the reason.
        version: SHA-256 of what it was read from and how: see the module docstring.
    """

    name: str
    records: tuple[T, ...]
    rejected: tuple[RowRejection, ...]
    version: str

    @property
    def citation(self) -> TransformCitation:
        """What a run's provenance cites the table by."""

        return TransformCitation(DATED_TABLE_SCHEME, self.version)


def read_dated[T](
    table: RawTable | Sequence[Mapping[str, object]],
    name: str,
    source: RawSource,
    columns: DatedColumns[T],
    reading: DatedReading,
    *,
    assets: Mapping[str, str] | None = None,
) -> DatedInputs[T]:
    """Read a table of dated inputs into the schedule's own records, with its evidence.

    Args:
        table: A file's rows (:func:`~alphalab.data.csv_source.read_delimited`), or rows in memory.
        name: What the table is.
        source: Where it came from, with the digest of its bytes
            (:func:`~alphalab.data.source.raw_source_from_path`).
        columns: Which column says what.
        reading: How its dates and times are read.
        assets: The instrument each name in the table is, by ``asset_id``. A name it does not have
            is a rejection, and required of a table that names any.

    Raises:
        DataValidationError: If the table has not a column the declaration names, no row of it is a
            record, or two rows say different things of one matter.
    """

    if not isinstance(name, str) or not name.strip() or "\n" in name:
        raise DataValidationError(f"A table is named on one line, got {name!r}.")
    held = table if isinstance(table, RawTable) else RawTable.from_rows(table)
    absent = [column for column in columns.reads() if held.column_index(column) < 0]
    if absent:
        raise DataValidationError(
            f"{name!r} has no column {', '.join(map(repr, absent))}; it has {list(held.columns)}."
        )
    mapped = dict(assets or {})
    records: list[T] = []
    known: dict[object, tuple[T, int]] = {}
    rejected = [
        RowRejection(bad.line_number, bad.values, (
            ValidationFinding(FindingKind.MALFORMED_ROW, Severity.ERROR, bad.line_number, None,
                              bad.reason),
        ))
        for bad in held.malformed
    ]  # fmt: skip
    for raw in held.rows:
        try:
            try:
                record = columns.build(_Row(held.as_mapping(raw), reading, mapped))
            except (AlphaLabError, ArithmeticError) as error:
                said = str(error) if isinstance(error, AlphaLabError) else "its figures overflow"
                raise _Refused(FindingKind.INCONSISTENT_RECORD, None, said) from None
            matter = columns.settles(record)
            if matter in known:
                before, line = known[matter]
                if before != record:
                    raise DataValidationError(
                        f"{name!r} answers one matter twice, on lines {line} and "
                        f"{raw.line_number}, and not alike: {before!r} and {record!r}. Which is "
                        "right is the source's to say."
                    )
                raise _Refused(
                    FindingKind.DUPLICATE_TIMESTAMP, None, f"it repeats line {line} exactly"
                )
        except _Refused as refusal:
            finding = ValidationFinding(
                refusal.kind, Severity.ERROR, raw.line_number, refusal.column, refusal.detail
            )
            rejected.append(RowRejection(raw.line_number, raw.values, (finding,)))
            continue
        known[matter] = (record, raw.line_number)
        records.append(record)
    if not records:
        reasons = sorted({rejection.findings[0].detail for rejection in rejected})
        raise DataValidationError(
            f"No row of {name!r} became a record; {len(rejected)} were rejected, for reasons "
            f"including {reasons[:3]}."
        )
    said = "\n".join(
        [
            DATED_TABLE_SCHEME,
            f"name={name!r}",
            f"content={rows_content_hash(held, source.content_hash)}",
            f"columns={columns!r}",
            f"reading={reading!r}",
            f"assets={sorted(mapped.items())!r}",
        ]
    )
    return DatedInputs(
        name,
        tuple(records),
        tuple(sorted(rejected, key=lambda rejection: rejection.line_number)),
        hashlib.sha256(said.encode("utf-8")).hexdigest(),
    )
