# ADR-0102: What a Contract Is Worth Is Stated Once, and Everything Reads It

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0, which has the engine
examined from its code and what is found corrected. It extends ADR-0061 and the economics of
ledger entry ACC-005 (v3.11). It settles findings V45-F01, F02, F03, F12, F30, F31 and F35 to
F37 (`docs/work/v4.5.0/FINDINGS.md`).

**Amended by ADR-0129**: a run under a contract value of the caller's own may be saved.

---

# Context

Since v3.11 an instrument's record states its economics: a multiplier, how it settles, its lot.
The portfolio reads them. So do the risk gate, the margin and the budget.

What a fill costs did not. No module of `alphalab/execution` named a multiplier. A proportional
charge was a fraction of `price x quantity`:

| | Is | Was charged |
| --- | --- | --- |
| 0.02% of one index future at 5,000, worth 250,000 | 50.00 | 1.00 |
| Half of one percent on 100 London shares at 250 pence, worth 250.00 | 1.25 | 125.00 |
| Anything proportional on crude oil at -37.63 | a charge | the run ended |

The same product was behind the router's choice of a venue, a shortfall, a capacity and a
stress. Each added a price, or multiplied one, where it meant money.

And a multiplier is not always what a contract is worth. Two kinds of listed contract are worth
no multiple of their price:

- **Quoted as 100 less a yield.** Australia's and New Zealand's bond and bank bill futures. ASX
  publishes the formula, each step's rounding, and the tables that check it.
- **Settled in the coin they price.** An inverse perpetual or future is a sum of dollars,
  worth `sum / price` coins.

The first loses more on a rise in yield than it gains on the same fall. The second loses more
coins on a fall than it gains on a rise. A multiplier fitted at one price is wrong at the next.

---

# Decision

## 1. A contract's value, where a multiple of its price is not one

`InstrumentEconomics.value` is a `ContractValue`, or `None` for a multiple of the price. It
answers two questions, because they are two:

- `worth(price)`: what one unit is worth. Its holder gains the change of this.
- `size(price)`: how large one unit is. Exposure, margin, funding and costs are fractions of it.

They are the same for a bond. For an inverse contract the worth is `-sum / price`, which rises
with the price as a long's gains do, and the size is `sum / price`.

Three are supplied: `YieldQuotedBond`, `YieldQuotedBill` and `InverseValue`. Each states its
face, its coupon, its term and its rounding, and none has a default. A caller's own may be
anything with the two methods. It runs, and a run that holds it is refused when it is written
down, since no reader could build it again.

Only a contract whose gains settle as cash may state one. What is paid for at the trade is worth
what was paid.

## 2. Costs are of what the fill is worth

`OrderInstruction` and `CostContext` carry the instrument's economics. `CostContext.worth(price)`
is the size of one unit, and every proportional commission, fee and tax is a fraction of the
**magnitude** of the fill's size. A fill at -37.63 pays what one at 37.63 pays.

`ExecutionCostModel.in_money` states a quote as one sum: the concessions a unit makes, times what
a unit's price is worth, and the charges. The router compares those.

A commission model that wants more than a price and a quantity implements
`ContextCommissionModel` and is given the context. `PercentageCommission` is one. A model written
for v4.4 is called as it was.

## 3. What measures execution, capacity and stress is told what a unit is worth

`OrderExecution`, `RouteRequest`, `AssetLiquidity`, `ScenarioExposure` and the paper venue each
take the instrument's economics. Given none they read a share, so a figure for one is what it
was. `alphalab.scenario` still imports nothing but `alphalab.common`: it asks for anything that
says what a unit is worth.

## 4. A valued position is settled, and has no average price

A position in such a contract is carried at what it was worth when it was last settled, as any
contract settled daily is. Its `average_cost` is that price. A mean of prices is worth
nothing in particular: a thousand inverse contracts at 50,000 and a thousand at 40,000 cost 4.5
coins, and at their mean price would have cost 4.44.

Its size is taken in its own currency and then converted. A converted price is one nobody quotes.

What would need a price to be a cost is refused by name: a split, an exchange of holdings, and a
package delivered against one consideration. An option on such a contract is struck, exercised
and valued in its price, and exercise leaves the holder in it at the strike.

## 5. A contract's own terms are kept as they are stated

A provider's multiplier of 0.1 is 0.1, not 0. An option's symbol carries every digit of its
strike. A chain refuses two contracts under one symbol, and `FutureContract.series` tells a
weekly from its month's other contracts.

---

# Alternatives considered

- **A multiplier that follows the price.** Every site that multiplies would have to know which
  multiplier, and the change of `price x multiplier(price)` is not the change of what the contract
  is worth.
- **A function in place of a class.** A run is written down and read back. A function has no
  fields to write.
- **Convert the price at the edge**, so the engine sees a bond price in place of a yield. The
  tick, the band, the limit order and the exchange's own record are all in the quoted price.
- **Move every recorded run to the right costs.** A run that charged one unit's fee for fifty is
  wrong and stays what it is. What is computed from now on is right, and the changelog says so.

---

# Compatibility

- **A run without contracts is what it was, byte for byte.** So is one with them whose costs are
  stated per unit, per order or not at all.
- **A run that charged a contract, or a share quoted in pence, a proportional cost is charged
  differently.** So is one routed by cost among venues for an instrument with a multiplier. This
  is the correction, and there is no switch for the old arithmetic.
- `AccountEquity` no longer counts the notional of what settles as cash. A strategy that sized
  itself by it held more than it said.
- A record or a book that states a contract value is written at the instrument snapshot's
  version 6 and the portfolio's version 7. One that states none is written as v4.4 wrote it. An
  earlier release refuses the new versions, rather than book the contract as a multiple.
- An option symbol changes for a strike finer than a thousandth, which had shared another's.

---

# Known limitations

1. **What an order has come to is read from its average price.** A charge with a minimum
   or a cap for the order takes it for the fills before. For a contract worth no multiple of its
   price and filled at several, that is not quite their sum: one part in a hundred thousand of
   a ten-year bond future filled a tenth of a point apart, one in a hundred of an inverse
   contract filled at 50,000 and at 40,000.

# Consequences

- Costs of futures, options, perpetuals and shares quoted in a minor unit are right.
- Australian and New Zealand rate futures and inverse perpetuals trade through every driver, to
  the variation margin ASX publishes.
