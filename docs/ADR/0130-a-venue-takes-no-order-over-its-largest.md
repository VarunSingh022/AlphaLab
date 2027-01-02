# ADR-0130: A Venue Takes No Order Over Its Largest

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0105. It settles finding V45-F75.

---

# Context

Venues state the most one order may be for: a million shares in Shanghai, some tens of lots of an index option in
Mumbai. An instrument could state its smallest order and not its largest. An experiment wrote Nifty options by
the thousand in one order, which the exchange would have refused, and paid one order's fee where it would have
paid many.

---

# Decision

`LotSpecification.maximum_quantity` is the most one order may be for. What is asked for beyond it is placed in
several orders, each the largest there may be and the last what is left. Where that would be less than the
smallest order, the one before gives it the difference (`in_orders`).

- Each part is an order: it has its own charge, its own fill and its own news. What each strategy asked for is
  divided with it.
- A trade the run makes for itself, such as a margin call, is divided the same way.
- An execution algorithm cuts its children to it (`AlgorithmTerms.largest_child`).
- One that fills whole or not at all, stands in for others, is a package's leg, or replaces another order is not
  divided. It is refused, and its strategy told.
- So is one of more than a thousand orders. Each is an order the run keeps, and that many of the largest a venue takes
  is a quantity mistyped (V45-F92).

---

# Alternatives considered

- **Refuse what is over.** Every strategy would divide its own orders, and each would do it again.
- **A limit of risk.** `OrderSizeLimit` is the researcher's own statement of what one order may risk. This is the
  venue's, and says nothing of risk.

---

# Compatibility

- **Additive.** A record that states a maximum is written at version 6. Anything else is written as it was.

---

# Known limitations

None.

# Consequences

- A fee charged by the order is charged as often as there are orders.
