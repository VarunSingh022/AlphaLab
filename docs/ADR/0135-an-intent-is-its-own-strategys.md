# ADR-0135: An Intent Is Its Own Strategy's

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0015 and ADR-0096. It settles
finding V45-F85.

---

# Context

An `Intent` names the strategy it is from, and the strategy writes it. Nothing held it to its own name. A strategy
could trade on another's capital, sell what another held, cancel another's orders, and, by the allocator's name,
divide the capital itself. An experiment found it by a spelling mistake: a strategy asked under a name no strategy had.
Its orders filled, counted against no ceiling, and were reported as a stranger's.

In an account where strategies come from different researchers this is a fault of security.

---

# Decision

What a hook returns is held to the name of the strategy whose hook it was. An intent in any other name stops
the strategy, as any error in a hook does, and none of what the hook returned is acted on. The failure names both.

It is asked where every hook is called, so it holds of every driver and of every kind of intent.

---

# Alternatives considered

- **Write the right name over it.** A strategy that names another has a fault, and would be traded with it.
- **Refuse the one intent.** A strategy whose other intents stand may hold half of what it meant to.

---

# Compatibility

- **Corrected.** A run whose strategies name themselves is what it was. One in which a strategy asked in
  another's name traded, and now that strategy is stopped.

---

# Known limitations

None.

# Consequences

- A strategy's ceiling, its orders and its results are its own.
