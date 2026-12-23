# Robustness: Stress Families Over Backtests, and Evaluation by Regime

A backtest answers one question: what a strategy did on the path that
happened. Robustness asks what it does on paths that did not happen. AlphaLab
measures it at four levels, every magnitude declared by the researcher:

| Level | What is stressed | Where |
| --- | --- | --- |
| A book at an instant | A portfolio's exposures, by declared static shocks | `alphalab.scenario` (v3.3) |
| A finished return series | The series, shocked and rescaled after the fact | `alphalab.research.stress` |
| Research inputs | Panels and frames, perturbed | `alphalab.research.perturbation` |
| The path a strategy runs over | The market's records and the run's schedule, the backtest run again over them | Stress families (v4.3, ADR-0078) |

This guide is about the last level, and about reading any backtest's returns
regime by regime, whether the regimes were declared or estimated. Its code
runs, in order, as one script (`tests/regression/test_robustness_guide_runs.py`).

---

## Three rules that hold everywhere

**Declared, never invented.** Every magnitude, window and seed is the
researcher's. No historical crisis ships with numbers (AC-33). A historical
scenario is the researcher's own data, applied by the same stresses.

**Deterministic given a seed.** The same declaration over the same data gives
the same bytes on every host. A stressed price stays on its record's own
decimal grid, rounded half to even.

**Every scenario is counted.** A stress family runs each scenario as an
experiment of its own in the trial ledger, its parent the base experiment, and
the family's record reproduces byte for byte. Choosing a strategy by its
stressed results is a selection like any other, and the ledger counts it.

---

## Path stresses

A stress is data with a canonical key, declared in `alphalab.scenario`, which
imports `alphalab.common` alone:

| Stress | Declares | What it does |
| --- | --- | --- |
| `PriceGap(asset_id, at, move)` | An asset, an instant, a fraction above `-1` | Moves every price of the asset from the instant on |
| `LiquidityDrought(asset_id, start, end, spread, depth)` | An asset, a window, a spread multiple of at least 1 and a depth fraction in `(0, 1]` | Within the window, widens a quote's spread around its mid and shrinks its sizes, a bar's volume and a tick's quantity |
| `CorrelationBreak(assets, start, end, seed)` | Two or more assets, a window, a seed | Within the window, reorders each asset's own returns by its own seeded permutation |
| `RateShock(base, quote, start, end, move)` | A currency pair, a window, a fraction | Moves the schedule's exchange rates of the pair within the window, spot and forward alike |
| `DistributionCut(asset_id, start, end, scale)` | An asset, a window, a scale of at least 0 | Scales the schedule's distributions of the asset within the window |

A `StressScenario(name, stresses)` applies its stresses in order. Its
`scenario_id` digests their keys.

```python
from decimal import Decimal

from alphalab.backtesting import MarketDataset, stressed
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.market.bar import Bar, TimeFrame
from alphalab.scenario import CorrelationBreak, PriceGap, StressScenario

DAY = 86400.0
closes = {
    "AAA": ["100.00", "101.00", "103.00", "102.00", "104.00", "107.00", "106.00", "108.00"],
    "BBB": ["50.00", "51.00", "50.00", "52.00", "53.00", "52.00", "54.00", "55.00"],
}
bars = [
    Bar(asset, day * DAY, *[Decimal(close)] * 4, Decimal("1000"), None, None, TimeFrame.D1)
    for asset, path in closes.items()
    for day, close in enumerate(path)
]
dataset = MarketDataset.of("two-equities", sorted(bars, key=lambda b: (b.timestamp, b.asset_id)))

crash = StressScenario(
    "aaa-gap-then-break",
    (
        PriceGap("AAA", 3 * DAY, Decimal("-0.20")),
        CorrelationBreak(("AAA", "BBB"), 4 * DAY, 7 * DAY, 11),
    ),
)
```

## Applying a scenario

`alphalab.backtesting.stressed(dataset, schedule, scenario)` returns a new
dataset and a new schedule, and leaves the base as it was:
- **Prices stay valid.** A bar's open, high, low and close move together, each
  quantized to its own grid, and every price must stay positive.
- **After a window, the path continues from where it was.** A correlation
  break carries its rebuilt path at full precision and scales every later
  price by the window's end over the base's, so no gap appears where the
  window closes. An asset's first record anchors its path.
- **The stressed dataset is named** `<base id>+<the scenario_id's first 12
  hex digits>`. A scenario of schedule stresses alone keeps the base dataset,
  the same object.
- **The schedule's entries keep their instants, places and identities**, so a
  stressed schedule orders as the base does and has a binding of its own.
- **Refusals.** A stress naming an asset the dataset has no record of is
  refused, as is a break over a price at or below zero. A stress reads bars,
  quotes and ticks, and refuses any other record.

```python
shocked, schedule = stressed(dataset, EMPTY_SCHEDULE, crash)
assert shocked.dataset_id == f"two-equities+{crash.scenario_id[:12]}"
assert schedule is EMPTY_SCHEDULE  # no schedule stress: the schedule as it was


def path(data: MarketDataset, asset: str) -> list[Decimal]:
    return [record.payload.close for record in data.records if record.payload.asset_id == asset]


aaa = path(shocked, "AAA")
assert aaa[:4] == [Decimal("100.00"), Decimal("101.00"), Decimal("103.00"), Decimal("81.60")]
assert aaa[-1] == Decimal("86.40")  # the break reorders the path, and ends where it did
assert path(shocked, "BBB")[-1] == Decimal("55.00")
assert path(dataset, "AAA")[3] == Decimal("102.00")  # the base is untouched
```

## Stress families as experiments

A `StressFamily(name, scenarios)` names its scenarios, each once.
`alphalab.lifecycle.run_stress_family(spec, family, registry, runner, ledger,
executor, *, dataset, schedule)` runs the base experiment once for every
scenario:
- **One experiment per scenario.** `scenario_experiment` makes it from the
  base spec with the stressed dataset's identity, the stressed schedule's
  binding, the name `<base name>/<scenario name>` and the base experiment as
  its parent. Its trials run the base runner with the stressed data in place of
  the base's.
- **The ledger's refusals are unchanged.** A scenario's experiment refuses the
  base data as it refuses any other experiment's, by identity.
- **The base is the experiment's own.** A dataset whose identity, or a
  schedule whose binding, is not the base experiment's is refused before any
  scenario runs.
- **A family runs in this process**, under a `SequentialExecutor`. A scenario's
  runner is made in this process, where a spawned worker could not import it.
  To use workers, take a scenario's experiment from `scenario_experiment` and
  run it under a runner of your own that applies the stress where a worker can
  import it.

The `StressFamilyRecord` names the base experiment and every scenario's
`ScenarioRecord`: its scenario id, its dataset id, its experiment and that
experiment's record, and how many trials completed of those recorded. Its
`family_record_id` digests them all. A family run again on a new ledger
returns an equal record.

## Reading a series by regime

`alphalab.research.regime_conditioned_evaluation(instants, returns, labels, *,
periods_per_year, risk_free_rate)` reads a return series regime by regime:
- **Each return is read in the regime of its period's start**, the state the
  period began in. A period whose start has no label is counted apart, in
  `unlabelled`, and never assigned to a regime.
- **Each regime's `RegimeEvaluation`** holds its periods and their share; its
  compounded return; its annualised mean, volatility and Sharpe ratio, by the
  declared year and risk-free rate; its maximum drawdown over its own
  compounded returns; and its hit rate.
- **A regime of one period has no dispersion to report**: its volatility and
  Sharpe ratio are `None`, never zero.
- **`report_id`** digests the series, the labels and the choices.

```python
from alphalab.research import regime_conditioned_evaluation

instants = [0.0, 1.0, 2.0, 3.0, 4.0]
returns = [0.01, -0.02, 0.03, 0.005]
labels = {0.0: "calm", 1.0: "storm", 2.0: "calm", 3.0: "calm"}
report = regime_conditioned_evaluation(
    instants, returns, labels, periods_per_year=252, risk_free_rate=0.0
)
calm, storm = report.regimes
assert (calm.label, calm.periods, storm.label, storm.periods) == ("calm", 3, "storm", 1)
assert storm.volatility is None and storm.sharpe is None
```

## Regimes, declared or estimated

Labels come from either kind of regime:
- **Declared rules.** `research.regimes`' `RegimeSeries.labels_by_instant()`.
- **An estimated fit.** `labels_from_fit(fit, instants, names, decoding)` over
  one of `econometrics.regimes`' fits (ADR-0075). The names follow the fit's
  states, which ADR-0075 numbers by ascending mean, or by ascending variance
  for a regression. Print the fit's estimate beside the names, as example 90
  does, so a reader can see which state is which.

The decoding is named, never assumed:

| Decoding | Each instant's state | Use it for |
| --- | --- | --- |
| `Decoding.FILTERED` | The most probable state given what was known by then | Anything a decision could have used at the time |
| `Decoding.VITERBI` | The most likely path given the whole sample | Describing the past with hindsight; never for what was traded on |

A regime decoded with hindsight makes every strategy look prescient about it.

```python
import random

from alphalab.econometrics.regimes import QuantileStart, fit_gaussian_hmm
from alphalab.research import Decoding, labels_from_fit

draws = random.Random(75)
values = [(-2.0 if (i // 60) % 2 else 2.0) + (draws.random() - 0.5) * 0.6 for i in range(240)]
fit = fit_gaussian_hmm(
    values, states=2, start=QuantileStart(0.9), tolerance=1e-9, max_iterations=500, step=1e-5
)
moments = [float(i) for i in range(len(values))]
seen = labels_from_fit(fit, moments, ("low", "high"), Decoding.FILTERED)
assert fit.estimate.parameters["state_1_mean"] < fit.estimate.parameters["state_2_mean"]
assert [seen[t] for t in moments[:3]] == ["high", "high", "high"]
```

## End to end: S-10's stress stage

`examples/90_stress_a_strategy_and_read_it_by_regime.py`:
1. **The data.** Three equities' daily bars, 2019 to 2023, each quarter calm or
   turbulent; one equity pays a declared quarterly dividend.
2. **The run.** A momentum rotation, its fills capped at a tenth of each bar's
   volume.
3. **The family.** Twelve scenarios through the ledger: the base path, three
   gaps, two liquidity droughts, three correlation breaks each from its own
   seed, the dividend cut to nothing, and two combinations.
4. **Reproduced.** Run again on a new ledger, the family's record is equal byte
   for byte.
5. **By regime.** A two-state hidden Markov model of the equal-weighted index's
   daily return, decoded as filtered, recovers the market's calm and turbulent
   quarters. The base book and a stressed one are read by those regimes.

`tests/integration/test_stress_families_end_to_end.py` holds the example to
it: every scenario's trial completed, the record reproduced, each scenario's
experiment refusing the base data, eleven stresses moving the outcome, and the
regimes recovered.

## Not here

- **Historical crises' numbers** (AC-33): the data is the researcher's.
- **A stress of an order book's depth.** A stress reads bars, quotes and
  ticks.
- **A stress the strategy can see.** A strategy that knows the stress is not
  being stressed; the scenario changes the market, not the strategy.
