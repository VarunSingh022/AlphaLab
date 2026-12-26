"""Plan scenario S-09, and GR-4: execution researched across venues (ADR-0060, ADR-0061).

``examples/82_research_execution_across_venues.py`` buys WIDGET through two
declared venues: ALPHA, a cent of half-spread, a fifth of a cent a share and
half a second; BETA, half a cent, half a cent a share and ninety seconds. Every
figure below is calculated by hand from its bars and those costs.

* **Limit children at each venue.** A TWAP of limit children at 50.03 fills 2,500
  of the 3,000 shares in four fills at either venue. The first is sent with the
  market at 50.00, and takes 500 at the next bar's 50.02 and its venue's
  half-spread; the market is above 50.03 when the others are, so they wait their
  turn in a queue model and fill at the limit, paying no spread. The commissions
  are 5.00 at ALPHA and 12.50 at BETA.
* **The router prices taking the market.** For 3,000 shares ``CheapestVenue``
  finds 15.00 of spread and 15.00 of commission at BETA against 30.00 and 6.00
  at ALPHA, and routes the parent to BETA, where an order most of which then
  waits pays more: the shortfall is higher. A router is only what it prices.
* **Latency priced.** A market order of 1,000 decided at the open's close fills,
  stamped only, at the next bar's close of 50.02 plus BETA's half-spread, 150
  seconds after the open; kept from the market for its ninety seconds, at the
  close of the bar they end within, 50.04 plus the half-spread, at 120 seconds.
* **GR-4.** A thousand shares to each venue in one run: ALPHA's at 50.03 with
  2.00 of commission, BETA's at 50.025 with 5.00, and the run's commission and
  spend their sum. The library's own venue measures read the venue each order
  was routed to: ``venue_quality`` finds ALPHA's thousand six basis points
  above the 50.00 arrival and BETA's five, and attribution's venue dimension
  covers both trades through the reports they share their ids with.
"""

from __future__ import annotations

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

from alphalab.analytics import AttributionDimension, Availability, TradeFacts, attribute
from alphalab.backtesting import AlgorithmicQueuedResult
from alphalab.core.contribution import StrategyContribution
from alphalab.core.order_request import OrderRequest
from alphalab.execution.policy import LatencyPricing
from alphalab.execution.quality import OrderExecution, ReferencePrice, venue_quality

D = Decimal
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "82_research_execution_across_venues.py"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_82", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_each_venue_fills_the_limit_children_at_its_own_costs(example: ModuleType) -> None:
    for name, code, commission, taken_at in (
        ("alpha", "ALPHA", D("5.00"), D("50.03")),
        ("beta", "BETA", D("12.50"), D("50.025")),
    ):
        result = example.queued(name)
        assert isinstance(result, AlgorithmicQueuedResult)
        assert example.routed_to(result) == [(code, "router")]
        (costs,) = example.costs_by_venue(result).values()
        assert (costs.venue, costs.filled, costs.fills, costs.commission) == (
            code,
            D("2500"),
            4,
            commission,
        )
        # Every child fills on its parent's venue: the one the market was within the
        # limit of by taking, and those that waited at their limit. The slice nothing
        # reached left its shares to the next.
        reports = result.state.execution.history
        assert {r.venue for r in reports} == {code}
        assert [(r.fill_quantity, r.fill_price, r.liquidity_flag) for r in reports] == [
            (D("500"), taken_at, "TAKER"),
            (D("1000"), example.LIMIT, "MAKER"),
            (D("500"), example.LIMIT, "MAKER"),
            (D("500"), example.LIMIT, "MAKER"),
        ]


def test_the_router_prices_taking_the_market_and_routes_a_passive_order_to_beta(
    example: ModuleType,
) -> None:
    routed, beta, alpha = example.queued("routed"), example.queued("beta"), example.queued("alpha")
    assert example.routed_to(routed) == [("BETA", "router")]
    assert [
        (r.fill_price, r.fill_quantity, r.commission) for r in routed.state.execution.history
    ] == [(r.fill_price, r.fill_quantity, r.commission) for r in beta.state.execution.history]
    # A half-spread saved on one fill of four, and a higher commission on them all.
    assert example.shortfall_bps(beta) > example.shortfall_bps(alpha)


@pytest.mark.parametrize(
    ("pricing", "price", "after_open"),
    [
        (LatencyPricing.STAMP, D("50.025"), 150.0),
        (LatencyPricing.POST_LATENCY_EVENT, D("50.045"), 120.0),
    ],
    ids=["stamp", "post-latency-event"],
)
def test_latency_kept_from_the_market_fills_at_a_later_bar(
    example: ModuleType, pricing: LatencyPricing, price: Decimal, after_open: float
) -> None:
    (report,) = example.latency_priced(pricing).state.execution.history
    assert (report.venue, report.fill_price, report.fill_quantity) == ("BETA", price, D("1000"))
    assert report.timestamp - example.OPEN == after_open


def test_gr4_a_two_venue_run_reconciles_venue_by_venue(example: ModuleType) -> None:
    result = example.two_venues()
    venues = example.costs_by_venue(result)
    assert {code: (c.filled, c.average_price, c.commission) for code, c in venues.items()} == {
        "ALPHA": (D("1000"), D("50.0300"), D("2.00")),
        "BETA": (D("1000"), D("50.0250"), D("5.00")),
    }
    assert sorted(example.routed_to(result)) == [("ALPHA", "terms"), ("BETA", "terms")]
    commission = sum((c.commission for c in venues.values()), D("0"))
    spent = sum((c.notional for c in venues.values()), D("0")) + commission
    assert sum((f.commission for f in result.fills), D("0")) == commission == D("7.00")
    starting = result.config.pipeline.starting_cash
    assert starting - result.valuation.cash == spent == D("100062.00")


def test_the_venue_measures_read_the_venue_each_order_was_routed_to(example: ModuleType) -> None:
    """Analytics measures the routed venue and decides nothing (section J, AC-30).

    ``venue_quality`` groups fills by their report's venue, now the routed one.
    A trade record carries no venue; attribution reads it from the report the
    trade shares its id with (ADR-0061 settled point 3).
    """

    result = example.two_venues()
    history = result.state.execution.history
    executions = []
    for order in result.state.oms.orders.orders():
        order_id = str(order.order_id.value)
        request = OrderRequest(
            order_id=order_id,
            strategy_id=example.STRATEGY_ID,
            asset_id=order.asset_id,
            side=order.side,
            quantity=order.quantity,
            price=example.price(0),
            timestamp=order.created_at,
            contributions=(StrategyContribution(example.STRATEGY_ID, order.quantity),),
        )
        executions.append(
            OrderExecution(
                order=request,
                fills=tuple(report for report in history if report.order_id == order_id),
                currency="USD",
                outcome=order.status,
                benchmarks=example.benchmarks(),
                limit_price=None,
                timeline=None,
                fill_midpoints=None,
                account_id="ACC-EX82",
            )
        )
    measured = venue_quality(
        executions,
        (),
        reference=ReferencePrice.ARRIVAL,
        window_start=example.OPEN,
        window_end=example.at(example.MINUTES),
    )
    assert [(q.venue, q.fills, q.filled_quantity, q.slippage_bps) for q in measured] == [
        ("ALPHA", 1, D("1000"), D("6")),
        ("BETA", 1, D("1000"), D("5")),
    ]

    facts = {
        report.execution_id: TradeFacts(report.execution_id, report.currency, report.venue)
        for report in history
    }
    by_venue = attribute(
        tuple(result.state.trade_records), facts, (AttributionDimension.VENUE,)
    ).dimensions[AttributionDimension.VENUE]
    assert by_venue.availability is Availability.AVAILABLE
    assert (sorted(by_venue.buckets), by_venue.covered, by_venue.reconciles) == (
        ["ALPHA", "BETA"],
        2,
        True,
    )


def test_the_example_runs_end_to_end(
    example: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    example.main()
    printed = capsys.readouterr().out
    assert "plan scenario S-09" in printed
    assert "total commission 7.00: the venues' sum" in printed
