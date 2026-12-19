"""
AlphaLab Examples
=================

Example 87 : Delta-Hedge an Options Book on Fitted Surfaces

Difficulty : Advanced

Estimated Time : 20 minutes

Prerequisites
-------------

✓ Example 75 (exercise, assign and deliver)
✓ Example 76 (a financed long-short book)

Topics
------

• SVI fitted to each day's implied volatilities, each fit an estimate that
  records its quotes, start, bounds, tolerance and method
• Each day's fitted surface checked for static arbitrage on a stated grid, and
  delivered to the run as data
• A book of short straddles margined by scenarios that reprice every option
  from the delivered surface
• The same book delta-hedged every day in shares at the fitted volatilities,
  and not: what hedging does to its daily swings and its margin
• Expiry by the clearing house's rule: what is in the money exercised, the book
  assigned, the shares moving against the strike

What this shows
---------------

Plan scenario S-04 (v4.3, ADR-0066 sections 1 to 4). The book is
``_options_book``'s, which states every name and number it turns on. At the
start of each month it sells twenty at-the-money straddles on ACME expiring
the next month. Each day it fits an SVI slice to each expiry it holds, refuses
the surface if either static arbitrage is present, and hands it to the run,
whose scenario margin model values every option at it. The models mark; the
book trades and settles at the market's prices.

The markets are **synthetic**, so nothing here says whether selling
volatility pays. ``tests/integration/test_options_book_end_to_end.py`` holds
it.

Run

    python examples/87_delta_hedge_an_options_book_on_fitted_surfaces.py
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime
from itertools import pairwise

from _options_book import (
    BY_ASSET,
    CONTRACTS,
    FITS,
    GRID,
    INSTANTS,
    SHARE,
    SHARES_PER_CONTRACT,
    SOLD,
    SPOTS,
    START_CASH,
    daily_equity,
    in_the_money,
    margin,
    run,
)


def day_of(instant: float) -> str:
    return datetime.fromtimestamp(instant, UTC).date().isoformat()


def main() -> None:
    print("Example 87: a book of short straddles, hedged and not, on fitted surfaces\n")

    expires, fitted = FITS[0].fits[0]
    estimate = fitted.estimate
    assert estimate is not None
    print(f"The first fit, for {day_of(expires)}: an estimate, {estimate.estimate_id[:16]}...")
    print(f"  method {estimate.method}, numerical class {estimate.numerical_class.name}")
    parameters = ", ".join(f"{k}={v:.5f}" for k, v in sorted(estimate.parameters.items()))
    print(f"  parameters {parameters}")
    print(f"  largest error in total variance {fitted.largest_error:.2e}")
    fits = sum(len(day.fits) for day in FITS)
    print(f"\n{fits} fits on {len(FITS)} days, every one converged; every day's surface checked")
    print(f"  on {len(GRID)} log-moneyness points from {GRID[0]} to {GRID[-1]}, and delivered.")

    print("\nThe straddles sold:")
    for at, (call, put) in SOLD.items():
        spot = SPOTS[INSTANTS.index(at)]
        print(f"  {day_of(at)}: ACME at {spot}; {CONTRACTS:.0f} each of {call.record.symbol}")
        print(f"      and {put.record.symbol}")

    books = {"hedged": run(hedged=True), "naked": run(hedged=False)}
    for name, result in books.items():
        closes = daily_equity(result)
        changes = [b - a for a, b in pairwise(closes)]
        shares = sum(1 for fill in result.fills if fill.asset_id == SHARE.asset_id)
        print(f"\nThe {name} book: {len(result.fills)} fills, {shares} of them in ACME")
        print(f"  equity at the end {closes[-1]:>14,.2f} USD from {START_CASH:,}")
        print(f"  daily change: standard deviation {statistics.pstdev(changes):,.2f}")
        print(f"      worst day {min(changes):,.2f}, best {max(changes):,.2f}")
        final = margin(result, INSTANTS[-1])
        print(f"  initial margin on the final book {final.initial:>10,.2f} USD")

    print("\nAt each expiry, what was in the money was exercised and the book assigned:")
    hedged = books["hedged"]
    for _, legs in SOLD.items():
        expiry = legs[0].contract.expiry
        if expiry not in INSTANTS:
            continue
        spot = SPOTS[INSTANTS.index(expiry)]
        for leg in legs:
            if in_the_money(leg, spot):
                taken = leg.contract.option_type.name == "PUT"
                print(
                    f"  {day_of(expiry)}: ACME at {spot}; {leg.record.symbol} assigned, the book "
                    f"{'took' if taken else 'delivered'} {CONTRACTS * SHARES_PER_CONTRACT:.0f} "
                    f"shares at {leg.contract.strike}"
                )
            else:
                print(f"  {day_of(expiry)}: {leg.record.symbol} expired worthless")

    held = ", ".join(
        f"{int(position.quantity)} {BY_ASSET[asset].record.symbol if asset in BY_ASSET else 'ACME'}"
        for asset, position in hedged.state.portfolio.positions.items()
        if position.quantity
    )
    print(f"\nThe hedged book ends holding {held}.")
    print("\nThe markets are synthetic: nothing here says whether selling volatility pays.")


if __name__ == "__main__":
    main()
