"""S45-29: be paid for lending to a crowd, in a contract settled in the coin it prices."""

from __future__ import annotations

import functools
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import Funding, ScheduledFundingRate
from alphalab.common.currency_units import CurrencyUnits
from alphalab.conventions import InverseValue
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.execution.charges import BOTH_SIDES, Charge, ChargeBasis, ChargeRate, ChargeSchedule
from alphalab.execution.costs import FREE, NoImpact, NoSlippage, QuotedHalfSpread
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.fx import FxRate
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    bought,
    cash,
    held,
    instance,
    known,
    play,
    play_everywhere,
    quote,
    to_grid,
)

E = Experiment(
    29,
    "Be paid for lending to a crowd, in a contract settled in the coin it prices",
    hypothesis="On an exchange that never closes, whoever is long a perpetual contract pays "
    "whoever is short each eight hours when more want to be long. The crowd that is long the "
    "contract settled in the coin is not the crowd that is long the one settled in dollars, and "
    "pays more. So be short the first and long the second.",
    rationale="Who already owns the coin can post it, and be long more of it without selling any. "
    "Who owns dollars trades the other contract, and lends less to it.",
    markets=("Centralised cryptocurrency exchanges",),
    instruments="A perpetual on bitcoin of a hundred dollars, settled in bitcoin; one of a "
    "thousandth of a bitcoin, settled in a dollar coin; and bitcoin itself.",
    data="Simulated: a price each four hours for sixty days, a crowd that grows as it rises, and "
    "what each contract's longs pay of it at midnight, eight and four in the afternoon.",
    conventions=("M52",),
    construction="As many dollars of the one short as of the other long, while the difference of "
    "what they pay is worth more than it costs to deal.",
    execution="Both contracts as one package, at the quotes of one instant.",
    risk_and_accounting="One contract is charged and paid in bitcoin, to eight places, and its "
    "gain for a dollar's move shrinks as the price rises. The other is in dollars.",
    limitations="Both contracts are on one exchange that does not fail. Nobody is closed out by "
    "the exchange to pay for somebody else.",
)

HOUR = 3600.0
START = datetime(2025, 9, 1, tzinfo=UTC).timestamp()
#: A hundred dollars of bitcoin, whatever it is worth, and a thousandth of one.
FACE, COIN = D(100), D("0.001")
ONE = LotSpecification(D(1), D(1))
IN_COINS, IN_DOLLARS, BITCOIN = (
    InstrumentRecord(
        "BTCUSD-PERP", AssetType.FUTURE, "XCEX", "BTC",
        economics=InstrumentEconomics(
            D(1), SettlementModel.FUTURES_VARIATION, lot=ONE, value=InverseValue(FACE)
        ),
        margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.05")),
    ),
    InstrumentRecord(
        "BTCUSDT-PERP", AssetType.FUTURE, "XCEX", "USDT",
        economics=InstrumentEconomics(COIN, SettlementModel.FUTURES_VARIATION, lot=ONE),
        margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.05")),
    ),
    InstrumentRecord("BTC", AssetType.CRYPTO, "XCEX", "USDT"),
)  # fmt: skip
PLACES = CurrencyUnits({"BTC": 8, "USDT": 2})
#: Half a million dollars and five bitcoins.
MONEY, COINS = D(500_000), D(5)


@dataclass(frozen=True, slots=True)
class Hour:
    """One look: bitcoin, each contract, and what its longs pay at it, where it is time to."""

    at: float
    price: float
    in_coins: float
    in_dollars: float
    paid: tuple[Decimal, Decimal] | None


@functools.cache
def market(seed: int = 29, *, days: int = 60, falls: float = 0.0) -> tuple[Hour, ...]:
    """A price each four hours. ``falls`` takes so much of it off in one of them, on the fortieth
    day, and a crowd that was long with it."""

    draw, price, crowd, made = Draw(seed), 100_000.0, 0.0, []
    for n in range(days * 6 + 1):
        move = draw.normal(0.011)
        if falls and n == 40 * 6 + 2:
            move, crowd = -falls, -1.0
        price *= 1 + move
        crowd += 0.03 * (0.4 - crowd) + 6.0 * move + draw.normal(0.08)
        paid = None
        if n % 2 == 0 and n:
            # A hundredth of a per cent, and more by how many want to be long.
            paid = tuple(
                to_grid(0.0001 * (1 + share * crowd) + draw.normal(0.00002), "0.000001")
                for share in (2.4, 1.0)
            )
        made.append(Hour(
            START + 4 * HOUR * n, price, price * (1 + 0.0004 * crowd), price * (1 + 0.0002 * crowd),
            None if paid is None else (paid[0], paid[1]),
        ))  # fmt: skip
    return tuple(made)


def book_of(
    seen: tuple[Hour, ...], *, charged: bool = False, apart: str = "0", lends_on: str = "1",
) -> Book:  # fmt: skip
    """``lends_on`` is the part of its bitcoin the exchange takes for margin."""

    data, rates, paid, told = [], [], [], []
    for hour in seen:
        half = D(apart)
        for record, price, step in ((IN_COINS, hour.in_coins, "0.5"),
                                    (IN_DOLLARS, hour.in_dollars, "0.1"),
                                    (BITCOIN, hour.price, "0.01")):  # fmt: skip
            middle = to_grid(price, step)
            data.append(quote(record, hour.at, middle - half, middle + half, 10**9))
        spot = to_grid(hour.price)
        rates += [FxRate("BTC", "USDT", spot, hour.at - 1, "the exchange"),
                  FxRate("USDT", "BTC", 1 / spot, hour.at - 1, "the exchange")]  # fmt: skip
        if hour.paid is not None:
            # By the price of the instant, which is the last the run has read.
            paid += [
                ScheduledFundingRate(record.asset_id, rate, hour.at + 1)
                for record, rate in zip((IN_COINS, IN_DOLLARS), hour.paid, strict=True)
            ]
            # The exchange publishes both before they are charged.
            told.append(("coin", "funding.gap", hour.paid[0] - hour.paid[1], hour.at, hour.at))
    charges = ChargeSchedule((
        Charge("taker", ChargeBasis.VALUE, (ChargeRate(D("0.0005")),), BOTH_SIDES),
    )).costs(spread=QuotedHalfSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip
    return Book(
        [IN_COINS, IN_DOLLARS, BITCOIN], data, cash=MONEY, currency="USDT",
        settles=frozenset({"BTC"}), timing=FillTiming.SAME_EVENT,
        costs=charges if charged else FREE, margin=PerPositionMargin(),
        account={"currency_units": PLACES, "haircuts": (("BTC", 1 - D(lends_on)),)},
        schedule=RunSchedule.of(
            rates=rates, funding_rates=paid, observations=known("funding", told),
            fundings=[Funding(COINS, "BTC", seen[0].at - 0.5)],
        ),
    )  # fmt: skip


class Lends(KeepsState):
    """Short so many dollars of the contract settled in the coin, and long the other against it.

    Args:
        dollars: How many.
        counts: Whether the coins the account has are counted as coins it is long. Without it the
            two contracts are kept at as many dollars of each, look by look.
        enters, leaves: The difference of what the two pay, on average over three days and for
            eight hours, above which it is in and under which it is out. ``None`` is always in.
    """

    KEEPS = ("rates", "inside", "trades", "apart")

    def __init__(
        self, dollars: int = 2_000_000, *, counts: bool = True, enters: float | None = None,
        leaves: float = 0.0,
    ) -> None:  # fmt: skip
        self.dollars, self.counts = dollars, counts
        self.enters, self.leaves = enters, leaves
        #: What the coin's contract has paid beyond the other's, each time.
        self.rates: list[float] = []
        self.inside = False
        self.trades = 0
        #: How many coins it was long or short of, all told, when each look was over.
        self.apart: list[float] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.rates.append(float(event.record.value))
        return ()

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != BITCOIN.asset_id:
            return ()
        now = event.quote.timestamp
        price = context.market.price(BITCOIN.asset_id)
        short, long = (context.holdings.quantity(r.asset_id) for r in (IN_COINS, IN_DOLLARS))
        if short:
            owned = context.portfolio.cash("BTC") + long * COIN + short * FACE / price
            self.apart.append(float(owned))
        recent = self.rates[-9:]
        gap = sum(recent) / len(recent) if len(recent) == 9 else 0.0
        if self.enters is None or gap > self.enters:
            self.inside = True
        elif gap < self.leaves:
            self.inside = False
        wanted = -D(self.dollars) / FACE if self.inside else D(0)
        coins = -wanted * FACE / price
        if self.counts:
            coins -= context.portfolio.cash("BTC")
        # The other contract is a thousandth of a coin. Nothing is dealt for less than ten of them.
        other = (coins / COIN).quantize(D(1), rounding=ROUND_HALF_EVEN)
        legs = [Leg(IN_COINS.asset_id, wanted - short)] if wanted != short else []
        if legs or abs(other - long) >= 10:
            legs += [Leg(IN_DOLLARS.asset_id, other - long)] if other != long else []
        asked = []
        if legs:
            self.trades += 1
            asked.append(
                Intent(IDEA, "BOTH", D(1), kind=IntentKind.PACKAGE, legs=tuple(legs), timestamp=now)
                if len(legs) > 1
                else Intent(IDEA, legs[0].instrument, legs[0].ratio, timestamp=now)
            )
        return asked


def _in_dollars(run: RunState, seen: tuple[Hour, ...]) -> Decimal:
    """Everything the account has at the last look, in dollars."""

    price = to_grid(seen[-1].price)
    coins = cash(run, "BTC") + held(run, BITCOIN)
    return cash(run, "USDT") + coins * price


def by_hand(run: RunState, seen: tuple[Hour, ...]) -> dict[str, Decimal]:
    """Each currency by itself: every trade to the last price, and every eight hours' payment.

    A hundred dollars are so many bitcoins at a price, and fewer at a higher one.
    """

    made = {"BTC": D(0), "USDT": D(0)}
    marks = {IN_COINS.asset_id: to_grid(seen[-1].in_coins, "0.5"),
             IN_DOLLARS.asset_id: to_grid(seen[-1].in_dollars, "0.1")}  # fmt: skip
    for record in (IN_COINS, IN_DOLLARS):
        last = marks[record.asset_id]
        for _, units, price, cost in bought(run, record):
            if record is IN_COINS:
                made["BTC"] += units * FACE * (1 / price - 1 / last) - cost
            else:
                made["USDT"] += units * COIN * (last - price) - cost
    for hour in seen[:-1]:  # What is paid after the last look is paid in another run.
        if hour.paid is None:
            continue
        for record, rate in zip((IN_COINS, IN_DOLLARS), hour.paid, strict=True):
            units = sum((u for when, u, _, _ in bought(run, record) if when <= hour.at), D(0))
            if record is IN_COINS:
                made["BTC"] -= to_grid(
                    units * FACE / to_grid(hour.in_coins, "0.5") * rate, "0.00000001"
                )
            else:
                made["USDT"] -= to_grid(units * COIN * to_grid(hour.in_dollars, "0.1") * rate)
    return made


SEEDS = (29, 30, 31, 32)


def _earned(run: RunState, seen: tuple[Hour, ...]) -> Decimal:
    """What it has gained of what it began with, in dollars, coins at each end's own price."""

    return _in_dollars(run, seen) - MONEY - COINS * to_grid(seen[0].price)


@E.iteration(
    why="One contract's longs pay more each eight hours than the other's. Short two million "
    "dollars of the first and long two million of the second, it does not matter what bitcoin "
    "does.",
    changed="Both kept at two million dollars, look by look, for sixty days.",
    remains="It was paid, and charged, in bitcoin; and the bitcoin is still there.",
    found=("V45-F76",),
)
def test_1_two_million_of_each() -> Results:
    earned, most = [], 0.0
    for seed in SEEDS:
        seen = market(seed)
        run = play(book_of(seen), partial(Lends, counts=False), "quotes", "observations")
        earned.append(round(_earned(run, seen)))
        most = max(most, *map(abs, instance(run, IDEA).apart))
    return {
        "bitcoin went from, to": [[round(market(s)[0].price), round(market(s)[-1].price)]
                                  for s in SEEDS],
        "earned in sixty days, dollars": earned,
        "the most it was long or short of in all, coins": most,
    }  # fmt: skip


@E.iteration(
    why="What the contract settled in the coin gains is coins. A hundred dollars of it is worth "
    "fewer of them the higher they are, and the gain itself is then worth more or less.",
    changed="The coins in the account counted as coins it is long, so that what is long and what "
    "is short come to none; each currency held to the trades and the payments, by hand.",
    remains="Nobody has charged for a trade.",
)
def test_2_the_gain_is_coins_too() -> Results:
    earned, paid, most = [], [], 0.0
    for seed in SEEDS:
        seen = market(seed)
        run = play(book_of(seen), Lends, "quotes", "observations")
        earned.append(round(_earned(run, seen)))
        most = max(most, *map(abs, instance(run, IDEA).apart))
        hand = by_hand(run, seen)
        # Each look's gain is rounded to the cent, and to the eighth place of a coin.
        looks = len(seen)
        assert abs(cash(run, "USDT") - MONEY - hand["USDT"]) < looks * D("0.01")
        assert abs(cash(run, "BTC") - COINS - hand["BTC"]) < looks * D("0.00000001")
        # The five coins are long too, so a million and a half of the other is enough.
        rates = [hour.paid for hour in seen[:-1] if hour.paid is not None]
        paid.append(round(sum(2_000_000 * coin - 1_500_000 * other for coin, other in rates)))
    return {
        "earned in sixty days, dollars": earned,
        "two million at the one rate, less a million and a half at the other": paid,
        "the most it was long or short of in all, coins": most,
    }


#: Above this for eight hours it is in, and under this it is out.
ENTERS, LEAVES = 0.00004, 0.00001


@E.iteration(
    why="Each side of each contract costs a twentieth of a per cent, and the difference is a "
    "hundredth of one. It has to be held for weeks to pay for getting in.",
    changed="The exchange's charge and the quotes' two sides; always in, and in only while the "
    "difference of three days is worth it.",
    remains="Bitcoin has not fallen by a third in an afternoon.",
)
def test_3_what_it_costs_to_lend() -> Results:
    told = {}
    careful = partial(Lends, enters=ENTERS, leaves=LEAVES)
    for name, strategy in (("always", Lends), ("while it pays", careful)):
        earned, charged, trades = [], D(0), 0
        for seed in SEEDS:
            seen = market(seed)
            book = book_of(seen, charged=True, apart="0.5")
            run = play(book, strategy, "quotes", "observations")
            earned.append(round(_earned(run, seen)))
            trades += instance(run, IDEA).trades
            price = to_grid(seen[-1].price)
            for record in (IN_COINS, IN_DOLLARS):
                for _, _, _, cost in bought(run, record):
                    charged += cost * (price if record is IN_COINS else 1)
        told[name] = {"earned, dollars": earned, "charged, dollars": round(charged),
                      "times it dealt": trades}  # fmt: skip
    return told


@E.iteration(
    why="When bitcoin falls by a third the contract that is long is charged dollars, and the one "
    "that is short is paid bitcoin. The two are worth the same, and only one of them is dollars.",
    changed="An afternoon that takes a third off, with three and a half million dollars of the "
    "one short; where the exchange takes the bitcoin for margin whole, nine tenths of it, a half, "
    "and none.",
    remains="One crash, and one size.",
    found=("V45-F77",),
)
def test_4_paid_in_what_has_fallen() -> Results:
    told = {}
    for lends_on in ("1", "0.9", "0.5", "0"):
        seen = market(29, falls=0.33)
        book = book_of(seen, charged=True, apart="0.5", lends_on=lends_on)
        run = play(book, partial(Lends, 3_500_000), "quotes", "observations")
        calls = [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]
        told[f"{D(lends_on):.0%} of it"] = {
            "contracts dealt": len(run.pipeline.fills),
            "earned, dollars": round(_earned(run, seen)),
            "called for margin": len(calls),
            "dollars at the end": round(cash(run, "USDT")),
            "bitcoins at the end": cash(run, "BTC"),
        }
    return told


@E.iteration(
    why="What the two crowds pay is drawn, and so is when they turn.",
    changed="Three sizes of the difference to enter for, over four histories, each with the "
    "afternoon's fall and without; and one of them through every driver, bitcoin to the last "
    "place.",
    remains="Whether one crowd does pay more than the other is a question for the exchange's own "
    "record of what was paid.",
)
def test_5_when_the_crowd_turns() -> Results:
    table = {}
    for enters in (0.00002, 0.00004, 0.00008):
        for falls in (0.0, 0.33):
            earned = []
            for seed in SEEDS:
                seen = market(seed, falls=falls)
                book = book_of(seen, charged=True, apart="0.5", lends_on="0.9")
                strategy = partial(Lends, enters=enters, leaves=enters / 4)
                earned.append(_earned(play(book, strategy, "quotes", "observations"), seen))
            named = f"in above {100 * enters:.3f}%" + (", with the fall" if falls else "")
            table[named] = {"earned in four histories, dollars": round(sum(earned, D(0))),
                            "the worst": round(min(earned))}  # fmt: skip
    seen = market(30, falls=0.33)[:300]
    book = book_of(seen, charged=True, apart="0.5", lends_on="0.9")
    run = play_everywhere(book, partial(Lends, enters=ENTERS, leaves=LEAVES), "quotes",
                          "observations")  # fmt: skip
    return {**table, "through every driver, fifty days, dollars": round(_earned(run, seen)),
            "and bitcoins": cash(run, "BTC")}  # fmt: skip
