# ADR-0085: FX Forwards Dealt on Margin -- an Agreement the Account States, Collateral Posted Beside the Cash

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0067's known limitation 1 (ledger LIM-017, workstream W23) and reverses
nothing in it: a pair no agreement covers is funded, or dealt on its line, as it
was.

---

# Context

**A forward costs nothing to deal and can lose a great deal.** ADR-0067 books
one as the two currencies it exchanges and pays each from cash. ADR-0077 let a
pair owe a leg on a line, "a limit, not a margin": nothing is required against
it. Most forwards are dealt another way. The dealer asks for collateral, more as
the deal loses, and closes the book out when it is not posted.

**A run without margin is a different run.** The cash a hedge ties up is not
there to buy anything else. A loss that is called takes cash on the day, not at
the value date. A book that cannot pay is closed at the worst moment. A backtest
that leaves these out has the hedge for free.

**The terms are the dealer's.** Rates, thresholds and what happens on a failure
to pay are negotiated. The engine can know none of them.

---

# Decision drivers

1. **Every term is the caller's.** No rate, threshold, minimum or remedy has a
   default, and none is inferred (the mandate's section 5C).
2. **Posting is not spending.** Collateral stays the account's. It moves no
   balance, no equity and no profit. It only cannot be spent.
3. **One value.** A deal is worth to a margin call what it is worth to the
   account's equity (ADR-0084).
4. **An order that could not be margined is refused before it exists**, as one
   that could not be paid for is.
5. **A run stating no agreement is what it was**, byte for byte.

---

# Decision

## 1. `FxMarginAgreement`: the terms, on the account

`Account.agreements` holds one `FxMarginAgreement` a dealer. An account that
states none deals as before.

| Field | States |
| --- | --- |
| `dealer` | Who it is with. Names it on every entry it touches |
| `currency` | The one currency collateral is posted in, in cash |
| `rates` | An `FxMarginRate` for each pair it covers: the initial and the maintenance rate, of the notional |
| `netting` | What offsets what: `PAIR`, or `VALUE_DATE` |
| `threshold` | The dealer's claim it leaves uncollateralized |
| `dealer_threshold` | The account's claim it leaves uncollateralized, or `None`: the dealer posts nothing |
| `minimum_transfer` | The least that is called or returned |
| `rounding` | What a transfer is a multiple of: called up, returned down |
| `close_out` | What follows a call the cash cannot pay: `NONE`, `REDUCE` or `ALL` |

A rate of zero is allowed, so an agreement for variation margin alone can be
stated. A pair is covered by one agreement, or by none.

It covers the account's **forwards** in its pairs, deliverable or not. A spot
deal is paid for within days and stays funded. A deal to be netted against a
maturing forward is declared as a forward to that date.

## 2. What is required

For the covered deals not yet settled, in the collateral currency, at the rates
supplied:

- the **exposure** is each pair's net notional, all its value dates together
  (`PAIR`), or each date's own (`VALUE_DATE`). An NDF counts until it is fixed;
- the **loss** is what the deals are worth to the account, negated: the cash
  they are still to move, and what the account's `ForwardValuationPolicy` adds
  to it (ADR-0084). It is what equity already holds;
- the **claim** is the rate times the exposure, plus the loss;
- the **requirement** is the claim beyond the threshold. When the claim is the
  account's, it is what lies beyond `dealer_threshold`, which the dealer posts.

It is read twice, at the initial and at the maintenance rate, and rounded once
to the currency's minor unit. `fx_margin_positions` states both, with each
exposure. Each currency the deals are in needs its own supplied rate to the
collateral currency: none is crossed or turned round (AC-17), and one that is
missing stops the run as a missing spot rate does.

## 3. What is posted, and when

- **At a deal** that raises the requirement, collateral is posted up to the
  initial requirement: for the deal at its own price and commission, however far
  above the maintenance requirement the collateral already is. It is posted from
  the cash free at the fill. What that leaves short is called for only once the
  collateral is below the maintenance requirement.
- **At the end of every step**, each agreement is marked. Below the maintenance
  requirement, the dealer calls for the difference to the initial one. Above the
  initial requirement, the excess is returned. With no deal left open,
  everything is. Every return is made before any call is paid: what one dealer
  returns may pay another.
- **A transfer** is a multiple of `rounding`, up when the account posts it and
  down when it is returned. One that is less than `minimum_transfer` once
  rounded does not move.
- **A call is paid** from the cash free in the collateral currency at that
  instant: settled, less what is reserved and what pending payments need
  (ADR-0077's settled points 8 and 10). An order still working holds nothing
  back from it. Cash in another currency is not converted. What the cash covers
  of a call is paid, however little.

There is no notice period. A call is due at the step it is made at. The account's
own margin (`MarginTerms`) is called after its dealers', on what they left.

## 4. A call the cash cannot pay

It is recorded, and the agreement's `close_out` decides:

- `NONE`: nothing is dealt. The shortfall stands, and is called again;
- `REDUCE`: deals are offset, pair by pair in the order of `rates`, by the least
  that restores the initial requirement. A pair whose initial rate is zero is
  passed over: offsetting it frees nothing;
- `ALL`: every covered pair is offset.

An offsetting deal is a market order of each strategy whose deals it reduces, by
its own part, through allocation, risk and the OMS. It rests to its instrument's
next event, as a liquidation does (FUT-017). It is dealt in a priced forward of
the pair, of several the one most of the side was dealt in. Under `VALUE_DATE`
netting that forward must settle, dealt now, on the exposure's own date. While
one is working, none is placed again. Where there is no such forward, or
allocation or risk refuses the order, the call stands with no orders and is made
again at the next step.

(Completed before release, V44-F54, ADR-0097.) It is of a size the forward trades in,
lots and smallest order included, and no larger than one order of the run may be: the
rest is dealt at the next call. Several strategies' parts of it need be no order of
their own. A swap whose legs have waited past one instant does not stand in for it.

## 5. A covered deal is owed, not paid for

Its legs, its commission and an NDF's fixing are owed at the value date, as a
leg on a line is (ADR-0077 settled points 6 and 10). They hold nothing back from
a payment made before then. What holds the deal is its margin:

- an order that takes its pair's net further from nothing is refused unless the
  cash free in the collateral currency covers what would then be asked. The deal
  is taken at the market, so worth nothing when struck. Orders working may deal
  or may not, so each exposure is read at the larger of what every purchase and
  what every sale would leave;
- one that does not is never refused for margin, so a book short of collateral
  can always deal its way out;
- any other order paying in the currency leaves what the agreement may still
  call. A conversion or a delivery, which no strategy's order asks for, may not
  spend what is posted and is not held back for a call not yet made.

At its value date a leg settles from the cash then, a shortfall owed (ADR-0077
known limitation 1).

## 6. Where it is in the books

- `CashLedger.posted` holds what each dealer holds, and `reserved` counts it. So
  `available_cash` excludes it and no balance moves. It is negative when the
  account holds a dealer's cash, which it may use.
- Each transfer is a `COLLATERAL` ledger entry and a `CollateralMoved` event.
  Each call is an `FxMarginCall` on the risk log: what was required, posted,
  called and paid, and the orders placed.
- Each deal's ledger entries name its agreement, and hold each strategy's part.
- Buying power is less what is posted. So are `CashPosition.settled` and
  `.available`. A cash balance earns interest without what is posted;
  `BalanceBasis.COLLATERAL` is the balance a dealer pays interest on.
- The account's own margin (`MarginTerms`) is another creditor's. Its equity
  counts neither the covered deals nor what is posted against them.

## 7. What a configuration is refused for

- no instrument registry: it is what says an instrument is a forward;
- a forward both covered and on a line, or quoted the other way round;
- a covered NDF in an account that states no `ForwardValuationPolicy`: its loss
  could not be known before it is fixed;
- a collateral currency the run does not settle;
- a `close_out` that deals, in a run whose allocation refuses to sell short.

A restore is refused the same.

## 8. Persistence and identity

The agreements are in the account, so in the run's configuration, its identity
and its declared assumptions. An account stating one is written at ADR-0084's
versions, portfolio 6 and pipeline 10. One stating none writes what v4.3 wrote.

---

# Alternatives considered

- **Terms on the pair, beside `FxLine`.** Rejected: a threshold and a minimum
  transfer apply to everything a dealer holds, not to one pair.
- **Move the collateral out of the cash balance.** Rejected: equity would fall
  by it, or need a second asset to count it back. A reservation says the same.
- **Margin through `MarginTerms`.** Rejected: those margin positions, and a
  forward is none. The two have different creditors.
- **Net nothing.** Not offered: an offsetting deal would raise the requirement
  it is dealt to reduce, so no close-out could follow a call.
- **A default remedy.** Rejected (driver 1). The account-level margin
  liquidates; what an FX dealer does is in its agreement.
- **Return collateral only on request.** Rejected: it adds a choice nobody
  states. `minimum_transfer` limits it.

---

# Compatibility

- **Additive:** new names, and trailing defaulted fields on `Account`,
  `CashLedger`, `CashPosition`, `PendingSettlement` and `PortfolioSnapshot`. One
  member is appended to `TransactionType` and one to `BalanceBasis`.
- **Nothing moves without an agreement**: no figure, identity or payload byte.
- **An older release refuses** a book that states one, by its version.

---

# Known limitations

1. **Collateral is cash in one currency.** Securities, another currency and a
   haircut on either are not modelled. A dealer that takes them is stated at
   what it would take in cash.
2. **One rate a pair.** A rate that rises with the tenor is not stated. The
   caller states the pair at the highest that applies.
3. **An offset under `PAIR` netting leaves both deals open** to their own dates,
   needing no margin and still exchanging their currencies.
4. **A call may take the cash a working order was accepted on**, since an order
   holds nothing back from it. That order's fill then stops the run, as any fill
   the cash cannot pay does.

# Consequences

- A hedge costs the cash it ties up, and a loss is felt when it is called.
- A researcher who does not know the dealer's terms has to find them, or state
  an assumption where a reader will see it.
- `tests/unit/portfolio/test_fx_margin.py` and
  `tests/integration/test_fx_margin_in_a_run.py` hold the figures above by hand,
  and `examples/96_value_and_margin_forwards_before_they_settle.py` holds two
  deals on margin to 30 September, once with the cash for its calls and once
  without.
- What another payment may spend of cash a line or a margin agreement owes later
  is one rule. Building it found three payments that did not read ADR-0077's
  (V44-F22, that ADR's settled point 12).
