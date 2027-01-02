"""S45-13: own Sydney's three-year and be short its ten-year, in contracts quoted by their yield."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import RunSchedule
from alphalab.conventions import DecimalRounding, Ties, YieldQuotedBond
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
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
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.fx import FxRate
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bought,
    cash,
    instance,
    known,
    play,
    play_everywhere,
    policy_steps,
    quote,
    recorded_rates,
    recorded_yields,
    to_grid,
)

E = Experiment(
    13,
    "Own Sydney's three-year and be short its ten-year, once the Reserve Bank has begun to cut",
    hypothesis="When a central bank starts to cut it goes on, and the short end of the curve "
    "follows it down further than the long end does.",
    rationale="Three years are made of what the bank will do, and ten of what the world pays for "
    "money. The bank that cuts last has the most left to cut.",
    markets=("Australia", "United States"),
    instruments="The three-year and ten-year Treasury bond futures of Sydney, quoted as 100 less "
    "a yield, nine expiries of each.",
    data="Recorded: the Reserve Bank's cash rate by the day, the Treasury's ten-year yield and "
    "the Australian dollar by the week, 2024 and 2025. Simulated: Sydney's ten-year yield stands "
    "over New York's by a wandering sixth of a percent, and its three-year is made of the coming "
    "year's cash rate and of the ten-year.",
    conventions=("M22",),
    construction="Twenty thousand Australian dollars a basis point in each leg, from the first "
    "cut until half a year has gone by without one.",
    execution="At the week's price after the decision; each expiry is rolled into the next a week "
    "before it ends, as one trade.",
    risk_and_accounting="A contract is worth what the exchange's formula says, and more or less "
    "of it for a basis point as yields move. Gains and losses are paid each day in Australian "
    "dollars, by an account that is kept in American ones.",
    limitations="One bank and one run of cuts. That the three-year follows the bank is how it was "
    "made; by how much is the simulation's.",
)

SYDNEY = partial(at, "Australia/Sydney")
DAYS = tuple(day for day, _ in recorded_yields("nominal"))
CASH_RATE = policy_steps("AUD")
#: What a leg moves by for a basis point, and what the account starts with.
RISK, MONEY = 20_000.0, D(5_000_000)
ROUNDED = DecimalRounding(8, Ties.UP), DecimalRounding(2, Ties.UP)
YEARS = {"YT": 3, "XT": 10}


def formula(root: str) -> YieldQuotedBond:
    """The exchange's: a hundred thousand of a six percent bond, paid twice a year."""

    return YieldQuotedBond(D(100_000), D(6), 2 * YEARS[root], *ROUNDED)


@dataclass(frozen=True, eq=False)
class Contract:
    """One expiry of one of the two: the weeks it is quoted in, the first it is the nearest."""

    record: InstrumentRecord
    root: str
    nearest: int
    last: int


@functools.cache
def contracts() -> tuple[Contract, ...]:
    """Nine expiries of each, on the fifteenth of the quarter's last month."""

    made, begun = [], 0
    for year, month in (*((y, m) for y in (2024, 2025) for m in (3, 6, 9, 12)), (2026, 3)):
        ends = date(year, month, 15)
        last = max(place for place, day in enumerate(DAYS) if day < ends)
        for root in YEARS:
            record = InstrumentRecord(
                f"{root}{'HMUZ'[month // 3 - 1]}{year % 10}", AssetType.FUTURE, "XSFE", "AUD",
                economics=InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION,
                                              value=formula(root)),
                margin=MarginTerms(MarginBasis.PER_CONTRACT, D(700 if root == "YT" else 2200),
                                   D(600 if root == "YT" else 2000)),
            )  # fmt: skip
            made.append(Contract(record, root, begun, last))
        begun = last
    return tuple(made)


@functools.cache
def yields(seed: int = 1313) -> tuple[dict[str, float], ...]:
    """Sydney's two yields each week, in percent."""

    draw, near, far, made = Draw(seed), 0.0, 0.0, []
    for day, curve in recorded_yields("nominal"):
        coming = [day + timedelta(weeks=n) for n in range(52)]
        bank = math.fsum(float([r for on, r in CASH_RATE if on <= d][-1]) for d in coming) / 52
        near, far = 0.8 * near + draw.normal(0.03), 0.9 * far + draw.normal(0.03)
        ten = float(curve["10Y"]) + 0.16 + far
        made.append({"XT": ten, "YT": 0.6 * bank * 100 + 0.4 * ten + near})
    return tuple(made)


def price(root: str, week: int, seed: int, *, next_one: bool = False) -> Decimal:
    """What the exchange shows: 100 less the yield, the expiry after a little above the nearest."""

    level = 100 - yields(seed)[week][root] + (0.015 if next_one else 0.0)
    return to_grid(level, "0.01" if root == "YT" else "0.005")


#: Half of a tick of each, and what a broker and the exchange take for a contract.
HALF = {"YT": D("0.005"), "XT": D("0.0025")}
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("1.20")), NoFee(), NoTax()
)


def quotes(seed: int) -> list[Any]:
    made = []
    for contract in contracts():
        for week in range(max(contract.nearest - 1, 0), contract.last + 1):
            middle = price(contract.root, week, seed, next_one=week < contract.nearest)
            half = HALF[contract.root]
            made.append(quote(contract.record, SYDNEY(DAYS[week], "16:30"), middle - half,
                              middle + half, 10**6))  # fmt: skip
    return made


def decisions() -> tuple[Any, ...]:
    """The Reserve Bank's rate, known at half past two on the day before it takes effect."""

    return known("the bank", [
        ("AUD", "cash_rate", rate, SYDNEY(on - timedelta(days=1), "14:30"),
         SYDNEY(on - timedelta(days=1), "14:30"))
        for on, rate in CASH_RATE
    ])  # fmt: skip


class Steepens(KeepsState):
    """Long the three-year and short the ten-year while the bank is cutting.

    ``by`` says what a contract moves by for a basis point: ``"a table"``'s two figures, or the
    exchange's ``"formula"`` at the price there is.
    """

    KEEPS = ("rate", "cut", "stands", "books", "rolled")

    def __init__(self, by: str = "formula", *, weeks: int = 26) -> None:
        self.by, self.weeks = by, weeks
        self.rate = D(0)
        self.cut: float | None = None
        #: The contracts held, by their place among all, and how many.
        self.stands: dict[int, int] = {}
        #: Every book it has asked for.
        self.books: list[dict[int, int]] = []
        self.rolled = 0

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        rate = event.record.value
        if rate < self.rate:
            self.cut = event.timestamp
        elif rate > self.rate:
            self.cut = None
        self.rate = rate
        return ()

    def _moves(self, contract: Contract, at_price: Decimal) -> float:
        if self.by == "a table":
            return TABLE[contract.root] / 100
        value = formula(contract.root)
        return float(value.worth(at_price + D("0.005")) - value.worth(at_price - D("0.005")))

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        week = next(place for place, day in enumerate(DAYS) if SYDNEY(day, "16:30") == now)
        on = self.cut is not None and now - self.cut < self.weeks * 7 * 86_400
        wanted: dict[int, int] = {}
        for root in YEARS if on and week < len(DAYS) - 2 else ():
            # The nearest that will still trade the week after this is traded.
            place = next(
                n for n, c in enumerate(contracts()) if c.root == root and c.last > week + 1
            )
            contract = contracts()[place]
            shown = context.market.price(contract.record.asset_id)
            units = round(RISK / self._moves(contract, shown))
            held = abs(self.stands.get(place, 0))
            # A twentieth more or less than it should be is left as it is.
            units = held if held and abs(units - held) < held / 20 else units
            wanted[place] = units if root == "YT" else -units
        legs = tuple(
            Leg(contracts()[place].record.asset_id, D(change))
            for place in sorted({*wanted, *self.stands})
            if (change := wanted.get(place, 0) - self.stands.get(place, 0))
        )
        if not legs:
            return ()
        self.rolled += bool(wanted and self.stands and set(wanted) != set(self.stands))
        self.stands = wanted
        self.books.append(wanted)
        return (Intent(IDEA, "STEEPENER", D(1), timestamp=now, kind=IntentKind.PACKAGE,
                       legs=legs),)  # fmt: skip


#: What a table of contract sizes says a hundredth of a point is, times a hundred.
TABLE = {"YT": 2_800.0, "XT": 8_500.0}


def book_of(seed: int = 1313, *, linear: bool = False, home: str = "AUD",
            costs: ExecutionCostModel = FREE) -> Book:  # fmt: skip
    """``linear`` makes each contract worth a fixed sum a point; ``home`` is the account's money."""

    records = [c.record for c in contracts()]
    if linear:
        records = [
            replace(c.record, economics=InstrumentEconomics(
                D(round(TABLE[c.root])), SettlementModel.FUTURES_VARIATION))
            for c in contracts()
        ]  # fmt: skip
    rates = []
    for on, rate in recorded_rates("AUD"):
        stamp = at("America/New_York", on, "12:00")
        rates += [FxRate("AUD", "USD", rate, stamp, "Federal Reserve, H.10"),
                  FxRate("USD", "AUD", 1 / rate, stamp, "Federal Reserve, H.10")]  # fmt: skip
    data = quotes(seed)
    return Book(
        records, data, cash=MONEY, currency=home, settles=frozenset({"AUD"}) - {home},
        timing=FillTiming.NEXT_EVENT, costs=costs, margin=PerPositionMargin(),
        schedule=RunSchedule.of(observations=decisions(), rates=rates if home != "AUD" else ()),
    )  # fmt: skip


TOPICS = ("slices", "observations")


def worth_by_hand(root: str, shown: Decimal) -> Decimal:
    """The exchange's formula written out, 1000 x (c(1 - v^n)/i + 100 v^n), a step at a time."""

    half_year = (100 - shown) / 200
    eight = D("0.00000001")
    v = (1 / (1 + half_year)).quantize(eight, rounding=ROUND_HALF_UP)
    power = (v ** (2 * YEARS[root])).quantize(eight, rounding=ROUND_HALF_UP)
    annuity = (3 * (1 - power) / half_year).quantize(eight, rounding=ROUND_HALF_UP)
    return (1000 * (annuity + 100 * power)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def leg_by_leg(run: RunState, seed: int = 1313, *, linear: bool = False) -> dict[str, float]:
    """What each leg gained, from the contracts held each week and what each was worth."""

    out = dict.fromkeys(YEARS, D(0))
    for contract in contracts():
        fills = {stamp: q for stamp, q, _, _ in bought(run, contract.record)}
        units, last = D(0), D(0)
        for week in range(max(contract.nearest - 1, 0), contract.last + 1) if fills else ():
            shown = price(contract.root, week, seed, next_one=week < contract.nearest)
            now = (D(round(TABLE[contract.root])) * shown if linear
                   else worth_by_hand(contract.root, shown))  # fmt: skip
            out[contract.root] += units * (now - last)
            units += fills.get(SYDNEY(DAYS[week], "16:30"), D(0))
            last = now
        assert units == 0, contract.record.symbol
    return {root: float(each) for root, each in out.items()}


def told(run: RunState, seed: int = 1313, *, linear: bool = False) -> dict[str, Any]:
    made = leg_by_leg(run, seed, linear=linear)
    earned = cash(run, "AUD") - (MONEY if run.config.pipeline.currency == "AUD" else 0)
    assert abs(float(earned) - sum(made.values())) < 1, (earned, made)
    return {
        "earned by the three-year, Australian dollars": made["YT"],
        "earned by the ten-year, Australian dollars": made["XT"],
        "earned, Australian dollars": float(earned),
    }


@E.iteration(
    why="Does the curve steepen once the bank has begun to cut, and by enough to be worth holding?",
    changed="Long the three-year and short the ten-year from the first cut, each contract worth "
    "what a table says a hundredth of a point is: 28 and 85 dollars.",
    remains="The exchange has no such table: a formula makes of its yield a contract's worth.",
)
def test_1_a_hundredth_of_a_point_from_a_table() -> Results:
    run = play(book_of(linear=True), partial(Steepens, "a table"), *TOPICS)
    first = min(stamp for c in contracts() for stamp, *_ in bought(run, c.record))
    begun = next(place for place, day in enumerate(DAYS) if SYDNEY(day, "16:30") == first)
    ended = max(stamp for c in contracts() for stamp, *_ in bought(run, c.record))
    finished = next(place for place, day in enumerate(DAYS) if SYDNEY(day, "16:30") == ended)
    wide = [100 * (yields()[week]["XT"] - yields()[week]["YT"]) for week in (begun, finished)]
    return {
        "first bought": DAYS[begun].isoformat(),
        "last sold": DAYS[finished].isoformat(),
        "ten-year over three-year then and then, basis points": wide,
        **told(run, linear=True),
    }


@E.iteration(
    why="A bond future quoted by its yield gains more on a fall of it than it loses on a rise, "
    "and a hundredth of a point is worth more the higher the price.",
    changed="The exchange's formula prices every contract, every day's gain and the size of each "
    "leg.",
    remains="It is an Australian account, and nobody asked what its dollars are worth.",
)
def test_2_what_the_formula_makes_of_a_yield() -> Results:
    table = play(book_of(linear=True), partial(Steepens, "a table"), *TOPICS)
    run = play(book_of(), Steepens, *TOPICS)
    # The same contracts, sized by the table and priced by the formula: what the table hid.
    hidden = play(book_of(), partial(Steepens, "a table"), *TOPICS)
    steep = {root: float(worth_by_hand(root, D("96.005")) - worth_by_hand(root, D("95.995")))
             for root in YEARS}  # fmt: skip
    return {
        "a basis point at 96, Australian dollars": steep,
        **told(run),
        "the table's own account of itself": told(table, linear=True)["earned, Australian dollars"],
        "what its contracts earned": told(hidden)["earned, Australian dollars"],
    }


@E.iteration(
    why="The clearing house pays and asks for Australian dollars every day, and the account is "
    "kept in American ones, so what was gained goes on moving.",
    changed="The same contracts in an account of five million American dollars, with the clearing "
    "house's margin on each, its gains left in the currency they were paid in.",
    remains="Every contract is bought and sold at the middle, and rolled for nothing.",
)
def test_3_gains_in_another_currency() -> Results:
    run = play(book_of(home="USD"), Steepens, *TOPICS)
    made, rates = told(run), recorded_rates("AUD")
    # Sydney closes the last day before New York has set that day's rate.
    final = [rate for on, rate in rates if on < DAYS[-1]][-1]
    nav = run.pipeline.risk.current_nav
    assert abs(nav - MONEY - cash(run, "AUD") * final) < D("0.01") and cash(run) == MONEY
    begun = next(rate for on, rate in rates if on >= date(2025, 2, 28))
    margin = max(
        sum((abs(D(units)) * contracts()[place].record.margin.initial
             for place, units in held.items()), D(0))
        for held in instance(run, IDEA).books
    )  # fmt: skip
    return {
        **made,
        "most margin asked for, Australian dollars": margin,
        "the Australian dollar then and at the end": [begun, final],
        "earned, American dollars": float(nav - MONEY),
    }


@E.iteration(
    why="A roll is four trades, and there are three of them in ten months.",
    changed="Half a tick lost on every contract, 1.20 to the broker and the exchange, and each "
    "roll done as one trade.",
    remains="One run of cuts, and a rule that was given half a year to hold.",
)
def test_4_what_a_roll_costs() -> Results:
    dealt, free = (play(book_of(costs=costs), Steepens, *TOPICS) for costs in (DEALT, FREE))
    lost = cash(free, "AUD") - cash(dealt, "AUD")
    by_hand, traded = D(0), 0
    for contract in contracts():
        for _, units, paid, _ in bought(dealt, contract.record):
            middle = paid - HALF[contract.root] * (1 if units > 0 else -1)
            crossed = abs(worth_by_hand(contract.root, paid)
                          - worth_by_hand(contract.root, middle))  # fmt: skip
            by_hand += abs(units) * (crossed + D("1.20"))
            traded += int(abs(units))
    assert abs(lost - by_hand) < traded * D("0.011"), (lost, by_hand)
    return {
        "contracts traded": traded,
        "times rolled": instance(dealt, IDEA).rolled,
        "spread, commission and fees, Australian dollars": float(by_hand),
        "earned after them, Australian dollars": told_net(dealt),
    }


def told_net(run: RunState) -> float:
    return float(cash(run, "AUD") - MONEY)


@E.iteration(
    why="Half a year was typed in. Does the steepening belong to the cuts, or to the ten-year's "
    "own wanderings?",
    changed="A quarter, a half and a whole year after a cut, on three other histories of Sydney's "
    "two yields over the same bank and the same New York; and every driver.",
    remains="The bank is the same one in all of them. Other banks' cuts are other experiments.",
)
def test_5_how_long_after_a_cut() -> Results:
    swept = {}
    for weeks in (13, 26, 52):
        swept[str(weeks)] = [
            told_net(play(book_of(seed, costs=DEALT), partial(Steepens, weeks=weeks), *TOPICS))
            for seed in (1321, 1322, 1323)
        ]
    play_everywhere(book_of(home="USD", costs=DEALT), Steepens, *TOPICS)
    return {"earned on three histories by weeks held after a cut, Australian dollars": swept}
