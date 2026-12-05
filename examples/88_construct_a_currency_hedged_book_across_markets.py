"""
AlphaLab Examples
=================

Example 88 : Construct a Currency-Hedged Book Across Markets

Difficulty : Advanced

Estimated Time : 20 minutes

Prerequisites
-------------

✓ Example 83 (rebalance a factor-neutral book)
✓ Example 84 (carry a book of FX forwards)

Topics
------

• A cross-market, multi-asset book: equities in New York, London and Tokyo,
  a US Treasury note and an index future, constructed every month at minimum
  variance, certified
• The construction in dollars: each foreign price converted at the slice by a
  stated spot pair, its declared quotation saying which way
• The currency hedged twice, as ADR-0077 has it: the construction reads each
  foreign asset's return in its own currency, and a hedging rule keeps each
  foreign currency's net exposure near nothing with forwards
• Each forward on its pair's line: owed at its value date, not spent before
  it, so the sterling the book holds still buys its shares
• A hedge cut back pays dollars on the day its earlier sales bring more, so
  it holds none of the book's dollars back (ADR-0077's settled point 8)
• The same book unhedged, beside it: the construction fills alike, and only
  the currencies held differ

What this shows
---------------

Plan scenario S-14 (v4.3, ADR-0077). The book is ``_hedged_book``'s, which
states every name and number it turns on. The forwards are held as what they
are: two currencies each, pending to a value date after the year's last close,
and no position. The markets are **synthetic**, random walks, so nothing here
says whether hedging pays. ``tests/integration/test_hedged_book_end_to_end.py``
holds it.

Run

    python examples/88_construct_a_currency_hedged_book_across_markets.py
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from itertools import pairwise

from _hedged_book import (
    BY_ID,
    CAPITAL,
    CLOSE,
    CLOSES,
    CONVERSION,
    GBPUSD_FORWARD,
    USDJPY_FORWARD,
    VALUE_DATE,
    rates_at,
    run,
)

from alphalab.instrument.terms import FxTerms


def day_of(instant: float) -> str:
    return datetime.fromtimestamp(instant, UTC).date().isoformat()


def symbol(asset: str) -> str:
    return BY_ID[asset].record.symbol


def daily(result: object) -> list[Decimal]:
    """The book's dollar equity at each New York close: the last snapshot of the instant."""

    closes: dict[float, Decimal] = {}
    for point in result.equity_curve:  # type: ignore[attr-defined]
        closes[point.timestamp] = point.total_equity
    return [closes[at] for at in CLOSES["XNYS"] if at in closes]


def exposure(result: object, currency: str) -> Decimal:
    """The book's net holding of ``currency`` at the end: its cash and its shares in it."""

    state = result.state  # type: ignore[attr-defined]
    total: Decimal = state.portfolio.cash.balance(currency)
    for asset, position in state.portfolio.positions.items():
        if asset in BY_ID and BY_ID[asset].record.currency == currency:
            total += position.quantity * state.market_prices[asset]
    return total


def main() -> None:
    print("Example 88: a cross-market book constructed in dollars, its currency hedged\n")

    print(f"Converted into {CONVERSION.currency} by each spot pair's declared quotation:")
    for currency, asset in CONVERSION.rates.items():
        print(f"  {currency}: by {asset[:8]}...")

    hedged, book = run(hedged=True)
    print(f"\nEight assets, constructed monthly at minimum variance on ${CAPITAL:,} of capital:")
    for record in book.rebalancer.records:
        print(f"  {day_of(record.instant)}: {record.status.name}")
    last = book.rebalancer.records[-1]
    by_currency: dict[str, float] = {}
    for asset, weight in last.weights.items():
        currency = BY_ID[asset].record.currency
        by_currency[currency] = by_currency.get(currency, 0.0) + weight
    print("  the last weights, in dollars:")
    for asset, weight in sorted(last.weights.items(), key=lambda kv: -kv[1]):
        if weight:
            print(f"    {symbol(asset):12} {weight:6.1%}")
    shares = ", ".join(f"{c} {w:.1%}" for c, w in sorted(by_currency.items()))
    print(f"  by currency: {shares}")

    assert book.hedger is not None
    deals = Counter(deal.asset_id for deal in book.hedger.deals)
    print(f"\nThe hedging rule dealt {len(book.hedger.deals)} forwards, all for {VALUE_DATE}:")
    pending = hedged.state.portfolio.unsettled
    for forward in (GBPUSD_FORWARD, USDJPY_FORWARD):
        terms = forward.terms
        assert isinstance(terms, FxTerms) and terms.line is not None
        currency = terms.line.currency
        owed = -sum(
            (e.cash for e in pending if e.asset_id == forward.asset_id and e.currency == currency),
            Decimal(0),
        )
        owing = -sum(
            (
                e.cash
                for e in pending
                if e.asset_id == forward.asset_id and e.currency == currency and e.cash < 0
            ),
            Decimal(0),
        )
        print(
            f"  {forward.symbol}: {deals[forward.asset_id]} deals; its line of "
            f"{terms.line.amount:,} {currency} owes {owing:,} of it, {owed:,} net of what "
            "the cut-backs bought"
        )
    held = [a for a, p in hedged.state.portfolio.positions.items() if p.quantity and a not in BY_ID]
    print(f"  positions in a pair: {len(held)}; the forwards are two currencies each, pending")

    unhedged, _ = run(hedged=False)
    print("\nHedged and not, at the year's last New York close:")
    for name, result in (("hedged", hedged), ("unhedged", unhedged)):
        closes = daily(result)
        swings = statistics.pstdev([float(b - a) for a, b in pairwise(closes)])
        valued = result.valuation_in("USD", rates_at(CLOSE)).equity
        print(f"  {name:9} equity {valued:>15,.2f} USD; daily change, sd {swings:>10,.2f}")
        net = ", ".join(f"{c} {exposure(result, c):,.0f}" for c in ("GBP", "JPY"))
        print(f"            net foreign currency held: {net}")

    print("\nThe markets are synthetic: nothing here says whether hedging pays.")


if __name__ == "__main__":
    main()
