"""Example 87's options book, defined where every name and number is stated (ADR-0066, plan S-04).

A dollar account sells an at-the-money straddle on ACME at the start of each
month, twenty contracts of each leg expiring the next month, from January to
March 2025. Each day it fits an SVI slice to each listed expiry's implied
volatilities, refuses a surface with static arbitrage, and delivers the fitted
surface to the run, where a scenario margin model reprices the options from
it. In one run the book is delta-hedged every day in ACME shares at the fitted
volatilities; in the other it is not. At expiry the clearing house's rule
exercises what is in the money, and the book is assigned: it delivers or takes
the shares against the strike. Everything it turns on is stated here:

* the calendar: the synthetic venues pack's New York;
* the share, and the options listed on it: European, physically settled, a
  hundred shares a contract, automatically exercised a cent in the money;
* the market: ACME's price, and a true SVI surface whose level rises as the
  share falls, quoted with noise;
* each fit's quotes, start, bounds, tolerance and method, and the grid static
  arbitrage is checked on;
* the margin scenarios, and the strategy, capital, limits, costs and fills.

The markets are **synthetic**. ACME is a random walk drawn with ``random()``
and arithmetic. Each implied volatility is the true surface's plus a
deterministic draw within two tenths of a point, and each option's price is
Black-Scholes at it. The fits read only that day's quotes. Costs are nil,
stated. Nothing here says whether selling volatility pays.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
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
    ScheduledExpiry,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.margin import (
    MarginBasis,
    MarginScenario,
    MarginTerms,
    OptionPricing,
    ScenarioMargin,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    register_instruments,
)
from alphalab.instrument.terms import AutomaticExercise, Deliverable, OptionTerms
from alphalab.market.quote import Quote
from alphalab.options.carry import dividend_yield
from alphalab.options.contract import OptionContract
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.options.models import (
    FitStatus,
    ModelFit,
    Smile,
    SmileQuote,
    SviBounds,
    SviParameters,
    SviSlice,
    checked_surface,
    fit_svi,
    svi_parameters,
)
from alphalab.options.pricing import black_scholes_greeks, black_scholes_value
from alphalab.options.volatility_surface import VolatilitySurface, VolPoint
from alphalab.portfolio.account import Account
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.portfolio.fx import NO_RATES
from alphalab.risk import ObservedSurface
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

STRATEGY_ID = "options-book"
START_CASH = Decimal("1000000")
#: Contracts of each leg sold at each month's start.
CONTRACTS = Decimal("20")
SHARES_PER_CONTRACT = Decimal("100")
#: The continuously compounded rate the options are valued at; ACME pays no dividend.
RATE = 0.04
CARRY = dividend_yield(0.0)
#: The pricer's year, as the options package counts it.
YEAR = 365.25 * 86400
FIRST = date(2025, 1, 2)
LAST = date(2025, 3, 31)
ONE = LotSpecification(Decimal("1"), Decimal("1"))

# --------------------------------------------------------------------------- #
# The calendar, the share and the options
# --------------------------------------------------------------------------- #

PACK = load_pack(Path(__file__).resolve().parent / "data" / "packs" / "synthetic_venues_2025.json")
NEW_YORK = calendar_from_pack(PACK, "XNYS")


def _days() -> tuple[tuple[date, float], ...]:
    out, day = [], FIRST
    while day <= LAST:
        if NEW_YORK.is_trading_day(day):
            out.append((day, session_close(NEW_YORK, day)))
        day += timedelta(days=1)
    return tuple(out)


#: Each trading day of the quarter, at New York's close.
DAYS = _days()
INSTANTS = tuple(at for _, at in DAYS)

SHARE = InstrumentRecord(
    "ACME",
    AssetType.EQUITY,
    "XNYS",
    "USD",
    margin=MarginTerms(MarginBasis.VALUE_RATE, Decimal("0.25"), Decimal("0.20")),
)


def _expiry_day(year: int, month: int) -> date:
    """The third Friday, or the trading day before it when New York is shut."""

    first = date(year, month, 1)
    day = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    while not NEW_YORK.is_trading_day(day):
        day -= timedelta(days=1)
    return day


#: The months sold, each at the first trading day of the month before.
EXPIRIES = tuple(session_close(NEW_YORK, _expiry_day(2025, m)) for m in (2, 3, 4))
STRIKES = tuple(Decimal(k) for k in range(80, 121, 5))


@dataclass(frozen=True)
class Listed:
    """One listed option: its record and the contract the pricer reads."""

    record: InstrumentRecord
    contract: OptionContract


#: An option's margin on its own: its whole value. The scenario model margins every
#: position it can reprice; this is what one it cannot is held to.
ON_ITS_OWN = MarginTerms(MarginBasis.VALUE_RATE, Decimal("1"), Decimal("1"))


def _option(kind: OptionType, strike: Decimal, expires: float) -> Listed:
    letter = "C" if kind is OptionType.CALL else "P"
    expiry = datetime.fromtimestamp(expires, UTC).date().isoformat().replace("-", "")
    record = InstrumentRecord(
        f"ACME{expiry}{letter}{strike}",
        AssetType.OPTION,
        "XOPT",
        "USD",
        economics=InstrumentEconomics(SHARES_PER_CONTRACT, SettlementModel.OPTION_PREMIUM, lot=ONE),
        last_trade_at=expires,
        terms=OptionTerms(
            option_type=kind,
            strike=strike,
            exercise_style=ExerciseStyle.EUROPEAN,
            settlement=SettlementStyle.PHYSICAL,
            deliverable=Deliverable(SHARE.asset_id, SHARES_PER_CONTRACT),
            expires_at=expires,
            automatic_exercise=AutomaticExercise(Decimal("0.01")),
        ),
        margin=ON_ITS_OWN,
    )
    contract = OptionContract(
        SHARE.asset_id, strike, expires, kind, ExerciseStyle.EUROPEAN, int(SHARES_PER_CONTRACT)
    )
    return Listed(record, contract)


LISTED = tuple(
    _option(kind, strike, expires)
    for expires in EXPIRIES
    for strike in STRIKES
    for kind in (OptionType.CALL, OptionType.PUT)
)
BY_ASSET = {listed.record.asset_id: listed for listed in LISTED}


# --------------------------------------------------------------------------- #
# The market: ACME, and the true surface its options are quoted on
# --------------------------------------------------------------------------- #

_ROOT_THREE = 1.7320508075688772
_CENT = Decimal("0.01")


def _cents(value: float) -> Decimal:
    return Decimal(repr(value)).quantize(_CENT, rounding=ROUND_HALF_EVEN)


def _spots() -> tuple[Decimal, ...]:
    draws, spot, out = random.Random(87), 100.0, []
    for _ in DAYS:
        out.append(_cents(spot))
        spot *= 1.0 + 0.0002 + (2.0 * draws.random() - 1.0) * _ROOT_THREE * 0.012
    return tuple(out)


SPOTS = _spots()

#: The true surface's shape: raw SVI in implied variance, its level ``v`` rising
#: as ACME falls. ``a`` is set so the at-the-money implied variance is ``v``.
TRUE_B, TRUE_RHO, TRUE_M, TRUE_SIGMA = 0.25, -0.5, 0.02, 0.15


def level(spot: Decimal) -> float:
    """The true at-the-money implied variance at ``spot``: 0.04 at 100, more below it."""

    return min(max(0.04 * (1.0 - 4.0 * (float(spot) / 100.0 - 1.0)), 0.015), 0.10)


def true_slice(spot: Decimal, years: float) -> SviParameters:
    """The true raw SVI slice, in total variance, for an expiry ``years`` away."""

    atm = TRUE_B * (TRUE_RHO * -TRUE_M + math.sqrt(TRUE_M * TRUE_M + TRUE_SIGMA * TRUE_SIGMA))
    return SviParameters((level(spot) - atm) * years, TRUE_B * years, TRUE_RHO, TRUE_M, TRUE_SIGMA)


def years_to(expires: float, at: float) -> float:
    return (expires - at) / YEAR


def log_moneyness(strike: Decimal, spot: Decimal, years: float) -> float:
    """``ln(K / F)``, the forward carried at ``RATE``."""

    return math.log(float(strike) / (float(spot) * math.exp(RATE * years)))


def _quoted_vols() -> dict[tuple[float, float, Decimal], float]:
    """Each listed strike's implied volatility as quoted, by instant, expiry and strike."""

    draws, out = random.Random(870), {}
    for at, spot in zip(INSTANTS, SPOTS, strict=True):
        for expires in EXPIRIES:
            years = years_to(expires, at)
            if years <= 0:
                continue
            truth = true_slice(spot, years)
            for strike in STRIKES:
                k = log_moneyness(strike, spot, years)
                vol = math.sqrt(truth.total_variance(k) / years)
                noise = (2.0 * draws.random() - 1.0) * 0.002
                out[(at, expires, strike)] = round(vol + noise, 4)
    return out


QUOTED = _quoted_vols()


def _premiums() -> dict[tuple[float, str], Decimal]:
    """Each listed option's price, Black-Scholes at its quoted volatility, by instant."""

    out = {}
    for at, spot in zip(INSTANTS, SPOTS, strict=True):
        for listed in LISTED:
            contract = listed.contract
            years = years_to(contract.expiry, at)
            if years < 0:
                continue
            if years == 0:
                intrinsic = (
                    spot - contract.strike
                    if contract.option_type is OptionType.CALL
                    else contract.strike - spot
                )
                price = max(intrinsic, Decimal("0"))
            else:
                vol = QUOTED[(at, contract.expiry, contract.strike)]
                price = _cents(
                    black_scholes_value(contract, float(spot), vol, RATE, years, carry=CARRY)
                )
            out[(at, listed.record.asset_id)] = max(price, _CENT)
    return out


PREMIUMS = _premiums()


# --------------------------------------------------------------------------- #
# The straddles sold
# --------------------------------------------------------------------------- #


def _first_of_months() -> tuple[int, ...]:
    return tuple(
        i for i, (day, _) in enumerate(DAYS) if i == 0 or day.month != DAYS[i - 1][0].month
    )


def at_the_money(spot: Decimal) -> Decimal:
    return min(STRIKES, key=lambda strike: (abs(strike - spot), strike))


def sold() -> dict[float, tuple[Listed, Listed]]:
    """At each month's first close, the straddle sold: the next month's, nearest the money."""

    out = {}
    for index, expires in zip(_first_of_months(), EXPIRIES, strict=True):
        at, strike = INSTANTS[index], at_the_money(SPOTS[index])
        legs = [
            listed
            for listed in LISTED
            if listed.contract.expiry == expires and listed.contract.strike == strike
        ]
        call, put = sorted(legs, key=lambda listed: listed.contract.option_type.name)
        out[at] = (call, put)
    return out


SOLD = sold()


# --------------------------------------------------------------------------- #
# The fits, the checked surfaces and what is delivered
# --------------------------------------------------------------------------- #

START = SviParameters(0.002, 0.02, -0.3, 0.0, 0.2)
BOUNDS = SviBounds((-0.05, 0.05), (0.0001, 0.5), (-0.95, 0.95), (-0.5, 0.5), (0.01, 1.0))
#: Where each fit stops, as measured for the fits this book makes: each expiry
#: it holds, each day, from that expiry's previous fit. These quotes carry noise,
#: so a fit's residuals never vanish and its line search runs out short of a
#: tolerance set for exact quotes: at 1e-12, 63 of 180 cold-started fits
#: stalled. At 1e-9 and a memory of five pairs none of the book's 87 does, nor
#: any of 696 with every input moved by up to two units in the last place, as
#: another host's libm might; three pairs stall 15 of them, and ten take twice
#: as long.
TOLERANCE, MAX_ITERATIONS, MEMORY = 1e-9, 2000, 5
#: Where static arbitrage is checked: log-moneyness from -0.4 to 0.4.
GRID = tuple(i / 50 for i in range(-20, 21))
FEED = "example 87's SVI fits"


@dataclass(frozen=True)
class DayFit:
    """One day's fits: each listed expiry's, its checked surface, and the delivered surface."""

    at: float
    fits: tuple[tuple[float, ModelFit], ...]
    delivered: ObservedSurface

    def slice(self, expires: float) -> SviParameters:
        return svi_parameters(dict(self.fits)[expires])

    def volatility(self, expires: float, strike: Decimal, spot: Decimal) -> float:
        years = years_to(expires, self.at)
        k = log_moneyness(strike, spot, years)
        return math.sqrt(self.slice(expires).total_variance(k) / years)


def smile(at: float, expires: float, spot: Decimal) -> Smile:
    """The day's quotes for one expiry, in total variance."""

    years = years_to(expires, at)
    quotes = tuple(
        SmileQuote(
            log_moneyness(strike, spot, years),
            QUOTED[(at, expires, strike)] ** 2 * years,
            1.0,
        )
        for strike in STRIKES
    )
    return Smile(years, quotes, f"ACME options at {at!r}, expiring {expires!r}")


#: When each expiry was sold: it is fitted from then until the day before it expires.
SOLD_AT = {legs[0].contract.expiry: at for at, legs in SOLD.items()}


def _fits() -> tuple[DayFit, ...]:
    """Each day's fit of every expiry the book holds, each from its previous fit."""

    out: list[DayFit] = []
    previous: dict[float, SviParameters] = {}
    for at, spot in zip(INSTANTS, SPOTS, strict=True):
        fits = []
        for expires in EXPIRIES:
            if not SOLD_AT[expires] <= at < expires:
                continue
            fitted = fit_svi(
                smile(at, expires, spot),
                start=previous.get(expires, START),
                bounds=BOUNDS,
                tolerance=TOLERANCE,
                max_iterations=MAX_ITERATIONS,
                memory=MEMORY,
            )
            assert fitted.status is FitStatus.CONVERGED, fitted.reason
            fits.append((expires, fitted))
            previous[expires] = svi_parameters(fitted)
        slices = tuple(
            SviSlice(years_to(e, at), svi_parameters(f), f.estimate.estimate_id)  # type: ignore[union-attr]
            for e, f in fits
        )
        checked_surface(slices, GRID)  # refused, by name, if either arbitrage is present
        day = DayFit(at, tuple(fits), _observed(at, spot, tuple(fits)))
        out.append(day)
    return tuple(out)


def _observed(
    at: float, spot: Decimal, fits: tuple[tuple[float, ModelFit], ...]
) -> ObservedSurface:
    points = []
    for expires, fitted in fits:
        years = years_to(expires, at)
        parameters = svi_parameters(fitted)
        for strike in STRIKES:
            k = log_moneyness(strike, spot, years)
            points.append(
                VolPoint(float(strike), expires, math.sqrt(parameters.total_variance(k) / years))
            )
    version = hashlib.sha256(
        "\n".join(f.estimate.estimate_id for _, f in fits).encode()  # type: ignore[union-attr]
    ).hexdigest()
    return ObservedSurface(
        VolatilitySurface(SHARE.asset_id, at, tuple(points)), at, FEED, version[:16]
    )


FITS = _fits()
FIT_AT = {day.at: day for day in FITS}


# --------------------------------------------------------------------------- #
# The plan: the straddles sold, and the hedge
# --------------------------------------------------------------------------- #


def held_options(at: float) -> dict[str, Decimal]:
    """The options the book holds at ``at``, after that instant's sales, before its expiries."""

    out: dict[str, Decimal] = {}
    for when, legs in SOLD.items():
        if when <= at:
            for listed in legs:
                if listed.contract.expiry >= at:
                    out[listed.record.asset_id] = -CONTRACTS
    return out


def delta(listed: Listed, at: float, spot: Decimal) -> float:
    """One option's delta per share at ``at``: Black-Scholes at the fitted volatility.

    On its expiry day, what it is about to deliver: one in the money, nothing out.
    """

    contract = listed.contract
    if contract.expiry == at:
        moneyness = spot - contract.strike
        if contract.option_type is OptionType.CALL:
            return 1.0 if moneyness >= _CENT else 0.0
        return -1.0 if -moneyness >= _CENT else 0.0
    vol = FIT_AT[at].volatility(contract.expiry, contract.strike, spot)
    greeks = black_scholes_greeks(contract, spot, vol, RATE, at, carry=CARRY)
    return float(greeks.delta)


def hedge(at: float, spot: Decimal) -> Decimal:
    """The shares that make the book's delta nil, to the nearest share."""

    exposure = sum(
        float(quantity * SHARES_PER_CONTRACT) * delta(BY_ASSET[asset], at, spot)
        for asset, quantity in held_options(at).items()
    )
    return Decimal(repr(-exposure)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)


def plan(hedged: bool) -> dict[tuple[float, str], Decimal]:
    """Targets by instant and asset: the straddles at each sale, the hedge at every close."""

    out: dict[tuple[float, str], Decimal] = {}
    for at, legs in SOLD.items():
        for listed in legs:
            out[(at, listed.record.asset_id)] = -CONTRACTS
    if hedged:
        for at, spot in zip(INSTANTS, SPOTS, strict=True):
            out[(at, SHARE.asset_id)] = hedge(at, spot)
    return out


# --------------------------------------------------------------------------- #
# The records, the data, the schedule
# --------------------------------------------------------------------------- #

SCENARIOS = tuple(
    MarginScenario(
        f"ACME {move:+.0%}, volatility {shift:+.2f}",
        {SHARE.asset_id: Decimal(repr(move))},
        {listed.record.asset_id: Decimal(repr(shift)) for listed in LISTED},
    )
    for move in (-0.10, -0.05, 0.0, 0.05, 0.10)
    for shift in (0.0, 0.05)
)
MODEL = ScenarioMargin(
    SCENARIOS,
    maintenance_ratio=Decimal("0.75"),
    repriced={
        listed.record.asset_id: OptionPricing(None, Decimal(repr(RATE)), CARRY) for listed in LISTED
    },
    surface_feed=FEED,
    surface_max_age=4 * 86400.0,
)
INSTRUMENTS: InstrumentRegistry = declare_margin_model(
    register_instruments(InstrumentRegistry(), (SHARE, *(listed.record for listed in LISTED))),
    MODEL,
)


def dataset() -> MarketDataset:
    """ACME and every listed option at each close, as quotes at their mids."""

    quotes = [
        Quote(SHARE.asset_id, at, spot, spot, Decimal("1E6"), Decimal("1E6"), "SIM", "USD")
        for at, spot in zip(INSTANTS, SPOTS, strict=True)
    ]
    quotes += [
        Quote(asset, at, price, price, Decimal("1E4"), Decimal("1E4"), "SIM", "USD")
        for (at, asset), price in PREMIUMS.items()
    ]
    return MarketDataset.of("EX87-OPTIONS", sorted(quotes, key=lambda q: (q.timestamp, q.asset_id)))


def schedule() -> RunSchedule:
    """Each day's fitted surface as it was delivered, and each sold option's expiry."""

    expiries = [
        ScheduledExpiry(
            OptionExpiry(listed.record.asset_id, SPOTS[INSTANTS.index(listed.contract.expiry)]),
            listed.contract.expiry,
        )
        for legs in SOLD.values()
        for listed in legs
        if listed.contract.expiry in INSTANTS
    ]
    return RunSchedule.of(surfaces=[day.delivered for day in FITS], expiries=expiries)


SCHEDULE = schedule()


class StraddleBook(BaseStrategy):
    """Holds the targets :func:`plan` gives, at each instrument's quote."""

    def __init__(self, hedged: bool) -> None:
        self._plan = plan(hedged)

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
            account=Account("ACC-EX87", "USD", "Example 87", 1.0),
            starting_cash=START_CASH,
            budget=CapitalBudget(
                global_capital=Decimal("10000000"),
                maximum_exposure=Decimal("10000000"),
                cash_buffer=Decimal("0"),
                strategy_budgets={STRATEGY_ID: Decimal("10000000")},
                currency="USD",
            ),
            allocation_constraints=AllocationConstraints(allow_shorting=True),
            risk_limits=RiskLimits(
                order_size=OrderSizeLimit(ample, ample),
                position=PositionLimit(ample, ample),
                exposure=ExposureLimit(ample, ample),
                leverage=LeverageLimit(Decimal("5")),
                margin=MarginLimit(Decimal("1")),
                daily_loss=DailyLossLimit(ample, "UTC"),
                drawdown=DrawdownLimit(Decimal("1")),
            ),
            simulator=ExecutionSimulator(commission_model=FixedCommission(Decimal("0"))),
            instruments=INSTRUMENTS,
            calendars=VenueCalendars({"XNYS": NEW_YORK}),
            fill_timing=FillTiming.SAME_EVENT,
        ),
        fill_policy=ImmediateFill(),
        seed=87,
        start_timestamp=INSTANTS[0] - 60.0,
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


def _running(strategy: StraddleBook) -> RuntimeState:
    state = register_strategy(create_runtime(), STRATEGY_ID, strategy)
    entry = state.strategies[STRATEGY_ID]
    entry, _ = RuntimeSupervisor.configure(entry, {}, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"*"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(state, strategies={STRATEGY_ID: entry})


def run(hedged: bool) -> BacktestResult:
    """The quarter's run, hedged or not."""

    return BacktestEngine.run(
        run_config(), dataset(), _running(StraddleBook(hedged)), context_factory, schedule=SCHEDULE
    )


def margin(result: BacktestResult, at: float) -> MarginPosition:
    """The book's margin at ``at``, as the scenario model gives it."""

    position = margin_position(result.state, NO_RATES, at)
    assert position is not None
    return position


# --------------------------------------------------------------------------- #
# Reading the result
# --------------------------------------------------------------------------- #


def daily_equity(result: BacktestResult) -> list[Decimal]:
    """The book's equity at each close: the last snapshot of each instant."""

    closes: dict[float, Decimal] = {}
    for point in result.equity_curve:
        closes[point.timestamp] = point.total_equity
    return [closes[at] for at in INSTANTS]


def in_the_money(listed: Listed, spot: Decimal) -> bool:
    """Whether the clearing house's rule exercises ``listed`` at ``spot``: a cent in the money."""

    contract = listed.contract
    payoff = (
        spot - contract.strike
        if contract.option_type is OptionType.CALL
        else contract.strike - spot
    )
    return payoff >= _CENT
