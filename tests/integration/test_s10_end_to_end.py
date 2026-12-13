"""Plan scenario S-10, whole: an institutional multi-strategy book, end to end (M13).

``tests/integration/s10_workload.py``'s book -- example 90's rotation and a
minimum-variance rebalancer sharing one account, each on a budget of its own --
taken through every stage S-10 names:

* **Allocation.** Each strategy's book is its own share, as the run measures it,
  and the two sum to the account.
* **Cross-strategy risk.** The strategies' returns, measured from their own
  books, are correlated by the library as by hand.
* **Rebalancing.** The rebalancer's book is its own, every rebalance certified.
* **Path stress** -- S-10's first acceptance: example 90's twelve scenarios over
  the book, each an experiment the ledger holds, the family recorded and, run
  again on a new ledger, the same record.
* **Certification.** The rotation's determinism, leverage and limits certified
  from the book's runs; what nothing was supplied for is not assessed.
* **Live, with a delivered venue control** -- S-10's second acceptance: the book
  in a live session against a paper venue, told of a halt in one equity during
  the run. No order in it is placed from the instant the halt was known until it
  ends, and the session's record, replayed as a schedule, decides the same.
"""

from __future__ import annotations

import functools
import math
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

from alphalab.analytics.cross_strategy import StrategyReturns, strategy_return_correlation
from alphalab.backtesting import BacktestEngine, BacktestResult, RunSchedule
from alphalab.broker import BrokerEngine, PaperBroker
from alphalab.core.enums import AssetType, OrderType, TimeInForce
from alphalab.execution.costs import FREE
from alphalab.instrument import DeliveredControl, TradingHalt
from alphalab.lifecycle import (
    NO_DEPENDENCIES,
    BrokerRequirements,
    CapitalPolicy,
    CertificationEvidence,
    CertificationProperty,
    CertificationStatus,
    DatasetAssumption,
    EngineIdentity,
    LifecycleState,
    MarketRequirements,
    RuntimeRequirements,
    Tolerance,
    certify_strategy,
    code_identity_for,
    digest_run,
    fingerprint_for_version,
    get_strategy_version,
    register_strategy,
    research_configuration,
    specification_for_version,
)
from alphalab.persistence import serialize
from alphalab.runtime.broker_routing import RoutingConfig
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.live import LiveSession
from alphalab.runtime.run import ExecutionMode
from alphalab.strategy import StrategyDefinition
from tests.integration import s10_workload as s10

ROOT = Path(__file__).resolve().parents[2]
EX90 = s10.EX90
ARGON = EX90.ARGON


@functools.cache
def _book() -> tuple[BacktestResult, s10.Recording, Any]:
    recording = s10.Recording()
    state, balanced = s10.book(60, recording=recording)
    result = BacktestEngine.run(
        s10.run_config(), EX90.MARKET, state, EX90.CONTEXTS, schedule=EX90.SCHEDULE
    )
    return result, recording, balanced


def _closes() -> dict[str, dict[float, Decimal]]:
    closes: dict[str, dict[float, Decimal]] = {}
    for record in EX90.MARKET.records:
        bar = record.payload.bar if hasattr(record.payload, "bar") else record.payload
        closes.setdefault(bar.asset_id, {})[record.timestamp] = bar.close
    return closes


# --------------------------------------------------------------------------- #
# Allocation, cross-strategy risk and rebalancing
# --------------------------------------------------------------------------- #


def test_each_strategy_s_book_is_its_own_and_the_two_are_the_account() -> None:
    result, recording, balanced = _book()
    account = {a: p.quantity for a, p in result.state.portfolio.positions.items() if p.quantity}
    last = {name: dict(held[-1][1]) for name, held in recording.held.items()}

    assert set(last) == {s10.ROTATION, s10.REBALANCER}
    summed: dict[str, Decimal] = {}
    for book in last.values():
        for asset, quantity in book.items():
            summed[asset] = summed.get(asset, Decimal("0")) + quantity
    assert summed == account
    assert dict(balanced.holdings) == last[s10.REBALANCER]
    assert all(record.status.name == "OPTIMAL" for record in balanced.records)


def _measured(held: list[tuple[float, dict[str, Decimal]]]) -> tuple[float, ...]:
    """A strategy's daily return: its own book at one slice, marked to the next slice's closes."""

    closes = _closes()
    returns = []
    for (before_at, book), (at, _) in pairwise(held):
        before = sum(
            (quantity * _close_at(closes[asset], before_at) for asset, quantity in book.items()),
            Decimal("0"),
        )
        after = sum(
            (quantity * _close_at(closes[asset], at) for asset, quantity in book.items()),
            Decimal("0"),
        )
        returns.append(float((after - before) / s10.BUDGET))
    return tuple(returns)


def _close_at(series: dict[float, Decimal], at: float) -> Decimal:
    """The last close at or before ``at``."""

    return series[max(t for t in series if t <= at)]


def test_the_strategies_risk_is_measured_across_them() -> None:
    _, recording, _ = _book()
    rotation = _measured(recording.held[s10.ROTATION])
    balanced = _measured(recording.held[s10.REBALANCER])
    measured = [
        StrategyReturns(s10.ROTATION, rotation, "USD", "1D"),
        StrategyReturns(s10.REBALANCER, balanced, "USD", "1D"),
    ]

    correlated = strategy_return_correlation(measured, source="each strategy's own book")

    n = len(rotation)
    mx, my = math.fsum(rotation) / n, math.fsum(balanced) / n
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(rotation, balanced, strict=True))
    sxx = math.fsum((x - mx) ** 2 for x in rotation)
    syy = math.fsum((y - my) ** 2 for y in balanced)
    by_hand = sxy / math.sqrt(sxx * syy)
    matrix = correlated.correlation
    assert matrix.observations == n > 1000
    assert matrix.values[0][1] == matrix.values[1][0]
    assert math.isclose(matrix.values[0][1], by_hand, rel_tol=1e-9, abs_tol=1e-12)


# --------------------------------------------------------------------------- #
# Path stress: recorded, and reproduced
# --------------------------------------------------------------------------- #


def test_the_stress_family_is_recorded_and_reproduced() -> None:
    first_ledger = s10.ledger()
    first = s10.stress(first_ledger)
    again = s10.stress(s10.ledger())

    assert len(first.scenarios) == len(EX90.FAMILY.scenarios) == 12
    assert serialize(first) == serialize(again), "the same family record, byte for byte"
    for scenario in first.scenarios:
        assert scenario.experiment_record_id
    assert first.family_record_id == again.family_record_id


# --------------------------------------------------------------------------- #
# Certification
# --------------------------------------------------------------------------- #


def _certify(*runs: BacktestResult) -> Any:
    """The rotation certified from ``runs``, against the book's own specification."""

    definition = StrategyDefinition(
        strategy_id=EX90.STRATEGY_ID,
        name="Momentum rotation",
        version="1",
        author="examples",
        description="35 percent in the best 60-day momentum, a fifth in the second",
        parameters={"lookback": 60},
    )
    state, ref = register_strategy(LifecycleState(), "s10-rotation", definition, 1.0)
    version = get_strategy_version(state.strategies, ref.name, ref.version)
    source = ROOT / "examples" / "90_stress_a_strategy_and_read_it_by_regime.py"
    code = code_identity_for(
        EX90.CLASSES.require(EX90.STRATEGY_ID),
        "alphalab-examples",
        "4.3.0",
        {source.name: source.read_bytes()},
    )
    engine = EngineIdentity("alphalab", "4.3.0")
    fingerprint = fingerprint_for_version(
        version, code, NO_DEPENDENCIES, research_configuration({"book": "S-10"}), engine
    )
    config = EX90.CONFIG
    dataset_id = runs[0].dataset_id
    assert dataset_id is not None
    specification = specification_for_version(
        version,
        # The market, named as the runs name it.
        datasets=(DatasetAssumption("prices", dataset_id),),
        risk=config.pipeline.risk_limits,
        capital=CapitalPolicy(
            config.pipeline.account.account_id, "USD", config.pipeline.starting_cash, ("USD",)
        ),
        broker=BrokerRequirements(
            order_types=frozenset({OrderType.MARKET}),
            time_in_force=frozenset({TimeInForce.DAY}),
            asset_classes=frozenset({AssetType.EQUITY}),
            short_selling=False,
            fractional_quantities=False,
        ),
        market=MarketRequirements(s10.EQUITIES, ("XSYN",), ("XSYN",), ("USD",)),
        runtime=RuntimeRequirements(
            max_data_staleness_seconds=90_000.0,
            max_heartbeat_silence_seconds=60.0,
            max_execution_latency_seconds=2.0,
            position_tolerance=Tolerance(absolute=Decimal("0")),
        ),
    )
    evidence = CertificationEvidence(runs=(runs[0],), repeated_runs=runs)
    return certify_strategy(fingerprint, specification, evidence)


def _alone() -> BacktestResult:
    return BacktestEngine.run(
        EX90.CONFIG, EX90.MARKET, EX90.running(60), EX90.CONTEXTS, schedule=EX90.SCHEDULE
    )


def test_the_rotation_is_certified_from_its_own_runs_and_not_from_the_shared_book() -> None:
    """Certification is a strategy's: a book shared with another is not its evidence."""

    alone = tuple(_alone() for _ in range(3))
    report = _certify(*alone)

    assert report.status_of(CertificationProperty.DETERMINISTIC) is CertificationStatus.PASS
    assert len({digest_run(run).result_id for run in alone}) == 1
    for limited in (CertificationProperty.MAX_LEVERAGE, CertificationProperty.RISK_LIMITS):
        assert report.status_of(limited) is CertificationStatus.PASS, limited
    assert report.status_of(CertificationProperty.REQUIRED_DATA) is not (
        CertificationStatus.PASS
    ), "a declared dataset nobody supplied is never a pass"

    result, _, _ = _book()
    shared = _certify(result, _book.__wrapped__()[0])
    determinism = shared.assessment(CertificationProperty.DETERMINISTIC)
    assert determinism.status is CertificationStatus.INSUFFICIENT_EVIDENCE
    assert any("shared with another strategy" in finding for finding in determinism.findings)


# --------------------------------------------------------------------------- #
# Live, told of a halt
# --------------------------------------------------------------------------- #

#: The live leg trades the book's first two hundred sessions.
LIVE_SESSIONS = 200
#: The halt in ARGON: known after the 150th session's bars, ended at the 170th's.
KNOWN_AT_INDEX, ENDS_AT_INDEX = 150, 170


def _live_records() -> list[Any]:
    sessions = sorted({record.timestamp for record in EX90.MARKET.records})[:LIVE_SESSIONS]
    last = sessions[-1]
    return [record for record in EX90.MARKET.records if record.timestamp <= last]


def _live_config() -> Any:
    from dataclasses import replace

    base = s10.run_config()
    pipeline = replace(base.pipeline, routing=ExecutionRouting.EXTERNAL)
    return replace(base, pipeline=pipeline, mode=ExecutionMode.LIVE, compile_analytics=False)


def _orders(state: Any) -> list[tuple[float, str]]:
    return sorted((float(order.created_at), order.asset_id) for order in state.oms.orders.orders())


def test_a_halt_delivered_live_gates_orders_as_announced_and_replays_the_same() -> None:
    records = _live_records()
    sessions = sorted({record.timestamp for record in records})
    known_at, ends_at = sessions[KNOWN_AT_INDEX] + 60.0, sessions[ENDS_AT_INDEX]
    halt = TradingHalt(known_at, ends_at, asset_id=ARGON, reason="pending news")
    control = DeliveredControl(halt, known_at, "xsyn-feed", "H-1", "1")

    live = s10.Recording(watched=ARGON)
    state_book, _ = s10.book(60, recording=live)
    venue = PaperBroker(FREE)
    state = LiveSession.initialize(
        _live_config(),
        state_book,
        BrokerEngine.initialize("VENUE-S10", EX90.START_CASH, "USD"),
        RoutingConfig(venue="VENUE-S10", currency="USD"),
    )
    state, _ = LiveSession.connect(state, venue, records[0].timestamp - 0.5)
    delivered = False
    for instant in sessions:
        if not delivered and instant > known_at:
            # The venue's feed announced it between two sessions' bars.
            state = LiveSession.deliver_halt(state, control, known_at)
            delivered = True
        for record in (r for r in records if r.timestamp == instant):
            state, _ = LiveSession.advance(state, record, EX90.CONTEXTS, venue)
        # Every instrument's bar is in: the host closes the instant (EXE-004).
        state, _, _ = LiveSession.close_slice(state, venue, EX90.CONTEXTS, instant + 1.0)
    heard = state.run.pipeline.market.controls
    live_orders = _orders(state.run.pipeline)

    assert [item.notice for item in heard] == ["H-1"]
    halted = [at for at, asset in live_orders if asset == ARGON and known_at <= at < ends_at]
    assert halted == [], "no ARGON order is placed while it is halted"
    assert any(asset == ARGON and at < known_at for at, asset in live_orders), "it traded before"
    assert any(asset == ARGON and at >= ends_at for at, asset in live_orders), "and after"
    for name, shown in live.halted.items():
        assert [at for at, is_halted in shown if is_halted] == [
            at for at in sessions if known_at <= at < ends_at
        ], name

    # Replayed as a schedule: each strategy is shown the halt over the same
    # instants, and nothing in ARGON fills while it is halted -- a simulated
    # order rests through a halt where a live one is never sent. (Its fills are
    # the simulator's, not the paper venue's, so the books differ after.)
    replay = s10.Recording(watched=ARGON)
    replay_book, _ = s10.book(60, recording=replay)
    replayed = BacktestEngine.run(
        s10.run_config(),
        _window(records),
        replay_book,
        EX90.CONTEXTS,
        schedule=RunSchedule.of(controls=heard),
    )
    assert replay.halted == live.halted
    filled = [
        fill.filled_at
        for fill in replayed.fills
        if fill.asset_id == ARGON and known_at <= fill.filled_at < ends_at
    ]
    assert filled == []


def _window(records: list[Any]) -> Any:
    from alphalab.backtesting import MarketDataset

    return MarketDataset.of("s10-live-window", [record.payload for record in records])
