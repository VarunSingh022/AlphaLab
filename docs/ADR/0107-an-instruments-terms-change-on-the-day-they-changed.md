# ADR-0107: An Instrument's Terms Change on the Day They Changed

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ADR-0059. It settles
findings V45-F08 and V45-F43, and, as amended on 2027-01-02, V45-F61.

---

# Context

A record said how its instrument trades and settles, once, for the whole of a run. A calendar held
one week. Markets change both, and a backtest of any length crosses a change:

- United States shares settled two business days after the trade until 27 May 2024, and one day
  after from the 28th (SEC, rule 15c6-1). Nigeria went from three days to two on 28 November 2025,
  and to one on 1 June 2026.
- Tel Aviv traded Sunday to Thursday until 4 January 2026, and Monday to Friday from the 5th.
- An exchange cuts a lot, a tick table is worked out again each year, and a clearing house raises
  a contract's margin overnight, which is when an account is called.

A run under the first rule was wrong after the change, and one under the second before it. A
reference pack that stated the change was refused, since there was nowhere to put it.

---

# Decision

## 1. A record holds what its terms became, and when

`InstrumentRecord.revisions` is a tuple of `TermsRevision`, each an instant and what changed then:
the tick, the lot, the least order, the settlement, the margin, the resale. What a revision does
not name is as it was. `record.as_of(at)` is the record as its terms stood.

## 2. A run holds its registry as the terms stand now

`InstrumentRegistry.in_effect(at)` is the registry with every record as of that instant. A run's
state holds that one, and takes up the next at the first thing it does at or after a change: a
price, a timer, a fill a venue reports, an exercise. So nothing that reads an instrument had to
learn about dates, and nothing can forget to.

- A trade settles by the rule of the day it was made.
- A margin is required of every position from the instant it changes, and an account it leaves
  short is called at the next price.
- An order already working stays at the price it was placed at.

The registry is written, digested and identified as it was declared, with all of its revisions.

## 3. A strategy is shown the present

`context.universe.instrument(asset_id)` is the record as its terms stand, and names no revision. A
strategy that knew of a change before it took effect was told of it by an observation, which has a
date of its own.

## 4. A calendar's week may change

`MarketCalendar.later_weeks` holds the weekly sessions from each local date they begin on. A pack
that states a schedule from a date within its range is read as one
(`calendar_from_pack`), and `settlement_terms_from_pack` reads a cycle that changes as a rule and
its revisions. A schedule that changes inside a day, or is not stated from the start of the range,
is refused.

## 5. What a unit is worth does not change

A multiplier, a settlement style and a contract's value are not among the terms a revision states.
A position is booked by one set of economics for its life. A lot and a least order say what may be
traded and nothing of what is held, so either may change while a position is open.

**When it ends may change** (amended 2027-01-02, V45-F61). A company defaults and its protection ends that
week; a note is redeemed early. The record had to say so from the start, where a strategy reads it. A
revision now states `last_trade_at`, the contract trades and is paid until then, and a strategy is shown the
end that stood before. It can be brought forward and not put off.

## 6. The least order is asked of every order

`InstrumentEconomics.minimum_notional` is the smallest order value a venue accepts. It was asked of
a target and not of a stated quantity, so the same order was refused or placed by the way it was
put. It is now asked of the netted order, at its limit where it has one, as its lot is.

---

# Alternatives considered

- **Pass an instant to every reader of a record.** Some seventy places read one. Each would be a place
  to pass the wrong instant, or none.
- **Two records, one for each side of a change.** They would be two instruments: a position could
  not be carried from one to the other.
- **Show a strategy the changes to come.** Most are announced long before, and the record does not
  say when. What a strategy was told, and on what day, is an observation's to say.

---

# Compatibility

- **Additive.** An instrument registry that states a revision is written at version 6, and a run
  whose venue's week changes at the pipeline's version 11. Anything else is written as it was, to
  the byte.
- `settlement_from_pack` still refuses a cycle that changes, and names the function that reads it.
- **Corrected.** An order for a stated quantity worth less than its venue's least is refused.

---

# Known limitations

1. **An order working across a change of tick keeps its price.** A venue cancels such an order, or
   moves it, by a rule of its own.
2. **A venue's zone does not change.** One that moved to another zone is two calendars.

# Consequences

- A backtest over ten years is under the rules of each of them.
