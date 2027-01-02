# Reinforcement and Deep Learning: an Agent Trained on Declared Runs

`alphalab.backtesting.episodes` and `alphalab.reinforcement_learning` (v4.3,
ADR-0069) give an agent episodes over a dataset:
- an environment that steps the run a researcher declared, under its limits,
  costs and simulator;
- declared action spaces and observations;
- a strategy that trades a trained policy, so an evaluated policy is a
  backtest like any other.

Evaluations run through `alphalab.lifecycle`'s trial ledger, so every policy
evaluated is counted. Deep-learning models come through the model protocol
(`docs/ML.md`), PyTorch through the optional distribution `alphalab-models`
(ADR-0057). The core never imports a framework.

No learner ships. The learning algorithm is the researcher's: example 89
trains with the cross-entropy method because the example needs one, not
because AlphaLab prefers it. What AlphaLab provides is the environment, the
record and the count.

---

## Three rules that hold everywhere

**An episode is a run.** The environment steps the same engine a backtest
runs, under the `RunConfig` the researcher declared: its pipeline's risk
limits, costs and simulator, its fill policy and its seed. Nothing is invented
for it. A configuration that is not a `RunConfig`, declares no `RiskLimits`, or
runs in a mode other than `BACKTEST` is refused (GAP-46). An episode stepped
with a policy, and a backtest of the `PolicyStrategy` trading it over the same
window and configuration, leave the same fills and the same net asset value.

**A policy is its bytes.** As with a model, a policy's identity is what it
captures itself as, not its training run. The bytes are filed in an artifact
store, named by their digest. The seed it was trained with and the environment
it was trained in are kept beside it, never in its name.

**Every evaluated policy is a trial.** A trial's runner trains a policy and
returns the backtest that trades it, so the ledger counts each configuration
the search tried. The selection is judged against all of them, and held-back
data is read once.

---

## The protocol

| Name | What it is |
| --- | --- |
| `Observation` | An instant, the names of the values observed and the values, each finite |
| `Transition` | The next observation, the step's reward as a `Decimal`, whether the episode is done, and what else the step reports |
| `Environment` | `reset(seed)` begins the episode the seed draws and returns its first observation; `step(action)` takes the action and returns a `Transition` |
| `Policy` | `policy_kind`, `hyperparameters()`, `act(observation)`, `capture()` and `restore(artifact)`: a policy acts, captures and restores as a model does |

All four are in `alphalab.reinforcement_learning`, which imports no framework.
A policy written over a framework implements `Policy` itself, and keeps its
framework in its own package.

## Actions: declared, refused, never clipped

An agent's action is declared in one of two spaces, one weight per traded
asset:

| Space | The action | Refused when |
| --- | --- | --- |
| `DiscreteActions(choices)` | The index of a declared choice, each choice a target weight per asset | The index names no choice |
| `ContinuousActions(width, lower, upper, gross)` | A tuple of weights | A weight is outside `[lower, upper]`, or the absolute weights sum past `gross` |

An action out of bounds is refused, never clipped or scaled: an agent that
learned to rely on clipping would have learned the environment's mercy, not
the market. `weight_intents` turns a weight vector into target-weight intents,
each weight's decimal taken from its shortest `repr`, so the same action is the
same order on every host.

## Observations

`ObservationSpec(features, weights, timezone)` declares what an agent sees:
- **The features.** Each traded asset's features are computed incrementally
  from the records the run has read, by the factor library's incremental
  features. A value is what was knowable at its instant.
- **The weights.** Optionally, the book's own weights, read by
  `account_weights`. They are read from a book held in one currency, at a
  positive net asset value. A book holding other currencies, or one at or
  below zero, is refused, not converted at a rate nobody declared.

`ObservationSpec.names(assets)` gives the order of the values: every asset's
features as `asset:feature`, asset by asset, then every asset's
`asset:weight`. `ObservationBuilder` is the
incremental state behind it, and captures and restores with the strategy that
holds it.

## The environment

`EpisodeSpec` declares every choice an episode turns on:

| Field | What it declares |
| --- | --- |
| `dataset`, `config` | The records episodes are drawn from, and the run they are stepped under, used as given |
| `strategy_id`, `assets` | The agent's strategy in the run, and the assets it trades in the order its actions and observations name them |
| `observation`, `actions` | What it observes, and the space its actions are declared in |
| `period`, `length`, `warm_up` | The instants an episode may run in, the decisions it makes, and the instants run first with the agent asking nothing, to fill its features' windows |
| `starts` | The instants a first decision may be made at, such as each day's open for an order that has until the close (v4.5, [ADR-0131](ADR/0131-an-episode-begins-where-it-is-told-it-may.md)). `None`, the default, is every instant that leaves room |
| `schedule` | What the run is told between its records: dividends, financing, borrow fees, rates (v4.4, ADR-0095). Empty by default. An agent trained without a book's payments has learnt another book's rewards |

`EpisodeEnvironment(spec)` steps it:
- **`reset(seed)`** draws an episode's first instant from the seed, with
  `random.Random`, the same on every host. It runs the warm-up and returns the
  observation at the first decision. A warm-up too short to fill a feature's
  window is refused. `episodes` is how many distinct episodes the period holds.
- **`step(action)`** turns the action into intents. They rest until each
  asset's next record, as a strategy's slice intents do (EXE-004). The step
  returns the next observation and its reward: the change in the run's net
  asset value, as a `Decimal`.
- **What a step reports.** `info` holds the step's fills, the orders refused,
  and whether the book is insolvent.
- **When an episode ends.** It is done at its last decision, or when its net
  asset value reaches zero or below. An insolvent step ends it with its last
  observation.
- **Unpaid fills.** An order whose fill the account cannot pay for ends unfilled, as it
  does in a backtest (v4.5, ADR-0118).
- **`environment_id`** digests the run's own configuration identity with the
  episode spec, so a policy's record names exactly what it learned in.
- **Identifiers** are the configuration's seed's, from its first for every episode,
  whatever stream the caller has open (v4.4, ADR-0094).

## Evaluating a policy: `PolicyStrategy`

```python
from alphalab.reinforcement_learning import PolicyStrategy, record_policy, restore_policy

record = record_policy(policy, seed=trial.seed, environment_id=env.environment_id, store=store)
trader = PolicyStrategy(
    "AGENT",
    restore_policy(LinearPolicy, store, record.artifact_id),
    assets,
    observation,
    actions,
    trade_from=first_decision,
)
```

`PolicyStrategy` trades a restored policy in an ordinary run. It observes
through the same builder the environment used, and acts at each slice from
`trade_from` on. Before that it observes only, as an episode's warm-up does. Its
state captures the builder, so a run checkpointed mid-way resumes as it would
have continued. `file_policy` files a policy's bytes and returns its artifact
id. `record_policy` also keeps the policy's kind, hyperparameters, seed and
environment as a `PolicyRecord`. `restore_policy` reads through the store's
verification, so bytes whose digest is not the id are refused before any
policy reads them.

## End to end: S-08

`examples/89_train_select_and_evaluate_a_reinforcement_learning_agent.py`:
1. **The data.** Three equities' daily bars, 2015 to 2023, from integer
   basis-point returns, the same bits on every host.
2. **The run, declared.** Limits, costs and fill timing are the researcher's.
3. **The environment.** Episodes of 40 decisions drawn from 2015 to 2020, each
   after 25 instants of warm-up. The agent observes each equity's 20-day
   momentum and its own weights, and chooses among five target-weight vectors.
4. **The learner.** The cross-entropy method over a linear policy's scores, its
   normal draws sums of uniforms, so a seed gives the same policy on every host.
5. **The ledger.** A walk-forward experiment with one fold. Every configuration
   of the learner is a trial: trained on 2015 to 2020 episodes by its trial
   seed, filed, and traded by `PolicyStrategy` on 2021 to November. The
   selection is reported on December 2021, the fold's test window. The lockbox,
   every record of 2022 and 2023, is read once.
6. **What is recorded.** The policy a trial traded restores byte for byte, and
   a rerun reproduces every record.

`tests/integration/test_reinforcement_research_end_to_end.py` holds the
example to all of it.

**A runner trains only on what it may see.** The ledger holds the lockbox's
records back from every trial's backtest, but it cannot see what a runner
reads. The example's runner draws its training episodes from its trial's fit
window alone, 2015 to 2020, and the lockbox read trains on the same window.

## Deep learning through the model protocol

`alphalab_models.torch.FeedForwardNetwork` is a feed-forward network as a
research model (`distributions/alphalab-models/README.md`):

| Declared | What it is |
| --- | --- |
| `task` | `"regression"` or `"classification"` |
| `hidden`, `activation` | The hidden layers' widths in order, and `"relu"` or `"tanh"` after each |
| `optimiser`, `learning_rate`, `weight_decay` | `"adam"` or `"sgd"`, its step size and its L2 penalty |
| `epochs`, `batch_size` | Passes over the training set, and the rows a step reads |

- **Every choice is declared**, by keyword, with no default.
- **A fit is reproducible.** It runs in 64-bit floats on one CPU thread with
  torch's deterministic algorithms, then restores the thread count and the flag
  as it found them. The layers are built without touching torch's global
  random state, then initialised from a generator seeded by the trial's seed.
- **The capture is values, not code.** The payload is every parameter tensor's
  values as canonical JSON, under a header of versions and a digest. A restore
  builds the declared network and loads the values. It unpickles nothing, and
  never calls `torch.load`.
- **Install torch from its own index's CPU wheels** before the extra:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
```

```bash
pip install "alphalab-models[torch] @ git+https://github.com/VarunSingh022/AlphaLab@v4.4.0#subdirectory=distributions/alphalab-models"
```

`alphalab-models` is published on no index: it is built from the tag, after
the core is installed from the release (`docs/INTEGRATION.md`).

S-07, example 81's search-train-and-trade path, runs in `alphalab-models`'
suite with the network as its deep-learning trial, beside scikit-learn's,
XGBoost's and LightGBM's boosting classifiers.

**The core's reference implementation.** `alphalab.deep_learning` holds the
primitives in pure Python, with no dependency: dense layers in a `Sequential`
network, one-dimensional convolution, an LSTM cell and regressor trained
through time, and scaled dot-product and self-attention. Every learnable
component's backward pass is checked against `numerical_gradient` in its own
tests. It is the reference a framework's arithmetic can be checked against,
and it teaches. Since v4.5 (ADR-0115) two models of the protocol are made of it,
`DenseNetwork` and `RecurrentNetwork` (`docs/ML.md`): a small network can be
searched, filed and traded with no framework installed. Research-scale networks
come through the adapter above.

## What an episode step costs

`benchmarks/benchmark_episodes.py` steps an episode over a backtest's window
and runs the same window as a backtest. The plan holds an episode step to at
most 10 percent more than a backtest step. On the reference machine the
episode measured 2.86 percent cheaper, its observation built incrementally
from the records the run reads anyway.

## Deprecated in 4.3: the teaching environment's invented limits

`reinforcement_learning`'s `TradingEnvConfig` environment remains as a
teaching example. Its `_default_pipeline_config` invents wide risk limits
rather than taking the researcher's (GAP-46). Its docstring names the
replacement, `EpisodeSpec` with the caller's own `RunConfig`, and 5.0 removes
it. It does not warn: AlphaLab raises no warnings.

## Not here

- **A learner.** The algorithm is the researcher's.
- **GPU determinism.** Fits run on the CPU, where torch's deterministic
  algorithms hold; a GPU's arithmetic is the host's.
- **An agent that moves the market** beyond what the declared simulator and
  fill policy model. A market-impact model is a fill policy, declared like any
  other (`docs/EXECUTION_REALISM.md`).
