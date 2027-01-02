"""One idea and its market: a coin's dated future sold against the perpetual that follows the coin.

T45-05's (``test_one_idea_all_the_way.py``), in a module of its own because a research cluster's
worker imports an experiment by its module's name.

A dated future on a coin is worth more than the coin while those who want to be long pay for it.
Whoever holds the perpetual and is short the future earns what is over, less the funding the
perpetual pays, and owns none of the coin's price. The one thing to choose is how much has to be
over before it is worth holding. All of it is made up here: the coin, what its futures are over it,
the funding, and the venue and what it charges.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import ROUND_FLOOR, Decimal
from typing import Any, Final

from alphalab import lab
from alphalab.backtesting import MarketDataset, RunSchedule, ScheduledFundingRate
from alphalab.backtesting.capture import (
    CaptureSpec,
    CashFlows,
    Costs,
    FixedInterval,
    Insolvency,
    ReturnExtractor,
)
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.conventions import InstrumentEconomics, LotSpecification, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.crypto import (
    CryptoInstrument,
    FeeSchedule,
    InstrumentType,
    PriceSource,
    VenueSpecification,
    crypto_venue_execution,
    funding_instants,
)
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import NoSlippage, QuotedHalfSpread
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.futures import (
    ContractChain,
    FutureContract,
    RollEvent,
    RollPolicy,
    RollTrigger,
    active_contract_at,
    roll_schedule,
)
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lifecycle.designs import FullSample, Lockbox
from alphalab.lifecycle.experiments import TrialLimits
from alphalab.market.quote import Quote
from alphalab.research import ParameterSpace
from alphalab.runtime import PackagesAtVenue
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig
from alphalab.scheduler import CronSchedule
from alphalab.strategy import Intent, IntentKind, KeepsState, Leg, StrategyContext

D = Decimal
HOUR, DAY = 3600.0, 86_400.0
START: Final = 1_767_225_600.0  # 2026-01-01, UTC
DAYS: Final = 90
#: The last thirty days are kept from the search, and are what is then traded.
HELD: Final = START + 60 * DAY
SID: Final = "CARRY"
VENUE: Final = "XCRY"
CASH: Final = D("200000.00")
#: A contract is a tenth of a coin.
SIZE: Final = D("0.1")
UNITS: Final = 40
#: What a year is, in the terms the basis is said in.
YEAR: Final = 365 * DAY

#: The venue, as its rule book would state it: what it charges, and how often funding is paid.
RULES: Final = VenueSpecification(
    VENUE, 8, FeeSchedule(D("2"), D("5")), PriceSource.MARK, D(5), "USD"
)
LISTED: Final = CryptoInstrument("COIN", "USD", InstrumentType.PERPETUAL, VENUE, SIZE)
MARGIN: Final = MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.06"))
ONE: Final = LotSpecification(D(1), D(1))
#: What the venue calls each of them on its wire.
WIRE: Final = "THEVENUE"


def _listed(
    symbol: str, kind: AssetType, settles: SettlementModel, wire: str, last: float | None = None
) -> InstrumentRecord:
    return InstrumentRecord(
        symbol, kind, VENUE, "USD", last_trade_at=last, margin=MARGIN, aliases={WIRE: wire},
        economics=InstrumentEconomics(LISTED.contract_size, settles, lot=ONE),
    )  # fmt: skip


PERPETUAL: Final = _listed("COIN-PERP", AssetType.CRYPTO, SettlementModel.PERPETUAL, "COINUSD")
#: Three months of it, each ending at eight in the morning, and the record of each.
CHAIN: Final = ContractChain(
    "COIN",
    tuple(
        FutureContract("COIN", at, at, SIZE, D("0.5"), "USD")
        for at in (START + days * DAY + 8 * HOUR for days in (35, 70, 120))
    ),
)
MONTHS: Final = {
    contract.expiry: _listed(
        f"COIN-{n}",
        AssetType.FUTURE,
        SettlementModel.FUTURES_VARIATION,
        f"COIN{n}",
        contract.expiry,
    )
    for n, contract in enumerate(CHAIN.contracts, 1)
}
RECORDS: Final = (PERPETUAL, *MONTHS.values())
REGISTRY: Final = register_instruments(InstrumentRegistry(), RECORDS)
#: Out of each month five days before it ends.
ROLLS: Final[tuple[RollEvent, ...]] = roll_schedule(
    CHAIN, RollPolicy(RollTrigger.CALENDAR_DAYS_BEFORE_EXPIRY, 5)
)


def front(at: float) -> InstrumentRecord:
    """The month that is traded at ``at``."""

    return MONTHS[active_contract_at(CHAIN, ROLLS, at).expiry]


def over(future: Decimal, perpetual: Decimal, left: float) -> float:
    """What the future is over the perpetual, as a rate for a year, ``left`` seconds from its end.

    So a month that is over by as much is over by less a year, the further off it ends.
    """

    return float(future / perpetual - 1) * YEAR / left


# --------------------------------------------------------------------------- #
# The market
# --------------------------------------------------------------------------- #


def _market() -> tuple[tuple[Quote, ...], tuple[ScheduledFundingRate, ...]]:
    """Every eight hours: the coin, each month over it, and the funding the perpetual pays.

    Funding is paid on the hour, and what is quoted is a minute after it.
    """

    drawn = random.Random(2026)
    coin, rate, funding = 50_000.0, 0.10, 0.0001
    quotes: list[Quote] = []
    paid: list[ScheduledFundingRate] = []
    for at in funding_instants(START, START + DAYS * DAY, RULES.funding_interval_hours, START):
        coin *= math.exp(drawn.gauss(0.0, 0.012))
        rate += 0.10 * (0.10 - rate) + drawn.gauss(0.0, 0.018)
        funding += 0.2 * (0.00008 - funding) + drawn.gauss(0.0, 0.00006)
        paid.append(ScheduledFundingRate(PERPETUAL.asset_id, D(f"{funding:.6f}"), at))
        now = at + 60.0
        mids = [(PERPETUAL, coin)] + [
            (record, coin * math.exp(rate * (ends - at) / YEAR))
            for ends, record in MONTHS.items() if now < ends
        ]  # fmt: skip
        for record, mid in mids:
            price, half = D(f"{mid:.0f}"), D("2.5")
            quotes.append(
                Quote(
                    record.asset_id, now, price - half, price + half, D(500), D(500), VENUE, "USD"
                )
            )
    return tuple(quotes), tuple(paid)


QUOTES, FUNDING = _market()
SEARCHED: Final = MarketDataset.of("COIN-CARRY", QUOTES)
#: The funding, as it is paid.
SCHEDULE: Final = RunSchedule.of(funding_rates=FUNDING)
#: When the desk looks at what is still waiting: each day at five past midnight.
REVIEW: Final = CronSchedule("5 0 * * *", "UTC")


# --------------------------------------------------------------------------- #
# The strategy
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Settings:
    """What is searched: how much a year a month has to be over to be worth holding."""

    worth: float


class Carry(KeepsState):
    """Long the perpetual and short the front month, once the month is over it by enough.

    A package waits at the price at which the month is over by just ``worth`` a year, and the daily
    review takes back one still waiting, since what that price is moves as the month draws in. What
    is held goes at the market once it is over by half as much, or its month is rolled.
    """

    KEEPS = ("seen", "reviewed")

    def __init__(self, settings: Settings) -> None:
        self.worth = settings.worth
        #: What the month was over, by its own reading, at each instant it read it.
        self.seen: dict[str, float] = {}
        #: The review it has asked to be woken for.
        self.reviewed = 0.0

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.timestamp
        asked = []
        if self.reviewed <= at:
            self.reviewed = REVIEW.next_after(at) or at
            wait = D(repr(self.reviewed)) - D(repr(at))
            asked.append(Intent(SID, "review", wait, timestamp=at, kind=IntentKind.WAKE))
        month = front(at)
        future, perpetual = (context.market.price(r.asset_id) for r in (month, PERPETUAL))
        if future is None or perpetual is None or month.last_trade_at is None:
            return asked
        left = month.last_trade_at - at
        self.seen[repr(at)] = is_over = over(future, perpetual, left)
        if context.orders:
            return asked  # what was asked for is still to be done
        held = [r for r in MONTHS.values() if context.holdings.quantity(r.asset_id)]
        if held:
            if held != [month] or is_over < self.worth / 2:
                asked.append(_both(held[0], -UNITS, at))
            return asked
        wanted = SIZE * perpetual * D(repr(self.worth * left / YEAR))
        most = -wanted.quantize(D("0.01"), ROUND_FLOOR)
        asked.append(_both(month, UNITS, at, OrderTerms.limit(most, TimeInForce.GTC)))
        return asked

    def on_timer(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if not context.orders:
            return ()
        return (Intent(SID, SID, D(0), timestamp=event.timestamp, kind=IntentKind.CANCEL),)


def _both(month: InstrumentRecord, units: int, at: float, terms: OrderTerms = MARKET) -> Intent:
    legs = (Leg(PERPETUAL.asset_id, D(1)), Leg(month.asset_id, D(-1)))
    return Intent(SID, SID, D(units), timestamp=at, kind=IntentKind.PACKAGE, legs=legs, terms=terms)


# --------------------------------------------------------------------------- #
# The account, and the search
# --------------------------------------------------------------------------- #


def configured(start: float = START - 1.0) -> RunConfig:
    """A crypto account on margin: what its venue charges a taker, half the spread it quotes.

    Its venue trades packages, and the one configuration says so to a backtest, which reads none
    of it, and to the session after it.
    """

    whole = D(10**9)
    limits = lab.cash_account_limits(CASH, units=D(10_000), zone="UTC")
    limits = replace(
        limits,
        order_size=replace(limits.order_size, max_notional=whole),
        position=replace(limits.position, max_notional=whole),
        exposure=replace(limits.exposure, max_gross_exposure=whole, max_net_exposure=whole),
        leverage=replace(limits.leverage, max_leverage=D(10)),
        margin=replace(limits.margin, max_margin_utilization=D(10)),
    )
    built = lab.run_config(
        account="ACC-CARRY", currency="USD", cash=CASH, strategies={SID: CASH * 10},
        cash_buffer=D(0), limits=limits, shorting=True, whole_units=True,
        commission=PercentageCommission(RULES.fees.taker_bps / D(10_000)), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=2026, start=start,
    )  # fmt: skip
    built = lab.with_capital(built, CASH * 10)
    there = crypto_venue_execution(
        RULES, spread=QuotedHalfSpread(), slippage=NoSlippage(), latency=ConstantLatency(0.0)
    )
    pipeline = replace(
        built.pipeline, venues={VENUE: there}, packages_at_venue=PackagesAtVenue.WHOLE
    )
    return replace(built, pipeline=pipeline)


#: What it listens to.
TOPICS: Final = frozenset({"slices", "orders", "fills"})


def experiment(session: lab.Session) -> lab.Experiment:
    """The search: six answers to how much has to be over, the last thirty days kept from it.

    Each is read at every quote. A perpetual is paid its funding between them, only while it is
    held, so a run's own instants would be different ones for each answer.
    """

    series = ReturnExtractor(
        FixedInterval(seconds=8 * HOUR, origin=START + 60.0),
        Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE,
    )  # fmt: skip
    return lab.experiment(
        session, name="how-much-over", fingerprint=lab.fingerprint(SID, Carry, over, front),
        idea=Carry, configuration_type=Settings,
        space=ParameterSpace.grid({"worth": [0.02, 0.05, 0.08, 0.11, 0.14, 0.50]}),
        data=SEARCHED, schedule=SCHEDULE, config=configured(), subscriptions=TOPICS,
        capture=CaptureSpec(series, trace=False),
        retention=RetentionPolicy(market_history=64, steps=8, audit_events=64, results=64),
        validation=FullSample(Lockbox(HELD, None)), seed=2026, limits=TrialLimits(None),
        parent=None,
    )  # fmt: skip


def opened() -> lab.Session:
    """A notebook of its own, with what is believed written before anything is run."""

    return lab.session(
        name="coin-carry",
        hypothesis="a dated future is over its perpetual by more than the funding it costs to hold",
        store=lab.memory_store(),
    )


#: What a cluster's worker imports.
DEFINITION: Final = experiment(opened()).definition
