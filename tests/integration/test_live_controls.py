"""Halts, bands and references delivered during a run: gated, shown, recorded, replayed.

The ledger's criteria, each held here:

* **Applied by the order gate from the knowledge instant.** A delivered halt
  stops an order once it is known, never before, however early its stated
  start; its end, a later version of its notice, lets trading resume.
* **Shown to strategies from the knowledge instant.** ``context.universe``
  says a delivered halt and band are in force only once they are known.
* **A band and a reference.** A delivered band refuses a limit beyond it; a
  delivered reference moves a declared rule's band.
* **Kept with their provenance and recorded as arrived.** The run keeps each
  delivery's source, notice, version and instant; a payload carries them only
  when there are some; a replay paused anywhere resumes to the same result.
* **A live session records what it heard, and a replay takes the same
  decisions.**
* **Runs declaring their controls unchanged** is held by the trading-controls
  suite and the pinned identities, which no delivery reaches.

Ledger FUT-044, plan WS-22.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, PausedReplay, ReplayBacktest, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.common.order_terms import OrderTerms
from alphalab.instrument.controls import (
    BandAction,
    BandReference,
    DeliveredControl,
    PriceBand,
    ReferenceBand,
    TradingControls,
    TradingHalt,
)
from alphalab.lifecycle import digest_run
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.runtime.snapshot import capture as capture_pipeline
from tests.integration import test_margin_and_liquidation as margin
from tests.integration import test_trading_controls as controls
from tests.integration.harness import context_factory, running_strategy_state

D = Decimal
ACME = controls.ACME
ID = ACME.asset_id
MIDS = {ID: controls.flat(2.0, 3.0, 4.0, 5.0, 6.0)}


def delivered(control: Any, known_at: float, version: str = "1", notice: str = "N-1") -> Any:
    return DeliveredControl(control, known_at, "venue-feed", notice, version)


def halt(end: float | None) -> TradingHalt:
    return TradingHalt(2.5, end, asset_id=ID, reason="pending news")


BAND = PriceBand(ID, 0.0, None, D("90"), D("110"), BandAction.REFUSE)


def run(
    *deliveries: Any, script: Any = None, declared: TradingControls | None = None
) -> tuple[Any, Any]:
    strategy = controls.Script(script or {})
    result = BacktestEngine.run(
        controls.config(ACME, controls=declared),
        controls.data(MIDS),
        running_strategy_state("S", strategy),
        context_factory,
        schedule=RunSchedule.of(controls=deliveries),
    )
    return result, strategy


def test_a_delivered_halt_gates_orders_from_when_it_is_known_and_its_end_reopens() -> None:
    script = {(3.0, ID): (controls.buy(3.0),), (4.0, ID): (controls.buy(4.0),)}
    result, _ = run(delivered(halt(None), 3.5), delivered(halt(5.5), 4.5, "2"), script=script)
    # Stated from 2.5, known at 3.5: the 3.0 buy trades. The 4.0 buy rests
    # through the halt, whose end -- 5.5, known at 4.5 -- reopens it at 6.0.
    assert controls.trades(result) == [
        (3.0, D("10.000000"), D("100.00")),
        (6.0, D("10.000000"), D("100.00")),
    ]


def test_a_strategy_is_shown_a_delivered_halt_and_band_from_their_knowledge_instants() -> None:
    _, strategy = run(delivered(halt(5.5), 3.5), delivered(BAND, 4.5, notice="B-1"))
    assert strategy.seen == [
        (2.0, False, None),
        (3.0, False, None),
        (4.0, True, None),
        (5.0, True, (D("90"), D("110"))),
        (6.0, False, (D("90"), D("110"))),
    ]


def test_a_delivered_band_refuses_a_limit_beyond_it_once_known() -> None:
    high = OrderTerms.limit(D("115"))
    script = {
        (2.0, ID): (controls.buy(2.0, terms=high),),
        (3.0, ID): (controls.buy(3.0, terms=high),),
    }
    result, strategy = run(delivered(BAND, 2.5), script=script)
    assert controls.trades(result) == [(2.0, D("10.000000"), D("100.00"))]
    (reason,) = strategy.rejections
    assert "outside the venue's price band" in reason and "90 to 110" in reason


def test_a_delivered_reference_moves_a_declared_rules_band() -> None:
    rule = ReferenceBand(ID, 0.0, None, BandAction.REFUSE, D("0.10"), D("0.10"), None, None, None)
    declared = TradingControls(
        references=(BandReference(ID, 0.0, D("100"), "open"),), reference_bands=(rule,)
    )
    _, strategy = run(
        delivered(BandReference(ID, 3.2, D("105"), "venue-feed"), 3.5, notice="R-1"),
        declared=declared,
    )
    bands = [seen[2] for seen in strategy.seen]
    assert bands[:2] == [(D("90.0"), D("110.0"))] * 2
    assert bands[2:] == [(D("94.5"), D("115.5"))] * 3


def test_one_sources_one_notice_and_version_is_delivered_once() -> None:
    with pytest.raises(RuntimeValidationError, match="delivered already"):
        run(delivered(halt(None), 3.5), delivered(halt(5.5), 4.5))


def test_deliveries_are_kept_with_their_provenance_and_written_only_when_made() -> None:
    result, _ = run(delivered(halt(5.5), 3.5), delivered(BAND, 4.5, notice="B-1"))
    kept = result.state.market.controls
    assert [(d.source, d.notice, d.version, d.known_at) for d in kept] == [
        ("venue-feed", "N-1", "1", 3.5),
        ("venue-feed", "B-1", "1", 4.5),
    ]
    payload = deserialize(serialize(capture_pipeline(result.state)))
    assert [d["notice"] for d in payload["market"]["controls"]] == ["N-1", "B-1"]
    plain, _ = run()
    assert "controls" not in deserialize(serialize(capture_pipeline(plain.state)))["market"]


def test_delivered_controls_resume_to_one_result_from_every_pause() -> None:
    schedule = RunSchedule.of(
        controls=(
            delivered(halt(None), 3.5),
            delivered(halt(5.5), 4.5, "2"),
            delivered(BAND, 4.6, notice="B-1"),
        )
    )
    script = {(3.0, ID): (controls.buy(3.0),), (4.0, ID): (controls.buy(4.0),)}
    cfg = controls.config(ACME)
    data = controls.data(MIDS)
    whole = ReplayBacktest.run(
        cfg, data, running_strategy_state("S", controls.Script(script)), context_factory,
        schedule=schedule,
    )  # fmt: skip
    reference = digest_run(whole.backtest).result_id
    assert len(controls.trades(whole.backtest)) == 2
    for boundary in range(1, len(data.records)):
        paused = ReplayBacktest.run(
            cfg, data, running_strategy_state("S", controls.Script(script)), context_factory,
            schedule=schedule, pause_when=margin._at(boundary),
        )  # fmt: skip
        assert isinstance(paused, PausedReplay)
        payload = deserialize(serialize(capture_replay(paused)))
        objects = RunObjects(
            RuntimeObjects(
                cfg.pipeline.sizing_model, cfg.pipeline.simulator,
                {"S": controls.Script(script)}, cfg.pipeline.instruments,
            ),
            cfg.fill_policy,
        )  # fmt: skip
        restored = restore_replay(replay_from_primitives(payload), objects, data, schedule)
        resumed = ReplayBacktest.resume(restored, context_factory).backtest
        assert digest_run(resumed).result_id == reference, boundary


# --------------------------------------------------------------------------- #
# A live session, and its replay
# --------------------------------------------------------------------------- #


def live(script: Any) -> tuple[Any, Any, Any]:
    from alphalab.broker import BrokerEngine, PaperBroker
    from alphalab.execution.costs import FREE
    from alphalab.runtime.broker_routing import RoutingConfig
    from alphalab.runtime.execution_pipeline import ExecutionRouting
    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.run import ExecutionMode, RunConfig

    base = controls.config(ACME)
    cfg = RunConfig(
        pipeline=replace(base.pipeline, routing=ExecutionRouting.EXTERNAL),
        mode=ExecutionMode.LIVE,
        seed=7,
        start_timestamp=1.0,
        compile_analytics=False,
    )
    strategy = controls.Script(script)
    venue = PaperBroker(FREE)
    state = LiveSession.initialize(
        cfg,
        running_strategy_state("S", strategy),
        BrokerEngine.initialize("VENUE-X", D("1000000"), "CNY"),
        RoutingConfig(venue="VENUE-X", currency="CNY"),
    )
    state, _ = LiveSession.connect(state, venue, 1.5)
    return state, venue, strategy


def test_a_live_session_records_a_control_as_known_when_it_arrived() -> None:
    from alphalab.runtime.live import LiveSession

    state, venue, strategy = live({})
    records = controls.data(MIDS).records
    state, _ = LiveSession.advance(state, records[0], context_factory, venue)  # 2.0
    # Stamped known at 2.6 by the venue; the session heard it at 2.8.
    state = LiveSession.deliver_halt(state, delivered(halt(None), 2.6), 2.8)
    (kept,) = state.run.pipeline.market.controls
    assert (kept.known_at, kept.notice, kept.version) == (2.8, "N-1", "1")
    with pytest.raises(RuntimeValidationError, match="cannot have arrived"):
        LiveSession.deliver_band(state, delivered(BAND, 3.5, notice="B-1"), 2.9)
    with pytest.raises(RuntimeValidationError, match="DeliveredControl of a PriceBand"):
        LiveSession.deliver_band(state, delivered(halt(None), 2.9, "2"), 2.9)
    with pytest.raises(RuntimeValidationError, match="DeliveredControl of a BandReference"):
        LiveSession.deliver_reference(state, delivered(BAND, 2.9, notice="B-1"), 2.9)
    state, _ = LiveSession.advance(state, records[1], context_factory, venue)  # 3.0
    assert strategy.seen[-1][:2] == (3.0, True)


def test_a_replay_of_what_a_live_session_heard_takes_the_same_decisions() -> None:
    from alphalab.runtime.live import LiveSession

    script = {(3.0, ID): (controls.buy(3.0),), (4.0, ID): (controls.buy(4.0),)}
    state, venue, live_strategy = live(script)
    records = controls.data(MIDS).records
    # Each announcement heard between bars: the halt after 3.0, its end after
    # 4.0, a band after 5.0.
    arrivals = {
        3.0: ((LiveSession.deliver_halt, delivered(halt(None), 3.4), 3.5),),
        4.0: ((LiveSession.deliver_halt, delivered(halt(5.5), 4.4, "2"), 4.5),),
        5.0: ((LiveSession.deliver_band, delivered(BAND, 5.4, notice="B-1"), 5.5),),
    }
    for record in records:
        state, _ = LiveSession.advance(state, record, context_factory, venue)
        for deliver, item, now in arrivals.get(record.timestamp, ()):
            state = deliver(state, item, now)
    heard = state.run.pipeline.market.controls
    replayed_result, replayed = run(*heard, script=script)
    assert replayed.seen == live_strategy.seen
    assert [s for s in replayed.seen if s[1]] == [(4.0, True, None), (5.0, True, None)]
    assert len(controls.trades(replayed_result)) == 2


def test_a_live_session_keeps_what_it_heard_across_a_restart_its_envelope_unchanged() -> None:
    """The controls live in the run's market state: the live envelope needs no new version."""

    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.live_snapshot import (
        LIVE_SNAPSHOT_SCHEMA,
        from_primitives,
        restore,
    )
    from alphalab.runtime.live_snapshot import capture as capture_live

    state, venue, _ = live({})
    records = controls.data(MIDS).records
    state, _ = LiveSession.advance(state, records[0], context_factory, venue)
    state = LiveSession.deliver_halt(state, delivered(halt(5.5), 2.6), 2.8)
    payload = deserialize(serialize(capture_live(state)))
    # Version 4 states a request issued at a count of nanoseconds (v4.4, ADR-0092).
    assert payload["schema_version"] == 3 == LIVE_SNAPSHOT_SCHEMA - 1
    cfg = state.run.config
    objects = RunObjects(
        RuntimeObjects(
            cfg.pipeline.sizing_model, cfg.pipeline.simulator, {"S": controls.Script({})},
            cfg.pipeline.instruments,
        ),
        cfg.fill_policy,
    )  # fmt: skip
    restored = restore(from_primitives(payload), objects)
    assert restored.run.pipeline.market.controls == state.run.pipeline.market.controls


def test_a_control_known_at_a_records_instant_applies_to_that_record() -> None:
    """Scheduled before the instant's records, as a live session delivers it first (VC12)."""

    script = {(3.0, ID): (controls.buy(3.0),)}
    result, _ = run(delivered(halt(None), 3.0), script=script)
    assert controls.trades(result) == [], "the halt known at 3.0 held the buy placed at 3.0"


def test_a_control_dated_before_the_runs_last_event_is_refused() -> None:
    """Booked before what the run already processed, it would rewrite what was decided (VC07)."""

    from alphalab.runtime.run import RunEngine

    result, _ = run()
    with pytest.raises(RuntimeValidationError, match="before the last event"):
        RunEngine.deliver_control(result.run, delivered(halt(None), 3.0))
