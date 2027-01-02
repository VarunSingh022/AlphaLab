"""S45-10: trade a fund in New York against its shares in Tokyo, which is shut."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import Funding
from alphalab.common.statistics import linear_regression
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.execution.commission import PercentageCommission
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoTax,
    QuotedHalfSpread,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    FX_VENUE,
    IDEA,
    Book,
    D,
    Draw,
    ask,
    at,
    bought,
    cash,
    held,
    hours,
    instance,
    money,
    play,
    play_everywhere,
    quote,
    share,
    spot,
    to_grid,
)

E = Experiment(
    10,
    "Trade a fund in New York against its shares in Tokyo, which is shut",
    hypothesis="A fund of Tokyo shares trades in New York at a discount to them or a premium. Most "
    "of it is neither: Tokyo's prices are from before New York's day. What is left can be had, by "
    "turning units into shares or shares into units.",
    rationale="Nobody can trade the shares while New York is open, so the fund is the only price "
    "of them there is. Whoever buys it in a hurry pays for that, and an authorized participant can "
    "wait for Tokyo.",
    markets=("Japan", "United States"),
    instruments="A fund's units in dollars, its three shares in yen, a New York index fund, and "
    "the dollar in yen.",
    data="Simulated: 130 days. Tokyo opens by six tenths of what New York did after it closed. The "
    "fund's premium over that is halved from one day to the next. Tokyo is shut for a week that "
    "New York is not.",
    conventions=("M13", "M35"),
    construction="Fifty thousand units at a time, where they are far enough from what the basket "
    "will be worth.",
    execution="Units at New York's close, shares at Tokyo's open, and the yen at that instant. "
    "Units are redeemed and made ten thousand at a time.",
    risk_and_accounting="Two currencies. A unit's cost goes to the three shares and the cash it "
    "becomes; units made of shares are delivered against units sold short.",
    limitations="The premium and the speed it goes at are the simulation's. A participant's "
    "agreement with a fund, and the hour it takes orders until, were not read.",
)

TOKYO, NEW_YORK = partial(at, "Asia/Tokyo"), partial(at, "America/New_York")
FIRST, DAYS = date(2026, 1, 5), 130
#: A week of holidays in Tokyo.
AWAY = frozenset(date(2026, 4, 27) + timedelta(days=n) for n in range(5))
XTKS = hours("XTKS", "Asia/Tokyo", ("09:00", "11:30"), ("12:30", "15:30"), holidays=AWAY)
XNYS = hours("XNYS", "America/New_York", ("09:30", "16:00"))
#: The shares, and how much of each is in a unit beside ten cents.
SHARES = tuple(share(name, "XTKS", "JPY") for name in ("ONE", "TWO", "THREE"))
PER_UNIT, LOOSE = (D("0.6"), D("1.2"), D("0.24")), D("0.10")
MANY = D(50_000)
TERMS = ConversionTerms(
    tuple(ConversionComponent(r.asset_id, n) for r, n in zip(SHARES, PER_UNIT, strict=True)),
    cash_per_unit=LOOSE, multiple=D(10_000), both_ways=True,
)  # fmt: skip
FUND = share("FUND", conversion=TERMS)
INDEX, DOLLAR = share("INDEX"), spot("USD", "JPY")
#: What the account works with: dollars, and yen it puts back to the same each morning.
DOLLARS, YEN = D(5_000_000), D(700_000_000)


@dataclass(frozen=True)
class Day:
    """One day: Tokyo's opens and closes, none where it is shut, and then New York's close."""

    on: date
    opens: tuple[Decimal, ...] | None
    closes: tuple[Decimal, ...] | None
    index: Decimal
    fund: Decimal
    yen: Decimal


def tape(seed: int, days: int = DAYS) -> tuple[Day, ...]:
    draw, prices, index, yen = Draw(seed), [3000.0, 1500.0, 8000.0], 400.0, 150.0
    since, premium, made, on = 0.0, 0.0, list[Day](), FIRST
    while len(made) < days:
        opens = closes = None
        if XTKS.is_trading_day(on):
            moved = 0.6 * since + draw.normal(0.002)
            first = [p * (1 + moved + draw.normal(0.003)) for p in prices]
            prices = [p * (1 + draw.normal(0.008)) for p in first]
            opens, closes = (tuple(to_grid(p, "1") for p in each) for each in (first, prices))
            since = 0.0
        if XNYS.is_trading_day(on):
            move = draw.normal(0.009)
            index, since = index * (1 + move), (1 + since) * (1 + move) - 1
            yen *= 1 + draw.normal(0.003)
            premium = 0.5 * premium + draw.normal(0.0035)
            basket = math.fsum(float(n) * p for n, p in zip(PER_UNIT, prices, strict=True))
            worth = basket * (1 + 0.6 * since) / yen + float(LOOSE)
            made.append(Day(on, opens, closes, to_grid(index), to_grid(worth * (1 + premium)),
                            to_grid(yen)))  # fmt: skip
        on += timedelta(days=1)
    return tuple(made)


SEEN = tape(1010)


def quotes(seen: Sequence[Day]) -> list[Any]:
    """Every price there is, each with its spread: a yen, a cent and half a sen of a yen."""

    made, rate = [], seen[0].yen
    for day in seen:
        for clock, prices in (("09:00", day.opens), ("15:30", day.closes)):
            if prices is not None:
                stamp = TOKYO(day.on, clock)
                made += [quote(r, stamp, p - 1, p + 1, 10**6)
                         for r, p in zip(SHARES, prices, strict=True)]  # fmt: skip
                made.append(quote(DOLLAR, stamp, rate - D("0.005"), rate + D("0.005"), 10**8))
        rate, stamp = day.yen, NEW_YORK(day.on, "16:00")
        made.append(quote(DOLLAR, stamp, rate - D("0.005"), rate + D("0.005"), 10**8))
        for record, price in ((INDEX, day.index), (FUND, day.fund)):
            made.append(quote(record, stamp, price - D("0.01"), price + D("0.01"), 10**6))
    return made


class Participant(KeepsState):
    """Weighs the fund at New York's close against its basket, and trades what is left over.

    ``awake`` says it allows for what New York did since Tokyo closed, by how Tokyo opened after
    it before. ``turns`` says it redeems what it buys and makes what it sells, and leaves the
    position with Tokyo's open; without it waits for the gap to close. ``waits`` says shares
    redeemed arrive a day later, and ``hedged`` that New York's index stands in for them until.
    """

    KEEPS = ("closed", "index", "index_then", "since", "opened", "task", "began", "gaps", "tasks")

    def __init__(self, *, awake: bool = True, turns: bool = True, far: float = 0.004,
                 waits: bool = False, hedged: bool = False) -> None:  # fmt: skip
        self.awake, self.turns, self.far = awake, turns, far
        self.waits, self.hedged = waits, hedged
        self.closed: dict[str, float] = {}
        self.index, self.index_then = 0.0, 0.0
        self.since: list[float] = []
        self.opened: list[float] = []
        self.task, self.began, self.tasks = "", 0.0, 0
        self.gaps: list[list[float]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        quoted, now = event.quote, event.quote.timestamp
        middle = float(quoted.bid + quoted.ask) / 2
        if quoted.asset_id == INDEX.asset_id:
            self.index = middle
            return ()
        if quoted.asset_id == FUND.asset_id:
            return self._at_new_yorks_close(context, middle, now)
        morning = XTKS.local_datetime(now).hour == 9
        if quoted.asset_id == DOLLAR.asset_id:
            return self._yen_put_back(context, now) if morning else ()
        place = [r.asset_id for r in SHARES].index(quoted.asset_id)
        if morning:
            return self._at_tokyos_open(context, place, middle, now)
        self.closed[quoted.asset_id], self.index_then = middle, self.index
        return ()

    def _beta(self) -> float:
        """How much of New York's move Tokyo has opened by, from every morning before."""

        if not self.awake or len(self.since) < 20:
            return 0.0
        return linear_regression(self.opened, self.since).slope

    def _at_new_yorks_close(self, context: Any, price: float, now: float) -> Iterable[Intent]:
        if len(self.closed) < 3 or self.index_then == 0:
            return ()
        ahead = self._beta() * (self.index / self.index_then - 1)
        yen = float(context.market.price(DOLLAR.asset_id))
        basket = math.fsum(float(n) * self.closed[r.asset_id]
                           for n, r in zip(PER_UNIT, SHARES, strict=True))  # fmt: skip
        gap = price / (basket * (1 + ahead) / yen + float(LOOSE)) - 1
        self.gaps.append([price / (basket / yen + float(LOOSE)) - 1, gap])
        side = 0 if len(self.gaps) <= 25 or abs(gap) < self.far else 1 if gap < 0 else -1
        if not self.turns:
            units = side * MANY - context.holdings.quantity(FUND.asset_id)
            return (ask(FUND, units, now),) if units else ()
        if self.task:
            # The shares come tomorrow, after this close: New York has no more to do to them.
            stood_in = context.holdings.quantity(INDEX.asset_id)
            return (ask(INDEX, -stood_in, now),) if stood_in else ()
        # No order to redeem is taken on the eve of a day Tokyo is shut.
        if side == 0 or not XTKS.is_trading_day(XTKS.local_datetime(now).date()):
            return ()
        self.task, self.began = "sell the basket" if side > 0 else "buy the basket", now
        self.tasks += 1
        asked = [ask(FUND, side * MANY, now)]
        if self.hedged and side > 0:
            worth = self._beta() * basket * float(MANY) / yen
            asked.append(ask(INDEX, -round(worth / self.index), now))
        return asked

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        """Units bought are redeemed there and then; until the shares come the index stands in."""

        if event.instrument != FUND.asset_id or not self.turns or event.side != "buy":
            return ()
        return (ask(FUND, MANY, event.timestamp, kind=IntentKind.CONVERT),)

    def _at_tokyos_open(
        self, context: Any, place: int, price: float, now: float
    ) -> Iterable[Intent]:
        record = SHARES[place]
        before = self.closed.get(record.asset_id)
        if place == 0 and before is not None and self.index_then:
            self.opened.append(price / before - 1)
            self.since.append(self.index / self.index_then - 1)
        units = PER_UNIT[place] * MANY
        if self.waits and now - self.began < 86_400:
            return ()
        if self.task == "sell the basket" and context.holdings.quantity(record.asset_id) > 0:
            return (ask(record, -units, now),)
        return (ask(record, units, now),) if self.task == "buy the basket" else ()

    def _yen_put_back(self, context: Any, now: float) -> Iterable[Intent]:
        """The morning's last act: units made for what was sold, and the yen as they were."""

        units = []
        if self.waits and now - self.began < 86_400:
            return ()
        if self.task == "buy the basket":
            units.append(ask(FUND, -MANY, now, kind=IntentKind.CONVERT))
        self.task = ""
        over = context.portfolio.cash("JPY") - YEN
        bought_ = (over / context.market.price(DOLLAR.asset_id)).quantize(D(1))
        return [*units, *([ask(DOLLAR, bought_, now)] if bought_ else [])]


TOPICS = ("quotes", "fills")


def book_of(seen: Sequence[Day], costs: ExecutionCostModel = FREE,
            fund: Any = FUND) -> Book:  # fmt: skip
    rates, rate = [], seen[0].yen
    for day in seen:
        for stamp in (TOKYO(day.on, "08:00"), NEW_YORK(day.on, "15:00")):
            rates += [FxRate("USD", "JPY", rate, stamp, "simulated"),
                      FxRate("JPY", "USD", 1 / rate, stamp, "simulated")]  # fmt: skip
            rate = day.yen
    data = quotes(seen)
    return Book(
        (*SHARES, fund, INDEX, DOLLAR), data, cash=DOLLARS, settles=frozenset({"JPY"}),
        timing=FillTiming.SAME_EVENT, costs=costs,
        schedule=RunSchedule.of(
            rates=rates, fundings=[Funding(YEN, "JPY", data[0].timestamp - 0.5)]
        ),
        calendars=VenueCalendars({
            "XTKS": XTKS, "XNYS": XNYS, "XFXV": FX_VENUE, "USD": money("USD"),
            "JPY": money("JPY"),
        }),
    )  # fmt: skip


def earned(run: RunState, seen: Sequence[Day]) -> Decimal:
    """What the account has more of than it began with, in dollars at the last rate."""

    last = seen[-1]
    assert last.closes is not None
    yen = cash(run, "JPY") - YEN
    yen += sum((held(run, r) * p for r, p in zip(SHARES, last.closes, strict=True)), D(0))
    dollars = cash(run) - DOLLARS + held(run, FUND) * last.fund + held(run, INDEX) * last.index
    return dollars + yen / last.yen


def daily(run: RunState, seen: Sequence[Day]) -> list[float]:
    """What a position in the fund alone made from each close to the next, in dollars."""

    fills = {stamp: q for stamp, q, _, _ in bought(run, FUND)}
    made, units = [], D(0)
    for day, after in pairwise(seen):
        units += fills.get(NEW_YORK(day.on, "16:00"), D(0))
        if units:
            made.append(float(units * (after.fund - day.fund)))
    return made


def tasks(run: RunState, fee: int = 0) -> list[float]:
    """What each turn made, by hand: every dollar it paid and took, from the fund's fill on."""

    rows = sorted((stamp, record.symbol, q, p, cost) for record in (FUND, INDEX, DOLLAR)
                  for stamp, q, p, cost in bought(run, record))  # fmt: skip
    made: list[Decimal] = []
    for _, name, q, p, cost in sorted(rows, key=lambda r: (r[0], r[1] != FUND.symbol)):
        if name == FUND.symbol:
            made.append(-q * p - cost + q * LOOSE - fee)
        elif name == INDEX.symbol:
            made[-1] -= q * p + cost
        elif made:
            made[-1] += q
    return [float(each) for each in made]


def told(values: Sequence[float]) -> dict[str, float]:
    mean = math.fsum(values) / len(values)
    spread = math.sqrt(math.fsum((v - mean) ** 2 for v in values) / (len(values) - 1))
    return {"times": len(values), "earned each, dollars": mean, "give or take, dollars": spread}


@E.iteration(
    why="A fund two thirds of a percent from what it holds looks like money on the floor.",
    changed="Fifty thousand units bought or sold at New York's close where they are four tenths of "
    "a percent from the basket at Tokyo's last prices, and held until they are not.",
    remains="Tokyo closed ten hours before. Its last prices are not what its shares are worth.",
)
def test_1_a_discount_to_last_prices() -> Results:
    run = play(book_of(SEEN), partial(Participant, awake=False, turns=False), *TOPICS)
    made = daily(run, SEEN)
    assert abs(math.fsum(made) - float(earned(run, SEEN))) < 0.01
    gaps = [last for last, _ in instance(run, IDEA).gaps[25:]]
    return {
        "typical gap to last prices": math.sqrt(math.fsum(g * g for g in gaps) / len(gaps)),
        **told(made),
        "earned, dollars": earned(run, SEEN),
    }


@E.iteration(
    why="When New York falls after Tokyo has closed, the fund falls with it and its last prices do "
    "not. That is not a discount, and buying it is a bet that Tokyo will not notice.",
    changed="What Tokyo opened by on earlier mornings, against what New York had done, says how "
    "much of tonight's move is still to come. Only what is left over is traded.",
    remains="The position waits a day or more for the gap to close, in a market that moves.",
)
def test_2_what_new_york_did_since() -> Results:
    run = play(book_of(SEEN), partial(Participant, turns=False), *TOPICS)
    made, strategy = daily(run, SEEN), instance(run, IDEA)
    assert abs(math.fsum(made) - float(earned(run, SEEN))) < 0.01
    after = strategy.gaps[25:]
    last, left = (math.fsum(row[k] ** 2 for row in after) for k in (0, 1))
    assert 0.5 < strategy._beta() < 0.75
    return {
        "Tokyo opens by this much of New York's move": strategy._beta(),
        "of the gap to last prices, explained by New York": 1 - left / last,
        **told(made),
        "earned, dollars": earned(run, SEEN),
    }


@E.iteration(
    why="A holder of fifty thousand units need not wait for anyone to pay more for them: the fund "
    "gives the shares for them, and Tokyo opens in four hours.",
    changed="Units bought are redeemed the same evening and the shares sold at Tokyo's open, the "
    "yen turned into dollars there; for units sold short the shares are bought and made into "
    "units.",
    remains="No spread, no fee, and shares that arrive the moment they are asked for.",
)
def test_3_units_into_shares_and_shares_into_units() -> Results:
    run = play(book_of(SEEN), Participant, *TOPICS)
    made, strategy = tasks(run), instance(run, IDEA)
    assert len(made) == strategy.tasks and abs(math.fsum(made) - float(earned(run, SEEN))) < 5
    assert not any(held(run, r) for r in (*SHARES, FUND))
    # The first turn by the tape alone: units at the close, the basket at the next open.
    when, units, paid, _ = bought(run, FUND)[0]
    place = next(n for n, day in enumerate(SEEN) if NEW_YORK(day.on, "16:00") == when)
    opens = next(day.opens for day in SEEN[place + 1 :] if day.opens is not None)
    basket = sum((n * p for n, p in zip(PER_UNIT, opens, strict=True)), D(0)) / SEEN[place].yen
    assert abs(float(units * (basket + LOOSE - paid)) - made[0]) < 1
    waited = play(book_of(SEEN), partial(Participant, turns=False), *TOPICS)
    return {
        "redeemed": sum(q > 0 for _, q, _, _ in bought(run, FUND)),
        "made": sum(q < 0 for _, q, _, _ in bought(run, FUND)),
        **told(made),
        "earned, dollars": earned(run, SEEN),
        "give or take of a day waited, dollars": told(daily(waited, SEEN))["give or take, dollars"],
    }


#: Across every spread, a hundredth of a percent to the broker, and five hundred dollars to the
#: fund each time; what it gives arrives on New York's next day.
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PercentageCommission(D("0.0001")), NoFee(),
    NoTax(),
)  # fmt: skip
SLOW = replace(
    FUND,
    conversion=replace(TERMS, fee=D(500), settles=SettlementRule(SettlementBasis.TRADING_DAYS, 1)),
)


@E.iteration(
    why="Shares redeemed in the evening arrive the next day, when Tokyo has closed again. They are "
    "sold a day later than iteration 3 sold them, and two markets move on them until then.",
    changed="Spreads, a commission and the fund's fee; what is redeemed arrives on the next day "
    "and is sold on the morning after; and the same with New York's index sold against it until.",
    remains="Tokyo's own day, which New York's index knows nothing of.",
)
def test_4_shares_that_arrive_tomorrow() -> Results:
    found = {}
    for name, how in (("sold before they arrive", {}), ("sold when they arrive", {"waits": True}),
                      ("and hedged until", {"waits": True, "hedged": True})):  # fmt: skip
        fund = SLOW if how else replace(SLOW, conversion=replace(TERMS, fee=D(500)))
        run = play(book_of(SEEN, DEALT, fund), partial(Participant, **how), *TOPICS)
        made = tasks(run, 500)
        assert abs(math.fsum(made) - float(earned(run, SEEN))) < 5
        found[name] = told([m for m, (_, q, _, _) in
                            zip(made, bought(run, FUND), strict=True) if q > 0])  # fmt: skip
    wide = [each["give or take, dollars"] for each in found.values()]
    assert wide[0] < wide[2] < wide[1]
    return {f"redeemed, {name}": each for name, each in found.items()}


@E.iteration(
    why="How far is far enough, when each turn costs a fee and two spreads? And what does it do in "
    "a week when Tokyo is shut and the fund trades on?",
    changed="The distance is swept over three tapes not seen before; the week is looked at by "
    "itself; and the run, stopped between a redemption and the sale of what it gave, goes through "
    "every driver.",
    remains="The distance that pays depends on how wide the premium is, which is the tape's.",
    found=("V45-F58",),
)
def test_5_how_far_is_far_enough() -> Results:
    swept = {}
    for far in (0.001, 0.003, 0.006):
        made: list[float] = []
        for seed in (1021, 1022, 1023):
            run = play(book_of(tape(seed), DEALT, replace(SLOW, conversion=replace(
                TERMS, fee=D(500)))), partial(Participant, far=far), *TOPICS)  # fmt: skip
            made += tasks(run, 500)
        swept[str(far)] = {**told(made), "earned, dollars": math.fsum(made)}
    run = play_everywhere(book_of(SEEN, DEALT, SLOW), partial(Participant, waits=True), *TOPICS)
    shut = [stamp for stamp, *_ in bought(run, FUND)
            if XTKS.local_datetime(stamp).date() in AWAY]  # fmt: skip
    assert shut == []
    return {"by how far it has to be": swept, "turns begun while Tokyo was shut": len(shut)}
