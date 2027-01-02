# ADR-0124: A Dealer May Give Credit in Both of a Pair's Currencies

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0077. It settles finding
V45-F64.

---

# Context

A pair's line lets its deals leave one currency owing. It was made for a hedge, which sells forward a currency
the book holds in securities, and only ever sells. Whoever trades a pair both ways owes euros when it is short of
them and dollars when it is long. It could state a line for one of the two. The other side was paid from cash, or
refused. A book with three pairs that trades a million euros round all three could not be stated at all.

---

# Decision

`FxTerms.other_line` is a second line on the pair, in the currency `line` is not in. Each bounds what the pair's
deals owe in its own currency, every deal counted until its value date, as one line did. A leg on either is owed
and not spent until then.

A sale of a pair whose line is in its quote alone pays the base from cash. So it is no short, and an account that
may not be short may make it. Until v4.5 any line made every sale of its pair a short.

---

# Alternatives considered

- **Let `line` hold several.** A reader of `terms.line.currency` in a released program would fail on a pair that
  states one line.
- **A line on the account rather than the pair.** A dealer's limit is often one sum for all pairs. A run that deals
  with one dealer may state the sum on each, and a limit on the currency beside it (ADR-0123).

---

# Compatibility

- **Additive.** A pair with one line, or none, is what it was and is written as it was. One with two is written in
  the registry's version 6.

---

# Known limitations

1. **Lines are not shared between pairs.** Each bounds its own pair's deals. What a prime broker nets across pairs is
   counted in each.

# Consequences

- A spot book that is long one day and short the next can be stated, and its deals are owed until they are paid.
