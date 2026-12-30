"""A run is not asked, record after record, about what it does not declare (v4.4, V44-F79).

Each thing v4.4 lets a run declare -- margin, a dealer's agreement, orders that are
alternatives, an instruction for a step's end -- brought a question with it, and every
record of every run was asked it: some thirty calls a record that all answered no, and a
step that cost a twentieth more than the one FUT-054's bound was met with. A run that
declares nothing answers them all at once. These tests hold the shortcuts to what they
skip: that a plain run is asked none of it, that the answer would have been nothing, and
that a run which declares only one of them is still asked.
"""

from __future__ import annotations

import copy
import pickle
import sys
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from types import CodeType
from typing import Any

import pytest

from alphalab.allocation import engine as allocation_engine
from alphalab.backtesting import BacktestEngine
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import OrderType
from alphalab.market.events import QuoteReceived
from alphalab.portfolio.agreements import FxCloseOut, FxMarginAgreement, FxMarginRate, FxNetting
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.fx import NO_RATES
from alphalab.portfolio.ledger import TransactionLedger
from alphalab.runtime._pipeline import (
    alternatives,
    calendars,
    exercises,
    fx_margin_calls,
    margin_calls,
    payments,
    records,
    reports,
    risk_checks,
)
from alphalab.runtime._pipeline.common import _NO_ROUTING, _NOT_ORDERS
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.strategy import validation
from alphalab.strategy.events import Intent, IntentKind, Leg
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.validation import validate_intent
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    running_strategy_state,
    scripted_run,
)

STRATEGY = "00000000-0000-4000-8000-000000000079"
ASSET = "00000000-0000-4000-8000-00000000007a"

#: What a run that declares nothing need not be asked, and what each question is about.
QUESTIONS: dict[str, Callable[..., Any]] = {
    "a recalled short": margin_calls._buy_ins,
    "a dealer's margin": fx_margin_calls._fx_margin_calls,
    "the account's margin": margin_calls._margin_call,
    "an unfixed NDF": calendars._require_ndfs_fixed,
    "an instruction for the step's end": exercises._instructed_at_the_end,
    "a set of alternatives": alternatives._set_asked,
    "what an order is judged in place of": alternatives._aside,
    "what works of a set": alternatives._alternatives_working,
    "a purchase on margin": payments._purchased_on_margin,
    "a purchase on what is lent": reports._spends_what_is_lent,
    "another instrument's market": records._own_market,
    "what a purchase past a short pays": risk_checks._payment,
}


def _entered(run: Callable[[], object]) -> set[CodeType]:
    """The code of every function of the library that ``run`` entered."""

    entered: set[CodeType] = set()
    monitoring = sys.monitoring

    def started(code: CodeType, offset: int) -> None:
        if "alphalab" in code.co_filename:
            entered.add(code)

    tool = next(each for each in (3, 4) if monitoring.get_tool(each) is None)
    monitoring.use_tool_id(tool, "functions-entered")
    try:
        monitoring.register_callback(tool, monitoring.events.PY_START, started)
        monitoring.set_events(tool, monitoring.events.PY_START)
        run()
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.PY_START, None)
        monitoring.free_tool_id(tool)
    return entered


def _plain() -> Any:
    mids = [Decimal("100") + Decimal(i % 5) for i in range(16)]
    plan = {4.0: Decimal(3), 7.0: Decimal(-2), 11.0: Decimal(1), 14.0: Decimal(-2)}
    return scripted_run(plan, mids, STRATEGY, ASSET)


def test_a_run_that_declares_nothing_is_asked_none_of_it() -> None:
    config, dataset, strategies = _plain()
    results: list[Any] = []
    entered = _entered(
        lambda: results.append(BacktestEngine.run(config, dataset, strategies, context_factory))
    )
    assert len(results[0].fills) == 4, "it bought and sold"
    assert risk_checks._risk_decision.__code__ in entered, "and the functions entered were seen"
    asked = [about for about, question in QUESTIONS.items() if question.__code__ in entered]
    assert not asked, f"a run that declares none of it was asked about {asked}"


def _stepped(**account: Any) -> tuple[Any, QuoteReceived]:
    """A run that declares no instrument after one quote, and its next quote's event."""

    config = pipeline_config(STRATEGY)
    config = replace(config, account=replace(config.account, **account))
    strategies = running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, {}))
    state = ExecutionPipeline.initialize(config, strategies, 1.0)
    first = ExecutionPipeline.process_quote(
        state, quote(ASSET, 2.0, Decimal("100")), context_factory
    )
    return first.state, QuoteReceived("e-2", 3.0, quote(ASSET, 3.0, Decimal("101")))


@pytest.mark.parametrize(
    "question", [margin_calls._buy_ins, fx_margin_calls._fx_margin_calls, margin_calls._margin_call]
)
def test_what_is_skipped_would_have_changed_nothing(question: Callable[..., Any]) -> None:
    state, event = _stepped()
    after, routed = question(state, event, NO_RATES)
    assert after is state
    assert routed is _NO_ROUTING


AGREED = FxMarginAgreement(
    dealer="Dealer",
    currency="USD",
    rates=(FxMarginRate("EUR", "USD", Decimal("0.05"), Decimal("0.03")),),
    netting=FxNetting.PAIR,
    threshold=Decimal("0"),
    dealer_threshold=None,
    minimum_transfer=Decimal("0"),
    rounding=Decimal("1"),
    close_out=FxCloseOut.NONE,
)


def test_a_run_with_a_dealer_declares_its_instruments() -> None:
    """So one that declares none has no dealer whose margin is to be asked about."""

    with pytest.raises(RuntimeValidationError, match="declares no instrument registry"):
        _stepped(agreements=(AGREED,))


# --- the kinds of an intent ----------------------------------------------------------


def test_every_kind_is_an_order_or_an_instruction() -> None:
    """Asked one way where an order is expected and the other where an instruction is."""

    assert len(validation._ORDERS) + len(_NOT_ORDERS) == len(IntentKind)
    assert {*validation._ORDERS, *_NOT_ORDERS} == set(IntentKind)


WORDS = {
    IntentKind.EXERCISE: "S's exercise of 2 ABC is not an order and is not allocated: the "
    "execution pipeline carries it out (ExecutionPipeline routes it before allocation).",
    IntentKind.CANCEL: "S's cancel in ABC is not an order and is not allocated: the execution "
    "pipeline carries it out.",
    IntentKind.ELECT: "S's election in ABC is not an order and is not allocated: the execution "
    "pipeline records it.",
    IntentKind.AMEND: "S's amend in ABC is not an order and is not allocated: the execution "
    "pipeline carries it out.",
    IntentKind.PACKAGE: "S's package ABC is not one order and is not allocated whole: the "
    "execution pipeline allocates its legs.",
    IntentKind.CAPITAL: "S's capital for ABC is not an order and is not allocated: the "
    "execution pipeline sets it.",
    IntentKind.PUBLISH: "S's publication on ABC is not an order and is not allocated: the "
    "execution pipeline carries it out.",
    IntentKind.WAKE: "S's wake ABC is not an order and is not allocated: the execution pipeline "
    "carries it out.",
    IntentKind.CONVERT: "S's conversion of 2 ABC is not an order and is not allocated: the "
    "execution pipeline carries it out.",
}


def _intent(kind: IntentKind) -> Intent:
    return Intent("S", "ABC", Decimal("2"), Decimal("1"), kind=kind)


@pytest.mark.parametrize("kind", _NOT_ORDERS)
def test_an_instruction_allocation_is_handed_is_refused_in_the_same_words(kind: IntentKind) -> None:
    """The words are in the run's events, so in what a run is identified by."""

    intent = _intent(kind)
    assert allocation_engine._not_an_order(intent) == WORDS[kind]


@pytest.mark.parametrize("kind", validation._ORDERS)
def test_an_order_of_any_kind_is_still_refused_legs(kind: IntentKind) -> None:
    legs = (Leg("ABC", Decimal("1")), Leg("DEF", Decimal("-1")))
    whole = _intent(kind)
    validate_intent(whole)
    with pytest.raises(InvalidIntentError, match="Only a package intent has legs"):
        validate_intent(replace(whole, legs=legs))


def test_an_instruction_is_still_held_to_its_own_rules() -> None:
    priced = OrderTerms(OrderType.LIMIT, limit_price=Decimal("10"))
    amount = _intent(IntentKind.CAPITAL)
    validate_intent(amount)
    with pytest.raises(InvalidIntentError, match="is not an order and states no order terms"):
        validate_intent(replace(amount, terms=priced))


# --- what a ledger knows of its accruals ---------------------------------------------


def test_a_ledger_that_has_grown_says_nothing_has_asked() -> None:
    """Said once, where looking for what is not there cost as much as writing the entry."""

    portfolio = PortfolioEngine.apply_deposit(_stepped()[0].portfolio, Decimal("10"), "USD", 5.0)
    ledger = portfolio.ledger
    assert ledger._accruals is None
    assert ledger._accruals_of("nothing") == ()
    assert ledger._accruals is not None, "asked once, it knows"

    # A copy, or one read back, is a new ledger: it knows nothing, and grows as one does.
    entry = ledger.transactions[-1]
    for again in (copy.copy(ledger), pickle.loads(pickle.dumps(ledger)), TransactionLedger()):
        assert not hasattr(again, "_accruals")
        grown = again.append(entry)
        assert grown._accruals is None
        assert grown.transactions[-1] == entry
        assert grown._accruals_of("nothing") == ()
