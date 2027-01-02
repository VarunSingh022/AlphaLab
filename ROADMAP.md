# AlphaLab Roadmap

What AlphaLab has delivered, what it deliberately does not do, what it depends
on from outside, what it states as a limitation, and the work accepted for
later. The release-by-release record is `CHANGELOG.md`; the
decisions are `docs/ADR/`; the plan of record for every finding since the pre-v4
audit is `docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`.

**v4.0.0** freezes the universal quantitative research and execution engine. It
adds no package and moves no boundary. It is the release in which the v2.0.0 to
v3.13.0 history was read in full -- every deferral, non-goal, limitation and open
question, 257 items the pre-v4 inventory had not read, each classified with
evidence (`docs/audit/V4_HISTORICAL_INVENTORY.md`) -- the canonical path was
re-audited by somebody who had not written it, and four defects it found were
fixed, each with a test that fails without the fix (ADR-0049,
`docs/audit/V4_RELEASE_AUDIT.md`).

**v4.1.0** is the first minor release on that contract, and is additive: a
replay pauses between two records and resumes -- in the same process or a new
one -- to exactly the result it would have had (FUT-001); CPython 3.13 and 3.14
join 3.12 as supported interpreters, on Linux and macOS (LIM-007); a run's
recorded figures no longer depend on the host's `libm` (LIM-005); and the
release verification that failed after v4.0.0 was published is fixed at its root
and exercised on every push (PKG-002). `docs/audit/V4_1_RELEASE_AUDIT.md` records
the evidence.

**v4.3.0** is the universal research engine's next stage on that contract, and
is additive (ADR-0056): a researcher's search counted trial by trial and judged
by statistics that account for the selection, the models, markets and execution
a researcher declares carried through the one canonical path, and Windows
supported beside Linux and macOS (GAP-35). No pinned identity moved; where a
result changes, `CHANGELOG.md`'s section [4.3.0] says so.

**v4.4.0** completes the engine on that contract: what every release since v2.0
had left for later is built or decided, the engine was searched for what it
lacked over fifty-two families of strategy, and what it changes is held to
v4.3.0's own calls, payloads, results and tests (ADR-0101). Nothing is left on
this page as accepted for later.

**v4.5.0** examines the engine from its code and not from a list of strategies. It asks what a researcher
anywhere would need of it, takes thirty-five strategy experiments through five iterations each, and corrects
what both find (`docs/work/v4.5.0/FINDINGS.md`). Its heading in `CHANGELOG.md` says when it is published.

| Class | Meaning |
| --- | --- |
| **Delivered** | Built, tested, and described by the documentation |
| **Deliberate boundary** | Not built, on purpose, with a reason and usually a regression test |
| **External dependency** | Not AlphaLab's engineering to do -- data, credentials, a vendor's API |
| **Known limitation** | Built, with a stated limit, its reason and its ledger entry |
| **Future work** | Accepted for a later release, with its interim behaviour and the criteria that close it |

Nothing classed as a deliberate boundary, an external dependency or a known
limitation is a defect, and none blocks a release. A defect is fixed, not
listed: the ledger holds none open.

---

# Delivered

The four major milestones; `CHANGELOG.md` has every release between them.

| Release | What it established |
| --- | --- |
| **v1.0.0** | The foundation: immutable domain models, deterministic engine APIs, the strategy runtime, the universal data engine, the replay engine and the portfolio optimizer |
| **v2.0.0** | The canonical execution domain: one `Side`, one `OrderRequest`, one lifecycle `Order`, float timestamps, and `ExecutionPipeline` as the one spine (ADR-0008, ADR-0009); the v2 line then unified backtest and replay, market data, the broker boundary, the lifecycle, durable state and multi-currency settlement |
| **v3.0.0** | The architecture frozen and the documentation made true; v3.1 to v3.13 then added data ingestion, research methodology, institutional backtesting, global markets, production intelligence, evaluation contracts, point-in-time research, portfolio and risk construction and the universal execution contract, and the four pre-v4 releases made the canonical path correct, complete and hardened (ADR-0036 to ADR-0048) |
| **v4.0.0** | The freeze of the universal engine contract: the history read and classified, the canonical path re-audited and four defects fixed, a strategy built end to end through the public API by an outsider's route, and the public API held stable from here (ADR-0049) |

## The engine series (v1.34.0 – v2.0.0)

Each shipped as its own release, and each package is a standalone, individually
tested engine. The scope notes are kept below as the historical record.

| PR | Package | Shipped in |
|----|---------|------------|
| PR-034 | Feature Store | v1.34.0 |
| PR-035 | Factor Library | v1.35.0 |
| PR-036 | Options Engine | v1.36.0 |
| PR-037 | Futures Engine | v1.37.0 |
| PR-038 | Crypto Engine | v1.38.0 |
| PR-039 | Macro Engine | v1.39.0 |
| PR-040 | Alternative Data | v1.40.0 |
| PR-041 | Machine Learning | v1.41.0 |
| PR-042 | Deep Learning | v1.42.0 |
| PR-043 | Reinforcement Learning | v1.43.0 |
| PR-044 | Cloud Research | v1.44.0 |
| PR-045 | Cluster Scheduler | v1.45.0 |
| PR-046 | Experiment Tracking | v1.46.0 |
| PR-047 | Model Registry | v2.0.0 |
| PR-048 | AI Research Assistant | v2.0.0 |
| PR-049 | Deployment Manager | v2.0.0 |
| PR-050 | AlphaLab Enterprise | v2.0.0 |

## The v2 line

Full detail is in `CHANGELOG.md`; the reasoning is in `docs/ADR/`. Each entry
names what the release established and the ADR that records the decision.

| Release | Established | ADR |
| --- | --- | --- |
| **v2.0.0** | Canonical execution domain models: one `Side`, one `OrderRequest`, one lifecycle `Order`, float timestamps. Four new standalone packages | ADR-0008, ADR-0009 |
| **v2.1.0** | Mark-to-market; the **exact** accounting identity and one rounding policy; O(1) amortized engine histories | — |
| **v2.2.0** | Backtest and replay on **one** step, so parity is structural; persistent containers; per-order reservation ledger; seeded identifiers | ADR-0010 |
| **v2.3.0** | One canonical market-data model over one wire record with an explicit normalization boundary; one broker boundary that `brokers` routes; four environments, one path | ADR-0011, ADR-0012 |
| **v2.4.0** | The model and strategy lifecycle: numbered `StrategyVersion`, typed refs, evidence with content-derived ids, a gated promotion, the deployment ledger as the one source of truth | ADR-0013 |
| **v2.5.0** | Typed `capture` / `restore` over typed decoders; `market.provider` connecting a provider's history to a session; explicit unordered-source semantics; partial fills terminate | ADR-0014 |
| **v2.6.0** | Allocation authority: outstanding capital enforced, terminal orders release what they hold, real strategy attribution replacing `"ALLOC-NETTED"` | ADR-0015 |
| **v2.7.0** | Instrument identity derived (`uuid5` over a canonical key) rather than asserted; dataset provenance derived from the run rather than claimed | ADR-0016, ADR-0017 |
| **v2.8.0** | One meaning per currency field; a valuation that refuses to span two currencies; a run that records why it produced no fills | ADR-0019 – ADR-0021 |
| **v2.9.0** | Deterministic identifier continuation; the execution path round-trips; a duplicate venue fill applies once; a working external order can be ended | ADR-0022 – ADR-0024 |
| **v2.10.0** | `StrategyStateProtocol` and a two-sided codec; `StrategyContext` populated from the **marked** portfolio, with contribution-based order shares | ADR-0025, ADR-0026 |
| **v2.11.0** | The security master's mechanism: `classify_instrument` writes a sector without touching identity, and the pipeline freezes it onto each fill | ADR-0027 |
| **v2.12.0** | The instrument registry becomes the **currency authority**. Two seams: `_process_requests` drops a foreign instrument, `_apply_report_to_portfolio` refuses a mismatched report. `STRICT_MATCH` and no policy object | ADR-0028 |
| **v2.13.0** | `RunStateStore` as the one owner of durable run state — payload-agnostic, one real file backend, one named double, no fallback. Cross-process continuation proven byte-identical | ADR-0029 |
| **v2.14.0** | Runtime unification: `RunEngine` over `RunState` owns the run; `ExecutionPipeline` keeps the step; the drivers hold no state | ADR-0030 |
| **v2.15.0** | Five capabilities that had a contract and nothing behind it: venue transport, WebSocket streaming, artifact bytes, classification provenance, the completed strategy context | ADR-0031 |
| **v2.16.0** | Three joins: the live driver, governance/RBAC/audit, and FX valuation — plus the refactor audit that classified twenty-one structural findings | ADR-0032, ADR-0033 |
| **v2.17.0** | Settlement-level multi-currency, the FX rate feed, the strategy-class registry; seven deprecated surfaces removed with no aliases; zero skips and zero warnings | ADR-0034, ADR-0035 |

## The v3 line

| Release | Established | ADR |
| --- | --- | --- |
| **v3.0.0** | The architecture frozen; the documentation truth freeze. No capability added | ADR-0034 |
| **v3.1.0** | Universal data ingestion: CSV, schema detection, structured validation, cleaning policies, calendars, corporate actions, provenance and the derived dataset version | ADR-0036 |
| **v3.2.0** | Strategy research and validation: features with derived identity, factor research, walk-forward, purged and embargoed cross-validation, robustness and overfitting diagnostics | ADR-0037 |
| **v3.3.0** | Institutional backtesting: itemized execution costs, capacity, attribution, risk decomposition and a scenario contract | ADR-0038 |
| **v3.4.0** | Global markets: one convention authority, continuous futures, implied volatility, FX crosses, crypto venues, a fixed-income foundation | ADR-0039 |
| **v3.5.0** | Production intelligence: the research-to-live progression, deployment specifications, runtime health, expected/paper/live comparison, reconciliation | ADR-0040 |
| **v3.6.0** | Evaluation contracts: strategy fingerprints, reproducibility manifests, certification properties, portability | ADR-0041 |
| **v3.7.0** | Point-in-time research: events, alternative data, fundamentals, regimes and adaptive strategies that replay exactly | ADR-0042 |
| **v3.8.0** | Portfolio and risk: one risk model, constrained construction by a certified solver, risk budgets, multi-strategy books, capital allocation | ADR-0043 |
| **v3.9.0** | The universal execution contract: capabilities, one transition table, algorithms, routing, execution analytics | ADR-0044 |
| **v3.10.0** | Pre-v4 correctness: risk on the projected book, money exact at each minor unit, honest analytics, next-event fills, a linear canonical path, upgradeable snapshots | ADR-0045 |
| **v3.11.0** | Pre-v4 capability: instrument economics, order terms, target positions, slices, leak-proof research, the application's packages moved out | ADR-0046 |
| **v3.12.0** | Pre-v4 hardening: numerics at their edges, exact restores, calendars in simulation, ceilings, classification limits, retention and checkpoints, a stress program | ADR-0047 |
| **v3.13.0** | The last pre-v4 release: American options, the optimal split, estimated urgency, a rerun harness, cron timers, one name per contract, the API as data, a release certificate | ADR-0048 |

## v4.0.0

- **The history, read and classified** (TST-017): the v2-era ADRs' non-goal
  sections, the CHANGELOG's gap, limitation, deferral and still-open sections and
  `nowandfuture.md`'s open questions -- 257 items in 39 sections, each a row of
  `docs/audit/V4_HISTORICAL_INVENTORY.md` and a `HIS-xxx` ledger entry, held to the
  ADRs and the CHANGELOG by a test.
- **Defects found and fixed**: a restore that accepted a live object configured
  otherwise (PER-008); an ingestion that dropped unreadable rows under a refusing
  policy, with `MissingValuePolicy` read by nothing (DAT-010); option pricing that
  returned `NaN` for a non-finite input (NUM-015); and fractional fills in a
  whole-unit run (EXE-011).
- **A strategy, built by an outsider's route** (DOC-009): a getting-started guide,
  `examples/70_build_a_strategy.py` checked against arithmetic done by hand, and
  `start_strategy` / `context_factory` in `alphalab.strategy`.
- **Accepted future work**, tracked: replay resumability (FUT-001), delivered in
  v4.1.0.

## v4.1.0

- **A replay that pauses and resumes** (FUT-001): `ReplayBacktest.run(...,
  pause_when=...)` stops at a boundary between two records and returns a
  `PausedReplay`; `alphalab.backtesting.replay_snapshot` captures it in a new
  envelope (`REPLAY_SNAPSHOT_SCHEMA = 1`) around the unchanged run snapshot, and
  restores it against the dataset -- refusing any other -- and freshly built
  objects; `ReplayBacktest.resume` continues it to a result byte-identical to the
  uninterrupted replay's, in a new process too. `examples/71_pause_and_resume_a_replay.py`.
- **Release verification fixed at its root** (PKG-002): every path the verifier
  is given is resolved before anything changes directory; CI runs the exact
  command release validation runs, and release validation refuses a tag no
  passing preflight approved (TST-020).
- **CPython 3.12, 3.13 and 3.14 on Linux and macOS** (LIM-007), each a required
  CI cell; three defects the new interpreters exposed were fixed (API-008,
  TST-021, TST-022).
- **One run, one identity, on any host** (LIM-005, REP-005): the one
  host-dependent operation in a run's record -- `math.pow` in CAGR -- is now a
  correctly rounded power computed the same way everywhere.
- **The contract an application builds on, checked against the artifact**:
  `tests/consumer_contract.py` runs inside every installed wheel and sdist.

## v4.2.0 (published 2026-11-01: the v4.1.1 future-readiness program and phases 2 to 6, its number and scope set by the maintainer)

- **One schedule for every timed input** (FUT-004): `alphalab.backtesting.schedule`
  -- rates, funding, cash flows, per-unit dividends and coupons, perpetual funding
  rates, splits, timers and contract settlements -- applied by `BacktestEngine.run`,
  `ReplayBacktest.run` and the facade at each input's instant.
- **External information on every driver** (OFE-027) and **several datasets in
  one run** (OFE-028).
- **A paused replay with information outstanding, kept durably** (FUT-003):
  replay schema 2.
- **Contract expiry and cash settlement** (FUT-012) and **bonds** (FUT-010):
  `InstrumentRecord.last_trade_at`, `ContractSettlement`, `AssetType.BOND`,
  `alphalab.api.bond_schedule`.
- **The schedule in a run's manifest** (FUT-005), **the macro engine's series as
  observations** (FUT-008), and **features and a fitted model on the execution
  path, evidenced** (FUT-006, FUT-007; examples 72 and 73).
- **`context.market.bar` returns the bar** (KD-005; broken since v2.10).
- **Execution algorithms on the historical drivers** (FUT-009):
  `alphalab.backtesting.algorithmic.ExecutionPlan` on `BacktestEngine.run`,
  `ReplayBacktest.run` and the facade -- each parent held by the OMS and worked in
  children at its asset's events, every child filled by the run's own fill policy
  and cost model and settled on the parent; TWAP, VWAP, slicing, iceberg and
  participation (example 74).
- **A derivative's whole lifecycle, declared** (FUT-013): `InstrumentRecord.terms`
  -- `OptionTerms` (American or European, cash or physical, a deliverable in any
  quantity, an automatic-exercise rule) and `FutureTerms` (cash or physical
  delivery) -- carried out by `Exercise`, `Assignment` and `OptionExpiry` on the
  run's schedule through the portfolio's fill authority; `AssetType.INDEX`;
  lifecycle instants from a declared market calendar (`session_close`,
  `settles_at`); example 75.
- **A queue model for resting limit orders** (the audit's queue-position
  proposal): `alphalab.execution.queue.PriceTimeQueue` on `BacktestEngine.run`,
  `ReplayBacktest.run` and the facade (`queue=`) -- each resting limit order keeps
  its place at its price level from the quote, the signed prints and the bar's
  range, and fills only as far as reached the front, through the run's own fill
  policy, costs and books; named in the result's execution assumptions and the
  run's manifest, kept by a paused replay. Price-time priority over displayed
  liquidity only: pro-rata books, hidden liquidity and a fill probability are
  other models of the same protocol.
- **A strategy exercises its own options from its hooks** (FUT-014): a hook
  returns `Intent(kind=IntentKind.EXERCISE, ...)`, carried out at the end of the
  step that asked, at its instant, through the checks a scheduled exercise
  passes, against the strategy's own contracts; a cash contract settles against
  the last observed underlying price; a refusal is a recorded `ExerciseRefused`.
- **Richer contract terms** (FUT-016): baskets and a cash component, cash in
  lieu of fractions, a consideration in another currency (at the run's rate, or a
  quanto contract's fixed one), Bermudan windows, and adjusted terms from a
  declared instant -- a split's, checked against the split, and a merger's.
- **Settlement-date accounting** (FUT-015): an instrument declares its T+n rule;
  each fill is booked with its settlement instant by the venue's calendar, and a
  sale's proceeds stay out of buying power until they settle
  (`PortfolioEngine.cash_position`: trade-date, settled and available cash).
- **Margin calls and forced liquidation** (FUT-017): an instrument declares its
  margin terms -- a rate of value or an amount per contract, initial and
  maintenance, a collateral haircut and a liquidation priority; after every
  market step an account below maintenance is called (`MarginCall`) and
  liquidated through allocation, risk and the OMS at prices the market shows;
  orders growing a margined position are held to the initial requirement, and a
  margined future spends its margin of buying power, not its notional; a
  delivery the cash cannot pay is financed only when its deliverables declare
  margin terms. Buying on margin and a debit's interest are FUT-018, and
  portfolio margin FUT-019, both delivered below.
- **A strategy withdraws its own working orders** (EXE-012, the global gap
  audit): `Intent(kind=IntentKind.CANCEL)` withdraws every order the strategy
  alone has working in an instrument, after the event's fills and before the
  batch's orders, so a cancel and a new limit replace a quote; an order netted
  with another strategy's, or worked by an execution plan, is left working and
  recorded as a `CancelRefused`.
- **Financing and short borrow** (FUT-018): an instrument may allow a purchase
  on margin, spending its initial requirement of buying power and financing the
  rest; a `ScheduledInterest` charges a period's declared tiers on a currency's
  balance by its day count, trade-date or settled; an instrument declares dated
  borrow availability and fees, a short beyond what is available is refused, and
  a `ScheduledBorrowFee` charges each short the fee in effect.
- **A declared portfolio margin model** (FUT-019): the registry declares the
  account's `MarginModel` -- `PerPositionMargin`, or `ScenarioMargin` over
  declared scenarios with a floor -- and the margin check, the liquidation's
  sizing, the pre-trade check and the risk gate's margin limit all read it; a
  hedge offsets exactly as far as the scenarios say.
- **Venue price bands and trading halts** (FUT-020): the registry declares a
  venue's dated `PriceBand`s (refuse or cap beyond them) and `TradingHalt`s, by
  instrument or venue; nothing trades in a halt or outside the band at any
  order's turn -- orders rest, a market order to its first turn after -- and a
  strategy sees what is in force now through `context.universe`.
- **Mergers, spin-offs and rights issues** (FUT-021): a `HoldingExchange`
  declares what each unit held becomes -- instruments at ratios, a cash part,
  the basis apportioned by declared shares, cash in lieu of a fraction -- and
  is applied at its instant to the books and every strategy's share, with one
  `PositionExchanged` saying why the holding changed.
- **Options repriced from a dated volatility surface, over a horizon** (FUT-032,
  phase 4): a repriced option declaring no volatility reads one from the options
  `VolatilitySurface` its scenario model declares for its underlying -- the
  latest as of the margined instant, at its strike and expiry, linear in total
  variance between expiries, nothing extrapolated -- and is margined by its own
  terms where the surface gives none; a declared `horizon` values each scenario
  at the instant plus it.
- **Elections split between holders, and proration** (FUT-030, phase 4): an
  `ElectiveExchange` exchanges each holder's share of one holding by its own
  election -- the whole, or the units it names -- the default taking what is
  not elected or elected beyond what is held; an alternative the issuer
  prorates accepts its declared factor, and a record instant bounds each
  election by the holding recorded then. Each alternative is applied to its
  electors' part, its basis apportioned by units.
- **A buy-in's premium, and borrow located per strategy** (FUT-035, phase 4): a
  borrow entry declares the lender's premium on a buy-in's value and a fixed
  fee per buy-in order, booked with the cover's fills and attributed to the
  strategies bought in; and the units it locates for each strategy, each
  drawing beyond its own only on what is shared, first come, and bought in for
  its own excess; `borrow_claims` attributes the book's borrow to each.
- **A corporate action's payment amended by the issuer** (FUT-034, phase 4): a
  `PaymentAmendment` delays, fails, corrects, reverses or replaces one
  currency's payment of a declared exchange, each a ledger entry of its own
  beside the original; a failed payment is never settled cash, a delayed one
  funds nothing until paid, and `entitlements` reconciles each payment from the
  ledger as of any instant.
- **A reopening auction computed from the venue's book** (FUT-033, phase 4): a
  halt declaring an `AuctionUncross` prices its reopening from the
  `AuctionInterest` the venue published during the halt and the run's orders
  that waited -- the most volume, then the smallest imbalance, then a declared
  tie-break -- and fills only the run's orders there, by price and a declared
  priority; nothing crosses without a book or a match, or outside the band
  unless an extension is declared. Each instrument's reopening is recorded, so
  no market-history bound mistakes a later event for the first.
- **What an amend holds, exactly** (FUT-036, phase 4): an order reduced in place
  holds of the account's budget and of its strategy's capital ceiling what the
  smaller order still adds to each, as its allocation would have reserved, so
  the headroom it frees is usable at once; an increase is judged with the
  original released, and a refused one keeps the original's share.
- **An atomic amend** (FUT-031, phase 4): an amend that replaces an order is
  prepared and committed -- the replacement judged by allocation, risk and the
  venue's rules against the book without the order, and the order withdrawn only
  if the replacement is placed; one refused leaves the order working, its
  reservations held, with the refusal recorded.
- **A strategy amends its own order in place** (FUT-029, phase 3):
  `IntentKind.AMEND` reduces a working order in place, keeping its queue
  priority, or replaces it -- more quantity, another price -- through
  allocation, risk and the OMS as a new order; what cannot be amended is an
  `AmendRefused`.
- **A halt reopening by auction** (FUT-027, phase 3): a `TradingHalt` declaring
  `auction=True` reopens by crossing every order that rested through it at the
  first event's opening print, as makers, within the band in force; what the
  price does not reach trades on continuously.
- **Bands around a declared reference price** (FUT-028, phase 3): a venue's
  `ReferenceBand` rule -- a rate or an amount either side -- around the
  `BandReference` in effect, dated as published and rounded inward to the tick
  grid; with no current reference every order rests until one is published.
- **Holder elections and announcement instants** (FUT-024, phase 3): an
  `ElectiveExchange` offers a holding's strategies alternatives with a default;
  each elects with `IntentKind.ELECT` between the announcement and the
  deadline, and the holding is exchanged by their common election or the
  default; a contract adjustment's `announced_at` keeps it from a strategy's
  view until then.
- **Options repriced in margin scenarios** (FUT-026, phase 3): a
  `ScenarioMargin` declares `repriced` options -- volatility, rate, carry, and
  an American contract's lattice -- and each scenario's volatility shifts; each
  option is revalued from its underlying's move, so a hedged book's gamma and
  vega are margined, at the call, a liquidation's sizing and before an order.
- **A corporate action's cash paid on its payment date** (FUT-025, phase 3): a
  `PaidExchange` books the cash part at the effective instant as an entitlement,
  unsettled until its payment instant -- out of buying power and settled cash,
  as a sale's proceeds are -- and a restore rebuilds it from the ledger.
- **Interest and borrow fees accrued day by day** (FUT-023, phase 3): a
  `DailyInterest` or `DailyBorrowFee` accrues each calendar day at a declared
  zone's cutoff on the balance or the short the day leaves, at the rates and
  marks of that day, recorded exactly in the ledger and posted once a period,
  rounded once.
- **A lender's recall, bought in** (FUT-022, phase 3): a borrow entry declares
  its recall's `buy_in_at` deadline; after it, a short beyond what the lender
  makes available is bought in -- each short strategy's own cover through
  allocation, risk and the OMS, filling as the market allows and placed again
  for what it leaves -- with a `BuyIn` on the risk log.
- **A venue's price grid where an order meets it** (EXE-013, the phase 2 global
  gap audit): `InstrumentRecord.tick` declares the instrument's tiered or flat
  `TickSchedule`; a limit or stop between two ticks is refused at placement,
  and a band's cap lands on the grid inside the band. The same audit stated each
  day count's year (NUM-016) and showed a strategy only the borrow in effect now.
- **A strategy configuration that reads back typed** (FUT-002): a strategy class
  declaring `configuration_type` (`alphalab.strategy.configuration`) is configured
  only with a value of that type and reads it back as that type after a restore
  -- `Decimal`, tuples, enums, `UUID`, typed mapping keys, dataclasses rebuilt
  through their constructors with their defaults and constraints -- with the
  payload, and so every run's identity, unchanged. An undeclared configuration
  reads back as JSON reads it (LIM-004), as before; since v4.4 one given as a
  `TypedConfiguration` keeps its types (ADR-0093).

## v4.2.0, phase 5

Delivered on the same development branch after the phase 4 checkpoint at
`cde89f6`; the maintainer assigned it to v4.2.0.

- **Legs delivered after an exchange's effective instant** (FUT-037): a
  `DeliveredExchange` keeps the effective and delivery instants apart -- each
  holder's entitlement to the legs recorded at the effective instant, its
  units owed until each leg's declared delivery, under a declared
  `DeliveryConvention` (by default neither sold nor counted as collateral
  before they arrive) -- and a `DeliveryAmendment` delays, corrects or fails a
  delivery, each a ledger entry beside the original.
- **An elective action's terms corrected after their announcement** (FUT-038):
  each `TermsCorrection` is a version of its own, recorded when announced as a
  `TermsAnnounced`; each election is read against the version in effect when
  it was made, within that version's window, kept or voided as the correction
  declares, and the holding exchanged by the version in effect at the action's
  instant -- its payments and deliveries with it. A correction after that
  instant is a payment's or a delivery's amendment, never a rewrite.
- **Volatility surfaces arriving as data during a run** (FUT-039): a scenario
  model naming a `surface_feed` reads the `ObservedSurface`s the run is
  delivered -- each kept as it arrived, with its source, version and knowledge
  instant -- choosing the one known by the check and as of the latest instant,
  a revision over what it revises, never a late older arrival, never one older
  than `surface_max_age`; a strategy reads the latest known through
  `context.risk_view.volatility_surface`; a live session records one as known
  when it arrived (`LiveSession.deliver_surface`).
- **A strategy's view of what a venue publishes of an auction** (FUT-040):
  while a reopening auction is pending -- its halt in force, or ended and not
  yet held, or extended -- `context.universe.auction` shows the published book
  and the venue's `AuctionIndication` (an indicative price, matched quantity
  and imbalance where given, or a withdrawal) last published since the halt
  began and by the strategy's instant; never a later one, never the run's own
  uncross, never depth the venue did not publish. An indication never moves
  the uncross.
- **The phase 5 engine integration audit**
  (`docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE5.md`): an assessment says when a
  manifest names the registry by type alone (REP-007); a result states the
  venue conditions its registry declared (`ExecutionAssumptions.venue_conditions`,
  EXE-014); every feed and venue integration point classified -- interface,
  tested adapter, production connection (none), synthetic input, verified
  convention (none) -- and FUT-041 to FUT-043 proposed.

## v4.2.0, phase 6

Delivered on the same development branch after the phase 5 checkpoint at
`c348e69`; the maintainer assigned it to v4.2.0.

- **A resumed run's registry held to its terms, not its type** (FUT-041): a
  paused replay's and a live run's payload record the digest of the instrument
  registry the run held (`registry_digest`, replay and live schemas 3), and a
  restore refuses a registry of the right type with other terms; a bare run
  snapshot or checkpoint chain -- the run's identity, which records none -- is
  held to a digest the caller supplies, a manifest's say. A live restore may
  declare `registry_changed` when the host updated its reference data; a
  payload written before phase 6 restores by type alone and says so
  (`RegistryVerification.UNRECORDED`). No `result_id` moves.
- **A rerun from a manifest compared like for like** (REP-008):
  `rerun_from_manifest` records the rerun's registry and schedule as the
  original's manifest does, so a run that named either can be reproduced.
- **Auction books and indications delivered during a run** (FUT-043): a
  `DeliveredAuction` -- a venue's book or indication, its knowledge instant,
  source and version -- kept on the market state as it arrived and read by the
  uncross and by `context.universe.auction` beside what was declared, by one
  rule: known by the instant, published since the halt began, the latest, a
  correction over what it corrects. `LiveSession.deliver_auction` records one
  as known when it arrived and refuses one from the future; a replay
  re-delivers the record (`RunSchedule.of(auctions=)`) and is shown the same.
  `context.universe.reopening` gives the held auction's result, never before.
- **FUT-042's options** (ADR-0052, proposed): the default manifest's registry
  -- opt-in, mandatory or a versioned identity -- left to the maintainer.
- **The phase 6 engine integration audit**
  (`docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE6.md`): what a live session can be
  given as it happens, and what a host's adapter must supply; every economic
  input against the evidence that names it; the research engine checked
  against tests. A manifest must name the schedule that delivered the
  surfaces and auctions a run kept (REP-009); three entries proposed.

## v4.2.1

A documentation and release-integrity patch; the engine's behaviour, its public
API, its persisted formats and every run's `result_id` are 4.2.0's.

- **The 4.2 release's documents say it is published** (DOC-013): its CHANGELOG
  heading is dated, and the README, `docs/README.md`, `docs/INTEGRATION.md`,
  this ROADMAP, the API history's index and the ledger no longer call it a
  candidate, unreleased or not yet published.
- **The release checks read the release's status** (TST-024): `release_preflight.py
  version` requires a dated heading, refuses a release-facing line naming the
  release that calls it unreleased or names another release as published, and
  refuses an API history copy that is not the manifest; a line calling a
  version current has every version on it read. The API history's copy of
  4.2.0's manifest, refreshed last at phase 3, is the released one again.
- **The trust boundary of task resolution is stated** (BDY-028): a
  `cloud_research` job's `task_path` and `kwargs` select the code its worker
  runs, so they must never come from untrusted input (`SECURITY.md`).

## v4.3.0

The universal research engine's next stage (published 2026-12-19), delivered
as the approved development plan's milestones on one branch, and additive on
the v4.2 contract. `CHANGELOG.md` is the record; `docs/work/v4.3.0/PROGRESS.md`
holds each milestone's evidence and hosted results.

- **Integrity and provenance** (M0, M1; ADR-0053): v4.2.1's payloads frozen;
  unseeded scopes isolated and registry identifiers derived (DET-007); the
  HTTP transport limited to `http://` and `https://` (SEC-002); a run held to
  the schedule it was given, its provenance, and an opt-in manifest identity
  version 2.
- **The numerical foundation and selection statistics** (M2; ADR-0054,
  ADR-0058): distributions, factorizations, optimisers, quadrature and the
  identity of an estimate; PBO, the Reality Check, SPA and the minimum track
  record length; the world's day counts.
- **Capture, historical universes and reference packs** (M3; ADR-0055,
  ADR-0059).
- **The trial ledger and its executors** (M4; ADR-0072).
- **Validation over backtests and selection-aware promotion** (M5; ADR-0073).
- **Econometrics, Fama-MacBeth, PCA and regime models** (M6; ADR-0074,
  ADR-0075).
- **The model protocol, ML datasets and the optional distributions** (M7;
  ADR-0057, ADR-0064).
- **Execution realism and per-venue execution** (M8; ADR-0060 to ADR-0062).
- **Construction on the run's path, every solver certified** (M9; ADR-0063).
- **Global markets** (M10; ADR-0065 to ADR-0067, ADR-0076, ADR-0077): FX deals,
  rates instruments, volatility models, futures and forwards, funds and ETFs,
  reference packs and lot relief.
- **Performance, backends, a columnar reader, incremental features and
  Windows** (M11; ADR-0057): the pipeline, a backtest, its replay and marks
  each at least 1.5 times as fast as at M11's start on hosted Linux (PC-09),
  every identity identical; Windows supported (GAP-35).
- **Reinforcement and deep learning, stress families and regimes** (M12;
  ADR-0069, ADR-0078).
- **The lab, venue controls, release engineering and the 4.3 freeze** (M13;
  ADR-0068, ADR-0071; FUT-044).
- **Depth** (After M13; ADR-0070): L2 and L3 records replayed into the run's
  book, the queue models behind it, and at least 50,000 book events a second.

Accepted for later: FUT-049 to FUT-055 for v4.4, and FUT-042, FUT-047 and
FUT-048 for 5.0. (v4.4.0 delivered them, but for FUT-054, which the owner retired.)

## v4.4.0

The engine completed (published 2026-12-27): what the earlier releases had left for
later, built on the v4.3 contract, and the engine then searched for what it still
lacked.
`CHANGELOG.md` is the record; `docs/work/v4.4.0/PROGRAMME.md` holds each
workstream's evidence and hosted results.

- **What was accepted for later** (FUT-042, FUT-047 to FUT-053, FUT-055): a
  manifest that names a run's registry, a record that names its schedule, exact
  apportionment of an execution schedule, a paused replay captured, a delisting
  that settles what is held through it, a normal distribution alike on every
  host, a hidden Markov model over several series and Johansen's small-sample
  correction.
- **Contracts** (ADR-0079, ADR-0080, ADR-0083, ADR-0090, ADR-0091): credit
  default swaps and an index of them, total return swaps that reset, securities
  loans marked daily, structured notes on one name or several, barriers watched
  at every price, the conventions of overnight and term rates, and a linker's
  deflation floor.
- **Currencies** (ADR-0082, ADR-0084, ADR-0085): a run's series in the currency a
  caller asks for, a forward valued before it settles, and forwards dealt on
  margin.
- **Execution** (ADR-0086, ADR-0087, ADR-0095, ADR-0097 to ADR-0100): orders
  filled through the displayed book, a place kept among the orders a feed
  records, every driver told what a backtest is told, an account on margin, what
  a strategy hears of its orders and may ask of a venue, and orders that are
  alternatives.
- **Construction and capital** (ADR-0088, ADR-0096): diversification and risk
  parity within limits that depend on size, and capital moved between a run's
  strategies while it runs.
- **Time, settings and names** (ADR-0092 to ADR-0094): instants counted in whole
  nanoseconds, a strategy's settings kept with their types, and one identifier
  stream a run, with a branch for a continuation that is not a repeat.
- **Held to the releases before it** (ADR-0101): every call, protocol, payload and
  result of v4.3.0 tried on this one, and this release's own formats frozen.
- **Speed** (ADR-0081, `docs/work/v4.4.0/FUT-054-CLOSURE.md`): every run path read
  1.807 to 2.114 times M11's start on hosted Linux (run 52082674755), with
  everything above in the library. The objective was twice; it was not reached and is retired by the
  owner's decision (D-17).

## v4.5.0

The engine examined from its code, and corrected. `CHANGELOG.md` is the record, and
`docs/work/v4.5.0/` holds the findings, the capability matrix, the market conventions it rests on with
their sources, the thirty-five experiments, and what is left for a later version.

- **What a contract is worth, and what it costs** (ADR-0102, ADR-0103, ADR-0120): contracts worth no
  multiple of their price, every charge of the fill's own size, charges by date, minimum and rounding, and
  what size costs in an auction.
- **What a venue lets an order do** (ADR-0104 to ADR-0107, ADR-0110, ADR-0130): locked limits, same-day sales,
  odd remainders, short-sale tests, one day's liquidity shared, packages at a net price, terms that change on
  a date, and a largest order.
- **What a holder is owed and may do** (ADR-0108, ADR-0111, ADR-0119): dividends paid later and taxed,
  conversion both ways, and an issuer's exchange that covers a short.
- **Instruments** (ADR-0112 to ADR-0114, ADR-0128): options where prices go below nothing, any payoff of a path,
  swaps of any two legs, caps, floors and swaptions, variance and volatility swaps, and commodities held.
- **Several strategies in one account** (ADR-0109, ADR-0117, ADR-0125, ADR-0132 to ADR-0135, ADR-0137): what one
  tells and sells another, what each has made, news that says what it answers, a failed one closed out, and none
  asking in another's name.
- **Margin and limits** (ADR-0118, ADR-0122 to ADR-0124, ADR-0127 to ADR-0129): an account judged once its instant is
  whole, shorts on margin, what answers for margin, limits on currencies, lines both ways, and a researcher's
  own margin model saved.
- **Research** (ADR-0115, ADR-0116, ADR-0121, ADR-0131, ADR-0136): networks as models, what a run is paid read from
  files, costs by side, episodes that begin where they are told, and a filter over series published at
  different times.

# Deliberate boundaries

Not built, on purpose. Each has a reason, and each stands until its own ADR
reopens it under the principles ADR-0056 binds every such decision to; most
have a regression test that a future "simplification" would have to break first —
`tests/regression/test_shared_names_stay_distinct.py` and
`test_venue_concepts_stay_distinct.py` hold the reasons.

- **No single runtime spanning all engines.** The run layer has one owner
  (`RunEngine` over `ExecutionPipeline`, four drivers), and `alphalab.lifecycle`
  is joined to it by a query with a refusal. Reporting, the feature store, the
  factor library and the rest stay standalone: ADR-0009 is a description of the
  codebase that became a rule, and chaining them would create a runtime nobody
  asked for.
- **No allocation visibility inside `StrategyContext`.** Reservations and
  contributions are *post*-intent facts. Showing a strategy the capital its own
  intent will later reserve invites it to pre-size, duplicating the allocation
  engine's authority (ADR-0015). The contribution ledger is read for attribution
  only. What a strategy is shown, since v4.4, is the amount it was given
  (`context.capital`, ADR-0096): it comes before any intent, and a run may now move
  it. What has been reserved or committed against it, by whom, and what is left, it
  is not shown.
- **Depth reaches one optional hook, and never `StrategyProtocol`'s.** Since
  v4.3 (ADR-0070, BDY-003 reopened) depth records replay into the run's book and
  a `DepthReceived` or `BookUpdated` reaches `on_depth`, for a strategy that
  subscribes to `depth` and defines it (`DepthStrategyProtocol`), and no other
  hook: delivering a book to `on_quote` would hand existing strategies a payload
  they were never written for. `SnapshotCreated` reaches none. Pinned by the
  routing test (ADR-0032, AC-31 extended). What stays outside: native pegged
  orders, and any venue's matching rules. (Since v4.4 a run may state a fill
  policy that walks the book, ADR-0086, and a queue model that keeps a place by L3
  order id, ADR-0087; and a depth record may state its instant in whole
  nanoseconds, ADR-0092.)
- **No per-environment promotion policy.** A strategy version has one stage
  across all environments and `PRODUCTION` means "live somewhere". A policy that
  differs between `paper` and `live-eu` is not expressible, and making it so
  would put a second source of truth beside the deployment ledger. v3.5's
  `StrategyLifecycleStage` does not change this: it is finer-grained on the
  *maturity* axis and still one stage per strategy version, naming no
  environment at all.
- **No remediation in health or reconciliation.** Both detect and report.
  Nothing cancels an order, reconnects an adapter, pauses a progression or edits
  either side of a reconciliation, and neither side is declared authoritative —
  re-sending an order that actually exists would duplicate it, so that decision
  stays with the caller.
- **No default tolerance anywhere.** A metric with none stated is reported
  not-comparable rather than compared for equality. A hidden `== 0` calls a
  one-cent difference a break and a hidden `0.01` says a cent is fine for a
  position count; both are policies nobody chose.
- **No exposure computed by the comparison layer.** What a book means by
  exposure depends on whether it holds shares or contracts, so it is supplied by
  the caller from whichever authority their book calls for. A third exposure
  site would be the one that forgot the multiplier.
- **Durable state for the v3.5 values — since v3.12.** The reason this was a
  boundary was that a new field would have made every earlier payload
  unreadable; v3.10's schema upgrades removed that reason, and v3.12's
  evidence store files manifests, fingerprints and reports under their own
  identities (BDY-008, OFE-016). `LifecycleState` itself is unchanged.
- **No `SettlementPolicy` object.** `STRICT_MATCH` is the only settlement rule
  because no alternative exists: a permissive mode could only book honestly —
  making the book mixed, which the next valuation refuses without rates — or
  convert, which is FX and is a deliberate act with a recorded rate (ADR-0028,
  ADR-0035).
- **No triangulation unasked, no implicit inversion, no default rate.** A
  configured rate is an invented one. `with_inverses()` will mint the opposite
  direction, and `cross_rate(base, quote, via)` a cross rate through a third
  currency the caller names; each marks what it mints as `derived` (ADR-0020,
  ADR-0035).
- ~~**No migration framework.**~~ **Replaced in v3.10** (BDY-007, PER-001): every
  snapshot subsystem declares its schema history and upgrades an older payload
  through explicit, pure steps that refuse rather than invent (ADR-0045).
- **No authentication, IAM or federation.** Out of scope per ADR-0018. Until
  v3.11 the library held venue credentials — an `api_key` and signing secret in
  `broker.transport.VenueCredentials` for the HMAC-signed venue transport — and
  `alphalab.enterprise` kept secret *references* with rotation metadata. Both
  are application concerns and left the library in v3.11 (BRK-007, BND-002;
  ADR-0046); it now holds no credential of any kind.
- **No supervised live *process*.** Restart policy, alerting and scheduling are
  an operator's concern. `live_health` answers "should a human look at this?"
  for a run this process is driving, and v3.5's `evaluate_health` answers the
  same question in structured form from observations somebody supplied; acting
  on either answer is still the caller's.
- **No CLI, no server, no daemon, no event bus.** AlphaLab is a library with no
  composition root and no declared entry point, and a test asserts it.
- **No way to fill a missing price.** `MissingValuePolicy` has `REFUSE` and
  `DROP_ROW` and deliberately no `FILL`. Forward-fill, interpolation and
  last-known-value each invent a print that never happened, and the invention is
  invisible by the time it reaches an equity curve. The absence is structural
  rather than a member that raises, so the option is not discoverable and then
  refused (ADR-0036 decision 3).
- **No repair of an impossible bar.** A bar with `high < low` is a row whose
  meaning is unknown, not one with a small error in it; clamping it produces a
  plausible bar the source never reported.
- **No holiday data, and no corporate-action feed.** `MarketCalendar` and
  `apply_adjustments` are the mechanism and the arithmetic; the data is an
  application's to supply. An exchange's holiday list changes annually and
  differs between segments of one venue, so a list baked in here would be wrong
  within a year while looking authoritative — the same position v2.11 took on
  taxonomies and v2.17 on FX rates.
- ~~**No curve bootstrapper.**~~ **Reopened in v4.3 on its own reason**
  (ADR-0065, TD-90). `YieldCurve` holds *observed* yields and v3.4 deliberately
  did not make it a discount curve. Bootstrapping requires choosing an
  interpolation scheme over an incomplete set of quotes, and the choice changes
  every forward rate read off the result — which is the researcher's decision,
  not a library's. `alphalab.rates` keeps that decision the researcher's:
  - a `DiscountCurve` cannot exist without a named `Interpolation`;
  - a read beyond its last pillar is refused unless it states an
    `Extrapolation`;
  - `bootstrap_curve` solves each pillar to a stated tolerance from quotes the
    researcher supplies, and refuses a quote it cannot meet.

  `YieldCurve` and `discount_factor_at` are unchanged (ADR-0039 decision 11).
- ~~**No fixed-income engine.**~~ **Reopened in v4.3 on its own reason**
  (ADR-0065, BDY-014). Floating and inflation-linked coupons, swaps, credit and
  default were absent because each needs a model whose choice is the
  researcher's. `alphalab.rates` keeps the choice the researcher's:
  - swaps, floaters and inflation-linked bonds book by their declared terms and
    are valued on a curve the researcher bootstrapped (ADR-0065);
  - since v4.4 so do credit default swaps, total return swaps, securities loans
    and structured notes, from inputs the researcher states (ADR-0079), and
    credit indices, resetting swaps, loans marked each day, and notes on several
    underlyings or with a watched barrier (ADR-0083);
  - since v4.4 an overnight rate, a payment and a term index follow the conventions
    their document states (ADR-0080, ADR-0090), and a linker's deflation floor is
    valued by the inflation model and volatility the researcher states, with none
    assumed (ADR-0091);
  - the day counts of the world's bond and swap markets are in
    `conventions.daycount` (N21): 30E/360, 30E/360 (ISDA), ACT/ACT (ISDA),
    ACT/ACT (ICMA), ACT/365L, NL/365 and BUS/252. A basis that needs an
    instrument's own terms -- its coupon period, termination date or business
    calendar -- takes them explicitly and never infers them. ICMA's notional
    periods for an irregular coupon stay the schedule's own.

  `alphalab.macro.bond` is unchanged: it covers what a fixed-rate bond with known
  coupon dates admits exactly. Caps, floors and European swaptions are in since v4.5, under a model
  the researcher states (ADR-0113). What stays out: a bond's embedded calls and puts,
  other options on rates, CVA and XVA, and default simulation.
- **No volatility-surface fit; between expiries, only by name — since v3.13.**
  A `VolatilitySurface` interpolates along strikes at a matching expiry. Between
  two quoted expiries it interpolates only when asked to by name
  (`ExpiryInterpolation.TOTAL_VARIANCE_LINEAR`, FEA-005): variance accumulates
  with time, so total variance is the quantity that interpolates, and an expiry
  outside the quoted range or total variance that falls with expiry is refused
  rather than extrapolated or smoothed. An SVI or SABR fit stayed out: a model
  with parameters somebody has to choose and defend (BDY-015). **Since v4.3 it
  is in, on that reason's terms** (ADR-0066, TD-95). `options.models` fits SVI
  and SABR per expiry, and each fit is an estimate that records its choices:
  the quotes and their weights, the bounds, the start, the method and its
  tolerance. A fit that does not converge returns no parameters. Butterfly and
  calendar arbitrage are refused by name on a stated grid, local volatility is
  read only from a checked surface, Heston is priced in semi-closed form and
  fitted across expiries, and a seeded Monte Carlo pricer gives the same bits
  on every host (TD-96, TD-97; `docs/VOLATILITY.md`). Since v4.5 it prices any payoff
  of one path that the researcher writes (ADR-0112), and variance and volatility swaps are valued
  (ADR-0114). **Since v4.4 structured notes are
  in** (ADR-0079, ADR-0083, FUT-055, LIM-014): a note on one underlying or
  several, with conditional coupons, early redemptions, a piecewise-linear
  redemption and a barrier watched on closes or continuously, books by its
  declared terms and is valued in closed form or by seeded Monte Carlo, under
  one stated volatility an underlying.
- ~~**No American option pricing.**~~ **Implemented in v3.13** (NUM-006,
  BDY-016): a Cox–Ross–Rubinstein lattice prices early exercise and discrete
  cash dividends, its step count part of the model's stated assumptions, and an
  implied volatility can be inverted through the lattice an American quote was
  priced on. The Black–Scholes–Merton closed form stays European, and says so in
  `ModelAssumptions.prices_early_exercise`.
- **No inferred roll rule.** Volume, open interest and days-to-expiry each give
  a defensible answer and they disagree. A `RollPolicy` has no default, and a
  trigger refuses the input it needs rather than approximating it from another —
  approximating is a different rule reported under this one's name.
- **No exchange registry, tick table, lot schedule or venue list.** The same
  position `MarketCalendar` takes on holidays, for the same reason: an exchange
  revises them, they differ between segments of one venue, and a table baked in
  here would be wrong within a year while looking authoritative.
- **Trade prints and depth only when declared.** A `price`/`size` pair is
  indistinguishable from a partially populated bar without a declaration, so
  since v3.12 a print is read only from the columns a caller names
  (`TradeColumns`, FEA-004) and never detected from a header; since v4.3 depth
  is read the same way, L2 level changes through `DepthColumns` and L3 order
  events through `OrderEventColumns` (ADR-0070, BDY-018 changed for depth).
- **No marketplace logic.** AlphaLab provides fingerprints, manifests,
  certification reports and portability reports; listing, publishing, purchase,
  payment, subscription, ranking, search, seller and buyer accounts, licensing
  and tenancy belong to the application that consumes them. A regression test
  sweeps the v3.6 modules for any of it, and none of them names a consumer.
- **No overall certification score.** A blended figure would decide how many
  failed properties one passing one outweighs — a policy presented as a
  measurement. The report states eight properties and stops.
- **No verdict accepted as evidence.** Certification takes runs, manifests,
  observations and measurements and derives every judgement itself; it has no
  field for a health report, an assessment or a status.
- **No dependency resolver and no environment snapshot.** A dependency closure
  is declared, with its completeness stated. Listing "whatever is installed
  here" and calling it exact is the false reproducibility claim the manifest
  exists to prevent. v3.13's `read_lock_file` reads a lock file's text into that
  declaration and resolves nothing: it opens no file, reads no environment, and
  states a closure exact only when the lock is one (OFE-019, BDY-020).
- **No adaptation for portability.** A strategy that needs a capability an
  environment lacks is not portable there; nothing converts an order type,
  drops a short or retunes a parameter to make it fit.
- **No v3.6 value on `LifecycleState`**, for the reason v3.5 gave: a field there
  would move its schema. A fingerprint, manifest or report is a value the caller
  holds, and since v3.12 the evidence store files each under its own identity
  (OFE-016, the bullet on v3.5 values above); a registered version still stores
  no fingerprint.
- **No default availability.** A record whose source does not say when it was
  knowable is `UNKNOWN` and never read — not assumed available when observed,
  which is how period-end-stamped data looks ahead. There is likewise no
  default calendar, staleness bound or vintage policy (v3.7).
- **No hindsight vintage policy.** Reading today's restatement at a past
  instant is not offered; `restatements` measures hindsight under its own name.
- **No forward fill of a price, and no knowledge frame joined to prices by a
  loosened guard.** `align_prices` is a checked join (v3.7).
- **No regime taxonomy, and no p-value in an event study.** Labels are the
  caller's words; events cluster in calendar time, so a test assuming
  independence overstates significance by an unmeasured amount.
- **No vendor data feed of any kind** for events, alternative data or
  fundamentals, and no LLM, AI-service, Quant-Mind, OpenBB or RedDesk
  integration.
- **No silent scaling of capital.** An account asked for more than it holds
  refuses the whole plan unless `PRO_RATA` is stated, and then the scale is
  recorded; a capital limit is never met by scaling (v3.8).
- **No unconstrained answer behind an infeasible one.** A construction whose
  constraints cannot all hold is `INFEASIBLE`, names the conflict and carries no
  weights; nothing is relaxed and no fallback objective is tried (v3.8).
- **No default risk aversion, `τ`, view confidence, market portfolio,
  tolerance or shrinkage intensity.** Each is a choice with no neutral value
  (v3.8).
- **No enforcement in a risk budget.** A breach is reported with the bucket and
  the limit named; nothing rebalances (v3.8).
- **No broker adapter in capital allocation.** A broker and an account are
  identifiers an application maps to its own adapters and credentials, none of
  which reach AlphaLab (v3.8).
- **No capability discovery, and no silence read as support.** A venue's
  capabilities are declared by the application that has the adapter; an answer
  nobody gave is `UNDECLARED`, and a check that meets one is `UNDETERMINED` —
  never compatible (v3.9).
- **No vendor inside the execution contract.** Adapters translate their venue's
  messages into normalized events; AlphaLab names no venue, holds no credential,
  opens no connection and defines no vendor message structure (v3.9).
- **No venue event in the broker's event log.** Normalized events are judged and
  applied to the mirror; `BrokerState.events` keeps its closed set of types and
  the broker snapshot schema is unchanged (v3.9).
- **No retry of a venue's refusal.** A rejected child fails its algorithm run;
  what to do next is the caller's decision (v3.9).
- **No conversion inside a routing decision.** A venue quoting in another
  currency is ineligible, not converted; routing compares like with like
  (v3.9).
- **No default urgency, quote age or tolerance, and no best-execution claim.**
  Each is a choice with no neutral value; whether an order may be routed away
  from a venue at all is not something AlphaLab knows (v3.9). v3.13 keeps it:
  `estimate_urgency` derives an urgency from risk aversion, volatility and
  impact the caller states, none of them defaulted; iceberg randomization is
  off unless asked for; and the optimal split claims the lowest cost under the
  caller's quotes and cost models, not best execution (BDY-026).

---

---

# External dependencies

Real, and not AlphaLab's engineering to complete.

- **Verification against a commercial venue.** The market-data WebSocket client
  is the library's. The signed venue transport is not: it left in v3.11 with the
  credentials it held (BRK-007), and is the reference adapter in the test tree
  (`tests/reference_adapter/transport.py`). Both are written to protocol and
  exercised end to end over real sockets against local servers that verify
  signatures, timestamp windows, idempotency keys and accept tokens. Neither has
  been pointed at a commercial venue: this environment has no network egress and
  holds no vendor credentials. Both say so in their own docstrings.
- **Named vendor request shapes.** Pointing a transport at a named venue needs
  that venue's request shapes, which differ per venue and belong to an adapter.
- **FX data.** v2.17 adds the rate-feed *boundary* — ordering, deduplication,
  conflict refusal, provenance and staleness — and **not a single rate**. Since
  v4.4 the same boundary takes forward curves and discount factors, which an
  account may value its unsettled forwards at (ADR-0084), and holds none.
- **Market calendars and corporate actions.** v3.1 adds the calendar
  abstraction and the split/dividend arithmetic, and **not one holiday and not
  one action**. Both are vendor- or exchange-supplied and change on their own
  schedule.
- **Market conventions.** v3.4 adds the convention *contract* — the tick
  schedule, the lot specification, the settlement rule, the multiplier — and
  **not one venue's values**. An exchange publishes them and revises them.
- **Deposit and discount curves.** `covered_forward_rate` requires both deposit
  rates and the day-count basis as arguments, and AlphaLab ships no curve and no
  quote. Since v4.3 `alphalab.rates` bootstraps a curve from the quotes a caller
  supplies, under an interpolation the caller names (ADR-0065). A computed parity
  forward is arbitrage-free and is not a price anyone traded.
- **Futures margin figures.** A clearing house sets initial and maintenance
  margin per contract and revises them without notice. `ContractMarginSpec`
  carries what was published, and `position_margin` refuses a specification
  dated after the research instant.
- **Crypto venue specifications.** Funding interval, fee tier, price source,
  minimum notional and settlement asset differ per venue and per contract.
  `VenueSpecification` declares them; AlphaLab holds no exchange adapter, no API
  client and no credential.
- **A reader for any binary columnar format.** Parquet is expressible in
  provenance through `RawSource.media_type`; reading it needs a third-party
  dependency, and AlphaLab has none.
- **Classification data.** v2.11 supplies the security master's *mechanism* and
  v2.15 its provenance. AlphaLab ships no taxonomy and no reference-data feed, so
  a sector breakdown requires an operator who declares one. Since v3.12 the
  registry classifies along any dimension the caller names -- industry,
  country, issuer, rating -- by the sector's rules (`DimensionHistory`), each
  with its own provenance and consumers. v3.8's risk budgets and
  construction read any classification a caller supplies with a named source —
  a country file, say — and AlphaLab holds none.
- **What a rerun needs.** A reproducibility manifest identifies the dataset
  bytes, the strategy code, the dependency set and the engine; AlphaLab stores
  none of them. The live objects a run records -- by type and, since v4.0, by
  configuration (PER-008) -- are supplied back by the caller, and a restore
  refuses one configured otherwise.
- **What an environment offers.** Every `TargetEnvironment` is an application's
  declaration of a broker's, a market's and a runtime's capabilities; AlphaLab
  discovers none of them.
- **Runtime observations and resource measurements.** Supplied by whoever
  watched the deployment or timed the run. AlphaLab observes and measures
  nothing on its own.
- **Events, alternative data and fundamentals.** v3.7 adds the point-in-time
  contract and **not one record**: the rows, the bytes they were read from, a
  vendor's line-item names and the price a valuation divides by are the
  caller's.
- **Portfolio and risk inputs.** v3.8 estimates a sample covariance and nothing
  else. Expected-return forecasts, market values for an equilibrium prior, views
  and their confidence, factor data, FX rates, account balances and the mapping
  from a broker or account identifier to an adapter and its credentials are the
  caller's.
- **Venues.** v3.9 adds the execution *contract* and **not one venue**: the
  capability declaration for a real venue, its quotes, volume profiles, printed
  volume and benchmark prices, and the adapter that translates its messages into
  `VenueEvent`s are the application's.

---

---

# Known limitations

Built, with a stated limit. Each has a ledger entry that gives its reason.

- **Per-order memory** (PRF-011): the OMS order book, execution reports by
  order, and a live session's routed and settled orders hold an entry for every
  order a run places -- exactly-once handling of a venue's late or repeated
  report needs the order it names. Retention bounds the logs, not these;
  checkpoints carry only what changed. Since v4.4 a run that bounds its histories
  keeps the closed ones as bytes (ADR-0089): about 430 bytes an order where it
  took 2,573, and about 1,050 in a live session where it took 5,668. It still
  grows with every order.
- **One-asset path cost** (PRF-006, PRF-012): against v3.9 on one machine (five
  interleaved rounds, measured for v3.13.0) the portfolio-engine micro-benchmark
  runs at 1.61x v3.9's time (exact per-currency totals and instrument economics
  on every fill), a one-asset backtest 1.14x, a replay 1.15x, the pipeline 1.07x
  and the OMS 0.81x -- inside PRF-006's budget. The per-record checks of the
  capabilities the one canonical path carries are paid whether or not a run
  configures them; a second path per configuration is what the architecture
  refuses. Measured again for v4.0.0 (five interleaved rounds of 3.9.0, 3.13.0
  and 4.0 on one machine): portfolio engine 1.33x, backtest 1.10x, replay 1.07x,
  pipeline 1.10x and OMS 0.70x of 3.9.0, inside the budget in every round, and
  every median within 0.99x-1.00x of 3.13.0 (`docs/audit/V4_RELEASE_AUDIT.md`).
  Against v3.11.0, whose paths v3.12 and v3.13 cost more than, v4.4.0 is faster:
  a backtest, a replay and the pipeline take 0.52x to 0.61x of its time under
  Python 3.12, 3.13 and 3.14 on one machine, with identical totals
  (`docs/audit/scripts/one_asset_against_v3_11.py`; PRF-012, closed).
- **The measured operating envelope** (LIM-006, delivered in v4.4): one run grown
  along twelve axes, to 40,000 assets, 8,000 strategies, 800 venues, two million
  records and a million orders, its next record costing what it did at the
  smallest size, and how many events a second one process takes in for up to a
  thousand strategies: `docs/SCALE.md`, with what still grows and why, and the
  benchmarks that measure both again (`benchmarks/benchmark_scale_envelope.py`,
  `benchmarks/benchmark_event_rates.py`). They are benchmarks of the library, not
  of a deployment or a venue. Also measured: 20,000-record checkpoint chains and
  construction at 10,000 assets (`docs/audit/V4_RELEASE_AUDIT.md`), and since v4.1
  a paused replay's checkpoint: a flat 3.2 KB and about 0.15 ms of capture a
  record replayed with every history kept, and falling to under 300 bytes a
  record at 32,000 records with a retention policy (`docs/audit/V4_1_RELEASE_AUDIT.md`).
  Since v4.3 (M11), a 500-asset book held over ten years of daily bars --
  1,260,000 records -- runs and gives its `result_id` in 115 CPU seconds with
  the collector paused (140 with it running) within a peak of 5.3 GB on the
  reference machine, against five minutes and 6 GB
  (`benchmarks/benchmark_spine_scale.py --budget`, which fails over either), and
  CI holds a year of it within 90 CPU seconds and 800 MB under every
  interpreter. The stress programme re-run at M11 (`docs/audit/scripts/stress_v4_3.py`)
  ran every scenario above, each passing its checks. Throughput: M11 requires
  each of the spine set's four run paths -- the execution pipeline, a backtest,
  its replay and marks -- to run at least 1.50 times as fast as at M11's start,
  side by side on one runner in every authoritative hosted Linux cell
  (`benchmarks/benchmark_spine_set.py`; the owner's revision of 2026-12-06).
  Since v4.4 they read 1.783 to 2.334 times there in four runs, and 1.807 to 2.114
  with all of v4.4 in the library, above the owner's revised minimum of 1.70
  (D-16). The original objective, twice
  (FUT-054), was not achieved and is retired by the owner's decision (D-17,
  `docs/work/v4.4.0/FUT-054-CLOSURE.md`): what limits a record now is the
  step's intermediate states and the identifiers and events a run records. The
  engine stays pure Python: a native-compilation spike was evaluated and not
  adopted. Beyond the measured sizes is extrapolation. A run is single-threaded
  by design; parallelism is one run per process, which the host owns.
- **A strategy's configuration is read back as JSON reads it** (LIM-004): a
  `Decimal` in `configure`'s value reads back as its exact text, a tuple as a
  list, a non-string mapping key as its text, an enum, `UUID` or dataclass as its
  projection; a set, a non-finite float or another object is refused at capture.
  v4.1 states that as a tested contract (`docs/STATE_MODEL.md`). Nothing on the
  execution path reads the value, and a run's identities are the same before and
  after a restore; durable strategy state goes through `StrategyStateProtocol`,
  which round-trips exactly. Since the v4.2.0 candidate a strategy that declares
  its configuration's type reads it back typed (FUT-002, above), and since v4.4 so
  does one that declares nothing, given its settings as a `TypedConfiguration`
  (ADR-0093). Settings given plainly read back as stated here, because writing them
  another way would move the identity of every run already recorded.
- **A capture's trace costs more than the plan's budget** (LIM-013, profiled and
  made cheaper twice in v4.4): series and trace together cost 6.8 to 8.2 percent
  of a run whose strategy does no work of its own on the reference machine, and
  6.82 to 12.82 on hosted Linux before the second. The plan budgeted 10 percent.
  The series alone costs 0.8 to 2.7 percent on that machine and 0.34 to 6.29 on
  hosted Linux (`benchmarks/benchmark_capture.py`). The owner approved 15 percent as the
  ceiling (PC-07): the benchmark enforces it, and a result above it is a failed
  gate. PC-07 is judged on hosted Linux under CPython 3.12, 3.13 and 3.14. A
  fixed reference machine monitors regressions, and hosted macOS timing is
  diagnostic only (the owner's decision, 2026-11-16). The trace is opt-in, and
  its cost is a fixed amount of work per step, so a faster run raises its
  share: v4.4's faster step brought it to 15.59 in one hosted cell, until the
  capture was made cheaper (D-16).
- **Selection statistics assume stationarity** (LIM-011): CSCV, the Reality
  Check and SPA treat a sample as stationary; a regime change inside it violates
  them, and the result states the assumption rather than testing it (ADR-0054).
- **Pure-Python numerics at scale** (LIM-010): the core's eigensystems,
  optimisers and distributions are pure Python, and slow for large problems:
  a 500 x 500 eigensystem takes about 21 s, and a thin SVD of that size about
  four minutes (`benchmarks/benchmark_numerical_foundation.py`). Speed is the
  optional backends', each cross-checked against the core (ADR-0057,
  ADR-0058).
- **Run provenance is evidence of integrity, not of authenticity** (LIM-009): a
  digest match shows the schedule supplied is the one bound, not that it is
  authentic; a consistent forgery by someone who can run code is detected only
  by a rerun, and the vocabulary never claims more (ADR-0053).
- **Transcendental functions in the standalone engines** (LIM-005): since v4.1 a
  run's record -- and so its `result_id` -- is host-independent: money is
  `Decimal`, and every float a run records comes from `+ - * /`, `sqrt`, `fsum`
  or a correctly rounded power (REP-005). Options pricing, rates conventions,
  the EWMA risk model and FX research call the host's `libm` (`exp`, `log`,
  `pow`), which may round differently in the last bit on another host; their
  figures enter no run record, and the certificate records them rounded.
- **Time** (DAT-007, DAT-008): local-time computation depends on the host's IANA
  time-zone database. An instant given as a float of Unix seconds resolves about
  0.24 microseconds today, and what a finer source stamped is lost from it; since
  v4.4 a source can be read as `Instant`s, whole counts of nanoseconds, which lose
  nothing (ADR-0092).
- **Persisted enum names** (PER-004): a plain enum persists by its class and
  member names, which are therefore part of the format, pinned by a test.
- **Linux, macOS and Windows** (BDY-027): the supported systems, each a required
  CI cell under CPython 3.12, 3.13 and 3.14 (LIM-007, closed in v4.1). Windows
  since v4.3 (GR-8, GAP-35): every gate passes there, the release's own checks
  included. Windows ships no IANA time-zone database, and the core declares no
  runtime dependency, so a caller there installs `tzdata`; without it a time
  zone is refused with that advice (`data.time.resolve_zone`). Until v4.3
  Windows had never run a gate and was not claimed.
- **The release ADRs' limitations** (LIM-001, LIM-003, and what is left of
  LIM-002): each re-read against the code and kept with its reason -- among them
  a cap on a group's exact contribution to risk, which is not convex, and a
  VWAP's profile resolution. LIM-002's limits on construction were lifted in
  v4.4: maximum diversification takes a turnover limit and a volatility cap, a
  group takes a risk budget inside another objective, and risk parity may short
  or be asked for the nearest book its constraints allow (ADR-0088).

---

# Future work

Accepted for a later release, each with what it is not yet, what happens in the
meantime and what closes it. `tests/regression/test_nothing_is_left_for_later.py`
holds this list to the ledger: an entry may be left for later only here.

The program's entries were proposed by the v4.1.1 future-readiness audit
(`docs/audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`); accepting each, and its
horizon, is the maintainer's decision. The candidate itself delivered the rest
of what the audit proposed (section *v4.2.0*, above).

Every entry accepted by the v4.1.1 program, the margin milestone and the v4.2.0
global gap audit was delivered in v4.2.0. The global gap audit that followed
those deliveries (phase 2, `docs/audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`)
proposed eight entries, and phase 3 delivered all of them on the candidate
branch, after its validation at `350f3f7` -- each is in section *v4.2.0*, above.

The phase 3 global gap audit that followed proposed seven entries; each is a
boundary of what phase 3 delivered, stated in ADR-0051's known limitations, and
conservative or refused where it binds. Phase 4 delivers them on the candidate
branch after its phase 3 checkpoint at `bbc4085`; those still below are not yet
delivered. The phase 4 global gap audit proposed the others below, each a
boundary of what phase 4 delivered; the phase 5 engine integration audit
(`docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE5.md`) proposed three more, which
phase 6 takes up in turn; those still below are not yet delivered. The
phase 6 engine integration audit (`docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE6.md`)
proposed three more.
Every horizon is a proposal for the maintainer to confirm.

Nothing is accepted for later now. What v4.5.0 examined and did not build is a register of its own,
`docs/work/v4.5.0/FUTURE_CAPABILITIES.md`, with what each would take and why it is not there; none of it is
accepted work. v4.4.0 delivered the last of it, a manifest that names a run's
registry without being asked to (`manifest_with_provenance`, ADR-0052), and moved no identity to
do it. What is proposed next is listed here again, by ledger id.

---

# Planned before v4 — the former optional list, re-classified (historical)

Kept as the record of how the pre-v4 audit (v3.10) re-classified every item this
document had listed as optional future evolution through v3.9. Every planned item
was delivered by v3.13.0; the boundaries and the external item stand above.

**Planned** — each an item in `docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`:

| Item | Ledger | Release |
| --- | --- | --- |
| Richer portfolio construction: estimated shrinkage, EWMA and factor-model covariance, costs in the objective, rounding to lots (cardinality and joint lot selection are integer programs: an explicit boundary, ADR-0046) | OFE-002 | v3.11 — delivered |
| Neutralization against several continuous exposures at once, by a rank-revealing solve | OFE-004 | v3.11 — delivered |
| A deflated Sharpe ratio; Holm and false-discovery-rate corrections beside Bonferroni | OFE-005 | v3.11 — delivered |
| A t-statistic on an information coefficient, corrected for overlapping windows (Newey–West) | OFE-006 | v3.11 — delivered |
| Pipeline-driven `on_fill` / `on_order` / `on_timer` | OFE-014 | v3.11 — delivered |
| A venue sequence number; persisted child bindings and request ledger | OFE-021, OFE-022 | v3.11 — delivered |
| Classification dimensions beyond sector; sector-based pre-trade limits | OFE-001 | v3.12 — delivered |
| Per-strategy capital ceilings on the execution path | OFE-003 | v3.12 — delivered |
| Execution-path delivery of external information | OFE-009 | v3.12 — delivered |
| A streaming observation set; split-adjusted and currency-converted fundamentals | OFE-011 | v3.12 — delivered |
| The optimizer's super-linear `pending_trials`, removed with the research consolidation | OFE-013 | v3.12 — delivered: the optimizer was removed (SCF-003) |
| A durable home for progressions, fingerprints, manifests and reports | OFE-016 | v3.12 — delivered |
| Health evaluated over a window | OFE-017 | v3.12 — delivered |
| Book-to-mirror reconciliation across several brokers' accounts | OFE-023 | v3.12 — delivered |
| A lock-file reader | OFE-019 | v3.13 — delivered |
| A rerun harness | OFE-020 | v3.13 — delivered |
| An optimal split; estimated urgency and randomized iceberg tranches | OFE-024, OFE-025 | v3.13 — delivered |

As of v3.13.0 every planned item is delivered; the ledger assigns nothing to a
later release.

**Kept as deliberate boundaries**: statistical regime models, which need an
estimation step with an identity (OFE-010); a half-life fitted to a decay
profile and derived alignment for a comparison, each of which would report a
fit or a pairing as a measurement (OFE-007, OFE-018); per-strategy sub-ledgers
in `PortfolioEngine`, whose question the contribution ledger already answers
(OFE-015); process supervision, hot reload and hook timeouts, which are the
host's (OFE-026) — strategy-API versioning, the part of that item a library can
own, is held since v3.13 by the public API manifest. Once ADR-0058 gave an
estimate an identity, v4.3 reopened and delivered two of them: OFE-007, as the
Ornstein-Uhlenbeck fit (ADR-0074), and OFE-010, as the Gaussian hidden Markov
model and the Markov-switching regression (ADR-0075).

**External**: a vendor adapter package (OFE-008) — a venue's request shapes
belong to the application that connects to it.

**Removed**: the two provider-vocabulary `AssetClass` enums, with the packages
that held them (OFE-012, v3.10).

The two reasons the old list gave for not building a deflated Sharpe ratio and
an information-coefficient t-statistic did not hold on re-examination: Holm's
step-down needs no assumption beyond Bonferroni's, and overlapping windows are
what a Newey–West correction is for (DOC-002).

---

---

# Versioning

**Major releases** introduce architectural milestones or breaking public API
changes. v2.0.0 unified the canonical execution domain models; **v3.0.0 freezes
the architecture and is deliberately additive** — the removals that would have
made it breaking were taken in v2.17.

**Minor releases** introduce new capabilities, and have occasionally made small,
documented breaking changes to a narrow public API where correctness required it:
v2.2.0 changed `AllocationEngine.release_reservation` to take no amount because
the reservation ledger owns it; v2.3.0 changed `alphalab.brokers`' field names so
both broker packages speak one vocabulary; v2.4.0 refused two model-registry
stage transitions that made rollback indistinguishable from promoting something
old; v2.5.0 gave a partially filled simulated order a terminal state; v2.16.0
made `governance` a required argument at every governed entry point; and v2.17.0
required the margin rates and currencies that had been silently defaulted.

**Patch releases** focus on stability, bug fixes, and performance.

**v3.1.0** made two narrow documented changes of the kind described above, both
because a v3.1 requirement contradicted a v3.0 behaviour directly:
`UniversalDataEngine.clean` now requires a `CleaningPolicy` rather than applying
an implicit one, and it — like `convert_timeframe` — derives a new dataset
version rather than replacing records in place.

**v3.4.0** made seven, all of the same class: a market convention that had been
defaulted to one market's value became required. `FutureContract.currency`,
`OptionContract.multiplier`, `OptionContract.style`, `OptionSpec.style`,
`FundingRate.interval_hours`, `CryptoInstrument.contract_size` and
`compute_funding_payment`'s `contract_size`. Each produced a number rather than
an error when it was wrong. `FxRates.convert` additionally began refusing a rate
dated after the conversion instant, which is a look-ahead it previously allowed.

**v3.8.0** made six, all in the v1 construction engine and all of the same
class: a figure produced where a refusal or the stated figure belonged.
`PortfolioAdapter.dict_to_covariance_matrix` and `dict_to_expected_returns`
refuse a missing entry rather than reading it as `0.0`; `apply_weight_constraints`
refuses a `max_sector_exposure` it cannot apply and lower bounds that force the
weights above the target, rather than ignoring the one and returning the other;
the manager's cost estimate includes `CostModel.spread_rate`, in a new last field
`TransactionCostEstimate.estimated_spread` defaulting to zero; and
`ConstraintViolated` reports the weight the constraints moved rather than the
constant `1.0`.

**v3.9.0** made five, each a state no venue can report or an input a result
cannot describe, now refused: `oms.order.Order.fill` must complete the order
exactly and `partial_fill` must leave quantity working (a `FULL_FILL` short of
the order, from `fill_status` or `StaticFill`, now raises
`InvalidTransitionError`), a fill must be positive, and `replace` must leave
something to work; a fill during a pending cancel keeps the cancel pending in
the mirror; `validate_cancel_request` refuses `EXPIRED` and `replace_order`
validates an amendment; and `broker.reconcile` refuses duplicated remote records
and a remote account in another currency.

**v3.10.0–v3.13.0**, the pre-v4 releases, made the breaking changes the pre-v4
audit required, each listed in its CHANGELOG entry's migration table. v3.13.0's
are renames and removals that give one name one contract (API-001), taken
without aliases so that v4 freezes one spelling; since v3.13 a test diffs each
release's public API with the previous release's and requires every removed or
rebound name in that release's CHANGELOG section (DOC-006).

After v3.0.0, the bar for a change rises: the invariants listed in
`nowandfuture.md` are frozen, and a change to any of them is a major release with
an ADR.

---

**v4.0.0** is the freeze of the universal engine contract. It is a major release
because it is the point from which the public API (`docs/api/PUBLIC_API.md`,
"Stability from v4.0") stops changing incompatibly until 5.0, not because it
removes anything: against v3.13.0 it adds four names and removes or rebinds none,
and it brings `alphalab.api` and the snapshot modules -- the surfaces the guides
teach -- under the freeze (API-007).
It does change behaviour where v3.13 was wrong, each listed in its CHANGELOG
entry's migration table: a restore refuses a live object configured otherwise
than the captured run's (PER-008, schemas pipeline 7 -> 8 and run 4 -> 5, every
older payload upgraded), an ingestion under a refusing cleaning policy refuses a
row it cannot read rather than dropping it (DAT-010), option pricing refuses a
non-finite input (NUM-015), and a whole-unit run fills in whole units (EXE-011).

From v4.0: a minor release adds and corrects and does not break; a breaking
change waits for 5.0 with an ADR and a migration; a persisted format moves only
by a schema step that reads every older payload.

---

# Feature notes (delivered)

Scope notes for each delivered PR, kept as the historical record of what each
engine was built to do when it shipped. Where a package changed since, its
CHANGELOG entries say how.

## PR-034 — Feature Store

Institutional feature engineering framework: feature registry, versioning,
metadata, validation, caching.

## PR-035 — Factor Library

Reusable quantitative factors: momentum, value, quality, carry, volatility,
liquidity.

## PR-036 — Options Engine

Option chains, Greeks, volatility surfaces, pricing models, strategy simulation.

## PR-037 — Futures Engine

Continuous contracts, rolls, curve analysis, calendar spreads.

## PR-038 — Crypto Engine

Spot, futures, perpetuals, funding rates, exchange normalization.

## PR-039 — Macro Engine

Economic indicators, central bank events, yield curves, inflation, GDP.

## PR-040 — Alternative Data

News, sentiment, satellite, shipping, ESG, credit cards. Since v3.7 also the
point-in-time foundation for any category of external information — events,
observations and fundamentals with source identity and versioned sets (ADR-0042).

## PR-041 — Machine Learning

Feature pipelines, training, cross validation, prediction, evaluation.

## PR-042 — Deep Learning

LSTM, transformers, CNN, sequence models.

## PR-043 — Reinforcement Learning

Trading environments, policy optimization, agent evaluation.

## PR-044 — Cloud Research

Distributed quantitative research: remote execution, worker pools, cluster
management.

## PR-045 — Cluster Scheduler

Job scheduling, queue management, distributed orchestration.

## PR-046 — Experiment Tracking

Experiment history, metrics, parameters, versioning.

## PR-047 — Model Registry

Versioning, promotion, rollback, deployment metadata.

## PR-048 — AI Research Assistant

Deterministic, offline grid-search research driver: candidate generation,
caller-supplied evaluation, best-first ranking, Markdown reporting, and the
bridge that lifts a chosen candidate into a canonical `StrategyDefinition`. No
LLM and no network.

## PR-049 — Deployment Manager

Packaging, release management, rollbacks, production deployment.

## PR-050 — AlphaLab Enterprise

Principals and sessions (no credentials accepted or stored), RBAC, append-only
audit log, multi-user workspaces, secret *references* and rotation metadata, and
a compliance snapshot. Removed from the library in v3.11 (BND-002): identity and
tenancy are the host application's, and the lifecycle takes a
`PermissionAuthority` the host supplies.

---

---

# Long-Term Vision

AlphaLab is a universal, strategy-agnostic quantitative research engine for
global markets (ADR-0056, the product charter). The researcher brings the
hypothesis; AlphaLab supplies a deterministic, reproducible and auditable path
from data to a validated result -- original strategy construction, the
mathematical, statistical and machine-learning methods the research needs,
realistic execution, systematic experimentation, validation that accounts for
selection, and the reproduction of every result, in any market the researcher
declares.

What v4.0 froze is the contract, not the capability: one execution spine with
one run owner and four drivers, a lifecycle path joined to it, durable state that
round-trips across processes, recorded identities that keep their meaning, and a
public API held stable until 5.0. Capability has grown on that contract through
v4.3.0 and v4.4.0. The rest of this document -- boundaries
that stand until their own ADR reopens them, external dependencies that are
somebody else's to supply, limitations stated with their reasons, and the future
work above -- is read through that charter.

---

# Community

Contributions are welcome; see `CONTRIBUTING.md`.

A contribution that changes an ownership boundary, a schema contract, a
documented invariant or the public API incompatibly needs an ADR and a major
release (`docs/api/PUBLIC_API.md`). A new standalone engine, a strategy, an
example, a benchmark, a test or a documentation fix follows the ordinary
workflow. A vendor adapter belongs to the application that connects to the
venue, not to this library (BND-001, ADR-0046): AlphaLab defines the contract
it implements.
