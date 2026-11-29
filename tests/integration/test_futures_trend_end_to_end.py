"""S-03 end to end: a global futures trend and carry book on identified series (v4.3, ADR-0066).

Example 86's book (``examples/_futures_book.py``) trades an index future in New
York, London and Tokyo through a synthetic 2025:

* **Each continuous series is an identified transform** on its market's pack
  calendar, cited by the pack's identity. Its rolls fall five trading days
  before each expiry, counted on that calendar.
* **The pack's holidays move rolls.** New York's 19 June moves the US June
  roll a day earlier, and Tokyo's 20 March and 15 September its March and
  September rolls. Each moves the identity.
* **The signals read nothing after their day**: prices changed after it leave
  the day's score as it was.
* **The book holds only front contracts**, moving each position at the
  series' roll instants.
* **Multi-currency**: each currency's cash is its variation margin to the
  unit, by hand; the margin requirement is each contract's in dollars at the
  run's rates; the equity is the cash converted at the closing rates.
* **The run cites the pack and the three series** in its provenance.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.backtesting import BacktestResult
from alphalab.futures import continuous_series, futures_symbol

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = ROOT / "examples" / "_futures_book.py"


@pytest.fixture(scope="module")
def book() -> ModuleType:
    """The book's module, loaded under the name the example imports it by."""

    name = "_futures_book"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, DEFINITION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def result(book: ModuleType) -> BacktestResult:
    return book.run()  # type: ignore[no-any-return]


_PRICES = ("open", "high", "low", "close", "vwap")

ROLLS = {
    "USX": [date(2025, 3, 14), date(2025, 6, 12), date(2025, 9, 12), date(2025, 12, 12)],
    "UKX": [date(2025, 3, 14), date(2025, 6, 13), date(2025, 9, 12), date(2025, 12, 12)],
    "JPX": [date(2025, 3, 13), date(2025, 6, 13), date(2025, 9, 11), date(2025, 12, 12)],
}


def test_each_series_is_an_identified_transform_on_its_pack_calendar(book: ModuleType) -> None:
    ids = set()
    for market in book.MARKETS:
        series = book.SERIES[market.root]
        key = series.canonical_key.splitlines()
        assert key[0] == "alphalab.futures.continuous.v1"
        pack = book.PACK
        assert f'calendar="{pack.pack_id}|{pack.version}|{pack.digest}#{market.calendar_id}"' in key
        assert [book.roll_date(series, month) for month in (3, 6, 9, 12)] == ROLLS[market.root]
        assert [bar.timestamp for bar in series.bars] == [at for _, at in book.DAYS[market.root]]
        ids.add(series.transform_id)
    assert len(ids) == 3


@pytest.mark.parametrize(
    ("root", "holiday", "month", "rolled", "otherwise"),
    [
        ("USX", date(2025, 6, 19), 6, date(2025, 6, 12), date(2025, 6, 13)),
        ("JPX", date(2025, 3, 20), 3, date(2025, 3, 13), date(2025, 3, 14)),
        ("JPX", date(2025, 9, 15), 9, date(2025, 9, 11), date(2025, 9, 12)),
    ],
    ids=["new-york-juneteenth", "tokyo-equinox", "tokyo-respect-for-the-aged"],
)
def test_a_holiday_the_pack_states_moves_a_roll_and_the_identity(
    book: ModuleType, root: str, holiday: date, month: int, rolled: date, otherwise: date
) -> None:
    market = book.BY_ROOT[root]
    assert holiday in market.calendar.holidays
    plain = book.without(market, holiday)
    assert book.roll_date(book.SERIES[root], month) == rolled
    assert book.roll_date(plain, month) == otherwise
    assert plain.transform_id != book.SERIES[root].transform_id


@pytest.mark.parametrize("root", ["USX", "UKX", "JPX"])
def test_the_signals_read_nothing_after_their_day(book: ModuleType, root: str) -> None:
    market = book.BY_ROOT[root]
    days = book.DAYS[root]
    for index in (book.LOOKBACK, 100, 180):
        cutoff = days[index][1]
        moved: dict[str, list[Any]] = {}
        for symbol, bars in book.bars(market).items():
            moved[symbol] = [
                bar
                if bar.timestamp <= cutoff
                else replace(bar, **dict.fromkeys(_PRICES, bar.close * Decimal("1.05")))
                for bar in bars
            ]
        later = continuous_series(book.transform(market), moved)
        assert later.bars[index + 1].close != book.SERIES[root].bars[index + 1].close
        assert book.score(market, index, later) == book.score(market, index)


def test_the_book_holds_only_front_contracts_and_moves_them_at_the_rolls(
    book: ModuleType, result: BacktestResult
) -> None:
    assets = {record.asset_id for record in book.RECORDS.values()}
    held: dict[str, Decimal] = {}
    by_instant: dict[float, list[Any]] = {}
    for fill in result.fills:
        assert str(fill.asset_id) in assets
        by_instant.setdefault(fill.filled_at, []).append(fill)
    rolled = 0
    for at in sorted(by_instant):
        for fill in by_instant[at]:
            signed = fill.quantity if fill.side.name == "BUY" else -fill.quantity
            held[str(fill.asset_id)] = held.get(str(fill.asset_id), Decimal("0")) + signed
        for asset, quantity in held.items():
            if quantity:
                market = book.MARKET_OF[asset]
                front = book.active_contract_at(
                    book.CHAINS[market.root], book.SERIES[market.root].rolls, at
                )
                assert book.RECORDS[futures_symbol(front)].asset_id == asset
        rolled += any(
            at in {e.timestamp for e in book.SERIES[book.MARKET_OF[str(f.asset_id)].root].rolls}
            for f in by_instant[at]
        )
    assert rolled >= 4  # positions were carried across rolls in more than one market
    assert {book.MARKET_OF[str(f.asset_id)].root for f in result.fills} == {"USX", "UKX", "JPX"}
    assert {f.side.name for f in result.fills} == {"BUY", "SELL"}


def test_each_currencys_cash_is_its_variation_margin_by_hand(
    book: ModuleType, result: BacktestResult
) -> None:
    hand = book.variation_by_hand(result)
    cash = result.state.portfolio.cash
    assert cash.balance("USD") == book.START_CASH + hand["USD"]
    assert cash.balance("GBP") == hand["GBP"] != 0
    assert cash.balance("JPY") == hand["JPY"] != 0


def test_margin_and_equity_are_each_currencys_in_dollars_at_the_runs_rates(
    book: ModuleType, result: BacktestResult
) -> None:
    margin = book.margin(result)
    assert margin.initial == book.margin_by_hand(result) > 0
    assert margin.maintenance < margin.initial
    assert margin.equity > margin.maintenance  # not in breach
    rates = book.rates_at(book.CLOSE)
    cash = result.state.portfolio.cash
    by_hand = sum(
        (
            rates.convert(cash.balance(c), c, "USD", book.CLOSE).converted
            if c != "USD"
            else cash.balance(c)
            for c in ("USD", "GBP", "JPY")
        ),
        Decimal("0"),
    )
    # Variation is settled at every mark, so the futures add nothing beyond their cash.
    valued = result.valuation_in("USD", rates)
    assert valued.equity == by_hand.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    assert margin.equity == valued.equity


def test_the_run_cites_the_pack_and_the_three_series(
    book: ModuleType, result: BacktestResult
) -> None:
    record = book.provenance(result)
    key = record.canonical_key.splitlines()
    pack = book.PACK
    assert [line for line in key if line.startswith("pack=")] == [
        f"pack={pack.pack_id}|{pack.version}|{pack.digest}"
    ]
    assert sorted(line for line in key if line.startswith("transform=")) == sorted(
        f"transform=alphalab.futures.continuous.v1|{book.SERIES[m.root].transform_id}"
        for m in book.MARKETS
    )
    plain = book.without(book.BY_ROOT["USX"], date(2025, 6, 19))
    other = book.run_provenance(
        result,
        schedule=book.SCHEDULE,
        packs=[pack.citation],
        transforms=[
            plain.citation if m.root == "USX" else book.SERIES[m.root].citation
            for m in book.MARKETS
        ],
    )
    assert other.provenance_id != record.provenance_id
    assert book.provenance(result).provenance_id == record.provenance_id
