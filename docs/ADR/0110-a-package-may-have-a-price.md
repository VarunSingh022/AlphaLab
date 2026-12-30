# ADR-0110: A Package May Have a Price

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ADR-0062 and ADR-0106. It
settles finding V45-F25.

---

# Context

A package traded its legs together at whatever the market was. A spread is quoted, bid for and
worked at a net price: three cents for a butterfly, minus forty for a calendar roll, two thousand
for a hedge fund's block with its hedge. A package that could only be a market order could not
say so, and a strategy that watched for its price and then sent one was filled at the next.

---

# Decision

**A package intent may be a limit order.** Its limit is the net price of one package: what is paid
less what is received, each leg at its ratio times what its unit is worth, multiplier included. A
limit below zero is a package that is paid to be taken.

- It is filled whole, at the close of an instant that priced every leg, when what it comes to is the
  limit or better. What it comes to is what its legs would really fill at: along each book the run
  walks, the run's spread, slippage and impact in the price as in any limit order's, and its
  commission not.
- Until then it rests. One the market shows too little for rests too, where a market package is
  withdrawn. One good for the day ends with the first of its legs' days.
- Packages of the same legs net across strategies only at the same limit.
- A limit is one price, so a package whose legs are priced in two currencies has none.

---

# Alternatives considered

- **A limit for each leg.** It is not what is quoted, and refuses a package that costs less in all
  because one leg cost more.
- **Hold the limit to the last prices.** The package would then fill at worse than its limit by
  whatever trading it costs.
- **Convert each leg at the rate in force.** A limit in one currency on legs in two would be met or
  not by the exchange rate, which nobody asked about.

---

# Compatibility

- **Additive.** A market package is what it was. A limit package was refused before v4.5. It is held
  in its orders' metadata, which every release reads and none before this one would act on.

---

# Known limitations

1. **A venue's own book for a strategy is not modelled.** A listed spread that trades in its own
   market is an instrument with prices of its own, and is declared as one.

# Consequences

- A spread is worked at a price, and rests while the market is not there.
