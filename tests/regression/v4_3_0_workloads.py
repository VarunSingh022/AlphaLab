"""The workloads behind the v4.3.0 golden payloads, defined once (plan WS-01, M13).

``docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py`` runs each workload
here, pauses it, and freezes the payload -- with the ``result_id`` of the same
workload run uninterrupted -- under ``tests/fixtures/snapshots/v4.3.0``.
``test_schema_upgrades_v4_3_0.py`` gives each frozen payload back to the same
workload, resumes it with this build and holds the result to that
``result_id``. One definition serves both.

The set is v4.2.1's -- every workload ``v4_2_1_workloads`` froze, written again
as 4.3.0 writes it -- and, for what 4.3.0 writes that 4.2.1 never did, one
workload each:

* the pipeline's version 9 (ADR-0060, ADR-0061): a package under next-open
  fills, a resting remainder, latency priced after the order's way to the
  market, and declared venues with a router;
* a retention policy that keeps the equity curve (ADR-0055);
* controls a venue announces during the run (FUT-044);
* an FX forward and a non-deliverable forward (ADR-0067);
* a registry carrying a historical universe (ADR-0059);
* a checkpoint chain bound to its schedule (checkpoint schema 3, ADR-0053),
  and a run's provenance (run provenance schema 1), filed as evidence.

Every workload is one the repository already runs, from the test or example
named in its ``origin``; where the run there is made inside a helper, its
configuration is repeated here line for line, and the helper is named. A change
to one of them changes what it replays, and the restore then refuses the
payload. The answer is to keep the v4.3.0 workload, never to regenerate a
fixture.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from types import ModuleType
from typing import Any

from alphalab.backtesting import BacktestResult, RunSchedule
from alphalab.execution.policy import FillTiming
from alphalab.runtime.run_snapshot import RunObjects
from tests.regression import v4_2_1_workloads as earlier
from tests.regression.v4_2_1_workloads import SOURCE, FrozenReplay, Inputs

D = Decimal


def module(relative: str) -> ModuleType:
    """A module of :data:`SOURCE` by its path, loaded once under a name of its own."""

    name = "v4_3_0_" + relative.replace("/", "_").removesuffix(".py").lstrip("_")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SOURCE / relative)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


# --------------------------------------------------------------------------- #
# The pipeline's version 9 (ADR-0060, ADR-0061)
# --------------------------------------------------------------------------- #


def _package_next_open() -> Inputs:
    """``test_package_intents.test_the_fill_timing_applies_to_the_package[NEXT_OPEN]``."""

    from tests.integration import test_package_intents as packages
    from tests.integration.harness import context_factory

    return Inputs(
        packages._config(FillTiming.NEXT_OPEN),
        packages._data(packages.QUOTED),
        lambda: packages._strategies(packages.Pair()),
        context_factory,
        lambda: {packages.S: packages.Pair()},
    )


def _package_remainder() -> Inputs:
    """``test_package_intents.test_under_a_resting_remainder_the_package_keeps_its_turns``."""

    from alphalab.execution.policy import LiquidityCappedFill, RestRemainder
    from tests.integration import test_package_intents as packages
    from tests.integration.harness import context_factory

    config = packages._config(FillTiming.SAME_EVENT, fill_policy=LiquidityCappedFill(D("1")))
    config = replace(config, pipeline=replace(config.pipeline, remainder=RestRemainder(events=1)))
    return Inputs(
        config,
        packages._data(packages.THIN_B),
        lambda: packages._strategies(packages.Pair()),
        context_factory,
        lambda: {packages.S: packages.Pair()},
    )


def _latency() -> Inputs:
    """``test_latency_pricing._reopening(1.5)``: an order ready inside a halt, priced after it."""

    from alphalab.execution.latency import ConstantLatency
    from alphalab.execution.policy import LatencyPricing
    from alphalab.execution.simulator import ExecutionSimulator
    from tests.integration import test_reopening_auctions as reopening
    from tests.integration import test_trading_controls as controls
    from tests.integration.harness import context_factory, running_strategy_state

    base = controls.config(
        reopening.ACME,
        controls=reopening.halt(),
        simulator=ExecutionSimulator(latency_model=ConstantLatency(1.5)),
    )
    config = replace(
        base,
        pipeline=replace(
            base.pipeline,
            fill_timing=FillTiming.NEXT_EVENT,
            latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
        ),
    )
    return Inputs(
        config,
        reopening.bars(reopening.BARS_AFTER),
        lambda: running_strategy_state("S", reopening.OnBars(reopening.IN_THE_HALT)),
        context_factory,
        lambda: {"S": reopening.OnBars(reopening.IN_THE_HALT)},
        schedule=RunSchedule.of(),
    )


@dataclass(frozen=True)
class RoutedInputs(Inputs):
    """Inputs whose restore is also given the run's declared venues and router (ADR-0061).

    A restored run continues with the venues it was captured with, and the host
    supplies them as it supplies the strategies -- built afresh, held by the
    restore to what the snapshot recorded of each.
    """

    def objects(self) -> RunObjects:
        objects = super().objects()
        pipeline = self.config.pipeline
        return replace(
            objects,
            pipeline=replace(objects.pipeline, venues=pipeline.venues, router=pipeline.router),
        )


#: Example 82's third part: a thousand shares to each venue, by name.
_ROUTED = ((D("1000"), "ALPHA"), (D("1000"), "BETA"))


def _venues() -> Inputs:
    """Example 82's ``two_venues``: two declared venues and a router, one run (GR-4)."""

    from alphalab.common.order_terms import OrderTerms

    venues = module("examples/82_research_execution_across_venues.py")
    orders = tuple((quantity, OrderTerms(venue=name)) for quantity, name in _ROUTED)
    return RoutedInputs(
        venues.run_config(venues.VENUES["routed"]),
        venues.dataset(),
        lambda: venues.running(orders),
        venues.CONTEXTS,
        lambda: {venues.STRATEGY_ID: venues.Buyer(orders)},
    )


# --------------------------------------------------------------------------- #
# What a run keeps, and what it is told
# --------------------------------------------------------------------------- #


def _keep_equity() -> Inputs:
    """v4.1's replay workload, keeping its whole equity curve (ADR-0055)."""

    from alphalab.runtime.retention import RetentionPolicy

    inputs = earlier.FROZEN_REPLAYS[0].inputs()
    pipeline = replace(inputs.config.pipeline, retention=RetentionPolicy(keep_equity=True))
    return replace(inputs, config=replace(inputs.config, pipeline=pipeline))


def _delivered_controls() -> Inputs:
    """``test_live_controls.test_delivered_controls_resume_to_one_result_from_every_pause``."""

    from tests.integration import test_live_controls as live
    from tests.integration import test_trading_controls as controls
    from tests.integration.harness import context_factory, running_strategy_state

    script = {(3.0, live.ID): (controls.buy(3.0),), (4.0, live.ID): (controls.buy(4.0),)}
    return Inputs(
        controls.config(live.ACME),
        controls.data(live.MIDS),
        lambda: running_strategy_state("S", controls.Script(script)),
        context_factory,
        lambda: {"S": controls.Script(script)},
        schedule=RunSchedule.of(
            controls=(
                live.delivered(live.halt(None), 3.5),
                live.delivered(live.halt(5.5), 4.5, "2"),
                live.delivered(live.BAND, 4.6, notice="B-1"),
            )
        ),
    )


# --------------------------------------------------------------------------- #
# Currencies, and a universe as it was
# --------------------------------------------------------------------------- #


def _fx_roll() -> Inputs:
    """``test_fx_booking.rolled()``: a forward bought, pending to value, then rolled as a swap.

    The carry book of example 84 keeps its open forwards in the strategy's own
    memory, which no snapshot carries, so a paused run of it cannot resume as
    it ran; this strategy decides by the instant alone.
    """

    from alphalab.backtesting import MarketDataset
    from alphalab.execution.commission import FixedCommission
    from alphalab.execution.simulator import ExecutionSimulator
    from alphalab.portfolio.fx import FxRate
    from tests.integration import test_fx_booking as fx
    from tests.integration.harness import (
        backtest_config,
        context_factory,
        permissive_risk_limits,
        quote,
        registry_of,
        running_strategy_state,
    )

    base = backtest_config(
        "S",
        starting_cash=fx.CASH,
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("25.00"))),
        risk_limits=permissive_risk_limits(D("10000000")),
    )
    budget = replace(
        base.pipeline.budget.in_currency("USD"),
        global_capital=D("5000000"),
        maximum_exposure=D("50000000"),
        strategy_budgets={"S": D("5000000")},
    )
    pipeline = replace(
        base.pipeline,
        budget=budget,
        instruments=registry_of(fx.SPOT, fx.FORWARD),
        calendars=fx.CALENDARS,
        also_settles=frozenset({"EUR"}),
    )
    quotes = [
        quote(fx.FORWARD.asset_id, fx.WED, D("1.0912")),
        quote(fx.SPOT.asset_id, fx.FRI, D("1.1000")),
        quote(fx.FORWARD.asset_id, fx.FRI, D("1.1040")),
    ]
    return Inputs(
        replace(base, pipeline=pipeline),
        MarketDataset.of("ROLL", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id))),
        lambda: running_strategy_state("S", fx.Roller(fx.NEAR_FAR)),
        context_factory,
        lambda: {"S": fx.Roller(fx.NEAR_FAR)},
        schedule=RunSchedule.of(rates=[FxRate("EUR", "USD", D("1.0900"), fx.WED, "test")]),
    )


def _ndf() -> Inputs:
    """``test_ndf_settlement.run`` with its fixing: an NDF dealt, fixed and settled."""

    from alphalab.backtesting import MarketDataset
    from alphalab.backtesting.schedule import Funding, ScheduledFixing
    from alphalab.execution.commission import FixedCommission
    from alphalab.execution.simulator import ExecutionSimulator
    from alphalab.market.quote import Quote
    from alphalab.portfolio.fx import FxRate
    from tests.integration import test_ndf_settlement as ndf
    from tests.integration.harness import (
        backtest_config,
        context_factory,
        permissive_risk_limits,
        quote,
        registry_of,
        running_strategy_state,
    )

    base = backtest_config(
        "S",
        starting_cash=ndf.CASH,
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("500"))),
        risk_limits=permissive_risk_limits(D("10000000")),
    )
    pipeline = replace(
        base.pipeline,
        budget=base.pipeline.budget.in_currency("USD"),
        instruments=registry_of(ndf.NDF),
        calendars=ndf.CALENDARS,
        also_settles=frozenset({"INR"}),
    )
    marks = [(ndf.WED, "83.50"), (ndf.utc(5, 8, 13), "84.00"), (ndf.AFTER, "84.10")]
    records: list[Quote] = [quote(ndf.NDF.asset_id, at, D(mid)) for at, mid in marks]
    return Inputs(
        replace(base, pipeline=pipeline),
        MarketDataset.of("NDF", records),
        lambda: running_strategy_state("S", ndf.Buyer()),
        context_factory,
        lambda: {"S": ndf.Buyer()},
        schedule=RunSchedule.of(
            rates=[FxRate("INR", "USD", D("0.012"), 1.0, "test")],
            fundings=[Funding(D("100000"), "INR", 1.5)],
            fixings=[ScheduledFixing(ndf.NDF.asset_id, ndf.THE_FIXING, ndf.FIXING_AT)],
        ),
    )


def _universe() -> Inputs:
    """``test_survivorship_is_caught._run(_PointInTime())``: members as they were known."""

    from tests.integration import test_survivorship_is_caught as survivorship
    from tests.integration.harness import backtest_config, context_factory

    config = backtest_config(survivorship.STRATEGY_ID)
    config = replace(
        config, pipeline=replace(config.pipeline, instruments=survivorship._registry())
    )
    return Inputs(
        config,
        survivorship._dataset(),
        lambda: survivorship._running(survivorship._PointInTime()),
        context_factory,
        lambda: {survivorship.STRATEGY_ID: survivorship._PointInTime()},
    )


@dataclass(frozen=True)
class Holds:
    """What a v4.3 payload must carry to freeze what it was chosen for.

    Attributes:
        replay: Texts the serialized replay payload contains.
        pipeline_version: The schema version of the pipeline it nests.
        registry: Texts the serialized registry contains, if any.
    """

    replay: tuple[str, ...]
    pipeline_version: int
    registry: tuple[str, ...] = ()


#: v4.3's own frozen replays, after v4.2.1's.
V4_3_REPLAYS: tuple[FrozenReplay, ...] = (
    FrozenReplay(
        "replay_package_next_open.json",
        None,
        "tests/integration/test_package_intents.py",
        3,
        _package_next_open,
        "a package's legs working under next-open fills: pipeline version 9 (ADR-0060, ADR-0062)",
    ),
    FrozenReplay(
        "replay_package_remainder.json",
        None,
        "tests/integration/test_package_intents.py",
        2,
        _package_remainder,
        "a resting remainder declared: pipeline version 9 (ADR-0060)",
    ),
    FrozenReplay(
        "replay_latency.json",
        "instrument_latency.json",
        "tests/regression/test_latency_pricing.py",
        3,
        _latency,
        "latency priced after the order's way to the market: pipeline version 9 (ADR-0060)",
    ),
    FrozenReplay(
        "replay_venues.json",
        "instrument_venues.json",
        "examples/82_research_execution_across_venues.py",
        12,
        _venues,
        "two declared venues and a router: pipeline version 9 (ADR-0061)",
    ),
    FrozenReplay(
        "replay_keep_equity.json",
        None,
        "tests/integration/replay_workload.py",
        11,
        _keep_equity,
        "a retention policy keeping the whole equity curve (ADR-0055)",
    ),
    FrozenReplay(
        "replay_delivered_controls.json",
        "instrument_delivered_controls.json",
        "tests/integration/test_live_controls.py",
        4,
        _delivered_controls,
        "a halt, its end and a band announced during the run (FUT-044)",
    ),
    FrozenReplay(
        "replay_fx_roll.json",
        "instrument_fx_roll.json",
        "tests/integration/test_fx_booking.py",
        1,
        _fx_roll,
        "an FX forward booked as the two currencies it exchanges, pending to value (ADR-0067)",
    ),
    FrozenReplay(
        "replay_ndf.json",
        "instrument_ndf.json",
        "tests/integration/test_ndf_settlement.py",
        2,
        _ndf,
        "a non-deliverable forward dealt and fixed, its settlement due (ADR-0067)",
    ),
    FrozenReplay(
        "replay_universe.json",
        "instrument_universe.json",
        "tests/integration/test_survivorship_is_caught.py",
        6,
        _universe,
        "a registry carrying a historical universe (ADR-0059)",
    ),
)

#: What each of v4.3's frozen replays must carry.
HOLDS: Mapping[str, Holds] = {
    "replay_package_next_open.json": Holds(('"fill_timing":"next_open"', '"package_id"'), 9),
    "replay_package_remainder.json": Holds(('"remainder":',), 9),
    "replay_latency.json": Holds(('"latency_pricing":"post_latency_event"',), 9),
    "replay_venues.json": Holds(('"venues":[{"code":"ALPHA"', '"router_type":"CheapestVenue"'), 9),
    "replay_keep_equity.json": Holds(('"keep_equity":true',), 8),
    "replay_delivered_controls.json": Holds(('"controls":[', '"notice":"B-1"'), 8),
    "replay_fx_roll.json": Holds(('"base_amount":', '"quote_amount":'), 8),
    "replay_ndf.json": Holds(('"notional":', '"fixing":'), 8),
    "replay_universe.json": Holds((), 8, registry=('"universes":',)),
}

#: Every frozen replay of the v4.3.0 set: v4.2.1's, then v4.3's.
FROZEN_REPLAYS: tuple[FrozenReplay, ...] = (*earlier.FROZEN_REPLAYS, *V4_3_REPLAYS)

# --------------------------------------------------------------------------- #
# Checkpoint chains, and evidence
# --------------------------------------------------------------------------- #

CHAIN_TAKEN = earlier.CHAIN_TAKEN
chain = earlier.chain
chain_objects = earlier.chain_objects
chain_continued = earlier.chain_continued

#: The record of the provenance workload after which the bound checkpoint was taken.
BOUND_TAKEN = 3


def bound_chain() -> tuple[str, BacktestResult]:
    """A checkpoint bound to its schedule (schema 3), and the run that never stopped.

    ``test_run_provenance._checkpointed(3)``: the EUR run driven by hand to
    its third record and checkpointed with its schedule's binding.
    """

    from tests.integration import test_run_provenance as provenance

    payload, uninterrupted = provenance._checkpointed(BOUND_TAKEN)
    return payload, uninterrupted


def bound_continued(payload: str) -> BacktestResult:
    """The bound checkpoint restored with its schedule's binding and run to the end."""

    from tests.integration import test_run_provenance as provenance
    from tests.integration.test_scheduled_inputs import EUR_SCHEDULE

    return provenance._continued(payload, EUR_SCHEDULE, provenance._objects())


def evidence() -> tuple[Any, ...]:
    """v4.2.1's manifest and fingerprint, and a run's provenance (schema 1), as filed."""

    from alphalab.backtesting.provenance import run_provenance
    from tests.integration.test_scheduled_inputs import EUR_SCHEDULE, _eur_run

    produced = run_provenance(_eur_run(EUR_SCHEDULE), schedule=EUR_SCHEDULE, produced_at=1.0)
    return (*earlier.evidence(), produced)


#: Each frozen replay's file, by fixture name.
BY_FIXTURE: Mapping[str, FrozenReplay] = {frozen.fixture: frozen for frozen in FROZEN_REPLAYS}

#: Builds the inputs of a frozen replay by its fixture name.
INPUTS: Mapping[str, Callable[[], Inputs]] = {
    frozen.fixture: frozen.inputs for frozen in FROZEN_REPLAYS
}
