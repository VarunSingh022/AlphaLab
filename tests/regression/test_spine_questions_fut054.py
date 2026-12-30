"""Questions a configuration already answers, and zeros written once (v4.4, FUT-054, D-16).

Three things a record paid for and nothing read: ``Decimal("0")`` parsed again at
each of some twenty comparisons and starting sums; the set of settlement
currencies built to ask whether there are two; a union of types built to ask what
a timestamp is. The zeros are now one value a module, the questions asked of the
configuration as it stands. These tests hold the answers -- the zeros to the
digit, since a zero's exponent reaches the identities -- and count that a record
parses no decimal literal at all, so one written back into the path is seen.
"""

from __future__ import annotations

import importlib
import random
import sys
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from types import CodeType
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.currency_units import CurrencyUnits
from alphalab.execution.fill import FillStatus
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.exceptions import MixedCurrencyValuationError
from alphalab.portfolio.fx import NO_RATES, FxConversion, FxRate, FxRates, MissingRateError
from alphalab.portfolio.money import ZERO_MONEY
from alphalab.runtime._pipeline.reports import _require_settlement_currency
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.strategy.events import Intent
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.validation import validate_intent
from tests.integration.harness import ScriptedStrategy as Scripted
from tests.integration.harness import (
    context_factory,
    pipeline_config,
    running_strategy_state,
    scripted_run,
)

STRATEGY = "00000000-0000-4000-8000-000000000056"
ASSET = "00000000-0000-4000-8000-000000000057"

# --- a decimal literal is parsed when its module is imported, not when a record is run --


def _decimals_parsed(run: Callable[[], object]) -> dict[str, int]:
    """How many times each line of the library read a ``Decimal`` from text while ``run`` ran."""

    parsed: dict[str, int] = {}
    monitoring = sys.monitoring

    def called(code: CodeType, offset: int, callee: object, first: object) -> None:
        if callee is Decimal and type(first) is str and "alphalab" in code.co_filename:
            where = f"{code.co_filename.rsplit('alphalab/', 1)[-1]}:{code.co_name}"
            parsed[where] = parsed.get(where, 0) + 1

    tool = next(each for each in (3, 4) if monitoring.get_tool(each) is None)
    monitoring.use_tool_id(tool, "decimals-parsed")
    try:
        monitoring.register_callback(tool, monitoring.events.CALL, called)
        monitoring.set_events(tool, monitoring.events.CALL)
        run()
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.CALL, None)
        monitoring.free_tool_id(tool)
    return parsed


def _backtest(records: int) -> Callable[[], object]:
    """A run that opens, adds to, cuts, closes and turns round a position, a trade a record."""

    steps = [Decimal(units) for units in (10, 5, -7, -8, -3, 3)]
    plan = {2.0 + index: steps[index % len(steps)] for index in range(records)}
    mids = [Decimal("100") + Decimal(index % 7) / 4 for index in range(records)]
    config, dataset, state = scripted_run(plan, mids, STRATEGY, ASSET)
    return lambda: BacktestEngine.run(config, dataset, state, context_factory)


def test_a_record_parses_no_decimal_literal() -> None:
    fewer, more = _backtest(24), _backtest(60)
    fewer(), more()  # what is read once a process, or once a run, is not a record's

    few, many = _decimals_parsed(fewer), _decimals_parsed(more)

    grown = {where: count - few.get(where, 0) for where, count in many.items()}
    grown = {where: count for where, count in grown.items() if count}
    assert grown == {}, "a literal parsed on every record: name it once in its module"


def test_the_count_sees_a_literal_parsed() -> None:
    """The guard's own proof: one read from text in a library file is counted, and only that."""

    library = compile("Decimal('1.5'); Decimal(2)", "/x/alphalab/portfolio/made_up.py", "exec")
    elsewhere = compile("Decimal('1.5')", "/x/a_strategy/of_mine.py", "exec")

    assert _decimals_parsed(lambda: exec(library, {"Decimal": Decimal})) == {
        "portfolio/made_up.py:<module>": 1
    }
    assert _decimals_parsed(lambda: exec(elsewhere, {"Decimal": Decimal})) == {}


@pytest.mark.parametrize(
    ("module", "name", "text"),
    [
        ("allocation.budget", "_ZERO_MONEY", "0.00"),
        ("allocation.engine", "_ZERO", "0"),
        ("allocation.engine", "_ZERO_MONEY", "0.00"),
        ("analytics.attribution", "_ZERO_MONEY", "0.00"),
        ("analytics.engine", "_ZERO", "0"),
        ("core.contribution", "_ZERO", "0"),
        ("core.fill", "_ZERO", "0"),
        ("core.trade", "_ZERO", "0"),
        ("execution.validation", "_ZERO", "0"),
        ("market.validation", "_ZERO", "0"),
        ("oms.order", "_ZERO", "0"),
        ("portfolio.engine", "_ZERO", "0"),
        ("portfolio.position", "_ZERO", "0"),
        ("risk.validation", "_ZERO", "0"),
        ("runtime._pipeline.records", "_NOTHING_REALIZED", "0.00"),
        ("runtime._pipeline.reports", "_ZERO", "0"),
        ("runtime._pipeline.risk_checks", "_ZERO", "0"),
    ],
)
def test_each_zero_is_written_as_the_literal_it_replaced(module: str, name: str, text: str) -> None:
    """``0`` and ``0.00`` are equal and are not the same figure: one is a unit, one is money."""

    zero = getattr(importlib.import_module(f"alphalab.{module}"), name)

    assert type(zero) is Decimal and str(zero) == text


# --- an accumulation as one figure ------------------------------------------------------

RATES = FxRates.of(
    [
        FxRate("EUR", "USD", Decimal("1.0823"), 1.0, "test"),
        FxRate("JPY", "USD", Decimal("0.0067"), 1.0, "test"),
        FxRate("USD", "EUR", Decimal("0.924"), 1.0, "test"),
        FxRate("JPY", "EUR", Decimal("0.0062"), 1.0, "test"),
    ]
)


def _summed(
    held: CurrencyAmounts, currency: str, rates: FxRates, units: CurrencyUnits | None = None
) -> tuple[Decimal, tuple[FxConversion, ...]]:
    """What ``total_in`` answered until v4.4: every currency read in turn."""

    total, performed = ZERO_MONEY, []
    for each, amount in held.amounts.items():
        if each == currency:
            total += amount
        elif amount != ZERO_MONEY:
            conversion = rates.convert(amount, each, currency, None, units=units)
            total += conversion.converted
            performed.append(conversion)
    return total, tuple(performed)


@pytest.mark.parametrize("seed", range(40))
def test_an_accumulation_in_one_currency_is_the_sum_it_was(seed: int) -> None:
    draw = random.Random(seed)
    currencies = draw.sample(("USD", "EUR", "JPY"), draw.choice((0, 1, 1, 1, 2, 3)))
    amounts = {
        each: Decimal(draw.randrange(-9000, 9000)).scaleb(-draw.choice((0, 1, 2, 5)))
        for each in currencies
    }
    held = CurrencyAmounts(amounts)
    for currency in ("USD", "EUR"):
        total, performed = held.total_in(currency, RATES)
        expected, conversions = _summed(held, currency, RATES)
        assert (str(total), performed) == (str(expected), conversions)


def test_a_loss_of_nothing_totals_nothing() -> None:
    """Summed from nothing, as every accumulation is: ``-0.00`` is never a total."""

    total, performed = CurrencyAmounts({"USD": Decimal("-0.00")}).total_in("USD")

    assert (str(total), performed) == ("0.00", ())


def test_one_currency_asked_for_in_another_is_converted_or_refused() -> None:
    """There being only one is not enough: it must be the one asked for."""

    held = CurrencyAmounts({"EUR": Decimal("100")})

    assert held.total_in("USD", RATES)[0] == Decimal("108.23")
    with pytest.raises(MixedCurrencyValuationError, match=r"holds \['EUR'\]"):
        held.total_in("USD", NO_RATES)
    with pytest.raises(MissingRateError):
        held.total_in("JPY", RATES)
    assert CurrencyAmounts({"EUR": Decimal("0.00")}).total_in("USD") == (ZERO_MONEY, ())


# --- the currencies a pipeline settles --------------------------------------------------


@pytest.mark.parametrize("also", [(), ("USD",), ("EUR",), ("USD", "EUR"), ("EUR", "JPY")])
def test_two_currencies_are_two_and_one_named_twice_is_one(also: tuple[str, ...]) -> None:
    config = replace(pipeline_config(STRATEGY), also_settles=frozenset(also))

    assert config.is_multi_currency is (len(config.settlement_currencies) > 1)
    assert config.is_multi_currency is bool(set(also) - {"USD"})


def test_a_report_is_taken_in_every_currency_settled_and_refused_in_any_other() -> None:
    base = pipeline_config(STRATEGY)
    config = replace(
        base,
        also_settles=frozenset({"JPY", "EUR"}),
        budget=replace(base.budget, currency="USD"),
    )
    state = ExecutionPipeline.initialize(
        config, running_strategy_state(STRATEGY, Scripted(STRATEGY, ASSET, {})), 1.0
    )
    run = _backtest(1)()
    report = run.run.pipeline.execution.history[0]  # type: ignore[attr-defined]
    assert report.status is FillStatus.FULL_FILL

    for settled in ("USD", "EUR", "JPY"):
        _require_settlement_currency(state, replace(report, currency=settled))
    with pytest.raises(RuntimeValidationError, match="settles in 'EUR', 'JPY', 'USD'") as refused:
        _require_settlement_currency(state, replace(report, currency="GBP"))
    assert "denominated in 'GBP'" in str(refused.value)


# --- an intent's instant ----------------------------------------------------------------


@pytest.mark.parametrize(
    "instant", [True, False, float("nan"), float("inf"), "1", None, Decimal("1"), 1j]
)
def test_an_instant_that_is_not_one_is_refused(instant: Any) -> None:
    with pytest.raises(InvalidIntentError, match="must be a finite instant"):
        validate_intent(Intent(STRATEGY, ASSET, Decimal("1"), timestamp=instant))


@pytest.mark.parametrize("instant", [0, 0.0, 1, 1.5, 10**12, -1.0, -1_268_193_600.0])
def test_a_whole_or_a_fractional_instant_is_taken(instant: float) -> None:
    validate_intent(Intent(STRATEGY, ASSET, Decimal("1"), timestamp=instant))
