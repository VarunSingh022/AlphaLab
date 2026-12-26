# ADR-0096: Capital Moved Between a Run's Strategies While It Runs

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the second (workstream W34). It amends ADR-0015, whose budget stays
the parameter orders are sized against and is no longer the configuration's alone;
ADR-0026, whose refusal to show a strategy its allocation it keeps and states more
narrowly; and ADR-0063, whose rebalancer takes one more rule of capital.

---

# Context

**A book of several strategies divides one account's capital.**
`CapitalBudget.strategy_budgets` states each strategy's amount: what its target weights
are fractions of and, when the budget enforces them, the most it may commit (ledger
OFE-003). `alphalab.allocation.capital` works the amounts out before a run, from a plan.

**Then they stood still.** Nothing in a run could change one. Of the engine's fifty-two
strategy families, two are about changing them: dynamic risk and capital allocation, and
regime-conditioned allocation. The register said of both that capital re-allocated in a
run was "a meta-strategy's own sizing". A researcher had three ways to it, and each gave
something up:

| Way | What it lost |
| --- | --- |
| Every member written as one strategy | each member's own position, orders, attribution and ceiling |
| A run a period, each with its own budget | the positions between them, and one record |
| Members sizing themselves in quantities | the amounts: no budget, no ceiling, nothing recorded |

So a book whose capital follows a regime, or a member's own risk, could be researched
and not run.

---

# Decision drivers

1. **Permission is stated.** No strategy can take another's capital unless the
   configuration says it may.
2. **One amount.** What a strategy reads and what it is sized against are the same.
3. **Order does not decide.** The outcome is the same wherever a strategy stands in the run.
4. **Whose capital, never how much.** The account's own limits are risk's.
5. **Recorded, persisted and replayed**, like everything else a run does.
6. **A run nobody divides is unchanged to the byte.**

---

# Decision

## 1. The budget names its allocator

`CapitalBudget.allocator` is the id of the one strategy that may divide
`strategy_budgets` again during the run. `""`, the default, is nobody. Under an
allocator the keys of `strategy_budgets` are the **members**, and a member that starts
with nothing is stated at zero. The run refuses to start, and a snapshot to be restored,
if the allocator or a member is not one of its strategies: a misspelt member would be
given capital nobody trades, and the strategy it was meant for would be sized against
the whole account.

## 2. One instruction

`IntentKind.CAPITAL`: `instrument` is a member's id and `target` the amount it has from
then on, in the budget's currency. It is not an order. It takes effect at once, before
anything else in its batch, and is recorded in the allocation's log as a
`StrategyCapitalSet` with the amount it replaced. An amount a member already has is no
event. One the budget does not allow -- asked by another strategy, or for a strategy that
is not a member -- changes nothing and is recorded in the strategies' log as a
`CapitalRefused`, with why.

It is heard from every hook a strategy answers in.

## 3. The allocator is asked first

At every event the allocator is dispatched before the other strategies, wherever it was
registered, and what it sets is in force before they are asked. In the slice a month
ends in, the allocator divides and its members trade on the division, in that order.

## 4. What a strategy sees

`context.capital` states a strategy's own `amount`: what its next target weight is a
fraction of. To the allocator it also gives `members`, what each has (`of`) and what each
holds (`holdings`), the run's own measure of every member's positions. Any other strategy
is told of no member. A context built outside the pipeline has `NoCapital`.

ADR-0026 refused allocation visibility: a strategy that saw the capital its own intent
would reserve would size around it, which is allocation's job. That stands. What has been
reserved, committed or contributed against an amount, what is left of it and whether a
ceiling binds are on no member of the view. The amount is not one of them. It comes before
an intent, and its author passed it to the strategy by hand while it could not change. A
strategy that states its targets in quantities -- every construction does, since a turnover
limit and a lot are counted in units -- has to know what its weights are fractions of, and
in a run that moves the amount nothing else can tell it.

## 5. What an amount changes

What is sized from then on, and the ceiling where ceilings are enforced. Not what a
member holds, and not what it has working. A member over a lowered ceiling can only
reduce until it is under it, which is what a ceiling has always done to a strategy at it.
The run trades for nobody: a member that holds target weights moves to its new amount at
its next decision, and one that states quantities reads the amount and decides.

`global_capital`, `cash_buffer` and `maximum_exposure` are not divided, and no
instruction reaches them. The members' amounts need not sum to the account's; the
account's limits judge every order, as they did.

## 6. It is saved

The budget a snapshot carries for the allocation is the one in force, so a run stopped
between two moves goes on with the second. The budget its configuration carries is the
one it started with.

## 7. A rebalancer

`AllocatedCapital` is a rule of capital (ADR-0063) that reads `context.capital`, so a
rebalancing strategy runs alone or as a member unchanged. Zero is an answer to it and not
the absence of one: the strategy closes what it holds, constructing nothing, and builds
its book again when it is given capital and a trigger fires.

`capital_budget` takes `allocator`, so a plan worked out before a run can be handed to a
run that will change it, and `lab.with_allocator` names one for a configuration. It is a
builder of its own: `lab.run_config` keeps its rule that no choice has a default.

---

# Alternatives considered

* **An allocator object in the configuration**, called at each slice. A second extension
  point, needing its own state, capture, schedule and view of the run. A strategy has
  each of these.
* **Amounts on the run's schedule.** A path decided beforehand is a timer and a table in
  an allocator. A schedule cannot read the run.
* **One dispatch, the capital applied after it.** A member would read one amount and be
  sized against another; a rebalancer acting on the last slice of a month, the same as
  its allocator, would trade last month's capital for a month.
* **Selling a member down to a lowered ceiling.** The run places an order of its own only
  where a lender or a margin call requires one.
* **Showing the amounts to the allocator alone.** A rebalancer could then be a member only
  of a run whose capital stands still.
* **Cash held by each strategy.** A second book of record beside the account's, which
  OFE-015 keeps out: the contribution ledger says who asked for each fill, and one
  account holds the money.

---

# Compatibility

Additive. `CapitalBudget`, `StrategyContext`, `StrategyEngine.process_event` and
`capital_budget` take one more defaulted argument each, or two.
`IntentKind` gains a member. A budget naming no allocator is written without the field, so
every payload, configuration, manifest and digest of a run nobody divides is what it was. A
run that names one is written at pipeline version 10 and allocation version 4, which
v4.3.0 refuses to read rather than running on with amounts nobody may change.

---

# Known limitations

- **A member's profit and loss is the allocator's to work out.** The run keeps what each
  member holds and what the account was paid. An allocator marks the holdings at the
  prices it hears; the costs of a member's trades, and the dividends, funding and fees on
  what it holds, are in the account's cash and not in that figure.

---

# Consequences

* Capital can follow a regime, a member's risk or a calendar inside one run, one record
  and one set of positions.
* A new way of dividing capital is a strategy a researcher writes.
* A strategy that asks what it has been given can be moved between a book and a run of
  its own.
