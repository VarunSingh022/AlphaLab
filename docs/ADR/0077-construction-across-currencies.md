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

# Compatibility

- Additive. A strategy declaring no conversion is what it was, bit for bit,
  and so is a pair declaring no line.
- No identity, digest or persisted byte moves.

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
