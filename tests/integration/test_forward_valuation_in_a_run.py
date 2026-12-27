"""A run that values its forwards before they settle, end to end (v4.4, ADR-0084).

By hand. ``test_ndf_settlement.py``'s one-month NDF, 1,000,000 USD bought against
INR at 83.50 on Wednesday 2 July 2025 and valued 7 August, in an account of
2,000,000 USD and 100,000 INR (at 0.012, 1,200.00 USD; 1,194.00 once the trade's
500 INR commission is paid). Its account values it at the curves the schedule
supplies:

=========  ==========================================  ==============  =============
2025       the curve's rate for 7 August               the deal        equity
=========  ==========================================  ==============  =============
2 July     83.50, the deal's own                                 0.00   2,001,194.00
15 July    83.90 + 0.20 x 21 / 32 = 84.03125               +6,322.05   2,007,516.05
30 July    83.00                                           -6,024.10   1,995,169.90
5 August   fixed at 84.00: realized                        +5,952.38   2,007,146.38
8 August   settled                                         +5,952.38   2,007,146.38
=========  ==========================================  ==============  =============

The same run whose account states nothing is flat until the fixing, as it has
been since v4.3.0, and every release before this one that could trade an NDF
reads neither curve. What the marks change is what an equity curve feeds: the
report's returns and its drawdown of 12,346.15 from the peak, risk's own
high-water mark, a drawdown limit that then refuses the next order, and a margin
account's equity.

An order whose deal could not be valued is refused before it exists. A curve
that goes missing or stale afterwards stops the run, as a missing spot rate
does. A run paused with the deal open and restored continues to the same result,
and its record names the policy and the curves it was valued at.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    Funding,
    MarketDataset,
    PausedReplay,
    ProvenanceError,
    ReplayBacktest,
    RunConfig,
    RunSchedule,
    ScheduledFixing,
    run_provenance,
    verify_provenance,
)
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
    run_captured,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.backtesting.schedule import ScheduleKind
from alphalab.backtesting.stress import stressed
from alphalab.common.order_terms import MARKET, OrderTerms, OrderType, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.commission import FixedCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio.account import Account
from alphalab.portfolio.forwards import (
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxForwardCurve,
    MissingForwardError,
    SettlementDiscounts,
)
from alphalab.portfolio.fx import FxRate, FxRates, StaleRateError
from alphalab.portfolio.valuation import PortfolioValuation
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import DrawdownLimit, MarginLimit
from alphalab.runtime import ScheduleVerification
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.scenario.paths import RateShock, StressScenario
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, PackageRefused
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_fx_booking as booking
from tests.integration.harness import (
    backtest_config,
    context_factory,
    permissive_risk_limits,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_ndf_settlement import (
    AFTER,
    CALENDARS,
    FIXING_AT,
    NDF,
    THE_FIXING,
    WED,
    utc,
)

D = Decimal
CASH = D("2000000")
FACE = ForwardValuationPolicy(
    ForwardInterpolation.LINEAR, discounted=False, deliverable=False, max_age_seconds=None
)
MID, LATE, FIXED = utc(15, 7), utc(30, 7), utc(5, 8, 13)
VALUE = date(2025, 8, 7)


def curve(at: float, rates: dict[date, str]) -> FxForwardCurve:
    return FxForwardCurve.of(
        "USD", "INR", {day: D(rate) for day, rate in rates.items()}, at, "a dealer's outrights"
    )


CURVES = (
    curve(WED, {date(2025, 7, 7): "83.30", VALUE: "83.50"}),
    curve(MID, {date(2025, 7, 17): "83.90", date(2025, 8, 18): "84.10"}),
    curve(LATE, {date(2025, 8, 1): "82.95", VALUE: "83.00", date(2025, 9, 1): "83.20"}),
)
SPOT = FxRate("INR", "USD", D("0.012"), 1.0, "test")
MARKS = [(WED, "83.50"), (MID, "84.03"), (LATE, "83.00"), (FIXED, "84.00"), (AFTER, "84.10")]


class Buyer(BaseStrategy):
    """Buys 1,000,000 of the NDF at each instant of its plan, and keeps every rejection's reason."""

    def __init__(self, *at: float) -> None:
        self._at = at or (WED,)
        self.rejections: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != NDF.asset_id or event.quote.timestamp not in self._at:
            return ()
        return (Intent("S", NDF.asset_id, D("1000000"), timestamp=event.quote.timestamp),)

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.rejections.append(event.reason)
        return ()


def config(
    policy: ForwardValuationPolicy | None, *, drawdown: str = "1.00", record: InstrumentRecord = NDF
) -> RunConfig:
    base = backtest_config(
        "S",
        starting_cash=CASH,
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("500"))),
        risk_limits=replace(
            permissive_risk_limits(D("10000000")), drawdown=DrawdownLimit(D(drawdown))
        ),
    )
    pipeline = replace(
        base.pipeline,
        account=replace(base.pipeline.account, forwards=policy),
        budget=base.pipeline.budget.in_currency("USD"),
        instruments=registry_of(record),
        calendars=CALENDARS,
        also_settles=frozenset({"INR"}),
    )
    return replace(base, pipeline=pipeline)


def schedule(
    curves: tuple[FxForwardCurve, ...] = CURVES,
    discounts: tuple[SettlementDiscounts, ...] = (),
    *,
    fixed: bool = True,
) -> RunSchedule:
    """The run's inputs; ``fixed=False`` for a run that opens no deal for the fixing to fix."""

    return RunSchedule.of(
        rates=[SPOT],
        fundings=[Funding(D("100000"), "INR", 1.5)],
        fixings=[ScheduledFixing(NDF.asset_id, THE_FIXING, FIXING_AT)] if fixed else [],
        forwards=curves,
        discounts=discounts,
    )


DATASET = MarketDataset.of("NDF", [quote(NDF.asset_id, at, D(mid)) for at, mid in MARKS])


def run(
    policy: ForwardValuationPolicy | None = FACE,
    trader: Buyer | None = None,
    inputs: RunSchedule | None = None,
    **stated: Any,
) -> BacktestResult:
    return BacktestEngine.run(
        config(policy, **stated),
        DATASET,
        running_strategy_state("S", trader or Buyer()),
        context_factory,
        schedule=inputs or schedule(),
    )


def equity(result: BacktestResult) -> dict[float, Decimal]:
    """Each market instant's last equity point."""

    at = {point.timestamp: point.total_equity for point in result.state.portfolio_snapshots}
    return {instant: at[instant] for instant, _ in MARKS}


# --------------------------------------------------------------------------- #
# The marks, and everything an equity curve feeds
# --------------------------------------------------------------------------- #

BY_HAND = {
    WED: D("2001194.00"),
    MID: D("2007516.05"),
    LATE: D("1995169.90"),
    FIXED: D("2007146.38"),
    AFTER: D("2007146.38"),
}


def test_the_equity_curve_is_the_hand_worked_one() -> None:
    assert equity(run()) == BY_HAND


def test_an_account_that_states_nothing_is_flat_until_the_fixing_as_it_was() -> None:
    unstated = run(None)
    assert equity(unstated) == {
        WED: D("2001194.00"),
        MID: D("2001194.00"),
        LATE: D("2001194.00"),
        FIXED: D("2007146.38"),
        AFTER: D("2007146.38"),
    }
    # The curves in its schedule are read by nothing: the run is the one without them.
    without = run(None, inputs=schedule(curves=()))
    assert digest_run(unstated).result_id == digest_run(without).result_id
    assert run(FACE).state.portfolio.cash == unstated.state.portfolio.cash


def test_the_report_and_risk_are_measured_from_the_marks() -> None:
    valued, unstated = run(), run(None)
    report = valued.state.analytics.reports[-1]
    steps = [BY_HAND[WED], BY_HAND[MID], BY_HAND[LATE], BY_HAND[FIXED], BY_HAND[AFTER]]
    by_hand = [float(after / before - 1) for before, after in itertools.pairwise(steps)]
    # The fixing is applied at its own instant, an hour before that day's quote.
    assert report.returns.period_returns[-5:] == pytest.approx([*by_hand[:3], 0.0, 0.0], abs=1e-12)
    assert report.drawdowns.max_drawdown == pytest.approx(
        float((BY_HAND[MID] - BY_HAND[LATE]) / BY_HAND[MID]), abs=1e-12
    )
    flat = unstated.state.analytics.reports[-1]
    assert flat.drawdowns.max_drawdown < report.drawdowns.max_drawdown
    assert report.risk.annualized_volatility is not None
    assert flat.risk.annualized_volatility is not None
    assert report.risk.annualized_volatility > flat.risk.annualized_volatility
    # Risk marks the same net asset value, so its peak is the mid-July mark.
    assert valued.state.risk.peak_nav == BY_HAND[MID]
    assert valued.state.risk.current_nav == BY_HAND[AFTER]
    assert unstated.state.risk.peak_nav == BY_HAND[AFTER]


def test_a_drawdown_limit_sees_the_loss_a_forward_carries() -> None:
    """At 30 July the account is 0.615% below its peak: past a limit of half a percent."""

    for policy, fills in ((FACE, 1), (None, 2)):
        trader = Buyer(WED, LATE)
        result = run(policy, trader, drawdown="0.005")
        assert len(result.fills) == fills
        refused = [v.rule for d in result.state.risk.history for v in d.violations]
        assert refused == (["DrawdownLimit"] if fills == 1 else [])
        assert len(trader.rejections) == 2 - fills


class Hedged(Buyer):
    """The NDF, and 19,980 shares sold short beside it on the same day."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if (event.quote.asset_id, event.quote.timestamp) == (SHORTED.asset_id, WED):
            return (Intent("S", SHORTED.asset_id, D("-19980"), timestamp=WED),)
        return super().on_quote(context, event)


#: 19,980 shares at 100.00 require 1,998,000.00, their whole value.
SHORTED = InstrumentRecord(
    "ACME",
    AssetType.EQUITY,
    "XNAS",
    "USD",
    margin=MarginTerms(MarginBasis.VALUE_RATE, D("1"), D("1")),
)


def test_a_forwards_loss_is_what_calls_a_margin_accounts_margin() -> None:
    """2,000,694.00 covers the short; less the 30 July mark's 6,024.10 it does not.

    2,000,694.00 is the 2,001,194.00 above less the short sale's own 500.00
    commission. Nothing about the short changes between the two days.
    """

    wide = D("100000000")
    quotes = [quote(NDF.asset_id, at, D(mid)) for at, mid in MARKS]
    quotes += [quote(SHORTED.asset_id, at, D("100")) for at, _ in MARKS]
    dataset = MarketDataset.of("HEDGED", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))

    def called(policy: ForwardValuationPolicy | None) -> list[MarginCall]:
        base = config(policy)
        pipeline = replace(
            base.pipeline,
            instruments=registry_of(NDF, SHORTED),
            budget=replace(
                base.pipeline.budget,
                global_capital=wide,
                maximum_exposure=wide,
                strategy_budgets={"S": wide},
            ),
            risk_limits=replace(base.pipeline.risk_limits, margin=MarginLimit(wide)),
        )
        result = BacktestEngine.run(
            replace(base, pipeline=pipeline),
            dataset,
            running_strategy_state("S", Hedged()),
            context_factory,
            schedule=schedule(),
        )
        assert {f.quantity for f in result.fills[:2]} == {D("19980"), D("1000000")}
        return [e for e in result.state.risk.events if isinstance(e, MarginCall)]

    assert called(None) == []
    call = called(FACE)[0]
    assert (call.timestamp, call.equity) == (LATE, D("1994669.90"))
    assert call.maintenance_requirement == D("1998000.00") and call.orders


def paused_at(
    policy: ForwardValuationPolicy | None, records: int, inputs: RunSchedule | None = None
) -> PausedReplay:
    paused = ReplayBacktest.run(
        config(policy),
        DATASET,
        running_strategy_state("S", Buyer()),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == records,
        schedule=inputs or schedule(),
    )
    assert isinstance(paused, PausedReplay)
    return paused


def test_a_discounting_policy_values_the_payment_at_what_it_is_worth_now() -> None:
    factors = tuple(
        SettlementDiscounts.of("USD", {VALUE: D(factor)}, at, "a desk's curve")
        for at, factor in ((WED, "0.9960"), (MID, "0.9975"), (LATE, "0.9991"))
    )
    discounting = replace(FACE, discounted=True)
    points = equity(run(discounting, inputs=schedule(discounts=factors)))
    # 531,250 / 84.03125 x 0.9975 = 6,306.247...; -500,000 / 83 x 0.9991 = -6,018.674...
    assert points[MID] == D("2001194.00") + D("6306.25")
    assert points[LATE] == D("2001194.00") - D("6018.67")
    assert points[FIXED] == BY_HAND[FIXED]


# --------------------------------------------------------------------------- #
# A deal that could not be valued, and a valuation that loses its input
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("policy", "curves", "why"),
    [
        (FACE, (), "No forward curve for USD/INR"),
        (FACE, CURVES[1:], "No forward curve for USD/INR"),
        (
            FACE,
            (curve(WED, {date(2025, 7, 7): "83.30", date(2025, 8, 6): "83.49"}),),
            "does not reach 2025-08-07",
        ),
        (
            replace(FACE, interpolation=ForwardInterpolation.EXACT),
            (curve(WED, {date(2025, 7, 7): "83.30", date(2025, 8, 8): "83.51"}),),
            "between 2025-07-07 and 2025-08-08",
        ),
        (
            replace(FACE, max_age_seconds=3600.0),
            (replace(CURVES[0], as_of=WED - 3601),),
            "tolerates 3600s",
        ),
        (replace(FACE, discounted=True), CURVES, "No discount factors for USD"),
    ],
    ids=["no curve", "a later curve", "too short", "between, exact", "stale", "no factors"],
)
def test_an_order_whose_deal_could_not_be_valued_is_refused_before_it_exists(
    policy: ForwardValuationPolicy, curves: tuple[FxForwardCurve, ...], why: str
) -> None:
    trader = Buyer()
    result = run(policy, trader, schedule(curves, fixed=False))
    (reason,) = trader.rejections
    assert why in reason and "is valued before it settles" in reason and "2025-08-07" in reason
    assert not list(result.state.oms.orders.orders()) and result.fills == ()
    # Nothing was dealt, and the refusal is the strategy's to act on: the run goes on.
    assert equity(result)[AFTER] == CASH + D("1200.00")
    # The same order, in an account that states nothing, trades as it always did.
    assert len(run(None, inputs=schedule(curves)).fills) == 1


def test_a_deal_worth_a_third_currency_needs_that_currencys_rate_before_the_order_exists() -> None:
    """A euro account's USD/INR deal is worth dollars: with no USD/EUR rate, there is no order.

    The rupee rate alone is what its price, its commission and risk need.
    """

    def euros(rates: list[FxRate], trader: Buyer) -> BacktestResult:
        base = config(FACE)
        pipeline = replace(
            base.pipeline,
            account=Account("acct", "EUR", "euros", 1.0, forwards=FACE),
            budget=base.pipeline.budget.in_currency("EUR"),
            currency="EUR",
            also_settles=frozenset({"USD", "INR"}),
        )
        return BacktestEngine.run(
            replace(base, pipeline=pipeline),
            MarketDataset.of("NDF", [record.payload for record in DATASET.records[:3]]),
            running_strategy_state("S", trader),
            context_factory,
            schedule=RunSchedule.of(
                rates=rates, fundings=[Funding(D("100000"), "INR", 1.5)], forwards=CURVES
            ),
        )

    rupee, dollar = (
        FxRate(c, "EUR", D(r), 1.0, "test") for c, r in (("INR", "0.0102"), ("USD", "0.85"))
    )
    refused = Buyer()
    assert euros([rupee], refused).fills == ()
    (reason,) = refused.rejections
    assert "No rate for USD/EUR" in reason and "is valued before it settles" in reason

    dealt = Buyer()
    result = euros([rupee, dollar], dealt)
    assert len(result.fills) == 1 and dealt.rejections == []
    # 6,322.05 USD at 0.85, over 2,000,000.00 EUR and 99,500 INR at 0.0102.
    at_mid = [p.total_equity for p in result.state.portfolio_snapshots if p.timestamp == MID]
    assert at_mid[-1] == CASH + D("1014.90") + D("5373.74")


def test_a_curve_gone_stale_stops_the_run_as_a_stale_rate_does() -> None:
    """The deal is dealt on a fresh curve; two weeks later the policy's hour has passed."""

    fresh_once = schedule(curves=CURVES[:1])
    with pytest.raises(StaleRateError, match=r"USD/INR forward curve is .* tolerates 3600s"):
        run(replace(FACE, max_age_seconds=3600.0), inputs=fresh_once)
    # With no limit stated, the first curve values the deal throughout.
    kept = equity(run(FACE, inputs=fresh_once))
    assert kept[MID] == kept[LATE] == BY_HAND[WED]


class Patient(Buyer):
    """Asks for the NDF on 2 July at 83.10 or better, and waits for it."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        terms = OrderTerms(OrderType.LIMIT, D("83.10"), time_in_force=TimeInForce.GTC)
        return [replace(intent, terms=terms) for intent in super().on_quote(context, event)]


def test_an_order_that_waits_is_checked_when_placed_and_its_deal_valued_when_filled() -> None:
    """Placed on 2 July for 7 August, and filled on 30 July at its limit, for 1 September.

    When the curve that arrived that day ends in August, the deal its fill makes
    cannot be valued: the run stops there, as it does for a held position with
    no rate, rather than report an equity that leaves the deal out.
    """

    short = curve(LATE, {VALUE: "83.00", date(2025, 8, 29): "83.19"})
    waiting = schedule((*CURVES[:2], short), fixed=False)
    assert len(run(None, Patient(), waiting).fills) == 1
    with pytest.raises(MissingForwardError, match="does not reach 2025-09-01"):
        run(FACE, Patient(), waiting)
    filled = run(FACE, Patient(), schedule(fixed=False))
    assert [f.price for f in filled.fills] == [D("83.10")]
    # 1,000,000 x (83.20 - 83.10) / 83.20 = 1,201.92.
    assert equity(filled)[LATE] == D("2001194.00") + D("1201.92")


# --------------------------------------------------------------------------- #
# A deliverable forward, and a swap
# --------------------------------------------------------------------------- #

DELIVERED = replace(FACE, deliverable=True)
OCTOBER = date(2025, 10, 7)
EUROS = (
    FxForwardCurve.of("EUR", "USD", {OCTOBER: D("1.0912")}, WED, "a dealer's outrights"),
    FxForwardCurve.of(
        "EUR",
        "USD",
        {date(2025, 7, 17): D("1.1000"), date(2025, 10, 17): D("1.1092")},
        MID,
        "a dealer's outrights",
    ),
)
SETTLED = booking.utc(7, 10)


def euro_run(
    policy: ForwardValuationPolicy | None,
    trader: BaseStrategy,
    curves: tuple[FxForwardCurve, ...] = EUROS,
) -> BacktestResult:
    base = config(policy)
    pipeline = replace(
        base.pipeline,
        instruments=registry_of(booking.SPOT, booking.FORWARD),
        calendars=booking.CALENDARS,
        also_settles=frozenset({"EUR"}),
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("25"))),
        budget=replace(
            base.pipeline.budget,
            global_capital=D("5000000"),
            maximum_exposure=D("50000000"),
            strategy_budgets={"S": D("5000000")},
        ),
    )
    prices = {WED: ("1.0900", "1.0912"), MID: ("1.0995", "1.1082"), SETTLED: ("1.1010", "1.1100")}
    quotes = [
        quote(record.asset_id, at, D(mid))
        for at, mids in prices.items()
        for record, mid in zip((booking.SPOT, booking.FORWARD), mids, strict=True)
    ]
    return BacktestEngine.run(
        replace(base, pipeline=pipeline),
        MarketDataset.of("EUROS", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id))),
        running_strategy_state("S", trader),
        context_factory,
        schedule=RunSchedule.of(
            rates=[FxRate("EUR", "USD", D(mids[0]), at, "spot") for at, mids in prices.items()],
            forwards=curves,
        ),
    )


def last_points(result: BacktestResult) -> dict[float, Decimal]:
    return {p.timestamp: p.total_equity for p in result.state.portfolio_snapshots}


def test_a_deliverable_forward_is_valued_at_its_forward_until_its_value_date() -> None:
    """1,000,000 euros bought at 1.0912 for 7 October, 25.00 dollars of commission.

    On 15 July the curve gives 1.1000 + 0.0092 x 82 / 92 = 1.1082 for it:
    17,000.00 dollars. At spot, 1.0995, its two amounts are worth 8,300.00. On
    7 October it has settled, and both say what the euros are worth at spot.
    """

    plan = {(WED, booking.FORWARD.asset_id): D("1000000")}
    valued = last_points(euro_run(DELIVERED, booking.Trader(plan)))
    at_spot = last_points(euro_run(None, booking.Trader(plan)))
    paid = CASH - D("25.00")
    assert (valued[WED], at_spot[WED]) == (paid, paid - D("1200.00"))
    assert (valued[MID], at_spot[MID]) == (paid + D("17000.00"), paid + D("8300.00"))
    assert valued[SETTLED] == at_spot[SETTLED] == paid + D("9800.00")
    # A policy for non-deliverable forwards alone leaves a deliverable one at spot, so
    # an order for one needs no curve.
    assert last_points(euro_run(FACE, booking.Trader(plan), curves=())) == at_spot


class Swapper(BaseStrategy):
    """Sells the euros spot and buys them back forward, as one package, on 2 July."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        last = max(booking.SPOT.asset_id, booking.FORWARD.asset_id)
        if (event.quote.timestamp, event.quote.asset_id) != (WED, last):
            return ()
        legs = (Leg(booking.SPOT.asset_id, D("1")), Leg(booking.FORWARD.asset_id, D("-1")))
        return (
            Intent(
                "S",
                "SWAP",
                D("1000000"),
                terms=MARKET,
                timestamp=WED,
                kind=IntentKind.PACKAGE,
                legs=legs,
            ),
        )


def test_a_swaps_far_leg_is_valued_and_a_swap_with_no_curve_for_it_is_refused_whole() -> None:
    """Euros bought at 1.0900 and sold forward at 1.0912, 25.00 a leg.

    On 15 July the euros held are worth 1,099,500.00 at spot and the forward
    -17,000.00: 9,500.00 - 17,000.00 = -7,500.00 since the deal.
    """

    result = euro_run(DELIVERED, Swapper())
    assert len(result.fills) == 2
    assert last_points(result)[MID] == CASH - D("50.00") - D("7500.00")

    refused = euro_run(DELIVERED, Swapper(), curves=())
    assert refused.fills == ()
    (event,) = [e for e in refused.state.strategy.events if isinstance(e, PackageRefused)]
    assert f"Leg {booking.FORWARD.asset_id}" in event.reason
    assert "is valued before it settles" in event.reason and "2025-10-07" in event.reason


# --------------------------------------------------------------------------- #
# Recorded, restored, stressed
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("records", [1, 2, 3, 4])
@pytest.mark.parametrize("kept", [False, True], ids=["a curve a day", "one curve, kept"])
def test_a_run_paused_with_its_forward_open_continues_to_the_same_result(
    records: int, kept: bool
) -> None:
    """Whatever a curve or a factor was last, the resumed run still holds it.

    With a curve each day the next one replaces what the pause carried. With one
    curve and one set of factors for the whole run, 2 July's are what values the
    deal on 15 and 30 July, on whichever side of the pause those fall.
    """

    policy, inputs = FACE, schedule()
    if kept:
        factors = SettlementDiscounts.of("USD", {VALUE: D("0.9960")}, WED, "a desk's curve")
        policy = replace(FACE, discounted=True)
        inputs = schedule((replace(CURVES[1], as_of=WED),), (factors,))
    whole = ReplayBacktest.run(
        config(policy),
        DATASET,
        running_strategy_state("S", Buyer()),
        context_factory,
        schedule=inputs,
    )
    paused = paused_at(policy, records, inputs)
    text = serialize(capture_replay(paused))
    payload = deserialize(text)
    assert payload["run"]["pipeline"]["schema_version"] == 10
    assert payload["run"]["pipeline"]["portfolio"]["schema_version"] == 6
    configured = paused.run.config
    objects = RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=configured.pipeline.sizing_model,
            simulator=configured.pipeline.simulator,
            strategies={"S": Buyer()},
            instruments=configured.pipeline.instruments,
        ),
        fill_policy=configured.fill_policy,
    )
    restored = restore_replay(replay_from_primitives(payload), objects, DATASET, schedule=inputs)
    assert serialize(capture_replay(restored)) == text
    finished = ReplayBacktest.resume(restored, context_factory)
    assert finished.backtest.state.portfolio_snapshots == whole.backtest.state.portfolio_snapshots
    assert digest_run(finished.backtest).result_id == digest_run(whole.backtest).result_id


def test_the_run_records_the_policy_and_the_curves_it_was_valued_at() -> None:
    valued, unstated = run(), run(None)
    assert digest_run(valued).result_id != digest_run(unstated).result_id
    (sentence,) = valued.execution_assumptions.venue_conditions
    assert sentence == FACE.statement
    assert unstated.execution_assumptions.venue_conditions == ()

    provenance = run_provenance(valued, schedule=schedule())
    assert verify_provenance(valued, provenance, schedule()) is ScheduleVerification.VERIFIED
    moved = curve(LATE, {VALUE: "83.01"})
    with pytest.raises(ProvenanceError):
        verify_provenance(valued, provenance, schedule(curves=(*CURVES[:2], moved)))


def test_a_captured_series_reads_the_marked_equity() -> None:
    """What evaluates a strategy reads the run's own equity points, marks included."""

    extractor = ReturnExtractor(
        EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.REFUSE
    )
    captured = run_captured(
        config(FACE),
        DATASET,
        running_strategy_state("S", Buyer()),
        context_factory,
        schedule=schedule(),
        capture=CaptureSpec(extractor, trace=False),
    )
    returns = [value for value in captured.record.returns if value]
    steps = [CASH, BY_HAND[WED], BY_HAND[MID], BY_HAND[LATE], BY_HAND[FIXED]]
    assert returns[-3:] == pytest.approx(
        [float(after / before - 1) for before, after in itertools.pairwise(steps[1:])], abs=1e-15
    )
    assert digest_run(captured.result).result_id == digest_run(run()).result_id


def test_the_final_valuation_names_each_input_it_used() -> None:
    state = paused_at(FACE, 2).run.pipeline.portfolio
    table = FxRates.of([SPOT], forwards=[CURVES[1]])
    snapshot = PortfolioValuation.snapshot(state, MID, "USD", table)
    (mark,) = snapshot.forward_marks
    assert (mark.forward.rate, mark.forward.interpolated) == (D("84.03125"), True)
    assert (mark.forward.as_of, mark.forward.source) == (MID, "a dealer's outrights")
    assert snapshot.pending_value == mark.value == D("6322.05") == snapshot.unrealized_pnl
    assert snapshot.equity == BY_HAND[MID] and snapshot.rate_sources == (
        "a dealer's outrights",
        "test",
    )


def test_a_rate_shock_moves_the_pairs_forwards_with_its_spot() -> None:
    """Every point of July's curves 5% higher: the mid-July forward is 88.2328125."""

    shock = RateShock("USD", "INR", MID, LATE, D("0.05"))
    dataset, moved = stressed(DATASET, schedule(), StressScenario("rupee", (shock,)))
    assert dataset == DATASET
    result = BacktestEngine.run(
        config(FACE),
        DATASET,
        running_strategy_state("S", Buyer()),
        context_factory,
        schedule=moved,
    )
    points = equity(result)
    assert points[WED] == BY_HAND[WED]
    # 1,000,000 x (88.2328125 - 83.50) / 88.2328125 = 53,640.05
    assert points[MID] == D("2001194.00") + D("53640.05")
    # 1,000,000 x (87.15 - 83.50) / 87.15 = 41,881.81
    assert points[LATE] == D("2001194.00") + D("41881.81")


def test_a_rate_shock_moves_no_other_pairs_forwards_and_no_other_days() -> None:
    inputs = schedule((*CURVES, *EUROS))
    shock = RateShock("USD", "INR", MID, MID, D("0.05"))
    _, moved = stressed(DATASET, inputs, StressScenario("one day of the rupee", (shock,)))
    before, after = (
        {(e.item.pair, e.at): e.item for e in s.entries if e.kind is ScheduleKind.FORWARDS}
        for s in (inputs, moved)
    )
    assert before.keys() == after.keys() and len(before) == 5
    assert [k for k in before if before[k] != after[k]] == [(("USD", "INR"), MID)]


def test_an_open_book_asks_no_more_of_its_market() -> None:
    """A second asset's quotes move nothing the marks rest on: only curves and rates do."""

    other = InstrumentRecord("ACME", AssetType.EQUITY, "XNAS", "USD")
    assert other.asset_id != NDF.asset_id
    quoted = [quote(NDF.asset_id, at, D(mid)) for at, mid in MARKS]
    quoted += [quote(other.asset_id, at, D("50")) for at, _ in MARKS]
    result = BacktestEngine.run(
        replace(
            config(FACE),
            pipeline=replace(config(FACE).pipeline, instruments=registry_of(NDF, other)),
        ),
        MarketDataset.of("TWO", sorted(quoted, key=lambda q: (q.timestamp, q.asset_id))),
        running_strategy_state("S", Buyer()),
        context_factory,
        schedule=schedule(),
    )
    assert equity(result) == BY_HAND
