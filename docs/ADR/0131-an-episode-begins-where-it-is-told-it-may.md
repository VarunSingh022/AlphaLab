# ADR-0131: An Episode Begins Where It Is Told It May

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0069. It settles finding V45-F78.

---

# Context

An episode began at any instant of its period that left room for it. For an agent that learns to buy an order by
the close, an episode is a day. Of 390 minutes one is an open. Most episodes began in the afternoon and ran
into the next morning, and the agent learned a night that no order of its kind has.

---

# Decision

`EpisodeSpec.starts` states the instants a first decision may be made at. Each is an instant of the dataset, with
the warm-up before it and the episode after it. A seed chooses among them, as it chose among all. `None`, the
default, is every instant that leaves room.

---

# Alternatives considered

- **Cut the dataset into days.** Each day would be an environment, and the warm-up before its open would be
  another's.
- **Derive them from a venue's hours.** What an episode is belongs to what is learned, and not to the venue.

---

# Compatibility

- **Additive.** An environment whose specification states none has the identity it had.

---

# Known limitations

None.

# Consequences

- An agent may be taught a day, a session or an expiry, and is evaluated on the same.
