# ADR-0125: News Says Which Request It Answers

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0098. It settles finding
V45-F65.

---

# Context

A strategy is told of every order it asked for, to its end (ADR-0098). The news carries the run's identifier of the
order, its instrument and what became of it. The strategy chose none of those but the instrument. One with two orders
in an instrument cannot tell which of them has filled: a ladder of limits, or an entry beside the exit of the round
before. An experiment that undid one round of trades while it began the next took the answer to the first for the
answer to the second, and was left owing a million euros.

`Intent.correlation_id` looked like the way, and went nowhere. Nothing read it and nothing gave it back.

---

# Decision

An intent may have a `tag`: what the strategy calls the request. Every piece of news of it says the tag back, in
`tags`: an order's state, a fill, a child's fill, and a refusal by risk, by allocation, of a package, a cancel or an
amendment. `context.orders` shows it beside each working order.

`tags` is a tuple because one order may be for several requests. Requests on the same terms net into one order, two of
one strategy's among them, and each strategy is told of its own. Two identical intents in one batch are one request,
as they were. With different tags they are two.

---

# Alternatives considered

- **Give `correlation_id` back.** Strategies in released programs set it, the rebalancer among them. What their orders
  are saved with would have changed in every run of theirs.
- **Never net requests with different tags.** A name would then change what is traded.

---

# Compatibility

- **Additive.** A run whose strategies name nothing is written as it was, to the byte. One that holds a name is written at
  allocation's version 5 and the pipeline's version 11, which no earlier release reads.

---

# Known limitations

None.

# Consequences

- A trade record says whose it was and what each of them called it, so what a run made can be added up by name.
