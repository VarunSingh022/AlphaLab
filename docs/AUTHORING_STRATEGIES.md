# Authoring Strategies: From One Hook to an Institutional Book

A strategy is any object with the strategy protocol's hooks. AlphaLab keeps no
list of strategy types and changes nothing about a strategy you write: it
calls your hooks, runs what you ask for under the run you declared, and records
it. This guide goes from the simplest strategy to several composed in one run,
and names the contracts each step relies on.
`docs/COMPOSING_STRATEGIES.md` holds those contracts in full. The code here
runs, in order, as one script (`tests/regression/test_authoring_guide_runs.py`).

---

## 1. One asset, one hook

`BaseStrategy` gives every hook a do-nothing default, so a strategy defines
only the hooks it needs. A hook returns intents: what the strategy asks for.
A `DELTA` asks for an order of that size; `TARGET_QUANTITY` and
`TARGET_WEIGHT` ask for a position, and the run works out the order.

```python
from decimal import Decimal

from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy import BaseStrategy, Intent, IntentKind, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

DAY, START = 86_400.0, 1_609_459_200.0
RECORDS = tuple(InstrumentRecord(s, AssetType.EQUITY, "XSYN", "USD") for s in ("ONE", "TWO", "SIX"))
REGISTRY = register_instruments(InstrumentRegistry(), RECORDS)
ONE, TWO, SIX = (record.asset_id for record in RECORDS)


def bars(asset: str, closes: list[str]) -> list[Bar]:
    return [Bar(asset, START + i * DAY, Decimal(c), Decimal(c), Decimal(c), Decimal(c),
                Decimal(10000), None, None, TimeFrame.D1) for i, c in enumerate(closes)]  # fmt: skip


DATA = MarketDataset.of(
    "authoring",
    sorted(
        bars(ONE, ["10", "11", "12", "11", "13", "14"])
        + bars(TWO, ["20", "19", "21", "22", "20", "23"])
        + bars(SIX, ["30", "31", "29", "30", "32", "31"]),
        key=lambda bar: (bar.timestamp, bar.asset_id),
    ),
)
CASH = Decimal("100000.00")


def config_for(*strategies: str):
    """A run with a cash account's limits, each strategy holding an equal share of the cash."""

    share = (CASH / len(strategies)).quantize(Decimal("0.01"))
    return run_config(
        account="ACC-AUTHOR", currency="USD", cash=CASH,
        strategies=dict.fromkeys(strategies, share), cash_buffer=Decimal(0),
        limits=cash_account_limits(CASH, units=CASH, zone="UTC"), shorting=False,
        whole_units=True, commission=PerShareCommission(Decimal("0.01")), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=1, start=START - 1.0,
    )  # fmt: skip


CONTEXTS = context_factory(FixedClock(START), DiscardingLogger())


class BuyTheFirstRise(BaseStrategy):
    """Buys 100 of ONE the first time its close rises."""

    def __init__(self) -> None:
        self.last, self.bought = None, False

    def on_bar(self, context, event):
        bar = event.bar
        if bar.asset_id != ONE:
            return ()
        rose = self.last is not None and bar.close > self.last
        self.last = bar.close
        if rose and not self.bought:
            self.bought = True
            return (Intent(strategy_id="FIRST", instrument=ONE, target=Decimal(100),
                           timestamp=bar.timestamp, kind=IntentKind.DELTA),)  # fmt: skip
        return ()


state = start_strategy(create_runtime(), "FIRST", BuyTheFirstRise(), config={},
                       subscriptions={"bars"}, at=START - 1.0)  # fmt: skip
result = BacktestEngine.run(config_for("FIRST"), DATA, state, CONTEXTS)
assert result.strategy_failures == ()
assert result.state.portfolio.positions[ONE].quantity == 100
```

A hook that raises stops its strategy and not the run, which goes on without it. So does an intent
that names another strategy than the one that returned it. Read `result.strategy_failures` before anything
else: it says which strategy, where and why. What a stopped strategy held stays, unless the run is configured with
`on_failure=OnFailure.CLOSE` (v4.5, ADR-0132).

`start_strategy` takes a strategy through its four lifecycle transitions,
subscribed to the topics it is called for. With `NEXT_EVENT`, the order decided
at the second bar fills at the third.

## 2. Typed configuration

A strategy's configuration is a typed object, and an experiment's candidates
are typed as it (`configuration_type`, FUT-002). Declare it as a frozen
dataclass that refuses what it cannot be, so an impossible candidate fails as
a refused trial rather than as a run that means nothing.

```python
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Window:
    """A look-back in days, and the share of capital to hold."""

    days: int
    weight: Decimal

    def __post_init__(self) -> None:
        if self.days < 1:
            raise ValueError(f"days is at least 1, got {self.days}")
        if not Decimal(0) < self.weight <= Decimal(1):
            raise ValueError(f"weight is in (0, 1], got {self.weight}")


assert Window(5, Decimal("0.5")).days == 5
```

What a strategy was configured with is recorded with its run, as JSON, and JSON has
no `Decimal`, no tuple and no `Window`. Say the types, and a saved run gives them back:

- **You wrote the strategy: declare them.** A class with `configuration_type = Window`
  is configured only with a `Window` and reads one back.
- **You only use it: keep them.** Give a strategy whose class declares nothing a
  `TypedConfiguration` of your settings, whatever they are made of.

```python
from datetime import date

from alphalab.strategy import TypedConfiguration

settings = {"windows": (5, 20), "weight": Decimal("0.50"), "quiet": {date(2021, 1, 4)}}
state = start_strategy(create_runtime(), "FIRST", BuyTheFirstRise(),
                       config=TypedConfiguration.of(settings), subscriptions={"bars"},
                       at=START - 1.0)  # fmt: skip
assert state.strategies["FIRST"].config.value == settings
```

`examples/102_keep_a_strategys_settings_with_their_types.py` saves a run started so,
builds its strategy again from the file alone, and finishes it. Restoring asks for the
classes your settings are made of (`RuntimeObjects.configuration_types`), and a setting
that could not be read back is refused before the run starts.

## 3. Composed from a signal, a construction and an expression

Many strategies are a score, a rule from scores to weights, and a way of asking
for those weights. `Staged` composes the three:
- **A `Signal`** reads each record the strategy receives and scores assets,
  returning `None` until it can. Its state is captured with the strategy's.
- **A `Construction`** turns scores into target weights. `TopScores(count,
  gross)` holds the `count` best at `gross / count` each and closes the rest.
- **An `Expression`** turns weights into intents. `TargetWeightIntents(terms)` asks
  for each weight under declared order terms: the execution preference, here
  immediate-or-cancel, so nothing rests past the bar it was meant for.

```python
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.strategy import Staged, TargetWeightIntents, TopScores


class Momentum:
    """Scores each asset by its close over its close ``days`` bars ago."""

    def __init__(self, assets, days: int) -> None:
        self.days = days
        self.closes = {asset: [] for asset in assets}

    def read(self, record) -> None:
        held = self.closes[record.asset_id] + [float(record.close)]
        self.closes[record.asset_id] = held[-(self.days + 1) :]

    def scores(self, timestamp):
        if min(len(closes) for closes in self.closes.values()) <= self.days:
            return None
        return {asset: c[-1] / c[0] for asset, c in self.closes.items()}

    def capture(self):
        return {asset: list(closes) for asset, closes in self.closes.items()}

    def restore(self, state) -> None:
        self.closes = {asset: list(closes) for asset, closes in state.items()}


def staged(window: Window) -> Staged:
    return Staged(
        "STAGED",
        signal=Momentum((ONE, TWO, SIX), window.days),
        construction=TopScores(1, window.weight),
        expression=TargetWeightIntents(OrderTerms(time_in_force=TimeInForce.IOC)),
        trade_from=START,
    )


state = start_strategy(create_runtime(), "STAGED", staged(Window(2, Decimal("0.5"))), config={},
                       subscriptions={"bars", "slices"}, at=START - 1.0)  # fmt: skip
result = BacktestEngine.run(config_for("STAGED"), DATA, state, CONTEXTS)
assert result.state.portfolio.positions, "the best-scoring asset is held"
```

A strategy decides at a slice -- every record of an instant published -- so
it sees each asset's price at that instant before it asks for anything (ledger
EXE-004).

## 4. A model's predictions as the signal

`alphalab.ml.ModelSignal` is a `Signal`. It computes declared features of each
asset incrementally and point in time, and scores each asset by a fitted
model's prediction on its features. A model trades by its artifact: restore it
from the id the strategy declares, and pass it in (`docs/ML.md`).

```python
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.ml import ModelSignal, RidgeRegression, TrainingSet

features = (FeatureDefinition("mom_2", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=2),)
model = RidgeRegression(penalty=0.1, intercept=True, maximum_condition=1e8).fit(
    TrainingSet.of(("mom_2",), [(-0.05,), (0.0,), (0.04,), (0.08,)], [-1.0, 0.0, 0.8, 1.5]), seed=1
)
predicted = Staged(
    "MODEL",
    signal=ModelSignal(model, features, (ONE, TWO, SIX), "UTC"),
    construction=TopScores(1, Decimal("0.5")),
    expression=TargetWeightIntents(OrderTerms()),
    trade_from=START,
)
state = start_strategy(create_runtime(), "MODEL", predicted, config={},
                       subscriptions={"bars", "slices"}, at=START - 1.0)  # fmt: skip
result = BacktestEngine.run(config_for("MODEL"), DATA, state, CONTEXTS)
assert result.state.portfolio.positions
```

A model that reads a sequence is given one with `steps` (v4.5, ADR-0115): the row is then each
feature after each of the asset's last that many records, oldest first, named `mom_2@1`, `mom_2@0`.
It is what `alphalab.ml.windowed` makes of a history to train on, so
`alphalab.deep_learning.RecurrentNetwork` trades what it was trained on. The window is part of the
strategy's state.

A trained reinforcement-learning policy is traded the same way, by
`alphalab.reinforcement_learning.PolicyStrategy`
(`docs/REINFORCEMENT_AND_DEEP_LEARNING.md`).

## 5. Several strategies in one run

`start_ensemble` starts several strategies, each under its own identity and
budget. The run nets what they ask for into one order where they meet, and
keeps each one's signed contribution on it. Every fill is therefore attributed
to the strategies that asked, and each holds its own position (ADR-0015).

```python
from alphalab.strategy import Member, start_ensemble


class Asks(BaseStrategy):
    """Asks once, at its first bar of SIX, for a delta of its declared size."""

    def __init__(self, strategy_id: str, size: int) -> None:
        self.strategy_id, self.size, self.asked = strategy_id, Decimal(size), False

    def on_bar(self, context, event):
        if self.asked or event.bar.asset_id != SIX:
            return ()
        self.asked = True
        return (Intent(strategy_id=self.strategy_id, instrument=SIX, target=self.size,
                       timestamp=event.bar.timestamp),)  # fmt: skip


members = [
    Member(s, Asks(s, n), {}, frozenset({"bars"})) for s, n in (("A", 30), ("B", 20), ("C", 10))
]
result = BacktestEngine.run(
    config_for("A", "B", "C"), DATA, start_ensemble(create_runtime(), members, at=START - 1.0),
    CONTEXTS,
)  # fmt: skip
(trade,) = [r for r in result.state.trade_records if r.asset_id == SIX]
assert sorted((c.strategy_id, c.quantity) for c in trade.contributions) == [
    ("A", Decimal(30)), ("B", Decimal(20)), ("C", Decimal(10)),
]  # fmt: skip
assert result.state.allocation.strategy_positions["B"][SIX] == 20
```

What the account realized says little of what each strategy made, since what one sells another may
have bought. A budget that keeps results says it (v4.5, ADR-0134). Here `LONG` buys ten of `SIX` from `SHORT`. The account
trades nothing, and each has a result of its own.

```python
from dataclasses import replace

from alphalab.runtime.run import RunEngine

plain = config_for("LONG", "SHORT")
budget = replace(plain.pipeline.budget, keep_results=True)
kept = replace(plain, pipeline=replace(plain.pipeline, budget=budget))
members = [
    Member(s, Asks(s, n), {}, frozenset({"bars"})) for s, n in (("LONG", 10), ("SHORT", -10))
]
result = BacktestEngine.run(
    kept, DATA, start_ensemble(create_runtime(), members, at=START - 1.0), CONTEXTS
)
assert result.state.fills == ()
made = {each.strategy_id: each.made for each in RunEngine.strategy_results(result.run)}
assert made == {"LONG": 10, "SHORT": -10}  # from 30 at the first bar to 31 at the last
```

`context.results.made` is the same figure while the run goes on. It is a strategy's own, and
`context.results.of(member)` is there for the one that divides the capital.

One of them may move the capital between the others while the run goes on (v4.4,
ADR-0096). The configuration names it, and it answers an event with what each
member has from then on. Here `META` halves the capital of `HALF`, which holds
half of whatever it has.

```python
from alphalab.lab import with_allocator


class HoldsHalf(BaseStrategy):
    """Holds half its capital in TWO, at each close's price."""

    def on_slice(self, context, event):
        return (Intent("HALF", TWO, Decimal("0.5"), timestamp=event.timestamp,
                       kind=IntentKind.TARGET_WEIGHT),)  # fmt: skip


class Meta(BaseStrategy):
    """Gives HALF 25,000 from the third day on."""

    def on_slice(self, context, event):
        if event.timestamp < START + 2 * 86400.0:
            return ()
        assert context.capital.members == ("HALF", "META")
        return (Intent("META", "HALF", Decimal(25000), timestamp=event.timestamp,
                       kind=IntentKind.CAPITAL),)  # fmt: skip


members = [
    Member(s, strategy, {}, frozenset({"bars", "slices"}))
    for s, strategy in (("HALF", HoldsHalf()), ("META", Meta()))
]
divided = with_allocator(config_for("HALF", "META"), "META")
result = BacktestEngine.run(
    divided, DATA, start_ensemble(create_runtime(), members, at=START - 1.0), CONTEXTS
)
assert result.strategy_failures == ()
assert divided.pipeline.budget.strategy_budgets["HALF"] == 50000
assert result.state.allocation.budget.strategy_budgets["HALF"] == 25000
fills = [(fill.side.value, int(fill.quantity)) for fill in result.state.fills]
assert fills[:3] == [("buy", 1250), ("buy", 65), ("sell", 719)]
```

## 6. State that survives a checkpoint

A run stopped mid-way goes on, when it is restored, as the uninterrupted run would
have (`docs/STATE_MODEL.md`). For that each strategy says what it remembers. A strategy
of its own writing derives from `KeepsState` and names the attributes that change as it
runs (v4.5, ADR-0117):

```python
from collections import deque

from alphalab.persistence import deserialize, serialize
from alphalab.strategy import KeepsState


class Averages(KeepsState):
    KEEPS = ("closes", "bought_at")

    def __init__(self, window: int) -> None:
        self.window = window  # a setting: built again by whoever restores it
        self.closes: deque[Decimal] = deque(maxlen=window)
        self.bought_at: dict[str, Decimal] = {}


kept = Averages(3)
kept.closes.append(Decimal("10.50"))
kept.bought_at["ONE"] = Decimal("10.50")
text = serialize(kept.capture_state())  # what a saved run holds
again = Averages(3)
again.restore_state(deserialize(text), kept.strategy_state_version())
assert again.closes == kept.closes and type(again.bought_at["ONE"]) is Decimal
```

Each is kept with its type. An enum, a dataclass or a named tuple of the strategy's own goes
in `KEPT_CLASSES`. What cannot be kept is refused when the run is saved, by its name.

A strategy may write the three methods itself (`strategy_state_version`, `capture_state`,
`restore_state`). It is then given what JSON makes of what it captured: a `Decimal` is a
string, a tuple a list, and an integer key text. **Test it through the text**, as above: a
state handed from one object to another in memory proves nothing. `Staged` captures its
signal's state, so a signal's `capture` and `restore` are all a composed strategy needs:

```python
first = staged(Window(2, Decimal("0.5")))
for record in DATA.records[:6]:
    first.on_bar(None, type("Event", (), {"bar": record.payload})())
again = staged(Window(2, Decimal("0.5")))
text = serialize(first.capture_state())
again.restore_state(deserialize(text), first.strategy_state_version())
assert serialize(again.capture_state()) == text
```

## 7. A new capability: an optional protocol

The strategy protocol is pinned (AC-35). A capability it lacks arrives as an
optional protocol:
- **An ADR** decides it.
- **The dispatcher** calls the new hook only on a strategy that defines it,
  found by `getattr`.
- **`BaseStrategy`'s** default keeps every other strategy as it was.

`SliceStrategyProtocol` (`on_slice`), `ObservationStrategyProtocol` and
`ChildFillStrategyProtocol` (`on_child_fill`, ADR-0061) arrived this way. A
strategy opts in by defining the hook and subscribing to its topic.

## 8. Toward an institutional book

The same pieces carry a multi-strategy book:
- **Each strategy's capital** is its budget (`run_config(strategies=...)`), which one
  of them may divide again as the run goes on (`with_allocator`, section 5).
- **Its fills** are attributed by contribution.
- **A rebalancing rule** is a strategy too (`docs/REBALANCING.md`).
- **Orders can be worked** by execution algorithms across venues, a strategy
  hearing its children's fills (`docs/EXECUTION_REALISM.md`).
- **Stress and regimes:** a book is stressed over paths it never saw and read
  regime by regime (`docs/ROBUSTNESS.md`).
- **The ledger:** every candidate tried is a trial in it (`docs/EXPERIMENTS.md`,
  `docs/RESEARCH_WITH_ALPHALAB.md`).

## 9. The trust boundary

A strategy is code, and it runs with the privileges of the process that runs
it. A spawned worker refuses the network before importing your code, which
guards against accidents. **A separate process is not a sandbox**: running
code you do not trust is the host's to isolate (`SECURITY.md`,
`docs/DISTRIBUTED.md`).
