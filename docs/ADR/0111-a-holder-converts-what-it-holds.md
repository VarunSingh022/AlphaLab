# ADR-0111: A Holder Converts What It Holds

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ledger FUT-021 and
ADR-0107. It settles findings V45-F32 and V45-F45, and, as amended on 2027-01-02, V45-F55. What it
said of an issuer's exchange is amended by ADR-0119. `context.portfolio.sellable` leaves out what has not
arrived (V45-F87; ADR-0105).

---

# Context

Some instruments are a claim on others that the holder may make when it likes. A convertible bond
becomes its shares, a depositary receipt the share it stands for, a fund's unit the basket it was
made of. And an authorized participant makes units of the basket, as a depositary makes receipts of
shares. The arbitrage between the two is what holds their prices together, and is closed by
converting.

A run could exchange a holding only as its issuer does: by the schedule, on a day stated before the
run, for every holder. A strategy could buy the bond and sell the shares, and had no way to
deliver one against the other. It had to trade out of both, at a cost that the trade exists not to
pay.

---

# Decision

## 1. The record says what a unit becomes

`InstrumentRecord` takes `conversion`, a `ConversionTerms`: its components and their units, the cash
that goes with them, what is charged, how many units at a time, from when until when, when what is
received arrives, and whether units may be made of the components too. AlphaLab ships none.

## 2. `CONVERT` does it

An intent of `IntentKind.CONVERT` names the instrument and how many of the strategy's own units, or,
below zero, how many to make. It is no order. It is carried out at the end of the step that asked,
at once and whole, or refused and recorded as a `ConversionRefused`, with nothing moved.

- **The cost goes with it.** What is received is carried at what was given up for it: nothing is
  gained by converting, and what is worth more is unrealized until it is sold. Several components
  share the cost by what each is worth at the last prices the run saw, and the cash realizes its
  part.
- **A part of a unit** the book cannot hold is paid for at the last price.
- **A short is covered.** Shares received against a short of them close it, and realize what it
  made. That is what they were converted for.
- **What arrives later** is held from the day of the conversion, and is not sold before it arrives.
- **What is paid to convert is part of the cost** (V45-F55). A right is turned into a share for its
  subscription price, and a warrant for its strike. `paid_per_unit` states it. Stated as a fee it was a
  loss on the day, and a gain of as much on the share when it was sold. A holder without the cash is
  refused.

## 3. A split restates the terms, or the run stops

A bond of 25 shares is one of 50 after a two-for-one split of the share. The record says so by a
`TermsRevision` at that instant (ADR-0107), as an option declares its adjustment, and a split
that finds a held instrument still converting by the old count is refused, naming the units.

## 4. A cost is not carried into a contract that has none

A future's gains are paid as they are made, and it is carried at no cost. A holding exchanged for one
lost what it had cost: 1,000 of shares exchanged for a perpetual left the account 1,000 poorer. Any
exchange that would is refused.

---

# Alternatives considered

- **Sell one and buy the other at the last price.** It would realize a gain nobody made, and charge
  the trade with the spread it avoids.
- **An option on the shares with the bond as its strike.** The bond is given up, and not sold.
- **A schedule entry made during the run.** The schedule is what the run is told, and this is what a
  strategy decides.

---

# Compatibility

- **Additive.** A record that states no conversion is written as it was, and one that does is written at
  the instrument snapshot's version 6. An exchange for a contract whose gains are paid as they are
  made is refused where it was booked wrongly.

---

# Known limitations

1. **A conversion is carried out by the run or not at all.** Under external routing the custodian
   does it, and the run is told by `LiveSession.apply_exchange`.
2. **Units made for cash in another currency are not.** The cash is converted first, by a trade.
3. **An issuer's own choice is the schedule's.** A bond it may call, or convert, is stated there.

# Consequences

- An arbitrage between an instrument and what it is a claim on can be opened, hedged and closed.
