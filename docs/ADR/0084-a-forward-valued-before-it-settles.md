# ADR-0084: A Forward Valued Before It Settles -- at Forward Rates the Caller Supplies, by a Policy the Account States

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0067's known limitation 2 (ledger LIM-017, workstream W24) and reverses
nothing in it: an account that states no policy values its forwards as ADR-0067
does.

---

# Context

**A non-deliverable forward is in the book at nothing until it is fixed**
(ADR-0067, settled point 5). No position holds it and no cash moves, so its gain
or loss arrives in one day, at the fixing. The account's daily figures are then
those of another book. The equity curve is flat for a month and jumps. Its
returns, their volatility and the drawdown leave out every loss the deal
carried. A drawdown limit, a daily loss limit and a margin requirement read an
equity that does not know of it.

**A deliverable forward is in the book at spot.** Its two pending amounts are
converted at the spot rate, undiscounted (ADR-0067 section 3). That is what the
amounts are worth today, not what the deal is: a currency bought forward below
spot shows its whole discount as a gain on the first day.

**The engine holds no forward rate.** Its table holds spot rates. Marking a
forward at spot would misstate it by the carry it is traded for, which is why
v4.3.0 left the first case at nothing and said so.

---

# Decision drivers

1. **AlphaLab supplies no rate.** Every forward rate and every discount factor
   is the caller's, with its instant and its source, or the valuation refuses.
   Nothing is derived from interest rates, inverted, crossed or extrapolated
   (ADR-0020, ADR-0067).
2. **Valuing is a choice the account states.** It changes the equity curve, so
   it changes the run's result and its identity. A run that does not ask for it
   keeps both (D-01).
3. **An account is worth one figure.** Equity, net asset value, margin equity,
   the risk engine's marks and a trading environment's reward read the same one.
4. **The last mark and the fixing agree.** A deal marked at `F` is worth exactly
   what a fixing at `F` books.
5. **An equity that cannot be stated is not stated.** A missing input stops a
   valuation as a missing spot rate does. It never becomes a zero.

---

# Decision

## 1. Forward rates and discount factors are supplied, dated and attributed

`alphalab.portfolio.forwards`:

- `FxForwardCurve(base, quote, points, as_of, source, derived)` is one pair's
  forward rates by value date, as of one instant. A curve a researcher computes
  from interest rates (`covered_forward_rate`) is stated as `derived`.
- `SettlementDiscounts(currency, points, as_of, source)` is one currency's
  discount factors by value date, on the same terms. They are `Decimal`, so a
  mark is the same on every host. A factor above one is a negative rate and is
  read.

`FxRates` holds at most one curve a pair and one set of factors a currency
(`forwards`, `discounts`). They convert nothing: `convert` reads spot rates
alone, and a table holding only curves is one with no rate.

## 2. `ForwardValuationPolicy`: the policy, on the account

`Account.forwards` is `None`, or a `ForwardValuationPolicy` whose four fields
have no default:

| Field | States |
| --- | --- |
| `interpolation` | What prices a value date between two quoted ones: `LINEAR` by calendar days, or `EXACT`, which refuses |
| `discounted` | Whether a value paid later is multiplied by its currency's factor |
| `deliverable` | Whether deliverable forwards are valued at the curve too, or stay at spot |
| `max_age_seconds` | How old a curve or a set of factors may be; `None` checks nothing |

It is the account's, not the run's or the pair's. Equity is the account's, a
stored portfolio must be valued as it was, and a book of deals valued two ways
has no one equity. A date outside a curve is refused under either
interpolation.

## 3. What a deal is worth

For `q` units of base dealt at `K`, whose value date's forward is `F`:

- a **non-deliverable** one is worth what its fixing at `F` would pay:
  `q x (F - K)` in the quote, or that divided by `F` when it settles in the
  base. `fixing_amount` computes both the mark and the fixing (driver 4);
- a **deliverable** one is worth `q x F` less the quote it pays.

Either is multiplied by the factor when the policy discounts, then rounded once,
half-even, to the minor unit of the currency it is in.

A non-deliverable forward has moved no cash, so all of its value is added to
equity, and it is unrealized P&L until its fixing realizes it. A deliverable
one's two amounts are in the cash ledger from its trade, so equity already holds
them at spot: what is added is its value less those. That difference is not
unrealized P&L, as no currency's revaluation is.

A spot deal is not a forward, whatever the policy. A forward is valued until its
value date, and an NDF until its fixing, from which its amount is money owed.

## 4. Where it enters the book

- A deal records what valuing it needs -- its pair, and the quote currency it
  moves -- on its own ledger entry, only when the account states the policy.
  The pending settlement is still derived from the ledger (FUT-015), so a
  restored book values as the live one did.
- `PortfolioValuationSnapshot` gains `pending_value` and `forward_marks`: each
  deal's rate, factor, instant, source, value and what it added. Equity is
  `cash + positions_value + pending_value`.
- `NAVCalculator.of(state, ...)` is a portfolio state's net asset value. The
  risk engine, the margin account and the trading environment read it, and a
  test holds that nothing values a state by its cash and positions alone.
- A captured series and the analytics report read the run's own equity points,
  so returns, volatility and drawdown include the marks with no change to
  either.
- A strategy's sleeve in a multi-strategy book carries what its forwards add to
  its cash, per currency (`StrategySleeve.pending`), so the book is worth what
  its runs say.

## 5. An order that could not be valued is refused

When the account values a pair's deals, an order in it is refused before it
exists unless the deal could be valued now: its value date's forward, the factor
when discounting, and a rate into the account's currency for a difference paid
in another. The refusal is the strategy's to act on, for a single order and for
a package's leg. An order that waits is checked when it is placed. If the curve
no longer reaches its deal's date when it fills, the valuation stops the run.

## 6. How a run is given them

- A schedule delivers curves and factors at their instants
  (`RunSchedule.of(forwards=, discounts=)`), before anything the instant books,
  beside its rates. Its digest covers them, so a run's provenance names them.
- `FxFeed.apply_curve` accepts them under a feed's own rules: a newer one
  replaces the held one, an older one is recorded and not applied, and two that
  claim one instant and disagree are refused.
- A declared `RateShock` moves the pair's forwards with its spot, by the same
  fraction. A stress that moved spot alone would leave the deals it is meant to
  test untouched.

## 7. Persistence and identity

- The portfolio payload gains version 6 and the pipeline's version 10, written
  only by an account that states a policy. A payload whose version and account
  disagree is refused.
- The rate feed's payload gains version 2, written only by a feed that was
  offered a curve or a set of factors.
- The policy is in the run's configuration, so in its identity, and its sentence
  is among the run's declared execution assumptions.

---

# Alternatives considered

- **Derive forwards from interest rates.** Rejected: covered parity needs two
  curves, day counts and a basis the engine would have to choose. The research
  module computes it for a researcher who states it as derived.
- **Mark an NDF at spot.** Rejected, as in v4.3.0: it is wrong by the carry.
- **Value forwards by default.** Rejected: every run holding one would change
  its equity curve and its identity.
- **State the policy on the pair's terms.** Rejected: an account whose deals are
  valued two ways has no one equity. The one distinction kept is `deliverable`,
  because a deliverable forward already had a stated value.
- **Leave a deal out when its curve is missing or stale.** Rejected: the equity
  would look complete and would not be.
- **Extrapolate the ends of a curve.** Rejected: it puts a rate nobody quoted
  into an account's equity. A researcher who wants a flat end states the point.
- **Interpolate on forward points rather than outright rates.** Not needed: with
  one spot for the curve, the two are the same line.

---

# Compatibility

- **Additive:** new names, and trailing defaulted fields on `Account`,
  `FxRates`, `PortfolioValuationSnapshot`, `StrategySleeve`,
  `StrategyValuation`, `BookValuation`, `FxFeedState`, `FxFeedSnapshot` and
  `PendingSettlement`.
- **Nothing moves without a policy.** Equity, results, identities and payload
  bytes are v4.3's: the portfolio is written at version 5, the pipeline at 8 or
  9, the feed at 1.
- **An older release refuses what it cannot read:** it reads none of the new
  versions, so it never values such a book as if it held no forwards.

---

# Consequences

- A strategy trading NDFs is judged on the risk it carried, day by day.
- A drawdown limit, a daily loss limit and a margin call see a forward's loss
  while it is a loss.
- The researcher supplies a curve that reaches every value date held, for as
  long as it is held. A deliverable forward in its last days, inside the spot
  date, needs the overnight and tom-next outrights; an NDF is fixed by then.
- `tests/unit/portfolio/test_forward_valuation.py` and
  `tests/integration/test_forward_valuation_in_a_run.py` hold the figures above
  by hand.
