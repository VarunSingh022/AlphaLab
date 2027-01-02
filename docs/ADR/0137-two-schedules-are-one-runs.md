# ADR-0137: Two Schedules Are One Run's

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0051 and ADR-0095. It
settles finding V45-F88.

---

# Context

A `RunSchedule` is what a run is told between its records: rates, dividends, funding, interest. A run has one.
Each strategy of an account comes with what it needs told of, and nothing joined them. Joining the entries by
hand pays a dividend twice when two strategies hold the same share, and the run refuses a second rate for one
instant.

---

# Decision

`RunSchedule.with_schedule(*others)` is one schedule of them all. What two state alike happens once. What two
state of one thing at one instant, and not alike, is refused, and both are named. So are two that hold rates to
different ages: a run has one tolerance.

---

# Alternatives considered

- **Let the last one win.** Which was last is not a fact about the market.
- **Let a run take several.** Its order of events would depend on the order they were given in.

---

# Compatibility

- **Additive.**

---

# Known limitations

None.

# Consequences

- Strategies written apart can be run together with what each was written with.
