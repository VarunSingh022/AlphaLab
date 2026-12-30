# ADR-0108: A Distribution Is Earned on One Day and Paid on Another

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ledger FUT-015 and
FUT-025. It settles findings V45-F09 and V45-F44.

---

# Context

`ScheduledDistribution` had one instant. Its own documentation called it the ex-date's open, and the
module's called it the day the dividend is paid. They are months apart in much of the world:
Nintendo's dividend of 31 March 2024 was paid on 28 June. A strategy that bought before the
ex-date could spend the cash that same morning, and a dividend strategy reinvested a quarter
early for as long as it ran.

Nothing stated the tax a foreign holder is not paid, and one figure served a long and a short. A
short owes its lender the whole, whatever the lender would have been taxed.

And a payment that came to less than the currency's smallest unit stopped the run. An hour's
funding at a hundredth of a percent on twenty dollars of a perpetual is a fifth of a cent. So any
run that scaled out of a perpetual ended there.

---

# Decision

## 1. `at` is when it is earned and `paid_at` when it is paid

Whoever holds as `at` opens has earned the distribution, and may sell the holding. From there it is
part of what the account is worth, as the share is worth less by it. Until `paid_at` it is owed: a
pending entry of the ledger, as a sale's proceeds are until they settle. It is no part of buying
power, and arrives by the clock. A short's is owed the other way, and is held back from what it
can spend.

## 2. `withholding` is the tax a long is not paid

A fraction of the payment, booked beside the whole of it, as a fee. So a record says what was earned
and what was taxed. It is kept from the payment and never drawn from the account: what is owed, and
what arrives, is the rest. A short pays the whole, and nothing is kept from it.

## 3. A payment of less than the smallest unit is none

What a run works out for a holding -- a distribution, funding, interest, a borrow fee, a buy-in's
premium -- is booked when it is something once it is rounded to what its currency is paid in. A cash
flow a caller states in full is still refused when it rounds to nothing: it is an error of the
caller's.

---

# Alternatives considered

- **Credit the net.** A long would have earned less than its issuer paid, and the tax a holder may
  claim back would be nowhere.
- **Charge the tax as any fee.** An account would pay it on the ex-date, from cash of its own, months
  before the payment it is kept from.
- **Book the whole thing on the day it is paid.** The holder on that day is not the one who earned
  it, and the account's worth would fall on the ex-date by a dividend it was owed.
- **Carry fractions of a cent until they make one.** An exchange that accrues them says so, and
  `DailyInterest` accrues by the day.

---

# Compatibility

- **Additive.** A distribution that states neither is what it was, in its schedule's identity and
  in the book. A book holding one that is paid later is written at the portfolio's version 7: an
  earlier release would spend it.

---

# Known limitations

1. **The withholding is one rate.** What a treaty gives back later is a cash flow of its own.
2. **A dividend cancelled between the two days is not taken back.** An exchange's payment can be
   amended (FUT-034), and a distribution's cannot.

# Consequences

- A dividend strategy is paid when it would have been.
