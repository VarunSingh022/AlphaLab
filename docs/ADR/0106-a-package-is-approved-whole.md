# ADR-0106: A Package Is Approved Whole, and Asked What Its Orders Are

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It corrects what ADR-0062 decided
and v4.3 did not do. It settles findings V45-F40 and V45-F41.

---

# Context

ADR-0062 has risk evaluate each leg of a package "in turn against the book with the legs before
it". It did not. Each leg was judged on the book as it stood, as if the others were not there:

- two legs of 60,000 passed on an account of 100,000, and the run stopped at the fill;
- a limit of 100,000 on gross exposure let a package of 120,000 through, where the second of two
  orders was refused.

And a package was never asked what an order is asked before it exists. A leg sold short shares
that nobody had to lend. A leg opened a position while the account was being called for margin. A
leg sold units an exchange still owed. Each was refused as an order, and filled in a package.

---

# Decision

## 1. A leg is asked what an order is

Before a package is approved, each leg is refused for what a single order would be: a short with
nothing to borrow for it, or offered where its venue does not let it be; a sale of units not yet
delivered, or bought too recently; a currency the run does not settle; terms the run cannot work.
No leg opens or grows a position while a margin call is open.

## 2. Each leg is judged on the book the legs before it leave

The legs fill together or not at all. So the second is judged on the book as the first, filled at
the market, would leave it, and so on, by the portfolio's own booking. A purchase that one leg's
sale pays for is approved, so a fully invested book can go from one holding to another. The legs
are booked in the order the package names them: it names the sale first. A book the legs before
have spent refuses the package when it is asked, and not at the fill.

A declared margin model is asked for the whole package, whichever leg is being judged, so the two
legs of a spread offset each other before either is held.

**A limit on net exposure reads what the package comes to** (V45-F106). The legs still to come are
counted beside the one being judged, each at what it is worth, signed. Judged on the legs before it
alone, the first leg of a neutral pair is the whole of its own value net, and a book that has to be
neutral was refused the trades that keep it so. Gross exposure only grows from leg to leg, and is
read at each.

## 3. A package is held to the initial margin once

It is refused when it raises the account's initial requirement past its equity, once every leg has
filled. A roll that frees as much as it needs is not.

## 4. The record is what it was

What the run records of a leg is its judgement on the book as it stands, as v4.4 recorded it. Only
a leg that stands beside the others and not alone is recorded as it stands beside them. So a run
saved by an earlier release, and gone on with, records what it would have. Nothing of the book a
leg was judged on is kept, and its booking mints none of the run's identifiers.

---

# Alternatives considered

- **Count the legs before as orders working.** An order working has freed no cash, so a switch
  would still be refused, and the cash of a sale is what most packages are for.
- **Record every leg as it is judged.** One figure moves in a frozen workload whose trades do not.

---

# Compatibility

- A package that no longer passes is recorded as a `PackageRefused`, as one always was, and the run
  goes on. One that passed and is still approved trades, and is recorded, as before.

---

# Known limitations

1. **A package is judged at the market it was asked in.** Prices that move before it fills can still
   leave it unpaid, as they can an order (docs/REBALANCING.md).

# Consequences

- A limit on the book is a limit on it, however a strategy asks to trade.
