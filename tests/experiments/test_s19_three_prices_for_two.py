"""S45-19: three currencies, three dealers, and one of them is slow when the payrolls come out."""

from __future__ import annotations

import functools
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.conventions import ValueDateRule, spot_value_date
from alphalab.core.enums import AssetType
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
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxLine, FxTerms, FxValueDateRule
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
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
    cash,
    instance,
    play,
    play_everywhere,
    quote,
    recorded_rates,
    to_grid,
)

E = Experiment(
    19,
    "Three currencies, three dealers, and one of them is slow when the payrolls come out",
    hypothesis="A euro is worth so many dollars and a dollar so many yen, which says what a euro "
    "is in yen. In the second after American payrolls the one who quotes euros in yen has not yet "
    "heard.",
    rationale="He makes his price of the other two, and takes as long as his machine takes. "
    "Whoever is quicker than he is buys from him what the other two already sell dearer.",
    markets=("United States", "Euro area", "Japan"),
    instruments="The euro in dollars, the dollar in yen, and the euro in yen, each for two "
    "business days on.",
    data="Recorded: the Federal Reserve's noon rates of the weeks of 2025, for the level each "
    "month begins at. Simulated: a release at half past eight in New York on the first Friday of "
    "each month, and four quotes a second of each pair for the ten seconds on either side of it.",
    conventions=(),
    construction="A million euros bought in one currency and sold in the other, and the two "
    "currencies exchanged for each other: three deals that leave nothing but yen.",
    execution="At what is quoted in the same instant; then three orders that reach the dealers a "
    "third of a second later, each at the price it saw or not at all.",
    risk_and_accounting="A deal that fails leaves the other two. Money changes hands two business "
    "days on, by three places' holidays, and they do not always agree on the day.",
    limitations="A dealer who is picked off in this way stops dealing, or asks for a moment to "
    "think before each deal. Neither is modelled.",
)

NEW_YORK = partial(at, "America/New_York")
MONEY, MILLION = D(5_000_000), D(1_000_000)
BANKS = {"USNY": USNY, "TARGET": TARGET, "JPTO": JPTO}


#: What each dealer lets be owed of a currency until it is paid, every deal counted: some hundred
#: million dollars.
CREDIT = {"EUR": D(100_000_000), "USD": D(100_000_000), "JPY": D(15_000_000_000)}


def pair(base: str, in_: str, *counted: str) -> InstrumentRecord:
    """A pair for two business days on, whose dealer gives credit in both currencies.

    The days are counted where money in the currencies but the dollar is, and money moves on one
    when those places and New York are open.
    """

    dates = FxValueDateRule(2, counted, (*counted, "USNY"))
    lines = [FxLine(currency, CREDIT[currency]) for currency in (base, in_)]
    return InstrumentRecord(
        base + in_, AssetType.FOREX, "XFXV", in_, terms=FxTerms(base, in_, FxKind.SPOT, dates, None,
                                                                 *lines),
    )  # fmt: skip


EURUSD = pair("EUR", "USD", "TARGET")
USDJPY = pair("USD", "JPY", "JPTO")
EURJPY = pair("EUR", "JPY", "JPTO", "TARGET")
PAIRS = (EURUSD, USDJPY, EURJPY)
STEP = {EURUSD.symbol: "0.00001", USDJPY.symbol: "0.001", EURJPY.symbol: "0.001"}
#: Half of each dealer's spread, in his own price: a tenth, a fifth and two fifths of a pip.
HALF = {EURUSD.symbol: 0.00001, USDJPY.symbol: 0.002, EURJPY.symbol: 0.004}

#: The first Friday of each month of 2025 that New York is open, or the day before it.
RELEASES = tuple(date(2025, month, day) for month, day in enumerate(
    (10, 7, 7, 4, 2, 6, 3, 1, 5, 3, 7, 5), 1
))  # fmt: skip
#: Quotes a second, and seconds either side of a release.
RATE, AROUND = 4, 10


@dataclass(frozen=True)
class Moment:
    """One instant: when, and the middle of each dealer's price in the order of ``PAIRS``."""

    at: float
    middles: tuple[float, float, float]


@functools.cache
def moments(seed: int = 1919, slow: int = 4) -> tuple[Moment, ...]:
    """Each release's quotes. The third dealer's are made of the others' ``slow`` quotes ago."""

    draw, made = Draw(seed), []
    euros, yen = (dict(recorded_rates(c)) for c in ("EUR", "JPY"))
    for day in RELEASES:
        begins = NEW_YORK(day, "08:30") - AROUND
        eur, usd = (float([v for on, v in sorted(r.items()) if on <= day][-1])
                    for r in (euros, yen))  # fmt: skip
        # Good news for America is a dearer dollar against both, by a few hundredths of a percent.
        news = draw.normal(0.0008)
        past: list[tuple[float, float]] = []
        for n in range(2 * AROUND * RATE + 1):
            eur *= 1 + draw.normal(0.000006)
            usd *= 1 + draw.normal(0.000006)
            if n == AROUND * RATE:
                eur, usd = eur * (1 - news), usd * (1 + 0.6 * news + draw.normal(0.0003))
            past.append((eur, usd))
            seen = past[max(0, n - slow)]
            made.append(Moment(begins + n / RATE, (eur, usd, seen[0] * seen[1])))
    return tuple(made)


def book_of(seen: Sequence[Moment], *, spread: bool = True, brokerage: str = "0",
            late: float = 0.0) -> Book:  # fmt: skip
    """``brokerage`` is a fraction of what each deal is worth, in the currency it is priced in."""

    data, rates, before = [], [], date.min
    for moment in seen:
        for record, middle in zip(PAIRS, moment.middles, strict=True):
            off = HALF[record.symbol] if spread else 0.0
            step = STEP[record.symbol]
            data.append(quote(record, moment.at, to_grid(middle - off, step),
                              to_grid(middle + off, step), 3_000_000))  # fmt: skip
        day = USNY.local_datetime(moment.at).date()
        if day != before:
            before, (eur, usd, _) = day, moment.middles
            for base, in_, rate in (
                ("EUR", "USD", eur),
                ("USD", "JPY", usd),
                ("EUR", "JPY", eur * usd),
            ):
                value = D(repr(round(rate, 6)))
                rates += [FxRate(base, in_, value, moment.at - 1, "the dealers"),
                          FxRate(in_, base, 1 / value, moment.at - 1, "the dealers")]  # fmt: skip
    costs = ExecutionCostModel(
        QuotedHalfSpread(), NoSlippage(), NoImpact(), PercentageCommission(D(brokerage)), NoFee(),
        NoTax(),
    )  # fmt: skip
    return Book(
        PAIRS, data, cash=MONEY, settles=frozenset({"EUR", "JPY"}), timing=FillTiming.SAME_EVENT,
        costs=costs if spread else FREE, latency=ConstantLatency(late) if late else None,
        schedule=RunSchedule.of(rates=rates),
        calendars=VenueCalendars({"XFXV": FX_VENUE, "USNY": USNY, "TARGET": TARGET, "JPTO": JPTO}),
    )  # fmt: skip


@functools.cache
def paid_on(day: date) -> tuple[date, ...]:
    """When each pair's money moves, of a deal made on a day."""

    found = []
    for record in PAIRS:
        terms = record.terms
        assert isinstance(terms, FxTerms)
        dates = terms.value_dates
        rule = ValueDateRule(dates.spot_lag, tuple(BANKS[n] for n in dates.counted),
                             tuple(BANKS[n] for n in dates.settles))  # fmt: skip
        found.append(spot_value_date(day, rule))
    return tuple(found)


class Triangle(KeepsState):
    """Deals round the three pairs when what comes out is more than what went in.

    ``together`` sends the three as one package, all or none. Without it each is an order of its
    own, good at once or not at all, at the price seen or ``give`` of it worse; what fails is made
    good at the market, and one that stands alone is undone. Nothing new is begun until all three
    are answered, each by the name of its round. ``one_day`` stands aside where the three do not
    pay on one day.
    """

    KEEPS = ("seen", "sent", "done", "rounds", "swept")

    def __init__(self, *, together: bool = True, least: float = 0.0, give: float = 0.0,
                 one_day: bool = False) -> None:  # fmt: skip
        self.together, self.least, self.give, self.one_day = together, least, give, one_day
        #: Each pair's last two sides, by its symbol.
        self.seen: dict[str, tuple[Decimal, Decimal]] = {}
        #: What was asked of each pair, signed, and what came of it.
        self.sent: dict[str, Decimal] = {}
        self.done: dict[str, Decimal] = {}
        #: Of each round: when, the yen a euro it looked to make, and how many of the three were.
        self.rounds: list[tuple[float, float, int]] = []
        self.swept = 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        quote_ = event.quote
        symbol = NAMES[quote_.asset_id]
        self.seen[symbol] = (quote_.bid, quote_.ask)
        if symbol != EURJPY.symbol:
            return ()
        now = quote_.timestamp
        day = USNY.local_datetime(now).date()
        since = now - NEW_YORK(day, "08:30")
        if since == AROUND - 1:
            return self._sweep(context, now)
        # Nothing is begun that could not be finished before the quotes end.
        if self.sent or since > AROUND - 3:
            return ()
        if self.one_day and len(set(paid_on(day))) > 1:
            return ()
        (eur_bid, eur_ask), (usd_bid, usd_ask), (jpy_bid, jpy_ask) = (
            self.seen[record.symbol] for record in PAIRS
        )
        sells, buys = eur_bid * usd_bid - jpy_ask, jpy_bid - eur_ask * usd_ask
        made = float(max(sells, buys))
        if made <= self.least:
            return ()
        way = -1 if sells > buys else 1
        dollars = to_grid(MILLION * (eur_bid if way < 0 else eur_ask), "1000")
        # Each leg pays with what the one before it brought.
        legs = {EURUSD.symbol: way * MILLION, USDJPY.symbol: way * dollars,
                EURJPY.symbol: -way * MILLION}  # fmt: skip
        first = [EURUSD, USDJPY, EURJPY] if way < 0 else [EURUSD, EURJPY, USDJPY]
        self.rounds.append((now, made, 3 if self.together else 0))
        if self.together:
            parts = tuple(Leg(record.asset_id, legs[record.symbol]) for record in first)
            return (
                Intent(IDEA, "ROUND", D(1), timestamp=now, kind=IntentKind.PACKAGE, legs=parts),
            )
        self.sent = {record.symbol: legs[record.symbol] for record in first}
        return tuple(self._at_once(record, now) for record in first)

    def _at_once(self, record: InstrumentRecord, now: float) -> Intent:
        """An order good at once or not at all, no worse than the price seen by ``give`` of it."""

        units = self.sent[record.symbol]
        bid, ask_ = self.seen[record.symbol]
        worst = float(ask_) * (1 + self.give) if units > 0 else float(bid) * (1 - self.give)
        terms = OrderTerms.limit(to_grid(worst, STEP[record.symbol]), TimeInForce.FOK)
        return Intent(IDEA, record.asset_id, units, terms=terms, timestamp=now, tag=self._round())

    def _round(self) -> str:
        return f"round {len(self.rounds)}"

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        # What made good or undid the round before is answered too, and answers nothing here.
        if event.status not in ENDED or event.tags != (self._round(),) or not self.sent:
            return ()
        self.done[NAMES[event.instrument]] = event.filled_quantity or D(0)
        if len(self.done) < len(self.sent):
            return ()
        sent, self.sent = self.sent, {}
        filled = {name for name, units in self.done.items() if units}
        self.done = {}
        when, looked, _ = self.rounds[-1]
        self.rounds[-1] = (when, looked, len(filled))
        now = event.timestamp
        if len(filled) == 2:  # what is missing, at the market
            return tuple(ask(BY_NAME[n], sent[n], now) for n in sent if n not in filled)
        if len(filled) == 1:  # undone
            return tuple(ask(BY_NAME[n], -sent[n], now) for n in filled)
        return ()

    def _sweep(self, context: Any, now: float) -> Iterable[Intent]:
        """Yen into dollars, or dollars into the yen that are owed, to the nearest thousand."""

        yen = context.portfolio.cash("JPY")
        bid, ask_ = self.seen[USDJPY.symbol]
        dollars = to_grid(yen / (ask_ if yen > 0 else bid), "1000")
        self.swept += 1
        return (ask(USDJPY, dollars, now),) if dollars else ()


ENDED = ("filled", "cancelled", "rejected", "expired")
NAMES = {record.asset_id: record.symbol for record in PAIRS}
BY_NAME = {record.symbol: record for record in PAIRS}


def made_of(run: RunState) -> dict[str, Any]:
    """What is left in each currency but what it began with, and in dollars at the last prices."""

    eur, usd, _ = moments()[-1].middles
    left = {c: cash(run, c) - (MONEY if c == "USD" else 0) for c in ("USD", "EUR", "JPY")}
    worth = float(left["USD"]) + float(left["EUR"]) * eur + float(left["JPY"]) / usd
    return {"rounds": len(instance(run, IDEA).rounds), "earned, dollars": worth, "left": left}


#: The three each an order of its own, on the days all three are paid.
APART = partial(Triangle, together=False, one_day=True)
#: Two dollars and a half a million, each way: what a venue asks of who takes its prices.
BROKERAGE = "0.0000025"


@E.iteration(
    why="A euro in dollars times a dollar in yen is a euro in yen. When the third price is not "
    "the product of the other two, somebody is wrong.",
    changed="Three prices at their middles four times a second around each month's payrolls, and "
    "a million euros sent round whenever they disagree.",
    remains="Nobody deals at a middle. Two dealers' spreads are wider than most of what it earned.",
    found=("V45-F66",),
)
def test_1_whenever_they_disagree() -> Results:
    run = play(book_of(moments(), spread=False), Triangle, "quotes")
    made = made_of(run)
    return {
        "instants": len(moments()),
        **made,
        "a round on average, dollars": made["earned, dollars"] / made["rounds"],
    }


@E.iteration(
    why="What is bought is bought at what is asked, and what is sold, sold at what is bid. Three "
    "times half a spread, and the third dealer's is the widest.",
    changed="Each dealer's bid and ask, and a round only when what is left after all three is "
    "more than nothing.",
    remains="Some of these rounds pay on one day and are paid on another.",
)
def test_2_what_is_left_after_three_spreads() -> Results:
    run = play(book_of(moments()), Triangle, "quotes")
    rounds = instance(run, IDEA).rounds
    after = [USNY.local_datetime(at_) for at_, _, _ in rounds]
    within = sum(1 for each in after if (each.minute, each.second) in ((30, 0), (30, 1)))
    days = {each.date() for each in after}
    return {
        **made_of(run),
        "rounds in the two seconds after the news": within,
        "months whose three deals are not paid on one day": {
            str(day): [str(each) for each in paid_on(day)]
            for day in sorted(days) if len(set(paid_on(day))) > 1
        },
    }  # fmt: skip


@E.iteration(
    why="Tokyo's banks were shut on two of the days after May's payrolls. Euros paid for on the "
    "sixth are sold for yen that come on the eighth, and the dollars between are borrowed.",
    changed="Nothing dealt in a month whose three deals are not paid on one day; brokerage on "
    "every deal; the yen that are left turned into dollars each time. Every balance worked out by "
    "hand.",
    remains="All three were dealt in the instant they were seen in.",
    found=("V45-F64",),
)
def test_3_all_three_on_one_day() -> Results:
    run = play(book_of(moments(), brokerage=BROKERAGE), partial(Triangle, one_day=True), "quotes")
    by_hand, paid_ = {"USD": D(0), "EUR": D(0), "JPY": D(0)}, {"USD": D(0), "JPY": D(0)}
    for fill in run.pipeline.fills:
        record = BY_NAME[NAMES[fill.asset_id]]
        units = fill.quantity if fill.side.name == "BUY" else -fill.quantity
        in_ = record.currency
        cent = D(1) if in_ == "JPY" else D("0.01")
        by_hand[record.symbol[:3]] += units
        by_hand[in_] -= (units * fill.price).quantize(cent)
        asked = (fill.quantity * fill.price * D(BROKERAGE)).quantize(cent)
        by_hand[in_] -= asked
        paid_[in_] += asked
    made = made_of(run)
    assert made["left"] == by_hand
    return {**made, "paid in brokerage": paid_}


@E.iteration(
    why="A third of a second is a short way for an order to go, and the slow dealer takes a whole "
    "one to hear. But he is not the only one who has moved.",
    changed="Each of the three an order of its own, a third of a second on its way, good at the "
    "price seen or not at all; then the same with three hundredths of a thousandth to spare. What "
    "is missing is dealt at the market, and what stands alone is undone.",
    remains="One guess at how slow he is, and one at how slow they are.",
    found=("V45-F65",),
)
def test_4_three_orders_a_third_of_a_second_late() -> Results:
    found = {}
    for name, give in (("at the price seen or not at all", 0.0), ("with a little to spare", 3e-5)):
        run = play(
            book_of(moments(), brokerage=BROKERAGE, late=0.3), partial(APART, give=give),
            "quotes", "orders",
        )  # fmt: skip
        answered = Counter(filled for _, _, filled in instance(run, IDEA).rounds)
        made = made_of(run)
        assert made["left"]["EUR"] == 0
        found[name] = {
            "rounds by how many of the three were dealt": {
                n: answered[n] for n in sorted(answered, reverse=True)
            },
            "earned, dollars": made["earned, dollars"],
        }
    return found


@E.iteration(
    why="It is a race. How much slower than we are must he be?",
    changed="He hears after a quarter of a second, a half and one; an order takes none, a tenth "
    "of a second, a half, and one. And every driver, stopped with a round half answered.",
    remains="He will not stay slow for long, and there are others as quick.",
)
def test_5_how_slow_he_must_be() -> Results:
    swept: dict[str, dict[str, float]] = {}
    for slow in (1, 2, 4):
        seen = moments(slow=slow)
        row = swept[f"he hears after {slow / RATE} s"] = {}
        for late in (0.0, 0.1, 0.5, 1.0):
            run = play(
                book_of(seen, brokerage=BROKERAGE, late=late), partial(APART, give=3e-5),
                "quotes", "orders",
            )  # fmt: skip
            row[f"orders take {late} s"] = made_of(run)["earned, dollars"]
    play_everywhere(
        book_of(moments(), brokerage=BROKERAGE, late=0.3), partial(APART, give=3e-5),
        "quotes", "orders",
    )  # fmt: skip
    return {"earned, dollars": swept}
