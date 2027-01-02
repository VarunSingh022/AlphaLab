"""S45-31: learn how fast to buy, from days on which it was bought."""

from __future__ import annotations

import functools
import json
from collections.abc import Mapping, Sequence
from datetime import date
from functools import partial
from typing import Any, Self

from alphalab.backtesting import MarketDataset
from alphalab.backtesting.episodes import EpisodeEnvironment, EpisodeSpec
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import (
    FREE,
    ExecutionCostModel,
    FixedHalfSpread,
    NoFee,
    NoSlippage,
    NoTax,
    SquareRootImpact,
)
from alphalab.execution.policy import ImmediateFill, SharedLiquidityCap
from alphalab.factor_library.definition import FeatureDefinition, FeatureField, FeatureKind
from alphalab.market.bar import TimeFrame
from alphalab.reinforcement_learning import (
    ContinuousActions,
    Observation,
    ObservationSpec,
    PolicyStrategy,
)
from alphalab.runtime.run import RunState
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    at,
    bar,
    bought,
    hours,
    play_everywhere,
    sessions,
    share,
    went_through,
)

E = Experiment(
    31,
    "Learn how fast to buy, from days on which it was bought",
    hypothesis="An order that has all day can wait for the hours when there is most to trade, and "
    "hurry when the price is about to go. How much of each is worth doing can be learned by "
    "trying, on days that have been, and need not be worked out.",
    rationale="Every large order pays for what it does to the price, and pays most when it is the "
    "most of what trades. Everybody knows that and nobody knows how much.",
    markets=("Canada",),
    instruments="One share listed in Toronto, and an order for eighteen million dollars of it "
    "between ten in the morning and the close.",
    data="Simulated: sixty days of quarter hours, busy at each end of the day; a price that goes "
    "on for a little after it has begun; and what an order costs, as the root of its part of what "
    "traded.",
    conventions=(),
    construction="A part of the order done by each quarter of an hour, by the clock, and by how "
    "far the price has gone in the last half hour.",
    execution="At the next quarter hour's prices, and for what it takes of it.",
    risk_and_accounting="What it paid beyond the price at ten o'clock, of everything it was to "
    "buy, with what it had not bought counted at the close.",
    limitations="The days are drawn from one rule, which is why forty of them are enough to learn "
    "it. The share does not remember yesterday's order.",
)

TORONTO = hours("XTSE", "America/Toronto", ("09:30", "16:00"))
STOCK = share("MAPLE", venue="XTSE", currency="CAD")
QUARTER = TimeFrame.parse("15m")
MONEY = D(20_000_000)
#: Ten o'clock to a quarter to four: a decision each quarter of an hour. What it sees at the first
#: takes the two bars before it, one of them yesterday's last.
DECISIONS, WARM = 24, 2
#: The order is for this much of the account, so that what it costs can be paid too.
ORDER = 0.90


@functools.cache
def days(seed: int = 31, count: int = 60) -> tuple[tuple[date, tuple[Any, ...]], ...]:
    """Each day's twenty-six bars, stamped as each ends."""

    draw, price, made = Draw(seed), 50.0, []
    for day in sessions(TORONTO, "2025-09-02", count):
        opens, going, bars = at("America/Toronto", day, "09:30"), 0.0, []
        price *= 1 + draw.normal(0.008)
        for n in range(26):
            # What it did in the last quarter hour it goes on doing, a third as much.
            move = 0.35 * going + draw.normal(0.0022)
            going, last = move, price
            price *= 1 + move
            away = abs(n - 12.5) / 12.5
            traded = int(90_000 * (0.5 + 1.6 * away * away) * (1 + 0.3 * draw.normal()))
            bars.append(bar(STOCK, opens + 900 * (n + 1), round(price, 3), opens=round(last, 3),
                            volume=max(traded, 5_000), timeframe=QUARTER))  # fmt: skip
        made.append((day, tuple(bars)))
    return tuple(made)


#: What an order costs: two cents of spread, and a part of a per cent by the root of its share of
#: what traded in the bar.
COSTS = ExecutionCostModel(
    FixedHalfSpread(D("0.01")), NoSlippage(), SquareRootImpact(D("0.02")),
    PerShareCommission(D("0.002")), NoFee(), NoTax(),
)  # fmt: skip


def ten(day: date) -> float:
    return at("America/Toronto", day, "10:00")


def book_of(
    some: Sequence[tuple[date, tuple[Any, ...]]], *, costs: ExecutionCostModel = COSTS,
    capped: str | None = None,
) -> Book:  # fmt: skip
    """``capped`` takes no more than so much of what a bar traded."""

    takes = (
        ImmediateFill() if capped is None else SharedLiquidityCap(D(capped), sizes_required=True)
    )
    return Book(
        [STOCK], [each for _, bars in some for each in bars], cash=MONEY, currency="CAD",
        shorts=False, costs=costs, capital={IDEA: MONEY}, policy=takes,
    )  # fmt: skip


# -- an agent ----------------------------------------------------------------------

FEATURES = (
    FeatureDefinition("clock", FeatureKind.TIME_OF_DAY, FeatureField.CLOSE),
    FeatureDefinition("gone", FeatureKind.RETURN, FeatureField.CLOSE, window=2),
)
SEES = ObservationSpec(FEATURES, True, "America/Toronto")
MAY = ContinuousActions(1, 0.0, 1.0, 1.0)


class Pace:
    """How much of the order is done by now: a curve of the clock, and more when the price has gone.

    ``early`` does more of it sooner, ``ends`` more of it at each end of the day, and ``hurry``
    so much more for each hundredth the price has gone up in the last half hour. It never sells.
    """

    policy_kind = "experiments:pace"

    def __init__(self, early: float, ends: float, hurry: float) -> None:
        self.early, self.ends, self.hurry = early, ends, hurry

    def hyperparameters(self) -> Mapping[str, float]:
        return {"early": self.early, "ends": self.ends, "hurry": self.hurry}

    def act(self, observation: Observation) -> tuple[float, ...]:
        clock, gone, has = observation.values
        # At ten it is one quarter hour's work in, and at a quarter to four the last one's.
        done = ((clock - 36_000) / 900 + 1) / DECISIONS
        curve = done + done * (1 - done) * (self.early + self.ends * (1 - 2 * done))
        wanted = min(1.0, max(0.0, curve + self.hurry * 100 * gone * (1 - done)))
        return (max(round(ORDER * (wanted if done < 1 else 1.0), 6), min(has, 1.0)),)

    def capture(self) -> bytes:
        return json.dumps([self.early, self.ends, self.hurry]).encode()

    @classmethod
    def restore(cls, artifact: bytes) -> Self:
        return cls(*json.loads(artifact))


def environment(
    some: Sequence[tuple[date, tuple[Any, ...]]], *, anywhere: bool = False, **book: Any
) -> EpisodeEnvironment:
    """A day's order, to be tried on any of ``some`` days but the first; or begun at any hour of
    any of them."""

    inputs = book_of(some, **book).inputs(lambda: {})
    first, last = some[0][1][0].timestamp, some[-1][1][-1].timestamp
    return EpisodeEnvironment(EpisodeSpec(
        MarketDataset.of("MAPLE", [each for _, bars in some for each in bars]), inputs.config, IDEA,
        (STOCK.asset_id,), SEES, MAY, (first, last), DECISIONS, WARM,
        starts=None if anywhere else tuple(ten(day) for day, _ in some[1:]),
    ))  # fmt: skip


def shortfall(run: RunState, arrival: float, close: float) -> float:
    """What the order paid beyond the price it arrived at, in hundredths of a per cent of it.

    What was not bought is counted as if it had been at the close.
    """

    whole = ORDER * float(MONEY) / arrival
    paid = got = 0.0
    for _, units, price, cost in bought(run, STOCK):
        got += float(units)
        paid += float(units) * (float(price) - arrival) + float(cost)
    paid += max(0.0, whole - got) * (close - arrival)
    return 10_000 * paid / (whole * arrival)


def tried(env: EpisodeEnvironment, policy: Pace, seed: int) -> tuple[float, float]:
    """One episode: what the account gained, and what the order paid beyond its arrival."""

    went_through("episodes")
    seen = env.reset(seed)
    arrival = float(env.state.pipeline.market_prices[STOCK.asset_id])
    gained, over = D(0), False
    while not over:
        step = env.step(policy.act(seen))
        seen, over, gained = step.observation, step.done, gained + step.reward
    close = float(env.state.pipeline.market_prices[STOCK.asset_id])
    return float(gained), shortfall(env.state, arrival, close)


EVENLY = Pace(0.0, 0.0, 0.0)


def learn(
    env: EpisodeEnvironment, *, by_worth: bool = False, seed: int = 1, rounds: int = 5,
    tries: int = 8, each: int = 7,
) -> Pace:  # fmt: skip
    """The cross-entropy method: tries some paces, and draws the next about the best of them.

    Each is held to an even pace on the same days, so that what the days did is taken out.
    ``by_worth`` scores a pace by what the account gained, and not by what the order cost.
    """

    draw = Draw(3100 + seed)
    middle, wide = [0.0, 0.0, 0.0], [0.8, 0.8, 0.15]

    def score(policy: Pace, day: int) -> float:
        gained, cost = tried(env, policy, day)
        return gained if by_worth else -cost

    for turn in range(rounds):
        seeds = [1000 * seed + each * turn + n for n in range(each)]
        even = sum(score(EVENLY, day) for day in seeds)
        drawn = [middle] + [
            [m + w * draw.normal() for m, w in zip(middle, wide, strict=True)]
            for _ in range(tries - 1)
        ]
        ranked = sorted(drawn, key=lambda one: even - sum(score(Pace(*one), day) for day in seeds))
        best = ranked[:3]
        middle = [sum(one[k] for one in best) / len(best) for k in range(3)]
        wide = [0.7 * w for w in wide]
    return Pace(*(round(value, 4) for value in middle))


#: Forty days to learn from, and twenty that come after.
SEEN, UNSEEN = slice(0, 40), slice(39, 60)


def over(env: EpisodeEnvironment, policy: Pace, count: int = 20) -> dict[str, float]:
    """An order's cost on ``count`` of the days, in hundredths of a per cent, on average: and how
    much of that is not what the same days did to an even pace."""

    costs = [tried(env, policy, seed)[1] for seed in range(count)]
    even = [tried(env, EVENLY, seed)[1] for seed in range(count)]
    return {"cost": round(sum(costs) / count, 1),
            "less than an even pace": round((sum(even) - sum(costs)) / count, 1)}  # fmt: skip


@functools.cache
def learned(*, seed: int = 2, free: bool = False, by_worth: bool = False,
            capped: str | None = None) -> Pace:  # fmt: skip
    env = environment(days()[SEEN], anywhere=by_worth, costs=FREE if free else COSTS, capped=capped)
    return learn(env, by_worth=by_worth, seed=seed)


@E.iteration(
    why="An agent that is paid what its account gains will find out by itself when to buy.",
    changed="Forty days at no cost, each try begun at any quarter hour of any of them, and scored "
    "by what the account was worth at its end.",
    remains="What it was asked was whether to own the share. The order says that it will.",
)
def test_1_paid_by_what_it_is_worth() -> Results:
    pace = learned(free=True, by_worth=True)
    env = environment(days()[SEEN], anywhere=True, costs=FREE)
    return {
        "learned": pace.hyperparameters(),
        "episodes there were to begin": env.episodes,
        "of them that begin at ten": len(days()[SEEN]) - 1,
        "its order, on the days it learned from": over(environment(days()[SEEN], costs=FREE), pace),
    }


@E.iteration(
    why="The order comes at ten and has until the close. What it is judged by is the price at ten.",
    changed="Each try begins at ten o'clock of one of the days, and is scored by what the whole "
    "order cost beyond that price, what was not bought counted at the close.",
    remains="It can buy eighteen million dollars of the share in a quarter of an hour for nothing.",
    found=("V45-F78",),
)
def test_2_from_ten_until_the_close() -> Results:
    pace = learned(free=True)
    env = environment(days()[SEEN], costs=FREE)
    return {
        "learned": pace.hyperparameters(),
        "episodes there were to begin": env.episodes,
        "its order, on the days it learned from": over(env, pace),
    }


@E.iteration(
    why="What the order does to the price is most of what it costs, and it does least when it is "
    "least of what trades.",
    changed="Two cents of spread, a commission, and an impact by the root of the order's share of "
    "each bar; learned again, and held to an even pace, to all at once, and to the curve of what "
    "trades.",
    remains="However much it asks for, it is given.",
)
def test_3_what_it_does_to_the_price() -> Results:
    env = environment(days()[SEEN])
    pace = learned()
    by_hand = {"evenly": EVENLY, "all at once": Pace(30.0, 0.0, 0.0), "with what trades":
               Pace(0.0, 0.9, 0.0), "learned for nothing": learned(free=True)}  # fmt: skip
    return {
        "learned": pace.hyperparameters(),
        "its order, on the days it learned from": over(env, pace),
        "others": {name: over(env, other)["cost"] for name, other in by_hand.items()},
    }


@E.iteration(
    why="Nobody sells an order all that it asks for. What is left is asked for again a quarter of "
    "an hour later, with what was to be bought then.",
    changed="No more than three twentieths of what each bar traded; the pace learned without "
    "that, and one learned with it.",
    remains="What is not bought is counted at the close as if it cost nothing to buy there, and an "
    "agent scored so learns to leave some.",
)
def test_4_no_more_than_three_twentieths() -> Results:
    env = environment(days()[SEEN], capped="0.15")
    told = {}
    for name, pace in (
        ("learned without it", learned()),
        ("learned with it", learned(capped="0.15")),
    ):
        bought_, whole = 0.0, 0.0
        for seed in range(8):
            tried(env, pace, seed)
            fills = bought(env.state, STOCK)
            bought_ += sum(float(units * price) for _, units, price, _ in fills)
            whole += ORDER * float(MONEY)
        told[name] = {**over(env, pace, 12), "of the order that was bought": bought_ / whole,
                      "learned": pace.hyperparameters()}  # fmt: skip
    return told


@E.iteration(
    why="What was learned on forty days is worth what it does on the next twenty. And an agent "
    "that was trained by stepping a run has to do the same in one.",
    changed="Two agents, each from other tries, on the twenty days after; and one, filed as its "
    "bytes and read back, trading a day in a run of its own: the same trades as in the episode, "
    "and through every driver.",
    remains="An agent that changed what others do would have to learn from days it changed.",
)
def test_5_the_next_twenty_days() -> Results:
    env = environment(days()[UNSEEN])
    told = {f"agent {seed}": over(env, learned(seed=seed), 16) for seed in (2, 3)}
    pace = Pace.restore(learned().capture())
    seen = env.reset(5)
    while True:
        step = env.step(pace.act(seen))
        seen = step.observation
        if step.done:
            break
    day = TORONTO.local_datetime(env.first_instant).date()
    place = next(n for n, (each, _) in enumerate(days()) if each == day)
    book = book_of(days()[place : place + 2])
    begun = ten(days()[place + 1][0])
    make = partial(PolicyStrategy, IDEA, pace, (STOCK.asset_id,), SEES, MAY, begun)
    run = play_everywhere(book, make, "bars", "slices")
    episode = [(when, units, price) for when, units, price, _ in bought(env.state, STOCK)]
    assert episode == [(when, units, price) for when, units, price, _ in bought(run, STOCK)]
    return {**told, "trades of the one day, in the episode and in every driver": len(episode)}
