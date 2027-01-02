"""S45-01: own a Tokyo dividend over its ex-day, and sell the market beside it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from alphalab.api import TimestampReading
from alphalab.backtesting import (
    BacktestEngine,
    DistributionColumns,
    Funding,
    RunSchedule,
    ScheduledDistribution,
    read_dated,
    run_provenance,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.settlement import SettlementBasis, SettlementRule, settlement_date
from alphalab.core.enums import AssetType
from alphalab.data.source import SourceKind, raw_source_from_bytes
from alphalab.data.time import DateOnlyPolicy, TimestampFormat
from alphalab.execution.charges import BOTH_SIDES, Charge, ChargeBasis, ChargeRate, ChargeSchedule
from alphalab.execution.costs import NoImpact, NoSlippage, NoSpread
from alphalab.execution.policy import FillTiming, RestRemainder, SharedLiquidityCap
from alphalab.instrument.controls import BandAction, PriceBand, TradingControls
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    Book,
    D,
    Draw,
    at,
    backtest,
    bar,
    bought,
    cash,
    every_driver,
    held,
    hours,
    known,
    order,
    recorded_rates,
    share,
    to_grid,
    went_through,
)

E = Experiment(
    1,
    "Own a Tokyo dividend over its ex-day, and sell the market beside it",
    hypothesis="A Japanese share falls on its ex-day by less than its dividend, because whoever "
    "sets its price pays tax on the dividend and not on the fall. Whoever is taxed less than that "
    "earns the difference for one night of risk.",
    rationale="Year-end dividends are recorded on one day for most of the market, are forecast by "
    "their companies months ahead and are paid in June, so many holders want to be rid of them, or "
    "to have them, on the same two days.",
    markets=("Japan",),
    instruments="Four shares in yen, in lots of a hundred, and a future on an index of the market.",
    data="Simulated: a market factor, each share's own noise, and an ex-day fall of four fifths of "
    "the forecast dividend. The yen is recorded: the Federal Reserve's weekly rates of 2025.",
    conventions=("M08", "M09", "M35", "M36"),
    construction="Weights in proportion to the forecast yield, and a future short of the same "
    "value.",
    execution="Bought at the open of the last day with the right and sold at the open of the next.",
    risk_and_accounting="Tax withheld, a receivable for three months in a currency that moves, and "
    "variation margin on the hedge.",
    limitations="The fall is one the simulation was given: that prices behave so is what the "
    "strategy would have to show of real ex-days, which need prices no public page supplies.",
)

SID = "TOKYO"
XTKS = hours("XTKS", "Asia/Tokyo", ("09:00", "11:30"), ("12:30", "15:30"))
CYCLE = SettlementRule(SettlementBasis.TRADING_DAYS, 2)
LOTS = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(100), D(100)))
SHARES = tuple(share(name, "XTKS", "JPY") for name in ("HOKU", "KAWA", "MORI", "TANI"))
FUTURE = InstrumentRecord(
    "INDEX-FUTURE", AssetType.FUTURE, "XOSE", "JPY",
    economics=InstrumentEconomics(D(1000), SettlementModel.FUTURES_VARIATION),
)  # fmt: skip
IDS = tuple(asset.asset_id for asset in SHARES)
BASE = dict(zip(IDS, (2850.0, 4120.0, 1975.0, 3340.0), strict=True))
#: What each company said in February it would pay, and what its board paid in the end.
FORECAST = dict(zip(IDS, (60, 95, 40, 110), strict=True))
PAID = dict(zip(IDS, (60, 95, 45, 70), strict=True))
#: One of them says in March that it will be less.
CUT = (IDS[3], 70)
KEPT = 0.8
TAX = D("0.15315")
YEN = D(100_000_000)
NOTHING = D(0)


def ex_day(record: date) -> date:
    """The first day a purchase settles too late to be on the register on ``record``."""

    day = record - timedelta(days=10)
    while settlement_date(CYCLE, day, XTKS) <= record:
        day += timedelta(days=1)
        while not XTKS.is_trading_day(day):
            day += timedelta(days=1)
    return day


@dataclass(frozen=True)
class Market:
    """The days about one ex-day: bars of the shares and the future, and the day itself."""

    bars: tuple[Any, ...]
    ex: date
    opens: Mapping[tuple[str, date], Decimal]
    days: tuple[date, ...]


def market(record_day: date, seed: int, kept: float = KEPT, *, crash: float = 0.0) -> Market:
    """Eight sessions about the ex-day, drawn from ``seed``.

    Each day has a move of the whole market, half of it overnight; each share its own beside it. At
    the ex-day's open every share falls by ``kept`` of what its company last said it would pay,
    and the third by ``crash`` besides.
    """

    draw, ex = Draw(seed), ex_day(record_day)
    days = [ex + timedelta(days=n) for n in range(-8, 6) if XTKS.is_trading_day(ex + timedelta(n))]
    due = {**FORECAST, CUT[0]: CUT[1]}
    level, prices = 2700.0, dict(BASE)
    bars, opens = [], {}
    for day in days:
        stamp = at("Asia/Tokyo", day, "15:30")
        night, session = draw.normal(0.006), draw.normal(0.006)
        first = level * (1 + night)
        level = first * (1 + session)
        bars.append(bar(FUTURE, stamp, to_grid(level, "0.25"), opens=to_grid(first, "0.25")))
        opens[FUTURE.asset_id, day] = to_grid(first, "0.25")
        for asset in IDS:
            start = prices[asset] * (1 + night + draw.normal(0.001))
            if day == ex:
                start -= kept * due[asset]
                start *= 1 - (crash if asset == IDS[2] else 0.0)
            prices[asset] = start * (1 + session + draw.normal(0.001))
            opens[asset, day] = to_grid(start, "1")
            bars.append(bar(asset, stamp, to_grid(prices[asset], "1"), opens=opens[asset, day]))
    return Market(tuple(bars), ex, opens, tuple(days))


MARCH = date(2025, 3, 31)
ONE = market(MARCH, 451)


def dividends(ex: date, **stated: Any) -> list[ScheduledDistribution]:
    """What the shares pay to whoever holds them when Tokyo opens on ``ex``."""

    opening = at("Asia/Tokyo", ex, "09:00")
    return [ScheduledDistribution(asset, D(PAID[asset]), "JPY", opening, **stated) for asset in IDS]


class OwnsTheDividend(KeepsState):
    """Buys for the last day with the right, and sells into the first without it.

    It is told of forecasts and knows the settlement cycle; it is never told what is paid.
    ``peek`` is what a careless version would use: the amounts as they are found in a table today.
    """

    KEEPS = ("forecast",)

    def __init__(
        self,
        ex: date,
        *,
        capital: Decimal = YEN / 2,
        hedged: bool = False,
        lot: int = 1,
        forecast: Mapping[str, Decimal] | None = None,
        peek: Mapping[str, int] | None = None,
    ) -> None:
        self.buys = ex - timedelta(days=1)
        while not XTKS.is_trading_day(self.buys):
            self.buys -= timedelta(days=1)
        self.asks = self.buys - timedelta(days=1)
        while not XTKS.is_trading_day(self.asks):
            self.asks -= timedelta(days=1)
        self.capital, self.hedged, self.lot = capital, hedged, lot
        self.peek = peek
        self.forecast = dict(forecast or {})

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.forecast[event.record.subject] = event.record.value
        return ()

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        today = XTKS.local_datetime(event.timestamp).date()
        if today == self.asks:
            return tuple(self.buy(context, event.timestamp))
        if today >= self.buys:
            return tuple(self.sell(context, event.timestamp))
        return ()

    def buy(self, context: Any, now: float) -> Iterable[Intent]:
        prices = {asset: context.market.price(asset) for asset in IDS}
        due = {asset: D(self.peek[asset]) if self.peek else self.forecast[asset] for asset in IDS}
        yields = {asset: due[asset] / prices[asset] for asset in IDS}
        whole, spent = sum(yields.values()), D(0)
        for asset in SHARES:
            one = asset.asset_id
            units = self.capital * yields[one] / whole / prices[one] // self.lot * self.lot
            spent += units * prices[one]
            yield order(SID, asset, units, now)
        if self.hedged:
            point = context.market.price(FUTURE.asset_id) * 1000
            yield order(SID, FUTURE, -(spent / point).quantize(D(1)), now)

    def sell(self, context: Any, now: float) -> Iterable[Intent]:
        """Whatever is still held, and as much of the hedge as that no longer needs."""

        left = D(0)
        for asset in SHARES:
            units = context.holdings.quantity(asset.asset_id)
            working = context.orders.net_quantity(asset.asset_id)
            left += units * context.market.price(asset.asset_id)
            if units + working > 0:
                yield order(SID, asset, -(units + working), now)
        short = context.holdings.quantity(FUTURE.asset_id)
        if short < 0:
            point = context.market.price(FUTURE.asset_id) * 1000
            keep = (
                (left / point).quantize(D(1))
                if context.orders.net_quantity(SHARES[2].asset_id)
                else D(0)
            )
            if -short > keep:
                yield order(SID, FUTURE, -short - keep, now)


SAID = {asset: D(amount) for asset, amount in FORECAST.items()}
YEN_BOOK = Book(
    (*SHARES, FUTURE), ONE.bars, cash=YEN, currency="JPY", timing=FillTiming.NEXT_OPEN,
    schedule=RunSchedule.of(distributions=dividends(ONE.ex)),
)  # fmt: skip


def after_tax(units: Decimal, asset: str, tax: Decimal) -> Decimal:
    """What a holding is paid, the dividend and the tax each in whole yen."""

    gross = units * PAID[asset]
    return gross.quantize(D(1)) - (gross * tax).quantize(D(1))


def by_hand(run: RunState, seen: Market, *, tax: Decimal = NOTHING) -> tuple[Decimal, Decimal]:
    """What the shares bought lost overnight and what they were paid for it, from the tape."""

    lost = paid = D(0)
    before = seen.days[seen.days.index(seen.ex) - 1]
    for asset in SHARES:
        units = bought(run, asset)[0][1]
        one = asset.asset_id
        lost += units * (seen.opens[one, before] - seen.opens[one, seen.ex])
        paid += after_tax(units, one, tax)
    return lost, paid


@E.iteration(
    why="To see whether the engine pays a dividend to whoever holds at the open of the ex-day, and "
    "what the idea earns when nothing is in its way.",
    changed="The idea alone: four shares bought at the last open with the right and sold at the "
    "first without it, in yen, for nothing.",
    remains="It is told the ex-day and what will be paid, both of which a researcher has to find. "
    "One night of a whole market's risk is in the answer.",
)
def test_1_one_night_with_the_right_to_a_dividend() -> Results:
    run = backtest(YEN_BOOK.inputs(lambda: {SID: OwnsTheDividend(ONE.ex, forecast=SAID)}))
    lost, paid = by_hand(run, ONE)
    assert cash(run, "JPY") == YEN - lost + paid
    assert all(held(run, asset) == 0 for asset in SHARES)
    return {
        "dividends received, yen": paid,
        "lost overnight, yen": lost,
        "kept of the dividend by the price": float(lost / paid),
        "earned, basis points of what was held": float((paid - lost) / (YEN / 2)) * 1e4,
    }


#: The forecasts of February, the cut of March, and what the boards decided in May.
TOLD = known(
    "dividends",
    [
        *(
            (asset, "dividend", amount, at("Asia/Tokyo", "2025-02-13", "15:30"),
             at("Asia/Tokyo", "2025-02-13", "15:30"))
            for asset, amount in FORECAST.items()
        ),
        (CUT[0], "dividend", CUT[1], at("Asia/Tokyo", "2025-02-13", "15:30"),
         at("Asia/Tokyo", "2025-03-24", "15:30")),
        *(
            (asset, "dividend", amount, at("Asia/Tokyo", "2025-05-13", "15:30"),
             at("Asia/Tokyo", "2025-05-13", "15:30"))
            for asset, amount in PAID.items()
        ),
    ],
)  # fmt: skip


@E.iteration(
    why="Iteration 1 was told what nobody knows in March: the day was given to it, and the amounts "
    "were the ones decided in May.",
    changed="The ex-day is worked out from the settlement cycle and the record date, and the "
    "forecasts arrive as their companies published them, one of them cut in March.",
    remains="No lots, no tax, no months of waiting, and the market's own night is still the most "
    "of the risk.",
)
def test_2_the_day_and_the_amounts_are_what_was_known() -> Results:
    # Three year-ends: a Friday, a Sunday and a Monday. Each ex-day is two sessions before.
    days = [ex_day(date(year, 3, 31)) for year in (2023, 2024, 2025)]
    assert days == [date(2023, 3, 30), date(2024, 3, 28), date(2025, 3, 28)]
    schedule = RunSchedule.of(distributions=dividends(ONE.ex), observations=TOLD)
    book = replace(YEN_BOOK, schedule=schedule)
    topics = ("slices", "observations")
    told = backtest(book.inputs(lambda: {SID: OwnsTheDividend(ONE.ex)}, topics=topics))
    peeking = backtest(
        book.inputs(lambda: {SID: OwnsTheDividend(ONE.ex, peek=PAID)}, topics=topics)
    )
    # Other amounts in May change what is paid, and nothing that was decided in March.
    later = [replace(each, per_unit=each.per_unit * 2) for each in dividends(ONE.ex)]
    other = backtest(
        replace(
            book, schedule=RunSchedule.of(distributions=later, observations=TOLD)
        ).inputs(lambda: {SID: OwnsTheDividend(ONE.ex)}, topics=topics)
    )  # fmt: skip
    assert [bought(told, asset) for asset in SHARES] == [bought(other, asset) for asset in SHARES]
    assert [bought(told, asset) for asset in SHARES] != [bought(peeking, asset) for asset in SHARES]
    lost, paid = by_hand(told, ONE)
    assert cash(told, "JPY") == YEN - lost + paid
    # Bought on the record date itself, a holder is registered two days too late.
    late = backtest(book.inputs(lambda: {SID: OwnsTheDividend(MARCH, forecast=SAID)}))
    fell = sum((q * p for asset in SHARES for _, q, p, _ in bought(late, asset)), D(0))
    assert cash(late, "JPY") == YEN - fell
    return {
        "ex-days of 2023, 2024 and 2025": [day.isoformat() for day in days],
        "earned with what was known, yen": cash(told, "JPY") - YEN,
        "earned by one who saw May's amounts, yen": cash(peeking, "JPY") - YEN,
        "earned by one who bought for the record date, yen": cash(late, "JPY") - YEN,
    }


JUNE = at("Asia/Tokyo", "2025-06-27", "09:00")
REAL_SHARES = tuple(replace(asset, economics=LOTS) for asset in SHARES)


def dollars(seen: Market, *, paid_at: float = JUNE) -> Book:
    """An account in dollars that borrows its yen, is paid in June and is taxed on it."""

    rates = [
        rate
        for day, value in recorded_rates("JPY")
        if date(2025, 3, 14) <= day <= date(2025, 7, 3)
        for stamp in (at("America/New_York", day, "12:00"),)
        for rate in (
            FxRate("USD", "JPY", value, stamp, "H.10"),
            FxRate("JPY", "USD", 1 / value, stamp, "H.10"),
        )
    ]
    # The market is shown twice more: when the money arrives, and a week after.
    late = [
        bar(asset, at("Asia/Tokyo", day, "15:30"), seen.bars[n - 5].close)
        for day in (date(2025, 6, 26), date(2025, 6, 27), date(2025, 7, 4))
        for n, asset in enumerate((FUTURE, *SHARES))
    ]
    return Book(
        (*REAL_SHARES, FUTURE), (*seen.bars, *late), cash=D(1_000_000),
        settles=frozenset({"JPY"}), timing=FillTiming.NEXT_OPEN,
        schedule=RunSchedule.of(
            distributions=dividends(seen.ex, paid_at=paid_at, withholding=TAX), rates=rates,
            fundings=[Funding(YEN, "JPY", seen.bars[0].timestamp - 0.5)], observations=TOLD,
        ),
    )  # fmt: skip


TOPICS = ("slices", "observations")


def hedged(lot: int = 100) -> OwnsTheDividend:
    return OwnsTheDividend(ONE.ex, hedged=True, lot=lot)


@E.iteration(
    why="A foreign holder has lots of a hundred, loses 15.315% of the dividend at source, waits "
    "until late June for the rest in a currency that moves, and need not own the market to own a "
    "dividend.",
    changed="Lots, tax withheld, payment on 27 June, an account in dollars at the recorded yen, "
    "and a short future of the shares' value.",
    remains="Every order fills whole at the price of the open, for nothing.",
)
def test_3_a_foreign_holder_hedged_and_paid_in_june() -> Results:
    book = dollars(ONE)
    run = backtest(book.inputs(lambda: {SID: hedged()}, topics=TOPICS))
    lost, paid = by_hand(run, ONE, tax=TAX)
    before = ONE.days[ONE.days.index(ONE.ex) - 1]
    contracts = bought(run, FUTURE)[0][1]
    hedge = (
        contracts * 1000 * (ONE.opens[FUTURE.asset_id, ONE.ex] - ONE.opens[FUTURE.asset_id, before])
    )
    assert cash(run, "JPY") == YEN - lost + paid + hedge
    assert all(bought(run, asset)[0][1] % 100 == 0 for asset in REAL_SHARES)
    # Until it is paid it is a claim: worth something, and nothing that can be spent.
    waiting = backtest(
        replace(book, data=[each for each in book.data if each.timestamp < JUNE]).inputs(
            lambda: {SID: hedged()}, topics=TOPICS
        )
    )
    owed = sum((each.cash for each in waiting.pipeline.portfolio.unsettled), D(0))
    assert owed == paid
    assert not any(each.pending_at(JUNE) for each in run.pipeline.portfolio.unsettled)
    bare = backtest(book.inputs(lambda: {SID: OwnsTheDividend(ONE.ex, lot=100)}, topics=TOPICS))
    return {
        "dividends after tax, yen": paid,
        "owed until June, yen": owed,
        "lost overnight on the shares, yen": lost,
        "earned by the hedge, yen": hedge,
        "earned hedged, yen": cash(run, "JPY") - YEN,
        "earned unhedged, yen": cash(bare, "JPY") - YEN,
    }


BROKER = ChargeSchedule(
    (Charge("brokerage", ChargeBasis.VALUE, (ChargeRate(D("0.0002")),), BOTH_SIDES),)
).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())


@E.iteration(
    why="Everyone sells at the same open. A tenth of what trades is as much as one account can be, "
    "and a share whose company has bad news that morning cannot be sold at all.",
    changed="Two basis points on every trade, a tenth of each day's volume, and one share that "
    "opens at its limit down, 400 yen below, and stays there two days.",
    remains="One ex-day, one amount kept by the price.",
)
def test_4_when_everyone_sells_at_once() -> Results:
    seen = market(MARCH, 451, crash=0.3)
    third = SHARES[2]
    close = next(
        b.close for b in seen.bars
        if b.asset_id == third.asset_id and b.timestamp == at("Asia/Tokyo", seen.days[
            seen.days.index(seen.ex) - 1], "15:30")
    )  # fmt: skip
    floor = close - 400
    days = seen.days[seen.days.index(seen.ex) :]
    pinned = {at("Asia/Tokyo", day, "15:30") for day in days[:2]}
    data = [
        bar(third, b.timestamp, floor)
        if b.asset_id == third.asset_id and b.timestamp in pinned
        else replace(b, volume=D(60_000))
        for b in seen.bars
    ]
    limits = TradingControls(
        bands=(
            PriceBand(
                third.asset_id, at("Asia/Tokyo", days[0], "00:00"),
                at("Asia/Tokyo", days[2], "00:00"), floor, close + 400, BandAction.REFUSE,
                locks=True,
            ),
        )
    )  # fmt: skip
    book = replace(
        dollars(seen), costs=BROKER, policy=SharedLiquidityCap(D("0.1"), sizes_required=False),
        remainder=RestRemainder(events=6), controls=limits,
        calendars=VenueCalendars({"XTKS": XTKS, "XOSE": XTKS}),
    )  # fmt: skip
    book = replace(
        book, data=[*data, *(b for b in book.data if b.timestamp > seen.bars[-1].timestamp)]
    )
    run = backtest(book.inputs(lambda: {SID: hedged()}, topics=TOPICS))
    sold = [stamp for stamp, quantity, _, _ in bought(run, third) if quantity < 0]
    assert sold and min(sold) > max(pinned), "nobody buys at a locked limit"
    assert all(held(run, asset) == 0 for asset in (*REAL_SHARES, FUTURE))
    volume = {(b.asset_id, b.timestamp): b.volume for b in book.data}
    for asset in SHARES:
        for stamp in {stamp for stamp, *_ in bought(run, asset)}:
            took = sum(abs(q) for at_, q, _, _ in bought(run, asset) if at_ == stamp)
            assert took <= volume[asset.asset_id, stamp] / 10
    fees = sum((fee for asset in (*SHARES, FUTURE) for *_, fee in bought(run, asset)), D(0))
    flows = sum(
        (q * p * (1000 if asset is FUTURE else 1)
         for asset in (*SHARES, FUTURE) for _, q, p, _ in bought(run, asset)),
        D(0),
    )  # fmt: skip
    paid = sum(
        (
            after_tax(sum((q for _, q, _, _ in bought(run, asset) if q > 0), D(0)), one, TAX)
            for asset, one in zip(SHARES, IDS, strict=True)
        ),
        D(0),
    )
    assert cash(run, "JPY") == YEN - flows - fees + paid
    return {
        "fills": len(run.pipeline.fills),
        "days until the last share was sold": (
            date.fromtimestamp(max(sold)) - date.fromtimestamp(min(pinned))
        ).days,
        "commission, yen": fees,
        "earned, yen": cash(run, "JPY") - YEN,
    }


FILE = "code,ex,paid,yen,withheld\n" + "".join(
    f"{asset.symbol},2025-03-28,2025-06-27,{PAID[asset.asset_id]},0.15315\n" for asset in SHARES
)
READING = TimestampReading(TimestampFormat.DATE_ONLY, "Asia/Tokyo", DateOnlyPolicy.START_OF_DAY)


@E.iteration(
    why="One ex-day with one amount kept says nothing of when the idea stops working, and a result "
    "is worth what it can be reproduced from.",
    changed="The amount the price keeps is swept, and the point of no gain compared with the tax. "
    "The dividends are read from a file the run cites, and the run goes through every driver.",
    remains="What prices keep of a dividend in Tokyo is not known from here.",
)
def test_5_it_stops_working_where_the_tax_says() -> Results:
    def earned(kept: float) -> Decimal:
        """The average over forty ex-days."""

        total = D(0)
        for seed in range(451, 491):
            book = dollars(market(MARCH, seed, kept))
            total += cash(backtest(book.inputs(lambda: {SID: hedged()}, topics=TOPICS)), "JPY")
        return total / 40 - YEN

    grid = {kept: earned(kept) for kept in (0.6, 1.0)}
    (low, a), (high, b) = grid.items()
    even = low + (high - low) * float(a / (a - b))
    # Nothing is earned where the price keeps what the holder does: what was paid less its tax,
    # over what the market thought would be.
    plain = backtest(dollars(ONE).inputs(lambda: {SID: hedged()}, topics=TOPICS))
    units = {asset.asset_id: bought(plain, asset)[0][1] for asset in SHARES}
    thought = {**FORECAST, CUT[0]: CUT[1]}
    fair = float(
        (1 - TAX)
        * sum(q * PAID[one] for one, q in units.items())
        / sum(q * thought[one] for one, q in units.items())
    )
    # What the four shares do by themselves is a hundredth of a percent over forty nights, beside
    # dividends of two percent: this is three times what chance would do.
    assert abs(even - fair) < 0.015, (even, fair)
    source = raw_source_from_bytes(
        SourceKind.UPLOADED_FILE, "dividends.csv", FILE.encode(), JUNE, "text/csv", "utf-8"
    )
    table = [dict(zip(FILE.split("\n")[0].split(","), line.split(","), strict=True))
             for line in FILE.split("\n")[1:-1]]  # fmt: skip
    read = read_dated(
        table, "Tokyo dividends", source,
        DistributionColumns("code", "yen", "ex", currency_is="JPY", paid_at="paid",
                            withholding="withheld"),
        READING, assets={asset.symbol: asset.asset_id for asset in SHARES},
    )  # fmt: skip
    book = dollars(ONE)
    schedule = RunSchedule.of(
        distributions=read.records, observations=TOLD,
        rates=[entry.item for entry in book.schedule.entries if isinstance(entry.item, FxRate)],
        fundings=[Funding(YEN, "JPY", ONE.bars[0].timestamp - 0.5)],
    )  # fmt: skip
    inputs = replace(book, schedule=schedule).inputs(lambda: {SID: hedged()}, topics=TOPICS)
    run = every_driver(inputs)
    assert cash(run, "JPY") == cash(plain, "JPY")
    result = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts, schedule=schedule
    )
    cited = run_provenance(result, schedule=schedule, transforms=(read.citation,))
    assert cited.transforms[0].transform_id == read.version
    went_through("provenance that cites a file")
    return {
        "earned by what the price keeps, yen": {str(k): v.quantize(D(1)) for k, v in grid.items()},
        "kept where nothing is earned": even,
        "what a holder keeps, by hand": fair,
    }
