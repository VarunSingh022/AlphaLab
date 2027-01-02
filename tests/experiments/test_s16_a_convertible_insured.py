"""S45-16: own a company's convertible, short its shares, and insure it against its failure."""

from __future__ import annotations

import functools
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import Any

from alphalab.backtesting import (
    CreditEvent,
    DailyAccrual,
    DailyBorrowFee,
    RunSchedule,
    ScheduledBorrowFee,
)
from alphalab.backtesting.contract_payments import credit_default_payments
from alphalab.backtesting.rates_payments import PaymentTime
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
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
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.revision import TermsRevision
from alphalab.options import (
    ExerciseStyle,
    OptionContract,
    OptionType,
    black_scholes_value,
    dividend_yield,
)
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import (
    CreditCurve,
    CreditDefaultSwapTerms,
    DiscountCurve,
    FixedLeg,
    Interpolation,
    LegSchedule,
    Pillar,
    value_credit_default_swap,
)
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    Book,
    D,
    Draw,
    ask,
    at,
    bought,
    cash,
    held,
    hours,
    play,
    play_everywhere,
    quote,
    to_grid,
)

E = Experiment(
    16,
    "Own a company's convertible, short its shares, and insure it against its failure",
    hypothesis="A convertible is sold for its bond and an option on the shares at a third less "
    "movement than the shares have. Short of as many shares as it moves like, its holder buys low "
    "and sells high for as long as it lasts.",
    rationale="A company that needs money sells its convertibles below what they are worth, to "
    "buyers few of whom can be short. What the cheapness pays for is that companies who sell them "
    "fail.",
    markets=("United States",),
    instruments="A three-year convertible of 3%, two shares for each hundred dollars; the shares; "
    "and three years of insurance against the company's failure.",
    data="Simulated by the week for a year and a half: shares that move by 45 percent a year, a "
    "bond priced for 30, and a chance of failure that grows as the shares fall. On one of the "
    "tapes the company fails in its 40th week, and pays 35 cents.",
    conventions=(),
    construction="Ten million dollars of the convertible; as many shares short as it moves like, "
    "by a model of both its parts; insurance for what is left to lose if the company fails that "
    "day.",
    execution="Once a week at the close.",
    risk_and_accounting="Coupons come in and premiums go out. The shares are borrowed from "
    "lenders who ask more as the company sinks. At the end the bond is turned into shares, and "
    "they are given back.",
    limitations="Cheapness is how the bond was priced here. Failure came on one day to "
    "everything; in markets the bond, the shares and the insurance disagree for weeks.",
)

NY = partial(at, "America/New_York")
USNY = hours("XNYS", "America/New_York", ("09:30", "16:00"))
CALENDARS = {"USNY": USNY}
STARTS, WEEKS = date(2025, 1, 6), 78
ENDS = date(2028, 1, 6)
#: A hundred thousand bonds of a hundred dollars, two shares each; what money costs; what is paid
#: when the company fails.
BONDS, SHARES_EACH, MONEY = D(100_000), 2, D(6_000_000)
RATE, RECOVERY, COUPON = 0.04, 0.35, 0.03
IMPLIED = 0.30


def chance(share: float) -> float:
    """How likely the company is to fail in a year."""

    return float(0.05 * (50.0 / share) ** 1.5)


#: The option in a hundred dollars of the bond: two shares at 50.
CALL = OptionContract("FIRM", D(50), NY(ENDS, "16:00"), OptionType.CALL, ExerciseStyle.EUROPEAN, 1)
NONE_PAID = dividend_yield(0.0)


def parts(share: float, years: float, likely: float) -> tuple[float, float]:
    """A bond's two parts as it is sold: what it pays as a bond, and the option on two shares."""

    spread, bond, when = likely * (1 - RECOVERY), 0.0, years
    while when > 1e-9:
        paid = 100 * COUPON / 2 + (100 if when == years else 0)
        bond += paid * math.exp(-(RATE + spread) * when)
        when -= 0.5
    option = black_scholes_value(CALL, share, IMPLIED, RATE, years, carry=NONE_PAID)
    return bond, SHARES_EACH * option


def worth(share: float, years: float, *, steady: bool = False) -> float:
    """What a hundred dollars of it are sold for. ``steady`` leaves its credit where it began."""

    return math.fsum(parts(share, years, chance(50.0) if steady else chance(share)))


def moves_like(share: float, years: float, *, steady: bool) -> float:
    """How many shares a hundred dollars of it moves like, by what a hundredth either way does."""

    step = share / 100
    return (worth(share + step, years, steady=steady)
            - worth(share - step, years, steady=steady)) / (2 * step)  # fmt: skip


# -- what is traded --------------------------------------------------------------

DAYS = tuple(STARTS + timedelta(weeks=n) for n in range(WEEKS + 1))
QUARTERLY = LegSchedule(Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USNY",),
                        False)  # fmt: skip
KEPT = MarginTerms(MarginBasis.VALUE_RATE, D("0.15"), D("0.10"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip


def lenders(shares: tuple[float, ...]) -> BorrowTerms:
    """The shares' lenders: a half percent a year, and a fifth of the chance of failure beyond."""

    return BorrowTerms(
        tuple(BorrowAvailability(NY(day, "08:00"), None, to_grid(0.005 + chance(s) / 5, "0.0001"))
              for day, s in zip(DAYS, shares, strict=True)),
        DayCount.ACT_360,
    )  # fmt: skip


@dataclass(frozen=True)
class Tape:
    """A company's year and a half: its shares each week, and the week it failed, if it did."""

    shares: tuple[float, ...]
    fails: int | None

    def share(self, week: int) -> Decimal:
        gone = self.fails is not None and week >= self.fails
        return D("0.60") if gone else to_grid(self.shares[week])

    def bond(self, week: int, *, steady: bool) -> Decimal:
        if self.fails is not None and week >= self.fails:
            return D(str(RECOVERY * 100))
        years = (ENDS - DAYS[week]).days / 365
        # Coupons are paid on 6 January and 6 July, and are in the price until they are.
        return to_grid(worth(self.shares[week], years, steady=steady))


@functools.cache
def tape(seed: int, moved: float = 0.45, fails: int | None = None) -> Tape:
    draw, share, made = Draw(seed), 50.0, []
    for _ in range(WEEKS + 1):
        made.append(share)
        share *= 1 + draw.normal(moved / 52**0.5)
    return Tape(tuple(made), fails)


SHARE = InstrumentRecord("FIRM", AssetType.EQUITY, "XNYS", "USD", margin=KEPT)
BOND = InstrumentRecord(
    "FIRM-CV-2028", AssetType.BOND, "XOTC", "USD", margin=KEPT,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
    conversion=ConversionTerms((ConversionComponent(SHARE.asset_id, D(SHARES_EACH)),)),
)  # fmt: skip
PREMIUM = D("0.05")
INSURANCE = InstrumentRecord(
    "FIRM-CDS-2028", AssetType.CREDIT_DEFAULT_SWAP, "XOTC", "USD",
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D("0.05"), D("0.04"), purchase_on_margin=True),
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True),
    last_trade_at=NY(ENDS, "17:00"),
    terms=CreditDefaultSwapTerms(
        "USD", STARTS, Tenor.parse("3Y"), "FIRM",
        FixedLeg(D(1), PREMIUM, DayCount.ACT_360, QUARTERLY),
    ),
)  # fmt: skip


@functools.cache
def insured_at(day: date, likely: float) -> Decimal:
    """What a dollar of the insurance is worth to whoever has it, at a yearly chance of failure."""

    def flat(rate: float) -> DiscountCurve:
        pillars = (Pillar(day + timedelta(days=365 * n), math.exp(-rate * n)) for n in range(1, 5))
        return DiscountCurve("USD", "USD", day, DayCount.ACT_365_FIXED, tuple(pillars),
                             Interpolation.LOG_LINEAR_DISCOUNT)  # fmt: skip

    terms = INSURANCE.terms
    assert isinstance(terms, CreditDefaultSwapTerms)
    return D(repr(round(value_credit_default_swap(
        terms, discount=flat(RATE), credit=CreditCurve(flat(likely), RECOVERY),
        calendars=CALENDARS,
    ).value, 6)))  # fmt: skip


def failure(seen: Tape) -> list[CreditEvent]:
    """Determined on the Thursday before its first price as a failed company, and settled then."""

    if seen.fails is None:
        return []
    day = DAYS[seen.fails] - timedelta(days=4)
    return [CreditEvent("FIRM", day, D(str(RECOVERY)), DAYS[seen.fails], NY(day, "18:00"))]


#: Two cents between the prices of a share, half a dollar between those of a bond, a tenth of a
#: percent between those of the insurance; half a cent a share to a broker.
HALF = {SHARE.symbol: D("0.01"), BOND.symbol: D("0.25"), INSURANCE.symbol: D("0.0005")}
DEALT = ExecutionCostModel(
    QuotedHalfSpread(), NoSlippage(), NoImpact(), PerShareCommission(D("0.005")), NoFee(), NoTax()
)


def book_of(seen: Tape, *, steady: bool = False, costs: ExecutionCostModel = FREE,
            lent: bool = False) -> Book:  # fmt: skip
    """``steady`` is a market in which the company's credit never moves."""

    data = []
    for week, day in enumerate(DAYS):
        now = NY(day, "16:00")
        gone = seen.fails is not None and week >= seen.fails
        rows = [(SHARE, seen.share(week)), (BOND, seen.bond(week, steady=steady))]
        if not gone:
            likely = chance(50.0) if steady else round(chance(seen.shares[week]), 6)
            rows.append((INSURANCE, insured_at(day, likely)))
        data += [quote(r, now, p - HALF[r.symbol], p + HALF[r.symbol], 10**8) for r, p in rows]
    # The insurance ends with the company, and nobody knows it until the evening it is determined.
    ends = tuple(TermsRevision(each.at, last_trade_at=NY(each.settled_on, "12:00"))
                 for each in failure(seen))  # fmt: skip
    insurance = replace(INSURANCE, revisions=ends)
    premiums = credit_default_payments(
        insurance, CALENDARS, PaymentTime("America/New_York", time(12)),
        start=NY(STARTS, "00:00"), end=NY(DAYS[-1], "15:00"), events=failure(seen),
    )  # fmt: skip
    alive = len(DAYS) if seen.fails is None else seen.fails
    coupons = [
        ScheduledDistribution(BOND.asset_id, D(str(100 * COUPON / 2)), "USD", NY(day, "12:00"),
                              CashFlowKind.INTEREST, f"coupon {day}")
        for day in (date(2025, 7, 7), date(2026, 1, 6), date(2026, 7, 6)) if day < DAYS[alive - 1]
    ]  # fmt: skip
    fees = [
        DailyBorrowFee(ScheduledBorrowFee(a, b, NY(b, "09:00"), "the shares' lenders"),
                       DailyAccrual("America/New_York", time(18, 0)))
        for a, b in zip(DAYS[:-1:6], [*DAYS[6::6], DAYS[-1]], strict=False) if a < b
    ]  # fmt: skip
    share = SHARE if not lent else replace(SHARE, borrow=lenders(seen.shares))
    return Book(
        [share, BOND, insurance], data, cash=MONEY, timing=FillTiming.SAME_EVENT, costs=costs,
        margin=PerPositionMargin(),
        schedule=RunSchedule.of(
            distributions=[*coupons, *premiums.distributions], settlements=premiums.settlements,
            borrow_fees=fees if lent else (),
        ),
    )  # fmt: skip


class Hedged(KeepsState):
    """Holds the bonds against as many shares short as they move like.

    ``steady`` is a model in which only the shares move, and not what the bond is worth as a bond.
    ``insures`` buys what would be lost if the company failed today. ``turns`` ends by turning the
    bonds into shares, and not by selling them.
    """

    KEEPS = ("gone", "adjusted")

    def __init__(self, *, steady: bool = False, insures: bool = False, turns: bool = False) -> None:
        self.steady, self.insures, self.turns = steady, insures, turns
        self.gone = False
        self.adjusted = 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        """At the week's last quote: the insurance's, or the bond's once there is none to sell."""

        now, asset = event.quote.timestamp, event.quote.asset_id
        price, units = context.market.price, context.holdings.quantity
        share = price(SHARE.asset_id)
        failed = share is not None and share < 1
        if asset != (BOND if failed else INSURANCE).asset_id or self.gone:
            return ()
        week = DAYS.index(USNY.local_datetime(now).date())
        bonds, short = units(BOND.asset_id), units(SHARE.asset_id)
        if failed or week == WEEKS:
            self.gone = True
            left = [(BOND, -bonds), (SHARE, -short)]
            left += [] if failed else [(INSURANCE, -units(INSURANCE.asset_id))]
            return [ask(record, size, now) for record, size in left if size]
        asked = [] if week else [ask(BOND, BONDS, now)]
        if self.turns and week == WEEKS - 1:
            # Two shares for each bond, delivered against the short; what is over is sold next week.
            return (ask(BOND, bonds, now, kind=IntentKind.CONVERT),)
        if not bonds and week:
            return ()
        years = (ENDS - DAYS[week]).days / 365
        like = float(BONDS) * moves_like(float(share), years, steady=self.steady)
        wanted = -D(round(like / 100) * 100)
        if abs(wanted - short) >= 1000:
            self.adjusted += 1
            asked.append(ask(SHARE, wanted - short, now))
        if self.insures:
            lost = BONDS * (price(BOND.asset_id) - D(str(100 * RECOVERY))) + wanted * (
                share - D("0.6")
            )
            sum_ = D(round(float(lost) / (1 - RECOVERY) / 100_000) * 100_000)
            insured = units(INSURANCE.asset_id)
            if abs(max(sum_, D(0)) - insured) > max(insured, D(1)) / 10:
                asked.append(ask(INSURANCE, max(sum_, D(0)) - insured, now))
        return asked


def leg_by_leg(run: RunState) -> dict[str, float]:
    """What each thing paid in and out, from every entry of the ledger that names it."""

    names = {r.asset_id: r.symbol for r in (SHARE, BOND, INSURANCE)}
    made = dict.fromkeys(names.values(), D(0))
    for entry in run.pipeline.portfolio.ledger.transactions:
        if entry.asset_id not in names:
            continue
        kind = entry.type.name
        if kind in ("BUY", "SELL"):
            made[names[entry.asset_id]] -= entry.quantity * entry.price + entry.commission
        else:
            made[names[entry.asset_id]] += entry.quantity
    return {name: float(each) for name, each in made.items()}


def weekly(run: RunState) -> float:
    """How much the account moves in a week, give or take, by its own marks."""

    points = {USNY.local_datetime(p.timestamp).date(): float(p.total_equity)
              for p in run.pipeline.portfolio_snapshots}  # fmt: skip
    values = [points[day] for day in DAYS]
    steps = [b - a for a, b in pairwise(values)]
    mean = math.fsum(steps) / len(steps)
    return math.sqrt(math.fsum((s - mean) ** 2 for s in steps) / (len(steps) - 1))


def told(run: RunState) -> dict[str, Any]:
    made = leg_by_leg(run)
    assert abs(math.fsum(made.values()) - float(cash(run) - MONEY)) < 0.05
    assert not run.pipeline.portfolio.positions
    return {
        "earned by the bonds, dollars": made[BOND.symbol],
        "earned by the short, dollars": made[SHARE.symbol],
        "earned by the insurance, dollars": made[INSURANCE.symbol],
        "earned, dollars": float(cash(run) - MONEY),
        "a week's give or take, dollars": weekly(run),
    }


QUIET, FAILS, RISES = tape(1616), tape(1621, fails=40), tape(1631)


@E.iteration(
    why="A bond sold for the option in it at 30 percent, on shares that move by 45. Is the "
    "difference there to be had?",
    changed="Ten million dollars of it against the shares it moves like, set right once a week, "
    "in a market where the company's credit never changes.",
    remains="A company whose shares halve is not as good for its debts as it was.",
)
def test_1_the_option_alone() -> Results:
    run = play(book_of(QUIET, steady=True), partial(Hedged, steady=True), "quotes")
    return {"the shares then and at the end": [QUIET.share(0), QUIET.share(WEEKS)], **told(run)}


@E.iteration(
    why="As the shares fell the bond fell with them twice: once as an option, and again as a "
    "debt. Iteration 1 hedged the first.",
    changed="A chance of failure that grows as the shares fall, in the bond's price; and a hedge "
    "that asks what the whole of the bond does when they move, beside one that asks the option "
    "alone.",
    remains="No company failed. On the day one does, the bond does not move along a curve.",
)
def test_2_a_debt_as_well_as_an_option() -> Results:
    option, whole = (
        told(play(book_of(QUIET), partial(Hedged, steady=steady), "quotes"))
        for steady in (True, False)
    )
    move = "a week's give or take, dollars"
    assert whole[move] < option[move]
    years = (ENDS - DAYS[0]).days / 365
    return {
        "moves like this many shares a bond, as an option and as a whole": [
            moves_like(50.0, years, steady=True), moves_like(50.0, years, steady=False)
        ],
        "hedged as an option": option,
        "hedged as a whole": whole,
    }  # fmt: skip


@E.iteration(
    why="What the buyers of convertibles are paid for is the day the company fails. The bond "
    "falls to 35, and the short gains only what the shares had left.",
    changed="A tape on which it fails, in its fortieth week, and insurance each week for what "
    "would be lost that day; the same without it.",
    remains="Nobody has asked for the shares back, and no dealer has been paid.",
    found=("V45-F61",),
)
def test_3_the_day_it_fails() -> Results:
    bare, insured = (
        play(book_of(FAILS), partial(Hedged, insures=insures), "quotes")
        for insures in (False, True)
    )
    # The insurance by hand: what it cost to hold and to change, and sixty-five cents at the end.
    changes = bought(insured, INSURANCE)
    assert FAILS.fails is not None
    standing, day = sum((q for _, q, _, _ in changes), D(0)), DAYS[FAILS.fails]
    paid = [e for e in insured.pipeline.portfolio.ledger.transactions
            if e.asset_id == INSURANCE.asset_id and e.type.name == "SELL"
            and USNY.local_datetime(e.timestamp).date() == day]  # fmt: skip
    assert [(e.price, -e.quantity) for e in paid] == [(D("0.65"), standing)]
    before, after = (
        {USNY.local_datetime(p.timestamp).date(): float(p.total_equity)
         for p in run.pipeline.portfolio_snapshots}
        for run in (bare, insured)
    )  # fmt: skip
    eve = DAYS[FAILS.fails - 1]
    return {
        "the shares the week before it failed": FAILS.share(FAILS.fails - 1),
        "insured for, dollars": -paid[0].quantity,
        "lost that week without insurance, dollars": before[day] - before[eve],
        "lost that week with it, dollars": after[day] - after[eve],
        "earned without insurance, dollars": told(bare)["earned, dollars"],
        "earned with it, dollars": told(insured)["earned, dollars"],
    }


@E.iteration(
    why="Seventy changes of a short cost seventy spreads, and lenders ask more as a company "
    "sinks. And need a bond be sold, at a dealer's price, that can be turned into the shares that "
    "are owed?",
    changed="A dealer's prices on all three, a broker, and the lenders' fee as it was each week; "
    "and a tape on which the shares rise, ended by selling the bonds and by turning them into the "
    "shares that are owed.",
    remains="Three tapes, drawn alike. And a bond with a year and a half to go is worth more than "
    "its shares: turning it gives up what its option still had.",
)
def test_4_what_the_lenders_ask() -> Results:
    found = {}
    for name, seen in (("shares that sank", QUIET), ("shares that rose", RISES)):
        free, dealt = (
            play(book_of(seen, costs=costs, lent=lent), partial(Hedged, insures=True), "quotes")
            for costs, lent in ((FREE, False), (DEALT, True))
        )
        owed = (e for e in dealt.pipeline.portfolio.ledger.transactions
                if e.type.name not in ("BUY", "SELL") and e.asset_id == SHARE.asset_id)  # fmt: skip
        fee = -sum((e.quantity for e in owed), D(0))
        found[name] = {
            "earned for nothing, dollars": float(cash(free) - MONEY),
            "earned after spreads, brokers and lenders, dollars": float(cash(dealt) - MONEY),
            "of it, the lenders' fee, dollars": float(fee),
        }
    sold, turned = (
        play(book_of(RISES, costs=DEALT, lent=True), partial(Hedged, insures=True, turns=turns),
             "quotes")
        for turns in (False, True)
    )  # fmt: skip
    assert held(turned, BOND) == 0 and held(turned, SHARE) == 0
    return {
        **found,
        "the shares that rose, at the end": RISES.share(WEEKS),
        "earned more by turning the bonds into shares than by selling them, dollars": float(
            cash(turned) - cash(sold)
        ),
    }


@E.iteration(
    why="The shares moved by 45 percent because they were told to. How much less may they move "
    "before the cheapness is used up, and does the run that held the failed company go on when it "
    "is stopped the week after?",
    changed="Shares that move by 30, 45 and 60 percent a year, two tapes of each, after every "
    "cost; and the failure through every driver.",
    remains="A bond as cheap as this one, for as long, is the rarest part of it.",
)
def test_5_how_much_the_shares_must_move() -> Results:
    swept = {}
    for moved in (0.30, 0.45, 0.60):
        made = [
            float(cash(play(book_of(tape(seed, moved), costs=DEALT, lent=True),
                            partial(Hedged, insures=True), "quotes")) - MONEY)
            for seed in (1641, 1642)
        ]  # fmt: skip
        swept[f"{moved:.0%}"] = made
    play_everywhere(book_of(FAILS, costs=DEALT, lent=True), partial(Hedged, insures=True), "quotes")
    return {"earned on two tapes by how much the shares moved a year, dollars": swept}
