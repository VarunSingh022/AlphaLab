"""Example 88's book, defined where every name and number is stated (ADR-0077, plan S-14).

A dollar account holds a cross-market, multi-asset book through 2025: two
equities in each of New York, London and Tokyo, a two-year US Treasury note,
and a December index future. Every month it is constructed at minimum
variance, in dollars, certified. Its currency is hedged in two places, as
ADR-0077 has it:

* **the construction** reads every foreign asset's weekly return in its own
  currency, the currency's move hedged away;
* **a hedging rule** beside it keeps each foreign currency's net exposure --
  its cash, its pending forward legs and its shares -- within a stated
  tolerance of nothing, by forwards dealt on each pair's line to a value date
  after the year's last close. The forwards are what they are: two currencies
  each, pending, and no position.

Everything it turns on is stated here:

* the calendars: the synthetic venues pack's, and a weekday FX venue;
* the instruments, and the spot pairs each foreign currency converts by;
* the prices and the rates, the forwards carried at stated interest rates;
* the model, the trigger, the capital, the hedging rule and its tolerance;
* the funding, limits, costs and fills, and the seed.

The markets are **synthetic**: random walks drawn with ``random()`` and
arithmetic alone, so every host draws the same bits. The calendars are the
pack's declaration, not a reference. Nothing here says whether hedging pays.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.analytics.risk_model import Classification, CovarianceMatrix
from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    ExecutionMode,
    MarketDataset,
    RunConfig,
    RunSchedule,
)
from alphalab.backtesting.schedule import Funding
from alphalab.common.order_terms import MARKET
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.terms import FutureTerms, FxKind, FxLine, FxTerms, FxValueDateRule
from alphalab.market.quote import Quote
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.account import Account
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExposureRange,
    GroupBound,
    MinimumVariance,
    SolverSettings,
    WeightBounds,
)
from alphalab.rebalancing import (
    CalendarTrigger,
    CurrencyConversion,
    FixedCapital,
    Period,
    RebalanceExecution,
    RebalanceView,
    RebalancingStrategy,
)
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
from alphalab.runtime.calendars import VenueCalendars, session_close
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.strategy import DiscardingLogger, FixedClock, context_factory, start_strategy
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime
from alphalab.strategy.state import RuntimeState

CONSTRUCTION_ID = "S14-CONSTRUCTION"
HEDGER_ID = "S14-HEDGE"
FIRST = date(2025, 1, 2)
LAST = date(2025, 11, 28)
ZONE = "America/New_York"
ONE = LotSpecification(Decimal("1"), Decimal("1"))
#: What the construction's weights are fractions of: the mandate, in dollars.
CAPITAL = Decimal("10000000")
#: The account's funding, in each currency it settles.
START_CASH = Decimal("5500000")
FUNDING = {"GBP": Decimal("2600000"), "JPY": Decimal("500000000")}
#: The rates each forward is carried at, annual and simple.
RATES = {"USD": 0.045, "GBP": 0.0475, "JPY": 0.005}

# --------------------------------------------------------------------------- #
# The calendars
# --------------------------------------------------------------------------- #

PACK = load_pack(Path(__file__).resolve().parent / "data" / "packs" / "synthetic_venues_2025.json")
MARKETS = {cid: calendar_from_pack(PACK, cid) for cid in ("XNYS", "XLON", "XTKS")}
#: The FX venue the pairs are quoted and dealt on: open every weekday, in UTC.
FX_VENUE = MarketCalendar(
    "XFXV", "UTC", dict.fromkeys(range(5), (SessionWindow(time(0, 0), time(23, 0)),))
)
CALENDARS = VenueCalendars({**MARKETS, "XFXV": FX_VENUE})


def _closes(calendar: MarketCalendar) -> tuple[float, ...]:
    out, day = [], FIRST
    while day <= LAST:
        if calendar.is_trading_day(day):
            out.append(session_close(calendar, day))
        day += timedelta(days=1)
    return tuple(out)


CLOSES = {cid: _closes(calendar) for cid, calendar in MARKETS.items()}
#: Each FX quote: 15:00 UTC on each weekday, before New York's and London's closes.
FX_INSTANTS = tuple(
    datetime.combine(FIRST + timedelta(days=n), time(15), tzinfo=UTC).timestamp()
    for n in range((LAST - FIRST).days + 1)
    if (FIRST + timedelta(days=n)).weekday() < 5
)

# --------------------------------------------------------------------------- #
# The instruments
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Asset:
    """One instrument the construction may hold, and how its prices are drawn.

    Attributes:
        record: Its declaration.
        calendar_id: Where it trades, and so when it is quoted.
        start: Its price on the first day.
        beta: Its loading on its market's walk.
        volatility: Its own daily volatility, beyond the market's.
    """

    record: InstrumentRecord
    calendar_id: str
    start: float
    beta: float
    volatility: float


def _equity(symbol: str, calendar_id: str, currency: str, start: float, beta: float) -> Asset:
    record = InstrumentRecord(symbol, AssetType.EQUITY, calendar_id, currency)
    return Asset(record, calendar_id, start, beta, 0.008)


NOTE = InstrumentRecord(
    "UST-2027-11",
    AssetType.BOND,
    "XNYS",
    "USD",
    economics=InstrumentEconomics(Decimal("0.01"), SettlementModel.CASH_EQUITY, lot=ONE),
    last_trade_at=datetime(2027, 11, 30, 21, tzinfo=UTC).timestamp(),
)
EXPIRY = session_close(MARKETS["XNYS"], date(2025, 12, 19))
FUTURE = InstrumentRecord(
    "USX-2025-12",
    AssetType.FUTURE,
    "XNYS",
    "USD",
    economics=InstrumentEconomics(Decimal("50"), SettlementModel.FUTURES_VARIATION, lot=ONE),
    last_trade_at=EXPIRY,
    terms=FutureTerms(SettlementStyle.CASH, None),
)
ASSETS = (
    _equity("USA1", "XNYS", "USD", 180.0, 1.1),
    _equity("USA2", "XNYS", "USD", 95.0, 0.8),
    _equity("UKA1", "XLON", "GBP", 32.0, 1.0),
    _equity("UKA2", "XLON", "GBP", 14.5, 0.7),
    _equity("JPA1", "XTKS", "JPY", 4200.0, 1.2),
    _equity("JPA2", "XTKS", "JPY", 1650.0, 0.9),
    # The note per 100 of face; the future in index points, carried to its expiry.
    Asset(NOTE, "XNYS", 99.25, 0.0, 0.0),
    Asset(FUTURE, "XNYS", 5950.0, 1.0, 0.0),
)
BY_ID = {asset.record.asset_id: asset for asset in ASSETS}
UNIVERSE = tuple(sorted(BY_ID))


def _pair(base: str, quote: str, kind: FxKind, counted: str, **rule: Any) -> InstrumentRecord:
    dates = FxValueDateRule(2, (counted,), (counted, "XNYS"), **rule)
    forward = kind is FxKind.FORWARD
    line = None
    if forward:
        # Each forward may owe the foreign currency: a hedge sells it forward.
        owed = base if base != "USD" else quote
        line = FxLine(owed, Decimal("8000000") if owed == "GBP" else Decimal("1500000000"))
    return InstrumentRecord(
        f"{base}{quote}{'-FWD' if forward else ''}",
        AssetType.FOREX,
        "XFXV",
        quote,
        terms=FxTerms(base, quote, kind, dates, line=line),
    )


#: The value date every hedge is dealt to: after the year's last close.
VALUE_DATE = date(2025, 12, 17)
GBPUSD = _pair("GBP", "USD", FxKind.SPOT, "XLON")
USDJPY = _pair("USD", "JPY", FxKind.SPOT, "XTKS")
GBPUSD_FORWARD = _pair("GBP", "USD", FxKind.FORWARD, "XLON", outright=VALUE_DATE)
USDJPY_FORWARD = _pair("USD", "JPY", FxKind.FORWARD, "XTKS", outright=VALUE_DATE)
CONVERSION = CurrencyConversion("USD", {"GBP": GBPUSD.asset_id, "JPY": USDJPY.asset_id})
INSTRUMENTS: InstrumentRegistry = register_instruments(
    InstrumentRegistry(),
    (*(a.record for a in ASSETS), GBPUSD, USDJPY, GBPUSD_FORWARD, USDJPY_FORWARD),
)

# --------------------------------------------------------------------------- #
# The prices
# --------------------------------------------------------------------------- #

_ROOT_THREE = 1.7320508075688772
_YEAR = 365.25 * 86400


def _on(value: float, places: str) -> Decimal:
    return Decimal(repr(value)).quantize(Decimal(places), rounding=ROUND_HALF_EVEN)


def _walk(seed: int, steps: int, volatility: float, drift: float = 0.0) -> list[float]:
    """A walk's daily moves: uniform draws scaled to ``volatility``, arithmetic alone."""

    draws = random.Random(seed)
    return [drift + (2.0 * draws.random() - 1.0) * _ROOT_THREE * volatility for _ in range(steps)]


#: Each market's daily factor move.
FACTOR = {
    "XNYS": _walk(881, len(CLOSES["XNYS"]), 0.009, 0.0003),
    "XLON": _walk(882, len(CLOSES["XLON"]), 0.008, 0.0001),
    "XTKS": _walk(883, len(CLOSES["XTKS"]), 0.011, 0.0002),
}


def _asset_prices(asset: Asset, seed: int) -> dict[float, Decimal]:
    closes = CLOSES[asset.calendar_id]
    own = _walk(seed, len(closes), asset.volatility)
    out, level = {}, asset.start
    if asset.record is NOTE:
        # A yield walk, priced by a stated duration of 1.9: 100 less 1.9 x the move, in points.
        yields = _walk(seed, len(closes), 0.0004)
        moved = 0.0
        for at, step in zip(closes, yields, strict=True):
            out[at] = _on(asset.start - 190.0 * moved, "0.001")
            moved += step
        return out
    for at, factor, idiosyncratic in zip(closes, FACTOR[asset.calendar_id], own, strict=True):
        if asset.record is FUTURE:
            # The index carried to the contract's expiry at a stated 1.2% a year.
            years = (EXPIRY - at) / _YEAR
            out[at] = _tick(level * (1.0 + 0.012 * years), Decimal("0.25"))
        else:
            out[at] = _on(level, "0.01" if asset.record.currency != "JPY" else "1")
        level *= 1.0 + asset.beta * factor + idiosyncratic
    return out


def _tick(value: float, tick: Decimal) -> Decimal:
    return (Decimal(repr(value)) / tick).to_integral_value(ROUND_HALF_EVEN) * tick


PRICES = {asset.record.asset_id: _asset_prices(asset, 890 + i) for i, asset in enumerate(ASSETS)}


def _spots() -> dict[str, list[Decimal]]:
    gbp = _walk(884, len(FX_INSTANTS), 0.0045)
    jpy = _walk(885, len(FX_INSTANTS), 0.0055)
    out: dict[str, list[Decimal]] = {GBPUSD.asset_id: [], USDJPY.asset_id: []}
    cable, yen = 1.2700, 150.00
    for g, j in zip(gbp, jpy, strict=True):
        out[GBPUSD.asset_id].append(_on(cable, "0.00001"))
        out[USDJPY.asset_id].append(_on(yen, "0.001"))
        cable *= 1.0 + g
        yen *= 1.0 + j
    return out


SPOTS = _spots()
VALUE_INSTANT = datetime.combine(VALUE_DATE, time(0), tzinfo=UTC).timestamp()


def forward_price(spot: Decimal, base: str, quote: str, at: float) -> Decimal:
    """``spot`` carried to the value date at the stated rates: covered parity, simple."""

    years = (VALUE_INSTANT - at) / _YEAR
    carried = float(spot) * (1.0 + (RATES[quote] - RATES[base]) * years)
    return _on(carried, "0.00001" if quote == "USD" else "0.001")


def _quote(asset: str, at: float, price: Decimal, currency: str) -> Quote:
    size = Decimal("1E9")
    return Quote(asset, at, price, price, size, size, "SIM", currency)


def dataset() -> MarketDataset:
    """Every instrument at each of its closes; each pair, spot and forward, at 15:00 UTC."""

    quotes = [
        _quote(asset, at, price, BY_ID[asset].record.currency)
        for asset, prices in PRICES.items()
        for at, price in prices.items()
    ]
    for spot, forward in ((GBPUSD, GBPUSD_FORWARD), (USDJPY, USDJPY_FORWARD)):
        terms = spot.terms
        assert isinstance(terms, FxTerms)
        for at, price in zip(FX_INSTANTS, SPOTS[spot.asset_id], strict=True):
            quotes.append(_quote(spot.asset_id, at, price, spot.currency))
            carried = forward_price(price, terms.base, terms.quote, at)
            quotes.append(_quote(forward.asset_id, at, carried, forward.currency))
    return MarketDataset.of("EX88-HEDGED", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))


def rates_at(at: float) -> FxRates:
    """Sterling and yen in dollars, as the spot pairs last quoted them at or before ``at``."""

    index = max(i for i, instant in enumerate(FX_INSTANTS) if instant <= at)
    cable, yen = SPOTS[GBPUSD.asset_id][index], SPOTS[USDJPY.asset_id][index]
    return FxRates.of(
        (
            FxRate("GBP", "USD", cable, FX_INSTANTS[index], "the spot pair's quote"),
            FxRate("USD", "JPY", yen, FX_INSTANTS[index], "the spot pair's quote"),
        )
    ).with_inverses()


def schedule() -> RunSchedule:
    """The run's rates, the spot pairs' quotes; and the account's funding in each currency."""

    rates = []
    for index, at in enumerate(FX_INSTANTS):
        cable, yen = SPOTS[GBPUSD.asset_id][index], SPOTS[USDJPY.asset_id][index]
        rates.append(FxRate("GBP", "USD", cable, at, "the spot pair's quote"))
        rates.append(FxRate("USD", "JPY", yen, at, "the spot pair's quote"))
        rates.append(FxRate("JPY", "USD", Decimal(1) / yen, at, "the spot pair's quote, inverted"))
    # Funded at the first rates' instant: a schedule applies an instant's rates first.
    start = FX_INSTANTS[0]
    return RunSchedule.of(
        rates=rates,
        fundings=[Funding(amount, currency, start) for currency, amount in FUNDING.items()],
        rate_max_age_seconds=5 * 86400.0,
    )


SCHEDULE = schedule()

# --------------------------------------------------------------------------- #
# The construction
# --------------------------------------------------------------------------- #

SETTINGS = SolverSettings(
    feasibility_tolerance=1e-9, convergence_tolerance=1e-9, max_iterations=500
)
CURRENCY = Classification(
    "currency",
    {asset.record.asset_id: asset.record.currency for asset in ASSETS},
    source="each instrument's record",
    as_of=None,
)


@dataclass
class HedgedMinimumVariance:
    """The least-variance book of the eight, its currency hedged, within stated caps.

    It reads each asset's last close in each ISO week from the history, bounded at
    the instant, and its weekly returns in the asset's own currency: a foreign
    asset's currency move is hedged away. It declines until ``weeks`` returns are
    held for every asset.

    ``seen`` keeps each problem it stated, with the view and what the account
    held of each asset then, for the example and its test.
    """

    weeks: int = 12
    invested: float = 0.95
    weight_cap: float = 0.25
    currency_cap: float = 0.30
    dollar_cap: float = 0.50
    seen: list[tuple[RebalanceView, ConstructionProblem, dict[str, Decimal]]] = field(
        default_factory=list
    )

    def weekly(self, view: RebalanceView, asset: str) -> list[float]:
        last: dict[tuple[int, int], Decimal] = {}
        for quote in view.context.history.quotes(asset):
            week = datetime.fromtimestamp(quote.timestamp, UTC).isocalendar()[:2]
            last[week] = (quote.bid + quote.ask) / 2
        closes = [last[week] for week in sorted(last)]
        return [float(b / a - 1) for a, b in pairwise(closes)]

    def problem(self, view: RebalanceView) -> ConstructionProblem | None:
        returns = {asset: self.weekly(view, asset)[-self.weeks :] for asset in view.assets}
        if any(len(series) < self.weeks for series in returns.values()):
            return None
        assets = view.assets
        means = {a: math.fsum(returns[a]) / self.weeks for a in assets}
        covariance = CovarianceMatrix.from_rows(
            assets,
            [
                [
                    math.fsum(
                        (x - means[a]) * (y - means[b])
                        for x, y in zip(returns[a], returns[b], strict=True)
                    )
                    / (self.weeks - 1)
                    for b in assets
                ]
                for a in assets
            ],
            currency="USD",
            period="1W",
            source=f"the last {self.weeks} weekly returns, each in its own currency: hedged",
            observations=self.weeks,
        )
        constraints = ConstraintSet(
            ExposureRange.exactly(self.invested),
            WeightBounds(0.0, self.weight_cap),
            # Each currency's share, within what its cash can pay for: the
            # dollar book's half, and three tenths each in sterling and yen.
            groups=(
                GroupBound(CURRENCY, "USD", None, self.dollar_cap),
                *(
                    GroupBound(CURRENCY, currency, None, self.currency_cap)
                    for currency in ("GBP", "JPY")
                ),
            ),
        )
        problem = ConstructionProblem(covariance, MinimumVariance(), constraints, SETTINGS)
        held = {asset: view.context.portfolio.quantity(asset) for asset in assets}
        self.seen.append((view, problem, {a: q for a, q in held.items() if q}))
        return problem


# --------------------------------------------------------------------------- #
# The hedging rule
# --------------------------------------------------------------------------- #

#: Each forward, by asset id: the currency it hedges.
HEDGES = {GBPUSD_FORWARD.asset_id: "GBP", USDJPY_FORWARD.asset_id: "JPY"}
#: How far from nothing each currency's net exposure may drift before the hedge moves.
TOLERANCE = {"GBP": Decimal("25000"), "JPY": Decimal("5000000")}


def net_exposure(context: StrategyContext, currency: str) -> Decimal:
    """The account's net holding of ``currency``: its cash and every share priced in it.

    Cash is the ledger's trade-date balance, so each forward's pending leg is in
    it: what a hedge has sold is already netted.
    """

    total = context.portfolio.cash(currency)
    for asset in UNIVERSE:
        record = BY_ID[asset].record
        if record.currency != currency:
            continue
        quantity = context.portfolio.quantity(asset)
        price = context.market.price(asset)
        if quantity and price is not None:
            total += quantity * price * (record.economics.multiplier if record.economics else 1)
    return total


@dataclass(frozen=True)
class HedgeCheck:
    """One reading of a currency by the rule: when, by which pair, the exposure, the deal.

    ``exposure`` counts the rule's working deals; ``quantity`` is the deal it
    asked for, nothing when the exposure was within tolerance.
    """

    at: float
    asset_id: str
    exposure: Decimal
    quantity: Decimal


class CurrencyHedger(BaseStrategy):
    """Keeps each foreign currency's net exposure within ``TOLERANCE`` of nothing.

    At each quote of a forward it reads its currency's net exposure, less what its
    own working orders will deal, and when that is beyond the tolerance it deals
    the forward to bring it to nothing: sterling sold forward for dollars, or
    dollars bought forward with yen. Each deal is on the pair's line, to the one
    value date. It holds no position: a deal books two currencies.
    """

    def __init__(self) -> None:
        self.checks: list[HedgeCheck] = []

    @property
    def deals(self) -> list[HedgeCheck]:
        """The checks at which the rule dealt."""

        return [check for check in self.checks if check.quantity]

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        quote = event.quote
        currency = HEDGES.get(quote.asset_id)
        if currency is None:
            return ()
        forward = (quote.bid + quote.ask) / 2
        working = context.orders.net_quantity(quote.asset_id)
        exposure = net_exposure(context, currency)
        if currency == "GBP":
            exposure += working  # working sales of sterling, signed
        else:
            exposure -= working * forward  # working purchases of dollars, paid in yen
        quantity = Decimal("0")
        if abs(exposure) > TOLERANCE[currency]:
            if currency == "GBP":
                quantity = -exposure.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            else:
                quantity = (exposure / forward).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
        self.checks.append(HedgeCheck(quote.timestamp, quote.asset_id, exposure, quantity))
        if not quantity:
            return ()
        return (Intent(HEDGER_ID, quote.asset_id, quantity, timestamp=quote.timestamp),)


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def run_config() -> RunConfig:
    """Capital, limits, costs and fills: each stated, none assumed."""

    ample = Decimal("1000000000")
    budgets = {CONSTRUCTION_ID: Decimal("12000000"), HEDGER_ID: Decimal("12000000")}
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-EX88", "USD", "Example 88", 1.0),
            starting_cash=START_CASH,
            budget=CapitalBudget(
                global_capital=Decimal("24000000"),
                maximum_exposure=Decimal("24000000"),
                cash_buffer=Decimal("0"),
                strategy_budgets=budgets,
                currency="USD",
            ),
            allocation_constraints=AllocationConstraints(
                allow_shorting=True, enforce_integer_quantities=True
            ),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, ample),
                position=PositionLimit(ample, ample),
                exposure=ExposureLimit(ample, ample),
                leverage=LeverageLimit(Decimal("3")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, ZONE),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=FixedCommission(Decimal("0"))),
            instruments=INSTRUMENTS,
            calendars=CALENDARS,
            also_settles=frozenset({"GBP", "JPY"}),
            # Decided at one instant, an order fills at its asset's next quote.
            fill_timing=FillTiming.NEXT_EVENT,
        ),
        fill_policy=ImmediateFill(),
        seed=88,
        start_timestamp=FX_INSTANTS[0] - 7200.0,
    )


def construction(model: HedgedMinimumVariance) -> RebalancingStrategy:
    """The monthly construction: minimum variance in dollars, each price converted at spot."""

    return RebalancingStrategy(
        CONSTRUCTION_ID,
        assets=UNIVERSE,
        model=model,
        triggers=(CalendarTrigger(Period.MONTH, zone=ZONE),),
        capital=FixedCapital(CAPITAL),
        quantum=Decimal("1"),
        terms=MARKET,
        execution=RebalanceExecution.SELLS_FIRST,
        conversion=CONVERSION,
    )


@dataclass
class Book:
    """A run's two strategies, kept for the example and its test to read."""

    model: HedgedMinimumVariance
    rebalancer: RebalancingStrategy
    hedger: CurrencyHedger | None


def runtime(book: Book) -> RuntimeState:
    at = FX_INSTANTS[0] - 7200.0
    state = start_strategy(
        create_runtime(),
        CONSTRUCTION_ID,
        book.rebalancer,
        config={},
        subscriptions={"slices", "fills"},
        at=at,
    )
    if book.hedger is not None:
        state = start_strategy(
            state, HEDGER_ID, book.hedger, config={}, subscriptions={"quotes", "fills"}, at=at
        )
    return state


def run(hedged: bool = True) -> tuple[BacktestResult, Book]:
    """The year's run, with its hedging rule or without it."""

    model = HedgedMinimumVariance()
    book = Book(model, construction(model), CurrencyHedger() if hedged else None)
    result = BacktestEngine.run(
        run_config(),
        dataset(),
        runtime(book),
        context_factory(FixedClock(FX_INSTANTS[0]), DiscardingLogger()),
        schedule=SCHEDULE,
    )
    return result, book


#: The year's last instant: New York's last close.
CLOSE = CLOSES["XNYS"][-1]
