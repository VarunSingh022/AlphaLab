# ADR-0119: An Issuer's Exchange Covers a Short

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It amends ledger FUT-021
and extends ADR-0111. It settles finding V45-F52.

---

# Context

Whoever buys a company that is being bought for shares sells the buyer's shares short, as many as they
will be given. On the day, one is delivered against the other. That is the whole of the trade, and it is
one of the oldest there is.

A run could hold both legs and could not end the trade. The exchange delivered shares to an account that
was short of them, and was refused: netting two holdings needs a cost that no fill had set. The refusal
stopped the run.

---

# Decision

## 1. What is delivered closes what is owed

Shares delivered by an exchange to an account that is short of them close the short, at the cost they
carry from what was given up for them. The gain is realized in the shares' currency, and recorded as a
trade is: with the strategies whose short it was. What is left over opens a holding, or stays short.

It is what ADR-0111 does for a holder's own conversion, by the same arithmetic.

## 2. Each strategy by its own book

One strategy's shares close its own short. Where one is long the target and another short the buyer, the
account's holding closes and each strategy's book still says what it has.

## 3. Shares that come later

Only what is left after the short is covered is owed by the issuer, and waited for.

---

# Alternatives considered

- **Have the strategy buy the short back first.** It pays the spread, twice, on the one trade that
  exists not to.
- **Cover at the day's price.** It would realize a gain on the shares and lose it on what they cost: the
  sum is right and both halves are not.

---

# Compatibility

- **An exchange that was refused is booked.** Every other is as it was. `PortfolioEngine.apply_exchange`
  refuses as it did unless it is told that the exchange `covers`.

---

# Known limitations

1. **The cost is by what was given up.** Where an exchange pays cash as well, the shares carry the part
   of it their basis share states.

# Consequences

- A merger for shares is traded to its end.
