"""A strategy hears what became of everything it asked for, wherever it ended (ADR-0098, V44-F60).

``on_order`` is said to tell of an order each time a step touches it, and of a request that
never became one. Several ends were nobody's to tell, in a backtest as in any other run:

* a parent an execution plan works was announced when it was accepted, and never again. One
  that expired unfilled left its strategy waiting for good;
* a split, a merger or a contract's settlement cancelled what was resting in it, between two
  records, and nobody said so;
* an order asked for in ``on_fill`` or ``on_order`` and refused was refused in silence. A
  stop behind an entry, larger than the run's largest order, left its strategy believing it
  was protected;
* what risk refused was told, and what allocation declined before there was a request was
  not, though a strategy asked for the one as for the other: the second exit of a bracket
  in a long-only book, an order over the budget or a ceiling, one off its lots. Nor was a
  cancel, an amendment or a package that could not be made.

Each is now told, at the end of the step it came about in or of the next, with its reason.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import (
    ScheduledExchange,
    ScheduledSettlement,
    ScheduledSplit,
)
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.conventions import InstrumentEconomics, LotSpecification, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import (
    ContractSettlement,
    ExchangeLeg,
    HoldingExchange,
    Split,
)
from alphalab.risk.limits import OrderSizeLimit
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import FillEvent, Intent, IntentKind, Leg, OrderEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
GTC = TimeInForce.GTC
SHARE, OTHER = equity("SHRE"), equity("OTHR")
FUTURE = InstrumentRecord(
    "ESH6",
    AssetType.FUTURE,
    "XCME",
    "USD",
    economics=InstrumentEconomics(
        D(50), SettlementModel.FUTURES_VARIATION, lot=LotSpecification(D(1), D(1))
    ),
    last_trade_at=4.5,
)


def quotes(record: InstrumentRecord, *marks: tuple[float, str]) -> list[Quote]:
    half = D("0.05")
    return [
        Quote(record.asset_id, at, D(mid) - half, D(mid) + half, D(100), D(100), "X", "USD")
        for at, mid in marks
    ]


FLAT = tuple((float(at), "100") for at in range(2, 9))


class Hears(BaseStrategy):
    """Sends ``terms`` in ``record`` at 3.0, and keeps what it is told of it."""

    def __init__(self, record: InstrumentRecord, *terms: OrderTerms, units: int = 10) -> None:
        self.record, self.terms, self.units = record, terms, units
        self.heard: list[tuple[Any, ...]] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at != 3.0 or event.quote.asset_id != self.record.asset_id:
            return ()
        return tuple(
            Intent(SID, self.record.asset_id, D(self.units), timestamp=at, terms=terms)
            for terms in self.terms
        )

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.heard.append((event.timestamp, "fill"))
        return ()

    def on_child_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.heard.append((event.timestamp, "child fill"))
        return ()

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.heard.append((event.timestamp, event.status, event.reason))
        return ()

    def ends(self) -> list[tuple[Any, ...]]:
        """What it heard but that an order still stood."""

        return [each for each in self.heard if each[1] != "accepted"]

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [list(each) for each in self.heard]

    def restore_state(self, payload: Any, version: int) -> None:
        self.heard = [tuple(each) for each in payload]


def told(
    strategy: type[Hears],
    *given: Any,
    data: Any = None,
    records: tuple[InstrumentRecord, ...] = (),
    slices: bool = False,
    **inputs: Any,
) -> Any:
    """The strategy after its run, every driver having run it to one result."""

    kept: list[Hears] = []

    def make() -> Hears:
        kept.append(strategy(*given))
        return kept[-1]

    prepared = family(
        [SHARE, OTHER, FUTURE, *records],
        quotes(SHARE, *FLAT) if data is None else data,
        make,
        subscriptions=(
            "quotes",
            "fills",
            "orders",
            "child_fills",
            *(("slices",) if slices else ()),
        ),
        timing=FillTiming.NEXT_EVENT,
        **inputs,
    )
    first = prepared.uninterrupted()
    heard, before = kept[-1], len(kept)
    if len(first.run.pipeline.fills):
        # A backtest twice, a replay whole, one stopped half way and taken up, and where
        # it may a paper session: each strategy that saw the run out heard one thing.
        through_every_driver(prepared)
        ran = [each.heard for each in kept[before:] if len(each.heard) >= len(heard.heard)]
        assert ran and all(each == heard.heard for each in ran)
    assert first.run.strategy_failures == () and first.run.pipeline.execution.untold == ()
    return heard


# --------------------------------------------------------------------------- #
# Under an execution plan
# --------------------------------------------------------------------------- #

PLAN = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D(1)))


def test_a_parent_a_plan_fills_is_told_of_with_its_last_child() -> None:
    strategy = told(Hears, SHARE, MARKET, execution=PLAN)
    assert strategy.heard == [
        (3.0, "accepted", ""),
        (4.0, "child fill"),
        (6.0, "child fill"),
        (6.0, "filled", ""),
    ]


class Meddles(Hears):
    """Asks for what a plan works to be withdrawn, at its first child's fill."""

    def on_child_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        first = not self.ends()
        super().on_child_fill(context, event)
        return (asks("0", kind=IntentKind.CANCEL),) if first else ()


def test_what_a_plan_will_not_give_up_is_told_of_where_the_parent_stands() -> None:
    strategy = told(Meddles, SHARE, MARKET, execution=PLAN)
    (stands,) = [each for each in strategy.heard if each[1] == "partially_filled"]
    assert stands[0] == 5.0 and "a parent an execution plan works" in stands[2]


def test_a_parent_whose_window_closed_is_told_of_when_it_does() -> None:
    strategy = told(Hears, SHARE, OrderTerms.limit(D(90), GTC), execution=PLAN)
    ((at, status, reason),) = strategy.ends()
    assert (at, status) == (7.0, "expired") and reason


def test_a_parent_no_algorithm_is_assigned_to_is_told_of_and_why() -> None:
    assigned = ((OTHER.asset_id, AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D(1))),)
    strategy = told(Hears, SHARE, MARKET, execution=ExecutionPlan(None, by_asset=assigned))
    ((at, status, reason),) = strategy.ends()
    assert (at, status) == (3.0, "rejected") and "No execution algorithm is assigned" in reason


# --------------------------------------------------------------------------- #
# Between two records
# --------------------------------------------------------------------------- #

RESTING = OrderTerms.limit(D(40), GTC)


@pytest.mark.parametrize("plan", [None, PLAN], ids=["whole", "in-children"])
def test_what_a_split_withdraws_is_told_of_at_the_next_record(plan: ExecutionPlan | None) -> None:
    data = quotes(SHARE, *((at, "100" if at < 4.5 else "50") for at, _ in FLAT))
    split = RunSchedule.of(splits=[ScheduledSplit(Split(SHARE.asset_id, D(2)), 4.5)])
    strategy = told(Hears, SHARE, RESTING, data=data, schedule=split, execution=plan)
    assert strategy.ends() == [(5.0, "cancelled", "Its instrument was split.")]


def test_what_a_merger_withdraws_is_told_of() -> None:
    merger = HoldingExchange(SHARE.asset_id, (ExchangeLeg(OTHER.asset_id, D(1), D(1)),))
    data = [*quotes(SHARE, *FLAT[:3]), *quotes(OTHER, *FLAT)]
    schedule = RunSchedule.of(exchanges=[ScheduledExchange(merger, 4.5)])
    strategy = told(Hears, SHARE, RESTING, data=data, schedule=schedule)
    assert strategy.ends() == [(5.0, "cancelled", "Its instrument was exchanged by its issuer.")]


def test_what_a_settlement_withdraws_is_told_of() -> None:
    settled = ScheduledSettlement(ContractSettlement(FUTURE.asset_id, D(100)), 4.5)
    data = [*quotes(FUTURE, *FLAT[:3]), *quotes(OTHER, *FLAT)]
    schedule = RunSchedule.of(settlements=[settled])
    strategy = told(Hears, FUTURE, RESTING, data=data, schedule=schedule)
    assert strategy.ends() == [(5.0, "cancelled", "The contract settled.")]


def test_what_the_runs_last_input_withdraws_is_nobodys_to_hear() -> None:
    """No record follows, so nothing is told, and the run's record is what it always was."""

    split = RunSchedule.of(splits=[ScheduledSplit(Split(SHARE.asset_id, D(2)), 8.5)])
    strategy = told(Hears, SHARE, RESTING, schedule=split)
    assert strategy.ends() == []


# --------------------------------------------------------------------------- #
# What a hook asked for
# --------------------------------------------------------------------------- #


class Protects(Hears):
    """Puts a stop behind each fill, for ``stop`` units."""

    def __init__(self, stop: int) -> None:
        super().__init__(SHARE, MARKET)
        self.stop = stop

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        super().on_fill(context, event)
        terms = OrderTerms.stop(D(95), GTC)
        return (Intent(SID, SHARE.asset_id, D(-self.stop), timestamp=event.timestamp, terms=terms),)


def _largest(units: int) -> Any:
    def configure(config: RunConfig) -> RunConfig:
        limits = replace(config.pipeline.risk_limits, order_size=OrderSizeLimit(D(units), D(10**9)))
        return replace(
            config, compile_analytics=False,
            pipeline=replace(config.pipeline, risk_limits=limits),
        )  # fmt: skip

    return configure


def test_a_stop_refused_behind_a_fill_is_told_of_with_the_reason() -> None:
    strategy = told(Protects, 1_000, configure=_largest(100))
    assert strategy.heard == [
        (3.0, "accepted", ""),
        (4.0, "fill"),
        (4.0, "filled", ""),
        (5.0, "rejected", "Rejected due to 1 constraint violations."),
    ]


def test_one_that_was_accepted_is_told_of_as_it_always_was() -> None:
    strategy = told(Protects, 10, configure=_largest(100))
    assert strategy.heard[2:5] == [
        (4.0, "filled", ""),
        (5.0, "accepted", ""),
        (6.0, "accepted", ""),
    ]


class Insists(Protects):
    """Asks again for what was refused, and goes on asking."""

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        super().on_order(context, event)
        if event.status != "rejected":
            return ()
        again = Intent(SID, SHARE.asset_id, D(-1_000), timestamp=event.timestamp)
        return (again,)


def test_what_is_asked_for_on_hearing_a_refusal_is_told_of_in_its_turn() -> None:
    """Once a record, and not again and again within one."""

    strategy = told(Insists, 1_000, configure=_largest(100))
    refused = [each[0] for each in strategy.heard if each[1] == "rejected"]
    assert refused == [5.0, 6.0, 7.0, 8.0]


# --------------------------------------------------------------------------- #
# Refused before there was a request
# --------------------------------------------------------------------------- #

LOTS = replace(
    equity("LOTS"),
    economics=InstrumentEconomics(
        D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(10), D(10))
    ),
)


def asks(units: str, record: InstrumentRecord = SHARE, sid: str = SID, **given: Any) -> Intent:
    return Intent(sid, record.asset_id, D(units), timestamp=0.0, **given)


class Asks(Hears):
    """Asks for what its plan holds for a hook and an instant, and keeps what it is told."""

    def __init__(self, plan: Mapping[tuple[str, float], tuple[Intent, ...]]) -> None:
        super().__init__(SHARE)
        self.plan = plan
        self.ids: list[str] = []

    def _planned(self, hook: str, at: float) -> tuple[Intent, ...]:
        return tuple(replace(each, timestamp=at) for each in self.plan.get((hook, at), ()))

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SHARE.asset_id:
            return ()
        return self._planned("quote", event.quote.timestamp)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._planned("slice", event.timestamp)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        super().on_fill(context, event)
        return self._planned("fill", event.timestamp)

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.ids.append(event.event_id)
        return super().on_order(context, event)


def _long_only(config: RunConfig) -> RunConfig:
    return _allocated(config, allocation_constraints=AllocationConstraints(allow_shorting=False))


def _budget(**given: Any) -> Any:
    def configure(config: RunConfig) -> RunConfig:
        return _allocated(config, budget=replace(config.pipeline.budget, **given))

    return configure


def _allocated(config: RunConfig, **given: Any) -> RunConfig:
    return replace(config, compile_analytics=False, pipeline=replace(config.pipeline, **given))


def _as_it_is(config: RunConfig) -> RunConfig:
    return config


REFUSED = {
    "a short in a long-only book": (_long_only, asks("-30"), "Long-only"),
    "over the budget": (_budget(maximum_exposure=D(2_000)), asks("30"), "exceeds global capital"),
    "over its own ceiling": (
        _budget(strategy_budgets={SID: D(2_000)}, enforce_strategy_budgets=True),
        asks("30"), "ceiling",
    ),
    "off its lots": (_as_it_is, asks("15", LOTS), "not a whole number of its 10 lots"),
    "of what has no price": (
        _as_it_is, asks("0.1", OTHER, kind=IntentKind.TARGET_WEIGHT), "price",
    ),
    "an amendment of no order": (
        _as_it_is, asks("5", kind=IntentKind.AMEND, terms=OrderTerms.limit(D(90), GTC)), "has 0",
    ),
    "a package of one leg": (
        _as_it_is,
        Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE, legs=(Leg(SHARE.asset_id, D(1)),)),
        "two legs or more",
    ),
    "a package one leg of which is off its lots": (
        _as_it_is,
        Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE,
               legs=(Leg(SHARE.asset_id, D(1)), Leg(LOTS.asset_id, D(15)))),
        "could not place every leg",
    ),
}  # fmt: skip


@pytest.mark.parametrize("hook", ["quote", "slice", "fill"])
@pytest.mark.parametrize("refused", REFUSED)
def test_whatever_is_refused_is_told_of_once_with_the_reason(refused: str, hook: str) -> None:
    """In the step that refused it, and in the next where the step had told all it had to."""

    configure, intent, why = REFUSED[refused]
    data = [*quotes(LOTS, (1.5, "100")), *quotes(SHARE, *FLAT)]
    at = 4.0 if hook == "fill" else 5.0
    plan = {("quote", 3.0): (asks("10"),), (hook, at): (intent,)}
    strategy = told(
        Asks, plan, data=data, configure=configure, records=(LOTS,), slices=hook == "slice"
    )
    heard = [each for each in strategy.heard if each[1] == "rejected"]
    assert [each[0] for each in heard] == [5.0] and why in heard[0][2]
    assert len(set(strategy.ids)) == len(strategy.ids)


@pytest.mark.parametrize(
    "asked",
    [
        # Stated twice, and counted once: the one there is, is told of.
        (asks("10"), asks("10")),
        # Of nothing, and to what is held already.
        (asks("10"), asks("0")),
        (asks("10"), asks("0", kind=IntentKind.TARGET_QUANTITY)),
    ],
    ids=["twice", "of nothing", "held already"],
)
def test_what_comes_to_nothing_is_not_told_of_as_refused(asked: tuple[Intent, Intent]) -> None:
    """Beside an order that is made, and is all there is to tell of."""

    first, second = asked
    second = replace(second, instrument=OTHER.asset_id) if second != first else second
    data = [*quotes(OTHER, (2.0, "100")), *quotes(SHARE, *FLAT)]
    strategy = told(Asks, {("quote", 3.0): (first, second)}, data=data)
    assert [each[1] for each in strategy.heard] == ["accepted", "fill", "filled"]


def _two(plans: Mapping[str, Mapping[tuple[str, float], tuple[Intent, ...]]], **given: Any) -> Any:
    """What each of two strategies heard, each with its own plan, through every driver."""

    kept: dict[str, Asks] = {}

    def make() -> dict[str, Asks]:
        kept.update({sid: Asks(plan) for sid, plan in plans.items()})
        return dict(kept)

    inputs = book(
        [SHARE, OTHER], quotes(SHARE, *FLAT), make, capital={"A": D(50_000), "B": D(50_000)},
        subscriptions=("quotes", "fills", "orders"), timing=FillTiming.NEXT_EVENT, **given,
    )  # fmt: skip
    inputs.uninterrupted()
    heard = {sid: list(each.heard) for sid, each in kept.items()}
    # Whatever is told at one instant of one order is told under a name of its own.
    assert all(len(set(each.ids)) == len(each.ids) for each in kept.values())
    through_every_driver(inputs)
    return heard


def test_an_order_refused_for_two_strategies_is_told_to_both() -> None:
    heard = _two(
        {
            "A": {("quote", 3.0): (asks("5", sid="A"),), ("quote", 5.0): (asks("-5", sid="A"),)},
            "B": {("quote", 5.0): (asks("-5", sid="B"),)},
        },
        configure=_long_only,
    )
    for sid in ("A", "B"):
        ((at, _, reason),) = [each for each in heard[sid] if each[1] == "rejected"]
        assert at == 5.0 and "Long-only" in reason


def test_a_cancel_the_run_cannot_make_tells_where_the_order_stands() -> None:
    """Theirs together: it stays, and only the one that asked is told why."""

    bid = OrderTerms.limit(D(90), GTC)
    heard = _two(
        {
            "A": {
                ("quote", 3.0): (asks("5", sid="A", terms=bid),),
                ("quote", 5.0): (asks("0", sid="A", kind=IntentKind.CANCEL), asks("1", sid="A")),
            },
            "B": {("quote", 3.0): (asks("5", sid="B", terms=bid),)},
        }
    )
    said = [each for each in heard["A"] if each[0] == 5.0 and each[1] == "accepted" and each[2]]
    assert len(said) == 1 and "netted with another strategy's" in said[0][2]
    assert not [each for each in heard["B"] if each[1] != "fill" and each[2]]


# --------------------------------------------------------------------------- #
# While it is still to be told
# --------------------------------------------------------------------------- #


def _paused() -> Any:
    """Stopped after the fill's record, the refusal of the stop behind it untold."""

    inputs = family(
        [SHARE], quotes(SHARE, *FLAT), lambda: Protects(1_000),
        subscriptions=("quotes", "fills", "orders"), timing=FillTiming.NEXT_EVENT,
        configure=_largest(100),
    )  # fmt: skip
    return inputs, inputs.paused(3)


def test_news_still_to_tell_is_saved_and_told_after_a_restart() -> None:
    inputs, paused = _paused()
    (news,) = paused.run.pipeline.execution.untold
    assert (news.refused, news.reason) == (
        SHARE.asset_id,
        "Rejected due to 1 constraint violations.",
    )
    text = serialize(capture_replay(paused))
    pipeline = deserialize(text)["run"]["pipeline"]
    # Version 11, for it names the limit as well (v4.5); news that names none is version 10's.
    assert pipeline["schema_version"] == 11 and len(pipeline["execution"]["untold"]) == 1
    restored = replay_from_primitives(deserialize(text))
    assert serialize(restored) == text
    resumed = inputs.resumed(restored)
    whole = inputs.uninterrupted()
    from alphalab.lifecycle import digest_run

    assert digest_run(resumed).result_id == digest_run(whole).result_id
    # And a run with none to tell is written as it was before any was kept.
    assert "untold" not in serialize(capture_replay(inputs.paused(2)))


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        ({"refused": ""}, "does not hold order"),
        ({"contributions": []}, "nobody asked for"),
        ({"execution_id": "X", "refused": ""}, "does not hold order"),
        ({"order_id": "the entry", "execution_id": "X", "refused": ""}, "has not booked"),
        ({"order_id": "the entry"}, "holds order"),
        ({"refused": "", "breached": [["PositionLimit", "9", "5"]]}, "is of no request refused"),
    ],
)
def test_news_of_nothing_the_run_holds_is_refused(entry: dict[str, Any], why: str) -> None:
    inputs, paused = _paused()
    payload = deserialize(serialize(capture_replay(paused)))
    pipeline = payload["run"]["pipeline"]
    if entry.get("order_id") == "the entry":
        entry = {**entry, "order_id": pipeline["oms"]["orders"][0]["order_id"]["value"]}
    del pipeline["execution"]["untold"][0]["breached"]
    pipeline["execution"]["untold"][0].update(entry)
    with pytest.raises(StateDecodeError, match=why):
        inputs.resumed(replay_from_primitives(payload))


def test_a_version_that_cannot_hold_news_is_not_read_with_any() -> None:
    inputs, paused = _paused()
    payload = deserialize(serialize(capture_replay(paused)))
    payload["run"]["pipeline"]["schema_version"] = 8
    with pytest.raises(StateDecodeError):
        inputs.resumed(replay_from_primitives(payload))
