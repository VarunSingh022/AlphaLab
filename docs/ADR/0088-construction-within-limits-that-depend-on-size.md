# ADR-0088: Construction Within Limits That Depend on Size -- Diversification Under a Turnover Limit and a Volatility Cap, Risk Budgets for Groups, and Risk Parity That May Short or Be Kept From Its Budgets

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
three of ADR-0043's known limitations (ledger LIM-002, workstream W27) and the
volatility cap ADR-0063 refused under a quadratic objective of the protocol. It
reverses nothing: every problem that could be stated keeps its identity, its
method and its weights.

---

# Context

Construction refused, by design, what its methods could not certify:

* **Maximum diversification** under a turnover limit or a volatility cap. It is
  solved through `y = w / (sigma' w)`, and neither limit survives the rescaling.
* **Risk parity** with anything sold short, and any trade between its budgets and
  a constraint. Its budgets fix one long-only portfolio, which keeps the
  constraints or does not.
* **A risk budget inside another objective.** A cap on what a group *contributes*
  to a portfolio's volatility is not a convex constraint, so only a cap on the
  whole portfolio's volatility was offered.
* **A volatility cap under a quadratic objective of the protocol** (ADR-0063
  section 2): only the package's own two took one.

Each refusal was right about its method and said nothing of the problem. All four
problems have one answer that can be certified, by a method that suits them.

---

# Decision drivers

1. **No objective is bent.** A limit constrains the answer and changes nothing in
   what is maximized or minimized.
2. **No constraint is relaxed.** What cannot hold is `INFEASIBLE` and names what
   conflicts. An answer keeps every limit to within the feasibility tolerance its
   caller stated, and says by how much it uses it.
3. **One answer, certified.** A problem with several answers, or none, is refused
   or restated until it has one.
4. **Everything already stated is untouched**: identities, weights, step counts.
5. **The same bits on every platform**: IEEE-754 operations and square roots only.

---

# Decision

## 1. Maximum diversification within a turnover limit, a volatility cap or a group's

`MaximumDiversification` takes `turnover`, `max_volatility` and `group_volatility`.
With none of them it is solved as it was. With any, it is solved in `w` itself.

For a trade-off `g >= 0` let `w(g)` minimize `1/2 w' C w - g sigma' w` over the other
constraints, the turnover limit among them. `w(g)` has the least variance of any
portfolio with as much `S = sigma' w`. Write `V = w' C w`.

* The ratio `S / sqrt(V)` is quasi-concave, so it has one maximum over the
  constraints. That portfolio lies on the frontier, since one with the same `S` and
  less variance would be more diversified, and there `V = g S`.
* Along the frontier the ratio rises while `V > g S` and falls after. `V` never
  falls. So a cap that the frontier reaches first stops it while it still rises,
  and the portfolio there is the most diversified under the cap.

The search brackets the condition and takes secants. While one set of constraints
binds, `w(g)` is linear in `g`, so a secant between two such points is exact. Each
program is a quadratic program construction already certifies, dense or
factor-structured. The answer's `stationarity` is the larger of that program's and
the condition's own relative error.

## 2. A volatility limit for a group (`GroupVolatilityLimit`)

`ConstraintSet.group_volatility` holds limits `sqrt(w_G' C_GG w_G) <= maximum`: what
the group would have moved by itself.

* It is convex. A cap on the group's contribution is not.
* It bounds the contribution. A contribution is the group's covariance with the
  portfolio over the portfolio's volatility, never more than the group's own
  volatility (Cauchy-Schwarz). So a researcher who wants a group to contribute no
  more than 4% gets that from a limit of 4%, whatever else is held.

Every objective solved by quadratic programs takes it: minimum variance,
mean-variance with and without costs, the robust objectives, maximum
diversification, and quadratic objectives of the protocol. Risk parity is checked
against it. A linear objective refuses it, as it does a volatility cap.

**Method.** The program is solved without the limits; the tangent of each limit its
answer breaks is added, and it is solved again. A volatility is convex and
proportional to the holding, so every tangent is implied by its limit: none cuts
off an allowed portfolio, and a program infeasible with the tangents is infeasible
with the limits. Each program also carries the limits' own second derivatives,
weighed by their last multipliers, which is Newton's method on the first-order
conditions and what makes it quick. The answer is certified against the original
program: its gradient, its multipliers, and the limits' tangents at the answer.

A tangent is held to rounding whatever the feasibility tolerance. The quadratic method
leaves alone what is missed by less than the tolerance, and a new tangent left so
would leave the search where it was.

**A limit set at the least volatility there is.** One portfolio meets it, and no price
of the limit leads there: the nearer the search comes, the higher the price. When a
dozen answers have kept every limit within the tolerance and none has settled -- of
6,000 random problems none that settled took more than seven -- the search is made
again with half the tolerance added to the limits. An answer found so says so in
`detail`, and `max_violation` says by how much, never more than half the tolerance.
Each step of either search counts against `max_iterations`.

## 3. Risk parity with shorts, and with a stated size

`RiskParity(budgets, shorts, gross_exposure)`.

* **`shorts`** names the assets held short. Each still contributes its positive
  share of the risk. With `D` the diagonal matrix of the sides, the portfolio is the
  long-only one of `D C D` with its shorts turned back, so it is unique for the same
  reason. Choosing the sides is the researcher's: every choice of them has a
  portfolio with these budgets.
* **`gross_exposure`** sets the size. The budgets fix proportions only. A long book
  is sized by its exact net exposure as before. A book of longs and shorts may be
  too, when its budgets leave it net the way asked; when they do not, no size of it
  has that net exposure, and it is `INFEASIBLE`. A dollar-neutral book has no size
  until its gross exposure is stated, and is refused until then.

Other constraints are still checked and never traded off: that portfolio is the only
one with those budgets.

## 4. The portfolio nearest stated budgets (`NearestRiskParity`)

Where the budgets' own portfolio keeps the constraints, it is the answer, float for
float. Where it does not, this objective minimizes, over the constraints and with
every asset on its stated side,

```
ln sqrt(w' C w)  -  sum_i b_i ln |w_i|
```

* **Its minimum without constraints is the budgets' own portfolio.** Its gradient
  times `w_i` is the asset's share of risk less its budget.
* **Leverage does not change it.** The budgets sum to one, so scaling `w` moves both
  terms alike. The constraints set the size.
* **It has one minimum over any convex constraints.** Its exponential is a
  volatility over a weighted geometric mean, convex over concave, so it is
  quasi-convex.
* **It measures distance.** For uncorrelated assets its excess over the least value
  is `1/2 sum_i b_i ln(b_i / s_i)` for the risk shares `s_i`.

That excess is reported as `objective_value`, through the decimal module's
correctly rounded logarithm, and the largest distance of a share from its budget as
`budget_deviation`. The method is sequential quadratic programming and evaluates no
logarithm. It is separate from `RiskParity`, whose budgets are never relaxed: a
researcher who wants them relaxed says so by name.

**The size must be bounded.** Longs and shorts held to a net exposure alone can
always be levered further. When the budgets leave the book net the other way, the
criterion falls all the while and nothing is nearest. So such a book needs its gross
exposure stated, a cap on gross exposure, volatility or turnover, or a bound on
every long or every short. Without one it is refused, whatever the covariance, so
that a study learns of it at its first date.

## 5. A volatility cap under a quadratic objective of the protocol

Its curvature is a multiple of the covariance, as a mean-variance objective's is, so
a cap is met the same way: by raising the multiple until the volatility reaches the
cap. `effective_risk_aversion` reports it. A linear objective still refuses a cap.

## 6. Correction: a long portfolio's diversification ratio is always stated (V44-F33)

Rounding leaves a weight held at zero a hair below it as often as above. A weight of
`-3e-17` made the diagnostics call a long-only portfolio long-short, and
`diversification_ratio`, maximum diversification's `objective_value` and a
cardinality result's `gap` came back `None`. A portfolio is now long to within the
tolerance its bounds were held to. No identity covers any of the three.

---

# Alternatives considered

* **Risk budgeting with a free multiplier.** Richard and Roncalli (*Constrained Risk
  Budgeting Portfolios*, arXiv:1902.05710, 2019) minimize
  `R(w) - lambda sum_i b_i ln w_i` over the constraints and choose `lambda` so that
  the weights sum to one. It has the merit that every asset no constraint holds keeps
  its budget *relative to the others*. It was rejected because the sum does not rise
  steadily with `lambda`, so one problem can have several answers, and a small change
  of a constraint can move the answer a long way. With volatilities of 20%, 5% and
  20%, correlations of 0.7, 0.1 and -0.5, budgets in the proportion 10 : 1 : 40 and
  the third asset capped at 0.375, three portfolios meet the definition; one gives
  the first asset 20% of the risk and another 32%. With budgets of 20%, 2% and 78%
  and the cap at 0.37, the only one gives it 36%. The portfolio of section 4 gives it
  20.1% (`tests/unit/portfolio_optimizer/test_nearest_risk_parity.py`).
* **Penalizing the squared distance of shares from budgets.** The usual form,
  `sum_i (w_i (C w)_i - b_i V)^2`, is not convex. A local answer is not certified.
* **A cap on a group's contribution.** Not convex, and no certified method solves it.
  Section 2's limit implies it. `evaluate_risk_budget` judges a finished book by a
  contribution.
* **A cone solver.** All of these are second-order cone programs or close to them.
  The core has no numerical dependency, and the existing certified quadratic method
  solves each within a few programs.
* **Choosing the sides of a long-short book.** Combinatorial, and a view on returns
  that risk budgets do not hold.
* **Relaxing `RiskParity`'s budgets when a constraint breaks.** It would change what
  an existing objective means without anybody asking.

---

# Compatibility

* A problem that states none of the new things renders the lines it did. Over 4,500
  random problems of every objective v4.3.0 has, each problem and result identity,
  status, weight, step count and message equals v4.3.0's to the last bit. The
  diversification ratio, the value and the gap of section 6 are stated in 492 answers
  that had left them out.
* `RiskParity` and `ConstraintSet` gain optional fields after their last.
  `ConstructionObjective` gains `NearestRiskParity`.
* Maximum diversification's refusal of a turnover limit or a volatility cap, and that
  of a cap under a quadratic objective of the protocol, are gone. A caller that relied
  on the exception now gets an answer.

---

# Known limitations

- **A group's contribution is bounded and not capped exactly.** The limit is on the
  group's own volatility. A group that hedges the rest may contribute much less than
  its limit, and an exact cap on the contribution is not convex.
- **Sides are stated.** Risk parity does not decide what to short.
- **Group limits and the nearest risk parity use the dense method**, whose cost grows
  with the cube of the universe. A factor model does not shorten them.
- **Limits that only just conflict may end `NUMERICAL_FAILURE`.** Of 24,000 random
  problems every one was solved or proved infeasible. But at a tolerance of 1e-10, a
  limit short of the least volatility there is by a little more than half the
  tolerance was left undecided in 70% of 2,861 problems, and by five times the
  tolerance in 20%: double precision cannot tell those from rounding. At 1e-6 all but a
  few were proved infeasible. An undecided problem says so and gives no weights.

---

# Consequences

* A diversified book can be rebalanced within a turnover limit, held to a volatility,
  or held to a risk budget for each sector, without changing its objective.
* A long-short risk parity book, dollar neutral or not, is one statement.
* Where a mandate's constraints rule out the budgets, the researcher can ask for the
  nearest book and is told how far it is.
* Example 99 builds one of each and checks them. The `limited_books` scenario of
  `docs/audit/scripts/stress_v4_4.py` hands the first-order condition of each answer, at
  20 and 60 assets, to the linear program, which finds nothing allowed that is better.
