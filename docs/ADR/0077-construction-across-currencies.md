# ADR-0077: A Construction Across Currencies -- Prices Converted at Stated Rates, Hedges Held as Deals

## Status

**Accepted** (2026-11-29), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10). It is the
record plan scenario S-14 needs at M10: "the cross-market multi-asset
portfolio with a currency-hedged construction certified", accepted with FX,
futures and rates. M9 delivered the certified construction and the
`CapitalRule` protocol a hedged book's rule satisfies (ADR-0063). The
currency-hedged construction is M10's (workstreams WS-12 and WS-27). It
extends ADR-0063 section 6 and reverses no accepted decision.

---

# Context

**A rebalancing strategy weighs its book in one currency.** It values each
position at its own price times its multiplier, over its capital, and sizes
each target the same way (ADR-0063 section 6). ADR-0063 settled that capital
is a rule, `AccountEquity` "in a stated currency, which converts nothing". A
universe priced in dollars, sterling and yen would add the three as one
number: every weight wrong by an exchange rate, and nothing refusing it.

**No exchange rate reaches a strategy.** A strategy's context exposes prices,
history, orders, the portfolio and the universe, and no rate table. What it
does see is an FX record's price: a pair declaring `FxTerms` is quoted like any
instrument, at its quote currency per unit of its base (ADR-0067).

**A hedge is a deal.** An FX forward is booked as the two currencies it
exchanges, each pending until its value date. The account holds currencies,
not a position in a pair (ADR-0067).

# Decision

## 1. A strategy states its currency, and how each other currency converts

`CurrencyConversion` states the currency the strategy's capital and weights
are in, and for each other currency its assets are priced in, the FX record
whose price converts that currency into it. `RebalancingStrategy` takes it as
`conversion=`. Without one, the strategy is what it was: one currency, which
converts nothing.

- The record named for a currency is a pair of that currency and the
  strategy's. Quoted in the strategy's currency, its price multiplies a price
  in the other; quoted the other way, it divides one. Its declared terms say
  which, so nothing is inferred from a symbol.
- Nothing else converts. A rate is not triangulated through a third currency,
  inverted from a pair the strategy did not name, or held over from an
  earlier slice.

## 2. At a slice

- Each asset's price is converted into the strategy's currency by its
  record's currency's rate, at the slice. The weights, the targets and the
  view a model reads are all in the strategy's currency. The view also
  carries the rates it used.
- An asset priced in a currency the conversion does not state is refused, by
  name. So is a named record that is not that currency's pair with the
  strategy's.
- A slice where a stated rate has no price is one where the strategy does not
  rebalance, as a slice where one of its positions is unpriced is.

## 3. What a construction across currencies chooses

A construction chooses exposures in the strategy's currency. Whether a
foreign position's currency is hedged is the researcher's, stated in two
places:

- **the model**, which states its returns: a hedged construction reads each
  foreign asset's return in its own currency, the currency's move hedged away;
- **the hedging rule**, which holds the hedge.

## 4. Hedges are held as what they are

A currency hedge is FX forward deals (ADR-0067): each sells forward the
currency a position is worth, books two currency amounts pending to its value
date, and is rolled as a swap. A rates hedge is a swap by its terms
(ADR-0065), and an index hedge a future by its own (ADR-0066). None is turned
into a weight. A hedging rule is a strategy of the run beside the
rebalancing strategy, and each strategy's book is its own (ADR-0063).

## 5. Capital

`AccountEquity` still converts nothing. A book across currencies states
`FixedCapital`, a mandate's size, or its own `CapitalRule`, reading what it
needs from the slice's context.

# Settled at implementation (2026-11-29): the conversion

Building sections 1 and 2 settled four points, held by
`tests/unit/rebalancing/test_currency_conversion.py`.

1. **`CurrencyConversion`, in `rebalancing.currency`**, states the currency and
   a mapping from each other currency to an FX record's asset id, kept in
   order. Each currency is an ISO 4217 code. The strategy's own currency is
   given no rate, and each record is named.
2. **A rate is read from a spot pair's price**, by its declared `FxTerms`: as
   quoted when its base is the converted currency and its quote the
   strategy's, its reciprocal in the accounting context the other way. A
   forward's price is a rate for a later value date, so a pair that is not
   `FxKind.SPOT` is refused, as is one of other currencies or a record that
   declares no FX terms.
3. **The strategy converts each priced asset at its record's currency's rate**,
   reading each rate once a slice. It records in the view only the currencies
   it converted. A currency without a stated rate is refused when an asset
   priced in it is first priced. A stated rate without a price ends the slice
   with no rebalance, as an unpriced position does.
4. **Nothing persisted moves.** The conversion is configuration, not state, and
   `RebalanceRecord` is unchanged, so the strategy's state version is the same
   and no stored state needs reading anew. `RebalanceView.rates` is appended
   with an empty default.

# Settled at implementation (2026-11-29): a hedge on a line

Building section 4 found that a currency hedge could not be placed. An FX
deal is paid from the currency's own cash (ADR-0067 settled point 3), and a
hedge sells forward the currency a book holds in securities, not cash, so the
sale was refused. ADR-0067 known limitation 1 had deferred a financed deal.
This record narrows it, with three points held by
`tests/integration/test_fx_lines.py`.

5. **A pair on a line deals on credit.** `FxTerms.line` is an `FxLine`: the
   currency deals in the pair may owe, its base or its quote, and the most
   they may owe in it, outstanding. A leg paid in that currency is owed on the
   line, not paid from cash. It is refused before an order exists only if what
   the pair's deals already owe in the currency, still pending, and the leg
   together exceed the line, naming it, whatever the cash. A leg paid in the
   pair's other currency is funded as before. A line is refused on an NDF,
   which exchanges nothing.
6. **Owed, not spent.** A leg on a line leaves trade-date cash at its deal, as
   every leg does, but nothing was paid: it is owed at its value date. So every
   other payment in the currency counts it back until then:
   - a purchase's coverage (ACC-017) and a funded deal's (ADR-0067 settled
     point 3) both add it to the cash they may spend;
   - the risk gate's buying power, in the base currency, adds it back too:
     trade-date cash, less proceeds not yet received, plus what a line owes;
   - a purchase that spends it is booked as the obligation it leaves, as a
     financed debit is (FUT-018), and only when the cash alone falls short.

   This is how a hedge works: the sterling a book holds buys its shares, and
   the forward sells it for December. S-14's construction was refused on
   buying power until the risk gate counted it back too. A funded deal's
   debit stays earmarked, since its cash is what pays it, so a run declaring
   no line books exactly as before.
7. **A line is a limit, not a margin.** Nothing is required against it, and no
   interest is charged on a deficit unless the run declares it. At its value
   date a leg on a line settles from the cash then; a book that spent it
   meanwhile owes the shortfall, recorded as an obligation is (known
   limitation 1). Margining a pending leg remains unbuilt (ADR-0067 known
   limitation 1, narrowed).

# Settled at implementation (2026-11-29): a debit paid by the credits due with it

S-14's end-to-end reconciliation found two of the construction's purchases
missing from the hedged run, and from no other: July's of a New York share and
September's of the note. Each was refused by a purchase's coverage (ACC-017),
the book able to pay 1,426,149.04 dollars of 1,521,353.38 in July and none in
September. The rebalancer subscribes to slices and fills, so neither refusal
reached it. This record settles one point, held by
`tests/integration/test_pending_cash_by_date.py` and by S-14's test.

8. **A pending debit is paid at its date, by every credit arrived by then.**
   Each time the hedging rule cut its hedge back it bought sterling, or sold
   dollars, forward for 17 December: a funded dollar debit. ADR-0067's rule for
   a deal counts the credits that arrive by its value date, so each cut was
   placed, paid by the dollars its earlier sales bring the same day. A
   purchase's coverage and the risk gate's buying power held every such debit
   back in full, so each cut left the book less to buy with. Every payment in a
   currency now reads its pending entries one way, along their dates:
   - each entry moves the currency's cash at its settlement instant, a credit
     up and a debit down;
   - added in that order, their running sum falls lowest somewhere at or after
     the payment's own instant, which is now for a purchase and the value date
     for an FX deal;
   - that lowest is what the entries leave the payment of the cash settled now.

   So a debit that credits arriving by its date pay holds nothing back, and
   one due before them holds back what it pays. A credit still pays nothing
   before it arrives, so proceeds not yet received are not spent (FUT-015). A
   leg a line carries is left out, owed on the line (settled point 6). The
   risk gate's buying power, in the base currency, counts back what the
   credits pay of the funded debits, each currency's converted on its own. A
   run in which no credit arrives by a debit's date reads exactly the figures
   it read before.

# Settled at implementation (2026-11-29): S-14 end to end

9. **S-14 is example 88**, on `examples/_hedged_book.py`'s book. It holds two
   equities in each of New York, London and Tokyo on the pack's calendars, a
   two-year US Treasury note quoted per 100 of face, and a December index
   future, through a synthetic 2025.
   - **The construction.** Every month it is constructed at minimum variance
     in dollars on fixed capital, eight times from April, each certified. Its
     model reads each foreign asset's weekly return in its own currency.
   - **The hedging rule** is a strategy beside the rebalancing strategy. At
     each forward quote it reads each foreign currency's net holding: its cash
     with the pending legs, and its shares. When the holding is beyond a stated
     tolerance it deals the pair's forward on its line, to a value date after
     the year's last close.

   `tests/integration/test_hedged_book_end_to_end.py` holds:
   - every rebalance at the first slice of its month, solved again and held
     to every constraint without the solver;
   - each foreign price converted at the slice's spot by the pair's
     quotation, and each foreign asset's covariance its local weekly returns,
     by hand;
   - at every rebalance the account holding the last targets. This
     reconciliation found settled point 8;
   - every leg pending to 17 December, each line owing its deals' sales and
     within it, and every deal asked for before the last forward quote filled
     at the next;
   - hedged and unhedged, the construction filling alike, fill for fill, and
     each currency's cash differing by exactly the hedge's legs;
   - at the end, each currency's net holding within tolerance, counting the
     deal asked for at the last forward quote, which no later quote fills.
     Sterling's is the last check's reading and London's last close after it,
     by hand.

   The markets are synthetic, so nothing here says whether hedging pays.
   Planted faults were each caught by their own effect: a purchase holding
   every funded debit, buying power without a line's owed legs, and a pair
   quoted the other way multiplied. Buying power without the credits that pay
   a debit does not bind in this book, and
   `tests/integration/test_pending_cash_by_date.py` catches it.

# Corrected in v4.4.0 (2026-12-23): a line's leg once it settles

Building the margin of ADR-0067's forwards on settled point 8 found three
defects, all in v4.3.0. The first two are held by
`tests/integration/test_pending_cash_by_date.py`, the third by
`tests/integration/test_cash_owed_later.py`.

10. **From its value date on, a line's leg is gone** (V44-F20). Point 6 counts
    the leg back "until then". Point 8's path left it out at every date, and
    still counted the credit that pays it. A hedge sold on a line and bought
    back for the same day therefore read as a million euros still to come. A
    deal paying later was passed on them, and booking it stopped the run. A
    purchase was passed on cash a later funded deal had earmarked. The path
    now carries the leg to its date:
    - a payment made at or after the leg's date is made from what the leg left;
    - a payment made before it is not held back by the leg, as point 6 says;
    - what has arrived since the payment pays the leg before it pays a later
      debit, so that debit still finds the cash it earmarked.
11. **A funded deal is booked by the rule it was passed by** (V44-F21). Point 6
    lets a funded deal, like a purchase, spend what a line has not yet taken.
    Only the purchase was booked as the obligation it leaves. The deal was
    booked as paid from cash that was not there, and stopped the run. Both are
    now booked by one test: the cash alone falls short, and what lines still
    owe after the payment's own date makes it up.
12. **Every payment reads one rule** (V44-F22). Point 6 says every other payment
    counts a line's leg back. Three did not:
    - a conversion was refused beyond the trade-date cash;
    - a delivery an option, a package or a forward takes in was refused as one
      the cash did not cover, or read as financed on margin where its
      deliverable declares terms;
    - a purchase was held back by a deal still waiting to be owed on a line,
      which holds nothing back once it is dealt. A funded sale of the purchase's
      own currency still waiting was not counted at all, so both were passed and
      the second to fill stopped the run.

    A conversion and a delivery now count the leg back, and are booked as the
    obligation they leave where the cash alone falls short. A purchase counts
    every waiting order that would pay its currency, and none owed on a line.

# Compatibility

- Settled points 10 and 11 correct v4.3.0. A run that declares no line is what
  it was. One that does can now have an order refused that v4.3.0 passed, only
  where a credit arriving by a line's leg's date was counted for a payment
  after it, or for a purchase a later funded deal was left short by. A run
  that met point 11, or point 10's later deal, never completed.
- Settled point 12 passes payments v4.3.0 refused in a run that declares a line.
  In any run it can refuse a purchase v4.3.0 passed: only beside a funded sale of
  the purchase's own currency still waiting, where the two together are more
  than the cash.
- Additive. A strategy declaring no conversion is what it was, bit for bit,
  and so is a pair declaring no line.
- Settled point 8 changes what a payment may spend only where a pending
  credit arrives by a pending debit's date, and only to let it spend more:
  nothing refused before is refused now. Elsewhere every figure is the one it
  was, buying power to the cent. Every identity and digest the suite pins held
  under it.
- No persisted format moves, and no configuration's identity. A run's result
  moves only where settled point 8 lets a payment spend more.

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

1. **A line's leg settles from the cash at its value date** (settled point 7).
   The line bounds what is owed when a deal is struck. Cash spent before the
   value date leaves the settlement short, and the shortfall is owed, recorded
   as every obligation is, not refused. A hedging rule rolls its forwards
   before they settle, as S-14's settles after the run's last close.

# Consequences

- S-14's cross-market, multi-asset book can be constructed in one currency
  with its weights right, its FX hedges held as deals, and every rate it used
  named.
- Not here: a rate table inside a strategy's context, triangulation, and a
  construction whose objective prices the hedge itself.
