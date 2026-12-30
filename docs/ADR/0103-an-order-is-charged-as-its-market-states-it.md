# ADR-0103: An Order Is Charged as Its Market and Its Broker State It

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It follows ADR-0102, which gave
a cost model what a contract is worth. It settles findings V45-F06 and V45-F07.

---

# Context

A cost model prices one fill. `PerTradeFee`, `ProportionalFee` and `FixedCommission` each
answer for the fill they are shown. Most charges are not stated for a fill:

| A market or a broker says | What a run could state |
| --- | --- |
| At least 100 an order | 100 a fill: 300 for an order filled in three |
| 0.0125% to September 2024, 0.02% from October, 0.05% from April 2026 | One rate for the whole run |
| Rounded up to the dollar; to the nearest rupee; to the nearest penny, half up | Half to even, to the currency's minor unit, for every charge |
| 18% of the brokerage and the exchange's fee | Nothing |
| Half a cent a share, at least a dollar, at most one percent of the trade | Nothing |
| 1.50 on a trade above 10,000 | Nothing |

And a run told its reader one figure a fill. How much of it was tax was nobody's to say.

---

# Decision

## 1. A charge is worked out on what the order has come to

A `Charge` is a function of the order: its units, its value and its side at an instant. A fill
pays what it adds, which is the charge on the order with it less the charge without it.

A minimum, a cap, a flat charge, a rate by size and a rounding are then each taken once,
however many fills there are. The property is tested as it is stated: an order in any parts is
charged what it is whole.

A charge that is a plain fraction with nothing taken once is worked out on the fill alone. It
comes to the same, and does not read what the order came to before.

`CostContext` carries what this needs (ADR-0102): what the order had filled, and what that came
to. An execution plan's children are one order of the run's, so they share one minimum.

## 2. What a charge states

Its basis is one of four: a fraction of the value, an amount a unit, an amount for the order, or
a fraction of other charges by name. Its rates each take effect at an instant, and may apply
above a size, to that part or to the whole. It names the sides it falls on. It may state the
least and the most an order pays, the most as a fraction of its value, the instruments it falls
on, its rounding, and that only a fill that rested, or only one that took, pays it.

**Nothing that decides money has a default.** The sides are named. A rounding to the nearest
names where a tie goes.

## 3. A schedule is every charge of one market, by name

`ChargeSchedule` answers as the commission, the fee and the tax model at once, each with the
charges of that role, because a tax on a commission has to see the commission. A cost model
that asks it for one role and leaves out another it has charges for is refused: the charge
would never be taken.

## 4. What was paid is worked out again, not recorded twice

`charges_paid(run.pipeline)` itemizes every fill from the run's own record and cost model: its
commission, fees and tax, and each charge of a schedule by name. It holds the sum to what the
book was charged and refuses to answer if they differ. The execution report keeps its one cash
figure and no payload changes.

---

# Alternatives considered

- **Charge at the order's end.** The money would leave the account after the fills that owe it,
  and an order still working at a run's end would have paid nothing.
- **A charge for each country.** The engine would hold rates that change without it. The
  mechanisms are here and every rate is the caller's, with its source in the caller's hands.
- **Write the itemization in each report.** It would be a second copy of what the report and
  the configuration already determine, in every payload.
- **Let a minimum be a commission model's own business**, told nothing new. A model cannot
  know which order a fill is of.

---

# Compatibility

- **Additive.** Every v4.4 cost model is called as it was, and every run of one is what it was.
- `CostContext.passive` and `ExecutionCostModel.charged` are new. The simulator and
  `OMS.Order` compute what they did by the same arithmetic, moved to where two callers read it.
- An `ExecutionSimulator` with a `maker_commission_model` beside a schedule that states a
  commission is refused when it is made: a resting fill would have two.

---

# Known limitations

1. **What an account does outside the order is not seen.** A rate that falls with the
   month's volume, or a tax rounded on a day's total, is stated as the rate that applied and
   rounded on each order.
2. **A charge does not know what a fill closes.** An exchange that charges a position closed
   on the day it was opened at another rate has it stated for the strategy, not worked out.

# Consequences

- Costs under a minimum ticket are neither overstated by partial fills nor left out.
- A study across a change of tax is charged each day's rate.
