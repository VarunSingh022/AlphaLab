"""
AlphaLab Examples
=================

Example 96 : Value and Margin Forwards Before They Settle

Difficulty : Advanced

Estimated Time : 15 minutes

Prerequisites
-------------

✓ Example 84 (a book of FX forwards)

Topics
------

• A dealer's margin agreement stated on the account: what it asks for each pair,
  its threshold, what it moves, and what it does when a call is not paid
  (``FxMarginAgreement``, ADR-0085)
• Forwards valued every day at supplied forward rates, a non-deliverable one too
  (``ForwardValuationPolicy``, ADR-0084)
• Collateral posted, called and returned beside the cash, and the interest a
  dealer pays on it
• The same two deals on two accounts, one with the cash for its calls and one
  without

What this shows
---------------

On 2 July 2025 a dollar account buys a million euros forward and sells a million
dollars forward against the rupee, both to 30 September. Neither costs anything
to deal. The dollar then rises for six weeks and gives it back.

* **An account with no agreement pays for a deal in full**, so 200,000 dollars
  cannot buy a million euros, and the order is refused. The rupee deal exchanges
  nothing before its fixing, and is dealt with nothing asked for it.
* **An account that states its dealer's terms posts margin instead.** Each day
  the dealer reads what the deals have lost, calls for more below its
  maintenance requirement, and returns what lies beyond its initial one. The
  example works each call out by hand from the prices and compares.
* **An account that cannot pay a call is closed out.** With 120,000 dollars the
  same two deals are cut back on 8 August, at a loss the recovery undoes for
  the account that held on. A backtest that leaves the margin out reports one
  result for both.

The terms are an example's, not a market's: no dealer offers these, and the
engine has no default for any of them. The prices are **synthetic**, straight
lines between stated points. Nothing here says whether either deal pays.

Run

    python examples/96_value_and_margin_forwards_before_they_settle.py
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from typing import Any

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    ExecutionMode,
    MarketDataset,
    RunConfig,
    RunSchedule,
    ScheduledFixing,
)
from alphalab.backtesting.schedule import DailyAccrual, DailyInterest, ScheduledInterest
from alphalab.conventions import DayCount
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument import FxKind, FxTerms, FxValueDateRule, InstrumentRecord, NdfFixing
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.market.quote import Quote
from alphalab.portfolio import (
    Account,
    BalanceBasis,
    FinancingTier,
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxCloseOut,
    FxForwardCurve,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
)
from alphalab.portfolio.events import CollateralMoved
from alphalab.portfolio.fx import FxRate
from alphalab.portfolio.fx_research import ForwardTerms, covered_forward_rate
from alphalab.portfolio.types import TransactionType
from alphalab.risk import FxMarginCall
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.runtime.calendars import VenueCalendars
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.strategy.context import (
    NoMarket,
    NoOrders,
    NoPortfolio,
    NoRiskView,
    StrategyContext,
)
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

STRATEGY_ID = "two-forwards"
MILLION = Decimal("1000000")
ZERO = Decimal("0")
DEALT, FIXED, VALUED, LAST = (
    date(2025, 7, 2),
    date(2025, 9, 26),
    date(2025, 9, 30),
    date(2025, 10, 1),
)

# --------------------------------------------------------------------------- #
# The two deals
# --------------------------------------------------------------------------- #


def _weekdays(calendar_id: str, zone: str, *holidays: date) -> MarketCalendar:
    sessions = dict.fromkeys(range(5), (SessionWindow(time(0, 0), time(23, 0)),))
    return MarketCalendar(calendar_id, zone, sessions, frozenset(holidays))


CALENDARS = VenueCalendars(
    {
        "XFXV": _weekdays("XFXV", "UTC"),
        "TARGET": _weekdays("TARGET", "Europe/Brussels"),
        "USNY": _weekdays("USNY", "America/New_York", date(2025, 7, 4), date(2025, 9, 1)),
        "XBOM": _weekdays("XBOM", "Asia/Kolkata", date(2025, 8, 15), date(2025, 8, 27)),
    }
)
SOURCE = "the example's rupee fixing"
EURO = InstrumentRecord(
    "EURUSD30SEP",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms(
        "EUR",
        "USD",
        FxKind.FORWARD,
        FxValueDateRule(2, ("TARGET",), ("TARGET", "USNY"), outright=VALUED),
    ),
)
RUPEE = InstrumentRecord(
    "USDINR30SEP",
    AssetType.FOREX,
    "XFXV",
    "INR",
    terms=FxTerms(
        "USD",
        "INR",
        FxKind.NDF,
        FxValueDateRule(2, ("XBOM",), ("USNY", "XBOM"), outright=VALUED),
        NdfFixing("USD", 2, SOURCE),
    ),
)
#: The euro's spot: quoted to the end, so the run sees both deals settle. Not dealt.
SPOT = InstrumentRecord(
    "EURUSD",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms("EUR", "USD", FxKind.SPOT, FxValueDateRule(2, ("TARGET",), ("TARGET", "USNY"))),
)
#: Euros bought, and dollars sold against the rupee.
DEALS = {EURO.asset_id: MILLION, RUPEE.asset_id: -MILLION}

# --------------------------------------------------------------------------- #
# The terms: the dealer's, and how the account values what it dealt
# --------------------------------------------------------------------------- #

AGREEMENT = FxMarginAgreement(
    dealer="Example Dealer",
    currency="USD",
    rates=(
        FxMarginRate("EUR", "USD", initial=Decimal("0.04"), maintenance=Decimal("0.025")),
        FxMarginRate("USD", "INR", initial=Decimal("0.06"), maintenance=Decimal("0.04")),
    ),
    netting=FxNetting.PAIR,
    threshold=Decimal("25000"),
    dealer_threshold=None,  # the dealer posts nothing when the deals have gained
    minimum_transfer=Decimal("10000"),
    rounding=Decimal("1000"),
    close_out=FxCloseOut.REDUCE,
)
VALUATION = ForwardValuationPolicy(
    interpolation=ForwardInterpolation.EXACT,  # the curves quote 30 September itself
    discounted=False,
    deliverable=True,
    max_age_seconds=4 * 86_400.0,  # over a weekend, and no longer
)
#: A year's interest: what sets each forward, and what the dealer pays on collateral.
INTEREST = {"USD": 0.040, "EUR": 0.020, "INR": 0.065}
ON_COLLATERAL = Decimal("0.036")

# --------------------------------------------------------------------------- #
# Prices: synthetic, straight lines between stated points
# --------------------------------------------------------------------------- #

POINTS = {
    date(2025, 7, 2): ("1.1000", "84.00"),
    date(2025, 7, 18): ("1.0800", "85.00"),
    date(2025, 8, 1): ("1.0600", "86.00"),
    date(2025, 8, 15): ("1.0400", "87.00"),
    date(2025, 8, 29): ("1.0600", "86.20"),
    date(2025, 9, 12): ("1.0850", "85.00"),
    date(2025, 9, 26): ("1.1000", "84.40"),
    date(2025, 10, 1): ("1.1020", "84.40"),
}
PLACES = Decimal("0.00001")


@dataclass(frozen=True)
class Day:
    """One day's prices: each spot rate, and each forward to 30 September."""

    day: date
    at: float
    spots: Mapping[str, FxRate]
    forwards: Mapping[str, Decimal]


def _on(day: date, spots: Mapping[str, Decimal]) -> Day:
    at = datetime.combine(day, time(14, 0), UTC).timestamp()
    rates, forwards = {}, {}
    for (base, quote), record in ((("EUR", "USD"), EURO), (("USD", "INR"), RUPEE)):
        rate = FxRate(base, quote, spots[record.asset_id], at, "the example's synthetic spot")
        rates[record.asset_id] = rate
        if day < VALUED:
            carried = covered_forward_rate(
                rate,
                ForwardTerms(VALUED, day, INTEREST[base], INTEREST[quote], DayCount.ACT_360),
            )
            forwards[record.asset_id] = carried.rate.quantize(PLACES, ROUND_HALF_EVEN)
    return Day(day, at, rates, forwards)


def _days() -> list[Day]:
    out = []
    for (start, low), (end, high) in pairwise(POINTS.items()):
        day = start
        while day < end or day == end == LAST:
            if day.weekday() < 5:
                along = Decimal((day - start).days) / Decimal((end - start).days)
                spots = {
                    record.asset_id: (Decimal(a) + (Decimal(b) - Decimal(a)) * along).quantize(
                        PLACES, ROUND_HALF_EVEN
                    )
                    for record, a, b in zip((EURO, RUPEE), low, high, strict=True)
                }
                out.append(_on(day, spots))
            day += timedelta(days=1)
    return out


DAYS = _days()
BY_DAY = {item.day: item for item in DAYS}
#: When the rupee's fixing is published: before that day's prices.
NOON = datetime.combine(FIXED, time(12, 0), UTC).timestamp()


def _quote(record: InstrumentRecord, at: float, mid: Decimal) -> Quote:
    size = Decimal("100000000")
    return Quote(record.asset_id, at, mid, mid, size, size, "XFXV", record.currency)


def dataset() -> MarketDataset:
    """Each weekday's prices: each forward until it can no longer be dealt, and the euro's spot."""

    quotes = [_quote(SPOT, item.at, item.spots[EURO.asset_id].rate) for item in DAYS]
    quotes += [
        _quote(record, item.at, item.forwards[record.asset_id])
        for item in DAYS
        if item.day < FIXED
        for record in (EURO, RUPEE)
    ]
    return MarketDataset.of("EX96-FX", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))


def schedule() -> RunSchedule:
    """The rates, the forward curves, the rupee's fixing and the dealer's monthly interest."""

    month_ends = (DEALT, date(2025, 8, 1), date(2025, 9, 1), VALUED)
    return RunSchedule.of(
        rates=[
            rate
            for item in DAYS
            for rate in (item.spots[EURO.asset_id], item.spots[RUPEE.asset_id].inverse())
        ],
        forwards=[
            FxForwardCurve.of(
                *pair,
                {VALUED: item.forwards[record.asset_id]},
                item.at,
                "covered parity at the example's rates",
                derived=True,
            )
            for item in DAYS
            if item.forwards
            for pair, record in ((("EUR", "USD"), EURO), (("USD", "INR"), RUPEE))
        ],
        fixings=[
            ScheduledFixing(
                RUPEE.asset_id,
                replace(BY_DAY[FIXED].spots[RUPEE.asset_id], source=SOURCE, as_of=NOON),
                NOON,
            )
        ],
        interest=[
            DailyInterest(
                ScheduledInterest(
                    "USD",
                    start,
                    end,
                    datetime.combine(end, time(0, 0), UTC).timestamp(),
                    DayCount.ACT_360,
                    (FinancingTier(None, ON_COLLATERAL),),
                    ON_COLLATERAL,
                    basis=BalanceBasis.COLLATERAL,
                ),
                DailyAccrual("UTC", time(17, 0)),
            )
            for start, end in pairwise(month_ends)
        ],
    )


# --------------------------------------------------------------------------- #
# The strategy and the run
# --------------------------------------------------------------------------- #


class TwoForwards(BaseStrategy):
    """Asks for both deals on the first day, and keeps what it is told of a refusal."""

    def __init__(self) -> None:
        self.refusals: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        quote = event.quote
        if quote.timestamp != DAYS[0].at or quote.asset_id not in DEALS:
            return ()
        wanted = DEALS[quote.asset_id]
        return (Intent(STRATEGY_ID, quote.asset_id, wanted, timestamp=quote.timestamp),)

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.refusals.append(event.reason)
        return ()


def config(cash: Decimal, *agreements: FxMarginAgreement) -> RunConfig:
    ample = Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account(
                "ACC-EX96", "USD", "Example 96", 1.0, forwards=VALUATION, agreements=agreements
            ),
            starting_cash=cash,
            # What binds here is the account's cash, so every other limit is ample.
            budget=CapitalBudget(ample, ample, ZERO, {STRATEGY_ID: ample}, "USD"),
            allocation_constraints=AllocationConstraints(
                allow_shorting=True, enforce_integer_quantities=False
            ),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, ample),
                position=PositionLimit(ample, ample),
                exposure=ExposureLimit(ample, ample),
                leverage=LeverageLimit(ample),
                margin=MarginLimit(ample),
                daily_loss=DailyLossLimit(ample, "UTC"),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            # A forward's cost is in its price, and these prices have none added.
            simulator=ExecutionSimulator(commission_model=FixedCommission(ZERO)),
            instruments=register_instruments(InstrumentRegistry(), [EURO, RUPEE, SPOT]),
            calendars=CALENDARS,
            also_settles=frozenset({"EUR", "INR"}),
            fill_timing=FillTiming.SAME_EVENT,
        ),
        fill_policy=ImmediateFill(),
        seed=96,
        start_timestamp=DAYS[0].at - 1.0,
    )


class _Clock:
    def now(self) -> float:
        return 0.0


class _Logger:
    def info(self, msg: str) -> None: ...

    def error(self, msg: str) -> None: ...


def _context(strategy_id: str) -> StrategyContext:
    return StrategyContext(
        portfolio=NoPortfolio(),
        market=NoMarket(),
        clock=_Clock(),
        logger=_Logger(),
        risk_view=NoRiskView(),
        config={"strategy_id": strategy_id},
        orders=NoOrders(),
    )


def _running(strategy: BaseStrategy) -> RuntimeState:
    state = register_strategy(create_runtime(), STRATEGY_ID, strategy)
    entry = state.strategies[STRATEGY_ID]
    entry, _ = RuntimeSupervisor.configure(entry, {}, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"*"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(state, strategies={STRATEGY_ID: entry})


def run(cash: str, *agreements: FxMarginAgreement) -> tuple[BacktestResult, TwoForwards]:
    strategy = TwoForwards()
    result = BacktestEngine.run(
        config(Decimal(cash), *agreements),
        dataset(),
        _running(strategy),
        _context,
        schedule=schedule(),
    )
    return result, strategy


# --------------------------------------------------------------------------- #
# Reading a run: by hand, and from its record
# --------------------------------------------------------------------------- #


def worth(day: date) -> Decimal:
    """What the two whole deals are worth on ``day``, from the prices alone.

    The euros at their forward rate less what they were bought at. The dollars
    sold for rupees pay the difference between the two rates, in dollars.
    """

    now, then = BY_DAY[day].forwards, DAYS[0].forwards
    euros = MILLION * (now[EURO.asset_id] - then[EURO.asset_id])
    rupees = MILLION * (then[RUPEE.asset_id] - now[RUPEE.asset_id]) / now[RUPEE.asset_id]
    return euros + rupees


def asked(day: date) -> Decimal:
    """What the dealer's terms ask for the two whole deals on ``day``, in whole cents."""

    euros = MILLION * BY_DAY[day].spots[EURO.asset_id].rate
    claim = Decimal("0.04") * euros + Decimal("0.06") * MILLION - worth(day)
    return (claim - AGREEMENT.threshold).quantize(Decimal("0.01"), ROUND_HALF_EVEN)


def _day(at: float) -> date:
    return datetime.fromtimestamp(at, UTC).date()


def calls(result: BacktestResult) -> list[FxMarginCall]:
    return [event for event in result.state.risk.events if isinstance(event, FxMarginCall)]


def transfers(result: BacktestResult) -> list[CollateralMoved]:
    return [e for e in result.state.portfolio.events if isinstance(e, CollateralMoved)]


def equity(result: BacktestResult) -> dict[date, Decimal]:
    """Each day's last value of the account, in dollars."""

    return {_day(point.timestamp): point.total_equity for point in result.state.portfolio_snapshots}


def interest(result: BacktestResult) -> list[Decimal]:
    entries = result.state.portfolio.ledger.transactions
    return [entry.quantity for entry in entries if entry.type is TransactionType.INTEREST]


def show(result: BacktestResult) -> None:
    called = {_day(call.timestamp): call for call in calls(result)}
    values = equity(result)
    print("  day      asked for      moved     posted      account")
    for moved in transfers(result):
        day = _day(moved.timestamp)
        call = called.get(day)
        need = f"{call.initial_requirement:>12,.2f}" if call else " " * 12
        partly = call is not None and call.paid < call.called
        note = f"   of {call.called:,.0f} called for" if call is not None and partly else ""
        print(
            f"  {day:%d %b} {need} {moved.amount:>+10,.0f} {moved.posted:>10,.0f} "
            f"{values[day]:>12,.2f}{note}"
        )


def main() -> None:
    print("Example 96: two forwards to 30 September, on three accounts\n")

    unmargined, strategy = run("200000")
    print("1. No agreement: a deal is paid for in full")
    assert [fill.asset_id for fill in unmargined.fills] == [RUPEE.asset_id]
    print(f"  refused: {strategy.refusals[0].split(':')[0]}")
    print("  dealt: the rupee deal, which exchanges nothing, with nothing asked for it\n")

    kept, strategy = run("200000", AGREEMENT)
    assert strategy.refusals == [] and len(kept.fills) == 2
    print("2. The dealer's agreement, and 200,000 dollars: each call is paid")
    show(kept)
    for call in calls(kept):
        assert call.initial_requirement == asked(_day(call.timestamp))
        assert call.paid == call.called and call.orders == ()
        # Called for in whole thousands, enough to restore what is asked.
        beyond = (call.posted + call.called) - call.initial_requirement
        assert ZERO <= beyond < AGREEMENT.rounding
    print("  each figure asked for equals the one worked out from the prices alone")
    # Posting moves no equity: the account is worth its cash and its deals.
    values = equity(kept)
    paid = interest(kept)
    for item in DAYS:
        if DEALT <= item.day < date(2025, 8, 1):
            assert abs(values[item.day] - (Decimal("200000") + worth(item.day))) <= Decimal("0.01")
    print("  and the account is worth its cash and its deals, whatever is posted")
    held = {_day(moved.timestamp): moved.posted for moved in transfers(kept)}
    by_hand, day, balance = ZERO, DEALT, ZERO
    while day < VALUED:
        balance = held.get(day, balance)
        by_hand += balance * ON_COLLATERAL / 360
        day += timedelta(days=1)
    assert abs(sum(paid) - by_hand) <= Decimal("0.02")
    print(f"  the dealer paid {sum(paid):,.2f} of interest on what it held\n")

    short, _ = run("120000", AGREEMENT)
    print("3. The same agreement, and 120,000 dollars: a call that cannot be paid")
    show(short)
    unpaid = [call for call in calls(short) if call.paid < call.called]
    assert unpaid and unpaid[0].orders
    offsets = [fill for fill in short.fills if _day(fill.filled_at) != DEALT]
    for fill in offsets:
        name = {EURO.asset_id: "euros", RUPEE.asset_id: "dollars for rupees"}[fill.asset_id]
        side = "sold" if fill.side.value == "sell" else "bought"
        print(f"  {_day(fill.filled_at):%d %b}: {side} {fill.quantity:,.0f} {name} at {fill.price}")
    # REDUCE offsets the least that restores what is asked, in the order of the rates.
    first = unpaid[0]
    excess = first.initial_requirement - first.posted - first.paid
    freed = Decimal("0.04") * BY_DAY[_day(first.timestamp)].spots[EURO.asset_id].rate
    least = excess / freed
    assert abs(offsets[0].quantity - least) < 1 and offsets[0].asset_id == EURO.asset_id
    assert least.to_integral_value(ROUND_CEILING) >= offsets[0].quantity

    ends = {name: equity(result)[LAST] for name, result in (("kept", kept), ("short", short))}
    print("\nwhat each account made of the same two deals, by 1 October:")
    print(f"  with the cash for every call:  {ends['kept'] - Decimal('200000'):>+12,.2f}")
    print(f"  closed out on the way:         {ends['short'] - Decimal('120000'):>+12,.2f}")
    for result in (kept, short):
        assert result.state.portfolio.cash.posted == {}  # everything returned
    print("\nThe prices are synthetic and the terms an example's: neither is a market's.")


if __name__ == "__main__":
    main()
