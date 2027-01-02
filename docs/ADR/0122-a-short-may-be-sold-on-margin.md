# ADR-0122: A Short May Be Sold on Margin

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0097. It settles
finding V45-F59.

---

# Context

`MarginTerms(purchase_on_margin=True)` says that a purchase is charged its margin and not its whole
value: a hundred thousand of bonds on a deposit of two thousand. A short sale was charged its whole value
whatever the terms said. So an account could be long two notes on margin and could not be short the third
beside them. An experiment that sold the middle of the Treasury curve against its ends, on ten million
dollars of notes and two million of money, was refused the sale and held the two purchases alone.

In a cash account the whole value is the right charge. The shares have to be bought back, and nothing but
cash pays for that. In an account on margin a short is held as a long is, by a deposit and a daily mark.

---

# Decision

`MarginTerms.sale_on_margin`. Where it is true, a sale that opens or adds to a short commits its initial
margin, as a purchase on margin does, and not its value. A margin call is what watches it from then on, as it
watches every position whose terms it states.

It is a statement about the instrument's terms and has no default but the old one. An account that says
nothing is charged as it was.

---

# Alternatives considered

- **Read it from `purchase_on_margin`.** Terms that lend for a purchase and not for a short are common: a
  broker may lend against a share and not lend the share. One flag would have changed what every released
  configuration means.

---

# Compatibility

- **Additive.** The field is last and false. Terms that state it are written in the registry's version 6, and
  a release before this one refuses them. Every other is written as it was.

---

# Known limitations

1. **The proceeds of a short are cash the account may spend.** A broker often keeps them as part of the
   margin. State an initial rate of one and the margin to cover that.

# Consequences

- A spread of two securities on margin is charged as its two legs are, whichever is the short one.
