"""
AlphaLab Examples
=================

Example 86 : Trade a Global Futures Trend and Carry Book

Difficulty : Advanced

Estimated Time : 20 minutes

Prerequisites
-------------

✓ Example 34 (continuous futures research)
✓ Example 84 (carry a book of FX forwards)

Topics
------

• Three markets' calendars read from a reference pack and cited by its
  identity: New York, London and Tokyo
• Each market's continuous series as an identified dataset transform: its
  chain, roll rule, back-adjustment and calendar, and every roll they produced
• A holiday in the pack that moves a roll, and with it the series' identity
• A dollar account trading futures in dollars, sterling and yen: variation
  margin in each currency, margin requirements converted to dollars
• A run whose provenance cites the pack and the three series it traded on

What this shows
---------------

Plan scenario S-03 (v4.3, ADR-0066 section 5). The book is
``_futures_book``'s, which states every name and number it turns on. It holds
an index future in each market long or short by two signs, read at the
previous close and acted on at each week's first close:

* the trend: the back-adjusted series' move over forty trading days;
* the carry: the front contract's annualized roll yield against the next
  listed month.

It holds a unit of contracts for each point of their sum: two units when they
agree, none when they disagree, one when either is nil. Each position is held
in the front contract and moved whole to the next at each roll, five trading
days before expiry on the market's own calendar. The markets are
**synthetic**, random walks, so nothing here says whether trend or carry pays.
``tests/integration/test_futures_trend_end_to_end.py`` holds it.

Run

    python examples/86_trade_a_global_futures_trend_and_carry.py
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime

from _futures_book import (
    BY_ROOT,
    CALENDARS,
    CLOSE,
    MARKET_OF,
    MARKETS,
    PACK,
    SERIES,
    START_CASH,
    cited,
    margin,
    plan,
    provenance,
    rates_at,
    roll_date,
    run,
    variation_by_hand,
    without,
)


def day_of(instant: float) -> str:
    return datetime.fromtimestamp(instant, UTC).date().isoformat()


def main() -> None:
    print("Example 86: a global futures trend and carry book through 2025\n")

    print(f"The pack: {PACK.pack_id} {PACK.version}, digest {PACK.digest[:16]}...")
    for calendar_id, calendar in CALENDARS.items():
        print(f"  {calendar_id}: {calendar.timezone_name}, {len(calendar.holidays)} holidays")

    print("\nEach market's continuous series, an identified transform:")
    for market in MARKETS:
        series = SERIES[market.root]
        rolls = ", ".join(day_of(event.timestamp) for event in series.rolls)
        print(f"  {market.root} on {cited(market.calendar_id)[-4:]}: {series.transform_id[:16]}...")
        print(f"      rolled on {rolls}")

    print("\nHolidays the pack states that move a roll, and the series' identity:")
    for root, holiday, month in (
        ("USX", date(2025, 6, 19), 6),
        ("JPX", date(2025, 3, 20), 3),
        ("JPX", date(2025, 9, 15), 9),
    ):
        market = BY_ROOT[root]
        plain = without(market, holiday)
        print(
            f"  {root}, {holiday.isoformat()}: rolls on {roll_date(SERIES[root], month)}, and "
            f"{roll_date(plain, month)} without it; identity {plain.transform_id[:16]}..."
        )

    print("\nThe targets each market's plan sets, in its front month, and how often:")
    for market in MARKETS:
        targets = Counter(int(target) for target in plan(market).values())
        print(f"  {market.root}: {dict(sorted(targets.items()))}")

    result = run()
    print(f"\nThe run: {len(result.fills)} fills, every one in a contract, none in a series.")
    by_market = Counter(MARKET_OF[str(fill.asset_id)].root for fill in result.fills)
    print(f"  by market: {dict(sorted(by_market.items()))}")
    rolled = 0
    for market in MARKETS:
        instants = {event.timestamp for event in SERIES[market.root].rolls}
        rolled += sum(
            1
            for fill in result.fills
            if MARKET_OF[str(fill.asset_id)] is market and fill.filled_at in instants
        )
    print(f"  {rolled} of them at a roll's instant, where a position moves to the next month")

    print("\nCash in each currency is its variation margin, by hand:")
    hand = variation_by_hand(result)
    portfolio = result.state.portfolio
    for market in MARKETS:
        cash = portfolio.cash.balance(market.currency)
        start = START_CASH if market.currency == "USD" else 0
        by_hand = (start + hand[market.currency]).quantize(cash)
        print(f"  {market.currency}: {cash:>14,} held, {by_hand:>14,} by hand")

    held = ", ".join(
        f"{int(position.quantity)} {MARKET_OF[asset].root}"
        for asset, position in portfolio.positions.items()
        if position.quantity
    )
    position = margin(result)
    print(f"\nAt the year's last close, holding {held or 'nothing'}:")
    print(f"  initial margin     {position.initial:>14,.2f} USD")
    print(f"  maintenance margin {position.maintenance:>14,.2f} USD")
    print(f"  margin equity      {position.equity:>14,.2f} USD")
    valued = result.valuation_in("USD", rates_at(CLOSE))
    print(f"  equity at the closing rates: {valued.equity:,.2f} USD")

    record = provenance(result)
    print(f"\nThe run's provenance, {record.provenance_id[:16]}..., cites:")
    for line in record.canonical_key.splitlines():
        if line.startswith(("pack=", "transform=")):
            print(f"  {line[:96]}")
    print("\nThe markets are synthetic: nothing here says whether trend or carry pays.")


if __name__ == "__main__":
    main()
