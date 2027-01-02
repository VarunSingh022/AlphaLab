# ADR-0134: What Each Strategy Has Made

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0015 and ADR-0096. It settles findings
V45-F82 and V45-F83.

---

# Context

An account holds the difference of what its strategies hold, and its books are of that. What one strategy
bought and another sold is closed in the account and open in both of them.

The report divides what the account realized among the strategies whose orders realized it. Where two trade one
instrument that is not what each has made. An experiment's strategy that lost money was credited with the gain of the one
it bought from. An allocator that divides capital by what each has made had nothing to read.

Nor did the account's own events reach what its strategies hold against each other. One strategy long an option and
another short of it leave the account with none. When it expired, each still held it. The same was so of a
merger, a delivery, a dividend and a funding.

---

# Decision

## 1. A budget may keep it

`CapitalBudget.keep_results` has the run keep, for each strategy, each instrument and each currency, what the
strategy has been paid less what it has paid. That is for its part of each fill and of what the fill cost,
for what changed hands between strategies, and for what its holding paid or was charged: dividends, coupons,
funding, borrow, settlements and deliveries. With what it still holds, at the market's last price, that is what it has
made.

A cost is divided among those whose order it was, by what each asked for.

## 2. Who reads it

- `context.results.made` is the strategy's own. `context.results.of(name)` is a member's, for the one that divides
  the budget's capital, and nobody else's (`ResultsProtocol`).
- `RunEngine.strategy_results` is a `StrategyResult` for each strategy of a run: what it made in all, and of each
  instrument.

What the strategies have made adds up to what the account has made of what it traded.

## 3. An event reaches what they hold against each other

An option's expiry, a merger and the delivery of a future give each strategy what they would give an account,
on each side. It comes to nothing between them, and the account's books do not change. An adjustment an
instrument needs is asked for where only strategies hold it, as it is where the account does.

---

# Alternatives considered

- **Correct the report's `pnl_by_strategy`.** It states what the account realized and by whose orders, and
  adds up to the account's own realized figure. That is a true figure with its own use, and a released one.
- **A portfolio for each strategy.** Cash, margin and settlement are the account's. Each would be stated twice,
  and the two would differ.
- **Keep it always.** Every run would carry it and be written with it.

---

# Compatibility

- **Additive.** A budget that keeps results is written so, and its allocation at version 5. Any other is what it
  was. `context.results` is a surface of its own, and `NoResults` in a run that keeps none.
- **Corrected.** An option, a future or a share that strategies hold only against each other is settled in
  their own positions. Until now it stayed for ever.

---

# Known limitations

1. **Interest is nobody's.** What the account earns or pays on its cash, and what its balances in other currencies
   gain, is the account's.
2. **An issuer's correction of a payment is the account's.** Which strategy held it when it was first paid is no
   longer written anywhere.

# Consequences

- A book of strategies can be divided by what each has made, and the division checked against the account.
