# ADR-0097: An Account on Margin: What It Must Trade, What It May Borrow and What It Is Told

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the third (workstream W34). It completes the margin lifecycle of
ledger FUT-017, FUT-018 and FUT-022 and the FX agreements of ADR-0085. It amends
ADR-0045, whose gate asked a margined order's requirement of the cash alone, and
ADR-0067, whose non-deliverable forward was refused for want of its commission.

**Amended in v4.5.0**: a call waited for a market that was shut, while one that was open traded (V45-F73; the
last point of section 1). What an account holds may be stated to answer for less than it is worth, or for
nothing (ADR-0128), and a run may be judged once an instant is whole (ADR-0127).

---

# Context

**An account is made to trade when it can least afford not to.** A margin call sells
what an account holds, a lender buys in what it is short, and an FX dealer closes out
what it cannot margin. AlphaLab places each as an order of the strategies it belongs to,
through allocation, risk and the OMS, so that it is recorded, attributed and filled like
any other.

**Each of those refuses orders, and refused these.** The review took accounts that can be called,
on margin, short, in contracts and in currency forwards, through a day that called them. The call was
recorded with nothing placed, or was not recorded, at every record until the account was worth less than
nothing. (Until v4.5 this said that each strategy family had been taken through such a day. Nothing shows that
of each.) In v4.2.1 and v4.3.0:

| What stood in the way | What became of the call |
| --- | --- |
| A take-profit resting for the whole of the long | refused as a new short |
| A liquidation larger than the run's largest order | refused, every time |
| One smaller than the instrument's smallest | refused, every time |
| A position two strategies hold, in lots | each part rounded to nothing |
| A halt on the position that comes first | no other was sold |
| A package closing the position, one leg halted | not even recorded |

**The other half of the account was as narrow.** A purchase on margin spends its
initial requirement of buying power and borrows the rest (FUT-018). The requirement was
asked of the cash, all of which the first purchase had spent:

- 180 shares at half down could be bought with 10,000 in one order, and not in four;
- what a position gained could not be borrowed on;
- no short could be added once the longs were on;
- a purchase resting on cash that a margined one then took stopped the run at its fill.

**And a fee could stop a run.** A commission was paid from cash or not at all. A margin
call that closed futures after the losses had taken the cash ended the run on its own
five dollars.

**The strategy could not see it coming.** `context.risk_view` exists so that a strategy
limits itself rather than learn its limits by being refused. Of an account on margin it
gave gross exposure against net asset value, with no requirement in it.

---

# Decision drivers

1. **What the account must trade is not its strategies' to have refused.** The checks on
   an order are the run's rules for what a strategy may ask.
2. **It is still an order**: allocated, judged, recorded and filled at a price the market shows.
3. **The least that does it.** Nothing is traded that need not be, and nothing withdrawn
   that is not in the way.
4. **One account.** What a purchase may commit, what a fill may be paid with and what a
   strategy reads are the same money.
5. **A run that met none of this is unchanged to the byte.**

---

# Decision

## 1. A forced trade is placed

- **It is of a size its instrument trades in.** The least that is required, rounded up to
  whole lots and to the instrument's smallest order in units and by value, and never
  past the position. A position no such order fits in is left, and the next is reduced.
- **It is within the run's largest order.** What is over `RiskLimits.order_size` is traded
  at the calls after, each as large as one order may be.
- **Its parts are not orders.** Several strategies' parts of one trade add up to it
  exactly. Lots, whole units and the smallest order are asked of the trade.
- **What rests in its way is withdrawn**: orders on its side, the newest first, until what
  is left and the forced trade are no more than the position. Each strategy is told, and
  may ask for another on what it has left. An order at a venue is its host's to
  withdraw, and one an execution plan works the plan's.
- **What can trade is reduced before what cannot.** A position the venue holds, by a halt or
  a band, comes after every other. One an order already waits in is left to it.
- **Only an order about to trade is waited for.** A market order doing the call's work
  still puts it off, since it trades at its instrument's next turn (ACC-016), but not
  while the venue holds it. A package trades only at an instant that prices every leg,
  which need not come. So a package puts a call off for one instant, the first it might
  have traded at. After that it is in the way, and is withdrawn whole.

- **What can trade today is sold first** (V45-F73). What is listed where the market is shut, by the calendar
  declared for its venue, is turned to after what is listed where one is open, whatever their priorities.
  An order that waits for its market to open does not put the call off, as one through a holiday of a
  week did. Where no market is open each has its turn as before.

An FX close-out follows the first three. It withdraws nothing: a deal opens no position,
so no check reads what rests beside it as closing the same deals twice.

## 2. What a holding lends

A long holding whose terms allow a purchase on margin lends its value, less its haircut
and its initial requirement. What the account may commit beyond its cash is what its
holdings lend, less what it has already borrowed: its cash below zero.

- **An order that needs margin may commit it**: a purchase on margin, a contract, a short
  sale in an instrument that declares its terms. It is drawn on only where the cash falls
  short, so an order the cash covers is judged, and recorded, as it was. That the equity
  answers for the initial requirement of everything held, working and asked for is still
  asked beside it (FUT-017).
- **A purchase not on margin is placed on cash**, as `MarginTerms.purchase_on_margin` says.
- **A fill may be paid with it.** A purchase placed on cash that a margined one has spent
  since is booked as the debit it leaves. So is a currency deal.
- **A purchase waiting on margin takes only what it will not lend again** from what
  others may be paid with: its requirement and its haircut, and the whole of what it
  covers of a short.
- **By each instrument's own terms**, whatever model the account's requirement is.

## 3. A fee is owed

What a fill costs is spent from cash only where it is a purchase paid in cash: its price
and its fee have to be there. The fee of a sale past what the sale brings, of a contract that
moves no notional and of a non-deliverable forward is owed for what was done, and is
debited whether or not cash covers it. That is what `CashLedger.settle` has said of
fees since v3.11 (ACC-005).

## 4. What a strategy is told

`context.risk_view.account_margin` is the `MarginPosition` the run itself calls margin on, at the
instant of the hook: the equity, both requirements, each position's own part,
`excess` -- what new positions may require -- and `lent`. It is `None` while nothing is held on
margin. `dealer_margin` is what each of the account's FX agreements requires and holds.
Both are worked out when read, so a strategy that does not read them costs its run nothing.

`context.risk_view.margin` stays what it is.

---

# Alternatives considered

- **Place a forced trade past allocation and risk.** It would not net, attribute or record as
  orders do, and a venue's own rules would be met by nobody.
- **Lift the run's order-size limit for it.** The limit is the researcher's statement of how
  much one order may move. A liquidation is the last order to exempt from it.
- **Place every slice of a large one at once.** A limit of one unit would place ten thousand
  orders at one record.
- **Withdraw everything working at a call**, as some brokers do. It would withdraw orders
  that are not in the way, and a strategy's hedges among them.
- **Count what a halted order will free.** The account would be left below its maintenance,
  by the size of that order, for as long as the halt lasts.
- **Charge a short sale its requirement rather than its value.** FUT-018 states the charge,
  and a run accepted on it would change. The value is asked of what the account has, which is
  now all of it.
- **Withdraw a waiting purchase when its cash is spent.** The account can pay for it.
- **State the requirements in `MarginStatus`.** Every snapshot of every run holds one.

---

# Compatibility

- **Additive.** `RiskEngine.evaluate` and `project` take `lent`; `MarginHolding` gains `lent`,
  and `MarginPosition` `lent` and `excess`; `RiskView` and `NoRiskView` gain `account_margin`
  and `dealer_margin`. `MarginViewProtocol` names the two, a protocol of its own (ADR-0101): a
  risk view written outside AlphaLab goes on satisfying `RiskViewProtocol`. Nothing is written
  that was not.
- **A run moves only where an order of its own was refused, or it stopped, for one of these.**
  In a run where a package put a call off, the leg that did now says so in its metadata
  (`put_off`).
- **`PortfolioEngine.apply_ndf_deal` no longer raises `InsufficientFundsError`.**

---

# Known limitations

1. **A call is not repeated while what it placed waits for its next event**, however far off
   that is. State a low `priority` for what is quoted most, which is sold first.
2. **An order a call placed still trades when its halt ends**, though the account has been
   restored by another since. More may then be sold than the least that was needed.

# Consequences

- A leveraged book can be built, added to, hedged and taken down in steps.
- A margin call means what it says in a backtest: the position is reduced at the next price
  there is, whatever its strategies had in mind.
- A strategy can hold its own cushion above the requirement, and never be called.
