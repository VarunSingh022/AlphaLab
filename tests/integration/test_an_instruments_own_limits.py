"""One instrument's largest order and position, beside the account's (V45-F27, ADR-0105).

``RiskLimits`` had one order size and one position for everything an account trades. An exchange
sets both by the contract, and a desk by the name: an account that may hold a million shares of
one company may hold two hundred contracts of another, and none of a third.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.risk.exceptions import RiskValidationError
from alphalab.risk.limits import ClassificationLimit, InstrumentLimit, MarginLimit, RiskLimits
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import permissive_risk_limits
from tests.unit.lifecycle.test_specification import limits as declared_limits
from tests.unit.lifecycle.test_specification import spec

D = Decimal
CASH = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)
A, B = (InstrumentRecord(name, AssetType.EQUITY, "XSYN", "USD", economics=CASH) for name in "AB")
WIDE = permissive_risk_limits(D(10**7))


class _Buys(BaseStrategy):
    """Asks for each quantity of its plan at the bar of its own that it names."""

    def __init__(self, plan: Mapping[int, tuple[tuple[str, str], ...]]) -> None:
        self._plan, self._seen = plan, 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            Intent(SID, asset, D(quantity), timestamp=event.timestamp)
            for asset, quantity in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _configured(limits: RiskLimits, **changes: Any) -> Callable[[RunConfig], RunConfig]:
    return lambda config: replace(
        config, pipeline=replace(config.pipeline, risk_limits=limits, **changes)
    )


def _run(
    plan: Mapping[int, tuple[tuple[str, str], ...]],
    *own: InstrumentLimit,
    records: Iterable[InstrumentRecord] = (A, B),
    prices: Iterable[str] = ("10",) * 5,
    base: RiskLimits = WIDE,
    **changes: Any,
) -> RunState:
    records = tuple(records)
    data = [
        Bar(r.asset_id, 60.0 * n, *(D(price),) * 4, D(10**7), None, None, TimeFrame.parse("1m"))
        for n, price in enumerate(prices, 1)
        for r in records
    ]
    inputs = family(
        records, data, lambda: _Buys(plan), subscriptions=("bars",), timing=FillTiming.NEXT_EVENT,
        configure=_configured(replace(base, instruments=own), **changes),
    )  # fmt: skip
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    return through_every_driver(inputs) if run.pipeline.fills else run


def _filled(run: RunState) -> list[tuple[str, int]]:
    names = {A.asset_id: "A", B.asset_id: "B"}
    return [
        (
            names.get(f.asset_id, f.asset_id),
            int(f.quantity if f.side.name == "BUY" else -f.quantity),
        )
        for f in run.pipeline.fills
    ]


def _rules(run: RunState) -> list[str]:
    return [v.rule for decision in run.pipeline.risk.history for v in decision.violations]


@pytest.mark.parametrize(
    ("own", "rule"),
    [
        (InstrumentLimit(A.asset_id, max_order_quantity=D(99)), "InstrumentOrderQuantity"),
        (InstrumentLimit(A.asset_id, max_order_notional=D(999)), "InstrumentOrderNotional"),
        (InstrumentLimit(A.asset_id, max_quantity=D(99)), "InstrumentPosition"),
        (InstrumentLimit(A.asset_id, max_notional=D(999)), "InstrumentPositionNotional"),
    ],
)
def test_each_limit_refuses_what_is_beyond_it_and_binds_its_instrument_alone(
    own: InstrumentLimit, rule: str
) -> None:
    """A hundred at 10 of each: beyond every limit on A by one unit or a dollar, and none on B."""

    plan = {2: ((A.asset_id, "100"), (B.asset_id, "100"))}
    run = _run(plan, own)
    assert _filled(run) == [("B", 100)]
    assert _rules(run) == [rule]
    ((name, limit),) = own.stated().items()
    stated: dict[str, Any] = {name: limit + 1}
    at_it = InstrumentLimit(own.asset_id, **stated)
    assert _filled(_run(plan, at_it)) == [("A", 100), ("B", 100)]


def test_a_position_counts_what_is_working_and_a_reduction_is_never_refused() -> None:
    own = InstrumentLimit(A.asset_id, max_quantity=D(150))
    held = _run(
        {2: ((A.asset_id, "100"),), 4: ((A.asset_id, "60"),), 6: ((A.asset_id, "50"),)}, own
    )
    assert _filled(held) == [("A", 100), ("A", 50)]
    beside = _run({2: ((A.asset_id, "100"),), 3: ((A.asset_id, "60"),)}, own)
    assert _filled(beside) == [("A", 100)]

    # A name nothing may be held in, and one that may be sold however large the limit it is over.
    none = InstrumentLimit(A.asset_id, max_quantity=D(0))
    assert _filled(_run({2: ((A.asset_id, "1"),)}, none)) == []
    down = {2: ((A.asset_id, "150"),), 4: ((A.asset_id, "-150"),)}
    assert _filled(_run(down, own)) == [("A", 150), ("A", -150)]


def test_the_accounts_limit_still_binds_where_it_is_the_tighter() -> None:
    own = InstrumentLimit(A.asset_id, max_order_quantity=D(500))
    tight = replace(WIDE, order_size=replace(WIDE.order_size, max_quantity=D(99)))
    assert _filled(_run({2: ((A.asset_id, "100"),)}, own, base=tight)) == []
    assert _filled(_run({2: ((A.asset_id, "99"),)}, own, base=tight)) == [("A", 99)]


def test_a_forced_sale_goes_in_orders_as_large_as_the_instrument_takes() -> None:
    """120 shares at 10 on 700 of cash: at 5.50, 62 of them must go, forty at the most at once.

    160 of equity is left on 660 of shares. Half of what is kept must be the account's own, so
    at least 340 of value is sold, which is 61.8 shares.
    """

    terms = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.4"), purchase_on_margin=True)
    record = replace(A, margin=terms)
    own = InstrumentLimit(record.asset_id, max_order_quantity=D(40))
    base = replace(WIDE, margin=MarginLimit(D(10)))
    plan = dict.fromkeys((1, 2, 3), ((record.asset_id, "40"),))
    run = _run(
        plan, own, records=(record,), prices=("10", "10", "10", "10", *("5.5",) * 5),
        base=base, starting_cash=D(700),
    )  # fmt: skip
    assert _filled(run) == [("A", 40), ("A", 40), ("A", 40), ("A", -40), ("A", -22)]


def test_a_limit_on_what_the_registry_does_not_hold_is_refused() -> None:
    with pytest.raises(RuntimeValidationError, match="holds no such instrument"):
        _run({}, InstrumentLimit("MISSPELT", max_quantity=D(1)))


def test_what_is_no_limit_is_refused() -> None:
    with pytest.raises(RiskValidationError, match="names the instrument"):
        InstrumentLimit("", max_quantity=D(1))
    with pytest.raises(RiskValidationError, match="states nothing"):
        InstrumentLimit("X")
    with pytest.raises(RiskValidationError, match="non-negative"):
        InstrumentLimit("X", max_quantity=D(-1))
    with pytest.raises(RiskValidationError, match="limited twice"):
        replace(WIDE, instruments=(InstrumentLimit("X", D(1)), InstrumentLimit("X", D(2))))
    with pytest.raises(RiskValidationError, match="holds InstrumentLimit values"):
        replace(WIDE, instruments=("X",))  # type: ignore[arg-type]


def test_limits_are_found_by_their_instrument_in_whatever_order_they_were_given() -> None:
    names = ["M", "B", "Z", "A"]
    limits = replace(WIDE, instruments=[InstrumentLimit(n, D(ord(n))) for n in names])  # type: ignore[arg-type]
    assert [each.asset_id for each in limits.instruments] == sorted(names)
    for name in names:
        found = limits.limit_of(name)
        assert found is not None and found.max_order_quantity == ord(name)
    assert limits.limit_of("C") is None and WIDE.limit_of("A") is None


def test_they_are_written_only_where_there_are_any() -> None:
    assert "instruments" not in json.loads(serialize(WIDE))
    own = InstrumentLimit(A.asset_id, max_order_quantity=D(500), max_notional=D("1e6"))
    for held, version in (((), 8), ((own,), 11)):
        run = _run({2: ((A.asset_id, "100"),)}, *held)
        payload = deserialize(serialize(pipeline_snapshot.capture(run.pipeline)))
        assert payload["schema_version"] == version
        read = pipeline_snapshot.from_primitives(payload)
        assert read.config.risk_limits.instruments == read.risk.active_limits.instruments == held
        assert read.config.risk_limits == run.config.pipeline.risk_limits


# --------------------------------------------------------------------------- #
# V45-F42: what a specification says it is
# --------------------------------------------------------------------------- #


def test_a_specification_is_identified_by_every_limit_it_carries() -> None:
    """Until v4.5 one capped at a quarter in a sector, and one not capped, had one identity."""

    plain = declared_limits()
    sector = ClassificationLimit("sector", max_share=D("0.25"))
    variants = [
        plain,
        replace(plain, classification=(sector,)),
        replace(plain, classification=(replace(sector, max_share=D("0.30")),)),
        replace(plain, classification=(replace(sector, label="Energy"),)),
        replace(plain, classification=(replace(sector, refuse_unclassified=True),)),
        replace(plain, instruments=(InstrumentLimit("asset-a", max_quantity=D(5)),)),
        replace(plain, instruments=(InstrumentLimit("asset-a", max_notional=D(5)),)),
        replace(plain, instruments=(InstrumentLimit("asset-b", max_quantity=D(5)),)),
    ]
    assert len({spec(risk=risk).specification_id for risk in variants}) == len(variants)
    # One that states neither is what it was before a limit could be: the identity v4.4 gave it.
    assert spec().specification_id == V44_IDENTITY


V44_IDENTITY = "1ecdef3e1bd24154d4f230294c2e621e06e63d806eb53082985e49456cceec00"
