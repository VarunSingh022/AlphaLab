# ADR-0129: A Researcher's Own Terms Are Saved by Name

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It amends ADR-0102, which refused it. It settles
finding V45-F72.

---

# Context

Margin models and contract values are protocols, and a run accepts a researcher's own. A run under one could
not be saved: nothing could read it back. So it could not be stopped and taken up again, and it went through no
driver that saves. An experiment that margined a crush as the exchange does had to choose between its margin and
its restarts.

Fill policies, cost models and strategies had the same problem and have an answer. A payload names the
object's type and keeps what it said of itself. Whoever goes on supplies the object again, and is held to both.

---

# Decision

A `MarginModel` or a `ContractValue` of the caller's own is written as its qualified type and its
`describe` text. It is read back as a `SuppliedMarginModel` or a `SuppliedContractValue`, which stands for the
object and answers for nothing: asked what the book requires, or what a contract is worth, it raises and names the
type.

`instrument.snapshot.restore` takes `supplied`, the objects a registry held, and finds each by its type and
what it says of itself. A run's own restore is supplied with its registry whole, as it always was.

---

# Alternatives considered

- **Import the type by its name.** A payload would then run code, and whoever writes the payload would choose
  which.
- **Go on refusing.** A protocol that accepts a researcher's own object and then may not be saved is half of
  one.

---

# Compatibility

- **Additive.** What was refused is written, at the registry's version 6. What was written is written as it was.

---

# Known limitations

None.

# Consequences

- A researcher's own margin or contract goes through every driver, and a restore under another is refused.
