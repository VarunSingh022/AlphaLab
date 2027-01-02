# ADR-0128: What Answers for Margin Is Stated

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0045, ADR-0079 and ADR-0097. It settles
findings V45-F69, V45-F70 and V45-F77.

---

# Context

An account's margin is asked of its equity, and everything it held was equity. Two experiments held things that
are not:

- gas in a cavern, which the clearing house of the futures that hedge it does not take;
- bitcoin and a stable coin beside dollars, each of which a venue counts at less than it is worth.

Under each the account was lent more than any lender would have lent it. A haircut could be stated, up to but
not including one. Nothing could be stated of cash.

Gas itself had no type. A record of it was a share or a future, and was reported as one.

---

# Decision

## 1. A holding may answer for nothing

`MarginTerms.haircut` may be one. What is held is then worth what it is worth, and lends nothing. Its terms may
also ask nothing of it: a rate with an initial and a maintenance requirement of zero, which no other terms
may state. Such a holding is not sold short, since nothing says what a short of it would require. A call sells it
for the cash it brings.

## 2. Cash in another currency may count for less

`Account.haircuts` names the part of a currency's balance that does not answer for margin. It is read where the
account's equity is asked for margin, for what it may lend, and by a strategy that sizes itself by it. What is
owed in a currency counts whole, and so does the base currency.

## 3. A commodity is a type of its own

`AssetType.COMMODITY` is what is owned outright by the unit it is counted in. It is paid for in full, as a share is,
and trades by the same rules. A future may deliver it. What it costs to keep is the schedule's to charge.

---

# Alternatives considered

- **A flag that says a holding is no collateral.** A haircut of one says it, in the words already there.
- **A haircut on each currency's record.** Cash has no record. The account holds it, so the account says.
- **`AssetType.OTHER`.** It says what the thing is not.

---

# Compatibility

- **Additive.** A registry that holds a commodity is written at version 6, and an account that states a
  haircut at the portfolio's version 7. Each refuses to be read by an earlier release, which would lend on the
  whole of it. Anything else is written as it was.
- **Corrected.** A haircut of one was refused.

---

# Known limitations

1. **A haircut is one fraction.** It does not grow with the size of the holding, or with how much of one thing the
   collateral is. Restate the terms on the day a lender does (ADR-0107).

# Consequences

- A store of a commodity and its hedge, and a book margined in several coins, are lent what they would be.
