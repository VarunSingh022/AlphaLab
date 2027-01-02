# ADR-0118: What an Account Cannot Pay for Is Not Bought

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0062,
ADR-0097 and ADR-0098. It settles findings V45-F49 and V45-F50.

---

# Context

An order is judged at the price there is when it is placed, and fills at another. A fund with a million
bought ten thousand shares at 100 for the next open, and the next open was 101. The order had been
approved. Its fill came to more than the cash, the ledger refused it, and **the run stopped there**: a
backtest of ten years, or a paper session in the middle of its day, ended by one gap, with nobody having
bought anything. A package in the same place was refused, and its strategy was told.

And an account that may not be short could buy euros, and never sell them. A deal of two currencies has
no position for a sale to close, and the rule that keeps an account from selling what it has not looks
for one.

---

# Decision

## 1. The order ends, and the run goes on

A fill that a model of the run's own makes, and that the account has not the cash for, does not happen.
The order is withdrawn. Its strategy is told in `on_order`: where the order ended, and why, with the cash
there was. What the order had set aside is free again. A package ends whole, as it always did, and a
child of an algorithm ends by itself: what is left of its parent is worked on.

## 2. What a venue reports is booked

It happened. What it cost is owed whatever the cash, as ADR-0098 left it.

## 3. A currency is sold out of the cash that is held

A sale that pays a currency for another asks no position. It is held to what the account has of that
currency by the deal's value date, which is the rule there always was for the cash of a deal. A
non-deliverable, and one dealt on a line, pay nothing that they sell: a sale of one is a short.

---

# Alternatives considered

- **Fill as much as can be paid for.** It is an order nobody placed. A strategy that wants one asks for
  it when it is told.
- **Keep a margin of cash for the gap.** How much is the strategy's to say, and a budget's.
- **Let the account owe.** That is an account on margin, and says so (ADR-0097).

---

# Compatibility

- **A run that stopped now goes on.** One that did not is unchanged, to the last figure: no released run
  reached this.

---

# Known limitations

1. **An order that cannot be paid for is not tried again.** A strategy that wants what is left asks for
   it when it hears.

# Consequences

- A cash account is backtested over a gap as it would live through one.
- A run ends at the end of its data.
