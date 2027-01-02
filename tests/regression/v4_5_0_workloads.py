"""The workloads behind the v4.5.0 golden payloads, defined once (ADR-0101).

``docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py`` runs each workload here, pauses it,
and freezes the payload -- with the ``result_id`` of the same workload run uninterrupted --
under ``tests/fixtures/snapshots/v4.5.0``. ``test_schema_upgrades_v4_5_0.py`` gives each frozen
payload back to the same workload, resumes it with this build and holds the result to that
``result_id``. One definition serves both.

The set holds what 4.5.0 writes that no release before it did, and nothing else: what 4.4.0
froze is written again byte for byte by this release, which ``test_schema_upgrades_v4_4_0.py``
holds it to. There is one workload for each reason a run has to write one of the five formats
this release moved:

* the pipeline's version 11, whose reasons ``runtime.snapshot`` lists;
* the portfolio's version 7: a contract worth no multiple of its price (ADR-0102), a dividend
  earned and not yet paid (ADR-0108), and part of a currency that answers for no margin
  (ADR-0128);
* the allocation's version 5: what a strategy called its requests (ADR-0125), what one sold
  another (ADR-0133), and what each has made (ADR-0134);
* the registry's version 6: every kind of contract and every convention an instrument may
  state only since v4.5, in the registry the replays hold and in one of its own;
* the venue's mirror's version 4: when an order ends and where it goes (ADR-0140), in a live
  session's envelope.

As in the sets before it, every workload is one the repository already runs, named in its
``origin``, and the rule is theirs: a change to one of them is answered by keeping the v4.5.0
workload, never by regenerating a fixture.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, time
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from alphalab.backtesting import RunSchedule
from alphalab.common.order_terms import OrderTerms
from alphalab.execution.policy import FillTiming
from tests.regression.v4_2_1_workloads import FrozenReplay, Inputs
from tests.regression.v4_3_0_workloads import Holds

if TYPE_CHECKING:
    from alphalab.backtesting import BacktestResult
    from alphalab.instrument.registry import InstrumentRegistry

D = Decimal


# --------------------------------------------------------------------------- #
# When an account is judged, and what answers for it
# --------------------------------------------------------------------------- #


def _whole_instant() -> Inputs:
    """A spread whose two legs are read one after the other, paused between them."""

    from tests.integration import test_an_account_is_judged_when_its_instant_is_whole as judged

    return judged._inputs()


def _haircut() -> Inputs:
    """Half of an account's euros answer for a future that falls."""

    from tests.integration import test_what_other_currencies_answer_for as answers

    return answers._inputs("0.5", 10, prices=(50, 50, 44, 44, 44))


def _own_terms() -> Inputs:
    """A margin model and a contract's value of the researcher's own, named and not carried."""

    from tests.integration import test_a_researchers_own_terms_are_saved as own

    return own._inputs(own.Spread(D("0.2")))


# --------------------------------------------------------------------------- #
# Several strategies in one account
# --------------------------------------------------------------------------- #


def _crossed() -> Inputs:
    """Fifty of one sold by one strategy to the other, in a run that keeps what each has made."""

    from tests.integration import test_what_strategies_sell_each_other as trades

    inputs = trades._inputs(
        {1: (trades._delta("50"),), 2: (trades._delta("80", trades.TWO),)},
        {1: (trades._delta("-50"),), 3: (trades._delta("50"),)},
    )
    pipeline = inputs.config.pipeline
    budget = replace(pipeline.budget, keep_results=True)
    return replace(inputs, config=replace(inputs.config, pipeline=replace(pipeline, budget=budget)))


def _failed() -> Inputs:
    """A strategy that raised, its bid withdrawn, one holding closed and one halted."""

    from tests.integration import test_a_failed_strategy_is_closed_out as lost

    return lost._inputs(halted=True)


def _answer_each_other() -> Inputs:
    """Two strategies each of which answers what the other says."""

    from tests.integration import test_what_strategies_tell_each_other as tells

    def ping(event: Any) -> Any:
        return [tells._say("ping", "1", why="a question")]

    def pong(event: Any) -> Any:
        return [tells._say("pong", "1")]

    answers = {"ping": pong, "pong": ping}
    return tells._inputs({
        "a": (("bars", "observations:pong"), {"bar 1": ping, **answers}),
        "b": (("observations:ping",), answers),
    })  # fmt: skip


# --------------------------------------------------------------------------- #
# What a strategy asks for, and what it is told
# --------------------------------------------------------------------------- #


def _woken() -> Inputs:
    """Two timers asked for: one that has been given, and one still to come."""

    from tests.integration import test_a_strategy_asks_to_be_woken as woken

    return woken._inputs(
        {1: [woken._wake("soon", "5.5"), woken._wake("later", "250")]},
        {"soon": lambda event: [woken._buy("10")], "later": lambda event: [woken._buy("-4")]},
    )


def _ladder() -> Inputs:
    """Three bids each asked for by a name, one of them filled."""

    from tests.integration import test_a_request_is_known_by_its_name as named
    from tests.integration.families import SID

    rungs = {"first": "99.50", "second": "98", "third": "97"}
    asked = tuple(named.asks(tag, 10, named.at(price)) for tag, price in rungs.items())
    return named._inputs({SID: {2.0: asked}})


def _named_plan() -> Inputs:
    """An order that names the algorithm it is worked by, cut to its venue's largest."""

    from tests.integration import test_a_venues_largest_order as largest

    terms = OrderTerms(algorithm="two slices")
    return largest._inputs(
        {"S": {1: (largest._for(5850, terms),)}},
        prices=(100,) * 12, execution=largest.PLAN, timing=FillTiming.NEXT_EVENT,
    )  # fmt: skip


def _refused_by_its_limits() -> Inputs:
    """A refusal still to be told, of a run that also bounds one instrument on its own."""

    from alphalab.risk.limits import InstrumentLimit
    from tests.regression import test_a_refusal_says_which_limit as says

    inputs: Inputs = says._inputs("fill")
    pipeline = inputs.config.pipeline
    own = (InstrumentLimit(says.TWO.asset_id, max_quantity=D(400), max_notional=D(10**6)),)
    limits = replace(pipeline.risk_limits, instruments=own)
    pipeline = replace(pipeline, risk_limits=limits)
    return replace(inputs, config=replace(inputs.config, pipeline=pipeline))


def _refusals_let_go() -> Inputs:
    """Cancels refused at every quote, of which the run keeps the newest."""

    from alphalab.runtime.retention import RetentionPolicy
    from tests.regression import test_refusals_are_let_go_of as refused

    return refused._inputs(RetentionPolicy(refusals=16))


def _waits_for_its_price() -> Inputs:
    """A spread at a net price, waiting, in a run whose venue is said to trade packages."""

    from alphalab.runtime import PackagesAtVenue
    from tests.integration import test_a_package_has_a_price as priced

    def told(config: Any) -> Any:
        pipeline = replace(
            config.pipeline,
            packages_at_venue=PackagesAtVenue.WHOLE, host_algorithms=frozenset({"patient"}),
        )  # fmt: skip
        return replace(config, pipeline=pipeline)

    return priced._inputs({1: [priced._spread("1.50")]}, priced.FALLING, configure=told)


def _converted() -> Inputs:
    """A bond converted, its shares on their way; and one it did not hold, refused."""

    from tests.integration import test_a_holder_converts_what_it_holds as converts

    bond = converts._LATER
    return converts._over_days({
        1: [converts._buy(bond, "10")],
        2: [converts._convert(bond, "10")],
        3: [converts._convert(bond, "1")],
    })  # fmt: skip


# --------------------------------------------------------------------------- #
# What the market and the venue say
# --------------------------------------------------------------------------- #


def _share_taken() -> Inputs:
    """What the run took of a bar whose fill is stamped a day after it."""

    from tests.integration import test_a_liquidity_cap_is_the_runs as caps

    return caps._stamped_late()


def _currency_limits() -> Inputs:
    """What an account may have of a currency, in units and as a share, with a deal open."""

    from alphalab.risk.limits import CurrencyLimit
    from tests.integration import test_what_currency_deals_leave_open as deals

    bounds = (CurrencyLimit("EUR", D(60_000), None), CurrencyLimit(None, None, D("0.2")))
    plan = {0: (("FORWARD", 50_000), ("CROSS", -20_000)), 1: (("FORWARD", 30_000),)}
    return deals._inputs(plan, replace(deals.WIDE, currencies=bounds))


def _delivered_rules() -> Inputs:
    """A limit that locks and a short sale's price test, both heard of during the run."""

    from alphalab.instrument.controls import DeliveredControl
    from tests.integration import test_a_locked_limit_and_a_short_sales_price as rules
    from tests.integration.families import family

    told = [
        DeliveredControl(rules._band("9", "11").bands[0], 90.0, "the venue", "B-1", "1"),
        DeliveredControl(rules._test(rules.ASK, 200.0).short_sale_tests[0], 200.0, "the venue",
                         "S-1", "1"),
    ]  # fmt: skip
    plan = {2: rules._order("100"), 4: rules._order("-300", OrderTerms.limit(D("10.5")))}
    return family(
        (rules.SHARE,), rules._bars(*["10 10 10 10", "11 11 11 11", "11 11 11 11"],
                                    "11 11 10.8 10.9", "10.9 11 10.7 11", "11 11 10.9 11"),
        lambda: rules._Asks(plan), subscriptions=("bars", "quotes", "orders"),
        timing=FillTiming.NEXT_EVENT, schedule=RunSchedule.of(controls=told),
    )  # fmt: skip


def _changing_terms() -> Inputs:
    """The American market's move to a day's settlement, and a market whose week moved."""

    from alphalab.data.calendar import MarketCalendar, SessionWindow
    from alphalab.runtime.calendars import VenueCalendars
    from tests.integration import test_terms_that_change_during_a_run as terms

    hours = (SessionWindow(time(10), time(17)),)
    week = MarketCalendar(
        "XTAE", "Asia/Jerusalem", dict.fromkeys((6, 0, 1, 2, 3), hours),
        later_weeks={date(2026, 1, 5): dict.fromkeys(range(5), hours)},
    )  # fmt: skip
    record = terms._american(terms.ONE_DAY)
    data = terms._bars(record.asset_id, [terms._ny(day) for day in terms.TRADED])
    plan = {n: [terms._order(record, "100")] for n in (1, 2, 3, 4)}
    inputs: Inputs = terms._inputs(
        record, data, lambda: terms._Asks(record.asset_id, plan),
        calendars=VenueCalendars({"XNYS": terms.NYSE, "XTAE": week}),
    )  # fmt: skip
    return inputs


# --------------------------------------------------------------------------- #
# What a holding is worth, and is owed
# --------------------------------------------------------------------------- #


def _payable_dividend() -> Inputs:
    """A dividend earned on its ex-date and paid three months later."""

    from tests.integration import test_a_dividend_is_earned_and_then_paid as paid

    return paid._inputs({1: "50"}, paid._dividend(paid_at=paid.PAID))


def _quoted_in_yield() -> Inputs:
    """An Australian bond future, whose value is its yield's and no multiple of its price."""

    from tests.integration import test_what_a_contract_is_worth as worth
    from tests.integration.families import family

    record = worth._future("1", value=worth.TEN)
    plan = {1: [(record.asset_id, D(2))], 4: [(record.asset_id, D(-1))]}
    prices = worth._prices(record.asset_id, ["95.5", "95.5", "95.4", "95.45", "95.6"])
    return family([record], prices, lambda: worth._Orders(plan))


# --------------------------------------------------------------------------- #
# The frozen replays
# --------------------------------------------------------------------------- #


def _frozen(
    name: str, origin: str, paused_after: int, inputs: Any, froze: str, *, registry: bool = True
) -> FrozenReplay:
    return FrozenReplay(
        f"replay_{name}.json", f"instrument_{name}.json" if registry else None,
        f"tests/{origin}.py", paused_after, inputs, froze,
    )  # fmt: skip


FROZEN_REPLAYS: tuple[FrozenReplay, ...] = (
    _frozen("whole_instant", "integration/test_an_account_is_judged_when_its_instant_is_whole", 3,
            _whole_instant, "an instant read in part, in a run judged once it is whole (ADR-0127)"),
    _frozen("haircut", "integration/test_what_other_currencies_answer_for", 3, _haircut,
            "part of a currency that answers for no margin: portfolio version 7 (ADR-0128)"),
    _frozen("own_terms", "integration/test_a_researchers_own_terms_are_saved", 5, _own_terms,
            "a margin model and a contract's value of the researcher's own (ADR-0129)"),
    _frozen("crossed", "integration/test_what_strategies_sell_each_other", 6, _crossed,
            "what one strategy sold another, and what each has made: allocation version 5 "
            "(ADR-0133, ADR-0134)"),
    _frozen("failed_strategy", "integration/test_a_failed_strategy_is_closed_out", 7, _failed,
            "a failed strategy's holding still to be closed (ADR-0132)"),
    _frozen("answers", "integration/test_what_strategies_tell_each_other", 2, _answer_each_other,
            "what strategies told each other, and where that was ended (ADR-0109)"),
    _frozen("timers", "integration/test_a_strategy_asks_to_be_woken", 2, _woken,
            "a timer asked for and still to come (ADR-0109)"),
    _frozen("named_requests", "integration/test_a_request_is_known_by_its_name", 6, _ladder,
            "what a strategy called each of its requests (ADR-0125)"),
    _frozen("named_plan", "integration/test_a_venues_largest_order", 3, _named_plan,
            "an order worked by the algorithm it names, in children no larger than its venue "
            "takes (ADR-0126, ADR-0130)"),
    _frozen("named_limit", "regression/test_a_refusal_says_which_limit", 3, _refused_by_its_limits,
            "a refusal still to be told, with the limit it passed, and an instrument's own "
            "limits (V45-F53, ADR-0105)"),
    _frozen("refusals", "regression/test_refusals_are_let_go_of", 40, _refusals_let_go,
            "the newest of what strategies were refused, and how many went before (V45-F98)"),
    _frozen("priced_package", "integration/test_a_package_has_a_price", 5, _waits_for_its_price,
            "a package waiting for its price, and what its venue does with one (ADR-0110, "
            "ADR-0138)"),
    _frozen("conversion", "integration/test_a_holder_converts_what_it_holds", 7, _converted,
            "a bond converted, its shares on their way, and a conversion refused (ADR-0111)"),
    _frozen("share_taken", "integration/test_a_liquidity_cap_is_the_runs", 4, _share_taken,
            "what the run took of a bar, where its fills would say otherwise (ADR-0104)"),
    _frozen("currency_limits", "integration/test_what_currency_deals_leave_open", 6,
            _currency_limits, "what an account may have of each currency (ADR-0123)"),
    _frozen("delivered_rules", "integration/test_a_locked_limit_and_a_short_sales_price", 4,
            _delivered_rules, "a limit that locks and a short sale's price test, told of during "
            "the run (ADR-0105)"),
    _frozen("changing_terms", "integration/test_terms_that_change_during_a_run", 3,
            _changing_terms, "a settlement cycle and a trading week that change (ADR-0107)"),
    _frozen("payable_dividend", "integration/test_a_dividend_is_earned_and_then_paid", 4,
            _payable_dividend, "a dividend earned and not yet paid (ADR-0108)"),
    _frozen("quoted_in_yield", "integration/test_what_a_contract_is_worth", 3, _quoted_in_yield,
            "a position in a contract worth no multiple of its price (ADR-0102)"),
)  # fmt: skip
BY_FIXTURE: Mapping[str, FrozenReplay] = {each.fixture: each for each in FROZEN_REPLAYS}


#: What each frozen replay carries that was chosen for it, and the pipeline's version in it.
HOLDS: Mapping[str, Holds] = {
    "replay_whole_instant.json": Holds(('"judged_at":"whole_instant"', '"instant_open":true'), 11),
    "replay_haircut.json": Holds(('"haircuts":[["EUR","0.5"]]',), 11),
    "replay_own_terms.json": Holds(
        ('"kind":"supplied"',), 8, registry=('"kind":"supplied"', "Spread(share=0.2)")
    ),
    "replay_crossed.json": Holds(
        ('"event_type":"StrategiesCrossed"', '"strategy_results":{', '"keep_results":true'), 11
    ),
    "replay_failed_strategy.json": Holds(('"on_failure":"close"',), 11),
    "replay_answers.json": Holds(('"event_type":"PublishRefused"',), 8),
    "replay_timers.json": Holds(('"wakes":[{',), 11),
    "replay_named_requests.json": Holds(('"tags":["first"]', '"tags":["third"]'), 11),
    "replay_named_plan.json": Holds(
        ('"routing":"ExecutionRouting.NAMED"', '"largest":"1755"'),
        11,
        registry=('"maximum_quantity":"1755"',),
    ),
    "replay_named_limit.json": Holds(
        ('"breached":[["OrderSizeQuantity"', '"instruments":[{"asset_id":'), 11
    ),
    "replay_refusals.json": Holds(('"refusals":16', '"dropped":{"strategy.refusals":'), 11),
    "replay_priced_package.json": Holds(
        ('"package_most":"150.000"', '"packages_at_venue":"whole"'), 11
    ),
    "replay_conversion.json": Holds(
        ('"event_type":"ConversionRefused"',), 8, registry=('"conversion":{',)
    ),
    "replay_share_taken.json": Holds(('"taken":{',), 11),
    "replay_currency_limits.json": Holds(('"max_net":"60000"', '"max_share":"0.2"'), 11),
    "replay_delivered_rules.json": Holds(('"locks":true', '"price":"AT_ASK"'), 11),
    "replay_changing_terms.json": Holds(('"later_weeks":',), 11, registry=('"revisions":[{',)),
    "replay_payable_dividend.json": Holds(('"settlement_cash":"40.00"',), 9),
    "replay_quoted_in_yield.json": Holds(('"kind":"yield_quoted_bond"',), 9),
}


# --------------------------------------------------------------------------- #
# A session whose venue was told all an order says (ADR-0140)
# --------------------------------------------------------------------------- #

LIVE_SEED = 61
_WORKED = "patient"


def _says() -> Any:
    """A bid at a venue by name, good until nine, and five more worked by an algorithm."""

    from alphalab.strategy.events import Intent
    from tests.integration import test_a_venue_is_told_what_an_order_says as told
    from tests.integration.test_a_session_hears_its_venue import SHARE

    bid = told.bid(4, "98", 9.0, venue="XNYS")
    worked = Intent("S", SHARE.asset_id, D(5), terms=OrderTerms(algorithm=_WORKED))
    return told.Says({2.0: (bid,), 3.0: (worked,)})


def _told() -> Any:
    from alphalab.runtime.execution_pipeline import ExecutionRouting
    from tests.integration import test_a_session_hears_its_venue as hears

    config = hears.config(["S"], ExecutionRouting.EXTERNAL)
    pipeline = replace(config.pipeline, host_algorithms=frozenset({_WORKED}))
    return replace(config, pipeline=pipeline)


def live_session() -> tuple[str, BacktestResult]:
    """Saved with its line down; and the same session, which was not stopped.

    ``test_a_venue_is_told_what_an_order_says``. The venue holds the bid, and knows when it ends
    and where it goes. The order its host is to work has sent no child.
    """

    from alphalab.common.ids import id_scope
    from alphalab.persistence import serialize
    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.live_snapshot import capture
    from tests.integration import test_a_session_hears_its_venue as hears

    venue = hears.Street()
    with id_scope(LIVE_SEED):
        state = hears.opened((_says(),), venue, settings=_told())
        state, _ = hears.seen(state, venue, 2.0, "100")
        state, _ = LiveSession.disconnect(state, venue, "line dropped", 2.5)
        state, _ = hears.seen(state, venue, 3.0, "100")
        return serialize(capture(state)), _live_ended(state)


def live_continued(payload: str) -> BacktestResult:
    """The session read back, its strategy built afresh, and taken to its end."""

    from alphalab.persistence import deserialize
    from alphalab.runtime.live import LiveSession
    from alphalab.runtime.live_snapshot import from_primitives, restore
    from alphalab.runtime.run_snapshot import RunObjects
    from alphalab.runtime.snapshot import RuntimeObjects

    config = _told()
    pipeline = config.pipeline
    held = RuntimeObjects(
        pipeline.sizing_model, pipeline.simulator, {"S": _says()}, pipeline.instruments
    )
    state = restore(from_primitives(deserialize(payload)), RunObjects(held, config.fill_policy))
    with LiveSession.resume(state):
        return _live_ended(state)


def _live_ended(state: Any) -> BacktestResult:
    """The line is up. Its host sends the order as one child, and the bid ends at nine."""

    from alphalab.backtesting import BacktestResult
    from alphalab.broker.execution import BrokerExecution
    from alphalab.broker.lifecycle import VenueEvent
    from alphalab.core.lifecycle import ExecutionEventKind as Kind
    from alphalab.execution.algorithms import ChildOrder
    from alphalab.oms.status import OrderType
    from alphalab.runtime.broker_routing import child_broker_order_id
    from alphalab.runtime.live import LiveSession
    from tests.integration import test_a_session_hears_its_venue as hears

    venue = hears.Street()
    state, _ = LiveSession.connect(state, venue, 3.5)
    (parent,) = state.held_orders
    assert parent.metadata["algorithm"] == _WORKED
    name = str(parent.order_id.value)
    child = ChildOrder(
        f"{name}/1", name, 1, parent.asset_id, parent.side, D(5), OrderType.MARKET, None, 3.6,
        None, "S", (), "TWAP",
    )  # fmt: skip
    state, sent = LiveSession.route_child(state, venue, parent, child, 3.6, capability=None)
    assert sent.decision.routed
    handle = child_broker_order_id(parent, 1)
    fill = BrokerExecution("C-1", handle, parent.asset_id, D(5), D(100), D(0), 4.0)
    filled = VenueEvent(Kind.ORDER_FILLED, 4.0, handle, execution=fill)
    state, _ = hears.seen(state, venue, 4.0, "100", [filled])
    (bid,) = [o for o in state.broker.orders.values() if o.expire_at is not None]
    assert (bid.expire_at, bid.venue) == (9.0, "XNYS")
    over = VenueEvent(Kind.ORDER_EXPIRED, 9.0, bid.broker_order_id)
    state, _ = hears.seen(state, venue, 9.0, "100", [over])
    assert not state.run.working_orders
    return BacktestResult(LiveSession.finalize(state).run)


# --------------------------------------------------------------------------- #
# A registry of everything an instrument may state only since v4.5
# --------------------------------------------------------------------------- #


def every_contract() -> InstrumentRegistry:
    """An instrument of each kind of contract there is, and of each convention v4.5 added."""

    from alphalab.conventions import (
        InstrumentEconomics,
        InverseValue,
        LotSpecification,
        SettlementBasis,
        SettlementModel,
        SettlementRule,
        TickSchedule,
        YieldQuotedBill,
    )
    from alphalab.core.enums import AssetType
    from alphalab.instrument.controls import BandAction, ReferenceBand, TradingControls
    from alphalab.instrument.margin import MarginBasis, MarginTerms
    from alphalab.instrument.record import InstrumentRecord, _rates_type
    from alphalab.instrument.registry import declare_trading_controls
    from alphalab.instrument.revision import TermsRevision
    from alphalab.instrument.terms import FxKind, FxLine, FxTerms
    from alphalab.options.enums import OptionType
    from alphalab.options.expiration import SettlementStyle
    from tests.integration import test_a_holder_converts_what_it_holds as converts
    from tests.integration import test_a_locked_limit_and_a_short_sales_price as rules
    from tests.integration import test_options_struck_below_nothing as struck
    from tests.integration import test_what_a_contract_is_worth as worth
    from tests.integration import test_what_currency_deals_leave_open as deals
    from tests.integration.harness import registry_of
    from tests.unit.rates.test_damaged_terms import WRITTEN

    bought = (AssetType.BOND, AssetType.REPO, AssetType.STRUCTURED_NOTE)
    paid = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)
    rates = []
    for name, terms in WRITTEN.items():
        kind = _rates_type(terms)
        economics = (
            InstrumentEconomics(D(1), SettlementModel.OPTION_PREMIUM) if kind is AssetType.OPTION
            else paid if kind in bought else replace(paid, allows_negative_prices=True)
        )  # fmt: skip
        symbol = "-".join(re.findall(r"\w+", name)).upper()
        rates.append(
            InstrumentRecord(symbol, kind, "XOTC", terms.currency, economics=economics, terms=terms)
        )
    lot = LotSpecification(D(100), D(100), closes_remainder=True, maximum_quantity=D(1_000_000))
    next_day = SettlementRule(SettlementBasis.TRADING_DAYS, 1)
    collateral = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), sale_on_margin=True)
    change = 1_767_225_600.0
    share = InstrumentRecord(
        "600000", AssetType.EQUITY, "XSHG", "CNY",
        economics=replace(paid, lot=lot, minimum_notional=D(1)),
        resale=next_day, margin=collateral,
        revisions=(
            TermsRevision(
                change, TickSchedule.flat(D("0.005")), LotSpecification(D(1), D(1)), D(5),
                next_day, replace(collateral, initial=D("0.6")), replace(next_day, offset_days=2),
            ),
            TermsRevision(change + 86_400.0, last_trade_at=change + 90_000.0),
        ),
    )  # fmt: skip
    gas = InstrumentRecord(
        "GAS-IN-STORE", AssetType.COMMODITY, "XOTC", "EUR", economics=paid,
        margin=MarginTerms(MarginBasis.VALUE_RATE, D(0), D(0), haircut=D(1)),
    )  # fmt: skip
    inverse = InstrumentEconomics(D(1), SettlementModel.PERPETUAL, value=InverseValue(D(100)))
    bill = YieldQuotedBill(D(1_000_000), 90, 365, worth.CENT)
    contracts = (
        InstrumentRecord("BTCUSD-INVERSE", AssetType.CRYPTO, "XCRY", "BTC", economics=inverse),
        InstrumentRecord("IR", AssetType.FUTURE, "XSFE", "AUD", economics=InstrumentEconomics(
            D(1), SettlementModel.FUTURES_VARIATION, value=bill)),
        worth._future("1", value=worth.TEN),
    )  # fmt: skip
    deal = deals._pair("EUR", "USD", FxKind.FORWARD, 3)
    assert isinstance(deal.terms, FxTerms)
    lines = replace(deal, terms=replace(
        deal.terms, line=FxLine("EUR", D(10**7)), other_line=FxLine("USD", D(1)),
    ))  # fmt: skip
    registry = registry_of(
        *rates, share, gas, *contracts, lines, converts._LATER, converts.STOCK, rules.SHARE,
        struck.CRUDE, struck._option(OptionType.PUT, SettlementStyle.CASH),
    )  # fmt: skip
    return declare_trading_controls(registry, TradingControls(
        bands=rules._band("9", "11").bands,
        reference_bands=(ReferenceBand(
            share.asset_id, 1.0, None, BandAction.REFUSE, D("0.1"), D("0.1"), locks=True
        ),),
        short_sale_tests=rules._test(rules.ASK).short_sale_tests,
    ))  # fmt: skip
