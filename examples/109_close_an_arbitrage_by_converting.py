"""
AlphaLab Examples
=================

Example 109 : Close an Arbitrage by Converting

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 70 (your first strategy)

Topics
------

• ``ConversionTerms``: what a unit of an instrument may be turned into, and back
• ``IntentKind.CONVERT``: a holder turning what it holds into what it stands for
• Covering a short sale with what a conversion delivers
• A fund's units made of its basket, by the thousand, for a fee

What this shows
---------------

Two things that can be turned into each other have to be worth much the same. When they are not,
the difference is taken by whoever can do the turning: buy the cheap one, sell the dear one short,
convert the first into the second and hand it over. No price matters after that.

1. **A convertible bond** of 25 shares, at 102 with the shares at 42: ten bonds cost 10,200, and
   are 250 shares sold for 10,500. The 300 is made when the bonds are converted, whatever the
   shares have done since.
2. **A fund's units**, dearer than their basket: sold short, the basket bought, a thousand made
   of it for a fee of 100, and delivered.
3. **What the terms refuse**: units are made a thousand at a time, and a request for 1,500 moves
   nothing and says why.

Until v4.5 only an issuer could exchange a holding, on a day stated before the run (ADR-0111).
Every price is **synthetic**. Nothing here is a claim about returns, and whoever is not an
authorized participant cannot create a fund's units: the terms are the instrument's to state.

Run

    python examples/109_close_an_arbitrage_by_converting.py
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument import ConversionComponent, ConversionTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy import (
    BaseStrategy,
    ConversionRefused,
    DiscardingLogger,
    FixedClock,
    Intent,
    IntentKind,
    SliceClosed,
    StrategyContext,
    context_factory,
    create_runtime,
    start_strategy,
)

D = Decimal
SID = "S109"
CASH = D(1_000_000)
MINUTE = 60.0
T0 = 1_717_419_600.0
CONTEXTS = context_factory(FixedClock(T0), DiscardingLogger())

SHARE = InstrumentRecord("WIDGET", AssetType.EQUITY, "XSYN", "USD")
#: A thousand of face, quoted as a percentage of it, which its holder may turn into 25 shares.
BOND = InstrumentRecord(
    "WIDGET-CV30", AssetType.BOND, "XSYN", "USD",
    economics=InstrumentEconomics(D(10), SettlementModel.CASH_EQUITY),
    conversion=ConversionTerms((ConversionComponent(SHARE.asset_id, D(25)),)),
)  # fmt: skip
ONE = InstrumentRecord("ONE", AssetType.EQUITY, "XSYN", "USD")
TWO = InstrumentRecord("TWO", AssetType.EQUITY, "XSYN", "USD")
#: Six tenths of ONE, a fifth of TWO and a dollar, a thousand units at a time, for 100 each time.
FUND = InstrumentRecord(
    "FUND", AssetType.EQUITY, "XSYN", "USD",
    conversion=ConversionTerms(
        (ConversionComponent(ONE.asset_id, D("0.6")), ConversionComponent(TWO.asset_id, D("0.2"))),
        cash_per_unit=D(1), fee=D(100), multiple=D(1000), both_ways=True,
    ),
)  # fmt: skip
REGISTRY = register_instruments(InstrumentRegistry(), (SHARE, BOND, ONE, TWO, FUND))


type Trades = tuple[tuple[InstrumentRecord, int], ...]
type Prices = tuple[tuple[InstrumentRecord, tuple[str, ...]], ...]


class Does(BaseStrategy):
    """Trades at the first minute, and converts at the third."""

    def __init__(self, trades: Trades, what: InstrumentRecord, units: int) -> None:
        self.trades, self.what, self.units, self.minute = trades, what, units, 0

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        self.minute += 1
        at = event.timestamp
        if self.minute == 1:
            return tuple(
                Intent(SID, record.asset_id, D(units), timestamp=at)
                for record, units in self.trades
            )
        if self.minute == 3:
            return (
                Intent(SID, self.what.asset_id, D(self.units), timestamp=at,
                       kind=IntentKind.CONVERT),
            )  # fmt: skip
        return ()


def played(strategy: Does, prices: Prices) -> Decimal:
    """Run it over a minute's bar at each price, and say what is held and what was made."""

    bars = [
        Bar(record.asset_id, T0 + MINUTE * n, *(D(price),) * 4, D(10**6), None, None, TimeFrame.M1)
        for n in range(4)
        for record, given in prices
        for price in [given[min(n, len(given) - 1)]]
    ]
    config = run_config(
        account="ACC-109", currency="USD", cash=CASH, strategies={SID: CASH}, cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(100_000), zone="UTC"), shorting=True,
        whole_units=True, commission=PerShareCommission(D(0)), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=109, start=T0 - 1.0,
    )  # fmt: skip
    running = start_strategy(create_runtime(), SID, strategy, config={},
                             subscriptions={"slices"}, at=T0 - 1.0)  # fmt: skip
    state = BacktestEngine.run(config, MarketDataset.of("EX109", bars), running, CONTEXTS).state
    for refused in state.strategy.events:
        if isinstance(refused, ConversionRefused):
            print(f"      refused: {refused.reason}")
    held = {
        record.symbol: position.quantity
        for record in REGISTRY.instruments.values()
        if (position := state.portfolio.positions.get(record.asset_id)) is not None
    }
    made = state.portfolio.realized_pnl.get("USD", D(0))
    said = ", ".join(f"{units:.0f} {name}" for name, units in held.items()) or "nothing"
    print(f"      holds {said}; made {made:.2f}")
    return made


def main() -> None:
    print("Example 109 -- close an arbitrage by converting\n")

    print("1. Ten bonds bought, their 250 shares sold short, and one turned into the other")
    print("   the shares stay at 42:")
    hedged = ((BOND, 10), (SHARE, -250))
    still = played(Does(hedged, BOND, 10), ((BOND, ("102",)), (SHARE, ("42",))))
    print("   the shares rise to 60 before it is done:")
    moved = played(Does(hedged, BOND, 10), ((BOND, ("102",)), (SHARE, ("42", "42", "60"))))
    assert still == moved == 300

    print("\n2. A fund's units at 21.30, and a basket that comes to 21.00")
    basket = ((FUND, ("21.30",)), (ONE, ("20",)), (TWO, ("40",)))
    made = played(Does(((FUND, -1000), (ONE, 600), (TWO, 200)), FUND, -1000), basket)
    assert made == 300 - 100

    print("\n3. The same, asked for 1,500")
    made = played(Does(((FUND, -1500), (ONE, 900), (TWO, 300)), FUND, -1500), basket)
    assert made == 0


if __name__ == "__main__":
    main()
