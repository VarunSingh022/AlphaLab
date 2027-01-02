# ADR-0123: Limits Count Currency Deals

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0105 and amends ADR-0067,
settled point 4. It settles finding V45-F63.

---

# Context

A deal in a currency pair leaves no position. A spot deal or a forward moves two amounts of cash, and a
non-deliverable one moves none until it is fixed (ADR-0067). The risk gate reads positions. So a limit on what
may be held of a pair judged each order by its own size and saw nothing of the deals already open. Under a
limit of four million, ten forwards of three million each were dealt, four of them open at once.

Nor could anything bound what an account has of a currency. That is how a currency desk is limited, and it is
what a hedged fund promises. A European fund's hedged share class may not be hedged beyond 105 percent of its
net asset value, nor short of 95 percent of the part that is to be hedged (ESMA34-43-296).

---

# Decision

## 1. An instrument's own limit counts a pair's open deals

`InstrumentLimit.max_quantity` and `max_notional` read, for a currency pair, what its open deals net to in its
base, with the orders working and the order itself. A deliverable deal is open until its value date, and a
non-deliverable one until it is fixed. What has settled is a balance, and is no longer held in the pair.

## 2. A currency may have a limit

`RiskLimits.currencies` holds a `CurrencyLimit` for each: the most an account may have of it, or owe of it, net.
It is stated in the account's currency, as a share of net asset value, or both. One that names no currency
binds each that has no limit of its own.

Net is everything the account has in the currency less everything it owes in it, whenever either is due: its
balance, which holds both legs of every deliverable deal; what its holdings in the currency are worth; and the
two amounts of a non-deliverable deal that is not yet fixed.

It is asked of an order in a pair. Nothing else changes what an account has of a currency: a share bought with
euros leaves as many. A swap is judged whole, and leaves what it found.

Like the gate's other limits on a position it is reduce-only. A limit on the account's own currency is refused,
since the rest is measured in it.

## 3. The account's own position and exposure limits stay as they were

They judge a deal by its size (ADR-0067, settled point 4). Every run since v4.3 was judged by that.

---

# Alternatives considered

- **Count open deals in the account's position limit too.** A released run would be refused a deal it made.
- **Group forwards by a classification's label.** Its buckets read positions, and an account has no label for
  cash.

---

# Compatibility

- **Additive.** `InstrumentLimit` is new in v4.5. Limits that bound no currency are written as they were, and a
  run that bounds one is written at the pipeline's version 11.

---

# Known limitations

1. **A future on a currency is not counted in it.** Its notional is in no balance, and only its instrument says
   what it is on. Limit the contract itself.
2. **Margin on forwards is netted by pair.** A prime broker that asks for margin on the net of each currency
   across pairs asks for less than `FxNetting.PAIR` does of a triangle that nets to nothing.

# Consequences

- A strategy told which limit its deal passed, and by how much, can ask again for what it may have (ADR-0098).
