# Factor Research: From a Point-in-Time Panel to a Traded Book

`alphalab.factor_library` studies a factor the way a strategy will later use
it. A feature is defined once. It is computed point in time over a dataset
into a panel, and measured against forward returns by its information
coefficient, its quantile portfolios and Fama-MacBeth's pricing. Its
cross-section at a decision instant becomes the loadings a construction reads,
and a strategy evaluates the same definition one observation at a time. This
guide follows one study through those steps and ends with recipes for common
factors.

Every number below is a measurement with its sample and its choices attached.
None of them says a factor will make money. A study that tried many factors
and kept the best needs the family correction of
[`SELECTION_BIAS.md`](SELECTION_BIAS.md) before its winner's statistics mean
what they say.

The code blocks run in order as one script, and
`tests/regression/test_factor_research_guide_runs.py` runs them, so each
recipe is the library's current API.

---

## The pieces, in the order a study uses them

| Step | Functions | What the result records |
|---|---|---|
| Observations | `observations_from_dataset`, `fundamental_frame`, `observation_frame` | The dataset version and the zone |
| A feature | `FeatureDefinition`, `compute_panel` | The feature version, a digest of every choice |
| Transforms | `rank_panel`, `percentile_rank_panel`, `neutralize_mean`, `neutralize_group`, `neutralize_beta`, `bucket_panel` | Each step in the panel's `lineage` |
| The label | `forward_returns(frame, horizon, lag=..., delistings=...)` | The horizon, the entry lag, the delistings applied |
| Measures | `information_coefficient`, `factor_decay`, `characteristic_portfolios`, `fama_macbeth` | Instants measured and skipped, the standard error's lag, an identity |
| A book | `weights_from_buckets`, `factor_turnover`, `factor_exposure` | The turnover convention |
| Construction | `loadings_from_panels`, then `FactorBound` or expected returns | The panel's lineage as the factor's |
| In a run | `IncrementalFeature` | The same bits as `compute_feature` |

---

## A dataset, and a feature over it

The study reads a canonical dataset, here twenty symbols' daily closes for 420
days. Each symbol holds a drift for half a year at a time, so a symbol's
trailing return says something about its next month: a premium planted for the
study to find.

```python
import json
import random
from decimal import Decimal

from alphalab.api import ingest_rows
from alphalab.data import (
    REFUSE_EVERYTHING,
    DataAssetClass,
    IngestionRequest,
    PriceBasis,
    SourceKind,
    TimeFrequency,
    raw_source_from_bytes,
)
from alphalab.data.time import BarStamp

DAY, START, DAYS = 86400.0, 1735776000.0, 420  # 2025-01-02 00:00 UTC
SYMBOLS = [f"S{index:02d}" for index in range(20)]
rng = random.Random(25)
closes: dict[str, list[str]] = {}
for symbol in SYMBOLS:
    price, drift, path = 100.0, 0.0, []
    for day in range(DAYS):
        if day % 126 == 0:
            drift = 0.002 * (2.0 * rng.random() - 1.0)  # held for half a year
        price *= 1.0 + drift + 0.02 * (2.0 * rng.random() - 1.0)
        path.append(str(Decimal(repr(price)).quantize(Decimal("0.01"))))
    closes[symbol] = path
rows = [
    {
        "timestamp": str(START + day * DAY),
        "symbol": symbol,
        **dict.fromkeys(("open", "high", "low", "close"), closes[symbol][day]),
        "volume": "1000000",
    }
    for day in range(DAYS)
    for symbol in SYMBOLS
]
request = IngestionRequest(
    name="GUIDE-FACTOR-RESEARCH",
    source=raw_source_from_bytes(
        SourceKind.IN_MEMORY,
        "synthetic://factor-research-guide",
        json.dumps(rows, sort_keys=True).encode("utf-8"),
        START,
        "application/json",
    ),
    frequency=TimeFrequency.DAILY,
    bar_stamp=BarStamp.INTERVAL_END,
    asset_class=DataAssetClass.EQUITY,
    cleaning_policy=REFUSE_EVERYTHING,
    price_basis=PriceBasis.RAW,
)
data = ingest_rows(rows, request).dataset
```

A feature is a `FeatureDefinition`: a kind, the field it reads, a window and
any parameters, each required where it changes the value. Its
`feature_version` is a digest of all of them, so two studies that differ in
one choice never share a version. `compute_panel` computes it for every symbol
of an `ObservationFrame` into a `FeaturePanel` keyed by instant.

```python
from alphalab.factor_library import (
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    compute_panel,
    observations_from_dataset,
)

frame = observations_from_dataset(data, FeatureField.CLOSE)
MOMENTUM = FeatureDefinition("momentum_63", FeatureKind.RETURN, FeatureField.CLOSE, window=63)
momentum = compute_panel(MOMENTUM, frame)
assert momentum.timestamps[0] == START + 63 * DAY  # the first instant with 63 periods behind it
```

**Point in time.** A panel's value at an instant is computed from that
symbol's observations at or before it, and nothing else. A feature that reads
fundamentals or alternative data reads them as they were knowable at each
research instant (`fundamental_frame`, `observation_frame`): a statement
filed in May is not read in April, and a restatement is not read before it was
published. Example 52 builds such a frame from a point-in-time statement
database.

---

## The one quantity that looks ahead

A forward return is the label a factor is measured against: computed from data
the factor was not allowed to see, on purpose. It is a `ForwardReturnPanel`, a
type no feature function accepts, so it cannot be used as a feature by
mistake. Its horizon is a count of the symbol's own observations; its `lag`,
required, is how many observations after the factor's instant the position is
entered; a declared `DelistingReturn` realizes a delisted symbol's terminal
return instead of dropping it.

```python
from alphalab.factor_library import forward_returns

returns = forward_returns(frame, 21, lag=1, delistings=())
```

**A training window ends where its labels end.** A study meant to inform a
later period may use only the instants whose forward returns are realized
before it: an instant `t` is realized at `t + (lag + horizon)` observations.
`tests/integration/test_factor_research_feeds_the_rebalancer.py` keeps its
research to those instants before its rebalancer trades.

---

## Measuring a factor

Three measures, each answering a different question. Report them together.

**The information coefficient** asks whether the factor orders the assets as
their returns did: the mean across instants of the cross-sectional rank
correlation, with a Newey-West standard error at lag `horizon - 1`.
`factor_decay` repeats it at several horizons, to show how long the ordering
lasts.

**Characteristic-sorted portfolios** ask where in the cross-section the
return is earned. At each instant the assets are sorted into quantile
portfolios by the factor; each portfolio's return is its members' mean,
equally weighted or by a stated weight panel such as market capitalisation,
and the spread is the top portfolio's less the bottom's. Each series' mean
comes with Newey and West's standard error at the lag you state: use
`horizon - 1` when forward returns overlap, as here, where a 21-period return
is formed every period. Only the factor's order counts, so a monotone
transform of it forms the same portfolios.

**Fama-MacBeth** asks what each factor is paid when several are priced
together: a cross-sectional regression of the returns on the factors at each
instant, and each coefficient's mean over time, with its Newey-West error. A
regression's slope at an instant is itself a portfolio's return -- the one
with a unit exposure to the factor and the least squared weight -- so the two
methods are two kinds of characteristic portfolio.

```python
from alphalab.common.statistics import TieBreak
from alphalab.factor_library import (
    characteristic_portfolios,
    fama_macbeth,
    factor_decay,
    information_coefficient,
)

ic = information_coefficient(momentum, returns, minimum_assets=10)
decay = factor_decay(momentum, frame, [5, 21, 63], minimum_assets=10, lag=1, delistings=())
sorts = characteristic_portfolios(
    momentum,
    returns,
    buckets=5,
    tie_break=TieBreak.LOW,
    weights=None,
    minimum_assets=len(SYMBOLS),
    newey_west_lag=20,
)

VOLATILITY = FeatureDefinition(
    "volatility_63",
    FeatureKind.REALIZED_VOLATILITY,
    FeatureField.CLOSE,
    window=63,
    parameters={"periods_per_year": 252.0},
)
volatility = compute_panel(VOLATILITY, frame)
priced = fama_macbeth(
    [momentum, volatility],
    returns,
    intercept=True,
    minimum_assets=10,
    newey_west_lag=20,
    maximum_condition=1e8,
)

assert ic.mean_rank is not None and ic.mean_rank > 0
assert sorts.estimate.parameters["spread"] > 0
assert priced.estimate.parameters["momentum_63"] > 0
```

What to read in each result:

- `ic.mean_rank`, `ic.rank_t_statistic` and `ic.instants_skipped`: a large
  skip count is itself the finding.
- `sorts.estimate.parameters` and `sorts.t_statistics`, for each
  `"bucket k"` and the `"spread"`; `sorts.per_instant` for the series rather
  than its mean; `sorts.instants_too_small`,
  `sorts.instants_with_an_empty_bucket` and `sorts.unreturned` for what was
  not measured.
- `priced.estimate.parameters`, `priced.t_statistics`, and the counts of
  cross-sections too small or ill-conditioned.

The sorts and Fama-MacBeth return an `Estimate` of class 2: their values are
the same bits on every host, and the estimate's identity covers the values
and every choice. Their data identity is a digest of every value read, so a
change to one return changes it.

---

## Transforms, and what they record

A transform takes a panel and returns another with the step appended to its
`lineage`: the feature version, then each transform with its parameters. Every
measure records the lineage of what it measured, so a number cannot be quoted
apart from the panel it was measured on.

```python
from alphalab.common.statistics import RankMethod
from alphalab.factor_library import neutralize_mean, percentile_rank_panel

ranked = percentile_rank_panel(momentum, RankMethod.AVERAGE, minimum_assets=10).panel
demeaned = neutralize_mean(momentum).panel
assert ranked.lineage.startswith(MOMENTUM.feature_version)
assert "percentile_rank" in ranked.lineage
```

- `rank_panel` and `percentile_rank_panel` rank each cross-section with a
  stated tie rule; percentile ranks are comparable across instants whose
  universes differ in size.
- `neutralize_mean`, `neutralize_group` and `neutralize_beta` remove the
  universe's mean, a group's mean -- sectors you supply -- or an exposure.
  They are not interchangeable, and example 18 shows each.
- An asset missing from a cross-section stays missing. Nothing is filled with
  a zero, a median or a mean.

---

## A book, and what it costs to hold

A sort's buckets are a long/short book: long the top bucket, short the bottom,
each side summing to one. `characteristic_portfolios` returns the panel of the
buckets it formed, and `weights_from_buckets` reads it. `factor_turnover` says
how much of the book changes each period, under a named convention.

```python
from alphalab.factor_library import TurnoverConvention, factor_turnover, weights_from_buckets

book = weights_from_buckets(sorts.bucketed, 5)
turnover = factor_turnover(book, TurnoverConvention.ONE_WAY)
assert 0.0 < turnover.mean_turnover <= 2.0
```

A daily sort of a 63-day return turns over slowly. A sort of a one-day return
can turn over most of the book every day, and the costs of that are what
decide whether its spread survives.

---

## From a study to a construction

At a decision instant, a panel's cross-section is the factor's loadings.
`loadings_from_panels` reads several panels at one instant into the
`FactorLoadings` construction reads, each factor carrying its panel's lineage.
`asset_ids` maps the dataset's symbols to the instrument ids a run trades;
`None` says they are the same.

```python
from alphalab.factor_library import loadings_from_panels

instant = momentum.timestamps[-1]
loadings = loadings_from_panels(
    {"momentum": ranked},
    instant=instant,
    source="the 63-day return, percentile-ranked",
    asset_ids=None,
)
assert loadings.loading("S00", "momentum") == ranked.rows[instant]["S00"]
```

A construction uses them in two ways:

- as a constraint: `FactorBound.neutral(loadings, "momentum")` holds the
  book's exposure at zero, and `FactorBound.target` holds it within a band.
  Example 83 runs a value-neutral book for ten years;
- as expected returns: Fama-MacBeth's intercept plus each premium times the
  asset's loadings is the return the study priced the asset at.

`tests/integration/test_factor_research_feeds_the_rebalancer.py` runs both
halves together. It studies a 63-day return over a training window and runs a
rebalancer in the following year. At each monthly slice the rebalancer reads
the panel's cross-section and constructs the maximum-return book Fama-MacBeth's
pricing implies. The test holds every loading read to the feature recomputed
from the bars the slice had shown, as the same bits: the panel was computed
over the whole sample, and nothing later was read.

---

## Features in a strategy: incremental evaluation

A strategy that recomputes a feature over its whole history at every bar pays
for the history at every bar. An `IncrementalFeature` reads one observation at
a time and returns what `compute_feature` gives at that instant, as the same
bits. The returns, momentum, the rolling sum, mean, ratio, minimum and
maximum, the exponential mean and the calendar kinds update in constant time.
The dispersion kinds take time linear in their window, never in the history.

```python
from alphalab.factor_library import IncrementalFeature

evaluator = IncrementalFeature(MOMENTUM, "UTC")
series = frame.series["S00"]
for stamp, value in zip(series.timestamps, series.values, strict=True):
    latest = evaluator.update(stamp, value)
assert latest == momentum.rows[series.timestamps[-1]]["S00"]
```

`capture()` and `IncrementalFeature.restore(definition, zone, state)` carry an
evaluator through a strategy's captured state: a window of observations, not
the history. A run stored at any bar and continued is the same run. On the
reference machine, twelve features of one asset evaluated at every bar of
five years of daily closes take 0.036 CPU seconds incrementally against 25.7
recomputed (`benchmarks/benchmark_incremental_features.py`).

---

## Recipes

These are definitions, not a catalogue: each states its choices, and changing
one makes a different feature with a different version. Each recipe below is
computed over the guide's frame.

**Momentum, 12-1.** The return over eleven months ending a month ago:
`MOMENTUM` reads `v[t - skip] / v[t - window - skip] - 1`. The skipped month
keeps the short-term reversal out.

**Short-term reversal.** The last month's return. Losers tend to recover
(Jegadeesh, 1990), so the premium's sign is negative: read the spread's sign,
or negate the factor before a construction that expects "more is better".

**Low volatility.** Realized volatility over three months, annualized at a
stated number of periods a year. The anomaly is that lower volatility has not
earned less (Ang, Hodrick, Xing and Zhang, 2006): sort on it and read the
bottom bucket.

**Trend.** The close over its 200-day moving average: `ROLLING_RATIO`.

**Distance from the mean.** `ROLLING_ZSCORE` measures it in trailing standard
deviations; `MEAN_REVERSION` is its negation.

**Cross-sectional scores.** `CROSS_SECTIONAL_RANK`, `CROSS_SECTIONAL_ZSCORE`
and `CROSS_SECTIONAL_DEMEAN` read one instant across the universe and no
history. `compute_panel` computes them over a frame directly, or apply
`rank_panel` and its companions to a time-series feature's panel, which
records the step.

```python
from alphalab.factor_library import FeatureScope

CLOSE = FeatureField.CLOSE
RECIPES = {
    "momentum_12_1": FeatureDefinition(
        "momentum_12_1",
        FeatureKind.MOMENTUM,
        CLOSE,
        window=231,
        parameters={"skip_periods": 21.0},
    ),
    "reversal_21": FeatureDefinition("reversal_21", FeatureKind.RETURN, CLOSE, window=21),
    "volatility_63": VOLATILITY,
    "trend_200": FeatureDefinition("trend_200", FeatureKind.ROLLING_RATIO, CLOSE, window=200),
    "zscore_21": FeatureDefinition("zscore_21", FeatureKind.ROLLING_ZSCORE, CLOSE, window=21),
    # A cross-sectional kind states its scope: it reads one instant, no history.
    "rank_close": FeatureDefinition(
        "rank_close",
        FeatureKind.CROSS_SECTIONAL_RANK,
        CLOSE,
        scope=FeatureScope.CROSS_SECTIONAL,
    ),
}
panels = {name: compute_panel(definition, frame) for name, definition in RECIPES.items()}
first = {name: panel.timestamps[0] for name, panel in panels.items()}
assert first["momentum_12_1"] == START + 252 * DAY  # 231 + 21 periods behind it
assert first["rank_close"] == START  # no history: every instant
```

**Value, from point-in-time fundamentals.** An earnings yield is trailing
earnings over the price, each as knowable at the research instant.
`fundamental_frame` samples a statement line across the universe on a research
clock -- filed figures only, restatements from their publication -- and
`divide_frames` divides it by the prices aligned to the same instants; a
cross-sectional rank of the ratio is the factor. Example 52 builds it end to
end, from a statement database with filings and a restatement.

**Value-weighted portfolios.** Pass a panel of market capitalisations, or any
positive weight known at the instant, as `characteristic_portfolios`'
`weights`. An asset with no weight at an instant is not sorted, and is counted
in `unweighted`.

---

## What is refused, and what is counted

- A choice that changes a result has no default: the bucket count, the tie
  rule, the weighting, the lag, the minimum cross-section. Leaving one out is a
  `TypeError`.
- A value that is not finite, a weight that is not positive, and a series with
  no variation to give a standard error are refused, each with a
  `FactorInputError` that says which and where.
- A cross-section too small, an instant whose ties left a bucket empty, and an
  asset with no forward return are skipped and counted, by reason. They are
  never padded.
- A panel computed from one dataset and returns from another are not compared
  silently: each records its dataset version, and the loadings refuse panels
  from different versions.
