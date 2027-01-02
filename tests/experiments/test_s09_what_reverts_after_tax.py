"""S45-09: trade against what a share did alone, where it is worth more than its tax."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.analytics.risk_model import CovarianceMatrix, FactorLoadings
from alphalab.common.statistics import linear_regression, sample_covariance
from alphalab.core.enums import Side
from alphalab.execution.charges import Charge, ChargeBasis, ChargeRate, ChargeRole, ChargeSchedule
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    FixedHalfSpread,
    NoImpact,
    NoSlippage,
    SquareRootImpact,
)
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExpectedReturns,
    ExposureRange,
    FactorBound,
    LinearCosts,
    MeanVariance,
    SolverSettings,
    WeightBounds,
    construct,
)
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bar,
    curve,
    instance,
    play,
    play_everywhere,
    share,
    to_grid,
)

E = Experiment(
    9,
    "Trade against what a share did alone, where it is worth more than its tax",
    hypothesis="What a share did in a week beyond its market is partly given back in the next. "
    "Most of it is not worth having after the cost of two trades, and less of it in Paris.",
    rationale="Whoever had to trade a share this week moved it, and is not there next week. A "
    "buyer of a large French company's shares pays four tenths of a percent to the state; nobody "
    "in Frankfurt does.",
    markets=("Germany", "France"),
    instruments="Nine shares in Frankfurt and nine in Paris, in euros.",
    data="Simulated: 110 weeks. A share moves with its country and alone, and gives back an eighth "
    "of what it did alone the week after. A hundred million euros of each trade in a week.",
    conventions=("M38",),
    construction="A regression on the country's shares says what each did alone. Weights are the "
    "best for a given risk, under a factor model of the two countries, of nothing net, and within "
    "limits; what a purchase costs and what a sale does are in the objective.",
    execution="Weekly, at the next open, for half the spread and an impact that grows with the "
    "square root of what is taken.",
    risk_and_accounting="The tax is the buyer's, on French shares alone. An account of a given "
    "size moves prices by its own trades.",
    limitations="What reverts, and how much, is the simulation's. Impact has the usual shape and a "
    "coefficient nobody measured here.",
)

SID_OF = {"XETR": "Europe/Berlin", "XPAR": "Europe/Paris"}
CAPITAL, WEEKS, LEARN = D(1_000_000), 110, 40
LEAST = D("0.0001")


@dataclass(frozen=True)
class Market:
    records: tuple[InstrumentRecord, ...]
    bars: tuple[Any, ...]

    def country(self, one: str) -> str:
        return next(r.exchange for r in self.records if r.asset_id == one)


def market(seed: int, *, given_back: float = 0.12, weeks: int = WEEKS) -> Market:
    draw = Draw(seed)
    records = [share(f"{venue[1:]}{n}", venue, "EUR") for venue in SID_OF for n in range(9)]
    moved = {r.asset_id: 0.8 + 0.4 * draw.unit() for r in records}
    price = {r.asset_id: 30.0 + 50.0 * draw.unit() for r in records}
    alone_, bars, day = dict.fromkeys(price, 0.0), [], date(2025, 4, 4)
    for _ in range(weeks):
        whole = draw.normal(0.022)
        of = {venue: whole + draw.normal(0.012) for venue in SID_OF}
        for record in records:
            one = record.asset_id
            new = draw.normal(0.03)
            opened = price[one] * (1 + draw.normal(0.001))
            price[one] *= 1 + moved[one] * of[record.exchange] + new - given_back * alone_[one]
            alone_[one] = new
            stamp = at(SID_OF[record.exchange], day, "17:30")
            bars.append(bar(record, stamp, to_grid(price[one]), opens=to_grid(opened),
                            volume=int(1e8 / price[one])))  # fmt: skip
        day += timedelta(days=7)
    return Market(tuple(records), tuple(bars))


SEEN = market(909)
PARIS = frozenset(r.asset_id for r in SEEN.records if r.exchange == "XPAR")
TAX = Charge(
    "French transaction tax", ChargeBasis.VALUE, (ChargeRate(D("0.004")),),
    frozenset({Side.BUY}), role=ChargeRole.TAX, assets=PARIS,
)  # fmt: skip
#: Two cents lost to the spread on prices near fifty, and the state's four tenths of a percent.
DEALT = ChargeSchedule((TAX,)).costs(
    spread=FixedHalfSpread(D("0.02")), slippage=NoSlippage(), impact=SquareRootImpact(D("0.02"))
)
UNTAXED = ChargeSchedule((TAX,)).costs(
    spread=FixedHalfSpread(D("0.02")), slippage=NoSlippage(), impact=NoImpact()
)


class Reverts(KeepsState):
    """Each week against what each share did the week before: ``how`` says what it takes that for.

    ``"raw"``: its return. ``"alone"``: what its country's shares do not explain of it. Both buy
    the four that did worst and sell the four that did best. ``"best"`` weighs them all by what
    they are expected to give back, and ``"costed"`` by that less the cost of getting there.
    """

    KEEPS = ("prices", "sought")

    def __init__(self, seen: Market, how: str, capital: Decimal = CAPITAL) -> None:
        self.names = sorted(r.asset_id for r in seen.records)
        self.at = {name: seen.country(name) for name in self.names}
        self.how, self.capital = how, capital
        self.prices: dict[str, list[float]] = {name: [] for name in self.names}
        self.sought: dict[str, float] = {}

    def _alone(self) -> tuple[dict[str, list[float]], dict[str, float], dict[str, list[float]]]:
        """What each share did alone in each of the last forty weeks, what moves it with its
        country, and what the countries did."""

        past = {
            name: [b / a - 1 for a, b in pairwise(row)][-LEARN:]
            for name, row in ((n, self.prices[n]) for n in self.names)
        }
        countries = {
            venue: [
                math.fsum(past[n][week] for n in self.names if self.at[n] == venue) / 9
                for week in range(LEARN)
            ]
            for venue in SID_OF
        }
        alone_, moves = {}, {}
        for name in self.names:
            fit = linear_regression(past[name], countries[self.at[name]])
            moves[name] = fit.slope
            alone_[name] = [
                y - fit.intercept - fit.slope * x
                for y, x in zip(past[name], countries[self.at[name]], strict=True)
            ]
        return alone_, moves, countries

    def _best(self, held: dict[str, float]) -> dict[str, float]:
        """The weights a model of risk and of what is given back asks for."""

        alone_, moves, countries = self._alone()
        # How much of a week's own move the next gave back, over every share and week it has seen.
        pairs = [(a, b) for row in alone_.values() for a, b in pairwise(row)]
        back = -math.fsum(a * b for a, b in pairs) / math.fsum(a * a for a, _ in pairs)
        sought = {name: -max(back, 0.0) * alone_[name][-1] for name in self.names}
        loadings = FactorLoadings.of(
            {n: {v: moves[n] if self.at[n] == v else 0.0 for v in SID_OF} for n in self.names},
            source="regression on the country",
            lineage=dict.fromkeys(SID_OF, "the mean return of its nine shares"), as_of=None,
        )  # fmt: skip
        pairs_of = {a: {b: sample_covariance(countries[min(a, b)], countries[max(a, b)])
                        for b in SID_OF} for a in SID_OF}  # fmt: skip
        risk = CovarianceMatrix.factor_model(
            loadings,
            CovarianceMatrix.of(
                pairs_of, currency="EUR", period="1W", source="countries", observations=LEARN
            ),
            {n: sample_covariance(alone_[n], alone_[n]) for n in self.names},
        )
        costs = None
        if self.how == "costed":
            last = {name: self.prices[name][-1] for name in self.names}
            buying = {n: 0.02 / last[n] + (0.004 if n in PARIS else 0.0) for n in self.names}
            selling = {n: 0.02 / last[n] for n in self.names}
            costs = LinearCosts(held, buying, selling)
        answer = construct(ConstructionProblem(
            risk,
            MeanVariance(ExpectedReturns(sought, "EUR", "1W", "given back"), 10.0, costs),
            ConstraintSet(
                ExposureRange.exactly(0.0), WeightBounds.uniform(-0.15, 0.15),
                max_gross_exposure=1.5,
                factors=tuple(FactorBound(loadings, v, -0.02, 0.02) for v in SID_OF),
            ),
            SolverSettings(1e-9, 1e-9, 5000),
        ))  # fmt: skip
        return dict(answer.require_weights())

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        for name in self.names:
            self.prices[name].append(float(context.market.price(name)))
        if len(self.prices[self.names[0]]) <= LEARN:
            return ()
        last = {name: self.prices[name][-1] for name in self.names}
        whole = float(self.capital)
        if self.how in ("raw", "alone"):
            did = (
                {n: last[n] / self.prices[n][-2] for n in self.names}
                if self.how == "raw"
                else {n: row[-1] for n, row in self._alone()[0].items()}
            )
            ranked = sorted(self.names, key=lambda n: (did[n], n))
            self.sought = dict.fromkeys(ranked, 0.0)
            self.sought |= dict.fromkeys(ranked[:4], 0.125) | dict.fromkeys(ranked[-4:], -0.125)
        else:
            held = {n: float(context.holdings.quantity(n)) * last[n] / whole for n in self.names}
            self.sought = self._best(held)
        return [
            Intent(
                IDEA, n, D(round(self.sought[n] * whole / last[n])), timestamp=event.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            )
            for n in self.names
        ]  # fmt: skip


def played(how: str, seen: Market = SEEN, capital: Decimal = CAPITAL,
           costs: ExecutionCostModel = FREE) -> tuple[RunState, dict[str, Any]]:  # fmt: skip
    """A run, and what it earned in a year of weeks, as a part of its capital and by its risk."""

    book = Book(seen.records, seen.bars, cash=capital, currency="EUR",
                timing=FillTiming.NEXT_OPEN, costs=costs)  # fmt: skip
    run = play(book, partial(Reverts, seen, how, capital))
    values = [float(v) for v in curve(run, seen.bars, *seen.records)]
    # Frankfurt and Paris close at one instant: a value a week.
    weeks = [(b - a) / float(capital) for a, b in pairwise(values[LEARN:])]
    mean = math.fsum(weeks) / len(weeks)
    spread = math.sqrt(math.fsum((w - mean) ** 2 for w in weeks) / (len(weeks) - 1))
    traded = sum((f.quantity * f.price for f in run.pipeline.fills), D(0))
    return run, {
        "earned a year, percent": mean * 52 * 100,
        "standard error of that": spread * 52 / len(weeks) ** 0.5 * 100,
        "yearly volatility, percent": spread * 52**0.5 * 100,
        "traded a week, percent of the account": float(traded / capital) / len(weeks) * 100,
    }


@E.iteration(
    why="What went up most last week is said to come down. To see it before asking what it is.",
    changed="The four of eighteen that did worst bought every week, and the four that did best "
    "sold, an eighth of the account each.",
    remains="A share that fell with its country has not fallen alone: the bet is on the country.",
)
def test_1_last_weeks_losers() -> Results:
    _, made = played("raw")
    return made


@E.iteration(
    why="Iteration 1 bought whichever country had the worse week. Nothing says a country's week is "
    "given back.",
    changed="What a regression on the country's shares explains is taken out of each return first, "
    "fitted on the forty weeks up to it.",
    remains="Four shares an eighth each, whether they moved by two percent alone or by nine.",
)
def test_2_what_it_did_alone() -> Results:
    (_, raw), (_, made) = played("raw"), played("alone")
    assert made["yearly volatility, percent"] < raw["yearly volatility, percent"]
    return {**made, "volatility of iteration 1, percent": raw["yearly volatility, percent"]}


@E.iteration(
    why="A share that moved by nine percent alone is worth more of the account than one that moved "
    "by two, and one that always jumps is worth less.",
    changed="Weights that are the best for their risk, by a factor model of two countries and what "
    "the last forty weeks gave back; nothing net, and next to nothing in either country.",
    remains="It turns the account over every week for nothing. Nobody trades for nothing.",
)
def test_3_as_much_of_each_as_it_is_worth() -> Results:
    run, made = played("best")
    sought = instance(run, IDEA).sought
    last = {b.asset_id: float(b.close) for b in SEEN.bars}
    assert abs(math.fsum(sought.values())) < 1e-9
    assert math.fsum(abs(w) for w in sought.values()) <= 1.5 + 1e-9
    assert max(abs(w) for w in sought.values()) <= 0.15 + 1e-9 and len(last) == 18
    return made


@E.iteration(
    why="A book that turns over each week pays the spread on all of it, and a tax on every French "
    "share it buys. The tax is on one side: an optimiser that charges both alike gets both wrong.",
    changed="Half the spread and the French tax are charged, and then told to the objective: what "
    "a purchase costs and what a sale does, each at its own rate.",
    remains="An account of a million moves nothing.",
    found=("V45-F56",),
)
def test_4_worth_more_than_its_tax() -> Results:
    found = {}
    for name, how in (("told of costs", "costed"), ("not told", "best")):
        run, made = played(how, costs=UNTAXED)
        fills = run.pipeline.fills
        tax = sum((f.quantity * f.price for f in fills
                   if f.asset_id in PARIS and f.side.name == "BUY"), D(0)) * D("0.004")  # fmt: skip
        charged = sum((f.commission for f in fills), D(0))
        assert abs(tax - charged) < len(fills) * LEAST, (tax, charged)
        bought_ = {v: sum((f.quantity * f.price for f in fills if f.side.name == "BUY"
                           and SEEN.country(f.asset_id) == v), D(0)) for v in SID_OF}  # fmt: skip
        found[name] = {
            **made,
            "tax paid, euros": tax.quantize(D("0.01")),
            "of what it bought, in Paris": float(bought_["XPAR"] / sum(bought_.values())),
        }
    told, blind = found["told of costs"], found["not told"]
    assert told["earned a year, percent"] > blind["earned a year, percent"]
    assert told["of what it bought, in Paris"] < blind["of what it bought, in Paris"]
    return found


@E.iteration(
    why="What a million earns a hundred million may not. And is it there in weeks not seen, and "
    "gone where nothing is given back?",
    changed="Impact that grows with the square root of what is taken, for accounts of three sizes; "
    "another history, and one in which nothing is given back; and every driver.",
    remains="The sizes are right for the impact assumed, and it was assumed. A history of seventy "
    "weeks cannot tell seven percent a year from nothing.",
    found=("V45-F57",),
)
def test_5_how_large_it_may_be() -> Results:
    sizes = {}
    for millions in (1, 10, 30):
        _, made = played("costed", capital=D(millions * 10**6), costs=DEALT)
        sizes[str(millions)] = made["earned a year, percent"]
    earned = [sizes[key] * int(key) / 100 for key in sizes]
    assert sizes["1"] > sizes["10"] > sizes["30"]
    elsewhere = {}
    for name, seen in (("another history", market(919)),
                       ("nothing given back", market(929, given_back=0.0))):  # fmt: skip
        _, made = played("costed", seen, costs=UNTAXED)
        elsewhere[name] = [made["earned a year, percent"], made["standard error of that"]]
    short = market(909, weeks=60)
    play_everywhere(
        Book(short.records, short.bars, currency="EUR", timing=FillTiming.NEXT_OPEN, costs=DEALT),
        partial(Reverts, short, "costed"),
    )
    return {
        "earned a year by millions in the account, percent": sizes,
        "the same, in millions": earned,
        "earned a year and its standard error, percent": elsewhere,
    }
