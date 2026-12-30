"""
AlphaLab Examples
=================

Example 113 : Pay a Run from the Files That Say So

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 60 (ingest a price file)
✓ Example 70 (your first strategy)

Topics
------

• ``read_dated``: a table's rows as the schedule's own records, or refused by their line
• ``DistributionColumns``, ``SplitColumns``, ``FxRateColumns``: which column says what
• A table's version, cited in the provenance of the run it paid

What this shows
---------------

1. **A dividend file read with its evidence.** One row names a share nobody mapped, one an amount
   that is no number, and one is there twice: each is refused by its line, and the others are
   dividends, with their payment dates and the tax they lose.
2. **A run paid by them.** A thousand shares are split two for one, earn a dividend on the ex-date
   and receive it on the day the file says. Another thousand earn one in yen, and what the account
   is worth in dollars is by the file's rate.
3. **What the run cites.** The version of each table, which another file could not have.

The companies and figures are **invented** for this example, and nothing here is a claim about
returns.

Run

    python examples/113_pay_a_run_from_the_files_that_say_so.py
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal

from alphalab.api import TimestampReading
from alphalab.backtesting import (
    BacktestEngine,
    DatedColumns,
    DatedInputs,
    DistributionColumns,
    Funding,
    FxRateColumns,
    MarketDataset,
    RunSchedule,
    SplitColumns,
    read_dated,
    run_provenance,
)
from alphalab.core.enums import AssetType
from alphalab.data.csv_source import CsvDialect, read_delimited
from alphalab.data.source import SourceKind, raw_source_from_bytes
from alphalab.data.time import DateOnlyPolicy, TimestampFormat
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy import (
    BaseStrategy,
    DiscardingLogger,
    FixedClock,
    Intent,
    SliceClosed,
    StrategyContext,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S113"
CASH = D(100_000)
YEN = D(3_000_000)
DAY = 86_400.0
#: A day in these files is midnight in New York, or in Tokyo.
NEW_YORK = TimestampReading(
    TimestampFormat.DATE_ONLY, "America/New_York", DateOnlyPolicy.START_OF_DAY
)
TOKYO = replace(NEW_YORK, timezone_name="Asia/Tokyo")
START = NEW_YORK.read("2025-06-02") + 16 * 3600
CONTEXTS = context_factory(FixedClock(START), DiscardingLogger())

HARBOR = InstrumentRecord("HARBOR", AssetType.EQUITY, "XNYS", "USD")
SAKURA = InstrumentRecord("SAKURA", AssetType.EQUITY, "XTKS", "JPY")
REGISTRY = register_instruments(InstrumentRegistry(), (HARBOR, SAKURA))
#: What the vendor calls each instrument here.
NAMED = {"H-100": HARBOR.asset_id, "S-200": SAKURA.asset_id}

DIVIDENDS = """id,ex,paid,amount,currency,withheld
H-100,2025-06-05,2025-06-10,0.40,USD,0.15
Q-900,2025-06-05,2025-06-10,1.10,USD,
S-200,2025-06-06,2025-06-11,n/a,JPY,
H-100,2025-06-05,2025-06-10,0.40,USD,0.15
S-200,2025-06-06,2025-06-11,18,JPY,0.15315
"""
SPLITS = "id,date,after,before\nH-100,2025-06-04,2,1\n"
RATES = """from,to,rate,day
JPY,USD,0.0069,2025-06-02
USD,JPY,144.9,2025-06-02
JPY,USD,0.0070,2025-06-06
USD,JPY,142.8,2025-06-06
"""


def read[T](
    name: str, text: str, columns: DatedColumns[T], reading: TimestampReading = NEW_YORK
) -> DatedInputs[T]:
    """One table: its bytes, its rows, and what each row says."""

    source = raw_source_from_bytes(
        SourceKind.UPLOADED_FILE, f"{name}.csv", text.encode(), START, "text/csv", "utf-8"
    )
    return read_dated(
        read_delimited(text, CsvDialect(",")), name, source, columns, reading, assets=NAMED
    )


class BuysBoth(BaseStrategy):
    """A thousand of each share, on the first day."""

    def __init__(self) -> None:
        self.asked = False

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        if self.asked:
            return ()
        self.asked = True
        return tuple(
            Intent(SID, asset, D(1000), timestamp=event.timestamp)
            for asset in (HARBOR.asset_id, SAKURA.asset_id)
        )


def main() -> None:
    print("1. What the dividend file holds")
    paid = DistributionColumns("id", "amount", "ex", "currency", paid_at="paid",
                               withholding="withheld")  # fmt: skip
    dividends = read("dividends", DIVIDENDS, paid)
    for row in dividends.records:
        who = "HARBOR" if row.asset_id == HARBOR.asset_id else "SAKURA"
        print(
            f"      {who} pays {row.per_unit} {row.currency} a share, {row.withholding:%} withheld"
        )
    for refused in dividends.rejected:
        print(f"      line {refused.line_number} is none: {refused.findings[0].detail}")
    assert [refused.line_number for refused in dividends.rejected] == [3, 4, 5]
    splits = read("splits", SPLITS, SplitColumns("id", "date", "after", "before"))
    rates = read("rates", RATES, FxRateColumns("from", "to", "rate", "day", source="example"),
                 TOKYO)  # fmt: skip

    print("\n2. A run paid by the files")
    closes = {
        HARBOR.asset_id: ("30", "30", "15", "15", "15", "15", "15", "15", "15", "15"),
        SAKURA.asset_id: ("2400",) * 10,
    }
    bars = [
        Bar(asset, START + DAY * n, *(D(series[n]),) * 4, D(10**6), None, None, TimeFrame.D1)
        for n in range(10)
        for asset, series in closes.items()
    ]
    schedule = RunSchedule.of(
        distributions=dividends.records, splits=splits.records, rates=rates.records,
        fundings=[Funding(YEN, "JPY", START - 0.5)],
    )  # fmt: skip
    config = run_config(
        account="ACC-113", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(5000), zone="UTC"), shorting=False,
        whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT, fill_policy=ImmediateFill(), seed=113, start=START - 1.0,
    )  # fmt: skip
    # The account keeps yen beside its dollars, so its capital is stated in one of them.
    pipeline = config.pipeline
    settles = replace(
        pipeline, also_settles=frozenset({"JPY"}), budget=pipeline.budget.in_currency("USD")
    )
    running = start_strategy(create_runtime(), SID, BuysBoth(), config={},
                             subscriptions={"slices"}, at=START - 1.0)  # fmt: skip
    result = BacktestEngine.run(
        replace(config, pipeline=settles, compile_analytics=False),
        MarketDataset.of("EX113", bars), running, CONTEXTS, schedule=schedule,
    )  # fmt: skip
    book = result.state.portfolio
    held = book.positions[HARBOR.asset_id].quantity
    dollars, yen = book.cash.balance("USD"), book.cash.balance("JPY")
    print(f"      HARBOR: 1,000 bought and split into {held:,}")
    print(f"      its dividend: 2,000 x 0.40 less 15% = {dollars - (CASH - 30_000):,.2f} USD")
    print(f"      SAKURA's: 1,000 x 18 less 15.315% = {yen - (YEN - 2_400_000):,} JPY")
    assert held == 2000 and dollars == CASH - 30_000 + D("680.00")
    assert yen == YEN - 2_400_000 + 15_243  # a yen is the smallest there is

    print("\n3. What the run cites")
    tables = (dividends, splits, rates)
    cited = run_provenance(
        result, schedule=schedule, transforms=[table.citation for table in tables]
    )
    for table in tables:
        print(f"      {table.name:<10} {table.version[:16]}  {len(table.records)} records")
    assert {each.transform_id for each in cited.transforms} == {t.version for t in tables}
    corrected = read("dividends", DIVIDENDS.replace("0.40", "0.41"), paid)
    assert corrected.version != dividends.version
    print("      a file corrected by one cent is another version")


if __name__ == "__main__":
    main()
