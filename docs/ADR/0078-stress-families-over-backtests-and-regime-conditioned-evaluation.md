# ADR-0078: Stress Families Over Backtests and Regime-Conditioned Evaluation -- Declared Paths, One Experiment a Scenario, Each Regime's Own Record

## Status

**Accepted** (2026-12-13), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10). It is the
record workstream WS-18 needs at M12: engine N25, "path-dependent stress
families over backtests as experiments", and the regime-conditioned evaluation
the workstream adds to ADR-0075's estimated regimes. The plan names no ADR for
it, and its design is significant enough to need one. It reverses no accepted
decision.

---

# Context

**AlphaLab stresses a book, not a path.**

- **Static shocks.** `scenario` shocks a book's exposures at one instant, with
  every magnitude declared and historical scenarios shipped as contracts
  without numbers (AC-33).
- **Post-hoc shocks.** `research.stress` adds a shock to a finished return
  series and rescales it.
- **Perturbations.** `research.perturbation` perturbs research panels and
  frames.

None of them asks what a strategy does when the path itself is different: when
a price gaps, liquidity dries up, assets stop moving together, or a schedule's
rates and dividends move. A strategy's answer is path-dependent, so the only
honest measurement is the backtest re-run over the stressed path (N25).

**Regimes are read, but a backtest is not evaluated by them.**
`research.regimes` classifies by declared rules and profiles each regime's
mean and dispersion. ADR-0075 estimates regimes as hidden Markov and
Markov-switching models, with filtered, smoothed and Viterbi states. Nothing
evaluates a strategy's captured returns regime by regime.

**The ledger holds a trial to the experiment's data** (ADR-0072). A trial whose
dataset, schedule, registry or execution assumptions are not the experiment's
is refused, by identity.

---

# Decision drivers

- **D1. Declared, never invented** (AC-12, AC-33). Every magnitude, window and
  seed is the researcher's. No historical move ships.
- **D2. Deterministic given a seed.** The same declaration over the same data
  gives the same bytes on every host.
- **D3. Every scenario is counted.** A stress family's scenarios are ledger
  records, reproduced byte for byte.
- **D4. Nothing frozen moves.** The ledger's refusals and identities, the base
  data and every existing identity stay as they are.
- **D5. `scenario` imports `alphalab.common` only** (v3.3's contract, which lets
  any book be stressed by one object).

---

# Decision

## 1. Declared path stresses: `alphalab.scenario.paths`

A stress is data, with a canonical key. The module imports `common` only.

| Stress | What it declares |
| --- | --- |
| `PriceGap` | An asset, an instant, a move: from the instant on, every price of the asset is moved by it |
| `LiquidityDrought` | An asset, a window, a spread multiple and a depth fraction: within the window a quote's spread widens around its mid, and its sizes, a bar's volume and a tick's quantity shrink |
| `CorrelationBreak` | Assets, a window, a seed: within the window each asset's own returns are reordered by its own seeded permutation, so each keeps its moves but they no longer move together |
| `RateShock` | A currency pair, a window, a move: the schedule's exchange rates of the pair within the window move by it, and since v4.4 every rate of its forward curves true within the window (ADR-0084) |
| `DistributionCut` | An asset, a window, a scale: the schedule's distributions of the asset within the window are scaled |

A `StressScenario` is a name and its stresses, applied in order. Its
`scenario_id` digests their keys.

## 2. Applied to a backtest's inputs: `alphalab.backtesting.stress`

`stressed(dataset, schedule, scenario)` returns a new dataset and a new
schedule, and leaves the base as it was.

- **Prices stay valid.** A stressed price is quantized to its record's own
  decimal grid, half to even, and must stay positive. A bar's open, high, low
  and close move together.
- **After a window, the path continues from where it left.** A correlation
  break scales every later price of the asset by the window's end over the
  base's, so no gap is invented at its close.
- **The stressed dataset is named** `<base id>+<scenario_id's first 12 hex>`.
  The stressed schedule's entries keep their instants, places and identities,
  so it orders as the base does and has its own binding.

## 3. Stress families as experiments: `alphalab.lifecycle.stress`

**One experiment per scenario.** `run_stress_family(spec, family, ...)` runs
the base experiment's spec once for every scenario, with three changes:

- the stressed dataset's identity;
- the stressed schedule's binding;
- `parent_id`, set to the base experiment's id.

The runner's inputs are the base runner's, with the stressed dataset and
schedule in place of the base ones. So the ledger's refusals hold every trial
to its scenario exactly, unchanged.

**A family's record.** A `StressFamilyRecord` names the base experiment, every
scenario's id and every scenario experiment's record. Its digest covers them
all, so a family run again reproduces it byte for byte.

## 4. Regime-conditioned evaluation: `alphalab.research.regime_evaluation`

**Labels by instant, from either kind of regime.**

- **Declared rules:** `RegimeSeries.labels_by_instant()`.
- **An estimated fit:** `labels_from_fit(fit, instants, names, decoding)`, where
  the decoding is named: `FILTERED` (each instant's most probable state given
  the past, point in time) or `VITERBI` (the most likely path given the whole
  sample, ex post).

**Each return is conditioned on the regime at its period's start**, the state
the period began in.

**Per regime, the report holds:**

- its periods and share;
- its compounded return;
- its annualised mean, volatility and Sharpe ratio, from `research.metrics`
  with a declared year and risk-free rate;
- its maximum drawdown over its own compounded returns;
- its hit rate.

A `report_id` digests the series, the labels and the choices.

## 5. Why the application lives in `backtesting`

The plan places path generators in `scenario`. Applying one reads a backtest's
own types: its dataset's records, bars, quotes and ticks, and its schedule. So
the declarations live in `scenario`, which keeps D5, and their application
lives in `backtesting` beside the inputs it transforms. That adds one edge,
`backtesting` to `scenario`, and no cycle.

---

# Settled at implementation (2026-12-13)

1. **A family runs in this process.** `run_stress_family` takes a
   `SequentialExecutor` and refuses any other executor. Each scenario's runner
   is the base runner with the stressed data in its place, a function made in
   this process, which a spawned worker importing the experiment by its
   definition could not find. A researcher who needs workers takes a
   scenario's experiment from `scenario_experiment` and runs it under a
   runner of their own that applies the stress where a worker can import it.
2. **The base is the experiment's own.** Before any scenario runs, a family
   refuses a dataset whose identity, or a schedule whose binding, is not the
   base experiment's.
3. **A scenario of schedule stresses alone keeps the base dataset**, the same
   object and identity. Its experiment differs from the base by its schedule's
   binding, as example 90's dividend cut does.
4. **A correlation break reads returns.** It refuses an asset the dataset
   holds no record of, and a price at or below zero. An asset's first record
   anchors its path, so a window that opens there reorders the returns after
   it. The rebuilt path is carried at full decimal precision; only each
   record's prices are quantized to their grid.
5. **Exports.** `scenario` and `research` export their new names when
   imported. `backtesting` and `lifecycle` export theirs on first use, so a
   trial worker's imports stay at the 542 modules they were.
6. **S-10's stress stage** (example 90). The family is twelve scenarios over
   three equities' daily bars: the base path, three gaps, two droughts, three
   breaks, a dividend cut and two combinations.
   - Run again on a new ledger, the family reproduces its record byte for
     byte.
   - Each scenario's experiment refuses the base data.
   - A two-state Gaussian hidden Markov model of the index's daily return,
     decoded as filtered, recovers the quarters the market was built calm or
     turbulent on 97 percent of days, and the book is read by those regimes.

---

# Alternatives considered

- **Let the ledger accept a transformed dataset.** Rejected. It would be a
  second identity scheme for a trial's data and a weaker refusal, where one
  experiment per scenario keeps both unchanged (D4).
- **Stress inside the strategy or the simulator.** Rejected. A strategy that
  knows the stress is not being stressed, and the simulator models execution,
  not the market's path.
- **Generators in `scenario`, importing `backtesting`.** Rejected by D5.
- **Ship historical crises' numbers.** Rejected by AC-33. A historical scenario
  is the researcher's own data, applied by the same stresses.

---

# Compatibility

- **Additive:** new modules and names, recorded in the API manifest.
- **Nothing moves:** no schema, identity or digest. The ledger's refusals,
  `scenario`'s static shocks and `research.regimes` are unchanged.

---

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

---

# Consequences

- A strategy is measured against paths it never saw, each scenario counted and
  reproducible, under the same execution model as its base.
- A backtest's returns are read regime by regime, whether the regimes were
  declared or estimated, with the decoding said.
