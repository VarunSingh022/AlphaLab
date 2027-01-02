"""T45-05: one idea, from what somebody believes to a session at a venue.

The thirty-five experiments ask whether the engine can hold an idea. This one asks whether an
idea gets through it. One (``one_idea.py``) is written down before it is tested, searched on a
research cluster, stressed, and read once on what was kept from the search. It is approved on that
evidence by somebody other than whoever found it, and deployed; what then runs is read from the
deployment, and not from a notebook. It trades the last thirty days twice, off a socket: on paper,
and at a venue that trades its package as one order. The venue's line drops on the way, and the
process is restarted.

It was the first time a strategy written for a backtest was taken all the way, and it did not get
there: its packages were refused on the first day (V45-F100).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Iterator, Sequence
from dataclasses import replace
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Final

import pytest

from alphalab import lab
from alphalab.backtesting import BacktestEngine, MarketDataset, ScheduledFundingRate
from alphalab.backtesting.state import BacktestResult
from alphalab.broker.broker import BrokerEngine
from alphalab.broker.events import BrokerEvent, OrderCancelled, OrderSubmitted
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.lifecycle import VenueEvent
from alphalab.broker.order import BrokerOrderStatus
from alphalab.broker.package import BrokerPackage
from alphalab.broker.paper import PaperPackageBroker
from alphalab.broker.state import BrokerState
from alphalab.broker.validation import validate_order_submission
from alphalab.cloud_research import initialize_cluster
from alphalab.cluster_scheduler import assign_jobs_with_aging
from alphalab.core.enums import Side
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.data.time import BarStamp
from alphalab.execution.costs import FREE
from alphalab.experiment_tracking import complete_run, log_metrics, start_run
from alphalab.feature_store import (
    FeatureMetadata,
    FeatureStoreEngine,
    FeatureType,
    FeatureValue,
    FeatureValueType,
    value_as_of,
)
from alphalab.lifecycle import (
    LifecycleState,
    MetricThreshold,
    Tolerance,
    ValidationPolicy,
    approve_deployment,
    compare_expected_paper_live,
    deploy_strategy_version,
    evidence_from_experiment,
    observations_from_backtest,
    promote_strategy_version,
    record_evidence,
    register_strategy,
    run_plan,
)
from alphalab.lifecycle.comparison import (
    AlignmentKey,
    ComparisonMetric,
    ComparisonSource,
    RunObservations,
)
from alphalab.lifecycle.exceptions import LifecycleTransitionError
from alphalab.lifecycle.execution import RunPlan
from alphalab.lifecycle.experiments import (
    ClusterExecutor,
    ExperimentError,
    SequentialExecutor,
    TrialSpec,
)
from alphalab.lifecycle.governance import (
    LIFECYCLE_PERMISSIONS,
    Governance,
    StaticPermissions,
)
from alphalab.lifecycle.stress import StressFamily, scenario_experiment
from alphalab.market.normalization import NormalizationPolicy
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.market.source import OrderingGuarantee
from alphalab.market.stream import StreamConfig, StreamingSource
from alphalab.persistence import deserialize, serialize
from alphalab.research.selection import SelectionMeasure, Trim
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.inputs import InputCursor
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.session import TradingSession
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.scenario import LiquidityDrought, PriceGap, StressScenario
from alphalab.strategy import StrategyDefinition, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.experiments import one_idea as idea
from tests.experiments.experiment import Results, Together
from tests.integration.stream_server import StreamScript, quote, run_stream

D = Decimal
CONTEXTS: Final = context_factory(FixedClock(0.0), DiscardingLogger())
#: The last thirty days: what was kept from the search.
KEPT: Final = tuple(each for each in idea.QUOTES if each.timestamp >= idea.HELD)
NAMES: Final = {record.asset_id: record.aliases[idea.WIRE] for record in idea.RECORDS}


# --------------------------------------------------------------------------- #
# The venue
# --------------------------------------------------------------------------- #


class Exchange(PaperPackageBroker):
    """A venue that trades packages in a book of their own, and answers when it next quotes.

    It matches by its own arithmetic and knows nothing of AlphaLab's: one package costs the
    perpetual at what is asked for it less the month at what is bid for it, a tenth of a coin each,
    and is traded when that is the limit or less. What arrives waits for the next quotes.
    """

    def __init__(self) -> None:
        super().__init__(FREE)  # what it charges is its own arithmetic, below
        self.working: list[BrokerPackage] = []
        self.said: list[VenueEvent] = []
        self.took: list[tuple[float, int, str]] = []
        self.told: list[VenueEvent] = []
        self.sides: dict[str, int] = {}
        self.trades = 0

    def submit_package(
        self, state: BrokerState, package: BrokerPackage, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        self.working.append(package)
        self.took.append((timestamp, int(package.units), str(package.limit)))
        events: list[BrokerEvent] = []
        for leg in package.legs:
            validate_order_submission(state, leg)
            self.sides[leg.broker_order_id] = 1 if leg.side is Side.BUY else -1
            sent = replace(leg, status=BrokerOrderStatus.SUBMITTED, updated_at=timestamp)
            state = replace(state, orders=state.orders.set(leg.broker_order_id, sent))
            events.append(
                OrderSubmitted(
                    f"SENT-{leg.broker_order_id}", timestamp, leg.broker_order_id, leg.oms_order_id
                )
            )
        return state, tuple(events)

    def cancel_order(
        self, state: BrokerState, broker_order_id: str, timestamp: float
    ) -> tuple[BrokerState, tuple[BrokerEvent, ...]]:
        """The package goes at the first of its legs, and each leg is told of."""

        for package in self.working:
            if any(leg.broker_order_id == broker_order_id for leg in package.legs):
                self.working.remove(package)
                self.said += [
                    VenueEvent(Kind.ORDER_CANCELLED, timestamp, leg.broker_order_id)
                    for leg in package.legs
                ]
                break
        return state, (OrderCancelled(f"CXL-{broker_order_id}", timestamp, broker_order_id),)

    def quoted(self, book: dict[str, Quote], at: float) -> None:
        """What of its working packages these quotes trade."""

        for package in tuple(self.working):
            legs = package.legs
            if any(leg.symbol not in book or book[leg.symbol].timestamp != at for leg in legs):
                continue
            prices = [
                book[leg.symbol].ask if leg.side is Side.BUY else book[leg.symbol].bid
                for leg in legs
            ]
            one = sum(
                (r * idea.SIZE * price for r, price in zip(package.ratios, prices, strict=True)),
                D(0),
            )
            limit = package.limit
            if limit is not None and (one > limit if package.units > 0 else one < limit):
                continue
            self.working.remove(package)
            for leg, price in zip(legs, prices, strict=True):
                self.trades += 1
                fee = leg.quantity * idea.SIZE * price * idea.RULES.fees.taker_bps / D(10_000)
                fill = BrokerExecution(
                    f"T{self.trades}", leg.broker_order_id, leg.symbol, leg.quantity, price,
                    fee.quantize(D("0.01")), at,
                )  # fmt: skip
                self.said.append(
                    VenueEvent(Kind.ORDER_FILLED, at, leg.broker_order_id, execution=fill)
                )

    def heard(self) -> list[VenueEvent]:
        said, self.said = self.said, []
        self.told += said
        return said


# --------------------------------------------------------------------------- #
# What is run, of what was deployed
# --------------------------------------------------------------------------- #


def _started(strategy: idea.Carry, at: float) -> RuntimeState:
    return start_strategy(
        create_runtime(), idea.SID, strategy, config={}, subscriptions=idea.TOPICS, at=at
    )


def _from(at: float) -> RunConfig:
    return replace(idea.configured(at - 1.0), compile_analytics=False)


def _tested(strategy: idea.Carry) -> RunState:
    """What a backtest of the days kept from the search makes of it, started flat on the first."""

    kept = MarketDataset.of("KEPT", KEPT)
    return BacktestEngine.run(
        _from(idea.HELD), kept, _started(strategy, idea.HELD - 1.0), CONTEXTS,
        schedule=idea.SCHEDULE,
    ).run  # fmt: skip


def _messages() -> list[dict[str, Any]]:
    return [
        quote(NAMES[each.asset_id], n, str(each.bid), str(each.ask), each.timestamp)
        for n, each in enumerate(KEPT, 1)
    ]


def _source(url: str) -> StreamingSource:
    return StreamingSource(
        "THE-WIRE",
        StreamConfig(
            url=url,
            symbols=sorted(NAMES.values()),
            policy=NormalizationPolicy(
                bar_stamp=BarStamp.INTERVAL_END, provider=idea.WIRE, identity=idea.REGISTRY,
                venue=idea.VENUE, currency="USD",
            ),
            liveness_timeout_seconds=5.0, reconnect_backoff_seconds=0.01, max_reconnects=2,
        ),
    )  # fmt: skip


def _streamed(source: StreamingSource) -> Iterator[MarketRecord]:
    """Every record the wire has for these days, and then the line is closed."""

    guard = threading.Timer(60.0, source.stop)
    guard.start()
    try:
        for n, record in enumerate(source.records(), 1):
            yield record
            if n == len(KEPT):
                return
    finally:
        guard.cancel()
        source.stop()


class _Wire:
    """The stream as a run takes a source, ended after the last of these days."""

    def __init__(self, source: StreamingSource) -> None:
        self.source_id, self.ordering = source.source_id, source.ordering
        self.records = lambda: _streamed(source)


def _on_paper(strategy: idea.Carry) -> RunState:
    config = replace(
        _from(idea.HELD), mode=ExecutionMode.PAPER, ordering=OrderingGuarantee.UNORDERED
    )
    with run_stream(StreamScript(messages=_messages())) as (url, _, _):
        return TradingSession.run(
            config,
            _Wire(_source(url)), _started(strategy, idea.HELD - 1.0), CONTEXTS,
            schedule=idea.SCHEDULE,
        )  # fmt: skip


def _again(state: LiveRunState, strategy: idea.Carry) -> tuple[LiveRunState, idea.Carry]:
    """The session through text and back, its strategy built afresh: a process that restarted."""

    fresh = idea.Carry(idea.Settings(strategy.worth))
    pipeline = state.run.config.pipeline
    objects = RunObjects(
        RuntimeObjects(
            pipeline.sizing_model, pipeline.simulator, {idea.SID: fresh}, pipeline.instruments,
            venues=pipeline.venues,
        ),
        state.run.config.fill_policy,
    )  # fmt: skip
    return restore(from_primitives(deserialize(serialize(capture(state)))), objects), fresh


def _live(strategy: idea.Carry, *, down: Sequence[int] = (), restarts: Sequence[int] = ()) -> Any:
    """A session at the venue over the same days, its line dropped and the process restarted."""

    here, venue = _from(idea.HELD), Exchange()
    config = replace(
        here, mode=ExecutionMode.LIVE, seed=None, ordering=OrderingGuarantee.UNORDERED,
        pipeline=replace(here.pipeline, routing=ExecutionRouting.EXTERNAL),
    )  # fmt: skip
    state = LiveSession.initialize(
        config, _started(strategy, idea.HELD - 1.0),
        BrokerEngine.initialize(idea.VENUE, idea.CASH, "USD"),
        RoutingConfig(venue=idea.VENUE, currency="USD"),
    )  # fmt: skip
    state, _ = LiveSession.connect(state, venue, idea.HELD - 1.0)
    cursor: InputCursor = LiveSession.inputs_for(state, idea.SCHEDULE)
    book: dict[str, Quote] = {}
    instants = sorted({each.timestamp for each in KEPT})
    with run_stream(StreamScript(messages=_messages())) as (url, _, _):
        for record in _streamed(_source(url)):
            at = record.timestamp
            if at not in {each.timestamp for each in book.values()}:  # a new instant begins
                while (wakes := state.run.pipeline.execution.wakes) and wakes[0].at < at:
                    state, _, _ = LiveSession.wake_due(state, venue, CONTEXTS, wakes[0].at)
            state, step = LiveSession.advance(
                state, record, CONTEXTS, venue, reports=venue.heard(), inputs=cursor
            )
            assert not step.breaks and not any(each.is_break for each in step.heard)
            assert step.inputs is not None
            cursor = step.inputs
            shown = record.payload
            assert isinstance(shown, Quote)
            book[shown.asset_id] = shown
            quoted = [each for each in KEPT if each.timestamp == at]
            if sum(each.timestamp == at for each in book.values()) < len(quoted):
                continue
            # The instant is whole: the venue trades what it will, and the strategy decides.
            venue.quoted(book, at)
            state, _ = LiveSession.apply_venue_events(state, venue.heard())
            state, _, _ = LiveSession.deliver_order_news(state, venue, CONTEXTS, at)
            n = instants.index(at)
            if n in down:
                state, _ = LiveSession.disconnect(state, venue, "the line dropped", at)
            state, _, _ = LiveSession.close_slice(state, venue, CONTEXTS, at)
            if n in restarts:
                state, strategy = _again(state, strategy)
                cursor = LiveSession.inputs_for(state, idea.SCHEDULE)
            if n in down:
                state, _ = LiveSession.connect(state, venue, at + 30.0)
                state, _, _ = LiveSession.route_working_orders(state, venue, at + 30.0)
    return state, venue, strategy


# --------------------------------------------------------------------------- #
# What it took to get there
# --------------------------------------------------------------------------- #

#: Whoever found it may not let it out: the venue takes somebody else's word as well.
PEOPLE: Final = StaticPermissions(
    {"found it": LIFECYCLE_PERMISSIONS, "risk": LIFECYCLE_PERMISSIONS}
)
FOUND, RISK = (Governance(PEOPLE, who, frozenset({idea.VENUE})) for who in ("found it", "risk"))
POLICY: Final = ValidationPolicy(
    "a search that says how large it was", (MetricThreshold("experiment.pbo", maximum=0.5),)
)
_SHOCK: Final = idea.START + 40 * idea.DAY
_EVERY: Final = tuple(record.asset_id for record in idea.RECORDS)
_MONTHS: Final = tuple(record.asset_id for record in idea.MONTHS.values())
#: What the search never saw, each put into the market it was made in.
SHOCKS: Final = StressFamily(
    "what it has not seen",
    (
        StressScenario("as it was", ()),
        StressScenario(
            "the coin falls a fifth", tuple(PriceGap(each, _SHOCK, D("-0.2")) for each in _EVERY)
        ),
        StressScenario(
            "the months rise a tenth, and the coin does not",
            tuple(PriceGap(each, _SHOCK, D("0.1")) for each in _MONTHS),
        ),
        StressScenario(
            "a fortnight of spreads forty times as wide",
            tuple(
                LiquidityDrought(each, _SHOCK, _SHOCK + 14 * idea.DAY, D(40), D("0.05"))
                for each in _EVERY
            ),
        ),
    ),
)


def _known(upto: RunState, strategy: idea.Carry) -> int:
    """Every reading the strategy made is the one on file as of then; how many there are.

    Written by the desk from the quotes alone, in the order they came, each at its own instant.
    """

    store = FeatureStoreEngine.register_feature(
        FeatureStoreEngine.initialize("the desk"),
        FeatureMetadata(
            "over", "What a month is over the perpetual, a year", 1, FeatureType.DERIVED,
            FeatureValueType.FLOAT, "the desk", "future / perpetual - 1, times a year over what "
            "is left of it", created_at=idea.START,
        ),
        idea.START,
    )  # fmt: skip
    last: dict[str, Quote] = {}
    for each in idea.QUOTES:
        last[each.asset_id] = each
        perpetual = last[idea.PERPETUAL.asset_id]
        if each.asset_id == idea.PERPETUAL.asset_id:
            continue
        ends = next(r.last_trade_at for r in idea.RECORDS if r.asset_id == each.asset_id)
        assert ends is not None and perpetual.timestamp == each.timestamp
        mids = [(q.bid + q.ask) / 2 for q in (each, perpetual)]
        is_over = idea.over(mids[0], mids[1], ends - each.timestamp)
        store, _ = FeatureStoreEngine.write_value(
            store, FeatureValue("over", 1, each.asset_id, is_over, each.timestamp), each.timestamp
        )
    for at, read in strategy.seen.items():
        month = idea.front(float(at)).asset_id
        on_file = value_as_of(store, "over", 1, month, float(at))
        before = value_as_of(store, "over", 1, month, float(at) - 1.0)
        assert on_file is not None and on_file.value == read
        assert before is None or before.timestamp < float(at) - 1.0
    assert upto.strategy_failures == ()
    return len(strategy.seen)


def _searched() -> tuple[lab.Session, lab.Experiment, Any, Any]:
    """The search on a cluster of two, placed by age, and the same record as one made here."""

    here = idea.opened()
    search = idea.experiment(here)
    cluster = ClusterExecutor(
        "tests.experiments.one_idea:DEFINITION",
        initialize_cluster("DESK", num_workers=2, capacity_per_worker=2, timestamp=idea.START),
        assign=assign_jobs_with_aging,
    )
    record = lab.run(here, search, executor=cluster)
    alone = idea.opened()
    beside = lab.run(alone, idea.experiment(alone), executor=SequentialExecutor())
    assert record.experiment_record_id == beside.experiment_record_id
    assessed = lab.assess(
        here, search, record, path=None, blocks=6, measure=SelectionMeasure.SHARPE_RATIO,
        trim=Trim.OLDEST, benchmark=0.0, replications=400, mean_block_length=6.0, seed=2026,
        effective_trials=None,
    )  # fmt: skip
    return here, search, record, assessed


def _growth(here: lab.Session, trial_id: str) -> float:
    """What the trial made of its account, from the returns the ledger holds."""

    kept = here.ledger.find(trial_id)
    assert kept is not None and kept.series_id is not None
    return math.prod(1.0 + each for each in here.ledger.series(kept.series_id)[1]) - 1.0


def _stressed(here: lab.Session, search: lab.Experiment, chosen: TrialSpec) -> dict[str, float]:
    """The one chosen in each of the markets the search never saw, by what it made."""

    family = lab.stress(here, search, family=SHOCKS, executor=SequentialExecutor())
    assert [each.completed for each in family.scenarios] == [len(search.spec.trials())] * 4
    made: dict[str, float] = {}
    for scenario in SHOCKS.scenarios:
        child, _, _ = scenario_experiment(search.spec, scenario, search.data, search.schedule)
        (same,) = (t for t in child.trials() if t.configuration == chosen.configuration)
        made[scenario.name] = _growth(here, same.trial_id)
    return made


def _let_out(search: lab.Experiment, record: Any, assessed: Any, chosen: TrialSpec) -> RunPlan:
    """Approved on the search's own evidence, by somebody else, and deployed: what is to be run."""

    at = idea.HELD
    tracker, run_id = start_run(
        LifecycleState().experiments, "coin-carry", {"trials": len(search.spec.trials())}, at
    )
    tracker = log_metrics(tracker, run_id, {"pbo": float(assessed.overfitting.probability)})
    state = replace(LifecycleState(), experiments=complete_run(tracker, run_id, at))
    definition = StrategyDefinition(
        idea.SID, "Coin carry", "1", "the desk", search.spec.hypothesis,
        parameters={"worth": chosen.configuration.worth},
    )  # fmt: skip
    state, ref = register_strategy(state, "coin-carry", definition, at, run_id=run_id)
    evidence = evidence_from_experiment(search.spec, record, assessed, str(ref), at)
    state = record_evidence(state, evidence)
    here = (ref.name, ref.version)
    state = promote_strategy_version(state, FOUND, *here, POLICY, evidence.evidence_id, at)
    with pytest.raises(LifecycleTransitionError, match="approv"):
        deploy_strategy_version(state, FOUND, *here, idea.VENUE, at)
    state = approve_deployment(state, RISK, *here, idea.VENUE, at, note="within its limits")
    state, _ = deploy_strategy_version(state, FOUND, *here, idea.VENUE, at)
    plan = run_plan(state, idea.VENUE)
    assert plan.evidence == evidence and plan.deployed_by == FOUND.actor_id
    return plan


def _by_hand(venue: Exchange) -> Decimal:
    """What the venue's own tickets and the funding come to, by arithmetic none of AlphaLab's."""

    made, held, mark = D(0), D(0), D(0)
    tickets = [each.execution for each in venue.told if each.execution is not None]
    happened: list[tuple[float, int, Quote | ScheduledFundingRate | BrokerExecution]] = [
        *((each.at, 0, each) for each in idea.FUNDING if each.at >= idea.HELD),
        *((each.timestamp, 1, each) for each in tickets),
        *((q.timestamp, 2, q) for q in KEPT if q.asset_id == idea.PERPETUAL.asset_id),
    ]
    for _, _, each in sorted(happened, key=lambda one: one[:2]):
        if isinstance(each, ScheduledFundingRate):
            made -= (held * idea.SIZE * mark * each.rate).quantize(D("0.01"), ROUND_HALF_EVEN)
        elif isinstance(each, Quote):
            mark = (each.bid + each.ask) / 2
        else:
            side = venue.sides[each.broker_order_id]
            made -= side * each.fill_quantity * each.fill_price * idea.SIZE + each.commission
            if each.symbol == idea.PERPETUAL.asset_id:
                held += side * each.fill_quantity
    assert held == 0, "nothing is held at the end, so what was made is all in the cash"
    return made


#: What the three runs are held to, to the cent: each trade, each fill and what was made.
EXACTLY: Final = (
    ComparisonMetric.TRADE_QUANTITY, ComparisonMetric.TRADE_PRICE, ComparisonMetric.FILL_QUANTITY,
    ComparisonMetric.FILL_PRICE, ComparisonMetric.REALIZED_PNL,
)  # fmt: skip

ALL_THE_WAY = Together(
    5,
    "One idea, from a hypothesis to a live session",
    strategies=("one that holds a coin's perpetual and is short its dated future",),
    shares="No account but its own. What is shared is one strategy and one configuration, by a "
    "search, a stress, a paper session and a session at a venue.",
    question="An idea is written down, searched on a cluster, stressed, read once on what was "
    "kept back, approved by somebody else and deployed. Does what then runs at a venue, over a "
    "socket, with the line dropping and the process restarted, do what the backtest did?",
    data="Made up: a coin every eight hours for ninety days, three months of it, the funding, and "
    "a venue that trades the two legs as one order.",
    limitations="The venue is a stand-in on this machine: it matches by its own arithmetic and "
    "says what it did in AlphaLab's terms. No commercial venue was reached, and a real one fills "
    "when it will, not at the next quotes.",
)  # fmt: skip


@ALL_THE_WAY.checked(
    found=("V45-F99", "V45-F100", "V45-F101", "V45-F102", "V45-F103", "V45-F104", "V45-F105")
)
def test_5_one_idea_all_the_way() -> Results:
    here, search, record, assessed = _searched()
    (chosen,) = (t for t in search.spec.trials() if t.label == assessed.selected)
    made = {t.label: _growth(here, t.trial_id) for t in search.spec.trials()}
    stressed = _stressed(here, search, chosen)
    assert stressed["as it was"] == made[chosen.label]

    written = lab.export(
        here, search, record, assessment=assessed, form=lab.ExportForm.MARKDOWN, at=idea.HELD
    ).text  # what whoever approves it is given to read
    assert here.hypothesis in written and chosen.label in written

    lab.lockbox(here, search, trial=chosen)
    with pytest.raises(ExperimentError, match="lockbox"):
        lab.lockbox(here, search, trial=chosen)  # read once

    plan = _let_out(search, record, assessed, chosen)
    worth = plan.version.definition.parameters["worth"]
    assert isinstance(worth, float)

    def strategy() -> idea.Carry:
        return idea.Carry(idea.Settings(worth))  # of what was deployed, and not of a notebook

    first, second, third = strategy(), strategy(), strategy()
    tested, paper = _tested(first), _on_paper(second)
    down, restarts = range(0, 91, 3), range(0, 91, 2)
    session, venue, third = _live(third, down=down, restarts=restarts)
    live = session.run
    readings = _known(tested, first)
    assert first.seen == second.seen == third.seen

    def made_by(run: RunState, source: ComparisonSource) -> RunObservations:
        return observations_from_backtest(BacktestResult(run), source, AlignmentKey.ASSET_AND_TIME)

    compared = compare_expected_paper_live(
        made_by(tested, ComparisonSource.EXPECTED),
        made_by(paper, ComparisonSource.PAPER),
        made_by(live, ComparisonSource.LIVE),
        dict.fromkeys(EXACTLY, Tolerance(absolute=D(0))),
    )
    judged = [e for pair in compared.pairs for e in pair.entries if e.metric in EXACTLY]
    assert len(judged) == 3 * (4 * len(tested.pipeline.fills) + 1)
    assert all(each.is_matched for each in judged)

    def cash(run: RunState) -> Decimal:
        return run.pipeline.portfolio.cash.balances["USD"]

    assert cash(tested) == cash(paper) == cash(live) == idea.CASH + _by_hand(venue)
    return {
        "the search": {
            "made by each, %": {label: 100 * each for label, each in made.items()},
            "one record, on two machines of a cluster or here": record.counts.completed,
            "chosen": chosen.label,
            "probability that it is overfitted": float(assessed.overfitting.probability),
            "reality check": float(assessed.reality_check.p_value),
        },
        "the chosen one in markets it never saw, %": {k: 100 * v for k, v in stressed.items()},
        "readings on file as of when they were read": readings,
        "the thirty days kept back, from what was deployed": {
            "fills": {
                "tested": len(tested.pipeline.fills), "on paper": len(paper.pipeline.fills),
                "at the venue": len(live.pipeline.fills),
            },
            "cash at the end": {
                "tested": cash(tested), "on paper": cash(paper), "at the venue": cash(live),
            },
            "the venue's tickets and the funding, by hand": idea.CASH + _by_hand(venue),
            "packages sent": len(venue.took),
            "the line dropped": len(down), "restarted": len(restarts),
        },
    }  # fmt: skip
