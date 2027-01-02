# ADR-0069: Episodes Over Datasets -- an Agent Trained on Declared Runs, Every Evaluated Policy a Trial, Deep Learning Through the Model Protocol

## Status

**Accepted** (2026-12-12), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10). It is the
record plan section I.6 and workstream WS-16 need before M12 (engine N24, gaps
GAP-21 and GAP-46, scenario S-08). It adds a driver to ADR-0030's Tier-3 table,
and builds on ADR-0064 (the model protocol) and ADR-0072 (the trial ledger). It
reverses no accepted decision.

**Amended in v4.5.0 (ADR-0131)**: an episode may be held to begin at the instants its specification states.

**Amended in v4.4.0 (ADR-0095)**: an episode may be told what its run is told between
records. `EpisodeSpec.schedule` is a declared choice like the others, and part of the
environment's name when it is given.

---

# Context

**The environment AlphaLab has invents what it trades under.**
`reinforcement_learning.environment` drives the real execution pipeline, but:

- it trades one asset, with three actions;
- each step's price is whatever the caller passes;
- `_default_pipeline_config` builds its limits itself: ten times the starting
  cash of headroom, leverage of ten, a drawdown limit of 100 percent and no
  daily loss (GAP-46).

An agent trained there learns a world no run declared. Nothing connects it to a
dataset, a feature or the ledger, and no test runs it end to end (GAP-21).

**ADR-0030 kept reinforcement learning off the run.** It "has no records and no
run cursor", so forcing it onto Tier 2 would have been symmetry for its own
sake. An episode over a dataset has both: its records are the dataset's, in
order, and its cursor is the run's.

**What the programme has built since makes the rest decidable.**

- **Slices (EXE-004).** A strategy subscribed to slices decides when an instant
  is complete. What it asks for rests until each asset's next record. The
  driver closes a slice when the next record's timestamp shows the instant has
  ended, so nothing looks ahead.
- **The trial ledger (ADR-0072).** Every evaluated configuration is counted.
  Example 81 shows a trial's runner training a model on what the trial may know
  and trading it by its artifact (S-07).
- **The model protocol (ADR-0064).** A fitted model is named by its artifact,
  "not the training run".
- **Incremental features (M11).** They are bit-equal to `compute_feature`.

---

# Decision drivers

- **D1. No defaults** (AC-12). An episode's limits, costs, fill timing,
  features, actions and windows are each declared by the researcher.
- **D2. One accounting.** A reward is the run's own net asset value moving: no
  environment-only cash or P&L.
- **D3. An evaluation is a backtest.** A trained policy is evaluated the way any
  strategy is, so the ledger counts it and the selection statistics read it.
- **D4. Nothing frozen moves** (AC-35, AC-06). No new strategy hook, no field on
  a state, no identity or schema changes.
- **D5. Reproducible by seed, identified by artifact.** An episode is its
  environment and its seed; a trained policy is its bytes.
- **D6. The core imports no learning framework** (AC-38).

---

# Decision

## 1. The protocol: `alphalab.reinforcement_learning.protocol`

An `Environment` has gym's shape without the dependency:

```text
reset(seed: int) -> Observation
step(action)     -> Transition        observation, reward, done, info
```

- **An `Observation`** is an instant, the values the environment declares, and
  their names in order.
- **A `Transition`** is the next observation, the step's reward (a `Decimal` in
  the account's base currency), whether the episode is done, and what the step
  did (fills, refusals).
- **A `Policy`** is what a trained agent leaves: `policy_kind`,
  `hyperparameters()`, `act(observation) -> action`, `capture() -> bytes` and
  `restore(artifact) -> Policy`. Its `act` is deterministic: exploration is the
  learner's, drawn from the learner's own seed.

**Actions are declared spaces, never interpreted.** Both spaces below become
`TARGET_WEIGHT` intents for the declared assets.

- **`DiscreteActions`:** a tuple of choices, each a target-weight vector over
  the assets. The action is a choice's index.
- **`ContinuousActions`:** a bound on each weight and on their gross sum. The action
  is one weight per asset. An action outside the bounds is refused, never
  clipped.

## 2. The driver: `alphalab.backtesting.episodes`

`EpisodeEnvironment` is a Tier-3 driver over a dataset. It decides which record
comes next and threads a `RunState` through `RunEngine` (ADR-0030 decision 1).
Its `EpisodeSpec` requires every choice:

| Field | What it is |
| --- | --- |
| `dataset` | The records episodes are drawn from |
| `config` | The caller's `RunConfig`: limits, costs, simulator, fill policy and timing |
| `strategy_id`, `assets` | The agent's strategy, and the assets it trades, in order |
| `observation` | The declared features of each asset, and whether the agent sees its weights |
| `actions` | A `DiscreteActions` or `ContinuousActions` |
| `period` | The instants an episode may start and end in |
| `length`, `warm_up` | Decision instants per episode, and instants run before the first |

**`reset(seed)`:**

1. draws the episode's first instant among the period's eligible instants,
   with `random.Random(seed)`;
2. initialises a run from the caller's configuration, with the agent's strategy
   registered and subscribed to bars and slices;
3. runs the warm-up and the first instant;
4. returns the observation at that instant's slice.

**`step(action)`:**

1. closes the slice with the action, and the agent's strategy asks for its
   target weights;
2. advances the next instant's records, where the run's own fill policy fills
   them;
3. returns the reward and the observation at the next slice.

The reward is the account's net asset value now, less at the last decision. An
episode's rewards therefore sum to the run's P&L over it, costs included. It is
done at its last decision instant.

**Observations are computed, not supplied.** Each declared `FeatureDefinition`
is evaluated per asset by `IncrementalFeature`, from the records' prices as the
driver advances them. When declared, the account's weights in the assets follow,
from the run's portfolio. A slice sees nothing a strategy could not.

**The driver draws no identifiers** (AC-05). The run's identifiers come from the
configuration's seed, as every run's do.

**An episode is named.** `environment_id` is a digest of:

- the dataset's identity;
- the execution assumptions (`execution_assumptions(pipeline, fill_policy)`);
- the observation, the actions, the period, the length and the warm-up.

An episode is that identity and its seed. The configuration's
`start_timestamp` must precede the period: the caller's configuration is used
as given, never adjusted.

## 3. Evaluation: `PolicyStrategy`, and every evaluated policy a trial

**`PolicyStrategy` makes evaluating a policy an ordinary backtest.** It:

- restores a policy by its artifact id from an artifact store;
- subscribes to bars and slices;
- builds the observation with the driver's own builder;
- translates the policy's action with the same action space.

An evaluation is a captured backtest of it, so a trial's runner trains on its
fit window and trades the policy over its scored window (example 81's pattern).
The ledger counts every evaluated policy, and the lockbox is read once
(ADR-0072). For a policy and a window, a backtest of `PolicyStrategy` and an
episode stepped with the same policy take the same decisions at the same
slices, so the episode's rewards sum to the backtest's P&L.

**Training is recorded and left to the researcher.**

- `file_policy(policy, store)` files a policy's bytes and returns its artifact
  id.
- A `PolicyRecord` keeps beside it the policy's kind, hyperparameters, seed and
  the `environment_id` it was trained on.
- The learner is the researcher's code. The package's Q-learning and REINFORCE
  stay as reference implementations.

## 4. Undeclared limits are refused; the teaching environment is kept

The new APIs take a declared `RunConfig` and nothing that stands in for one.
`EpisodeSpec` refuses a configuration that is not a `RunConfig` whose pipeline
declares its `RiskLimits` (GAP-46). `create_environment`,
`step_environment` and `_default_pipeline_config` stay, unchanged, as the
teaching environment until 5.0. `_default_pipeline_config` is deprecated in its
docstring and the CHANGELOG and pinned by a test, never a runtime warning
(v2.17's rule).

## 5. Deep learning through the model protocol

`alphalab-models` gains a `torch` extra and `alphalab_models.torch`: a
feed-forward network as an ADR-0064 `Model`.

- **Declared:** its layers, activation, optimiser, epochs, batch size and
  learning rate.
- **Fitted deterministically:** on the CPU, with the seed and torch's
  deterministic algorithms.
- **Captured canonically:** its state dict, wrapped with the framework's
  version, which a restore checks.

A deep-learning model trades by its artifact as any model does. A deep-learning
trial is a ledger trial: ADR-0072's "deep-learning trial at M12".
`deep_learning` stays the gradient-checked reference implementation.

## 6. Performance

An episode step costs at most 10 percent over a plain backtest step of the same
run (WS-16 item 15). A benchmark measures both on one machine, paired.

---

# Settled at implementation (2026-12-13): the protocol, the observation and the driver

1. **The continuous space is `ContinuousActions`.** `portfolio_optimizer`
   already exports `TargetWeights`, a construction's result. One name for two
   things would mislead, so the spaces are `DiscreteActions` and
   `ContinuousActions`, and both give target weights. An action's type is
   `AgentAction`: the package's `Action` remains the teaching environment's
   three actions, unchanged.
2. **Where each piece lives.** The protocol, the observation
   (`reinforcement_learning.observing`) and `PolicyStrategy`
   (`reinforcement_learning.strategy`) live in `reinforcement_learning`. The
   driver, `backtesting.episodes`, imports them: one new edge, `backtesting` to
   `reinforcement_learning`, and no cycle. `alphalab.backtesting` exports the
   driver's three names and imports them on first use. Every trial worker
   imports `alphalab.backtesting` at its start, and the driver reads the
   reinforcement-learning package, 49 more modules a backtest never needs; a
   test holds the worker's import set to what it was.
3. **What a step reports.** `info` holds the step's fills and the orders the
   risk gate refused. Both are counted from the run's own logs, across the
   slice's close and the records after it. An order asked for at a slice is
   judged when the slice closes.
4. **An insolvent step ends the episode.** A step that leaves net asset value
   not positive is done, with `info["insolvent"]` true. Its observation is the
   last one the account could be observed at, since a weight is a share of a
   positive net asset value.
5. **Weights are observed in a book held in one currency.** A position held in
   another currency is refused at observation. Converting it needs exchange
   rates a strategy is not shown, and the policy's strategy must see what the
   episode saw.
6. **A fill the account cannot pay raises, as in a backtest.** Target weights
   summing to the whole capital can exceed the cash when filled at a later
   price. The run then raises `InsufficientFundsError`, as `docs/REBALANCING.md`
   says of any target sized at one price and filled at a later one, and so does
   the episode. A configuration declares the headroom it wants, as a cash buffer
   or smaller weights.
7. **Proven equal.** Over the same window and configuration, an episode stepped
   with a policy and a backtest of `PolicyStrategy` trading it leave the same
   fills and the same net asset value, for both spaces
   (`tests/integration/test_episodes_over_datasets.py`).
8. **S-08 on the ledger's walk-forward design** (example 89). Each fold of the
   ledger's walk-forward design reports its selection on a test window. So S-08
   is one fold over 2015-2021: train on 2015-2020, select on 2021 to November,
   report on December 2021. The lockbox, every record of 2022 and 2023, is
   read once. A trial's runner trains on its fit window with its trial seed and
   trades the filed policy from its scored window. The lockbox read, which has
   no window, trains on the same window and trades from the lockbox's first
   instant.
9. **The step's cost.** An episode step was measured 2.86 percent cheaper than
   a plain backtest step of the same run (`benchmarks/benchmark_episodes.py`,
   the median of nine paired rounds), against the plan's 10 percent over. The
   agent's strategy receives slices only, while a backtest's strategy is
   dispatched every bar.
10. **The PyTorch adapter, as built** (`alphalab-models`, ADR-0057 settled
    point 16). `FeedForwardNetwork` declares its task, hidden widths,
    activation, optimiser, learning rate, epochs, batch size and weight decay.
    - **A fit:** 64-bit floats on one CPU thread, under torch's deterministic
      algorithms. Its initial weights and every epoch's batch order come from
      a generator seeded by the fit's seed. Torch's thread count, its
      deterministic setting and its global generator are restored after.
    - **The artifact:** the adapters' canonical header, then every parameter
      tensor's name, shape and values as canonical JSON, each value written
      exactly. A restore builds the declared network and loads them; nothing
      is unpickled.
    - **The deep-learning trial:** the distribution's S-07 suite runs example
      81 with the network in place of the core's ensemble. Its 33 trials are
      counted in the ledger, the lockbox is read once, the traded network
      restores byte for byte, and another artifact is `INPUTS_DIFFER`.

---

# Alternatives considered

- **Keep the caller-fed environment and widen it.** Rejected. Prices and limits
  would still be the caller's, not a dataset's and a declaration's (GAP-21,
  GAP-46).
- **An environment-only accounting.** Rejected by D2. Two accountings drift, as
  v2.0's double-counted P&L showed when this environment was first built.
- **Deciding at each record.** Rejected. A cross-sectional action needs the
  instant complete, and a record arrives part-way through one.
- **Inverting control:** the agent called back from inside a strategy hook, or
  run on another thread. Rejected. A step would be the engine's, not the
  agent's, and the order of work would depend on scheduling.
- **Clipping an out-of-bounds action.** Rejected. A silent adjustment is the
  kind AlphaLab refuses.
- **Gymnasium as a dependency.** Rejected by D6. The protocol is a shape, not a
  library.
- **Every training run a trial.** Rejected. The ledger counts evaluations, the
  population selection statistics need; training within a trial's runner is
  that trial's work, as in S-07.

---

# Compatibility

- **Additive:** new modules and new names, recorded in the API manifest.
- **Nothing moves:** no schema, identity, digest or strategy protocol.
- **The teaching environment** keeps its behaviour and its tests. Its one
  deprecated function is kept until 5.0.
- **The `torch` extra** is optional, and no `alphalab` module imports it.

---

# Scope

- **One process.** Distributed training infrastructure is the host's (WS-16
  item 6): an environment is a value a host may run many of.
- **Observations are declared features and weights.** A richer observation is a
  strategy written by hand, evaluated the same way through the ledger.
- **A policy's `act` is deterministic.** A stochastic policy is evaluated by its
  deterministic counterpart, or by a seed it carries in its own bytes.

---

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

---

# Consequences

- An agent trains on episodes a run could have been, under the limits and costs
  it will be evaluated under.
- A policy's evaluation is a trial: counted, selected by the same statistics,
  and held out by the same lockbox as any search.
- Deep learning reaches the path through the model protocol, and its
  artifact, not its training run, is its identity.
