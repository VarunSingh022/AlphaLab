# ADR-0136: A Filter Reads What There Is

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0074. It settles finding
V45-F86.

---

# Context

`kalman_filter` took a whole observation at every step. Economic series are not like that. Exports are known on the
21st and growth a month after the quarter ends. An estimate made in between has some of them. The filter's answer
is the same filter over the values there are (Durbin and Koopman, 2012, section 4.10). Without it an experiment had to
write its own, or wait for the last figure.

---

# Decision

An observation may hold `None` for a value not observed. The step reads the rows of the observation matrix and of the
observation covariance for the values there are. Where there is none, the state is as predicted and the
likelihood has no term. The innovations and their covariances are of the values observed, in their order.

The matrices are stated whole, whatever was observed.

---

# Alternatives considered

- **A large variance for a missing value.** It is near the answer, and how near depends on the number chosen.
- **NaN for what is missing.** A NaN is as often an error upstream, and the engine refuses one everywhere.

---

# Compatibility

- **Additive.** Whole observations give what they gave, bit for bit.

---

# Known limitations

None.

# Consequences

- Series of different frequencies and different delays go into one filter as they are published.
