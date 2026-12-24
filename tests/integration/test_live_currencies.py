"""The currencies a live session is held to before a venue is reached, and its fills are in (v4.4).

HIS-018.106. A session whose run does not settle the currency its venue's fills
are denominated in could not book its first one, and learned so after the venue
had filled the order. It is refused as it starts, and a restored one before it
connects; so is one opened on an account held in a currency the run keeps no
cash in. Nothing is funded and no adapter is called.

V44-F44. A venue's fill does not say what it is in, and a session names one
currency for all of them. In a run that settles several, a share priced at 100
euros in a session addressed in dollars was booked as one that cost 100 dollars.
A fill is now in what the run's registry says its instrument trades in, as a
simulated one is, so the book a session keeps does not depend on which of its
currencies the session is addressed in.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.broker.broker import BrokerEngine
from alphalab.broker.execution import BrokerExecution
from alphalab.broker.paper import PaperBroker
from alphalab.common.ids import current_id_position, id_scope
from alphalab.core.enums import AssetType
from alphalab.execution.costs import FREE
from alphalab.execution.report import ExecutionReport
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.runtime.broker_routing import (
    RoutingConfig,
    apply_broker_execution,
    broker_order_id_for,
    execution_report_from_broker,
)
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineState,
    ExecutionRouting,
)
from alphalab.runtime.live import LiveRunState, LiveSession
from alphalab.runtime.live_snapshot import capture, from_primitives, restore
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.runtime.snapshot import capture as capture_pipeline
from tests.integration import test_fx_booking as fx
from tests.integration import test_live_requests_and_children as live
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
STRATEGY = "LIVE-CCY"
SAP = InstrumentRecord("SAP", AssetType.EQUITY, "XETR", "EUR", sector="Technology")
RATES = FxRates.of(
    [FxRate("EUR", "USD", D("1.10"), 1.0, "ECB"), FxRate("USD", "EUR", D("0.909090"), 1.0, "ECB")]
)


def strategy() -> ScriptedStrategy:
    return ScriptedStrategy(STRATEGY, SAP.asset_id, {2.0: D("10")})


def config(
    also_settles: Iterable[str] = ("EUR",),
    records: Iterable[InstrumentRecord] | None = (SAP,),
    strategy_id: str = STRATEGY,
) -> RunConfig:
    base = pipeline_config(strategy_id)
    return RunConfig(
        pipeline=replace(
            base,
            also_settles=frozenset(also_settles),
            budget=base.budget.in_currency("USD"),
            instruments=None if records is None else registry_of(*records),
            routing=ExecutionRouting.EXTERNAL,
        ),
        mode=ExecutionMode.LIVE,
        seed=909,
        start_timestamp=1.0,
        compile_analytics=False,
    )


def started(run: RunConfig, routing: str, account: str = "USD") -> LiveRunState:
    return LiveSession.initialize(
        run,
        running_strategy_state(STRATEGY, strategy()),
        BrokerEngine.initialize("XETR-SIM", D("1000000"), account),
        RoutingConfig(venue="XETR-SIM", currency=routing),
    )


class Reached(AssertionError):
    """The venue was reached."""


class Unreachable(PaperBroker):
    """A venue adapter no call may reach."""

    def connect(self, *args: Any, **kwargs: Any) -> Any:
        raise Reached


# --------------------------------------------------------------------------- #
# HIS-018.106: before the venue is reached
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("routing", "also_settles", "settles"),
    [("JPY", (), "'USD'"), ("JPY", ("EUR",), "'EUR', 'USD'"), ("usd", (), "'USD'")],
)
def test_a_session_addressed_in_a_currency_its_run_does_not_settle_does_not_start(
    routing: str, also_settles: tuple[str, ...], settles: str
) -> None:
    given = (
        config(also_settles),
        running_strategy_state(STRATEGY, strategy()),
        BrokerEngine.initialize("XETR-SIM", D("1000000"), "USD"),
        RoutingConfig(venue="XETR-SIM", currency=routing),
    )
    with id_scope(1):
        before = current_id_position()
        with pytest.raises(RuntimeValidationError) as refused:
            LiveSession.initialize(*given)
        after = current_id_position()

    assert f"denominated in {routing!r}" in str(refused.value)
    assert f"settles in {settles}." in str(refused.value)
    assert after == before  # nothing was funded


def test_a_session_on_an_account_held_in_a_currency_its_run_does_not_settle_does_not_start() -> (
    None
):
    with pytest.raises(RuntimeValidationError, match=r"XETR-SIM.*'JPY'.*settles in 'EUR', 'USD'"):
        started(config(), "EUR", account="JPY")


@pytest.mark.parametrize("account", ["USD", "EUR"])
@pytest.mark.parametrize("routing", ["USD", "EUR"])
def test_any_currency_the_run_settles_will_do(routing: str, account: str) -> None:
    state = started(config(), routing, account)

    assert (state.routing.currency, state.broker.account.currency) == (routing, account)


def round_trip(state: LiveRunState) -> LiveRunState:
    objects = RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=state.run.pipeline.config.sizing_model,
            simulator=state.run.pipeline.config.simulator,
            strategies={STRATEGY: strategy()},
            instruments=state.run.pipeline.config.instruments,
        ),
        fill_policy=state.run.config.fill_policy,
    )
    return restore(from_primitives(deserialize(serialize(capture(state)))), objects)


def test_a_restored_session_is_asked_before_it_connects() -> None:
    """A session v4.3 saved may name a currency no version could have booked a fill in."""

    session = started(config(), "EUR")
    saved = round_trip(replace(session, routing=replace(session.routing, currency="JPY")))

    with pytest.raises(RuntimeValidationError, match="denominated in 'JPY'"):
        LiveSession.connect(saved, Unreachable(FREE), 2.0)

    mended = replace(saved, routing=replace(saved.routing, currency="EUR"))
    with pytest.raises(Reached):
        LiveSession.connect(mended, Unreachable(FREE), 2.0)


def test_a_restored_session_is_not_refused_its_connection_for_its_account() -> None:
    """It may hold orders at the venue, and v4.3 let it start."""

    session = started(config(), "EUR")
    yen = replace(session.broker.account, currency="JPY")
    saved = round_trip(replace(session, broker=replace(session.broker, account=yen)))

    connected, _ = LiveSession.connect(saved, PaperBroker(FREE), 2.0)

    assert connected.connected


# --------------------------------------------------------------------------- #
# V44-F44: what a fill is in
# --------------------------------------------------------------------------- #


def filled(routing: str, run: RunConfig) -> LiveRunState:
    """Ten SAP bought at 100 for a commission of 2, in a session addressed in ``routing``."""

    with id_scope(7):
        state = started(run, routing)
        funded, _ = ExecutionPipeline.convert_cash(
            state.run.pipeline, D("11000"), "USD", "EUR", RATES, 1.0
        )
        state = replace(state, run=replace(state.run, pipeline=funded))
        venue = live._Venue()
        state, _ = LiveSession.connect(state, venue, 1.5)
        record = MarketRecord("DS", 2.0, quote(SAP.asset_id, 2.0, D("100")))
        state, step = LiveSession.advance(state, record, context_factory, venue, rates=RATES)
        (sent,) = step.routed
        assert sent.broker_order_id is not None
        execution = BrokerExecution(
            "EX-1", sent.broker_order_id, SAP.asset_id, D("10"), D("100"), D("2"), 2.5
        )
        state, (settled,) = LiveSession.settle(state, [execution], RATES)
    assert settled.booked
    return state


@pytest.mark.parametrize("routing", ["USD", "EUR"])
def test_a_fill_is_booked_in_what_its_instrument_trades_in(routing: str) -> None:
    state = filled(routing, config())
    pipeline = state.run.pipeline

    held = pipeline.portfolio.positions[SAP.asset_id]
    assert (held.quantity, held.average_cost, held.currency) == (D("10"), D("100"), "EUR")
    # 11,000 dollars bought 9,999.99 euros; ten shares at 100 and a commission of 2 left the rest.
    assert pipeline.portfolio.cash.balance("EUR") == D("9999.99") - D("1002.00")
    assert pipeline.portfolio.cash.balance("USD") == D("1000000") - D("11000")
    assert [report.currency for report in pipeline.execution.history] == ["EUR"]


def test_the_book_a_session_keeps_does_not_depend_on_how_it_is_addressed() -> None:
    books = [
        serialize(capture_pipeline(filled(routing, config()).run.pipeline))
        for routing in ("USD", "EUR")
    ]

    assert books[0] == books[1]


@pytest.mark.parametrize("routing", ["USD", "EUR"])
def test_a_fill_no_registry_describes_is_in_what_the_session_names(routing: str) -> None:
    state = filled(routing, config(records=None))

    assert state.run.pipeline.portfolio.positions[SAP.asset_id].currency == routing


def dealt(routing: str) -> ExecutionPipelineState:
    """100,000 EUR/USD spot at 1.0912 for a commission of 25, addressed in ``routing``."""

    base = config(records=(fx.SPOT,), strategy_id="S")
    trader = fx.Trader({(fx.WED, fx.SPOT.asset_id): D("100000")})
    run = replace(
        base,
        pipeline=replace(
            base.pipeline,
            calendars=fx.CALENDARS,
            starting_cash=fx.CASH,
        ),
    )
    venue = live._Venue()
    with id_scope(7):
        state = LiveSession.initialize(
            run,
            running_strategy_state("S", trader),
            BrokerEngine.initialize("XFXV-SIM", fx.CASH, "USD"),
            RoutingConfig(venue="XFXV-SIM", currency=routing),
        )
        state, _ = LiveSession.connect(state, venue, fx.WED - 1)
        priced = MarketRecord("DS", fx.WED, quote(fx.SPOT.asset_id, fx.WED, D("1.0912")))
        state, step = LiveSession.advance(state, priced, context_factory, venue, rates=fx.RATES)
        (sent,) = step.routed
        assert sent.broker_order_id is not None
        execution = BrokerExecution(
            "EX-1",
            sent.broker_order_id,
            fx.SPOT.asset_id,
            D("100000"),
            D("1.0912"),
            D("25"),
            fx.WED + 1,
        )
        state, _ = LiveSession.settle(state, [execution], fx.RATES)
    return state.run.pipeline


@pytest.mark.parametrize("routing", ["USD", "EUR"])
def test_a_pairs_fill_is_in_its_quote(routing: str) -> None:
    pipeline = dealt(routing)

    assert [report.currency for report in pipeline.execution.history] == ["USD"]
    assert pipeline.portfolio.cash.balance("EUR") == D("100000")
    assert pipeline.portfolio.cash.balance("USD") == fx.CASH - D("109120") - D("25")


# --------------------------------------------------------------------------- #
# V44-F44: a report a caller builds
# --------------------------------------------------------------------------- #


def at_the_venue(run: RunConfig) -> tuple[ExecutionPipelineState, OMSOrder]:
    """A run with its order for ten SAP working, and that order."""

    venue = live._Venue()
    state, _ = LiveSession.connect(started(run, "EUR"), venue, 1.5)
    funded, _ = ExecutionPipeline.convert_cash(
        state.run.pipeline, D("11000"), "USD", "EUR", RATES, 1.5
    )
    state = replace(state, run=replace(state.run, pipeline=funded))
    record = MarketRecord("DS", 2.0, quote(SAP.asset_id, 2.0, D("100")))
    state, _ = LiveSession.advance(state, record, context_factory, venue, rates=RATES)
    (order,) = state.orders_at_venue
    return state.run.pipeline, order


def bought(order: OMSOrder) -> BrokerExecution:
    return BrokerExecution(
        "EX-1", broker_order_id_for(order), SAP.asset_id, D("10"), D("100"), D("2"), 2.5
    )


def reported(order: OMSOrder, currency: str) -> ExecutionReport:
    return execution_report_from_broker(bought(order), order, RoutingConfig("XETR-SIM", currency))


def test_a_registry_does_not_mend_a_routing_the_run_does_not_settle() -> None:
    pipeline, order = at_the_venue(config())
    yen = RoutingConfig("XETR-SIM", "JPY")

    with pytest.raises(RuntimeValidationError, match="denominated in 'JPY'"):
        apply_broker_execution(pipeline, order, bought(order), yen, RATES)


def test_a_report_in_another_settled_currency_than_its_instruments_is_refused() -> None:
    pipeline, order = at_the_venue(config())
    before = serialize(capture_pipeline(pipeline))

    with pytest.raises(RuntimeValidationError) as refused:
        ExecutionPipeline.apply_execution_report(pipeline, order, reported(order, "USD"), RATES)

    assert "denominated in 'USD'" in str(refused.value)
    assert "trades in 'EUR'" in str(refused.value)
    assert serialize(capture_pipeline(pipeline)) == before


def test_a_report_in_its_instruments_currency_is_applied_and_its_repeat_is_not() -> None:
    pipeline, order = at_the_venue(config())

    applied, booked, _ = ExecutionPipeline.apply_execution_report(
        pipeline, order, reported(order, "EUR"), RATES
    )
    again, none, _ = ExecutionPipeline.apply_execution_report(
        applied, order, reported(order, "USD"), RATES
    )

    assert len(booked) == 1
    assert applied.portfolio.positions[SAP.asset_id].currency == "EUR"
    # Known by its execution id and nothing else, however it is denominated the second time.
    assert (again, none) == (applied, ())


def test_without_a_registry_a_report_is_in_what_it_says() -> None:
    pipeline, order = at_the_venue(config(records=None))

    applied, _, _ = ExecutionPipeline.apply_execution_report(
        pipeline, order, reported(order, "USD"), RATES
    )

    assert applied.portfolio.positions[SAP.asset_id].currency == "USD"
