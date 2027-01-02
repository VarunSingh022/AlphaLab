"""S45-17: own a share that borrowers pay eight percent for, and pay its return away for five."""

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
    DailyInterest,
    PublishedPrice,
    ReferenceDividend,
    RunSchedule,
)
from alphalab.backtesting.contract_payments import (
    securities_loan_payments,
    total_return_payments,
)
from alphalab.backtesting.rates_payments import PaymentTime
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import CashFlowKind
from alphalab.rates import (
    FixedLeg,
    LegSchedule,
    LoanRevaluation,
    SecuritiesLoanTerms,
    TotalReturnReset,
    TotalReturnSwapTerms,
)
from alphalab.risk.events import MarginCall
from alphalab.runtime import JudgedAt
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    NIGHT,
    Book,
    D,
    Draw,
    ask,
    at,
    bought,
    cash,
    hours,
    overnight_interest,
    play,
    play_everywhere,
    quote,
    sessions,
    to_grid,
)

E = Experiment(
    17,
    "Own a share that borrowers pay eight percent for, and pay its return away for five",
    hypothesis="Whoever lends a share is paid what borrowers pay today. Whoever swaps its return "
    "away pays what a dealer set a while ago. Where the two are apart, a share is owned, lent and "
    "swapped for the difference, whatever it does.",
    rationale="The lending desk and the swap desk are two desks. One is called every morning by "
    "people who are short, and the other once a quarter.",
    markets=("United States",),
    instruments="A share, a total return swap on it with four resets, and a loan of it every "
    "month.",
    data="Simulated: the share by the day for a year, its four dividends, and what borrowers pay. "
    "Recorded: the middle of the Federal Reserve's range, 2025.",
    conventions=(),
    construction="A hundred thousand shares, all of them lent, and the return of as many paid "
    "away.",
    execution="Once, at the first close; and the shares sold at the last.",
    risk_and_accounting="The shares are bought with the lender's money and the borrower's pay, "
    "and nothing of it is the share's price. Three agreements mark the same share on different "
    "days.",
    limitations="The two rates are typed. A lender who reinvests cash collateral takes a risk "
    "that is not here, and a borrower who fails has the shares.",
)

NY = partial(at, "America/New_York")
USNY = hours("XNYS", "America/New_York", ("09:30", "16:00"))
CALENDARS = {"USNY": USNY}
DAYS = tuple(sessions(USNY, "2025-01-06", 262))
START, UNITS, MONEY = DAYS[0], D(100_000), D(2_000_000)
PAID = PaymentTime("America/New_York", time(17))
#: What borrowers pay for the share a year, and what the dealer's swap comes to: he pays one
#: percent less than nothing on its value, where money is worth four.
FEE, FUNDING = D("0.08"), D("-0.01")
DIVIDEND = D("0.40")
MODIFIED = BusinessDayConvention.MODIFIED_FOLLOWING
QUARTERLY = LegSchedule(Tenor.parse("3M"), MODIFIED, ("USNY",), False)
SIGNED = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True)
SHARE = InstrumentRecord(
    "DEAR", AssetType.EQUITY, "XNYS", "USD",
    margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.15"), D("0.10"), purchase_on_margin=True),
)  # fmt: skip


@functools.cache
def path(seed: int = 1717, drift: float = 0.0016) -> dict[date, Decimal]:
    """The share's close each day, from 60."""

    draw, price, made = Draw(seed), 60.0, {}
    for day in DAYS:
        made[day] = to_grid(price)
        price *= 1 + drift + draw.normal(0.022)
    return made


def months() -> list[tuple[date, date]]:
    """Each month's loan: the first session of one month to that of the next."""

    firsts = [DAYS[0], *(b for a, b in pairwise(DAYS) if a.month != b.month)]
    return [(a, b) for a, b in pairwise(firsts) if b <= DAYS[-1]]


def swap_of(seed: int, reset: TotalReturnReset) -> InstrumentRecord:
    """A year of the share's return, four times settled, for the dealer's rate on its value."""

    leg = FixedLeg(path(seed)[START], FUNDING, DayCount.ACT_360, QUARTERLY)
    return InstrumentRecord(
        f"DEAR-TRS-{reset.name}", AssetType.TOTAL_RETURN_SWAP, "XOTC", "USD", economics=SIGNED,
        last_trade_at=NY(DAYS[-1], "17:00"),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(6), D(5), purchase_on_margin=True,
                           sale_on_margin=True),
        terms=TotalReturnSwapTerms("USD", START, Tenor.parse("1Y"), SHARE.asset_id, D(1), leg,
                                   reset),
    )  # fmt: skip


@dataclass(frozen=True)
class Loan:
    """A month's loan of one share at what borrowers pay as it begins."""

    record: InstrumentRecord
    begins: date
    ends: date


def loans_of(seed: int, *, marked: bool, until: int = 12, then: str = "0") -> tuple[Loan, ...]:
    """Twelve of them. ``marked`` counts the fee on each day's price and not on the first month's.

    From the month ``until`` borrowers pay ``then``.
    """

    made = []
    for place, (begins, ends) in enumerate(months()):
        fee = FEE if place < until else D(then)
        terms = SecuritiesLoanTerms(
            "USD", SHARE.asset_id, D(1), None if marked else path(seed)[START], fee,
            DayCount.ACT_360, begins, ends, None, "United States Treasury bills",
            LoanRevaluation(D("1.02"), 1, ("USNY",)) if marked else None,
        )  # fmt: skip
        record = InstrumentRecord(
            f"DEAR-LOAN-{begins:%y%m}", AssetType.SECURITIES_LOAN, "XOTC", "USD", terms=terms,
            economics=SIGNED, last_trade_at=NY(ends, "17:00"),
        )  # fmt: skip
        made.append(Loan(record, begins, ends))
    return tuple(made)


class Lends(KeepsState):
    """Buys the share, pays its return away, and lends it again each month to whoever asks.

    ``leaves`` sells the share and ends the swap at the close of the month in which borrowers stop
    paying enough to cover it.
    """

    KEEPS = ("gone",)

    def __init__(self, swap: InstrumentRecord, loans: tuple[Loan, ...], *,
                 leaves: bool = False) -> None:  # fmt: skip
        self.swap, self.loans, self.leaves = swap, loans, leaves
        self.gone = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        """The swap's is each day's last quote."""

        if event.quote.asset_id != self.swap.asset_id or self.gone:
            return ()
        now = event.quote.timestamp
        day = USNY.local_datetime(now).date()
        if day == START:
            return [ask(SHARE, UNITS, now), ask(self.swap, -UNITS, now),
                    ask(self.loans[0].record, UNITS, now)]  # fmt: skip
        held = context.holdings.quantity(SHARE.asset_id)
        if day == DAYS[-1]:
            self.gone = True
            return (ask(SHARE, -held, now),)
        for loan in self.loans[1:]:
            if loan.begins == day:
                terms = loan.record.terms
                assert isinstance(terms, SecuritiesLoanTerms)
                if self.leaves and terms.fee < -FUNDING + D("0.04"):
                    self.gone = True
                    return [ask(SHARE, -held, now), ask(self.swap, UNITS, now)]
                return (ask(loan.record, UNITS, now),)
        return ()


#: The quarter days the share goes ex a dividend, known a month before.
EX = tuple(day for day in DAYS if day in {date(2025, 2, 14), date(2025, 5, 15), date(2025, 8, 15),
                                          date(2025, 11, 14)})  # fmt: skip


def interest() -> list[DailyInterest]:
    """What is owed costs half a percent over the Federal Reserve's middle; what is held earns a
    quarter less. Paid each month."""

    return overnight_interest(
        "USD", [*months(), (months()[-1][1], DAYS[-1])], NIGHT, partial(NY, clock="08:00"),
        over="0.005", under="0.0025",
    )  # fmt: skip


def funded_on(swap: InstrumentRecord, day: date, seed: int) -> tuple[date, Decimal]:
    """The day the swap's period began, and what its funding is counted on."""

    starts = [START, date(2025, 4, 7), date(2025, 7, 7), date(2025, 10, 6)]
    begun = [each for each in starts if each <= day][-1]
    terms = swap.terms
    assert isinstance(terms, TotalReturnSwapTerms)
    fixed = begun == START or terms.reset is TotalReturnReset.NONE
    return begun, path(seed)[START if fixed else begun]


def book_of(swap: InstrumentRecord, loans: tuple[Loan, ...], seed: int = 1717, *,
            owed: bool = True) -> Book:  # fmt: skip
    closes = path(seed)
    data = []
    for day in DAYS:
        now = NY(day, "16:00")
        begun, notional = funded_on(swap, day, seed)
        accrued = notional * FUNDING * (day - begun).days / 360
        paid_since = sum((DIVIDEND for ex in EX if begun < ex <= day), D(0))
        worth = (closes[day] - closes[begun] + paid_since - accrued).quantize(D("0.000001"))
        data.append(quote(SHARE, now, closes[day], closes[day], 10**9))
        data += [quote(loan.record, now, D(0), D(0), 10**9) for loan in loans if loan.begins == day]
        data.append(quote(swap, now, worth, worth, 10**9))
    # A loan is counted each day on the close before, and the first day's is a Friday's.
    eve = START - timedelta(days=3)
    prices = [PublishedPrice(SHARE.asset_id, day, closes.get(day, closes[START]), NY(day, "16:05"))
              for day in (eve, *DAYS)]  # fmt: skip
    start, end = NY(START, "00:00"), NY(DAYS[-1], "15:00")
    placed = [total_return_payments(
        swap, CALENDARS, PAID, start=start, end=NY(DAYS[-1], "18:00"), prices=prices,
        dividends=[ReferenceDividend(SHARE.asset_id, ex, DIVIDEND, NY(ex, "08:00")) for ex in EX],
    )]  # fmt: skip
    placed += [securities_loan_payments(loan.record, CALENDARS, PAID, start=start, end=end,
                                        prices=prices) for loan in loans]  # fmt: skip
    dividends = [
        ScheduledDistribution(SHARE.asset_id, DIVIDEND, "USD", NY(ex, "09:30"),
                              CashFlowKind.DIVIDEND, f"dividend {ex}")
        for ex in EX
    ]  # fmt: skip
    data.append(quote(SHARE, NY(DAYS[-1] + timedelta(days=1), "16:00"), closes[DAYS[-1]],
                      closes[DAYS[-1]], 10**9))  # fmt: skip
    return Book(
        [SHARE, swap, *(loan.record for loan in loans)], data, cash=MONEY,
        timing=FillTiming.SAME_EVENT, margin=PerPositionMargin(),
        schedule=RunSchedule.of(
            distributions=[*dividends, *(d for each in placed for d in each.distributions)],
            settlements=[s for each in placed for s in each.settlements],
            interest=interest() if owed else (),
        ),
    )  # fmt: skip


def by_name(run: RunState, swap: InstrumentRecord) -> dict[str, float]:
    """What each agreement paid, from every entry of the ledger that names it."""

    made = {"the share": D(0), "the swap": D(0), "borrowers": D(0), "money": D(0)}
    for entry in run.pipeline.portfolio.ledger.transactions:
        kind = entry.type.name
        name = ("the share" if entry.asset_id == SHARE.asset_id
                else "the swap" if entry.asset_id == swap.asset_id
                else "money" if entry.asset_id == "CASH" else "borrowers")  # fmt: skip
        if kind in ("BUY", "SELL"):
            made[name] -= entry.quantity * entry.price + entry.commission
        elif kind not in ("DEPOSIT", "ACCRUAL"):
            made[name] += entry.quantity
    assert abs(sum(made.values(), D(0)) - (cash(run) - MONEY)) < D("0.01")
    return {name: float(each) for name, each in made.items()}


def played(
    seed: int = 1717, *, marked: bool = True, reset: TotalReturnReset = TotalReturnReset.FUNDING,
    until: int = 12, leaves: bool = False, judged_at: JudgedAt = JudgedAt.WHOLE_INSTANT,
) -> tuple[RunState, dict[str, float]]:  # fmt: skip
    swap, loans = swap_of(seed, reset), loans_of(seed, marked=marked, until=until, then="0.005")
    book = replace(book_of(swap, loans, seed), judged_at=judged_at)
    run = play(book, partial(Lends, swap, loans, leaves=leaves), "quotes")
    assert not run.pipeline.portfolio.positions
    return run, by_name(run, swap)


def told(made: dict[str, float]) -> dict[str, float]:
    return {
        "the share and the swap, dollars": made["the share"] + made["the swap"],
        "paid by borrowers, dollars": made["borrowers"],
        "paid for money, dollars": made["money"],
        "earned, dollars": math.fsum(made.values()),
    }


@E.iteration(
    why="Eight percent from borrowers, and the swap costs five against what money does. Three "
    "percent of six million dollars is a hundred and eighty thousand a year.",
    changed="The share owned, its return swapped, and a loan of it each month, every rate on what "
    "the share was worth on the first day.",
    remains="The share went up, the money it takes went up with it, and the eight percent stayed "
    "on January's price.",
)
def test_1_three_percent_of_six_million() -> Results:
    _, made = played(marked=False, reset=TotalReturnReset.NONE)
    closes = path()
    return {
        "the share then and a year on": [closes[DAYS[0]], closes[DAYS[-1]]],
        "three percent for a year, dollars": 0.03 * float(closes[START] * UNITS) * 365 / 360,
        **told(made),
    }


@E.iteration(
    why="Nobody lends a share at eight percent of what it was. The fee is counted each morning on "
    "the evening before, and the swap's on each quarter's first day.",
    changed="Each loan marked every day to 102 percent of the share's last close, and the swap's "
    "funding set again each quarter to what the share is worth.",
    remains="Three counts of one share, on three sets of days. Do they pay what they should?",
)
def test_2_counted_on_what_it_is_worth_today() -> Results:
    _, fixed = played(marked=False, reset=TotalReturnReset.NONE)
    _, made = played()
    assert made["borrowers"] > fixed["borrowers"]
    closes = path()
    mean = float(sum((closes[day] for day in DAYS), D(0)) / len(DAYS) * UNITS)
    return {
        "worth of the shares over the year, dollars": mean,
        **told(made),
        "the same, a part of it": math.fsum(made.values()) / mean,
    }


@E.iteration(
    why="Twelve bills, four settlements and four dividends cross in the same account, and the "
    "share's own price is in the largest of them twice.",
    changed="Every bill and settlement worked out again by hand from the closes: a fee a day on "
    "the close before, weekends on Friday's; a return and its dividends for each quarter, less "
    "the dealer's rate on its first close.",
    remains="Borrowers paid for all twelve months. They are short, and may stop at any time.",
)
def test_3_twelve_bills_and_four_settlements() -> Results:
    swap, loans, closes = (
        swap_of(1717, TotalReturnReset.FUNDING),
        loans_of(1717, marked=True),
        path(),
    )
    run = play(book_of(swap, loans), partial(Lends, swap, loans), "quotes")

    def before(day: date) -> Decimal:
        """The close a day's fee is counted on: that of the open day before its own."""

        place = max(n for n, each in enumerate(DAYS) if each <= day)
        return closes[DAYS[place - 1]] if place else closes[START]

    fees = {}
    for loan in loans:
        weighed = sum((before(loan.begins + timedelta(days=n))
                       for n in range((loan.ends - loan.begins).days)), D(0))  # fmt: skip
        fees[loan.record.asset_id] = UNITS * FEE * D("1.02") * weighed / 360
    returns, ends = {}, [START, date(2025, 4, 7), date(2025, 7, 7), date(2025, 10, 6), DAYS[-1]]
    for begun, ended in pairwise(ends):
        paid = sum((DIVIDEND for ex in EX if begun < ex <= ended), D(0))
        owed = closes[begun] * FUNDING * (ended - begun).days / 360
        returns[ended] = -UNITS * (closes[ended] - closes[begun] + paid - owed)
    counted, largest = 0, D(0)
    for entry in run.pipeline.portfolio.ledger.transactions:
        if entry.type.name in ("BUY", "SELL", "DEPOSIT", "ACCRUAL"):
            continue
        if entry.asset_id in fees:
            by_hand = fees[entry.asset_id]
        elif entry.asset_id == swap.asset_id:
            by_hand = returns[USNY.local_datetime(entry.timestamp).date()]
        else:
            continue
        assert abs(entry.quantity - by_hand) < D("0.01"), (entry, by_hand)
        counted, largest = counted + 1, max(largest, abs(by_hand))
    assert counted == len(loans) + 4
    dividends = [e.quantity for e in run.pipeline.portfolio.ledger.transactions
                 if e.type.name == "DIVIDEND"]  # fmt: skip
    return {
        "bills and settlements": counted,
        "largest of them, dollars": float(largest),
        "dividends had from the share, and paid away by the swap, dollars": [
            sum(dividends, D(0)), DIVIDEND * len(EX) * UNITS
        ],
        "earned, dollars": told(by_name(run, swap))["earned, dollars"],
    }  # fmt: skip


@E.iteration(
    why="Borrowers paid eight percent because they were sure. Once the news is out they buy the "
    "share back, and the next month nobody pays more than half a percent for it. The swap runs to "
    "January.",
    changed="Borrowers who leave after the fifth month; one holder who stays to the end, and one "
    "who sells the share and ends the swap at what it is worth on the day they do.",
    remains="One month, and one path.",
)
def test_4_when_the_borrowers_leave() -> Results:
    _, stays = played(until=5)
    _, leaves = played(until=5, leaves=True)
    _, year = played()
    return {
        "borrowers all year, dollars": told(year)["earned, dollars"],
        "borrowers for five months, staying, dollars": told(stays)["earned, dollars"],
        "borrowers for five months, leaving with them, dollars": told(leaves)["earned, dollars"],
    }


@E.iteration(
    why="How long must they stay for whoever stays to earn anything, and does it matter what the "
    "share does?",
    changed="Borrowers who leave after two, five and nine months, on a share that rises and on "
    "one that falls; a share that all but doubles in a quarter; and every driver, stopped in the "
    "summer with a loan, a swap and a dividend open.",
    remains="What a lender earns is for what nobody wants to sell him a promise of: that they "
    "stay. This iteration first said that the last share's rise was called for margin. It was not: "
    "the run read the account between the day's two records, which is V45-F68 and was not yet "
    "known to be.",
    found=("V45-F68",),
)
def test_5_how_long_they_must_stay() -> Results:
    swept = {}
    for name, seed in (("a share that rose", 1717), ("a share that fell", FELL)):
        swept[name] = {
            f"{until} months": told(played(seed, until=until)[1])["earned, dollars"]
            for until in (2, 5, 9)
        }
    swap = swap_of(1717, TotalReturnReset.FUNDING)
    loans = loans_of(1717, marked=True, until=5, then="0.005")
    play_everywhere(book_of(swap, loans), partial(Lends, swap, loans, leaves=True), "quotes")
    # A day's share and its swap are two records. Read after the first of them, a rise of the one
    # is not yet a fall of the other, and the account was called for what it had not lost.
    doubled: dict[str, object] = {}
    for when, judged_at in (("after each record", JudgedAt.EACH_RECORD),
                            ("once the day's are both in", JudgedAt.WHOLE_INSTANT)):  # fmt: skip
        run, made = played(DOUBLED, judged_at=judged_at)
        calls = [e for e in run.pipeline.risk.events if isinstance(e, MarginCall)]
        sold = -sum((q for stamp, q, _, _ in bought(run, SHARE)
                     if q < 0 and stamp < NY(DAYS[-1], "00:00")), D(0))  # fmt: skip
        assert bool(calls) is bool(sold) is (judged_at is JudgedAt.EACH_RECORD)
        doubled[f"judged {when}"] = {
            "times called for margin": len(calls), "shares sold to meet it": sold,
            "earned, dollars": told(made)["earned, dollars"],
        }  # fmt: skip
    return {
        "earned by staying, by how long borrowers did, dollars": swept,
        "the share that fell, at the end": path(FELL)[DAYS[-1]],
        "the share that rose most, at its highest": max(path(DOUBLED).values()),
        "on the share that rose most": doubled,
    }


#: Paths on which the share ends a fifth lower, and two thirds higher by way of more.
FELL, DOUBLED = 1719, 1721
