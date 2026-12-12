"""A rebalancing strategy across currencies: prices converted at stated spot rates (v4.3, ADR-0077).

* **By the pair's declared terms.** A pair quoted in the strategy's currency
  multiplies; one quoted the other way divides. Nothing is read from a symbol.
* **Weights and targets in one currency.** A dollar strategy holding a
  dollar, a sterling and a yen share sizes each target at its converted price,
  and the view a model reads carries the converted prices and the rates.
* **Refused, by name**: an asset in a currency the conversion does not state;
  a record named for a currency that is not its spot pair with the
  strategy's. A slice where a stated rate has no price does not rebalance.
* **Without a conversion** the strategy is what it was: one currency.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pytest

from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.order_terms import MARKET
from alphalab.conventions.business_days import BusinessDayConvention, Tenor
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExposureRange,
    MinimumVariance,
    SolverSettings,
    WeightBounds,
)
from alphalab.rebalancing import (
    CurrencyConversion,
    DriftTrigger,
    FixedCapital,
    RebalanceExecution,
    RebalanceView,
    RebalancingInputError,
    RebalancingStrategy,
)
from alphalab.strategy import DiscardingLogger, FixedClock, NoOrders, NoRiskView
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import SliceClosed

US = InstrumentRecord("USS", AssetType.EQUITY, "XNYS", "USD")
UK = InstrumentRecord("UKS", AssetType.EQUITY, "XLON", "GBP")
JP = InstrumentRecord("JPS", AssetType.EQUITY, "XTKS", "JPY")
SPOT = FxValueDateRule(2, ("XLON",), ("XLON", "XNYS"))
GBPUSD = InstrumentRecord(
    "GBPUSD", AssetType.FOREX, "XFXV", "USD", terms=FxTerms("GBP", "USD", FxKind.SPOT, SPOT)
)
USDJPY = InstrumentRecord(
    "USDJPY", AssetType.FOREX, "XFXV", "JPY", terms=FxTerms("USD", "JPY", FxKind.SPOT, SPOT)
)
RECORDS = {r.asset_id: r for r in (US, UK, JP, GBPUSD, USDJPY)}
PRICES = {
    US.asset_id: Decimal("50"),
    UK.asset_id: Decimal("20"),  # sterling
    JP.asset_id: Decimal("3000"),  # yen
    GBPUSD.asset_id: Decimal("1.25"),  # dollars per pound
    USDJPY.asset_id: Decimal("150"),  # yen per dollar
}
CONVERSION = CurrencyConversion("USD", {"GBP": GBPUSD.asset_id, "JPY": USDJPY.asset_id})
ASSETS = tuple(sorted((US.asset_id, UK.asset_id, JP.asset_id)))


@dataclass
class Market:
    prices: Mapping[str, Decimal]

    def price(self, asset_id: str) -> Decimal | None:
        return self.prices.get(asset_id)


@dataclass
class Universe:
    records: Mapping[str, InstrumentRecord]

    def instrument(self, asset_id: str) -> Any | None:
        return self.records.get(asset_id)


@dataclass
class Account:
    def cash(self, currency: str) -> Decimal:
        return Decimal("0")

    def quantity(self, asset_id: str) -> Decimal:
        return Decimal("0")


def context(
    prices: Mapping[str, Decimal] = PRICES, records: Mapping[str, InstrumentRecord] = RECORDS
) -> StrategyContext:
    return StrategyContext(
        portfolio=Account(),  # type: ignore[arg-type]
        market=Market(prices),  # type: ignore[arg-type]
        clock=FixedClock(0.0),
        logger=DiscardingLogger(),
        risk_view=NoRiskView(),
        config={},
        orders=NoOrders(),
        universe=Universe(records),  # type: ignore[arg-type]
    )


@dataclass
class EqualRisk:
    """Equal variances, fully invested: a third of the capital in each asset."""

    views: list[RebalanceView] = field(default_factory=list)

    def problem(self, view: RebalanceView) -> ConstructionProblem:
        self.views.append(view)
        rows = [[0.04 if a == b else 0.0 for b in ASSETS] for a in ASSETS]
        covariance = CovarianceMatrix.from_rows(
            ASSETS, rows, currency="USD", period="1M", source="unit", observations=None
        )
        return ConstructionProblem(
            covariance,
            MinimumVariance(),
            ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, 1.0)),
            SolverSettings(1e-12, 1e-12, 500),
        )


def strategy(
    model: EqualRisk, conversion: CurrencyConversion | None = CONVERSION
) -> RebalancingStrategy:
    return RebalancingStrategy(
        "XCCY",
        assets=ASSETS,
        model=model,
        triggers=(DriftTrigger(0.02),),
        capital=FixedCapital(Decimal("300000")),
        quantum=Decimal("1"),
        terms=MARKET,
        execution=RebalanceExecution.SIMULTANEOUS,
        conversion=conversion,
    )


def decide(rebalancer: RebalancingStrategy, **kw: Any) -> dict[str, Decimal]:
    intents = rebalancer.on_slice(
        context(**kw), SliceClosed(event_id="s", timestamp=1.0, assets=ASSETS)
    )
    return {intent.instrument: intent.target for intent in intents}


def yen() -> Decimal:
    """A yen in dollars: the reciprocal of yen per dollar, in the accounting context."""

    return ACCOUNTING_CONTEXT.divide(Decimal("1"), Decimal("150"))


def test_a_pair_converts_by_its_declared_quotation() -> None:
    assert CONVERSION.rate(context(), "GBP") == Decimal("1.25")  # quoted in dollars
    assert CONVERSION.rate(context(), "JPY") == yen()  # quoted the other way
    assert CONVERSION.rate(context(), "USD") == Decimal("1")


def test_weights_and_targets_are_in_the_strategys_currency() -> None:
    model = EqualRisk()
    targets = decide(strategy(model))
    # A hundred thousand dollars each: at $50, at 20 pounds of $1.25, at 3,000 yen of 1/150.
    assert targets == {
        US.asset_id: Decimal("2000"),
        UK.asset_id: Decimal("4000"),
        JP.asset_id: Decimal("5000"),
    }
    (view,) = model.views
    assert view.prices[UK.asset_id] == Decimal("25.00")
    assert view.prices[JP.asset_id] == ACCOUNTING_CONTEXT.multiply(Decimal("3000"), yen())
    assert view.rates == {"GBP": Decimal("1.25"), "JPY": yen()}


def test_without_a_conversion_the_strategy_is_one_currency() -> None:
    model = EqualRisk()
    targets = decide(strategy(model, conversion=None))
    assert targets[UK.asset_id] == Decimal("5000")  # 100,000 over 20, as if in dollars
    assert model.views[0].rates == {}


def test_a_currency_the_conversion_does_not_state_is_refused() -> None:
    only_sterling = CurrencyConversion("USD", {"GBP": GBPUSD.asset_id})
    with pytest.raises(RebalancingInputError, match=r"priced in JPY.*states no rate"):
        decide(strategy(EqualRisk(), conversion=only_sterling))


def test_a_record_that_is_not_the_currencys_spot_pair_is_refused() -> None:
    wrong = CurrencyConversion("USD", {"GBP": US.asset_id, "JPY": USDJPY.asset_id})
    with pytest.raises(RebalancingInputError, match="not a spot pair of GBP and USD"):
        decide(strategy(EqualRisk(), conversion=wrong))
    crossed = CurrencyConversion("USD", {"GBP": USDJPY.asset_id, "JPY": USDJPY.asset_id})
    with pytest.raises(RebalancingInputError, match="not a spot pair of GBP and USD"):
        decide(strategy(EqualRisk(), conversion=crossed))
    # A forward's price is a rate for a later value date: a price converts at spot.
    forward = InstrumentRecord(
        "GBPUSD1M",
        AssetType.FOREX,
        "XFXV",
        "USD",
        terms=FxTerms(
            "GBP",
            "USD",
            FxKind.FORWARD,
            FxValueDateRule(
                2,
                ("XLON",),
                ("XLON", "XNYS"),
                tenor=Tenor.parse("1M"),
                convention=BusinessDayConvention.MODIFIED_FOLLOWING,
                end_of_month=False,
            ),
        ),
    )
    records = {**RECORDS, forward.asset_id: forward}
    prices = {**PRICES, forward.asset_id: Decimal("1.2490")}
    dated = CurrencyConversion("USD", {"GBP": forward.asset_id, "JPY": USDJPY.asset_id})
    with pytest.raises(RebalancingInputError, match="converted at spot"):
        decide(strategy(EqualRisk(), conversion=dated), prices=prices, records=records)


def test_a_slice_where_a_stated_rate_is_unpriced_does_not_rebalance() -> None:
    model = EqualRisk()
    prices = {k: v for k, v in PRICES.items() if k != USDJPY.asset_id}
    assert decide(strategy(model), prices=prices) == {}
    assert model.views == []


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda: CurrencyConversion("usd", {}), "ISO 4217"),
        (lambda: CurrencyConversion("USD", {"USD": "X"}), "own currency"),
        (lambda: CurrencyConversion("USD", {"GBP": " "}), "named FX record"),
        (lambda: CurrencyConversion("USD", {"GBPX": "X"}), "ISO 4217"),
    ],
    ids=["lowercase", "own", "blank", "not-iso"],
)
def test_a_conversion_that_cannot_hold_is_refused(build: Any, match: str) -> None:
    with pytest.raises(RebalancingInputError, match=match):
        build()


def test_the_conversion_renders_its_rates_in_order() -> None:
    assert CONVERSION.rendering() == [
        "currency=USD",
        f"rate.GBP={GBPUSD.asset_id}",
        f"rate.JPY={USDJPY.asset_id}",
    ]
