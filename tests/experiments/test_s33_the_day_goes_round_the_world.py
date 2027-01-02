"""S45-33: what one market's day says of the next one to open, read by a recurrent network."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any, Final

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import OrderTerms
from alphalab.data.calendar import MarketCalendar
from alphalab.deep_learning import NetworkTask, RecurrentNetwork
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import (
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
)
from alphalab.execution.policy import FillTiming, SharedLiquidityCap
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.ml import (
    FeatureMatrix,
    Model,
    RidgeRegression,
    TrainingSet,
    file_model,
    restore_model,
)
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, TimerEvent
from alphalab.strategy.protocol import StrategyProtocol
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    JPTO,
    TARGET,
    USNY,
    Book,
    D,
    Draw,
    ask,
    at,
    bar,
    cash,
    held,
    hours,
    instance,
    play,
    play_everywhere,
    points,
    quote,
    recorded_rates,
    share,
    spot,
    to_grid,
)

E = Experiment(
    33,
    "What one market's day says of the next one to open",
    hypothesis="A market that was shut while others traded takes in what they did in two steps: "
    "most of it as it opens, and the rest by its close. Of a great move it has more to take in, "
    "and of a small one it has taken too much. So what the others have just done says which way "
    "its day will go.",
    rationale="Whoever holds a country's shares mostly lives in it, and is asleep while they are "
    "news.",
    markets=("Japan", "Germany", "United States"),
    instruments="A fund on each market's shares, dealt in yen, euros and dollars.",
    data="Simulated: a year of prices of three markets, each moved by the same news, which "
    "comes at every hour. The days each is shut are those its banks are.",
    conventions=(),
    construction="A network that reads the last three markets' days in the order they came, and "
    "says how the next one's will go.",
    execution="At the opening auction, and out at the closing one.",
    risk_and_accounting="What is made in yen and euros is in yen and euros until it is changed.",
    limitations="The news is one thing, and every market is as quick as the next.",
)


@dataclass(frozen=True, slots=True)
class Place:
    """A market: where it is, its money, when it opens and shuts, and the days it does not."""

    name: str
    zone: str
    currency: str
    opens: str
    closes: str
    shut: MarketCalendar


PLACES: Final = (
    Place("TOKYO", "Asia/Tokyo", "JPY", "09:00", "15:30", JPTO),
    Place("FRANKFURT", "Europe/Berlin", "EUR", "09:00", "17:30", TARGET),
    Place("NEWYORK", "America/New_York", "USD", "09:30", "16:00", USNY),
)


@dataclass(frozen=True, slots=True)
class Session:
    """One market's day: its moves, and what its price had done by any instant of it."""

    place: int
    day: date
    opens: float
    closes: float
    #: The price at the last close, at the open, and at each instant asked about, in order.
    before: float
    marks: tuple[tuple[float, float], ...]

    def price(self, by: float) -> float:
        """The last price by ``by``, which is no sooner than the open."""

        return [price for when, price in self.marks if when <= by][-1]

    @property
    def gap(self) -> float:
        return self.marks[0][1] / self.before - 1

    def moved(self, by: float) -> float:
        """What it had done since its open by ``by``."""

        return self.price(by) / self.marks[0][1] - 1


#: How long before a market opens its orders are in.
BEFORE: Final = 300.0
#: What an hour of news is worth, and the move a market has more to take in beyond.
HOUR, GREAT = 0.0024, 0.008


def _to_come(news: float) -> float:
    """What of ``news`` a market has still to do once it has opened."""

    return 0.45 * news if abs(news) > GREAT else -0.45 * news


@functools.cache
def world(seed: int = 33) -> tuple[Session, ...]:
    """Every market's every day of 2025, in the order they open."""

    draw = Draw(seed)
    days: list[tuple[float, float, int, date]] = []
    first, last = date(2025, 1, 6), date(2025, 12, 30)
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        for which, place in enumerate(PLACES):
            if place.shut.is_trading_day(day):
                days.append((at(place.zone, day, place.opens), at(place.zone, day, place.closes),
                             which, day))  # fmt: skip
    days.sort()
    looks = [each[0] - BEFORE for each in days]
    # The news, at every instant a price is wanted: each open, each close, and each look.
    news, known, when = {}, 0.0, looks[0]
    for instant in sorted({*looks, *(edge for each in days for edge in each[:2])}):
        known += draw.normal(HOUR * math.sqrt((instant - when) / 3600))
        news[instant], when = known, instant
    price = [30_000.0, 150.0, 500.0]
    left = [news[looks[0]]] * 3
    made = []
    for opened, closed, which, day in days:
        fresh = news[opened] - left[which]
        gap = 0.8 * fresh + draw.normal(0.001)
        start = price[which] * (1 + gap)
        drift, wander, marks = _to_come(fresh), draw.normal(0.0025), []
        # What another market's traders last see of it, before their own opens.
        inside = sorted({opened, closed, *(each for each in looks if opened < each < closed)})
        for instant in inside:
            part = (instant - opened) / (closed - opened)
            moved = part * (drift + wander) + news[instant] - news[opened]
            marks.append((instant, start * (1 + moved)))
        made.append(Session(which, day, opened, closed, price[which], tuple(marks)))
        price[which], left[which] = marks[-1][1], news[closed]
    return tuple(made)


STEPS = 3
MEASURES = ("gap", "moved", "tokyo", "frankfurt")
NAMES = tuple(f"{measure}-{back}" for back in range(STEPS - 1, -1, -1) for measure in MEASURES)


def _step(place: int, gap: float, moved: float) -> tuple[float, ...]:
    return gap, moved, float(place == 0), float(place == 1)


def known_rows(seen: Sequence[Session]) -> dict[int, tuple[float, ...]]:
    """For each session by its place in ``seen``: what the last three had done as its orders
    went in. One still open had done what it had by then."""

    return {
        n: tuple(
            value for each in seen[n - STEPS : n]
            for value in _step(each.place, each.gap, each.moved(seen[n].opens - BEFORE))
        )
        for n in range(STEPS, len(seen))
    }  # fmt: skip


def dated_rows(seen: Sequence[Session]) -> dict[int, tuple[float, ...]]:
    """The same as a table by date would have it: its own day before, and the others' same day."""

    by = {(each.place, each.day): each for each in seen}
    last: dict[int, Session] = {}
    made = {}
    for n, now in enumerate(seen):
        others = [by.get((other, now.day)) for other in range(3) if other != now.place]
        steps = [last.get(now.place), *others]
        if None not in steps:
            made[n] = tuple(
                value for each in steps if each is not None
                for value in _step(each.place, each.gap, each.moved(each.closes))
            )  # fmt: skip
        last[now.place] = now
    return made


#: The day the strategy begins to trade: what came before is what it learned from.
BEGINS: Final = date(2025, 7, 1)


def learned(
    rows: Mapping[int, tuple[float, ...]], seen: Sequence[Session], until: date, *,
    network: bool = True, seed: int = 3,
) -> Model:  # fmt: skip
    """A model of how a session goes, from those of ``rows`` over before ``until``."""

    held = [n for n in rows if seen[n].day < until]
    training = TrainingSet.of(
        NAMES, [rows[n] for n in held], [seen[n].moved(seen[n].closes) for n in held]
    )
    if not network:
        line = RidgeRegression(penalty=1.0, intercept=True, maximum_condition=1e8)
        return line.fit(training, seed=seed)
    return RecurrentNetwork(
        steps=STEPS, hidden=4, task=NetworkTask.REGRESSION, learning_rate=0.03, epochs=8,
        penalty=0.0, shuffled=True,
    ).fit(training, seed=seed)  # fmt: skip


@functools.cache
def model_of(seed: int, until: date = BEGINS, *, network: bool = True) -> Model:
    """What is learned of a world's sessions before ``until``, as they could be known."""

    seen = world(seed)
    return learned(known_rows(seen), seen, until, network=network)


# -- trading it ------------------------------------------------------------------

CALENDARS = {
    place.name: hours(place.name, place.zone, (place.opens, place.closes),
                      holidays=place.shut.holidays) for place in PLACES
}  # fmt: skip
LENT = MarginTerms(MarginBasis.VALUE_RATE, D("0.3"), D("0.2"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip
FUNDS = tuple(
    share(place.name, venue=place.name, currency=place.currency, margin=LENT) for place in PLACES
)
WHICH = {fund.asset_id: n for n, fund in enumerate(FUNDS)}
YEN, EURO = spot("USD", "JPY"), spot("EUR", "USD")
MONEYS = {
    "XFXV": FX_VENUE,
    **{place.currency: hours(place.currency, "UTC", ("00:00", "23:59"),
                             holidays=place.shut.holidays) for place in PLACES},
}  # fmt: skip
#: What is dealt in each: about a million dollars, at the first day's rates.
STAKES = (D(157_000_000), D(970_000), D(1_000_000))
MONEY = D(3_000_000)


class _Trades(KeepsState):
    """In at the opening auction by what it is told of a session, and out at the closing one."""

    def size(self, which: int, now: float) -> float:
        """How much of its stake to hold of a market over the session it is about to open."""

        raise NotImplementedError

    def most(self, which: int) -> Decimal:
        """The most of a market's fund it asks for at one auction."""

        return D("Infinity")

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        which = int(event.timer_id.split(":")[0])
        fund, now = FUNDS[which].asset_id, event.timestamp
        price = context.market.price(fund)
        size = self.size(which, now)
        if price is None:
            return ()
        held = context.holdings.quantity(fund)
        units = (STAKES[which] * D(repr(round(size, 4))) / price).quantize(D(1))
        most = self.most(which)
        units = max(-most, min(most, units))
        orders = ((units - held, OrderTerms.at_open()), (-units, OrderTerms.at_close()))
        return [
            Intent(IDEA, fund, quantity, terms=terms, timestamp=now)
            for quantity, terms in orders if quantity
        ]  # fmt: skip


class Plays(_Trades):
    """Trades what was worked out beforehand of every session, by its market and its date."""

    KEEPS = ()

    def __init__(self, sizes: Mapping[tuple[int, date], float]) -> None:
        self.sizes = sizes

    def size(self, which: int, now: float) -> float:
        day = CALENDARS[PLACES[which].name].local_datetime(now).date()
        return self.sizes.get((which, day), 0.0)


class Reads(_Trades):
    """Sees each market's day as it happens, and asks a model of the last three before an open.

    Args:
        models: The model to ask from each date on, by the name it is filed under.
        store: Where they are filed.
        size_of: How much of a stake to hold for a move the model expects.
        sweeps: Whether yen and euros are changed into dollars once there are fifty thousand
            dollars' worth, when every market is shut.
        takes: The part of the shares a fund traded the day before that it asks for at one
            auction, at most.
    """

    KEEPS = ("days", "last", "now", "rows", "said", "volumes")

    def __init__(
        self, models: Mapping[date, str], store: MemoryArtifactStore,
        size_of: Callable[[float], float], *, network: bool = True, sweeps: bool = False,
        takes: Decimal | None = None,
    ) -> None:  # fmt: skip
        kind = RecurrentNetwork if network else RidgeRegression
        self.models = {day: restore_model(kind, store, name) for day, name in models.items()}
        self.size_of, self.sweeps, self.takes = size_of, sweeps, takes
        self.volumes: dict[int, Decimal] = {}
        #: Each of the last days that opened: its market, its gap, and what it did or has done.
        self.days: list[tuple[int, float, float]] = []
        self.last: dict[int, float] = {}
        #: The opening price of each market that is open.
        self.now: dict[int, float] = {}
        self.rows: list[tuple[float, ...]] = []
        self.said: list[float] = []

    def _done(self, which: int, price: float) -> None:
        """The day ``which`` is having, as it stands at ``price``."""

        at_ = max(n for n, each in enumerate(self.days) if each[0] == which)
        self.days[at_] = (which, self.days[at_][1], price / self.now[which] - 1)

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        changed = []
        if self.sweeps and event.timer_id.startswith("0:"):
            for pair, currency in ((YEN, "JPY"), (EURO, "EUR")):
                there, price = context.portfolio.cash(currency), context.market.price(pair.asset_id)
                base = there / price if pair is YEN else -there
                if abs(base) > 50_000:
                    changed.append(ask(pair, base.quantize(D(1000)), event.timestamp))
        return [*changed, *super().on_timer(context, event)]

    def most(self, which: int) -> Decimal:
        if self.takes is None:
            return super().most(which)
        return (self.takes * self.volumes.get(which, D(0))).quantize(D(1))

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id not in WHICH:
            return ()
        which, price = WHICH[event.quote.asset_id], float(event.quote.bid)
        if which in self.now:
            self._done(which, price)
            return ()
        gap = price / self.last.get(which, price) - 1
        self.now[which] = price
        self.days = [*self.days[-STEPS:], (which, gap, 0.0)]
        return ()

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        which, price = WHICH[event.bar.asset_id], float(event.bar.close)
        self._done(which, price)
        del self.now[which]
        self.volumes[which] = event.bar.volume
        self.last[which] = price
        return ()

    def size(self, which: int, now: float) -> float:
        if len(self.days) < STEPS:
            return 0.0
        row = tuple(value for day in self.days[-STEPS:] for value in _step(*day))
        today = CALENDARS[PLACES[which].name].local_datetime(now).date()
        model = [held for since, held in sorted(self.models.items()) if since <= today][-1]
        said = model.predict(FeatureMatrix.of(NAMES, [row]))[0]
        self.rows.append(row)
        self.said.append(said)
        return self.size_of(said)


def _side(said: float) -> float:
    """All of the stake, whichever way."""

    return math.copysign(1.0, said)


def data(seen: Sequence[Session], volume: int) -> list[Any]:
    """Each session's opening print, what it showed before another's open, and its bar."""

    made: list[Any] = []
    for each in seen:
        fund, place = FUNDS[each.place], PLACES[each.place]
        grid = "1" if place.currency == "JPY" else "0.01"
        prices = [(when, to_grid(price, grid)) for when, price in each.marks]
        made += [quote(fund, when, price, price, 10**7) for when, price in prices[:-1]]
        made.append(bar(fund, each.closes, prices[-1][1], opens=prices[0][1], volume=volume))
    return made


def dealt(seen: Sequence[Session]) -> list[Any]:
    """Yen and euros, quoted as Tokyo's orders go in, at the last rate recorded."""

    made = []
    for each in seen:
        if each.place == 0:
            when = each.opens - BEFORE
            yen = [rate for day, rate in recorded_rates("JPY") if at("UTC", day, "22:00") < when]
            euro = [rate for day, rate in recorded_rates("EUR") if at("UTC", day, "22:00") < when]
            made += [quote(YEN, when, yen[-1], yen[-1], 10**9),
                     quote(EURO, when, euro[-1], euro[-1], 10**9)]  # fmt: skip
    return made


@functools.cache
def rates() -> tuple[FxRate, ...]:
    """Yen and euros in dollars, by the last recorded rate of each week."""

    made = []
    for day, yen in recorded_rates("JPY"):
        made.append(FxRate("JPY", "USD", (1 / yen).quantize(D("1E-10")), at("UTC", day, "22:00"),
                           "H.10"))  # fmt: skip
    for day, euro in recorded_rates("EUR"):
        made.append(FxRate("EUR", "USD", euro, at("UTC", day, "22:00"), "H.10"))
    return tuple(each for each in made if each.as_of > at("UTC", "2024-12-20", "00:00"))


def book_of(seen: Sequence[Session], *, volume: int = 10**7, **more: Any) -> Book:
    timers = [
        TimerEvent(f"OPEN-{n}", each.opens - BEFORE, f"{each.place}:{each.day}", "before the open")
        for n, each in enumerate(seen) if each.day >= BEGINS
    ]  # fmt: skip
    return Book(
        [*FUNDS, YEN, EURO], [*dealt(seen), *data(seen, volume)], cash=MONEY,
        settles=frozenset({"JPY", "EUR"}),
        schedule=RunSchedule.of(timers=timers, rates=rates()), timing=FillTiming.NEXT_OPEN,
        calendars=VenueCalendars({**CALENDARS, **MONEYS}), margin=PerPositionMargin(),
        pipeline={"keep_results": True, **more.pop("pipeline", {})}, whole=True, **more,
    )  # fmt: skip


TOPICS = ("bars", "quotes", "timers")


def traded(
    seen: Sequence[Session], make: Callable[[], StrategyProtocol], *,
    go: Callable[..., RunState] = play, **more: Any,
) -> RunState:  # fmt: skip
    return go(book_of(seen, **more), make, *TOPICS)


def made(run: RunState) -> dict[str, int]:
    """What each market made, in its own money."""

    results = RunEngine.strategy_results(run)
    assert results is not None
    (result,) = results
    return {
        place.currency: round(result.by_instrument[fund.asset_id].get(place.currency, D(0)))
        for place, fund in zip(PLACES, FUNDS, strict=True)
    }


def _by_hand(seen: Sequence[Session], sizes: Mapping[int, float]) -> dict[str, int]:
    """The same from the prices: in at each day's first and out at its last."""

    totals = dict.fromkeys((place.currency for place in PLACES), D(0))
    for n, size in sizes.items():
        each, grid = seen[n], "1" if seen[n].place == 0 else "0.01"
        before, first, last = (
            to_grid(price, grid) for price in (each.before, each.marks[0][1], each.marks[-1][1])
        )
        units = (STAKES[each.place] * D(repr(round(size, 4))) / before).quantize(D(1))
        totals[PLACES[each.place].currency] += units * (last - first)
    return {currency: round(total) for currency, total in totals.items()}


def _agreed(said: Sequence[float], seen: Sequence[Session], at_: Sequence[int]) -> float:
    """How what was said goes with what the sessions then did."""

    did = [seen[n].moved(seen[n].closes) for n in at_]
    a, b = sum(said) / len(said), sum(did) / len(did)
    both = sum((x - a) * (y - b) for x, y in zip(said, did, strict=True))
    spread = sum((x - a) ** 2 for x in said) * sum((y - b) ** 2 for y in did)
    return round(both / math.sqrt(spread), 3)


def later(rows: Mapping[int, tuple[float, ...]], seen: Sequence[Session]) -> list[int]:
    return [n for n in rows if seen[n].day >= BEGINS]


@E.iteration(
    why="Three markets are three columns of a table, and a date is a row of it.",
    changed="Each market's day foretold from its own day before and the others' of the same date; "
    "in at the open and out at the close, a million dollars' worth of each.",
    remains="When it is the third of March in Tokyo, New York's third of March is still to come.",
    found=("V45-F85",),
)
def test_1_a_table_by_date() -> Results:
    seen = world()
    rows = dated_rows(seen)
    model, trades = learned(rows, seen, BEGINS), later(rows, seen)
    said = model.predict(FeatureMatrix.of(NAMES, [rows[n] for n in trades]))
    sizes = {n: _side(each) for n, each in zip(trades, said, strict=True)}
    run = traded(seen, lambda: Plays({(seen[n].place, seen[n].day): sizes[n] for n in trades}))
    assert made(run) == _by_hand(seen, sizes)
    return {
        "said and done go together by": _agreed(said, seen, trades),
        "made in half a year, in each money": made(run),
    }


def _filed(*models: tuple[date, Model]) -> tuple[dict[date, str], MemoryArtifactStore]:
    store = MemoryArtifactStore()
    return {since: file_model(model, store) for since, model in models}, store


@E.iteration(
    why="An order for New York's opening is in before Frankfurt has closed, and one for Tokyo's "
    "before either has begun the day.",
    changed="The last three days to have opened, in the order they did, each as far as it had gone "
    "five minutes before the next; seen by the strategy as they happen. And the same read by a "
    "straight line.",
    remains="Every forecast is given the same million, however little is expected.",
)
def test_2_in_the_order_it_happened() -> Results:
    seen = world()
    table: dict[str, object] = {}
    rows = known_rows(seen)
    trades = later(rows, seen)
    for what, network in (("the network", True), ("a straight line", False)):
        names, store = _filed((BEGINS, model_of(33, network=network)))
        run = traded(seen, functools.partial(Reads, names, store, _side, network=network))
        saw = instance(run, IDEA)
        # What it saw is what the prices say could be seen.
        for n, row in zip(trades, saw.rows, strict=True):
            assert row == pytest.approx(rows[n], abs=1e-4)
        assert made(run) == _by_hand(seen, dict(zip(trades, map(_side, saw.said), strict=True)))
        table[what] = {"go together by": _agreed(saw.said, seen, trades), "made": made(run)}
    # And had New York's traders known how Frankfurt would close.
    late = {
        n: tuple(
            value for each in seen[n - STEPS : n]
            for value in _step(each.place, each.gap, each.moved(each.closes))
        ) for n in rows
    }  # fmt: skip
    york = [n for n in trades if seen[n].place == 2]
    for what, known, model in (
        ("as it was", rows, model_of(33)),
        ("with Frankfurt's close", late, learned(late, seen, BEGINS)),
    ):
        said = model.predict(FeatureMatrix.of(NAMES, [known[n] for n in york]))
        table[f"New York alone, {what}"] = _agreed(said, seen, york)
    return table


def _as_expected(said: float) -> float:
    """A stake for two thousandths expected, as much of one as that for less, and two at most."""

    return max(-2.0, min(2.0, said / 0.002))


def _a_day(run: RunState) -> tuple[float, float]:
    """What the account made a day, on average, and its deviation, in dollars."""

    worth = {}
    for point in points(run):
        worth[int(point.timestamp // 86_400)] = float(point.total_equity)
    values = [worth[day] for day in sorted(worth) if day * 86_400 >= at("UTC", BEGINS, "00:00")]
    moves = [b - a for a, b in pairwise(values)]
    mean = sum(moves) / len(moves)
    return mean, math.sqrt(sum((move - mean) ** 2 for move in moves) / len(moves))


@E.iteration(
    why="A forecast of a hundredth and one of a ten-thousandth are not worth the same money. And "
    "what is made in yen is yen: it goes on changing in dollars when the trade is over.",
    changed="Held in proportion to what is expected, twice the stake at most; and yen and euros "
    "changed for dollars once there are fifty thousand dollars' worth of either.",
    remains="Any number of shares trades at the auction, for nothing.",
)
def test_3_what_is_made_in_yen() -> Results:
    seen = world()
    rows = known_rows(seen)
    names, store = _filed((BEGINS, model_of(33)))
    trades, table = later(rows, seen), {}
    for what, size_of, sweeps in (
        ("a million each time", _side, False), ("as much as is expected", _as_expected, False),
        ("and the money changed", _as_expected, True),
    ):  # fmt: skip
        run = traded(seen, functools.partial(Reads, names, store, size_of, sweeps=sweeps))
        saw = instance(run, IDEA)
        sizes = dict(zip(trades, map(size_of, saw.said), strict=True))
        assert made(run) == _by_hand(seen, sizes)
        mean, wide = _a_day(run)
        table[what] = {
            "made a day, dollars": round(mean), "for each dollar of deviation": mean / wide,
            "made": made(run),
            "yen and euros left": [round(cash(run, each)) for each in ("JPY", "EUR")],
        }  # fmt: skip
    return table


@E.iteration(
    why="A fund trades so many shares a day and no more. An order for more is filled in part at "
    "the open, and what was not sold again at the close is still there next day.",
    changed="A basis point and a half a side, and nothing traded for less than it costs; fifty "
    "thousand shares a day, of which a tenth may be had; and asking for no more than a twentieth "
    "at either auction.",
    remains="The model is the one learned in the first half of the year, whatever has changed.",
)
def test_4_what_the_auction_takes() -> Results:
    seen = world()
    names, store = _filed((BEGINS, model_of(33)))
    fee = ExecutionCostModel(NoSpread(), NoSlippage(), NoImpact(),
                             PercentageCommission(D("0.00015")), NoFee(), NoTax())  # fmt: skip
    table = {}
    for what, volume, takes in (
        ("every share there is", 10**7, None),
        ("a tenth of fifty thousand, asking for all", 50_000, None),
        ("asking for a twentieth", 50_000, D("0.05")),
    ):
        make = functools.partial(Reads, names, store, _worth_it, sweeps=True, takes=takes)
        run = traded(seen, make, volume=volume, costs=fee,
                     policy=SharedLiquidityCap(D("0.1"), sizes_required=False))  # fmt: skip
        orders = [each for each in run.pipeline.oms.orders.orders() if each.asset_id in WHICH]
        asked = sum((each.quantity for each in orders), D(0))
        filled = sum((each.filled_quantity for each in orders), D(0))
        mean, wide = _a_day(run)
        table[what] = {
            "orders": len(orders), "of what was asked, filled": float(filled / asked),
            "charged, dollars": round(_charged(run)), "made a day, dollars": round(mean),
            "for each dollar of deviation": mean / wide,
            "still held at the end": {
                fund.symbol: round(held(run, fund)) for fund in FUNDS if held(run, fund)
            },
        }  # fmt: skip
    return table


def _worth_it(said: float) -> float:
    """What is expected, and nothing of what would not pay for itself."""

    return _as_expected(said) if abs(said) > 0.0006 else 0.0


def _charged(run: RunState) -> float:
    """Every commission, in dollars at the last rates."""

    worth = {"USD": 1.0, **{rate.base: float(rate.rate) for rate in rates()}}
    paid_in = {YEN.asset_id: "JPY", EURO.asset_id: "USD"}
    paid_in |= {fund.asset_id: fund.currency for fund in FUNDS}
    return sum(
        float(fill.commission) * worth[paid_in[fill.asset_id]] for fill in run.pipeline.fills
    )


AGAIN: Final = date(2025, 10, 1)


@E.iteration(
    why="A year is one history, what is learned in June may not be so in December, and New York's "
    "clocks and Frankfurt's are not changed on the same day.",
    changed="Two more histories; a network learned again in October, from all that was known by "
    "then, and filed beside the first; and the weeks before and after it through every driver, "
    "stopped where one model gives way to the other.",
    remains="News that is not one thing, and markets that learn what the network has learned.",
)
def test_5_learned_again() -> Results:
    table: dict[str, dict[str, float]] = {}
    for seed in (33, 34, 35):
        seen = world(seed)
        rows = known_rows(seen)
        trades = [n for n in rows if seen[n].day >= AGAIN]
        asked = FeatureMatrix.of(NAMES, [rows[n] for n in trades])
        table[f"history {seed}, from October"] = {
            "learned in June": _agreed(model_of(seed).predict(asked), seen, trades),
            "learned again": _agreed(model_of(seed, AGAIN).predict(asked), seen, trades),
            "a straight line": _agreed(
                model_of(seed, network=False).predict(asked), seen, trades
            ),
        }  # fmt: skip
    names, store = _filed((BEGINS, model_of(33)), (AGAIN, model_of(33, AGAIN)))
    make = functools.partial(Reads, names, store, _worth_it, sweeps=True, takes=D("0.05"))
    near = [each for each in world() if date(2025, 9, 10) <= each.day <= date(2025, 10, 22)]
    run = traded(near, make, go=play_everywhere, volume=50_000,
                 policy=SharedLiquidityCap(D("0.1"), sizes_required=False))  # fmt: skip
    clocks = [
        CALENDARS["FRANKFURT"].local_datetime(each.opens).strftime("%H:%M")
        for each in world() if each.place == 2
    ]  # fmt: skip
    return {
        **table,
        "days New York opened, by Frankfurt's clock": {
            each: clocks.count(each) for each in sorted(set(clocks))
        },
        "six weeks through every driver, in each money": made(run),
    }
