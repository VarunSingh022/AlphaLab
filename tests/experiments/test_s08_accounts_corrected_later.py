"""S45-08: learn from what companies reported, and not from what they later said they had."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.common.registry import RunnerRegistry
from alphalab.execution.commission import FixedCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    FixedHalfSpread,
    NoFee,
    NoImpact,
    NoSlippage,
    NoTax,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import registry_digest
from alphalab.lifecycle.experiments import (
    ExperimentError,
    ExperimentSpec,
    FullSample,
    Lockbox,
    SequentialExecutor,
    TrialInputs,
    TrialLedger,
    TrialLimits,
    TrialSpec,
    dataset_identity,
    read_lockbox,
    rerun_trial,
    run_experiment,
)
from alphalab.ml import FeatureMatrix, TrainingSet
from alphalab.ml.models import RidgeRegression
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.research.sharpe_inference import deflated_sharpe_ratio, probabilistic_sharpe_ratio
from alphalab.research_assistant import candidate_space, generate_candidates
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    alone,
    at,
    bar,
    curve,
    hours,
    instance,
    known,
    play,
    play_everywhere,
    sessions,
    share,
    to_grid,
)

E = Experiment(
    8,
    "Learn from what companies reported, and not from what they later said they had",
    hypothesis="Shares of companies whose profits outrun their cash fall behind for months after "
    "they report. A model that learns it from past reports can choose between the next ones.",
    rationale="Profit is an opinion and cash is a fact; the opinion is corrected later, in public, "
    "and the price follows the correction.",
    markets=("United States",),
    instruments="Thirty shares and their quarterly accounts: profit beyond cash, growth, and a "
    "figure that means nothing.",
    data="Simulated: seven years of months. Three reports in ten flatter, and are corrected two "
    "quarters on. The price moves on a report, drifts to the truth, and moves on a correction.",
    conventions=(),
    construction="A ridge regression on every earlier report whose following quarter is over; the "
    "best five bought and the worst five sold short, a tenth of the account each.",
    execution="The open after the month in which the last company reported, at half the spread.",
    risk_and_accounting="Reports carry the day they were filed and the day they were corrected. "
    "Every trial of a setting is counted; the last seven quarters are read once.",
    limitations="The accounts and their errors are drawn, so the size of the drift is the "
    "simulation's. What an engine must not do with a correction is the finding.",
)

XNYS = hours("XNYS", "America/New_York", ("09:30", "16:00"))
NY = partial(at, "America/New_York")
COMPANIES, QUARTERS = 30, 28
FEATURES = ("accruals", "growth", "noise")
STAKE = D(100_000)


def _month_ends() -> list[float]:
    days = sessions(XNYS, "2018-01-02", 21 * 105)
    ends = [a for a, b in pairwise(days) if a.month != b.month]
    return [NY(day, "16:00") for day in ends[: 3 * QUARTERS + 6]]


MONTHS = _month_ends()


@dataclass(frozen=True)
class History:
    """What the companies did, what they said, and when."""

    records: tuple[InstrumentRecord, ...]
    bars: tuple[Any, ...]
    #: Company, feature, value, the quarter's end, when it was filed.
    filed: tuple[tuple[str, str, float, float, float], ...]
    #: The same of each correction.
    corrected: tuple[tuple[str, str, float, float, float], ...]
    sectors: Mapping[str, str]


def history(seed: int, *, flatter: float = 0.3, drift: float = 0.004) -> History:
    """A share moves by what is reported in the month it is, drifts to the truth for three, and
    moves again by what a report left out when that is corrected, six months after it."""

    draw = Draw(seed)
    records = [share(f"C{n:02d}") for n in range(COMPANIES)]
    sectors = {r.asset_id: f"sector {n % 3}" for n, r in enumerate(records)}
    moves = {r.asset_id: [0.0] * len(MONTHS) for r in records}
    filed, corrected = [], []
    for q in range(QUARTERS):
        ended = MONTHS[3 * q]
        for record in records:
            one = record.asset_id
            truth = {name: draw.normal() for name in FEATURES}
            hidden = 1.5 if draw.chance(flatter) else 0.0
            published = ended + 45 * 86_400.0 + 3600 * draw.unit()
            for name, value in truth.items():
                said = value - (hidden if name == "accruals" else 0.0)
                filed.append((one, name, said, ended, published))
            score = -truth["accruals"] + 0.5 * truth["growth"]
            moves[one][3 * q + 2] += 0.030 * (score + hidden)
            for month in range(3 * q + 3, 3 * q + 6):
                moves[one][month] += drift * score
            if hidden:
                again = ended + 190 * 86_400.0
                corrected.append((one, "accruals", truth["accruals"], ended, again))
                if 3 * q + 7 < len(MONTHS):
                    moves[one][3 * q + 7] -= 0.030 * hidden
    bars, prices = [], dict.fromkeys(moves, 50.0)
    for month, stamp in enumerate(MONTHS):
        whole = draw.normal(0.03)
        part = {name: draw.normal(0.025) for name in sorted(set(sectors.values()))}
        for one in moves:
            before = prices[one]
            change = whole + part[sectors[one]] + draw.normal(0.035) + moves[one][month]
            prices[one] = before * (1 + change)
            opened = to_grid(before * (1 + draw.normal(0.002)))
            bars.append(bar(one, stamp, to_grid(prices[one]), opens=opened))
    return History(tuple(records), tuple(bars), tuple(filed), tuple(corrected), sectors)


SEEN = history(808)


def told(seen: History) -> tuple[Any, ...]:
    """Every report the day it was filed, and every correction the day it was made."""

    rows = [(one, name, value, ended, when) for one, name, value, ended, when in
            sorted((*seen.filed, *seen.corrected), key=lambda row: row[4])]  # fmt: skip
    return known("accounts", rows)


def table(seen: History) -> tuple[Any, ...]:
    """The same as a database keeps it: one figure a quarter, the last, dated by the quarter."""

    last = {(one, name, ended): value for one, name, value, ended, _ in
            (*seen.filed, *seen.corrected)}  # fmt: skip
    rows = [(one, name, value, ended, ended) for (one, name, ended), value in last.items()]
    return known("accounts", sorted(rows, key=lambda row: row[4]))


@dataclass(frozen=True)
class Settings:
    """What a trial may set: how hard coefficients are pulled to nothing, and how many it holds."""

    penalty: float = 10.0
    each_side: int = 5
    neutral: bool = False


class Learns(KeepsState):
    """Each quarter, fits what followed earlier reports and trades on the latest ones.

    A sample is a company's figures as they were known on a decision, and its share's return until
    the next one: it is fitted on only once that next one is past.
    """

    KEEPS = ("figures", "fresh", "prices", "waiting", "rows", "labels", "coefficients", "chosen")

    def __init__(
        self, sectors: Mapping[str, str], settings: Settings | None = None, *, least: int = 8
    ) -> None:
        self.sectors, self.settings, self.least = sectors, settings or Settings(), least
        self.figures: dict[str, dict[str, float]] = {}
        self.fresh: dict[str, float] = {}
        self.prices: dict[str, float] = {}
        self.waiting: dict[str, tuple[float, list[float]]] = {}
        self.rows: list[list[float]] = []
        self.labels: list[float] = []
        self.coefficients: list[list[float]] = []
        self.chosen = 0

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        said, when = event.record, event.record.stamp.observed_at
        newest = self.fresh.get(said.subject, -math.inf)
        # A correction of an older quarter is history: it is not this quarter's figure.
        if when >= newest:
            if when > newest:
                self.figures[said.subject] = {}
            self.fresh[said.subject] = when
            self.figures[said.subject][said.metric] = float(said.value)
        return ()

    def _scores(self, at_price: Mapping[str, float]) -> dict[str, float] | None:
        """What the model expects of each, once it has seen enough quarters to have one."""

        names = sorted(self.figures)
        rows = {one: [self.figures[one][name] for name in FEATURES] for one in names}
        if self.waiting:
            then = {one: at_price[one] / price - 1 for one, (price, _) in self.waiting.items()}
            mean = math.fsum(then.values()) / len(then)
            self.rows += [row for _, row in self.waiting.values()]
            self.labels += [then[one] - mean for one in self.waiting]
        self.waiting = {one: (at_price[one], rows[one]) for one in names}
        self.chosen += 1
        if self.chosen <= self.least:
            return None
        model = RidgeRegression(self.settings.penalty, False, 1e8).fit(
            TrainingSet(
                FeatureMatrix(FEATURES, tuple(tuple(row) for row in self.rows)), tuple(self.labels)
            ),
            seed=8,
        )
        assert model.fitted is not None
        self.coefficients.append(list(model.fitted.coefficients))
        found = model.predict(FeatureMatrix(FEATURES, tuple(tuple(rows[one]) for one in names)))
        return dict(zip(names, found, strict=True))

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        """Decides at the end of the month in which the last company has reported."""

        if len(self.figures) < COMPANIES or len(set(self.fresh.values())) != 1:
            return ()
        quarter = next(iter(self.fresh.values()))
        if self.prices.get("quarter") == quarter:
            return ()
        self.prices["quarter"] = quarter
        prices = {one: float(context.market.price(one)) for one in self.figures}
        scores = self._scores(prices)
        if scores is None:
            return ()
        side = self.settings.each_side
        if self.settings.neutral:
            # Against its own sector, and as many of each sector bought as sold.
            groups = sorted(set(self.sectors.values()))
            buy, sell = [], []
            for group in groups:
                ranked = sorted((o for o in scores if self.sectors[o] == group),
                                key=lambda o: (-scores[o], o))  # fmt: skip
                part = side // len(groups)
                buy += ranked[:part]
                sell += ranked[-part:]
        else:
            ranked = sorted(scores, key=lambda o: (-scores[o], o))
            buy, sell = ranked[:side], ranked[-side:]
        sized = STAKE * 5 / D(len(buy))
        wanted = dict.fromkeys(buy, sized) | dict.fromkeys(sell, -sized)
        return [
            Intent(
                IDEA, one, (wanted.get(one, D(0)) / context.market.price(one)).quantize(D(1)),
                timestamp=event.timestamp, kind=IntentKind.TARGET_QUANTITY,
            )
            for one in sorted(scores)
            if one in wanted or context.holdings.quantity(one)
        ]  # fmt: skip


TOPICS = ("slices", "observations")
#: Five hundredths of a dollar lost on every share bought or sold, on prices near fifty.
SPREAD = ExecutionCostModel(
    FixedHalfSpread(D("0.05")), NoSlippage(), NoImpact(), FixedCommission(D(0)), NoFee(), NoTax()
)


def book_of(seen: History, said: Sequence[Any], **more: Any) -> Book:
    return Book(
        seen.records, seen.bars, timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(observations=said), **more,
    )  # fmt: skip


def sharpe(values: Sequence[Decimal]) -> tuple[list[float], float]:
    """The monthly returns of an account from its worth, and their mean over their deviation."""

    worths = [float(v) for v in values]
    returns = [b / a - 1 for a, b in pairwise(worths) if a != b]
    mean = math.fsum(returns) / len(returns)
    spread = math.sqrt(math.fsum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
    return returns, mean / spread


def judged(seen: History, said: Sequence[Any], settings: Settings | None = None,
           **more: Any) -> tuple[RunState, dict[str, Any]]:  # fmt: skip
    run = play(book_of(seen, said, **more), partial(Learns, seen.sectors, settings), *TOPICS)
    values = curve(run, seen.bars, *seen.records)
    assert values[-1] == run.pipeline.risk.current_nav
    returns, ratio = sharpe(values)
    made = {"earned, dollars": values[-1] - 1_000_000, "yearly Sharpe ratio": ratio * 12**0.5}
    return run, {**made, "monthly returns": returns}


@E.iteration(
    why="A table of accounts has one figure for each company and quarter, and a model wants just "
    "that.",
    changed="Seven years of accounts from the table: each figure as it stands today, dated by the "
    "quarter it is of. A ridge regression on earlier quarters chooses the next ones.",
    remains="Nobody had a quarter's figures on its last day, and three in ten were other figures "
    "when they came.",
)
def test_1_the_table_as_it_stands() -> Results:
    run, made = judged(SEEN, table(SEEN))
    made.pop("monthly returns")
    weights = instance(run, IDEA).coefficients[-1]
    return {"companies": COMPANIES, "quarters traded": QUARTERS - 8, **made,
            "weight on profit beyond cash": weights[0]}  # fmt: skip


@E.iteration(
    why="The table says what is known today. A report comes six weeks after its quarter, and a "
    "correction half a year after that; the price has moved on both by then.",
    changed="Each figure is told the day it was filed, and its correction the day it was made. "
    "What a fit sees of an earlier quarter is what was known when it was traded on.",
    remains="The book leans on whichever sector happens to look good.",
)
def test_2_each_figure_on_the_day_it_was_filed() -> Results:
    (_, seen_late), (run, made) = judged(SEEN, table(SEEN)), judged(SEEN, told(SEEN))
    learned = instance(run, IDEA)
    # What it fitted on, against what was filed: every sample is a figure as it was first said.
    first = {(c, n, ended): value for c, n, value, ended, _ in SEEN.filed}
    names = sorted({c for c, *_ in SEEN.filed})
    ended = sorted({when for *_, when, _ in SEEN.filed})
    for place, row in enumerate(learned.rows):
        quarter, company = ended[place // COMPANIES], names[place % COMPANIES]
        assert row == [float(str(first[company, name, quarter])) for name in FEATURES]
    fixed = {(c, when) for c, _, _, when, _ in SEEN.corrected}
    made.pop("monthly returns")
    return {
        "samples fitted on": len(learned.rows),
        "of them, corrected since": sum(
            (names[place % COMPANIES], ended[place // COMPANIES]) in fixed
            for place in range(len(learned.rows))
        ),
        **made,
        "earned by the table, dollars": seen_late["earned, dollars"],
        "weight on profit beyond cash": learned.coefficients[-1][0],
    }


@E.iteration(
    why="Ten shares chosen from thirty are as good as a bet on a sector, when one of three has had "
    "a good quarter.",
    changed="As many of each sector are bought as sold, by their rank within it, and every share "
    "costs half its spread to trade.",
    remains="Six of each side and a penalty of ten were not found; they were typed.",
)
def test_3_within_each_sector_and_at_a_cost() -> Results:
    found = {}
    for name, neutral in (("any", False), ("within sectors", True)):
        run, made = judged(SEEN, told(SEEN), Settings(each_side=6, neutral=neutral), costs=SPREAD)
        returns = made.pop("monthly returns")
        mean = math.fsum(returns) / len(returns)
        made["yearly volatility"] = (
            math.sqrt(math.fsum((r - mean) ** 2 for r in returns) / (len(returns) - 1)) * 12**0.5
        )
        traded = sum((f.quantity for f in run.pipeline.fills), D(0))
        found[name] = {**made, "spread paid, dollars": traded * D("0.05")}
    assert found["within sectors"]["yearly volatility"] < found["any"]["yearly volatility"]
    return found


# -- the settings, every trial of them counted --------------------------------

#: The last seven quarters are kept from every trial.
KEPT_BACK = MONTHS[-22]


def inputs_of(settings: Settings) -> Any:
    return alone(
        book_of(SEEN, told(SEEN), costs=SPREAD), partial(Learns, SEEN.sectors, settings), TOPICS
    )


def build(trial: TrialSpec) -> TrialInputs:
    made = inputs_of(trial.configuration)
    return TrialInputs(
        made.config, made.dataset, made.strategies(), made.contexts, made.schedule, ()
    )


RUNNERS = RunnerRegistry().register("accounts", build)


@functools.cache
def spec() -> ExperimentSpec:
    made = inputs_of(Settings())
    axes: dict[str, list[str | int | float | bool]] = {
        "penalty": [1.0, 300.0], "each_side": [3, 6, 12], "neutral": [True],
    }  # fmt: skip
    return ExperimentSpec(
        name="accounts", hypothesis=E.hypothesis, strategy="accounts@" + "08" * 32,
        configuration_type=Settings, space=candidate_space(generate_candidates("accounts", axes)),
        dataset=dataset_identity(made.dataset), schedule=made.schedule.binding,
        instruments=registry_digest(made.config.pipeline.instruments),
        execution=execution_assumptions(made.config.pipeline, made.config.fill_policy),
        capture=CaptureSpec(
            ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD",
                            Insolvency.TRUNCATE),
            trace=False,
        ),
        retention=RetentionPolicy(market_history=64, steps=64, audit_events=64, results=64),
        validation=FullSample(Lockbox(KEPT_BACK, None)), seed=8, parent_id=None,
        limits=TrialLimits(60.0),
    )  # fmt: skip


@functools.cache
def searched() -> tuple[TrialLedger, dict[str, tuple[TrialSpec, list[float], float]]]:
    """Every trial of the settings, by its label: its monthly returns and their Sharpe ratio."""

    ledger = TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))
    record = run_experiment(spec(), RUNNERS, "accounts", ledger, SequentialExecutor())
    assert record.counts.completed == record.counts.recorded == len(spec().trials())
    found = {}
    for trial in spec().trials():
        held = ledger.find(trial.trial_id)
        assert held is not None and held.series_id is not None
        returns = [r for r in ledger.series(held.series_id)[1] if r]
        mean = math.fsum(returns) / len(returns)
        spread = math.sqrt(math.fsum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
        found[trial.label] = (trial, returns, mean / spread)
    return ledger, found


@E.iteration(
    why="Try enough settings and one of them is good. How good is the best of six?",
    changed="Six settings, each a recorded trial that never sees the last seven quarters; the best "
    "is held to what the best of six worthless ones would show.",
    remains="The seven quarters nobody has looked at.",
)
def test_4_the_best_of_six_is_the_best_of_six() -> Results:
    _, found = searched()
    label, (_, returns, _) = max(found.items(), key=lambda item: item[1][2])
    ratios = [ratio for *_, ratio in found.values()]
    alone_ = probabilistic_sharpe_ratio(returns, 0.0)
    among = deflated_sharpe_ratio(returns, ratios, independent_trials=len(ratios))
    assert (
        among.expected_maximum > 0
        and among.inference.probabilistic_sharpe < alone_.probabilistic_sharpe
    )
    return {
        "trials recorded": len(found),
        "yearly Sharpe ratio of each": {name: ratio * 12**0.5
                                        for name, (_, _, ratio) in found.items()},
        "the best": label,
        "the best of six worthless ones would show": among.expected_maximum * 12**0.5,
        "chance it is better than nothing, looked at alone": alone_.probabilistic_sharpe,
        "chance it is better than the best of six worthless": among.inference.probabilistic_sharpe,
    }  # fmt: skip


@E.iteration(
    why="What was chosen has to work where nobody looked, once. And a model that finds something "
    "in accounts that say nothing has found itself.",
    changed="The last seven quarters are read once, for the chosen settings; its trial is run "
    "again to the same record; the same learner reads accounts that prices do not follow; and the "
    "run goes through every driver.",
    remains="Seven quarters of a simulated history: real accounts come with names and dates.",
)
def test_5_the_quarters_nobody_looked_at() -> Results:
    ledger, found = searched()
    label, (trial, _, _) = max(found.items(), key=lambda item: item[1][2])
    again = rerun_trial(spec(), RUNNERS, "accounts", ledger, trial.trial_id, SequentialExecutor())
    assert again.reproduced
    read = read_lockbox(spec(), RUNNERS, "accounts", ledger, trial)
    assert read.capture is not None
    late = [
        value
        for end, value in zip(read.capture.instants[1:], read.capture.returns, strict=True)
        if end >= KEPT_BACK
    ]
    try:
        read_lockbox(spec(), RUNNERS, "accounts", ledger, trial)
    except ExperimentError as refused:
        assert "A second read is a child experiment's" in str(refused)
    else:
        raise AssertionError("the quarters kept back were read twice")
    nothing = []
    for seed in (821, 823):
        seen = history(seed, drift=0.0)
        _, made = judged(seen, told(seen), trial.configuration, costs=SPREAD)
        nothing.append(made["yearly Sharpe ratio"])
    play_everywhere(
        book_of(SEEN, told(SEEN), costs=SPREAD),
        partial(Learns, SEEN.sectors, trial.configuration), *TOPICS,
    )  # fmt: skip
    return {
        "settings": label,
        "earned in the quarters kept back": math.prod(1 + value for value in late) - 1,
        "months kept back": len(late),
        "a second reading": "refused",
        "yearly Sharpe ratio where prices do not follow accounts": nothing,
    }
