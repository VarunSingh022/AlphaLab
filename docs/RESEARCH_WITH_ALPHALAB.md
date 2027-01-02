# Research with AlphaLab: From an Idea to a Counted, Assessed, Exported Experiment

You bring the idea. AlphaLab runs it under the costs and limits you declare,
counts every candidate you try, holds data back until you read it once, judges
your selection against the whole search, and writes a record others can check.
This guide goes from install to that record through `alphalab.lab`, the
researcher's entry module (ADR-0068), without reading source. Its code runs, in
order, as one script (`tests/regression/test_research_guide_runs.py`).

---

## 1. Install

AlphaLab is a Python library with no runtime dependency. Install the release a
consumer installs (`docs/INTEGRATION.md`), or work from a checkout:

```bash
pip install -e ".[dev]"
```

Optional distributions add framework models, array backends and columnar
sources. Each is installed separately and passed in explicitly. Section 9
shows how to see what this process has.

## 2. Your data

A backtest runs over a `MarketDataset`: records with an identity, so every run
names the exact data it measured. Here are two synthetic equities' daily bars.
Your own come through `alphalab.api`, from CSV, rows or columns, with their
lineage (`docs/EXAMPLES.md`, examples 15 and 16).

```python
import random
from decimal import Decimal

from alphalab.backtesting import MarketDataset
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.market.bar import Bar, TimeFrame

DAY, START = 86_400.0, 1_609_459_200.0  # 2021-01-01, UTC
RECORDS = tuple(InstrumentRecord(s, AssetType.EQUITY, "XSYN", "USD") for s in ("ALPHA", "BRAVO"))
REGISTRY = register_instruments(InstrumentRegistry(), RECORDS)
ASSETS = tuple(record.asset_id for record in RECORDS)


def daily_bars(asset: str, drift: int, seed: int) -> list[Bar]:
    rng, price, bars = random.Random(seed), Decimal(100), []
    for day in range(160):
        price = (price * (10000 + drift + rng.randrange(-90, 91)) / 10000).quantize(Decimal("0.01"))
        bars.append(Bar(asset, START + day * DAY, price, price, price, price, Decimal(20000),
                        None, None, TimeFrame.D1))  # fmt: skip
    return bars


bars = daily_bars(ASSETS[0], 5, 1) + daily_bars(ASSETS[1], -1, 2)
DATA = MarketDataset.of("guide-two-equities", sorted(bars, key=lambda b: (b.timestamp, b.asset_id)))
assert len(DATA.records) == 320
```

## 3. Your idea

A strategy is any object with the strategy protocol's hooks: AlphaLab keeps no
list of strategy types. Many ideas are a score, a rule that turns scores into
weights, and a way of asking for them. `alphalab.strategy`'s `Staged` composes
exactly those three parts (`docs/AUTHORING_STRATEGIES.md`). Here the score is
each asset's move over a look-back, which you would replace with your own.

```python
from dataclasses import dataclass

from alphalab.common.order_terms import MARKET
from alphalab.strategy import Staged, TargetWeightIntents, TopScores


class LookBack:
    """Scores each asset by its move over the last ``days`` days."""

    def __init__(self, days: int) -> None:
        self.days = days
        self.closes: dict[str, list[float]] = {asset: [] for asset in ASSETS}

    def read(self, record) -> None:
        held = self.closes[record.asset_id] + [float(record.close)]
        self.closes[record.asset_id] = held[-(self.days + 1) :]

    def scores(self, timestamp):
        if min(len(closes) for closes in self.closes.values()) <= self.days:
            return None
        return {asset: c[-1] / c[0] - 1.0 for asset, c in self.closes.items()}

    def capture(self):
        return {asset: list(closes) for asset, closes in self.closes.items()}

    def restore(self, state) -> None:
        self.closes = {asset: list(closes) for asset, closes in state.items()}


@dataclass(frozen=True, slots=True)
class Settings:
    days: int


def idea(settings: Settings) -> Staged:
    return Staged(
        "GUIDE",
        signal=LookBack(settings.days),
        construction=TopScores(1, Decimal("0.5")),
        expression=TargetWeightIntents(MARKET),
        trade_from=START,
    )
```

## 4. A session

A session names the work and the hypothesis under test, and gives the ledger
every record goes to. `memory_store()` keeps records for this process;
`file_store(directory)` keeps them on disk.

```python
from alphalab import lab

session = lab.session(
    name="guide", hypothesis="the asset that rose most keeps rising", store=lab.memory_store()
)
assert len(session.session_id) == 64
```

## 5. Your run, every choice stated

Nothing is defaulted: you state the account, the cash, each strategy's
capital, the limits, the costs and how orders fill. `cash_account_limits`
states a cash account's limits from the capital and a size in units: nothing
larger than the capital, nothing borrowed. An account that trades contracts on
margin commits more than its cash, and says how much: `lab.with_capital(config,
amount)` (v4.5), under limits of its own.

```python
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, LiquidityCappedFill

CASH = Decimal("100000.00")
config = lab.run_config(
    account="ACC-GUIDE",
    currency="USD",
    cash=CASH,
    strategies={"GUIDE": CASH},
    cash_buffer=Decimal(0),
    limits=lab.cash_account_limits(CASH, units=CASH, zone="UTC"),
    shorting=False,
    whole_units=True,
    commission=PerShareCommission(Decimal("0.005")),
    instruments=REGISTRY,
    fill_timing=FillTiming.NEXT_EVENT,
    fill_policy=LiquidityCappedFill(Decimal("0.1")),
    seed=7,
    start=START - 1.0,
)
```

`NEXT_EVENT` fills an order decided at one bar at the next. The fill policy
takes at most a tenth of the volume a bar shows. Both are assumptions your
result rests on, stated where a reader sees them (`docs/EXECUTION_REALISM.md`).

## 6. An experiment

An experiment is your idea over a space of candidates, under the run, with
what to capture and how to validate. Its identity is derived from what it
runs: the data, the schedule, the instruments and the execution assumptions.
`fingerprint` names the idea by its code. Here the last forty days are a
lockbox, held back from every trial.

```python
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.lifecycle.designs import FullSample, Lockbox
from alphalab.lifecycle.experiments import TrialLimits
from alphalab.research import ParameterSpace
from alphalab.runtime.retention import RetentionPolicy

experiment = lab.experiment(
    session,
    name="look-back-grid",
    fingerprint=lab.fingerprint("GUIDE", LookBack, idea),
    idea=idea,
    configuration_type=Settings,
    space=ParameterSpace.grid({"days": [5, 10, 20, 40]}),
    data=DATA,
    schedule=EMPTY_SCHEDULE,
    config=config,
    subscriptions={"bars", "slices"},
    capture=CaptureSpec(
        ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE),
        trace=False,
    ),
    retention=RetentionPolicy(market_history=48, steps=8, audit_events=32, results=8),
    validation=FullSample(Lockbox(START + 120 * DAY, None)),
    seed=7,
    limits=TrialLimits(None),
    parent=None,
)
```

The series above is in the run's own currency. To judge the idea in another
one, state the rates it is converted at. Each is yours, dated and sourced, and
is used from its own instant on, never before; the capture supplies none and
interpolates nothing (ADR-0082). The rates are part of the series' identity and
stay on its record.

```python
from alphalab.backtesting.capture import SeriesConversion
from alphalab.portfolio.fx import FxRate

in_euros = ReturnExtractor(
    EVERY_INSTANT,
    Costs.NET,
    CashFlows.INCLUDED,
    "EUR",
    Insolvency.TRUNCATE,
    conversion=SeriesConversion(
        quotes=(
            FxRate("USD", "EUR", Decimal("0.90"), START - DAY, "your source"),
            FxRate("USD", "EUR", Decimal("0.92"), START + 60 * DAY, "your source"),
        ),
        max_age_seconds=None,
    ),
)
assert in_euros.currency == "EUR"
assert in_euros.conversion.base == "USD"
```

`EVERY_INSTANT` reads a return for each instant the run valued itself at, and a run values
itself whenever its own book moves. So two trials that hold a perpetual, or a share, on different
days are paid its funding or its dividend at different instants, and cannot be compared: give a
search a grid of its own, `FixedInterval` or `CalendarSessions`, which every trial is read at
(v4.5). For a daily return on a market that shuts, read the series at its sessions' closes (v4.4): a weekend
or a holiday is then no period, where a reading every twenty-four hours would add a
return of zero for each, and a half day closes when it closes. The calendar is yours or
a reference pack's, and part of the series' identity.

```python
from dataclasses import replace
from datetime import time

from alphalab.backtesting import CalendarSessions
from alphalab.data.calendar import MarketCalendar, SessionWindow

weekdays = dict.fromkeys(range(5), (SessionWindow(time(9, 30), time(16, 0)),))
at_the_close = replace(
    in_euros,
    grid=CalendarSessions(MarketCalendar("XNYS", "America/New_York", weekdays)),
)
assert at_the_close.extractor_id != in_euros.extractor_id
```

## 7. Run it: every candidate counted

Each candidate is a trial in the ledger, the failures included. Running the
experiment again runs nothing new: every trial has its record, so an
interrupted search resumes.

```python
from alphalab.lifecycle.experiments import SequentialExecutor

record = lab.run(session, experiment, executor=SequentialExecutor())
assert record.counts.recorded == 4
assert lab.run(session, experiment, executor=SequentialExecutor()) == record
```

`SequentialExecutor` runs trials here. `SpawnExecutor` runs them in workers,
and `ClusterExecutor` on a research cluster, each leaving the same record
(`docs/DISTRIBUTED.md`).

## 8. Judge the selection against the whole search

The candidate that looked best in sample was chosen from four. The
assessment computes, over the whole family:
- PBO, the probability that the selection overfits;
- the deflated Sharpe ratio;
- the Reality Check and SPA, against a benchmark you state (zero for cash
  here).

`docs/SELECTION_BIAS.md` says what each measures and does not.

```python
from alphalab.research import SelectionMeasure, Trim

assessment = lab.assess(
    session,
    experiment,
    record,
    path=None,
    blocks=4,
    measure=SelectionMeasure.MEAN,
    trim=Trim.OLDEST,
    benchmark=0.0,
    replications=100,
    mean_block_length=5.0,
    seed=7,
    effective_trials=None,
)
assert assessment.family == 4
assert 0 <= assessment.overfitting.probability <= 1
```

## 9. Read the held-back data, once

The lockbox was held back from every trial. The selected candidate is read
over it once. A second read is refused, unless a child experiment states why
and is counted.

```python
from alphalab.lifecycle.designs import ExperimentError

chosen = next(t for t in experiment.spec.trials() if t.label == assessment.selected)
held_back = lab.lockbox(session, experiment, trial=chosen)
try:
    lab.lockbox(session, experiment, trial=chosen)
    reread = True
except ExperimentError:
    reread = False
assert reread is False
```

## 10. Write the record for others

An export writes what the session tested, ran and found as JSON, CSV or
Markdown, through `alphalab.reporting`. You state the instant it was written,
so the same record exported twice is the same text. Its `export_id` is the
same in every form.

```python
markdown = lab.export(
    session, experiment, record, assessment=assessment, form=lab.ExportForm.MARKDOWN, at=START
)
as_json = lab.export(
    session, experiment, record, assessment=assessment, form=lab.ExportForm.JSON, at=START
)
assert markdown.export_id == as_json.export_id
assert markdown.text.startswith("# look-back-grid")
```

## 11. What this process can do

`capabilities()` reports:
- the core's protocols and the core's implementations of each;
- the optional distributions installed, read from their metadata without
  importing them;
- any implementation you pass in.

`require_distribution` refuses a missing distribution with what to install.

```python
found = lab.capabilities()
assert any(c.protocol == "alphalab.ml.Model" for c in found.protocols)
```

---

## Where next

| You want to | Read |
| --- | --- |
| Write strategies of every shape, compose them, run several at once | `docs/AUTHORING_STRATEGIES.md` |
| Know every contract a strategy can rely on | `docs/COMPOSING_STRATEGIES.md` |
| Validate over backtests: walk-forward, cross-validation, CPCV | `docs/EXPERIMENTS.md` |
| Read the selection statistics | `docs/SELECTION_BIAS.md` |
| State what a fill assumes | `docs/EXECUTION_REALISM.md` |
| Stress a strategy, and read it by regime | `docs/ROBUSTNESS.md` |
| Run trials in workers or on a cluster | `docs/DISTRIBUTED.md` |
| Train models, agents and networks | `docs/ML.md`, `docs/REINFORCEMENT_AND_DEEP_LEARNING.md` |

`examples/92_an_unanticipated_idea_in_a_lab_session.py` is this whole path, in
a session of at most 60 lines.
