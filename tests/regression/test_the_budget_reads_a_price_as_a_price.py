"""An instrument in another currency is held to the budget at its price, not at its cents.

V44-F39. A run that settles several currencies reads each price in its budget's: to
size a target weight, to hold a strategy to its ceiling, and to count what an order
commits. The conversion was money's, rounded to the budget currency's cents, and then
multiplied by the quantity. At 0.0067 dollars a yen, a weight worth 100,000 dollars bought
100,500 dollars of a share at 150 yen, 134,000 of one at 2 and 67,000 of one at 1; one
at half a yen divided by zero and ended the run; and any number of those committed
nothing, whatever the budget. A price is not money and is not rounded, which is how
the risk gate always read it.

It also converted every price the run had seen, whatever the batch was for (V44-F38): a
strategy trading one of a thousand foreign shares paid for a thousand conversions.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation import AllocationEngine
from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.allocation.events import BudgetExceeded
from alphalab.allocation.sizing import FixedQuantitySizing
from alphalab.allocation.state import AllocationState
from alphalab.core.enums import AssetType
from alphalab.execution.costs import FREE
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument import InstrumentRecord
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates, MissingRateError, StaleRateError
from alphalab.risk import OrderSizeLimit
from alphalab.runtime._pipeline import routing
from alphalab.runtime._pipeline.instruments import _currency_of
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineResult,
    ExecutionPipelineState,
    ExecutionRouting,
)
from alphalab.runtime.snapshot import RuntimeObjects, capture, from_primitives, restore
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    context_factory,
    permissive_risk_limits,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
FREELY = ExecutionSimulator(cost_model=FREE)
SHARE = InstrumentRecord("6758", AssetType.EQUITY, "XTKS", "JPY")
HOME = InstrumentRecord("ACME", AssetType.EQUITY, "XNYS", "USD")
YEN = FxRate("JPY", "USD", D("0.0067"), 1.0, "T")
BACK = FxRate("USD", "JPY", D("149.25"), 1.0, "T")


class _Asks(BaseStrategy):
    """``target`` of whatever is quoted, as ``kind`` states it."""

    def __init__(self, target: Decimal, kind: IntentKind) -> None:
        self.target = target
        self.kind = kind

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        seen = event.quote
        given = {"timestamp": seen.timestamp, "kind": self.kind}
        return (Intent("R", seen.asset_id, self.target, **given),)


def _started(
    strategy: BaseStrategy,
    records: Iterable[InstrumentRecord] = (SHARE, HOME),
    yen_bought_for: str = "500000",
    budget: Mapping[str, Any] | None = None,
    **changes: Any,
) -> ExecutionPipelineState:
    base, limits = pipeline_config("R", simulator=FREELY), permissive_risk_limits()
    config = replace(
        base,
        also_settles=frozenset({"JPY"}),
        budget=replace(base.budget.in_currency("USD"), **(budget or {})),
        risk_limits=replace(limits, order_size=OrderSizeLimit(D("1E+12"), D("1E+12"))),
        instruments=registry_of(*records),
        **changes,
    )
    state = ExecutionPipeline.initialize(config, running_strategy_state("R", strategy), 1.0)
    state, _ = ExecutionPipeline.convert_cash(
        state, D(yen_bought_for), "USD", "JPY", FxRates.of([YEN, BACK]), 1.5
    )
    return state


def _quoted(
    state: ExecutionPipelineState,
    price: str,
    at: float = 10.0,
    record: InstrumentRecord = SHARE,
    rates: FxRates | None = None,
) -> ExecutionPipelineResult:
    observed = replace(quote(record.asset_id, at, D(price)), currency=record.currency)
    rates = FxRates.of([YEN, BACK]) if rates is None else rates
    return ExecutionPipeline.process_quote(state, observed, context_factory, rates=rates)


# --------------------------------------------------------------------------- #
# A price is not rounded
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("price", ["5000", "150", "2", "1", "0.5", "0.037"])
def test_a_target_weight_buys_that_weight(price: str) -> None:
    """Of a million dollars, a tenth: to the quantity's last digit, whatever a share costs."""

    result = _quoted(_started(_Asks(D("0.1"), IntentKind.TARGET_WEIGHT)), price)
    (request,) = result.order_requests
    each = D(price) * YEN.rate
    assert request.quantity * each <= D(100000) < (request.quantity + D("0.000001")) * each


def test_an_order_commits_what_it_is_worth() -> None:
    """Three tenths of the budget, reserved for an order that waits at its venue."""

    state = _started(_Asks(D(89552239), IntentKind.DELTA), routing=ExecutionRouting.EXTERNAL)
    result = _quoted(state, "0.5")
    (request,) = result.order_requests
    worth = D(89552239) * D("0.5") * YEN.rate
    assert result.state.allocation.reservations[request.order_id] == worth == D("300000.00065")


def test_a_budget_refuses_more_than_it_holds_of_something_worth_less_than_a_cent() -> None:
    state = _started(_Asks(D(400000000), IntentKind.DELTA))
    result = _quoted(state, "0.5")
    assert result.order_requests == () and not result.fills
    refused = result.state.allocation.events[-1]
    assert isinstance(refused, BudgetExceeded)
    assert refused.requested_notional == D(1340000)


def test_a_strategys_ceiling_counts_what_it_is_worth() -> None:
    ceilings = {"strategy_budgets": {"R": D(200000)}, "enforce_strategy_budgets": True}
    quantity = D(40000000)  # 134,000 dollars of it
    state = _started(_Asks(quantity, IntentKind.DELTA), budget=ceilings)
    first = _quoted(state, "0.5")
    assert first.state.portfolio.positions[SHARE.asset_id].quantity == quantity
    assert first.state.allocation.strategy_capital["R"].committed == D(134000)
    second = _quoted(first.state, "0.5", at=11.0)
    assert second.order_requests == ()
    assert second.state.portfolio.positions[SHARE.asset_id].quantity == quantity


def test_a_run_in_one_currency_reads_its_own_prices() -> None:
    """Nothing is converted, so nothing was rounded: a tenth of a cent is what it was."""

    record = replace(HOME, symbol="PENNY")
    base = pipeline_config("R", simulator=FREELY)
    config = replace(base, instruments=registry_of(record))
    strategy = _Asks(D("0.1"), IntentKind.TARGET_WEIGHT)
    state = ExecutionPipeline.initialize(config, running_strategy_state("R", strategy), 1.0)
    (request,) = _quoted(state, "0.001", record=record, rates=NO_RATES).order_requests
    assert request.quantity == D(100000000)


# --------------------------------------------------------------------------- #
# Only what the batch is for is converted, and every rate is still asked for
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("names", [10, 60])
def test_a_batch_converts_its_own_prices_alone(names: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """And looks up the currency of what was priced since the last one, not of every asset."""

    looked_up = Counter[str]()

    def counted(registry: Any, asset_id: str) -> str | None:
        looked_up[asset_id] += 1
        return _currency_of(registry, asset_id)

    records = [InstrumentRecord(f"J{i}", AssetType.EQUITY, "XTKS", "JPY") for i in range(names)]
    state = _started(_Asks(D(1), IntentKind.DELTA), records)
    for step, record in enumerate(records):
        state = _quoted(state, "150", 10.0 + step, record).state

    monkeypatch.setattr(routing, "_currency_of", counted)
    budget_prices, given = routing._budget_prices, []

    def kept(*args: Any) -> Mapping[str, Decimal]:
        given.append(budget_prices(*args))
        return given[-1]

    monkeypatch.setattr(routing, "_budget_prices", kept)
    for step, record in enumerate(records[:5]):
        state = _quoted(state, "160", 100.0 + step, record).state
    assert given == [{record.asset_id: D("1.0720")} for record in records[:5]]
    assert set(looked_up) == {record.asset_id for record in records[:5]}


OTHERS = tuple(
    InstrumentRecord(f"X-{currency}", AssetType.EQUITY, "XTKS", currency)
    for currency in ("CHF", "SEK", "NOK")
)


def _priced_abroad() -> ExecutionPipelineState:
    """A run that settles francs and kronor, and has priced a share in each of three."""

    state = _started(_Asks(D(0), IntentKind.CANCEL), (HOME, *OTHERS))
    state = _started_again(state, frozenset({"JPY", "CHF", "SEK"}))
    known = FxRates.of([FxRate(c, "USD", D(1), 1.0, "T") for c in ("CHF", "SEK")])
    for step, record in enumerate(OTHERS):
        state = _quoted(state, "10", 10.0 + step, record, known).state
    return state


def _started_again(
    state: ExecutionPipelineState, settles: frozenset[str]
) -> ExecutionPipelineState:
    config = replace(state.config, also_settles=settles)
    strategy = running_strategy_state("R", _Asks(D(1), IntentKind.DELTA))
    return ExecutionPipeline.initialize(config, strategy, 1.0)


def test_every_currency_priced_needs_its_rate_whatever_the_batch_is_for() -> None:
    """In the order they were first priced, and none for one this run does not settle."""

    state = _priced_abroad()
    francs, kronor = (FxRate(currency, "USD", D(1), 1.0, "T") for currency in ("CHF", "SEK"))
    for rates, missing in (([], "CHF/USD"), ([kronor], "CHF/USD"), ([francs], "SEK/USD")):
        for _ in range(2):  # asked again, it is refused again
            with pytest.raises(MissingRateError, match=f"No rate for {missing}"):
                _quoted(state, "100", 20.0, HOME, FxRates.of(rates))
    assert _quoted(state, "100", 20.0, HOME, FxRates.of([francs, kronor])).fills


def test_a_rate_too_old_to_use_is_refused_too() -> None:
    state = _quoted(_started(_Asks(D(1), IntentKind.DELTA)), "150").state
    old = FxRates.of([YEN, BACK], max_age_seconds=5.0)
    with pytest.raises(StaleRateError):
        _quoted(state, "100", 60.0, HOME, old)


def test_a_restored_run_asks_for_the_same_rates() -> None:
    """Its prices are a dictionary until its first event, and nothing is kept beside them."""

    state = _priced_abroad()
    restored = restore(
        from_primitives(deserialize(serialize(capture(state)))),
        RuntimeObjects(
            sizing_model=state.config.sizing_model,
            simulator=state.config.simulator,
            strategies={"R": _Asks(D(1), IntentKind.DELTA)},
            instruments=state.config.instruments,
        ),
    )
    intents = (Intent("R", OTHERS[1].asset_id, D(1), timestamp=20.0),)
    rates = FxRates.of(
        [FxRate("CHF", "USD", D("1.1"), 1.0, "T"), FxRate("SEK", "USD", D("0.1"), 1.0, "T")]
    )
    for each in (state, restored):
        prices = routing._budget_prices(each, intents, each.market_prices, rates, 20.0)
        assert prices == {OTHERS[1].asset_id: D("1.0")}
        with pytest.raises(MissingRateError, match="No rate for CHF/USD"):
            routing._budget_prices(each, intents, each.market_prices, NO_RATES, 20.0)


def test_what_is_settled_is_read_from_the_run_asked_about() -> None:
    """The same prices, held by a run configured to settle one currency fewer."""

    state = _priced_abroad()
    intents = tuple(Intent("R", record.asset_id, D(1), timestamp=20.0) for record in OTHERS)
    rates = FxRates.of([FxRate(c, "USD", D(1), 1.0, "T") for c in ("CHF", "SEK", "NOK")])
    fewer = replace(state, config=replace(state.config, also_settles=frozenset({"JPY", "SEK"})))
    for each, priced in ((state, OTHERS[:2]), (fewer, OTHERS[1:2]), (state, OTHERS[:2])):
        prices = routing._budget_prices(each, intents, each.market_prices, rates, 20.0)
        assert set(prices) == {record.asset_id for record in priced}


# --------------------------------------------------------------------------- #
# A multiplier scales the batch's own prices
# --------------------------------------------------------------------------- #


class _ReadByKey(Mapping[str, Decimal]):
    """Prices that may be looked up and not walked."""

    def __init__(self, prices: Mapping[str, Decimal]) -> None:
        self.prices = prices

    def __getitem__(self, asset_id: str) -> Decimal:
        return self.prices[asset_id]

    def __iter__(self) -> Iterator[str]:
        raise AssertionError("every price was read for one instrument's multiplier")

    def __len__(self) -> int:
        return len(self.prices)


def test_a_multiplier_reads_the_batchs_own_prices() -> None:
    """Two contracts at 4,000 on fifty units each, beside a share at 100."""

    budget = CapitalBudget(global_capital=D(1000000), maximum_exposure=D(1000000))
    prices = _ReadByKey({"FUTURE": D(4000), "SHARE": D(100), "ANOTHER": D(7)})
    state, requests = AllocationEngine.allocate(
        AllocationState(budget),
        (
            Intent("R", "FUTURE", D(2), timestamp=1.0),
            Intent("R", "SHARE", D(3), timestamp=1.0),
            Intent("R", "UNPRICED", D(5), timestamp=1.0),
            Intent("R", "ANOTHER", D("0.01"), kind=IntentKind.TARGET_WEIGHT, timestamp=1.0),
        ),
        prices,
        FixedQuantitySizing(),
        AllocationConstraints(allow_shorting=True, enforce_integer_quantities=False),
        1.0,
        multipliers={"FUTURE": D(50)},
    )
    reserved = {each.asset_id: state.reservations[each.order_id] for each in requests}
    assert reserved.pop("ANOTHER") == D("9999.999996")  # 1,428.571428 of it, at 7
    assert reserved == {"FUTURE": D(400000), "SHARE": D(300), "UNPRICED": D(0)}
