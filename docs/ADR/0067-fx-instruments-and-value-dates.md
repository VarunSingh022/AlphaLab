# ADR-0067: FX Instruments and Value Dates -- a Currency Deal Is Two Currencies

## Status

**Accepted** (2026-11-23), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10). It is the
record the v4.3.0 plan needs before M10 (plan section G.2 and G.3, engine N15,
gap GAP-23, workstream WS-27, scenario S-05, acceptance GR-3). It reverses no
accepted decision. It narrows how a `FOREX` instrument may be booked, by an
addition a record declares; a record that declares nothing is booked as it
always was.

---

# Context

**An FX trade is booked as units of a pair (GAP-23).** `economics_for` books
a `FOREX` record that declares no economics as a cash equity
(`instrument/economics.py`). Buying a million EUR/USD at 1.08 holds a million
"units" of the pair, valued in USD at its price. It moves 1.08 million USD of
cash and no euros. The account never holds the currency it bought. Its euro
cash, its exposure in euros, and the cash a forward will move on its value
date are all wrong, or absent.

**What the account already models.**
- **Settlement truth is per currency and permanent; reporting converts on
  demand** (nowandfuture section 14, invariant 4). Cash is kept per
  currency, and a converted figure uses a supplied rate with provenance
  (`portfolio/fx.py`, ADR-0020).
- **No triangulation, no implicit inversion, no invented rate (AC-17).** A
  cross goes through a currency the caller names.
- **Trade-date booking with pending settlement (FUT-015).** A fill moves cash
  at its instant. A market whose trades settle later records each fill's
  settlement instant from a declared rule and the venue's calendar, and keeps
  unsettled credits and debits apart from settled cash.
- **An exchange's legs may be delivered after its effective instant
  (FUT-037).** Each undelivered leg is a ledger transaction of its own,
  pending until its delivery instant.
- **Settlement dates count trading days of a supplied calendar**
  (`conventions/settlement.py`). The calendar is taken by the
  `TradingDayCalendar` protocol, so `conventions` imports nothing but
  `common`.
- **Package intents (ADR-0062).** Several legs trade as one order, all or
  none, at one instant.

**What FX needs that nothing states.**
- **Value dates by both calendars.** Spot settles a stated number of
  business days after the trade, counted where both currencies' markets are
  open: T+2 for most pairs, T+1 for some. Pairs against the US dollar, and
  some crosses, also respect the US calendar on the value date. None of this
  is a property of a pair's name, so it is declared, never inferred (plan
  G.3).
- **Forwards** settle at a later value date, either stated outright or as a
  tenor from spot under a business-day convention and an end-of-month rule.
- **Swaps** are a near deal and a far deal in opposite directions. A
  **rollover** is a swap that moves a position's value date.
- **Non-deliverable forwards (NDFs)** deliver no base currency. On a
  declared fixing date they settle the difference between the contract rate
  and a fixing, in a declared settlement currency. The fixing comes from a
  declared source, and is refused when absent or stale.

# Decision

## 1. A declared FX deal books two currencies

- **`FxTerms`** joins `OptionTerms` and `FutureTerms` on `InstrumentRecord`,
  outside its identity key. It declares:
  - the base and quote currencies, each an ISO 4217 code, distinct;
  - the deal's kind: `SPOT`, `FORWARD` or `NDF`;
  - its value-date rule (section 2);
  - for an NDF, its fixing (section 4).
- **A fill of a record that declares `FxTerms` is an exchange of two
  amounts.** Buying `q` at price `p` credits `q` of the base currency and
  debits `q x p` of the quote currency. Selling does the reverse. Each amount
  is rounded once to its currency's minor unit, half-even, under
  `ACCOUNTING_CONTEXT` (AC-18). Each is a cash leg pending until the deal's
  value date, as FUT-015 and FUT-037 already book pending legs.
- **The account holds currencies, not pairs.** A deal leaves no position in
  the pair: what it leaves is cash in two currencies, settled or pending.
  Its value in any currency is reported by converting those balances with
  supplied rates, on demand. Nothing converts at fill time (invariant 4), and
  nothing triangulates (AC-17).
- **A record that declares no `FxTerms` is booked as it always was**, as
  units of a cash equity. Every existing run keeps its identities, digests
  and bytes, so the old booking stays available to any run that wants it
  (WS-27's migration line).

## 2. Value dates, declared and computed in `conventions`

- **`ValueDateRule`** states:
  - the spot lag, in business days;
  - the calendar of each currency;
  - whether the US-dollar rule applies, with the US calendar it reads;
  - for a forward, an outright value date, or a tenor in months or weeks
    from spot, with a `BusinessDayConvention` (following, modified
    following, preceding) and an end-of-month rule.

  None has a default (AC-12).
- **The computation lives in `alphalab.conventions`**, beside day counts and
  settlement rules: the business-day and value-date rules are WS-13's N21
  items, which M10 completes. It takes each calendar by the
  `TradingDayCalendar` protocol, as `settlement_date` does. So `conventions`
  still imports only `common`, and a run's calendars may come from packs
  (ADR-0059) or from the researcher.
- **What the calendars must state is refused when absent.** A currency's
  calendar the rule needs but no one supplied is refused, never assumed open
  (plan G.1).

## 3. Forwards, swaps and rollovers

- **A forward is a deal whose value date is later.** Its legs stay pending
  until then. Before it settles, it is valued as its two pending amounts
  converted at supplied rates, undiscounted. That valuation is stated, and
  discounting at a curve is ADR-0065's, declared when a run wants it.
- **A swap is a package of two deals** (ADR-0062): the near leg and the far
  leg, opposite in direction, traded as one order at one instant, all or
  none. Its legs are ordinary declared FX deals with their own value dates.
- **A rollover is a swap a strategy states**: it closes the near value
  date's exposure and opens the far one's. It moves cash in both currencies
  exactly as its two legs say. The engine rolls nothing on its own.

## 4. NDFs settle the difference, at a declared fixing

- **An NDF declares** its settlement currency, its fixing date (from a stated
  lag before the value date, under the rule's calendars) and the name of its
  fixing source.
- **At its fixing it books one amount.** That amount is
  `notional x (fixing - contract rate)` in the settlement currency, with the
  sign of the deal's direction, pending until the value date. No base
  currency moves at any point.
- **The fixing is a supplied rate.** It is an `FxRate` with provenance, from
  the named source, as of the fixing instant. A missing, stale or
  future-dated fixing is refused, as every conversion's rate is
  (ADR-0020), and the run stops with the reason rather than settle at an
  invented rate.

## 5. What is recorded

- `FxTerms`, `ValueDateRule` and the NDF fixing are persisted with the
  instrument registry, outside the record's identity key, and written only
  when declared. A registry that declares none keeps its bytes and its
  digest.
- Each leg is a ledger transaction with the settlement metadata FUT-015
  already writes. So what is pending at any instant follows from the ledger
  alone, and a restored run rebuilds the same index.
- `execution_assumptions` and a fingerprint gain nothing. FX booking is a
  property of the instrument, not of the execution model.

# Settled at implementation (2026-11-23)

1. **Value dates** (`alphalab.conventions.business_days`).
   - **Two lists of calendars, not a US-dollar flag.** `ValueDateRule` states
     its spot lag and two tuples of calendars: those a counted day must be
     open in, and those the value date must be open in. Section 2's "whether
     the US-dollar rule applies" is stated by what the lists hold:
     - a common USD pair counts in the other currency's calendar alone, and
       settles where both are open;
     - a common cross counts in both its currencies' calendars, and also
       settles on a US business day.

     No rule reads a pair's name. A market whose convention differs states
     its own lists.
   - **Spot** counts the lag in the counted calendars, then rolls forward to
     the first day every settling calendar is open. **A forward** adds its
     tenor to spot, under a stated `BusinessDayConvention` and end-of-month
     rule, against the settling calendars.
   - **Conventions** are ISDA 2006 section 4.12's following, modified
     following and preceding, and `UNADJUSTED`, a stated choice for the dates
     a contract leaves alone. A tenor's months clamp to a shorter month.
     Under the end-of-month rule, a start on its month's last business day
     lands on the last business day of the month reached.
   - **Tests.** `tests/unit/conventions/test_business_days.py` holds each
     convention at a weekend and at a month's end. It also holds:
     - the end-of-month rule, stated and not;
     - a USD pair whose value date the Fourth of July moves, and which
       Thanksgiving the day before spot does not delay;
     - a cross that settles on a US business day;
     - a one-day lag, and forwards from a month's last business day;
     - a `MarketCalendar` read as a calendar;
     - every refusal.
2. **FX terms on the record** (`alphalab.instrument.terms`).
   - **Calendars are named by id.** The registry is persisted, and a calendar
     is the run's, from a pack (ADR-0059) or the researcher. So the record's
     `FxValueDateRule` names each calendar by its `calendar_id`, and the run
     resolves it to section 1's `ValueDateRule` with the calendars it
     declares. A value date that needs an id the run does not declare is
     refused.
   - **The record is the pair, priced in its quote.** A record that declares
     `FxTerms` is a `FOREX` record whose currency is the quote. Its economics
     are a cash equity's or none, so one unit is one unit of the base
     currency.
   - **The rule's shape is checked where it is declared.**
     - Spot states no later date.
     - A forward or an NDF states exactly one of an outright date and a
       tenor, and a tenor states its convention and end-of-month rule.
     - An NDF states its fixing, which settles in one of its two currencies.
       No other kind has a fixing.
   - **Persisted by name.** `FxKind` and `BusinessDayConvention` are written
     by member name and pinned (ledger PER-004). A tenor is written by its
     label and a date in ISO form. A record that declares no terms writes
     `null`, as before.
   - **Tests.** `tests/unit/instrument/test_fx_terms.py` holds each kind on
     its record, every refusal, and the codec's and the registry snapshot's
     round trips.
   - **Beside a corporate action.** A split or a holding exchange checks each
     contract a book holds or works for a deliverable it changes. It passes
     over an FX pair, which delivers none
     (`tests/unit/runtime/test_fx_pairs_beside_corporate_actions.py`).
3. **Two-currency booking** (`PortfolioEngine.apply_fx_deal`, the execution
   pipeline).
   - **What a deal books.** Two ledger transactions of a new type, `FX_LEG`,
     one per currency, and one `FxDealBooked` event. It books no position and
     realizes nothing. Each leg's quantity is its cash, rounded once to its
     currency's minor unit. The commission is in the quote, the pair's price
     currency, and moves with the quote leg. Both legs name the deal by its
     base leg's transaction id (`FX_DEAL`) and carry its value date
     (`VALUE_DATE`).
   - **Trade-date cash, pending to the value date.** Both legs move
     trade-date cash at the deal, as every fill does (FUT-015), and are
     pending until the value date's instant. So the base currency received is
     not cash to spend until then, and the quote paid is committed at once.
     The pending index follows from the ledger, so a restore rebuilds it.
   - **The value date in a run.**
     - The trade day is the session of the listing venue's calendar the fill
       belongs to, or the local date outside one.
     - The rule's calendars are found by `calendar_id` among those
       `VenueCalendars` declares, a venue's or the default. One id names one
       calendar.
     - The instant is the value date's first open in the venue's calendar,
       as a T+n settlement's is.
   - **Refused before an order exists**, and refused at a venue's fill:
     - a pair whose base currency the run does not settle (`also_settles`);
     - a calendar the rule names that the run does not declare;
     - an outright date before the trade day, or not a business day of every
       calendar the deal settles in;
     - a value date the venue does not trade on;
     - an NDF, until section 4's fixing is booked.
   - **Funded, not financed.**
     - A deal is refused before an order exists when the currency it pays
       cannot cover it by its value date: the quote for a purchase, the base
       for a sale. This is ACC-017's rule for a purchase in a book settling
       several currencies, with one extension. The currency's cash counts,
       less what is reserved, less working orders that pay in it, less
       credits not yet received. A credit that arrives by the deal's own value
       date counts: a forward maturing that day delivers what the deal pays,
       which is how a rollover's near leg is paid.
       - **Read along their dates since ADR-0077** (2026-11-29, settled point
         8). A pending debit holds back only what the credits arriving by its
         own date leave unpaid, for a deal and for every other payment in the
         currency. A later debit that a credit pays holds back nothing.
       - **Amended in v4.4.0 (V44-F40).** A working order holds back what it
         pays when it fills. A non-deliverable forward's exchanges nothing until
         its fixing, and a future's or a perpetual's settles by variation, so
         neither holds back anything here. Each was counted at its whole value.
     - A venue's fill the cash cannot pay stops the run with
       `InsufficientFundsError`, since a fill that happened cannot be
       declined. *Amended in v4.4.0 (V44-F59): for that very reason it is
       booked, and the leg it pays is owed (ADR-0033).*
     - A record declaring `FxTerms` may state a lot or a minimum notional. A
       settlement rule, margin terms or borrow terms beside its FX terms are
       refused: a deal settles by its own rule, and it leaves no position for
       a margin model or a borrow to read.
   - **Risk.** The gate judges an FX order as any order, on the notional it
     projects, except that a sale spends no buying power: it opens no short,
     and what it pays is the base, held by the rule above.
   - **What it costs a run without FX.** `InstrumentRegistry` indexes its
     pairs (`fx_pairs`), as it indexes its margined records. Every FX check
     reads the index first, so a registry declaring no pair pays one
     emptiness check for each.
   - **Strategy books.** The allocation records each strategy's dealt amount
     per pair, as it does for any instrument. So a sale in a pair a strategy
     has not bought is a short under the allocation constraints.
   - **Persisted.** `FX_LEG` and the `FxDealBooked` tag are pinned (ledger
     PER-004). A book with no FX deal writes what it always wrote.
   - **Tests.** `tests/unit/portfolio/test_fx_deals.py` holds the amounts,
     the rounding, the pending legs, the ledger and the snapshot, the
     identity per currency, and the refusals.
     `tests/integration/test_fx_booking.py` holds GR-3's booking: a forward
     three months from a spot the Fourth of July moved, cash per currency by
     hand, the legs pending to the value date's open, the dollar valuation
     at the supplied rate, a sale paid by the euros a forward delivers that
     day and one valued earlier refused, and the other refusals.

4. **Rollover as a swap** (the execution pipeline, ADR-0062's packages).
   - **A swap is a package of two FX deals.** It is placed whole or refused
     whole, and each leg books as section 1 books a deal.
   - **Each FX leg is refused as a single FX order is**, before any leg
     exists: a pair the run cannot trade, a value date it cannot find, and a
     currency that cannot pay the leg by its value date. The package's other
     legs count: what they pay in the currency is committed with the leg, and
     what they receive in it by the leg's value date pays it. So a fully
     invested roll's far leg is paid by its near leg's proceeds.
   - **Legs are placed in settlement order.** A package's legs are booked at
     its fill in the order it places them, each paying from the cash the
     legs before it left. An FX leg is placed by its value date, and any
     other leg first, at once. So a swap's near leg is booked first, whatever
     order the strategy names the legs in. A package with no FX leg keeps its
     order.
   - **An FX deal spends no buying power, on either side.** Settled point 3
     exempted a sale. A purchase is exempted too: the buying-power gate is a
     base-currency sum of the book's cash, and it cannot see a credit that
     arrives by the deal's value date. What a deal pays is held by the
     per-currency rule instead, which can. The gate's other limits still
     judge the order's notional. (Amended in v4.5, V45-F63: an instrument's own
     limit counts the pair's open deals, and a currency may have a limit. ADR-0123.)
   - **Tests.** In `tests/integration/test_fx_booking.py`, GR-3's rollover:
     - a forward bought on 2 July is rolled on 3 October, its near leg at
       spot for 7 October and its far leg for 7 January;
     - cash in each currency is checked by hand;
     - on 7 October the euros arrive and leave, and the roll's gain arrives
       in dollars;
     - the far leg costs more dollars than the book held, and the near
       leg's proceeds pay it;
     - named far leg first, the swap still books its near leg first.

     Each of the three rules above was removed in turn, and the tests failed
     each time.

5. **NDF settlement** (`PortfolioEngine.apply_ndf_deal` and `fix_ndf`,
   `ExecutionPipeline.fix_ndf`, a backtest's `ScheduledFixing`).
   - **At its trade** an NDF moves no currency but its commission. The
     commission is in the quote, the pair's price currency, as every fill's
     is. Its deal is one `FX_LEG` with no cash of its own, recording what its
     fixing needs: the notional, the rate, the fixing date and the
     settlement currency. (Amended in v4.4, V44-F56: the commission is owed
     whether or not the account holds the quote, where a deal was refused for
     want of it. ADR-0097.)
   - **The fixing date** is the fixing lag, in business days, before the
     value date, in the calendars the deal settles in
     (`subtract_business_days`). A deal struck after its own fixing date is
     refused.
   - **The fixing is supplied**, as an `FxRate`. It must be:
     - the pair's own rate, base to quote, never inverted or crossed
       (AC-17);
     - from the source the deal names;
     - true on the deal's fixing date, by the venue's calendar;
     - no later than the instant it is booked.

     Every open deal in the record that fixes that day is fixed by it. A
     rate of another day is refused. (Amended in v4.5, V45-F62: one a schedule
     supplies is passed by. A source publishes every day, and which days matter is
     what the strategy dealt. A deal no rate fixed stops the run at its value date,
     as it did.)
   - **The amount.** It is `notional x (fixing - rate)` in the quote. Paid in
     the base, it is divided by the fixing: the market's
     `notional x (1 - rate / fixing)`. Section 4's formula is the quote's
     case. It is rounded once, half-even, to the settlement currency's minor
     unit, and realized in that currency. A gain is credited, and a loss is
     owed whether or not cash covers it, as a variation margin is. It is
     pending until the value date.
   - **A missing fixing stops the run.** An unfixed deal stays on the
     pending index past its value date (`PendingSettlement.fixes_on`). The
     market step that finds one at or past its value date refuses, with the
     reason, and a fixing after the value date is refused too. Nothing
     settles at an invented rate.
   - **Settled currencies.** An NDF needs its settlement currency settled,
     not its base. Its quote is settled as its record's currency, for its
     price and its commission.
   - **Persisted.** The `NdfDealt` and `NdfFixed` tags are pinned (ledger
     PER-004). `fixes_on` is derived from the ledger, and a restore rebuilds
     it.
   - **Tests.**
     - `tests/unit/portfolio/test_ndf_deals.py` holds the deal, the fixing
       paid in the base and in the quote with half-even rounding, the
       pending amounts, the rebuilt index and the snapshot, and the
       refusals.
     - `tests/integration/test_ndf_settlement.py` holds a USD/INR NDF by
       hand. It is struck on 2 July, spot is moved by the Fourth of July, it
       fixes on 5 August at a scheduled 84.00, and it settles 5,952.38 USD on
       7 August. It also holds each refused fixing, and a deal that reaches
       its value date unfixed.

# Compatibility

- Additive. A new terms kind, value-date rules and business-day conventions
  in `conventions`, an NDF fixing, and two-currency booking for a record that
  declares FX terms.
- No identity, digest or persisted byte moves for any run, registry or
  record that declares none.

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

1. **A financed FX deal** (settled point 3). An FX deal is paid from cash the
   account holds. Margin terms on a declared pair are refused, because the
   margin model reads positions and a deal leaves none, so a financed deal
   would carry no requirement. Margining FX exposure by its pending legs is
   not built in v4.3.0. A run that needs a currency it does not hold funds it
   first, by `ExecutionPipeline.fund` or by a spot deal.
   - **Narrowed by ADR-0077** (2026-11-29, settled points 5 to 7). A pair may
     declare an `FxLine`, the most its deals may leave one currency owing
     beyond its cash, so a currency hedge sells forward what a book holds in
     securities. A line is a limit, not a margin, and margining a pending leg
     stays unbuilt.
   - **Settled in v4.4** (2026-12-23, ADR-0085). An account may state a dealer's
     margin agreement on its forwards: collateral is posted, called and
     returned, and an unpaid call answered as the agreement says. An account
     stating none is funded, or dealt on its line, as above.
2. **An NDF before its fixing** (settled point 5). An NDF is in the book at
   nothing until it is fixed: no position holds it, and nothing of it is
   pending but its commission. Its gain or loss enters the book at the
   fixing, so the equity curve does not show it from day to day before then.
   A deliverable forward is valued throughout, by its two pending amounts
   (section 3).
   - **Settled in v4.4** (2026-12-23, ADR-0084). An account may state how its
     forwards are valued before they settle, at forward rates the caller
     supplies. An account stating nothing is valued as above.

# Consequences

- An FX forward books cash in two currencies with a holiday-adjusted value
  date, and the account's cash per currency equals a hand calculation (GR-3).
- A carry book of forwards rolled as swaps can be researched as a strategy
  (S-05).
- A currency-hedged construction across markets can hold its hedges as what
  they are (S-14, with ADR-0065 and ADR-0066).
- Not here: FX options beyond the `options` engine, and vendor rate feeds.
