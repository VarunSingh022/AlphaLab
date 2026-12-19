"""Example 86's futures book, defined where every name and number is stated (ADR-0066, plan S-03).

A dollar account trades an equity-index future in each of three markets -- New
York, London and Tokyo -- through 2025, long or short by trend and carry. Each
market's position is held in its front contract and rolled five trading days
before expiry, counted on that market's own calendar. Everything it turns on
is stated here:

* **the calendars**: the synthetic venues pack's, each cited by the pack's
  identity and its calendar's id;
* **each market's contracts**: root, currency, multiplier, tick, an expiry at
  the third Friday's close, and margin per contract;
* **each market's continuous series**: an identified dataset transform
  (ADR-0066 section 5) of its chain, roll rule, back-adjustment and calendar,
  from which the signals are read and whose rolls the run trades;
* **the prices and the exchange rates**;
* **the signals**: the sign of the back-adjusted series' move over forty
  trading days, plus the sign of the front contract's annualized roll yield
  against the next listed month, each read at the previous close and acted on
  at the first close of each week;
* **the strategy, capital, limits, costs and fills, and the seed.** Costs are
  nil, stated, so each currency's cash is its variation margin alone.

The prices are **synthetic**. Each index is a random walk drawn with
``random()`` and arithmetic alone, so every host draws the same bits, and each
contract is its index carried to expiry at a slowly wandering rate, so the
curve moves between contango and backwardation. The calendars are the pack's
declaration, not a reference. Nothing here says whether trend or carry pays.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    ExecutionMode,
    MarketDataset,
    RunConfig,
    RunSchedule,
)
from alphalab.backtesting.provenance import RunProvenance, run_provenance
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType, Side
from alphalab.data.calendar import MarketCalendar
from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.futures import (
    SECONDS_PER_YEAR,
    AdjustmentMethod,
    ContinuousFutures,
    ContinuousSeries,
    ContractChain,
    FutureContract,
    FuturesCurve,
    FuturesCurvePoint,
    RollPolicy,
    RollTrigger,
    active_contract_at,
    continuous_series,
    futures_symbol,
    roll_yield,
)
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.terms import FutureTerms
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.account import Account
from alphalab.portfolio.fx import FxRate, FxRates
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
from alphalab.runtime.execution_pipeline import (
    ExecutionPipelineConfig,
    MarginPosition,
    margin_position,
)
from alphalab.strategy.context import (
    NoMarket,
    NoOrders,
    NoPortfolio,
    NoRiskView,
    StrategyContext,
)
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

STRATEGY_ID = "futures-trend-carry"
START_CASH = Decimal("3000000")
#: Trading days a trend is measured over.
LOOKBACK = 40
#: The roll rule every market's series and position follow.
POLICY = RollPolicy(RollTrigger.TRADING_DAYS_BEFORE_EXPIRY, 5)
ADJUSTMENT = AdjustmentMethod.BACK_ADJUSTED
FIRST = date(2025, 1, 2)
LAST = date(2025, 12, 31)
ONE = LotSpecification(Decimal("1"), Decimal("1"))

# --------------------------------------------------------------------------- #
# The calendars: the pack's, cited
# --------------------------------------------------------------------------- #

PACK = load_pack(Path(__file__).resolve().parent / "data" / "packs" / "synthetic_venues_2025.json")


def cited(calendar_id: str) -> str:
    """A pack calendar's stated identity: the pack's citation and the calendar's id."""

    return f"{PACK.pack_id}|{PACK.version}|{PACK.digest}#{calendar_id}"


CALENDARS = {cid: calendar_from_pack(PACK, cid) for cid in ("XNYS", "XLON", "XTKS")}


# --------------------------------------------------------------------------- #
# The markets and their contracts
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Market:
    """One market's index future, as the book trades it.

    Attributes:
        root: The contracts' root symbol.
        calendar_id: The pack calendar its days are counted on.
        currency: What it is priced and margined in.
        multiplier: Currency per index point per contract.
        tick: The price grid.
        level: The index on the first day.
        drift: The index's daily drift.
        volatility: Its daily volatility.
        carry: The carry rate on the first day: the futures' annual premium
            over the index, above zero in contango.
        unit: Contracts per point of the signal, about half a million dollars.
        margin: Initial and maintenance margin per contract.
        seed: Its draws.
    """

    root: str
    calendar_id: str
    currency: str
    multiplier: int
    tick: Decimal
    level: float
    drift: float
    volatility: float
    carry: float
    unit: Decimal
    margin: MarginTerms
    seed: int

    @property
    def calendar(self) -> MarketCalendar:
        return CALENDARS[self.calendar_id]


def _per_contract(initial: str, maintenance: str) -> MarginTerms:
    return MarginTerms(MarginBasis.PER_CONTRACT, Decimal(initial), Decimal(maintenance))


MARKETS = (
    Market(
        root="USX",
        calendar_id="XNYS",
        currency="USD",
        multiplier=50,
        tick=Decimal("0.25"),
        level=5900.0,
        drift=0.0003,
        volatility=0.010,
        carry=0.006,
        unit=Decimal("2"),
        margin=_per_contract("24000", "21600"),
        seed=861,
    ),
    Market(
        root="UKX",
        calendar_id="XLON",
        currency="GBP",
        multiplier=10,
        tick=Decimal("0.5"),
        level=8200.0,
        drift=0.0001,
        volatility=0.009,
        carry=-0.003,
        unit=Decimal("6"),
        margin=_per_contract("7000", "6300"),
        seed=862,
    ),
    Market(
        root="JPX",
        calendar_id="XTKS",
        currency="JPY",
        multiplier=1000,
        tick=Decimal("5"),
        level=39500.0,
        drift=0.0002,
        volatility=0.012,
        carry=-0.004,
        unit=Decimal("2"),
        margin=_per_contract("3200000", "2880000"),
        seed=863,
    ),
)
BY_ROOT = {market.root: market for market in MARKETS}


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def _stated_close(market: Market, day: date) -> float:
    """``day``'s close, in the market's zone at its pack-stated Friday close time.

    For an expiry after the pack's coverage: the March 2026 contract's, which
    names the contract but is never reached in 2025.
    """

    window = market.calendar.weekly_sessions[4][-1]
    zone = ZoneInfo(market.calendar.timezone_name)
    return datetime.combine(day, window.closes, tzinfo=zone).timestamp()


def _expiry(market: Market, year: int, month: int) -> float:
    day = third_friday(year, month)
    if market.calendar.covers(day):
        return session_close(market.calendar, day)
    return _stated_close(market, day)


def _contract(market: Market, year: int, month: int) -> FutureContract:
    listed = datetime(year, month, 1, tzinfo=UTC).timestamp()
    return FutureContract(
        market.root,
        listed,
        _expiry(market, year, month),
        market.multiplier,
        market.tick,
        market.currency,
    )


#: Every month each market lists in 2025, and the two of 2026 its curve reads.
MONTHS = ((2025, 3), (2025, 6), (2025, 9), (2025, 12), (2026, 3), (2026, 6))
LISTED = {m.root: tuple(_contract(m, year, month) for year, month in MONTHS) for m in MARKETS}
#: What each market's series is spliced from and the book trades: through March
#: 2026, whose roll falls after the pack's coverage and is never reached.
CHAINS = {root: ContractChain(root, listed[:-1]) for root, listed in LISTED.items()}


# --------------------------------------------------------------------------- #
# The prices
# --------------------------------------------------------------------------- #

#: sqrt(3): a uniform draw on [-1, 1] times it has unit variance.
_ROOT_THREE = 1.7320508075688772
_CARRY_STEP = 0.002
_CARRY_BOUND = 0.04


def _days(market: Market) -> tuple[tuple[date, float], ...]:
    """Each of the market's trading days in 2025, at its close."""

    out, day = [], FIRST
    while day <= LAST:
        if market.calendar.is_trading_day(day):
            out.append((day, session_close(market.calendar, day)))
        day += timedelta(days=1)
    return tuple(out)


DAYS = {market.root: _days(market) for market in MARKETS}


def _on_tick(value: float, tick: Decimal) -> Decimal:
    return (Decimal(repr(value)) / tick).to_integral_value(ROUND_HALF_EVEN) * tick


def _prices(market: Market) -> dict[str, dict[float, Decimal]]:
    """Each listed contract's close on every trading day, by its futures symbol."""

    draws = random.Random(market.seed)
    level, carry = market.level, market.carry
    out: dict[str, dict[float, Decimal]] = {futures_symbol(c): {} for c in LISTED[market.root]}
    for _, at in DAYS[market.root]:
        for contract in LISTED[market.root]:
            if at <= contract.expiry:
                years = (contract.expiry - at) / SECONDS_PER_YEAR
                out[futures_symbol(contract)][at] = _on_tick(
                    level * (1.0 + carry * years), market.tick
                )
        level *= 1.0 + market.drift + (2.0 * draws.random() - 1.0) * _ROOT_THREE * market.volatility
        carry += (2.0 * draws.random() - 1.0) * _CARRY_STEP
        carry = min(max(carry, -_CARRY_BOUND), _CARRY_BOUND)
    return out


PRICES = {market.root: _prices(market) for market in MARKETS}


def bars(market: Market) -> dict[str, list[Bar]]:
    """Each traded contract's daily bars, as the continuous series reads them."""

    out: dict[str, list[Bar]] = {}
    for contract in CHAINS[market.root].contracts:
        symbol = futures_symbol(contract)
        out[symbol] = [
            Bar(symbol, at, p, p, p, p, Decimal(1000), p, 1, TimeFrame.D1)
            for at, p in sorted(PRICES[market.root][symbol].items())
        ]
    return out


# --------------------------------------------------------------------------- #
# The continuous series: identified transforms
# --------------------------------------------------------------------------- #


def transform(
    market: Market, calendar: MarketCalendar | None = None, calendar_id: str | None = None
) -> ContinuousFutures:
    """The market's series: its chain rolled by ``POLICY`` on its pack calendar, back-adjusted."""

    return ContinuousFutures(
        CHAINS[market.root],
        POLICY,
        ADJUSTMENT,
        market.calendar if calendar is None else calendar,
        cited(market.calendar_id) if calendar_id is None else calendar_id,
    )


SERIES: dict[str, ContinuousSeries] = {
    market.root: continuous_series(transform(market), bars(market)) for market in MARKETS
}


def roll_date(series: ContinuousSeries, month: int) -> date:
    """The day ``series`` rolled out of its contract expiring in ``month`` of 2025."""

    (event,) = (
        e for e in series.rolls if datetime.fromtimestamp(e.outgoing.expiry, UTC).month == month
    )
    return datetime.fromtimestamp(event.timestamp, UTC).date()


def without(market: Market, holiday: date) -> ContinuousSeries:
    """The market's series on its calendar less one holiday: another transform."""

    calendar = replace(market.calendar, holidays=market.calendar.holidays - {holiday})
    name = f"{cited(market.calendar_id)} without {holiday.isoformat()}"
    return continuous_series(transform(market, calendar, name), bars(market))


# --------------------------------------------------------------------------- #
# The signals, and the plan they give
# --------------------------------------------------------------------------- #


def _sign(value: Decimal) -> Decimal:
    return Decimal((value > 0) - (value < 0))


def carry(market: Market, index: int) -> Decimal:
    """Day ``index``'s front contract's annualized roll yield against the next listed month.

    Read from the two contracts' closes that day alone.
    """

    at = DAYS[market.root][index][1]
    front = active_contract_at(CHAINS[market.root], SERIES[market.root].rolls, at)
    listed = LISTED[market.root]
    following = listed[listed.index(front) + 1]
    prices = PRICES[market.root]
    curve = FuturesCurve(
        market.root,
        at,
        tuple(
            FuturesCurvePoint(c.contract_month, prices[futures_symbol(c)][at])
            for c in (front, following)
        ),
    )
    return roll_yield(curve, front.contract_month, following.contract_month)


def score(market: Market, index: int, series: ContinuousSeries | None = None) -> Decimal:
    """Trend's sign plus carry's, from day ``index``'s close: -2 to 2.

    The trend is the back-adjusted series' move over ``LOOKBACK`` trading days.
    A later roll shifts both ends by the same gap, so the move reads nothing
    after day ``index``.
    """

    closes = (SERIES[market.root] if series is None else series).bars
    trend = closes[index].close - closes[index - LOOKBACK].close
    return _sign(trend) + _sign(carry(market, index))


def _new_week(days: tuple[tuple[date, float], ...], index: int) -> bool:
    return index == 0 or days[index][0].isocalendar()[:2] != days[index - 1][0].isocalendar()[:2]


def plan(market: Market) -> dict[tuple[float, str], Decimal]:
    """The targets the book holds, by instant and contract.

    At each roll the position moves whole from the outgoing contract to the
    incoming one. At each week's first close after the lookback it becomes
    ``unit`` times the score read at the previous close.
    """

    days = DAYS[market.root]
    series = SERIES[market.root]
    assert [bar.timestamp for bar in series.bars] == [at for _, at in days]
    rolls = {event.timestamp: event for event in series.rolls}
    held, out = Decimal("0"), {}
    for index, (_, at) in enumerate(days):
        event = rolls.get(at)
        if event is not None and held:
            out[(at, RECORDS[futures_symbol(event.outgoing)].asset_id)] = Decimal("0")
            out[(at, RECORDS[futures_symbol(event.incoming)].asset_id)] = held
        if index > LOOKBACK and _new_week(days, index):
            target = market.unit * score(market, index - 1)
            if target != held:
                front = active_contract_at(CHAINS[market.root], series.rolls, at)
                out[(at, RECORDS[futures_symbol(front)].asset_id)] = target
                held = target
    return out


# --------------------------------------------------------------------------- #
# The records, the quotes and the rates
# --------------------------------------------------------------------------- #


def _record(market: Market, contract: FutureContract) -> InstrumentRecord:
    return InstrumentRecord(
        futures_symbol(contract),
        AssetType.FUTURE,
        "XFUT",
        market.currency,
        economics=InstrumentEconomics(
            Decimal(market.multiplier), SettlementModel.FUTURES_VARIATION, lot=ONE
        ),
        last_trade_at=contract.expiry,
        terms=FutureTerms(SettlementStyle.CASH, None),
        margin=market.margin,
    )


RECORDS = {
    futures_symbol(contract): _record(market, contract)
    for market in MARKETS
    for contract in CHAINS[market.root].contracts
}
INSTRUMENTS: InstrumentRegistry = register_instruments(InstrumentRegistry(), RECORDS.values())
#: Each traded contract's market, by its record's asset id.
MARKET_OF = {
    RECORDS[futures_symbol(contract)].asset_id: market
    for market in MARKETS
    for contract in CHAINS[market.root].contracts
}


def dataset() -> MarketDataset:
    """Every traded contract's close on each of its market's trading days, as a quote."""

    quotes = [
        Quote(
            RECORDS[symbol].asset_id,
            at,
            price,
            price,
            Decimal("1000"),
            Decimal("1000"),
            "SIM",
            market.currency,
        )
        for market in MARKETS
        for symbol in (futures_symbol(c) for c in CHAINS[market.root].contracts)
        for at, price in PRICES[market.root][symbol].items()
    ]
    return MarketDataset.of("EX86-FUTURES", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))


#: Each foreign currency's value in dollars on the first day, its daily
#: volatility, its grid and its seed.
_FX = {
    "GBP": (1.2700, 0.004, Decimal("0.00001"), 864),
    "JPY": (0.006667, 0.005, Decimal("1E-7"), 865),
}
SOURCE = "the example's synthetic rate"


def _rates() -> tuple[FxRate, ...]:
    """Each currency in dollars at 22:00 UTC each weekday, after every market's close."""

    out = []
    for currency, (start, volatility, grid, seed) in _FX.items():
        draws, rate, day = random.Random(seed), start, FIRST - timedelta(days=1)
        while day <= LAST:
            if day.weekday() < 5:
                at = datetime.combine(day, time(22), tzinfo=UTC).timestamp()
                out.append(FxRate(currency, "USD", _on_tick(rate, grid), at, SOURCE))
                rate *= 1.0 + (2.0 * draws.random() - 1.0) * _ROOT_THREE * volatility
            day += timedelta(days=1)
    return tuple(sorted(out, key=lambda r: (r.as_of, r.base)))


RATES = _rates()
#: A rate is good for five days: a weekend and a holiday on either side.
SCHEDULE = RunSchedule.of(rates=RATES, rate_max_age_seconds=5 * 86400.0)


def rates_at(at: float) -> FxRates:
    """The rates the run held at ``at``: each currency's latest, at or before it."""

    latest: dict[str, FxRate] = {}
    for rate in RATES:
        if rate.as_of <= at:
            latest[rate.base] = rate
    return FxRates.of(latest.values())


# --------------------------------------------------------------------------- #
# The strategy and the run
# --------------------------------------------------------------------------- #


class TrendCarry(BaseStrategy):
    """Holds each market's targets as :func:`plan` gives them, at each contract's quote."""

    def __init__(self) -> None:
        self._plan = {key: target for market in MARKETS for key, target in plan(market).items()}

    def on_quote(self, context: StrategyContext, event: Any) -> tuple[Intent, ...]:
        quote = event.quote
        target = self._plan.get((quote.timestamp, quote.asset_id))
        if target is None:
            return ()
        return (
            Intent(
                STRATEGY_ID,
                quote.asset_id,
                target,
                timestamp=quote.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            ),
        )


def run_config() -> RunConfig:
    """Capital, limits, costs and fills: each stated, none assumed."""

    ample = Decimal("1000000000")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-EX86", "USD", "Example 86", 1.0),
            starting_cash=START_CASH,
            budget=CapitalBudget(
                global_capital=Decimal("50000000"),
                maximum_exposure=Decimal("50000000"),
                cash_buffer=Decimal("0"),
                strategy_budgets={STRATEGY_ID: Decimal("50000000")},
                currency="USD",
            ),
            allocation_constraints=AllocationConstraints(allow_shorting=True),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, ample),
                position=PositionLimit(ample, ample),
                exposure=ExposureLimit(ample, ample),
                # Gross notional at most three times net assets: at a full
                # score in every market the book holds about 1.2.
                leverage=LeverageLimit(Decimal("3")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, "UTC"),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=FixedCommission(Decimal("0"))),
            instruments=INSTRUMENTS,
            calendars=VenueCalendars(CALENDARS),
            also_settles=frozenset({"GBP", "JPY"}),
            fill_timing=FillTiming.SAME_EVENT,
        ),
        fill_policy=ImmediateFill(),
        seed=86,
        start_timestamp=RATES[0].as_of,
    )


class _Clock:
    def now(self) -> float:
        return 0.0


class _Logger:
    def info(self, msg: str) -> None: ...

    def error(self, msg: str) -> None: ...


def context_factory(strategy_id: str) -> StrategyContext:
    """The context the strategy sees: it reads nothing from it."""

    return StrategyContext(
        portfolio=NoPortfolio(),
        market=NoMarket(),
        clock=_Clock(),
        logger=_Logger(),
        risk_view=NoRiskView(),
        config={"strategy_id": strategy_id},
        orders=NoOrders(),
    )


def _running(strategy: TrendCarry) -> RuntimeState:
    state = register_strategy(create_runtime(), STRATEGY_ID, strategy)
    entry = state.strategies[STRATEGY_ID]
    entry, _ = RuntimeSupervisor.configure(entry, {}, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"*"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(state, strategies={STRATEGY_ID: entry})


def run() -> BacktestResult:
    """The year's run."""

    return BacktestEngine.run(
        run_config(), dataset(), _running(TrendCarry()), context_factory, schedule=SCHEDULE
    )


def provenance(result: BacktestResult) -> RunProvenance:
    """The run's provenance: its schedule and registry, citing the pack and the three series."""

    return run_provenance(
        result,
        schedule=SCHEDULE,
        packs=[PACK.citation],
        transforms=[SERIES[market.root].citation for market in MARKETS],
    )


# --------------------------------------------------------------------------- #
# Reading the result
# --------------------------------------------------------------------------- #


def held_after(result: BacktestResult) -> dict[tuple[str, float], Decimal]:
    """Each fill's signed contracts, by asset and instant."""

    out: dict[tuple[str, float], Decimal] = {}
    for fill in result.fills:
        signed = fill.quantity if fill.side is Side.BUY else -fill.quantity
        key = (str(fill.asset_id), fill.filled_at)
        out[key] = out.get(key, Decimal("0")) + signed
    return out


def variation_by_hand(result: BacktestResult) -> dict[str, Decimal]:
    """Each currency's variation margin, by hand: contracts held times each close's move.

    From the fills and the closes alone. Each fill is at its instant's close
    and costs nothing, so a currency's cash is its variation and nothing else.
    """

    fills = held_after(result)
    out = {market.currency: Decimal("0") for market in MARKETS}
    for market in MARKETS:
        for contract in CHAINS[market.root].contracts:
            symbol = futures_symbol(contract)
            asset = RECORDS[symbol].asset_id
            held, previous = Decimal("0"), None
            for at, price in sorted(PRICES[market.root][symbol].items()):
                if previous is not None:
                    out[market.currency] += held * (price - previous) * market.multiplier
                held += fills.get((asset, at), Decimal("0"))
                previous = price
    return out


#: The run's last instant: the last close of the year, in New York.
CLOSE = max(at for days in DAYS.values() for _, at in days)


def margin(result: BacktestResult) -> MarginPosition:
    """The book's margin at the year's last close, every requirement in dollars."""

    position = margin_position(result.state, rates_at(CLOSE), CLOSE)
    assert position is not None  # every contract declares its margin
    return position


def margin_by_hand(result: BacktestResult) -> Decimal:
    """The initial requirement at the year's last close, by hand: contracts times each rate."""

    rates = rates_at(CLOSE)
    total = Decimal("0")
    for asset_id, position in result.state.portfolio.positions.items():
        if position.quantity:
            market = MARKET_OF[asset_id]
            local = abs(position.quantity) * market.margin.initial
            total += rates.convert(local, market.currency, "USD", CLOSE).converted
    return total
