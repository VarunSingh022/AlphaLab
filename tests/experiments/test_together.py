"""Strategies in one account: what the thirty-five did not ask each by itself.

Each scenario puts strategies of different kinds into one account, where one thing touches all of
them at once, and works out by hand what each of them and the account come to.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledExchange, ScheduledExpiry
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming, SharedLiquidityCap
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.terms import (
    AutomaticExercise,
    Deliverable,
    OptionTerms,
    TermsAdjustment,
)
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange, OptionExpiry
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import ExposureLimit
from alphalab.runtime.run import RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import StrategyProtocol
from tests.experiments.experiment import Results, Together
from tests.experiments.lab import (
    WIDE,
    Book,
    D,
    bar,
    every_driver,
    instance,
    points,
    quote,
    share,
)

DAY = 86_400.0


class Plans(KeepsState):
    """Asks for what its plan says of each day, at the last price of the day."""

    KEEPS = ("day",)

    def __init__(self, name: str, last: str, plan: Mapping[int, tuple[Intent, ...]]) -> None:
        self.name, self.last, self.plan, self.day = name, last, plan, 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != self.last:
            return ()
        self.day += 1
        return [
            replace(each, strategy_id=self.name, timestamp=event.quote.timestamp)
            for each in self.plan.get(self.day, ())
        ]


def _trade(record: InstrumentRecord, units: int) -> Intent:
    return Intent("", record.asset_id, D(units))


def _made(run: RunState) -> dict[str, Decimal]:
    """What each strategy made, which comes to what the account has."""

    results = RunEngine.strategy_results(run)
    assert results is not None
    made = {each.strategy_id: each.made or D(0) for each in results}
    account = points(run)[-1].total_equity - run.config.pipeline.starting_cash
    assert abs(sum(made.values(), D(0)) - account) < D("0.01")
    return made


def _holds(run: RunState, *records: InstrumentRecord) -> dict[str, dict[str, int]]:
    """What each strategy holds of each, by name."""

    return {
        record.symbol: {
            name: round(units)
            for name, units in AllocationEngine.shares_of(run.pipeline.allocation, record.asset_id)
            if round(units)
        }
        for record in records
    }


# --------------------------------------------------------------------------- #
# A takeover of what three strategies hold
# --------------------------------------------------------------------------- #

LENT = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), purchase_on_margin=True,
                   sale_on_margin=True)  # fmt: skip
TAKEN, ENDS = 4 * DAY, 7 * DAY
ACME, NEWCO = share("ACME", margin=LENT), share("NEWCO", margin=LENT)
#: A thousand of face, quoted by the bond, and twenty shares; ten of NEWCO and 400 from the day.
BOND = InstrumentRecord(
    "ACME-CB", AssetType.BOND, "XNYS", "USD", margin=LENT,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
    conversion=ConversionTerms((ConversionComponent(ACME.asset_id, D(20)),)),
    revisions=(TermsRevision(TAKEN, conversion=ConversionTerms(
        (ConversionComponent(NEWCO.asset_id, D(10)),), cash_per_unit=D(400), cash_currency="USD"
    )),),
)  # fmt: skip
CALL = InstrumentRecord(
    "ACME-C50", AssetType.OPTION, "XCBO", "USD",
    economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM), last_trade_at=ENDS,
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(1500), D(1200), sale_on_margin=True),
    terms=OptionTerms(
        option_type=OptionType.CALL, strike=D(50), exercise_style=ExerciseStyle.EUROPEAN,
        settlement=SettlementStyle.PHYSICAL, deliverable=Deliverable(ACME.asset_id, D(100)),
        expires_at=ENDS, automatic_exercise=AutomaticExercise(D(0)),
        adjustments=(TermsAdjustment(TAKEN, D(50), Deliverable(NEWCO.asset_id, D(50)),
                                     cash_per_contract=D(2000), reason="the merger"),),
    ),
)  # fmt: skip
#: Half a share of NEWCO and twenty dollars for each.
OFFER = HoldingExchange(
    ACME.asset_id, (ExchangeLeg(NEWCO.asset_id, D("0.5"), D("0.64")),), D(20), "USD",
    reference="merger",
)  # fmt: skip

TAKEOVER = Together(
    1,
    "A takeover of what three strategies hold",
    strategies=("one that buys what is bid for and sells the bidder",
                "one that owns a convertible and is short its share",
                "one that owns the share and has sold calls on it"),
    shares="One company, held long by two and short by one, and the margin all three stand on.",
    question="At one instant the share becomes half of another and twenty dollars, the bond "
    "converts into that, and the calls deliver it. Does each strategy have what it would have "
    "had alone, and is the account the sum of them?",
    data="Stated: seven days of four prices.",
    limitations="The offer is taken by everyone and is not raised.",
)  # fmt: skip


def _takeover() -> Book:
    #: ACME, NEWCO, the bond and the call, each day. ACME is no more from the fourth on.
    days = (
        ("52", "70", "1080", "4.00"), ("53", "70", "1095", "4.60"), ("54.5", "70", "1110", "5.20"),
        (None, "71", "1115", "5.60"), (None, "72", "1125", "6.00"), (None, "72", "1125", "6.00"),
        (None, "72", "1125", None), (None, "73", "1135", None),
    )  # fmt: skip
    data = [
        quote(record, n * DAY + 3600, D(price), D(price))
        for n, prices in enumerate(days, 1)
        for record, price in zip((ACME, NEWCO, BOND, CALL), prices, strict=True)
        if price is not None
    ]
    return Book(
        [ACME, NEWCO, BOND, CALL], data, cash=D(200_000),
        margin=PerPositionMargin(), pipeline={"keep_results": True},
        schedule=RunSchedule.of(
            exchanges=[ScheduledExchange(OFFER, TAKEN)],
            expiries=[ScheduledExpiry(OptionExpiry(CALL.asset_id, None), ENDS)],
        ),
    )  # fmt: skip


def _takes() -> dict[str, Plans]:
    last = CALL.asset_id
    return {
        "ARB": Plans("ARB", last, {1: (_trade(ACME, 1000), _trade(NEWCO, -500))}),
        "HEDGES": Plans("HEDGES", last, {
            1: (_trade(BOND, 50), _trade(ACME, -800)),
            5: (Intent("", BOND.asset_id, D(50), kind=IntentKind.CONVERT),),
        }),
        "WRITES": Plans("WRITES", last, {1: (_trade(ACME, 200), _trade(CALL, -4))}),
    }  # fmt: skip


def _one(name: str, plan: Plans) -> dict[str, StrategyProtocol]:
    """One of the strategies by itself, and afresh."""

    return {name: Plans(name, plan.last, plan.plan)}


@TAKEOVER.checked()
def test_1_a_takeover_of_what_three_hold() -> Results:
    book = _takeover()
    run = every_driver(book.inputs(_takes, topics=("quotes",)))
    made = _made(run)
    # Each bought and sold at the second day's prices, and NEWCO ends at 73.
    by_hand = {
        # A thousand become five hundred of NEWCO, which it owes, and 20,000.
        "ARB": D(-1000 * 53 + 500 * 70 + 1000 * 20),
        # Eight hundred owed become four hundred owed and 16,000; fifty bonds five hundred had.
        "HEDGES": D(-50 * 1095 + 800 * 53 - 800 * 20 + 50 * 400 + 100 * 73),
        # Two hundred become a hundred and 4,000. The calls take two hundred and 8,000 for 20,000.
        "WRITES": D(-200 * 53 + 400) + D("4.60") * 400 - 400
        + D(200 * 20 - 4 * 2000 + 4 * 5000 - 100 * 73),
    }  # fmt: skip
    assert made == by_hand
    assert _holds(run, ACME, CALL, BOND) == {"ACME": {}, "ACME-C50": {}, "ACME-CB": {}}
    assert _holds(run, NEWCO) == {"NEWCO": {"HEDGES": 100, "WRITES": -100}}
    assert NEWCO.asset_id not in run.pipeline.portfolio.positions
    for name, plan in _takes().items():
        alone = book.inputs(partial(_one, name, plan), topics=("quotes",))
        assert _made(every_driver(alone)) == {name: by_hand[name]}
    return {"made, dollars": made, "the account, dollars": sum(made.values(), D(0)),
            "held at the end": _holds(run, NEWCO)}  # fmt: skip


# --------------------------------------------------------------------------- #
# One margin call for three strategies
# --------------------------------------------------------------------------- #

BONDS = share("LONGBOND", margin=MarginTerms(
    MarginBasis.VALUE_RATE, D("0.10"), D("0.06"), purchase_on_margin=True, priority=2
))  # fmt: skip
PUT = InstrumentRecord(
    "INDEX-P", AssetType.OPTION, "XCBO", "USD",
    economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(6000), D(5000), sale_on_margin=True,
                       priority=1),
)  # fmt: skip
#: Sold first when the account has to sell: it trades at any hour.
COIN = share("COIN", margin=MarginTerms(
    MarginBasis.VALUE_RATE, D("0.30"), D("0.25"), purchase_on_margin=True, priority=0
))  # fmt: skip

CALLED = Together(
    2,
    "One strategy's loss sells another's coins",
    strategies=("one that holds long bonds", "one that sells puts on an index",
                "one that holds a coin"),
    shares="What the three hold is posted together, and there is one account to call.",
    question="The index falls and the puts lose a third of the account. Nobody else has lost "
    "anything. Whose holdings are sold, by how much, and what does the one whose they were make "
    "of it?",
    data="Stated: eight days of three prices.",
    limitations="The coin is sold at the day's price, however much of it is sold.",
)  # fmt: skip


def _called(cash: int, *names: str) -> RunState:
    days = (
        ("100", "5", "100"),
        ("100", "5", "100"),
        ("101", "40", "100"),
        ("101", "42", "98"),
        ("101", "30", "105"),
        ("101", "20", "115"),
        ("101", "15", "120"),
        ("101", "12", "125"),
    )
    held = {"LENDS": (BONDS, 4000), "WRITES": (PUT, -30), "RIDES": (COIN, 1000)}
    data = [
        quote(record, n * DAY, D(price), D(price), size=10**6)
        for n, prices in enumerate(days, 1)
        for record, price in zip((BONDS, PUT, COIN), prices, strict=True)
    ]
    book = Book([BONDS, PUT, COIN], data, cash=D(cash), margin=PerPositionMargin(), whole=True,
                pipeline={"keep_results": True})  # fmt: skip
    plans = {name: {1: (_trade(*held[name]),)} for name in names}
    return every_driver(book.inputs(
        lambda: {name: Plans(name, COIN.asset_id, plan) for name, plan in plans.items()},
        topics=("quotes",),
    ))  # fmt: skip


@CALLED.checked()
def test_2_one_margin_call_for_three() -> Results:
    run = _called(300_000, "LENDS", "WRITES", "RIDES")
    (call,) = (each for each in run.pipeline.risk.events if isinstance(each, MarginCall))
    # On the third day the puts have lost 30 x 100 x 35, and the bonds made 4,000.
    worth = 300_000 - 30 * 100 * 35 + 4000
    least = D("0.06") * 404_000 + 30 * 5000 + D("0.25") * 100_000
    first = D("0.10") * 404_000 + 30 * 6000 + D("0.30") * 100_000
    assert call.equity == worth < least == call.maintenance_requirement
    # The coins go first, all of them, and free 30,000; four puts free the other 21,400.
    assert call.deficit == first - worth == 30_000 + 21_400
    assert _holds(run, BONDS, PUT, COIN) == {
        "LONGBOND": {"LENDS": 4000}, "INDEX-P": {"WRITES": -26}, "COIN": {}
    }  # fmt: skip
    together = _made(run)
    assert together == {
        "LENDS": 4000, "WRITES": 30 * 500 - 4 * 4200 - 26 * 1200, "RIDES": 1000 * (98 - 100)
    }  # fmt: skip
    # Thirty puts need 180,000, so the one that sells them has to have that of its own.
    alone = {
        name: _made(_called(cash, name))[name]
        for name, cash in (("LENDS", 100_000), ("WRITES", 200_000), ("RIDES", 100_000))
    }
    # It is then called for 85,000, and buys fifteen back where it bought four.
    assert alone == {"LENDS": 4000, "WRITES": 30 * 500 - 15 * 4200 - 15 * 1200, "RIDES": 25_000}
    return {"made together, dollars": together,
            "made alone, the second on twice as much": alone,
            "sold for the call": {"COIN": 1000, "INDEX-P, bought back": 4}}  # fmt: skip


# --------------------------------------------------------------------------- #
# Two after the same shares, and one that hedges what they get
# --------------------------------------------------------------------------- #

THIN = share("THIN", margin=LENT)
INDEX = InstrumentRecord(
    "INDEXF", AssetType.FUTURE, "XCME", "USD",
    economics=InstrumentEconomics(D(10), SettlementModel.FUTURES_VARIATION),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(800), D(600)),
)  # fmt: skip
WANTED, GRABBED, A_DAY = 40_000, 5_000, 100_000

SAME = Together(
    3,
    "Two after the same shares, and a third that hedges what one of them gets",
    strategies=("one that builds a holding of 40,000 shares as fast as it can",
                "one that buys 5,000 of them every other day and sells them the day after",
                "one that sells index futures against what the first has, and not what it asked"),
    shares="A tenth of a hundred thousand shares a day, which is all there is for both.",
    question="What does each get of a day's shares, what does the third know of it and when, and "
    "what happens on a day the share is halted?",
    data="Stated: twelve days of a share that falls with its index.",
    limitations="The share moves as the index does and by nothing of its own.",
)  # fmt: skip


class Builds(KeepsState):
    """Asks each evening for the whole of what it has still to buy, and says what it holds."""

    KEEPS = ()

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        now = event.timestamp
        held = context.holdings.quantity(THIN.asset_id)
        working = context.orders.net_quantity(THIN.asset_id)
        wanted = D(WANTED) - held - working
        said = Intent("BUILDS", "held", held, kind=IntentKind.PUBLISH, timestamp=now)
        return (said, Intent("BUILDS", THIN.asset_id, wanted, timestamp=now)) if wanted else (said,)


class Grabs(KeepsState):
    """Buys every other evening, and the evening after sells what it was filled in."""

    KEEPS = ("day",)

    def __init__(self) -> None:
        self.day = 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self.day += 1
        held = context.holdings.quantity(THIN.asset_id)
        if self.day % 2 and not held:
            return (Intent("GRABS", THIN.asset_id, D(GRABBED), timestamp=event.timestamp),)
        return (Intent("GRABS", THIN.asset_id, -held, timestamp=event.timestamp),) if held else ()


class Hedges(KeepsState):
    """Sells a contract for each ten thousand dollars of shares it is told are held."""

    KEEPS = ("told",)

    def __init__(self) -> None:
        #: What it was told of, and the contracts it asked to hold for it, each day.
        self.told: list[tuple[Decimal, Decimal]] = []

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        units, price = event.record.value, context.market.price(THIN.asset_id)
        contracts = -(units * price / 10 / context.market.price(INDEX.asset_id)).quantize(D(1))
        self.told.append((units, contracts))
        return (Intent("HEDGES", INDEX.asset_id, contracts, kind=IntentKind.TARGET_QUANTITY,
                       timestamp=event.record.published_at),)  # fmt: skip


@SAME.checked()
def test_3_two_after_the_same_shares() -> Results:
    halted = 5
    shares = [50, 50, 49, 48, 48, 47, 45, 44, 44, 43, 42, 42]
    data = [
        bar(record, n * DAY + 20 * 3600, D(price * times), opens=D(before * times), volume=A_DAY)
        for n, (before, price) in enumerate(zip([50, *shares], shares, strict=False), 1)
        for record, times in ((THIN, 1), (INDEX, 20))
        if not (record is THIN and n == halted)
    ]
    controls = TradingControls(halts=(
        TradingHalt(halted * DAY, (halted + 1) * DAY, asset_id=THIN.asset_id),
    ))  # fmt: skip
    book = Book(
        [THIN, INDEX], data, cash=D(2_000_000), margin=PerPositionMargin(), controls=controls,
        timing=FillTiming.NEXT_OPEN, policy=SharedLiquidityCap(D("0.1"), sizes_required=False),
        pipeline={"keep_results": True},
    )  # fmt: skip
    run = every_driver(book.inputs(
        lambda: {"BUILDS": Builds(), "GRABS": Grabs(), "HEDGES": Hedges()},
        topics=("slices", "observations:held"),
    ))  # fmt: skip
    a_day: dict[int, Decimal] = {}
    for fill in run.pipeline.fills:
        if fill.asset_id == THIN.asset_id:
            day = int(fill.filled_at // DAY)
            a_day[day] = a_day.get(day, D(0)) + fill.quantity
    assert max(a_day.values()) <= A_DAY / 10 and halted not in a_day
    told = instance(run, "HEDGES").told
    # What both ask for on an evening is one order, and what there is of it is divided by what
    # each asked: 40,000 and 5,000 of the first 10,000, and then what each has still to get.
    builds, grabs, by_hand = 0.0, 0.0, []
    for n in range(1, len(shares) + 1):
        by_hand.append(round(builds))
        asked = WANTED - builds
        other = (GRABBED if not grabs else -grabs) if n % 2 or grabs else 0.0
        net = asked + other
        if n + 1 != halted and round(net, 6):
            part = min(1.0, A_DAY / 10 / abs(net))
            builds, grabs = builds + asked * part, grabs + other * part
    assert [round(units) for units, _ in told] == by_hand
    return {
        "shares dealt, by day": {str(day): round(units) for day, units in sorted(a_day.items())},
        "what the first held, as it said each evening": [round(units) for units, _ in told],
        "contracts asked for": [round(contracts) for _, contracts in told],
        "held at the end": _holds(run, THIN, INDEX),
        "made, dollars": {name: round(made) for name, made in _made(run).items()},
    }  # fmt: skip


# --------------------------------------------------------------------------- #
# A limit that is everyone's
# --------------------------------------------------------------------------- #

WANTS = ("EAST", "NORTH", "WEST")
OWN = {name: share(f"{name}-CO") for name in WANTS}
MOST, THIRD = D(1_000_000), D(330_000)

LIMITED = Together(
    4,
    "A limit that is everyone's, and who finds out",
    strategies=("three that each hold all they are given of a share of their own",
                "one that divides the money among them, when one says it was refused"),
    shares="The account may hold a million dollars' worth of everything, and each of the three "
    "was given half a million.",
    question="The third is refused, by a limit it has no part in. Is it told by what, can the one "
    "that divides the money act on it, and does the account ever go past its limit on the way?",
    data="Stated: six days of three prices.",
    limitations="All three are worth the same to whoever divides the money.",
)  # fmt: skip


class Full(KeepsState):
    """Holds its share with all it is given, and says so when a limit stands in the way."""

    KEEPS = ("refused",)

    def __init__(self, name: str) -> None:
        self.name = name
        #: The rule that refused it, what it came to and what is allowed.
        self.refused: list[tuple[str, str, str]] = []

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        return (Intent(self.name, OWN[self.name].asset_id, D(1), kind=IntentKind.TARGET_WEIGHT,
                       timestamp=event.timestamp),)  # fmt: skip

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if not event.breached:
            return ()
        (rule, reached, most), *_ = event.breached
        self.refused.append((rule, str(reached), str(most)))
        return (Intent(self.name, "refused", reached - most, kind=IntentKind.PUBLISH,
                       timestamp=event.timestamp),)  # fmt: skip


class Parts(KeepsState):
    """Gives each a third of what the account may hold, once one of them has been refused.

    Less a hundredth, for what whole shares come to: who sells down to a third is left a part of
    a share above it, and three such parts are over the limit.
    """

    KEEPS = ("told",)

    def __init__(self, acts: bool) -> None:
        self.acts, self.told = acts, 0

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        self.told += 1
        if not self.acts or self.told > 1:
            return ()
        return [Intent("PARTS", name, THIRD, kind=IntentKind.CAPITAL,
                       timestamp=event.record.published_at) for name in WANTS]  # fmt: skip


def _divided(acts: bool) -> dict[str, StrategyProtocol]:
    return {"PARTS": Parts(acts), **{name: Full(name) for name in WANTS}}


@LIMITED.checked()
def test_4_a_limit_that_is_everyones() -> Results:
    data = [
        quote(OWN[name], n * DAY, D(price), D(price), size=10**6)
        for n in range(1, 7) for name, price in zip(WANTS, (100, 50, 25), strict=True)
    ]  # fmt: skip
    limits = replace(WIDE, exposure=ExposureLimit(MOST, MOST))
    table: dict[str, object] = {}
    for what, acts in (("nobody acts", False), ("the money divided again", True)):
        book = Book(
            list(OWN.values()), data, cash=D(3_000_000), limits=limits, whole=True,
            capital={"PARTS": D(0), **dict.fromkeys(WANTS, D(500_000))},
            pipeline={"keep_results": True, "allocator": "PARTS"},
        )  # fmt: skip
        run = every_driver(
            book.inputs(
                partial(_divided, acts), topics=("slices", "orders", "observations:refused")
            )
        )
        gross = [each.long_exposure for each in points(run)]
        assert max(gross) <= MOST
        refused = instance(run, "WEST").refused
        # Each asks for half a million on the first day: two are a million, and three are not.
        assert refused[0] == ("GrossExposureLimit", "1500000.00", "1000000")
        by_hand = {"EAST": 3300, "NORTH": 6600, "WEST": 13_200} if acts else {
            "EAST": 5000, "NORTH": 10_000
        }  # fmt: skip
        shares = _holds(run, *OWN.values())
        assert {name: units for of in shares.values() for name, units in of.items()} == by_hand
        table[what] = {
            "held, by day": [round(each) for each in gross],
            "shares": shares, "times refused": len(refused),
            "first told": list(refused[0]),
        }  # fmt: skip
    return table
