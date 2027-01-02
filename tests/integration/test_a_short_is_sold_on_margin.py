"""A short sale on margin spends its requirement of buying power (ADR-0122, V45-F59).

``purchase_on_margin`` let a book buy five million of notes with two, and nothing let it sell five
million short: a short was charged its whole value, whatever its own terms required. A book long one
thing and short another, each worth more than the account -- which is how bonds, currencies and
pairs are traded -- could hold one of its two halves. Found by experiment S45-11.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import (
    MarginBasis,
    MarginTerms,
    PerPositionMargin,
    margin_from_primitives,
    margin_to_primitives,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import SID, bars, family, through_every_driver
from tests.integration.harness import equity, registry_of

D = Decimal
#: Two percent to open, one to keep, bought and sold on margin.
TERMS = MarginTerms(
    MarginBasis.VALUE_RATE, D("0.02"), D("0.01"), purchase_on_margin=True, sale_on_margin=True
)
LONG, SHORT = (replace(equity(name), margin=TERMS) for name in ("LONG", "SHORT"))
OLD = replace(SHORT, margin=replace(TERMS, sale_on_margin=False))


class _Asks(KeepsState):
    KEEPS = ("seen", "told")

    def __init__(self, asked: Sequence[tuple[InstrumentRecord, str]], *, packed: bool) -> None:
        self.asked, self.packed, self.seen = asked, packed, 0
        self.told: list[tuple[str, dict[str, tuple[Decimal, Decimal]], str]] = []

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        now = event.timestamp
        if self.seen != 1:
            return ()
        if self.packed:
            legs = tuple(Leg(record.asset_id, D(size)) for record, size in self.asked)
            return (Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE, legs=legs, timestamp=now),)
        return tuple(Intent(SID, r.asset_id, D(size), timestamp=now) for r, size in self.asked)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            breached = {rule: (had, may) for rule, had, may in event.breached}
            self.told.append((event.instrument, breached, event.reason))
        return ()


def _run(
    asked: Sequence[tuple[InstrumentRecord, str]], *, packed: bool = False, model: bool = False
) -> RunState:
    """An account of a million, and shares at 100."""

    def margined(config: RunConfig) -> RunConfig:
        registry, limits = config.pipeline.instruments, config.pipeline.risk_limits
        assert registry is not None
        if model:
            registry = declare_margin_model(registry, PerPositionMargin())
        # What the account may buy is what its margin pays for: its budget and limits are beyond.
        most = D(10) ** 12
        wide = replace(limits, margin=replace(limits.margin, max_margin_utilization=D(100)))
        budget = replace(
            config.pipeline.budget, global_capital=most, maximum_exposure=most,
            strategy_budgets={SID: most},
        )  # fmt: skip
        pipeline = replace(config.pipeline, instruments=registry, risk_limits=wide, budget=budget)
        return replace(config, pipeline=pipeline)

    records = list(
        {record.asset_id: record for record, _ in (*asked, (equity("CASH"), ""))}.values()
    )
    data = [bar for record in records for bar in bars(record.asset_id, [100.0] * 5)]
    strategy = (*asked, (records[-1], "1")) if not packed else asked
    return through_every_driver(
        family(
            records, data, lambda: _Asks(strategy, packed=packed), configure=margined,
            subscriptions=("slices", "orders"),
        )
    )  # fmt: skip


def _held(run: RunState) -> dict[str, int]:
    registry = run.config.pipeline.instruments
    assert registry is not None
    named = {asset: registry.record_for(asset) for asset in run.pipeline.portfolio.positions}
    return {
        record.symbol: int(run.pipeline.portfolio.positions[asset].quantity)
        for asset, record in named.items()
        if record is not None and record.symbol != "CASH"
    }


@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
def test_a_short_worth_more_than_the_account_is_sold(model: bool) -> None:
    run = _run([(SHORT, "-30000")], model=model)
    assert _held(run) == {"SHORT": -30_000}
    assert run.pipeline.portfolio.cash.balance("USD") == 1_000_000 + 3_000_000 - 100


def test_one_whose_terms_do_not_say_so_is_charged_its_whole_value() -> None:
    run = _run([(OLD, "-30000")])
    assert _held(run) == {}
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    ((instrument, breached, _),) = strategy.told
    assert instrument == OLD.asset_id
    assert breached == {"BuyingPowerLimit": (D(3_000_000), D(1_000_000))}


@pytest.mark.parametrize("model", [False, True], ids=["terms", "model"])
@pytest.mark.parametrize("packed", [False, True], ids=["orders", "package"])
def test_both_halves_of_a_hedged_book_are_held(packed: bool, model: bool) -> None:
    """Three million long and three short on one: two percent of six is a hundred and twenty
    thousand."""

    run = _run([(LONG, "30000"), (SHORT, "-30000")], packed=packed, model=model)
    assert _held(run) == {"LONG": 30_000, "SHORT": -30_000}


def test_it_is_held_to_what_it_requires() -> None:
    """Two percent of fifty-one million is more than the account has."""

    run = _run([(SHORT, "-510000")])
    assert _held(run) == {}
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    ((_, _, why),) = strategy.told
    assert "1020000" in why.replace(",", "")


def test_the_terms_are_written_only_where_they_say_so() -> None:
    written = json.loads(serialize(margin_to_primitives(TERMS)))
    assert written["sale_on_margin"] is True and margin_from_primitives(written) == TERMS
    assert "sale_on_margin" not in json.loads(serialize(margin_to_primitives(OLD.margin)))
    registry = registry_of(SHORT)
    payload = deserialize(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    assert restore(from_primitives(payload)).instruments == registry.instruments
    assert deserialize(serialize(capture(registry_of(OLD))))["schema_version"] == 4
    with pytest.raises(InstrumentInputError, match="sale_on_margin is a bool"):
        replace(TERMS, sale_on_margin="yes")  # type: ignore[arg-type]
